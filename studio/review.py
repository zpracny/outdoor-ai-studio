"""Editorial review of a timeline (before or after render): camera motion over time, occlusion, photo subject
protection, maps, pacing, motif repetition, neighbour similarity, shot scores, opening / climax strength.

Measured checks are real; aesthetic components come only from analysis/annotations.json (visual inspection)."""
from __future__ import annotations

import json
from pathlib import Path

from .camera import analyze_motion, camera_issues
from .common import read_json, run, tool, write_json
from .context import infer_activity
from .i18n import ids as _ids
from .i18n import m as _m
from .i18n import t as _t
from .i18n import with_id as _with_id
from .maps import map_clip_issues
from .pacing import near_limits
from .pacing import review as pacing_review
from .profiles import activity_profile, aspect_of, norm_class
from .scoring import (GENERIC_MOTIFS, adjacent_similarity, finding_msg, finding_msg_of, finding_reasons,
                      motif_near_limit, motif_repetition, shot_score, story_strength)
from .timeline import clip_duration
from .tracks import foreground_issues, media_tracks, temporal_issues
from .variety import layout_signatures, look_for, perspective, sequence_monotony, validate_look, wrap180

VERDICTS = ("OK", "OK WITH ACCEPTED FINDINGS", "NEEDS WORK")
ACCEPT_KINDS = ("director_decision", "source_limitation")
NOT_ACCEPTABLE = ("P0", "P1")
EDGE_MARGIN_DEG = 10.0

SIG_W, SIG_H = 32, 18


def frame_signatures(video: Path, clips: list[dict]) -> dict:
    """Grayscale 32x18 thumbnail at the middle of every shot of a rendered film."""
    out = {}
    for c in clips:
        t = c["timeline_start_s"] + clip_duration(c) / 2
        r = run([tool("ffmpeg"), "-v", "error", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1", "-vf",
                 f"scale={SIG_W}:{SIG_H}:flags=area,format=gray", "-f", "rawvideo", "-"], check=False, quiet=True,
                text_mode=False)
        if r.returncode == 0 and len(r.stdout) == SIG_W * SIG_H:
            out[c["id"]] = r.stdout
    return out


def ann_key(c: dict) -> str:
    """Version-independent key of a shot: '<media_id>@<source_in_s rounded to 0.5 s>' (photos: '<media_id>@photo')."""
    if c.get("kind") == "photo":
        return f"{c['media_id']}@photo"
    return f"{c['media_id']}@{round(float(c.get('source_in_s', 0)) * 2) / 2:.1f}"


def nearest_ann_key(c: dict, raw_clips: dict, within: float = 1.0) -> str | None:
    """0.3.3 D: an annotation key of the same media close to the shot's source time that review does not pair
    (off the 0.5 s grid or written differently) - only a hint in clip_unannotated, the pairing is unchanged."""
    if c.get("kind") == "photo":
        return None
    want, src = ann_key(c), float(c.get("source_in_s", 0))
    best = None
    for k in raw_clips:
        mid, _, t = k.partition("@")
        if mid != c.get("media_id") or k == want:
            continue
        try:
            d = abs(float(t) - src)
        except ValueError:
            continue
        if d <= within and (best is None or d < best[0]):
            best = (d, k)
    return best[1] if best else None


def resolve_clip_annotations(clips: list[dict], ann_clips: dict, per_timeline: dict | None = None) -> dict:
    """Priority: annotations["timelines"][<timeline stem>]["clips"][<clip id>] (framing of one version) merged over
    annotations["clips"]["<media_id>@<src>"] (content of the shot) over annotations["clips"][<clip id>]."""
    out = {}
    for c in clips:
        a = dict(ann_clips.get(ann_key(c)) or ann_clips.get(c["id"]) or {})
        a.update((per_timeline or {}).get(c["id"], {}))
        out[c["id"]] = a
    return out


def photo_subject_issues(c: dict, m: dict, ann: dict, aspect_wh: tuple[int, int]) -> list[dict]:
    from .aspect import cover_window
    fit = c.get("fit", "blur")
    box = ann.get("subject_box")
    if fit != "cover":
        return []
    if box is None:
        return [{"code": "photo_subject_unknown", "severity": "P3", "clip": c["id"],
                 **finding_msg("review.photo_subject_unknown")}]
    w, h = m.get("dimensions", [4000, 3000])
    if m.get("exif_orientation") in (5, 6, 7, 8):
        w, h = h, w
    wf, hf = cover_window(w, h, aspect_wh[0] / aspect_wh[1])
    z = float(c.get("zoom", 0.04)) + float(c.get("zoom_base", 0.0))
    left = (1 - wf) * float(c.get("crop_x", 0.5))
    top = (1 - hf) * float(c.get("crop_y", 0.5))
    # visible window at the end of the zoom (centred inside the crop)
    vw, vh = wf / (1 + z), hf / (1 + z)
    vl, vt = left + (wf - vw) / 2, top + (hf - vh) / 2
    x0, y0, x1, y1 = box
    if x0 < vl - 1e-3 or x1 > vl + vw + 1e-3 or y0 < vt - 1e-3 or y1 > vt + vh + 1e-3:
        return [{"code": "photo_subject_cropped", "severity": "P2", "clip": c["id"],
                 **finding_msg("review.photo_subject_cropped", x0=vl, x1=vl + vw, y0=vt, y1=vt + vh, box=box)}]
    return []


def _issue_clips(i: dict) -> list[str]:
    return list(i.get("clips") or ([i["clip"]] if i.get("clip") else []))


def validate_accepted(e: dict, clip_ids: set) -> list[str]:
    """One conscious acceptance = one concrete finding: code, the exact shots, reason, alternatives, kind.
    Errors are i18n.Msg texts (P4.1: ids review.accepted_*)."""
    errs = []
    if not isinstance(e, dict):
        return [_m("review.accepted_not_object")]
    code = e.get("code")
    if not isinstance(code, str) or not code.strip() or any(x in code for x in "*?") or code.lower() == "all":
        errs.append(_m("review.accepted_code"))
    clips = e.get("clips")
    if clips is None or not isinstance(clips, list):
        errs.append(_m("review.accepted_clips_list"))
    else:
        if not clips and not e.get("film_level"):
            errs.append(_m("review.accepted_clips_empty"))
        bad = [c for c in clips if not isinstance(c, str) or c not in clip_ids]
        if bad:
            errs.append(_m("review.accepted_clips_unknown", bad=bad))
    if not isinstance(e.get("reason"), str) or len(e["reason"].strip()) < 20:
        errs.append(_m("review.accepted_reason"))
    alts = e.get("alternatives")
    if not isinstance(alts, list) or not alts or not all(isinstance(a, str) and len(a.strip()) >= 5 for a in alts):
        errs.append(_m("review.accepted_alternatives"))
    if e.get("kind") not in ACCEPT_KINDS:
        errs.append(_m("review.accepted_kind", kinds=" | ".join(ACCEPT_KINDS)))
    return errs


def apply_accepted(issues: list[dict], entries: list, clips: list[dict], dur: dict) -> tuple[list[dict], dict]:
    """Mark findings accepted by a valid entry with the same code and EXACTLY the same shots (no bulk acceptance).
    P0/P1 can never be accepted. Invalid, unmatched or refused entries are reported (P3) - nothing disappears."""
    span = {c["id"]: (c["timeline_start_s"], c["timeline_start_s"] + dur[c["id"]]) for c in clips}
    ids = set(span)
    extra, used = [], []
    for n, e in enumerate(entries or []):
        errs = validate_accepted(e, ids)
        if errs:
            extra.append({"code": "accepted_invalid", "severity": "P3", "entry": n,
                          **finding_msg("review.accepted_invalid", entry=n, errors="; ".join(errs)),
                          "errors_ids": _ids(errs)})
            continue
        want = set(e["clips"])
        match = [i for i in issues if i["code"] == e["code"] and set(_issue_clips(i)) == want and not i.get("accepted")]
        if not match:
            extra.append({"code": "accepted_unmatched", "severity": "P3", "entry": n, "clips": e["clips"],
                          **finding_msg("review.accepted_unmatched", entry=n, code=e["code"], clips=e["clips"])})
            continue
        for i in match:
            if i.get("severity", "P3") in NOT_ACCEPTABLE:
                extra.append({"code": "accepted_refused", "severity": "P3", "entry": n, "clips": e["clips"],
                              **finding_msg("review.accepted_refused", entry=n, code=i["code"],
                                            severity=i["severity"])})
                continue
            ts = [span[c] for c in want] or [(0.0, sum(dur.values()))]
            i["accepted"] = {"reason": e["reason"], "alternatives": e["alternatives"], "kind": e["kind"],
                             "t0": round(min(t[0] for t in ts), 2), "t1": round(max(t[1] for t in ts), 2),
                             "entry": n}
            used.append(n)
    return issues + extra, {"entries": len(entries or []), "applied": sorted(set(used))}


def _occluder_near_edge(c: dict, occ: list | None, w: int, h: int, margin: float = EDGE_MARGIN_DEG) -> list[str]:
    """Static occluder sectors inside the frame or within `margin` degrees of its edge (start or end of the shot).
    T03 s09: a lever tip at the frame edge that the occlusion check (share of the frame) did not report."""
    import math
    out = []
    for o in occ or []:
        ya, yb = (o.get("yaw") or [None, None])[:2]
        pa, pb = (o.get("pitch") or [-90, 90])[:2]
        if ya is None or yb is None:
            continue
        yb2 = yb if yb >= ya else yb + 360.0
        for k in (c["camera_keyframes"][0], c["camera_keyframes"][-1]):
            hf = float(k.get("hfov", 90))
            vf = math.degrees(2 * math.atan(math.tan(math.radians(hf / 2)) * h / w))
            p = float(k.get("pitch", 0))
            if pb < p - vf / 2 - margin or pa > p + vf / 2 + margin:
                continue
            steps = max(2, int(yb2 - ya) + 1)
            dmin = min(abs(wrap180(ya + (yb2 - ya) * s / (steps - 1) - float(k["yaw"]))) for s in range(steps))
            if dmin - hf / 2 <= margin:
                out.append(o.get("what", _t("review.occluder_default")))
                break
    return sorted(set(out))


def dense_checks(clips: list[dict], dur: dict, issues: list[dict], motions: dict, temporal: dict,
                 ann_clips: dict, ann_media: dict, w: int, h: int, video: Path | None) -> list[dict]:
    """Shots the agent must look at in dense frames of the rendered film (0.3.1, C). Automatic review cannot
    replace this: T02 (person entering mid-shot, hidden head), T03 (lever at the frame edge, monotony)."""
    per: dict = {}

    def add(cid, why, interval):
        e = per.setdefault(cid, {"reasons": [], "interval": interval})
        if why not in e["reasons"]:
            e["reasons"].append(why)
        e["interval"] = min(e["interval"], interval)
    for c in clips:
        cid = c["id"]
        m = motions.get(cid)
        if m and not m.get("static") and not m.get("drift"):
            add(cid, _m("review.dense_camera_move"), 0.25)
        t = temporal.get(cid) or {}
        if t.get("subject"):
            add(cid, _m("review.dense_moving_subject"), 0.25)
        a = ann_clips.get(cid, {})
        if c.get("kind") == "360":
            occ = a.get("occluders") or (ann_media.get(c["media_id"]) or {}).get("occluders")
            near = _occluder_near_edge(c, occ, w, h)
            if near:  # static occluder + static camera: visible on the 1 s overview; with a camera move: dense
                moving = bool(m and not m.get("static") and not m.get("drift"))
                add(cid, _m("review.dense_occluder_edge", occluders=", ".join(near)), 0.25 if moving else 1.0)
            if a.get("subject") and not t.get("subject"):
                add(cid, _m("review.dense_subject_ends_only"), 0.5)
    for i in issues:
        if i.get("severity") not in ("P1", "P2", "P3") or i["code"].startswith("accepted_"):
            continue
        for cid in _issue_clips(i):
            if cid in dur:
                add(cid, _m("review.dense_sequence_monotony") if i["code"] == "sequence_monotony"
                    else _m("review.dense_finding", code=i["code"]),
                    1.0 if i["code"] in ("sequence_monotony", "near_limit", "sequence_unassessed",
                                         "alternatives_unexplored", "clip_unannotated", "look_invalid",
                                         "look_dir_measured") or i.get("severity") == "P3" else 0.5)
    v = f'"{video}"' if video else "<video>"
    out = []
    for c in clips:
        if c["id"] not in per:
            continue
        t0, t1 = c["timeline_start_s"], c["timeline_start_s"] + dur[c["id"]]
        e = per[c["id"]]
        out.append({"clip": c["id"], "t0": round(t0, 2), "t1": round(t1, 2), "interval": e["interval"],
                    "reasons": e["reasons"], "reasons_ids": _ids(e["reasons"]),
                    "cmd": f"frames {v} --interval {e['interval']:g} --start {max(0.0, t0 - 0.2):.2f} "
                           f"--end {t1 + 0.2:.2f}"})
    return out


def review_timeline(project_dir: Path, timeline_path: Path | None = None, video: Path | None = None,
                    write: bool = True, activity_override: str | dict | None = None,
                    extra_annotations: dict | None = None) -> dict:
    """`extra_annotations` (0.3.1): an overlay {"clips": {...}, "media": {...}} merged over annotations.json
    without writing it - used to re-measure reference films with new annotation fields."""
    project_dir = Path(project_dir)
    tl_path = Path(timeline_path) if timeline_path else project_dir / "timeline.json"
    tl = read_json(tl_path)
    no_keys = [str(c.get("id", "?")) for c in tl.get("clips", []) if c.get("kind") == "360" and not c.get("camera_keyframes")]
    if no_keys:  # P5: a clear message instead of a KeyError (found in the clean installation test)
        raise SystemExit(_t("review.no_keyframes", path=tl_path, clips=", ".join(no_keys)))
    media = read_json(project_dir / "media.json")
    project = read_json(project_dir / "project.json")
    from .annotations import project_annotations
    ann = project_annotations(project_dir, {})
    if extra_annotations:
        ann = dict(ann)
        for sec in ("clips", "media"):
            merged = {k: dict(v) for k, v in (ann.get(sec) or {}).items()}
            for k, v in (extra_annotations.get(sec) or {}).items():
                merged.setdefault(k, {}).update(v)
            ann[sec] = merged
    ann_media = ann.get("media", {})
    ann_clips = resolve_clip_annotations(tl["clips"], ann.get("clips", {}),
                                         ann.get("timelines", {}).get(tl_path.stem, {}).get("clips"))
    ctx_p = project_dir / "analysis" / "context.json"
    if activity_override:
        project = dict(project, activity=activity_override)
        ctx = infer_activity(media, project, ann)
    else:
        ctx = read_json(ctx_p) if ctx_p.exists() else infer_activity(media, project, ann)
    act = ctx.get("mix") if ctx.get("activity") == "mixed" and len(ctx.get("mix") or {}) > 1 else ctx.get("activity")
    prof = activity_profile(act, project.get("profile_overrides"))
    cam = prof["camera"]
    aspect = aspect_of(tl["width"], tl["height"])
    by_id = {m["id"]: m for m in media["media"]}
    clips = tl["clips"]
    dur = {c["id"]: clip_duration(c) for c in clips}
    film = sum(dur.values())
    issues: list[dict] = []
    motions: dict = {}
    cam_issues: dict = {}
    temporal: dict = {}
    uses_tracks = any((m or {}).get("tracks") for m in ann_media.values())
    moves = 0
    for c in clips:
        if c["kind"] != "360":
            continue
        m = analyze_motion(c["camera_keyframes"], dur[c["id"]], cam, float(tl.get("fps", 30)))
        motions[c["id"]] = m
        moves += 0 if m["static"] or m["peak_speed_fw"] <= cam.get("drift_speed_fw", 0.15) else len(m["moves"])
    mpm = moves / (film / 60.0) if film else 0.0
    first_move_flagged = False
    for c in clips:
        if c["kind"] != "360":
            continue
        cc = dict(c, _dur=dur[c["id"]])
        a = ann_clips.get(c["id"], {})
        occ = a.get("occluders") or ann_media.get(c["media_id"], {}).get("occluders")
        iss = camera_issues(cc, motions[c["id"]], cam, aspect, None, occ, a.get("subject"),
                            tl["width"], tl["height"])
        trk = media_tracks(ann_media.get(c["media_id"]), include_static=False)
        if trk:  # 0.3.0 temporal annotations: checks over the whole shot, in THIS aspect ratio
            t_iss, t_met = temporal_issues(cc, dur[c["id"]], trk, tl["width"], tl["height"], a)
            if t_met.get("subject"):  # the temporal check supersedes the end-of-shot static subject check
                iss = [i for i in iss if i["code"] != "subject_out_of_frame"]
            if t_met.get("occlusion"):
                iss = [i for i in iss if i["code"] not in ("occluded_target", "occluded_transit")
                       or i["code"] not in {x["code"] for x in t_iss}]
            iss += t_iss
            temporal[c["id"]] = t_met
        elif uses_tracks:  # only in projects that use 0.3.0 temporal annotations (0.2.x data: unchanged results)
            f_iss, f_met = foreground_issues(cc, dur[c["id"]], [], tl["width"], tl["height"])
            iss += f_iss
            if f_met:
                temporal[c["id"]] = {"foreground": f_met}
        req = norm_class(c.get("view_class"))
        avail = ann_media.get(c["media_id"], {}).get("available_views")
        if avail is not None and req.startswith("person_") and req not in [norm_class(x) for x in avail]:
            iss.append({"code": "impossible_perspective", "severity": "P1",
                        **finding_msg("review.impossible_perspective", view=req, available=avail)})
        for i in iss:
            i["clip"] = c["id"]
        cam_issues[c["id"]] = iss
        issues += iss
    if mpm > cam["max_moves_per_min"] and not first_move_flagged:
        issues.append({"code": "too_many_moves", "severity": "P3",
                       **finding_msg("review.too_many_moves", per_min=mpm, max=cam["max_moves_per_min"])})
    for c in clips:
        m = by_id.get(c["media_id"], {})
        if c["kind"] == "flat" and (m.get("kind") in ("map_animation", "graphic") or norm_class(c.get("view_class")) == "map"):
            for i in map_clip_issues(c, m, aspect, film, prof.get("map_share_max", 0.25)):
                i["clip"] = c["id"]
                issues.append(i)
        if c["kind"] == "photo":
            issues += photo_subject_issues(c, m, ann_clips.get(c["id"], {}), (tl["width"], tl["height"]))
    issues += pacing_review(clips, dur, prof, aspect, film)
    rep = motif_repetition(clips, ann_clips, prof, ann.get("leitmotifs"))
    issues += rep
    sigs = frame_signatures(Path(video), clips) if video else None
    sim = adjacent_similarity(clips, ann_clips, sigs)
    issues += sim
    repeated = {cid for r in rep for cid in r["clips"][prof.get("motif_max_repeats", 2):]}
    simn = {x["clips"][1] for x in sim}
    scores = {}
    for c in clips:
        if norm_class(c.get("view_class")) == "map":
            continue
        s = shot_score(c, ann_clips.get(c["id"]), prof, motions.get(c["id"]), cam_issues.get(c["id"]),
                       c["id"] in repeated, c["id"] in simn)
        scores[c["id"]] = s
    if any(ann_clips.values()):  # with no annotations at all, story_unscored + "annotations: chybí" already say it once
        for c in clips:
            s = scores.get(c["id"])
            if s and s["unscored"]:
                near = nearest_ann_key(c, ann.get("clips") or {})
                issues.append({"code": "clip_unannotated", "severity": "P3", "clip": c["id"],
                               **(finding_msg("review.clip_unannotated_near", near=repr(near), want=repr(ann_key(c)))
                                  if near else finding_msg("review.clip_unannotated"))})
    visual = {k: v["score"] for k, v in scores.items()
              if any(v["components"][x]["confidence"] == "visual" for x in ("aesthetic", "story", "environment"))}
    story = story_strength(clips, visual, dur, prof, film, ann_clips)
    issues += story.get("issues", [])
    # 0.3.1 A: sequential monotony by the visual formula of the FINAL framing in this aspect ratio
    default_aspect = project.get("aspect_ratio") or "16:9"
    looks = {c["id"]: look_for(c, ann_clips.get(c["id"], {}), ann_media.get(c["media_id"]), aspect, default_aspect)
             for c in clips}
    for c in clips:
        a = ann_clips.get(c["id"], {})
        for lk in [a.get("look")] + list((a.get("looks") or {}).values()):
            errs = validate_look(lk) if lk else []
            if errs:
                issues.append({"code": "look_invalid", "severity": "P3", "clip": c["id"],
                               **finding_reasons("review.look_invalid", errs)})
        for n in looks[c["id"]]["_notes"]:
            issues.append({"code": "look_dir_measured", "severity": "P3", "clip": c["id"], **finding_msg_of(n)})
    layout = layout_signatures(Path(video), clips, dur) if video else None
    seq_iss, seq_info = sequence_monotony(clips, dur, looks, prof, film, ann_clips, GENERIC_MOTIFS, layout)
    issues += seq_iss
    # 0.3.1 B: perspectives (information; P3 only for an undocumented exploration of a forward-dominated film)
    per_iss, per_info = perspective(clips, dur, looks, ann_clips)
    issues += per_iss
    # 0.3.1 D: limits are warnings - narrow passes are made visible, never optimised for
    issues += motif_near_limit(clips, ann_clips, prof, ann.get("leitmotifs"))
    issues += near_limits(clips, dur, prof)
    issues, acc_info = apply_accepted(issues, tl.get("accepted") or [], clips, dur)
    sev, acc = {}, {}
    for i in issues:
        bucket = acc if i.get("accepted") else sev
        bucket[i.get("severity", "P3")] = bucket.get(i.get("severity", "P3"), 0) + 1
    dense = dense_checks(clips, dur, [i for i in issues], motions, temporal, ann_clips, ann_media,
                         tl["width"], tl["height"], Path(video) if video else None)
    if sev.get("P0") or sev.get("P1") or sev.get("P2"):
        verdict = "NEEDS WORK"
    elif acc:
        verdict = "OK WITH ACCEPTED FINDINGS"
    else:
        verdict = "OK"
    res = {"timeline": str(tl_path), "film_s": round(film, 2), "aspect": aspect,
           "activity": {"used": prof.get("name"), "mix": prof.get("mix"), "context": ctx.get("activity"),
                        "confidence": ctx.get("confidence"), "evidence": ctx.get("evidence"),
                        "evidence_ids": ctx.get("evidence_ids") or _ids(ctx.get("evidence"))},
           "camera": {k: v for k, v in motions.items()}, "camera_moves_per_min": round(mpm, 2),
           "temporal": temporal,
           "scores": scores, "story": {k: v for k, v in story.items() if k != "issues"},
           "issues": issues, "severity_counts": sev, "accepted_counts": acc, "accepted": acc_info,
           **_with_id({}, "annotations", _m("review.annotations_yes") if ann else _m("review.annotations_missing")),
           "annotations_present": bool(ann),
           "variety": {**seq_info, "looks": {k: {f: sorted(v[f]) if v[f] else None
                                                 for f in ("dir", "fg", "main", "depth")} | _with_id({}, "source", v["_src"])
                                             for k, v in looks.items()}},
           "perspective": per_info,
           "dense_checks": dense, "visual_check_required": True,
           "verdict": verdict}
    if write:
        out = project_dir / "analysis" / f"review_{tl_path.stem}.json"
        write_json(out, res)
        res["written"] = str(out)
    return res


def format_review(r: dict) -> str:
    head = {"name": Path(r["timeline"]).name, "film_s": r["film_s"], "aspect": r["aspect"],
            "profile": r["activity"]["used"], "context": r["activity"]["context"],
            "confidence": r["activity"]["confidence"], "verdict": r["verdict"],
            "severity": json.dumps(r["severity_counts"])}
    lines = [_t("review.fmt.header_accepted", **head, accepted=json.dumps(r.get("accepted_counts")))
             if r.get("accepted_counts") else _t("review.fmt.header", **head)]
    for i in sorted([x for x in r["issues"] if not x.get("accepted")], key=lambda x: x.get("severity", "P3")):
        where = i.get("clip") or ",".join(i.get("clips", []))
        val = f" [{i['value']} / limit {i['limit']}]" if i.get("limit") is not None else ""
        lines.append(f"  {i.get('severity', 'P3')} {i['code']:22s} {where:16s} {i['msg']}{val}")
    accd = [x for x in r["issues"] if x.get("accepted")]
    if accd:
        lines.append("  " + _t("review.fmt.accepted_heading"))
        for i in accd:
            a = i["accepted"]
            lines.append(f"  {i.get('severity', 'P3')} {i['code']:22s} {','.join(_issue_clips(i)) or 'film':16s} "
                         f"{a['t0']:.1f}–{a['t1']:.1f} s [{a['kind']}] "
                         + _t("review.fmt.accepted_detail", reason=a["reason"], alternatives="; ".join(a["alternatives"])))
    v = r.get("variety") or {}
    p = r.get("perspective") or {}
    if v:
        lines.append("  " + _t("review.fmt.variety", window=v.get("window_s"), max_coverage=v.get("max_coverage"),
                                max_share=v.get("max_share"), assessed=v.get("assessed_clips")))
    if p and p.get("clips_360"):
        lines.append("  " + _t("review.fmt.perspective", seconds=p.get("seconds_by_dir"), forward=p.get("forward_share"),
                                reference=p.get("reference")))
    if r.get("dense_checks"):
        lines.append("  " + _t("review.fmt.dense_heading"))
        for d in r["dense_checks"]:
            lines.append(f"    {d['clip']:6s} {d['t0']:6.1f}–{d['t1']:6.1f} s  {', '.join(d['reasons'])}")
            lines.append(f"           {d['cmd']}")
    lines.append("  " + _t("review.fmt.verdict_note", verdict=r["verdict"]))
    sc = [(k, v) for k, v in r["scores"].items()]
    if sc:
        lines.append("  " + _t("review.fmt.scores") + " " + ", ".join(
            f"{k} –" if v["score"] is None else
            f"{k} {v['score']:.0f}" + ("" if v.get("reliability", "high") == "high" else f" ({v['reliability']})")
            for k, v in sc))
    return "\n".join(lines)
