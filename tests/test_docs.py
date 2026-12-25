"""P4 - public documentation: the documents exist, links and repository paths resolve, documented CLI commands and
flags exist, documented safe commands behave as described, and the honest-status statements are present.
Category [A]: Python only (the CLI --help and an input error need no FFmpeg)."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import check_docs  # noqa: E402

DOCS = ["README.md", "README.cs.md", "INSTALL.md", "QUICKSTART.md", "QUICKSTART.cs.md", "CONTRIBUTING.md",
        "CHANGELOG.md", "SECURITY.md", "THIRD_PARTY_NOTICES.md", "docs/ARCHITECTURE.md", "docs/SKILLS.md",
        "docs/CONFIGURATION.md", "docs/SUPPORTED_MEDIA.md", "docs/LIMITATIONS.md", "docs/TROUBLESHOOTING.md",
        "docs/TESTING.md", "docs/LANGUAGES.md", "docs/EDITORIAL_RULES.md", "docs/EDITORIAL_RULES.cs.md"]


def _run(*args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    return subprocess.run([sys.executable, *args], cwd=str(ROOT), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=120, env=env)


class TestDocs(unittest.TestCase):
    def test_D01_public_documents_exist_and_are_public(self):
        import check_public
        public = set(check_public.scope()[0])
        for d in DOCS:
            self.assertTrue((ROOT / d).is_file(), d)
            self.assertIn(d, public, d)

    def test_D02_links_paths_and_commands_are_valid(self):
        res = check_docs.check()
        self.assertGreater(res["files"], 20)
        self.assertEqual(res["problems"], {}, res["problems"])

    def test_D03_checker_detects_broken_references(self):
        tmp = Path(tempfile.mkdtemp(prefix="oas_docs_"))
        try:
            (tmp / "docs").mkdir()
            (tmp / "docs" / "QA.md").write_text("x", encoding="utf-8")
            (tmp / "README.md").write_text(
                "[ok](docs/QA.md) [bad](docs/MISSING.md) [priv](BACKUP_RESTORE.md)\n"
                "`python run_studio.py no-such-command <p>` `python run_studio.py render <p> --no-such-flag`\n"
                "`pacing <p> --duration 60 --bogus` `studio/no_module.py` `tools/run_tests.py`\n", encoding="utf-8")
            (tmp / "BACKUP_RESTORE.md").write_text("private", encoding="utf-8")
            probs = check_docs.check_file("README.md", {"README.md", "docs/QA.md", "run_studio.py",
                                                         "tools/run_tests.py"}, tmp)
            text = "\n".join(probs)
            from studio.i18n import t
            self.assertIn(t("check_docs.link_broken", target="docs/MISSING.md"), text)
            self.assertIn(t("check_docs.link_not_public", target="BACKUP_RESTORE.md"), text)
            self.assertIn(t("check_docs.unknown_command", cmd="run_studio.py no-such-command"), text)
            self.assertIn(t("check_docs.unknown_flag", cmd="run_studio.py render", flag="--no-such-flag"), text)
            self.assertIn(t("check_docs.unknown_flag", cmd="run_studio.py pacing", flag="--bogus"), text)
            self.assertIn(t("check_docs.path_missing", path="studio/no_module.py"), text)
            self.assertIn(t("check_docs.path_missing", path="tools/run_tests.py"), text)  # not in the temporary root
            self.assertNotIn("docs/QA.md", text)
            self.assertNotIn("--duration", text)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        # P4.1 closure: `tool ... -- <command>` - the tool's flags before --, a run_studio.py command after it
        ok = check_docs._check_invocation("tools/project_sandbox.py", "run <copy> -- render <copy> --profile preview")
        self.assertEqual(ok, [])
        bad = check_docs._check_invocation("tools/project_sandbox.py", "run <copy> --bogus -- render <copy> --nonsense")
        self.assertEqual(bad, [t("check_docs.unknown_flag", cmd="tools/project_sandbox.py run", flag="--bogus"),
                               t("check_docs.unknown_flag", cmd="run_studio.py render", flag="--nonsense")])

    def test_D04_documented_safe_commands_behave_as_described(self):
        r = _run("run_studio.py", "--help")
        self.assertEqual(r.returncode, 0, r.stderr)
        for cmd in ("prepare", "render", "qa", "review", "visual-check", "doctor", "profile", "config"):
            self.assertIn(cmd, r.stdout)
        r = _run("run_studio.py", "frames", "does-not-exist.mp4")  # INSTALL.md, section 8
        self.assertEqual(r.returncode, 2)
        self.assertIn("[input.path_missing]", r.stdout + r.stderr)  # the id is the same in every language
        self.assertRegex(r.stdout + r.stderr, r"(INPUT ERROR|CHYBA VSTUPU) \[input\.path_missing\]")

    def test_D05_honest_status_statements(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        limits = (ROOT / "docs" / "LIMITATIONS.md").read_text(encoding="utf-8")
        for needle in ("Codex: a complete successful workflow", "Linux", "macOS", "a trained AI model", "not verified",
                       "360° photos in the timeline", "Skipped", "Apache License 2.0"):
            self.assertIn(needle, readme, needle)
        for needle in ("**not implemented**", "neural object tracking", "Codex", "unverified",
                       "the agent does not hear music"):
            self.assertIn(needle, limits, needle)
        cs = (ROOT / "README.cs.md").read_text(encoding="utf-8")
        for needle in ("Codex: úplný úspěšný pracovní postup", "to vlastní trénovaný model", "Přeskočené"):  # P5.1: Codex jen částečně ověřen (syntetický test)
            self.assertIn(needle, cs, needle)


if __name__ == "__main__":
    unittest.main()
