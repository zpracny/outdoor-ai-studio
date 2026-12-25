"""Isolated test copies of projects (P4.1 closure).

Testing a change on a COPY of an existing project is safe only when everything the tool writes lands in the copy.
That is not automatic: project.json stores an ABSOLUTE output_dir, so a render started on a plain copy writes the
video into the ORIGINAL project's output/ (this happened in P4.1 with a reference project; the files were identical
duplicates and were removed with the owner's approval). This tool makes such a test fail BEFORE anything is written.

What it does:
- `copy`: copies a project into a workspace folder (without output/, render/, compare/, logs/ unless --with), then
  rewrites every writable folder stored in project.json (output_dir and any other "*_dir" except source_dir) into
  the copy and records the original values in <copy>/.sandbox.json. Source media stay where they are (read only).
- `check`: lists every path the tool can write for the copy - the copy itself, output, render, analysis (cache),
  qa, logs, compare, fieldtest, the output_dir and other "*_dir" values of project.json, and the temporary folder -
  and resolves each one (absolute or relative to the working folder, symbolic links and Windows junctions, also
  for paths that do not exist yet through their nearest existing parent). Any path outside the workspace, and any
  link or junction inside the copy pointing outside the workspace, is a problem.
- `run`: `check` first (problem = exit 3, nothing is run), then runs `run_studio.py <command> ...` with the working
  folder = the copy and TEMP/TMP inside the workspace, and compares a snapshot (path, size, modification time) of
  the protected folders before and after (a change = exit 4): the original project and its original writable
  folders, every folder of project.json outside the workspace (source media included), the tool folder, plus
  --protect folders.
- Without .sandbox.json (a copy not made by `copy`) the workspace must be given with --root; it is never guessed.
The source media folder (project.json source_dir) is allowed to be outside the workspace: it is only read.

The tool changes nothing in the renderer or in ordinary user projects; it only prepares and guards test copies.

Usage:
  python tools/project_sandbox.py copy <project> <workspace> [--with output,render]
  python tools/project_sandbox.py check <copy> [--root <workspace>]
  python tools/project_sandbox.py run <copy> [--root <workspace>] [--protect <folder>]... -- <command> [args]"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from studio.i18n import t as _t  # noqa: E402

MARK = ".sandbox.json"
SKIP = ("output", "render", "compare", "logs")
SUBDIRS = ("output", "render", "analysis", "analysis/cache", "qa", "logs", "compare", "fieldtest")
READ_ONLY_KEYS = {"source_dir"}
EXIT_PROBLEM, EXIT_CHANGED = 3, 4


class SandboxError(SystemExit):
    def __init__(self, code: int, text: str):
        super().__init__(code)
        self.text = text

    def __str__(self) -> str:
        return self.text


def _norm(p: Path) -> str:
    return os.path.normcase(os.path.normpath(str(p)))


def real(p: Path | str, cwd: Path | None = None) -> Path:
    """Final location of a path: absolute (relative = to cwd), symbolic links and junctions resolved; a path that
    does not exist yet is resolved through its nearest existing parent."""
    p = Path(p)
    if not p.is_absolute():
        p = Path(cwd or Path.cwd()) / p
    p = Path(os.path.abspath(p))
    tail: list[str] = []
    while not os.path.lexists(p) and p.parent != p:
        tail.append(p.name)
        p = p.parent
    r = Path(os.path.realpath(p))
    for n in reversed(tail):
        r = r / n
    return r


def inside(path: Path, root: Path) -> bool:
    a, b = _norm(path), _norm(root)
    try:
        return os.path.commonpath([a, b]) == b
    except ValueError:  # different drives
        return False


def _is_link(p: Path) -> bool:
    try:
        return p.is_symlink() or (hasattr(p, "is_junction") and p.is_junction())
    except OSError:
        return False


def _project(copy: Path) -> dict:
    f = copy / "project.json"
    if not f.is_file():
        raise SandboxError(2, _t("sandbox.no_project", path=copy))
    return json.loads(f.read_text(encoding="utf-8-sig"))


def _workspace(copy: Path, root: str | None) -> Path:
    if root:
        return real(root)
    mark = real(copy) / MARK
    if mark.is_file():
        return real(json.loads(mark.read_text(encoding="utf-8"))["workspace"])
    # no guess (e.g. the copy's parent folder): a plain copy next to the original would then count as isolated
    raise SandboxError(EXIT_PROBLEM, _t("sandbox.no_workspace", path=copy))


def writable_paths(copy: Path, cwd: Path | None = None) -> list[tuple[str, Path]]:
    """Every place the tool can write for this project copy (name, resolved path). Relative values in
    project.json are resolved against cwd: the working folder of the command (run() uses the copy)."""
    copy = real(copy)
    cwd = cwd or copy
    proj = _project(copy)
    out = [("project", real(copy, cwd))] + [(s, real(copy / s, cwd)) for s in SUBDIRS]
    out.append(("output_dir", real(proj.get("output_dir") or copy / "output", cwd)))
    for k, v in sorted(proj.items()):
        if k.endswith("_dir") and k != "output_dir" and k not in READ_ONLY_KEYS and isinstance(v, str) and v:
            out.append((k, real(v, cwd)))
    out.append(("temp", real(tempfile.gettempdir())))
    return out


def check(copy: Path, root: Path, cwd: Path | None = None) -> list[str]:
    """Problems that would let a test write outside the workspace (empty list = safe)."""
    copy, root = real(copy), real(root)
    problems = []
    for name, p in writable_paths(copy, cwd):
        if name == "temp":
            continue  # redirected by run(); reported separately below for a manual run
        if not inside(p, root):
            problems.append(_t("sandbox.outside", name=name, path=p, root=root))
    for d, dirs, files in os.walk(copy):
        for n in list(dirs) + files:
            p = Path(d) / n
            if _is_link(p):
                target = real(p)
                if not inside(target, root):
                    problems.append(_t("sandbox.link_outside", path=p, target=target))
                if n in dirs:
                    dirs.remove(n)  # never walk through a link
    return problems


def copy_project(src: Path, workspace: Path, keep: tuple[str, ...] = ()) -> Path:
    src, workspace = real(src), real(workspace)
    if inside(workspace, src) or inside(src, workspace):
        raise SandboxError(2, _t("sandbox.nested", src=src, workspace=workspace))
    dst = workspace / src.name
    if dst.exists():
        raise SandboxError(2, _t("sandbox.exists", path=dst))
    skip = {s for s in SKIP if s not in keep}
    shutil.copytree(src, dst, ignore=lambda d, names: [n for n in names if real(d) == src and n in skip])
    proj = _project(dst)
    rewritten = {}
    for k, v in list(proj.items()):
        if k.endswith("_dir") and k not in READ_ONLY_KEYS and isinstance(v, str) and v:
            new = str(dst / ("output" if k == "output_dir" else k[:-4]))
            if v != new:
                rewritten[k] = {"original": v, "copy": new}
                proj[k] = new
    if "output_dir" not in proj:
        proj["output_dir"] = str(dst / "output")
        rewritten["output_dir"] = {"original": None, "copy": proj["output_dir"]}
    (dst / "project.json").write_text(json.dumps(proj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (dst / MARK).write_text(json.dumps({"source": str(src), "workspace": str(workspace), "rewritten": rewritten},
                                       ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return dst


SNAPSHOT_SKIP = {".git", "__pycache__", ".cache"}  # Git data, bytecode, the tool's own font cache


def snapshot(folders: list[Path], skip_inside: Path | None = None) -> dict[str, tuple[int, int]]:
    """(size, modification time) of every file in the folders; the workspace itself is left out."""
    snap = {}
    for f in folders:
        for d, dirs, files in os.walk(f):
            dirs[:] = [n for n in dirs if n not in SNAPSHOT_SKIP
                       and not (skip_inside and inside(real(Path(d) / n), skip_inside))]
            for n in files:
                p = Path(d) / n
                try:
                    st = p.stat()
                except OSError:
                    continue
                snap[_norm(p)] = (st.st_size, st.st_mtime_ns)
            snap.setdefault(_norm(Path(d)) + os.sep, (len(files), 0))
    return snap


def changes(before: dict, after: dict) -> list[str]:
    return sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))


def protected(copy: Path, ws: Path, extra: list[str] | None = None, studio: Path = ROOT) -> list[Path]:
    """Folders that must not change while a command runs on the copy: the original project and its original
    writable folders (from .sandbox.json), every folder of project.json outside the workspace (source media
    included - they are read, never written), the tool folder and any --protect folders."""
    copy = real(copy)
    out = [real(studio)]
    mark = copy / MARK
    if mark.is_file():
        m = json.loads(mark.read_text(encoding="utf-8"))
        out.append(real(m["source"]))
        out += [real(v["original"]) for v in m.get("rewritten", {}).values() if v.get("original")]
    for k, v in _project(copy).items():
        if k.endswith("_dir") and isinstance(v, str) and v:
            p = real(v, copy)
            if not inside(p, ws):
                out.append(p)
    out += [real(p) for p in (extra or [])]
    uniq = []
    for p in out:
        if not any(_norm(p) == _norm(q) for q in uniq):
            uniq.append(p)
    return uniq


def run(copy: Path, args: list[str], root: str | None = None, protect: list[str] | None = None,
        studio: Path = ROOT, env: dict | None = None, quiet: bool = False) -> int:
    copy = real(copy)
    ws = _workspace(copy, root)
    problems = check(copy, ws)
    if problems:
        raise SandboxError(EXIT_PROBLEM, "\n".join([_t("sandbox.refused")] + problems))
    guarded = protected(copy, ws, protect, studio)
    tmp = ws / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    e = dict(env if env is not None else os.environ)
    e.update({"TEMP": str(tmp), "TMP": str(tmp), "TMPDIR": str(tmp)})
    before = snapshot(guarded, ws)
    r = subprocess.run([sys.executable, str(Path(studio) / "run_studio.py"), *args], cwd=str(copy), env=e,
                       capture_output=quiet)
    changed = changes(before, snapshot(guarded, ws))
    if changed:
        raise SandboxError(EXIT_CHANGED, "\n".join([_t("sandbox.changed", n=len(changed))] + changed[:20]))
    return r.returncode


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    tail: list[str] = []
    if "--" in argv:
        i = argv.index("--")
        argv, tail = argv[:i], argv[i + 1:]
    ap = argparse.ArgumentParser(description=_t("sandbox.description"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("copy", help=_t("sandbox.help.copy"))
    c.add_argument("project")
    c.add_argument("workspace")
    c.add_argument("--with", dest="keep", default="", help=_t("sandbox.help.with"))
    k = sub.add_parser("check", help=_t("sandbox.help.check"))
    k.add_argument("copy")
    k.add_argument("--root", help=_t("sandbox.help.root"))
    r = sub.add_parser("run", help=_t("sandbox.help.run"))
    r.add_argument("copy")
    r.add_argument("--root", help=_t("sandbox.help.root"))
    r.add_argument("--protect", action="append", help=_t("sandbox.help.protect"))
    a = ap.parse_args(argv)
    try:
        if a.cmd == "copy":
            dst = copy_project(Path(a.project), Path(a.workspace),
                               tuple(x.strip() for x in a.keep.split(",") if x.strip()))
            print(_t("sandbox.copied", path=dst))
            problems = check(dst, _workspace(dst, None))
        elif a.cmd == "check":
            copy = Path(a.copy)
            ws = _workspace(copy, a.root)
            for name, p in writable_paths(copy):
                print(f"  {name:15} {p}")
            problems = check(copy, ws)
            if not inside(real(tempfile.gettempdir()), ws):
                print(_t("sandbox.temp_note"))
        else:
            if not tail:
                ap.error(_t("sandbox.no_command"))
            return run(Path(a.copy), tail, a.root, a.protect)
    except SandboxError as exc:
        print(str(exc), file=sys.stderr)
        return exc.code
    for p in problems:
        print(p, file=sys.stderr)
    print(_t("sandbox.ok") if not problems else _t("sandbox.problems", n=len(problems)))
    return EXIT_PROBLEM if problems else 0


if __name__ == "__main__":
    sys.exit(main())
