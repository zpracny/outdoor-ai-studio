# Outdoor AI Studio 0.4.0 – Public Preview

The first public version of Outdoor AI Studio: a toolkit and 20 skills that let an AI agent turn 360° videos,
conventional videos, photos and finished map animations from a trip into a directed travel film, rendered locally
with FFmpeg. **This is an early preview, not 1.0 and not production-ready.**

## What is included
- The Python toolkit (`run_studio.py`, standard library only) with catalog, contact sheets, virtual camera planning,
  timeline validation, render, review, technical QA, visual-check records and the final gate `ready`.
- 20 skills for the agent (English, with Czech controlled translations) and the general director rules.
- Installer and uninstaller for Claude Code (and skill installation for Codex), `doctor` diagnostics.
- CLI messages in English (default) and Czech.
- **Media egress policy for Claude Code:** original videos and audio are never sent to the AI provider, images only
  from approved folders, every attachment audited, fail closed: an image is not handed over when its audit record
  cannot be written ([docs/MEDIA_EGRESS.md](MEDIA_EGRESS.md)).
- Reproducible distribution: `PUBLIC_MANIFEST.json` with the source commit and the SHA-256 of every file.

## Supported agents
- **Claude Code:** supported; all field-test films were made with it.
- **Codex CLI:** partly verified on synthetic media. Its media cannot be restricted technically; **not recommended
  for real footage**.

The quality of scene selection and direction depends on the AI agent. Not every feature is verified with every
agent.

## Requirements
Windows 11 (Linux: only the automated tests pass in CI on Ubuntu; macOS not tested), Python 3.10+, FFmpeg + ffprobe with the `v360` filter, an AI agent
that can read images. See [INSTALL.md](../INSTALL.md) and [QUICKSTART.md](../QUICKSTART.md).

## Known limitations
See [docs/LIMITATIONS.md](LIMITATIONS.md). In short: thresholds are calibrated on one author's cycling and hiking
trips; 360° photos and raw `.insv` files are not rendered; no OS sandbox for agent shell commands on native Windows;
the agent does not hear music.

## Licence
Apache License 2.0 for the toolkit, skills and documentation ([LICENSE](../LICENSE), [NOTICE](../NOTICE)). It does
not cover your media, films, music, maps or personal data. No sample films are included in this release.

## Verifying the download
Compare the SHA-256 of the ZIP with the published `.sha256` file, then
`python tools/export_public.py verify <zip>` checks every file against `PUBLIC_MANIFEST.json`.
