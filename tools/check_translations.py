"""Language consistency of the agent instructions (P3).

The ENGLISH files are canonical: skills/<name>/SKILL.md, skills/_common.md, AGENTS.md, CLAUDE.md.
Every one has a controlled Czech translation next to it (SKILL.cs.md, _common.cs.md, AGENTS.cs.md, CLAUDE.cs.md).
A translation is never edited on its own: rules change in the English file first, the translation follows.

The check (exit code 1 on any problem):
1. every canonical file has its translation and vice versa;
2. STALE: the translation names the SHA-256 of the English text it was made from
   (`<!-- translation-of: SKILL.md sha256=<hex> -->`); a different hash = the English changed and the translation
   was not updated (or not re-confirmed with --stamp after review);
3. FACTS: what an agent executes must be identical in both languages - CLI commands and flags, identifiers
   (snake_case keys, finding codes), file names, numbers (decimal comma = dot), severities P0-P3, versions,
   reference cases T01-T06 - and the structure (headings, numbered steps, bullet points).
   This does not prove that the prose means the same; that is the human / independent review recorded with --stamp.

Usage:
  python tools/check_translations.py                # check everything
  python tools/check_translations.py --stamp FILE   # after reviewing FILE's translation: record the current hash
  python tools/check_translations.py --json"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from studio.i18n import t as _t  # noqa: E402

HEADER = re.compile(r"<!-- translation-of: (?P<src>[^ ]+) sha256=(?P<sha>[0-9a-f]{64}) -->")


def pairs(root: Path = ROOT) -> list[tuple[Path, Path]]:
    out = []
    for en in sorted((root / "skills").glob("*/SKILL.md")):
        out.append((en, en.with_name("SKILL.cs.md")))
    for name in ("skills/_common.md", "AGENTS.md", "CLAUDE.md", "README.md", "QUICKSTART.md",
                 "docs/EDITORIAL_RULES.md"):
        en = root / name
        if en.exists():
            out.append((en, en.with_name(en.stem + ".cs.md")))
    return out


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _strip(text: str) -> str:
    text = HEADER.sub("", text)
    return text.replace("\r\n", "\n")


VERSION = re.compile(r"(?<![\w.])\d+\.\d+\.\d+(?![\w.])")
NUMBER = re.compile(r"(?<![\w.,/-])-?\d+(?:[.,]\d+)?(?![\w])")
FLAG = re.compile(r"(?<![\w-])--[a-z][a-z0-9-]*")
SNAKE = re.compile(r"(?<![\w-])[a-z][a-z0-9]*(?:_[a-z0-9]+)+(?![\w-])")
FILE = re.compile(r"[\w.<>{}-]*[\w>}]\.(?:json|jsonl|md|py|ps1|jpg|mp4|mp3|txt|otio)\b")
SUBCMD = re.compile(r"\{CLI\}\s+([a-z][a-z-]*)")
SEVERITY = re.compile(r"\bP[0-3]\b")
CASE = re.compile(r"\bT0[1-9]\b")


def facts(text: str) -> dict:
    t = _strip(text)
    body = t.split("\n---\n", 1)[1] if t.startswith("---\n") and "\n---\n" in t else t
    name = re.search(r"^name:\s*(\S+)", t, re.M)
    versions = VERSION.findall(body)
    no_ver = VERSION.sub(" ", body)
    files = FILE.findall(no_ver)
    no_files = FILE.sub(" ", no_ver)
    lines = body.split("\n")
    return {
        "name": {name.group(1)} if name else set(),
        "commands": set(SUBCMD.findall(body)),
        "flags": set(FLAG.findall(body)),
        "identifiers": set(SNAKE.findall(no_files)),
        "files": {re.sub(r"<[^>]*>", "<>", f) for f in files},
        "numbers": {n.replace(",", ".") for n in NUMBER.findall(SNAKE.sub(" ", no_files))},
        "severities": set(SEVERITY.findall(body)),
        "versions": set(versions),
        "cases": set(CASE.findall(body)),
        "structure": Counter({
            "headings": sum(1 for x in lines if x.startswith("#")),
            "numbered": sum(1 for x in lines if re.match(r"^\s*\d+[a-z]?\.\s", x)),
            "bullets": sum(1 for x in lines if re.match(r"^\s*- ", x)),
        }),
    }


def compare(en: Path, cs: Path) -> list[str]:
    a, b = facts(en.read_text(encoding="utf-8")), facts(cs.read_text(encoding="utf-8"))
    probs = []
    for key in a:
        if a[key] != b[key]:
            if isinstance(a[key], Counter):
                probs.append(f"{key}: EN {dict(a[key])} / CS {dict(b[key])}")
            else:
                only_en, only_cs = sorted(a[key] - b[key]), sorted(b[key] - a[key])
                probs.append(_t("check_translations.facts_differ", key=key, only_en=only_en, only_cs=only_cs))
    return probs


def check(root: Path = ROOT) -> dict:
    res = {"pairs": 0, "ok": 0, "problems": {}}
    for en, cs in pairs(root):
        res["pairs"] += 1
        rel = en.relative_to(root).as_posix()
        p = []
        if not cs.exists():
            p.append(_t("check_translations.missing", path=cs.relative_to(root).as_posix()))
        else:
            m = HEADER.search(cs.read_text(encoding="utf-8"))
            if not m:
                p.append(_t("check_translations.no_header"))
            elif m.group("sha") != sha(en):
                p.append(_t("check_translations.stale", path=cs.relative_to(root).as_posix()))
            p += compare(en, cs)
        if p:
            res["problems"][rel] = p
        else:
            res["ok"] += 1
    for cs in sorted(list((root / "skills").glob("*/SKILL.cs.md")) + [root / "skills/_common.cs.md"]):
        en = cs.with_name(cs.name.replace(".cs.md", ".md"))
        if cs.exists() and not en.exists():
            res["problems"][cs.relative_to(root).as_posix()] = [_t("check_translations.orphan")]
    return res


def stamp(cs: Path, root: Path = ROOT) -> None:
    en = cs.with_name(cs.name.replace(".cs.md", ".md"))
    text = cs.read_text(encoding="utf-8")
    line = f"<!-- translation-of: {en.name} sha256={sha(en)} -->"
    if HEADER.search(text):
        text = HEADER.sub(line, text, count=1)
    elif text.startswith("---\n"):
        end = text.index("\n---\n", 4) + 5
        text = text[:end] + line + "\n" + text[end:]
    else:
        text = line + "\n" + text
    cs.write_text(text, encoding="utf-8", newline="\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Language consistency of skills and agent instructions")
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--stamp", nargs="*", help="Czech translation file(s) reviewed against the current English text")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--pair", nargs=2, metavar=("EN", "CS"), help="compare the facts of two files only")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()
    if a.pair:
        probs = compare(Path(a.pair[0]), Path(a.pair[1]))
        for x in probs:
            print(_t("check_translations.mismatch", what=x))
        print(_t("check_translations.pair_ok") if not probs else _t("check_translations.pair_bad", n=len(probs)))
        return 1 if probs else 0
    if a.stamp:
        for f in a.stamp:
            stamp((root / f) if not Path(f).is_absolute() else Path(f), root)
            print(_t("check_translations.stamped", path=f))
    res = check(root)
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        for f, probs in res["problems"].items():
            print(_t("check_translations.mismatch", what=f))
            for x in probs:
                print("   ", x)
        print(_t("check_translations.summary", pairs=res["pairs"], ok=res["ok"], bad=len(res["problems"])))
    return 1 if res["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
