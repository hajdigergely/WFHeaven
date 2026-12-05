-- Phase 3: the follow-up chat (ADR 0014). One row per draft profile, with a
-- message counter only. The conversation itself is never stored: it lives in
-- the visitor's browser. The chat token is stored only as its SHA-256 hash,
-- and rows are deleted a day after the draft.
CREATE TABLE chats (
  token_hash TEXT PRIMARY KEY,
  messages   INTEGER NOT NULL DEFAULT 0,
  expires_at TEXT NOT NULL
);
