"""Find texts that look like they contain a login, for the owner to save in a password manager or CRM vault.

This runs only from the CLI and prints only to the owner's own terminal. It is never exposed through the MCP
server, so the AI never sees the passwords it finds.
"""

from __future__ import annotations

import re
import sqlite3

from .store import fmt_ts

_HINT = re.compile(r"(?i)\b(password|passwd|pwd|pw|passcode|login|log in|username|user name|sign ?in|credentials?)\b")
_SERVICES = {
    "Instagram": r"insta(gram)?|\big\b", "Facebook": r"facebook|\bfb\b|meta business", "TikTok": r"tik ?tok",
    "Google / Gmail": r"gmail|google|g ?suite|workspace", "Email": r"e-?mail|outlook|yahoo|icloud",
    "Website / hosting": r"wordpress|wix|squarespace|godaddy|hostinger|bluehost|domain|cpanel|cloudflare|shopify",
    "Google Business Profile": r"business profile|\bgbp\b|google my business", "Apple": r"apple id|icloud",
    "Bank / payments": r"bank|paypal|venmo|stripe|square|zelle|cash ?app", "Jobber": r"jobber",
    "Wi-Fi": r"wi-?fi|wifi|network",
}


def guess_service(text: str) -> str:
    hits = [name for name, pat in _SERVICES.items() if re.search(pat, text, re.I)]
    return ", ".join(hits) or "Unknown"


def find(con: sqlite3.Connection, contact_numbers: list[str] | None = None, limit: int = 200) -> list[dict]:
    sql = "SELECT * FROM messages WHERE body != ''"
    args: list = []
    if contact_numbers:
        sql += f" AND address IN ({','.join('?' * len(contact_numbers))})"
        args += contact_numbers
    out = []
    names = {r[0]: r[1] for r in con.execute("SELECT n.number, c.name FROM contact_numbers n JOIN contacts c ON c.id = n.contact_id")}
    for r in con.execute(sql + " ORDER BY ts DESC", args):
        body = r["body"]
        if not _HINT.search(body):
            continue
        # A login usually has a word after "password"/"login" that mixes letters and digits or symbols.
        if not re.search(r"(?i)(password|passwd|pwd|pw|passcode|login|username|user name)\W{0,6}\S*[\d@#$%!&*]", body) \
                and not re.search(r"\S+@\S+\.\w+", body):
            continue
        out.append({"when": fmt_ts(r["ts"]), "who": names.get(r["address"], r["address"]),
                    "direction": "you sent" if r["direction"] == "out" else "they sent",
                    "service": guess_service(body), "text": body})
        if len(out) >= limit:
            break
    return out
