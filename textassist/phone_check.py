"""Phase 1 phone check: counts and settings only, never message text, names or numbers.

Every query asks only for the `_id` column, and only the number of rows is kept.
"""

from __future__ import annotations

import re
import shutil
import subprocess


def _adb(args: list[str], timeout: int = 60) -> tuple[int, str]:
    try:
        p = subprocess.run(["adb", *args], capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr)
    except subprocess.TimeoutExpired:
        return 1, "timed out"


def _count(uri: str, where: str | None = None) -> int | str:
    cmd = f"content query --uri {uri} --projection _id" + (f" --where \"{where}\"" if where else "")
    code, out = _adb(["shell", cmd])
    if code != 0 or "Error" in out or "Exception" in out:
        first = next((ln for ln in out.splitlines() if ln.strip()), "error")
        return f"not readable ({first.strip()[:120]})"
    return len(re.findall(r"^Row: ", out, flags=re.M))


def run_check() -> dict:
    if not shutil.which("adb"):
        return {"ok": False, "error": "adb is not on PATH."}
    code, out = _adb(["devices"])
    devices = [ln.split()[0] for ln in out.splitlines()[1:] if ln.strip().endswith("device")]
    if not devices:
        unauthorized = "unauthorized" in out
        return {"ok": False, "error": "Phone shows 'unauthorized': unlock it and tap Allow." if unauthorized
                else "No phone connected. Plug it in with USB debugging on."}
    if len(devices) > 1:
        return {"ok": False, "error": "More than one device connected. Unplug the others."}
    prop = lambda k: _adb(["shell", "getprop", k])[1].strip()  # noqa: E731
    _, role = _adb(["shell", "cmd", "role", "get-role-holders", "android.app.role.SMS"])
    _, pkg = _adb(["shell", "dumpsys", "package", "com.google.android.apps.messaging"])
    ver = re.search(r"versionName=(\S+)", pkg)
    return {
        "ok": True,
        "model": prop("ro.product.model"),
        "android": prop("ro.build.version.release"),
        "build": prop("ro.build.id"),
        "security_patch": prop("ro.build.version.security_patch"),
        "default_sms_app": role.strip() or "unknown",
        "google_messages_version": ver.group(1) if ver else "not found",
        "sms_rows": _count("content://sms"),
        "sms_inbox_rows": _count("content://sms/inbox"),
        "sms_sent_rows": _count("content://sms/sent"),
        "mms_rows": _count("content://mms"),
        "mms_restricted_rows": _count("content://mms", "restricted=1"),
        "note": "Counts as seen by adb's shell user. Restricted (encrypted RCS) rows may be hidden from it.",
    }
