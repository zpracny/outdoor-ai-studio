"""Environment check (P2): Python, FFmpeg / ffprobe, the filters and encoders the tool uses, hardware
acceleration (real QSV test encode; the CPU path never needs it), font, configuration and folders.

`python run_studio.py doctor` prints a readable report and writes reports/hardware.json. Exit code 1 = a blocker
(missing ffmpeg/ffprobe, missing filter, unsupported Python, invalid configuration); warnings do not block."""
from __future__ import annotations

import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path

from . import config
from .common import TOOL_VERSION, RENDER_VERSION, now_iso, write_json
from .i18n import ids, lang, m as _m, t as _t

MIN_PYTHON = (3, 10)
# filters used by the tool (render, contact sheets, QA, frames, maps, audio)
FILTERS = ("v360", "sendcmd", "scale", "pad", "crop", "overlay", "gblur", "eq", "fps", "format", "split", "setpts",
           "tpad", "color", "concat", "loudnorm", "amix", "afade", "volume", "aresample", "atrim", "adelay", "apad",
           "anullsrc", "drawtext", "hstack", "vstack", "xstack", "select", "showinfo", "ebur128", "silencedetect")
# only for diagnostics (contact sheets, frame sheets, QA, analysis): missing = warning, not a blocker
DIAGNOSTIC_FILTERS = {"drawtext", "hstack", "vstack", "xstack", "select", "showinfo", "ebur128", "silencedetect"}
ENCODERS = ("libx264", "aac")


def _run(args: list[str], timeout: int = 60) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None


def _names(text: str) -> set[str]:
    out = set()
    for ln in text.splitlines():
        parts = ln.split()
        if len(parts) >= 2 and not ln.startswith(" ="):
            out.add(parts[1])
    return out


def _exc(exc: BaseException):
    """Text of a configuration error with its message id when it has one (P4.1)."""
    return _m(exc.id, **exc.params) if getattr(exc, "id", None) else str(exc)


def _finish(rep: dict) -> dict:
    """P4.1: machine-readable result and the message ids of the localized blockers / warnings."""
    rep["result"] = "missing_dependencies" if rep["blockers"] else "ok"
    rep["blockers_ids"] = ids(rep["blockers"])
    rep["warnings_ids"] = ids(rep["warnings"])
    rep["lang"] = lang()
    return rep


def check(qsv_test: bool = True) -> dict:
    """Environment report. blockers / warnings are texts in the CLI language; "result" ("ok" |
    "missing_dependencies"), "blockers_ids" and "warnings_ids" are the language-independent equivalents (P4.1)."""
    rep: dict = {"created": now_iso(), "tool_version": TOOL_VERSION, "render_version": RENDER_VERSION,
                 "tool_dir": str(config.ROOT), "platform": platform.platform(),
                 "machine": platform.machine(), "cpu_count": os.cpu_count(),
                 "blockers": [], "warnings": []}
    B, W = rep["blockers"], rep["warnings"]
    hw = os.environ.get("OAS_DOCTOR_HW")  # hardware facts from doctor.ps1 (CPU, RAM, GPU, disks)
    if hw:
        try:
            import json
            rep.update({k: v for k, v in json.loads(hw).items() if k not in rep})
        except ValueError:
            rep["warnings"].append(_m("doctor.hw_unreadable"))
    rep["python"] = {"version": platform.python_version(), "executable": sys.executable}
    if sys.version_info[:2] < MIN_PYTHON:
        B.append(_m("doctor.python_old", version=platform.python_version(), min=".".join(map(str, MIN_PYTHON))))
    if os.name != "nt":
        W.append(_m("doctor.platform_unverified"))
    try:
        rep["config"] = config.summary()
    except SystemExit as exc:
        B.append(_m("doctor.config_error", error=exc))
        rep["config"] = None
        return _finish(rep)
    tools = {}
    for name in ("ffmpeg", "ffprobe"):
        try:
            path = config.tool_path(name)
        except SystemExit as exc:
            B.append(_exc(exc))
            continue
        r = _run([path, "-hide_banner", "-version"])
        tools[name] = {"path": path, "version": r.stdout.splitlines()[0] if r and r.stdout else None}
        if not r or r.returncode != 0:
            B.append(_m("doctor.tool_fails", name=name, path=path))
    rep["tools"] = tools
    ff = tools.get("ffmpeg", {}).get("path")
    if ff:
        r = _run([ff, "-hide_banner", "-filters"])
        have = _names(r.stdout) if r else set()
        rep["filters_missing"] = [f for f in FILTERS if f not in have]
        for f in rep["filters_missing"]:
            (W if f in DIAGNOSTIC_FILTERS else B).append(
                _m("doctor.filter_missing_diag" if f in DIAGNOSTIC_FILTERS else "doctor.filter_missing", name=f))
        r = _run([ff, "-hide_banner", "-encoders"])
        have = _names(r.stdout) if r else set()
        rep["encoders_missing"] = [e for e in ENCODERS if e not in have]
        for e in rep["encoders_missing"]:
            B.append(_m("doctor.encoder_missing", name=e))
        r = _run([ff, "-hide_banner", "-hwaccels"])
        hw = [x.strip() for x in (r.stdout.splitlines()[1:] if r else []) if x.strip()]
        qsv = {"hwaccels": hw, "h264_qsv_listed": "h264_qsv" in have, "encode_test": None}
        if qsv_test and qsv["h264_qsv_listed"]:
            with tempfile.TemporaryDirectory(prefix="oas_qsv_") as td:
                out = Path(td) / "qsv.mp4"
                r = _run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1280x720:d=1", "-c:v",
                          "h264_qsv", str(out)])
                qsv["encode_test"] = bool(r and r.returncode == 0 and out.exists() and out.stat().st_size > 0)
        rep["hardware_acceleration"] = qsv
        rep["hwaccel_setting"] = config.hwaccel()
        if not qsv["encode_test"]:
            W.append(_m("doctor.no_qsv"))
    try:
        rep["font"] = {"path": config.font_file(), "source": config.resolve("font_file")[1]}
        if Path(rep["font"]["path"]).name.lower() != "arial.ttf":
            W.append(_m("doctor.font_not_arial", name=Path(rep["font"]["path"]).name))
    except SystemExit as exc:
        rep["font"] = None
        W.append(_m("doctor.no_font", error=exc))
    pd = config.projects_dir(required=False)
    rep["projects_dir"] = str(pd) if pd else None
    if pd is None:
        W.append(_m("doctor.projects_unset"))
    elif not pd.is_dir():
        W.append(_m("doctor.projects_missing", path=pd))
    from . import profile  # P3: a broken profile is a warning (the film tools work without it), never a blocker
    try:
        data, pf, psrc = profile.load()
        rep["profile"] = {"file": str(pf) if pf else None, "source": psrc,
                          "language": (data or {}).get("language")}
    except SystemExit as exc:
        rep["profile"] = {"file": None, "source": "error", "error": str(exc)}  # P4.1: machine value (was "chyba")
        W.append(_m("doctor.profile_unusable", error=exc))
    return _finish(rep)


def text(rep: dict) -> str:
    from . import profile
    ln = [_t("doctor.title", version=rep["tool_version"], render=rep["render_version"]),
          _t("doctor.line.tool", path=rep["tool_dir"]),
          _t("doctor.line.python", version=rep["python"]["version"], exe=rep["python"]["executable"])]
    cfg = rep.get("config") or {}
    ln.append(_t("doctor.line.config", file=cfg.get("config_file") or _t("doctor.config_none")))
    for name, tl in (rep.get("tools") or {}).items():
        ln.append(f"  {name}:  {tl['path']}  [{(tl['version'] or '?')[:60]}]")
    if "filters_missing" in rep:
        ln.append(_t("doctor.line.filters_ok") if not rep["filters_missing"] else
                  _t("doctor.line.filters_missing", names=", ".join(rep["filters_missing"])))
    hw = rep.get("hardware_acceleration")
    if hw:
        test = {True: "doctor.qsv_test.ok", False: "doctor.qsv_test.failed", None: "doctor.qsv_test.not_run"}
        ln.append(_t("doctor.line.qsv", listed=_t("doctor.yes" if hw["h264_qsv_listed"] else "doctor.no"),
                     test=_t(test[hw["encode_test"]]), hw=rep.get("hwaccel_setting") or _t("doctor.cpu_only")))
    f = rep.get("font")
    ln.append(_t("doctor.line.font", font=_t("doctor.font_value", path=f["path"], source=config.source_text(f["source"]))
                 if f else _t("doctor.font_none")))
    ln.append(_t("doctor.line.projects", path=rep.get("projects_dir") or config.source_text(config.SOURCE_UNSET)))
    pr = rep.get("profile") or {}
    shown = pr.get("file") or (profile.source_text(pr["source"]) if pr.get("source") else "–")
    ln.append(_t("doctor.line.profile_lang", profile=shown, lang=pr["language"]) if pr.get("language")
              else _t("doctor.line.profile", profile=shown))
    for w in rep["warnings"]:
        ln.append(_t("doctor.warning", text=w))
    for b in rep["blockers"]:
        ln.append(_t("doctor.blocker", text=b))
    ln.append(_t("doctor.result_ok") if not rep["blockers"] else _t("doctor.result_missing"))
    return "\n".join(ln)


def main(out: Path | None, qsv_test: bool = True, as_json: bool = False) -> int:
    rep = check(qsv_test)
    if out:
        write_json(out, rep)
    if as_json:
        import json
        print(json.dumps(rep, ensure_ascii=False, indent=1))
    else:
        print(text(rep))
        if out:
            print(f"-> {out}")
    return 1 if rep["blockers"] else 0
