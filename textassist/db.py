"""The local message database: SQLite with FTS5 keyword search, drafts, rules and an append-only audit log."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from pathlib import Path

SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS contacts (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  nickname TEXT,
  source_key TEXT UNIQUE,
  category TEXT NOT NULL DEFAULT 'unknown'       -- personal | customer | business | unknown
);

CREATE TABLE IF NOT EXISTS contact_numbers (
  number TEXT PRIMARY KEY,                       -- normalized, see phone.normalize
  contact_id INTEGER NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
  label TEXT
);

CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY,
  source TEXT NOT NULL,                          -- smsie | adb | openmessage | demo
  dedupe_key TEXT NOT NULL UNIQUE,
  thread_key TEXT NOT NULL,                      -- sorted participant numbers, joined by ','
  address TEXT NOT NULL,                         -- other party (sender for inbound, first recipient for outbound)
  direction TEXT NOT NULL CHECK (direction IN ('in', 'out')),
  ts INTEGER NOT NULL,                           -- unix milliseconds
  body TEXT NOT NULL DEFAULT '',
  kind TEXT NOT NULL DEFAULT 'sms',              -- sms | mms | rcs
  has_media INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS messages_thread_ts ON messages(thread_key, ts);
CREATE INDEX IF NOT EXISTS messages_address_ts ON messages(address, ts);

CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(
  body, content='messages', content_rowid='id', tokenize='unicode61 remove_diacritics 2'
);
CREATE TRIGGER IF NOT EXISTS messages_ai AFTER INSERT ON messages BEGIN
  INSERT INTO messages_fts(rowid, body) VALUES (new.id, new.body);
END;
CREATE TRIGGER IF NOT EXISTS messages_ad AFTER DELETE ON messages BEGIN
  INSERT INTO messages_fts(messages_fts, rowid, body) VALUES ('delete', old.id, old.body);
END;

CREATE TABLE IF NOT EXISTS contact_rules (
  number TEXT PRIMARY KEY,                       -- normalized number this rule is for
  mode TEXT NOT NULL CHECK (mode IN ('NEVER', 'READ_ONLY', 'DRAFT_ONLY', 'APPROVAL_REQUIRED', 'LIMITED_AUTO_REPLY')),
  note TEXT,
  updated_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS drafts (
  id INTEGER PRIMARY KEY,
  to_number TEXT NOT NULL,
  body TEXT NOT NULL,
  reason TEXT,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected', 'handed_off', 'failed')),
  body_hash TEXT NOT NULL,
  created_by TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  decided_at INTEGER,
  handed_off_at INTEGER
);
-- One open draft per recipient and text: stops duplicate sends.
CREATE UNIQUE INDEX IF NOT EXISTS drafts_open_unique ON drafts(to_number, body_hash)
  WHERE status IN ('pending', 'approved');

CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY,
  ts INTEGER NOT NULL,
  actor TEXT NOT NULL,                           -- ai | user | system
  action TEXT NOT NULL,
  detail TEXT NOT NULL DEFAULT '{}'
);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit BEGIN
  SELECT RAISE(ABORT, 'audit log is append-only');
END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit BEGIN
  SELECT RAISE(ABORT, 'audit log is append-only');
END;

CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);

-- Live link (connector/textlink.exe). Approved sends wait here; textlink sends them and marks them sent.
CREATE TABLE IF NOT EXISTS outbox (
  id INTEGER PRIMARY KEY,
  draft_id INTEGER,
  to_number TEXT NOT NULL,
  body TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'sending', 'sent', 'failed')),
  error TEXT,
  created_at INTEGER NOT NULL,
  sent_at INTEGER
);
CREATE TABLE IF NOT EXISTS live_conversations (
  conversation_id TEXT PRIMARY KEY,
  thread_key TEXT NOT NULL,
  name TEXT,
  is_group INTEGER NOT NULL DEFAULT 0,
  kind TEXT NOT NULL DEFAULT 'sms',
  participants TEXT NOT NULL DEFAULT '{}',
  updated_at INTEGER NOT NULL
);

-- Separate profiles: each business (and "personal") has its own tone and notes. Only the owner edits these.
CREATE TABLE IF NOT EXISTS businesses (
  key TEXT PRIMARY KEY,                          -- e.g. sunny-side-bakery, lawn-care, personal
  name TEXT NOT NULL,
  tone TEXT NOT NULL DEFAULT '',                 -- how to text for this business
  notes TEXT NOT NULL DEFAULT '',                -- prices, hours, service area, standard answers
  updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS contact_business (
  number TEXT NOT NULL,
  business_key TEXT NOT NULL REFERENCES businesses(key) ON DELETE CASCADE,
  role TEXT NOT NULL DEFAULT 'contact',          -- lead | customer | client | supplier | friend | family | contact
  PRIMARY KEY (number, business_key)
);

-- What the AI has learned about a person: what they want, promises made, open items. Never secrets.
CREATE TABLE IF NOT EXISTS contact_notes (
  id INTEGER PRIMARY KEY,
  number TEXT NOT NULL,
  note TEXT NOT NULL,
  created_by TEXT NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS contact_notes_number ON contact_notes(number, created_at);
"""


def now_ms() -> int:
    return int(time.time() * 1000)


def connect(path: Path | str) -> sqlite3.Connection:
    con = sqlite3.connect(str(path))
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def audit(con: sqlite3.Connection, actor: str, action: str, **detail) -> None:
    con.execute(
        "INSERT INTO audit(ts, actor, action, detail) VALUES (?, ?, ?, ?)",
        (now_ms(), actor, action, json.dumps(detail, default=str, sort_keys=True)),
    )
    con.commit()


def body_hash(to_number: str, body: str) -> str:
    return hashlib.sha256(f"{to_number}\n{body.strip()}".encode()).hexdigest()


def thread_key(numbers: list[str]) -> str:
    return ",".join(sorted({n for n in numbers if n}))


def insert_message(con: sqlite3.Connection, *, source: str, dedupe_key: str, participants: list[str], address: str,
                   direction: str, ts: int, body: str, kind: str = "sms", has_media: bool = False) -> bool:
    """Add one message. Returns False when it was already there."""
    cur = con.execute(
        "INSERT OR IGNORE INTO messages(source, dedupe_key, thread_key, address, direction, ts, body, kind, has_media)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (source, dedupe_key, thread_key(participants), address, direction, ts, body or "", kind, int(has_media)),
    )
    return cur.rowcount == 1


def upsert_contact(con: sqlite3.Connection, *, name: str, numbers: list[tuple[str, str | None]], source_key: str,
                   nickname: str | None = None) -> int:
    row = con.execute("SELECT id FROM contacts WHERE source_key = ?", (source_key,)).fetchone()
    if row:
        cid = row["id"]
        con.execute("UPDATE contacts SET name = ?, nickname = COALESCE(?, nickname) WHERE id = ?", (name, nickname, cid))
    else:
        cid = con.execute("INSERT INTO contacts(name, nickname, source_key) VALUES (?, ?, ?)",
                          (name, nickname, source_key)).lastrowid
    for number, label in numbers:
        if number:
            con.execute("INSERT INTO contact_numbers(number, contact_id, label) VALUES (?, ?, ?)"
                        " ON CONFLICT(number) DO UPDATE SET contact_id = excluded.contact_id, label = excluded.label",
                        (number, cid, label))
    return cid
