"""aspect-ratio-director: per-format composition. 16:9 (<=1920x1080), 9:16 (<=1080x1920), 1:1 (<=1080x1080).

A vertical film is re-framed from the 360 source (new FOV, subject centred) and photos get their own crop -
never a mechanical centre crop of the horizontal version. Maps are never cropped."""
from __future__ import annotations

import copy

from .camera import adapt_keyframes, has_position
from .i18n import m as _m, t as _t
from .profiles import aspect_profile, norm_class

OUT_RATIO = {"16:9": 16 / 9, "9:16": 9 / 16, "1:1": 1.0}
PHOTO_BG = ("blur", "blur_dark", "neutral", "black")


def size_ok(width: int, height: int) -> list[str]:
    errs = []
    r = width / height if height else 0
    match = [a for a, v in OUT_RATIO.items() if abs(v - r) < 0.01]
    if not match:
        return [_m("aspect.size_ratio", width=width, height=height)]
    mx = aspect_profile(match[0])["max_size"]
    if width > mx[0] or height > mx[1]:
        errs.append(_m("aspect.size_max", width=width, height=height, max_w=mx[0], max_h=mx[1], aspect=match[0]))
    return errs


def _why(d: dict, reason_id: str, **params) -> dict:
    """reason = text for people (CLI language) + its language-independent identity reason_id / reason_params."""
    d.update(reason=_t(reason_id, **params), reason_id=reason_id, reason_params=params)
    return d


def cover_window(img_w: int, img_h: int, out_ratio: float) -> tuple[float, float]:
    """Size of the cover crop window as a fraction of the image (w_frac, h_frac)."""
    r = img_w / img_h
    return (out_ratio / r, 1.0) if r > out_ratio else (1.0, r / out_ratio)


def photo_fit(img_w: int, img_h: int, aspect: str, subject_box: list[float] | None = None,
              margin: float = 0.03, zoom: float = 0.04) -> dict:
    """Choose full-frame crop only when the important subject survives it; otherwise the whole photo on a calm,
    darkened background. subject_box = [x0, y0, x1, y1] normalised to the photo (from visual inspection)."""
    ratio = OUT_RATIO[aspect]
    wf, hf = cover_window(img_w, img_h, ratio)
    loss = 1 - wf * hf
    max_loss = aspect_profile(aspect)["photo_cover_max_loss"]
    if loss < 0.01:
        return _why({"fit": "cover", "crop_x": 0.5, "crop_y": 0.5}, "aspect.photo.same_ratio")
    if subject_box is None:
        return _why({"fit": "blur", "bg": "blur_dark"}, "aspect.photo.no_subject_box")
    x0, y0, x1, y1 = subject_box
    # the zoom shrinks the visible window further at the end of the shot
    wz, hz = wf / (1 + zoom), hf / (1 + zoom)
    need_w, need_h = (x1 - x0) + 2 * margin, (y1 - y0) + 2 * margin
    if need_w > wz or need_h > hz:
        return _why({"fit": "blur", "bg": "blur_dark", "loss": round(loss, 2)}, "aspect.photo.subject_too_big",
                    need_w=need_w, need_h=need_h, win_w=wz, win_h=hz)
    if loss > max_loss:
        return _why({"fit": "blur", "bg": "blur_dark", "loss": round(loss, 2)}, "aspect.photo.loss_too_big",
                    loss=loss, max_loss=max_loss, aspect=aspect)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2

    def anchor(center, frac):
        if frac >= 1.0:
            return 0.5
        left = min(max(center - frac / 2, 0.0), 1 - frac)
        return round(left / (1 - frac), 3)
    return _why({"fit": "cover", "crop_x": anchor(cx, wf), "crop_y": anchor(cy, hf), "loss": round(loss, 2)},
                "aspect.photo.subject_fits")


def flat_fit(kind: str, src_w: int, src_h: int, aspect: str, subject_box: list[float] | None = None) -> dict:
    if abs(src_w / src_h - OUT_RATIO[aspect]) < 0.02:
        return _why({"fit": "cover"}, "aspect.flat.same_ratio")
    if kind in ("map_animation", "graphic") or subject_box is None:
        return _why({"fit": "blur", "bg": "blur_dark"}, "aspect.flat.map_never_cropped"
                    if kind in ("map_animation", "graphic") else "aspect.flat.no_subject")
    pf = photo_fit(src_w, src_h, aspect, subject_box, zoom=0.0)
    return {k: v for k, v in pf.items() if k != "zoom"}


def _track_centre(media_ann: dict, clip_ann: dict, vc: str, c: dict) -> dict | None:
    """Mean position of the shot's subject track over the clip (for centring when adapting)."""
    from .timeline import clip_duration
    from .tracks import media_tracks, pick_subject, shot_samples, track_at
    from .timeline import norm_yaw, yaw_delta
    tr = pick_subject(media_tracks(media_ann, include_static=False), clip_ann, vc)
    if not tr:
        return None
    src = float(c.get("source_in_s", 0.0))
    rs = [r for r in (track_at(tr, src + t) for t in shot_samples(clip_duration(c), 0.5)) if r]
    if not rs:
        return None
    ref = rs[0]["yaw"]
    return {"yaw": round(norm_yaw(ref + sum(yaw_delta(ref, r["yaw"]) for r in rs) / len(rs)), 2),
            "pitch": round(sum(r["pitch"] for r in rs) / len(rs), 2), "kind": tr.get("kind", "person"),
            "from_track": tr.get("id")}


def adapt_timeline(tl: dict, aspect: str, media: dict, annotations: dict | None = None) -> dict:
    """New timeline for another aspect ratio. Same cut (music sync kept); every shot re-composed."""
    from .review import resolve_clip_annotations
    ann = resolve_clip_annotations(tl["clips"], (annotations or {}).get("clips", {}))
    mann = (annotations or {}).get("media", {})
    by_id = {m["id"]: m for m in media["media"]}
    src_aspect = min(OUT_RATIO, key=lambda a: abs(OUT_RATIO[a] - tl["width"] / tl["height"]))
    out = copy.deepcopy(tl)
    out["width"], out["height"] = aspect_profile(aspect)["max_size"]
    notes = []
    for c in out["clips"]:
        m = by_id.get(c["media_id"], {})
        a = ann.get(c["id"], {})
        if c["kind"] == "360":
            mm = mann.get(c["media_id"], {})
            vc = norm_class(c.get("view_class"))
            a_subj = a.get("subject")
            a_kind = a_subj.get("kind") if isinstance(a_subj, dict) else None
            subj = a_subj if a_kind == "person" or vc.startswith("person") else None
            if subj is None and (vc.startswith("person") or vc == "group"):
                subj = _track_centre(mm, a, vc, c) or next((s for s in mm.get("subjects", []) if has_position(s)), None)
            wordy = subj if (subj is not None and not has_position(subj)) else (
                next(iter(mm.get("subjects", [])), None) if subj is None and vc.startswith("person") else None)
            if wordy is not None and not has_position(wordy):  # T02: a subject described only in words -> no centring
                label = wordy if isinstance(wordy, str) else (wordy.get('name') or wordy.get('what', '?'))
                notes.append(_m("aspect.note.subject_no_position", clip=c["id"], label=label))
                subj = None
            c["camera_keyframes"] = adapt_keyframes(c["camera_keyframes"], c.get("view_class"), aspect, subj, src_aspect,
                                                    mm.get("occluders"), mm.get("avoid"))
            if aspect != src_aspect and not vc.startswith("person") and not a.get("subject") and not mm.get("occluders") and not mm.get("avoid") and not mm.get("tracks"):
                notes.append(_m("aspect.note.landscape_unannotated", clip=c["id"]))
        elif c["kind"] == "photo":
            w, h = m.get("dimensions", [4000, 3000])
            if m.get("exif_orientation") in (5, 6, 7, 8):
                w, h = h, w
            pf = photo_fit(w, h, aspect, a.get("subject_box"), zoom=float(c.get("zoom", 0.04)))
            for k in ("fit", "bg", "crop_x", "crop_y"):
                c.pop(k, None)
                if k in pf:
                    c[k] = pf[k]
            notes.append(_m("aspect.note.photo_fit", clip=c["id"], reason=pf["reason"], reason_id=pf["reason_id"]))
        else:
            w, h = m.get("dimensions", [1920, 1080])
            ff = flat_fit(m.get("kind", "video_flat"), w, h, aspect, a.get("subject_box"))
            for k in ("fit", "bg", "crop_x", "crop_y"):
                c.pop(k, None)
                if k in ff:
                    c[k] = ff[k]
            if norm_class(c.get("view_class")) == "map":
                notes.append(_m("aspect.note.map_uncropped", clip=c["id"], fit=ff["fit"]))
    out["notes"] = (list(out.get("notes", [])) + [_m("aspect.note.reframed", src=src_aspect, aspect=aspect)]
                    + notes)
    out["aspect_ratio"] = aspect
    return out


# ---------------------------------------------------------------- separate direction per aspect (0.3.0)

COMPOSITION_CODES = ("subject_leaves_frame", "subject_cut_by_edge", "subject_drifts_to_edge", "head_cut",
                     "group_does_not_fit", "subject_dominates", "foreground_dominant", "occluded_target",
                     "occluded_during_shot", "transit_through_body", "avoid_in_frame")


def _wh(aspect: str) -> tuple[int, int]:
    return aspect_profile(aspect)["max_size"]


def shot_eval(c: dict, aspect: str, tracks: list[dict], clip_ann: dict, cam_limits: dict) -> dict:
    """Composition of one 360 shot in the target aspect: temporal checks (tracks / foreground) + camera rules.
    -> {"issues": [...], "bad": [codes P2 or composition P3], "p2": n, "score": lower = better}"""
    from .camera import analyze_motion, camera_issues
    from .timeline import clip_duration
    from .tracks import foreground_issues, temporal_issues
    w, h = _wh(aspect)
    dur = clip_duration(c)
    cc = dict(c, _dur=dur)
    m = analyze_motion(c["camera_keyframes"], dur, cam_limits)
    iss = [i for i in camera_issues(cc, m, cam_limits, aspect, None, None, None, w, h)
           if i["code"] not in ("too_many_moves",)]
    if tracks:
        t_iss, _ = temporal_issues(cc, dur, tracks, w, h, clip_ann)
    else:
        t_iss, _ = foreground_issues(cc, dur, [], w, h)
    iss += t_iss
    bad = [i for i in iss if i["severity"] in ("P1", "P2") or i["code"] in COMPOSITION_CODES]
    score = sum(10 if i["severity"] in ("P1", "P2") else 3 for i in bad)
    return {"issues": iss, "bad": [i["code"] for i in bad], "p2": sum(1 for i in bad if i["severity"] in ("P1", "P2")),
            "score": score}


def _subject_track(tracks: list[dict], clip_ann: dict, vc: str) -> dict | None:
    from .tracks import pick_subject
    return pick_subject(tracks, clip_ann, vc)


def _fix_foreground(c: dict, aspect: str, tracks: list[dict], clip_ann: dict, cam_limits: dict, ev0: dict) -> dict | None:
    """Raise / narrow / turn a landscape view a little so that a foreground of low value stops dominating."""
    vc = norm_class(c.get("view_class"))
    lo, hi = aspect_profile(aspect)["hfov"].get(vc) or aspect_profile(aspect)["hfov"]["unknown"]
    best = partial = None
    fg0 = next((i["value"] for i in ev0["issues"] if i["code"] == "foreground_dominant"), 1.0)
    max_pitch = cam_limits.get("max_abs_pitch_landscape_deg", 12.0) - 2
    for dp in (2, 4, 6, 8):
        for dh in (0, -4, -8):
            for dy in (0, 6, -6, 12, -12):
                n = copy.deepcopy(c)
                ok = True
                for k in n["camera_keyframes"]:
                    k["pitch"] = round(k.get("pitch", 0.0) + dp, 2)
                    k["hfov"] = round(min(hi, max(lo, k.get("hfov", 90) + dh)), 2)
                    k["yaw"] = round(((k["yaw"] + dy + 180) % 360) - 180, 2)
                    ok &= abs(k["pitch"]) <= max_pitch
                if not ok:
                    continue
                ev = shot_eval(n, aspect, tracks, clip_ann, cam_limits)
                if "foreground_dominant" not in ev["bad"] and ev["score"] < ev0["score"]:
                    cost = dp + abs(dh) * 0.5 + abs(dy) * 0.4
                    if best is None or cost < best[0]:
                        best = (cost, n, ev, {"pitch": dp, "hfov": dh, "yaw": dy})
                elif ev["p2"] <= ev0["p2"] and best is None:
                    share = next((i["value"] for i in ev["issues"] if i["code"] == "foreground_dominant"), None)
                    if share is not None and share < fg0 - 0.03 and (partial is None or share < partial[0]):
                        partial = (share, n, ev, {"pitch": dp, "hfov": dh, "yaw": dy, "partial": True,
                                                  "share_before": fg0, "share_after": share})
    if best:
        return {"clip": best[1], "eval": best[2], "change": best[3]}
    if partial:  # no full fix: at least the framing with the least dominant foreground (finding stays)
        return {"clip": partial[1], "eval": partial[2], "change": partial[3], "partial": True}
    return None


def _try_subject(c: dict, aspect: str, tracks: list[dict], clip_ann: dict, cam_limits: dict, ev0: dict,
                 media_dur: float | None) -> tuple[str, dict, dict, dict] | None:
    """Static recomposition -> gentle follow -> slip of the source window. Returns (action, clip, eval, info)."""
    from .timeline import clip_duration
    from .tracks import compose_static, plan_follow
    vc = norm_class(c.get("view_class"))
    tr = _subject_track(tracks, clip_ann, vc)
    if not tr:
        return None
    w, h = _wh(aspect)
    dur = clip_duration(c)
    rng = aspect_profile(aspect)["hfov"].get(vc) or aspect_profile(aspect)["hfov"]["unknown"]
    base = dict(c["camera_keyframes"][0])
    src = float(c["source_in_s"])

    def with_kfs(kfs, src_in=src):
        n = copy.deepcopy(c)
        n["camera_keyframes"] = kfs
        n["source_in_s"], n["source_out_s"] = round(src_in, 6), round(src_in + dur, 6)
        return n
    cands = []
    st = compose_static(tr, src, dur, base, w, h, rng)
    if st:
        n = with_kfs([{"t_s": 0, "yaw": st["yaw"], "pitch": st["pitch"], "roll": 0, "hfov": st["hfov"]}])
        ev = shot_eval(n, aspect, tracks, clip_ann, cam_limits)
        cands.append(("reframe_static", n, ev, {"static": st}))
        if ev["score"] == 0:
            return cands[0]
    fo = plan_follow(tr, src, dur, dict(base, hfov=st["hfov"] if st else base["hfov"]), w, h, cam_limits)
    if fo.get("mode") in ("follow", "static") and fo.get("keyframes"):
        n = with_kfs(fo["keyframes"])
        ev = shot_eval(n, aspect, tracks, clip_ann, cam_limits)
        cands.append(("follow" if fo["mode"] == "follow" else "reframe_static", n, ev, {"follow": fo.get("motion")}))
    # slip: same length, another part of the take (only where the track is known)
    keys = [k["t"] for k in tr.get("keys", []) if "t" in k]
    if keys:
        lo_t, hi_t = keys[0] - float(tr.get("extrapolate_s", 1.0)), keys[-1] + float(tr.get("extrapolate_s", 1.0))
        if media_dur:
            hi_t = min(hi_t, media_dur)
        s = lo_t
        while s + dur <= hi_t + 1e-6:
            if abs(s - src) >= 0.5:
                st2 = compose_static(tr, s, dur, base, w, h, rng)
                if st2:
                    n = with_kfs([{"t_s": 0, "yaw": st2["yaw"], "pitch": st2["pitch"], "roll": 0, "hfov": st2["hfov"]}], s)
                    ev = shot_eval(n, aspect, tracks, clip_ann, cam_limits)
                    cands.append(("slip", n, ev, {"source_in_s": round(s, 2), "static": st2}))
            s += 0.5
    if not cands:
        return None
    order = {"reframe_static": 0, "follow": 1, "slip": 2}
    return min(cands, key=lambda x: (x[2]["score"], order[x[0]], abs(float(x[1]["source_in_s"]) - src)))


def _fix_transit(c: dict, aspect: str, tracks: list[dict], clip_ann: dict, cam_limits: dict, ev0: dict) -> dict | None:
    """A turn that sweeps over the body / hand / bag: lead the view in an arc ABOVE the body (extra keyframe
    with a higher pitch in the middle of the move) or turn the other way round; keep the start and the target."""
    from .camera import analyze_motion
    from .timeline import camera_at, clip_duration
    kfs = c["camera_keyframes"]
    if len(kfs) < 2:
        return None
    dur = clip_duration(c)
    m = analyze_motion(kfs, dur, cam_limits)
    if not m["moves"]:
        return None
    t0, t1 = m["moves"][0][0], m["moves"][-1][1]
    best = None
    # the move segment with the largest turn gets the arc
    seg = max(range(1, len(kfs)), key=lambda i: abs(((kfs[i]["yaw"] - kfs[i - 1]["yaw"] + 180) % 360) - 180))
    for lift in (10, 15, 20, 25, 30, 40):
        n = copy.deepcopy(c)
        n["camera_keyframes"][seg]["arc_pitch"] = lift
        if max(abs(camera_at(n["camera_keyframes"], t)["pitch"]) for t in (t0, (t0 + t1) / 2, t1)) > 75:
            continue
        ev = shot_eval(n, aspect, tracks, clip_ann, cam_limits)
        if "transit_through_body" not in ev["bad"] and ev["score"] < ev0["score"]:
            best = (lift, n, ev, {"arc_pitch_deg": lift, "segment": seg})
            break
    n = copy.deepcopy(c)
    last = n["camera_keyframes"][-1]
    from .timeline import yaw_delta
    d = yaw_delta(n["camera_keyframes"][0]["yaw"], last["yaw"])
    last["yaw_path"] = "ccw" if d > 0 else "cw"
    ev = shot_eval(n, aspect, tracks, clip_ann, cam_limits)
    if "transit_through_body" not in ev["bad"] and ev["score"] < ev0["score"] and (best is None or ev["score"] < best[2]["score"]):
        best = (0, n, ev, {"turn": _t("aspect.turn_opposite"), "turn_id": "aspect.turn_opposite"})
    return {"clip": best[1], "eval": best[2], "change": best[3]} if best else None


def direct_aspect(tl: dict, aspect: str, media: dict, annotations: dict | None, cam_limits: dict,
                  alternatives: list[dict] | None = None) -> tuple[dict, list[dict]]:
    """Separate direction for a target aspect ratio (aspect-ratio-director 0.3.0).

    1) re-frame the cut for the aspect (adapt_timeline);
    2) judge EVERY shot again in the target frame (subject over the whole shot, head, group, foreground,
       occlusion, camera) - the horizontal verdict is not inherited;
    3) shots that work are kept (the original cut is preserved when it can be used well);
    4) a shot that does not work gets, in this order: static re-composition (yaw / pitch / FOV within the class
       range), gentle follow of the person, another part of the same take (slip), a foreground correction, a
       replacement from `alternatives` (same length, evaluated in the target aspect) - and if nothing helps it
       stays with an explicit 'unresolved' decision for the editor (shortening / another scene).
    Returns (new timeline, decisions)."""
    from .review import resolve_clip_annotations
    from .tracks import media_tracks
    out = adapt_timeline(tl, aspect, media, annotations)
    ann = annotations or {}
    mann = ann.get("media", {})
    by_media = {m["id"]: m for m in media["media"]}
    decisions = []
    clip_ann = resolve_clip_annotations(out["clips"], ann.get("clips", {}))
    used = {(c["media_id"], round(float(c.get("source_in_s", -1)), 1)) for c in out["clips"]}
    for i, c in enumerate(out["clips"]):
        if c["kind"] != "360":
            decisions.append({"clip": c["id"], "action": "keep", "why": _t("aspect.why.own_fit"),
                              "why_id": "aspect.why.own_fit"})
            continue
        tracks = media_tracks(mann.get(c["media_id"]), include_static=False)
        a = clip_ann.get(c["id"], {})
        ev0 = shot_eval(c, aspect, tracks, a, cam_limits)
        d = {"clip": c["id"], "before": ev0["bad"]}
        if ev0["score"] == 0:
            d.update(action="keep", why=_t("aspect.why.no_finding"), why_id="aspect.why.no_finding")
            decisions.append(d)
            continue
        best = partial_fg = None
        from .camera import view_angle
        kf = c["camera_keyframes"]
        transition = view_angle(kf[0], kf[-1]) > 0.5 * kf[0].get("hfov", 90)
        if transition:
            d["transition"] = True  # a deliberate turn (person -> view): keep the move, only re-route it
        if not transition and any(x in ev0["bad"] for x in ("subject_leaves_frame", "subject_cut_by_edge", "subject_drifts_to_edge",
                                         "head_cut", "group_does_not_fit", "subject_dominates")):
            best = _try_subject(c, aspect, tracks, a, cam_limits, ev0, by_media.get(c["media_id"], {}).get("duration_s"))
        if "foreground_dominant" in ev0["bad"] and (best is None or "foreground_dominant" in best[2]["bad"]):
            base = best[1] if best else c
            fx = _fix_foreground(base, aspect, tracks, a, cam_limits, best[2] if best else ev0)
            if fx and fx.get("partial") and best is None:
                partial_fg = fx
                fx = None
            if fx:
                best = ("reframe_foreground" if best is None else best[0] + "+foreground", fx["clip"], fx["eval"],
                        {**(best[3] if best else {}), "foreground_change": fx["change"]})
        if "transit_through_body" in ev0["bad"] and (best is None or "transit_through_body" in best[2]["bad"]):
            base = best[1] if best else c
            fx = _fix_transit(base, aspect, tracks, a, cam_limits, best[2] if best else ev0)
            if fx:
                best = ("reroute_camera" if best is None else best[0] + "+reroute", fx["clip"], fx["eval"],
                        {**(best[3] if best else {}), "transit_change": fx["change"]})
        tried = []
        if (best is None or best[2]["p2"]) and alternatives:
            for alt in alternatives:
                if (alt["media_id"], round(float(alt.get("source_in_s", -2)), 1)) in used:
                    continue
                n = copy.deepcopy(alt)
                dur = float(c["source_out_s"]) - float(c["source_in_s"])
                if alt.get("kind", "360") != "360":
                    continue
                n.update(id=c["id"], kind="360", timeline_start_s=c["timeline_start_s"],
                         source_out_s=round(float(alt["source_in_s"]) + dur, 6),
                         audio_gain_db=c.get("audio_gain_db", -16))
                if "beats" in c:
                    n["beats"] = c["beats"]
                md = by_media.get(n["media_id"], {}).get("duration_s")
                if md and n["source_out_s"] > md + 1e-3:
                    continue
                n["camera_keyframes"] = adapt_keyframes(n["camera_keyframes"], n.get("view_class"), aspect, None,
                                                        alt.get("from_aspect", "16:9"))
                ev = shot_eval(n, aspect, media_tracks(mann.get(n["media_id"]), include_static=False),
                               {}, cam_limits)
                tried.append({"with": f"{alt['media_id']}@{alt['source_in_s']}", "bad": ev["bad"]})
                if ev["p2"] == 0 and (best is None or ev["score"] < best[2]["score"]):
                    best = ("replace", n, ev, {"with": f"{alt['media_id']}@{alt['source_in_s']}"})
        if best and best[2]["score"] < ev0["score"]:
            out["clips"][i] = best[1]
            d.update(action=best[0], after=best[2]["bad"], info=best[3])
            if best[0] == "replace":
                used.add((best[1]["media_id"], round(float(best[1]["source_in_s"]), 1)))
        elif partial_fg is not None:
            out["clips"][i] = partial_fg["clip"]
            if tried:
                d["tried_alternatives"] = tried
            d.update(action="unresolved_partial", after=partial_fg["eval"]["bad"], info={"foreground_change": partial_fg["change"]},
                     why=_t("aspect.why.foreground_partial"), why_id="aspect.why.foreground_partial")
        else:
            if tried:
                d["tried_alternatives"] = tried
            d.update(action="unresolved", after=ev0["bad"],
                     why=_t("aspect.why.unresolved"), why_id="aspect.why.unresolved")
        decisions.append(d)
    changed = [d for d in decisions if d["action"] not in ("keep",)]
    out["notes"] = list(out.get("notes", [])) + [_m("aspect.note.directed", aspect=aspect, n=len(changed))]
    out["direction"] = {"aspect": aspect, "decisions": decisions}
    return out, decisions
