"""`textassist`: the owner's controls. Everything that approves, sends or changes rules lives here, not in MCP."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from . import config, db, demo, drafts, importers, live, logins, phone_check, policy, profiles, style
from .phone import normalize, pretty
from .store import Store


def _out(obj) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False, default=str))


def _ctx():
    s = config.load()
    con = db.connect(s.db_path)
    live.ingest(con, s)
    return s, con


def _add_test_number(number: str) -> None:
    s = config.load()
    cfg = s.root / "config.toml"
    text = cfg.read_text(encoding="utf-8")
    n = normalize(number)
    nums = sorted(s.test_numbers | {n})
    lines = [ln for ln in text.splitlines() if not ln.startswith("test_numbers")]
    idx = next((i for i, ln in enumerate(lines) if ln.startswith("test_mode")), len(lines) - 1)
    lines.insert(idx + 1, "test_numbers = [" + ", ".join(f'"{x}"' for x in nums) + "]")
    cfg.write_text("\n".join(lines) + "\n", encoding="utf-8")
    con = db.connect(s.db_path)
    db.audit(con, "user", "test_number_added", number=n)
    print(f"Test sends allowed to {pretty(n)}.")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="textassist", description="Your controls for the Claude Android Texting Skill.")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="Create the data folder and default settings")
    sub.add_parser("status", help="Mode, kill switch, and database counts")
    k = sub.add_parser("kill", help="Emergency off switch")
    k.add_argument("state", choices=["on", "off"])
    sub.add_parser("phone-check", help="Phase 1: count-only check of the phone over USB")

    imp = sub.add_parser("import", help="Import history or contacts")
    imp_sub = imp.add_subparsers(dest="what", required=True)
    im = imp_sub.add_parser("smsie-messages", help="messages-*.zip or messages.ndjson from SMS Import / Export")
    im.add_argument("path", type=Path)
    im.add_argument("--my-number", action="append", default=[])
    ic = imp_sub.add_parser("smsie-contacts", help="contacts-*.json from SMS Import / Export")
    ic.add_argument("path", type=Path)
    ia = imp_sub.add_parser("adb-sms", help="Read the SMS table over USB (reads message text)")
    ia.add_argument("--i-approve-reading-messages", action="store_true", required=True)

    se = sub.add_parser("search", help="Keyword search")
    se.add_argument("query", nargs="?", default="")
    se.add_argument("--contact")
    se.add_argument("--since")
    se.add_argument("--until")
    se.add_argument("--limit", type=int, default=20)
    sub.add_parser("conversations", help="Recent conversations")
    un = sub.add_parser("unanswered", help="Who is waiting on you")
    un.add_argument("--days", type=int, default=7)
    sub.add_parser("style", help="Your texting style profile")

    dr = sub.add_parser("drafts", help="List drafts")
    dr.add_argument("--status", default="pending")
    ap = sub.add_parser("approve", help="Approve a draft")
    ap.add_argument("id", type=int)
    ap.add_argument("--yes", action="store_true",
                    help="The owner already approved this exact text in chat; skip the typed yes")
    rj = sub.add_parser("reject", help="Reject a draft")
    rj.add_argument("id", type=int)
    sd = sub.add_parser("send", help="Open an approved draft in Google Messages on the phone (dry run unless --execute)")
    sd.add_argument("id", type=int)
    sd.add_argument("--execute", action="store_true")

    ru = sub.add_parser("rule", help="Set a contact's mode: NEVER, READ_ONLY, DRAFT_ONLY, APPROVAL_REQUIRED")
    ru.add_argument("number")
    ru.add_argument("mode")
    ca = sub.add_parser("category", help="Tag a contact: personal, customer, business")
    ca.add_argument("name")
    ca.add_argument("category", choices=["personal", "customer", "business", "unknown"])
    tn = sub.add_parser("test-number", help="Allow test sends to a number")
    tn.add_argument("number")
    au = sub.add_parser("audit", help="Recent audit log")
    au.add_argument("-n", type=int, default=30)
    fl = sub.add_parser("find-logins", help="Show texts that look like logins, in this terminal only (never sent to the AI)")
    fl.add_argument("--contact", help="Only texts with this contact (name or number)")
    bz = sub.add_parser("business", help="Business profiles: list, add KEY NAME, tone KEY TEXT, notes KEY TEXT")
    bz.add_argument("action", choices=["list", "add", "tone", "notes"])
    bz.add_argument("key", nargs="?")
    bz.add_argument("text", nargs="?")
    asg = sub.add_parser("assign", help="Put a contact under a business: assign CONTACT BUSINESS [--role lead]")
    asg.add_argument("contact")
    asg.add_argument("business")
    asg.add_argument("--role", default="contact", choices=list(profiles.ROLES))
    sy = sub.add_parser("sync", help="File new texts from the live link into the database (--watch keeps going)")
    sy.add_argument("--watch", action="store_true")
    sub.add_parser("live", help="Live link status (textlink): paired, connected, last text")
    sub.add_parser("demo", help="Load made-up demo messages (use with TEXTASSIST_HOME set to a test folder)")
    sub.add_parser("mcp", help="Run the MCP server on stdio (Claude Code starts this)")

    a = p.parse_args(argv)

    if a.cmd == "mcp":
        from .mcp_server import main as serve
        serve()
        return 0
    if a.cmd == "init":
        s = config.load()
        db.connect(s.db_path)
        print(f"Data folder: {s.root}\nSettings:    {s.root / 'config.toml'}\nMode:        {s.mode}")
        return 0
    if a.cmd == "test-number":
        _add_test_number(a.number)
        return 0

    s, con = _ctx()
    st = Store(con, s)
    try:
        if a.cmd == "status":
            _out({"mode": s.mode, "kill_switch": s.killed, "test_mode": s.test_mode,
                  "test_numbers": [pretty(n) for n in s.test_numbers], "data_folder": str(s.root), **st.stats()})
        elif a.cmd == "kill":
            config.set_kill(s, a.state == "on")
            db.audit(con, "user", f"kill_{a.state}")
            print("Kill switch ON. The AI cannot read, draft or send anything." if a.state == "on" else "Kill switch off.")
        elif a.cmd == "phone-check":
            _out(phone_check.run_check())
        elif a.cmd == "import":
            if a.what == "smsie-messages":
                _out(importers.import_smsie_messages(con, a.path, a.my_number))
            elif a.what == "smsie-contacts":
                _out(importers.import_smsie_contacts(con, a.path))
            else:
                proj = ":".join(importers.ADB_SMS_PROJECTION)
                p2 = subprocess.run(["adb", "shell", f"content query --uri content://sms --projection {proj}"],
                                    capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
                _out(importers.import_adb_sms(con, p2.stdout))
        elif a.cmd == "search":
            _out(st.search(a.query, a.contact, a.since, a.until, a.limit))
        elif a.cmd == "conversations":
            _out(st.conversations())
        elif a.cmd == "unanswered":
            _out(st.unanswered(a.days))
        elif a.cmd == "style":
            _out(style.profile(con))
        elif a.cmd == "drafts":
            for r in drafts.list_drafts(con, a.status):
                print(f"#{r['id']}  [{r['status']}]  to {st.who(r['to_number'])} ({pretty(r['to_number'])})\n    {r['body']}\n"
                      f"    why: {r['reason'] or '-'}\n")
        elif a.cmd in ("approve", "reject"):
            r = drafts.get(con, a.id)
            if a.cmd == "approve":
                print(f"To {st.who(r['to_number'])} ({pretty(r['to_number'])}):\n  {r['body']}")
                if not a.yes and input("Approve this exact text? Type yes: ").strip().lower() != "yes":
                    print("Not approved.")
                    return 1
            drafts.decide(con, a.id, a.cmd == "approve")
            print(f"Draft {a.id} {'approved' if a.cmd == 'approve' else 'rejected'}.")
        elif a.cmd == "send":
            res = drafts.hand_off(con, s, a.id, execute=a.execute)
            if res.get("dry_run"):
                print("Dry run. This would run:\n  " + " ".join(res["command"]) + "\nAdd --execute to open it on the phone.")
            else:
                if res.get("live"):
                    print("Queued. textlink sends it within a few seconds. Check with: textassist live")
                else:
                    print("Opened in Google Messages. Check the text and tap Send on the phone." if res["ok"] else f"Failed: {res['error']}")
        elif a.cmd == "rule":
            policy.set_rule(con, a.number, a.mode)
            print(f"{pretty(normalize(a.number))}: {a.mode.upper()}")
        elif a.cmd == "category":
            n = con.execute("UPDATE contacts SET category = ? WHERE name LIKE ?", (a.category, f"%{a.name}%")).rowcount
            con.commit()
            db.audit(con, "user", "set_category", name=a.name, category=a.category, matched=n)
            print(f"{n} contact(s) tagged {a.category}.")
        elif a.cmd == "audit":
            for r in con.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (a.n,)):
                print(f"{r['id']:>5}  {r['actor']:<6} {r['action']:<18} {r['detail']}")
        elif a.cmd == "find-logins":
            if not sys.stdout.isatty():
                print("Refused: find-logins only prints to a terminal you are looking at, not to a file, pipe or AI tool.", file=sys.stderr)
                return 2
            nums = st.resolve(a.contact) if a.contact else None
            found = logins.find(con, nums)
            db.audit(con, "user", "find_logins", contact=a.contact or "all", found=len(found))
            print("PRIVATE: these texts may contain passwords. Save each one in your CRM's client logins (or a password\n"
                  "manager), then consider deleting the text on your phone and changing any password a client sent by text.\n")
            for i, f in enumerate(found, 1):
                print(f"#{i}  {f['when']}  {f['who']} ({f['direction']})  likely: {f['service']}\n    {f['text']}\n")
            print(f"{len(found)} possible login(s) found.")
        elif a.cmd == "business":
            if a.action == "list":
                _out(profiles.businesses(con))
            elif not a.key or not a.text:
                print("Give a key and text, e.g. business add sunny-side-bakery \"Sunny Side Bakery\"", file=sys.stderr)
                return 2
            elif a.action == "add":
                profiles.set_business(con, a.key, name=a.text)
                print(f"Business {a.key} saved.")
            else:
                profiles.set_business(con, a.key, **{a.action: a.text})
                print(f"{a.key}: {a.action} saved.")
        elif a.cmd == "assign":
            nums = st.resolve(a.contact)
            if len(nums) != 1:
                print(f"'{a.contact}' matches {len(nums)} numbers: {', '.join(pretty(n) for n in nums) or 'none'}. Use the number.",
                      file=sys.stderr)
                return 2
            profiles.assign(con, nums[0], a.business.lower(), a.role)
            print(f"{st.who(nums[0])} ({pretty(nums[0])}) is a {a.role} of {a.business}.")
        elif a.cmd == "sync":
            import time
            while True:
                r = live.ingest(con, s)
                if any(r.values()):
                    print(f"{time.strftime('%H:%M:%S')}  added {r['added']} texts, {r['contacts']} contacts", flush=True)
                if not a.watch:
                    break
                time.sleep(5)
        elif a.cmd == "live":
            meta = live.state(s)
            _out({"paired": drafts.live_paired(s), "connection": meta.get("live_status", "never started"),
                  "history": meta.get("history", "not started"),
                  "last_text": meta.get("live_last_message"), "last_event": meta.get("live_last_event"),
                  "queued_sends": con.execute("SELECT COUNT(*) FROM outbox WHERE status IN ('queued', 'sending')").fetchone()[0]})
        elif a.cmd == "demo":
            _out(demo.load(con))
    except (drafts.DraftError, profiles.ProfileError) as e:
        print(f"Refused: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
