# Security and privacy

## What runs where
- The **toolkit** (`run_studio.py`, `studio/`) runs locally. It uses only the Python standard library and FFmpeg,
  opens no network connections, uploads nothing and calls no paid API.
- The **AI agent** (for example Claude Code) is a separate product. When the agent looks at contact sheets, stills,
  frame sheets or photos, **these images are sent to the agent's provider** under that provider's terms. Text the
  agent reads (file names, catalog, annotations, your prompt) is sent as well.
- **Media egress policy:** for Claude Code the installer adds hooks that technically block sending original videos,
  audio files and audio tracks of films, allow images only from the approved folders (`share_scope.json`), remove
  encoded data from command output, audit every attachment and block on their own errors (fail closed). An image is
  not handed over when its audit record cannot be written. Codex cannot be restricted the same way and is not
  recommended for real media. See [docs/MEDIA_EGRESS.md](docs/MEDIA_EGRESS.md).
- The installer needs no administrator rights and changes nothing outside the tool folder, the chosen workspace and
  the chosen configuration file.

## Your media
- Source media are only read; the toolkit never changes, moves or deletes them (`verify-originals` proves it with
  fingerprints).
- Contact sheets and frames show your trip, the people in it and possibly places, number plates or faces. Before
  using a cloud agent, consider whether everybody in the footage would agree.
- The toolkit does not read GPS coordinates. Map animations you add may show your route; maps and statistics are
  rendered as you exported them.
- Projects (catalog, annotations, renders) are stored only in your projects folder.

## Before sharing a film or a project
- A finished film may contain faces, voices, places and music; you are responsible for consents and licences.
- Project folders and logs contain absolute paths of your computer (user name, folder names). Do not publish them
  without review.
- `music/credits.txt` lists the attributions that a music licence may require.

## Personal profile
A user profile (`profile_dir`) contains personal taste and should be kept outside any public repository. The
default location `profiles/personal/` is excluded from the public scope (`public/denylist.txt`).

## Reporting a vulnerability
The project is not yet public and has no published security contact. Until one is published, report a problem
privately to the maintainer through the channel where you received the tool; do not open a public issue with
details of a vulnerability.
