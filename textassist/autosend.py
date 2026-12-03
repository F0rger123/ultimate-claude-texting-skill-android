"""Texts that scripts send without a typed yes for each one: reminders to yourself and relay-watcher replies.

Only numbers on `auto_send_numbers` in config.toml qualify, and the owner adds them by hand. The global
mode does not cap these numbers (that is the point of a standing approval), but everything else still
applies: kill switch, contact rules (set a number to NEVER to stop it), quiet hours, hourly and daily caps,
per-contact cooldown, length limit and the secret filter. The AI's MCP tools cannot reach this module.
"""

from __future__ import annotations

from datetime import datetime

from . import config, db, drafts
from .phone import normalize

MAX_CHARS = 600


def send(number: str, body: str, reason: str, settings: config.Settings | None = None, con=None,
         runner=None, now: datetime | None = None) -> tuple[bool, str]:
    """Queue, approve and send one text. Returns (sent, detail). Never raises for an ordinary refusal."""
    s = settings or config.load()
    n = normalize(number)
    if n not in s.auto_send_numbers:
        return False, f"{n or number} is not on auto_send_numbers in config.toml"
    body = (body or "").strip()
    if not body:
        return False, "empty text"
    if len(body) > MAX_CHARS:
        return False, f"text is {len(body)} characters; split it (max {MAX_CHARS})"
    con = con or db.connect(s.db_path)
    try:
        r = drafts.queue(con, s, n, body, reason, actor="standing", standing=True)
        did = r["id"]
        if drafts.get(con, did)["status"] == "pending":
            drafts.decide(con, did, approve=True)
        res = drafts.hand_off(con, s, did, execute=True, standing=True, runner=runner, now=now)
    except drafts.DraftError as e:
        return False, str(e)
    if res.get("ok"):
        return True, f"draft {did} sent" + (" (live link)" if res.get("live") else "")
    return False, str(res.get("error") or res)
