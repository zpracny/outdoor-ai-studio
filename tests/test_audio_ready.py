"""P5.1 - silent mix in the render, audio mode in technical QA, and the binding final gate `ready` ([C], synthetic).

Found in the P5 agent tests: a silent mix made the second loudnorm pass fail (measured_I=-inf), and an agent
assembled a "final" video outside `render` and called it finished although technical QA said NOT READY."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from _support import requires_ffmpeg, rmtree_all  # noqa: E402
from studio.common import Logger, write_json  # noqa: E402
from studio.frames import dense_sheet  # noqa: E402
from studio.ingest import ingest  # noqa: E402
from studio.qa import qa  # noqa: E402
from studio.render import measured_silence, render  # noqa: E402
from studio.timeline import validate  # noqa: E402
from studio import visual  # noqa: E402


def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


class TestMeasuredSilence(unittest.TestCase):
    def test_A01_classification_of_first_pass_values(self):
        ok = {"input_i": "-23.10", "input_tp": "-6.2", "input_lra": "3.1", "input_thresh": "-33.4", "target_offset": "0.4"}
        self.assertIs(measured_silence(ok), False)
        self.assertIs(measured_silence(dict(ok, input_i="-inf", input_tp="-inf", input_thresh="-inf")), True)
        self.assertIsNone(measured_silence(dict(ok, input_lra="nan")))
        self.assertIsNone(measured_silence(dict(ok, input_tp="abc")))
        self.assertIsNone(measured_silence({"input_i": "-20"}))

    def test_A02_audio_mode_validation(self):
        media = {"source_dir": ".", "media": []}
        base = {"schema_version": "0.1", "fps": 30, "width": 320, "height": 180, "clips": []}
        self.assertEqual(validate(dict(base, audio_mode="silent"), media), [])
        self.assertEqual(validate(dict(base, audio_mode="normal"), media), [])
        self.assertEqual([e.id for e in validate(dict(base, audio_mode="quiet"), media)], ["timeline.audio_mode"])
        bad = dict(base, audio_mode="silent", audio_tracks=[{"path": "m.wav"}])
        self.assertIn("timeline.audio_mode_tracks", [e.id for e in validate(bad, media)])


@requires_ffmpeg
class TestAudioModes(unittest.TestCase):
    """The five cases of P5.1 on small synthetic renders (preview 160x90)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="oas_p51_"))
        cls.src = cls.tmp / "source"
        cls.src.mkdir()
        ff("-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=4", "-f", "lavfi", "-i",
           "sine=f=440:d=4:sample_rate=48000", "-af", "volume=-20dB", "-ac", "2", "-c:v", "libx264", "-c:a", "aac",
           "-shortest", str(cls.src / "with_sound.mp4"))
        ff("-f", "lavfi", "-i", "testsrc=s=640x360:r=30:d=4", "-c:v", "libx264", "-an", str(cls.src / "no_audio.mp4"))
        cls.music = cls.tmp / "music.wav"
        ff("-f", "lavfi", "-i", "sine=f=220:d=10:sample_rate=48000", "-af", "volume=-12dB", "-ac", "2", str(cls.music))
        cls.media = None

    @classmethod
    def tearDownClass(cls):
        rmtree_all(cls.tmp)

    def _project(self, name: str, clips_media: list[str], tracks: bool, mode: str | None = None) -> tuple[Path, dict]:
        proj = self.tmp / name
        log = Logger(proj / "logs" / "test.log")
        write_json(proj / "project.json", {"source_dir": str(self.src), "output_dir": str(proj / "output")})
        media = ingest(self.src, proj, log)
        ids = {Path(m["path"]).name: m["id"] for m in media["media"]}
        clips, t = [], 0.0
        for i, name_ in enumerate(clips_media):
            clips.append({"id": f"c{i}", "kind": "flat", "media_id": ids[name_], "source_in_s": 0.5,
                          "source_out_s": 2.5, "timeline_start_s": t, "audio_gain_db": -6.0})
            t += 2.0
        tl = {"schema_version": "0.1", "fps": 30, "width": 320, "height": 180, "duration_s": t, "clips": clips,
              "audio_tracks": [{"path": str(self.music), "start_s": 0, "source_in_s": 1.0, "duration_s": t,
                                "gain_db": 0, "fade_in_s": 0.3, "fade_out_s": 0.5}] if tracks else []}
        if mode:
            tl["audio_mode"] = mode
        self.assertEqual(validate(tl, media), [])
        write_json(proj / "timeline.json", tl)
        rep = render(proj, "preview", log)
        res = qa(proj, Path(rep["output"]), log)
        return proj, {"render": rep, "qa": res, "checks": {c["name"]: c for c in res["checks"]}}

    def test_A03_music_only(self):
        _, r = self._project("music_only", ["no_audio.mp4", "no_audio.mp4"], tracks=True)
        self.assertEqual(r["render"]["audio"], {"mode": "normal", "loudnorm": "applied"})
        self.assertEqual(r["checks"]["loudness_integrated_-16_-14"]["status"], "pass")
        self.assertNotIn("no_unrequested_silence", r["checks"])

    def test_A04_original_sound_only(self):
        _, r = self._project("orig_only", ["with_sound.mp4", "with_sound.mp4"], tracks=False)
        self.assertEqual(r["render"]["audio"]["loudnorm"], "applied")
        self.assertEqual(r["checks"]["loudness_integrated_-16_-14"]["status"], "pass")
        self.assertEqual(r["checks"]["true_peak_max_-1"]["status"], "pass")

    def test_A05_music_and_original_sound(self):
        _, r = self._project("music_orig", ["with_sound.mp4", "no_audio.mp4"], tracks=True)
        self.assertEqual(r["render"]["audio"]["loudnorm"], "applied")
        self.assertEqual(r["checks"]["loudness_integrated_-16_-14"]["status"], "pass")

    def test_A06_deliberately_silent_film(self):
        """audio_mode silent: digital silence (no artificial sound), no loudnorm, QA judges the requested mode."""
        _, r = self._project("silent", ["with_sound.mp4", "with_sound.mp4"], tracks=False, mode="silent")
        self.assertEqual(r["render"]["audio"], {"mode": "silent", "loudnorm": "skipped_silent_mode"})
        self.assertIsNone(r["render"]["loudnorm_first_pass"])
        self.assertEqual(r["checks"]["audio_silent_as_requested"]["status"], "pass")
        self.assertEqual(r["checks"]["audio_aac_48k_stereo"]["status"], "pass")
        self.assertEqual(r["checks"]["av_duration_match"]["status"], "pass")
        self.assertNotIn("loudness_integrated_-16_-14", r["checks"])
        self.assertEqual(r["qa"]["status_technical"], "TECH PASS")

    def test_A07_source_without_audio_and_no_music(self):
        """Used to fail in the render (loudnorm measured_I=-inf). Now it renders; the unrequested silence is a
        P1 finding of technical QA (NOT READY) - the tool never adds a sound to pass the loudness check."""
        _, r = self._project("no_sound", ["no_audio.mp4", "no_audio.mp4"], tracks=False)
        self.assertEqual(r["render"]["audio"]["loudnorm"], "skipped_measured_silence")
        self.assertTrue(Path(r["render"]["output"]).exists())
        self.assertEqual(r["checks"]["no_unrequested_silence"]["status"], "fail")
        self.assertEqual(r["checks"]["no_unrequested_silence"]["severity"], "P1")
        self.assertEqual(r["qa"]["status_technical"], "NOT READY")


@requires_ffmpeg
class TestFinalGate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="oas_p51g_"))
        src = cls.tmp / "source"
        src.mkdir()
        ff("-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=5", "-f", "lavfi", "-i",
           "sine=f=440:d=5:sample_rate=48000", "-af", "volume=-20dB", "-ac", "2", "-c:v", "libx264", "-c:a", "aac",
           "-shortest", str(src / "clip.mp4"))
        cls.proj = cls.tmp / "proj"
        cls.log = Logger(cls.proj / "logs" / "test.log")
        write_json(cls.proj / "project.json", {"source_dir": str(src), "output_dir": str(cls.proj / "output")})
        media = ingest(src, cls.proj, cls.log)
        mid = media["media"][0]["id"]
        tl = {"schema_version": "0.1", "fps": 30, "width": 320, "height": 180, "duration_s": 4.0, "clips": [
            {"id": "a", "kind": "flat", "media_id": mid, "source_in_s": 0.0, "source_out_s": 2.0, "timeline_start_s": 0},
            {"id": "b", "kind": "flat", "media_id": mid, "source_in_s": 2.5, "source_out_s": 4.5, "timeline_start_s": 2}]}
        write_json(cls.proj / "timeline.json", tl)

    @classmethod
    def tearDownClass(cls):
        rmtree_all(cls.tmp)

    def _check(self, video: Path):
        qa(self.proj, video, self.log)
        sheet = dense_sheet(video, interval=1.0)
        sheets = [str(p) for p in sorted((self.proj / "qa").glob(f"{video.stem}_frames_1s*.jpg"))] or \
            [str(x) for x in (sheet.get("sheets") or [])]
        visual.record(self.proj, video, sheets, "ok",
                      "0–2 s test pattern with moving bars, 2–4 s second part of the same pattern, no defects.")

    def test_G03_gate_requires_final_render_qa_and_visual_check(self):
        prev = Path(render(self.proj, "preview", self.log)["output"])
        g = visual.final_gate(self.proj, prev)
        self.assertEqual(g["label"], "NOT READY")
        self.assertIn("visual.reason.not_final_profile", g["reason_ids"])
        self.assertIn("visual.reason.qa_not_run", g["reason_ids"])
        self.assertIn("visual.reason.not_assessed", g["reason_ids"])
        fin = Path(render(self.proj, "final", self.log)["output"])
        self.assertEqual(visual.final_gate(self.proj, fin)["label"], "NOT READY")  # no QA, no visual check yet
        self._check(fin)
        g = visual.final_gate(self.proj, fin)
        self.assertIn(g["label"], ("READY", "READY WITH KNOWN LIMITATIONS"), g["reasons"])
        self.assertEqual(g["profile"], "final")
        self.assertEqual(visual.final_gate(self.proj, self.proj / "output" / "missing.mp4")["reason_ids"],
                         ["visual.reason.no_final_output"])

        # a video assembled outside `render` (what an agent did in P5): NOT READY ...
        manual = self.proj / "output" / "final_manual.mp4"
        ff("-i", str(fin), "-an", "-c", "copy", str(manual))
        g = visual.final_gate(self.proj, manual)
        self.assertEqual(g["label"], "NOT READY")
        self.assertIn("visual.reason.not_from_render", g["reason_ids"])
        # ... a documented emergency fallback still needs its own QA and visual check ...
        g = visual.final_gate(self.proj, manual, fallback_note="render failed; video stream copied")
        self.assertEqual(g["label"], "NOT READY")
        self.assertIn("visual.reason.qa_not_run", g["reason_ids"])
        self._check(manual)
        g = visual.final_gate(self.proj, manual, fallback_note="render failed; video stream copied")
        # ... and here QA finds the missing audio (P1) - the gate stays NOT READY, never "finished"
        self.assertEqual(g["label"], "NOT READY")
        self.assertIn("visual.reason.qa_not_ready", g["reason_ids"])
        self.assertIn("visual.reason.fallback_output", g["reason_ids"])

    def test_G04_cli_exit_code_and_record(self):
        r = subprocess.run([sys.executable, str(ROOT / "run_studio.py"), "--lang", "en", "ready", str(self.proj),
                            "--video", str(self.proj / "output" / "nothing.mp4")], capture_output=True, text=True,
                           encoding="utf-8")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("FINAL GATE: NOT READY", r.stdout)
        rec = json.loads((self.proj / "qa" / "ready_nothing.json").read_text(encoding="utf-8"))
        self.assertEqual(rec["label"], "NOT READY")
        self.assertEqual(rec["reason_ids"], ["visual.reason.no_final_output"])


if __name__ == "__main__":
    unittest.main()
