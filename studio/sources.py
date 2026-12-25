"""Incomplete 360 recordings (0.3.2 E) - a WARNING signal plus experimental diagnostics, never a decision.

Field test T04: 780 and 786 are 2880x1440 next to 7680x3840 clips of the same trip (same bitrate ~19.7-20 MB/s);
only a ~100 deg sector is sharp, the rest is smeared stripes. Ingest reported them as video_360 / high.

1. resolution_outlier (metadata, cheap): a 360 media with fewer pixels than the most common 360 resolution of the
   same kind in the source folder gets `projection_warning`. It is a reason to LOOK (`stills --views` /
   `stills --ring`), not a proof of an incomplete recording - lower resolution can be a legitimate export.
   No factor / threshold: "lower than typical" is the whole criterion; typical = a resolution shared by >= 2 files.
2. sector_profile (experimental, 0.3.2): gradient anisotropy gx^2/gy^2 of 6 flat sectors (60 deg, pitch -10) on a few
   frames. Smeared stripes are strongly directional. Measured on T04 (one frame each): incomplete 780 / 786 spread
   max/min 4.1x / 3.1x, complete 784 / 787 1.3x / 1.2x; FFmpeg blurdetect and Laplacian variance did NOT separate
   them (scene content dominates). Only 2 + 2 files -> no threshold, no automatic exclusion, no restriction of camera
   directions. Values are stored in analysis/sector_profiles.json for future calibration; the sector itself must be
   verified visually."""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from .common import TOOL_VERSION, Logger, now_iso, read_json, run, tool, write_json
from .i18n import m as _m, record, t as _t

SECTOR_YAWS = (-150, -90, -30, 30, 90, 150)
SECTOR_PX = 200
SECTOR_PITCH = -10.0


def resolution_outliers(media: dict) -> list[dict]:
    """Mark 360 media below the typical 360 resolution of the folder (per kind). Returns the warnings."""
    out = []
    for kind in ("video_360", "photo_360"):
        recs = [r for r in media["media"] if r.get("kind") == kind and r.get("dimensions")]
        if len(recs) < 3:
            continue
        cnt = Counter(tuple(r["dimensions"]) for r in recs)
        typical, n = cnt.most_common(1)[0]
        if n < 2:
            continue
        px = typical[0] * typical[1]
        for r in recs:
            w, h = r["dimensions"]
            if w * h < px:
                msg = _m("sources.resolution_outlier", w=w, h=h, tw=typical[0], th=typical[1], n=n)
                warn = {"code": "resolution_outlier", "dimensions": [w, h], "typical": list(typical),
                        "typical_count": n, "pixel_ratio": round(w * h / px, 3),
                        "msg": msg, "msg_id": msg.id, "msg_params": record(msg.id, **msg.params)["params"]}
                r["projection_warning"] = warn
                out.append({"id": r["id"], **warn})
    return out


def _anisotropy(buf: bytes, x0: int, w_total: int, n: int = SECTOR_PX) -> float:
    gx = gy = 0
    for y in range(1, n - 1):
        row = y * w_total + x0
        for x in range(1, n - 1):
            i = row + x
            dx = buf[i + 1] - buf[i - 1]
            dy = buf[i + w_total] - buf[i - w_total]
            gx += dx * dx
            gy += dy * dy
    return gx / (gy + 1)


def sector_profile(path: Path, duration_s: float | None, times: list[float] | None = None) -> dict:
    """Anisotropy per sector (mean over frames) + spread max/min. One ffmpeg call per frame (6 sectors side by side)."""
    if times is None:
        times = [duration_s * f for f in (0.25, 0.5, 0.75)] if duration_s else [0.0]
    n = len(SECTOR_YAWS)
    parts = [f"[0:v]scale=2880:1440,split={n}" + "".join(f"[s{i}]" for i in range(n))]
    for i, y in enumerate(SECTOR_YAWS):
        parts.append(f"[s{i}]v360=e:flat:yaw={y}:pitch={SECTOR_PITCH}:h_fov=60:v_fov=60:w={SECTOR_PX}:h={SECTOR_PX}[v{i}]")
    parts.append("".join(f"[v{i}]" for i in range(n)) + f"hstack=inputs={n},format=gray[o]")
    per: list[list[float]] = [[] for _ in SECTOR_YAWS]
    used = []
    for t in times:
        args = [tool("ffmpeg"), "-v", "error"]
        if duration_s:
            args += ["-ss", f"{t:.3f}"]
        args += ["-i", str(path), "-frames:v", "1", "-filter_complex", ";".join(parts), "-map", "[o]",
                 "-f", "rawvideo", "-"]
        r = run(args, check=False, text_mode=False)
        if r.returncode != 0 or len(r.stdout) != SECTOR_PX * SECTOR_PX * n:
            continue
        used.append(round(t, 2))
        for i in range(n):
            per[i].append(_anisotropy(r.stdout, i * SECTOR_PX, SECTOR_PX * n))
    if not used:
        return {"error": _m("sources.frames_undecodable")}
    vals = [round(sum(v) / len(v), 3) for v in per]
    lo, hi = min(vals), max(vals)
    return {"sectors": {str(y): v for y, v in zip(SECTOR_YAWS, vals)}, "spread": round(hi / lo, 2) if lo else None,
            "times_s": used, "method": _m("sources.method", n=n, pitch=f"{SECTOR_PITCH:g}", px=SECTOR_PX),
            "status": _m("sources.status")}  # the text always starts with "experimental" (any CLI language)


def store_profile(project_dir: Path, media_id: str, rec: dict, prof: dict, reason: str) -> Path:
    """Append the measurement to analysis/sector_profiles.json (kept for future calibration, never overwritten)."""
    p = Path(project_dir) / "analysis" / "sector_profiles.json"
    data = read_json(p) if p.exists() else {"note": _m("sources.profiles_note"), "profiles": []}
    data["profiles"].append({"t": now_iso(), "tool_version": TOOL_VERSION, "media_id": media_id,
                             "dimensions": rec.get("dimensions"), "warning": (rec.get("projection_warning") or {}).get("code"),
                             "reason": reason, "visual_verdict": None, **prof})
    write_json(p, data)
    return p


def profile_outliers(media: dict, project_dir: Path, warnings: list[dict], log: Logger | None = None) -> None:
    """Experimental profile for every resolution outlier (few files -> small cost)."""
    root = Path(media["source_dir"])
    by_id = {r["id"]: r for r in media["media"]}
    for w in warnings:
        rec = by_id[w["id"]]
        if rec.get("type") != "video":
            continue
        prof = sector_profile(root / rec["path"], rec.get("duration_s"))
        rec["projection_warning"]["sector_profile_spread"] = prof.get("spread")
        store_profile(project_dir, rec["id"], rec, prof, "resolution_outlier (ingest)")
        if log:
            log.write(_t("sources.log_spread", media_id=rec["id"], spread=prof.get("spread")))
