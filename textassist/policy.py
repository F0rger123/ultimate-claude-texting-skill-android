"""Who the AI may draft for, and when an approved draft may go to the phone. Enforced in code, not in the prompt."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, time as dtime

from . import db
from .config import Settings
from .phone import is_short_code, normalize

ORDER = ["NEVER", "READ_ONLY", "DRAFT_ONLY", "APPROVAL_REQUIRED", "LIMITED_AUTO_REPLY"]
RANK = {m: i for i, m in enumerate(ORDER)}


@dataclass
class Decision:
    ok: bool
    reason: str


def contact_rule(con: sqlite3.Connection, number: str) -> str | None:
    row = con.execute("SELECT mode FROM contact_rules WHERE number = ?", (normalize(number),)).fetchone()
    return row["mode"] if row else None


def effective_mode(con: sqlite3.Connection, s: Settings, number: str, standing: bool = False) -> str:
    """The lower of the global mode and this contact's rule. Short codes and the kill switch are always NEVER.

    standing=True is for scripts sending to a number on `auto_send_numbers`: the owner approved texts to that
    number ahead of time, so the global mode does not cap it. A contact rule still does.
    """
    if s.killed or is_short_code(number) or normalize(number) in s.sensitive_senders:
        return "NEVER"
    rule = contact_rule(con, number) or "APPROVAL_REQUIRED"
    if standing and normalize(number) in s.auto_send_numbers:
        return rule
    return min(s.mode, rule, key=RANK.__getitem__)


def set_rule(con: sqlite3.Connection, number: str, mode: str, note: str | None = None) -> None:
    """Only the person at the keyboard calls this (CLI). The MCP server has no tool for it."""
    mode = mode.upper()
    if mode not in RANK:
        raise ValueError(f"Unknown mode {mode}. Use one of {', '.join(ORDER)}.")
    n = normalize(number)
    con.execute("INSERT INTO contact_rules(number, mode, note, updated_at) VALUES (?, ?, ?, ?)"
                " ON CONFLICT(number) DO UPDATE SET mode = excluded.mode, note = excluded.note, updated_at = excluded.updated_at",
                (n, mode, note, db.now_ms()))
    con.commit()
    db.audit(con, "user", "set_rule", number=n, mode=mode)


def can_draft(con: sqlite3.Connection, s: Settings, number: str, standing: bool = False) -> Decision:
    if s.killed:
        return Decision(False, "The kill switch is on. Nothing can be drafted or sent.")
    m = effective_mode(con, s, number, standing)
    if RANK[m] < RANK["DRAFT_ONLY"]:
        return Decision(False, f"Drafts are not allowed for this number (mode {m}).")
    return Decision(True, m)


def _in_quiet_hours(s: Settings, now: datetime) -> bool:
    a, b = dtime.fromisoformat(s.quiet_start), dtime.fromisoformat(s.quiet_end)
    t = now.time()
    return (a <= t or t < b) if a > b else (a <= t < b)


def can_hand_off(con: sqlite3.Connection, s: Settings, draft: sqlite3.Row, now: datetime | None = None,
                 standing: bool = False) -> Decision:
    """Checks before an approved draft is opened on the phone. Every check must pass."""
    now = now or datetime.now()
    standing = standing and normalize(draft["to_number"]) in s.auto_send_numbers
    to = draft["to_number"]
    if s.killed:
        return Decision(False, "The kill switch is on.")
    if draft["status"] != "approved":
        return Decision(False, f"Draft is {draft['status']}, not approved.")
    m = effective_mode(con, s, to, standing)
    if RANK[m] < RANK["APPROVAL_REQUIRED"]:
        return Decision(False, f"Sending is not allowed for this number (mode {m}). Raise `mode` in config.toml first.")
    if s.test_mode and to not in s.test_numbers and not standing:
        return Decision(False, "Test mode is on and this number is not in test_numbers.")
    if _in_quiet_hours(s, now):
        return Decision(False, f"Quiet hours ({s.quiet_start}-{s.quiet_end}).")
    hour_ago = db.now_ms() - 3600_000
    sent = con.execute("SELECT COUNT(*) FROM drafts WHERE status = 'handed_off' AND handed_off_at >= ?", (hour_ago,)).fetchone()[0]
    if sent >= s.max_sends_per_hour:
        return Decision(False, f"Hourly limit reached ({s.max_sends_per_hour}).")
    day_ago = db.now_ms() - 24 * 3600_000
    sent_day = con.execute("SELECT COUNT(*) FROM drafts WHERE status = 'handed_off' AND handed_off_at >= ?", (day_ago,)).fetchone()[0]
    if sent_day >= s.max_sends_per_day:
        return Decision(False, f"Daily limit reached ({s.max_sends_per_day}).")
    last = con.execute("SELECT MAX(handed_off_at) FROM drafts WHERE status = 'handed_off' AND to_number = ?", (to,)).fetchone()[0]
    if last and db.now_ms() - last < s.contact_cooldown_minutes * 60_000:
        return Decision(False, f"Cooldown: wait {s.contact_cooldown_minutes} minutes between messages to one contact.")
    return Decision(True, "ok")
