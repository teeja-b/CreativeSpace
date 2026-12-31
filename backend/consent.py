"""Privacy notice, 18+ declaration and consent records.

    GET  /api/legal/privacy-notice   the current notice (public, shown before sign-up)
    GET  /api/consent/me             what the signed-in user has agreed to, and whether the
                                     notice has changed since (needs_update)
    POST /api/consent/me             {"privacy_notice_version": "<version>", "age_confirmed": true}
                                     records agreement to the current notice (e.g. after an update)

Registration (app.register_with_verification) calls ``registration_problem()`` before creating
the account and ``record_agreement()`` after, in the same transaction.

Every agreement is a new ConsentRecord row (never updated), so EduConnect can show which version
a user agreed to and when (DPA 2017 s.24). Changing the notice: edit NOTICE below and raise
PRIVACY_NOTICE_VERSION; signed-in users are then asked to agree again.

The notice text is a working draft for an adults-only pilot. Contact details come from the
environment (PRIVACY_CONTACT_EMAIL, DATA_PROTECTION_OFFICER) so they can be set without a code
change. Have it reviewed before launch, and keep it in step with what the code actually does.
"""
import os
from datetime import datetime

from flask import jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

PRIVACY_NOTICE_VERSION = os.getenv('PRIVACY_NOTICE_VERSION', '2027-01-01')
MIN_AGE = 18
CONSENT_TYPES = ('privacy_notice', 'age_18_plus')


def _contact():
    return os.getenv('PRIVACY_CONTACT_EMAIL') or '[privacy contact email to be set]'


def _dpo():
    return os.getenv('DATA_PROTECTION_OFFICER') or '[Data Protection Officer name to be set]'


def notice():
    """The notice as titled sections, so the app can show it without hard-coding the text."""
    contact, dpo = _contact(), _dpo()
    sections = [
        ('Who we are',
         'EduConnect is a tutor-matching platform operated from Mauritius. EduConnect decides how and why '
         'your personal data is used, so it is the "controller" under the Data Protection Act 2017. '
         f'Data Protection Officer: {dpo}. Contact: {contact}.'),
        ('Who can use EduConnect',
         f'EduConnect is currently only for people aged {MIN_AGE} or over. Do not create an account if you '
         f'are under {MIN_AGE}.'),
        ('What we collect',
         'Account details: your name, email address, password (stored only in scrambled, hashed form) and '
         'whether you are a student or a tutor. Profile details you choose to add, such as subjects, level, '
         'learning preferences, languages, budget and availability; tutors also add qualifications, '
         'experience and rates. Bookings and lesson history. Messages and files you exchange with tutors or '
         'students. What you type into the AI assistant. Ratings and feedback you give. A device token so we '
         'can send you notifications. Records of reports and moderation decisions.'),
        ('Please do not share',
         'Do not enter health or medical details, financial account details, or identity numbers in your '
         'profile, the AI assistant or messages. We do not need them.'),
        ('Why we use it',
         'To create and run your account (needed to provide the service). To recommend tutors and run '
         'bookings and messaging (needed to provide the service). To keep users safe by checking messages '
         'for abuse and handling reports (our legitimate interest in a safe platform). To improve matching '
         'from your feedback only if you tick the box that allows it (your consent). We do not sell your '
         'data and we do not use it for advertising.'),
        ('How AI is used',
         'Tutor recommendations are suggestions: you choose the tutor and make the booking. When you use the '
         'AI assistant, the text of your request is sent to an AI provider to understand it and to explain '
         'recommendations; email addresses and phone numbers are removed first. Messages are checked by '
         'automatic rules, and some by the AI provider, for abusive or unsafe content. A message may be held '
         'or a warning shown. After repeated flagged messages in a conversation, further messages may be '
         'blocked automatically and a report is sent to our administrator, who reviews it. You can ask for '
         'any moderation decision to be reviewed by a person. AI output can be wrong, and a recommendation '
         'is not an assessment of a tutor\'s quality.'),
        ('Who receives your data',
         'Service providers that run EduConnect for us, under contract: hosting and database (Render, '
         'Supabase), AI processing (Groq), file storage (Cloudinary), notifications (Google Firebase) and '
         'voice calls (Agora). Some of them store or process data outside Mauritius, including in the '
         'United States. The tutors or students you book with or message see your name and what you send '
         'them. Our administrator sees reports and the messages they concern.'),
        ('How long we keep it',
         'We keep your account data while your account is open. When you delete your account in the app, '
         'your account, profile, bookings, messages and conversations are deleted, except where a safety '
         'report about the account is still being reviewed. Text kept to improve matching without your '
         'consent is deleted after 30 days.'),
        ('Your rights',
         'You can ask for a copy of your data, ask us to correct or delete it, object to how we use it, and '
         'withdraw any consent at any time (this does not affect what we did before). You can delete your '
         f'account in the app. To use these rights, write to {contact}. We reply within one month. You can '
         'also complain to the Data Protection Office of Mauritius.'),
        ('Security',
         'We use encrypted connections, hashed passwords and access controls, and limit who can see your '
         'data. No system is completely secure; if a breach puts you at high risk, we will tell you.'),
        ('Changes to this notice',
         'If we change this notice, the version date changes and we ask you to read and accept it again '
         'in the app.'),
    ]
    return {'version': PRIVACY_NOTICE_VERSION, 'title': 'EduConnect Privacy Notice',
            'min_age': MIN_AGE, 'sections': [{'title': t, 'body': b} for t, b in sections]}


def registration_problem(data):
    """None when sign-up carries a valid 18+ declaration and agreement to the current notice,
    else (status, body) to return. Turn off only for tests of old clients: REQUIRE_REGISTRATION_CONSENT=false."""
    if os.getenv('REQUIRE_REGISTRATION_CONSENT', 'true').lower() != 'true':
        return None
    if data.get('age_confirmed') is not True:
        return 400, {'error': 'age_confirmation_required',
                     'message': f'You must confirm that you are {MIN_AGE} or over to create an account.'}
    version = data.get('privacy_notice_version')
    if not version:
        return 400, {'error': 'privacy_notice_required',
                     'message': 'Please read and accept the Privacy Notice to create an account.'}
    if version != PRIVACY_NOTICE_VERSION:
        return 409, {'error': 'privacy_notice_outdated', 'version': PRIVACY_NOTICE_VERSION,
                     'message': 'The Privacy Notice has been updated. Please read the new version.'}
    return None


def record_agreement(db, M, user_id, source):
    """Add one row per consent type for the current version. The caller commits."""
    now = datetime.utcnow()
    for kind in CONSENT_TYPES:
        db.session.add(M.ConsentRecord(user_id=user_id, consent_type=kind, version=PRIVACY_NOTICE_VERSION,
                                       granted=True, source=source, created_at=now))


def latest(M, user_id):
    out = {}
    rows = (M.ConsentRecord.query.filter_by(user_id=user_id)
            .order_by(M.ConsentRecord.created_at.desc(), M.ConsentRecord.id.desc()).all())
    for r in rows:
        if r.consent_type not in out:
            out[r.consent_type] = {'version': r.version, 'granted': r.granted,
                                   'at': r.created_at.isoformat() + 'Z', 'source': r.source}
    return out


def register(app, db, M):
    @app.route('/api/legal/privacy-notice', methods=['GET'])
    def privacy_notice():
        return jsonify(notice()), 200

    @app.route('/api/consent/me', methods=['GET'])
    @jwt_required()
    def consent_status():
        uid = int(get_jwt_identity())
        current = latest(M, uid)
        pn = current.get('privacy_notice') or {}
        age = current.get('age_18_plus') or {}
        needs_update = not (pn.get('granted') and pn.get('version') == PRIVACY_NOTICE_VERSION
                            and age.get('granted'))
        return jsonify({'required_version': PRIVACY_NOTICE_VERSION, 'consents': current,
                        'needs_update': needs_update}), 200

    @app.route('/api/consent/me', methods=['POST'])
    @jwt_required()
    def consent_accept():
        uid = int(get_jwt_identity())
        data = request.get_json(silent=True) or {}
        if data.get('age_confirmed') is not True:
            return jsonify({'error': 'age_confirmation_required',
                            'message': f'Please confirm that you are {MIN_AGE} or over.'}), 400
        if data.get('privacy_notice_version') != PRIVACY_NOTICE_VERSION:
            return jsonify({'error': 'privacy_notice_outdated', 'version': PRIVACY_NOTICE_VERSION,
                            'message': 'Please read and accept the current Privacy Notice.'}), 409
        record_agreement(db, M, uid, 'app')
        db.session.commit()
        return jsonify({'ok': True, 'consents': latest(M, uid)}), 200

    return app
