"""Install, check or remove the media egress policy (Claude Code hooks) in an agent workspace.

  python tools/media_guard/install_guard.py --workspace DIR [--projects-dir DIR] [--status | --uninstall] [--lang en|cs]

Install (safe to repeat):
  - <workspace>/.claude/oas-media-policy/share_scope.json from templates/share_scope.example.json, filled with the
    projects folder, the source folders of studio_config.json (originals: never readable) and the policy folder;
    an existing share_scope.json is kept (it may contain the owner's approvals);
  - PreToolUse (guard.py) and PostToolUse (redact.py) hooks merged into <workspace>/.claude/settings.json; other
    settings and other hooks are kept, the previous file is backed up as settings.json.bak-<time>;
  - a manifest .oas-media-guard.json records what was written.
Uninstall removes only our hook entries and an unchanged share_scope.json; the audit log is always kept.
Codex: no equivalent is installed - its code-mode helpers audio()/image() bypass hooks (docs/MEDIA_EGRESS.md)."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from studio import config, i18n  # noqa: E402
from studio.i18n import t  # noqa: E402

HERE = Path(__file__).resolve().parent
TEMPLATE = ROOT / "templates" / "share_scope.example.json"
POLICY_DIR = Path(".claude") / "oas-media-policy"
MANIFEST = ".oas-media-guard.json"
OURS = ("media_guard/guard.py", "media_guard/redact.py")


class GuardInstallError(Exception):
    pass


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _posix(p) -> str:
    return Path(p).resolve().as_posix()


def _commands(scope: Path) -> dict:
    py = Path(sys.executable).as_posix()  # absolute interpreter: a missing "python" on PATH must not disable the hooks
    return {ev: f'"{py}" -I "{(HERE / f).as_posix()}" --scope "{_posix(scope)}"'
            for ev, f in (("PreToolUse", "guard.py"), ("PostToolUse", "redact.py"))}


def _is_ours(entry) -> bool:
    return isinstance(entry, dict) and any(
        any(o in str(h.get("command", "")).replace("\\", "/") for o in OURS)
        for h in entry.get("hooks", []) if isinstance(h, dict))


def _load_settings(f: Path) -> dict:
    if not f.exists():
        return {}
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise GuardInstallError(t("guard.settings_invalid", path=f, error=exc)) from exc
    if not isinstance(data, dict):
        raise GuardInstallError(t("guard.settings_invalid", path=f, error="not a JSON object"))
    return data


def _write_settings(f: Path, data: dict, stamp: str) -> None:
    if f.exists():
        shutil.copyfile(f, f.with_name(f"{f.name}.bak-{stamp}"))
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def fill_template(workspace: Path, projects_dir: Path | None, policy_dir: Path) -> dict:
    tpl = TEMPLATE.read_text(encoding="utf-8")
    pd = _posix(projects_dir) if projects_dir else None
    rep = {"{workspace}": _posix(workspace), "{policy_dir}": _posix(policy_dir)}
    scope = json.loads(tpl)
    text = json.dumps(scope)
    for k, v in rep.items():
        text = text.replace(k, v)
    scope = json.loads(text)
    if pd:
        scope["allowed_image_dirs"] = [d.replace("{projects_dir}", pd) for d in scope["allowed_image_dirs"]]
    else:  # without a projects folder no image is approved until the owner adds folders
        scope["allowed_image_dirs"] = []
    try:
        scope["forbidden_roots"] = sorted({_posix(s) for s in config.sources_dirs()} | set(scope["forbidden_roots"]))
    except SystemExit:
        pass
    return scope


def install(workspace: Path, projects_dir: Path | None = None) -> int:
    workspace = Path(workspace).resolve()
    if projects_dir is None:
        projects_dir = config.projects_dir(required=False)
    pol = workspace / POLICY_DIR
    scope_f = pol / "share_scope.json"
    settings_f = workspace / ".claude" / "settings.json"
    settings = _load_settings(settings_f)  # invalid settings = stop before anything is written
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    pol.mkdir(parents=True, exist_ok=True)
    if scope_f.exists():
        print(t("guard.scope_kept", path=scope_f))
    else:
        scope = fill_template(workspace, projects_dir, pol)
        scope_f.write_text(json.dumps(scope, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(t("guard.scope_written", path=scope_f))
        if not scope["allowed_image_dirs"]:
            print(t("guard.no_projects_dir"))
    hooks = settings.setdefault("hooks", {})
    cmds = _commands(scope_f)
    changed = False
    for ev, cmd in cmds.items():
        entries = [e for e in hooks.get(ev, []) if not _is_ours(e)]
        ours = {"matcher": ".*", "hooks": [{"type": "command", "command": cmd, "timeout": 30}]}
        new = entries + [ours]
        if hooks.get(ev) != new:
            hooks[ev] = new
            changed = True
    if changed:
        _write_settings(settings_f, settings, stamp)
        print(t("guard.hooks_written", path=settings_f))
    else:
        print(t("guard.hooks_unchanged", path=settings_f))
    (pol / MANIFEST).write_text(json.dumps({"tool": "Outdoor AI Studio", "source": ROOT.as_posix(),
                                            "installed": datetime.now().astimezone().isoformat(timespec="seconds"),
                                            "share_scope_sha256": _sha(scope_f), "settings": settings_f.as_posix(),
                                            "commands": cmds}, ensure_ascii=False, indent=1) + "\n",
                                encoding="utf-8")
    print(t("guard.installed", audit=pol / "media_audit.jsonl"))
    return 0


def status(workspace: Path) -> dict:
    workspace = Path(workspace).resolve()
    pol = workspace / POLICY_DIR
    settings = _load_settings(workspace / ".claude" / "settings.json")
    hooks = settings.get("hooks", {})
    st = {"share_scope": (pol / "share_scope.json").exists(),
          "pre_hook": any(_is_ours(e) for e in hooks.get("PreToolUse", [])),
          "post_hook": any(_is_ours(e) for e in hooks.get("PostToolUse", [])),
          "audit_log": (pol / "media_audit.jsonl").exists()}
    st["active"] = st["share_scope"] and st["pre_hook"] and st["post_hook"]
    return st


def uninstall(workspace: Path) -> int:
    workspace = Path(workspace).resolve()
    pol = workspace / POLICY_DIR
    settings_f = workspace / ".claude" / "settings.json"
    settings = _load_settings(settings_f)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    hooks = settings.get("hooks", {})
    removed = 0
    for ev in list(hooks):
        keep = [e for e in hooks[ev] if not _is_ours(e)]
        removed += len(hooks[ev]) - len(keep)
        if keep:
            hooks[ev] = keep
        else:
            del hooks[ev]
    if removed:
        if not hooks:
            settings.pop("hooks", None)
        _write_settings(settings_f, settings, stamp)
    print(t("guard.hooks_removed", n=removed, path=settings_f))
    man = {}
    try:
        man = json.loads((pol / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    scope_f = pol / "share_scope.json"
    if scope_f.exists():
        if man.get("share_scope_sha256") == _sha(scope_f):
            scope_f.unlink()
            print(t("guard.scope_removed", path=scope_f))
        else:
            print(t("guard.scope_changed_kept", path=scope_f))
    (pol / MANIFEST).unlink(missing_ok=True)
    if (pol / "media_audit.jsonl").exists():
        print(t("guard.audit_kept", path=pol / "media_audit.jsonl"))
    elif pol.exists() and not any(pol.iterdir()):
        pol.rmdir()
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--lang" in argv[:-1]:
        i18n.set_lang(argv[argv.index("--lang") + 1])
    ap = argparse.ArgumentParser(description=t("guard.description"))
    ap.add_argument("--workspace", default=str(ROOT))
    ap.add_argument("--projects-dir")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--uninstall", action="store_true")
    ap.add_argument("--lang", choices=list(i18n.LANGS))
    a = ap.parse_args(argv)
    try:
        if a.status:
            st = status(Path(a.workspace))
            print(json.dumps(st))
            return 0 if st["active"] else 1
        if a.uninstall:
            return uninstall(Path(a.workspace))
        return install(Path(a.workspace), Path(a.projects_dir) if a.projects_dir else None)
    except GuardInstallError as exc:
        print(exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
