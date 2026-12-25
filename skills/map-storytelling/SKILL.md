---
name: map-storytelling
description: Recognizes and incorporates user-supplied map animations and overviews (opening, progress, ending), protects labels, route and statistics, does not invent geography.
---
# map-storytelling
## Procedure (implemented: studio/maps.py, `{CLI} maps <project>` → analysis/maps.json)
1. Map animations are recognized by ingest (`map_animation`, `graphic`); verify an uncertain 3D flyover on the contact sheet.
2. `maps` measures the progression (image change over time, brightness): calm opening, animated part, calm ending, fade to black.
   It recommends in/out: opening = start of the route drawing (~2–3 s), ending = last ~3 s before the fade to black
   (completed route + statistics), or the whole flyover.
3. Map animations are FINISHED user media: do not convert, do not crop, do not draw anything in. Export in the film's
   ratio = fullscreen; a different ratio = the whole map on a background (`fit: blur`, `bg: blur_dark`, or pad) and in the report
   a recommendation to generate it in the app (TrailMetrics) directly in the target ratio (`maps` → `format.note`,
   review `map_format_differs` P3). Labels, attribution, route and numbers must remain legible.
4. The map is the frame of the film, not its content: share ≤ `map_share_max` (25 %), ending ~3 s (review: `long_map_outro`).
   An intermediate progress map (between days) only briefly and only from the supplied material.
5. Do not invent data: no labels of your own for distances, names or routes – only what is in the export or from the user.
