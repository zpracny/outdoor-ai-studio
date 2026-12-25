---
name: video-quality-control
description: Independently checks both the technical quality and the direction of the rendered film (QA + review + visual check), verdict READY / NOT READY.
---
# video-quality-control
## Procedure
1. `{CLI} qa <project> --profile preview|final [--timeline …] [--video …]` – 0.3.2: without `--timeline` it uses
   the immutable timeline snapshot from the video's render manifest; with a timeline given it verifies that it
   matches the render (`timeline_matches_render`, P1). Without `--video` it selects the render that was created from
   the content of the checked timeline (sha256 fingerprint); by DIMENSIONS (0.3.0) only for renders before 0.3.2
   without a manifest – with a note in `limitations`. `{CLI} validate <project> --timeline timeline_9x16.json` –
   technical checks (dimensions, codecs, FPS, duration, decoding, loudness, true peak, black frames, originals).
2. `{CLI} review <project> [--timeline …] --video <mp4>` – direction: camera move over time, occlusion, cropping of
   the photos' subject, maps, repetition, pace, strength of the opening/climax.
3. Open `qa/<video>_frames.jpg` and the dense frames of the moves (0.25 s) and actually assess them. Dense frames:
   `{CLI} frames <video> --interval 0.25 [--start s --end s] [--cols 8 --rows 8 --width 320]` → the project's `qa/`,
   every frame with its real time, a longer section split into pages, never overwrites (since 0.2.2). Automatic
   metrics do not replace watching or listening – state what was not done.
4. P0–P3 per docs/QA.md; READY only without P0/P1.
4a. 0.3.1 – the visual check is MANDATORY and must be documented (automatic review does not replace it, the review
   verdict "OK" is only an automatic check). Four separate steps:
   (1) contact sheet from THIS render: `{CLI} frames <video> --interval 1` (also creates `.sheet.json` = evidence of
       origin);
   (2) actual assessment: inspect it and write down what is visible, with times –
       `{CLI} visual-check <project> --video <mp4> --timeline <tl> --sheets <sheets> [--dense <dense sheets>]
       --verdict ok|issues|accepted --observations "38.5 s lever tip at the right edge; 58–64 s concrete wall…"`;
   (3) fixes: verdict `issues` → fix (new version), new render, `--fixes "what and how"`;
   (4) check of the final after the fixes: a new contact sheet and `visual-check` directly on the delivered video.
   Dense frames (0.25–0.5 s) of problematic scenes: review lists them together with commands (`HUSTÁ VIZUÁLNÍ
   KONTROLA` (dense visual check): camera move, moving motif, occluder at the edge, findings, monotonous sections).
   The mere existence of a file is not a check; a contact sheet from a different render is rejected.
   `{CLI} visual-check <project> --video <mp4>` without `--verdict` prints the status and readiness: READY only with
   TECH PASS, review OK and a documented assessment; without it NOT READY, with accepted findings or missing dense
   frames READY WITH KNOWN LIMITATIONS. Technical QA remains separate.
4b. P5.1 – the binding final gate: `{CLI} ready <project> [--video <final>] [--fallback-note …]` combines the
   technical QA of this video, the review and the documented visual check, and adds: the video comes from `render`,
   it is a `final` render, its QA record belongs to it. Exit 0 = READY / READY WITH KNOWN LIMITATIONS, exit 1 =
   NOT READY; record `qa/ready_<video>.json`. Quote its label in the report; a NOT READY film is never presented as
   finished. Audio mode: with `audio_mode: silent` QA checks digital silence (`audio_silent_as_requested`) instead
   of the loudness targets; an unrequested silent mix fails `no_unrequested_silence` (P1).
5. Every output (every aspect ratio) has its own technical QA (`qa_<video>.json`), review and image assessment.
   Before/after comparison of fixed shots: `{CLI} compare <project> --before A.json --after B.json --clips s02,s05`
   → `compare/` (only the problematic shots, never the whole reference film).
6. In a field test, rate the film 1–5 (`fieldtest rate --by agent --scene-selection --composition --camera
   --diversity --dramaturgy --technical`) and assign every finding to a category (skill_gap, implementation_bug,
   agent_decision, source_limitation, user_preference). The user's rating takes precedence. Multiple outputs:
   `fieldtest output <project> 9x16 --aspect 9:16 --timeline … --video …` and `fieldtest rate … --output 9x16
   [--overall 3.7] [--independent]` (an independent check after completion does not count as an intervention).
