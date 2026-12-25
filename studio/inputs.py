"""Validation of command-line inputs before a command runs (0.3.3 B).

Before 0.3.3 a wrong path ended deep inside a command with a traceback (FileNotFoundError timeline.json,
StopIteration for an unknown media id, "ffprobe … Permission denied" for a folder given to `frames`), and some
commands had already created `<project>/logs`. Now `check(args)` runs in `main()` before anything is written:
an invalid input stops the command with ONE readable message (P4.1: in the CLI language, with a stable message id
`INPUT ERROR [input.path_missing]: …`) and exit code 2, and nothing is created
(no project folder, no log, no temporary file).

Kinds of problems are told apart, each with a different message:
- the path does not exist (+ the nearest existing parent, a typo in a folder is the usual cause);
- a folder where a video / file is expected (a project folder gets a hint to its output/*.mp4);
- a file of the wrong type (extension) where a video / audio / JSON is expected;
- a folder that is not an Outdoor AI Studio project (no project.json) or a file where a project folder is expected;
- an unknown media id (with the nearest ids from media.json).
Read only: the checks never change anything."""
from __future__ import annotations

import difflib
import json
from pathlib import Path

from .common import AUDIO_EXT, VIDEO_EXT
from .i18n import t


class InputError(Exception):
    """Invalid command input. str(e) is the complete message for the user (CLI language); e.id is the stable,
    language-independent message id and e.params its parameters (P4.1). InputError("text") without an id is still
    accepted (id None)."""

    def __init__(self, msg_id: str, /, **params):
        if " " in msg_id or "." not in msg_id:  # free text (older callers)
            self.id, self.params, text = None, {}, msg_id
        else:
            self.id, self.params, text = msg_id, params, t(msg_id, **params)
        super().__init__(text)


def _nearest_parent(p: Path) -> str:
    q = Path(p).absolute().parent
    while q != q.parent and not q.exists():
        q = q.parent
    return str(q) if q.exists() else t("input.none")


def require_exists(p: Path, what: str) -> Path:
    p = Path(p)
    if not p.exists():
        raise InputError("input.path_missing", what=what, path=p, parent=_nearest_parent(p))
    return p


NEEDS = {  # files a command really reads (a folder with neither project.json nor media.json is not a project)
    "ingest": ("project.json",), "contact": ("media.json",), "verify-originals": ("media.json",),
    "render": ("project.json", "media.json"), "qa": ("project.json",), "classify": ("media.json",),
    "context": ("project.json", "media.json"), "maps": ("project.json", "media.json"),
    "pacing": ("project.json", "media.json"), "plan-camera": ("project.json", "media.json"),
    "stills": ("media.json",), "track-sheet": ("media.json",), "validate": ("media.json",),
    "adapt-aspect": ("media.json",), "review": ("project.json", "media.json"),
    "build-timeline": ("project.json", "media.json"), "compare": ("project.json", "media.json"),
}
NEXT_STEP = {"project.json": "input.next.project_json", "media.json": "input.next.media_json"}


def require_project(p, what: str | None = None, needs: tuple = ()) -> Path:
    what = what or t("input.what.project")
    p = Path(p)
    if not p.exists():
        raise InputError("input.project_missing", what=what, path=p, parent=_nearest_parent(p))
    if p.is_file():
        if (p.parent / "project.json").exists():
            raise InputError("input.project_is_file_hint", what=what, path=p, parent=p.parent)
        raise InputError("input.project_is_file", what=what, path=p)
    if not (p / "project.json").exists() and not (p / "media.json").exists():
        raise InputError("input.not_a_project", what=what, path=p)
    for f in needs:
        if not (p / f).exists():
            raise InputError("input.project_lacks", what=what, path=p, file=f,
                             next=t(NEXT_STEP[f]) if f in NEXT_STEP else f)
    return p


def require_file(p, what: str, exts: set[str] | None = None, kind: str = "file") -> Path:
    """kind: file | video | audio | json (message id input.kind.<kind>)."""
    p = require_exists(Path(p), what)
    kind_txt = t("input.kind." + kind)
    if p.is_dir():
        if (p / "project.json").exists():
            vids = sorted((p / "output").glob("*.mp4"), key=lambda f: f.stat().st_mtime) if (p / "output").is_dir() else []
            raise InputError("input.dir_is_project", what=what, path=p, kind=kind_txt,
                             example=vids[-1] if vids else "<project>/output/preview.mp4")
        raise InputError("input.dir_not_file", what=what, path=p, kind=kind_txt)
    if exts and p.suffix.lower() not in exts:
        raise InputError("input.wrong_type", what=what, name=p.name, kind=kind_txt,
                         ext=p.suffix or t("input.none"), expected=", ".join(sorted(exts)))
    return p


def require_video(p, what: str = "video") -> Path:
    return require_file(p, what, VIDEO_EXT, "video")


def require_json(p, what: str) -> Path:
    p = require_file(p, what, {".json"}, "json")
    try:
        json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise InputError("input.invalid_json", what=what, path=p, error=e)
    return p


def require_source_dir(p, what: str = "--source") -> Path:
    p = require_exists(Path(p), what)
    if p.is_file():
        raise InputError("input.source_is_file", what=what, path=p, parent=p.parent)
    return p


def require_media(project: Path, media_id: str) -> dict:
    mp = Path(project) / "media.json"
    if not mp.exists():
        raise InputError("input.no_media_json", project=project)
    media = json.loads(mp.read_text(encoding="utf-8"))
    ids = [m["id"] for m in media.get("media", [])]
    if media_id not in ids:
        near = difflib.get_close_matches(media_id, ids, n=3, cutoff=0.4)
        if near:
            raise InputError("input.media_unknown_near", media_id=media_id, path=mp, near=", ".join(near), count=len(ids))
        raise InputError("input.media_unknown", media_id=media_id, path=mp, count=len(ids))
    return next(m for m in media["media"] if m["id"] == media_id)


def _rel(project: Path | None, value: str) -> Path:
    p = Path(value)
    if project is not None and not p.is_absolute() and not p.exists():
        return project / p
    return p


def require_timeline(project: Path, value: str | None, what: str = "--timeline") -> Path:
    if value:
        return require_json(_rel(project, value), what)
    tp = project / "timeline.json"
    if not tp.exists():
        raise InputError("input.no_timeline", project=project)
    return tp


PROJECT_CMDS = {"ingest", "validate", "verify-originals", "contact", "render", "qa", "build-timeline", "stills",
                "classify", "context", "maps", "pacing", "plan-camera", "track-sheet", "tracks", "compare",
                "adapt-aspect", "review", "visual-check"}
TIMELINE_CMDS = {"render", "review", "adapt-aspect"}   # these always read a timeline (validate only without --annotations)


def check(a) -> None:
    """Validate the inputs of a parsed command. Raises InputError; never writes anything."""
    cmd = a.cmd
    if cmd in ("init", "prepare"):
        src = require_source_dir(a.source)
        p = Path(a.project)
        if p.exists() and p.is_file():
            raise InputError("input.project_path_is_file", path=p)
        pr, sr = p.resolve(), src.resolve()
        if pr == sr or sr in pr.parents:
            raise InputError("input.project_inside_source")
        return
    if cmd == "frames":
        require_video(a.video, "frames")
        return
    if cmd == "beats":
        require_file(a.audio, "beats", AUDIO_EXT | VIDEO_EXT, "audio")
        return
    if cmd == "fieldtest":
        if a.action == "index":
            from .config import projects_dir  # P2: --projects / OAS_PROJECTS_DIR / studio_config.json / sibling
            p = projects_dir(a.projects)
            require_exists(p, "--projects")
            if not p.is_dir():
                raise InputError("input.projects_not_dir", path=p)
            return
        if a.action == "start":
            p = Path(a.project)
            require_exists(p, "fieldtest start")
            if not p.is_dir():
                raise InputError("input.fieldtest_start_file", path=p)
            return
        require_project(a.project, f"fieldtest {a.action}")
        return
    if cmd not in PROJECT_CMDS:
        return
    p = require_project(a.project, cmd, NEEDS.get(cmd, ()))
    if cmd == "ingest":
        src = json.loads((p / "project.json").read_text(encoding="utf-8")).get("source_dir")
        if src:
            require_source_dir(src, t("input.what.source_dir"))
    if cmd in TIMELINE_CMDS or (cmd in ("validate", "qa") and not getattr(a, "annotations", False)):
        require_timeline(p, getattr(a, "timeline", None))
    if cmd in ("qa", "review", "visual-check") and getattr(a, "video", None):
        require_video(_rel(p, a.video), "--video")
    if cmd in ("stills", "track-sheet"):
        require_media(p, a.media_id)
    if cmd == "tracks":
        if getattr(a, "add", None):
            require_json(Path(a.add), "--add")
        if getattr(a, "replace", None):
            require_json(Path(a.replace), "--replace")
    if cmd == "compare":
        require_json(_rel(p, a.before), "--before")
        require_json(_rel(p, a.after), "--after")
    if cmd == "build-timeline" and getattr(a, "shots", None):
        require_json(Path(a.shots), "--shots")
    if cmd == "build-timeline" and not getattr(a, "shots", None) and not (p / "analysis" / "shots.json").exists():
        raise InputError("input.no_shots", project=p)
