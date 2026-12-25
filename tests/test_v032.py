"""Outdoor AI Studio 0.3.2 - opravná aktualizace po terénním testu T04 (oblasti A–E,
schváleno uživatelem 2026-12-23; oblast F – 360° fotky – zůstává samostatným návrhem).

A kontaktní arch fotografií (smíšené formáty, orientace, panoramata, EXIF, víc stránek, celý obsah),
B validace typů anotací (všechny chyby najednou, zastavení příkazu, kompatibilita starších platných tvarů),
C identita renderů (neměnný snímek timeline, manifest, otisk videa, vazby QA / archů / vizuální kontroly, přejmenování),
D duplicitní zdroje (jistá / pravděpodobná duplicita / vizuální podobnost, jen varování),
E neúplné 360 záznamy (nižší rozlišení = varovný signál, experimentální anizotropie sektorů bez prahu)."""
from __future__ import annotations

import copy
import json
import os
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _support import requires_ffmpeg, rmtree_all  # noqa: E402  (P2: test categories, see tests/_support.py)
from _support import tr  # noqa: E402  (P4.1: messages in the CLI language)
from _support import tr as _tr  # noqa: E402  (P4.1: for tests that also import tr locally)
sys.path.insert(0, str(ROOT / "tests"))

from studio import visual  # noqa: E402
from studio.annotations import AnnotationError, load_annotations, validate  # noqa: E402
from studio.camera import camera_issues, has_position, in_occluder  # noqa: E402
from studio.common import RENDER_VERSION, TOOL_VERSION, Logger, file_identity, read_json, write_json  # noqa: E402
from studio.contact import PHOTO_TILE_H, PHOTO_TILE_W, photo_sheet  # noqa: E402
from studio.duplicates import find_duplicates  # noqa: E402
from studio.renders import find_render, same_video  # noqa: E402
from studio.sources import resolution_outliers, sector_profile  # noqa: E402

FX = ROOT / "tests" / "fixtures" / "annotations_legacy_v032.json"


def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True, stdin=subprocess.DEVNULL)


def studio(*args, cwd=None):
    return subprocess.run([sys.executable, str(ROOT / "run_studio.py"), *[str(a) for a in args]], cwd=cwd,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)


def add_exif_orientation(path: Path, orient: int) -> None:
    d = path.read_bytes()
    tiff = (b"II*\x00" + struct.pack("<I", 8) + struct.pack("<H", 1) + struct.pack("<HHI", 0x0112, 3, 1)
            + struct.pack("<HH", orient, 0) + struct.pack("<I", 0))
    payload = b"Exif\x00\x00" + tiff
    path.write_bytes(d[:2] + b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload + d[2:])


def rgb(path: Path) -> tuple[bytes, int, int]:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    w, h = (int(x) for x in r.stdout.strip().split(",")[:2])
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True).stdout
    return raw, w, h


def content_bbox(raw: bytes, w: int, x0: int, y0: int, tw: int, th: int, thr: int = 40):
    """Bounding box of non-black pixels inside one tile (label box top-left is excluded by skipping y < 26)."""
    xs, ys = [], []
    for y in range(y0 + 26, y0 + th):
        for x in range(x0, x0 + tw, 2):
            i = (y * w + x) * 3
            if raw[i] + raw[i + 1] + raw[i + 2] > thr:
                xs.append(x - x0)
                ys.append(y - y0)
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


# --------------------------------------------------------------------------------------------------------- A
@requires_ffmpeg
class TestPhotoSheet(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="studio_a032_"))
        self.src = self.tmp / "src"
        self.src.mkdir()
        self.log = Logger(None)

    def tearDown(self):
        rmtree_all(self.tmp)

    def _img(self, name, w, h, color, fmt=None):
        vf = f"drawbox=x=0:y=0:w={w}:h={h}:color=white:t=6"
        args = ["-f", "lavfi", "-i", f"color=c={color}:s={w}x{h}", "-vf", vf, "-frames:v", "1"]
        if fmt:
            args += ["-pix_fmt", fmt]
        ff(*args, str(self.src / name))
        return {"id": Path(name).stem, "type": "image", "probe_status": "ok", "path": name, "kind": "photo"}

    def test_A1_mixed_formats_all_tiles_whole_content(self):
        recs = [self._img("land.jpg", 800, 600, "red"), self._img("port.jpg", 600, 900, "green"),
                self._img("pano.jpg", 4000, 800, "blue"), self._img("rgba.png", 500, 500, "yellow", "rgba"),
                self._img("small.jpg", 120, 90, "magenta"), self._img("eq.jpg", 2000, 1000, "cyan")]
        recs[-1]["kind"] = "photo_360"
        info = photo_sheet({"source_dir": str(self.src), "media": recs}, self.tmp / "photos.jpg", self.log)
        self.assertEqual(info["sheets"], ["photos.jpg"])
        self.assertEqual(len(info["photos"]), 6)
        raw, w, h = rgb(self.tmp / "photos.jpg")
        self.assertEqual((w, h), (6 * PHOTO_TILE_W, PHOTO_TILE_H))  # 6 tiles in one row - the old bug kept 1
        for k, r in enumerate(recs):
            bb = content_bbox(raw, w, k * PHOTO_TILE_W, 0, PHOTO_TILE_W, PHOTO_TILE_H)
            self.assertIsNotNone(bb, f"dlaždice {r['id']} je prázdná")
        # whole photo, no crop: the content box keeps the aspect ratio of the source (panorama 5:1 -> 400x80)
        x0, y0, x1, y1 = content_bbox(raw, w, 2 * PHOTO_TILE_W, 0, PHOTO_TILE_W, PHOTO_TILE_H)
        self.assertGreater(x1 - x0, 380)
        self.assertLess(y1 - y0, 100)

    def test_A2_exif_orientation_upright(self):
        r = self._img("rot.jpg", 800, 400, "red")
        add_exif_orientation(self.src / "rot.jpg", 6)  # stored landscape, displayed portrait
        info = photo_sheet({"source_dir": str(self.src), "media": [r, self._img("n.jpg", 800, 400, "blue")]},
                           self.tmp / "p.jpg", self.log)
        raw, w, h = rgb(self.tmp / info["sheets"][0])
        x0, y0, x1, y1 = content_bbox(raw, w, 0, 0, PHOTO_TILE_W, PHOTO_TILE_H)
        self.assertGreater(y1 - y0 + 26, x1 - x0, "fotka s EXIF orientací 6 má být na výšku")
        x0, y0, x1, y1 = content_bbox(raw, w, PHOTO_TILE_W, 0, PHOTO_TILE_W, PHOTO_TILE_H)
        self.assertGreater(x1 - x0, y1 - y0)

    def test_A3_many_photos_pages_count_and_index(self):
        recs = []
        for i in range(40):
            ff("-f", "lavfi", "-i", f"color=c=0x{(i * 6) % 256:02x}8040:s=160x120", "-frames:v", "1",
               str(self.src / f"p{i:02d}.jpg"))
            recs.append({"id": f"p{i:02d}", "type": "image", "probe_status": "ok", "path": f"p{i:02d}.jpg"})
        info = photo_sheet({"source_dir": str(self.src), "media": recs}, self.tmp / "photos.jpg", self.log)
        self.assertEqual(info["sheets"], ["photos.jpg", "photos_p02.jpg"])
        self.assertEqual(len(info["photos"]), 40)
        self.assertEqual(info["photos"]["p39"], {"sheet": "photos_p02.jpg", "cell": [1, 4], "kind": None, "decoded": True})
        _, w, h = rgb(self.tmp / "photos.jpg")
        self.assertEqual((w, h), (6 * PHOTO_TILE_W, 6 * PHOTO_TILE_H))
        _, w, h = rgb(self.tmp / "photos_p02.jpg")
        self.assertEqual((w, h), (4 * PHOTO_TILE_W, PHOTO_TILE_H))

    def test_A4_undecodable_photo_gets_placeholder_not_silent_loss(self):
        r1 = self._img("ok.jpg", 400, 300, "red")
        (self.src / "bad.jpg").write_bytes(b"\xff\xd8not a jpeg")
        r2 = {"id": "bad", "type": "image", "probe_status": "ok", "path": "bad.jpg"}
        info = photo_sheet({"source_dir": str(self.src), "media": [r1, r2]}, self.tmp / "p.jpg", self.log)
        self.assertEqual(info["failed"], ["bad"])
        self.assertFalse(info["photos"]["bad"]["decoded"])
        _, w, _ = rgb(self.tmp / "p.jpg")
        self.assertEqual(w, 2 * PHOTO_TILE_W)


# --------------------------------------------------------------------------------------------------------- B
class TestAnnotationValidation(unittest.TestCase):
    def test_B1_t04_route_as_text_is_an_error_with_all_parts(self):
        ann = {"trip": {"route": "údolí – vrchol, 30,5 km"}}
        errs, _ = validate(ann)
        self.assertEqual(len(errs), 1)
        e = errs[0]
        self.assertEqual(e["field"], "trip.route")  # P4.1: expected object, found text - by message id
        self.assertEqual((e["expected"].id, e["actual"].id), ("annotations.type.object", "annotations.type.text"))
        self.assertIn("distance_km", e["example"])

    def test_B2_all_errors_at_once_and_report_has_file_field_types_example(self):
        ann = {"trip": {"route": "x"}, "leitmotifs": "cross",
               "media": {"m1": {"occluders": [{"yaw": "150..-150"}], "travel_yaw": "vpřed", "cues": "poles"}},
               "clips": {"m1@3.0": {"aesthetic": "4", "story": 7, "subject": 12, "subject_box": [0.1, 0.2, 0.8],
                                    "climax": "yes", "look": {"dir": 3},
                                    "views_considered": [{"yaw": "90"}]}}}
        errs, _ = validate(ann)
        fields = {e["field"] for e in errs}
        for f in ("trip.route", "leitmotifs", 'media["m1"].occluders[0].yaw', 'media["m1"].travel_yaw',
                  'media["m1"].cues', 'clips["m1@3.0"].aesthetic', 'clips["m1@3.0"].story', 'clips["m1@3.0"].subject',
                  'clips["m1@3.0"].subject_box', 'clips["m1@3.0"].climax', 'clips["m1@3.0"].look.dir',
                  'clips["m1@3.0"].views_considered[0].yaw'):
            self.assertIn(f, fields)
        tmp = Path(tempfile.mkdtemp(prefix="studio_b032_"))
        try:
            p = tmp / "annotations.json"
            write_json(p, ann)
            with self.assertRaises(AnnotationError) as cm:
                load_annotations(p)
            msg = str(cm.exception)
            self.assertIn(str(p), msg)
            from _support import tr  # P4.1: the report in the CLI language
            self.assertIn(tr("annotations.report.title", path=p), msg)
            n_story = next(i for i, x in enumerate(errs, 1) if x["field"] == 'clips["m1@3.0"].story')
            self.assertIn(tr("annotations.report.error_note", i=n_story, field='clips["m1@3.0"].story',
                             expected=tr("annotations.expect.number_range", lo=0, hi=5),
                             actual=tr("annotations.type.number"), value="7", note=tr("annotations.note.out_of_range")),
                          msg)  # expected a number 0-5, found the number 7
            n_aest = next(i for i, x in enumerate(errs, 1) if x["field"] == 'clips["m1@3.0"].aesthetic')
            self.assertIn(tr("annotations.report.error", i=n_aest, field='clips["m1@3.0"].aesthetic',
                             expected=tr("annotations.type.number"), actual=tr("annotations.type.text"), value='"4"'),
                          msg)  # found the text "4"
            self.assertIn(tr("annotations.report.example", example="").rstrip(), msg)
            self.assertEqual(len(cm.exception.errors), len(errs))
        finally:
            rmtree_all(tmp)

    def test_B3_older_valid_formats_stay_valid(self):
        fx = json.loads(FX.read_text(encoding="utf-8"))
        errs, warns = validate(fx)
        self.assertEqual(errs, [])
        self.assertIn("annotations.warn.subject_words", [w["msg_id"] for w in warns])  # verbal description only
        self.assertIn("annotations.warn.region_no_yaw", [w["msg_id"] for w in warns])  # region without yaw

    def test_B3b_real_project_annotations_have_no_errors(self):
        from _support import SKIP_B_PROJECTS, private_projects_dir
        root = private_projects_dir()  # P2: no fixed drive - OAS_PROJECTS_DIR / studio_config.json / sibling folder
        files = [p for p in root.glob("*/analysis/annotations.json")] if root else []
        if not files:
            self.skipTest(SKIP_B_PROJECTS)
        for p in files:
            errs, _ = validate(read_json(p))
            self.assertEqual(errs, [], f"{p}: {errs[:2]}")

    def test_B4_no_silent_changes(self):
        ann = {"trip": {"route": "x"}, "clips": {"a@1": {"aesthetic": "4", "subject": "turista"}}}
        before = copy.deepcopy(ann)
        validate(ann)
        self.assertEqual(ann, before)

    def test_B5_commands_stop_with_report_and_file_untouched(self):
        from test_generalization import _fake_project
        tmp = Path(tempfile.mkdtemp(prefix="studio_b5_"))
        try:
            p = _fake_project(tmp, [{"id": "s1", "kind": "flat", "media_id": "v", "source_in_s": 0, "source_out_s": 3,
                                     "view_class": "landscape"}],
                              [{"id": "v", "type": "video", "kind": "video_flat", "duration_s": 10,
                                "capture_time": "2025-01-13T10:00:00"}],
                              ann={"trip": {"route": "30 km"}, "clips": {"v@0.0": {"subject": {"yaw": "vlevo"}}}})
            ap = p / "analysis" / "annotations.json"
            raw = ap.read_bytes()
            for cmd in (["context", p], ["review", p], ["validate", p, "--annotations"]):
                r = studio(*cmd)
                self.assertEqual(r.returncode, 2, r.stderr[-500:])
                self.assertIn(_tr("annotations.report.title", path=ap), r.stderr)  # invalid annotations
                self.assertIn("trip.route", r.stderr)
                self.assertIn('clips["v@0.0"].subject.yaw', r.stderr)
                self.assertNotIn("Traceback", r.stderr)
            self.assertEqual(ap.read_bytes(), raw)
            write_json(ap, {"trip": {"route": {"distance_km": 30}}, "clips": {"v@0.0": {"subject": "turista"}}})
            r = studio("validate", p, "--annotations")
            self.assertEqual(r.returncode, 0, r.stderr)
            import re
            self.assertRegex(r.stdout, re.escape(tr("cli.validate.annotations_ok", path=ap, n=999)).replace("999", r"\d+"))
        finally:
            rmtree_all(tmp)

    def test_B6_subject_in_words_containing_yaw_does_not_crash(self):
        """T04: review crashed (TypeError) - the words happened to contain 'yaw'."""
        self.assertFalse(has_position("kamarádka sestupuje, yaw asi 178"))
        self.assertFalse(has_position({"yaw": "178"}))
        self.assertTrue(has_position({"yaw": -80, "pitch": 4}))
        c = {"id": "s1", "kind": "360", "_dur": 3.0, "view_class": "person_front",
             "camera_keyframes": [{"t_s": 0, "yaw": 0, "pitch": 0, "hfov": 90}]}
        from studio.camera import analyze_motion
        from studio.profiles import activity_profile
        cam = activity_profile("hiking")["camera"]
        m = analyze_motion(c["camera_keyframes"], 3.0, cam)
        camera_issues(c, m, cam, "16:9", None, None, "kamarádka sestupuje, yaw asi 178")
        self.assertFalse(in_occluder(10, 0, {"what": "ruce", "t": [52, 72]}))


# --------------------------------------------------------------------------------------------------------- C
@requires_ffmpeg
class TestRenderIdentity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="studio_c032_"))
        src = cls.tmp / "zdroj"
        src.mkdir()
        ff("-f", "lavfi", "-i", "testsrc=s=800x600", "-frames:v", "1", str(src / "IMG_20250101_101000.jpg"))
        ff("-f", "lavfi", "-i", "color=c=green:s=800x600", "-frames:v", "1", str(src / "IMG_20250101_101500.jpg"))
        p = cls.p = cls.tmp / "proj"
        (p / "music").mkdir(parents=True)
        ff("-f", "lavfi", "-i", "sine=f=440:d=6", str(p / "music" / "song.mp3"))
        write_json(p / "project.json", {"source_dir": str(src), "output_dir": str(p / "output"), "target_duration_s": 3})
        from studio.ingest import ingest
        media = ingest(src, p, Logger(None))
        cls.ids = [m["id"] for m in media["media"]]
        cls._shots(1.5)
        r = studio("build-timeline", p)
        assert r.returncode == 0, r.stderr
        r = studio("render", p, "--profile", "preview")
        assert r.returncode == 0, r.stderr[-800:]
        cls._shots(1.2)
        r = studio("build-timeline", p)
        assert r.returncode == 0, r.stderr
        r = studio("render", p, "--profile", "preview")
        assert r.returncode == 0, r.stderr[-800:]

    @classmethod
    def _shots(cls, d2):
        write_json(cls.p / "analysis" / "shots.json", {
            "fps": 25, "width": 320, "height": 180, "music": {"path": "music/song.mp3", "source_in_s": 0},
            "shots": [{"id": "p1", "kind": "photo", "media_id": cls.ids[0], "duration_s": 1.5, "view_class": "photo"},
                      {"id": "p2", "kind": "photo", "media_id": cls.ids[1], "duration_s": d2, "view_class": "photo"}]})

    @classmethod
    def tearDownClass(cls):
        for f in cls.tmp.rglob("timeline.json"):
            os.chmod(f, stat.S_IWRITE | stat.S_IREAD)
        rmtree_all(cls.tmp)

    def test_C1_manifest_snapshot_versions_params(self):
        v1, v2 = self.p / "output" / "preview.mp4", self.p / "output" / "preview_v2.mp4"
        self.assertTrue(v1.exists() and v2.exists())  # a render never overwrites an earlier one
        m1, m2 = find_render(self.p, v1), find_render(self.p, v2)
        self.assertNotEqual(m1["render_id"], m2["render_id"])
        snap = Path(m1["timeline"]["snapshot"])
        self.assertFalse(os.access(snap, os.W_OK), "snímek timeline má být jen pro čtení")
        self.assertAlmostEqual(read_json(snap)["duration_s"], 3.0, places=2)
        self.assertLess(read_json(Path(m2["timeline"]["snapshot"]))["duration_s"], 2.9)  # second shot shortened
        self.assertNotEqual(m1["timeline"]["sha256"], m2["timeline"]["sha256"])
        self.assertEqual((m1["tool_version"], m1["render_version"]), (TOOL_VERSION, RENDER_VERSION))
        self.assertEqual(RENDER_VERSION, "0.2.1")  # 0.3.2 does not touch the render engine / cache
        self.assertTrue(m1["video"]["fingerprint"].startswith(("fp1:", "sha256:")))
        for k in ("profile", "encoder", "preset", "crf", "size", "fps", "loudness"):
            self.assertIn(k, m1["params"])
        self.assertEqual(read_json(self.p / "render" / "render_preview.json")["render_id"], m2["render_id"])

    def test_C2_qa_uses_the_render_snapshot_not_current_timeline(self):
        from studio.qa import qa
        v1 = self.p / "output" / "preview.mp4"
        r = qa(self.p, v1, Logger(None))
        self.assertEqual(r["render_id"], find_render(self.p, v1)["render_id"])
        self.assertEqual(r["timeline_source_id"], "qa.tl_source_snapshot")  # P4.1: render snapshot, by id
        self.assertEqual(r["timeline_source_params"]["render_id"], r["render_id"])
        self.assertIn(r["render_id"], r["timeline_source"])
        dur = next(c for c in r["checks"] if c["name"] == "duration_vs_timeline")
        self.assertEqual(dur["status"], "pass")
        r = qa(self.p, v1, Logger(None), timeline_path=self.p / "timeline.json")  # current = other render
        chk = next(c for c in r["checks"] if c["name"] == "timeline_matches_render")
        self.assertEqual((chk["status"], chk["severity"]), ("fail", "P1"))
        self.assertEqual(r["status_technical"], "NOT READY")

    def test_C3_pick_video_by_timeline_content_not_frame_size(self):
        from studio.cli import pick_qa_video
        v, why = pick_qa_video(self.p, "preview", None)
        self.assertEqual(v.name, "preview_v2.mp4")
        self.assertEqual(why.id, "cli.qa.why_identity")  # identical sha256 fingerprint
        snap1 = Path(find_render(self.p, self.p / "output" / "preview.mp4")["timeline"]["snapshot"])
        v, _ = pick_qa_video(self.p, "preview", snap1)
        self.assertEqual(v.name, "preview.mp4")
        other = self.tmp / "other_timeline.json"
        tl = read_json(self.p / "timeline.json")
        tl["clips"][0]["duration_s"] = 1.0  # same frame size, different timeline
        write_json(other, tl)
        with self.assertRaises(SystemExit):
            pick_qa_video(self.p, "preview", other)

    def test_C4_rename_keeps_sheets_checks_and_render(self):
        from studio.frames import dense_sheet
        src = self.p / "output" / "preview_v2.mp4"
        work = self.tmp / "c4"
        work.mkdir()
        v = work / "preview_v2.mp4"
        shutil.copy2(src, v)  # a copy (new mtime) is identified by content
        self.assertIsNotNone(find_render(self.p, v))
        res = dense_sheet(src, 0.5, out=self.p / "qa" / "c4_frames.jpg")
        renamed = self.p / "output" / "film_final_c4.mp4"
        os.replace(src, renamed)
        try:
            self.assertIsNotNone(find_render(self.p, renamed))
            rec = visual.record(self.p, renamed, [res["pages"][0]], "ok",
                                "0–1,5 s testovací obrazec, 1,5–2,7 s zelená plocha, bez vad na okrajích")
            self.assertTrue(rec.get("render_id"))
            st = visual.status(self.p, renamed)
            self.assertTrue(st["sheet_created"] and st["assessed"] and st["final_checked"])
            links = find_render(self.p, renamed)["links"]
            self.assertTrue(links["sheets"] and links["visual_checks"])
        finally:
            os.replace(renamed, src)

    def test_C5_identity_needs_content_not_only_size(self):
        a = {"path": "x/a.mp4", "size": 10, "mtime_ns": 1, "fingerprint": "fp1:10:aa"}
        self.assertTrue(same_video(a, dict(a, path="x/b.mp4", mtime_ns=5)))
        self.assertFalse(same_video(a, dict(a, path="x/b.mp4", fingerprint="fp1:10:bb")))
        self.assertFalse(same_video({"path": "a", "size": 10, "mtime_ns": 1}, {"path": "b", "size": 10, "mtime_ns": 1}))

    def test_C6_legacy_video_without_manifest_falls_back_with_note(self):
        from studio.qa import qa
        legacy = self.p / "output" / "preview_legacy.mp4"
        ff("-f", "lavfi", "-i", "testsrc=s=160x90:d=1", "-f", "lavfi", "-i", "sine=d=1", "-shortest",
           "-c:a", "aac", "-ar", "48000", "-ac", "2", str(legacy))
        try:
            self.assertIsNone(find_render(self.p, legacy))
            r = qa(self.p, legacy, Logger(None))
            self.assertIsNone(r["render_id"])
            self.assertTrue(any("manifest" in x for x in r["limitations"]))
        finally:
            legacy.unlink()
            for f in (self.p / "qa").glob("*legacy*"):
                f.unlink()

    def test_C7_segment_cache_reused(self):
        m1 = find_render(self.p, self.p / "output" / "preview.mp4")
        m2 = find_render(self.p, self.p / "output" / "preview_v2.mp4")
        self.assertEqual(m1["segments"][0], m2["segments"][0])  # unchanged first shot -> same cached segment


# --------------------------------------------------------------------------------------------------------- D
@requires_ffmpeg
class TestDuplicates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="studio_d032_"))
        s = cls.src = cls.tmp / "src"
        s.mkdir()
        ff("-f", "lavfi", "-i", "testsrc2=s=320x160:r=30:d=2", "-c:v", "libx264", str(s / "VID_20250101_100000_00_001.mp4"))
        ff("-i", str(s / "VID_20250101_100000_00_001.mp4"), "-vf", "fps=30000/1001", "-c:v", "libx264", "-crf", "30",
           str(s / "20250101_100000_001.mp4"))  # another export of the same recording
        ff("-f", "lavfi", "-i", "mandelbrot=s=320x160:r=30", "-t", "2", "-c:v", "libx264",
           str(s / "VID_20250101_100000_00_002.mp4"))  # a second camera, same second
        shutil.copyfile(s / "VID_20250101_100000_00_001.mp4", s / "VID_20250101_120000_00_009.mp4")  # identical copy
        ff("-f", "lavfi", "-i", "testsrc2=s=800x600", "-frames:v", "1", str(s / "IMG_20250101_110000.jpg"))
        ff("-i", str(s / "IMG_20250101_110000.jpg"), "-vf", "scale=640:480,eq=brightness=0.06", str(s / "IMG_20250101_110001.jpg"))
        cls.before = {p.name: file_identity(p) for p in s.iterdir()}
        from studio.ingest import ingest
        p = cls.tmp / "proj"
        write_json(p / "project.json", {"source_dir": str(s), "output_dir": str(p / "output"), "target_duration_s": 10})
        cls.media = ingest(s, p, Logger(None))
        cls.by = {m["id"]: m for m in cls.media["media"]}

    @classmethod
    def tearDownClass(cls):
        rmtree_all(cls.tmp)

    def tier(self, a, b):
        return next((d["tier"] for d in self.media["duplicates"] if {d["a"], d["b"]} == {a, b}), None)

    def test_D1_identical_copy_is_certain(self):
        self.assertEqual(self.tier("VID_20250101_100000_00_001", "VID_20250101_120000_00_009"), "certain")
        self.assertEqual(self.by["VID_20250101_120000_00_009"]["duplicate_of"], "VID_20250101_100000_00_001")

    def test_D2_other_export_is_probable_with_advice(self):
        d = next(d for d in self.media["duplicates"]
                 if {d["a"], d["b"]} == {"VID_20250101_100000_00_001", "20250101_100000_001"})
        self.assertEqual(d["tier"], "probable")
        self.assertLess(d["evidence"]["frame_diff"], 8)
        self.assertIn("id", d["prefer"])
        self.assertIn("20250101_100000_001", self.by["VID_20250101_100000_00_001"]["possible_duplicate_of"])

    def test_D3_second_camera_same_time_is_not_a_duplicate(self):
        self.assertEqual(self.tier("VID_20250101_100000_00_001", "VID_20250101_100000_00_002"), "same_time")
        self.assertNotIn("possible_duplicate_of", self.by["VID_20250101_100000_00_002"])

    def test_D4_similar_photo_is_only_visual_similarity(self):
        self.assertEqual(self.tier("IMG_20250101_110000", "IMG_20250101_110001"), "similar")

    def test_D5_nothing_excluded_and_sources_untouched(self):
        self.assertFalse(any(m.get("exclude") for m in self.media["media"]))
        self.assertEqual({p.name: file_identity(p) for p in self.src.iterdir()}, self.before)
        self.assertIn("duplicates.nothing_excluded", [x["id"] for x in self.media["source_warnings_ids"]])  # P4.1


# --------------------------------------------------------------------------------------------------------- E
class TestIncomplete360(unittest.TestCase):
    def _m(self, i, w, h, kind="video_360"):
        return {"id": i, "kind": kind, "type": "video", "dimensions": [w, h]}

    def test_E1_lower_resolution_is_a_warning_signal(self):
        media = {"media": [self._m("a", 7680, 3840), self._m("b", 7680, 3840), self._m("c", 7680, 3840),
                           self._m("d", 2880, 1440), self._m("f", 1920, 1080, "video_flat")]}
        w = resolution_outliers(media)
        self.assertEqual([x["id"] for x in w], ["d"])
        rec = media["media"][3]
        self.assertEqual(rec["projection_warning"]["code"], "resolution_outlier")
        self.assertEqual(rec["projection_warning"]["msg_id"], "sources.resolution_outlier")  # a signal, NOT a proof
        self.assertEqual(rec["projection_warning"]["msg"], tr("sources.resolution_outlier",
                                                               **rec["projection_warning"]["msg_params"]))
        self.assertNotIn("exclude", rec)
        self.assertNotIn("occluders", rec)  # camera directions are never restricted by this signal

    def test_E2_no_typical_resolution_no_warning(self):
        self.assertEqual(resolution_outliers({"media": [self._m("a", 7680, 3840), self._m("b", 2880, 1440)]}), [])
        self.assertEqual(resolution_outliers({"media": [self._m("a", 7680, 3840), self._m("b", 5760, 2880),
                                                        self._m("c", 2880, 1440)]}), [])

    @requires_ffmpeg
    def test_E3_sector_profile_separates_smeared_half(self):
        tmp = Path(tempfile.mkdtemp(prefix="studio_e032_"))
        try:
            sharp, smear = tmp / "sharp.png", tmp / "smear.png"
            ff("-f", "lavfi", "-i", "nullsrc=s=1440x720,geq=random(1)*255:128:128", "-frames:v", "1", str(sharp))
            ff("-i", str(sharp), "-filter_complex",
               "[0:v]split[a][b];[b]crop=720:720:0:0,avgblur=sizeX=40:sizeY=1[l];[a][l]overlay=0:0", "-frames:v", "1",
               str(smear))
            ps, pm = sector_profile(sharp, None), sector_profile(smear, None)
            self.assertIn("experimental", ps["status"])
            self.assertGreater(pm["spread"], ps["spread"] * 2)
        finally:
            rmtree_all(tmp)


if __name__ == "__main__":
    unittest.main()
