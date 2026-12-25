"""Outdoor AI Studio 2.1: field-test protocol (autonomy log, metrics, promotion of findings) and map format notes."""
import json
import tempfile
import unittest
from pathlib import Path

from studio import fieldtest as ft
from studio.cli import main as cli
from studio.common import read_json, write_json
from studio.maps import format_note, map_clip_issues


def _project(root: Path, name: str = "film") -> Path:
    p = root / name
    p.mkdir(parents=True)
    write_json(p / "project.json", {"source_dir": str(root / "src"), "target_duration_s": 60, "aspect_ratio": "9:16",
                                    "width": 1080, "height": 1920, "fps": 30})
    return p


class TestFieldTestRecord(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.p = _project(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_start_is_idempotent_and_keeps_inputs(self):
        d1 = ft.start(self.p, "D:/trip", 60, "9:16", activity="hiking")
        d2 = ft.start(self.p, "X", 10, "1:1")
        self.assertEqual(d1["started"], d2["started"])
        self.assertEqual(ft.load(self.p)["input"]["aspect"], "9:16")
        self.assertEqual(ft.load(self.p)["baseline"], "0.2.0")

    def test_interventions_counted_by_kind(self):
        ft.start(self.p, "D:/trip", 60, "9:16")
        ft.add_intervention(self.p, "doplnil aktivitu", "clarification")
        ft.add_intervention(self.p, "ruka v záběru 12 s", "correction", "náhled")
        ft.add_intervention(self.p, "chce víc výhledů", "preference")
        m = ft.metrics(self.p, run_review=False)
        self.assertEqual(m["autonomy"]["interventions_needed"], 2)  # preference is not an autonomy failure
        self.assertEqual(m["autonomy"]["by_kind"]["preference"], 1)

    def test_categories_are_validated(self):
        ft.start(self.p, "D:/trip", 60, "9:16")
        with self.assertRaises(ValueError):
            ft.add_finding(self.p, "x", "bug")
        with self.assertRaises(ValueError):  # one user's taste can never become a general rule
            ft.add_finding(self.p, "nemá rád mlhu", "user_preference", "general")
        with self.assertRaises(ValueError):
            ft.add_intervention(self.p, "x", "whatever")
        with self.assertRaises(ValueError):
            ft.rate(self.p, "user", camera=7)

    def test_activity_verdict(self):
        self.assertEqual(ft.activity_verdict("hiking", None, "hiking"), "correct")
        self.assertEqual(ft.activity_verdict("cycling", None, "bikepacking"), "related")
        self.assertEqual(ft.activity_verdict("alpine", None, "hiking"), "related")
        self.assertEqual(ft.activity_verdict("city", None, "hiking"), "wrong")
        self.assertEqual(ft.activity_verdict("mixed", {"family": 0.6, "hiking": 0.4}, "family"), "mixed_contains")
        self.assertEqual(ft.activity_verdict("mixed", None, None), "unknown")

    def test_cli_records_commands_and_failures(self):
        cli(["fieldtest", "start", str(self.p)])
        d = ft.load(self.p)
        self.assertEqual(d["input"]["aspect"], "9:16")  # taken from project.json
        with self.assertRaises(BaseException):
            cli(["validate", str(self.p)])  # no media/timeline yet -> fails, but is logged
        cmds = ft.commands(self.p)
        self.assertEqual(cmds[-1]["cmd"], "validate")
        self.assertFalse(cmds[-1]["ok"])
        cli(["fieldtest", "gap", str(self.p), "noční záběry – žádné pravidlo", "--skill", "outdoor-shot-scoring"])
        cli(["fieldtest", "finding", str(self.p), "pan příliš rychlý", "--category", "skill_gap", "--scope",
             "general", "--key", "pan-too-fast"])
        cli(["fieldtest", "rate", str(self.p), "--by", "user", "--camera", "4", "--dramaturgy", "3"])
        cli(["fieldtest", "truth", str(self.p), "--activity", "hiking", "--media-errors", "1"])
        cli(["fieldtest", "final", str(self.p), "--finish"])
        cli(["fieldtest", "report", str(self.p)])
        rep = (self.p / "fieldtest" / "report.md").read_text(encoding="utf-8")
        from studio.i18n import t as tr
        self.assertIn(tr("fieldtest.rep.interventions_needed", n=0), rep)  # P4.1: report in the CLI language
        self.assertIn("noční záběry", rep)  # text of the gap = data, never translated
        self.assertIn("pan-too-fast", rep)
        m = ft.load(self.p)["metrics"]
        self.assertIn("video-quality-control", ft.COMMAND_SKILL.values())
        self.assertIn("outdoor-storytelling", m["skills"]["via_commands"])  # validate -> storytelling
        self.assertEqual(m["findings"]["skill_gap"], 1)
        self.assertTrue(m["time"]["finished"])

    def test_report_with_media_and_context(self):
        ft.start(self.p, "D:/trip", 60, "9:16")
        write_json(self.p / "media.json", {"source_dir": "x", "kinds": {"video_360": 2, "photo": 1},
                                           "media": [{"id": "a", "probe_status": "ok", "kind": "video_360"},
                                                     {"id": "b", "probe_status": "ok", "kind": "video_360",
                                                      "kind_confidence": "low"},
                                                     {"id": "c", "probe_status": "ok", "kind": "photo"}]})
        write_json(self.p / "analysis" / "context.json", {"activity": "alpine", "confidence": "medium"})
        ft.set_truth(self.p, activity="hiking", media_errors=0)
        m = ft.metrics(self.p, run_review=False)
        self.assertEqual(m["media"]["low_confidence"], ["b"])
        self.assertEqual(m["media"]["accuracy"], 1.0)
        self.assertEqual(m["activity"]["verdict"], "related")


class TestFieldTestIndex(unittest.TestCase):
    def test_promotion_needs_two_films(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            for name, findings in (("trip_a", [("pan-too-fast", "general", "skill_gap"),
                                               ("fog", "general", "agent_decision")]),
                                   ("trip_b", [("pan-too-fast", "activity", "implementation_bug"),
                                               ("dark-forest", "film", "source_limitation")])):
                p = _project(root, name)
                ft.start(p, "src", 60, "16:9")
                for key, scope, cat in findings:
                    ft.add_finding(p, key + " text", cat, scope, key)
                ft.report(p, run_review=False)
            res = ft.index(root, root / "idx.md")
            self.assertEqual(list(res["promotion_candidates"]), ["pan-too-fast"])
            md = (root / "idx.md").read_text(encoding="utf-8")
            self.assertIn("fog", md)  # listed, but only as single-film
            from studio.i18n import t as tr
            self.assertNotIn("dark-forest", md.split(tr("fieldtest.idx.h_candidates"))[1].split("##")[0])
            self.assertEqual(len(res["rows"]), 2)


class TestFieldTestLanguages(unittest.TestCase):
    """P4.1: reports in the CLI language; texts of the user / agent are data; old records keep working."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        from studio import i18n
        i18n.set_lang(None)
        self.tmp.cleanup()

    def test_old_record_without_ids_loads_and_reports(self):
        from studio import i18n
        p = _project(self.root, "old")
        (p / "fieldtest").mkdir()
        old_gap = "vizuální kontrola nedoložena u final.mp4 – film nelze označit READY"
        old = {"fieldtest_version": 1, "baseline": "0.2.0", "tool_version": "0.3.1",
               "started": "2025-06-01T10:00:00+02:00", "finished": "2025-06-01T15:00:00+02:00", "tester": None,
               "input": {"source": "D:/x", "duration_s": 90, "aspect": "16:9", "optional": {}},
               "truth": {}, "skills_used": [], "ratings": {"user": {"overall": 3.5}},
               "interventions": [{"t": "x", "what": "vynechat druhý tunel", "kind": "correction", "phase": "",
                                  "by": "user"}],
               "gaps": [{"t": "x", "situation": old_gap, "skill": "video-quality-control", "workaround": "",
                         "category": "agent_decision", "auto": "visual_qa_missing"}],
               "findings": [{"t": "x", "text": "pan příliš rychlý", "category": "skill_gap", "scope": "general",
                             "key": "pan-too-fast", "evidence": "", "proposal": "", "status": "open"}],
               "final": {"timeline": None, "video": None},
               "outputs": {"16x9": {"ratings": {}, "aspect": "16:9", "video": "output/final.mp4"}},
               "metrics": {"autonomy": {"interventions_needed": 1}, "review": {"verdict": "OK"}}}
        write_json(p / "fieldtest" / "fieldtest.json", old)
        for lang in ("en", "cs"):
            i18n.set_lang(lang)
            rep = ft.report(p, run_review=False).read_text(encoding="utf-8")
            self.assertIn(i18n.t("fieldtest.rep.h_gaps"), rep)
            for data in (old_gap, "vynechat druhý tunel", "pan příliš rychlý"):  # data are never translated
                self.assertIn(data, rep)
            self.assertIn(i18n.t("fieldtest.qa_not_run"), rep)
            ft.index(self.root, self.root / f"idx_{lang}.md")
            self.assertIn(i18n.t("fieldtest.idx.h_single"), (self.root / f"idx_{lang}.md").read_text(encoding="utf-8"))
        d = ft.load(p)
        self.assertEqual(d["gaps"][0]["situation"], old_gap)  # the old record itself is unchanged
        self.assertNotIn("situation_id", d["gaps"][0])
        self.assertEqual(d["metrics"]["outputs"]["16x9"]["qa"]["status"], "neprovedeno")  # machine value

    def test_generated_gap_follows_the_report_language(self):
        from studio import i18n
        p = _project(self.root)
        ft.start(p, "src", 60, "16:9")
        ft.set_final(p, "timeline.json", "output/final.mp4", finished=True)
        g = ft.load(p)["gaps"][0]
        self.assertEqual((g["auto"], g["situation_id"]), ("visual_qa_missing", "fieldtest.gap_visual_qa_missing"))
        self.assertEqual(g["situation_params"], {"videos": "final.mp4"})
        for lang in ("en", "cs"):
            i18n.set_lang(lang)
            rep = ft.report(p, run_review=False).read_text(encoding="utf-8")
            self.assertIn(i18n.t("fieldtest.gap_visual_qa_missing", videos="final.mp4"), rep)
        self.assertNotEqual(i18n.tl("en", "fieldtest.rep.h_gaps"), i18n.tl("cs", "fieldtest.rep.h_gaps"))

    def test_review_findings_carry_ids_and_matching_ignores_language(self):
        from studio import i18n
        from studio.review import review_timeline
        from test_v031 import tunnel_project
        entry = {"code": "motif_repeated", "clips": ["a", "t2", "d"], "kind": "director_decision",
                 "reason": "tunel je skutečný charakter trasy – tři tunely za sebou",
                 "alternatives": ["vynechat druhý tunel (ztráta návaznosti)"]}
        res = {}
        for lang in ("en", "cs"):
            i18n.set_lang(lang)
            r = review_timeline(tunnel_project(self.root / lang, accepted=[entry, dict(entry, code="*")]), write=False)
            res[lang] = r
            for i in r["issues"]:
                if i.get("msg_id"):
                    self.assertEqual(i["msg"], i18n.t(i["msg_id"], **i["msg_params"]), i["code"])
            self.assertIn("review.accepted_invalid", [i.get("msg_id") for i in r["issues"]])
        machine = lambda r: (r["verdict"], r["severity_counts"], r["accepted_counts"],  # noqa: E731
                             [(i["code"], i.get("severity"), i.get("msg_id"), bool(i.get("accepted")))
                              for i in r["issues"]])
        self.assertEqual(machine(res["en"]), machine(res["cs"]))  # the language changes only texts
        self.assertEqual(res["en"]["verdict"], "OK WITH ACCEPTED FINDINGS")


class TestMapsAsFinishedMedia(unittest.TestCase):
    def test_format_note(self):
        self.assertTrue(format_note([1080, 1920], "9:16")["matches_output"])
        n = format_note([1920, 1080], "9:16")
        self.assertFalse(n["matches_output"])
        self.assertIn("9:16", n["note"])

    def test_map_never_cropped_only_informed(self):
        m = {"dimensions": [1920, 1080]}
        blur = map_clip_issues({"fit": "blur"}, m, "9:16", 40, 0.25)
        self.assertEqual([(i["code"], i["severity"]) for i in blur], [("map_format_differs", "P3")])
        cover = map_clip_issues({"fit": "cover"}, m, "9:16", 40, 0.25)
        self.assertEqual(cover[0]["code"], "map_cropped")
        self.assertEqual(map_clip_issues({"fit": "cover"}, {"dimensions": [1080, 1920]}, "9:16", 40, 0.25), [])


if __name__ == "__main__":
    unittest.main()
