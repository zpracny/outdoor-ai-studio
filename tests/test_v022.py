"""Testy opravné verze 0.2.2 (schváleno 2026-12-23).

15 testů připravených před implementací + 9 doplněných podle schválení (pokrytí a důvěryhodnost skóre, pořadí
kandidátů, dvojí započtení důkazů, nesouvisející kombinace, časové značky, poměry stran, cesty s diakritikou)."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _support import requires_ffmpeg  # noqa: E402  (P2: test categories, see tests/_support.py)
from studio.cli import main as cli
from studio.common import write_json
from studio.context import infer_activity
from studio.fieldtest import activity_verdict
from studio.profiles import activity_profile
from studio.scoring import shot_score

CYC = activity_profile("cycling")


def _media(days: int) -> dict:
    return {"media": [{"id": f"v{i}", "type": "video", "kind": "video_360", "probe_status": "ok", "duration_s": 30,
                       "capture_time": f"2026-05-{20 + d:02d}T{9 + i % 3:02d}:00:00"}
                      for d in range(days) for i in range(3)]}


def _ann(cues: list[str]) -> dict:
    return {"media": {"v0": {"cues": cues}, "v1": {"cues": cues}}}


class TestUnannotatedScore(unittest.TestCase):
    """1) Záběr bez vizuální anotace nesmí dostat zavádějící (maximální) skóre."""

    def test_no_visual_component_gives_no_score(self):
        c = {"id": "s03", "kind": "360", "view_class": "route"}
        r = shot_score(c, None, CYC, motion={"static": True}, motion_issues=[])
        self.assertIsNone(r["score"])  # 0.2.1: 100.0 (jen měřené složky = 1.0)
        self.assertTrue(r.get("unscored"))
        self.assertEqual(r["coverage"], 0.25)  # motion+originality+continuity = 25 % vah

    def test_partial_visual_still_scored_with_coverage(self):
        c = {"id": "s04", "kind": "360", "view_class": "landscape"}
        r = shot_score(c, {"aesthetic": 4}, CYC, motion={"static": True}, motion_issues=[])
        self.assertIsNotNone(r["score"])
        self.assertFalse(r.get("unscored", False))
        self.assertLess(r["coverage"], 0.5)

    def test_partial_annotation_states_coverage_and_reliability(self):
        c = {"id": "x", "kind": "360", "view_class": "landscape"}
        full = {"aesthetic": 4, "story": 4, "environment_interest": 4, "composition": 4, "technical": 4}
        r_full = shot_score(c, full, CYC, motion={"static": True}, motion_issues=[])
        r_half = shot_score(c, {"aesthetic": 4, "story": 4, "composition": 4}, CYC, motion={"static": True},
                            motion_issues=[])
        r_thin = shot_score(c, {"technical": 5}, CYC, motion={"static": True}, motion_issues=[])
        self.assertEqual((r_full["visual_coverage"], r_full["reliability"]), (1.0, "high"))
        self.assertEqual((r_half["visual_coverage"], r_half["reliability"]), (0.67, "medium"))
        self.assertEqual(r_thin["reliability"], "low")
        self.assertIn("composition", r_thin["missing"])
        none = shot_score(c, None, CYC, motion={"static": True}, motion_issues=[])
        self.assertEqual((none["visual_coverage"], none["reliability"]), (0.0, "none"))

    def test_unscored_never_preferred_when_ranking(self):
        from studio.scoring import rank_shots
        c = lambda i: {"id": i, "kind": "360", "view_class": "landscape"}  # noqa: E731
        st = {"motion": {"static": True}, "motion_issues": []}
        scores = {"unrated": shot_score(c("unrated"), None, CYC, **st),
                  "thin": shot_score(c("thin"), {"technical": 5}, CYC, **st),  # 100 % of almost nothing
                  "good": shot_score(c("good"), {"aesthetic": 4, "story": 4, "environment_interest": 4,
                                                  "composition": 4, "technical": 4}, CYC, **st),
                  "weak": shot_score(c("weak"), {"aesthetic": 2, "story": 2, "environment_interest": 2,
                                                  "composition": 2, "technical": 3}, CYC, **st)}
        self.assertGreater(scores["thin"]["score"], scores["good"]["score"])  # raw number alone would mislead
        self.assertEqual(rank_shots(scores), ["good", "weak", "thin", "unrated"])

    def test_review_reports_unannotated_clip(self):
        from studio.review import review_timeline
        from tests.test_generalization import _fake_project, v360
        media = [{"id": "v1", "type": "video", "kind": "video_360", "duration_s": 100}]
        k = [{"t_s": 0, "yaw": 0, "pitch": 0, "hfov": 95}]
        clips = [v360("a", "v1", 0, 4, "landscape", k), v360("b", "v1", 10, 4, "route", k)]
        ann = {"clips": {"v1@0.0": {"aesthetic": 4, "story": 4, "environment_interest": 4, "composition": 4}}}
        with tempfile.TemporaryDirectory() as t:
            r = review_timeline(_fake_project(Path(t), clips, media, ann, {"activity": "cycling"}), write=False)
        un = [i for i in r["issues"] if i["code"] == "clip_unannotated"]
        self.assertEqual([(i["clip"], i["severity"]) for i in un], [("b", "P3")])
        self.assertIsNone(r["scores"]["b"]["score"])


class TestParentChildActivity(unittest.TestCase):
    """2) Rodičovský a odvozený profil si nesmí konkurovat (T01: mixed cycling/bikepacking)."""

    def test_multiday_bike_with_bags_is_bikepacking(self):
        r = infer_activity(_media(3), {}, _ann(["bicycle", "handlebar", "bike_bags", "helmet_bike"]))
        self.assertEqual(r["activity"], "bikepacking")  # 0.2.1: "mixed"
        self.assertNotIn("cycling", r["mix"])  # rodič je složen do potomka
        self.assertIn("context.ev.specialization", [e["id"] for e in r["evidence_ids"]])  # P4.1: by id

    def test_single_day_bike_without_bags_stays_cycling(self):
        r = infer_activity(_media(1), {}, _ann(["bicycle", "handlebar", "helmet_bike"]))
        self.assertEqual(r["activity"], "cycling")

    def test_alpine_child_of_hiking(self):
        r = infer_activity(_media(1), {}, _ann(["hiking_poles", "backpack", "glacier", "summit_cross"]))
        self.assertEqual(r["activity"], "alpine")

    def test_unrelated_activities_still_mixed(self):
        r = infer_activity(_media(1), {}, _ann(["bicycle", "handlebar", "children", "stroller"]))
        self.assertEqual(r["activity"], "mixed")

    def test_evidence_not_counted_twice(self):
        # speed 3 km/h matches hiking (1.5-6) and alpine (0.8-4): one fact, must count once after folding
        media = {"media": [{"id": "a", "type": "video", "kind": "video_360", "duration_s": 60,
                            "capture_time": "2025-02-26T09:00:00"},
                           {"id": "b", "type": "video", "kind": "video_360", "duration_s": 60,
                            "capture_time": "2025-02-26T13:00:00"}]}
        r = infer_activity(media, {"route": {"distance_km": 12, "duration_h": 4}}, _ann(["hiking_poles"]))
        cue_pts = 2.0 / 2 * 3 * 2  # hiking_poles on 2 media
        self.assertEqual(r["activity"], "hiking")
        self.assertAlmostEqual(r["scores"]["hiking"], cue_pts + 1.5)  # + speed once (not 3.0)
        self.assertNotIn("alpine", r["scores"])
        # bikepacking keeps parent points exactly once: cycling cues + own cues + multi-day, no 0.5x parent bonus
        r = infer_activity(_media(3), {}, _ann(["bicycle", "bike_bags"]))
        self.assertAlmostEqual(r["scores"]["bikepacking"], 6.0 + 6.0 + 1.0)

    def test_parent_child_plus_unrelated_is_mixed(self):
        # bike (6) + bags (6) vs family (12): parent and child are one activity -> a real tie with family.
        # 0.2.1 compared cycling 6 / bikepacking 6 / family 12 separately and wrongly answered "family".
        cues = ["bicycle", "bike_bags", "children", "stroller"]
        r = infer_activity(_media(1), {}, {"media": {"v0": {"cues": cues}}})
        self.assertEqual(r["activity"], "mixed")
        # 0.3.1 (schváleno uživatelem 2026-12-23, terénní test T03): brašny bez vícedenního důkazu = cyklistika.
        # Záměr testu trvá: kolo + brašny jsou JEDNA aktivita, s rodinou tvoří skutečnou směs (ne „family“).
        # Slučování rodiče a potomka ve směsi ověřuje vícedenní případ test_multiday_parent_child_plus_unrelated.
        self.assertEqual(set(r["mix"]), {"cycling", "family"})
        r = infer_activity(_media(1), {}, {"media": {"v0": {"cues": ["bicycle", "helmet_bike", "hiking_poles",
                                                                     "backpack"]}}})
        self.assertEqual((r["activity"], set(r["mix"])), ("mixed", {"cycling", "hiking"}))

    def test_multiday_parent_child_plus_unrelated(self):
        # 0.3.1: the same mix on a 3-day trip - bags + consecutive days = bikepacking; the parent (cycling) is folded
        # into the child and the unrelated activity stays a separate member of the mix.
        cues = ["bicycle", "bike_bags", "children", "stroller"]
        r = infer_activity(_media(3), {}, {"media": {"v0": {"cues": cues}}})
        # bikepacking 6 + 6 + 1 (vícedenní) = 13 vs family 12 -> vítěz o 1,0 (stejně jako v 0.3.0); podstatné je
        # sloučení: rodič není samostatný člen směsi, nesouvisející aktivita ano.
        self.assertIn(r["activity"], ("bikepacking", "mixed"))
        self.assertEqual(set(r["mix"]), {"bikepacking", "family"})
        self.assertNotIn("cycling", r["scores"])
        self.assertIn("context.ev.specialization", [e["id"] for e in r["evidence_ids"]])  # P4.1: by id

    def test_user_activity_still_wins(self):
        r = infer_activity(_media(3), {"activity": "cycling"}, _ann(["bicycle", "bike_bags"]))
        self.assertEqual((r["activity"], r["confidence"]), ("cycling", "user"))

    def test_fieldtest_verdict_mixed_parent_child_is_related(self):
        self.assertEqual(activity_verdict("mixed", {"cycling": 0.7, "bikepacking": 0.3}, "bikepacking"), "related")
        self.assertEqual(activity_verdict("mixed", {"cycling": 0.7, "family": 0.3}, "bikepacking"), "wrong")
        self.assertEqual(activity_verdict("mixed", {"family": 0.6, "hiking": 0.4}, "family"), "mixed_contains")


class TestNegativeAngles(unittest.TestCase):
    """3) Záporné úhly: `--start -125,33,118` (bez =) musí fungovat a nápověda/skill to musí uvádět."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = Path(self.tmp.name) / "film"
        self.p.mkdir()
        write_json(self.p / "project.json", {"source_dir": "x", "target_duration_s": 30, "aspect_ratio": "16:9",
                                             "width": 1920, "height": 1080, "fps": 30, "activity": "cycling"})
        write_json(self.p / "media.json", {"source_dir": "x", "media": []})

    def tearDown(self):
        self.tmp.cleanup()

    def test_space_separated_negative_values(self):
        cli(["plan-camera", str(self.p), "--start", "-125,33,118", "--target", "-10,2,100", "--duration", "7"])

    def test_help_mentions_negative_syntax(self):
        r = subprocess.run(["python", "run_studio.py", "plan-camera", "-h"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", cwd=Path(__file__).resolve().parents[1])
        from _support import tr  # P4.1: the help is in the CLI language (argparse re-wraps it: compare without spaces)
        self.assertIn("".join(tr("cli.help.plan_camera.start").split()), "".join(r.stdout.split()))

    def test_skill_documents_negative_angles(self):
        # P3: SKILL.md is canonical English, SKILL.cs.md its controlled Czech translation - both must document it
        d = Path(__file__).resolve().parents[1] / "skills" / "360-virtual-camera"
        self.assertIn("negative", (d / "SKILL.md").read_text(encoding="utf-8"))
        self.assertIn("záporn", (d / "SKILL.cs.md").read_text(encoding="utf-8"))


@requires_ffmpeg
class TestDenseFrames(unittest.TestCase):
    """4) Příkaz `frames`: hustý kontaktní arch hotového videa s časovými značkami a volitelným intervalem."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name) / "Výlet s mezerou – Údolí"  # spaces + Czech diacritics
        self.d.mkdir()
        self.v = self._make("Žluťoučký kůň.mp4", 640, 360)

    def tearDown(self):
        self.tmp.cleanup()

    def _make(self, name: str, w: int, h: int, fps: int = 30, dur: float = 4) -> Path:
        p = self.d / name
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={w}x{h}:r={fps}:d={dur}",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(p)], check=True)
        return p

    def _dims(self, p: Path):
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                            "-of", "json", str(p)], capture_output=True, text=True)
        s = json.loads(r.stdout)["streams"][0]
        return s["width"], s["height"]

    def test_interval_and_layout(self):
        from studio.frames import dense_sheet
        res = dense_sheet(self.v, interval=0.5, cols=4, width=160)
        self.assertEqual(res["frames"], 8)  # 4 s / 0.5 s
        self.assertEqual(len(res["pages"]), 1)
        self.assertEqual(self._dims(Path(res["pages"][0])), (4 * 160, 2 * 90))
        self.assertEqual(res["timestamps"][:3], [0.0, 0.5, 1.0])

    def test_timestamps_are_real_frame_times(self):
        from studio.frames import dense_sheet
        for interval, start in ((0.25, 1.0), (0.35, 0.0), (1 / 30, 2.0)):
            res = dense_sheet(self.v, interval=interval, start=start, end=start + 1.0, width=64)
            self.assertEqual(len(res["frame_times"]), res["frames"], (interval, res["frame_times"]))
            for want, got in zip(res["timestamps"], res["frame_times"]):
                self.assertLessEqual(abs(want - got), 0.5 / 30 + 1e-3, (interval, want, got))
            self.assertEqual(len(set(res["frame_times"])), len(res["frame_times"]))  # no frame twice

    def test_range_and_paging(self):
        from studio.frames import dense_sheet
        res = dense_sheet(self.v, interval=0.25, start=1.0, end=3.0, cols=4, rows=2, width=160)
        self.assertEqual(res["frames"], 8)
        self.assertEqual(len(res["pages"]), 1)
        res = dense_sheet(self.v, interval=0.25, cols=4, rows=2, width=160)
        self.assertEqual(len(res["pages"]), 2)  # 16 snímků / 8 na stránku
        self.assertTrue(all(p.endswith(f"_p0{i + 1}.jpg") for i, p in enumerate(res["pages"])))
        self.assertEqual(len(res["frame_times"]), 16)
        res = dense_sheet(self.v, interval=0.5, cols=3, rows=1, width=96)  # 8 frames -> pages 3+3+2
        self.assertEqual(len(res["pages"]), 3)
        self.assertEqual(self._dims(Path(res["pages"][-1])), (2 * 96, 54))

    def test_aspect_ratios(self):
        from studio.frames import dense_sheet
        for name, (w, h), tile in (("v916.mp4", (360, 640), (90, 160)), ("v11.mp4", (400, 400), (90, 90)),
                                   ("v169.mp4", (640, 360), (160, 90))):
            v = self._make(name, w, h, dur=2)
            res = dense_sheet(v, interval=1.0, cols=2, width=tile[0])
            self.assertEqual(tuple(res["tile"]), tile, name)
            self.assertEqual(self._dims(Path(res["pages"][0])), (2 * tile[0], tile[1]), name)

    def test_never_overwrites(self):
        from studio.frames import dense_sheet
        a = dense_sheet(self.v, interval=1.0)["pages"][0]
        before = Path(a).read_bytes()
        b = dense_sheet(self.v, interval=1.0)["pages"][0]
        self.assertNotEqual(a, b)
        self.assertTrue(b.endswith("_v2.jpg"))
        self.assertEqual(Path(a).read_bytes(), before)
        out = self.d / "můj arch.jpg"
        out.write_bytes(b"keep")
        c = dense_sheet(self.v, interval=1.0, out=out)["pages"][0]
        self.assertEqual(out.read_bytes(), b"keep")
        self.assertEqual(Path(c).name, "můj arch_v2.jpg")

    def test_default_location_in_project_qa(self):
        from studio.frames import dense_sheet
        outdir = self.d / "projekt" / "output"
        outdir.mkdir(parents=True)
        v = outdir / "final.mp4"
        v.write_bytes(self.v.read_bytes())
        res = dense_sheet(v, interval=2.0)
        self.assertEqual(Path(res["pages"][0]).parent, self.d / "projekt" / "qa")
        self.assertEqual(Path(res["pages"][0]).name, "final_frames_2s.jpg")

    def test_invalid_input(self):
        from studio.frames import dense_sheet
        with self.assertRaises(ValueError):
            dense_sheet(self.v, interval=0.001)
        with self.assertRaises(ValueError):
            dense_sheet(self.v, start=3.0, end=2.0)

    def test_cli(self):
        cli(["frames", str(self.v), "--interval", "1", "--start", "1", "--end", "3"])
        self.assertTrue((self.d / "Žluťoučký kůň_frames_1s.jpg").exists())


if __name__ == "__main__":
    unittest.main()
