"""Claude Code PreToolUse hook of the Outdoor AI Studio media policy.

  python -I guard.py --scope <share_scope.json>      (hook input JSON on stdin)

Exit 0 = the tool call may run; exit 2 = blocked (the reason goes to the agent on stderr). Every decision is written
to the audit log before the call may run: an approved image is recorded as "pending" (authorised, not yet delivered;
redact.py confirms the delivery). When the record cannot be written, the call is blocked - an image is never handed
over without an audit record. Any error of the policy itself blocks the call (fail closed)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I leaves the script folder off the import path
import policy  # noqa: E402


def main(argv) -> int:
    scope_path = argv[argv.index("--scope") + 1] if "--scope" in argv else None
    if not scope_path:
        raise policy.PolicyError("--scope <share_scope.json> missing in the hook command")
    scope = policy.load_scope(scope_path)
    data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))  # UTF-8 regardless of the code page
    tool, ti = data.get("tool_name", ""), data.get("tool_input") or {}
    decision, reason, facts = policy.decide(tool, ti, scope)
    if decision == "allow" and facts.get("media_type") == "image":
        result = "pending"   # confirmed as "delivered" by the PostToolUse hook
    else:
        result = "blocked" if decision == "deny" else "not_media"
    try:
        policy.record(scope, event="pre", tool=tool, tool_use_id=data.get("tool_use_id"),
                      session_id=data.get("session_id"), media_type=facts.get("media_type"), path=facts.get("path"),
                      size=facts.get("size"), sha256=facts.get("sha256"), decision=decision, reason=reason or None,
                      result=result, input=policy.short(ti) if decision == "deny" or tool not in ("Read",) else None)
    except policy.AuditError as exc:  # no record -> no call, above all no image handover (fail closed)
        policy.record_incident(scope, kind="audit_unavailable", stage="pre", tool=tool,
                               tool_use_id=data.get("tool_use_id"), session_id=data.get("session_id"),
                               media_type=facts.get("media_type"), path=facts.get("path"), decision="deny",
                               result="blocked", reason=str(exc))
        print(f"BLOCKED by the Outdoor AI Studio media policy: the audit record cannot be written ({exc}). Nothing "
              "is handed over without an audit record. Tell the user; do not work around this block.",
              file=sys.stderr)
        return 2
    if decision == "deny":
        print(f"BLOCKED by the Outdoor AI Studio media policy: {reason}. Do not work around this block.",
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except SystemExit:
        raise
    except Exception as exc:  # fail closed: an error of the policy blocks the call and is audited
        try:
            sc = policy.load_scope(sys.argv[sys.argv.index("--scope") + 1])
            try:
                policy.record(sc, event="pre", decision="error", result="blocked", reason=repr(exc))
            except policy.AuditError as aexc:
                policy.record_incident(sc, kind="audit_unavailable", stage="pre", decision="error",
                                       result="blocked", reason=f"{exc!r}; {aexc}")
        except Exception:  # noqa: BLE001 - the call is blocked below in any case
            pass
        print(f"BLOCKED by the Outdoor AI Studio media policy (policy error, fail closed): {exc}", file=sys.stderr)
        sys.exit(2)
