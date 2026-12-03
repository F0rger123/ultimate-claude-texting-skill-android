"""Send one reminder text to your own number (owner_number in config.toml), and only that number.

    python scripts/remind_self.py "reminder text"

owner_number must also be on auto_send_numbers. A scheduled Claude Code task can run this each morning;
see skill/android-texting/reference/reminders.md.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from textassist import autosend, config  # noqa: E402

if __name__ == "__main__":
    s = config.load()
    if not s.owner_number:
        print("not sent: set owner_number in config.toml first")
        raise SystemExit(1)
    ok, detail = autosend.send(s.owner_number, " ".join(sys.argv[1:]), "Reminder to my own number", settings=s)
    print(("sent: " if ok else "not sent: ") + detail)
    raise SystemExit(0 if ok else 1)
