"""Make the README screenshots from real command output on made-up demo data.

    python tools/make_screenshots.py

Runs the real `textassist` commands against `textassist demo` data in a throwaway folder and draws the
terminal output into assets/screenshots/*.png. The only change to the output: the throwaway folder's path
is shown as the default data folder. Needs Pillow.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "screenshots"
INK, PANEL, TEXT, DIM = "#0E1324", "#151B31", "#E9EDFF", "#8A93B8"
MINT, LAVENDER, AMBER, CORAL = "#3DDC97", "#B8A6FF", "#FFC164", "#FF7A7A"
FONT = "C:/Windows/Fonts/consola.ttf"
FONT_B = "C:/Windows/Fonts/consolab.ttf"


def run(home: Path, *args: str, stdin: str | None = None) -> str:
    env = {**os.environ, "TEXTASSIST_HOME": str(home), "PYTHONIOENCODING": "utf-8"}
    p = subprocess.run([sys.executable, *args], cwd=ROOT, env=env, capture_output=True, text=True,
                       encoding="utf-8", input=stdin)
    out = (p.stdout + p.stderr).rstrip()
    shown = r"%LOCALAPPDATA%\ClaudeAndroidTexting"
    return out.replace(str(home).replace("\\", "\\\\"), shown.replace("\\", "\\\\")).replace(str(home), shown)


def color_for(line: str) -> str:
    s = line.strip()
    if s.startswith(">"):
        return MINT
    if s.startswith(("Refused", "not sent", "Not ")) or "Kill switch ON" in s:
        return CORAL
    if s.startswith(("#", "- ")) or s.startswith('"text"') or s.startswith('"from"'):
        return LAVENDER
    if s.startswith(("sent:", "Draft", "Queued", "Dry run", "Test sends")):
        return AMBER
    return TEXT


def render(name: str, title: str, blocks: list[tuple[str, str]], width: int = 1100) -> None:
    font, bold = ImageFont.truetype(FONT, 19), ImageFont.truetype(FONT_B, 19)
    lines: list[str] = []
    for cmd, out in blocks:
        lines.append("> " + cmd)
        for ln in out.splitlines():
            while len(ln) > 92:
                lines.append(ln[:92])
                ln = "    " + ln[92:]
            lines.append(ln)
        lines.append("")
    lh, pad, top = 27, 34, 70
    h = top + pad + lh * len(lines) + 10
    img = Image.new("RGB", (width, h), INK)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((14, 14, width - 14, h - 14), radius=22, fill=PANEL)
    for i, c in enumerate((CORAL, AMBER, MINT)):
        d.ellipse((40 + i * 26, 36, 54 + i * 26, 50), fill=c)
    d.text((130, 32), title, font=bold, fill=DIM)
    y = top + 14
    for ln in lines:
        d.text((pad + 8, y), ln, font=bold if ln.startswith(">") else font, fill=color_for(ln))
        y += lh
    OUT.mkdir(parents=True, exist_ok=True)
    img.save(OUT / f"{name}.png", optimize=True)
    print("wrote", OUT / f"{name}.png")


def set_config(home: Path, **kw) -> None:
    cfg = home / "config.toml"
    lines = cfg.read_text(encoding="utf-8").splitlines()
    for k, v in kw.items():
        lines = [f"{k} = {json.dumps(v)}" if ln.startswith(f"{k} ") else ln for ln in lines]
    cfg.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    with tempfile.TemporaryDirectory() as t:
        home = Path(t)
        cli = ("-m", "textassist.cli")
        run(home, *cli, "init")
        run(home, *cli, "demo")

        render("who-is-waiting", "Who is waiting on a reply?  (demo data)",
               [("textassist unanswered --days 3", run(home, *cli, "unanswered", "--days", "3"))])

        marcus = "+12025550102"
        set_config(home, mode="APPROVAL_REQUIRED", test_numbers=[marcus], quiet_start="23:59", quiet_end="00:00")
        draft = (
            "from textassist import config, db, drafts\n"
            "s = config.load(); con = db.connect(s.db_path)\n"
            f"print(drafts.queue(con, s, '{marcus}', 'hey! yes, Saturday morning works for the deck. 9am ok?', "
            "'Marcus asked about the deck before Saturday')['next'])\n")
        queued = run(home, "-c", draft)
        render("draft-then-approve", "Claude drafts, you approve  (demo data)", [
            ("(Claude) queue_draft to Marcus", queued),
            ("textassist drafts", run(home, *cli, "drafts")),
            ("textassist approve 1", run(home, *cli, "approve", "1", stdin="yes\n")),
            ("textassist send 1", run(home, *cli, "send", "1")),
        ])

        set_config(home, mode="READ_ONLY", owner_number="+12025550100", auto_send_numbers=["+12025550100"])
        run(home, *cli, "kill", "on")
        killed = run(home, "scripts/remind_self.py", "Gutter quote for Priya at 4pm")
        kill_off = run(home, *cli, "kill", "off")
        render("guards", "Guards hold, even for standing approvals  (demo data)", [
            ("textassist kill on", "Kill switch ON. The AI cannot read, draft or send anything."),
            ('python scripts/remind_self.py "Gutter quote for Priya at 4pm"', killed),
            ("textassist kill off", kill_off),
            ('(Claude) queue_draft to an unknown number', run(home, "-c",
                "from textassist import config, db, drafts\ns = config.load(); con = db.connect(s.db_path)\n"
                "try:\n    drafts.queue(con, s, '+12025550199', 'hi')\nexcept drafts.DraftError as e:\n"
                "    print('Refused:', e)\n")),
        ])

        (home / "relays.toml").write_text(
            '[[relay]]\nname = "app-bugs"\nperson = "Marcus"\nnumber = "+12025550102"\nproject = "Bakery order app"\n'
            'trigger = "keywords"\ntopic_words = ["app", "checkout", "order"]\ngather_seconds = 60\n', encoding="utf-8")
        relay_demo = (
            "import time\nfrom textassist import config, db, live, relay\n"
            "s = config.load(); con = db.connect(s.db_path)\n"
            "now = int(time.time() * 1000)\n"
            "con.execute(\"INSERT INTO messages(source, dedupe_key, thread_key, address, direction, ts, body, kind, has_media) "
            "VALUES ('live', 'gm:demo1', '+12025550102', '+12025550102', 'in', ?, ?, 'rcs', 0)\", "
            "(now - 120000, 'the order app checkout button is broken, nothing happens when I tap it'))\ncon.commit()\n"
            "r = relay.load(s.root / 'relays.toml')[0]\n"
            "st = {'last_ts': now - 200000, 'reports': [], 'outbox': [], 'pending': []}\n"
            "rid = relay.step(con, r, st, s.root / 'live', set(), now_ms=now)[0]\n"
            "print((r.folder(s.root / 'live') / 'queue' / f'{rid}.md').read_text(encoding='utf-8').strip())\n"
            "print()\nprint('reply queued for Marcus: ' + st['outbox'][0])\n")
        render("relay-report", "A texted bug report, ready for the project chat  (demo data)",
               [("(relay watcher: one pass over Marcus's new texts)", run(home, "-c", relay_demo))])
        time.sleep(0.2)


if __name__ == "__main__":
    main()
