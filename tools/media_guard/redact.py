"""Claude Code PostToolUse hook of the Outdoor AI Studio media policy.

  python -I redact.py --scope <share_scope.json>     (hook input JSON on stdin)

- an approved image read by the Read tool: recorded as "delivered" (path, size, SHA-256) - the image reached the model.
  When its authorisation ("pending", written by guard.py) is missing or differs, or the "delivered" record cannot be
  written, a security incident is recorded (result "unconfirmed") and the output is replaced by a note. The
  replacement is only an attempt: Claude Code 2.1.358 ignores it for an image read by Read (verified live), so the
  image may already have reached the model - the binding barrier is guard.py, which blocks the call when the
  authorisation cannot be recorded, and audit.py reports such a handover as a violation;
- any other tool output: long base64 / hex blobs and data: URLs of media are replaced before the agent sees them, and
  an image produced by a shell command is replaced by a note;
- an error of the filter replaces the whole output (fail closed)."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import policy  # noqa: E402


def emit(new) -> None:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "updatedToolOutput": new}}))


def incident(scope: dict, fields: dict) -> None:
    where = policy.record_incident(scope, **fields)
    print(f"SECURITY INCIDENT of the Outdoor AI Studio media policy: {fields.get('kind')} ({fields.get('reason')}); "
          f"recorded in {where or 'NO FILE - none was writable'}", file=sys.stderr)


def withhold(scope: dict, ids: dict, kind: str, reason: str) -> int:
    """Record the incident (the delivery is unconfirmed) and try to replace the output by a note."""
    incident(scope, dict(ids, kind=kind, stage="post", decision="deny", result="unconfirmed", reason=reason,
                         withhold_attempted=True))
    emit("[Outdoor AI Studio media policy: the image handover could not be audited "
         f"({kind}). SECURITY INCIDENT recorded; this output is withheld where the agent harness allows it. Tell the "
         "user; do not try to read the image another way.]")
    return 0


def main(argv) -> int:
    scope = policy.load_scope(argv[argv.index("--scope") + 1])
    data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
    tool, ti, resp = data.get("tool_name", ""), data.get("tool_input") or {}, data.get("tool_response")
    if tool == "Read":
        p = ti.get("file_path", "")
        if os.path.splitext(p)[1].lower() in scope["allowed_image_ext"]:
            facts = policy.file_facts(p)
            ids = dict(tool=tool, tool_use_id=data.get("tool_use_id"), session_id=data.get("session_id"),
                       media_type="image", path=p, size=facts.get("size"), sha256=facts.get("sha256"))
            auth = policy.authorization(scope, data.get("tool_use_id"), p)
            if auth is None:  # never treat an unaudited handover as audited
                return withhold(scope, ids, "delivery_without_authorization",
                                "no authorisation record (pending) of this image in the audit log")
            if auth.get("sha256") and auth.get("sha256") != facts.get("sha256"):
                return withhold(scope, ids, "changed_after_authorization",
                                "the image differs from the one authorised (SHA-256)")
            try:
                policy.record(scope, event="post", decision="allow", result="delivered", auth_t=auth.get("t"), **ids)
            except policy.AuditError as exc:
                return withhold(scope, ids, "delivery_unaudited", str(exc))
            return 0
    hits, new = [], resp
    image_out = isinstance(resp, dict) and bool(resp.get("isImage"))
    if image_out:
        new = dict(resp, stdout="[REDACTED by the Outdoor AI Studio media policy: image output of a command]",
                   isImage=False)
    new = policy.redact_value(new, scope, hits)
    if hits or image_out:
        fields = dict(tool=tool, tool_use_id=data.get("tool_use_id"), session_id=data.get("session_id"),
                      media_type="image" if image_out else "encoded_data", decision="deny", result="redacted",
                      removed_chars=sum(hits) or None)
        try:
            policy.record(scope, event="post", **fields)
        except policy.AuditError as exc:  # the output stays redacted; the missing record is an incident
            incident(scope, dict(fields, kind="audit_unavailable", stage="post", reason=str(exc)))
        emit(new)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except SystemExit:
        raise
    except Exception as exc:  # fail closed: the agent sees no output at all
        try:
            sc = policy.load_scope(sys.argv[sys.argv.index("--scope") + 1])
            try:
                policy.record(sc, event="post", decision="error", result="redacted", reason=repr(exc))
            except policy.AuditError as aexc:
                incident(sc, {"kind": "audit_unavailable", "stage": "post", "decision": "error",
                              "result": "redacted", "reason": f"{exc!r}; {aexc}"})
        except Exception:  # noqa: BLE001 - the output is hidden below in any case
            pass
        emit(f"[REDACTED by the Outdoor AI Studio media policy: filter error ({type(exc).__name__}), fail closed]")
        sys.exit(0)
