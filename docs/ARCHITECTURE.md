# Architecture

Outdoor AI Studio is a framework in which **an external AI agent makes the visual and editorial decisions** and a
**deterministic toolkit** (Python standard library + FFmpeg) prepares the material, measures, renders and checks.
The toolkit contains no trained model of its own. Everything it decides on its own is measurable (durations,
angles, speeds, loudness, overlaps of rectangles on the sphere); everything that needs eyes is done by the agent
and written down as data.

## Workflow

```mermaid
flowchart TD
  S[Source media<br/>read-only] --> I[Catalog<br/>ingest + classify]
  I --> C[Contact sheets<br/>contact, stills, track-sheet]
  C --> V[Visual analysis<br/>by the AI agent]
  V --> A[annotations.json<br/>motifs, ratings, occlusion, people over time]
  A --> X[context + pacing<br/>activity profile, shot lengths, film length]
  X --> SEL[Scene selection<br/>scoring, diversity]
  SEL --> D[Dramaturgy<br/>opening, journey, climax, ending]
  D --> CAM[Virtual camera<br/>plan-camera, keyframes]
  CAM --> T[timeline.json<br/>build-timeline + validate]
  T --> R[review<br/>direction findings P0–P3]
  R -->|findings| SEL
  R --> REN[FFmpeg render<br/>preview / final]
  REN --> Q[Technical QA + visual check]
  Q -->|NOT READY| SEL
  Q --> F[Final film READY]
```

| Step | Who decides | Tool commands | Main files (in the project folder) |
|---|---|---|---|
| catalog | toolkit; the agent verifies uncertain kinds | `prepare` (= `init`, `ingest`, `classify`, `context`, `maps`, `pacing`, `contact`) | `project.json`, `media.json`, `media_labels.json` |
| visual analysis | **agent** | `contact`, `stills [--ring]`, `track-sheet` | `analysis/contact/…`, `analysis/annotations.json` |
| activity, pace, length | toolkit proposes, **agent** confirms | `context`, `pacing [--duration auto]` | `project.json → duration_history` |
| scene selection, story | **agent** (with measured scores and diversity) | – (skills) | `analysis/shots.json` |
| virtual camera | **agent** chooses targets; toolkit plans and checks motion | `plan-camera`, `tracks` | `analysis/shots.json`, `analysis/tracks.json` |
| timeline | toolkit builds and validates | `build-timeline`, `validate` | `timeline.json` |
| review of the direction | toolkit measures, **agent** resolves or accepts | `review` | `review_*.json` |
| render | toolkit | `render --profile preview|final`, `beats` | `output/*.mp4`, `music/` |
| technical QA | toolkit | `qa`, `verify-originals` | `qa/qa_*.json` |
| visual check | **agent** | `frames`, `visual-check`, `compare` | `qa/*_frames_1s.jpg`, visual-check record |
| other formats | **agent** directs again | `adapt-aspect --direct`, `build-timeline --aspect` | `timeline_<aspect>.json` |

`timeline.json` is the single source of truth of a film. Rendering reads only the timeline and the original files;
it never reads the agent's notes. Outputs are never overwritten; a new version gets `_v2`, `_v3`, …

## Components

| Part | Content |
|---|---|
| `run_studio.py` | entry point of the CLI (`python run_studio.py <command>`) |
| `studio/` | the toolkit, one module per area (below) |
| `studio/profiles/activities.json`, `aspects.json` | activity profiles (pace, camera limits, distractor tolerance) and format profiles (field of view, size caps) |
| `skills/` | 20 skills for the agent ([SKILLS.md](SKILLS.md)); English canonical, Czech controlled translation |
| `docs/EDITORIAL_RULES.md` | the general director rules |
| `knowledge/` | general rules, activity notes, known issues, anonymized case studies |
| `profiles/` | format of the user profile and a template |
| `tools/` | installer, skill installer, test runner, translation and public-scope checks |
| `tests/` | automated tests ([TESTING.md](TESTING.md)) |

### Modules of `studio/`

| Area | Modules |
|---|---|
| catalog and inputs | `ingest` (probe, fingerprint, projection, orientation, capture time), `classify` (media kind from content and metadata), `duplicates`, `sources` (incomplete 360° recordings – warning only), `inputs` (validation of command inputs) |
| material for the agent | `contact` (timed contact sheets of 360° clips and photo sheets), `tracks`, `trackstore` (temporal tracks of moving people and objects), `annotations` (type validation of `annotations.json`) |
| context and pace | `context` (activity, environment, character), `pacing` (shot lengths, rhythm, length proposal), `profiles` |
| direction | `scoring` (shot score, distractors, repetition), `variety` (sequence variety, exploration of 360° perspectives), `maps` (structure of map animations), `aspect` (per-format composition), `camera` (motion over time, occlusion, subject checks), `build` (shot list → timeline), `timeline` (validation and camera interpolation), `review` (direction review) |
| render and audio | `render` (preview and final from the originals), `renders` (render identity and manifest), `music` (tempo and beat phase, standard library only) |
| checks and records | `qa`, `frames`, `visual` (documented visual check), `compare`, `fieldtest` (field-test log and metrics) |
| environment | `config`, `doctor`, `profile`, `common` |

## Rendering
- Reprojection of 360° video with FFmpeg `v360` (equirectangular → flat), with the camera path sent per frame.
- Photos: full-frame crop only when the main subject stays whole; otherwise the whole photo on a subtle blurred fill;
  gentle zoom or pan.
- Map animations: used whole, never cropped; fitted into the frame.
- Audio: music and authentic sound, fades, loudness normalization (`loudnorm`).
- Encoding: `libx264` by default (H.264 High; preview `veryfast` CRF 26 at half size, final `medium` CRF 18) or
  optionally `render --encoder qsv` (`h264_qsv`); AAC 48 kHz stereo, 30 fps, SDR Rec.709. Intel QSV is otherwise
  used only to decode video for contact sheets (`hwaccel`).
- Rendered segments are cached per project; cache keys include the render version and all inputs of a segment.
- `RENDER_VERSION` 0.2.1 – a change of the render logic must raise the version and add a test.

## Who reads what: rules, knowledge, profile
There are four separate layers, so that one user's taste never becomes a rule for everybody:

| Layer | Where | Who may change it | Effect |
|---|---|---|---|
| technical and safety rules | code, `AGENTS.md`, `skills/_common.md` | maintainers (code review) | binding; nothing overrides them (originals read-only, no overwriting, documented QA) |
| general director rules | `docs/EDITORIAL_RULES.md`, `knowledge/general_rules.md` | maintainers, only after a lesson is confirmed on more than one trip | default direction for everybody |
| activity and format profiles | `studio/profiles/*.json`, `knowledge/activities/` | maintainers | measured limits per activity and aspect ratio |
| user profile | `profile_dir` (outside the public distribution) | the user | language and personal taste; read only by the agent (`profile show`), never by the pipeline code |

Priority of a decision: the user's explicit request > user profile > general rules > defaults – except that safety
and technical rules always apply. A lesson from one film is first recorded in a case study; it becomes a general
rule only when it is confirmed on another trip or the user explicitly generalizes it
([knowledge/README.md](../knowledge/README.md)).

## Data contracts
All files written by the agent or the toolkit are described in [DATA_CONTRACTS.md](DATA_CONTRACTS.md). JSON files
are always written with a JSON library (never by text replacement), atomically.

## Field-test records
`fieldtest` keeps a log of how autonomously a film was made (interventions of the user, gaps of the skills,
lessons) and produces a report; see [FIELD_TEST.md](FIELD_TEST.md).
