"""audio-design helpers: tempo / beat-phase analysis (stdlib only) for cutting on the beat."""
from __future__ import annotations

import math
import struct
from pathlib import Path

from .common import run, tool
from .i18n import t as _t

SR, HOP = 4000, 40  # 4 kHz mono, 10 ms frames


def _envelope(path: Path) -> list[float]:
    raw = run([tool("ffmpeg"), "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"],
              quiet=True, text_mode=False).stdout
    n = len(raw) // 2
    x = struct.unpack(f"<{n}h", raw[:n * 2])
    return [math.sqrt(sum(v * v for v in x[i:i + HOP]) / HOP) for i in range(0, n - HOP, HOP)]


def analyze(path: Path, bpm: float | None = None) -> dict:
    """Estimate tempo (if not given), beat phase and loudness profile.

    Returns beat_s, phase_s (time of the first beat), rms per 4 s and duration. Beat k is at
    phase_s + k * beat_s. Verify by listening when possible - this is a heuristic."""
    env = _envelope(path)
    le = [math.log(e + 1) for e in env]
    onset = [0.0] + [max(0.0, le[i] - le[i - 1]) for i in range(1, len(le))]
    dur = len(env) * HOP / SR
    lo, hi = int(min(len(onset), 30 * 100)), int(min(len(onset), 90 * 100))
    seg = onset[lo:hi] if hi - lo > 1000 else onset
    given = bpm
    if bpm is None:
        m = sum(seg) / len(seg)
        z = [v - m for v in seg]
        best = max(range(35, 80), key=lambda L: sum(z[i] * z[i + L] for i in range(0, len(z) - L, 2)))
        bpm = 6000.0 / best
    def comb(b: float) -> tuple[float, int]:
        per = 6000.0 / b
        best_s, best_ph = -1.0, 0
        for ph0 in range(int(per)):
            s, k = 0.0, 0
            while ph0 + k * per < len(seg) - 1:
                s += seg[int(round(ph0 + k * per))]
                k += 1
            if s > best_s:
                best_s, best_ph = s, ph0
        return best_s, best_ph

    if given is None:  # refine coarse tempo: 0.05 BPM steps (+-2 BPM)
        cands = [bpm - 2 + 0.05 * i for i in range(81)]
        bpm = max(cands, key=lambda b: comb(b)[0])
    period = 6000.0 / bpm
    ph = comb(bpm)[1]
    phase = ((lo + ph) % period) * 0.01
    return {"bpm": round(bpm, 2), "beat_s": round(60.0 / bpm, 6), "phase_s": round(phase, 3),
            "duration_s": round(dur, 2),
            "rms_per_4s": [round(sum(env[k:k + 400]) / max(1, len(env[k:k + 400]))) for k in range(0, len(env), 400)],
            "note": _t("music.note_heuristic"), "note_id": "music.note_heuristic"}
