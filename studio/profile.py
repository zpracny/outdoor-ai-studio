"""User profile (P3): the personal preferences and the communication language of ONE user, kept apart from the
general director rules, the skills and the knowledge base. Format and rules: profiles/README.md.

Where the profile is (the first that is set wins, as every other setting - studio/config.py):
  1. parameter `--profile <folder | profile.json | none>`
  2. environment variable OAS_PROFILE_DIR
  3. studio_config.json -> "profile_dir"
  4. automatically <tool folder>/profiles/personal, only if it contains profile.json (private repository)
  5. no profile - the general rules apply (a public copy has no personal profile)
The value "none" means "deliberately no profile". A profile that was SET (1-3) but does not exist is an error,
never a silent fallback; an invalid profile is an error that lists every problem.

How the agent uses it (skills/_common.md):
  explicit request of the user now > user profile > general director recommendations > defaults.
A profile describes taste. It can never switch off the PROTECTED rules: protection of originals, no overwriting of
outputs, safety rules, music licences, technical requirements, technical QA and the visual check. The profile
module only reads, validates and shows the profile - no code of the editing pipeline reads it, so a profile
cannot change thresholds, the renderer or the review."""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import config
from .i18n import m, t

SCHEMA = "outdoor-ai-studio/profile@1"
PROFILE_FILE = "profile.json"
EXAMPLE = config.ROOT / "profiles" / "example" / PROFILE_FILE
LANG = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$")

# category -> allowed values of "value" (None = the category has no scale, notes only)
CATEGORIES = {
    "pacing": ("calm", "balanced", "lively"),
    "music": None,
    "composition": None,
    "people_landscape": ("more_people", "balanced", "more_landscape"),
    "photos": ("few", "balanced", "many"),
    "maps": ("minimal", "balanced", "prominent"),
    "camera": None,
    "output": None,
    "other": None,
}
CATEGORY_KEYS = {"value", "notes", "prefer", "avoid"}
TOP_KEYS = {"schema", "name", "language", "preferences"}
# areas a profile must never touch (a key with such a name is refused with a specific message)
PROTECTED = {"safety", "security", "originals", "protect_originals", "overwrite", "overwrite_outputs", "qa",
             "visual_check", "technical", "thresholds", "limits", "rules", "editorial_rules", "license",
             "licenses", "music_license", "render", "renderer", "review", "permissions"}


def protected_text() -> str:
    """The protected areas, in the CLI language (P4.1; formerly the constant PROTECTED_TEXT)."""
    return t("profile.protected")


def priority_text() -> str:
    """The priority of instructions, in the CLI language (P4.1; formerly the constant PRIORITY_TEXT)."""
    return t("profile.priority")


def __getattr__(name: str):
    """PROTECTED_TEXT / PRIORITY_TEXT stay available for older callers, localized when they are read."""
    if name == "PROTECTED_TEXT":
        return protected_text()
    if name == "PRIORITY_TEXT":
        return priority_text()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# P4.1: sources returned by locate() / load() are machine values (the same in every CLI language):
# the source of config.resolve() ("parameter", "env OAS_PROFILE_DIR", "file <path>", "auto"), "unset" (no profile
# set and none next to the tool), "disabled <source>" (value "none") and, in the doctor report, "error".
# effective_language() returns "explicit", "profile" or "message". source_text() / language_source_text() show them.
LANGUAGE_SOURCES = ("explicit", "profile", "message")


def source_text(src: str | None) -> str:
    if not src:
        return ""
    if src in ("unset", "error"):
        return t("profile.source." + src)
    if src.startswith("disabled "):
        return t("profile.source.disabled", source=config.source_text(src[len("disabled "):]))
    return config.source_text(src)


def language_source_text(src: str | None) -> str:
    return t("profile.lang_source." + src) if src in LANGUAGE_SOURCES else (src or "")


class ProfileError(config.ConfigError):
    """A profile that was set but is missing or invalid: the command stops with this message (exit code 1)."""


def _protected_msg(where: str | None, key: str):
    if where is None:  # a top-level key
        return m("profile.v.protected_key", key=repr(key), protected=protected_text())
    return m("profile.v.protected", where=where, key=repr(key), protected=protected_text())


def validate(data) -> list[str]:
    """All problems of a profile (empty list = valid). Unknown keys are errors (typos must not be ignored);
    keys starting with "_" are comments. P4.1: the items are localized texts that carry their message id."""
    if not isinstance(data, dict):
        return [m("profile.v.not_object")]
    errs = []
    if data.get("schema") != SCHEMA:
        errs.append(m("profile.v.schema", schema=repr(SCHEMA), found=repr(data.get("schema"))))
    for k, v in data.items():
        if k.startswith("_"):
            continue
        if k in PROTECTED:
            errs.append(_protected_msg(None, k))
        elif k not in TOP_KEYS:
            errs.append(m("profile.v.unknown_key", key=repr(k), allowed=", ".join(sorted(TOP_KEYS))))
    if "name" in data and not (isinstance(data["name"], str) and data["name"].strip()):
        errs.append(m("profile.v.name"))
    lang = data.get("language")
    if lang is not None and not (isinstance(lang, str) and LANG.match(lang)):
        errs.append(m("profile.v.language", found=repr(lang)))
    prefs = data.get("preferences", {})
    if not isinstance(prefs, dict):
        return errs + [m("profile.v.preferences")]
    for cat, body in prefs.items():
        if cat.startswith("_"):
            continue
        if cat in PROTECTED:
            errs.append(_protected_msg("preferences.", cat))
            continue
        if cat not in CATEGORIES:
            errs.append(m("profile.v.unknown_category", cat=repr(cat), allowed=", ".join(CATEGORIES)))
            continue
        if not isinstance(body, dict):
            errs.append(m("profile.v.category_object", cat=cat))
            continue
        for k, v in body.items():
            if k.startswith("_"):
                continue
            where = f"preferences.{cat}.{k}"
            if k in PROTECTED:
                errs.append(_protected_msg(f"preferences.{cat}.", k))
            elif k not in CATEGORY_KEYS:
                errs.append(m("profile.v.unknown_key", key=where, allowed=", ".join(sorted(CATEGORY_KEYS))))
            elif k == "value":
                allowed = CATEGORIES[cat]
                if allowed is None:
                    errs.append(m("profile.v.no_scale", where=where, cat=cat))
                elif v not in allowed:
                    errs.append(m("profile.v.value_one_of", where=where, allowed=str(allowed), found=repr(v)))
            elif not (isinstance(v, list) and all(isinstance(x, str) and x.strip() for x in v)):
                errs.append(m("profile.v.text_list", where=where))
    return errs


def locate(explicit: str | None = None) -> tuple[Path | None, str]:
    """(profile.json or None, source). Raises ProfileError when a SET profile does not exist.
    source: machine value (see the comment above source_text(), which shows it)."""
    v, src = config.resolve("profile_dir", explicit)
    if v is None:
        return None, "unset"
    if str(v).strip().lower() == "none":
        return None, f"disabled {src}"
    p = Path(v)
    f = p if p.suffix.lower() == ".json" else p / PROFILE_FILE
    if not f.is_file():
        raise ProfileError("profile.not_found", path=f, source=config.source_text(src))
    return f, src


def load(explicit: str | None = None) -> tuple[dict | None, Path | None, str]:
    """(profile data or None, file, source). Invalid profile -> ProfileError with all problems."""
    f, src = locate(explicit)
    if f is None:
        return None, None, src
    try:
        data = json.loads(f.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as e:
        raise ProfileError("profile.invalid_json", path=f, line=e.lineno, col=e.colno, error=e.msg) from None
    errs = validate(data)
    if errs:
        raise ProfileError("profile.invalid", path=f, n=len(errs), errors="\n  - ".join(errs))
    return data, f, src


def effective_language(data: dict | None, requested: str | None = None) -> tuple[str | None, str]:
    """Communication language: explicit request > profile > (None = the language of the user's message).
    Source (machine value): "explicit" | "profile" | "message"; language_source_text() shows it."""
    if requested:
        return requested, "explicit"
    if data and data.get("language"):
        return data["language"], "profile"
    return None, "message"


def text(data: dict | None, f: Path | None, src: str) -> str:
    lines = [t("profile.text.title")]
    if data is None:
        lines += [t("profile.text.profile_src", source=source_text(src)), t("profile.text.general")]
    else:
        lang, lsrc = effective_language(data)
        lines += [t("profile.text.profile", name=data.get("name", t("profile.text.unnamed")), path=f),
                  t("profile.text.source", source=source_text(src)),
                  t("profile.text.language", lang=lang or "–", source=language_source_text(lsrc))]
        for cat in CATEGORIES:
            body = data.get("preferences", {}).get(cat)
            if not body:
                continue
            head = f"- {cat}" + (f": {body['value']}" if body.get("value") else "")
            lines.append(head)
            lines += [f"    {x}" for x in body.get("notes", [])]
            lines += [t("profile.text.prefer", item=x) for x in body.get("prefer", [])]
            lines += [t("profile.text.avoid", item=x) for x in body.get("avoid", [])]
    lines += [t("profile.text.priority", text=priority_text()), t("profile.text.never", text=protected_text())]
    return "\n".join(lines)


def init(target: Path) -> tuple[bool, str]:
    """Create a new profile from the public example. NEVER overwrites an existing profile."""
    target = Path(target)
    f = target if target.suffix.lower() == ".json" else target / PROFILE_FILE
    if f.exists():
        return False, t("profile.init_exists", path=f)
    data = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    data["name"] = "my profile"
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(f)
    return True, t("profile.init_created", path=f)
