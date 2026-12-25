"""P4.1 - localization of the CLI: catalogs, language selection, parameters, fallback, machine values.
Category [A]: Python only."""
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
from studio import i18n  # noqa: E402

OAS = ("OAS_CONFIG", "OAS_LANG", "OAS_I18N_STRICT", "OAS_I18N_PARTS")


def _cli(*args: str, env_extra: dict | None = None, config: dict | None = None) -> subprocess.CompletedProcess:
    """run_studio.py in a clean environment with an isolated configuration file."""
    tmp = Path(tempfile.mkdtemp(prefix="oas_i18n_"))
    cfg = tmp / "studio_config.json"
    cfg.write_text(json.dumps(config or {}), encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in OAS}
    env.update({"PYTHONIOENCODING": "utf-8", "OAS_CONFIG": str(cfg), **(env_extra or {})})
    try:
        return subprocess.run([sys.executable, str(ROOT / "run_studio.py"), *args], cwd=str(tmp), env=env,
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


class TestCatalogs(unittest.TestCase):
    def setUp(self):
        i18n.reload()

    def tearDown(self):
        i18n.reload()

    def test_I01_both_catalogs_have_the_same_ids(self):
        en, cs = i18n.catalog("en"), i18n.catalog("cs")
        self.assertGreater(len(en), 0)
        self.assertEqual(sorted(set(en) - set(cs)), [], "missing in cs.json")
        self.assertEqual(sorted(set(cs) - set(en)), [], "missing in en.json")

    def test_I02_same_parameters_and_only_simple_named_fields(self):
        en, cs = i18n.catalog("en"), i18n.catalog("cs")
        for k in en:
            self.assertEqual(sorted(set(i18n.fields(en[k]))), sorted(set(i18n.fields(cs[k]))), k)

    def test_I03_ids_are_stable_identifiers_and_texts_are_not_empty(self):
        for lang in i18n.LANGS:
            for k, v in i18n.catalog(lang).items():
                self.assertRegex(k, r"^[a-z][a-z0-9_]*(\.[a-z0-9_]+)+$", k)
                self.assertTrue(v.strip(), (lang, k))

    def test_I04_english_catalog_contains_no_czech_text(self):
        cz = re.compile(r"[ěščřžůĚŠČŘŽŮ]")
        bad = [k for k, v in i18n.catalog("en").items() if cz.search(v)]
        self.assertEqual(bad, [])

    def test_I05_unsafe_fields_are_rejected(self):
        for bad in ("{0}", "{x.y}", "{x[0]}", "{}"):
            with self.assertRaises(ValueError):
                i18n.fields(bad)


class TestLanguageSelection(unittest.TestCase):
    def setUp(self):
        i18n.reload()
        i18n.set_lang(None)

    def tearDown(self):
        i18n.set_lang(None)
        i18n.reload()  # I09/I10 install fake catalogs: never leak them into later tests

    def test_I06_default_is_english(self):
        tmp = Path(tempfile.mkdtemp(prefix="oas_i18n_"))
        try:
            (tmp / "c.json").write_text("{}", encoding="utf-8")
            with mock.patch.dict(os.environ, {"OAS_CONFIG": str(tmp / "c.json")}):
                os.environ.pop("OAS_LANG", None)
                self.assertEqual(i18n.lang_source(), ("en", "default"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_I07_priority_cli_over_env_over_config(self):
        tmp = Path(tempfile.mkdtemp(prefix="oas_i18n_"))
        try:
            (tmp / "c.json").write_text('{"language": "cs"}', encoding="utf-8")
            with mock.patch.dict(os.environ, {"OAS_CONFIG": str(tmp / "c.json")}):
                os.environ.pop("OAS_LANG", None)
                self.assertEqual(i18n.lang(), "cs")
                with mock.patch.dict(os.environ, {"OAS_LANG": "en"}):
                    self.assertEqual(i18n.lang_source(), ("en", "OAS_LANG"))
                    i18n.set_lang("cs")
                    self.assertEqual(i18n.lang_source(), ("cs", "--lang"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_I08_invalid_language_is_an_error(self):
        with self.assertRaises(SystemExit):
            i18n.set_lang("de")
        with mock.patch.dict(os.environ, {"OAS_LANG": "xx"}):
            with self.assertRaises(SystemExit):
                i18n.lang()
        from studio import config
        self.assertTrue(config.validate({"language": "de"}))
        self.assertEqual(config.validate({"language": "cs"}), [])

    def test_I09_missing_translation_falls_back_and_strict_mode_raises(self):
        self.enterContext(mock.patch.dict(os.environ, {}))
        os.environ.pop("OAS_I18N_STRICT", None)  # the suite may run in strict mode; this test checks the fallback
        i18n._catalogs["cs"] = {}
        i18n._catalogs["en"] = {"x.only_en": "only {a}"}
        i18n.set_lang("cs")
        self.assertEqual(i18n.t("x.only_en", a=1), "only 1")
        self.assertEqual(i18n.t("x.none", a=1), "x.none (a=1)")
        with mock.patch.dict(os.environ, {"OAS_I18N_STRICT": "1"}):
            with self.assertRaises(KeyError):
                i18n.t("x.none")

    def test_I10_parameters_unicode_and_missing_values_are_safe(self):
        i18n._catalogs["en"] = {"x.p": "a {name} b {other}", "x.n": "{v:.1f} s"}
        i18n._catalogs["cs"] = {"x.p": "a {name} b {other}", "x.n": "{v:.1f} s"}
        i18n.set_lang("en")
        self.assertEqual(i18n.t("x.p", name="Žluťoučký kůň 日本 {x}"), "a Žluťoučký kůň 日本 {x} b {other}")
        self.assertEqual(i18n.t("x.n", v=2.25), "2.2 s")
        m = i18n.m("x.p", name=Path("C:/a"), other=3)
        self.assertEqual(i18n.ids([m, "free"]),
                         [{"id": "x.p", "params": {"name": str(Path("C:/a")), "other": 3}},
                          {"id": None, "text": "free"}])


    def test_I13_invalid_configuration_does_not_block_messages(self):
        """A configuration that is invalid for another reason (JSON error, unknown key, OAS_CONFIG without a file)
        must not break the messages: they fall back to English and the configuration error stays the job of the
        command that reads the configuration. Found in the exported public copy (no OAS_LANG)."""
        tmp = Path(tempfile.mkdtemp(prefix="oas_i18n_"))
        try:
            cfg = tmp / "c.json"
            env = {k: v for k, v in os.environ.items() if k not in OAS}
            for content in ('{"projects_dir": "x",\n "font_file": }', '{"projekty": "x"}', '{"hwaccel": "cuda"}'):
                cfg.write_text(content, encoding="utf-8")
                i18n.reload()
                with mock.patch.dict(os.environ, {**env, "OAS_CONFIG": str(cfg)}, clear=True):
                    self.assertEqual(i18n.lang_source(), ("en", "default"))
                    self.assertEqual(i18n.t("input.prefix"), "INPUT ERROR")
                    from studio import config
                    self.assertTrue(config.validate({"projekty": 1}))  # builds messages while the file is invalid
                    with self.assertRaises(SystemExit):
                        config.load_file()
            with mock.patch.dict(os.environ, {**env, "OAS_CONFIG": str(tmp / "missing.json")}, clear=True):
                i18n.reload()
                self.assertEqual(i18n.lang(), "en")
            cfg.write_text('{"language": "de"}', encoding="utf-8")  # the language itself stays an error
            with mock.patch.dict(os.environ, {**env, "OAS_CONFIG": str(cfg)}, clear=True):
                i18n.reload()
                with self.assertRaises(SystemExit):
                    i18n.lang()
        finally:
            i18n.reload()
            shutil.rmtree(tmp, ignore_errors=True)


class TestCliLanguage(unittest.TestCase):
    def test_I11_help_in_both_languages_and_current_description(self):
        en = _cli("--help")
        self.assertEqual(en.returncode, 0, en.stderr)
        self.assertIn(i18n.catalog("en")["cli.description"].split(" – ")[0], en.stdout)
        self.assertNotIn("Phase 0", en.stdout)
        self.assertIn("--lang", en.stdout)
        cs1 = _cli("--lang", "cs", "--help")
        cs2 = _cli("--help", env_extra={"OAS_LANG": "cs"})
        cs3 = _cli("--help", config={"language": "cs"})
        for r in (cs1, cs2, cs3):
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("filmový cestopis", r.stdout)
        self.assertEqual(cs1.stdout, cs2.stdout)
        self.assertEqual(_cli("--help", "--lang=en", env_extra={"OAS_LANG": "cs"}).stdout, en.stdout)

    def test_I12_invalid_language_on_the_command_line_and_in_the_environment(self):
        r = _cli("--lang", "de", "--help")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("de", r.stdout + r.stderr)
        r = _cli("--help", env_extra={"OAS_LANG": "xx"})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("OAS_LANG", r.stdout + r.stderr)
        r = _cli("--help", config={"language": "de"})
        self.assertNotEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
