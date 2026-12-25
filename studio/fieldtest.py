"""Field tests (Outdoor AI Studio 2.1): autonomy log and metrics of a film made from previously unseen material.

Per project: fieldtest/fieldtest.json (inputs, interventions, skill gaps, findings, ratings, truth),
fieldtest/commands.jsonl (every CLI command with wall time, written automatically by cli.main),
fieldtest/report.md (generated). Across projects: `fieldtest index` -> reports/field_tests_index.md, including
findings that recur on >= 2 different films (candidates for promotion - never applied automatically)."""
from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path

from .common import TOOL_VERSION, now_iso, read_json, write_json
from .i18n import lang, record
from .i18n import m as _m
from .i18n import t as _t

FT_VERSION = 1
BASELINE = "0.2.0"
# P4.1: the keys are the machine values (CLI choices, JSON); the values are message ids of their descriptions
CATEGORIES = {k: f"fieldtest.category.{k}" for k in
              ("skill_gap", "implementation_bug", "agent_decision", "source_limitation", "user_preference")}
SCOPES = {k: f"fieldtest.scope.{k}" for k in ("film", "activity", "general")}
INTERVENTIONS = {k: f"fieldtest.intervention.{k}" for k in ("necessary", "correction", "clarification", "preference")}
AUTONOMY_KINDS = ("necessary", "correction", "clarification")
AXES = {k: f"fieldtest.axis.{k}" for k in
        ("scene_selection", "composition", "camera", "diversity", "dramaturgy", "technical")}
QA_NOT_RUN = "neprovedeno"  # i18n-keep: machine status of a missing QA record (metrics, old fieldtest.json, tests)
# CLI command -> skill it implements (automatic part of "využití skillů")
COMMAND_SKILL = {
    "prepare": "outdoor-video-director", "init": "outdoor-video-director", "ingest": "media-ingest",
    "classify": "media-ingest", "verify-originals": "media-ingest", "context": "activity-context",
    "maps": "map-storytelling", "pacing": "adaptive-pacing", "contact": "video-vision", "stills": "video-vision",
    "plan-camera": "360-virtual-camera", "beats": "audio-design", "build-timeline": "outdoor-storytelling",
    "validate": "outdoor-storytelling", "adapt-aspect": "aspect-ratio-director", "render": "video-editing",
    "qa": "video-quality-control", "review": "video-quality-control",
    # 0.3.1 (known issue of 0.3.0): commands added in 0.2.2 / 0.3.0 / 0.3.1
    "track-sheet": "360-scene-explorer", "tracks": "video-vision", "frames": "video-quality-control",
    "compare": "video-quality-control", "visual-check": "video-quality-control", "ready": "video-quality-control",
}


def _dir(project: Path) -> Path:
    return Path(project) / "fieldtest"


def path(project: Path) -> Path:
    return _dir(project) / "fieldtest.json"


def exists(project: Path) -> bool:
    return path(project).exists()


def load(project: Path) -> dict:
    return read_json(path(project))


def save(project: Path, d: dict) -> None:
    write_json(path(project), d)


def start(project: Path, source: str, duration: float, aspect: str, activity: str | None = None,
          music: str | None = None, note: str | None = None, tester: str | None = None) -> dict:
    """Create the field-test record (idempotent: an existing record is kept, inputs are not overwritten)."""
    if exists(project):
        return load(project)
    d = {"fieldtest_version": FT_VERSION, "baseline": BASELINE, "tool_version": TOOL_VERSION,
         "started": now_iso(), "finished": None, "tester": tester,
         "input": {"source": str(source), "duration_s": duration, "aspect": aspect,
                   "optional": {k: v for k, v in (("activity", activity), ("music", music), ("note", note)) if v}},
         "truth": {}, "interventions": [], "gaps": [], "findings": [], "skills_used": [], "ratings": {},
         "final": {"timeline": None, "video": None}}
    save(project, d)
    return d


def duration_text(project: Path, d: dict, short: bool = False) -> str:
    """0.3.3 E: length given by the user vs. chosen by the tool / agent (initial estimate -> final, with reason)."""
    v = d["input"].get("duration_s")
    if v not in ("auto", None):
        if not isinstance(v, (int, float)):
            return str(v)
        return f"{v:g} s" if short else _t("fieldtest.duration_user", v=v)
    pj = Path(project) / "project.json"
    pr = read_json(pj) if pj.exists() else {}
    first = (pr.get("duration_auto") or {}).get("target_s")
    cur = pr.get("target_duration_s")
    if short:
        return f"auto {first:g}→{cur:g} s" if first and cur and first != cur else f"auto {cur:g} s" if cur else "auto"
    hist = [h for h in pr.get("duration_history", []) if h.get("by") != "tool"]
    if not (first and cur):
        return _t("fieldtest.duration_auto_unknown")
    if hist:
        return _t("fieldtest.duration_auto_changed", first=first, cur=cur, reason=hist[-1]["reason"])
    return _t("fieldtest.duration_auto", first=first, cur=cur)


def record_command(project: Path, cmd: str, argv: list[str], t0: float, t1: float, ok: bool, error: str = "") -> None:
    """Called by cli.main for every command on a project with an active field test."""
    if not exists(project):
        return
    _dir(project).mkdir(parents=True, exist_ok=True)
    row = {"t": now_iso(), "cmd": cmd, "argv": argv, "seconds": round(t1 - t0, 2), "ok": ok}
    if error:
        row["error"] = error[:300]
    with open(_dir(project) / "commands.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def commands(project: Path) -> list[dict]:
    p = _dir(project) / "commands.jsonl"
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def add_intervention(project: Path, what: str, kind: str = "necessary", phase: str = "", by: str = "user") -> dict:
    if kind not in INTERVENTIONS:
        raise ValueError(_t("fieldtest.err_kind", allowed=list(INTERVENTIONS)))
    return _append(project, "interventions", {"what": what, "kind": kind, "phase": phase, "by": by})


def add_gap(project: Path, situation: str, skill: str = "", workaround: str = "", category: str = "skill_gap") -> dict:
    """A situation the current skills did not cover sufficiently (logged by the agent when it happens)."""
    if category not in CATEGORIES:
        raise ValueError(_t("fieldtest.err_category", allowed=list(CATEGORIES)))
    return _append(project, "gaps", {"situation": situation, "skill": skill, "workaround": workaround,
                                     "category": category})


def add_finding(project: Path, text: str, category: str, scope: str = "film", key: str = "",
                evidence: str = "", proposal: str = "") -> dict:
    """A lesson from this film. `key` = short stable slug so the same lesson can be matched across films."""
    if category not in CATEGORIES:
        raise ValueError(_t("fieldtest.err_category", allowed=list(CATEGORIES)))
    if scope not in SCOPES:
        raise ValueError(_t("fieldtest.err_scope", allowed=list(SCOPES)))
    if scope == "general" and category in ("source_limitation", "user_preference"):
        raise ValueError(_t("fieldtest.err_general_scope"))
    return _append(project, "findings", {"text": text, "category": category, "scope": scope, "key": key,
                                         "evidence": evidence, "proposal": proposal, "status": "open"})


def add_skill(project: Path, skill: str, how: str = "") -> dict:
    return _append(project, "skills_used", {"skill": skill, "how": how})


def rate(project: Path, by: str, note: str = "", output: str | None = None, overall: float | None = None,
         independent: bool = False, **axes) -> dict:
    """Ratings 1-5 per axis (+ optional overall). With `output` the rating belongs to one output of the test
    (e.g. the 9:16 version); `independent` marks an assessment made after completion (never an intervention)."""
    if by not in ("agent", "user"):
        raise ValueError("by = agent | user")
    vals = {}
    for k, v in list(axes.items()) + [("overall", overall)]:
        if v is None:
            continue
        if k not in AXES and k != "overall":
            raise ValueError(_t("fieldtest.err_axis", axis=k, allowed=list(AXES)))
        if not 1 <= float(v) <= 5:
            raise ValueError(_t("fieldtest.err_rating_range", axis=k))
        vals[k] = float(v)
    d = load(project)
    extra = {"t": now_iso(), **({"note": note} if note else {}),
             **({"kind": "independent_after_completion"} if independent else {})}
    if output:
        o = d.setdefault("outputs", {}).get(output)
        if o is None:
            raise ValueError(_t("fieldtest.err_output_unknown", output=output))
        o.setdefault("ratings", {})[by] = {**o.get("ratings", {}).get(by, {}), **vals, **extra}
        save(project, d)
        return o["ratings"][by]
    d["ratings"][by] = {**d["ratings"].get(by, {}), **vals, **extra}
    save(project, d)
    return d["ratings"][by]


def add_output(project: Path, label: str, aspect: str | None = None, timeline: str | None = None,
               video: str | None = None) -> dict:
    """One field test can deliver several outputs (16:9 + 9:16 ...); each gets its own review, QA and ratings."""
    d = load(project)
    o = d.setdefault("outputs", {}).setdefault(label, {"ratings": {}})
    for k, v in (("aspect", aspect), ("timeline", timeline), ("video", video)):
        if v:
            o[k] = v
    o["t"] = now_iso()
    save(project, d)
    return o


def set_truth(project: Path, activity: str | None = None, media_errors: int | None = None,
              note: str = "") -> dict:
    d = load(project)
    if activity:
        d["truth"]["activity"] = activity
    if media_errors is not None:
        d["truth"]["media_errors"] = int(media_errors)
    if note:
        d["truth"]["note"] = note
    save(project, d)
    return d["truth"]


def set_final(project: Path, timeline: str | None = None, video: str | None = None, finished: bool = False) -> dict:
    d = load(project)
    if timeline:
        d["final"]["timeline"] = timeline
    if video:
        d["final"]["video"] = video
    if finished:
        d["finished"] = now_iso()
        missing = [v for v in _delivered_videos(project, d) if not _visual_status(project, v)["assessed"]]
        if missing and not any(g.get("auto") == "visual_qa_missing" for g in d["gaps"]):
            # 0.3.1 C: never blocks the finish, but the missing check stays in the record and the report
            names = ", ".join(Path(v).name for v in missing)
            # P4.1: a text generated by the tool: "situation" in the CLI language + its identity (rendered again in
            # the report's language); texts written by the user / agent are data and have no id
            d["gaps"].append({"t": now_iso(), "situation": _t("fieldtest.gap_visual_qa_missing", videos=names),
                              "situation_id": "fieldtest.gap_visual_qa_missing",
                              "situation_params": record("fieldtest.gap_visual_qa_missing", videos=names)["params"],
                              "skill": "video-quality-control", "workaround": "", "category": "agent_decision",
                              "auto": "visual_qa_missing"})
        d["_warnings"] = [_m("fieldtest.warn_visual_missing", video=Path(v).name) for v in missing]
    save(project, {k: v for k, v in d.items() if k != "_warnings"})
    return d


def _abs(project: Path, p: str) -> Path:
    q = Path(p)
    return q if q.is_absolute() else Path(project) / q


def _delivered_videos(project: Path, d: dict) -> list[Path]:
    vids = [d["final"].get("video")] + [o.get("video") for o in (d.get("outputs") or {}).values()]
    out = []
    for v in vids:
        if v and _abs(project, v).resolve() not in [x.resolve() for x in out]:
            out.append(_abs(project, v))
    return out


def _visual_status(project: Path, video: Path, dense: list | None = None) -> dict:
    from .visual import status
    return status(Path(project), Path(video), dense)


def _append(project: Path, section: str, entry: dict) -> dict:
    d = load(project)
    entry = {"t": now_iso(), **entry}
    d[section].append(entry)
    save(project, d)
    return entry


# ---------------------------------------------------------------- metrics

def _activity_chain(name: str) -> list[str]:
    acts = read_json(Path(__file__).parent / "profiles" / "activities.json")["activities"]
    chain, cur = [], name
    while cur and cur not in chain:
        chain.append(cur)
        cur = (acts.get(cur) or {}).get("inherits")
    return chain


def activity_verdict(detected: str | None, mix: dict | None, truth: str | None) -> str:
    """correct / related (parent-child profile, e.g. cycling vs bikepacking) / mixed_contains / wrong / unknown."""
    if not truth:
        return "unknown"
    if not detected:
        return "wrong"
    if detected == truth:
        return "correct"
    if truth in _activity_chain(detected) or detected in _activity_chain(truth):
        return "related"
    if detected == "mixed" and mix and all(k == truth or truth in _activity_chain(k) or k in _activity_chain(truth)
                                           for k in mix):
        return "related"  # mix of the true activity and its parent/child = practically the right profile
    if detected == "mixed" and mix and truth in mix and max(mix, key=mix.get) == truth:
        return "mixed_contains"
    return "wrong"


def _parse(t: str) -> _dt.datetime | None:
    try:
        return _dt.datetime.fromisoformat(t)
    except (TypeError, ValueError):
        return None


def _latest(paths: list[Path]) -> Path | None:
    return max(paths, key=lambda q: q.stat().st_mtime) if paths else None


def _qa_metrics(q: Path) -> dict:
    qq = read_json(q)
    return {"file": q.name, "status": qq.get("status_technical"), "video": qq.get("video"),
            "failed": [c.get("name") for c in qq.get("checks", []) if c.get("status") == "FAIL"]}


def _review_metrics(project: Path, tl_p: Path) -> dict:
    try:
        from .review import review_timeline
        r = review_timeline(project, tl_p, write=False)
        codes: dict = {}
        for i in r["issues"]:
            codes[i["code"]] = codes.get(i["code"], 0) + 1
        cam = [v for v in r["camera"].values()]
        moving = [v for v in cam if not v.get("static") and not v.get("drift")]
        classes: dict = {}
        tld = read_json(tl_p)
        for c in tld["clips"]:
            classes[c.get("view_class", "?")] = classes.get(c.get("view_class", "?"), 0) + 1
        sc = [v for v in r["scores"].values() if v["score"] is not None]
        return {
            "timeline": tl_p.name, "verdict": r["verdict"], "severity": r["severity_counts"], "codes": codes,
            "accepted_counts": r.get("accepted_counts", {}),
            "accepted": [{"code": i["code"], "clips": i.get("clips") or ([i["clip"]] if i.get("clip") else []),
                          "severity": i.get("severity"), **i["accepted"]} for i in r["issues"] if i.get("accepted")],
            "near_limit": [i["msg"] for i in r["issues"] if i["code"] == "near_limit" and not i.get("accepted")],
            "near_limit_ids": [{"id": i["msg_id"], "params": i.get("msg_params") or {}} if i.get("msg_id")
                               else {"id": None, "text": i["msg"]}
                               for i in r["issues"] if i["code"] == "near_limit" and not i.get("accepted")],
            "sequence": (r.get("variety") or {}).get("segments", []),
            "variety_max_coverage": (r.get("variety") or {}).get("max_coverage"),
            "forward_share": (r.get("perspective") or {}).get("forward_share"),
            "dense_list": r.get("dense_checks", []),
            "camera": {"clips_360": len(cam), "moves": len(moving),
                       "max_peak_speed_fw": max((v["peak_speed_fw"] for v in cam), default=0),
                       "issues": sum(n for k, n in codes.items() if k.startswith(("camera_", "hold_", "stop_",
                                                                                     "move_", "horizon_",
                                                                                     "occluded", "person_",
                                                                                     "subject_", "impossible", "head_",
                                                                                     "group_", "transit_",
                                                                                     "foreground_", "avoid_")))},
            "diversity": {"classes": classes, "issues": {k: codes.get(k, 0) for k in
                                                         ("same_class_run", "similar_neighbours",
                                                          "motif_repeated", "metronomic", "sequence_monotony",
                                                          "near_limit")}},
            "dramaturgy": {k: v for k, v in r["story"].items()},
            "scores": {"mean": round(sum(v["score"] for v in sc) / len(sc), 1) if sc else None,
                       "visual_coverage": round(sum(v["coverage"] for v in sc) / len(sc), 2) if sc else 0.0},
            "annotated_clips": r.get("annotations"),
        }
    except Exception as e:  # noqa: BLE001 - a report must still be produced
        return {"error": f"{type(e).__name__}: {e}"}


def metrics(project: Path, run_review: bool = True) -> dict:
    project = Path(project)
    d = load(project)
    m: dict = {"computed": now_iso(), "lang": lang()}
    # time & commands
    cmds = commands(project)
    t0, t1 = _parse(d.get("started")), _parse(d.get("finished")) or _dt.datetime.now().astimezone()
    per_cmd: dict = {}
    for c in cmds:
        e = per_cmd.setdefault(c["cmd"], {"n": 0, "seconds": 0.0, "failed": 0})
        e["n"] += 1
        e["seconds"] = round(e["seconds"] + c["seconds"], 1)
        e["failed"] += 0 if c["ok"] else 1
    m["time"] = {"wall_h": round((t1 - t0).total_seconds() / 3600, 2) if t0 else None,
                 "tool_compute_min": round(sum(c["seconds"] for c in cmds) / 60, 1),
                 "render_min": round(per_cmd.get("render", {}).get("seconds", 0) / 60, 1),
                 "finished": bool(d.get("finished"))}
    m["commands"] = per_cmd
    m["iterations"] = {"renders": per_cmd.get("render", {}).get("n", 0),
                       "timelines": len(list(project.glob("timeline*.json"))),
                       "outputs": sorted(q.name for q in (project / "output").glob("*.mp4"))}
    # interventions
    iv = d["interventions"]
    m["autonomy"] = {"interventions_needed": sum(1 for i in iv if i["kind"] in AUTONOMY_KINDS),
                     "by_kind": {k: sum(1 for i in iv if i["kind"] == k) for k in INTERVENTIONS},
                     "skill_gaps": len(d["gaps"])}
    # media
    mp = project / "media.json"
    if mp.exists():
        media = read_json(mp)
        items = [x for x in media["media"] if x.get("probe_status") == "ok"]
        labels_p = project / "media_labels.json"
        n_labels = len(read_json(labels_p).get("labels", [])) if labels_p.exists() else 0
        errs = d["truth"].get("media_errors")
        m["media"] = {"n": len(items), "kinds": media.get("kinds"), "missing_kinds": media.get("missing_kinds"),
                      "low_confidence": [x["id"] for x in items if x.get("kind_confidence") == "low"],
                      "user_labels": n_labels, "errors_reported": errs,
                      "accuracy": round(1 - errs / len(items), 3) if errs is not None and items else None}
    # activity
    cp = project / "analysis" / "context.json"
    if cp.exists():
        ctx = read_json(cp)
        truth = d["truth"].get("activity") or (d["input"]["optional"].get("activity"))
        m["activity"] = {"detected": ctx.get("activity"), "confidence": ctx.get("confidence"), "mix": ctx.get("mix"),
                         "truth": truth, "given_by_user": bool(d["input"]["optional"].get("activity"))
                         or ctx.get("confidence") == "user",
                         "verdict": activity_verdict(ctx.get("activity"), ctx.get("mix"), truth)}
    # final timeline review
    tl = d["final"].get("timeline")
    tl_p = (project / tl) if tl else (project / "timeline.json")
    if run_review and tl_p.exists() and mp.exists():
        m["review"] = _review_metrics(project, tl_p)
    # technical QA (latest)
    fv = d["final"].get("video")
    q = (project / "qa" / f"qa_{Path(fv).stem}.json") if fv else None
    q = q if q and q.exists() else _latest(list((project / "qa").glob("qa_*.json")))
    if q:
        m["qa"] = _qa_metrics(q)
    # every registered output separately (0.3.0)
    outs = {}
    for label, o in (d.get("outputs") or {}).items():
        e = {"aspect": o.get("aspect"), "timeline": o.get("timeline"), "video": o.get("video"),
             "ratings": o.get("ratings", {})}
        if o.get("timeline") and run_review and mp.exists() and (project / o["timeline"]).exists():
            e["review"] = _review_metrics(project, project / o["timeline"])
        if o.get("video"):
            qp = project / "qa" / f"qa_{Path(o['video']).stem}.json"
            e["qa"] = _qa_metrics(qp) if qp.exists() else {"status": QA_NOT_RUN, "file": qp.name}
        outs[label] = e
    if outs:
        m["outputs"] = outs
    # 0.3.1 C: documented visual check and readiness of every delivered video
    vis = {}
    fv_tl = d["final"].get("timeline")
    for label, video, rvx, qx in ([("final", d["final"].get("video"), m.get("review") or {}, m.get("qa") or {})] +
                                  [(k, o.get("video"), o.get("review") or {}, o.get("qa") or {})
                                   for k, o in outs.items()]):
        if not video:
            continue
        try:
            from .visual import readiness
            vs = _visual_status(project, _abs(project, video), rvx.get("dense_list") or [])
            lab, why = readiness(qx.get("status") if qx.get("status") != QA_NOT_RUN else None, rvx.get("verdict"), vs)
            vis[label] = {"video": Path(video).name, "stages": {k: vs.get(k) for k in (
                "sheet_created", "assessed", "issues_found_before", "fixes", "final_checked", "last_verdict",
                "dense_required")}, "dense_missing": [x["clip"] for x in vs.get("dense_missing") or []],
                "readiness": lab, "reasons": why}
        except Exception as e:  # noqa: BLE001 - a report must still be produced
            vis[label] = {"error": f"{type(e).__name__}: {e}"}
    if vis:
        m["visual"] = vis
    # skills
    derived = sorted({COMMAND_SKILL[c["cmd"]] for c in cmds if c["cmd"] in COMMAND_SKILL})
    logged = sorted({s["skill"] for s in d["skills_used"]})
    m["skills"] = {"via_commands": derived, "logged": logged, "all": sorted(set(derived) | set(logged))}
    m["findings"] = {k: sum(1 for f in d["findings"] if f["category"] == k) for k in CATEGORIES}
    return m


# ---------------------------------------------------------------- reports

def _fmt_rating(r: dict | None) -> str:
    if not r:
        return "–"
    txt = ", ".join(f"{_t(AXES[k])} {r[k]:g}" for k in AXES if k in r)
    if "overall" in r:
        txt = f"**{_t('fieldtest.rating_overall', v=r['overall'])}**" + (f" ({txt})" if txt else "")
    if r.get("kind") == "independent_after_completion":
        txt += " – " + _t("fieldtest.rating_independent")
    return txt or (r.get("note") or "–")


def _gap_situation(g: dict) -> str:
    """A gap generated by the tool (situation_id, P4.1) in the report's language; text of the user / agent and of
    records written before P4.1 as stored."""
    if g.get("situation_id"):
        return _t(g["situation_id"], **(g.get("situation_params") or {}))
    return g["situation"]


def _qa_status(status) -> str:
    return _t("fieldtest.qa_not_run") if status == QA_NOT_RUN else str(status)


def report(project: Path, run_review: bool = True) -> Path:
    """fieldtest/report.md in the CLI language (P4.1). Headings and labels come from the catalog; texts written by
    the user / agent (interventions, gaps, lessons, reasons) are data and are shown unchanged."""
    project = Path(project)
    d = load(project)
    m = metrics(project, run_review)
    d["metrics"] = m
    save(project, d)
    a, med, rv = m.get("activity", {}), m.get("media", {}), m.get("review", {})
    none = "- " + _t("fieldtest.rep.none")
    L = [_t("fieldtest.rep.title", name=project.name), "",
         _t("fieldtest.rep.meta", baseline=d["baseline"], tool=d["tool_version"], started=d["started"],
            finished=d.get("finished") or _t("fieldtest.rep.not_finished")), "",
         _t("fieldtest.rep.h_input"),
         _t("fieldtest.rep.input_line", source=d["input"]["source"], duration=duration_text(project, d),
            aspect=d["input"]["aspect"]),
         _t("fieldtest.rep.optional", value=json.dumps(d["input"]["optional"], ensure_ascii=False)
            if d["input"]["optional"] else _t("fieldtest.rep.nothing")), "",
         _t("fieldtest.rep.h_autonomy"),
         f"- **{_t('fieldtest.rep.interventions_needed', n=m['autonomy']['interventions_needed'])}** "
         f"({', '.join(f'{k} {v}' for k, v in m['autonomy']['by_kind'].items())})",
         _t("fieldtest.rep.skill_gaps", n=m["autonomy"]["skill_gaps"]), "",
         _t("fieldtest.rep.h_recognition"),
         _t("fieldtest.rep.activity_user" if a.get("given_by_user") else "fieldtest.rep.activity",
            detected=a.get("detected"), confidence=a.get("confidence"), truth=a.get("truth") or "?",
            verdict=a.get("verdict", "unknown")),
         _t("fieldtest.rep.media", n=med.get("n"), kinds=json.dumps(med.get("kinds"), ensure_ascii=False),
            low=len(med.get("low_confidence") or []), labels=med.get("user_labels"),
            errors=med.get("errors_reported") if med.get("errors_reported") is not None else "?"), ""]
    L += [_t("fieldtest.rep.h_result")]
    if "error" in rv:
        L.append(_t("fieldtest.rep.review_failed", error=rv["error"]))
    elif rv:
        L += [_t("fieldtest.rep.rv_timeline", timeline=rv["timeline"], verdict=rv["verdict"], severity=rv["severity"]),
              _t("fieldtest.rep.rv_camera", clips=rv["camera"]["clips_360"], moves=rv["camera"]["moves"],
                 speed=rv["camera"]["max_peak_speed_fw"], issues=rv["camera"]["issues"]),
              _t("fieldtest.rep.rv_diversity", classes=json.dumps(rv["diversity"]["classes"], ensure_ascii=False),
                 issues=json.dumps(rv["diversity"]["issues"], ensure_ascii=False)),
              _t("fieldtest.rep.rv_scores", mean=rv["scores"]["mean"], coverage=rv["scores"]["visual_coverage"]),
              _t("fieldtest.rep.rv_codes", codes=json.dumps(rv["codes"], ensure_ascii=False))]
    else:
        L.append(_t("fieldtest.rep.no_timeline"))
    if m.get("qa"):
        L.append(_t("fieldtest.rep.qa", file=m["qa"]["file"], status=_qa_status(m["qa"]["status"]),
                    failed=m["qa"]["failed"] or ""))
    outs = m.get("outputs") or {}
    if outs:
        L += ["", _t("fieldtest.rep.h_outputs"), _t("fieldtest.rep.outputs_table_header"),
              "|---|---|---|---|---|---|---|"]
        for label, o in outs.items():
            rvo, qo = o.get("review") or {}, o.get("qa") or {}
            rv_txt = rvo.get("error") or (f"{rvo.get('verdict')} {json.dumps(rvo.get('severity'))}" if rvo else "–")
            q_txt = f"{_qa_status(qo.get('status'))} {qo.get('failed') or ''}".strip() if qo else "–"
            L.append(f"| {label} | {o.get('aspect')} | `{o.get('timeline')}` | {rv_txt} | {q_txt} | "
                     f"{_fmt_rating(o['ratings'].get('user'))} | {_fmt_rating(o['ratings'].get('agent'))} |")
        for label, o in outs.items():
            codes = (o.get("review") or {}).get("codes")
            if codes:
                L.append(_t("fieldtest.rep.output_codes", label=label, codes=json.dumps(codes, ensure_ascii=False)))
    vis = m.get("visual") or {}
    if vis:
        L += ["", _t("fieldtest.rep.h_visual"), _t("fieldtest.rep.visual_table_header"),
              "|---|---|---|---|---|---|---|---|"]
        yn = lambda x: _t("fieldtest.rep.yes") if x else _t("fieldtest.rep.no")  # noqa: E731
        for label, v in vis.items():
            if "error" in v:
                L.append(f"| {label} | – | | | | | | {_t('fieldtest.rep.error', error=v['error'])} |")
                continue
            s = v["stages"]
            L.append(f"| {label} | {v['video']} | {yn(s['sheet_created'])} | {yn(s['assessed'])} "
                     f"({s['last_verdict'] or '–'}) | {'; '.join(s['fixes'] or []) or '–'} | {yn(s['final_checked'])} | "
                     f"{', '.join(v['dense_missing']) or '–'} | **{v['readiness']}**"
                     f"{' – ' + '; '.join(v['reasons']) if v['reasons'] else ''} |")
    accs = [(label, a) for label, rvx in ([("final", rv)] + [(k, (o.get("review") or {})) for k, o in outs.items()])
            for a in (rvx.get("accepted") or [])]
    L += ["", _t("fieldtest.rep.h_accepted")]
    L += [f"- [{label}] {a['severity']} {a['code']} {', '.join(a['clips']) or 'film'} {a['t0']:.1f}–{a['t1']:.1f} s "
          f"({a['kind']}): " + _t("fieldtest.rep.accepted_detail", reason=a["reason"],
                                  alternatives="; ".join(a["alternatives"])) for label, a in accs] or [none]
    nl = rv.get("near_limit") or []
    if nl:
        L += ["", _t("fieldtest.rep.h_near_limit")] + [f"- {x}" for x in nl]
    L += ["", _t("fieldtest.rep.h_ratings"), _t("fieldtest.rep.rating_user", rating=_fmt_rating(d["ratings"].get("user"))),
          _t("fieldtest.rep.rating_agent", rating=_fmt_rating(d["ratings"].get("agent"))), "",
          _t("fieldtest.rep.h_time"),
          _t("fieldtest.rep.time", wall_h=m["time"]["wall_h"], compute=m["time"]["tool_compute_min"],
             render=m["time"]["render_min"], renders=m["iterations"]["renders"],
             timelines=m["iterations"]["timelines"], outputs=", ".join(m["iterations"]["outputs"]) or "–"), "",
          _t("fieldtest.rep.h_skills"),
          _t("fieldtest.rep.skills_commands", skills=", ".join(m["skills"]["via_commands"]) or "–"),
          _t("fieldtest.rep.skills_logged", skills=", ".join(m["skills"]["logged"]) or "–"), "",
          _t("fieldtest.rep.h_interventions")]
    L += [f"- [{i['kind']}] {i['phase'] + ': ' if i['phase'] else ''}{i['what']}" for i in d["interventions"]] or [none]
    L += ["", _t("fieldtest.rep.h_gaps")]
    L += [_t("fieldtest.rep.gap_line", category=g["category"], situation=_gap_situation(g), skill=g["skill"] or "?",
             workaround=g["workaround"] or "–") for g in d["gaps"]] or [none]
    L += ["", _t("fieldtest.rep.h_lessons"), _t("fieldtest.rep.lessons_table_header"), "|---|---|---|---|---|---|"]
    L += [f"| {f['category']} | {f['scope']} | {f['key']} | {f['text']} | {f['proposal']} | {f['status']} |"
          for f in d["findings"]] or ["| – | | | | | |"]
    out = _dir(project) / "report.md"
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    return out


def index(projects_dir: Path, out_md: Path) -> dict:
    """Aggregate all field tests; list findings whose key recurs on >= 2 films (promotion candidates).
    The Markdown is in the CLI language (P4.1); old fieldtest.json records are read unchanged."""
    rows, by_key = [], {}
    for ft in sorted(Path(projects_dir).glob("*/fieldtest/fieldtest.json")):
        project = ft.parent.parent
        d = read_json(ft)
        m = d.get("metrics") or {}
        rows.append({"project": project.name, "started": d["started"], "finished": d.get("finished"),
                     "aspect": d["input"]["aspect"], "duration_s": duration_text(project, d, short=True),
                     "interventions": (m.get("autonomy") or {}).get("interventions_needed"),
                     "gaps": len(d["gaps"]), "activity": (m.get("activity") or {}).get("verdict"),
                     "media_accuracy": (m.get("media") or {}).get("accuracy"),
                     "verdict": (m.get("review") or {}).get("verdict"),
                     "user": d["ratings"].get("user"),
                     "outputs": {k: (o.get("ratings") or {}).get("user") for k, o in (d.get("outputs") or {}).items()}})
        for f in d["findings"]:
            if f.get("key") and f["scope"] != "film" and f["category"] not in ("source_limitation",):
                by_key.setdefault(f["key"], []).append({"project": project.name, **f})
    promo = {k: v for k, v in by_key.items() if len({x["project"] for x in v}) >= 2}
    L = [_t("fieldtest.idx.title"), "", _t("fieldtest.idx.created", time=now_iso()), "",
         _t("fieldtest.idx.table_header"),
         "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        u = r["user"] or {}
        txt = ", ".join(f"{k[:4]} {u[k]:g}" for k in AXES if k in u)
        if "overall" in u:
            txt = _t("fieldtest.rating_overall", v=u["overall"]) + (f" ({txt})" if txt else "")
        per = [f"{k}: {_t('fieldtest.rating_overall', v=v['overall'])}" for k, v in (r.get("outputs") or {}).items()
               if v and "overall" in v]
        if per:
            txt = "; ".join(per)
        L.append(f"| {r['project']} | {r['aspect']} | {r['duration_s']} | {r['interventions']} | {r['gaps']} | "
                 f"{r['activity']} | {r['media_accuracy']} | {r['verdict']} | {txt or '–'} |")
    L += ["", _t("fieldtest.idx.h_candidates")]
    for k, v in promo.items():
        L.append(_t("fieldtest.idx.candidate", key=k, n=len({x["project"] for x in v})) + " " +
                 "; ".join(f"{x['project']}: {x['text']} [{x['category']}/{x['scope']}]" for x in v))
    if not promo:
        L.append(_t("fieldtest.idx.no_candidates"))
    single = {k: v for k, v in by_key.items() if k not in promo}
    L += ["", _t("fieldtest.idx.h_single")]
    L += [f"- {k}: {v[0]['project']} – {v[0]['text']}" for k, v in single.items()] or ["- " + _t("fieldtest.rep.none")]
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text("\n".join(L) + "\n", encoding="utf-8")
    res = {"rows": rows, "promotion_candidates": promo, "lang": lang()}
    write_json(out_md.with_suffix(".json"), res)
    return res
