"""
Booking -> tutor confirmation -> MOCK QR payment -> chat unlocked until the session ends ->
closed -> tutor-only reopening (student notified). Everything enforced server-side.
"""
from datetime import datetime, timedelta

import pytest

from conftest import send, socket_for
from test_booking import _book, _set_week, _utc_iso, week  # noqa: F401 (week is a fixture)


def _blocked(ev):
    return ev.get('message_blocked')


def _status(client, h, **q):
    key, val = next(iter(q.items()))
    return client.get(f'/api/sessions/status?{key}={val}', headers=h).get_json()['session']


def _shift(A, bid, start_delta, end_delta):
    """Move a booking in time (simulates the clock reaching the session)."""
    now = datetime.utcnow()
    with A.app.app_context():
        b = A.Booking.query.get(bid)
        b.start_at, b.end_at = now + start_delta, now + end_delta
        A.db.session.commit()


@pytest.fixture
def flow(client, people, week, app):  # noqa: F811
    """A pending booking from student to tutor plus both sockets."""
    r = _book(client, people['h']['student'], people['ids']['tutor'], _utc_iso(week, '16:00'))
    assert r.status_code == 201, r.get_json()
    bid = r.get_json()['booking']['id']
    ss = socket_for(app, people['tok']['student']['token'])
    st = socket_for(app, people['tok']['tutor']['token'])
    return {'bid': bid, 'ss': ss, 'st': st, 'sid': people['ids']['student'], 'tid': people['ids']['tutor']}


def _pay(client, h, bid, method='button', token=None):
    qr = client.post(f'/api/bookings/{bid}/payment/qr', headers=h)
    assert qr.status_code == 201, qr.get_json()
    q = qr.get_json()
    body = {'method': method, 'token': token or (q['qr_payload'] if method == 'scan' else q['token'])}
    return client.post(f'/api/bookings/{bid}/payment/confirm', json=body, headers=h), q


def test_full_flow_locks_unlocks_and_closes(client, people, flow, A):
    h_s, h_t = people['h']['student'], people['h']['tutor']
    bid, sid, tid = flow['bid'], flow['sid'], flow['tid']

    # 3. booking requested -> chat locked, waiting for the tutor
    st = _status(client, h_s, tutor_user_id=tid)
    assert st['state'] == 'awaiting_confirmation' and st['is_active'] is False
    assert 'once the tutor confirms your session and your payment is completed' in st['message']
    ev = send(flow['ss'], tid, 'hello before confirmation')
    assert _blocked(ev)['reason'] == 'chat_awaiting_confirmation' and 'receive_message' not in ev
    assert client.post(f'/api/bookings/{bid}/payment/qr', headers=h_s).get_json()['error'] == 'not_confirmed'

    # 4. tutor accepts -> still locked until payment (7. cannot message before payment)
    assert client.post(f'/api/bookings/{bid}/accept', headers=h_t).status_code == 200
    st = _status(client, h_s, tutor_user_id=tid)
    assert st['state'] == 'awaiting_payment' and st['can_pay'] and not st['is_active']
    assert _blocked(send(flow['ss'], tid, 'can I message now?'))['reason'] == 'chat_awaiting_payment'
    assert _blocked(send(flow['st'], sid, 'tutor writes first'))['reason'] == 'chat_awaiting_payment'   # both sides
    b = client.get('/api/bookings/mine?status=confirmed', headers=h_s).get_json()['bookings'][0]
    assert b['can_pay'] and b['payment']['status'] == 'unpaid' and b['payment']['mock'] is True

    # 5. mock QR payment -> 6. chat opens only now (session is in the future: open until its end)
    r, q = _pay(client, h_s, bid)
    assert r.status_code == 200, r.get_json()
    assert q['mock'] is True and q['qr_payload'].startswith('EDUCONNECT-MOCKPAY:v1:')
    assert r.get_json()['payment']['status'] == 'paid' and r.get_json()['payment']['method'] == 'mock_paid_button'
    st = _status(client, h_s, tutor_user_id=tid)
    assert st['state'] == 'open' and st['is_active'] and st['seconds_remaining'] > 0
    with A.app.app_context():
        end = A.Booking.query.get(bid).end_at
    assert abs(st['seconds_remaining'] - (end - datetime.utcnow()).total_seconds()) < 5   # from the booking, not a fixed timer
    flow['st'].emit('join_conversation', {'partnerId': sid})
    ev = send(flow['ss'], tid, 'Hello! See you on Wednesday.')
    assert 'message_delivered' in ev and not _blocked(ev)
    assert 'message_delivered' in send(flow['st'], sid, 'Great, see you then.')
    kinds = [n['kind'] for n in client.get('/api/notifications', headers=h_t).get_json()['notifications']]
    assert 'booking_paid' in kinds

    # during the session it stays open
    _shift(A, bid, timedelta(minutes=-10), timedelta(minutes=50))
    st = _status(client, h_s, tutor_user_id=tid)
    assert st['is_active'] and st['in_session'] and 2900 < st['seconds_remaining'] <= 3000

    # 8. session ends -> closed automatically (server decides, no client timer needed)
    _shift(A, bid, timedelta(minutes=-70), timedelta(minutes=-10))
    st = _status(client, h_s, tutor_user_id=tid)
    assert st['state'] == 'ended' and not st['is_active']
    assert st['message'] == 'Your session has ended. This conversation is now closed.'
    assert _blocked(send(flow['ss'], tid, 'one more question'))['reason'] == 'chat_ended'
    assert _blocked(send(flow['st'], sid, 'tutor after the end'))['reason'] == 'chat_ended'
    conv = client.get(f'/api/conversations/with/{tid}', headers=h_s)
    if conv.status_code == 200 and conv.get_json().get('conversation', {}).get('id'):
        cid = conv.get_json()['conversation']['id']
        m = client.get(f'/api/conversations/{cid}/messages', headers=h_s).get_json()
        assert m['can_message'] is False and m['messaging_disabled_reason'] == 'chat_ended'

    # 9. the student cannot reopen
    assert client.post(f'/api/sessions/{bid}/reopen', headers=h_s).status_code == 403
    assert client.post(f'/api/sessions/{bid}/reopen', headers=people['h']['tutor2']).status_code == 404
    # 10. the tutor can reopen ONCE for a fixed 30 minutes; 11. the student is notified
    st_t = _status(client, h_t, student_id=sid)
    assert st_t['can_reopen'] and st_t['can_close'] and st_t['reopen_minutes'] == 30
    r = client.post(f'/api/sessions/{bid}/reopen', json={'minutes': 600}, headers=h_t)     # a duration is ignored
    assert r.status_code == 200, r.get_json()
    assert r.get_json()['state'] == 'reopened' and 1790 < r.get_json()['seconds_remaining'] <= 1800
    assert r.get_json()['can_close'] and not r.get_json()['can_reopen']
    assert client.post(f'/api/sessions/{bid}/reopen', headers=h_t).status_code == 409          # already open
    notes = client.get('/api/notifications', headers=h_s).get_json()['notifications']
    reopened = [n for n in notes if n['kind'] == 'chat_reopened']
    assert reopened and reopened[0]['data']['bookingId'] == bid and '30 minutes' in reopened[0]['body']
    st = _status(client, h_s, tutor_user_id=tid)
    assert st['state'] == 'reopened' and st['is_active'] and 1790 < st['seconds_remaining'] <= 1800   # timer for both
    assert 'message_delivered' in send(flow['ss'], tid, 'Thanks for reopening!')
    with A.app.app_context():
        row = A.TutoringSession.query.filter_by(booking_id=bid, status='reopened').one()
        assert row.reopened_by == tid and row.reopened_at is not None and row.student_id == sid
        # the 30 minutes run out -> closed again, and the follow-up can't be used twice
        row.expires_at = datetime.utcnow() - timedelta(seconds=1)
        A.db.session.commit()
    assert _blocked(send(flow['ss'], tid, 'after the follow-up'))['reason'] == 'chat_ended'
    st_t = _status(client, h_t, student_id=sid)
    assert not st_t['can_reopen'] and st_t['can_close'] and 'book another session' in st_t['message']
    r = client.post(f'/api/sessions/{bid}/reopen', headers=h_t)
    assert r.status_code == 409 and 'already been used' in r.get_json()['error']
    # closing: student told to book again; nothing can be reopened for this session
    assert client.post(f'/api/sessions/{bid}/close', headers=h_s).status_code == 403
    assert client.post(f'/api/sessions/{bid}/close', headers=people['h']['tutor2']).status_code == 404
    r = client.post(f'/api/sessions/{bid}/close', headers=h_t)
    assert r.status_code == 200 and r.get_json()['state'] == 'closed'
    st = _status(client, h_s, tutor_user_id=tid)
    assert st['state'] == 'closed' and 'Book another session' in st['message']
    assert _blocked(send(flow['ss'], tid, 'hello?'))['reason'] == 'chat_closed'
    assert client.post(f'/api/sessions/{bid}/close', headers=h_t).status_code == 409
    kinds = [n['kind'] for n in client.get('/api/notifications', headers=h_s).get_json()['notifications']]
    assert 'chat_closed' in kinds


def test_tutor_can_close_during_follow_up_and_new_booking_reopens_chat(client, people, A):
    from conftest import open_session_chat
    sid, tid = people['ids']['student'], people['ids']['tutor']
    h_t = people['h']['tutor']
    bid = open_session_chat(sid, tid, offset_minutes=0, minutes_left=-1)       # a paid session that just ended
    assert client.post(f'/api/sessions/{bid}/reopen', headers=h_t).status_code == 200
    r = client.post(f'/api/sessions/{bid}/close', headers=h_t)                  # ends the follow-up early
    assert r.status_code == 200 and r.get_json()['state'] == 'closed' and not r.get_json()['is_active']
    with A.app.app_context():
        rows = A.TutoringSession.query.filter_by(booking_id=bid).order_by(A.TutoringSession.id).all()
        assert [x.status for x in rows] == ['reopened', 'closed'] and rows[0].expires_at <= datetime.utcnow()
    # a new paid session opens the chat again
    open_session_chat(sid, tid, offset_minutes=3, minutes_left=45)
    st = _status(client, people['h']['student'], tutor_user_id=tid)
    assert st['state'] == 'open' and st['is_active']


def test_payment_validation(client, people, flow, A):
    h_s, h_t, bid = people['h']['student'], people['h']['tutor'], flow['bid']
    client.post(f'/api/bookings/{bid}/accept', headers=h_t)
    # 12. other users can't see or pay this booking
    assert client.post(f'/api/bookings/{bid}/payment/qr', headers=people['h']['student2']).status_code == 404
    assert client.post(f'/api/bookings/{bid}/payment/qr', headers=h_t).status_code == 403
    assert client.post(f'/api/bookings/{bid}/payment/qr').status_code == 401
    q = client.post(f'/api/bookings/{bid}/payment/qr', headers=h_s).get_json()
    bad = client.post(f'/api/bookings/{bid}/payment/confirm', json={'method': 'button', 'token': 'forged'}, headers=h_s)
    assert bad.status_code == 400 and bad.get_json()['error'] == 'invalid_token'
    assert client.post(f'/api/bookings/{bid}/payment/confirm', json={'method': 'bank', 'token': q['token']},
                       headers=h_s).status_code == 400
    assert client.post(f'/api/bookings/{bid}/payment/confirm', json={'method': 'button', 'token': q['token']},
                       headers=people['h']['student2']).status_code == 404
    # a new QR replaces the old one
    q2 = client.post(f'/api/bookings/{bid}/payment/qr', headers=h_s).get_json()
    assert client.post(f'/api/bookings/{bid}/payment/confirm', json={'method': 'button', 'token': q['token']},
                       headers=h_s).get_json()['error'] == 'invalid_token'
    # expired token
    with A.app.app_context():
        b = A.Booking.query.get(bid)
        b.payment_token_expires_at = datetime.utcnow() - timedelta(seconds=1)
        A.db.session.commit()
    r = client.post(f'/api/bookings/{bid}/payment/confirm', json={'method': 'scan', 'token': q2['qr_payload']}, headers=h_s)
    assert r.status_code == 410 and r.get_json()['error'] == 'expired_token'
    # scanning a fresh QR works; paying twice doesn't
    r, q3 = _pay(client, h_s, bid, method='scan')
    assert r.status_code == 200 and r.get_json()['payment']['method'] == 'mock_qr_scan'
    again = client.post(f'/api/bookings/{bid}/payment/confirm', json={'method': 'button', 'token': q3['token']}, headers=h_s)
    assert again.status_code == 409 and again.get_json()['error'] == 'already_paid'
    assert client.post(f'/api/bookings/{bid}/payment/qr', headers=h_s).get_json()['error'] == 'already_paid'
    # the token is never shown in booking listings
    rows = client.get('/api/bookings/mine', headers=h_s).get_json()['bookings']
    assert all('token' not in str(r_['payment']) for r_ in rows)


def test_rejected_booking_cannot_be_paid_and_chat_stays_locked(client, people, flow):
    h_s, h_t, bid = people['h']['student'], people['h']['tutor'], flow['bid']
    assert client.post(f'/api/bookings/{bid}/reject', json={'reason': 'Busy'}, headers=h_t).status_code == 200
    r = client.post(f'/api/bookings/{bid}/payment/qr', headers=h_s)
    assert r.status_code == 409 and r.get_json()['error'] == 'not_payable'
    st = _status(client, h_s, tutor_user_id=flow['tid'])
    assert st['state'] == 'declined' and not st['is_active']
    assert _blocked(send(flow['ss'], flow['tid'], 'why?'))['reason'] == 'chat_declined'
    assert client.post(f'/api/sessions/{bid}/reopen', headers=h_t).status_code == 409   # nothing to reopen


def test_no_booking_and_api_bypass_attempts(client, people, app):
    sid, tid = people['ids']['student'], people['ids']['tutor']
    ss = socket_for(app, people['tok']['student']['token'])
    ev = send(ss, tid, 'hi, can you teach me?')
    assert _blocked(ev)['reason'] == 'chat_no_booking'
    # spoofing the sender id doesn't help
    ev = send(ss, tid, 'spoof', sender_id=people['ids']['student2'])
    assert 'message_error' in ev or _blocked(ev)
    # the old "start a session" call no longer unlocks anything
    r = client.post('/api/sessions/start', json={'tutor_user_id': tid}, headers=people['h']['student'])
    assert r.status_code == 200 and r.get_json()['is_active'] is False and r.get_json()['state'] == 'no_booking'
    assert _blocked(send(ss, tid, 'after calling start'))['reason'] == 'chat_no_booking'
    # nor can the student reopen or upload attachments
    assert client.post('/api/sessions/999/reopen', headers=people['h']['student']).status_code == 403
    assert client.get('/api/sessions/status?tutor_user_id=x', headers=people['h']['student']).status_code == 400
    assert client.get('/api/sessions/status?tutor_user_id=1').status_code == 401


def test_attachment_upload_follows_chat_access(client, people, app, A):
    import io
    from conftest import open_session_chat
    sid, tid = people['ids']['student'], people['ids']['tutor']
    with A.app.app_context():
        conv = A.Conversation(participant1_id=sid, participant2_id=tid)
        A.db.session.add(conv)
        A.db.session.commit()
        cid = conv.id
    data = {'conversation_id': str(cid), 'file': (io.BytesIO(b'hello'), 'notes.txt')}
    r = client.post('/api/messages/upload', data=data, headers=people['h']['student'], content_type='multipart/form-data')
    assert r.status_code == 403 and r.get_json()['error'] == 'chat_no_booking'
    data = {'conversation_id': str(cid), 'file': (io.BytesIO(b'hello'), 'notes.txt')}
    r = client.post('/api/messages/upload', data=data, headers=people['h']['student2'], content_type='multipart/form-data')
    assert r.status_code == 404                                    # not a participant
    open_session_chat(sid, tid)
    data = {'conversation_id': str(cid), 'file': (io.BytesIO(b'hello'), 'notes.txt')}
    r = client.post('/api/messages/upload', data=data, headers=people['h']['student'], content_type='multipart/form-data')
    assert r.status_code != 403                                    # allowed past the access check


def test_back_to_back_sessions_and_paid_future_session(client, people, A):
    from conftest import open_session_chat
    sid, tid = people['ids']['student'], people['ids']['tutor']
    # an unpaid confirmed session does not open the chat
    open_session_chat(sid, tid, paid=False)
    assert _status(client, people['h']['student'], tutor_user_id=tid)['state'] == 'awaiting_payment'
    # a paid one does, until its own end time
    bid = open_session_chat(sid, tid, offset_minutes=5, minutes_left=30)
    st = _status(client, people['h']['tutor'], student_id=sid)
    assert st['state'] == 'open' and st['booking_id'] == bid and 1700 < st['seconds_remaining'] <= 1800
    assert st['can_reopen'] is False and st['reopen_minutes'] == 30
