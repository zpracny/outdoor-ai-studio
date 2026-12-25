---
name: aspect-ratio-director
description: Independently composes and edits the film for 16:9 (max 1920×1080), 9:16 (max 1080×1920) and 1:1 (max 1080×1080) – reframing from 360°, own framing of photos, maps without cropping.
---
# aspect-ratio-director
## Procedure (implemented: studio/aspect.py + camera.adapt_keyframes, `{CLI} adapt-aspect <project> --aspect 9:16`)
1. 360 shots are reframed from the source: natural hfov of the class for the format (aspects.json), person to the center,
   for landscape in the tall format a smaller upward tilt (more sky = risk of sun), shift within the original
   composition away from occluded sectors and `avoid` (sun). Landscape motif without annotation → note "check visually".
2. Photos: `photo_fit` again for the new format (the motif must survive the crop, otherwise the whole photo on a fill background).
3. Maps/graphics: never crop or convert (blur/pad); the correct ratio is supplied by the user with a new export.
   Classic video: crop only with a marked motif.
4. Same edit and music as the default version; the pace may be sped up (aspect pace). Then `review --timeline` and
   ACTUALLY inspect every shot: a narrower framing changes the content (verified: without a fix a hand and a rock appeared in 9:16).
5. The validator rejects dimensions outside 16:9/9:16/1:1 and above Full HD.

## Independent direction of the format (0.3.0, `aspect.direct_aspect`)
`{CLI} adapt-aspect <project> --aspect 9:16 --timeline timeline.json --direct [--alternatives <file>.json]`
→ `timeline_9x16_directed.json` (does not overwrite, `_v2`…) + `…_decisions.json`.
1. Every 360 shot is reassessed IN THE TARGET frame (motif for the whole shot, head, group, dominance, foreground,
   occlusion, camera) – the verdict of the horizontal version is not inherited.
2. What works stays (`keep`) – the original edit is preserved where it can be used well; no changes without a reason.
3. Otherwise in this order: `reframe_static` (yaw/pitch/hfov within the class range, as close as possible to the original intent) → `follow`
   (gentle tracking) → `slip` (another segment of the same shot, same length) → `reframe_foreground` (raise/narrow
   the view when a foreground without value dominates) → `reroute_camera` (arc above the body) → `replace` (backup shot
   from `shots.json → alternatives`, same length, assessed in the target format) → `unresolved` with a reason and the
   replacements tried. A transitional turn is not changed into tracking.
4. The vertical film does not have to have the same selection of scenes: `shots.json → "aspects": {"9:16": {"override": {"s07": {"beats": 6,
   "keyframes": […]}}, "replace": {"s05": {…}}, "skip": ["s09"], "insert_after": {"s04": [{…}]}}}` and
   `{CLI} build-timeline <project> --aspect 9:16` → a separate `timeline_9x16.json` (different shot length, different
   perspective, replacement, omission). The main `timeline.json` is not changed.
5. The visual formula (0.3.1) describes the actual framing IN THE TARGET format: for the 9:16 version write `looks: {"9:16": {…}}`
   (the tall frame shows more ground and sky – a different image than 16:9); a formula of another format is not used.
6. Verify: `review --timeline`, `compare <project> --before … --after … --clips s02,s05` (short renders side by side)
   and ACTUALLY inspect the frames. T02: 9:16 s02/s05/s06 fixed statically; the snowfield s07 in the tall format
   cannot be solved by reframing (the tall frame always shows the ground below) → replacement or omission.
