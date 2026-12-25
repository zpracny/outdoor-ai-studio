---
name: video-vision
description: Creates timed contact sheets from 360° videos and actually analyzes them visually into annotations.json (motifs, ratings, distractors, occlusion, main subject).
---
# video-vision
## Procedure
1. `{CLI} contact <project> [--step 4] [--only <id>...]` → `analysis/contact/`. Row = time, columns yaw 0, 60, 120, 180, -120, -60.
2. Verify candidates: `{CLI} stills <project> <media_id> <t> --views="yaw,pitch,hfov;…"` (negative angles also `--views -40,0,95;…`) – always BOTH ends of the shot.
   The whole surroundings at once (0.3.1): `{CLI} stills <project> <media_id> <t> --ring 6 [--ring-pitch "0,45,-45"]
   [--hfov 100] [--aspect 9:16]` → N views all around starting from the riding direction (`travel_yaw`) in the target
   aspect ratio, optionally also rows up/down (instead of your own helper scripts).
3. Write `analysis/annotations.json` (DATA_CONTRACTS) only from what you have seen:
   - media: `cues` (bicycle, handlebar, hiking_poles, children, old_town …), `environment`, `occluders`
     [{yaw:[from,to], pitch:[lo,hi], what, is_subject_body}], `avoid` (sun/flare), `subjects`, `available_views`.
     Compute the position on the sphere: yaw = view_yaw + (x/width − 0.5)·hfov (not the view yaw!).
   - clips (key `<media_id>@<src_in in 0.5 s steps>` or `<media_id>@photo`): `motifs` (specific repeatable elements –
     tunnel, bridge, cross, a specific peak; NOT “mountains/forest”), `aesthetic`, `story`, `environment_interest`,
     `composition`, `technical` (0–5), `distractors` [{type, area, role, covers_subject}], `subject`, `subject_box`.
   - `leitmotifs`: the destination/dominant landmark of the trip, which may recur. `timelines.<stem>.clips.<id>`: framing of a specific version.
   - 0.3.1 for 360 media: `travel_yaw` (direction of riding/walking on the sphere) – for a static scene `"motion": "static"` +
     `reference_yaw` (neutral reference: camera front, main subject) or nothing (= unknown; do not estimate).
   - 0.3.1 for used clips: visual formula of the ACTUAL framing in the film `look` {dir forward|side|back|up|down,
     fg [foreground], main [main subjects – multiple values are fine], depth near|mid|far, uncertain [fields]};
     record uncertainty as `"unknown"` or in `uncertain`. The formula applies to the project's aspect ratio; another format has
     its own `looks: {"9:16": {…}}` (narrower frame = different image). Vocabulary: DATA_CONTRACTS. Describe what is VISIBLE
     in the frame of the final framing, not the place name. `views_considered: [{yaw, pitch, note}]` = which other
     existing views you considered and why not.
   - 0.3.2 – types: `trip.route` object {distance_km, ascent_m, duration_h}, `subject` object {yaw, pitch, kind}
     (verbal description only in `note`), ratings as numbers 0–5, `subject_box` 4 numbers 0–1. After writing, run
     `{CLI} validate <project> --annotations`: an invalid type stops context / review / stills / adapt-aspect /
     tracks and prints all errors at once (field, expected and actual type, example). The file itself is not changed.
4. Temporal annotations (0.3.0) – moving objects (person, body/hand/bag near a camera without a locked direction, sun)
   and foreground: `{CLI} track-sheet <project> <media_id> --times 12.5:15.5:1 --yaw -170,10 --pitch -70,50 --step 15`
   → equirectangular frames in SOURCE time with a yaw/pitch grid (read yaw/pitch directly from the grid, no conversion
   from the view). Write `media.<id>.tracks[]` (DATA_CONTRACTS): role subject/occluder/avoid/foreground, kind
   person (top edge of the box = top of the head)/group/body/object/sun, keys `{t, yaw, pitch, half_w, half_h, conf}`
   every ~1–2 s over the used segment (+ margins), `max_gap_s`, `confidence`. Foreground: `surface` + contextual `value`
   depth (leads into depth) / story (carries the story) / neutral / clutter – no surface is forbidden in itself.
   Record an irregular area (sloping snowfield) as `boxes`. A clip may name its motif `"track": "<id>"`
   (e.g. a group). Adding with a backup: `{CLI} tracks <project> --add stopy.json` (check: `{CLI} tracks <project>`).
   0.3.3: tracks are also saved to `analysis/tracks/_store.json` and are restored after annotations.json is overwritten
   by a script; to remove deliberately `--remove MEDIA:ID --reason …`, to correct `--replace`. Person box (`kind: person`) = the WHOLE
   figure from the top of the head to the wheels/feet, not just the head (a box on the head gives a false `head_cut`); the head alone =
   `kind: object`. Write clip keys exactly on the 0.5 s grid with one decimal place (`@18.5`, `@18.0`);
   otherwise `validate --annotations` prints a warning with the fix. With many times, track-sheet splits them into batches by itself.
   Verified in T02: a static yaw from “view + offset” was 25° off; track-sheet eliminated that.
5. State who rated and when (`rated_by`). Without the actual image do NOT RATE – review then reports the missing components.
