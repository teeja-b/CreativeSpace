import pytest
"""Administrator Reports Management: statistics, listing, evidence, status changes, actions, audit."""
from conftest import send, socket_for


def _setup_reports(client, app, people, A):
    """1 user report from student (harassment), 1 from tutor2 (spam), 1 AI incident (threat)."""
    t = socket_for(app, people['tok']['tutor']['token'])
    send(t, people['ids']['student'], 'Hello, see you Monday')
    with A.app.app_context():
        mid = A.Message.query.filter_by(sender_id=people['ids']['tutor']).first().id
    r1 = client.post('/api/safety/reports', json={'reported_user_id': people['ids']['tutor'], 'category': 'harassment',
                                                  'message_id': mid, 'description': 'uncomfortable'}, headers=people['h']['student'])
    s2 = socket_for(app, people['tok']['student2']['token'])
    send(s2, people['ids']['tutor2'], 'buy now')
    r2 = client.post('/api/safety/reports', json={'reported_user_id': people['ids']['student2'], 'category': 'spam_scam'},
                     headers=people['h']['tutor2'])
    send(s2, people['ids']['tutor'], 'I will kill you')   # AI incident (high)
    return r1.get_json()['report'], r2.get_json()['report']


def test_statistics_come_from_database(client, app, people, A):
    _setup_reports(client, app, people, A)
    st = client.get('/api/admin/reports/statistics', headers=people['h']['admin']).get_json()
    assert st['total'] == 3 and st['pending'] == 3 and st['resolved'] == 0
    assert st['ai_incidents'] == 1 and st['user_reports'] == 2
    assert st['high_severity'] == 1 and st['critical_child_safety'] == 0


def test_listing_search_filter_sort_paginate(client, app, people, A):
    rep1, rep2 = _setup_reports(client, app, people, A)
    h = people['h']['admin']
    all_ = client.get('/api/admin/reports', headers=h).get_json()
    assert all_['total'] == 3
    # priority sort: open + most severe first -> the AI threat (high) is first
    assert all_['reports'][0]['source'] == 'ai' and all_['reports'][0]['severity'] == 'high'
    assert all_['reports'][0]['reporter']['role'] == 'system'
    assert client.get(f"/api/admin/reports?search={rep1['reference']}", headers=h).get_json()['total'] == 1
    assert client.get('/api/admin/reports?search=ravi', headers=h).get_json()['total'] == 2   # student2 as reported user
    assert client.get('/api/admin/reports?category=spam_scam', headers=h).get_json()['total'] == 1
    assert client.get('/api/admin/reports?severity=high', headers=h).get_json()['total'] == 1
    assert client.get('/api/admin/reports?source=user', headers=h).get_json()['total'] == 2
    p = client.get('/api/admin/reports?per_page=2&page=2&sort=oldest', headers=h).get_json()
    assert p['pages'] == 2 and len(p['reports']) == 1
    newest = client.get('/api/admin/reports?sort=newest', headers=h).get_json()['reports']
    assert newest[0]['created_at'] >= newest[-1]['created_at']


def test_report_detail_shows_evidence_and_moderation(client, app, people, A):
    rep1, _ = _setup_reports(client, app, people, A)
    d = client.get(f"/api/admin/reports/{rep1['id']}", headers=people['h']['admin']).get_json()
    assert d['report']['reporter']['role'] == 'student' and d['report']['reported_user']['role'] == 'tutor'
    ev = d['evidence']
    assert ev['reported_message']['text'] == 'Hello, see you Monday' and ev['reported_message']['is_reported']
    assert ev['moderation']['detected_language'] == 'en' and 'confidence' in ev['moderation']
    assert all(m['sender_id'] in (people['ids']['student'], people['ids']['tutor']) for m in ev['context'])
    # the AI incident against student2 is not about this tutor, so it is not in "related"
    assert d['related_reports'] == []
    assert d['status_history'][0]['new_status'] == 'pending'


def test_status_changes_persist_with_history(client, app, people, A):
    rep1, _ = _setup_reports(client, app, people, A)
    h, rid = people['h']['admin'], rep1['id']
    assert client.patch(f'/api/admin/reports/{rid}/status', json={'status': 'under_review'}, headers=h).status_code == 200
    assert client.patch(f'/api/admin/reports/{rid}/status', json={'status': 'dismissed'}, headers=h).status_code == 400
    assert client.patch(f'/api/admin/reports/{rid}/status', json={'status': 'bogus'}, headers=h).status_code == 400
    assert client.patch(f'/api/admin/reports/{rid}/status', json={'status': 'resolved', 'reason': 'talked to tutor'},
                        headers=h).status_code == 200
    d = client.get(f'/api/admin/reports/{rid}', headers=h).get_json()
    assert d['report']['status'] == 'resolved'
    assert [x['new_status'] for x in d['status_history']] == ['pending', 'under_review', 'resolved']
    st = client.get('/api/admin/reports/statistics', headers=h).get_json()
    assert st['resolved'] == 1 and st['pending'] == 2
    with A.app.app_context():
        assert A.M.UserReport.query.count() == 3          # never deleted
        assert A.M.AppNotification.query.filter_by(user_id=people['ids']['student'], kind='report_update').count() == 1


def test_actions_take_effect_and_are_audited(client, app, people, A):
    rep1, rep2 = _setup_reports(client, app, people, A)
    h = people['h']['admin']
    # restrict messaging -> tutor can no longer send
    r = client.post(f"/api/admin/reports/{rep1['id']}/actions",
                    json={'action': 'restrict_messaging', 'duration_hours': 24, 'reason': 'pending investigation'}, headers=h)
    assert r.status_code == 201
    sanction_id = r.get_json()['sanction']['id']
    t = socket_for(app, people['tok']['tutor']['token'])
    assert send(t, people['ids']['student'], 'hi')['message_blocked']['reason'] == 'restricted'
    # lift it
    r = client.post(f"/api/admin/reports/{rep1['id']}/actions",
                    json={'action': 'lift_sanction', 'sanction_id': sanction_id, 'reason': 'cleared'}, headers=h)
    assert r.status_code == 200
    assert 'message_delivered' in send(t, people['ids']['student'], 'hi again')
    # warning
    assert client.post(f"/api/admin/reports/{rep2['id']}/actions", json={'action': 'warn', 'reason': 'no spam'},
                       headers=h).status_code == 201
    # permanent suspension needs explicit confirmation, reason required
    assert client.post(f"/api/admin/reports/{rep2['id']}/actions", json={'action': 'suspend_permanent', 'reason': 'x'},
                       headers=h).status_code == 400
    assert client.post(f"/api/admin/reports/{rep2['id']}/actions", json={'action': 'warn'}, headers=h).status_code == 400
    # temporary suspension -> API, login and refresh blocked
    r = client.post(f"/api/admin/reports/{rep2['id']}/actions",
                    json={'action': 'suspend_temporary', 'duration_hours': 48, 'reason': 'scam attempts'}, headers=h)
    assert r.status_code == 201
    assert client.get('/api/user/info', headers=people['h']['student2']).status_code == 403
    assert client.post('/api/auth/login', json={'email': 'student2@educonnect.test', 'password': 'Password123!'}).status_code == 403
    assert client.post('/api/auth/refresh', json={'refresh_token': people['tok']['student2']['refresh_token']}).status_code in (401, 403)
    assert not socket_for(app, people['tok']['student2']['token']).is_connected()
    # action against an uninvolved user is refused; admin cannot be sanctioned
    assert client.post(f"/api/admin/reports/{rep2['id']}/actions",
                       json={'action': 'warn', 'reason': 'x', 'target_user_id': people['ids']['student']}, headers=h).status_code == 400
    log = client.get('/api/admin/audit-log', headers=h).get_json()['entries']
    actions = [e['action'] for e in log]
    for a in ('restrict_messaging', 'lift_sanction', 'warn', 'suspend_temporary'):
        assert a in actions
    e = next(e for e in log if e['action'] == 'suspend_temporary')
    assert e['admin_id'] == people['ids']['admin'] and e['target_user_id'] == people['ids']['student2']
    assert e['report_id'] == rep2['id'] and e['reason'] == 'scam attempts' and e['created_at']
    with A.app.app_context():
        assert A.M.AppNotification.query.filter_by(user_id=people['ids']['student2'], kind='account_update').count() >= 2


def test_ai_incidents_visible_and_analyze_tool(client, app, people, A):
    _setup_reports(client, app, people, A)
    h = people['h']['admin']
    inc = client.get('/api/admin/reports?source=ai', headers=h).get_json()['reports']
    assert len(inc) == 1 and inc[0]['category'] == 'abusive_language'
    res = client.get('/api/admin/moderation/results?decision=block', headers=h).get_json()['results']
    assert res and res[0]['category'] == 'threat'
    v = client.post('/api/admin/moderation/analyze', json={'text': 'mo pou touy twa', 'use_ai': False}, headers=h).get_json()['verdict']
    assert v['language'] == 'mfe' and v['category'] == 'threat'


def test_only_configured_admin_is_admin(client, people):
    assert client.get('/api/admin/reports', headers=people['h']['admin']).status_code == 200
    assert client.get('/api/admin/reports', headers=people['h']['student2']).status_code == 403


def test_reported_user_cannot_delete_account_during_review(client, app, people, A):
    _setup_reports(client, app, people, A)
    r = client.delete('/api/user/delete-account', headers=people['h']['tutor'])
    assert r.status_code == 409


@pytest.fixture(autouse=True)
def _booked_sessions_open_chat(chats_open):
    """These tests are about messaging itself, so every student-tutor pair has a paid, ongoing
    session (chat access is tested in test_chat_access.py)."""
    yield

