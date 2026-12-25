"""P4.1 - the language of the CLI changes only texts: the same project run in English and in Czech gives the same
machine results (media kinds, activity, pacing, maps, validation, review verdict and findings, QA checks) and a
bit-identical render (picture and sound). Category [C]: needs FFmpeg + ffprobe + a font."""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from _support import requires_ffmpeg, rmtree_all  # noqa: E402

OAS = ("OAS_CONFIG", "OAS_LANG", "OAS_PROJECTS_DIR", "OAS_PROFILE_DIR", "OAS_SOURCES_DIRS", "OAS_I18N_STRICT")
TIME_KEYS = {"created", "updated", "t", "mtime_ns", "started", "finished", "elapsed_s", "seconds"}
RENDER_ID = re.compile(r"(preview|final)_\d{8}-\d{6}")


def _ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _stream_md5(p: Path, stream: str) -> str:
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-map", f"0:{stream}", "-f", "md5", "-"],
                       capture_output=True, text=True, check=True)
    return r.stdout.strip()


def _norm(x, root: Path):
    if isinstance(x, dict):
        return {k: _norm(v, root) for k, v in x.items()}
    if isinstance(x, list):
        return [_norm(v, root) for v in x]
    if isinstance(x, str):
        for r in (str(root), root.as_posix()):
            x = x.replace(r, "<P>")
        return RENDER_ID.sub(r"\1_<time>", x)
    return x


def unexplained(a, b, path="", parent_a=None, key=None, out=None) -> list:
    """Differences between the EN and CS record that are NOT a localized text with its id next to it, a time stamp
    or the recorded language."""
    out = [] if out is None else out
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                out.append(f"{path}.{k}: only in one language")
                continue
            unexplained(a[k], b[k], f"{path}.{k}", a, k, out)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append(f"{path}: {len(a)} vs {len(b)} items")
        else:
            for i, (x, y) in enumerate(zip(a, b)):
                if x != y and isinstance(x, str) and isinstance(parent_a, dict) and f"{key}_ids" in parent_a:
                    continue  # list of texts with a parallel list of ids (compared on its own)
                unexplained(x, y, f"{path}[{i}]", parent_a, key, out)
    elif a != b:
        p = parent_a if isinstance(parent_a, dict) else {}
        if key in TIME_KEYS or key == "lang":
            return out
        if isinstance(a, str) and (f"{key}_id" in p or (key == "msg" and "msg_id" in p)):
            return out
        out.append(f"{path}: {str(a)[:70]!r} | {str(b)[:70]!r}")
    return out


@requires_ffmpeg
class TestSameResultsInBothLanguages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="oas_i18n_eq_"))
        src = cls.tmp / "zdroj výlet"
        src.mkdir()
        _ff("-f", "lavfi", "-i", "testsrc2=s=1024x512:r=30:d=6", "-f", "lavfi", "-i",
            "sine=f=440:d=6:sample_rate=48000", "-ac", "2", "-c:v", "libx264", "-c:a", "aac", "-shortest",
            str(src / "VID_20250131_091141_00_001.mp4"))
        _ff("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=4", "-f", "lavfi", "-i",
            "sine=f=330:d=4:sample_rate=48000", "-ac", "2", "-c:v", "libx264", "-c:a", "aac", "-shortest",
            str(src / "20250131_100000.mp4"))
        _ff("-f", "lavfi", "-i", "testsrc=s=800x600", "-frames:v", "1", str(src / "IMG_20250131_093234.jpg"))
        (cls.tmp / "cfg.json").write_text("{}", encoding="utf-8")
        cls.runs = {}
        for lang in ("en", "cs"):
            proj = cls.tmp / lang / "projekt"
            env = {k: v for k, v in os.environ.items() if k not in OAS}
            env.update({"PYTHONIOENCODING": "utf-8", "OAS_CONFIG": str(cls.tmp / "cfg.json"), "OAS_LANG": lang,
                        "OAS_PROFILE_DIR": "none"})
            rcs = {}

            def run(*args):
                r = subprocess.run([sys.executable, str(ROOT / "run_studio.py"), *map(str, args)], env=env,
                                   cwd=str(cls.tmp), capture_output=True, text=True, encoding="utf-8",
                                   errors="replace", timeout=600)
                rcs[args[0]] = r.returncode
                return r

            run("prepare", proj, "--source", src, "--duration", 8)
            media = json.loads((proj / "media.json").read_text(encoding="utf-8"))["media"]
            vid = next(m for m in media if m["path"].endswith("20250131_100000.mp4"))
            pho = next(m for m in media if m["type"] == "image")
            tl = {"schema_version": "0.1", "fps": 30, "width": 640, "height": 360, "duration_s": 6.0, "clips": [
                {"id": "c1", "kind": "flat", "media_id": vid["id"], "source_in_s": 0.5, "source_out_s": 3.5,
                 "timeline_start_s": 0},
                {"id": "p1", "kind": "photo", "media_id": pho["id"], "duration_s": 3.0, "timeline_start_s": 3.0}]}
            (proj / "timeline.json").write_text(json.dumps(tl, indent=1), encoding="utf-8")
            for cmd in ("validate", "render", "qa", "review"):
                run(cmd, proj)
            bad = run("frames", cls.tmp / "does-not-exist.mp4")
            cls.runs[lang] = {"proj": proj, "rc": rcs, "input_error": bad.stderr}

    @classmethod
    def tearDownClass(cls):
        rmtree_all(cls.tmp)

    def test_Q01_same_exit_codes(self):
        self.assertEqual(self.runs["en"]["rc"], self.runs["cs"]["rc"])
        self.assertEqual(self.runs["en"]["rc"]["render"], 0)
        self.assertEqual(self.runs["en"]["rc"]["frames"], 2)
        for lang, prefix in (("en", "INPUT ERROR [input.path_missing]"), ("cs", "CHYBA VSTUPU [input.path_missing]")):
            self.assertIn(prefix, self.runs[lang]["input_error"])

    def test_Q02_render_is_bit_identical(self):
        en, cs = (self.runs[x]["proj"] / "output" / "preview.mp4" for x in ("en", "cs"))
        self.assertEqual(_stream_md5(en, "v"), _stream_md5(cs, "v"))
        self.assertEqual(_stream_md5(en, "a"), _stream_md5(cs, "a"))
        self.assertEqual(_sha(en), _sha(cs))

    def test_Q03_machine_values_are_identical_texts_carry_ids(self):
        en_root, cs_root = self.runs["en"]["proj"], self.runs["cs"]["proj"]
        en_files = sorted(_norm(str(p.relative_to(en_root)), en_root) for p in en_root.rglob("*.json"))
        cs_files = sorted(_norm(str(p.relative_to(cs_root)), cs_root) for p in cs_root.rglob("*.json"))
        self.assertEqual(en_files, cs_files)
        self.assertGreaterEqual(len(en_files), 8)
        problems = []
        for fa in sorted(en_root.rglob("*.json")):
            rel = fa.relative_to(en_root)
            fb = next(p for p in cs_root.rglob(fa.name)
                      if _norm(str(p.relative_to(cs_root)), cs_root) == _norm(str(rel), en_root))
            a = _norm(json.loads(fa.read_text(encoding="utf-8")), en_root)
            b = _norm(json.loads(fb.read_text(encoding="utf-8")), cs_root)
            problems += [f"{rel}{x}" for x in unexplained(a, b)]
        self.assertEqual(problems, [], "\n".join(problems))

    def test_Q04_texts_really_differ(self):
        """Guard against a vacuous Q03: the Czech run must really be Czech."""
        ctx = {x: json.loads((self.runs[x]["proj"] / "analysis" / "context.json").read_text(encoding="utf-8"))
               for x in ("en", "cs")}
        self.assertEqual((ctx["en"]["lang"], ctx["cs"]["lang"]), ("en", "cs"))
        self.assertNotEqual(ctx["en"]["evidence"], ctx["cs"]["evidence"])
        self.assertEqual(ctx["en"]["evidence_ids"], ctx["cs"]["evidence_ids"])
        self.assertEqual({k: ctx["en"][k] for k in ("activity", "mix", "confidence")},
                         {k: ctx["cs"][k] for k in ("activity", "mix", "confidence")})


if __name__ == "__main__":
    unittest.main()
