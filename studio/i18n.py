"""Localization of user-facing messages (P4.1).

One function for every text the tool shows to a person:  t(msg_id, **params) -> str

- Catalogs: studio/messages/en.json and studio/messages/cs.json, {msg_id: template}. A msg_id is a stable,
  language-independent identifier "<area>.<name>" (e.g. "input.path_missing"); it never changes when a text is
  reworded and is what scripts, tests and JSON records should rely on.
- Templates use named fields only: "path does not exist: {path}". Parameters are converted with str(); attribute
  or index access ({x.y}, {x[0]}) and positional fields are not allowed (checked by tests), so a parameter can
  never reach into an object. A missing parameter leaves the field visible ("{path}") instead of failing.
- Language (first one that is set wins): set_lang() from the CLI option --lang > environment variable OAS_LANG >
  key "language" in studio_config.json > default "en". An invalid value is an error. The CLI language is
  independent of the language of the skills and of the language the AI agent speaks (user profile).
- Missing translation: a msg_id missing in the selected catalog falls back to English; a msg_id missing in both
  catalogs is shown as "msg_id (k=v, …)" so nothing is lost. With OAS_I18N_STRICT=1 (tests) a missing msg_id
  raises KeyError.
- Changing the language changes only texts: no verdict, classification, selection, render, cache key or other
  machine-readable value depends on it (machine values are separate fields, never parsed back from texts).
"""
from __future__ import annotations

import json
import os
import string
from pathlib import Path

LANGS = ("en", "cs")
DEFAULT = "en"
ENV = "OAS_LANG"
MESSAGES = Path(__file__).resolve().parent / "messages"

_explicit: str | None = None
_catalogs: dict[str, dict[str, str]] = {}
_resolving = False
_config_cache: dict = {}  # (config file, mtime, size) -> configured language: t() must not re-read the file each time


class LanguageError(SystemExit):
    """Invalid language setting (exits the CLI with a message)."""


def catalog(lang: str) -> dict[str, str]:
    """Catalog of one language. Development aid: OAS_I18N_PARTS=<folder> additionally merges <folder>/*.<lang>.json
    (parts written in parallel before they are merged into the central catalog; never used by the released tool)."""
    if lang not in _catalogs:
        p = MESSAGES / f"{lang}.json"
        data = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
        parts = os.environ.get("OAS_I18N_PARTS")
        if parts and Path(parts).is_dir():
            for f in sorted(Path(parts).glob(f"*.{lang}.json")):
                data.update(json.loads(f.read_text(encoding="utf-8")))
        _catalogs[lang] = {k: v for k, v in data.items() if not k.startswith("_")}
    return _catalogs[lang]


def reload() -> None:
    _catalogs.clear()
    _config_cache.clear()


def _check(value: str, source: str) -> str:
    if value not in LANGS:
        raise LanguageError(_fmt(catalog(DEFAULT).get("config.lang_invalid",
                                                       "{source}: unsupported language {value!r}; use one of: {allowed}"),
                                 {"source": source, "value": value, "allowed": ", ".join(LANGS)}))
    return value


def set_lang(value: str | None) -> None:
    """Explicit language from the command line (--lang); None = not given."""
    global _explicit
    _explicit = _check(value, "--lang") if value else None


def lang_source() -> tuple[str, str]:
    """(language, source) by the priority above."""
    global _resolving
    if _explicit:
        return _explicit, "--lang"
    env = os.environ.get(ENV)
    if env:
        return _check(env.strip(), ENV), ENV
    if not _resolving:  # a message about the configuration itself is built in the default language (no recursion)
        _resolving = True
        try:
            v, path = _configured()
            if v:
                return v, f"language ({path})"
        finally:
            _resolving = False
    return DEFAULT, "default"


def _configured() -> tuple[str | None, object]:
    """Language from studio_config.json, cached per file version. A configuration that is invalid for another
    reason does NOT stop the messages: they use the default language and the command that reads the configuration
    reports its error. Only an unsupported "language" value is an error here."""
    from . import config
    try:
        path = config.config_path()
    except SystemExit:  # OAS_CONFIG names a missing file: reported by the configuration itself
        return None, None
    if path is None:
        return None, None
    try:
        st = path.stat()
        key = (str(path), st.st_mtime_ns, st.st_size)
    except OSError:
        return None, path
    if key not in _config_cache:
        try:
            data, _ = config.load_file(path)
            value = data.get("language")
        except SystemExit:
            value = None
            try:  # the file may be invalid only because of "language": report that one clearly
                raw = json.loads(path.read_text(encoding="utf-8-sig"))
                lv = raw.get("language") if isinstance(raw, dict) else None
            except (OSError, ValueError):
                lv = None
            if lv is not None and lv not in LANGS:
                _check(lv, f"language ({path})")
        _config_cache.clear()
        _config_cache[key] = value
    return _config_cache[key], path


def lang() -> str:
    return lang_source()[0]


class _Safe(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def fields(template: str) -> list[str]:
    """Named fields of a template; raises ValueError for positional, attribute or index fields."""
    out = []
    for _, name, spec, conv in string.Formatter().parse(template):
        if name is None:
            continue
        if not name.isidentifier():
            raise ValueError(f"only simple named fields are allowed, not {{{name}}}")
        out.append(name)
    return out


def _fmt(template: str, params: dict) -> str:
    fields(template)
    return string.Formatter().vformat(template, (), _Safe({k: v if isinstance(v, (int, float)) else str(v)
                                                           for k, v in params.items()}))


def t(msg_id: str, /, **params) -> str:
    """Text of msg_id in the current language, with named parameters filled in."""
    cur = lang()
    template = catalog(cur).get(msg_id)
    if template is None:
        template = catalog(DEFAULT).get(msg_id)
    if template is None:
        if os.environ.get("OAS_I18N_STRICT") == "1":
            raise KeyError(f"missing message id: {msg_id}")
        extra = ", ".join(f"{k}={v}" for k, v in params.items())
        return f"{msg_id} ({extra})" if extra else msg_id
    return _fmt(template, params)


def tl(lang_code: str, msg_id: str, /, **params) -> str:
    """Text in an explicitly given language (used by tests and by reports that must be in a fixed language)."""
    global _explicit
    old = _explicit
    _explicit = lang_code
    try:
        return t(msg_id, **params)
    finally:
        _explicit = old


class Msg(str):
    """A localized text that remembers its language-independent identity (msg_id + params). It behaves exactly like
    the text (str), so existing code that joins, prints or stores texts keeps working; ids(list) extracts the
    identities for a JSON record."""
    id: str
    params: dict

    def __new__(cls, msg_id: str, params: dict):
        obj = super().__new__(cls, t(msg_id, **params))
        obj.id, obj.params = msg_id, params
        return obj

    def __reduce__(self):  # copy / deepcopy / pickle keep the identity
        return (_restore, (str(self), self.id, self.params))


def _restore(text: str, msg_id: str, params: dict) -> "Msg":
    obj = str.__new__(Msg, text)
    obj.id, obj.params = msg_id, params
    return obj


def m(msg_id: str, /, **params) -> Msg:
    """Like t(), but the result carries its identity (for texts stored in JSON records)."""
    return Msg(msg_id, params)


def ids(texts) -> list:
    """Identities of a list of texts for JSON: {"id", "params"} for a Msg, {"id": None, "text": ...} otherwise
    (free text, e.g. written by the agent or kept from an older record)."""
    out = []
    for x in texts or []:
        if isinstance(x, Msg):
            out.append(record(x.id, **x.params))
        else:
            out.append({"id": None, "text": str(x)})
    return out


def with_id(d: dict, key: str, value) -> dict:
    """Store a value that may be a localized text: d[key] = the value (text in the CLI language) and, when it is a
    Msg, d[key + "_id"] / d[key + "_params"] = its language-independent identity. Returns d."""
    d[key] = value
    if isinstance(value, Msg):
        d[key + "_id"], d[key + "_params"] = value.id, record(value.id, **value.params)["params"]
    return d


def record(msg_id: str, /, **params) -> dict:
    """Language-independent identity of a localized text stored in JSON: {"id", "params"}."""
    return {"id": msg_id, "params": {k: (v if isinstance(v, (int, float, bool)) or v is None else str(v))
                                     for k, v in params.items()}}
