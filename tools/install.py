"""Outdoor AI Studio - installation for a new user (Windows 11; other systems unverified).

Steps (safe to repeat; nothing is installed into the system, no administrator rights):
  1. checks Python, FFmpeg / ffprobe, filters, QSV (studio/doctor.py) - missing FFmpeg = stop with instructions
  2. configuration studio_config.json in the tool folder - created only if NO configuration exists yet,
     an existing one is never changed
  3. skills for Claude Code into <workspace>/.claude/skills (other skills of the same name are not touched)
  4. optionally (--codex) skills for Codex into <workspace>/.agents/skills - prepared, not verified in practice
  5. media egress policy for Claude Code (tools/media_guard): hooks in <workspace>/.claude/settings.json and the
     share scope <workspace>/.claude/oas-media-policy/share_scope.json - originals and audio are never sent, images
     only from the approved folders, every attachment audited (--no-media-guard: skip, not recommended)
  6. prints the next steps (QUICKSTART.md)
Removal: python tools/uninstall.py --workspace DIR

Messages in English by default; --lang cs (or OAS_LANG=cs) = Czech, and a new configuration then gets "language": "cs".

Usage: python tools/install.py [--workspace DIR] [--projects-dir DIR] [--codex] [--no-claude] [--force-skills]
                               [--no-media-guard] [--lang en|cs]"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from studio import config, i18n  # noqa: E402
from studio.doctor import check, text  # noqa: E402
from studio.i18n import t  # noqa: E402


def default_projects_dir() -> Path:
    det = config.detect_projects_dir()
    return Path(det) if det else Path.home() / "OutdoorAIStudio" / "projekty"


def install(workspace: Path, projects_dir: Path | None = None, codex: bool = False, claude: bool = True,
            force_skills: bool = False, qsv_test: bool = True, lang: str | None = None,
            media_guard: bool = True) -> int:
    """lang: language of the messages AND of a NEW configuration ("language"); None = OAS_LANG / default (en).
    An explicit --lang is written into the new studio_config.json only when given (otherwise the key stays out)."""
    print(t("install.step_env"))
    rep = check(qsv_test)
    print(text(rep))
    if rep["blockers"]:
        print("\n" + t("install.stopped"))
        ffmpeg_ids = {"config.tool_not_in_path", "config.tool_missing_configured", "doctor.tool_fails"}
        if any(x.get("id") in ffmpeg_ids for x in rep.get("blockers_ids", [])) or \
                any("ffmpeg" in b.lower() or "ffprobe" in b.lower() for b in rep["blockers"]):
            print(t("install.ffmpeg_hint"))
        return 1

    print("\n" + t("install.step_config"))
    existing = config.config_path()
    if existing:
        print(t("install.config_existing", path=existing))
        if projects_dir:
            print(t("install.projects_dir_ignored"))
    else:
        pd = Path(projects_dir) if projects_dir else default_projects_dir()
        pd.mkdir(parents=True, exist_ok=True)
        qsv_ok = (rep.get("hardware_acceleration") or {}).get("encode_test")
        _, msg = config.init_file(config.ROOT / config.CONFIG_NAME,
                                  {"projects_dir": str(pd.resolve()), "hwaccel": None if qsv_ok else "none",
                                   "language": lang})
        print(msg)
        print(t("install.projects_dir", path=pd.resolve()) if qsv_ok else t("install.projects_dir_no_qsv", path=pd.resolve()))

    import install_skills  # tools/install_skills.py
    rc = 0
    print("\n" + t("install.step_claude"))
    if claude:
        rc = max(rc, install_skills.main(str(Path(workspace) / ".claude" / "skills"), force_skills, agent="claude"))
    else:
        print(t("install.skipped_no_claude"))
    print("\n" + t("install.step_codex"))
    if codex:
        rc = max(rc, install_skills.main(str(Path(workspace) / ".agents" / "skills"), force_skills, agent="codex"))
    else:
        print(t("install.skipped_codex"))
    print("\n" + t("install.step_guard"))
    if claude and media_guard:
        sys.path.insert(0, str(ROOT / "tools" / "media_guard"))
        import install_guard  # tools/media_guard/install_guard.py
        try:
            rc = max(rc, install_guard.install(Path(workspace)))  # projects folder from the configuration (step 2)
        except install_guard.GuardInstallError as exc:
            print(exc)
            rc = max(rc, 1)
    else:
        print(t("install.skipped_guard"))
    if codex:
        print(t("install.guard_codex_note"))
    print("\n" + t("install.done", workspace=Path(workspace).resolve()))
    if rc == 2:
        print(t("install.skills_skipped_warning"))
    return rc


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    lang = None
    if "--lang" in argv[:-1]:  # the language must be known before the help texts are built
        lang = argv[argv.index("--lang") + 1]
    lang = next((x.split("=", 1)[1] for x in argv if x.startswith("--lang=")), lang)
    try:
        i18n.set_lang(lang if lang in i18n.LANGS else None)
        i18n.lang()
    except SystemExit as exc:
        print(exc.code)
        return 1
    ap = argparse.ArgumentParser(description=t("install.description"))
    ap.add_argument("--workspace", default=str(ROOT), help=t("install.help.workspace"))
    ap.add_argument("--projects-dir", help=t("install.help.projects_dir"))
    ap.add_argument("--codex", action="store_true", help=t("install.help.codex"))
    ap.add_argument("--no-claude", action="store_true")
    ap.add_argument("--force-skills", action="store_true", help=t("install.help.force_skills"))
    ap.add_argument("--no-qsv-test", action="store_true")
    ap.add_argument("--no-media-guard", action="store_true", help=t("install.help.no_media_guard"))
    ap.add_argument("--lang", choices=list(i18n.LANGS), help=t("install.help.lang"))
    a = ap.parse_args(argv)
    try:
        return install(Path(a.workspace), Path(a.projects_dir) if a.projects_dir else None, a.codex,
                       not a.no_claude, a.force_skills, not a.no_qsv_test, a.lang, not a.no_media_guard)
    except SystemExit as exc:
        if isinstance(exc.code, str):
            print(t("install.error"), exc.code)
            return 1
        raise


if __name__ == "__main__":
    sys.exit(main())
