"""Outdoor AI Studio 0.3.3 - stabilizační verze po terénních testech T05 a T06 (oblasti
A–F, schváleno uživatelem 2026-12-23 s úpravami E a C).

A dávkování track-sheet (limit příkazové řádky Windows, pořadí, časy, mřížka, struktura archu),
B srozumitelná validace vstupních cest (bez vedlejších výstupů, rozlišené druhy chyb),
C samostatné úložiště časových stop (identita, konflikty, záměrné odstranění / nahrazení, náhrobky, kompatibilita),
D varování u klíčů anotací mimo mřížku 0,5 s (bez automatických oprav, párování beze změny),
E --duration auto (orientační odhad, žádná pevná horní hranice, přednost délky uživatele, historie změn),
F falešné nálezy směru pohledu u statických scén a výřezů na jezdce (skutečné neshody zůstávají)."""
from __future__ import annotations

import json
import os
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
from _support import msg_ids, tr  # noqa: E402  (P4.1: messages by id / in the CLI language)

from studio import frames as FR  # noqa: E402
from studio import trackstore as TS  # noqa: E402
from studio.annotations import load_annotations, project_annotations, validate  # noqa: E402
from studio.common import RENDER_VERSION, TOOL_VERSION, read_json, write_json  # noqa: E402
from studio.inputs import InputError, require_media, require_project, require_video  # noqa: E402
from studio.pacing import AUTO_INITIAL_CAP_S, suggest_duration  # noqa: E402
from studio.profiles import activity_profile  # noqa: E402
from studio.review import ann_key, nearest_ann_key  # noqa: E402
from studio.variety import look_for, view_direction  # noqa: E402


def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True, stdin=subprocess.DEVNULL)


def studio(*args, cwd=None):
    return subprocess.run([sys.executable, str(ROOT / "run_studio.py"), *[str(a) for a in args]], cwd=cwd,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)


def tree(p: Path) -> list[str]:
    return sorted(str(x.relative_to(p)) for x in p.rglob("*")) if p.exists() else []


class _Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="v033_"))

    def tearDown(self):
        rmtree_all(self.tmp)

    def project(self, name="proj", media=None, ann=None, timeline=False):
        p = self.tmp / name
        (p / "analysis").mkdir(parents=True)
        write_json(p / "project.json", {"schema_version": "0.1", "source_dir": str(self.tmp), "target_duration_s": 30,
                                        "aspect_ratio": "16:9", "output_dir": str(p / "output")})
        write_json(p / "media.json", {"source_dir": str(self.tmp), "media": media or [
            {"id": "VID_001", "path": "a.mp4", "type": "video", "kind": "video_360", "duration_s": 20}]})
        if ann is not None:
            write_json(p / "analysis" / "annotations.json", ann)
        if timeline:
            write_json(p / "timeline.json", {"schema_version": "0.1", "fps": 30, "width": 1920, "height": 1080,
                                             "duration_s": 0, "clips": [], "audio_tracks": []})
        return p


# ================================================================ A - track-sheet batching

@requires_ffmpeg
class TestTrackSheetBatches(_Tmp):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="v033a_"))
        cls.src = cls.dir / "eq.mp4"
        ff("-f", "lavfi", "-i", "testsrc=s=512x256:d=12:r=10", str(cls.src))

    @classmethod
    def tearDownClass(cls):
        rmtree_all(cls.dir)

    def test_A1_single_batch_when_command_fits(self):
        r = FR.track_sheet(self.src, [1, 2], self.tmp / "s.jpg", (-180, 180), (-60, 60), 30, 320)
        self.assertEqual(r["batches"], 1)
        self.assertTrue(Path(r["out"]).exists())

    def test_A2_long_command_is_split_in_order(self):
        g = FR._track_geometry((-180, 180), (-60, 60), 30, 1400)
        times = [i * 2.5 for i in range(10)]  # T06: 0:22:2.5, width 1400 -> WinError 206 in 0.3.2
        self.assertGreater(FR.cmdline_length(FR._track_cmd(self.src, times, self.tmp / "x.jpg", g)), 32767)
        b = FR.plan_track_batches(self.src, times, self.tmp / "x.jpg", g)
        self.assertGreater(len(b), 1)
        self.assertEqual([t for x in b for t in x], times)  # order and content kept
        for x in b:
            self.assertLessEqual(FR.cmdline_length(FR._track_cmd(self.src, x, self.tmp / "x.jpg", g)), FR.CMDLINE_LIMIT)

    def test_A3_batched_sheet_equals_single_run(self):
        times = [0.5, 3.0, 6.5, 9.0]
        one = FR.track_sheet(self.src, times, self.tmp / "one.jpg", (150, -150), (-30, 30), 15, 300)
        old = FR.CMDLINE_LIMIT
        try:
            FR.CMDLINE_LIMIT = FR.cmdline_length(FR._track_cmd(
                self.src, times[:2], self.tmp / "b.jpg", FR._track_geometry((150, -150), (-30, 30), 15, 300))) + 10
            two = FR.track_sheet(self.src, times, self.tmp / "b.jpg", (150, -150), (-30, 30), 15, 300)
        finally:
            FR.CMDLINE_LIMIT = old
        self.assertEqual(two["batches"], 2)
        self.assertEqual((one["tile"], one["times"], one["yaw_range"]), (two["tile"], two["times"], two["yaw_range"]))
        psnr = subprocess.run(["ffmpeg", "-v", "info", "-i", one["out"], "-i", two["out"], "-lavfi", "psnr", "-f", "null",
                               "-"], capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
        avg = float(psnr.split("average:")[1].split()[0]) if "average:inf" not in psnr else 99.0
        self.assertGreater(avg, 35.0)  # same rows, same grid and labels; only JPEG rounding differs

    def test_A4_full_size_and_no_temporary_leftovers(self):
        old = FR.CMDLINE_LIMIT
        try:
            FR.CMDLINE_LIMIT = 9000
            r = FR.track_sheet(self.src, [0, 1, 2, 3, 4], self.tmp / "t.jpg", (-180, 180), (-60, 60), 30, 400)
        finally:
            FR.CMDLINE_LIMIT = old
        self.assertGreater(r["batches"], 1)
        h = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=height", "-of", "csv=p=0", r["out"]],
                           capture_output=True, text=True).stdout.strip()
        self.assertEqual(int(h), 5 * r["tile"][1])
        self.assertEqual(tree(self.tmp), ["t.jpg"])

    def test_A5_never_overwrites(self):
        FR.track_sheet(self.src, [1], self.tmp / "s.jpg", (-90, 90), (-30, 30), 30, 200)
        r = FR.track_sheet(self.src, [1], self.tmp / "s.jpg", (-90, 90), (-30, 30), 30, 200)
        self.assertTrue(r["out"].endswith("s_v2.jpg"))

    def test_A6_impossible_single_row_is_a_clear_error(self):
        g = FR._track_geometry((-180, 180), (-60, 60), 1, 960)
        with self.assertRaises(RuntimeError) as cm:
            FR.plan_track_batches(self.src, [1], self.tmp / "x.jpg", g, limit=5000)
        self.assertIn("--step", str(cm.exception))

    def test_A7_generic_windows_guard_in_run(self):
        from studio.common import check_cmdline
        if os.name != "nt":
            self.skipTest("[A] Windows-only check: the command-line length limit exists only on Windows")
        with self.assertRaises(RuntimeError) as cm:
            check_cmdline(["ffmpeg"] + ["x" * 1000] * 40)
        from studio.common import WINDOWS_CMDLINE_MAX  # P4.1: the message by id, with length and limit
        n = len(subprocess.list2cmdline(["ffmpeg"] + ["x" * 1000] * 40))
        self.assertEqual(str(cm.exception), tr("common.cmdline_too_long", program="ffmpeg", n=n, max=WINDOWS_CMDLINE_MAX))


# ================================================================ B - input paths

class TestInputValidation(_Tmp):
    def test_B1_missing_video(self):
        r = studio("frames", self.tmp / "neni.mp4")
        self.assertEqual(r.returncode, 2)
        self.assertIn("[input.path_missing]", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_B2_folder_instead_of_video_with_project_hint(self):
        p = self.project()
        r = studio("frames", p)
        self.assertEqual(r.returncode, 2)
        self.assertIn("[input.dir_is_project]", r.stderr)
        self.assertIn(str(p / "output"), r.stderr.replace("<project>/output", str(p / "output")))

    def test_B3_wrong_file_type(self):
        f = self.tmp / "poznamky.txt"
        f.write_text("x", encoding="utf-8")
        r = studio("frames", f)
        self.assertEqual(r.returncode, 2)
        self.assertIn("[input.wrong_type]", r.stderr)

    def test_B4_missing_project_creates_nothing(self):
        for cmd in (["review"], ["qa"], ["render"], ["tracks"], ["pacing"], ["context"]):
            r = studio(*cmd, self.tmp / "neni_projekt")
            self.assertEqual(r.returncode, 2, cmd)
            self.assertIn("[input.project_missing]", r.stderr)
        self.assertEqual(tree(self.tmp), [])

    def test_B5_folder_that_is_not_a_project(self):
        (self.tmp / "nahodna").mkdir()
        r = studio("review", self.tmp / "nahodna")
        self.assertEqual(r.returncode, 2)
        self.assertIn("[input.not_a_project]", r.stderr)
        self.assertEqual(tree(self.tmp), ["nahodna"])  # no logs/

    def test_B6_missing_timeline_is_named(self):
        p = self.project()
        r = studio("review", p)
        self.assertEqual(r.returncode, 2)
        self.assertIn("[input.no_timeline]", r.stderr)
        self.assertIn("timeline.json", r.stderr)
        self.assertFalse((p / "logs").exists())

    def test_B7_unknown_media_id_with_suggestion(self):
        p = self.project()
        with self.assertRaises(InputError) as cm:
            require_media(p, "VID_01")
        self.assertIn("VID_001", str(cm.exception))
        self.assertEqual(cm.exception.id, "input.media_unknown_near")
        r = studio("stills", p, "VID_01", 1, "--views", "0,0,90")
        self.assertEqual(r.returncode, 2)
        self.assertNotIn("StopIteration", r.stderr)

    def test_B8_prepare_with_missing_source_creates_no_project(self):
        r = studio("prepare", self.tmp / "novy", "--source", self.tmp / "neni_zdroj", "--duration", "30")
        self.assertEqual(r.returncode, 2)
        self.assertIn("--source", r.stderr)
        self.assertFalse((self.tmp / "novy").exists())

    def test_B9_file_given_as_project(self):
        p = self.project()
        with self.assertRaises(InputError) as cm:
            require_project(p / "project.json")
        self.assertIn(cm.exception.id, ("input.project_is_file", "input.project_is_file_hint"))

    @requires_ffmpeg
    def test_B10_valid_video_passes(self):
        v = self.tmp / "v.mp4"
        ff("-f", "lavfi", "-i", "testsrc=s=64x64:d=1:r=5", str(v))
        self.assertEqual(require_video(v), v)


# ================================================================ C - track store

TRACK = {"id": "rider", "role": "subject", "kind": "person",
         "keys": [{"t": 0, "yaw": 10, "pitch": -20, "half_w": 10, "half_h": 30}, {"t": 6, "yaw": 40, "pitch": -20}]}


class TestTrackStore(_Tmp):
    def setUp(self):
        super().setUp()
        self.p = self.project(ann={"media": {"VID_001": {"travel_yaw": 0}}, "clips": {"VID_001@2.0": {"aesthetic": 4}}})
        self.add = self.tmp / "t.json"
        write_json(self.add, {"VID_001": {"tracks": [TRACK]}, "clips": {"VID_001@2.0": {"track": "rider"}}})

    def rewrite_annotations(self, ann=None):  # what analysis/make_annotations.py did in T06
        write_json(self.p / "analysis" / "annotations.json",
                   ann or {"media": {"VID_001": {"travel_yaw": 0}}, "clips": {"VID_001@2.0": {"aesthetic": 4}}})

    def test_C1_tracks_survive_rewrite_of_annotations(self):
        self.assertEqual(studio("tracks", self.p, "--add", self.add).returncode, 0)
        self.assertTrue(TS.store_path(self.p).exists())
        self.rewrite_annotations()
        ann = project_annotations(self.p)
        self.assertEqual([t["id"] for t in ann["media"]["VID_001"]["tracks"]], ["rider"])
        self.assertEqual(ann["clips"]["VID_001@2.0"]["track"], "rider")
        self.assertEqual(ann["clips"]["VID_001@2.0"]["aesthetic"], 4)  # the other annotations are kept

    def test_C2_reading_does_not_rewrite_file(self):
        studio("tracks", self.p, "--add", self.add)
        self.rewrite_annotations()
        before = (self.p / "analysis" / "annotations.json").read_bytes()
        project_annotations(self.p)
        self.assertEqual((self.p / "analysis" / "annotations.json").read_bytes(), before)

    def test_C3_conflict_annotation_file_wins_with_notice(self):
        studio("tracks", self.p, "--add", self.add)
        changed = dict(TRACK, keys=[{"t": 0, "yaw": 99, "pitch": -20}])
        ann, notes = TS.apply({"media": {"VID_001": {"tracks": [changed]}}}, TS.load(self.p))
        self.assertEqual(ann["media"]["VID_001"]["tracks"][0]["keys"][0]["yaw"], 99)
        self.assertIn("trackstore.note_differs", msg_ids(notes))  # differs from the stored version

    def test_C4_identity_duplicate_and_missing_id(self):
        errs = TS.check_ids({"VID_001": {"tracks": [TRACK, TRACK, dict(TRACK, id="")]}})
        self.assertIn("trackstore.duplicate_id", msg_ids(errs))  # the same id twice
        self.assertIn("trackstore.track_no_id", msg_ids(errs))  # a track without an id
        write_json(self.add, {"VID_001": {"tracks": [TRACK, TRACK]}})
        r = studio("tracks", self.p, "--add", self.add)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(TS.store_path(self.p).exists())  # nothing written

    def test_C5_versions_on_replace(self):
        store = TS.empty()
        a = TS.put(store, {"V": {"tracks": [TRACK]}}, None, "t")[0]
        self.assertEqual((a.id, a.params["version"]), ("trackstore.added", 1))
        self.assertEqual(TS.put(store, {"V": {"tracks": [TRACK]}}, None, "t")[0].id, "trackstore.unchanged")
        r = TS.put(store, {"V": {"tracks": [dict(TRACK, what="x")]}}, None, "t")[0]
        self.assertEqual((r.id, r.params["version"]), ("trackstore.replaced", 2))

    def test_C6_replace_only_existing(self):
        studio("tracks", self.p, "--add", self.add)
        other = self.tmp / "o.json"
        write_json(other, {"VID_001": {"tracks": [dict(TRACK, id="novy")]}})
        r = studio("tracks", self.p, "--replace", other)
        self.assertEqual(r.returncode, 2)
        self.assertIn(tr("trackstore.replace_missing", media_id="VID_001", track="novy"), r.stderr)  # only existing
        write_json(other, {"VID_001": {"tracks": [dict(TRACK, what="opraveno")]}})
        self.assertEqual(studio("tracks", self.p, "--replace", other).returncode, 0)
        st = TS.load(self.p)["media"]["VID_001"]["tracks"]["rider"]
        self.assertEqual((st["version"], st["track"]["what"]), (2, "opraveno"))

    def test_C7_deliberate_removal_is_not_restored(self):
        studio("tracks", self.p, "--add", self.add)
        r = studio("tracks", self.p, "--remove", "VID_001:rider", "--reason", "jiná osoba")
        self.assertEqual(r.returncode, 0, r.stderr)
        ann = project_annotations(self.p)
        self.assertEqual(ann["media"]["VID_001"].get("tracks", []), [])
        self.assertNotIn("track", ann["clips"]["VID_001@2.0"])
        # a script regenerates annotations.json with the old track -> still not used
        self.rewrite_annotations({"media": {"VID_001": {"tracks": [TRACK]}}, "clips": {}})
        ann, notes = TS.apply(read_json(self.p / "analysis" / "annotations.json"), TS.load(self.p))
        self.assertEqual(ann["media"]["VID_001"]["tracks"], [])
        self.assertIn("trackstore.note_removed", msg_ids(notes))  # removed on purpose
        self.assertEqual(TS.load(self.p)["media"]["VID_001"]["removed"]["rider"]["reason"], "jiná osoba")

    def test_C8_new_add_brings_removed_track_back(self):
        studio("tracks", self.p, "--add", self.add)
        studio("tracks", self.p, "--remove", "VID_001:rider")
        studio("tracks", self.p, "--add", self.add)
        st = TS.load(self.p)["media"]["VID_001"]
        self.assertIn("rider", st["tracks"])
        self.assertNotIn("rider", st["removed"])
        self.assertEqual(st["tracks"]["rider"]["version"], 2)

    def test_C9_remove_unknown_track_suggests(self):
        studio("tracks", self.p, "--add", self.add)
        r = studio("tracks", self.p, "--remove", "VID_001:ridr")
        self.assertEqual(r.returncode, 2)
        self.assertIn("rider", r.stderr)

    def test_C10_project_without_store_is_unchanged(self):
        ann = {"media": {"VID_001": {"tracks": [TRACK]}}, "clips": {}}
        self.rewrite_annotations(ann)
        self.assertIsNone(TS.load(self.p))
        self.assertEqual(project_annotations(self.p), ann)

    def test_C11_existing_tracks_are_taken_over_on_first_use(self):
        self.rewrite_annotations({"media": {"VID_001": {"tracks": [dict(TRACK, id="stara")]}}, "clips": {}})
        studio("tracks", self.p, "--add", self.add)
        self.assertEqual(sorted(TS.load(self.p)["media"]["VID_001"]["tracks"]), ["rider", "stara"])

    def test_C12_missing_referenced_track_warns(self):
        e, w = validate({"media": {"VID_001": {"tracks": [TRACK]}}, "clips": {"VID_001@2.0": {"track": "ridr"}}})
        self.assertFalse(e)
        self.assertTrue(any(x.get("msg_id") == "trackstore.ref_missing" and x["msg_params"]["track"] == "ridr"
                            and "'ridr'" in x["msg"] for x in w))


# ================================================================ D - annotation keys

class TestAnnotationKeys(unittest.TestCase):
    def test_D1_off_grid_key_warns_with_fix(self):
        e, w = validate({"clips": {"VID_001@18.6": {"aesthetic": 4}}})
        self.assertFalse(e)
        m = [x for x in w if "18.6" in x["field"]]
        self.assertTrue(m)
        self.assertEqual(m[0]["msg_id"], "annotations.warn.key_off_grid")  # not on the 0.5 s grid
        self.assertIn('"VID_001@18.5"', m[0]["msg"])

    def test_D2_on_grid_but_written_differently(self):
        e, w = validate({"clips": {"VID_001@18": {"aesthetic": 4}}})
        self.assertTrue(any('"VID_001@18.0"' in x["msg"] for x in w))

    def test_D3_canonical_keys_no_warning(self):
        e, w = validate({"clips": {"VID_001@18.5": {}, "VID_001@0.0": {}, "IMG_1@photo": {}}})
        self.assertEqual((e, w), ([], []))

    def test_D4_non_numeric_time_is_an_error(self):
        e, _ = validate({"clips": {"VID_001@start": {}}})
        self.assertTrue(any(getattr(x.get("note"), "id", None) == "annotations.note.time_not_number" for x in e))

    def test_D5_unknown_media_id_with_suggestion(self):
        _, w = validate({"clips": {"VID_01@2.0": {}}}, media_ids={"VID_001", "VID_002"})
        self.assertTrue(any(x["msg_id"] == "annotations.warn.media_unknown_near" and "VID_001" in x["msg"] for x in w))

    def test_D6_two_keys_of_the_same_shot(self):
        _, w = validate({"clips": {"VID_001@18.5": {}, "VID_001@18.6": {}}})
        self.assertIn("annotations.warn.duplicate_keys", [x["msg_id"] for x in w])  # two keys of the same shot

    def test_D7_no_automatic_change_and_pairing_unchanged(self):
        ann = {"clips": {"VID_001@18.6": {"aesthetic": 4}}}
        before = json.dumps(ann, sort_keys=True)
        validate(ann)
        self.assertEqual(json.dumps(ann, sort_keys=True), before)
        c = {"id": "s1", "media_id": "VID_001", "kind": "360", "source_in_s": 18.6}
        self.assertEqual(ann_key(c), "VID_001@18.5")  # still the 0.3.2 pairing rule
        self.assertEqual(nearest_ann_key(c, ann["clips"]), "VID_001@18.6")

    def test_D8_validate_command_reports_key(self):
        d = Path(tempfile.mkdtemp(prefix="v033d_"))
        try:
            (d / "analysis").mkdir()
            write_json(d / "project.json", {"source_dir": str(d)})
            write_json(d / "media.json", {"media": [{"id": "VID_001"}]})
            write_json(d / "analysis" / "annotations.json", {"clips": {"VID_001@3.2": {}}})
            r = studio("validate", d, "--annotations")
            self.assertEqual(r.returncode, 0)
            self.assertIn('VID_001@3.0', r.stdout)
        finally:
            rmtree_all(d)


# ================================================================ E - --duration auto

def media_like(videos, photos=0, map_s=0.0, day="2025-01-20"):
    m = [{"id": f"V{i}", "type": "video", "kind": "video_360", "duration_s": d, "capture_time": f"{day}T10:{i:02d}:00"}
         for i, d in enumerate(videos)]
    m += [{"id": f"P{i}", "type": "image", "kind": "photo", "capture_time": f"{day}T11:{i:02d}:00"} for i in range(photos)]
    if map_s:
        m.append({"id": "M", "type": "video", "kind": "map_animation", "duration_s": map_s})
    return {"media": m}


class TestAutoDuration(_Tmp):
    def test_E1_t05_like(self):  # 5 clips 360, 164 s -> approved 45 s
        r = suggest_duration(media_like([49.65, 40.97, 26.16, 17.92, 29.6]), activity_profile("hiking"))
        self.assertEqual(r["target_s"], 50.0)
        self.assertIn("0.30", r["why"])

    def test_E2_t06_like(self):  # 86 s of 360 + 5 photos + 8 s map -> approved 40 s
        r = suggest_duration(media_like([14.41, 12.41, 12.11, 46.88], photos=5, map_s=8.03), activity_profile("cycling"))
        self.assertEqual(r["target_s"], 40.0)

    def test_E3_long_trip_is_not_capped(self):  # T04-like: much material -> estimate far above 90 s
        r = suggest_duration(media_like([60.0] * 16, photos=10, map_s=17), activity_profile("alpine"))
        self.assertGreater(r["raw_s"], 180)
        self.assertTrue(r["cap_applied"])
        self.assertEqual(r["target_s"], AUTO_INITIAL_CAP_S)
        self.assertIn("pacing.note.cap", [x["id"] for x in r["notes_ids"]])  # P4.1: "lengthen after review", by id
        r2 = suggest_duration(media_like([60.0] * 16), activity_profile("alpine"), initial_cap=None)
        self.assertGreater(r2["target_s"], 180)

    def test_E4_duplicates_and_uncertain_360_not_counted(self):
        m = media_like([40, 40, 40])
        m["media"][1]["duplicate_of"] = "V0"
        m["media"][2]["projection_warning"] = {"code": "resolution_outlier"}
        r = suggest_duration(m, activity_profile("hiking"))
        self.assertEqual(r["usable_video_s"], 40.0)
        self.assertEqual((r["excluded"], r["uncertain_360"]), (["V1"], ["V2"]))

    def test_E5_minimum_and_empty(self):
        r = suggest_duration({"media": []}, activity_profile("hiking"))
        self.assertEqual(r["target_s"], 20.0)

    @requires_ffmpeg
    def test_E6_prepare_without_duration_and_agent_change_with_reason(self):
        src = self.tmp / "src"
        src.mkdir()
        ff("-f", "lavfi", "-i", "testsrc=s=128x64:d=40:r=10", str(src / "VID_20250101_100000_00_001.mp4"))
        p = self.tmp / "p"
        r = studio("prepare", p, "--source", src, "--no-contact")
        self.assertEqual(r.returncode, 0, r.stderr)
        pj = read_json(p / "project.json")
        self.assertEqual(pj["duration_source"], "auto")
        first = pj["target_duration_s"]
        self.assertEqual(pj["duration_auto"]["target_s"], first)
        r = studio("pacing", p, "--duration", "35", "--save")
        self.assertNotEqual(r.returncode, 0)  # a reason is required
        r = studio("pacing", p, "--duration", "35", "--save", "--reason", "rozmanité scény")
        self.assertEqual(r.returncode, 0, r.stderr)
        pj = read_json(p / "project.json")
        self.assertEqual((pj["target_duration_s"], pj["duration_auto"]["target_s"]), (35.0, first))
        self.assertEqual(pj["duration_history"][-1]["reason"], "rozmanité scény")

    @requires_ffmpeg
    def test_E7_user_duration_wins(self):
        src = self.tmp / "src"
        src.mkdir()
        ff("-f", "lavfi", "-i", "testsrc=s=128x64:d=5:r=10", str(src / "VID_20250101_100000_00_001.mp4"))
        p = self.tmp / "p"
        self.assertEqual(studio("prepare", p, "--source", src, "--duration", "180", "--no-contact").returncode, 0)
        pj = read_json(p / "project.json")
        self.assertEqual((pj["target_duration_s"], pj["duration_source"]), (180.0, "user"))
        self.assertNotIn("duration_auto", pj)
        r = studio("pacing", p, "--duration", "60", "--save", "--reason", "agent by chtěl kratší")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(tr("cli.pacing.user_wins_agent", old=180.0), r.stdout + r.stderr)  # set by the user, takes precedence
        self.assertEqual(read_json(p / "project.json")["target_duration_s"], 180.0)

    def test_E8_invalid_duration_value(self):
        r = studio("prepare", self.tmp / "p", "--source", self.tmp, "--duration", "dlouhy")
        self.assertEqual(r.returncode, 2)
        self.assertIn("'auto'", r.stderr)


# ================================================================ F - view direction

def clip(view_class="landscape", yaw=90.0, pitch=0.0, hfov=100.0):
    return {"id": "s1", "kind": "360", "media_id": "VID_001", "view_class": view_class, "source_in_s": 2.0,
            "duration_s": 4.0, "camera_keyframes": [{"t_s": 0, "yaw": yaw, "pitch": pitch, "hfov": hfov}]}


class TestViewDirection(unittest.TestCase):
    def look(self, c, clip_ann, media_ann):
        return look_for(c, clip_ann, media_ann, "16:9", "16:9")

    def test_F1_static_scene_keeps_written_direction(self):
        lk = self.look(clip(yaw=0), {"look": {"dir": "side"}}, {"motion": "static", "reference_yaw": 0})
        self.assertEqual(lk["dir"], frozenset({"side"}))
        self.assertEqual(lk["_notes"], [])

    def test_F2_static_scene_no_derived_horizontal_direction(self):
        lk = self.look(clip(yaw=0), {}, {"motion": "static", "reference_yaw": 0})
        self.assertIsNone(lk["dir"])

    def test_F3_static_scene_vertical_still_measured(self):
        lk = self.look(clip(pitch=60), {"look": {"dir": "side"}}, {"motion": "static", "reference_yaw": 0})
        self.assertEqual(lk["dir"], frozenset({"up"}))
        self.assertTrue(lk["_notes"])

    def test_F4_rider_framed_from_low_mount_is_not_up(self):
        lk = self.look(clip("person_front", yaw=0, pitch=42), {"subject": {"yaw": 0, "pitch": 40}}, {"travel_yaw": 0})
        self.assertEqual(lk["dir"], frozenset({"forward"}))

    def test_F5_person_with_track_in_frame_is_not_up(self):
        tr = {"id": "rider", "role": "subject", "kind": "person",
              "keys": [{"t": 0, "yaw": 180, "pitch": 38, "half_w": 12, "half_h": 25}, {"t": 10, "yaw": 180, "pitch": 38}]}
        lk = self.look(clip("person_rear", yaw=180, pitch=45), {"look": {"dir": "back"}},
                       {"travel_yaw": 0, "tracks": [tr]})
        self.assertEqual(lk["dir"], frozenset({"back"}))
        self.assertEqual(lk["_notes"], [])

    def test_F6_camera_tilt_alone_does_not_reclassify_person(self):
        lk = self.look(clip("person_side", yaw=90, pitch=45), {"look": {"dir": "side"}}, {"travel_yaw": 0})
        self.assertEqual(lk["dir"], frozenset({"side"}))

    def test_F7_person_out_of_frame_keeps_vertical_measure(self):
        lk = self.look(clip("person_front", yaw=0, pitch=70), {"subject": {"yaw": 0, "pitch": -20}}, {"travel_yaw": 0})
        self.assertEqual(lk["dir"], frozenset({"up"}))

    def test_F8_sky_without_subject_still_up(self):
        lk = self.look(clip("landscape", pitch=50), {"look": {"dir": "forward"}}, {"travel_yaw": 0})
        self.assertEqual(lk["dir"], frozenset({"up"}))
        self.assertTrue(lk["_notes"])

    def test_F9_real_mismatch_in_moving_scene_reported(self):  # T05 s04 / T04 s27 type
        lk = self.look(clip("landscape", yaw=90), {"look": {"dir": "forward"}}, {"travel_yaw": 0})
        self.assertEqual(lk["dir"], frozenset({"side"}))
        self.assertEqual(lk["_notes"][0].id, "variety.dir_measured")  # P4.1: the measurement is used, by id
        self.assertEqual(lk["_notes"][0].params["measured"], "side")

    def test_F10_view_direction_default_unchanged(self):
        self.assertEqual(view_direction(clip(pitch=40), 0), "up")
        self.assertEqual(view_direction(clip(yaw=170), 0), "back")
        self.assertEqual(view_direction(clip(yaw=0, pitch=40), 0, vertical=False), "forward")


# ================================================================ versions

class TestVersions(unittest.TestCase):
    def test_versions(self):
        self.assertEqual(TOOL_VERSION, "0.4.0")  # P6: Public Preview release (development version 0.4.0-dev since P2)
        self.assertEqual(RENDER_VERSION, "0.2.1")  # no change of the render -> render cache stays valid


if __name__ == "__main__":
    unittest.main()
