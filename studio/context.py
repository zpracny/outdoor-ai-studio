"""activity-context: which activity / environment / character a trip has (also mixed trips).

Evidence fusion, strongest first:
  1. explicit user choice  (project.json "activity": "hiking" | {"cycling": 0.7, "hiking": 0.3})
  2. per-media labels      (media_labels.json "activity", annotations.json "activity")
  3. visual cues the agent actually saw (annotations.json "cues": ["bicycle", "handlebar", "hiking_poles", ...])
  4. measurable trip facts (average speed from route distance / capture-time span, ascent per km, number of days)
Pixel motion statistics were tested on real cycling and hiking 360 clips and did NOT separate the activities
(camera mount and GOP structure dominate) -> deliberately not used."""
from __future__ import annotations

import datetime as dt
from collections import Counter
from pathlib import Path

from .common import read_json, write_json
from .i18n import ids, lang, m as _m, record
from .profiles import ACTIVITIES, _load

CUE_MAP = {
    "bicycle": {"cycling": 2.0}, "handlebar": {"cycling": 2.0}, "bike_bags": {"bikepacking": 2.0},
    "tent": {"bikepacking": 2.0}, "camp": {"bikepacking": 2.0}, "overnight_gear": {"bikepacking": 2.0},
    "helmet_bike": {"cycling": 1.0}, "hiking_poles": {"hiking": 2.0}, "backpack": {"hiking": 1.0},
    "trail_on_foot": {"hiking": 1.5}, "summit_cross": {"alpine": 1.5}, "glacier": {"alpine": 2.0},
    "snow_field": {"alpine": 1.0}, "via_ferrata": {"alpine": 2.0}, "rope": {"alpine": 1.5},
    "children": {"family": 2.0}, "stroller": {"family": 2.0}, "playground": {"family": 1.5},
    "old_town": {"city": 2.0}, "street": {"city": 1.5}, "monument": {"city": 1.5}, "tram": {"city": 1.5},
    "boat": {"nature": 1.0}, "wildlife": {"nature": 1.5}, "beach": {"nature": 1.0},
}
# 0.3.1 (field test T03): luggage alone does not make a multi-day trip - day rides use bags too. Points of these
# cues count for the multi-day profile only with evidence of an overnight stay: an overnight cue the agent saw
# (tent, camp, overnight gear) or capture dates on CONSECUTIVE days. Capture dates alone (without luggage or an
# overnight cue) never make a multi-day trip either, and separate day trips (gap between dates) are not merged.
LUGGAGE_CUES = {"bike_bags": "cycling"}
OVERNIGHT_CUES = ("tent", "camp", "overnight_gear")
SPAN_SOURCE = "capture-time span (přibližné)"  # i18n-keep: stored machine value of facts.speed_source (compat)
ENV_TAGS = ("mountains", "forest", "water", "lake", "river", "sea", "city", "village", "snow", "meadow", "gorge",
            "tunnel", "road", "gravel", "night", "fog")


def _parse(t: str | None):
    if not t:
        return None
    try:
        return dt.datetime.fromisoformat(t.replace("Z", "+00:00")[:19])
    except ValueError:
        return None


def trip_facts(media: dict, route: dict | None = None, used_ids: set | None = None) -> dict:
    """Days, separate trips (gap > 2 days), active hours, average speed if a route distance is known.

    Only media used in the timeline count when known; otherwise the largest trip (a source folder often
    holds several trips - they must not be merged)."""
    by_day: dict = {}
    for m in media["media"]:
        if m.get("kind") in ("map_animation", "graphic", "audio_music"):
            continue
        if used_ids and m["id"] not in used_ids:
            continue
        t = _parse(m.get("capture_time"))
        if t:
            by_day.setdefault(t.date(), []).append(t + dt.timedelta(seconds=float(m.get("duration_s") or 0)))
    days = sorted(by_day)
    trips, cur = [], []
    for d in days:
        if cur and (d - cur[-1]).days > 2:
            trips.append(cur)
            cur = []
        cur.append(d)
    if cur:
        trips.append(cur)
    main = max(trips, key=lambda t: sum(len(by_day[d]) for d in t)) if trips else []
    hours = sum(max(0.25, (max(by_day[d]) - min(by_day[d])).total_seconds() / 3600) for d in main)
    run_max, run = 0, 0
    for i, d in enumerate(main):  # longest run of consecutive calendar days (Sat + Mon is NOT a 2-day trip)
        run = run + 1 if i and (d - main[i - 1]).days == 1 else 1
        run_max = max(run_max, run)
    f = {"days": len(main), "consecutive_days": run_max, "active_hours": round(hours, 2),
         "trips_in_source": len(trips), "main_trip": [str(main[0]), str(main[-1])] if main else None}
    route = route or {}
    if route.get("distance_km"):
        h = route.get("duration_h") or hours
        if h:
            f["speed_kmh"] = round(route["distance_km"] / h, 1)
            f["speed_source"] = "duration_h" if route.get("duration_h") else SPAN_SOURCE
        if route.get("ascent_m") is not None:
            f["ascent_per_km_m"] = round(route["ascent_m"] / route["distance_km"], 1)
    return f


SHARED_SOURCES = ("speed",)  # facts that can match parent and child at once
CHILD_MIN_OWN = 1.0  # own distinctive evidence a derived profile needs to take over its parent


def fold_related(pts: dict, acts: dict) -> list[str]:
    """Parent and derived profile (bikepacking <- cycling, alpine <- hiking) are one activity, not two competitors.

    A child with its own distinctive evidence (cues, labels, multi-day, ascent - not the shared speed match) absorbs
    the parent's points; otherwise the child's points go to the parent. Shared sources count once (max).
    Unrelated activities are left alone, so a real combination still ends as "mixed". Mutates pts."""
    notes = []
    changed = True
    while changed:
        changed = False
        for child, spec in acts.items():
            parent = spec.get("inherits")
            if not parent or child not in pts or parent not in pts:
                continue
            own = sum(v for k, v in pts[child].items() if k not in SHARED_SOURCES)
            keep, drop = (child, parent) if own >= CHILD_MIN_OWN else (parent, child)
            merged = Counter()
            for src in set(pts[keep]) | set(pts[drop]):
                a, b = pts[keep].get(src, 0.0), pts[drop].get(src, 0.0)
                merged[src] = max(a, b) if src in SHARED_SOURCES else a + b
            pts[keep] = merged
            del pts[drop]
            notes.append(_m("context.ev.specialization", child=child, parent=parent, keep=keep, own=own,
                            threshold=CHILD_MIN_OWN))
            changed = True
            break
    return notes


def infer_activity(media: dict, project: dict | None = None, annotations: dict | None = None,
                   used_ids: set | None = None) -> dict:
    project = project or {}
    acts = _load("activities")["activities"]
    if project.get("activity"):
        a = project["activity"]
        return {"activity": a if isinstance(a, str) else max(a, key=a.get),
                "mix": a if isinstance(a, dict) else {a: 1.0}, "confidence": "user", "source": "project.json",
                "evidence": [_m("context.ev.user_activity")], "evidence_ids": [record("context.ev.user_activity")],
                "facts": trip_facts(media, project.get("route"), used_ids)}
    # Points per activity per source. Cues and labels belong to one activity; trip facts (speed) can match a parent
    # and its child at once -> when they are folded together a shared source counts once (max), never twice.
    pts: dict[str, Counter] = {}

    def add(act: str, src: str, v: float):
        pts.setdefault(act, Counter())[src] += v

    ev: list[str] = []
    per_media: dict = {}
    for m in media["media"]:
        if m.get("user_activity"):
            per_media[m["id"]] = m["user_activity"]
    ann = (annotations or {}).get("media", {})
    facts = trip_facts(media, project.get("route") or (annotations or {}).get("trip", {}).get("route"), used_ids)
    all_cues = {c for a in ann.values() for c in a.get("cues", [])}
    overnight_cue = bool(all_cues & set(OVERNIGHT_CUES))
    multi_day = facts.get("consecutive_days", facts["days"]) >= 2
    luggage = sorted(all_cues & set(LUGGAGE_CUES))
    overnight = overnight_cue or (multi_day and bool(luggage))
    for mid, a in ann.items():
        if a.get("activity"):
            per_media.setdefault(mid, a["activity"])
        for cue in a.get("cues", []):
            for act, w in CUE_MAP.get(cue, {}).items():
                if cue in LUGGAGE_CUES and not overnight:
                    act = LUGGAGE_CUES[cue]  # bags on a day ride = evidence of the bike, not of a multi-day trip
                add(act, "cues", w / max(1, len(ann)) * 3)
    if luggage and not overnight:
        ev.append(_m("context.ev.luggage_no_overnight", luggage=", ".join(luggage)))
    elif luggage and not overnight_cue:
        ev.append(_m("context.ev.luggage_multi_day", days=facts["consecutive_days"]))
    if per_media:
        c = Counter(per_media.values())
        for act, n in c.items():
            add(act, "labels", 4.0 * n / len(per_media))
        ev.append(_m("context.ev.media_activity", counts=dict(c)))
    if pts:
        raw = Counter({k: sum(v.values()) for k, v in pts.items()})
        ev.append(_m("context.ev.visual_cues", cues=", ".join(f"{k} {v:.1f}" for k, v in raw.most_common(4))))
    sp = facts.get("speed_kmh")
    for act, spec in acts.items():
        cues = spec.get("cues", {})
        lo_hi = cues.get("speed_kmh")
        if sp is not None and lo_hi and lo_hi[0] <= sp <= lo_hi[1] and not (cues.get("multi_day") and not multi_day):
            add(act, "speed", 1.5)
        parent = spec.get("inherits", "")
        if cues.get("multi_day") and multi_day and overnight and sum(pts.get(parent, {}).values()) > 0:
            # 0.3.1: consecutive capture days specialise the parent only together with luggage / an overnight cue
            add(act, "multi_day", 1.0)
        apk = cues.get("ascent_per_km_m")
        if apk and facts.get("ascent_per_km_m") is not None and apk[0] <= facts["ascent_per_km_m"] <= apk[1]:
            add(act, "ascent", 1.0)
    ev += fold_related(pts, acts)
    score = Counter({k: sum(v.values()) for k, v in pts.items() if sum(v.values()) > 0})
    if sp is not None:
        ev.append(_m("context.ev.speed_duration" if facts.get("speed_source") == "duration_h"
                     else "context.ev.speed_capture_span", speed=sp))
    if facts["days"] > 1 and multi_day:
        ev.append(_m("context.ev.multi_day", days=facts["days"], consecutive=facts["consecutive_days"]))
    elif facts["days"] > 1:
        ev.append(_m("context.ev.separate_days", days=facts["days"]))
    if facts.get("trips_in_source", 1) > 1:
        ev.append(_m("context.ev.trips_in_source", trips=facts["trips_in_source"], main_trip=facts["main_trip"]))
    env = Counter()
    for a in ann.values():
        env.update(t for t in a.get("environment", []) if t in ENV_TAGS)
    if not score:
        return {"activity": "mixed", "mix": {}, "confidence": "none", "source": "default",
                "evidence": [_m("context.ev.no_evidence")], "evidence_ids": [record("context.ev.no_evidence")],
                "facts": facts, "environment": dict(env.most_common(5))}
    top = score.most_common()
    best, bs = top[0]
    second = top[1][1] if len(top) > 1 else 0.0
    mix = {a: round(v / sum(score.values()), 3) for a, v in top if v / sum(score.values()) >= 0.2}
    activity = best if (bs - second) >= 1.0 or len(mix) < 2 else "mixed"
    conf = "high" if bs >= 4 and bs - second >= 2 else "medium" if bs >= 2 else "low"
    return {"activity": activity, "mix": mix, "confidence": conf, "source": "auto", "evidence": ev, "evidence_ids": ids(ev),
            "facts": facts, "environment": dict(env.most_common(5)), "per_media": per_media,
            "scores": {k: round(v, 2) for k, v in top}}


def run_context(project_dir: Path) -> dict:
    project_dir = Path(project_dir)
    media = read_json(project_dir / "media.json")
    project = read_json(project_dir / "project.json")
    from .annotations import project_annotations
    ann = project_annotations(project_dir, None)
    tl_p = project_dir / "timeline.json"
    used = {c["media_id"] for c in read_json(tl_p)["clips"]} if tl_p.exists() else None
    res = infer_activity(media, project, ann, used)
    res["known_activities"] = list(ACTIVITIES)
    res["lang"] = lang()  # P4.1: language of the evidence texts (evidence_ids are language independent)
    write_json(project_dir / "analysis" / "context.json", res)
    return res
