"""Command line: python run_studio.py <command> ..."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from .common import ASPECTS, SCHEMA_VERSION, TOOL_VERSION, Logger, now_iso, read_json, write_json
from .annotations import AnnotationError, load_annotations, project_annotations
from .annotations import validate as validate_annotations
from .i18n import m as _m
from .i18n import t as _t


def _log(project: Path) -> Logger:
    return Logger(Path(project) / "logs" / "studio.log")


def duration_arg(txt: str):
    """--duration: seconds (> 0) or 'auto' (0.3.3 E)."""
    if str(txt).strip().lower() == "auto":
        return "auto"
    try:
        v = float(txt)
    except ValueError:
        raise argparse.ArgumentTypeError(_t("cli.duration.not_number", value=repr(txt)))
    if v <= 0:
        raise argparse.ArgumentTypeError(_t("cli.duration.not_positive", value=repr(txt)))
    return v


def cmd_init(a) -> None:
    project = Path(a.project)
    if (project / "project.json").exists() and not a.force:
        raise SystemExit(_t("cli.init.exists", path=project / "project.json"))
    src = Path(a.source).resolve()
    if project.resolve() == src or src in project.resolve().parents:
        raise SystemExit(_t("cli.init.inside_source"))
    w, h = ASPECTS[a.aspect]
    auto = a.duration in (None, "auto")
    write_json(project / "project.json", {
        "schema_version": SCHEMA_VERSION, "tool_version": TOOL_VERSION, "created": now_iso(),
        "source_dir": str(src), "output_dir": str((project / "output").resolve()),
        # 0.3.3 E: 'auto' = null until the material is known (pacing fills in the estimate)
        "target_duration_s": None if auto else a.duration, "duration_source": "auto" if auto else "user",
        "duration_history": [] if auto else [_reason({"t": now_iso(), "value": a.duration, "by": "user"},
                                                      "cli.duration.reason_user")],
        "aspect_ratio": a.aspect, "width": w, "height": h, "fps": a.fps,
        "style": a.style, "music_mode": a.music, "analysis_profile": "standard", "privacy_consent": False,
    })
    print(_t("cli.init.created", project=project))


def _reason(entry: dict, msg_id: str, **params) -> dict:
    """P4.1: duration_history entry with a reason written by the tool: "reason" = text in the CLI language (as
    before), "reason_id" / "reason_params" = its language-independent identity. A reason given by a person (--reason)
    is free text and has no id."""
    from .i18n import record
    rec = record(msg_id, **params)
    return dict(entry, reason=_t(msg_id, **params), reason_id=rec["id"], reason_params=rec["params"])


def cmd_ingest(a) -> None:
    from .ingest import ingest
    p = read_json(Path(a.project) / "project.json")
    media = ingest(Path(p["source_dir"]), Path(a.project), _log(a.project))
    if media.get("source_warnings"):  # 0.3.2 D + E
        print(_t("cli.ingest.source_warnings"))
        for ln in media["source_warnings"]:
            print("  - " + ln)


def cmd_contact(a) -> None:
    from .contact import contact_all
    media = read_json(Path(a.project) / "media.json")
    idx = contact_all(media, Path(a.project), _log(a.project), step_s=a.step, only=a.only or None,
                      hwaccel=_hwaccel(a.no_hw))
    print(json.dumps(idx, ensure_ascii=False, indent=1))


def _hwaccel(no_hw: bool):
    """--no-hw wins; otherwise configuration (hwaccel: qsv = try QSV with software fallback as in 0.3.3, none)."""
    from .config import hwaccel
    return hwaccel(no_hw)


def cmd_config(a) -> None:
    from . import config
    if a.action == "show":
        s = config.summary()
        for v in s.values():  # P4.1: "source" stays the machine value, "source_text" is the same in the CLI language
            if isinstance(v, dict) and "source" in v:
                v["source_text"] = config.source_text(v["source"])
        print(json.dumps(s, ensure_ascii=False, indent=1))
        return
    target = Path(a.file) if a.file else config.ROOT / config.CONFIG_NAME
    vals = {"projects_dir": a.projects_dir, "font_file": a.font_file, "ffmpeg": a.ffmpeg, "ffprobe": a.ffprobe,
            "hwaccel": a.hwaccel, "profile_dir": a.profile_dir}
    if vals["projects_dir"]:
        vals["projects_dir"] = str(Path(vals["projects_dir"]).resolve())
    created, msg = config.init_file(target, vals)
    print(msg)


def cmd_profile(a) -> None:
    """P3: user profile (preferences, communication language) - profiles/README.md."""
    from . import profile
    if a.action == "init":
        created, msg = profile.init(Path(a.target))
        print(msg)
        if not created:
            raise SystemExit(2)
        return
    data, f, src = profile.load(a.profile)
    if a.action == "check":
        print(_t("cli.profile.ok", path=f) if data is not None else profile.source_text(src))
        return
    if a.json:
        lang, lsrc = profile.effective_language(data)
        print(json.dumps({"profile_file": str(f) if f else None, "source": src, "language": lang,
                          "language_source": lsrc, "language_source_text": profile.language_source_text(lsrc),
                          "priority": profile.PRIORITY_TEXT,
                          "protected": profile.PROTECTED_TEXT, "profile": data}, ensure_ascii=False, indent=1))
    else:
        print(profile.text(data, f, src))


def cmd_doctor(a) -> None:
    from .doctor import main as doctor_main
    out = None if a.no_report else (Path(a.out) if a.out else Path(__file__).resolve().parents[1] / "reports" / "hardware.json")
    sys.exit(doctor_main(out, qsv_test=not a.no_qsv_test, as_json=a.json))


def cmd_validate(a) -> None:
    from .timeline import summary, validate
    if getattr(a, "annotations", False):  # 0.3.2: type check of analysis/annotations.json only
        ap_ = Path(a.project) / "analysis" / "annotations.json"
        if not ap_.exists():
            print(_t("cli.validate.no_annotations", path=ap_))
            return
        from .trackstore import apply as apply_store, load as load_store
        mp_ = Path(a.project) / "media.json"
        ids = {m["id"] for m in read_json(mp_).get("media", [])} if mp_.exists() else None
        ann_, notes = apply_store(read_json(ap_), load_store(Path(a.project)))
        for n_ in notes:
            print(_t("cli.tracks.note", note=n_))
        errs, warns = validate_annotations(ann_, ids)
        if errs:
            raise AnnotationError(ap_, errs, warns)
        for w in warns:
            print(_t("cli.validate.warning", field=w["field"], msg=w["msg"]))
        print(_t("cli.validate.annotations_ok", path=ap_, n=len(warns)))
        return
    tp = Path(a.timeline) if getattr(a, "timeline", None) else Path(a.project) / "timeline.json"
    if not tp.is_absolute() and not tp.exists():
        tp = Path(a.project) / tp
    tl = read_json(tp)
    media = read_json(Path(a.project) / "media.json")
    print("timeline:", tp)
    errs = validate(tl, media)
    print(json.dumps(summary(tl), ensure_ascii=False, indent=1))
    if errs:
        print(_t("cli.validate.errors") + "\n  " + "\n  ".join(errs))
        sys.exit(1)
    print("timeline OK")


def cmd_render(a) -> None:
    from .render import render
    render(Path(a.project), a.profile, _log(a.project), encoder=a.encoder, overwrite=a.overwrite,
           timeline_path=Path(a.timeline) if a.timeline else None)


def pick_qa_video(project: Path, profile: str, timeline_path: Path | None) -> tuple[Path, str]:
    """Video for QA when --video is not given.
    0.3.2: the newest render whose manifest snapshot has the same content (sha256) as the timeline being checked.
    The frame size alone never decides when identified renders exist. Only when the project has no identified render
    of the profile at all (renders before 0.3.2) the old rule applies: newest output with the timeline's frame size
    (T02: without it the newest final_9x16.mp4 was checked against the 16:9 timeline)."""
    from .frames import probe
    from .renders import find_render, sha256_file
    p = read_json(project / "project.json")
    tlp = Path(timeline_path or project / "timeline.json")
    tl = read_json(tlp)
    outs = list(Path(p["output_dir"]).glob(f"{profile}.mp4")) + list(Path(p["output_dir"]).glob(f"{profile}_*.mp4"))
    outs = [f for f in outs if not f.name.startswith("_tmp_")]
    if not outs:
        raise SystemExit(_t("cli.qa.no_video", dir=p["output_dir"], profile=profile))
    ident = [(f, find_render(project, f)) for f in outs]
    known = [(f, m) for f, m in ident if m]
    if known:
        sha = sha256_file(tlp)
        match = [(f, m) for f, m in known if m["timeline"]["sha256"] == sha]
        if not match:
            raise SystemExit(_t("cli.qa.no_matching_render", profile=profile, timeline=tlp.name, n=len(known)))
        v, m = max(match, key=lambda x: x[0].stat().st_mtime)
        return v, _m("cli.qa.why_identity", render_id=m["render_id"])
    fit = []
    for f in outs:
        try:
            i = probe(f)
        except RuntimeError:
            continue
        if (i["width"], i["height"]) == (tl["width"], tl["height"]):
            fit.append(f)
    if not fit:
        raise SystemExit(_t("cli.qa.no_size_match", profile=profile, width=tl["width"], height=tl["height"]))
    v = max(fit, key=lambda f: f.stat().st_mtime)
    return v, _m("cli.qa.why_size", profile=profile, width=tl["width"], height=tl["height"], n=len(fit),
                 total=len(outs))


def cmd_qa(a) -> None:
    from .qa import qa
    tlp = Path(a.timeline) if a.timeline else None
    if tlp is not None and not tlp.is_absolute() and not tlp.exists():
        tlp = Path(a.project) / tlp
    if a.video:
        video = Path(a.video)
    else:
        video, why = pick_qa_video(Path(a.project), a.profile, tlp)
        print("QA video:", video, "–", why)
    r = qa(Path(a.project), video, _log(a.project), timeline_path=tlp)
    for c in r["checks"]:
        print(f"  {c['status'].upper():4} {c['name']}: {c['evidence']}")
    print(r["status_technical"], "| frame sheet:", r["frame_sheet"])


def cmd_verify(a) -> None:
    from .ingest import verify_originals
    media = read_json(Path(a.project) / "media.json")
    res = verify_originals(media, _log(a.project))
    sys.exit(0 if all(r["ok"] for r in res) else 1)


def cmd_beats(a) -> None:
    from .music import analyze
    r = analyze(Path(a.audio), a.bpm)
    print(json.dumps(r, ensure_ascii=False))


def cmd_build(a) -> None:
    from .build import build_timeline
    from .timeline import summary
    tl = build_timeline(Path(a.project), Path(a.shots or Path(a.project) / "analysis" / "shots.json"),
                        aspect=a.aspect, out=Path(a.out) if a.out else None)
    print(json.dumps(summary(tl), ensure_ascii=False))
    print("->", tl.get("_written"))


def ring_reference(p: Path, media_id: str, ref: float | None) -> tuple[float, str]:
    """Reference direction of `stills --ring`: --ref, else the annotated travel direction / neutral reference."""
    from .variety import reference_of
    if ref is not None:
        return float(ref), _m("cli.ring.ref_given")
    ann = project_annotations(p, {})
    y, kind = reference_of((ann.get("media") or {}).get(media_id), None)
    if y is None:
        return 0.0, _m("cli.ring.ref_unknown_static" if kind == "static_unknown" else "cli.ring.ref_unknown")
    return y, _m("cli.ring.ref_travel" if kind == "travel" else "cli.ring.ref_static")


def cmd_stills(a) -> None:
    from .build import stills, stills_grid
    from .render import next_free_output
    p = Path(a.project)
    if getattr(a, "sectors", False):  # 0.3.2 E: experimental diagnostics of an incomplete 360 recording
        from .sources import sector_profile, store_profile
        media = read_json(p / "media.json")
        rec = next((m for m in media["media"] if m["id"] == a.media_id), None)
        if rec is None:
            raise SystemExit("stills: " + _t("cli.media_not_in_media_json", media_id=a.media_id))
        dur = rec.get("duration_s")
        times = [a.t] + ([dur * f for f in (0.25, 0.5, 0.75)] if dur else [])
        prof = sector_profile(Path(media["source_dir"]) / rec["path"], dur, times)
        out = store_profile(p, a.media_id, rec, prof, "stills --sectors")
        print(json.dumps(prof, ensure_ascii=False, indent=1))
        print(_t("cli.stills.sectors_saved", path=out))
        return
    if a.ring:
        from .variety import ring_rows
        ref, why = ring_reference(p, a.media_id, a.ref)
        pitches = _floats(a.ring_pitch)
        aspect = a.aspect or read_json(p / "project.json").get("aspect_ratio", "16:9")
        rows = ring_rows(ref, a.ring, pitches, a.hfov)
        out = Path(a.out) if a.out else next_free_output(
            p / "analysis" / "stills" / f"{a.media_id}_t{a.t}_ring{a.ring}_{aspect.replace(':', 'x')}.jpg")
        print(_t("cli.stills.ring_info", ref=ref, why=why, n=a.ring, rows=len(pitches), pitches=pitches, hfov=a.hfov,
                 aspect=aspect))
        print(stills_grid(p, a.media_id, a.t, rows, out, aspect))
        return
    if not a.views:
        raise SystemExit(_t("cli.stills.need_views"))
    views = [tuple(float(x) for x in v.split(",")) for v in a.views.replace(" ", ";").split(";") if v]
    out = Path(a.out) if a.out else Path(a.project) / "analysis" / "stills" / f"{a.media_id}_t{a.t}.jpg"
    print(stills(Path(a.project), a.media_id, a.t, views, out))


def cmd_classify(a) -> None:
    from .classify import classify_media, missing_kinds, summarize_kinds
    p = Path(a.project)
    media = read_json(p / "media.json")
    classify_media(media, p, _log(p), force=a.force)
    media["kinds"], media["missing_kinds"] = summarize_kinds(media), missing_kinds(media)
    write_json(p / "media.json", media)
    for m in media["media"]:
        print(f"  {m.get('kind', '?'):14s} {m.get('kind_confidence', ''):6s} {m['path']}")
    print(_t("cli.classify.summary", kinds=media["kinds"], missing=media["missing_kinds"]))


def cmd_context(a) -> None:
    from .context import run_context
    print(json.dumps(run_context(Path(a.project)), ensure_ascii=False, indent=1))


def cmd_maps(a) -> None:
    from .maps import analyze_map, format_note
    p = Path(a.project)
    media = read_json(p / "media.json")
    aspect = read_json(p / "project.json").get("aspect_ratio", "16:9")
    out = {}
    for m in media["media"]:
        if m.get("kind") in ("map_animation", "graphic") and m.get("type") == "image":
            fmt = format_note(m.get("dimensions"), aspect)
            out[m["id"]] = {"static": True, "format": fmt}
            print(m["id"], _t("cli.maps.static"), fmt["note"])
        elif m.get("kind") == "map_animation" or (a.only and m["id"] in a.only):
            r = analyze_map(Path(media["source_dir"]) / m["path"], p / "analysis" / "cache", m.get("fingerprint"))
            fmt = format_note(m.get("dimensions"), aspect)
            out[m["id"]] = {"segments": r["segments"], "recommend": r["recommend"], "format": fmt}
            print(m["id"], json.dumps(r["segments"], ensure_ascii=False), json.dumps(r["recommend"], ensure_ascii=False),
                  fmt["note"])
    write_json(p / "analysis" / "maps.json", out)


def _profile_for(p: Path):
    from .context import infer_activity
    from .profiles import activity_profile
    project = read_json(p / "project.json")
    ctx_p = p / "analysis" / "context.json"
    ctx = read_json(ctx_p) if ctx_p.exists() else infer_activity(read_json(p / "media.json"), project)
    act = ctx.get("mix") if ctx.get("activity") == "mixed" and len(ctx.get("mix") or {}) > 1 else ctx.get("activity")
    return project, activity_profile(act, project.get("profile_overrides"))


def auto_duration(p: Path, project: dict, prof: dict, aspect: str) -> dict:
    """0.3.3 E: orientation length from the material (pacing.suggest_duration) -> project.json (initial estimate,
    its basis, history). Never called when the user gave the length."""
    from .pacing import suggest_duration
    sug = suggest_duration(read_json(p / "media.json"), prof, aspect)
    project["target_duration_s"] = sug["target_s"]
    project["duration_source"] = "auto"
    project["duration_auto"] = dict(sug, created=now_iso())
    entry = {"t": now_iso(), "value": sug["target_s"], "by": "tool"}
    project.setdefault("duration_history", []).append(
        _reason(entry, "cli.duration.reason_auto_capped", why=sug["why"], cap=sug["initial_cap_s"])
        if sug["cap_applied"] else _reason(entry, "cli.duration.reason_auto", why=sug["why"]))
    write_json(p / "project.json", project)
    print(_t("cli.pacing.auto_length", s=sug["target_s"], why=sug["why"]))
    for n_ in sug["notes"]:
        print("  - " + n_)
    return sug


def cmd_pacing(a) -> None:
    from .pacing import plan
    p = Path(a.project)
    project, prof = _profile_for(p)
    aspect = a.aspect or project.get("aspect_ratio", "16:9")
    if project.get("target_duration_s") is None or (a.duration == "auto" and getattr(a, "save", False)):
        if project.get("duration_source") == "user" and getattr(a, "by", "agent") != "user":
            raise SystemExit(_t("cli.pacing.user_wins_auto", duration=project.get("target_duration_s")))
        auto_duration(p, project, prof, aspect)
    elif a.duration == "auto":  # show the estimate, change nothing
        from .pacing import suggest_duration
        sug = suggest_duration(read_json(p / "media.json"), prof, aspect)
        print(_t("cli.pacing.estimate_unsaved", s=sug["target_s"], why=sug["why"]))
    if getattr(a, "save", False) and a.duration is None:
        raise SystemExit(_t("cli.pacing.save_needs_duration"))
    if getattr(a, "save", False) and isinstance(a.duration, float):
        old = project.get("target_duration_s")
        if project.get("duration_source") == "user" and a.by != "user":
            raise SystemExit(_t("cli.pacing.user_wins_agent", old=old))
        if not a.reason and a.by != "user":
            raise SystemExit(_t("cli.pacing.save_needs_reason"))
        project["target_duration_s"] = a.duration
        if a.by == "user":
            project["duration_source"] = "user"
        entry = {"t": now_iso(), "value": a.duration, "previous": old, "by": a.by}
        entry = dict(entry, reason=a.reason) if a.reason else _reason(entry, "cli.duration.reason_user_instruction")
        project.setdefault("duration_history", []).append(entry)
        write_json(p / "project.json", project)
        print(_t("cli.pacing.saved", old=old if old is None else f"{old:g}", new=a.duration, by=a.by,
                 reason=entry["reason"]))
    film_s = a.duration if isinstance(a.duration, float) else project["target_duration_s"]
    r = plan(prof, film_s, aspect, bpm=a.bpm, n_available=a.available)
    r["duration_source"] = project.get("duration_source", "user")
    write_json(p / "analysis" / "pacing.json", r)
    print(json.dumps(r, ensure_ascii=False, indent=1))


def cmd_plan_camera(a) -> None:
    from .camera import plan_move, plan_reveal
    _, prof = _profile_for(Path(a.project))
    s = [float(x) for x in a.start.split(",")]
    if a.reveal:
        r = plan_reveal({"yaw": s[0], "pitch": s[1], "hfov": s[2]}, a.duration, prof["camera"])
    else:
        t = [float(x) for x in a.target.split(",")]
        r = plan_move({"yaw": s[0], "pitch": s[1], "hfov": s[2]}, {"yaw": t[0], "pitch": t[1], "hfov": t[2]},
                      a.duration, prof["camera"], source_available_s=a.available)
    print(json.dumps(r, ensure_ascii=False, indent=1))


def cmd_adapt(a) -> None:
    from .aspect import adapt_timeline, direct_aspect
    from .render import next_free_output
    p = Path(a.project)
    tl = read_json(Path(a.timeline) if a.timeline else p / "timeline.json")
    ann = project_annotations(p, None)
    media = read_json(p / "media.json")
    tag = a.aspect.replace(":", "x")
    if a.direct:
        alts = None
        sp = Path(a.alternatives) if a.alternatives else p / "analysis" / "shots.json"
        if sp.exists():
            alts = [_alt_clip(x) for x in read_json(sp).get("alternatives", [])] or None
        out, decisions = direct_aspect(tl, a.aspect, media, ann, _camera_limits(p, media, ann), alts)
        dst = Path(a.out) if a.out else next_free_output(p / f"timeline_{tag}_directed.json")
    else:
        out = adapt_timeline(tl, a.aspect, media, ann)
        decisions = None
        dst = Path(a.out) if a.out else p / f"timeline_{tag}.json"
    if dst.exists() and not a.force:
        raise SystemExit(_t("cli.adapt.exists", path=dst))
    write_json(dst, out)
    print(dst)
    if decisions is not None:
        dp = dst.with_name(dst.stem + "_decisions.json")
        write_json(dp, decisions)
        for d in decisions:
            if d["action"] != "keep" or d.get("before"):
                print(f"   {d['clip']:6s} {d['action']:22s} "
                      + _t("cli.adapt.before_after", before=d.get("before"), after=d.get("after", d.get("before"))))
        print("  " + _t("cli.adapt.decisions_written", path=dp))
    for n in out["notes"][-12:]:
        print("  ", n)


def _alt_clip(s: dict) -> dict:
    """shots.json shot -> timeline-like clip for direct_aspect (alternatives)."""
    return {"id": s.get("id", "alt"), "kind": s.get("kind", "360"), "media_id": s["media_id"],
            "source_in_s": s["src_in"], "view_class": s.get("view_class", "unknown"),
            "camera_keyframes": s.get("keyframes", []), "note": s.get("note", ""),
            "from_aspect": s.get("from_aspect", "16:9")}


def _camera_limits(p: Path, media: dict, ann: dict | None) -> dict:
    from .context import infer_activity
    from .profiles import activity_profile
    project = read_json(p / "project.json")
    cp = p / "analysis" / "context.json"
    ctx = read_json(cp) if cp.exists() else infer_activity(media, project, ann or {})
    act = ctx.get("mix") if ctx.get("activity") == "mixed" and len(ctx.get("mix") or {}) > 1 else ctx.get("activity")
    return activity_profile(act, project.get("profile_overrides"))["camera"]


def _floats(txt: str) -> list[float]:
    if ":" in txt:
        a, b, st = (float(x) for x in txt.split(":"))
        n = int(round((b - a) / st)) + 1
        return [round(a + i * st, 3) for i in range(n)]
    return [float(x) for x in txt.split(",") if x.strip()]


def cmd_track_sheet(a) -> None:
    from .frames import track_sheet
    p = Path(a.project)
    media = read_json(p / "media.json")
    m = next((x for x in media["media"] if x["id"] == a.media_id), None)
    if m is None:
        raise SystemExit(_t("cli.media_not_in_media_json", media_id=a.media_id))
    y0, y1 = _floats(a.yaw)
    p0, p1 = _floats(a.pitch)
    out = Path(a.out) if a.out else p / "analysis" / "tracks" / f"{a.media_id}_{a.times.replace(':', '-').replace(',', '_')}.jpg"
    r = track_sheet(Path(media["source_dir"]) / m["path"], _floats(a.times), out, (y0, y1), (p0, p1), a.step, a.width)
    print(r["out"])


def cmd_tracks(a) -> None:
    """Temporal tracks. 0.3.3 C: every change also goes to analysis/tracks/_store.json, from which the tracks are
    joined back when annotations.json is read (a script rewriting annotations.json no longer loses them)."""
    import shutil
    import time
    from . import trackstore as TS
    from .inputs import InputError
    from .tracks import merge_tracks, validate_track
    p = Path(a.project)
    ann_p = p / "analysis" / "annotations.json"
    raw = load_annotations(ann_p, {"media": {}, "clips": {}})
    store = TS.load(p)
    changed, lines = False, []
    if a.add and a.replace:
        raise InputError("input.tracks_add_replace")
    src_file = a.add or a.replace
    if src_file or a.remove:
        new_store = store is None
        if new_store:
            store = TS.empty()
            k = TS.seed_from_annotations(store, raw)
            if k:
                lines.append(_t("cli.tracks.store_created", n=k))
        ann = raw
        if src_file:
            new = read_json(Path(src_file))
            clips = new.pop("clips", None)
            body = {k: v for k, v in new.items() if not k.startswith("_")}
            errs = TS.check_ids(body)
            ann, e2 = merge_tracks(ann, body, clips)
            errs += e2
            if errs:
                raise SystemExit(_t("cli.tracks.errors") + "\n  " + "\n  ".join(errs))
            try:
                lines += TS.put(store, body, clips, f"tracks --{'replace' if a.replace else 'add'} {Path(src_file).name}",
                                replace_only=bool(a.replace))
            except ValueError as e:
                raise InputError("input.tracks_invalid", error=e)
        for spec in a.remove or []:
            mid, sep, tid = spec.partition(":")
            if not sep or not mid or not tid:
                raise InputError("input.tracks_remove_spec", spec=repr(spec))
            ids = [t.get("id") for t in ((ann.get("media") or {}).get(mid) or {}).get("tracks", [])]
            stored = ((store.get("media") or {}).get(mid) or {}).get("tracks", {})
            if tid not in ids and tid not in stored:
                import difflib
                cand = sorted(set(ids) | set(stored))
                near = difflib.get_close_matches(tid, cand, n=2, cutoff=0.4)
                if near:
                    raise InputError("input.track_unknown_near", track=tid, media_id=mid, near=", ".join(near))
                raise InputError("input.track_unknown", track=tid, media_id=mid,
                                 tracks=", ".join(cand) or _t("input.none"))
            m = ann.get("media", {}).get(mid)
            if m and m.get("tracks"):
                m["tracks"] = [t for t in m["tracks"] if t.get("id") != tid]
            for key, c in (ann.get("clips") or {}).items():
                if key.split("@", 1)[0] == mid and isinstance(c, dict) and c.get("track") == tid:
                    c.pop("track")
            lines.append(TS.remove(store, mid, tid, a.reason or ""))
        if ann_p.exists():  # never lose the previous annotations (0.3.3: a second change in the same second -> _2)
            bk, i = ann_p.with_name(f"annotations_backup_{time.strftime('%Y%m%d_%H%M%S')}.json"), 2
            while bk.exists():
                bk, i = ann_p.with_name(f"annotations_backup_{time.strftime('%Y%m%d_%H%M%S')}_{i}.json"), i + 1
            shutil.copy2(ann_p, bk)
        write_json(ann_p, ann)
        sp = TS.save(p, store)
        changed = True
        for ln in lines:
            print("  " + ln)
        print(_t("cli.tracks.written", annotations=ann_p, store=sp))
    ann, notes = TS.apply(raw if not changed else read_json(ann_p), store)
    for n_ in notes:
        print(_t("cli.tracks.note", note=n_))
    n = 0
    for mid, m in ann.get("media", {}).items():
        for tr in (m or {}).get("tracks", []):
            n += 1
            keys = tr.get("keys", [])
            span = f"{keys[0]['t']}–{keys[-1]['t']} s" if keys and "t" in keys[0] else _t("cli.tracks.static_span")
            errs = validate_track(tr)
            ver = (((store or {}).get("media") or {}).get(mid) or {}).get("tracks", {}).get(tr["id"], {}).get("version")
            print(f"  {mid} {tr['id']:12s} {tr['role']:10s} {tr.get('kind', tr.get('value', '')):8s} "
                  + _t("cli.tracks.keys", n=len(keys), span=span)
                  + (f"  v{ver}" if ver else "  " + _t("cli.tracks.only_in_annotations") if store else "")
                  + ("  " + _t("cli.tracks.error", errors=errs) if errs else ""))
    rem = [(mid, tid) for mid, ms in ((store or {}).get("media") or {}).items() for tid in (ms.get("removed") or {})]
    print(_t("cli.tracks.total_removed", n=n, removed=len(rem)) if rem else _t("cli.tracks.total", n=n))


def cmd_compare(a) -> None:
    from .compare import compare_clips
    p = Path(a.project)
    rel = lambda x: Path(x) if Path(x).is_absolute() else p / x  # noqa: E731
    for r in compare_clips(p, rel(a.before), rel(a.after), [x.strip() for x in a.clips.split(",") if x.strip()],
                           a.name, tuple(a.labels.split(",", 1)) if a.labels else None, a.profile, _log(a.project)):
        print(r["clip"], "->", r["video"])


def cmd_review(a) -> None:
    from .review import format_review, review_timeline
    r = review_timeline(Path(a.project), Path(a.timeline) if a.timeline else None, Path(a.video) if a.video else None)
    print(format_review(r))
    print("->", r.get("written"))


def cmd_prepare(a) -> None:
    """One step for a new film: init + ingest (with kinds) + context + maps + pacing plan + contact sheets."""
    p = Path(a.project)
    if not (p / "project.json").exists():
        cmd_init(a)
    if a.fieldtest:
        from . import fieldtest as ft
        ft.start(p, a.source, a.duration, a.aspect, a.activity, a.music if a.music != "auto" else None, a.note)
    cmd_ingest(a)
    if a.activity:
        proj = read_json(p / "project.json")
        proj["activity"] = a.activity
        write_json(p / "project.json", proj)
    cmd_context(a)
    a.only = None
    cmd_maps(a)
    a.duration2 = None
    ns = argparse.Namespace(project=a.project, duration=None, aspect=None, bpm=None, available=None, save=False,
                            reason=None, by="agent")
    cmd_pacing(ns)
    if not a.no_contact:
        ns = argparse.Namespace(project=a.project, step=a.step, only=None, no_hw=a.no_hw)
        cmd_contact(ns)
    print(_t("cli.prepare.next_step"))


def cmd_fieldtest(a) -> None:
    from . import fieldtest as ft
    p = Path(a.project) if getattr(a, "project", None) else None
    act = a.action
    if act == "index":
        from .config import projects_dir
        res = ft.index(projects_dir(a.projects), Path(a.out))
        print(_t("cli.fieldtest.index_done", n=len(res["rows"]), k=len(res["promotion_candidates"]), path=a.out))
        return
    if act == "start":
        pj = read_json(p / "project.json") if (p / "project.json").exists() else {}
        d = ft.start(p, a.source or pj.get("source_dir", "?"), a.duration or pj.get("target_duration_s"),
                     a.aspect or pj.get("aspect_ratio"), a.activity, a.music, a.note, a.tester)
        print(_t("cli.fieldtest.started", path=ft.path(p), started=d["started"]))
        return
    if not ft.exists(p):
        raise SystemExit(_t("cli.fieldtest.missing", path=p))
    if act == "intervention":
        print(ft.add_intervention(p, a.text, a.kind, a.phase or "", a.by))
    elif act == "gap":
        print(ft.add_gap(p, a.text, a.skill or "", a.workaround or "", a.category))
    elif act == "finding":
        print(ft.add_finding(p, a.text, a.category, a.scope, a.key or "", a.evidence or "", a.proposal or ""))
    elif act == "skill":
        print(ft.add_skill(p, a.name, a.how or ""))
    elif act == "rate":
        print(ft.rate(p, a.by, a.note or "", a.output, a.overall, a.independent, **{k: getattr(a, k) for k in ft.AXES}))
    elif act == "output":
        print(ft.add_output(p, a.label, a.aspect, a.timeline, a.video))
    elif act == "truth":
        print(ft.set_truth(p, a.activity, a.media_errors, a.note or ""))
    elif act == "final":
        d = ft.set_final(p, a.timeline, a.video, a.finish)
        print("final:", ft.load(p)["final"], _t("cli.fieldtest.finished") if a.finish else "")
        for w in d.get("_warnings", []):
            print(_t("cli.fieldtest.final_warning", warning=w))
    elif act == "report":
        print("->", ft.report(p, not a.no_review))


def _fieldtest_parser(sub) -> None:
    from . import fieldtest as ft
    s = sub.add_parser("fieldtest", help=_t("cli.help.fieldtest"))
    fs = s.add_subparsers(dest="action", required=True)
    x = fs.add_parser("start")
    x.add_argument("project")
    for o in ("--source", "--aspect", "--activity", "--music", "--note", "--tester"):
        x.add_argument(o)
    x.add_argument("--duration", type=duration_arg)
    x = fs.add_parser("intervention", help=_t("cli.help.fieldtest.intervention"))
    x.add_argument("project")
    x.add_argument("text")
    x.add_argument("--kind", choices=list(ft.INTERVENTIONS), default="necessary")
    x.add_argument("--phase")
    x.add_argument("--by", default="user")
    x = fs.add_parser("gap", help=_t("cli.help.fieldtest.gap"))
    x.add_argument("project")
    x.add_argument("text")
    x.add_argument("--skill")
    x.add_argument("--workaround")
    x.add_argument("--category", choices=list(ft.CATEGORIES), default="skill_gap")
    x = fs.add_parser("finding", help=_t("cli.help.fieldtest.finding"))
    x.add_argument("project")
    x.add_argument("text")
    x.add_argument("--category", choices=list(ft.CATEGORIES), required=True)
    x.add_argument("--scope", choices=list(ft.SCOPES), default="film")
    x.add_argument("--key", help=_t("cli.help.fieldtest.finding.key"))
    x.add_argument("--evidence")
    x.add_argument("--proposal")
    x = fs.add_parser("skill", help=_t("cli.help.fieldtest.skill"))
    x.add_argument("project")
    x.add_argument("name")
    x.add_argument("--how")
    x = fs.add_parser("rate", help=_t("cli.help.fieldtest.rate"))
    x.add_argument("project")
    x.add_argument("--by", choices=["agent", "user"], required=True)
    for k in ft.AXES:
        x.add_argument("--" + k.replace("_", "-"), dest=k, type=float)
    x.add_argument("--overall", type=float, help=_t("cli.help.fieldtest.rate.overall"))
    x.add_argument("--output", help=_t("cli.help.fieldtest.rate.output"))
    x.add_argument("--independent", action="store_true", help=_t("cli.help.fieldtest.rate.independent"))
    x.add_argument("--note")
    x = fs.add_parser("output", help=_t("cli.help.fieldtest.output"))
    x.add_argument("project")
    x.add_argument("label")
    x.add_argument("--aspect")
    x.add_argument("--timeline")
    x.add_argument("--video")
    x = fs.add_parser("truth", help=_t("cli.help.fieldtest.truth"))
    x.add_argument("project")
    x.add_argument("--activity")
    x.add_argument("--media-errors", type=int)
    x.add_argument("--note")
    x = fs.add_parser("final", help=_t("cli.help.fieldtest.final"))
    x.add_argument("project")
    x.add_argument("--timeline")
    x.add_argument("--video")
    x.add_argument("--finish", action="store_true")
    x = fs.add_parser("report")
    x.add_argument("project")
    x.add_argument("--no-review", action="store_true")
    x = fs.add_parser("index", help=_t("cli.help.fieldtest.index"))
    x.add_argument("--projects", help=_t("cli.help.fieldtest.index.projects"))
    x.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "reports" / "field_tests_index.md"))
    s.set_defaults(f=cmd_fieldtest)


def cmd_frames(a) -> None:
    from .frames import dense_sheet
    res = dense_sheet(Path(a.video), a.interval, a.start, a.end, a.cols, a.rows, a.width, Path(a.out) if a.out else None)
    print(_t("cli.frames.done", frames=res["frames"], interval=res["interval"], start=res["start"], end=res["end"],
             w=res["tile"][0], h=res["tile"][1], pages=len(res["pages"])))
    for pth in res["pages"]:
        print(f"  -> {pth}")


def _dense_for(p: Path, timeline: str | None, video: Path) -> list[dict]:
    from .review import review_timeline
    tlp = Path(timeline) if timeline else p / "timeline.json"
    if not tlp.is_absolute() and not tlp.exists():
        tlp = p / tlp
    if not tlp.exists():
        return []
    return review_timeline(p, tlp, None, write=False)["dense_checks"]


def cmd_visual_check(a) -> None:
    """0.3.1 C: record a real visual assessment of a render (or print the status with --status)."""
    from . import visual
    p = Path(a.project)
    video = Path(a.video)
    if not video.is_absolute() and not video.exists():
        video = p / video
    if a.verdict:
        try:
            rec = visual.record(p, video, _split(a.sheets), a.verdict, a.observations or "", a.fixes or "",
                                _split(a.dense), a.by)
        except ValueError as e:
            raise SystemExit(_t("cli.visual_check.rejected", error=e))
        print(_t("cli.visual_check.recorded", verdict=rec["verdict"], sheets=len(rec["sheets"]),
                 dense=len(rec["dense"])))
    dense = _dense_for(p, a.timeline, video)
    vs = visual.status(p, video, dense)
    tech = None
    q = p / "qa" / f"qa_{video.stem}.json"
    if q.exists():
        tech = read_json(q).get("status_technical")
    from .review import review_timeline
    tlp = Path(a.timeline) if a.timeline else p / "timeline.json"
    if not tlp.is_absolute() and not tlp.exists():
        tlp = p / tlp
    verdict = review_timeline(p, tlp, None, write=False)["verdict"] if tlp.exists() else None
    label, reasons = visual.readiness(tech, verdict, vs)
    print(visual.format_status(vs, label, reasons))


def cmd_ready(a) -> None:
    """P5.1: the binding final gate of a delivered film - exit 0 READY / READY WITH KNOWN LIMITATIONS, exit 1 NOT READY.
    Writes qa/ready_<video>.json."""
    from . import visual
    from .i18n import lang
    p = Path(a.project).resolve()
    if a.video:
        video = Path(a.video)
        if not video.is_absolute() and not video.exists():
            video = p / video
    else:
        reps = sorted((p / "render").glob("render_final*.json")) if (p / "render").exists() else []
        if len(reps) > 1:
            raise SystemExit(_t("cli.ready.several_finals", files=", ".join(r.name for r in reps)))
        video = Path(read_json(reps[0])["output"]) if reps else p / "output" / "final.mp4"
    g = visual.final_gate(p, video, Path(a.timeline) if a.timeline else None, a.fallback_note)
    vs = g.pop("visual", None)
    g["lang"] = lang()
    dst = p / "qa" / f"ready_{video.stem}.json"
    write_json(dst, g)
    if vs:
        print(visual.format_status(vs))
    print(_t("cli.ready.result", label=g["label"], reasons="; ".join(g["reasons"]) or "–", path=dst))
    if g["label"] == "NOT READY":
        sys.exit(1)


def _split(txt: str | None) -> list[str]:
    return [x.strip() for x in (txt or "").split(",") if x.strip()]


def _project_of_video(video: str) -> str | None:
    v = Path(video).resolve()
    if v.parent.name == "output" and (v.parent.parent / "project.json").exists():
        return str(v.parent.parent)
    return None


def _run_recorded(a, argv) -> None:
    """Run a command; on a project with an active field test, log its wall time and result."""
    import time
    from . import fieldtest as ft
    proj = getattr(a, "project", None)
    if a.cmd == "fieldtest" or not proj or not ft.exists(Path(proj)):
        a.f(a)
        if a.cmd == "prepare" and proj and ft.exists(Path(proj)):  # the test was created by this very command
            ft.record_command(Path(proj), a.cmd, argv, _T0[0], time.time(), True)
        return
    t0 = time.time()
    try:
        a.f(a)
    except BaseException as e:  # noqa: BLE001 - record, then re-raise
        ft.record_command(Path(proj), a.cmd, argv, t0, time.time(), False, f"{type(e).__name__}: {e}")
        raise
    ft.record_command(Path(proj), a.cmd, argv, t0, time.time(), True)


_T0 = [0.0]


def input_error_text(e) -> str:
    """P4.1: `INPUT ERROR [input.path_missing]: <message>` - the id in brackets is the same in every language."""
    return f"{_t('input.prefix')} [{e.id or 'input.invalid'}]: {e}"


def _record_rejected(a, argv, err) -> None:
    """A rejected input on an EXISTING project with an active field test is still a fact of the test (the record
    exists already, nothing new is created). Anything else leaves no trace."""
    from . import fieldtest as ft
    proj = getattr(a, "project", None)
    if a.cmd != "fieldtest" and proj and Path(proj).is_dir() and ft.exists(Path(proj)):
        import time
        ft.record_command(Path(proj), a.cmd, argv, time.time(), time.time(), False,
                          f"InputError [{getattr(err, 'id', None) or 'input.invalid'}]: {err}")


ANGLE_OPTS = ("--start", "--target", "--views", "--yaw", "--pitch", "--ref", "--ring-pitch")
_NEG_VALUE = re.compile(r"^-\d")


def join_negative_values(argv: list[str]) -> list[str]:
    """argparse takes "-125,33,118" for an option -> glue it to its option ("--start=-125,33,118").

    Both spellings then work: `--start -125,33,118` and `--start="-125,33,118"`."""
    out, i = [], 0
    while i < len(argv):
        tok = argv[i]
        if tok in ANGLE_OPTS and i + 1 < len(argv) and _NEG_VALUE.match(argv[i + 1]):
            out.append(f"{tok}={argv[i + 1]}")
            i += 2
            continue
        out.append(tok)
        i += 1
    return out


def _take_lang(args: list[str]) -> tuple[str | None, list[str]]:
    """P4.1: --lang en|cs may stand anywhere on the command line; it is taken out before argparse runs, so the
    help texts are already built in that language."""
    out, value, i = [], None, 0
    while i < len(args):
        tok = args[i]
        if tok == "--lang" and i + 1 < len(args):
            value, i = args[i + 1], i + 2
            continue
        if tok.startswith("--lang="):
            value, i = tok.split("=", 1)[1], i + 1
            continue
        out.append(tok)
        i += 1
    return value, out


def main(argv=None) -> None:
    from . import i18n
    lang_arg, argv = _take_lang(list(sys.argv[1:] if argv is None else argv))
    i18n.set_lang(lang_arg)
    i18n.lang()  # an invalid OAS_LANG / configured language stops here with a clear message
    ap = argparse.ArgumentParser(prog="studio", description=_t("cli.description"))
    ap.add_argument("--lang", choices=list(i18n.LANGS), help=_t("cli.opt.lang"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("init")
    s.add_argument("project")
    s.add_argument("--source", required=True)
    s.add_argument("--duration", type=duration_arg, default="auto",
                   help=_t("cli.help.init.duration"))
    s.add_argument("--aspect", choices=list(ASPECTS), default="16:9")
    s.add_argument("--fps", type=float, default=30.0)
    s.add_argument("--style", default="cinematic documentary")
    s.add_argument("--music", choices=["auto", "own", "recommend", "none"], default="auto")
    s.add_argument("--force", action="store_true")
    s.set_defaults(f=cmd_init)
    for name, f in (("ingest", cmd_ingest), ("validate", cmd_validate), ("verify-originals", cmd_verify)):
        s = sub.add_parser(name)
        s.add_argument("project")
        s.set_defaults(f=f)
        if name == "validate":
            s.add_argument("--annotations", action="store_true",
                           help=_t("cli.help.validate.annotations"))
    s = sub.add_parser("contact")
    s.add_argument("project")
    s.add_argument("--step", type=float, default=4.0)
    s.add_argument("--only", nargs="*")
    s.add_argument("--no-hw", action="store_true")
    s.set_defaults(f=cmd_contact)
    s = sub.add_parser("render")
    s.add_argument("project")
    s.add_argument("--profile", choices=["preview", "final"], default="preview")
    s.add_argument("--encoder", choices=["x264", "qsv"], default="x264")
    s.add_argument("--overwrite", action="store_true", help=_t("cli.help.render.overwrite"))
    s.set_defaults(f=cmd_render)
    s = sub.add_parser("qa")
    s.add_argument("project")
    s.add_argument("--profile", choices=["preview", "final"], default="preview")
    s.add_argument("--video")
    s.set_defaults(f=cmd_qa)
    s = sub.add_parser("beats", help=_t("cli.help.beats"))
    s.add_argument("audio")
    s.add_argument("--bpm", type=float)
    s.set_defaults(f=cmd_beats)
    s = sub.add_parser("build-timeline", help="analysis/shots.json -> timeline.json")
    s.add_argument("project")
    s.add_argument("--shots")
    s.add_argument("--aspect", choices=list(ASPECTS), help=_t("cli.help.build_timeline.aspect"))
    s.add_argument("--out", help=_t("cli.help.build_timeline.out"))
    s.set_defaults(f=cmd_build)
    s = sub.add_parser("stills", help=_t("cli.help.stills"))
    s.add_argument("project")
    s.add_argument("media_id")
    s.add_argument("t", type=float)
    s.add_argument("--views", help=_t("cli.help.stills.views"))
    s.add_argument("--ring", type=int, help=_t("cli.help.stills.ring"))
    s.add_argument("--ring-pitch", default="0", help=_t("cli.help.stills.ring_pitch"))
    s.add_argument("--hfov", type=float, default=100.0, help=_t("cli.help.stills.hfov"))
    s.add_argument("--ref", type=float, help=_t("cli.help.stills.ref"))
    s.add_argument("--aspect", choices=list(ASPECTS), help=_t("cli.help.stills.aspect"))
    s.add_argument("--sectors", action="store_true",
                   help=_t("cli.help.stills.sectors"))
    s.add_argument("--out")
    s.set_defaults(f=cmd_stills)
    s = sub.add_parser("classify", help=_t("cli.help.classify"))
    s.add_argument("project")
    s.add_argument("--force", action="store_true")
    s.set_defaults(f=cmd_classify)
    s = sub.add_parser("context", help=_t("cli.help.context"))
    s.add_argument("project")
    s.set_defaults(f=cmd_context)
    s = sub.add_parser("maps", help=_t("cli.help.maps"))
    s.add_argument("project")
    s.add_argument("--only", nargs="*")
    s.set_defaults(f=cmd_maps)
    s = sub.add_parser("pacing", help=_t("cli.help.pacing"))
    s.add_argument("project")
    s.add_argument("--duration", type=duration_arg, help=_t("cli.help.pacing.duration"))
    s.add_argument("--aspect", choices=list(ASPECTS))
    s.add_argument("--bpm", type=float)
    s.add_argument("--available", type=int, help=_t("cli.help.pacing.available"))
    s.add_argument("--save", action="store_true",
                   help=_t("cli.help.pacing.save"))
    s.add_argument("--reason", help=_t("cli.help.pacing.reason"))
    s.add_argument("--by", choices=["agent", "user"], default="agent",
                   help=_t("cli.help.pacing.by"))
    s.set_defaults(f=cmd_pacing)
    s = sub.add_parser("plan-camera", help=_t("cli.help.plan_camera"))
    s.add_argument("project")
    s.add_argument("--start", required=True,
                   help=_t("cli.help.plan_camera.start"))
    s.add_argument("--target", help=_t("cli.help.plan_camera.target"))
    s.add_argument("--reveal", action="store_true", help=_t("cli.help.plan_camera.reveal"))
    s.add_argument("--duration", type=float, required=True)
    s.add_argument("--available", type=float, help=_t("cli.help.plan_camera.available"))
    s.set_defaults(f=cmd_plan_camera)
    s = sub.add_parser("frames", help=_t("cli.help.frames"))
    s.add_argument("video")
    s.add_argument("--interval", type=float, default=1.0, help=_t("cli.help.frames.interval"))
    s.add_argument("--start", type=float, default=0.0, help=_t("cli.help.frames.start"))
    s.add_argument("--end", type=float, help=_t("cli.help.frames.end"))
    s.add_argument("--cols", type=int, default=8)
    s.add_argument("--rows", type=int, default=8, help=_t("cli.help.frames.rows"))
    s.add_argument("--width", type=int, default=320, help=_t("cli.help.frames.width"))
    s.add_argument("--out", help=_t("cli.help.frames.out"))
    s.set_defaults(f=cmd_frames)
    s = sub.add_parser("track-sheet", help=_t("cli.help.track_sheet"))
    s.add_argument("project")
    s.add_argument("media_id")
    s.add_argument("--times", required=True, help=_t("cli.help.track_sheet.times"))
    s.add_argument("--yaw", default="-180,180", help=_t("cli.help.track_sheet.yaw"))
    s.add_argument("--pitch", default="-60,60", help=_t("cli.help.track_sheet.pitch"))
    s.add_argument("--step", type=float, default=30.0, help=_t("cli.help.track_sheet.step"))
    s.add_argument("--width", type=int, default=960)
    s.add_argument("--out")
    s.set_defaults(f=cmd_track_sheet)
    s = sub.add_parser("tracks", help=_t("cli.help.tracks"))
    s.add_argument("project")
    s.add_argument("--add", help=_t("cli.help.tracks.add"))
    s.add_argument("--replace", help=_t("cli.help.tracks.replace"))
    s.add_argument("--remove", nargs="+", metavar="MEDIA_ID:ID",
                   help=_t("cli.help.tracks.remove"))
    s.add_argument("--reason", help=_t("cli.help.tracks.reason"))
    s.set_defaults(f=cmd_tracks)
    s = sub.add_parser("compare", help=_t("cli.help.compare"))
    s.add_argument("project")
    s.add_argument("--before", required=True)
    s.add_argument("--after", required=True)
    s.add_argument("--clips", required=True, help=_t("cli.help.compare.clips"))
    s.add_argument("--name", default="compare")
    s.add_argument("--labels", default=None)  # P4.1: none = labels in the CLI language (studio/compare.py)
    s.add_argument("--profile", choices=["preview", "final"], default="preview")
    s.set_defaults(f=cmd_compare)
    s = sub.add_parser("adapt-aspect", help=_t("cli.help.adapt_aspect"))
    s.add_argument("project")
    s.add_argument("--aspect", choices=list(ASPECTS), required=True)
    s.add_argument("--timeline")
    s.add_argument("--out")
    s.add_argument("--force", action="store_true")
    s.add_argument("--direct", action="store_true",
                   help=_t("cli.help.adapt_aspect.direct"))
    s.add_argument("--alternatives", help=_t("cli.help.adapt_aspect.alternatives"))
    s.set_defaults(f=cmd_adapt)
    s = sub.add_parser("review", help=_t("cli.help.review"))
    s.add_argument("project")
    s.add_argument("--timeline")
    s.add_argument("--video", help=_t("cli.help.review.video"))
    s.set_defaults(f=cmd_review)
    s = sub.add_parser("prepare", help=_t("cli.help.prepare"))
    s.add_argument("project")
    s.add_argument("--source", required=True)
    s.add_argument("--duration", type=duration_arg, default="auto",
                   help=_t("cli.help.prepare.duration"))
    s.add_argument("--aspect", choices=list(ASPECTS), default="16:9")
    s.add_argument("--activity", help=_t("cli.help.prepare.activity"))
    s.add_argument("--fps", type=float, default=30.0)
    s.add_argument("--style", default="cinematic documentary")
    s.add_argument("--music", choices=["auto", "own", "recommend", "none"], default="auto")
    s.add_argument("--force", action="store_true")
    s.add_argument("--step", type=float, default=4.0)
    s.add_argument("--no-contact", action="store_true")
    s.add_argument("--no-hw", action="store_true")
    s.add_argument("--fieldtest", action="store_true", help=_t("cli.help.prepare.fieldtest"))
    s.add_argument("--note", help=_t("cli.help.prepare.note"))
    s.set_defaults(f=cmd_prepare)
    s = sub.add_parser("visual-check", help=_t("cli.help.visual_check"))
    s.add_argument("project")
    s.add_argument("--video", required=True)
    s.add_argument("--timeline", help=_t("cli.help.visual_check.timeline"))
    s.add_argument("--sheets", help=_t("cli.help.visual_check.sheets"))
    s.add_argument("--dense", help=_t("cli.help.visual_check.dense"))
    s.add_argument("--verdict", choices=["ok", "issues", "accepted"], help=_t("cli.help.visual_check.verdict"))
    s.add_argument("--observations", help=_t("cli.help.visual_check.observations"))
    s.add_argument("--fixes", help=_t("cli.help.visual_check.fixes"))
    s.add_argument("--by", choices=["agent", "user"], default="agent")
    s.set_defaults(f=cmd_visual_check)
    s = sub.add_parser("ready", help=_t("cli.help.ready"))
    s.add_argument("project")
    s.add_argument("--video", help=_t("cli.help.ready.video"))
    s.add_argument("--timeline", help=_t("cli.help.visual_check.timeline"))
    s.add_argument("--fallback-note", help=_t("cli.help.ready.fallback_note"))
    s.set_defaults(f=cmd_ready)
    _fieldtest_parser(sub)
    s = sub.add_parser("config", help=_t("cli.help.config"))
    cs = s.add_subparsers(dest="action", required=True)
    cs.add_parser("show")
    x = cs.add_parser("init", help=_t("cli.help.config.init"))
    x.add_argument("--file", help=_t("cli.help.config.init.file"))
    x.add_argument("--projects-dir")
    x.add_argument("--font-file")
    x.add_argument("--ffmpeg")
    x.add_argument("--ffprobe")
    x.add_argument("--hwaccel", choices=["qsv", "none"])
    x.add_argument("--profile-dir", help=_t("cli.help.config.init.profile_dir"))
    s.set_defaults(f=cmd_config)
    s = sub.add_parser("profile", help=_t("cli.help.profile"))
    ps = s.add_subparsers(dest="action", required=True)
    for act in ("show", "check"):
        x = ps.add_parser(act)
        x.add_argument("--profile", help=_t("cli.help.profile.profile"))
        if act == "show":
            x.add_argument("--json", action="store_true")
    x = ps.add_parser("init", help=_t("cli.help.profile.init"))
    x.add_argument("target", help=_t("cli.help.profile.init.target"))
    s.set_defaults(f=cmd_profile)
    s = sub.add_parser("doctor", help=_t("cli.help.doctor"))
    s.add_argument("--out", help=_t("cli.help.doctor.out"))
    s.add_argument("--no-report", action="store_true")
    s.add_argument("--no-qsv-test", action="store_true", help=_t("cli.help.doctor.no_qsv_test"))
    s.add_argument("--json", action="store_true")
    s.set_defaults(f=cmd_doctor)
    for name in ("render", "qa", "validate"):
        sub.choices[name].add_argument("--timeline", help=_t("cli.help.common.timeline"))
    import time
    _T0[0] = time.time()
    raw = list(argv)
    a = ap.parse_args(join_negative_values(list(argv)))
    from .inputs import InputError, check
    try:  # 0.3.3 B: invalid paths / ids stop here, before any folder, log or file is created
        check(a)
    except InputError as e:
        print(input_error_text(e), file=sys.stderr)
        _record_rejected(a, raw, e)
        sys.exit(2)
    if a.cmd == "frames":  # 0.3.1: a frames run on a project's output is recorded in its field test
        a.project = _project_of_video(a.video)
    try:
        _run_recorded(a, raw)
    except AnnotationError as e:  # 0.3.2: invalid annotations stop the command with a readable report
        print(str(e), file=sys.stderr)
        sys.exit(2)
    except InputError as e:  # checks that need the command's own context (e.g. tracks --remove of an unknown id)
        print(input_error_text(e), file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
