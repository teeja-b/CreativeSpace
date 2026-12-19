"""
Training set-up: consented collection of learning descriptions, feedback export, synthetic data,
dataset building (cleaning, Kreol review rule, leakage check, split), and loading a trained model folder.

The actual fine-tuning is covered by a smoke test that only runs with SEMANTIC_TRAINING_SMOKE=1
(it downloads the real model and trains for a few seconds).
"""
import json
import os
import sys
from datetime import datetime, timedelta

import pytest

import semantic_matcher as sm
from test_semantic import MemStore, ConceptEmbedder, _seed_tutors, stub, tutor  # noqa: F401 (stub is a fixture)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts', 'semantic_training'))
import common  # noqa: E402
import build_dataset  # noqa: E402
import export_feedback_pairs  # noqa: E402
import generate_synthetic_pairs  # noqa: E402

PROMPT = {'message': 'I need a secondary school chemistry tutor. I understand Chemistry better through diagrams, '
                     'email me at kid@example.com', 'use_survey_defaults': False}


# ── scrubbing ────────────────────────────────────────────────────────────────

def test_scrub_for_training_removes_contacts():
    t = sm.scrub_for_training('I like diagrams, call +230 5712 3456 or mail me@x.mu, see https://a.b/c  \n ok')
    assert t == 'I like diagrams, call or mail see ok'
    assert sm.scrub_for_training('   ') is None and sm.scrub_for_training(None) is None
    assert len(sm.scrub_for_training('a' * 1000)) == 400


# ── trained model folder ─────────────────────────────────────────────────────

def test_config_reads_trained_model_metadata(tmp_path, monkeypatch):
    folder = tmp_path / 'educonnect-e5-v1'
    folder.mkdir()
    (folder / sm.METADATA_FILE).write_text(json.dumps({'model_id': 'educonnect-e5-v1', 'query_prefix': 'query: ',
                                                       'passage_prefix': 'passage: ', 'sim_floor': 0.3, 'sim_ceil': 0.8}))
    monkeypatch.setenv('SEMANTIC_MODEL', str(folder))
    cfg = sm.config()
    assert cfg['model'] == str(folder) and cfg['model_id'] == 'educonnect-e5-v1'
    assert (cfg['query_prefix'], cfg['passage_prefix'], cfg['floor'], cfg['ceil']) == ('query: ', 'passage: ', 0.3, 0.8)
    monkeypatch.setenv('SEMANTIC_SIM_FLOOR', '0.5')                      # env still overrides
    assert sm.config()['floor'] == 0.5
    # vectors are stored under the short model_id, so switching models re-embeds automatically
    store = MemStore()
    svc = sm.SemanticService(store, embedder=ConceptEmbedder())
    svc.tutor_vectors([tutor(1, 'I teach with diagrams and visual illustrations every lesson.')], {**cfg, 'floor': 0.2})
    assert list(store.rows) == [(1, 'educonnect-e5-v1')]
    monkeypatch.setenv('SEMANTIC_MODEL', 'intfloat/multilingual-e5-base')
    assert sm.config()['model_id'] == 'intfloat/multilingual-e5-base'   # rollback = point back at the original


# ── consented collection ─────────────────────────────────────────────────────

def _search(client, people):
    d = client.post('/api/match/prompt', json=PROMPT, headers=people['h']['student']).get_json()
    return d['matching']['recommendation_id'], d['matches'][0]['tutor_id']


def test_collection_is_off_by_default(client, people, stub, A):
    _seed_tutors()
    rec, tid = _search(client, people)
    client.post('/api/match/feedback', json={'tutor_id': tid, 'recommendation_id': rec, 'consent': True,
                                            'training_consent': True, 'approach_matched': True}, headers=people['h']['student'])
    with A.app.app_context():
        assert A.M.RecommendationLog.query.get(rec).student_text is None
        assert A.M.RecommendationFeedback.query.one().training_text is None


def test_training_text_kept_only_with_training_consent(client, people, stub, A, monkeypatch):
    monkeypatch.setenv('SEMANTIC_COLLECT_TRAINING_TEXT', 'true')
    _seed_tutors()
    rec, tid = _search(client, people)
    with A.app.app_context():
        text = A.M.RecommendationLog.query.get(rec).student_text
    assert text and 'diagram' in text.lower() and 'example.com' not in text and 'kid@' not in text
    body = {'tutor_id': tid, 'recommendation_id': rec, 'consent': True, 'approach_matched': True}
    assert client.post('/api/match/feedback', json=body, headers=people['h']['student']).status_code == 201
    assert client.post('/api/match/feedback', json={**body, 'training_consent': 'yes'},
                       headers=people['h']['student']).status_code == 201          # not a real opt-in
    assert client.post('/api/match/feedback', json={**body, 'training_consent': True},
                       headers=people['h']['student']).status_code == 201
    with A.app.app_context():
        rows = A.M.RecommendationFeedback.query.order_by(A.M.RecommendationFeedback.id).all()
        assert [(r.training_consent, r.training_text is not None) for r in rows] == [(False, False), (False, False), (True, True)]


def test_purge_erases_old_unconsented_text_but_keeps_consented_copy(client, people, stub, A, monkeypatch):
    monkeypatch.setenv('SEMANTIC_COLLECT_TRAINING_TEXT', 'true')
    monkeypatch.setenv('SEMANTIC_TRAINING_TEXT_RETENTION_DAYS', '30')
    _seed_tutors()
    rec, tid = _search(client, people)
    client.post('/api/match/feedback', json={'tutor_id': tid, 'recommendation_id': rec, 'consent': True,
                                            'training_consent': True, 'approach_matched': True}, headers=people['h']['student'])
    rec2, _ = _search(client, people)
    with A.app.app_context():
        for r in A.M.RecommendationLog.query.all():
            r.created_at = datetime.utcnow() - timedelta(days=31)
        A.db.session.commit()
        assert A.hybrid_ranker.purge_training_text(force=True) == 2
        assert A.M.RecommendationLog.query.filter(A.M.RecommendationLog.student_text.isnot(None)).count() == 0
        assert A.M.RecommendationFeedback.query.one().training_text            # consented copy survives


# ── export ───────────────────────────────────────────────────────────────────

def test_export_feedback_pairs(client, people, stub, A, monkeypatch):
    monkeypatch.setenv('SEMANTIC_COLLECT_TRAINING_TEXT', 'true')
    _seed_tutors()
    rec, _ = _search(client, people)
    with A.app.app_context():
        ids = {u.email: u.id for u in A.User.query.all()}
    good, bad = ids['visual.chem@x.test'], ids['talk.chem@x.test']
    for tid, extra in ((good, {'approach_matched': True}), (bad, {'approach_matched': False}),
                       (good, {'satisfaction': 3})):                           # 3 stars, no answer -> unlabelled
        assert client.post('/api/match/feedback', json={'tutor_id': tid, 'recommendation_id': rec, 'consent': True,
                                                       'training_consent': True, **extra},
                           headers=people['h']['student']).status_code == 201
    # feedback without training consent is never exported
    client.post('/api/match/feedback', json={'tutor_id': good, 'recommendation_id': rec, 'consent': True,
                                            'approach_matched': True}, headers=people['h']['student'])
    with A.app.app_context():
        rows, stats = export_feedback_pairs.export_pairs(A.db.session.connection())
    assert stats['feedback_rows'] == 3 and stats['unlabelled'] == 1 and len(rows) == 1
    r = rows[0]
    assert 'diagram' in r['anchor'].lower() and 'mind maps' in r['positive'] and 'debate' in r['negative']
    assert r['source'] == 'feedback' and r['group'].startswith('tutor:') and '@' not in r['anchor']


@pytest.mark.parametrize('row,expected', [
    ({'approach_matched': True, 'suitable': None, 'satisfaction': 1}, 'pos'),
    ({'approach_matched': None, 'suitable': None, 'satisfaction': 5}, 'pos'),
    ({'approach_matched': None, 'suitable': False, 'satisfaction': 5}, 'neg'),
    ({'approach_matched': False, 'suitable': True, 'satisfaction': 5}, 'neg'),
    ({'approach_matched': None, 'suitable': None, 'satisfaction': 3}, None),
    ({'approach_matched': None, 'suitable': True, 'satisfaction': None}, None),
])
def test_feedback_labels(row, expected):
    assert export_feedback_pairs.label(row) == expected


# ── synthetic data ───────────────────────────────────────────────────────────

def test_synthetic_generation_structure():
    def fake_call(system, user):
        assert 'Never include' in system
        if 'profile' in user:
            return {'items': [f'I teach this way, version {i}, with plenty of care.' for i in range(3)]}
        if 'Kreol' in user:
            return {'items': [{'kreol': 'Mo konpran pli bien kan profeser la desinn.', 'english': 'I understand better with drawings.'}]}
        return {'items': ['I like to learn this way, it really helps me a lot.', 'contact me at a@b.mu please, I learn this way']}
    rows = generate_synthetic_pairs.generate(fake_call, per_lang=2, tutor_per_lang=3,
                                             concepts=['visual', 'auditory'], pause=0, log=lambda *_: None)
    kreol = [r for r in rows if r['lang'] == 'mfe']
    assert kreol and all(r['reviewed'] == 'no' for r in kreol)
    assert any(r['source'] == 'kreol_synthetic' and r['positive'].startswith('I understand') for r in kreol)
    assert all('@' not in r['anchor'] for r in rows)
    vis = [r for r in rows if r['concept'] == 'visual' and r['source'] == 'synthetic']
    assert vis and all(r['group'].startswith('syn:visual') and r['negative'] for r in vis)


def test_synthetic_generation_survives_groq_failure():
    def broken(system, user):
        raise TimeoutError()
    assert generate_synthetic_pairs.generate(broken, per_lang=1, tutor_per_lang=1, concepts=['visual'], pause=0,
                                             log=lambda *_: None) == []


# ── dataset building ─────────────────────────────────────────────────────────

def _row(anchor, positive, concept='visual', lang='en', group='g1', source='synthetic', reviewed='yes', negative=''):
    return {'anchor': anchor, 'positive': positive, 'negative': negative, 'concept': concept, 'lang': lang,
            'source': source, 'group': group, 'reviewed': reviewed}


def test_build_cleans_dedupes_and_blocks_evaluation_leaks():
    eval_q = 'I understand things much better when the teacher draws diagrams and shows me pictures instead of only talking.'
    rows = [
        _row('Pictures and colours help me remember everything.', 'I teach with diagrams and colour-coded notes.'),
        _row('Pictures  and colours help me remember everything.', 'I teach with diagrams and colour-coded notes.'),  # dup
        _row(eval_q.replace('much ', ''), 'I teach with drawings and mind maps every lesson.'),                      # leak
        _row('short', 'I teach with drawings and mind maps every lesson.'),
        _row('Mo konpran pli bien ar bann desin.', 'I understand better with drawings.', lang='mfe', reviewed='no'),
        _row('Mo bizin enn profeser pasian ek dous.', 'I need a patient, gentle teacher.', lang='mfe', reviewed='yes',
             concept='patient_step_by_step', group='g2'),
    ]
    train, dev, rep = build_dataset.build(rows, dev_share=0, eval_texts=[eval_q], labelled_tutors=set())
    assert rep['dropped'] == {'duplicate': 1, 'too_close_to_evaluation_sentence': 1, 'too_short_or_empty': 1,
                              'kreol_not_reviewed': 1}
    assert len(train) == 2 and not dev
    train2, _, rep2 = build_dataset.build(rows, dev_share=0, eval_texts=[eval_q], labelled_tutors=set(),
                                          allow_unreviewed_kreol=True)
    assert len(train2) == 3 and 'kreol_not_reviewed' not in rep2['dropped']


def test_build_splits_by_group_and_protects_labelled_tutors():
    rows = [_row(f'Student sentence number {i} about learning visually.', f'Tutor text {i % 10} with diagrams and drawings.',
                 group=f'syn:visual:en{i % 10}') for i in range(60)]
    rows += [_row('I learn when I see things drawn out for me.', 'I use mind maps and diagrams in every lesson.',
                  source='feedback', group='tutor:21', concept='')]
    train, dev, rep = build_dataset.build(rows, dev_share=0.3, seed=1, eval_texts=[], labelled_tutors={21})
    assert rep['group_overlap'] == 0 and train and dev
    assert {r['group'] for r in train}.isdisjoint({r['group'] for r in dev})
    assert any(r['group'] == 'tutor:21' for r in dev) and not any(r['group'] == 'tutor:21' for r in train)
    train2, dev2, _ = build_dataset.build(rows, dev_share=0.3, seed=1, eval_texts=[], labelled_tutors={21},
                                          train_on_eval_tutors=True)
    assert len(train2) + len(dev2) == 61


def test_build_fills_negatives_from_contrasting_approach():
    rows = [_row('I need to see diagrams to understand anything.', 'I draw diagrams and mind maps for everything.',
                 concept='visual', group='v'),
            _row('Explain it out loud to me and I get it.', 'I talk every idea through out loud with students.',
                 concept='auditory', group='a'),
            _row('Give me hard problems, I am bored in class.', 'Fast-paced lessons with stretch problems.',
                 concept='challenge_fast', group='c')]
    train, _, rep = build_dataset.build(rows, dev_share=0, eval_texts=[], labelled_tutors=set())
    by = {r['concept']: r for r in train}
    assert by['visual']['negative'] == 'I talk every idea through out loud with students.'   # visual <-> auditory
    assert rep['rows_without_negative'] == 0


def test_load_sources_reads_kreol_template(tmp_path):
    raw = tmp_path / 'raw'
    raw.mkdir()
    common.write_rows(str(raw / 'manual.csv'), [_row('I want lots of practice exercises please.', 'I set many exercises.')])
    k = tmp_path / 'kreol_pairs.csv'
    k.write_text('kreol,english,concept,reviewed_by\nMo anvi fer boukou exersis.,I want to do lots of exercises.,independent_practice,Asha\n'
                 'Mo per fer erer.,I am afraid of making mistakes.,encouraging,\n', encoding='utf-8')
    rows = build_dataset.load_sources(str(raw), str(k))
    assert len(rows) == 3
    kre = [r for r in rows if r['source'] == 'kreol_manual']
    assert [r['reviewed'] for r in kre] == ['yes', 'no'] and kre[0]['lang'] == 'mfe'


def test_shipped_template_and_concepts_are_valid():
    rows = common.read_rows(os.path.join(common.HERE, 'kreol_pairs_template.csv'))
    assert rows and all(r['concept'] in common.CONCEPTS for r in rows)
    assert all(not r['reviewed_by'] for r in rows)          # examples must be checked before they count
    for name, c in common.CONCEPTS.items():
        assert c['contrast'] and set(c['contrast']) <= set(common.CONCEPTS) and name not in c['contrast']


# ── real training smoke test ─────────────────────────────────────────────────

@pytest.mark.skipif(os.getenv('SEMANTIC_TRAINING_SMOKE') != '1', reason='set SEMANTIC_TRAINING_SMOKE=1 (downloads the model)')
def test_training_smoke(tmp_path, monkeypatch):
    import train_semantic
    rows = []
    for name, c in common.CONCEPTS.items():
        for i in range(3):
            rows.append(_row(f'As a student, I {c["student"]} (example {i}).', f'As a tutor, I {c["tutor"]} (version {i}).',
                             concept=name, group=f'syn:{name}:{i}'))
    train, dev, _ = build_dataset.build(rows, dev_share=0.25, seed=3, eval_texts=[], labelled_tutors=set())
    common.write_rows(str(tmp_path / 'train.csv'), train, build_dataset.OUT_COLUMNS)
    common.write_rows(str(tmp_path / 'dev.csv'), dev, build_dataset.OUT_COLUMNS)
    out = tmp_path / 'model'
    monkeypatch.setattr(sys, 'argv', ['train', '--train', str(tmp_path / 'train.csv'), '--dev', str(tmp_path / 'dev.csv'),
                                      '--out', str(out), '--model-id', 'smoke', '--epochs', '1', '--batch-size', '8',
                                      '--min-train-rows', '0'])
    train_semantic.main()
    meta = json.loads((out / sm.METADATA_FILE).read_text())
    assert meta['model_id'] == 'smoke' and meta['query_prefix'] == 'query: ' and meta['sim_ceil'] > meta['sim_floor']
    assert (out / 'training_report.md').exists() and not (out / '_checkpoints').exists()
    monkeypatch.setenv('SEMANTIC_MODEL', str(out))
    emb = sm.SentenceTransformerEmbedder(str(out), 'query: ', 'passage: ')
    assert len(emb.embed(['I like diagrams'], kind='query')[0]) == 768


# ── a search never waits for, or crashes on, the model ──────────────────────

def _matches():
    return [tutor(1, 'I teach with diagrams and visual illustrations every lesson.', base=80),
            tutor(2, 'Lessons are a conversation where we discuss and debate ideas.', base=79)]


def test_search_does_not_wait_for_model_load(monkeypatch):
    import threading
    started = threading.Event()

    class SlowEmbedder(sm.SentenceTransformerEmbedder):
        _models, _loading, _errors = {}, set(), {}

        def _model(self):
            started.set()
            raise sm.EmbeddingUnavailable('still downloading')

    svc = sm.SemanticService(MemStore(), embedder=SlowEmbedder('slow-model'))
    cfg = {**sm.config(), 'model': 'slow-model', 'model_id': 'slow-model'}
    out, status = svc.rerank(_matches(), {'learning_needs': 'I learn best with diagrams'}, cfg)
    assert status['reason'] == 'model_loading' and not status['applied']
    assert [m['match_score'] for m in out] == [80, 79]                    # baseline, unchanged
    assert started.wait(5)                                                 # loading began in the background


def test_model_not_loaded_without_enough_memory(monkeypatch):
    class TinyHost(sm.SentenceTransformerEmbedder):
        _models, _loading, _errors = {}, set(), {}
    monkeypatch.setattr(sm, 'available_memory_mb', lambda: 300)
    emb = TinyHost('any-model')
    with pytest.raises(sm.EmbeddingUnavailable, match='MB free'):
        emb._model()
    svc = sm.SemanticService(MemStore(), embedder=emb)
    out, status = svc.rerank(_matches(), {'learning_needs': 'I learn best with diagrams'},
                             {**sm.config(), 'model': 'any-model', 'model_id': 'any-model'})
    assert status['reason'] == 'insufficient_memory' and out[0]['match_score'] == 80


def test_no_training_text_from_searches_with_support_needs(client, people, stub, A, monkeypatch):
    monkeypatch.setenv('SEMANTIC_COLLECT_TRAINING_TEXT', 'true')
    _seed_tutors()
    d = client.post('/api/match/prompt', json={'message': 'Secondary chemistry tutor please, I have ADHD and I like diagrams.',
                                               'use_survey_defaults': False}, headers=people['h']['student']).get_json()
    with A.app.app_context():
        assert A.M.RecommendationLog.query.get(d['matching']['recommendation_id']).student_text is None
