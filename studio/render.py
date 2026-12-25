"""video-editing: render preview / final strictly from timeline.json, from the ORIGINAL files.

Each clip -> cached segment (H.264/AAC, identical params) -> concat (stream copy) -> audio mix +
two-pass loudnorm -> output. Preview and final share the same plan; only size/quality differ."""
from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

from .common import RENDER_VERSION, TOOL_VERSION, Logger, now_iso, run, tool, vfov_from_hfov, write_json
from .i18n import t as _t
from .profiles import aspect_of
from .timeline import camera_at, clip_duration, validate

PROFILES = {
    # name: (scale of target size, x264 preset, crf)
    "preview": (0.5, "veryfast", 26),
    "final": (1.0, "medium", 18),
}
LOUDNESS_I, LOUDNESS_TP, LOUDNESS_LRA = -15.0, -1.5, 11.0
COLOR = ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv"]
TO_TV = "scale=out_range=tv:out_color_matrix=bt709:flags=lanczos,format=yuv420p"


def grade_filter(c: dict) -> list[str]:
    """Per-clip natural color correction (color-grading skill) -> [eq=...] or []."""
    g = c.get("grade") or {}
    if not g:
        return []
    return ["eq=" + ":".join(f"{k}={float(g[k]):.4f}" for k in ("brightness", "contrast", "saturation", "gamma")
                             if k in g)]


def background(bg: str, W: int, H: int) -> str:
    """Filter chain turning a frame into a calm full-frame background (no content cropped from the foreground).
    blur = soft blurred copy (default), blur_dark = stronger blur + darker/desaturated (decent, less distracting),
    neutral = solid dark grey, black = letterbox."""
    if bg in ("neutral", "black"):
        col = "0x1e1e1e" if bg == "neutral" else "black"
        return f"scale={W}:{H},drawbox=x=0:y=0:w=iw:h=ih:color={col}:t=fill"
    div, sigma, br, sat = (16, 6, -0.18, 0.55) if bg == "blur_dark" else (8, 4, -0.06, 0.8)
    return (f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
            f"scale={_even(W / div)}:{_even(H / div)},gblur=sigma={sigma},scale={W}:{H}:flags=bicubic,"
            f"eq=brightness={br}:saturation={sat}")


def _even(x: float) -> int:
    return max(2, int(round(x / 2.0)) * 2)


def camera_cmd_file(kfs: list[dict], dur: float, fps: float, w: int, h: int, path: Path) -> None:
    """sendcmd script with per-frame interpolated v360 parameters (smooth animation).

    FFmpeg's v360 ACCUMULATES yaw/pitch/roll commands (quaternion) unless reset_rot=1 is set on the
    filter -> the filter is always created with reset_rot=1 and values here are absolute.
    Every command triggers a full remap rebuild, so only parameters that changed are sent."""
    lines = []
    prev: dict = {}
    n = int(math.ceil(dur * fps)) + 2
    for i in range(n):
        t = i / fps
        c = camera_at(kfs, t)
        vals = {"yaw": c["yaw"], "pitch": c["pitch"], "roll": c["roll"], "h_fov": c["hfov"],
                "v_fov": vfov_from_hfov(c["hfov"], w, h)}
        changed = [k for k, v in vals.items() if k not in prev or abs(v - prev[k]) > 1e-3]
        if changed:
            lines.append(f"{t:.4f} " + ", ".join(f"v360 {k} {vals[k]:.3f}" for k in changed) + ";")
            prev.update({k: vals[k] for k in changed})
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _is_static(kfs: list[dict]) -> bool:
    k0 = kfs[0]
    return all(all(abs(k.get(x, d) - k0.get(x, d)) < 1e-6 for x, d in
                   (("yaw", 0), ("pitch", 0), ("roll", 0), ("hfov", 90))) for k in kfs)


def _photo_dims(m: dict) -> tuple[int, int]:
    w, h = m["dimensions"]
    if m.get("exif_orientation") in (5, 6, 7, 8) and not m.get("autorotated", True):
        w, h = h, w
    return w, h


def segment_args(c: dict, m: dict, src: Path, W: int, H: int, fps: float, prof: str, enc: str,
                 seg: Path, workdir: Path, first: bool, last: bool) -> list[str]:
    dur = clip_duration(c)
    _, preset, crf = PROFILES[prof]
    fade_v = []
    if c.get("transition_in") == "fade" or first:
        fade_v.append(f"fade=t=in:st=0:d={0.8 if first else 0.5}")
    if last or c.get("transition_out") == "fade":
        fade_v.append(f"fade=t=out:st={max(0.0, dur - 1.0):.3f}:d=1.0")
    args = [tool("ffmpeg"), "-v", "error", "-y"]
    if c["kind"] == "photo":
        iw, ih = _photo_dims(m)
        # pre-scale once (decoding + resampling 12 Mpx on every looped frame is slow)
        ps = min(1.0, 1.5 * max(W / iw, H / ih))
        pre = workdir / f"{seg.stem}_src.png"
        run([tool("ffmpeg"), "-v", "error", "-y", "-i", str(src), "-vf",
             f"scale={_even(iw * ps)}:{_even(ih * ps)}:flags=lanczos", "-frames:v", "1", str(pre)])
        args += ["-loop", "1", "-framerate", str(fps), "-t", f"{dur:.3f}", "-i", str(pre),
                 "-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
        fit = c.get("fit", "blur")
        z = float(c.get("zoom", 0.04))
        # fit inside W x H
        s = min(W / iw, H / ih)
        fw, fh = _even(iw * s), _even(ih * s)
        nfr = max(1, int(round(dur * fps)) - 1)

        zb = float(c.get("zoom_base", 0.0))
        px, py = float(c.get("pan_x", 0.0)), float(c.get("pan_y", 0.0))

        def smooth_zoom(w: int, h: int) -> str:
            # Sub-pixel Ken Burns: perspective (bicubic, evaluated per frame) on a 2x canvas, then downscale.
            # Integer-size scale/crop steps made photos visibly pulse (fixed in 0.1.5).
            # Optional pan (0.2.0): the window slides inside the zoom margin, so no border is ever revealed.
            sexpr = f"(1-1/(1+{zb}+{z}*in/{nfr}))/2"
            ox = f"({px}*{sexpr}*(2*in/{nfr}-1))"
            oy = f"({py}*{sexpr}*(2*in/{nfr}-1))"
            pts = {"x0": f"W*{sexpr}+W*{ox}", "y0": f"H*{sexpr}+H*{oy}", "x1": f"W-W*{sexpr}+W*{ox}",
                   "y1": f"H*{sexpr}+H*{oy}", "x2": f"W*{sexpr}+W*{ox}", "y2": f"H-H*{sexpr}+H*{oy}",
                   "x3": f"W-W*{sexpr}+W*{ox}", "y3": f"H-H*{sexpr}+H*{oy}"}
            persp = ":".join(f"{k}='{v}'" for k, v in pts.items())
            return (f"scale={w * 2}:{h * 2}:flags=lanczos,format=yuv444p,"
                    f"perspective={persp}:interpolation=cubic:eval=frame,scale={w}:{h}:flags=lanczos")

        kb = smooth_zoom(fw, fh)
        if fit == "cover" or (fw == W and fh == H):
            cs = max(W / iw, H / ih)
            cw, ch = _even(iw * cs), _even(ih * cs)
            cx = (cw - W) * float(c.get("crop_x", 0.5))
            cy = (ch - H) * float(c.get("crop_y", 0.5))
            vf = (f"[0:v]scale={cw}:{ch}:flags=lanczos,crop={W}:{H}:{int(round(cx))}:{int(round(cy))},"
                  f"{smooth_zoom(W, H)}[v0]")
        elif fit == "pad":
            vf = f"[0:v]{kb},pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=black[v0]"
        else:  # blur: whole photo on a calm background (blur / blur_dark / neutral), nothing cropped
            vf = (f"[0:v]split[a][b];[a]{background(c.get('bg', 'blur'), W, H)}[bg];[b]{kb}[fg];"
                  f"[bg][fg]overlay=(W-w)/2:(H-h)/2[v0]")
        chain = ",".join(["setsar=1"] + grade_filter(c) + fade_v + [TO_TV])
        vf += f";[v0]{chain}[v]"
        afilter = "[1:a]anull[a]"
    else:
        args += ["-ss", f"{c['source_in_s']:.3f}", "-t", f"{dur + 0.5:.3f}", "-i", str(src)]
        if c["kind"] == "360":
            kfs = c["camera_keyframes"]
            k0 = camera_at(kfs, 0)
            v360 = (f"v360=e:flat:yaw={k0['yaw']:.3f}:pitch={k0['pitch']:.3f}:roll={k0['roll']:.3f}:"
                    f"h_fov={k0['hfov']:.3f}:v_fov={vfov_from_hfov(k0['hfov'], W, H):.3f}:w={W}:h={H}:"
                    f"reset_rot=1:interp={'cubic' if prof == 'final' else 'linear'}")
            pre = ""
            if not _is_static(kfs):
                cmd = workdir / f"{seg.stem}.cmd"
                camera_cmd_file(kfs, dur, fps, W, H, cmd)
                pre = f"sendcmd=f={cmd.name},"
            vf = f"[0:v]{pre}{v360}"
        else:  # flat video / map animation: never stretched; maps are never cropped (validator)
            fit = c.get("fit", "pad")
            if fit == "cover":
                sw, sh = m["dimensions"]
                cs = max(W / sw, H / sh)
                cw, ch = _even(sw * cs), _even(sh * cs)
                vf = (f"[0:v]scale={cw}:{ch}:flags=lanczos,crop={W}:{H}:{int(round((cw - W) * float(c.get('crop_x', 0.5))))}:"
                      f"{int(round((ch - H) * float(c.get('crop_y', 0.5))))}")
            elif fit == "blur":
                vf = (f"[0:v]split[fa][fb];[fa]{background(c.get('bg', 'blur_dark'), W, H)}[fbg];"
                      f"[fb]scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos[ffg];"
                      f"[fbg][ffg]overlay=(W-w)/2:(H-h)/2")
            else:
                vf = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos,"
                      f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2")
        # setpts+tpad: after an accurate seek into 29.97 fps sources the first frame may start a few ms late,
        # which cost one frame at the end; pad by cloning the last frame, `-t` then trims exactly.
        vf += "," + ",".join(["setpts=PTS-STARTPTS", f"fps={fps}", "tpad=stop_mode=clone:stop=3", "setsar=1"]
                             + grade_filter(c) + fade_v + [TO_TV]) + "[v]"
        g = c.get("audio_gain_db", 0.0)
        if m.get("audio"):
            afilter = (f"[0:a]aresample=48000,aformat=channel_layouts=stereo,volume={g}dB,"
                       f"afade=t=in:d=0.08,afade=t=out:st={max(0.0, dur - 0.08):.3f}:d=0.08,apad[a]")
        else:
            args += ["-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
            afilter = "[1:a]anull[a]"
    if enc == "qsv":
        venc = ["-c:v", "h264_qsv", "-global_quality", str(crf + 2), "-preset", "medium"]
    else:
        venc = ["-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-profile:v", "high"]
    args += ["-filter_complex", vf + ";" + afilter, "-map", "[v]", "-map", "[a]", "-t", f"{dur:.3f}",
             *venc, "-g", str(int(round(fps * 2))), "-pix_fmt", "yuv420p", *COLOR,
             "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", seg.name]
    return args


def _seg_key(c: dict, m: dict, W: int, H: int, fps: float, prof: str, enc: str, first: bool, last: bool) -> str:
    blob = json.dumps({"c": c, "fp": m.get("fingerprint"), "W": W, "H": H, "fps": fps, "p": prof, "e": enc,
                       "first": first, "last": last, "v": RENDER_VERSION}, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:10]


def _loudnorm_measure(path: Path, log: Logger, af_prefix: str = "") -> dict:
    res = run([tool("ffmpeg"), "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af",
               f"{af_prefix}loudnorm=I={LOUDNESS_I}:TP={LOUDNESS_TP}:LRA={LOUDNESS_LRA}:print_format=json",
               "-f", "null", "-"], log)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", res.stderr, re.S)
    if not m:
        raise RuntimeError(_t("render.loudnorm_unreadable"))
    return json.loads(m.group(0))


def measured_silence(meas: dict) -> bool | None:
    """P5.1: True = the first loudnorm pass measured no loudness (EBU R128 integrated loudness -inf: every block below
    the absolute gate, e.g. digital silence); None = the values are invalid / unreadable; False = a normal signal.
    A second pass with measured_I=-inf failed with "Result too large" (found in the P5 agent tests)."""
    try:
        vals = [float(meas[k]) for k in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")]
    except (KeyError, TypeError, ValueError):
        return None
    if math.isinf(vals[0]) and vals[0] < 0:
        return True
    return None if not all(math.isfinite(v) for v in vals) else False


def next_free_output(out: Path) -> Path:
    """Never overwrite a delivered video: final.mp4 -> final_v2.mp4 -> final_v3.mp4 ..."""
    if not out.exists():
        return out
    n = 2
    while (out.with_name(f"{out.stem}_v{n}{out.suffix}")).exists():
        n += 1
    return out.with_name(f"{out.stem}_v{n}{out.suffix}")


def render(project_dir: Path, profile: str, log: Logger, encoder: str = "x264", out_name: str | None = None,
           overwrite: bool = False, timeline_path: Path | None = None) -> dict:
    # 0.3.1: absolute paths - ffmpeg runs with cwd=render/segments_*, so a relative project path ("render .")
    # broke the photo pre-scale (_src.png) and relative music paths (field test T03). Cache keys do not contain
    # paths, so existing segments stay valid.
    project_dir = Path(project_dir).resolve()
    project = json.loads((project_dir / "project.json").read_text(encoding="utf-8"))
    media = json.loads((project_dir / "media.json").read_text(encoding="utf-8"))
    tl_path = Path(timeline_path) if timeline_path else project_dir / "timeline.json"
    if not tl_path.is_absolute() and not tl_path.exists():
        tl_path = project_dir / tl_path
    tl_path = tl_path.resolve()
    tl = json.loads(tl_path.read_text(encoding="utf-8"))
    for a in tl.get("audio_tracks", []):
        if not Path(a["path"]).is_absolute():
            a["path"] = str((project_dir / a["path"]).resolve())
    errs = validate(tl, media)
    if errs:
        raise SystemExit(_t("render.timeline_invalid", errors="\n  ".join(errs)))
    by_id = {m["id"]: m for m in media["media"]}
    root = Path(media["source_dir"])
    scale = PROFILES[profile][0]
    W, H = _even(tl["width"] * scale), _even(tl["height"] * scale)
    fps = float(tl["fps"])
    asp = aspect_of(tl["width"], tl["height"])
    tag = "" if asp == "16:9" else "_" + asp.replace(":", "x")  # preview_9x16.mp4, segments_final_1x1 ...
    work = project_dir / "render" / f"segments_{profile}{tag}"
    work.mkdir(parents=True, exist_ok=True)
    seg_paths = []
    n = len(tl["clips"])
    for i, c in enumerate(tl["clips"]):
        m = by_id[c["media_id"]]
        first, last = i == 0, i == n - 1
        key = _seg_key(c, m, W, H, fps, profile, encoder, first, last)
        seg = work / f"seg_{i:03d}_{key}.mp4"
        if seg.exists() and seg.stat().st_size > 0:
            log.write(f"[{i + 1}/{n}] cache {seg.name}")
        else:
            log.write(f"[{i + 1}/{n}] render {c['id']} ({c['kind']}, {clip_duration(c):.2f}s)")
            tmp = seg.with_name("_tmp_" + seg.name)
            args = segment_args(c, m, root / m["path"], W, H, fps, profile, encoder, tmp, work, first, last)
            try:
                run(args, log, cwd=work)
            except RuntimeError:
                if encoder == "qsv":
                    log.write(_t("render.qsv_fallback"))
                    args = segment_args(c, m, root / m["path"], W, H, fps, profile, "x264", tmp, work, first, last)
                    run(args, log, cwd=work)
                else:
                    raise
            tmp.replace(seg)
        seg_paths.append(seg)
    lst = work / "concat.txt"
    lst.write_text("".join(f"file '{p.name}'\n" for p in seg_paths), encoding="utf-8")
    joined = work / "joined.mp4"
    run([tool("ffmpeg"), "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst.name, "-an", "-c", "copy",
         joined.name], log, cwd=work)
    total = sum(clip_duration(c) for c in tl["clips"])

    # audio: optional music beds + original sound, then two-pass loudnorm
    # P5.1: audio_mode "silent" = digital silence of the film's length (never an artificial sound); a mix measured as
    # silent or with invalid loudness values is muxed without loudnorm (technical QA then judges it).
    silent_requested = tl.get("audio_mode") == "silent"
    tracks = [] if silent_requested else tl.get("audio_tracks", [])
    # Original sound: every segment's AAC is padded to whole 1024-sample frames, so a stream-copy concat
    # drifts (~20 ms per segment). Decode each segment and trim it to the exact clip length instead.
    inputs = [str(p) for p in seg_paths]
    nseg = len(seg_paths)
    parts = [f"[{k}:a]atrim=0:{clip_duration(c):.6f},asetpts=PTS-STARTPTS[o{k}]" for k, c in enumerate(tl["clips"])]
    parts.append("".join(f"[o{k}]" for k in range(nseg)) + f"concat=n={nseg}:v=0:a=1[orig]")
    labels = ["[orig]"]
    for j, a in enumerate(tracks):
        inputs.append(a["path"])
        st = float(a.get("start_s", 0.0))
        d = float(a.get("duration_s", tl.get("duration_s", 0)))
        fi, fo = float(a.get("fade_in_s", 2.0)), float(a.get("fade_out_s", 3.0))
        parts.append(f"[{nseg + j}:a]aresample=48000,aformat=channel_layouts=stereo,"
                     f"atrim=start={a.get('source_in_s', 0)}:duration={d},asetpts=PTS-STARTPTS,"
                     f"volume={a.get('gain_db', 0)}dB,afade=t=in:d={fi},afade=t=out:st={max(0, d - fo)}:d={fo},"
                     f"adelay={int(st * 1000)}:all=1[m{j}]")
        labels.append(f"[m{j}]")
    mix = ";".join(parts) + ";" + "".join(labels) + (
        f"amix=inputs={len(labels)}:normalize=0:duration=first,atrim=0:{total:.6f}[mix]" if len(labels) > 1
        else f"atrim=0:{total:.6f}[mix]")
    premix = work / "premix.wav"
    args = [tool("ffmpeg"), "-v", "error", "-y"]
    for p in inputs:
        args += ["-i", p]
    if silent_requested:
        run([tool("ffmpeg"), "-v", "error", "-y", "-f", "lavfi", "-t", f"{total:.6f}", "-i", "anullsrc=r=48000:cl=stereo",
             "-c:a", "pcm_s24le", premix.name], log, cwd=work)
        meas, audio = None, {"mode": "silent", "loudnorm": "skipped_silent_mode"}
        log.write(_t("render.audio_silent_mode"))
    else:
        run(args + ["-filter_complex", mix, "-map", "[mix]", "-c:a", "pcm_s24le", premix.name], log, cwd=work)
        meas = _loudnorm_measure(premix, log)
        silence = measured_silence(meas)
        audio = {"mode": "normal", "loudnorm": "applied" if silence is False else
                 ("skipped_measured_silence" if silence else "skipped_invalid_measurement")}
        if silence is not False:
            log.write(_t("render.audio_silent_measured" if silence else "render.audio_loudness_invalid"))
    if audio["loudnorm"] == "applied":
        ln = (f"loudnorm=I={LOUDNESS_I}:TP={LOUDNESS_TP}:LRA={LOUDNESS_LRA}:measured_I={meas['input_i']}:"
              f"measured_TP={meas['input_tp']}:measured_LRA={meas['input_lra']}:measured_thresh={meas['input_thresh']}:"
              f"offset={meas['target_offset']}:linear=true,aresample=48000")
    else:
        ln = "aresample=48000"
    out_dir = Path(project.get("output_dir", project_dir / "output"))
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / (out_name or f"{profile}{tag}.mp4")
    if not overwrite:
        out = next_free_output(out)
    tmp_out = out.with_name("_tmp_" + out.name)
    run([tool("ffmpeg"), "-v", "error", "-y", "-i", str(joined), "-i", str(premix), "-map", "0:v", "-map", "1:a",
         "-c:v", "copy", "-af", ln, "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart",
         str(tmp_out)], log)
    tmp_out.replace(out)
    # 0.3.2 C: unique identity of this render - immutable timeline snapshot + manifest (render/<render_id>/)
    from .renders import write_manifest
    _, preset, crf = PROFILES[profile]
    man = write_manifest(project_dir, out, tl_path, {
        "profile": profile, "encoder": encoder, "scale": scale, "preset": preset, "crf": crf, "size": [W, H],
        "fps": fps, "aspect": asp, "out_name": out_name, "overwrite": overwrite,
        "loudness": {"I": LOUDNESS_I, "TP": LOUDNESS_TP, "LRA": LOUDNESS_LRA}},
        {"segments": [p.name for p in seg_paths], "loudnorm_first_pass": meas, "audio": audio})
    log.write(_t("render.render_id", render_id=man["render_id"]))
    rep = {"created": now_iso(), "tool_version": TOOL_VERSION, "profile": profile, "encoder": encoder,
           "output": str(out), "size": [W, H], "fps": fps, "segments": [p.name for p in seg_paths],
           "loudnorm_first_pass": meas, "audio": audio, "timeline": str(tl_path), "render_id": man["render_id"],
           "manifest": str(project_dir / "render" / man["render_id"] / "render.json")}
    write_json(project_dir / "render" / f"render_{profile}{tag}.json", rep)
    log.write(_t("render.done", path=out))
    return rep
