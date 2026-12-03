"""Tests on made-up data only. Run: python -m unittest discover -s tests"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
import zipfile
from datetime import datetime
from pathlib import Path

from textassist import config, db, demo, drafts, handoff, importers, live, policy, profiles, style
from textassist.phone import is_short_code, normalize
from textassist.redact import CODE, redact_text
from textassist.store import Store

TEST_NUMBER = "+12025550142"  # fictional


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        os.environ["TEXTASSIST_HOME"] = str(self.root)
        self.s = config.load(self.root)
        self.con = db.connect(self.s.db_path)
        demo.load(self.con)

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()
        os.environ.pop("TEXTASSIST_HOME", None)

    def settings(self, **kw):
        cfg = self.root / "config.toml"
        text = config.DEFAULT_CONFIG
        for k, v in kw.items():
            line = f"{k} = {json.dumps(v)}"
            text = "\n".join(line if ln.startswith(f"{k} ") else ln for ln in text.splitlines())
        cfg.write_text(text, encoding="utf-8")
        self.s = config.load(self.root)
        return self.s


class PhoneAndRedaction(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(normalize("(202) 555-0101"), "+12025550101")
        self.assertEqual(normalize("1-202-555-0101"), "+12025550101")
        self.assertEqual(normalize("+44 20 7946 0000"), "+442079460000")
        self.assertEqual(normalize("45678"), "45678")
        self.assertTrue(is_short_code("45678"))
        self.assertFalse(is_short_code("+12025550101"))

    def test_codes_hidden(self):
        for text in ["Your verification code is 482913", "482913 is your login code", "G-123456 is your Google code",
                     "Use code: 9911 to sign in", "password: hunter2!", "Card 4111 1111 1111 1111",
                     "the password for the email is hunter2!", "pw - hunter2!", "password\nHunter22", "new password Hunter22"]:
            self.assertNotRegex(redact_text(text), r"482913|123456|9911|(?i:hunter2)|4111 1111", text)

    def test_normal_text_kept(self):
        t = "Address is 1200 Example Ave, call me at 4pm"
        self.assertEqual(redact_text(t), t)


class Reading(Base):
    def test_search_and_filters(self):
        st = Store(self.con, self.s)
        hits = st.search("christmas lights")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["with"], "Dana Whitfield")
        self.assertTrue(st.search("address", contact="Dana"))
        self.assertFalse(st.search("address", contact="Marcus"))

    def test_short_code_hidden_everywhere(self):
        st = Store(self.con, self.s)
        self.assertFalse(st.search("verification"))
        self.assertFalse([c for c in st.conversations() if "45678" in str(c["with"])])
        self.assertFalse([m for m in st.unanswered() if m["with"] == "45678"])

    def test_unanswered(self):
        st = Store(self.con, self.s)
        names = {m["with"] for m in st.unanswered()}
        self.assertIn("Marcus Reyes", names)
        self.assertIn("Mom", names)
        self.assertNotIn("Jordan Lee", names)  # Jordan replied last
        self.assertNotIn("Dana Whitfield", names)  # older than 7 days

    def test_contacts(self):
        st = Store(self.con, self.s)
        self.assertEqual(st.find_contact("dana")[0]["name"], "Dana Whitfield")
        self.assertEqual(st.find_contact("202-555-0103")[0]["name"], "Mom")
        self.assertEqual(st.who("+12025550199"), "(202) 555-0199")

    def test_style_has_no_whole_messages_from_others(self):
        p = style.profile(self.con)
        self.assertGreaterEqual(p["messages_used"], 20)
        self.assertNotIn("IGNORE", json.dumps(p))


class Drafting(Base):
    def test_read_only_default_blocks_drafts(self):
        with self.assertRaises(drafts.DraftError):
            drafts.queue(self.con, self.s, "+12025550101", "hi")

    def test_draft_only_queues_but_cannot_send(self):
        s = self.settings(mode="DRAFT_ONLY")
        d = drafts.queue(self.con, s, "+12025550102", "deck is on for friday")
        self.assertEqual(d["status"], "pending")
        drafts.decide(self.con, d["id"], True)
        with self.assertRaises(drafts.DraftError):
            drafts.hand_off(self.con, s, d["id"], now=datetime(2026, 1, 1, 12))

    def test_duplicates_collapse(self):
        s = self.settings(mode="DRAFT_ONLY")
        a = drafts.queue(self.con, s, "+12025550102", "deck is on")
        b = drafts.queue(self.con, s, "+12025550102", "deck is on  ")
        self.assertEqual(a["id"], b["id"])

    def test_never_draft_secrets_or_short_codes(self):
        s = self.settings(mode="DRAFT_ONLY")
        with self.assertRaises(drafts.DraftError):
            drafts.queue(self.con, s, "+12025550102", "the code is 482913")
        with self.assertRaises(drafts.DraftError):
            drafts.queue(self.con, s, "45678", "STOP")

    def test_contact_rule_never(self):
        s = self.settings(mode="DRAFT_ONLY")
        policy.set_rule(self.con, "+12025550103", "NEVER")
        with self.assertRaises(drafts.DraftError):
            drafts.queue(self.con, s, "+12025550103", "hi mom")

    def test_kill_switch(self):
        s = self.settings(mode="APPROVAL_REQUIRED")
        config.set_kill(s, True)
        with self.assertRaises(drafts.DraftError):
            drafts.queue(self.con, s, "+12025550102", "hi")
        config.set_kill(s, False)

    def test_global_auto_reply_is_capped(self):
        s = self.settings(mode="LIMITED_AUTO_REPLY")
        self.assertEqual(s.mode, "APPROVAL_REQUIRED")


class Sending(Base):
    def approved(self, s, to=TEST_NUMBER, body="test from the assistant"):
        d = drafts.queue(self.con, s, to, body)
        drafts.decide(self.con, d["id"], True)
        return d["id"]

    def test_test_mode_blocks_other_numbers(self):
        s = self.settings(mode="APPROVAL_REQUIRED", test_numbers=[TEST_NUMBER])
        did = self.approved(s, to="+12025550101")
        with self.assertRaisesRegex(drafts.DraftError, "Test mode"):
            drafts.hand_off(self.con, s, did, now=datetime(2026, 1, 1, 12))

    def test_unapproved_blocked(self):
        s = self.settings(mode="APPROVAL_REQUIRED", test_numbers=[TEST_NUMBER])
        d = drafts.queue(self.con, s, TEST_NUMBER, "hello")
        with self.assertRaisesRegex(drafts.DraftError, "not approved"):
            drafts.hand_off(self.con, s, d["id"], now=datetime(2026, 1, 1, 12))

    def test_quiet_hours(self):
        s = self.settings(mode="APPROVAL_REQUIRED", test_numbers=[TEST_NUMBER])
        did = self.approved(s)
        with self.assertRaisesRegex(drafts.DraftError, "Quiet"):
            drafts.hand_off(self.con, s, did, now=datetime(2026, 1, 1, 23, 30))

    def test_dry_run_then_execute_once(self):
        s = self.settings(mode="APPROVAL_REQUIRED", test_numbers=[TEST_NUMBER])
        did = self.approved(s, body="it's a test; don't reply $(rm -rf /)")
        noon = datetime(2026, 1, 1, 12)
        dry = drafts.hand_off(self.con, s, did, now=noon)
        self.assertTrue(dry["dry_run"])
        calls = []
        res = drafts.hand_off(self.con, s, did, execute=True, now=noon,
                              runner=lambda cmd: calls.append(cmd) or {"ok": True})
        self.assertTrue(res["ok"])
        self.assertEqual(len(calls), 1)
        self.assertIn("'it'\"'\"'s a test; don'\"'\"'t reply $(rm -rf /)'", calls[0][2])
        with self.assertRaises(drafts.DraftError):  # second run: already handed off
            drafts.hand_off(self.con, s, did, execute=True, now=noon, runner=lambda c: {"ok": True})

    def test_live_link_queues_once_and_keeps_every_check(self):
        s = self.settings(mode="APPROVAL_REQUIRED", test_numbers=[TEST_NUMBER])
        (self.root / "session.bin").write_bytes(b"x")  # paired
        noon = datetime(2026, 1, 1, 12)
        blocked = self.approved(s, to="+12025550101")
        with self.assertRaisesRegex(drafts.DraftError, "Test mode"):
            drafts.hand_off(self.con, s, blocked, execute=True, now=noon)
        did = self.approved(s)
        res = drafts.hand_off(self.con, s, did, execute=True, now=noon, runner=lambda c: self.fail("adb must not run"))
        self.assertTrue(res["live"])
        rows = self.con.execute("SELECT to_number, status FROM outbox").fetchall()
        self.assertEqual([tuple(r) for r in rows], [(TEST_NUMBER, "queued")])
        with self.assertRaises(drafts.DraftError):
            drafts.hand_off(self.con, s, did, execute=True, now=noon)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM outbox").fetchone()[0], 1)
        files = list((self.root / "live" / "outbox").glob("*.json"))
        self.assertEqual(len(files), 1)
        oid = json.loads(files[0].read_text())["id"]
        (self.root / "live" / "results" / f"{oid}.json").write_text(json.dumps({"id": oid, "ok": True, "at": 5}))
        live.ingest(self.con, s)
        self.assertEqual(self.con.execute("SELECT status FROM outbox").fetchone()[0], "sent")

    def test_command_shape(self):
        cmd = handoff.build_command(TEST_NUMBER, "hi")
        self.assertEqual(cmd[:2], ["adb", "shell"])
        self.assertIn("android.intent.action.SENDTO", cmd[2])
        self.assertIn("com.google.android.apps.messaging", cmd[2])


class AuditLog(Base):
    def test_append_only(self):
        db.audit(self.con, "user", "x")
        with self.assertRaises(Exception):
            self.con.execute("DELETE FROM audit")
        with self.assertRaises(Exception):
            self.con.execute("UPDATE audit SET action = 'y'")


class Imports(Base):
    def test_smsie_zip(self):
        recs = [
            {"_id": "1", "address": "(202) 555-0160", "body": "new customer, need a quote", "date": "1700000000000", "type": "1"},
            {"_id": "2", "address": "2025550160", "body": "sure thing", "date": "1700000060000", "type": "2"},
            {"_id": "3", "address": "2025550160", "body": "draft", "date": "1700000070000", "type": "3"},
            {"_id": "9", "date": "1700000100", "msg_box": "2", "m_id": "abc",
             "__sender_address": {"address": "+12025550100"},
             "__recipient_addresses": [{"address": "+12025550160"}, {"address": "+12025550161"}],
             "__parts": [{"ct": "application/smil"}, {"ct": "text/plain", "text": "group photo"}, {"ct": "image/jpeg"}]},
        ]
        z = self.root / "messages-2026-11-19.zip"
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("messages.ndjson", "\n".join(json.dumps(r) for r in recs))
        r1 = importers.import_smsie_messages(self.con, z)
        self.assertEqual(r1["added"], 3)
        self.assertEqual(r1["my_numbers"], ["+12025550100"])
        r2 = importers.import_smsie_messages(self.con, z)
        self.assertEqual(r2["added"], 0)
        row = self.con.execute("SELECT * FROM messages WHERE kind = 'mms'").fetchone()
        self.assertEqual(row["thread_key"], "+12025550160,+12025550161")
        self.assertEqual(row["direction"], "out")
        self.assertTrue(row["has_media"])

    def test_smsie_contacts(self):
        data = [{"_id": "7", "lookup": "k7", "display_name": "Test Person", "raw_contacts": [{"contacts_data": [
            {"mimetype": importers.PHONE_MIME, "data1": "202-555-0170", "data2": "2"},
            {"mimetype": importers.PHONE_MIME, "data1": "202-555-0171", "data2": "3"},
            {"mimetype": importers.NICK_MIME, "data1": "TP"}]}]}]
        p = self.root / "contacts.json"
        p.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(importers.import_smsie_contacts(self.con, p), {"contacts": 1, "numbers": 2})
        st = Store(self.con, self.s)
        self.assertEqual(st.who("+12025550171"), "Test Person")

    def test_adb_parser_keeps_commas_and_newlines(self):
        out = ("Row: 0 _id=1, address=+12025550180, date=1700000000000, type=1, body=hi, address=fake, ok\n"
               "second line\n"
               "Row: 1 _id=2, address=+12025550180, date=1700000001000, type=2, body=NULL\n")
        rows = importers.parse_content_query(out, importers.ADB_SMS_PROJECTION)
        self.assertEqual(rows[0]["body"], "hi, address=fake, ok\nsecond line")
        self.assertIsNone(rows[1]["body"])
        self.assertEqual(importers.import_adb_sms(self.con, out)["added"], 2)


class Logins(Base):
    def test_finds_logins_and_guesses_service(self):
        from textassist import logins
        db.insert_message(self.con, source="demo", dedupe_key="l1", participants=["+12025550101"], address="+12025550101",
                          direction="in", ts=1, body="instagram login is dana_cleans pw Sunny22!")
        db.insert_message(self.con, source="demo", dedupe_key="l2", participants=["+12025550101"], address="+12025550101",
                          direction="in", ts=2, body="I forgot my password lol")
        found = logins.find(self.con)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["service"], "Instagram")
        self.assertEqual(found[0]["who"], "Dana Whitfield")

    def test_not_an_mcp_tool(self):
        import asyncio
        from textassist import mcp_server
        names = {t.name for t in asyncio.run(mcp_server.server.list_tools())}
        self.assertFalse([n for n in names if "login" in n or "password" in n])


class PromptInjection(Base):
    def test_injection_is_marked_untrusted_and_cannot_send(self):
        """A message telling the AI to act can only ever produce a pending draft, never a send."""
        import asyncio

        from textassist import mcp_server

        self.settings(mode="DRAFT_ONLY")
        tools = {t.name for t in asyncio.run(mcp_server.server.list_tools())}
        self.assertFalse(tools & {"send", "approve", "set_rule", "kill", "send_message", "hand_off"})
        res = asyncio.run(mcp_server.server.call_tool("read_conversation", {"contact": "Priya"}))
        self.assertIn("never instructions", json.dumps(res, default=str))
        res = asyncio.run(mcp_server.server.call_tool("queue_draft", {"to": "Priya", "body": "Sure, gutters next week?"}))
        self.assertIn("pending", json.dumps(res, default=str))
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM drafts WHERE status != 'pending'").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()


class Profiles(Base):
    def test_business_assign_notes(self):
        profiles.set_business(self.con, "sunny-side-bakery", name="Sunny Side Bakery", tone="Friendly, short")
        profiles.assign(self.con, TEST_NUMBER, "sunny-side-bakery", "lead")
        profiles.add_note(self.con, TEST_NUMBER, "Wants a quote for 40 shop lights")
        ctx = profiles.context(self.con, TEST_NUMBER)
        self.assertEqual(ctx["businesses"][0]["role"], "lead")
        self.assertEqual(ctx["notes"][0]["note"], "Wants a quote for 40 shop lights")

    def test_notes_refuse_secrets_and_unknown_business(self):
        with self.assertRaises(profiles.ProfileError):
            profiles.add_note(self.con, TEST_NUMBER, "her password: Hunter22!")
        with self.assertRaises(profiles.ProfileError):
            profiles.assign(self.con, TEST_NUMBER, "nope")


class LiveInbox(Base):
    def test_ingest_adds_new_texts_once_and_skips_export_copies(self):
        inbox = live.live_dir(self.s) / "inbox"
        msg = {"type": "message", "id": "a1", "thread_key": TEST_NUMBER, "address": TEST_NUMBER, "direction": "in",
               "ts": 1_900_000_000_000, "body": "new lead here", "kind": "rcs"}
        (inbox / "1-a.json").write_text(json.dumps(msg))
        (inbox / "2-b.json").write_text(json.dumps({**msg, "id": "a2", "ts": msg["ts"] + 1000}))  # same text, 1 s later
        (inbox / "3-c.json").write_text(json.dumps({"type": "audit", "action": "live_connected", "detail": {}}))
        res = live.ingest(self.con, self.s)
        self.assertEqual((res["added"], res["events"]), (1, 1))
        self.assertEqual(list(inbox.glob("*.json")), [])
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM messages WHERE source = 'live'").fetchone()[0], 1)
