"""media-ingest: catalog media, probe, fingerprint, projection, orientation, capture time."""
from __future__ import annotations

import json
import re
import struct
from pathlib import Path

from .common import (AUDIO_EXT, IMAGE_EXT, SCHEMA_VERSION, TOOL_VERSION, VIDEO_EXT, Logger, file_identity,
                     now_iso, run, tool, write_json)
from .i18n import ids, m as _m, t as _t

_NAME_TIME = re.compile(r"(?:VID_|IMG_|PXL_)?(20\d{2})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})")


def read_exif(path: Path) -> dict:
    """Minimal stdlib EXIF reader (JPEG APP1): DateTimeOriginal, OffsetTimeOriginal, Orientation."""
    out: dict = {}
    try:
        with open(path, "rb") as fh:
            data = fh.read(256 * 1024)
    except OSError:
        return out
    if data[:2] != b"\xff\xd8":
        return out
    i = 2
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            break
        marker = data[i + 1]
        seg_len = struct.unpack(">H", data[i + 2:i + 4])[0]
        if marker == 0xE1 and data[i + 4:i + 10] == b"Exif\x00\x00":
            tiff = data[i + 10:i + 2 + seg_len]
            try:
                out.update(_parse_tiff(tiff))
            except (struct.error, IndexError, ValueError):
                out["exif_error"] = "parse"
            break
        if marker == 0xDA:
            break
        i += 2 + seg_len
    return out


def _parse_tiff(t: bytes) -> dict:
    end = "<" if t[:2] == b"II" else ">"
    res: dict = {}

    def ifd(off: int) -> dict:
        n = struct.unpack(end + "H", t[off:off + 2])[0]
        tags = {}
        for k in range(n):
            e = off + 2 + 12 * k
            tag, typ, cnt = struct.unpack(end + "HHI", t[e:e + 8])
            val = t[e + 8:e + 12]
            if typ == 2:  # ASCII
                raw = val if cnt <= 4 else t[struct.unpack(end + "I", val)[0]:][:cnt]
                tags[tag] = raw.split(b"\x00")[0].decode("ascii", "replace")
            elif typ == 3:
                tags[tag] = struct.unpack(end + "H", val[:2])[0]
            elif typ == 4:
                tags[tag] = struct.unpack(end + "I", val)[0]
        return tags

    ifd0 = ifd(struct.unpack(end + "I", t[4:8])[0])
    if 0x0112 in ifd0:
        res["orientation"] = ifd0[0x0112]
    if 0x0110 in ifd0:
        res["model"] = ifd0[0x0110]
    if 0x8769 in ifd0:
        ex = ifd(ifd0[0x8769])
        if 0x9003 in ex:
            res["datetime_original"] = ex[0x9003]
        if 0x9011 in ex:
            res["offset_time_original"] = ex[0x9011]
    return res


def _exif_to_iso(s: str, offset: str | None) -> str | None:
    m = re.match(r"(\d{4}):(\d{2}):(\d{2}) (\d{2}):(\d{2}):(\d{2})", s or "")
    if not m:
        return None
    iso = "{}-{}-{}T{}:{}:{}".format(*m.groups())
    return iso + (offset or "")


def _name_time(name: str) -> str | None:
    m = _NAME_TIME.search(name)
    return "{}-{}-{}T{}:{}:{}".format(*m.groups()) if m else None


def probe(path: Path) -> dict:
    res = run([tool("ffprobe"), "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
               str(path)], check=False)
    if res.returncode != 0:
        return {"_error": res.stderr.strip()[-500:] or f"rc={res.returncode}"}
    try:
        return json.loads(res.stdout)
    except json.JSONDecodeError as exc:
        return {"_error": f"json: {exc}"}


def _rate(s: str | None) -> float | None:
    if not s or s == "0/0":
        return None
    a, _, b = s.partition("/")
    return float(a) / float(b or 1)


def describe(path: Path, root: Path) -> dict:
    ext = path.suffix.lower()
    mtype = ("video" if ext in VIDEO_EXT else "image" if ext in IMAGE_EXT else "audio" if ext in AUDIO_EXT
             else "unknown")
    rec: dict = {
        "path": str(path.relative_to(root)).replace("\\", "/"),
        "type": mtype,
        "size_bytes": path.stat().st_size,
    }
    if mtype == "unknown":
        rec["probe_status"] = "unsupported"
        return rec
    rec["fingerprint"] = file_identity(path)
    info = probe(path)
    if "_error" in info:
        rec["probe_status"] = "error"
        rec["probe_error"] = info["_error"]
        return rec
    vs = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"
               and not (s.get("disposition") or {}).get("attached_pic")), None)
    aus = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), None)
    rec["meta_tags"] = safe_tags(info)
    if mtype == "audio":
        if aus is None:
            rec["probe_status"] = "error"
            rec["probe_error"] = "no audio stream"
            return rec
        rec.update({"probe_status": "ok", "duration_s": round(float(info.get("format", {}).get("duration", 0.0)), 3),
                    "audio": {"codec": aus.get("codec_name"), "sample_rate": int(aus.get("sample_rate", 0)),
                              "channels": aus.get("channels")}})
        return rec
    if vs is None:
        rec["probe_status"] = "error"
        rec["probe_error"] = "no video/image stream"
        return rec
    w, h = int(vs.get("width", 0)), int(vs.get("height", 0))
    rotation = 0
    projection, proj_conf, proj_ev = "flat", "medium", "no spherical metadata"
    for sd in vs.get("side_data_list", []):
        if "rotation" in sd:
            rotation = int(sd["rotation"])
        if sd.get("side_data_type") == "Spherical Mapping":
            projection, proj_conf, proj_ev = sd.get("projection", "unknown"), "high", "spherical metadata"
    if projection == "flat" and h and abs(w / h - 2.0) < 0.01:
        projection, proj_conf, proj_ev = "equirectangular", "low", "2:1 ratio only - verify visually"
    rec.update({
        "codec": vs.get("codec_name"),
        "dimensions": [w, h],
        "pix_fmt": vs.get("pix_fmt"),
        "color_transfer": vs.get("color_transfer"),
        "rotation": rotation,
        "projection": projection,
        "projection_confidence": proj_conf,
        "projection_evidence": proj_ev,
        "probe_status": "ok",
    })
    if mtype == "video":
        rec["duration_s"] = round(float(info.get("format", {}).get("duration", 0.0)), 3)
        rec["fps"] = _rate(vs.get("avg_frame_rate")) or _rate(vs.get("r_frame_rate"))
        rec["audio"] = None if aus is None else {
            "codec": aus.get("codec_name"), "sample_rate": int(aus.get("sample_rate", 0)),
            "channels": aus.get("channels")}
        tag_utc = (info.get("format", {}).get("tags", {}) or {}).get("creation_time")
        name_t = _name_time(path.name)
        rec["capture_time"] = name_t or tag_utc
        rec["capture_time_source"] = "filename (camera local clock)" if name_t else "container creation_time (UTC)"
        rec["capture_time_utc_tag"] = tag_utc
        rec["time_confidence"] = "medium" if name_t else "low"
    else:
        ex = read_exif(path)
        rec["exif"] = ex
        if ex.get("orientation", 1) not in (1, None):
            rec["exif_orientation"] = ex["orientation"]
        t = _exif_to_iso(ex.get("datetime_original", ""), ex.get("offset_time_original"))
        if t:
            rec["capture_time"], rec["capture_time_source"], rec["time_confidence"] = t, "EXIF DateTimeOriginal", "high"
        else:
            nt = _name_time(path.name)
            rec["capture_time"] = nt
            rec["capture_time_source"] = "filename" if nt else "unknown"
            rec["time_confidence"] = "medium" if nt else "none"
    return rec


_SAFE_TAGS = {"artist", "title", "album", "genre", "composer", "encoder", "handler_name", "make", "model",
              "com.android.manufacturer", "com.android.model", "com.apple.quicktime.make", "com.apple.quicktime.model"}


def safe_tags(info: dict) -> dict:
    """Container/stream tags useful for classification. Location and other personal tags are NOT copied
    (only their presence is recorded)."""
    out: dict = {}
    for src in [info.get("format", {})] + info.get("streams", []):
        for k, v in (src.get("tags") or {}).items():
            kl = k.lower()
            if kl in _SAFE_TAGS:
                out.setdefault(kl, str(v)[:80])
            elif "location" in kl or "gps" in kl:
                out["location"] = "present"
    return out


def make_id(rel_path: str, used: set) -> str:
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(rel_path).stem).strip("_") or "media"
    cand, n = stem, 2
    while cand in used:
        cand, n = f"{stem}_{n}", n + 1
    used.add(cand)
    return cand


def ingest(source_dir: Path, project_dir: Path, log: Logger) -> dict:
    source_dir = Path(source_dir).resolve()
    if not source_dir.is_dir():
        raise SystemExit(_t("ingest.source_missing", path=source_dir))
    files = sorted(p for p in source_dir.rglob("*") if p.is_file())
    used: set = set()
    items, unsupported, errors = [], [], []
    for p in files:
        log.write(f"ingest {p.name}")
        rec = describe(p, source_dir)
        rec["id"] = make_id(rec["path"], used)
        if rec["probe_status"] == "unsupported":
            unsupported.append(rec["path"])
        elif rec["probe_status"] == "error":
            errors.append(rec["path"])
        items.append(rec)
    items.sort(key=lambda r: (r.get("capture_time") or "9999", r["path"]))
    from .classify import classify_media, missing_kinds, summarize_kinds
    tmp_media = {"source_dir": str(source_dir), "media": items}
    classify_media(tmp_media, Path(project_dir), log)
    # 0.3.2 D + E: duplicate sources and possibly incomplete 360 recordings - warnings only, nothing is excluded
    from .duplicates import find_duplicates, summary_lines
    from .sources import profile_outliers, resolution_outliers
    dups = find_duplicates(tmp_media, log)
    outl = resolution_outliers(tmp_media)
    if outl:
        profile_outliers(tmp_media, Path(project_dir), outl, log)
    warn_lines = summary_lines(dups) + [_m("ingest.source_warning", id=w["id"], msg=w["msg"], msg_id=w.get("msg_id"))
                                        for w in outl]
    notes = [_m("ingest.note.capture_time")]
    media = {
        "schema_version": SCHEMA_VERSION, "tool_version": TOOL_VERSION, "created": now_iso(),
        "source_dir": str(source_dir), "media": items,
        "unsupported": unsupported, "errors": errors,
        "kinds": summarize_kinds(tmp_media), "missing_kinds": missing_kinds(tmp_media),
        "duplicates": dups, "source_warnings": warn_lines, "source_warnings_ids": ids(warn_lines),
        "notes": notes, "notes_ids": ids(notes),
    }
    write_json(Path(project_dir) / "media.json", media)
    log.write(_t("ingest.done", n=len(items), unsupported=len(unsupported), errors=len(errors)))
    return media


def verify_originals(media: dict, log: Logger | None = None) -> list[dict]:
    """Re-fingerprint originals and compare against media.json."""
    root = Path(media["source_dir"])
    out = []
    for rec in media["media"]:
        if "fingerprint" not in rec:
            continue
        p = root / rec["path"]
        now = file_identity(p) if p.exists() else None
        out.append({"id": rec["id"], "ok": now == rec["fingerprint"], "missing": now is None})
    if log:
        bad = [o for o in out if not o["ok"]]
        log.write(_t("ingest.verify_originals", ok=len(out) - len(bad), n=len(out)))
    return out
