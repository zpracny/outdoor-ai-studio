"""P2 portability: configuration priority, no fixed drives, fonts, FFmpeg lookup, QSV-free operation, installation
into another folder (spaces, Czech and other Unicode characters), repeated installation, protection of an existing
configuration and of foreign skills. Categories: see tests/_support.py ([C] = needs FFmpeg / font)."""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _support import requires_ffmpeg, rmtree_all, tr, tr_all  # noqa: E402

from studio import config  # noqa: E402
from studio.common import ff_escape  # noqa: E402

UNICODE_NAME = "Výlet s mezerou – Žluťoučký kůň 日本 ß"
OAS_VARS = ("OAS_CONFIG", "OAS_PROJECTS_DIR", "OAS_SOURCES_DIRS", "OAS_FONT_FILE", "OAS_FFMPEG", "OAS_FFPROBE",
            "OAS_HWACCEL", "OAS_TESTS_PUBLIC", "OAS_PROFILE_DIR")


@contextlib.contextmanager
def isolated(root: Path, **env):
    """config sees only `root` as the tool folder, an empty APPDATA and no OAS_* variables (plus `env`)."""
    appdata = root.parent / f"_appdata_{root.name}"  # outside the tool folder
    appdata.mkdir(parents=True, exist_ok=True)
    clean = {k: v for k, v in os.environ.items() if k not in OAS_VARS}
    clean.update({"APPDATA": str(appdata), "XDG_CONFIG_HOME": str(appdata)})
    clean.update({k: str(v) for k, v in env.items()})
    with mock.patch.dict(os.environ, clean, clear=True), mock.patch.object(config, "ROOT", root):
        yield


def copy_tool(dst: Path) -> Path:
    """A copy of the tool (code, tools, skills, docs) as a new user would unpack it."""
    ign = shutil.ignore_patterns("__pycache__", "*.pyc", "studio_config.json")
    dst.mkdir(parents=True, exist_ok=True)
    for name in ("run_studio.py", "AGENTS.md", "CLAUDE.md"):
        shutil.copy2(ROOT / name, dst / name)
    for d in ("studio", "tools", "skills", "templates", "docs"):
        shutil.copytree(ROOT / d, dst / d, ignore=ign)
    return dst


def subenv(home: Path, path: str | None = None, **extra) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in OAS_VARS}
    env.update({"APPDATA": str(home / "AppData"), "USERPROFILE": str(home), "HOME": str(home),
                "XDG_CONFIG_HOME": str(home / ".config"), "PYTHONIOENCODING": "utf-8"})
    if path is not None:
        env["PATH"] = path
    env.update({k: str(v) for k, v in extra.items()})
    return env


def run_py(args: list, cwd: Path, env: dict, timeout: int = 300) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable] + [str(a) for a in args], cwd=str(cwd), env=env, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=timeout)


def path_without(*names: str) -> str:
    """PATH without the folders that contain the given programs (python stays reachable via sys.executable)."""
    # every PATH folder that contains one of the programs, not only the first hit of shutil.which: on Ubuntu /bin
    # is a link to /usr/bin and FFmpeg stayed reachable (CI regression P6, test P20)
    def has(d: str) -> bool:
        return any(shutil.which(n, path=d) for n in names) if d else False
    return os.pathsep.join(d for d in os.environ.get("PATH", "").split(os.pathsep) if not has(d))


class TmpCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="oas_port_")) / UNICODE_NAME
        self.tmp.mkdir(parents=True)

    def tearDown(self):
        rmtree_all(self.tmp.parent)


# ================================================================ configuration (category A)

class TestConfigPriority(TmpCase):
    def test_P1_missing_configuration_uses_defaults(self):
        root = self.tmp / "nastroj"
        root.mkdir()
        with isolated(root):
            s = config.summary()
            self.assertIsNone(s["config_file"])
            self.assertEqual(s["hwaccel"], {"value": "qsv", "source": "default"})  # = 0.3.3 behaviour (P4.1: machine source)
            self.assertIsNone(config.projects_dir(required=False))
            with self.assertRaises(SystemExit) as e:
                config.projects_dir()
            self.assertIn("--projects", str(e.exception))
            self.assertEqual(e.exception.id, "config.projects_unknown")

    def test_P2_priority_parameter_env_file_auto(self):
        root = self.tmp / "nastroj"
        root.mkdir()
        (root.parent / "Projekty").mkdir()  # sibling folder = automatic detection (layout of 0.3.3)
        f_dir, e_dir, p_dir = self.tmp / "ze souboru", self.tmp / "z proměnné", self.tmp / "z parametru"
        with isolated(root):
            self.assertEqual(config.resolve("projects_dir"), (str(root.parent / "Projekty"), "auto"))
            self.assertEqual(config.source_text("auto"), tr("config.source.auto"))
            (root / config.CONFIG_NAME).write_text(json.dumps({"projects_dir": str(f_dir)}), encoding="utf-8")
            self.assertEqual(config.projects_dir(), f_dir)
            with mock.patch.dict(os.environ, {"OAS_PROJECTS_DIR": str(e_dir)}):
                self.assertEqual(config.projects_dir(), e_dir)
                self.assertEqual(config.projects_dir(str(p_dir)), p_dir)  # explicit parameter always wins

    def test_P3_config_file_locations_and_relative_paths(self):
        root = self.tmp / "nastroj"
        root.mkdir()
        with isolated(root):
            user = config._user_config_dir() / config.CONFIG_NAME
            user.parent.mkdir(parents=True)
            user.write_text(json.dumps({"projects_dir": "relativni/projekty"}), encoding="utf-8")
            self.assertEqual(config.config_path(), user)
            self.assertEqual(config.projects_dir(), (user.parent / "relativni" / "projekty").resolve())
            (root / config.CONFIG_NAME).write_text("{}", encoding="utf-8")  # tool folder has precedence
            self.assertEqual(config.config_path(), root / config.CONFIG_NAME)
            other = self.tmp / "jiný soubor.json"
            other.write_text(json.dumps({"hwaccel": "none"}), encoding="utf-8")
            with mock.patch.dict(os.environ, {"OAS_CONFIG": str(other)}):
                self.assertEqual(config.config_path(), other)
                self.assertIsNone(config.hwaccel())

    def test_P4_invalid_configuration_is_reported_clearly(self):
        root = self.tmp / "nastroj"
        root.mkdir()
        cfg = root / config.CONFIG_NAME
        with isolated(root):
            cfg.write_text('{"projects_dir": "x",\n "font_file": }', encoding="utf-8")
            with self.assertRaises(SystemExit) as e:
                config.summary()
            self.assertEqual((e.exception.id, e.exception.params["line"]), ("config.invalid_json", 2))
            self.assertIn(str(cfg), str(e.exception))
            # P4.1: each problem by its message id (+ the offending key / value still named in the message)
            for bad, mid, needle in (({"projekty": "x"}, "config.v.unknown_key", "'projekty'"),
                                     ({"hwaccel": "cuda"}, "config.v.one_of", "hwaccel"),
                                     ({"sources_dirs": "x"}, "config.v.sources_dirs", "sources_dirs"),
                                     ({"font_file": 5}, "config.v.path", "font_file"),
                                     ([1, 2], "config.v.not_object", "")):
                self.assertIn(mid, [x.id for x in config.validate(bad)])
                cfg.write_text(json.dumps(bad), encoding="utf-8")
                with self.assertRaises(SystemExit) as e:
                    config.summary()
                self.assertEqual(e.exception.id, "config.invalid")
                self.assertIn(needle, str(e.exception))
            cfg.write_text(json.dumps({"_comment": "ok", "projects_dir": None}), encoding="utf-8")
            self.assertEqual(config.summary()["config_file"], str(cfg))
            with mock.patch.dict(os.environ, {"OAS_CONFIG": str(self.tmp / "neexistuje.json")}):
                with self.assertRaises(SystemExit) as e:
                    config.config_path()
                self.assertEqual(e.exception.id, "config.oas_config_missing")
                self.assertIn("neexistuje.json", str(e.exception))
            with mock.patch.dict(os.environ, {"OAS_HWACCEL": "gpu"}):
                with self.assertRaises(SystemExit):
                    config.hwaccel()

    def test_P5_init_never_overwrites_existing_configuration(self):
        cfg = self.tmp / config.CONFIG_NAME
        created, _ = config.init_file(cfg, {"projects_dir": str(self.tmp / "p")})
        self.assertTrue(created)
        before = cfg.read_bytes()
        created, msg = config.init_file(cfg, {"projects_dir": "jiná"})
        self.assertFalse(created)
        self.assertEqual(msg, tr("config.init_exists", path=cfg))  # kept unchanged
        self.assertEqual(cfg.read_bytes(), before)
        with self.assertRaises(SystemExit):
            config.init_file(self.tmp / "b.json", {"hwaccel": "ano"})

    def test_P6_sources_dirs_from_env_and_sibling_folder(self):
        root = self.tmp / "nastroj"
        root.mkdir()
        for d in ("Podklady/2025-07", "Podklady/2026_05"):
            (root.parent / d).mkdir(parents=True)
        with isolated(root):
            self.assertEqual([p.name for p in config.sources_dirs()], ["2025-07", "2026_05"])
            with mock.patch.dict(os.environ, {"OAS_SOURCES_DIRS": os.pathsep.join(["a b", "č"])}):
                self.assertEqual([str(p) for p in config.sources_dirs()], ["a b", "č"])


class TestNoFixedPaths(unittest.TestCase):
    """The functional code must not need a particular drive (H:, D:) or the author's folders."""
    # public code: must exist everywhere; internal regression tools (P3: not in the public scope, they need the
    # private reference projects) are checked wherever they are present
    PUBLIC = [*ROOT.glob("studio/*.py"), ROOT / "run_studio.py", ROOT / "doctor.ps1", ROOT / "install.ps1",
              ROOT / "tools" / "install.py", ROOT / "tools" / "install_skills.py", ROOT / "tools" / "run_tests.py",
              ROOT / "tools" / "check_translations.py", ROOT / "tools" / "check_public.py",
              ROOT / "tools" / "check_docs.py", ROOT / "tools" / "check_i18n.py", ROOT / "tools" / "uninstall.py", ROOT / "tools" / "export_public.py",
              *ROOT.glob("tools/media_guard/*.py")]
    INTERNAL = [ROOT / "tools" / n for n in ("regression_matrix.py", "remeasure_v031.py", "check_baseline.py",
                                             "anonymize_fixtures.py")]
    FILES = sorted([*PUBLIC, *(f for f in INTERNAL if f.exists())])
    ALLOWED = {("studio/config.py", '"C:/Windows"'),  # only a fallback when WINDIR / SystemRoot are not set
               ("studio/qa.py", '"I:\\s+(-?[\\d.]+) LUFS"')}  # regular expression of the loudness summary, not a path

    def test_P7_no_drive_letter_literals(self):
        self.assertEqual([f for f in self.PUBLIC if not f.exists()], [])
        rx = re.compile(r"""["'][A-Za-z]:[\\/][^"']*["']""")
        found = []
        for f in self.FILES:
            rel = f.relative_to(ROOT).as_posix()
            for m in rx.finditer(f.read_text(encoding="utf-8")):
                if (rel, m.group(0)) not in self.ALLOWED:
                    found.append(f"{rel}: {m.group(0)}")
        self.assertEqual(found, [])
        for f in self.FILES:
            self.assertNotIn("Insta360/Claude", f.read_text(encoding="utf-8").replace("\\", "/"), f)  # public-check: allow


# ================================================================ fonts and tools (category A, uses files only)

class TestFontLookup(TmpCase):
    def _fontdir(self, *names):
        d = self.tmp / "písma"
        d.mkdir(exist_ok=True)
        for n in names:
            (d / n).write_bytes(b"\x00\x01\x00\x00fake ttf")
        return d

    def test_P8_arial_first_as_in_033(self):
        d = self._fontdir("DejaVuSans.ttf", "arial.ttf")
        with isolated(self.tmp), mock.patch.object(config, "font_dirs", lambda: [d]):
            self.assertEqual(config.resolve("font_file")[0], (d / "arial.ttf").as_posix())
            self.assertTrue(config.font_file().isascii())

    def test_P9_fallback_font_when_arial_missing(self):
        d = self._fontdir("DejaVuSans.ttf", "segoeui.ttf")
        with isolated(self.tmp), mock.patch.object(config, "font_dirs", lambda: [d]):
            self.assertEqual(Path(config.resolve("font_file")[0]).name, "DejaVuSans.ttf")
            self.assertEqual(Path(config.font_file()).read_bytes(), (d / "DejaVuSans.ttf").read_bytes())
            self.assertEqual(config.resolve("font_file")[1], "auto")

    def test_P10_missing_font_clear_error(self):
        d = self._fontdir()
        with isolated(self.tmp), mock.patch.object(config, "font_dirs", lambda: [d]):
            with self.assertRaises(SystemExit) as e:
                config.font_file()
            self.assertIn("OAS_FONT_FILE", str(e.exception))

    def test_P11_explicit_font_wins_and_must_exist(self):
        d = self._fontdir("arial.ttf")
        mine = self.tmp / "moje písmo" / "Můj font.ttf"
        mine.parent.mkdir()
        mine.write_bytes(b"x")
        with isolated(self.tmp, OAS_FONT_FILE=mine), mock.patch.object(config, "font_dirs", lambda: [d]):
            self.assertEqual(config.resolve("font_file"), (str(mine), "env OAS_FONT_FILE"))
            self.assertEqual(config.source_text("env OAS_FONT_FILE"), tr("config.source.env", name="OAS_FONT_FILE"))
            self.assertEqual(Path(config.font_file()).read_bytes(), b"x")
        with isolated(self.tmp, OAS_FONT_FILE=self.tmp / "chybí.ttf"):
            with self.assertRaises(SystemExit) as e:
                config.font_file()
            self.assertEqual(e.exception.id, "config.font_missing_configured")
            self.assertIn("chybí.ttf", str(e.exception))

    def test_P12_ffmpeg_lookup_and_missing_ffmpeg(self):
        with isolated(self.tmp, OAS_FFMPEG=self.tmp / "ffmpeg.exe"):
            with self.assertRaises(SystemExit) as e:
                config.tool_path("ffmpeg")
            self.assertEqual(e.exception.id, "config.tool_missing_configured")
            self.assertIn(str(self.tmp / "ffmpeg.exe"), str(e.exception))
        fake = self.tmp / "bin" / "ffmpeg.exe"
        fake.parent.mkdir()
        fake.write_bytes(b"")
        with isolated(self.tmp, OAS_FFMPEG=fake):
            self.assertEqual(config.tool_path("ffmpeg"), str(fake))
        with isolated(self.tmp), mock.patch("studio.config.shutil.which", return_value=None):
            with self.assertRaises(SystemExit) as e:
                config.tool_path("ffprobe")
            self.assertIn("winget install Gyan.FFmpeg", str(e.exception))
            self.assertEqual(e.exception.id, "config.tool_not_in_path")

    def test_P13_no_qsv_configuration(self):
        from studio import cli
        with isolated(self.tmp):
            self.assertEqual(cli._hwaccel(False), "qsv")  # 0.3.3: try QSV, software fallback
            self.assertIsNone(cli._hwaccel(True))        # --no-hw always wins
        with isolated(self.tmp, OAS_HWACCEL="none"):
            self.assertIsNone(cli._hwaccel(False))

    def test_P14_font_path_with_spaces_and_unicode_is_escaped_for_ffmpeg(self):
        p = "C:/Users/Jiří Novák/Písma/Můj font: nový.ttf"
        self.assertEqual(ff_escape(p), "C\\:/Users/Jiří Novák/Písma/Můj font\\: nový.ttf")

    def test_P15_configuration_lookup_has_no_side_effects(self):
        root = self.tmp / "nastroj"
        root.mkdir()
        with isolated(root):
            config.summary()
        self.assertEqual(sorted(p.name for p in root.iterdir()), [])
        self.assertEqual(list((root.parent / "_appdata_nastroj").iterdir()), [])


# ================================================================ skills installer (category A)

class TestNotVersioned(unittest.TestCase):
    """P2 closure: the user's studio_config.json, font copies and any font file never enter the repository or a
    distribution copy made from it."""

    def test_P30_gitignore_and_tracked_files(self):
        gi = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        for pat in ("studio_config.json", ".cache/", "*.ttf", "*.otf", "*.ttc"):
            self.assertIn(pat, gi)
        if not (ROOT / ".git").exists() or not shutil.which("git"):
            self.skipTest("[A] copy without Git – the check of versioned files runs only in the repository")
        r = subprocess.run(["git", "ls-files"], cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8")
        files = r.stdout.splitlines()
        bad = [f for f in files if f.endswith(("studio_config.json", ".ttf", ".otf", ".ttc", ".woff", ".woff2"))
               or f.startswith(".cache/")]
        self.assertEqual(bad, [])
        r = subprocess.run(["git", "check-ignore", "-q", "studio_config.json"], cwd=str(ROOT))
        self.assertEqual(r.returncode, 0)


class TestTempCleanup(unittest.TestCase):
    def test_P31_rmtree_all_removes_read_only_render_snapshots(self):
        """P2 closure: render snapshots are read-only on purpose; the tests' cleanup must still remove them."""
        d = Path(tempfile.mkdtemp(prefix="oas_clean_"))
        f = d / "projekt" / "render" / "preview_v2" / "timeline.json"
        f.parent.mkdir(parents=True)
        f.write_text("{}", encoding="utf-8")
        os.chmod(f, stat.S_IREAD)
        rmtree_all(d)
        self.assertFalse(d.exists())


class TestSkillInstaller(TmpCase):
    def test_P16_repeated_install_and_foreign_skill_protection(self):
        sys.path.insert(0, str(ROOT / "tools"))
        import install_skills
        tgt = self.tmp / ".claude" / "skills"
        with contextlib.redirect_stdout(open(os.devnull, "w", encoding="utf-8")):
            self.assertEqual(install_skills.main(str(tgt)), 0)
            first = {f: f.read_bytes() for f in tgt.glob("*/SKILL.md")}
            self.assertEqual(len(first), 20)
            self.assertEqual(install_skills.main(str(tgt)), 0)  # repeat = no change
            self.assertEqual({f: f.read_bytes() for f in tgt.glob("*/SKILL.md")}, first)
            foreign = tgt / "video-editing" / "SKILL.md"
            foreign.write_text("---\nname: video-editing\n---\njiný skill uživatele\n", encoding="utf-8")
            self.assertEqual(install_skills.main(str(tgt)), 2)  # skipped with a warning
            self.assertIn("jiný skill uživatele", foreign.read_text(encoding="utf-8"))
            self.assertEqual(install_skills.main(str(tgt), force=True), 0)
            self.assertNotIn("jiný skill uživatele", foreign.read_text(encoding="utf-8"))
            self.assertTrue(list(foreign.parent.glob("SKILL.md.bak-*")))  # backup of the replaced skill
            own = tgt / "audio-design" / "SKILL.md"  # our skill changed by the user -> NOT overwritten (A1 P2 closure)
            own.write_text(own.read_text(encoding="utf-8").replace("audio-design", "audio-design-upraveny"), encoding="utf-8")
            self.assertEqual(install_skills.main(str(tgt)), 2)
            self.assertIn("audio-design-upraveny", own.read_text(encoding="utf-8"))
            self.assertEqual(install_skills.main(str(self.tmp / ".agents" / "skills"), agent="codex"), 0)
            self.assertEqual(len(list((self.tmp / ".agents" / "skills").glob("*/SKILL.md"))), 20)

    def _install(self, tgt, **kw):
        sys.path.insert(0, str(ROOT / "tools"))
        import install_skills
        buf = __import__("io").StringIO()
        with contextlib.redirect_stdout(buf):
            rc = install_skills.main(str(tgt), **kw)
        return rc, buf.getvalue(), install_skills

    def test_P25_update_own_unmodified_skill_without_backup(self):
        tgt = self.tmp / "skills"
        rc, _, mod = self._install(tgt)
        man = tgt / mod.MANIFEST
        f = tgt / "video-vision" / "SKILL.md"
        old = f.read_text(encoding="utf-8") + "\n(starší verze nástroje)\n"  # = what an older release installed
        f.write_text(old, encoding="utf-8")
        data = json.loads(man.read_text(encoding="utf-8"))
        data["skills"]["video-vision"] = mod._sha(old)
        man.write_text(json.dumps(data), encoding="utf-8")
        rc, out, _ = self._install(tgt)
        self.assertEqual(rc, 0, out)
        self.assertIn(tr("skills_install.updated_clean", path=f), out)
        self.assertEqual(f.read_text(encoding="utf-8"), mod.render(ROOT / "skills" / "video-vision" / "SKILL.md"))
        self.assertEqual(list(f.parent.glob("SKILL.md.bak-*")), [])

    def test_P26_user_modified_skill_is_kept_force_replaces_with_backup(self):
        tgt = self.tmp / "skills"
        self._install(tgt)
        f = tgt / "shot-diversity" / "SKILL.md"
        mine = f.read_text(encoding="utf-8") + "\nMoje vlastní pravidlo.\n"
        f.write_text(mine, encoding="utf-8")
        rc, out, _ = self._install(tgt)
        self.assertEqual(rc, 2)
        self.assertIn(tr("skills_install.skipped", path=f, why=tr("skills_install.why_user_edit")), out)
        self.assertEqual(f.read_text(encoding="utf-8"), mine)
        rc, out, _ = self._install(tgt)  # still protected on a repeated run (manifest keeps the old record)
        self.assertEqual((rc, f.read_text(encoding="utf-8")), (2, mine))
        rc, out, mod = self._install(tgt, force=True)
        self.assertEqual(rc, 0)
        baks = list(f.parent.glob("SKILL.md.bak-*"))
        self.assertEqual(len(baks), 1)
        self.assertEqual(baks[0].read_text(encoding="utf-8"), mine)
        self.assertNotIn("Moje vlastní pravidlo", f.read_text(encoding="utf-8"))

    def test_P27_legacy_install_without_manifest_updated_with_backup_and_warning(self):
        tgt = self.tmp / "skills"
        rc, _, mod = self._install(tgt)
        (tgt / mod.MANIFEST).unlink()  # = installation made by the 0.3.3 installer
        f = tgt / "color-grading" / "SKILL.md"
        legacy = f.read_text(encoding="utf-8").replace("color-grading", "color-grading-0.3.3")
        f.write_text(legacy, encoding="utf-8")
        rc, out, _ = self._install(tgt)
        self.assertEqual(rc, 0)
        self.assertIn(tr("skills_install.updated_legacy", path=f,
                         backup=next(f.parent.glob("SKILL.md.bak-*")).name), out)
        self.assertEqual([b.read_text(encoding="utf-8") for b in f.parent.glob("SKILL.md.bak-*")], [legacy])
        self.assertTrue((tgt / mod.MANIFEST).is_file())

    def test_P28_dry_run_writes_nothing(self):
        tgt = self.tmp / "skills"
        rc, out, mod = self._install(tgt, dry_run=True)
        self.assertEqual(rc, 0)
        self.assertFalse(tgt.exists())

    def test_P17_installed_text_points_to_this_tool_folder(self):
        sys.path.insert(0, str(ROOT / "tools"))
        import install_skills
        txt = install_skills.render(ROOT / "skills" / "outdoor-video-director" / "SKILL.md")
        self.assertIn(f'python "{ROOT.as_posix()}/run_studio.py"', txt)
        self.assertNotIn("{CLI}", txt)
        self.assertNotIn("{R}", txt)


# ================================================================ real installation into another folder (C)

@requires_ffmpeg
class TestPathWithout(TmpCase):
    def test_P31_path_without_drops_every_folder_with_the_program(self):
        """CI regression P6: the same program reachable through two PATH folders (/bin and /usr/bin)."""
        exe = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
        dirs = [self.tmp / "a", self.tmp / "b", self.tmp / "c"]
        for d in dirs:
            d.mkdir()
        for d in dirs[:2]:
            (d / exe).write_bytes(b"")
            (d / exe).chmod(0o755)
        old = os.environ.get("PATH", "")
        os.environ["PATH"] = os.pathsep.join(str(d) for d in dirs)
        try:
            rest = path_without("ffmpeg")
        finally:
            os.environ["PATH"] = old
        self.assertEqual(rest.split(os.pathsep), [str(dirs[2])])
        self.assertIsNone(shutil.which("ffmpeg", path=rest))


class TestInstallElsewhere(TmpCase):
    """Copy of the tool in a folder with spaces + Czech + other Unicode characters, on the temp drive (usually another
    drive than the repository), with an empty user profile: install twice, keep an existing configuration."""

    def setUp(self):
        super().setUp()
        self.tool = copy_tool(self.tmp / "Nástroje 2026" / "outdoor ai studio")
        self.home = self.tmp / "uživatel Jiří"
        self.home.mkdir()
        self.ws = self.tmp / "Pracovní složka"
        self.proj = self.tmp / "Moje projekty – Údolí"

    def _install(self, *extra):
        return run_py([self.tool / "tools" / "install.py", "--workspace", self.ws, "--projects-dir", self.proj,
                       "--no-qsv-test", *extra], self.tmp, subenv(self.home))

    def test_P18_install_twice_in_unicode_folder(self):
        r1 = self._install("--codex")
        self.assertEqual(r1.returncode, 0, r1.stdout[-1500:] + r1.stderr[-1500:])
        cfg = self.tool / config.CONFIG_NAME
        data = json.loads(cfg.read_text(encoding="utf-8"))
        self.assertEqual(Path(data["projects_dir"]), self.proj.resolve())
        self.assertTrue(self.proj.is_dir())
        skills = sorted(self.ws.glob(".claude/skills/*/SKILL.md"))
        self.assertEqual(len(skills), 20)
        self.assertEqual(len(list(self.ws.glob(".agents/skills/*/SKILL.md"))), 20)
        self.assertIn(self.tool.as_posix(), skills[0].read_text(encoding="utf-8"))
        cfg_before, sk_before = cfg.read_bytes(), {p: p.read_bytes() for p in skills}
        r2 = self._install()
        self.assertEqual(r2.returncode, 0, r2.stdout[-1500:])
        self.assertTrue(any(x in r2.stdout for x in tr_all("install.config_existing", path=cfg)), r2.stdout[-800:])
        self.assertTrue(any(x in r2.stdout for x in tr_all("skills_install.summary", total=20, agent="claude",
                                                             installed=0, updated=0, unchanged=20, skipped=0)))
        self.assertEqual(cfg.read_bytes(), cfg_before)
        self.assertEqual({p: p.read_bytes() for p in skills}, sk_before)
        r = run_py([self.tool / "run_studio.py", "config", "show"], self.tmp, subenv(self.home))
        s = json.loads(r.stdout)
        self.assertEqual(s["config_file"], str(cfg))
        self.assertNotIn("Insta360", r.stdout)  # nothing of the original computer is used

    def test_P19_existing_user_configuration_is_kept(self):
        cfg = self.tool / config.CONFIG_NAME
        mine = '{\n  "_about": "moje",\n  "projects_dir": "D:/nikde",\n  "hwaccel": "none"\n}\n'
        cfg.write_text(mine, encoding="utf-8")
        r = self._install()
        self.assertEqual(r.returncode, 0, r.stdout[-1500:])
        self.assertEqual(cfg.read_text(encoding="utf-8"), mine)
        self.assertFalse(self.proj.exists())  # nothing created from the default when a configuration exists

    def test_P20_doctor_and_install_without_ffmpeg_stop_with_instructions(self):
        env = subenv(self.home, path=path_without("ffmpeg", "ffprobe"))
        r = run_py([self.tool / "run_studio.py", "doctor", "--no-report", "--no-qsv-test"], self.tmp, env)
        self.assertEqual(r.returncode, 1, r.stdout)
        from studio.i18n import LANGS, tl  # P4.1: the blocker line in the CLI language of the copied tool
        blocker = [tl(lg, "doctor.blocker", text=tl(lg, "config.tool_not_in_path", name="ffmpeg", env="OAS_FFMPEG",
                                                    config=config.CONFIG_NAME)) for lg in LANGS]
        self.assertTrue(any(x in r.stdout for x in blocker), r.stdout)
        self.assertTrue(any(x in r.stdout for x in tr_all("doctor.result_missing")))
        r = self._install_env(env)
        self.assertEqual(r.returncode, 1)
        self.assertIn("winget install Gyan.FFmpeg", r.stdout)
        self.assertFalse((self.tool / config.CONFIG_NAME).exists())  # stopped before changing anything
        self.assertFalse(self.ws.exists())

    def _install_env(self, env):
        return run_py([self.tool / "tools" / "install.py", "--workspace", self.ws, "--projects-dir", self.proj,
                       "--no-qsv-test"], self.tmp, env)

    def test_P21_cli_from_other_folder_without_config(self):
        env = subenv(self.home)
        r = run_py([self.tool / "run_studio.py", "doctor", "--out", self.tmp / "hw.json", "--no-qsv-test"], self.home, env)
        self.assertEqual(r.returncode, 0, r.stdout)
        rep = json.loads((self.tmp / "hw.json").read_text(encoding="utf-8"))
        self.assertEqual(rep["tool_dir"], str(self.tool))
        self.assertIsNone(rep["config"]["config_file"])
        r = run_py([self.tool / "run_studio.py", "fieldtest", "index", "--out", self.tmp / "i.md"], self.home, env)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--projects", r.stdout + r.stderr)  # clear message instead of a drive of another computer


# ================================================================ fonts in real ffmpeg drawtext (C)

@requires_ffmpeg
class TestFontRender(TmpCase):
    """The way the font is FOUND does not change the picture; another font changes only the labels of diagnostic
    sheets (the film render does not use a font)."""

    def _sheet(self, out: Path) -> bytes:
        from studio.common import font_file, run, tool
        run([tool("ffmpeg"), "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x406040:s=320x80:d=1", "-vf",
             f"drawtext=fontfile='{ff_escape(font_file())}':text='Žluťoučký kůň 2026':x=4:y=20:fontsize=24:"
             "fontcolor=yellow", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", str(out)])
        return out.read_bytes()

    def test_P22_same_font_file_same_pixels_regardless_of_lookup(self):
        auto = Path(config.font_file())
        a = self._sheet(self.tmp / "auto.rgb")
        copy = self.tmp / "písmo s mezerou" / "kopie písma.ttf"
        copy.parent.mkdir()
        shutil.copyfile(auto, copy)
        cache = self.tmp.parent / "fontcache"
        with mock.patch.dict(os.environ, {"OAS_FONT_FILE": str(copy)}), \
                mock.patch.object(config, "_ascii_cache_dirs", lambda: [cache]):
            used = config.font_file()
            self.assertTrue(used.isascii(), used)  # non-ASCII path -> safe ASCII form (FFmpeg would crash)
            b = self._sheet(self.tmp / "explicit.rgb")
        self.assertEqual(a, b)
        bases = [Path(tempfile.gettempdir())] + [Path(os.environ[v]) for v in ("ProgramData", "PUBLIC") if os.environ.get(v)]
        base = next((d for d in bases if str(d).isascii() and os.access(d, os.W_OK)), None)
        if base is None:  # e.g. a user profile with non-ASCII name and no other writable ASCII folder
            return
        ascii_copy = Path(tempfile.mkdtemp(prefix="oas_font_", dir=str(base))) / "font copy.ttf"
        try:
            shutil.copyfile(auto, ascii_copy)
            with mock.patch.dict(os.environ, {"OAS_FONT_FILE": str(ascii_copy)}):
                self.assertEqual(config.font_file(), ascii_copy.as_posix())  # ASCII path (spaces ok) used as is
                self.assertEqual(self._sheet(self.tmp / "ascii.rgb"), a)
        finally:
            rmtree_all(ascii_copy.parent)

    def test_P24_non_ascii_font_path_without_short_names_uses_ascii_copy(self):
        auto = Path(config.font_file())
        src = self.tmp / "Písmo Jiří.ttf"
        shutil.copyfile(auto, src)
        cache = Path(tempfile.mkdtemp(prefix="oas_fc_"))
        try:
            with mock.patch.object(config, "_short_path", lambda p: None), \
                    mock.patch.object(config, "_ascii_cache_dirs", lambda: [cache]):
                safe = config.ffmpeg_safe_font(src)
                self.assertEqual(safe.parent, cache)
                self.assertEqual(safe.read_bytes(), src.read_bytes())
                self.assertEqual(config.ffmpeg_safe_font(src), safe)  # repeated call reuses the copy
            with mock.patch.object(config, "_short_path", lambda p: None), \
                    mock.patch.object(config, "_ascii_cache_dirs", lambda: []):
                with self.assertRaises(SystemExit) as e:
                    config.ffmpeg_safe_font(src)
                self.assertEqual(e.exception.id, "config.font_non_ascii")
                self.assertIn(str(src), str(e.exception))
        finally:
            rmtree_all(cache)

    def test_P29_font_copy_identity_collision_and_temp_cleanup(self):
        """P2 closure: an existing copy with the right NAME but other bytes is never used; failed writes leave
        no temporary files; folders shared by all users are not used."""
        auto = Path(config.font_file())
        src = self.tmp / "Písmo Jiří.ttf"
        shutil.copyfile(auto, src)
        cache = Path(tempfile.mkdtemp(prefix="oas_fc_"))
        try:
            with mock.patch.object(config, "_short_path", lambda p: None), \
                    mock.patch.object(config, "_ascii_cache_dirs", lambda: [cache]):
                safe = config.ffmpeg_safe_font(src)
                safe.write_bytes(b"x" * src.stat().st_size)  # same name AND same size, other content
                again = config.ffmpeg_safe_font(src)
                self.assertEqual(again, safe)
                self.assertEqual(again.read_bytes(), src.read_bytes())  # rewritten and verified
                safe.unlink()
                with mock.patch("studio.config.os.replace", side_effect=OSError("disk full")):
                    with self.assertRaises(SystemExit):
                        config.ffmpeg_safe_font(src)
                self.assertEqual(list(cache.iterdir()), [])  # no *.tmp left behind
        finally:
            rmtree_all(cache)
        with mock.patch.dict(os.environ, {"PUBLIC": "C:/Users/Public", "ProgramData": "C:/ProgramData"}):
            dirs = [str(d).replace("\\", "/").lower() for d in config._ascii_cache_dirs()]
        self.assertFalse(any("public" in d or "programdata" in d for d in dirs), dirs)

    def test_P23_render_segment_key_does_not_depend_on_font(self):
        from studio import render
        import inspect
        self.assertNotIn("font", inspect.getsource(render).lower())  # the film render draws no text


if __name__ == "__main__":
    unittest.main()
