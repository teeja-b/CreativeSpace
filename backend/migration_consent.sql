-- Consent records (18+ declaration and Privacy Notice acceptance).
-- The backend creates this table automatically on startup; run this only if you
-- prefer to create it yourself in Supabase / PostgreSQL first.
CREATE TABLE IF NOT EXISTS consent_record (
    id            SERIAL PRIMARY KEY,
    user_id       INTEGER NOT NULL REFERENCES "user"(id) ON DELETE CASCADE,
    consent_type  VARCHAR(40) NOT NULL,
    version       VARCHAR(20) NOT NULL,
    granted       BOOLEAN NOT NULL DEFAULT TRUE,
    source        VARCHAR(20) NOT NULL DEFAULT 'app',
    created_at    TIMESTAMP NOT NULL DEFAULT (now() AT TIME ZONE 'utc')
);
CREATE INDEX IF NOT EXISTS ix_consent_record_user_id ON consent_record (user_id);
CREATE INDEX IF NOT EXISTS ix_consent_record_created_at ON consent_record (created_at);
