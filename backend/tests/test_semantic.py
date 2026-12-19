"""
Hybrid matching: embeddings, cosine similarity, hybrid scoring, storage, failure handling, Groq
interaction, the chat intent rule and API permissions.

These tests use ConceptEmbedder, a tiny deterministic stand-in that maps English, French and Kreol
words for the same teaching idea onto the same vector direction. It exists to test the PIPELINE
(storage, re-use, scoring, ordering, filters, fallbacks). It says nothing about the quality of the
real models: that is measured by scripts/evaluate_semantic.py with the actual model downloaded.
"""
import json
import math
import re

import pytest

import ai_prompt_matcher as apm
import chat_matcher
import semantic_matcher as sm
from conftest import auth, login, make_user

CONCEPTS = {
    'visual': ['diagram', 'diagrams', 'visual', 'visually', 'visuals', 'drawing', 'draw', 'picture', 'pictures',
               'illustration', 'illustrations', 'mind map', 'mind maps', 'schéma', 'schémas', 'dessin',
               'desin', 'zimaz', 'imaz', 'image'],
    'verbal': ['discussion', 'discuss', 'talk', 'talking', 'conversation', 'verbal', 'explained out loud', 'debate',
               'parler', 'koze', 'diskision'],
    'hands_on': ['hands-on', 'practical', 'experiment', 'experiments', 'building', 'build', 'doing', 'project',
                 'projects', 'pratique', 'pratik', 'fer'],
    'steps': ['step-by-step', 'step by step', 'small steps', 'structured', 'étape par étape', 'letap par letap',
              'dousman', 'slowly', 'lentement'],
    'exam': ['exam', 'exams', 'past paper', 'past papers', 'examen', 'egzamen'],
    'patient': ['patient', 'calm', 'no pressure', 'patience', 'pasians'],
}
DIMS = list(CONCEPTS) + ['other']


class ConceptEmbedder:
    def __init__(self):
        self.calls = 0
        self.texts = []

    def embed(self, texts, kind='passage'):
        self.calls += 1
        out = []
        for t in texts:
            self.texts.append(t)
            low = t.lower()
            v = [float(sum(1 for w in words if re.search(r'(?<!\w)' + re.escape(w) + r'(?!\w)', low)))
                 for words in CONCEPTS.values()]
            v.append(0.3)                                   # shared "other" component, as real models have
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


class BrokenEmbedder:
    def embed(self, texts, kind='passage'):
        raise sm.EmbeddingUnavailable('model download failed')


@pytest.fixture
def stub(A, monkeypatch):
    e = ConceptEmbedder()
    monkeypatch.setattr(A.hybrid_ranker.service, '_embedder', e)
    monkeypatch.setattr(A.hybrid_ranker.service, '_student_cache', type(A.hybrid_ranker.service._student_cache)())
    monkeypatch.setenv('SEMANTIC_SIM_FLOOR', '0.2')
    monkeypatch.setenv('SEMANTIC_SIM_CEIL', '0.9')
    monkeypatch.setenv('SEMANTIC_WEIGHT', '0.2')
    return e


CFG = {'enabled': True, 'model': 'stub', 'query_prefix': '', 'passage_prefix': '', 'weight': 0.2,
       'floor': 0.2, 'ceil': 0.9, 'min_tutor_chars': 40, 'min_student_chars': 12}


class MemStore:
    def __init__(self):
        self.rows = {}

    def get_many(self, ids, model):
        return {i: self.rows[(i, model)] for i in ids if (i, model) in self.rows}

    def put(self, i, model, h, v):
        self.rows[(i, model)] = (h, v)


def tutor(pid, philosophy, style='adaptive', bio='', base=70, status='verified', name=None):
    return {'tutor_profile_id': pid, 'tutor_id': 100 + pid, 'tutor_name': name or f'Tutor {pid}',
            'teaching_style': style, 'teaching_philosophy': philosophy, 'bio': bio, 'support_needs': [],
            'match_score': base, 'breakdown': {}, 'verification': {'status': status},
            'hourly_rate': 999, 'location': 'Port Louis'}


# ── 1-2. maths ───────────────────────────────────────────────────────────────

def test_cosine_similarity_formula():
    assert sm.cosine([1, 0], [1, 0]) == pytest.approx(1.0)
    assert sm.cosine([1, 0], [0, 1]) == pytest.approx(0.0)
    assert sm.cosine([1, 2], [-1, -2]) == pytest.approx(-1.0)
    a, b = [1, 2, 3], [4, 5, 6]
    expected = (1 * 4 + 2 * 5 + 3 * 6) / (math.sqrt(14) * math.sqrt(77))
    assert sm.cosine(a, b) == pytest.approx(expected)
    assert sm.cosine([0, 0], [1, 1]) is None
    assert sm.cosine([1, 2], [1, 2, 3]) is None
    assert sm.cosine([], []) is None


def test_normalisation_and_hybrid_formula():
    assert sm.normalise_similarity(0.2, 0.2, 0.9) == 0
    assert sm.normalise_similarity(0.9, 0.2, 0.9) == 1
    assert sm.normalise_similarity(0.55, 0.2, 0.9) == pytest.approx(0.5)
    assert sm.normalise_similarity(1.5, 0.2, 0.9) == 1 and sm.normalise_similarity(-1, 0.2, 0.9) == 0
    assert sm.normalise_similarity(0.5, 0.9, 0.2) is None
    # (1 - W) * base + W * semantic
    assert sm.hybrid_score(80, 0.5, 0.2) == pytest.approx(0.8 * 0.8 + 0.2 * 0.5)
    assert sm.hybrid_score(80, None, 0.2) == pytest.approx(0.8)      # no semantic term -> baseline
    assert sm.hybrid_score(80, 1.0, 0.0) == pytest.approx(0.8)       # weight 0 -> baseline


# ── controlled text ──────────────────────────────────────────────────────────

def test_tutor_text_is_teaching_approach_only():
    t = {'tutor_name': 'Mr Sharma', 'teaching_style': 'visual', 'teaching_philosophy': 'Pictures first.',
         'bio': 'I use mind maps.', 'hourly_rate': 500, 'location': 'Rose Hill', 'email': 'x@y.mu',
         'expertise': ['Physics'], 'support_needs': ['ADHD']}
    text = sm.tutor_approach_text(t)
    assert 'diagrams' in text and 'Pictures first.' in text and 'mind maps' in text and 'ADHD' in text
    for leaked in ('Sharma', '500', 'Rose Hill', 'x@y.mu', 'Physics'):
        assert leaked not in text


def test_student_text_excludes_support_needs_and_uses_methods():
    p = {'learning_needs': 'I understand with diagrams.', 'support_needs': ['ADHD'],
         'preferred_teaching_methods': ['step-by-step'], 'learning_style': 'visual'}
    text = sm.student_needs_text(p)
    assert 'diagrams' in text and 'step-by-step' in text and 'ADHD' not in text
    assert sm.student_needs_text({}) == ''


# ── 1. embedding generation + storage ────────────────────────────────────────

def test_tutor_vectors_stored_reused_and_regenerated_on_change():
    e, store = ConceptEmbedder(), MemStore()
    svc = sm.SemanticService(store, embedder=e)
    ts = [tutor(1, 'I explain with diagrams and mind maps so concepts are visual.'),
          tutor(2, 'We talk through ideas in discussion before writing anything.')]
    v1 = svc.tutor_vectors(ts, CFG)
    assert all(v is not None and len(v) == len(DIMS) for v in v1.values()) and e.calls == 1
    svc.tutor_vectors(ts, CFG)
    assert e.calls == 1                                   # nothing recomputed
    ts[0]['teaching_philosophy'] = 'Hands-on experiments and building projects in every lesson.'
    v2 = svc.tutor_vectors(ts, CFG)
    assert e.calls == 2 and 'Hands-on experiments' in e.texts[-1] and len(e.texts) == 3   # only the changed tutor
    assert v2[1] != v1[1] and v2[2] == v1[2]


def test_student_vectors_cached():
    e = ConceptEmbedder()
    svc = sm.SemanticService(MemStore(), embedder=e)
    svc.student_vector('I like diagrams', CFG)
    svc.student_vector('I like diagrams', CFG)
    assert e.calls == 1


# ── 3. cross-language comparison (pipeline level) ───────────────────────────

@pytest.mark.parametrize('needs', [
    'I understand Chemistry better through diagrams and visual explanations.',
    "Je comprends mieux la chimie avec des schémas et des explications en dessin.",
    'Mo konpran pli bien kan profeser fer desin ek zimaz.',
])
def test_visual_learner_ranks_visual_tutor_first_in_three_languages(needs):
    svc = sm.SemanticService(MemStore(), embedder=ConceptEmbedder())
    ms = [tutor(1, 'We talk through ideas in discussion and debate before writing.', base=72),
          tutor(2, 'I use illustrations, mind maps and visual demonstrations to teach Chemistry.', base=70),
          tutor(3, 'Hands-on experiments and practical projects every lesson.', base=71)]
    out, status = svc.rerank(ms, {'learning_needs': needs}, CFG)
    assert status['applied'] and out[0]['tutor_profile_id'] == 2
    assert out[0]['semantic']['similarity'] > out[-1]['semantic']['similarity']
    assert out[0]['breakdown']['teaching_approach'] >= 70


# ── 6. hybrid ranking rules ──────────────────────────────────────────────────

def test_semantic_only_reorders_close_scores_and_respects_verified_groups():
    svc = sm.SemanticService(MemStore(), embedder=ConceptEmbedder())
    ms = [tutor(1, 'We discuss and debate ideas together in conversation.', base=90),
          tutor(2, 'Diagrams, drawings and mind maps for every concept, very visual.', base=86),
          tutor(3, 'Visual diagrams and illustrations for everything I teach.', base=95, status='unverified')]
    out, _ = svc.rerank(ms, {'learning_needs': 'I learn with diagrams and pictures'}, CFG)
    ids = [m['tutor_profile_id'] for m in out]
    assert ids[:2] == [2, 1]                 # close base scores: the visual tutor moves up
    assert ids[-1] == 3                      # unverified stays after verified, whatever its similarity
    for m in out:
        assert m['base_score'] in (90, 86, 95)
    far = [tutor(1, 'We discuss and debate ideas together in conversation.', base=95),
           tutor(2, 'Diagrams, drawings and mind maps for every concept, very visual.', base=40)]
    out, _ = svc.rerank(far, {'learning_needs': 'I learn with diagrams and pictures'}, CFG)
    assert [m['tutor_profile_id'] for m in out] == [1, 2]   # weight 0.2 cannot overturn a large gap


# ── 7. missing / incomplete student preferences ─────────────────────────────

def test_no_learning_preferences_keeps_baseline():
    e = ConceptEmbedder()
    svc = sm.SemanticService(MemStore(), embedder=e)
    ms = [tutor(1, 'Visual diagrams everywhere in my lessons, always.', base=60),
          tutor(2, 'Discussion based lessons with lots of talking.', base=80)]
    out, status = svc.rerank(ms, {'preferred_subjects': ['chemistry']}, CFG)
    assert status == {**status, 'applied': False, 'reason': 'no_learning_preferences'}
    assert [m['match_score'] for m in out] == [60, 80] and e.calls == 0


# ── 8. missing tutor descriptions: not penalised ────────────────────────────

def test_short_tutor_profile_gets_baseline_not_a_penalty():
    svc = sm.SemanticService(MemStore(), embedder=ConceptEmbedder())
    ms = [tutor(1, '', style='visual', base=80),                       # label only, no own text
          tutor(2, 'Discussion based lessons with lots of talking and debate.', base=80)]
    out, _ = svc.rerank(ms, {'learning_needs': 'I learn by talking and discussion'}, CFG)
    short = next(m for m in out if m['tutor_profile_id'] == 1)
    assert short['semantic'] == {'similarity': None, 'score': None, 'applied': False, 'reason': 'tutor_profile_too_short'}
    assert short['match_score'] == 80                                   # exactly its base score


# ── 10. embedding service failure ────────────────────────────────────────────

def test_embedding_failure_falls_back_to_baseline():
    svc = sm.SemanticService(MemStore(), embedder=BrokenEmbedder())
    ms = [tutor(1, 'Visual diagrams everywhere in my lessons, always.', base=60),
          tutor(2, 'Discussion based lessons with lots of talking.', base=80)]
    out, status = svc.rerank(ms, {'learning_needs': 'I like diagrams'}, CFG)
    assert status['reason'] == 'model_unavailable' and not status['applied']
    assert [m['match_score'] for m in out] == [60, 80] and 'model download failed' in svc.last_error


def test_disabled_or_zero_weight_is_baseline():
    svc = sm.SemanticService(MemStore(), embedder=ConceptEmbedder())
    ms = [tutor(1, 'Visual diagrams everywhere in my lessons, always.', base=60)]
    assert svc.rerank(ms, {'learning_needs': 'diagrams please'}, {**CFG, 'enabled': False})[1]['reason'] == 'disabled'
    assert svc.rerank(ms, {'learning_needs': 'diagrams please'}, {**CFG, 'weight': 0})[1]['reason'] == 'disabled'


# ── 9. Groq: extraction, failure, explanation facts ──────────────────────────

def test_groq_extracts_learning_needs_and_intent(monkeypatch):
    monkeypatch.setattr(apm, 'ai_available', lambda: True)
    monkeypatch.setattr(apm, '_call_llm', lambda system, content, max_tokens=800: {
        'subjects': ['physics'], 'learning_needs': 'Understands best with diagrams; struggles with abstract concepts.',
        'intent': 'find_tutor'})
    ext, src = apm.interpret_message('I struggle with Physics because I understand things better when someone draws diagrams')
    assert src == 'ai' and ext['subjects'] == ['physics'] and ext['intent'] == 'find_tutor'
    assert ext['learning_needs'].startswith('Understands best with diagrams')


def test_learning_needs_strips_contact_details():
    out = apm._clean_needs('Visual learner, call me on 5712 3456 or me@x.mu, https://x.y')
    assert out.startswith('Visual learner') and not re.search(r'\d|@|http', out)
    assert apm._clean_needs('   ') is None and apm._clean_needs(42) is None


def test_groq_failure_uses_keyword_fallback(monkeypatch):
    monkeypatch.setattr(apm, 'ai_available', lambda: True)

    def boom(*a, **k):
        raise TimeoutError('groq timeout')
    monkeypatch.setattr(apm, '_call_llm', boom)
    ext, src = apm.interpret_message('I need a chemistry tutor. Je comprends mieux avec des schémas.')
    assert src == 'keywords_fallback' and 'chemistry' in ext['subjects']
    assert 'schémas' in ext['learning_needs'] and ext['intent'] == 'find_tutor'


@pytest.mark.parametrize('msg,intent', [
    ('What is photosynthesis?', 'general_question'),
    ('Solve 2x + 3 = 7', 'general_question'),
    ("Qu'est-ce que la photosynthèse ?", 'general_question'),
    ('I need a biology tutor for IGCSE', 'find_tutor'),
    ('Mo bizin enn profeser pou matematik', 'find_tutor'),
    ('thanks!', 'other'),
])
def test_keyword_intent(msg, intent):
    assert apm.keyword_intent(msg, apm.interpret_with_keywords(msg)) == intent


def test_explanation_gets_backend_fit_not_scores(monkeypatch):
    seen = {}

    def fake(system, content, max_tokens=800):
        seen['system'], seen['content'] = system, content
        return {'tutors': []}
    monkeypatch.setattr(apm, '_call_llm', fake)
    m = {'tutor_id': 5, 'tutor_name': 'A B', 'semantic': {'applied': True, 'score': 82}, 'bio': 'Uses diagrams.'}
    apm.refine_with_ai('', {'learning_needs': 'visual learner'}, [m])
    payload = json.loads(re.search(r'<tutors>(.*)</tutors>', seen['content'], re.S).group(1))
    assert payload[0]['teaching_approach_fit'] == 'strong' and 'score' not in json.dumps(payload).lower()
    assert '<how_the_student_learns>visual learner' in seen['content']
    assert 'Never mention scores' in seen['system']
    assert apm.approach_fit({'semantic': {'applied': False}}) is None
    assert 'Teaching approach fits how you learn' in apm.why_points(m, {})


def test_chat_general_question_does_not_search():
    calls = []

    def run_match(req):
        calls.append(req)
        return {}, [], {}
    out = chat_matcher.process_turn(
        'What is photosynthesis?', apm.empty_requirements(), {},
        interpret=lambda m, requirements=None, last_question_field=None: (
            {**apm.empty_requirements(), 'subjects': ['biology'], 'intent': 'general_question'}, 'ai'),
        run_match=run_match, explain=lambda *a: ([], 'none'))
    assert calls == [] and out.get('general_question') is True
    assert 'Biology tutor' in out['messages'][0]['text']
    assert out['requirements']['subjects'] == []          # the question didn't set Biology


# ── 4-6 through the real app: eligibility can't be overridden ───────────────

def _seed_tutors():
    make_user('visual.physics@x.test', 'tutor', 'Vera Visual', tutor={'expertise': '["Physics"]'})
    make_user('talk.chem@x.test', 'tutor', 'Tom Talk', tutor={'expertise': '["Chemistry"]'})
    make_user('visual.chem@x.test', 'tutor', 'Vic Visual', tutor={'expertise': '["Chemistry"]'})
    import app as A
    with A.app.app_context():
        for email, phil, style in (
                ('visual.physics@x.test', 'I use illustrations, mind maps and visual demonstrations to teach.', 'visual'),
                ('talk.chem@x.test', 'Lessons are a conversation: we discuss and debate every idea out loud.', 'auditory'),
                ('visual.chem@x.test', 'I use illustrations, mind maps and visual demonstrations to teach Chemistry.', 'visual')):
            u = A.User.query.filter_by(email=email).first()
            p = A.TutorProfile.query.filter_by(user_id=u.id).first()
            p.teaching_philosophy, p.teaching_style, p.bio = phil, style, ''
            p.teaching_levels, p.modality = '["secondary"]', 'online'
        A.db.session.commit()


def test_api_hybrid_ranking_respects_subject_filter(client, people, stub, A):
    _seed_tutors()
    r = client.post('/api/match/prompt', json={'message': 'I need a secondary school chemistry tutor. I understand Chemistry better '
                                                          'through diagrams and visual explanations.',
                                               'use_survey_defaults': False}, headers=people['h']['student'])
    d = r.get_json()
    assert r.status_code == 200, d
    names = [m['tutor_name'] for m in d['matches']]
    assert 'Vera Visual' not in names                     # perfect semantic match, wrong subject: excluded
    assert names.index('Vic Visual') < names.index('Tom Talk')
    assert d['matching']['algorithm'] == 'hybrid' and d['matching']['semantic']['applied']
    top = d['matches'][0]
    assert top['semantic']['applied'] and top['base_score'] is not None and 'teaching_approach' in top['breakdown']
    with A.app.app_context():
        log = A.M.RecommendationLog.query.get(d['matching']['recommendation_id'])
        assert log.algorithm == 'hybrid' and log.student_user_id == people['ids']['student']
        assert 'diagram' not in log.results.lower()      # no student text stored
        assert A.M.TutorEmbedding.query.count() >= 2


def test_api_model_failure_still_returns_baseline(client, people, A, monkeypatch):
    _seed_tutors()
    monkeypatch.setattr(A.hybrid_ranker.service, '_embedder', BrokenEmbedder())
    r = client.post('/api/match/prompt', json={'message': 'Secondary chemistry tutor please, I like diagrams and visuals.',
                                               'use_survey_defaults': False}, headers=people['h']['student'])
    d = r.get_json()
    assert r.status_code == 200 and d['matches']
    assert d['matching']['algorithm'] == 'baseline' and d['matching']['semantic']['reason'] == 'model_unavailable'
    assert all(m['match_score'] == m['base_score'] for m in d['matches'])


def test_ab_baseline_share_is_stable(monkeypatch):
    import hybrid_matching as hm
    monkeypatch.setenv('SEMANTIC_AB_BASELINE_SHARE', '0.5')
    picks = [hm.assigned_algorithm(i) for i in range(200)]
    assert picks == [hm.assigned_algorithm(i) for i in range(200)]        # deterministic per student
    assert 60 < picks.count('baseline') < 140
    monkeypatch.setenv('SEMANTIC_AB_BASELINE_SHARE', '0')
    assert hm.assigned_algorithm(1) == 'hybrid'


# ── 11. JWT and authorisation on the new endpoints ──────────────────────────

def test_feedback_requires_student_consent_and_ownership(client, people, stub, A):
    _seed_tutors()
    d = client.post('/api/match/prompt', json={'message': 'Secondary chemistry tutor, I like diagrams.', 'use_survey_defaults': False},
                    headers=people['h']['student']).get_json()
    rec, tutor_id = d['matching']['recommendation_id'], d['matches'][0]['tutor_id']
    body = {'tutor_id': tutor_id, 'recommendation_id': rec, 'suitable': True, 'satisfaction': 5}
    assert client.post('/api/match/feedback', json=body).status_code == 401
    assert client.post('/api/match/feedback', json={**body, 'consent': True}, headers=people['h']['tutor']).status_code == 403
    assert client.post('/api/match/feedback', json=body, headers=people['h']['student']).status_code == 400
    assert client.post('/api/match/feedback', json={**body, 'consent': True}, headers=people['h']['student2']).status_code == 404
    assert client.post('/api/match/feedback', json={**body, 'consent': True, 'satisfaction': 9},
                       headers=people['h']['student']).status_code == 400
    assert client.post('/api/match/feedback', json={**body, 'consent': True}, headers=people['h']['student']).status_code == 201
    ev = client.get('/api/admin/matching/evaluation', headers=people['h']['admin']).get_json()
    assert ev['algorithms']['hybrid']['feedback_count'] == 1 and ev['algorithms']['hybrid']['avg_satisfaction'] == 5
    for who in ('student', 'tutor'):
        assert client.get('/api/admin/matching/evaluation', headers=people['h'][who]).status_code == 403
        assert client.post('/api/admin/matching/precompute', headers=people['h'][who]).status_code == 403
    assert client.get('/api/admin/matching/evaluation').status_code == 401


def test_admin_precompute_and_status(client, people, stub, A):
    _seed_tutors()
    r = client.post('/api/admin/matching/precompute', headers=people['h']['admin']).get_json()
    assert r['with_vector'] == 3
    st = client.get('/api/admin/matching/semantic-status', headers=people['h']['admin']).get_json()
    assert st['stored_tutor_vectors'] == 3
