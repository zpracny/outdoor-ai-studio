"""P4.1 closure - isolated test copies of projects (tools/project_sandbox.py).

Reproduces the P4.1 incident on a SYNTHETIC reference project in a temporary folder (never a real project): a
plain copy keeps the absolute output_dir of project.json, so a render of the copy writes into the reference
project. The sandbox copy redirects it, `check` finds every way out of the workspace (absolute and relative paths,
other *_dir values, symbolic links, Windows junctions) and `run` refuses to start or fails when a protected folder
changes. S01-S02 need FFmpeg [C]; the others are [A]."""
from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tools"))
from _support import requires_ffmpeg, rmtree_all  # noqa: E402
import project_sandbox as sb  # noqa: E402

OAS = ("OAS_CONFIG", "OAS_LANG", "OAS_PROJECTS_DIR", "OAS_PROFILE_DIR", "OAS_SOURCES_DIRS", "OAS_I18N_STRICT")


def _env(tmp: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in OAS}
    (tmp / "cfg.json").write_text("{}", encoding="utf-8")
    env.update({"PYTHONIOENCODING": "utf-8", "OAS_CONFIG": str(tmp / "cfg.json"), "OAS_PROFILE_DIR": "none"})
    return env


def _studio(env, *args, cwd=None):
    return subprocess.run([sys.executable, str(ROOT / "run_studio.py"), *map(str, args)], env=env, cwd=cwd,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)


def _files(folder: Path) -> dict:
    return {str(p.relative_to(folder)): (p.stat().st_size, p.stat().st_mtime_ns) for p in folder.rglob("*")
            if p.is_file()}


def _fake_project(root: Path, **extra) -> Path:
    p = root / "reference project"
    (p / "output").mkdir(parents=True)
    (p / "analysis").mkdir()
    data = {"source_dir": str(root / "src"), "output_dir": str(p / "output"), "target_duration_s": 10}
    data.update(extra)
    (p / "project.json").write_text(json.dumps(data), encoding="utf-8")
    (p / "output" / "final.mp4").write_bytes(b"reference film")
    return p


def _link_dir(link: Path, target: Path) -> str | None:
    """A Windows junction (no privileges needed) or a symbolic link elsewhere; None when neither can be made."""
    if os.name == "nt":
        r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
        if r.returncode == 0:
            return "junction"
    try:
        os.symlink(target, link, target_is_directory=True)
        return "symlink"
    except (OSError, NotImplementedError):
        return None


@requires_ffmpeg
class TestT05Incident(unittest.TestCase):
    """The real situation: a reference project with an absolute output_dir, copied and rendered."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="oas_sandbox_"))
        cls.env = _env(cls.tmp)
        src = cls.tmp / "src"
        src.mkdir()
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=3", "-f",
                        "lavfi", "-i", "sine=f=440:d=3:sample_rate=48000", "-ac", "2", "-c:v", "libx264", "-c:a",
                        "aac", "-shortest", str(src / "20250131_100000.mp4")], check=True)
        cls.ref = cls.tmp / "Projekty" / "reference T05"
        r = _studio(cls.env, "prepare", cls.ref, "--source", src, "--duration", 3)
        assert r.returncode == 0, r.stdout + r.stderr
        media = json.loads((cls.ref / "media.json").read_text(encoding="utf-8"))["media"]
        tl = {"schema_version": "0.1", "fps": 30, "width": 320, "height": 180, "duration_s": 2.0, "clips": [
            {"id": "c1", "kind": "flat", "media_id": media[0]["id"], "source_in_s": 0.5, "source_out_s": 2.5,
             "timeline_start_s": 0}]}
        (cls.ref / "timeline.json").write_text(json.dumps(tl), encoding="utf-8")
        assert Path(json.loads((cls.ref / "project.json").read_text(encoding="utf-8"))["output_dir"]).is_absolute()

    @classmethod
    def tearDownClass(cls):
        rmtree_all(cls.tmp)

    def test_S01_plain_copy_writes_into_the_reference_and_the_check_catches_it(self):
        ws = self.tmp / "ws plain"
        naive = ws / self.ref.name
        shutil.copytree(self.ref, naive, ignore=shutil.ignore_patterns("output", "render", "logs"))
        problems = sb.check(naive, ws)
        self.assertTrue(any("output_dir" in p and str(self.ref) in p for p in problems), problems)
        with self.assertRaises(SystemExit) as e:  # the guarded run refuses and runs nothing
            sb.run(naive, ["render", str(naive), "--profile", "preview"], root=str(ws), env=self.env)
        self.assertEqual(e.exception.code, sb.EXIT_PROBLEM)
        self.assertFalse((self.ref / "output" / "preview.mp4").exists())
        # without the guard the incident is real: the copy's render lands in the reference project
        before = _files(self.ref)
        _studio(self.env, "render", naive, "--profile", "preview")
        leaked = (self.ref / "output" / "preview.mp4")
        self.assertTrue(leaked.exists())
        self.assertNotEqual(before, _files(self.ref))
        for p in (self.ref / "output").glob("*"):  # temporary synthetic project of this test only
            p.unlink()

    def test_S02_sandbox_copy_renders_only_inside_the_workspace(self):
        ws = self.tmp / "ws sandbox ěš"
        before = _files(self.ref)
        copy = sb.copy_project(self.ref, ws)
        self.assertEqual(sb.check(copy, ws), [])
        mark = json.loads((copy / sb.MARK).read_text(encoding="utf-8"))
        self.assertEqual(mark["rewritten"]["output_dir"]["original"], str(self.ref / "output"))
        rc = sb.run(copy, ["render", str(copy), "--profile", "preview"], env=self.env, quiet=True)
        self.assertEqual(rc, 0)
        self.assertTrue((copy / "output" / "preview.mp4").exists())
        self.assertEqual(before, _files(self.ref))  # the reference project did not change at all


class TestChecks(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="oas_sandbox_"))
        self.ws = self.tmp / "workspace"
        self.ws.mkdir()

    def tearDown(self):
        rmtree_all(self.tmp)

    def _copy_with(self, **project) -> Path:
        c = self.ws / "copy"
        c.mkdir()
        (c / "project.json").write_text(json.dumps(project), encoding="utf-8")
        return c

    def test_S03_relative_paths_are_resolved_against_the_working_folder(self):
        c = self._copy_with(source_dir=str(self.tmp), output_dir="../../escape")
        self.assertTrue(any("output_dir" in p for p in sb.check(c, self.ws)))
        c2 = self.ws / "copy2"
        c2.mkdir()
        (c2 / "project.json").write_text(json.dumps({"output_dir": "output"}), encoding="utf-8")
        self.assertEqual(sb.check(c2, self.ws), [])
        self.assertTrue(sb.check(c2, self.ws, cwd=self.tmp))  # relative to a working folder outside = outside

    def test_S04_other_writable_dirs_and_read_only_source(self):
        c = self._copy_with(source_dir=str(self.tmp / "media"), output_dir=str(self.ws / "copy" / "output"),
                            cache_dir=str(self.tmp / "cache"))
        problems = sb.check(c, self.ws)
        self.assertEqual(len(problems), 1)
        self.assertIn("cache_dir", problems[0])  # source_dir outside is allowed: only read
        ref = _fake_project(self.tmp, cache_dir=str(self.tmp / "cache"))
        copy = sb.copy_project(ref, self.tmp / "ws2")
        self.assertEqual(sb.check(copy, self.tmp / "ws2"), [])
        proj = json.loads((copy / "project.json").read_text(encoding="utf-8"))
        self.assertEqual(proj["source_dir"], str(self.tmp / "src"))  # source media are not moved
        self.assertTrue(proj["cache_dir"].startswith(str(copy)))

    def test_S05_links_and_junctions_pointing_outside_are_found(self):
        outside = self.tmp / "reference output"
        outside.mkdir()
        c = self._copy_with(output_dir=str(self.ws / "copy" / "output"))
        kind = _link_dir(c / "output", outside)
        if not kind:
            self.skipTest("[A] neither a junction nor a symbolic link can be created here")
        problems = sb.check(c, self.ws)
        self.assertTrue(any("output_dir" in p for p in problems), problems)  # resolved through the link
        self.assertTrue(any(str(outside) in p for p in problems))
        # a link deeper inside the copy (render/ -> outside) is found by the scan as well
        os.rmdir(c / "output") if kind == "junction" else os.unlink(c / "output")
        (c / "analysis").mkdir()
        _link_dir(c / "analysis" / "cache", outside)
        self.assertTrue(any(str(outside) in p for p in sb.check(c, self.ws)))

    def test_S06_a_change_of_a_protected_folder_fails_the_run(self):
        protected = _fake_project(self.tmp)
        c = self._copy_with(output_dir="output")
        fake = self.tmp / "fake studio"
        fake.mkdir()
        (fake / "run_studio.py").write_text(
            "import sys, pathlib\npathlib.Path(sys.argv[1], 'output', 'final.mp4').write_bytes(b'overwritten')\n",
            encoding="utf-8")
        with self.assertRaises(SystemExit) as e:
            sb.run(c, [str(protected)], root=str(self.ws), protect=[str(protected)], studio=fake)
        self.assertEqual(e.exception.code, sb.EXIT_CHANGED)
        self.assertIn("final.mp4", str(e.exception))

    def test_S07_temp_is_redirected_and_copies_are_never_nested_or_reused(self):
        c = self._copy_with(output_dir="output")
        fake = self.tmp / "fake studio"
        fake.mkdir()
        (fake / "run_studio.py").write_text(
            "import tempfile, pathlib\npathlib.Path('temp.txt').write_text(tempfile.gettempdir())\n", encoding="utf-8")
        self.assertEqual(sb.run(c, ["x"], root=str(self.ws), protect=[], studio=fake), 0)
        self.assertTrue(sb.inside(sb.real((c / "temp.txt").read_text()), sb.real(self.ws)))
        ref = _fake_project(self.tmp)
        with self.assertRaises(SystemExit):
            sb.copy_project(ref, ref / "inside")
        sb.copy_project(ref, self.tmp / "ws3")
        with self.assertRaises(SystemExit):
            sb.copy_project(ref, self.tmp / "ws3")

    def test_S08_cli_exit_codes(self):
        ref = _fake_project(self.tmp)
        naive = self.ws / "naive"
        shutil.copytree(ref, naive)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err:
            self.assertEqual(sb.main(["check", str(naive), "--root", str(self.ws)]), sb.EXIT_PROBLEM)
            self.assertEqual(sb.main(["run", str(naive), "--root", str(self.ws), "--", "validate", str(naive)]),
                             sb.EXIT_PROBLEM)
            self.assertEqual(sb.main(["copy", str(ref), str(self.tmp / "ws4")]), 0)
            self.assertEqual(sb.main(["check", str(self.tmp / "ws4" / ref.name)]), 0)
        self.assertIn("output_dir", err.getvalue())
        self.assertEqual(_files(ref)["output\\final.mp4" if os.name == "nt" else "output/final.mp4"][0], 14)

    def test_S09_a_plain_copy_next_to_the_original_is_never_guessed_safe(self):
        """Review finding: without .sandbox.json and --root the copy's parent folder must not become the workspace -
        a plain copy next to the original (projects/T05 + projects/T05_copy) would pass as isolated."""
        projects = self.tmp / "projects"
        ref = _fake_project(projects)
        naive = projects / "T05_copy"
        shutil.copytree(ref, naive)
        with self.assertRaises(SystemExit) as e:
            sb.check(naive, sb._workspace(naive, None))
        self.assertEqual(e.exception.code, sb.EXIT_PROBLEM)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(sb.main(["check", str(naive)]), sb.EXIT_PROBLEM)
            self.assertEqual(sb.main(["run", str(naive), "--", "validate", str(naive)]), sb.EXIT_PROBLEM)

    def test_S10_relative_copy_path(self):
        ref = _fake_project(self.tmp)
        copy = sb.copy_project(ref, self.tmp / "ws5")
        old = os.getcwd()
        try:
            os.chdir(self.tmp)
            rel = Path("ws5") / ref.name
            paths = dict(sb.writable_paths(rel))
            self.assertEqual(sb._norm(paths["output"]), sb._norm(sb.real(copy / "output")))
            self.assertEqual(sb._norm(paths["output_dir"]), sb._norm(sb.real(copy / "output")))
            self.assertEqual(sb.check(rel, Path("ws5")), [])
        finally:
            os.chdir(old)

    def test_S11_source_media_original_folders_and_the_tool_are_always_protected(self):
        ref = _fake_project(self.tmp, cache_dir=str(self.tmp / "shared cache"))
        (self.tmp / "src").mkdir()
        (self.tmp / "src" / "clip.mp4").write_bytes(b"original media")
        copy = sb.copy_project(ref, self.tmp / "ws6")
        fake = self.tmp / "fake studio"
        fake.mkdir()
        guarded = [sb._norm(p) for p in sb.protected(copy, sb.real(self.tmp / "ws6"), studio=fake)]
        for must in (ref, self.tmp / "src", self.tmp / "shared cache", fake):
            self.assertIn(sb._norm(sb.real(must)), guarded)
        for target in ("src/clip.mp4", "fake studio/reports.json"):  # writes into source media / the tool folder
            (fake / "run_studio.py").write_text(
                f"import pathlib\npathlib.Path(r'{self.tmp}', '{target}').write_bytes(b'changed')\n", encoding="utf-8")
            with self.assertRaises(SystemExit) as e:
                sb.run(copy, ["x"], studio=fake)
            self.assertEqual(e.exception.code, sb.EXIT_CHANGED, target)


if __name__ == "__main__":
    unittest.main()
