"""
MOCK QR payment for confirmed bookings. A SIMULATION FOR TESTING: no payment gateway is called and
no money moves. Every response carries "mock": true and the apps label the screen as a test.

Flow (student only, own booking only):
  1. Tutor confirms the booking (booking.py, status 'confirmed').
  2. POST /api/bookings/<id>/payment/qr      -> a single-use token, valid PAYMENT_QR_TTL_MINUTES
                                                  (default 15); issuing a new one replaces the old one.
  3. POST /api/bookings/<id>/payment/confirm -> {token} (or the scanned QR text), method 'scan' | 'button'
                                                  ("Paid" bypasses the camera but still needs the token).
  4. Booking becomes payment_status 'paid'; tutor notified; chat access re-evaluated (chat_access.py).

Rejected: other people's bookings (404, so ids can't be probed), unconfirmed/declined/cancelled
bookings, sessions that already ended, expired or wrong tokens, and second payments (409).
The final update is conditional (WHERE payment_status = 'unpaid' AND payment_token = ...), so two
simultaneous confirms cannot both succeed.
"""
import hmac
import os
import secrets
from datetime import datetime, timedelta

from flask import jsonify, request

import security

QR_PREFIX = 'EDUCONNECT-MOCKPAY:v1:'


def _iso(dt):
    return dt.isoformat() + 'Z' if dt else None


def _ttl_minutes():
    try:
        return max(1, min(120, int(os.getenv('PAYMENT_QR_TTL_MINUTES', '15'))))
    except ValueError:
        return 15


def qr_payload(booking, token):
    return f'{QR_PREFIX}{booking.reference or booking.id}:{token}'


def token_from(value):
    """Accept the bare token or the full scanned QR text."""
    v = (value or '').strip()
    if v.startswith(QR_PREFIX):
        v = v.rsplit(':', 1)[-1]
    return v


def amount_for(booking, profile):
    rate = getattr(profile, 'hourly_rate', None) if profile else None
    if rate is None or not booking.duration:
        return None, (getattr(profile, 'price_currency', None) if profile else None) or 'MUR'
    return round(float(rate) * booking.duration / 60.0, 2), (profile.price_currency or 'MUR')


def payment_summary(b):
    """Payment fields for booking_dict (never includes the token)."""
    return {'status': b.payment_status or 'unpaid', 'paid_at': _iso(b.paid_at), 'method': b.payment_method,
            'amount': b.payment_amount, 'currency': b.payment_currency, 'mock': True}


def register(app, db, models, notify, chat_access=None):
    Booking, TutorProfile, User = models['Booking'], models['TutorProfile'], models['User']

    def own_booking(bid, me):
        b = Booking.query.get(bid)
        if not b or b.student_id != me.id:
            return None, (jsonify({'error': 'not_found', 'message': 'Booking not found.'}), 404)
        return b, None

    def payable(b, now):
        if (b.payment_status or 'unpaid') == 'paid':
            return 'already_paid', 'This session has already been paid.', 409
        if b.status == 'pending':
            return 'not_confirmed', 'The tutor has not confirmed this session yet.', 409
        if b.status != 'confirmed':
            return 'not_payable', f'This booking is {b.status} and cannot be paid.', 409
        if not b.end_at or b.end_at <= now:
            return 'session_ended', 'This session has already ended.', 409
        return None, None, None

    @app.route('/api/bookings/<int:bid>/payment/qr', methods=['POST'], endpoint='payment_qr')
    @security.roles_required('student')
    def payment_qr(bid):
        me = security.current_user()
        b, err = own_booking(bid, me)
        if err:
            return err
        now = datetime.utcnow()
        code, msg, status = payable(b, now)
        if code:
            return jsonify({'error': code, 'message': msg, 'mock': True}), status
        prof = TutorProfile.query.filter_by(user_id=b.tutor_id).first()
        amount, currency = amount_for(b, prof)
        b.payment_token = secrets.token_urlsafe(24)
        b.payment_token_expires_at = now + timedelta(minutes=_ttl_minutes())
        b.payment_amount, b.payment_currency = amount, currency
        if not b.payment_status:
            b.payment_status = 'unpaid'
        db.session.commit()
        return jsonify({'mock': True, 'booking_id': b.id, 'reference': b.reference, 'token': b.payment_token,
                        'qr_payload': qr_payload(b, b.payment_token), 'expires_at': _iso(b.payment_token_expires_at),
                        'amount': amount, 'currency': currency,
                        'notice': 'Test payment only. No money is charged.'}), 201

    @app.route('/api/bookings/<int:bid>/payment/confirm', methods=['POST'], endpoint='payment_confirm')
    @security.roles_required('student')
    def payment_confirm(bid):
        me = security.current_user()
        b, err = own_booking(bid, me)
        if err:
            return err
        d = request.get_json(silent=True) or {}
        method = d.get('method')
        if method not in ('scan', 'button'):
            return jsonify({'error': 'invalid_method', 'message': "method must be 'scan' or 'button'.", 'mock': True}), 400
        now = datetime.utcnow()
        code, msg, status = payable(b, now)
        if code:
            return jsonify({'error': code, 'message': msg, 'mock': True}), status
        token = token_from(d.get('token') or d.get('qr'))
        if not token or not b.payment_token or not hmac.compare_digest(token, b.payment_token):
            return jsonify({'error': 'invalid_token', 'message': 'This QR code is not valid for this booking. Generate a new one.',
                            'mock': True}), 400
        if not b.payment_token_expires_at or b.payment_token_expires_at <= now:
            return jsonify({'error': 'expired_token', 'message': 'This QR code has expired. Generate a new one.',
                            'mock': True}), 410
        updated = (Booking.query.filter(Booking.id == b.id, Booking.payment_token == token,
                                        db.or_(Booking.payment_status.is_(None), Booking.payment_status == 'unpaid'))
                   .update({Booking.payment_status: 'paid', Booking.paid_at: now,
                            Booking.payment_method: 'mock_qr_scan' if method == 'scan' else 'mock_paid_button',
                            Booking.payment_token: None, Booking.payment_token_expires_at: None,
                            Booking.updated_at: now}, synchronize_session=False))
        if updated != 1:
            db.session.rollback()
            return jsonify({'error': 'already_paid', 'message': 'This session has already been paid.', 'mock': True}), 409
        db.session.commit()
        db.session.refresh(b)
        notify(b.tutor_id, 'booking_paid', 'Session paid (test payment)',
               f'{me.full_name} paid for the {b.subject} session on {b.date} at {b.time}. Chat opens when the session starts.',
               {'bookingId': b.id}, dedupe_key=f'booking:{b.id}:paid')
        notify(me.id, 'booking_paid', 'Payment complete (test)',
               f'Your {b.subject} session on {b.date} at {b.time} is paid. Chat with your tutor opens when the session starts.',
               {'bookingId': b.id}, dedupe_key=f'booking:{b.id}:paid:self', send_push=False)
        if chat_access:
            chat_access.push(b.student_id, b.tutor_id)
        return jsonify({'success': True, 'mock': True, 'booking_id': b.id, 'payment': payment_summary(b),
                        'chat': chat_access.payload(b.student_id, b.tutor_id, viewer_id=me.id) if chat_access else None}), 200
