# Outdoor AI Studio

**Turn raw outdoor footage into cinematic travel films with AI agents.**

Outdoor AI Studio is an **AI-assisted video editing framework** for outdoor and travel films: cycling, bikepacking,
hiking and alpine hiking, family trips, cities and nature. It turns a folder of Insta360 360° videos, conventional
videos, photos and map animations into a finished, directed film in 16:9, 9:16 or 1:1.

It is **not** a trained AI model and **not** a standalone application. The visual judgement – which scenes are
strong, where to point the virtual camera, how to build the story – is made by an external AI agent that can look at
images (practically used: **Claude Code**). Outdoor AI Studio gives that agent a set of 20 skills, director rules and
a deterministic Python + FFmpeg toolkit that measures, renders and checks everything the agent decides.

> **Public Preview.** This is an early public version (0.4.x), not a 1.0 and not production-ready. The quality of
> scene selection and direction depends on the capabilities of the AI agent you use; not every feature works with
> every agent (see the status table and [docs/LIMITATIONS.md](docs/LIMITATIONS.md)).

**Highlights:** 360° video (Insta360) with a planned virtual camera · cycling, bikepacking and hiking · conventional
video and photos · finished map animations · a separately directed film per aspect ratio (16:9, 9:16, 1:1) ·
rendering locally with FFmpeg · originals are never changed · media sent to the AI provider are restricted and
audited ([docs/MEDIA_EGRESS.md](docs/MEDIA_EGRESS.md)).

| | |
|---|---|
| Status | **0.4.0 – Public Preview**: an early public version, not 1.0 and not production-ready |
| Render engine | `RENDER_VERSION` 0.2.1 |
| Verified environment | Windows 11, Python 3.13, FFmpeg 9.1 (gyan.dev full build), Claude Code |
| Partly verified | Codex CLI 0.179.0 – skill installation, visual analysis and basic work with the tools (synthetic test media only) |
| Not verified | Codex: a complete successful workflow and the direction of a real 360° film; Linux (only the automated tests pass in CI on Ubuntu; no real film), macOS |
| AI agents | **Claude Code**: supported and used for all field-test films, with a technical media egress policy (hooks). **Codex**: partly verified, its media cannot be restricted technically – **not recommended for real footage** ([docs/MEDIA_EGRESS.md](docs/MEDIA_EGRESS.md)) |
| Licence | [Apache License 2.0](LICENSE) for the toolkit code, skills and documentation ([NOTICE](NOTICE)); it does not cover your media, films, music or maps |

## What it does
- **Catalogs the media** of a trip: probe, fingerprint, media kind by content and metadata (360° video, flat video,
  photo, map animation, graphic, music), projection, orientation and capture time; splits by day and marks
  uncertain cases instead of guessing.
- **Prepares the material for visual analysis**: timed contact sheets of 360° clips in several view directions,
  photo sheets, stills around the sphere and time-lapse sheets for moving people.
- **Lets the agent direct the film**: the agent inspects the sheets and records what it actually saw (motifs,
  ratings, distractors, occluded sectors, main subject, people over time) in `annotations.json`.
- **Plans a virtual camera** inside each 360° clip: motivated, smooth turns with ease-in/ease-out, hold on the
  target, horizon and field of view per aspect ratio, no physically impossible viewpoints.
- **Builds a validated timeline** at the target length and **renders** preview and final MP4 from the originals
  (FFmpeg `v360`, photos with subtle fill, map animations uncropped, music and loudness normalization).
- **Reviews the direction** automatically (camera speed over time, occlusion, cut-off people, repetition, monotony,
  opening, climax and ending, pacing) and runs **technical QA** (duration, frames, codecs, loudness, black frames,
  originals unchanged).
- **Requires a documented visual check** of the final film before it is called READY.
- **Never touches the originals**: sources are read-only, outputs are never overwritten (`_v2`, `_v3`, …).

## Typical uses
- A 40–90 s social clip or a 2–3 min trip film from a day of 360° cycling footage.
- A multi-day hiking traverse told as a story with a real climax and a natural ending.
- A separate vertical (9:16) version directed for the format, not just cropped from 16:9.
- A trip film that combines 360° clips, phone photos and a finished route animation (for example from
  TrailMetrics).

## How the agent, Python and FFmpeg work together

| Part | Role |
|---|---|
| **AI agent** (Claude Code; Codex partly verified) | reads the skills, looks at the contact sheets, writes annotations, chooses scenes, story, camera and music, decides about findings, performs the visual check |
| **20 skills** (`skills/`) and director rules (`docs/EDITORIAL_RULES.md`) | the procedure and the general rules the agent follows |
| **Python toolkit** (`run_studio.py`, `studio/`, standard library only) | catalog, contact sheets, measurements, camera planning, timeline validation, review, QA, records |
| **FFmpeg / ffprobe** | decoding, 360° reprojection (`v360`), rendering, loudness, analysis |
| **User profile** (optional, `profiles/`) | the user's language and personal taste; never overrides safety or technical rules |

```mermaid
flowchart LR
  A[Source media] --> B[Catalog<br/>media-ingest]
  B --> C[Visual analysis<br/>by the AI agent]
  C --> D[Annotations]
  D --> E[Scene selection]
  E --> F[Dramaturgy]
  F --> G[Virtual camera]
  G --> H[Timeline]
  H --> I[FFmpeg render]
  I --> J[Technical and<br/>visual QA]
  J --> K[Final film]
  J -. findings .-> E
```

Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/SKILLS.md](docs/SKILLS.md).

## How the skills work
- **What a skill is.** A skill is a Markdown instruction file (`skills/<name>/SKILL.md`). The installer copies the
  20 skills into `<working folder>\.claude\skills`, where Claude Code loads them.
- **Who leads.** The skill `outdoor-video-director` leads the film. It calls the others when they are needed:
  - catalog and chronology;
  - visual analysis of the contact sheets;
  - story, pacing and variety;
  - virtual camera and aspect ratio;
  - photos and maps;
  - audio and colour;
  - quality control.
- **What the agent does with them.** A skill tells the agent which `run_studio.py` commands to run, what to look at
  and what to record (for example `annotations.json`, `shots.json`). A skill runs no code itself. The toolkit checks
  every decision: timeline validation, review and technical QA. The final gate `ready` decides whether the film is
  finished.
- **Removing them.** `tools/uninstall.py` removes only the skills it installed and you did not change.
- **Codex.** With `--codex` the installer also copies the skills into `<working folder>\.agents\skills`. Codex is
  not recommended for real footage (see the status table).

Overview of all 20 skills: [docs/SKILLS.md](docs/SKILLS.md).

## Installation (short)
Requirements: Windows 11, Python 3.10+ (no pip packages), FFmpeg + ffprobe with the `v360` filter, an AI agent that
can read images (Claude Code).

```
winget install Python.Python.3.13
winget install Gyan.FFmpeg
powershell -ExecutionPolicy Bypass -File <tool folder>\install.ps1 -ProjectsDir <projects folder> -Workspace <working folder>
```
The installer checks the environment, writes a configuration only if none exists, installs the skills for
Claude Code into `<working folder>\.claude\skills` and the media egress policy (originals and audio are never sent
to the AI provider, contact sheets only from approved folders, every attachment audited). It needs no administrator
rights and can be run again safely; `python tools/uninstall.py --workspace <working folder>` removes only what it
added. Full guide: [INSTALL.md](INSTALL.md).

## Your first film
1. Install (above) and run `python run_studio.py doctor`. It must end with `RESULT: OK`.
2. Put the media of one trip into one folder. This can be 360° MP4 exported from Insta360 Studio, phone videos and
   photos, and optionally finished map animations and music you hold the rights to. The folder is only read.
3. Open a new Claude Code session in the working folder and check that it lists the skill
   `outdoor-video-director`.
4. Write the minimal prompt below. The agent:
   - creates the project;
   - looks at the contact sheets and builds the story and camera;
   - renders and checks a preview;
   - renders `output\final.mp4`.
5. The film is finished only when the final gate `ready` says READY (or READY WITH KNOWN LIMITATIONS). Watch it
   yourself: the agent does not hear music, and taste is yours.

Step by step, with the outputs and where to find them: [QUICKSTART.md](QUICKSTART.md).

## Minimal prompt
Open a new Claude Code session in the working folder and write:

```
Use Outdoor AI Studio. Source: D:\Trips\<trip folder>. Aspect ratio: 16:9.
```

That is enough: the agent proposes the length from the material, recognizes the activity, renders the maximum
resolution for the aspect ratio, checks and fixes the film itself (mode Autonomous, the default; `Mode:
Interactive` to review the preview first) and reports its assumptions and the final gate `ready`. More examples: [QUICKSTART.md](QUICKSTART.md).

## Examples
```
Use Outdoor AI Studio. Source: D:\Trips\Mountains-2025. Length: 3 min. Aspect ratio: 16:9.
Use Outdoor AI Studio. Source: D:\Trips\Bike-day. Aspect ratio: 9:16. Activity: cycling. Wish: more views, less map.
Use Outdoor AI Studio. Source: D:\Trips\Coast. Length: 60 s. Aspect ratio: 1:1. Music: D:\Music\track.mp3 (I hold the rights).
```
The toolkit can also be used directly, for example `python run_studio.py prepare <project> --source <folder>
--aspect 16:9` or `python run_studio.py --help`.

## Supported formats
- **Input:** `.mp4`, `.mov`, `.m4v` video (stitched equirectangular 360° from Insta360 Studio, or flat);
  `.jpg`, `.jpeg`, `.png` photos (`.heic` if the FFmpeg build decodes it – not tested on real material);
  `.mp3`, `.wav`, `.m4a`, `.aac`, `.ogg`, `.oga`, `.flac`, `.opus` audio; map animations as finished videos.
- **Not supported:** raw `.insv` / `.insp` files (export them from Insta360 Studio first) and 360° photos in the
  timeline (recognized, but not rendered).
- **Output:** MP4, H.264 + AAC 48 kHz stereo, 30 fps (default), SDR Rec.709; 16:9 1920×1080, 9:16 1080×1920, 1:1 1080×1080
  (Full HD maximum); a half-size preview.

Details: [docs/SUPPORTED_MEDIA.md](docs/SUPPORTED_MEDIA.md).

## Hardware
Designed for an ordinary computer with integrated graphics. Measured on an Intel Core i5-8500 with 32 GB RAM and
Intel UHD 630: 8K HEVC decoding ≈ 1× real time on the CPU, ≈ 2.4× with Intel Quick Sync (QSV). Rendering an
animated 360° shot takes roughly 3–12 s per second of film; a preview is faster than the final.
- QSV is optional; without it everything runs on the CPU (`libx264`).
- A dedicated GPU is not required and not used.
- Minimum RAM and CPU have not been established; only the configuration above is measured.
- Disk: rendered segments are cached inside each project folder.

## Capability status
Practically verified = used on real trips in field tests (six films, Claude Code, Windows 11).

| Status | Capabilities |
|---|---|
| **Practically verified** | cataloging and media kinds of 360° video, photos and map animations; contact sheets and visual analysis by the agent; activity recognition for cycling and alpine hiking; virtual camera planning and temporal tracks of people; 16:9 films of 40–180 s; a separately directed 9:16 version; review, technical QA and documented visual check; music with verified CC licences; finished TrailMetrics map animations; installation on another drive and user profile |
| **Verified only on synthetic test media** (not a field test) | a clean installation from the public export with Claude Code and Codex; Codex: skill installation, visual analysis and basic work with the tools |
| **Implemented, verified only by automated tests** | 1:1 output (rendered in regression tests only); duplicate source detection; input path validation; configuration, doctor and installer on a clean Windows profile |
| **Experimental** | sector anisotropy of partially recorded 360° clips; `--duration auto` length estimate (calibrated on 2 films); monotony thresholds of visual formulas (`proposed`) |
| **Not yet verified** | Codex: a complete successful workflow and the direction of a real 360° film; Linux (beyond the automated tests in CI) and macOS; phone video with sound; HEIC; music placed in the source folder; family, city and nature trips; combined activities; films longer than 3 min |
| **Not implemented** | 360° photos in the timeline; neural / automatic object tracking (people are tracked from the agent's annotations); raw `.insv` files; HDR tone mapping; holding the last frame of a flat map animation; CLI messages in languages other than English and Czech |
| **Planned** | 360° photos; a film from a real trip with Codex |

The AI agent does the visual decisions. The toolkit has no neural model of its own and cannot judge aesthetics
without the agent. The agent does not hear music: tempo and beats are measured, taste must be judged by the user.

## Tests
`python tools/run_tests.py` reports passed, failed and skipped tests separately and never counts a skipped test as
passed. Some tests need private reference projects of the original development computer; a public copy skips them
with a reason. Results at the time of writing:

| Environment | Run | Passed | Failed | Skipped |
|---|---|---|---|---|
| development repository with private reference data | 394 | 393 | 0 | 1 (private reference projects) |
| exported public copy (private data and Git absent), English and Czech | 394 | 386 | 0 | 8 (7 private reference data, 1 Git-only check) |
| CI (GitHub Actions): Windows and Ubuntu, English and Czech, public mode | 394 | 387 (Windows) / 386 (Ubuntu) | 0 | 7 / 8 (7 private reference data; on Ubuntu also 1 Windows-only check) |

These numbers are internal results of the development repository, not results of independent users.
See [docs/TESTING.md](docs/TESTING.md).

## Architecture overview
- `run_studio.py`, `studio/` – the toolkit (CLI `python run_studio.py <command>`), activity and format profiles in
  `studio/profiles/*.json`.
- `skills/` – 20 skills (English canonical, Czech controlled translation), installed by `tools/install_skills.py`.
- `docs/` – director rules, data contracts, QA, audio, architecture, configuration, media, limitations.
- `knowledge/` – general knowledge base and anonymized case studies of six field tests.
- `profiles/` – user profile format and a template; personal profiles stay outside the public distribution.
- `templates/`, `tests/`, `tools/` – input templates, automated tests, installer and checks.

## Documentation

| Document | Content |
|---|---|
| [INSTALL.md](INSTALL.md) | installation, doctor, skills for Claude Code and Codex |
| [QUICKSTART.md](QUICKSTART.md) | the first film, prompts, what the agent does, outputs |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | workflow, modules, data files, profile separation |
| [docs/SKILLS.md](docs/SKILLS.md) | the 20 skills and their roles |
| [docs/CONFIGURATION.md](docs/CONFIGURATION.md) | configuration, environment variables, user profile |
| [docs/SUPPORTED_MEDIA.md](docs/SUPPORTED_MEDIA.md) | input and output formats |
| [docs/LIMITATIONS.md](docs/LIMITATIONS.md) | known limitations and verification status |
| [docs/MEDIA_EGRESS.md](docs/MEDIA_EGRESS.md) | what the AI agent may send to its provider; Claude Code vs Codex |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | doctor messages and common problems |
| [docs/EDITORIAL_RULES.md](docs/EDITORIAL_RULES.md) | general director rules |
| [docs/DATA_CONTRACTS.md](docs/DATA_CONTRACTS.md), [docs/QA.md](docs/QA.md), [docs/AUDIO.md](docs/AUDIO.md) | data contracts, QA, audio |
| [docs/FIELD_TEST.md](docs/FIELD_TEST.md), [docs/TESTING.md](docs/TESTING.md) | field-test protocol, automated tests |
| [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), [CHANGELOG.md](CHANGELOG.md), [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) | project rules, security and privacy, changes, third-party software |
| [README.cs.md](README.cs.md) | Czech version of this page |

Available in Czech: this page ([README.cs.md](README.cs.md); the English original is README.md),
[QUICKSTART.cs.md](QUICKSTART.cs.md), the director rules [docs/EDITORIAL_RULES.cs.md](docs/EDITORIAL_RULES.cs.md)
and the Czech translations of the skills (`SKILL.cs.md`). The rest of the documentation is in English. CLI messages are in English by default and in
Czech with `--lang cs`, `OAS_LANG=cs` or `"language": "cs"` in the configuration ([docs/LANGUAGES.md](docs/LANGUAGES.md)).

## Known limitations (summary)
- The agent must be able to read images; without it the toolkit stops the aesthetic decisions and offers manual
  marking instead of pretending.
- All thresholds are heuristics calibrated on trips of one author (cycling and alpine hiking, Insta360 X4/X5 on a
  handlebar, bag or selfie stick). Other activities and cameras are not verified.
- CLI messages are available in English (default) and Czech only; the documentation and skills are canonical in
  English (selected Czech translations exist).
- Contact sheets are images of your trip and are sent to the AI agent's provider when the agent looks at them. The
  media egress policy limits this for Claude Code; Codex cannot be limited the same way. See
  [docs/MEDIA_EGRESS.md](docs/MEDIA_EGRESS.md) and [SECURITY.md](SECURITY.md).
- The media egress policy for Claude Code works through hooks and output filters and has known gaps:
  - Native Windows has no OS sandbox for shell commands, so a determined agent could encode data in a form the
    filters do not recognise.
  - An image that `Read` has already delivered cannot be recalled. A failure after delivery is only recorded as a
    security incident and reported by the audit.
  - Starting Claude Code with other settings bypasses the project hooks.

  Details: [docs/MEDIA_EGRESS.md](docs/MEDIA_EGRESS.md) → Known gaps.

Full list: [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

## Trademarks
Insta360, Claude, Claude Code, Codex, TrailMetrics and FFmpeg are trademarks of their respective owners. Outdoor AI
Studio is an independent project and is not affiliated with or endorsed by any of them.
