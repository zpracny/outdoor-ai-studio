"""Media egress policy of Outdoor AI Studio (shared by the Claude Code hooks guard.py and redact.py).

The policy decides which media an AI agent may hand to its model provider. It is technical enforcement in the agent
harness (Claude Code hooks), not an instruction in a prompt. Defaults of the public configuration
(templates/share_scope.example.json):
  - original videos, audio files and audio tracks of finished films: never;
  - contact sheets and single frames: only images inside the folders approved in share_scope.json;
  - every decision and every delivered image is written to the audit log (JSON lines) with provider, tool, media
    type, path, size, SHA-256, decision, reason and result;
  - an image handover is first authorised ("pending", PreToolUse) and then confirmed ("delivered", PostToolUse);
    no record, no handover: a failed write blocks the call or withholds the image (security incident);
  - an error of the policy itself blocks the call (fail closed).

Self-contained on purpose (standard library only): the hooks run as `python -I <file>`, without the toolkit on the
import path. Messages here go to the AI agent, not to the user, and are English only.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

SCHEMA = "oas-share-scope/1"
POLICY_FILES = ("share_scope.json",)
NOTE = "[REDACTED by the Outdoor AI Studio media policy: encoded data removed]"


class PolicyError(Exception):
    """The policy cannot be evaluated (missing or invalid share_scope.json): the caller must block."""


def norm(p: str) -> str:
    """Comparable form of a path: absolute, forward slashes, lower case on Windows, Git Bash /d/... -> d:/..."""
    if not p:
        return ""
    p = str(p).strip().strip('"').strip("'")
    m = re.match(r"^/([a-zA-Z])/(.*)$", p)
    if m and os.name == "nt":
        p = f"{m.group(1)}:/{m.group(2)}"
    # realpath, not abspath: an 8.3 short name (C:/Users/RUNNER~1), a symlink or a junction must not be a second
    # name of a protected or approved folder (found by CI on a Windows runner with a short TEMP path)
    p = os.path.realpath(os.path.expanduser(p)).replace("\\", "/")
    if p.startswith("//?/"):
        p = p[4:]
    return p.lower() if os.name == "nt" else p


def short_name(p: str) -> str:
    """Windows 8.3 short form of an existing path ("" elsewhere or when short names are disabled)."""
    if os.name != "nt" or not p or not os.path.exists(p):
        return ""
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(32768)
        n = ctypes.windll.kernel32.GetShortPathNameW(str(p), buf, len(buf))
        return buf.value.replace("\\", "/").lower() if 0 < n < len(buf) else ""
    except Exception:  # noqa: BLE001 - optional extra variant only
        return ""


# Names that identify the policy and the agent settings in a shell command in any spelling (relative, with
# variables, through another drive letter): a command that mentions them is blocked (P6, found in review).
PROTECTED_MARKERS = ("oas-media-policy", "share_scope.json", ".oas-media-guard.json", ".claude/settings.json",
                     ".claude/settings.local.json")


def _segments(p: str) -> list[str]:
    return [s for s in norm(p).split("/") if s]


def under_pattern(path: str, pattern: str) -> bool:
    """True when path lies in the folder pattern (any depth). '*' in the pattern matches exactly one folder name."""
    ps, pat = _segments(path), _segments(pattern)
    if len(ps) <= len(pat):
        return False
    return all(a == "*" or a == b for a, b in zip(pat, ps))


def under_any(path: str, patterns) -> bool:
    return any(under_pattern(path, pat) or norm(path) == norm(pat) for pat in patterns or [])


def load_scope(path: str | os.PathLike) -> dict:
    try:
        scope = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PolicyError(f"share_scope.json cannot be read: {exc}") from exc
    if not isinstance(scope, dict) or scope.get("schema") != SCHEMA:
        raise PolicyError(f"share_scope.json is not a {SCHEMA} document")
    for key in ("allowed_image_ext", "allowed_image_dirs", "forbidden_media_ext", "audit_log"):
        if key not in scope:
            raise PolicyError(f"share_scope.json misses '{key}'")
    scope["_path"] = str(path)
    scope["_dir"] = str(Path(path).resolve().parent)
    return scope


def file_facts(p: str) -> dict:
    """Size and SHA-256 of a file for the audit (empty when the file cannot be read)."""
    try:
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return {"size": os.path.getsize(p), "sha256": h.hexdigest()}
    except OSError:
        return {}


def _ext(p: str) -> str:
    return os.path.splitext(str(p))[1].lower()


def media_type(p: str, scope: dict) -> str:
    e = _ext(p)
    if e in scope.get("audio_ext", []):
        return "audio"
    if e in scope.get("forbidden_media_ext", []):
        return "video" if e not in scope.get("audio_ext", []) else "audio"
    if e in scope.get("allowed_image_ext", []) or e in scope.get("other_image_ext", []):
        return "image"
    if e in scope.get("forbidden_read_ext", []):
        return "document"
    return "text"


def _rx(scope: dict, key: str, default: str) -> re.Pattern:
    return re.compile(scope.get(key) or default, re.I)


def _media_rx(scope: dict) -> re.Pattern:
    exts = "|".join(re.escape(e.lstrip(".")) for e in scope["forbidden_media_ext"])
    return re.compile(r"\.(" + exts + r")(?![\w])", re.I)


def _protected(scope: dict) -> list[str]:
    """The policy folder itself and the agent settings that load the hooks: never writable by the agent."""
    return [scope["_dir"]] + list(scope.get("protected_paths", []))


def decide(tool: str, ti: dict, scope: dict) -> tuple[str, str, dict]:
    """PreToolUse decision -> (allow|deny, reason, audit facts)."""
    ti = ti or {}
    media = _media_rx(scope)
    if tool == "Read":
        p = ti.get("file_path", "")
        facts = {"path": p, "media_type": media_type(p, scope)}
        if media.search(p):
            return "deny", "audio and video files are never sent to the model provider (share_scope)", facts
        if under_any(p, scope.get("forbidden_roots", [])) or under_any(p, _protected(scope)):
            return "deny", "this folder is protected by the media policy", facts
        e = _ext(p)
        if e in scope.get("forbidden_read_ext", []):
            return "deny", f"{e} files can carry embedded media and are outside the share scope", facts
        if e in scope["allowed_image_ext"] or e in scope.get("other_image_ext", []):
            facts.update(file_facts(p))
            if e not in scope["allowed_image_ext"]:
                return "deny", f"{e} images are outside the share scope", facts
            if not under_any(p, scope["allowed_image_dirs"]):
                return "deny", ("image outside the approved share scope (only contact sheets and frames in the "
                                "approved folders)"), facts
            if facts.get("size", 0) > int(scope.get("max_image_bytes", 8_000_000)):
                return "deny", "image larger than the approved maximum", facts
            approved = scope.get("approved_sha256") or []
            if approved and facts.get("sha256") not in approved:
                return "deny", "image not on the approved SHA-256 list", facts
            return "allow", "image in the approved share scope", facts
        return "allow", "", facts
    if tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        p = ti.get("file_path") or ti.get("notebook_path") or ""
        if under_any(p, _protected(scope)) or norm(p) in {norm(x) for x in _protected(scope)}:
            return "deny", "the media policy and the agent settings cannot be changed by the agent", {"path": p}
        return "allow", "", {"path": p}
    if tool in ("Bash", "PowerShell"):
        c = str(ti.get("command", ""))
        cn = c.replace("\\", "/").lower()
        cm = re.sub(r"/+", "/", cn.replace("\"", "").replace("'", "").replace("`", ""))
        if any(m in cm for m in PROTECTED_MARKERS):
            return "deny", "the media policy folder is protected", {"command": c}
        for prot in _protected(scope):
            pr = norm(prot)
            variants = {pr, str(prot).replace("\\", "/").lower(), short_name(prot)}
            for v in list(variants):
                if os.name == "nt" and len(v) > 2 and v[1] == ":":
                    variants.add("/" + v[0] + v[2:])
            if any(v and v in cm for v in variants):
                return "deny", "the media policy folder is protected", {"command": c}
        if _rx(scope, "encoder_pattern", r"base64").search(c):
            return "deny", "encoding files into text is blocked by the media policy", {"command": c}
        exts = "|".join(re.escape(e.lstrip(".")) for e in scope["forbidden_media_ext"])
        printer = re.compile(r"(\bcat|\btype|get-content|\bgc|\bhead|\btail|\bmore|\bless|\bstrings|\bod|\bhexdump"
                             r"|\bxxd)\s+[^|;&]*\.(" + exts + r")(?![\w])", re.I)
        if printer.search(c):
            return "deny", "printing audio or video files is blocked by the media policy", {"command": c}
        return "allow", "", {"command": c}
    if tool.startswith("mcp__"):
        if any(tool == a or tool.startswith(a.rstrip("*")) and a.endswith("*") for a in scope.get("allowed_mcp", [])):
            return "allow", "MCP tool allowed in share_scope", {}
        return "deny", "MCP tools can pass media to third parties; not allowed in share_scope", {}
    if tool == "WebFetch":
        url = str(ti.get("url", ""))
        if len(url) > int(scope.get("max_url_chars", 2000)):
            return "deny", "URL too long (possible data transfer)", {"url": url[:200]}
        if not scope.get("allow_web", True):
            return "deny", "web access is disabled in share_scope", {"url": url[:200]}
    if tool == "WebSearch" and not scope.get("allow_web", True):
        return "deny", "web access is disabled in share_scope", {}
    return "allow", "", {}


def redact_value(v, scope: dict, hits: list):
    b64 = re.compile(r"[A-Za-z0-9+/]{%d,}={0,2}" % int(scope.get("redact_base64_min", 400)))
    hexr = re.compile(r"\b[0-9a-fA-F]{%d,}\b" % int(scope.get("redact_hex_min", 400)))
    durl = re.compile(r"data:(audio|video|image)/[\w.+-]+;base64,[A-Za-z0-9+/=]{16,}", re.I)
    if isinstance(v, str):
        n = durl.sub(NOTE, v)
        n = b64.sub(NOTE, n)
        n = hexr.sub(NOTE, n)
        if n != v:
            hits.append(len(v) - len(n))
        return n
    if isinstance(v, list):
        return [redact_value(x, scope, hits) for x in v]
    if isinstance(v, dict):
        return {k: redact_value(x, scope, hits) for k, x in v.items()}
    return v


class AuditError(Exception):
    """An audit record could not be written. The caller must not hand over the medium (fail closed)."""


def _rec(scope: dict, fields: dict) -> dict:
    rec = {"t": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "provider": scope.get("provider", "unknown"),
           "agent": scope.get("agent", "unknown")}
    rec.update({k: v for k, v in fields.items() if v is not None})
    return rec


def _append(log: str | os.PathLike, rec: dict) -> None:
    """Append one JSON line and force it to disk. The folder is never created here: a missing audit folder means the
    audit trail is gone or misconfigured, so the call is blocked instead of starting a new, silent log."""
    with open(log, "a", encoding="utf-8", errors="replace") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def record(scope: dict, **fields) -> dict:
    """Write one audit record and return it. Raises AuditError when it cannot be written (P6 RC5: an audit failure
    used to be swallowed, so an approved image could be handed over without any record)."""
    rec = _rec(scope, fields)
    try:
        _append(scope["audit_log"], rec)
    except Exception as exc:  # noqa: BLE001 - every failure means the same: no record
        raise AuditError(f"audit log {scope.get('audit_log')!r} cannot be written: {type(exc).__name__}: {exc}") \
            from exc
    return rec


def incident_logs(scope: dict) -> list[str]:
    """Where a security incident is written, in order: the audit log, a separate incident file in the policy folder
    (helps when only the audit log is locked or read-only) and a file in the temporary folder (helps when the whole
    policy folder is not writable). audit.py reads all of them."""
    import tempfile
    return [str(scope["audit_log"]), str(scope.get("incident_log") or Path(scope["_dir"]) / "media_incidents.jsonl"),
            str(Path(tempfile.gettempdir()) / "oas-media-guard-incidents.jsonl")]


def record_incident(scope: dict, **fields) -> str | None:
    """Record a security incident in the first place that accepts it; returns that path, None when none did (the
    hook then reports it on stderr too). Never raises: the incident handling must not hide the block itself."""
    rec = _rec(scope, dict(fields, event="incident", scope=scope.get("_path")))
    for log in incident_logs(scope):
        try:
            _append(log, rec)
            return log
        except Exception:  # noqa: BLE001 - try the next place
            continue
    return None


def read_log(path: str | os.PathLike) -> list[dict]:
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    out = []
    for ln in lines:
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if isinstance(r, dict):
            out.append(r)
    return out


def authorization(scope: dict, tool_use_id, path: str) -> dict | None:
    """The PreToolUse record that authorised this image handover ("pending"), None when there is none. Matched by
    tool_use_id; without one (older harness) by the path of the latest still unconfirmed authorisation."""
    recs = read_log(scope["audit_log"])
    if tool_use_id:
        for r in reversed(recs):
            if r.get("event") == "pre" and r.get("tool_use_id") == tool_use_id:
                return r if r.get("result") == "pending" else None
        return None
    done = {r.get("auth_t") for r in recs if r.get("event") == "post" and r.get("result") == "delivered"}
    for r in reversed(recs):
        if (r.get("event") == "pre" and r.get("result") == "pending" and r.get("tool_use_id") is None
                and norm(r.get("path", "")) == norm(path) and r.get("t") not in done):
            return r
    return None


def short(d: dict, limit: int = 600) -> dict:
    return {k: (v if len(str(v)) < limit else str(v)[:limit] + "...") for k, v in (d or {}).items()}
