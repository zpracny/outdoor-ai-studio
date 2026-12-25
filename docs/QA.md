# Acceptance tests
Technical: ffprobe dimensions 1920×1080 / 1080×1920 / 1080×1080, H.264/AAC, FPS, duration ±1 s when there is enough material; full decoding without errors; A/V sync, no unplanned black frames, clipping or wrong orientation. Compare hashes of the originals before/after. Test spaces and diacritics, missing input, corrupted file, low disk space, interruption and resume, cache invalidation, software fallback.

Visual: actually inspect the preview or timed frames and dense sequences of movements; composition for each ratio, seam, horizon, smoothness, diversity, share of the rider seen from the front, lengths, story, photographs. Listen to the sound if available; otherwise state that subjective listening did not take place. Verify the music manifest and credits. Do not pass off automatic metrics as human listening or viewing.

P0 data loss / security; P1 non-functional export, fundamental editing error, unverified music used; P2 limited aesthetics/performance; P3 cosmetic. READY only without P0/P1 and with verified critical tests; READY WITH KNOWN LIMITATIONS with acknowledged non-critical limitations; NOT READY with blockers. Report with evidence, commands, environment, version, list of defects and retest.

Every output (every aspect ratio) has its own technical QA and visual assessment. 0.3.2: every render has an identity
(`render/<render_id>/render.json` + an immutable timeline snapshot). `qa` without `--timeline` checks the video against
the snapshot of its render; with a given timeline it verifies the match (`timeline_matches_render`, P1); and without
`--video` it selects the render created from the content of the checked timeline (sha256) – dimensions decide only for
renders from before 0.3.2 without a manifest (with a note).
A renamed or copied video keeps its contact sheets, QA and visual checks if it can be verified by a content fingerprint. Fixes of individual shots are documented with a short comparison render
(`compare`), not by reworking the whole reference film (0.3.0).

## Audio mode (P5.1)
`timeline.json → audio_mode` is `normal` (default) or `silent`. `normal`: loudness −16…−14 LUFS integrated and true
peak ≤ −1 dBTP (P2); a mix that turns out digitally silent fails `no_unrequested_silence` (P1, NOT READY).
`silent` (only on the user's request, no audio_tracks): the render writes digital silence without loudness
normalization and QA checks `audio_silent_as_requested` instead of the loudness targets. No artificial sound is ever
added to pass a check.

## Final gate `ready` (P5.1)
`python run_studio.py ready <project> [--video <final>] [--fallback-note "…"]` is the binding end of every film. It
combines the technical QA of this video, the review and the documented visual check (table below) and adds three
conditions: the video was produced by `render` (render manifest), it is a `final` render, and its QA record belongs
to it. A video made outside `render` is NOT READY unless an emergency fallback is documented with
`--fallback-note`; then it needs the same QA and visual check and is at best READY WITH KNOWN LIMITATIONS. Exit 0 =
READY / READY WITH KNOWN LIMITATIONS, exit 1 = NOT READY; record `qa/ready_<video>.json` (label, reasons, reason
ids, render_id, profile, fallback note). An agent reports the label word for word and never calls a NOT READY film
finished.

## The visual check is mandatory and must be documented (0.3.1)
The automatic review verdict (OK / OK WITH ACCEPTED FINDINGS / NEEDS WORK) is only an automatic check of direction;
technical QA (`qa`) remains separate. Fully READY requires a documented visual check of the delivered video.
Four separate phases (the report lists them separately):
1. **contact sheet created** – `frames <video> --interval 1` (or a contact sheet from `qa`); `.sheet.json` documents
   which render and section it was created from. The mere existence of the file is NOT a check.
2. **assessed by the agent** – `visual-check <project> --video … --sheets … --verdict ok|issues|accepted
   --observations "<what is visible, with times>"`. A contact sheet from a different render, a description without times
   or an overview covering < 90 % of the film is rejected.
3. **fixes made** – verdict `issues` → new version, new render, record `--fixes`.
4. **final checked after fixes** – a new contact sheet and `visual-check` on the same (final) video.
Dense frames (0.25–0.5 s) of scenes from the review list (`dense_checks`: camera move, moving motif, occluder at the
edge, findings, monotonous sections) are attached with `--dense`.

| readiness | condition |
|---|---|
| READY | TECH PASS, review OK, documented check of the final (phases 2 and 4), all dense items covered |
| READY WITH KNOWN LIMITATIONS | in addition: accepted findings, verdict `accepted`, or missing dense frames |
| NOT READY | no documented visual check, last verdict `issues`, review NEEDS WORK or a technical blocker |

`visual-check <project> --video …` without `--verdict` prints the status of the phases and the readiness.
`fieldtest final --finish` without a documented check records the gap `visual_qa_missing` and warns.
