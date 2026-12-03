"""Phone number handling. Numbers are compared in one normal form so a text and a contact match."""

from __future__ import annotations

import re

_DIGITS = re.compile(r"\d")


def normalize(raw: str | None, default_country: str = "1") -> str:
    """Return a comparable form of a phone number.

    US/Canada numbers become +1XXXXXXXXXX. Short codes (3 to 8 digits, like bank alerts) stay as bare
    digits. Email addresses (RCS or MMS sometimes use them) and other non-numbers are lowercased as is.
    """
    if not raw:
        return ""
    s = raw.strip()
    if "@" in s:
        return s.lower()
    digits = "".join(_DIGITS.findall(s))
    if not digits:
        return s.lower()
    if s.startswith("+"):
        return "+" + digits
    if len(digits) <= 8:
        return digits
    if len(digits) == 10 and default_country == "1":
        return "+1" + digits
    if len(digits) == 11 and digits.startswith("1") and default_country == "1":
        return "+" + digits
    return "+" + digits


def is_short_code(number: str) -> bool:
    """Short codes are automated senders (banks, 2FA, deliveries). They are never replied to."""
    n = normalize(number)
    return n.isdigit() and 3 <= len(n) <= 8


def pretty(number: str) -> str:
    n = normalize(number)
    if n.startswith("+1") and len(n) == 12:
        return f"({n[2:5]}) {n[5:8]}-{n[8:]}"
    return n
