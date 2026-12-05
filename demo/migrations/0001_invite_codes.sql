-- Invite codes and upload counters for the demo (ADR 0011, ADR 0012).
-- No CV, name, or email address is stored here.

-- A code is stored only as the SHA-256 hash of its normalized form.
CREATE TABLE invite_codes (
  code_hash  TEXT PRIMARY KEY,
  note       TEXT NOT NULL DEFAULT '',
  max_cvs    INTEGER NOT NULL DEFAULT 3,
  used_cvs   INTEGER NOT NULL DEFAULT 0,
  expires_at TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- CVs drafted per UTC day, across all codes: a backstop if a code leaks.
CREATE TABLE daily_usage (
  day TEXT PRIMARY KEY,
  cvs INTEGER NOT NULL DEFAULT 0
);

-- Only when INVITE_REQUIRED is "false": CVs per visitor per day. The IP
-- address is stored only as an HMAC with a secret key, and rows from
-- earlier days are deleted.
CREATE TABLE ip_usage (
  ip_hash TEXT NOT NULL,
  day     TEXT NOT NULL,
  cvs     INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (ip_hash, day)
);
