"""video-vision support: timed contact sheets of 360 clips (several yaw views per sample) and photos.

The sheets are for real visual inspection by the agent/user. This module does not judge aesthetics."""
from __future__ import annotations

import shutil
from pathlib import Path

from .common import font_file, Logger, ff_escape, run, tool, vfov_from_hfov, write_json, now_iso
from .i18n import t as _t

DEFAULT_YAWS = [0, 60, 120, 180, -120, -60]
TILE_W, TILE_H, HFOV = 320, 180, 100


def _font() -> str:
    return ff_escape(font_file())


def clip_rows(src: Path, out_dir: Path, step_s: float, yaws: list[int], log: Logger,
              hwaccel: str | None = "qsv", pitch: float = 0.0) -> list[Path]:
    """One PNG row per sample: equirect thumbnail + N flat views, labelled with time and yaw."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("row_*.png"):
        old.unlink()
    vfov = vfov_from_hfov(HFOV, TILE_W, TILE_H)
    n = len(yaws)
    font = _font()
    sel = f"[0:v]select='isnan(prev_selected_t)+gte(t-prev_selected_t\\,{step_s})'"
    if n == 0:  # flat (non-360) video: one labelled frame per row
        parts = [sel + f",scale=640:360:force_original_aspect_ratio=decrease,pad=640:360:(ow-iw)/2:(oh-ih)/2,"
                 f"drawtext=fontfile='{font}':text='t=%{{eif\\:t\\:d}}s':x=4:y=4:fontsize=20:"
                 "fontcolor=yellow:box=1:boxcolor=black@0.6[row]"]
        return _run_rows(src, out_dir, parts, log, hwaccel, step_s, yaws, pitch)
    parts = [sel + f",scale=3840:1920,split={n + 1}[eq]" + "".join(f"[s{i}]" for i in range(n))]
    parts.append(f"[eq]scale=360:180,drawtext=fontfile='{font}':text='t=%{{eif\\:t\\:d}}s':"
                 f"x=4:y=4:fontsize=20:fontcolor=yellow:box=1:boxcolor=black@0.6[e]")
    for i, yaw in enumerate(yaws):
        parts.append(f"[s{i}]v360=e:flat:yaw={yaw}:pitch={pitch}:h_fov={HFOV}:v_fov={vfov:.3f}:"
                     f"w={TILE_W}:h={TILE_H},drawtext=fontfile='{font}':text='yaw {yaw}':x=4:y=4:"
                     f"fontsize=18:fontcolor=white:box=1:boxcolor=black@0.6[v{i}]")
    parts.append("[e]" + "".join(f"[v{i}]" for i in range(n)) + f"hstack=inputs={n + 1}[row]")
    return _run_rows(src, out_dir, parts, log, hwaccel, step_s, yaws, pitch)


def _run_rows(src, out_dir, parts, log, hwaccel, step_s, yaws, pitch) -> list[Path]:
    args = [tool("ffmpeg"), "-v", "error", "-y", "-skip_frame", "nokey"]
    if hwaccel:
        args += ["-hwaccel", hwaccel]
    args += ["-i", str(src), "-filter_complex", ";".join(parts), "-map", "[row]", "-fps_mode", "vfr",
             str(out_dir / "row_%04d.png")]
    try:
        run(args, log)
    except RuntimeError:
        if not hwaccel:
            raise
        log.write(_t("contact.hwaccel_failed"))
        return clip_rows(src, out_dir, step_s, yaws, log, hwaccel=None, pitch=pitch)
    return sorted(out_dir.glob("row_*.png"))


def pages(rows: list[Path], out_prefix: Path, rows_per_page: int, log: Logger) -> list[Path]:
    out = []
    for p, start in enumerate(range(0, len(rows), rows_per_page)):
        chunk = rows[start:start + rows_per_page]
        dst = Path(f"{out_prefix}_p{p + 1:02d}.jpg")
        args = [tool("ffmpeg"), "-v", "error", "-y"]
        for r in chunk:
            args += ["-i", str(r)]
        if len(chunk) == 1:
            args += ["-frames:v", "1", "-q:v", "3", str(dst)]
        else:
            args += ["-filter_complex", "".join(f"[{i}:v]" for i in range(len(chunk))) +
                     f"vstack=inputs={len(chunk)}", "-frames:v", "1", "-q:v", "3", str(dst)]
        run(args, log, quiet=True)
        out.append(dst)
    return out


PHOTO_TILE_W, PHOTO_TILE_H, PHOTO_COLS, PHOTO_ROWS_PER_PAGE = 400, 300, 6, 6


def _photo_tile(src: Path, dst: Path, label: str, log: Logger) -> bool:
    """One 400x300 tile in rgb24: the WHOLE photo scaled to fit (no crop), black padding, label.
    FFmpeg applies the EXIF orientation of JPEG on decoding (verified with FFmpeg 9.1), so portrait photos
    stored as landscape + orientation tag come out upright. False = the file could not be decoded."""
    font = _font()
    vf = (f"scale={PHOTO_TILE_W}:{PHOTO_TILE_H}:force_original_aspect_ratio=decrease:flags=lanczos,"
          f"pad={PHOTO_TILE_W}:{PHOTO_TILE_H}:(ow-iw)/2:(oh-ih)/2:color=black,format=rgb24,"
          f"drawtext=fontfile='{font}':text='{ff_escape(label)}':x=4:y=4:fontsize=16:fontcolor=yellow:box=1:"
          "boxcolor=black@0.6")
    try:
        run([tool("ffmpeg"), "-v", "error", "-y", "-i", str(src), "-vf", vf, "-frames:v", "1", "-pix_fmt", "rgb24",
             str(dst)], log, quiet=True)
        return dst.exists() and dst.stat().st_size > 0
    except RuntimeError as exc:
        log.write(_t("contact.photo_decode_failed", name=src.name, err=str(exc).splitlines()[-1][:120]))
        return False


def _placeholder_tile(dst: Path, label: str, log: Logger) -> None:
    font = _font()
    run([tool("ffmpeg"), "-v", "error", "-y", "-f", "lavfi", "-i",
         f"color=c=0x402020:s={PHOTO_TILE_W}x{PHOTO_TILE_H}:d=1", "-vf",
         f"format=rgb24,drawtext=fontfile='{font}':text='{ff_escape(label)}':x=4:y=4:fontsize=16:fontcolor=yellow,"
         f"drawtext=fontfile='{font}':text='{ff_escape(_t('contact.tile_cannot_decode'))}':x=4:y=140:fontsize=24:"
         "fontcolor=white",
         "-frames:v", "1", "-pix_fmt", "rgb24", str(dst)], log, quiet=True)


def _compose(tiles: list[Path], cols: int, dst: Path, log: Logger) -> tuple[int, int]:
    """All tiles of one page in ONE filter graph (xstack with explicit inputs). The old image2 sequence + `tile`
    re-initialised the graph whenever the pixel format of the tiles changed (JPG / PNG rgba / 360 JPG) and kept
    only the last tile (field test T04)."""
    n = len(tiles)
    rows = (n + cols - 1) // cols
    w, h = min(n, cols) * PHOTO_TILE_W, rows * PHOTO_TILE_H
    args = [tool("ffmpeg"), "-v", "error", "-y"]
    for t in tiles:
        args += ["-i", str(t)]
    if n == 1:
        args += ["-vf", "format=yuvj444p"]
    else:
        lay = "|".join(f"{(k % cols) * PHOTO_TILE_W}_{(k // cols) * PHOTO_TILE_H}" for k in range(n))
        args += ["-filter_complex", "".join(f"[{k}:v]" for k in range(n)) +
                 f"xstack=inputs={n}:layout={lay}:fill=black,format=yuvj444p"]
    args += ["-frames:v", "1", "-q:v", "3", str(dst)]
    run(args, log, quiet=True)
    return w, h


def _image_size(path: Path) -> tuple[int, int] | None:
    res = run([tool("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
               "-of", "csv=p=0", str(path)], check=False)
    try:
        w, h = (int(x) for x in res.stdout.strip().split(",")[:2])
        return w, h
    except ValueError:
        return None


def photo_sheet(media: dict, out_path: Path, log: Logger, cols: int = PHOTO_COLS,
                rows_per_page: int = PHOTO_ROWS_PER_PAGE) -> dict | None:
    """Contact sheet(s) of all photos (0.3.2). One page = cols x rows_per_page tiles; more photos -> more pages
    (<stem>_p02.jpg ...; the first page keeps the name `out_path`). Every page is checked: its size must match the
    number of tiles, otherwise RuntimeError (never a silently incomplete sheet). Returns
    {sheets[], photos{id: {sheet, cell, kind, decoded}}, failed[], tiles}."""
    root = Path(media["source_dir"])
    photos = [m for m in media["media"] if m["type"] == "image" and m["probe_status"] == "ok"]
    if not photos:
        return None
    tmp = out_path.parent / "_photo_tiles"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    per_page = cols * rows_per_page
    info: dict = {"sheets": [], "photos": {}, "failed": [], "tiles": [PHOTO_TILE_W, PHOTO_TILE_H], "cols": cols}
    try:
        tiles = []
        for i, m in enumerate(photos):
            t = tmp / f"{i:04d}.png"
            label = m["id"] + (" · 360°" if m.get("kind") == "photo_360" else "")
            ok = _photo_tile(root / m["path"], t, label, log)
            if not ok:
                _placeholder_tile(t, m["id"], log)
                info["failed"].append(m["id"])
            tiles.append((m, t, ok))
        for p, start in enumerate(range(0, len(tiles), per_page)):
            chunk = tiles[start:start + per_page]
            dst = out_path if p == 0 else out_path.with_name(f"{out_path.stem}_p{p + 1:02d}{out_path.suffix}")
            w, h = _compose([t for _, t, _ in chunk], cols, dst, log)
            got = _image_size(dst)
            if got != (w, h):
                raise RuntimeError(_t("contact.photo_sheet_size", sheet=dst.name, got=got, expected=(w, h), n=len(chunk)))
            info["sheets"].append(dst.name)
            for k, (m, _, ok) in enumerate(chunk):
                info["photos"][m["id"]] = {"sheet": dst.name, "cell": [k // cols + 1, k % cols + 1],
                                           "kind": m.get("kind"), "decoded": ok}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if info["failed"]:
        log.write(_t("contact.photo_sheets_failed", photos=len(photos), pages=len(info["sheets"]), failed=len(info["failed"])))
    else:
        log.write(_t("contact.photo_sheets", photos=len(photos), pages=len(info["sheets"])))
    return info


def contact_all(media: dict, project_dir: Path, log: Logger, step_s: float = 4.0, rows_per_page: int = 8,
                only: list[str] | None = None, hwaccel: str | None = "qsv") -> dict:
    root = Path(media["source_dir"])
    cdir = Path(project_dir) / "analysis" / "contact"
    cdir.mkdir(parents=True, exist_ok=True)
    index = {"created": now_iso(), "step_s": step_s, "tile": [TILE_W, TILE_H], "hfov": HFOV,
             "yaws": DEFAULT_YAWS, "clips": {}}
    for m in media["media"]:
        if m["type"] != "video" or m["probe_status"] != "ok":
            continue
        if only and m["id"] not in only:
            continue
        log.write(f"contact {m['id']}")
        if m.get("projection") == "equirectangular":
            rows = clip_rows(root / m["path"], cdir / "_rows" / m["id"], step_s, DEFAULT_YAWS, log, hwaccel)
        else:
            rows = clip_rows(root / m["path"], cdir / "_rows" / m["id"], step_s, [], log, hwaccel)
        sheets = pages(rows, cdir / m["id"], rows_per_page, log)
        index["clips"][m["id"]] = {"rows": len(rows), "sheets": [s.name for s in sheets]}
    ps = photo_sheet(media, cdir / "photos.jpg", log)
    if ps:
        index["photos_sheet"] = ps["sheets"][0]
        index["photos_sheets"] = ps["sheets"]
        index["photos"] = ps["photos"]
        if ps["failed"]:
            index["photos_failed"] = ps["failed"]
    shutil.rmtree(cdir / "_rows", ignore_errors=True)
    write_json(cdir / "index.json", index)
    return index
