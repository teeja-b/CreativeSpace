"""
Evaluate embedding models for EduConnect's semantic matching and choose the calibration + weight.

    cd backend
    pip install sentence-transformers            # once (CPU is fine)
    python scripts/evaluate_semantic.py                          # both candidate models
    python scripts/evaluate_semantic.py --models intfloat/multilingual-e5-base --out semantic_eval.md

Uses tests/fixtures/tutors_eval.json (your tutor_profile rows: teaching fields only, no names) and the
labelled queries below. It measures, per model and per language (English, French, Kreol Morisien):

  1. Retrieval quality   MRR, recall@5 and nDCG@5 of the tutors whose OWN description matches the
                         learner type (labels below), over every verified tutor with enough text.
  2. Cross-language      Spearman correlation between the similarity scores of the same need written
     consistency         in English vs French and English vs Kreol (1.0 = the language doesn't matter).
  3. Score distribution  cosine of relevant vs non-relevant pairs -> SEMANTIC_SIM_FLOOR / _CEIL.
  4. Hybrid weight       runs the REAL ml_matcher on matching scenarios, then the hybrid formula for
                         several weights; reports how much the approach-relevant tutors move up and how
                         much base score the new #1 gives up. Recommends the largest weight that keeps
                         the top tutor within MAX_BASE_LOSS points of the baseline #1.
  5. Speed               model load time and per-text embedding time on this machine.

The Kreol queries were written by a non-native writer: add native-speaker phrasings to QUERIES
before relying on the Kreol numbers.
"""
import argparse
import json
import math
import os
import statistics
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)

import semantic_matcher as sm  # noqa: E402

MAX_BASE_LOSS = 8          # points of base score the new #1 may give up vs the baseline #1
WEIGHTS = [0.0, 0.10, 0.15, 0.20, 0.25, 0.30]

# tutor_profile.id values whose own description fits each learner type (from tutors_eval.json)
RELEVANT = {
    'visual':     {14, 21, 34, 47, 48, 54, 62},
    'hands_on':   {15, 22, 25, 31, 40, 41, 46, 70},
    'discussion': {16, 18, 33, 44, 65},
    'patient':    {17, 27, 28, 31, 32, 33, 34, 55, 56, 57, 58, 60},
    'exam':       {23, 26, 29, 35, 43, 53, 55},
}

QUERIES = {
    'visual': {
        'en': 'I understand things much better when the teacher draws diagrams and shows me pictures instead of only talking.',
        'fr': "Je comprends beaucoup mieux quand le professeur fait des schémas et me montre des images au lieu de seulement parler.",
        'mfe': 'Mo konpran pli bien kan profeser la fer desin ek montre mwa bann zimaz, pa zis koze.',
    },
    'hands_on': {
        'en': 'I learn by doing: I need practical activities and to build things myself rather than listen to long explanations.',
        'fr': "J'apprends en faisant : j'ai besoin d'activités pratiques et de construire des choses moi-même plutôt que d'écouter de longues explications.",
        'mfe': 'Mo aprann kan mo fer li mwa-mem: mo bizin aktivite pratik ek konstrir kitsoz, pa ekout bann long explikasion.',
    },
    'discussion': {
        'en': 'I learn best by talking things through and discussing ideas out loud with the teacher.',
        'fr': "J'apprends mieux en parlant et en discutant des idées à voix haute avec le professeur.",
        'mfe': 'Mo aprann pli bien kan mo koze ek diskit bann lide for ar profeser la.',
    },
    'patient': {
        'en': 'I get lost easily, so I need someone patient who explains slowly, step by step, and checks I understand before moving on.',
        'fr': "Je me perds facilement, j'ai besoin de quelqu'un de patient qui explique lentement, étape par étape, et vérifie que j'ai compris.",
        'mfe': 'Mo perdi fasil, mo bizin enn dimounn pasian ki explik dousman, letap par letap, ek ki get si mo finn konpran avan kontinie.',
    },
    'exam': {
        'en': 'My exams are soon and I want to practise lots of past papers and learn exam technique.',
        'fr': "Mes examens arrivent bientôt et je veux faire beaucoup d'annales et apprendre la technique d'examen.",
        'mfe': 'Mo egzamen pe vini byento, mo anvi pratik boukou past papers ek aprann teknik egzamen.',
    },
}

# Matching scenarios for the weight study: real ml_matcher filters + base score, then the hybrid formula.
SCENARIOS = [
    ({'preferred_subjects': ['mathematics'], 'academic_level': 'secondary'}, 'visual'),
    ({'preferred_subjects': ['mathematics'], 'academic_level': 'a-level', 'exam_board': 'cambridge'}, 'visual'),
    ({'preferred_subjects': ['mathematics'], 'academic_level': 'secondary'}, 'patient'),
    ({'preferred_subjects': ['science'], 'academic_level': 'secondary'}, 'hands_on'),
    ({'preferred_subjects': ['english'], 'academic_level': 'secondary'}, 'discussion'),
    ({'preferred_subjects': ['physics'], 'academic_level': 'a-level'}, 'exam'),
    ({'preferred_subjects': ['computer science'], 'academic_level': 'university'}, 'hands_on'),
    ({'preferred_subjects': ['chemistry'], 'academic_level': 'secondary'}, 'exam'),
]


def load_tutors():
    rows = json.load(open(os.path.join(BACKEND, 'tests', 'fixtures', 'tutors_eval.json')))
    return [r for r in rows if r.get('verified')]


def _jl(v):
    try:
        x = json.loads(v) if isinstance(v, str) else v
        return x if isinstance(x, (list, dict)) else []
    except (TypeError, ValueError):
        return []


def matcher_dict(r):
    return {'id': r['user_id'], 'name': f"Tutor {r['id']}", 'expertise': _jl(r['expertise']), 'languages': _jl(r['languages']),
            'availability': _jl(r['availability']) or {}, 'rating': r['rating'] if r['rating'] else None,
            'total_sessions': r['total_sessions'] or 0, 'teaching_levels': _jl(r['teaching_levels']),
            'exam_boards': _jl(r['exam_boards']), 'topics': _jl(r['topics']), 'price_currency': r['price_currency'],
            'modality': r['modality'], 'location': r['location'], 'gender': '', 'teaching_style': r['teaching_style'],
            'bio': r['bio'] or '', 'hourly_rate': r['hourly_rate'], 'years_experience': r['years_experience'],
            'education': r['education'] or '', 'certifications': r['certifications'] or '',
            'specializations': r['specializations'] or '', 'teaching_philosophy': r['teaching_philosophy'] or '',
            'support_needs': _jl(r['support_needs']), 'course_titles': [], 'course_levels': []}


def spearman(a, b):
    def ranks(x):
        order = sorted(range(len(x)), key=lambda i: x[i])
        r = [0.0] * len(x)
        for pos, i in enumerate(order):
            r[i] = pos
        return r
    ra, rb = ranks(a), ranks(b)
    ma, mb = statistics.mean(ra), statistics.mean(rb)
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    den = math.sqrt(sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb))
    return num / den if den else 0.0


def ndcg_at(ranked, relevant, k=5):
    dcg = sum(1 / math.log2(i + 2) for i, t in enumerate(ranked[:k]) if t in relevant)
    ideal = sum(1 / math.log2(i + 2) for i in range(min(k, len(relevant))))
    return dcg / ideal if ideal else 0.0


def evaluate_model(name, embedder, tutors, min_chars):
    cfg = {**sm.config(), 'model': name, 'min_tutor_chars': min_chars}
    texts = {r['id']: sm.tutor_approach_text(r) for r in tutors if sm.tutor_has_enough_text(r, min_chars)}
    ids = sorted(texts)
    t0 = time.time()
    tv = embedder.embed([texts[i] for i in ids], kind='passage')
    embed_time = (time.time() - t0) / max(1, len(ids))
    tvec = dict(zip(ids, tv))
    res = {'model': name, 'tutors_scored': len(ids), 'ms_per_tutor_text': round(embed_time * 1000, 1),
           'per_language': {}, 'cross_language': {}, 'distribution': {}}
    sims_by = {}
    rel_sims, non_sims = [], []
    for concept, langs in QUERIES.items():
        rel = RELEVANT[concept] & set(ids)
        for lang, q in langs.items():
            qv = embedder.embed([q], kind='query')[0]
            sims = {i: sm.cosine(qv, tvec[i]) for i in ids}
            sims_by[(concept, lang)] = [sims[i] for i in ids]
            ranked = sorted(ids, key=lambda i: -sims[i])
            first = next((p for p, t in enumerate(ranked) if t in rel), None)
            m = res['per_language'].setdefault(lang, {'mrr': [], 'recall5': [], 'ndcg5': []})
            m['mrr'].append(1 / (first + 1) if first is not None else 0)
            m['recall5'].append(len(set(ranked[:5]) & rel) / min(5, len(rel)) if rel else 0)
            m['ndcg5'].append(ndcg_at(ranked, rel))
            if lang == 'en':
                rel_sims += [sims[i] for i in rel]
                non_sims += [sims[i] for i in ids if i not in rel]
    for lang, m in res['per_language'].items():
        res['per_language'][lang] = {k: round(statistics.mean(v), 3) for k, v in m.items()}
    for other in ('fr', 'mfe'):
        res['cross_language'][f'en_vs_{other}'] = round(statistics.mean(
            spearman(sims_by[(c, 'en')], sims_by[(c, other)]) for c in QUERIES), 3)
    rel_sims.sort(); non_sims.sort()

    def pct(x, p):
        return x[min(len(x) - 1, int(p * len(x)))] if x else None
    res['distribution'] = {
        'relevant_mean': round(statistics.mean(rel_sims), 3), 'non_relevant_mean': round(statistics.mean(non_sims), 3),
        'suggested_floor': round(pct(non_sims, 0.5), 3), 'suggested_ceil': round(pct(rel_sims, 0.9), 3),
        'separation': round(statistics.mean(rel_sims) - statistics.mean(non_sims), 3),
    }
    return res, tvec


def weight_study(name, embedder, tutors, tvec, floor, ceil):
    from ml_matcher import RLTutorMatchingSystem
    rl = RLTutorMatchingSystem()
    by_user = {r['user_id']: r for r in tutors}
    tlist = [matcher_dict(r) for r in tutors]
    rows = []
    for w in WEIGHTS:
        gains, losses, moved = [], [], []
        for profile, concept in SCENARIOS:
            matches = rl.match_student_to_tutors(None, profile, tlist, use_rl=False)
            if len(matches) < 2:
                continue
            rel = RELEVANT[concept]
            qv = embedder.embed([QUERIES[concept]['en']], kind='query')[0]
            base_rank = [by_user[m['tutor_id']]['id'] for m in matches]
            scored = []
            for m in matches:
                pid = by_user[m['tutor_id']]['id']
                sim = sm.cosine(qv, tvec[pid]) if pid in tvec else None
                sem = sm.normalise_similarity(sim, floor, ceil)
                scored.append((sm.hybrid_score(m['match_score'], sem, w), m['match_score'], pid))
            scored.sort(key=lambda x: (-x[0], -x[1]))
            hyb_rank = [p for _, _, p in scored]
            gains.append(ndcg_at(hyb_rank, rel) - ndcg_at(base_rank, rel))
            losses.append(matches[0]['match_score'] - scored[0][1])
            moved.append(sum(1 for a, b in zip(base_rank[:5], hyb_rank[:5]) if a != b))
        rows.append({'weight': w, 'scenarios': len(gains), 'ndcg5_gain': round(statistics.mean(gains), 3),
                     'max_top1_base_loss': max(losses) if losses else 0,
                     'avg_top5_positions_changed': round(statistics.mean(moved), 2)})
    # smallest weight that captures >= 90% of the best gain within the base-score loss limit
    ok = [r for r in rows if r['max_top1_base_loss'] <= MAX_BASE_LOSS and r['ndcg5_gain'] > 0]
    best = None
    if ok:
        top = max(r['ndcg5_gain'] for r in ok)
        best = min((r for r in ok if r['ndcg5_gain'] >= 0.9 * top), key=lambda r: r['weight'])
    return rows, best


def compare_rankings(embedder, tutors, tvec, floor, ceil, weight):
    """Original vs hybrid top 5 for every scenario (tutor_profile ids; * = approach-relevant)."""
    from ml_matcher import RLTutorMatchingSystem
    rl = RLTutorMatchingSystem()
    by_user = {r['user_id']: r for r in tutors}
    tlist = [matcher_dict(r) for r in tutors]
    out = []
    for profile, concept in SCENARIOS:
        matches = rl.match_student_to_tutors(None, profile, tlist, use_rl=False)
        qv = embedder.embed([QUERIES[concept]['en']], kind='query')[0]
        rel = RELEVANT[concept]
        rows = []
        for m in matches:
            pid = by_user[m['tutor_id']]['id']
            sem = sm.normalise_similarity(sm.cosine(qv, tvec[pid]) if pid in tvec else None, floor, ceil)
            rows.append((pid, m['match_score'], round(sm.hybrid_score(m['match_score'], sem, weight) * 100)))
        hyb = sorted(rows, key=lambda r: (-r[2], -r[1]))
        fmt = lambda r: f"{r[0]}{'*' if r[0] in rel else ''} ({r[1]}" + (f'->{r[2]})' if r[2] != r[1] else ')')
        out.append({'scenario': f"{profile.get('preferred_subjects', [''])[0]} {profile.get('academic_level', '')} "
                                f"{profile.get('exam_board', '')} + {concept}".replace('  ', ' '),
                    'eligible': len(rows), 'baseline': ', '.join(fmt(r) for r in rows[:5]),
                    'hybrid': ', '.join(fmt(r) for r in hyb[:5]),
                    'relevant_in_top5': (sum(1 for r in rows[:5] if r[0] in rel), sum(1 for r in hyb[:5] if r[0] in rel))})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--models', nargs='+', default=list(sm.MODEL_PRESETS))
    ap.add_argument('--out', default='semantic_eval.md')
    ap.add_argument('--stub', action='store_true', help='self-test with the test suite stand-in embedder')
    a = ap.parse_args()
    tutors = load_tutors()
    min_chars = sm.config()['min_tutor_chars']
    report = []
    for name in a.models:
        if a.stub:
            sys.path.insert(0, os.path.join(BACKEND, 'tests'))
            from test_semantic import ConceptEmbedder
            emb, load_s = ConceptEmbedder(), 0.0
        else:
            meta = sm.load_model_metadata(name)   # a folder trained with scripts/semantic_training
            qp, pp = ((meta.get('query_prefix', ''), meta.get('passage_prefix', '')) if meta
                      else sm.MODEL_PRESETS.get(name, ('', '', 0, 0))[:2])
            emb = sm.SentenceTransformerEmbedder(name, qp, pp)
            t0 = time.time()
            emb.embed(['warm up'], kind='query')
            load_s = time.time() - t0
        res, tvec = evaluate_model(name, emb, tutors, min_chars)
        res['load_seconds'] = round(load_s, 1)
        d = res['distribution']
        rows, best = weight_study(name, emb, tutors, tvec, d['suggested_floor'], d['suggested_ceil'])
        res['weights'], res['recommended'] = rows, best
        if best:
            res['comparison'] = compare_rankings(emb, tutors, tvec, d['suggested_floor'], d['suggested_ceil'], best['weight'])
        report.append(res)
        print(json.dumps(res, indent=2, ensure_ascii=False))

    lines = ['# Semantic matching evaluation', '',
             f'{len(tutors)} verified tutors from tests/fixtures/tutors_eval.json; '
             f'{sum(len(v) for v in QUERIES.values())} queries (5 learner types x EN/FR/Kreol).', '']
    for r in report:
        lines += [f"## {r['model']}", '', f"Load {r['load_seconds']} s · {r['ms_per_tutor_text']} ms per tutor text · "
                  f"{r['tutors_scored']} tutors with enough text", '',
                  '| Language | MRR | Recall@5 | nDCG@5 |', '|---|---|---|---|']
        for lang in ('en', 'fr', 'mfe'):
            m = r['per_language'][lang]
            lines.append(f"| {lang} | {m['mrr']} | {m['recall5']} | {m['ndcg5']} |")
        d = r['distribution']
        lines += ['', f"Cross-language rank agreement (Spearman): EN-FR {r['cross_language']['en_vs_fr']}, "
                      f"EN-Kreol {r['cross_language']['en_vs_mfe']}", '',
                  f"Cosine: relevant {d['relevant_mean']}, non-relevant {d['non_relevant_mean']}, separation {d['separation']} "
                  f"-> SEMANTIC_SIM_FLOOR={d['suggested_floor']} SEMANTIC_SIM_CEIL={d['suggested_ceil']}", '',
                  '| Weight | nDCG@5 gain | Max #1 base-score loss | Top-5 positions changed |', '|---|---|---|---|']
        for w in r['weights']:
            lines.append(f"| {w['weight']} | {w['ndcg5_gain']} | {w['max_top1_base_loss']} | {w['avg_top5_positions_changed']} |")
        lines += ['', f"Recommended SEMANTIC_WEIGHT: {r['recommended']['weight'] if r['recommended'] else 'none (no weight improved results within the loss limit)'}", '']
        if r.get('comparison'):
            lines += [f"Original vs hybrid top 5 at weight {r['recommended']['weight']} (tutor_profile id, * = teaching approach "
                      "matches the learner type, (base->hybrid score)):", '',
                      '| Scenario | Eligible | Original | Hybrid | Relevant in top 5 |', '|---|---|---|---|---|']
            for c in r['comparison']:
                lines.append(f"| {c['scenario']} | {c['eligible']} | {c['baseline']} | {c['hybrid']} | "
                             f"{c['relevant_in_top5'][0]} -> {c['relevant_in_top5'][1]} |")
            lines.append('')
    open(a.out, 'w', encoding='utf-8').write('\n'.join(lines))
    print(f'\nReport written to {a.out}')


if __name__ == '__main__':
    main()
