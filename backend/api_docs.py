"""
OpenAPI 3.0 description of the EduConnect API and a Swagger UI page.

  GET /api/docs            Swagger UI (assets from cdn.jsdelivr.net, allowed by the docs CSP)
  GET /api/docs/openapi.json

Enabled by SWAGGER_ENABLED (default: on outside production, off in production).
The spec is written by hand next to the code it documents; tests/test_api_docs.py fails if
a documented path is not a real route, so the documentation cannot drift to hypothetical
endpoints.
"""
import os

from flask import Response, jsonify

import security

BEARER = [{'bearerAuth': []}]


def _schema_ref(name):
    return {'$ref': f'#/components/schemas/{name}'}


def _resp(desc, schema=None):
    r = {'description': desc}
    if schema:
        r['content'] = {'application/json': {'schema': schema}}
    return r


ERR = _resp('Error', _schema_ref('Error'))
STD = {'400': _resp('Validation error', _schema_ref('Error')), '401': _resp('Missing, invalid, expired or revoked token', _schema_ref('Error')),
       '403': _resp('Authenticated but not allowed (wrong role, suspended account)', _schema_ref('Error')),
       '429': _resp('Rate limited', _schema_ref('Error'))}


def op(tag, summary, roles=None, body=None, params=None, responses=None, public=False, desc=None):
    o = {'tags': [tag], 'summary': summary, 'responses': {**(responses or {'200': _resp('OK')}), **STD}}
    d = desc or ''
    if roles:
        d = (d + '\n\n' if d else '') + f'**Roles:** {", ".join(roles)}'
    if d:
        o['description'] = d
    if not public:
        o['security'] = BEARER
    else:
        o['security'] = []
    if body:
        o['requestBody'] = {'required': True, 'content': {'application/json': {'schema': body}}}
    if params:
        o['parameters'] = params
    return o


def p_path(name, desc=''):
    return {'name': name, 'in': 'path', 'required': True, 'schema': {'type': 'integer'}, 'description': desc}


def p_query(name, typ='string', desc='', enum=None):
    s = {'type': typ}
    if enum:
        s['enum'] = enum
    return {'name': name, 'in': 'query', 'required': False, 'schema': s, 'description': desc}


def obj(props, required=None):
    o = {'type': 'object', 'properties': props}
    if required:
        o['required'] = required
    return o


S, I, B, N = {'type': 'string'}, {'type': 'integer'}, {'type': 'boolean'}, {'type': 'number'}


def build_spec():
    from ext_models import REPORT_CATEGORIES, REPORT_STATUSES, SEVERITIES, BOOKING_STATUSES
    paths = {
        # ── auth
        '/api/auth/register': {'post': op('Authentication', 'Register a student or tutor', public=True,
            body=obj({'email': S, 'password': {'type': 'string', 'minLength': 8}, 'name': S,
                      'role': {'type': 'string', 'enum': ['student', 'tutor']},
                      'age_confirmed': {'type': 'boolean', 'description': 'Must be true: the user confirms they are 18 or over'},
                      'privacy_notice_version': {'type': 'string', 'description': 'Version of the Privacy Notice the user accepted '
                                                 '(from GET /api/legal/privacy-notice)'}},
                     ['email', 'password', 'name', 'age_confirmed', 'privacy_notice_version']),
            responses={'201': _resp('Created'), '400': ERR, '409': ERR})},
        '/api/legal/privacy-notice': {'get': op('Authentication', 'Current Privacy Notice (version and sections)', public=True)},
        '/api/consent/me': {
            'get': op('Authentication', "The user's recorded consents and whether the notice changed since"),
            'post': op('Authentication', 'Accept the current Privacy Notice and confirm 18+',
                       body=obj({'privacy_notice_version': S, 'age_confirmed': B}, ['privacy_notice_version', 'age_confirmed']),
                       responses={'200': _resp('OK'), '400': ERR, '409': ERR})},
        '/api/auth/login': {'post': op('Authentication', 'Log in and receive an access + refresh token', public=True,
            body=obj({'email': S, 'password': S}, ['email', 'password']),
            responses={'200': _resp('Tokens', _schema_ref('LoginResponse')), '401': ERR, '403': ERR})},
        '/api/auth/refresh': {'post': op('Authentication', 'Rotate a refresh token', public=True,
            desc='Exchanges a refresh token for a new access token **and** a new refresh token. The old refresh token '
                 'is revoked; presenting a revoked token revokes the whole token family.',
            body=obj({'refresh_token': S}, ['refresh_token']),
            responses={'200': _resp('New tokens', obj({'token': S, 'access_token': S, 'refresh_token': S})), '401': ERR})},
        '/api/auth/logout': {'post': op('Authentication', 'Log out (revokes the access token and the given refresh token)',
            roles=['student', 'tutor', 'admin'], body=obj({'refresh_token': S}))},
        '/api/auth/forgot-password': {'post': op('Authentication', 'Request a password-reset email', public=True, body=obj({'email': S}, ['email']))},
        '/api/auth/reset-password': {'post': op('Authentication', 'Reset password with the emailed token', public=True, body=obj({'token': S, 'password': S}))},
        '/api/auth/change-password': {'post': op('Authentication', 'Change password', roles=['student', 'tutor', 'admin'],
                                                  body=obj({'current_password': S, 'new_password': S}))},
        '/api/user/info': {'get': op('Authentication', 'Current user', roles=['student', 'tutor', 'admin'])},
        # ── messaging
        '/api/students/{student_id}/conversations': {'get': op('Messaging', 'Conversations of the logged-in student',
            roles=['student (own id only)', 'admin'], params=[p_path('student_id', 'user id')])},
        '/api/tutors/{tutor_id}/conversations': {'get': op('Messaging', 'Conversations of the logged-in tutor',
            roles=['tutor (own profile id only)', 'admin'], params=[p_path('tutor_id', 'tutor profile id')])},
        '/api/conversations/{conversation_id}/messages': {'get': op('Messaging', 'Message history',
            roles=['participant', 'admin'], params=[p_path('conversation_id')],
            desc='Messages held or blocked by moderation are returned only to their sender (marked not delivered).')},
        '/api/messages/upload': {'post': op('Messaging', 'Upload a message attachment (multipart/form-data)', roles=['student', 'tutor'])},
        # ── safety
        '/api/safety/blocks': {
            'get': op('Safety', 'List users I have blocked', roles=['student', 'tutor']),
            'post': op('Safety', 'Block a user', roles=['student', 'tutor'], body=obj({'user_id': I}, ['user_id']),
                       responses={'201': _resp('Blocked'), '200': _resp('Already blocked')})},
        '/api/safety/blocks/{target_id}': {'delete': op('Safety', 'Unblock a user', roles=['student', 'tutor'],
                                                     params=[p_path('target_id', 'user id to unblock')], responses={'200': _resp('Unblocked'), '404': ERR})},
        '/api/safety/messaging-status/{partner_id}': {'get': op('Safety', 'Can I message this user?', roles=['student', 'tutor'],
                                                               params=[p_path('partner_id')])},
        '/api/safety/report-categories': {'get': op('Safety', 'Report categories', public=True)},
        '/api/safety/reports': {'post': op('Safety', 'Report a user', roles=['student', 'tutor'],
            body=obj({'reported_user_id': I, 'category': {'type': 'string', 'enum': list(REPORT_CATEGORIES)},
                      'description': {'type': 'string', 'maxLength': 2000}, 'conversation_id': I, 'message_id': I},
                     ['reported_user_id', 'category']),
            responses={'201': _resp('Report created (returns reference)'), '409': _resp('Duplicate open report', _schema_ref('Error'))})},
        '/api/safety/reports/mine': {'get': op('Safety', 'My submitted reports', roles=['student', 'tutor'])},
        # ── admin
        '/api/admin/reports': {'get': op('Administrator', 'List reports and AI incidents', roles=['admin'], params=[
            p_query('search', desc='report reference, name or email'), p_query('category', enum=list(REPORT_CATEGORIES)),
            p_query('severity', enum=list(SEVERITIES)), p_query('status', enum=list(REPORT_STATUSES)),
            p_query('source', enum=['user', 'ai']), p_query('child_safety', enum=['true']),
            p_query('sort', enum=['priority', 'newest', 'oldest']), p_query('page', 'integer'), p_query('per_page', 'integer')])},
        '/api/admin/reports/statistics': {'get': op('Administrator', 'Report statistics (live from the database)', roles=['admin'])},
        '/api/admin/reports/{report_id}': {'get': op('Administrator', 'Report detail with evidence and history', roles=['admin'],
                                                    params=[p_path('report_id')])},
        '/api/admin/reports/{report_id}/status': {'patch': op('Administrator', 'Change report status', roles=['admin'],
            params=[p_path('report_id')], body=obj({'status': {'type': 'string', 'enum': list(REPORT_STATUSES)},
                                                   'reason': {'type': 'string', 'description': 'required for dismissed'}}, ['status']))},
        '/api/admin/reports/{report_id}/actions': {'post': op('Administrator', 'Take an action on an account', roles=['admin'],
            params=[p_path('report_id')],
            body=obj({'action': {'type': 'string', 'enum': ['warn', 'restrict_messaging', 'suspend_temporary', 'suspend_permanent', 'lift_sanction']},
                      'reason': S, 'target_user_id': I, 'duration_hours': I, 'sanction_id': I,
                      'confirm': {'type': 'boolean', 'description': 'must be true for suspend_permanent'}}, ['action', 'reason']),
            responses={'201': _resp('Sanction created'), '200': _resp('Sanction lifted')})},
        '/api/admin/audit-log': {'get': op('Administrator', 'Administrative audit log', roles=['admin'],
                                           params=[p_query('report_id', 'integer'), p_query('user_id', 'integer'), p_query('limit', 'integer')])},
        '/api/admin/bookings/send-reminders': {'post': op('Administrator', 'Send due session reminders now', roles=['admin'])},
        # ── moderation
        '/api/admin/moderation/results': {'get': op('Moderation', 'Moderation results', roles=['admin'], params=[
            p_query('decision', enum=['allow', 'flag', 'warn', 'block', 'escalate']), p_query('severity', enum=list(SEVERITIES)),
            p_query('needs_review', enum=['true']), p_query('language', enum=['en', 'fr', 'mfe', 'mixed', 'unknown'])])},
        '/api/admin/moderation/analyze': {'post': op('Moderation', 'Classify a sample text (not stored)', roles=['admin'],
            body=obj({'text': S, 'sender_role': S, 'recipient_is_minor': B, 'use_ai': B}, ['text']))},
        '/api/admin/moderation/purge': {'post': op('Moderation', 'Apply the moderation retention policy', roles=['admin'])},
        # ── matching
        '/api/match/tutors': {'post': op('Tutor matching', 'AI tutor recommendations from the survey profile', roles=['student'])},
        '/api/match/prompt': {'post': op('Tutor matching', 'AI tutor recommendations from a free-text request', roles=['student'],
            desc='Groq reads the request (incl. how the student learns); ml_matcher filters and scores; eligible tutors are then '
                 're-ranked with semantic similarity. Each match carries base_score, match_score (hybrid), semantic '
                 '{similarity, score, applied} and breakdown.teaching_approach; the response has matching {algorithm, '
                 'semantic, recommendation_id}.')},
        '/api/bookings/{bid}/payment/qr': {'post': op('Bookings', 'MOCK payment: create a one-time QR code for a confirmed booking',
            roles=['student'], desc='Test simulation, no real money. Code valid PAYMENT_QR_TTL_MINUTES (15); a new code replaces the old one.',
            params=[p_path('bid')], responses={'201': _resp('QR code'), '404': ERR, '409': ERR})},
        '/api/bookings/{bid}/payment/confirm': {'post': op('Bookings', 'MOCK payment: confirm with the QR token (scan or "Paid")',
            roles=['student'], params=[p_path('bid')],
            body=obj({'method': {'type': 'string', 'enum': ['scan', 'button']}, 'token': S}, ['method', 'token']),
            responses={'200': _resp('Paid; chat opens'), '400': ERR, '404': ERR, '409': ERR, '410': ERR})},
        '/api/sessions/status': {'get': op('Messaging', 'Booking-based chat access for a student-tutor pair',
            params=[p_query('tutor_user_id', 'integer'), p_query('student_id', 'integer')],
            desc='Open when a booking is confirmed AND paid, until its end time, or while a tutor reopening lasts.')},
        '/api/sessions/{session_id}/reopen': {'post': op('Messaging', 'Tutor reopens an ended session chat for 30 minutes (once per session)',
            roles=['tutor'], params=[p_path('session_id')],
            responses={'200': _resp('Reopened'), '403': ERR, '404': ERR, '409': ERR})},
        '/api/sessions/{session_id}/close': {'post': op('Messaging', 'Tutor closes the conversation; the student must book again',
            roles=['tutor'], params=[p_path('session_id')],
            responses={'200': _resp('Closed'), '403': ERR, '404': ERR, '409': ERR})},
        '/api/match/feedback': {'post': op('Tutor matching', 'Feedback on a recommended tutor (consent required)', roles=['student'],
            desc='Stored for offline evaluation of the original vs hybrid ranking. Never changes weights automatically.',
            body=obj({'tutor_id': I, 'recommendation_id': I, 'consent': B, 'suitable': B, 'approach_matched': B,
                      'lesson_completed': B, 'satisfaction': {'type': 'integer', 'minimum': 1, 'maximum': 5},
                      'would_book_again': B,
                      'training_consent': {'type': 'boolean', 'description': 'Separate opt-in: the learning description '
                                           'the student typed for this recommendation may be used to train the matching model'}},
                     ['tutor_id', 'consent']),
            responses={'201': _resp('Stored'), '400': ERR, '404': ERR})},
        '/api/admin/matching/evaluation': {'get': op('Tutor matching', 'Baseline vs hybrid: lists shown, feedback, bookings',
            roles=['admin'], params=[p_query('days', 'integer')])},
        '/api/admin/matching/semantic-status': {'get': op('Tutor matching', 'Semantic model configuration and stored vectors', roles=['admin'])},
        '/api/admin/matching/precompute': {'post': op('Tutor matching', 'Compute missing or stale tutor embeddings', roles=['admin'],
            responses={'200': _resp('Counts'), '503': _resp('Model unavailable', _schema_ref('Error'))})},
        '/api/tutors/{tutor_id}/profile': {'get': op('Tutor matching', 'Public tutor profile', public=True, params=[p_path('tutor_id', 'tutor profile id')])},
        '/api/bookings/tutor/{tutor_user_id}/info': {'get': op('Tutor matching', 'Selected tutor: booking information', roles=['student', 'tutor', 'admin'],
                                                              params=[p_path('tutor_user_id', 'user id of the tutor (match.tutor_id)')])},
        # ── bookings
        '/api/availability/tutor/{tutor_user_id}/slots': {'get': op('Bookings', 'Genuinely available slots', roles=['student', 'tutor', 'admin'],
            params=[p_path('tutor_user_id'), p_query('from', desc='YYYY-MM-DD'), p_query('days', 'integer'), p_query('duration', 'integer')])},
        '/api/availability/me': {'get': op('Bookings', 'My availability (tutor)', roles=['tutor'])},
        '/api/availability/me/weekly': {'put': op('Bookings', 'Replace weekly availability', roles=['tutor'],
            body=obj({'timezone': S, 'rules': {'type': 'array', 'items': obj({'weekday': {'type': 'integer', 'minimum': 0, 'maximum': 6},
                                                                             'start': {'type': 'string', 'example': '16:00'},
                                                                             'end': {'type': 'string', 'example': '19:00'}})}}, ['rules']))},
        '/api/availability/me/dates': {'post': op('Bookings', 'Add a one-off available window', roles=['tutor'],
                                                  body=obj({'date': S, 'start': S, 'end': S}, ['date', 'start', 'end']))},
        '/api/availability/me/rules/{rule_id}': {'delete': op('Bookings', 'Remove an availability window', roles=['tutor'], params=[p_path('rule_id')])},
        '/api/availability/me/unavailable': {'post': op('Bookings', 'Block a date', roles=['tutor'], body=obj({'date': S, 'reason': S}, ['date']))},
        '/api/availability/me/unavailable/{item_id}': {'delete': op('Bookings', 'Unblock a date', roles=['tutor'], params=[p_path('item_id')])},
        '/api/bookings': {'post': op('Bookings', 'Request a booking', roles=['student'],
            body=obj({'tutor_user_id': I, 'subject': S, 'topic': S, 'start_at': {'type': 'string', 'format': 'date-time'},
                      'duration_minutes': I, 'mode': {'type': 'string', 'enum': ['online', 'in_person']}, 'requirements': S,
                      'match_score': N}, ['tutor_user_id', 'subject', 'start_at', 'duration_minutes']),
            responses={'201': _resp('Booking created', _schema_ref('BookingResponse')),
                       '409': _resp('Slot taken, duplicate, or student conflict', _schema_ref('Error'))})},
        '/api/bookings/mine': {'get': op('Bookings', 'My bookings (student or tutor view)', roles=['student', 'tutor'],
                                         params=[p_query('status', enum=list(BOOKING_STATUSES) + ['upcoming'])])},
        '/api/bookings/{bid}': {'get': op('Bookings', 'Booking detail', roles=['participant', 'admin'], params=[p_path('bid')])},
        '/api/bookings/{bid}/accept': {'post': op('Bookings', 'Accept a pending booking', roles=['tutor (owner)'], params=[p_path('bid')])},
        '/api/bookings/{bid}/reject': {'post': op('Bookings', 'Decline a pending booking', roles=['tutor (owner)'], params=[p_path('bid')], body=obj({'reason': S}))},
        '/api/bookings/{bid}/cancel': {'post': op('Bookings', 'Cancel (cancellation policy applies)', roles=['student (owner)', 'tutor (owner)'],
                                                  params=[p_path('bid')], body=obj({'reason': S}))},
        '/api/bookings/{bid}/complete': {'post': op('Bookings', 'Mark a session completed', roles=['tutor (owner)'], params=[p_path('bid')])},
        # ── notifications
        '/api/notifications': {'get': op('Notifications', 'My notifications', roles=['student', 'tutor', 'admin'], params=[p_query('unread', enum=['true'])])},
        '/api/notifications/{nid}/read': {'post': op('Notifications', 'Mark read', roles=['student', 'tutor', 'admin'], params=[p_path('nid')])},
        '/api/notifications/read-all': {'post': op('Notifications', 'Mark all read', roles=['student', 'tutor', 'admin'])},
        '/api/health': {'get': op('System', 'Health check', public=True)},
    }
    return {
        'openapi': '3.0.3',
        'info': {'title': 'EduConnect API', 'version': os.getenv('API_VERSION', '1.1.0'),
                 'description': 'Authenticate with **POST /api/auth/login**, copy `token`, press **Authorize** and paste it. '
                                'Access tokens are short-lived; use /api/auth/refresh with the refresh token.\n\n'
                                'Real-time messaging uses Socket.IO (`send_message`, `receive_message`, `message_blocked`, '
                                '`message_warning`, `conversation_blocked`, `notification`), which OpenAPI cannot describe.'},
        'servers': [{'url': os.getenv('PUBLIC_API_URL', '/')}],
        'components': {
            'securitySchemes': {'bearerAuth': {'type': 'http', 'scheme': 'bearer', 'bearerFormat': 'JWT'}},
            'schemas': {
                'Error': obj({'error': S, 'message': S}),
                'LoginResponse': obj({'token': S, 'access_token': S, 'refresh_token': S, 'expires_in': I,
                                      'user': obj({'id': I, 'email': S, 'user_type': S, 'full_name': S, 'is_admin': B, 'role': S})}),
                'BookingResponse': obj({'success': B, 'booking': obj({'id': I, 'reference': S, 'status': {'type': 'string', 'enum': list(BOOKING_STATUSES)},
                                                                       'start_at': S, 'end_at': S, 'subject': S})}),
            }},
        'tags': [{'name': t} for t in ('Authentication', 'Messaging', 'Safety', 'Moderation', 'Administrator',
                                       'Tutor matching', 'Bookings', 'Notifications', 'System')],
        'paths': paths,
    }


UI_HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>EduConnect API</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5.17.14/swagger-ui.css"></head>
<body><div id="swagger-ui"></div>
<script src="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5.17.14/swagger-ui-bundle.js"></script>
<script src="/api/docs/init.js"></script></body></html>"""

INIT_JS = """window.ui = SwaggerUIBundle({url: '/api/docs/openapi.json', dom_id: '#swagger-ui',
persistAuthorization: false, tryItOutEnabled: true});"""


def enabled():
    default = 'false' if security.is_production() else 'true'
    return os.getenv('SWAGGER_ENABLED', default).lower() == 'true'


def register(app):
    @app.route('/api/docs', methods=['GET'])
    def api_docs_ui():
        if not enabled():
            return jsonify({'error': 'Not found'}), 404
        return Response(UI_HTML, mimetype='text/html')

    @app.route('/api/docs/init.js', methods=['GET'])
    def api_docs_init():
        if not enabled():
            return jsonify({'error': 'Not found'}), 404
        return Response(INIT_JS, mimetype='application/javascript')

    @app.route('/api/docs/openapi.json', methods=['GET'])
    def api_docs_spec():
        if not enabled():
            return jsonify({'error': 'Not found'}), 404
        return jsonify(build_spec())
