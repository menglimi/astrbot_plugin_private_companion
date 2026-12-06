"""Versioned credential redaction for durable message sources.

Offsets refer to the stored, redacted text. A keyed input fingerprint preserves
replay conflicts even when different credentials produce the same visible text.
"""

from dataclasses import replace
import hashlib
import hmac
import re
import secrets

from companion_v2.execution.models import encode


PROFILE = "redacted-text.v1"
REDACTED = "[REDACTED]"
_TOKEN = re.compile(r"(?<![A-Za-z0-9_])(?:abk_[A-Za-z0-9]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{30,}|sk-[A-Za-z0-9_-]{16,})(?![A-Za-z0-9_-])")
_SERVICE_TOKEN = re.compile(
    r"(?<![A-Za-z0-9_])(?:xox[baprs]-[A-Za-z0-9-]{10,}|mfa\.[A-Za-z0-9_-]{20,}|"
    r"[0-9]{6,}:[A-Za-z0-9_-]{25,}|(?:AKIA|ASIA)[A-Z0-9]{16})(?![A-Za-z0-9_-])"
)
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
_PRIVATE = re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----.*?-----END (?:[A-Z0-9]+ )*PRIVATE KEY-----", re.I | re.S)
_BEARER = re.compile(r"\bBearer[ \t]+[A-Za-z0-9._~+/=-]{8,}", re.I)
_URL = re.compile(r"((?:https?|ftp|postgres(?:ql)?|mysql|redis|mongodb(?:\+srv)?|amqps?)://[^:/\s]+:)([^@/\s]+)(@)", re.I)
_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_CREDENTIAL_VALUE_RE = re.compile(r"^[A-Za-z0-9._~+/!@#$%^&*=-]{4,}$")
_PLAIN_NUMBER_RE = re.compile(r"^[+-]?\d+(?:\.\d+)?$")
_ASSIGN_STRICT = re.compile(
    r"""(?P<prefix>(?:["'](?P<qkey>password|passwd|secret|api[_-]?key|access[_-]?token|refresh[_-]?token|authorization|client[_-]?secret|private[_-]?key)["']|(?<![A-Za-z0-9_])(?P<key>password|passwd|secret|api[_-]?key|access[_-]?token|refresh[_-]?token|authorization|client[_-]?secret|private[_-]?key)(?![A-Za-z0-9_]))\s*[:：=]\s*)"""
    r"""(?P<value>"(?:[^"\\\r\n]|\\.)*"|'(?:[^'\\\r\n]|\\.)*'|\[REDACTED\]|[^\s,;，。；&"'{}\[\]\r\n]+)""",
    re.I,
)
_ASSIGN_TOKEN_KV = re.compile(
    r"""(?P<prefix>(?:["']token["']|(?<![A-Za-z0-9_])token(?![A-Za-z0-9_]))\s*[:：=]\s*)"""
    r"""(?P<value>"(?:[^"\\\r\n]|\\.)*"|'(?:[^'\\\r\n]|\\.)*'|\[REDACTED\]|[^\s,;，。；&"'{}\[\]\r\n]+)""",
    re.I,
)
_ASSIGN_NATURAL = re.compile(
    r"""(?P<prefix>(?:["']?(?:password|passwd|secret|api[_-]?key|access[_-]?token|refresh[_-]?token|authorization|client[_-]?secret|private[_-]?key|密码|口令|验证码|令牌|密钥|秘钥)["']?)\s*(?:[:：=]|是|为)\s*)"""
    r"""(?P<value>"(?:[^"\\\r\n]|\\.)*"|'(?:[^'\\\r\n]|\\.)*'|\[REDACTED\]|[A-Za-z0-9._~+/!@#$%^&*=-]+)""",
    re.I,
)
_ASSIGN_TOKEN_NATURAL = re.compile(
    r"""(?P<prefix>(?<![A-Za-z0-9_])token(?![A-Za-z0-9_])\s*(?:是|为)\s*)"""
    r"""(?P<value>"(?:[^"\\\r\n]|\\.)*"|'(?:[^'\\\r\n]|\\.)*'|\[REDACTED\]|[A-Za-z0-9._~+/=-]{12,})""",
    re.I,
)


def _strip_quotes(raw):
    if len(raw) >= 2 and raw[0] in ('"', "'") and raw[-1] == raw[0]:
        return raw[1:-1]
    return raw


def _looks_like_credential_value(raw):
    if raw == REDACTED:
        return True
    inner = _strip_quotes(raw).strip()
    if not inner or _CJK_RE.search(inner):
        return False
    return bool(_CREDENTIAL_VALUE_RE.fullmatch(inner))


def _looks_like_token_kv_value(raw):
    """For bare ``token=...`` / ``token: ...`` assignments, preserve numeric counts like ``token=2000``."""
    if raw == REDACTED:
        return True
    inner = _strip_quotes(raw).strip()
    if len(inner) < 8 or _CJK_RE.search(inner):
        return False
    if _PLAIN_NUMBER_RE.fullmatch(inner):
        return False
    if not _CREDENTIAL_VALUE_RE.fullmatch(inner):
        return False
    return any(ch.isalpha() for ch in inner)


def _looks_like_high_entropy_token_value(raw):
    if raw == REDACTED:
        return True
    inner = _strip_quotes(raw).strip()
    if len(inner) < 12 or _CJK_RE.search(inner):
        return False
    if not _CREDENTIAL_VALUE_RE.fullmatch(inner):
        return False
    has_digit = any(ch.isdigit() for ch in inner)
    has_alpha = any(ch.isalpha() for ch in inner)
    return has_digit and has_alpha


def _format_redacted_assignment(match):
    raw = match["value"]
    if raw[:1] in ('"', "'") and raw[-1:] == raw[:1]:
        replacement = raw[0] + REDACTED + raw[-1]
    elif match["prefix"].startswith('"') and ":" in match["prefix"]:
        replacement = '"' + REDACTED + '"'
    else:
        replacement = REDACTED
    return match["prefix"] + replacement


def redact_text(value):
    if not isinstance(value, str):
        raise ValueError("source text must be a string")
    value = _PRIVATE.sub(REDACTED, value)
    value = _TOKEN.sub(REDACTED, value)
    value = _SERVICE_TOKEN.sub(REDACTED, value)
    value = _JWT.sub(REDACTED, value)
    value = _BEARER.sub("Bearer " + REDACTED, value)
    value = _URL.sub(lambda m: m[1] + REDACTED + m[3], value)
    value = _ASSIGN_STRICT.sub(_format_redacted_assignment, value)

    def _redact_if_credential(match):
        if _looks_like_credential_value(match["value"]):
            return _format_redacted_assignment(match)
        return match.group(0)

    def _redact_if_token_kv(match):
        if _looks_like_token_kv_value(match["value"]):
            return _format_redacted_assignment(match)
        return match.group(0)

    def _redact_if_high_entropy_token(match):
        if _looks_like_high_entropy_token_value(match["value"]):
            return _format_redacted_assignment(match)
        return match.group(0)

    value = _ASSIGN_TOKEN_KV.sub(_redact_if_token_kv, value)
    value = _ASSIGN_NATURAL.sub(_redact_if_credential, value)
    value = _ASSIGN_TOKEN_NATURAL.sub(_redact_if_high_entropy_token, value)
    return value


def prepare_message(runtime, record):
    safe = redact_text(record.payload)
    if safe == record.payload:
        return record
    # The installation metadata contains only a random local key, never input.
    # This does not create a second source store or a reversible credential index.
    with runtime.transaction() as connection:
        key_name = "sources." + PROFILE + ".key"
        row = connection.execute("SELECT value FROM runtime_metadata WHERE key = ?", (key_name,)).fetchone()
        if row is None:
            secret = secrets.token_hex(32)
            connection.execute("INSERT INTO runtime_metadata VALUES (?, ?)", (key_name, secret))
        else:
            secret = row["value"]
        fingerprint = hmac.new(bytes.fromhex(secret),
            encode([PROFILE, record.payload, record.content_hash]).encode("utf-8"), hashlib.sha256).hexdigest()
    return replace(record, payload=safe, content_hash=PROFILE + ":" + fingerprint)


def redact_fields(values):
    """Clean semantic text fields; identity and source references stay untouched."""
    result = {}
    for key, value in values.items():
        clean_key = redact_text(key)
        if redact_text(key + "=" + value) != key + "=" + value:
            result[clean_key] = REDACTED
        else:
            result[clean_key] = redact_text(value)
    return result
