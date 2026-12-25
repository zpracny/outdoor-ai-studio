"""Environment configuration (P2 portability). Nothing here changes what the tool does with a film - it only
says WHERE things are on this computer.

Priority of every value (first one that is set wins):
  1. explicit command line parameter (e.g. `fieldtest index --projects X`) - the caller passes it as `explicit`
  2. environment variable OAS_<KEY> (OAS_PROJECTS_DIR, OAS_FONT_FILE, OAS_FFMPEG, OAS_FFPROBE, OAS_HWACCEL,
     OAS_SOURCES_DIRS - several folders separated by os.pathsep, i.e. ';' on Windows, OAS_PROFILE_DIR - P3)
  3. configuration file studio_config.json - the first one that exists of:
       OAS_CONFIG (path of the file; if set it MUST exist)
       <tool folder>/studio_config.json
       %APPDATA%/OutdoorAIStudio/studio_config.json   (~/.config/outdoor-ai-studio/ outside Windows)
     relative paths in the file are relative to the file's folder
  4. automatic detection (font: system fonts; projects: folder `Projekty` or `projects` next to the tool folder;
     sources: subfolders of `Podklady` next to the tool folder; ffmpeg/ffprobe: PATH)
  5. built-in default (hwaccel "qsv" = try Intel QSV decoding, fall back to software as in 0.3.3)

Without any configuration the tool behaves exactly like 0.3.3 on the original computer (same font file, same
sibling project folder, ffmpeg from PATH). No drive letter is required anywhere."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path

from .i18n import Msg, m, t

ROOT = Path(__file__).resolve().parents[1]
CONFIG_NAME = "studio_config.json"
KEYS = {"projects_dir", "sources_dirs", "font_file", "ffmpeg", "ffprobe", "hwaccel", "profile_dir", "language"}
HWACCEL_VALUES = ("qsv", "none")
LANGUAGE_VALUES = ("en", "cs")  # P4.1: language of the CLI messages (studio/i18n.py)
ENV_NAMES = {"language": "OAS_LANG"}  # environment variable when it is not OAS_<KEY>

# Fonts with Latin-2 (Czech) glyphs, in order of preference. Arial first = the font of 0.3.3.
FONT_NAMES = ("arial.ttf", "Arial.ttf", "DejaVuSans.ttf", "NotoSans-Regular.ttf", "LiberationSans-Regular.ttf",
              "segoeui.ttf", "verdana.ttf", "tahoma.ttf")


class ConfigError(SystemExit):
    """Configuration problem with a message for the user (exits the CLI with that message). P4.1: raised with a
    message id - ConfigError("config.xxx", **params); str(e) is the text in the CLI language, e.id / e.params the
    language-independent identity. ConfigError("free text") is still accepted (id None)."""

    def __init__(self, msg_id: str, /, **params):
        if " " in msg_id or "." not in msg_id:
            self.id, self.params, text = None, {}, msg_id
        else:
            self.id, self.params, text = msg_id, params, t(msg_id, **params)
        super().__init__(text)


# P4.1: sources of a value are machine values (stable in `config show` / doctor JSON); source_text() shows them
SOURCE_PARAMETER, SOURCE_AUTO, SOURCE_DEFAULT, SOURCE_UNSET = "parameter", "auto", "default", "unset"


def source_text(src: str | None) -> str:
    """Localized text of a source returned by resolve(): parameter | env <NAME> | file <path> | auto | default |
    unset. Anything else (e.g. an older label) is returned unchanged."""
    if not src:
        return ""
    if src in (SOURCE_PARAMETER, SOURCE_AUTO, SOURCE_DEFAULT, SOURCE_UNSET):
        return t("config.source." + src)
    if src.startswith("env "):
        return t("config.source.env", name=src[4:])
    if src.startswith("file "):
        return t("config.source.file", path=src[5:])
    return src


def _user_config_dir() -> Path:
    if os.name == "nt":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / "OutdoorAIStudio"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "outdoor-ai-studio"


def config_candidates() -> list[Path]:
    return [ROOT / CONFIG_NAME, _user_config_dir() / CONFIG_NAME]


def config_path() -> Path | None:
    env = os.environ.get("OAS_CONFIG")
    if env:
        p = Path(env)
        if not p.is_file():
            raise ConfigError("config.oas_config_missing", path=p)
        return p
    return next((p for p in config_candidates() if p.is_file()), None)


def load_file(path: Path | None = None) -> tuple[dict, Path | None]:
    """Parsed and validated configuration file ({} when there is none)."""
    path = path or config_path()
    if path is None:
        return {}, None
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise ConfigError("config.invalid_json", path=path, line=exc.lineno, col=exc.colno, error=exc.msg)
    except OSError as exc:
        raise ConfigError("config.unreadable", path=path, error=exc)
    errs = validate(data)
    if errs:
        raise ConfigError("config.invalid", path=path, errors="\n  ".join(errs))
    return data, Path(path)


def validate(data) -> list[Msg]:
    """Problems of a configuration (P4.1: localized texts that carry their message id)."""
    if not isinstance(data, dict):
        return [m("config.v.not_object")]
    errs = []
    for k, v in data.items():
        if k.startswith("_"):  # comments
            continue
        if k not in KEYS:
            errs.append(m("config.v.unknown_key", key=repr(k), allowed=", ".join(sorted(KEYS))))
        elif v is None:
            continue
        elif k == "sources_dirs":
            if not (isinstance(v, list) and all(isinstance(x, str) and x for x in v)):
                errs.append(m("config.v.sources_dirs"))
        elif k == "language":
            if v not in LANGUAGE_VALUES:
                errs.append(m("config.v.one_of", key=k, allowed=str(LANGUAGE_VALUES), value=repr(v)))
        elif k == "hwaccel":
            if v not in HWACCEL_VALUES:
                errs.append(m("config.v.one_of", key=k, allowed=str(HWACCEL_VALUES), value=repr(v)))
        elif not (isinstance(v, str) and v.strip()):
            errs.append(m("config.v.path", key=k))
    return errs


def _from_file(key: str):
    data, path = load_file()
    v = data.get(key)
    if v is None:
        return None, None
    if key in ("hwaccel", "language") or (key == "profile_dir" and v == "none"):
        return v, f"file {path}"
    base = path.parent
    if key == "sources_dirs":
        return [str((base / x).resolve()) if not Path(x).is_absolute() else x for x in v], f"file {path}"
    p = Path(v)
    return str(p if p.is_absolute() else (base / p).resolve()), f"file {path}"


def resolve(key: str, explicit=None):
    """(value, source) by the priority above; value None = not set anywhere and nothing detected.
    source (P4.1: machine value, the same in every CLI language; source_text() shows it): "parameter",
    "env <OAS_NAME>", "file <path of studio_config.json>", "auto", "default" or "unset"."""
    if explicit not in (None, ""):
        return explicit, SOURCE_PARAMETER
    env_name = ENV_NAMES.get(key, "OAS_" + key.upper())
    env = os.environ.get(env_name)
    if env:
        if key == "language" and env not in LANGUAGE_VALUES:
            raise ConfigError("config.v.one_of", key=env_name, allowed=str(LANGUAGE_VALUES), value=repr(env))
        if key == "sources_dirs":
            return [x for x in env.split(os.pathsep) if x], f"env {env_name}"
        if key == "hwaccel" and env not in HWACCEL_VALUES:
            raise ConfigError("config.v.one_of", key=env_name, allowed=str(HWACCEL_VALUES), value=repr(env))
        return env, f"env {env_name}"
    v, src = _from_file(key)
    if v is not None:
        return v, src
    det = _DETECT.get(key)
    v = det() if det else None
    if v is not None:
        return v, SOURCE_AUTO
    return _DEFAULTS.get(key), (SOURCE_DEFAULT if key in _DEFAULTS else SOURCE_UNSET)


# ---------------------------------------------------------------- detection

def font_dirs() -> list[Path]:
    dirs = []
    if os.name == "nt":
        dirs.append(Path(os.environ.get("WINDIR") or os.environ.get("SystemRoot") or "C:/Windows") / "Fonts")
        if os.environ.get("LOCALAPPDATA"):
            dirs.append(Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "Windows" / "Fonts")
    else:
        dirs += [Path("/usr/share/fonts/truetype/dejavu"), Path("/usr/share/fonts/dejavu"),
                 Path("/usr/share/fonts/TTF"), Path("/usr/share/fonts/truetype/noto"), Path("/usr/share/fonts/noto"),
                 Path("/usr/share/fonts/truetype/liberation"), Path("/Library/Fonts"),
                 Path("/System/Library/Fonts/Supplemental"), Path.home() / ".fonts",
                 Path.home() / ".local" / "share" / "fonts"]
    return dirs


def detect_font() -> str | None:
    for name in FONT_NAMES:
        for d in font_dirs():
            p = d / name
            if p.is_file():
                return p.as_posix()
    return None


def _sibling(*names: str) -> Path | None:
    for n in names:
        p = ROOT.parent / n
        if p.is_dir():
            return p
    return None


def detect_projects_dir() -> str | None:
    p = _sibling("Projekty", "projects")
    return str(p) if p else None


def detect_profile_dir() -> str | None:
    """P3: the private personal profile next to the tool (profiles/personal/profile.json). A public copy has none."""
    p = ROOT / "profiles" / "personal"
    return str(p) if (p / "profile.json").is_file() else None


def detect_sources_dirs() -> list[str] | None:
    p = _sibling("Podklady", "sources")
    return sorted(str(x) for x in p.iterdir() if x.is_dir()) if p else None


_DETECT = {"font_file": detect_font, "projects_dir": detect_projects_dir, "sources_dirs": detect_sources_dirs,
           "ffmpeg": lambda: shutil.which("ffmpeg"), "ffprobe": lambda: shutil.which("ffprobe"),
           "profile_dir": detect_profile_dir}
_DEFAULTS = {"hwaccel": "qsv", "language": "en"}


# ---------------------------------------------------------------- accessors used by the tool

def tool_path(name: str) -> str:
    """ffmpeg / ffprobe (explicit configuration must exist; otherwise PATH)."""
    v, src = resolve(name)
    if v and src != SOURCE_AUTO:
        if not Path(v).is_file():
            raise ConfigError("config.tool_missing_configured", name=name, source=source_text(src), path=v)
        return str(v)
    if not v:
        raise ConfigError("config.tool_not_in_path", name=name, env=f"OAS_{name.upper()}", config=CONFIG_NAME)
    return str(v)


def font_file() -> str:
    """Font for labels in contact sheets, stills, frame sheets and QA sheets (the film render uses no font)."""
    v, src = resolve("font_file")
    if v and src != SOURCE_AUTO and not Path(v).is_file():
        raise ConfigError("config.font_missing_configured", source=source_text(src), path=v)
    if not v:
        raise ConfigError("config.font_not_found", names=", ".join(FONT_NAMES[:5]), config=CONFIG_NAME)
    return ffmpeg_safe_font(Path(v)).as_posix()


def _is_ascii(p: Path) -> bool:
    return str(p).isascii()


def _short_path(p: Path) -> Path | None:
    """Windows 8.3 short form of an existing path (ASCII when 8.3 names are enabled on the volume)."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(32768)
        n = ctypes.windll.kernel32.GetShortPathNameW(str(p), buf, len(buf))
        return Path(buf.value) if 0 < n < len(buf) else None
    except (OSError, AttributeError):
        return None


def _ascii_cache_dirs() -> list[Path]:
    """Per-user folders only (tool folder cache, the user's TEMP). Folders shared by all users of the computer
    (%PUBLIC%, %ProgramData%) are NOT used: another account could replace the file FFmpeg then parses."""
    dirs = [ROOT / ".cache" / "fonts", Path(tempfile.gettempdir()) / "OutdoorAIStudio" / "fonts"]
    return [d for d in dirs if _is_ascii(d)]


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def ffmpeg_safe_font(p: Path) -> Path:
    """FFmpeg's drawtext (FreeType) on Windows crashes on a font path with non-ASCII characters (verified with the
    gyan.dev 9.1 build: access violation for Czech or Japanese characters; spaces are fine). ASCII paths are used
    unchanged (0.3.3: C:/Windows/Fonts/arial.ttf). Otherwise: 8.3 short path, else a byte copy of the font in a
    per-user ASCII folder, else a clear error.
    The copy is named by the SHA-256 of the content and its content is verified on EVERY use: a file of that name
    with other bytes (collision, damage, replacement) is rewritten. Writes go through a unique temporary file in the
    same folder + atomic replace; the temporary file is removed on any failure."""
    if _is_ascii(p):
        return p
    sp = _short_path(p)
    if sp and _is_ascii(sp) and sp.is_file():
        return sp
    data = p.read_bytes()
    digest = _sha256(data)
    name = f"font-{digest[:32]}" + (p.suffix.lower() if p.suffix.isascii() and p.suffix else ".ttf")
    for d in _ascii_cache_dirs():
        dst = d / name
        try:
            if dst.is_file() and _sha256(dst.read_bytes()) == digest:
                return dst
            d.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=name + ".", suffix=".tmp", dir=str(d))
            try:
                with os.fdopen(fd, "wb") as fh:
                    fh.write(data)
                os.replace(tmp, dst)
            except BaseException:
                if os.path.exists(tmp):
                    os.remove(tmp)
                raise
            if _sha256(dst.read_bytes()) == digest:
                return dst
        except OSError:
            continue
    raise ConfigError("config.font_non_ascii", path=p)


def projects_dir(explicit: str | None = None, required: bool = True) -> Path | None:
    v, src = resolve("projects_dir", explicit)
    if not v:
        if required:
            raise ConfigError("config.projects_unknown", config=CONFIG_NAME)
        return None
    return Path(v)


def sources_dirs() -> list[Path]:
    v, _ = resolve("sources_dirs")
    return [Path(x) for x in (v or [])]


def hwaccel(explicit_off: bool = False) -> str | None:
    """Decoder acceleration for contact sheets: 'qsv' (tried, software fallback) or None (software only)."""
    if explicit_off:
        return None
    v, _ = resolve("hwaccel")
    return None if v == "none" else v


def summary() -> dict:
    """All values with their source - for `config show` and doctor (source = machine value, see resolve())."""
    _, path = load_file()
    out = {"config_file": str(path) if path else None,
           "config_candidates": [str(p) for p in config_candidates()]}
    for k in ("projects_dir", "sources_dirs", "font_file", "ffmpeg", "ffprobe", "hwaccel", "profile_dir", "language"):
        v, src = resolve(k)
        out[k] = {"value": v, "source": src}
    return out


def init_file(path: Path, values: dict) -> tuple[bool, str]:
    """Create a configuration file. NEVER overwrites an existing one (returns False + reason)."""
    path = Path(path)
    if path.exists():
        return False, t("config.init_exists", path=path)
    data = {"_about": t("config.init_about")}
    data.update({k: values.get(k) for k in ("projects_dir", "font_file", "ffmpeg", "ffprobe", "hwaccel")})
    if values.get("profile_dir"):
        data["profile_dir"] = values["profile_dir"]
    if values.get("language"):
        data["language"] = values["language"]
    errs = validate(data)
    if errs:
        raise ConfigError("config.init_invalid", errors="; ".join(errs))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return True, t("config.init_created", path=path)
