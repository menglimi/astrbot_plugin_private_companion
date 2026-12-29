"""Versioned credential redaction and unified public-channel privacy boundaries.

Offsets refer to the stored, redacted text. A keyed input fingerprint preserves
replay conflicts even when different credentials produce the same visible text.
This module also hosts the single-source secret redactor and the code-enforced
``PrivacyBoundaryEnforcer`` / ``public_text_guard`` used across group and QZone
egress paths.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
import hashlib
import hmac
import re
import secrets

from companion_v2.execution.models import encode
from companion_v2.foundation.refs import ScopeKind


PROFILE = "redacted-text.v1"
REDACTED = "[REDACTED]"
_TOKEN = re.compile(
    r"(?<![A-Za-z0-9_])(?:abk_[A-Za-z0-9]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|"
    r"github_pat_[A-Za-z0-9_]{30,}|(?:sk|pk|rk|ak)[-_][A-Za-z0-9._-]{16,}|"
    r"AIza[0-9A-Za-z_-]{20,})(?![A-Za-z0-9_-])"
)
_SERVICE_TOKEN = re.compile(
    r"(?<![A-Za-z0-9_])(?:xox[baprs]-[A-Za-z0-9-]{10,}|mfa\.[A-Za-z0-9_-]{20,}|"
    r"[0-9]{6,}:[A-Za-z0-9_-]{25,}|(?:AKIA|ASIA)[A-Z0-9]{16})(?![A-Za-z0-9_-])"
)
_SHORT_KEY_TOKEN = re.compile(
    r"(?<![A-Za-z0-9])(?:(?:sk|pk|rk|ak)[_-][A-Za-z0-9._-]{6,}|"
    r"(?:gh[pousr]_|github_pat_|abk_)[A-Za-z0-9_-]{6,}|"
    r"AIza[0-9A-Za-z_-]{16,})"
)
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
_PRIVATE = re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----.*?-----END (?:[A-Z0-9]+ )*PRIVATE KEY-----", re.I | re.S)
_BEARER = re.compile(r"\bBearer[ \t]+[A-Za-z0-9._~+/=-]{8,}", re.I)
_BEARER_BROAD = re.compile(r"(?i)\bBearer\s+\S+")
_AUTH_BASIC = re.compile(r"(?i)\b((?:proxy-)?authorization[ \t]*[:=][ \t]*)basic[ \t]+[A-Za-z0-9._~+/=-]{4,}")
_URL = re.compile(r"((?:https?|ftp|socks5h?|socks4a?|postgres(?:ql)?|mysql|redis|mongodb(?:\+srv)?|amqps?)://[^:/\s]+:)([^@/\s]+)(@)", re.I)
_URL_QUERY_SECRET = re.compile(
    r"(?i)([?&](?:key|api[_-]?key|token|access[_-]?token|refresh[_-]?token|secret|auth|signature|sig)=)([^&\s\"'<>]+)"
)
_SECRET_NAMES = (
    r"password|passwd|secret|api[_-]?key|access[_-]?token|refresh[_-]?token|authorization|"
    r"client[_-]?secret|private[_-]?key|token|密码|口令|验证码|令牌|密钥|秘钥"
)
SECRET_FIELD_SUFFIX = re.compile(r"(?:" + _SECRET_NAMES + r")$", re.I)
_ASSIGN = re.compile(
    rf"""(?P<prefix>["']?(?:{_SECRET_NAMES})["']?\s*(?:[:：=]|是|为)\s*)"""
    r"""(?P<value>"(?:[^"\\\r\n]|\\.)*"|'(?:[^'\\\r\n]|\\.)*'|\[REDACTED\]|[^\s,;，。；&"'{}\[\]\r\n]+)""", re.I)
_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_CREDENTIAL_VALUE_RE = re.compile(r"^[A-Za-z0-9._~+/!@#$%^&*=-]{4,}$")
_PLAIN_NUMBER_RE = re.compile(r"^[+-]?\d+(?:\.\d+)?$")
_ASSIGN_STRICT = re.compile(
    r"""(?P<prefix>(?:[\"'](?:password|passwd|secret|api[_-]?key|access[_-]?token|refresh[_-]?token|authorization|client[_-]?secret|private[_-]?key)[\"']|(?<![A-Za-z0-9_])(?:password|passwd|secret|api[_-]?key|access[_-]?token|refresh[_-]?token|authorization|client[_-]?secret|private[_-]?key)(?![A-Za-z0-9_]))\s*[:：=]\s*)"""
    r"""(?P<value>\"(?:[^\"\\\r\n]|\\.)*\"|'(?:[^'\\\r\n]|\\.)*'|\[REDACTED\]|[^\s,;，。；&\"'{}\[\]\r\n]+)""",
    re.I,
)
_ASSIGN_TOKEN_KV = re.compile(
    r"""(?P<prefix>(?:[\"']token[\"']|(?<![A-Za-z0-9_])token(?![A-Za-z0-9_]))\s*[:：=]\s*)"""
    r"""(?P<value>\"(?:[^\"\\\r\n]|\\.)*\"|'(?:[^'\\\r\n]|\\.)*'|\[REDACTED\]|[^\s,;，。；&\"'{}\[\]\r\n]+)""",
    re.I,
)
_ASSIGN_NATURAL = re.compile(
    r"""(?P<prefix>(?:[\"']?(?:password|passwd|secret|api[_-]?key|access[_-]?token|refresh[_-]?token|authorization|client[_-]?secret|private[_-]?key|密码|口令|验证码|令牌|密钥|秘钥)[\"']?)\s*(?:[:：=]|是|为)\s*)"""
    r"""(?P<value>\"(?:[^\"\\\r\n]|\\.)*\"|'(?:[^'\\\r\n]|\\.)*'|\[REDACTED\]|[A-Za-z0-9._~+/!@#$%^&*=-]+)""",
    re.I,
)
_ASSIGN_TOKEN_NATURAL = re.compile(
    r"""(?P<prefix>(?<![A-Za-z0-9_])token(?![A-Za-z0-9_])\s*(?:是|为)\s*)"""
    r"""(?P<value>\"(?:[^\"\\\r\n]|\\.)*\"|'(?:[^'\\\r\n]|\\.)*'|\[REDACTED\]|[A-Za-z0-9._~+/=-]{12,})""",
    re.I,
)
_PHONE_CN = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_ID_CARD = re.compile(r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)")
_HTTP_URL = re.compile(r"https?://\S+", re.I)

# Programmatic egress guard focuses strictly on genuine internal protocol /
# system-architecture / tier-leakage markers rather than blocking everyday nouns
# like "模型" (figure/model), "后台" (backstage), "内部" (interior), "插件",
# "主人" (pet owner), or "老大". Credentials/PII and configured private nicknames
# remain enforced separately via redact_public_text() and extra_blocked_terms.
DEFAULT_PUBLIC_LEAK_PATTERNS = (
    "私聊", "主要用户", "朋友用户", "次要用户",
    "系统提示词", "系统提示", "记忆注入",
    "<pc_meta", "</pc_meta>", "<pc_tts", "<pc_instr",
    "companion_v2", "companion_reply_presentation",
)

_PRIVATE_ROLE_STATE_FIELDS = frozenset(("cycle", "health"))
_PRIVATE_ROLE_STATE_TOP_KEYS = frozenset(("cycle_timeline", "cycle_feeling", "cycle_clock", "cycle_sources"))
_PRIVATE_CONDITION_KINDS = frozenset(("cycle", "health"))


def _strip_credential_quotes(raw):
    if len(raw) >= 2 and raw[0] in ('"', "'") and raw[-1] == raw[0]:
        return raw[1:-1]
    return raw


def _looks_like_credential_value(raw):
    if raw == REDACTED:
        return True
    inner = _strip_credential_quotes(raw).strip()
    return bool(inner and not _CJK_RE.search(inner) and _CREDENTIAL_VALUE_RE.fullmatch(inner))


def _looks_like_token_kv_value(raw):
    if raw == REDACTED:
        return True
    inner = _strip_credential_quotes(raw).strip()
    if len(inner) < 8 or _CJK_RE.search(inner) or _PLAIN_NUMBER_RE.fullmatch(inner):
        return False
    return bool(_CREDENTIAL_VALUE_RE.fullmatch(inner) and any(ch.isalpha() for ch in inner))


def _looks_like_high_entropy_token_value(raw):
    if raw == REDACTED:
        return True
    inner = _strip_credential_quotes(raw).strip()
    return bool(
        len(inner) >= 12 and not _CJK_RE.search(inner)
        and _CREDENTIAL_VALUE_RE.fullmatch(inner)
        and any(ch.isdigit() for ch in inner) and any(ch.isalpha() for ch in inner)
    )


def _format_redacted_assignment(match, placeholder=REDACTED):
    raw = match["value"]
    if raw[:1] in ('"', "'") and raw[-1:] == raw[:1]:
        replacement = raw[0] + placeholder + raw[-1]
    elif match["prefix"].startswith('"') and ":" in match["prefix"]:
        replacement = '"' + placeholder + '"'
    else:
        replacement = placeholder
    return match["prefix"] + replacement


def redact_text(value):
    if not isinstance(value, str):
        raise ValueError("source text must be a string")
    value = _PRIVATE.sub(REDACTED, value)
    value = _TOKEN.sub(REDACTED, value)
    value = _SERVICE_TOKEN.sub(REDACTED, value)
    value = _JWT.sub(REDACTED, value)
    value = _BEARER.sub("Bearer " + REDACTED, value)
    value = _AUTH_BASIC.sub(lambda m: m[1] + REDACTED, value)
    value = _URL.sub(lambda m: m[1] + REDACTED + m[3], value)
    value = _URL_QUERY_SECRET.sub(lambda m: m[1] + REDACTED, value)
    value = _ASSIGN_STRICT.sub(_format_redacted_assignment, value)

    def redact_if_credential(match):
        return (_format_redacted_assignment(match) if _looks_like_credential_value(match["value"])
                else match.group(0))

    def redact_if_token_kv(match):
        return (_format_redacted_assignment(match) if _looks_like_token_kv_value(match["value"])
                else match.group(0))

    def redact_if_high_entropy_token(match):
        return (_format_redacted_assignment(match) if _looks_like_high_entropy_token_value(match["value"])
                else match.group(0))

    value = _ASSIGN_TOKEN_KV.sub(redact_if_token_kv, value)
    value = _ASSIGN_NATURAL.sub(redact_if_credential, value)
    return _ASSIGN_TOKEN_NATURAL.sub(redact_if_high_entropy_token, value)


def redact_secret_text(value, *, api_key: str = "", placeholder: str = "<hidden>",
                       redact_urls: bool = False) -> str:
    """Single-source credential/API-key redactor for logs, client errors, and web payloads.

    Covers Google Gemini keys (``AIza...``), URL query keys (``?key=...`` / ``&api_key=...``),
    Bearer tokens, OpenAI/GitHub/AWS/Slack keys, JWTs, private keys, and key=value pairs.
    """
    cleaned = str(value or "")
    if api_key:
        cleaned = cleaned.replace(api_key, placeholder)
    cleaned = _PRIVATE.sub(placeholder, cleaned)
    cleaned = _URL.sub(lambda m: m[1] + placeholder + m[3], cleaned)
    cleaned = _URL_QUERY_SECRET.sub(lambda m: m[1] + placeholder, cleaned)
    cleaned = _AUTH_BASIC.sub(lambda m: m[1] + placeholder, cleaned)
    cleaned = _BEARER_BROAD.sub(f"Bearer {placeholder}", cleaned)
    cleaned = _TOKEN.sub(placeholder, cleaned)
    cleaned = _SHORT_KEY_TOKEN.sub(placeholder, cleaned)
    cleaned = _SERVICE_TOKEN.sub(placeholder, cleaned)
    cleaned = _JWT.sub(placeholder, cleaned)
    def _redact_assign(match):
        if match["value"].strip().lower() == "bearer":
            return match.group(0)
        return _format_redacted_assignment(match, placeholder)

    cleaned = _ASSIGN.sub(_redact_assign, cleaned)
    if redact_urls:
        cleaned = _HTTP_URL.sub("[URL]", cleaned)
    return " ".join(cleaned.replace("\r", " ").replace("\n", " ").split())


def redact_public_text(value: object) -> str:
    """Redact credentials plus personal contact/ID patterns for public channels."""
    text = redact_text(str(value or ""))
    text = _PHONE_CN.sub(REDACTED, text)
    text = _EMAIL.sub(REDACTED, text)
    text = _ID_CARD.sub(REDACTED, text)
    return text


@dataclass(frozen=True)
class PublicTextVerdict:
    blocked: bool
    reason: str = ""
    matched: tuple[str, ...] = ()


def public_text_guard(
    text: object,
    *,
    extra_blocked_terms: Iterable[str] = (),
    leak_patterns: Iterable[str] = DEFAULT_PUBLIC_LEAK_PATTERNS,
    allow_empty: bool = False,
) -> PublicTextVerdict:
    """Programmatic default-deny egress guard for QZone posts, comments, and public output."""
    raw = str(text or "")
    if not raw.strip():
        if allow_empty:
            return PublicTextVerdict(blocked=False)
        return PublicTextVerdict(blocked=True, reason="empty_text")
    matched: list[str] = []
    for pattern in leak_patterns:
        pat = str(pattern or "").strip()
        if not pat:
            continue
        try:
            if re.search(pat, raw, flags=re.IGNORECASE):
                matched.append(pat)
        except re.error:
            if pat.casefold() in raw.casefold():
                matched.append(pat)
    lowered = raw.casefold()
    for term in extra_blocked_terms:
        clean_term = " ".join(str(term or "").split()).strip()
        if len(clean_term) < 2:
            continue
        if clean_term.casefold() in lowered:
            matched.append("private_nickname")
            break
    if redact_public_text(raw) != raw:
        matched.append("sensitive_credential_or_contact")
    if matched:
        return PublicTextVerdict(blocked=True, reason="public_privacy_leak", matched=tuple(dict.fromkeys(matched)))
    return PublicTextVerdict(blocked=False)


class PrivacyBoundaryEnforcer:
    """Unified scope-aware privacy boundary helpers for group and public channels."""

    @staticmethod
    def strip_private_role_state(projected: Mapping, *, scope_kind) -> dict:
        """Remove cycle and private health dimensions when projecting into a public group."""
        result = dict(projected)
        if scope_kind is not ScopeKind.GROUP:
            return result
        for key in _PRIVATE_ROLE_STATE_TOP_KEYS:
            result.pop(key, None)
        raw_values = result.get("values")
        if isinstance(raw_values, Mapping):
            values = dict(raw_values)
            for field in _PRIVATE_ROLE_STATE_FIELDS:
                values.pop(field, None)
            conditions = values.get("conditions")
            if isinstance(conditions, list):
                values["conditions"] = [
                    item for item in conditions
                    if not (isinstance(item, Mapping) and item.get("kind") in _PRIVATE_CONDITION_KINDS)
                ]
            result["values"] = values
        return result

    @staticmethod
    def check_public_text(
        text: object,
        *,
        extra_blocked_terms: Iterable[str] = (),
        allow_empty: bool = False,
    ) -> PublicTextVerdict:
        return public_text_guard(text, extra_blocked_terms=extra_blocked_terms, allow_empty=allow_empty)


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
