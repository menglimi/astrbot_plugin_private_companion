"""Small page preferences carried by one browser cookie, without server storage."""

import base64
import binascii
import hashlib
import json
import math


REQUIRED_BROWSER_PREFERENCE_KEYS = ("selection", "room_card_position")
CORE_BROWSER_PREFERENCE_KEYS = REQUIRED_BROWSER_PREFERENCE_KEYS
OPTIONAL_BROWSER_PREFERENCE_KEYS = ("room_card_collapsed", "view_mode")
BROWSER_PREFERENCE_KEYS = REQUIRED_BROWSER_PREFERENCE_KEYS + OPTIONAL_BROWSER_PREFERENCE_KEYS
BROWSER_PREFERENCE_MAX_AGE = 365 * 24 * 60 * 60
MAX_BROWSER_PREFERENCES_BYTES = 8192
MAX_BROWSER_PREFERENCE_COOKIE_BYTES = 3500


def browser_preference_cookie_name(installation_id, username):
    identity = json.dumps([installation_id, username], ensure_ascii=False, separators=(",", ":"))
    namespace = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]
    return f"companion_browser_preferences_{namespace}"


def valid_browser_preference(key, value):
    if value is None:
        return True
    if key == "room_card_collapsed":
        return type(value) is bool
    if type(value) is not dict:
        return False
    if key == "selection":
        if set(value) != {"bot_id", "role_id", "target_id"}:
            return False
        return all(type(value[field]) is str and bool(value[field].strip())
                   and len(value[field]) <= 512 for field in ("bot_id", "role_id")) and (
            value["target_id"] is None or (
                type(value["target_id"]) is str and bool(value["target_id"].strip())
                and len(value["target_id"]) <= 512))
    if key == "room_card_position":
        return set(value) in ({"left", "bottom"}, {"right", "bottom"}, {"left", "top"}) and all(
            type(coordinate) in (int, float) and math.isfinite(coordinate) and coordinate >= 0
            for coordinate in value.values())
    if key == "view_mode":
        return set(value) == {"mode"} and value["mode"] in ("simple_private", "full")
    return False


def normalize_browser_preferences(preferences):
    normalized = {key: preferences.get(key) for key in CORE_BROWSER_PREFERENCE_KEYS}
    for key in OPTIONAL_BROWSER_PREFERENCE_KEYS:
        if preferences.get(key) is not None:
            normalized[key] = preferences[key]
    return normalized


def encode_browser_preferences(preferences):
    compact = {
        key: value
        for key, value in preferences.items()
        if key in REQUIRED_BROWSER_PREFERENCE_KEYS or value is not None
    }
    raw = json.dumps({"version": 1, "preferences": compact}, ensure_ascii=False,
                     allow_nan=False, separators=(",", ":")).encode("utf-8")
    encoded = base64.urlsafe_b64encode(raw).decode("ascii")
    if len(encoded) > MAX_BROWSER_PREFERENCE_COOKIE_BYTES:
        raise ValueError("browser preference is too large for a cookie")
    return encoded


def read_browser_preferences(cookies, name):
    empty = dict.fromkeys(REQUIRED_BROWSER_PREFERENCE_KEYS)
    encoded = cookies.get(name)
    if type(encoded) is not str or len(encoded) > MAX_BROWSER_PREFERENCE_COOKIE_BYTES:
        return empty
    try:
        raw = base64.b64decode(encoded, altchars=b"-_", validate=True)
        document = json.loads(raw.decode("utf-8"))
        if type(document) is not dict or document.get("version") != 1:
            return empty
        preferences = document.get("preferences")
        if (type(preferences) is dict
                and set(REQUIRED_BROWSER_PREFERENCE_KEYS) <= set(preferences) <= set(BROWSER_PREFERENCE_KEYS)
                and all(valid_browser_preference(key, value) for key, value in preferences.items())):
            return normalize_browser_preferences(preferences)
    except (ValueError, UnicodeError, TypeError, OverflowError, RecursionError, binascii.Error):
        pass
    return empty
