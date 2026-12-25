"""media-ingest: media KIND detection from content + metadata (file names are only a weak hint), with explicit
user labels taking precedence.

Kinds: video_360, video_flat, map_animation, photo, photo_360, graphic (map still / stats overview / screenshot),
audio_music, audio_field, unknown. Every decision carries confidence and evidence; low confidence = verify visually."""
from __future__ import annotations

import fnmatch
import re
from pathlib import Path

from .common import read_json, run, tool, write_json
from .i18n import ids, m as _m

KINDS = ("video_360", "video_flat", "map_animation", "photo", "photo_360", "graphic", "audio_music",
         "audio_field", "unknown")
MAP_NAME_HINT = re.compile(r"(map|mapa|route|trasa|track|strava|komoot|relive|trailmetrics|gpx|fatmap|outdooractive)",
                           re.I)
CLASSIFIER_VERSION = "1"


def _gray_frames(path: Path, w: int, h: int, times: list[float]) -> list[bytes]:
    frames = []
    for t in times:
        seek = ["-ss", f"{t:.2f}"] if t > 0 else []  # -ss 0 before a still image yields no frame (FFmpeg 9.1)
        r = run([tool("ffmpeg"), "-v", "error", *seek, "-i", str(path), "-frames:v", "1", "-vf",
                 f"scale={w}:{h}:flags=area,format=gray", "-f", "rawvideo", "-"], check=False, quiet=True,
                text_mode=False)
        if r.returncode == 0 and len(r.stdout) == w * h:
            frames.append(r.stdout)
    return frames


def seam_score(frame: bytes, w: int, h: int) -> dict:
    """Equirect content test: left and right edges are neighbours on the sphere (wrap-around) and the top row
    is a single point (pole). Returns ratios; seam_ratio ~1 and pole_ratio << 1 indicate 360."""
    col = lambda x: [frame[y * w + x] for y in range(h)]  # noqa: E731
    d = lambda a, b: sum(abs(p - q) for p, q in zip(a, b)) / len(a)  # noqa: E731
    seam = d(col(0), col(w - 1))
    inner = sum(d(col(x), col(x + 1)) for x in range(0, w - 1, max(1, w // 16))) / len(range(0, w - 1, max(1, w // 16)))
    far = sum(d(col(x), col((x + w // 2) % w)) for x in range(0, w, max(1, w // 16))) / len(range(0, w, max(1, w // 16)))
    top = list(frame[0:w])
    mid = list(frame[(h // 2) * w:(h // 2 + 1) * w])
    var = lambda r: sum((v - sum(r) / len(r)) ** 2 for v in r) / len(r)  # noqa: E731
    return {"seam_ratio": round(seam / max(far, 1e-3), 3), "seam_vs_inner": round(seam / max(inner, 1e-3), 2),
            "pole_ratio": round(var(top) / max(var(mid), 1e-3), 3)}


def static_fraction(frames: list[bytes], tol: int = 1) -> float:
    """Share of pixels that stay identical (+-tol) between neighbouring samples (UI / background of rendered
    animations), median over the sample pairs so a fade-in/out at one end does not hide it."""
    if len(frames) < 2:
        return 0.0
    n = len(frames[0])
    fr = []
    for a, b in zip(frames, frames[1:]):
        fr.append(sum(1 for i in range(n) if abs(a[i] - b[i]) <= tol) / n)
    fr.sort()
    return fr[len(fr) // 2]


def flat_neighbour_fraction(path: Path) -> float | None:
    """Share of exactly equal horizontal neighbours in a small RGB thumbnail (graphics >> photos)."""
    w, h = 160, 90
    r = run([tool("ffmpeg"), "-v", "error", "-i", str(path), "-frames:v", "1", "-vf",
             f"scale={w}:{h}:flags=neighbor,format=rgb24", "-f", "rawvideo", "-"], check=False, quiet=True,
            text_mode=False)
    if r.returncode or len(r.stdout) != w * h * 3:
        return None
    b = r.stdout
    eq = sum(1 for y in range(h) for x in range(w - 1) if b[(y * w + x) * 3:(y * w + x) * 3 + 3] ==
             b[(y * w + x + 1) * 3:(y * w + x + 1) * 3 + 3])
    return eq / (h * (w - 1))


def xmp_projection(path: Path) -> str | None:
    try:
        with open(path, "rb") as fh:
            data = fh.read(512 * 1024)
    except OSError:
        return None
    m = re.search(rb'ProjectionType(?:="|>)([A-Za-z]+)', data)
    return m.group(1).decode().lower() if m else None


def classify_record(rec: dict, path: Path, probe_tags: dict | None = None) -> dict:
    """Return {kind, confidence, evidence[]} for one media.json record (probe already done)."""
    ev: list[str] = []
    t = rec.get("type")
    if rec.get("probe_status") != "ok":
        return {"kind": "unknown", "confidence": "high", "evidence": [_m("classify.ev.probe_status", status=rec.get("probe_status"))]}
    if t == "audio":
        tags = {k.lower(): v for k, v in (probe_tags or {}).items()}
        music = any(k in tags for k in ("artist", "title", "album", "genre", "composer"))
        ev.append(_m("classify.ev.music_tags") if music else _m("classify.ev.no_music_tags"))
        return {"kind": "audio_music" if music else "audio_field", "confidence": "medium", "evidence": ev}
    w, h = (rec.get("dimensions") or [0, 0])[:2]
    two_to_one = h and abs(w / h - 2.0) < 0.01
    if t == "image":
        proj = xmp_projection(path)
        if proj == "equirectangular":
            return {"kind": "photo_360", "confidence": "high", "evidence": [_m("classify.ev.xmp_equirect")]}
        if two_to_one:
            fr = _gray_frames(path, 256, 128, [0.0])
            if fr:
                s = seam_score(fr[0], 256, 128)
                ev.append(_m("classify.ev.photo_seam", seam=s))
                if s["seam_ratio"] < 0.35:
                    return {"kind": "photo_360", "confidence": "medium", "evidence": ev}
        exif = rec.get("exif") or {}
        if exif.get("model") or exif.get("datetime_original"):
            ev.append(_m("classify.ev.camera_exif", model=exif.get("model") or "DateTimeOriginal"))
            return {"kind": "photo", "confidence": "high", "evidence": ev}
        flat = flat_neighbour_fraction(path)
        ev.append(_m("classify.ev.no_exif_flat", flat=flat if flat is None else round(flat, 3)))
        if MAP_NAME_HINT.search(path.name):
            ev.append(_m("classify.ev.name_hint_map"))
        if flat is not None and flat > 0.15:  # real photos 0.01-0.08, map export PNG 0.20 (measured)
            return {"kind": "graphic", "confidence": "medium" if flat > 0.3 else "low", "evidence": ev}
        return {"kind": "photo", "confidence": "low", "evidence": ev}
    if t != "video":
        return {"kind": "unknown", "confidence": "high", "evidence": [_m("classify.ev.type", type=t)]}
    if rec.get("projection") == "equirectangular" and rec.get("projection_confidence") == "high":
        return {"kind": "video_360", "confidence": "high", "evidence": [_m("classify.ev.spherical_metadata")]}
    dur = float(rec.get("duration_s") or 0)
    if two_to_one:
        fr = _gray_frames(path, 256, 128, [min(1.0, dur / 2)])
        if fr:
            s = seam_score(fr[0], 256, 128)
            ev.append(_m("classify.ev.video_seam", seam=s))
            return {"kind": "video_360" if s["seam_ratio"] < 0.35 else "video_flat",
                    "confidence": "medium", "evidence": ev}
    times = [dur * f for f in (0.1, 0.3, 0.5, 0.7, 0.9)] if dur > 0 else [0.0]
    frames = _gray_frames(path, 96, 54, times)
    sf = static_fraction(frames)
    score = 0.0
    if sf > 0.25:
        score += 2.0
        ev.append(_m("classify.ev.static_pixels", share=sf))
    else:
        ev.append(_m("classify.ev.few_static_pixels", share=sf))
    if not rec.get("audio"):
        score += 1.0
        ev.append(_m("classify.ev.no_audio"))
    tags = {k.lower(): str(v) for k, v in (probe_tags or {}).items()}
    if not any(k in tags for k in ("com.android.manufacturer", "com.apple.quicktime.make", "make", "location",
                                   "com.android.model", "com.apple.quicktime.model")):
        score += 0.5
        ev.append(_m("classify.ev.no_camera_make"))
    if MAP_NAME_HINT.search(path.name):
        score += 0.5
        ev.append(_m("classify.ev.name_hint_map"))
    if score >= 3.0:
        return {"kind": "map_animation", "confidence": "high" if score >= 3.5 else "medium", "evidence": ev}
    if score >= 2.0:
        # e.g. 3D map fly-overs: the terrain moves and overlays are semi-transparent -> no static pixels.
        # Measured on 3 real exports: indistinguishable from camera footage by cheap pixel statistics.
        ev.append(_m("classify.ev.uncertain_map"))
        return {"kind": "map_animation", "confidence": "low", "evidence": ev}
    return {"kind": "video_flat", "confidence": "medium" if score < 1.5 else "low", "evidence": ev}


def load_labels(project_dir: Path) -> list[dict]:
    """User labels: <project>/media_labels.json {"labels": [{"match": "<media id | glob on path>", "kind": ...,
    "activity": ..., "exclude": bool, "note": ...}]}."""
    p = Path(project_dir) / "media_labels.json"
    if not p.exists():
        return []
    return read_json(p).get("labels", [])


def apply_labels(rec: dict, labels: list[dict]) -> dict:
    for lab in labels:
        pat = lab.get("match", "")
        if pat and (pat == rec.get("id") or fnmatch.fnmatch(rec.get("path", ""), pat)
                    or fnmatch.fnmatch(Path(rec.get("path", "")).name, pat)):
            if lab.get("kind") in KINDS:
                rec["kind_auto"] = rec.get("kind")
                rec["kind"], rec["kind_confidence"], rec["kind_source"] = lab["kind"], "user", "media_labels.json"
            for k in ("activity", "exclude", "note"):
                if k in lab:
                    rec[f"user_{k}"] = lab[k]
    return rec


def _evidence(res: dict) -> tuple[list, list]:
    """Evidence texts in the CURRENT language + their ids. A cache entry written with ids (P4.1) is re-rendered from
    them (the cache may come from a run in another language); an older entry keeps its stored texts."""
    texts = list(res.get("evidence") or [])
    rid = res.get("evidence_ids")
    if isinstance(rid, list) and len(rid) == len(texts):
        return [_m(x["id"], **(x.get("params") or {})) if x.get("id") else x.get("text", "") for x in rid], rid
    return texts, ids(texts)


def classify_media(media: dict, project_dir: Path, log=None, force: bool = False) -> dict:
    """Add kind / kind_confidence / kind_evidence to every record (cached by fingerprint)."""
    project_dir = Path(project_dir)
    cache_p = project_dir / "analysis" / "cache" / "classify.json"
    cache = read_json(cache_p) if cache_p.exists() and not force else {}
    labels = load_labels(project_dir)
    root = Path(media["source_dir"])
    for rec in media["media"]:
        key = f"{CLASSIFIER_VERSION}|{rec.get('fingerprint') or rec['path']}"
        if key in cache:
            res = cache[key]
        else:
            tags = rec.get("meta_tags")
            if tags is None and rec.get("probe_status") == "ok" and (root / rec["path"]).exists():
                from .ingest import probe, safe_tags
                tags = rec["meta_tags"] = safe_tags(probe(root / rec["path"]))
            res = classify_record(rec, root / rec["path"], tags)
            res["evidence_ids"] = ids(res["evidence"])  # P4.1: language-independent identity of the evidence
            cache[key] = res
            if log:
                log.write(f"classify {rec['path']}: {res['kind']} ({res['confidence']})")
        ev, ev_ids = _evidence(res)
        rec["kind"], rec["kind_confidence"], rec["kind_evidence"] = res["kind"], res["confidence"], ev
        rec["kind_evidence_ids"] = ev_ids
        rec["kind_source"] = "auto"
        apply_labels(rec, labels)
    write_json(cache_p, cache)
    return media


def summarize_kinds(media: dict) -> dict:
    out: dict = {}
    for rec in media["media"]:
        out[rec.get("kind", "unknown")] = out.get(rec.get("kind", "unknown"), 0) + 1
    return out


def missing_kinds(media: dict) -> list[str]:
    have = set(summarize_kinds(media))
    return [k for k in ("video_360", "video_flat", "photo", "photo_360", "map_animation", "graphic", "audio_music")
            if k not in have]
