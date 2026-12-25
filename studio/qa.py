"""video-quality-control: technical checks that are actually executed + frame sheet for visual review.

Visual / listening review is NOT done here; qa.json records it as not performed until a human or an
agent with real image access fills it in."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .common import font_file, Logger, ff_escape, now_iso, run, tool, write_json
from .i18n import ids, lang, record, with_id
from .i18n import m as _m
from .i18n import t as _t
from .ingest import verify_originals


def ffprobe_json(path: Path) -> dict:
    r = run([tool("ffprobe"), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)])
    return json.loads(r.stdout)


def check(checks: list, name: str, ok: bool, evidence, severity: str = "P1") -> None:
    checks.append(with_id({"name": name, "status": "pass" if ok else "fail"}, "evidence", evidence)
                  | {"severity": None if ok else severity})


def qa(project_dir: Path, video: Path, log: Logger, sheet_step_s: float = 2.0, timeline_path: Path | None = None) -> dict:
    project_dir, video = Path(project_dir), Path(video)
    # 0.3.2 C: the timeline of THIS render (immutable snapshot of its manifest), never just the current timeline.json
    from .renders import find_render, link, snapshot_timeline, timeline_matches
    man = find_render(project_dir, video)
    checks: list = []
    limitations: list = []
    if timeline_path is None and man:
        tl_file, tl_source = snapshot_timeline(man), _m("qa.tl_source_snapshot", render_id=man["render_id"])
    elif timeline_path is None:
        tl_file = project_dir / "timeline.json"
        tl_source = _m("qa.tl_source_project")
        limitations.append(_m("qa.no_manifest_project_timeline"))
    else:
        tl_file, tl_source = Path(timeline_path), _m("qa.tl_source_given")
        if man:
            same = timeline_matches(man, tl_file)
            check(checks, "timeline_matches_render", same,
                  {"render_id": man["render_id"], "snapshot": man["timeline"]["snapshot"], "timeline": str(tl_file)})
        else:
            limitations.append(_m("qa.no_manifest_given_timeline"))
    tl = json.loads(Path(tl_file).read_text(encoding="utf-8"))
    media = json.loads((project_dir / "media.json").read_text(encoding="utf-8"))
    info = ffprobe_json(video)
    vs = next(s for s in info["streams"] if s["codec_type"] == "video")
    aus = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    dur = float(info["format"]["duration"])
    is_preview = man["params"]["profile"] == "preview" if man else "preview" in video.name
    exp_w, exp_h = (tl["width"] // 2, tl["height"] // 2) if is_preview else (tl["width"], tl["height"])
    check(checks, "dimensions", (vs["width"], vs["height"]) == (exp_w, exp_h), [vs["width"], vs["height"]])
    check(checks, "video_codec_h264", vs["codec_name"] == "h264", vs["codec_name"])
    check(checks, "audio_aac_48k_stereo", bool(aus) and aus["codec_name"] == "aac" and aus["sample_rate"] == "48000"
          and aus["channels"] == 2, aus and [aus["codec_name"], aus["sample_rate"], aus["channels"]])
    a, b = vs["r_frame_rate"].split("/")
    fps = float(a) / float(b)
    check(checks, "fps", abs(fps - float(tl["fps"])) < 0.01, fps)
    nb = int(vs.get("nb_frames", 0))
    exp_frames = sum(round(float(c.get("duration_s") or (c["source_out_s"] - c["source_in_s"])) * fps)
                     for c in tl["clips"])
    check(checks, "frame_count", abs(nb - exp_frames) <= len(tl["clips"]), {"file": nb, "expected": exp_frames}, "P2")
    adur = float(aus.get("duration", 0)) if aus else 0.0
    vdur = float(vs.get("duration", 0))
    check(checks, "av_duration_match", abs(adur - vdur) <= 0.05, {"video": vdur, "audio": adur})
    target = float(tl.get("duration_s", 0))
    check(checks, "duration_vs_timeline", abs(dur - target) <= 1.0, {"file": dur, "timeline": target})
    proj = json.loads((project_dir / "project.json").read_text(encoding="utf-8"))
    tgt = proj.get("target_duration_s")
    if tgt:
        check(checks, "duration_vs_target", abs(dur - tgt) <= 1.0, {"file": dur, "target": tgt}, "P2")
    log.write(_t("qa.log_full_decode"))
    r = run([tool("ffmpeg"), "-v", "error", "-i", str(video), "-f", "null", "-"], check=False)
    errs = [ln for ln in r.stderr.splitlines() if ln.strip()]
    check(checks, "full_decode", r.returncode == 0 and not errs, errs[:10] or _m("qa.no_errors"))
    log.write(_t("qa.log_loudness_black"))
    r = run([tool("ffmpeg"), "-hide_banner", "-nostats", "-i", str(video), "-filter_complex",
             "[0:a]ebur128=peak=true[a];[0:v]blackdetect=d=0.3:pix_th=0.08[v]", "-map", "[a]", "-map", "[v]",
             "-f", "null", "-"], check=False)
    summ = r.stderr[r.stderr.find("Summary:"):]  # first summary = audio (a 2nd, empty one may follow)
    mi = re.search(r"I:\s+(-?[\d.]+) LUFS", summ)
    mp = re.search(r"Peak:\s+(-?[\d.]+|-inf) dBFS", summ)
    li = float(mi.group(1)) if mi else None
    tp = float(mp.group(1)) if mp and mp.group(1) != "-inf" else None
    # P5.1: the requested audio mode of the timeline. A deliberately silent film (audio_mode "silent") must be digital
    # silence and is not judged by the loudness targets; an unrequested silent mix is a P1 finding (NOT READY).
    silent = bool(aus) and mp is not None and mp.group(1) == "-inf"
    if tl.get("audio_mode", "normal") == "silent":
        check(checks, "audio_silent_as_requested", silent, {"audio_mode": "silent", "integrated": li,
                                                            "true_peak": mp.group(1) if mp else None})
    else:
        check(checks, "loudness_integrated_-16_-14", li is not None and -16.5 <= li <= -13.5, li, "P2")
        check(checks, "true_peak_max_-1", tp is not None and tp <= -1.0, tp, "P2")
        if silent:
            check(checks, "no_unrequested_silence", False, {"audio_mode": tl.get("audio_mode", "normal"),
                                                            "true_peak": "-inf"})
    blacks = [(float(x), float(y)) for x, y in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", r.stderr)]
    unplanned = [bl for bl in blacks if bl[0] > 1.0 and bl[1] < dur - 1.2]
    check(checks, "no_unplanned_black", not unplanned, blacks or _m("qa.none"), "P2")
    orig = verify_originals(media, log)
    check(checks, "originals_unchanged", all(o["ok"] for o in orig), f"{sum(o['ok'] for o in orig)}/{len(orig)}", "P0")

    sheet = project_dir / "qa" / f"{video.stem}_frames.jpg"
    sheet.parent.mkdir(parents=True, exist_ok=True)
    n = max(1, int(dur // sheet_step_s))
    cols = 6
    rows = (n + cols - 1) // cols
    font = ff_escape(font_file())
    run([tool("ffmpeg"), "-v", "error", "-y", "-i", str(video), "-vf",
         f"fps=1/{sheet_step_s},scale=320:-2,drawtext=fontfile='{font}':text='%{{eif\\:t\\:d}}s':"
         f"x=4:y=4:fontsize=16:fontcolor=yellow:box=1:boxcolor=black@0.6,tile={cols}x{rows}",
         "-frames:v", "1", "-q:v", "3", str(sheet)], log, quiet=True)
    from .frames import write_sidecar
    write_sidecar(sheet, video, 0.0, dur, float(sheet_step_s), "overview")

    fails = [c for c in checks if c["status"] == "fail"]
    sev = {c["severity"] for c in fails}
    status = "NOT READY" if sev & {"P0", "P1"} else ("READY WITH KNOWN LIMITATIONS" if fails else "TECH PASS")
    not_performed = [_m("qa.not_performed_visual"), _m("qa.not_performed_listening")]
    result = {
        "created": now_iso(), "video": str(video), "status_technical": status, "checks": checks,
        "frame_sheet": str(sheet), "render_id": man["render_id"] if man else None,
        "timeline": str(Path(tl_file).resolve()), "timeline_source": str(tl_source),
        # P4.1: texts in the CLI language + their language-independent identity
        "timeline_source_id": tl_source.id, "timeline_source_params": record(tl_source.id, **tl_source.params)["params"],
        "not_performed": not_performed, "not_performed_ids": ids(not_performed),
        "limitations": [str(x) for x in limitations], "limitations_ids": ids(limitations),
        "lang": lang(),
    }
    qa_file = project_dir / "qa" / f"qa_{video.stem}.json"
    write_json(qa_file, result)
    if man:
        link(project_dir, video, "qa", {"file": str(qa_file.resolve()), "status": status})
    log.write(_t("qa.log_result", status=status, failed=len(fails), total=len(checks)))
    return result
