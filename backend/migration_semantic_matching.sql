-- EduConnect: hybrid (semantic) tutor matching tables, incl. optional training-data columns.
-- PostgreSQL / Supabase. Idempotent; no existing rows are changed. Safe to run again if you ran an
-- earlier version of this file (the ALTER TABLE lines add the newer columns).
-- Run in the Supabase SQL Editor (or psql) AFTER migration_safety_booking_auth.sql.
-- The backend also creates these tables/columns on startup if they are missing.

BEGIN;

CREATE TABLE IF NOT EXISTS tutor_embedding (
	id SERIAL NOT NULL, 
	tutor_profile_id INTEGER NOT NULL, 
	model VARCHAR(120) NOT NULL, 
	text_hash VARCHAR(64) NOT NULL, 
	dims INTEGER NOT NULL, 
	vector TEXT NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_tutor_embedding_model UNIQUE (tutor_profile_id, model), 
	FOREIGN KEY(tutor_profile_id) REFERENCES tutor_profile (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_tutor_embedding_tutor_profile_id ON tutor_embedding (tutor_profile_id);
ALTER TABLE tutor_embedding ENABLE ROW LEVEL SECURITY;  -- keep it out of Supabase's public REST API

CREATE TABLE IF NOT EXISTS recommendation_log (
	id SERIAL NOT NULL, 
	student_user_id INTEGER NOT NULL, 
	mode VARCHAR(20) NOT NULL, 
	algorithm VARCHAR(20) NOT NULL, 
	semantic_status VARCHAR(40), 
	model VARCHAR(120), 
	semantic_weight FLOAT, 
	results TEXT NOT NULL, 
	student_text TEXT, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(student_user_id) REFERENCES "user" (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_recommendation_log_created_at ON recommendation_log (created_at);
CREATE INDEX IF NOT EXISTS ix_recommendation_log_student_user_id ON recommendation_log (student_user_id);
ALTER TABLE recommendation_log ADD COLUMN IF NOT EXISTS student_text TEXT;
ALTER TABLE recommendation_log ENABLE ROW LEVEL SECURITY;  -- keep it out of Supabase's public REST API

CREATE TABLE IF NOT EXISTS recommendation_feedback (
	id SERIAL NOT NULL, 
	recommendation_log_id INTEGER, 
	student_user_id INTEGER NOT NULL, 
	tutor_user_id INTEGER NOT NULL, 
	suitable BOOLEAN, 
	approach_matched BOOLEAN, 
	lesson_completed BOOLEAN, 
	satisfaction INTEGER, 
	would_book_again BOOLEAN, 
	training_consent BOOLEAN, 
	training_text TEXT, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_rec_feedback_satisfaction CHECK (satisfaction IS NULL OR (satisfaction >= 1 AND satisfaction <= 5)), 
	FOREIGN KEY(recommendation_log_id) REFERENCES recommendation_log (id) ON DELETE SET NULL, 
	FOREIGN KEY(student_user_id) REFERENCES "user" (id) ON DELETE CASCADE, 
	FOREIGN KEY(tutor_user_id) REFERENCES "user" (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_recommendation_feedback_recommendation_log_id ON recommendation_feedback (recommendation_log_id);
CREATE INDEX IF NOT EXISTS ix_recommendation_feedback_student_user_id ON recommendation_feedback (student_user_id);
CREATE INDEX IF NOT EXISTS ix_recommendation_feedback_tutor_user_id ON recommendation_feedback (tutor_user_id);
ALTER TABLE recommendation_feedback ADD COLUMN IF NOT EXISTS training_consent BOOLEAN DEFAULT FALSE;
ALTER TABLE recommendation_feedback ADD COLUMN IF NOT EXISTS training_text TEXT;
ALTER TABLE recommendation_feedback ENABLE ROW LEVEL SECURITY;  -- keep it out of Supabase's public REST API

-- One rating per completed lesson (session ratings are only accepted after a completed booking)
ALTER TABLE booking ADD COLUMN IF NOT EXISTS student_rated_at TIMESTAMP;

COMMIT;
