# Pairing the phone

`textlink` links this PC to Google Messages the way messages.google.com does. Once paired, the phone only
needs internet: new texts arrive on the PC as they come in, and approved texts go out from the owner's real
number. The pairing keys are saved in `session.bin` in the data folder, encrypted with Windows DPAPI so only
the owner's Windows account on this PC can read them.

**Before pairing: stop every running textlink** (see troubleshooting.md, "Stop everything"). A running
textlink rewrites `session.bin` and undoes a new pairing.

## Option A: QR code

```powershell
cd <repo>\connector
.\textlink.exe pair
```

A QR code opens. On the phone: Google Messages > profile picture > **Device pairing** > **QR code scanner**.
Scan it. A new code appears every 30 seconds until it is scanned.

## Option B: Google account (emoji) pairing

Google is removing the QR scanner in some regions. Pair with the Google account instead:

```powershell
node connector\signin.mjs
```

A fresh Chrome window opens at messages.google.com with a throwaway profile. The owner signs in with the
Google account the phone uses. The script reads only the six sign-in cookies it needs into
`<data folder>\cookies.json`, closes the window and deletes the profile. It never prints cookie values.
Then:

```powershell
.\connector\textlink.exe pair --google "$env:LOCALAPPDATA\ClaudeAndroidTexting\cookies.json"
```

Tap the emoji it shows on the phone. The plain cookies file is deleted after pairing; the copy inside
`session.bin` is encrypted.

These cookies give full access to the Google account. Never paste them into a chat, an AI or a website, and
never print them.

## Run and check

```powershell
.\connector\textlink.exe run      # stays connected; Ctrl+C stops it
textassist live                   # paired, connected, last text
```

Ask Claude "what's my texting status?" any time.

## Keep it running

`scripts\textlink-forever.ps1` runs textlink, the sync loop and (if `relays.toml` exists) the relay watcher,
restarting each if it stops. Start it at sign-in, hidden:

```powershell
schtasks /Create /TN "Claude Texting Link" /SC ONLOGON /RL LIMITED /F /TR "powershell -WindowStyle Hidden -ExecutionPolicy Bypass -File <repo>\scripts\textlink-forever.ps1"
```

Set Windows Settings > System > Power > **When plugged in, put my device to sleep after: Never**. A sleeping
PC cannot see or send texts.

## Undo

- Stop all sending now: `textassist kill on`
- Unpair this PC: `.\connector\textlink.exe unpair`, then remove it under Google Messages > Device pairing.
- Remove the start-at-sign-in task: `schtasks /Delete /TN "Claude Texting Link" /F`
