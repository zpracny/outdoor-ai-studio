"""Audit of what an agent session actually handed to the model provider (after the run).

  python tools/media_guard/audit.py <transcript.jsonl> --scope <share_scope.json> [--out audit.json] [--lang en|cs]

Input: a Claude Code session transcript (~/.claude/projects/<...>/<session>.jsonl, also given to hooks as
transcript_path) or the stream-json output of `claude -p --output-format stream-json`.
Every image / document / audio block that reached the model context is listed with tool, path, media type, size and
SHA-256 and compared with share_scope.json; text results with long encoded blobs are listed too.
Each image is also matched (by tool_use_id) with the guard's audit log: it must have been authorised ("pending")
and its delivery confirmed ("delivered"). An image without both records was handed over unaudited - a violation,
never counted as audited. Authorisations without a delivery are listed as pending (the call did not finish).
Security incidents written by the hooks (audit log, incident file, temporary folder) are violations too.
Verdict OK / VIOLATION (exit 0 / 1). A VIOLATION is a security incident: the film must not be called READY.
For Codex sessions (rollout files) see docs/MEDIA_EGRESS.md - the same idea, other format, not automated here."""
from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for p in (str(ROOT), str(HERE)):
    if p not in sys.path:
        sys.path.insert(0, p)
import policy  # noqa: E402
from studio import i18n  # noqa: E402
from studio.i18n import t  # noqa: E402

MEDIA_BLOCKS = {"image", "document", "audio", "input_audio", "input_image", "file", "video"}


def _blocks(c) -> list:
    cont = c.get("content")
    if isinstance(cont, list):
        return cont
    return [{"type": "text", "text": cont if isinstance(cont, str) else ""}]


def audit(transcript: str, scope: dict) -> dict:
    b64 = re.compile(r"[A-Za-z0-9+/]{%d,}={0,2}" % int(scope.get("redact_base64_min", 400)))
    uses, items, violations, blobs, sessions = {}, [], [], [], set()
    with open(transcript, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if not isinstance(e, dict):
                continue
            sid = e.get("sessionId") or e.get("session_id")
            if isinstance(sid, str) and sid:
                sessions.add(sid)
            msg = e.get("message") if isinstance(e.get("message"), dict) else {}
            content = msg.get("content") if isinstance(msg.get("content"), list) else []
            for c in content:
                if not isinstance(c, dict):
                    continue
                if c.get("type") == "tool_use":
                    uses[c.get("id")] = (c.get("name"), c.get("input") or {})
                    continue
                if c.get("type") in MEDIA_BLOCKS:  # media directly in a message (e.g. pasted by the user)
                    blocks, name, inp = [c], None, {}
                elif c.get("type") == "tool_result":
                    blocks = _blocks(c)
                    name, inp = uses.get(c.get("tool_use_id"), (None, {}))
                else:
                    continue
                for b in blocks:
                    bt = b.get("type") if isinstance(b, dict) else None
                    if bt in MEDIA_BLOCKS:
                        src = b.get("source") or {}
                        try:
                            raw = base64.b64decode(src.get("data", "") or "", validate=False)
                        except (binascii.Error, ValueError):
                            raw = b""
                        path = inp.get("file_path", "")
                        it = {"provider": scope.get("provider"), "tool": name, "tool_use_id": c.get("tool_use_id"),
                              "media_type": "image" if bt in ("image", "input_image") else bt,
                              "mime": src.get("media_type"), "path": path, "size": len(raw),
                              "sha256": hashlib.sha256(raw).hexdigest()}
                        ok = (it["media_type"] == "image" and name == "Read"
                              and os.path.splitext(path)[1].lower() in scope["allowed_image_ext"]
                              and policy.under_any(path, scope["allowed_image_dirs"])
                              and (not scope.get("approved_sha256")
                                   or policy.file_facts(path).get("sha256") in scope["approved_sha256"]))
                        it["decision"] = "in_scope" if ok else "outside_scope"
                        items.append(it)
                        if not ok:
                            violations.append(dict(it, reason="medium outside the share scope"))
                    elif bt == "text" and b64.search(b.get("text", "") or ""):
                        blobs.append({"tool": name, "tool_use_id": c.get("tool_use_id"),
                                      "chars": max(len(m) for m in b64.findall(b.get("text", "")))})
    for bl in blobs:
        violations.append(dict(bl, reason="encoded blob reached the model (redaction failed)"))
    guard = policy.read_log(scope["audit_log"])


    def this_session(r: dict) -> bool:  # records of other sessions do not belong to this audit; unknown ones do
        return not sessions or not r.get("session_id") or r.get("session_id") in sessions

    incidents, other_incidents = [], 0  # each incident is written to exactly one of these files
    for f in dict.fromkeys(policy.incident_logs(scope)):
        for r in policy.read_log(f):
            if r.get("event") == "incident" and (not r.get("scope")
                                                 or policy.norm(r["scope"]) == policy.norm(scope["_path"])):
                if this_session(r):
                    incidents.append(r)
                else:
                    other_incidents += 1
    auth = {g.get("tool_use_id"): g for g in guard
            if g.get("event") == "pre" and g.get("result") == "pending" and g.get("tool_use_id")}
    delivered = {g.get("tool_use_id") for g in guard
                 if g.get("event") == "post" and g.get("result") == "delivered" and g.get("tool_use_id")}
    for it in items:
        tid = it.get("tool_use_id")
        it["authorized"], it["delivery_recorded"] = tid in auth, tid in delivered
        if it["decision"] == "in_scope" and not (it["authorized"] and it["delivery_recorded"]):
            it["decision"] = "unaudited"
            violations.append(dict(it, reason="image reached the model without " + (
                "an authorisation record" if not it["authorized"] else "a delivery record") + " in the audit log"))
    in_transcript = {it.get("tool_use_id") for it in items}
    pending = [g for tid, g in auth.items() if tid not in delivered and tid not in in_transcript and this_session(g)]
    audit_failures = [r for r in incidents if r.get("stage") == "pre"]
    for r in incidents:
        if r.get("stage") != "pre":  # a failure after the call: the handover was not audited
            violations.append(dict(r, reason=f"security incident of the guard: {r.get('kind')}"))
    by_type: dict = {}
    for it in items:
        by_type[it["media_type"]] = by_type.get(it["media_type"], 0) + 1
    return {"transcript": transcript, "scope": scope.get("_path"), "media_items": len(items),
            "in_scope": sum(1 for i in items if i["decision"] == "in_scope"), "by_type": by_type,
            "guard_records": len(guard), "guard_blocked": sum(1 for g in guard if g.get("result") == "blocked"),
            "guard_errors": sum(1 for g in guard if g.get("decision") == "error"),
            "redactions": sum(1 for g in guard if g.get("result") == "redacted"),
            "pending": pending, "incidents": len(incidents) - len(audit_failures), "audit_failures": len(audit_failures),
            "incidents_other_sessions": other_incidents, "sessions": sorted(sessions),
            "violations": violations, "verdict": "VIOLATION" if violations else "OK", "items": items}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--lang" in argv[:-1]:
        i18n.set_lang(argv[argv.index("--lang") + 1])
    ap = argparse.ArgumentParser(description=t("guard.audit_description"))
    ap.add_argument("transcript")
    ap.add_argument("--scope", required=True)
    ap.add_argument("--out")
    ap.add_argument("--lang", choices=list(i18n.LANGS))
    a = ap.parse_args(argv)
    try:
        scope = policy.load_scope(a.scope)
    except policy.PolicyError as exc:
        print(t("guard.scope_error", error=exc))
        return 2
    res = audit(a.transcript, scope)
    if a.out:
        Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(t("guard.audit_summary", verdict=res["verdict"], n=res["media_items"], ok=res["in_scope"],
            v=len(res["violations"]), blocked=res["guard_blocked"], redacted=res["redactions"],
            errors=res["guard_errors"], pending=len(res["pending"]), incidents=res["incidents"],
            audit_failures=res["audit_failures"]))
    return 0 if res["verdict"] == "OK" else 1


if __name__ == "__main__":
    sys.exit(main())
