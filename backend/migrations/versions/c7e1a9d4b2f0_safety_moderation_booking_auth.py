"""safety, moderation, admin reports, bookings, notifications, refresh tokens

Revision ID: c7e1a9d4b2f0
Revises: b3f465664707
Create Date: 2026-12-18 12:00:00

Idempotent: every table/column/index is created only if missing, so it is safe on databases
that app.py's startup bootstrap (_ensure_columns / _ensure_ext_tables) already upgraded.
The same DDL for PostgreSQL is in migration_safety_booking_auth.sql.
"""
from alembic import op
import sqlalchemy as sa
from flask import current_app

revision = 'c7e1a9d4b2f0'
down_revision = 'b3f465664707'
branch_labels = None
depends_on = None

NEW_TABLES = ('user_block', 'moderation_result', 'user_report', 'report_status_history', 'admin_audit_log',
              'account_sanction', 'refresh_token', 'revoked_access_token', 'tutor_availability_rule',
              'tutor_unavailable_date', 'app_notification')


def upgrade():
    import ext_models
    bind = op.get_bind()
    insp = sa.inspect(bind)
    metadata = current_app.extensions['migrate'].db.metadata

    for table, cols in ext_models.EXTRA_COLUMNS.items():
        have = {c['name'] for c in insp.get_columns(table)}
        for name, ddl in cols.items():
            if name not in have:
                op.execute(f'ALTER TABLE "{table}" ADD COLUMN {name} {ddl}')

    for name in NEW_TABLES:                      # order respects foreign keys
        metadata.tables[name].create(bind=bind, checkfirst=True)

    for stmt in (
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_booking_tutor_active_start ON booking (tutor_id, start_at) "
        "WHERE status IN ('pending', 'confirmed')",
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_booking_reference ON booking (reference)",
        "CREATE INDEX IF NOT EXISTS ix_booking_tutor_status ON booking (tutor_id, status)",
        "CREATE INDEX IF NOT EXISTS ix_booking_student_status ON booking (student_id, status)",
        "CREATE INDEX IF NOT EXISTS ix_booking_start_at ON booking (start_at)",
    ):
        op.execute(stmt)


def downgrade():
    # Reports, moderation evidence and audit logs are safety records: they are not dropped
    # automatically. Drop them by hand only after exporting what must be retained.
    for stmt in ("DROP INDEX IF EXISTS uq_booking_tutor_active_start", "DROP INDEX IF EXISTS uq_booking_reference",
                 "DROP INDEX IF EXISTS ix_booking_tutor_status", "DROP INDEX IF EXISTS ix_booking_student_status",
                 "DROP INDEX IF EXISTS ix_booking_start_at"):
        op.execute(stmt)
    for name in ('app_notification', 'tutor_unavailable_date', 'tutor_availability_rule', 'revoked_access_token',
                 'refresh_token', 'user_block'):
        op.execute(f'DROP TABLE IF EXISTS {name}')
