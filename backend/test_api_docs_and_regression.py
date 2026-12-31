"""Swagger/OpenAPI accuracy, plus regression checks on existing features."""
import json
import re

from conftest import auth


def _route_patterns(app):
    pats = set()
    for rule in app.url_map.iter_rules():
        pats.add((re.sub(r'<(?:[^:>]+:)?([^>]+)>', r'{\1}', rule.rule), frozenset(m.lower() for m in rule.methods)))
    return pats


def test_docs_load_and_document_only_real_routes(client, app):
    assert client.get('/api/docs').status_code == 200
    assert client.get('/api/docs/init.js').status_code == 200
    spec = client.get('/api/docs/openapi.json').get_json()
    assert spec['components']['securitySchemes']['bearerAuth'] == {'type': 'http', 'scheme': 'bearer', 'bearerFormat': 'JWT'}
    routes = _route_patterns(app)
    for path, ops in spec['paths'].items():
        for method in ops:
            matching = [r for r in routes if r[0] == path and method in r[1]]
            assert matching, f'documented but not implemented: {method.upper()} {path}'


def test_protected_and_public_marked(client):
    spec = client.get('/api/docs/openapi.json').get_json()
    assert spec['paths']['/api/auth/login']['post']['security'] == []
    assert spec['paths']['/api/admin/reports']['get']['security'] == [{'bearerAuth': []}]
    assert '**Roles:** admin' in spec['paths']['/api/admin/reports']['get']['description']
    for path, ops in spec['paths'].items():
        for op in ops.values():
            assert '401' in op['responses'] and '403' in op['responses']


def test_no_secrets_in_docs(client, app):
    blob = json.dumps(client.get('/api/docs/openapi.json').get_json())
    assert app.config['JWT_SECRET_KEY'] not in blob and 'Bearer ey' not in blob and 'password123' not in blob.lower()


def test_swagger_disabled_when_configured(client, monkeypatch):
    monkeypatch.setenv('SWAGGER_ENABLED', 'false')
    assert client.get('/api/docs').status_code == 404
    assert client.get('/api/docs/openapi.json').status_code == 404


def test_swagger_authorize_flow_token_works(client, people):
    tok = client.post('/api/auth/login', json={'email': 'tutor@educonnect.test', 'password': 'Password123!'}).get_json()['token']
    assert client.get('/api/availability/me', headers=auth(tok)).status_code == 200
    assert client.get('/api/availability/me').status_code == 401


# ── regression on existing features ─────────────────────────────────────────

def test_existing_public_endpoints(client, people):
    assert client.get('/api/health').status_code == 200
    tutors = client.get('/api/tutors')
    assert tutors.status_code == 200
    assert client.get('/api/courses').status_code == 200


def test_existing_profile_endpoints(client, people, A):
    info = client.get('/api/user/info', headers=people['h']['student']).get_json()['user']
    assert info['email'] == 'student@educonnect.test' and info['is_admin'] is False
    assert client.get('/api/user/info', headers=people['h']['admin']).get_json()['user']['role'] == 'admin'
    assert client.get('/api/student/profile', headers=people['h']['student']).status_code == 200
    assert client.get('/api/tutor/profile', headers=people['h']['tutor']).status_code == 200
    with A.app.app_context():
        pid = A.TutorProfile.query.filter_by(user_id=people['ids']['tutor']).first().id
    assert client.get(f'/api/tutors/{pid}/profile').status_code == 200


def test_matching_endpoint_still_reachable(client, people):
    r = client.post('/api/match/tutors', json={'subjects': ['Mathematics']}, headers=people['h']['student'])
    assert r.status_code in (200, 400, 404), r.get_json()
    assert client.post('/api/match/tutors', json={}).status_code == 401


def test_register_and_login_flow(client):
    r = client.post('/api/auth/register', json={'email': 'new@x.test', 'password': 'Password123!', 'name': 'New Tutor', 'role': 'tutor',
                                                 'age_confirmed': True, 'privacy_notice_version': __import__('consent').PRIVACY_NOTICE_VERSION})
    assert r.status_code in (200, 201)
    t = client.post('/api/auth/login', json={'email': 'new@x.test', 'password': 'Password123!'}).get_json()
    assert t['user']['user_type'] == 'tutor' and t['user']['role'] == 'tutor' and t['refresh_token']


def test_change_password_revokes_other_sessions(client, people):
    t = people['tok']['student']
    r = client.post('/api/auth/change-password', json={'currentPassword': 'Password123!', 'newPassword': 'NewPassword456!'},
                    headers=auth(t))
    assert r.status_code == 200
    assert client.post('/api/auth/refresh', json={'refresh_token': t['refresh_token']}).status_code == 401
    assert client.post('/api/auth/login', json={'email': 'student@educonnect.test', 'password': 'NewPassword456!'}).status_code == 200


def test_notifications_api(client, people, A):
    with A.app.app_context():
        A.notify(people['ids']['student'], 'test', 'Hello', 'body', dedupe_key='t1')
        A.notify(people['ids']['student'], 'test', 'Hello', 'body', dedupe_key='t1')   # duplicate ignored
    d = client.get('/api/notifications', headers=people['h']['student']).get_json()
    assert d['unread'] == 1 and len(d['notifications']) == 1
    nid = d['notifications'][0]['id']
    assert client.post(f'/api/notifications/{nid}/read', headers=people['h']['tutor']).status_code == 404
    assert client.post(f'/api/notifications/{nid}/read', headers=people['h']['student']).status_code == 200
    assert client.get('/api/notifications', headers=people['h']['student']).get_json()['unread'] == 0
