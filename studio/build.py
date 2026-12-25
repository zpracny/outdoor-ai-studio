"""outdoor-storytelling helpers: shot list -> timeline.json (optionally beat-synced), comparison stills."""
from __future__ import annotations

import json
import math
from pathlib import Path

from .common import font_file, Logger, ff_escape, run, tool, vfov_from_hfov, write_json


def apply_aspect_overrides(sp: dict, aspect: str) -> dict:
    """Shot list of one aspect version (0.3.0): shots.json "aspects": {"9:16": {
         "override": {"<shot id>": {"beats": 5, "keyframes": [...], "src_in": 3.0, ...}},   # other length / view
         "replace": {"<shot id>": {<whole shot>}},                                       # another scene
         "skip": ["<shot id>"], "insert_after": {"<shot id>": [{<shot>}, ...]}}}
    A vertical film may select scenes differently; everything not mentioned stays as in the main cut."""
    import copy
    spec = (sp.get("aspects") or {}).get(aspect) or {}
    out = copy.deepcopy(sp)
    shots = []
    for s in sp["shots"]:
        sid = s["id"]
        if sid in spec.get("skip", []):
            continue
        if sid in spec.get("replace", {}):
            n = copy.deepcopy(spec["replace"][sid])
            n.setdefault("id", sid)
        else:
            n = copy.deepcopy(s)
            n.update(copy.deepcopy(spec.get("override", {}).get(sid, {})))
        shots.append(n)
        shots += copy.deepcopy(spec.get("insert_after", {}).get(sid, []))
    out["shots"] = shots
    if "accepted" in spec:  # 0.3.1: conscious acceptances belong to one version (shot ids / findings differ)
        out["accepted"] = copy.deepcopy(spec["accepted"])
    return out


def build_timeline(project_dir: Path, shots_path: Path, aspect: str | None = None, out: Path | None = None) -> dict:
    """shots.json:
    {"fps": 30, "width": 1920, "height": 1080, "bpm": 126 | null, "phase_s": 0.01,
     "music": {"path": "music/x.mp3", "start_beat": 64, "gain_db": 0, "fade_in_s": 0.3, "fade_out_s": 2.5} | null,
     "orig_gain_db": -14,
     "shots": [{"id", "kind": "360|flat|photo", "media_id", "src_in" (video), "beats" | "duration_s",
                "view_class", "keyframes" (360) | "fit"/"zoom" (photo), "note"}]}
    With bpm, every shot lasts a whole number of beats and cut points are rounded to frames on the
    cumulative beat grid (no drift); the music starts on beat `start_beat`.
    0.3.1: the project path is resolved first - `build-timeline .` used to write a relative music path that the
    renderer (running ffmpeg inside render/segments_*) could not find (field test T03)."""
    project_dir = Path(project_dir).resolve()
    sp = json.loads(Path(shots_path).read_text(encoding="utf-8"))
    if aspect:
        from .profiles import aspect_profile
        sp = apply_aspect_overrides(sp, aspect)
        sp["width"], sp["height"] = aspect_profile(aspect)["max_size"]
    fps = sp.get("fps", 30)
    beat = 60.0 / sp["bpm"] if sp.get("bpm") else None
    clips, pos = [], 0.0  # pos = cumulative time in seconds (unrounded)
    for s in sp["shots"]:
        if beat and "beats" in s:
            length = s["beats"] * beat
        else:
            length = float(s["duration_s"])
        t0 = round(pos * fps) / fps
        pos += length
        t1 = round(pos * fps) / fps
        d = round(t1 - t0, 6)
        c = {"id": s["id"], "kind": s["kind"], "media_id": s["media_id"], "timeline_start_s": round(t0, 6),
             "view_class": s.get("view_class", "unknown"), "transition_in": s.get("transition_in", "cut"),
             "note": s.get("note", "")}
        if "beats" in s:
            c["beats"] = s["beats"]
        if s.get("grade"):
            c["grade"] = s["grade"]
        for k in ("bg", "crop_x", "crop_y", "pan_x", "pan_y", "zoom_base", "exceptional", "motifs"):
            if k in s:
                c[k] = s[k]
        if s["kind"] == "photo":
            c["duration_s"] = d
            c["fit"], c["zoom"] = s.get("fit", "blur"), s.get("zoom", 0.04)
        else:
            if s["kind"] == "flat" and "fit" in s:  # P5: the fit was set INSTEAD of the source times (invalid clip)
                c["fit"] = s["fit"]
            c["source_in_s"] = s["src_in"]
            c["source_out_s"] = round(s["src_in"] + d, 6)
            c["audio_gain_db"] = s.get("audio_gain_db", sp.get("orig_gain_db", -6.0))
            if s["kind"] == "360":
                c["camera_keyframes"] = s["keyframes"]
        clips.append(c)
    total = round(round(pos * fps) / fps, 6)
    tl = {"schema_version": "0.1", "project_id": project_dir.name, "fps": fps, "width": sp.get("width", 1920),
          "height": sp.get("height", 1080), "duration_s": total, "clips": clips, "audio_tracks": [],
          "notes": sp.get("notes", [])}
    if sp.get("audio_mode"):  # P5.1: "silent" = a deliberately silent film (validated by validate)
        tl["audio_mode"] = sp["audio_mode"]
    if sp.get("accepted"):  # 0.3.1 D: [{code, clips, reason, alternatives, kind}] - validated by review
        tl["accepted"] = sp["accepted"]
    mu = sp.get("music")
    if mu:
        mpath = Path(mu["path"])
        if not mpath.is_absolute():
            mpath = project_dir / mpath
        src_in = mu.get("source_in_s")
        if src_in is None:
            src_in = sp.get("phase_s", 0.0) + mu.get("start_beat", 0) * (beat or 0)
        tl["audio_tracks"].append({"path": str(mpath), "start_s": 0, "source_in_s": round(src_in, 4),
                                   "duration_s": total, "gain_db": mu.get("gain_db", 0),
                                   "fade_in_s": mu.get("fade_in_s", 0.3), "fade_out_s": mu.get("fade_out_s", 2.5)})
    if aspect:
        tl["aspect_ratio"] = aspect
        if out is None:
            from .render import next_free_output
            out = next_free_output(project_dir / f"timeline_{aspect.replace(':', 'x')}.json")
    dst = Path(out) if out else project_dir / "timeline.json"
    write_json(dst, tl)
    tl["_written"] = str(dst)
    return tl


def stills_grid(project_dir: Path, media_id: str, t: float, rows: list[list[tuple]], out: Path,
                aspect: str = "16:9", log: Logger | None = None) -> Path:
    """0.3.1 B (`stills --ring`): one frame of a 360 clip in rows of views (yaw, pitch, hfov, label), each tile in
    the TARGET aspect ratio, so alternatives are judged in the framing the film will have."""
    media = json.loads((Path(project_dir) / "media.json").read_text(encoding="utf-8"))
    m = next(x for x in media["media"] if x["id"] == media_id)
    src = Path(media["source_dir"]) / m["path"]
    tw, th = {"16:9": (480, 270), "9:16": (270, 480), "1:1": (360, 360)}[aspect]
    font = ff_escape(font_file())
    n = sum(len(r) for r in rows)
    fc = "[0:v]scale=3840:1920," + f"split={n}" + "".join(f"[a{i}]" for i in range(n))
    i = 0
    row_labels = []
    for r, row in enumerate(rows):
        for (yaw, pitch, hfov, lab) in row:
            txt = ff_escape(f"{lab} y{yaw:g} p{pitch:g} f{hfov:g}")
            fc += (f";[a{i}]v360=e:flat:yaw={yaw}:pitch={pitch}:h_fov={hfov}:v_fov={vfov_from_hfov(hfov, tw, th):.2f}:"
                   f"w={tw}:h={th},drawtext=fontfile='{font}':text='{txt}':x=4:y=4:fontsize=14:fontcolor=yellow:"
                   f"box=1:boxcolor=black@0.6[v{i}]")
            i += 1
        k0 = i - len(row)
        fc += ";" + "".join(f"[v{k}]" for k in range(k0, i)) + (f"hstack=inputs={len(row)}" if len(row) > 1 else "null") + f"[r{r}]"
        row_labels.append(f"[r{r}]")
    fc += ";" + "".join(row_labels) + (f"vstack=inputs={len(rows)}" if len(rows) > 1 else "null")
    out.parent.mkdir(parents=True, exist_ok=True)
    run([tool("ffmpeg"), "-v", "error", "-y", "-ss", str(t), "-i", str(src), "-frames:v", "1",
         "-filter_complex", fc, str(out)], log, quiet=True)
    return out


def stills(project_dir: Path, media_id: str, t: float, views: list[tuple[float, float, float]],
           out: Path, log: Logger | None = None, tile_w: int = 480) -> Path:
    """One frame of a 360 clip rendered in several (yaw, pitch, hfov) views side by side, labelled."""
    media = json.loads((Path(project_dir) / "media.json").read_text(encoding="utf-8"))
    m = next(x for x in media["media"] if x["id"] == media_id)
    src = Path(media["source_dir"]) / m["path"]
    th = int(round(tile_w * 9 / 16 / 2)) * 2
    font = ff_escape(font_file())
    n = len(views)
    fc = "[0:v]scale=3840:1920," + f"split={n}" + "".join(f"[a{i}]" for i in range(n))
    for i, (yaw, pitch, hfov) in enumerate(views):
        fc += (f";[a{i}]v360=e:flat:yaw={yaw}:pitch={pitch}:h_fov={hfov}:v_fov={vfov_from_hfov(hfov, tile_w, th):.2f}:"
               f"w={tile_w}:h={th},drawtext=fontfile='{font}':text='{ff_escape(media_id[-12:])} t{t} y{yaw} p{pitch} f{hfov}':"
               f"x=4:y=4:fontsize=16:fontcolor=yellow:box=1:boxcolor=black@0.6[v{i}]")
    fc += ";" + "".join(f"[v{i}]" for i in range(n)) + (f"hstack=inputs={n}" if n > 1 else "null")
    out.parent.mkdir(parents=True, exist_ok=True)
    run([tool("ffmpeg"), "-v", "error", "-y", "-ss", str(t), "-i", str(src), "-frames:v", "1",
         "-filter_complex", fc, str(out)], log, quiet=True)
    return out
