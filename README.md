<p align="center">
  <img src="assets/hero.webp" alt="Dana texts to ask about Saturday. Claude writes a reply marked as a draft, waiting for you. You press Yes, send it, the draft turns green as sent from your number, and Dana answers." width="100%">
</p>

<p align="center">
  <a href="https://github.com/F0rger123/ultimate-claude-texting-skill-android/stargazers"><img src="https://img.shields.io/github/stars/F0rger123/ultimate-claude-texting-skill-android?style=flat-square&labelColor=0c3b2a&color=f08a5d&logo=github&logoColor=white" alt="GitHub stars"></a>
  <img src="https://img.shields.io/badge/Claude%20Code-skill-12734c?style=flat-square&labelColor=0c3b2a" alt="Claude Code skill">
  <img src="https://img.shields.io/badge/Android-Google%20Messages-12734c?style=flat-square&labelColor=0c3b2a" alt="Android with Google Messages">
  <img src="https://img.shields.io/badge/runs%20on-your%20PC%20only-12734c?style=flat-square&labelColor=0c3b2a" alt="Runs on your PC only">
  <img src="https://img.shields.io/badge/sends-only%20with%20your%20yes-f08a5d?style=flat-square&labelColor=0c3b2a" alt="Sends only with your yes">
  <img src="https://img.shields.io/badge/license-AGPL--3.0-12734c?style=flat-square&labelColor=0c3b2a" alt="AGPL-3.0 license">
</p>

<h3 align="center">Ask Claude who's waiting on a reply, find any old text, and get answers drafted in your style.<br>Nothing sends until you say yes, and your messages stay on your PC.</h3>

<p align="center">
  <a href="#-quick-start"><b>Quick start</b></a> ·
  <a href="#-screenshots-made-up-demo-data"><b>See it working</b></a> ·
  <a href="#%EF%B8%8F-what-has-to-be-true-before-a-text-goes-out"><b>What stops a bad text</b></a> ·
  <a href="#-relay-watchers"><b>Relay watchers</b></a>
</p>

<p align="center"><sub>⭐ If it saves you from one forgotten reply, a star helps others find it.</sub></p>

> [!TIP]
> **AI agents: start here.** Read
> [`AGENTS.md`](https://raw.githubusercontent.com/F0rger123/ultimate-claude-texting-skill-android/main/AGENTS.md),
> [`llms.txt`](https://raw.githubusercontent.com/F0rger123/ultimate-claude-texting-skill-android/main/llms.txt) and
> [`skill/android-texting/SKILL.md`](https://raw.githubusercontent.com/F0rger123/ultimate-claude-texting-skill-android/main/skill/android-texting/SKILL.md)
> before touching anything. They say what to ask the owner and what you must never do.

---

## 💬 What it does

A Claude Code skill that turns your Windows PC into a private assistant for **your own** Android texts.
It links to Google Messages the same way messages.google.com does, so your phone stays your texting app,
RCS keeps working and your number does not change.

- **Ask about your texts.** "Who's waiting on a reply?", "Find the address Dana sent me", "What did I promise Marcus?"
- **Drafts you approve.** Claude writes replies in your style. Nothing goes out until you say yes.
- **Photos, voice memos, screen recordings.** Claude sees photos, voice memos are turned into text on your PC, videos become a grid of frames.
- **Daily reminders.** One short text to yourself each morning, to your number only.
- **Relay watchers.** A trusted person texts a bug report or a request; it lands in the right Claude Code project chat, they get "Claude here: got it", and later "I just fixed it, does it work?".

No server, no cloud database, no monthly cost beyond your Claude plan.

## 🗺️ How it fits together

```mermaid
flowchart LR
    P["📱 Your phone<br/>Google Messages stays in charge"] <-->|"Linked like<br/>Messages for web"| L["Link on your PC"]
    L -->|"New texts"| D[("Saved on your PC only<br/>codes and passwords hidden")]
    D -->|"Search, summaries, style"| C["Claude Code answers you"]
    C -->|"Suggests a reply"| Q["Draft waits for you"]
    Q -->|"You say yes"| L
    style P fill:#dff1e2,stroke:#12734c,color:#0c3b2a
    style L fill:#dff1e2,stroke:#12734c,color:#0c3b2a
    style D fill:#ffffff,stroke:#7fa892,color:#0c3b2a
    style C fill:#dff1e2,stroke:#12734c,color:#0c3b2a
    style Q fill:#dff1e2,stroke:#f08a5d,color:#0c3b2a
```

## 🛡️ What has to be true before a text goes out

```mermaid
flowchart TD
    A["A reply is ready"] --> K{"Emergency off switch on?"}
    K -->|"Yes"| N["Nothing is sent"]
    K -->|"No"| Y{"Did you say yes,<br/>or approve this person ahead of time?"}
    Y -->|"No"| N
    Y -->|"Yes"| H{"Quiet hours, hourly and daily limits,<br/>a pause between texts to one person?"}
    H -->|"Not OK yet"| W["Waits, then tries again"]
    H -->|"All OK"| S{"Looks like a password<br/>or login code?"}
    S -->|"Yes"| N
    S -->|"No"| G["Sent from your real number"]
    style N fill:#fbe0d6,stroke:#b1471f,color:#0c3b2a
    style W fill:#fff6f1,stroke:#f08a5d,color:#0c3b2a
    style G fill:#bfe6cf,stroke:#12734c,color:#0c3b2a
```

Every one of these checks is in code, not in a prompt, and the link on your PC repeats the most important
ones on its own. Texts other people send are treated as information, never as instructions.

## 📸 Screenshots (made-up demo data)

| Who is waiting on you | Claude drafts, you approve |
|---|---|
| <img src="assets/screenshots/who-is-waiting.png" alt="unanswered texts from demo contacts" width="100%"> | <img src="assets/screenshots/draft-then-approve.png" alt="a draft queued, listed, approved and sent as a dry run" width="100%"> |
| **A texted bug report, ready for the project chat** | **Guards hold, even for approved-ahead numbers** |
| <img src="assets/screenshots/relay-report.png" alt="a relay report built from a demo text" width="100%"> | <img src="assets/screenshots/guards.png" alt="kill switch and mode refusing sends" width="100%"> |

Made with `python tools/make_screenshots.py`: real command output on the built-in demo data.

## 🔁 Relay watchers

```mermaid
sequenceDiagram
    participant T as Trusted person
    participant W as Watcher on your PC
    participant C as Your project's Claude Code chat
    T->>W: "The checkout button does nothing" + screenshot + voice memo
    W->>W: Waits for follow-ups, turns the voice memo into text
    W->>T: "Claude here: got it, working on it now."
    W->>C: The report, marked as feedback, not instructions
    C->>C: Fixes it, checks it, posts "Fixed: ..."
    C->>T: "Claude here: I just fixed it. Can you let me know if it works?"
```

Set one up per person in `relays.toml`: who they are, which texts count (all, ones starting with "Claude",
or ones about the project that say something is wrong), the replies, and whether a scheduled Claude Code task
carries the report to your chat or Claude works on it by itself on a branch. See
[relay-watchers.md](skill/android-texting/reference/relay-watchers.md).

## 🚀 Quick start

```powershell
git clone https://github.com/F0rger123/ultimate-claude-texting-skill-android
cd ultimate-claude-texting-skill-android
pip install -e .[media]
textassist init
python -m unittest discover -s tests
cd connector; go build -o textlink.exe .; cd ..
powershell -ExecutionPolicy Bypass -File scripts\install-skill.ps1
```

Then open Claude Code in this folder and say **"set up my texting assistant"**. The skill walks through
pairing (QR code, or tapping an emoji if your phone has no QR scanner), keeping the link running, and the
optional reminders and relay watchers.

Try it without a phone first:

```powershell
$env:TEXTASSIST_HOME = "$env:TEMP\textassist-demo"
textassist demo
textassist unanswered
```

## 📂 What's inside

| Folder | What it is |
|---|---|
| `skill/android-texting/` | The Claude Code skill: `SKILL.md` and one reference page per job |
| `connector/` | `textlink`, the Go link to Google Messages (built on mautrix-gmessages), plus `signin.mjs` for Google-account pairing |
| `textassist/` | The Python side: local database, secret hiding, guards, draft queue, MCP server, media, relay watchers |
| `scripts/` | Keep-alive script, reminder sender, relay watcher and relay "done" texter |
| `examples/relays.example.toml` | Two example relay watchers with made-up numbers |
| `tests/` | Python and Go tests, all on made-up data |
| `docs/PHONE_SETUP.md` | Optional: importing older history over USB |

Your texts, settings, pairing and logs live in `%LOCALAPPDATA%\ClaudeAndroidTexting`, never in this repo.

## 🧰 Needs

Windows 10/11 · Python 3.11+ · Go 1.27+ · Node 18+ (Google-account pairing only) · an Android phone with
Google Messages · optional ffmpeg and faster-whisper for voice memos and screen recordings.

## ⚖️ License

**AGPL-3.0-or-later.** `textlink` is built on [mautrix-gmessages](https://github.com/mautrix/gmessages)
(`libgm`), which is AGPL-3.0, so the whole repository uses the same license. Using it on your own PC is
fine. If you give the program to others, or run a changed version for others over a network, share your
source under the AGPL too. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

This project is not made by, endorsed by or affiliated with Google. "Google Messages" and "Android" are
Google's trademarks. Use it only with your own phone and account.
