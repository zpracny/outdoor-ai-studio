"""Short before / after comparison renders of single shots (video-quality-control, aspect-ratio-director 0.3.0).

For every requested clip id both timeline versions are rendered (video only, from the originals, same pipeline
as the film) and put side by side with labels -> <project>/compare/<name>_<clip>.mp4 (+ a frame sheet).
Only the problem shots are rendered - never a whole reference film. Never overwrites (_v2 ...)."""
from __future__ import annotations

import json
from pathlib import Path

from .common import font_file, Logger, ff_escape, read_json, run, tool
from .i18n import t as _t
from .render import PROFILES, _even, next_free_output, segment_args
from .timeline import clip_duration


def _clip(tl: dict, cid: str) -> dict:
    c = next((x for x in tl["clips"] if x["id"] == cid), None)
    if c is None:
        raise SystemExit(_t("compare.clip_missing", clip=cid))
    return dict(c)


def compare_clips(project: Path, before: Path, after: Path, clips: list[str], name: str = "compare",
                  labels: tuple[str, str] | None = None, profile: str = "preview", log: Logger | None = None) -> list[dict]:
    project = Path(project)
    if not labels:  # P4.1: default labels drawn into the comparison video follow the CLI language
        labels = (_t("compare.label_before"), _t("compare.label_after"))
    media = read_json(project / "media.json")
    by_id = {m["id"]: m for m in media["media"]}
    root = Path(media["source_dir"])
    tb, ta = read_json(Path(before)), read_json(Path(after))
    out_dir = project / "compare"
    work = out_dir / "work"
    work.mkdir(parents=True, exist_ok=True)
    log = log or Logger(project / "logs" / "compare.log")
    res = []
    font = ff_escape(font_file())
    for cid in clips:
        segs = []
        for tag, tl in (("a", tb), ("b", ta)):
            c = _clip(tl, cid)
            m = by_id[c["media_id"]]
            scale = PROFILES[profile][0]
            W, H = _even(tl["width"] * scale), _even(tl["height"] * scale)
            seg = work / f"{name}_{cid}_{tag}.mp4"
            if seg.exists():
                seg.unlink()  # scratch file of this tool, not a delivered output
            run(segment_args(c, m, root / m["path"], W, H, float(tl["fps"]), profile, "x264", seg, work, False, False),
                log, cwd=work)
            segs.append((seg, W, H, c))
        (sa, wa, ha, ca), (sb, wb, hb, cb) = segs
        h = max(ha, hb)
        fs = max(12, h // 40)

        def lab(i, txt, w0):
            return (f"[{i}:v]scale=-2:{h},drawtext=fontfile='{font}':text='{ff_escape(txt)}':x=8:y=8:fontsize={fs}:"
                    f"fontcolor=yellow:box=1:boxcolor=black@0.6[v{i}]")
        cam = lambda c: " ".join(f"y{k['yaw']:g} p{k['pitch']:g} f{k['hfov']:g}" for k in c["camera_keyframes"][:2])  # noqa: E731
        fc = (lab(0, f"{labels[0]} {cid} {cam(ca)}", wa) + ";" + lab(1, f"{labels[1]} {cid} {cam(cb)}", wb) +
              ";[v0][v1]hstack=inputs=2[v]")
        out = next_free_output(out_dir / f"{name}_{cid}.mp4")
        run([tool("ffmpeg"), "-v", "error", "-y", "-i", str(sa), "-i", str(sb), "-filter_complex", fc, "-map", "[v]",
             "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", str(out)], log)
        res.append({"clip": cid, "video": str(out), "duration_s": round(min(clip_duration(ca), clip_duration(cb)), 2),
                    "before": ca["camera_keyframes"], "after": cb["camera_keyframes"],
                    "source": [ca.get("source_in_s"), cb.get("source_in_s")]})
    (out_dir / f"{name}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return res
