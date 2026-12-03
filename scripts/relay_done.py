"""Text the person behind a relay that their request is done (or answer their question).

The project's Claude Code chat runs this when it finishes:

    python scripts/relay_done.py <relay name> "one plain sentence of what changed"
    python scripts/relay_done.py <relay name> --answer "plain answer to their question"

Uses the done / answer text from relays.toml. If the texting rules make it wait (quiet hours, cooldown),
the text is queued and relay_watch.py sends it as soon as it is allowed.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from textassist import autosend, config, relay  # noqa: E402


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print('usage: relay_done.py NAME "what changed"   or   relay_done.py NAME --answer "the answer"', file=sys.stderr)
        return 2
    name, rest = argv[0], argv[1:]
    answer = rest[0] == "--answer"
    summary = " ".join(rest[1:] if answer else rest)
    s = config.load()
    r = relay.get(relay.load(s.root / "relays.toml"), name)
    body = relay.done_text(r, summary, answer)
    if len(body) > autosend.MAX_CHARS:
        print(f"too long ({len(body)} characters); keep it under {autosend.MAX_CHARS} or send two", file=sys.stderr)
        return 2
    ok, detail = autosend.send(r.number, body, f"relay {name}: done")
    if ok:
        print(f"texted {r.person}: {body}")
        return 0
    relay.queue_later(r.folder(s.root / "live"), body)
    print(f"queued, sends when the rules allow ({detail[:160]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
