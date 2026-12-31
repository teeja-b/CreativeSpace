"""
Models for the safety, moderation, admin, booking, notification and auth-token
features. They are defined through ``define(db)`` so they share app.py's
SQLAlchemy instance (and therefore Alembic's metadata) without a circular import.

All timestamps are naive UTC, matching the rest of the schema.
"""
from datetime import datetime
from types import SimpleNamespace


# Report / moderation vocabularies (validated server-side)
REPORT_CATEGORIES = (
    'harassment', 'abusive_language', 'sexual_content', 'grooming',
    'child_safety', 'spam_scam', 'other',
)
REPORT_STATUSES = ('pending', 'under_review', 'resolved', 'dismissed')
SEVERITIES = ('low', 'medium', 'high', 'critical')
SEVERITY_RANK = {s: i for i, s in enumerate(SEVERITIES)}
MODERATION_DECISIONS = ('allow', 'flag', 'warn', 'block', 'escalate')
SANCTION_TYPES = ('warning', 'messaging_restriction', 'temporary_suspension', 'permanent_suspension')
BOOKING_STATUSES = ('pending', 'confirmed', 'rejected', 'cancelled', 'completed')
ACTIVE_BOOKING_STATUSES = ('pending', 'confirmed')


def define(db):
    now = datetime.utcnow

    class UserBlock(db.Model):
        __tablename__ = 'user_block'
        id = db.Column(db.Integer, primary_key=True)
        blocker_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
        blocked_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
        created_at = db.Column(db.DateTime, default=now, nullable=False)
        __table_args__ = (
            db.UniqueConstraint('blocker_id', 'blocked_id', name='uq_user_block_pair'),
            db.CheckConstraint('blocker_id <> blocked_id', name='ck_user_block_not_self'),
        )

    class UserReport(db.Model):
        """A report filed by a user, or an incident raised automatically by AI moderation
        (source='ai', reporter_id NULL). Rows are never deleted when status changes."""
        __tablename__ = 'user_report'
        id = db.Column(db.Integer, primary_key=True)
        reference = db.Column(db.String(20), unique=True, nullable=False)   # e.g. RPT-7F3K9Q2A
        source = db.Column(db.String(10), nullable=False, default='user')  # user | ai
        reporter_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='SET NULL'), nullable=True, index=True)
        reported_user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='SET NULL'), nullable=True, index=True)
        conversation_id = db.Column(db.Integer, db.ForeignKey('conversation.id', ondelete='SET NULL'), nullable=True)
        message_id = db.Column(db.Integer, db.ForeignKey('message.id', ondelete='SET NULL'), nullable=True)
        category = db.Column(db.String(30), nullable=False, index=True)
        description = db.Column(db.Text)
        severity = db.Column(db.String(10), nullable=False, default='medium', index=True)
        severity_rank = db.Column(db.Integer, nullable=False, default=1, index=True)
        is_child_safety = db.Column(db.Boolean, nullable=False, default=False, index=True)
        status = db.Column(db.String(20), nullable=False, default='pending', index=True)
        status_reason = db.Column(db.Text)
        moderation_result_id = db.Column(db.Integer, db.ForeignKey('moderation_result.id', ondelete='SET NULL'), nullable=True)
        created_at = db.Column(db.DateTime, default=now, nullable=False, index=True)
        updated_at = db.Column(db.DateTime, default=now, onupdate=now, nullable=False)

    class ReportStatusHistory(db.Model):
        __tablename__ = 'report_status_history'
        id = db.Column(db.Integer, primary_key=True)
        report_id = db.Column(db.Integer, db.ForeignKey('user_report.id', ondelete='CASCADE'), nullable=False, index=True)
        old_status = db.Column(db.String(20))
        new_status = db.Column(db.String(20), nullable=False)
        changed_by = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='SET NULL'), nullable=True)
        reason = db.Column(db.Text)
        created_at = db.Column(db.DateTime, default=now, nullable=False)

    class ModerationResult(db.Model):
        """One moderation verdict per analysed message. The message text itself stays in
        `message`; this row holds only the verdict and a short explanation."""
        __tablename__ = 'moderation_result'
        id = db.Column(db.Integer, primary_key=True)
        message_id = db.Column(db.Integer, db.ForeignKey('message.id', ondelete='CASCADE'), nullable=True, index=True)
        conversation_id = db.Column(db.Integer, db.ForeignKey('conversation.id', ondelete='SET NULL'), nullable=True, index=True)
        sender_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='SET NULL'), nullable=True, index=True)
        detected_language = db.Column(db.String(20), nullable=False)       # en | fr | mfe | mixed | unknown
        language_segments = db.Column(db.Text)                             # JSON [{lang, share}]
        category = db.Column(db.String(30), nullable=False)                # none | abuse | sexual | child_safety | spam
        severity = db.Column(db.String(10), nullable=False)
        confidence = db.Column(db.Float, nullable=False, default=0.0)
        decision = db.Column(db.String(10), nullable=False, index=True)
        explanation = db.Column(db.Text)
        engine = db.Column(db.String(20), nullable=False)                  # rules | ai | ai+rules
        needs_human_review = db.Column(db.Boolean, nullable=False, default=False)
        created_at = db.Column(db.DateTime, default=now, nullable=False, index=True)

    class AdminAuditLog(db.Model):
        __tablename__ = 'admin_audit_log'
        id = db.Column(db.Integer, primary_key=True)
        admin_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='SET NULL'), nullable=True, index=True)
        action = db.Column(db.String(40), nullable=False)
        target_user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='SET NULL'), nullable=True, index=True)
        report_id = db.Column(db.Integer, db.ForeignKey('user_report.id', ondelete='SET NULL'), nullable=True, index=True)
        reason = db.Column(db.Text)
        details = db.Column(db.Text)   # JSON
        created_at = db.Column(db.DateTime, default=now, nullable=False, index=True)

    class AccountSanction(db.Model):
        """Warnings, messaging restrictions and suspensions. Active when revoked_at is NULL
        and (ends_at is NULL or in the future)."""
        __tablename__ = 'account_sanction'
        id = db.Column(db.Integer, primary_key=True)
        user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
        sanction_type = db.Column(db.String(30), nullable=False)
        reason = db.Column(db.Text)
        report_id = db.Column(db.Integer, db.ForeignKey('user_report.id', ondelete='SET NULL'), nullable=True)
        created_by = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='SET NULL'), nullable=True)  # NULL = automatic
        starts_at = db.Column(db.DateTime, default=now, nullable=False)
        ends_at = db.Column(db.DateTime, nullable=True)
        revoked_at = db.Column(db.DateTime, nullable=True)
        revoked_by = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='SET NULL'), nullable=True)
        created_at = db.Column(db.DateTime, default=now, nullable=False)

    class RefreshToken(db.Model):
        __tablename__ = 'refresh_token'
        id = db.Column(db.Integer, primary_key=True)
        user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
        jti = db.Column(db.String(64), unique=True, nullable=False)
        token_hash = db.Column(db.String(64), unique=True, nullable=False)  # sha256 hex of the raw token
        family_id = db.Column(db.String(64), nullable=False, index=True)    # rotation chain
        expires_at = db.Column(db.DateTime, nullable=False)
        revoked_at = db.Column(db.DateTime, nullable=True)
        replaced_by_jti = db.Column(db.String(64), nullable=True)
        created_at = db.Column(db.DateTime, default=now, nullable=False)

    class RevokedAccessToken(db.Model):
        __tablename__ = 'revoked_access_token'
        id = db.Column(db.Integer, primary_key=True)
        jti = db.Column(db.String(64), unique=True, nullable=False)
        expires_at = db.Column(db.DateTime, nullable=False, index=True)
        created_at = db.Column(db.DateTime, default=now, nullable=False)

    class TutorAvailabilityRule(db.Model):
        """Weekly recurring window (weekday 0=Mon) or a one-off extra window (specific_date)."""
        __tablename__ = 'tutor_availability_rule'
        id = db.Column(db.Integer, primary_key=True)
        tutor_user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
        weekday = db.Column(db.Integer, nullable=True)
        specific_date = db.Column(db.Date, nullable=True)
        start_time = db.Column(db.Time, nullable=False)
        end_time = db.Column(db.Time, nullable=False)
        timezone = db.Column(db.String(64), nullable=False)
        created_at = db.Column(db.DateTime, default=now, nullable=False)
        __table_args__ = (
            db.CheckConstraint('start_time < end_time', name='ck_avail_rule_times'),
            db.CheckConstraint('(weekday IS NULL) <> (specific_date IS NULL)', name='ck_avail_rule_kind'),
            db.CheckConstraint('weekday IS NULL OR (weekday >= 0 AND weekday <= 6)', name='ck_avail_rule_weekday'),
        )

    class TutorUnavailableDate(db.Model):
        __tablename__ = 'tutor_unavailable_date'
        id = db.Column(db.Integer, primary_key=True)
        tutor_user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
        date = db.Column(db.Date, nullable=False)
        reason = db.Column(db.String(200))
        created_at = db.Column(db.DateTime, default=now, nullable=False)
        __table_args__ = (db.UniqueConstraint('tutor_user_id', 'date', name='uq_tutor_unavailable_date'),)

    class AppNotification(db.Model):
        __tablename__ = 'app_notification'
        id = db.Column(db.Integer, primary_key=True)
        user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
        kind = db.Column(db.String(40), nullable=False)
        title = db.Column(db.String(200), nullable=False)
        body = db.Column(db.String(500))
        data = db.Column(db.Text)  # JSON
        dedupe_key = db.Column(db.String(120), unique=True, nullable=True)
        read_at = db.Column(db.DateTime, nullable=True)
        created_at = db.Column(db.DateTime, default=now, nullable=False, index=True)

    class TutorEmbedding(db.Model):
        """Teaching-approach vector for one tutor profile and one embedding model. Recomputed when the
        source text (or model) changes: text_hash is sha256(model + text)."""
        __tablename__ = 'tutor_embedding'
        id = db.Column(db.Integer, primary_key=True)
        tutor_profile_id = db.Column(db.Integer, db.ForeignKey('tutor_profile.id', ondelete='CASCADE'), nullable=False, index=True)
        model = db.Column(db.String(120), nullable=False)
        text_hash = db.Column(db.String(64), nullable=False)
        dims = db.Column(db.Integer, nullable=False)
        vector = db.Column(db.Text, nullable=False)      # JSON array of floats (unit length)
        updated_at = db.Column(db.DateTime, default=now, onupdate=now, nullable=False)
        __table_args__ = (db.UniqueConstraint('tutor_profile_id', 'model', name='uq_tutor_embedding_model'),)

    class RecommendationLog(db.Model):
        """One row per recommendation list shown, so baseline and hybrid can be compared later.
        Stores tutor ids and scores only: no student text."""
        __tablename__ = 'recommendation_log'
        id = db.Column(db.Integer, primary_key=True)
        student_user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
        mode = db.Column(db.String(20), nullable=False)            # survey | prompt | chat
        algorithm = db.Column(db.String(20), nullable=False)       # baseline | hybrid
        semantic_status = db.Column(db.String(40))                 # applied | disabled | no_learning_preferences | ...
        model = db.Column(db.String(120))
        semantic_weight = db.Column(db.Float)
        results = db.Column(db.Text, nullable=False)               # JSON [{tutor_id, rank, base, hybrid, similarity}]
        # Only when SEMANTIC_COLLECT_TRAINING_TEXT=true: the student's (scrubbed) learning description,
        # erased after SEMANTIC_TRAINING_TEXT_RETENTION_DAYS unless consented feedback copies it.
        student_text = db.Column(db.Text)
        created_at = db.Column(db.DateTime, default=now, nullable=False, index=True)

    class RecommendationFeedback(db.Model):
        """Optional, consented student feedback on a recommended tutor. Never changes weights directly."""
        __tablename__ = 'recommendation_feedback'
        id = db.Column(db.Integer, primary_key=True)
        recommendation_log_id = db.Column(db.Integer, db.ForeignKey('recommendation_log.id', ondelete='SET NULL'), index=True)
        student_user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
        tutor_user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
        suitable = db.Column(db.Boolean)
        approach_matched = db.Column(db.Boolean)
        lesson_completed = db.Column(db.Boolean)
        satisfaction = db.Column(db.Integer)                        # 1-5
        would_book_again = db.Column(db.Boolean)
        training_consent = db.Column(db.Boolean, default=False)     # separate opt-in for model training
        training_text = db.Column(db.Text)                          # learning description, only with consent
        created_at = db.Column(db.DateTime, default=now, nullable=False)
        __table_args__ = (
            db.CheckConstraint('satisfaction IS NULL OR (satisfaction >= 1 AND satisfaction <= 5)', name='ck_rec_feedback_satisfaction'),
        )

    class ConsentRecord(db.Model):
        """Append-only log of what a user agreed to, which version, and when (DPA s.24:
        the controller must be able to show consent). A withdrawal is a new row with granted=False."""
        __tablename__ = 'consent_record'
        id = db.Column(db.Integer, primary_key=True)
        user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
        consent_type = db.Column(db.String(40), nullable=False)     # privacy_notice | age_18_plus
        version = db.Column(db.String(20), nullable=False)          # notice version shown to the user
        granted = db.Column(db.Boolean, nullable=False, default=True)
        source = db.Column(db.String(20), nullable=False, default='app')   # register | app
        created_at = db.Column(db.DateTime, default=now, nullable=False, index=True)

    return SimpleNamespace(
        ConsentRecord=ConsentRecord,
        TutorEmbedding=TutorEmbedding, RecommendationLog=RecommendationLog,
        RecommendationFeedback=RecommendationFeedback,
        UserBlock=UserBlock, UserReport=UserReport, ReportStatusHistory=ReportStatusHistory,
        ModerationResult=ModerationResult, AdminAuditLog=AdminAuditLog, AccountSanction=AccountSanction,
        RefreshToken=RefreshToken, RevokedAccessToken=RevokedAccessToken,
        TutorAvailabilityRule=TutorAvailabilityRule, TutorUnavailableDate=TutorUnavailableDate,
        AppNotification=AppNotification,
    )


# New columns on existing tables (added by app._ensure_columns on startup and by the
# Alembic revision / SQL script). Existing rows get NULL / defaults.
EXTRA_COLUMNS = {
    # training-data collection (added after the first hybrid-matching release)
    'recommendation_log': {'student_text': 'TEXT'},
    'recommendation_feedback': {'training_consent': 'BOOLEAN DEFAULT FALSE', 'training_text': 'TEXT'},
    'message': {
        'moderation_status': "VARCHAR(20) DEFAULT 'delivered'",   # delivered | held | blocked | removed
    },
    'booking': {
        'reference': 'VARCHAR(20)',
        'tutor_profile_id': 'INTEGER',
        'topic': 'VARCHAR(200)',
        'start_at': 'TIMESTAMP',
        'end_at': 'TIMESTAMP',
        'timezone': 'VARCHAR(64)',
        'mode': 'VARCHAR(20)',
        'requirements': 'TEXT',
        'status_reason': 'TEXT',
        'created_at': 'TIMESTAMP',
        'updated_at': 'TIMESTAMP',
        'cancelled_by': 'INTEGER',
        'match_score': 'FLOAT',
        'student_rated_at': 'TIMESTAMP',     # set when the student rates this completed lesson (once)
        # mock QR payment (mock_payment.py); chat opens when confirmed AND paid
        'payment_status': "VARCHAR(20) DEFAULT 'unpaid'",
        'payment_token': 'VARCHAR(64)',
        'payment_token_expires_at': 'TIMESTAMP',
        'paid_at': 'TIMESTAMP',
        'payment_method': 'VARCHAR(30)',
        'payment_amount': 'FLOAT',
        'payment_currency': 'VARCHAR(3)',
    },
    'tutoring_session': {'booking_id': 'INTEGER'},   # tutor reopenings are linked to the booking
}
