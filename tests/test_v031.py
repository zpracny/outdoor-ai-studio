"""Outdoor AI Studio 0.3.1 - souhrnná aktualizace po terénních testech T01-T03 (schváleno uživatelem 2026-12-23).

A sekvenční monotónnost podle vizuální formule (look) skutečného výřezu v cílovém poměru stran,
B průzkum perspektiv 360 (směr jízdy / neutrální reference, stills --ring, bez kvót),
C doložená vizuální kontrola (arch z renderu -> posouzení -> opravy -> kontrola finálu), seznam husté kontroly,
D limity jako upozornění (near_limit) a vědomé přijetí nálezů (accepted, verdikty),
E opravy: relativní cesty, brašny != bikepacking, COMMAND_SKILL, diagnostika track-sheet.

Reálné případy: tests/fixtures/looks_v031.json = formule finálních výřezů T01-T03 zapsané po prohlédnutí snímků."""
from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _support import requires_ffmpeg, rmtree_all  # noqa: E402  (P2: test categories, see tests/_support.py)
sys.path.insert(0, str(ROOT / "tests"))

from studio import fieldtest as ft  # noqa: E402
from studio import visual  # noqa: E402
from studio.build import apply_aspect_overrides, build_timeline  # noqa: E402
from studio.cli import ring_reference  # noqa: E402
from studio.common import read_json, write_json  # noqa: E402
from studio.context import infer_activity  # noqa: E402
from studio.frames import dense_sheet, read_sidecar, track_sheet  # noqa: E402
from studio.pacing import near_limits  # noqa: E402
from studio.profiles import activity_profile  # noqa: E402
from studio.review import _occluder_near_edge, format_review, review_timeline  # noqa: E402
from studio.scoring import GENERIC_MOTIFS, motif_near_limit  # noqa: E402
from studio.variety import (look_for, look_similarity, perspective, reference_of, ring_rows,  # noqa: E402
                            sequence_monotony, validate_look, view_direction, window_s)
from test_generalization import _fake_project, v360  # noqa: E402

FX = json.loads((ROOT / "tests" / "fixtures" / "looks_v031.json").read_text(encoding="utf-8"))
PROF = activity_profile("cycling")


def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def L(d, fg, main, depth, **kw):
    return {"dir": d, "fg": fg, "main": main, "depth": depth, **kw}


def film(key, aspect=None):
    """Fixture film -> clips, durations, normalised looks, clip annotations."""
    f = FX["films"][key]
    asp = aspect or f["aspect"]
    clips = [dict(c) for c in f["clips"]]
    dur = {c["id"]: c["duration_s"] for c in clips}
    ann = {c["id"]: {"motifs": c["motifs"], **({"looks": {f["aspect"]: c["look"]}} if "look" in c else {})}
           for c in clips}
    looks = {c["id"]: look_for(c, ann[c["id"]], None, asp, f["aspect"]) for c in clips}
    return clips, dur, looks, ann, f["film_s"]


def seq(key):
    clips, dur, looks, ann, fs = film(key)
    return sequence_monotony(clips, dur, looks, PROF, fs, ann, GENERIC_MOTIFS)


def flat_clips(spec):
    """[(id, dur, look, motifs)] -> consecutive non-360 'flat' video clips (no keyframes needed)."""
    out, t = [], 0.0
    for cid, d, lk, mo in spec:
        out.append({"id": cid, "kind": "flat", "media_id": "v", "view_class": "landscape", "timeline_start_s": t,
                    "duration_s": d, "_look": lk, "_motifs": mo})
        t += d
    dur = {c["id"]: c["duration_s"] for c in out}
    ann = {c["id"]: {"look": c["_look"], "motifs": c["_motifs"]} if c["_look"] else {"motifs": c["_motifs"]}
           for c in out}
    looks = {c["id"]: look_for(c, ann[c["id"]], None, "16:9", "16:9") for c in out}
    return out, dur, looks, ann, t


# ================================================================ A - sequential monotony

class TestSequenceMonotonyReal(unittest.TestCase):
    """Skutečné finály: T03 (rozmanitost uživatele 3,5) vs. T01 (4,5) a T02 (4,0)."""

    def test_A1_T03_middle_is_monotonous(self):
        iss, info = seq("T03_16x9")
        mono = [i for i in iss if i["code"] == "sequence_monotony"]
        self.assertEqual(len(mono), 1, "překrývající se okna se slučují do jednoho úseku")
        m = mono[0]
        self.assertEqual(m["severity"], "P2")
        # uživatel vnímal 28-64 s; nástroj 46,1-70,3 s -> shoda jen v 46-64 s (nesoulad zdokumentován v reportu)
        self.assertLess(m["t0"], 64.0)
        self.assertGreater(m["t1"], 46.0)
        self.assertTrue({"s12", "s13", "s17"} <= set(m["clips"]))
        self.assertTrue(m["msg_id"].startswith("variety.sequence_monotony_renamed"), m["msg_id"])  # renamed motifs

    def test_A2_reference_films_without_p2(self):
        for key in ("T01_16x9", "T02_16x9", "T02_9x16_v3"):
            iss, _ = seq(key)
            self.assertFalse([i for i in iss if i["code"] == "sequence_monotony"], key)

    def test_A2b_real_reviews_unchanged_for_good_films(self):
        """Přeměření (soukromý report): T02 bez nových nálezů, T01 jen informační near_limit."""
        from _support import SKIP_B_REPORT, private_file
        p = private_file("reports/v031_remeasure/review_v031.json")  # public-check: allow
        if p is None:
            self.skipTest(SKIP_B_REPORT.format(rel="reports/v031_remeasure/review_v031.json") +  # public-check: allow
                          " – produced by the internal tool tools/remeasure_v031.py")
        r = read_json(p)
        self.assertEqual(r["T02_16x9"]["s_formulemi"]["new"], [])
        self.assertTrue(all(i["severity"] == "P3" for i in r["T01_16x9"]["s_formulemi"]["new"]))
        self.assertEqual(r["T03_16x9"]["s_formulemi"]["verdict"], "NEEDS WORK")


class TestSequenceMonotonySynthetic(unittest.TestCase):
    ROAD = L("forward", ["road", "guardrail"], ["peaks"], "far")

    def test_A3_renamed_motifs_do_not_hide_same_picture(self):
        c, d, lk, ann, fs = flat_clips([("a", 6, self.ROAD, ["tunnel_1"]), ("b", 6, self.ROAD, ["gallery"]),
                                        ("c", 6, self.ROAD, ["jagged_peaks"]), ("d", 6, self.ROAD, ["village"])])
        iss, _ = sequence_monotony(c, d, lk, PROF, fs, ann, GENERIC_MOTIFS)
        mono = [i for i in iss if i["code"] == "sequence_monotony"]
        self.assertEqual(len(mono), 1)
        self.assertTrue(mono[0]["msg_id"].startswith("variety.sequence_monotony_renamed"), mono[0]["msg_id"])
        self.assertIn("gallery", mono[0]["msg_params"]["names"])
        self.assertIn("gallery", mono[0]["msg"])

    def test_A4_same_motif_different_pictures_pass(self):
        c, d, lk, ann, fs = flat_clips([
            ("a", 6, L("forward", ["road"], ["peaks"], "far"), ["rock_massif"]),
            ("b", 6, L("side", ["grass"], ["valley"], "mid"), ["rock_massif"]),
            ("c", 6, L("up", ["rock"], ["sky"], "near"), ["rock_massif"]),
            ("d", 6, L("back", ["rider"], ["person"], "near"), ["rock_massif"])])
        iss, _ = sequence_monotony(c, d, lk, PROF, fs, ann, GENERIC_MOTIFS)
        self.assertFalse([i for i in iss if i["code"] in ("sequence_monotony", "near_limit")])

    def test_A5_adaptive_window(self):
        self.assertEqual(window_s(PROF, 40), 15.0)
        self.assertEqual(window_s(PROF, 90), 22.5)
        self.assertEqual(window_s(PROF, 180), 30.0)
        self.assertEqual(window_s(dict(PROF, variety_window_s=20), 180), 20.0)

    def test_A6_missing_look_is_reported_not_ok(self):
        c, d, lk, ann, fs = flat_clips([("a", 6, None, []), ("b", 6, None, []), ("c", 6, self.ROAD, [])])
        iss, info = sequence_monotony(c, d, lk, PROF, fs, ann, GENERIC_MOTIFS)
        un = [i for i in iss if i["code"] == "sequence_unassessed"]
        self.assertEqual(len(un), 1)
        self.assertEqual(un[0]["severity"], "P3")
        self.assertEqual(set(un[0]["clips"]), {"a", "b"})
        self.assertEqual(info["unassessed_clips"], ["a", "b"])

    def test_A7_look_belongs_to_target_aspect(self):
        c = {"id": "x", "kind": "flat", "view_class": "landscape"}
        a16 = {"look": self.ROAD}  # look.aspect missing -> project aspect 16:9
        self.assertEqual(look_for(c, a16, None, "16:9", "16:9")["main"], frozenset({"peaks"}))
        self.assertIsNone(look_for(c, a16, None, "9:16", "16:9")["main"], "16:9 formule neplatí pro 9:16 výřez")
        a = {"look": self.ROAD, "looks": {"9:16": L("forward", ["road"], ["sky"], "near")}}
        self.assertEqual(look_for(c, a, None, "9:16", "16:9")["main"], frozenset({"sky"}))

    def test_A8_unknown_uncertain_and_several_motifs(self):
        self.assertEqual(validate_look(L("forward", ["road", "guardrail"], ["peaks", "valley"], "unknown",
                                         uncertain=["depth"])), [])
        self.assertTrue(validate_look(L("forward", ["asphalt_dream"], ["peaks"], "far")))
        lk = look_for({"id": "x", "kind": "flat", "view_class": "landscape"},
                      {"look": L("unknown", ["road"], ["unknown"], "far")}, None, "16:9", "16:9")
        self.assertIsNone(lk["dir"])
        self.assertIsNone(lk["main"])
        self.assertIsNone(look_similarity(lk, lk), "méně než 3 známá pole -> nesrovnatelné, nehádá se")

    def test_A9_overlapping_windows_merged_to_one_span(self):
        spec = [(f"r{i}", 5, self.ROAD, []) for i in range(10)]
        c, d, lk, ann, fs = flat_clips(spec)
        mono = [i for i in sequence_monotony(c, d, lk, PROF, fs, ann, GENERIC_MOTIFS)[0]
                if i["code"] == "sequence_monotony"]
        self.assertEqual(len(mono), 1)
        self.assertEqual((mono[0]["t0"], mono[0]["t1"]), (0.0, 50.0))

    def test_A10_coarse_categories(self):
        a = {"dir": frozenset({"forward"}), "fg": frozenset({"road", "wall"}), "main": frozenset({"ridge"}),
             "depth": frozenset({"far"})}
        b = {"dir": frozenset({"forward"}), "fg": frozenset({"road", "guardrail"}), "main": frozenset({"peaks"}),
             "depth": frozenset({"far"})}
        self.assertEqual(look_similarity(a, b), 1.0, "zeď/svodidla i štíty/hřeben jsou pro diváka stejný obraz")

    def test_A11_pixels_are_only_supplementary(self):
        diff = [("a", 6, L("forward", ["road"], ["peaks"], "far"), []), ("b", 6, L("side", ["grass"], ["valley"], "mid"), []),
                ("c", 6, L("up", ["rock"], ["sky"], "near"), []), ("d", 6, L("back", ["rider"], ["person"], "near"), [])]
        c, d, lk, ann, fs = flat_clips(diff)
        same = {x: [0.5] * 48 for x in d}  # identical colour layout
        iss, _ = sequence_monotony(c, d, lk, PROF, fs, ann, GENERIC_MOTIFS, same)
        self.assertFalse([i for i in iss if i["code"] == "sequence_monotony"])

    def test_A12_near_limit_band(self):
        c, d, lk, ann, fs = flat_clips([("a", 4.5, self.ROAD, []), ("b", 4.5, self.ROAD, []), ("c", 4.5, self.ROAD, []),
                                        ("x", 3.1, L("up", ["rock"], ["sky"], "near"), []),
                                        ("y", 3.0, L("side", ["grass"], ["valley"], "mid"), []),
                                        ("z", 3.0, L("back", ["rider"], ["person"], "near"), [])])
        iss, _ = sequence_monotony(c, d, lk, dict(PROF, variety_window_s=24), fs, ann, GENERIC_MOTIFS)
        self.assertFalse([i for i in iss if i["code"] == "sequence_monotony"])
        nl = [i for i in iss if i["code"] == "near_limit"]
        self.assertEqual(len(nl), 1)
        self.assertEqual(nl[0]["msg_id"], "variety.sequence_near_limit")  # sequence variety met only narrowly


# ================================================================ B - perspectives

class TestPerspective(unittest.TestCase):
    def kf(self, yaw, pitch=0):
        return [{"t_s": 0, "yaw": yaw, "pitch": pitch, "hfov": 100}]

    def test_B1_ring_rows_with_up_and_down(self):
        rows = ring_rows(30, 4, [0], 100)
        self.assertEqual([v[0] for v in rows[0]], [30.0, 120.0, -150.0, -60.0])
        rows = ring_rows(-170, 3, [0, 45, -45], 90)
        self.assertEqual(len(rows), 3)
        self.assertEqual([r[0][1] for r in rows], [0.0, 45.0, -45.0])
        self.assertEqual(rows[0][1][0], -50.0)

    def test_B2_forward_dominance_needs_documented_exploration(self):
        clips = [v360(f"c{i}", "m", 0, 5, "landscape", self.kf(5 * i)) for i in range(4)]
        t = 0
        for c in clips:
            c["timeline_start_s"] = t
            t += 5
        dur = {c["id"]: 5 for c in clips}
        ma = {"travel_yaw": 0}
        looks = {c["id"]: look_for(c, {}, ma, "16:9", "16:9") for c in clips}
        iss, info = perspective(clips, dur, looks, {})
        self.assertEqual(info["forward_share"], 1.0)
        self.assertEqual([i["code"] for i in iss], ["alternatives_unexplored"])
        ann = {c["id"]: {"views_considered": [{"yaw": 90, "note": "údolí vpravo slabší, protisvětlo"}]} for c in clips}
        iss, _ = perspective(clips, dur, looks, ann)
        self.assertEqual(iss, [], "doložený průzkum stačí – žádná kvóta bočních pohledů")
        iss, _ = perspective(clips[:2], {k: 5 for k in ("c0", "c1")}, looks, {})
        self.assertEqual(iss, [], "méně než 3 záběry se známým směrem: podíl nic neříká")

    def test_B3_static_scene_reference_or_unknown(self):
        self.assertEqual(reference_of({"travel_yaw": 12}, None), (12.0, "travel"))
        self.assertEqual(reference_of({"motion": "static", "reference_yaw": -90}, None), (-90.0, "reference"))
        self.assertEqual(reference_of({"motion": "static"}, None), (None, "static_unknown"))
        self.assertEqual(reference_of({}, None), (None, "unknown"))
        self.assertEqual(reference_of({"travel_yaw": 0}, {"travel_yaw": 90}), (90.0, "travel"), "klip přebíjí médium")

    def test_B4_directions_incl_up_down(self):
        c = lambda y, p=0: {"camera_keyframes": self.kf(y, p)}  # noqa: E731
        self.assertEqual(view_direction(c(10), 0), "forward")
        self.assertEqual(view_direction(c(-95), 0), "side")
        self.assertEqual(view_direction(c(175), 0), "back")
        self.assertEqual(view_direction(c(0, 50), None), "up", "nahoru/dolů i bez známého směru jízdy")
        self.assertEqual(view_direction(c(0, -60), None), "down")
        self.assertIsNone(view_direction(c(40), None))

    def test_B5_measured_direction_wins(self):
        c = v360("x", "m", 0, 5, "landscape", self.kf(180))
        lk = look_for(c, {"look": L("forward", ["road"], ["peaks"], "far")}, {"travel_yaw": 0}, "16:9", "16:9")
        self.assertEqual(lk["dir"], frozenset({"back"}))
        self.assertTrue(lk["_notes"])

    @requires_ffmpeg
    def test_B7_stills_ring_cli_renders_rows_in_target_aspect(self):
        tmp = Path(tempfile.mkdtemp(prefix="studio_ring_"))
        try:
            src = tmp / "zdroj"
            src.mkdir()
            ff("-f", "lavfi", "-i", "testsrc2=s=1024x512:r=25:d=2", "-c:v", "libx264", "-metadata:s:v",
               "spherical=1", str(src / "VID_20250101_100000_00_001.mp4"))
            p = tmp / "proj"
            write_json(p / "project.json", {"source_dir": str(src), "output_dir": str(p / "output"),
                                            "target_duration_s": 2, "aspect_ratio": "16:9"})
            from studio.common import Logger
            from studio.ingest import ingest
            mid = ingest(src, p, Logger(p / "logs" / "t.log"))["media"][0]["id"]
            write_json(p / "analysis" / "annotations.json", {"media": {mid: {"travel_yaw": 30}}})
            r = subprocess.run([sys.executable, str(ROOT / "run_studio.py"), "stills", str(p), mid, "1", "--ring", "4",
                                "--ring-pitch", "0,45,-45", "--aspect", "9:16"], capture_output=True, text=True,
                               encoding="utf-8", errors="replace")
            self.assertEqual(r.returncode, 0, r.stderr[-600:])
            self.assertIn("reference 30", r.stdout)
            out = list((p / "analysis" / "stills").glob("*ring4_9x16*.jpg"))
            self.assertEqual(len(out), 1)
            dims = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "csv=p=0",
                                   str(out[0])], capture_output=True, text=True).stdout.strip()
            self.assertEqual(dims, f"{4 * 270},{3 * 480}", "4 pohledy × 3 řady (0, +45, −45), dlaždice 9:16")
        finally:
            rmtree_all(tmp)

    def test_B6_ring_reference_from_annotations(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            write_json(tmp / "analysis" / "annotations.json", {"media": {"m": {"travel_yaw": -40}}})
            self.assertEqual(ring_reference(tmp, "m", None)[0], -40.0)
            self.assertEqual(ring_reference(tmp, "m", 15)[0], 15.0)
            y, why = ring_reference(tmp, "other", None)
            self.assertEqual(y, 0.0)
            self.assertIn(why.id, ("cli.ring.ref_unknown", "cli.ring.ref_unknown_static"))  # travel direction unknown
        finally:
            rmtree_all(tmp)


# ================================================================ C - visual QA

class TestDenseChecks(unittest.TestCase):
    def test_C1_occluder_near_edge(self):
        c = v360("s09", "m", 0, 5, "landscape", [{"t_s": 0, "yaw": -142, "pitch": 2, "hfov": 100},
                                                  {"t_s": 5, "yaw": -139, "pitch": 3, "hfov": 96}])
        lever = [{"what": "ruka a brzdová páka", "yaw": [-92, -60], "pitch": [-60, 10]}]
        self.assertEqual(_occluder_near_edge(c, lever, 1920, 1080), ["ruka a brzdová páka"], "T03 s09 38,5 s")
        far = [{"what": "páka", "yaw": [40, 70], "pitch": [-60, 10]}]
        self.assertEqual(_occluder_near_edge(c, far, 1920, 1080), [])


@requires_ffmpeg
class TestVisualCheck(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="studio_vis_"))
        cls.p = cls.tmp / "proj"
        (cls.p / "output").mkdir(parents=True)
        write_json(cls.p / "project.json", {"source_dir": str(cls.tmp), "output_dir": str(cls.p / "output")})
        cls.video = cls.p / "output" / "final.mp4"
        ff("-f", "lavfi", "-i", "testsrc2=s=320x180:r=25:d=6", "-c:v", "libx264", str(cls.video))

    @classmethod
    def tearDownClass(cls):
        rmtree_all(cls.tmp)

    OBS = "0–6 s přehled po 1 s: 2,0 s barevný test v pořádku, 4,5 s bez useknutí okrajů, konec bez černé"

    def test_C2_sidecar_proves_origin(self):
        r = dense_sheet(self.video, 1.0, cols=6, rows=2, width=96)
        meta = read_sidecar(Path(r["pages"][0]))
        self.assertEqual(Path(meta["video"]["path"]), self.video.resolve())
        self.assertEqual(meta["kind"], "overview")

    def test_C3_existence_is_not_a_check(self):
        r = dense_sheet(self.video, 1.0, cols=6, rows=2, width=96)
        vs = visual.status(self.p, self.video, [])
        self.assertTrue(vs["sheet_created"])
        self.assertFalse(vs["assessed"], "arch existuje, ale nikdo ho neposoudil")
        lab, why = visual.readiness("TECH PASS", "OK", vs)
        self.assertEqual(lab, "NOT READY")
        from _support import msg_ids  # P4.1: reasons by id (visual check not documented)
        self.assertIn("visual.reason.not_assessed", msg_ids(why))
        with self.assertRaises(ValueError):  # no times, too short -> not a real assessment
            visual.record(self.p, self.video, r["pages"], "ok", "vše v pořádku")

    def test_C4_foreign_or_missing_sidecar_refused(self):
        other = self.p / "output" / "preview.mp4"
        ff("-f", "lavfi", "-i", "testsrc=s=320x180:r=25:d=6", "-c:v", "libx264", str(other))
        r = dense_sheet(other, 1.0, cols=6, rows=2, width=96)
        with self.assertRaises(ValueError) as e:
            visual.record(self.p, self.video, r["pages"], "ok", self.OBS)
        self.assertIn("visual.sheet_other_render", e.exception.ids)  # P4.1: sheet of a different render, by id
        self.assertIn("preview.mp4", str(e.exception))
        plain = self.p / "qa" / "rucne.jpg"
        shutil.copy(r["pages"][0], plain)
        with self.assertRaises(ValueError):
            visual.record(self.p, self.video, [str(plain)], "ok", self.OBS)

    def test_C5_overview_must_cover_film(self):
        r = dense_sheet(self.video, 1.0, start=0, end=2, cols=6, rows=2, width=96)
        with self.assertRaises(ValueError) as e:
            visual.record(self.p, self.video, r["pages"], "ok", self.OBS)
        self.assertEqual(e.exception.ids, ["visual.overview_coverage"])  # P4.1: overview covers only a part

    def test_C6_four_stages_and_readiness(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            p = tmp / "proj"
            (p / "output").mkdir(parents=True)
            v1 = p / "output" / "final.mp4"
            ff("-f", "lavfi", "-i", "testsrc2=s=320x180:r=25:d=6", "-c:v", "libx264", str(v1))
            s1 = dense_sheet(v1, 1.0, cols=6, rows=2, width=96)["pages"]
            visual.record(p, v1, s1, "issues", "3,0 s ruka u pravého okraje, 5 s useknutá hlava – opravit")
            vs = visual.status(p, v1, [])
            self.assertEqual(visual.readiness("TECH PASS", "OK", vs)[0], "NOT READY")
            time.sleep(0.05)  # re-render to the same path = a different video
            ff("-f", "lavfi", "-i", "testsrc2=s=320x180:r=25:d=6", "-vf", "hflip", "-c:v", "libx264", str(v1))
            vs = visual.status(p, v1, [])
            self.assertFalse(vs["assessed"], "záznam patřil k předchozímu renderu")
            self.assertEqual(vs["stale_records"], 1)
            s2 = dense_sheet(v1, 1.0, cols=6, rows=2, width=96)["pages"]
            dense_item = [{"clip": "s01", "t0": 2.0, "t1": 4.0, "interval": 0.25, "cmd": "frames ..."}]
            visual.record(p, v1, s2, "ok", "po opravě: 3,0 s ruka mimo záběr, 5 s hlava celá; celý film 0–6 s v pořádku",
                          fixes="s01 posun yaw o 4°, s02 jiný úsek klipu")
            vs = visual.status(p, v1, dense_item)
            self.assertTrue(vs["final_checked"] and vs["issues_found_before"] and vs["fixes"])
            self.assertEqual(visual.readiness("TECH PASS", "OK", vs)[0], "READY WITH KNOWN LIMITATIONS",
                             "husté snímky problémové scény chybí -> ne plně READY")
            d = dense_sheet(v1, 0.25, start=1.8, end=4.2, cols=8, rows=2, width=64)["pages"]
            visual.record(p, v1, s2, "ok", "hustě 1,8–4,2 s: pohyb plynulý, 3,0 s ruka mimo záběr; přehled 0–6 s ok",
                          dense=d)
            vs = visual.status(p, v1, dense_item)
            self.assertEqual(visual.readiness("TECH PASS", "OK", vs), ("READY", []))
            self.assertEqual(visual.readiness("TECH PASS", "OK WITH ACCEPTED FINDINGS", vs)[0],
                             "READY WITH KNOWN LIMITATIONS")
            self.assertEqual(visual.readiness("TECH PASS", "NEEDS WORK", vs)[0], "NOT READY")
        finally:
            rmtree_all(tmp)

    def test_C7_finish_without_visual_check_is_recorded(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            p = tmp / "proj"
            (p / "output").mkdir(parents=True)
            shutil.copy(self.video, p / "output" / "final.mp4")
            ft.start(p, "src", 6, "16:9")
            d = ft.set_final(p, "timeline.json", "output/final.mp4", finished=True)
            self.assertTrue(d["_warnings"])
            gaps = ft.load(p)["gaps"]
            self.assertEqual([g.get("auto") for g in gaps], ["visual_qa_missing"])
            ft.set_final(p, finished=True)
            self.assertEqual(len(ft.load(p)["gaps"]), 1, "žádné duplicitní záznamy")
        finally:
            rmtree_all(tmp)

    def test_C8_frames_on_project_video_is_recorded(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            p = tmp / "proj"
            (p / "output").mkdir(parents=True)
            write_json(p / "project.json", {"source_dir": str(tmp), "output_dir": str(p / "output")})
            v = p / "output" / "final.mp4"
            shutil.copy(self.video, v)
            ft.start(p, "src", 6, "16:9")
            r = subprocess.run([sys.executable, str(ROOT / "run_studio.py"), "frames", str(v), "--interval", "1",
                                "--cols", "6", "--rows", "2", "--width", "96"], capture_output=True, text=True,
                               encoding="utf-8", errors="replace")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("frames", [c["cmd"] for c in ft.commands(p)])
            self.assertIn("video-quality-control", ft.metrics(p, run_review=False)["skills"]["via_commands"])
        finally:
            rmtree_all(tmp)


# ================================================================ D - limits as warnings, conscious acceptance

def tunnel_project(tmp: Path, accepted=None, p1=False):
    """30 s, three tunnels inside the 60 s motif window -> motif_repeated P2; optional impossible view -> P1."""
    media = [{"id": "v1", "type": "video", "kind": "video_360", "projection": "equirectangular", "duration_s": 600}]
    k = lambda y: [{"t_s": 0, "yaw": y, "pitch": 0, "hfov": 95}]  # noqa: E731
    clips = [v360("a", "v1", 0, 5, "route", k(0)), v360("b", "v1", 100, 5, "landscape", k(80)),
             v360("t2", "v1", 50, 5, "route", k(5)), v360("c", "v1", 200, 10, "landscape", k(-80)),
             v360("d", "v1", 300, 5, "route", k(10))]
    if p1:
        clips.append(v360("e", "v1", 400, 4, "person_rear", k(180)))
    ann = {"clips": {"a": {"motifs": ["tunnel"]}, "b": {"motifs": ["bridge"]}, "t2": {"motifs": ["tunnel"]},
                     "c": {"motifs": ["valley_view"]}, "d": {"motifs": ["tunnel"]}},
           "media": {"v1": {"available_views": ["landscape", "route", "person_front"]}}}
    p = _fake_project(tmp, clips, media, ann)
    if accepted is not None:
        tl = read_json(p / "timeline.json")
        tl["accepted"] = accepted
        write_json(p / "timeline.json", tl)
    return p


class TestLimitsAndAcceptance(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="studio_acc_"))

    def tearDown(self):
        rmtree_all(self.tmp)

    def test_D1_motif_just_past_window_is_near_limit(self):
        clips = [{"id": x, "timeline_start_s": t} for x, t in (("o01", 0.0), ("s08", 27.8), ("s17", 60.02))]
        ann = {"o01": {"motifs": ["tunnel"]}, "s08": {"motifs": ["tunnel"]}, "s17": {"motifs": ["tunnel"]}}
        nl = motif_near_limit(clips, ann, PROF)
        self.assertEqual(len(nl), 1)
        self.assertEqual((nl[0]["code"], nl[0]["severity"]), ("near_limit", "P3"))
        self.assertEqual(nl[0]["msg_id"], "scoring.motif_near_limit")  # limit met only narrowly
        self.assertEqual(nl[0]["msg_params"]["motif"], "tunnel")
        ann2 = dict(ann, s17={"motifs": ["tunnel"]})
        far = [dict(c, timeline_start_s=c["timeline_start_s"] + (20 if c["id"] == "s17" else 0)) for c in clips]
        self.assertEqual(motif_near_limit(far, ann2, PROF), [])

    def test_D2_share_at_limit_is_near_limit(self):
        clips = [{"id": "p", "view_class": "person_front"}, {"id": "l", "view_class": "landscape"}]
        nl = near_limits(clips, {"p": 2.0, "l": 8.0}, PROF)
        self.assertEqual([i["check"] for i in nl], ["person_front_share_max"])
        self.assertEqual(near_limits(clips, {"p": 0.5, "l": 9.5}, PROF), [])

    def _entry(self, **kw):
        e = {"code": "motif_repeated", "clips": ["a", "t2", "d"],
             "reason": "tunel je skutečný charakter trasy Val Canale – tři tunely za sebou",
             "alternatives": ["vynechat druhý tunel (ztráta návaznosti)", "jiný úsek klipu (kamera zakrytá rukou)"],
             "kind": "director_decision"}
        e.update(kw)
        return e

    def test_D3_accepted_p2_changes_verdict_and_stays_visible(self):
        p = tunnel_project(self.tmp)
        r = review_timeline(p, write=False)
        self.assertEqual(r["verdict"], "NEEDS WORK")
        mr = [i for i in r["issues"] if i["code"] == "motif_repeated"][0]
        p = tunnel_project(self.tmp / "b", accepted=[self._entry(clips=mr["clips"])])
        r = review_timeline(p, write=False)
        acc = [i for i in r["issues"] if i.get("accepted")]
        self.assertEqual(len(acc), 1)
        self.assertEqual(r["verdict"], "OK WITH ACCEPTED FINDINGS")
        self.assertEqual(r["accepted_counts"], {"P2": 1})
        self.assertNotIn("P2", r["severity_counts"])
        a = acc[0]["accepted"]
        self.assertEqual((a["kind"], a["t0"]), ("director_decision", 0.0))
        from _support import tr  # P4.1: format_review is in the CLI language
        self.assertIn(tr("review.fmt.accepted_heading"), format_review(r))
        self.assertIn("vynechat druhý tunel", format_review(r))

    def test_D4_bulk_or_vague_acceptance_refused(self):
        p = tunnel_project(self.tmp)
        mr = [i for i in review_timeline(p, write=False)["issues"] if i["code"] == "motif_repeated"][0]
        bad = [self._entry(code="*", clips=mr["clips"]), self._entry(clips=["*"]),
               self._entry(clips=mr["clips"], reason="ok"), self._entry(clips=mr["clips"], alternatives=[]),
               self._entry(clips=mr["clips"], kind="whatever"), self._entry(clips=mr["clips"] + ["b"])]
        p = tunnel_project(self.tmp / "b", accepted=bad)
        r = review_timeline(p, write=False)
        self.assertEqual(r["verdict"], "NEEDS WORK")
        codes = [i["code"] for i in r["issues"]]
        self.assertEqual(codes.count("accepted_invalid"), 5)
        self.assertEqual(codes.count("accepted_unmatched"), 1, "nadmnožina záběrů = hromadné přijetí, nepasuje")

    def test_D5_p1_can_never_be_accepted(self):
        p = tunnel_project(self.tmp, p1=True)
        r = review_timeline(p, write=False)
        p1 = [i for i in r["issues"] if i.get("severity") == "P1"]
        self.assertTrue(p1)
        e = self._entry(code=p1[0]["code"], clips=[p1[0]["clip"]], kind="source_limitation")
        p = tunnel_project(self.tmp / "b", accepted=[e], p1=True)
        r = review_timeline(p, write=False)
        self.assertEqual(r["verdict"], "NEEDS WORK")
        self.assertIn("accepted_refused", [i["code"] for i in r["issues"]])
        self.assertFalse([i for i in r["issues"] if i.get("accepted")])

    def test_D6_build_timeline_carries_accepted_per_aspect(self):
        sp = {"shots": [{"id": "s1"}], "accepted": [{"code": "x"}],
              "aspects": {"9:16": {"accepted": [{"code": "y"}]}, "1:1": {}}}
        self.assertEqual(apply_aspect_overrides(sp, "9:16")["accepted"], [{"code": "y"}])
        self.assertEqual(apply_aspect_overrides(sp, "1:1")["accepted"], [{"code": "x"}])

    def test_D7_report_lists_accepted(self):
        p = tunnel_project(self.tmp)
        mr = [i for i in review_timeline(p, write=False)["issues"] if i["code"] == "motif_repeated"][0]
        p = tunnel_project(self.tmp / "b", accepted=[self._entry(clips=mr["clips"])])
        ft.start(p, "src", 30, "16:9")
        txt = Path(ft.report(p)).read_text(encoding="utf-8")
        from _support import tr  # P4.1: the report is in the CLI language
        self.assertIn(tr("fieldtest.rep.h_accepted"), txt)
        self.assertIn("director_decision", txt)
        self.assertIn("vynechat druhý tunel", txt)


# ================================================================ E - fixes

class TestRelativePaths(unittest.TestCase):
    @requires_ffmpeg
    def test_E1_build_and_render_from_project_dir_with_dot(self):
        tmp = Path(tempfile.mkdtemp(prefix="studio_rel_"))
        try:
            src = tmp / "zdroj"
            src.mkdir()
            ff("-f", "lavfi", "-i", "testsrc=s=800x600", "-frames:v", "1", str(src / "IMG_20250101_101000.jpg"))
            p = tmp / "proj"
            (p / "music").mkdir(parents=True)
            ff("-f", "lavfi", "-i", "sine=f=440:d=4", str(p / "music" / "song.mp3"))
            write_json(p / "project.json", {"source_dir": str(src), "output_dir": str(p / "output"),
                                            "target_duration_s": 3})
            from studio.common import Logger
            from studio.ingest import ingest
            media = ingest(src, p, Logger(p / "logs" / "t.log"))
            mid = media["media"][0]["id"]
            write_json(p / "analysis" / "shots.json", {
                "fps": 25, "width": 320, "height": 180, "music": {"path": "music/song.mp3", "source_in_s": 0},
                "shots": [{"id": "p1", "kind": "photo", "media_id": mid, "duration_s": 1.5, "view_class": "photo"},
                          {"id": "p2", "kind": "photo", "media_id": mid, "duration_s": 1.5, "view_class": "photo"}]})
            run = lambda *a: subprocess.run([sys.executable, str(ROOT / "run_studio.py"), *a], cwd=p,  # noqa: E731
                                            capture_output=True, text=True, encoding="utf-8", errors="replace")
            r = run("build-timeline", ".")
            self.assertEqual(r.returncode, 0, r.stderr)
            tl = read_json(p / "timeline.json")
            self.assertTrue(Path(tl["audio_tracks"][0]["path"]).is_absolute())
            tl["audio_tracks"][0]["path"] = "music/song.mp3"  # a 0.3.0 timeline with a relative path still renders
            write_json(p / "timeline.json", tl)
            r = run("render", ".", "--profile", "preview")
            self.assertEqual(r.returncode, 0, r.stderr[-800:])
            self.assertTrue((p / "output" / "preview.mp4").exists())
        finally:
            rmtree_all(tmp)


def _media_days(dates: list[str]) -> dict:
    return {"media": [{"id": f"v{i}{j}", "type": "video", "kind": "video_360", "probe_status": "ok",
                       "duration_s": 30, "capture_time": f"{d}T{9 + j:02d}:00:00"}
                      for i, d in enumerate(dates) for j in range(3)]}


def _cues(*cues) -> dict:
    return {"media": {"v00": {"cues": list(cues)}, "v01": {"cues": list(cues)}}}


class TestBikepacking(unittest.TestCase):
    def test_E2_single_day_with_bags_is_cycling(self):
        r = infer_activity(_media_days(["2025-03-09"]), {}, _cues("bicycle", "handlebar", "bike_bags", "helmet_bike"))
        self.assertEqual(r["activity"], "cycling", "T03: jednodenní okruh s brašnami")
        self.assertIn("context.ev.luggage_no_overnight", [e["id"] for e in r["evidence_ids"]])  # P4.1: by id

    def test_E2b_consecutive_days_with_bags_is_bikepacking(self):
        r = infer_activity(_media_days(["2025-01-31", "2025-02-01", "2025-02-02"]), {}, _cues("bicycle", "bike_bags"))
        self.assertEqual(r["activity"], "bikepacking", "T01: třídenní výlet s brašnami")

    def test_E2c_overnight_cue_on_single_day(self):
        r = infer_activity(_media_days(["2025-02-26"]), {}, _cues("bicycle", "bike_bags", "tent"))
        self.assertEqual(r["activity"], "bikepacking")

    def test_E2d_several_separate_day_trips_in_one_folder(self):
        r = infer_activity(_media_days(["2025-02-08", "2025-02-15", "2025-02-22"]), {}, _cues("bicycle", "bike_bags"))
        self.assertEqual(r["activity"], "cycling")
        self.assertEqual(r["facts"]["trips_in_source"], 3)
        r = infer_activity(_media_days(["2025-02-08", "2025-02-10"]), {}, _cues("bicycle", "bike_bags"))
        self.assertEqual(r["activity"], "cycling", "So + Po = dva samostatné dny, ne vícedenní výprava")
        self.assertEqual(r["facts"]["consecutive_days"], 1)
        self.assertIn("context.ev.separate_days", [e["id"] for e in r["evidence_ids"]])  # P4.1: by id

    def test_E2e_dates_alone_are_not_an_expedition(self):
        r = infer_activity(_media_days(["2025-02-08", "2025-02-09"]), {}, _cues("bicycle", "handlebar"))
        self.assertEqual(r["activity"], "cycling", "více dnů pořízení bez výbavy na přenocování")
        self.assertNotIn("bikepacking", r.get("scores", {}))

    def test_E2f_user_choice_wins(self):
        r = infer_activity(_media_days(["2025-03-09"]), {"activity": "bikepacking"}, _cues("bicycle", "bike_bags"))
        self.assertEqual((r["activity"], r["confidence"]), ("bikepacking", "user"))

    def test_E2g_real_reference_cues(self):
        t03 = infer_activity(_media_days(["2025-03-09"]), {},
                             _cues("bicycle", "bike_bags", "handlebar", "helmet_bike", "road_bike_drop_bar"))
        t01 = infer_activity(_media_days(["2025-01-31", "2025-02-01", "2025-02-02"]), {},
                             _cues("bicycle", "bike_bags", "handlebar", "helmet_bike", "snow_field"))
        self.assertEqual((t03["activity"], t01["activity"]), ("cycling", "bikepacking"))


class TestEvidenceAndDiagnostics(unittest.TestCase):
    def test_E3_command_skill_covers_new_commands(self):
        for cmd in ("track-sheet", "tracks", "frames", "compare", "visual-check"):
            self.assertIn(cmd, ft.COMMAND_SKILL)

    def test_E4_track_sheet_failure_is_diagnosable(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            fake = subprocess.CompletedProcess([], 1, "", "")
            with mock.patch("studio.frames.subprocess.run", return_value=fake):
                with self.assertRaises(RuntimeError) as e:
                    track_sheet(tmp / "src.mp4", [1.0, 2.0], tmp / "o.jpg")
            msg = str(e.exception)
            from _support import tr  # P4.1: exit code 1, empty stderr, advice not to run in parallel - one message
            self.assertEqual(msg, tr("frames.track_failed_no_output", code=1, n=2, src="src.mp4",
                                     err=tr("frames.stderr_empty")))
            from studio.i18n import tl  # the message keeps all three facts in both languages
            for lang, words in (("en", ("exit code 1", "parallel")), ("cs", ("návratový kód 1", "paralelně"))):
                txt = tl(lang, "frames.track_failed_no_output", code=1, n=2, src="src.mp4",
                         err=tl(lang, "frames.stderr_empty"))
                for w in words:
                    self.assertIn(w, txt, lang)
                self.assertIn(tl(lang, "frames.stderr_empty"), txt)
        finally:
            rmtree_all(tmp)


if __name__ == "__main__":
    unittest.main()
