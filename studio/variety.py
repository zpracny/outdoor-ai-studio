"""0.3.1 - sequence variety (A) and exploration of 360 perspectives (B).

A. Sequential monotony. The neighbour / class / motif-name checks of 0.3.0 let a film pass whose middle part was a
   row of differently NAMED shots with the same picture (T03 28-64 s: view ahead, asphalt and guardrail below,
   peaks behind). Shots are therefore compared by a small fixed vocabulary of what the FINAL frame shows - the
   "visual formula" (look) written by video-vision for the target aspect ratio:
       look = {dir: forward|side|back|up|down, fg: [...], main: [...], depth: near|mid|far}
   (lists allowed for several significant elements, "unknown" for uncertain values). A sliding window of
   15-30 s finds stretches where one formula covers most of the time; overlapping hits are merged into one
   readable time span. Pixel similarity (colour layout) is only supplementary evidence - on T01-T03 it did not
   separate a varied film from a monotonous one.

B. Perspectives. The direction of travel (`travel_yaw`) - or, for a static scene, a neutral reference
   (`reference_yaw`) or "unknown" - lets the review say which share of the 360 footage looks ahead. No quota:
   only an undocumented exploration (no `views_considered`) of a strongly forward-dominated film is reported."""
from __future__ import annotations

import math
import statistics
from pathlib import Path

from .common import run, tool
from .i18n import m as _m
from .i18n import t as _t
from .profiles import norm_class
from .scoring import finding_msg

LOOK_FIELDS = ("dir", "fg", "main", "depth")
VOCAB = {
    "dir": {"forward", "side", "back", "up", "down"},
    "fg": {"road", "gravel", "trail", "guardrail", "railing", "wall", "rock", "vegetation", "grass", "water", "snow",
           "rider", "person", "bike", "handlebar", "building", "vehicle", "none"},
    "main": {"peaks", "ridge", "valley", "gorge", "forest", "water", "lake", "river", "structure", "tunnel", "bridge",
             "person", "group", "field", "meadow", "town", "village", "sky", "detail", "road", "rock", "snow", "map",
             "photo"},
    "depth": {"near", "mid", "far"},
}
# Shots are COMPARED by coarse categories: a viewer perceives "barrier beside the road" or "mountains behind",
# not the word wall vs guardrail or peaks vs ridge - comparing fine words would let a new word pass as a new
# picture (the same weakness as a renamed motif). The fine words stay in the record and in the messages.
COARSE = {
    "fg": {"road": "surface", "gravel": "surface", "trail": "surface", "snow": "surface",
           "guardrail": "barrier", "railing": "barrier", "wall": "barrier",
           "rock": "nature", "vegetation": "nature", "grass": "nature", "water": "nature",
           "rider": "body", "person": "body", "bike": "body", "handlebar": "body",
           "building": "built", "vehicle": "built", "none": "none"},
    "main": {"peaks": "mountains", "ridge": "mountains", "rock": "mountains", "snow": "mountains",
             "valley": "valley", "gorge": "valley", "river": "valley", "lake": "valley", "water": "valley",
             "forest": "green", "meadow": "green", "field": "green",
             "structure": "built", "tunnel": "built", "bridge": "built", "town": "built", "village": "built",
             "road": "built", "person": "people", "group": "people",
             "sky": "sky", "detail": "detail", "map": "map", "photo": "photo"},
}
UNKNOWN = {"unknown", "?", "", None}
PERSON_CLASSES = {"person_front", "person_side", "person_rear", "group"}
NEEDS_LOOK_KINDS = ("360", "flat")
DIR_FORWARD_DEG, DIR_BACK_DEG, DIR_VERTICAL_DEG = 35.0, 145.0, 35.0
FORWARD_SHARE_NOTE = 0.8  # perspective: above this share of forward views an undocumented exploration is noted (P3)
MIN_KNOWN_DIR_SHOTS = 3   # a share computed from fewer shots with a known direction says nothing (T02: 1 of 5)


def _set(v) -> frozenset | None:
    """Field value -> set of known words; None = unknown (missing, 'unknown', or only unknown words)."""
    vals = v if isinstance(v, (list, tuple, set)) else [v]
    out = frozenset(str(x).strip().lower() for x in vals if x not in UNKNOWN and str(x).strip().lower() not in UNKNOWN)
    return out or None


def validate_look(look: dict) -> list[str]:
    errs = []
    if not isinstance(look, dict):
        return [_m("variety.look_not_object")]
    for f in LOOK_FIELDS:
        s = _set(look.get(f))
        bad = sorted((s or set()) - VOCAB[f])
        if bad:
            errs.append(_m("variety.look_unknown_values", field=f, bad=bad, allowed=sorted(VOCAB[f])))
    unc = look.get("uncertain", [])
    if not isinstance(unc, list) or any(x not in LOOK_FIELDS for x in unc):
        errs.append(_m("variety.look_uncertain_invalid", fields=LOOK_FIELDS))
    return errs


def wrap180(a: float) -> float:
    return ((a + 180.0) % 360.0) - 180.0


def view_direction(c: dict, ref_yaw: float | None, vertical: bool = True) -> str | None:
    """Direction of the framing of a 360 clip relative to the reference (travel / neutral), from its keyframes.
    vertical=False (0.3.3 F): the pitch is not turned into up / down (a person framed from a low mount)."""
    kfs = c.get("camera_keyframes") or []
    if not kfs:
        return None
    a, b = kfs[0], kfs[-1]
    pitch = (float(a.get("pitch", 0)) + float(b.get("pitch", 0))) / 2
    if vertical and pitch >= DIR_VERTICAL_DEG:
        return "up"
    if vertical and pitch <= -DIR_VERTICAL_DEG:
        return "down"
    if ref_yaw is None:
        return None
    ya, yb = float(a["yaw"]), float(b["yaw"])
    yaw = ya + wrap180(yb - ya) / 2
    d = abs(wrap180(yaw - float(ref_yaw)))
    return "forward" if d <= DIR_FORWARD_DEG else "back" if d >= DIR_BACK_DEG else "side"


def subject_in_vertical_fov(c: dict, clip_ann: dict, media_ann: dict | None, aspect: str) -> bool | None:
    """0.3.3 F: is the shot's person (clip `subject` {yaw, pitch} or its subject track at the shot's source time)
    inside the vertical field of view of the framing? None = the position is not known."""
    from .common import ASPECTS, vfov_from_hfov
    kfs = c.get("camera_keyframes") or []
    if not kfs:
        return None
    a, b = kfs[0], kfs[-1]
    cam_p = (float(a.get("pitch", 0)) + float(b.get("pitch", 0))) / 2
    w, h = ASPECTS.get(aspect, (1920, 1080))
    vfov = vfov_from_hfov(float(a.get("hfov", 100)), w, h)
    pitches = []
    s = (clip_ann or {}).get("subject")
    if isinstance(s, dict) and isinstance(s.get("pitch"), (int, float)):
        pitches.append((float(s["pitch"]), 0.0))
    if not pitches and media_ann:
        from .tracks import media_tracks, pick_subject, track_at
        tr = pick_subject(media_tracks(media_ann, include_static=False), clip_ann or {}, c.get("view_class"))
        if tr:
            src0, dur = float(c.get("source_in_s", 0.0)), float(c.get("duration_s") or 0.0)
            for t in (src0, src0 + dur * float(c.get("speed", 1.0)) / 2):
                r = track_at(tr, t)
                if r:
                    pitches.append((r["pitch"], r.get("half_h", 0.0)))
    if not pitches:
        return None
    return any(abs(p - cam_p) - hh <= vfov / 2 for p, hh in pitches)


def reference_of(media_ann: dict | None, clip_ann: dict | None) -> tuple[float | None, str]:
    """(yaw, kind): travel direction, a neutral reference of a static scene, or (None, 'unknown')."""
    for src in (clip_ann or {}, media_ann or {}):
        tv = src.get("travel_yaw")
        if isinstance(tv, (int, float)) and not isinstance(tv, bool):
            return float(tv), "travel"
        if src.get("motion") == "static" or tv == "static":
            ry = src.get("reference_yaw")
            if isinstance(ry, (int, float)) and not isinstance(ry, bool):
                return float(ry), "reference"
            return None, "static_unknown"
    return None, "unknown"


def look_for(c: dict, clip_ann: dict, media_ann: dict | None, aspect: str, default_aspect: str) -> dict:
    """Normalised visual formula of a shot IN THIS ASPECT RATIO, with provenance.

    Order: clip annotation looks[aspect] -> look (only when written for this aspect; look.aspect defaults to the
    project's aspect) -> derived from the class for maps, photos and persons. For 360 shots the direction is
    measured from the keyframes when a reference direction is known (the actual framing wins over a typed one)."""
    vc = norm_class(c.get("view_class"))
    raw, src = None, None
    looks = clip_ann.get("looks") or {}
    if isinstance(looks, dict) and looks.get(aspect):
        raw, src = looks[aspect], f"looks[{aspect}]"
    elif clip_ann.get("look") and clip_ann["look"].get("aspect", default_aspect) == aspect:
        raw, src = clip_ann["look"], "look"
    out = {f: _set((raw or {}).get(f)) for f in LOOK_FIELDS}
    notes = []
    if raw is None:
        if vc == "map":
            out["main"], src = frozenset({"map"}), _m("variety.src_class", view_class="map")
        elif c.get("kind") == "photo":
            out["main"], src = frozenset({"photo"}), _m("variety.src_class", view_class="photo")
        elif vc in PERSON_CLASSES:
            out["main"], src = frozenset({"person" if vc != "group" else "group"}), _m("variety.src_class", view_class=vc)
    if c.get("kind") == "360":
        ref, kind = reference_of(media_ann, clip_ann)
        # 0.3.3 F: a static scene has no direction of travel - forward / side / back against its neutral reference
        # means nothing, so only the vertical direction is measured (T04: 7 false look_dir_measured)
        static = kind in ("reference", "static_unknown")
        vertical = True
        if vc in PERSON_CLASSES:
            # framing a person: the camera tilt follows the person (low mount, rider above it - T05 pitch 40-45),
            # it is not a look at the sky / ground. Up / down only when the person is known to be OUT of the frame.
            vertical = subject_in_vertical_fov(c, clip_ann, media_ann, aspect) is False
        d = view_direction(c, None if static else ref, vertical=vertical)
        if d:
            if out["dir"] and d not in out["dir"]:
                notes.append(_m("variety.dir_measured", written=sorted(out["dir"]), measured=d))
            out["dir"] = frozenset({d})
        out["_ref"] = kind
    out["_src"] = src
    out["_notes"] = notes
    out["_needs"] = c.get("kind") in NEEDS_LOOK_KINDS and vc not in PERSON_CLASSES and vc != "map"
    return out


def known_fields(look: dict) -> int:
    return sum(1 for f in LOOK_FIELDS if look.get(f))


def coarse(field: str, values: frozenset) -> frozenset:
    m = COARSE.get(field)
    return frozenset(m.get(v, v) for v in values) if m else values


def look_similarity(a: dict, b: dict) -> float | None:
    """Mean Jaccard agreement of the coarse categories over the fields known in both shots; None when fewer
    than 3 fields are comparable (unknown / uncertain values are not guessed)."""
    fs = [f for f in LOOK_FIELDS if a.get(f) and b.get(f)]
    if len(fs) < 3:
        return None
    tot = 0.0
    for f in fs:
        x, y = coarse(f, a[f]), coarse(f, b[f])
        tot += len(x & y) / len(x | y)
    return tot / len(fs)


def window_s(profile: dict, film_s: float) -> float:
    w = profile.get("variety_window_s")
    return float(w) if w else max(15.0, min(30.0, film_s / 4.0))


def _common(looks: list[dict]) -> str:
    parts = []
    for f in LOOK_FIELDS:
        cnt: dict = {}
        for lk in looks:
            for v in lk.get(f) or ():
                cnt[v] = cnt.get(v, 0) + 1
        shared = sorted(v for v, n in cnt.items() if n >= max(2, math.ceil(len(looks) * 0.6)))
        if shared:
            parts.append(", ".join(shared))
    return " · ".join(parts) or _t("variety.common_fallback")


def sequence_monotony(clips: list[dict], durations: dict, looks: dict, profile: dict, film_s: float,
                      ann_clips: dict | None = None, generic_motifs: set | None = None,
                      layout: dict | None = None) -> tuple[list[dict], dict]:
    """Findings `sequence_monotony` (P2), `near_limit` (P3) and `sequence_unassessed` (P3) + a summary."""
    W = min(window_s(profile, film_s), film_s) if film_s else 0.0
    share = float(profile.get("variety_max_share", 0.6))
    min_n = int(profile.get("variety_min_shots", 3))
    thr = float(profile.get("variety_pair_similarity", 0.75))
    near_band = float(profile.get("variety_near_band", 0.05))
    span = {c["id"]: (c["timeline_start_s"], c["timeline_start_s"] + durations[c["id"]]) for c in clips}
    sim: dict = {}
    for i, a in enumerate(clips):
        for b in clips[i:]:
            s = 1.0 if a is b else look_similarity(looks[a["id"]], looks[b["id"]])
            sim[(a["id"], b["id"])] = sim[(b["id"], a["id"])] = s
    hits, near, windows = [], [], []
    starts = [0.0] if film_s <= W else [float(t) for t in range(0, int(math.floor(film_s - W)) + 1)]
    for t0 in starts:
        t1 = t0 + W
        ins = [(c["id"], min(span[c["id"]][1], t1) - max(span[c["id"]][0], t0)) for c in clips]
        ins = [(cid, ov) for cid, ov in ins if ov > 0.5]
        best = None
        for seed, _ in ins:
            if known_fields(looks[seed]) < 3:
                continue
            cl = [(cid, ov) for cid, ov in ins if (sim.get((seed, cid)) or 0.0) >= thr]
            cov = sum(ov for _, ov in cl) / W
            if best is None or cov > best[1]:
                best = ([cid for cid, _ in cl], cov)
        windows.append({"t0": t0, "t1": round(t1, 2), "coverage": round(best[1], 3) if best else None})
        if best and len(best[0]) >= min_n:
            if best[1] >= share:
                hits.append((t0, t1, best[0], best[1]))
            elif best[1] >= share - near_band:
                near.append((t0, t1, best[0], best[1]))
    issues = []
    hit_segs = _merge(hits)
    near_segs = [s for s in _merge(near) if not any(s["clips"] <= h["clips"] for h in hit_segs)]
    for code, sev, segs in (("sequence_monotony", "P2", hit_segs), ("near_limit", "P3", near_segs)):
        for seg in segs:
            cids = sorted(seg["clips"], key=lambda x: span[x][0])
            a, b = span[cids[0]][0], span[cids[-1]][1]
            lk = [looks[x] for x in cids]
            # P4.1: one message id per variant (renamed motifs / supplementary layout distance), no glued pieces
            params = {"a": a, "b": b, "n": len(cids), "common": _common(lk), "coverage": seg["coverage"], "window": W}
            mid = "variety.sequence_monotony" if code == "sequence_monotony" else "variety.sequence_near_limit"
            if code == "near_limit":
                params["share"] = share
            motifs = [set((ann_clips or {}).get(x, {}).get("motifs") or []) - (generic_motifs or set()) for x in cids]
            if code == "sequence_monotony" and sum(1 for mo in motifs if mo) >= 2 and \
                    len({frozenset(mo) for mo in motifs if mo}) >= 2:
                names = sorted({n for mo in motifs for n in mo})
                mid += "_renamed"
                params["names"] = ", ".join(names[:6])
            if layout:
                ds = [layout_distance(layout[x], layout[y]) for i, x in enumerate(cids) for y in cids[i + 1:]
                      if x in layout and y in layout]
                allp = [layout_distance(layout[x], layout[y]) for i, x in enumerate(layout) for y in list(layout)[i + 1:]]
                if ds and allp:
                    mid += "_layout"
                    params.update(dist=statistics.mean(ds), film_dist=statistics.mean(allp))
            issues.append({"code": code, "severity": sev, "clips": cids, "t0": round(a, 2), "t1": round(b, 2),
                           "coverage": round(seg["coverage"], 3), **finding_msg(mid, **params),
                           **({"check": "sequence_monotony"} if code == "near_limit" else {})})
    need = [c["id"] for c in clips if looks[c["id"]]["_needs"] and known_fields(looks[c["id"]]) < 3]
    if need:
        issues.append({"code": "sequence_unassessed", "severity": "P3", "clips": need,
                       **finding_msg("variety.sequence_unassessed", n=len(need))})
    covs = [w["coverage"] for w in windows if w["coverage"] is not None]
    info = {"window_s": round(W, 2), "max_share": share, "pair_similarity": thr, "min_shots": min_n,
            "max_coverage": round(max(covs), 3) if covs else None,
            "assessed_clips": sum(1 for c in clips if known_fields(looks[c["id"]]) >= 3),
            "unassessed_clips": need, "segments": [{k: i[k] for k in ("t0", "t1", "clips", "coverage")}
                                                   for i in issues if i["code"] == "sequence_monotony"]}
    return issues, info


def _merge(rows: list[tuple]) -> list[dict]:
    """Overlapping windows whose clusters share a shot -> one time span."""
    segs: list[dict] = []
    for t0, t1, cids, cov in rows:
        if segs and t0 <= segs[-1]["t1"] and set(cids) & segs[-1]["clips"]:
            segs[-1]["t1"] = t1
            segs[-1]["clips"] |= set(cids)
            segs[-1]["coverage"] = max(segs[-1]["coverage"], cov)
        else:
            segs.append({"t0": t0, "t1": t1, "clips": set(cids), "coverage": cov})
    return segs


def perspective(clips: list[dict], durations: dict, looks: dict, ann_clips: dict) -> tuple[list[dict], dict]:
    """Share of the 360 landscape / route footage (no person shots) per direction; information, no quota."""
    by: dict = {}
    scope = [c for c in clips if c.get("kind") == "360" and norm_class(c.get("view_class")) not in PERSON_CLASSES]
    for c in scope:
        d = looks[c["id"]].get("dir")
        k = next(iter(d)) if d and len(d) == 1 else ("mixed" if d else "unknown")
        by[k] = round(by.get(k, 0.0) + durations[c["id"]], 2)
    known = sum(v for k, v in by.items() if k != "unknown")
    fwd = by.get("forward", 0.0)
    share = round(fwd / known, 3) if known else None
    refs: dict = {}
    for c in scope:
        r = looks[c["id"]].get("_ref", "unknown")
        refs[r] = refs.get(r, 0) + 1
    issues = []
    n_known = sum(1 for c in scope if looks[c["id"]].get("dir"))
    if share is not None and share > FORWARD_SHARE_NOTE and n_known >= MIN_KNOWN_DIR_SHOTS:
        undoc = [c["id"] for c in scope if looks[c["id"]].get("dir") == frozenset({"forward"})
                 and not (ann_clips.get(c["id"]) or {}).get("views_considered")]
        if undoc:
            issues.append({"code": "alternatives_unexplored", "severity": "P3", "clips": undoc,
                           **finding_msg("variety.alternatives_unexplored", share=share, n=len(undoc))})
    return issues, {"seconds_by_dir": by, "forward_share": share, "reference": refs, "clips_360": len(scope),
                    "known_dir_clips": n_known}


# ------------------------------------------------------------------ supplementary pixel evidence

def layout_signatures(video: Path, clips: list[dict], durations: dict) -> dict:
    """Colour layout per shot: 3 frames (20/50/80 %), 16x9 RGB -> 3 rows x 4 columns of mean R,G,B + saturation."""
    out = {}
    for c in clips:
        vecs = []
        for f in (0.2, 0.5, 0.8):
            t = c["timeline_start_s"] + durations[c["id"]] * f
            r = run([tool("ffmpeg"), "-v", "error", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1", "-vf",
                     "scale=16:9:flags=area", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], check=False, quiet=True,
                    text_mode=False)
            if r.returncode == 0 and len(r.stdout) == 16 * 9 * 3:
                vecs.append(_layout(r.stdout))
        if vecs:
            out[c["id"]] = [sum(x) / len(vecs) for x in zip(*vecs)]
    return out


def _layout(b: bytes) -> list[float]:
    v = []
    for gy in range(3):
        for gx in range(4):
            px = [(b[(y * 16 + x) * 3], b[(y * 16 + x) * 3 + 1], b[(y * 16 + x) * 3 + 2])
                  for y in range(gy * 3, gy * 3 + 3) for x in range(gx * 4, gx * 4 + 4)]
            v += [sum(p[i] for p in px) / len(px) / 255 for i in range(3)]
            v.append(sum((max(p) - min(p)) / 255 for p in px) / len(px))
    return v


def layout_distance(a: list[float], b: list[float]) -> float:
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)) / len(a))


# ------------------------------------------------------------------ B: ring of views for stills --ring

def ring_rows(ref_yaw: float, n: int, pitches: list[float], hfov: float) -> list[list[tuple[float, float, float, str]]]:
    """Rows (one per pitch) of n views evenly round the sphere starting at the reference direction."""
    if n < 1:
        raise ValueError(_t("variety.ring_invalid"))
    rows = []
    for p in pitches:
        row = []
        for k in range(n):
            rel = round(360.0 * k / n, 1)
            yaw = round(wrap180(ref_yaw + rel), 1)
            row.append((yaw, float(p), float(hfov), f"rel {wrap180(rel):+.0f}"))
        rows.append(row)
    return rows
