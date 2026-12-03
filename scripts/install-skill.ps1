# Copies the android-texting skill into your Claude Code user skills folder, so every project can use it.
$src = Join-Path (Split-Path $PSScriptRoot -Parent) "skill\android-texting"
$dst = Join-Path $HOME ".claude\skills\android-texting"
New-Item -ItemType Directory -Force (Split-Path $dst -Parent) | Out-Null
if (Test-Path $dst) { Remove-Item -Recurse -Force $dst }
Copy-Item -Recurse $src $dst
Write-Host "Installed the android-texting skill to $dst"
