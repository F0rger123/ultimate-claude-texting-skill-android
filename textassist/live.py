"""The Python side of the live link. textlink.exe and this code only swap small JSON files in the data
folder's `live` directory; textlink never opens messages.db (see connector/store.go for why)."""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

from . import db
from .config import Settings


def live_dir(s: Settings) -> Path:
    d = s.root / "live"
    for sub in ("inbox", "outbox", "sending", "results"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    return d


def _write_atomic(path: Path, data: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, path)


def ingest(con: sqlite3.Connection, s: Settings) -> dict:
    """File new texts, events and send results from textlink into the database. Safe to call often."""
    d = live_dir(s)
    added = events = results = contacts = 0
    batch: list[Path] = []

    def flush() -> None:
        con.commit()
        for done in batch:
            done.unlink(missing_ok=True)
        batch.clear()

    for f in sorted((d / "inbox").glob("*.json")):
        try:
            item = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        kind = item.get("type")
        if kind == "message":
            if _add_message(con, item):
                added += 1
        elif kind == "contact":
            if item.get("number") and item.get("name"):
                db.upsert_contact(con, name=item["name"], numbers=[(item["number"], None)],
                                  source_key="gm:" + str(item.get("id") or item["number"]))
                contacts += 1
        elif kind == "audit":
            con.execute("INSERT INTO audit(ts, actor, action, detail) VALUES (?, 'system', ?, ?)",
                        (db.now_ms(), str(item.get("action", "live_event")), json.dumps(item.get("detail") or {}, sort_keys=True)))
            events += 1
        batch.append(f)
        if len(batch) >= 500:
            flush()
    flush()
    for f in sorted((d / "results").glob("*.json")):
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        con.execute("UPDATE outbox SET status = ?, error = ?, sent_at = ? WHERE id = ?",
                    ("sent" if r.get("ok") else "failed", r.get("error"), r.get("at") if r.get("ok") else None, r.get("id")))
        con.commit()
        f.unlink(missing_ok=True)
        results += 1
    newest = con.execute("SELECT MAX(ts) FROM messages").fetchone()[0]
    if newest:
        (d / "after.txt").write_text(str(newest), encoding="utf-8")
    return {"added": added, "contacts": contacts, "events": events, "results": results}


def my_numbers(con: sqlite3.Connection) -> set[str]:
    row = con.execute("SELECT value FROM meta WHERE key = 'my_numbers'").fetchone()
    return set(json.loads(row["value"])) if row else set()


def _add_message(con: sqlite3.Connection, m: dict) -> bool:
    mine = my_numbers(con)
    raw = [n for n in (m.get("thread_key") or "").split(",") if n]
    parts = [n for n in raw if n not in mine]
    # Note-to-self: every participant is one of my numbers. Keep it as its own thread instead of dropping it.
    if not parts and raw:
        parts = [n for n in raw if n.startswith("+")][:1] or raw[:1]
    tk, direction, body, ts = db.thread_key(parts), m.get("direction"), m.get("body") or "", int(m.get("ts") or 0)
    if direction not in ("in", "out") or not tk or not ts:
        return False
    address = m.get("address") or ""
    if not address or (address in mine and address not in parts):
        address = parts[0]
    m = {**m, "address": address}
    # Already there from a phone export (same thread, direction and words within a few seconds)?
    dup = con.execute("SELECT 1 FROM messages WHERE thread_key = ? AND direction = ? AND body = ? AND ABS(ts - ?) < 5000",
                      (tk, direction, body, ts)).fetchone()
    if dup:
        return False
    cur = con.execute(
        "INSERT OR IGNORE INTO messages(source, dedupe_key, thread_key, address, direction, ts, body, kind, has_media)"
        " VALUES ('live', ?, ?, ?, ?, ?, ?, ?, ?)",
        ("gm:" + str(m.get("id")), tk, m["address"], direction, ts, body,
         m.get("kind") or "sms", int(bool(m.get("has_media")))))
    return cur.rowcount == 1


def queue_send(con: sqlite3.Connection, s: Settings, draft_id: int | None, to: str, body: str) -> int:
    """Record the send and hand it to textlink. Only call after every policy check passed."""
    oid = con.execute("INSERT INTO outbox(draft_id, to_number, body, created_at) VALUES (?, ?, ?, ?)",
                      (draft_id, to, body, db.now_ms())).lastrowid
    con.commit()
    _write_atomic(live_dir(s) / "outbox" / f"{oid:08d}.json", {"id": oid, "draft_id": draft_id, "to": to, "body": body})
    return oid


def state(s: Settings) -> dict:
    try:
        return json.loads((live_dir(s) / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
