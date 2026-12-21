-- EduConnect: mock QR payment + booking-based chat access + tutor chat reopening.
-- PostgreSQL / Supabase. Idempotent and additive: no rows are changed or deleted.
-- The backend also adds these columns on startup if they are missing.
--
-- Existing confirmed bookings start as 'unpaid': students pay (mock) from My bookings to open chat.

BEGIN;

-- Booking: mock payment (no real money; see backend/mock_payment.py)
ALTER TABLE booking ADD COLUMN IF NOT EXISTS payment_status VARCHAR(20) DEFAULT 'unpaid';
ALTER TABLE booking ADD COLUMN IF NOT EXISTS payment_token VARCHAR(64);
ALTER TABLE booking ADD COLUMN IF NOT EXISTS payment_token_expires_at TIMESTAMP;
ALTER TABLE booking ADD COLUMN IF NOT EXISTS paid_at TIMESTAMP;
ALTER TABLE booking ADD COLUMN IF NOT EXISTS payment_method VARCHAR(30);
ALTER TABLE booking ADD COLUMN IF NOT EXISTS payment_amount DOUBLE PRECISION;
ALTER TABLE booking ADD COLUMN IF NOT EXISTS payment_currency VARCHAR(3);
ALTER TABLE booking ADD COLUMN IF NOT EXISTS student_rated_at TIMESTAMP;
UPDATE booking SET payment_status = 'unpaid' WHERE payment_status IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_booking_payment_token ON booking (payment_token);

-- Tutor reopenings of ended chats (audit trail), linked to the booking
ALTER TABLE tutoring_session ADD COLUMN IF NOT EXISTS booking_id INTEGER REFERENCES booking(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS ix_tutoring_session_booking_id ON tutoring_session (booking_id);

COMMIT;
