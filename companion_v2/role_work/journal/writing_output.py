"""Parse storage structure only; literary quality belongs in the instructions."""

import json

from .models import DreamRecall, JournalDerivatives, JournalDraft, JournalKind


class JournalOutputError(ValueError):
    def __init__(self, code, reason):
        super().__init__(reason)
        self.code = code


def _extract_outermost_object(text):
    start = text.find("{")
    if start < 0:
        return None
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        ch = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
    return None


def object_output(text):
    def pairs(items):
        value = {}
        for key, item in items:
            if key in value:
                raise ValueError("duplicate writing field")
            value[key] = item
        return value
    raw = text.strip()
    # 模型常把整段合法 JSON 包在 ```json 围栏或简短说明前后；剥掉围栏/外围说明再解析，
    # 避免日记或选材被误判为未捕获异常。
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    try:
        value = json.loads(raw, object_pairs_hook=pairs)
    except json.JSONDecodeError:
        outer = _extract_outermost_object(raw)
        if not outer or outer == raw:
            raise
        value = json.loads(outer, object_pairs_hook=pairs)
    if not isinstance(value, dict):
        raise ValueError("writing output must be an object")
    return value


def _object_schema(properties):
    return {"type": "object", "properties": properties, "required": list(properties),
            "additionalProperties": False}


_DRAFT_SCHEMA = _object_schema({
    "body": {"type": "string"},
    "form": {"type": "string"},
    "recall": {"type": "null"},
    "afterglow": {"type": "string", "const": ""},
})
_DRAFT_REQUIRED_FIELDS = frozenset(_DRAFT_SCHEMA["required"])
_DRAFT_ALLOWED_FIELDS = _DRAFT_REQUIRED_FIELDS | frozenset({"derivatives"})
_MAX_DREAM_FRAGMENTS = 32
_FRAGMENT_SCHEMA = _object_schema({
    "text": {"type": "string"},
    "material_ids": {"type": "array", "items": {"type": "string"}, "uniqueItems": True},
})
DERIVATIVES_SCHEMA = _object_schema({
    "summary": {"type": "string"},
    "dream_fragments": {"type": "array", "maxItems": _MAX_DREAM_FRAGMENTS, "items": _FRAGMENT_SCHEMA},
    "continuity": {"type": "string"},
})


def draft_schema(kind, *, inline_derivatives=False):
    properties = dict(_DRAFT_SCHEMA["properties"])
    if kind is JournalKind.DREAM:
        properties.update(recall={"type": "string", "enum": [item.value for item in DreamRecall]},
                          afterglow={"type": "string"})
    if inline_derivatives:
        properties["derivatives"] = DERIVATIVES_SCHEMA
    return {**_DRAFT_SCHEMA, "properties": properties}


def draft_with_inline_derivatives(text, job):
    value = object_output(text)
    keys = set(value)
    if not _DRAFT_REQUIRED_FIELDS <= keys <= _DRAFT_ALLOWED_FIELDS:
        raise ValueError("writing result must contain only its body fields")
    inline_derivatives = value.get("derivatives")
    if job.target.key.kind is JournalKind.DIARY:
        if not isinstance(value["body"], str) or not value["body"].strip():
            raise JournalOutputError("journal_diary_body_missing", "diary output needs a nonempty body")
        draft = JournalDraft(job.target, body=value["body"], form=value["form"], recall=None,
                             afterglow="", sources=job.sources, activities=job.activities,
                             journals=job.recent, materials=job.materials)
        return draft, inline_derivatives
    recall = DreamRecall(value["recall"]) if value["recall"] is not None else None
    if job.target.key.kind is JournalKind.DREAM:
        if recall is DreamRecall.AFTERGLOW:
            if value["body"] != "" or not isinstance(value["afterglow"], str) or not value["afterglow"].strip():
                raise ValueError("afterglow-only recall cannot manufacture a dream body")
        elif not isinstance(value["body"], str) or not value["body"].strip():
            raise ValueError("remembered dream or fragments need their body")
    draft = JournalDraft(job.target, body=value["body"], form=value["form"], recall=recall,
                         afterglow=value["afterglow"], sources=job.sources, activities=job.activities,
                         journals=job.recent, materials=job.materials)
    return draft, inline_derivatives


def draft_output(text, job):
    draft, _ = draft_with_inline_derivatives(text, job)
    return draft


def parse_derivatives_value(value, parent):
    if not isinstance(value, dict) or value.keys() != DERIVATIVES_SCHEMA["properties"].keys():
        raise ValueError("derived result must contain only its material fields")
    fragments = value["dream_fragments"]
    if not isinstance(fragments, list) or len(fragments) > _MAX_DREAM_FRAGMENTS:
        raise ValueError("derived fragments are not a bounded list")
    texts, origins = [], []
    known = {item.material_id for item in parent.draft.materials}
    for fragment in fragments:
        if not isinstance(fragment, dict) or fragment.keys() != _FRAGMENT_SCHEMA["properties"].keys():
            raise ValueError("fragment must retain its provenance")
        ids = fragment["material_ids"]
        if (not isinstance(ids, list) or any(not isinstance(item, str) or item not in known for item in ids)
                or len(set(ids)) != len(ids)):
            raise ValueError("fragment cannot invent or repeat material references")
        texts.append(fragment["text"])
        origins.append(tuple(ids))
    return JournalDerivatives(parent.reference, value["summary"], tuple(texts), value["continuity"], tuple(origins))


def derivatives_output(text, parent):
    return parse_derivatives_value(object_output(text), parent)
