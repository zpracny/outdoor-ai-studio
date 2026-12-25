---
name: activity-context
description: Recognizes the activity (cycling, bikepacking, hiking, alpine hiking, family trip, city, nature, combination), the environment and the character of the trip and selects the editing profile.
---
# activity-context
## Procedure (implemented: studio/context.py, `{CLI} context <project>` → analysis/context.json)
1. Order of evidence: (1) user `project.json → activity` (a string or a mix {"cycling":0.7,"hiking":0.3});
   (2) activity on the media (`media_labels.json`, `annotations.media.*.activity`); (3) visual cues from the annotations
   (`cues`); (4) trip facts: average speed from the route length (`project.route` / `annotations.trip.route`,
   e.g. a statistic from the map) and the capture time, climbing per km, number of days; several trips in the folder are not added up.
2. Pixel "motion speed" was tried on real clips and did NOT DISTINGUISH the activities – it is not used.
3. No evidence → profile `mixed` with confidence `none` (neutral). State an unclear result out loud; the user can
   enter the activity in one word (`prepare --activity`).
4. A derived profile (bikepacking ← cycling, alpine ← hiking) is not a rival of its parent: if it has its own evidence
   (cues, labels, several days, climbing; not the shared speed) ≥ 1.0, it takes over the parent's points, otherwise they go to
   the parent; a shared fact is counted once (since 0.2.2). Unrelated activities are not added up → still `mixed`.
5. Combined trips: a mix of profiles (weighted average of the limits and the pace); the per-medium activity is preserved.
6. 0.3.1 (T03): bags alone are not evidence of a multi-day journey – even a one-day loop is ridden with bags. The bags'
   points go to bikepacking only with evidence of an overnight stay: cue `tent` / `camp` / `overnight_gear`, or
   capture dates on CONSECUTIVE DAYS. Otherwise they are cues of cycling (the evidence says so). Different capture days alone
   are not a multi-day expedition: days with a gap (Sat + Mon) as well as separate trips in the same folder are
   not merged (`facts.consecutive_days`). The user's input always takes precedence.
