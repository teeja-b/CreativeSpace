import time
from datetime import datetime, timedelta

import jwt as pyjwt
import pytest

from conftest import auth, login, make_user


def test_login_returns_short_lived_access_and_refresh(client, people):
    t = people['tok']['student']
    assert t['refresh_token'] and t['access_token'] == t['token']
    assert t['expires_in'] <= 3600
    claims = pyjwt.decode(t['token'], options={'verify_signature': False})
    assert claims['role'] == 'student' and claims['iss'] == 'educonnect-api' and claims['aud'] == 'educonnect-app'
    assert 'email' not in claims and 'jti' in claims
    assert people['tok']['admin']['user']['is_admin'] is True
    assert people['tok']['student']['user']['is_admin'] is False


def test_valid_missing_invalid_tampered_tokens(client, people):
    assert client.get('/api/user/info', headers=people['h']['student']).status_code == 200
    assert client.get('/api/user/info').status_code == 401
    assert client.get('/api/user/info', headers={'Authorization': 'Bearer not.a.jwt'}).status_code == 401
    tok = people['tok']['student']['token']
    head, body, sig = tok.split('.')
    tampered = '.'.join([head, body, sig[:-2] + ('AA' if sig[-2:] != 'AA' else 'BB')])
    assert client.get('/api/user/info', headers=auth(tampered)).status_code == 401


def test_unsigned_and_foreign_tokens_rejected(client, people, A):
    uid = people['ids']['student']
    now = int(time.time())
    base = {'sub': str(uid), 'iat': now, 'nbf': now, 'exp': now + 600, 'jti': 'x', 'type': 'access',
            'iss': 'educonnect-api', 'aud': 'educonnect-app', 'fresh': False}
    none_tok = pyjwt.encode(base, key=None, algorithm='none')
    assert client.get('/api/user/info', headers=auth(none_tok)).status_code == 401
    wrong_key = pyjwt.encode(base, 'some-other-secret-' + 'y' * 40, algorithm='HS256')
    assert client.get('/api/user/info', headers=auth(wrong_key)).status_code == 401
    secret = A.app.config['JWT_SECRET_KEY']
    wrong_aud = pyjwt.encode({**base, 'aud': 'someone-else'}, secret, algorithm='HS256')
    assert client.get('/api/user/info', headers=auth(wrong_aud)).status_code == 401
    expired = pyjwt.encode({**base, 'exp': now - 10, 'iat': now - 700, 'nbf': now - 700}, secret, algorithm='HS256')
    r = client.get('/api/user/info', headers=auth(expired))
    assert r.status_code == 401 and 'expired' in r.get_json()['error'].lower()
    hs512 = pyjwt.encode(base, secret, algorithm='HS512')
    assert client.get('/api/user/info', headers=auth(hs512)).status_code == 401


def test_refresh_rotation_and_reuse_detection(client, people):
    first = people['tok']['tutor']['refresh_token']
    r = client.post('/api/auth/refresh', json={'refresh_token': first})
    assert r.status_code == 200
    second = r.get_json()['refresh_token']
    assert second != first
    assert client.get('/api/user/info', headers=auth(r.get_json()['token'])).status_code == 200
    # reusing the rotated (revoked) token is refused and kills the family
    assert client.post('/api/auth/refresh', json={'refresh_token': first}).status_code == 401
    assert client.post('/api/auth/refresh', json={'refresh_token': second}).status_code == 401
    assert client.post('/api/auth/refresh', json={'refresh_token': 'garbage'}).status_code == 401


def test_refresh_tokens_stored_hashed(client, people, A):
    raw = people['tok']['student']['refresh_token']
    with A.app.app_context():
        rows = A.M.RefreshToken.query.all()
        assert rows and all(r.token_hash != raw and len(r.token_hash) == 64 for r in rows)


def test_logout_revokes_access_and_refresh(client, people):
    t = people['tok']['student2']
    r = client.post('/api/auth/logout', headers=auth(t), json={'refresh_token': t['refresh_token']})
    assert r.status_code == 200
    r = client.get('/api/user/info', headers=auth(t))
    assert r.status_code == 401 and 'revoked' in r.get_json()['error']
    assert client.post('/api/auth/refresh', json={'refresh_token': t['refresh_token']}).status_code == 401


def test_register_cannot_self_assign_admin(client, A):
    r = client.post('/api/auth/register', json={'email': 'sneaky@x.test', 'password': 'Password123!',
                                                 'name': 'Sneaky', 'role': 'admin', 'age_confirmed': True,
                                                 'privacy_notice_version': __import__('consent').PRIVACY_NOTICE_VERSION})
    assert r.status_code in (200, 201)
    with A.app.app_context():
        assert A.User.query.filter_by(email='sneaky@x.test').first().user_type == 'student'


@pytest.mark.parametrize('path,method', [
    ('/api/admin/reports', 'get'), ('/api/admin/reports/statistics', 'get'), ('/api/admin/reports/1', 'get'),
    ('/api/admin/reports/1/status', 'patch'), ('/api/admin/reports/1/actions', 'post'),
    ('/api/admin/audit-log', 'get'), ('/api/admin/moderation/results', 'get'), ('/api/admin/moderation/analyze', 'post'),
])
def test_students_and_tutors_cannot_reach_admin(client, people, path, method):
    for who in ('student', 'tutor'):
        r = getattr(client, method)(path, headers=people['h'][who], json={})
        assert r.status_code == 403, (who, path, r.status_code)
    assert getattr(client, method)(path, json={}).status_code == 401


def test_security_headers_and_no_store(client, people):
    r = client.get('/api/user/info', headers=people['h']['student'])
    h = r.headers
    assert h['X-Content-Type-Options'] == 'nosniff'
    assert h['X-Frame-Options'] == 'DENY'
    assert h['Referrer-Policy'] == 'strict-origin-when-cross-origin'
    assert 'camera=()' in h['Permissions-Policy']
    assert "frame-ancestors 'none'" in h['Content-Security-Policy']
    assert h['Cache-Control'] == 'no-store'
    assert 'Strict-Transport-Security' not in h   # only when ENABLE_HSTS=true in production
    d = client.get('/api/docs')
    assert 'cdn.jsdelivr.net' in d.headers['Content-Security-Policy']
    assert "'unsafe-inline'" not in d.headers['Content-Security-Policy']


def test_hsts_when_enabled(client, monkeypatch):
    monkeypatch.setenv('ENABLE_HSTS', 'true')
    monkeypatch.setenv('APP_ENV', 'production')
    r = client.get('/api/health')
    assert r.headers['Strict-Transport-Security'].startswith('max-age=')
    assert 'preload' not in r.headers['Strict-Transport-Security']


def test_login_rate_limited(client):
    make_user('victim@x.test')
    codes = [client.post('/api/auth/login', json={'email': 'victim@x.test', 'password': 'wrong'}).status_code
             for _ in range(12)]
    assert codes[:10] == [401] * 10
    assert 429 in codes[10:]


def test_cors_allows_configured_origin_with_authorization(client):
    r = client.options('/api/user/info', headers={'Origin': 'http://localhost:8081',
                                                  'Access-Control-Request-Method': 'GET',
                                                  'Access-Control-Request-Headers': 'Authorization'})
    assert r.headers.get('Access-Control-Allow-Origin') in ('*', 'http://localhost:8081')
    assert 'authorization' in r.headers.get('Access-Control-Allow-Headers', '').lower()
    assert r.headers.get('Access-Control-Allow-Credentials') != 'true'


def test_suspended_account_locked_out(client, people, A):
    uid = people['ids']['student2']
    with A.app.app_context():
        A.db.session.add(A.M.AccountSanction(user_id=uid, sanction_type='temporary_suspension', reason='t',
                                             ends_at=datetime.utcnow() + timedelta(hours=1)))
        A.db.session.commit()
    assert client.get('/api/user/info', headers=people['h']['student2']).status_code == 403
    r = client.post('/api/auth/login', json={'email': 'student2@educonnect.test', 'password': 'Password123!'})
    assert r.status_code == 403 and r.get_json()['error'] == 'account_suspended'
    assert client.post('/api/auth/refresh', json={'refresh_token': people['tok']['student2']['refresh_token']}).status_code == 403


def test_conversation_endpoints_require_owner(client, people, A):
    s, s2 = people['ids']['student'], people['ids']['student2']
    assert client.get(f'/api/students/{s}/conversations').status_code == 401
    assert client.get(f'/api/students/{s}/conversations', headers=people['h']['student2']).status_code == 403
    assert client.get(f'/api/students/{s}/conversations', headers=people['h']['student']).status_code == 200
    with A.app.app_context():
        tp = A.TutorProfile.query.filter_by(user_id=people['ids']['tutor']).first().id
    assert client.get(f'/api/tutors/{tp}/conversations').status_code == 401
    assert client.get(f'/api/tutors/{tp}/conversations', headers=people['h']['tutor2']).status_code == 403
    assert client.get(f'/api/tutors/{tp}/conversations', headers=people['h']['tutor']).status_code == 200
