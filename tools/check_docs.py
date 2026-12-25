"""Documentation check (P4): the public Markdown files must match the repository and the CLI.

  python tools/check_docs.py [--json] [--root DIR]

Checks every Markdown file of the public scope (public/allowlist.txt minus public/denylist.txt):
  links     relative links [text](path) resolve to an existing file that is itself in the public scope;
  paths     repository paths written in backticks (studio/…, tools/…, docs/…, skills/…, …) exist;
  commands  `run_studio.py <command> [<subcommand>]` and `tools/<script>.py` invocations name an existing command,
            and every --flag after them exists in that command's --help (placeholders like <project> are skipped);
            bare `<command> --flag` spans of known run_studio.py commands are checked the same way.
Exit code 0 = no findings, 1 = findings. Nothing is changed.
"""
from __future__ import annotations

import argparse
import functools
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import check_public  # noqa: E402
from studio.i18n import t as _t  # noqa: E402  (check_public put the repository on sys.path)

LINK = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)\)")
CODE = re.compile(r"```.*?```|`[^`\n]+`", re.S)
REPO_PATH = re.compile(r"(?<![\w<>{}./\\-])((?:studio|tools|docs|skills|knowledge|templates|profiles|tests|public)"
                       r"/[\w./-]*[\w])")
INVOKE = re.compile(r"(?:python\s+(?:-m\s+)?)?(?:<tool>[\\/])?(run_studio\.py|tools[\\/][\w]+\.py)([^\n`]*)")
FLAG = re.compile(r"(?<![\w-])--[a-z][a-z0-9-]*")
SUB = re.compile(r"\{([a-z][a-z0-9,-]+)\}")


@functools.lru_cache(maxsize=None)
def _help(script: str, *cmd: str) -> str:
    r = subprocess.run([sys.executable, str(ROOT / script), *cmd, "--help"], cwd=str(ROOT), capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=60,
                       env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
    return r.stdout if r.returncode == 0 else ""


def _subcommands(help_text: str) -> set[str]:
    """Subcommands = the first {a,b,...} group that is not the value list of an option (e.g. [--lang {en,cs}])."""
    usage = help_text.split("\n\n", 1)[0]
    m = next((x for x in SUB.finditer(usage + "\n" + help_text)
              if not re.search(r"--[\w-]+\s+$", (usage + "\n" + help_text)[:x.start()])), None)
    return set(m.group(1).split(",")) if m else set()


def _resolve(script: str, rest: str) -> tuple[list[str], str | None, str]:
    """Walk positional words of `rest` as long as they are subcommands. Returns (cmd path, error, help text)."""
    path: list[str] = []
    text = _help(script)
    if not text:
        return path, f"{script}: --help selhalo", ""
    for word in rest.split():
        subs = _subcommands(text)
        if not subs or not re.fullmatch(r"[a-z][a-z0-9-]*", word):
            break
        if word not in subs:
            if path or script == "run_studio.py":
                return path, _t("check_docs.unknown_command", cmd=" ".join([script] + path + [word])), text
            break
        path.append(word)
        text = _help(script, *path)
    return path, None, text


def _check_invocation(script: str, rest: str, public: set[str] | None = None) -> list[str]:
    script = script.replace("\\", "/")
    if not (ROOT / script).exists():
        return [_t("check_docs.script_missing", script=script)]
    if public is not None and script not in public:
        return [_t("check_docs.script_not_public", script=script)]
    if script == "run_studio.py":  # P4.1: the global option --lang en|cs may precede the command
        rest = re.sub(r"^\s*--lang(?:=|\s+)(?:en|cs)\b", "", rest)
    tail = None  # `tool ... -- <run_studio.py command>` (project_sandbox.py run): the part after -- is a CLI command
    sep = re.search(r"(?:^|\s)--(?:\s|$)", rest)
    if sep and script != "run_studio.py":
        rest, tail = rest[:sep.start()], rest[sep.end():]
    errs = _check_flags(script, rest)
    if tail is not None:
        errs += _check_invocation("run_studio.py", tail, public)
    return errs


def _check_flags(script: str, rest: str) -> list[str]:
    path, err, text = _resolve(script, rest)
    if err:
        return [err]
    first = (rest.split() or [""])[0]
    if script == "run_studio.py" and not path and first not in ("", "--help", "-h") and not first.startswith("<"):
        return [_t("check_docs.missing_command", text=rest.strip()[:40])]
    known = set(FLAG.findall(text)) | {"--help"}
    return [_t("check_docs.unknown_flag", cmd=" ".join([script] + path), flag=f)
            for f in FLAG.findall(rest) if f not in known]


def check_file(rel: str, public: set[str], root: Path = ROOT) -> list[str]:
    p = root / rel
    text = p.read_text(encoding="utf-8")
    out: list[str] = []
    for target in LINK.findall(text):
        if re.match(r"[a-z]+:", target) or target.startswith("#"):
            continue
        t = target.split("#", 1)[0]
        dest = (p.parent / t).resolve()
        try:
            drel = dest.relative_to(root.resolve()).as_posix()
        except ValueError:
            out.append(_t("check_docs.link_outside", target=target))
            continue
        if not dest.exists():
            out.append(_t("check_docs.link_broken", target=target))
        elif dest.is_file() and drel not in public:
            out.append(_t("check_docs.link_not_public", target=target))
    commands = _subcommands(_help("run_studio.py"))
    deny = check_public._patterns("denylist.txt")
    for span in CODE.findall(text):
        body = span.strip("`")
        for m in REPO_PATH.finditer(body):
            path = m.group(1).rstrip(".")
            if any(c in path for c in "*<>{}") or path.endswith("/"):
                continue
            if check_public._match(path, deny) or check_public._match(path + "/", deny):
                continue  # a documented private location (e.g. profiles/personal/): absent from a public copy
            if not (root / path).exists():
                out.append(_t("check_docs.path_missing", path=path))
            elif (root / path).is_file() and path not in public:
                out.append(_t("check_docs.path_not_public", path=path))
        for line in body.splitlines() or [body]:
            m = INVOKE.search(line)
            if m:
                out += _check_invocation(m.group(1), m.group(2), public)
                continue
            words = line.split()
            if span.startswith("```") or not words or words[0] not in commands or not FLAG.search(line):
                continue
            out += _check_invocation("run_studio.py", line, public)
    return sorted(set(out))


def check(root: Path = ROOT) -> dict:
    allowed, _ = check_public.scope(root)
    public = set(allowed)
    files = sorted(f for f in public if f.endswith(".md"))
    problems = {f: probs for f in files if (probs := check_file(f, public, root))}
    return {"files": len(files), "problems": problems}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Check of the public documentation (links, paths, CLI commands)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    res = check()
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        for f, probs in res["problems"].items():
            for x in probs:
                print(f"{f}: {x}")
        n = sum(len(v) for v in res["problems"].values())
        print(_t("check_docs.summary", files=res["files"], n=n))
    return 1 if res["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
