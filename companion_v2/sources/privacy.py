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
import json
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
_BEARER_BROAD = re.compile(
    r"""(?i)(?P<prefix>(?P<outer>(?:(?<![^\s:=,{\[(])["'])?)\bBearer\s+)"""
    r"""(?P<value>"(?:[^"\\\r\n]|\\.)*"|'(?:[^'\\\r\n]|\\.)*'|["'][^\s"'\\,}\])<>;]+|[^\s"'\\,}\])<>;]+)"""
)
_AUTH_BASIC_BROAD = re.compile(
    r"""(?i)(?P<prefix>(?:proxy[-_])?authorization["']?\s*[:=]\s*(?P<outer>["']?)Basic\s+)"""
    r"""(?P<value>"(?:[^"\\\r\n]|\\.)*"|'(?:[^'\\\r\n]|\\.)*'|["'][^\s"'\\,}\])<>;]+|[^\s"'\\,}\])<>;]+)"""
)
_QUOTE_CHAR_RE = re.compile(r"""["']""")
_WHITESPACE_RE = re.compile(r"\s")
_JSON_KEY_PREFIX_RE = re.compile(r'"\s*:\s*$')
_SINGLE_QUOTE_KEY_PREFIX_RE = re.compile(r"'\s*:\s*$")
_AUTH_SCHEME_VALUE_RE = re.compile(r"^\s*(Bearer|Basic)(?:\s+(.*))?$", re.I | re.S)
_JSON_DECODER = json.JSONDecoder()
_MAX_JSON_REDACT_DEPTH = 8
_MAX_EMBEDDED_JSON_ATTEMPTS = 8
_SENSITIVE_EXACT_KEYS = frozenset((
    "authorization", "proxy_authorization", "api_key", "apikey",
    "access_token", "refresh_token", "id_token", "auth_token",
    "csrf_token", "xsrf_token", "pt4_token", "qzonetoken", "token",
    "secret", "client_secret", "private_key", "privatekey",
    "access_key", "accesskey", "secret_key", "secretkey", "session_key",
    "password", "passwd", "pwd", "cookie", "cookies", "set_cookie", "setcookie",
    "g_tk", "gtk", "bkn", "skey", "p_skey", "pskey", "skey2",
    "pt_key", "clientkey", "superkey", "uin", "p_uin", "ptui_loginuin", "luin",
    "密码", "口令", "验证码", "令牌", "密钥", "秘钥",
))
_SENSITIVE_KEY_SUFFIXES = (
    "authorization", "_api_key", "apikey", "_private_key", "privatekey",
    "_access_key", "accesskey", "_secret_key", "secretkey", "_session_key",
    "_password", "password", "_passwd", "passwd", "_pwd", "_secret", "secret",
    "token", "_cookie", "_cookies", "setcookie",
    "密码", "口令", "验证码", "令牌", "密钥", "秘钥",
)
_URL = re.compile(r"((?:https?|ftp|socks5h?|socks4a?|postgres(?:ql)?|mysql|redis|mongodb(?:\+srv)?|amqps?)://[^:/\s]+:)([^@/\s]+)(@)", re.I)
_URL_QUERY_SECRET = re.compile(
    r"(?i)([?&](?:key|api[_-]?key|token|access[_-]?token|refresh[_-]?token|secret|auth|signature|sig)=)([^&\s\"'<>\\,}\])]+)"
)
_ASSIGN = re.compile(
    r"""(?P<prefix>["']?(?:(?:proxy[-_])?authorization|password|passwd|(?<![A-Za-z0-9])pwd|secret|api[-_]?key|apikey|access[_-]?token|refresh[_-]?token|client[_-]?secret|private[_-]?key|token|(?<![A-Za-z0-9])(?:set[-_])?cookies?|密码|口令|验证码|令牌|密钥|秘钥)["']?\s*(?:[:：=]|是|为)\s*)"""
    r"""(?P<value>"(?:[^"\\\r\n]|\\.)*"|'(?:[^'\\\r\n]|\\.)*'|\[REDACTED\]|[^\s,;，。；&"'{}\[\]\\)\r\n]+)""",
    re.I,
)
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


def _is_sensitive_json_key(key: object) -> bool:
    if not isinstance(key, str):
        return False
    normalized = key.strip().lower().replace("-", "_")
    if not normalized:
        return False
    return normalized in _SENSITIVE_EXACT_KEYS or normalized.endswith(_SENSITIVE_KEY_SUFFIXES)


def _redact_sensitive_json_value(value, placeholder: str):
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, str):
        match = _AUTH_SCHEME_VALUE_RE.match(value)
        if match:
            scheme = "Bearer" if match.group(1).lower() == "bearer" else "Basic"
            rest = (match.group(2) or "").strip()
            if not rest:
                return scheme
            return f"{scheme} {placeholder}"
        return placeholder
    return placeholder


def _advance_quote_scan(text: str, scan_pos: int, target: int) -> int:
    """Advance ``scan_pos`` past any balanced quotes before ``target``.

    Returns ``target`` when ``target`` is outside quotes, an index ``> target``
    right after the closing quote when ``target`` falls inside a quoted string,
    or ``-1`` when an unclosed quote extends to the end of ``text``.
    """
    length = len(text)
    pos = scan_pos
    while pos < target:
        match = _QUOTE_CHAR_RE.search(text, pos, target)
        if match is None:
            return target
        q_pos = match.start()
        quote = text[q_pos]
        if quote == "'" and q_pos > 0 and q_pos + 1 < length and text[q_pos - 1].isalnum() and text[q_pos + 1].isalnum():
            pos = q_pos + 1
            continue
        close_search = q_pos + 1
        while True:
            close_pos = text.find(quote, close_search)
            if close_pos < 0:
                return -1
            bs = close_pos - 1
            while bs >= close_search and text[bs] == "\\":
                bs -= 1
            if (close_pos - 1 - bs) % 2 == 0:
                pos = close_pos + 1
                break
            close_search = close_pos + 1
    return pos


def _redact_plain_secret_text(
    text: str,
    *,
    api_key: str = "",
    placeholder: str = "<hidden>",
    redact_urls: bool = False,
    preserve_quotes: bool = False,
) -> str:
    cleaned = text
    if api_key:
        cleaned = cleaned.replace(api_key, placeholder)
    cleaned = _PRIVATE.sub(lambda _: placeholder, cleaned)
    cleaned = _URL.sub(lambda m: m[1] + placeholder + m[3], cleaned)
    cleaned = _URL_QUERY_SECRET.sub(lambda m: m[1] + placeholder, cleaned)

    def _redact_bearer(match):
        outer = match["outer"]
        raw = match["value"]
        if outer and raw[:1] == outer:
            return match.group(0)
        if preserve_quotes and len(raw) >= 2 and raw[0] in ('"', "'") and raw[-1] == raw[0]:
            return f"{outer}Bearer {raw[0]}{placeholder}{raw[-1]}"
        return f"{outer}Bearer {placeholder}"

    def _redact_basic(match):
        outer = match["outer"]
        raw = match["value"]
        if outer and raw[:1] == outer:
            return match.group(0)
        if preserve_quotes and len(raw) >= 2 and raw[0] in ('"', "'") and raw[-1] == raw[0]:
            return match["prefix"] + raw[0] + placeholder + raw[-1]
        return match["prefix"] + placeholder

    cleaned = _BEARER_BROAD.sub(_redact_bearer, cleaned)
    cleaned = _AUTH_BASIC_BROAD.sub(_redact_basic, cleaned)
    cleaned = _TOKEN.sub(lambda _: placeholder, cleaned)
    cleaned = _SHORT_KEY_TOKEN.sub(lambda _: placeholder, cleaned)
    cleaned = _SERVICE_TOKEN.sub(lambda _: placeholder, cleaned)
    cleaned = _JWT.sub(lambda _: placeholder, cleaned)
    placeholder_lower = placeholder.strip().lower()
    skip_values = frozenset((
        "bearer",
        "basic",
        f"bearer {placeholder_lower}",
        f"basic {placeholder_lower}",
        f'bearer "{placeholder_lower}"',
        f"bearer '{placeholder_lower}'",
        f'basic "{placeholder_lower}"',
        f"basic '{placeholder_lower}'",
    ))

    def _redact_assign(match):
        raw = match["value"]
        if len(raw) >= 2 and raw[0] in ('"', "'") and raw[-1] == raw[0]:
            open_q, inner, close_q = raw[0], raw[1:-1], raw[-1]
        else:
            open_q, inner, close_q = "", raw, ""
        if inner.strip().lower() in skip_values:
            return match.group(0)
        if preserve_quotes:
            if open_q:
                return match["prefix"] + open_q + placeholder + close_q
            if _JSON_KEY_PREFIX_RE.search(match["prefix"]):
                return match["prefix"] + '"' + placeholder + '"'
            if _SINGLE_QUOTE_KEY_PREFIX_RE.search(match["prefix"]):
                return match["prefix"] + "'" + placeholder + "'"
        return match["prefix"] + placeholder

    cleaned = _ASSIGN.sub(_redact_assign, cleaned)
    if redact_urls:
        cleaned = _HTTP_URL.sub("[URL]", cleaned)
    return cleaned


def _redact_json_container(
    root,
    *,
    placeholder: str,
    leaf_redactor,
    api_key: str,
    json_depth: int,
    max_depth: int,
):
    def _transform_scalar(value):
        if isinstance(value, str):
            return _redact_string_in_json(
                value,
                placeholder=placeholder,
                leaf_redactor=leaf_redactor,
                api_key=api_key,
                json_depth=json_depth,
                max_depth=max_depth,
            )
        return value

    if isinstance(root, dict):
        result = {}
        stack = [(root, result)]
    elif isinstance(root, list):
        result = [None] * len(root)
        stack = [(root, result)]
    else:
        return _transform_scalar(root)

    while stack:
        src, dst = stack.pop()
        if isinstance(src, dict):
            for key, val in src.items():
                is_sensitive = _is_sensitive_json_key(key) or (
                    key == "value" and _is_sensitive_json_key(src.get("name"))
                )
                if isinstance(key, str):
                    out_key = leaf_redactor(key)
                    if api_key and api_key in out_key:
                        out_key = out_key.replace(api_key, placeholder)
                else:
                    out_key = key
                if is_sensitive:
                    dst[out_key] = _redact_sensitive_json_value(val, placeholder)
                elif isinstance(val, dict):
                    child = {}
                    dst[out_key] = child
                    stack.append((val, child))
                elif isinstance(val, list):
                    child = [None] * len(val)
                    dst[out_key] = child
                    stack.append((val, child))
                else:
                    dst[out_key] = _transform_scalar(val)
        else:
            for idx, item in enumerate(src):
                if isinstance(item, dict):
                    child = {}
                    dst[idx] = child
                    stack.append((item, child))
                elif isinstance(item, list):
                    child = [None] * len(item)
                    dst[idx] = child
                    stack.append((item, child))
                else:
                    dst[idx] = _transform_scalar(item)
    return result


def _try_redact_json_document(
    text: str,
    *,
    placeholder: str,
    leaf_redactor,
    api_key: str,
    json_depth: int,
    max_depth: int,
) -> str | None:
    stripped = text.strip()
    if len(stripped) < 2 or not (
        (stripped[0] == "{" and stripped[-1] == "}")
        or (stripped[0] == "[" and stripped[-1] == "]")
    ):
        return None
    try:
        parsed = json.loads(stripped)
    except (ValueError, TypeError, RecursionError):
        return None
    if not isinstance(parsed, (dict, list)):
        return None
    redacted = _redact_json_container(
        parsed,
        placeholder=placeholder,
        leaf_redactor=leaf_redactor,
        api_key=api_key,
        json_depth=json_depth,
        max_depth=max_depth,
    )
    return json.dumps(redacted, ensure_ascii=False)


def _redact_text_with_embedded_json(
    text: str,
    *,
    placeholder: str,
    leaf_redactor,
    api_key: str,
    json_depth: int,
    max_depth: int,
) -> str:
    if json_depth >= max_depth or "{" not in text:
        return leaf_redactor(text)
    parts: list[str] = []
    cursor = 0
    search_from = 0
    scan_pos = 0
    checked_token_end = 0
    attempts = 0
    found_json = False
    length = len(text)
    while search_from < length and attempts < _MAX_EMBEDDED_JSON_ATTEMPTS:
        brace = text.find("{", search_from)
        if brace < 0:
            break
        next_scan = _advance_quote_scan(text, scan_pos, brace)
        if next_scan < 0:
            break
        if next_scan > brace:
            scan_pos = next_scan
            search_from = next_scan
            continue
        scan_pos = brace + 1
        if brace >= checked_token_end:
            tok_start = brace
            while tok_start > checked_token_end and not text[tok_start - 1].isspace():
                tok_start -= 1
            ws_match = _WHITESPACE_RE.search(text, brace + 1)
            tok_end = ws_match.start() if ws_match is not None else length
            checked_token_end = tok_end
            if text[tok_start:min(brace, tok_start + 8)].lower().startswith(("http://", "https://")):
                search_from = tok_end
                continue
        attempts += 1
        try:
            parsed, end = _JSON_DECODER.raw_decode(text, brace)
        except RecursionError:
            break
        except ValueError:
            search_from = brace + 1
            continue
        if not isinstance(parsed, dict):
            search_from = brace + 1
            continue
        found_json = True
        if brace > cursor:
            parts.append(leaf_redactor(text[cursor:brace]))
        redacted = _redact_json_container(
            parsed,
            placeholder=placeholder,
            leaf_redactor=leaf_redactor,
            api_key=api_key,
            json_depth=json_depth + 1,
            max_depth=max_depth,
        )
        parts.append(json.dumps(redacted, ensure_ascii=False))
        cursor = end
        search_from = end
        scan_pos = end
    if not found_json:
        return leaf_redactor(text)
    if cursor < length:
        parts.append(leaf_redactor(text[cursor:]))
    return "".join(parts)


def _redact_string_in_json(
    text: str,
    *,
    placeholder: str,
    leaf_redactor,
    api_key: str,
    json_depth: int,
    max_depth: int,
) -> str:
    if json_depth < max_depth:
        nested = _try_redact_json_document(
            text,
            placeholder=placeholder,
            leaf_redactor=leaf_redactor,
            api_key=api_key,
            json_depth=json_depth + 1,
            max_depth=max_depth,
        )
        if nested is not None:
            return nested
    return _redact_text_with_embedded_json(
        text,
        placeholder=placeholder,
        leaf_redactor=leaf_redactor,
        api_key=api_key,
        json_depth=json_depth,
        max_depth=max_depth,
    )


def redact_structured_secret_text(
    text: str,
    *,
    placeholder: str,
    leaf_redactor,
    api_key: str = "",
    max_depth: int = _MAX_JSON_REDACT_DEPTH,
) -> str:
    """Redact JSON documents (including bounded nested JSON strings) and plain text."""
    redacted = _try_redact_json_document(
        text,
        placeholder=placeholder,
        leaf_redactor=leaf_redactor,
        api_key=api_key,
        json_depth=0,
        max_depth=max_depth,
    )
    if redacted is not None:
        return redacted
    return _redact_text_with_embedded_json(
        text,
        placeholder=placeholder,
        leaf_redactor=leaf_redactor,
        api_key=api_key,
        json_depth=0,
        max_depth=max_depth,
    )


def redact_secret_text(value, *, api_key: str = "", placeholder: str = "<hidden>",
                       redact_urls: bool = False, preserve_quotes: bool = False) -> str:
    """Single-source credential/API-key redactor for logs, client errors, and web payloads.

    Covers Google Gemini keys (``AIza...``), URL query keys (``?key=...`` / ``&api_key=...``),
    Bearer/Basic auth, OpenAI/GitHub/AWS/Slack keys, JWTs, private keys, key=value pairs,
    and arbitrarily nested JSON payloads (bounded depth) while preserving valid JSON.
    """
    raw = str(value or "")

    def _leaf(segment: str) -> str:
        return _redact_plain_secret_text(
            segment,
            api_key=api_key,
            placeholder=placeholder,
            redact_urls=redact_urls,
            preserve_quotes=preserve_quotes,
        )

    cleaned = redact_structured_secret_text(
        raw,
        placeholder=placeholder,
        leaf_redactor=_leaf,
        api_key=api_key,
    )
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
