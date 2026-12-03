"""Hand an approved draft to the phone over USB.

This opens Google Messages on the phone with the recipient and text filled in, using Android's standard
SENDTO intent. Google Messages then sends it as RCS or SMS, in the right conversation. You still tap Send.
Nothing here can send without the phone in your hand.
"""

from __future__ import annotations

import shlex
import shutil
import subprocess

GOOGLE_MESSAGES = "com.google.android.apps.messaging"


def build_command(number: str, body: str, adb: str = "adb") -> list[str]:
    # adb joins its arguments into one shell line on the phone, so the phone-side part is quoted as one string.
    device = " ".join([
        "am", "start", "-a", "android.intent.action.SENDTO",
        "-d", shlex.quote(f"smsto:{number}"),
        "--es", "sms_body", shlex.quote(body),
        "-p", GOOGLE_MESSAGES,
    ])
    return [adb, "shell", device]


def run(cmd: list[str], runner=None, timeout: int = 20) -> dict:
    if runner is not None:
        return runner(cmd)
    if not shutil.which(cmd[0]):
        return {"ok": False, "error": "adb not found on PATH."}
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "adb timed out. Is the phone plugged in and unlocked?"}
    out = (p.stdout + p.stderr).strip()
    ok = p.returncode == 0 and "Error" not in out and "Exception" not in out
    return {"ok": ok, "output": out[-500:], **({} if ok else {"error": out[-500:] or f"exit {p.returncode}"})}
