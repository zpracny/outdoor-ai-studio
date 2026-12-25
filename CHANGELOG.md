# Changelog

`TOOL_VERSION` is the version of the toolkit; `RENDER_VERSION` is the version of the render logic (part of the
segment cache key; it changes only when rendered pixels can change). Test counts are the automated tests of the
development repository at that version.

## 0.4.0 – Public Preview (render 0.2.1)
First public version: an early preview, not 1.0 and not production-ready.
No change of the render, the director rules, the thresholds, the number of skills or the editing workflow.
- **CLI in English and Czech** (P4.1): all messages, help texts, installer messages and generated reports come from
  the catalogs `studio/messages/en.json` / `cs.json` (873 messages, stable ids); English is the default, Czech with
  `--lang cs`, `OAS_LANG=cs` or `"language": "cs"` in `studio_config.json`. Input errors print their id
  (`INPUT ERROR [input.path_missing]`). JSON records keep their text fields and add the ids (`msg_id`, `*_ids`, …)
  and `lang`; verdicts, codes, classification, selection, cache keys and the render do not depend on the language.
  New: `tools/check_i18n.py`, `run_tests.py --lang`, `install.py --lang` / `install.ps1 -Lang`.
  `config show` / doctor report value sources as machine values (`parameter`, `env …`, `file …`, `auto`,
  `default`, `unset`) with a localized `source_text`; doctor JSON adds `result` (`ok` / `missing_dependencies`).
- **Public documentation** in English: README, installation, quick start, architecture, skills, configuration,
  supported media, limitations, troubleshooting, contributing, security; Czech README, quick start and director
  rules as controlled translations.
- **User profile** `profile@1` (`profiles/README.md`): communication language and personal taste kept apart from
  the general rules; commands `profile show|check|init`. Priority: explicit request > profile > general rules >
  defaults; safety rules are never overridden.
- **English skills**: the 20 skills, the common block, `AGENTS.md` and `CLAUDE.md` are canonical in English with
  Czech controlled translations checked by `tools/check_translations.py`.
- **Knowledge base** separated into general rules, activity notes and anonymized case studies.
- **Portability and installation**: configuration with priorities (parameter > `OAS_*` > `studio_config.json` >
  detection > default), no paths of a particular computer, `install.ps1` / `tools/install.py` (repeatable, no
  administrator rights, never overwrites a configuration or a foreign skill), `doctor`, `config show|init`.
- Label font: Arial or open fallbacks; non-ASCII font paths are handled (FFmpeg 9.1 crashes on them).
- Tests divided into categories with a reason for every skip (`tools/run_tests.py`); public-scope check
  `tools/check_public.py`.
- Fix: `fieldtest index` without `--projects` no longer crashes.
- **Agent compatibility** (P5): a clean installation from the public export was tested with Claude Code and with
  Codex CLI 0.179.0 on synthetic test media, each in a new session with only the README prompt. Found and fixed:
  `build-timeline` dropped the source times of a flat shot with `fit` (both agents had to patch the timeline);
  `review` of a 360° clip without `camera_keyframes` ended with a traceback instead of a message. Both have tests
  (`tests/test_agent_compat.py`). Known, not fixed: a silent mix fails in loudness normalization (LIMITATIONS).
- **Autonomous workflow and binding final gate** (P5.1): the default mode is Autonomous – the agent checks the
  preview itself, fixes what it finds and delivers the final without waiting for approval; mode Interactive on
  request (AGENTS.md, CLAUDE.md, outdoor-video-director, video-editing, video-quality-control, audio-design,
  QUICKSTART). New command `ready <project>`: the final gate reuses the readiness of technical QA + review + visual
  check and adds that the video comes from `render`, is a `final` render and has its own QA record (exit 1 = NOT
  READY, record `qa/ready_<video>.json`); an emergency fallback must be documented (`--fallback-note`) and gets at
  best READY WITH KNOWN LIMITATIONS.
- **Media egress policy** (P6): the installer adds Claude Code hooks (`tools/media_guard`) that technically block
  sending original videos, audio files and audio tracks of films to the AI provider, allow images only from the
  folders approved in `share_scope.json`, block encoding of files into text, remove encoded data from command output,
  protect the policy and the agent settings, audit every attachment (provider, tool, media type, path, size, SHA-256,
  decision, reason, result) and block on their own errors (fail closed); `audit.py` lists what a session really sent
  (OK / VIOLATION). Codex cannot be restricted the same way and is not recommended for real footage
  (`docs/MEDIA_EGRESS.md`). `--no-media-guard` skips the policy (not recommended).
- **Audit fail closed** (P6 RC5, found in the owner's review of RC4): a failed write of the audit log used to be
  ignored, so an approved image could be handed over without any record.
  - Now a call is blocked when its record cannot be written. This covers an unavailable or read-only log and a
    missing audit folder, which is no longer re-created.
  - An image handover is authorised (`pending`) before the call and confirmed (`delivered`) after it.
  - A failed confirmation, a missing authorisation or an image changed after authorisation is a security incident
    (`media_incidents.jsonl`, fallback in the temporary folder).
  - `audit.py` reports an image without both records as unaudited (VIOLATION), and lists unfinished handovers and
    blocked calls.
- **Uninstaller** (P6): `tools/uninstall.py` removes only the installer's own unchanged skills and hooks; foreign or
  edited skills, other settings, configuration, projects and audit logs stay.
- **Licence** (P6): Apache License 2.0 (`LICENSE`, `NOTICE`); it covers the toolkit, skills and documentation, not
  media, films, music, maps or personal data.
- **Reproducible public export** (P6): `tools/export_public.py` builds the public distribution from one commit with
  an explicit allowlist, content and secret checks, tests in an isolated copy (English and Czech),
  `PUBLIC_MANIFEST.json` (version, source commit, SHA-256 of every file, check and test results) and a deterministic
  ZIP; `verify` checks a ZIP against its manifest. Public CI (`.github/workflows/ci.yml`): tests on Windows and
  Linux in both languages, translation, documentation, public-scope and secret checks, distribution integrity.
- **Silent mix fixed** (P5.1): loudness normalization is skipped for a mix measured as silent (-inf) or with invalid
  values instead of failing; `audio_mode: silent` in the timeline = digital silence (no artificial sound), checked by
  QA as `audio_silent_as_requested`; an unrequested silent mix = `no_unrequested_silence` (P1). Working renders are
  bit-identical; `RENDER_VERSION` unchanged (the segment cache and the pixels are not affected). Tests
  `tests/test_audio_ready.py`.

## 0.3.3 (render 0.2.1)
Stabilization after field tests T05 and T06.
- `track-sheet` splits long requests into batches (Windows command-line limit).
- Input paths are validated before a command runs: `CHYBA VSTUPU` (input error; since 0.4.0 `INPUT ERROR [input.…]`), exit code 2, nothing created.
- Store of temporal tracks: tracks survive a rewrite of `annotations.json`; `tracks --replace`, `tracks --remove`.
- Warning for annotation keys off the 0.5 s grid, with a proposed key.
- `--duration auto` (default): length estimate from the amount of material, no fixed upper limit; a length given
  by the user always wins; history in `duration_history`.
- No false `look_dir_measured` findings for static scenes or a camera tilted towards a person.
- 261 tests.

## 0.3.2 (render 0.2.1)
Photo contact sheets with mixed formats; type validation of annotations (all errors at once); render identity
(manifest, immutable timeline snapshot); warnings for duplicate sources and incomplete 360° recordings. 205 tests.

## 0.3.1 (render 0.2.1)
Sequence monotony from the visual formula of the framing (`look`); travel direction and exploration of views
(`travel_yaw`, `views_considered`, `stills --ring`); mandatory documented visual check (`visual-check`). Limits are
warnings; findings can be deliberately accepted (`accepted`). 179 tests.

## 0.3.0 (render 0.2.1)
Temporal annotations of moving objects (`tracks`, `track-sheet`), comparison renders (`compare`), separate direction
of every aspect ratio (`adapt-aspect --direct`), context-aware assessment of the foreground. 133 tests.

## 0.2.2 (render 0.2.1 – separate render version introduced)
Score without a visual rating, dense frame sheet of a finished video (`frames`), negative angles in the CLI.
92 tests.

## 0.2.1
Field-test protocol (`fieldtest …`, [docs/FIELD_TEST.md](docs/FIELD_TEST.md)) and an internal regression gate.

## 0.2.0
Generalization: media kind and activity recognition, activity and format profiles, camera planning, maps, pacing,
shot scoring, format reframing, direction review (`review`), `prepare`. 20 skills, knowledge base. 59 tests.

## 0.1.x
First toolkit: media catalog, contact sheets, timeline, `v360` render, photos, audio, QA.
