-- Testers, their profiles, and the jobs already sent to them (Phase 2,
-- ADR 0012, ADR 0013). No CV, name, or job data is stored here.

-- Confirmation emails sent per invite code: at most SIGNUP_EMAILS_PER_CODE.
ALTER TABLE invite_codes ADD COLUMN signup_emails INTEGER NOT NULL DEFAULT 0;

-- Only when INVITE_REQUIRED is "false": confirmation emails per visitor per day.
ALTER TABLE ip_usage ADD COLUMN signups INTEGER NOT NULL DEFAULT 0;

-- One row per email address. A pending row becomes active when the tester
-- confirms the address; unconfirmed rows are deleted after 7 days.
CREATE TABLE testers (
  id                 TEXT PRIMARY KEY,  -- 32 random hex characters
  email              TEXT NOT NULL UNIQUE,  -- lowercase
  status             TEXT NOT NULL CHECK (status IN ('pending', 'active')),
  role               TEXT NOT NULL DEFAULT 'tester' CHECK (role IN ('tester', 'maintainer')),
  profile            TEXT NOT NULL,  -- JSON, in the ranker's profile format
  consent_version    TEXT NOT NULL,
  consented_at       TEXT NOT NULL,
  created_at         TEXT NOT NULL,
  confirmed_at       TEXT,
  -- Only while pending: SHA-256 hashes of the tokens in the confirmation
  -- link and on the "Check your inbox" page, and the invite code's hash, so
  -- "Send it again" counts against the same code. Cleared on confirmation.
  confirm_hash       TEXT,
  confirm_expires_at TEXT,
  resend_hash        TEXT,
  invite_hash        TEXT
);

-- Jobs already sent, as HMAC-SHA256 hashes made with a key that only the
-- daily GitHub Actions run has. Deleted after 60 days, or with the tester.
CREATE TABLE sent_jobs (
  tester_id TEXT NOT NULL REFERENCES testers(id) ON DELETE CASCADE,
  job_hash  TEXT NOT NULL,
  day       TEXT NOT NULL,
  PRIMARY KEY (tester_id, job_hash)
);
