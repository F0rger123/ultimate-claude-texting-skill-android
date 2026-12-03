"""Repository checks: the skill's format and links, and that no real-looking phone numbers slipped in."""

from __future__ import annotations

import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skill" / "android-texting"
TEXT = {".py", ".go", ".md", ".mjs", ".toml", ".txt", ".ps1", ".cmd", ".json", ".svg"}
# NANP numbers that are not the fictional 555-01xx range, with or without +1 and separators.
PHONE = re.compile(r"(?<![\d.])(?:\+?1[\s.-]?)?\(?([2-9]\d{2})\)?[\s.-]?(\d{3})[\s.-]?(\d{4})(?!\d)")


def tracked_files() -> list[Path]:
    try:
        out = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True,
                             text=True, check=True).stdout
        return [ROOT / f for f in out.splitlines() if f]
    except (OSError, subprocess.CalledProcessError):
        return [p for p in ROOT.rglob("*") if p.is_file() and ".git" not in p.parts]


class Skill(unittest.TestCase):
    def test_frontmatter(self):
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        m = re.match(r"---\nname: ([a-z0-9-]+)\ndescription: (.+?)\n---\n", text, re.S)
        self.assertIsNotNone(m, "SKILL.md needs name and description frontmatter")
        self.assertEqual(m.group(1), "android-texting")
        self.assertLess(len(m.group(2)), 1024)

    def test_links_resolve(self):
        for md in [SKILL / "SKILL.md", *SKILL.glob("reference/*.md"), ROOT / "README.md", ROOT / "AGENTS.md"]:
            for link in re.findall(r"\]\(([^)#]+?)\)", md.read_text(encoding="utf-8")):
                if link.startswith("http"):
                    continue
                self.assertTrue((md.parent / link).exists(), f"{md.name}: broken link {link}")


class Privacy(unittest.TestCase):
    def test_only_fictional_phone_numbers(self):
        bad = []
        for f in tracked_files():
            if f.suffix.lower() not in TEXT or f.name in ("go.sum", "LICENSE"):
                continue
            for m in PHONE.finditer(f.read_text(encoding="utf-8", errors="ignore")):
                if m.group(2) != "555" and not m.group(0).startswith(("2026", "2025")):
                    bad.append(f"{f.relative_to(ROOT)}: {m.group(0)}")
        self.assertEqual(bad, [], "real-looking phone numbers found")

    def test_no_secret_files(self):
        names = {f.name for f in tracked_files()}
        for forbidden in ("session.bin", "cookies.json", "config.toml", "relays.toml", ".env", "messages.db"):
            self.assertNotIn(forbidden, names)


if __name__ == "__main__":
    unittest.main()
