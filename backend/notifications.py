"""
In-app notifications built on the existing delivery channels: a persisted row (so the app
can list them), a Socket.IO event to every open session of the user (`notification`),
and a push through the existing FCM/Expo pipeline (push.py via call_system).

`dedupe_key` is unique in the table, so the same event (e.g. "booking 12 accepted") is
stored and pushed at most once even if the code path runs twice.
"""
import json
from datetime import datetime

from flask import jsonify, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from sqlalchemy.exc import IntegrityError

import push

_state = {}


def notify(user_id, kind, title, body='', data=None, dedupe_key=None, send_push=True):
    db, M = _state['db'], _state['M']
    if user_id is None:
        return None
    if dedupe_key and M.AppNotification.query.filter_by(dedupe_key=dedupe_key).first():
        return None
    row = M.AppNotification(user_id=int(user_id), kind=kind, title=title[:200], body=(body or '')[:500],
                            data=json.dumps(data or {}), dedupe_key=dedupe_key)
    db.session.add(row)
    try:
        db.session.commit()
    except IntegrityError:          # concurrent duplicate
        db.session.rollback()
        return None
    payload = serialize(row)
    handle = _state.get('call_system')
    try:
        if handle:
            handle.emit_to_user(user_id, 'notification', payload)
            if send_push:
                handle.push_to_user(user_id, {
                    'kind': 'message', 'title': title, 'body': body or '',
                    'app_data': {'type': 'notification', 'v': 1, 'kind': kind, 'notificationId': row.id,
                                 **{k: v for k, v in (data or {}).items() if isinstance(v, (str, int, float, bool))}},
                    'channel': push.MESSAGE_CHANNEL, 'sound': 'default', 'ttl': 86400,
                    'high_priority': False, 'visible': True,
                })
    except Exception as e:  # delivery problems never break the business action
        print(f'[NOTIFY] delivery failed for user {user_id}: {e}')
    return row


def serialize(n):
    try:
        data = json.loads(n.data or '{}')
    except ValueError:
        data = {}
    return {'id': n.id, 'kind': n.kind, 'title': n.title, 'body': n.body, 'data': data,
            'read': n.read_at is not None, 'created_at': n.created_at.isoformat() + 'Z'}


def register(app, db, M, call_system=None):
    _state.update(db=db, M=M, call_system=call_system)

    @app.route('/api/notifications', methods=['GET'])
    @jwt_required()
    def notifications_list():
        uid = int(get_jwt_identity())
        q = M.AppNotification.query.filter_by(user_id=uid)
        if request.args.get('unread') == 'true':
            q = q.filter(M.AppNotification.read_at.is_(None))
        rows = q.order_by(M.AppNotification.created_at.desc()).limit(min(int(request.args.get('limit', 50) or 50), 100)).all()
        unread = M.AppNotification.query.filter_by(user_id=uid).filter(M.AppNotification.read_at.is_(None)).count()
        return jsonify({'notifications': [serialize(r) for r in rows], 'unread': unread}), 200

    @app.route('/api/notifications/<int:nid>/read', methods=['POST'])
    @jwt_required()
    def notifications_read(nid):
        uid = int(get_jwt_identity())
        row = M.AppNotification.query.filter_by(id=nid, user_id=uid).first()
        if not row:
            return jsonify({'error': 'Not found'}), 404
        row.read_at = row.read_at or datetime.utcnow()
        db.session.commit()
        return jsonify(serialize(row)), 200

    @app.route('/api/notifications/read-all', methods=['POST'])
    @jwt_required()
    def notifications_read_all():
        uid = int(get_jwt_identity())
        M.AppNotification.query.filter_by(user_id=uid).filter(M.AppNotification.read_at.is_(None)).update(
            {'read_at': datetime.utcnow()}, synchronize_session=False)
        db.session.commit()
        return jsonify({'success': True}), 200

    return notify
