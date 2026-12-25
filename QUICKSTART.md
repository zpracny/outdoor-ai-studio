# Quick start – your first film

Prerequisite: the installation is done ([INSTALL.md](INSTALL.md)) and `python run_studio.py doctor` ends with
`RESULT: OK`. CLI messages are in English; `--lang cs` or `OAS_LANG=cs` switches them to Czech
([docs/LANGUAGES.md](docs/LANGUAGES.md)).

In this guide `<projects>` is the projects folder from the configuration and `<workspace>` is the folder with the
installed skills.

## 1. Prepare the source
One folder with the media of one trip:
- 360° videos exported from Insta360 Studio as equirectangular MP4 (raw `.insv` files are not supported);
- videos and photos from a phone or camera;
- optionally finished map animations (for example TrailMetrics 2D/3D exports) and music with a licence you hold.

The originals are only read; nothing in the source folder is changed, moved or deleted. Supported formats:
[docs/SUPPORTED_MEDIA.md](docs/SUPPORTED_MEDIA.md).

## 2. Open an agent session
Open a new **Claude Code** session in `<workspace>` and check that it lists the skill `outdoor-video-director`.

## 3. Minimal prompt
```
Use Outdoor AI Studio. Source: D:\Trips\<trip folder>. Aspect ratio: 16:9.
```
Nothing else is needed:
- the **length** is proposed by the agent from the material (`--duration auto`) and justified;
- the **activity** is recognized by the agent;
- the **resolution** is the maximum for the aspect ratio (16:9 = 1920×1080, 9:16 = 1080×1920, 1:1 = 1080×1080).

Extended prompt (everything optional):
```
Use Outdoor AI Studio. Source: D:\Trips\<folder>. Length: 90 s. Aspect ratio: 9:16.
Activity: cycling. Music: D:\Music\<file>.mp3 (I hold the rights). Wish: more views, less map.
```
- A length that you give always wins; the agent does not change it on its own.
- The default mode is **Autonomous**: the agent checks the preview itself, fixes what it finds and delivers the
  final without waiting for you. Write `Mode: Interactive` to review the preview before the final.
- If you only want a preview without the final, say so.

## 4. What the agent does (skill outdoor-video-director)
1. `prepare` creates the project in `<projects>\<name>`: catalog of the media, media kinds and activity, contact
   sheets and a proposed length. The originals are only read. A wrong path ends with `INPUT ERROR [input.…]`
   and creates nothing.
2. The agent inspects the sheets and writes annotations (motifs, ratings, view directions, temporal tracks of
   people).
3. It checks the length: it confirms or changes the proposal according to quality, variety of scenes and the
   character of the trip, and records the reason in `project.json → duration_history`. A long multi-day trip can
   go well beyond 90 s.
4. It builds the story (`shots.json` → `timeline.json`), plans the camera inside the 360° clips and runs `review`.
5. It renders a **preview** (`output\preview.mp4`), checks it itself (technical QA, review, visual check) and fixes
   what it finds as a new version (`_v2` …). In mode Interactive it shows you the preview and waits for your comments.
6. It renders the **final** (`output\final.mp4`), runs the technical QA, documents the visual check and closes with
   the final gate `ready`. Only when `ready` says READY (or READY WITH KNOWN LIMITATIONS) is the film finished;
   otherwise the agent reports NOT READY with the reasons. It asks you only when a decision is genuinely yours.

## 5. Where to find what (in the project folder)

| What | Where |
|---|---|
| finished film | `output\final.mp4` (preview `output\preview.mp4`; older versions are never overwritten, they get `_v2` …) |
| frame sheet of the film, one frame per second | `qa\*_frames_1s.jpg` |
| film length and why | `project.json` → `target_duration_s`, `duration_auto`, `duration_history` |
| music and licence | `music\music_manifest.json`, `music\credits.txt` |
| direction review and technical QA | `review_*.json`, `qa\qa_*.json` |

## 6. Useful instructions during the work
- "Shorten / lengthen the film to X s" – the agent stores the length as your instruction
  (`pacing --duration X --save --by user`).
- "Make a 9:16 version too" – a separately directed format (`adapt-aspect --direct`), not a mechanical crop.
- "Not this shot / I want more …" – a new version of the timeline; the previous one stays.
- Put finished map animations (for example from TrailMetrics) into the source folder; they are used whole,
  without cropping, in the aspect ratio in which you exported them.

## 7. Rules the agent follows
- Originals are never changed or deleted. Outputs are never overwritten.
- No mandatory paid API. The toolkit itself uploads nothing; the AI agent sends the contact sheets and frames it
  looks at to its provider – see [SECURITY.md](SECURITY.md).
- The agent assesses only what it has actually seen. It does not listen to music – it chooses by metadata,
  measured tempo and licence; you judge the taste.
- A lesson from one film is not a general rule. Director rules are changed only by a human decision, never by
  the agent on its own.

## 8. When something does not work
- `INPUT ERROR [input.…]: …`: the message says what is wrong (the path does not exist, it is a folder instead
  of a video, wrong file type, not a project, unknown media id) and what to enter.
- Invalid annotations: the command lists all errors at once; the agent fixes them and runs the command again.
- Slow render: the 360° computation takes about 3–12 s per 1 s of an animated shot; a preview is faster than the
  final.

More: [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md).

## 9. Using the toolkit without an agent
The CLI can be used directly (all commands: `python run_studio.py --help`). Without an agent nobody makes the
visual decisions, so the main use is checking an installation or reproducing a step:
```
python run_studio.py prepare <projects>\test --source <folder> --aspect 16:9
python run_studio.py validate <projects>\test
python run_studio.py frames <video.mp4> --interval 1
```
