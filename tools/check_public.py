"""Check the publicly intended files for private content (P3; the export itself is stage P6).

Scope: tracked files that match public/allowlist.txt and none of public/denylist.txt (a file matching both is an
error). Content checks of every file in scope:
  - paths of the original computer (drive H:, the original toolkit folder, `/Users/<name>`, `/home/<name>`),
  - e-mail addresses (only noreply@anthropic.com is allowed), tokens and keys,
  - media names with a date outside the neutral test window 2025-01-01 ... 2025-03-31,
  - GPS coordinates,
  - binary files and files over 256 kB,
  - private terms: <profile_dir>/private_terms.txt of the private profile (places, routes, trip dates, names,
    project names). One term per line, `#` comment; a term matches as a whole word, case-insensitive;
    a trailing `*` matches a word prefix. Without the list this part is NOT TESTED (and reported so).

  python tools/check_public.py [--json] [--list] [--export <empty folder>]
Exit code: 0 clean, 1 findings, 2 clean but the private-terms part could not be checked.
--export copies the files in scope into an empty folder (isolated public-like copy for tests). It never
publishes anything: no git push, no repository, no release."""
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from studio.i18n import t as _t  # noqa: E402

MAX_BYTES = 256 * 1024
IGNORE = "public-check: allow"
# the copyright notice approved by the owner (P6): the holder's name may appear exactly here and nowhere else
APPROVED_LINES = {("NOTICE", "Copyright 2026 Zdeněk Pracný")}  # public-check: allow  # i18n-keep: approved copyright line
SCOPE_DEFINITION = {"public/denylist.txt", "tools/check_public.py"}
TEXT_EXT = {".py", ".md", ".json", ".txt", ".ps1", ".gitignore", ".gitattributes", ".yml", ""}

GENERIC = [
    ("original_path", re.compile(r"(?<![A-Za-z])H:[\\/]|Insta360[\\/]{1,2}Claude", re.I)),
    ("user_path", re.compile(r"(?:/Users/|/home/)(?!<)[A-Za-z0-9._-]+/", re.I)),
    # a link or path to a file that exists only in the private repository (P3 closure); generated outputs
    # (reports/hardware.json, reports/field_tests_index.md) and the concept of the private profile are fine
    ("private_link", re.compile(
        r"docs/(?:proposals|public-release|history|music_licenses)\b|baseline/v\d|(?<!profiles/personal/)reference_cases/"
        r"|user_preferences\.md|(?<![\w.-])reports/(?!hardware\.json|field_tests_index\.md|\*dryrun)")),
    ("email", re.compile(r"[\w.+-]+@[A-Za-z][\w-]*(?:\.[A-Za-z][\w-]*)*\.[A-Za-z]{2,}\b")),
    ("token", re.compile(r"ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}"
                                r"|-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("gps", re.compile(r"(?<![\d.])-?\d{1,2}\.\d{5,},\s*-?\d{1,3}\.\d{5,}")),
]
ALLOWED_EMAILS = {"noreply@anthropic.com"}
MEDIA_DATE = re.compile(r"(?:VID|IMG|LRV|PRO|PANO|DJI)_(20\d{6})|(?<![\w])(20\d{6})_\d{6}")


def _patterns(name: str) -> list[str]:
    p = ROOT / "public" / name
    return [ln.strip() for ln in p.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.strip().startswith("#")]


def _match(path: str, pats: list[str]) -> bool:
    for pat in pats:
        if pat.endswith("/**"):
            if path.startswith(pat[:-2]):
                return True
        elif "/" not in pat and "*" in pat:
            if fnmatch.fnmatchcase(path.rsplit("/", 1)[-1], pat):
                return True
        elif fnmatch.fnmatchcase(path, pat) and (pat.count("/") == path.count("/") or "**" in pat):
            return True
    return False


def tracked(root: Path = ROOT) -> list[str]:
    try:
        r = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=str(root), capture_output=True,
                           text=True, encoding="utf-8", check=True)
        return sorted(x for x in r.stdout.splitlines() if (root / x).is_file())
    except (OSError, subprocess.CalledProcessError):
        return sorted(p.relative_to(root).as_posix() for p in root.rglob("*")
                      if p.is_file() and ".git" not in p.parts and "__pycache__" not in p.parts)


def scope(root: Path = ROOT) -> tuple[list[str], list[str]]:
    allow, deny = _patterns("allowlist.txt"), _patterns("denylist.txt")
    files, conflicts = [], []
    for f in tracked(root):
        if _match(f, allow):
            (conflicts if _match(f, deny) else files).append(f)
    return files, conflicts


def private_terms() -> tuple[list[tuple[str, re.Pattern]] | None, str]:
    sys.path.insert(0, str(ROOT))
    from studio import config
    v, _ = config.resolve("profile_dir")
    if not v or str(v).lower() == "none":
        return None, _t("check_public.terms_unavailable")
    p = Path(v) / "private_terms.txt"
    if not p.is_file():
        return None, _t("check_public.terms_missing", path=p)
    out = []
    for ln in p.read_text(encoding="utf-8").splitlines():
        t = ln.split("#", 1)[0].strip()
        if not t:
            continue
        body = re.escape(t[:-1]) + r"\w*" if t.endswith("*") else re.escape(t) + r"(?!\w)"
        out.append((t, re.compile(r"(?<!\w)" + body, re.I)))
    return out, str(p)


def _media_ok(d: str) -> bool:
    return "20250101" <= d <= "20250331"


def check_file(rel: str, terms, root: Path = ROOT) -> list[str]:
    p = root / rel
    finds = []
    if p.stat().st_size > MAX_BYTES:
        finds.append(_t("check_public.too_big", kb=MAX_BYTES // 1024))
    if p.suffix.lower() not in TEXT_EXT:
        return finds + [_t("check_public.bad_type", ext=p.suffix)]
    try:
        text = p.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return finds + [_t("check_public.not_utf8")]
    for no, line in enumerate(text.splitlines(), 1):
        if IGNORE in line:  # a line that names a private pattern on purpose (a check for its absence)
            continue
        if (rel, line.strip()) in APPROVED_LINES:
            continue
        for label, rx in GENERIC:
            if label == "private_link" and rel in SCOPE_DEFINITION:
                continue  # these files name the private paths in order to exclude them
            for m in rx.finditer(line):
                if label == "email" and m.group(0).lower() in ALLOWED_EMAILS:
                    continue
                finds.append(f"{no}: {_t('check_public.label.' + label)}: {m.group(0)[:60]}")
        for m in MEDIA_DATE.finditer(line):
            d = m.group(1) or m.group(2)
            if not _media_ok(d):
                finds.append(f"{no}: " + _t("check_public.media_date", name=m.group(0)))
        for t, rx in terms or []:
            if rx.search(line):
                finds.append(f"{no}: " + _t("check_public.private_term", term=t))
    return finds


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Private content check of the publicly intended files (P3)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--list", action="store_true", help="print the files in scope")
    ap.add_argument("--export", help="copy the files in scope into this EMPTY folder (local only, never published)")
    a = ap.parse_args(argv)
    files, conflicts = scope()
    terms, terms_src = private_terms()
    res = {"files": len(files), "conflicts": conflicts, "terms": terms_src if terms is not None else None,
           "terms_note": None if terms is not None else terms_src, "findings": {}}
    for f in files:
        fs = check_file(f, terms)
        if fs:
            res["findings"][f] = fs
    if a.list:
        print("\n".join(files))
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        for c in conflicts:
            print(_t("check_public.conflict", path=c))
        for f, fs in res["findings"].items():
            print(_t("check_public.finding", path=f))
            for x in fs[:20]:
                print("   ", x)
            if len(fs) > 20:
                print("    " + _t("check_public.more", n=len(fs) - 20))
        terms_txt = (_t("check_public.terms_checked", n=len(terms)) if terms is not None
                     else _t("check_public.terms_not_tested", why=terms_src))
        print(_t("check_public.summary", files=len(files), with_findings=len(res["findings"]),
                 conflicts=len(conflicts), terms=terms_txt))
    bad = bool(res["findings"] or conflicts)
    if a.export:
        dst = Path(a.export)
        if bad:
            print(_t("check_public.export_refused_findings"))
            return 1
        if dst.exists() and any(dst.iterdir()):
            print(_t("check_public.export_refused_not_empty", path=dst))
            return 1
        for f in files:
            (dst / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / f, dst / f)
        print(_t("check_public.exported", n=len(files), path=dst))
    if bad:
        return 1
    return 0 if terms is not None else 2


if __name__ == "__main__":
    sys.exit(main())
