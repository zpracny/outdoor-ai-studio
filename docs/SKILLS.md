# Skills

A skill is a short instruction file (`skills/<name>/SKILL.md`) that an AI agent loads when it works on one part of
the film. The 20 skills of Outdoor AI Studio describe **the procedure**; the general director rules are in
[EDITORIAL_RULES.md](EDITORIAL_RULES.md) and the binding safety rules in [AGENTS.md](../AGENTS.md) and the common
block `skills/_common.md`, which the installer appends to every skill.

- The English `SKILL.md` is canonical. `SKILL.cs.md` is a controlled Czech translation for readers; it is not
  installed and never contains different rules ([LANGUAGES.md](LANGUAGES.md)).
- Installation: [INSTALL.md](../INSTALL.md) (`tools/install_skills.py`). The agent starts with
  `outdoor-video-director`, which calls the others in order.
- The skills tell the agent which `run_studio.py` command to run, what to look at and what to write down. The
  commands measure and render; the agent decides.

## Overview by stage

| Stage | Skill | Role | Main commands / files |
|---|---|---|---|
| **director** | `outdoor-video-director` | leads the whole film from the source folder to the READY final; derives activity, pace, format and assumptions instead of asking | `prepare`, all stages below |
| **material** | `media-ingest` | catalog: probe, fingerprint, media kind by content and metadata, projection, orientation, capture time | `ingest`, `classify`, `media.json`, `media_labels.json` |
| | `media-chronology` | order of shots and photos by capture time and content; splits a source into separate trips; marks uncertainty | `media.json` |
| | `hardware-resource-manager` | hardware, FFmpeg, QSV, disk and performance; chooses the processing profile and the fallback | `doctor`, `reports/hardware.json` |
| **seeing** | `video-vision` | timed contact sheets of 360° clips and photos, **actual** visual analysis into annotations (motifs, ratings, distractors, occlusion, main subject) | `contact`, `analysis/annotations.json` |
| | `360-scene-explorer` | explores a 360° clip in several directions: travel direction, protagonist, occluded sectors (mount, hands, body, stick), sun, available perspectives | `stills --ring`, `track-sheet` |
| **context** | `activity-context` | recognizes the activity (cycling, bikepacking, hiking, alpine hiking, family trip, city, nature, combinations), environment and character; selects the editing profile | `context` |
| | `adaptive-pacing` | shot lengths and editing pace by activity, story, film length, aspect ratio and music tempo | `pacing [--duration auto]` |
| **selection** | `outdoor-shot-scoring` | adaptive shot score (aesthetics, story, composition, environment, technique, natural motion, originality, continuity) with evidence and confidence | `review`, `annotations.json` |
| | `shot-diversity` | diverse, connected shots without fixed quotas; watches similar neighbouring compositions and repeated motifs | `review` |
| | `outdoor-anti-monotony` | shot lengths by activity, runs of the same class, share of person and map shots, machine-like rhythm, repetition | `review` |
| **story** | `outdoor-storytelling` | an authentic story at the target length: strong opening, journey, development, a real climax, a natural ending; valid timeline | `shots.json`, `build-timeline`, `validate` |
| | `photo-storytelling` | places photos into the story; full-screen crop only if nothing essential disappears, otherwise the whole photo on a subtle background; gentle zoom/pan | `shots.json` |
| | `map-storytelling` | includes user-supplied map animations and overviews (opening, progress, ending); protects labels, route and statistics; never invents geography | `maps` |
| **camera and format** | `360-virtual-camera` | camera move inside a 360° clip over time: motivated turn, ease-in/out, angular speed, hold on target, horizon, field of view, occlusion and distortion of people | `plan-camera`, `tracks` |
| | `aspect-ratio-director` | separately composed and edited 16:9, 9:16 and 1:1 versions; reframing from 360°, own photo crops, maps uncropped | `adapt-aspect --direct`, `build-timeline --aspect` |
| **picture and sound** | `color-grading` | natural, unified exposure, contrast and colour of shots and photos, no stylization | `timeline.json` |
| | `audio-design` | legally usable music with a verified licence, mixed with authentic sound | `beats`, `music/music_manifest.json`, `music/credits.txt` |
| **render and control** | `video-editing` | preview and final MP4 from `timeline.json`, from the originals, in all three aspect ratios | `render --profile preview|final` |
| | `video-quality-control` | independent technical and editorial check of the rendered film (QA + review + documented visual check); verdict READY / NOT READY | `qa`, `review`, `frames`, `visual-check` |

## What the skills require from the agent
- **Look before judging.** An aesthetic decision is only allowed about what the agent has actually opened. An
  agent that cannot read images stops and offers manual marking.
- **Write evidence.** Annotations, accepted findings and the visual check carry times, files and reasons.
- **Never touch originals**, never overwrite outputs, change JSON only with a JSON library.
- **Do not tune numbers to pass a check.** Limits are warnings: a finding is resolved by selection, order or
  another perspective, or deliberately accepted with a reason (P2/P3 only; P0/P1 never).
- **Report honestly**: executed vs. not executed tests, assumptions, limitations.

## Changing a skill
See [LANGUAGES.md](LANGUAGES.md) and [CONTRIBUTING.md](../CONTRIBUTING.md): change the English file, update the
Czech translation in the same change, run `python tools/check_translations.py`, have the meaning reviewed,
then stamp the translation.
