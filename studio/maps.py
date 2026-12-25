"""map-storytelling: structure of user-supplied map animations (route drawing, fly-over, final overview).

Pure measurement on a small proxy (frame differences + brightness over time) - no geography is invented.
Segments: static intro, animated part, static end (finished route / statistics), fade to black."""
from __future__ import annotations

from pathlib import Path

from .common import read_json, run, tool, write_json
from .i18n import ids, m as _m, t as _t

W, H, FPS = 96, 54, 4.0
ANALYZER_VERSION = "1"


def _frames(path: Path) -> list[bytes]:
    r = run([tool("ffmpeg"), "-v", "error", "-i", str(path), "-vf", f"fps={FPS},scale={W}:{H}:flags=area,format=gray",
             "-f", "rawvideo", "-"], quiet=True, text_mode=False)
    n = len(r.stdout) // (W * H)
    return [r.stdout[i * W * H:(i + 1) * W * H] for i in range(n)]


def activity_curve(frames: list[bytes]) -> tuple[list[float], list[float]]:
    diff, luma = [0.0], []
    for i, f in enumerate(frames):
        luma.append(sum(f) / len(f))
        if i:
            g = frames[i - 1]
            diff.append(sum(abs(a - b) for a, b in zip(f, g)) / len(f))
    return diff, luma


def segment(diff: list[float], luma: list[float], fps: float = FPS, thr: float | None = None) -> dict:
    """thr None = adaptive: 15 % of the 90th percentile of the activity before any fade (a slowly drawn 2D route
    changes ~0.1-0.8 grey levels per sample, a 3D fly-over 5-25 - measured on real exports)."""
    n = len(diff)
    dur = n / fps
    peak = max(luma) if luma else 0
    fade_from = None
    for i in range(n - 1, 0, -1):  # trailing fade to black: luma drops below 85 % of the clip's peak, monotonically
        if luma[i] < 0.85 * peak and luma[i] <= luma[i - 1] + 0.5:
            fade_from = i
        else:
            break
    if fade_from is not None and luma[-1] > 0.35 * peak:
        fade_from = None  # just a darker ending, not a fade to black
    body = diff[:fade_from] if fade_from else diff
    if thr is None:
        srt = sorted(body)
        p90 = srt[int(0.9 * (len(srt) - 1))] if srt else 0.0
        thr = max(0.02, 0.15 * p90)
    active = [d > thr for d in body] + [False] * (n - len(body))
    first = next((i for i, a in enumerate(active) if a), None)
    last = next((i for i in range(n - 1, -1, -1) if active[i]), None)
    seg = {"duration_s": round(dur, 2),
           "static_intro_s": round((first or 0) / fps, 2) if first is not None else round(dur, 2),
           "animated": [round(first / fps, 2), round((last + 1) / fps, 2)] if first is not None else None,
           "static_end_s": round(((fade_from or n) - 1 - last) / fps, 2) if last is not None else round(dur, 2),
           "threshold": round(thr, 3),
           "fade_out_from_s": round(fade_from / fps, 2) if fade_from is not None else None,
           "mean_activity": round(sum(diff) / max(n, 1), 3)}
    return seg


def recommend(seg: dict, intro_s: float = 2.5, outro_s: float = 3.0) -> dict:
    """In/out points for an opening (route begins to appear) and a closing (complete route + statistics).

    The outro ends at the last useful frame (before any fade to black) so labels/statistics stay readable."""
    dur = seg["duration_s"]
    end_ok = seg["fade_out_from_s"] if seg["fade_out_from_s"] else dur
    anim = seg["animated"] or [0.0, dur]
    intro_in = max(0.0, anim[0] - 0.4)
    intro_in = min(intro_in, max(0.0, end_ok - intro_s))
    outro_in = max(0.0, end_ok - outro_s)
    notes = _notes(seg)
    return {"intro": {"src_in": round(intro_in, 2), "duration_s": intro_s},
            "outro": {"src_in": round(outro_in, 2), "duration_s": round(min(outro_s, end_ok), 2)},
            "full": {"src_in": 0.0, "duration_s": round(end_ok, 2)}, "notes": notes, "notes_ids": ids(notes)}


def _notes(seg: dict) -> list:
    """Notes for people about a measured map animation (texts in the CLI language; ids in notes_ids)."""
    notes = []
    if seg["static_end_s"] < 0.8:
        notes.append(_m("maps.note.no_calm_end"))
    if seg["fade_out_from_s"]:
        notes.append(_m("maps.note.fade_out", from_s=seg["fade_out_from_s"]))
    return notes


def analyze_map(path: Path, cache_dir: Path | None = None, key: str | None = None) -> dict:
    cache_p = Path(cache_dir) / "maps.json" if cache_dir else None
    cache = read_json(cache_p) if cache_p and cache_p.exists() else {}
    ck = f"{ANALYZER_VERSION}|{key or path}"
    if ck in cache:
        res = cache[ck]
        if isinstance(res.get("recommend"), dict) and isinstance(res.get("segments"), dict):
            # P4.1: the notes follow the CURRENT language (the cache may come from a run in another language);
            # only the texts are rebuilt from the cached measurement - every number stays as cached
            notes = _notes(res["segments"])
            res["recommend"]["notes"], res["recommend"]["notes_ids"] = notes, ids(notes)
        return res
    diff, luma = activity_curve(_frames(Path(path)))
    seg = segment(diff, luma)
    res = {"segments": seg, "recommend": recommend(seg),
           "curve": {"fps": FPS, "activity": [round(d, 2) for d in diff], "luma": [round(v, 1) for v in luma]}}
    if cache_p:
        cache[ck] = res
        write_json(cache_p, cache)
    return res


def map_clip_issues(c: dict, m: dict, out_aspect: str, film_s: float, map_share_max: float) -> list[dict]:
    """A map must never be cropped (labels, route, statistics) and must not dominate the film."""
    issues = []
    w, h = (m.get("dimensions") or [16, 9])[:2]
    src_aspect = w / h if h else 16 / 9
    ow, oh = {"16:9": (16, 9), "9:16": (9, 16), "1:1": (1, 1)}[out_aspect]
    if abs(src_aspect - ow / oh) > 0.02:
        if c.get("fit", "pad") == "cover":
            issues.append({"code": "map_cropped", "severity": "P1", "msg": _t("maps.map_cropped"),
                           "msg_id": "maps.map_cropped", "msg_params": {}})
        else:
            issues.append({"code": "map_format_differs", "severity": "P3",
                           "msg": _t("maps.map_format_differs", aspect=out_aspect),
                           "msg_id": "maps.map_format_differs", "msg_params": {"aspect": out_aspect}})
    return issues


def format_note(dimensions: list | None, out_aspect: str) -> dict:
    """Map animations are finished user media: they are never converted, only placed whole.
    Report whether the export matches the film format (the user can export it again in the right format)."""
    w, h = (dimensions or [0, 0])[:2]
    ow, oh = {"16:9": (16, 9), "9:16": (9, 16), "1:1": (1, 1)}[out_aspect]
    match = bool(h) and abs(w / h - ow / oh) <= 0.02
    params = {"w": w, "h": h, "aspect": out_aspect}
    return {"dimensions": [w, h], "matches_output": match,
            "note": "" if match else _t("maps.format_note", **params),
            "note_id": None if match else "maps.format_note", "note_params": {} if match else params}
