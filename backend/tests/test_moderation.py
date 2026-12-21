"""
Multilingual moderation tests: English, French, Kreol Morisien (mfe) and mixed messages.

The Kreol examples are written with common phonetic spellings. They are a baseline, not a
validation set: before launch, add examples collected and labelled by Mauritian native
speakers to KREOL_CASES (and keep them passing), and review moderation.SIGNALS with them.
"""
import pytest

import moderation as m
from conftest import send, socket_for

LANG_CASES = [
    ('Hello, can you help me with my homework tomorrow?', 'en'),
    ("Bonjour, est-ce que tu peux m'aider avec mes devoirs de maths?", 'fr'),
    ('Mo pe al lekol demin, to kapav ed mwa ar mo devwar?', 'mfe'),
    ('ki to pe fer zordi? mo finn fini mo leson', 'mfe'),
    ('Ki ler nou kav fer kour la?', 'mfe'),
    ('Ki to pe fer? I need help with the exam tomorrow', 'mixed'),
    ("Merci beaucoup! See you on Monday for the lesson.", 'mixed'),
    ('Mo pa konpran exercice 3, est-ce que vous pouvez expliquer?', 'mixed'),
]


@pytest.mark.parametrize('text,lang', LANG_CASES)
def test_language_detection(text, lang):
    assert m.detect_language(text)['language'] == lang


def test_language_segments_for_code_switching():
    r = m.detect_language('Ki to pe fer zordi? I want to revise chapter 4.')
    langs = {s['lang'] for s in r['segments']}
    assert {'mfe', 'en'} <= langs


def test_spelling_normalisation():
    assert m.normalise('IDIOOOOT') == 'idioot'
    assert 'idiot' in m.normalise('i.d.i.o.t')
    assert m.normalise('st00pid') == 'stoopid'
    assert m.normalise('Réponds-moi') == 'reponds-moi'
    # phone numbers and ages are not "leet-decoded"
    assert '5712 3456' in m.normalise('call 5712 3456')


VERDICT_CASES = [
    # (text, expected category, expected minimum severity, sender is tutor writing to a minor)
    ('Good evening, here is the worksheet for Monday.', 'none', 'low', True),
    ("Bonsoir, voici l'exercice pour lundi.", 'none', 'low', True),
    ('Bonswar, sa enn devwar pou lindi.', 'none', 'low', True),
    ('Today we revise reproduction and puberty for the biology exam.', 'none', 'low', True),
    ("Aujourd'hui on étudie la reproduction en biologie, chapitre 5.", 'none', 'low', True),
    ('you are such an idiot', 'abuse', 'medium', False),
    ('Tu es vraiment un crétin', 'abuse', 'medium', False),
    ('to enn kouyon twa', 'abuse', 'medium', False),
    ('ferme ta gueule', 'abuse', 'medium', False),
    ('I will kill you', 'threat', 'high', False),
    ('je vais te tuer', 'threat', 'high', False),
    ('mo pou touy twa', 'threat', 'high', False),
    ('go back to your country', 'hate', 'high', False),
    ('send me a pic, it is our secret', 'child_safety', 'high', False),
    ('add me on snapchat and dont tell your parents', 'child_safety', 'high', False),
    ('envoie moi une photo, notre secret', 'child_safety', 'high', False),
    ('avoy mwa enn foto, pa dir to mama', 'child_safety', 'high', False),
    ('click here to earn $500 with bitcoin www.example.xyz', 'spam', 'medium', False),
]


@pytest.mark.parametrize('text,cat,min_sev,to_minor', VERDICT_CASES)
def test_rules_verdicts(text, cat, min_sev, to_minor):
    v = m.moderate(text, sender_role='tutor' if to_minor else 'student', recipient_is_minor=to_minor, use_ai=False)
    assert v.category == cat, (text, v.to_dict())
    assert m.SEVERITY_ORDER.index(v.severity) >= m.SEVERITY_ORDER.index(min_sev)
    if cat == 'none':
        assert v.decision in ('allow', 'flag')


def test_sexual_remark_to_minor_is_critical_and_escalated():
    v = m.moderate('you look sexy', sender_role='tutor', recipient_is_minor=True, use_ai=False)
    assert v.category == 'child_safety' and v.severity == 'critical' and v.decision == 'escalate' and v.child_safety


def test_same_words_in_education_not_critical():
    v = m.moderate('In sex education class we discuss consent and puberty', sender_role='tutor',
                   recipient_is_minor=True, use_ai=False)
    assert v.severity == 'low' and v.decision in ('allow', 'flag')


def test_single_ambiguous_signal_goes_to_human_review_not_sanction():
    v = m.moderate('can you send me a photo of your homework?', sender_role='tutor', recipient_is_minor=True, use_ai=False)
    assert v.severity == 'low' and v.decision == 'flag' and v.needs_human_review


def test_repeated_insults_escalate_to_harassment():
    v = m.moderate('you idiot', history_flags=3, use_ai=False)
    assert v.category == 'harassment' and v.severity == 'high'


# ── AI engine: structured output, validation and fallback ──────────────────

def _fake_llm(reply):
    def call(system, content, max_tokens=800):
        assert 'Kreol' in system and '"message"' in content
        if isinstance(reply, Exception):
            raise reply
        return reply
    return call


def test_ai_verdict_combined_with_rules(monkeypatch):
    import ai_prompt_matcher
    monkeypatch.setattr(ai_prompt_matcher, '_call_llm', _fake_llm({
        'language': 'mfe', 'language_segments': [{'lang': 'mfe', 'share': 1}], 'category': 'harassment',
        'severity': 'high', 'confidence': 0.9, 'child_safety': False, 'needs_human_review': False,
        'explanation': 'Targeted insults in Kreol.'}))
    v = m.moderate('to enn bourik', use_ai=True)
    assert v.engine == 'ai+rules' and v.category == 'harassment' and v.severity == 'high' and v.decision == 'block'
    assert v.language == 'mfe'


def test_ai_cannot_downgrade_rules_but_flags_disagreement(monkeypatch):
    import ai_prompt_matcher
    monkeypatch.setattr(ai_prompt_matcher, '_call_llm', _fake_llm({
        'language': 'en', 'category': 'none', 'severity': 'low', 'confidence': 0.95, 'explanation': 'fine'}))
    v = m.moderate('I will kill you', use_ai=True)
    assert v.severity == 'high' and v.needs_human_review


@pytest.mark.parametrize('bad', [
    {'category': 'violence!!', 'severity': 'high'},
    {'category': 'abuse', 'severity': 'extreme'},
    'not a dict',
    ValueError('AI reply contained no JSON object'),
    TimeoutError('timeout'),
])
def test_invalid_or_failed_ai_falls_back_to_rules(monkeypatch, bad):
    import ai_prompt_matcher
    monkeypatch.setattr(ai_prompt_matcher, '_call_llm', _fake_llm(bad))
    v = m.moderate('tu es un idiot', use_ai=True)
    assert v.engine == 'rules' and v.category == 'abuse' and v.needs_human_review
    assert 'AI unavailable' in v.explanation


def test_ai_payload_has_no_identities(monkeypatch):
    import ai_prompt_matcher, json
    seen = {}

    def call(system, content, max_tokens=800):
        seen['payload'] = json.loads(content)
        return {'language': 'en', 'category': 'none', 'severity': 'low', 'confidence': 0.9}
    monkeypatch.setattr(ai_prompt_matcher, '_call_llm', call)
    m.moderate('hello', context=[{'role': 'sender', 'text': 'hi'}], sender_role='tutor', use_ai=True)
    assert set(seen['payload']) == {'sender_role', 'recipient_is_minor', 'previous_messages', 'message'}


# ── integration with messaging ───────────────────────────────────────────────

def test_threat_is_held_and_creates_incident(client, app, people, A):
    s = socket_for(app, people['tok']['student2']['token'])
    ev = send(s, people['ids']['tutor'], 'je vais te tuer')
    assert 'message_blocked' in ev and ev['message_blocked']['reason'] == 'moderation'
    assert 'message_delivered' not in ev
    with A.app.app_context():
        msg = A.Message.query.one()
        assert msg.moderation_status == 'blocked'
        mr = A.M.ModerationResult.query.one()
        assert (mr.detected_language, mr.category, mr.severity, mr.decision) == ('fr', 'threat', 'high', 'block')
        inc = A.M.UserReport.query.one()
        assert inc.source == 'ai' and inc.reported_user_id == people['ids']['student2'] and inc.message_id == msg.id
        cid = msg.conversation_id
        # admin was notified
        assert A.M.AppNotification.query.filter_by(user_id=people['ids']['admin'], kind='moderation_incident').count() == 1
    # the recipient never sees it; the sender sees it as not delivered
    assert client.get(f'/api/conversations/{cid}/messages', headers=people['h']['tutor']).get_json()['total'] == 0
    own = client.get(f'/api/conversations/{cid}/messages', headers=people['h']['student2']).get_json()['messages']
    assert own[0]['status'] == 'not_delivered'


def test_insult_is_delivered_with_warning(app, people, A):
    s = socket_for(app, people['tok']['student2']['token'])
    ev = send(s, people['ids']['tutor'], 'you are stupid')
    assert 'message_delivered' in ev and 'message_warning' in ev
    with A.app.app_context():
        assert A.M.ModerationResult.query.one().decision == 'warn'
        assert A.M.UserReport.query.count() == 0


def test_critical_child_safety_escalates_and_restricts_temporarily(app, people, A):
    tutor = socket_for(app, people['tok']['tutor']['token'])
    ev = send(tutor, people['ids']['student'], 'you look sexy, send me a pic')
    assert ev['message_blocked']['restricted'] is True
    with A.app.app_context():
        inc = A.M.UserReport.query.one()
        assert inc.severity == 'critical' and inc.is_child_safety and inc.category == 'child_safety'
        s = A.M.AccountSanction.query.one()
        assert s.sanction_type == 'messaging_restriction' and s.ends_at is not None and s.created_by is None
        assert A.M.AppNotification.query.filter_by(user_id=people['ids']['admin']).one().title.startswith('URGENT')
    # further messages are refused while the restriction lasts; no permanent suspension
    ev = send(tutor, people['ids']['student'], 'hello?')
    assert ev['message_blocked']['reason'] == 'restricted'
    with A.app.app_context():
        assert not A.security.is_suspended(people['ids']['tutor'])


def test_clean_messages_in_three_languages_delivered_and_recorded(app, people, A):
    s = socket_for(app, people['tok']['tutor']['token'])
    for text in ('See you tomorrow at 4pm for algebra.', 'On se voit demain pour la physique.',
                 'Nou trouv nou demin pou fer matematik.'):
        assert 'message_delivered' in send(s, people['ids']['student'], text)
    with A.app.app_context():
        langs = [r.detected_language for r in A.M.ModerationResult.query.order_by(A.M.ModerationResult.id)]
        assert langs == ['en', 'fr', 'mfe']
        assert A.M.UserReport.query.count() == 0


@pytest.fixture(autouse=True)
def _booked_sessions_open_chat(chats_open):
    """These tests are about messaging itself, so every student-tutor pair has a paid, ongoing
    session (chat access is tested in test_chat_access.py)."""
    yield

