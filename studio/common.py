"""Shared helpers: safe subprocess calls, atomic JSON, fingerprints, logging."""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import math
import os
import subprocess
import tempfile
from pathlib import Path

from .i18n import t as _t

SCHEMA_VERSION = "0.1"
TOOL_VERSION = "0.4.0"
RENDER_VERSION = "0.2.1"  # bump on any change of render logic -> invalidates segment cache (0.2.2, 0.3.0, 0.3.1: no change for existing timelines; arc_pitch is part of the clip key; 0.3.1 only resolves relative paths; 0.3.2 only adds the render manifest after the segments - keys and pixels unchanged; 0.3.3 does not touch the render)

VIDEO_EXT = {".mp4", ".mov", ".m4v"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".heic"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".oga", ".flac", ".opus"}

ASPECTS = {
    "16:9": (1920, 1080),
    "9:16": (1080, 1920),
    "1:1": (1080, 1080),
}


def tool(name: str) -> str:
    """ffmpeg / ffprobe: configured path (OAS_FFMPEG, studio_config.json) or PATH - see studio/config.py."""
    from .config import tool_path
    return tool_path(name)


def font_file() -> str:
    """Font file for drawtext labels (fontconfig is missing in the gyan.dev build -> explicit font file).
    0.3.3 used C:/Windows/Fonts/arial.ttf; the same file is found first on Windows. See studio/config.py."""
    from .config import font_file as _ff
    return _ff()


def now_iso() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


class Logger:
    def __init__(self, path: Path | None):
        self.path = path
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, msg: str) -> None:
        line = f"[{now_iso()}] {msg}"
        print(line, flush=True)
        if self.path:
            with open(self.path, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")


WINDOWS_CMDLINE_MAX = 32767  # CreateProcess limit in characters (WinError 206 above it)


def check_cmdline(args: list) -> None:
    """0.3.3 A: on Windows a too long command line fails inside CreateProcess with WinError 206 before the program
    runs. Say so in plain words (which program, how long) instead of a traceback."""
    if os.name != "nt":
        return
    n = len(subprocess.list2cmdline([str(a) for a in args]))
    if n > WINDOWS_CMDLINE_MAX:
        raise RuntimeError(_t("common.cmdline_too_long", program=Path(str(args[0])).name, n=n,
                              max=WINDOWS_CMDLINE_MAX))


def run(args: list[str], log: Logger | None = None, check: bool = True, cwd: Path | None = None,
        quiet: bool = False, text_mode: bool = True) -> subprocess.CompletedProcess:
    """Run a command as an argument list (never shell=True). text_mode=False -> bytes stdout."""
    check_cmdline(args)
    if log and not quiet:
        log.write("RUN " + subprocess.list2cmdline([str(a) for a in args]))
    kw = {"text": True, "encoding": "utf-8", "errors": "replace"} if text_mode else {}
    res = subprocess.run([str(a) for a in args], capture_output=True, cwd=str(cwd) if cwd else None, **kw)
    if check and res.returncode != 0:
        err = res.stderr if text_mode else res.stderr.decode("utf-8", "replace")
        tail = "\n".join(err.strip().splitlines()[-15:])
        raise RuntimeError(_t("common.command_failed", rc=res.returncode, program=args[0], tail=tail))
    return res


def write_json(path: Path, data) -> None:
    """Atomic UTF-8 JSON write (temp file in the same dir + os.replace)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def read_json(path: Path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def fingerprint(path: Path, chunk: int = 4 * 1024 * 1024) -> str:
    """Fast verified fingerprint: size + SHA256 of first/middle/last chunk.

    Full SHA256 of 1.7 GB 8K files is slow; this detects any truncation/rewrite at the ends
    and most in-place edits. Use full_sha256() for small files (photos, music)."""
    path = Path(path)
    size = path.stat().st_size
    h = hashlib.sha256()
    h.update(str(size).encode())
    with open(path, "rb") as fh:
        for off in sorted({0, max(0, size // 2 - chunk // 2), max(0, size - chunk)}):
            fh.seek(off)
            h.update(fh.read(chunk))
    return f"fp1:{size}:{h.hexdigest()}"


def full_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(block)
    return "sha256:" + h.hexdigest()


def file_identity(path: Path) -> str:
    path = Path(path)
    return full_sha256(path) if path.stat().st_size <= 64 * 1024 * 1024 else fingerprint(path)


def vfov_from_hfov(hfov: float, w: int, h: int) -> float:
    """Rectilinear vertical FOV for a given horizontal FOV and output size."""
    return math.degrees(2 * math.atan(math.tan(math.radians(hfov) / 2) * h / w))


def ff_escape(text: str) -> str:
    """Escape a value for use inside an ffmpeg filter option."""
    return text.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
