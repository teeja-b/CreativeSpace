-- EduConnect: safety, moderation, admin reports, bookings, notifications, refresh tokens
-- PostgreSQL. Idempotent (safe to run more than once, and safe after the app's startup
-- bootstrap has already created some of these objects). Run it yourself, e.g.:
--   psql "$DATABASE_URL" -f migration_safety_booking_auth.sql
-- Take a backup first:  pg_dump "$DATABASE_URL" > backup_before_safety.sql
-- No existing rows are modified or deleted.

BEGIN;

ALTER TABLE "message" ADD COLUMN IF NOT EXISTS moderation_status VARCHAR(20) DEFAULT 'delivered';
ALTER TABLE "booking" ADD COLUMN IF NOT EXISTS reference VARCHAR(20);
ALTER TABLE "booking" ADD COLUMN IF NOT EXISTS tutor_profile_id INTEGER;
ALTER TABLE "booking" ADD COLUMN IF NOT EXISTS topic VARCHAR(200);
ALTER TABLE "booking" ADD COLUMN IF NOT EXISTS start_at TIMESTAMP;
ALTER TABLE "booking" ADD COLUMN IF NOT EXISTS end_at TIMESTAMP;
ALTER TABLE "booking" ADD COLUMN IF NOT EXISTS timezone VARCHAR(64);
ALTER TABLE "booking" ADD COLUMN IF NOT EXISTS mode VARCHAR(20);
ALTER TABLE "booking" ADD COLUMN IF NOT EXISTS requirements TEXT;
ALTER TABLE "booking" ADD COLUMN IF NOT EXISTS status_reason TEXT;
ALTER TABLE "booking" ADD COLUMN IF NOT EXISTS created_at TIMESTAMP;
ALTER TABLE "booking" ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP;
ALTER TABLE "booking" ADD COLUMN IF NOT EXISTS cancelled_by INTEGER;
ALTER TABLE "booking" ADD COLUMN IF NOT EXISTS match_score FLOAT;
ALTER TABLE booking DROP CONSTRAINT IF EXISTS fk_booking_tutor_profile;
ALTER TABLE booking ADD CONSTRAINT fk_booking_tutor_profile FOREIGN KEY (tutor_profile_id) REFERENCES tutor_profile (id) ON DELETE SET NULL;
ALTER TABLE booking DROP CONSTRAINT IF EXISTS fk_booking_cancelled_by;
ALTER TABLE booking ADD CONSTRAINT fk_booking_cancelled_by FOREIGN KEY (cancelled_by) REFERENCES "user" (id) ON DELETE SET NULL;

CREATE TABLE IF NOT EXISTS user_block (
	id SERIAL NOT NULL, 
	blocker_id INTEGER NOT NULL, 
	blocked_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_user_block_pair UNIQUE (blocker_id, blocked_id), 
	CONSTRAINT ck_user_block_not_self CHECK (blocker_id <> blocked_id), 
	FOREIGN KEY(blocker_id) REFERENCES "user" (id) ON DELETE CASCADE, 
	FOREIGN KEY(blocked_id) REFERENCES "user" (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_user_block_blocked_id ON user_block (blocked_id);
CREATE INDEX IF NOT EXISTS ix_user_block_blocker_id ON user_block (blocker_id);

CREATE TABLE IF NOT EXISTS moderation_result (
	id SERIAL NOT NULL, 
	message_id INTEGER, 
	conversation_id INTEGER, 
	sender_id INTEGER, 
	detected_language VARCHAR(20) NOT NULL, 
	language_segments TEXT, 
	category VARCHAR(30) NOT NULL, 
	severity VARCHAR(10) NOT NULL, 
	confidence FLOAT NOT NULL, 
	decision VARCHAR(10) NOT NULL, 
	explanation TEXT, 
	engine VARCHAR(20) NOT NULL, 
	needs_human_review BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(message_id) REFERENCES message (id) ON DELETE CASCADE, 
	FOREIGN KEY(conversation_id) REFERENCES conversation (id) ON DELETE SET NULL, 
	FOREIGN KEY(sender_id) REFERENCES "user" (id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS ix_moderation_result_conversation_id ON moderation_result (conversation_id);
CREATE INDEX IF NOT EXISTS ix_moderation_result_created_at ON moderation_result (created_at);
CREATE INDEX IF NOT EXISTS ix_moderation_result_decision ON moderation_result (decision);
CREATE INDEX IF NOT EXISTS ix_moderation_result_message_id ON moderation_result (message_id);
CREATE INDEX IF NOT EXISTS ix_moderation_result_sender_id ON moderation_result (sender_id);

CREATE TABLE IF NOT EXISTS user_report (
	id SERIAL NOT NULL, 
	reference VARCHAR(20) NOT NULL, 
	source VARCHAR(10) NOT NULL, 
	reporter_id INTEGER, 
	reported_user_id INTEGER, 
	conversation_id INTEGER, 
	message_id INTEGER, 
	category VARCHAR(30) NOT NULL, 
	description TEXT, 
	severity VARCHAR(10) NOT NULL, 
	severity_rank INTEGER NOT NULL, 
	is_child_safety BOOLEAN NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	status_reason TEXT, 
	moderation_result_id INTEGER, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (reference), 
	FOREIGN KEY(reporter_id) REFERENCES "user" (id) ON DELETE SET NULL, 
	FOREIGN KEY(reported_user_id) REFERENCES "user" (id) ON DELETE SET NULL, 
	FOREIGN KEY(conversation_id) REFERENCES conversation (id) ON DELETE SET NULL, 
	FOREIGN KEY(message_id) REFERENCES message (id) ON DELETE SET NULL, 
	FOREIGN KEY(moderation_result_id) REFERENCES moderation_result (id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS ix_user_report_category ON user_report (category);
CREATE INDEX IF NOT EXISTS ix_user_report_created_at ON user_report (created_at);
CREATE INDEX IF NOT EXISTS ix_user_report_is_child_safety ON user_report (is_child_safety);
CREATE INDEX IF NOT EXISTS ix_user_report_reported_user_id ON user_report (reported_user_id);
CREATE INDEX IF NOT EXISTS ix_user_report_reporter_id ON user_report (reporter_id);
CREATE INDEX IF NOT EXISTS ix_user_report_severity ON user_report (severity);
CREATE INDEX IF NOT EXISTS ix_user_report_severity_rank ON user_report (severity_rank);
CREATE INDEX IF NOT EXISTS ix_user_report_status ON user_report (status);

CREATE TABLE IF NOT EXISTS report_status_history (
	id SERIAL NOT NULL, 
	report_id INTEGER NOT NULL, 
	old_status VARCHAR(20), 
	new_status VARCHAR(20) NOT NULL, 
	changed_by INTEGER, 
	reason TEXT, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(report_id) REFERENCES user_report (id) ON DELETE CASCADE, 
	FOREIGN KEY(changed_by) REFERENCES "user" (id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS ix_report_status_history_report_id ON report_status_history (report_id);

CREATE TABLE IF NOT EXISTS admin_audit_log (
	id SERIAL NOT NULL, 
	admin_id INTEGER, 
	action VARCHAR(40) NOT NULL, 
	target_user_id INTEGER, 
	report_id INTEGER, 
	reason TEXT, 
	details TEXT, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(admin_id) REFERENCES "user" (id) ON DELETE SET NULL, 
	FOREIGN KEY(target_user_id) REFERENCES "user" (id) ON DELETE SET NULL, 
	FOREIGN KEY(report_id) REFERENCES user_report (id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS ix_admin_audit_log_admin_id ON admin_audit_log (admin_id);
CREATE INDEX IF NOT EXISTS ix_admin_audit_log_created_at ON admin_audit_log (created_at);
CREATE INDEX IF NOT EXISTS ix_admin_audit_log_report_id ON admin_audit_log (report_id);
CREATE INDEX IF NOT EXISTS ix_admin_audit_log_target_user_id ON admin_audit_log (target_user_id);

CREATE TABLE IF NOT EXISTS account_sanction (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	sanction_type VARCHAR(30) NOT NULL, 
	reason TEXT, 
	report_id INTEGER, 
	created_by INTEGER, 
	starts_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	ends_at TIMESTAMP WITHOUT TIME ZONE, 
	revoked_at TIMESTAMP WITHOUT TIME ZONE, 
	revoked_by INTEGER, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES "user" (id) ON DELETE CASCADE, 
	FOREIGN KEY(report_id) REFERENCES user_report (id) ON DELETE SET NULL, 
	FOREIGN KEY(created_by) REFERENCES "user" (id) ON DELETE SET NULL, 
	FOREIGN KEY(revoked_by) REFERENCES "user" (id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS ix_account_sanction_user_id ON account_sanction (user_id);

CREATE TABLE IF NOT EXISTS refresh_token (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	jti VARCHAR(64) NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	family_id VARCHAR(64) NOT NULL, 
	expires_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	revoked_at TIMESTAMP WITHOUT TIME ZONE, 
	replaced_by_jti VARCHAR(64), 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES "user" (id) ON DELETE CASCADE, 
	UNIQUE (jti), 
	UNIQUE (token_hash)
);
CREATE INDEX IF NOT EXISTS ix_refresh_token_family_id ON refresh_token (family_id);
CREATE INDEX IF NOT EXISTS ix_refresh_token_user_id ON refresh_token (user_id);

CREATE TABLE IF NOT EXISTS revoked_access_token (
	id SERIAL NOT NULL, 
	jti VARCHAR(64) NOT NULL, 
	expires_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (jti)
);
CREATE INDEX IF NOT EXISTS ix_revoked_access_token_expires_at ON revoked_access_token (expires_at);

CREATE TABLE IF NOT EXISTS tutor_availability_rule (
	id SERIAL NOT NULL, 
	tutor_user_id INTEGER NOT NULL, 
	weekday INTEGER, 
	specific_date DATE, 
	start_time TIME WITHOUT TIME ZONE NOT NULL, 
	end_time TIME WITHOUT TIME ZONE NOT NULL, 
	timezone VARCHAR(64) NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_avail_rule_times CHECK (start_time < end_time), 
	CONSTRAINT ck_avail_rule_kind CHECK ((weekday IS NULL) <> (specific_date IS NULL)), 
	CONSTRAINT ck_avail_rule_weekday CHECK (weekday IS NULL OR (weekday >= 0 AND weekday <= 6)), 
	FOREIGN KEY(tutor_user_id) REFERENCES "user" (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_tutor_availability_rule_tutor_user_id ON tutor_availability_rule (tutor_user_id);

CREATE TABLE IF NOT EXISTS tutor_unavailable_date (
	id SERIAL NOT NULL, 
	tutor_user_id INTEGER NOT NULL, 
	date DATE NOT NULL, 
	reason VARCHAR(200), 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_tutor_unavailable_date UNIQUE (tutor_user_id, date), 
	FOREIGN KEY(tutor_user_id) REFERENCES "user" (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_tutor_unavailable_date_tutor_user_id ON tutor_unavailable_date (tutor_user_id);

CREATE TABLE IF NOT EXISTS app_notification (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	kind VARCHAR(40) NOT NULL, 
	title VARCHAR(200) NOT NULL, 
	body VARCHAR(500), 
	data TEXT, 
	dedupe_key VARCHAR(120), 
	read_at TIMESTAMP WITHOUT TIME ZONE, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES "user" (id) ON DELETE CASCADE, 
	UNIQUE (dedupe_key)
);
CREATE INDEX IF NOT EXISTS ix_app_notification_created_at ON app_notification (created_at);
CREATE INDEX IF NOT EXISTS ix_app_notification_user_id ON app_notification (user_id);

-- Booking: indexes and the database-level double-booking guard
CREATE UNIQUE INDEX IF NOT EXISTS uq_booking_tutor_active_start ON booking (tutor_id, start_at)
    WHERE status IN ('pending', 'confirmed');
CREATE UNIQUE INDEX IF NOT EXISTS uq_booking_reference ON booking (reference);
CREATE INDEX IF NOT EXISTS ix_booking_tutor_status ON booking (tutor_id, status);
CREATE INDEX IF NOT EXISTS ix_booking_student_status ON booking (student_id, status);
CREATE INDEX IF NOT EXISTS ix_booking_start_at ON booking (start_at);

COMMIT;

-- Check afterwards:
--   SELECT table_name FROM information_schema.tables
--    WHERE table_name IN ('user_block','user_report','moderation_result','admin_audit_log','account_sanction',
--                         'refresh_token','revoked_access_token','tutor_availability_rule','tutor_unavailable_date',
--                         'report_status_history','app_notification') ORDER BY 1;
