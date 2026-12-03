@echo off
rem Copy a shortcut to this file into your Startup folder (Win+R, shell:startup) to start the texting link at sign-in.
start "" /min powershell -WindowStyle Hidden -ExecutionPolicy Bypass -File "%~dp0textlink-forever.ps1"
