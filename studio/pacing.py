"""adaptive-pacing: shot lengths and cutting rhythm from activity, film length, aspect ratio (and tempo, if any).

plan()   -> recommendations before editing (no quotas: available material and story win).
review() -> findings on an existing timeline (lengths, runs of the same class, shares, metronomic rhythm)."""
from __future__ import annotations

import statistics

from .i18n import ids, m as _m, t as _t
from .profiles import aspect_profile, duration_scale, norm_class, shot_range

STRUCTURE = [  # share of the film; purely a guide for outdoor-storytelling (goal text = message pacing.goal.<part>)
    ("opening", 0.12, "pacing.goal.opening"),
    ("departure", 0.15, "pacing.goal.departure"),
    ("development", 0.43, "pacing.goal.development"),
    ("climax", 0.18, "pacing.goal.climax"),
    ("ending", 0.12, "pacing.goal.ending"),
]


def plan(profile: dict, film_s: float, aspect: str = "16:9", bpm: float | None = None,
         n_available: int | None = None) -> dict:
    classes = ["landscape", "route", "person_front", "group", "detail", "photo", "map"]
    ranges = {c: shot_range(profile, c, film_s, aspect) for c in classes}
    typ = statistics.mean(ranges[c][1] for c in ("landscape", "route", "person_front", "detail"))
    n = max(3, round(film_s / typ))
    res = {"activity": profile.get("name"), "aspect": aspect, "film_s": film_s, "avg_shot_s": round(typ, 2),
           "shots": n, "ranges_s": ranges, "duration_scale": duration_scale(film_s),
           "aspect_pace": aspect_profile(aspect).get("pace", 1.0),
           "map_budget_s": round(profile.get("map_share_max", 0.25) * film_s, 1),
           "photo_budget": max(1, round(n * 0.2)),
           "person_front_share_max": profile.get("person_front_share_max"),
           "structure": [{"part": p, "share": s, "seconds": round(s * film_s, 1), "goal": _t(g), "goal_id": g}
                         for p, s, g in STRUCTURE],
           "notes": []}
    if n_available is not None and n_available < n:
        res["notes"].append(_m("pacing.note.material_short", n=n_available))
    if bpm:
        beat = 60.0 / bpm
        res["beat_s"] = round(beat, 4)
        res["beats_per_shot"] = {c: [max(1, round(r[0] / beat)), max(1, round(r[1] / beat)), max(1, round(r[2] / beat))]
                                 for c, r in ranges.items()}
        res["notes"].append(_m("pacing.note.beats"))
    res["notes_ids"] = ids(res["notes"])
    return res


def near_limits(clips: list[dict], durations: dict, profile: dict) -> list[dict]:
    """0.3.1: shares that sit right at their limit (+-2 percentage points) -> P3 `near_limit` (information only)."""
    tot = sum(durations.values()) or 1.0
    share: dict = {}
    for c in clips:
        vc = norm_class(c.get("view_class"))
        share[vc] = share.get(vc, 0.0) + durations[c["id"]] / tot
    out = []
    for vc, key, mid in (("person_front", "person_front_share_max", "pacing.near_limit.person_front"),
                         ("map", "map_share_max", "pacing.near_limit.map")):
        lim = profile.get(key)
        v = share.get(vc, 0.0)
        if lim is not None and lim - 0.02 <= v <= lim + 0.02:
            out.append({"code": "near_limit", "severity": "P3", "check": key,
                        "clips": [c["id"] for c in clips if norm_class(c.get("view_class")) == vc],
                        "msg": _t(mid, share=v, limit=lim), "msg_id": mid,
                        "msg_params": {"share": v, "limit": lim}})
    return out


def _issue(base: dict, msg_id: str, **params) -> dict:
    """Finding with a text for people (msg, CLI language) and its language-independent identity (msg_id/msg_params)."""
    return dict(base, msg=_t(msg_id, **params), msg_id=msg_id, msg_params=params)


def review(clips: list[dict], durations: dict, profile: dict, aspect: str, film_s: float) -> list[dict]:
    out = []
    content = [c for c in clips]
    for c in content:
        vc = norm_class(c.get("view_class"))
        lo, _, hi = shot_range(profile, vc, film_s, aspect)
        d = durations[c["id"]]
        if d < lo * 0.85:
            out.append(_issue({"code": "shot_too_short", "severity": "P3", "clip": c["id"]},
                              "pacing.shot_too_short", cls=vc, d=d, lo=lo))
        elif d > hi * 1.1 and not c.get("exceptional"):
            out.append(_issue({"code": "shot_too_long", "severity": "P3", "clip": c["id"]},
                              "pacing.shot_too_long", cls=vc, d=d, hi=hi))
    run_max = profile.get("max_same_class_run", 2)
    run = [content[0]] if content else []
    for c in content[1:]:
        if norm_class(c.get("view_class")) == norm_class(run[-1].get("view_class")):
            run.append(c)
        else:
            run = [c]
        if len(run) == run_max + 1:
            out.append(_issue({"code": "same_class_run", "severity": "P3", "clips": [x["id"] for x in run]},
                              "pacing.same_class_run", n=len(run), cls=norm_class(c.get("view_class"))))
    tot = sum(durations.values()) or 1.0
    share = {}
    for c in content:
        vc = norm_class(c.get("view_class"))
        share[vc] = share.get(vc, 0.0) + durations[c["id"]] / tot
    pf = share.get("person_front", 0.0)
    if pf > profile.get("person_front_share_max", 0.2) + 0.02:
        out.append(_issue({"code": "person_front_share", "severity": "P3"},
                          "pacing.person_front_share", share=pf, limit=profile["person_front_share_max"]))
    if share.get("map", 0.0) > profile.get("map_share_max", 0.25) + 0.02:
        out.append(_issue({"code": "map_share", "severity": "P2"}, "pacing.map_share", share=share["map"]))
    lens = [durations[c["id"]] for c in content if norm_class(c.get("view_class")) != "map"]
    if len(lens) >= 6 and statistics.pstdev(lens) / statistics.mean(lens) < 0.12:
        out.append(_issue({"code": "metronomic", "severity": "P3"}, "pacing.metronomic"))
    return out


# ------------------------------------------------------------------ 0.3.3 E: automatic film length (a starting point)

AUTO_K = 0.30             # film seconds per usable second of video - an orientation default (T05/T06 calibration)
AUTO_MIN_S = 20.0
AUTO_INITIAL_CAP_S = 90.0  # only the FIRST estimate is held here; never a limit of the film (see suggest_duration)
VIDEO_KINDS = ("video_360", "video", "video_flat", "action", "clip")


def _sessions(times: list[str], gap_h: float = 2.0) -> tuple[int, int]:
    """(days, sessions) from capture times: a gap over gap_h hours starts a new session."""
    import datetime as dt
    ts = []
    for s in times:
        try:
            ts.append(dt.datetime.fromisoformat(str(s).replace("Z", "+00:00")[:19]))
        except ValueError:
            continue
    if not ts:
        return 0, 0
    ts.sort()
    sess = 1 + sum(1 for a, b in zip(ts, ts[1:]) if (b - a).total_seconds() > gap_h * 3600)
    return len({t.date() for t in ts}), sess


def suggest_duration(media: dict, profile: dict, aspect: str = "16:9", k: float = AUTO_K,
                     initial_cap: float | None = AUTO_INITIAL_CAP_S) -> dict:
    """Orientation length of the film from the AMOUNT of material (before any visual review).

    usable video s  = video (360 / flat) without certain duplicates (duplicate_of), the second file of a probable
                      duplicate pair, files excluded in media_labels.json and 360 files with a projection warning
                      (possibly incomplete 360 - counted separately, not in the base);
    estimate        = k * usable s  +  photos (up to the pacing photo budget) x typical photo length
                      +  map animations / graphics (up to the profile's map share);
    rounded to 5 s, at least 20 s.

    The result is a STARTING point, not a director's limit: the agent confirms or changes it after looking at the
    material (`pacing <project> --duration X --save --reason ...`), the user's explicit --duration always wins.
    initial_cap: when the estimate is longer, the initial target is held at the cap and `raw_s` / `cap_applied`
    say so - the agent may (and for a rich trip should) go above it after the review. None = no cap."""
    recs = media.get("media", [])
    excluded, uncertain, used = [], [], []
    pair_drop = set()
    for d in media.get("duplicates") or []:
        if d.get("tier") == "probable":
            keep = (d.get("prefer") or {}).get("id") or d["a"]
            pair_drop.add(d["b"] if keep == d["a"] else d["a"])
    for r in recs:
        if r.get("type") != "video" or r.get("kind") in ("map_animation", "graphic"):
            continue
        dur = float(r.get("duration_s") or 0.0)
        if r.get("user_exclude"):
            excluded.append((r["id"], _t("pacing.excluded.labels")))
        elif r.get("duplicate_of"):
            excluded.append((r["id"], _t("pacing.excluded.duplicate", of=r["duplicate_of"])))
        elif r["id"] in pair_drop:
            excluded.append((r["id"], _t("pacing.excluded.probable_duplicate")))
        elif r.get("projection_warning"):
            uncertain.append((r["id"], round(dur, 1)))
        else:
            used.append(r)
    S = sum(float(r.get("duration_s") or 0.0) for r in used)
    photos = [r for r in recs if r.get("type") == "image" and r.get("kind") == "photo" and not r.get("user_exclude")
              and not r.get("duplicate_of")]
    maps_v = [r for r in recs if r.get("kind") == "map_animation" and r.get("type") == "video" and not r.get("user_exclude")]
    maps_i = [r for r in recs if r.get("kind") in ("map_animation", "graphic") and r.get("type") == "image"
              and not r.get("user_exclude")]
    base = k * S
    pl = plan(profile, max(base, AUTO_MIN_S), aspect)
    photo_typ = pl["ranges_s"]["photo"][1]
    n_ph = min(len(photos), pl["photo_budget"])
    photo_s = n_ph * photo_typ
    map_typ = pl["ranges_s"]["map"][1]
    map_total = sum(float(r.get("duration_s") or 0.0) for r in maps_v) + len(maps_i) * map_typ
    film0 = base + photo_s
    share = profile.get("map_share_max", 0.25)
    map_s = min(map_total, share * (film0 + map_total)) if map_total else 0.0
    raw = max(AUTO_MIN_S, 5 * round((film0 + map_s) / 5))
    cap_applied = initial_cap is not None and raw > initial_cap
    target = float(initial_cap if cap_applied else raw)
    days, sessions = _sessions([r.get("capture_time") for r in recs if r.get("capture_time")])
    why_id = "pacing.why" + ("_photos" if n_ph else "") + ("_maps" if map_s else "")
    why_params = {"k": k, "s": S, "clips": len(used), "base": base, "raw": raw}
    if n_ph:
        why_params.update(photos=n_ph, photo_s=photo_typ)
    if map_s:
        why_params.update(map_s=map_s)
    why = _t(why_id, **why_params)
    notes = []
    if cap_applied:
        notes.append(_m("pacing.note.cap", raw=raw, cap=initial_cap))
    if days > 1 or sessions > 2:
        notes.append(_m("pacing.note.days_sessions", days=days, sessions=sessions))
    if uncertain:
        notes.append(_m("pacing.note.uncertain_360", n=len(uncertain),
                        clips=", ".join(f"{i} {d:g} s" for i, d in uncertain)))
    if excluded:
        notes.append(_m("pacing.note.excluded", items=", ".join(f"{i} ({w})" for i, w in excluded)))
    if S == 0 and not photos:
        notes.append(_m("pacing.note.nothing_usable"))
    notes.append(_m("pacing.note.estimate_basis"))
    return {"target_s": target, "raw_s": float(raw), "initial_cap_s": initial_cap, "cap_applied": cap_applied,
            "k": k, "usable_video_s": round(S, 1), "usable_clips": len(used), "photos": len(photos),
            "photos_counted": n_ph, "photo_s": round(photo_s, 1), "map_s": round(map_s, 1),
            "days": days, "sessions": sessions, "excluded": [i for i, _ in excluded],
            "uncertain_360": [i for i, _ in uncertain], "why": why, "why_id": why_id, "why_params": why_params,
            "notes": notes, "notes_ids": ids(notes)}
