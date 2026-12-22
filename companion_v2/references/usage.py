"""Structured, role-owned guidance for selecting saved image references."""

import re

from companion_v2.execution.models import TaskError


OUTFIT_CATEGORIES = ("", "home", "daily", "uniform", "formal", "swim", "custom")
OUTFIT_LOCKS = ("request", "reference")
MAX_SUBJECT_NAME = 40
MAX_SUBJECT_RELATION = 40
MAX_SUBJECT_ALIASES = 8
MAX_SUBJECT_ALIAS = 40
DEFAULTS = {
    "base_identity": False,
    "outfit_category": "",
    "outfit_lock": "request",
    "preferred_scene": "",
    "scenes": [],
    "times": [],
    "excluded_scenes": [],
    "excluded_times": [],
    "subject_name": "",
    "subject_aliases": [],
    "subject_relation": "",
}
_REQUIRED_KEYS = frozenset({
    "base_identity",
    "outfit_category",
    "outfit_lock",
    "preferred_scene",
    "scenes",
    "times",
    "excluded_scenes",
    "excluded_times",
})


def _valid_subject_text(value, *, maximum):
    return (
        type(value) is str
        and value == value.strip()
        and len(value) <= maximum
        and "\x00" not in value
        and "\n" not in value
        and "\r" not in value
    )


def validate_usage(value):
    if type(value) is not dict:
        raise TaskError("reference_usage_invalid", "reference usage fields are incomplete")
    keys = set(value)
    if not _REQUIRED_KEYS.issubset(keys) or keys - set(DEFAULTS):
        raise TaskError("reference_usage_invalid", "reference usage fields are incomplete")
    normalized = {key: (list(default) if isinstance(default, list) else default) for key, default in DEFAULTS.items()}
    normalized.update(value)
    if (type(normalized["base_identity"]) is not bool
            or normalized["outfit_category"] not in OUTFIT_CATEGORIES
            or normalized["outfit_lock"] not in OUTFIT_LOCKS
            or type(normalized["preferred_scene"]) is not str
            or normalized["preferred_scene"] and not re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,31}", normalized["preferred_scene"])):
        raise TaskError("reference_usage_invalid", "reference usage choices are invalid")
    for key in ("scenes", "times", "excluded_scenes", "excluded_times"):
        items = normalized[key]
        if (type(items) is not list or len(items) > 16
                or any(type(item) is not str or not item or item != item.strip()
                       or len(item) > 80 for item in items)
                or len(set(items)) != len(items)):
            raise TaskError("reference_usage_invalid", "reference scene and time tags must be unique bounded text")
    if (not _valid_subject_text(normalized["subject_name"], maximum=MAX_SUBJECT_NAME)
            or not _valid_subject_text(normalized["subject_relation"], maximum=MAX_SUBJECT_RELATION)):
        raise TaskError("reference_usage_invalid", "reference subject fields must be bounded trimmed text")
    aliases = normalized["subject_aliases"]
    if (type(aliases) is not list or len(aliases) > MAX_SUBJECT_ALIASES
            or any(not _valid_subject_text(item, maximum=MAX_SUBJECT_ALIAS) or not item for item in aliases)
            or len(set(aliases)) != len(aliases)):
        raise TaskError("reference_usage_invalid", "reference subject aliases must be unique bounded text")
    return {key: list(item) if isinstance(item, list) else item for key, item in normalized.items()}


def default_usage():
    return {key: list(value) if isinstance(value, list) else value for key, value in DEFAULTS.items()}
