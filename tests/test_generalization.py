"""Regression tests for Outdoor AI Studio 0.2 (generalization): profiles, virtual camera over TIME, occlusion,
distractors, motif repetition, opening/climax strength, adaptive pacing, aspect-ratio director (all 3 formats),
media kind detection, map animations, activity context, missing media types.

Run: python -m unittest discover -s tests -v   (from the tool folder). Synthetic media only;
real-material checks live in tools/regression_matrix.py."""
from __future__ import annotations

import json
import math
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _support import requires_ffmpeg, rmtree_all  # noqa: E402  (P2: test categories, see tests/_support.py)

from studio.aspect import adapt_timeline, photo_fit, size_ok  # noqa: E402
from studio.camera import (analyze_motion, camera_issues, motion_profile, occlusion_fraction, plan_move,  # noqa: E402
                           plan_reveal, project, ray, refine_target)
from studio.classify import classify_media  # noqa: E402
from studio.common import Logger, write_json  # noqa: E402
from studio.context import infer_activity  # noqa: E402
from studio.ingest import ingest  # noqa: E402
from studio.maps import analyze_map  # noqa: E402
from studio.pacing import plan, review as pacing_review  # noqa: E402
from studio.profiles import ACTIVITIES, activity_profile, aspect_profile, shot_range  # noqa: E402
from studio.render import render  # noqa: E402
from studio.review import review_timeline  # noqa: E402
from studio.scoring import distractor_penalty, motif_repetition  # noqa: E402
from studio.timeline import ease, validate  # noqa: E402


def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def codes(issues):
    return {i["code"] for i in issues}


CYC = activity_profile("cycling")["camera"]
HIK = activity_profile("hiking")["camera"]


class TestProfiles(unittest.TestCase):
    def test_all_activities_load_and_inherit(self):
        for a in ACTIVITIES:
            p = activity_profile(a)
            self.assertIn("camera", p)
            self.assertIn("landscape", p["shot_len_s"])
        self.assertEqual(activity_profile("bikepacking")["camera"]["max_peak_speed_fw"],
                         activity_profile("cycling")["camera"]["max_peak_speed_fw"])  # inherits cycling
        self.assertGreater(activity_profile("alpine")["max_same_class_run"], activity_profile("cycling")["max_same_class_run"])

    def test_mixed_blend(self):
        p = activity_profile({"cycling": 0.5, "hiking": 0.5})
        lo, hi = HIK["max_peak_speed_fw"], CYC["max_peak_speed_fw"]
        self.assertTrue(lo < p["camera"]["max_peak_speed_fw"] < hi)
        self.assertEqual(p["name"], "mixed")

    def test_shot_range_adapts_to_length_and_aspect(self):
        p = activity_profile("hiking")
        spot, film = shot_range(p, "landscape", 30, "16:9"), shot_range(p, "landscape", 600, "16:9")
        self.assertLess(spot[1], film[1])
        self.assertLess(shot_range(p, "landscape", 120, "9:16")[1], shot_range(p, "landscape", 120, "16:9")[1])
        self.assertLess(shot_range(activity_profile("cycling"), "route", 120)[1], shot_range(p, "route", 120)[1])

    def test_legacy_class_names(self):
        p = activity_profile("cycling")
        self.assertEqual(shot_range(p, "rider_front", 60), shot_range(p, "person_front", 60))
        self.assertEqual(shot_range(p, "road", 60), shot_range(p, "route", 60))


class TestCameraTime(unittest.TestCase):
    """Virtual camera checked over time (speed / acceleration / holds), not on single frames."""

    def test_smoother_ease_zero_velocity_and_acceleration(self):
        h = 1e-4
        for u in (0.0, 1.0):
            v = (ease(min(1, u + h), "smoother") - ease(max(0, u - h), "smoother")) / (2 * h if 0 < u < 1 else h)
            self.assertLess(abs(v), 1e-2)
        a0 = (ease(2 * h, "smoother") - 2 * ease(h, "smoother") + ease(0, "smoother")) / h ** 2
        a0s = (ease(2 * h, "smooth") - 2 * ease(h, "smooth") + ease(0, "smooth")) / h ** 2
        self.assertLess(abs(a0), 0.1)
        self.assertGreater(abs(a0s), 5)  # smoothstep jumps in acceleration -> why planner uses smoother

    def test_fast_pan_without_hold_is_flagged(self):
        kfs = [{"t_s": 0, "yaw": 0, "pitch": 20, "hfov": 115}, {"t_s": 1.3, "yaw": 0, "pitch": 20, "hfov": 115},
               {"t_s": 3.95, "yaw": -150, "pitch": 10, "hfov": 92}]
        m = analyze_motion(kfs, 4.0, CYC)
        c = {"id": "x", "view_class": "person_front", "camera_keyframes": kfs, "_dur": 4.0}
        got = codes(camera_issues(c, m, CYC, "16:9"))
        self.assertIn("camera_too_fast", got)
        self.assertIn("hold_end_short", got)

    def test_speed_profile_is_bell_shaped(self):
        kfs = [{"t_s": 0, "yaw": 0, "hfov": 90}, {"t_s": 4, "yaw": 90, "hfov": 90, "ease": "smoother"}]
        prof = motion_profile(kfs, 4.0)
        sp = [p["speed_dps"] for p in prof]
        peak = sp.index(max(sp))
        self.assertTrue(abs(prof[peak]["t"] - 2.0) < 0.1)
        self.assertTrue(all(sp[i] <= sp[i + 1] + 1e-6 for i in range(1, peak)))
        self.assertTrue(all(sp[i] >= sp[i + 1] - 1e-6 for i in range(peak, len(sp) - 1)))
        self.assertLess(sp[1], 1.0)
        self.assertAlmostEqual(max(sp), 1.875 * 90 / 4, delta=1.0)

    def test_static_and_slow_drift_are_fine(self):
        c = {"id": "s", "view_class": "landscape", "camera_keyframes": [{"t_s": 0, "yaw": 10, "hfov": 90}], "_dur": 5}
        self.assertEqual(camera_issues(c, analyze_motion(c["camera_keyframes"], 5, CYC), CYC, "16:9"), [])
        drift = [{"t_s": 0, "yaw": 0, "hfov": 100}, {"t_s": 4.9, "yaw": 25, "pitch": 3, "hfov": 85}]
        c2 = {"id": "d", "view_class": "landscape", "camera_keyframes": drift, "_dur": 5}
        m = analyze_motion(drift, 5, CYC)
        self.assertFalse(m["static"])
        self.assertNotIn("hold_end_short", codes(camera_issues(c2, m, CYC, "16:9")))

    def test_stop_and_go(self):
        kfs = [{"t_s": 0, "yaw": 0, "hfov": 90}, {"t_s": 2, "yaw": 40, "hfov": 90}, {"t_s": 4, "yaw": 80, "hfov": 90},
               {"t_s": 6, "yaw": 80, "hfov": 90}]
        m = analyze_motion(kfs, 6, CYC)
        self.assertTrue(m["stop_and_go"])
        kfs2 = [kfs[0], {"t_s": 4, "yaw": 80, "hfov": 90, "ease": "smoother"}, kfs[3]]
        self.assertFalse(analyze_motion(kfs2, 6, CYC)["stop_and_go"])

    def test_horizon(self):
        kfs = [{"t_s": 0, "yaw": 0, "pitch": 18, "roll": 4, "hfov": 90}]
        c = {"id": "h", "view_class": "landscape", "camera_keyframes": kfs, "_dur": 3}
        got = codes(camera_issues(c, analyze_motion(kfs, 3, CYC), CYC, "16:9"))
        self.assertIn("horizon_roll", got)
        self.assertIn("horizon_pitch", got)

    def test_activity_changes_tolerance(self):
        kfs = [{"t_s": 0, "yaw": 0, "hfov": 90}, {"t_s": 0.8, "yaw": 0, "hfov": 90},
               {"t_s": 4.8, "yaw": 100, "hfov": 90, "ease": "smoother"}]  # peak 0.52 frame widths/s
        m = analyze_motion(kfs, 6.5, CYC)
        c = {"id": "a", "view_class": "landscape", "camera_keyframes": kfs, "_dur": 6.5}
        self.assertNotIn("camera_too_fast", codes(camera_issues(c, m, CYC, "16:9")))
        self.assertIn("camera_too_fast", codes(camera_issues(c, m, HIK, "16:9")))

    def test_planner_respects_limits(self):
        for lim in (CYC, HIK):
            r = plan_move({"yaw": 0, "pitch": 20, "hfov": 115}, {"yaw": -150, "pitch": 10, "hfov": 92}, 12.0, lim)
            self.assertTrue(r["fits"])
            m = analyze_motion(r["keyframes"], 12.0, lim)
            c = {"id": "p", "view_class": "landscape", "camera_keyframes": r["keyframes"], "_dur": 12.0}
            self.assertEqual([i for i in camera_issues(c, m, lim, "16:9") if i["severity"] == "P2"], [])
            self.assertGreaterEqual(m["hold_end_s"] + 0.05, lim["min_hold_end_s"])

    def test_planner_short_clip_recommends(self):
        r = plan_move({"yaw": 0, "pitch": 0, "hfov": 100}, {"yaw": 150, "pitch": 0, "hfov": 90}, 3.0, HIK,
                      source_available_s=30)
        self.assertFalse(r["fits"])
        from _support import tr  # P4.1: recommendation by id (+ the text in the CLI language)
        self.assertEqual(r["recommendation_id"], "camera.rec.extend_shot")
        self.assertEqual(r["recommendation"], tr("camera.rec.extend_shot", **r["recommendation_params"]))
        self.assertEqual(len(r["alternative_static"]), 1)
        r2 = plan_move({"yaw": 0, "pitch": 0, "hfov": 100}, {"yaw": 150, "pitch": 0, "hfov": 90}, 3.0, HIK)
        self.assertEqual(r2["recommendation_id"], "camera.rec.use_static")

    def test_planner_static_when_no_move(self):
        r = plan_move({"yaw": 30, "pitch": 0, "hfov": 90}, {"yaw": 30, "pitch": 0, "hfov": 90}, 4.0, CYC)
        self.assertEqual(len(r["keyframes"]), 1)

    def test_planner_across_seam(self):
        r = plan_move({"yaw": 170, "pitch": 0, "hfov": 90}, {"yaw": -170, "pitch": 0, "hfov": 90}, 6.0, CYC)
        self.assertAlmostEqual(r["angle_deg"], 20.0, delta=0.5)
        m = analyze_motion(r["keyframes"], 6.0, CYC)
        self.assertLessEqual(m["peak_speed_fw"], CYC["max_peak_speed_fw"])
        self.assertLess(m["peak_speed_dps"], 40)  # 20 deg, not 340 deg the long way round

    def test_reveal_is_gentle(self):
        r = plan_reveal({"yaw": 0, "pitch": 2, "hfov": 90}, 6.0, HIK)
        self.assertTrue(r["fits"])
        self.assertLessEqual(r["angle_deg"], 15)


class TestGeometry(unittest.TestCase):
    def test_ray_project_roundtrip(self):
        cam = {"yaw": 40, "pitch": 10, "roll": 0, "hfov": 90}
        for u, v in ((0, 0), (0.5, -0.3), (-0.9, 0.8)):
            y, p = ray(cam, u, v)
            uu, vv = project(cam, y, p)
            self.assertAlmostEqual(u, uu, places=4)
            self.assertAlmostEqual(v, vv, places=4)

    def test_occlusion(self):
        occ = [{"yaw": [-30, 30], "pitch": [-90, 0]}]
        self.assertGreater(occlusion_fraction({"yaw": 0, "pitch": 0, "hfov": 90}, occ), 0.25)
        self.assertEqual(occlusion_fraction({"yaw": 180, "pitch": 0, "hfov": 90}, occ), 0.0)
        seam = [{"yaw": [170, -170], "pitch": [-90, 90]}]
        self.assertGreater(occlusion_fraction({"yaw": 180, "pitch": 0, "hfov": 40}, seam), 0.4)

    def test_subject_body_is_not_occlusion_in_person_shot(self):
        occ = [{"yaw": [-40, 40], "pitch": [-90, 50], "is_subject_body": True}]
        kfs = [{"t_s": 0, "yaw": 0, "pitch": 25, "hfov": 115}]
        c = {"id": "r", "view_class": "rider_front", "camera_keyframes": kfs, "_dur": 3}
        iss = camera_issues(c, analyze_motion(kfs, 3, CYC), CYC, "16:9", None, occ, {"yaw": 0, "pitch": 20, "kind": "person"})
        self.assertNotIn("occluded_target", codes(iss))
        c2 = dict(c, view_class="landscape")
        occ2 = [dict(occ[0], is_subject_body=False)]
        self.assertIn("occluded_target", codes(camera_issues(c2, analyze_motion(kfs, 3, CYC), CYC, "16:9", None, occ2)))

    def test_person_distortion_at_edge(self):
        kfs = [{"t_s": 0, "yaw": 0, "pitch": 0, "hfov": 118}]
        c = {"id": "e", "view_class": "person_front", "camera_keyframes": kfs, "_dur": 3}
        iss = camera_issues(c, analyze_motion(kfs, 3, CYC), CYC, "16:9", None, None, {"yaw": 48, "pitch": 0, "kind": "person"})
        self.assertIn("person_distorted", codes(iss))

    def test_refine_target_reduces_occlusion(self):
        occ = [{"yaw": [-130, -60], "pitch": [-90, -5]}]
        r = refine_target({"yaw": -100, "pitch": 0, "hfov": 90}, occ)
        self.assertLess(r["occlusion_after"], r["occlusion_before"])
        self.assertLessEqual(abs(r["shift"]["yaw"]), 20)


class TestDistractorsAndRepetition(unittest.TestCase):
    def test_context_dependent(self):
        p = activity_profile("cycling")
        self.assertEqual(distractor_penalty([{"type": "route_surface", "area": 0.5}], "route", p)[0], 0.0)
        self.assertGreater(distractor_penalty([{"type": "route_surface", "area": 0.5}], "landscape", p)[0], 0.0)
        self.assertEqual(distractor_penalty([{"type": "route_surface", "area": 0.2}], "landscape", p)[0], 0.0)
        self.assertEqual(distractor_penalty([{"type": "railing", "area": 0.4, "role": "leading_line"}], "landscape", p)[0], 0.0)
        self.assertGreater(distractor_penalty([{"type": "hand", "area": 0.03, "covers_subject": True}], "landscape", p)[0], 0.5)
        self.assertEqual(distractor_penalty([{"type": "hand", "area": 0.2}], "person_front", p)[0], 0.0)

    def test_activity_tolerance(self):
        b = [{"type": "building", "area": 0.6}]
        self.assertGreater(distractor_penalty(b, "landscape", activity_profile("hiking"))[0], 0)
        self.assertEqual(distractor_penalty(b, "landscape", activity_profile("city"))[0], 0)
        ppl = [{"type": "people", "area": 0.4}]
        self.assertGreater(distractor_penalty(ppl, "landscape", activity_profile("hiking"))[0], 0)
        self.assertEqual(distractor_penalty(ppl, "landscape", activity_profile("family"))[0], 0)

    def test_motif_repetition_and_leitmotif(self):
        p = activity_profile("cycling")
        clips = [{"id": f"c{i}", "timeline_start_s": i * 3.0} for i in range(6)]
        ann = {"c0": {"motifs": ["tunnel"]}, "c2": {"motifs": ["tunnel"]}, "c4": {"motifs": ["tunnel", "mountains"]},
               "c1": {"motifs": ["mountains"]}, "c3": {"motifs": ["mountains"]}, "c5": {"motifs": ["mountains"]}}
        r = motif_repetition(clips, ann, p)
        self.assertEqual([x["motif"] for x in r], ["tunnel"])  # generic environment words are not motifs
        self.assertEqual(r[0]["severity"], "P2")
        self.assertEqual(motif_repetition(clips, ann, p, ["tunnel"]), [])


def _fake_project(tmp: Path, clips: list[dict], media: list[dict], ann: dict | None = None, project: dict | None = None,
                  w: int = 1920, h: int = 1080) -> Path:
    p = tmp / "proj"
    p.mkdir(parents=True, exist_ok=True)
    write_json(p / "project.json", {"source_dir": str(tmp), "output_dir": str(p / "output"), "target_duration_s": 30,
                                    **(project or {})})
    write_json(p / "media.json", {"source_dir": str(tmp), "media": media})
    t = 0.0
    for c in clips:
        c["timeline_start_s"] = t
        t += c.get("duration_s") or (c["source_out_s"] - c["source_in_s"])
    write_json(p / "timeline.json", {"schema_version": "0.1", "fps": 30, "width": w, "height": h, "duration_s": t,
                                     "clips": clips, "audio_tracks": []})
    if ann:
        write_json(p / "analysis" / "annotations.json", ann)
    return p


def v360(i, mid, src, d, vc, kfs):
    return {"id": i, "kind": "360", "media_id": mid, "source_in_s": src, "source_out_s": src + d, "view_class": vc,
            "camera_keyframes": kfs}


class TestReviewEndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="studio_rev_"))

    def tearDown(self):
        rmtree_all(self.tmp)

    def test_reference_like_film(self):
        media = [{"id": "v1", "type": "video", "kind": "video_360", "projection": "equirectangular", "duration_s": 300},
                 {"id": "map", "type": "video", "kind": "map_animation", "dimensions": [1440, 1080], "duration_s": 10},
                 {"id": "ph", "type": "image", "kind": "photo", "dimensions": [4000, 3000]}]
        k = lambda y: [{"t_s": 0, "yaw": y, "pitch": 0, "hfov": 95}]  # noqa: E731
        clips = [{"id": "m", "kind": "flat", "media_id": "map", "source_in_s": 0, "source_out_s": 2, "view_class": "map", "fit": "cover"},
                 v360("a", "v1", 0, 3, "route", k(0)), v360("b", "v1", 10, 3, "landscape", k(60)),
                 v360("c", "v1", 20, 3, "landscape", k(-60)),
                 v360("d", "v1", 30, 4, "rider_front", [{"t_s": 0, "yaw": 180, "pitch": 25, "hfov": 115}]),
                 {"id": "p", "kind": "photo", "media_id": "ph", "duration_s": 3, "view_class": "photo", "fit": "cover",
                  "crop_y": 0.5, "zoom": 0.04},
                 v360("e", "v1", 40, 3, "landscape", k(90)), v360("f", "v1", 50, 3, "landscape", k(120)),
                 v360("g", "v1", 60, 4, "landscape", k(0))]
        ann = {"media": {"v1": {"available_views": ["person_front", "landscape", "route"]}},
               "clips": {"v1@0.0": {"aesthetic": 2, "story": 2, "environment_interest": 2, "composition": 2, "technical": 3},
                         "v1@10.0": {"motifs": ["tunnel"], "aesthetic": 3, "story": 3, "environment_interest": 3, "composition": 3, "technical": 3},
                         "v1@20.0": {"motifs": ["tunnel"], "aesthetic": 3, "story": 3, "environment_interest": 3, "composition": 3, "technical": 3},
                         "v1@40.0": {"motifs": ["tunnel"], "aesthetic": 3, "story": 3, "environment_interest": 3, "composition": 3, "technical": 3},
                         "v1@50.0": {"aesthetic": 5, "story": 5, "environment_interest": 5, "composition": 5, "technical": 5},
                         "v1@60.0": {"aesthetic": 2, "story": 2, "environment_interest": 2, "composition": 2, "technical": 3},
                         "ph@photo": {"subject_box": [0.1, 0.02, 0.9, 0.98]}}}
        p = _fake_project(self.tmp, clips, media, ann, {"activity": "cycling"})
        r = review_timeline(p, write=False)
        got = codes(r["issues"])
        for expected in ("motif_repeated", "weak_opening", "weak_ending", "map_cropped", "photo_subject_cropped"):
            self.assertIn(expected, got, expected)
        self.assertEqual(r["activity"]["used"], "cycling")
        # impossible perspective: rear view of a rider from a camera that only faces him
        clips2 = [v360("x", "v1", 0, 4, "rider_rear", [{"t_s": 0, "yaw": 0, "hfov": 100}])]
        p2 = _fake_project(self.tmp / "b", clips2, media, ann, {"activity": "cycling"})
        self.assertIn("impossible_perspective", codes(review_timeline(p2, write=False)["issues"]))

    def test_missing_annotations_are_reported_not_invented(self):
        media = [{"id": "v1", "type": "video", "kind": "video_360", "duration_s": 100}]
        clips = [v360(f"c{i}", "v1", i * 5, 3, "landscape", [{"t_s": 0, "yaw": i * 40, "hfov": 90}]) for i in range(4)]
        r = review_timeline(_fake_project(self.tmp, clips, media), write=False)
        self.assertTrue(all(s["components"]["aesthetic"]["confidence"] == "none" for s in r["scores"].values()))
        self.assertIn("story_unscored", codes(r["issues"]))
        self.assertEqual(r["activity"]["used"], "mixed")

    def test_long_film_and_pacing(self):
        media = [{"id": "v1", "type": "video", "kind": "video_360", "duration_s": 4000}]
        clips = [v360(f"c{i}", "v1", i * 20, 6, "person_front" if i % 2 else "landscape",
                      [{"t_s": 0, "yaw": 0 if i % 2 == 0 else 180, "pitch": 20 if i % 2 else 0, "hfov": 110 if i % 2 else 90}])
                 for i in range(60)]
        r = review_timeline(_fake_project(self.tmp, clips, media, project={"activity": "hiking"}), write=False)
        got = codes(r["issues"])
        self.assertIn("person_front_share", got)
        self.assertIn("metronomic", got)
        self.assertEqual(r["film_s"], 360.0)


class TestPacing(unittest.TestCase):
    def test_plan(self):
        hik, cyc = activity_profile("hiking"), activity_profile("cycling")
        self.assertLess(plan(cyc, 30)["avg_shot_s"], plan(hik, 30)["avg_shot_s"])
        self.assertLess(plan(hik, 30)["avg_shot_s"], plan(hik, 600)["avg_shot_s"])
        b = plan(cyc, 40, bpm=120)
        self.assertIn("beats_per_shot", b)
        from _support import msg_ids  # P4.1: notes checked by id (not enough material)
        self.assertIn("pacing.note.material_short", msg_ids(plan(hik, 300, n_available=5)["notes"]))
        self.assertAlmostEqual(sum(s["share"] for s in plan(hik, 60)["structure"]), 1.0)

    def test_review_flags(self):
        p = activity_profile("cycling")
        clips = [{"id": f"c{i}", "view_class": "landscape"} for i in range(4)] + [{"id": "m", "view_class": "map"}]
        dur = {"c0": 3.0, "c1": 3.0, "c2": 3.0, "c3": 3.0, "m": 10.0}
        got = codes(pacing_review(clips, dur, p, "16:9", 22))
        self.assertIn("same_class_run", got)
        self.assertIn("map_share", got)


class TestAspect(unittest.TestCase):
    def test_size_caps(self):
        self.assertEqual(size_ok(1920, 1080), [])
        self.assertEqual(size_ok(1080, 1920), [])
        self.assertEqual(size_ok(1080, 1080), [])
        self.assertEqual(size_ok(960, 540), [])
        self.assertTrue(size_ok(3840, 2160))
        self.assertTrue(size_ok(1000, 700))

    def test_photo_fit_protects_subject(self):
        self.assertEqual(photo_fit(1920, 1080, "16:9")["fit"], "cover")
        self.assertEqual(photo_fit(4000, 3000, "16:9")["fit"], "blur")  # unknown subject -> never crop
        r = photo_fit(4000, 3000, "16:9", [0.2, 0.05, 0.6, 0.5])
        self.assertEqual(r["fit"], "cover")
        hf = 0.75
        top = (1 - hf) * r["crop_y"]
        self.assertLessEqual(top, 0.05)
        self.assertEqual(photo_fit(4000, 3000, "16:9", [0.05, 0.06, 0.95, 0.92])["fit"], "blur")
        v = photo_fit(4000, 3000, "9:16", [0.45, 0.2, 0.6, 0.9])
        self.assertEqual(v["fit"], "cover")
        self.assertGreater(v["crop_x"], 0.3)
        self.assertEqual(photo_fit(4000, 3000, "9:16", [0.1, 0.2, 0.9, 0.9])["fit"], "blur")

    def test_adapt_timeline_reframes(self):
        media = {"media": [{"id": "v", "kind": "video_360"}, {"id": "m", "kind": "map_animation", "dimensions": [1920, 1080]},
                           {"id": "p", "kind": "photo", "dimensions": [4000, 3000]}]}
        tl = {"width": 1920, "height": 1080, "clips": [
            {"id": "a", "kind": "360", "media_id": "v", "view_class": "landscape", "source_in_s": 0,
             "camera_keyframes": [{"t_s": 0, "yaw": 10, "pitch": 0, "hfov": 100}]},
            {"id": "r", "kind": "360", "media_id": "v", "view_class": "rider_front", "source_in_s": 5,
             "camera_keyframes": [{"t_s": 0, "yaw": 150, "pitch": 25, "hfov": 118}]},
            {"id": "m", "kind": "flat", "media_id": "m", "view_class": "map", "source_in_s": 0},
            {"id": "p", "kind": "photo", "media_id": "p", "view_class": "photo", "fit": "cover", "zoom": 0.04}]}
        ann = {"clips": {"v@5.0": {"subject": {"yaw": 180, "pitch": 20, "kind": "person"}},
                         "p@photo": {"subject_box": [0.42, 0.1, 0.62, 0.95]}}}
        for asp in ("9:16", "1:1"):
            out = adapt_timeline(tl, asp, media, ann)
            self.assertEqual([out["width"], out["height"]], aspect_profile(asp)["max_size"])
            lo, hi = aspect_profile(asp)["hfov"]["landscape"]
            self.assertTrue(lo <= out["clips"][0]["camera_keyframes"][0]["hfov"] <= hi)
            self.assertNotEqual(out["clips"][1]["camera_keyframes"][0]["yaw"], 150)  # subject centred
            self.assertEqual(out["clips"][2]["fit"], "blur")  # map never cropped
            self.assertIn(out["clips"][3]["fit"], ("cover", "blur"))
        self.assertEqual(tl["width"], 1920)  # input untouched


@requires_ffmpeg
class TestRenderAllAspects(unittest.TestCase):
    """Real renders (synthetic media) in 16:9, 9:16 and 1:1 incl. map (blur fit), photo bg variants and pan."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="studio_asp_"))
        src = cls.tmp / "zdroj"
        src.mkdir()
        # 2:1 video WITHOUT spherical metadata, horizontally periodic (seamless) -> must be recognised as 360
        ff("-f", "lavfi", "-i", "nullsrc=s=1024x512:r=30:d=4", "-f", "lavfi", "-i", "sine=f=330:d=4:sample_rate=48000",
           "-vf", "geq=lum='128+60*sin(2*PI*(X/W*3+T*0.2))+40*cos(2*PI*Y/H)':cb=128:cr=128", "-ac", "2",
           "-c:v", "libx264", "-c:a", "aac", "-shortest", str(src / "VID_20250101_100000_00_001.mp4"))
        ff("-f", "lavfi", "-i", "color=c=0x406040:s=640x360:r=30:d=3", "-f", "lavfi", "-i", "color=c=orange:s=400x6:r=30:d=3",
           "-filter_complex", "[0:v]drawbox=x=20:y=20:w=200:h=40:color=white:t=fill[bg];"
           "[bg][1:v]overlay=x='-300+min(t,2)*200':y=150:eval=frame", "-c:v", "libx264", str(src / "route_anim.mp4"))
        ff("-f", "lavfi", "-i", "testsrc=s=800x600", "-frames:v", "1", str(src / "IMG_20250101_101000.jpg"))
        cls.src = src
        cls.proj = cls.tmp / "projekt"
        cls.log = Logger(cls.proj / "logs" / "t.log")
        write_json(cls.proj / "project.json", {"source_dir": str(src), "output_dir": str(cls.proj / "output"),
                                               "target_duration_s": 6})
        cls.media = ingest(src, cls.proj, cls.log)

    @classmethod
    def tearDownClass(cls):
        rmtree_all(cls.tmp)

    def test_kinds_detected(self):
        k = {Path(m["path"]).name: m["kind"] for m in self.media["media"]}
        self.assertEqual(k["route_anim.mp4"], "map_animation")
        self.assertEqual(k["VID_20250101_100000_00_001.mp4"], "video_360")

    def test_render_three_aspects(self):
        ids = {Path(m["path"]).name: m["id"] for m in self.media["media"]}
        base = {"schema_version": "0.1", "fps": 30, "clips": [
            {"id": "a", "kind": "360", "media_id": ids["VID_20250101_100000_00_001.mp4"], "source_in_s": 0.5,
             "source_out_s": 2.5, "timeline_start_s": 0, "view_class": "landscape",
             "camera_keyframes": [{"t_s": 0, "yaw": 0, "hfov": 90}, {"t_s": 2, "yaw": 30, "hfov": 85, "ease": "smoother"}]},
            {"id": "m", "kind": "flat", "media_id": ids["route_anim.mp4"], "source_in_s": 0, "source_out_s": 2,
             "timeline_start_s": 2, "view_class": "map", "fit": "blur"},
            {"id": "p", "kind": "photo", "media_id": ids["IMG_20250101_101000.jpg"], "duration_s": 2, "timeline_start_s": 4,
             "view_class": "photo", "fit": "blur", "bg": "blur_dark", "zoom": 0.05, "pan_x": 0.5}],
            "audio_tracks": [], "duration_s": 6.0}
        for asp, (w, h) in (("16:9", (640, 360)), ("9:16", (360, 640)), ("1:1", (480, 480))):
            tl = json.loads(json.dumps(base))
            tl["width"], tl["height"] = w, h
            if asp != "16:9":
                tl = adapt_timeline(tl, asp, self.media)
                tl["width"], tl["height"] = w, h
            self.assertEqual(validate(tl, self.media), [], asp)
            tp = self.proj / f"tl_{asp.replace(':', 'x')}.json"
            write_json(tp, tl)
            rep = render(self.proj, "final", self.log, timeline_path=tp)
            out = Path(rep["output"])
            dims = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                   "stream=width,height", "-of", "csv=p=0", str(out)], capture_output=True,
                                  text=True).stdout.strip()
            self.assertEqual(dims, f"{w},{h}", asp)
            if asp != "16:9":
                self.assertIn(asp.replace(":", "x"), out.name)

    def test_map_never_cropped_validator(self):
        ids = {Path(m["path"]).name: m["id"] for m in self.media["media"]}
        tl = {"schema_version": "0.1", "fps": 30, "width": 1080, "height": 1920, "duration_s": 2, "clips": [
            {"id": "m", "kind": "flat", "media_id": ids["route_anim.mp4"], "source_in_s": 0, "source_out_s": 2,
             "timeline_start_s": 0, "view_class": "map", "fit": "cover"}], "audio_tracks": []}
        self.assertIn("timeline.map_cropped", [getattr(e, "id", None) for e in validate(tl, self.media)])  # P4.1


@requires_ffmpeg
class TestClassifyAndMaps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="studio_cls_"))
        s = cls.tmp / "src"
        s.mkdir()
        # map-like animation: static UI + drawn route, 1 s still, 2 s drawing, 2 s still, then fade to black
        ff("-f", "lavfi", "-i", "color=c=0x3a5a3a:s=640x360:r=25:d=6", "-f", "lavfi", "-i", "color=c=orange:s=400x8:r=25:d=6",
           "-filter_complex", "[0:v]drawbox=x=10:y=10:w=180:h=30:color=white:t=fill[bg];"
           "[bg][1:v]overlay=x='if(lt(t,1),-398,if(lt(t,3),-398+(t-1)*200,2))':y=200:eval=frame,"
           "fade=t=out:st=5.2:d=0.8", "-c:v", "libx264", str(s / "export_a.mp4"))
        # camera-like footage with audio
        ff("-f", "lavfi", "-i", "testsrc2=s=640x360:r=25:d=3", "-f", "lavfi", "-i", "anoisesrc=d=3:a=0.1", "-vf",
           "noise=alls=20:allf=t", "-c:v", "libx264", "-c:a", "aac", "-shortest", str(s / "clip.mp4"))
        # 360 photo without metadata: horizontally periodic content -> seamless wrap-around
        ff("-f", "lavfi", "-i", "nullsrc=s=1024x512", "-vf",
           "geq=lum='128+60*sin(2*PI*X/W*3)+40*cos(2*PI*Y/H)':cb=128:cr=128", "-frames:v", "1", str(s / "pano.jpg"))
        ff("-f", "lavfi", "-i", "color=c=0x224488:s=1280x720", "-vf", "drawbox=x=100:y=100:w=500:h=300:color=yellow:t=fill",
           "-frames:v", "1", str(s / "overview.png"))
        ff("-f", "lavfi", "-i", "sine=f=440:d=2", "-metadata", "artist=Test", "-metadata", "title=Song", str(s / "song.mp3"))
        ff("-f", "lavfi", "-i", "anoisesrc=d=2:a=0.2", str(s / "potok.wav"))
        cls.src = s
        cls.proj = cls.tmp / "p"
        cls.log = Logger(None)
        write_json(cls.proj / "media_labels.json", {"labels": [{"match": "clip.mp4", "kind": "video_flat",
                                                                 "activity": "hiking"}]})
        cls.media = ingest(s, cls.proj, cls.log)
        cls.k = {Path(m["path"]).name: m for m in cls.media["media"]}

    @classmethod
    def tearDownClass(cls):
        rmtree_all(cls.tmp)

    def test_kinds(self):
        k = {n: m["kind"] for n, m in self.k.items()}
        self.assertEqual(k["export_a.mp4"], "map_animation")  # no name hint: content + missing audio decide
        self.assertEqual(k["clip.mp4"], "video_flat")
        self.assertEqual(k["pano.jpg"], "photo_360")
        self.assertEqual(k["overview.png"], "graphic")
        self.assertEqual(k["song.mp3"], "audio_music")
        self.assertEqual(k["potok.wav"], "audio_field")
        self.assertEqual(self.k["clip.mp4"]["kind_source"], "media_labels.json")
        self.assertEqual(self.k["clip.mp4"]["user_activity"], "hiking")
        self.assertNotIn("location", json.dumps(self.k["clip.mp4"].get("meta_tags", {})).replace('"present"', ""))

    def test_missing_kinds_reported(self):
        self.assertIn("video_360", self.media["missing_kinds"])

    def test_classification_is_cached(self):
        before = (self.proj / "analysis" / "cache" / "classify.json").stat().st_mtime_ns
        classify_media(json.loads(json.dumps(self.media)), self.proj)
        self.assertTrue((self.proj / "analysis" / "cache" / "classify.json").exists())
        self.assertGreaterEqual((self.proj / "analysis" / "cache" / "classify.json").stat().st_mtime_ns, before)

    def test_map_segments(self):
        r = analyze_map(self.src / "export_a.mp4", self.proj / "analysis" / "cache", "k1")
        seg = r["segments"]
        self.assertAlmostEqual(seg["static_intro_s"], 1.0, delta=0.5)
        self.assertAlmostEqual(seg["animated"][0], 1.0, delta=0.5)
        self.assertIsNotNone(seg["fade_out_from_s"])
        out = r["recommend"]["outro"]
        self.assertLessEqual(out["src_in"] + out["duration_s"], seg["fade_out_from_s"] + 0.01)  # ends before the fade


class TestContext(unittest.TestCase):
    def _media(self, days, per_day=3, hour_span=3):
        out = []
        for d in days:
            for i in range(per_day):
                out.append({"id": f"{d}_{i}", "kind": "video_360", "duration_s": 60,
                            "capture_time": f"2025-07-{d:02d}T{8 + i * hour_span // max(1, per_day - 1):02d}:00:00"})
        return {"media": out}

    def test_user_wins(self):
        r = infer_activity(self._media([1]), {"activity": "city"})
        self.assertEqual((r["activity"], r["confidence"]), ("city", "user"))

    def test_speed_decides(self):
        m = self._media([1], 3, 4)
        self.assertEqual(infer_activity(m, {"route": {"distance_km": 60}})["activity"], "cycling")
        self.assertIn(infer_activity(m, {"route": {"distance_km": 12, "ascent_m": 300}})["activity"], ("hiking", "mixed"))

    def test_visual_cues_and_multiday(self):
        m = self._media([1, 2, 3])
        ann = {"media": {x["id"]: {"cues": ["bicycle", "bike_bags"]} for x in m["media"]}}
        r = infer_activity(m, {}, ann)
        self.assertIn(r["activity"], ("bikepacking", "cycling", "mixed"))
        self.assertIn("bikepacking", r["mix"])

    def test_separate_trips_not_merged(self):
        r = infer_activity(self._media([1, 2, 20]), {"route": {"distance_km": 30}})
        self.assertEqual(r["facts"]["trips_in_source"], 2)
        self.assertEqual(r["facts"]["days"], 2)

    def test_no_evidence(self):
        r = infer_activity(self._media([1]), {})
        self.assertEqual((r["activity"], r["confidence"]), ("mixed", "none"))


class TestMissingMediaTypes(unittest.TestCase):
    @requires_ffmpeg
    def test_photos_only_trip(self):
        tmp = Path(tempfile.mkdtemp(prefix="studio_miss_"))
        try:
            s = tmp / "s"
            s.mkdir()
            for i in range(3):
                ff("-f", "lavfi", "-i", f"testsrc=s=800x600:n={i}", "-frames:v", "1", str(s / f"IMG_2025010{i + 1}_120000.jpg"))
            media = ingest(s, tmp / "p", Logger(None))
            self.assertIn("video_360", media["missing_kinds"])
            self.assertIn("map_animation", media["missing_kinds"])
            r = plan(activity_profile(infer_activity(media)["activity"]), 20, "9:16", n_available=3)
            self.assertTrue(r["notes"])
        finally:
            rmtree_all(tmp)


if __name__ == "__main__":
    unittest.main()
