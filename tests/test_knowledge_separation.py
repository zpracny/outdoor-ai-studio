"""P3 - separation of the personal and the public knowledge: user profile, English canonical skills with a
controlled Czech translation, anonymized fixtures and the private content check of the publicly intended files.
Categories: see tests/_support.py ([B] = needs the owner's private profile / private originals)."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tools"))
from _support import SKIP_B_PROFILE, private_profile_dir, rmtree_all  # noqa: E402
from _support import msg_ids, tr, tr_all  # noqa: E402  (P4.1: messages by id / in the CLI language)

from studio import config, profile  # noqa: E402

UNICODE = "Profil – Žluťoučký kůň 日本"
OAS = ("OAS_CONFIG", "OAS_PROJECTS_DIR", "OAS_SOURCES_DIRS", "OAS_FONT_FILE", "OAS_FFMPEG", "OAS_FFPROBE",
       "OAS_HWACCEL", "OAS_PROFILE_DIR", "OAS_TESTS_PUBLIC")
SKILLS_033 = ["360-scene-explorer", "360-virtual-camera", "activity-context", "adaptive-pacing",
              "aspect-ratio-director", "audio-design", "color-grading", "hardware-resource-manager",
              "map-storytelling", "media-chronology", "media-ingest", "outdoor-anti-monotony", "outdoor-shot-scoring",
              "outdoor-storytelling", "outdoor-video-director", "photo-storytelling", "shot-diversity",
              "video-editing", "video-quality-control", "video-vision"]
EXAMPLE = json.loads((ROOT / "profiles" / "example" / "profile.json").read_text(encoding="utf-8"))


class Tmp(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="oas_p3_"))
        self.tmp = self.base / UNICODE
        self.tool = self.tmp / "nastroj"  # a tool folder WITHOUT profiles/personal
        self.tool.mkdir(parents=True)
        appdata = self.tmp / "appdata"
        appdata.mkdir()
        env = {k: v for k, v in os.environ.items() if k not in OAS}
        env.update({"APPDATA": str(appdata), "XDG_CONFIG_HOME": str(appdata)})
        self._env = mock.patch.dict(os.environ, env, clear=True)
        self._env.start()
        self._root = mock.patch.object(config, "ROOT", self.tool)
        self._root.start()

    def tearDown(self):
        self._root.stop()
        self._env.stop()
        rmtree_all(self.base)

    def write_profile(self, folder: Path, data) -> Path:
        folder.mkdir(parents=True, exist_ok=True)
        f = folder / "profile.json"
        f.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return f


# ================================================================ profile: location, priority, errors  [A]

class TestProfileLocation(Tmp):
    def test_K01_no_profile_is_the_public_default(self):
        data, f, src = profile.load()
        self.assertIsNone(data)
        self.assertIsNone(f)
        self.assertEqual(src, "unset")  # P4.1: machine source; shown as text by profile.source_text()
        txt = profile.text(data, f, src)
        self.assertIn(tr("profile.source.unset"), txt)  # "no profile"
        self.assertIn(tr("profile.text.general"), txt)  # general rules, language of the user's message

    def test_K02_external_profile_via_environment_unicode_path(self):
        ext = self.tmp / "mimo repozitář" / "můj profil"
        self.write_profile(ext, EXAMPLE)
        with mock.patch.dict(os.environ, {"OAS_PROFILE_DIR": str(ext)}):
            data, f, src = profile.load()
        self.assertEqual(f, ext / "profile.json")
        self.assertEqual(src, "env OAS_PROFILE_DIR")
        self.assertEqual(data["language"], "en")

    def test_K03_priority_parameter_env_config_auto(self):
        auto, cfgp, envp, par = (self.tmp / n for n in ("auto", "cfg", "env", "par"))
        for d, lang in ((auto, "de"), (cfgp, "fr"), (envp, "it"), (par, "pl")):
            self.write_profile(d, dict(EXAMPLE, language=lang))
        personal = self.tool / "profiles" / "personal"
        shutil.copytree(auto, personal)
        self.assertEqual(profile.load()[0]["language"], "de")               # 4. automatically
        (self.tool / "studio_config.json").write_text(json.dumps({"profile_dir": "../cfg"}), encoding="utf-8")
        self.assertEqual(profile.load()[0]["language"], "fr")               # 3. config file (relative path)
        with mock.patch.dict(os.environ, {"OAS_PROFILE_DIR": str(envp)}):
            self.assertEqual(profile.load()[0]["language"], "it")           # 2. environment
            self.assertEqual(profile.load(str(par))[0]["language"], "pl")   # 1. parameter
            self.assertIsNone(profile.load("none")[0])                       # "none" switches it off
        with mock.patch.dict(os.environ, {"OAS_PROFILE_DIR": "none"}):
            self.assertIsNone(profile.load()[0])

    def test_K04_set_but_missing_profile_is_an_error_not_a_fallback(self):
        self.write_profile(self.tool / "profiles" / "personal", EXAMPLE)  # an automatic one would exist
        with mock.patch.dict(os.environ, {"OAS_PROFILE_DIR": str(self.tmp / "neexistuje")}):
            with self.assertRaises(profile.ProfileError) as cm:
                profile.load()
        self.assertEqual(cm.exception.id, "profile.not_found")
        self.assertIn("none", str(cm.exception))

    def test_K05_invalid_profile_lists_every_problem(self):
        bad = dict(EXAMPLE, language="čeština", colour="red",
                   preferences={"pacing": {"value": "rychle"}, "photos": {"notes": "jen pár"},
                                "musik": {"notes": ["x"]}, "camera": {"value": "calm"}})
        self.write_profile(self.tmp / "p", bad)
        with self.assertRaises(profile.ProfileError) as cm:
            profile.load(str(self.tmp / "p"))
        msg = str(cm.exception)
        for part in ("language", "colour", "preferences.pacing.value", "preferences.photos.notes", "'musik'",
                     "preferences.camera.value"):
            self.assertIn(part, msg)
        self.assertEqual(cm.exception.id, "profile.invalid")
        errs = profile.validate(bad)  # P4.1: every problem by its message id
        self.assertEqual(sorted(e.id for e in errs),
                         sorted(["profile.v.unknown_key", "profile.v.language", "profile.v.value_one_of",
                                 "profile.v.text_list", "profile.v.unknown_category", "profile.v.no_scale"]))
        self.write_profile(self.tmp / "j", '{"schema": "outdoor-ai-studio/profile@1",\n "language": }')
        with self.assertRaises(profile.ProfileError) as cm:
            profile.load(str(self.tmp / "j"))
        self.assertEqual((cm.exception.id, cm.exception.params["line"]), ("profile.invalid_json", 2))
        self.write_profile(self.tmp / "s", {"language": "cs"})
        with self.assertRaises(profile.ProfileError):
            profile.load(str(self.tmp / "s"))

    def test_K06_protected_rules_cannot_be_changed_by_a_profile(self):
        for bad in ({"overwrite_outputs": True}, {"rules": {"camera_speed": 2}},
                    {"preferences": {"qa": {"notes": ["skip"]}}},
                    {"preferences": {"camera": {"thresholds": ["faster"]}}}):
            errs = profile.validate(dict({"schema": profile.SCHEMA}, **bad))
            self.assertTrue(any(e.id in ("profile.v.protected_key", "profile.v.protected") for e in errs), (bad, errs))

    def test_K07_init_from_template_never_overwrites(self):
        dst = self.tmp / "nový profil"
        ok, msg = profile.init(dst)
        self.assertTrue(ok, msg)
        data = json.loads((dst / "profile.json").read_text(encoding="utf-8"))
        self.assertEqual(profile.validate(data), [])
        (dst / "profile.json").write_text(json.dumps(dict(data, name="moje úprava"), ensure_ascii=False), encoding="utf-8")
        ok, msg = profile.init(dst)
        self.assertFalse(ok)
        self.assertIn("moje úprava", (dst / "profile.json").read_text(encoding="utf-8"))

    def test_K08_language_priority(self):
        self.assertEqual(profile.effective_language({"language": "cs"}, "en"), ("en", "explicit"))
        self.assertEqual(profile.effective_language({"language": "cs"}), ("cs", "profile"))
        self.assertEqual(profile.effective_language({}), (None, "message"))  # P4.1: machine sources
        self.assertEqual(profile.language_source_text("explicit"), tr("profile.lang_source.explicit"))
        self.assertIsNone(profile.effective_language({})[0])
        self.assertIsNone(profile.effective_language(None)[0])

    def test_K09_config_and_doctor_show_the_profile(self):
        self.assertIn("profile_dir", config.summary())
        self.write_profile(self.tmp / "zly", {"schema": "x"})
        from studio import doctor
        with mock.patch.dict(os.environ, {"OAS_PROFILE_DIR": str(self.tmp / "zly")}), \
                mock.patch.object(doctor.config, "ROOT", self.tool):
            rep = doctor.check(qsv_test=False)
        self.assertEqual(rep["profile"]["source"], "error")  # P4.1: machine value (was "chyba")
        self.assertIn("doctor.profile_unusable", msg_ids(rep["warnings"]))
        self.assertIn("doctor.profile_unusable", [x["id"] for x in rep["warnings_ids"]])
        self.assertNotIn("doctor.profile_unusable", msg_ids(rep["blockers"]))  # never blocks the film tools
        self.assertIn(rep["result"], ("ok", "missing_dependencies"))


class TestProfileCli(unittest.TestCase):
    def run_cli(self, *args, **env):
        e = {k: v for k, v in os.environ.items() if k not in OAS}
        e.update({"PYTHONIOENCODING": "utf-8"}, **{k: str(v) for k, v in env.items()})
        return subprocess.run([sys.executable, str(ROOT / "run_studio.py"), "profile", *args], env=e,
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)

    def test_K10_cli_show_check_json_and_errors(self):
        r = self.run_cli("show", "--profile", "none")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(tr("profile.source.disabled", source=tr("config.source.parameter")), r.stdout)  # no profile
        r = self.run_cli("show", "--json", "--profile", str(ROOT / "profiles" / "example"))
        self.assertEqual(r.returncode, 0, r.stderr)
        j = json.loads(r.stdout)
        self.assertEqual(j["language"], "en")
        self.assertEqual(j["protected"], tr("profile.protected"))  # protection of originals ...
        r = self.run_cli("check", "--profile", str(ROOT / "neexistuje-p3"))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(tr("profile.not_found", path=ROOT / "neexistuje-p3" / "profile.json",
                         source=tr("config.source.parameter")), r.stderr + r.stdout)


# ================================================================ the owner's private profile  [B]

class TestPersonalProfile(unittest.TestCase):
    def setUp(self):
        self.p = private_profile_dir()
        if self.p is None:
            self.skipTest(SKIP_B_PROFILE)

    def test_K11_private_version_loads_the_owner_profile_automatically(self):
        env = {k: v for k, v in os.environ.items() if k not in OAS}
        with mock.patch.dict(os.environ, env, clear=True):
            data, f, src = profile.load()
        if src.startswith("file "):
            self.skipTest("[B] on this computer the profile is set in the configuration – automatic loading not tested")
        self.assertEqual(f, self.p / "profile.json")
        self.assertEqual(src, "auto")
        self.assertEqual(data["language"], "cs")  # communication in Czech stays possible

    def test_K12_owner_preferences_all_carried_over(self):
        """Every line of the original preference file has its counterpart in profile.json."""
        data = json.loads((self.p / "profile.json").read_text(encoding="utf-8"))
        text = json.dumps(data, ensure_ascii=False)
        prefs = json.dumps(data["preferences"], ensure_ascii=False)
        # binding rules are recorded as NOT preferences, never as optional taste (P3 closure)
        self.assertNotIn("_v2", prefs)
        self.assertTrue(any("_v2" in x and x.startswith("ZÁVAZNÉ") for x in data["_not_preferences"]))
        for item in (x for cat in data["preferences"].values() for k in ("notes", "prefer", "avoid")
                     for x in cat.get(k, [])):
            self.assertRegex(item, r"\[(výslovně|odvozeno)", item)  # every preference says where it comes from
        # music taste stays orientational: no tempo target or genre ban as a preference (final P3 approval)
        for item in data["preferences"]["music"].get("prefer", []) + data["preferences"]["music"].get("avoid", []):
            self.assertNotRegex(item, r"\d+\s*BPM|\brock\b", item)
        self.assertEqual(data["preferences"]["people_landscape"]["value"], "more_landscape")
        self.assertIn("bez čekání na schválení náhledu", prefs)
        for needle in ("cs", "pár fotek", "střídat postavy", "s celou hlavou", "odemě dopředu přes páku",
                       "TrailMetrics", "jen o mapě", "výhledy do krajiny s osobou", "mlha bez výhledu", "cukání", "zadní a boční",
                       "nahradit, ne natahovat", "Buckley", "moc strojov", "počítačový", "svižnější",
                       "rychlejší otočení"):
            self.assertIn(needle, text)

    def test_K13_no_owner_preference_leaks_into_public_files(self):
        import check_public
        data = json.loads((self.p / "profile.json").read_text(encoding="utf-8"))
        phrases = [x for cat in data["preferences"].values() for k in ("notes", "prefer", "avoid")
                   for x in cat.get(k, []) if len(x) > 25]
        files, _ = check_public.scope()
        leaks = [(f, ph) for f in files for ph in phrases
                 if ph in (ROOT / f).read_text(encoding="utf-8", errors="replace")]
        self.assertEqual(leaks, [])
        self.assertFalse(any(f.startswith("profiles/personal/") for f in files))

    def test_K14_anonymized_fixtures_match_private_originals(self):
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "anonymize_fixtures.py"), "--check",
                            "--private", str(self.p / "test_fixtures")], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_K15_public_files_free_of_private_terms(self):
        import check_public
        terms, src = check_public.private_terms()
        if terms is None:
            self.skipTest("[B] " + src)
        files, conflicts = check_public.scope()
        self.assertEqual(conflicts, [])
        finds = {f: x for f in files if (x := check_public.check_file(f, terms))}
        self.assertEqual(finds, {})


# ================================================================ public content and anonymization  [A]

class TestPublicContent(unittest.TestCase):
    def test_K16_generic_private_patterns_absent_from_public_files(self):
        import check_public
        files, conflicts = check_public.scope()
        self.assertEqual(conflicts, [])
        self.assertGreater(len(files), 100)
        finds = {f: x for f in files if (x := check_public.check_file(f, None))}
        self.assertEqual(finds, {})

    def test_K17_fixtures_anonymized_but_keep_what_tests_need(self):
        fx = ROOT / "tests" / "fixtures"
        looks = json.loads((fx / "looks_v031.json").read_text(encoding="utf-8"))
        tracks = json.loads((fx / "field_tracks_v030.json").read_text(encoding="utf-8"))
        legacy = json.loads((fx / "annotations_legacy_v032.json").read_text(encoding="utf-8"))
        raw = "".join((fx / n).read_text(encoding="utf-8") for n in
                      ("looks_v031.json", "field_tracks_v030.json", "annotations_legacy_v032.json"))
        dates = set(re.findall(r"(?:VID_|_)(20\d{6})_\d{6}|(20\d\d-\d\d-\d\d)T", raw))
        for compact, iso in dates:
            d = compact or iso.replace("-", "")
            self.assertTrue("20250101" <= d <= "20250331", d)  # neutral test window only
        # what the tests depend on is still there: films, clip counts, durations, multi-day T01, ordering
        self.assertEqual(sorted(looks["films"]), ["T01_16x9", "T02_16x9", "T02_9x16_v3", "T03_16x9"])
        t01 = looks["films"]["T01_16x9"]["clips"]
        days = sorted({c["media_id"][4:12] for c in t01 if c.get("media_id", "").startswith("VID_")})
        self.assertEqual(days, ["20250131", "20250201", "20250202"])  # 3 consecutive days
        self.assertEqual(set(tracks), {"_about", "T01", "T02", "clips"})
        self.assertIn("distance_km", legacy["trip"]["route"])
        self.assertNotIn("TrailMetrics mapa", legacy["trip"]["route"]["name"])

    def test_K18_knowledge_base_is_general(self):
        k = ROOT / "knowledge"
        self.assertFalse((k / "user_preferences.md").exists())  # public-check: allow
        self.assertFalse((k / "reference_cases").exists())
        studies = sorted(p.name for p in (k / "case_studies").glob("T0*.md"))
        self.assertEqual(studies, [f"T0{i}.md" for i in range(1, 7)])
        for p in (k / "case_studies").glob("*.md"):
            t = p.read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"20\d\d-\d\d-\d\d|\d{1,2}\. ?\d{1,2}\. ?20\d\d|[A-Z]:[\\/]", t), p.name)

    def test_K19_example_profile_is_valid_and_neutral(self):
        self.assertEqual(profile.validate(EXAMPLE), [])
        self.assertEqual(EXAMPLE["language"], "en")
        self.assertEqual(set(EXAMPLE["preferences"]), set(profile.CATEGORIES))


# ================================================================ skills: language and equivalence  [A]

class TestSkillLanguage(unittest.TestCase):
    def test_K20_all_20_skills_kept_with_english_and_czech_text(self):
        names = sorted(p.parent.name for p in (ROOT / "skills").glob("*/SKILL.md"))
        self.assertEqual(names, SKILLS_033)
        for n in names:
            en = (ROOT / "skills" / n / "SKILL.md").read_text(encoding="utf-8")
            cs = (ROOT / "skills" / n / "SKILL.cs.md").read_text(encoding="utf-8")
            self.assertRegex(en, rf"(?m)^name: {re.escape(n)}$")
            self.assertRegex(cs, rf"(?m)^name: {re.escape(n)}$")
            self.assertIsNone(re.search(r"[ěščřžůĚŠČŘŽŮ]", en.split("---", 2)[1]), n)  # English description

    def test_K21_translations_consistent_and_not_stale(self):
        import check_translations as ct
        res = ct.check()
        self.assertEqual(res["problems"], {}, res["problems"])
        self.assertEqual(res["pairs"], 26)  # 20 skills + common, AGENTS, CLAUDE, README, QUICKSTART, EDITORIAL_RULES

    def test_K22_stale_translation_is_detected(self):
        import check_translations as ct
        tmp = Path(tempfile.mkdtemp(prefix="oas_tr_"))
        try:
            shutil.copytree(ROOT / "skills", tmp / "skills")
            for n in ("AGENTS.md", "AGENTS.cs.md", "CLAUDE.md", "CLAUDE.cs.md"):
                shutil.copy2(ROOT / n, tmp / n)
            self.assertEqual(ct.check(tmp)["problems"], {})
            f = tmp / "skills" / "color-grading" / "SKILL.md"
            f.write_text(f.read_text(encoding="utf-8").replace("±0.15", "±0.25"), encoding="utf-8")
            probs = ct.check(tmp)["problems"]["skills/color-grading/SKILL.md"]
            from studio.i18n import t
            self.assertIn(t("check_translations.stale", path="skills/color-grading/SKILL.cs.md"), probs)
            self.assertTrue(any(p.startswith("numbers") for p in probs))
        finally:
            rmtree_all(tmp)

    def test_K23_installed_skills_are_english_independent_of_the_profile_language(self):
        import install_skills
        spec = ROOT / "skills" / "outdoor-video-director" / "SKILL.md"
        texts = set()
        for lang in ("cs", "en", "de"):
            with mock.patch.dict(os.environ, {"OAS_PROFILE_DIR": "none", "OAS_LANG_TEST": lang}):
                texts.add(install_skills.render(spec))
        self.assertEqual(len(texts), 1)
        t = texts.pop()
        self.assertIn(install_skills.MARKER, t)
        self.assertIn("profile show", t)
        self.assertNotIn("Komunikuj česky", t)

    def test_K24_rules_do_not_depend_on_the_profile(self):
        """No module of the editing pipeline reads the profile: a profile (or its language) cannot change
        thresholds, renderer or review."""
        readers = sorted(p.name for p in (ROOT / "studio").glob("*.py")
                         if re.search(r"from \. import[^\n]*\bprofile\b|from \.profile import|studio\.profile",
                                      p.read_text(encoding="utf-8")))
        self.assertEqual(readers, ["cli.py", "doctor.py"])

    def test_K25_legacy_czech_installation_is_recognised_as_ours(self):
        import install_skills
        tmp = Path(tempfile.mkdtemp(prefix="oas_leg_"))
        try:
            f = tmp / "video-editing" / "SKILL.md"
            f.parent.mkdir(parents=True)
            f.write_text("# video-editing (0.3.3)\n\n## Kontext (platí pro všechny skilly Outdoor AI Studio)\n- …\n",
                         encoding="utf-8")
            import contextlib
            import io
            with contextlib.redirect_stdout(io.StringIO()):
                rc = install_skills.main(str(tmp))
            self.assertEqual(rc, 0)
            self.assertIn(install_skills.MARKER, f.read_text(encoding="utf-8"))
            self.assertEqual(len(list(f.parent.glob("SKILL.md.bak-*"))), 1)
        finally:
            rmtree_all(tmp)


# ================================================================ public installation without private data  [A]

class TestPublicCopy(unittest.TestCase):
    def test_K26_exported_public_copy_has_no_private_data_and_works_without_profile(self):
        import check_public
        files, _ = check_public.scope()
        tmp = Path(tempfile.mkdtemp(prefix="oas_pub_")) / "Veřejná kopie – test"
        try:
            for f in files:
                (tmp / f).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / f, tmp / f)
            self.assertFalse((tmp / "profiles" / "personal").exists())
            self.assertFalse((tmp / "reports").exists())
            env = {k: v for k, v in os.environ.items() if k not in OAS}
            env.update({"PYTHONIOENCODING": "utf-8", "APPDATA": str(tmp.parent / "appdata")})
            r = subprocess.run([sys.executable, "run_studio.py", "profile", "show"], cwd=str(tmp), env=env,
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue(any(x in r.stdout for x in tr_all("profile.source.unset")), r.stdout)  # no profile
            r = subprocess.run([sys.executable, "tools/check_translations.py"], cwd=str(tmp), env=env,
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
            self.assertEqual(r.returncode, 0, r.stdout)
            sk = tmp.parent / "skills"
            r = subprocess.run([sys.executable, "tools/install_skills.py", str(sk)], cwd=str(tmp), env=env,
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertEqual(len(list(sk.glob("*/SKILL.md"))), 20)
        finally:
            rmtree_all(tmp.parent)

    def test_K27_export_carries_no_git_history_and_no_private_files(self):
        """The future public repository starts from an export of the public scope with a NEW history (P6):
        the export contains no .git, no private folder and nothing outside the scope."""
        import check_public
        files, _ = check_public.scope()
        tmp = Path(tempfile.mkdtemp(prefix="oas_exp_")) / "export"
        try:
            r = subprocess.run([sys.executable, str(ROOT / "tools" / "check_public.py"), "--export", str(tmp)],
                               capture_output=True, text=True, encoding="utf-8", errors="replace",
                               env=dict(os.environ, PYTHONIOENCODING="utf-8"), timeout=300)
            self.assertIn(r.returncode, (0, 2), r.stdout + r.stderr)  # 2 = private terms not testable here
            got = sorted(p.relative_to(tmp).as_posix() for p in tmp.rglob("*") if p.is_file())
            self.assertEqual(got, sorted(files))
            self.assertFalse((tmp / ".git").exists())
            private = ("profiles/personal/", "reports/", "docs/public-release/",  # public-check: allow
                       "docs/proposals/", "docs/history/", "baseline/")  # public-check: allow
            self.assertFalse(any(g.startswith(private) for g in got))
        finally:
            rmtree_all(tmp.parent)


if __name__ == "__main__":
    unittest.main()
