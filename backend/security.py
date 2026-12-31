"""
Security foundation: JWT settings, refresh-token rotation, access-token revocation,
role checks, account-sanction enforcement, HTTP security headers, CORS and rate limits.

Wired in from app.py with ``security.init_app(app, db, M, User)`` *after* the models
exist and *after* all routes are registered (``security.apply_route_limits``).
"""
import hashlib
import json
import logging
import os
import secrets
import threading
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta
from functools import wraps

from flask import g, jsonify, request
from flask_jwt_extended import (create_access_token, get_jwt, get_jwt_identity,
                                verify_jwt_in_request)

log = logging.getLogger('educonnect.security')

_state = {}

WEAK_SECRETS = {'your-secret-key-change-in-production', 'dev-secret-key-change-in-production',
                'secret', 'changeme', 'x'}


def is_production():
    return (os.getenv('APP_ENV') or os.getenv('FLASK_ENV') or '').lower() == 'production'


def _env_int(name, default):
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def _origins():
    raw = (os.getenv('CORS_ORIGINS') or '').strip()
    return [o.strip() for o in raw.split(',') if o.strip()]


def cors_origins():
    """Explicit origins from CORS_ORIGINS. Empty means: '*' in development, none in production
    (native apps send no Origin header, so they are unaffected)."""
    origins = _origins()
    if origins:
        return origins
    return [] if is_production() else '*'


# ── JWT configuration ────────────────────────────────────────────────────────

def mask_email(email):
    """'jo***@example.com' for logs: enough to trace a support case, not a full address."""
    if not isinstance(email, str) or '@' not in email:
        return '(none)'
    local, _, domain = email.partition('@')
    return f"{local[:2]}***@{domain}"


def strong_or_random(value, name):
    """A missing or published placeholder secret would let anyone forge tokens. Outside
    production, replace it with a random one for this process (sessions and links then end
    when the server restarts) instead of running with a value anyone can read in the code."""
    if value and value not in WEAK_SECRETS:
        return value
    import secrets
    print(f'[SECURITY] WARNING: {name} is not set; using a random value until restart. Set it in .env.')
    return secrets.token_urlsafe(48)


def configure_jwt(app):
    secret = os.getenv('JWT_SECRET_KEY') or app.config.get('JWT_SECRET_KEY') or ''
    if secret in WEAK_SECRETS or len(secret) < 32:
        msg = ('JWT_SECRET_KEY is missing, a placeholder, or shorter than 32 characters. '
               'Generate one with: python -c "import secrets; print(secrets.token_urlsafe(48))"')
        if is_production():
            raise RuntimeError(msg)
        log.warning(msg)
        print(f'[SECURITY] WARNING: {msg}')
        secret = strong_or_random(secret, 'JWT_SECRET_KEY')
    app.config['JWT_SECRET_KEY'] = secret or app.config.get('JWT_SECRET_KEY')
    app.config['JWT_ALGORITHM'] = 'HS256'
    app.config['JWT_DECODE_ALGORITHMS'] = ['HS256']   # never 'none', never caller-chosen
    app.config['JWT_ACCESS_TOKEN_EXPIRES'] = timedelta(minutes=_env_int('JWT_ACCESS_TOKEN_MINUTES', 15))
    app.config['JWT_ENCODE_ISSUER'] = os.getenv('JWT_ISSUER', 'educonnect-api')
    app.config['JWT_DECODE_ISSUER'] = os.getenv('JWT_ISSUER', 'educonnect-api')
    app.config['JWT_ENCODE_AUDIENCE'] = os.getenv('JWT_AUDIENCE', 'educonnect-app')
    app.config['JWT_DECODE_AUDIENCE'] = os.getenv('JWT_AUDIENCE', 'educonnect-app')
    app.config['JWT_TOKEN_LOCATION'] = ['headers']
    app.config['JWT_ERROR_MESSAGE_KEY'] = 'error'


def refresh_ttl():
    return timedelta(days=_env_int('JWT_REFRESH_TOKEN_DAYS', 30))


# ── roles & sanctions ────────────────────────────────────────────────────────

def admin_emails():
    return {e.strip().lower() for e in (os.getenv('ADMIN_EMAILS') or '').split(',') if e.strip()}


def is_admin_user(user):
    return bool(user and user.email and user.email.lower() in admin_emails())


def role_of(user):
    if is_admin_user(user):
        return 'admin'
    return user.user_type if user.user_type in ('student', 'tutor') else 'student'


def active_sanctions(user_id, types=None):
    M = _state['M']
    q = M.AccountSanction.query.filter(
        M.AccountSanction.user_id == int(user_id),
        M.AccountSanction.revoked_at.is_(None),
        M.AccountSanction.starts_at <= datetime.utcnow(),
        (M.AccountSanction.ends_at.is_(None)) | (M.AccountSanction.ends_at > datetime.utcnow()),
    )
    if types:
        q = q.filter(M.AccountSanction.sanction_type.in_(types))
    return q.all()


def is_suspended(user_id):
    return bool(active_sanctions(user_id, ('temporary_suspension', 'permanent_suspension')))


def messaging_restricted(user_id):
    return bool(active_sanctions(user_id, ('messaging_restriction', 'temporary_suspension',
                                           'permanent_suspension')))


def current_user():
    """The User for the verified JWT of this request (cached on g)."""
    if getattr(g, '_ec_user', None) is not None:
        return g._ec_user
    ident = get_jwt_identity()
    if ident is None:
        return None
    try:
        user = _state['User'].query.get(int(ident))
    except (TypeError, ValueError):
        return None
    g._ec_user = user
    return user


def roles_required(*roles):
    """Verify the JWT, load the user and require one of `roles` ('student', 'tutor', 'admin').
    The role is re-derived from the database, not trusted from the token claim."""
    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            verify_jwt_in_request()
            user = current_user()
            if not user:
                return jsonify({'error': 'User not found'}), 401
            if roles and role_of(user) not in roles:
                return jsonify({'error': 'Forbidden'}), 403
            return fn(*args, **kwargs)
        return wrapper
    return deco


admin_required = roles_required('admin')
auth_required = roles_required()


# ── token issuing / rotation ─────────────────────────────────────────────────

def _hash(raw):
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def issue_tokens(user, family_id=None):
    """Return (access_token, refresh_token). The refresh token is opaque and stored hashed."""
    db, M = _state['db'], _state['M']
    access = create_access_token(identity=str(user.id), additional_claims={'role': role_of(user)})
    raw = secrets.token_urlsafe(48)
    row = M.RefreshToken(user_id=user.id, jti=uuid.uuid4().hex, token_hash=_hash(raw),
                         family_id=family_id or uuid.uuid4().hex,
                         expires_at=datetime.utcnow() + refresh_ttl())
    db.session.add(row)
    db.session.commit()
    return access, raw


def rotate_refresh_token(raw):
    """Exchange a refresh token for a new pair. Reusing a revoked token revokes its whole family
    (a sign the token was stolen). Returns (user, access, refresh) or raises ValueError(code)."""
    db, M, User = _state['db'], _state['M'], _state['User']
    if not raw or not isinstance(raw, str) or len(raw) > 200:
        raise ValueError('invalid_refresh_token')
    now = datetime.utcnow()
    row = M.RefreshToken.query.filter_by(token_hash=_hash(raw)).with_for_update().first()
    if not row:
        raise ValueError('invalid_refresh_token')
    if row.revoked_at is not None:
        M.RefreshToken.query.filter(M.RefreshToken.family_id == row.family_id,
                                    M.RefreshToken.revoked_at.is_(None)).update(
            {'revoked_at': now}, synchronize_session=False)
        db.session.commit()
        log.warning('refresh token reuse detected user=%s family=%s', row.user_id, row.family_id)
        raise ValueError('refresh_token_reused')
    if row.expires_at <= now:
        raise ValueError('refresh_token_expired')
    user = User.query.get(row.user_id)
    if not user:
        raise ValueError('invalid_refresh_token')
    if is_suspended(user.id):
        raise ValueError('account_suspended')
    access, new_raw = issue_tokens(user, family_id=row.family_id)
    new_row = M.RefreshToken.query.filter_by(token_hash=_hash(new_raw)).first()
    row.revoked_at = now
    row.replaced_by_jti = new_row.jti if new_row else None
    db.session.commit()
    return user, access, new_raw


def revoke_refresh_token(raw, user_id=None):
    db, M = _state['db'], _state['M']
    if not raw:
        return False
    row = M.RefreshToken.query.filter_by(token_hash=_hash(raw)).first()
    if not row or (user_id is not None and row.user_id != int(user_id)):
        return False
    if row.revoked_at is None:
        row.revoked_at = datetime.utcnow()
        db.session.commit()
    return True


def revoke_all_for_user(user_id):
    db, M = _state['db'], _state['M']
    M.RefreshToken.query.filter(M.RefreshToken.user_id == int(user_id),
                                M.RefreshToken.revoked_at.is_(None)).update(
        {'revoked_at': datetime.utcnow()}, synchronize_session=False)
    db.session.commit()


def revoke_current_access_token():
    db, M = _state['db'], _state['M']
    claims = get_jwt()
    jti, exp = claims.get('jti'), claims.get('exp')
    if not jti:
        return
    if not M.RevokedAccessToken.query.filter_by(jti=jti).first():
        db.session.add(M.RevokedAccessToken(jti=jti, expires_at=datetime.utcfromtimestamp(exp or time.time())))
        db.session.commit()


def purge_expired_tokens():
    db, M = _state['db'], _state['M']
    now = datetime.utcnow()
    n1 = M.RevokedAccessToken.query.filter(M.RevokedAccessToken.expires_at < now).delete(synchronize_session=False)
    n2 = M.RefreshToken.query.filter(M.RefreshToken.expires_at < now - timedelta(days=7)).delete(synchronize_session=False)
    db.session.commit()
    return n1 + n2


# ── socket message rate limit (Flask-Limiter does not cover Socket.IO events) ─

class SlidingWindow:
    def __init__(self, limit, seconds):
        self.limit, self.seconds = limit, seconds
        self.hits = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, key):
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > self.seconds:
                q.popleft()
            if len(q) >= self.limit:
                return False
            q.append(now)
            return True


socket_message_limiter = SlidingWindow(_env_int('SOCKET_MESSAGES_PER_MINUTE', 30), 60)


# ── HTTP security headers ────────────────────────────────────────────────────

API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
SWAGGER_CSP = ("default-src 'none'; script-src 'self' https://cdn.jsdelivr.net; "
               "style-src 'self' https://cdn.jsdelivr.net; img-src 'self' data: https://cdn.jsdelivr.net; "
               "connect-src 'self'; font-src https://cdn.jsdelivr.net; frame-ancestors 'none'; "
               "base-uri 'none'; form-action 'none'")
SENSITIVE_PREFIXES = ('/api/auth', '/api/admin', '/api/messages', '/api/conversations', '/api/safety',
                      '/api/bookings', '/api/student', '/api/tutor', '/api/user', '/api/notifications',
                      '/api/students', '/api/tutors/me', '/api/availability')


def _apply_headers(resp):
    path = request.path or ''
    h = resp.headers
    h.setdefault('X-Content-Type-Options', 'nosniff')
    # A page that must be shown inside the web app (course PDF viewer) opts out with a marker header.
    if not h.pop('X-EduConnect-Allow-Framing', None):
        h.setdefault('X-Frame-Options', 'DENY')
    h.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
    h.setdefault('Permissions-Policy', 'camera=(), microphone=(), geolocation=(), payment=(), usb=()')
    h.setdefault('Cross-Origin-Opener-Policy', 'same-origin')
    if path.startswith('/api/docs'):
        h['Content-Security-Policy'] = SWAGGER_CSP
    elif 'Content-Security-Policy' not in h:
        # JSON/API responses: nothing may be executed or framed. Files served for download
        # keep this too (they are not rendered as pages).
        h['Content-Security-Policy'] = API_CSP
    if os.getenv('ENABLE_HSTS', 'false').lower() == 'true' and (request.is_secure or is_production()):
        h.setdefault('Strict-Transport-Security',
                     f"max-age={_env_int('HSTS_MAX_AGE', 31536000)}")
    if path.startswith(SENSITIVE_PREFIXES) or request.headers.get('Authorization'):
        h['Cache-Control'] = 'no-store'
        h['Pragma'] = 'no-cache'
    return resp


# ── internal error text ──────────────────────────────────────────────────────

_INTERNAL_MARKERS = ('Traceback', 'psycopg', 'sqlalchemy', 'SQLAlchemy', '[SQL:', '[parameters:',
                     'Background on this error', 'OperationalError', 'IntegrityError',
                     'ProgrammingError', 'DataError', 'File "')


def _looks_internal(value):
    return isinstance(value, str) and ('\n' in value or any(m in value for m in _INTERNAL_MARKERS))


def _hide_internal_errors(resp):
    """Some older handlers return str(exception) in 500 responses. Database exceptions can
    contain SQL, table names and the values being written (e.g. emails). Keep the response
    shape and status, but replace such text with a generic message; the server log keeps it."""
    if resp.status_code < 500 or not resp.is_json:
        return resp
    try:
        body = resp.get_json(silent=True)
    except Exception:
        return resp
    if not isinstance(body, dict):
        return resp
    changed = False
    for key in ('error', 'details', 'message'):
        if _looks_internal(body.get(key)):
            body[key] = 'Internal server error'
            changed = True
    if changed:
        resp.set_data(json.dumps(body))
    return resp


# ── suspended accounts ───────────────────────────────────────────────────────

_SANCTION_EXEMPT = ('/api/auth/logout', '/api/auth/login', '/api/login', '/api/health', '/api/docs')


def _enforce_suspension():
    if not request.headers.get('Authorization', '').startswith('Bearer '):
        return None
    if request.method == 'OPTIONS' or request.path.startswith(_SANCTION_EXEMPT):
        return None
    try:
        verify_jwt_in_request(optional=True)
        ident = get_jwt_identity()
    except Exception:  # invalid tokens are rejected by the route's own @jwt_required
        return None
    if ident is not None:
        try:
            if is_suspended(int(ident)):
                return jsonify({'error': 'account_suspended',
                                'message': 'This account is suspended. Contact support.'}), 403
        except (TypeError, ValueError):
            return None
    return None


# ── rate limits on existing and new routes ───────────────────────────────────

ROUTE_LIMITS = {
    # endpoint name -> limit string (env override: RATE_LIMIT_<ENDPOINT>)
    'login': '10/minute;50/hour',
    'login_alt': '10/minute;50/hour',
    'register_with_verification': '5/minute;20/hour',
    'forgot_password': '5/15minute',
    'reset_password': '10/15minute',
    'change_password': '10/hour',
    'resend_verification': '3/15minute',
    'auth_refresh': '30/minute',
    'safety_report_user': '10/hour',
    'bookings_create': '20/hour',
    'upload_message_attachment': '30/minute',
    # matching endpoints call Groq and the embedding model
    'match': '30/minute;300/hour',
    'match_prompt': '20/minute;200/hour',
    'chat_send_message': '30/minute;400/hour',
    'match_feedback': '30/hour',
    'quick feedback': '30/hour',          # session ratings (also gated by completed lessons)
    'payment_qr': '20/minute;100/hour',   # mock QR payment codes
    'payment_confirm': '20/minute;60/hour',
    'record-outcome': '30/hour',
}


def _limiter_key():
    try:
        verify_jwt_in_request(optional=True)
        ident = get_jwt_identity()
        if ident is not None:
            return f'user:{ident}'
    except Exception:
        pass
    from flask_limiter.util import get_remote_address
    return get_remote_address()


def apply_route_limits(app):
    limiter = _state.get('limiter')
    if not limiter:
        return
    for endpoint, default in ROUTE_LIMITS.items():
        fn = app.view_functions.get(endpoint)
        if fn is None or getattr(fn, '_ec_limited', False):
            continue
        limit = os.getenv(f'RATE_LIMIT_{endpoint.upper()}', default)
        wrapped = limiter.limit(limit)(fn)
        wrapped._ec_limited = True
        app.view_functions[endpoint] = wrapped


def init_app(app, db, M, User):
    _state.update(db=db, M=M, User=User)

    if os.getenv('TRUST_PROXY', 'false').lower() == 'true':
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    jwt_manager = app.extensions.get('flask-jwt-extended')
    if jwt_manager is not None:
        @jwt_manager.token_in_blocklist_loader
        def _revoked(_header, payload):
            return M.RevokedAccessToken.query.filter_by(jti=payload.get('jti')).first() is not None

        @jwt_manager.revoked_token_loader
        def _revoked_resp(_header, _payload):
            return jsonify({'error': 'Token has been revoked'}), 401

    try:
        from flask_limiter import Limiter
        limiter = Limiter(key_func=_limiter_key, app=app,
                          storage_uri=os.getenv('RATELIMIT_STORAGE_URI', 'memory://'),
                          default_limits=[os.getenv('RATE_LIMIT_DEFAULT', '600/minute')],
                          headers_enabled=True,
                          enabled=os.getenv('RATELIMIT_ENABLED', 'true').lower() == 'true')
        _state['limiter'] = limiter

        @app.errorhandler(429)
        def _too_many(e):
            return jsonify({'error': 'rate_limited', 'message': 'Too many requests. Please slow down.',
                            'limit': str(getattr(e, 'description', ''))}), 429
    except ImportError:
        print('[SECURITY] Flask-Limiter not installed — HTTP rate limiting is OFF')

    app.before_request(_enforce_suspension)
    app.after_request(_hide_internal_errors)
    app.after_request(_apply_headers)
    return _state.get('limiter')


def limiter():
    return _state.get('limiter')
