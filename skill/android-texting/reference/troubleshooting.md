# Troubleshooting

Start with:

```powershell
textassist live                    # paired? connected? last text? queued sends?
.\connector\textlink.exe status    # the same, from textlink's side
.\connector\textlink.exe diag      # does Google still list the paired phone? (reads no message content)
Get-Content "$env:LOCALAPPDATA\ClaudeAndroidTexting\textlink.log" -Tail 30
```

`textlink.log` holds connection events only. It never logs message text or numbers.

## Stop everything

Before re-pairing, stop every textlink. There may be more than one: the sign-in task, a Startup shortcut, a
terminal someone left open.

```powershell
schtasks /End /TN "Claude Texting Link"
Get-Job | Stop-Job; Get-Job | Remove-Job
Get-Process textlink -ErrorAction SilentlyContinue | Stop-Process
Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object CommandLine -like "*textlink-forever*" | ForEach-Object { Stop-Process -Id $_.ProcessId }
Get-Process textlink -ErrorAction SilentlyContinue   # must print nothing
```

## New phone, or "LOGGED OUT"

The pairing belongs to the old phone. A running textlink keeps rewriting `session.bin` with the old keys,
so re-pairing while one runs silently fails.

1. Stop everything (above) and check no textlink is left.
2. Delete `<data folder>\session.bin`.
3. Pair again ([pairing.md](pairing.md)). On Google-account pairing, run `node connector\signin.mjs` again
   first; old cookies do not carry over.
4. Start `textlink-forever.ps1` (or the sign-in task) again, and check `textassist live` says connected.

## Common problems

| Symptom | Fix |
|---|---|
| `phone not responding` | The phone is offline, asleep with battery saver, or Google Messages was force-stopped. Open Google Messages on the phone. |
| `diag` says the paired phone is not registered, or a newer phone is on the account | Re-pair (above). |
| Connects, then drops within hours after Google-account pairing | Chrome's device-bound sign-in took the session back. Re-run `signin.mjs` (it turns that off for its throwaway profile) and re-pair. Close messages.google.com tabs: one web session is active at a time. |
| QR code never appears | Firewall or no internet. `textlink pair` needs to reach Google Messages. |
| Texts arrive but Claude cannot see them | The sync loop is not running. `textassist sync` once, or restart `textlink-forever.ps1`. |
| A send is stuck in `queued` | textlink is not running, the kill switch file exists, or its own daily limit (60) is reached. `textassist audit` shows why. |
| `not sent: Quiet hours` / `Cooldown` | Working as intended. Scripts retry; relay texts wait in the outbox. |
| Voice memos say `(could not transcribe)` | `pip install -e .[media]` and ffmpeg on PATH. |
| Photos missing | Only attachments from the last 14 days under 25 MB are saved. Some arrive a few seconds after the text. |
| Database errors | Never point another program at `messages.db` while sync runs. textlink itself never opens it. |
