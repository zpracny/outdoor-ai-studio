"""Tests: python -m unittest discover -s tests -v   (run from the tool folder)

Unit tests are fast. TestPipeline generates synthetic media (Unicode path with spaces, a corrupted
file, a 2:1 "360" clip, a photo), then runs ingest -> timeline -> render preview -> QA for real."""
from __future__ import annotations

import json
import math
import shutil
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

from studio.common import Logger, fingerprint, vfov_from_hfov, write_json  # noqa: E402
from studio.ingest import _parse_tiff, ingest, verify_originals  # noqa: E402
from studio.render import render  # noqa: E402
from studio.timeline import camera_at, norm_yaw, validate, yaw_delta  # noqa: E402
from studio.qa import qa  # noqa: E402


class TestCamera(unittest.TestCase):
    def test_norm(self):
        self.assertEqual(norm_yaw(180), -180)
        self.assertEqual(norm_yaw(190), -170)
        self.assertEqual(norm_yaw(-190), 170)

    def test_shortest_path_across_seam(self):
        self.assertAlmostEqual(yaw_delta(170, -170), 20)
        self.assertAlmostEqual(yaw_delta(-170, 170), -20)
        kfs = [{"t_s": 0, "yaw": 170}, {"t_s": 2, "yaw": -170, "ease": "linear"}]
        self.assertAlmostEqual(camera_at(kfs, 1)["yaw"], -180)  # passes through the seam, not through 0
        for i in range(21):  # never jumps more than 2 deg per step
            if i:
                d = abs(yaw_delta(camera_at(kfs, (i - 1) / 10)["yaw"], camera_at(kfs, i / 10)["yaw"]))
                self.assertLess(d, 2.01)

    def test_forced_direction_180(self):
        kfs = [{"t_s": 0, "yaw": 0}, {"t_s": 2, "yaw": 180, "yaw_path": "ccw", "ease": "linear"}]
        self.assertAlmostEqual(camera_at(kfs, 1)["yaw"], -90)
        kfs[1]["yaw_path"] = "cw"
        self.assertAlmostEqual(camera_at(kfs, 1)["yaw"], 90)

    def test_ease_endpoints_and_hold(self):
        kfs = [{"t_s": 1, "yaw": 0, "hfov": 80}, {"t_s": 3, "yaw": 90, "hfov": 100}]
        self.assertEqual(camera_at(kfs, 0)["yaw"], 0)
        self.assertEqual(camera_at(kfs, 5)["yaw"], 90)
        self.assertAlmostEqual(camera_at(kfs, 2)["hfov"], 90)

    def test_vfov(self):
        self.assertAlmostEqual(vfov_from_hfov(90, 1920, 1080), 58.7155, places=3)
        self.assertAlmostEqual(vfov_from_hfov(90, 1080, 1080), 90, places=6)
        self.assertGreater(vfov_from_hfov(60, 1080, 1920), 60)


class TestExif(unittest.TestCase):
    def test_parse(self):
        # little-endian TIFF: IFD0 {Orientation=6, ExifIFD ptr}, ExifIFD {DateTimeOriginal}
        dt = b"2026:05:22 09:32:34\x00"
        ifd0_off, exif_off = 8, 8 + 2 + 2 * 12 + 4
        data_off = exif_off + 2 + 12 + 4
        t = b"II*\x00" + struct.pack("<I", ifd0_off)
        t += struct.pack("<H", 2) + struct.pack("<HHIHH", 0x0112, 3, 1, 6, 0)
        t += struct.pack("<HHII", 0x8769, 4, 1, exif_off) + struct.pack("<I", 0)
        t += struct.pack("<H", 1) + struct.pack("<HHII", 0x9003, 2, len(dt), data_off) + struct.pack("<I", 0)
        t += dt
        r = _parse_tiff(t)
        self.assertEqual(r["orientation"], 6)
        self.assertEqual(r["datetime_original"], "2026:05:22 09:32:34")


def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


@requires_ffmpeg
class TestPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="studio_test_"))
        cls.src = cls.tmp / "zdroj ěščřžýáíé mezera"
        cls.src.mkdir()
        ff("-f", "lavfi", "-i", "testsrc2=s=1024x512:r=30000/1001:d=6", "-f", "lavfi", "-i",
           "sine=f=440:d=6:sample_rate=48000", "-ac", "2", "-c:v", "libx264", "-c:a", "aac", "-shortest",
           str(cls.src / "VID_20250131_091141_00_001 jízda.mp4"))
        ff("-f", "lavfi", "-i", "testsrc=s=800x600", "-frames:v", "1", str(cls.src / "20250131_093234 foto.jpg"))
        (cls.src / "poškozené.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42garbage" * 10)
        (cls.src / "poznámka.txt").write_text("x", encoding="utf-8")
        cls.proj = cls.tmp / "projekt"
        cls.log = Logger(cls.proj / "logs" / "test.log")
        cls.before = {p.name: fingerprint(p) for p in cls.src.iterdir()}

    @classmethod
    def tearDownClass(cls):
        rmtree_all(cls.tmp)

    def test_full(self):
        write_json(self.proj / "project.json", {"source_dir": str(self.src), "output_dir": str(self.proj / "output"),
                                                "target_duration_s": 7})
        media = ingest(self.src, self.proj, self.log)
        st = {Path(m["path"]).name: m["probe_status"] for m in media["media"]}
        self.assertEqual(st["poškozené.mp4"], "error")
        self.assertEqual(st["poznámka.txt"], "unsupported")
        vid = next(m for m in media["media"] if m["type"] == "video" and m["probe_status"] == "ok")
        pho = next(m for m in media["media"] if m["type"] == "image")
        self.assertEqual(vid["projection"], "equirectangular")
        self.assertEqual(vid["projection_confidence"], "low")
        self.assertEqual(pho["capture_time"][:10], "2025-01-31")
        tl = {"schema_version": "0.1", "fps": 30, "width": 640, "height": 360, "duration_s": 7.0, "clips": [
            {"id": "c1", "kind": "360", "media_id": vid["id"], "source_in_s": 0.5, "source_out_s": 4.5,
             "timeline_start_s": 0, "camera_keyframes": [{"t_s": 0, "yaw": 150, "hfov": 90},
                                                         {"t_s": 3, "yaw": -150, "hfov": 80}]},
            {"id": "p1", "kind": "photo", "media_id": pho["id"], "duration_s": 3.0, "timeline_start_s": 4.0},
        ]}
        self.assertEqual(validate(tl, media), [])
        bad = json.loads(json.dumps(tl))
        bad["clips"][0]["source_out_s"] = 99
        bad["clips"][0]["camera_keyframes"][1]["yaw"] = math.nan
        bad["clips"][1]["timeline_start_s"] = 5
        self.assertGreaterEqual(len(validate(bad, media)), 3)
        write_json(self.proj / "timeline.json", tl)
        render(self.proj, "preview", self.log)
        out = self.proj / "output" / "preview.mp4"
        self.assertTrue(out.exists())
        r = qa(self.proj, out, self.log)
        status = {c["name"]: c["status"] for c in r["checks"]}
        for k in ("dimensions", "video_codec_h264", "audio_aac_48k_stereo", "fps", "duration_vs_timeline",
                  "full_decode", "originals_unchanged"):
            self.assertEqual(status[k], "pass", k)
        # resume: second render reuses all segments
        fp_first = fingerprint(out)
        rep = render(self.proj, "preview", self.log)
        self.assertEqual(len(rep["segments"]), 2)
        # a delivered output is never overwritten: the second render becomes preview_v2.mp4
        self.assertEqual(Path(rep["output"]).name, "preview_v2.mp4")
        self.assertEqual(fingerprint(out), fp_first)
        # regression: odd seek into a 29.97 fps source must still give exactly duration*fps frames
        tl2 = json.loads(json.dumps(tl))
        tl2["duration_s"] = 2.5
        tl2["clips"] = [dict(tl["clips"][0], source_in_s=1.37, source_out_s=3.87,
                             camera_keyframes=[{"t_s": 0, "yaw": 20, "hfov": 90}])]
        write_json(self.proj / "timeline.json", tl2)
        rep2 = render(self.proj, "preview", self.log)
        n = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                            "stream=nb_read_frames", "-of", "csv=p=0", rep2["output"]],
                           capture_output=True, text=True).stdout.strip()
        self.assertEqual(int(n), 75)
        after = {p.name: fingerprint(p) for p in self.src.iterdir()}
        self.assertEqual(self.before, after)
        self.assertTrue(all(v["ok"] for v in verify_originals(media)))


class TestGradeAndCrop(unittest.TestCase):
    """0.1.7: per-clip natural color correction and photo crop anchor."""

    def test_grade_filter(self):
        from studio.render import grade_filter
        self.assertEqual(grade_filter({}), [])
        self.assertEqual(grade_filter({"grade": {"saturation": 1.1, "brightness": -0.02}}),
                         ["eq=brightness=-0.0200:saturation=1.1000"])

    def test_grade_validation(self):
        from studio.timeline import grade_errors
        self.assertEqual(grade_errors({"contrast": 1.05, "gamma": 0.95}, "c"), [])
        self.assertEqual(len(grade_errors({"contrast": 2.0, "hue": 3}, "c")), 2)
        self.assertEqual(len(grade_errors("x", "c")), 1)

    def test_build_passes_fields(self):
        from studio.build import build_timeline
        tmp = Path(tempfile.mkdtemp())
        try:
            write_json(tmp / "shots.json", {"fps": 30, "bpm": 120, "shots": [
                {"id": "p", "kind": "photo", "media_id": "m", "beats": 4, "fit": "cover", "crop_y": 0.3,
                 "grade": {"contrast": 1.05}},
                {"id": "v", "kind": "360", "media_id": "n", "src_in": 1.0, "beats": 2,
                 "keyframes": [{"t_s": 0, "yaw": 0}]}]})
            tl = build_timeline(tmp, tmp / "shots.json")
            self.assertEqual(tl["clips"][0]["crop_y"], 0.3)
            self.assertEqual(tl["clips"][0]["grade"], {"contrast": 1.05})
            self.assertNotIn("grade", tl["clips"][1])
        finally:
            rmtree_all(tmp)


class TestV360Absolute(unittest.TestCase):
    """Regression: v360 accumulates yaw commands unless reset_rot=1 -> camera must stay absolute."""

    @requires_ffmpeg
    def test_no_accumulation(self):
        from studio.render import segment_args
        tmp = Path(tempfile.mkdtemp(prefix="studio_v360_"))
        try:
            src = tmp / "eq.mp4"  # static 2:1 picture -> any frame difference = camera drift
            ff("-f", "lavfi", "-i", "testsrc=s=1024x512:d=1", "-frames:v", "1", str(tmp / "eq.png"))
            ff("-loop", "1", "-framerate", "30", "-t", "3", "-i", str(tmp / "eq.png"), "-f", "lavfi", "-t", "3",
               "-i", "anullsrc=r=48000:cl=stereo", "-c:v", "libx264", "-c:a", "aac", "-pix_fmt", "yuv420p",
               str(src))
            c = {"id": "x", "kind": "360", "source_in_s": 0, "source_out_s": 2,
                 "camera_keyframes": [{"t_s": 0, "yaw": 30, "hfov": 90}, {"t_s": 2, "yaw": 31, "hfov": 90}]}
            args = segment_args(c, {"audio": {"codec": "aac"}}, src, 320, 180, 30.0, "preview", "x264",
                                tmp / "s.mp4", tmp, False, False)
            subprocess.run(args, cwd=tmp, check=True, capture_output=True)
            r = subprocess.run(["ffmpeg", "-v", "info", "-i", str(tmp / "s.mp4"), "-vf",
                                "select='eq(n\\,0)+eq(n\\,55)',split[a][b];[a]trim=end_frame=1[a0];"
                                "[b]trim=start_frame=1,setpts=PTS-STARTPTS[b1];[a0][b1]psnr", "-f", "null", "-"],
                               capture_output=True, text=True)
            import re
            m = re.search(r"average:([\d.inf]+)", r.stderr)
            self.assertIsNotNone(m, r.stderr[-500:])
            self.assertTrue(m.group(1) == "inf" or float(m.group(1)) > 22, f"camera drifted, PSNR {m.group(1)}")
        finally:
            rmtree_all(tmp)


class TestPhotoZoomSmooth(unittest.TestCase):
    """Regression: Ken Burns zoom must not pulse (integer scale/crop steps did, fixed in 0.1.5)."""

    @requires_ffmpeg
    def test_steady(self):
        import re
        import statistics
        from studio.render import segment_args
        tmp = Path(tempfile.mkdtemp(prefix="studio_kb_"))
        try:
            ff("-f", "lavfi", "-i", "testsrc2=s=1600x1200", "-frames:v", "1", str(tmp / "p.png"))
            c = {"id": "p", "kind": "photo", "duration_s": 2.0, "fit": "pad", "zoom": 0.05}
            args = segment_args(c, {"dimensions": [1600, 1200]}, tmp / "p.png", 640, 360, 30.0, "preview", "x264",
                                tmp / "s.mp4", tmp, False, False)
            args[args.index("-crf") + 1] = "10"
            subprocess.run(args, cwd=tmp, check=True, capture_output=True)
            subprocess.run(["ffmpeg", "-v", "error", "-i", "s.mp4", "-i", "s.mp4", "-filter_complex",
                            "[0:v]trim=start_frame=1,setpts=PTS-STARTPTS[a];[1:v]trim=end_frame=59,"
                            "setpts=PTS-STARTPTS[b];[a][b]ssim=stats_file=ssim.txt", "-f", "null", "-"],
                           cwd=tmp, check=True, capture_output=True)
            v = [float(re.search(r"All:([\d.]+)", ln).group(1)) for ln in open(tmp / "ssim.txt")]
            self.assertLess(statistics.stdev(v), 0.01, f"zoom pulses, SSIM stdev {statistics.stdev(v):.4f}")
        finally:
            rmtree_all(tmp)


class TestBuildAndBeats(unittest.TestCase):
    def test_beat_grid_no_drift(self):
        from studio.build import build_timeline
        tmp = Path(tempfile.mkdtemp(prefix="studio_build_"))
        try:
            shots = [{"id": f"s{i}", "kind": "photo", "media_id": "x", "beats": b} for i, b in enumerate([5, 7, 6, 9, 5])]
            (tmp / "shots.json").write_text(json.dumps({"fps": 30, "bpm": 126, "phase_s": 0.01, "shots": shots,
                                                        "music": {"path": "m.mp3", "start_beat": 8}}), encoding="utf-8")
            tl = build_timeline(tmp, tmp / "shots.json")
            beat = 60 / 126
            acc = 0
            for c, s in zip(tl["clips"], shots):
                self.assertAlmostEqual(c["timeline_start_s"], round(acc * beat * 30) / 30, places=6)
                acc += s["beats"]
                f = c["duration_s"] * 30
                self.assertLess(abs(f - round(f)), 1e-3)  # whole frames
            self.assertAlmostEqual(tl["duration_s"], round(32 * beat * 30) / 30, places=6)
            self.assertAlmostEqual(tl["audio_tracks"][0]["source_in_s"], 0.01 + 8 * beat, places=3)
        finally:
            rmtree_all(tmp)

    @requires_ffmpeg
    def test_tempo_detection(self):
        from studio.music import analyze
        tmp = Path(tempfile.mkdtemp(prefix="studio_beats_"))
        try:  # synthetic click track at 120 BPM, first click at 0.25 s
            ff("-f", "lavfi", "-i", "aevalsrc='if(lt(mod(t-0.25+10,0.5),0.03),sin(2*PI*1000*t),0)':s=44100:d=100",
               str(tmp / "c.wav"))
            r = analyze(tmp / "c.wav")
            self.assertAlmostEqual(r["bpm"], 120, delta=0.3)
            self.assertAlmostEqual(r["phase_s"] % 0.5, 0.25, delta=0.03)
        finally:
            rmtree_all(tmp)


if __name__ == "__main__":
    unittest.main()
