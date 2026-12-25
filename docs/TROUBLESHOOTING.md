# Troubleshooting

CLI messages are in English by default (`--lang cs` / `OAS_LANG=cs` / `"language": "cs"` = Czech, see
[LANGUAGES.md](LANGUAGES.md)). Input errors carry a stable id in brackets (`[input.path_missing]`) that is the same in
both languages; search for the id, not for the wording.

## Environment check (doctor)
```
powershell -ExecutionPolicy Bypass -File <tool>\doctor.ps1 [--no-qsv-test] [--out <file>]
python <tool>\run_studio.py doctor [--no-qsv-test] [--json] [--out <file> | --no-report]
```
`doctor.ps1` additionally reads CPU, RAM, GPU and free disk space from Windows and then runs the same check in
Python (`studio/doctor.py`). The result is written to `reports\hardware.json`, which the skill
`hardware-resource-manager` reads. Nothing is installed or changed.

| Area | Check | Missing → |
|---|---|---|
| Python | version ≥ 3.10 | `BLOCKER` |
| configuration | the file exists and is valid ([CONFIGURATION.md](CONFIGURATION.md)) | blocks, with the error |
| FFmpeg, ffprobe | found (configuration / `PATH`), runs, version | blocks + hint `winget install Gyan.FFmpeg` |
| render filters | v360, sendcmd, scale, pad, crop, overlay, gblur, eq, fps, format, split, setpts, tpad, color, concat, loudnorm, amix, afade, volume, aresample, atrim, adelay, apad, anullsrc | blocks |
| diagnostic filters | drawtext, hstack, vstack, xstack, select, showinfo, ebur128, silencedetect | `WARNING`: some sheets and analyses will not be created |
| encoders | libx264, aac | blocks |
| hardware acceleration | `-hwaccels`, encoder h264_qsv, a **real test encode** of 1 s of video | warning: everything runs on the CPU |
| font | found as described in CONFIGURATION.md; a font other than Arial | warning (without a font no contact sheets; the film is still rendered) |
| projects folder | set and exists | warning |
| platform | other than Windows | warning "not verified" |

## Common doctor messages

| Message | Meaning | Solution |
|---|---|---|
| `BLOCKER: Tool ffmpeg is missing in PATH …` | ffmpeg not found | `winget install Gyan.FFmpeg`, open a new terminal; or set `OAS_FFMPEG` / `ffmpeg` in the configuration |
| `BLOCKER: configuration: Configuration … is not valid JSON (line 3 …)` | the configuration is not valid JSON | fix the file named in the message (or delete it and run the installer again) |
| `WARNING: Intel QSV is not available …` | QSV not available | nothing – the CPU path is fully functional; set `hwaccel: none` to skip the QSV attempt |
| `WARNING: the label font is DejaVuSans.ttf …` | another label font is used | nothing – only labels of diagnostic images change |
| `WARNING: the projects folder is not set …` | no projects folder configured | `python run_studio.py config init --projects-dir <folder>` or `--projects` for `fieldtest index` |

## Common problems during work

| Symptom | Cause | Solution |
|---|---|---|
| `INPUT ERROR [input.path_missing]: … path does not exist`, exit code 2 (other ids: `input.dir_not_file`, `input.wrong_type`, `input.not_a_project`, `input.media_unknown` …) | wrong path, a folder instead of a video, wrong file type, not a project, unknown media id | the message says what is wrong and what to enter; nothing was created |
| `… unsupported language 'de'; use one of: en, cs` | invalid `--lang`, `OAS_LANG` or `language` in the configuration | use `en` or `cs` ([LANGUAGES.md](LANGUAGES.md)) |
| the agent does not list `outdoor-video-director` | skills not installed in this workspace, or the tool was moved | run the installer again ([INSTALL.md](../INSTALL.md)); open the session in the workspace |
| installer ends with exit code 2 | a skill of the same name was edited by the user or belongs to another project | keep it, or replace it with `-ForceSkills` (a backup is kept) |
| `validate --annotations` lists errors | wrong types in `annotations.json` | fix all listed errors (JSON only with a JSON library) and run again; the file is never changed by the tool |
| a temporal annotation is silently ignored | key not on the 0.5 s grid (`<media_id>@18.6`) | write keys on the 0.5 s grid; `validate` warns with a proposed key |
| review reports "bez stopy" (without a track) after a script rewrote annotations | the script dropped tracks added with `tracks --add` | the track store restores tracks written by `tracks`; otherwise run `tracks --add` again |
| render fails in `loudnorm` | the timeline has no audio at all (photos only, no music) | add music or a clip with sound – known limitation |
| `drawtext` crash (access violation) | non-ASCII font path with FFmpeg 9.1 | handled automatically (short path or a copy in `<tool>\.cache\fonts`); otherwise set `font_file` to an ASCII path |
| contact sheets are slow | 8K HEVC decoding on the CPU | enable QSV (`hwaccel: qsv`) if available; be patient – about real time per clip |
| render is slow | 360° reprojection is about 3–12 s per 1 s of an animated shot | render a preview first; rendered segments are cached, so a repeated render reuses unchanged segments |
| a map animation is classified as video | 3D fly-overs have few static pixels | the agent confirms on the sheet and writes `media_labels.json` |
| a raw `.insv` file is ignored | raw Insta360 files are not supported | export equirectangular MP4 from Insta360 Studio |

## Getting more information
- `python run_studio.py config show` – effective configuration and where each value came from.
- `python run_studio.py <command> --help` – parameters of a command.
- Every project has a log (`logs/` in the project folder) and every render a manifest.
- Known limitations: [LIMITATIONS.md](LIMITATIONS.md); detailed log: [knowledge/known_issues.md](../knowledge/known_issues.md).
