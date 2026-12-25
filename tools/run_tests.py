"""Run the test suite and count passed / failed / errors / skipped SEPARATELY, with every skip reason and its
category ([A] standalone, [B] internal - private reference data, [C] external tools FFmpeg / font).
See docs/TESTING.md. A skipped test is never counted as passed.

Usage: python tools/run_tests.py [--public] [--json OUT] [-k PATTERN] [-q]
  --public   simulate a public copy: [B] tests are skipped even when private data exist on this computer"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class _Result(unittest.TextTestResult):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.outcomes: list[dict] = []

    def addSuccess(self, test):
        super().addSuccess(test)
        self.outcomes.append({"id": test.id(), "outcome": "pass"})

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.outcomes.append({"id": test.id(), "outcome": "fail", "detail": self._exc_info_to_string(err, test)[-800:]})

    def addError(self, test, err):
        super().addError(test, err)
        self.outcomes.append({"id": test.id(), "outcome": "error", "detail": self._exc_info_to_string(err, test)[-800:]})

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.outcomes.append({"id": test.id(), "outcome": "skip", "reason": reason})

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self.outcomes.append({"id": test.id(), "outcome": "expected_failure"})

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self.outcomes.append({"id": test.id(), "outcome": "unexpected_success"})


def category(reason: str) -> str:
    r = (reason or "").strip()
    return r[1] if r.startswith("[") and len(r) > 2 and r[2] == "]" else "?"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--public", action="store_true")
    ap.add_argument("--json")
    ap.add_argument("-k", dest="pattern", action="append")
    ap.add_argument("-q", "--quiet", action="store_true")
    ap.add_argument("--lang", choices=["en", "cs"],
                    help="language of the CLI messages during the run (sets OAS_LANG; P4.1: run the suite in both)")
    a = ap.parse_args(argv)
    if a.public:
        os.environ["OAS_TESTS_PUBLIC"] = "1"
    if a.lang:
        os.environ["OAS_LANG"] = a.lang
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT / "tests"))
    sys.path.insert(0, str(ROOT))
    from studio import i18n  # noqa: E402  (after OAS_LANG is set and the repository is on sys.path)
    loader = unittest.TestLoader()
    if a.pattern:
        loader.testNamePatterns = [f"*{p}*" for p in a.pattern]
    suite = loader.discover(str(ROOT / "tests"), top_level_dir=str(ROOT / "tests"))
    t0 = time.time()
    runner = unittest.TextTestRunner(resultclass=_Result, verbosity=0 if a.quiet else 1, stream=sys.stderr)
    res = runner.run(suite)
    outs = res.outcomes
    cnt = Counter(o["outcome"] for o in outs)
    skips = [o for o in outs if o["outcome"] == "skip"]
    by_cat = Counter(category(o["reason"]) for o in skips)
    summary = {"ran": res.testsRun, "passed": cnt["pass"], "failed": cnt["fail"], "errors": cnt["error"],
               "skipped": cnt["skip"], "skipped_by_category": dict(by_cat),
               "public_mode": bool(a.public), "lang": i18n.lang_source()[0], "seconds": round(time.time() - t0, 1),
               "python": sys.version.split()[0], "platform": sys.platform}
    print("\n" + i18n.t("tests.header"))
    print(i18n.t("tests.summary", ran=summary["ran"], passed=summary["passed"], failed=summary["failed"],
                 errors=summary["errors"], skipped=summary["skipped"],
                 categories=", ".join(f"[{k}] {v}" for k, v in sorted(by_cat.items())) or "–"))
    for o in skips:
        print("  " + i18n.t("tests.skipped", id=o["id"], reason=o["reason"]))
    for o in outs:
        if o["outcome"] in ("fail", "error"):
            print(f"  {o['outcome'].upper()} {o['id']}")
    if a.json:
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        Path(a.json).write_text(json.dumps({"summary": summary, "tests": outs}, ensure_ascii=False, indent=1) + "\n",
                                encoding="utf-8")
        print("->", a.json)
    return 0 if res.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
