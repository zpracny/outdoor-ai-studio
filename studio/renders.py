"""Render identity (0.3.2 C): every new render gets a unique id and a manifest.

render/<render_id>/
    timeline.json   - byte copy of the timeline the render was made from, marked read-only (immutable snapshot)
    render.json     - manifest: render_id, tool / render version, parameters, timeline {source, snapshot, sha256},
                      video {path, name, size, mtime_ns, fingerprint}, links {qa[], sheets[], visual_checks[]}

Why (field test T04): build-timeline overwrites timeline.json, so a video could not be traced to the timeline it
came from; renaming a preview broke the link of its contact sheets (.sheet.json kept only the path); QA without
--timeline used the current timeline.json and `pick_qa_video` chose a video only by frame size.

Identity of a video file: same path + size + mtime (fast) OR same size + content fingerprint (survives a rename or
a copy). Renders made before 0.3.2 have no manifest; they are NOT migrated - the tools fall back to the old
behaviour and say so. Nothing here touches the render segments or their cache keys (RENDER_VERSION unchanged)."""
from __future__ import annotations

import datetime as _dt
import hashlib
import os
import shutil
import stat
from pathlib import Path

from .common import RENDER_VERSION, TOOL_VERSION, fingerprint, now_iso, read_json, write_json

MANIFEST = "render.json"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(block)
    return "sha256:" + h.hexdigest()


def video_identity(video: Path, with_fingerprint: bool = True) -> dict:
    v = Path(video).resolve()
    st = v.stat()
    d = {"path": str(v), "name": v.name, "size": st.st_size, "mtime_ns": st.st_mtime_ns}
    if with_fingerprint:
        d["fingerprint"] = fingerprint(v)
    return d


def same_video(a: dict, b: dict) -> bool:
    """Same file: identical path + size + mtime, or (renamed / copied) identical size + content fingerprint.
    Records without a fingerprint (before 0.3.2) can only match by path + size + mtime."""
    if not a or not b:
        return False
    if a.get("path") == b.get("path") and a.get("size") == b.get("size") and a.get("mtime_ns") == b.get("mtime_ns"):
        return True
    fa, fb = a.get("fingerprint"), b.get("fingerprint")
    return bool(fa and fb and fa == fb and a.get("size") == b.get("size"))


def new_render_id(out: Path, project_dir: Path) -> str:
    base = f"{Path(out).stem}_{_dt.datetime.now().strftime('%Y%m%d-%H%M%S')}"
    rid, n = base, 2
    while (Path(project_dir) / "render" / rid).exists():
        rid, n = f"{base}-{n}", n + 1
    return rid


def write_manifest(project_dir: Path, out: Path, tl_path: Path, params: dict, extra: dict | None = None) -> dict:
    """Called by render() after the video was written. Snapshot = exact bytes of the timeline file used."""
    project_dir = Path(project_dir)
    rid = new_render_id(out, project_dir)
    d = project_dir / "render" / rid
    d.mkdir(parents=True, exist_ok=False)
    snap = d / "timeline.json"
    shutil.copyfile(tl_path, snap)
    os.chmod(snap, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)  # immutable: read-only attribute
    man = {"render_id": rid, "created": now_iso(), "tool_version": TOOL_VERSION, "render_version": RENDER_VERSION,
           "params": params,
           "timeline": {"source": str(Path(tl_path).resolve()), "snapshot": str(snap.resolve()),
                        "sha256": sha256_file(snap)},
           "video": video_identity(out),
           "links": {"qa": [], "sheets": [], "visual_checks": []},
           **(extra or {})}
    write_json(d / MANIFEST, man)
    return man


def manifests(project_dir: Path) -> list[dict]:
    out = []
    rd = Path(project_dir) / "render"
    for p in sorted(rd.glob(f"*/{MANIFEST}")) if rd.exists() else []:
        try:
            m = read_json(p)
        except (OSError, ValueError):
            continue
        m["_path"] = str(p)
        out.append(m)
    return out


def find_render(project_dir: Path, video: Path) -> dict | None:
    """Manifest of the render that produced `video` (also after a rename / copy), else None (render before 0.3.2
    or a foreign file)."""
    video = Path(video)
    if not video.exists():
        return None
    ms = manifests(project_dir)
    if not ms:
        return None
    quick = video_identity(video, with_fingerprint=False)
    for m in ms:
        if same_video(m["video"], quick):
            return m
    full = None
    for m in ms:
        if m["video"].get("size") == quick["size"]:
            full = full or video_identity(video)
            if same_video(m["video"], full):
                return m
    return None


def snapshot_timeline(man: dict) -> Path:
    return Path(man["timeline"]["snapshot"])


def timeline_matches(man: dict, tl_path: Path) -> bool:
    return sha256_file(tl_path) == man["timeline"]["sha256"]


def link(project_dir: Path, video: Path, kind: str, entry: dict) -> str | None:
    """Append a link (qa / sheets / visual_checks) to the manifest of the video's render. Returns render_id, or None
    for a video without a manifest (nothing is written then)."""
    man = find_render(project_dir, video)
    if man is None:
        return None
    p = Path(man.pop("_path"))
    man.setdefault("links", {}).setdefault(kind, []).append({"t": now_iso(), **entry})
    write_json(p, man)
    return man["render_id"]
