"""
Tutor availability and the booking lifecycle (AI recommendation -> booking request ->
tutor accept/reject -> cancel/complete), with server-side validation and concurrency control.

Concurrency: booking creation and acceptance run in one transaction that first locks the
tutor's `user` row (SELECT ... FOR UPDATE on PostgreSQL), re-checks overlaps, then writes.
A partial unique index on (tutor_id, start_at) for pending/confirmed bookings is the
database-level backstop, so only one of several simultaneous requests for the same slot
can succeed even across workers.

Times are stored as naive UTC. Availability is defined in the tutor's IANA timezone
(default DEFAULT_TIMEZONE, Indian/Mauritius).
"""
import json
import os
import secrets
import threading
import time as _time
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import jsonify, request
from sqlalchemy import and_, or_
from sqlalchemy.exc import IntegrityError

import security
import mock_payment
from ext_models import ACTIVE_BOOKING_STATUSES, BOOKING_STATUSES

UTC = ZoneInfo('UTC')


def _env_int(name, default):
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def default_tz():
    return os.getenv('DEFAULT_TIMEZONE', 'Indian/Mauritius')


def allowed_durations():
    return sorted({int(x) for x in os.getenv('BOOKING_DURATIONS', '30,45,60,90,120').split(',') if x.strip().isdigit()})


def _tz(name):
    try:
        return ZoneInfo(name or default_tz())
    except (ZoneInfoNotFoundError, ValueError):
        return None


def _parse_hhmm(v):
    try:
        h, m = str(v).strip().split(':')[:2]
        return time(int(h), int(m))
    except (ValueError, AttributeError):
        return None


def _parse_date(v):
    try:
        return date.fromisoformat(str(v)[:10])
    except (ValueError, TypeError):
        return None


def parse_utc(v):
    """ISO string -> naive UTC datetime. Strings without an offset are treated as UTC."""
    if not v or not isinstance(v, str):
        return None
    try:
        dt = datetime.fromisoformat(v.replace('Z', '+00:00'))
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(UTC).replace(tzinfo=None)
    return dt.replace(second=0, microsecond=0)


def _iso(dt):
    return dt.isoformat() + 'Z' if dt else None


def _json_list(v):
    if not v:
        return []
    if isinstance(v, list):
        return v
    try:
        x = json.loads(v)
        return x if isinstance(x, list) else [x]
    except (ValueError, TypeError):
        return [s.strip() for s in str(v).split(',') if s.strip()]


def register(app, db, M, models, notify, safety=None, socketio=None):
    User, TutorProfile, Booking = models['User'], models['TutorProfile'], models['Booking']
    step = timedelta(minutes=_env_int('BOOKING_SLOT_STEP_MINUTES', 30))

    # ── availability computation ───────────────────────────────────────────
    def tutor_tz_name(tutor_user_id):
        r = M.TutorAvailabilityRule.query.filter_by(tutor_user_id=tutor_user_id).first()
        return r.timezone if r else default_tz()

    def busy_intervals(tutor_user_id, start, end, exclude_id=None):
        q = Booking.query.filter(Booking.tutor_id == tutor_user_id, Booking.status.in_(ACTIVE_BOOKING_STATUSES),
                                 Booking.start_at < end, Booking.end_at > start)
        if exclude_id:
            q = q.filter(Booking.id != exclude_id)
        return [(b.start_at, b.end_at) for b in q.all()]

    def compute_slots(tutor_user_id, from_date, days, duration_min, now=None):
        now = now or datetime.utcnow()
        lead = timedelta(minutes=_env_int('BOOKING_MIN_LEAD_MINUTES', 60))
        dur = timedelta(minutes=duration_min)
        rules = M.TutorAvailabilityRule.query.filter_by(tutor_user_id=tutor_user_id).all()
        blocked_days = {u.date for u in M.TutorUnavailableDate.query.filter(
            M.TutorUnavailableDate.tutor_user_id == tutor_user_id,
            M.TutorUnavailableDate.date >= from_date - timedelta(days=1),
            M.TutorUnavailableDate.date <= from_date + timedelta(days=days + 1)).all()}
        range_start = datetime.combine(from_date - timedelta(days=1), time(0))
        busy = busy_intervals(tutor_user_id, range_start, range_start + timedelta(days=days + 3))
        out = {}
        for i in range(days):
            d = from_date + timedelta(days=i)
            if d in blocked_days:
                continue
            starts = set()
            for r in rules:
                if not ((r.weekday is not None and r.weekday == d.weekday()) or r.specific_date == d):
                    continue
                tz = _tz(r.timezone) or _tz(default_tz())
                cur = datetime.combine(d, r.start_time)
                end_local = datetime.combine(d, r.end_time)
                while cur + dur <= end_local:
                    s_utc = cur.replace(tzinfo=tz).astimezone(UTC).replace(tzinfo=None)
                    e_utc = s_utc + dur
                    if s_utc >= now + lead and not any(bs < e_utc and be > s_utc for bs, be in busy):
                        starts.add((s_utc, cur.strftime('%H:%M')))
                    cur += step
            if starts:
                out[d.isoformat()] = [{'start_at': _iso(s), 'end_at': _iso(s + dur), 'local_time': lt}
                                      for s, lt in sorted(starts)]
        return out

    def slot_is_available(tutor_user_id, start_utc, duration_min, exclude_id=None):
        tz = _tz(tutor_tz_name(tutor_user_id)) or _tz(default_tz())
        local_day = start_utc.replace(tzinfo=UTC).astimezone(tz).date()
        slots = compute_slots(tutor_user_id, local_day - timedelta(days=1), 3, duration_min)
        wanted = _iso(start_utc)
        ok = any(s['start_at'] == wanted for day in slots.values() for s in day)
        if ok and exclude_id is not None:
            return ok
        return ok

    # ── serialisers ────────────────────────────────────────────────────────
    def tutor_info(u, p):
        return {'tutor_user_id': u.id, 'tutor_profile_id': p.id if p else None, 'name': u.full_name,
                'avatar': f'https://ui-avatars.com/api/?name={u.full_name}',
                'subjects': _json_list(p.expertise) if p else [], 'topics': _json_list(p.topics) if p else [],
                'qualifications': {'education': p.education if p else None,
                                   'certifications': _json_list(p.certifications) if p else [],
                                   'specializations': _json_list(p.specializations) if p else []},
                'years_experience': p.years_experience if p else None, 'languages': _json_list(p.languages) if p else [],
                'hourly_rate': p.hourly_rate if p else None, 'currency': (p.price_currency if p else None) or 'MUR',
                'rating': p.rating if p else None, 'total_sessions': p.total_sessions if p else 0,
                'modality': (p.modality if p else None) or 'online', 'location': p.location if p else None,
                'min_session_length': p.min_session_length if p else None, 'verified': bool(p and p.verified)}

    def booking_dict(b, viewer_id=None):
        other_id = b.tutor_id if viewer_id == b.student_id else b.student_id
        tutor = User.query.get(b.tutor_id)
        student = User.query.get(b.student_id)
        prof = TutorProfile.query.filter_by(user_id=b.tutor_id).first()
        return {'id': b.id, 'reference': b.reference, 'status': b.status, 'status_reason': b.status_reason,
                'subject': b.subject, 'topic': b.topic, 'start_at': _iso(b.start_at), 'end_at': _iso(b.end_at),
                'duration_minutes': b.duration, 'timezone': b.timezone, 'local_date': b.date, 'local_time': b.time,
                'mode': b.mode, 'requirements': b.requirements, 'match_score': b.match_score,
                'created_at': _iso(b.created_at), 'updated_at': _iso(b.updated_at),
                'cancelled_by': b.cancelled_by,
                'payment': mock_payment.payment_summary(b),
                'can_pay': (viewer_id == b.student_id and b.status == 'confirmed'
                            and (b.payment_status or 'unpaid') != 'paid' and bool(b.end_at) and b.end_at > datetime.utcnow()),
                'rated': bool(getattr(b, 'student_rated_at', None)),
                'can_rate': (viewer_id == b.student_id and b.status == 'completed'
                             and not getattr(b, 'student_rated_at', None)),
                'tutor': {'id': tutor.id, 'name': tutor.full_name, 'profile_id': prof.id if prof else None,
                          'hourly_rate': prof.hourly_rate if prof else None,
                          'currency': (prof.price_currency if prof else None) or 'MUR'} if tutor else None,
                'student': {'id': student.id, 'name': student.full_name,
                            'grade': (student.student_profile.grade if student.student_profile else None)} if student else None,
                'partner_id': other_id,
                'can_cancel': can_cancel(b, viewer_id)[0] if viewer_id else False}

    def can_cancel(b, uid):
        if b.status not in ACTIVE_BOOKING_STATUSES or uid not in (b.student_id, b.tutor_id):
            return False, 'This booking cannot be cancelled'
        now = datetime.utcnow()
        if b.start_at and b.start_at <= now:
            return False, 'The session has already started'
        if uid == b.student_id and b.status == 'confirmed':
            notice = timedelta(hours=_env_int('BOOKING_CANCEL_NOTICE_HOURS', 24))
            if b.start_at - now < notice:
                return False, f'Confirmed sessions can be cancelled up to {notice.seconds // 3600 + notice.days * 24} hours before the start'
        return True, None

    def auto_complete(q_filter):
        """Confirmed sessions whose end has passed become completed."""
        rows = Booking.query.filter(q_filter, Booking.status == 'confirmed', Booking.end_at < datetime.utcnow()).all()
        for b in rows:
            b.status, b.updated_at = 'completed', datetime.utcnow()
        if rows:
            db.session.commit()

    def lock_tutor(tutor_user_id):
        # Serialises concurrent writes for one tutor (no-op on SQLite, which serialises writers anyway)
        db.session.query(User.id).filter(User.id == tutor_user_id).with_for_update().first()

    # ── tutor availability management ──────────────────────────────────────
    def rule_dict(r):
        return {'id': r.id, 'weekday': r.weekday, 'date': r.specific_date.isoformat() if r.specific_date else None,
                'start': r.start_time.strftime('%H:%M'), 'end': r.end_time.strftime('%H:%M'), 'timezone': r.timezone}

    @app.route('/api/availability/me', methods=['GET'])
    @security.roles_required('tutor')
    def availability_get_mine():
        me = security.current_user()
        rules = M.TutorAvailabilityRule.query.filter_by(tutor_user_id=me.id).order_by(
            M.TutorAvailabilityRule.weekday, M.TutorAvailabilityRule.specific_date, M.TutorAvailabilityRule.start_time).all()
        un = M.TutorUnavailableDate.query.filter(M.TutorUnavailableDate.tutor_user_id == me.id,
                                                 M.TutorUnavailableDate.date >= date.today()).order_by(M.TutorUnavailableDate.date).all()
        return jsonify({'timezone': tutor_tz_name(me.id),
                        'weekly': [rule_dict(r) for r in rules if r.weekday is not None],
                        'dates': [rule_dict(r) for r in rules if r.specific_date is not None and r.specific_date >= date.today()],
                        'unavailable': [{'id': u.id, 'date': u.date.isoformat(), 'reason': u.reason} for u in un]}), 200

    def _validate_window(item):
        s, e = _parse_hhmm(item.get('start')), _parse_hhmm(item.get('end'))
        if not s or not e or s >= e:
            return None, None, 'start and end must be HH:MM with start before end'
        if (datetime.combine(date.today(), e) - datetime.combine(date.today(), s)) < timedelta(minutes=min(allowed_durations() or [30])):
            return None, None, 'window is shorter than the shortest session'
        return s, e, None

    @app.route('/api/availability/me/weekly', methods=['PUT'])
    @security.roles_required('tutor')
    def availability_set_weekly():
        me = security.current_user()
        data = request.get_json(silent=True) or {}
        tzname = data.get('timezone') or tutor_tz_name(me.id)
        if not _tz(tzname):
            return jsonify({'error': 'Unknown timezone'}), 400
        rules = data.get('rules')
        if not isinstance(rules, list) or len(rules) > 70:
            return jsonify({'error': 'rules must be a list (max 70)'}), 400
        parsed = []
        for item in rules:
            try:
                wd = int(item.get('weekday'))
            except (TypeError, ValueError, AttributeError):
                return jsonify({'error': 'weekday must be 0 (Mon) to 6 (Sun)'}), 400
            if not 0 <= wd <= 6:
                return jsonify({'error': 'weekday must be 0 (Mon) to 6 (Sun)'}), 400
            s, e, err = _validate_window(item)
            if err:
                return jsonify({'error': err}), 400
            for (w2, s2, e2) in parsed:
                if w2 == wd and s < e2 and s2 < e:
                    return jsonify({'error': f'overlapping windows on weekday {wd}'}), 400
            parsed.append((wd, s, e))
        M.TutorAvailabilityRule.query.filter(M.TutorAvailabilityRule.tutor_user_id == me.id,
                                             M.TutorAvailabilityRule.weekday.isnot(None)).delete(synchronize_session=False)
        for wd, s, e in parsed:
            db.session.add(M.TutorAvailabilityRule(tutor_user_id=me.id, weekday=wd, start_time=s, end_time=e, timezone=tzname))
        M.TutorAvailabilityRule.query.filter_by(tutor_user_id=me.id).update({'timezone': tzname}, synchronize_session=False)
        db.session.commit()
        return availability_get_mine()

    @app.route('/api/availability/me/dates', methods=['POST'])
    @security.roles_required('tutor')
    def availability_add_date():
        me = security.current_user()
        data = request.get_json(silent=True) or {}
        d = _parse_date(data.get('date'))
        if not d or d < date.today():
            return jsonify({'error': 'date must be today or later (YYYY-MM-DD)'}), 400
        s, e, err = _validate_window(data)
        if err:
            return jsonify({'error': err}), 400
        r = M.TutorAvailabilityRule(tutor_user_id=me.id, specific_date=d, start_time=s, end_time=e, timezone=tutor_tz_name(me.id))
        db.session.add(r)
        db.session.commit()
        return jsonify(rule_dict(r)), 201

    @app.route('/api/availability/me/rules/<int:rule_id>', methods=['DELETE'])
    @security.roles_required('tutor')
    def availability_delete_rule(rule_id):
        me = security.current_user()
        r = M.TutorAvailabilityRule.query.filter_by(id=rule_id, tutor_user_id=me.id).first()
        if not r:
            return jsonify({'error': 'Not found'}), 404
        db.session.delete(r)
        db.session.commit()
        return jsonify({'success': True}), 200

    @app.route('/api/availability/me/unavailable', methods=['POST'])
    @security.roles_required('tutor')
    def availability_block_date():
        me = security.current_user()
        data = request.get_json(silent=True) or {}
        d = _parse_date(data.get('date'))
        if not d or d < date.today():
            return jsonify({'error': 'date must be today or later (YYYY-MM-DD)'}), 400
        if not M.TutorUnavailableDate.query.filter_by(tutor_user_id=me.id, date=d).first():
            db.session.add(M.TutorUnavailableDate(tutor_user_id=me.id, date=d, reason=(data.get('reason') or '')[:200] or None))
            db.session.commit()
        affected = Booking.query.filter(Booking.tutor_id == me.id, Booking.status.in_(ACTIVE_BOOKING_STATUSES),
                                        Booking.date == d.isoformat()).count()
        return jsonify({'success': True, 'existing_bookings_on_date': affected,
                        'note': 'Existing bookings on this date are not cancelled automatically.' if affected else None}), 201

    @app.route('/api/availability/me/unavailable/<int:item_id>', methods=['DELETE'])
    @security.roles_required('tutor')
    def availability_unblock_date(item_id):
        me = security.current_user()
        row = M.TutorUnavailableDate.query.filter_by(id=item_id, tutor_user_id=me.id).first()
        if not row:
            return jsonify({'error': 'Not found'}), 404
        db.session.delete(row)
        db.session.commit()
        return jsonify({'success': True}), 200

    # ── public-to-logged-in: tutor info + slots ─────────────────────────────
    def load_tutor(tutor_user_id):
        u = User.query.get(tutor_user_id)
        if not u or u.user_type != 'tutor':
            return None, None
        return u, TutorProfile.query.filter_by(user_id=u.id).first()

    @app.route('/api/availability/tutor/<int:tutor_user_id>/slots', methods=['GET'])
    @security.auth_required
    def availability_slots(tutor_user_id):
        u, p = load_tutor(tutor_user_id)
        if not u:
            return jsonify({'error': 'Tutor not found'}), 404
        try:
            duration = int(request.args.get('duration', 60))
            days = max(1, min(31, int(request.args.get('days', 14))))
        except ValueError:
            return jsonify({'error': 'duration and days must be integers'}), 400
        if duration not in allowed_durations():
            return jsonify({'error': 'Unsupported duration', 'allowed': allowed_durations()}), 400
        start = _parse_date(request.args.get('from')) or date.today()
        if start < date.today():
            start = date.today()
        return jsonify({'tutor_user_id': u.id, 'timezone': tutor_tz_name(u.id), 'duration_minutes': duration,
                        'slots': compute_slots(u.id, start, days, duration)}), 200

    @app.route('/api/bookings/tutor/<int:tutor_user_id>/info', methods=['GET'])
    @security.auth_required
    def bookings_tutor_info(tutor_user_id):
        u, p = load_tutor(tutor_user_id)
        if not u:
            return jsonify({'error': 'Tutor not found'}), 404
        info = tutor_info(u, p)
        info['durations'] = allowed_durations()
        info['timezone'] = tutor_tz_name(u.id)
        info['has_availability'] = M.TutorAvailabilityRule.query.filter_by(tutor_user_id=u.id).first() is not None
        info['requires_approval'] = os.getenv('BOOKING_REQUIRES_TUTOR_APPROVAL', 'true').lower() == 'true'
        return jsonify(info), 200

    # ── booking lifecycle ──────────────────────────────────────────────────
    def _ref():
        return 'BK-' + ''.join(secrets.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(8))

    @app.route('/api/bookings', methods=['POST'], endpoint='bookings_create')
    @security.roles_required('student')
    def bookings_create():
        me = security.current_user()
        data = request.get_json(silent=True) or {}
        try:
            tutor_id = int(data.get('tutor_user_id'))
            duration = int(data.get('duration_minutes') or 60)
        except (TypeError, ValueError):
            return jsonify({'error': 'tutor_user_id and duration_minutes must be integers'}), 400
        tutor, prof = load_tutor(tutor_id)
        if not tutor:
            return jsonify({'error': 'Tutor not found'}), 404
        if prof is not None and not prof.verified and os.getenv('BOOKING_ALLOW_UNVERIFIED', 'false').lower() != 'true':
            return jsonify({'error': 'This tutor is not accepting bookings yet'}), 400
        subject = (data.get('subject') or '').strip()[:100]
        if not subject:
            return jsonify({'error': 'subject is required'}), 400
        subjects = [str(s).lower() for s in _json_list(prof.expertise if prof else None)]
        if subjects and subject.lower() not in subjects:
            return jsonify({'error': 'This tutor does not teach that subject', 'subjects': _json_list(prof.expertise)}), 400
        if duration not in allowed_durations():
            return jsonify({'error': 'Unsupported duration', 'allowed': allowed_durations()}), 400
        try:
            if prof and prof.min_session_length and duration < int(prof.min_session_length):
                return jsonify({'error': f'This tutor\'s minimum session is {prof.min_session_length} minutes'}), 400
        except ValueError:
            pass
        mode = (data.get('mode') or 'online').lower()
        tutor_modality = (prof.modality if prof else None) or 'hybrid'
        if mode not in ('online', 'in_person') or (tutor_modality in ('online', 'in_person') and mode != tutor_modality):
            return jsonify({'error': f'This tutor offers {tutor_modality.replace("_", "-")} sessions only'}), 400
        start = parse_utc(data.get('start_at'))
        if not start:
            return jsonify({'error': 'start_at must be an ISO-8601 datetime'}), 400
        if start <= datetime.utcnow():
            return jsonify({'error': 'Bookings cannot be made in the past'}), 400
        if safety and safety.is_blocked_between(me.id, tutor.id):
            return jsonify({'error': 'You cannot book this tutor'}), 403
        end = start + timedelta(minutes=duration)
        requirements = (data.get('requirements') or '').strip()[:2000] or None
        topic = (data.get('topic') or '').strip()[:200] or None
        match_score = data.get('match_score') if isinstance(data.get('match_score'), (int, float)) else None

        try:
            lock_tutor(tutor.id)
            dup = Booking.query.filter(Booking.student_id == me.id, Booking.tutor_id == tutor.id,
                                       Booking.start_at == start, Booking.status.in_(ACTIVE_BOOKING_STATUSES)).first()
            if dup:
                db.session.rollback()
                return jsonify({'error': 'duplicate_booking', 'message': 'You already requested this slot.',
                                'booking': booking_dict(dup, me.id)}), 409
            if not slot_is_available(tutor.id, start, duration):
                db.session.rollback()
                return jsonify({'error': 'slot_unavailable',
                                'message': 'That time is no longer available. Please choose another slot.'}), 409
            if Booking.query.filter(Booking.student_id == me.id, Booking.status.in_(ACTIVE_BOOKING_STATUSES),
                                    Booking.start_at < end, Booking.end_at > start).first():
                db.session.rollback()
                return jsonify({'error': 'student_conflict', 'message': 'You already have a session at that time.'}), 409
            tzname = tutor_tz_name(tutor.id)
            local = start.replace(tzinfo=UTC).astimezone(_tz(tzname))
            requires_approval = os.getenv('BOOKING_REQUIRES_TUTOR_APPROVAL', 'true').lower() == 'true'
            b = Booking(reference=_ref(), tutor_id=tutor.id, tutor_profile_id=prof.id if prof else None,
                        student_id=me.id, subject=subject, topic=topic, start_at=start, end_at=end, duration=duration,
                        date=local.date().isoformat(), time=local.strftime('%H:%M'), timezone=tzname, mode=mode,
                        requirements=requirements, notes=requirements, match_score=match_score,
                        status='pending' if requires_approval else 'confirmed',
                        created_at=datetime.utcnow(), updated_at=datetime.utcnow())
            db.session.add(b)
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify({'error': 'slot_unavailable',
                            'message': 'Someone booked that time a moment ago. Please choose another slot.'}), 409
        when = f'{b.date} {b.time} ({b.timezone})'
        notify(tutor.id, 'booking_requested', 'New booking request' if b.status == 'pending' else 'New session booked',
               f'{me.full_name} – {subject}, {when}', {'bookingId': b.id}, dedupe_key=f'booking:{b.id}:created:tutor')
        notify(me.id, 'booking_submitted', 'Booking request sent' if b.status == 'pending' else 'Session booked',
               f'{tutor.full_name} – {subject}, {when}. Ref {b.reference}', {'bookingId': b.id},
               dedupe_key=f'booking:{b.id}:created:student')
        return jsonify({'success': True, 'booking': booking_dict(b, me.id)}), 201

    @app.route('/api/bookings/mine', methods=['GET'])
    @security.roles_required('student', 'tutor')
    def bookings_mine():
        me = security.current_user()
        field = Booking.tutor_id if security.role_of(me) == 'tutor' else Booking.student_id
        auto_complete(field == me.id)
        q = Booking.query.filter(field == me.id, Booking.start_at.isnot(None))
        status = request.args.get('status')
        if status in BOOKING_STATUSES:
            q = q.filter(Booking.status == status)
        elif status == 'upcoming':
            q = q.filter(Booking.status.in_(ACTIVE_BOOKING_STATUSES), Booking.end_at > datetime.utcnow())
        rows = q.order_by(Booking.start_at.desc()).limit(200).all()
        counts = {s: Booking.query.filter(field == me.id, Booking.status == s, Booking.start_at.isnot(None)).count()
                  for s in BOOKING_STATUSES}
        return jsonify({'role': security.role_of(me), 'bookings': [booking_dict(b, me.id) for b in rows],
                        'counts': counts}), 200

    def load_booking_for(bid, me, allow_admin=True):
        b = Booking.query.get(bid)
        if not b or b.start_at is None:
            return None, (jsonify({'error': 'Booking not found'}), 404)
        if me.id not in (b.student_id, b.tutor_id) and not (allow_admin and security.role_of(me) == 'admin'):
            return None, (jsonify({'error': 'Booking not found'}), 404)
        return b, None

    @app.route('/api/bookings/<int:bid>', methods=['GET'])
    @security.auth_required
    def bookings_get(bid):
        me = security.current_user()
        b, err = load_booking_for(bid, me)
        if err:
            return err
        return jsonify(booking_dict(b, me.id)), 200

    def _transition(b, new, reason, actor):
        b.status, b.status_reason, b.updated_at = new, reason, datetime.utcnow()
        if new == 'cancelled':
            b.cancelled_by = actor.id
        db.session.commit()
        other = b.student_id if actor.id == b.tutor_id else b.tutor_id
        labels = {'confirmed': ('Booking accepted', 'accepted'), 'rejected': ('Booking declined', 'declined'),
                  'cancelled': ('Booking cancelled', 'cancelled'), 'completed': ('Session completed', 'marked complete')}
        title, verb = labels[new]
        notify(other, f'booking_{new}', title,
               f'{actor.full_name} {verb} the {b.subject} session on {b.date} at {b.time}.' + (f' Reason: {reason}' if reason else ''),
               {'bookingId': b.id}, dedupe_key=f'booking:{b.id}:{new}')
        if new in ('cancelled',):
            notify(actor.id, f'booking_{new}', title, f'You {verb} the {b.subject} session on {b.date} at {b.time}.',
                   {'bookingId': b.id}, dedupe_key=f'booking:{b.id}:{new}:self', send_push=False)

    @app.route('/api/bookings/<int:bid>/accept', methods=['POST'])
    @security.roles_required('tutor')
    def bookings_accept(bid):
        me = security.current_user()
        b, err = load_booking_for(bid, me, allow_admin=False)
        if err:
            return err
        if b.tutor_id != me.id:
            return jsonify({'error': 'Only the tutor can accept this booking'}), 403
        try:
            lock_tutor(me.id)
            db.session.refresh(b)
            if b.status != 'pending':
                db.session.rollback()
                return jsonify({'error': f'Booking is {b.status}, not pending'}), 409
            if b.start_at <= datetime.utcnow():
                db.session.rollback()
                return jsonify({'error': 'This session time has passed'}), 409
            clash = Booking.query.filter(Booking.tutor_id == me.id, Booking.status == 'confirmed', Booking.id != b.id,
                                         Booking.start_at < b.end_at, Booking.end_at > b.start_at).first()
            if clash:
                db.session.rollback()
                return jsonify({'error': 'You already have a confirmed session at that time'}), 409
            _transition(b, 'confirmed', None, me)
        except IntegrityError:
            db.session.rollback()
            return jsonify({'error': 'Conflict, please retry'}), 409
        return jsonify({'success': True, 'booking': booking_dict(b, me.id)}), 200

    @app.route('/api/bookings/<int:bid>/reject', methods=['POST'])
    @security.roles_required('tutor')
    def bookings_reject(bid):
        me = security.current_user()
        b, err = load_booking_for(bid, me, allow_admin=False)
        if err:
            return err
        if b.tutor_id != me.id:
            return jsonify({'error': 'Only the tutor can decline this booking'}), 403
        if b.status != 'pending':
            return jsonify({'error': f'Booking is {b.status}, not pending'}), 409
        reason = ((request.get_json(silent=True) or {}).get('reason') or '').strip()[:500] or None
        _transition(b, 'rejected', reason, me)
        return jsonify({'success': True, 'booking': booking_dict(b, me.id)}), 200

    @app.route('/api/bookings/<int:bid>/cancel', methods=['POST'])
    @security.roles_required('student', 'tutor')
    def bookings_cancel(bid):
        me = security.current_user()
        b, err = load_booking_for(bid, me, allow_admin=False)
        if err:
            return err
        ok, why = can_cancel(b, me.id)
        if not ok:
            return jsonify({'error': why}), 409
        reason = ((request.get_json(silent=True) or {}).get('reason') or '').strip()[:500] or None
        if me.id == b.tutor_id and b.status == 'confirmed' and not reason:
            return jsonify({'error': 'Please give the student a reason for cancelling'}), 400
        _transition(b, 'cancelled', reason, me)
        return jsonify({'success': True, 'booking': booking_dict(b, me.id)}), 200

    @app.route('/api/bookings/<int:bid>/complete', methods=['POST'])
    @security.roles_required('tutor')
    def bookings_complete(bid):
        me = security.current_user()
        b, err = load_booking_for(bid, me, allow_admin=False)
        if err:
            return err
        if b.tutor_id != me.id:
            return jsonify({'error': 'Only the tutor can complete this booking'}), 403
        if b.status != 'confirmed' or b.start_at > datetime.utcnow():
            return jsonify({'error': 'Only confirmed sessions that have started can be completed'}), 409
        _transition(b, 'completed', None, me)
        return jsonify({'success': True, 'booking': booking_dict(b, me.id)}), 200

    # ── reminders ───────────────────────────────────────────────────────────
    def send_due_reminders(now=None):
        now = now or datetime.utcnow()
        window = timedelta(minutes=_env_int('BOOKING_REMINDER_MINUTES', 60))
        rows = Booking.query.filter(Booking.status == 'confirmed', Booking.start_at > now,
                                    Booking.start_at <= now + window).all()
        sent = 0
        for b in rows:
            for uid, other in ((b.student_id, b.tutor_id), (b.tutor_id, b.student_id)):
                partner = User.query.get(other)
                if notify(uid, 'booking_reminder', 'Upcoming session',
                          f'{b.subject} with {partner.full_name if partner else "your partner"} at {b.time} ({b.timezone}).',
                          {'bookingId': b.id}, dedupe_key=f'booking:{b.id}:reminder:{uid}'):
                    sent += 1
        return sent

    @app.route('/api/admin/bookings/send-reminders', methods=['POST'])
    @security.admin_required
    def admin_send_reminders():
        return jsonify({'sent': send_due_reminders()}), 200

    if os.getenv('BOOKING_REMINDERS_ENABLED', 'true').lower() == 'true' and socketio is not None and not app.testing:
        interval = _env_int('BOOKING_REMINDER_INTERVAL_SECONDS', 300)

        def loop():
            while True:
                socketio.sleep(interval)
                try:
                    with app.app_context():
                        send_due_reminders()
                except Exception as e:
                    print(f'[BOOKING] reminder job failed: {e}')
        socketio.start_background_task(loop)

    class Api:
        pass
    api = Api()
    api.compute_slots, api.send_due_reminders, api.slot_is_available = compute_slots, send_due_reminders, slot_is_available
    return api
