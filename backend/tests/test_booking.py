"""AI recommendation -> booking lifecycle, availability, double-booking prevention."""
import os
import threading
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from conftest import login, make_user, next_weekday_local

MU = ZoneInfo('Indian/Mauritius')


def _set_week(client, h, weekday, start='16:00', end='19:00'):
    r = client.put('/api/availability/me/weekly', json={'timezone': 'Indian/Mauritius',
                                                         'rules': [{'weekday': weekday, 'start': start, 'end': end}]}, headers=h)
    assert r.status_code == 200, r.get_json()
    return r.get_json()


def _utc_iso(d, hhmm):
    h, m = map(int, hhmm.split(':'))
    return datetime(d.year, d.month, d.day, h, m, tzinfo=MU).astimezone(ZoneInfo('UTC')).strftime('%Y-%m-%dT%H:%M:%SZ')


def _book(client, h, tutor_id, start_iso, duration=60, subject='Mathematics', **extra):
    return client.post('/api/bookings', json={'tutor_user_id': tutor_id, 'subject': subject, 'start_at': start_iso,
                                              'duration_minutes': duration, 'mode': 'online', **extra}, headers=h)


@pytest.fixture
def week(client, people):
    d = next_weekday_local(2)       # a Wednesday at least 2 days away
    _set_week(client, people['h']['tutor'], 2)
    return d


def test_selected_ai_tutor_info_and_slots(client, people, week):
    tid = people['ids']['tutor']               # the AI matcher returns this user id as match.tutor_id
    info = client.get(f'/api/bookings/tutor/{tid}/info', headers=people['h']['student']).get_json()
    assert info['tutor_user_id'] == tid and info['name'] == 'Marie Tutor'
    assert info['subjects'] == ['Mathematics', 'Physics'] and info['hourly_rate'] == 800 and info['has_availability']
    slots = client.get(f'/api/availability/tutor/{tid}/slots?from={week.isoformat()}&days=1&duration=60',
                       headers=people['h']['student']).get_json()['slots']
    times = [s['local_time'] for s in slots[week.isoformat()]]
    assert times == ['16:00', '16:30', '17:00', '17:30', '18:00']
    assert slots[week.isoformat()][0]['start_at'] == _utc_iso(week, '16:00')
    assert client.get(f'/api/bookings/tutor/{people["ids"]["student"]}/info', headers=people['h']['student']).status_code == 404


def test_full_lifecycle_and_dashboards_sync(client, people, week, A):
    tid, sid = people['ids']['tutor'], people['ids']['student']
    r = _book(client, people['h']['student'], tid, _utc_iso(week, '16:00'), topic='Quadratics',
              requirements='Exam in 2 weeks', match_score=87.5)
    assert r.status_code == 201, r.get_json()
    b = r.get_json()['booking']
    assert b['status'] == 'pending' and b['reference'].startswith('BK-') and b['tutor']['id'] == tid
    assert b['local_time'] == '16:00' and b['match_score'] == 87.5
    # the booked slot (and overlapping ones) disappear
    slots = client.get(f'/api/availability/tutor/{tid}/slots?from={week.isoformat()}&days=1&duration=60',
                       headers=people['h']['student2']).get_json()['slots'][week.isoformat()]
    assert [s['local_time'] for s in slots] == ['17:00', '17:30', '18:00']
    tutor_view = client.get('/api/bookings/mine', headers=people['h']['tutor']).get_json()
    assert tutor_view['counts']['pending'] == 1 and tutor_view['bookings'][0]['student']['name'] == 'Asha Student'
    assert client.post(f"/api/bookings/{b['id']}/accept", headers=people['h']['tutor']).status_code == 200
    stu = client.get('/api/bookings/mine?status=confirmed', headers=people['h']['student']).get_json()['bookings']
    assert len(stu) == 1 and stu[0]['status'] == 'confirmed'
    with A.app.app_context():
        kinds = {(n.user_id, n.kind) for n in A.M.AppNotification.query.all()}
    assert {(tid, 'booking_requested'), (sid, 'booking_submitted'), (sid, 'booking_confirmed')} <= kinds
    # cannot accept twice; other tutor cannot touch it; other student cannot see it
    assert client.post(f"/api/bookings/{b['id']}/accept", headers=people['h']['tutor']).status_code == 409
    assert client.post(f"/api/bookings/{b['id']}/accept", headers=people['h']['tutor2']).status_code == 404
    assert client.get(f"/api/bookings/{b['id']}", headers=people['h']['student2']).status_code == 404
    assert client.post(f"/api/bookings/{b['id']}/cancel", headers=people['h']['student2']).status_code == 404


def test_reject_and_cancel_rules(client, people, week, monkeypatch):
    tid = people['ids']['tutor']
    b1 = _book(client, people['h']['student'], tid, _utc_iso(week, '16:00')).get_json()['booking']
    r = client.post(f"/api/bookings/{b1['id']}/reject", json={'reason': 'Not available that week'}, headers=people['h']['tutor'])
    assert r.status_code == 200 and r.get_json()['booking']['status'] == 'rejected'
    # rejected slot is free again
    b2 = _book(client, people['h']['student2'], tid, _utc_iso(week, '16:00'))
    assert b2.status_code == 201
    b2 = b2.get_json()['booking']
    # student can cancel a pending booking any time
    assert client.post(f"/api/bookings/{b2['id']}/cancel", headers=people['h']['student2']).status_code == 200
    # confirmed booking: student must give BOOKING_CANCEL_NOTICE_HOURS notice
    b3 = _book(client, people['h']['student'], tid, _utc_iso(week, '17:00')).get_json()['booking']
    client.post(f"/api/bookings/{b3['id']}/accept", headers=people['h']['tutor'])
    monkeypatch.setenv('BOOKING_CANCEL_NOTICE_HOURS', str(24 * 30))
    assert client.post(f"/api/bookings/{b3['id']}/cancel", headers=people['h']['student']).status_code == 409
    # tutor may cancel but must give a reason
    assert client.post(f"/api/bookings/{b3['id']}/cancel", headers=people['h']['tutor']).status_code == 400
    r = client.post(f"/api/bookings/{b3['id']}/cancel", json={'reason': 'ill'}, headers=people['h']['tutor'])
    assert r.status_code == 200 and r.get_json()['booking']['cancelled_by'] == tid


def test_validation_rejects_bad_bookings(client, people, week):
    tid, h = people['ids']['tutor'], people['h']['student']
    yesterday = (datetime.utcnow() - timedelta(days=1)).strftime('%Y-%m-%dT%H:%M:%SZ')
    assert _book(client, h, tid, yesterday).status_code == 400                                  # past
    assert _book(client, h, tid, _utc_iso(week, '09:00')).status_code == 409                    # outside availability
    assert _book(client, h, tid, _utc_iso(week, '18:30')).status_code == 409                    # runs past window end
    assert _book(client, h, tid, _utc_iso(week + timedelta(days=1), '16:00')).status_code == 409  # wrong weekday
    assert _book(client, h, tid, _utc_iso(week, '16:00'), subject='Chemistry').status_code == 400
    assert _book(client, h, tid, _utc_iso(week, '16:00'), duration=50).status_code == 400
    assert _book(client, h, tid, 'not-a-date').status_code == 400
    assert _book(client, h, people['ids']['student2'], _utc_iso(week, '16:00')).status_code == 404  # not a tutor
    assert _book(client, people['h']['tutor2'], tid, _utc_iso(week, '16:00')).status_code == 403   # tutors cannot book


def test_double_booking_and_duplicate_submission(client, people, week):
    tid = people['ids']['tutor']
    start = _utc_iso(week, '16:00')
    assert _book(client, people['h']['student'], tid, start).status_code == 201
    dup = _book(client, people['h']['student'], tid, start)
    assert dup.status_code == 409 and dup.get_json()['error'] == 'duplicate_booking'
    taken = _book(client, people['h']['student2'], tid, start)
    assert taken.status_code == 409 and taken.get_json()['error'] == 'slot_unavailable'
    overlap = _book(client, people['h']['student2'], tid, _utc_iso(week, '16:30'))
    assert overlap.status_code == 409


def test_blocked_dates_and_specific_dates(client, people, week):
    tid, h = people['ids']['tutor'], people['h']['tutor']
    r = client.post('/api/availability/me/unavailable', json={'date': week.isoformat(), 'reason': 'holiday'}, headers=h)
    assert r.status_code == 201
    slots = client.get(f'/api/availability/tutor/{tid}/slots?from={week.isoformat()}&days=1', headers=people['h']['student']).get_json()['slots']
    assert slots == {}
    extra = week + timedelta(days=2)
    r = client.post('/api/availability/me/dates', json={'date': extra.isoformat(), 'start': '09:00', 'end': '10:00'}, headers=h)
    assert r.status_code == 201
    slots = client.get(f'/api/availability/tutor/{tid}/slots?from={extra.isoformat()}&days=1', headers=people['h']['student']).get_json()['slots']
    assert [s['local_time'] for s in slots[extra.isoformat()]] == ['09:00']
    mine = client.get('/api/availability/me', headers=h).get_json()
    assert len(mine['weekly']) == 1 and len(mine['dates']) == 1 and len(mine['unavailable']) == 1
    # validation
    assert client.put('/api/availability/me/weekly', json={'rules': [{'weekday': 9, 'start': '10:00', 'end': '11:00'}]}, headers=h).status_code == 400
    assert client.put('/api/availability/me/weekly', json={'rules': [{'weekday': 1, 'start': '12:00', 'end': '11:00'}]}, headers=h).status_code == 400
    assert client.put('/api/availability/me/weekly', json={'rules': [{'weekday': 1, 'start': '10:00', 'end': '12:00'},
                                                                      {'weekday': 1, 'start': '11:00', 'end': '13:00'}]}, headers=h).status_code == 400
    assert client.put('/api/availability/me/weekly', json={'timezone': 'Mars/Olympus', 'rules': []}, headers=h).status_code == 400
    assert client.post('/api/availability/me/dates', json={'date': '2001-01-01', 'start': '09:00', 'end': '10:00'}, headers=h).status_code == 400


def test_tutors_cannot_modify_each_others_availability(client, people, week):
    rule_id = client.get('/api/availability/me', headers=people['h']['tutor']).get_json()['weekly'][0]['id']
    assert client.delete(f'/api/availability/me/rules/{rule_id}', headers=people['h']['tutor2']).status_code == 404
    assert client.delete(f'/api/availability/me/rules/{rule_id}', headers=people['h']['student']).status_code == 403
    assert client.delete(f'/api/availability/me/rules/{rule_id}', headers=people['h']['tutor']).status_code == 200


def test_blocked_student_cannot_book(client, people, week):
    client.post('/api/safety/blocks', json={'user_id': people['ids']['student']}, headers=people['h']['tutor'])
    assert _book(client, people['h']['student'], people['ids']['tutor'], _utc_iso(week, '16:00')).status_code == 403


def test_reminders_sent_once(client, people, A, monkeypatch):
    monkeypatch.setenv('BOOKING_MIN_LEAD_MINUTES', '0')
    tid = people['ids']['tutor']
    now_local = datetime.now(MU)
    start_local = (now_local + timedelta(minutes=40)).replace(second=0, microsecond=0)
    start_local = start_local.replace(minute=0 if start_local.minute < 30 else 30) + timedelta(minutes=30)
    client.post('/api/availability/me/dates', json={'date': start_local.date().isoformat(),
                                                    'start': start_local.strftime('%H:%M'),
                                                    'end': (start_local + timedelta(hours=1)).strftime('%H:%M')},
                headers=people['h']['tutor'])
    if start_local.date() != (start_local + timedelta(hours=1)).date():
        pytest.skip('window crosses midnight')
    start_iso = start_local.astimezone(ZoneInfo('UTC')).strftime('%Y-%m-%dT%H:%M:%SZ')
    b = _book(client, people['h']['student'], tid, start_iso)
    assert b.status_code == 201, b.get_json()
    client.post(f"/api/bookings/{b.get_json()['booking']['id']}/accept", headers=people['h']['tutor'])
    monkeypatch.setenv('BOOKING_REMINDER_MINUTES', '120')
    assert client.post('/api/admin/bookings/send-reminders', headers=people['h']['admin']).get_json()['sent'] == 2
    assert client.post('/api/admin/bookings/send-reminders', headers=people['h']['admin']).get_json()['sent'] == 0


@pytest.mark.skipif(not os.getenv('TEST_DATABASE_URL', '').startswith('postgresql'),
                    reason='true concurrency needs PostgreSQL (set TEST_DATABASE_URL)')
def test_concurrent_requests_for_same_slot_only_one_wins(client, people, week, app):
    tid = people['ids']['tutor']
    start = _utc_iso(week, '17:00')
    students = []
    import app as A
    for i in range(8):
        A.security.limiter().reset()          # many logins from one test IP
        make_user(f'racer{i}@x.test', 'student')
        students.append(login(client, f'racer{i}@x.test')['token'])
    barrier = threading.Barrier(len(students))
    codes = []

    def go(tok):
        c = app.test_client()
        barrier.wait()
        r = c.post('/api/bookings', json={'tutor_user_id': tid, 'subject': 'Physics', 'start_at': start,
                                          'duration_minutes': 60, 'mode': 'online'},
                   headers={'Authorization': f'Bearer {tok}'})
        codes.append(r.status_code)

    threads = [threading.Thread(target=go, args=(t,)) for t in students]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(codes) == [201] + [409] * (len(students) - 1), codes
