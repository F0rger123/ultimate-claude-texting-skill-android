"""The draft queue. The AI can only add drafts. Approving, rejecting and handing off happen in the CLI, by you."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from . import db, handoff, live, policy
from .config import Settings
from .phone import normalize, pretty
from .redact import CODE, SECRET, contains_secret

MAX_LEN = 1000


class DraftError(Exception):
    pass


def live_paired(s: Settings) -> bool:
    """True once textlink is paired with Google Messages: sends then go out with no phone cable."""
    return (s.root / "session.bin").exists()


def outbox_status(con: sqlite3.Connection, draft_id: int) -> dict | None:
    r = con.execute("SELECT status, error FROM outbox WHERE draft_id = ? ORDER BY id DESC LIMIT 1", (draft_id,)).fetchone()
    return dict(r) if r else None


def queue(con: sqlite3.Connection, s: Settings, to: str, body: str, reason: str = "", actor: str = "ai",
          standing: bool = False) -> dict:
    number = normalize(to)
    body = (body or "").strip()
    if not number:
        raise DraftError("No recipient.")
    if not body:
        raise DraftError("Empty draft.")
    if len(body) > MAX_LEN:
        raise DraftError(f"Draft is longer than {MAX_LEN} characters.")
    if CODE in body or SECRET in body or contains_secret(body):
        raise DraftError("Draft looks like it contains a login code, password or other secret. Not queued.")
    d = policy.can_draft(con, s, number, standing and actor != "ai")
    if not d.ok:
        db.audit(con, actor, "draft_refused", to=number, reason=d.reason)
        raise DraftError(d.reason)
    h = db.body_hash(number, body)
    existing = con.execute("SELECT id FROM drafts WHERE to_number = ? AND body_hash = ? AND status IN ('pending', 'approved')",
                           (number, h)).fetchone()
    if existing:
        return {"id": existing["id"], "status": "already queued"}
    did = con.execute("INSERT INTO drafts(to_number, body, reason, body_hash, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                      (number, body, reason[:300], h, actor, db.now_ms())).lastrowid
    con.commit()
    db.audit(con, actor, "draft_queued", draft=did, to=number, chars=len(body))
    return {"id": did, "status": "pending", "to": pretty(number),
            "next": "Nothing was sent. The owner reviews it with `textassist drafts`."}


def list_drafts(con: sqlite3.Connection, status: str = "pending") -> list[sqlite3.Row]:
    if status == "all":
        return con.execute("SELECT * FROM drafts ORDER BY created_at DESC LIMIT 100").fetchall()
    return con.execute("SELECT * FROM drafts WHERE status = ? ORDER BY created_at", (status,)).fetchall()


def get(con: sqlite3.Connection, draft_id: int) -> sqlite3.Row:
    row = con.execute("SELECT * FROM drafts WHERE id = ?", (draft_id,)).fetchone()
    if not row:
        raise DraftError(f"No draft {draft_id}.")
    return row


def decide(con: sqlite3.Connection, draft_id: int, approve: bool) -> None:
    row = get(con, draft_id)
    if row["status"] != "pending":
        raise DraftError(f"Draft {draft_id} is {row['status']}.")
    con.execute("UPDATE drafts SET status = ?, decided_at = ? WHERE id = ?",
                ("approved" if approve else "rejected", db.now_ms(), draft_id))
    con.commit()
    db.audit(con, "user", "draft_approved" if approve else "draft_rejected", draft=draft_id)


def hand_off(con: sqlite3.Connection, s: Settings, draft_id: int, execute: bool = False,
             now: datetime | None = None, runner=None, standing: bool = False) -> dict:
    """Open Google Messages on the phone with the approved text filled in. You tap Send on the phone.

    Without execute=True this only shows the adb command (dry run).
    """
    row = get(con, draft_id)
    d = policy.can_hand_off(con, s, row, now, standing)
    if not d.ok:
        db.audit(con, "user", "handoff_refused", draft=draft_id, reason=d.reason)
        raise DraftError(d.reason)
    if live_paired(s):
        if not execute:
            return {"dry_run": True, "command": ["textlink (live link): send to", row["to_number"]]}
        cur = con.execute("UPDATE drafts SET status = 'handed_off', handed_off_at = ? WHERE id = ? AND status = 'approved'",
                          (db.now_ms(), draft_id))
        if cur.rowcount != 1:
            con.commit()
            raise DraftError("Draft was already handed off.")
        con.commit()
        oid = live.queue_send(con, s, draft_id, row["to_number"], row["body"])
        db.audit(con, "user", "queued_live_send", draft=draft_id, outbox=oid, to=row["to_number"])
        return {"ok": True, "live": True, "outbox": oid}
    cmd = handoff.build_command(row["to_number"], row["body"])
    if not execute:
        return {"dry_run": True, "command": cmd}
    # Claim the draft first so a second run cannot open it twice.
    cur = con.execute("UPDATE drafts SET status = 'handed_off', handed_off_at = ? WHERE id = ? AND status = 'approved'",
                      (db.now_ms(), draft_id))
    con.commit()
    if cur.rowcount != 1:
        raise DraftError("Draft was already handed off.")
    result = handoff.run(cmd, runner=runner)
    if not result["ok"]:
        con.execute("UPDATE drafts SET status = 'failed' WHERE id = ?", (draft_id,))
        con.commit()
    db.audit(con, "user", "handed_off" if result["ok"] else "handoff_failed", draft=draft_id, to=row["to_number"],
             error=result.get("error"))
    return result
