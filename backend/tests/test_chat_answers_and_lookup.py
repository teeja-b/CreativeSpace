"""
AI chat: (1) a subject question gets a short answer followed by tutors from the real matching
system; (2) a tutor asked for by name is looked up directly (never replaced by recommendations),
with clarification when several tutors share the name and a clear "not found" otherwise.
"""
import pytest

import ai_prompt_matcher as apm
import chat_matcher
from conftest import make_user

PHOTO = ('Photosynthesis is the process through which plants use sunlight, water and carbon dioxide to produce '
         'glucose and oxygen. It allows plants to make their own food and is essential for life on Earth.')


def _interp(extra):
    return lambda m, requirements=None, last_question_field=None: ({**apm.empty_requirements(), **extra}, 'ai')


# ── unit level (no database) ────────────────────────────────────────────────

def test_short_answer_then_tutors_when_level_known():
    calls = []

    def run_match(req):
        calls.append(dict(req))
        return {}, [], {}
    out = chat_matcher.process_turn(
        'Can you explain photosynthesis?', {**apm.empty_requirements(), 'level': 'secondary'}, {},
        interpret=_interp({'subjects': ['biology'], 'topics': ['photosynthesis'], 'intent': 'general_question'}),
        run_match=run_match, explain=lambda *a: ([], 'none'),
        answer=lambda q: {'answer': PHOTO, 'subject': 'biology'})
    assert out['general_question'] is True
    assert calls and calls[0]['subjects'] == ['biology']          # the existing matching ran for Biology
    assert calls[0]['topics'] == []                               # the question's topic is not a hard filter
    text = out['messages'][0]['text']
    assert text.startswith('Photosynthesis is the process')
    assert 'Would you like to connect with a Biology tutor' in text


def test_short_answer_then_level_question_when_level_unknown():
    out = chat_matcher.process_turn(
        'What is photosynthesis?', apm.empty_requirements(), {},
        interpret=_interp({'subjects': ['biology'], 'intent': 'general_question'}),
        run_match=lambda r: pytest.fail('must ask the level first'), explain=lambda *a: ([], 'none'),
        answer=lambda q: {'answer': PHOTO, 'subject': 'biology'})
    msg = out['messages'][0]
    assert msg['kind'] == 'clarification' and msg['payload']['field'] == 'level'
    assert msg['text'].startswith('Photosynthesis is the process') and 'Biology tutor' in msg['text']
    assert out['requirements']['subjects'] == ['biology']


def test_answer_failure_still_offers_tutors_and_no_subject_asks():
    out = chat_matcher.process_turn(
        'What is photosynthesis?', {**apm.empty_requirements(), 'level': 'secondary'}, {},
        interpret=_interp({'subjects': ['biology'], 'intent': 'general_question'}),
        run_match=lambda r: ({}, [], {}), explain=lambda *a: ([], 'none'),
        answer=lambda q: (_ for _ in ()).throw(TimeoutError()))
    assert "can't give a quick answer" in out['messages'][0]['text'] and 'Biology tutor' in out['messages'][0]['text']
    out = chat_matcher.process_turn(
        'Why is the sky blue?', apm.empty_requirements(), {},
        interpret=_interp({'intent': 'general_question'}),
        run_match=lambda r: pytest.fail('no subject: nothing to search'), explain=lambda *a: ([], 'none'),
        answer=lambda q: {'answer': 'Sunlight scatters off air molecules.', 'subject': None})
    assert 'Tell me the subject and your level' in out['messages'][0]['text']


@pytest.mark.parametrize('text', [
    'Some text. ' * 30,
    'One. Two. Three. Four. Five.',
    '**Photosynthesis** is ### how plants make food: https://example.com/x',
])
def test_answers_are_kept_short(text):
    a = apm.clean_short_answer(text)
    assert len(a) <= 423 and a.count('.') <= 4 and 'http' not in a and '*' not in a and '#' not in a


@pytest.mark.parametrize('msg,name,strong', [
    ('I want to book a session with Mr Sharma.', 'Sharma', True),
    ('Is Mrs Devi-Ramsamy available tomorrow?', 'Devi-Ramsamy', True),
    ('tutor called Jean Paul for maths', 'Jean Paul', True),
    ('Mo bizin enn leson ar Madame Leela', 'Leela', True),
    ('book a session with Priya please', 'Priya', False),
    ('I need a session with someone patient', None, False),
])
def test_name_extraction(msg, name, strong):
    e = apm.interpret_with_keywords(msg)
    assert e['tutor_name'] == name and e['tutor_name_strong'] == strong
    if strong:
        assert e['intent'] == 'tutor_lookup'


def test_name_lookup_overrides_recommendations():
    sharma = {'tutor_id': 7, 'tutor_name': 'Ravi Sharma', 'expertise': ['Physics']}
    out = chat_matcher.process_turn(
        'I want to book a session with Mr Sharma', {**apm.empty_requirements(), 'subjects': ['physics'], 'level': 'secondary'}, {},
        interpret=_interp({'intent': 'tutor_lookup', 'tutor_name': 'Sharma', 'tutor_name_strong': True}),
        run_match=lambda r: pytest.fail('a name search must not run recommendations'),
        explain=lambda *a: ([], 'none'), lookup=lambda n: [sharma] if n == 'Sharma' else [])
    m = out['messages'][0]
    assert out['tutor_lookup'] and m['kind'] == 'results'
    assert [x['tutor_id'] for x in m['payload']['groups'][0]['matches']] == [7]


def test_name_not_found_and_weak_names_fall_through():
    out = chat_matcher.process_turn(
        'Book with Mr Nobody', apm.empty_requirements(), {},
        interpret=_interp({'intent': 'tutor_lookup', 'tutor_name': 'Nobody', 'tutor_name_strong': True}),
        run_match=lambda r: pytest.fail('no recommendations instead'), explain=lambda *a: ([], 'none'),
        lookup=lambda n: [])
    assert "couldn't find a tutor called Nobody" in out['messages'][0]['text']
    # "a session with Priya" is not certainly a name: with no such tutor the normal flow continues
    out = chat_matcher.process_turn(
        'book a session with Priya', apm.empty_requirements(), {},
        interpret=_interp({'tutor_name': 'Priya', 'tutor_name_strong': False, 'intent': 'find_tutor'}),
        run_match=lambda r: ({}, [], {}), explain=lambda *a: ([], 'none'), lookup=lambda n: [])
    assert not out.get('tutor_lookup')


def test_several_tutors_with_the_name_ask_which_one():
    a = {'tutor_id': 1, 'tutor_name': 'Ravi Sharma', 'expertise': ['Physics']}
    b = {'tutor_id': 2, 'tutor_name': 'Anita Sharma', 'expertise': ['Mathematics']}
    look = lambda n: [a, b] if n == 'Sharma' else ([a] if n == 'Ravi Sharma' else [])
    out = chat_matcher.process_turn(
        'session with Mr Sharma', apm.empty_requirements(), {},
        interpret=_interp({'intent': 'tutor_lookup', 'tutor_name': 'Sharma', 'tutor_name_strong': True}),
        run_match=lambda r: pytest.fail('no'), explain=lambda *a: ([], 'none'), lookup=look)
    m = out['messages'][0]
    assert m['kind'] == 'clarification' and m['payload']['options'] == ['Ravi Sharma (Physics)', 'Anita Sharma (Mathematics)']
    out2 = chat_matcher.process_turn(
        'Ravi Sharma (Physics)', out['requirements'], out['state'],
        interpret=_interp({}), run_match=lambda r: pytest.fail('no'), explain=lambda *a: ([], 'none'), lookup=look)
    assert [x['tutor_id'] for x in out2['messages'][0]['payload']['groups'][0]['matches']] == [1]


# ── through the real app (database, JWT, verified tutors only) ──────────────

def _tutor(email, name, verified=True, subject='Physics'):
    import app as A
    uid = make_user(email, 'tutor', name, tutor={'expertise': f'["{subject}"]'})
    with A.app.app_context():
        p = A.TutorProfile.query.filter_by(user_id=uid).first()
        p.verified = verified
        A.db.session.commit()
    return uid


def _chat(client, h, text):
    conv = client.post('/api/chat/conversations', headers=h).get_json()['conversation']
    r = client.post(f"/api/chat/conversations/{conv['id']}/messages", json={'message': text}, headers=h)
    assert r.status_code == 200, r.get_json()
    return r.get_json()


def _assistant(d):
    return [m for m in d.get('messages', d.get('conversation', {}).get('messages', [])) if m['role'] == 'assistant'][-1]


def test_api_direct_name_search(client, people, monkeypatch):
    import app as A
    monkeypatch.setattr(A.ai_prompt_matcher, 'ai_available', lambda: False)    # keyword path, deterministic
    rid = _tutor('ravi.sharma@x.test', 'Ravi Sharma')
    _tutor('hidden.sharma@x.test', 'Kiran Sharma', verified=False)           # never shown to students
    _tutor('anita.devi@x.test', 'Anita Devi', subject='Mathematics')
    d = _chat(client, people['h']['student'], 'I want to book a session with Mr Sharma.')
    msg = _assistant(d)
    names = [m['tutor_name'] for g in msg['payload']['groups'] for m in g['matches']]
    assert names == ['Ravi Sharma'] and msg['payload']['groups'][0]['matches'][0]['tutor_id'] == rid
    d = _chat(client, people['h']['student'], 'Can I book a lesson with Mr Shrama?')     # typo still finds him
    assert [m['tutor_name'] for g in _assistant(d)['payload']['groups'] for m in g['matches']] == ['Ravi Sharma']
    d = _chat(client, people['h']['student'], 'I want a session with Mr Nobodyhere')
    assert "couldn't find a tutor called Nobodyhere" in _assistant(d)['text']


def test_api_question_gets_short_answer_then_matching_tutors(client, people, monkeypatch):
    import app as A
    _tutor('bio@x.test', 'Bella Bio', subject='Biology')
    with A.app.app_context():
        u = A.User.query.filter_by(email='bio@x.test').first()
        p = A.TutorProfile.query.filter_by(user_id=u.id).first()
        p.teaching_levels, p.modality = '["secondary"]', 'online'
        A.db.session.commit()
    monkeypatch.setattr(A.ai_prompt_matcher, 'ai_available', lambda: False)
    monkeypatch.setattr(A.ai_prompt_matcher, 'short_answer', lambda q: {'answer': PHOTO, 'subject': 'biology'})
    d = _chat(client, people['h']['student'], 'Can you explain photosynthesis for my secondary biology class?')
    msg = _assistant(d)
    assert msg['text'].startswith('Photosynthesis is the process') and 'Biology tutor' in msg['text']
    names = [m['tutor_name'] for g in msg['payload'].get('groups', []) for m in g['matches']]
    assert 'Bella Bio' in names
