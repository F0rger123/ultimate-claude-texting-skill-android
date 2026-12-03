"""Your texting style, learned only from messages you sent.

The profile keeps counts and short common phrases, never whole messages, and never anything from other
people's texts.
"""

from __future__ import annotations

import re
import sqlite3
import statistics
from collections import Counter

from .redact import contains_secret

_EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")
_WORD = re.compile(r"[a-z']+")
_GREETINGS = {"hey", "hi", "hello", "yo", "morning", "good", "thanks", "thank", "ok", "okay", "yes", "yeah", "yep", "sure", "sounds"}


def profile(con: sqlite3.Connection, category: str | None = None, min_messages: int = 20) -> dict:
    sql = ("SELECT m.body FROM messages m LEFT JOIN contact_numbers n ON n.number = m.address"
           " LEFT JOIN contacts c ON c.id = n.contact_id WHERE m.direction = 'out' AND m.body != ''")
    args: tuple = ()
    if category:
        sql += " AND c.category = ?"
        args = (category,)
    bodies = [r[0] for r in con.execute(sql + " ORDER BY m.ts DESC LIMIT 5000", args) if not contains_secret(r[0])]
    if len(bodies) < min_messages:
        return {"messages_used": len(bodies), "note": f"Need at least {min_messages} sent messages for a profile."}
    lengths = [len(b) for b in bodies]
    words = [_WORD.findall(b.lower()) for b in bodies]
    openers = Counter(w[0] for w in words if w and w[0] in _GREETINGS)
    phrases = Counter(" ".join(w[i:i + 2]) for w in words for i in range(len(w) - 1))
    common = [p for p, n in phrases.most_common(40) if n >= 3][:15]
    endings = Counter("question" if b.rstrip().endswith("?") else "!" if b.rstrip().endswith("!")
                      else "period" if b.rstrip().endswith(".") else "none" for b in bodies)
    return {
        "messages_used": len(bodies),
        "category": category or "all",
        "median_length_chars": int(statistics.median(lengths)),
        "short_messages_pct": round(100 * sum(n <= 40 for n in lengths) / len(lengths)),
        "starts_lowercase_pct": round(100 * sum(b[:1].islower() for b in bodies) / len(bodies)),
        "uses_emoji_pct": round(100 * sum(bool(_EMOJI.search(b)) for b in bodies) / len(bodies)),
        "common_openers": [w for w, _ in openers.most_common(6)],
        "common_phrases": common,
        "endings_pct": {k: round(100 * v / len(bodies)) for k, v in endings.most_common()},
    }
