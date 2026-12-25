"""Outdoor AI Studio 0.3.0 - Temporal Camera Intelligence.

Temporal annotations (interpolation, +-180 seam, gaps, uncertainty, backward compatibility), moving persons,
head / group / dominance checks, contextual foreground, transit through the body, per-aspect direction
(re-composition, follow, replacement, separate timeline), dramaturgy split (opening / climax / ending), the
field-test fixes - and the REAL problem shots of field tests T01 and T02 as regression cases
(tests/fixtures/field_tracks_v030.json, read from track sheets of the original footage)."""
from __future__ import annotations

import copy
import json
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
sys.path.insert(0, str(ROOT / "tests"))

from studio import fieldtest as ft  # noqa: E402
from studio.aspect import adapt_timeline, direct_aspect, shot_eval  # noqa: E402
from studio.build import build_timeline  # noqa: E402
from studio.camera import refine_target  # noqa: E402
from studio.common import read_json, write_json  # noqa: E402
from studio.profiles import activity_profile  # noqa: E402
from studio.review import review_timeline  # noqa: E402
from studio.scoring import story_strength  # noqa: E402
from studio.timeline import camera_at  # noqa: E402
from studio.tracks import (compose_static, foreground_issues, from_static, media_tracks, merge_tracks,  # noqa: E402
                           plan_follow, temporal_issues, track_at, validate_track)
from test_generalization import _fake_project, v360  # noqa: E402

FIX = json.loads((ROOT / "tests" / "fixtures" / "field_tracks_v030.json").read_text(encoding="utf-8"))
CAM = activity_profile("alpine")["camera"]
CAM_BIKE = activity_profile("bikepacking")["camera"]
W169, W916 = (1920, 1080), (1080, 1920)


def codes(issues):
    return {i["code"] for i in issues}


def person(keys, **kw):
    return {"id": "p", "role": "subject", "kind": "person", "keys": keys, **kw}


def clip(src, dur, kfs, vc="person_front", mid="m"):
    return {"id": "c", "kind": "360", "media_id": mid, "source_in_s": src, "source_out_s": src + dur,
            "view_class": vc, "camera_keyframes": kfs}


def st(yaw, pitch=0, hfov=90):
    return [{"t_s": 0, "yaw": yaw, "pitch": pitch, "roll": 0, "hfov": hfov}]


# ---------------------------------------------------------------- data model & interpolation

class TestTrackInterpolation(unittest.TestCase):
    def test_linear_in_source_time(self):
        tr = person([{"t": 10, "yaw": 0, "pitch": 0, "half_w": 10, "half_h": 20},
                     {"t": 14, "yaw": 40, "pitch": 8, "half_w": 14, "half_h": 24}])
        r = track_at(tr, 12)
        self.assertAlmostEqual(r["yaw"], 20)
        self.assertAlmostEqual(r["pitch"], 4)
        self.assertAlmostEqual(r["half_w"], 12)
        self.assertTrue(r["interpolated"])
        self.assertAlmostEqual(track_at(tr, 10)["yaw"], 0)

    def test_seam_crossing_short_way(self):
        tr = person([{"t": 0, "yaw": 170, "pitch": 0}, {"t": 4, "yaw": -170, "pitch": 0}])
        self.assertAlmostEqual(abs(track_at(tr, 2)["yaw"]), 180, places=5)
        self.assertAlmostEqual(track_at(tr, 1)["yaw"], 175)
        self.assertAlmostEqual(track_at(tr, 3)["yaw"], -175)

    def test_long_gap_is_unknown_not_interpolated(self):
        tr = person([{"t": 0, "yaw": 0}, {"t": 20, "yaw": 90}], max_gap_s=8)
        self.assertIsNone(track_at(tr, 10))
        tr2 = person([{"t": 0, "yaw": 0}, {"t": 6, "yaw": 60}], max_gap_s=8)
        self.assertIsNotNone(track_at(tr2, 3))

    def test_outside_keys_and_uncertainty(self):
        tr = person([{"t": 5, "yaw": 0}, {"t": 7, "yaw": 10}], extrapolate_s=1.0)
        self.assertIsNone(track_at(tr, 3.5))
        self.assertTrue(track_at(tr, 4.5)["uncertain"])
        self.assertFalse(track_at(tr, 6)["uncertain"])
        low = person([{"t": 0, "yaw": 0, "conf": "low"}, {"t": 2, "yaw": 5}])
        self.assertTrue(track_at(low, 1)["uncertain"])

    def test_static_track_and_old_format(self):
        occ = {"what": "brašna", "yaw": [150, -150], "pitch": [-90, -20]}
        t = from_static(occ, "occluder")
        self.assertAlmostEqual(abs(t["keys"][0]["yaw"]), 180)
        self.assertAlmostEqual(t["keys"][0]["half_w"], 30)
        r = track_at(t, 123.0)
        self.assertIsNotNone(r)
        # explicit tracks only (static 0.2.x annotations keep their 0.2.x checks)
        self.assertEqual(media_tracks({"occluders": [occ]}, include_static=False), [])
        self.assertEqual(len(media_tracks({"occluders": [occ]})), 1)

    def test_boxes_region(self):
        fg = {"id": "snow", "role": "foreground", "value": "neutral",
              "keys": [{"boxes": [{"yaw": 0, "pitch": -30, "half_w": 20, "half_h": 20},
                                  {"yaw": 60, "pitch": -50, "half_w": 20, "half_h": 10}]}]}
        r = track_at(fg, 0)
        from studio.tracks import in_region
        self.assertTrue(in_region(5, -30, r))
        self.assertTrue(in_region(65, -55, r))
        self.assertFalse(in_region(60, -30, r))

    def test_validate_and_merge(self):
        bad = {"id": "x", "role": "hero", "keys": [{"t": 2, "yaw": 0}, {"t": 1, "yaw": 0}]}
        errs = validate_track(bad)
        self.assertTrue(any("role" in e for e in errs))
        self.assertIn("tracks.v.role", [e.id for e in errs])  # P4.1: by message id
        self.assertIn("tracks.v.unsorted", [e.id for e in errs])  # keys not sorted by t
        self.assertTrue(validate_track({"id": "f", "role": "foreground", "keys": [{"yaw": 0}]}))  # value missing
        ann, errs = merge_tracks({"media": {"m": {"occluders": [{"yaw": [0, 10]}]}}},
                                 {"m": {"tracks": [person([{"t": 0, "yaw": 0}])]}}, {"m@0.0": {"track": "p"}})
        self.assertEqual(errs, [])
        self.assertEqual(ann["media"]["m"]["occluders"], [{"yaw": [0, 10]}])  # static data untouched
        self.assertEqual(ann["clips"]["m@0.0"]["track"], "p")


# ---------------------------------------------------------------- checks over the whole shot

class TestMovingSubject(unittest.TestCase):
    def test_static_camera_person_walks_out(self):
        tr = person([{"t": 0, "yaw": 0, "pitch": -10, "half_w": 8, "half_h": 25},
                     {"t": 4, "yaw": 45, "pitch": -10, "half_w": 8, "half_h": 25}])
        iss, met = temporal_issues(clip(0, 4, st(0, 0, 70)), 4, [tr], *W169)
        self.assertTrue(codes(iss) & {"subject_leaves_frame", "subject_cut_by_edge"})
        # the end-of-shot still alone would have missed the drift if the person came back - check the middle
        tr2 = person([{"t": 0, "yaw": 0, "pitch": -10, "half_w": 8, "half_h": 25},
                      {"t": 2, "yaw": 36, "pitch": -10, "half_w": 8, "half_h": 25},
                      {"t": 4, "yaw": 0, "pitch": -10, "half_w": 8, "half_h": 25}])
        iss2, _ = temporal_issues(clip(0, 4, st(0, 0, 70)), 4, [tr2], *W169)
        self.assertTrue(codes(iss2) & {"subject_leaves_frame", "subject_cut_by_edge", "subject_drifts_to_edge"})

    def test_subject_across_seam_stays_centred(self):
        tr = person([{"t": 0, "yaw": 172, "pitch": -5, "half_w": 8, "half_h": 20},
                     {"t": 4, "yaw": -172, "pitch": -5, "half_w": 8, "half_h": 20}])
        iss, met = temporal_issues(clip(0, 4, st(180, 0, 90)), 4, [tr], *W169)
        self.assertFalse(codes(iss) & {"subject_leaves_frame", "subject_cut_by_edge", "subject_drifts_to_edge"})
        self.assertLess(met["subject"]["max_outer_u"], 0.5)

    def test_unknown_position_reported(self):
        tr = person([{"t": 0, "yaw": 0}, {"t": 30, "yaw": 10}], max_gap_s=8)
        iss, met = temporal_issues(clip(10, 4, st(0)), 4, [tr], *W169)
        self.assertIn("subject_unknown", codes(iss))
        self.assertEqual(met["subject"]["unknown_share"], 1.0)

    def test_head_cut_and_dominance(self):
        close = person([{"yaw": 0, "pitch": -5, "half_w": 15, "half_h": 44}])
        iss, _ = temporal_issues(clip(0, 3, st(0, 0, 90), "person_rear"), 3, [close], *W169)
        self.assertIn("head_cut", codes(iss))
        iss_up, _ = temporal_issues(clip(0, 3, st(0, 14, 110), "person_rear"), 3, [close], *W169)
        self.assertNotIn("head_cut", codes(iss_up))
        big = person([{"yaw": 0, "pitch": 0, "half_w": 30, "half_h": 40}])
        iss3, _ = temporal_issues(clip(0, 3, st(0, 0, 70), "person_rear"), 3, [big], *W169)
        self.assertIn("subject_dominates", codes(iss3))

    def test_group_fits_169_not_916(self):
        g = {"id": "g", "role": "subject", "kind": "group",
             "keys": [{"yaw": 0, "pitch": -15, "half_w": 30, "half_h": 25}]}
        c = clip(0, 3, st(0, 0, 100), "group")
        self.assertNotIn("group_does_not_fit", codes(temporal_issues(c, 3, [g], *W169)[0]))
        c9 = clip(0, 3, st(0, 0, 62), "group")
        self.assertIn("group_does_not_fit", codes(temporal_issues(c9, 3, [g], *W916)[0]))
        fix = compose_static(g, 0, 3, st(0, 0, 62)[0], *W916, (65, 95))
        self.assertIsNotNone(fix)
        self.assertGreater(fix["hfov"], 62)
        c9b = clip(0, 3, st(fix["yaw"], fix["pitch"], fix["hfov"]), "group")
        self.assertNotIn("group_does_not_fit", codes(temporal_issues(c9b, 3, [g], *W916)[0]))

    def test_transit_through_body(self):
        body = {"id": "arm", "role": "occluder", "is_subject_body": True,
                "keys": [{"yaw": -60, "pitch": -10, "half_w": 25, "half_h": 25}]}
        turn = [{"t_s": 0, "yaw": -120, "pitch": 10, "hfov": 100}, {"t_s": 0.6, "yaw": -120, "pitch": 10, "hfov": 100},
                {"t_s": 6, "yaw": 20, "pitch": 2, "hfov": 100, "ease": "smoother"}]
        c = clip(0, 7.5, turn, "landscape")
        self.assertIn("transit_through_body", codes(temporal_issues(c, 7.5, [body], *W169)[0]))
        static = clip(0, 4, st(-60, -10, 100), "person_front")  # resting ON the person: body is the subject
        self.assertNotIn("transit_through_body", codes(temporal_issues(static, 4, [body], *W169)[0]))

    def test_arc_pitch_interpolation(self):
        k = [{"t_s": 0, "yaw": 0, "pitch": 0, "hfov": 90}, {"t_s": 4, "yaw": 90, "pitch": 0, "hfov": 90, "arc_pitch": 20,
                                                            "ease": "linear"}]
        self.assertAlmostEqual(camera_at(k, 2)["pitch"], 20, places=4)
        self.assertAlmostEqual(camera_at(k, 0)["pitch"], 0)
        self.assertAlmostEqual(camera_at(k, 4)["pitch"], 0, places=6)
        k2 = copy.deepcopy(k)
        del k2[1]["arc_pitch"]
        self.assertAlmostEqual(camera_at(k2, 2)["pitch"], 0)  # old timelines unchanged


class TestFollowAndCompose(unittest.TestCase):
    def test_static_preferred_when_possible(self):
        tr = person([{"t": 0, "yaw": 10, "pitch": -10, "half_w": 8, "half_h": 22},
                     {"t": 4, "yaw": 16, "pitch": -10, "half_w": 8, "half_h": 22}])
        r = plan_follow(tr, 0, 4, {"yaw": 13, "pitch": 0, "hfov": 90}, *W169, CAM)
        self.assertEqual(r["mode"], "static")
        self.assertEqual(len(r["keyframes"]), 1)

    def test_gentle_follow_is_calm(self):
        tr = person([{"t": 0, "yaw": -30, "pitch": -10, "half_w": 8, "half_h": 22},
                     {"t": 8, "yaw": 30, "pitch": -10, "half_w": 8, "half_h": 22}])
        r = plan_follow(tr, 0, 8, {"yaw": -30, "pitch": 0, "hfov": 70}, *W169, CAM)
        self.assertEqual(r["mode"], "follow")
        self.assertLessEqual(r["motion"]["peak_speed_fw"], CAM["drift_speed_fw"] * 1.5)
        self.assertFalse(r["motion"]["stop_and_go"])
        self.assertLessEqual(len(r["keyframes"]), 8)

    def test_nervous_follow_rejected(self):
        # person zig-zags fast (pole swing / camera wobble) -> never a nervous camera
        keys = [{"t": i * 0.5, "yaw": (25 if i % 2 else -25), "pitch": -10} for i in range(9)]
        r = plan_follow(person(keys), 0, 4, {"yaw": 0, "pitch": 0, "hfov": 60}, *W169, CAM, smooth_s=0.25)
        self.assertIn(r["mode"], ("rejected", "static"))
        if r["mode"] == "rejected":
            self.assertIsNone(r["keyframes"])

    def test_unknown_track_no_follow(self):
        r = plan_follow(person([{"t": 0, "yaw": 0}, {"t": 30, "yaw": 0}], max_gap_s=5), 5, 4,
                        {"yaw": 0, "pitch": 0, "hfov": 80}, *W169, CAM)
        self.assertEqual(r["mode"], "unknown")


class TestForeground(unittest.TestCase):
    def road(self, value):
        return {"id": "road", "role": "foreground", "surface": "asphalt", "value": value,
                "keys": [{"yaw": 0, "pitch": -35, "half_w": 80, "half_h": 30}]}

    def test_contextual_not_surface_ban(self):
        c = clip(0, 4, st(0, -2, 95), "landscape")
        self.assertIn("foreground_dominant", codes(foreground_issues(c, 4, [self.road("neutral")], *W169)[0]))
        self.assertNotIn("foreground_dominant", codes(foreground_issues(c, 4, [self.road("depth")], *W169)[0]))
        up = clip(0, 4, st(0, 9, 95), "landscape")
        self.assertNotIn("foreground_dominant", codes(foreground_issues(up, 4, [self.road("neutral")], *W169)[0]))

    def test_clutter_is_p2(self):
        c = clip(0, 4, st(0, -2, 95), "landscape")
        iss, _ = foreground_issues(c, 4, [self.road("clutter")], *W169)
        self.assertEqual(iss[0]["severity"], "P2")


# ---------------------------------------------------------------- real field-test cases

def _real(test: str, mid: str) -> list[dict]:
    return media_tracks(FIX[test][mid], include_static=False)


T02 = {  # timeline_v3 (16:9) and timeline_9x16_v2 (9:16) of field test T02, problem shots
    "s02": ("VID_20250105_083650_00_541", 12.5, 3.0, "person_rear", st(-85, 3, 100), st(-80.75, 3, 62)),
    "s05": ("VID_20250105_110253_00_550", 4.0, 3.0, "person_front", st(-140, 5, 100), st(-146, 5, 65)),
    "s06": ("VID_20250105_110623_00_553", 5.0, 3.0, "person_front", st(-120, 5, 100), st(-124.25, 5, 65)),
    "s07": ("VID_20250105_121501_00_561", 3.5, 4.5, "landscape",
            [{"t_s": 0, "yaw": 36, "pitch": 0, "hfov": 100}, {"t_s": 4.45, "yaw": 44, "pitch": 1, "hfov": 98, "ease": "smoother"}],
            [{"t_s": 0, "yaw": 50, "pitch": 1, "hfov": 62}, {"t_s": 4.45, "yaw": 58, "pitch": 1.5, "hfov": 60.76, "ease": "smoother"}]),
    "s10": ("VID_20250105_122808_00_564", 16.5, 4.5, "person_rear", st(35, 5, 100), st(32.45, 5, 62)),
}
T02_ANN = {"s05": {"track": "group"}}


class TestFieldT02(unittest.TestCase):
    """User's independent review of T02: 5-8 s / 17-20 s drift to the edge, 14-17 s group does not fit 9:16,
    20-24 s snow field dominates, 31-36 s head leaves the frame. 0.2.2 review reported none of them."""

    def run_case(self, cid, aspect):
        mid, src, dur, vc, k169, k916 = T02[cid]
        c = clip(src, dur, k169 if aspect == "16:9" else k916, vc, mid)
        return temporal_issues(c, dur, _real("T02", mid), *(W169 if aspect == "16:9" else W916), T02_ANN.get(cid, {}))

    def test_169_findings(self):
        self.assertIn("head_cut", codes(self.run_case("s10", "16:9")[0]))
        self.assertIn("foreground_dominant", codes(self.run_case("s07", "16:9")[0]))
        self.assertIn("subject_drifts_to_edge", codes(self.run_case("s06", "16:9")[0]))
        self.assertFalse(codes(self.run_case("s05", "16:9")[0]))  # the group fits the horizontal frame

    def test_916_findings(self):
        self.assertIn("subject_cut_by_edge", codes(self.run_case("s02", "9:16")[0]))
        self.assertIn("group_does_not_fit", codes(self.run_case("s05", "9:16")[0]))
        self.assertIn("subject_cut_by_edge", codes(self.run_case("s06", "9:16")[0]))
        self.assertIn("foreground_dominant", codes(self.run_case("s07", "9:16")[0]))

    def test_director_fixes_916(self):
        for cid in ("s02", "s05", "s06"):
            mid, src, dur, vc, _, k916 = T02[cid]
            c = dict(clip(src, dur, k916, vc, mid), id=cid)
            before = shot_eval(c, "9:16", _real("T02", mid), T02_ANN.get(cid, {}), CAM)
            self.assertTrue(before["p2"], cid)
            from studio.aspect import _try_subject
            r = _try_subject(c, "9:16", _real("T02", mid), T02_ANN.get(cid, {}), CAM, before, None)
            self.assertIsNotNone(r, cid)
            self.assertEqual(r[2]["bad"], [], cid)

    def test_director_fixes_head_169(self):
        mid, src, dur, vc, k169, _ = T02["s10"]
        c = dict(clip(src, dur, k169, vc, mid), id="s10")
        from studio.aspect import _try_subject
        ev0 = shot_eval(c, "16:9", _real("T02", mid), {}, CAM)
        r = _try_subject(c, "16:9", _real("T02", mid), {}, CAM, ev0, None)
        self.assertNotIn("head_cut", r[2]["bad"])
        self.assertLessEqual(abs(r[1]["camera_keyframes"][0]["yaw"] - 35), 10)  # the editor's framing kept


class TestFieldT01(unittest.TestCase):
    """T01 review: 16-20 s body / hand / bag during the turn rider -> valley; 6-10 s and 34-38 s road surface."""

    def test_transit_and_reroute(self):
        mid = "VID_20250131_094746_00_864"
        kfs = [{"t_s": 0, "yaw": -125.0, "pitch": 39.0, "roll": 0.0, "hfov": 120.0},
               {"t_s": 0.6, "yaw": -125.0, "pitch": 39.0, "roll": 0.0, "hfov": 120.0},
               {"t_s": 6.0, "yaw": 20.0, "pitch": 2.0, "roll": 0.0, "hfov": 100.0, "ease": "smoother"}]
        c = dict(clip(7.5, 7.6, kfs, "person_front", mid), id="s06")
        iss, met = temporal_issues(c, 7.6, _real("T01", mid), *W169)
        self.assertIn("transit_through_body", codes(iss))
        self.assertNotIn("subject_leaves_frame", codes(iss))  # leaving the rider is the point of the turn
        from studio.aspect import _fix_transit
        ev0 = shot_eval(c, "16:9", _real("T01", mid), {}, CAM_BIKE)
        fx = _fix_transit(c, "16:9", _real("T01", mid), {}, CAM_BIKE, ev0)
        self.assertIsNotNone(fx)
        self.assertNotIn("transit_through_body", fx["eval"]["bad"])
        self.assertNotIn("stop_and_go", fx["eval"]["bad"])
        self.assertEqual(fx["clip"]["camera_keyframes"][-1]["yaw"], 20.0)  # start and target kept

    def test_road_foreground(self):
        road = clip(44.0, 2.83, st(0, 0, 95), "route", "VID_20250131_091141_00_862")
        self.assertIn("foreground_dominant", codes(foreground_issues(road, 2.83, _real("T01", road["media_id"]), *W169)[0]))
        view = clip(11.0, 4.77, [{"t_s": 0, "yaw": -52, "pitch": 5, "hfov": 96},
                                 {"t_s": 4.71, "yaw": -47, "pitch": 6, "hfov": 90, "ease": "smoother"}],
                    "landscape", "VID_20250131_122706_00_868")
        self.assertIn("foreground_dominant", codes(foreground_issues(view, 4.77, _real("T01", view["media_id"]), *W169)[0]))


# ---------------------------------------------------------------- review integration & compatibility

class TestReviewIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="studio_v030_"))

    def tearDown(self):
        rmtree_all(self.tmp)

    def test_static_annotations_unchanged(self):
        media = [{"id": "v1", "type": "video", "kind": "video_360", "duration_s": 100}]
        clips = [v360("a", "v1", 0, 4, "landscape", [{"t_s": 0, "yaw": 0, "pitch": -8, "hfov": 95}]),
                 v360("b", "v1", 10, 4, "person_front", [{"t_s": 0, "yaw": 170, "pitch": 30, "hfov": 115}])]
        ann = {"media": {"v1": {"occluders": [{"yaw": [150, -150], "pitch": [-90, 20], "is_subject_body": True}]}},
               "clips": {"v1@10.0": {"subject": {"yaw": 175, "pitch": 25, "kind": "person"}}}}
        r = review_timeline(_fake_project(self.tmp, clips, media, ann), write=False)
        new = {"head_cut", "subject_drifts_to_edge", "subject_cut_by_edge", "foreground_dominant",
               "foreground_unverified", "transit_through_body", "group_does_not_fit", "subject_dominates"}
        self.assertFalse(codes(r["issues"]) & new)
        self.assertEqual(r["temporal"], {})

    def test_tracks_used_in_review(self):
        media = [{"id": "v1", "type": "video", "kind": "video_360", "duration_s": 100}]
        clips = [v360("a", "v1", 0, 4, "person_rear", [{"t_s": 0, "yaw": 0, "pitch": 0, "hfov": 90}])]
        ann = {"media": {"v1": {"tracks": [person([{"yaw": 0, "pitch": -5, "half_w": 15, "half_h": 44}])]}}}
        r = review_timeline(_fake_project(self.tmp, clips, media, ann), write=False)
        self.assertIn("head_cut", codes(r["issues"]))
        self.assertIn("a", r["temporal"])

    def test_adapt_aspect_subject_without_yaw(self):
        """T02 bug: a media subject described only in words crashed adapt-aspect with KeyError 'yaw'."""
        media = {"source_dir": ".", "media": [{"id": "v1", "kind": "video_360", "duration_s": 60}]}
        tl = {"schema_version": "0.1", "fps": 30, "width": 1920, "height": 1080, "duration_s": 3, "audio_tracks": [],
              "clips": [dict(v360("a", "v1", 0, 3, "person_front", [{"t_s": 0, "yaw": 10, "pitch": 5, "hfov": 100}]),
                             timeline_start_s=0)]}
        ann = {"media": {"v1": {"subjects": [{"name": "turista", "what": "oranžový šátek"}]}}}
        out = adapt_timeline(tl, "9:16", media, ann)
        self.assertEqual(out["clips"][0]["camera_keyframes"][0]["yaw"], 10)
        from _support import msg_ids  # P4.1: the note by id (subject without a position)
        self.assertIn("aspect.note.subject_no_position", msg_ids(out["notes"]))

    def test_refine_target_with_ease_key(self):
        v = {"yaw": 0, "pitch": 0, "hfov": 60, "ease": "smoother", "t_s": 4}
        r = refine_target(v, [{"yaw": [-40, -10], "pitch": [-90, 90]}], 9, 16, max_yaw_shift=10)
        self.assertIn("yaw", r["view"])  # 0.2.x crashed: round() of the 'ease' string


class TestDirectAspect(unittest.TestCase):
    def base(self, kfs, vc="person_front", mid="v1", src=0.0, d=3.0):
        return {"schema_version": "0.1", "fps": 30, "width": 1920, "height": 1080, "duration_s": d, "audio_tracks": [],
                "notes": [], "clips": [dict(v360("a", mid, src, d, vc, kfs), timeline_start_s=0)]}

    def test_keep_when_good(self):
        media = {"source_dir": ".", "media": [{"id": "v1", "kind": "video_360", "duration_s": 60}]}
        tr = person([{"yaw": 0, "pitch": -10, "half_w": 8, "half_h": 22}])
        out, dec = direct_aspect(self.base(st(0, 5, 100)), "9:16", media, {"media": {"v1": {"tracks": [tr]}}}, CAM)
        self.assertEqual(dec[0]["action"], "keep")

    def test_replace_from_alternatives(self):
        media = {"source_dir": ".", "media": [{"id": "v1", "kind": "video_360", "duration_s": 60},
                                              {"id": "v2", "kind": "video_360", "duration_s": 60}]}
        fg = {"id": "junk", "role": "foreground", "value": "clutter", "keys": [{"yaw": 0, "pitch": -20, "half_w": 179, "half_h": 70}]}
        ann = {"media": {"v1": {"tracks": [fg]}}}
        alt = {"id": "x", "kind": "360", "media_id": "v2", "source_in_s": 5.0, "view_class": "landscape",
               "camera_keyframes": st(30, 3, 95)}
        out, dec = direct_aspect(self.base(st(0, -5, 95), "landscape"), "9:16", media, ann, CAM, [alt])
        self.assertEqual(dec[0]["action"], "replace")
        c = out["clips"][0]
        self.assertEqual((c["media_id"], c["source_in_s"], c["source_out_s"]), ("v2", 5.0, 8.0))
        self.assertEqual(c["id"], "a")

    def test_separate_timeline_per_aspect(self):
        tmp = Path(tempfile.mkdtemp(prefix="studio_asp_"))
        try:
            sp = {"fps": 30, "bpm": 120, "shots": [
                {"id": "s1", "kind": "360", "media_id": "v1", "src_in": 0, "beats": 6, "view_class": "landscape", "keyframes": st(0)},
                {"id": "s2", "kind": "360", "media_id": "v1", "src_in": 10, "beats": 6, "view_class": "group", "keyframes": st(40)},
                {"id": "s3", "kind": "360", "media_id": "v1", "src_in": 20, "beats": 4, "view_class": "landscape", "keyframes": st(80)}],
                "aspects": {"9:16": {"override": {"s1": {"beats": 8}}, "replace": {"s2": {"kind": "360", "media_id": "v1", "src_in": 30,
                                                                                    "beats": 4, "view_class": "person_front", "keyframes": st(90)}},
                                     "skip": ["s3"]}}}
            write_json(tmp / "shots.json", sp)
            main = build_timeline(tmp, tmp / "shots.json")
            self.assertEqual(Path(main["_written"]).name, "timeline.json")
            v = build_timeline(tmp, tmp / "shots.json", aspect="9:16")
            self.assertEqual(Path(v["_written"]).name, "timeline_9x16.json")
            self.assertEqual((v["width"], v["height"]), (1080, 1920))
            self.assertEqual([c["id"] for c in v["clips"]], ["s1", "s2"])
            self.assertAlmostEqual(v["duration_s"], 6.0)
            self.assertEqual(v["clips"][1]["source_in_s"], 30)
            v2 = build_timeline(tmp, tmp / "shots.json", aspect="9:16")
            self.assertEqual(Path(v2["_written"]).name, "timeline_9x16_v2.json")  # never overwrites
            self.assertEqual(len(read_json(tmp / "timeline.json")["clips"]), 3)  # the main cut is untouched
        finally:
            rmtree_all(tmp)


# ---------------------------------------------------------------- dramaturgy

class TestDramaturgy(unittest.TestCase):
    def film(self, scores, durs=None):
        clips = [{"id": f"c{i}", "view_class": "landscape"} for i in range(len(scores))]
        return clips, {f"c{i}": s for i, s in enumerate(scores)}, {f"c{i}": (durs or [4] * len(scores))[i] for i in range(len(scores))}

    def test_calm_ending_with_climax_mid_film_ok(self):
        clips, sc, du = self.film([92, 80, 84, 97, 82, 86])  # peak in the middle, calm but decent ending
        r = story_strength(clips, sc, du, {}, 24)
        self.assertFalse(codes(r["issues"]))
        self.assertEqual(r["climax"], "c3")
        self.assertAlmostEqual(r["climax_position"], 0.5)

    def test_closing_is_not_required_to_be_climax(self):
        """T01 / T02: the closing shot was below Q75 and 0.2.x reported weak_climax / short_climax (P2/P3)."""
        clips, sc, du = self.film([90, 95, 87.5, 83.5, 88.5, 87.5, 90, 80, 90])
        r = story_strength(clips, sc, du, {}, 36)
        self.assertFalse(codes(r["issues"]) & {"weak_climax", "short_climax", "weak_ending"})

    def test_weak_and_short_ending(self):
        clips, sc, du = self.film([92, 88, 95, 86, 70], [4, 4, 4, 4, 2])
        got = codes(story_strength(clips, sc, du, {}, 18)["issues"])
        self.assertIn("weak_ending", got)
        self.assertIn("short_ending", got)
        clips[-1]["ending"] = "calm"
        r = story_strength(clips, sc, du, {}, 18)
        self.assertEqual(next(i for i in r["issues"] if i["code"] == "weak_ending")["severity"], "P3")

    def test_no_distinct_climax_and_marked(self):
        clips, sc, du = self.film([85, 84, 85, 84, 85, 84])
        self.assertIn("no_distinct_climax", codes(story_strength(clips, sc, du, {}, 24)["issues"]))
        clips[2]["climax"] = True
        r = story_strength(clips, sc, du, {}, 24)
        self.assertNotIn("no_distinct_climax", codes(r["issues"]))
        self.assertEqual(r["climax"], "c2")


# ---------------------------------------------------------------- field-test fixes

class TestFieldTestOutputs(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="studio_ft3_"))
        ft.start(self.tmp, "src", 40, "16:9")

    def tearDown(self):
        rmtree_all(self.tmp)

    def test_outputs_and_ratings(self):
        ft.add_output(self.tmp, "16x9", "16:9", "timeline.json", "output/final.mp4")
        ft.add_output(self.tmp, "9x16", "9:16", "timeline_9x16.json", "output/final_9x16.mp4")
        r = ft.rate(self.tmp, "user", "ze snímků", "9x16", 3.7, True, composition=3, camera=3)
        self.assertEqual(r["overall"], 3.7)
        self.assertEqual(r["kind"], "independent_after_completion")
        with self.assertRaises(ValueError):
            ft.rate(self.tmp, "user", "", "1x1", 4)
        (self.tmp / "qa").mkdir()
        write_json(self.tmp / "qa" / "qa_final_9x16.json", {"status_technical": "TECH PASS", "checks": []})
        m = ft.metrics(self.tmp, run_review=False)
        self.assertEqual(m["outputs"]["9x16"]["qa"]["status"], "TECH PASS")
        self.assertEqual(m["outputs"]["16x9"]["qa"]["status"], "neprovedeno")
        rep = ft.report(self.tmp, run_review=False).read_text(encoding="utf-8")
        from _support import tr  # P4.1: the report is in the CLI language
        self.assertIn(tr("fieldtest.rep.h_outputs"), rep)
        self.assertIn(tr("fieldtest.rating_overall", v=3.7), rep)
        self.assertIn("| 16x9 |", rep)
        self.assertIn(tr("fieldtest.qa_not_run"), rep)  # the machine status "neprovedeno" shown in the report language
        self.assertEqual(ft.load(self.tmp)["interventions"], [])  # a rating is never an intervention


def _ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


class TestCliFixes(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="studio_cli3_"))

    def tearDown(self):
        rmtree_all(self.tmp)

    @requires_ffmpeg
    def test_qa_picks_video_matching_timeline(self):
        from studio.cli import pick_qa_video
        out = self.tmp / "output"
        out.mkdir()
        write_json(self.tmp / "project.json", {"output_dir": str(out)})
        write_json(self.tmp / "timeline.json", {"width": 64, "height": 36, "clips": []})
        write_json(self.tmp / "timeline_9x16.json", {"width": 36, "height": 64, "clips": []})
        _ffmpeg("-f", "lavfi", "-i", "color=c=gray:s=64x36:d=0.2", str(out / "final.mp4"))
        import time
        time.sleep(0.05)
        _ffmpeg("-f", "lavfi", "-i", "color=c=gray:s=36x64:d=0.2", str(out / "final_9x16.mp4"))  # newest
        v, _ = pick_qa_video(self.tmp, "final", None)
        self.assertEqual(v.name, "final.mp4")
        v2, _ = pick_qa_video(self.tmp, "final", self.tmp / "timeline_9x16.json")
        self.assertEqual(v2.name, "final_9x16.mp4")

    def test_validate_alternative_timeline(self):
        write_json(self.tmp / "media.json", {"source_dir": str(self.tmp), "media": []})
        write_json(self.tmp / "timeline_9x16.json", {"schema_version": "0.1", "fps": 30, "width": 1080, "height": 1920,
                                                     "duration_s": 0, "clips": [], "audio_tracks": []})
        r = subprocess.run([sys.executable, str(ROOT / "run_studio.py"), "validate", str(self.tmp), "--timeline",
                            "timeline_9x16.json"], capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertIn("timeline_9x16.json", r.stdout)
        self.assertNotIn("unrecognized arguments", r.stderr)

    @requires_ffmpeg
    def test_track_sheet(self):
        from studio.frames import track_sheet
        src = self.tmp / "eq.mp4"
        _ffmpeg("-f", "lavfi", "-i", "testsrc=s=512x256:d=2:r=10", str(src))
        out = self.tmp / "sheet.jpg"
        r = track_sheet(src, [0.5, 1.5], out, (150, -150), (-30, 30), 15, 300)
        self.assertTrue(out.exists())
        self.assertEqual(r["yaw_range"], [150, 210])  # across the seam
        r2 = track_sheet(src, [0.5], out, (-90, 90), (-30, 30), 30, 300)
        self.assertTrue(Path(r2["out"]).name.endswith("_v2.jpg"))  # never overwrites


if __name__ == "__main__":
    unittest.main()
