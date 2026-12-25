"""Editing profiles: activity (pacing, camera limits, distractor tolerance) and aspect ratio (natural FOV, size caps).

Profiles live in studio/profiles/*.json so they can be tuned without code changes. A project may override any
value in project.json -> "profile_overrides" (deep merge). Class names are normalized (legacy aliases kept)."""
from __future__ import annotations

import copy
import json
from functools import lru_cache
from pathlib import Path

from .i18n import t as _t

PROFILE_DIR = Path(__file__).resolve().parent / "profiles"
CLASS_ALIASES = {"road": "route", "trail": "route", "rider_front": "person_front", "rider_side": "person_side",
                 "rider_rear": "person_rear", "hiker_front": "person_front", "selfie": "person_front",
                 "people": "group", "stop": "detail", "city": "architecture"}
ACTIVITIES = ("cycling", "bikepacking", "hiking", "alpine", "family", "city", "nature", "mixed")


def norm_class(c: str | None) -> str:
    c = (c or "unknown").strip().lower()
    return CLASS_ALIASES.get(c, c)


@lru_cache(maxsize=None)
def _load(name: str) -> dict:
    return json.loads((PROFILE_DIR / f"{name}.json").read_text(encoding="utf-8"))


def deep_merge(a: dict, b: dict) -> dict:
    out = copy.deepcopy(a)
    for k, v in (b or {}).items():
        if k.startswith("_"):
            continue
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def activity_profile(activity: str | dict | None, overrides: dict | None = None) -> dict:
    """Merged profile. `activity` = name, or {"name": weight} for mixed trips (weighted numeric blend)."""
    data = _load("activities")
    acts = data["activities"]
    if isinstance(activity, dict) and activity:
        names = [n for n in activity if n in acts]
        if len(names) == 1:
            activity = names[0]
        elif names:
            tot = sum(activity[n] for n in names)
            profs = [(activity_profile(n), activity[n] / tot) for n in names]
            p = _blend(profs)
            p["name"], p["mix"] = "mixed", {n: round(activity[n] / tot, 3) for n in names}
            return deep_merge(p, overrides or {})
        else:
            activity = "mixed"
    name = activity if activity in acts else "mixed"
    chain, cur = [], name
    while cur:
        chain.append(cur)
        cur = acts[cur].get("inherits")
    p = deep_merge(data["base"], {})
    for n in reversed(chain):
        p = deep_merge(p, {k: v for k, v in acts[n].items() if k not in ("inherits",)})
    p["name"] = name
    return deep_merge(p, overrides or {})


def _blend(profs: list[tuple[dict, float]]) -> dict:
    """Weighted blend of numeric leaves (lists element-wise); non-numeric values from the heaviest profile."""
    profs = sorted(profs, key=lambda x: -x[1])
    def mix(vals):
        first = vals[0][0]
        if isinstance(first, bool) or not isinstance(first, (int, float, list, dict)):
            return first
        if isinstance(first, (int, float)):
            return sum(v * w for v, w in vals if isinstance(v, (int, float)))
        if isinstance(first, list):
            if all(isinstance(v, list) and len(v) == len(first) and all(isinstance(x, (int, float)) for x in v)
                   for v, _ in vals):
                return [sum(v[i] * w for v, w in vals) for i in range(len(first))]
            return first
        keys = set().union(*[v.keys() for v, _ in vals if isinstance(v, dict)])
        return {k: mix([(v[k], w) for v, w in vals if isinstance(v, dict) and k in v] or [(first.get(k), 1)])
                for k in keys}
    return mix(profs)


def aspect_profile(aspect: str) -> dict:
    data = _load("aspects")
    if aspect not in data["aspects"]:
        raise ValueError(_t("profiles.aspect_unsupported", aspect=aspect, allowed=sorted(data["aspects"])))
    p = copy.deepcopy(data["aspects"][aspect])
    p["name"] = aspect
    p["adapt_hfov_factor"] = data["adapt_hfov_factor"].get(aspect, 1.0)
    return p


def aspect_of(width: int, height: int) -> str:
    r = width / height
    return min(("16:9", 16 / 9), ("9:16", 9 / 16), ("1:1", 1.0), key=lambda x: abs(x[1] - r))[0]


def duration_scale(film_s: float) -> float:
    """Shot lengths shrink for short spots and grow slightly for long films (heuristic, documented)."""
    if film_s <= 45:
        return 0.7
    if film_s <= 120:
        return 0.85
    if film_s <= 300:
        return 1.0
    return 1.15


def shot_range(profile: dict, view_class: str, film_s: float, aspect: str = "16:9") -> list[float]:
    """[min, typ, max] seconds for a class, scaled by activity pace, film length and aspect pace."""
    base = profile["shot_len_s"].get(norm_class(view_class)) or profile["shot_len_s"]["unknown"]
    k = profile.get("pace", 1.0) * duration_scale(film_s) * aspect_profile(aspect).get("pace", 1.0)
    return [round(base[0] * min(1.0, k), 2), round(base[1] * k, 2), round(base[2] * max(k, 0.8), 2)]
