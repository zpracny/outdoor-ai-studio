---
name: adaptive-pacing
description: Adapts shot lengths and the editing pace to the activity, the story, the film length, the aspect ratio and, if applicable, the music tempo.
---
# adaptive-pacing
## Procedure (implemented: studio/pacing.py, `{CLI} pacing <project> [--bpm] [--available]` → analysis/pacing.json)
1. Class length range = base (EDITORIAL_RULES) × activity pace (bike 0.85 … alpine 1.2) × film length
   (spot ≤ 45 s 0.7; ≤ 2 min 0.85; ≤ 5 min 1.0; longer 1.15) × aspect ratio (9:16 0.9).
2. Output: average shot length, number of shots, class ranges (with music also in beats), map and photo budget,
   structure (opening 12 %, departure 15 %, development 43 %, climax 18 %, ending 12 %).
3. Little material → a shorter film (a note in the plan), not repetition.
   Length (0.3.3): `--duration auto` = 0.30 × usable video + photos + maps (`project.json → duration_auto`), only
   a starting point based on the AMOUNT of material, not a limit. After the inspection adjust it according to quality, diversity of scenes
   and the character of the trip: `{CLI} pacing <project> --duration X --save --reason "…"` (history). Do not change a length entered
   by the user.
4. The rhythm should not be mechanical: alternate lengths (review `metronomic`), climax longer.
