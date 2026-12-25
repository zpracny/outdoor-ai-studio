"""Timeline = source of truth. Validation + virtual camera interpolation (360-virtual-camera)."""
from __future__ import annotations

import math
from pathlib import Path

from .i18n import m as _m

HFOV_RANGE = (30.0, 120.0)
# color-grading: per-clip "grade" -> ffmpeg eq; small, natural corrections only
GRADE_RANGE = {"brightness": (-0.15, 0.15), "contrast": (0.8, 1.25), "saturation": (0.7, 1.3), "gamma": (0.8, 1.25)}


def grade_errors(g, tag: str) -> list[str]:
    if g is None:
        return []
    if not isinstance(g, dict):
        return [_m("timeline.grade_not_object", tag=tag)]
    errs = []
    for k, v in g.items():
        if k not in GRADE_RANGE:
            errs.append(_m("timeline.grade_unsupported", tag=tag, key=k, allowed=str(sorted(GRADE_RANGE))))
        elif not isinstance(v, (int, float)) or not math.isfinite(v) or not GRADE_RANGE[k][0] <= v <= GRADE_RANGE[k][1]:
            errs.append(_m("timeline.grade_range", tag=tag, key=k, value=str(v), range=str(GRADE_RANGE[k])))
    return errs
PITCH_RANGE = (-90.0, 90.0)
KINDS = {"360", "flat", "photo"}
AUDIO_MODES = ("normal", "silent")  # P5.1: "silent" = a deliberately silent film (digital silence, no loudnorm)
TRANSITIONS = {"cut", "fade"}
FITS = ("blur", "cover", "pad")
BACKGROUNDS = ("blur", "blur_dark", "neutral", "black")
EASES = ("smooth", "smoother", "linear")


def norm_yaw(y: float) -> float:
    """Normalize to [-180, 180)."""
    return (y + 180.0) % 360.0 - 180.0


def yaw_delta(a: float, b: float) -> float:
    """Shortest signed angular distance a->b; exactly 180 goes positive (clockwise in v360 yaw)."""
    d = norm_yaw(b - a)
    return 180.0 if d == -180.0 else d


def ease(u: float, mode: str = "smooth") -> float:
    u = min(1.0, max(0.0, u))
    if mode == "linear":
        return u
    if mode == "smoother":  # quintic smootherstep: zero velocity AND zero acceleration at both keyframes
        return u * u * u * (u * (6 * u - 15) + 10)
    return u * u * (3 - 2 * u)  # smoothstep: zero velocity at both keyframes (acceleration jumps at the ends)


def camera_at(keyframes: list[dict], t: float) -> dict:
    """Interpolated camera at clip-relative time t. Keyframes must be sorted by t_s.

    Yaw takes the shortest way round (correct across the +-180 seam) unless the target keyframe
    sets "yaw_path": "cw" / "ccw" to force a direction (for a deliberate >180 deg move). "arc_pitch": a on the
    target keyframe raises the pitch by a*sin(pi*u) during the move (an arc over the body, no stop; 0.3.0)."""
    if not keyframes:
        raise ValueError("no keyframes")
    if t <= keyframes[0]["t_s"] or len(keyframes) == 1:
        k = keyframes[0]
        return _cam(k["yaw"], k.get("pitch", 0), k.get("roll", 0), k.get("hfov", 90))
    for a, b in zip(keyframes, keyframes[1:]):
        if a["t_s"] <= t <= b["t_s"]:
            span = b["t_s"] - a["t_s"]
            u = ease((t - a["t_s"]) / span if span > 0 else 1.0, b.get("ease", "smooth"))
            d = yaw_delta(a["yaw"], b["yaw"])
            path = b.get("yaw_path")
            if path == "cw" and d < 0:
                d += 360.0
            elif path == "ccw" and d > 0:
                d -= 360.0
            lerp = lambda x, y: x + (y - x) * u  # noqa: E731
            arc = float(b.get("arc_pitch", 0.0)) * math.sin(math.pi * u)  # 0.3.0: lead the view over the body
            return _cam(a["yaw"] + d * u, lerp(a.get("pitch", 0), b.get("pitch", 0)) + arc,
                        lerp(a.get("roll", 0), b.get("roll", 0)), lerp(a.get("hfov", 90), b.get("hfov", 90)))
    k = keyframes[-1]
    return _cam(k["yaw"], k.get("pitch", 0), k.get("roll", 0), k.get("hfov", 90))


def _cam(yaw, pitch, roll, hfov) -> dict:
    return {"yaw": norm_yaw(float(yaw)), "pitch": float(pitch), "roll": float(roll), "hfov": float(hfov)}


def clip_duration(c: dict) -> float:
    if c.get("kind") == "photo":
        return float(c["duration_s"])
    return float(c["source_out_s"]) - float(c["source_in_s"])


def validate(tl: dict, media: dict, tol: float = 0.02) -> list[str]:
    """Return a list of errors (empty = valid). P4.1: localized texts that carry their message id (i18n.Msg)."""
    errs: list[str] = []
    by_id = {m["id"]: m for m in media["media"]}
    root = Path(media["source_dir"])
    for key in ("schema_version", "fps", "width", "height", "clips"):
        if key not in tl:
            errs.append(_m("timeline.missing_key", key=key))
    if errs:
        return errs
    if tl["width"] % 2 or tl["height"] % 2:
        errs.append(_m("timeline.odd_size"))
    mode = tl.get("audio_mode", "normal")
    if mode not in AUDIO_MODES:
        errs.append(_m("timeline.audio_mode", value=mode, allowed=", ".join(AUDIO_MODES)))
    elif mode == "silent" and tl.get("audio_tracks"):
        errs.append(_m("timeline.audio_mode_tracks"))
    from .aspect import size_ok
    errs += size_ok(tl["width"], tl["height"])
    t = 0.0
    seen = set()
    for i, c in enumerate(tl["clips"]):
        tag = f"clip[{i}] {c.get('id', '?')}"
        if c.get("id") in seen:
            errs.append(_m("timeline.duplicate_id", tag=tag))
        seen.add(c.get("id"))
        if c.get("kind") not in KINDS:
            errs.append(_m("timeline.kind", tag=tag, allowed=str(sorted(KINDS))))
            continue
        m = by_id.get(c.get("media_id"))
        if m is None:
            errs.append(_m("timeline.unknown_media", tag=tag, media_id=c.get("media_id")))
            continue
        if m.get("probe_status") != "ok":
            errs.append(_m("timeline.media_unusable", tag=tag, status=m.get("probe_status")))
        if not (root / m["path"]).exists():
            errs.append(_m("timeline.file_missing", tag=tag, path=m["path"]))
        errs += grade_errors(c.get("grade"), tag)
        for k in ("crop_x", "crop_y", "pan_x", "pan_y"):
            if k in c and (not isinstance(c[k], (int, float)) or not (-1.0 if k.startswith("pan") else 0.0) <= c[k] <= 1.0):
                errs.append(_m("timeline.out_of_range", tag=tag, key=k))
        if c.get("bg", "blur") not in BACKGROUNDS:
            errs.append(_m("timeline.bg", tag=tag, allowed=str(BACKGROUNDS)))
        if c["kind"] in ("photo", "flat") and c.get("fit", "blur" if c["kind"] == "photo" else "pad") not in FITS:
            errs.append(_m("timeline.fit", tag=tag, allowed=str(FITS)))
        if c["kind"] == "flat" and c.get("fit") == "cover" and m.get("kind") in ("map_animation", "graphic"):
            w_, h_ = (m.get("dimensions") or [16, 9])[:2]
            if h_ and abs(w_ / h_ - tl["width"] / tl["height"]) > 0.02:
                errs.append(_m("timeline.map_cropped", tag=tag))
        if c["kind"] == "photo":
            for k in ("crop_x", "crop_y"):
                v = c.get(k, 0.5)
                if not isinstance(v, (int, float)) or not 0.0 <= v <= 1.0:
                    errs.append(_m("timeline.crop_range", tag=tag, key=k))
            if m["type"] != "image":
                errs.append(_m("timeline.photo_not_image", tag=tag, type=m["type"]))
            d = c.get("duration_s")
            if not isinstance(d, (int, float)) or not math.isfinite(d) or d <= 0:
                errs.append(_m("timeline.photo_duration", tag=tag))
                continue
        else:
            if m["type"] != "video":
                errs.append(_m("timeline.kind_media", tag=tag, kind=c["kind"], type=m["type"]))
                continue
            a, b = c.get("source_in_s"), c.get("source_out_s")
            if not all(isinstance(x, (int, float)) and math.isfinite(x) for x in (a, b)):
                errs.append(_m("timeline.source_numbers", tag=tag))
                continue
            if not (0 <= a < b <= m["duration_s"] + tol):
                errs.append(_m("timeline.interval", tag=tag, a=str(a), b=str(b), max=str(m["duration_s"])))
            if c["kind"] == "360":
                if m.get("projection") != "equirectangular":
                    errs.append(_m("timeline.projection", tag=tag, projection=m.get("projection")))
                errs += _validate_keyframes(c.get("camera_keyframes"), b - a, tag)
        d = clip_duration(c)
        if "duration_s" in c and abs(c["duration_s"] - d) > tol:
            errs.append(_m("timeline.duration_mismatch", tag=tag, value=str(c["duration_s"]), expected=d))
        if abs(c.get("timeline_start_s", t) - t) > tol:
            errs.append(_m("timeline.start_mismatch", tag=tag, value=str(c.get("timeline_start_s")), expected=t))
        if c.get("transition_in", "cut") not in TRANSITIONS:
            errs.append(_m("timeline.transition", tag=tag, allowed=str(sorted(TRANSITIONS))))
        t += d
    if "duration_s" in tl and abs(tl["duration_s"] - t) > max(tol, 0.05):
        errs.append(_m("timeline.total_mismatch", value=str(tl["duration_s"]), total=t))
    for j, a in enumerate(tl.get("audio_tracks", [])):
        if not Path(a.get("path", "")).exists():
            errs.append(_m("timeline.audio_missing", i=j, path=a.get("path")))
    return errs


def _validate_keyframes(kfs, dur: float, tag: str) -> list[str]:
    errs = []
    if not kfs:
        return [_m("timeline.kf_missing", tag=tag)]
    prev = -1.0
    for k in kfs:
        vals = [k.get(x, 0) for x in ("t_s", "yaw", "pitch", "roll", "hfov")]
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in vals):
            errs.append(_m("timeline.kf_nan", tag=tag, keyframe=str(k)))
            continue
        if k["t_s"] < 0 or k["t_s"] > dur + 0.02:
            errs.append(_m("timeline.kf_time", tag=tag, time=str(k["t_s"]), dur=dur))
        if k["t_s"] <= prev:
            errs.append(_m("timeline.kf_order", tag=tag))
        prev = k["t_s"]
        if k.get("ease", "smooth") not in EASES:
            errs.append(_m("timeline.ease", tag=tag, allowed=str(EASES)))
        hf = k.get("hfov", 90)
        if not HFOV_RANGE[0] <= hf <= HFOV_RANGE[1]:
            errs.append(_m("timeline.hfov", tag=tag, hfov=str(hf), range=str(HFOV_RANGE)))
        if not PITCH_RANGE[0] <= k.get("pitch", 0) <= PITCH_RANGE[1]:
            errs.append(_m("timeline.pitch", tag=tag))
    return errs


def summary(tl: dict) -> dict:
    """Editorial statistics for the anti-monotony / diversity checks."""
    by_class: dict = {}
    total = 0.0
    for c in tl["clips"]:
        d = clip_duration(c)
        total += d
        cls = c.get("view_class", "unknown")
        by_class[cls] = by_class.get(cls, 0.0) + d
    return {"duration_s": round(total, 3), "clips": len(tl["clips"]),
            "share": {k: round(v / total, 3) for k, v in by_class.items()} if total else {}}
