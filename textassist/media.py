"""Photos, voice memos and screen recordings people text you, turned into something Claude can read.

Everything runs on this PC: voice memos are transcribed with faster-whisper (no upload), and videos become
one picture of evenly spaced frames with ffmpeg. textlink saves attachments to live/media/<message id>-<n>.<ext>.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

AUDIO = {".amr", ".m4a", ".mp3", ".aac", ".ogg", ".opus", ".wav", ".3gp"}
VIDEO = {".mp4", ".mov", ".webm", ".3gpp"}
IMAGE = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic"}

_models: dict[str, object] = {}


def kind(path: Path | str) -> str:
    ext = Path(path).suffix.lower()
    if ext in AUDIO:
        return "voice memo"
    if ext in VIDEO:
        return "screen recording"
    if ext in IMAGE:
        return "photo"
    return "file"


def files_for(media_dir: Path, dedupe_key: str) -> list[Path]:
    """The saved attachment for one message. textlink may save a small preview (-0) and the full file (-1);
    keep the biggest."""
    mid = re.sub(r"[^A-Za-z0-9._-]+", "_", dedupe_key.split(":", 1)[-1])
    files = sorted(media_dir.glob(f"{mid}-*"))
    return [max(files, key=lambda p: (p.stat().st_size, p.name))] if files else []


def ffmpeg() -> str:
    return shutil.which("ffmpeg") or "ffmpeg"


def transcribe(path: Path, workdir: Path, model: str = "small.en", runner=subprocess.run) -> str:
    """Voice memo to text, locally. Returns "" when faster-whisper or ffmpeg is missing or it fails."""
    try:
        from faster_whisper import WhisperModel  # optional: pip install faster-whisper
    except ImportError:
        return ""
    workdir.mkdir(parents=True, exist_ok=True)
    wav = workdir / (path.stem + ".wav")
    try:
        runner([ffmpeg(), "-v", "error", "-y", "-i", str(path), "-ar", "16000", "-ac", "1", str(wav)],
               check=True, capture_output=True, timeout=120)
        if model not in _models:
            _models[model] = WhisperModel(model, device="cpu", compute_type="int8")
        segs, _ = _models[model].transcribe(str(wav))
        return " ".join(s.text.strip() for s in segs).strip()
    except Exception:  # noqa: BLE001  (a bad file must not stop the watcher)
        return ""
    finally:
        wav.unlink(missing_ok=True)


def frame_grid(path: Path, outdir: Path, runner=subprocess.run) -> Path | None:
    """One 4x3 picture of frames taken every 2 seconds, so Claude can see what a screen recording shows."""
    outdir.mkdir(parents=True, exist_ok=True)
    out = outdir / (path.stem + "-grid.jpg")
    try:
        runner([ffmpeg(), "-v", "error", "-y", "-i", str(path), "-vf", "fps=1/2,scale=360:-1,tile=4x3",
                "-frames:v", "1", str(out)], check=True, capture_output=True, timeout=120)
        return out
    except Exception:  # noqa: BLE001
        return None
