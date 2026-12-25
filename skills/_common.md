## Context (applies to all Outdoor AI Studio skills)
- Source of this skill: `{R}/skills/<name>/SKILL.md` (canonical English; controlled Czech translation `SKILL.cs.md`;
  installation `python "{R}/tools/install_skills.py" <target>`).
- Rules: `{R}/AGENTS.md`, direction `{R}/docs/EDITORIAL_RULES.md`, contracts `{R}/docs/DATA_CONTRACTS.md`,
  audio `docs/AUDIO.md`, QA `docs/QA.md`. Profiles: `{R}/studio/profiles/activities.json`, `aspects.json`.
- Knowledge base: `{R}/knowledge/` – general rules, activities, known limitations, anonymized case studies.
  A lesson from one film is not a general rule (see knowledge/README.md).
- User profile (personal preferences, communication language): `{CLI} profile show`. Priority: the user's explicit
  current request > user profile > general director recommendations > defaults. Without a profile the general
  rules apply. A profile never overrides safety rules, protection of originals, no overwriting of outputs, music
  licences, technical requirements, technical QA or the visual check.
- Tool: `{CLI} <command> <project>` (Python stdlib + FFmpeg, no paid APIs).
  Commands: init, ingest, classify, context, maps, pacing, prepare, contact, stills [--ring], plan-camera, beats,
  build-timeline, validate, adapt-aspect, render --profile preview|final [--timeline], qa, review, verify-originals,
  frames, track-sheet, tracks, compare, visual-check, ready, fieldtest, profile, config, doctor.
- Change JSON only with Python (json.load/dump), never with sed. After changing render logic raise TOOL_VERSION and add a test.
- Technical QA or a review "OK" is not enough: inspect the sheet of the final and the dense frames of the scenes
  listed by review and record the assessment with `visual-check` (0.3.1) – without it the film is not READY.
  The film is finished only when the final gate `{CLI} ready <project>` says READY or READY WITH KNOWN
  LIMITATIONS (P5.1); default mode Autonomous – do not wait for approval of the preview (AGENTS.md).
- Originals are read-only; the project lives outside the source folder. Do not overwrite a finished output (_v2, _v3…).
- Communication language: what the user explicitly asks for; otherwise `language` from the user profile; otherwise
  the language of the user's message. The language the skills are written in neither determines it nor changes any rule.
  Do not pretend to have done a visual analysis or a listening check – assess only what you actually opened.
