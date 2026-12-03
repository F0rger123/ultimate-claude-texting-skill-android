"""Separate profiles per business, and notes on each person.

The owner creates businesses and says which contacts belong to which (CLI only). The AI can read a
contact's profile and add notes about what it learned (what they want, what was promised), but it can
never change a business, a rule or a mode.
"""

from __future__ import annotations

import sqlite3

from . import db
from .phone import normalize, pretty
from .redact import contains_secret

ROLES = ("lead", "customer", "client", "supplier", "partner", "friend", "family", "contact")
MAX_NOTE = 500


class ProfileError(Exception):
    pass


def set_business(con: sqlite3.Connection, key: str, name: str | None = None, tone: str | None = None,
                 notes: str | None = None) -> None:
    key = key.strip().lower()
    row = con.execute("SELECT * FROM businesses WHERE key = ?", (key,)).fetchone()
    if not row and not name:
        raise ProfileError(f"No business {key}. Give it a name to create it.")
    con.execute(
        "INSERT INTO businesses(key, name, tone, notes, updated_at) VALUES (?, ?, ?, ?, ?)"
        " ON CONFLICT(key) DO UPDATE SET name = excluded.name, tone = excluded.tone, notes = excluded.notes,"
        " updated_at = excluded.updated_at",
        (key, name or row["name"], tone if tone is not None else (row["tone"] if row else ""),
         notes if notes is not None else (row["notes"] if row else ""), db.now_ms()))
    con.commit()
    db.audit(con, "user", "set_business", key=key)


def businesses(con: sqlite3.Connection) -> list[dict]:
    rows = con.execute("SELECT b.*, (SELECT COUNT(*) FROM contact_business cb WHERE cb.business_key = b.key) AS contacts"
                       " FROM businesses b ORDER BY b.key").fetchall()
    return [dict(r) for r in rows]


def assign(con: sqlite3.Connection, number: str, key: str, role: str = "contact") -> None:
    role = role.lower()
    if role not in ROLES:
        raise ProfileError(f"Role must be one of {', '.join(ROLES)}.")
    if not con.execute("SELECT 1 FROM businesses WHERE key = ?", (key,)).fetchone():
        raise ProfileError(f"No business {key}. Create it first.")
    n = normalize(number)
    con.execute("INSERT INTO contact_business(number, business_key, role) VALUES (?, ?, ?)"
                " ON CONFLICT(number, business_key) DO UPDATE SET role = excluded.role", (n, key, role))
    con.commit()
    db.audit(con, "user", "assign_business", number=n, business=key, role=role)


def add_note(con: sqlite3.Connection, number: str, note: str, actor: str = "ai") -> dict:
    note = (note or "").strip()
    if not note:
        raise ProfileError("Empty note.")
    if len(note) > MAX_NOTE:
        raise ProfileError(f"Notes are at most {MAX_NOTE} characters.")
    if contains_secret(note):
        raise ProfileError("Notes cannot hold passwords, codes or other secrets.")
    n = normalize(number)
    nid = con.execute("INSERT INTO contact_notes(number, note, created_by, created_at) VALUES (?, ?, ?, ?)",
                      (n, note, actor, db.now_ms())).lastrowid
    con.commit()
    db.audit(con, actor, "contact_note", number=n, note_id=nid)
    return {"id": nid, "number": pretty(n)}


def context(con: sqlite3.Connection, number: str) -> dict:
    """Everything the AI should know before replying to this number: which business, tone, and notes."""
    n = normalize(number)
    biz = [dict(r) for r in con.execute(
        "SELECT b.key, b.name, b.tone, b.notes, cb.role FROM contact_business cb JOIN businesses b ON b.key = cb.business_key"
        " WHERE cb.number = ?", (n,))]
    notes = [{"note": r["note"], "by": r["created_by"], "when": r["created_at"]} for r in con.execute(
        "SELECT note, created_by, created_at FROM contact_notes WHERE number = ? ORDER BY created_at DESC LIMIT 30", (n,))]
    return {"number": pretty(n), "businesses": biz, "notes": notes,
            "unassigned": not biz}
