"""
Real-model checks (slow, downloads the model once). Run with:
    SEMANTIC_REAL_MODEL_TESTS=1 python -m pytest -q tests/test_semantic_real_model.py
"""
import os

import pytest

import semantic_matcher as sm

pytestmark = pytest.mark.skipif(os.getenv('SEMANTIC_REAL_MODEL_TESTS') != '1',
                                reason='set SEMANTIC_REAL_MODEL_TESTS=1 (needs sentence-transformers + model download)')


class Mem:
    def __init__(self):
        self.d = {}

    def get_many(self, ids, model):
        return {i: self.d[(i, model)] for i in ids if (i, model) in self.d}

    def put(self, i, model, h, v):
        self.d[(i, model)] = (h, v)


@pytest.fixture(scope='module')
def svc():
    s = sm.SemanticService(Mem())
    s.warm(sm.config())
    return s


def _t(pid, phil, base):
    return {'tutor_profile_id': pid, 'tutor_id': pid, 'tutor_name': f'T{pid}', 'teaching_style': 'adaptive',
            'teaching_philosophy': phil, 'bio': '', 'support_needs': [], 'match_score': base, 'breakdown': {},
            'verification': {'status': 'verified'}}


@pytest.mark.parametrize('needs', [
    'I understand Chemistry better through diagrams and visual explanations.',
    "Je comprends mieux la chimie avec des schémas et des explications visuelles.",
])
def test_brief_example_visual_tutor_ranks_first(svc, needs):
    cfg = sm.config()
    ms = [_t(1, 'Lessons are a conversation: we discuss and debate every idea out loud before writing.', 80),
          _t(2, 'I use illustrations, mind maps and visual demonstrations to teach Chemistry.', 78),
          _t(3, 'We drill past papers under timed exam conditions every week.', 79)]
    out, status = svc.rerank(ms, {'learning_needs': needs}, cfg)
    assert status['applied']
    sims = {m['tutor_profile_id']: m['semantic']['similarity'] for m in out}
    assert sims[2] == max(sims.values())
    assert out[0]['tutor_profile_id'] == 2


def test_incompatible_tutor_never_reaches_reranking(svc):
    """Semantic re-ranking only sees tutors ml_matcher already found eligible: a Physics tutor with a
    perfect approach match is filtered out before this step for a Chemistry request."""
    from ml_matcher import RLTutorMatchingSystem
    rl = RLTutorMatchingSystem()
    base = {'languages': ['English'], 'availability': {}, 'rating': 4.5, 'total_sessions': 10, 'teaching_levels': ['secondary'],
            'exam_boards': [], 'topics': [], 'price_currency': 'MUR', 'modality': 'online', 'location': None, 'gender': '',
            'bio': '', 'hourly_rate': 500, 'years_experience': '5', 'education': '', 'certifications': '', 'specializations': '',
            'support_needs': [], 'course_titles': [], 'course_levels': []}
    tutors = [{**base, 'id': 1, 'name': 'Physics', 'expertise': ['Physics'], 'teaching_style': 'visual',
               'teaching_philosophy': 'I use illustrations, mind maps and visual demonstrations.'},
              {**base, 'id': 2, 'name': 'Chem', 'expertise': ['Chemistry'], 'teaching_style': 'auditory',
               'teaching_philosophy': 'We talk ideas through in discussion.'}]
    matches = rl.match_student_to_tutors(None, {'preferred_subjects': ['chemistry'], 'academic_level': 'secondary'},
                                         tutors, use_rl=False)
    for m in matches:
        m['tutor_profile_id'] = m['tutor_id']
        m.update({k: v for t in tutors if t['id'] == m['tutor_id'] for k, v in t.items() if k in ('teaching_style', 'teaching_philosophy', 'bio')})
    out, _ = svc.rerank(matches, {'learning_needs': 'I learn with diagrams and visual explanations'}, sm.config())
    assert [m['tutor_id'] for m in out] == [2]
