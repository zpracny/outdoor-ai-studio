"""Dense contact sheet of a finished video: frames at a fixed interval, each labelled with its real timestamp.

Used by video-quality-control to check camera moves, framing at the cut points and short glitches that the 2 s QA
sheet misses (T01: ruční ffmpeg fps=4,tile). One ffmpeg pass per page on a small proxy -> cheap on iGPU/CPU.

    python run_studio.py frames <video> [--interval 0.25] [--start s] [--end s] [--cols 8] [--rows 8] [--width 320]
                                        [--out path.jpg]

Frame choice: the decoded frame nearest to each grid time start + k*interval (select on the real frame time, so
the label is the time of the frame actually shown, not a resampled grid). Never overwrites: an existing sheet
gets _v2, _v3 ... (all pages of one call share the suffix)."""
from __future__ import annotations

import json
import math
import re
import subprocess
from pathlib import Path

from .common import font_file, ff_escape
from .i18n import t as _t


def _bin(name: str) -> str:
    """Configured / PATH ffmpeg or ffprobe; the bare name when not found (the call then fails as in 0.3.3)."""
    from .config import resolve
    v, _ = resolve(name)
    return str(v) if v else name


def probe(video: Path) -> dict:
    r = subprocess.run([_bin("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height,avg_frame_rate,r_frame_rate:stream_side_data=rotation:stream_tags=rotate"
                        ":format=duration", "-of", "json", str(video)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(_t("frames.ffprobe_failed", video=video, err=r.stderr.strip()[:300]))
    d = json.loads(r.stdout)
    s = d["streams"][0]
    w, h = int(s["width"]), int(s["height"])
    rot = 0
    for sd in s.get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = int(float(sd["rotation"]))
    rot = rot or int(float((s.get("tags") or {}).get("rotate", 0)))
    if abs(rot) % 180 == 90:  # ffmpeg auto-rotates on decode -> displayed size
        w, h = h, w

    def rate(v):
        try:
            a, b = v.split("/")
            return float(a) / float(b) if float(b) else 0.0
        except (AttributeError, ValueError):
            return 0.0
    fps = rate(s.get("avg_frame_rate")) or rate(s.get("r_frame_rate")) or 30.0
    return {"width": w, "height": h, "fps": fps, "duration": float(d.get("format", {}).get("duration") or 0.0)}


def video_id(video: Path) -> dict:
    """Identity of one rendered file: a re-render to the same path is a different video (size / mtime).
    0.3.2: + content fingerprint, so a renamed / copied video keeps its sheets and checks (renders.same_video)."""
    from .renders import video_identity
    d = video_identity(video)
    d.pop("name", None)
    return d


def sidecar_path(sheet: Path) -> Path:
    return Path(sheet).with_name(Path(sheet).stem + ".sheet.json")


def write_sidecar(sheet: Path, video: Path, start: float, end: float, interval: float, kind: str) -> Path:
    """0.3.1 C: proof that a contact sheet was made from THIS render (path + size + mtime of the video)."""
    from .common import now_iso
    from .renders import link
    p = sidecar_path(sheet)
    vid = video_id(video)
    proj = Path(video).resolve().parent.parent
    rid = link(proj, video, "sheets", {"sheet": str(Path(sheet).resolve()), "kind": kind, "start": round(start, 3),
                                       "end": round(end, 3), "interval": interval}) \
        if Path(video).resolve().parent.name == "output" and (proj / "project.json").exists() else None
    p.write_text(json.dumps({"sheet": str(Path(sheet).resolve()), "video": vid, "render_id": rid,
                             "start": round(start, 3), "end": round(end, 3), "interval": interval, "kind": kind,
                             "created": now_iso()}, ensure_ascii=False, indent=1), encoding="utf-8")
    return p


def read_sidecar(sheet: Path) -> dict | None:
    p = sidecar_path(sheet)
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def default_out(video: Path, interval: float) -> Path:
    """<project>/qa/ when the video sits in <project>/output/, else next to the video."""
    video = Path(video)
    base = video.parent.parent / "qa" if video.parent.name == "output" else video.parent
    return base / f"{video.stem}_frames_{interval:g}s.jpg"


def _page_paths(out: Path, pages: int) -> list[Path]:
    def names(suffix: str) -> list[Path]:
        if pages == 1:
            return [out.with_name(f"{out.stem}{suffix}{out.suffix}")]
        return [out.with_name(f"{out.stem}{suffix}_p{i + 1:02d}{out.suffix}") for i in range(pages)]
    cand, n = names(""), 2
    while any(p.exists() for p in cand):
        cand, n = names(f"_v{n}"), n + 1
    return cand


def grid_times(start: float, end: float, interval: float) -> list[float]:
    n = max(0, math.ceil((end - start) / interval - 1e-6))
    return [round(start + k * interval, 4) for k in range(n)]


def dense_sheet(video: Path, interval: float = 1.0, start: float = 0.0, end: float | None = None, cols: int = 8,
                rows: int = 8, width: int = 320, out: Path | None = None) -> dict:
    video = Path(video)
    if not video.exists():
        raise FileNotFoundError(video)
    info = probe(video)
    period = 1.0 / info["fps"]
    if interval < period - 1e-9:
        raise ValueError(_t("frames.interval_too_short", interval=interval, period=period))
    end = info["duration"] if end is None else min(end, info["duration"])
    if start < 0 or end <= start:
        raise ValueError(_t("frames.invalid_range", start=start, end=end, duration=info["duration"]))
    times = grid_times(start, end, interval)
    tile_w = max(16, int(width) // 2 * 2)
    tile_h = max(16, int(round(tile_w * info["height"] / info["width"] / 2)) * 2)
    per_page = cols * rows
    pages = [times[i:i + per_page] for i in range(0, len(times), per_page)]
    paths = _page_paths(Path(out) if out else default_out(video, interval), len(pages))
    paths[0].parent.mkdir(parents=True, exist_ok=True)
    half = period / 2
    font = ff_escape(font_file())
    fsize = max(10, tile_h // 9)
    shown: list[float] = []  # source time of every frame actually placed on the sheets (= its label)
    for page, path in zip(pages, paths):
        t0, n = page[0], len(page)
        c, r = min(cols, n), math.ceil(n / min(cols, n))
        # input seek to just before the page; t restarts at 0 there -> offset to show source time
        seek = max(0.0, t0 - half)
        span = page[-1] - t0 + 2 * period
        last = page[-1] - seek + half  # frames after the last grid time of the page never get in
        sel = (f"select='lt(mod(t+{seek - t0 + half:.6f}\\,{interval:.6f})\\,{period - 1e-4:.6f})"
               f"*lt(t\\,{last:.6f})'")
        vf = (f"{sel},scale={tile_w}:{tile_h}:flags=bilinear,"
              f"drawtext=fontfile='{font}':text='%{{pts\\:hms\\:{seek:.6f}}}':x=4:y=4:fontsize={fsize}:"
              f"fontcolor=yellow:box=1:boxcolor=black@0.6,showinfo,tile={c}x{r}")
        cmd = [_bin("ffmpeg"), "-v", "info", "-hide_banner", "-nostdin", "-ss", f"{seek:.6f}", "-t", f"{span:.6f}", "-i", str(video),
               "-vf", vf, "-frames:v", "1", "-fps_mode", "passthrough", "-q:v", "3", "-update", "1", str(path)]
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if res.returncode != 0 or not path.exists():
            raise RuntimeError(_t("frames.page_failed", page=path.name, err=res.stderr.strip()[-500:]))
        shown += [round(float(x) + seek, 4) for x in re.findall(r"showinfo.*?pts_time:\s*([-\d.]+)", res.stderr)]
        write_sidecar(path, video, page[0], min(end, page[-1] + interval), interval,
                      "dense" if interval <= 0.5 else "overview")
    return {"video": str(video), "interval": interval, "start": start, "end": round(end, 3), "frames": len(times),
            "timestamps": times, "frame_times": shown, "pages": [str(p) for p in paths], "tile": [tile_w, tile_h],
            "cols": cols, "rows": rows}


# ---------------------------------------------------------------- track sheet (0.3.0, temporal annotations)

# 0.3.3 A: Windows CreateProcess refuses a command line over 32 767 characters (WinError 206, T06: 9 times over the
# full sphere). Every row of a track sheet carries ~19 drawtext filters with the full font path, so the command is
# measured before it runs and the rows are rendered in batches that fit, then stacked in their original order.
CMDLINE_LIMIT = 30000          # characters, with a margin below the Windows limit
MAX_TRACK_INPUTS = 24          # at most this many decoded sources in one FFmpeg run (memory), on every platform


def cmdline_length(cmd: list[str]) -> int:
    return len(subprocess.list2cmdline([str(c) for c in cmd]))


def _track_geometry(yaw_range, pitch_range, step, tile_w):
    y0, y1 = yaw_range
    if y1 <= y0:
        y1 += 360.0
    p0, p1 = pitch_range
    W = 3840  # working equirect width
    px = W / 360.0
    cw, ch = int(round((y1 - y0) * px)) // 2 * 2, int(round((p1 - p0) * px)) // 2 * 2
    cx, cy = int(round((y0 + 180.0) * px)), int(round((90.0 - p1) * px))
    th = int(round(tile_w * ch / cw)) // 2 * 2
    return {"y0": y0, "y1": y1, "p0": p0, "p1": p1, "W": W, "H": W // 2, "cw": cw, "ch": ch, "cx": cx, "cy": cy,
            "th": th, "step": step, "tile_w": tile_w}


def _track_cmd(src: Path, times: list[float], out: Path, g: dict) -> list[str]:
    """One FFmpeg run: one labelled row per time, stacked top to bottom in the given order."""
    y0, y1, p0, p1, step, tile_w, th = g["y0"], g["y1"], g["p0"], g["p1"], g["step"], g["tile_w"], g["th"]
    font = ff_escape(font_file())
    fs = max(12, tile_w // 60)
    cmd = [_bin("ffmpeg"), "-v", "error", "-hide_banner", "-nostdin"]
    for t in times:
        cmd += ["-ss", f"{t:.3f}", "-i", str(src)]
    lines_v = []
    a = math.ceil(y0 / step) * step
    while a <= y1 + 1e-6:
        lines_v.append(a)
        a += step
    lines_h = []
    b = math.ceil(p0 / step) * step
    while b <= p1 + 1e-6:
        lines_h.append(b)
        b += step
    sx = tile_w / (y1 - y0)
    sy = th / (p1 - p0)
    parts = []
    for i, t in enumerate(times):
        # wrap around the seam: put the equirect twice side by side, then crop
        f = (f"[{i}:v]scale={g['W']}:{g['H']},split[a{i}][b{i}];[a{i}][b{i}]hstack,crop={g['cw']}:{g['ch']}:{g['cx']}:{g['cy']},"
             f"scale={tile_w}:{th}")
        for yv in lines_v:
            x = int(round((yv - y0) * sx))
            lab = int(((yv + 180) % 360) - 180)
            f += (f",drawbox=x={max(0, x - 1)}:y=0:w=2:h={th}:color=cyan@0.7:t=fill,"
                  f"drawtext=fontfile='{font}':text='{lab}':x={min(tile_w - 40, x + 3)}:y={th - fs - 4}:fontsize={fs}:"
                  f"fontcolor=cyan:box=1:boxcolor=black@0.5")
        for pv in lines_h:
            yy = int(round((p1 - pv) * sy))
            f += (f",drawbox=x=0:y={max(0, yy - 1)}:w={tile_w}:h=2:color=magenta@0.6:t=fill,"
                  f"drawtext=fontfile='{font}':text='p{int(pv)}':x=4:y={min(th - fs - 2, yy + 3)}:fontsize={fs}:"
                  f"fontcolor=magenta:box=1:boxcolor=black@0.5")
        f += (f",drawtext=fontfile='{font}':text='t {t:.2f} s':x=({tile_w}-tw)/2:y=4:fontsize={fs + 4}:"
              f"fontcolor=yellow:box=1:boxcolor=black@0.7[v{i}]")
        parts.append(f)
    fc = ";".join(parts) + ";" + "".join(f"[v{i}]" for i in range(len(times))) + (
        f"vstack=inputs={len(times)}" if len(times) > 1 else "null")
    q = ["-q:v", "3"] if out.suffix.lower() in (".jpg", ".jpeg") else []
    return cmd + ["-filter_complex", fc, "-frames:v", "1", *q, str(out)]


def plan_track_batches(src: Path, times: list[float], out: Path, g: dict, limit: int | None = None,
                       max_inputs: int | None = None) -> list[list[float]]:
    """Split the times (order kept) into the fewest consecutive batches whose FFmpeg command fits the limit."""
    limit = CMDLINE_LIMIT if limit is None else limit
    max_inputs = MAX_TRACK_INPUTS if max_inputs is None else max_inputs
    batches, cur = [], []
    for t in times:
        trial = cur + [t]
        if cur and (len(trial) > max_inputs or cmdline_length(_track_cmd(src, trial, out, g)) > limit):
            batches.append(cur)
            cur = [t]
        else:
            cur = trial
    if cur:
        batches.append(cur)
    for b in batches:
        n = cmdline_length(_track_cmd(src, b, out, g))
        if n > limit:  # a single row that does not fit (absurd grid density) - say so instead of WinError 206
            raise RuntimeError(_t("frames.track_cmd_too_long", n=n, limit=limit))
    return batches


def _run_track(cmd: list[str], out: Path, times: list[float], src: Path) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0 or not out.exists():
        # 0.3.1: T03 - a parallel run failed with an empty stderr; give the facts needed for diagnosis
        err = r.stderr.strip()[-300:] or _t("frames.stderr_empty")
        raise RuntimeError(_t("frames.track_failed_output_exists" if out.exists() else "frames.track_failed_no_output",
                              code=r.returncode, n=len(times), src=src.name, err=err))


def track_sheet(src: Path, times: list[float], out: Path, yaw_range: tuple[float, float] = (-180.0, 180.0),
                pitch_range: tuple[float, float] = (-60.0, 60.0), step: float = 30.0, tile_w: int = 960) -> dict:
    """Equirectangular frames of a 360 source at the given SOURCE times, cropped to a yaw/pitch window, with a
    labelled yaw/pitch grid -> object positions on the sphere are read directly (no 'view yaw -> sphere yaw'
    conversion, a known calibration error source). Convention = v360: yaw 0 = centre of the equirect, yaw grows
    to the right, pitch up. One row per time, labelled with the source time. Never overwrites (_v2 ...).
    0.3.3: a command that would be too long for Windows (or too many sources) is split into batches of rows that
    are stacked afterwards in the same order -> same sheet, `batches` says how many runs it took."""
    import shutil
    import os
    src, out = Path(src), Path(out)
    g = _track_geometry(yaw_range, pitch_range, step, tile_w)
    k = 2
    while out.exists():
        out = out.with_name(f"{out.stem.split('_v')[0]}_v{k}{out.suffix}")
        k += 1
    out.parent.mkdir(parents=True, exist_ok=True)
    batches = plan_track_batches(src, times, out, g)
    if len(batches) == 1:
        _run_track(_track_cmd(src, times, out, g), out, times, src)
    else:
        tmp = out.parent / f"_tmp_track_{os.getpid()}_{out.stem}"
        tmp.mkdir(parents=True, exist_ok=True)
        try:
            parts = []
            for i, b in enumerate(batches):
                pth = tmp / f"rows_{i:02d}.png"  # lossless intermediate -> one JPEG encoding as before
                _run_track(_track_cmd(src, b, pth, g), pth, b, src)
                parts.append(pth)
            cmd = [_bin("ffmpeg"), "-v", "error", "-hide_banner", "-nostdin"]
            for pth in parts:
                cmd += ["-i", str(pth)]
            cmd += ["-filter_complex", "".join(f"[{i}:v]" for i in range(len(parts))) + f"vstack=inputs={len(parts)}",
                    "-frames:v", "1", "-q:v", "3", str(out)]
            _run_track(cmd, out, times, src)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)  # only our own temporary folder
    return {"out": str(out), "times": times, "yaw_range": [g["y0"], g["y1"]], "pitch_range": [g["p0"], g["p1"]],
            "step": step, "tile": [tile_w, g["th"]], "batches": len(batches)}
