"""Shared invariant system-prompt prefix for background role life tasks.

Keeps ``role.state.maintain`` and ``calendar.plan`` byte-identical at the
system-prompt prefix boundary (persona + 【角色稳定档案】 + shared contract)
so consecutive background calls share KV / prompt cache instead of paying cold
prefill on every task switch. Task-specific and mode-specific contracts ride in
``PromptRequest.user_instruction`` (serialized into ``round_guidance``).

Pure ``companion_v2`` module: never imports host packages.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import replace
import re
import threading
import time

from companion_v2.conversation.role_system_prefix import (
    PrefixChannel,
    RolePrefixIdentity,
    RoleSystemPrefixBuilder,
    VolatilePolicy,
    ZoneAPrefixBundle,
    coerce_channel,
)


BACKGROUND_ROLE_WORK_SYSTEM_INSTRUCTION = (
    "本轮是角色后台生活维护任务（状态维护或日程规划），严格保持当前角色人格、稳定档案、世界观与隐私边界。"
    "本轮具体任务规则、字段协议、约束条件与输出格式均位于用户消息的 round_guidance 中，请一并严格遵循且仅输出任务要求的合法 JSON 对象，不写聊天回复。"
)

BACKGROUND_ROLE_WORK_TASK_PROMPT = (
    "保持原人格与稳定档案；按本轮 round_guidance 完成后台角色状态维护或日程规划，仅输出任务要求的 JSON 对象。"
)

BACKGROUND_ROLE_WORK_OUTPUT_NOTE = (
    "本轮是后台角色生活任务（状态维护或日程规划）。严格按 round_guidance 中的字段协议仅输出合法 JSON 对象，不添加 Markdown 围栏、解释或聊天回复。"
)

_BACKGROUND_EXPRESSION_SECTION_RE = re.compile(
    r"(?:\n\n|\n|^)(【(?:回复表达|表达偏好)】[\s\S]*?)(?=\n\n【|\Z)"
)

_BACKGROUND_PREFIX_BUILDER = RoleSystemPrefixBuilder(volatile_policy=VolatilePolicy.WARN)
_MULTI_BLANK_RE = re.compile(r"\n{3,}")
_STICKY_KEY_LOCK = threading.Lock()
_STICKY_KEY_MAX_ENTRIES = 128
_STICKY_KEY_TTL_SECONDS = 3600.0
# Maps (role_key, provider_id) -> (cache_key, is_explicit, updated_monotonic)
_FOREGROUND_STICKY_CACHE_KEYS: OrderedDict[tuple[str, str], tuple[str, bool, float]] = OrderedDict()


def record_foreground_sticky_cache_key(
    role_key: str,
    provider_id: str,
    cache_key: str,
    *,
    is_explicit: bool = False,
    now: float | None = None,
) -> None:
    """Record the active foreground sticky ``prompt_cache_key`` for ``(role_key, provider_id)``.

    Allows cold background tasks (``state-task``, ``journal``, ``growth``,
    ``expression-learn``, ``calendar-plan``) running on the exact same provider
    to route to the same warm KV-Cache replica as foreground chat.
    """
    rk = str(role_key or "").strip()
    pid = str(provider_id or "").strip()
    ck = str(cache_key or "").strip()[:128]
    if not (rk and pid and ck):
        return
    ts = time.monotonic() if now is None else float(now)
    key = (rk, pid)
    with _STICKY_KEY_LOCK:
        _FOREGROUND_STICKY_CACHE_KEYS[key] = (ck, bool(is_explicit), ts)
        _FOREGROUND_STICKY_CACHE_KEYS.move_to_end(key)
        while len(_FOREGROUND_STICKY_CACHE_KEYS) > _STICKY_KEY_MAX_ENTRIES:
            _FOREGROUND_STICKY_CACHE_KEYS.popitem(last=False)


def lookup_foreground_sticky_cache_key(
    role_key: str,
    provider_id: str,
    *,
    ttl_seconds: float = _STICKY_KEY_TTL_SECONDS,
    now: float | None = None,
) -> tuple[str, bool] | None:
    """Return ``(cache_key, is_explicit)`` if a fresh foreground key exists for ``(role_key, provider_id)``."""
    rk = str(role_key or "").strip()
    pid = str(provider_id or "").strip()
    if not (rk and pid):
        return None
    ts = time.monotonic() if now is None else float(now)
    key = (rk, pid)
    with _STICKY_KEY_LOCK:
        entry = _FOREGROUND_STICKY_CACHE_KEYS.get(key)
        if entry is None:
            return None
        ck, is_explicit, updated = entry
        if ttl_seconds > 0 and (ts - updated) > ttl_seconds:
            _FOREGROUND_STICKY_CACHE_KEYS.pop(key, None)
            return None
        _FOREGROUND_STICKY_CACHE_KEYS.move_to_end(key)
        return ck, is_explicit


def clear_foreground_sticky_cache_keys() -> None:
    with _STICKY_KEY_LOCK:
        _FOREGROUND_STICKY_CACHE_KEYS.clear()


def normalize_l0_background_prefix(text: str) -> str:
    """Canonicalize cold L0 background role instructions to eliminate Byte-0 drift.

    Normalizes CRLF/CR line endings, strips leading/trailing whitespace and
    inline ``begin_dialogs`` blocks, trims trailing line spaces, and collapses
    excess blank lines (``\\n{3,}`` -> ``\\n\\n``). Captured foreground
    ``shared_system_prefix`` strings are kept verbatim by callers so prefix
    bytes remain identical to the foreground request.
    """
    if not isinstance(text, str) or not text:
        return ""
    from companion_v2.proactive.cache_sharing import extract_begin_dialogs

    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    normalized, _ = extract_begin_dialogs(normalized)
    lines = [line.rstrip() for line in normalized.split("\n")]
    cleaned = "\n".join(lines).strip()
    return _MULTI_BLANK_RE.sub("\n\n", cleaned)


def get_background_prefix_builder() -> RoleSystemPrefixBuilder:
    """Return the process-wide thread-safe LRU Zone A builder for background channels."""
    return _BACKGROUND_PREFIX_BUILDER


def split_background_role_instruction(role_instruction: str) -> tuple[str, str]:
    """Keep the stable persona + 【角色稳定档案】 prefix identical across background tasks.

    Any trailing 【回复表达】 / 【表达偏好】 block attached to ``role_instruction`` is
    extracted into ``user_instruction`` (``round_guidance``) and leading whitespace /
    inline ``begin_dialogs`` dumps are normalized so all background channels share
    a byte-identical L0 Zone A system prompt prefix.
    """
    if not isinstance(role_instruction, str) or not role_instruction:
        return role_instruction, ""
    extracted: list[str] = []

    def _collect(match: re.Match[str]) -> str:
        block = match.group(1).strip()
        if block:
            extracted.append(block)
        return ""

    working = role_instruction
    if "【回复表达】" in working or "【表达偏好】" in working:
        working = _BACKGROUND_EXPRESSION_SECTION_RE.sub(_collect, working)
    cleaned = normalize_l0_background_prefix(working)
    if not cleaned:
        return normalize_l0_background_prefix(role_instruction), ""
    return cleaned, "\n\n".join(extracted)


def _extract_role_identity_fields(role_binding) -> tuple[str, int]:
    role_ref = getattr(role_binding, "role", None)
    raw_role_id = getattr(role_ref, "subject_id", None) if role_ref is not None else None
    role_id = str(raw_role_id).strip() if isinstance(raw_role_id, str) and raw_role_id.strip() else "role"
    raw_rev = getattr(role_binding, "revision", 0)
    binding_rev = raw_rev if (type(raw_rev) is int and raw_rev >= 0) else 0
    return role_id, binding_rev


def build_background_zone_a(
    role_binding,
    role_instruction: str,
    *,
    builder: RoleSystemPrefixBuilder | None = None,
) -> tuple[ZoneAPrefixBundle | None, str]:
    """Build or reuse the cached Zone A bundle for a background channel.

    Returns ``(bundle, extracted_expression_suffix)``. All six background
    channel families (state maintenance, expression learning, calendar
    planning, proactive judge/compose, and journals) share the exact same
    byte-identical ``bundle.rendered_system_text`` for a given role version.
    """
    if not isinstance(role_instruction, str) or not role_instruction.strip():
        return None, ""
    stable_persona, expression_suffix = split_background_role_instruction(role_instruction)
    if not isinstance(stable_persona, str) or not stable_persona.strip():
        return None, expression_suffix
    role_id, binding_rev = _extract_role_identity_fields(role_binding)
    identity = RolePrefixIdentity.from_content(
        role_id=role_id,
        binding_rev=binding_rev,
        persona_text=stable_persona,
    )
    active_builder = builder if builder is not None else _BACKGROUND_PREFIX_BUILDER
    bundle = active_builder.build_zone_a(identity, persona=stable_persona)
    if not bundle.rendered_system_text:
        return None, expression_suffix
    return bundle, expression_suffix


def apply_background_zone_prefix(
    request,
    *,
    channel: PrefixChannel | str,
    role_instruction: str | None = None,
    builder: RoleSystemPrefixBuilder | None = None,
):
    """Attach the shared Zone A system prefix onto a background ``PromptRequest``.

    Keeps the original ``role_guard_instruction`` intact for role verification,
    moves any stripped expression preference suffix into ``user_instruction``
    (Zone B ``round_guidance``), and never alters an already-attached
    ``shared_system_prefix``.
    """
    coerce_channel(channel)
    if getattr(request, "shared_system_prefix", None):
        return request
    source_instruction = role_instruction if isinstance(role_instruction, str) and role_instruction.strip() else request.role_instruction
    bundle, expression_suffix = build_background_zone_a(
        request.role_binding,
        source_instruction,
        builder=builder,
    )
    if bundle is None or not bundle.rendered_system_text:
        return request
    existing_user_instruction = request.user_instruction or ""
    if expression_suffix and expression_suffix not in existing_user_instruction:
        merged_user_instruction = "\n".join(part for part in (expression_suffix, existing_user_instruction) if part)
    else:
        merged_user_instruction = existing_user_instruction
    guard = request.role_guard_instruction or source_instruction
    return replace(
        request,
        shared_system_prefix=bundle.rendered_system_text,
        user_instruction=merged_user_instruction,
        role_guard_instruction=guard,
    )


__all__ = [
    "BACKGROUND_ROLE_WORK_OUTPUT_NOTE",
    "BACKGROUND_ROLE_WORK_SYSTEM_INSTRUCTION",
    "BACKGROUND_ROLE_WORK_TASK_PROMPT",
    "PrefixChannel",
    "apply_background_zone_prefix",
    "build_background_zone_a",
    "clear_foreground_sticky_cache_keys",
    "get_background_prefix_builder",
    "lookup_foreground_sticky_cache_key",
    "normalize_l0_background_prefix",
    "record_foreground_sticky_cache_key",
    "split_background_role_instruction",
]
