"""Outdoor AI Studio - removal from an agent workspace (the counterpart of tools/install.py).

Removes only what the installer added and nobody changed since:
  1. Claude Code skills in <workspace>/.claude/skills (SHA-256 recorded by the installer = unchanged)
  2. Codex skills in <workspace>/.agents/skills (same rule)
  3. the media egress policy hooks in <workspace>/.claude/settings.json and an unchanged share_scope.json
Kept: foreign skills, skills changed by the user, other settings and hooks, studio_config.json, projects, audit logs.
Nothing outside the workspace is touched; the toolkit folder itself is not deleted.

Usage: python tools/uninstall.py [--workspace DIR] [--lang en|cs]"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools" / "media_guard"))

from studio import i18n  # noqa: E402
from studio.i18n import t  # noqa: E402


def uninstall(workspace: Path) -> int:
    import install_guard  # tools/media_guard/install_guard.py
    import install_skills  # tools/install_skills.py
    ws = Path(workspace).resolve()
    print(t("uninstall.step_claude"))
    install_skills.uninstall(str(ws / ".claude" / "skills"))
    print("\n" + t("uninstall.step_codex"))
    install_skills.uninstall(str(ws / ".agents" / "skills"))
    print("\n" + t("uninstall.step_guard"))
    try:
        rc = install_guard.uninstall(ws)
    except install_guard.GuardInstallError as exc:
        print(exc)
        return 1
    print("\n" + t("uninstall.done", workspace=ws))
    return rc


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--lang" in argv[:-1]:
        i18n.set_lang(argv[argv.index("--lang") + 1])
    ap = argparse.ArgumentParser(description=t("uninstall.description"))
    ap.add_argument("--workspace", default=str(ROOT))
    ap.add_argument("--lang", choices=list(i18n.LANGS))
    a = ap.parse_args(argv)
    return uninstall(Path(a.workspace))


if __name__ == "__main__":
    sys.exit(main())
