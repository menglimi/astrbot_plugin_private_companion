"""Ordered model fallback IDs shared by saved routes and host defaults."""

MAX_FALLBACK_PROVIDERS = 8


def fallback_ids(value, *, strict=False):
    """Read the legacy single ID, newline-separated task values, or a host list."""
    if isinstance(value, str):
        values = value.split("\n") if value.strip() else ()
    elif isinstance(value, (list, tuple)):
        values = value
    else:
        values = ()
        if strict:
            raise ValueError("fallback providers must be an ordered list of IDs")
    ids = []
    for raw in values:
        item = raw.strip() if isinstance(raw, str) else ""
        if not item or len(item) > 512 or any(char in item for char in "\r\n\x00") or item in ids:
            if strict:
                raise ValueError("fallback providers must be distinct, valid model IDs")
            continue
        if len(ids) == MAX_FALLBACK_PROVIDERS:
            if strict:
                raise ValueError("at most eight fallback providers may be configured")
            break
        ids.append(item)
    return tuple(ids)
