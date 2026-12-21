"""
Test harness. Runs the real app.py against a throwaway database:
  * SQLite file by default
  * PostgreSQL when TEST_DATABASE_URL is set (needed for the real concurrency test)

    cd backend && python -m pytest -q tests
    TEST_DATABASE_URL=postgresql://user@localhost/ectest python -m pytest -q tests

Never point TEST_DATABASE_URL at a database with real data: every test drops all tables.
"""
import os
import sys
import tempfile
from datetime import date, datetime, timedelta

import pytest

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)

_tmp = tempfile.mkdtemp(prefix='ec_tests_')
os.environ.update({
    'DATABASE_URL': os.getenv('TEST_DATABASE_URL') or f'sqlite:///{_tmp}/test.db',
    'JWT_SECRET_KEY': 'test-secret-' + 'x' * 40,
    'SECRET_KEY': 'test-secret-key',
    'ADMIN_EMAILS': 'admin@educonnect.test',
    'MODERATION_AI_ENABLED': 'false',
    'BOOKING_REMINDERS_ENABLED': 'false',
    'RATELIMIT_ENABLED': 'true',
    'RATELIMIT_STORAGE_URI': 'memory://',
    'SWAGGER_ENABLED': 'true',
    'BOOKING_MIN_LEAD_MINUTES': '60',
    'DEFAULT_TIMEZONE': 'Indian/Mauritius',
    'APP_ENV': 'test',
})
os.chdir(_tmp)  # uploads/ and rl_model.pkl land in the temp dir

# app.py calls load_dotenv(override=True), which would replace the test DATABASE_URL above with
# the real one from backend/.env — and every test drops all tables. Disable .env loading for tests.
import dotenv  # noqa: E402
dotenv.load_dotenv = lambda *a, **k: False

import app as app_module  # noqa: E402

# Hard stop if the app is somehow connected to anything other than the throwaway test database.
_expected_db = os.environ['DATABASE_URL']
_actual_db = str(app_module.app.config.get('SQLALCHEMY_DATABASE_URI', ''))
if _actual_db.replace('postgres://', 'postgresql://') != _expected_db.replace('postgres://', 'postgresql://'):
    pytest.exit(f'Refusing to run: app is configured for a different database than the test database '
                f'({_expected_db.split("@")[-1]}).', returncode=3)


@pytest.fixture(autouse=True)
def fresh_db():
    a, db = app_module.app, app_module.db
    a.config['TESTING'] = True
    limiter = app_module.security.limiter()
    if limiter:
        limiter.reset()
    app_module.security.socket_message_limiter.hits.clear()
    with a.app_context():
        db.session.remove()
        db.drop_all()
        db.create_all()
        app_module._ensure_ext_tables()
    yield
    with a.app_context():
        db.session.remove()


@pytest.fixture
def app():
    return app_module.app


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def A():
    return app_module


def make_user(email, user_type='student', name=None, dob=None, password='Password123!', tutor=None):
    A = app_module
    with A.app.app_context():
        u = A.User(email=email, password_hash=A.bcrypt.generate_password_hash(password).decode('utf-8'),
                   user_type=user_type, full_name=name or email.split('@')[0].title(), email_verified=True,
                   date_of_birth=dob)
        A.db.session.add(u)
        A.db.session.flush()
        if user_type == 'tutor':
            t = tutor or {}
            A.db.session.add(A.TutorProfile(
                user_id=u.id, expertise=t.get('expertise', '["Mathematics", "Physics"]'), hourly_rate=t.get('rate', 800),
                verified=t.get('verified', True), languages='["English", "French", "Kreol"]',
                modality=t.get('modality', 'hybrid'), price_currency='MUR', education='BSc Mathematics',
                years_experience='5', min_session_length=t.get('min_len')))
        else:
            A.db.session.add(A.StudentProfile(user_id=u.id, grade='Grade 10'))
        A.db.session.commit()
        return u.id


def login(client, email, password='Password123!'):
    r = client.post('/api/auth/login', json={'email': email, 'password': password})
    assert r.status_code == 200, r.get_json()
    return r.get_json()


def auth(tokens_or_token):
    tok = tokens_or_token['token'] if isinstance(tokens_or_token, dict) else tokens_or_token
    return {'Authorization': f'Bearer {tok}'}


@pytest.fixture
def people(client):
    """student (minor), student2 (adult), tutor, tutor2, admin — logged in."""
    ids = {
        'student': make_user('student@educonnect.test', 'student', 'Asha Student', dob=date(2011, 5, 1)),
        'student2': make_user('student2@educonnect.test', 'student', 'Ravi Student', dob=date(2000, 1, 1)),
        'tutor': make_user('tutor@educonnect.test', 'tutor', 'Marie Tutor'),
        'tutor2': make_user('tutor2@educonnect.test', 'tutor', 'Jean Tutor'),
        'admin': make_user('admin@educonnect.test', 'student', 'Site Admin'),
    }
    tokens = {k: login(client, f'{k}@educonnect.test') for k in ids}
    return {'ids': ids, 'tok': tokens, 'h': {k: auth(v) for k, v in tokens.items()}}


def socket_for(app, token):
    return app_module.socketio.test_client(app, auth={'token': token})


def send(sock, receiver_id, text, sender_id=None):
    sock.get_received()
    sock.emit('send_message', {'receiver_id': receiver_id, 'text': text, 'messageId': 'm-' + text[:10],
                               **({'sender_id': sender_id} if sender_id is not None else {})})
    return {e['name']: e['args'][0] for e in sock.get_received()}


def next_weekday_local(weekday, days_ahead_min=2):
    d = date.today() + timedelta(days=days_ahead_min)
    while d.weekday() != weekday:
        d += timedelta(days=1)
    return d


def open_session_chat(student_id, tutor_id, offset_minutes=0, minutes_left=120, paid=True, status='confirmed'):
    """A booked session between student and tutor that is in progress now (confirmed and, by
    default, paid), so their chat is open under the booking-based chat-access rules."""
    A = app_module
    now = datetime.utcnow().replace(microsecond=0)
    with A.app.app_context():
        b = A.Booking(student_id=student_id, tutor_id=tutor_id, subject='Mathematics', status=status,
                      start_at=now - timedelta(minutes=10 + offset_minutes), end_at=now + timedelta(minutes=minutes_left),
                      duration=60, date=now.date().isoformat(), time='10:00', reference=f'T{student_id}x{tutor_id}x{offset_minutes}',
                      payment_status='paid' if paid else 'unpaid', paid_at=now if paid else None)
        A.db.session.add(b)
        A.db.session.commit()
        return b.id


@pytest.fixture
def chats_open(people):
    """Every student-tutor pair in `people` has an ongoing paid session (for tests about messaging
    itself: moderation, blocking, reports)."""
    ids = people['ids']
    n = 0
    for s in ('student', 'student2'):
        for t in ('tutor', 'tutor2'):
            open_session_chat(ids[s], ids[t], offset_minutes=n)
            n += 1
    return people
