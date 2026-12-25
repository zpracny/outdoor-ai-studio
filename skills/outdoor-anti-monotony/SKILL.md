---
name: outdoor-anti-monotony
description: Checks shot lengths by activity and film length, runs of the same class, the share of person and map shots, machine-like rhythm and repetition.
---
# outdoor-anti-monotony
## Procedure (implemented: studio/pacing.py review + review)
1. Length ranges = adaptive-pacing (`shot_range`): activity × film length × aspect ratio. Mark an exceptional shot
   `exceptional: true` (then a longer shot is not a finding).
2. Findings: `shot_too_short/long`, `same_class_run` (> max_same_class_run), `person_front_share`, `map_share`,
   `metronomic` (all shots almost the same length), `motif_repeated`, `similar_neighbours`.
3. Either fix every finding or deliberately accept it (`shots.json → accepted`, see below) – never hide it.
4. 0.3.1: `sequence_monotony` (P2) = a single visual formula covers ≥ 60 % of a 15–30 s window (at least 3 shots);
   `sequence_unassessed` (P3) = `look` is missing for this aspect ratio (cannot be assessed, it is not "OK").
5. Limits are warnings, not a target (EDITORIAL_RULES 9): `near_limit` (P3) shows a narrow pass (motif just outside
   the window, share at the threshold, formula coverage just below the threshold). Do not adjust shot durations or
   names to make a finding disappear (T03: tunnel shifted to 60.02 s) – decide through the selection, or deliberately
   accept the finding.
6. Deliberate acceptance of P2/P3: `shots.json → "accepted": [{"code", "clips": [exactly the shots of the finding],
   "reason", "alternatives": [considered variants], "kind": "director_decision" | "source_limitation"}]` (for a version in another aspect ratio:
   `aspects.<a>.accepted`). One entry = one specific finding; wildcards, an empty reason or a
   superset of shots are rejected. P0/P1 cannot be accepted. Verdict: OK / OK WITH ACCEPTED FINDINGS / NEEDS WORK;
   accepted findings remain in the review and in the report.
