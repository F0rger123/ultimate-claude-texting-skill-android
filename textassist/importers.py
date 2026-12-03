"""Bring existing message history and contacts into the local database.

Supported sources:
- SMS Import / Export (github.com/tmo1/sms-ie): messages-*.zip or messages.ndjson, contacts-*.json.
- `adb shell content query` output for the SMS table (needs the phone on USB and your OK; see phone_check.py).

RCS note: Google Messages stores copies of RCS chats as MMS rows. On Android 17, encrypted RCS rows are
"restricted" and only appear after the one-time adb grant described in docs/PHONE_SETUP.md. RCS copies cannot be
told apart from real MMS reliably, so they are stored with kind = 'mms'.
"""

from __future__ import annotations

import io
import json
import re
import sqlite3
import zipfile
from pathlib import Path
from typing import Iterable, Iterator

from . import db
from .phone import normalize

SMS_INBOX, SMS_SENT, SMS_OUTBOX, SMS_QUEUED = 1, 2, 4, 6
MMS_INBOX, MMS_SENT = 1, 2


def _ndjson_lines(path: Path) -> Iterator[dict]:
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as z:
            name = next((n for n in z.namelist() if n.endswith("messages.ndjson")), None)
            if not name:
                raise ValueError("No messages.ndjson inside the ZIP. Is this an SMS Import / Export messages export?")
            with z.open(name) as f:
                yield from _parse_lines(io.TextIOWrapper(f, encoding="utf-8"))
    else:
        with path.open(encoding="utf-8") as f:
            yield from _parse_lines(f)


def _parse_lines(lines: Iterable[str]) -> Iterator[dict]:
    for line in lines:
        line = line.strip()
        if line:
            yield json.loads(line)


def _int(v, default: int = 0) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _mms_text(rec: dict) -> tuple[str, bool]:
    texts, media = [], False
    for part in rec.get("__parts", []) or []:
        ct = str(part.get("ct", ""))
        if ct == "text/plain" and part.get("text"):
            texts.append(str(part["text"]))
        elif ct and ct != "application/smil":
            media = True
    return "\n".join(texts), media


def _my_numbers(records: list[dict]) -> set[str]:
    """Your own number(s): the sender of MMS you sent."""
    mine = set()
    for r in records:
        if "__parts" in r and _int(r.get("msg_box")) == MMS_SENT:
            a = (r.get("__sender_address") or {}).get("address")
            if a and a != "insert-address-token":
                mine.add(normalize(a))
    return mine


def import_smsie_messages(con: sqlite3.Connection, path: Path, extra_my_numbers: Iterable[str] = ()) -> dict:
    records = list(_ndjson_lines(path))
    mine = _my_numbers(records) | {normalize(n) for n in extra_my_numbers}
    added = skipped = 0
    for r in records:
        if "__parts" in r or "msg_box" in r:
            box = _int(r.get("msg_box"))
            if box not in (MMS_INBOX, MMS_SENT):
                skipped += 1
                continue
            sender = normalize((r.get("__sender_address") or {}).get("address"))
            recips = [normalize(a.get("address")) for a in r.get("__recipient_addresses", []) or []]
            others = [n for n in [sender, *recips] if n and n not in mine and n != "insert-address-token"]
            if not others:
                skipped += 1
                continue
            direction = "out" if box == MMS_SENT else "in"
            address = others[0] if direction == "out" else (sender if sender not in mine else others[0])
            body, media = _mms_text(r)
            ts = _int(r.get("date")) * 1000  # MMS dates are seconds
            key = f"mms:{ts}:{box}:{r.get('m_id') or r.get('ct_l') or ''}"
            ok = db.insert_message(con, source="smsie", dedupe_key=key, participants=others, address=address,
                                   direction=direction, ts=ts, body=body, kind="mms", has_media=media)
        else:
            t = _int(r.get("type"))
            if t not in (SMS_INBOX, SMS_SENT):
                skipped += 1
                continue
            address = normalize(r.get("address"))
            if not address:
                skipped += 1
                continue
            ts = _int(r.get("date"))
            body = str(r.get("body") or "")
            key = f"sms:{address}:{t}:{ts}:{db.body_hash(address, body)[:16]}"
            ok = db.insert_message(con, source="smsie", dedupe_key=key, participants=[address], address=address,
                                   direction="out" if t == SMS_SENT else "in", ts=ts, body=body)
        added += ok
        skipped += not ok
    con.commit()
    db.audit(con, "user", "import_messages", source="smsie", file=path.name, added=added, skipped=skipped)
    return {"added": added, "skipped": skipped, "my_numbers": sorted(mine)}


PHONE_MIME = "vnd.android.cursor.item/phone_v2"
NICK_MIME = "vnd.android.cursor.item/nickname"
PHONE_LABELS = {"1": "home", "2": "mobile", "3": "work", "17": "work mobile"}


def import_smsie_contacts(con: sqlite3.Connection, path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    count = numbers = 0
    for c in data:
        name = c.get("display_name") or c.get("display_name_primary")
        if not name:
            continue
        nums, nick = [], None
        for raw in c.get("raw_contacts", []) or []:
            for d in raw.get("contacts_data", []) or []:
                if d.get("mimetype") == PHONE_MIME and d.get("data1"):
                    nums.append((normalize(d["data1"]), PHONE_LABELS.get(str(d.get("data2")), None)))
                elif d.get("mimetype") == NICK_MIME and d.get("data1"):
                    nick = d["data1"]
        db.upsert_contact(con, name=name, numbers=nums, nickname=nick,
                          source_key=f"android:{c.get('lookup') or c.get('_id')}")
        count += 1
        numbers += len(nums)
    con.commit()
    db.audit(con, "user", "import_contacts", source="smsie", file=path.name, contacts=count, numbers=numbers)
    return {"contacts": count, "numbers": numbers}


# --- adb `content query` output -------------------------------------------------------------------------------

ADB_SMS_PROJECTION = ["_id", "address", "date", "type", "body"]  # body last: it may contain ", x=" itself


def parse_content_query(text: str, projection: list[str]) -> list[dict]:
    """Parse `adb shell content query` rows ("Row: 0 _id=1, address=..., body=...").

    The columns must come out in projection order with free text last, so commas inside the last value are safe.
    """
    rows: list[dict] = []
    current: str | None = None
    lines: list[str] = []
    for line in text.splitlines():
        if re.match(r"^Row: \d+ ", line):
            if current is not None:
                lines.append(current)
            current = re.sub(r"^Row: \d+ ", "", line)
        elif current is not None:
            current += "\n" + line  # a body with a line break
    if current is not None:
        lines.append(current)
    for raw in lines:
        row, rest = {}, raw
        for i, col in enumerate(projection):
            prefix = f"{col}="
            if not rest.startswith(prefix):
                break
            rest = rest[len(prefix):]
            if i + 1 < len(projection):
                sep = f", {projection[i + 1]}="
                cut = rest.find(sep)
                if cut < 0:
                    break
                row[col], rest = rest[:cut], rest[cut + 2:]
            else:
                row[col] = rest
        if len(row) == len(projection):
            rows.append({k: (None if v == "NULL" else v) for k, v in row.items()})
    return rows


def import_adb_sms(con: sqlite3.Connection, text: str) -> dict:
    added = skipped = 0
    for r in parse_content_query(text, ADB_SMS_PROJECTION):
        t = _int(r.get("type"))
        address = normalize(r.get("address"))
        if t not in (SMS_INBOX, SMS_SENT) or not address:
            skipped += 1
            continue
        ts, body = _int(r.get("date")), r.get("body") or ""
        key = f"sms:{address}:{t}:{ts}:{db.body_hash(address, body)[:16]}"
        ok = db.insert_message(con, source="adb", dedupe_key=key, participants=[address], address=address,
                               direction="out" if t == SMS_SENT else "in", ts=ts, body=body)
        added += ok
        skipped += not ok
    con.commit()
    db.audit(con, "user", "import_messages", source="adb", added=added, skipped=skipped)
    return {"added": added, "skipped": skipped}
