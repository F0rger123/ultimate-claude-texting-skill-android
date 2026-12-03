"""Hide secrets before any AI model sees a message.

Login codes, passwords and recovery codes are replaced with placeholders. Texts from short codes and from
senders on the sensitive list are hidden entirely. This runs on every message the MCP server returns.
"""

from __future__ import annotations

import re

from .phone import is_short_code

# A code-ish word near a 4-8 digit number, in either order.
_CODE_WORDS = r"(?:code|otp|passcode|pin|verification|verify|one[- ]time|2fa|security|login|sign[- ]in|confirm)"
_OTP_AFTER = re.compile(rf"(?i)({_CODE_WORDS}[^\d\n]{{0,40}}?)(\b\d{{4,8}}\b|\b\d{{3}}[- ]\d{{3}}\b)")
_OTP_BEFORE = re.compile(rf"(?i)(\b\d{{4,8}}\b|\b\d{{3}}[- ]\d{{3}}\b)(\s*(?:is|=|:)?\s*(?:your|the)?\s*{_CODE_WORDS})")
_G_CODE = re.compile(r"\bG-\d{6}\b")
_PASSWORD = re.compile(r"(?i)\b(password|passwd|pwd|pw|passcode|passphrase|recovery code|backup code|seed phrase|login)"
                       r"([^\n]{0,40}?(?:\bis\b|=|:|-)\s*)(\S+)")
# A password-looking line right after the word, e.g. "password\nHunter2!" or "new password Hunter2!".
_PASSWORD_NEXT = re.compile(r"(?i)\b(password|passwd|pwd|passcode)(\s*\n\s*|\s+)(?=\S*\d)(?=\S*[A-Za-z])(\S{6,})")
_CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")

SECRET = "[hidden: possible secret]"
CODE = "[hidden: login code]"


def redact_text(text: str | None) -> str:
    if not text:
        return ""
    t = _G_CODE.sub(CODE, text)
    t = _OTP_AFTER.sub(lambda m: m.group(1) + CODE, t)
    t = _OTP_BEFORE.sub(lambda m: CODE + m.group(2), t)
    t = _PASSWORD.sub(lambda m: m.group(1) + m.group(2) + SECRET, t)
    t = _PASSWORD_NEXT.sub(lambda m: m.group(1) + m.group(2) + SECRET, t)
    t = _SSN.sub(SECRET, t)
    t = _CARD.sub(lambda m: SECRET if len(re.sub(r"\D", "", m.group(0))) >= 13 else m.group(0), t)
    return t


def hide_sender(address: str, sensitive_senders: set[str]) -> bool:
    """True when every message from this sender should be hidden from the AI."""
    return is_short_code(address) or address in sensitive_senders


def contains_secret(text: str | None) -> bool:
    return redact_text(text) != (text or "")
