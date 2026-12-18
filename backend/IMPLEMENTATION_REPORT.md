# EduConnect — Safety, Moderation, Admin, Booking & API Security: Implementation Report

Date: 18 December 2026 · Backend: Flask/SQLAlchemy/Socket.IO · Frontend: React Native (Expo)

> **Revision 2 (18 Dec 2026, evening): merged into your latest code.** The second upload already contained the new modules
> but still had the old `app.py`, `call_system.py`, `requirements.txt` and frontend wiring. My changes were three-way merged
> on top of your newer versions, so your edits are kept: `load_dotenv(override=True)`, FCM `initializeFCM`, the
> `firebaseConfig` imports, the "tap to view student profile" header, the `clearSession()` refactor, and the new
> `AITutorMatch`, `TutorProfile` and `VoiceCall` files (those files are untouched). Logout now goes through your `clearSession()`,
> which also revokes the tokens on the server.
> Re-tested after the merge: **105 passed / 1 skipped on SQLite, 106 passed on PostgreSQL 16**, with 0 frontend lint errors.
>
> ⚠️ **Test-database guard added.** Because `app.py` now calls `load_dotenv(override=True)`, the `DATABASE_URL` in `.env`
> overrode the test database, and the test fixtures drop all tables. `tests/conftest.py` now disables `.env` loading
> and refuses to run (`pytest.exit`) if the app is connected to any database other than the throwaway test one.
> Note also that `override=True` makes `.env` win over the environment variables set on Cloud Run if a `.env` file is deployed.

## 0. Status at a glance

| Area | Status |
|---|---|
| Block / unblock (backend, both directions, socket + REST + booking) | **Fully implemented and tested** |
| Reporting (validation, duplicates, unique reference) | **Fully implemented and tested** |
| Multilingual moderation, rules engine (EN / FR / Kreol / mixed) | **Implemented and tested** against 44 cases. **The Kreol vocabulary still needs review by native speakers** |
| Multilingual moderation, AI engine (existing LLM client) | **Implemented, but not tested against a live provider.** Tested with mocked provider replies, including invalid ones; this sandbox has no access to your AI host |
| Admin Reports dashboard API (stats, list, evidence, status, actions, audit) | **Fully implemented and tested** |
| Booking lifecycle + availability + double-booking prevention | **Fully implemented and tested**, including a real 8-way race on PostgreSQL |
| JWT (short access tokens, refresh rotation, reuse detection, revocation) | **Fully implemented and tested** |
| RBAC, security headers, CORS, rate limiting, Swagger/OpenAPI | **Fully implemented and tested** |
| Notifications (stored + socket + existing push pipeline) | Storage + socket **tested**. FCM/Expo push uses the existing `push.py` path, which was **not exercised here** (no Firebase credentials) |
| React Native screens and wiring | **Implemented, but not run on a device or simulator.** All files pass a syntax check and lint (no errors). The token/refresh layer passes a Node unit test. The upload had no `package.json`/`node_modules`, so the app could not be built here |

Test results: `pytest` **105 passed, 1 skipped on SQLite**; **106 passed on PostgreSQL 16** (the skipped test is the PostgreSQL-only concurrency race).

---

## 1. Summary of implemented features

1. **Messaging safety:** a ⋮ menu in both chat screens offers Block / Unblock / Report.
   - Blocking is enforced on the server for socket messages, new conversations and bookings. The composer is disabled on both sides, history is kept, and a Blocked users screen allows unblocking.
   - Reports have 7 categories, an optional description, an optional message (only the reported user's own message in that conversation), duplicate detection (409) and an `RPT-XXXXXXXX` reference.
2. **Moderation:**
   - Every text message is analysed before delivery. The result records detected language and segments, category, severity, confidence, decision, explanation and engine.
   - Decisions:
     - **allow:** delivered.
     - **flag:** delivered and marked for human review.
     - **warn:** delivered; the sender gets a warning.
     - **block:** held; the sender sees "not delivered" and an AI incident report is created.
     - **escalate:** held, plus a critical child-safety incident, an urgent admin notification and an automatic **temporary** messaging restriction (72 h by default).
   - Accounts are never suspended permanently automatically.
3. **Admin dashboard:**
   - Live statistics, a searchable, filterable, sortable and paginated list with critical incidents first, and an investigation view.
   - The investigation view shows the evidence window, AI results, related reports, sanctions, status history and audit trail.
   - Actions: warn, restrict messaging, temporary suspension, permanent suspension (needs explicit confirmation) and lifting a sanction. Every action is written to the audit log and takes real effect.
4. **Booking:**
   - "Select tutor" on an AI match now opens the booking flow for exactly that tutor (`match.tutor_id`).
   - Students choose subject, topic, length, format, date and only genuinely free times. They review, then submit.
   - Tutors manage weekly hours, extra dates and blocked dates, and accept, reject, cancel or complete bookings.
   - Students see My bookings, with the cancellation policy applied.
   - Notifications go out for every status change, plus reminders.
5. **Security:**
   - 15-minute access tokens with role, `iss`, `aud` and `jti`. 30-day opaque refresh tokens stored as SHA-256 hashes, rotated on every use; reusing one revokes its family. Logout revokes both tokens.
   - Security headers, CORS restricted to configured origins, Flask-Limiter on sensitive routes plus a socket message limiter, and Swagger UI with Bearer auth.
   - Tokens are kept in SecureStore on the phone.

### Pre-existing security problems fixed along the way
- The socket `send_message` trusted `sender_id` from the client, so anyone could post as anyone. The sender now comes from the authenticated socket.
- `join_conversation` let any client join any room and read other people's chats. Rooms are now derived from the authenticated user.
- `GET /api/conversations/<id>/messages`, `/api/students/<id>/conversations` and `/api/tutors/<id>/conversations` had **no authentication**. They now require the participant or the admin.
- Registration accepted any `role`, including `admin`. Only `student`/`tutor` are accepted now.
- `change-password` printed passwords and hashes to the logs. That is removed, and password changes and resets now revoke refresh tokens.
- Login returned exception details. It now returns a generic message.
- A fresh PostgreSQL database crashed on startup because `call_session` was created before `user`. Fixed in `call_system.py`.

## 2. Files created

**Backend**
- `ext_models.py`: 11 new models plus the column list for existing tables.
- `security.py`: JWT config, refresh rotation, revocation, RBAC decorators, sanctions, headers, rate limits.
- `moderation.py`: language detection, normalisation, rules engine, AI engine, combination logic.
- `safety.py`: block/report API, moderation pipeline, admin reports API, audit.
- `booking.py`: availability, slots, booking lifecycle, reminders.
- `notifications.py`: stored, socket and push notifications plus the API.
- `api_docs.py`: OpenAPI 3 spec and Swagger UI.
- `migrations/versions/c7e1a9d4b2f0_safety_moderation_booking_auth.py`: Alembic revision (idempotent).
- `migration_safety_booking_auth.sql`: the same changes as plain PostgreSQL, for you to run.
- `.env.example`, `pytest.ini`, `IMPLEMENTATION_REPORT.md`.
- `tests/`: `conftest.py`, `test_security.py`, `test_safety.py`, `test_moderation.py`, `test_admin.py`, `test_booking.py`, `test_api_docs_and_regression.py`.

**Frontend (`src/`)**
- `utils/auth.js`: session store, `installAuthFetch()` (adds the token, refreshes on expiry, retries once), `api()` helper, server logout.
- `components/ChatSafetyMenu.jsx`: ⋮ menu, block confirmation, report form.
- `components/BlockedUsers.jsx`, `components/BookingFlow.jsx`, `components/MyBookings.jsx` (student and tutor), `components/TutorAvailability.jsx`, `components/AdminReportsDashboard.jsx`, `components/shared.jsx`.

## 3. Files modified

| File | Change |
|---|---|
| `app.py` (+307/−183 lines) | CORS from config; JWT hardening; `Message.moderation_status`; `Booking` columns and indexes; `M = ext_models.define(db)`; register/login/logout/refresh/change-password changes; secured conversation endpoints; new socket `send_message`/`join`/`leave`; account-deletion guard during an open review; schema bootstrap `_ensure_ext_tables`; registration of the new modules |
| `call_system.py` | `CONNECT_GUARDS` (suspended users cannot connect); `user_for_sid`, `push_to_user`; fresh-database startup fix |
| `requirements.txt` | `Flask-SocketIO` 5.3.5 → **5.3.6** (5.3.5's test client is broken with python-socketio 5.10; runtime behaviour is unchanged); **+ `Flask-Limiter==4.1.1`** |
| `src/App.jsx` | Installs the auth fetch wrapper; socket handshake uses a fresh token; `notification`/`account_suspended` events; forced logout on session expiry; admin flag from the server; Bookings / Availability / Blocked users / Reports views, tabs and menu items; "Select tutor" opens `BookingFlow` |
| `src/utils/storage.js` | `token`/`refreshToken` go to SecureStore (Keychain/Keystore), with automatic migration from AsyncStorage |
| `src/components/AuthModals.jsx` | Stores the refresh token and admin flag; suspension and rate-limit messages |
| `src/components/MessagingVideoChat.jsx`, `TutorMessagingView.jsx` | Safety menu in the header; block/moderation states; "Not delivered" status; warning banners; socket JWT handshake; shared `API_URL` |

**Not touched:** `ml_matcher.py`, `ai_prompt_matcher.py`, `chat_matcher.py`, `normalize.py`, `course_chat.py`, `push.py`. They are byte-identical to the upload, so the matching algorithm and its weights are preserved.

## 4. Database

New tables:
- `user_block`
- `user_report`: user reports and AI incidents, never deleted.
- `report_status_history`
- `moderation_result`
- `admin_audit_log`
- `account_sanction`
- `refresh_token`
- `revoked_access_token`
- `tutor_availability_rule`
- `tutor_unavailable_date`
- `app_notification`: the `dedupe_key` column is unique.

New columns:
- `message.moderation_status`
- `booking`: `reference`, `tutor_profile_id`, `topic`, `start_at`, `end_at`, `timezone`, `mode`, `requirements`, `status_reason`, `created_at`, `updated_at`, `cancelled_by`, `match_score`.

Constraints and indexes:
- Foreign keys use `ON DELETE CASCADE` or `SET NULL` so evidence survives account deletion where appropriate.
- Check constraints: no self-block; valid availability windows.
- Unique pairs.
- A **partial unique index `uq_booking_tutor_active_start (tutor_id, start_at) WHERE status IN ('pending','confirmed')`**, the database-level guard against double booking.

Three ways to apply the changes. All are idempotent and none modifies existing rows.
1. Run `migration_safety_booking_auth.sql` yourself (`psql "$DATABASE_URL" -f …` after a `pg_dump`). It was verified on PostgreSQL 16 against the legacy schema twice in a row, and existing rows were preserved.
2. Use the Alembic revision `c7e1a9d4b2f0`.
3. Let the existing startup bootstrap do it (`_ensure_columns` / `_ensure_ext_tables`). This was verified on a copy of `instance/educonnect.db`.

## 5. New and modified API endpoints

The full list, with roles and schemas, is at `/api/docs`.

- **Auth:**
  - `POST /api/auth/refresh` (new).
  - `login` now returns `access_token`, `refresh_token`, `expires_in` and `user.role`/`is_admin`.
  - `logout` revokes tokens.
  - `GET /api/user/info` adds `role` and `is_admin`.
- **Safety:**
  - `GET|POST /api/safety/blocks`
  - `DELETE /api/safety/blocks/{id}`
  - `GET /api/safety/messaging-status/{id}`
  - `GET /api/safety/report-categories`
  - `POST /api/safety/reports`
  - `GET /api/safety/reports/mine`
- **Admin:**
  - `GET /api/admin/reports`
  - `GET /api/admin/reports/statistics`
  - `GET /api/admin/reports/{id}`
  - `PATCH …/{id}/status`
  - `POST …/{id}/actions`
  - `GET /api/admin/audit-log`
  - `GET /api/admin/moderation/results`
  - `POST /api/admin/moderation/analyze`
  - `POST /api/admin/moderation/purge`
  - `POST /api/admin/bookings/send-reminders`
- **Bookings:**
  - `GET /api/bookings/tutor/{tutor_user_id}/info`
  - `GET /api/availability/tutor/{id}/slots`
  - `GET /api/availability/me`
  - `PUT …/me/weekly`
  - `POST …/me/dates`
  - `DELETE …/me/rules/{id}`
  - `POST|DELETE …/me/unavailable[/{id}]`
  - `POST /api/bookings`
  - `GET /api/bookings/mine`
  - `GET /api/bookings/{id}`
  - `POST …/{id}/accept|reject|cancel|complete`
- **Notifications:**
  - `GET /api/notifications`
  - `POST /api/notifications/{id}/read`
  - `POST /api/notifications/read-all`
- **Now authenticated:**
  - `GET /api/conversations/{id}/messages`: participant or admin.
  - `GET /api/students/{id}/conversations`: owner or admin.
  - `GET /api/tutors/{id}/conversations`: owner or admin.
- **Socket events:**
  - New server → client: `message_blocked`, `message_warning`, `messaging_restricted`, `conversation_blocked`, `conversation_unblocked`, `notification`, `account_suspended`, `join_error`.
  - `message_error` now carries `error` and `message`.

## 6. Multilingual moderation architecture

```
send_message (socket) ─► authenticate sender ─► rate limit ─► block / restriction / suspension check
        ─► moderation.moderate(text, last 5 messages, sender role, recipient likely minor?, repeat-offence count)
             ├─ rules engine
             │    1. normalise: lower-case, strip accents, leetspeak, collapse letter runs, rejoin split-up spellings
             │    2. language: function-word lexicons for en / fr / mfe plus Kreol constructions ("mo pe", "to finn", "ki to"),
             │       per-sentence segments, "mixed" when two languages each hold ≥25%
             │    3. signals: insult, threat, hate, sexual term, image request, secrecy, off-platform/phone number,
             │       minor context, appearance remark, scam, education
             │    4. combine: child-safety verdicts need COMBINATIONS of signals; educational context neutralises sexual vocabulary
             └─ AI engine (existing ai_prompt_matcher._call_llm, JSON mode)
                  input: message + ≤4 previous messages (text + "sender"/"recipient" only — no names, emails, ids), sender role,
                         recipient_is_minor; output validated against fixed enums and clamped; any failure → rules verdict
             ─► combine: the more severe verdict wins (AI cannot downgrade rules). Disagreement of ≥2 levels, low AI
                confidence, AI failure on a non-trivial message, or a lone ambiguous signal toward a minor → needs_human_review
        ─► decision → deliver / warn / hold (+ AI incident report, admin alert, temporary restriction for critical)
```

How "minor" is decided:
- From `date_of_birth` when it is known.
- Otherwise students are treated as possibly under 18 (`MODERATION_ASSUME_STUDENTS_MINOR`), and only for messages a tutor sends to a student.

Privacy and retention:
- Set `MODERATION_AI_ENABLED=false` to keep all message text on your server.
- `allow` results with no report attached are purged after `MODERATION_RETENTION_DAYS` days.

**Before you rely on it:**
- Have Mauritian native speakers review `moderation.SIGNALS` and `LEX['mfe']`, and add real, labelled Kreol examples to `tests/test_moderation.py`.
- The current Kreol list covers common phonetic spellings but is **not a validated lexicon**.
- Check your AI provider's data-retention terms before sending student messages to it.

## 7. Administrator workflow

The administrator is the single account whose email is in `ADMIN_EMAILS`; no new roles or accounts are created.

1. Open **Reports** (a tab and menu item visible only to that account; the server enforces it).
2. Statistics come live from the database. Open critical incidents raise a banner.
3. Filter by category, severity, status or source; search by name, email or reference; sort by priority, newest or oldest; page through results.
4. Open a report to see the reporter and the reported user (name, role, email), the description, the reported message with ±10 messages of context, each message's AI verdict, related reports, active sanctions and the full history. Every view is audited.
5. Change status. Dismissing requires a reason, and the reporter is notified when a report is resolved or dismissed.
6. Apply actions. A reason is always required, and permanent suspension needs an extra confirmation.
   - Restrictions and suspensions take effect immediately: sending is blocked, API calls get a 403, login is refused, refresh tokens are revoked and the socket is disconnected.

## 8. Booking lifecycle

1. The AI match (`tutor_id` = the tutor's user id) opens `BookingFlow`.
2. The flow loads the tutor's info, then the slots (rules minus blocked dates minus active bookings minus anything earlier than now + lead time).
3. The student submits `POST /api/bookings`. In one transaction the server locks the tutor row, checks for a duplicate, re-checks that the slot is valid, checks for a student clash, then inserts. The partial unique index is the backstop.
4. The booking starts as `pending` (or `confirmed` if `BOOKING_REQUIRES_TUTOR_APPROVAL=false`), and both sides are notified.
5. The tutor accepts (re-checked for clashes), rejects, or cancels (a reason is required for confirmed bookings).
6. The student cancels: pending bookings at any time, confirmed bookings with at least 24 h notice.
7. A confirmed session becomes `completed` after its end time, or when the tutor marks it.
8. Reminders go out about 60 minutes before the session, de-duplicated.

## 9. JWT

- HS256 only (`JWT_DECODE_ALGORITHMS=['HS256']`, so `none` and HS512 are rejected).
- `iss`/`aud` validated; 15-minute lifetime; `jti` blocklist on logout.
- The startup check refuses weak or placeholder secrets when `APP_ENV=production`.
- The role claim is informational: every protected endpoint re-reads the role from the database.
- Refresh tokens are 64-byte random strings stored as SHA-256 hashes, grouped in rotation families with reuse detection, and revoked on logout, password change, password reset and suspension.

## 10. Security headers

Every response sets:
- `X-Content-Type-Options: nosniff`
- `X-Frame-Options: DENY`
- `Referrer-Policy: strict-origin-when-cross-origin`
- `Permissions-Policy` (camera, microphone, geolocation, payment and usb all off)
- `Cross-Origin-Opener-Policy: same-origin`

Content-Security-Policy:
- API responses use `default-src 'none'; frame-ancestors 'none'`.
- `/api/docs` gets a separate CSP that allows only `'self'` and `cdn.jsdelivr.net`, with no inline scripts.

Caching: `Cache-Control: no-store` on authenticated and sensitive paths.

HSTS:
- Opt-in with `ENABLE_HSTS=true` in production.
- Defaults to `max-age=31536000` with no `includeSubDomains` or `preload`.

CSP does not affect the native app.

## 11. Swagger / OpenAPI

- `/api/docs` (UI) and `/api/docs/openapi.json`.
- Uses the Bearer JWT scheme: log in, copy `token`, then click **Authorize**.
- Public endpoints are marked `security: []`, and roles are listed on each operation.
- A test fails if any documented path or method doesn't exist, so the spec can't describe hypothetical endpoints.
- Off by default when `APP_ENV=production`; `SWAGGER_ENABLED` overrides this.

## 12. Rate limiting and CORS

Rate limits:
- Login: 10/min and 50/h.
- Register: 5/min.
- Forgot password: 5 per 15 min.
- Reset password: 10 per 15 min.
- Refresh: 30/min.
- Reports: 10/h.
- Bookings: 20/h.
- Uploads: 30/min.
- Default: 600/min.
- Socket messages: 30/min per user.
- Keys are the user id when a token is present, otherwise the IP. Set `TRUST_PROXY=true` behind Cloud Run so the real client IP is used.
- Storage is `memory://`, which is correct for your single gunicorn worker. Use Redis if you scale out.

CORS:
- Applies to `/api/*` and `/uploads/*`, using the origins listed in `CORS_ORIGINS` (`'*'` only in development).
- Allows the `Authorization` header; no credentialed requests.
- Socket.IO uses the same origin list.
- The native app is unaffected because it sends no `Origin` header.

## 13. Privacy and safeguards

- Message history is visible only to the two participants and the administrator.
- Evidence windows are limited (±10 messages).
- The AI receives no identities.
- Reports and incidents are never deleted when their status changes.
- An account with an open report against it cannot delete itself (409) until the review ends.
- Admin views and actions are audited.
- Debug routes remain behind `ENABLE_DEBUG_ROUTES`.

## 14. Tests executed

```
cd backend && python -m pytest -q                         → 105 passed, 1 skipped   (SQLite)
TEST_DATABASE_URL=postgresql://… python -m pytest -q      → 106 passed              (PostgreSQL 16, incl. concurrency race)
```

| Suite | What it covers |
|---|---|
| `test_security` (21) | valid, missing, invalid, tampered, `alg=none`, wrong key, wrong audience, expired and HS512 tokens; refresh rotation and reuse; hashed storage; logout revocation; admin self-registration blocked; students and tutors refused on 8 admin endpoints; headers; HSTS; login rate limit; CORS; suspended account; conversation ownership |
| `test_safety` (12) | delivery; sender spoofing; joining someone else's room; student blocks tutor; tutor blocks student; new conversation refused; unblock; history preserved; reports from both roles; duplicates; validation; participant-only history; socket rate limit |
| `test_moderation` (44) | language detection: 8 cases across en, fr, mfe and mixed; normalisation; 18 verdict cases across 3 languages; education vs abuse; minor escalation; human-review flag; repeated harassment; AI combine, no downgrade, 5 invalid or failed AI replies → fallback; no identities sent to the AI; end-to-end hold, warn, escalate and restrict; clean messages in 3 languages |
| `test_admin` (8) | statistics; search, filters, sort and pagination; evidence; status persistence and history; actions with real effect; audit fields; AI incidents; non-admin refused; deletion guard |
| `test_booking` (10) | AI tutor info and slots; full lifecycle with both dashboards in sync; reject and cancel policy; 9 validation failures; duplicate and double booking; blocked and extra dates; tutor isolation; blocked student cannot book; reminders sent once; **8 simultaneous requests → exactly 1 succeeds (PostgreSQL)** |
| `test_api_docs_and_regression` (11) | Swagger loads; spec matches the real routes; security markers; no secrets; disable switch; Authorize flow; existing endpoints (`health`, `tutors`, `courses`, profiles, matching, register/login, change password, notifications) |

Frontend checks:
- All new and changed files pass esbuild parsing and ESLint (`no-undef`, `jsx-no-undef`, `rules-of-hooks`) with 0 errors.
- `utils/auth.js` passed a Node test covering token attachment, single-flight refresh for parallel calls, session cleared on a failed refresh, and no token sent to auth endpoints.
- **No device or simulator run was possible.**

## 15. Outstanding limitations and manual steps

1. **Rotate every secret in `backend/.env`.** The file was inside the uploaded zip.
2. Frontend: `npx expo install expo-secure-store`, then build and click through every new screen on Android and iOS. Nothing on the frontend has been run.
3. **After deploying, every user has to log in again once.** Old 30-day tokens have no `iss`/`aud` and are now rejected.
4. Once every installed app version sends a token on the socket (this build does), set `SOCKET_REQUIRE_JWT=true`.
5. Have native speakers review the Kreol moderation vocabulary, and test the AI path against your real provider with `POST /api/admin/moderation/analyze`.
6. The administrator account is an admin only: it is refused on student/tutor-only endpoints such as booking.
7. `course_cascade.py`, which `app.py` imports, was not in the upload. Startup prints a warning about it, as it did before these changes.
8. On the web build tokens stay in `localStorage`; there is no keystore in the browser.
9. Blocking a date does not cancel existing bookings on it; the tutor is told how many there are.
10. Push delivery of the new notifications depends on your Firebase/Expo setup and was not tested here.

## 16. Deployment instructions

1. **Back up:** `pg_dump "$DATABASE_URL" > backup_$(date +%F).sql`.
2. **Schema:** `psql "$DATABASE_URL" -f migration_safety_booking_auth.sql`. Alternatively, let the app's startup bootstrap create everything.
3. **Configure** from `.env.example`:
   - `APP_ENV=production`
   - a strong `JWT_SECRET_KEY` (≥32 characters)
   - `ADMIN_EMAILS=<the one admin email>`
   - `CORS_ORIGINS`
   - `TRUST_PROXY=true` on Cloud Run
   - `ENABLE_HSTS=true` once HTTPS is confirmed
   - `SWAGGER_ENABLED` as you prefer
4. **Install and test:** `pip install -r requirements.txt && python -m pytest -q`. Never point `TEST_DATABASE_URL` at real data, because the tests drop every table.
5. **Deploy the backend.** Watch the startup log for `[SECURITY]` and `[SCHEMA]` lines.
6. **Frontend:** `npx expo install expo-secure-store`, build, smoke-test (login, chat, block, report, book, admin), then release.
7. After every user is on the new app version, set `SOCKET_REQUIRE_JWT=true`.

Nothing was deployed and no production data was touched.
