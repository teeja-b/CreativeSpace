"""18+ declaration, Privacy Notice and consent records."""
import consent

from conftest import app_module, auth, login, make_user

V = consent.PRIVACY_NOTICE_VERSION


def _register(client, **extra):
    body = {'email': 'new@educonnect.test', 'password': 'Password123!', 'name': 'New Student', 'role': 'student'}
    body.update(extra)
    return client.post('/api/auth/register', json=body)


def test_privacy_notice_is_public(client):
    r = client.get('/api/legal/privacy-notice')
    assert r.status_code == 200
    body = r.get_json()
    assert body['version'] == V and body['min_age'] == 18
    titles = [s['title'] for s in body['sections']]
    assert 'Who can use EduConnect' in titles and 'Your rights' in titles and 'How AI is used' in titles


def test_register_requires_age_confirmation(client):
    r = _register(client, privacy_notice_version=V)
    assert r.status_code == 400 and r.get_json()['error'] == 'age_confirmation_required'
    r = _register(client, age_confirmed='yes', privacy_notice_version=V)   # must be a real true
    assert r.status_code == 400


def test_register_requires_current_notice(client):
    assert _register(client, age_confirmed=True).status_code == 400
    old = _register(client, age_confirmed=True, privacy_notice_version='2000-01-01')
    assert old.status_code == 409 and old.get_json()['version'] == V
    with app_module.app.app_context():
        assert app_module.User.query.filter_by(email='new@educonnect.test').first() is None


def test_register_records_consent_with_version_and_time(client):
    r = _register(client, age_confirmed=True, privacy_notice_version=V)
    assert r.status_code == 201
    with app_module.app.app_context():
        uid = app_module.User.query.filter_by(email='new@educonnect.test').first().id
        rows = app_module.M.ConsentRecord.query.filter_by(user_id=uid).all()
        assert {r.consent_type for r in rows} == {'privacy_notice', 'age_18_plus'}
        assert all(r.version == V and r.granted and r.source == 'register' and r.created_at for r in rows)
    me = client.get('/api/consent/me', headers=auth(login(client, 'new@educonnect.test'))).get_json()
    assert me['needs_update'] is False and me['consents']['privacy_notice']['version'] == V


def test_existing_user_without_record_must_accept(client):
    make_user('old@educonnect.test')          # created before consent records existed
    h = auth(login(client, 'old@educonnect.test'))
    assert client.get('/api/consent/me', headers=h).get_json()['needs_update'] is True
    assert client.post('/api/consent/me', json={'privacy_notice_version': V}, headers=h).status_code == 400
    assert client.post('/api/consent/me', json={'privacy_notice_version': 'x', 'age_confirmed': True},
                       headers=h).status_code == 409
    ok = client.post('/api/consent/me', json={'privacy_notice_version': V, 'age_confirmed': True}, headers=h)
    assert ok.status_code == 200
    assert client.get('/api/consent/me', headers=h).get_json()['needs_update'] is False


def test_consent_endpoints_need_login(client):
    assert client.get('/api/consent/me').status_code == 401
    assert client.post('/api/consent/me', json={}).status_code == 401


def test_records_are_appended_not_overwritten(client):
    make_user('twice@educonnect.test')
    h = auth(login(client, 'twice@educonnect.test'))
    for _ in range(2):
        client.post('/api/consent/me', json={'privacy_notice_version': V, 'age_confirmed': True}, headers=h)
    with app_module.app.app_context():
        uid = app_module.User.query.filter_by(email='twice@educonnect.test').first().id
        assert app_module.M.ConsentRecord.query.filter_by(user_id=uid).count() == 4


def test_account_deletion_removes_consent_records(client):
    _register(client, age_confirmed=True, privacy_notice_version=V)
    h = auth(login(client, 'new@educonnect.test'))
    with app_module.app.app_context():
        uid = app_module.User.query.filter_by(email='new@educonnect.test').first().id
    assert client.delete('/api/user/delete-account', headers=h).status_code == 200
    with app_module.app.app_context():
        assert app_module.M.ConsentRecord.query.filter_by(user_id=uid).count() == 0
