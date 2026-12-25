"""Type validation of analysis/annotations.json (0.3.2).

annotations.json is written by hand (agent / user) after visual inspection. The code that reads it expects
concrete types (trip.route is an object, clips.<key>.subject is {yaw, pitch}, ...). Before 0.3.2 a wrong type
crashed deep inside context / review with an AttributeError / TypeError. Now every command that reads the file
validates it first and stops with ALL errors at once: file, field, expected type, actual type, example.

Rules:
- only fields the code actually reads are checked; unknown keys are allowed (notes) and never reported as errors;
- a wrong type or an impossible value (rating outside 0-5, subject_box outside 0-1) is an ERROR -> the command stops;
- doubtful but harmless values (yaw outside -180..180, clip key without "@") are WARNINGS only;
- nothing is ever changed automatically (no coercion, no silent fixes) - the file is read only.
Older valid formats stay valid (warning at most): travel_yaw "static", activity as text or {activity: share}, look
values as text or list, a subject described only in words, an occluder / avoid note without a direction, missing
optional fields."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from .common import read_json
from .i18n import Msg, m as _m, record, t as _t

RATING_KEYS = ("aesthetic", "story", "environment_interest", "composition", "technical")
LOOK_FIELDS = ("dir", "fg", "main", "depth")

EXAMPLES = {  # language-neutral examples; the ones with words for people are message ids (LOCAL_EXAMPLES, P4.1)
    "trip": '"trip": {"route": {"distance_km": 25.0, "ascent_m": 1800, "duration_h": 8.0}}',
    "subjects": '{"yaw": 30, "pitch": 0, "kind": "person"}',
    "look": '"look": {"dir": "side", "fg": "grass", "main": ["peaks", "valley"], "depth": "far"}',
    "distractor": '{"type": "pole", "area": 0.05, "role": "context", "covers_subject": false}',
    "str_list": '["hiking_poles", "summit_cross"]',
    "bool": 'true / false',
    "text": '"text"',
    "object": '{...}',
}
# examples with a word or a remark for people: message id annotations.example.<key>
LOCAL_EXAMPLES = ("route", "subject", "subject_box", "occluder", "rating", "views_considered", "yaw", "track")


def _ex(key: str) -> str:
    """Example for an error report: a localized example (LOCAL_EXAMPLES), a neutral one (EXAMPLES) or the given
    literal example."""
    if key in LOCAL_EXAMPLES:
        return _t("annotations.example." + key)
    return EXAMPLES.get(key, key)


class AnnotationError(Exception):
    """Invalid annotations.json. str(e) is the full multi-line report; e.errors / e.warnings are the items.
    P4.1: texts in the items are localized; "expected" / "actual" / "note" are i18n.Msg (they carry .id) and every
    warning has "msg_id" / "msg_params" besides "msg"."""

    def __init__(self, path, errors: list[dict], warnings: list[dict]):
        self.path, self.errors, self.warnings = str(path), errors, warnings
        super().__init__(format_report(path, errors, warnings))


def type_name(v) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return _m("annotations.type.bool")
    if isinstance(v, (int, float)):
        return _m("annotations.type.number")
    if isinstance(v, str):
        return _m("annotations.type.text")
    if isinstance(v, list):
        return _m("annotations.type.list")
    if isinstance(v, dict):
        return _m("annotations.type.object")
    return type(v).__name__


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


class _V:
    def __init__(self):
        self.errors: list[dict] = []
        self.warnings: list[dict] = []

    def err(self, field: str, expected: str, value, example: str, note: str = ""):
        self.errors.append({"field": field, "expected": expected, "actual": type_name(value),
                            "value": _short(value), "example": example, "note": note})

    def warn(self, field: str, msg: str):
        w = {"field": field, "msg": msg}
        if isinstance(msg, Msg):  # P4.1: language-independent identity of the warning
            w.update(msg_id=msg.id, msg_params=record(msg.id, **msg.params)["params"])
        self.warnings.append(w)

    # -- primitives -------------------------------------------------------------------------------------------
    def obj(self, v, f, ex="object") -> bool:
        if not isinstance(v, dict):
            self.err(f, _m("annotations.type.object"), v, _ex(ex))
            return False
        return True

    def lst(self, v, f, ex="str_list") -> bool:
        if not isinstance(v, list):
            self.err(f, _m("annotations.type.list"), v, _ex(ex))
            return False
        return True

    def text(self, v, f, ex="text"):
        if v is not None and not isinstance(v, str):
            self.err(f, _m("annotations.type.text"), v, _ex(ex))

    def boolean(self, v, f):
        if v is not None and not isinstance(v, bool):
            self.err(f, _m("annotations.expect.bool"), v, _ex("bool"))

    def number(self, v, f, ex, lo=None, hi=None, hard=True):
        if v is None:
            return
        if not _num(v):
            self.err(f, _m("annotations.type.number"), v, _ex(ex))
            return
        if (lo is not None and v < lo) or (hi is not None and v > hi):
            if hard:
                self.err(f, _m("annotations.expect.number_range", lo=str(lo), hi=str(hi)), v, _ex(ex),
                         _m("annotations.note.out_of_range"))
            else:
                self.warn(f, _m("annotations.warn.unusual_range", value=str(v), lo=str(lo), hi=str(hi)))

    def str_list(self, v, f):
        if v is None:
            return
        if self.lst(v, f):
            for i, x in enumerate(v):
                if not isinstance(x, str):
                    self.err(f"{f}[{i}]", _m("annotations.type.text"), x, _ex("str_list"))

    def yaw(self, v, f, ex="yaw"):
        self.number(v, f, ex, -180, 180, hard=False)

    def pair(self, v, f, ex, lo=None, hi=None):
        """[a, b] of numbers."""
        if v is None:
            return
        if not isinstance(v, list) or len(v) != 2 or not all(_num(x) for x in v):
            self.err(f, _m("annotations.expect.pair"), v, _ex(ex))
            return
        if lo is not None and any(x < lo or x > hi for x in v):
            self.err(f, _m("annotations.expect.pair_range", lo=str(lo), hi=str(hi)), v, _ex(ex),
                     _m("annotations.note.out_of_range"))


def _short(v) -> str:
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) <= 60 else s[:57] + "..."


# -- sections -----------------------------------------------------------------------------------------------------
def _region(V: _V, r, f: str, need_yaw: bool):
    if not V.obj(r, f, "occluder"):
        return
    if need_yaw and "yaw" not in r:
        # older free-form note (e.g. only a time range "t") - valid, but it has no direction
        V.warn(f, _m("annotations.warn.region_no_yaw"))
    else:
        V.pair(r.get("yaw"), f + ".yaw", "occluder")
    V.pair(r.get("pitch"), f + ".pitch", "occluder", -90, 90)
    V.text(r.get("what"), f + ".what", "occluder")
    V.boolean(r.get("is_subject_body"), f + ".is_subject_body")


def _media(V: _V, mid: str, m):
    f = f"media[{json.dumps(mid, ensure_ascii=False)}]"
    if not V.obj(m, f):
        return
    a = m.get("activity")
    if a is not None and not isinstance(a, (str, dict)):
        V.err(f + ".activity", _m("annotations.expect.activity"), a, '"activity": "alpine"')
    for k in ("cues", "environment", "available_views"):
        V.str_list(m.get(k), f"{f}.{k}")
    for k in ("occluders", "avoid"):
        if m.get(k) is not None and V.lst(m[k], f"{f}.{k}", "occluder"):
            for i, r in enumerate(m[k]):
                _region(V, r, f"{f}.{k}[{i}]", need_yaw=True)
    if m.get("subjects") is not None and V.lst(m["subjects"], f + ".subjects", "subjects"):
        for i, s in enumerate(m["subjects"]):
            g = f"{f}.subjects[{i}]"
            if V.obj(s, g, "subjects"):
                V.yaw(s.get("yaw"), g + ".yaw", "subjects")
                V.number(s.get("pitch"), g + ".pitch", "subjects", -90, 90)
                V.text(s.get("kind"), g + ".kind", "subjects")
    if m.get("tracks") is not None and V.lst(m["tracks"], f + ".tracks", "track"):
        from .tracks import validate_track
        for i, tr in enumerate(m["tracks"]):
            g = f"{f}.tracks[{i}]"
            if not V.obj(tr, g, '{"id": "t1", "role": "subject", "keys": [{"t": 3, "yaw": 20, "pitch": 0}]}'):
                continue
            keys = tr.get("keys")
            if not isinstance(keys, list) or not all(isinstance(k, dict) for k in keys):
                V.err(g + ".keys", _m("annotations.expect.keys"), keys,
                      '"keys": [{"t": 3.0, "yaw": 20, "pitch": 0, "half_w": 8, "half_h": 20}]')
                continue
            bad = False
            for j, k in enumerate(keys):
                for x in ("t", "yaw", "pitch", "half_w", "half_h", "conf"):
                    if k.get(x) is not None and not _num(k[x]):
                        V.err(f"{g}.keys[{j}].{x}", _m("annotations.type.number"), k[x], '{"t": 3.0, "yaw": 20, "pitch": 0}')
                        bad = True
            if not bad:
                for e in validate_track(tr):
                    V.err(g, _m("annotations.expect.track"), tr.get("id"), '{"id": "t1", "role": "subject", "keys": [...]}', e)
    _direction(V, m, f)


def _direction(V: _V, a: dict, f: str):
    tv = a.get("travel_yaw")
    if tv is not None and tv != "static":
        if _num(tv):
            V.yaw(tv, f + ".travel_yaw")
        else:
            V.err(f + ".travel_yaw", _m("annotations.expect.travel_yaw"), tv, _ex("yaw"))
    V.yaw(a.get("reference_yaw"), f + ".reference_yaw")
    V.text(a.get("motion"), f + ".motion", '"motion": "static"')


def _look(V: _V, lk, f: str):
    if not V.obj(lk, f, "look"):
        return
    for k in LOOK_FIELDS:
        v = lk.get(k)
        if v is None or isinstance(v, str):
            continue
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            V.err(f"{f}.{k}", _m("annotations.expect.text_or_list"), v, _ex("look"))
    V.str_list(lk.get("uncertain"), f + ".uncertain")
    V.text(lk.get("aspect"), f + ".aspect", '"aspect": "9:16"')


def _clip(V: _V, key: str, c, prefix: str = "clips"):
    f = f"{prefix}[{json.dumps(key, ensure_ascii=False)}]"
    if not V.obj(c, f):
        return
    V.str_list(c.get("motifs"), f + ".motifs")
    for k in RATING_KEYS:
        V.number(c.get(k), f"{f}.{k}", "rating", 0, 5)
    if c.get("distractors") is not None and V.lst(c["distractors"], f + ".distractors", "distractor"):
        for i, d in enumerate(c["distractors"]):
            g = f"{f}.distractors[{i}]"
            if V.obj(d, g, "distractor"):
                V.text(d.get("type"), g + ".type", "distractor")
                V.number(d.get("area"), g + ".area", "distractor", 0, 1)
                V.text(d.get("role"), g + ".role", "distractor")
                V.boolean(d.get("covers_subject"), g + ".covers_subject")
    s = c.get("subject")
    if s is not None:
        if isinstance(s, dict):
            V.yaw(s.get("yaw"), f + ".subject.yaw", "subject")
            V.number(s.get("pitch"), f + ".subject.pitch", "subject", -90, 90)
            V.text(s.get("kind"), f + ".subject.kind", "subject")
        elif isinstance(s, str):
            # older format: the subject described in words - valid, but it has no position
            V.warn(f + ".subject", _m("annotations.warn.subject_words"))
        else:
            V.err(f + ".subject", _m("annotations.expect.subject"), s, _ex("subject"))
    b = c.get("subject_box")
    if b is not None:
        if not isinstance(b, list) or len(b) != 4 or not all(_num(x) for x in b):
            V.err(f + ".subject_box", _m("annotations.expect.box4"), b, _ex("subject_box"))
        elif any(x < 0 or x > 1 for x in b) or b[0] >= b[2] or b[1] >= b[3]:
            V.err(f + ".subject_box", _m("annotations.expect.box_range"), b, _ex("subject_box"),
                  _m("annotations.note.out_of_range"))
    V.text(c.get("track"), f + ".track", "track")
    V.boolean(c.get("climax"), f + ".climax")
    V.text(c.get("ending"), f + ".ending", '"ending": "calm"')
    if c.get("look") is not None:
        _look(V, c["look"], f + ".look")
    if c.get("looks") is not None and V.obj(c["looks"], f + ".looks", '"looks": {"9:16": {"dir": "side", ...}}'):
        for asp, lk in c["looks"].items():
            _look(V, lk, f"{f}.looks[{json.dumps(asp)}]")
    vc = c.get("views_considered")
    if vc is not None and V.lst(vc, f + ".views_considered", "views_considered"):
        for i, v in enumerate(vc):
            g = f"{f}.views_considered[{i}]"
            if V.obj(v, g, "views_considered"):
                V.yaw(v.get("yaw"), g + ".yaw", "views_considered")
                V.number(v.get("pitch"), g + ".pitch", "views_considered", -90, 90)
                V.text(v.get("note"), g + ".note", "views_considered")
    _direction(V, c, f)


def _clip_key(V: _V, key: str, media_ids=None) -> str | None:
    """0.3.3 D: check a clip key '<media_id>@<source s>' against the way review pairs it (review.ann_key: source
    time rounded to 0.5 s, written with one decimal). Nothing is rounded or renamed - only reported.
    Returns the key review would look for (None if the time is not a number)."""
    f = f"clips[{json.dumps(key, ensure_ascii=False)}]"
    mid, t = key.split("@", 1)
    if media_ids is not None and mid not in media_ids:
        import difflib
        near = difflib.get_close_matches(mid, list(media_ids), n=2, cutoff=0.5)
        V.warn(f, _m("annotations.warn.media_unknown_near", media_id=mid, near=", ".join(near)) if near
               else _m("annotations.warn.media_unknown", media_id=mid))
    if t == "photo":
        return key
    try:
        v = float(t)
    except ValueError:
        V.err(f, _m("annotations.expect.clip_key"), t, '"VID_123@18.5": {...}',
              _m("annotations.note.time_not_number"))
        return None
    good = f"{mid}@{round(v * 2) / 2:.1f}"
    if good != key:
        on_grid = abs(v * 2 - round(v * 2)) < 1e-9
        V.warn(f, _m("annotations.warn.key_written_differently" if on_grid else "annotations.warn.key_off_grid",
                     time=t, good=json.dumps(good, ensure_ascii=False)))
    return good


def validate(ann, media_ids=None) -> tuple[list[dict], list[dict]]:
    """(errors, warnings) of an annotations document. Never modifies `ann`. media_ids (optional, from media.json)
    lets the clip keys be checked against the project's media (0.3.3 D)."""
    V = _V()
    if not isinstance(ann, dict):
        V.err(_t("annotations.root"), _m("annotations.type.object"), ann, '{"media": {...}, "clips": {...}}')
        return V.errors, V.warnings
    V.text(ann.get("rated_by"), "rated_by")
    t = ann.get("trip")
    if t is not None and V.obj(t, "trip", "trip"):
        r = t.get("route")
        if r is not None and V.obj(r, "trip.route", "route"):
            for k in ("distance_km", "ascent_m", "duration_h"):
                V.number(r.get(k), f"trip.route.{k}", "route", 0, None)
    V.str_list(ann.get("leitmotifs"), "leitmotifs")
    if ann.get("media") is not None and V.obj(ann["media"], "media"):
        for mid, m in ann["media"].items():
            _media(V, mid, m)
    if ann.get("clips") is not None and V.obj(ann["clips"], "clips"):
        canon: dict = {}
        for key, c in ann["clips"].items():
            if "@" not in key:
                V.warn(f"clips[{json.dumps(key, ensure_ascii=False)}]", _m("annotations.warn.key_without_at"))
            else:
                ck = _clip_key(V, key, media_ids)
                if ck:
                    canon.setdefault(ck, []).append(key)
            _clip(V, key, c)
        for ck, keys in canon.items():  # 0.3.3 D: two keys of the same shot - only the exact one is ever used
            if len(keys) > 1:
                V.warn("clips[" + ", ".join(json.dumps(k, ensure_ascii=False) for k in keys) + "]",
                       _m("annotations.warn.duplicate_keys" if ck in keys else "annotations.warn.duplicate_keys_none",
                          n=len(keys), key=json.dumps(ck, ensure_ascii=False)))
    if ann.get("media") is not None and isinstance(ann["media"], dict):
        from .trackstore import track_ref_items  # 0.3.3 C: a clip naming a track that does not exist
        for fld, msg in track_ref_items(ann):
            V.warn(fld, msg)
    tls = ann.get("timelines")
    if tls is not None and V.obj(tls, "timelines", '"timelines": {"timeline_9x16": {"clips": {"s05": {...}}}}'):
        for stem, tl in tls.items():
            g = f"timelines[{json.dumps(stem)}]"
            if V.obj(tl, g) and tl.get("clips") is not None and V.obj(tl["clips"], g + ".clips"):
                for cid, c in tl["clips"].items():
                    _clip(V, cid, c, g + ".clips")
    return V.errors, V.warnings


def format_report(path, errors: list[dict], warnings: list[dict]) -> str:
    L = [_t("annotations.report.title", path=path),
         _t("annotations.report.summary", errors=len(errors), warnings=len(warnings))]
    for i, e in enumerate(errors, 1):
        kw = dict(i=i, field=e["field"], expected=e["expected"], actual=e["actual"], value=e["value"])
        L.append(_t("annotations.report.error_note", note=e["note"], **kw) if e.get("note")
                 else _t("annotations.report.error", **kw))
        L.append(_t("annotations.report.example", example=e["example"]))
    for w in warnings:
        L.append(_t("annotations.report.warning", field=w["field"], msg=w["msg"]))
    return "\n".join(L)


def load_annotations(path: Path, default=None, strict: bool = True, store: dict | None = None):
    """Read annotations.json and validate it. Missing file -> `default`. Invalid -> AnnotationError (strict).
    0.3.3 C: `store` (analysis/tracks/_store.json) is joined in before validation (trackstore.apply)."""
    path = Path(path)
    if not path.exists():
        if store and (store.get("media") or store.get("clips")):
            from .trackstore import apply
            base = default if isinstance(default, dict) else {"media": {}, "clips": {}}
            ann, notes = apply(base, store)
            for n_ in notes:
                print(_t("annotations.tracks_note", note=n_), file=sys.stderr)
            return ann
        return default
    try:
        ann = read_json(path)
    except json.JSONDecodeError as exc:
        raise AnnotationError(path, [{"field": _t("annotations.json_field", line=exc.lineno, col=exc.colno),
                                      "expected": _m("annotations.expect.json"),
                                      "actual": _m("annotations.json_syntax"), "value": exc.msg,
                                      "example": _t("annotations.json_example"), "note": ""}], [])
    notes = []
    if store:
        from .trackstore import apply
        ann, notes = apply(ann, store)
    errors, warnings = validate(ann)
    if errors and strict:
        raise AnnotationError(path, errors, warnings)
    for n_ in notes:
        print(_t("annotations.tracks_note", note=n_), file=sys.stderr)
    if warnings:
        print(_t("annotations.warnings_summary", name=path.name, n=len(warnings)), file=sys.stderr)
    return ann


def project_annotations(project_dir: Path, default=None):
    """annotations.json of a project, with the stored tracks joined in (0.3.3 C; no store = as before)."""
    from .trackstore import load as load_store
    return load_annotations(Path(project_dir) / "analysis" / "annotations.json", default,
                            store=load_store(project_dir))
