"""Settings and the kill switch.

Everything lives in one data folder outside the code (default %LOCALAPPDATA%\\ClaudeAndroidTexting, or
TEXTASSIST_HOME). Nothing in this folder is ever committed to Git.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .phone import normalize

DEFAULT_CONFIG = """\
# Ultimate Claude Texting Skill settings. Edit by hand; the AI cannot change this file.

# Global mode, the ceiling for every contact:
#   READ_ONLY          search, read, summarize. No drafts, no sending.
#   DRAFT_ONLY         the AI may write drafts. Nothing is sent.
#   APPROVAL_REQUIRED  drafts can be sent after you approve each one by hand.
mode = "READ_ONLY"

# Test mode: approved drafts may only go to these numbers.
test_mode = true
test_numbers = []

# Senders whose texts are always hidden from the AI (banks, 2FA, anything private). Short codes are
# always hidden.
sensitive_senders = []

# Quiet hours (24h clock, local time). Nothing is handed to the phone for sending in this window.
quiet_start = "21:00"
quiet_end = "08:00"

# At most this many sends per hour and per day, and per contact at most one every this many minutes.
max_sends_per_hour = 10
max_sends_per_day = 40
contact_cooldown_minutes = 2

# Your own number, for reminder texts to yourself (scripts/remind_self.py).
owner_number = ""

# Standing approvals: numbers that scripts may text without a typed yes for each text (your own number for
# reminders, people who use a relay watcher). Only add a number after you said yes to it in your own words.
# Every other guard still applies to these numbers: kill switch, contact rules, quiet hours, caps,
# cooldown and the secret filter.
auto_send_numbers = []
"""

MODES = ("READ_ONLY", "DRAFT_ONLY", "APPROVAL_REQUIRED", "LIMITED_AUTO_REPLY")


def home() -> Path:
    env = os.environ.get("TEXTASSIST_HOME")
    if env:
        return Path(env)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / "ClaudeAndroidTexting"


@dataclass
class Settings:
    mode: str = "READ_ONLY"
    test_mode: bool = True
    test_numbers: set[str] = field(default_factory=set)
    sensitive_senders: set[str] = field(default_factory=set)
    quiet_start: str = "21:00"
    quiet_end: str = "08:00"
    max_sends_per_hour: int = 10
    max_sends_per_day: int = 40
    contact_cooldown_minutes: int = 2
    owner_number: str = ""
    auto_send_numbers: set[str] = field(default_factory=set)
    root: Path = field(default_factory=home)

    @property
    def db_path(self) -> Path:
        return self.root / "messages.db"

    @property
    def kill_file(self) -> Path:
        return self.root / "KILL_SWITCH"

    @property
    def killed(self) -> bool:
        return self.kill_file.exists()


def ensure_home(root: Path | None = None) -> Path:
    r = root or home()
    r.mkdir(parents=True, exist_ok=True)
    cfg = r / "config.toml"
    if not cfg.exists():
        cfg.write_text(DEFAULT_CONFIG, encoding="utf-8")
    return r


def load(root: Path | None = None) -> Settings:
    r = ensure_home(root)
    data = tomllib.loads((r / "config.toml").read_text(encoding="utf-8"))
    mode = str(data.get("mode", "READ_ONLY")).upper()
    if mode not in MODES:
        mode = "READ_ONLY"
    # LIMITED_AUTO_REPLY is never a global mode. It is only allowed per contact, and auto sending is not
    # built in this version, so a global setting falls back to the safest send mode.
    if mode == "LIMITED_AUTO_REPLY":
        mode = "APPROVAL_REQUIRED"
    return Settings(
        mode=mode,
        test_mode=bool(data.get("test_mode", True)),
        test_numbers={normalize(n) for n in data.get("test_numbers", [])},
        sensitive_senders={normalize(n) for n in data.get("sensitive_senders", [])},
        quiet_start=str(data.get("quiet_start", "21:00")),
        quiet_end=str(data.get("quiet_end", "08:00")),
        max_sends_per_hour=int(data.get("max_sends_per_hour", 10)),
        max_sends_per_day=int(data.get("max_sends_per_day", 40)),
        contact_cooldown_minutes=int(data.get("contact_cooldown_minutes", 2)),
        owner_number=normalize(str(data.get("owner_number", ""))) if data.get("owner_number") else "",
        auto_send_numbers={normalize(n) for n in data.get("auto_send_numbers", [])},
        root=r,
    )


def set_kill(settings: Settings, on: bool) -> None:
    if on:
        settings.kill_file.write_text("Everything is off. Delete this file or run `textassist kill off`.\n", encoding="utf-8")
    elif settings.kill_file.exists():
        settings.kill_file.unlink()
