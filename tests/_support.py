"""Test categories (P2). Every skipped test says WHY, prefixed with its category:

  [A] runs anywhere with Python only (no marker)
  [B] internal regression - needs the private reference projects / private reports of the original computer
  [C] needs real external tools: FFmpeg + ffprobe (and a font for the labels of contact / QA sheets)

OAS_TESTS_PUBLIC=1 simulates a public copy: [B] tests are skipped even if the private data exist here.
A skipped test is NOT a passed test - tools/run_tests.py counts them separately."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio import config  # noqa: E402

# Canonical temporary folder (CI regression P6): on a Windows runner TEMP is an 8.3 short path
# (C:\\Users\\RUNNER~1\\...) while the toolkit reports resolved long paths. Tests compare against the canonical
# form; the media policy tests (tests/test_media_guard.py, no _support import) keep the raw TEMP on purpose and
# MG19 checks short names explicitly.
import tempfile  # noqa: E402

tempfile.tempdir = os.path.realpath(tempfile.gettempdir())


def public_mode() -> bool:
    return os.environ.get("OAS_TESTS_PUBLIC") == "1"


def _media_tools_missing() -> str | None:
    missing = []
    for name in ("ffmpeg", "ffprobe"):
        try:
            config.tool_path(name)
        except SystemExit:
            missing.append(name)
    try:
        config.font_file()
    except SystemExit:
        missing.append("font (OAS_FONT_FILE)")
    return ", ".join(missing) or None


_MISSING = _media_tools_missing()
requires_ffmpeg = unittest.skipIf(bool(_MISSING), f"[C] requires external tools – missing: {_MISSING}")


def private_projects_dir() -> Path | None:
    """[B] reference projects of the original computer (OAS_PROJECTS_DIR / studio_config.json / sibling folder)."""
    if public_mode():
        return None
    try:
        p = config.projects_dir(required=False)
    except SystemExit:
        return None
    return p if p and p.is_dir() else None


def private_file(rel: str) -> Path | None:
    """[B] private report shipped only in the private repository (e.g. the T01–T03 remeasurement)."""
    p = ROOT / rel
    return None if public_mode() or not p.exists() else p


def private_profile_dir() -> Path | None:
    """[B] the owner's personal profile and private knowledge (profiles/personal/, private repository only)."""
    p = ROOT / "profiles" / "personal"
    return None if public_mode() or not (p / "profile.json").is_file() else p


SKIP_B_PROFILE = ("[B] the private personal profile profiles/personal/ is not available (deliberately missing in a "
                  "public copy)")
SKIP_B_PROJECTS = ("[B] internal regression: the reference projects are not available "
                   "(OAS_PROJECTS_DIR / studio_config.json → projects_dir; deliberately missing in a public copy)")
SKIP_B_REPORT = "[B] internal regression: the private report {rel} is missing (not part of the public copy)"


def rmtree_all(path) -> None:
    """Remove a test's temporary folder completely (P2 closure). The tool marks archived render snapshots
    (render/<name>/timeline.json) read-only on purpose; on Windows shutil.rmtree cannot delete such files, so
    the old ignore_errors=True left folders behind in %TEMP%. Only the test's own temporary folder is touched."""
    import shutil
    import stat

    def _retry(func, p, _exc):
        try:
            os.chmod(p, stat.S_IWRITE | stat.S_IREAD)
            func(p)
        except OSError:
            pass

    if path and os.path.exists(path):
        if sys.version_info >= (3, 12):
            shutil.rmtree(path, onexc=_retry)
        else:
            shutil.rmtree(path, onerror=_retry)


# ---------------------------------------------------------------- P4.1 localization helpers
def msg_ids(items) -> list:
    """Message ids of localized texts: i18n.Msg / InputError (.id), finding dicts ("msg_id") and {"id": …} records.
    Tests check ids, not wording, so they pass in every CLI language."""
    out = []
    for x in items or []:
        if isinstance(x, dict):
            out.append(x.get("msg_id") or x.get("id"))
        else:
            out.append(getattr(x, "id", None))
    return out


def tr(msg_id: str, **params) -> str:
    """The message as the CLI shows it in the current language (for checking printed output)."""
    from studio.i18n import t
    return t(msg_id, **params)


def tr_all(msg_id: str, **params) -> tuple:
    """The message in every supported language - for output of a subprocess whose language may differ from the
    test process (e.g. a copied tool folder without the owner's configuration)."""
    from studio.i18n import LANGS, tl
    return tuple(tl(lang, msg_id, **params) for lang in LANGS)
