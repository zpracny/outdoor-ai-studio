# Data contracts (state 0.3.3 – implemented, not JSON Schema; annotation types are checked by `studio/annotations.py`)
JSON UTF-8, seconds, degrees. 360 angles: yaw increases to the right (−180…180, seam ±180), pitch up, hfov horizontal.
Change project files only with Python (json.load/dump).

- **project.json**: source_dir, output_dir, target_duration_s, aspect_ratio, width, height, fps, style, music_mode;
  optionally `activity` (a string or a mix {"cycling":0.7,"hiking":0.3}), `route` {distance_km, ascent_m},
  `profile_overrides` (deep merge into the activity profile).
  0.3.3 E – film length: `duration_source` `user` (set by the user with `--duration <s>`, always takes precedence, changed
  only by `pacing --save --by user`) | `auto` (`--duration auto` or without `--duration`); `target_duration_s` = current
  target length (for auto `null` until `pacing`/`prepare` determines it); `duration_auto` = the tool's INITIAL estimate
  {target_s, raw_s, initial_cap_s 90, cap_applied, k 0.30, usable_video_s, usable_clips, photos, photos_counted,
  photo_s, map_s, days, sessions, excluded[], uncertain_360[], why, notes[], created}; `duration_history[]`
  {t, value, previous, by tool|agent|user, reason} = every length change with its reason. Estimate = 0.30 × usable
  seconds of video (without certain/probable duplicates, excluded media and 360 with a projection warning) + photos
  within the pacing budget × typical photo length + maps up to the profile share; rounded to 5 s, at least 20 s. An
  estimate above 90 s is held at 90 s as the FIRST target (`cap_applied`, the raw `raw_s` stays recorded) – it is only a
  starting point, not a limit: after inspection the agent lengthens or shortens the film
  (`pacing <project> --duration X --save --reason "…"`) according to the quality of the usable material, the diversity
  of scenes and the character of the trip. There is no fixed upper limit on length.
- **media.json**: id, path, fingerprint, type, projection, duration_s, dimensions, fps, rotation, audio,
  capture_time, time_confidence, probe_status, `meta_tags` (whitelist, location only "present"),
  `kind`, `kind_confidence` (high/medium/low), `kind_evidence[]`, `kind_source` (auto/user); at the file
  level `kinds` {kind: count}, `missing_kinds[]`.
  0.3.2 (warnings only, nothing is excluded): `duplicates[{tier certain|probable|similar|same_time, a, b,
  evidence{candidate identity|time, full_sha256_equal, capture_dt_s, same_dimensions, duration_dt_s, frame_diff},
  prefer{id|null, why, facts}}]`, `source_warnings[]` (texts for the printout); per medium `duplicate_of` (certain),
  `possible_duplicate_of[]` (probable), `similar_to[]` (similarity), `projection_warning` {code
  resolution_outlier, dimensions, typical, typical_count, pixel_ratio, msg, sector_profile_spread}.
- **analysis/sector_profiles.json** (0.3.2, experimental): profiles[{t, tool_version, media_id, dimensions,
  warning, reason, visual_verdict (filled in by the agent), sectors{yaw: gx²/gy²}, spread, times_s, method, status}] –
  data for future calibration, without a threshold; nothing is overwritten, records are only appended.
- **analysis/contact/index.json** (0.3.2 additionally): `photos_sheets[]` (photo contact sheets, 36 photos per sheet), `photos{id: {sheet,
  cell [row, column], kind, decoded}}`, `photos_failed[]`.
- **media_labels.json** (optional, user): {"labels":[{"match":"<id|glob>","kind","activity","exclude","note"}]}.
- **analysis/annotations.json – types (0.3.2):** commands that read the file (context, review, stills, adapt-aspect,
  tracks, `validate --annotations`) check it first and on a type error exit (code 2) listing ALL errors:
  file, field, expected and actual type, example. The tools never modify the file (no automatic fixes). Types: `trip.route` object
  {distance_km, ascent_m, duration_h, name, source}; `leitmotifs`, `cues`, `environment`, `available_views`,
  `motifs` list of texts; `occluders`/`avoid` [{yaw [from, to], pitch [lo, hi], what, is_subject_body}];
  `subjects` [{yaw, pitch, kind}]; `travel_yaw` number or "static", `reference_yaw` number, `motion` text;
  ratings (aesthetic, story, environment_interest, composition, technical) number 0–5; `distractors`
  [{type, area 0–1, role, covers_subject}]; `subject` object {yaw, pitch, kind}; `subject_box` [x0, y0, x1, y1]
  0–1; `track` text; `climax` bool; `ending` text; `look`/`looks` (values text or list of texts);
  `views_considered` [{yaw, pitch, note}]; `tracks` as before (validate_track). Older valid shapes are only
  WARNINGS: `subject` as a verbal description (without position – the position check is not performed), an
  `avoid`/`occluders` area without yaw (time only – not used geometrically), yaw outside −180…180, a clip key without
  "@". Unknown keys are allowed.
- **analysis/annotations.json** (visual check): `rated_by`, `trip` {route}, `leitmotifs[]`,
  `media.<id>` {activity, cues[], environment[], occluders[{what,yaw:[a,b],pitch:[lo,hi],is_subject_body}],
  avoid[], subjects[{yaw,pitch,kind}], available_views[],
  tracks[] (0.3.0) {id, what, role subject|occluder|avoid|foreground, kind person|group|body|object|sun,
  is_subject_body, keys[{t (SOURCE seconds; without t = static), yaw, pitch, half_w, half_h | boxes[{yaw,pitch,half_w,half_h}],
  conf}], max_gap_s (8), extrapolate_s (1), confidence, source track-sheet|stills|contact|manual,
  surface + value depth|story|neutral|clutter (foreground only)}},
  `clips.<media_id@src_in|media_id@photo>` {motifs[], aesthetic, story, environment_interest, composition,
  technical (0–5), distractors[{type,area,role,covers_subject}], subject, subject_box[x0,y0,x1,y1],
  track (track id = main subject of the shot), climax (bool), ending calm|chronological},
  `timelines.<stem>.clips.<clip_id>` = override for a specific version.
- **Types of tracked regions (tracks `tracks[]`, 0.3.3 – binding distinction):**
  - **full-figure box** (`kind: person`, role subject): covers the WHOLE person including the bike/backpack – from the
    crown (helmet) to the feet/wheels. The top edge of the box = the crown of the head, `head_cut` is computed from it.
    The box center lies roughly at half the figure (T06: rider at the mount on the bike pitch −20 to −30, half_h 25–35).
    A box centered only on the head is an ERROR – it gives a false `head_cut` and a cropped subject (T06).
  - **head box**: a separate track is not a supported type. If only the head needs to be watched (e.g. a framing for a
    detail), write it as `kind: object` with `what: "head …"` – then `head_cut` is NOT COMPUTED (the edge/leaving-the-
    frame checks apply). Never write a head as `kind: person`.
  - **group** (`kind: group`): one box over all members; it is checked whether it fits (margins 0.88).
  - **protagonist's body** (`kind: body`, `is_subject_body: true`, role occluder): hand, torso, bag at the camera.
  - **other objects** (`kind: object`): bike without a rider, backpack, pole, sign, animal, head as a detail…
  - **sun** (`kind: sun`, usually role avoid) and **foreground** (role foreground + `surface`, `value`).
- **analysis/tracks/_store.json** (0.3.3 C – track store, written only by the `tracks` command): {schema 1, media{<id>:
  {tracks{<track id>: {track, version, updated, via}}, removed{<track id>: {removed, reason, last_version}}}},
  clips{<key>: {track}}}. Track identity = (media_id, id); id is a non-empty text, unique within the medium.
  `tracks --add` adds/replaces (version +1), `--replace` only replaces an existing one, `--remove MEDIA:ID [--reason]`
  deliberately removes and writes a tombstone. The first write takes over the tracks already present in
  annotations.json. When annotations are read (`project_annotations`), the tracks are merged in memory – the
  annotations.json file does not change:
  1. track in the store and missing in the file → restored (message „obnovena z úložiště stop“ (restored from the
     track store));
  2. track only in the file → used (manual write, older project);
  3. track in both, identical → used; 4. track in both, DIFFERENT → annotations.json wins (newer manual edit),
     message „liší se od uložené verze“ (differs from the stored version) – confirm it with `tracks --add`;
  5. a deliberately removed track is not used, even when the file contains it again (e.g. regenerated by a script);
     only a new `tracks --add` brings it back;
  6. clip fields stored with `tracks --add` (`clips.<key>.track`) fill in only the fields the clip in the file lacks.
  A project without a store behaves exactly as in 0.3.2. A clip reference to a non-existent track = validation warning.
- **Clip keys (0.3.3 D):** review pairs `clips` by the key `<media_id>@<source time rounded to 0.5 s, one
  decimal place>` (e.g. `VID_850@18.5`) or `<media_id>@photo`; the pairing does not change in 0.3.3. `validate
  --annotations` reports a WARNING: time off the 0.5 s grid or written differently (`@18` instead of `@18.0`) with a
  suggested key, media_id not in media.json with the most similar id, two keys of the same shot; an ERROR: the time
  after `@` is not a number. Nothing is fixed automatically. For `clip_unannotated`, review lists a nearby unpaired key.
- **annotations.json – 0.3.1 (diversity and perspectives)**:
  - `media.<id>.travel_yaw` (direction of riding/walking on the sphere, ° – a clip can have it too); static scene
    `"motion": "static"` + optionally `reference_yaw` (neutral reference); without them the view direction is
    **unknown** (it is not guessed).
  - `clips.<key>.look` = visual formula of the ACTUAL framing in the film: `{dir, fg, main, depth, uncertain[], aspect}`;
    the value is a string or a list (several motifs), `"unknown"` = unknown. `aspect` missing = the project's aspect ratio.
    `looks: {"9:16": {…}}` = formula for another format (a formula of another format is not used). Vocabulary
    (studio/variety.py):
    dir forward|side|back|up|down; fg road, gravel, trail, guardrail, railing, wall, rock, vegetation, grass, water,
    snow, rider, person, bike, handlebar, building, vehicle, none; main peaks, ridge, valley, gorge, forest, water,
    lake, river, structure, tunnel, bridge, person, group, field, meadow, town, village, sky, detail, road, rock,
    snow, map, photo; depth near|mid|far. Compared in coarse categories (wall = guardrail = barrier,
    peaks = ridge = mountains…). For 360 the direction measured from keyframes takes precedence; review prints the
    difference (`look_dir_measured`).
    0.3.3 F – when the direction is measured: a static scene (`motion: static`, with or without `reference_yaw`) has no
    direction of motion, forward/side/back is NOT MEASURED for it (the written `dir` applies, without it it stays
    unknown); the vertical direction (pitch ≥ 35° = up, ≤ −35° = down) is still measured. For a shot of a person class
    (person_front/side/rear, group) the camera tilt alone does not mean up/down: up/down is assigned only when the
    person's position is known (`subject` {yaw, pitch} or the subject's track) and the person lies OUTSIDE the
    vertical field of view of the framing; otherwise the horizontal measurement against `travel_yaw` applies.
    Real mismatches (moving scene, written forward, camera 58° to the side) are still reported. Constants 35/145/35 unchanged.
    A map, a photo and a person shot without a formula get a formula derived from the class.
  - `clips.<key>.views_considered[{yaw, pitch, note}]` = explored and rejected views (evidence of exploration).
- **analysis/shots.json → `accepted[]`** (0.3.1, also `aspects.<a>.accepted`, carried over to the timeline `accepted`):
  `{code, clips[exactly the shots of the finding], reason (≥ 20 characters), alternatives[≥ 1 item], kind director_decision|
  source_limitation, film_level (bool, only for a finding without shots)}`. Wildcards and supersets of shots are
  rejected; P0/P1 cannot be accepted (`accepted_refused`); an invalid item `accepted_invalid`, a non-matching one
  `accepted_unmatched` (P3).
- **analysis/context.json**: activity, mix, confidence, evidence[], facts {days, trips_in_source, speed_kmh,
  ascent_per_km}, environment[], profile (limits used).
- **analysis/maps.json**: per medium segments {duration_s, static_intro_s, animated[a,b], static_end_s,
  fade_out_from_s, threshold}, recommend {intro, outro, notes}.
- **analysis/pacing.json**: avg_shot_s, n_shots, ranges per class (s and beats), map/photo budget, structure.
- **analysis/review_<timeline>.json**: verdict, issues[{severity P1–P3, code, clip, value, limit, msg}],
  camera per clip (motion metrics), scores per clip {score (None = without a visual rating), components{value, confidence}, coverage,
  visual_coverage, reliability none/low/medium/high, unscored}, temporal per clip {subject{unknown_share,
  uncertain_share, max_outer_u, head_cut_s, …}, occlusion{max,end,transit_max}, foreground{share_mean,limit,…}},
  story {opener, opener_score, climax, climax_score, climax_at_s, climax_position, closer, closer_score,
  ending_calm, q25, q75, median}.
  0.3.1 additionally: verdict OK | OK WITH ACCEPTED FINDINGS | NEEDS WORK; `severity_counts` only of non-accepted findings,
  `accepted_counts`, `accepted[]` (finding + {reason, alternatives, kind, t0, t1}); an issue can have `clips[]`, `t0`, `t1`,
  `coverage`, `check` (for `near_limit`); `variety` {window_s, max_share, pair_similarity, min_shots, max_coverage,
  assessed_clips, unassessed_clips[], segments[], looks{clip: formula + source}}; `perspective` {seconds_by_dir,
  forward_share, reference, clips_360, known_dir_clips}; `dense_checks[{clip, t0, t1, interval,
  reasons[], cmd}]`; `visual_check_required: true`. New codes: `sequence_monotony` (P2), `sequence_unassessed`,
  `near_limit`, `alternatives_unexplored`, `look_invalid` (P3).
- **timeline.json**: clips[] {id, kind 360|flat|photo, media_id, src_in, duration_s, view_class,
  camera_keyframes[{t_s,yaw,pitch,roll,hfov,ease linear|smoothstep|smoother,yaw_path,arc_pitch}], grade,
  fit blur|cover|pad, bg blur|blur_dark|neutral|black, crop_x/crop_y 0–1, zoom, zoom_base, pan_x/pan_y −1…1,
  exceptional, motifs[], climax, ending}, audio_tracks[], audio_mode normal|silent (P5.1, default normal; silent =
  digital silence, no audio_tracks), aspect_ratio, direction {aspect, decisions[]};
  size only 16:9/9:16/1:1 and max Full HD.
- **analysis/shots.json** (0.3.0 additionally): `alternatives[]` (backup shots for per-format directing, shape like
  a shot), `aspects.<ratio>` {override{<id>:{…}}, replace{<id>:{shot}}, skip[], insert_after{<id>:[shots]}} →
  `build-timeline --aspect` = a separate timeline of the format.
- **timeline_<a>_directed_decisions.json**: [{clip, action keep|reframe_static|follow|slip|reframe_foreground|
  reroute_camera|replace|unresolved, before[], after[], info, tried_alternatives[], transition}].
- **fieldtest/fieldtest.json** (0.3.0 additionally): `outputs.<label>` {aspect, timeline, video, ratings{user|agent:
  {axes…, overall, kind independent_after_completion, note}}}; metrics of `outputs` with their own review and QA.
- **music_manifest.json** according to AUDIO.md; **qa/qa_<video>.json** with checks[], status_technical, frame_sheet;
  0.3.2 additionally `render_id`, `timeline` (the file used), `timeline_source` (render snapshot | given --timeline |
  timeline.json for a render without identity), `limitations[]`, check `timeline_matches_render` (P1) when a
  timeline is given for a video with a manifest.
- **render/<render_id>/** (0.3.2, every new render): `timeline.json` = byte copy of the timeline used, read-only;
  `render.json` {render_id, created, tool_version, render_version, params{profile, encoder, scale, preset,
  crf, size, fps, aspect, out_name, overwrite, loudness}, timeline{source, snapshot, sha256}, video{path, name,
  size, mtime_ns, fingerprint}, links{qa[], sheets[], visual_checks[]}, segments[], loudnorm_first_pass, audio{mode,
  loudnorm applied|skipped_silent_mode|skipped_measured_silence|skipped_invalid_measurement} (P5.1)}.
- **qa/ready_<video>.json** (P5.1, `ready`): {created, video, render_id, profile, fallback_note, timeline, qa_status,
  review_verdict, visual_last_verdict, label READY|READY WITH KNOWN LIMITATIONS|NOT READY, reasons[], reason_ids[], lang}.
  Video identity: path + size + modification time, after a rename / copy size + content fingerprint. Renders before
  0.3.2 have no manifest and are not migrated. `render/render_<profile>.json` additionally has `render_id` and `manifest`.
- **<sheet>.sheet.json** (0.3.1, next to each contact sheet from `frames` / `qa`; 0.3.2 video additionally `fingerprint`
  and `render_id`): {sheet, video {path, size, mtime_ns},
  start, end, interval, kind overview|dense, created} = evidence of which render and segment the sheet came from.
- **qa/visual_checks.json** (0.3.1, `visual-check`): checks[{t, video {path, size, mtime_ns}, duration_s,
  sheets[], dense[], verdict ok|issues|accepted, observations (with times), fixes, by}]. A record is valid only for the
  same video (size + modification time); after a new render it is "stale".

## Localized texts in records (P4.1)
Texts for people that the tool writes into JSON are in the CLI language ([LANGUAGES.md](LANGUAGES.md)). Each one
keeps its field unchanged and carries its language-independent identity next to it; programs and agents should
read the ids and the machine fields, never parse the text. Records of older projects without ids load unchanged.
- a single text `X` → `X_id` + `X_params` (e.g. `reason`, `why`, `evidence` of a score component or a QA check,
  `annotations` and `variety.looks.*.source` in review, `timeline_source` in QA, `situation` of a generated
  field-test gap);
- a finding / issue `{code, severity, msg}` → `msg_id` + `msg_params` (`code` stays the machine identifier);
  joined findings also have `reasons_ids` / `errors_ids`;
- a list of texts `X` → `X_ids` = [{id, params}] in the same order ({id: null, text} for free text): e.g.
  `kind_evidence_ids`, `notes_ids`, `source_warnings_ids` (media.json), `evidence_ids` (context.json, review
  `activity`), `notes_ids` (pacing.json, maps), `blockers_ids` / `warnings_ids` (doctor), `not_performed_ids` /
  `limitations_ids` (QA), `reasons_ids` (review `dense_checks`);
- pacing `structure[].goal_id`; `project.json → duration_history[].reason_id` (+ `reason_params`; a reason typed
  by a person has none);
- reports record their language: `lang` (context.json, QA, doctor, field-test metrics and index);
- machine equivalents of texts: doctor `result` (`ok` | `missing_dependencies`), review `annotations_present`,
  configuration `source` (`parameter`, `env <NAME>`, `file <path>`, `auto`, `default`, `unset`; `source_text` is
  only for display).
Timelines written by `adapt-aspect` keep their `notes` in the CLI language without `notes_ids` (the timeline contract
is unchanged; direction decisions carry `why_id`); nothing reads the texts back.
