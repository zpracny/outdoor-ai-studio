# Limitations and verification status

This page says honestly what Outdoor AI Studio can and cannot do today (version 0.4.0 – Public Preview). The detailed technical log of known issues is
[knowledge/known_issues.md](../knowledge/known_issues.md).

**Evidence base.** "Practically verified" means used on six real trips in field tests (T01–T06: cycling and alpine
hiking, Insta360 X4/X5, Claude Code, Windows 11), with a final film checked by the author. Six films of one author is a
small sample: treat every threshold as a heuristic.

## Status matrix

| Area | Capability | Status |
|---|---|---|
| platform | Windows 11 | practically verified |
| | Linux, macOS | unverified for real films; on Linux (Ubuntu, GitHub Actions) the automated test suite passes in English and Czech; macOS is not tested at all; the PowerShell scripts are Windows-only |
| | installation into another folder, drive, user profile, Unicode path | verified in an isolated installation |
| agent | Claude Code | practically verified (also in a clean installation from the public export) |
| | Codex | partly verified with Codex CLI 0.179.0 on synthetic test media (skill installation, visual analysis, basic work with the tools); a complete successful workflow and the direction of a real 360° film **unverified**; media sent by Codex **cannot be restricted technically** (code-mode `audio()` / `image()` bypass hooks) – not recommended for real footage ([MEDIA_EGRESS.md](MEDIA_EGRESS.md)) |
| | other agents | unverified; any agent that can read files and images and run commands may work |
| input | Insta360 X4/X5 equirectangular MP4 exports | practically verified |
| | phone/camera photos (JPEG, PNG) | practically verified |
| | finished TrailMetrics 2D/3D map animations | practically verified (used whole, never cropped) |
| | phone video with sound, HEIC, other 360° cameras | unverified |
| | raw `.insv` / `.insp` | not supported |
| | 360° photos in the timeline | **not implemented** (recognized as `photo_360`, not rendered) |
| activities | cycling (one-day and multi-day), mountain biking, alpine hiking (one day and hut-to-hut) | practically verified |
| | bikepacking with camping, lowland hiking | unverified |
| | family trips, city, nature, combined activities | unverified (`unverified` profiles) |
| output | 16:9 films 40–180 s | practically verified |
| | 9:16 separately directed version | practically verified (40 s) |
| | 1:1 | implemented, tested in automated regression only |
| | films longer than 3 min | unverified |
| | resolution above Full HD, HDR output | not implemented (deliberately capped at Full HD, SDR) |
| analysis | visual analysis, motifs, ratings, story | done by the AI agent; quality depends on the agent |
| | automatic recognition of the activity from pixels | not implemented (tried, rejected) |
| | neural object tracking | **not implemented** – people and objects are tracked from the agent's temporal annotations and interpolated geometrically |
| | sector anisotropy of incomplete 360° clips | experimental (verified on 4 files) |
| | `--duration auto` length estimate | experimental (calibrated on 2 films; based on the amount of material, not its quality) |
| | sequence monotony thresholds | `proposed` (not tuned on reference films) |
| audio | tempo and beat phase | implemented (measurement only) |
| | judging the taste of music | not possible – the agent does not hear music |
| | music in the source folder | unverified |
| interface | CLI messages | English (default) and Czech; other languages not available. Diagnostic images (contact sheets, comparison videos) carry labels in the CLI language; the film itself has no text. Timelines written by `adapt-aspect` store their notes in the CLI language, so the timeline file (and its SHA-256 in the render record) differs between languages while the rendered picture and sound do not. `install.ps1` / `doctor.ps1` print their only pre-Python message in English with a Czech line. Messages of the internal maintainer tools (regression matrix, baselines) stay Czech |
| | documentation and skills | English; Czech for README, QUICKSTART, director rules and skills |

## Important limits
- **The agent is essential.** Without an agent that can read images there is no aesthetic judgement; the toolkit
  does not pretend one. Results depend on the quality and attention of the agent.
- **Heuristics of one author.** Camera speeds, shot lengths, distractor tolerance and monotony thresholds were
  calibrated on trips of one author (bike and alpine hiking, camera on a handlebar, bag or selfie stick).
- **Automatic review is not a visual check.** It does not see defects in shots without a temporal track and cannot
  tell a head hidden behind a backpack; the documented visual check of the final film stays mandatory.
- **`visual-check` cannot verify that a description is true.** It checks the origin of the frame sheet, coverage
  and form of the description; honesty is a rule of the skills.
- **Map animations:** a flat ending map cannot hold its last frame, so final statistics are visible only for about
  1 s; 3D fly-overs are hard to classify automatically.
- **Silent films:** since P5.1 a silent mix no longer stops the render (no loudness normalization on silence or
  invalid measurements). A deliberately silent film is requested with `audio_mode: silent`; an unrequested silent
  mix is reported by technical QA as NOT READY.
- **Long commands on Windows:** very large `track-sheet` requests are split into batches; extremely long FFmpeg
  command lines may still hit the Windows limit.
- **Performance:** 8K HEVC decoding is about real time on a CPU of the Intel 8th generation; a 3-minute film takes
  tens of minutes to render. Minimum hardware has not been established.
- **Privacy:** contact sheets and frames are sent to the AI agent's provider when the agent looks at them. For
  Claude Code the media egress policy restricts this to approved folders and audits it; on native Windows there is no
  OS sandbox for shell commands, so the policy relies on hooks and output filters
  ([MEDIA_EGRESS.md](MEDIA_EGRESS.md), [SECURITY.md](../SECURITY.md)).
  - An image is handed over only after its authorisation is written to the audit log.
  - If the confirmation after delivery fails, the image cannot be recalled. The failure is recorded as a security
    incident and reported by the audit.
- **Version labels:** some internal documents still mention historical version numbers (for example "2.1" for the
  field-test methodology); the tool version is `0.4.0`.

## Tests are not field verification
The automated tests check the toolkit's behaviour on synthetic and anonymized data; they do not prove that a film is
good. See [TESTING.md](TESTING.md) for what they cover and which tests are skipped without private data.
