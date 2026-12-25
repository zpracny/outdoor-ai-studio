---
name: outdoor-storytelling
description: Builds an authentic story of the trip and a valid timeline.json at the target length: strong opening, journey, development, a real climax, a natural ending.
---
# outdoor-storytelling
## Procedure
1. Structure (pacing.json → structure): open with the strongest image of the trip (map ≤ ~10 % and right after it a
   strong image), departure/start, development, climax (the strongest place, a longer shot), natural ending
   (map/overview ≤ ~3–5 s).
   Review (0.3.0) assesses SEPARATELY: the opening `weak_opening` (first real shot below Q75), the climax
   `no_distinct_climax` (P3, no shot markedly above the median; the position of the peak is NOT PRESCRIBED – neither
   the last shot nor a fixed percentage of the running time; it can be marked explicitly with `"climax": true` on a
   clip/annotation) and the ending `weak_ending` (only a clearly weak ending ≤ Q25; P3 for an intentionally calm
   ending `"ending": "calm"`), `short_ending` (cut-off ending), `long_map_intro/outro`. A calm chronological ending
   (descent, last view, arrival) is correct direction (confirmed by T01 + T02, closing-vs-climax). Do not invent
   events that are not in the material.
2. `analysis/shots.json` (generate it with the script `analysis/make_shots.py`) → `{CLI} build-timeline` (lengths in
   music beats or seconds, cuts on the frame grid without drift) → `validate`.
3. Clip: `{id, kind: 360|flat|photo, media_id, src_in | duration_s, view_class, keyframes | fit/bg/zoom/pan,
   grade?, exceptional?, motifs?}`. Classes: landscape, route, person_front/side/rear, group, detail, event,
   photo, map, architecture (old rider_*/road are converted).
4. Target length ±1 s; when the material is not enough, propose a shorter film (do not repeat material).
