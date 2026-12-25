# Field test – unified procedure (Outdoor AI Studio 2.1, tool 0.3.3)

Goal: verify that the agent with the skills creates a high-quality film from **previously unseen** material without repeated guidance.
Baseline for comparison: frozen tool versions with file fingerprints (internal regression, private version only). Reference films: T01–T06 (anonymized `knowledge/case_studies/`) – do not rework them.

## What the user specifies
Mandatory: path to the sources, length, aspect ratio. Optional: music, activity, special request.
Prompt for a new session: `FIELD_TEST_PROMPT.md` (copy it, fill in the three items).

## What the agent does on its own (order)
| # | Step | Command / skill | Record in the test |
|---|---|---|---|
| 1 | setup + preparation | `prepare <project> --source … [--duration <s>\|auto] --aspect … --fieldtest [--activity] [--note]` | automatic (inputs, time, commands) |
| 2 | check of media kinds (verify uncertain ones on the sheets) | media-ingest, `media_labels.json` | corrections = `fieldtest gap` / lesson |
| 3 | visual analysis and annotations | video-vision, 360-scene-explorer → `analysis/annotations.json`; `travel_yaw`, exploration of views `stills --ring` → `views_considered`; moving objects `track-sheet` + `tracks --add` | `fieldtest skill` |
| 4 | activity and pace | `context`, `pacing` (activity-context, adaptive-pacing) | automatic |
| 5 | candidate selection and dramaturgy | outdoor-shot-scoring, shot-diversity, outdoor-storytelling → `analysis/shots.json` | `fieldtest skill` |
| 6 | virtual camera | `plan-camera` (360-virtual-camera) | automatic |
| 7 | photos and maps | photo-storytelling, map-storytelling (`maps`) | automatic |
| 8 | timeline + check | formula `look` of the actual framings, `build-timeline`, `validate`, `review` (resolve findings by selection; deliberately accept P2/P3 that remain as `accepted`) | automatic |
| 9 | preview + visual check | `render --profile preview`, `qa`, `frames --interval 1`, dense frames from the review list, `visual-check` | automatic (frames, visual-check) |
| 10 | showing the user, comments | new version (_v2…) | `fieldtest intervention` for each comment |
| 11 | final | `render --profile final`, `qa`, visual check of the final (`frames`, dense frames, `visual-check`), `fieldtest final --timeline … --video … --finish` | without visual-check = gap `visual_qa_missing` |
| 12 | rating + report | `fieldtest rate --by agent …`, `fieldtest report` | |

The agent does **not ask** about anything that can be inferred (activity, map format, number of photos…); it states its assumptions in the report.
A question that was not necessary counts as an intervention of type `clarification`.

## Procedure since 0.3.0
- **Temporal annotations** of moving motifs and the foreground: `track-sheet <project> <media_id> --times a:b:step --yaw … --pitch …`
  (equirectangular frames in source time with a grid) → `tracks --add stopy.json`. Do not run several `track-sheet`
  in parallel; an error prints the return code, output and stderr (0.3.1).
- **Another aspect ratio** = separate direction: `adapt-aspect <project> --aspect 9:16 --timeline timeline.json --direct`
  (or `shots.json → aspects` + `build-timeline --aspect 9:16`) → `review --timeline` → `render --timeline` →
  `qa --timeline` → visual check of every shot; short comparisons `compare --before … --after … --clips …`.
- **Multiple outputs** in one test: `fieldtest output <project> 9x16 --aspect 9:16 --timeline … --video …`,
  rating `fieldtest rate … --output 9x16`; each output has its own review, QA and visual check.

## Procedure since 0.3.1
1. **360 perspectives:** for the media used, write `travel_yaw` (static scene `motion: static` + `reference_yaw`,
   otherwise nothing = unknown direction). For candidate scenes `stills <project> <media_id> <t> --ring 6 [--ring-pitch
   "0,45,-45"] [--aspect …]` (all around from the direction of travel, also up/down) and the views considered into `views_considered`.
   No quotas – a forward view is fine if it is a choice.
2. **Visual formula:** for every clip used, `look` = what is visible in the resulting framing in the target ratio
   (`dir/fg/main/depth`, several values and also `unknown`); another format `looks.<a>`. Review reports monotonous segments
   (`sequence_monotony` P2 with a time segment), missing formulas (`sequence_unassessed`) and narrowly met limits
   (`near_limit`).
3. **Limits are warnings:** do not tweak shot durations or names because of a limit. If a P2/P3 remains, write into `shots.json →
   accepted` one specific finding (code, shots, reason, alternatives considered, kind director_decision |
   source_limitation). Review verdict: OK / OK WITH ACCEPTED FINDINGS / NEEDS WORK; P0/P1 cannot be accepted.
4. **Documented visual check** (docs/QA.md): (1) sheet from the render `frames <video> --interval 1` (the command is
   recorded), (2) assessment `visual-check … --verdict … --observations "<with times>"`, (3) fixes `--fixes`,
   (4) check of the final after the fixes; dense frames of the review items `HUSTÁ VIZUÁLNÍ KONTROLA` (dense visual check) (the commands are printed)
   via `--dense`. The field-test report lists the phases, readiness, accepted findings and narrowly met limits.
5. **Activity:** bags without evidence of an overnight stay (tent, campsite, consecutive days) = cycling; several separate
   trips in the folder are not merged. The estimate can be overridden with `prepare --activity`.

## Procedure since 0.3.2
1. **Source warnings** after `prepare` / `ingest`: duplicates (certain / probable / similarity, with a recommendation of the
   higher-quality variant) and 360 recordings with a lower resolution than the others (`resolution_outlier`). Nothing is excluded
   automatically: decide, verify visually (`stills --ring 6`), write the exclusion into `media_labels.json`. `stills … --sectors`
   is an experimental figure without a threshold.
2. **Annotations:** after writing them, `validate <project> --annotations`; a type error stops context / review and prints all
   errors at once. A verbal description of the motif belongs in `note`, `subject` is {yaw, pitch, kind}.
3. **Renders:** do not rename outputs and do not back up the timeline manually – render itself creates `_v2`… and stores
   an immutable snapshot of the timeline and a manifest in `render/<render_id>/`; `qa` and `visual-check` are bound to it.
4. **Photo sheet:** `contact/photos.jpg` (+ `photos_p02.jpg` …) contains all photos in full; `contact/index.json
   → photos` shows the cell of each photo.

## Procedure since 0.3.3
1. **Film length:** if the user specified it, `--duration <s>` – it always takes precedence and the agent does not change it. Otherwise
   `--duration auto` (or without `--duration`): the tool writes an indicative estimate from the amount of material
   (`project.json → duration_auto`, 0.30 × usable video + photos + maps). An estimate above 90 s is held at 90 s as the first target,
   the raw estimate remains recorded – after looking through the material, confirm or change the length according to the quality,
   diversity of scenes and character of the trip: `pacing <project> --duration X --save --reason "…"` (history
   `duration_history`). The estimate is not a directing limit; a longer travel film is fine when the material carries it.
2. **Tracks:** `tracks --add` also stores them in `analysis/tracks/_store.json`; if a script overwrites
   annotations.json, the tracks are restored on reading. Deliberate removal `tracks <project> --remove MEDIA:ID --reason …`,
   correction of an existing track `tracks --replace opravene.json`. Person box = the whole figure from the top of the head to the wheels/feet
   (DATA_CONTRACTS → types of tracked regions).
3. **track-sheet** with many times / a wide sheet splits itself into batches (Windows command-line limit) – there is no
   need to split the times manually.
4. **Annotation keys:** `validate <project> --annotations` reports a key off the 0.5 s grid with a suggested fix; fix it
   in the annotations (nothing is fixed automatically).
5. **A wrong path** (non-existent, a folder instead of a video, wrong file type, a folder that is not a project) ends
   with the message `INPUT ERROR [input.…]` (Czech CLI: `CHYBA VSTUPU [input.…]`) and code 2 and creates nothing. `frames` wants a video file, not a project folder.

## Records (fieldtest/fieldtest.json → fieldtest/report.md)
| Indicator | Source |
|---|---|
| number of necessary user interventions | `fieldtest intervention` (necessary / correction / clarification; preference is not counted) |
| correctness of the activity | context.json vs. `fieldtest truth --activity` (correct / related / mixed_contains / wrong) |
| correctness of the media | media.json (uncertain, labels) + `fieldtest truth --media-errors N` |
| scene selection, composition, camera, diversity, dramaturgy, technique | rating 1–5 by the user and the agent (`fieldtest rate`) + automatic measurements of review (camera over time, repetition, classes, opening/climax/ending, score and coverage by rating) |
| technical defects | last `qa` + P1/P2 from review |
| processing time | time from the start to `--finish`, tool computation and render (commands.jsonl) |
| use of skills | derived from the commands + recorded by the agent (`fieldtest skill`) |
| situations not covered by skills | `fieldtest gap` – the agent records it IMMEDIATELY when it had to improvise |
| visual check (0.3.1) | `qa/visual_checks.json` + `.sheet.json` of the sheets: 4 phases, readiness READY / READY WITH KNOWN LIMITATIONS / NOT READY |
| accepted findings and narrow limits (0.3.1) | review `accepted[]`, `near_limit` – separate in the report, not counted as resolved |

## Lessons after the film
Each lesson: `fieldtest finding <project> "<text>" --category … --scope film|activity|general --key <slug>`.

| Category | Meaning | Typical response |
|---|---|---|
| `skill_gap` | the skills do not cover the situation | proposal to extend the skill |
| `implementation_bug` | the code does not do what the skill describes | fix + regression test |
| `agent_decision` | the skill and the code were sufficient, the agent decided wrongly | refine the skill's wording only on repetition |
| `source_limitation` | the material does not allow it | change nothing (must not be `general`) |
| `user_preference` | the user's taste | user profile (`profiles/README.md`) after confirmation (must not be `general`) |

`--key` is a stable short key (e.g. `aspect-pan-narrow-fov`), so that the same lesson is paired across films.
`fieldtest index` creates `reports/field_tests_index.md`: candidate for a rule change = the same key on ≥ 2 films.
**The user decides**; no change of rules or profiles happens automatically.

## Change of a skill or code
1. Change only with a specific reason (a lesson with evidence), without extensive refactoring.
2. Internal regression gate of the maintainers (not part of the public distribution) – all tests (tests from the baseline must exist and pass) + regression matrix on
   real material; PASS → FAIL against the baseline = regression, do not accept the change. An approved change of a test's expectation
   is noted in the test (date, reason).
3. Add a test for the new situation; reinstall the skills `python tools/install_skills.py <target>`.
4. Reference films and finished outputs are not overwritten.

## Map animations
Finished user media: do not crop, do not convert, do not draw anything in. Ratio other than the film → the whole map on
a background and in the report a recommendation to generate it in TrailMetrics directly in the target ratio.
