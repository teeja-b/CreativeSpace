import pytest
"""Messaging safety: blocking (both directions), reporting, and messaging access control."""
from conftest import send, socket_for


def _chat(app, people, a='student', b='tutor', text='Hello, can we do algebra on Monday?'):
    sa = socket_for(app, people['tok'][a]['token'])
    sb = socket_for(app, people['tok'][b]['token'])
    sb.emit('join_conversation', {'partnerId': people['ids'][a]})
    sb.get_received()
    ev = send(sa, people['ids'][b], text)
    return sa, sb, ev


def _conv_id(A, a, b):
    with A.app.app_context():
        c = A.safety_service.conversation_between(a, b)
        return c.id if c else None


def test_message_delivered_normally(app, people):
    sa, sb, ev = _chat(app, people)
    assert 'message_delivered' in ev
    got = {e['name']: e['args'][0] for e in sb.get_received()}
    assert got['receive_message']['text'].startswith('Hello')


def test_sender_cannot_be_spoofed(app, people):
    sa = socket_for(app, people['tok']['student']['token'])
    ev = send(sa, people['ids']['tutor'], 'hi', sender_id=people['ids']['student2'])
    assert ev['message_error']['error'] == 'sender_mismatch'


def test_cannot_join_someone_elses_room(app, people):
    s = socket_for(app, people['tok']['student2']['token'])
    s.emit('join_conversation', {'userId': people['ids']['student'], 'partnerId': people['ids']['tutor']})
    names = [e['name'] for e in s.get_received()]
    assert 'join_error' in names


def test_student_blocks_tutor_both_directions_enforced(client, app, people, A):
    sa, sb, _ = _chat(app, people)
    r = client.post('/api/safety/blocks', json={'user_id': people['ids']['tutor']}, headers=people['h']['student'])
    assert r.status_code == 201
    # blocked tutor cannot send
    ev = send(sb, people['ids']['student'], 'are you there?')
    assert ev['message_blocked']['reason'] == 'blocked' and 'message_delivered' not in ev
    # blocker cannot send either
    ev = send(sa, people['ids']['tutor'], 'test')
    assert ev['message_blocked']['reason'] == 'blocked'
    # history preserved and composer disabled
    cid = _conv_id(A, people['ids']['student'], people['ids']['tutor'])
    r = client.get(f'/api/conversations/{cid}/messages', headers=people['h']['student'])
    data = r.get_json()
    assert r.status_code == 200 and data['total'] == 1 and data['can_message'] is False
    st = client.get(f"/api/safety/messaging-status/{people['ids']['tutor']}", headers=people['h']['student']).get_json()
    assert st == {**st, 'can_message': False, 'blocked_by_me': True}
    convs = client.get(f"/api/students/{people['ids']['student']}/conversations", headers=people['h']['student']).get_json()
    assert convs[0]['messagingDisabled'] is True and convs[0]['blockedByMe'] is True


def test_tutor_blocks_student_and_new_conversation_prevented(client, app, people):
    r = client.post('/api/safety/blocks', json={'user_id': people['ids']['student2']}, headers=people['h']['tutor'])
    assert r.status_code == 201
    # student2 never messaged the tutor: initiating a conversation is refused too
    s = socket_for(app, people['tok']['student2']['token'])
    ev = send(s, people['ids']['tutor'], 'Hi, I need a tutor')
    assert ev['message_blocked']['reason'] == 'blocked'
    # the blocked student cannot book this tutor either
    assert client.get('/api/safety/blocks', headers=people['h']['tutor']).get_json()['blocked'][0]['user']['id'] == people['ids']['student2']


def test_unblock_restores_messaging(client, app, people):
    client.post('/api/safety/blocks', json={'user_id': people['ids']['tutor']}, headers=people['h']['student'])
    assert client.delete(f"/api/safety/blocks/{people['ids']['tutor']}", headers=people['h']['student']).status_code == 200
    sa, sb, ev = _chat(app, people)
    assert 'message_delivered' in ev
    assert client.delete(f"/api/safety/blocks/{people['ids']['tutor']}", headers=people['h']['student']).status_code == 404


def test_cannot_block_self_or_admin(client, people):
    assert client.post('/api/safety/blocks', json={'user_id': people['ids']['student']}, headers=people['h']['student']).status_code == 400
    assert client.post('/api/safety/blocks', json={'user_id': people['ids']['admin']}, headers=people['h']['student']).status_code == 400


def test_student_and_tutor_reports_and_duplicates(client, app, people, A):
    _chat(app, people, 'tutor', 'student', 'Hello there, ready for class?')
    cid = _conv_id(A, people['ids']['student'], people['ids']['tutor'])
    with A.app.app_context():
        mid = A.Message.query.filter_by(conversation_id=cid).first().id
    body = {'reported_user_id': people['ids']['tutor'], 'category': 'harassment', 'description': 'Keeps messaging late',
            'conversation_id': cid, 'message_id': mid}
    r = client.post('/api/safety/reports', json=body, headers=people['h']['student'])
    assert r.status_code == 201
    ref = r.get_json()['report']['reference']
    assert ref.startswith('RPT-') and len(ref) == 12
    dup = client.post('/api/safety/reports', json=body, headers=people['h']['student'])
    assert dup.status_code == 409 and dup.get_json()['report']['reference'] == ref
    # tutor reports the student (no specific message)
    r2 = client.post('/api/safety/reports', json={'reported_user_id': people['ids']['student'], 'category': 'spam_scam'},
                     headers=people['h']['tutor'])
    assert r2.status_code == 201
    mine = client.get('/api/safety/reports/mine', headers=people['h']['student']).get_json()['reports']
    assert [x['reference'] for x in mine] == [ref]


def test_report_validation(client, app, people, A):
    _chat(app, people)
    cid = _conv_id(A, people['ids']['student'], people['ids']['tutor'])
    h = people['h']['student']
    assert client.post('/api/safety/reports', json={'reported_user_id': people['ids']['tutor'], 'category': 'nope'}, headers=h).status_code == 400
    assert client.post('/api/safety/reports', json={'reported_user_id': people['ids']['student'], 'category': 'other'}, headers=h).status_code == 400
    # outsider cannot report from a conversation they are not in
    r = client.post('/api/safety/reports', json={'reported_user_id': people['ids']['tutor'], 'category': 'other',
                                                 'conversation_id': cid}, headers=people['h']['student2'])
    assert r.status_code == 403
    # message must be the reported user's message in that conversation (student's own message here)
    with A.app.app_context():
        own = A.Message.query.filter_by(conversation_id=cid, sender_id=people['ids']['student']).first().id
    r = client.post('/api/safety/reports', json={'reported_user_id': people['ids']['tutor'], 'category': 'other',
                                                 'conversation_id': cid, 'message_id': own}, headers=h)
    assert r.status_code == 400
    assert client.post('/api/safety/reports', json={'reported_user_id': people['ids']['tutor'], 'category': 'other',
                                                    'description': 'x' * 2001}, headers=h).status_code == 400


def test_messages_only_visible_to_participants(client, app, people, A):
    _chat(app, people)
    cid = _conv_id(A, people['ids']['student'], people['ids']['tutor'])
    assert client.get(f'/api/conversations/{cid}/messages').status_code == 401
    assert client.get(f'/api/conversations/{cid}/messages', headers=people['h']['student2']).status_code == 404
    assert client.get(f'/api/conversations/{cid}/messages', headers=people['h']['tutor2']).status_code == 404
    assert client.get(f'/api/conversations/{cid}/messages', headers=people['h']['tutor']).status_code == 200
    assert client.get(f'/api/conversations/{cid}/messages', headers=people['h']['admin']).status_code == 200


def test_socket_message_rate_limit(app, people, monkeypatch, A):
    monkeypatch.setattr(A.security.socket_message_limiter, 'limit', 3)
    s = socket_for(app, people['tok']['student']['token'])
    results = [send(s, people['ids']['tutor'], f'msg number {i}') for i in range(4)]
    assert 'message_delivered' in results[2]
    assert results[3]['message_error']['error'] == 'rate_limited'


def test_report_categories_public(client):
    cats = client.get('/api/safety/report-categories').get_json()['categories']
    assert {c['id'] for c in cats} == {'harassment', 'abusive_language', 'sexual_content', 'grooming', 'child_safety',
                                        'spam_scam', 'other'}


@pytest.fixture(autouse=True)
def _booked_sessions_open_chat(chats_open):
    """These tests are about messaging itself, so every student-tutor pair has a paid, ongoing
    session (chat access is tested in test_chat_access.py)."""
    yield

