# Known limits (as of 0.3.1)

- 3D map flyovers (TrailMetrics 3D) are pixel-wise indistinguishable from the camera: classification only `low` based
  on the absence of audio and of a camera brand + the name → verify on the contact sheet or mark in `media_labels.json`.
- Aesthetic assessment, motifs, occluded sectors and the main subject of photos are supplied by the agent's visual check
  (`annotations.json`). Without it, review reports missing components and does not assess the strength of the
  opening/climax.
- Occlusion positions on the sphere are entered by a human/agent; an error in converting view yaw → sphere yaw is common
  (it happened during calibration – fixed based on a dense render).
- Recognizing the activity from pixels does not work (tried, rejected); without annotations/route/brief → profile `mixed`.
- All thresholds (camera speed, shot lengths, distractor tolerance) are heuristics calibrated on trips of a single
  author (bike and alpine hiking, Insta360 X5/X4 on the handlebar and a selfie stick).
  Family, city, nature: UNVERIFIED on real footage.
- Classic phone video with sound, HEIC, own music in the source folder, film > 3 min: only synthetic tests or
  untested.
- The agent cannot hear music: tempo and phases from `beats` are measurements, the taste must be judged by the user.
- Verification of the movement in the render (`rendered_activity`) measures image change – it also includes the riding
  motion; compare only variants of the same clip.
- 0.3.0 – field test records: `COMMAND_SKILL` in `studio/fieldtest.py` does not know the commands `track-sheet`,
  `tracks`, `compare`, `frames` → the automatic "skill usage" in the report does not count them (the commands are in
  `commands.jsonl`, document them manually). The procedure table in `docs/FIELD_TEST.md` lacks the 0.3.0 steps
  (temporal annotations, `adapt-aspect --direct`, `fieldtest output`); the skills describe them. Found while preparing
  T03, deliberately not fixed (version 0.3.0 frozen).
  **Fixed in 0.3.1** (COMMAND_SKILL extended with track-sheet, tracks, frames, compare, visual-check; FIELD_TEST.md
  has the procedure of both 0.3.0 and 0.3.1).
- Automatic review does not see defects in shots without a track (T02 s09) and does not distinguish a head hidden
  behind a backpack (T02 s10); a contact sheet at 1 s intervals remains necessary.
- 0.3.1 – sequential monotony (`sequence_monotony`) relies on the visual formulas `look`, which the agent writes after
  inspecting the framing; without them review reports only `sequence_unassessed` (P3). Finding quality = formula
  quality. Coarse categories (wall = guardrails, peaks = ridge) are a design decision; the thresholds (window film/4
  within 15–30 s, share 60 %, similarity 0.75, min. 3 shots) were not tuned on T01–T03 and are `proposed`.
- 0.3.1 – mismatch on the reference T03: the user perceived monotony in 28–64 s, the tool reports it in 46.1–70.3 s
  (s12, s13, s17, s18). Agreement only in 46–64 s. The tool does not see the 28–46 s section (s08, s09) because it is
  interrupted by the person shot s11 and the shots differ in depth / main subject; conversely, it includes the forest
  shot s18. The thresholds were NOT changed because of this (instruction "do not optimize thresholds only according to
  T01–T03"); the next field test will decide.
- 0.3.1 – the pixel signature (4×3 color grid from 3 frames) is only supplementary data: on T01–T03 it did not
  distinguish a monotonous film from a diverse one (most similar windows T01 0.193, T03 0.183, T02 0.155); it does not
  create a finding by itself.
- 0.3.1 – `alternatives_unexplored` (P3) only with ≥ 3 shots with a known direction and a forward share > 80 %;
  direction is measured only with a recorded `travel_yaw` / `reference_yaw`. For older annotations the direction is
  unknown and the check stays silent.
- 0.3.1 – `visual-check` verifies the origin of the sheet (a sidecar with matching size and modification time of the
  video), the coverage and the form of the description (length, time data). It cannot verify the truthfulness of the
  description – the commitment "do not pretend a visual analysis" remains.
- 0.3.1 – activity: an overnight stay is evidenced by cues (tent / camp / overnight_gear) or by capture dates on
  consecutive days; a one-day bikepacking trip without these cues is estimated as cycling (the user overrides this
  with `--activity`).
- 0.3.1 – field test T04 (case study `case_studies/T04.md`; private records and the 0.3.2 proposal in the private
  version).
  **Fixed in 0.3.2** (areas A–E):
  - the photo sheet with mixed formats contained only the last tile → rgb24 tiles, `xstack` in pages of 6×6,
    dimension check, substitute tile for an undecodable file;
  - a wrong type in `annotations.json` crashed `context` / `review` → type check, stop with a listing of all errors;
    a verbal `subject` (even with the text "yaw") and an area without yaw no longer crash the code (a valid older form
    = warning);
  - render without a link to the timeline → `render/<render_id>/` with an immutable timeline snapshot and a manifest;
    renaming the video does not break the link (content fingerprint); QA checks against the render's snapshot;
  - ingest did not recognize a duplicate export → certain / probable duplicate / visual similarity (warning);
  - incomplete 360 without a warning → `resolution_outlier` (warning signal) + experimental `sector_profile`.
  **Persists:**
  - a 360° photo (`photo_360`) cannot be used in the timeline (area F, separate proposal; when implementing, examine
    separate cache versioning by segment type so that a new media type does not invalidate all renders);
  - `look_dir_measured` (P3) repeats for static shots as informational noise.
- 0.3.2 – known limitations of the new features:
  - the frame-difference thresholds for duplicates (8 / 20 on a 0–255 scale) are `proposed` from a single film (T04:
    duplicate 0.55, different recordings ≥ 36.6); burst photos from the same second may come out as a probable
    duplicate – only a warning;
  - only pairs captured within 2 s of each other or with an identical file identity are compared; an export with a
    different time in the name (renamed file) is not found as a duplicate;
  - `resolution_outlier` needs ≥ 3 360 media of the same kind and a resolution shared by ≥ 2 files; a lower resolution
    may be a legitimate export – the visual check decides;
  - sector anisotropy verified only on 2 + 2 files of T04 (3 frames: incomplete 780/786 spread 3.42/3.20, complete 784/785/787/797 1.20–1.44), without a threshold; pure Python
    computation (~1 s per frame), computed only for outlier media or on request `stills --sectors`;
  - the identity of a renamed video without a manifest and without a fingerprint in the sidecar (sheets before 0.3.2)
    cannot be traced – old projects are not migrated;
  - `qa` rewrites `qa/qa_<video>.json` of the same video (the last run applies); the history is in `links.qa` of the
    manifest;
  - a render without any audio track (photos without music) fails in loudnorm (−inf) – found during the verification
    of 0.3.2, existed already before, not fixed (out of scope).
- 0.3.2 – field test T05 (case study `case_studies/T05.md`, confirmed by the user):
  - **temporal annotation keys off the 0.5 s grid** (`<media_id>@18.6`) are not reported by `validate --annotations`;
    review rounds the shot key to 0.5 s (`studio/review.py`), so such a record is silently not assigned (the shot is
    `clip_unannotated`, without a rating and without `look`). Workaround: write the key on the 0.5 s grid (SKILL.md
    video-vision). Proposal: a warning in validation without an automatic fix – **fixed in 0.3.3 (D)**: a warning
    with the specific key and a proposed fix, pairing unchanged.
- 0.3.2 – field test T06 (case study `case_studies/T06.md`, confirmed by the user):
  - **`track-sheet` with many times across the whole sphere** (9 times, `--yaw -180,180 --step 30`) fails on Windows
    with `WinError 206` because the FFmpeg command line is too long. The tool prints a traceback instead of an error.
    Workaround: batches of ≤ 6 times.
  - **`frames <project>`** (a folder instead of a video) ends with the traceback "ffprobe … Permission denied".
    Workaround: give the path to the video.
  - **rewriting `annotations.json` by a script** discards the tracks added by `tracks --add`, and review then reports
    "bez stopy" (without a track). Workaround: after every rewrite run `tracks --add` again.
  - **the ending map (flat)** cannot hold the last frame, so the final statistics are visible for ~1 s (same as in
    T03). Map animations are not being addressed now.
  - Proposed solutions were in the 0.3.3 proposal (private). **Fixed in 0.3.3** (A track-sheet batches, B path
    validation, C track store); the map holding the last frame remains out of scope (map animations are not addressed).
- 0.3.3 – stabilization version (areas A–F, approved by the user). Known limitations:
  - `--duration auto` is based only on the AMOUNT of material, not on its quality (which is known only after the visual
    inspection); the coefficient 0.30 is calibrated only on T05 and T06 (the agent chose the length itself). For
    T01/T02 (length specified by the user) the estimate would come out longer (135 / 75 s versus 60 / 40 s). Therefore
    it is a starting point, not a limit – the agent adjusts it after the inspection, with a reason.
  - the estimate does not distinguish multiple trips in one source folder (it counts the whole source); it only
    mentions days and sections in a note.
  - the track store protects only tracks written by the `tracks` command (or taken over on its first use); it does not
    restore a track written directly into annotations.json and then deleted by a script.
  - a track conflict (file ≠ store) is always resolved in favor of annotations.json – deliberately (a manual edit is
    newer); a warning in the output points this out.
  - a box for the head only has no type of its own; it is written as `kind: object` (without the `head_cut` check).
