"""Non-reversible secret and proxy URL masking helpers for safe UI display.

Strictly stdlib-only inside ``companion_v2`` so both domain stores and host web
APIs can share identical masking behavior without leaking raw secrets on GET.
"""

from __future__ import annotations

from urllib.parse import urlsplit


def mask_secret(value: object) -> str:
    """Return a non-reversible masked tail hint for a secret string (never plaintext)."""
    if not isinstance(value, str):
        return "••••" if value else ""
    raw = str(value or "").strip()
    if not raw:
        return ""
    if len(raw) < 4:
        return "••••"
    if len(raw) < 8:
        return f"••••{raw[-2:]}"
    tail = raw[-4:]
    if len(raw) >= 12:
        if raw.startswith("AIza"):
            return f"AIza••••{tail}"
        for sep in ("-", "_"):
            idx = raw.find(sep)
            if 2 <= idx <= 4 and raw[:idx].isalpha():
                return f"{raw[:idx + 1]}••••{tail}"
    return f"••••{tail}"


def mask_proxy_url(value: object) -> str:
    """Return a safe display hint for a proxy URL, masking any embedded credentials."""
    raw = str(value or "").strip()
    if not raw:
        return ""
    try:
        parsed = urlsplit(raw)
    except ValueError:
        return "••••"
    if parsed.scheme and parsed.hostname:
        host = f"[{parsed.hostname}]" if ":" in parsed.hostname else parsed.hostname
        try:
            port = f":{parsed.port}" if parsed.port else ""
        except ValueError:
            port = ""
        if parsed.username is not None or parsed.password is not None:
            return f"{parsed.scheme}://••••@{host}{port}"
        return f"{parsed.scheme}://{host}{port}"
    return "••••"
