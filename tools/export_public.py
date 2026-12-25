"""Reproducible public export and distribution ZIP of Outdoor AI Studio (P6).

  python tools/export_public.py build  --out <empty folder> [--commit HEAD] [--allow-dev] [--skip-tests] [--lang en|cs]
  python tools/export_public.py verify <zip> [--manifest <MANIFEST.json>]

build:
  1. takes the files of ONE commit (`git archive`), never the working tree - uncommitted changes cannot leak in;
  2. keeps only the explicit allowlist (public/allowlist.txt) minus the denylist; a file matching both stops the build;
  3. checks every exported file: private paths, e-mails, tokens and keys, GPS, media names, private terms of the
     private profile (if available), binaries, size; plus a secret scan and a check for hidden files;
  4. runs the test suite inside the exported copy, isolated (no configuration, no profile, OAS_TESTS_PUBLIC=1),
     in English and Czech - skipped tests are reported with their reason, never counted as passed;
  5. writes PUBLIC_MANIFEST.json into the export (version, source commit, files with size and SHA-256, check and
     test results) and a deterministic ZIP (sorted entries, fixed time stamps) with its .sha256 and an external
     MANIFEST.json.
  Nothing is published: no push, no repository, no release.
verify: checks a ZIP against its manifest (every file, size, SHA-256, no extra or missing file, CRC)."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "tools")):
    if p not in sys.path:
        sys.path.insert(0, p)
import check_public  # noqa: E402
from studio import i18n  # noqa: E402
from studio.i18n import t  # noqa: E402

NAME = "outdoor-ai-studio"
ZIP_TIME = (1980, 1, 1, 0, 0, 0)
HIDDEN_OK = {".gitignore", ".gitattributes"}
HIDDEN_DIRS_OK = {".github"}
SECRETS = [
    ("github_token", re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}")),
    ("openai_key", re.compile(r"(?<![A-Za-z0-9-])sk-(?:proj-)?[A-Za-z0-9_-]{20,}")),
    ("anthropic_key", re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}")),
    ("aws_key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("google_key", re.compile(r"AIza[0-9A-Za-z_-]{35}")),
    ("slack_token", re.compile(r"xox[abprs]-[A-Za-z0-9-]{10,}")),
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("bearer", re.compile(r"(?i)authorization:\s*bearer\s+[A-Za-z0-9._-]{20,}")),
    ("assignment", re.compile(r"(?i)(api[_-]?key|secret|password|access[_-]?token)\s*[:=]\s*['\"][^'\"\s]{12,}['\"]")),
]


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tool_version(root: Path) -> str:
    m = re.search(r'^TOOL_VERSION = "([^"]+)"', (root / "studio" / "common.py").read_text(encoding="utf-8"), re.M)
    return m.group(1) if m else "unknown"


def git(*args, cwd=ROOT) -> str:
    return subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, encoding="utf-8",
                          check=True).stdout.strip()


def secret_scan(root: Path, files: list[str]) -> dict:
    found = {}
    for f in files:
        try:
            text = (root / f).read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for no, line in enumerate(text.splitlines(), 1):
            if check_public.IGNORE in line:
                continue
            for label, rx in SECRETS:
                if rx.search(line):
                    found.setdefault(f, []).append(f"{no}: {label}")
    return found


def hidden_files(files: list[str]) -> list[str]:
    bad = []
    for f in files:
        parts = f.split("/")
        for i, part in enumerate(parts):
            if part.startswith(".") and not ((i == len(parts) - 1 and part in HIDDEN_OK) or
                                             (i < len(parts) - 1 and part in HIDDEN_DIRS_OK)):
                bad.append(f)
                break
    return bad


def archive_commit(commit: str, dst: Path) -> None:
    """Files of the commit with line endings from .gitattributes only (LF, *.ps1 CRLF) - the same ZIP on every OS."""
    data = subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "core.eol=lf", "archive", "--format=tar", commit], cwd=str(ROOT), capture_output=True,
                          check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(data)) as tf:
        tf.extractall(dst, filter="data")


def select(tree: Path) -> tuple[list[str], list[str]]:
    def pats(name):
        return [ln.strip() for ln in (tree / "public" / name).read_text(encoding="utf-8").splitlines()
                if ln.strip() and not ln.strip().startswith("#")]
    allow, deny = pats("allowlist.txt"), pats("denylist.txt")
    files, conflicts = [], []
    for p in sorted(tree.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(tree).as_posix()
        if check_public._match(rel, allow):
            (conflicts if check_public._match(rel, deny) else files).append(rel)
    return files, conflicts


def isolated_env(home: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("OAS_", "CLAUDE"))}
    env.update({"OAS_TESTS_PUBLIC": "1", "APPDATA": str(home), "XDG_CONFIG_HOME": str(home),
                "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"})
    return env


def run_tests(copy: Path, lang: str, home: Path) -> dict:
    out = home / f"tests_{lang}.json"
    r = subprocess.run([sys.executable, "tools/run_tests.py", "--public", "-q", "--lang", lang, "--json", str(out)],
                       cwd=str(copy), env=isolated_env(home), capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=3600)
    try:
        res = json.loads(out.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        res = {"error": (r.stdout + r.stderr)[-2000:]}
    s = res.get("summary", {})
    summary = {k: s.get(k) for k in ("ran", "passed", "failed", "errors", "skipped", "skipped_by_category",
                                     "public_mode", "lang", "python", "platform")}
    summary["returncode"] = r.returncode
    summary["skipped_tests"] = [{"test": x.get("id"), "reason": x.get("reason")}
                                for x in res.get("tests", []) if x.get("outcome") == "skip"]
    if "error" in res:
        summary["error"] = res["error"]
    return summary


def write_zip(src: Path, files: list[str], zpath: Path, top: str) -> None:
    with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(files):
            zi = zipfile.ZipInfo(f"{top}/{f}", date_time=ZIP_TIME)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zi.create_system = 3
            z.writestr(zi, (src / f).read_bytes())


def build(out: Path, commit: str, allow_dev: bool, skip_tests: bool) -> int:
    out = Path(out).resolve()
    if out.exists() and any(out.iterdir()):
        print(t("export.out_not_empty", path=out))
        return 1
    full = git("rev-parse", f"{commit}^{{commit}}")
    work = Path(tempfile.mkdtemp(prefix="oas_export_"))
    try:
        tree = work / "tree"
        tree.mkdir()
        archive_commit(full, tree)
        version = tool_version(tree)
        if version.endswith("-dev") and not allow_dev:
            print(t("export.dev_version", version=version))
            return 1
        files, conflicts = select(tree)
        if conflicts:
            for c in conflicts:
                print(t("export.conflict", path=c))
            return 1
        top = f"{NAME}-{version}"
        copy = work / top
        for f in files:
            (copy / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(tree / f, copy / f)
        terms, terms_src = check_public.private_terms()
        findings = {f: fs for f in files if (fs := check_public.check_file(f, terms, root=copy))}
        secrets = secret_scan(copy, files)
        hidden = hidden_files(files)
        checks = {"files": len(files), "content_findings": findings, "secret_findings": secrets,
                  "hidden_files": hidden, "private_terms": "checked" if terms is not None else "not tested",
                  "private_terms_count": len(terms) if terms is not None else 0,
                  "ok": not (findings or secrets or hidden)}
        print(t("export.checks", files=len(files), findings=len(findings), secrets=len(secrets),
                hidden=len(hidden), terms=checks["private_terms"]))
        if not checks["ok"]:
            for f, fs in {**findings, **secrets}.items():
                print("  ", f, fs[:5])
            for f in hidden:
                print("  ", t("export.hidden", path=f))
            return 1
        tests = {}
        if skip_tests:
            print(t("export.tests_skipped"))
            tests = {"skipped": "not run (--skip-tests)"}
        else:
            home = work / "home"
            run_copy = work / "run" / top  # tests run in a throw-away copy, the export itself stays clean
            for lang in ("en", "cs"):
                shutil.rmtree(work / "run", ignore_errors=True)
                shutil.copytree(copy, run_copy)
                home.mkdir(exist_ok=True)
                tests[lang] = run_tests(run_copy, lang, home)
                print(t("export.tests", lang=lang, ran=tests[lang].get("ran"), passed=tests[lang].get("passed"),
                        failed=tests[lang].get("failed"), errors=tests[lang].get("errors"),
                        skipped=tests[lang].get("skipped")))
            if any(v.get("returncode") != 0 or v.get("failed") or v.get("errors") for v in tests.values()):
                print(t("export.tests_failed"))
                return 1
        manifest = {"name": "Outdoor AI Studio", "version": version, "source_commit": full,
                    "licence": "Apache-2.0", "allowlist": "public/allowlist.txt", "denylist": "public/denylist.txt",
                    "checks": checks, "tests": tests,
                    "files": [{"path": f, "size": (copy / f).stat().st_size, "sha256": sha256(copy / f)}
                              for f in files]}
        (copy / "PUBLIC_MANIFEST.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n",
                                                   encoding="utf-8")
        out.mkdir(parents=True, exist_ok=True)
        shutil.copytree(copy, out / top)
        zpath = out / f"{top}.zip"
        write_zip(copy, files + ["PUBLIC_MANIFEST.json"], zpath, top)
        zsha = sha256(zpath)
        (out / f"{top}.zip.sha256").write_text(f"{zsha}  {zpath.name}\n", encoding="utf-8")
        ext = {"zip": zpath.name, "zip_sha256": zsha, "zip_size": zpath.stat().st_size, "version": version,
               "source_commit": full, "created": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
               "public_manifest_sha256": sha256(copy / "PUBLIC_MANIFEST.json"), "files": len(files) + 1}
        (out / "MANIFEST.json").write_text(json.dumps(ext, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(t("export.done", zip=zpath, sha=zsha, files=len(files) + 1))
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


def verify(zpath: Path, manifest: Path | None) -> int:
    zpath = Path(zpath)
    problems = []
    if manifest:
        ext = json.loads(Path(manifest).read_text(encoding="utf-8"))
        if ext.get("zip_sha256") != sha256(zpath):
            problems.append("zip sha256 differs from MANIFEST.json")
    with zipfile.ZipFile(zpath) as z:
        bad = z.testzip()
        if bad:
            problems.append(f"CRC error: {bad}")
        names = z.namelist()
        top = names[0].split("/", 1)[0]
        pm = json.loads(z.read(f"{top}/PUBLIC_MANIFEST.json"))
        listed = {f["path"]: f for f in pm["files"]}
        inzip = {n.split("/", 1)[1] for n in names if not n.endswith("/")} - {"PUBLIC_MANIFEST.json"}
        for f in sorted(set(listed) - inzip):
            problems.append(f"missing: {f}")
        for f in sorted(inzip - set(listed)):
            problems.append(f"extra: {f}")
        for f in sorted(set(listed) & inzip):
            data = z.read(f"{top}/{f}")
            if len(data) != listed[f]["size"] or hashlib.sha256(data).hexdigest() != listed[f]["sha256"]:
                problems.append(f"hash mismatch: {f}")
    for p in problems[:50]:
        print("  ", p)
    print(t("export.verify", zip=zpath.name, files=len(listed), problems=len(problems),
            verdict="OK" if not problems else "FAILED"))
    return 0 if not problems else 1


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--lang" in argv[:-1]:
        i18n.set_lang(argv[argv.index("--lang") + 1])
    ap = argparse.ArgumentParser(description=t("export.description"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--out", required=True)
    b.add_argument("--commit", default="HEAD")
    b.add_argument("--allow-dev", action="store_true")
    b.add_argument("--skip-tests", action="store_true")
    b.add_argument("--lang", choices=list(i18n.LANGS))
    v = sub.add_parser("verify")
    v.add_argument("zip")
    v.add_argument("--manifest")
    v.add_argument("--lang", choices=list(i18n.LANGS))
    a = ap.parse_args(argv)
    if a.cmd == "build":
        return build(Path(a.out), a.commit, a.allow_dev, a.skip_tests)
    return verify(Path(a.zip), Path(a.manifest) if a.manifest else None)


if __name__ == "__main__":
    sys.exit(main())
