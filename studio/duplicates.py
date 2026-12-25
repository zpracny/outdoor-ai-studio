"""Duplicate sources (0.3.2 D) - warnings only, never an automatic exclusion, never a change of a source file.

Field test T04: `20250113_093757_785.mp4` and `VID_20250113_093757_00_785.mp4` are two exports of ONE recording
(size 1 306 445 730 vs 1 307 047 048 B, 30 vs 29.97 fps, 67.500 vs 67.501 s, same capture second, 7680x3840).
A byte comparison does not find them; ingest said nothing and the agent found the pair on the contact sheets.

Three tiers, kept apart:
  certain   - identical content: same file identity, confirmed by a full SHA-256 of both files;
  probable  - same recording: same media type, same dimensions, capture time within 1 s, (video) duration within
              0.1 s AND nearly identical small frames (mean abs difference of 3 grey 64x32 frames <= PROBABLE_DIFF);
  similar   - only visual similarity: taken within 2 s of each other, small frames close (<= SIMILAR_DIFF) but the
              metadata do not say "same recording" (burst photos, a second camera, a cut-down export).
Pairs taken at the same time with clearly different frames (two cameras) are listed as `same_time` for information.

Frame difference is a measurement written as evidence. Calibration (T04, 0-255 grey scale): the two exports of 785
differ by 0.55; different recordings of the same place minutes apart by 36.6-58.4. PROBABLE_DIFF = 8 and
SIMILAR_DIFF = 20 are `proposed` (one field test) - they sort pairs into tiers, the decision to exclude stays with
the agent / user (media_labels.json exclude). Only candidate pairs (same second or same identity) are decoded, so
the cost stays small (3 tiny frames per candidate file)."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from .common import Logger, full_sha256, run, tool
from .i18n import m as _m, t as _tr

PROBABLE_DIFF = 8.0     # proposed (T04: duplicate 0.55, different recordings >= 36.6)
SIMILAR_DIFF = 20.0     # proposed
SAME_TIME_S = 1.0       # capture time tolerance of one recording
CANDIDATE_TIME_S = 2.0  # pairs further apart are never compared
DURATION_TOL_S = 0.1
SIG_W, SIG_H = 64, 32
TIERS = ("certain", "probable", "similar", "same_time")  # label for people: message duplicates.tier.<tier>


def _t(s: str | None):
    if not s:
        return None
    try:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00")[:19])
    except ValueError:
        return None


def signature(path: Path, rec: dict) -> list[bytes] | None:
    """3 grey 64x32 frames at 25/50/75 % of a video (1 for an image)."""
    pos = [0.25, 0.5, 0.75] if rec.get("type") == "video" and rec.get("duration_s") else [None]
    out = []
    for f in pos:
        args = [tool("ffmpeg"), "-v", "error"]
        if f is not None:
            args += ["-ss", f"{rec['duration_s'] * f:.3f}"]
        args += ["-i", str(path), "-frames:v", "1", "-vf", f"scale={SIG_W}:{SIG_H}:flags=area,format=gray",
                 "-f", "rawvideo", "-"]
        r = run(args, check=False, text_mode=False)
        if r.returncode != 0 or len(r.stdout) != SIG_W * SIG_H:
            return None
        out.append(r.stdout)
    return out


def frame_diff(a: list[bytes], b: list[bytes]) -> float:
    n = min(len(a), len(b))
    return round(sum(sum(abs(x - y) for x, y in zip(a[i], b[i])) / len(a[i]) for i in range(n)) / n, 2)


def _bitrate(r: dict) -> float | None:
    return r["size_bytes"] * 8 / r["duration_s"] / 1000 if r.get("duration_s") else None


def prefer(a: dict, b: dict) -> dict:
    """Advice which variant of a probable duplicate is better (the agent decides)."""
    pa, pb = (a.get("dimensions") or [0, 0]), (b.get("dimensions") or [0, 0])
    facts = {r["id"]: {"dimensions": r.get("dimensions"), "fps": r.get("fps"), "codec": r.get("codec"),
                       "bitrate_kbps": round(_bitrate(r)) if _bitrate(r) else None, "audio": bool(r.get("audio")),
                       "size_bytes": r.get("size_bytes")} for r in (a, b)}
    if pa[0] * pa[1] != pb[0] * pb[1]:
        best = a if pa[0] * pa[1] > pb[0] * pb[1] else b
        return _prefer(best["id"], "duplicates.why.resolution", facts)
    ba, bb = _bitrate(a), _bitrate(b)
    if ba and bb and abs(ba - bb) / max(ba, bb) > 0.05:
        best = a if ba > bb else b
        return _prefer(best["id"], "duplicates.why.bitrate", facts)
    if bool(a.get("audio")) != bool(b.get("audio")):
        best = a if a.get("audio") else b
        return _prefer(best["id"], "duplicates.why.audio", facts)
    return _prefer(None, "duplicates.why.equal", facts)


def _prefer(best_id: str | None, why_id: str, facts: dict) -> dict:
    """why = text for people (CLI language), why_id = its language-independent identity (P4.1)."""
    return {"id": best_id, "why": _tr(why_id), "why_id": why_id, "facts": facts}


def find_duplicates(media: dict, log: Logger | None = None) -> list[dict]:
    """Pairs of possibly duplicate sources with tier and evidence. Writes into the records (fields below) but never
    sets `exclude`: duplicate_of (certain), possible_duplicate_of (probable), similar_to (similar)."""
    root = Path(media["source_dir"])
    recs = [r for r in media["media"] if r.get("probe_status") == "ok" and r.get("type") in ("video", "image")]
    cands: dict[tuple, str] = {}
    for i, a in enumerate(recs):
        for b in recs[i + 1:]:
            if a["type"] != b["type"]:
                continue
            if a.get("fingerprint") and a.get("fingerprint") == b.get("fingerprint"):
                cands[(a["id"], b["id"])] = "identity"
                continue
            ta, tb = _t(a.get("capture_time")), _t(b.get("capture_time"))
            if ta and tb and abs((ta - tb).total_seconds()) <= CANDIDATE_TIME_S:
                cands[(a["id"], b["id"])] = "time"
    if not cands:
        return []
    by_id = {r["id"]: r for r in recs}
    sigs: dict[str, list | None] = {}
    out = []
    for (ia, ib), why in cands.items():
        a, b = by_id[ia], by_id[ib]
        ev: dict = {"candidate": why}
        if why == "identity":
            fa = a["fingerprint"] if a["fingerprint"].startswith("sha256:") else full_sha256(root / a["path"])
            fb = b["fingerprint"] if b["fingerprint"].startswith("sha256:") else full_sha256(root / b["path"])
            ev["full_sha256_equal"] = same = fa == fb
            if same:
                out.append({"tier": "certain", "a": ia, "b": ib, "evidence": ev, "prefer": None})
                b.setdefault("duplicate_of", ia)  # the later file (catalogue order) points to the earlier one
                continue
        for r in (a, b):
            if r["id"] not in sigs:
                sigs[r["id"]] = signature(root / r["path"], r)
        sa, sb = sigs[ia], sigs[ib]
        ta, tb = _t(a.get("capture_time")), _t(b.get("capture_time"))
        ev["capture_dt_s"] = abs((ta - tb).total_seconds()) if ta and tb else None
        ev["same_dimensions"] = a.get("dimensions") == b.get("dimensions")
        if a["type"] == "video":
            ev["duration_dt_s"] = round(abs((a.get("duration_s") or 0) - (b.get("duration_s") or 0)), 3)
        ev["frame_diff"] = frame_diff(sa, sb) if sa and sb else None
        meta_same = (ev["same_dimensions"] and ev["capture_dt_s"] is not None and ev["capture_dt_s"] <= SAME_TIME_S
                     and (a["type"] == "image" or ev["duration_dt_s"] <= DURATION_TOL_S))
        d = ev["frame_diff"]
        if d is None:
            tier = "similar" if meta_same else "same_time"
            ev["note"], ev["note_id"] = _tr("duplicates.note.frames_not_comparable"), "duplicates.note.frames_not_comparable"
        elif meta_same and d <= PROBABLE_DIFF:
            tier = "probable"
        elif d <= SIMILAR_DIFF:
            tier = "similar"
        else:
            tier = "same_time"
        item = {"tier": tier, "a": ia, "b": ib, "evidence": ev,
                "prefer": prefer(a, b) if tier == "probable" else None}
        out.append(item)
        if tier == "probable":
            a.setdefault("possible_duplicate_of", []).append(ib)
            b.setdefault("possible_duplicate_of", []).append(ia)
        elif tier == "similar":
            a.setdefault("similar_to", []).append(ib)
            b.setdefault("similar_to", []).append(ia)
    if log:
        for it in out:
            if it["tier"] != "same_time":
                log.write(_tr("duplicates.log", tier=_tr("duplicates.tier." + it["tier"]), a=it["a"], b=it["b"],
                              diff=it["evidence"].get("frame_diff")))
    return out


def summary_lines(dups: list[dict]) -> list[str]:
    """Texts for people (i18n.Msg: CLI language + message id). One id per variant of a line: with/without the frame
    difference, with/without a recommendation (the recommended id or "any")."""
    L = []
    for it in dups:
        if it["tier"] == "same_time":
            continue
        ev = it["evidence"]
        params = {"tier": _tr("duplicates.tier." + it["tier"]), "tier_code": it["tier"], "a": it["a"], "b": it["b"]}
        mid = "duplicates.line"
        if ev.get("frame_diff") is not None:
            mid += "_diff"
            params.update(diff=ev["frame_diff"], dt=ev.get("capture_dt_s"))
        if it.get("prefer"):
            p = it["prefer"]
            mid += "_prefer" if p["id"] else "_any"
            params.update(why=p["why"], why_id=p.get("why_id"))
            if p["id"]:
                params["prefer"] = p["id"]
        L.append(_m(mid, **params))
    if L:
        L.append(_m("duplicates.nothing_excluded"))
    return L
