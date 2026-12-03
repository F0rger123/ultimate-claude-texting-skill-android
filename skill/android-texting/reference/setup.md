# Setup from nothing

Needs: Windows 10/11, Python 3.11+, Go 1.27+ (to build textlink), Node 18+ (only for Google-account
pairing), an Android phone with Google Messages as its texting app. Optional: ffmpeg and
`pip install faster-whisper` for voice memos and screen recordings.

Ask the owner first:

1. Is this your own phone and your own messages? Only ever set this up for the phone's owner.
2. Do you want to try it with made-up demo data first?
3. Which number may receive test texts? (Only that number until they say otherwise.)
4. Should Claude draft replies at all, or only search and summarize? (Default: only search.)

## Steps

```powershell
cd <repo>
pip install -e .                      # add [media] for voice memos: pip install -e .[media]
textassist init                       # creates the data folder and config.toml, prints their paths
python -m unittest discover -s tests  # must print OK
cd connector; go build -o textlink.exe .; cd ..
```

Check it worked:

- tests print `OK`
- `textassist status` shows `"mode": "READ_ONLY"` and `"kill_switch": false`
- `connector\textlink.exe` exists

Demo without a phone: `$env:TEXTASSIST_HOME = "$env:TEMP\textassist-demo"; textassist demo; textassist unanswered`.
Remove the variable afterwards (`Remove-Item Env:TEXTASSIST_HOME`).

## Install the skill

So Claude Code finds it in every project:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install-skill.ps1
```

The MCP server (`android-texting`) loads when Claude Code is opened in `<repo>` (from `.mcp.json`). To use
it from anywhere: `claude mcp add android-texting --scope user -- python -m textassist.cli mcp` (run inside
`<repo>` after `pip install -e .`).

## Next

Pair the phone: [pairing.md](pairing.md). Keep it running: the last section of pairing.md.
