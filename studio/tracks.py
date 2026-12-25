"""Temporal annotations of moving objects in a 360 video (0.3.0).

A camera held on a pole or a bike without a locked heading moves the protagonist, hands, bags and the sun across
the sphere during a clip (T01: rider yaw 165 -> -150; T02: hiker walked into a lake shot whose two end stills were
clean). Static sectors cannot describe that, so an object gets a *track*:

    annotations.media.<media_id>.tracks[] = {
      "id": "hiker", "what": "...", "role": "subject" | "occluder" | "avoid" | "foreground",
      "kind": "person" | "group" | "body" | "object" | "sun",   # person: top of the box = top of the head
      "is_subject_body": false,
      "keys": [{"t": <SOURCE seconds>, "yaw": .., "pitch": .., "half_w": .., "half_h": .., "conf": "high|medium|low"}],
      "max_gap_s": 8.0,              # a longer gap between keys = position unknown (never interpolated)
      "extrapolate_s": 1.0,          # how far before the first / after the last key the edge key still holds
      "confidence": "medium", "source": "stills|contact|track-sheet|manual"}

A key may carry "boxes": [{yaw, pitch, half_w, half_h}, ...] instead of one box (irregular areas such as a sloping
snow field). Foreground tracks add "surface" (road, snow, grass, ...) and "value": depth | story | neutral |
clutter - the CONTEXTUAL judgement from the visual review; no surface is banned as such.

Keys are in SOURCE time, so one annotation serves every cut / aspect version of the film. Yaw is interpolated the
short way round across the +-180 seam, sizes linearly. Old static annotations (occluders / subjects / avoid) are
read as tracks without keys and give exactly the 0.2.x results (the old checks still run on them unchanged).

Measured per shot (sampled every 0.25 s of the shot, not only at its ends): subject in frame, drift to the edge,
cut-off head, group that does not fit the frame, subject dominating the frame, occluders over the composition,
transit through the protagonist's body, sun, and how much of the shot the position is unknown / uncertain.
No neural detection or automatic tracking: keys come from the agent's real visual review (track-sheet, stills)."""
from __future__ import annotations

import math

from .camera import direction, project, ray
from .i18n import m as _m, record
from .timeline import camera_at, norm_yaw, yaw_delta

DEFAULT_HALF = {"person": (14.0, 30.0), "group": (35.0, 30.0), "body": (40.0, 45.0), "object": (10.0, 10.0),
                "sun": (6.0, 6.0)}
CONF_RANK = {"high": 2, "medium": 1, "low": 0}
ROLES = ("subject", "occluder", "avoid", "foreground")
# share of the frame a foreground may take, by its contextual value (visual review), not by surface type
FG_LIMIT = {"depth": 0.55, "story": 0.45, "neutral": 0.30, "clutter": 0.15}
STEP_S = 0.25


# ---------------------------------------------------------------- data model

def from_static(entry: dict, role: str) -> dict:
    """0.2.x static annotation -> track without keys (same geometry, never 'unknown')."""
    if "yaw" in entry and isinstance(entry["yaw"], list):  # sector occluder {"yaw": [from, to], "pitch": [lo, hi]}
        a, b = entry["yaw"]
        span = (b - a) % 360.0 or 360.0
        lo, hi = entry.get("pitch", [-90.0, entry.get("pitch_below", 90.0)])
        key = {"yaw": norm_yaw(a + span / 2), "pitch": (lo + hi) / 2, "half_w": span / 2, "half_h": (hi - lo) / 2}
        kind = "body" if entry.get("is_subject_body") else "object"
    else:
        kind = entry.get("kind", "object")
        hw, hh = DEFAULT_HALF.get(kind, DEFAULT_HALF["object"])
        key = {"yaw": float(entry["yaw"]), "pitch": float(entry.get("pitch", 0.0)),
               "half_w": float(entry.get("half_w", hw)), "half_h": float(entry.get("half_h", hh))}
    return {"id": entry.get("name") or entry.get("what") or role, "what": entry.get("what") or entry.get("name", ""),
            "role": role, "kind": kind, "is_subject_body": bool(entry.get("is_subject_body")), "static": True,
            "keys": [key], "confidence": entry.get("confidence", "medium"), "source": "static"}


def media_tracks(media_ann: dict | None, include_static: bool = True) -> list[dict]:
    """All tracks of one media: explicit `tracks` + (optionally) static 0.2.x annotations converted."""
    media_ann = media_ann or {}
    out = [dict(t, static=not any("t" in k for k in t.get("keys", []))) for t in media_ann.get("tracks", [])]
    if include_static:
        out += [from_static(o, "occluder") for o in media_ann.get("occluders", []) if isinstance(o.get("yaw"), list)]
        out += [from_static(s, "subject") for s in media_ann.get("subjects", []) if isinstance(s, dict) and "yaw" in s]
        out += [from_static(s, "avoid") for s in media_ann.get("avoid", []) if isinstance(s, dict) and "yaw" in s]
    return out


def validate_track(tr: dict) -> list[str]:
    """Problems of one track (P4.1: localized texts that carry their message id, i18n.Msg)."""
    errs = []
    tid = str(tr.get("id"))
    if tr.get("role") not in ROLES:
        errs.append(_m("tracks.v.role", id=tid, allowed="/".join(ROLES)))
    if tr.get("role") == "foreground" and tr.get("value") not in FG_LIMIT:
        errs.append(_m("tracks.v.fg_value", id=tid, allowed="/".join(FG_LIMIT)))
    keys = tr.get("keys") or []
    if not keys:
        errs.append(_m("tracks.v.no_keys", id=tid))
    ts = [k["t"] for k in keys if "t" in k]
    if ts and (len(ts) != len(keys)):
        errs.append(_m("tracks.v.mixed_keys", id=tid))
    if ts != sorted(ts):
        errs.append(_m("tracks.v.unsorted", id=tid))
    for k in keys:
        if not -90 <= k.get("pitch", 0) <= 90:
            errs.append(_m("tracks.v.pitch", id=tid))
    return errs


# ---------------------------------------------------------------- interpolation

def _box(k: dict, hw0: float, hh0: float) -> dict:
    return {"yaw": norm_yaw(float(k["yaw"])), "pitch": float(k.get("pitch", 0.0)),
            "half_w": float(k.get("half_w", hw0)), "half_h": float(k.get("half_h", hh0))}


def _lerp_box(a: dict, b: dict, u: float) -> dict:
    return {"yaw": norm_yaw(a["yaw"] + yaw_delta(a["yaw"], b["yaw"]) * u), "pitch": a["pitch"] + (b["pitch"] - a["pitch"]) * u,
            "half_w": a["half_w"] + (b["half_w"] - a["half_w"]) * u, "half_h": a["half_h"] + (b["half_h"] - a["half_h"]) * u}


def _full(tr: dict, k: dict) -> dict:
    hw0, hh0 = DEFAULT_HALF.get(tr.get("kind", "object"), DEFAULT_HALF["object"])
    if k.get("boxes"):
        boxes = [_box(b, hw0, hh0) for b in k["boxes"]]
        r = dict(_bounding(boxes), boxes=boxes)
    else:
        r = _box(k, hw0, hh0)
    r["conf"] = k.get("conf", tr.get("confidence", "medium"))
    return r


def _bounding(boxes: list[dict]) -> dict:
    """Centre/half sizes of the union of boxes (yaw unwrapped around the first box)."""
    ref = boxes[0]["yaw"]
    lo = min(ref + yaw_delta(ref, b["yaw"]) - b["half_w"] for b in boxes)
    hi = max(ref + yaw_delta(ref, b["yaw"]) + b["half_w"] for b in boxes)
    plo = min(b["pitch"] - b["half_h"] for b in boxes)
    phi = max(b["pitch"] + b["half_h"] for b in boxes)
    return {"yaw": norm_yaw((lo + hi) / 2), "pitch": (plo + phi) / 2, "half_w": (hi - lo) / 2, "half_h": (phi - plo) / 2}


def track_at(tr: dict, t_src: float) -> dict | None:
    """Region of the track at SOURCE time t_src, or None when its position is unknown there.

    -> {yaw, pitch, half_w, half_h[, boxes], conf, uncertain, interpolated}. Yaw is interpolated the short way
    round (correct across +-180); a gap between keys longer than max_gap_s is never interpolated."""
    keys = tr.get("keys") or []
    if not keys:
        return None
    if "t" not in keys[0]:
        return dict(_full(tr, keys[0]), uncertain=tr.get("confidence") == "low", interpolated=False)
    ext = float(tr.get("extrapolate_s", 1.0))
    gap_max = float(tr.get("max_gap_s", 8.0))
    if t_src < keys[0]["t"] - ext or t_src > keys[-1]["t"] + ext:
        return None
    if t_src <= keys[0]["t"]:
        r = _full(tr, keys[0])
        return dict(r, uncertain=r["conf"] == "low" or t_src < keys[0]["t"] - 1e-6, interpolated=False)
    if t_src >= keys[-1]["t"]:
        r = _full(tr, keys[-1])
        return dict(r, uncertain=r["conf"] == "low" or t_src > keys[-1]["t"] + 1e-6, interpolated=False)
    for a, b in zip(keys, keys[1:]):
        if a["t"] <= t_src <= b["t"]:
            span = b["t"] - a["t"]
            if span > gap_max:
                return None
            u = (t_src - a["t"]) / span if span > 0 else 0.0
            ka, kb = _full(tr, a), _full(tr, b)
            conf = min(ka["conf"], kb["conf"], key=lambda c: CONF_RANK.get(c, 1))
            if "boxes" in ka or "boxes" in kb:
                ba, bb = ka.get("boxes", [ka]), kb.get("boxes", [kb])
                if len(ba) == len(bb):
                    boxes = [_lerp_box(x, y, u) for x, y in zip(ba, bb)]
                else:  # different shapes: nearest key
                    boxes = ba if u < 0.5 else bb
                r = dict(_bounding(boxes), boxes=boxes)
            else:
                r = _lerp_box(ka, kb, u)
            near = min(t_src - a["t"], b["t"] - t_src)
            return dict(r, conf=conf, uncertain=conf == "low" or near > gap_max / 2, interpolated=near > 1e-6)
    return None


def _boxes(r: dict) -> list[dict]:
    return r.get("boxes") or [r]


def in_region(yaw: float, pitch: float, r: dict) -> bool:
    return any(abs(yaw_delta(b["yaw"], yaw)) <= b["half_w"] and abs(pitch - b["pitch"]) <= b["half_h"] for b in _boxes(r))


# ---------------------------------------------------------------- projection into a viewport

def region_in_view(cam: dict, r: dict, w: int, h: int, n: int = 7) -> dict | None:
    """Bounding box of a sphere region in viewport coordinates (u right, v up, frame = [-1, 1]^2).

    Sampled on an n x n grid of the region (the rectilinear projection bends the box). None = fully behind.
    visible_w / visible_h = share of the box's width / height inside the frame."""
    pts = []
    for b in _boxes(r):
        for j in range(n):
            for i in range(n):
                yw = b["yaw"] + b["half_w"] * (2 * i / (n - 1) - 1)
                pt = max(-89.9, min(89.9, b["pitch"] + b["half_h"] * (2 * j / (n - 1) - 1)))
                q = project(cam, yw, pt, w, h)
                if q is not None:
                    pts.append(q)
    if not pts:
        return None
    us, vs = [q[0] for q in pts], [q[1] for q in pts]
    u0, u1, v0, v1 = min(us), max(us), min(vs), max(vs)
    bw, bh = max(1e-6, u1 - u0), max(1e-6, v1 - v0)
    iw = max(0.0, min(u1, 1) - max(u0, -1))
    ih = max(0.0, min(v1, 1) - max(v0, -1))
    return {"u0": u0, "u1": u1, "v0": v0, "v1": v1, "center": project(cam, r["yaw"], r["pitch"], w, h),
            "visible_w": iw / bw, "visible_h": ih / bh, "frame_w": iw / 2, "frame_h": ih / 2,
            "area": iw * ih / 4.0, "outer": max(abs(u0), abs(u1))}


def coverage(cam: dict, regions: list[dict], w: int, h: int, nx: int = 24, ny: int = 14) -> float:
    """Share of the frame covered by any of the regions (box membership on a ray grid)."""
    if not regions:
        return 0.0
    hit = 0
    for j in range(ny):
        for i in range(nx):
            yw, pt = ray(cam, -1 + (2 * i + 1) / nx, -1 + (2 * j + 1) / ny, w, h)
            hit += any(in_region(yw, pt, r) for r in regions)
    return hit / (nx * ny)


def ground_share(cam: dict, w: int, h: int) -> float:
    """Share of the frame below a level horizon (rough foreground estimate when nothing is annotated)."""
    from .common import vfov_from_hfov
    tv = math.tan(math.radians(vfov_from_hfov(cam["hfov"], w, h)) / 2)
    v_h = -math.tan(math.radians(cam["pitch"])) / tv  # horizon height in the viewport (v up)
    return max(0.0, min(1.0, (v_h + 1) / 2))


# ---------------------------------------------------------------- temporal checks of one shot

LIMITS = {
    "edge_outer": 0.75,       # outer edge of the subject's box beyond 75 % of the half-width = at the edge
    "edge_move": 0.08,        # ... and it moved outwards during the shot by at least this much
    "edge_hard": 0.9,         # beyond this the subject is at the edge regardless of motion
    "edge_min_s": 0.5,
    "cut_side_vis": 0.8,      # less than 80 % of a person's width inside = cut by a side edge
    "head_room": 0.0,         # top of a person's box above the frame top (v > 1) = head cut
    "head_min_s": 0.3,
    "group_margin": 0.88,     # every member of a group inside |u| <= 0.88
    "dominant_area": 0.45,    # box covering > 45 % of the frame, or
    "fill_height": 0.97, "fill_width": 0.3,   # ... full frame height with >= 30 % of the width (too close)
    "dominant_min_s": 1.0,
    "unknown_share": 0.3, "uncertain_share": 0.5,
    "occl_target": 0.12, "occl_person": 0.35, "transit_body": 0.15, "transit_min_s": 0.5, "avoid": 0.01,
    "fg_unannotated": 0.55, "fg_hard": 0.15,
}
SUBJECT_CODES = ("subject_leaves_frame", "subject_cut_by_edge", "subject_drifts_to_edge", "head_cut",
                 "group_does_not_fit", "subject_dominates", "subject_unknown", "subject_uncertain")


def _issue(code: str, sev: str, msg, value=None, limit=None, at=None) -> dict:
    """Issue record: "msg" in the CLI language + its language-independent "msg_id" / "msg_params" (P4.1)."""
    return {"code": code, "severity": sev, "msg": msg, "msg_id": msg.id,
            "msg_params": record(msg.id, **msg.params)["params"], "value": value, "limit": limit,
            **({"at_s": round(at, 2)} if at is not None else {})}


def _runs(flags: list[bool], step: float) -> float:
    """Longest run of True in seconds."""
    best = cur = 0
    for f in flags:
        cur = cur + 1 if f else 0
        best = max(best, cur)
    return best * step


def shot_samples(dur: float, step: float = STEP_S) -> list[float]:
    n = max(1, int(round(dur / step)))
    return [min(dur, i * step) for i in range(n + 1)]


def pick_subject(tracks: list[dict], clip_ann: dict, view_class: str) -> dict | None:
    """Subject track of a shot: the clip annotation names it ("track": id), else the first subject track for a
    person / group shot. Landscapes are not checked for a person unless the clip names one."""
    subj = [t for t in tracks if t.get("role") == "subject"]
    want = (clip_ann or {}).get("track")
    if want:
        return next((t for t in subj if t.get("id") == want), None)
    vc = (view_class or "").lower()
    if vc.startswith("person") or vc == "group":
        if vc == "group":
            return next((t for t in subj if t.get("kind") == "group"), None) or (subj[0] if subj else None)
        return next((t for t in subj if t.get("kind") == "person"), None) or (subj[0] if subj else None)
    return None


def subject_frames(cams: list[dict], ts: list[float], track: dict, src0: float, speed: float, w: int, h: int,
                   n: int = 7) -> list[dict | None]:
    out = []
    for cam, t in zip(cams, ts):
        r = track_at(track, src0 + t * speed)
        out.append(None if r is None else dict(region_in_view(cam, r, w, h, n) or {"behind": True}, _r=r))
    return out


def subject_checks(frames: list, ts: list[float], kind: str, person_shot: bool, L: dict) -> tuple[list[dict], dict]:
    """Composition of a (moving) subject over the whole shot from its per-sample viewport boxes."""
    issues = []

    def add(code, sev, msg, value=None, limit=None, at=None):
        issues.append(_issue(code, sev, msg, value, limit, at))
    first = lambda fl: next((ts[i] for i, f in enumerate(fl) if f), None)  # noqa: E731
    known = [f for f in frames if f is not None]
    unk = 1 - len(known) / max(1, len(frames))
    unc = sum(1 for f in known if f["_r"].get("uncertain")) / max(1, len(known))
    met = {"unknown_share": round(unk, 2), "uncertain_share": round(unc, 2)}
    if unk > L["unknown_share"]:
        add("subject_unknown", "P3", _m("tracks.subject_unknown", share=unk), round(unk, 2), L["unknown_share"])
    elif unc > L["uncertain_share"]:
        add("subject_uncertain", "P3", _m("tracks.subject_uncertain", share=unc), round(unc, 2), L["uncertain_share"])
    vis = [f for f in frames if f is not None and not f.get("behind")]
    if not known:
        return issues, met
    out = [f is not None and (f.get("behind") or f["visible_w"] < 0.05 or f["visible_h"] < 0.05) for f in frames]
    outer = [None if f is None or f.get("behind") else f["outer"] for f in frames]
    o_known = [x for x in outer if x is not None]
    start_outer = next((x for x in outer if x is not None), 0.0)
    moved = (max(o_known) - start_outer) if o_known else 0.0
    edge = [x is not None and (x > L["edge_hard"] or (x > L["edge_outer"] and moved >= L["edge_move"]))
            for x in outer]
    side_cut = [f is not None and not f.get("behind") and f["visible_w"] < L["cut_side_vis"] for f in frames]
    head = [kind == "person" and f is not None and not f.get("behind") and f["v1"] > 1.0 + L["head_room"]
            and f["v0"] < 1.0 for f in frames]
    group_cut = [kind == "group" and f is not None and not f.get("behind") and f["outer"] > L["group_margin"]
                 for f in frames]
    dom = [f is not None and not f.get("behind") and (f["area"] > L["dominant_area"] or
                                                       (f["frame_h"] >= L["fill_height"] and f["frame_w"] >= L["fill_width"]))
           for f in frames]
    met.update({"max_outer_u": round(max(o_known), 2) if o_known else None, "moved_out": round(moved, 2),
                "head_cut_s": _runs(head, STEP_S), "edge_s": _runs(edge, STEP_S), "out_s": _runs(out, STEP_S),
                "max_area": round(max((f["area"] for f in vis), default=0.0), 2),
                "top_v": round(max((f["v1"] for f in vis), default=0.0), 2)})
    if _runs(out, STEP_S) >= 0.3:
        add("subject_leaves_frame", "P2", _m("tracks.subject_leaves_frame"), _runs(out, STEP_S), 0.3, first(out))
    elif person_shot and _runs(side_cut, STEP_S) >= L["edge_min_s"] and kind != "group":
        add("subject_cut_by_edge", "P2", _m("tracks.subject_cut_by_edge"), _runs(side_cut, STEP_S),
            L["edge_min_s"], first(side_cut))
    elif _runs(edge, STEP_S) >= L["edge_min_s"] and kind != "group":
        add("subject_drifts_to_edge", "P3", _m("tracks.subject_drifts_to_edge"),
            met["max_outer_u"], L["edge_outer"], first(edge))
    if _runs(head, STEP_S) >= L["head_min_s"]:
        add("head_cut", "P2", _m("tracks.head_cut"), _runs(head, STEP_S),
            L["head_min_s"], first(head))
    if _runs(group_cut, STEP_S) >= 0.5:
        add("group_does_not_fit", "P2", _m("tracks.group_does_not_fit"),
            met["max_outer_u"], L["group_margin"], first(group_cut))
    if _runs(dom, STEP_S) >= L["dominant_min_s"]:
        add("subject_dominates", "P3", _m("tracks.subject_dominates"),
            met["max_area"], L["dominant_area"], first(dom))
    return issues, met


def temporal_issues(c: dict, dur: float, tracks: list[dict], w: int, h: int, clip_ann: dict | None = None,
                    limits: dict | None = None) -> tuple[list[dict], dict]:
    """Checks over the whole shot (every 0.25 s), with object positions from tracks at SOURCE time
    src_in + t*speed. Returns (issues, metrics). Only explicit `tracks` are used here; plain 0.2.x static
    annotations keep their 0.2.x checks in camera_issues (unchanged results)."""
    L = {**LIMITS, **(limits or {})}
    kfs = c.get("camera_keyframes") or []
    if not kfs or not tracks:
        return [], {}
    src0 = float(c.get("source_in_s", 0.0))
    speed = float(c.get("speed", 1.0))
    ts = shot_samples(dur)
    cams = [camera_at(kfs, t) for t in ts]
    vc = (c.get("view_class") or "").lower()
    person_shot = vc.startswith("person") or vc == "group"
    issues, met = [], {"samples": len(ts)}
    main = pick_subject(tracks, clip_ann or {}, vc)
    if main:
        # a deliberate turn AWAY from the person (person -> landscape) is a transition: the subject is judged
        # only while the camera rests on it (before the move), its leaving is the point of the shot
        net = math.degrees(math.acos(max(-1.0, min(1.0, sum(x * y for x, y in zip(
            direction(cams[0]["yaw"], cams[0]["pitch"]), direction(cams[-1]["yaw"], cams[-1]["pitch"])))))))
        idx = list(range(len(ts)))
        transition = net > 0.5 * cams[0]["hfov"]
        if transition:
            first_mv = next((i for i, cm in enumerate(cams) if math.degrees(math.acos(max(-1.0, min(1.0, sum(
                x * y for x, y in zip(direction(cams[0]["yaw"], cams[0]["pitch"]), direction(cm["yaw"], cm["pitch"])))))))
                > 2.0), len(ts))
            idx = list(range(max(1, first_mv)))
        fr = subject_frames([cams[i] for i in idx], [ts[i] for i in idx], main, src0, speed, w, h)
        iss, m = subject_checks(fr, [ts[i] for i in idx], main.get("kind", "person"), person_shot, L)
        issues += iss
        met["subject"] = dict(m, id=main.get("id"), **({"transition_hold_s": round(ts[idx[-1]], 2)} if transition else {}))

    def add(code, sev, msg, value=None, limit=None, at=None):
        issues.append(_issue(code, sev, msg, value, limit, at))
    first = lambda fl: next((ts[i] for i, f in enumerate(fl) if f), None)  # noqa: E731
    # occluders: the protagonist's own body is part of a person shot while the camera rests on him; while the
    # camera turns it counts as a transit through the body (T01 16-20 s)
    occ = [t for t in tracks if t.get("role") == "occluder"]
    if occ:
        moving = _moving_flags(cams)
        fr_all, fr_body = [], []
        for t, cam, mv in zip(ts, cams, moving):
            regs = [(o, track_at(o, src0 + t * speed)) for o in occ]
            other = [r for o, r in regs if r and not o.get("is_subject_body")]
            body = [r for o, r in regs if r and o.get("is_subject_body")]
            fr_all.append(coverage(cam, other + ([] if person_shot and not mv else body), w, h))
            fr_body.append(coverage(cam, body + other, w, h) if mv else 0.0)
        lim = L["occl_person"] if person_shot else L["occl_target"]
        met["occlusion"] = {"max": round(max(fr_all), 3), "end": round(fr_all[-1], 3),
                            "transit_max": round(max(fr_body), 3)}
        if fr_all[-1] > lim:
            add("occluded_target", "P2", _m("tracks.occluded_target"), round(fr_all[-1], 3), lim)
        elif _runs([f > lim for f in fr_all], STEP_S) >= 0.5:
            add("occluded_during_shot", "P2", _m("tracks.occluded_during_shot"),
                round(max(fr_all), 3), lim, first([f > lim for f in fr_all]))
        tb = [f > L["transit_body"] for f in fr_body]
        if _runs(tb, STEP_S) >= L["transit_min_s"]:
            add("transit_through_body", "P2", _m("tracks.transit_through_body"), round(max(fr_body), 3), L["transit_body"], first(tb))
    avoid = [t for t in tracks if t.get("role") == "avoid"]
    if avoid:
        sf = [coverage(cam, [r for r in (track_at(a, src0 + t * speed) for a in avoid) if r], w, h)
              for t, cam in zip(ts, cams)]
        met["avoid_max"] = round(max(sf), 3)
        if max(sf) > L["avoid"]:
            add("avoid_in_frame", "P3", _m("tracks.avoid_in_frame"), round(max(sf), 3), L["avoid"], first([x > L["avoid"] for x in sf]))
    fi, fm = foreground_issues(c, dur, tracks, w, h, L, cams, ts)
    issues += fi
    if fm:
        met["foreground"] = fm
    return issues, met


def foreground_issues(c: dict, dur: float, tracks: list[dict], w: int, h: int, limits: dict | None = None,
                      cams: list | None = None, ts: list | None = None) -> tuple[list[dict], dict]:
    """Contextual foreground: how much of the frame an annotated foreground takes, judged by its VALUE (depth /
    story / neutral / clutter from the visual review), never by surface type alone. Unannotated: only a P3
    request for a visual check when a landscape / route view looks mostly at the ground."""
    L = {**LIMITS, **(limits or {})}
    kfs = c.get("camera_keyframes") or []
    if not kfs:
        return [], {}
    ts = ts or shot_samples(dur)
    cams = cams or [camera_at(kfs, t) for t in ts]
    src0, speed = float(c.get("source_in_s", 0.0)), float(c.get("speed", 1.0))
    fgs = [t for t in tracks if t.get("role") == "foreground"]
    vc = (c.get("view_class") or "").lower()
    issues = []
    if fgs:
        sub = list(range(0, len(ts), 2))  # every 0.5 s is enough for a ground area
        best = None
        for fg in fgs:
            sh = [coverage(cams[i], [r] if (r := track_at(fg, src0 + ts[i] * speed)) else [], w, h) for i in sub]
            mean = sum(sh) / len(sh)
            lim = FG_LIMIT.get(fg.get("value", "neutral"), FG_LIMIT["neutral"])
            e = {"id": fg.get("id"), "surface": fg.get("surface"), "value": fg.get("value"),
                 "share_mean": round(mean, 2), "share_max": round(max(sh), 2), "limit": lim}
            best = e if best is None or mean - lim > best["share_mean"] - best["limit"] else best
            if mean > lim:
                sev = "P2" if (mean > lim + L["fg_hard"] or fg.get("value") == "clutter") else "P3"
                msg = _m("tracks.foreground_dominant", what=fg.get("surface") or fg.get("id"), value=fg.get("value"),
                         share=mean)
                issues.append({"code": "foreground_dominant", "severity": sev, "msg": msg, "msg_id": msg.id,
                               "msg_params": record(msg.id, **msg.params)["params"], "value": round(mean, 2),
                               "limit": lim})
        return issues, best or {}
    if vc in ("landscape", "route", "architecture"):
        g = sum(ground_share(cam, w, h) for cam in cams) / len(cams)
        if g > L["fg_unannotated"]:
            msg = _m("tracks.foreground_unverified", share=g)
            issues.append({"code": "foreground_unverified", "severity": "P3", "msg": msg, "msg_id": msg.id,
                           "msg_params": record(msg.id, **msg.params)["params"], "value": round(g, 2),
                           "limit": L["fg_unannotated"]})
            return issues, {"ground_share": round(g, 2)}
    return issues, {}


def _moving_flags(cams: list[dict], thr_fw: float = 0.1) -> list[bool]:
    out = [False]
    for a, b in zip(cams, cams[1:]):
        d = math.degrees(math.acos(max(-1.0, min(1.0, sum(x * y for x, y in zip(direction(a["yaw"], a["pitch"]),
                                                                              direction(b["yaw"], b["pitch"])))))))
        out.append(d / STEP_S / max(b["hfov"], 1.0) > thr_fw)
    return out


# ---------------------------------------------------------------- composition for a target aspect

def compose_static(track: dict, src_in: float, dur: float, base: dict, w: int, h: int, hfov_range: tuple,
                   kind: str | None = None, speed: float = 1.0, limits: dict | None = None,
                   keep_offset: bool = True) -> dict | None:
    """Static view that keeps a (moving) subject well composed for the WHOLE shot in a w x h frame.

    Searches yaw / pitch / hfov (within the class range of the target aspect) near the base view; cost = how far
    from the original framing (the editor's intent) + a small pull towards the original screen side of the
    subject. Hard constraints: subject inside the edge margin, head below the top, a group with margins, not
    filling the frame. None when nothing satisfies them (-> follow / slip / replace)."""
    L = {**LIMITS, **(limits or {})}
    kind = kind or track.get("kind", "person")
    ts = [min(dur, i * 0.5) for i in range(int(math.ceil(dur / 0.5)) + 1)]
    regs = [track_at(track, src_in + t * speed) for t in ts]
    known = [r for r in regs if r]
    if len(known) < max(1, 0.7 * len(regs)):
        return None
    ref = known[0]["yaw"]
    centre = norm_yaw(ref + sum(yaw_delta(ref, r["yaw"]) for r in known) / len(known))
    base_cam = dict(base, roll=0.0)
    off0 = yaw_delta(base["yaw"], centre)  # where the editor placed the subject (deg, + = right)
    lo, hi = hfov_range
    margin = L["group_margin"] if kind == "group" else min(L["edge_outer"], 0.72)
    best = None
    hf_opts = sorted({round(min(hi, max(lo, base["hfov"])), 1)} | {round(x, 1) for x in
                     (base["hfov"] + 6, base["hfov"] + 12, base["hfov"] + 20, hi) if lo <= x <= hi})
    for hf in hf_opts:
        half = math.degrees(math.atan(math.tan(math.radians(hf) / 2) * 0.35))
        for dp in (0, 2, 4, 6, 8, 10, -2, -4):
            pitch = base.get("pitch", 0.0) + dp
            for k in range(-24, 25):
                yaw = norm_yaw(centre + k * 1.5)
                cam = {"yaw": yaw, "pitch": pitch, "roll": 0.0, "hfov": hf}
                ok = True
                for r in known:
                    b = region_in_view(cam, r, w, h, 3)
                    if b is None or b["outer"] > margin or (kind == "person" and b["v1"] > 0.97) or \
                            b["area"] > L["dominant_area"] or (b["frame_h"] >= L["fill_height"] and b["frame_w"] >= L["fill_width"]):
                        ok = False
                        break
                if not ok:
                    continue
                off = yaw_delta(yaw, centre)
                side = 0.0
                if keep_offset and abs(off0) > 3:
                    want = math.copysign(min(abs(off0), half), off0)
                    side = abs(off - want) * 0.3
                cost = abs(yaw_delta(base["yaw"], yaw)) * 0.5 + abs(dp) * 0.8 + (hf - base["hfov"]) * 0.6 + side
                if best is None or cost < best["cost"]:
                    best = {"yaw": round(yaw, 2), "pitch": round(pitch, 2), "hfov": hf, "cost": round(cost, 2)}
        if best is not None and hf >= base["hfov"]:
            break  # the narrowest workable FOV wins; wider only when needed
    return best


def plan_follow(track: dict, src_in: float, dur: float, base: dict, w: int, h: int, cam_limits: dict,
                dead_band: float = 0.3, speed: float = 1.0, step: float = 0.5, smooth_s: float = 1.5) -> dict:
    """Gentle virtual-camera follow of a moving person; a static frame is always preferred.

    Lazy follow: the camera moves only by how much the subject leaves a dead band (|u| <= dead_band of the
    half-width), the path is low-pass filtered over ~1.5 s (a swinging pole or stride does not move the camera)
    and emitted as few eased keyframes. Peak speed / acceleration are checked against the activity profile;
    a path that cannot stay calm is rejected (mode 'rejected') - never a nervous camera."""
    ts = [min(dur, i * step) for i in range(int(math.ceil(dur / step)) + 1)]
    known = [(t, r) for t in ts if (r := track_at(track, src_in + t * speed))]
    res = {"track": track.get("id"), "known_share": round(len(known) / len(ts), 2)}
    if len(known) < max(2, 0.7 * len(ts)):
        res.update(mode="unknown", keyframes=None,
                   recommendation=_m("tracks.follow.unknown"))
        return res
    hfov = base["hfov"]
    band = math.degrees(math.atan(math.tan(math.radians(hfov) / 2) * dead_band))
    dy = [yaw_delta(base["yaw"], r["yaw"]) for _, r in known]
    cam_y, path = dy[0] if abs(dy[0]) > band else 0.0, []
    for d in dy:
        e = d - cam_y
        if abs(e) > band:
            cam_y += e - math.copysign(band, e)
        path.append(cam_y)
    k = max(1, int(round(smooth_s / step)))
    sm = [sum(path[max(0, i - k):i + k + 1]) / len(path[max(0, i - k):i + k + 1]) for i in range(len(path))]
    if max(sm) - min(sm) < 1.0:
        res.update(mode="static", keyframes=[{"t_s": 0, "yaw": round(norm_yaw(base["yaw"] + sm[0]), 2),
                                              "pitch": base.get("pitch", 0.0), "roll": 0, "hfov": hfov}],
                   note=_m("tracks.follow.static"))
        return res
    kt = [t for t, _ in known]
    # one calm move: hold - single eased pan - hold. A path that reverses (person walks back and forth) is not
    # followed at all (rejected -> static compromise): a camera that swings back is nervous by definition.
    diffs = [b - a for a, b in zip(sm, sm[1:])]
    if any(d > 0.3 for d in diffs) and any(d < -0.3 for d in diffs):
        res.update(mode="rejected", keyframes=None,
                   recommendation=_m("tracks.follow.back_and_forth"))
        return res
    i0 = next((i for i, v in enumerate(sm) if abs(v - sm[0]) > 0.5), 0)
    i1 = max(i0 + 1, next((i for i in range(len(sm) - 1, -1, -1) if abs(sm[i] - sm[-1]) > 0.5), len(sm) - 1) + 1)
    i1 = min(i1, len(sm) - 1)
    t0 = max(0.0, kt[i0] - step)
    t1 = max(t0 + 1.0, kt[i1])
    y0, y1 = norm_yaw(base["yaw"] + sm[0]), norm_yaw(base["yaw"] + sm[-1])
    kfs = [{"t_s": 0, "yaw": round(y0, 2), "pitch": base.get("pitch", 0.0), "roll": 0, "hfov": hfov}]
    if t0 > 0.05:
        kfs.append(dict(kfs[0], t_s=round(t0, 2)))
    kfs.append({"t_s": round(min(dur, t1), 2), "yaw": round(y1, 2), "pitch": base.get("pitch", 0.0), "roll": 0,
                "hfov": hfov, "ease": "smooth"})
    from .camera import analyze_motion
    m = analyze_motion(kfs, dur, cam_limits)
    calm = (m["peak_speed_fw"] <= cam_limits.get("drift_speed_fw", 0.15) * 1.5
            and m["peak_accel_fw"] <= cam_limits["max_peak_accel_fw"] and not m["stop_and_go"])
    res.update(mode="follow" if calm else "rejected", keyframes=kfs if calm else None,
               motion={x: m[x] for x in ("peak_speed_fw", "peak_accel_fw", "net_angle_deg", "stop_and_go")})
    if not calm:
        res["recommendation"] = _m("tracks.follow.not_calm")
    return res


# ---------------------------------------------------------------- annotations.json maintenance

def merge_tracks(ann: dict, media_tracks_in: dict, clips_in: dict | None = None) -> tuple[dict, list[str]]:
    """Add / replace tracks (by id) of media in annotations; returns (annotations, validation errors).
    Static 0.2.x keys (occluders / subjects / avoid) are never touched."""
    errs = []
    media = ann.setdefault("media", {})
    for mid, v in media_tracks_in.items():
        for tr in v.get("tracks", []):
            errs += [_m("tracks.v.media_prefix", media_id=mid, error=e) for e in validate_track(tr)]
        cur = {t["id"]: t for t in media.setdefault(mid, {}).get("tracks", [])}
        for tr in v.get("tracks", []):
            cur[tr["id"]] = tr
        media[mid]["tracks"] = list(cur.values())
    for key, v in (clips_in or {}).items():
        ann.setdefault("clips", {}).setdefault(key, {}).update(v)
    return ann, errs
