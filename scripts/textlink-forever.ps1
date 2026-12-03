# Keeps the live link running: textlink (talks to Google Messages), the sync loop (files new texts into
# the database) and, if relays.toml exists, the relay watcher. If one stops, it starts again after 30
# seconds. The kill switch still stops all sending.
#
# Run only ONE copy of this script. Two textlinks fight over the same pairing (session.bin).
$root = Split-Path $PSScriptRoot -Parent
$dataDir = if ($env:TEXTASSIST_HOME) { $env:TEXTASSIST_HOME } else { Join-Path $env:LOCALAPPDATA "ClaudeAndroidTexting" }
Start-Job -Name texting-sync -ScriptBlock {
    param($r)
    Set-Location $r
    while ($true) { python -m textassist.cli sync --watch; Start-Sleep -Seconds 30 }
} -ArgumentList $root | Out-Null
if (Test-Path (Join-Path $dataDir "relays.toml")) {
    Start-Job -Name relay-watch -ScriptBlock {
        param($r)
        Set-Location $r
        $env:PYTHONIOENCODING = "utf-8"
        while ($true) { python scripts/relay_watch.py; Start-Sleep -Seconds 60 }
    } -ArgumentList $root | Out-Null
}
while ($true) {
    & (Join-Path $root "connector\textlink.exe") run
    Start-Sleep -Seconds 30
}
