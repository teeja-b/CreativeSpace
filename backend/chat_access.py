"""
Booking-based chat access between a student and a tutor (server-enforced).

A student-tutor conversation is OPEN only while one of these holds:
  * a booking between them is confirmed by the tutor AND paid (mock QR payment), and it is session
    time: from booking.start_at (minus CHAT_OPENS_MINUTES_BEFORE, default 0) until booking.end_at (UTC).
    A paid session in the future shows as 'scheduled' with a countdown until it opens;
  * the tutor has reopened it after the session ended: ONE 30-minute follow-up per session.

After a session ends the tutor can reopen it once for 30 minutes, or close the conversation (also
during the follow-up). Once closed, or once the follow-up has been used, the student needs to book
another session to chat again.

Otherwise it is closed for BOTH sides (the tutor cannot message outside a session either), with a
reason the apps show: no booking, waiting for the tutor, waiting for payment, declined, or ended.

Only student<->tutor pairs are gated. Every other pair (e.g. admin) keeps the existing rules.
Reopenings and closings are recorded as rows of the existing `tutoring_session` table
(status 'reopened' or 'closed', booking_id, reopened_by = the tutor, reopened_at = when,
expires_at = end of the follow-up), which is also the audit trail.

All times are naive UTC in the database and ISO-8601 with 'Z' in responses; the apps show local time.
"""
from datetime import datetime, timedelta

OPEN_STATES = ('open', 'reopened')


def opens_before():
    """Minutes before the start time that the chat opens (default 0: exactly at the start)."""
    import os
    try:
        return max(0, min(120, int(os.getenv('CHAT_OPENS_MINUTES_BEFORE', '0'))))
    except ValueError:
        return 0
PAYABLE_STATUSES = ('confirmed',)
SESSION_STATUSES = ('confirmed', 'completed')   # 'completed' = taught (or auto-completed after the end)


def _iso(dt):
    return dt.isoformat() + 'Z' if dt else None


REOPEN_MINUTES = 30            # one follow-up window per session, fixed


TEXT = {
    'student': {
        'no_booking': ('Book a session to chat',
                       'You can message this tutor once you have a booked session that the tutor has confirmed and you have paid for.'),
        'awaiting_confirmation': ('Waiting for the tutor',
                                  'Your chat will become available once the tutor confirms your session and your payment is completed.'),
        'awaiting_payment': ('Complete payment to unlock chat',
                             'Your chat will become available once the tutor confirms your session and your payment is completed.'),
        'scheduled': ('Session booked', 'Your session is confirmed and paid. Chat with your tutor opens when the session starts.'),
        'declined': ('Booking declined', 'The tutor declined your booking request. Book another time to chat.'),
        'ended': ('Session ended', 'Your session has ended. This conversation is now closed.'),
        'closed': ('Conversation closed', 'Your tutor has closed this conversation. Book another session to continue.'),
        'open': ('Chat open', 'You can chat until your session ends.'),
        'reopened': ('Chat reopened', 'Your tutor reopened this conversation for 30 minutes of follow-up questions.'),
    },
    'tutor': {
        'no_booking': ('No session booked', 'Messaging opens when this student has a session with you that you have confirmed and they have paid for.'),
        'awaiting_confirmation': ('Booking request waiting', 'Confirm the booking request first. Chat opens after the student pays.'),
        'awaiting_payment': ('Waiting for payment', 'You confirmed the session. Chat opens at session time once the student has paid.'),
        'scheduled': ('Session booked', 'The session is confirmed and paid. Chat opens when the session starts.'),
        'declined': ('Booking declined', 'You declined this booking. Chat opens when a new session is confirmed and paid.'),
        'ended': ('Session ended', 'You can reopen the chat once for 30 minutes of follow-up, or close the conversation.'),
        'ended_used': ('Session ended', 'The 30-minute follow-up has been used. The student needs to book another session to chat again.'),
        'closed': ('Conversation closed', 'You closed this conversation. The student needs to book another session to chat again.'),
        'open': ('Chat open', 'Chat is open until the session ends.'),
        'reopened': ('Follow-up open', 'You reopened this conversation for 30 minutes. You can close it at any time.'),
    },
}


def register(app, db, models, socketio=None, active_connections=None, notify=None):
    User, Booking, TutoringSession = models['User'], models['Booking'], models['TutoringSession']
    active_connections = active_connections if active_connections is not None else {}

    def role(user):
        return (getattr(user, 'user_type', None) or '').lower()

    def pair_of(a_id, b_id):
        """(student_id, tutor_id) when one is a student and the other a tutor, else None."""
        a, b = User.query.get(int(a_id)), User.query.get(int(b_id))
        if not a or not b:
            return None
        if role(a) == 'student' and role(b) == 'tutor':
            return a.id, b.id
        if role(a) == 'tutor' and role(b) == 'student':
            return b.id, a.id
        return None

    def evaluate(student_id, tutor_id, now=None):
        """The access decision for one pair. Pure read: never changes data."""
        now = now or datetime.utcnow()
        bookings = (Booking.query.filter(Booking.student_id == student_id, Booking.tutor_id == tutor_id,
                                         Booking.start_at.isnot(None))
                    .order_by(Booking.start_at.asc()).all())
        after = (TutoringSession.query.filter(TutoringSession.student_id == student_id,
                                              TutoringSession.tutor_user_id == tutor_id,
                                              TutoringSession.booking_id.isnot(None),
                                              TutoringSession.status.in_(('reopened', 'closed')))
                 .order_by(TutoringSession.id.asc()).all())
        closed_ids = {r.booking_id for r in after if r.status == 'closed'}
        reopen_used = {r.booking_id for r in after if r.status == 'reopened'}
        reopen = next((r for r in reversed(after) if r.status == 'reopened' and r.expires_at > now
                       and r.booking_id not in closed_ids), None)
        early = timedelta(minutes=opens_before())
        paid = [b for b in bookings if b.status in SESSION_STATUSES and b.payment_status == 'paid' and b.end_at]
        live = [b for b in paid if b.start_at - early <= now < b.end_at]
        scheduled = [b for b in paid if b.status == 'confirmed' and b.start_at - early > now]
        out = {'state': None, 'booking': None, 'open_until': None, 'reopen': None, 'reopen_used': False, 'opens_at': None}
        if live:
            b = min(live, key=lambda x: x.end_at)          # the session that closes first
            until = max(x.end_at for x in live)            # back-to-back sessions keep it open
            if reopen and reopen.expires_at > until:
                until = reopen.expires_at
            out.update(state='open', booking=b, open_until=until)
            return out
        if reopen:
            b = next((x for x in bookings if x.id == reopen.booking_id), None)
            out.update(state='reopened', booking=b, open_until=reopen.expires_at, reopen=reopen)
            return out
        if scheduled:
            b = min(scheduled, key=lambda x: x.start_at)
            out.update(state='scheduled', booking=b, opens_at=b.start_at - early)
            return out
        upcoming = [b for b in bookings if b.end_at and b.end_at > now]
        unpaid = [b for b in upcoming if b.status in PAYABLE_STATUSES and b.payment_status != 'paid']
        if unpaid:
            out.update(state='awaiting_payment', booking=unpaid[0])
            return out
        pending = [b for b in upcoming if b.status == 'pending']
        if pending:
            out.update(state='awaiting_confirmation', booking=pending[0])
            return out
        ended = [b for b in bookings if b.status in SESSION_STATUSES and b.payment_status == 'paid'
                 and b.end_at and b.end_at <= now]
        if ended:
            last = max(ended, key=lambda x: x.end_at)
            out.update(state='closed' if last.id in closed_ids else 'ended', booking=last,
                       reopen_used=last.id in reopen_used)
            return out
        declined = [b for b in bookings if b.status == 'rejected']
        if declined:
            out.update(state='declined', booking=declined[-1])
            return out
        out['state'] = 'no_booking'
        return out

    def payload(student_id, tutor_id, viewer_id=None, now=None):
        """Session dict for the apps. Keeps the shape of the old /api/sessions responses
        (id, status, is_active, seconds_remaining, expires_at, ...) and adds the reason."""
        now = now or datetime.utcnow()
        ev = evaluate(student_id, tutor_id, now)
        b, state = ev['booking'], ev['state']
        viewer = 'tutor' if viewer_id is not None and int(viewer_id) == int(tutor_id) else 'student'
        key = 'ended_used' if viewer == 'tutor' and state == 'ended' and ev['reopen_used'] else state
        title, message = TEXT[viewer][key]
        is_open = state in OPEN_STATES
        until = ev['open_until']
        in_session = bool(b and b.start_at and b.start_at <= now and b.end_at and b.end_at > now)
        out = {
            'id': b.id if b else None,                        # booking id (the old session id)
            'booking_id': b.id if b else None,
            'student_id': student_id,
            'tutor_user_id': tutor_id,
            'conversation_id': None,
            'state': state,
            'status': {'open': 'active', 'reopened': 'reopened', 'ended': 'expired', 'closed': 'expired'}.get(state, 'locked'),
            'is_active': is_open,
            'title': title,
            'message': message,
            'started_at': _iso(b.start_at) if b else None,
            'expires_at': _iso(until) if is_open else (_iso(b.end_at) if b else None),
            'seconds_remaining': max(0, int((until - now).total_seconds())) if is_open and until else 0,
            'in_session': in_session,
            'session_starts_in': (max(0, int((b.start_at - now).total_seconds()))
                                  if b and b.start_at and b.start_at > now else 0),
            'opens_at': _iso(ev['opens_at']),
            'seconds_until_open': max(0, int((ev['opens_at'] - now).total_seconds())) if ev['opens_at'] else 0,
            'booking': ({'id': b.id, 'reference': b.reference, 'status': b.status, 'subject': b.subject,
                         'start_at': _iso(b.start_at), 'end_at': _iso(b.end_at),
                         'payment_status': b.payment_status or 'unpaid'} if b else None),
            'can_pay': viewer == 'student' and state == 'awaiting_payment',
            'can_reopen': viewer == 'tutor' and state == 'ended' and not ev['reopen_used'],
            'can_close': viewer == 'tutor' and state in ('ended', 'reopened'),
            'reopen_minutes': REOPEN_MINUTES,
            'reopened_at': _iso(ev['reopen'].reopened_at) if ev['reopen'] else None,
        }
        if state == 'open' and not in_session and b and b.start_at and b.start_at > now:
            out['message'] = ('Chat is open. Your session starts soon; the chat closes when it ends.' if viewer == 'student'
                              else 'Chat is open. It closes when the session ends.')
        return out

    def check_send(sender_id, receiver_id):
        """(ok, code, message) for sending a message. Non student-tutor pairs are not gated here."""
        pair = pair_of(sender_id, receiver_id)
        if not pair:
            return True, None, None
        p = payload(pair[0], pair[1], viewer_id=sender_id)
        if p['is_active']:
            return True, None, None
        return False, f"chat_{p['state']}", p['message']

    def push(student_id, tutor_id):
        """Send each side its own view of the access state (Socket.IO 'session_status_update')."""
        if not socketio:
            return
        for uid in (student_id, tutor_id):
            sid = active_connections.get(uid) or active_connections.get(str(uid))
            if sid:
                socketio.emit('session_status_update', payload(student_id, tutor_id, viewer_id=uid), room=sid)

    def _after_session_row(tutor, student_id, booking, status, now, expires_at):
        row = TutoringSession(student_id=student_id, tutor_user_id=tutor.id, booking_id=booking.id, started_at=now,
                              expires_at=expires_at, status=status, reopened_at=now, reopened_by=tutor.id)
        db.session.add(row)
        return row

    def reopen(tutor, student_id, now=None):
        """Tutor-only: one 30-minute follow-up after a session ends. Returns (payload, error, status)."""
        now = now or datetime.utcnow()
        if role(tutor) != 'tutor':
            return None, 'Only tutors can reopen a conversation.', 403
        ev = evaluate(student_id, tutor.id, now)
        if ev['state'] in OPEN_STATES:
            return None, 'This conversation is already open.', 409
        if ev['state'] == 'closed':
            return None, 'You closed this conversation. The student needs to book another session.', 409
        if ev['state'] != 'ended':
            return None, 'You can reopen a conversation after a paid session with this student has ended.', 409
        if ev['reopen_used']:
            return None, 'The 30-minute follow-up for this session has already been used. The student needs to book another session.', 409
        b = ev['booking']
        _after_session_row(tutor, student_id, b, 'reopened', now, now + timedelta(minutes=REOPEN_MINUTES))
        db.session.commit()
        if notify:
            notify(student_id, 'chat_reopened', 'Chat reopened',
                   f'{tutor.full_name} reopened your conversation for 30 minutes of follow-up questions.',
                   {'tutorId': tutor.id, 'bookingId': b.id, 'type': 'chat_reopened'},
                   dedupe_key=f'chat_reopened:{b.id}')
        push(student_id, tutor.id)
        return payload(student_id, tutor.id, viewer_id=tutor.id, now=now), None, 200

    def close(tutor, student_id, now=None):
        """Tutor-only: close the conversation after a session ended (also ends a follow-up early).
        The student must book another session to chat again."""
        now = now or datetime.utcnow()
        if role(tutor) != 'tutor':
            return None, 'Only tutors can close a conversation.', 403
        ev = evaluate(student_id, tutor.id, now)
        if ev['state'] not in ('ended', 'reopened'):
            msg = ('This conversation is already closed.' if ev['state'] == 'closed'
                   else 'You can close a conversation after the session has ended.')
            return None, msg, 409
        b = ev['booking']
        if ev['reopen'] is not None:
            ev['reopen'].expires_at = now          # the follow-up ends now
        _after_session_row(tutor, student_id, b, 'closed', now, now)
        db.session.commit()
        if notify:
            notify(student_id, 'chat_closed', 'Conversation closed',
                   f'{tutor.full_name} closed your conversation. Book another session to continue.',
                   {'tutorId': tutor.id, 'bookingId': b.id, 'type': 'chat_closed'},
                   dedupe_key=f'chat_closed:{b.id}')
        push(student_id, tutor.id)
        return payload(student_id, tutor.id, viewer_id=tutor.id, now=now), None, 200

    class Api:
        pass
    api = Api()
    api.evaluate, api.payload, api.check_send, api.push, api.reopen, api.close, api.pair_of = \
        evaluate, payload, check_send, push, reopen, close, pair_of
    return api
