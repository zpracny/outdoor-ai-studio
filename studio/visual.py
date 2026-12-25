"""0.3.1 C - documented visual check of a rendered film (video-quality-control).

The existence of a contact sheet proves nothing (field tests T02 / T03: the automatic review missed defects that
only the frames showed). Four stages are kept apart:
  1. sheet_created  - a contact / dense sheet exists AND its .sheet.json proves it was made from this very render;
  2. assessed       - the agent (or user) recorded what it saw: verdict + observations with times (`visual-check`);
  3. fixes          - a check that found issues, followed by the fixes made (text) and a new render;
  4. final_checked  - the delivered video itself was assessed after the last fix, with verdict ok / accepted.
A film without a documented assessment of the delivered render is never READY.

Records: <project>/qa/visual_checks.json (list, append only)."""
from __future__ import annotations

import re
from pathlib import Path

from .common import now_iso, read_json, write_json
from .frames import probe, read_sidecar, video_id
from .i18n import m as _m, t as _t

VERDICTS = ("ok", "issues", "accepted")
TIME_RE = re.compile(r"\b\d{1,4}(?:[.,]\d+)?\s*(?:s|sec)\b|\b\d{1,2}:\d{2}\b|\b\d{1,4}(?:[.,]\d+)?\s*[–-]\s*\d{1,4}(?:[.,]\d+)?\s*s\b")
MIN_OBSERVATIONS = 40
OVERVIEW_MAX_INTERVAL_S = 2.0
OVERVIEW_MIN_COVERAGE = 0.9


class VisualCheckError(ValueError):
    """A refused visual-check record. str(e) = the message(s) for the user (CLI language, joined with "; ");
    e.items = the localized texts (i18n.Msg) and e.ids their stable message ids (P4.1)."""

    def __init__(self, items: list):
        self.items = list(items)
        self.ids = [getattr(x, "id", None) for x in self.items]
        super().__init__("; ".join(self.items))


def _path(project: Path) -> Path:
    return Path(project) / "qa" / "visual_checks.json"


def load(project: Path) -> list[dict]:
    p = _path(project)
    return read_json(p) if p.exists() else []


def _same(a: dict, b: dict) -> bool:
    """0.3.2: path + size + mtime, or size + content fingerprint (a renamed / copied render keeps its records)."""
    from .renders import same_video
    return same_video(a, b)


def _sheet(sheet: str, project: Path, vid: dict) -> tuple[dict | None, str | None]:
    s = Path(sheet)
    if not s.is_absolute() and not s.exists():
        s = Path(project) / s
    if not s.exists():
        return None, _m("visual.sheet_missing", sheet=sheet)
    meta = read_sidecar(s)
    if meta is None:
        return None, _m("visual.sheet_no_sidecar", sheet=s.name, stem=s.stem)
    if not _same(meta["video"], vid):
        return None, _m("visual.sheet_other_render", sheet=s.name, other=Path(meta["video"]["path"]).name)
    return {"sheet": str(s.resolve()), "start": meta["start"], "end": meta["end"], "interval": meta["interval"],
            "kind": meta.get("kind")}, None


def record(project: Path, video: Path, sheets: list[str], verdict: str, observations: str, fixes: str = "",
           dense: list[str] | None = None, by: str = "agent") -> dict:
    """Record a real visual assessment. Refused (ValueError) when the sheets were not made from this render,
    the overview does not cover the film, or the observations are not a concrete description with times."""
    project, video = Path(project), Path(video)
    if not video.is_absolute() and not video.exists():
        video = project / video
    if not video.exists():
        raise VisualCheckError([_m("visual.video_missing", video=video)])
    if verdict not in VERDICTS:
        raise VisualCheckError([_m("visual.verdict_invalid", allowed=" | ".join(VERDICTS))])
    if not sheets:
        raise VisualCheckError([_m("visual.sheets_required")])
    obs = (observations or "").strip()
    if len(obs) < MIN_OBSERVATIONS or not TIME_RE.search(obs):
        raise VisualCheckError([_m("visual.observations_required", min=MIN_OBSERVATIONS)])
    vid = video_id(video)
    errs, over, den = [], [], []
    for s in sheets:
        info, err = _sheet(s, project, vid)
        (errs.append(err) if err else over.append(info))
    for s in dense or []:
        info, err = _sheet(s, project, vid)
        (errs.append(err) if err else den.append(info))
    if errs:
        raise VisualCheckError(errs)
    dur = probe(video)["duration"]
    cov = _coverage([x for x in over if x["interval"] <= OVERVIEW_MAX_INTERVAL_S + 1e-9], dur)
    if cov < OVERVIEW_MIN_COVERAGE:
        raise VisualCheckError([_m("visual.overview_coverage", interval=OVERVIEW_MAX_INTERVAL_S, coverage=cov)])
    rec = {"t": now_iso(), "video": vid, "duration_s": round(dur, 3), "sheets": over, "dense": den,
           "verdict": verdict, "observations": obs, "fixes": fixes.strip(), "by": by}
    recs = load(project)
    from .renders import link
    rid = link(project, video, "visual_checks", {"verdict": verdict, "record": len(recs),
                                                  "file": str(_path(project).resolve())})
    if rid:
        rec["render_id"] = rid
    recs.append(rec)
    write_json(_path(project), recs)
    return rec


def _coverage(sheets: list[dict], dur: float) -> float:
    iv = sorted((max(0.0, s["start"]), min(dur, s["end"])) for s in sheets)
    tot, cur = 0.0, None
    for a, b in iv:
        if cur and a <= cur[1]:
            cur = (cur[0], max(cur[1], b))
        else:
            if cur:
                tot += cur[1] - cur[0]
            cur = (a, b)
    if cur:
        tot += cur[1] - cur[0]
    return tot / dur if dur else 0.0


def _covers(sheets: list[dict], t0: float, t1: float, interval: float) -> bool:
    """Dense items (< 1 s) accept sheets up to twice their interval (0.25 -> 0.5 s); 1 s items need 1 s sheets."""
    allowed = interval * 2 if interval < 1.0 else interval
    ok = [s for s in sheets if s["interval"] <= allowed + 1e-9]
    part = [{"start": max(s["start"], t0) - t0, "end": min(s["end"], t1) - t0} for s in ok
            if s["end"] > t0 and s["start"] < t1]
    return _coverage(part, t1 - t0) >= 0.85 if t1 > t0 else True


def status(project: Path, video: Path, dense_items: list[dict] | None = None) -> dict:
    project, video = Path(project), Path(video)
    if not video.is_absolute() and not video.exists():
        video = project / video
    out = {"video": str(video), "exists": video.exists()}
    if not video.exists():
        return {**out, "sheet_created": False, "assessed": False, "final_checked": False, "fixes": [],
                "issues_found_before": False, "dense_missing": [], "last_verdict": None, "records": 0}
    vid = video_id(video)
    created = []
    for sc in (project / "qa").glob("*.sheet.json") if (project / "qa").exists() else []:
        try:
            meta = read_json(sc)
        except (OSError, ValueError):
            continue
        if _same(meta.get("video", {}), vid):
            created.append(Path(meta["sheet"]).name)
    recs = load(project)
    mine = [r for r in recs if _same(r["video"], vid)]
    stale = [r for r in recs if r["video"]["path"] == vid["path"] and not _same(r["video"], vid)]
    earlier_issues = [r for r in recs if r["verdict"] == "issues" and not _same(r["video"], vid)]
    last = mine[-1] if mine else None
    seen = [s for r in mine for s in r["sheets"] + r["dense"]]
    missing = [d for d in (dense_items or []) if not _covers(seen, d["t0"], d["t1"], d.get("interval", 0.25))]
    return {**out, "sheet_created": bool(created), "sheets": sorted(created), "records": len(mine),
            "stale_records": len(stale), "assessed": bool(mine),
            "last_verdict": last["verdict"] if last else None,
            "observations": last["observations"] if last else None,
            "issues_found_before": bool(earlier_issues) or any(r["verdict"] == "issues" for r in mine[:-1]),
            "fixes": [r["fixes"] for r in recs if r.get("fixes")],
            "final_checked": bool(last and last["verdict"] in ("ok", "accepted")),
            "dense_required": len(dense_items or []),
            "dense_missing": [{"clip": d["clip"], "t0": d["t0"], "t1": d["t1"], "cmd": d.get("cmd")} for d in missing]}


def readiness(tech: str | None, review_verdict: str | None, vs: dict) -> tuple[str, list[str]]:
    """READY only with TECH PASS, review OK (or OK WITH ACCEPTED FINDINGS -> limitations) AND a documented visual
    assessment of this very render. Without it: NOT READY (never 'fully READY')."""
    blockers, limits = [], []  # texts for people: i18n.Msg (CLI language + stable id); the label never depends on them
    if tech is None:
        blockers.append(_m("visual.reason.qa_not_run"))
    elif tech == "NOT READY":
        blockers.append(_m("visual.reason.qa_not_ready"))
    elif tech != "TECH PASS":
        limits.append(_m("visual.reason.qa_status", status=tech))
    if review_verdict == "NEEDS WORK":
        blockers.append(_m("visual.reason.review_needs_work"))
    elif review_verdict == "OK WITH ACCEPTED FINDINGS":
        limits.append(_m("visual.reason.review_accepted"))
    elif review_verdict is None:
        blockers.append(_m("visual.reason.review_not_run"))
    if not vs.get("assessed"):
        blockers.append(_m("visual.reason.not_assessed"))
    elif vs.get("last_verdict") == "issues":
        blockers.append(_m("visual.reason.last_check_issues"))
    elif vs.get("last_verdict") == "accepted":
        limits.append(_m("visual.reason.accepted_defects"))
    if vs.get("assessed") and vs.get("dense_missing"):
        limits.append(_m("visual.reason.dense_missing", clips=", ".join(d["clip"] for d in vs["dense_missing"])))
    if blockers:
        return "NOT READY", blockers + limits
    return ("READY WITH KNOWN LIMITATIONS", limits) if limits else ("READY", [])


def final_gate(project: Path, video: Path, timeline: Path | None = None, fallback_note: str | None = None) -> dict:
    """P5.1 - the binding final gate of a delivered film (`ready`). It reuses readiness() (technical QA + review +
    documented visual check of THIS render) and adds what the P5 agent tests showed to be missing:
      - the video must exist and come from the standard `render` (a render manifest); a video assembled in another
        way is NOT READY, unless the agent documents an emergency fallback (`fallback_note`) - then it is at most
        READY WITH KNOWN LIMITATIONS and still needs the same QA and visual check;
      - a preview is not a delivered film: the render profile must be `final`;
      - the technical QA record must belong to this very video (same render_id, or newer than a fallback video).
    Writes qa/ready_<video>.json; the label never depends on the language."""
    import os
    from .renders import find_render, snapshot_timeline
    from .review import review_timeline
    project, video = Path(project), Path(video)
    blockers, limits = [], []
    out = {"created": now_iso(), "video": str(video), "render_id": None, "profile": None,
           "fallback_note": fallback_note or None}
    if not video.exists():
        blockers.append(_m("visual.reason.no_final_output"))
        out.update(label="NOT READY", reasons=[str(x) for x in blockers], reason_ids=[x.id for x in blockers])
        return out
    man = find_render(project, video)
    if man:
        out["render_id"], out["profile"] = man["render_id"], man["params"].get("profile")
        if out["profile"] != "final":
            blockers.append(_m("visual.reason.not_final_profile", profile=out["profile"]))
        tl = Path(timeline) if timeline else snapshot_timeline(man)
    else:
        if fallback_note:
            limits.append(_m("visual.reason.fallback_output", note=fallback_note))
        else:
            blockers.append(_m("visual.reason.not_from_render"))
        tl = Path(timeline) if timeline else project / "timeline.json"
    if not tl.is_absolute() and not tl.exists():
        tl = project / tl
    tech, q = None, project / "qa" / f"qa_{video.stem}.json"
    if q.exists():
        rec = read_json(q)
        fresh = rec.get("render_id") == man["render_id"] if man else os.path.getmtime(q) >= os.path.getmtime(video)
        if fresh:
            tech = rec.get("status_technical")
        else:
            blockers.append(_m("visual.reason.qa_stale"))
    rv = review_timeline(project, tl, None, write=False) if tl.exists() else None
    vs = status(project, video, rv["dense_checks"] if rv else [])
    label, reasons = readiness(tech, rv["verdict"] if rv else None, vs)
    if blockers:
        label = "NOT READY"
    elif limits and label == "READY":
        label = "READY WITH KNOWN LIMITATIONS"
    allr = blockers + list(reasons) + limits
    out.update(timeline=str(tl), qa_status=tech, review_verdict=rv["verdict"] if rv else None,
               visual_last_verdict=vs.get("last_verdict"), label=label, reasons=[str(x) for x in allr],
               reason_ids=[getattr(x, "id", None) for x in allr], visual=vs)
    return out


def format_status(vs: dict, label: str | None = None, reasons: list[str] | None = None) -> str:
    yes = lambda v: _t("visual.yes") if v else _t("visual.no")  # noqa: E731
    fixes = "; ".join(vs.get("fixes") or []) or ("–" if not vs.get("issues_found_before") else _t("visual.fixes_missing"))
    L = [_t("visual.status.title", video=Path(vs["video"]).name),
         _t("visual.status.sheet", yes=yes(vs.get("sheet_created")), sheets=vs.get("sheets", [])),
         _t("visual.status.assessed", yes=yes(vs.get("assessed")), records=vs.get("records", 0),
            verdict=vs.get("last_verdict")),
         _t("visual.status.fixes", fixes=fixes),
         _t("visual.status.final", yes=yes(vs.get("final_checked"))),
         _t("visual.status.dense", required=vs.get("dense_required", 0), missing=len(vs.get("dense_missing") or []))]
    for d in vs.get("dense_missing") or []:
        L.append(_t("visual.status.dense_item", clip=d["clip"], t0=d["t0"], t1=d["t1"], cmd=d.get("cmd")))
    if vs.get("stale_records"):
        L.append(_t("visual.status.stale", n=vs["stale_records"]))
    if label:
        L.append(_t("visual.status.readiness_reasons", label=label, reasons="; ".join(reasons)) if reasons
                 else _t("visual.status.readiness", label=label))
    return "\n".join(L)
