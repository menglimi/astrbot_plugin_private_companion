"""One-attempt text transport for the verified AstrBot OpenAI-compatible class.

No host import or registration occurs here. This adapter bypasses text_chat's
outer ten-attempt loop and disables the SDK retry layer on a private client view.
The V2 gateway alone owns tool execution, fallback and durable accounting.
"""

from collections import OrderedDict
from collections.abc import Mapping
from copy import copy, deepcopy
from dataclasses import replace
from inspect import isawaitable, signature
from logging import DEBUG, getLogger
import json
import math
import re
import threading
from time import monotonic
from types import SimpleNamespace
from urllib.parse import urlsplit
from uuid import uuid4

from companion_v2.adapters.astrbot.anthropic_compat import anthropic_parameters, is_anthropic_provider
from companion_v2.decision.client import coerce_positive_timeout
from companion_v2.execution.models import TaskError, digest, encode
from companion_v2.model_gateway.cache_diagnostics import signature_for_payload
from companion_v2.model_gateway.failures import ModelFailure
from companion_v2.model_gateway.models import Amount, CapturedModelOutput, LocalProvider, ProviderResponse
from companion_v2.model_gateway.pricing import UsageTariff
from companion_v2.model_gateway.response_diagnostics import (
    ResponseDiagnostics, ResponseTextSummary, classify_wire_shape,
)

from .model_wire import (
    build_wire, decode_response, decode_text_response, estimate_wire_tokens,
    salvage_clean_plain_text,
)
from .native import check_version, native_id
from .memory_output import capture, explicit_refusal, response_format, responses_text_format
from .streaming import NativeStreamAccumulator, StreamTranscript
from .response_diagnostics import observe_completion
from .provider_transport import (build_provider_timeout, definitely_not_sent,
                                 extract_error_status_code, rejected_before_generation)


# Reasoning models count hidden thinking tokens against the same completion budget.
# A tiny probe cap (previously 8) can return only reasoning and no visible text.
PROBE_OUTPUT_TOKENS = 256


RESERVED_EXTRA = frozenset({"model", "messages", "tools", "functions", "function_call", "tool_choice",
    "stream", "stream_options", "max_tokens", "max_completion_tokens", "max_output_tokens", "n",
    "response_format", "extra_body"})
STRUCTURED_TOOL = "emit_json"
logger = getLogger(__name__)
_MEDIA_KEYS = frozenset(("url", "image_url", "data", "data_base64", "video_data", "input_audio"))
_SECRET_KEYS = frozenset(("api_key", "access_token", "authorization", "password", "secret", "token"))
_PROMPT_CACHE_KEY_UNSUPPORTED_TTL_SECONDS = 1800.0
_PROMPT_CACHE_KEY_MAX_ENTRIES = 128
_PROMPT_CACHE_KEY_LOCK = threading.Lock()
_PROMPT_CACHE_KEY_UNSUPPORTED: OrderedDict[tuple[str, str], float] = OrderedDict()


def _prompt_cache_key_negatively_cached(provider_id: str, model: str) -> bool:
    key = (provider_id, model)
    now = monotonic()
    with _PROMPT_CACHE_KEY_LOCK:
        expires = _PROMPT_CACHE_KEY_UNSUPPORTED.get(key)
        if expires is None:
            return False
        if now >= expires:
            _PROMPT_CACHE_KEY_UNSUPPORTED.pop(key, None)
            return False
        _PROMPT_CACHE_KEY_UNSUPPORTED.move_to_end(key)
        return True


def _mark_prompt_cache_key_unsupported(provider_id: str, model: str) -> None:
    key = (provider_id, model)
    expires = monotonic() + _PROMPT_CACHE_KEY_UNSUPPORTED_TTL_SECONDS
    with _PROMPT_CACHE_KEY_LOCK:
        _PROMPT_CACHE_KEY_UNSUPPORTED[key] = expires
        _PROMPT_CACHE_KEY_UNSUPPORTED.move_to_end(key)
        while len(_PROMPT_CACHE_KEY_UNSUPPORTED) > _PROMPT_CACHE_KEY_MAX_ENTRIES:
            _PROMPT_CACHE_KEY_UNSUPPORTED.popitem(last=False)


def _role_sticky_key_candidates(original) -> tuple[str, ...]:
    """Return ordered role identifier keys for foreground sticky cache-key lookup."""
    role_binding = getattr(original, "role_binding", None)
    role_ref = getattr(role_binding, "role", None)
    candidates: list[str] = []
    for raw in (
        getattr(role_ref, "subject_id", None),
        getattr(role_ref, "role_id", None),
        getattr(role_ref, "key", None),
    ):
        if isinstance(raw, str) and raw.strip() and raw.strip() not in candidates:
            candidates.append(raw.strip())
    return tuple(candidates)


def _background_prompt_cache_key(
    envelope,
    *,
    allow_fg_key: bool = True,
    provider_id: str = "",
) -> str | None:
    """Build a deterministic role-level ``prompt_cache_key`` for background tasks.

    Reuses the active foreground sticky ``prefix_cache_key`` whenever verified
    on the exact same provider (across ALL background task families: ``proactive_prose``,
    ``role_state``, ``calendar_planning``, ``role_expression_learning``, ``journal_*``,
    ``proactive_plan``, ``proactive_contact``) so cold background tasks share the
    warm foreground KV-Cache replica instead of landing on cold nodes. Cross-provider
    calls fall back cleanly to the provider-local ``pc-bg:<role_digest>`` key.
    """
    original = getattr(envelope, "original", None)
    if original is None or getattr(original, "output_format", "conversation") == "conversation":
        return None
    if allow_fg_key:
        fg_key = str(getattr(original, "prefix_cache_key", "") or "").strip()
        if fg_key:
            return fg_key
        if provider_id:
            from companion_v2.role_work.background_prefix import lookup_foreground_sticky_cache_key
            for cand in _role_sticky_key_candidates(original):
                sticky = lookup_foreground_sticky_cache_key(cand, provider_id)
                if sticky is not None and sticky[0]:
                    return sticky[0]
    role_binding = getattr(original, "role_binding", None)
    role_ref = getattr(role_binding, "role", None)
    role_key = getattr(role_ref, "key", None) or getattr(role_ref, "role_id", None)
    if not isinstance(role_key, str) or not role_key.strip():
        subject_id = getattr(role_ref, "subject_id", None)
        if isinstance(subject_id, str) and subject_id.strip():
            inst_id = str(getattr(role_ref, "installation_id", "") or "").strip()
            kind_raw = getattr(role_ref, "kind", None)
            kind_val = str(getattr(kind_raw, "value", kind_raw) or "").strip()
            role_key = f"{inst_id}:{kind_val}:{subject_id.strip()}"
    if not isinstance(role_key, str) or not role_key.strip():
        return None
    return "pc-bg:" + digest(["bg_prompt_cache_v1", role_key.strip()])[:24]


def _tool_choice_none_unsupported(error: BaseException) -> bool:
    status = extract_error_status_code(error)
    if status not in (400, 422) and not isinstance(error, TypeError):
        return False
    text = f"{type(error).__name__}: {error}".casefold()
    if "prompt_cache_key" in text:
        return False
    return any(
        marker in text
        for marker in ("tool_choice", "tools", "function", "none is not")
    )


_OFFICIAL_OPENAI_CACHE_HOSTS = frozenset({"api.openai.com"})


def _mapping_has_prompt_cache_key(mapping) -> bool:
    """True when ``mapping`` or a nested ``extra_body`` mapping contains ``prompt_cache_key``."""
    cursor = mapping
    for _ in range(8):
        if not isinstance(cursor, Mapping):
            break
        if "prompt_cache_key" in cursor:
            return True
        cursor = cursor.get("extra_body")
    return False


def _provider_has_custom_prompt_cache_key(provider_config, native=None) -> bool:
    """True when the user explicitly configured ``prompt_cache_key`` in ``custom_extra_body`` or ``extra_body``."""
    for source in (provider_config, getattr(native, "provider_config", None)):
        if not isinstance(source, Mapping):
            continue
        if _mapping_has_prompt_cache_key(source.get("custom_extra_body")):
            return True
        if _mapping_has_prompt_cache_key(source.get("extra_body")):
            return True
    return False


def _provider_allows_prompt_cache_key(
    provider_config,
    native=None,
    *,
    has_explicit_fg_key: bool = False,
) -> bool:
    """Honor AstrBot's ``enable_prompt_cache_key``, Azure ``api_version``, and host rules.

    - Explicit ``enable_prompt_cache_key="off"`` / ``False`` always disables injection.
    - Explicit ``enable_prompt_cache_key="on"`` / ``True`` always enables injection.
    - Azure providers (``api_version`` configured) never receive ``prompt_cache_key``.
    - In ``auto`` / unset mode, allow official OpenAI hosts (empty or ``api.openai.com``)
      or an explicit foreground-captured ``prefix_cache_key`` already verified on this provider.
    """
    cfg = provider_config if isinstance(provider_config, Mapping) else {}
    explicit = cfg.get("enable_prompt_cache_key")
    if explicit is not None and explicit != "":
        if isinstance(explicit, str):
            norm = explicit.strip().lower()
            if norm != "auto":
                return norm in {"1", "true", "yes", "on"}
        else:
            return bool(explicit)
    if cfg.get("api_version"):
        return False
    if has_explicit_fg_key:
        return True
    api_base = str(cfg.get("api_base") or "").strip()
    if not api_base and native is not None:
        client_base = getattr(getattr(native, "client", None), "base_url", None)
        api_base = str(client_base).strip() if client_base is not None else ""
    if not api_base:
        return True
    try:
        parsed = urlsplit(api_base)
    except ValueError:
        return False
    return parsed.scheme in {"https", "http"} and (
        (parsed.hostname or "").lower() in _OFFICIAL_OPENAI_CACHE_HOSTS
    )


def _prompt_cache_key_unsupported(error: BaseException) -> bool:
    status = extract_error_status_code(error)
    text = f"{type(error).__name__}: {error}".casefold()
    return "prompt_cache_key" in text and (status in (400, 422) or isinstance(error, TypeError))


def _developer_content(value):
    """Keep text in DEBUG traces while replacing large binary media payloads."""
    if isinstance(value, (list, tuple)):
        return [_developer_content(item) for item in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for key, item in value.items():
        key_name = key.casefold() if isinstance(key, str) else ""
        if key_name in _SECRET_KEYS or key_name.endswith(("_api_key", "_access_token", "_secret", "_password")):
            result[key] = "<secret omitted>"
        elif key in _MEDIA_KEYS and isinstance(item, str) and len(item) > 256:
            result[key] = f"<binary omitted chars={len(item)}>"
        else:
            result[key] = _developer_content(item)
    return result


def _developer_payload(payload):
    """Render the actual provider request without flooding logs with base64 media."""
    if not isinstance(payload, dict):
        return payload
    return _developer_content(payload)


def _developer_messages_summary(messages):
    """Compact metadata summary for intermediate DEBUG traces (avoids duplicate full-prompt dumps)."""
    if not isinstance(messages, (list, tuple)):
        return {"count": 0, "chars": 0, "roles": []}
    chars = 0
    roles = []
    for item in messages:
        if isinstance(item, dict):
            role = item.get("role")
            if isinstance(role, str):
                roles.append(role)
            content = item.get("content")
            if isinstance(content, str):
                chars += len(content)
            elif isinstance(content, (list, tuple)):
                for part in content:
                    if isinstance(part, dict):
                        text = part.get("text")
                        if isinstance(text, str):
                            chars += len(text)
            elif isinstance(item.get("text"), str):
                chars += len(item["text"])
    return {"count": len(messages), "chars": chars, "roles": roles}


def _gemini_audio_part(item):
    """把 OpenAI 形状的音频条目换成 AstrBot 的 Gemini 转换认得的那一种。

    AstrBot 的 payload 循环对 user 消息里非 ``text`` / ``image_url`` 的条目一律当作
    音频，直接读 ``item["audio_url"]["url"]``；把 ``input_audio`` 递过去就是一个
    KeyError，整轮调用失败。Gemini 的音频只接受 data URL，所以这里就地产出那种形状。
    """

    if not isinstance(item, dict) or item.get("type") != "input_audio":
        return item
    audio = item.get("input_audio")
    if not isinstance(audio, dict):
        return item
    data = audio.get("data")
    if not isinstance(data, str) or not data:
        return item
    # 宿主从 URL 的 mime 段读格式，任何分隔符都会把解析切错。
    fmt = "".join(char for char in str(audio.get("format") or "wav").lower() if char.isalnum()) or "wav"
    return {"type": "audio_url", "audio_url": {"url": "data:audio/" + fmt + ";base64," + data}}


def _gemini_content(content):
    if not isinstance(content, list):
        return content
    converted, changed = [], False
    for item in content:
        part = _gemini_audio_part(item)
        changed = changed or part is not item
        converted.append(part)
    return converted if changed else content


def _anthropic_tools(wire):
    return tuple({**tool, "parameters": anthropic_parameters(
        tool["parameters"], index=index, name=tool["name"], action=wire.aliases.get(tool["name"]))}
        for index, tool in enumerate(wire.tools))


async def _anthropic_payload(native, messages, model, max_tokens, *, replay_origin=False):
    contexts = deepcopy(messages)
    # build_wire supplies one text system prompt. Only legacy multi-prompt
    # inputs need folding before older hosts discard all but the last one.
    prompts = [m["content"] for m in contexts if m["role"] == "system"]
    prepare = getattr(native, "_prepare_payload", None)
    if callable(prepare):
        if len(prompts) > 1:
            contexts = [m for m in contexts if m["role"] != "system"]
            contexts.insert(0, {"role": "system", "content": "\n\n".join(prompts)})
        kwargs = {"replay_origin": native.get_replay_origin(model=model)} if replay_origin else {}
        result = prepare(contexts, **kwargs)
        system, contexts = await result if isawaitable(result) else result
        if any(m["role"] == "system" for m in contexts):
            raise ValueError("Anthropic conversion left system in messages")
    else:
        system = "\n\n".join(prompts)
        contexts = [m for m in contexts if m["role"] != "system"]
        if any(m["role"] not in ("user", "assistant") or m.get("tool_calls")
               or not isinstance(m.get("content"), str) for m in contexts):
            raise ValueError("Anthropic rich messages require native conversion")
    payload = {"model": model, "messages": contexts, "max_tokens": max_tokens}
    if system:
        payload["system"] = [{"type": "text", "text": system}] if isinstance(system, str) else system
    return payload


def _gemini_messages(messages):
    """AstrBot 的 Gemini 转换用 ``message["name"]`` 回填 function_response。

    OpenAI 的工具结果只带 ``tool_call_id``，所以这里按同一次对话里的
    tool_calls 把函数名补回去；音频条目同时换成宿主认得的形状。没有可补的内容时
    原样返回。
    """
    names = {}
    for message in messages:
        for call in message.get("tool_calls") or ():
            function = call.get("function") or {}
            if isinstance(call.get("id"), str) and isinstance(function.get("name"), str):
                names[call["id"]] = function["name"]
    enriched, changed = [], False
    for message in messages:
        current = message
        if message.get("role") == "tool" and message.get("tool_call_id") in names:
            current = {**current, "name": names[message["tool_call_id"]]}
        content = _gemini_content(current.get("content"))
        if content is not current.get("content"):
            current = {**current, "content": content}
        changed = changed or current is not message
        enriched.append(current)
    return enriched if changed else messages


def _chat_image_urls(messages):
    """Collect image URLs from OpenAI-shaped chat messages before host conversion."""
    urls = []
    for message in messages:
        if not isinstance(message, dict):
            continue
        content = message.get("content")
        for part in content if isinstance(content, list) else ():
            if not isinstance(part, dict) or part.get("type") not in ("image_url", "input_image"):
                continue
            image = part.get("image_url")
            url = image.get("url") if isinstance(image, dict) else image
            if isinstance(url, str) and url:
                urls.append(url)
    return tuple(urls)


def _responses_image_urls(items):
    """Collect image URLs from a prepared Responses ``input`` array."""
    urls = []
    for item in items if isinstance(items, list) else ():
        if not isinstance(item, dict):
            continue
        content = item.get("content")
        for part in content if isinstance(content, list) else ():
            if isinstance(part, dict) and part.get("type") == "input_image":
                url = part.get("image_url")
                if isinstance(url, str) and url:
                    urls.append(url)
    return tuple(urls)


def _unsupported_media(messages):
    """Return the media kinds the Responses converter would drop or degrade."""
    found = set()
    for message in messages:
        if not isinstance(message, dict):
            continue
        content = message.get("content")
        for part in content if isinstance(content, list) else ():
            if not isinstance(part, dict):
                continue
            if part.get("type") in ("input_audio", "audio_url"):
                found.add("audio")
            elif part.get("type") == "video_data":
                found.add("video")
    return tuple(sorted(found))


def _is_empty_model_output_error(error) -> bool:
    """Return True when *error* is an AstrBot/SDK ``EmptyModelOutputError``."""
    return "EmptyModelOutputError" in {item.__name__ for item in type(error).__mro__}


def _responses_failure(error):
    """Classify the host Responses parser's fixed exceptions without importing AstrBot.

    ``ProviderOpenAIResponses._parse_response`` raises ``EmptyModelOutputError``
    for unusable output and ``RuntimeError`` for a provider-reported failure or a
    content-filter rejection. These are response-stage failures, never transport
    failures; a content filter is a refusal with its own fallback semantics.
    """
    if _is_empty_model_output_error(error):
        return ModelFailure.NATIVE_PARSE
    if type(error).__name__ == "RuntimeError":
        message = str(error)
        if message.startswith("Responses API output was rejected by the provider content filter"):
            return ModelFailure.REFUSAL
        if message.startswith("Responses API request failed"):
            return ModelFailure.NATIVE_PARSE
    return None


def _developer_completion(completion):
    """Return the response body in a log-friendly shape before host parsing."""
    if completion is None:
        return None
    if isinstance(completion, (dict, list, tuple)):
        return _developer_content(completion)
    for method in ("model_dump", "to_dict"):
        convert = getattr(completion, method, None)
        if callable(convert):
            try:
                dumped = convert()
                if isinstance(dumped, (dict, list, tuple)):
                    return _developer_content(dumped)
            except Exception:
                pass

    def read(value, name, default=None):
        if isinstance(value, dict):
            return value.get(name, default)
        return getattr(value, name, default)

    # AstrBot's native transport returns LLMResponse rather than the raw
    # OpenAI ``choices`` object.  Keep its plain completion text and tool
    # fields explicit so the trace remains useful after host parsing.
    if hasattr(completion, "completion_text"):
        raw = getattr(completion, "raw_completion", None)
        raw_dump = None
        raw_choice = None
        raw_choices = read(raw, "choices", ())
        if isinstance(raw_choices, (list, tuple)) and raw_choices:
            raw_choice = raw_choices[0]
        raw_message = read(raw_choice, "message")
        if raw is not None:
            for method in ("model_dump", "to_dict"):
                convert = getattr(raw, method, None)
                if callable(convert):
                    try:
                        raw_dump = _developer_content(convert())
                        break
                    except Exception:
                        pass
            if raw_dump is None:
                raw_dump = _developer_completion(raw) if raw is not completion else None
        return {"role": getattr(completion, "role", None),
                "completion_text": _developer_content(getattr(completion, "completion_text", None)),
                "reasoning_content": _developer_content(getattr(completion, "reasoning_content", None)),
                "tools_call_name": _developer_content(getattr(completion, "tools_call_name", None)),
                "tools_call_ids": _developer_content(getattr(completion, "tools_call_ids", None)),
                "tools_call_args": _developer_content(getattr(completion, "tools_call_args", None)),
                "raw_content": _developer_content(read(raw_message, "content")),
                "raw_finish_reason": read(raw_choice, "finish_reason"),
                "raw_completion": raw_dump,
                "usage": repr(getattr(completion, "usage", None)),
                "raw_type": type(completion).__name__}

    choices = getattr(completion, "choices", ())
    choice = choices[0] if isinstance(choices, (list, tuple)) and choices else None
    message = read(choice, "message")
    return {"finish_reason": read(choice, "finish_reason"),
            "message": {"role": read(message, "role"),
                        "content": _developer_content(read(message, "content")),
                        "tool_calls": _developer_content(read(message, "tool_calls"))},
            "usage": _developer_content(read(completion, "usage")),
            "raw_type": type(completion).__name__}


class _DeveloperRequestTrace:
    """Observe SDK parameters after all native request transformations."""

    def __init__(self, client, provider_id, event_id):
        self.client, self.provider_id, self.event_id = client, provider_id, event_id

    def _log(self, kwargs):
        if logger.isEnabledFor(DEBUG):
            logger.debug("[CompanionV2][开发者追踪] 最终模型请求 event_id=%s provider=%s payload=%s",
                         self.event_id, self.provider_id, _developer_payload(kwargs))

    async def create(self, **kwargs):
        self._log(kwargs)
        return await self.client.chat.completions.create(**kwargs)

    async def create_response(self, **kwargs):
        self._log(kwargs)
        return await self.client.responses.create(**kwargs)

    def client_view(self):
        trace = self

        class ClientView:
            chat = SimpleNamespace(completions=SimpleNamespace(create=trace.create))
            responses = SimpleNamespace(create=trace.create_response)

            def __getattr__(self, name):
                return getattr(trace.client, name)

        return ClientView()


def provider_fingerprint(native):
    """Read-only identity of the selected configuration, without returning secrets."""
    config = getattr(native, "provider_config", None)
    if not isinstance(config, dict):
        config = {}
    # ``modalities`` is host capability metadata that AstrBot rewrites when it
    # refreshes its provider registry.  It is not model identity; including it
    # made every background task fail with host_provider_changed after the host
    # materialised/changed this key.
    config = {key: value for key, value in config.items()
              if key not in VOLATILE_PROVIDER_CONFIG_KEYS}
    return digest([config, native.get_model(),
                   sorted(getattr(native, "default_params", {}))])


def provider_config_drift(expected, provider, auto_resolved=None):
    """Compare captured keys, including host-resolved automatic limits, without exposing values."""
    config = getattr(provider, "provider_config", None)
    if not isinstance(config, dict):
        return ("provider_config",)
    snapshot = {**expected, **(auto_resolved or {})}
    drifted = []
    for key, value in snapshot.items():
        if key in VOLATILE_PROVIDER_CONFIG_KEYS:
            continue
        if key not in config:
            drifted.append(key)
        elif (not _same_config_value(config[key], value)
              and not _auto_filled_equivalent(key, value, config[key])):
            drifted.append(key)
    return tuple(sorted(drifted))


def looks_like_text_provider(native):
    """AstrBot 文本 provider 的公共合同：_query(payloads, tools) + get_model + provider_config。

    原生 Google GenAI、Anthropic 等 provider 与 OpenAI 共享这套表面；是否走
    OpenAI 专用钩子由适配器按能力判断，而不是按类名白名单。
    """
    return (callable(getattr(native, "_query", None))
            and callable(getattr(native, "get_model", None))
            and isinstance(getattr(native, "provider_config", None), dict))


def _same_config_value(left, right):
    """比较一份配置值，且不把值本身写进错误或日志。"""
    try:
        return digest(left) == digest(right)
    except (TypeError, ValueError):
        return left == right


#: AstrBot 会把 0（自动）的上下文长度在运行时补成具体数值。
#:
#: 装配时捕获到的 ``max_context_tokens`` 可能还是 0；普通聊天之后宿主把它写成
#: 供应商实际的窗口大小。这不是“模型配置被替换”，只是自动补全，不能据此拦住
#: 主动联系等后台任务。超出这个集合的字段仍按原规则比较。
AUTO_FILLED_CONFIG_KEYS = frozenset({"max_context_tokens"})
# Host-derived capability metadata, not model identity. AstrBot rewrites this
# field whenever it refreshes/merges provider registrations.
VOLATILE_PROVIDER_CONFIG_KEYS = frozenset({"modalities"})


def _is_auto_value(value):
    return value in (0, None, "", "auto")


def _is_concrete_limit(value):
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _auto_filled_equivalent(key, expected, actual):
    """同一个字段的“自动（0）”与“已补全的具体值”视为等价。"""
    return (key in AUTO_FILLED_CONFIG_KEYS
            and ((_is_auto_value(expected) and _is_concrete_limit(actual))
                 or (_is_concrete_limit(expected) and _is_auto_value(actual))))


_CREDENTIAL_KEY_ORDER = ("key", "api_key")
_URL_REFRESH_KEY_ORDER = ("api_base", "base_url")
_CREDENTIAL_KEYS = frozenset(_CREDENTIAL_KEY_ORDER)
_TRANSPORT_REFRESH_KEYS = frozenset(("api_base", "base_url", "proxy", "timeout"))
_HOT_REFRESH_KEYS = _CREDENTIAL_KEYS | _TRANSPORT_REFRESH_KEYS
_NONEMPTY_URL_REFRESH_KEYS = frozenset(_URL_REFRESH_KEY_ORDER)


def _refreshable_credentials(drifted):
    """面板重存 Provider 时只替换凭据，不替换模型和端点。"""
    return bool(drifted) and set(drifted).issubset(_CREDENTIAL_KEYS)


def _valid_hot_refresh_value(key, value):
    """校验热刷新后的凭据或连接参数合法，防止空值/异常类型静默覆盖。"""
    if key in _NONEMPTY_URL_REFRESH_KEYS:
        if not isinstance(value, str):
            return False
        stripped = value.strip()
        if not stripped:
            return False
        try:
            parsed = urlsplit(stripped)
        except ValueError:
            return False
        return parsed.scheme.lower() in ("http", "https") and bool(parsed.netloc)
    if key in _CREDENTIAL_KEYS:
        if isinstance(value, str):
            return bool(value.strip())
        if isinstance(value, (list, tuple)):
            return bool(value) and all(isinstance(item, str) and bool(item.strip()) for item in value)
        return False
    if key == "proxy":
        return value is None or isinstance(value, str)
    if key == "timeout":
        if value is None or value == "":
            return True
        if isinstance(value, bool):
            return False
        if isinstance(value, (int, float)):
            return math.isfinite(value) and value > 0
        if isinstance(value, str):
            try:
                parsed_timeout = float(value.strip())
            except ValueError:
                return False
            return math.isfinite(parsed_timeout) and parsed_timeout > 0
        return False
    return False


def _refreshable_provider_keys(drifted, current_config):
    """同一宿主 Provider 仅更新凭据或端点/传输参数时允许安全热刷新。"""
    if not drifted or not isinstance(current_config, dict):
        return False
    if not set(drifted).issubset(_HOT_REFRESH_KEYS):
        return False
    return all(
        key in current_config and _valid_hot_refresh_value(key, current_config[key])
        for key in drifted
    )


def provider_class_matches(provider, expected_types):
    """宿主刷新注册表时会重新导入适配器模块，类对象随之更换。

    模块与限定名都相同的类仍视为同一个宿主类；一旦换到别的类（例如同一
    ID 下替换了 Provider 类型）则拒绝。
    """
    if provider is None:
        return False
    if isinstance(provider, expected_types):
        return True
    actual = type(provider)
    return any(actual.__module__ == expected.__module__
               and actual.__qualname__ == expected.__qualname__
               for expected in expected_types)


#: 主回复任务的模型能力要求：只需要文本。
#:
#: “能不能用工具”是**每一轮**的运行时决定（``model_gateway/service.py`` 在真的要
#: 提供工具目录时单独检查），不是整轮任务的能力合同。把它写进任务 profile 会让
#: AstrBot 里完全合法的“视觉模型但没勾工具使用”“纯文本模型”直接变成
#: “这个模型不能回复”。
REPLY_TASK_CAPABILITIES = ("text",)


def host_capabilities(provider_config):
    """由 AstrBot Provider 的 ``modalities`` 推出 V2 的本地能力集。

    宿主契约（4.28.1 与 4.29.1 逐行一致，见 ``astr_main_agent`` /
    ``tool_loop_agent_runner`` / ``utils/migra_helper``）：

    * 文本是本底能力。宿主全仓没有 ``"text" in modalities`` 这类判定，
      ``text`` 只是面板上的惰性复选框，因此这里恒定带上 ``"text"``；
    * ``[]`` 是宿主迁移无条件写入的“未配置、不限制”，键缺失同义，两者都给全能力；
    * 只有 ``tool_use`` / ``image`` / ``audio`` 是 ``modalities`` 授予的可选能力；
    * 其它值（手改配置、宿主未来新增模态）一律忽略：宁可诚实少一项可选能力，
      也不构造空集合让 ``LocalProvider`` 在装配期抛 ``ValueError``。
    """
    declared = provider_config.get("modalities")
    if not isinstance(declared, list) or not declared:
        return ("text", "tools", "image", "audio")
    declared = {value for value in declared if isinstance(value, str)}
    return ("text",) + tuple(capability for modality, capability in (
        ("tool_use", "tools"), ("image", "image"), ("audio", "audio")) if modality in declared)


def _wire_parse_state(response, wire, draft, calls, *, salvaged_plain_text: bool = False):
    if calls:
        return "tools"
    if salvaged_plain_text:
        return "salvaged"
    if (wire.output_format in ("proactive_contact", "calendar_planning", "role_state")
            and draft is not None and draft.text != response.completion_text):
        return "salvaged"
    return "validated"


def _decode_with_controlled_fallback(response, wire, envelope, diagnostics, *, verified_refusal: bool):
    """Decode wire response, allowing controlled clean plain-text fallback strictly on post-retry rounds."""
    try:
        draft, calls = decode_response(response, wire)
        return draft, calls, False
    except ValueError:
        mode = getattr(envelope, "plain_text_fallback_mode", "") or ""
        if (
            not mode
            or verified_refusal
            or diagnostics.finish_reason != "stop"
            or envelope.tools
            or getattr(response, "tools_call_ids", None)
            or getattr(response, "tools_call_name", None)
            or getattr(response, "tools_call_args", None)
        ):
            raise
        raw_text = getattr(response, "completion_text", None)
        salvaged = salvage_clean_plain_text(
            raw_text,
            mode=mode,
            refusal_terms=getattr(envelope, "refusal_terms", ()) or (),
        )
        if salvaged is None:
            raise
        logger.warning(
            "[CompanionV2] 后台重试后仍返回纯正文，启用受控纯正文兜底 output_format=%s mode=%s raw_chars=%d",
            wire.output_format, mode, len(raw_text) if isinstance(raw_text, str) else 0,
        )
        return salvaged, (), True


class AstrBotTextProvider:
    def __init__(self, context, *, bridge, binding, provider_id, version, provider_type,
                 function_tool_type, tool_set_type, tariff: UsageTariff, maximum_output_tokens=4096,
                 maximum_input_estimate=131072, output_parameter="max_tokens", streaming=False,
                 tariff_resolver=None, conversation_temperature=None,
                 background_temperature_locked=False):
        check_version(version)
        if output_parameter not in ("max_tokens", "max_completion_tokens"):
            raise ValueError("output token parameter must be selected explicitly")
        if type(maximum_input_estimate) is not int or not 1024 <= maximum_input_estimate <= 1000000:
            raise ValueError("input estimate ceiling is outside this adapter profile")
        classes = provider_type if isinstance(provider_type, tuple) else (provider_type,)
        if not classes or any(not isinstance(item, type) for item in classes):
            raise ValueError("provider needs the verified native provider class")
        self.context, self.bridge, self.binding, self.provider_id = context, bridge, binding, provider_id
        self.native = context.get_provider_by_id(provider_id)
        if self.native is None:
            # Name the missing provider instead of reporting a generic type
            # failure: the usual cause is that the provider was deleted or
            # renamed in AstrBot after this binding was saved.
            raise ValueError(
                f"provider '{provider_id}' was not found; "
                "it may have been deleted or renamed in AstrBot"
            )
        self.verified_type = isinstance(self.native, classes)
        self.compat = (not self.verified_type
                       and not looks_like_text_provider(self.native)
                       and callable(getattr(self.native, "text_chat", None)))
        if not self.verified_type and not looks_like_text_provider(self.native) and not self.compat:
            raise ValueError("provider needs the verified native provider class")
        self.provider_types, self.provider_type = classes, classes[0]
        native_config = getattr(self.native, "provider_config", {})
        native_kind = str(native_config.get("type") or "") if isinstance(native_config, dict) else ""
        client = getattr(self.native, "client", None)
        responses_create = getattr(getattr(client, "responses", None), "create", None)
        responses_hooks = (native_kind == "openai_responses"
                           and callable(getattr(self.native, "_parse_response", None))
                           and callable(responses_create))
        if native_kind == "openai_responses" and not responses_hooks:
            raise ValueError("openai_responses provider lacks the verified Responses API surface")
        openai_hooks = (not self.compat
                        and callable(getattr(self.native, "_prepare_chat_payload", None))
                        and callable(getattr(self.native, "_parse_openai_completion", None))
                        and callable(getattr(client, "with_options", None)))
        self.kind = ("compat" if self.compat else
                     "openai_responses" if responses_hooks else
                     "openai" if openai_hooks
                     else "gemini" if native_kind.startswith("googlegenai") else "native")
        protocol = " ".join((native_kind, type(self.native).__module__,
                             type(self.native).__name__)).casefold()
        self.is_anthropic = is_anthropic_provider(self.native)
        prepare = getattr(self.native, "_prepare_payload", None)
        self._anthropic_replay_origin = (self.kind == "native" and self.is_anthropic
                                         and callable(prepare) and "replay_origin" in signature(prepare).parameters)
        # Anthropic's messages.create has no response_format keyword: sending it
        # raises TypeError before the request is even made.  Other native
        # protocols are equally free to reject the OpenAI-only field, so only
        # the OpenAI-compatible path opts in; the prompt already asks for JSON
        # and the decoder accepts fenced JSON as a fallback.
        self.supports_response_format = self.kind == "openai" and not self.is_anthropic
        self.supports_gemini_json_mime = self.kind == "gemini"
        self.config = deepcopy(self.native.provider_config) if isinstance(
            getattr(self.native, "provider_config", None), dict) else {}
        self.config_hash = digest(self.config)
        # 自动补全后的上下文长度快照：只用于后续漂移比较，不写回宿主配置。
        self._auto_resolved = {}
        get_model = getattr(self.native, "get_model", None)
        self.model = (get_model() if callable(get_model) else
                      str(self.config.get("model") or self.config.get("model_id") or ""))
        self.client = getattr(self.native, "client", None)
        self._native_client = self.client
        self.output_key = self._output_key(self.model, output_parameter, protocol)
        self.parameters = frozenset(getattr(self.native, "default_params", {}))
        self.function_tool_type, self.tool_set_type = function_tool_type, tool_set_type
        self.tariff, self.output_parameter = tariff, output_parameter
        self._tariff_resolver = tariff_resolver if callable(tariff_resolver) else None
        if type(streaming) is not bool:
            raise ValueError("streaming must be an explicit boolean")
        # OpenAI Chat Completions 使用 StreamTranscript 校验 chunk；原生 Gemini /
        # OpenAI Responses / Compat / Native 使用 NativeStreamAccumulator 走 SSE
        # _query_stream / text_chat_stream 保活并累积完整响应，缺省流式方法时自动降级非流式。
        has_native_stream = (
            self.kind in ("gemini", "openai_responses", "native")
            and (callable(getattr(self.native, "_query_stream", None))
                 or callable(getattr(self.native, "text_chat_stream", None)))
        )
        has_compat_stream = (
            self.kind == "compat"
            and callable(getattr(self.native, "text_chat_stream", None))
        )
        self.streaming_supported = self.kind == "openai" or has_native_stream or has_compat_stream
        if streaming and not self.streaming_supported:
            streaming = False
        if streaming and self.kind == "openai" and not callable(getattr(self.native, "_query_stream", None)):
            raise ValueError("the verified native provider has no streaming transport")
        self.streaming = streaming
        if conversation_temperature is not None and (
                type(conversation_temperature) not in (int, float)
                or isinstance(conversation_temperature, bool)
                or not 0.0 <= float(conversation_temperature) <= 2.0):
            raise ValueError("conversation temperature is outside 0..2")
        if type(background_temperature_locked) is not bool:
            raise ValueError("background temperature switch must be an explicit boolean")
        self.conversation_temperature = None if conversation_temperature is None else float(conversation_temperature)
        self.background_temperature_locked = background_temperature_locked
        self.maximum_output_tokens, self.maximum_input_estimate = maximum_output_tokens, maximum_input_estimate
        extra = self.config.get("custom_extra_body", {})
        if not isinstance(extra, dict) or RESERVED_EXTRA & extra.keys():
            raise ValueError("custom provider parameters cannot override V2 routing, tools or output limits")
        # Validate the public limits without making a request.
        self.local_provider()

    def local_provider(self):
        capabilities = host_capabilities(self.config)
        if self.compat:
            # text_chat is the host's public transport; V2 cannot inject its
            # own tool loop into it, so do not advertise tools it cannot run.
            capabilities = tuple(item for item in capabilities if item != "tools")
        transport = ("astrbot_compat" if self.kind == "compat" else
                     "astrbot_openai_responses" if self.kind == "openai_responses" else
                     "astrbot_openai" if self.kind == "openai" else
                     "astrbot_gemini" if self.kind == "gemini" else "astrbot_native")
        supports_video_relay = (
            "image" in capabilities
            and self.kind in ("openai", "openai_responses")
            and not self.is_anthropic
        )
        return LocalProvider(self.binding, capabilities, self.maximum_output_tokens,
                             self.reserve, self.generate, transport=transport, default_streaming=self.streaming,
                             maximum_input_estimate=self.maximum_input_estimate,
                             supports_model_override=True, model=self.model,
                             supports_video_relay=supports_video_relay)

    def _provider_class_matches(self, provider):
        """宿主刷新注册表时会重新导入适配器模块，类对象随之更换。

        模块与限定名都相同的类仍视为同一个宿主类；一旦换到别的类（例如同一
        ID 下替换了 Provider 类型）则拒绝。
        """
        if provider is None:
            return False
        if isinstance(provider, self.provider_types):
            return True
        actual = type(provider)
        return any(actual.__module__ == expected.__module__
                   and actual.__qualname__ == expected.__qualname__
                   for expected in self.provider_types)

    def _config_drift(self, provider):
        """列出被宿主改动或删除的已捕获配置键，绝不返回值本身。

        宿主刷新注册表时会重新合并 Provider 配置，并可能补写 ``modalities``
        这类派生字段。只比较装配时捕获的键：新增字段不构成替换，改动或删除
        已捕获的字段才是。
        """
        config = getattr(provider, "provider_config", None)
        if not isinstance(config, dict):
            return ("provider_config",)
        expected = {**self.config, **self._auto_resolved}
        drifted = []
        for key, value in expected.items():
            if key in VOLATILE_PROVIDER_CONFIG_KEYS:
                continue
            if key not in config:
                drifted.append(key)
            elif (not _same_config_value(config[key], value)
                  and not _auto_filled_equivalent(key, value, config[key])):
                drifted.append(key)
        return tuple(sorted(drifted))

    def _same_provider_kind(self, provider):
        """未登记或重新导入的宿主类，至少要是同一种 Provider 类型。"""
        expected = str(self.config.get("type") or "")
        actual = str(getattr(provider, "provider_config", {}).get("type") or "")
        return bool(expected) and actual == expected

    def _lookup_live_native(self):
        """Look up ``self.provider_id`` without triggering Core ``was not found`` warnings."""
        all_getter = getattr(self.context, "get_all_providers", None)
        if callable(all_getter):
            try:
                inventory = tuple(all_getter() or ())
            except Exception:
                inventory = ()
            if not inventory:
                return None
            for item in inventory:
                if item is None:
                    continue
                meta_fn = getattr(item, "meta", None)
                meta = meta_fn() if callable(meta_fn) else None
                pid = getattr(meta, "id", None) if meta is not None else None
                if not isinstance(pid, str) or not pid.strip():
                    cfg = getattr(item, "provider_config", None)
                    pid = cfg.get("id") if isinstance(cfg, dict) else None
                if isinstance(pid, str) and pid.strip() == self.provider_id:
                    return item
            return None
        return self.context.get_provider_by_id(self.provider_id)

    def _current(self):
        current = self._lookup_live_native()
        if current is None:
            raise TaskError(
                "host_provider_changed",
                f"original host provider '{self.provider_id}' is unavailable; "
                "it may have been deleted or renamed in AstrBot",
            )
        if not self._provider_class_matches(current) and not (
                looks_like_text_provider(current) and self._same_provider_kind(current)
                or self.compat and callable(getattr(current, "text_chat", None))
                and self._same_provider_kind(current)):
            raise TaskError(
                "host_provider_changed",
                f"original host provider '{self.provider_id}' is unavailable",
            )
        # AstrBot may rebuild provider instances when its provider registry is
        # refreshed. That is not a provider change if the model, configuration
        # and accepted parameters are still the same. Rebind the live instance
        # instead of failing every background task admitted before the refresh.
        drifted = provider_config_drift(self.config, current, self._auto_resolved)
        parameters = frozenset(getattr(current, "default_params", {}) or {})
        model_changed = current.get_model() != self.model
        parameters_changed = parameters != self.parameters
        current_config = getattr(current, "provider_config", None)
        refreshed_keys = ()
        if (not model_changed and not parameters_changed
                and _refreshable_provider_keys(drifted, current_config)):
            refreshed_keys = drifted
            if _refreshable_credentials(drifted):
                logger.info(
                    "[CompanionV2] 宿主 Provider 凭据已刷新，后台任务改用当前凭据 provider=%s keys=%s",
                    self.provider_id,
                    ",".join(drifted),
                )
            else:
                logger.info(
                    "[CompanionV2] 宿主 Provider 端点/传输配置已热刷新，后台任务改用当前连接 provider=%s keys=%s",
                    self.provider_id,
                    ",".join(drifted),
                )
            self.config = deepcopy(current_config)
            self.config_hash = digest(self.config)
            drifted = ()
        if model_changed or drifted or parameters_changed:
            if drifted:
                logger.warning("[CompanionV2] 宿主 Provider 配置已变化 provider=%s keys=%s",
                               self.provider_id, ",".join(drifted))
            detail = "original host provider/configuration was replaced"
            if drifted:
                detail += " (changed_keys: " + ", ".join(drifted) + ")"
            raise TaskError("host_provider_changed", detail)
        live_native_client = getattr(current, "client", None)
        same_native_client = (
            current is self.native
            and live_native_client is getattr(self, "_native_client", None)
        )
        refreshed_client = self.client if same_native_client else live_native_client
        if (refreshed_keys and same_native_client and refreshed_client is not None
                and self.kind in ("openai", "openai_responses")
                and callable(getattr(refreshed_client, "with_options", None))):
            options = {}
            for url_key in _URL_REFRESH_KEY_ORDER:
                if url_key in refreshed_keys:
                    options["base_url"] = current_config[url_key].strip()
                    break
            for cred_key in _CREDENTIAL_KEY_ORDER:
                if cred_key in refreshed_keys:
                    raw_cred = current_config[cred_key]
                    if isinstance(raw_cred, str):
                        options["api_key"] = raw_cred.strip()
                    elif isinstance(raw_cred, (list, tuple)) and raw_cred:
                        options["api_key"] = raw_cred[0].strip()
                    break
            if options:
                try:
                    refreshed_client = refreshed_client.with_options(**options)
                except TypeError:
                    pass
        self.native, self.client = current, refreshed_client
        self._native_client = live_native_client
        # 宿主把“自动”补成具体值之后，把具体值记进快照；以后再变才继续判为漂移。
        for key in AUTO_FILLED_CONFIG_KEYS & set(self.config):
            resolved = current.provider_config.get(key)
            if _is_concrete_limit(resolved) and _is_auto_value(self.config[key]):
                self._auto_resolved[key] = resolved

    def _build_wire(self, envelope):
        """Use the same provider-specific prompt for reservation and dispatch."""
        wire = build_wire(envelope, model_name=envelope.model_override or self.model)
        if not wire.disable_tool_choice:
            return wire
        # These declarations only warm the foreground cache. A different
        # provider cannot reuse it, and Gemini/compat omit them on the wire.
        foreground = envelope.original.prefix_cache_provider_id.strip()
        if self.kind in ("gemini", "compat") or (foreground and foreground != self.provider_id):
            return replace(wire, tools=(), disable_tool_choice=False)
        return wire

    def _estimate(self, envelope, wire):
        estimated = wire.input_estimate()
        structured = response_format(envelope.original)
        if structured is not None:
            estimated += estimate_wire_tokens(encode(structured))
        # 输入越界与输出预算越界是两种不同的处置动作（调输入上限 / 调输出上限），
        # 因此分成两个 code；reason 只带配置数值，不带提示词正文。
        if estimated > self.maximum_input_estimate:
            raise TaskError("host_model_limit_input",
                            f"input limit exceeded: estimated={estimated} maximum={self.maximum_input_estimate} "
                            f"(inline_images={wire.image_count}, inline_image_bytes={wire.image_bytes}, "
                            f"omitted_images={wire.omitted_image_count})",
                            details={"estimated_input_tokens": estimated,
                                     "provider_max_input_tokens": self.maximum_input_estimate,
                                     "inline_image_count": wire.image_count,
                                     "inline_image_bytes": wire.image_bytes,
                                     "omitted_image_count": wire.omitted_image_count})
        if (type(envelope.max_output_tokens) is not int
                or not 1 <= envelope.max_output_tokens <= self.maximum_output_tokens):
            raise TaskError("host_model_limit_output",
                            f"output limit exceeded: budget={envelope.max_output_tokens} "
                            f"allowed=1..{self.maximum_output_tokens}",
                            details={"requested_output_tokens": envelope.max_output_tokens,
                                     "provider_max_output_tokens": self.maximum_output_tokens})
        return estimated

    def _active_tariff(self, model_name=""):
        if self._tariff_resolver is not None:
            resolved = self._tariff_resolver(self.provider_id, model_name or self.model, self.tariff)
            if isinstance(resolved, UsageTariff):
                return resolved
        return self.tariff

    def reserve(self, envelope):
        model_name = envelope.model_override or self.model
        estimate = self._estimate(envelope, self._build_wire(envelope))
        # No assumed cache hit; reserve using the largest input rate.
        return self._active_tariff(model_name).reserve_amount(estimate, envelope.max_output_tokens)

    def _usage(self, raw):
        try:
            def read(value, name):
                return value.get(name) if isinstance(value, dict) else getattr(value, name, None)

            raw_model = read(raw, "model")
            tariff = self._active_tariff(raw_model if type(raw_model) is str else "")
            usage = read(raw, "usage")
            if hasattr(usage, "input_other"):
                # AstrBot 的原生 Gemini 用量是 TokenUsage，而不是 OpenAI 的 usage dict。
                other, cached, output = usage.input_other, usage.input_cached, usage.output
                if any(type(v) is not int or v < 0 for v in (other, cached, output)):
                    return None
                return tariff.amount(other, cached, output,
                                     input_tokens=other + cached, cached_input_tokens=cached)
            prompt = read(usage, "prompt_tokens")
            completion = read(usage, "completion_tokens")
            total = read(usage, "total_tokens")
            if total is None and type(prompt) is int and type(completion) is int:
                total = prompt + completion
            values = (prompt, completion, total)
            if any(type(v) is not int or not 0 <= v <= 10**12 for v in values) or prompt + completion != total:
                return None
            details = read(usage, "prompt_tokens_details") or read(usage, "input_tokens_details")
            cached = read(details, "cached_tokens") if details else None
            if cached is None:
                cached = read(usage, "cache_read_input_tokens")
            if cached is None:
                cached = read(usage, "prompt_cache_hit_tokens")
            cache_creation = read(usage, "cache_creation_input_tokens")
            if cache_creation is None:
                cache_creation = read(usage, "cache_creation_tokens")
            if cache_creation is None and details:
                cache_creation = read(details, "cache_creation_tokens")
            if cache_creation is None:
                creation = read(usage, "cache_creation")
                if creation:
                    creation_values = [read(creation, name) for name in ("ephemeral_5m_input_tokens", "ephemeral_1h_input_tokens")]
                    if all(value is None or type(value) is int for value in creation_values):
                        cache_creation = sum(value or 0 for value in creation_values)
            # Absent cache detail is rated conservatively at the input rate.
            cache_read = 0 if cached is None else cached
            if (type(cache_read) is not int or not 0 <= cache_read <= prompt
                    or cache_creation is not None and (type(cache_creation) is not int
                                                       or not 0 <= cache_creation <= prompt
                                                       or cache_read + cache_creation > prompt)):
                return None
            return tariff.amount(prompt - cache_read, cache_read, completion, input_tokens=prompt,
                                 cached_input_tokens=cache_read if cached is not None else None,
                                 cache_creation_tokens=cache_creation)
        except (AttributeError, TypeError, ValueError):
            return None

    def _receipt(self, raw, fallback):
        try:
            identifier = native_id(raw.id)
            if len(identifier) <= 256:
                return "astrbot-response:" + digest(self.binding)[:24] + ":" + identifier
        except (AttributeError, TypeError, ValueError):
            pass
        return fallback

    async def probe(self):
        """Send one fixed, context-free request through the pinned native transport."""
        self._current()
        native = copy(self.native)
        native.provider_config = deepcopy(self.config)
        from companion_v2.model_gateway.aux_dispatch import (
            adapt_aux_llm_output_tokens,
            is_thinking_model_provider,
        )

        probe_tokens = (
            adapt_aux_llm_output_tokens(
                PROBE_OUTPUT_TOKENS,
                self,
                model_name=self.model,
                reasoning_policy="inherit",
            )
            if is_thinking_model_provider(self, self.model)
            else PROBE_OUTPUT_TOKENS
        )
        if self.kind == "compat":
            result = await native.text_chat(prompt="Reply OK.", request_max_retries=1)
            self._current()
            if result is None:
                raise ValueError("compat provider probe returned no result")
            return
        if self.kind == "openai_responses":
            native.client = self.client.with_options(max_retries=0)
            if native.client.max_retries != 0:
                raise ValueError("native probe retries could not be disabled")
            payload, _ = await native._prepare_chat_payload(
                prompt="Reply OK.", contexts=[], model=self.model)
            payload["max_output_tokens"] = probe_tokens
            result = await native._query(payload, None, request_max_retries=1)
        elif self.kind != "openai":
            # Gemini 客户端没有 OpenAI 的 with_options；重试次数由 request_max_retries 控制。
            payload = {"model": self.model, "messages": [{"role": "user", "content": "Reply OK."}],
                       "max_tokens": probe_tokens}
            result = await native._query(payload, None, request_max_retries=1)
        else:
            native.client = self.client.with_options(max_retries=0)
            if native.client.max_retries != 0:
                raise ValueError("native probe retries could not be disabled")
            # AstrBot 的 `_query` 固定以 stream=False 调用原生 client；payload 里
            # 再带 stream 会触发 `multiple values for keyword argument 'stream'`。
            payload = {"model": self.model, "messages": [{"role": "user", "content": "Reply OK."}],
                       self.output_parameter: probe_tokens}
            result = await native._query(payload, None, request_max_retries=1)
        self._current()
        if result is None:
            raise ValueError("native probe returned no result")

    @staticmethod
    def _output_key(model, configured, protocol):
        """Pick the output-token field the selected protocol actually accepts."""
        if "responses" in protocol:
            return "max_output_tokens"
        name = str(model or "").casefold()
        if configured == "max_tokens" and name.startswith(("gpt-6", "gpt-5", "o1", "o3", "o4")):
            return "max_completion_tokens"
        return configured

    @staticmethod
    def _error_metadata(error):
        """Extract bounded, body-free error type, TaskError code, and HTTP status."""
        task_error_code = error.code if isinstance(error, TaskError) else None
        if (not isinstance(task_error_code, str)
                or re.fullmatch(r"[a-z0-9_.-]{1,80}", task_error_code) is None):
            task_error_code = None
        status_code = extract_error_status_code(error)
        error_type = type(error).__name__
        if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,79}", error_type) is None:
            error_type = None
        return error_type, task_error_code, status_code

    @staticmethod
    def _response_format_unsupported(error):
        """Whether the provider rejected only the optional structured-output field."""
        message = str(error).casefold()
        if "prompt_cache_key" in message:
            return False
        if isinstance(error, TypeError):
            return ("response_format" in message or "response_mime_type" in message
                    or "unexpected keyword" in message or "unexpected argument" in message)
        if not any(token in message for token in ("response_format", "response_mime_type", "json mode")):
            return False
        return extract_error_status_code(error) in (400, 404, 422)

    _REASONING_CUSTOM_KEYS = frozenset({
        "thinking", "enable_thinking", "thinking_budget", "thinking_config",
        "reasoning_effort", "reasoning",
    })
    _GEMINI_MODEL_ID_RE = re.compile(r"(?<![a-z0-9])gemini-\d.*")
    _GEMINI_25_THINKING_RE = re.compile(
        r"gemini-2\.5-(?:flash-lite|flash|pro)(?:[-._a-z0-9]*)$"
    )
    _GEMINI_25_NON_THINKING_TOKENS = ("image", "tts", "audio", "computer-use")

    def _can_stream_native(self, native):
        """Whether ``native`` actually exposes a streaming method for this transport."""
        if self.kind == "openai":
            return callable(getattr(native, "_query_stream", None))
        if self.kind in ("gemini", "openai_responses", "native"):
            return (callable(getattr(native, "_query_stream", None))
                    or callable(getattr(native, "text_chat_stream", None)))
        if self.kind == "compat":
            return callable(getattr(native, "text_chat_stream", None))
        return False

    def _effective_provider_timeout(self, requested_timeout):
        """Resolve per-call provider timeout so explicit child timeouts are never clamped."""
        parent = coerce_positive_timeout(self.config.get("timeout"))
        if parent is None:
            parent = coerce_positive_timeout(getattr(self.native, "timeout", None))
        explicit = coerce_positive_timeout(requested_timeout)
        if explicit is not None:
            return explicit
        return parent

    def _align_native_timeout(self, native, requested_timeout):
        """Ensure per-call native provider copies never clamp an explicit child timeout."""
        effective = self._effective_provider_timeout(requested_timeout)
        if effective is None:
            return None
        explicit = coerce_positive_timeout(requested_timeout)
        if isinstance(getattr(native, "provider_config", None), dict):
            if explicit is not None or "timeout" in native.provider_config:
                native.provider_config["timeout"] = effective
        current_attr = getattr(native, "timeout", None)
        if isinstance(current_attr, (int, float)) and not isinstance(current_attr, bool):
            native.timeout = effective
        if self.kind not in ("openai", "openai_responses") and explicit is not None:
            inner_client = getattr(native, "client", None)
            with_options = getattr(inner_client, "with_options", None)
            if callable(with_options):
                try:
                    native.client = with_options(timeout=build_provider_timeout(effective))
                except TypeError:
                    pass
        return effective

    def _configure_openai_client(self, provider_timeout):
        """Disable SDK retries and align inner httpx timeout with the gateway budget."""
        options = {"max_retries": 0}
        effective = self._effective_provider_timeout(provider_timeout)
        if effective is not None:
            options["timeout"] = build_provider_timeout(effective)
        try:
            client = self.client.with_options(**options)
        except TypeError:
            if "timeout" not in options:
                raise
            client = self.client.with_options(max_retries=0)
        if client.max_retries != 0:
            raise ValueError("client retry layer could not be disabled")
        return client

    @classmethod
    def _normalize_gemini_model(cls, model_name):
        raw = str(model_name or "").strip().casefold()
        tail = raw.rsplit("/", 1)[-1]
        match = cls._GEMINI_MODEL_ID_RE.search(tail)
        return match.group(0) if match else tail

    def _has_explicit_provider_thinking_config(self):
        """Whether the AstrBot Model Provider page explicitly configured thinking/reasoning."""
        effort = str(self.config.get("reasoning_effort") or "").strip()
        if effort:
            return True
        if self.config.get("ollama_disable_thinking") is True:
            return True
        custom_extra = self.config.get("custom_extra_body")
        if isinstance(custom_extra, dict):
            for key in self._REASONING_CUSTOM_KEYS:
                if key in custom_extra and custom_extra[key] not in (None, ""):
                    return True
        gm_thinking = self.config.get("gm_thinking_config")
        if isinstance(gm_thinking, dict) and any(v not in (None, "") for v in gm_thinking.values()):
            return True
        anth_thinking = self.config.get("anth_thinking_config")
        if isinstance(anth_thinking, dict) and any(v not in (None, "") for v in anth_thinking.values()):
            return True
        return False

    def _gemini_reasoning_override(self, model_name, effective_policy, *, allow_custom_fallback=True):
        gemini_id = self._normalize_gemini_model(model_name or self.model)
        if gemini_id.startswith("gemini-2.5"):
            if (any(tok in gemini_id for tok in self._GEMINI_25_NON_THINKING_TOKENS)
                    or not self._GEMINI_25_THINKING_RE.fullmatch(gemini_id)):
                return {}
            if effective_policy == "off":
                budget = 128 if "gemini-2.5-pro" in gemini_id else 0
            else:
                budget = 256
            return {"thinking_budget": budget}
        if gemini_id.startswith("gemini-4"):
            return {"reasoning_effort": "LOW"}
        if gemini_id.startswith("gemini-3"):
            supports_minimal = (
                "flash" in gemini_id
                and not gemini_id.startswith("gemini-3.8-flash")
            )
            level = "MINIMAL" if (effective_policy == "off" and supports_minimal) else "LOW"
            return {"reasoning_effort": level}
        if allow_custom_fallback and self._has_explicit_provider_thinking_config():
            return {"reasoning_effort": "LOW"}
        return {}

    def _reasoning_overrides(self, model_name, policy, *, max_output_tokens=None):
        """Map background ``reasoning_policy`` to safe protocol/model-family parameters.

        - ``inherit`` (default): returns ``{}`` and NEVER modifies provider-page settings.
        - ``smart``: returns ``{}`` whenever the provider page explicitly configured
          any thinking/reasoning parameter; otherwise applies a light ``low`` override.
        - ``low`` (and legacy ``minimal``): unified low thinking across protocols.
        - ``off``: minimizes or disables thinking for structured background tasks.
        """
        normalized = policy.strip().lower() if isinstance(policy, str) else "inherit"
        if normalized == "inherit" or normalized not in ("smart", "low", "minimal", "off"):
            return {}
        if normalized == "smart":
            if self._has_explicit_provider_thinking_config():
                return {}
            effective_policy = "low"
            allow_custom_fallback = False
        else:
            effective_policy = "off" if normalized == "off" else "low"
            allow_custom_fallback = True
        if self.kind == "gemini":
            return self._gemini_reasoning_override(
                model_name,
                effective_policy,
                allow_custom_fallback=allow_custom_fallback,
            )
        if self.is_anthropic:
            if effective_policy == "low" and (max_output_tokens is None or max_output_tokens > 1536):
                return {"thinking": {"type": "enabled", "budget_tokens": 1024}}
            return {"thinking": {"type": "disabled"}}
        if self.kind not in ("openai", "openai_responses"):
            return {}
        raw_name = str(model_name or self.model or "").strip().casefold()
        base_name = raw_name.rsplit("/", 1)[-1]
        gemini_id = self._normalize_gemini_model(base_name)
        api_base = str(self.config.get("api_base") or "").casefold()
        if (base_name.startswith(("glm-4.5", "glm-4.6", "glm-4.7", "glm-5", "glm-z"))
                or (base_name.startswith("glm") and any(host in api_base for host in ("bigmodel.cn", "z.ai", "zhipu")))):
            return {"thinking": {"type": "disabled"}}
        if base_name.startswith(("qwen3", "qwq")) or (base_name.startswith("qwen") and "dashscope" in api_base):
            return {"enable_thinking": False}
        if gemini_id.startswith(("gemini-3", "gemini-4", "gemini-2.5")):
            supports_minimal = (
                gemini_id.startswith("gemini-3")
                and "flash" in gemini_id
                and not gemini_id.startswith("gemini-3.8-flash")
            )
            effort = "minimal" if (effective_policy == "off" and supports_minimal) else "low"
            if self.kind == "openai_responses":
                return {"reasoning": {"effort": effort}}
            return {"reasoning_effort": effort}
        if base_name.startswith(("o1", "o3", "o4", "gpt-5", "gpt-6")):
            if self.kind == "openai_responses":
                return {"reasoning": {"effort": "low"}}
            return {"reasoning_effort": "low"}
        if allow_custom_fallback:
            custom_extra = self.config.get("custom_extra_body")
            if isinstance(custom_extra, dict):
                if "reasoning_effort" in custom_extra:
                    if self.kind == "openai_responses":
                        return {"reasoning": {"effort": "low"}}
                    return {"reasoning_effort": "low"}
                if "enable_thinking" in custom_extra:
                    return {"enable_thinking": False}
                if "thinking" in custom_extra:
                    return {"thinking": {"type": "disabled"}}
        return {}

    def _apply_native_reasoning_config(self, native, reasoning_overrides):
        """Apply explicit background reasoning overrides strictly on the per-call copied ``native``."""
        if not reasoning_overrides or not isinstance(getattr(native, "provider_config", None), dict):
            return
        cfg = native.provider_config
        raw_extra = cfg.get("custom_extra_body")
        custom_extra = dict(raw_extra) if isinstance(raw_extra, dict) else {}
        for key in self._REASONING_CUSTOM_KEYS:
            custom_extra.pop(key, None)
        if self.kind == "gemini":
            if "reasoning_effort" in reasoning_overrides:
                custom_extra["reasoning_effort"] = reasoning_overrides["reasoning_effort"]
                cfg["custom_extra_body"] = custom_extra
                cfg.pop("gm_thinking_config", None)
                return
            if "thinking_budget" in reasoning_overrides:
                cfg["gm_thinking_config"] = {"budget": int(reasoning_overrides["thinking_budget"])}
                if custom_extra:
                    cfg["custom_extra_body"] = custom_extra
                else:
                    cfg.pop("custom_extra_body", None)
                return
        if self.is_anthropic and "thinking" in reasoning_overrides:
            thinking_val = reasoning_overrides["thinking"]
            if isinstance(thinking_val, dict) and thinking_val.get("type") == "disabled":
                cfg.pop("anth_thinking_config", None)
                if hasattr(native, "thinking_config"):
                    native.thinking_config = {}
            elif isinstance(thinking_val, dict):
                cfg["anth_thinking_config"] = dict(thinking_val)
                if hasattr(native, "thinking_config"):
                    native.thinking_config = dict(thinking_val)
        if custom_extra:
            cfg["custom_extra_body"] = custom_extra
        else:
            cfg.pop("custom_extra_body", None)

    @staticmethod
    def _reasoning_param_unsupported(error, keys):
        """Whether an upstream relay rejected only the injected reasoning control field."""
        if not keys:
            return False
        message = str(error).casefold()
        if "prompt_cache_key" in message:
            return False
        tokens = tuple(key.casefold() for key in keys) + (
            "thinking", "enable_thinking", "reasoning_effort", "reasoning",
            "thinking_config", "thinking_level", "thinking_budget", "budget_tokens",
            "extra_body", "unknown parameter", "unrecognized request argument",
            "additional properties", "unexpected keyword", "unexpected argument",
        )
        if isinstance(error, TypeError):
            return any(token in message for token in tokens)
        if not any(token in message for token in tokens):
            return False
        return extract_error_status_code(error) in (400, 404, 422)

    _CONVERSATION_TEMPERATURE_FORMATS = frozenset(("conversation", "proactive_prose"))
    _CREATIVE_BACKGROUND_TEMPERATURE_FORMATS = frozenset((
        "journal",
        "proactive_contact",
        "proactive_plan",
        "poke_reply",
        "content_authoring",
        "role_reading",
        "role_expression_learning",
        "role_state",
        "role_growth_progress",
    ))

    def _request_temperature(self, output_format):
        """这一轮实际写进 payload 的 temperature；None 表示不写这个键。

        - 对话与自由文本续写（conversation / proactive_prose）：沿用 conversation_temperature；
        - 需要真人感与文风的后台创作/表达类任务（日记/梦境、主动消息与话题构思、戳一戳回复、
          画面构思、读书感悟、表达学习、内心状态与成长心路）：即使开启 background_temperature_locked
          也始终返回 None 听 Provider 默认，绝不锁 0 抹平灵气；
        - 纯客观抽取 / 质检判定 / 日程与工具动作类后台任务（如 memory_reflection、calendar_planning、
          phone_action、image_review、role_expression_review、journal_selection/derivatives、
          role_self_review、screen_interpretation 等）：默认不写温度，仅在用户手动开启 background_temperature_locked 时锁 0.0。
        """
        if output_format in self._CONVERSATION_TEMPERATURE_FORMATS:
            return self.conversation_temperature
        if output_format in self._CREATIVE_BACKGROUND_TEMPERATURE_FORMATS:
            return None
        return 0.0 if self.background_temperature_locked else None

    async def generate(self, envelope):
        receipt = "astrbot-model-" + uuid4().hex
        observed = []
        parse_failed = False
        verified_refusal = False
        transcript = None
        native_stream = None
        base_client = None
        response = None
        native = None
        payload = None
        response_format_downgraded = False
        prompt_cache_key_downgraded = False
        reasoning_keys = ()
        diagnostics = ResponseDiagnostics()

        def _outbound_prompt_cache_key_sent() -> bool:
            if self.kind not in ("openai", "openai_responses"):
                return False
            if _mapping_has_prompt_cache_key(payload):
                return True
            if not prompt_cache_key_downgraded and _provider_has_custom_prompt_cache_key(self.config, native):
                return True
            return False
        try:
            wire = self._build_wire(envelope)
            anthropic_native = self.kind == "native" and self.is_anthropic
            if logger.isEnabledFor(DEBUG):
                if self.kind == "compat":
                    logger.debug("[CompanionV2][开发者追踪] 模型提示词组装 provider=%s output_format=%s messages=%s tools=%s",
                                 self.provider_id, wire.output_format, _developer_content(wire.messages),
                                 _developer_content(wire.tools))
                else:
                    logger.debug("[CompanionV2][开发者追踪] 模型提示词组装 provider=%s output_format=%s messages=%s tools=%d",
                                 self.provider_id, wire.output_format, _developer_messages_summary(wire.messages),
                                 len(wire.tools))
            self._estimate(envelope, wire)
            await self.bridge.verify_role(envelope.original.event.scope, envelope.original.role_binding,
                                          envelope.original.host_role_instruction)
            self._current()
            native = copy(self.native)
            native.provider_config = deepcopy(self.config)
            self._align_native_timeout(native, envelope.provider_timeout_seconds)
            has_orig_anth_thinking = self.is_anthropic and hasattr(native, "thinking_config")
            orig_anth_thinking = deepcopy(getattr(native, "thinking_config", None)) if has_orig_anth_thinking else None
            if envelope.original.streaming is not None:
                streaming = envelope.original.streaming
            elif envelope.keepalive_streaming is False and envelope.original.output_format != "conversation":
                streaming = False
            elif envelope.keepalive_streaming is True and not self.streaming:
                streaming = self._can_stream_native(native)
            else:
                streaming = self.streaming

            def _build_incremental_prefix_handler():
                if not (envelope.on_reply_prefix is not None
                        and envelope.original.output_format == "conversation"
                        and envelope.original.streaming_mode == "incremental"):
                    return None
                from .reply_stream import OrderedReplyStream
                reply_stream = OrderedReplyStream(wire)

                async def on_content(fragment):
                    draft = reply_stream.feed(fragment)
                    if draft is not None and (envelope.reply_prefix_ready is None or envelope.reply_prefix_ready(draft)):
                        self._current()
                        await self.bridge.verify_role(envelope.original.event.scope, envelope.original.role_binding,
                                                      envelope.original.host_role_instruction)
                        await envelope.on_reply_prefix(draft)
                return on_content

            if self.kind == "compat":
                response_format_downgraded = envelope.original.response_format != "text"
                # Providers that expose only AstrBot's public text_chat /
                # text_chat_stream surface (for example plugin-provided
                # MiMo/relay classes) still work for one-shot tasks.  V2 cannot
                # own their tool loop, so the local capability set omits tools;
                # the prompt and decoder are the same as every other transport.
                compat_model = envelope.model_override or self.model
                if streaming and callable(getattr(native, "text_chat_stream", None)):
                    native_stream = NativeStreamAccumulator(_build_incremental_prefix_handler())
                    try:
                        response = await native_stream.query(
                            native,
                            {"model": compat_model, "messages": deepcopy(wire.messages)},
                            None,
                            fallback_contexts=deepcopy(wire.messages),
                            compat=True,
                        )
                    except NotImplementedError:
                        if native_stream.emitted:
                            raise
                        logger.info("[CompanionV2] Compat 模型不支持流式接口，自动回退非流式 provider=%s",
                                    self.provider_id)
                        native_stream = None
                        response = await native.text_chat(prompt=None,
                            contexts=deepcopy(wire.messages),
                            model=compat_model,
                            request_max_retries=1)
                    except Exception as error:
                        if (not _is_empty_model_output_error(error)
                                or native_stream.visible_chars > 0
                                or native_stream.on_content_called):
                            raise
                        logger.warning(
                            "[CompanionV2] Compat 流式触发 EmptyModelOutputError（零可见输出），执行单次非流式重试 "
                            "provider=%s output_format=%s",
                            self.provider_id, wire.output_format,
                        )
                        native_stream = None
                        response = await native.text_chat(prompt=None,
                            contexts=deepcopy(wire.messages),
                            model=compat_model,
                            request_max_retries=1)
                else:
                    response = await native.text_chat(prompt=None,
                        contexts=deepcopy(wire.messages),
                        model=compat_model,
                        request_max_retries=1)
                if response is None:
                    raise ValueError("compat provider returned no result")
                observed.append(response)
                diagnostics = observe_completion(response)
                verified_refusal = explicit_refusal(response)
                raw_compat = (
                    native_stream.usage_receipt
                    if (native_stream is not None and native_stream.usage_receipt
                        and getattr(response, "usage", None) is None)
                    else response
                )
                usage = self._usage(raw_compat)
                receipt = self._receipt(raw_compat, receipt)
                self._current()
                await self.bridge.verify_role(envelope.original.event.scope,
                    envelope.original.role_binding, envelope.original.host_role_instruction)
                if wire.output_format == "memory_reflection":
                    return ProviderResponse("generated", captured_output=capture(response),
                        usage=usage, receipt_ref=receipt,
                        diagnostics=replace(diagnostics, parse_state="captured"),
                        response_format_downgraded=response_format_downgraded,
                        prompt_cache_key_sent=False)
                if verified_refusal:
                    return ProviderResponse("generated",
                        captured_output=CapturedModelOutput("", "refusal"), usage=usage,
                        receipt_ref=receipt, diagnostics=replace(diagnostics, parse_state="refusal"),
                        response_format_downgraded=response_format_downgraded,
                        prompt_cache_key_sent=False)
                draft, calls, salvaged_plain = _decode_with_controlled_fallback(
                    response, wire, envelope, diagnostics, verified_refusal=verified_refusal,
                )
                return ProviderResponse("generated", draft=draft, tool_calls=calls, usage=usage,
                    receipt_ref=receipt, diagnostics=replace(diagnostics,
                        parse_state=_wire_parse_state(response, wire, draft, calls, salvaged_plain_text=salvaged_plain),
                        visible=ResponseTextSummary.from_text(draft.text) if draft is not None else None),
                    response_format_downgraded=response_format_downgraded,
                    prompt_cache_key_sent=False)
            if self.kind in ("openai", "openai_responses"):
                native.client = self._configure_openai_client(envelope.provider_timeout_seconds)
                native.client = _DeveloperRequestTrace(native.client, self.provider_id,
                    getattr(envelope.original.event, "event_id",
                            getattr(envelope.original.event, "request_id", "unknown"))).client_view()
                base_client = native.client
            if streaming and self.kind == "openai":
                if not callable(getattr(native, "_query_stream", None)):
                    raise ValueError("native streaming transport is unavailable")
                transcript = StreamTranscript(native.client, _build_incremental_prefix_handler())
            elif streaming and self.kind in ("gemini", "openai_responses", "native"):
                if (callable(getattr(native, "_query_stream", None))
                        or callable(getattr(native, "text_chat_stream", None))):
                    native_stream = NativeStreamAccumulator(_build_incremental_prefix_handler())
            disable_prefix_tools = wire.disable_tool_choice
            outbound_tools = _anthropic_tools(wire) if (anthropic_native and wire.tools) else wire.tools
            signature_tools = list(outbound_tools)
            tool_specs = [self.function_tool_type(**t, handler=None) for t in outbound_tools]
            structured_tool = None
            if (self.is_anthropic
                    and (envelope.original.response_format != "text" or bool(envelope.original.response_schema_json))
                    and wire.output_format not in ("conversation", "memory_reflection", "proactive_prose")
                    and not wire.tools):
                structured_entry = {
                    "name": STRUCTURED_TOOL,
                    "description": "Return the final structured result for the current task.",
                    "parameters": (
                        json.loads(envelope.original.response_schema_json)
                        if envelope.original.response_schema_json
                        else {"type": "object", "properties": {}, "additionalProperties": True}
                    ),
                }
                tool_specs.append(self.function_tool_type(**structured_entry, handler=None))
                signature_tools.append(structured_entry)
                structured_tool = STRUCTURED_TOOL
            tools = self.tool_set_type(tools=tool_specs) if tool_specs else None

            async def parse(completion, *args, **kwargs):
                # Retain actual usage even if the host parser rejects an empty/filtered result.
                nonlocal parse_failed, verified_refusal, diagnostics
                observed.append(completion)
                if logger.isEnabledFor(DEBUG):
                    logger.debug("[CompanionV2][开发者追踪] 原生解析输入 provider=%s response=%s",
                                 self.provider_id, _developer_completion(completion))
                diagnostics = observe_completion(completion)
                if transcript is not None:
                    try:
                        transcript.verify(completion)
                    except Exception:
                        diagnostics = replace(diagnostics, parse_state="stream_rejected")
                        raise
                verified_refusal = explicit_refusal(completion) or bool(transcript and transcript.refusal)
                if wire.output_format == "memory_reflection":
                    # Memory owns parsing and a durable recovery queue. Keep the
                    # provider's original text and completion reason, even when
                    # a native text parser would reject an empty/refused reply.
                    return completion
                try:
                    parsed = await self.provider_type._parse_openai_completion(
                        native, completion, *args, **kwargs
                    )
                    parsed_text = getattr(parsed, "completion_text", None)
                    diagnostics = replace(diagnostics, parse_state="native_parsed",
                        parsed=ResponseTextSummary.from_text(parsed_text),
                        wire_shape=classify_wire_shape(parsed_text) or diagnostics.wire_shape)
                    if logger.isEnabledFor(DEBUG):
                        logger.debug("[CompanionV2][开发者追踪] 原生解析结果 provider=%s completion_text=%r diagnostics=%s",
                                     self.provider_id, getattr(parsed, "completion_text", None), diagnostics.to_record())
                    return parsed
                except Exception as error:
                    parse_failed = True
                    diagnostics = replace(diagnostics, parse_state="native_rejected")
                    logger.debug("[CompanionV2][开发者追踪] 原生解析失败 provider=%s error_type=%s",
                                 self.provider_id, type(error).__name__, exc_info=True)
                    raise
            if self.kind in ("openai", "openai_responses"):
                if self.kind == "openai":
                    native._parse_openai_completion = parse
                if envelope.original.images or envelope.original.audios or envelope.original.videos:
                    # V2 has already materialized and validated exact data URLs. The
                    # host's general image resolver may download, re-encode or log
                    # unresolved locations; none of those are needed for these bytes.
                    async def keep_original_images(contexts, *args, **kwargs):
                        return deepcopy(contexts)
                    native._materialize_context_image_parts = keep_original_images
                from companion_v2.model_gateway.aux_dispatch import adapt_aux_llm_output_tokens

                target_model = envelope.model_override or self.model
                effective_output_tokens = adapt_aux_llm_output_tokens(
                    envelope.max_output_tokens,
                    self,
                    model_name=target_model,
                    reasoning_policy=envelope.reasoning_policy,
                    thinking_output_cap=envelope.thinking_output_cap,
                )
                payload, _ = await native._prepare_chat_payload(prompt=None, contexts=deepcopy(wire.messages),
                                                              model=target_model)
                if self.kind == "openai_responses":
                    lossy = _unsupported_media(wire.messages)
                    if lossy:
                        # 宿主的 Responses 转换器把音频变成 "[Audio]" 文本、直接丢弃
                        # 视频原始数据；宁可显式失败，也不能把附件静默当成文字。
                        raise TaskError("host_media_unsupported",
                                        "Responses provider cannot carry " + "/".join(lossy) + " input without data loss")
                    input_items = payload.get("input")
                    if not isinstance(input_items, list):
                        raise ValueError("native Responses preparation returned no input")
                    if _responses_image_urls(input_items) != _chat_image_urls(wire.messages):
                        raise ValueError("native preparation changed original images or their coverage and attribution")
                    payload["max_output_tokens"] = effective_output_tokens
                else:
                    if envelope.original.images or envelope.original.audios or envelope.original.videos:
                        def image_materials(messages):
                            return [message for message in messages if isinstance(message.get("content"), list)]
                        if image_materials(payload["messages"]) != image_materials(wire.messages):
                            raise ValueError("native preparation changed original images or their coverage and attribution")
                    payload[self.output_key] = effective_output_tokens
                # 后台结构化任务锁 0 换取解析稳定性；对话用模型页设置的温度，
                # 留空则不写这个键（沿用 provider 默认）。
                temperature = self._request_temperature(envelope.original.output_format)
                if temperature is not None:
                    payload["temperature"] = temperature
                fg_cache_key = str(getattr(envelope.original, "prefix_cache_key", "") or "").strip()
                fg_cache_provider = str(getattr(envelope.original, "prefix_cache_provider_id", "") or "").strip()
                fg_same_provider = (
                    (bool(fg_cache_provider) and (fg_cache_provider == self.provider_id))
                    if fg_cache_key
                    else True
                )
                fg_cache_key_explicit = bool(
                    fg_cache_key
                    and getattr(envelope.original, "prefix_cache_key_explicit", False)
                    and fg_same_provider
                )
                if not fg_cache_key and self.provider_id:
                    from companion_v2.role_work.background_prefix import lookup_foreground_sticky_cache_key
                    for _rk in _role_sticky_key_candidates(envelope.original):
                        _sticky = lookup_foreground_sticky_cache_key(_rk, self.provider_id)
                        if _sticky is not None:
                            fg_cache_key_explicit = bool(_sticky[1])
                            break
                bg_cache_key = _background_prompt_cache_key(
                    envelope,
                    allow_fg_key=fg_same_provider,
                    provider_id=self.provider_id,
                )
                if (
                    bg_cache_key
                    and not _mapping_has_prompt_cache_key(payload)
                    and not _provider_has_custom_prompt_cache_key(self.config, native)
                    and _provider_allows_prompt_cache_key(
                        self.config, native, has_explicit_fg_key=fg_cache_key_explicit,
                    )
                    and not _prompt_cache_key_negatively_cached(self.provider_id, str(target_model or ""))
                ):
                    payload["prompt_cache_key"] = bg_cache_key
            else:
                from companion_v2.model_gateway.aux_dispatch import adapt_aux_llm_output_tokens

                target_model = envelope.model_override or self.model
                effective_output_tokens = adapt_aux_llm_output_tokens(
                    envelope.max_output_tokens,
                    self,
                    model_name=target_model,
                    reasoning_policy=envelope.reasoning_policy,
                    thinking_output_cap=envelope.thinking_output_cap,
                )
                # 原生 Gemini 接受 OpenAI 形状的 messages，由宿主转换为 generate_content；
                # 输出上限使用 Gemini 认得的 max_tokens。
                if anthropic_native:
                    payload = await _anthropic_payload(
                        native, wire.messages, target_model, effective_output_tokens,
                        replay_origin=self._anthropic_replay_origin)
                else:
                    payload = {"model": target_model,
                               "messages": deepcopy(_gemini_messages(wire.messages)),
                               "max_tokens": effective_output_tokens}
                # 同上：后台结构化任务锁 0，对话不写这个键时沿用 provider 默认。
                temperature = self._request_temperature(envelope.original.output_format)
                if temperature is not None:
                    payload["temperature"] = temperature
            gemini_json_mime = None
            if self.kind == "openai_responses":
                text_format = responses_text_format(envelope.original)
                if text_format is not None:
                    payload["text"] = text_format
            else:
                structured = response_format(envelope.original)
                if structured is not None and self.supports_response_format:
                    payload["response_format"] = structured
                elif structured is not None and self.supports_gemini_json_mime and not wire.tools:
                    # Gemini native SDK reads response_mime_type on GenerateContentConfig;
                    # it is incompatible with tool declarations, so only enable it when no
                    # tools are attached to this turn.
                    gemini_json_mime = "application/json"
                    payload["response_mime_type"] = gemini_json_mime
                    if envelope.original.response_format == "json_schema":
                        response_format_downgraded = True
                elif structured is not None and structured_tool is None:
                    response_format_downgraded = True
            if gemini_json_mime is not None:
                prepare_config = getattr(native, "_prepare_query_config", None)
                if callable(prepare_config):
                    async def _prepare_query_config_with_json_mime(*args, _orig=prepare_config, **kwargs):
                        config = _orig(*args, **kwargs)
                        if isawaitable(config):
                            config = await config
                        mime = payload.get("response_mime_type")
                        if (mime and config is not None
                                and not getattr(config, "tools", None)
                                and hasattr(config, "response_mime_type")):
                            config.response_mime_type = mime
                        return config
                    native._prepare_query_config = _prepare_query_config_with_json_mime
            if structured_tool is not None:
                payload["tool_choice"] = {"type": "tool", "name": structured_tool}
            elif disable_prefix_tools and tools is not None:
                payload["tool_choice"] = {"type": "none"} if anthropic_native else "none"
            reasoning_overrides = self._reasoning_overrides(
                payload.get("model", envelope.model_override or self.model),
                envelope.reasoning_policy,
                max_output_tokens=envelope.max_output_tokens,
            )
            reasoning_state = {"active": False}
            if reasoning_overrides:
                self._apply_native_reasoning_config(native, reasoning_overrides)
                injected = []
                for key, value in reasoning_overrides.items():
                    if key not in payload:
                        payload[key] = value
                        injected.append(key)
                reasoning_keys = tuple(injected)
                reasoning_state["active"] = True
                if self.kind == "gemini":
                    prepare_config = getattr(native, "_prepare_query_config", None)
                    if callable(prepare_config):
                        async def _prepare_query_config_with_reasoning(
                            *args,
                            _orig=prepare_config,
                            _overrides=dict(reasoning_overrides),
                            _state=reasoning_state,
                            **kwargs,
                        ):
                            config = _orig(*args, **kwargs)
                            if isawaitable(config):
                                config = await config
                            if not _state["active"] or config is None or not hasattr(config, "thinking_config"):
                                return config
                            try:
                                from google.genai import types as genai_types
                            except Exception:
                                genai_types = None
                            if "reasoning_effort" in _overrides:
                                level = str(_overrides["reasoning_effort"]).strip().upper()
                                if genai_types is not None and hasattr(genai_types, "ThinkingConfig"):
                                    lvl_val = (
                                        genai_types.ThinkingLevel(level)
                                        if hasattr(genai_types, "ThinkingLevel")
                                        else level
                                    )
                                    config.thinking_config = genai_types.ThinkingConfig(thinking_level=lvl_val)
                                else:
                                    config.thinking_config = {"thinking_level": level}
                            elif "thinking_budget" in _overrides:
                                budget = int(_overrides["thinking_budget"])
                                if genai_types is not None and hasattr(genai_types, "ThinkingConfig"):
                                    config.thinking_config = genai_types.ThinkingConfig(thinking_budget=budget)
                                else:
                                    config.thinking_config = {"thinking_budget": budget}
                            return config
                        native._prepare_query_config = _prepare_query_config_with_reasoning
            if logger.isEnabledFor(DEBUG):
                if self.kind in ("openai", "openai_responses"):
                    req_items = payload.get("input") if self.kind == "openai_responses" else payload.get("messages")
                    logger.debug(
                        "[CompanionV2][开发者追踪] 实际模型请求 provider=%s kind=%s model=%s summary=%s keys=%s reasoning_keys=%s",
                        self.provider_id, self.kind, payload.get("model", self.model),
                        _developer_messages_summary(req_items), sorted(payload.keys()), reasoning_keys,
                    )
                else:
                    logger.debug("[CompanionV2][开发者追踪] 实际模型请求 provider=%s model=%s payload=%s",
                                 self.provider_id, payload.get("model", self.model), _developer_payload(payload))
            self._current()
            if envelope.before_dispatch is None:
                raise ValueError("native model dispatch requires the live owner's fence")
            envelope.before_dispatch()
            if envelope.record_cache_signature is not None:
                try:
                    signature_messages = (payload.get("input", ()) if self.kind == "openai_responses"
                                          else payload.get("messages", ()))
                    if anthropic_native and payload.get("system"):
                        signature_messages = [{"role": "system", "content": payload["system"]}, *signature_messages]
                    envelope.record_cache_signature(signature_for_payload(
                        payload.get("model", envelope.model_override or self.model),
                        signature_messages, signature_tools))
                except Exception:
                    logger.debug("cache signature collection failed", exc_info=True)
        except Exception as error:
            error_type, task_error_code, status_code = self._error_metadata(error)
            diagnostics = replace(diagnostics, failure=ModelFailure.PREPARATION,
                error_type=error_type, error_code=task_error_code, status_code=status_code)
            logger.warning("[CompanionV2] 模型请求准备失败 provider=%s model=%s failure=%s error_type=%s "
                           "task_error_code=%s status_code=%s",
                           self.provider_id, envelope.model_override or self.model,
                           ModelFailure.PREPARATION.value,
                           error_type or "unavailable", task_error_code or "unavailable",
                           status_code if status_code is not None else "unavailable")
            return ProviderResponse("not_started", usage=Amount(0, 0), receipt_ref=receipt,
                                    failure=ModelFailure.PREPARATION,
                                    diagnostics=diagnostics,
                                    prompt_cache_key_sent=False)
        failure = ModelFailure.TRANSPORT
        async def dispatch_once():
            nonlocal transcript, native_stream
            # Pass a shallow copy of top-level keys because stock AstrBot _query/_query_stream
            # pops non-default keys out of ``payloads`` into ``extra_body`` in place.
            request_payload = deepcopy(payload) if anthropic_native else dict(payload)
            if transcript is not None:
                try:
                    return await transcript.query(native, request_payload, tools)
                except NotImplementedError:
                    if transcript.stream is not None or transcript.chunks > 0:
                        raise
                    logger.info("[CompanionV2] OpenAI 模型不支持流式接口，自动回退非流式 provider=%s",
                                self.provider_id)
                    transcript = None
                    if base_client is not None:
                        native.client = base_client
                    return await native._query(dict(payload), tools, request_max_retries=1)
            if native_stream is not None:
                try:
                    return await native_stream.query(
                        native, request_payload, tools,
                        fallback_contexts=deepcopy(wire.messages),
                    )
                except NotImplementedError:
                    if native_stream.emitted:
                        raise
                    logger.info("[CompanionV2] 模型不支持流式接口，自动回退非流式 provider=%s kind=%s",
                                self.provider_id, self.kind)
                    native_stream = None
                    retry_payload = deepcopy(payload) if anthropic_native else dict(payload)
                    return await native._query(retry_payload, tools, request_max_retries=1)
            return await native._query(request_payload, tools, request_max_retries=1)
        try:
            reasoning_downgraded = False
            format_downgraded_retry = False
            prefix_tools_downgraded = False
            empty_stream_nonstream_retried = False
            while True:
                try:
                    response = await dispatch_once()
                    break
                except Exception as error:
                    is_empty_stream_error = _is_empty_model_output_error(error)
                    stream_visible_sent = bool(
                        (transcript is not None and (
                            transcript.visible_chars > 0
                            or transcript.on_content_called
                            or bool(transcript.calls)
                        ))
                        or (native_stream is not None and (
                            native_stream.visible_chars > 0
                            or native_stream.on_content_called
                        ))
                    )
                    if (is_empty_stream_error
                            and not empty_stream_nonstream_retried
                            and not stream_visible_sent
                            and (transcript is not None or native_stream is not None)):
                        logger.warning(
                            "[CompanionV2] 流式请求触发 EmptyModelOutputError（零可见输出），执行单次非流式重试 "
                            "provider=%s kind=%s output_format=%s",
                            self.provider_id, self.kind, wire.output_format,
                        )
                        empty_stream_nonstream_retried = True
                        transcript = None
                        native_stream = None
                        if base_client is not None:
                            native.client = base_client
                        observed.clear()
                        continue
                    stream_active = bool(
                        (transcript is not None and (transcript.stream is not None or transcript.chunks > 0))
                        or (native_stream is not None and native_stream.emitted)
                    )
                    if stream_active:
                        raise
                    # Check prompt_cache_key rejection BEFORE tool_choice=none so a relay
                    # rejecting prompt_cache_key keeps prefix tools intact for KV-Cache alignment.
                    if (not prompt_cache_key_downgraded and "prompt_cache_key" in payload
                            and _prompt_cache_key_unsupported(error)):
                        logger.info(
                            "[CompanionV2] 后台模型协议不接受 prompt_cache_key，剥离重试并记入 30m 负缓存 provider=%s",
                            self.provider_id,
                        )
                        payload.pop("prompt_cache_key", None)
                        _mark_prompt_cache_key_unsupported(
                            self.provider_id,
                            str(payload.get("model", envelope.model_override or self.model) or ""),
                        )
                        prompt_cache_key_downgraded = True
                        if transcript is not None and transcript.stream is None:
                            transcript = StreamTranscript(transcript.client, transcript.on_content)
                        if native_stream is not None and not native_stream.emitted:
                            native_stream = NativeStreamAccumulator(native_stream.on_content)
                        continue
                    if (disable_prefix_tools and not prefix_tools_downgraded
                            and (tools is not None or "tool_choice" in payload)
                            and _tool_choice_none_unsupported(error)):
                        logger.info(
                            "[CompanionV2] 模型协议不支持 prefix tools + tool_choice=none，剥离工具声明重试 provider=%s error_type=%s",
                            self.provider_id, type(error).__name__,
                        )
                        tools = None
                        payload.pop("tool_choice", None)
                        prefix_tools_downgraded = True
                        if transcript is not None and transcript.stream is None:
                            transcript = StreamTranscript(transcript.client, transcript.on_content)
                        if native_stream is not None and not native_stream.emitted:
                            native_stream = NativeStreamAccumulator(native_stream.on_content)
                        continue
                    if (not format_downgraded_retry and "response_format" in payload
                            and self._response_format_unsupported(error)):
                        logger.info("[CompanionV2] 模型协议不接受 response_format，降级重试 provider=%s error_type=%s",
                                    self.provider_id, type(error).__name__)
                        payload.pop("response_format", None)
                        response_format_downgraded = True
                        format_downgraded_retry = True
                        if transcript is not None and transcript.stream is None:
                            transcript = StreamTranscript(transcript.client, transcript.on_content)
                        if native_stream is not None and not native_stream.emitted:
                            native_stream = NativeStreamAccumulator(native_stream.on_content)
                        continue
                    if (not format_downgraded_retry and "response_mime_type" in payload
                            and self._response_format_unsupported(error)):
                        logger.info("[CompanionV2] 模型协议不接受 response_mime_type，降级重试 provider=%s error_type=%s",
                                    self.provider_id, type(error).__name__)
                        payload.pop("response_mime_type", None)
                        response_format_downgraded = True
                        format_downgraded_retry = True
                        if native_stream is not None and not native_stream.emitted:
                            native_stream = NativeStreamAccumulator(native_stream.on_content)
                        continue
                    if (not reasoning_downgraded and reasoning_keys
                            and self._reasoning_param_unsupported(error, reasoning_keys)):
                        logger.info("[CompanionV2] 模型协议不接受思考预算参数，降级重试 provider=%s keys=%s error_type=%s",
                                    self.provider_id, ",".join(reasoning_keys), type(error).__name__)
                        for key in reasoning_keys:
                            payload.pop(key, None)
                        reasoning_keys = ()
                        reasoning_state["active"] = False
                        native.provider_config = deepcopy(self.config)
                        self._align_native_timeout(native, envelope.provider_timeout_seconds)
                        if has_orig_anth_thinking:
                            native.thinking_config = deepcopy(orig_anth_thinking)
                        reasoning_downgraded = True
                        if transcript is not None and transcript.stream is None:
                            transcript = StreamTranscript(transcript.client, transcript.on_content)
                        if native_stream is not None and not native_stream.emitted:
                            native_stream = NativeStreamAccumulator(native_stream.on_content)
                        continue
                    raise
            if transcript is not None and transcript.first_chunk_ms is not None:
                logger.debug("[CompanionV2][开发者追踪] SSE 首包到达 provider=%s chunks=%d first_chunk_ms=%.1f",
                             self.provider_id, transcript.chunks, transcript.first_chunk_ms)
            elif native_stream is not None and native_stream.first_chunk_ms is not None:
                logger.debug("[CompanionV2][开发者追踪] SSE 首包到达 provider=%s chunks=%d first_chunk_ms=%.1f",
                             self.provider_id, native_stream.chunks, native_stream.first_chunk_ms)
            if self.kind != "openai":
                # Gemini 与 Responses 的 _query / _query_stream 都返回宿主归一化的 LLMResponse；
                # 没有 ChatCompletion 解析钩子，直接观察该结果。
                observed.append(response)
                diagnostics = observe_completion(response)
                verified_refusal = explicit_refusal(response)
            if logger.isEnabledFor(DEBUG):
                logger.debug("[CompanionV2][开发者追踪] 模型原始回复 provider=%s response=%s",
                             self.provider_id, _developer_completion(response))
            raw = (transcript.usage_receipt if transcript is not None and transcript.usage_receipt
                   else native_stream.usage_receipt if native_stream is not None and native_stream.usage_receipt
                   else (observed[-1] if observed else None))
            usage = self._usage(raw)
            receipt = self._receipt(raw, receipt)
            failure = ModelFailure.PROVIDER_RECHECK
            self._current()
            failure = ModelFailure.ROLE_RECHECK
            await self.bridge.verify_role(envelope.original.event.scope, envelope.original.role_binding,
                                          envelope.original.host_role_instruction)
            failure = ModelFailure.WIRE_DECODE
            pck_sent = _outbound_prompt_cache_key_sent()
            if wire.output_format == "memory_reflection":
                if logger.isEnabledFor(DEBUG):
                    logger.debug("[CompanionV2][开发者追踪] 模型正文处理 provider=%s stage=captured body=%s",
                                 self.provider_id, _developer_completion(observed[-1]))
                return ProviderResponse("generated", captured_output=capture(observed[-1]), usage=usage, receipt_ref=receipt,
                                        diagnostics=replace(diagnostics, parse_state="captured"),
                                        prompt_cache_key_sent=pck_sent)
            if verified_refusal:
                logger.debug("[CompanionV2][开发者追踪] 模型正文处理 provider=%s stage=refusal",
                             self.provider_id)
                return ProviderResponse("generated", captured_output=CapturedModelOutput("", "refusal"),
                                        usage=usage, receipt_ref=receipt, diagnostics=replace(diagnostics, parse_state="refusal"),
                                        prompt_cache_key_sent=pck_sent)
            if wire.output_format != "conversation" and observed:
                ceiling = capture(observed[-1])
                if ceiling.finish_reason == "length":
                    logger.debug("[CompanionV2][开发者追踪] 模型正文被输出上限截断 provider=%s output_format=%s",
                                 self.provider_id, wire.output_format)
                    return ProviderResponse("generated", captured_output=ceiling, usage=usage, receipt_ref=receipt,
                                            diagnostics=replace(diagnostics, parse_state="captured"),
                                            prompt_cache_key_sent=pck_sent)
            if structured_tool is not None:
                names = list(response.tools_call_name or ())
                arguments = list(response.tools_call_args or ())
                if names == [structured_tool]:
                    if len(arguments) != 1 or type(arguments[0]) is not dict:
                        raise ValueError("structured tool result must be one JSON object")
                    draft, calls = decode_text_response(
                        json.dumps(arguments[0], ensure_ascii=False, separators=(",", ":")), wire)
                    return ProviderResponse("generated", draft=draft, tool_calls=calls, usage=usage,
                        receipt_ref=receipt, diagnostics=replace(diagnostics, parse_state="validated",
                            visible=ResponseTextSummary.from_text(draft.text) if draft is not None else None),
                        response_format_downgraded=response_format_downgraded,
                        prompt_cache_key_sent=pck_sent)
                if not names and isinstance(response.completion_text, str):
                    draft, calls = decode_text_response(response.completion_text, wire)
                    return ProviderResponse("generated", draft=draft, tool_calls=calls, usage=usage,
                        receipt_ref=receipt, diagnostics=replace(diagnostics,
                            parse_state=_wire_parse_state(response, wire, draft, calls),
                            visible=ResponseTextSummary.from_text(draft.text) if draft is not None else None),
                        response_format_downgraded=response_format_downgraded,
                        prompt_cache_key_sent=pck_sent)
            draft, calls, salvaged_plain = _decode_with_controlled_fallback(
                response, wire, envelope, diagnostics, verified_refusal=verified_refusal,
            )
            logger.debug("[CompanionV2][开发者追踪] 模型正文处理 provider=%s stage=decoded body=%r claims=%r tool_calls=%r",
                         self.provider_id, draft.text if draft is not None else None,
                         draft.claims if draft is not None else None, calls)
            return ProviderResponse("generated", draft=draft, tool_calls=calls, usage=usage, receipt_ref=receipt,
                 diagnostics=replace(diagnostics,
                                    parse_state=_wire_parse_state(
                                        response, wire, draft, calls, salvaged_plain_text=salvaged_plain
                                    ),
                                    visible=ResponseTextSummary.from_text(draft.text) if draft is not None else None),
                 response_format_downgraded=response_format_downgraded,
                 prompt_cache_key_sent=pck_sent)
        except Exception as error:
            pck_sent = _outbound_prompt_cache_key_sent()
            logger.debug("[CompanionV2][开发者追踪] 模型回复处理失败 provider=%s stage=%s error_type=%s",
                         self.provider_id, failure.value, type(error).__name__, exc_info=True)
            raw = (transcript.usage_receipt if transcript is not None and transcript.usage_receipt
                   else native_stream.usage_receipt if native_stream is not None and native_stream.usage_receipt
                   else (observed[-1] if observed else None))
            native_failure = (
                _responses_failure(error)
                if self.kind == "openai_responses"
                else (ModelFailure.NATIVE_PARSE if _is_empty_model_output_error(error) else None)
            )
            if native_failure is ModelFailure.REFUSAL:
                try:
                    self._current()
                    await self.bridge.verify_role(envelope.original.event.scope, envelope.original.role_binding,
                                                  envelope.original.host_role_instruction)
                except Exception:
                    failure = ModelFailure.ROLE_RECHECK
                    native_failure = None
                else:
                    return ProviderResponse("generated", captured_output=CapturedModelOutput("", "refusal"),
                                            usage=self._usage(raw), receipt_ref=self._receipt(raw, receipt),
                                            diagnostics=replace(diagnostics, finish_reason="content_filter",
                                                                parse_state="refusal"),
                                            prompt_cache_key_sent=pck_sent)
            if transcript is not None and transcript.ended and transcript.finish == "content_filter":
                try:
                    self._current()
                    await self.bridge.verify_role(envelope.original.event.scope, envelope.original.role_binding,
                                                  envelope.original.host_role_instruction)
                except Exception:
                    failure = ModelFailure.ROLE_RECHECK
                else:
                    return ProviderResponse("generated", captured_output=CapturedModelOutput("", "refusal"),
                                            usage=self._usage(raw), receipt_ref=self._receipt(raw, receipt),
                                            diagnostics=replace(diagnostics, parse_state="refusal"),
                                            prompt_cache_key_sent=pck_sent)
            if parse_failed and verified_refusal:
                try:
                    self._current()
                    await self.bridge.verify_role(envelope.original.event.scope, envelope.original.role_binding,
                                                  envelope.original.host_role_instruction)
                except Exception:
                    failure = ModelFailure.ROLE_RECHECK
                else:
                    return ProviderResponse("generated", captured_output=CapturedModelOutput("", "refusal"),
                                            usage=self._usage(raw), receipt_ref=self._receipt(raw, receipt),
                                            diagnostics=replace(diagnostics, parse_state="refusal"),
                                            prompt_cache_key_sent=pck_sent)
            final_failure = ModelFailure.NATIVE_PARSE if parse_failed else (native_failure or failure)
            if native_failure is not None:
                diagnostics = replace(diagnostics, parse_state="native_rejected")
            diagnostics = replace(diagnostics, failure=final_failure,
                parse_state="contract_rejected" if final_failure is ModelFailure.WIRE_DECODE else diagnostics.parse_state)
            error_type, task_error_code, status_code = self._error_metadata(error)
            diagnostics = replace(diagnostics, error_type=error_type,
                error_code=task_error_code, status_code=status_code)
            status_label = status_code if status_code is not None else "unavailable"
            stream_started = bool(
                (transcript is not None and (transcript.stream is not None or transcript.chunks > 0))
                or (native_stream is not None and native_stream.emitted)
            )
            if (raw is None and not stream_started
                    and (definitely_not_sent(error) or rejected_before_generation(error))):
                logger.warning(
                    "[CompanionV2] 模型请求确认未生成，标记为未开始 provider=%s model=%s failure=%s "
                    "error_type=%s task_error_code=%s status_code=%s",
                    self.provider_id, envelope.model_override or self.model,
                    final_failure.value, error_type, task_error_code or "unavailable", status_label)
                return ProviderResponse("not_started", usage=Amount(0, 0), receipt_ref=receipt,
                                        failure=final_failure, diagnostics=diagnostics,
                                        prompt_cache_key_sent=False)
            logger.warning(
                "[CompanionV2] 模型适配器结果未知 provider=%s phase=%s failure=%s "
                "error_type=%s task_error_code=%s status_code=%s completion_present=%s "
                "finish_reason=%s parse_state=%s wire_shape=%s raw_chars=%s parsed_chars=%s",
                self.provider_id, final_failure.document()["phase"], final_failure.value,
                type(error).__name__, task_error_code or "unavailable", status_label,
                diagnostics.completion_present,
                diagnostics.finish_reason, diagnostics.parse_state,
                diagnostics.wire_shape or "unavailable",
                diagnostics.raw.chars if diagnostics.raw is not None else "unavailable",
                diagnostics.parsed.chars if diagnostics.parsed is not None else "unavailable")
            return ProviderResponse("unknown", usage=self._usage(raw), receipt_ref=self._receipt(raw, receipt),
                                    failure=final_failure, diagnostics=diagnostics,
                                    response_format_downgraded=response_format_downgraded,
                                    prompt_cache_key_sent=pck_sent)
