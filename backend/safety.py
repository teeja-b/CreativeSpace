"""
Messaging safety (block / report), the message-moderation pipeline used by the Socket.IO
send handler, and the administrator Reports Management API with audit logging.

Registered from app.py:  safety = safety.register(app, db, M, models, notify)
"""
import json
import os
import secrets
from datetime import datetime, timedelta

from flask import jsonify, request
from sqlalchemy import and_, case, func, or_
from sqlalchemy.orm import aliased

import moderation
import security
from ext_models import (REPORT_CATEGORIES, REPORT_STATUSES, SEVERITIES, SEVERITY_RANK)

OPEN_STATUSES = ('pending', 'under_review')
CATEGORY_LABELS = {
    'harassment': 'Harassment or bullying', 'abusive_language': 'Abusive or threatening language',
    'sexual_content': 'Sexual harassment or inappropriate content', 'grooming': 'Suspected grooming or exploitation',
    'child_safety': 'Child safety concern', 'spam_scam': 'Spam or scam', 'other': 'Other',
}
# Default severity for user reports (the admin sees AI severity separately in the evidence)
CATEGORY_SEVERITY = {
    'harassment': 'medium', 'abusive_language': 'medium', 'sexual_content': 'high', 'grooming': 'critical',
    'child_safety': 'critical', 'spam_scam': 'low', 'other': 'low',
}
AI_TO_REPORT_CATEGORY = {
    'abuse': 'abusive_language', 'harassment': 'harassment', 'threat': 'abusive_language', 'hate': 'abusive_language',
    'sexual': 'sexual_content', 'child_safety': 'child_safety', 'spam': 'spam_scam', 'none': 'other',
}
ADMIN_ACTIONS = ('warn', 'restrict_messaging', 'suspend_temporary', 'suspend_permanent', 'lift_sanction')
USER_MESSAGES = {
    'blocked': 'You can no longer message this user.',
    'restricted': 'Your messaging is currently restricted while a safety review takes place.',
    'suspended': 'This account is suspended.',
    'held': 'Your message was not delivered because it may break our safety rules. It has been sent for review.',
    'warn': 'Please keep messages respectful. Repeated abusive language may lead to restrictions.',
}


def _ref(prefix='RPT'):
    alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
    return f"{prefix}-{''.join(secrets.choice(alphabet) for _ in range(8))}"


def _iso(dt):
    return dt.isoformat() + 'Z' if dt else None


def _age(dob):
    if not dob:
        return None
    today = datetime.utcnow().date()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


def register(app, db, M, models, notify):
    User, Conversation, Message = models['User'], models['Conversation'], models['Message']

    # ── helpers ──────────────────────────────────────────────────────────────
    def user_brief(u):
        if not u:
            return None
        return {'id': u.id, 'name': u.full_name, 'role': security.role_of(u), 'email': u.email}

    def public_brief(u):
        return {'id': u.id, 'name': u.full_name, 'role': security.role_of(u)} if u else None

    def is_blocked_between(a, b):
        a, b = int(a), int(b)
        return db.session.query(M.UserBlock.id).filter(
            or_(and_(M.UserBlock.blocker_id == a, M.UserBlock.blocked_id == b),
                and_(M.UserBlock.blocker_id == b, M.UserBlock.blocked_id == a))).first() is not None

    def likely_minor(u):
        if not u:
            return False
        age = _age(u.date_of_birth)
        if age is not None:
            return age < 18
        return u.user_type == 'student' and os.getenv('MODERATION_ASSUME_STUDENTS_MINOR', 'true').lower() == 'true'

    def messaging_check(sender_id, receiver_id):
        """(ok, code). Enforced on every send and on conversation creation."""
        if sender_id is None or receiver_id is None or int(sender_id) == int(receiver_id):
            return False, 'invalid_recipient'
        if security.is_suspended(sender_id):
            return False, 'suspended'
        if security.messaging_restricted(sender_id):
            return False, 'restricted'
        if not User.query.get(int(receiver_id)):
            return False, 'invalid_recipient'
        if is_blocked_between(sender_id, receiver_id):
            return False, 'blocked'
        return True, None

    def conversation_between(a, b):
        return Conversation.query.filter(
            or_(and_(Conversation.participant1_id == a, Conversation.participant2_id == b),
                and_(Conversation.participant1_id == b, Conversation.participant2_id == a))).first()

    def is_participant(conv, uid):
        return conv and int(uid) in (conv.participant1_id, conv.participant2_id)

    def recent_context(conversation_id, sender_id, limit=5):
        if not conversation_id:
            return []
        rows = (Message.query.filter(Message.conversation_id == conversation_id,
                                     or_(Message.moderation_status.is_(None), Message.moderation_status == 'delivered'))
                .order_by(Message.id.desc()).limit(limit).all())
        out = []
        for m in reversed(rows):
            role = 'sender' if m.sender_id == int(sender_id) else 'recipient'
            out.append({'role': role, 'text': m.text or ''})
        return out

    def history_flags(conversation_id, sender_id):
        if not conversation_id:
            return 0
        since = datetime.utcnow() - timedelta(days=7)
        return M.ModerationResult.query.filter(
            M.ModerationResult.conversation_id == conversation_id, M.ModerationResult.sender_id == int(sender_id),
            M.ModerationResult.category.in_(('abuse', 'harassment', 'threat')),
            M.ModerationResult.severity.in_(('medium', 'high', 'critical')),   # warnings and worse
            M.ModerationResult.created_at >= since).count()

    # ── moderation pipeline (called by the socket send handler) ─────────────
    def moderate_outgoing(sender, receiver, text, conversation_id=None):
        if not (text or '').strip():
            return moderation.Verdict(explanation='attachment only, no text to analyse')
        sender_role = security.role_of(sender)
        return moderation.moderate(
            text, context=recent_context(conversation_id, sender.id), sender_role=sender_role,
            recipient_is_minor=likely_minor(receiver) and sender_role == 'tutor',
            history_flags=history_flags(conversation_id, sender.id))

    def record_moderation(message, conversation, sender, receiver, verdict):
        """Persist the verdict; create an AI incident report for high/critical or review cases;
        apply an automatic *temporary* messaging restriction for critical child-safety cases."""
        result = M.ModerationResult(
            message_id=message.id if message else None, conversation_id=conversation.id if conversation else None,
            sender_id=sender.id, detected_language=verdict.language,
            language_segments=json.dumps(verdict.language_segments), category=verdict.category,
            severity=verdict.severity, confidence=verdict.confidence, decision=verdict.decision,
            explanation=(verdict.explanation or '')[:1000], engine=verdict.engine,
            needs_human_review=bool(verdict.needs_human_review))
        db.session.add(result)
        db.session.flush()
        report = None
        if verdict.decision in ('block', 'escalate', 'flag'):
            sev = verdict.severity if verdict.decision != 'flag' else max(verdict.severity, 'medium', key=SEVERITY_RANK.get)
            report = M.UserReport(
                reference=_ref('INC'), source='ai', reporter_id=None, reported_user_id=sender.id,
                conversation_id=conversation.id if conversation else None, message_id=message.id if message else None,
                category=AI_TO_REPORT_CATEGORY.get(verdict.category, 'other'),
                description=f'Automatic moderation: {verdict.explanation}'[:2000], severity=sev,
                severity_rank=SEVERITY_RANK[sev], is_child_safety=bool(verdict.child_safety),
                moderation_result_id=result.id)
            db.session.add(report)
            db.session.flush()
            db.session.add(M.ReportStatusHistory(report_id=report.id, new_status='pending', reason='created by AI moderation'))
        restricted = False
        if (verdict.decision == 'escalate' and verdict.child_safety
                and os.getenv('MODERATION_CRITICAL_AUTO_RESTRICT', 'true').lower() == 'true'):
            hours = int(os.getenv('MODERATION_CRITICAL_RESTRICT_HOURS', '72'))
            db.session.add(M.AccountSanction(
                user_id=sender.id, sanction_type='messaging_restriction', created_by=None,
                reason='Automatic temporary restriction pending administrator review of a critical child-safety incident',
                report_id=report.id if report else None, ends_at=datetime.utcnow() + timedelta(hours=hours)))
            restricted = True
        db.session.commit()
        if report is not None and verdict.decision in ('block', 'escalate'):
            _alert_admin(report)
        return result, report, restricted

    def _alert_admin(report):
        emails = security.admin_emails()
        if not emails:
            return
        admin = User.query.filter(func.lower(User.email).in_(emails)).first()
        if admin:
            urgent = report.severity == 'critical'
            notify(admin.id, 'moderation_incident',
                   ('URGENT: critical child-safety incident' if report.is_child_safety and urgent
                    else f'New {report.severity} moderation incident'),
                   f'{report.reference} needs review.', {'reportId': report.id},
                   dedupe_key=f'incident:{report.id}')

    # ── user endpoints: blocking ────────────────────────────────────────────
    @app.route('/api/safety/blocks', methods=['GET'])
    @security.auth_required
    def safety_list_blocks():
        me = security.current_user()
        rows = (db.session.query(M.UserBlock, User).join(User, User.id == M.UserBlock.blocked_id)
                .filter(M.UserBlock.blocker_id == me.id).order_by(M.UserBlock.created_at.desc()).all())
        return jsonify({'blocked': [{'user': public_brief(u), 'blocked_at': _iso(b.created_at)} for b, u in rows]}), 200

    @app.route('/api/safety/blocks', methods=['POST'])
    @security.auth_required
    def safety_block_user():
        me = security.current_user()
        data = request.get_json(silent=True) or {}
        try:
            target_id = int(data.get('user_id'))
        except (TypeError, ValueError):
            return jsonify({'error': 'user_id is required'}), 400
        target = User.query.get(target_id)
        if not target or target.id == me.id:
            return jsonify({'error': 'Invalid user'}), 400
        if security.is_admin_user(target):
            return jsonify({'error': 'This account cannot be blocked'}), 400
        existing = M.UserBlock.query.filter_by(blocker_id=me.id, blocked_id=target.id).first()
        if not existing:
            db.session.add(M.UserBlock(blocker_id=me.id, blocked_id=target.id))
            db.session.commit()
        conv = conversation_between(me.id, target.id)
        # tell both open chat screens to lock the composer (no reason is disclosed to the other side)
        handle = app.extensions.get('ec_call_system')
        if handle:
            for uid in (me.id, target.id):
                handle.emit_to_user(uid, 'conversation_blocked', {'conversationId': conv.id if conv else None,
                                                                  'partnerId': target.id if uid == me.id else me.id})
        return jsonify({'success': True, 'blocked_user': public_brief(target), 'already_blocked': bool(existing)}), 201 if not existing else 200

    @app.route('/api/safety/blocks/<int:target_id>', methods=['DELETE'])
    @security.auth_required
    def safety_unblock_user(target_id):
        me = security.current_user()
        row = M.UserBlock.query.filter_by(blocker_id=me.id, blocked_id=target_id).first()
        if not row:
            return jsonify({'error': 'Not blocked'}), 404
        db.session.delete(row)
        db.session.commit()
        handle = app.extensions.get('ec_call_system')
        if handle and not is_blocked_between(me.id, target_id):
            conv = conversation_between(me.id, target_id)
            for uid in (me.id, target_id):
                handle.emit_to_user(uid, 'conversation_unblocked', {'conversationId': conv.id if conv else None,
                                                                    'partnerId': target_id if uid == me.id else me.id})
        return jsonify({'success': True}), 200

    @app.route('/api/safety/messaging-status/<int:partner_id>', methods=['GET'])
    @security.auth_required
    def safety_messaging_status(partner_id):
        me = security.current_user()
        ok, code = messaging_check(me.id, partner_id)
        blocked_by_me = M.UserBlock.query.filter_by(blocker_id=me.id, blocked_id=partner_id).first() is not None
        return jsonify({'can_message': ok, 'reason': code, 'blocked_by_me': blocked_by_me,
                        'message': USER_MESSAGES.get(code) if code else None}), 200

    # ── user endpoints: reporting ────────────────────────────────────────────
    @app.route('/api/safety/report-categories', methods=['GET'])
    def safety_report_categories():
        return jsonify({'categories': [{'id': c, 'label': CATEGORY_LABELS[c]} for c in REPORT_CATEGORIES]}), 200

    @app.route('/api/safety/reports', methods=['POST'], endpoint='safety_report_user')
    @security.auth_required
    def safety_report_user():
        me = security.current_user()
        data = request.get_json(silent=True) or {}
        category = data.get('category')
        if category not in REPORT_CATEGORIES:
            return jsonify({'error': 'Invalid category', 'allowed': list(REPORT_CATEGORIES)}), 400
        description = (data.get('description') or '').strip()
        if len(description) > 2000:
            return jsonify({'error': 'Description must be 2000 characters or fewer'}), 400
        try:
            reported_id = int(data.get('reported_user_id'))
        except (TypeError, ValueError):
            return jsonify({'error': 'reported_user_id is required'}), 400
        if reported_id == me.id or not User.query.get(reported_id):
            return jsonify({'error': 'Invalid user'}), 400

        conv = None
        if data.get('conversation_id') not in (None, ''):
            conv = Conversation.query.get(int(data['conversation_id']))
        if conv is None:
            conv = conversation_between(me.id, reported_id)
        if conv is not None and not (is_participant(conv, me.id) and is_participant(conv, reported_id)):
            return jsonify({'error': 'You can only report users from your own conversations'}), 403
        message_id = data.get('message_id')
        if message_id not in (None, ''):
            msg = Message.query.get(int(message_id))
            if not msg or not conv or msg.conversation_id != conv.id or msg.sender_id != reported_id:
                return jsonify({'error': 'The selected message is not from this user in this conversation'}), 400
            message_id = msg.id
        else:
            message_id = None

        # duplicates: same reporter + user + message (or same category with no message) still open
        dup_q = M.UserReport.query.filter(M.UserReport.reporter_id == me.id, M.UserReport.reported_user_id == reported_id,
                                          M.UserReport.status.in_(OPEN_STATUSES))
        dup_q = dup_q.filter(M.UserReport.message_id == message_id) if message_id else \
            dup_q.filter(M.UserReport.message_id.is_(None), M.UserReport.category == category)
        dup = dup_q.first()
        if dup:
            return jsonify({'error': 'duplicate_report', 'message': 'You have already reported this. It is being reviewed.',
                            'report': {'reference': dup.reference, 'status': dup.status}}), 409

        severity = CATEGORY_SEVERITY[category]
        report = M.UserReport(reference=_ref(), source='user', reporter_id=me.id, reported_user_id=reported_id,
                              conversation_id=conv.id if conv else None, message_id=message_id, category=category,
                              description=description or None, severity=severity, severity_rank=SEVERITY_RANK[severity],
                              is_child_safety=category in ('grooming', 'child_safety'))
        if message_id:
            mr = M.ModerationResult.query.filter_by(message_id=message_id).order_by(M.ModerationResult.id.desc()).first()
            if mr:
                report.moderation_result_id = mr.id
                if SEVERITY_RANK.get(mr.severity, 0) > report.severity_rank:
                    report.severity, report.severity_rank = mr.severity, SEVERITY_RANK[mr.severity]
        db.session.add(report)
        db.session.flush()
        db.session.add(M.ReportStatusHistory(report_id=report.id, new_status='pending', changed_by=me.id,
                                             reason='submitted by user'))
        db.session.commit()
        if report.severity in ('high', 'critical'):
            _alert_admin(report)
        return jsonify({'success': True, 'report': {'id': report.id, 'reference': report.reference, 'status': report.status,
                                                     'category': report.category, 'created_at': _iso(report.created_at)},
                        'message': f'Thank you. Your report {report.reference} has been submitted for review.'}), 201

    @app.route('/api/safety/reports/mine', methods=['GET'])
    @security.auth_required
    def safety_my_reports():
        me = security.current_user()
        rows = M.UserReport.query.filter_by(reporter_id=me.id).order_by(M.UserReport.created_at.desc()).limit(100).all()
        return jsonify({'reports': [{'reference': r.reference, 'category': r.category, 'status': r.status,
                                     'created_at': _iso(r.created_at)} for r in rows]}), 200

    # ── admin: reports management ────────────────────────────────────────────
    def report_row(r, reporter, reported):
        return {'id': r.id, 'reference': r.reference, 'source': r.source,
                'reporter': user_brief(reporter) if reporter else {'name': 'AI moderation', 'role': 'system'},
                'reported_user': user_brief(reported), 'category': r.category,
                'category_label': CATEGORY_LABELS.get(r.category, r.category), 'severity': r.severity,
                'is_child_safety': r.is_child_safety, 'status': r.status, 'created_at': _iso(r.created_at),
                'updated_at': _iso(r.updated_at)}

    @app.route('/api/admin/reports/statistics', methods=['GET'])
    @security.admin_required
    def admin_report_statistics():
        R = M.UserReport
        by_status = dict(db.session.query(R.status, func.count(R.id)).group_by(R.status).all())
        return jsonify({
            'total': sum(by_status.values()),
            'pending': by_status.get('pending', 0), 'under_review': by_status.get('under_review', 0),
            'resolved': by_status.get('resolved', 0), 'dismissed': by_status.get('dismissed', 0),
            'high_severity': R.query.filter(R.severity == 'high').count(),
            'critical': R.query.filter(R.severity == 'critical').count(),
            'critical_child_safety': R.query.filter(R.is_child_safety.is_(True), R.severity == 'critical').count(),
            'open_critical': R.query.filter(R.severity == 'critical', R.status.in_(OPEN_STATUSES)).count(),
            'ai_incidents': R.query.filter(R.source == 'ai').count(),
            'user_reports': R.query.filter(R.source == 'user').count(),
            'generated_at': _iso(datetime.utcnow()),
        }), 200

    @app.route('/api/admin/reports', methods=['GET'])
    @security.admin_required
    def admin_list_reports():
        R = M.UserReport
        Reporter, Reported = aliased(User), aliased(User)
        q = (db.session.query(R, Reporter, Reported)
             .outerjoin(Reporter, Reporter.id == R.reporter_id).outerjoin(Reported, Reported.id == R.reported_user_id))
        a = request.args
        if a.get('category') in REPORT_CATEGORIES:
            q = q.filter(R.category == a['category'])
        if a.get('severity') in SEVERITIES:
            q = q.filter(R.severity == a['severity'])
        if a.get('status') in REPORT_STATUSES:
            q = q.filter(R.status == a['status'])
        if a.get('source') in ('user', 'ai'):
            q = q.filter(R.source == a['source'])
        if a.get('child_safety') == 'true':
            q = q.filter(R.is_child_safety.is_(True))
        search = (a.get('search') or '').strip()[:100]
        if search:
            like = f'%{search.lower()}%'
            q = q.filter(or_(func.lower(R.reference).like(like), func.lower(Reporter.full_name).like(like),
                             func.lower(Reported.full_name).like(like), func.lower(Reporter.email).like(like),
                             func.lower(Reported.email).like(like)))
        sort = a.get('sort', 'priority')
        if sort == 'newest':
            q = q.order_by(R.created_at.desc(), R.id.desc())
        elif sort == 'oldest':
            q = q.order_by(R.created_at.asc(), R.id.asc())
        else:  # open + most severe first, then newest
            q = q.order_by(case((R.status.in_(OPEN_STATUSES), 0), else_=1), R.severity_rank.desc(),
                           R.created_at.desc(), R.id.desc())
        try:
            page = max(1, int(a.get('page', 1)))
            per_page = max(1, min(100, int(a.get('per_page', 20))))
        except ValueError:
            return jsonify({'error': 'page and per_page must be integers'}), 400
        total = q.count()
        rows = q.offset((page - 1) * per_page).limit(per_page).all()
        return jsonify({'reports': [report_row(r, rep, red) for r, rep, red in rows], 'page': page,
                        'per_page': per_page, 'total': total, 'pages': (total + per_page - 1) // per_page}), 200

    def moderation_dict(mr):
        if not mr:
            return None
        try:
            segs = json.loads(mr.language_segments or '[]')
        except ValueError:
            segs = []
        return {'id': mr.id, 'message_id': mr.message_id, 'detected_language': mr.detected_language,
                'language_segments': segs, 'category': mr.category, 'severity': mr.severity,
                'confidence': mr.confidence, 'decision': mr.decision, 'explanation': mr.explanation,
                'engine': mr.engine, 'needs_human_review': mr.needs_human_review, 'created_at': _iso(mr.created_at)}

    def sanction_dict(s):
        return {'id': s.id, 'type': s.sanction_type, 'reason': s.reason, 'report_id': s.report_id,
                'automatic': s.created_by is None, 'starts_at': _iso(s.starts_at), 'ends_at': _iso(s.ends_at),
                'revoked_at': _iso(s.revoked_at),
                'active': s.revoked_at is None and (s.ends_at is None or s.ends_at > datetime.utcnow())}

    @app.route('/api/admin/reports/<int:report_id>', methods=['GET'])
    @security.admin_required
    def admin_report_detail(report_id):
        r = M.UserReport.query.get(report_id)
        if not r:
            return jsonify({'error': 'Report not found'}), 404
        reporter = User.query.get(r.reporter_id) if r.reporter_id else None
        reported = User.query.get(r.reported_user_id) if r.reported_user_id else None
        evidence = {'reported_message': None, 'context': [], 'moderation': None}
        window = int(os.getenv('REPORT_CONTEXT_MESSAGES', '10'))
        if r.conversation_id:
            base = Message.query.filter(Message.conversation_id == r.conversation_id)
            if r.message_id:
                before = base.filter(Message.id <= r.message_id).order_by(Message.id.desc()).limit(window + 1).all()
                after = base.filter(Message.id > r.message_id).order_by(Message.id.asc()).limit(window).all()
                msgs = list(reversed(before)) + after
            else:
                msgs = list(reversed(base.order_by(Message.id.desc()).limit(2 * window).all()))
            ids = [m.id for m in msgs]
            mods = {}
            if ids:
                for mr in M.ModerationResult.query.filter(M.ModerationResult.message_id.in_(ids)).all():
                    mods[mr.message_id] = mr
            names = {u.id: u.full_name for u in User.query.filter(User.id.in_({m.sender_id for m in msgs} or {0})).all()}
            for m in msgs:
                item = {'id': m.id, 'sender_id': m.sender_id, 'sender_name': names.get(m.sender_id),
                        'text': m.text, 'timestamp': _iso(m.timestamp), 'file_type': m.file_type,
                        'file_name': m.file_name, 'file_url': m.file_url,
                        'moderation_status': m.moderation_status or 'delivered',
                        'is_reported': m.id == r.message_id, 'moderation': moderation_dict(mods.get(m.id))}
                evidence['context'].append(item)
                if m.id == r.message_id:
                    evidence['reported_message'] = item
        if r.moderation_result_id:
            evidence['moderation'] = moderation_dict(M.ModerationResult.query.get(r.moderation_result_id))
        elif evidence['reported_message']:
            evidence['moderation'] = evidence['reported_message']['moderation']
        related = []
        if r.reported_user_id:
            for o in (M.UserReport.query.filter(M.UserReport.reported_user_id == r.reported_user_id, M.UserReport.id != r.id)
                      .order_by(M.UserReport.created_at.desc()).limit(20).all()):
                related.append({'id': o.id, 'reference': o.reference, 'category': o.category, 'severity': o.severity,
                                'status': o.status, 'source': o.source, 'created_at': _iso(o.created_at)})
        history = [{'old_status': h.old_status, 'new_status': h.new_status, 'changed_by': h.changed_by,
                    'reason': h.reason, 'at': _iso(h.created_at)}
                   for h in M.ReportStatusHistory.query.filter_by(report_id=r.id).order_by(M.ReportStatusHistory.id).all()]
        audit = [{'action': a.action, 'target_user_id': a.target_user_id, 'reason': a.reason, 'at': _iso(a.created_at)}
                 for a in M.AdminAuditLog.query.filter_by(report_id=r.id).order_by(M.AdminAuditLog.id).all()]
        sanctions = [sanction_dict(s) for s in M.AccountSanction.query.filter_by(user_id=r.reported_user_id)
                     .order_by(M.AccountSanction.created_at.desc()).all()] if r.reported_user_id else []
        db.session.add(M.AdminAuditLog(admin_id=security.current_user().id, action='view_report', report_id=r.id,
                                       target_user_id=r.reported_user_id))
        db.session.commit()
        return jsonify({'report': {**report_row(r, reporter, reported), 'description': r.description,
                                   'status_reason': r.status_reason, 'conversation_id': r.conversation_id,
                                   'message_id': r.message_id},
                        'evidence': evidence, 'related_reports': related, 'status_history': history,
                        'audit_log': audit, 'reported_user_sanctions': sanctions}), 200

    def audit(action, report=None, target_user_id=None, reason=None, details=None):
        db.session.add(M.AdminAuditLog(admin_id=security.current_user().id, action=action,
                                       report_id=report.id if report else None, target_user_id=target_user_id,
                                       reason=reason, details=json.dumps(details) if details else None))

    @app.route('/api/admin/reports/<int:report_id>/status', methods=['PATCH'])
    @security.admin_required
    def admin_update_report_status(report_id):
        r = M.UserReport.query.get(report_id)
        if not r:
            return jsonify({'error': 'Report not found'}), 404
        data = request.get_json(silent=True) or {}
        new, reason = data.get('status'), (data.get('reason') or '').strip()[:2000]
        if new not in REPORT_STATUSES:
            return jsonify({'error': 'Invalid status', 'allowed': list(REPORT_STATUSES)}), 400
        if new == 'dismissed' and not reason:
            return jsonify({'error': 'A reason is required to dismiss a report'}), 400
        old = r.status
        if old != new:
            r.status, r.status_reason = new, reason or r.status_reason
            r.updated_at = datetime.utcnow()
            db.session.add(M.ReportStatusHistory(report_id=r.id, old_status=old, new_status=new,
                                                 changed_by=security.current_user().id, reason=reason or None))
            audit('update_status', r, r.reported_user_id, reason, {'from': old, 'to': new})
            db.session.commit()
            if r.reporter_id and new in ('resolved', 'dismissed'):
                notify(r.reporter_id, 'report_update', 'Your report has been reviewed',
                       f'Report {r.reference} is now {new.replace("_", " ")}.', {'reference': r.reference},
                       dedupe_key=f'report:{r.id}:{new}')
        return jsonify({'success': True, 'report': report_row(r, User.query.get(r.reporter_id) if r.reporter_id else None,
                                                               User.query.get(r.reported_user_id) if r.reported_user_id else None)}), 200

    @app.route('/api/admin/reports/<int:report_id>/actions', methods=['POST'])
    @security.admin_required
    def admin_report_action(report_id):
        r = M.UserReport.query.get(report_id)
        if not r:
            return jsonify({'error': 'Report not found'}), 404
        data = request.get_json(silent=True) or {}
        action, reason = data.get('action'), (data.get('reason') or '').strip()[:2000]
        if action not in ADMIN_ACTIONS:
            return jsonify({'error': 'Invalid action', 'allowed': list(ADMIN_ACTIONS)}), 400
        if not reason:
            return jsonify({'error': 'A reason is required'}), 400
        target_id = int(data.get('target_user_id') or r.reported_user_id or 0)
        if target_id not in {r.reported_user_id, r.reporter_id}:
            return jsonify({'error': 'Actions can only target a user involved in this report'}), 400
        target = User.query.get(target_id)
        if not target:
            return jsonify({'error': 'User not found'}), 404
        if security.is_admin_user(target):
            return jsonify({'error': 'The administrator account cannot be sanctioned'}), 400
        now = datetime.utcnow()
        sanction = None
        if action == 'lift_sanction':
            s = M.AccountSanction.query.filter_by(id=data.get('sanction_id'), user_id=target.id).first()
            if not s or s.revoked_at is not None:
                return jsonify({'error': 'Active sanction not found'}), 404
            s.revoked_at, s.revoked_by = now, security.current_user().id
            audit('lift_sanction', r, target.id, reason, {'sanction_id': s.id, 'type': s.sanction_type})
            db.session.commit()
            notify(target.id, 'account_update', 'Restriction lifted', 'A restriction on your account has been lifted.',
                   dedupe_key=f'sanction-lift:{s.id}')
            return jsonify({'success': True, 'sanction': sanction_dict(s)}), 200
        if action in ('restrict_messaging', 'suspend_temporary'):
            try:
                hours = int(data.get('duration_hours') or (168 if action == 'restrict_messaging' else 0))
            except (TypeError, ValueError):
                hours = 0
            if not 1 <= hours <= 24 * 365:
                return jsonify({'error': 'duration_hours must be between 1 and 8760'}), 400
            stype = 'messaging_restriction' if action == 'restrict_messaging' else 'temporary_suspension'
            sanction = M.AccountSanction(user_id=target.id, sanction_type=stype, reason=reason, report_id=r.id,
                                         created_by=security.current_user().id, ends_at=now + timedelta(hours=hours))
        elif action == 'suspend_permanent':
            if data.get('confirm') is not True:
                return jsonify({'error': 'Permanent suspension requires "confirm": true'}), 400
            sanction = M.AccountSanction(user_id=target.id, sanction_type='permanent_suspension', reason=reason,
                                         report_id=r.id, created_by=security.current_user().id, ends_at=None)
        elif action == 'warn':
            sanction = M.AccountSanction(user_id=target.id, sanction_type='warning', reason=reason, report_id=r.id,
                                         created_by=security.current_user().id, ends_at=now)
        db.session.add(sanction)
        db.session.flush()
        audit(action, r, target.id, reason, {'sanction_id': sanction.id, 'ends_at': _iso(sanction.ends_at)})
        if r.status == 'pending':
            db.session.add(M.ReportStatusHistory(report_id=r.id, old_status='pending', new_status='under_review',
                                                 changed_by=security.current_user().id, reason=f'action: {action}'))
            r.status, r.updated_at = 'under_review', now
        db.session.commit()
        if action in ('suspend_temporary', 'suspend_permanent'):
            security.revoke_all_for_user(target.id)
            handle = app.extensions.get('ec_call_system')
            if handle:
                handle.emit_to_user(target.id, 'account_suspended', {'until': _iso(sanction.ends_at)})
        titles = {'warn': ('Account warning', 'You have received a warning from EduConnect safety: ' + reason[:200]),
                  'restrict_messaging': ('Messaging restricted', 'Your ability to send messages has been restricted.'),
                  'suspend_temporary': ('Account suspended', 'Your account has been temporarily suspended.'),
                  'suspend_permanent': ('Account suspended', 'Your account has been suspended.')}
        notify(target.id, 'account_update', *titles[action], {'action': action}, dedupe_key=f'sanction:{sanction.id}')
        return jsonify({'success': True, 'sanction': sanction_dict(sanction)}), 201

    @app.route('/api/admin/audit-log', methods=['GET'])
    @security.admin_required
    def admin_audit_log():
        A = M.AdminAuditLog
        q = A.query
        if request.args.get('report_id'):
            q = q.filter(A.report_id == int(request.args['report_id']))
        if request.args.get('user_id'):
            q = q.filter(A.target_user_id == int(request.args['user_id']))
        rows = q.order_by(A.created_at.desc()).limit(min(int(request.args.get('limit', 100)), 500)).all()
        return jsonify({'entries': [{'id': a.id, 'admin_id': a.admin_id, 'action': a.action,
                                     'target_user_id': a.target_user_id, 'report_id': a.report_id, 'reason': a.reason,
                                     'details': json.loads(a.details) if a.details else None,
                                     'created_at': _iso(a.created_at)} for a in rows]}), 200

    @app.route('/api/admin/moderation/results', methods=['GET'])
    @security.admin_required
    def admin_moderation_results():
        R = M.ModerationResult
        q = R.query
        if request.args.get('decision'):
            q = q.filter(R.decision == request.args['decision'])
        if request.args.get('severity') in SEVERITIES:
            q = q.filter(R.severity == request.args['severity'])
        if request.args.get('needs_review') == 'true':
            q = q.filter(R.needs_human_review.is_(True))
        if request.args.get('language'):
            q = q.filter(R.detected_language == request.args['language'])
        rows = q.order_by(R.created_at.desc()).limit(min(int(request.args.get('limit', 50)), 200)).all()
        return jsonify({'results': [moderation_dict(x) for x in rows]}), 200

    @app.route('/api/admin/moderation/analyze', methods=['POST'])
    @security.admin_required
    def admin_moderation_analyze():
        """Try the classifier on a sample text (nothing is stored). Useful for checking Kreol coverage."""
        data = request.get_json(silent=True) or {}
        text = (data.get('text') or '')[:1000]
        if not text.strip():
            return jsonify({'error': 'text is required'}), 400
        v = moderation.moderate(text, sender_role=data.get('sender_role'),
                                recipient_is_minor=bool(data.get('recipient_is_minor')),
                                use_ai=None if data.get('use_ai', True) else False)
        return jsonify({'verdict': v.to_dict()}), 200

    @app.route('/api/admin/moderation/purge', methods=['POST'])
    @security.admin_required
    def admin_moderation_purge():
        """Retention: delete 'allow' results with no report attached older than MODERATION_RETENTION_DAYS."""
        days = int(os.getenv('MODERATION_RETENTION_DAYS', '90'))
        cutoff = datetime.utcnow() - timedelta(days=days)
        linked = db.session.query(M.UserReport.moderation_result_id).filter(M.UserReport.moderation_result_id.isnot(None))
        n = M.ModerationResult.query.filter(M.ModerationResult.decision == 'allow', M.ModerationResult.created_at < cutoff,
                                            ~M.ModerationResult.id.in_(linked)).delete(synchronize_session=False)
        audit('purge_moderation_results', None, None, f'retention {days} days', {'deleted': n})
        db.session.commit()
        return jsonify({'deleted': n, 'retention_days': days}), 200

    class Safety:
        pass
    s = Safety()
    s.messaging_check, s.is_blocked_between = messaging_check, is_blocked_between
    s.moderate_outgoing, s.record_moderation = moderate_outgoing, record_moderation
    s.conversation_between, s.is_participant, s.user_messages = conversation_between, is_participant, USER_MESSAGES
    return s
