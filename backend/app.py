from flask import Flask, request, jsonify, send_file
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from flask_bcrypt import Bcrypt
from flask_jwt_extended import JWTManager, create_access_token, jwt_required, get_jwt_identity
from datetime import datetime, timedelta
import os
from dotenv import load_dotenv
load_dotenv(override=True)
from werkzeug.utils import secure_filename
import json
from functools import wraps
import jwt
from flask import request, jsonify
from reportlab.lib.pagesizes import letter, A4
from reportlab.lib import colors
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, Image
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER
import io
from datetime import datetime
from reportlab.lib.pagesizes import letter, landscape
from reportlab.platypus import Table, TableStyle
from datetime import datetime
from flask_socketio import SocketIO, emit, join_room, leave_room
import sys
from flask_migrate import Migrate
from flask import Flask, request, jsonify
from flask_mailman import Mail, EmailMessage 
from itsdangerous import URLSafeTimedSerializer, SignatureExpired, BadSignature
from datetime import datetime, timedelta
import secrets

from flask_bcrypt import check_password_hash, generate_password_hash
from flask import Flask, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from ml_matcher import RLTutorMatchingSystem
import ai_prompt_matcher
import chat_matcher
import course_chat
from sqlalchemy import event, or_, and_
from sqlalchemy.engine import Engine
import cloudinary
import cloudinary.uploader
import hashlib
import time
import uuid
import urllib.parse
import requests
import security
import ext_models
from normalize import (normalize_level, normalize_board, normalize_modality,
                       normalize_currency, json_list)

# Add this after your other imports
import json


cloudinary.config(
    cloud_name=os.getenv('CLOUDINARY_CLOUD_NAME'),
    api_key=os.getenv('CLOUDINARY_API_KEY'),
    api_secret=os.getenv('CLOUDINARY_API_SECRET')
)
# Reduce memory usage
os.environ['OPENBLAS_NUM_THREADS'] = '1'
os.environ['MKL_NUM_THREADS'] = '1'

rl_system = RLTutorMatchingSystem()

MODEL_PATH = 'rl_model.pkl'
if os.path.exists(MODEL_PATH):
    rl_system.load_model(MODEL_PATH)
    print("✓ Loaded existing RL model")
else:
    print("✓ Starting with fresh RL model")

update_counter = 0

db = SQLAlchemy()
app = Flask(__name__)
socketio = SocketIO(app, cors_allowed_origins=security.cors_origins(), async_mode='threading')
active_connections = {}  # {user_id: sid}
user_rooms = {}  # {user_id: [room_ids]}
# CORS: explicit origins from CORS_ORIGINS (comma-separated). Native apps send no Origin header.
CORS(app,
     resources={r"/api/*": {"origins": security.cors_origins()}, r"/uploads/*": {"origins": security.cors_origins()}},
     allow_headers=['Authorization', 'Content-Type', 'X-Requested-With'],
     methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'],
     expose_headers=['X-RateLimit-Limit', 'X-RateLimit-Remaining', 'X-RateLimit-Reset', 'Retry-After'],
     supports_credentials=False, max_age=600)
DAILY_API_KEY = os.getenv('DAILY_API_KEY')


# Configuration
basedir = os.path.abspath(os.path.dirname(__file__))
app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv(
    'DATABASE_URL',
    'sqlite:///educonnect.db'  # Fallback for local development
)
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['JWT_SECRET_KEY'] = os.environ.get('JWT_SECRET_KEY', 'your-secret-key-change-in-production')
app.config['JWT_ACCESS_TOKEN_EXPIRES'] = timedelta(days=30)
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['MAX_CONTENT_LENGTH'] = 500 * 1024 * 1024
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY')
app.config['SECURITY_PASSWORD_SALT'] = os.getenv('SECURITY_PASSWORD_SALT')
app.config['MAIL_USE_TLS'] = os.getenv('MAIL_USE_TLS') == 'True'
app.config['MAIL_SERVER'] = os.getenv('MAIL_SERVER')
app.config['MAIL_PORT'] = int(os.getenv('MAIL_PORT', 587))
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USERNAME'] = os.getenv('MAIL_USERNAME')
app.config['MAIL_PASSWORD'] = os.getenv('MAIL_PASSWORD')
app.config['MAIL_DEFAULT_SENDER'] = os.getenv('MAIL_DEFAULT_SENDER')

app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv(
    'DATABASE_URL',
    'sqlite:///educonnect.db'
)
app.config['SECRET_KEY'] = os.environ.get(
    'SECRET_KEY',
    'dev-secret-key-change-in-production'
)
if app.config['SQLALCHEMY_DATABASE_URI'].startswith('postgres://'):
    app.config['SQLALCHEMY_DATABASE_URI'] = app.config['SQLALCHEMY_DATABASE_URI'].replace('postgres://', 'postgresql://', 1)
mail = Mail(app)
serializer = URLSafeTimedSerializer(app.config['SECRET_KEY'])
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'courses'), exist_ok=True)
os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'materials'), exist_ok=True)

if app.config['SQLALCHEMY_DATABASE_URI'].startswith('postgresql'):
    app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {
        'pool_size': 10,
        'pool_recycle': 3600,
        'pool_pre_ping': True
    }

db.init_app(app)


@event.listens_for(Engine, 'connect')
def _sqlite_enable_foreign_keys(dbapi_connection, connection_record):
    """SQLite ignores foreign keys (and ON DELETE CASCADE) unless this is set
    on every connection. No-op for PostgreSQL, which always enforces them."""
    import sqlite3
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute('PRAGMA foreign_keys=ON')
        cursor.close()


bcrypt = Bcrypt(app)
security.configure_jwt(app)   # short-lived HS256 access tokens with iss/aud, strong-secret check
jwt_manager = JWTManager(app)
@jwt_manager.expired_token_loader
def expired_token_callback(jwt_header, jwt_payload):
    return jsonify({'error': 'Token has expired'}), 401

@jwt_manager.invalid_token_loader
def invalid_token_callback(error):
    return jsonify({'error': 'Invalid token'}), 401

@jwt_manager.unauthorized_loader
def missing_token_callback(error):
    return jsonify({'error': 'Authorization required'}), 401
migrate = Migrate(app, db)
mail.init_app(app)

def debug_only(f):
    """Debug routes are off unless ENABLE_DEBUG_ROUTES=1 (never enable in production)."""
    @wraps(f)
    def wrapper(*args, **kwargs):
        if os.getenv('ENABLE_DEBUG_ROUTES') != '1':
            return jsonify({'error': 'Not found'}), 404
        return f(*args, **kwargs)
    return wrapper


def _is_admin(user_id):
    """Admins are the emails listed in ADMIN_EMAILS (comma-separated)."""
    admins = {e.strip().lower() for e in (os.getenv('ADMIN_EMAILS') or '').split(',') if e.strip()}
    user = User.query.get(int(user_id))
    return bool(user and user.email and user.email.lower() in admins)


def token_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = None
        
        # Check if token is in headers
        if 'Authorization' in request.headers:
            auth_header = request.headers['Authorization']
            try:
                token = auth_header.split(" ")[1]  # Bearer <token>
            except IndexError:
                return jsonify({'error': 'Invalid token format'}), 401
        
        if not token:
            return jsonify({'error': 'Token is missing'}), 401
        
        try:
            # Decode token
            data = jwt.decode(token, app.config['SECRET_KEY'], algorithms=["HS256"])
            current_user = User.query.get(data['user_id'])
            
            if not current_user:
                return jsonify({'error': 'User not found'}), 401
                
        except jwt.ExpiredSignatureError:
            return jsonify({'error': 'Token has expired'}), 401
        except jwt.InvalidTokenError:
            return jsonify({'error': 'Invalid token'}), 401
        except Exception as e:
            return jsonify({'error': str(e)}), 401
        
        return f(current_user, *args, **kwargs)
    
    return decorated




# ============================================================================
# DATABASE MODELS
# ============================================================================


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    user_type = db.Column(db.String(20), nullable=False)
    full_name = db.Column(db.String(100), nullable=False)
    country_code = db.Column(db.String(5))
    income_level = db.Column(db.String(50))
    phone_verified = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    email_verified = db.Column(db.Boolean, default=False)
    email_verification_token = db.Column(db.String(100))
    reset_password_token = db.Column(db.String(100))
    reset_password_expires = db.Column(db.DateTime)
    failed_login_attempts = db.Column(db.Integer, default=0)
    account_locked_until = db.Column(db.DateTime)
    student_profile = db.relationship('StudentProfile', backref='user', uselist=False, cascade='all, delete-orphan')
    tutor_profile = db.relationship('TutorProfile', backref='user', uselist=False, cascade='all, delete-orphan')
    enrollments = db.relationship('Enrollment', backref='student', cascade='all, delete-orphan')
    phone = db.Column(db.String(20))
    location = db.Column(db.String(100))
    date_of_birth = db.Column(db.Date)
    gender = db.Column(db.String(20))
    country = db.Column(db.String(100))
    state = db.Column(db.String(100))
    district = db.Column(db.String(100))

class FCMToken(db.Model):
    """Store FCM tokens for users"""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    token = db.Column(db.String(500), nullable=False, unique=True)
    device_type = db.Column(db.String(50))  # 'web', 'android', 'ios'
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_used = db.Column(db.DateTime, default=datetime.utcnow)
    is_active = db.Column(db.Boolean, default=True)

class StudentProfile(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    learning_style = db.Column(db.String(50))
    preferred_subjects = db.Column(db.Text)
    skill_level = db.Column(db.String(50))
    learning_goals = db.Column(db.Text)
    available_time = db.Column(db.String(50))
    preferred_languages = db.Column(db.Text)
    survey_completed = db.Column(db.Boolean, default=False)
    math_score = db.Column(db.Integer)
    science_score = db.Column(db.Integer)
    language_score = db.Column(db.Integer)
    tech_score = db.Column(db.Integer)
    motivation_level = db.Column(db.Integer)
    tutor_gender_preference = db.Column(db.String(20), default='no_preference')
    selected_goals = db.Column(db.Text)  
    college = db.Column(db.String(200))
    grade = db.Column(db.String(50))

    bio = db.Column(db.Text)
    weekly_study_hours = db.Column(db.String(20))
    preferred_session_length = db.Column(db.String(10))
    learning_pace = db.Column(db.String(20))

class TutorProfile(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    expertise = db.Column(db.Text)
    bio = db.Column(db.Text)
    hourly_rate = db.Column(db.Float)
    rating = db.Column(db.Float, default=0.0)
    total_sessions = db.Column(db.Integer, default=0)
    languages = db.Column(db.Text)
    availability = db.Column(db.Text)
    verified = db.Column(db.Boolean, default=False)
    
    courses = db.relationship('Course', backref='tutor', cascade='all, delete-orphan')

    teaching_style = db.Column(db.String(50))
    years_experience = db.Column(db.String(10))
    education = db.Column(db.Text)
    certifications = db.Column(db.Text)
    specializations = db.Column(db.Text)
    teaching_philosophy = db.Column(db.Text)
    min_session_length = db.Column(db.String(10))
    max_students = db.Column(db.String(10))
    preferred_age_groups = db.Column(db.Text)  # JSON array
    support_needs = db.Column(db.Text)  # JSON array of learning needs the tutor can support
    teaching_levels = db.Column(db.Text)  # JSON array, e.g. [\"secondary\", \"A-level\"]
    exam_boards = db.Column(db.Text)  # JSON array of explicitly supported exam boards
    price_currency = db.Column(db.String(3))  # ISO currency code for hourly_rate
    modality = db.Column(db.String(20))  # online, in_person, hybrid
    location = db.Column(db.String(120))  # tutor's teaching location, not student address
    topics = db.Column(db.Text)  # JSON array of specific topics the tutor teaches

class Course(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    tutor_id = db.Column(db.Integer, db.ForeignKey('tutor_profile.id'), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    category = db.Column(db.String(50))
    level = db.Column(db.String(50))
    duration = db.Column(db.String(50))
    price = db.Column(db.Float, default=0.0)
    rating = db.Column(db.Float, default=0.0)
    total_students = db.Column(db.Integer, default=0)
    offline_available = db.Column(db.Boolean, default=False)
    published = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Everything that belongs to a course is removed with it. The ORM cascade
    # handles deletes done through the session; the ON DELETE CASCADE on each
    # foreign key (see _ensure_course_cascades) covers raw SQL / bulk deletes.
    materials = db.relationship('CourseMaterial', backref='course', cascade='all, delete-orphan')
    enrollments = db.relationship('Enrollment', backref='course', cascade='all, delete-orphan')
    sections = db.relationship('CourseSection', backref='course', cascade='all, delete-orphan')
    offline_downloads = db.relationship('OfflineDownload', backref='course', cascade='all, delete-orphan')
    assignments = db.relationship('Assignment', backref='course', cascade='all, delete-orphan')

class CourseSection(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    course_id = db.Column(db.Integer, db.ForeignKey('course.id', ondelete='CASCADE'), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    order = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    materials = db.relationship('CourseMaterial', backref='section', cascade='all, delete-orphan')
    
class CourseMaterial(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    course_id = db.Column(db.Integer, db.ForeignKey('course.id', ondelete='CASCADE'), nullable=False)
    section_id = db.Column(db.Integer, db.ForeignKey('course_section.id', ondelete='CASCADE'), nullable=True)
    title = db.Column(db.String(200), nullable=False)
    material_type = db.Column(db.String(50))
    file_path = db.Column(db.String(500))
    file_size = db.Column(db.Integer)
    order = db.Column(db.Integer)
    duration = db.Column(db.Integer)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Enrollment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    course_id = db.Column(db.Integer, db.ForeignKey('course.id', ondelete='CASCADE'), nullable=False)
    enrolled_at = db.Column(db.DateTime, default=datetime.utcnow)
    progress = db.Column(db.Float, default=0.0)
    completed = db.Column(db.Boolean, default=False)
    certificate_issued = db.Column(db.Boolean, default=False)

class OfflineDownload(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    course_id = db.Column(db.Integer, db.ForeignKey('course.id', ondelete='CASCADE'), nullable=False)
    downloaded_at = db.Column(db.DateTime, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime)


class Conversation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    participant1_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    participant2_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    last_message = db.Column(db.String(500))
    last_message_time = db.Column(db.DateTime)

class Message(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    conversation_id = db.Column(db.Integer, db.ForeignKey('conversation.id'))
    sender_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    text = db.Column(db.String(1000))
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    file_url = db.Column(db.String(500))      # 🔥 ADD THIS
    file_type = db.Column(db.String(50))      # 🔥 ADD THIS (image/voice/file)
    file_name = db.Column(db.String(255))  
    # delivered | held | blocked | removed  (set by the moderation pipeline; NULL on old rows = delivered)
    moderation_status = db.Column(db.String(20), default='delivered')

# Optional: Booking model
class Booking(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    tutor_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    student_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    subject = db.Column(db.String(100))
    date = db.Column(db.String(20))
    time = db.Column(db.String(20))
    duration = db.Column(db.Integer)
    status = db.Column(db.String(20))
    notes = db.Column(db.String(500))
    # Booking workflow (booking.py). Old rows keep NULLs; start_at/end_at are naive UTC.
    reference = db.Column(db.String(20), unique=True)
    tutor_profile_id = db.Column(db.Integer, db.ForeignKey('tutor_profile.id', ondelete='SET NULL'))
    topic = db.Column(db.String(200))
    start_at = db.Column(db.DateTime, index=True)
    end_at = db.Column(db.DateTime)
    timezone = db.Column(db.String(64))
    mode = db.Column(db.String(20))
    requirements = db.Column(db.Text)
    status_reason = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow)
    cancelled_by = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='SET NULL'))
    match_score = db.Column(db.Float)
    student_rated_at = db.Column(db.DateTime)   # the student rated this completed lesson (one rating per lesson)
    # MOCK QR payment (mock_payment.py): a simulation, no real money. Chat opens when confirmed AND paid.
    payment_status = db.Column(db.String(20), default='unpaid')      # unpaid | paid
    payment_token = db.Column(db.String(64))                          # single-use QR token (unique index)
    payment_token_expires_at = db.Column(db.DateTime)
    paid_at = db.Column(db.DateTime)
    payment_method = db.Column(db.String(30))                         # mock_qr_scan | mock_paid_button
    payment_amount = db.Column(db.Float)
    payment_currency = db.Column(db.String(3))
    __table_args__ = (
        db.Index('ix_booking_tutor_status', 'tutor_id', 'status'),
        db.Index('ix_booking_student_status', 'student_id', 'status'),
        # DB-level double-booking backstop: one active booking per tutor start time
        db.Index('uq_booking_tutor_active_start', 'tutor_id', 'start_at', unique=True,
                 postgresql_where=db.text("status IN ('pending', 'confirmed')"),
                 sqlite_where=db.text("status IN ('pending', 'confirmed')")),
    )


class Assignment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    tutor_id = db.Column(db.Integer, db.ForeignKey('tutor_profile.id'), nullable=False)
    course_id = db.Column(db.Integer, db.ForeignKey('course.id', ondelete='CASCADE'), nullable=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    due_date = db.Column(db.DateTime, nullable=False)
    max_score = db.Column(db.Integer, default=100)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Relationships
    submissions = db.relationship('AssignmentSubmission', backref='assignment', cascade='all, delete-orphan')

class AssignmentSubmission(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    assignment_id = db.Column(db.Integer, db.ForeignKey('assignment.id', ondelete='CASCADE'), nullable=False)
    student_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    submitted_at = db.Column(db.DateTime, default=datetime.utcnow)
    status = db.Column(db.String(20), default='submitted')  # submitted, graded, late
    score = db.Column(db.Integer)
    grade = db.Column(db.String(5))  # A, B+, etc.
    feedback = db.Column(db.Text)
    comments = db.Column(db.Text)  # Student's submission comments
    files = db.Column(db.Text)  # JSON array of file paths
    rubric_scores = db.Column(db.Text)  # JSON array of rubric scores
    late_submission = db.Column(db.Boolean, default=False)
    
    # Relationships
    student = db.relationship('User', backref='assignment_submissions')


# ============================================================================
# TUTORING SESSION TIME-LIMIT MODEL & ENDPOINTS
# ============================================================================

class TutoringSession(db.Model):
    """Chat reopenings by a tutor after a booked session has ended (audit trail + access window).
    Chat access itself is decided by chat_access.py from the bookings (confirmed + paid, until
    booking.end_at). Rows without booking_id come from the old fixed 60-minute timer and are ignored."""
    id              = db.Column(db.Integer, primary_key=True)
    student_id      = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    tutor_user_id   = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    conversation_id = db.Column(db.Integer, db.ForeignKey('conversation.id'), nullable=True)
    booking_id      = db.Column(db.Integer, db.ForeignKey('booking.id', ondelete='SET NULL'), nullable=True, index=True)
    started_at      = db.Column(db.DateTime, default=datetime.utcnow)
    expires_at      = db.Column(db.DateTime, nullable=False)
    status          = db.Column(db.String(20), default='active')
    # status: 'reopened' for tutor reopenings ('active' / 'expired' only on legacy rows)
    reopened_at     = db.Column(db.DateTime, nullable=True)
    reopened_by     = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)


# Safety, moderation, admin, booking, notification and token models (ext_models.py)
M = ext_models.define(db)


# ── Chat access (booking-based) ───────────────────────────────────────────────
# The /api/sessions/* addresses and response shape are kept so both messaging screens keep working;
# the decision now comes from the bookings (chat_access.py) instead of a fixed timer started when a
# chat was opened. `id` in the response is the booking id.

def _session_pair(caller, data_or_args):
    """(student_id, tutor_id) for the caller and the other person named in the request, or an error."""
    if caller is None:
        return None, (jsonify({'error': 'User not found'}), 401)
    if caller.user_type == 'tutor':
        other = data_or_args.get('student_id')
        if not other:
            return None, (jsonify({'error': 'student_id is required'}), 400)
        try:
            return (int(other), caller.id), None
        except (TypeError, ValueError):
            return None, (jsonify({'error': 'student_id must be a number'}), 400)
    other = data_or_args.get('tutor_user_id')
    if not other:
        return None, (jsonify({'error': 'tutor_user_id is required'}), 400)
    try:
        return (caller.id, int(other)), None
    except (TypeError, ValueError):
        return None, (jsonify({'error': 'tutor_user_id must be a number'}), 400)


@app.route('/api/sessions/start', methods=['POST'])
@jwt_required()
def start_tutoring_session():
    """Called when a conversation opens. Returns the chat-access state for the pair (it no longer
    starts a timer). Body: {tutor_user_id} (student) or {student_id} (tutor)."""
    caller = User.query.get(int(get_jwt_identity()))
    pair, err = _session_pair(caller, request.get_json(silent=True) or {})
    if err:
        return err
    return jsonify(chat_access_service.payload(pair[0], pair[1], viewer_id=caller.id)), 200


@app.route('/api/sessions/status', methods=['GET'])
@jwt_required()
def get_session_status():
    """Poll the chat-access state. Query: tutor_user_id (student) or student_id (tutor)."""
    caller = User.query.get(int(get_jwt_identity()))
    pair, err = _session_pair(caller, request.args)
    if err:
        return err
    return jsonify({'session': chat_access_service.payload(pair[0], pair[1], viewer_id=caller.id)}), 200


@app.route('/api/sessions/<int:session_id>/reopen', methods=['POST'])
@jwt_required()
def reopen_tutoring_session(session_id):
    """Tutor-only: reopen the chat of an ended booking for one 30-minute follow-up (once per session).
    session_id is the booking id from the session payload. The student is notified."""
    caller = User.query.get(int(get_jwt_identity()))
    if not caller or caller.user_type != 'tutor':
        return jsonify({'error': 'Only tutors can reopen a conversation'}), 403
    b = Booking.query.get(session_id)
    if not b or b.tutor_id != caller.id:
        return jsonify({'error': 'Booking not found'}), 404
    body, msg, status = chat_access_service.reopen(caller, b.student_id)
    if msg:
        return jsonify({'error': msg}), status
    return jsonify(body), 200


@app.route('/api/sessions/<int:session_id>/close', methods=['POST'])
@jwt_required()
def close_tutoring_session(session_id):
    """Tutor-only: close the conversation after the session ended (also ends a follow-up early).
    The student then needs to book another session to chat. The student is notified."""
    caller = User.query.get(int(get_jwt_identity()))
    if not caller or caller.user_type != 'tutor':
        return jsonify({'error': 'Only tutors can close a conversation'}), 403
    b = Booking.query.get(session_id)
    if not b or b.tutor_id != caller.id:
        return jsonify({'error': 'Booking not found'}), 404
    body, msg, status = chat_access_service.close(caller, b.student_id)
    if msg:
        return jsonify({'error': msg}), status
    return jsonify(body), 200


@socketio.on('check_session_expired')
def handle_check_session_expired(data):
    """A client countdown reached zero: send both sides the current state (the server decides)."""
    uid = _socket_user_id()
    data = data or {}
    if uid is None:
        return
    b = Booking.query.get(data.get('sessionId')) if str(data.get('sessionId') or '').isdigit() else None
    if b and uid in (b.student_id, b.tutor_id):
        chat_access_service.push(b.student_id, b.tutor_id)


@app.route('/api/tutors/<int:tutor_id>/profile', methods=['GET'])
def get_public_tutor_profile(tutor_id):
    """Public tutor profile — used by TutorProfileViewer and AITutorMatcher"""
    try:
        tutor = TutorProfile.query.filter_by(user_id=tutor_id).first()
        if not tutor:
            # also try by profile id
            tutor = TutorProfile.query.get(tutor_id)
        if not tutor:
            return jsonify({'error': 'Tutor not found'}), 404

        user = User.query.get(tutor.user_id)
        if not user:
            return jsonify({'error': 'User not found'}), 404

        return jsonify({
            'tutor': {
                'id': tutor.id,
                'user_id': tutor.user_id,
                'name': user.full_name,
                'bio': tutor.bio or '',
                'expertise': json.loads(tutor.expertise or '[]'),
                'languages': json.loads(tutor.languages or '[]'),
                'availability': json.loads(tutor.availability or '{}'),
                'hourly_rate': tutor.hourly_rate,
                'rating': tutor.rating,
                'total_sessions': tutor.total_sessions or 0,
                'verified': tutor.verified,
                'teaching_style': getattr(tutor, 'teaching_style', 'adaptive') or 'adaptive',
                'years_experience': getattr(tutor, 'years_experience', ''),
                'education': getattr(tutor, 'education', ''),
                'certifications': getattr(tutor, 'certifications', ''),
                'specializations': getattr(tutor, 'specializations', ''),
                'teaching_philosophy': getattr(tutor, 'teaching_philosophy', ''),
                'min_session_length': getattr(tutor, 'min_session_length', '30'),
                'max_students': getattr(tutor, 'max_students', ''),
                'preferred_age_groups': json.loads(
                    getattr(tutor, 'preferred_age_groups', '[]') or '[]'
                ),
                'gender': getattr(user, 'gender', ''),
                'support_needs': _safe_json(tutor.support_needs, []),
                **_matching_fields(tutor),
            }
        }), 200
    except Exception as e:
        print(f"[TUTOR PROFILE] Error: {e}")
        return jsonify({'error': 'Failed to fetch tutor profile'}), 500


# Add debug endpoint to check online users
@app.route('/api/socket/online-users', methods=['GET'])
@debug_only
def get_online_users():
    """Check which users are currently online"""
    return jsonify({
        'online_users': list(active_connections.keys()),
        'total': len(active_connections),
        'connections': {str(k): v for k, v in active_connections.items()}
    }), 200


def _socket_user_id():
    """User id authenticated for this socket at connect time (JWT, or legacy userId while
    SOCKET_REQUIRE_JWT=false). Client-supplied sender ids are never trusted."""
    return call_system.user_for_sid(request.sid)


@socketio.on('send_message')
def handle_send_message_with_notification(data):
    """Send a chat message: authenticate the sender, enforce blocks / restrictions / rate
    limits, run multilingual moderation, then deliver, warn, or hold for review."""
    data = data or {}
    client_msg_id = data.get('messageId')

    def fail(code, message):
        emit('message_error', {'error': code, 'message': message, 'messageId': client_msg_id}, room=request.sid)

    try:
        sender_id = _socket_user_id()
        if sender_id is None:
            return fail('not_authenticated', 'Please sign in again.')
        if data.get('sender_id') is not None and str(data.get('sender_id')) != str(sender_id):
            return fail('sender_mismatch', 'You can only send messages as yourself.')
        try:
            receiver_id = int(data.get('receiver_id'))
        except (TypeError, ValueError):
            return fail('invalid_recipient', 'Unknown recipient.')
        text = (data.get('text') or '').strip()
        if len(text) > 1000:
            return fail('too_long', 'Messages are limited to 1000 characters.')
        file_url, file_type, file_name = data.get('file_url'), data.get('file_type'), data.get('file_name')
        if not text and not file_url:
            return fail('empty', 'Message is empty.')
        if not security.socket_message_limiter.allow(sender_id):
            return fail('rate_limited', 'You are sending messages too quickly. Please wait a moment.')

        ok, code = safety_service.messaging_check(sender_id, receiver_id)
        if not ok:
            emit('message_blocked', {'messageId': client_msg_id, 'reason': code,
                                     'message': safety_service.user_messages.get(code, 'Message not sent.')}, room=request.sid)
            return
        # Booking-based access: confirmed + paid, until the session ends (or a tutor reopening)
        ok, code, note = chat_access_service.check_send(sender_id, receiver_id)
        if not ok:
            emit('message_blocked', {'messageId': client_msg_id, 'reason': code, 'message': note, 'chat_locked': True},
                 room=request.sid)
            return

        sender, receiver = User.query.get(sender_id), User.query.get(receiver_id)
        conversation = safety_service.conversation_between(sender_id, receiver_id)
        verdict = safety_service.moderate_outgoing(sender, receiver, text, conversation.id if conversation else None)
        deliver = verdict.decision in ('allow', 'flag', 'warn')
        now = datetime.utcnow()

        if not conversation:
            conversation = Conversation(participant1_id=sender_id, participant2_id=receiver_id)
            db.session.add(conversation)
            db.session.flush()
        if deliver:
            conversation.last_message = (text or 'Sent a file')[:500]
            conversation.last_message_time = now

        message = Message(
            conversation_id=conversation.id, sender_id=sender_id, text=text or None, timestamp=now,
            file_url=file_url, file_type=file_type, file_name=file_name,
            moderation_status='delivered' if deliver else 'blocked',
        )
        db.session.add(message)
        db.session.commit()

        restricted = False
        if text:
            _result, _report, restricted = safety_service.record_moderation(message, conversation, sender, receiver, verdict)

        if not deliver:
            emit('message_blocked', {'messageId': client_msg_id, 'dbMessageId': message.id, 'reason': 'moderation',
                                     'message': safety_service.user_messages['held'], 'restricted': restricted},
                 room=request.sid)
            if restricted:
                emit('messaging_restricted', {'message': safety_service.user_messages['restricted']}, room=request.sid)
            return

        room = f"conversation:{sender_id}:{receiver_id}"
        message_data = {
            'id': message.id,
            'conversationId': data.get('conversationId') or room,
            'conversation_db_id': conversation.id,
            'sender_id': sender_id,
            'receiver_id': receiver_id,
            'text': text,
            'timestamp': now.isoformat() + 'Z',
            'status': 'delivered',
            'file_url': file_url,
            'file_type': file_type,
            'file_name': file_name,
        }
        emit('receive_message', message_data, room=room)

        call_system.notify_new_message(
            sender_id=sender_id,
            receiver_id=receiver_id,
            message_text=text or 'Sent a file',
            conversation_id=conversation.id
        )

        emit('message_delivered', {
            'messageId': client_msg_id,
            'dbMessageId': message.id,
            'status': 'delivered'
        }, room=request.sid)
        if verdict.decision == 'warn':
            emit('message_warning', {'messageId': client_msg_id, 'dbMessageId': message.id,
                                     'message': safety_service.user_messages['warn']}, room=request.sid)

    except Exception as e:
        print(f"❌ [MESSAGE] Error: {e}")
        import traceback
        traceback.print_exc()
        db.session.rollback()
        fail('server_error', 'Message could not be sent. Please try again.')


@socketio.on('leave_conversation')
def handle_leave_conversation(data):
    """Leave a conversation room"""
    data = data or {}
    uid = _socket_user_id()
    partner_id = data.get('partnerId')
    if uid is None:
        return
    for room in (data.get('conversationId'), f"conversation:{uid}:{partner_id}", f"conversation:{partner_id}:{uid}"):
        if room:
            leave_room(room)
    if uid in user_rooms and data.get('conversationId') in user_rooms[uid]:
        user_rooms[uid].remove(data.get('conversationId'))


@socketio.on('join_conversation')
def handle_join_conversation(data):
    """Join the rooms for a conversation with `partnerId`. Room names are derived from the
    authenticated socket user, so a client cannot join (and read) someone else's chat."""
    data = data or {}
    uid = _socket_user_id()
    try:
        partner_id = int(data.get('partnerId'))
    except (TypeError, ValueError):
        partner_id = None
    if uid is None or partner_id is None:
        emit('join_error', {'error': 'not_allowed'}, room=request.sid)
        return
    if data.get('userId') is not None and str(data.get('userId')) != str(uid):
        emit('join_error', {'error': 'not_allowed'}, room=request.sid)
        return
    rooms = {f"conversation:{uid}:{partner_id}", f"conversation:{partner_id}:{uid}"}
    for room in rooms:
        join_room(room)
    key = data.get('conversationId')
    user_rooms.setdefault(uid, [])
    if key in rooms and key not in user_rooms[uid]:
        user_rooms[uid].append(key)
    emit('joined_conversation', {'conversationId': key, 'userId': uid}, room=request.sid)


@socketio.on('typing')
def handle_typing(data):
    """Handle typing indicators"""
    conversation_id = data.get('conversationId')
    user_id = data.get('userId')
    
    if conversation_id and user_id:
        # Broadcast to everyone in the room except sender
        emit('user_typing', {
            'userId': user_id,
            'conversationId': conversation_id
        }, room=conversation_id, include_self=False)


@socketio.on('stop_typing')
def handle_stop_typing(data):
    """Handle stop typing"""
    conversation_id = data.get('conversationId')
    user_id = data.get('userId')
    
    if conversation_id and user_id:
        emit('user_stopped_typing', {
            'userId': user_id,
            'conversationId': conversation_id
        }, room=conversation_id, include_self=False)


@socketio.on('mark_as_read')
def handle_mark_as_read(data):
    """Mark messages as read"""
    conversation_id = data.get('conversationId')
    user_id = data.get('userId')
    message_ids = data.get('messageIds', [])
    
    print(f"✓ [SOCKET] User {user_id} read messages in {conversation_id}")
    
    # Notify sender that messages were read
    emit('messages_read', {
        'conversationId': conversation_id,
        'userId': user_id,
        'messageIds': message_ids
    }, room=conversation_id, include_self=False)

@app.route('/api/video/test', methods=['POST', 'GET'])
@debug_only
def test_video_endpoint():
    """Test video endpoint - no JWT required"""
    try:
        print("\n" + "🧪"*35)
        print("🧪 VIDEO TEST ENDPOINT HIT")
        print("🧪"*35)
        
        if request.method == 'POST':
            data = request.get_json()
            print(f"📦 Received data: {data}")
        
        # Test imports
        try:
            import uuid
            test_uuid = str(uuid.uuid4())
            print(f"✅ uuid works: {test_uuid}")
        except Exception as e:
            print(f"❌ uuid failed: {e}")
            return jsonify({'error': 'uuid import failed', 'details': str(e)}), 500
        
        try:
            import urllib.parse
            test_encode = urllib.parse.quote("Test User")
            print(f"✅ urllib.parse works: {test_encode}")
        except Exception as e:
            print(f"❌ urllib.parse failed: {e}")
            return jsonify({'error': 'urllib.parse import failed', 'details': str(e)}), 500
        
        # Test URL generation
        meeting_id = str(uuid.uuid4())
        room_name = f"educonnect-test-{meeting_id}"
        jitsi_domain = 'meet.jit.si'
        
        test_url = f"https://{jitsi_domain}/{room_name}?displayName={urllib.parse.quote('Test User')}"
        
        print(f"✅ Test URL generated: {test_url}")
        print("🧪"*35 + "\n")
        
        return jsonify({
            'success': True,
            'message': 'Video endpoint test successful',
            'test_url': test_url,
            'meeting_id': meeting_id,
            'imports': {
                'uuid': 'OK',
                'urllib.parse': 'OK'
            }
        }), 200
        
    except Exception as e:
        print(f"\n❌ VIDEO TEST ERROR:")
        print(f"❌ {str(e)}")
        import traceback
        traceback.print_exc()
        print("🧪"*35 + "\n")
        
        return jsonify({
            'success': False,
            'error': str(e),
            'traceback': traceback.format_exc()
        }), 500


@app.route('/api/video/create-daily-room', methods=['POST'])
@jwt_required()
def create_daily_room():
    """Create Daily.co room"""
    try:
        data = request.get_json()
        
        # Create room via Daily API
        response = requests.post(
            'https://api.daily.co/v1/rooms',
            headers={
                'Content-Type': 'application/json',
                'Authorization': f'Bearer {DAILY_API_KEY}'
            },
            json={
                'properties': {
                    'max_participants': data.get('maxParticipants', 15),
                    'enable_screenshare': True,
                    'enable_chat': True,
                    'enable_knocking': False,
                    'start_video_off': False,
                    'start_audio_off': False
                }
            }
        )
        
        if response.status_code != 200:
            raise Exception('Failed to create Daily room')
        
        room_data = response.json()
        
        return jsonify({
            'success': True,
            'roomUrl': room_data['url'],
            'roomName': room_data['name']
        }), 200
        
    except Exception as e:
        print(f'❌ [DAILY] Error: {e}')
        return jsonify({'error': str(e)}), 500
@app.route('/api/health', methods=['GET'])
def health_check():
    """Basic health check - NO AUTH REQUIRED"""
    return jsonify({
        'status': 'online',
        'message': 'Server is running',
        'routes_loaded': True
    }), 200


@app.route('/api/debug/routes', methods=['GET'])
@debug_only
def list_all_routes():
    """List all registered Flask routes"""
    routes = []
    for rule in app.url_map.iter_rules():
        routes.append({
            'endpoint': rule.endpoint,
            'methods': list(rule.methods),
            'path': str(rule)
        })
    
    # Sort by path
    routes.sort(key=lambda x: x['path'])
    
    return jsonify({
        'total_routes': len(routes),
        'routes': routes
    }), 200


def generate_jitsi_jwt(room_name, user_name, user_email, moderator=False):
    """
    Generate JWT token for Jitsi authentication
    Note: For production, you should use a proper JWT library and your own Jitsi server
    """
    import jwt as pyjwt
    from datetime import datetime, timedelta
    
    # Your Jitsi app credentials (get these from your Jitsi server config)
    # For meet.jit.si, JWT is optional. For self-hosted, you need to configure this.
    APP_ID = os.getenv('JITSI_APP_ID', 'educonnect')
    APP_SECRET = os.getenv('JITSI_APP_SECRET', 'your-secret-key')
    
    # JWT payload
    payload = {
        'context': {
            'user': {
                'name': user_name,
                'email': user_email,
                'moderator': moderator
            }
        },
        'aud': APP_ID,
        'iss': APP_ID,
        'sub': 'meet.jit.si',  # or your Jitsi domain
        'room': room_name,
        'exp': datetime.utcnow() + timedelta(hours=2),  # Token expires in 2 hours
        'nbf': datetime.utcnow() - timedelta(minutes=5)
    }
    
    # Generate JWT
    token = pyjwt.encode(payload, APP_SECRET, algorithm='HS256')
    
    return token
# ============================================================================
# HEALTH CHECK FOR SOCKET.IO
# ============================================================================

@app.route('/api/socket/status', methods=['GET'])
@debug_only
def socket_status():
    """Check Socket.IO server status"""
    return jsonify({
        'status': 'online',
        'active_connections': len(active_connections),
        'online_users': list(active_connections.keys()),
        'user_rooms': {str(k): v for k, v in user_rooms.items()},
        'protocol': 'Socket.IO'
    }), 200

# -------------------- ROUTES --------------------
@app.route('/api/student/profile', methods=['PUT'])
@jwt_required()
def update_student_profile_enhanced():
    """Update enhanced student profile"""
    print("\n📝 [PROFILE UPDATE] Updating student profile")
    
    user_id_str = get_jwt_identity()
    user_id = int(user_id_str)
    user = User.query.get(user_id)
    
    if not user or user.user_type != 'student':
        return jsonify({'error': 'Not authorized'}), 403
    
    data = request.get_json(silent=True) or {}

    def _int(v, default):
        try:
            return int(v)
        except (TypeError, ValueError):
            return default
    
    profile = user.student_profile
    if not profile:
        profile = StudentProfile(user_id=user.id)
        db.session.add(profile)
        db.session.flush()
    
    # Update all fields
    if 'learning_style' in data:
        profile.learning_style = data['learning_style']
    if 'preferred_subjects' in data:
        profile.preferred_subjects = json.dumps(data['preferred_subjects'])
    if 'skill_level' in data:
        profile.skill_level = data['skill_level']
    if 'learning_goals' in data:
        profile.learning_goals = data['learning_goals']
    if 'available_time' in data:
        profile.available_time = data['available_time']
    if 'preferred_languages' in data:
        profile.preferred_languages = json.dumps(data['preferred_languages'])
    
    # Skills
    if 'math_score' in data:
        profile.math_score = _int(data['math_score'], profile.math_score or 5)
    if 'science_score' in data:
        profile.science_score = _int(data['science_score'], profile.science_score or 5)
    if 'language_score' in data:
        profile.language_score = _int(data['language_score'], profile.language_score or 5)
    if 'tech_score' in data:
        profile.tech_score = _int(data['tech_score'], profile.tech_score or 5)
    if 'motivation_level' in data:
        profile.motivation_level = _int(data['motivation_level'], profile.motivation_level or 7)
    
    # Additional fields (add these columns to StudentProfile model)
    if 'bio' in data:
        profile.bio = data['bio']
    if 'weekly_study_hours' in data:
        profile.weekly_study_hours = data['weekly_study_hours']
    if 'preferred_session_length' in data:
        profile.preferred_session_length = data['preferred_session_length']
    if 'college' in data:
        profile.college = data['college']
    if 'grade' in data:
        profile.grade = data['grade']
    if 'learning_pace' in data:
        profile.learning_pace = data['learning_pace']
    if 'tutor_gender_preference' in data:
        profile.tutor_gender_preference = data['tutor_gender_preference']
    if 'selected_goals' in data:
        profile.selected_goals = json.dumps(data['selected_goals'])
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        print(f"❌ [PROFILE UPDATE ERROR] {e}")
        return jsonify({'error': f'Failed to save profile: {e}'}), 500
    
    print("✅ [PROFILE UPDATE] Profile updated successfully")
    
    return jsonify({'message': 'Profile updated successfully'}), 200

@app.route('/api/auth/register', methods=['POST', 'OPTIONS'])
def register_with_verification():
    """Fixed registration endpoint"""
    
    if request.method == 'OPTIONS':
        return '', 200
    
    try:
        data = request.json
        
        print(f"\n{'='*70}")
        print(f"[REGISTER] Registration attempt")
        print(f"[REGISTER] Email: {data.get('email')}")
        print(f"[REGISTER] Name: {data.get('name')}")
        print(f"[REGISTER] Role: {data.get('role')}")
        print(f"{'='*70}")
        
        # Validate input
        if not data.get('email') or not data.get('password') or not data.get('name'):
            print("[REGISTER] Missing required fields")
            return jsonify({'error': 'Missing required fields'}), 400
        
        # Check if user exists
        existing_user = User.query.filter_by(email=data['email']).first()
        if existing_user:
            print(f"[REGISTER] User already exists: {data['email']}")
            return jsonify({'error': 'User already exists'}), 400
        
        # Validate password strength
        password = data['password']
        if len(password) < 8:
            print("[REGISTER] Password too short")
            return jsonify({'error': 'Password must be at least 8 characters'}), 400
        
        # Create new user
        hashed_password = bcrypt.generate_password_hash(password).decode('utf-8')
        
        new_user = User(
            email=data['email'],
            password_hash=hashed_password,
            full_name=data['name'],
            # Only student/tutor can self-register. The administrator is identified by ADMIN_EMAILS.
            user_type=data.get('role') if data.get('role') in ('student', 'tutor') else 'student',
            email_verified=True,  # Auto-verify for now
            failed_login_attempts=0
        )
        
        db.session.add(new_user)
        db.session.flush()  # Get the user ID before committing
        
        print(f"[REGISTER] User created with ID: {new_user.id}")
        
        # Create profile based on user type
        if new_user.user_type == 'tutor':
            print("[REGISTER] Creating tutor profile")
            tutor_profile = TutorProfile(
                user_id=new_user.id,
                expertise=json.dumps([]),
                languages=json.dumps(['English']),
                availability=json.dumps({}),
                verified=False
            )
            db.session.add(tutor_profile)
        elif new_user.user_type == 'student':
            print("[REGISTER] Creating student profile")
            student_profile = StudentProfile(
                user_id=new_user.id,
                survey_completed=False
            )
            db.session.add(student_profile)
        
        # ✅ COMMIT BEFORE trying to send email
        db.session.commit()
        
        print(f"✅ [REGISTER] User {new_user.id} registered successfully")
        
        # Try to send verification email (but don't fail if it doesn't work)
        email_sent = False
        try:
            token = serializer.dumps(new_user.email, salt=app.config['SECURITY_PASSWORD_SALT'])
            frontend_url = os.getenv('FRONTEND_URL', 'http://localhost:3000')
            verification_url = f"{frontend_url}/verify-email?token={token}"
            
            # Try to send email (you'd need to implement send_verification_email)
            # email_sent = send_verification_email(new_user.email, verification_url)
            print(f"[REGISTER] Verification URL: {verification_url}")
        except Exception as email_error:
            print(f"⚠️ [REGISTER] Email sending failed (non-critical): {email_error}")
        
        print(f"{'='*70}\n")
        
        return jsonify({
            'message': 'Registration successful! You can now log in.',
            'email': new_user.email,
            'user_id': new_user.id,
            'email_sent': email_sent
        }), 201
        
    except Exception as e:
        db.session.rollback()
        print(f"\n❌ [REGISTER ERROR] Exception: {str(e)}")
        import traceback
        print(traceback.format_exc())
        print(f"{'='*70}\n")
        return jsonify({'error': 'Registration failed', 'details': str(e)}), 500
    
    
def generate_verification_token(email):
    """Generate email verification token"""
    return serializer.dumps(email, salt=app.config['SECURITY_PASSWORD_SALT'])
"""
 @app.route('/api/auth/verify-email', methods=['GET'])
def verify_email():
    
    try:
        token = request.args.get('token')
        
        if not token:
            return jsonify({'error': 'Verification token is required'}), 400
        
        # Verify token (1 hour expiration)
        email = verify_token(token, expiration=3600)
        
        if not email:
            return jsonify({'error': 'Invalid or expired verification link'}), 400
        
        # Find user
        user = User.query.filter_by(email=email).first()
        
        if not user:
            return jsonify({'error': 'User not found'}), 404
        
        if user.email_verified:
            return jsonify({'message': 'Email already verified'}), 200
        
        # Mark as verified
        user.email_verified = True
        db.session.commit()
        
        print(f"✅ [VERIFY] Email verified for user {user.id}")
        
        return jsonify({
            'message': 'Email verified successfully! You can now log in.',
            'email': user.email
        }), 200
        
    except Exception as e:
        print(f"[VERIFY ERROR] {str(e)}")
        return jsonify({'error': 'Verification failed'}), 500


@app.route('/api/auth/resend-verification', methods=['POST'])
def resend_verification():
    
    try:
        data = request.json
        email = data.get('email')
        
        if not email:
            return jsonify({'error': 'Email is required'}), 400
        
        user = User.query.filter_by(email=email).first()
        
        if not user:
            return jsonify({'error': 'User not found'}), 404
        
        if user.email_verified:
            return jsonify({'message': 'Email already verified'}), 200
        
        # Generate new token
        token = generate_verification_token(user.email)
        verification_url = f"{request.host_url}verify-email?token={token}"
        
        # Send email
        email_sent = send_verification_email(user.email, verification_url)
        
        if email_sent:
            return jsonify({'message': 'Verification email sent successfully'}), 200
        else:
            return jsonify({'error': 'Failed to send email'}), 500
            
    except Exception as e:
        print(f"[RESEND ERROR] {str(e)}")
        return jsonify({'error': 'Failed to resend verification'}), 500

"""

# Add this new endpoint around line 1500 (after other message endpoints)

# Add this near the top of your app.py, after app initialization

# Configure static file serving for attachments
@app.route('/uploads/<path:filename>', methods=['GET'])
def serve_uploaded_file(filename):
    """Serve uploaded files directly"""
    try:
        # Construct the full path
        upload_folder = app.config['UPLOAD_FOLDER']
        file_path = os.path.join(upload_folder, filename)
        
        # Check if file exists
        if not os.path.exists(file_path):
            print(f"❌ File not found: {file_path}")
            return jsonify({'error': 'File not found'}), 404
        
        # Serve the file
        return send_file(file_path)
    except Exception as e:
        print(f"❌ Error serving file: {e}")
        return jsonify({'error': 'Failed to serve file'}), 500


# Update the upload endpoint (around line 1500)

@app.route('/api/messages/upload', methods=['POST'])
@jwt_required()
def upload_message_attachment():
    """Upload file attachment to Cloudinary"""
    try:
        if 'file' not in request.files:
            return jsonify({'error': 'No file provided'}), 400
        
        file = request.files['file']
        conversation_id = request.form.get('conversation_id')
        # Attachments follow the same booking-based chat access as messages
        uid = int(get_jwt_identity())
        conv = Conversation.query.get(int(conversation_id)) if str(conversation_id or '').isdigit() else None
        if conv is not None:
            if uid not in (conv.participant1_id, conv.participant2_id):
                return jsonify({'error': 'Conversation not found'}), 404
            partner = conv.participant2_id if conv.participant1_id == uid else conv.participant1_id
            ok, code, note = chat_access_service.check_send(uid, partner)
            if not ok:
                return jsonify({'error': code, 'message': note}), 403
        
        if file.filename == '':
            return jsonify({'error': 'No file selected'}), 400
        
        # Validate file size (10MB max)
        file.seek(0, os.SEEK_END)
        file_size = file.tell()
        file.seek(0)
        
        if file_size > 10 * 1024 * 1024:
            return jsonify({'error': 'File too large (max 10MB)'}), 400
        
        print(f"[UPLOAD] 📤 Uploading to Cloudinary: {file.filename}")
        
        # Determine resource type
        is_video = file.mimetype.startswith('video/')
        is_audio = file.mimetype.startswith('audio/')
        resource_type = 'video' if (is_video or is_audio) else 'image'
        
        # Upload to Cloudinary
        upload_result = cloudinary.uploader.upload(
            file,
            resource_type=resource_type,
            folder='chat-attachments',
            public_id=f"{conversation_id}_{datetime.utcnow().timestamp()}_{secure_filename(file.filename)}"
        )
        
        file_url = upload_result['secure_url']
        
        print(f"[UPLOAD] ✅ Uploaded to Cloudinary: {file_url}")
        
        # Determine file type
        file_type = 'image' if file.mimetype.startswith('image/') else \
                   'voice' if file.mimetype.startswith('audio/') else 'file'
        
        return jsonify({
            'file_url': file_url,
            'file_name': file.filename,
            'file_size': file_size,
            'file_type': file_type
        }), 200
        
    except Exception as e:
        print(f"[UPLOAD ERROR] ❌ {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': 'Upload failed', 'details': str(e)}), 500

# Update the serve_attachment endpoint (replace existing one)
@app.route('/api/attachments/<filename>', methods=['GET'])
def serve_attachment(filename):
    """Serve uploaded attachment (alternative endpoint)"""
    try:
        attachments_dir = os.path.join(app.config['UPLOAD_FOLDER'], 'attachments')
        file_path = os.path.join(attachments_dir, filename)
        
        if not os.path.exists(file_path):
            return jsonify({'error': 'File not found'}), 404
            
        return send_file(file_path)
    except Exception as e:
        print(f"❌ Error serving attachment: {e}")
        return jsonify({'error': 'File not found'}), 404


@app.route('/api/auth/login', methods=['POST', 'OPTIONS'])
def login():
    """Fixed login endpoint"""
    
    if request.method == 'OPTIONS':
        return '', 200
    
    try:
        data = request.json
        
        print(f"\n{'='*70}")
        print(f"[LOGIN] Login attempt")
        print(f"[LOGIN] Email: {data.get('email')}")
        print(f"{'='*70}")
        
        # Validate input
        if not data or not data.get('email') or not data.get('password'):
            print("[LOGIN] Missing email or password")
            return jsonify({'error': 'Email and password are required'}), 400
        
        # Find user
        user = User.query.filter_by(email=data['email']).first()
        
        if not user:
            print("[LOGIN] User not found")
            return jsonify({'error': 'Invalid credentials'}), 401
        
        print(f"[LOGIN] User found: {user.id}")
        
        # Check password
        if not bcrypt.check_password_hash(user.password_hash, data['password']):
            print("[LOGIN] Invalid password")
            return jsonify({'error': 'Invalid credentials'}), 401
        
        print(f"[LOGIN] Password correct")
        
        # TEMPORARILY SKIP EMAIL VERIFICATION CHECK FOR TESTING
        # Comment this out if you want to enforce email verification
        # if not user.email_verified:
        #     print(f"[LOGIN] Email not verified")
        #     return jsonify({
        #         'error': 'Please verify your email before logging in',
        #         'email_verified': False
        #     }), 403
        
        if security.is_suspended(user.id):
            return jsonify({'error': 'account_suspended',
                            'message': 'This account is suspended. Contact support.'}), 403

        # Short-lived access token (role claim, iss/aud) + rotating refresh token stored hashed
        access_token, refresh_token = security.issue_tokens(user)
        
        print(f"[LOGIN] Token generated")
        
        # Build user data
        user_data = {
            'id': user.id,
            'email': user.email,
            'user_type': user.user_type,
            'full_name': user.full_name,
            'email_verified': user.email_verified,
            'role': security.role_of(user),
            'is_admin': security.is_admin_user(user),
        }
        
        # Handle tutor profile
        if user.user_type == 'tutor':
            db.session.expire_all()
            tutor_profile = TutorProfile.query.filter_by(user_id=user.id).first()
            
            if tutor_profile:
                is_complete = tutor_profile.verified in [True, 1]
                user_data['tutor_profile_id'] = tutor_profile.id
                user_data['profile_complete'] = is_complete
                print(f"[LOGIN] Tutor profile found: {tutor_profile.id}, complete: {is_complete}")
            else:
                user_data['tutor_profile_id'] = None
                user_data['profile_complete'] = False
                print(f"[LOGIN] No tutor profile found")
        else:
            user_data['profile_complete'] = True
        
        print(f"[LOGIN] ✅ Login successful for user {user.id}")
        print(f"{'='*70}\n")
        
        return jsonify({
            'token': access_token,
            'access_token': access_token,
            'refresh_token': refresh_token,
            'expires_in': int(app.config['JWT_ACCESS_TOKEN_EXPIRES'].total_seconds()),
            'user': user_data,
            'message': 'Login successful'
        }), 200
        
    except Exception as e:
        print(f"\n❌ [LOGIN ERROR] Exception: {str(e)}")
        import traceback
        print(traceback.format_exc())
        print(f"{'='*70}\n")
        return jsonify({'error': 'Login failed'}), 500

@app.route('/api/auth/logout', methods=['POST'])
@jwt_required()
def secure_logout():
    """Secure logout endpoint"""
    try:
        user_id_str = get_jwt_identity()
        user_id = int(user_id_str)
        # Revoke this access token (blocklist by jti) and the refresh token the app sends.
        security.revoke_current_access_token()
        refresh = (request.get_json(silent=True) or {}).get('refresh_token')
        if refresh:
            security.revoke_refresh_token(refresh, user_id)
        if (request.get_json(silent=True) or {}).get('all_devices') is True:
            security.revoke_all_for_user(user_id)
        
        print(f"✅ [LOGOUT] User {user_id} logged out successfully")
        
        return jsonify({
            'message': 'Logout successful',
            'user_id': user_id
        }), 200
        
    except Exception as e:
        print(f"[LOGOUT ERROR] {str(e)}")
        return jsonify({'error': 'Logout failed'}), 500


@app.route('/api/auth/refresh', methods=['POST'], endpoint='auth_refresh')
def auth_refresh():
    """Rotate a refresh token: returns a new access token and a new refresh token."""
    data = request.get_json(silent=True) or {}
    try:
        user, access, refresh = security.rotate_refresh_token(data.get('refresh_token'))
    except ValueError as e:
        code = str(e)
        status = 403 if code == 'account_suspended' else 401
        return jsonify({'error': code}), status
    return jsonify({'token': access, 'access_token': access, 'refresh_token': refresh,
                    'expires_in': int(app.config['JWT_ACCESS_TOKEN_EXPIRES'].total_seconds()),
                    'user': {'id': user.id, 'role': security.role_of(user), 'is_admin': security.is_admin_user(user)}}), 200


def verify_token(token, expiration=3600):
    """Return the email inside a signed token, or None if invalid/expired."""
    try:
        return serializer.loads(token, salt=app.config['SECURITY_PASSWORD_SALT'], max_age=expiration)
    except (SignatureExpired, BadSignature):
        return None


def send_password_reset_email(to_email, reset_url):
    try:
        EmailMessage(
            subject='Reset your EduConnect password',
            body=f'Use this link within one hour to reset your password:\n{reset_url}\n\n'
                 'If you did not request this, ignore this email.',
            to=[to_email],
        ).send()
        return True
    except Exception as e:
        print(f'[MAIL] Could not send reset email: {type(e).__name__}')
        return False


@app.route('/api/auth/forgot-password', methods=['POST'])
def forgot_password():
    """Request password reset"""
    try:
        data = request.json
        email = data.get('email')
        
        if not email:
            return jsonify({'error': 'Email is required'}), 400
        
        user = User.query.filter_by(email=email).first()
        
        # Always return success to prevent email enumeration
        if not user:
            return jsonify({
                'message': 'If an account exists with this email, you will receive password reset instructions.'
            }), 200
        
        # Generate reset token
        token = generate_verification_token(user.email)
        
        # Store token in database (optional, for tracking)
        user.reset_password_token = token
        user.reset_password_expires = datetime.utcnow() + timedelta(hours=1)
        db.session.commit()
        
        # Create reset URL
        reset_url = f"{os.getenv('FRONTEND_URL', request.host_url.rstrip('/'))}/reset-password?token={token}"
        
        # Send email
        email_sent = send_password_reset_email(user.email, reset_url)
        
        return jsonify({
            'message': 'If an account exists with this email, you will receive password reset instructions.',
            'email_sent': email_sent
        }), 200
        
    except Exception as e:
        print(f"[FORGOT PASSWORD ERROR] {str(e)}")
        return jsonify({'error': 'Failed to process request'}), 500


@app.route('/api/auth/reset-password', methods=['POST'])
def reset_password():
    """Reset password with token"""
    try:
        data = request.json
        token = data.get('token')
        new_password = data.get('password')
        
        if not token or not new_password:
            return jsonify({'error': 'Token and new password are required'}), 400
        
        # Validate password strength
        if len(new_password) < 8:
            return jsonify({'error': 'Password must be at least 8 characters'}), 400
        
        # Verify token
        email = verify_token(token, expiration=3600)
        
        if not email:
            return jsonify({'error': 'Invalid or expired reset link'}), 400
        
        # Find user
        user = User.query.filter_by(email=email).first()
        
        if not user:
            return jsonify({'error': 'User not found'}), 404
        
        # Update password
        user.password_hash = bcrypt.generate_password_hash(new_password).decode('utf-8')
        user.reset_password_token = None
        user.reset_password_expires = None
        user.failed_login_attempts = 0  # Reset failed attempts
        user.account_locked_until = None  # Unlock if locked
        
        db.session.commit()
        
        security.revoke_all_for_user(user.id)
        print(f"✅ [PASSWORD RESET] Password reset for user {user.id}")
        
        return jsonify({
            'message': 'Password reset successfully. You can now log in with your new password.'
        }), 200
        
    except Exception as e:
        db.session.rollback()
        print(f"[RESET PASSWORD ERROR] {str(e)}")
        return jsonify({'error': 'Failed to reset password'}), 500


@app.route('/api/auth/change-password', methods=['POST'])
@jwt_required()  # or your auth decorator
def change_password():
    data = request.get_json(silent=True) or {}
    current_password = data.get('currentPassword') or data.get('current_password')
    new_password = data.get('newPassword') or data.get('new_password')

    if not current_password or not new_password:
        return jsonify({'error': 'Missing password fields'}), 400
    if len(new_password) < 8:
        return jsonify({'error': 'Password must be at least 8 characters'}), 400

    user = User.query.get(int(get_jwt_identity()))
    if not user:
        return jsonify({'error': 'User not found'}), 404

    if not check_password_hash(user.password_hash, current_password):
        return jsonify({'error': 'Current password is incorrect'}), 400
    user.password_hash = bcrypt.generate_password_hash(new_password).decode('utf-8')
    db.session.commit()
    # Sign out other devices: their refresh tokens stop working.
    security.revoke_all_for_user(user.id)
    return jsonify({'message': 'Password changed successfully'}), 200


def _delete_user_related_data(user):
    """
    Remove every row that references this user, children before parents.
    Does not commit; the caller commits together with the user delete.
    """
    from sqlalchemy import or_, false, text, inspect as sa_inspect
    uid = user.id

    # Conversations this user is in, and everything hanging off them
    conv_ids = [c.id for c in Conversation.query.filter(
        or_(Conversation.participant1_id == uid, Conversation.participant2_id == uid)
    ).all()]
    if conv_ids:
        Message.query.filter(Message.conversation_id.in_(conv_ids)).delete(synchronize_session=False)
        TutoringSession.query.filter(TutoringSession.conversation_id.in_(conv_ids)).delete(synchronize_session=False)
    Message.query.filter(Message.sender_id == uid).delete(synchronize_session=False)

    TutoringSession.query.filter(
        or_(TutoringSession.student_id == uid, TutoringSession.tutor_user_id == uid)
    ).delete(synchronize_session=False)
    TutoringSession.query.filter(TutoringSession.reopened_by == uid).update(
        {'reopened_by': None}, synchronize_session=False)

    if conv_ids:
        Conversation.query.filter(Conversation.id.in_(conv_ids)).delete(synchronize_session=False)

    # Call history (model lives in call_system.py)
    if sa_inspect(db.engine).has_table('call_session'):
        db.session.execute(
            text('DELETE FROM call_session WHERE caller_id = :uid OR callee_id = :uid'), {'uid': uid})

    Booking.query.filter(or_(Booking.student_id == uid, Booking.tutor_id == uid)).delete(synchronize_session=False)
    FCMToken.query.filter_by(user_id=uid).delete(synchronize_session=False)
    OfflineDownload.query.filter_by(user_id=uid).delete(synchronize_session=False)
    AssignmentSubmission.query.filter_by(student_id=uid).delete(synchronize_session=False)
    Enrollment.query.filter_by(student_id=uid).delete(synchronize_session=False)

    # Tutor: their courses, and everything other users have attached to them
    tutor = user.tutor_profile
    if tutor:
        course_ids = [c.id for c in Course.query.filter_by(tutor_id=tutor.id).all()]
        assignment_q = Assignment.query.filter(
            or_(Assignment.tutor_id == tutor.id,
                Assignment.course_id.in_(course_ids) if course_ids else false())
        )
        assignment_ids = [a.id for a in assignment_q.all()]
        if assignment_ids:
            AssignmentSubmission.query.filter(
                AssignmentSubmission.assignment_id.in_(assignment_ids)).delete(synchronize_session=False)
            Assignment.query.filter(Assignment.id.in_(assignment_ids)).delete(synchronize_session=False)
        if course_ids:
            OfflineDownload.query.filter(OfflineDownload.course_id.in_(course_ids)).delete(synchronize_session=False)
            Enrollment.query.filter(Enrollment.course_id.in_(course_ids)).delete(synchronize_session=False)
            CourseMaterial.query.filter(CourseMaterial.course_id.in_(course_ids)).delete(synchronize_session=False)
            CourseSection.query.filter(CourseSection.course_id.in_(course_ids)).delete(synchronize_session=False)
            Course.query.filter(Course.id.in_(course_ids)).delete(synchronize_session=False)

    # Clear relationship collections already loaded on the user so the ORM
    # doesn't try to cascade into rows deleted above.
    db.session.expire(user)


@app.route('/api/user/delete-account', methods=['DELETE', 'OPTIONS'])
@jwt_required()
def delete_account():
    """Delete user account and all associated data"""
    
    if request.method == 'OPTIONS':
        return '', 200
    
    try:
        user_id_str = get_jwt_identity()
        user_id = int(user_id_str)
        user = User.query.get(user_id)
        
        if not user:
            return jsonify({'error': 'User not found'}), 404
        
        print(f"\n{'='*70}")
        print(f"[DELETE ACCOUNT] User {user_id} ({user.full_name}) requesting account deletion")
        print(f"[DELETE ACCOUNT] User type: {user.user_type}")
        print(f"{'='*70}")
        
        # Keep evidence while a safety review is open against this account.
        if M.UserReport.query.filter(M.UserReport.reported_user_id == user_id,
                                     M.UserReport.status.in_(('pending', 'under_review'))).first():
            return jsonify({'error': 'safety_review_open',
                            'message': 'This account cannot be deleted while a safety review is open. Please contact support.'}), 409

        # Only the profiles and enrollments cascade from User, so everything
        # else that points at this user must go first, or Postgres rejects the
        # delete with a foreign-key error.
        _delete_user_related_data(user)
        db.session.delete(user)
        db.session.commit()
        
        print(f"✅ [DELETE ACCOUNT] User {user_id} deleted successfully")
        print(f"{'='*70}\n")
        
        return jsonify({
            'message': 'Account deleted successfully',
            'user_id': user_id
        }), 200
        
    except Exception as e:
        db.session.rollback()
        print(f"❌ [DELETE ACCOUNT ERROR] {str(e)}")
        import traceback
        print(traceback.format_exc())
        return jsonify({'error': 'Failed to delete account'}), 500
@app.route('/api/enrollments/<int:enrollment_id>/progress', methods=['PUT'])
@jwt_required()
def update_enrollment_progress(enrollment_id):
    """Update student's course progress"""
    try:
        user_id_str = get_jwt_identity()
        user_id = int(user_id_str)
        user = User.query.get(user_id)
        
        if not user or user.user_type != 'student':
            return jsonify({'error': 'Only students can update progress'}), 403
        
        enrollment = Enrollment.query.get(enrollment_id)
        
        if not enrollment:
            return jsonify({'error': 'Enrollment not found'}), 404
        
        # Check ownership
        if enrollment.student_id != user_id:
            return jsonify({'error': 'Not authorized'}), 403
        
        data = request.get_json()
        new_progress = float(data.get('progress', 0))
        
        # Validate progress
        if new_progress < 0 or new_progress > 100:
            return jsonify({'error': 'Progress must be between 0 and 100'}), 400
        
        enrollment.progress = new_progress
        
        # Mark as completed if progress is 100%
        if new_progress >= 100:
            enrollment.completed = True
        
        db.session.commit()
        
        return jsonify({
            'message': 'Progress updated successfully',
            'progress': enrollment.progress,
            'completed': enrollment.completed
        }), 200
        
    except ValueError as e:
        return jsonify({'error': f'Invalid progress value: {str(e)}'}), 400
    except Exception as e:
        db.session.rollback()
        print(f"[PROGRESS ERROR] {str(e)}")
        import traceback
        print(traceback.format_exc())
        return jsonify({'error': 'Failed to update progress'}), 500


@app.route('/api/student/enrollments', methods=['GET'])
@jwt_required()
def get_student_enrollments():
    """Get student's enrolled courses with offline availability info"""
    user_id_str = get_jwt_identity()
    user_id = int(user_id_str)
    user = User.query.get(user_id)
    
    if not user or user.user_type != 'student':
        return jsonify({'error': 'Not authorized'}), 403
    
    enrollments = Enrollment.query.filter_by(student_id=user_id).all()
    
    enrollments_list = []
    for enrollment in enrollments:
        course = enrollment.course
        tutor_name = course.tutor.user.full_name if course.tutor else 'Unknown'
        
        enrollments_list.append({
            'id': enrollment.id,
            'course_id': course.id,
            'course_title': course.title,
            'category': course.category,     # add this
            'description': course.description,
            'tutor_name': tutor_name,
            'progress': enrollment.progress,
            'completed': enrollment.completed,
            'offline_available': course.offline_available,  # Add this field
            'enrolled_at': enrollment.enrolled_at.isoformat()
        })
    
    return jsonify({'enrollments': enrollments_list}), 200
@app.route('/api/tutor/stats', methods=['GET'])
@jwt_required()
def get_tutor_stats():
    """Get tutor statistics for dashboard"""
    try:
        user_id_str = get_jwt_identity()
        user_id = int(user_id_str)
        user = User.query.get(user_id)
        
        if not user or user.user_type != 'tutor':
            return jsonify({'error': 'Only tutors can access stats'}), 403
        
        tutor_profile = user.tutor_profile
        if not tutor_profile:
            return jsonify({
                'totalCourses': 0,
                'totalStudents': 0,
                'totalMessages': 0
            }), 200
        
        # Get course count
        course_count = Course.query.filter_by(tutor_id=tutor_profile.id).count()
        
        # Get total students across all courses
        courses = Course.query.filter_by(tutor_id=tutor_profile.id).all()
        total_students = sum(course.total_students for course in courses)
        
        # Get message count (conversations where tutor is participant)
        message_count = Conversation.query.filter(
            (Conversation.participant1_id == user_id) | 
            (Conversation.participant2_id == user_id)
        ).count()
        
        return jsonify({
            'totalCourses': course_count,
            'totalStudents': total_students,
            'totalMessages': message_count
        }), 200
        
    except Exception as e:
        print(f"[STATS ERROR] {str(e)}")
        import traceback
        print(traceback.format_exc())
        return jsonify({'error': 'Failed to get stats'}), 500

# ============================================================================
# TUTOR MESSAGING ROUTES
# ============================================================================
@app.route('/api/conversations/<int:conversation_id>/messages', methods=['GET'])
@jwt_required()
def get_conversation_messages_from_db(conversation_id):
    """Message history. Only the two participants (or the administrator) may read it.
    Messages stopped by moderation are shown only to their sender, marked as not delivered."""
    try:
        uid = int(get_jwt_identity())
        conversation = Conversation.query.get(conversation_id)
        if not conversation:
            return jsonify({'error': 'Conversation not found'}), 404
        is_party = uid in (conversation.participant1_id, conversation.participant2_id)
        if not is_party and not security.is_admin_user(User.query.get(uid)):
            return jsonify({'error': 'Conversation not found'}), 404

        messages = Message.query.filter_by(
            conversation_id=conversation_id
        ).order_by(Message.timestamp.asc()).all()

        messages_list = []
        for msg in messages:
            status = msg.moderation_status or 'delivered'
            if status != 'delivered' and msg.sender_id != uid and is_party:
                continue
            messages_list.append({
                'id': msg.id,
                'sender_id': msg.sender_id,
                'text': msg.text or '',
                'timestamp': msg.timestamp.isoformat() if msg.timestamp else None,
                'conversation_id': msg.conversation_id,
                'file_url': msg.file_url,
                'file_type': msg.file_type,
                'file_name': msg.file_name,
                'moderation_status': status,
                'status': 'delivered' if status == 'delivered' else 'not_delivered',
            })

        partner_id = conversation.participant2_id if conversation.participant1_id == uid else conversation.participant1_id
        can_message, reason = safety_service.messaging_check(uid, partner_id) if is_party else (False, 'not_participant')
        disabled_message = safety_service.user_messages.get(reason) if reason else None
        chat = None
        if is_party:
            pair = chat_access_service.pair_of(uid, partner_id)
            if pair:
                chat = chat_access_service.payload(pair[0], pair[1], viewer_id=uid)
                if can_message and not chat['is_active']:
                    can_message, reason, disabled_message = False, f"chat_{chat['state']}", chat['message']
        return jsonify({
            'messages': messages_list,
            'total': len(messages_list),
            'can_message': can_message,
            'messaging_disabled_reason': reason,
            'messaging_disabled_message': disabled_message,
            'chat_access': chat,
        }), 200

    except Exception as e:
        print(f"[ERROR] Failed to get messages: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': 'Failed to retrieve messages'}), 500


@app.route('/api/tutors/<int:tutor_id>/conversations', methods=['GET', 'OPTIONS'])
@jwt_required(optional=True)
def get_tutor_conversations(tutor_id):
    """Get all conversations for a tutor from database (own conversations only)"""
    
    if request.method == 'OPTIONS':
        return '', 200
    
    try:
        caller_id = get_jwt_identity()
        if caller_id is None:
            return jsonify({'error': 'Authorization required'}), 401
        _owner = TutorProfile.query.get(tutor_id)
        if not _owner or (_owner.user_id != int(caller_id) and not security.is_admin_user(User.query.get(int(caller_id)))):
            return jsonify({'error': 'Forbidden'}), 403
        print(f"\n[TUTOR CONV] Fetching conversations for tutor {tutor_id}")
        
        tutor_profile = TutorProfile.query.get(tutor_id)
        
        if not tutor_profile:
            return jsonify({'error': 'Tutor not found'}), 404
        
        user_id = tutor_profile.user_id
        
        # Get all conversations from database
        conversations = Conversation.query.filter(
            (Conversation.participant1_id == user_id) | 
            (Conversation.participant2_id == user_id)
        ).order_by(Conversation.last_message_time.desc()).all()
        
        print(f"[TUTOR CONV] Found {len(conversations)} conversations in database")
        
        result = []
        for conv in conversations:
            # Determine partner (student)
            partner_id = conv.participant2_id if conv.participant1_id == user_id else conv.participant1_id
            partner = User.query.get(partner_id)
            
            if partner:
                # Count unread messages (optional)
                unread_count = 0
                
                result.append({
                    'id': conv.id,
                    'partnerId': partner.id,
                    'studentId': partner.id,  # ✅ Add this field for compatibility
                    'partnerName': partner.full_name,
                    'studentName': partner.full_name,  # ✅ Add this field for compatibility
                    'partnerAvatar': f'https://ui-avatars.com/api/?name={partner.full_name}',
                    'lastMessage': conv.last_message or '',
                    'lastMessageTime': conv.last_message_time.isoformat() if conv.last_message_time else None,
                    'unreadCount': unread_count,
                    'messagingDisabled': safety_service.is_blocked_between(user_id, partner.id),
                    'blockedByMe': M.UserBlock.query.filter_by(blocker_id=user_id, blocked_id=partner.id).first() is not None,
                })
                
                print(f"[TUTOR CONV] Added conversation with {partner.full_name} (ID: {partner.id})")
        
        return jsonify(result), 200
        
    except Exception as e:
        print(f"❌ [TUTOR CONV ERROR] {str(e)}")
        import traceback
        print(traceback.format_exc())
        return jsonify({'error': 'Failed to retrieve conversations'}), 500


@app.route('/api/students/<int:student_id>/conversations', methods=['GET'])
@jwt_required()
def get_student_conversations(student_id):
    """Get all conversations for the logged-in student (own conversations only)"""
    try:
        caller_id = int(get_jwt_identity())
        if caller_id != student_id and not security.is_admin_user(User.query.get(caller_id)):
            return jsonify({'error': 'Forbidden'}), 403
        user = User.query.get(student_id)
        
        if not user:
            return jsonify({'error': 'Student not found'}), 404
        
        conversations = Conversation.query.filter(
            (Conversation.participant1_id == student_id) | 
            (Conversation.participant2_id == student_id)
        ).order_by(Conversation.last_message_time.desc()).all()
        
        result = []
        for conv in conversations:
            partner_id = conv.participant2_id if conv.participant1_id == student_id else conv.participant1_id
            partner = User.query.get(partner_id)
            
            if partner:
                result.append({
                    'id': conv.id,
                    'partnerId': partner.id,
                    'partnerName': partner.full_name,
                    'partnerAvatar': f'https://ui-avatars.com/api/?name={partner.full_name}',
                    'lastMessage': conv.last_message or '',
                    'lastMessageTime': conv.last_message_time.isoformat() if conv.last_message_time else None,
                    'messagingDisabled': safety_service.is_blocked_between(student_id, partner.id),
                    'blockedByMe': M.UserBlock.query.filter_by(blocker_id=student_id, blocked_id=partner.id).first() is not None,
                })
        
        return jsonify(result), 200
        
    except Exception as e:
        print(f"[ERROR] {str(e)}")
        return jsonify({'error': 'Failed to retrieve conversations'}), 500


# ============================================================================
# AUTHENTICATION ROUTES
# ============================================================================


@app.route('/api/tutor/onboarding', methods=['POST', 'OPTIONS'])
@jwt_required()
def complete_tutor_onboarding():
    """Complete tutor onboarding and save profile"""
    
    if request.method == 'OPTIONS':
        return '', 200
    
    try:
        print("\n" + "="*70)
        print("[ONBOARDING] Tutor onboarding endpoint hit")
        print("="*70)
        
        user_id_str = get_jwt_identity()
        user_id = int(user_id_str)
        user = User.query.get(user_id)
        
        if not user or user.user_type != 'tutor':
            return jsonify({'error': 'Only tutors can complete onboarding'}), 403
        
        data = request.get_json()
        print(f"[ONBOARDING] Received data: {json.dumps(data, indent=2)}")
        
        profile = user.tutor_profile
        if not profile:
            print("[ONBOARDING] ERROR: No tutor profile found!")
            return jsonify({'error': 'Tutor profile not found. Please contact support.'}), 404
        
        print(f"[ONBOARDING] Found profile {profile.id}")
        print(f"[ONBOARDING] BEFORE - verified: {profile.verified}")
        
        # Update profile fields
        if 'expertise' in data:
            profile.expertise = json.dumps(data['expertise'])
            print(f"[ONBOARDING] Updated expertise")
        if 'bio' in data:
            profile.bio = data['bio']
            print(f"[ONBOARDING] Updated bio")
        if 'hourlyRate' in data or 'hourly_rate' in data:
            profile.hourly_rate = float(data.get('hourlyRate') or data.get('hourly_rate', 0))
            print(f"[ONBOARDING] Updated hourly_rate: {profile.hourly_rate}")
        if 'languages' in data:
            profile.languages = json.dumps(data['languages'])
            print(f"[ONBOARDING] Updated languages")
        if 'availability' in data:
            profile.availability = json.dumps(data['availability'])
            print(f"[ONBOARDING] Updated availability")
        if 'gender' in data:
            user.gender = data['gender']
        _apply_matching_fields(profile, data)
        # ✅ CRITICAL: Set verified to True
        profile.verified = True
        print(f"[ONBOARDING] Set verified = True")
        
        # ✅ Flush to apply changes
        db.session.flush()
        print(f"[ONBOARDING] After flush - verified: {profile.verified}")
        
        # ✅ Commit transaction
        db.session.commit()
        print(f"[ONBOARDING] ✅ Committed successfully")
        
        # ✅ Refresh to verify
        db.session.refresh(profile)
        print(f"[ONBOARDING] After refresh - verified: {profile.verified}")
        
        # ✅ Double-check by querying fresh
        check = TutorProfile.query.get(profile.id)
        print(f"[ONBOARDING] Fresh query - verified: {check.verified}")
        
        if not check.verified:
            print("[ONBOARDING] ❌ WARNING: Verified is still False after commit!")
            # Try one more time
            check.verified = True
            db.session.commit()
            db.session.refresh(check)
            print(f"[ONBOARDING] After retry - verified: {check.verified}")
        
        print(f"✅ [ONBOARDING] Profile completed! ID: {profile.id}")
        
        return jsonify({
            'message': 'Onboarding completed successfully',
            'tutor_profile_id': profile.id,
            'profile_complete': True,
            'verified': check.verified,
            'profile': {
                'id': profile.id,
                'expertise': json.loads(profile.expertise or '[]'),
                'bio': profile.bio,
                'hourly_rate': profile.hourly_rate,
                'verified': check.verified
            }
        }), 200
        
    except Exception as e:
        db.session.rollback()
        print(f"❌ [ONBOARDING ERROR] {str(e)}")
        import traceback
        print(traceback.format_exc())
        return jsonify({'error': 'Failed to complete onboarding', 'details': str(e)}), 500
# ============================================================================
# UPDATED LOGIN - Check profile completion status
# ============================================================================
@app.route('/api/debug/fix-profile/<int:profile_id>', methods=['POST'])
@debug_only
def fix_profile(profile_id):
    """Manually set verified to True for testing"""
    try:
        profile = TutorProfile.query.get(profile_id)
        if not profile:
            return jsonify({'error': 'Profile not found'}), 404
        
        print(f"[DEBUG] BEFORE - verified: {profile.verified}")
        profile.verified = True
        db.session.commit()
        db.session.refresh(profile)
        print(f"[DEBUG] AFTER - verified: {profile.verified}")
        
        return jsonify({
            'message': 'Profile updated',
            'profile_id': profile.id,
            'verified': profile.verified
        }), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500
    
@app.route('/api/login', methods=['POST', 'OPTIONS'])
def login_alt():
    """Alternative login endpoint without /auth/ prefix"""
    if request.method == 'OPTIONS':
        return '', 200
    return login()


# ============================================================================
# ML-POWERED TUTOR MATCHING ENDPOINT
# ============================================================================

def save_model_if_needed():
    """Save model every 10 updates"""
    global update_counter
    update_counter += 1
    if update_counter % 10 == 0:
        rl_system.save_model(MODEL_PATH)
        print(f"✓ Auto-saved RL model (update #{update_counter})")

# ============================================================================
# AGORA TOKEN ENDPOINT
# ============================================================================

@app.route('/api/agora/token', methods=['POST'])
def generate_agora_token():
    """
    Generate a short-lived Agora RTC token for a caller/callee.

    Body:
        channelName  – Agora channel (== meetingId used by VoiceCall)
        uid          – numeric uid the client will join with (int)
        role         – 'publisher' | 'subscriber'  (default: publisher)

    Returns:
        { "token": "<agora-rtc-token>", "uid": <int>, "channel": "<name>" }

    Setup:
        1. pip install agora-token-builder
        2. Set AGORA_APP_ID and AGORA_APP_CERTIFICATE in your Render env vars.
           (AGORA_APP_ID is already in the frontend — add AGORA_APP_CERTIFICATE
            from Agora Console → Project Management → your project → Certificate.)
    """
    try:
        data         = request.get_json() or {}
        channel_name = data.get('channelName', '').strip()
        uid          = int(data.get('uid', 0))
        role_str     = data.get('role', 'publisher')

        if not channel_name:
            return jsonify({'error': 'channelName is required'}), 400

        agora_app_id   = os.getenv('AGORA_APP_ID', '56b7bde5aa344709a6727b7a343ad954')
        agora_app_cert = os.getenv('AGORA_APP_CERTIFICATE', '')

        # ── No certificate → return a null token (works for Agora projects
        #    that have App-Certificate disabled in the console) ──────────────
        if not agora_app_cert:
            print('[AGORA] WARNING: AGORA_APP_CERTIFICATE not set — returning null token.')
            print('[AGORA] Token-based auth is DISABLED for this project in Agora console.')
            return jsonify({'token': None, 'uid': uid, 'channel': channel_name}), 200

        try:
            from agora_token_builder import RtcTokenBuilder
        except ImportError:
            print('[AGORA] agora-token-builder not installed — pip install agora-token-builder')
            return jsonify({'token': None, 'uid': uid, 'channel': channel_name}), 200

        # Role: 1 = publisher, 2 = subscriber
        role = 1 if role_str == 'publisher' else 2

        # Token valid for 1 hour (matches session limit)
        expire_ts = int(time.time()) + 3600

        token = RtcTokenBuilder.buildTokenWithUid(
            agora_app_id,
            agora_app_cert,
            channel_name,
            uid,
            role,
            expire_ts,
        )

        print(f'[AGORA] Token generated for channel={channel_name} uid={uid}')
        return jsonify({'token': token, 'uid': uid, 'channel': channel_name}), 200

    except Exception as e:
        print(f'[AGORA] Token generation error: {e}')
        import traceback; traceback.print_exc()
        return jsonify({'error': str(e)}), 500
        
@app.route('/api/match/tutors', methods=['POST'], endpoint="match")
@jwt_required()
def get_tutor_matches():
    """
    Survey-based matching.

    Body: { "student_profile": {preferred_subjects, learning_style, available_time,
                                preferred_languages, tutor_gender_preference,
                                academic_level?, exam_board?, preferred_topics?, ...},
            "use_rl": true }

    Always returns { success, status, matches: [], using_rl, diagnostics, question }.
    status: "ok" | "needs_clarification" | "no_match".
    """
    try:
        student_id = get_jwt_identity()
        data = request.get_json(silent=True) or {}
        student_profile = data.get('student_profile')
        use_rl = data.get('use_rl', True)

        if not isinstance(student_profile, dict) or not student_profile:
            return jsonify({'success': False, 'error': 'student_profile is required', 'matches': []}), 400

        # Saved gender preference / goals fill in only when the client didn't send them
        from_db = StudentProfile.query.filter_by(user_id=int(student_id)).first()
        if from_db:
            if not student_profile.get('tutor_gender_preference'):
                student_profile['tutor_gender_preference'] = from_db.tutor_gender_preference or 'no_preference'
            if 'selected_goals' not in student_profile:
                student_profile['selected_goals'] = _safe_json(from_db.selected_goals, [])

        features = rl_system.prepare_student_features(student_profile)
        base = {'success': True, 'mode': 'survey', 'using_rl': use_rl, 'matches': [], 'question': None,
                'matching': None}
        if not features['subjects']:
            return jsonify({**base, 'status': 'needs_clarification',
                            'question': {'field': 'subjects', 'text': 'Which subject do you need help with?',
                                         'options': [s.title() for s in ai_prompt_matcher.SUBJECTS]},
                            'diagnostics': None}), 200

        tutors, tutors_list = _load_matchable_tutors()
        matches, diagnostics = rl_system.match_student_to_tutors(
            student_id, student_profile, tutors_list, use_rl=use_rl, return_diagnostics=True)
        matches = _enrich_matches(matches, tutors)
        matches, hybrid_meta = hybrid_ranker.apply(matches, student_profile, 'survey', student_id)
        matches, _ = ai_prompt_matcher.explain_matches('', student_profile, matches, use_ai=False)
        matches = _attach_caveats(matches)
        _log_funnel('survey', None, {'subjects': features['subjects'], 'level': features['level'],
                                     'board': features['board']}, diagnostics, len(matches))

        base['matching'] = hybrid_meta
        if not matches:
            return jsonify({**base, 'status': 'no_match', 'diagnostics': diagnostics,
                            'suggestions': _suggestions(diagnostics, features)}), 200
        matches = _cap_matches(matches)
        return jsonify(_finalize({**base, 'status': 'ok', 'matches': matches, 'diagnostics': diagnostics},
                                 matches, diagnostics)), 200

    except Exception as e:
        print(f"Error in get_tutor_matches: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'error': str(e), 'matches': []}), 500


# ============================================================================
# AI-ASSISTED, CONVERSATIONAL TUTOR MATCHING
# Stage 1  AI interprets the message into canonical requirements (ai_prompt_matcher)
# Stage 2  requirements are merged with what the student already told us and
#          validated; if something essential is missing we ASK instead of guessing
# Stage 3  verified tutors are loaded from the database
# Stage 4  ml_matcher applies hard eligibility filters, then ranks eligible tutors
# Stage 5  AI writes a one-line reason per tutor, checked against the tutor's own data
# ============================================================================

def _safe_json(value, fallback):
    """Parse a JSON text column; pass lists/dicts through unchanged."""
    if value is None or value == '':
        return fallback
    if isinstance(value, (list, dict)):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return fallback


def _student_profile_dict(profile):
    """Only persisted, known student preferences; never fabricated defaults."""
    if not profile:
        return {}
    result = {}
    for key in ('preferred_subjects', 'preferred_languages', 'selected_goals'):
        value = _safe_json(getattr(profile, key, None), [])
        if value:
            result[key] = value
    for key in ('skill_level', 'learning_style', 'available_time', 'tutor_gender_preference'):
        value = getattr(profile, key, None)
        if value:
            result[key] = value
    for key in ('math_score', 'science_score', 'language_score', 'tech_score', 'motivation_level'):
        value = getattr(profile, key, None)
        if value is not None:
            result[key] = value
    return result


def _matching_fields(p):
    """Matching-related TutorProfile columns, parsed, for API responses."""
    return {
        'teaching_levels': json_list(getattr(p, 'teaching_levels', None)),
        'exam_boards': json_list(getattr(p, 'exam_boards', None)),
        'topics': json_list(getattr(p, 'topics', None)),
        'price_currency': getattr(p, 'price_currency', None),
        'modality': getattr(p, 'modality', None),
        'location': getattr(p, 'location', None),
    }


def _apply_matching_fields(profile, data):
    """Save the fields the matcher filters on. Returns {field: [unrecognised values]}."""
    ignored = {}
    if 'teaching_levels' in data:
        levels, bad = [], []
        for x in json_list(data['teaching_levels']):
            c = normalize_level(x)
            if c:
                if c not in levels:
                    levels.append(c)
            else:
                bad.append(x)
        profile.teaching_levels = json.dumps(levels)
        if bad:
            ignored['teaching_levels'] = bad
    if 'exam_boards' in data:
        boards = []
        for x in json_list(data['exam_boards']):
            c = normalize_board(x) or (str(x).strip().lower() or None)
            if c and c not in boards:
                boards.append(c)
        profile.exam_boards = json.dumps(boards)
    if 'topics' in data:
        topics = []
        for x in json_list(data['topics']):
            c = str(x).strip().lower()
            if c and c not in topics:
                topics.append(c)
        profile.topics = json.dumps(topics)
    if 'price_currency' in data:
        profile.price_currency = normalize_currency(data['price_currency'])
    if 'modality' in data:
        profile.modality = normalize_modality(data['modality'])
    if 'location' in data:
        profile.location = (str(data['location'] or '').strip()[:120]) or None
    return ignored


def _first(data, *keys):
    """First present, non-empty value among keys; None if absent. No defaults invented."""
    for k in keys:
        v = data.get(k)
        if v not in (None, ''):
            return v
    return None


def _opt_int(data, *keys):
    """Integer if supplied (0 is a real value), else None."""
    v = _first(data, *keys)
    try:
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _load_matchable_tutors():
    """Verified tutors from PostgreSQL as (ORM rows, dicts for the matcher)."""
    tutors = (db.session.query(TutorProfile)
              .join(User, TutorProfile.user_id == User.id)
              .filter(User.user_type == 'tutor', TutorProfile.verified == True)  # noqa: E712
              .all())
    tutors_list = []
    for t in tutors:
        published = [c for c in (t.courses or []) if c.published]
        tutors_list.append({
            'id': t.user_id,
            'name': t.user.full_name,
            'expertise': _safe_json(t.expertise, []),
            'languages': _safe_json(t.languages, []),
            'availability': _safe_json(t.availability, {}),
            'rating': t.rating if t.rating is not None and t.rating > 0 else None,
            'total_sessions': t.total_sessions or 0,
            'teaching_levels': _safe_json(t.teaching_levels, []),
            'exam_boards': _safe_json(t.exam_boards, []),
            'topics': _safe_json(t.topics, []),
            'price_currency': t.price_currency,
            'modality': t.modality,
            'location': t.location,
            'gender': getattr(t.user, 'gender', '') or '',
            'teaching_style': t.teaching_style,
            'bio': t.bio or '',
            'hourly_rate': t.hourly_rate,
            'years_experience': t.years_experience,
            'education': t.education or '',
            'certifications': t.certifications or '',
            'specializations': t.specializations or '',
            'teaching_philosophy': t.teaching_philosophy or '',
            'support_needs': _safe_json(t.support_needs, []),
            'course_titles': [c.title for c in published],
            'course_levels': [c.level for c in published if c.level],
        })
    return tutors, tutors_list


def _availability_slots(raw):
    """['monday_evening', 'saturday_morning', ...] for the slots the tutor marked available."""
    av = _safe_json(raw, {})
    if isinstance(av, dict):
        return sorted(str(k) for k, v in av.items() if v)
    if isinstance(av, list):
        return sorted(str(x) for x in av if x)
    return []


def _enrich_matches(matches, tutors):
    """Attach display data from the database rows to each match (ids are user ids)."""
    by_id = {t.user_id: t for t in tutors}
    out = []
    for m in matches:
        t = by_id.get(m['tutor_id'])
        if not t:
            continue  # never return a tutor that isn't a real database row
        out.append({
            **m,
            'tutor_profile_id': t.id,
            'bio': t.bio,
            'hourly_rate': t.hourly_rate,
            'price_currency': t.price_currency,
            'years_experience': t.years_experience,
            'education': t.education,
            'certifications': t.certifications,
            'specializations': t.specializations,
            'teaching_philosophy': t.teaching_philosophy,
            'teaching_style': t.teaching_style,
            'expertise': _safe_json(t.expertise, []),
            'languages': _safe_json(t.languages, []),
            'support_needs': _safe_json(t.support_needs, []),
            'teaching_levels': _safe_json(t.teaching_levels, []),
            'exam_boards': _safe_json(t.exam_boards, []),
            'topics': _safe_json(t.topics, []),
            'modality': t.modality,
            'location': t.location,
            'rating': t.rating if t.rating is not None and t.rating > 0 else None,
            'total_sessions': t.total_sessions or 0,
            'availability_slots': _availability_slots(t.availability),
            'gender': getattr(t.user, 'gender', None),
        })
    return out


_UNKNOWN_LABELS = {
    'subject': 'subjects', 'level': 'teaching levels', 'exam_board': 'exam boards', 'topics': 'topics',
    'budget': 'price or currency', 'modality': 'lesson type (online / in person)',
    'location': 'teaching location', 'gender': 'gender',
}


def _attach_caveats(matches):
    """Plain-language disclosure for tutors whose profile doesn't confirm every stated requirement."""
    for m in matches:
        v = m.get('verification') or {}
        gaps = [_UNKNOWN_LABELS.get(k, k) for k in v.get('not_stated_by_tutor', [])]
        notes = []
        if gaps:
            notes.append("Not confirmed: this tutor's profile doesn't list their " + ', '.join(gaps) +
                         ". Please check with the tutor before booking.")
        if v.get('from_profile_text'):
            notes.append('Taken from the tutor\'s profile text, not a structured field: ' +
                         ', '.join(_UNKNOWN_LABELS.get(k, k) for k in v['from_profile_text']) + '.')
        if notes:
            m['caveat'] = ' '.join(notes)
    return matches


def _cap_matches(matches, verified_max=10, unverified_max=5):
    """Top verified tutors, plus a few unverified ones so a long verified list can't hide them."""
    ver = [m for m in matches if (m.get('verification') or {}).get('status') == 'verified']
    unv = [m for m in matches if (m.get('verification') or {}).get('status') != 'verified']
    return ver[:verified_max] + unv[:unverified_max]


def _finalize(base, matches, diagnostics, features=None):
    """Common response tail: counts, a notice when nobody is fully verified, funnel logging."""
    nv = sum(1 for m in matches if (m.get('verification') or {}).get('status') == 'verified')
    base['verified_count'], base['unverified_count'] = nv, len(matches) - nv
    if matches and nv == 0:
        base['notice'] = ('No tutor has a profile that confirms every requirement you gave. These tutors '
                          'do not contradict any of them, but they have not listed some details. Check '
                          'with the tutor before booking.')
    return base


def _log_funnel(mode, source, requirements, diagnostics, n_returned):
    """One structured line per request. No keys, tokens or message text; support needs omitted."""
    try:
        req = {k: v for k, v in (requirements or {}).items() if k not in ('support_needs', 'goals') and v}
        print('[MATCH] ' + json.dumps({
            'mode': mode, 'interpretation_source': source, 'requirements': req,
            'funnel': (diagnostics or {}).get('funnel'), 'verified': (diagnostics or {}).get('eligible'),
            'unverified': (diagnostics or {}).get('unverified'), 'failed': (diagnostics or {}).get('failed'),
            'not_stated': (diagnostics or {}).get('unknown'), 'returned': n_returned}, default=str))
    except Exception:
        pass


_FAIL_HINTS = {
    'subject': 'no verified tutor lists this subject',
    'level': 'no verified tutor lists this academic level for that subject',
    'exam_board': 'no verified tutor lists this exam board (you can answer "no specific board")',
    'topics': 'no verified tutor lists these topics',
    'budget': 'no tutor with a stated price in your currency is within this budget',
    'modality': 'no tutor offers this type of lesson',
    'location': 'no in-person tutor lists this location',
    'gender': 'no tutor matches the tutor gender preference',
}


def _suggestions(diagnostics, features):
    """Tell the student which requirement(s) blocked every tutor. Nothing is relaxed silently."""
    if not diagnostics or diagnostics.get('considered', 0) == 0:
        return ['There are no verified tutors on EduConnect yet.']
    failed = sorted((diagnostics.get('failed') or {}).items(), key=lambda kv: -kv[1])
    return [f"{_FAIL_HINTS.get(k, k)} ({n} of {diagnostics['considered']} tutors failed this)"
            for k, n in failed]


@app.route('/api/match/prompt', methods=['POST'], endpoint='match_prompt')
@jwt_required()
def get_prompt_tutor_matches():
    """
    Conversational AI matching.

    Body:
        message               the student's latest message (alias: prompt)
        requirements          requirements object returned by the previous call (send it back
                              unchanged; it is how earlier answers are remembered)
        last_question_field   question.field from the previous needs_clarification response
        use_rl, use_survey_defaults, explain   booleans (default true)
    An empty message with `requirements` re-runs matching (refresh) without re-interpreting.

    Response (always these keys):
        success, status ("needs_clarification" | "ok" | "no_match"),
        requirements, question ({field,text,options} | null), matches [],
        interpretation_source ("ai" | "keywords_fallback" | "keywords_only" | "none"),
        explanation_source, ai_enabled, diagnostics, suggestions
    """
    try:
        student_id = get_jwt_identity()
        data = request.get_json(silent=True) or {}

        message = (data.get('message') or data.get('prompt') or '').strip()
        message = message[:ai_prompt_matcher.MAX_PROMPT_CHARS]
        prior = ai_prompt_matcher.clean_requirements(data.get('requirements'))
        has_prior = any(prior[k] for k in ai_prompt_matcher.LIST_FIELDS + ai_prompt_matcher.SCALAR_FIELDS)
        if not message and not has_prior:
            return jsonify({'success': False, 'error': 'Please describe what you need help with.',
                            'matches': []}), 400

        use_rl = data.get('use_rl', True)
        use_survey = data.get('use_survey_defaults', True)
        explain = data.get('explain', True)

        # Stage 1 + 2: interpret, merge, validate
        if message:
            extraction, source = ai_prompt_matcher.interpret_message(
                message, prior=prior, last_question_field=data.get('last_question_field'))
            requirements = ai_prompt_matcher.merge_requirements(prior, extraction)
        else:
            requirements, source = prior, 'none'

        base = {
            'success': True, 'mode': 'prompt', 'requirements': requirements,
            'interpretation_source': source, 'ai_enabled': ai_prompt_matcher.ai_available(),
            'using_rl': use_rl, 'matches': [], 'question': None, 'explanation_source': None,
            'diagnostics': None, 'suggestions': [],
        }
        if source == 'keywords_fallback':
            base['notice'] = ('The AI service is unavailable, so your request was read with the basic '
                              'keyword parser. Results are still filtered by your stated requirements.')

        question = ai_prompt_matcher.next_question(requirements)
        if question:
            return jsonify({**base, 'status': 'needs_clarification', 'question': question,
                            'clarification': question['text']}), 200

        # Stage 3: database retrieval (verified tutors only)
        survey_row = StudentProfile.query.filter_by(user_id=int(student_id)).first()
        survey_profile = (_student_profile_dict(survey_row)
                          if use_survey and survey_row and survey_row.survey_completed else {})
        # Saved survey answers may only fill SOFT preferences. Anything that works as a hard filter
        # (gender, subject, level, board, topics, budget, modality, location) must come from what the
        # student actually said in this conversation, otherwise an old saved setting silently excludes
        # tutors for a requirement the student never stated.
        for hard in ('preferred_subjects', 'preferred_topics', 'tutor_gender_preference', 'academic_level',
                     'exam_board', 'max_hourly_rate', 'budget_currency', 'modality', 'location', 'skill_level'):
            survey_profile.pop(hard, None)
        profile, from_conversation = ai_prompt_matcher.requirements_to_profile(requirements, survey_profile)
        base['fields_from_prompt'] = from_conversation
        base['used_survey_defaults'] = bool(survey_profile)

        tutors, tutors_list = _load_matchable_tutors()

        # Stage 4: eligibility filters, then ranking
        matches, diagnostics = rl_system.match_student_to_tutors(
            student_id, profile, tutors_list, use_rl=use_rl, return_diagnostics=True)
        matches = _enrich_matches(matches, tutors)
        matches, base['matching'] = hybrid_ranker.apply(matches, profile, 'prompt', student_id)
        matches = ai_prompt_matcher.apply_support_needs(matches, requirements['support_needs'])
        base['diagnostics'] = diagnostics
        matches = _attach_caveats(matches)
        _log_funnel('prompt', source, requirements, diagnostics, len(matches))

        if not matches:
            return jsonify({**base, 'status': 'no_match',
                            'suggestions': _suggestions(diagnostics, None)}), 200

        # Stage 5: explanations (AI, verified against each tutor's data; never changes order or score)
        matches, explanation_source = ai_prompt_matcher.explain_matches(
            message or '', profile, _cap_matches(matches), use_ai=explain)
        return jsonify(_finalize({**base, 'status': 'ok', 'matches': matches,
                                  'explanation_source': explanation_source}, matches, diagnostics)), 200

    except Exception as e:
        print(f"Error in get_prompt_tutor_matches: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'error': str(e), 'matches': []}), 500




# ============================================================================
# Conversational tutor matching (chat)
# Students talk to EduConnect AI; every message is interpreted (Groq, keyword fallback), merged
# into a persistent requirements profile, and matched against the real tutor tables by the
# existing engine. Conversations belong to the authenticated student; other users get 404.
# ============================================================================
class ChatConversation(db.Model):
    __tablename__ = 'chat_conversation'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    title = db.Column(db.String(120), default='New chat')
    requirements = db.Column(db.Text)   # JSON, ai_prompt_matcher requirements schema
    state = db.Column(db.Text)          # JSON, chat_matcher conversation state
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)


class ChatMessage(db.Model):
    __tablename__ = 'chat_message'
    id = db.Column(db.Integer, primary_key=True)
    conversation_id = db.Column(db.Integer, db.ForeignKey('chat_conversation.id'), nullable=False, index=True)
    role = db.Column(db.String(12), nullable=False)      # 'user' | 'assistant'
    kind = db.Column(db.String(24), default='message')   # message | clarification | results | requirements_update | error
    text = db.Column(db.Text)
    payload = db.Column(db.Text)        # JSON; tutor results hold ids + scores only, tutor data is re-read live
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


def _ensure_chat_tables():
    try:
        from sqlalchemy import inspect as sa_inspect
        if 'user' not in sa_inspect(db.engine).get_table_names():
            return  # fresh database: db.create_all()/migrations create everything, in order
        for model in (ChatConversation, ChatMessage):
            model.__table__.create(bind=db.engine, checkfirst=True)
    except Exception as e:
        db.session.rollback()
        print(f'[SCHEMA] Could not create chat tables: {e}')


CHAT_MAX_CHARS = 1000
CHAT_MAX_MESSAGES = 300
_LEAN_KEYS = ('tutor_id', 'tutor_name', 'match_score', 'breakdown', 'verification', 'caveat', 'coverage',
              'ai_reason', 'reason_source', 'why', 'support_match', 'support_coverage', 'requirements_verified')


def _is_course_conv(conv):
    return course_chat.is_course_state(_safe_json(conv.state, {}))


def _chat_conversation_or_404(conv_id, courses=False):
    """Only the owner may touch a conversation; everyone else sees 404 (never 403, so ids don't leak).
    Tutor-matching chats and course chats share the tables but never each other's endpoints."""
    uid = int(get_jwt_identity())
    conv = ChatConversation.query.filter_by(id=conv_id, user_id=uid).first()
    if conv and _is_course_conv(conv) != courses:
        conv = None
    return uid, conv


def _lean_groups(groups):
    return [{'key': g['key'], 'title': g['title'], 'subtitle': g.get('subtitle', ''),
             'matches': [{k: m.get(k) for k in _LEAN_KEYS if k in m} for m in g['matches']]} for g in groups]


def _hydrate_payload(payload):
    """Results are stored as ids + scores. Tutor details (price, availability, ...) are read from the
    database now, so a resumed chat never shows stale or invented tutor data; deleted tutors drop out."""
    payload = dict(payload or {})
    groups = payload.get('groups')
    if not groups:
        return payload
    ids = [m['tutor_id'] for g in groups for m in g['matches']]
    rows = (db.session.query(TutorProfile).filter(TutorProfile.user_id.in_(ids)).all()) if ids else []
    out = []
    for g in groups:
        ms = _enrich_matches(g['matches'], rows)
        for m in ms:
            m['tutor_name'] = m.get('tutor_name')
            m['image_url'] = None   # EduConnect stores no tutor photos yet; the UI shows initials
        if ms:
            out.append({**g, 'matches': ms})
    payload['groups'] = out
    return payload


def _chat_message_dict(row):
    payload = _safe_json(row.payload, {}) if row.role == 'assistant' else {}
    return {'id': row.id, 'role': row.role, 'kind': row.kind, 'text': row.text,
            'payload': _hydrate_payload(payload), 'created_at': row.created_at.isoformat() + 'Z'}


def _chat_conversation_dict(conv, messages=None):
    req = ai_prompt_matcher.clean_requirements(_safe_json(conv.requirements, {}))
    state = chat_matcher.clean_state(_safe_json(conv.state, {}))
    d = {'id': conv.id, 'title': conv.title or 'New chat', 'created_at': conv.created_at.isoformat() + 'Z',
         'updated_at': conv.updated_at.isoformat() + 'Z', 'requirements': req,
         'profile': chat_matcher.public_profile(req, state),
         'awaiting': state.get('awaiting'), 'last_question_field': state.get('last_question_field')}
    if messages is not None:
        d['messages'] = [_chat_message_dict(m) for m in messages]
    return d


def _chat_title(req):
    bits = [s.title() for s in req.get('subjects') or []][:2]
    if req.get('level'):
        bits.append(chat_matcher.LEVEL_LABEL.get(req['level'], req['level']))
    return ' · '.join(bits)[:100] or 'New chat'


def _chat_add(conv, role, text, kind='message', payload=None):
    row = ChatMessage(conversation_id=conv.id, role=role, kind=kind, text=text,
                      payload=json.dumps(payload) if payload else None)
    db.session.add(row)
    return row


def _chat_create(uid):
    conv = ChatConversation(user_id=uid, title='New chat', requirements=json.dumps(ai_prompt_matcher.empty_requirements()),
                            state=json.dumps(chat_matcher.clean_state(None)))
    db.session.add(conv)
    db.session.flush()
    _chat_add(conv, 'assistant', chat_matcher.WELCOME, 'message',
              {'quick_replies': ['Mathematics', 'Physics', 'Chemistry', 'English']})
    db.session.commit()
    return conv


def _chat_runner(uid):
    """The real matching engine as a callable: requirements -> (profile, matches, diagnostics)."""
    survey_row = StudentProfile.query.filter_by(user_id=uid).first()
    survey = (_student_profile_dict(survey_row) if survey_row and survey_row.survey_completed else {})
    for hard in ('preferred_subjects', 'preferred_topics', 'tutor_gender_preference', 'academic_level',
                 'exam_board', 'max_hourly_rate', 'budget_currency', 'modality', 'location', 'skill_level'):
        survey.pop(hard, None)
    tutors, tutors_list = _load_matchable_tutors()

    def run(requirements):
        profile, _ = ai_prompt_matcher.requirements_to_profile(requirements, dict(survey))
        matches, diag = rl_system.match_student_to_tutors(uid, profile, tutors_list, use_rl=True,
                                                          return_diagnostics=True)
        matches = _enrich_matches(matches, tutors)
        matches, meta = hybrid_ranker.apply(matches, profile, 'chat', uid)
        if isinstance(diag, dict):
            diag['matching'] = meta
        matches = ai_prompt_matcher.apply_support_needs(matches, requirements['support_needs'])
        matches = _attach_caveats(matches)
        return profile, matches, diag
    return run


def _name_tokens(text):
    import re
    import unicodedata
    t = unicodedata.normalize('NFKD', text or '').encode('ascii', 'ignore').decode().lower()
    return [x for x in re.split(r"[^a-z']+", t.replace('-', ' ')) if x]


def _tutor_lookup(name, limit=5):
    """Verified tutors whose name matches `name` (direct search, independent of the matching
    algorithm). Best tier only: all words exact > all words close (typos, prefixes)."""
    import difflib
    q = [w for w in _name_tokens(name) if w not in ('mr', 'mrs', 'ms', 'miss', 'dr', 'sir', 'madam', 'prof')]
    if not q:
        return []
    tutors, _ = _load_matchable_tutors()
    tiers = {3: [], 2: []}
    for t in tutors:
        n = _name_tokens(t.user.full_name if t.user else '')
        if not n:
            continue
        if all(w in n for w in q):
            tiers[3].append(t)
        elif all(any((x.startswith(w) and len(w) >= 3)
                     or difflib.SequenceMatcher(None, w, x).ratio() >= (0.8 if len(w) >= 5 else 0.86) for x in n)
                 for w in q):                       # typos ("Shrama"), shortened names ("Ravi S")
            tiers[2].append(t)
    best = tiers[3] or tiers[2]
    best = sorted(best, key=lambda t: (-(t.rating or 0), t.user.full_name))[:limit]
    found = [{'tutor_id': t.user_id, 'tutor_name': t.user.full_name, 'match_score': None,
              'verification': {'status': 'verified'}, 'why': ['You asked for this tutor by name']} for t in best]
    return _enrich_matches(found, best)


def _chat_turn(uid, conv, text):
    req = ai_prompt_matcher.clean_requirements(_safe_json(conv.requirements, {}))
    state = _safe_json(conv.state, {})

    def interpret(message, requirements=None, last_question_field=None):
        return ai_prompt_matcher.interpret_message(message, prior=requirements, last_question_field=last_question_field)

    def explain(message, profile, matches):
        return ai_prompt_matcher.explain_matches(message, profile, matches, use_ai=True)

    def answer(question):
        try:
            return ai_prompt_matcher.short_answer(question)
        except Exception as e:
            print(f'[AI CHAT] short answer unavailable ({type(e).__name__})')
            return None

    out = chat_matcher.process_turn(text, req, state, interpret=interpret, run_match=_chat_runner(uid), explain=explain,
                                    answer=answer, lookup=_tutor_lookup)
    return out


@app.route('/api/chat/conversations', methods=['GET'])
@jwt_required()
def chat_list_conversations():
    uid = int(get_jwt_identity())
    rows = (ChatConversation.query.filter_by(user_id=uid)
            .order_by(ChatConversation.updated_at.desc()).limit(200).all())
    rows = [c for c in rows if not _is_course_conv(c)][:50]   # course chats have their own list
    out = []
    for c in rows:
        last = (ChatMessage.query.filter_by(conversation_id=c.id, role='user')
                .order_by(ChatMessage.id.desc()).first())
        out.append({'id': c.id, 'title': c.title or 'New chat', 'updated_at': c.updated_at.isoformat() + 'Z',
                    'preview': (last.text[:80] if last and last.text else '')})
    return jsonify({'success': True, 'conversations': out}), 200


@app.route('/api/chat/conversations', methods=['POST'])
@jwt_required()
def chat_create_conversation():
    uid = int(get_jwt_identity())
    conv = _chat_create(uid)
    msgs = ChatMessage.query.filter_by(conversation_id=conv.id).order_by(ChatMessage.id).all()
    return jsonify({'success': True, 'conversation': _chat_conversation_dict(conv, msgs)}), 201


@app.route('/api/chat/conversations/<int:conv_id>', methods=['GET'])
@jwt_required()
def chat_get_conversation(conv_id):
    uid, conv = _chat_conversation_or_404(conv_id)
    if not conv:
        return jsonify({'success': False, 'error': 'Conversation not found'}), 404
    msgs = ChatMessage.query.filter_by(conversation_id=conv.id).order_by(ChatMessage.id).all()
    return jsonify({'success': True, 'conversation': _chat_conversation_dict(conv, msgs)}), 200


@app.route('/api/chat/conversations/<int:conv_id>', methods=['DELETE'])
@jwt_required()
def chat_delete_conversation(conv_id):
    uid, conv = _chat_conversation_or_404(conv_id)
    if not conv:
        return jsonify({'success': False, 'error': 'Conversation not found'}), 404
    ChatMessage.query.filter_by(conversation_id=conv.id).delete()
    db.session.delete(conv)
    db.session.commit()
    return jsonify({'success': True}), 200


@app.route('/api/chat/conversations/<int:conv_id>/messages', methods=['POST'])
@jwt_required()
def chat_send_message(conv_id):
    """Send one student message. Interprets it, updates the stored profile, asks the next question or
    runs the real matcher, and returns the assistant's reply messages.

    Response: {success, conversation, user_message, messages[], kind, requirements_updated, changes[],
               matching_triggered, interpretation_source, ai_enabled, new_conversation?}
    kind is the final assistant message type: message | clarification | results | no_match | error.
    """
    uid, conv = _chat_conversation_or_404(conv_id)
    if not conv:
        return jsonify({'success': False, 'error': 'Conversation not found'}), 404
    data = request.get_json(silent=True) or {}
    text = (data.get('message') or '').strip()
    if not text:
        return jsonify({'success': False, 'error': 'Please type a message.'}), 400
    if len(text) > CHAT_MAX_CHARS:
        return jsonify({'success': False, 'error': f'Messages are limited to {CHAT_MAX_CHARS} characters.'}), 400
    if ChatMessage.query.filter_by(conversation_id=conv.id).count() >= CHAT_MAX_MESSAGES:
        return jsonify({'success': False, 'error': 'This conversation is full. Please start a new chat.'}), 400

    try:
        user_row = _chat_add(conv, 'user', text, 'message')
        out = _chat_turn(uid, conv, text)
        if out['new_conversation']:
            db.session.commit()
            new = _chat_create(uid)
            msgs = ChatMessage.query.filter_by(conversation_id=new.id).order_by(ChatMessage.id).all()
            return jsonify({'success': True, 'new_conversation': True, 'kind': 'message',
                            'conversation': _chat_conversation_dict(new, msgs),
                            'previous_conversation_id': conv.id}), 200

        rows = []
        for m in out['messages']:
            payload = dict(m.get('payload') or {})
            if payload.get('groups'):
                payload['groups'] = _lean_groups(payload['groups'])
            rows.append(_chat_add(conv, 'assistant', m['text'], m['kind'], payload))
        conv.requirements = json.dumps(out['requirements'])
        conv.state = json.dumps(out['state'])
        conv.updated_at = datetime.utcnow()
        if (conv.title or 'New chat') == 'New chat' or out['requirements_updated']:
            conv.title = _chat_title(out['requirements'])
        db.session.commit()
        _log_funnel('chat', out['interpretation_source'], out['requirements'], out.get('diagnostics'),
                    sum(len(g['matches']) for r in out['messages'] for g in (r.get('payload') or {}).get('groups', [])))
        final = out['messages'][-1] if out['messages'] else {'kind': 'message'}
        kind = (final.get('payload') or {}).get('status') if final['kind'] in ('results', 'message') and \
            (final.get('payload') or {}).get('status') == 'no_match' else final['kind']
        resp = {'success': True, 'kind': kind, 'requirements_updated': out['requirements_updated'],
                'changes': out['changes'], 'matching_triggered': out['matching_triggered'],
                'interpretation_source': out['interpretation_source'],
                'ai_enabled': ai_prompt_matcher.ai_available(),
                'user_message': _chat_message_dict(user_row),
                'messages': [_chat_message_dict(r) for r in rows],
                'conversation': _chat_conversation_dict(conv)}
        if out['interpretation_source'] == 'keywords_fallback':
            resp['notice'] = ('The AI service is unavailable right now, so I read your message with the basic '
                              'keyword parser. Matching still uses only real tutor data.')
        return jsonify(resp), 200
    except Exception as e:
        db.session.rollback()
        print(f'Error in chat_send_message: {type(e).__name__}: {e}')
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'kind': 'error',
                        'error': 'Sorry, something went wrong while finding tutors. Please try again.'}), 500


@app.route('/api/chat/conversations/<int:conv_id>/profile', methods=['PATCH'])
@jwt_required()
def chat_update_profile(conv_id):
    """Edit the interpreted profile directly (e.g. from the 'what I understood' chips) and re-run matching.
    Body: {"requirements": {...partial...}, "clear": ["modality", ...]}"""
    uid, conv = _chat_conversation_or_404(conv_id)
    if not conv:
        return jsonify({'success': False, 'error': 'Conversation not found'}), 404
    data = request.get_json(silent=True) or {}
    req = ai_prompt_matcher.clean_requirements(_safe_json(conv.requirements, {}))
    state = chat_matcher.clean_state(_safe_json(conv.state, {}))
    patch = ai_prompt_matcher.clean_requirements(data.get('requirements') or {})
    patch['reset_fields'] = [k for k in (data.get('clear') or []) if k in ai_prompt_matcher.LIST_FIELDS + ai_prompt_matcher.SCALAR_FIELDS]
    req = ai_prompt_matcher.merge_requirements(req, patch)
    conv.requirements = json.dumps(req)
    conv.updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify({'success': True, 'conversation': _chat_conversation_dict(conv)}), 200


@app.route('/api/chat/conversations/<int:conv_id>/match', methods=['POST'])
@jwt_required()
def chat_rerun_matching(conv_id):
    """Re-run matching on the stored profile without a new student message."""
    uid, conv = _chat_conversation_or_404(conv_id)
    if not conv:
        return jsonify({'success': False, 'error': 'Conversation not found'}), 404
    req = ai_prompt_matcher.clean_requirements(_safe_json(conv.requirements, {}))
    state = chat_matcher.clean_state(_safe_json(conv.state, {}))
    q = ai_prompt_matcher.next_question(req)
    if q:
        return jsonify({'success': True, 'kind': 'clarification', 'question': q}), 200
    out = chat_matcher.process_turn('', req, dict(state, matched_once=True),
                                    interpret=lambda *a, **k: ({}, 'none'), run_match=_chat_runner(uid),
                                    explain=lambda m, p, ms: ai_prompt_matcher.explain_matches(m, p, ms, use_ai=True))
    rows = []
    for m in out['messages']:
        payload = dict(m.get('payload') or {})
        if payload.get('groups'):
            payload['groups'] = _lean_groups(payload['groups'])
        rows.append(_chat_add(conv, 'assistant', m['text'], m['kind'], payload))
    conv.state = json.dumps(out['state'])
    conv.updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify({'success': True, 'messages': [_chat_message_dict(r) for r in rows],
                    'conversation': _chat_conversation_dict(conv)}), 200


# ===================================================================================================
# Course-finding chat (course_chat.py). Same rules as the tutor chat: the Groq interpreter only reads
# messages; every course shown is a published database row, filtered and ranked in code.
# ===================================================================================================

_COURSE_LEAN_KEYS = ('id', 'match_score', 'breakdown', 'why')


def _course_section_titles(course_ids):
    """{course_id: [section titles in order]}, one query, so the chat can match a course's real content."""
    if not course_ids:
        return {}
    out = {}
    for sec in CourseSection.query.filter(CourseSection.course_id.in_(list(course_ids))) \
            .order_by(CourseSection.course_id, CourseSection.order, CourseSection.id).all():
        out.setdefault(sec.course_id, []).append(sec.title)
    return out


def _student_chat_style(uid):
    """The learning style from the student's EduConnect survey, as course_chat names it, or None."""
    profile = StudentProfile.query.filter_by(user_id=uid).first()
    raw = (profile.learning_style or '').lower() if profile else ''
    for key, words in (('kinesthetic', ('kin', 'hands', 'practical', 'doing')), ('reading', ('read', 'writ')),
                       ('auditory', ('audit', 'listen', 'audio')), ('visual', ('visual', 'see', 'video'))):
        if any(w in raw for w in words):
            return key
    return None


def _course_chat_catalogue(uid):
    """Published courses as plain dicts, with this student's enrollments flagged and section titles."""
    enrolled = {e.course_id for e in Enrollment.query.filter_by(student_id=uid).all()}
    courses = Course.query.filter_by(published=True).all()
    sections = _course_section_titles([c.id for c in courses])
    out = []
    for c in courses:
        tutor_user = c.tutor.user if c.tutor else None
        out.append({
            'id': c.id, 'title': c.title, 'description': c.description, 'category': c.category,
            'level': c.level, 'duration': c.duration, 'price': c.price or 0.0, 'rating': c.rating or 0.0,
            'total_students': c.total_students or 0, 'offline_available': bool(c.offline_available),
            'tutor_name': tutor_user.full_name if tutor_user else 'Unknown',
            'tutor_user_id': tutor_user.id if tutor_user else None,
            'enrolled': c.id in enrolled, 'sections': sections.get(c.id, []),
        })
    return out


def _course_lean_groups(groups):
    return [{'key': g['key'], 'title': g['title'], 'subtitle': g.get('subtitle', ''),
             'matches': [{k: m.get(k) for k in _COURSE_LEAN_KEYS} for m in g['matches']]} for g in groups]


def _course_hydrate_payload(payload):
    """Stored results hold course ids + scores only; course details are read from the database now, so
    a resumed chat never shows a stale price, and deleted or unpublished courses drop out."""
    payload = dict(payload or {})
    groups = payload.get('groups')
    if not groups:
        return payload
    ids = [m['id'] for g in groups for m in g['matches']]
    rows = {c.id: c for c in Course.query.filter(Course.id.in_(ids), Course.published.is_(True)).all()} if ids else {}
    sections = _course_section_titles(rows.keys())
    out = []
    for g in groups:
        ms = []
        for m in g['matches']:
            c = rows.get(m['id'])
            if not c:
                continue
            tutor_user = c.tutor.user if c.tutor else None
            info = {'title': c.title, 'description': c.description}
            ms.append({**m, 'title': c.title, 'description': c.description, 'category': c.category,
                       'sections': sections.get(c.id, [])[:4],
                       'learning_styles': [course_chat.STYLE_SHORT[x] for x in course_chat.course_styles(info)],
                       'level': c.level, 'duration': c.duration, 'price': c.price or 0.0, 'rating': c.rating or 0.0,
                       'total_students': c.total_students or 0, 'offline_available': bool(c.offline_available),
                       'tutor_name': tutor_user.full_name if tutor_user else 'Unknown',
                       'tutor_user_id': tutor_user.id if tutor_user else None})
        if ms:
            out.append({**g, 'matches': ms})
    payload['groups'] = out
    return payload


def _course_message_dict(row):
    payload = _safe_json(row.payload, {}) if row.role == 'assistant' else {}
    return {'id': row.id, 'role': row.role, 'kind': row.kind, 'text': row.text,
            'payload': _course_hydrate_payload(payload), 'created_at': row.created_at.isoformat() + 'Z'}


def _course_conversation_dict(conv, messages=None):
    req = ai_prompt_matcher.clean_requirements(_safe_json(conv.requirements, {}))
    state = course_chat.clean_state(_safe_json(conv.state, {}))
    d = {'id': conv.id, 'title': conv.title or 'New chat', 'created_at': conv.created_at.isoformat() + 'Z',
         'updated_at': conv.updated_at.isoformat() + 'Z', 'requirements': req,
         'profile': course_chat.public_profile(req, state),
         'awaiting': state.get('awaiting'), 'last_question_field': state.get('last_question_field')}
    if messages is not None:
        d['messages'] = [_course_message_dict(m) for m in messages]
    return d


def _course_chat_title(req, state):
    bits = [course_chat.describe_content(state)] if course_chat.content_known(state) else \
        [s.title() for s in req.get('subjects') or []][:2]
    bits = [b[:1].upper() + b[1:] for b in bits]
    if state['prefs'].get('difficulty') in course_chat.DIFFICULTIES:
        bits.append(state['prefs']['difficulty'].title())
    return ('Courses: ' + ' · '.join(bits))[:100] if bits else 'New course search'


def _course_chat_create(uid):
    conv = ChatConversation(user_id=uid, title='New course search',
                            requirements=json.dumps(ai_prompt_matcher.empty_requirements()),
                            state=json.dumps(course_chat.clean_state(None)))
    db.session.add(conv)
    db.session.flush()
    _chat_add(conv, 'assistant', course_chat.WELCOME, 'message', {'quick_replies': course_chat.QUICK_START})
    db.session.commit()
    return conv


@app.route('/api/course-chat/conversations', methods=['GET'])
@jwt_required()
def course_chat_list():
    uid = int(get_jwt_identity())
    rows = (ChatConversation.query.filter_by(user_id=uid)
            .order_by(ChatConversation.updated_at.desc()).limit(200).all())
    out = []
    for c in [c for c in rows if _is_course_conv(c)][:50]:
        last = (ChatMessage.query.filter_by(conversation_id=c.id, role='user')
                .order_by(ChatMessage.id.desc()).first())
        out.append({'id': c.id, 'title': c.title or 'New course search', 'updated_at': c.updated_at.isoformat() + 'Z',
                    'preview': (last.text[:80] if last and last.text else '')})
    return jsonify({'success': True, 'conversations': out}), 200


@app.route('/api/course-chat/conversations', methods=['POST'])
@jwt_required()
def course_chat_create():
    uid = int(get_jwt_identity())
    conv = _course_chat_create(uid)
    msgs = ChatMessage.query.filter_by(conversation_id=conv.id).order_by(ChatMessage.id).all()
    return jsonify({'success': True, 'conversation': _course_conversation_dict(conv, msgs)}), 201


@app.route('/api/course-chat/conversations/<int:conv_id>', methods=['GET'])
@jwt_required()
def course_chat_get(conv_id):
    uid, conv = _chat_conversation_or_404(conv_id, courses=True)
    if not conv:
        return jsonify({'success': False, 'error': 'Conversation not found'}), 404
    msgs = ChatMessage.query.filter_by(conversation_id=conv.id).order_by(ChatMessage.id).all()
    return jsonify({'success': True, 'conversation': _course_conversation_dict(conv, msgs)}), 200


@app.route('/api/course-chat/conversations/<int:conv_id>', methods=['DELETE'])
@jwt_required()
def course_chat_delete(conv_id):
    uid, conv = _chat_conversation_or_404(conv_id, courses=True)
    if not conv:
        return jsonify({'success': False, 'error': 'Conversation not found'}), 404
    ChatMessage.query.filter_by(conversation_id=conv.id).delete()
    db.session.delete(conv)
    db.session.commit()
    return jsonify({'success': True}), 200


@app.route('/api/course-chat/conversations/<int:conv_id>/messages', methods=['POST'])
@jwt_required()
def course_chat_send(conv_id):
    """One student message: interpret it (same Groq interpreter as the tutor chat), update the stored
    requirements, ask the one question the search needs or search the real course catalogue.
    Response has the same shape as /api/chat/conversations/<id>/messages."""
    uid, conv = _chat_conversation_or_404(conv_id, courses=True)
    if not conv:
        return jsonify({'success': False, 'error': 'Conversation not found'}), 404
    data = request.get_json(silent=True) or {}
    text = (data.get('message') or '').strip()
    if not text:
        return jsonify({'success': False, 'error': 'Please type a message.'}), 400
    if len(text) > CHAT_MAX_CHARS:
        return jsonify({'success': False, 'error': f'Messages are limited to {CHAT_MAX_CHARS} characters.'}), 400
    if ChatMessage.query.filter_by(conversation_id=conv.id).count() >= CHAT_MAX_MESSAGES:
        return jsonify({'success': False, 'error': 'This conversation is full. Please start a new chat.'}), 400
    try:
        user_row = _chat_add(conv, 'user', text, 'message')
        req = ai_prompt_matcher.clean_requirements(_safe_json(conv.requirements, {}))
        state = _safe_json(conv.state, {})

        def interpret(message, requirements=None, last_question_field=None):
            return ai_prompt_matcher.interpret_message(message, prior=requirements,
                                                       last_question_field=last_question_field)

        out = course_chat.process_turn(text, req, state, interpret=interpret,
                                       load_courses=lambda: _course_chat_catalogue(uid),
                                       student_style=_student_chat_style(uid))
        if out['new_conversation']:
            db.session.commit()
            new = _course_chat_create(uid)
            msgs = ChatMessage.query.filter_by(conversation_id=new.id).order_by(ChatMessage.id).all()
            return jsonify({'success': True, 'new_conversation': True, 'kind': 'message',
                            'conversation': _course_conversation_dict(new, msgs),
                            'previous_conversation_id': conv.id}), 200
        rows = []
        for m in out['messages']:
            payload = dict(m.get('payload') or {})
            if payload.get('groups'):
                payload['groups'] = _course_lean_groups(payload['groups'])
            rows.append(_chat_add(conv, 'assistant', m['text'], m['kind'], payload))
        conv.requirements = json.dumps(out['requirements'])
        conv.state = json.dumps(out['state'])
        conv.updated_at = datetime.utcnow()
        conv.title = _course_chat_title(out['requirements'], course_chat.clean_state(out['state']))
        db.session.commit()
        final = out['messages'][-1] if out['messages'] else {'kind': 'message'}
        status = (final.get('payload') or {}).get('status')
        resp = {'success': True, 'kind': 'no_match' if status == 'no_match' else final['kind'],
                'requirements_updated': out['requirements_updated'], 'changes': out['changes'],
                'matching_triggered': out['matching_triggered'],
                'interpretation_source': out['interpretation_source'],
                'ai_enabled': ai_prompt_matcher.ai_available(),
                'user_message': _course_message_dict(user_row),
                'messages': [_course_message_dict(r) for r in rows],
                'conversation': _course_conversation_dict(conv)}
        if out['interpretation_source'] == 'keywords_fallback':
            resp['notice'] = ('The AI service is unavailable right now, so I read your message with the basic '
                              'keyword parser. Results still use only real course data.')
        return jsonify(resp), 200
    except Exception as e:
        db.session.rollback()
        print(f'Error in course_chat_send: {type(e).__name__}: {e}')
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'kind': 'error',
                        'error': 'Sorry, something went wrong while finding courses. Please try again.'}), 500


@app.route('/api/debug/check-tutor-data', methods=['GET'])
@debug_only
def check_tutor_data():
    """Check for tutors with invalid data"""
    tutors = TutorProfile.query.filter_by(verified=True).all()
    
    issues = []
    for tutor in tutors:
        tutor_issues = {
            'id': tutor.id,
            'name': tutor.user.full_name if tutor.user else 'NO USER',
            'problems': []
        }
        
        # Check expertise
        try:
            expertise = _safe_json(tutor.expertise, [])
            if not expertise:
                tutor_issues['problems'].append('No expertise')
            elif any(not e or not str(e).strip() for e in expertise):
                tutor_issues['problems'].append(f'Invalid expertise values: {expertise}')
        except:
            tutor_issues['problems'].append('Invalid expertise JSON')
        
        # Check languages
        try:
            languages = _safe_json(tutor.languages, [])
            if not languages:
                tutor_issues['problems'].append('No languages')
            elif any(not l or not str(l).strip() for l in languages):
                tutor_issues['problems'].append(f'Invalid language values: {languages}')
        except:
            tutor_issues['problems'].append('Invalid languages JSON')
        
        if tutor_issues['problems']:
            issues.append(tutor_issues)
    
    return jsonify({
        'total_tutors': len(tutors),
        'tutors_with_issues': len(issues),
        'issues': issues
    }), 200
@app.route('/api/debug/test-match', methods=['POST'])
@debug_only
def test_match():
    """Debug matching with detailed logging"""
    try:
        data = request.get_json()
        student_profile = data.get('student_profile')
        
        print("\n" + "="*70)
        print("DEBUG: Testing Match")
        print("="*70)
        print(f"Student profile received: {json.dumps(student_profile, indent=2)}")
        
        # Check for None values
        none_fields = []
        for key, value in student_profile.items():
            if value is None:
                none_fields.append(key)
            elif isinstance(value, list):
                if None in value:
                    none_fields.append(f"{key} (contains None)")
        
        if none_fields:
            print(f"⚠️ WARNING: Fields with None values: {none_fields}")
        
        # Test prepare_student_features
        try:
            student_features = rl_system.prepare_student_features(student_profile)
            print(f"✅ Student features prepared: {student_features}")
        except Exception as e:
            print(f"❌ Error in prepare_student_features: {e}")
            import traceback
            traceback.print_exc()
            return jsonify({'error': f'Error preparing student features: {str(e)}'}), 500
        
        # Get tutors
        tutors = db.session.query(TutorProfile).join(User).filter(
            User.user_type == 'tutor',
            TutorProfile.verified == True
        ).all()
        
        print(f"Found {len(tutors)} tutors")
        
        # Test each tutor
        for tutor in tutors:
            try:
                expertise = _safe_json(tutor.expertise, [])
                languages = _safe_json(tutor.languages, [])
                
                tutor_dict = {
                    'id': tutor.user_id,
                    'name': tutor.user.full_name,
                    'expertise': expertise,
                    'languages': languages,
                    'availability': _safe_json(tutor.availability, {}),
                    'rating': tutor.rating or 4.0,
                    'total_sessions': tutor.total_sessions or 0,
                    'teaching_style': getattr(tutor, 'teaching_style', 'adaptive')
                }
                
                print(f"\nTesting tutor: {tutor_dict['name']}")
                print(f"  Expertise: {tutor_dict['expertise']}")
                print(f"  Languages: {tutor_dict['languages']}")
                
                # Test prepare_tutor_features
                tutor_features = rl_system.prepare_tutor_features(tutor_dict)
                print(f"  ✅ Tutor features prepared: {tutor_features}")
                
            except Exception as e:
                print(f"  ❌ Error with tutor {tutor.user.full_name}: {e}")
                import traceback
                traceback.print_exc()
        
        return jsonify({'success': True, 'message': 'Check server logs'}), 200
        
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


# ============================================================================
# ASSIGNMENT ENDPOINTS
# ============================================================================

@app.route('/api/student/assignments', methods=['GET'])
@jwt_required()
def get_student_assignments():
    """Get all assignments for a student"""
    try:
        user_id_str = get_jwt_identity()
        user_id = int(user_id_str)
        user = User.query.get(user_id)
        
        if not user or user.user_type != 'student':
            return jsonify({'error': 'Only students can access assignments'}), 403
        
        # Get all enrolled courses
        enrollments = Enrollment.query.filter_by(student_id=user_id).all()
        course_ids = [e.course_id for e in enrollments]
        
        # Get assignments for enrolled courses
        assignments = Assignment.query.filter(
            Assignment.course_id.in_(course_ids)
        ).order_by(Assignment.due_date.desc()).all()
        
        assignments_list = []
        for assignment in assignments:
            # Get submission if exists
            submission = AssignmentSubmission.query.filter_by(
                assignment_id=assignment.id,
                student_id=user_id
            ).first()
            
            course = Course.query.get(assignment.course_id)
            
            # Calculate class average
            all_submissions = AssignmentSubmission.query.filter_by(
                assignment_id=assignment.id,
                status='graded'
            ).all()
            
            class_average = None
            if all_submissions:
                scores = [s.score for s in all_submissions if s.score is not None]
                if scores:
                    class_average = round(sum(scores) / len(scores), 1)
            
            # Determine status
            status = 'pending'
            if submission:
                if submission.status == 'graded':
                    status = 'graded'
                elif submission.late_submission:
                    status = 'late'
                else:
                    status = 'submitted'
            
            assignment_data = {
                'id': assignment.id,
                'title': assignment.title,
                'description': assignment.description,
                'course': course.title if course else 'Unknown',
                'courseCode': course.category if course else 'N/A',
                'dueDate': assignment.due_date.strftime('%Y-%m-%d'),
                'submittedDate': submission.submitted_at.strftime('%Y-%m-%d') if submission else None,
                'status': status,
                'score': submission.score if submission else None,
                'maxScore': assignment.max_score,
                'classAverage': class_average,
                'grade': submission.grade if submission else None,
                'feedback': submission.feedback if submission else None,
                'comments': submission.comments if submission else None,
                'files': json.loads(submission.files) if submission and submission.files else [],
                'lateSubmission': submission.late_submission if submission else False,
                'professor': assignment.tutor.user.full_name if assignment.tutor else 'Unknown',
                'rubric': json.loads(submission.rubric_scores) if submission and submission.rubric_scores else []
            }
            
            assignments_list.append(assignment_data)
        
        return jsonify({'assignments': assignments_list}), 200
        
    except Exception as e:
        print(f"❌ [ASSIGNMENTS ERROR] {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': 'Failed to get assignments'}), 500


@app.route('/api/assignments/<int:assignment_id>/submit', methods=['POST'])
@jwt_required()
def submit_assignment(assignment_id):
    """Submit an assignment with Cloudinary upload"""
    try:
        user_id_str = get_jwt_identity()
        user_id = int(user_id_str)
        user = User.query.get(user_id)
        
        if not user or user.user_type != 'student':
            return jsonify({'error': 'Only students can submit assignments'}), 403
        
        assignment = Assignment.query.get(assignment_id)
        if not assignment:
            return jsonify({'error': 'Assignment not found'}), 404
        
        # Check if already submitted
        existing = AssignmentSubmission.query.filter_by(
            assignment_id=assignment_id,
            student_id=user_id
        ).first()
        
        if existing:
            return jsonify({'error': 'Assignment already submitted'}), 400
        
        # Handle file uploads to Cloudinary
        uploaded_files = []
        if 'files' in request.files:
            files = request.files.getlist('files')
            
            print(f"[ASSIGNMENT UPLOAD] 📤 Uploading {len(files)} files to Cloudinary")
            
            for file in files:
                if file.filename:
                    try:
                        filename = secure_filename(file.filename)
                        
                        # Determine resource type based on file extension
                        file_ext = filename.rsplit('.', 1)[1].lower() if '.' in filename else ''
                        
                        # Videos and audio files need resource_type='video'
                        # PDFs and documents need resource_type='raw'
                        # Images use resource_type='image' (default)
                        if file_ext in ['mp4', 'mov', 'avi', 'mkv', 'webm', 'mp3', 'wav']:
                            resource_type = 'video'
                        elif file_ext in ['pdf', 'doc', 'docx', 'txt', 'xls', 'xlsx', 'ppt', 'pptx', 'zip']:
                            resource_type = 'raw'
                        else:
                            resource_type = 'image'
                        
                        print(f"[ASSIGNMENT UPLOAD] Uploading {filename} as {resource_type}")
                        
                        # Upload to Cloudinary
                        upload_result = cloudinary.uploader.upload(
                            file,
                            resource_type=resource_type,
                            folder=f'assignments/{assignment_id}',
                            public_id=f"student_{user_id}_{datetime.utcnow().timestamp()}_{filename}",
                            overwrite=False
                        )
                        
                        file_url = upload_result['secure_url']
                        
                        uploaded_files.append({
                            'url': file_url,
                            'filename': filename,
                            'size': upload_result.get('bytes', 0),
                            'type': resource_type
                        })
                        
                        print(f"[ASSIGNMENT UPLOAD] ✅ Uploaded: {file_url}")
                        
                    except Exception as upload_error:
                        print(f"❌ [ASSIGNMENT UPLOAD] Failed to upload {filename}: {upload_error}")
                        # Continue with other files even if one fails
                        continue
        
        # Get comments
        comments = request.form.get('comments', '')
        
        # Check if late
        is_late = datetime.utcnow() > assignment.due_date
        
        # Create submission
        submission = AssignmentSubmission(
            assignment_id=assignment_id,
            student_id=user_id,
            status='submitted',
            comments=comments,
            files=json.dumps(uploaded_files),  # Store as JSON with URLs and metadata
            late_submission=is_late
        )
        
        db.session.add(submission)
        db.session.commit()
        
        print(f"✅ [ASSIGNMENT] Submission created: {submission.id}")
        print(f"✅ [ASSIGNMENT] Files uploaded: {len(uploaded_files)}")
        
        return jsonify({
            'message': 'Assignment submitted successfully',
            'submission_id': submission.id,
            'late': is_late,
            'files_uploaded': len(uploaded_files),
            'files': uploaded_files
        }), 201
        
    except Exception as e:
        db.session.rollback()
        print(f"❌ [SUBMIT ERROR] {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': 'Failed to submit assignment'}), 500

@app.route('/api/tutor/assignments/create', methods=['POST'])
@jwt_required()
def create_assignment():
    """Create a new assignment (tutor only)"""
    try:
        user_id_str = get_jwt_identity()
        user_id = int(user_id_str)
        user = User.query.get(user_id)
        
        if not user or user.user_type != 'tutor':
            return jsonify({'error': 'Only tutors can create assignments'}), 403
        
        tutor_profile = user.tutor_profile
        if not tutor_profile:
            return jsonify({'error': 'Tutor profile not found'}), 404
        
        data = request.get_json()
        
        # Validate required fields
        if not all(k in data for k in ['title', 'due_date', 'course_id']):
            return jsonify({'error': 'Missing required fields'}), 400
        
        # Parse due date
        due_date = datetime.strptime(data['due_date'], '%Y-%m-%d')
        
        assignment = Assignment(
            tutor_id=tutor_profile.id,
            course_id=data['course_id'],
            title=data['title'],
            description=data.get('description', ''),
            due_date=due_date,
            max_score=data.get('max_score', 100)
        )
        
        db.session.add(assignment)
        db.session.commit()
        
        return jsonify({
            'message': 'Assignment created successfully',
            'assignment_id': assignment.id
        }), 201
        
    except Exception as e:
        db.session.rollback()
        print(f"❌ [CREATE ASSIGNMENT ERROR] {str(e)}")
        return jsonify({'error': 'Failed to create assignment'}), 500


@app.route('/api/tutor/assignments/<int:assignment_id>/grade', methods=['POST'])
@jwt_required()
def grade_assignment(assignment_id):
    """Grade a student's assignment submission"""
    try:
        user_id_str = get_jwt_identity()
        user_id = int(user_id_str)
        user = User.query.get(user_id)
        
        if not user or user.user_type != 'tutor':
            return jsonify({'error': 'Only tutors can grade assignments'}), 403
        
        data = request.get_json()
        submission_id = data.get('submission_id')
        
        submission = AssignmentSubmission.query.get(submission_id)
        if not submission:
            return jsonify({'error': 'Submission not found'}), 404
        
        # Check ownership
        if submission.assignment.tutor.user_id != user_id:
            return jsonify({'error': 'Not authorized'}), 403
        
        # Update grade
        submission.score = data.get('score')
        submission.grade = data.get('grade')
        submission.feedback = data.get('feedback', '')
        submission.rubric_scores = json.dumps(data.get('rubric', []))
        submission.status = 'graded'
        
        db.session.commit()
        
        return jsonify({'message': 'Assignment graded successfully'}), 200
        
    except Exception as e:
        db.session.rollback()
        print(f"❌ [GRADE ERROR] {str(e)}")
        return jsonify({'error': 'Failed to grade assignment'}), 500


def _rateable_booking(student_id, tutor_id, booking_id=None):
    """A completed, not-yet-rated lesson between this student and tutor, or (None, error response).
    Ratings move the tutor's public star rating (part of every match score), so they are only
    accepted from students who actually had a lesson with the tutor, once per lesson."""
    q = Booking.query.filter(Booking.student_id == student_id, Booking.tutor_id == tutor_id,
                             Booking.status == 'completed')
    if booking_id is not None:
        q = q.filter(Booking.id == booking_id)
    unrated = q.filter(Booking.student_rated_at.is_(None)).order_by(Booking.start_at.desc().nullslast(),
                                                                       Booking.id.desc()).first()
    if unrated:
        return unrated, None
    if q.first():
        return None, (jsonify({'error': 'already_rated',
                               'message': 'You have already rated this lesson. Thank you!'}), 409)
    return None, (jsonify({'error': 'no_completed_lesson',
                           'message': 'You can rate a tutor after you have had a lesson with them.'}), 403)


def _record_rating(student_id, tutor_id, data):
    """Shared by both rating endpoints. Returns a Flask response."""
    outcome = data.get('outcome') or {}
    sat = outcome.get('satisfaction_rating')
    if isinstance(sat, bool) or not isinstance(sat, (int, float)) or not 1 <= sat <= 5:
        return jsonify({'error': 'satisfaction_rating must be a number from 1 to 5'}), 400
    sat = int(round(sat))
    try:
        booking_id = int(data['booking_id']) if data.get('booking_id') is not None else None
    except (TypeError, ValueError):
        return jsonify({'error': 'booking_id must be a number'}), 400
    tutor = db.session.query(TutorProfile).filter_by(user_id=tutor_id).first()
    if not tutor:
        return jsonify({'error': 'Tutor not found'}), 404
    booking, err = _rateable_booking(student_id, tutor_id, booking_id)
    if err:
        return err

    student = db.session.query(StudentProfile).filter_by(user_id=student_id).first()
    student_profile = _student_profile_dict(student) if student else {}
    tutor_profile = {
        'id': tutor.user_id,
        'expertise': _safe_json(tutor.expertise, []),
        'languages': _safe_json(tutor.languages, []),
        'availability': _safe_json(tutor.availability, {}),
        'rating': tutor.rating if tutor.rating is not None and tutor.rating > 0 else None,
        'total_sessions': tutor.total_sessions or 0,
        'teaching_style': tutor.teaching_style or 'adaptive',
        'teaching_levels': _safe_json(getattr(tutor, 'teaching_levels', None), []),
    }
    rl_outcome = {k: outcome[k] for k in ('completed', 'would_recommend', 'response_time', 'punctuality_score')
                  if k in outcome}
    rl_outcome['satisfaction_rating'] = sat
    reward = rl_system.record_match_outcome(student_id, tutor_id, student_profile, tutor_profile, rl_outcome)

    # Star rating: running average over rated lessons
    tutor.total_sessions = rl_system.tutor_performance[tutor_id]['total_matches']
    n = max(1, tutor.total_sessions or 1)
    tutor.rating = (tutor.rating * (n - 1) + sat) / n if tutor.rating and n > 1 else float(sat)
    booking.student_rated_at = datetime.utcnow()
    feedback = hybrid_ranker.record_rating_feedback(
        student_id, tutor_id, booking, {**data, 'would_recommend': outcome.get('would_recommend')}, sat)
    db.session.commit()
    save_model_if_needed()
    return jsonify({'success': True, 'reward': round(reward, 3), 'booking_id': booking.id,
                    'feedback_saved': feedback is not None, 'message': 'Feedback recorded'}), 200


@app.route('/api/match/record-outcome', methods=['POST'], endpoint="record-outcome")
@security.roles_required('student')
def record_match_outcome():
    """Rate a completed lesson (detailed form). Body: {tutor_id, booking_id?, outcome: {satisfaction_rating 1-5,
    completed, would_recommend, response_time, punctuality_score}}. Students only; one rating per lesson."""
    try:
        data = request.get_json(silent=True) or {}
        tutor_id = int(data.get('tutor_id'))
    except (TypeError, ValueError):
        return jsonify({'error': 'tutor_id is required'}), 400
    try:
        return _record_rating(int(get_jwt_identity()), tutor_id, data)
    except Exception as e:
        db.session.rollback()
        print(f"[RATING] record-outcome failed: {type(e).__name__}: {e}")
        return jsonify({'error': 'Could not save your rating. Please try again.'}), 500


@app.route('/api/match/quick-feedback', methods=['POST'], endpoint="quick feedback")
@security.roles_required('student')
def record_quick_feedback():
    """Rate a completed lesson. Body:
    {tutor_id, booking_id?, outcome: {satisfaction_rating 1-5, completed, would_recommend},
     approach_matched?, consent?, training_consent?}
    Students only, after a completed lesson with this tutor, once per lesson. With consent=true the
    answers are also stored for the matching evaluation (and, with training_consent=true, for training)."""
    try:
        data = request.get_json(silent=True) or {}
        tutor_id = int(data.get('tutor_id'))
    except (TypeError, ValueError):
        return jsonify({'error': 'tutor_id is required'}), 400
    try:
        return _record_rating(int(get_jwt_identity()), tutor_id, data)
    except Exception as e:
        db.session.rollback()
        print(f"[RATING] quick-feedback failed: {type(e).__name__}: {e}")
        return jsonify({'error': 'Could not save your rating. Please try again.'}), 500


@app.route('/api/tutor/performance/<tutor_id>', methods=['GET'])
@jwt_required()
def get_tutor_performance(tutor_id):
    """
    Get detailed performance metrics for a tutor
    """
    try:
        perf = rl_system.tutor_performance[int(tutor_id)]
        
        if perf['total_matches'] == 0:
            return jsonify({
                'success': True,
                'has_data': False,
                'message': 'No performance data yet'
            }), 200
        
        return jsonify({
            'success': True,
            'has_data': True,
            'performance': {
                'total_matches': perf['total_matches'],
                'successful_matches': perf['successful_matches'],
                'success_rate': perf['successful_matches'] / perf['total_matches'],
                'avg_satisfaction': perf['avg_satisfaction'],
                'completion_rate': perf['completion_rate'],
                'student_retention': perf['student_retention'],
                'response_time_score': perf['response_time_score'],
                'reliability_score': perf['reliability_score'],
                'overall_score': rl_system.calculate_tutor_performance_score(tutor_id)
            }
        }), 200
        
    except Exception as e:
        print(f"Error in get_tutor_performance: {str(e)}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/student/preferences', methods=['GET'])
@jwt_required()
def get_student_preferences():
    """
    Get learned preferences for current student
    """
    try:
        student_id = get_jwt_identity()
        prefs = rl_system.student_preferences[student_id]
        
        if not prefs['match_history']:
            return jsonify({
                'success': True,
                'has_data': False,
                'message': 'No learning data yet'
            }), 200
        
        return jsonify({
            'success': True,
            'has_data': True,
            'preferences': {
                'total_matches': len(prefs['match_history']),
                'avg_satisfaction': (
                    sum(prefs['satisfaction_history']) / len(prefs['satisfaction_history'])
                    if prefs['satisfaction_history'] else 0
                ),
                'weight_adjustments': prefs['weight_adjustments'],
                'recent_matches': prefs['match_history'][-5:]  # Last 5
            }
        }), 200
        
    except Exception as e:
        print(f"Error in get_student_preferences: {str(e)}")
        return jsonify({'error': str(e)}), 500


# Manual model management endpoints (admin only)
@app.route('/api/admin/rl-model/save', methods=['POST'])
@jwt_required()
def admin_save_model():
    """Admin endpoint to manually save model"""
    try:
        if not _is_admin(get_jwt_identity()):
            return jsonify({'error': 'Admin only'}), 403
        rl_system.save_model(MODEL_PATH)
        return jsonify({
            'success': True,
            'message': 'Model saved successfully'
        }), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/admin/rl-model/stats', methods=['GET'])
@jwt_required()
def admin_get_stats():
    """Get overall RL system statistics"""
    try:
        if not _is_admin(get_jwt_identity()):
            return jsonify({'error': 'Admin only'}), 403
        total_tutors = len(rl_system.tutor_performance)
        total_students = len(rl_system.student_preferences)
        total_matches = sum(
            perf['total_matches'] 
            for perf in rl_system.tutor_performance.values()
        )
        
        return jsonify({
            'success': True,
            'stats': {
                'total_tutors_tracked': total_tutors,
                'total_students_tracked': total_students,
                'total_matches_recorded': total_matches,
                'model_updates': update_counter,
                'exploration_rate': rl_system.epsilon
            }
        }), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500
@app.route('/api/debug/check-profile/<int:profile_id>', methods=['GET'])
@debug_only
def debug_check_profile(profile_id):
    """Debug endpoint to check tutor profile"""
    try:
        profile = TutorProfile.query.get(profile_id)
        
        if not profile:
            return jsonify({'error': 'Profile not found'}), 404
        
        return jsonify({
            'profile_id': profile.id,
            'user_id': profile.user_id,
            'verified': profile.verified,
            'verified_type': str(type(profile.verified)),
            'verified_repr': repr(profile.verified),
            'bio': profile.bio[:50] if profile.bio else None,
            'expertise': profile.expertise[:50] if profile.expertise else None,
        }), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# ============================================================================
# TEST/DEBUG ENDPOINTS
# ============================================================================

@app.route('/api/test', methods=['GET'])
@debug_only
def test_endpoint():
    """Test endpoint to verify server is working"""
    print("[TEST] Test endpoint was hit!")
    return jsonify({
        'message': 'Server is working!',
        'timestamp': datetime.utcnow().isoformat()
    }), 200

@app.route('/api/debug/request', methods=['POST'])
@debug_only
def debug_request():
    """Debug endpoint to see what data is being sent"""
    print("\n" + "="*70)
    print("[DEBUG] Request received!")
    print("="*70)
    print(f"Method: {request.method}")
    print(f"Headers: {dict(request.headers)}")
    print(f"Content-Type: {request.content_type}")
    print(f"Data: {request.get_data(as_text=True)}")
    
    try:
        json_data = request.get_json(force=True)
        print(f"JSON Data: {json.dumps(json_data, indent=2)}")
    except Exception as e:
        print(f"Could not parse JSON: {e}")
    
    print("="*70 + "\n")
    
    return jsonify({'received': True}), 200

# ============================================================================
# STUDENT ENDPOINTS
# ============================================================================

@app.route('/api/student/survey', methods=['POST'], endpoint="Survey")
@jwt_required()
def save_student_survey():
    """Save student survey/preferences - with comprehensive debugging"""
    
    print("\n" + "🔵"*35)
    print("🔵 SURVEY ENDPOINT HIT!")
    print("🔵"*35)
    
    # Handle OPTIONS request for CORS preflight

    
    try:
        print(f"[SURVEY] Method: {request.method}")
        print(f"[SURVEY] Headers: {dict(request.headers)}")
        
        # Get user identity - convert to int
        user_id_str = get_jwt_identity()
        print(f"[SURVEY] User ID (string): {user_id_str}")
        
        if not user_id_str:
            print("[SURVEY ERROR] No user_id - authentication failed")
            return jsonify({'error': 'Authentication required'}), 401
        
        # Convert string ID to integer
        user_id = int(user_id_str)
        print(f"[SURVEY] User ID (converted to int): {user_id}")
        
        user = User.query.get(user_id)
        
        if not user:
            print(f"[SURVEY ERROR] User not found: {user_id}")
            return jsonify({'error': 'User not found'}), 404
            
        if user.user_type != 'student':
            print(f"[SURVEY ERROR] User is not a student: {user.user_type}")
            return jsonify({'error': 'Only students can complete surveys'}), 403
        
        # Get request data
        raw_data = request.get_data(as_text=True)
        print(f"[SURVEY] Raw data: {raw_data}")
        
        data = request.get_json(force=True, silent=True)
        
        # Debug: Print received data
        print(f"[SURVEY] Parsed JSON data:")
        print(json.dumps(data, indent=2))
        
        if not data:
            print("[SURVEY ERROR] No data provided or couldn't parse JSON")
            return jsonify({'error': 'No data provided'}), 400
        
        # Get or create student profile
        profile = user.student_profile
        if not profile:
            print(f"[SURVEY] Creating new profile for user {user_id}")
            profile = StudentProfile(user_id=user.id)
            db.session.add(profile)
            db.session.flush()
        else:
            print(f"[SURVEY] Updating existing profile {profile.id}")
        
        # Handle different possible field names from frontend
        # Support both camelCase and snake_case
        profile.learning_style = _first(data, 'learningStyle', 'learning_style', 'style')
        print(f"[SURVEY] Learning style: {profile.learning_style}")
        
        # Handle subjects - can be array or string
        subjects = data.get('subjects') or data.get('preferred_subjects') or []
        if isinstance(subjects, str):
            subjects = [s.strip() for s in subjects.split(',')]
        profile.preferred_subjects = json.dumps(subjects)
        print(f"[SURVEY] Subjects: {subjects}")
        
        # Handle skill level
        profile.skill_level = _first(data, 'skillLevel', 'skill_level', 'level')
        print(f"[SURVEY] Skill level: {profile.skill_level}")
        
        # Handle goals
        profile.learning_goals = (
            data.get('goals') or 
            data.get('learning_goals') or 
            data.get('learningGoals') or
            ''
        )
        
        # Handle availability
        profile.available_time = _first(data, 'availability', 'available_time', 'availableTime')
        print(f"[SURVEY] Availability: {profile.available_time}")
        
        # Handle languages
        languages = _first(data, 'languages', 'preferred_languages', 'preferredLanguages') or []
        if isinstance(languages, str):
            languages = [lang.strip() for lang in languages.split(',')]
        profile.preferred_languages = json.dumps(languages)
        print(f"[SURVEY] Languages: {languages}")
        
        # Optional: detailed scores (default to 5 if not provided)
        profile.math_score = _opt_int(data, 'mathScore', 'math_score')
        profile.science_score = _opt_int(data, 'scienceScore', 'science_score')
        profile.language_score = _opt_int(data, 'languageScore', 'language_score')
        profile.tech_score = _opt_int(data, 'techScore', 'tech_score')
        profile.motivation_level = _opt_int(data, 'motivationLevel', 'motivation_level')
        if 'selected_goals' in data:
            profile.selected_goals = json.dumps(data['selected_goals'])
        if 'tutor_gender_preference' in data:
            profile.tutor_gender_preference = data['tutor_gender_preference']
        if 'selected_goals' in data:
            profile.selected_goals = json.dumps(data['selected_goals'])
        profile.survey_completed = True


        print("[SURVEY] About to commit to database...")
        
        # Commit to database
        db.session.commit()
        
        print(f"✅ [SURVEY] Successfully saved survey for user {user_id}")
        
        response_data = {
            'message': 'Survey saved successfully',
            'profile': {
                'id': profile.id,
                'learning_style': profile.learning_style,
                'preferred_subjects': json.loads(profile.preferred_subjects or '[]'),
                'skill_level': profile.skill_level,
                'available_time': profile.available_time,
                'survey_completed': profile.survey_completed,
                'tutor_gender_preference': profile.tutor_gender_preference,  # ← add this
                'selected_goals': json.loads(profile.selected_goals or '[]')
            }
        }
        
        print(f"[SURVEY] Sending response: {json.dumps(response_data, indent=2)}")
        print("🔵"*35 + "\n")
        
        return jsonify(response_data), 200
        
    except Exception as e:
        db.session.rollback()
        error_message = str(e)
        print(f"❌ [SURVEY ERROR] Exception: {error_message}")
        import traceback
        print(traceback.format_exc())
        print("🔵"*35 + "\n")
        
        return jsonify({
            'error': 'Failed to save survey',
            'details': error_message
        }), 500

def _student_survey_dict(profile):
    """Only the answers the student gave in the learning survey."""
    if not profile:
        return None
    return {
        'math_score': profile.math_score,
        'science_score': profile.science_score,
        'language_score': profile.language_score,
        'tech_score': profile.tech_score,
        'motivation_level': profile.motivation_level,
        'learning_style': profile.learning_style,
        'skill_level': profile.skill_level,
        'available_time': profile.available_time,
        'preferred_subjects': json.loads(profile.preferred_subjects or '[]'),
        'preferred_languages': json.loads(profile.preferred_languages or '[]'),
        'selected_goals': json.loads(profile.selected_goals or '[]'),
        'tutor_gender_preference': profile.tutor_gender_preference or 'no_preference',
        'survey_completed': bool(profile.survey_completed),
    }


@app.route('/api/tutor/students/<int:student_id>/profile', methods=['GET'])
@jwt_required()
def tutor_view_student_profile(student_id):
    """Tutor views a student's survey answers. Only allowed when the tutor
    and the student already have a conversation together."""
    try:
        tutor_user_id = int(get_jwt_identity())
        tutor = db.session.get(User, tutor_user_id)
        if not tutor or tutor.user_type != 'tutor':
            return jsonify({'error': 'Only tutors can view student profiles'}), 403

        student = db.session.get(User, student_id)
        if not student or student.user_type != 'student':
            return jsonify({'error': 'Student not found'}), 404

        linked = Conversation.query.filter(
            or_(
                and_(Conversation.participant1_id == tutor_user_id, Conversation.participant2_id == student_id),
                and_(Conversation.participant1_id == student_id, Conversation.participant2_id == tutor_user_id),
            )
        ).first()
        if not linked:
            return jsonify({'error': 'You can only view students you are chatting with'}), 403

        return jsonify({
            'student': {'id': student.id, 'full_name': student.full_name},
            'survey': _student_survey_dict(student.student_profile),
        }), 200
    except Exception as e:
        print(f"[ERROR] tutor_view_student_profile: {e}")
        return jsonify({'error': 'Failed to load student profile'}), 500


@app.route('/api/student/profile', methods=['GET'])
@jwt_required()
def get_student_profile_enhanced():
    """Get enhanced student profile with all details"""
    user_id_str = get_jwt_identity()
    user_id = int(user_id_str)
    user = User.query.get(user_id)
    
    if not user or user.user_type != 'student':
        return jsonify({'error': 'Not authorized'}), 403
    
    profile = user.student_profile
    
    if not profile:
        return jsonify({
            'profile': None,
            'survey_completed': False
        }), 200
    
    return jsonify({
        'profile': {
            # Learning preferences
            'learning_style': profile.learning_style,
            'preferred_subjects': json.loads(profile.preferred_subjects or '[]'),
            'skill_level': profile.skill_level,
            'learning_goals': profile.learning_goals,
            'available_time': profile.available_time,
            'preferred_languages': json.loads(profile.preferred_languages or '[]'),
            'survey_completed': profile.survey_completed,
            
            # Skills assessment
            'math_score': profile.math_score,
            'science_score': profile.science_score,
            'language_score': profile.language_score,
            'tech_score': profile.tech_score,
            'motivation_level': profile.motivation_level,
            'selected_goals': json.loads(profile.selected_goals or '[]'),
            'tutor_gender_preference': profile.tutor_gender_preference or 'no_preference',
            
            # Additional fields (add these to StudentProfile model)
            'bio': getattr(profile, 'bio', ''),
            'weekly_study_hours': getattr(profile, 'weekly_study_hours', ''),
            'preferred_session_length': getattr(profile, 'preferred_session_length', '60'),
            'learning_pace': getattr(profile, 'learning_pace', 'moderate'),
            'college': profile.college or '',
            'grade': profile.grade or ''
        }
    }), 200


@app.route('/api/upload/material', methods=['POST', 'OPTIONS'], endpoint='upload_material')
@jwt_required()
def upload_material():
    """Upload course material to Cloudinary"""
    
    if request.method == 'OPTIONS':
        return '', 200
    
    try:
        print("\n" + "📤"*35)
        print("📤 MATERIAL UPLOAD TO CLOUDINARY!")
        print("📤"*35)
        
        # Get and validate user
        user_id_str = get_jwt_identity()
        if not user_id_str:
            return jsonify({'error': 'Authentication required'}), 401
        
        user_id = int(user_id_str)
        user = User.query.get(user_id)
        
        if not user or user.user_type != 'tutor':
            return jsonify({'error': 'Only tutors can upload materials'}), 403
        
        # Validate course_id
        course_id = request.form.get('course_id')
        if not course_id:
            return jsonify({'error': 'Course ID is required'}), 400
        
        course_id = int(course_id)
        course = Course.query.get(course_id)
        
        if not course:
            return jsonify({'error': 'Course not found'}), 404
        
        # Check ownership
        if course.tutor.user_id != user.id:
            return jsonify({'error': 'Not authorized to upload to this course'}), 403
        
        # Validate file
        if 'file' not in request.files:
            return jsonify({'error': 'No file provided'}), 400
        
        file = request.files['file']
        
        if file.filename == '':
            return jsonify({'error': 'No file selected'}), 400
        
        # Get material metadata
        material_title = request.form.get('title', file.filename)
        material_type = request.form.get('type', 'document')
        order = int(request.form.get('order', 0))
        duration = request.form.get('duration', 0)
        
        print(f"[UPLOAD] File: {file.filename}")
        print(f"[UPLOAD] Title: {material_title}")
        print(f"[UPLOAD] Type: {material_type}")
        print(f"[UPLOAD] Course ID: {course_id}")
        
        # Validate file size (500MB max)
        file.seek(0, os.SEEK_END)
        file_size = file.tell()
        file.seek(0)
        
        if file_size > 500 * 1024 * 1024:
            return jsonify({'error': 'File too large (max 500MB)'}), 400
        
        # Determine Cloudinary resource type
        file_ext = file.filename.rsplit('.', 1)[1].lower() if '.' in file.filename else ''
        
        if file_ext in ['mp4', 'mov', 'avi', 'mkv', 'webm', 'mp3', 'wav', 'ogg']:
            resource_type = 'video'
        elif file_ext in ['pdf', 'doc', 'docx', 'txt', 'xls', 'xlsx', 'ppt', 'pptx', 'zip']:
            resource_type = 'raw'
        else:
            resource_type = 'image'
        
        print(f"[UPLOAD] Resource type: {resource_type}")
        print(f"[UPLOAD] Uploading to Cloudinary...")
        
        # Secure filename
        filename = secure_filename(file.filename)
        
        # Upload to Cloudinary
        upload_result = cloudinary.uploader.upload(
            file,
            resource_type=resource_type,
            folder=f'course-materials/{course_id}',
            public_id=f"{datetime.utcnow().timestamp()}_{filename}",
            overwrite=False
        )
        
        cloudinary_url = upload_result['secure_url']
        public_id = upload_result['public_id']
        
        print(f"[UPLOAD] ✅ Uploaded to Cloudinary: {cloudinary_url}")
        section_id_raw = request.form.get('section_id')
        section_id = int(section_id_raw) if section_id_raw else None
        # Create database record with Cloudinary URL
        material = CourseMaterial(
            course_id=course_id,
            section_id=section_id,
            title=material_title,
            material_type=material_type,
            file_path=cloudinary_url,  # ✅ Store Cloudinary URL
            file_size=file_size,
            order=order,
            duration=int(duration) if duration else None
        )
        
        db.session.add(material)
        db.session.commit()
        
        print(f"✅ [UPLOAD] Material uploaded successfully with ID: {material.id}")
        print("📤"*35 + "\n")
        
        return jsonify({
            'message': 'Material uploaded successfully',
            'material': {
                'id': material.id,
                'course_id': course_id,
                'title': material.title,
                'type': material.material_type,
                'file_size': material.file_size,
                'file_url': cloudinary_url,
                'public_id': public_id,
                'order': material.order,
                'duration': material.duration,
                'created_at': material.created_at.isoformat()
            }
        }), 201
        
    except Exception as e:
        db.session.rollback()
        print(f"❌ [UPLOAD ERROR] Exception: {str(e)}")
        import traceback
        traceback.print_exc()
        print("📤"*35 + "\n")
        
        return jsonify({
            'error': 'Failed to upload material',
            'details': str(e)
        }), 500
# GET sections for a course
@app.route('/api/courses/<int:course_id>/sections', methods=['GET'])
def get_course_sections(course_id):
    try:
        course = Course.query.get(course_id)
        if not course:
            return jsonify({'error': 'Course not found'}), 404
        
        sections = CourseSection.query.filter_by(
            course_id=course_id
        ).order_by(CourseSection.order).all()
        
        sections_list = []
        for section in sections:
            materials = CourseMaterial.query.filter_by(
                section_id=section.id
            ).order_by(CourseMaterial.order).all()
            
            sections_list.append({
                'id': section.id,
                'title': section.title,
                'description': section.description,
                'order': section.order,
                'material_count': len(materials),
                'materials': [{
                    'id': m.id,
                    'title': m.title,
                    'type': m.material_type,
                    'file_path': m.file_path,
                    'file_size': m.file_size,
                    'duration': m.duration,
                    'order': m.order,
                } for m in materials]
            })
        
        return jsonify({'sections': sections_list}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# POST create a section
@app.route('/api/courses/<int:course_id>/sections', methods=['POST'])
@jwt_required()
def create_course_section(course_id):
    try:
        user_id = int(get_jwt_identity())
        user = User.query.get(user_id)
        
        if not user or user.user_type != 'tutor':
            return jsonify({'error': 'Only tutors can create sections'}), 403
        
        course = Course.query.get(course_id)
        if not course or course.tutor.user_id != user_id:
            return jsonify({'error': 'Course not found or not authorized'}), 404
        
        data = request.get_json()
        if not data.get('title'):
            return jsonify({'error': 'Section title is required'}), 400
        
        section = CourseSection(
            course_id=course_id,
            title=data['title'],
            description=data.get('description', ''),
            order=data.get('order', 0)
        )
        db.session.add(section)
        db.session.commit()
        
        return jsonify({
            'message': 'Section created successfully',
            'section': {
                'id': section.id,
                'title': section.title,
                'description': section.description,
                'order': section.order,
                'material_count': 0,
                'materials': []
            }
        }), 201
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


# DELETE a section
@app.route('/api/sections/<int:section_id>', methods=['DELETE'])
@jwt_required()
def delete_section(section_id):
    try:
        user_id = int(get_jwt_identity())
        user = User.query.get(user_id)
        
        if not user or user.user_type != 'tutor':
            return jsonify({'error': 'Not authorized'}), 403
        
        section = CourseSection.query.get(section_id)
        if not section:
            return jsonify({'error': 'Section not found'}), 404
        
        if section.course.tutor.user_id != user_id:
            return jsonify({'error': 'Not authorized'}), 403
        
        db.session.delete(section)
        db.session.commit()
        return jsonify({'message': 'Section deleted'}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500
@app.route('/api/courses/<int:course_id>/materials', methods=['GET'])
def get_course_materials(course_id):
    """Get all materials for a course"""
    try:
        print(f"\n[MATERIALS] Fetching materials for course {course_id}")
        
        course = Course.query.get(course_id)
        
        if not course:
            print(f"[MATERIALS] Course {course_id} not found")
            return jsonify({'error': 'Course not found'}), 404
        
        materials = CourseMaterial.query.filter_by(course_id=course_id).order_by(CourseMaterial.order).all()
        
        print(f"[MATERIALS] Found {len(materials)} materials")
        
        materials_list = []
        for material in materials:
            material_data = {
                'id': material.id,
                'title': material.title,
                'type': material.material_type,
                'file_size': material.file_size,
                'order': material.order,
                'duration': material.duration,
                'created_at': material.created_at.isoformat()
            }
            materials_list.append(material_data)
            print(f"[MATERIALS] - {material.title} ({material.material_type})")
        
        response_data = {
            'course_id': course_id,
            'materials': materials_list,
            'total': len(materials_list)
        }
        
        print(f"[MATERIALS] Returning {len(materials_list)} materials\n")
        
        return jsonify(response_data), 200
        
    except Exception as e:
        print(f"[ERROR] Failed to get materials: {str(e)}")
        import traceback
        print(traceback.format_exc())
        return jsonify({'error': 'Failed to retrieve materials'}), 500
#================
# OFFLINE DOWNLOAD ENDPOINTS
# ============================================================================

@app.route('/api/courses/<int:course_id>/download', methods=['POST'])
@jwt_required()
def download_course_for_offline(course_id):
    """Record course download for offline access - ONLY for offline_available courses"""
    try:
        user_id_str = get_jwt_identity()
        user_id = int(user_id_str)
        user = User.query.get(user_id)
        
        if not user:
            return jsonify({'error': 'User not found'}), 404
        
        if user.user_type != 'student':
            return jsonify({'error': 'Only students can download courses'}), 403
        
        course = Course.query.get(course_id)
        
        if not course:
            return jsonify({'error': 'Course not found'}), 404
        
        # ✅ CRITICAL: Check if course is available for offline download
        if not course.offline_available:
            return jsonify({
                'error': 'This course is not available for offline download',
                'reason': 'Course is online-only'
            }), 403
        
        # Check if student is enrolled
        enrollment = Enrollment.query.filter_by(student_id=user_id, course_id=course_id).first()
        
        if not enrollment:
            return jsonify({'error': 'You must be enrolled in this course to download it'}), 403
        
        # Check if already downloaded
        existing_download = OfflineDownload.query.filter_by(
            user_id=user_id,
            course_id=course_id
        ).first()
        
        if existing_download:
            # Update expiration date
            existing_download.expires_at = datetime.utcnow() + timedelta(days=30)
            db.session.commit()
            
            return jsonify({
                'message': 'Course download refreshed',
                'expires_at': existing_download.expires_at.isoformat()
            }), 200
        
        # Create new download record
        expires_at = datetime.utcnow() + timedelta(days=30)
        
        download = OfflineDownload(
            user_id=user_id,
            course_id=course_id,
            expires_at=expires_at
        )
        
        db.session.add(download)
        db.session.commit()
        
        print(f"✅ [DOWNLOAD] Course {course_id} downloaded by user {user_id}")
        
        return jsonify({
            'message': 'Course marked for offline access',
            'course_id': course_id,
            'expires_at': expires_at.isoformat(),
            'note': 'Materials will be streamed from Cloudinary'
        }), 201
        
    except Exception as e:
        db.session.rollback()
        print(f"❌ [DOWNLOAD ERROR] {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': 'Failed to download course'}), 500

@app.route('/api/student/downloads', methods=['GET'])
@jwt_required()
def get_user_downloads():
    """Get all offline downloads for the user"""
    try:
        user_id_str = get_jwt_identity()
        user_id = int(user_id_str)
        
        print(f"\n[DOWNLOADS] Fetching downloads for user {user_id}")
        
        downloads = OfflineDownload.query.filter_by(user_id=user_id).all()
        
        print(f"[DOWNLOADS] Found {len(downloads)} downloads")
        
        downloads_list = []
        for download in downloads:
            course = Course.query.get(download.course_id)
            
            if not course:
                print(f"[DOWNLOADS] Warning: Course {download.course_id} not found")
                continue
            
            # Check if expired
            is_expired = download.expires_at and download.expires_at < datetime.utcnow()
            
            downloads_list.append({
                'id': download.id,
                'course_id': course.id,
                'course_title': course.title,
                'downloaded_at': download.downloaded_at.isoformat(),
                'expires_at': download.expires_at.isoformat() if download.expires_at else None,
                'is_expired': is_expired
            })
            
            print(f"[DOWNLOADS] Added: {course.title} (expired: {is_expired})")
        
        print(f"[DOWNLOADS] Returning {len(downloads_list)} downloads\n")
        
        return jsonify({
            'downloads': downloads_list,
            'total': len(downloads_list)
        }), 200
        
    except Exception as e:
        print(f"[ERROR] Failed to get downloads: {str(e)}")
        import traceback
        print(traceback.format_exc())
        return jsonify({'error': 'Failed to retrieve downloads'}), 500
@app.route('/api/courses/<int:course_id>/download', methods=['DELETE'])
@jwt_required()
def remove_offline_download(course_id):
    """Remove offline download record"""
    try:
        user_id_str = get_jwt_identity()
        user_id = int(user_id_str)
        
        download = OfflineDownload.query.filter_by(
            user_id=user_id,
            course_id=course_id
        ).first()
        
        if not download:
            return jsonify({'error': 'Download not found'}), 404
        
        db.session.delete(download)
        db.session.commit()
        
        return jsonify({'message': 'Offline download removed'}), 200
        
    except Exception as e:
        db.session.rollback()
        print(f"[ERROR] Failed to remove download: {str(e)}")
        return jsonify({'error': 'Failed to remove download'}), 500


# ============================================================================
# COURSE ENDPOINTS
# ============================================================================


@app.route('/api/materials/<int:material_id>', methods=['DELETE'])
@jwt_required()
def delete_material(material_id):
    """Delete a course material from database and Cloudinary"""
    try:
        user_id_str = get_jwt_identity()
        user_id = int(user_id_str)
        user = User.query.get(user_id)
        
        if not user or user.user_type != 'tutor':
            return jsonify({'error': 'Only tutors can delete materials'}), 403
        
        material = CourseMaterial.query.get(material_id)
        
        if not material:
            return jsonify({'error': 'Material not found'}), 404
        
        # Check ownership
        if material.course.tutor.user_id != user.id:
            return jsonify({'error': 'Not authorized to delete this material'}), 403
        
        # ✅ Delete from Cloudinary
        try:
            # Extract public_id from Cloudinary URL
            # Example URL: https://res.cloudinary.com/xxx/video/upload/v123/course-materials/1/file.mp4
            file_path = material.file_path
            
            if 'cloudinary.com' in file_path:
                # Extract public_id from URL
                parts = file_path.split('/')
                # Find the upload index
                upload_index = parts.index('upload') if 'upload' in parts else -1
                if upload_index > 0 and upload_index < len(parts) - 1:
                    # Get everything after /upload/vXXX/
                    public_id_parts = parts[upload_index + 2:]  # Skip version number
                    public_id = '/'.join(public_id_parts)
                    # Remove file extension
                    public_id = public_id.rsplit('.', 1)[0]
                    
                    # Determine resource type
                    resource_type = 'raw'
                    if '/video/' in file_path:
                        resource_type = 'video'
                    elif '/image/' in file_path:
                        resource_type = 'image'
                    
                    print(f"[DELETE] Deleting from Cloudinary: {public_id} (type: {resource_type})")
                    
                    # Delete from Cloudinary
                    cloudinary.uploader.destroy(public_id, resource_type=resource_type)
                    print(f"✅ [DELETE] Deleted from Cloudinary")
        except Exception as cloudinary_error:
            print(f"⚠️ [DELETE] Cloudinary deletion failed (non-critical): {cloudinary_error}")
            # Continue with database deletion even if Cloudinary fails
        
        # Delete database record
        db.session.delete(material)
        db.session.commit()
        
        return jsonify({'message': 'Material deleted successfully'}), 200
        
    except Exception as e:
        db.session.rollback()
        print(f"[ERROR] Failed to delete material: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': 'Failed to delete material'}), 500

@app.route('/api/courses/<int:course_id>', methods=['PUT'])
@jwt_required()
def update_course(course_id):
    """Update course details"""
    try:
        user_id_str = get_jwt_identity()
        user_id = int(user_id_str)
        user = User.query.get(user_id)
        
        if not user or user.user_type != 'tutor':
            return jsonify({'error': 'Only tutors can update courses'}), 403
        
        course = Course.query.get(course_id)
        
        if not course:
            return jsonify({'error': 'Course not found'}), 404
        
        # Check ownership
        if course.tutor.user_id != user.id:
            return jsonify({'error': 'Not authorized to update this course'}), 403
        
        data = request.get_json()
        
        # Update fields
        if 'title' in data:
            course.title = data['title'].strip()
        if 'description' in data:
            course.description = data['description'].strip()
        if 'category' in data:
            course.category = data['category']
        if 'level' in data:
            course.level = data['level']
        if 'duration' in data:
            course.duration = data['duration']
        if 'price' in data:
            course.price = float(data['price'])
        if 'offline_available' in data:
            course.offline_available = data['offline_available']
        if 'published' in data:
            course.published = data['published']
        
        db.session.commit()
        
        return jsonify({
            'message': 'Course updated successfully',
            'course': {
                'id': course.id,
                'title': course.title,
                'description': course.description,
                'category': course.category,
                'level': course.level,
                'duration': course.duration,
                'price': course.price,
                'offline_available': course.offline_available,
                'published': course.published
            }
        }), 200
        
    except Exception as e:
        db.session.rollback()
        print(f"[ERROR] Failed to update course: {str(e)}")
        return jsonify({'error': 'Failed to update course'}), 500


@app.route('/api/courses/<int:course_id>', methods=['DELETE'])
@jwt_required()
def delete_course(course_id):
    """Delete a course and everything that depends on it.

    Sections, materials, enrollments (incl. certificate flags), offline
    downloads, assignments and their submissions are removed by the ORM
    cascade on Course and by ON DELETE CASCADE in the database.
    """
    try:
        user_id_str = get_jwt_identity()
        user_id = int(user_id_str)
        user = db.session.get(User, user_id)
        
        if not user or user.user_type != 'tutor':
            return jsonify({'error': 'Only tutors can delete courses'}), 403
        
        course = db.session.get(Course, course_id)
        
        if not course:
            return jsonify({'error': 'Course not found'}), 404
        
        # Check ownership
        if not course.tutor or course.tutor.user_id != user.id:
            return jsonify({'error': 'Not authorized to delete this course'}), 403
        
        # Remember stored files; they are only removed once the DB delete has committed.
        file_paths = [m.file_path for m in CourseMaterial.query.filter_by(course_id=course_id).all()
                      if m.file_path]
        
        # Delete course (cascade removes sections, materials, enrollments,
        # offline downloads, assignments and submissions)
        db.session.delete(course)
        db.session.commit()
        
        for file_path in file_paths:
            try:
                if 'cloudinary.com' in file_path:
                    parts = file_path.split('/')
                    if 'upload' in parts:
                        i = parts.index('upload')
                        public_id = '/'.join(parts[i + 2:]).rsplit('.', 1)[0]
                        resource_type = ('video' if '/video/' in file_path
                                         else 'image' if '/image/' in file_path else 'raw')
                        cloudinary.uploader.destroy(public_id, resource_type=resource_type)
                elif os.path.isfile(file_path):
                    os.remove(file_path)
            except Exception as file_error:
                print(f"⚠️ [DELETE] Could not remove file {file_path} (non-critical): {file_error}")
        
        # Delete course materials directory
        materials_dir = os.path.join(app.config['UPLOAD_FOLDER'], 'materials', str(course_id))
        if os.path.exists(materials_dir):
            import shutil
            shutil.rmtree(materials_dir, ignore_errors=True)
        
        return jsonify({'message': 'Course deleted successfully'}), 200
        
    except Exception as e:
        db.session.rollback()
        print(f"[ERROR] Failed to delete course: {str(e)}")
        return jsonify({'error': 'Failed to delete course'}), 500

# Add these routes AFTER get_course_materials function

@app.route('/api/materials/<int:material_id>/stream', methods=['GET', 'OPTIONS'])
def stream_material(material_id):
    """Stream video/audio/document file from Cloudinary"""
    
    if request.method == 'OPTIONS':
        response = app.make_default_options_response()
        response.headers['Access-Control-Allow-Methods'] = 'GET, OPTIONS'
        response.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization'
        return response
    
    try:
        print(f"\n{'='*70}")
        print(f"[STREAM] Streaming material ID: {material_id}")
        print(f"{'='*70}")
        
        material = CourseMaterial.query.get(material_id)
        
        if not material:
            print(f"[STREAM ERROR] Material {material_id} not found in database")
            return jsonify({'error': 'Material not found'}), 404
        
        print(f"[STREAM] Material found: {material.title}")
        print(f"[STREAM] File URL: {material.file_path}")
        
        # ✅ Check if URL is from Cloudinary
        if 'cloudinary.com' in material.file_path:
            print(f"[STREAM] Redirecting to Cloudinary URL")
            # Redirect to Cloudinary URL (browser will stream directly)
            from flask import redirect
            return redirect(material.file_path, code=302)
        else:
            # Fallback for legacy local files (if any)
            print(f"[STREAM] Legacy local file detected")
            file_path = material.file_path
            
            if not os.path.isabs(file_path):
                file_path = os.path.join(os.getcwd(), file_path)
            
            if not os.path.exists(file_path):
                return jsonify({'error': 'File not found on server'}), 404
            
            file_ext = file_path.rsplit('.', 1)[1].lower() if '.' in file_path else ''
            
            mime_types = {
                'mp4': 'video/mp4',
                'webm': 'video/webm',
                'mov': 'video/quicktime',
                'mp3': 'audio/mpeg',
                'pdf': 'application/pdf',
                'jpg': 'image/jpeg',
                'png': 'image/png',
            }
            
            mimetype = mime_types.get(file_ext, 'application/octet-stream')
            
            response = send_file(file_path, mimetype=mimetype, as_attachment=False)
            return response
        
    except Exception as e:
        print(f"❌ [STREAM ERROR] Exception: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': 'Failed to stream material', 'details': str(e)}), 500

@app.route('/api/materials/<int:material_id>/download', methods=['GET', 'OPTIONS'])
def download_material(material_id):
    """Download material file"""
    
    if request.method == 'OPTIONS':
        response = app.make_default_options_response()
        
        return response
    
    try:
        print(f"\n[DOWNLOAD] Downloading material ID: {material_id}")
        
        material = CourseMaterial.query.get(material_id)
        
        if not material:
            return jsonify({'error': 'Material not found'}), 404
        
        # Make sure path is absolute
        file_path = material.file_path
        if not os.path.isabs(file_path):
            file_path = os.path.join(os.getcwd(), file_path)
        
        if not os.path.exists(file_path):
            return jsonify({'error': 'File not found on server'}), 404
        
        file_ext = file_path.rsplit('.', 1)[1] if '.' in file_path else 'file'
        
        response = send_file(
            file_path,
            as_attachment=True,
            download_name=f"{material.title}.{file_ext}"
        )


        print(f"✅ [DOWNLOAD] File sent successfully")
        
        return response
        
    except Exception as e:
        print(f"❌ [DOWNLOAD ERROR] {str(e)}")
        import traceback
        print(traceback.format_exc())
        return jsonify({'error': 'Failed to download material'}), 500
@app.route('/api/tutor/courses', methods=['GET'])
@jwt_required()
def get_tutor_courses():
    """Get all courses created by the tutor"""
    try:
        user_id_str = get_jwt_identity()
        user_id = int(user_id_str)
        user = User.query.get(user_id)
        
        if not user or user.user_type != 'tutor':
            return jsonify({'error': 'Only tutors can access this endpoint'}), 403
        
        tutor_profile = user.tutor_profile
        if not tutor_profile:
            return jsonify({'courses': []}), 200
        
        courses = Course.query.filter_by(tutor_id=tutor_profile.id).all()
        
        courses_list = []
        for course in courses:
            material_count = CourseMaterial.query.filter_by(course_id=course.id).count()
            
            courses_list.append({
                'id': course.id,
                'title': course.title,
                'description': course.description,
                'category': course.category,
                'level': course.level,
                'duration': course.duration,
                'price': course.price,
                'rating': course.rating,
                'total_students': course.total_students,
                'offline_available': course.offline_available,
                'published': course.published,
                'material_count': material_count,
                'created_at': course.created_at.isoformat()
            })
        
        return jsonify({
            'courses': courses_list,
            'total': len(courses_list)
        }), 200
        
    except Exception as e:
        print(f"[ERROR] Failed to get tutor courses: {str(e)}")
        return jsonify({'error': 'Failed to retrieve courses'}), 500
# ============================================================================
# TUTOR ENDPOINTS
# ============================================================================
@app.route('/api/tutor/profile', methods=['GET'])
@jwt_required()
def get_tutor_profile_enhanced():
    """Get enhanced tutor profile with all details"""
    user_id_str = get_jwt_identity()
    user_id = int(user_id_str)
    user = User.query.get(user_id)
    
    if not user or user.user_type != 'tutor':
        return jsonify({'error': 'Not authorized'}), 403
    
    profile = user.tutor_profile
    
    if not profile:
        return jsonify({'profile': None}), 200
    
    return jsonify({
        'profile': {
            'id': profile.id,
            # Basic info
            'expertise': json.loads(profile.expertise or '[]'),
            'bio': profile.bio or '',
            'hourly_rate': profile.hourly_rate or 0,
            'rating': profile.rating,
            'total_sessions': profile.total_sessions,
            'languages': json.loads(profile.languages or '[]'),
            'availability': json.loads(profile.availability or '{}'),
            'verified': profile.verified,
            
            # Additional fields (using getattr for safety)
            'teaching_style': getattr(profile, 'teaching_style', 'adaptive'),
            'years_experience': getattr(profile, 'years_experience', ''),
            'education': getattr(profile, 'education', ''),
            'gender': getattr(user, 'gender', ''),
            'certifications': getattr(profile, 'certifications', ''),
            'specializations': getattr(profile, 'specializations', ''),
            'teaching_philosophy': getattr(profile, 'teaching_philosophy', ''),
            'min_session_length': getattr(profile, 'min_session_length', '30'),
            'max_students': getattr(profile, 'max_students', '10'),
            'preferred_age_groups': json.loads(getattr(profile, 'preferred_age_groups', '[]') or '[]'),
            'support_needs': _safe_json(profile.support_needs, []),
            **_matching_fields(profile)
        }
    }), 200


@app.route('/api/tutor/profile', methods=['PUT'])
@jwt_required()
def update_tutor_profile_enhanced():
    """Update enhanced tutor profile with partial save support"""
    print("\n📝 [TUTOR PROFILE UPDATE] Updating tutor profile")
    
    user_id_str = get_jwt_identity()
    user_id = int(user_id_str)
    user = User.query.get(user_id)
    
    if not user or user.user_type != 'tutor':
        return jsonify({'error': 'Not authorized'}), 403
    
    data = request.json
    print(f"📦 [TUTOR PROFILE] Received data keys: {list(data.keys())}")
    
    profile = user.tutor_profile
    if not profile:
        profile = TutorProfile(user_id=user.id)
        db.session.add(profile)
        db.session.flush()
        print("  🆕 Created new tutor profile")
    
    # Update all provided fields (partial updates supported)
    if 'expertise' in data:
        profile.expertise = json.dumps(data['expertise'])
        print(f"  📚 Updated expertise: {len(data['expertise'])} items")
        
    if 'bio' in data:
        profile.bio = data['bio']
        print(f"  📝 Updated bio: {len(data['bio'])} chars")
        
    if 'hourly_rate' in data:
        profile.hourly_rate = float(data['hourly_rate'])
        print(f"  💰 Updated hourly_rate: ${data['hourly_rate']}")
        
    if 'languages' in data:
        profile.languages = json.dumps(data['languages'])
        print(f"  🌍 Updated languages: {data['languages']}")
        
    if 'availability' in data:
        profile.availability = json.dumps(data['availability'])
        print(f"  📅 Updated availability: {sum(data['availability'].values())} slots")
    if 'gender' in data:
        user.gender = data['gender']
    # Additional fields - using setattr for safety
    additional_fields = [
        'teaching_style', 'years_experience', 'education', 'certifications',
        'specializations', 'teaching_philosophy', 'min_session_length', 
        'max_students'
    ]
    
    for field in additional_fields:
        if field in data:
            if hasattr(profile, field):
                setattr(profile, field, data[field])
                print(f"  ✅ Updated {field}")
            else:
                print(f"  ⚠️ WARNING: '{field}' column doesn't exist in TutorProfile model")
    
    # Handle preferred_age_groups separately (JSON field)
    if 'support_needs' in data:
        needs = data.get('support_needs') or []
        profile.support_needs = json.dumps([n for n in needs if n in ai_prompt_matcher.SUPPORT_NEEDS])

    if 'preferred_age_groups' in data:
        if hasattr(profile, 'preferred_age_groups'):
            profile.preferred_age_groups = json.dumps(data['preferred_age_groups'])
            print(f"  👥 Updated preferred_age_groups")
        else:
            print(f"  ⚠️ WARNING: 'preferred_age_groups' column doesn't exist")
    
    ignored = _apply_matching_fields(profile, data)
    if ignored:
        print(f"  ⚠️ Unrecognised values ignored: {ignored}")

    # Check if profile is complete (all required fields filled)
    is_complete = all([
        profile.bio and len(profile.bio) >= 20,
        profile.expertise and len(json.loads(profile.expertise)) > 0,
        profile.hourly_rate and profile.hourly_rate > 0,
        profile.languages and len(json.loads(profile.languages)) > 0,
        getattr(profile, 'years_experience', ''),
        getattr(profile, 'education', ''),
        profile.availability and any(json.loads(profile.availability).values())
    ])
    
    # Mark as verified if complete
    if is_complete:
        profile.verified = True
        print("✅ [TUTOR PROFILE] Profile is COMPLETE, marking as verified")
    else:
        profile.verified = False
        print("⚠️ [TUTOR PROFILE] Profile INCOMPLETE, saving progress")
    
    try:
        db.session.commit()
        print("✅ [TUTOR PROFILE UPDATE] Profile committed to database successfully")
    except Exception as e:
        db.session.rollback()
        print(f"❌ [TUTOR PROFILE ERROR] Database commit failed: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': f'Failed to save profile: {str(e)}'}), 500
    
    # Return the updated profile data
    return jsonify({
        'message': 'Profile updated successfully',
        'profile_complete': is_complete,
        'verified': profile.verified,
        'profile': {
            'bio': profile.bio,
            'expertise': json.loads(profile.expertise or '[]'),
            'hourly_rate': profile.hourly_rate,
            'languages': json.loads(profile.languages or '[]'),
            'availability': json.loads(profile.availability or '{}'),
            'teaching_style': getattr(profile, 'teaching_style', 'adaptive'),
            'years_experience': getattr(profile, 'years_experience', ''),
            'education': getattr(profile, 'education', ''),
            'certifications': getattr(profile, 'certifications', ''),
            'specializations': getattr(profile, 'specializations', ''),
            'teaching_philosophy': getattr(profile, 'teaching_philosophy', ''),
            'min_session_length': getattr(profile, 'min_session_length', '30'),
            'max_students': getattr(profile, 'max_students', '10'),
            'preferred_age_groups': json.loads(getattr(profile, 'preferred_age_groups', '[]') or '[]'),
            'support_needs': _safe_json(profile.support_needs, []),
            **_matching_fields(profile),
            'rating': profile.rating,
            'total_sessions': profile.total_sessions,
            'verified': profile.verified
        }
    }), 200

@app.route('/api/user/info', methods=['GET'])
@jwt_required()
def get_user_info():
    """Get current user's basic information"""
    try:
        user_id_str = get_jwt_identity()
        user_id = int(user_id_str)
        user = User.query.get(user_id)
        
        if not user:
            return jsonify({'error': 'User not found'}), 404
        
        return jsonify({
            'user': {
                'id': user.id,
                'email': user.email,
                'full_name': user.full_name,
                'user_type': user.user_type,
                # Fixed: Return actual phone and location fields
                'phone': getattr(user, 'phone', ''),
                'location': getattr(user, 'location', ''),
                'country': user.country or '',
                'state': user.state or '',
                'district': user.district or '',
                'date_of_birth': user.date_of_birth.isoformat() if user.date_of_birth else '',
                'created_at': user.created_at.isoformat(),
                'role': security.role_of(user),
                'is_admin': security.is_admin_user(user),
            }
        }), 200
        
    except Exception as e:
        print(f"❌ [USER INFO ERROR] {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': 'Failed to get user info'}), 500


def _parse_date(value):
    """Accept the date formats the app has used: 2000-01-31, 2000-01-31T00:00:00,
    31/01/2000, 31-01-2000 and the RFC form Flask's jsonify produces
    ('Mon, 31 Jan 2000 00:00:00 GMT'). Returns a date or None."""
    value = (value or '').strip()
    candidates = [(value[:10], '%Y-%m-%d'), (value, '%d/%m/%Y'), (value, '%d-%m-%Y'),
                  (value, '%a, %d %b %Y %H:%M:%S GMT')]
    for text_value, fmt in candidates:
        try:
            return datetime.strptime(text_value, fmt).date()
        except ValueError:
            continue
    return None


@app.route('/api/user/update', methods=['PUT'])
@jwt_required()
def update_user_info():
    """Update user's basic information"""
    try:
        user_id_str = get_jwt_identity()
        user_id = int(user_id_str)
        user = User.query.get(user_id)
        
        if not user:
            return jsonify({'error': 'User not found'}), 404
        
        data = request.get_json()
        print(f"📦 [USER UPDATE] Received data: {data}")
        
        # Update allowed fields
        if 'full_name' in data:
            user.full_name = data['full_name']
            print(f"  ✏️ Updated full_name: {data['full_name']}")
        
        # Update phone, location, date_of_birth using setattr (safe if column doesn't exist)
        if 'phone' in data:
            if hasattr(user, 'phone'):
                user.phone = data['phone']
                print(f"  📞 Updated phone: {data['phone']}")
            else:
                print("  ⚠️ WARNING: 'phone' column doesn't exist in User model")
                
        for field in ('country', 'state', 'district'):
            if field in data:
                setattr(user, field, (data[field] or '').strip() or None)

        if 'location' in data:
            if hasattr(user, 'location'):
                user.location = data['location']
                print(f"  📍 Updated location: {data['location']}")
            else:
                print("  ⚠️ WARNING: 'location' column doesn't exist in User model")
                
        if 'date_of_birth' in data:
            if hasattr(user, 'date_of_birth'):
                dob = (data.get('date_of_birth') or '').strip()
                if not dob:
                    user.date_of_birth = None
                else:
                    parsed = _parse_date(dob)
                    if parsed is None:
                        return jsonify({'error': 'Date of birth must look like 2000-01-31 (YYYY-MM-DD).'}), 400
                    user.date_of_birth = parsed

                print(f"  🎂 Updated date_of_birth: {user.date_of_birth}")

        
        db.session.commit()
        print("✅ [USER UPDATE] User info committed to database")
        
        return jsonify({
            'message': 'User info updated successfully',
            'user': {
                'full_name': user.full_name,
                'phone': getattr(user, 'phone', ''),
                'location': getattr(user, 'location', ''),
                'country': user.country or '',
                'state': user.state or '',
                'district': user.district or '',
                'date_of_birth': user.date_of_birth.isoformat() if user.date_of_birth else ''
            }
        }), 200
        
    except Exception as e:
        db.session.rollback()
        print(f"❌ [USER UPDATE ERROR] {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': f'Failed to update user info: {str(e)}'}), 500


@app.route('/api/tutors', methods=['GET'])
def get_all_tutors():
    """Get all verified tutors"""
    try:
        print("\n[TUTORS] Fetching all tutors...")
        
        # Get all verified tutors with explicit join
        tutors = db.session.query(TutorProfile).join(User).filter(
            TutorProfile.verified == True
        ).all()
        
        print(f"[TUTORS] Found {len(tutors)} verified tutors")
        
        tutors_list = []
        for tutor in tutors:
            user = User.query.get(tutor.user_id)
            
            if not user:
                print(f"[TUTORS] WARNING: No user found for tutor {tutor.id}")
                continue
            
            tutors_list.append({
                'id': tutor.id,
                'user_id': tutor.user_id,
                'name': user.full_name,
                'expertise': json.loads(tutor.expertise or '[]'),
                'bio': tutor.bio,
                'hourly_rate': tutor.hourly_rate,
                'rating': tutor.rating,
                'total_sessions': tutor.total_sessions,
                'languages': json.loads(tutor.languages or '[]'),
                'verified': tutor.verified,
                'gender': getattr(user, 'gender', ''),
                **_matching_fields(tutor),
            })
            
            print(f"[TUTORS] Added: {user.full_name}")
        
        print(f"[TUTORS] Returning {len(tutors_list)} tutors\n")
        
        return jsonify({'tutors': tutors_list}), 200
        
    except Exception as e:
        print(f"[TUTORS ERROR] {str(e)}")
        import traceback
        print(traceback.format_exc())
        return jsonify({'error': 'Failed to fetch tutors'}), 500
# ============================================================================
# COURSE ENDPOINTS
# ============================================================================

@app.route('/api/courses', methods=['GET'])
def get_courses():
    """Get all published courses"""
    courses = Course.query.filter_by(published=True).all()
    
    courses_list = []
    for course in courses:
        tutor_name = course.tutor.user.full_name if course.tutor else 'Unknown'
        courses_list.append({
            'id': course.id,
            'title': course.title,
            'description': course.description,
            'category': course.category,
            'level': course.level,
            'duration': course.duration,
            'price': course.price,
            'rating': course.rating,
            'total_students': course.total_students,
            'tutor_name': tutor_name,
            'offline_available': course.offline_available
        })
    
    return jsonify({'courses': courses_list}), 200


@app.route('/api/courses/<int:course_id>/generate-certificates', methods=['POST'])
@jwt_required()
def generate_certificates_for_course(course_id):
    """Generate certificates for all students who completed a course"""
    try:
        user_id_str = get_jwt_identity()
        user_id = int(user_id_str)
        user = User.query.get(user_id)
        
        if not user or user.user_type != 'tutor':
            return jsonify({'error': 'Only tutors can generate certificates'}), 403
        
        course = Course.query.get(course_id)
        if not course:
            return jsonify({'error': 'Course not found'}), 404
        
        # Check ownership
        if course.tutor.user_id != user.id:
            return jsonify({'error': 'Not authorized'}), 403
        
        # Get all completed enrollments
        completed_enrollments = Enrollment.query.filter_by(
            course_id=course_id,
            completed=True,
            certificate_issued=False
        ).all()
        
        certificates_generated = []
        
        for enrollment in completed_enrollments:
            # Generate certificate PDF
            cert_id = f"CERT-{course_id}-{enrollment.student_id}-{datetime.utcnow().timestamp()}"
            
            # Mark as issued
            enrollment.certificate_issued = True
            
            certificates_generated.append({
                'student_name': enrollment.student.full_name,
                'certificate_id': cert_id
            })
        
        db.session.commit()
        
        return jsonify({
            'message': f'Generated {len(certificates_generated)} certificates',
            'certificates': certificates_generated
        }), 200
        
    except Exception as e:
        db.session.rollback()
        print(f"[CERT ERROR] {str(e)}")
        return jsonify({'error': 'Failed to generate certificates'}), 500


@app.route('/api/certificates/<certificate_id>/download', methods=['GET'])
@jwt_required()
def download_certificate(certificate_id):
    """Download a certificate PDF"""
    try:
        # Create PDF in memory
        buffer = io.BytesIO()
        
        # Create the PDF document
        doc = SimpleDocTemplate(buffer, pagesize=A4)
        story = []
        styles = getSampleStyleSheet()
        
        # Title
        title_style = ParagraphStyle(
            'CertTitle',
            parent=styles['Heading1'],
            fontSize=36,
            textColor=colors.HexColor('#1e40af'),
            spaceAfter=30,
            alignment=TA_CENTER
        )
        
        story.append(Paragraph("Certificate of Completion", title_style))
        story.append(Spacer(1, 0.5*inch))
        
        # Student name (you'd get this from database)
        story.append(Paragraph("This certifies that", styles['Normal']))
        story.append(Spacer(1, 0.2*inch))
        story.append(Paragraph("<b>Student Name</b>", title_style))
        story.append(Spacer(1, 0.2*inch))
        
        # Course name
        story.append(Paragraph("has successfully completed", styles['Normal']))
        story.append(Spacer(1, 0.2*inch))
        story.append(Paragraph("<b>Course Title</b>", title_style))
        
        # Build PDF
        doc.build(story)
        
        # Return PDF
        buffer.seek(0)
        return send_file(
            buffer,
            mimetype='application/pdf',
            as_attachment=True,
            download_name=f'{certificate_id}.pdf'
        )
        
    except Exception as e:
        print(f"[CERT DOWNLOAD ERROR] {str(e)}")
        return jsonify({'error': 'Failed to download certificate'}), 500
@app.route('/api/courses/<int:course_id>', methods=['GET'])
def get_course(course_id):
    """Get single course details"""
    course = Course.query.get(course_id)
    
    if not course:
        return jsonify({'error': 'Course not found'}), 404
    
    tutor_name = course.tutor.user.full_name if course.tutor else 'Unknown'
    
    return jsonify({
        'course': {
            'id': course.id,
            'title': course.title,
            'description': course.description,
            'category': course.category,
            'level': course.level,
            'duration': course.duration,
            'price': course.price,
            'rating': course.rating,
            'total_students': course.total_students,
            'tutor_name': tutor_name,
            'offline_available': course.offline_available,
            'created_at': course.created_at.isoformat()
        }
    }), 200

@app.route('/api/courses/<int:course_id>/enroll', methods=['POST'])
@jwt_required()
def enroll_in_course(course_id):
    """Enroll student in a course"""
    user_id = get_jwt_identity()
    user = User.query.get(user_id)
    
    if not user or user.user_type != 'student':
        return jsonify({'error': 'Only students can enroll'}), 403
    
    course = Course.query.get(course_id)
    if not course:
        return jsonify({'error': 'Course not found'}), 404
    
    # Check if already enrolled
    existing = Enrollment.query.filter_by(
        student_id=user_id,
        course_id=course_id
    ).first()
    
    if existing:
        return jsonify({'error': 'Already enrolled'}), 400
    
    enrollment = Enrollment(
        student_id=user_id,
        course_id=course_id
    )
    
    course.total_students += 1
    
    db.session.add(enrollment)
    db.session.commit()
    
    return jsonify({'message': 'Enrolled successfully'}), 201
@app.route('/api/debug/tutors', methods=['GET'])
@debug_only
def debug_tutors():
    """Debug endpoint to check tutor-user relationships"""
    tutors = TutorProfile.query.all()
    
    debug_info = []
    for tutor in tutors:
        user = User.query.get(tutor.user_id) if tutor.user_id else None
        debug_info.append({
            'tutor_id': tutor.id,
            'user_id': tutor.user_id,
            'user_exists': user is not None,
            'user_name': user.full_name if user else 'NO USER',
            'verified': tutor.verified
        })
    
    return jsonify({'tutors': debug_info}), 200
@app.route('/api/courses/create', methods=['POST', 'OPTIONS'], endpoint = "courses_create")
@jwt_required()
def create_course():
    """Create a new course (tutor only)"""
    
    if request.method == 'OPTIONS':
        return '', 200
    
    try:
        print("\n" + "📚"*35)
        print("📚 COURSE CREATION ENDPOINT HIT!")
        print("📚"*35)
        
        # Get and validate user
        user_id_str = get_jwt_identity()
        if not user_id_str:
            return jsonify({'error': 'Authentication required'}), 401
        
        user_id = int(user_id_str)
        user = User.query.get(user_id)
        
        if not user:
            return jsonify({'error': 'User not found'}), 404
        
        if user.user_type != 'tutor':
            return jsonify({'error': 'Only tutors can create courses'}), 403
        
        # Get tutor profile
        tutor_profile = user.tutor_profile
        if not tutor_profile:
            return jsonify({'error': 'Tutor profile not found'}), 404
        
        print(f"[COURSE] Creating course for tutor: {user.full_name} (ID: {tutor_profile.id})")
        
        # Get request data
        data = request.get_json()
        print(f"[COURSE] Received data: {json.dumps(data, indent=2)}")
        
        # Validate required fields
        required_fields = ['title', 'description', 'category', 'level']
        missing_fields = [field for field in required_fields if field not in data or not data[field]]
        
        if missing_fields:
            return jsonify({
                'error': 'Missing required fields',
                'missing': missing_fields
            }), 400
        
        # Create course
        course = Course(
            tutor_id=tutor_profile.id,
            title=data['title'].strip(),
            description=data['description'].strip(),
            category=data['category'],
            level=data['level'],
            duration=data.get('duration', ''),
            price=float(data.get('price', 0.0)),
            offline_available=data.get('offline_available', False),
            published=data.get('published', False)
        )
        
        db.session.add(course)
        db.session.commit()
        
        print(f"✅ [COURSE] Course created successfully with ID: {course.id}")
        print("📚"*35 + "\n")
        
        return jsonify({
            'message': 'Course created successfully',
            'course': {
                'id': course.id,
                'title': course.title,
                'description': course.description,
                'category': course.category,
                'level': course.level,
                'duration': course.duration,
                'price': course.price,
                'offline_available': course.offline_available,
                'published': course.published,
                'created_at': course.created_at.isoformat()
            }
        }), 201
        
    except ValueError as e:
        print(f"❌ [COURSE ERROR] Validation error: {str(e)}")
        return jsonify({'error': f'Invalid data: {str(e)}'}), 400
    
    except Exception as e:
        db.session.rollback()
        print(f"❌ [COURSE ERROR] Exception: {str(e)}")
        import traceback
        print(traceback.format_exc())
        print("📚"*35 + "\n")
        
        return jsonify({
            'error': 'Failed to create course',
            'details': str(e)
        }), 500
@app.route('/api/debug/users-and-tutors', methods=['GET'])
@debug_only
def debug_users_and_tutors():
    """Comprehensive debug endpoint"""
    try:
        # Get all users
        all_users = User.query.all()
        users_info = []
        for user in all_users:
            users_info.append({
                'id': user.id,
                'email': user.email,
                'full_name': user.full_name,
                'user_type': user.user_type,
                'has_tutor_profile': user.tutor_profile is not None,
                'has_student_profile': user.student_profile is not None,
                'tutor_profile_id': user.tutor_profile.id if user.tutor_profile else None,
                'student_profile_id': user.student_profile.id if user.student_profile else None
            })
        
        # Get all tutor profiles
        all_tutors = TutorProfile.query.all()
        tutors_info = []
        for tutor in all_tutors:
            # Try to get user through relationship
            user_via_relationship = tutor.user
            # Try to get user directly
            user_via_query = User.query.get(tutor.user_id) if tutor.user_id else None
            
            tutors_info.append({
                'tutor_profile_id': tutor.id,
                'user_id_field': tutor.user_id,
                'verified': tutor.verified,
                'user_via_relationship': {
                    'exists': user_via_relationship is not None,
                    'id': user_via_relationship.id if user_via_relationship else None,
                    'name': user_via_relationship.full_name if user_via_relationship else None
                },
                'user_via_query': {
                    'exists': user_via_query is not None,
                    'id': user_via_query.id if user_via_query else None,
                    'name': user_via_query.full_name if user_via_query else None
                }
            })
        
        return jsonify({
            'users': users_info,
            'tutors': tutors_info,
            'total_users': len(users_info),
            'total_tutors': len(tutors_info)
        }), 200
        
    except Exception as e:
        print(f"[DEBUG ERROR] {str(e)}")
        import traceback
        print(traceback.format_exc())
        return jsonify({'error': str(e)}), 500


@app.route('/api/debug/user/<int:user_id>', methods=['GET'])
@debug_only
def debug_get_user(user_id):
    """Check if a specific user exists"""
    try:
        user = User.query.get(user_id)
        
        if not user:
            return jsonify({
                'exists': False,
                'message': f'User {user_id} does not exist',
                'user_id': user_id
            }), 404
        
        return jsonify({
            'exists': True,
            'user': {
                'id': user.id,
                'email': user.email,
                'full_name': user.full_name,
                'user_type': user.user_type,
                'has_tutor_profile': user.tutor_profile is not None,
                'has_student_profile': user.student_profile is not None,
                'tutor_profile_id': user.tutor_profile.id if user.tutor_profile else None,
                'student_profile_id': user.student_profile.id if user.student_profile else None
            }
        }), 200
        
    except Exception as e:
        print(f"[DEBUG ERROR] {str(e)}")
        return jsonify({'error': str(e)}), 500
# Add these endpoints to your app.py file (around line 900, after other debug endpoints)

@app.route('/api/debug/verify-all-tutors', methods=['POST'])
@debug_only
def verify_all_tutors():
    """Manually verify all tutors (for testing)"""
    try:
        tutors = TutorProfile.query.all()
        count = 0
        
        for tutor in tutors:
            if not tutor.verified:
                tutor.verified = True
                count += 1
                print(f"✅ Verified tutor {tutor.id}")
        
        db.session.commit()
        
        return jsonify({
            'message': f'Verified {count} tutors',
            'total_tutors': len(tutors)
        }), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@app.route('/api/debug/tutor-status', methods=['GET'])
@debug_only
def debug_tutor_status():
    """Check the status of all tutors"""
    try:
        tutors = TutorProfile.query.all()
        
        status = []
        for tutor in tutors:
            user = User.query.get(tutor.user_id)
            status.append({
                'tutor_id': tutor.id,
                'user_id': tutor.user_id,
                'name': user.full_name if user else 'NO USER',
                'email': user.email if user else 'NO EMAIL',
                'verified': tutor.verified,
                'verified_type': str(type(tutor.verified)),
                'has_expertise': bool(tutor.expertise),
                'has_bio': bool(tutor.bio),
                'created_at': user.created_at.isoformat() if user else None,
                'rating': tutor.rating, 
            })
        
        return jsonify({
            'total_tutors': len(status),
            'verified_count': sum(1 for t in status if t['verified']),
            'tutors': status
        }), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


###############################################################################
@app.route('/api/tutor/assignments/<int:assignment_id>/submissions', methods=['GET'])
@jwt_required()
def get_assignment_submissions(assignment_id):
    """Get all submissions for an assignment"""
    try:
        user_id_str = get_jwt_identity()
        user_id = int(user_id_str)
        user = User.query.get(user_id)
        
        if not user or user.user_type != 'tutor':
            return jsonify({'error': 'Only tutors can view submissions'}), 403
        
        assignment = Assignment.query.get(assignment_id)
        if not assignment:
            return jsonify({'error': 'Assignment not found'}), 404
        
        # Check ownership
        if assignment.tutor.user_id != user_id:
            return jsonify({'error': 'Not authorized'}), 403
        
        submissions = AssignmentSubmission.query.filter_by(
            assignment_id=assignment_id
        ).order_by(AssignmentSubmission.submitted_at.desc()).all()
        
        submissions_list = []
        for submission in submissions:
            student = User.query.get(submission.student_id)
            
            submissions_list.append({
                'id': submission.id,
                'assignment_id': assignment_id,
                'student_id': submission.student_id,
                'student_name': student.full_name if student else 'Unknown',
                'submitted_at': submission.submitted_at.isoformat(),
                'status': submission.status,
                'score': submission.score,
                'max_score': assignment.max_score,
                'grade': submission.grade,
                'feedback': submission.feedback,
                'comments': submission.comments,
                'files': json.loads(submission.files) if submission.files else [],
                'late_submission': submission.late_submission
            })
        
        return jsonify({'submissions': submissions_list}), 200
        
    except Exception as e:
        print(f"❌ [SUBMISSIONS ERROR] {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': 'Failed to get submissions'}), 500
    
###########################################################################################

@app.route('/api/create-test-assignment', methods=['POST'])
@jwt_required()
def create_test_assignment():
    """Create a test assignment for grading testing"""
    try:
        user_id_str = get_jwt_identity()
        user_id = int(user_id_str)
        user = User.query.get(user_id)
        
        if not user or user.user_type != 'tutor':
            return jsonify({'error': 'Only tutors can create assignments'}), 403
        
        # Get the tutor profile
        tutor = TutorProfile.query.filter_by(user_id=user_id).first()
        if not tutor:
            return jsonify({'error': 'Tutor profile not found'}), 404
        
        # Get first available course
        course = Course.query.filter_by(tutor_id=tutor.id).first()
        if not course:
            # If no course exists, create a test course
            course = Course(
                tutor_id=tutor.id,
                name="Test Course - Python Programming",
                description="Test course for assignment grading",
                category="Programming",
                level="Beginner"
            )
            db.session.add(course)
            db.session.commit()
        
        # Create test assignment
        assignment = Assignment(
            tutor_id=tutor.id,
            course_id=course.id,
            title="Test Assignment: Essay on Python Programming",
            description="Write a 500-word essay about the benefits of Python programming. Include examples of real-world applications.",
            due_date=datetime.now() + timedelta(days=7),
            max_score=100
        )
        
        db.session.add(assignment)
        db.session.commit()
        
        return jsonify({
            'message': 'Test assignment created successfully',
            'assignment': {
                'id': assignment.id,
                'title': assignment.title,
                'course_name': course.name
            }
        }), 201
        
    except Exception as e:
        print(f"❌ [TEST ASSIGNMENT ERROR] {str(e)}")
        import traceback
        traceback.print_exc()
        db.session.rollback()
        return jsonify({'error': 'Failed to create test assignment'}), 500


@app.route('/api/tutor/assignments', methods=['GET'])
@jwt_required()
def get_tutor_assignments():
    """Get all assignments created by the tutor"""
    try:
        user_id_str = get_jwt_identity()
        user_id = int(user_id_str)
        user = User.query.get(user_id)
        
        if not user or user.user_type != 'tutor':
            return jsonify({'error': 'Only tutors can view assignments'}), 403
        
        tutor = TutorProfile.query.filter_by(user_id=user_id).first()
        if not tutor:
            return jsonify({'error': 'Tutor profile not found'}), 404
        
        assignments = Assignment.query.filter_by(tutor_id=tutor.id).all()
        
        assignments_list = []
        for assignment in assignments:
            # Count submissions
            submissions_count = AssignmentSubmission.query.filter_by(
                assignment_id=assignment.id
            ).count()
            
            # Count graded submissions
            graded_count = AssignmentSubmission.query.filter_by(
                assignment_id=assignment.id,
                status='graded'
            ).count()
            
            assignments_list.append({
                'id': assignment.id,
                'title': assignment.title,
                'description': assignment.description,
                'due_date': assignment.due_date.isoformat(),
                'max_score': assignment.max_score,
                'created_at': assignment.created_at.isoformat(),
                'submissions_count': submissions_count,
                'graded_count': graded_count,
                'course_name': assignment.course.title if assignment.course else 'No Course'  # ✅ FIXED: Use 'title' instead of 'name'
            })
        
        return jsonify({'assignments': assignments_list}), 200
        
    except Exception as e:
        print(f"❌ [TUTOR ASSIGNMENTS ERROR] {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': 'Failed to get assignments'}), 500


# ============================================================================
# INITIALIZE DATABASE
# ============================================================================


# ============================================================================
# CALLS + PUSH NOTIFICATIONS  (call_system.py, push.py)
# Registered last so its socket handlers (connect, disconnect, call events)
# are the only ones in effect.
# ============================================================================
# ============================================================================
# SCHEMA SELF-CHECK
# Adds columns that newer code expects but older databases don't have yet, so
# the app works on SQLite, Supabase and Cloud Run without running SQL by hand
# first. Without this, every query that loads a User fails with
# "no such column: user.country" / "column user.country does not exist".
# ============================================================================
_EXPECTED_COLUMNS = {
    'user': {'country': 'VARCHAR(100)', 'state': 'VARCHAR(100)', 'district': 'VARCHAR(100)'},
    'student_profile': {'college': 'VARCHAR(200)', 'grade': 'VARCHAR(50)'},
    'tutor_profile': {'support_needs': 'TEXT', 'teaching_levels': 'TEXT', 'exam_boards': 'TEXT',
                      'topics': 'TEXT', 'price_currency': 'VARCHAR(3)', 'modality': 'VARCHAR(20)',
                      'location': 'VARCHAR(120)'},
}


for _table, _cols in ext_models.EXTRA_COLUMNS.items():
    _EXPECTED_COLUMNS.setdefault(_table, {}).update(_cols)


def _ensure_ext_tables():
    """Create the new feature tables and the booking double-booking index on existing databases
    (fresh databases get them from create_all / the Alembic revision)."""
    try:
        from sqlalchemy import inspect as sa_inspect, text
        if 'user' not in sa_inspect(db.engine).get_table_names():
            return
        for model in (M.UserBlock, M.ModerationResult, M.UserReport, M.ReportStatusHistory, M.AdminAuditLog,
                      M.AccountSanction, M.RefreshToken, M.RevokedAccessToken, M.TutorAvailabilityRule,
                      M.TutorUnavailableDate, M.AppNotification, M.TutorEmbedding, M.RecommendationLog,
                      M.RecommendationFeedback):
            model.__table__.create(bind=db.engine, checkfirst=True)
        for stmt in (
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_booking_tutor_active_start ON booking (tutor_id, start_at) "
            "WHERE status IN ('pending', 'confirmed')",
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_booking_reference ON booking (reference)",
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_booking_payment_token ON booking (payment_token)",
            "CREATE INDEX IF NOT EXISTS ix_booking_tutor_status ON booking (tutor_id, status)",
            "CREATE INDEX IF NOT EXISTS ix_booking_student_status ON booking (student_id, status)",
            "CREATE INDEX IF NOT EXISTS ix_booking_start_at ON booking (start_at)",
        ):
            db.session.execute(text(stmt))
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        print(f'[SCHEMA] Could not create safety/booking tables: {e}')


def _ensure_columns():
    from sqlalchemy import inspect as sa_inspect, text
    try:
        inspector = sa_inspect(db.engine)
        existing_tables = set(inspector.get_table_names())
        for table, columns in _EXPECTED_COLUMNS.items():
            if table not in existing_tables:
                continue  # fresh database: db.create_all()/migrations will create it
            have = {c['name'] for c in inspector.get_columns(table)}
            for name, sql_type in columns.items():
                if name not in have:
                    db.session.execute(text(f'ALTER TABLE "{table}" ADD COLUMN {name} {sql_type}'))
                    print(f'[SCHEMA] Added missing column {table}.{name}')
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        print(f'[SCHEMA] Could not check/add columns: {e}')


def _ensure_course_cascades():
    """Give every foreign key under `course` ON DELETE CASCADE (course_cascade.py).
    PostgreSQL is fixed in place. SQLite needs a table rebuild, which is not
    done automatically on startup: run `python course_cascade.py` once."""
    try:
        import course_cascade
        from sqlalchemy import inspect as sa_inspect
        if 'course' not in sa_inspect(db.engine).get_table_names():
            return  # fresh database: create_all() builds the FKs with CASCADE already
        if db.engine.dialect.name == 'postgresql':
            changed = course_cascade.migrate_postgres(db.engine)
            if changed:
                print(f'[SCHEMA] Added ON DELETE CASCADE to {changed} course foreign key(s)')
        else:
            missing = course_cascade.find_missing(db.engine)
            if missing:
                print(f'[SCHEMA] {len(missing)} course foreign key(s) lack ON DELETE CASCADE; '
                      f'run "python course_cascade.py" to rebuild them. The ORM still cascades '
                      f'course deletes in the meantime.')
    except Exception as e:
        db.session.rollback()
        print(f'[SCHEMA] Could not check course cascades: {e}')


with app.app_context():
    _ensure_columns()
    _ensure_chat_tables()
    _ensure_ext_tables()
    _ensure_course_cascades()


from call_system import register_call_system  # noqa: E402

call_system = register_call_system(
    app, db, socketio, User, FCMToken,
    active_connections=active_connections,
    user_rooms=user_rooms,
)
app.extensions['ec_call_system'] = call_system

# ── Safety, moderation, admin, booking, notifications, security, API docs ─────
import call_system as _call_system_module  # noqa: E402
import notifications as _notifications  # noqa: E402
import safety as _safety  # noqa: E402
import booking as _booking  # noqa: E402
import api_docs as _api_docs  # noqa: E402

_call_system_module.CONNECT_GUARDS.append(lambda uid: security.is_suspended(uid))
notify = _notifications.register(app, db, M, call_system)
_core_models = {'User': User, 'Conversation': Conversation, 'Message': Message,
                'TutorProfile': TutorProfile, 'Booking': Booking}
safety_service = _safety.register(app, db, M, _core_models, notify)
import hybrid_matching as _hybrid_matching  # noqa: E402
hybrid_ranker = _hybrid_matching.register(app, db, M, _core_models, socketio=socketio)
booking_service = _booking.register(app, db, M, _core_models, notify, safety=safety_service, socketio=socketio)
import chat_access as _chat_access  # noqa: E402
import mock_payment as _mock_payment  # noqa: E402
chat_access_service = _chat_access.register(app, db, {**_core_models, 'TutoringSession': TutoringSession},
                                            socketio=socketio, active_connections=active_connections, notify=notify)
_mock_payment.register(app, db, _core_models, notify, chat_access=chat_access_service)
_api_docs.register(app)
security.init_app(app, db, M, User)
security.apply_route_limits(app)    # after every route exists
if len(security.admin_emails()) > 1:
    print('[SECURITY] WARNING: ADMIN_EMAILS lists more than one address; EduConnect expects a single administrator.')

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 10000))
    socketio.run(
        app,
        host='0.0.0.0',
        port=port,
        debug=False,
        allow_unsafe_werkzeug=True
    )