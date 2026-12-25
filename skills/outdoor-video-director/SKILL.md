---
name: outdoor-video-director
description: Directs the whole edit of an outdoor film (bike, bikepacking, hiking and alpine hiking, family trips, cities, nature, combinations) from Insta360 360° videos, conventional videos, photos and map animations. Use it when the user wants to edit a trip or run Outdoor AI Studio.
---
# outdoor-video-director
## Input from the user (do not require more)
Source path, length, aspect ratio (16:9 / 9:16 / 1:1). Optionally own music, activity, directing wishes, mode:
**Autonomous** (default) or **Interactive** (only when the user asks for it, e.g. "Mode: Interactive" or "show me
the preview first").
Derive everything else: activity (activity-context), pace (adaptive-pacing), format (aspect-ratio-director),
the user's preferences from their profile (`{CLI} profile show`; the current request takes precedence over the
profile, without a profile the general rules apply). Write down your assumptions, do not ask about them.

## Procedure
0. Field test (new unknown trip): add `--fieldtest` to prepare and follow `docs/FIELD_TEST.md` –
   user interventions `fieldtest intervention`, improvisation outside the skills immediately `fieldtest gap`, at
   the end `fieldtest final … --finish`, `fieldtest rate --by agent`, `fieldtest report`, findings `fieldtest finding`.
1. `{CLI} prepare <project> --source <source> [--duration <s>] --aspect <ratio> [--activity <a>] [--fieldtest]`
   = init + ingest (media kind by content/metadata) + context + maps + pacing + contact sheets.
   Pass a length given by the user via `--duration` (it always takes precedence). Without it (0.3.3) the tool writes
   an indicative estimate from the amount of material – after inspection confirm it or change it with a reason
   (`pacing --duration X --save --reason`), even above 90 s, when high-quality material, diversity of scenes and the
   character of the trip can carry it. Wrong path = `INPUT ERROR [input.…]` (Czech CLI: `CHYBA VSTUPU`).
   Check `media.json` → `kinds`, `missing_kinds`, verify low confidences (`kind_confidence: low`) on the sheets;
   correction by the user/agent = `media_labels.json`.
2. video-vision: ACTUALLY inspect the sheets → `analysis/annotations.json` (DATA_CONTRACTS): for media cues,
   environment, occluders, avoid, subjects, available_views, `travel_yaw`; for candidates motifs, rating 0–5,
   distractors, subject / subject_box, `views_considered` (explored views, `stills --ring`). Without the ability
   to read images do not rate aesthetics (stop, offer manual labeling).
3. `{CLI} context <project>` again (with annotations) → activity profile. `{CLI} pacing <project> [--bpm]`.
4. outdoor-storytelling + 360-virtual-camera (`plan-camera`) + photo-storytelling + map-storytelling →
   `analysis/shots.json` (script `analysis/make_shots.py`) → `build-timeline` → `validate`.
5. For the clips used, write the visual formula of the actual framing (`look`, for another format `looks.<a>`).
   `{CLI} review <project>` – resolve P1/P2 (camera move over time, occlusion, cropping of the subject, motif
   repetition, sequential monotony, strength of the opening and ending, pace). Limits are warnings: resolve them by
   selection, not by tuning durations (`near_limit`); a P2/P3 that is to remain, deliberately accept in
   `shots.json → accepted` (reason, alternatives, kind) – P0/P1 never.
6. audio-design → `render --profile preview` → video-quality-control: contact sheet every 1 s + dense frames of the
   scenes from the review list, record the assessment with `visual-check` (verdict, observations with times); after
   fixes a new render and a new check.
7. Another aspect ratio = separate direction (aspect-ratio-director 0.3.0): `adapt-aspect --aspect 9:16 --direct`
   (or `shots.json → aspects` + `build-timeline --aspect 9:16`) → `review --timeline …` → render `--timeline …`
   → `qa --timeline …` → visual check of every shot. For moving persons and a dominant foreground first
   temporal annotations (`track-sheet`, `tracks --add`).
8. Finishing depends on the mode:
   - **Autonomous (default):** do not wait for approval of the preview. Fix what your own checks of the preview
     found (new version, new render, new check), then `render --profile final`, `qa` and the visual check of the
     FINAL (`frames --interval 1`, dense frames, `visual-check --verdict …`), and close with
     `{CLI} ready <project> [--video <final>]`. Stop and ask only when a decision of the user is genuinely
     necessary (e.g. no usable material, unclear rights to music or to the people in the picture, contradictory
     requirements); a matter of taste is not such a decision – decide it and write it down as an assumption.
   - **Interactive:** show the preview, incorporate the feedback as a new version, then the same final steps.
   The film is finished only when `ready` says READY or READY WITH KNOWN LIMITATIONS (rules below).
9. Report: the label of `ready` word for word with its reasons, outputs, tests performed vs. not performed, limitations. Write findings into `knowledge/` according to
   the rules in `knowledge/README.md` (a finding from one film is NOT a general rule); the user's personal taste
   belongs in their profile, not in the general knowledge base.

## Finishing rules (binding)
- Every delivered video comes from `{CLI} render`, is checked by `qa` and `visual-check` and closed by `ready`.
  Never assemble, re-mux or re-encode a deliverable with your own FFmpeg commands while the standard tools work.
- When a standard tool fails: fix the input (timeline, shots) or report the bug (`fieldtest finding`); do not work
  around the check that failed. An emergency fallback only when there is no other way to deliver: document it
  (`ready --fallback-note "why and how"`, the report, `fieldtest gap`) and run the same `qa` and visual check on its
  output; at best it is READY WITH KNOWN LIMITATIONS.
- NOT READY – never call the film finished, final or done – when technical QA failed or was not run, the visual
  check is missing or found defects, a blocking finding (P0/P1, review NEEDS WORK) is unresolved, or the requested
  final output (the final render of the requested format) does not exist. Report NOT READY with its reasons.
- A silent film only on request (`"audio_mode": "silent"` in shots.json, audio-design); never add an artificial
  sound to pass the loudness check.
