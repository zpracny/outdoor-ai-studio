# Installing Outdoor AI Studio

In this guide `<tool>` is the folder with the tool (it contains `run_studio.py`) and `<workspace>` is the folder
in which you open your AI agent session. The tool works from any folder on any drive; paths may contain spaces,
diacritics and other Unicode characters (verified: drive C:, a path with spaces, Czech and Japanese characters,
another Windows user profile).

**Supported platform:** Windows 11 (verified). Linux and macOS are **not verified** for real films (on Ubuntu only the automated tests pass in CI).
**AI agent:** Claude Code (verified in practice). Codex (Codex CLI 0.179.0, a test in a clean installation on synthetic
test media only – not a field test): skill installation, visual analysis and basic work with the tools are verified;
a complete successful workflow (that test ended NOT READY) and the direction of a real 360° film are **not
verified** yet.

## 1. Prerequisites (the installer does not install them)
- **Python 3.10 or newer.** Verified with Python 3.13. Only the standard library is used; nothing is installed
  with pip. Without administrator rights: `winget install Python.Python.3.13` or python.org.
- **FFmpeg and ffprobe** with the `v360` filter. Verified with the gyan.dev 9.1 "full" build:
  `winget install Gyan.FFmpeg`. They must be on `PATH`, or their paths are set in the configuration
  ([docs/CONFIGURATION.md](docs/CONFIGURATION.md)).
- **A font** for the labels of contact sheets and QA sheets. On Windows `arial.ttf` from the system fonts is used
  automatically; open fonts (DejaVu Sans, Noto Sans, Liberation Sans) are used as fallbacks. The film itself needs
  no font. No font is shipped with the tool.
- **Intel Quick Sync (QSV)** is optional. Without it everything runs on the CPU (render with `libx264`, contact
  sheets in software).
- **An AI agent that can read images**, for example Claude Code. Without image reading the agent cannot make the
  visual decisions; the skills then stop and offer manual marking.

## 2. Installation with one command
```
powershell -ExecutionPolicy Bypass -File <tool>\install.ps1 -ProjectsDir <projects folder> [-Workspace <workspace>] [-Codex]
```

The installer:
1. **Checks the environment (doctor):** Python, FFmpeg, ffprobe, required filters and encoders, a real QSV test
   encode, font and configuration. If FFmpeg or another required part is missing, it stops, changes nothing and
   says what to install.
2. **Writes the configuration** `<tool>\studio_config.json` **only if no configuration exists yet.** An existing
   file is never changed. The default projects folder is `%USERPROFILE%\OutdoorAIStudio\projekty`. If QSV does not
   work, `hwaccel: none` is written.
3. **Installs the skills for Claude Code** into `<workspace>\.claude\skills` (default `<workspace>` = `<tool>`).
4. **Installs the skills for Codex** (only with `-Codex`) into `<workspace>\.agents\skills` – skill installation verified with Codex CLI 0.179.0, see 4.
5. **Installs the media egress policy for Claude Code** (hooks in `<workspace>\.claude\settings.json`, share scope
   `<workspace>\.claude\oas-media-policy\share_scope.json`): original videos and audio are never sent to the AI
   provider, images only from the approved project folders, every attachment is audited. Details and the limits for
   Codex: [docs/MEDIA_EGRESS.md](docs/MEDIA_EGRESS.md). Skip with `-NoMediaGuard` (not recommended).

Further switches: `-NoClaude` (no Claude Code skills, no media policy), `-ForceSkills` (replace a foreign skill of the same name,
with a backup), `-NoQsvTest` (skip the QSV test encode).

**Running it again is safe:**

| Situation | What the installer does |
|---|---|
| a configuration already exists | keeps it unchanged; `-ProjectsDir` is then not used and the installer says so |
| an installed skill is identical | "beze změny" (unchanged) |
| an unmodified Outdoor AI Studio skill is older | updates it |
| an installed Outdoor AI Studio skill was **edited by the user** | keeps it and ends with exit code 2; replace only with `-ForceSkills` (a backup `SKILL.md.bak-<time>` is kept) |
| an older installation without the installer's record | updates it with a backup `SKILL.md.bak-<time>` and a warning |
| **another skill with the same name** (not from Outdoor AI Studio) | does not overwrite it, warns and ends with exit code 2; replace only with `-ForceSkills`, with a backup |

The installer needs no administrator rights and installs nothing into the system.

Without PowerShell:
```
python <tool>\tools\install.py --projects-dir <folder> [--workspace <workspace>] [--codex] [--no-claude] [--force-skills] [--no-qsv-test] [--no-media-guard]
```

## 3. Checking the environment later
```
powershell -ExecutionPolicy Bypass -File <tool>\doctor.ps1     (also CPU, RAM, GPU and free disk space)
python <tool>\run_studio.py doctor                              (without PowerShell)
python <tool>\run_studio.py config show                         (configuration and where each value came from)
python <tool>\run_studio.py profile show                        (user profile, if any)
```
The result is written to `<tool>\reports\hardware.json` (machine-readable `"result": "ok"` or
`"missing_dependencies"`). The output ends with `RESULT: OK` when everything is fine; `BLOCKER: …` is a missing
required part, `WARNING: …` an optional one. Explanations: [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md).

CLI messages are in English by default. For Czech messages add `--lang cs` to a command, set `OAS_LANG=cs`, or
put `"language": "cs"` into `studio_config.json` (`install.ps1 -Lang cs` / `tools/install.py --lang cs` writes it
into a new configuration). Details: [docs/LANGUAGES.md](docs/LANGUAGES.md).

## 4. Skills by hand, Claude Code and Codex
The source of the skills is `skills/<name>/SKILL.md` (English, canonical) together with the common block
`skills/_common.md`. The installer adds the absolute path of `<tool>` to them, so **after moving the tool to
another folder, install the skills again.** The Czech translations `SKILL.cs.md` are documentation and are not
installed.

- **Claude Code** (verified):
  ```
  python <tool>\tools\install_skills.py <workspace>\.claude\skills
  ```
  A new session opened in `<workspace>` must list the skill `outdoor-video-director`. For all projects of a user:
  `%USERPROFILE%\.claude\skills`.
- **Codex** – skill installation verified with Codex CLI 0.179.0 (complete workflow not verified yet):
  ```
  python <tool>\tools\install_skills.py --agent codex <workspace>\.agents\skills
  ```
  A new Codex session opened in `<workspace>` registers the skills from `<workspace>\.agents\skills`. Codex loads
  `AGENTS.md` only from the folder it works in: if `<workspace>` is not the tool folder, the skill
  `outdoor-video-director` points the agent to `<tool>\AGENTS.md` (in the test it read it). In a sandbox the
  agent must be able to write into the projects folder, e.g. `codex exec --sandbox workspace-write --add-dir
  <projects folder>` (the test also added `<tool>`). Other Codex versions may read another skills folder – check
  the current Codex documentation. If the agent does not see the skill, point it directly to
  `<tool>\skills\outdoor-video-director\SKILL.md` and `<tool>\AGENTS.md`.
- Further options: `--dry-run` (only print the plan) and `--force` (replace a foreign or edited skill, with a
  backup).

## 5. Optional: user profile
A user profile stores your communication language and personal taste (pace, music, composition, photos, maps …).
The tool works fully without it.
```
python <tool>\run_studio.py profile init <folder outside the tool>
set OAS_PROFILE_DIR=<folder outside the tool>
python <tool>\run_studio.py profile check
```
Format and rules: [profiles/README.md](profiles/README.md).

## 6. Tests
```
python <tool>\tools\run_tests.py            (summary: passed / failed / skipped with a reason)
python <tool>\tools\run_tests.py --public   (behave like a public copy without private data)
python -m unittest discover -s tests         (plain unittest, same tests)
```
Missing data or tools mean a **skip with a reason**, never a crash and never a pass. Details:
[docs/TESTING.md](docs/TESTING.md).

## 7. First film
See [QUICKSTART.md](QUICKSTART.md). In short: open a Claude Code session in `<workspace>` and write

```
Use Outdoor AI Studio. Source: <folder with the trip's media>. Aspect ratio: 16:9.
```
The result is in `<project>\output\final.mp4`.

## 8. Checking the tool without an agent
```
python <tool>\run_studio.py --help
python <tool>\run_studio.py frames does-not-exist.mp4
```
The second command must end with `INPUT ERROR [input.path_missing]: frames: path does not exist: …` and exit
code 2 (in Czech `CHYBA VSTUPU [input.path_missing]: …`; the id in brackets is the same in both languages).

## Uninstalling
```
python <tool>\tools\uninstall.py --workspace <workspace>
```
removes only what the installer added and nobody changed since: its own unmodified skills (Claude Code and Codex),
the media policy hooks and an unchanged share scope. Foreign skills, skills you edited, other settings and hooks, the
configuration, your projects and the media audit log are kept. Then delete the tool folder and, if you no longer
need it, `studio_config.json`. Your source media and projects are never touched.
