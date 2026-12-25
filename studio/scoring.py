"""outdoor-shot-scoring + outdoor-anti-monotony: adaptive shot score, distractors, motif repetition, continuity,
strength of the opening and of the ending.

Aesthetic judgements come ONLY from annotations.json written after real visual inspection (agent or user);
this module aggregates them with measured facts (camera motion, durations, similarity). A missing judgement is
reported as missing (neutral value, confidence "none") - never invented."""
from __future__ import annotations

from .i18n import Msg, record, with_id
from .i18n import m as _m
from .i18n import t as _t
from .profiles import norm_class

# environment words are not motifs: a mountain film is full of mountains. Motifs = concrete repeatable elements
# (tunnel, bridge, summit cross, the same peak, the same café ...).
GENERIC_MOTIFS = {"mountains", "forest", "sky", "trees", "meadow", "road", "gravel", "path", "trail", "water",
                  "landscape", "valley", "clouds", "grass", "city", "street"}

WEIGHTS = {"aesthetic": 20, "story": 15, "composition": 15, "environment": 15, "technical": 10, "motion": 10,
           "originality": 10, "continuity": 5}
VISUAL_COMPONENTS = ("aesthetic", "story", "composition", "environment", "technical")


def finding_msg(msg_id: str, /, **params) -> dict:
    """Human part of a finding (P4.1): "msg" = text in the CLI language (compatibility), "msg_id" + "msg_params" =
    its language-independent identity. Code and severity of the finding stay separate machine fields."""
    return {"msg": _t(msg_id, **params), "msg_id": msg_id, "msg_params": record(msg_id, **params)["params"]}


def finding_msg_of(msg: Msg | str) -> dict:
    """finding_msg() of an already localized text (an i18n.Msg keeps its identity; free text has msg_id None)."""
    if isinstance(msg, Msg):
        return {"msg": str(msg), "msg_id": msg.id, "msg_params": record(msg.id, **msg.params)["params"]}
    return {"msg": str(msg), "msg_id": None, "msg_params": {}}


def finding_reasons(msg_id: str, reasons: list) -> dict:
    """A finding whose text is a list of reasons joined by '; ' (template "{reasons}"); "reasons_ids" keeps the
    identity of every reason."""
    from .i18n import ids
    return {**finding_msg(msg_id, reasons="; ".join(reasons)), "reasons_ids": ids(reasons)}


def distractor_penalty(distractors: list[dict], view_class: str, profile: dict) -> tuple[float, list[dict]]:
    """0 = no penalty .. 1 = composition ruined. An element is penalised only when it dominates without reason
    (area above the activity's tolerance and not the subject/context of the shot) or covers the subject."""
    vc = norm_class(view_class)
    rules = profile["distractors"]
    pen, found = 0.0, []
    for d in distractors or []:
        typ = d.get("type", "other")
        rule = rules.get(typ, rules["other"])
        area = float(d.get("area", 0.0))
        if d.get("covers_subject"):
            p = 0.6
            why = _m("scoring.distractor_covers_subject")
        elif d.get("role") in ("subject", "context", "leading_line"):
            continue
        elif vc in rule.get("exempt_classes", []):
            continue
        elif area > rule["max_area"]:
            p = min(0.6, (area - rule["max_area"]) / max(1e-6, 1 - rule["max_area"]) + 0.15)
            why = _m("scoring.distractor_dominates", area=area, max_area=rule["max_area"], view_class=vc)
        else:
            continue
        pen = 1 - (1 - pen) * (1 - p)
        found.append({"type": typ, "penalty": round(p, 2), "why": why})
    return round(pen, 3), found


def _norm5(v):
    return None if v is None else max(0.0, min(1.0, float(v) / 5.0))


def motif_repetition(clips: list[dict], ann_clips: dict, profile: dict, leitmotifs: list | None = None) -> list[dict]:
    """Same visual motif (tunnel, bridge, summit cross, ...) more than motif_max_repeats times inside the window.

    A declared leitmotif (the trip's destination / landmark that is meant to come back) may appear twice as often
    and is only reported as P3."""
    win, mx = profile.get("motif_window_s", 60.0), profile.get("motif_max_repeats", 2)
    leit = {x.lower() for x in (leitmotifs or [])}
    occ: dict = {}
    for c in clips:
        for mo in (ann_clips.get(c["id"], {}).get("motifs") or c.get("motifs") or []):
            if mo.lower() in GENERIC_MOTIFS:
                continue
            occ.setdefault(mo, []).append((c["timeline_start_s"], c["id"]))
    out = []
    for mo, lst in occ.items():
        for i in range(len(lst)):
            inside = [x for x in lst if lst[i][0] <= x[0] < lst[i][0] + win]
            lim = mx * 2 if mo.lower() in leit else mx
            if len(inside) > lim:
                out.append({"code": "motif_repeated", "severity": "P3" if mo.lower() in leit else "P2", "motif": mo,
                            "clips": [x[1] for x in inside],
                            **finding_msg("scoring.motif_repeated", motif=mo, n=len(inside), window=win, max=lim)})
                break
    return out


def motif_near_limit(clips: list[dict], ann_clips: dict, profile: dict, leitmotifs: list | None = None,
                     margin: float = 0.1) -> list[dict]:
    """0.3.1 (T03: a tunnel moved to 60.02 s after the first one to pass the 60 s window). A motif that would be
    reported with a window longer by `margin` (10 %) is passed only narrowly -> P3 `near_limit`, never a
    verdict change: the decision is made by the selection, not by stretching shots past the limit."""
    win, mx = profile.get("motif_window_s", 60.0), profile.get("motif_max_repeats", 2)
    hit = {r["motif"] for r in motif_repetition(clips, ann_clips, profile, leitmotifs)}
    wide = motif_repetition(clips, ann_clips, dict(profile, motif_window_s=win * (1 + margin)), leitmotifs)
    out = []
    for r in wide:
        if r["motif"] in hit:
            continue
        starts = {c["id"]: c["timeline_start_s"] for c in clips}
        t = sorted(starts[x] for x in r["clips"])
        out.append({"code": "near_limit", "severity": "P3", "check": "motif_repeated", "clips": r["clips"],
                    "motif": r["motif"],
                    **finding_msg("scoring.motif_near_limit", motif=r["motif"], n=len(r["clips"]), span=t[-1] - t[0],
                                  max=mx, window=win)})
    return out


def adjacent_similarity(clips: list[dict], ann_clips: dict, signatures: dict | None = None,
                        sig_thr: float = 0.9) -> list[dict]:
    """Neighbouring shots that look alike: same source + similar view, same motif, or near-identical frames."""
    out = []
    for a, b in zip(clips, clips[1:]):
        why = []
        if a.get("media_id") == b.get("media_id") and a["kind"] == "360" and b["kind"] == "360":
            ka, kb = a["camera_keyframes"][-1], b["camera_keyframes"][0]
            if abs(((ka["yaw"] - kb["yaw"] + 180) % 360) - 180) < 30:
                why.append(_m("scoring.similar_same_clip"))
        ma = set(ann_clips.get(a["id"], {}).get("motifs") or []) - GENERIC_MOTIFS
        mb = set(ann_clips.get(b["id"], {}).get("motifs") or []) - GENERIC_MOTIFS
        if ma & mb and not (a["kind"] != b["kind"] or norm_class(a.get("view_class")) != norm_class(b.get("view_class"))):
            why.append(_m("scoring.similar_same_motif", motifs=sorted(ma & mb)))
        if signatures and a["id"] in signatures and b["id"] in signatures:
            s = similarity(signatures[a["id"]], signatures[b["id"]])
            if s >= sig_thr:
                why.append(_m("scoring.similar_frames", corr=s))
        if why:
            out.append({"code": "similar_neighbours", "severity": "P3", "clips": [a["id"], b["id"]],
                        **finding_reasons("scoring.similar_neighbours", why)})
    return out


def similarity(a: bytes, b: bytes) -> float:
    """Pearson correlation of two small grayscale thumbnails (same size)."""
    n = min(len(a), len(b))
    if not n:
        return 0.0
    ma, mb = sum(a[:n]) / n, sum(b[:n]) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(a[:n], b[:n]))
    va = sum((x - ma) ** 2 for x in a[:n]) ** 0.5
    vb = sum((y - mb) ** 2 for y in b[:n]) ** 0.5
    return cov / (va * vb) if va and vb else 0.0


def shot_score(c: dict, ann: dict | None, profile: dict, motion: dict | None = None, motion_issues: list | None = None,
               repeated: bool = False, similar_neighbour: bool = False) -> dict:
    """Weighted 0-100 score with per-component value, evidence and confidence."""
    ann = ann or {}
    comp: dict = {}

    def put(k, v, ev, conf):
        comp[k] = with_id({"value": None if v is None else round(v, 3)}, "evidence", ev) | {"confidence": conf}

    for k, key in (("aesthetic", "aesthetic"), ("story", "story"), ("environment", "environment_interest"),
                   ("technical", "technical")):
        v = _norm5(ann.get(key))
        put(k, v, f"annotations.{key}={ann.get(key)}" if v is not None else _m("scoring.no_visual_rating"),
            "visual" if v is not None else "none")
    base = _norm5(ann.get("composition"))
    pen, found = distractor_penalty(ann.get("distractors", []), c.get("view_class"), profile)
    if base is None and not ann.get("distractors"):
        put("composition", None, _m("scoring.no_visual_rating"), "none")
    else:
        v = (base if base is not None else 0.7) * (1 - pen)
        put("composition", v, {"base": ann.get("composition"), "distractors": found}, "visual")
    if c.get("kind") == "360" and motion is not None:
        bad = [i for i in (motion_issues or []) if i["code"].startswith(("camera_", "hold_", "stop_", "move_"))]
        v = max(0.0, 1.0 - 0.25 * len(bad))
        put("motion", v, {"issues": [i["code"] for i in bad], "static": motion.get("static")}, "measured")
    else:
        put("motion", 1.0 if c.get("kind") != "360" else None, _m("scoring.no_camera_motion"), "measured")
    put("originality", 0.4 if repeated else 1.0,
        _m("scoring.motif_repeated_short") if repeated else _m("scoring.no_repetition"), "measured")
    put("continuity", 0.5 if similar_neighbour else 1.0, _m("scoring.similar_neighbour") if similar_neighbour else "ok",
        "measured")
    known = {k: v for k, v in comp.items() if v["value"] is not None}
    wsum = sum(WEIGHTS[k] for k in known)
    vis_w = sum(WEIGHTS[k] for k, v in known.items() if v["confidence"] == "visual")
    vis_cov = vis_w / sum(WEIGHTS[k] for k in VISUAL_COMPONENTS)
    # Measured components alone (motion, originality, continuity) say nothing about how good the image is:
    # without any visual component the shot stays unscored instead of getting a misleading 100.
    unscored = vis_w == 0
    total = None if unscored or not wsum else 100.0 * sum(WEIGHTS[k] * v["value"] for k, v in known.items()) / wsum
    missing = [k for k in WEIGHTS if k not in known]
    return {"id": c["id"], "score": None if total is None else round(total, 1), "components": comp,
            "missing": missing, "coverage": round(wsum / sum(WEIGHTS.values()), 2),
            "visual_coverage": round(vis_cov, 2), "reliability": reliability(vis_cov), "unscored": unscored}


def reliability(visual_coverage: float) -> str:
    """How far the score can be trusted: share of the visual components (75 % of the weights) actually rated."""
    if visual_coverage <= 0:
        return "none"
    return "high" if visual_coverage >= 0.999 else "medium" if visual_coverage >= 0.5 else "low"


def rank_key(s: dict) -> tuple:
    """Sort key for comparing candidate shots (ascending = better first).

    Unscored shots always come last, partially rated ones after fully rated ones of the same score band (5 points),
    so a thinly rated shot never wins over a well rated one by its missing components alone."""
    if s.get("score") is None:
        return (2, 0.0, 0.0)
    band = -round(s["score"] / 5.0)
    return (0 if s.get("reliability") in ("high", "medium") else 1, band, -s.get("visual_coverage", 0.0))


def rank_shots(scores: dict) -> list[str]:
    """Shot ids ordered best first, see rank_key."""
    return sorted(scores, key=lambda k: (rank_key(scores[k]), -(scores[k].get("score") or 0.0), k))


def story_strength(clips: list[dict], scores: dict, durations: dict, profile: dict, film_s: float,
                   ann_clips: dict | None = None) -> dict:
    """Three SEPARATE judgements (0.3.0; closing-vs-climax confirmed on field tests T01 + T02):

    opening - is the first real image among the strongest (>= Q75)?
    climax  - is there a distinct visual or story peak anywhere in the film? Its position is NOT prescribed:
              neither the last shot nor a fixed share of the running time.
    ending  - is the closing shot a fitting end? A calm chronological ending (descent, last view, arrival) is
              correct; only a clearly weak (< Q25) or cut-short ending is reported. A clip annotation
              {"ending": "calm"} declares a deliberately quiet ending (then only a clearly weak one is P3)."""
    ann_clips = ann_clips or {}
    content = [c for c in clips if norm_class(c.get("view_class")) != "map"]
    out = {"issues": []}
    vals = sorted([s for s in (scores.get(c["id"]) for c in content) if s is not None])
    if not content or len(vals) < 3:
        out["issues"].append({"code": "story_unscored", "severity": "P3",
                              **finding_msg("scoring.story_unscored")})
        return out
    q75 = vals[int(0.75 * (len(vals) - 1))]
    q25 = vals[int(0.25 * (len(vals) - 1))]
    med = vals[len(vals) // 2]
    lead_map = 0.0
    for c in clips:
        if norm_class(c.get("view_class")) == "map":
            lead_map += durations[c["id"]]
        else:
            break
    tail_map = 0.0
    for c in reversed(clips):
        if norm_class(c.get("view_class")) == "map":
            tail_map += durations[c["id"]]
        else:
            break
    opener, closer = content[0], content[-1]
    so, sc = scores.get(opener["id"]), scores.get(closer["id"])
    # climax: explicitly marked (clip / annotation "climax") or the highest score; position is only reported
    marked = [c for c in content if c.get("climax") or (ann_clips.get(c["id"]) or {}).get("climax")]
    scored = [c for c in content if scores.get(c["id"]) is not None]
    peak = marked[0] if marked else max(scored, key=lambda c: (scores[c["id"]], durations[c["id"]]))
    sp = scores.get(peak["id"])
    t_peak = sum(durations[c["id"]] for c in clips[:clips.index(peak)])
    calm = (ann_clips.get(closer["id"]) or {}).get("ending") in ("calm", "chronological") or \
        closer.get("ending") in ("calm", "chronological")
    out.update({"opener": opener["id"], "opener_score": so, "climax": peak["id"], "climax_score": sp,
                "climax_marked": bool(marked), "climax_at_s": round(t_peak, 2),
                "climax_position": round(t_peak / film_s, 2) if film_s else None,
                "closer": closer["id"], "closer_score": sc, "ending_calm": calm,
                "q25": q25, "q75": q75, "median": med, "lead_map_s": round(lead_map, 2),
                "tail_map_s": round(tail_map, 2)})
    if so is not None and so < q75:
        out["issues"].append({"code": "weak_opening", "severity": "P2",
                              **finding_msg("scoring.weak_opening", clip=opener["id"], score=so, q75=q75)})
    if lead_map > max(3.0, 0.1 * film_s):
        out["issues"].append({"code": "long_map_intro", "severity": "P3",
                              **finding_msg("scoring.long_map_intro", s=lead_map)})
    if not marked and sp is not None and sp - med < 3.0 and len(vals) >= 5:
        out["issues"].append({"code": "no_distinct_climax", "severity": "P3",
                              **finding_msg("scoring.no_distinct_climax", clip=peak["id"], score=sp,
                                            delta=sp - med)})
    if sc is not None and sc <= q25 and sc < med and closer is not peak:
        out["issues"].append({"code": "weak_ending", "severity": "P3" if calm else "P2",
                              **finding_msg("scoring.weak_ending", clip=closer["id"], score=sc, q25=q25)})
    avg = sum(durations[c["id"]] for c in content) / len(content)
    if durations[closer["id"]] < 0.75 * avg:
        out["issues"].append({"code": "short_ending", "severity": "P3",
                              **finding_msg("scoring.short_ending", s=durations[closer["id"]], avg=avg)})
    if tail_map > max(4.0, 0.12 * film_s):
        out["issues"].append({"code": "long_map_outro", "severity": "P3",
                              **finding_msg("scoring.long_map_outro", s=tail_map)})
    return out
