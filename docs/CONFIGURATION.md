# Configuration

The configuration only says **where** things are on this computer and in which language the CLI speaks. It has no
influence on the editing workflow, the director rules or the render. Without any configuration the tool uses the font `arial.ttf` (or an open fallback),
FFmpeg from `PATH`, and tries Intel QSV with a software fallback.

Implementation: `studio/config.py`. The current values and where each one came from:
`python run_studio.py config show`.

## Priority
For each value the first one that is set wins:

| # | Source | Example |
|---|---|---|
| 1 | **command parameter** | `fieldtest index --projects D:\Films\projects` |
| 2 | **environment variable** `OAS_*` | `set OAS_PROJECTS_DIR=D:\Films\projects` |
| 3 | **file `studio_config.json`** (the first that exists, see below) | `"projects_dir": "D:/Films/projects"` |
| 4 | **automatic detection** | font from the system fonts, FFmpeg from `PATH`, a sibling folder `Projekty`/`projects` |
| 5 | **default** | `hwaccel: qsv` (tries QSV, otherwise software), `language: en` |

The CLI language has the same order with its own names: option `--lang en|cs` > `OAS_LANG` > `language` in the file
> `en` ([LANGUAGES.md](LANGUAGES.md)).

The configuration file is looked up in this order and only the **first one found** is used:
1. `OAS_CONFIG` – path to a file. When the variable is set, the file must exist, otherwise it is an error.
2. `<tool>\studio_config.json` – created by the installer.
3. `%APPDATA%\OutdoorAIStudio\studio_config.json` (outside Windows `~/.config/outdoor-ai-studio/`; not verified).

Relative paths in the file are resolved from the file's folder. `null` means automatic. Keys starting with `_` are
comments. An unknown key is an error, so that a typo is not silently ignored.

## Keys

| Key | Variable | Meaning | Automatic |
|---|---|---|---|
| `projects_dir` | `OAS_PROJECTS_DIR` | folder of the film projects | a sibling folder `Projekty` or `projects` next to the tool folder, otherwise not set |
| `font_file` | `OAS_FONT_FILE` | `.ttf` font for the labels of contact sheets, stills, frame sheets and QA sheets | system fonts in this order: arial, DejaVuSans, NotoSans, LiberationSans, segoeui, verdana, tahoma |
| `ffmpeg`, `ffprobe` | `OAS_FFMPEG`, `OAS_FFPROBE` | path to the program | `PATH` |
| `hwaccel` | `OAS_HWACCEL` | `qsv` (try Intel QSV when decoding video for contact sheets, otherwise software) or `none` (CPU only); the parameter `--no-hw` always wins | `qsv` |
| `profile_dir` | `OAS_PROFILE_DIR` | folder of the user profile with `profile.json` (language and personal taste, format: [profiles/README.md](../profiles/README.md)); may be outside the repository; `none` = no profile; a set but missing folder is an error | `profiles/personal/` in the tool folder if it contains `profile.json`, otherwise no profile |
| `language` | `OAS_LANG` (option `--lang`) | language of the CLI messages: `en` or `cs`; any other value is an error; independent of the language the agent speaks (`language` in the user profile) | `en` |
| `sources_dirs` | `OAS_SOURCES_DIRS` (separated by `;`) | internal regression tests only: folders with the source media of reference projects | subfolders of a sibling folder `Podklady` |

Example file: [templates/studio_config.example.json](../templates/studio_config.example.json).
`python run_studio.py config init --projects-dir <folder>` creates a new file; it never overwrites an existing one.
`config show` lists every value with its `source` as a machine value (`parameter`, `env OAS_…`, `file <path>`,
`auto`, `default`, `unset`) and `source_text` in the CLI language.

## Invalid configuration
The tool stops with an understandable message and runs nothing. The message names the file; for a JSON error the
line and column; an unknown key or a value of a wrong type or with an invalid value; `OAS_CONFIG` without a file; a
font or FFmpeg from the configuration that does not exist.

## User profile
The profile (`profile_dir`) is read only by the agent (`python run_studio.py profile show`). It sets the
communication language and personal taste. It never changes rules, thresholds, the render or safety rules, and
no pipeline code reads it. Priority: the user's explicit request > profile > general rules > defaults. Commands:
`profile show`, `profile check`, `profile init <folder>`. Details: [profiles/README.md](../profiles/README.md).

## Font and FFmpeg on Windows
- Verified with FFmpeg 9.1 (gyan.dev): the `drawtext` filter **crashes** (access violation) when the font path
  contains a non-ASCII character – a Czech user name such as `C:\Users\Jiří\…` is enough. Spaces are fine.
- For a non-ASCII path the tool therefore uses the 8.3 short form of the path. If that is not available, it copies
  the font unchanged into a per-user folder without diacritics: `<tool>\.cache\fonts` or the user's TEMP
  (`%TEMP%\OutdoorAIStudio\fonts`). Folders shared by all users (`%PUBLIC%`, `%ProgramData%`) are deliberately not
  used.
- The same font file means the same pixels (test `test_P22`). If nothing works, the tool prints a clear error.
- System fonts in `C:\Windows\Fonts` have ASCII paths and are used as they are.
- No font is distributed with the tool.

## Effect on rendering and cache
- The film render (`studio/render.py`) does **not** use the font. Segment cache keys do not contain the font, so a
  different font never leads to a wrong cached segment.
- A different font changes only the labels of diagnostic images (contact sheets, stills, frame sheets, QA sheets,
  comparisons). They are not cached and are created again on every run.
- `RENDER_VERSION` stays 0.2.1.
