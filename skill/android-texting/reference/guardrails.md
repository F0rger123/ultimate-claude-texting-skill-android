# Guardrails: what may be sent, and when

Every guard is enforced in code (`textassist/policy.py`, `textassist/autosend.py`, and again in
`connector/link.go`), not in a prompt. The settings live in `config.toml` in the data folder; the AI has no
tool that edits it.

| Guard | Setting | What it does |
|---|---|---|
| Mode | `mode` | `READ_ONLY` (default): search and read only. `DRAFT_ONLY`: drafts, no sending. `APPROVAL_REQUIRED`: approved drafts can be sent. |
| Approval | `textassist approve` | Every draft needs the owner's typed `yes` (or their yes in chat for that exact text). |
| Allowlist | `test_mode`, `test_numbers` | In test mode, approved texts may only go to these numbers. |
| Standing approvals | `auto_send_numbers` | Numbers scripts may text without a yes per text (own number, relay people). Added by the owner only. |
| Contact rules | `textassist rule <number> NEVER` | Per-contact ceiling. `NEVER` blocks that number everywhere, standing approvals included. |
| Quiet hours | `quiet_start`, `quiet_end` | Nothing is sent in this window (default 21:00-08:00). |
| Hourly cap | `max_sends_per_hour` | Default 10. |
| Daily cap | `max_sends_per_day` | Default 40. textlink also refuses past 60 a day on its own. |
| Cooldown | `contact_cooldown_minutes` | At most one text per contact in this many minutes (default 2). |
| Kill switch | `textassist kill on` | Stops all drafting and sending at once. textlink checks the file before every send. |
| Secret filter | always on | Drafts with login codes, passwords, card or social security numbers are refused. Incoming codes are masked before Claude sees them. |
| Hidden senders | `sensitive_senders` | Texts from these numbers (and all short codes) are hidden from the AI. Short codes are never texted. |
| Length | always on | 1000 characters per draft, 600 per script text. |
| Audit log | `textassist audit` | Append-only record of every draft, approval, send and refusal. |

## Standing approvals, carefully

`auto_send_numbers` lets scripts text a number without asking each time: reminder texts to the owner's own
number, and replies from relay watchers. Add a number only after the owner says yes to it in their own words,
and write down what for (a comment in config.toml). The global mode does not cap these numbers; every other
guard still does. To stop one: remove it, or `textassist rule <number> NEVER`.
