"""P5 - findings of the practical agent tests in a clean public installation (category [A], synthetic)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from _support import rmtree_all  # noqa: E402
from studio import i18n  # noqa: E402
from studio.review import review_timeline  # noqa: E402


class TestReviewOfAnInvalidTimeline(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="oas_p5_"))

    def tearDown(self):
        rmtree_all(self.tmp)

    def test_G01_360_clip_without_keyframes_gives_a_message_not_a_crash(self):
        """The clean installation test wrote a 360 clip with `camera` instead of `camera_keyframes`: review ended
        with a KeyError traceback. It now names the clips and points to `validate` (exit with a message)."""
        tl = {"schema_version": "0.1", "fps": 30, "width": 1920, "height": 1080, "duration_s": 3.0, "clips": [
            {"id": "c1", "kind": "360", "media_id": "m1", "source_in_s": 0, "source_out_s": 3, "timeline_start_s": 0,
             "camera": {"yaw": 30}}]}
        (self.tmp / "timeline.json").write_text(json.dumps(tl), encoding="utf-8")
        with self.assertRaises(SystemExit) as e:
            review_timeline(self.tmp, write=False)
        text = str(e.exception.code)
        self.assertIn("c1", text)
        self.assertIn("validate", text)
        self.assertEqual(i18n.fields(i18n.tl("en", "review.no_keyframes")),
                         i18n.fields(i18n.tl("cs", "review.no_keyframes")))


class TestBuildTimelineFlatFit(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="oas_p5_"))

    def tearDown(self):
        rmtree_all(self.tmp)

    def test_G02_flat_shot_with_fit_keeps_its_source_times(self):
        """Found by Claude Code in the clean installation test (studio/build.py): a flat shot with `fit` got the
        fit INSTEAD of source_in_s / source_out_s / audio_gain_db, so the built timeline was invalid."""
        from studio.build import build_timeline
        from studio.timeline import validate
        shots = {"fps": 30, "width": 1920, "height": 1080, "shots": [
            {"id": "f1", "kind": "flat", "media_id": "v1", "src_in": 1.0, "duration_s": 2.0, "fit": "blur"},
            {"id": "f2", "kind": "flat", "media_id": "v1", "src_in": 4.0, "duration_s": 2.0}]}
        sp = self.tmp / "shots.json"
        sp.write_text(json.dumps(shots), encoding="utf-8")
        tl = build_timeline(self.tmp, sp)
        c1, c2 = tl["clips"]
        self.assertEqual((c1["fit"], c1["source_in_s"], c1["source_out_s"]), ("blur", 1.0, 3.0))
        self.assertIn("audio_gain_db", c1)
        self.assertNotIn("fit", c2)
        self.assertEqual(set(c1) - {"fit"}, set(c2))  # otherwise the same clip fields as a flat shot without fit
        (self.tmp / "v.mp4").write_bytes(b"")
        media = {"source_dir": str(self.tmp), "media": [{"id": "v1", "type": "video", "path": "v.mp4",
                                                         "duration_s": 10.0, "probe_status": "ok"}]}
        tl.pop("_written", None)
        self.assertEqual([e for e in validate(tl, media) if "f1" in e], [])


if __name__ == "__main__":
    unittest.main()
