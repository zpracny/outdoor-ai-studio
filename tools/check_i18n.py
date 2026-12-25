"""Completeness check of the CLI localization (P4.1).

  python tools/check_i18n.py [--json]

Checks (exit code 1 on any problem):
  parity    studio/messages/en.json and cs.json have the same message ids;
  params    every id uses the same named fields in both languages, only simple named fields ({name}, {n:.1f});
  ids       every literal id used in the code - t("..."), _t("..."), m("..."), tl(lang, "..."), InputError("..."),
            record("...") (and the second argument of tl() / cli._reason()) - exists in the catalog (ids built at run time, e.g. "input.kind." + kind, are listed
            as dynamic and their prefixes must exist);
  czech     no Czech text left in the Python sources of the public scope (studio/*.py, run_studio.py, public tools)
            outside the catalog - except docstrings, comments and lines marked `# i18n-keep: <reason>`
            (logic that matches Czech text written by people, e.g. annotation keywords);
  english   the English catalog contains no Czech characters.
Unused ids are reported as information (not an error). Nothing is changed."""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from studio import i18n  # noqa: E402

CZECH = re.compile(r"[ěščřžýáíéúůňťďĚŠČŘŽÝÁÍÉÚŮŇŤĎ]")  # i18n-keep: the characters being searched for
CALLS = {"t", "_t", "_tr", "m", "_m", "InputError", "ConfigError", "ProfileError", "record", "Msg"}
SECOND_ARG = {"tl", "_reason"}  # calls whose message id is the second argument
ID = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z0-9_]+)+$")
KEEP = "i18n-keep"
PUBLIC_TOOLS = ("tools/install.py", "tools/install_skills.py", "tools/run_tests.py", "tools/check_public.py",
                "tools/check_docs.py", "tools/check_translations.py", "tools/check_i18n.py",
                "tools/project_sandbox.py", "tools/uninstall.py", "tools/export_public.py", "tools/media_guard/policy.py",
                "tools/media_guard/guard.py", "tools/media_guard/redact.py", "tools/media_guard/install_guard.py",
                "tools/media_guard/audit.py")


def sources(root: Path = ROOT) -> list[Path]:
    return sorted((root / "studio").glob("*.py")) + [root / "run_studio.py"] + \
        [root / f for f in PUBLIC_TOOLS if (root / f).exists()]


def _docstring_nodes(tree) -> set[int]:
    ids = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = getattr(node, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                    and isinstance(body[0].value.value, str):
                ids.add(id(body[0].value))
    return ids


FILE_EXT = re.compile(r"\.(json|md|mp4|mov|jpg|jpeg|png|py|txt|log|ttf|wav|mp3|m4a|insv|tmp|bak)$")


def id_like_constants(path: Path, areas: set[str]) -> set[str]:
    """String constants anywhere in the file that look like message ids of a known area (ids kept in tables,
    passed to helpers, …) - e.g. "fieldtest.axis.story"; file names such as "review.json" are not ids."""
    out = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and ID.match(node.value) \
                and node.value.split(".", 1)[0] in areas and not FILE_EXT.search(node.value):
            out.add(node.value)
    return out


def composed_prefixes(path: Path, areas: set[str]) -> set[str]:
    """Beginnings of ids composed at run time anywhere in the file: f"fieldtest.axis.{k}", "camera." + code,
    "duplicates.line" + suffix."""
    out = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        first = None
        if isinstance(node, ast.JoinedStr) and node.values and isinstance(node.values[0], ast.Constant):
            first = node.values[0].value
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add) and isinstance(node.left, ast.Constant):
            first = node.left.value
        elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
            first = node.value.value  # mid = "duplicates.line"; mid += "_diff"
        if isinstance(first, str) and "." in first and first.split(".", 1)[0] in areas \
                and re.match(r"^[a-z][a-z0-9_.]*$", first) and not FILE_EXT.search(first):
            out.add(first)
    return out


def used_ids(path: Path) -> tuple[set[str], set[str]]:
    """(literal ids, dynamic id prefixes) used in one source file."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    lit, dyn = set(), set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = node.func.id if isinstance(node.func, ast.Name) else \
            node.func.attr if isinstance(node.func, ast.Attribute) else None
        if name in SECOND_ARG and len(node.args) >= 2:
            arg = node.args[1]
        elif name in CALLS and node.args:
            arg = node.args[0]
        else:
            continue
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            if ID.match(arg.value):
                lit.add(arg.value)
        elif isinstance(arg, ast.BinOp) and isinstance(arg.left, ast.Constant) and isinstance(arg.left.value, str):
            dyn.add(arg.left.value)
        elif isinstance(arg, ast.JoinedStr) and arg.values and isinstance(arg.values[0], ast.Constant):
            dyn.add(arg.values[0].value)
    return lit, dyn


def czech_strings(path: Path) -> list[str]:
    """Czech text in string literals that are not docstrings and not on a line marked i18n-keep."""
    src = path.read_text(encoding="utf-8")
    lines = src.splitlines()
    tree = ast.parse(src)
    docs = _docstring_nodes(tree)
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs \
                and CZECH.search(node.value):
            span = lines[node.lineno - 1:(node.end_lineno or node.lineno)]
            if any(KEEP in ln for ln in span):
                continue
            out.append(f"{node.lineno}: {node.value[:70]!r}")
    return out


def check(root: Path = ROOT) -> dict:
    en, cs = i18n.catalog("en"), i18n.catalog("cs")
    res = {"ids": len(en), "problems": [], "unused": [], "files": 0}
    p = res["problems"]
    p += [f"parity: id only in en.json: {k}" for k in sorted(set(en) - set(cs))]
    p += [f"parity: id only in cs.json: {k}" for k in sorted(set(cs) - set(en))]
    for k in sorted(set(en) & set(cs)):
        if not ID.match(k):
            p.append(f"ids: not a stable id: {k}")
        try:
            fe, fc = set(i18n.fields(en[k])), set(i18n.fields(cs[k]))
        except ValueError as e:
            p.append(f"params: {k}: {e}")
            continue
        if fe != fc:
            p.append(f"params: {k}: en {sorted(fe)} / cs {sorted(fc)}")
        if CZECH.search(en[k]):
            p.append(f"english: Czech characters in en.json: {k}")
    used, dynamic = set(), set()
    areas = {k.split(".", 1)[0] for k in en}
    res["id_like_not_in_catalog"] = []  # information: id-shaped constants that are not messages (or a typo)
    for f in sources(root):
        res["files"] += 1
        rel = f.relative_to(root).as_posix()
        lit, dyn = used_ids(f)
        consts = id_like_constants(f, areas)
        dyn |= composed_prefixes(f, areas)
        used |= lit | consts
        dynamic |= dyn
        p += [f"ids: {rel}: unknown id {k}" for k in sorted(lit - set(en))]
        unknown_consts = sorted(consts - lit - set(en))
        res["id_like_not_in_catalog"] += [f"{rel}: {k}" for k in unknown_consts]
        p += [f"czech: {rel}:{x}" for x in czech_strings(f)]
    for pre in sorted(dynamic):
        if ID.match(pre.rstrip(".")) and pre not in en and not any(k.startswith(pre) for k in en):
            p.append(f"ids: no id with the dynamic prefix {pre!r}")
    # an id used as the stem of variants ("variety.sequence_monotony" + "_layout") covers its variants
    stems = tuple(u + "_" for u in used)
    res["unused"] = sorted(k for k in en if k not in used and not k.startswith(stems)
                           and not any(k.startswith(d) for d in dynamic if d))
    res["dynamic_prefixes"] = sorted(dynamic)
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    res = check()
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        for x in res["problems"]:
            print(x)
        print(f"messages {res['ids']} (en = cs), source files {res['files']}, problems {len(res['problems'])}, "
              f"unused ids {len(res['unused'])} (information)")
    return 1 if res["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
