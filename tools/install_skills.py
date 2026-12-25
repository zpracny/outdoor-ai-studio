"""Install the Outdoor AI Studio skills for Claude Code (verified) or Codex (skill installation verified with Codex CLI 0.179.0).

Single source of truth: skills/<name>/SKILL.md in this toolkit - canonical English (P3); SKILL.cs.md next to it is
a controlled Czech translation that is never installed (tools/check_translations.py keeps both in step).
Placeholders {CLI} and {R} are expanded here and the common context block skills/_common.md is appended, so the
source and the installed skill cannot drift apart. The language the agent speaks comes from the user profile,
not from the language of the skills.

Safe to run repeatedly. The target folder keeps a manifest (.outdoor-ai-studio-skills.json) with the SHA-256 of
every SKILL.md this installer wrote, so it can tell its own unmodified files from changes made by the user:
- identical installed skill                         -> left alone ("unchanged")
- our skill, unchanged since our last installation  -> updated
- our skill, CHANGED by the user since then         -> NOT touched, warning + exit code 2 (--force: replace, backup kept)
- our skill from an installation without manifest   -> updated, previous file kept as SKILL.md.bak-<time> + warning
- any OTHER skill of the same name                  -> NOT touched, warning + exit code 2 (--force: replace, backup kept)

Usage: python tools/install_skills.py [--agent claude|codex] [--force] [--dry-run] <target skills directory>
       Claude Code: <workspace>/.claude/skills   Codex: <workspace>/.agents/skills (check the current Codex docs)"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from studio import i18n  # noqa: E402
from studio.i18n import t  # noqa: E402

R = ROOT.as_posix()
CLI = f'python "{R}/run_studio.py"'

COMMON_FILE = ROOT / "skills" / "_common.md"  # P3: canonical English context block (Czech: skills/_common.cs.md)
MARKER = "## Context (applies to all Outdoor AI Studio skills)"
# headings of the context block written by earlier installers (0.3.3, P2): such files are ours as well
LEGACY_MARKERS = ("## Kontext (platí pro všechny skilly Outdoor AI Studio)",)  # i18n-keep: heading written by 0.3.3/P2 installers
MANIFEST = ".outdoor-ai-studio-skills.json"


def _expand(text: str) -> str:
    return text.replace("{CLI}", CLI).replace("{R}", R)


def common() -> str:
    return "\n" + _expand(COMMON_FILE.read_text(encoding="utf-8")).rstrip() + "\n"


def is_ours(text: str) -> bool:
    return any(m in text for m in (MARKER,) + LEGACY_MARKERS)


def render(spec: Path) -> str:
    """Installed text = canonical English SKILL.md + the common context block (never the Czech translation)."""
    return _expand(spec.read_text(encoding="utf-8")).rstrip() + "\n" + common()


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _read_manifest(dst: Path) -> dict:
    try:
        data = json.loads((dst / MANIFEST).read_text(encoding="utf-8"))
        return data.get("skills", {}) if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def main(target: str, force: bool = False, dry_run: bool = False, agent: str = "claude") -> int:
    dst = Path(target)
    recorded = _read_manifest(dst)
    written: dict = {}
    n = {"installed": 0, "unchanged": 0, "updated": 0, "skipped": 0}
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for spec in sorted((ROOT / "skills").glob("*/SKILL.md")):
        name = spec.parent.name
        text = render(spec)
        f = dst / name / "SKILL.md"
        backup = None
        if f.exists():
            old = f.read_text(encoding="utf-8", errors="replace")
            if old == text:
                n["unchanged"] += 1
                written[name] = _sha(text)
                print(t("skills_install.unchanged", path=f))
                continue
            ours = is_ours(old)
            rec = recorded.get(name)
            if not ours or (rec and rec != _sha(old)):
                why = t("skills_install.why_foreign") if not ours else t("skills_install.why_user_edit")
                if not force:
                    n["skipped"] += 1
                    if rec:
                        written[name] = rec
                    print(t("skills_install.skipped", path=f, why=why))
                    continue
                backup = f"SKILL.md.bak-{stamp}"
                msg = t("skills_install.forced", path=f, why=why, backup=backup)
            elif rec:
                msg = t("skills_install.updated_clean", path=f)
            else:
                backup = f"SKILL.md.bak-{stamp}"
                msg = t("skills_install.updated_legacy", path=f, backup=backup)
            if backup and not dry_run:
                shutil.copyfile(f, f.with_name(backup))
            n["updated"] += 1
            print(msg)
        else:
            n["installed"] += 1
            print(t("skills_install.installed", path=f))
        written[name] = _sha(text)
        if not dry_run:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text, encoding="utf-8")
    if not dry_run and written:
        dst.mkdir(parents=True, exist_ok=True)
        (dst / MANIFEST).write_text(json.dumps({"tool": "Outdoor AI Studio", "source": R, "agent": agent,
                                                "updated": datetime.now().astimezone().isoformat(timespec="seconds"),
                                                "skills": written}, ensure_ascii=False, indent=1) + "\n",
                                    encoding="utf-8")
    total = sum(n.values())
    print(t("skills_install.summary_dry" if dry_run else "skills_install.summary", total=total, agent=agent,
            installed=n["installed"], updated=n["updated"], unchanged=n["unchanged"], skipped=n["skipped"]))
    if agent == "codex":
        print(t("skills_install.codex_unverified"))
    return 2 if n["skipped"] else 0


def uninstall(target: str) -> int:
    """Remove only the skills this installer wrote and nobody changed since (SHA-256 in the manifest equals the file).
    Changed skills, foreign skills and backups stay. The manifest is kept for the skills that stay."""
    dst = Path(target)
    recorded = _read_manifest(dst)
    if not recorded:
        print(t("skills_uninstall.none", path=dst))
        return 0
    kept: dict = {}
    removed = 0
    for name, sha in sorted(recorded.items()):
        f = dst / name / "SKILL.md"
        if not f.exists():
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        if not is_ours(text):
            print(t("skills_uninstall.kept_foreign", path=f))
            continue
        if _sha(text) != sha:
            kept[name] = sha
            print(t("skills_uninstall.kept_changed", path=f))
            continue
        f.unlink()
        if not any(f.parent.iterdir()):
            f.parent.rmdir()
        removed += 1
        print(t("skills_uninstall.removed", path=f))
    man = dst / MANIFEST
    if kept:
        data = json.loads(man.read_text(encoding="utf-8"))
        data["skills"] = kept
        man.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    else:
        man.unlink(missing_ok=True)
    print(t("skills_uninstall.summary", removed=removed, kept=len(kept)))
    return 0


if __name__ == "__main__":
    if "--lang" in sys.argv[1:-1]:  # the language must be known before the help texts are built
        i18n.set_lang(sys.argv[sys.argv.index("--lang") + 1])
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("target", help=t("skills_install.help.target"))
    ap.add_argument("--agent", choices=["claude", "codex"], default="claude")
    ap.add_argument("--force", action="store_true", help=t("skills_install.help.force"))
    ap.add_argument("--dry-run", action="store_true", help=t("skills_install.help.dry_run"))
    ap.add_argument("--lang", choices=list(i18n.LANGS), help=t("install.help.lang_messages"))
    a = ap.parse_args()
    sys.exit(main(a.target, a.force, a.dry_run, a.agent))
