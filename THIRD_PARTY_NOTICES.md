# Third-party notices

Outdoor AI Studio itself is licensed under the [Apache License 2.0](LICENSE) (see also [NOTICE](NOTICE)). That
licence covers only the project's own files; it is not a licence for any film, music, photo, map or personal data.
This page lists the third-party software, services and content that the tool **uses** or that users typically
combine with it, and states which of them are **distributed** with the tool.

## Distributed with the tool
Only the project's own source code, documentation, skills, templates and test data. No third-party code, binaries,
fonts, music, maps, images or videos are included.

| Item | Origin | Note |
|---|---|---|
| `studio/`, `tools/`, `run_studio.py`, `*.ps1` | the project | Python standard library only, no copied third-party code |
| `skills/`, `docs/`, `knowledge/`, `profiles/`, `templates/` | the project | `knowledge/case_studies/` are anonymized descriptions of the author's own field tests |
| `tests/fixtures/*.json` | the project | anonymized JSON derived from the author's own projects (no media, no personal data) |

## Required, not distributed (installed by the user)

| Software | Used for | Licence (of the upstream project) | Note |
|---|---|---|---|
| Python 3.10+ | runs the toolkit | PSF License | only the standard library is used |
| FFmpeg / ffprobe | decoding, `v360` reprojection, rendering, analysis | LGPL 2.1+, or GPL 2+/3 depending on the build | the verified gyan.dev "full" build includes GPL components such as `libx264` and is therefore GPL; the tool calls FFmpeg as a separate program and does not link to it |
| libx264 (inside FFmpeg) | H.264 encoding | GPL 2+ | part of the user's FFmpeg build |
| an AI agent (for example Claude Code; Codex unverified) | visual decisions | proprietary service, provider's terms | images and text the agent reads are sent to the provider ([SECURITY.md](SECURITY.md)) |

Videos rendered with FFmpeg are not covered by FFmpeg's licence. Patent and codec licensing of H.264/AAC in your
country is the user's responsibility.

## Used if present on the computer, not distributed

| Item | Used for | Note |
|---|---|---|
| system font Arial (`arial.ttf`) | labels of contact sheets and QA sheets only, never in the film | Microsoft font installed with Windows; not copied into the tool (a per-user cache copy may be made for non-ASCII paths) |
| DejaVu Sans, Noto Sans, Liberation Sans | fallback label fonts | open font licences; used only if installed |
| Intel Quick Sync (QSV) | optional hardware decoding/encoding | through the user's FFmpeg build and drivers |

## Content supplied by the user
The tool does not supply or license any content. The user is responsible for the rights to:
- **videos and photos** and the consent of people who appear in them;
- **music** – the agent records the licence and attribution in `music/music_manifest.json` and
  `music/credits.txt`; Creative Commons music usually requires attribution in the published film;
- **map animations and route statistics** (for example exports from TrailMetrics) – governed by the terms of the
  map service and the underlying map data (often OpenStreetMap, ODbL, which requires attribution);
- **other images or graphics**.

## Trademarks
Insta360, Claude, Claude Code, Codex, TrailMetrics, FFmpeg, Intel and Arial are names or trademarks of their
respective owners. Outdoor AI Studio is an independent project and is not affiliated with or endorsed by them.
