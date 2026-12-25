"""360-virtual-camera: motion analysis over TIME (not single stills), geometric occlusion / subject checks,
a motion planner that respects speed / acceleration / hold limits, and per-aspect re-framing.

Conventions (same as FFmpeg v360 output and `stills`): yaw grows to the right, pitch grows up, hfov = horizontal
FOV of the rectilinear viewport. Speeds are reported in degrees/s and in frame widths per second (fw/s =
angular speed / hfov), which makes limits independent of the FOV and of the aspect ratio."""
from __future__ import annotations

import math

from .common import vfov_from_hfov
from .i18n import t as _t
from .profiles import aspect_profile, norm_class
from .timeline import camera_at, norm_yaw, yaw_delta

# peak velocity / peak acceleration of the easing curves for a unit move done in unit time
EASE_PEAK_V = {"smooth": 1.5, "smoother": 1.875, "linear": 1.0}
EASE_PEAK_A = {"smooth": 6.0, "smoother": 10.0 / math.sqrt(3.0), "linear": 0.0}


def direction(yaw: float, pitch: float) -> tuple[float, float, float]:
    y, p = math.radians(yaw), math.radians(pitch)
    return (math.cos(p) * math.sin(y), math.sin(p), math.cos(p) * math.cos(y))


def angle_between(a: tuple, b: tuple) -> float:
    d = max(-1.0, min(1.0, sum(x * y for x, y in zip(a, b))))
    return math.degrees(math.acos(d))


def view_angle(c1: dict, c2: dict) -> float:
    return angle_between(direction(c1["yaw"], c1["pitch"]), direction(c2["yaw"], c2["pitch"]))


def ray(cam: dict, u: float, v: float, w: int = 16, h: int = 9) -> tuple[float, float]:
    """Sphere (yaw, pitch) seen at viewport point u, v in [-1, 1] (u right, v up)."""
    th = math.tan(math.radians(cam["hfov"]) / 2)
    tv = math.tan(math.radians(vfov_from_hfov(cam["hfov"], w, h)) / 2)
    x, y, z = u * th, v * tv, 1.0
    r = math.radians(cam.get("roll", 0.0))
    x, y = x * math.cos(r) - y * math.sin(r), x * math.sin(r) + y * math.cos(r)
    p = math.radians(cam["pitch"])
    y, z = y * math.cos(p) + z * math.sin(p), -y * math.sin(p) + z * math.cos(p)
    a = math.radians(cam["yaw"])
    x, z = x * math.cos(a) + z * math.sin(a), -x * math.sin(a) + z * math.cos(a)
    n = math.sqrt(x * x + y * y + z * z)
    return math.degrees(math.atan2(x, z)), math.degrees(math.asin(y / n))


def project(cam: dict, yaw: float, pitch: float, w: int = 16, h: int = 9) -> tuple[float, float] | None:
    """Viewport position (u, v in [-1, 1] when visible) of a sphere direction, or None when behind the camera."""
    x, y, z = direction(yaw, pitch)
    a = math.radians(cam["yaw"])
    x, z = x * math.cos(a) - z * math.sin(a), x * math.sin(a) + z * math.cos(a)
    p = math.radians(cam["pitch"])
    y, z = y * math.cos(p) - z * math.sin(p), y * math.sin(p) + z * math.cos(p)
    r = math.radians(cam.get("roll", 0.0))
    x, y = x * math.cos(r) + y * math.sin(r), -x * math.sin(r) + y * math.cos(r)
    if z <= 1e-6:
        return None
    th = math.tan(math.radians(cam["hfov"]) / 2)
    tv = math.tan(math.radians(vfov_from_hfov(cam["hfov"], w, h)) / 2)
    return x / z / th, y / z / tv


def has_position(subject) -> bool:
    """0.3.2: a subject is usable for geometry only as an object with a numeric yaw. A subject described in words
    (older format, e.g. "turista zezadu") has no position - a text that happens to contain "yaw" crashed T04."""
    return isinstance(subject, dict) and isinstance(subject.get("yaw"), (int, float)) and not isinstance(subject.get("yaw"), bool)


def in_occluder(yaw: float, pitch: float, occ: dict) -> bool:
    """occ = {"yaw": [from, to] (clockwise from->to, may cross the seam), "pitch": [lo, hi]} ; pitch default [-90, 90].
    0.3.2: a region without a direction (an older note with only a time range) never matches - validation warns."""
    if not isinstance(occ, dict) or not isinstance(occ.get("yaw"), list) or len(occ["yaw"]) != 2:
        return False
    a, b = occ["yaw"]
    span = (b - a) % 360.0 or 360.0
    if (yaw - a) % 360.0 > span:
        return False
    lo, hi = occ.get("pitch", [-90.0, occ.get("pitch_below", 90.0)])
    return lo <= pitch <= hi


def occlusion_fraction(cam: dict, occluders: list[dict], w: int = 16, h: int = 9, nx: int = 24, ny: int = 14) -> float:
    if not occluders:
        return 0.0
    hit = 0
    for j in range(ny):
        for i in range(nx):
            u, v = -1 + (2 * i + 1) / nx, -1 + (2 * j + 1) / ny
            yw, pt = ray(cam, u, v, w, h)
            hit += any(in_occluder(yw, pt, o) for o in occluders)
    return hit / (nx * ny)


def motion_profile(kfs: list[dict], dur: float, fps: float = 30.0) -> list[dict]:
    """Per-frame camera state + angular speed (deg/s, fw/s) and acceleration (fw/s^2)."""
    n = max(2, int(round(dur * fps)) + 1)
    cams = [camera_at(kfs, min(dur, i / fps)) for i in range(n)]
    out = []
    for i, c in enumerate(cams):
        if i == 0:
            sp = 0.0
        else:
            sp = view_angle(cams[i - 1], c) * fps
        out.append({"t": i / fps, **c, "speed_dps": sp, "speed_fw": sp / max(c["hfov"], 1.0),
                    "zoom_rate": 0.0 if i == 0 else abs(c["hfov"] - cams[i - 1]["hfov"]) * fps / max(c["hfov"], 1.0)})
    for i in range(len(out)):
        a = 0.0 if i == 0 else (out[i]["speed_fw"] - out[i - 1]["speed_fw"]) * fps
        out[i]["accel_fw"] = a
    return out


def analyze_motion(kfs: list[dict], dur: float, cam_limits: dict, fps: float = 30.0) -> dict:
    """Timing metrics of a camera path: peak speed/acceleration, holds, number of moves, stop-and-go, horizon."""
    prof = motion_profile(kfs, dur, fps)
    thr = cam_limits.get("stop_and_go_speed_fw", 0.05)
    moving = [p["speed_fw"] > thr or p["zoom_rate"] > 0.05 for p in prof]
    segs, start = [], None
    for i, m in enumerate(moving + [False]):
        if m and start is None:
            start = i
        elif not m and start is not None:
            segs.append((prof[start]["t"], prof[i - 1]["t"]))
            start = None
    gaps = [b[0] - a[1] for a, b in zip(segs, segs[1:])]
    total_angle = view_angle(prof[0], prof[-1])
    res = {
        "duration_s": round(dur, 3), "static": not segs,
        "peak_speed_dps": round(max(p["speed_dps"] for p in prof), 2),
        "peak_speed_fw": round(max(p["speed_fw"] for p in prof), 3),
        "peak_accel_fw": round(max(abs(p["accel_fw"]) for p in prof[1:]) if len(prof) > 2 else 0.0, 3),
        "peak_zoom_rate": round(max(p["zoom_rate"] for p in prof), 3),
        "moves": [[round(a, 2), round(b, 2)] for a, b in segs],
        "hold_start_s": round(segs[0][0], 2) if segs else round(dur, 2),
        "hold_end_s": round(dur - segs[-1][1], 2) if segs else round(dur, 2),
        "stop_and_go": any(g < 0.5 for g in gaps),
        "net_angle_deg": round(total_angle, 1),
        "max_abs_roll": round(max(abs(p["roll"]) for p in prof), 2),
        "pitch_range": [round(min(p["pitch"] for p in prof), 1), round(max(p["pitch"] for p in prof), 1)],
        "hfov_range": [round(min(p["hfov"] for p in prof), 1), round(max(p["hfov"] for p in prof), 1)],
    }
    return res


def camera_issues(c: dict, metrics: dict, cam_limits: dict, aspect: str, film_moves_per_min: float | None = None,
                  occluders: list | None = None, subject: dict | None = None, w: int = 16, h: int = 9) -> list[dict]:
    """Rule checks -> [{code, severity (P2/P3), msg, value, limit}]. Nothing here forbids a static shot."""
    issues = []
    vc = norm_class(c.get("view_class"))

    def add(code, sev, msg_params, value=None, limit=None):
        # P4.1: msg = text in the CLI language, msg_id = camera.<code> (language independent) + msg_params
        msg_id = "camera." + code
        issues.append({"code": code, "severity": sev, "msg": _t(msg_id, **msg_params), "value": value, "limit": limit,
                       "msg_id": msg_id, "msg_params": msg_params})

    drift = metrics["peak_speed_fw"] <= cam_limits.get("drift_speed_fw", 0.15)
    metrics["drift"] = bool(drift and not metrics["static"])
    if not metrics["static"]:
        if metrics["peak_speed_fw"] > cam_limits["max_peak_speed_fw"]:
            add("camera_too_fast", "P2", {},
                metrics["peak_speed_fw"], cam_limits["max_peak_speed_fw"])
        if metrics["peak_accel_fw"] > cam_limits["max_peak_accel_fw"]:
            add("camera_jerky", "P2", {}, metrics["peak_accel_fw"],
                cam_limits["max_peak_accel_fw"])
        if metrics["hold_end_s"] < cam_limits["min_hold_end_s"] and not drift:
            add("hold_end_short", "P2", {}, metrics["hold_end_s"],
                cam_limits["min_hold_end_s"])
        if metrics["hold_start_s"] < cam_limits["min_hold_start_s"] and not drift:
            add("hold_start_short", "P3", {},
                metrics["hold_start_s"], cam_limits["min_hold_start_s"])
        if metrics["stop_and_go"]:
            add("stop_and_go", "P2", {})
        mv = metrics["moves"]
        if mv and not drift and min(b - a for a, b in mv) < cam_limits["min_move_s"] and metrics["net_angle_deg"] > 10:
            add("move_too_short", "P3", {}, round(min(b - a for a, b in mv), 2), cam_limits["min_move_s"])
    if metrics["max_abs_roll"] > cam_limits["max_abs_roll_deg"]:
        add("horizon_roll", "P2", {}, metrics["max_abs_roll"], cam_limits["max_abs_roll_deg"])
    if vc in ("landscape", "route") and max(abs(x) for x in metrics["pitch_range"]) > cam_limits["max_abs_pitch_landscape_deg"]:
        add("horizon_pitch", "P3", {},
            metrics["pitch_range"], cam_limits["max_abs_pitch_landscape_deg"])
    rng = aspect_profile(aspect)["hfov"].get(vc) or aspect_profile(aspect)["hfov"]["unknown"]
    lo, hi = metrics["hfov_range"]
    if hi > rng[1] + 0.5 or lo < rng[0] - 0.5:
        add("hfov_unnatural", "P3", {"cls": vc, "aspect": aspect}, metrics["hfov_range"], rng)
    if film_moves_per_min is not None and film_moves_per_min > cam_limits["max_moves_per_min"]:
        add("too_many_moves", "P3", {}, round(film_moves_per_min, 2),
            cam_limits["max_moves_per_min"])
    kfs, dur = c.get("camera_keyframes") or [], c.get("_dur", 0)
    if occluders and vc.startswith("person"):
        # the protagonist's own body is the subject of a person shot, not an occlusion
        occluders = [o for o in occluders if not o.get("is_subject_body")]
    if occluders and kfs:
        fr = [occlusion_fraction(camera_at(kfs, t), occluders, w, h) for t in _samples(dur)]
        end = occlusion_fraction(camera_at(kfs, dur), occluders, w, h)
        metrics["occlusion_max"], metrics["occlusion_end"] = round(max(fr), 3), round(end, 3)
        lim = 0.35 if vc.startswith("person") else 0.12
        if end > lim:
            add("occluded_target", "P2", {}, round(end, 3), lim)
        elif max(fr) > max(lim, 0.4):
            add("occluded_transit", "P3", {}, round(max(fr), 3), lim)
    if has_position(subject) and kfs:  # a subject described only in words has no position
        cam = camera_at(kfs, dur)
        pos = project(cam, subject["yaw"], subject.get("pitch", 0.0), w, h)
        if pos is None or abs(pos[0]) > 0.9 or abs(pos[1]) > 0.9:
            add("subject_out_of_frame", "P2", {}, pos)
        elif subject.get("kind") == "person":
            off = view_angle(cam, {"yaw": subject["yaw"], "pitch": subject.get("pitch", 0.0)})
            if off > cam_limits["person_max_offaxis_deg"]:
                add("person_distorted", "P3", {},
                    round(off, 1), cam_limits["person_max_offaxis_deg"])
        if occluders and any(in_occluder(subject["yaw"], subject.get("pitch", 0.0), o) for o in occluders):
            add("subject_occluded", "P2", {})
    return issues


def _samples(dur: float, step: float = 0.25) -> list[float]:
    n = max(1, int(dur / step))
    return [min(dur, i * step) for i in range(n + 1)]


def plan_move(start: dict, target: dict, duration: float, cam_limits: dict, hold_start: float | None = None,
              hold_end: float | None = None, ease: str = "smoother", source_available_s: float | None = None) -> dict:
    """Motion planner. start/target = {yaw, pitch, hfov[, roll]}. Returns keyframes + whether it fits.

    Move time T is the minimum that keeps peak speed and acceleration within limits; holds come from the
    profile. If the clip is too short it proposes a longer clip (when the source allows) or a static shot -
    it never compresses the move beyond the limits silently."""
    hs = cam_limits["min_hold_start_s"] if hold_start is None else hold_start
    he = cam_limits["min_hold_end_s"] if hold_end is None else hold_end
    ang = view_angle(start, target)
    hmin = min(start["hfov"], target["hfov"])
    t_speed = EASE_PEAK_V[ease] * ang / (cam_limits["max_peak_speed_fw"] * hmin) if ang else 0.0
    t_acc = math.sqrt(EASE_PEAK_A[ease] * ang / (cam_limits["max_peak_accel_fw"] * hmin)) if ang and EASE_PEAK_A[ease] else 0.0
    zoom = abs(math.log(target["hfov"] / start["hfov"]))
    t_zoom = zoom / 0.12 * EASE_PEAK_V[ease] / 1.875 if zoom else 0.0  # <= ~12 % FOV change per second
    T = max(t_speed, t_acc, t_zoom, cam_limits["min_move_s"] if (ang > 1 or zoom > 0.02) else 0.0)
    need = hs + T + he
    res = {"angle_deg": round(ang, 1), "move_s": round(T, 2), "needed_s": round(need, 2), "duration_s": duration,
           "fits": need <= duration + 1e-6, "ease": ease}
    if T == 0:
        res["keyframes"] = [_kf(0, start)]
        res["fits"] = True
        return res
    if not res["fits"]:
        if source_available_s is not None and source_available_s >= need:
            res["recommendation"] = _t("camera.rec.extend_shot", need=need)
            res["recommendation_id"], res["recommendation_params"] = "camera.rec.extend_shot", {"need": need}
        else:
            res["recommendation"] = _t("camera.rec.use_static")
            res["recommendation_id"], res["recommendation_params"] = "camera.rec.use_static", {}
        res["alternative_static"] = [_kf(0, target)]
        T = max(0.1, duration - hs - he) if duration > hs + he else duration * 0.6
        hs = min(hs, (duration - T) / 2)
    t0, t1 = hs, hs + T
    kfs = [_kf(0, start)]
    if t0 > 0:
        kfs.append(_kf(round(t0, 3), start))
    kfs.append(dict(_kf(round(min(t1, duration), 3), target), ease=ease))
    res["keyframes"] = kfs
    return res


def _kf(t: float, v: dict) -> dict:
    return {"t_s": t, "yaw": round(norm_yaw(v["yaw"]), 2), "pitch": round(v.get("pitch", 0.0), 2),
            "roll": round(v.get("roll", 0.0), 2), "hfov": round(v["hfov"], 2)}


def plan_reveal(view: dict, duration: float, cam_limits: dict) -> dict:
    """Landscape reveal: start lower and slightly tighter (path / foreground), rise to the view. Never > 15 deg."""
    start = {"yaw": view["yaw"], "pitch": view.get("pitch", 0.0) - 12.0, "hfov": max(30.0, view["hfov"] * 0.82)}
    return plan_move(start, view, duration, cam_limits)


PITCH_DAMP = {"16:9": 1.0, "1:1": 0.75, "9:16": 0.5}
ASPECT_WH = {"16:9": (16, 9), "1:1": (1, 1), "9:16": (9, 16)}


def adapt_keyframes(kfs: list[dict], view_class: str, to_aspect: str, subject: dict | None = None,
                    from_aspect: str = "16:9", occluders: list | None = None, avoid: list | None = None) -> list[dict]:
    """Re-frame a 360 camera path for another aspect ratio (re-composition, not a centre crop):
    - natural FOV for the class in the target format;
    - an annotated subject is centred (no room for rule-of-thirds offsets in a vertical frame);
    - up-tilt of landscape views is damped: a tall frame already shows much more sky (sun!) - measured on the
      9:16 render of a real film where the sun entered a climax shot;
    - with known occluders / no-go areas the view is nudged INSIDE the original composition to avoid them
      (a narrower vertical window of a hand-side view showed the hand + rock instead of the landscape)."""
    vc = norm_class(view_class)
    tgt, src = aspect_profile(to_aspect), aspect_profile(from_aspect)
    f = tgt["adapt_hfov_factor"] / src["adapt_hfov_factor"]
    lo, hi = tgt["hfov"].get(vc) or tgt["hfov"]["unknown"]
    static = all(abs(yaw_delta(kfs[0]["yaw"], x["yaw"])) < 0.5 for x in kfs)
    w, h = ASPECT_WH[to_aspect]
    out = []
    for i, k in enumerate(kfs):
        n = dict(k)
        old_h = k.get("hfov", 90)
        n["hfov"] = round(min(hi, max(lo, old_h * f)), 2)
        if not vc.startswith("person") and vc != "group":
            n["pitch"] = round(k.get("pitch", 0.0) * PITCH_DAMP.get(to_aspect, 1.0) / PITCH_DAMP.get(from_aspect, 1.0), 2)
        if has_position(subject) and to_aspect != from_aspect and static:
            n["yaw"] = round(norm_yaw(k["yaw"] + yaw_delta(k["yaw"], subject["yaw"]) * 0.85), 2)
        elif (occluders or avoid) and (static or i == len(kfs) - 1) and not vc.startswith("person"):
            room = max(0.0, (old_h - n["hfov"]) / 2)  # stay inside the original horizontal composition
            r = refine_target(n, occluders or [], w, h, max_yaw_shift=min(25.0, room), max_pitch_up=4.0,
                              max_tighten=0.0, avoid=avoid)
            n["yaw"], n["pitch"] = r["view"]["yaw"], r["view"]["pitch"]
        out.append(n)
    if static and len(out) > 1:  # keep a static shot static after the nudge
        for n in out[1:]:
            n["yaw"], n["pitch"] = out[0]["yaw"], out[0]["pitch"]
    return out


def rendered_activity(video, w: int = 160, h: int = 90) -> list[float]:
    """Empirical time profile of a RENDERED shot: mean absolute luma change per frame (0-255).
    Confirms on real pixels that a move accelerates and decelerates smoothly (no spikes / jumps)."""
    from .common import run, tool
    r = run([tool("ffmpeg"), "-v", "error", "-i", str(video), "-vf", f"scale={w}:{h}:flags=area,format=gray",
             "-f", "rawvideo", "-"], quiet=True, text_mode=False)
    n = len(r.stdout) // (w * h)
    fr = [r.stdout[i * w * h:(i + 1) * w * h] for i in range(n)]
    return [0.0] + [sum(abs(a - b) for a, b in zip(fr[i], fr[i - 1])) / (w * h) for i in range(1, n)]


def activity_smoothness(act: list[float], fps: float = 30.0) -> dict:
    """Peak activity, largest frame-to-frame jump of activity (a jerk proxy) and spikes (single-frame outliers)."""
    if len(act) < 3:
        return {}
    jumps = [abs(act[i] - act[i - 1]) for i in range(2, len(act))]
    med = sorted(act[1:])[len(act[1:]) // 2]
    spikes = [round(i / fps, 2) for i in range(2, len(act) - 1)
              if act[i] > 2.0 * max(act[i - 1], act[i + 1]) and act[i] > med + 3]
    return {"peak": round(max(act), 2), "median": round(med, 2), "max_jump": round(max(jumps), 2),
            "spikes_at_s": spikes}


def refine_target(view: dict, occluders: list[dict], w: int = 16, h: int = 9, max_yaw_shift: float = 20.0,
                  max_pitch_up: float = 8.0, max_tighten: float = 0.15, avoid: list[dict] | None = None) -> dict:
    """Nudge a target view (yaw +-shift, pitch up, slightly tighter FOV) to minimise occlusion by the mount /
    hands / body while staying close to the intended composition. `avoid` = extra no-go directions (sun flare).
    Returns {view, occlusion_before, occlusion_after, shift}."""
    occ = [o for o in occluders if not o.get("is_subject_body")] + list(avoid or [])
    base = occlusion_fraction(view, occ, w, h)
    best, best_cost = dict(view), base
    step = 5 if max_yaw_shift >= 5 else max(1, int(max_yaw_shift))
    for dy in range(-int(max_yaw_shift), int(max_yaw_shift) + 1, step):
        for dp in (0, 2, 4, 6, 8):
            if dp > max_pitch_up:
                continue
            for k in (1.0, 0.93, 0.85):
                if 1 - k > max_tighten:
                    continue
                v = {"yaw": norm_yaw(view["yaw"] + dy), "pitch": view.get("pitch", 0) + dp, "hfov": view["hfov"] * k,
                     "roll": view.get("roll", 0.0)}
                cost = occlusion_fraction(v, occ, w, h) + 0.002 * abs(dy) + 0.003 * dp + 0.2 * (1 - k)
                if cost < best_cost - 1e-6:
                    best, best_cost = v, cost
    return {"view": {k: (round(v, 2) if isinstance(v, (int, float)) else v) for k, v in best.items()}, "occlusion_before": round(base, 3),
            "occlusion_after": round(occlusion_fraction(best, occ, w, h), 3),
            "shift": {"yaw": round(yaw_delta(view["yaw"], best["yaw"]), 1), "pitch": round(best["pitch"] - view.get("pitch", 0), 1),
                      "hfov": round(best["hfov"] - view["hfov"], 1)}}
