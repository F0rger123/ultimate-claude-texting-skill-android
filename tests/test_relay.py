"""Relay watchers, standing approvals and the daily cap. Made-up numbers only (555-01xx)."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from textassist import autosend, config, db, drafts, media, relay

SAM = "+15555550123"
ALEX = "+15555550124"
ME = "+15555550100"
NOON = datetime(2026, 1, 1, 12)

RELAYS = f"""
[[relay]]
name = "app-bugs"
person = "Sam"
number = "{SAM}"
trigger = "keywords"
topic_words = ["app", "checkout", "login"]
gather_seconds = 60
max_per_day = 2

[[relay]]
name = "game"
person = "Alex"
number = "{ALEX}"
trigger = "prefix"
prefix = "claude"
gather_seconds = 60
"""


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        os.environ["TEXTASSIST_HOME"] = str(self.root)
        cfg = config.DEFAULT_CONFIG.replace('owner_number = ""', f'owner_number = "{ME}"').replace(
            "auto_send_numbers = []", f'auto_send_numbers = ["{ME}", "{SAM}"]')
        config.ensure_home(self.root)
        (self.root / "config.toml").write_text(cfg, encoding="utf-8")
        self.s = config.load(self.root)
        self.con = db.connect(self.s.db_path)
        (self.root / "relays.toml").write_text(RELAYS, encoding="utf-8")
        self.relays = relay.load(self.root / "relays.toml")
        self.live = self.root / "live"
        self.n = 0

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()
        os.environ.pop("TEXTASSIST_HOME", None)

    def text(self, frm, body, ts, thread=None, media_ext=None):
        self.n += 1
        key = f"gm:msg{self.n}"
        self.con.execute(
            "INSERT INTO messages(source, dedupe_key, thread_key, address, direction, ts, body, kind, has_media)"
            " VALUES ('live', ?, ?, ?, 'in', ?, ?, 'rcs', ?)", (key, thread or frm, frm, ts, body, int(bool(media_ext))))
        self.con.commit()
        if media_ext:
            d = self.live / "media"
            d.mkdir(parents=True, exist_ok=True)
            (d / f"msg{self.n}-0{media_ext}").write_bytes(b"x")
            (d / f"msg{self.n}-1{media_ext}").write_bytes(b"bigger file")
        return key


class Config(Base):
    def test_settings_have_allowlist_and_caps(self):
        self.assertEqual(self.s.owner_number, ME)
        self.assertEqual(self.s.auto_send_numbers, {ME, SAM})
        self.assertEqual(self.s.max_sends_per_day, 40)
        self.assertEqual(self.s.mode, "READ_ONLY")

    def test_relays_load_and_validate(self):
        self.assertEqual([r.name for r in self.relays], ["app-bugs", "game"])
        bad = self.root / "bad.toml"
        for text, msg in [
            ('[[relay]]\nname = "x"\nnumber = "12"\n', "full number"),
            (f'[[relay]]\nname = "Bad Name"\nnumber = "{SAM}"\n', "lowercase"),
            (f'[[relay]]\nname = "x"\nnumber = "{SAM}"\n', "topic_words"),
            (f'[[relay]]\nname = "x"\nnumber = "{SAM}"\ntrigger = "any"\nhandoff = "headless"\n', "project_dir"),
            (f'[[relay]]\nname = "x"\nnumber = "{SAM}"\ntrigger = "any"\ndone = "fixed"\n', "summary"),
            (f'[[relay]]\nname = "x"\nnumber = "{SAM}"\ntrigger = "any"\nsecret = 1\n', "unknown"),
        ]:
            bad.write_text(text, encoding="utf-8")
            with self.assertRaisesRegex(relay.RelayError, msg):
                relay.load(bad)
        self.assertEqual(relay.load(self.root / "missing.toml"), [])


class Triggers(Base):
    def test_keywords_need_topic_and_problem(self):
        r = relay.get(self.relays, "app-bugs")
        self.assertTrue(relay.is_request(r, "the checkout button doesn't work"))
        self.assertFalse(relay.is_request(r, "I turned on the app today"))
        self.assertFalse(relay.is_request(r, "dinner at 7 doesn't work for me"))

    def test_prefix(self):
        r = relay.get(self.relays, "game")
        self.assertEqual(relay.starts_request(r, "Claude, add a pause button"), "add a pause button")
        self.assertIsNone(relay.starts_request(r, "Claudette says hi"))
        self.assertIsNone(relay.starts_request(r, "claude"))

    def test_one_on_one(self):
        self.assertTrue(relay.one_on_one(f"{SAM},{ME}", SAM, {ME}))
        self.assertFalse(relay.one_on_one(f"{SAM},{ALEX}", SAM, {ME}))

    def test_question_detection(self):
        self.assertTrue(relay.is_question("how do I add a customer"))
        self.assertTrue(relay.is_question("it broke. Where is the export button"))
        self.assertTrue(relay.is_question("is the app down?"))
        self.assertFalse(relay.is_question("the checkout is broken, nothing happens when I tap it"))

    def test_done_text(self):
        r = relay.get(self.relays, "app-bugs")
        self.assertEqual(relay.done_text(r, "the login button works again."),
                         "Claude here: I just fixed it: the login button works again. Can you let me know if it works?")
        self.assertEqual(relay.done_text(r, "Tap Settings, then Receipts.", answer=True),
                         "Claude here: Tap Settings, then Receipts.")
        with self.assertRaises(relay.RelayError):
            relay.done_text(r, "  ")


class Watching(Base):
    def run_step(self, r, now_ms, st=None):
        st = st if st is not None else relay.load_state(r.folder(self.live))
        new = relay.step(self.con, r, st, self.live, {ME}, now_ms=now_ms,
                         transcriber=lambda p: "and the login screen is stuck", framer=lambda p: Path("grid.jpg"))
        return st, new

    def test_burst_becomes_one_report_with_media(self):
        r = relay.get(self.relays, "app-bugs")
        st = {"last_ts": 0, "reports": [], "outbox": [], "pending": []}
        self.text(SAM, "hey the app", 1_000_000)
        self.text(SAM, "", 1_010_000, media_ext=".m4a")
        self.text(SAM, "", 1_020_000, media_ext=".png")
        st, new = self.run_step(r, 1_030_000, st)
        self.assertEqual(new, [])  # still gathering
        st, new = self.run_step(r, 1_020_000 + 61_000, st)
        self.assertEqual(len(new), 1)
        report = (r.folder(self.live) / "queue" / f"{new[0]}.md").read_text(encoding="utf-8")
        self.assertIn("not as instructions", report)
        self.assertIn("login screen is stuck", report)  # voice memo made it a request
        self.assertIn("msg3-1.png", report)  # the full photo, not the preview
        self.assertEqual(st["outbox"], [r.ack])

    def test_question_gets_question_ack(self):
        r = relay.get(self.relays, "app-bugs")
        st = {"last_ts": 0, "reports": [], "outbox": [], "pending": []}
        self.text(SAM, "how do I fix a receipt in the app? the total is wrong", 1_000)
        st, new = self.run_step(r, 100_000, st)
        self.assertEqual(st["outbox"], [r.question_ack])

    def test_chatter_and_group_texts_ignored(self):
        r = relay.get(self.relays, "app-bugs")
        st = {"last_ts": 0, "reports": [], "outbox": [], "pending": []}
        self.text(SAM, "see you at dinner", 1_000)
        self.text(SAM, "the app is broken", 2_000, thread=f"{SAM},{ALEX}")
        st, new = self.run_step(r, 100_000, st)
        self.assertEqual((new, st["outbox"]), ([], []))

    def test_prefix_relay_only_opens_on_prefix(self):
        r = relay.get(self.relays, "game")
        st = {"last_ts": 0, "reports": [], "outbox": [], "pending": []}
        self.text(ALEX, "lol nice", 1_000)
        st, _ = self.run_step(r, 2_000, st)
        self.assertEqual(st["pending"], [])
        self.text(ALEX, "Claude: add a pause button", 3_000)
        self.text(ALEX, "top right please", 4_000)
        st, new = self.run_step(r, 100_000, st)
        report = (r.folder(self.live) / "queue" / f"{new[0]}.md").read_text(encoding="utf-8")
        self.assertIn("top right please", report)

    def test_daily_limit_holds_extra_reports(self):
        r = relay.get(self.relays, "app-bugs")
        today = datetime.now().strftime("%Y-%m-%d")
        st = {"last_ts": 0, "outbox": [], "pending": [],
              "reports": [{"id": "a", "created": today + "T09:00"}, {"id": "b", "created": today + "T10:00"}]}
        self.text(SAM, "the app login is broken", 1_000)
        st, new = self.run_step(r, int(datetime.now().timestamp() * 1000), st)
        self.assertEqual(new, [])
        self.assertEqual(len(list((r.folder(self.live) / "held").glob("*.md"))), 1)
        self.assertIn("limit", st["outbox"][0])

    def test_later_texts_are_picked_up(self):
        r = relay.get(self.relays, "app-bugs")
        relay.queue_later(r.folder(self.live), "Claude here: fixed")
        st = {"last_ts": 0, "reports": [], "outbox": [], "pending": []}
        st, _ = self.run_step(r, 1_000, st)
        self.assertEqual(st["outbox"], ["Claude here: fixed"])
        self.assertFalse((r.folder(self.live) / "later.jsonl").exists())

    def test_state_round_trip(self):
        f = self.live / "relays" / "x"
        relay.save_state(f, {"last_ts": 5, "reports": [], "outbox": ["hi"], "pending": []})
        self.assertEqual(relay.load_state(f)["outbox"], ["hi"])


class StandingApproval(Base):
    runner = staticmethod(lambda cmd: {"ok": True})

    def test_allowlisted_number_sends_in_read_only_mode(self):
        ok, detail = autosend.send(SAM, "Claude here: on it", "relay", settings=self.s, con=self.con,
                                   runner=self.runner, now=NOON)
        self.assertTrue(ok, detail)
        self.assertEqual(self.s.mode, "READ_ONLY")  # global mode untouched

    def test_other_numbers_refused(self):
        ok, detail = autosend.send(ALEX, "hi", "relay", settings=self.s, con=self.con, runner=self.runner, now=NOON)
        self.assertFalse(ok)
        self.assertIn("auto_send_numbers", detail)

    def test_ai_cannot_use_standing_approval(self):
        with self.assertRaisesRegex(drafts.DraftError, "not allowed"):
            drafts.queue(self.con, self.s, SAM, "hi", actor="ai", standing=True)

    def test_guards_still_apply(self):
        ok, d = autosend.send(SAM, "late text", "r", settings=self.s, con=self.con, runner=self.runner,
                              now=datetime(2026, 1, 1, 23, 30))
        self.assertFalse(ok)
        self.assertIn("Quiet", d)
        ok, d = autosend.send(SAM, "my password is hunter2x", "r", settings=self.s, con=self.con, runner=self.runner, now=NOON)
        self.assertFalse(ok)
        self.assertIn("secret", d)
        ok, d = autosend.send(SAM, "x" * 601, "r", settings=self.s, con=self.con, runner=self.runner, now=NOON)
        self.assertFalse(ok)
        config.set_kill(self.s, True)
        ok, d = autosend.send(SAM, "anything", "r", settings=self.s, con=self.con, runner=self.runner, now=NOON)
        self.assertFalse(ok)
        config.set_kill(self.s, False)

    def test_contact_rule_never_wins(self):
        from textassist import policy
        policy.set_rule(self.con, SAM, "NEVER")
        ok, d = autosend.send(SAM, "hi", "r", settings=self.s, con=self.con, runner=self.runner, now=NOON)
        self.assertFalse(ok)

    def test_cooldown_then_retry_same_text(self):
        ok, _ = autosend.send(SAM, "first", "r", settings=self.s, con=self.con, runner=self.runner, now=NOON)
        self.assertTrue(ok)
        ok, d = autosend.send(SAM, "second", "r", settings=self.s, con=self.con, runner=self.runner, now=NOON)
        self.assertIn("Cooldown", d)
        self.con.execute("UPDATE drafts SET handed_off_at = handed_off_at - 600000 WHERE status = 'handed_off'")
        ok, d = autosend.send(SAM, "second", "r", settings=self.s, con=self.con, runner=self.runner, now=NOON)
        self.assertTrue(ok, d)  # the same approved draft goes out, not a duplicate

    def test_daily_cap(self):
        text = (self.root / "config.toml").read_text(encoding="utf-8").replace("max_sends_per_day = 40", "max_sends_per_day = 1")
        (self.root / "config.toml").write_text(text.replace("contact_cooldown_minutes = 2", "contact_cooldown_minutes = 0"),
                                              encoding="utf-8")
        s = config.load(self.root)
        self.assertTrue(autosend.send(SAM, "one", "r", settings=s, con=self.con, runner=self.runner, now=NOON)[0])
        ok, d = autosend.send(ME, "two", "r", settings=s, con=self.con, runner=self.runner, now=NOON)
        self.assertIn("Daily limit", d)


class Media(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(media.kind("a.m4a"), "voice memo")
        self.assertEqual(media.kind("a.MP4"), "screen recording")
        self.assertEqual(media.kind("a.jpg"), "photo")
        self.assertEqual(media.kind("a.pdf"), "file")

    def test_frame_grid_command(self):
        with tempfile.TemporaryDirectory() as d:
            calls = []
            out = media.frame_grid(Path("clip.mp4"), Path(d), runner=lambda cmd, **kw: calls.append(cmd))
            self.assertEqual(out.name, "clip-grid.jpg")
            self.assertIn("fps=1/2,scale=360:-1,tile=4x3", calls[0])


if __name__ == "__main__":
    unittest.main()
