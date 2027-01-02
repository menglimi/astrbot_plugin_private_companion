"""Expose event-scoped V2 owner tools to AstrBot's native tool runner."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Mapping
from copy import copy
from dataclasses import dataclass
import asyncio
import json
import logging
from pathlib import Path
import re
import threading
from typing import Any
from weakref import WeakKeyDictionary

from jsonschema.exceptions import ValidationError
from mcp.types import CallToolResult, ImageContent, TextContent

from astrbot.core.agent.tool import FunctionTool, ToolSet

from companion_v2.agenda.models import AgendaError, AgendaTarget
from companion_v2.capabilities.privacy import group_sensitive_tools_allowed
from companion_v2.conversation.agenda_tools import AgendaRoleSession, TOOL_FIELDS, memo_cursor, resolve_agenda_action
from companion_v2.conversation.interaction_tools import POKE_ACTION, POKE_SPEC
from companion_v2.conversation.media.generated import IMAGE_ACTIONS
from companion_v2.conversation.relay_tools import RELAY_ACTIONS
from companion_v2.conversation.reply_settings import (
    LEAN_PRIVATE_TOOL_GROUPS,
    PRIVATE_TOOL_GROUPS,
    PRIVATE_TOOL_PROFILES,
    private_tool_groups_set,
)
from companion_v2.conversation.tool_discovery import (
    DeferredToolRegistry,
    TOOL_SEARCH_DESCRIPTION,
    TOOL_SEARCH_NAME,
    TOOL_SEARCH_PARAMETERS,
)
from companion_v2.capabilities.privacy import GROUP_SENSITIVE_ACTIONS
from companion_v2.conversation.tool_loop import READ_ACTIONS, consolidated_agenda_specs, specification
from companion_v2.conversation.native_tool_media import native_image_data
from companion_v2.execution.background_research import (
    DELEGATE_RESEARCH_ACTION,
    DELEGATE_RESEARCH_SPEC,
    SUBAGENT_TOOL_LINE,
)

# Shared allow/deny policy for temporary non-whitelisted admin group turns:
# reused identically in catalog construction and execution-time enforcement so
# tool exposure and runtime admission never drift.
_EPHEMERAL_DISALLOWED_GROUP_OWNERS: frozenset[str] = frozenset({
    "authoring",
    "source",
    "behavior",
    "background_research",
})
_EPHEMERAL_DISALLOWED_GROUP_ACTIONS: frozenset[str] = frozenset({
    "group.memory.remember",
    "group.memory.retract",
    "group.behavior.learn",
    "group.behavior.feedback",
    "slang.learn",
    "turn.evidence",
    "reality.camera.observe",
    "content.work.create",
    "content.work.save_candidate",
    DELEGATE_RESEARCH_ACTION,
}) | GROUP_SENSITIVE_ACTIONS
from companion_v2.execution.models import SideEffect, TaskContext, TaskError, digest, encode, require
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import OperationRef, ScopeKind, VersionRef
from companion_v2.model_gateway.models import ToolSpec, portable_tool_schema
from companion_v2.role_work.state.maintenance import KIND as STATE_KIND
from companion_v2.role_work.state.review_appointment import MAX_MINUTES as STATE_REVIEW_MAX_MINUTES
from companion_v2.storage.read_cache import capability_config_epoch_token

from .core_reply import CORE_REPLY_CONTEXT_EXTRA
from .core_reply_capability_dispatch import (
    CAPABILITY_DISPATCH_ACTION,
    consolidate_low_freq_private_tools,
    is_low_freq_private_capability,
    resolve_capability_dispatch_call,
)
from .core_reply_tool_execution import executor_for, supports_native_external
from .fast_toolset import build_fast_toolset, clone_json_value as _clone_json_value


logger = logging.getLogger(__name__)
_UNSET = object()
_STATIC_TOOL_TEMPLATE_LOCK = threading.Lock()
_STATIC_TOOL_TEMPLATE_CACHE: dict[tuple[Any, ...], Any] = {}
_STATIC_TOOL_TEMPLATE_CACHE_MAX = 512
# Platforms whose AstrBot ``send_streaming`` delegates back to ``event.send()``
# (so ``prepare_core_reply_outbound_message`` still runs on the first text bubble).
_SEND_DELEGATING_STREAM_PLATFORMS = frozenset({"aiocqhttp", "discord"})
# Platforms whose AstrBot ``send_streaming`` writes natively without re-entering
# ``event.send()`` (or defaults ``support_streaming_message=True``).
_NATIVE_STREAM_PLATFORMS = frozenset({"webchat", "telegram", "lark", "qq_official", "qqofficial", "dingtalk"})


def _is_unmanaged_native_stream(event, state=None) -> bool:
    """Return True when *event* will deliver an unmanaged native ``STREAMING_RESULT``.

    In AstrBot, ``ResultDecorateStage`` skips ``STREAMING_RESULT`` (running
    hooks only at ``STREAMING_FINISH``), and native streaming adapters such as
    ``webchat`` stream directly without calling ``event.send()``. Any image
    stashed in ``_pending_auto_send_images`` for
    ``prepare_core_reply_outbound_message`` would therefore be silently lost
    unless ``uses_managed_core_stream(event)`` owns downstream delivery.
    """
    if event is None:
        return False
    from .core_reply_segmentation import (
        _host_streaming_response_enabled,
        uses_managed_core_stream,
    )
    if uses_managed_core_stream(event):
        return False

    getter = getattr(event, "get_extra", None)
    live = (getter("action_type") == "live") if callable(getter) else False
    streaming = live
    if not streaming:
        explicit = getter("enable_streaming") if callable(getter) else None
        if explicit is not None:
            streaming = bool(explicit)
        else:
            boundary = state.get("_streaming_boundary") if isinstance(state, Mapping) else None
            if isinstance(boundary, Mapping) and boundary.get("effective_enable_streaming") is not None:
                streaming = bool(boundary["effective_enable_streaming"])
            else:
                astrbot_context = state.get("astrbot_context") if isinstance(state, Mapping) else None
                streaming = _host_streaming_response_enabled(
                    astrbot_context,
                    umo=getattr(event, "unified_msg_origin", None),
                )
    if not streaming:
        return False

    platform_getter = getattr(event, "get_platform_name", None)
    platform = platform_getter() if callable(platform_getter) else None
    if not platform:
        platform = getattr(getattr(event, "platform_meta", None), "name", None)
    platform_name = str(platform or "").strip().lower()
    if platform_name in _SEND_DELEGATING_STREAM_PLATFORMS:
        return False

    meta = getattr(event, "platform_meta", None)
    support_streaming = getattr(meta, "support_streaming_message", None)
    if support_streaming is False:
        return False
    if support_streaming is True:
        return True
    return platform_name in _NATIVE_STREAM_PLATFORMS
_MANIFEST_CACHE_LOCK = threading.Lock()
_MANIFEST_CACHE_BY_APP: WeakKeyDictionary = WeakKeyDictionary()
_MANIFEST_CACHE_MAX_PER_APP = 128


def _manifest_cache_bucket(app, *, create: bool = False):
    for owner in (app, getattr(app, "runtime", None)):
        if owner is None:
            continue
        try:
            bucket = _MANIFEST_CACHE_BY_APP.get(owner)
            if bucket is None and create:
                bucket = {}
                _MANIFEST_CACHE_BY_APP[owner] = bucket
            return bucket
        except TypeError:
            continue
    return None


def _clear_manifest_cache(app) -> None:
    with _MANIFEST_CACHE_LOCK:
        for owner in (app, getattr(app, "runtime", None)):
            if owner is None:
                continue
            try:
                _MANIFEST_CACHE_BY_APP.pop(owner, None)
            except TypeError:
                continue


_COMPILED_TOOL_VALIDATORS_LOCK = threading.Lock()
_COMPILED_TOOL_VALIDATORS: OrderedDict[str, Any] = OrderedDict()
_COMPILED_TOOL_VALIDATORS_MAX = 256


def _get_or_compile_tool_validator(parameters_json: str) -> Any:
    """Compile and cache a ``jsonschema`` validator for one static tool schema string."""
    with _COMPILED_TOOL_VALIDATORS_LOCK:
        cached = _COMPILED_TOOL_VALIDATORS.get(parameters_json)
        if cached is not None:
            _COMPILED_TOOL_VALIDATORS.move_to_end(parameters_json)
            return cached
    from jsonschema.validators import validator_for

    schema = json.loads(parameters_json)
    validator_cls = validator_for(schema)
    validator_cls.check_schema(schema)
    validator = validator_cls(schema)
    with _COMPILED_TOOL_VALIDATORS_LOCK:
        existing = _COMPILED_TOOL_VALIDATORS.get(parameters_json)
        if existing is not None:
            _COMPILED_TOOL_VALIDATORS.move_to_end(parameters_json)
            return existing
        _COMPILED_TOOL_VALIDATORS[parameters_json] = validator
        while len(_COMPILED_TOOL_VALIDATORS) > _COMPILED_TOOL_VALIDATORS_MAX:
            _COMPILED_TOOL_VALIDATORS.popitem(last=False)
    return validator


async def _validate_tool_arguments_async(parameters_json: str, arguments: Any) -> None:
    """Validate tool arguments without blocking the event loop on cold metaschema lookup."""
    with _COMPILED_TOOL_VALIDATORS_LOCK:
        validator = _COMPILED_TOOL_VALIDATORS.get(parameters_json)
        if validator is not None:
            _COMPILED_TOOL_VALIDATORS.move_to_end(parameters_json)
    if validator is None:
        validator = await asyncio.to_thread(_get_or_compile_tool_validator, parameters_json)
    validator.validate(arguments)


def clear_core_reply_tool_caches() -> None:
    """Clear static tool template, manifest, compiled validator, send-tool, and image-access caches."""
    with _STATIC_TOOL_TEMPLATE_LOCK:
        _STATIC_TOOL_TEMPLATE_CACHE.clear()
    with _MANIFEST_CACHE_LOCK:
        _MANIFEST_CACHE_BY_APP.clear()
    with _COMPILED_TOOL_VALIDATORS_LOCK:
        _COMPILED_TOOL_VALIDATORS.clear()
    try:
        from .core_reply_native_send import clear_core_reply_send_tool_cache
        clear_core_reply_send_tool_cache()
    except Exception:
        pass
    try:
        from .image_access import clear_image_access_cache
        clear_image_access_cache()
    except Exception:
        pass
    try:
        from companion_v2.conversation.content.provisioning import clear_content_access_cache
        clear_content_access_cache()
    except Exception:
        pass
    try:
        from .model_route_material import clear_image_configuration_cache
        clear_image_configuration_cache()
    except Exception:
        pass
    try:
        from .dsh.tools import clear_dsh_tool_cache
        clear_dsh_tool_cache()
    except Exception:
        pass
    try:
        from .qq_emoji_react import clear_qq_emoji_react_tool_cache
        clear_qq_emoji_react_tool_cache()
    except Exception:
        pass
    try:
        from .native_extensions.reality.host_tools import clear_reality_tool_caches
        clear_reality_tool_caches()
    except Exception:
        pass
    try:
        from .native_extensions.reality.host_events import clear_reality_reminder_tool_cache
        clear_reality_reminder_tool_cache()
    except Exception:
        pass


MEMORY_READ_ACTIONS = frozenset({
    "memory.query", "memory.legacy.query", "memory.sources", "memory.operation.get", "memory.query.status",
})
GROUP_READ_ACTIONS = frozenset({"group.memory.query", "group.memory.legacy.query", "group.memory.operation"})

GROUP_STAY_SILENT_ACTION = "group.stay_silent"
GROUP_STAY_SILENT_SPEC = ToolSpec(
    action=GROUP_STAY_SILENT_ACTION,
    description=(
        "在群聊里觉得这轮其实没必要开口、话题与自己无关或保持安静更自然时，主动选择沉默不发言。"
        "调用后会直接中止本轮群聊发送，调用后不要再输出任何回复文本。"
    ),
    parameters_json=json.dumps({
        "type": "object",
        "properties": {
            "reason": {
                "type": "string",
                "description": "简短说明本轮选择保持安静的原因（可选）。",
                "maxLength": 120,
            },
        },
        "additionalProperties": False,
    }, ensure_ascii=False),
)

# Stable window-level manifests.  The order is part of the cached tool prefix:
# append new actions at the end and bump TOOL_MANIFEST_VERSION when the schema
# changes, never splice a tool in because one message looks special.
TOOL_MANIFEST_VERSION = "2026-12-16.2"
LEAN_GROUP_TOOL_ORDER = ("group.participation.choose", "group.memory.query",
                         "group.memory.remember", "acquaintance.recall",
                         "reaction.search", "slang.search", "group.people", "group.behavior.learn",
                         DELEGATE_RESEARCH_ACTION, GROUP_STAY_SILENT_ACTION)
LEAN_GROUP_ACTIONS = frozenset(LEAN_GROUP_TOOL_ORDER)
LEAN_PRESERVED_HOST_TOOLS = frozenset({"astr_kb_search"})
LEAN_PRESERVED_HOST_TOOL_EXACT = frozenset({
    "astr_kb_search",
    "recall_long_term_memory",
    "memorize_long_term_memory",
    "forget_long_term_memory",
    "search_memory",
    "memory_search",
    "web_search",
    "web_fetch",
    "fetch_url",
    "fetch_web_page",
})
LEAN_PRESERVED_HOST_TOOL_PREFIXES = (
    "memory_companion_",
    "livingmemory_",
    "lmem_",
    "web_search_",
    "web_fetch_",
    "tavily_",
    "bsk_session",
    "bsk_page",
    "bsk_inspect",
    "game_companion_",
)


def is_lean_preserved_host_tool(name: object) -> bool:
    """Preserve KB, external memory, and read-only web search/fetch host tools in lean mode."""
    if not isinstance(name, str):
        return False
    cleaned = name.strip()
    if not cleaned:
        return False
    lowered = cleaned.casefold()
    if cleaned in LEAN_PRESERVED_HOST_TOOLS or lowered in LEAN_PRESERVED_HOST_TOOL_EXACT:
        return True
    if any(lowered.startswith(prefix) for prefix in LEAN_PRESERVED_HOST_TOOL_PREFIXES):
        return True
    if "fetch_web" in lowered or "web_search" in lowered:
        return True
    return False
STANDARD_GROUP_ACTIONS = LEAN_GROUP_ACTIONS | frozenset((
    "group.behavior.feedback", "slang.learn", "turn.evidence",
    POKE_ACTION))
LEAN_GROUP_INSTRUCTION = ("【群聊精简工具】本轮工具集固定且很小。决定接话时直接写出回复，不要先调用 "
    "group.participation.choose；只有决定旁听或等待时才调用 choose(mode=skip)。"
    "不要因为缺少某个工具就声称无法回应，先用自然语言把当前能说的说完。")
LEAN_GROUP_SETTLED_INSTRUCTION = (
    "【群聊精简工具】本轮工具集固定且很小，群聊准入已由前置判断完成，直接用自然语言回复即可。"
    "不要因为缺少某个工具就声称无法回应，先用自然语言把当前能说的说完。"
)
KB_TOOL_INSTRUCTION = (
    "需要查设定、文档、作品剧情、百科等知识库资料时，调用 astr_kb_search 并传入简短关键词；"
    "回忆与当前对话者的私人往事、偏好或群内历史发言时，使用记忆相关工具，不要混用。"
)
PRIVATE_EVIDENCE_GROUPS = frozenset(("memory", "calendar", "records"))


def resolve_group_max_tool_steps(prepared: Mapping[str, Any] | None, config: object = None) -> int:
    """Resolve optional soft per-turn tool-step cap strictly for group chats.

    Returns ``0`` (follow AstrBot's global limit) for private chats, subagents,
    or whenever the user left ``runtime.group_max_tool_steps`` at ``0``.
    """
    if not isinstance(prepared, Mapping) or prepared.get("channel") != "group":
        return 0
    if "group_max_tool_steps" in prepared:
        raw = prepared.get("group_max_tool_steps")
        if type(raw) is int and not isinstance(raw, bool) and raw > 0:
            from .settings import GROUP_MAX_TOOL_STEPS_MAX
            return min(raw, GROUP_MAX_TOOL_STEPS_MAX)
        return 0
    if config is not None:
        from .settings import read_group_max_tool_steps
        return read_group_max_tool_steps(config)
    return 0


def private_tool_group(owner: str, action: str) -> str:
    """Map one private-chat Companion tool to its functional group."""
    if owner == "evidence":
        return "evidence"
    if owner == "agenda":
        return "agenda"
    if owner in ("calendar", "state_review", "contact_pause"):
        return "calendar"
    if owner in ("memory", "background_research"):
        return "memory"
    if owner in ("source", "growth", "relationships", "timeline", "acquaintance", "bookshelf"):
        return "records"
    if owner in ("interaction", "semantic", "weather", "news", "self_profile"):
        return "interaction"
    if owner == "diagnostics":
        return "diagnostics"
    if action in RELAY_ACTIONS:
        return "relay"
    if action in IMAGE_ACTIONS:
        return "media"
    return "extensions"


_FULL_PRIVATE_CATALOG_PROFILES = ("full", "on_demand")
_PRIVATE_DISCOVERY_INSTRUCTION = (
    "需要未列出的陪伴工具（如查记录、生图、转达、诊断或扩展功能）时，先用 companion_tool_search "
    "传 query 检索工具名或用途，已知名称时传 limit=1。按结果中的参数说明，再用同一工具传 "
    "invoke_name 和 invoke_arguments 执行。检索结果只是说明，以执行回执为准。"
)


def private_tool_manifest(offered, profile: str, groups=PRIVATE_TOOL_GROUPS):
    """Return the fixed private-chat Companion tool manifest for one profile.

    ``full`` and ``on_demand`` authorize the complete catalogue.  ``lean`` keeps core companion
    groups (agenda, calendar, memory, interaction).  ``custom`` keeps only the
    configured functional groups.  ``none`` removes all Companion tools while
    leaving host/persona-card tools intact.  The output is sorted canonically by
    native tool name so ``tools_hash`` stays invariant across turns.
    """
    if profile not in PRIVATE_TOOL_PROFILES or profile in _FULL_PRIVATE_CATALOG_PROFILES:
        return tuple(offered)
    if profile == "none":
        return ()
    if profile == "lean":
        enabled = LEAN_PRIVATE_TOOL_GROUPS
    else:
        try:
            enabled = private_tool_groups_set(groups)
        except Exception:
            enabled = PRIVATE_TOOL_GROUPS
    include_evidence = bool(enabled & PRIVATE_EVIDENCE_GROUPS)
    filtered, seen = [], set()
    for item in offered:
        action = item.spec.action
        if action in seen:
            continue
        group = private_tool_group(item.owner, action)
        if group == "evidence":
            if not include_evidence:
                continue
        elif group not in enabled:
            continue
        seen.add(action)
        filtered.append(item)
    filtered.sort(key=lambda item: native_tool_name(item.spec.action))
    return tuple(filtered)


def group_tool_manifest(offered, profile, *, allow_camera=False, allow_self_profile=False):
    """Return the fixed group manifest for one window-level profile.

    ``full`` keeps the ordinary catalogue.  ``lean`` and ``standard`` filter to
    the same ordered allowlist on every turn, so the provider's cached tool
    prefix does not change when a message happens to carry an image, mention,
    or a different group speaker.  ``allow_camera`` and ``allow_self_profile``
    reflect window/role opt-in availability; execution-time admission strictly
    enforces core-admin access.
    """
    if profile not in ("lean", "standard"):
        return tuple(offered)
    allowed = LEAN_GROUP_ACTIONS if profile == "lean" else STANDARD_GROUP_ACTIONS
    if allow_camera:
        allowed = allowed | {"reality.camera.observe"}
    if allow_self_profile:
        allowed = allowed | {SELF_PROFILE_ACTION}
    order = {action: index for index, action in enumerate(LEAN_GROUP_TOOL_ORDER)}
    if allow_camera:
        order["reality.camera.observe"] = len(order)
    if allow_self_profile:
        order[SELF_PROFILE_ACTION] = len(order)
    filtered, seen = [], set()
    for item in offered:
        action = item.spec.action
        if action not in allowed or action in seen:
            continue
        seen.add(action)
        filtered.append(item)
    filtered.sort(key=lambda item: order.get(item.spec.action, len(order)))
    return tuple(filtered)

TOOL_INSTRUCTION = """陪伴工具作用于当前会话与角色，日常聊天可直接回应，需要行动时再调用。工具材料供参考，按实际结果说明：查不到不证明从未发生；unknown 表示结果暂未确认，既不证明成功，也不证明失败或保存丢失。自然说明尚未确认，不编造已经拍好、生成后丢失等过程，也不更换调用编号或引导用户重做同一未知操作。只能用该能力提供的查询方式核对，其他工具查不到不能改变原操作状态。提醒登记不代表平台发送。
证据句柄用于工具，当前消息需作为证据时先调用 turn.evidence；记忆提议引用本轮提供的真实句柄。来源通常不打断聊天，被追问时再自然说明。
对方接受刚提出的具体游戏、共处或通话邀请时，调用当前开放的对应工具创建或接续活动，以成功结果为准并给出完整房间链接，不用口头报坐标代替真实对局。不编链接，不在入口未就绪或工具未开放时声称已建房、开局或拨通。
按完整本轮原话分清双方先手与颜色，已被更正的旧选择不沿用。human_side 是用户方：五子棋中“你执黑”“你先下”或点名角色“黑先”表示角色黑、用户白，human_side=white；“我执黑”“我先下”才是 human_side=black。
access_scope=same_device 的链接仅供运行 AstrBot 的电脑使用；public_access=unavailable 表示公网入口未就绪，不能把本机链接说成手机或外网入口。
想戳一戳/拍一拍对方或群友时（对方要求或兴之所至皆可），调用 interaction.poke（群聊填 target 不猜同名，私聊可省；times=1..30 按对方要求或你此刻真实性格与心情自主决定戳几下）。别只用文字假装已经戳过；结合返回的 delivered_times 自然回应，结果未知时如实说明，不重复调用。"""
GROUP_PEOPLE_ACTION = "group.people"
GROUP_PEOPLE_SPEC = ToolSpec(
    GROUP_PEOPLE_ACTION,
    "只读查询当前群成员名录与本群公开熟人（仅作用于当前群，不含私聊关系）："
    "action=summary查群人数/群主管理；regulars查本群熟人；search按昵称/群名片/别名/头衔/账号搜人；"
    "member查单人在群状态与公开印象；list按角色或状态筛选分页列表。",
    encode({
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["summary", "regulars", "search", "member", "list"],
                "description": "查询动作类型。",
            },
            "filter": {
                "type": "string",
                "enum": ["muted", "titled", "recent_joined", "recent_active", "inactive", "bots", "known_only"],
                "description": "可选成员状态筛选。",
            },
            "fresh": {
                "type": "boolean",
                "description": "是否请求刷新实时名录缓存（受15秒冷却保护）。",
            },
            "limit": {
                "type": "integer",
                "minimum": 1,
                "maximum": 25,
                "description": "每页最多返回条数（默认15，上限25）。",
            },
            "offset": {
                "type": "integer",
                "minimum": 0,
                "maximum": 10000,
                "description": "分页偏移量。",
            },
            "query": {
                "type": "string",
                "maxLength": 64,
                "description": "search或member动作的关键词（名片/昵称/曾用名/头衔/账号）。",
            },
            "role": {
                "type": "string",
                "enum": ["owner", "admin", "staff", "member"],
                "description": "可选角色筛选。",
            },
            "sort": {
                "type": "string",
                "enum": ["familiarity", "recent_active", "join_time", "role"],
                "description": "可选排序方式。",
            },
            "user_id": {
                "type": "string",
                "maxLength": 64,
                "description": "member动作的精确成员账号（支持O(1)实时探针）。",
            },
        },
        "required": ["action"],
        "additionalProperties": False,
    }),
)

EVIDENCE_SPEC = ToolSpec("turn.evidence", "读取本轮已认证发言的证据句柄，供记忆、日历、成长和关系提案使用。",
                        encode({"type": "object", "properties": {}, "additionalProperties": False}))

SELF_PROFILE_ACTION = "self_profile.update"
SELF_PROFILE_SPEC = ToolSpec(
    SELF_PROFILE_ACTION,
    "主动更新角色自己的 QQ 头像、个性签名、QQ 昵称或某群群名片（需主人开启对应自主开关）。"
    "换头像可自由选用头像衣橱（wardrobe）、自拍生图（selfie）或对话中共同挑中的图（user_image）。",
    encode({
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["avatar", "signature", "nickname", "group_card"]},
            "value": {"type": "string", "minLength": 1, "maxLength": 2048,
                      "description": "新头像文件/URL、新签名、新昵称或新群名片"},
            "source_kind": {"type": "string", "enum": ["wardrobe", "selfie", "user_image"]},
            "group_id": {"type": "string", "maxLength": 64,
                         "description": "仅 action=group_card 时填写目标群号"},
            "reason": {"type": "string", "maxLength": 180,
                       "description": "简短说明想换资料的心境或契机"},
        },
        "required": ["action", "value"],
        "additionalProperties": False,
    }),
)

PHONE_QUEUED_NEXT_STEP = (
    "这次登记还没有返回新画面或查询结果。本轮对手机请求只用角色口吻简短回应已接到请求，到此为止。"
    "后台会另发结果。不要续写执行过程、推测配送进度或仿写后台回执。"
)
PHONE_TASK_INSTRUCTION = (
    "调用 phone.task.start 时，目标要保留用户交办的全部细节，包括数量、规格、配送方式、红包和优惠条件、明确要求填写的备注和停止条件。"
    "用户交办手机操作或调整当前订单时，先调用此工具，再根据回执回复。"
    "同一私聊正在执行任务时，对方补充条件、改选目标，或确认刚商定的替代方案，使用 revise_current=true 更新原任务。"
    "把新目标、明确排除项和仍有效的原要求写全。只在从当前结账页或其选项弹层接续时同时设置 resume_checkout=true。"
    "问你上次的手机任务做到哪一步时，只引用那次真实回执，有时间记录就注明。"
    "「看看送餐进度」「查一下物流」要打开应用查最新状态，用 phone.task.start 新建普通查询，"
    "shopping=false，省略所有接续和修改参数。旧订单信息只用于定位，goal 写明只查询，不下单、不付款。"
    "工具返回 phone_busy 时只解释当前占用，避免同一轮重复登记或承诺继续重试。"
    "phone_revision_unavailable 表示当前私聊已没有待改任务。phone_checkout_in_progress 表示需要先核对原订单的付款结果。"
    "上次因步数用完、视觉判断失败或付款前复核未通过而中断，只有对方明确要求继续原任务时才设置 continue_previous=true。"
    "此时 goal 可填「继续」。查配送状态是新任务，省略 continue_previous。"
    "只说「继续」不代表确认支付。结账暂停后补充「改一对一配送」「记得用红包」等要求时，设置 resume_checkout=true，"
    "保留原订单和最新要求。结账设置改动后会重新核对。若新回执请求确认，用户可单独回复「确认支付」。"
    "单独要求唤醒手机或解锁时，登记普通手机任务，shopping 和 resume_checkout 都设为 false。"
    "若工具返回 phone_checkout_unavailable，说明当前私聊没有可接续订单，按回执准确回应。"
    "收到「点击极速支付」等说法时，按现有结账和确认状态处理；需要新回执时先接续订单，只有后台回执能确认是否实际支付。"
    "只有收到 state=queued 才能说已登记或已接续。state=failed、effect=none 表示登记失败，"
    "按 reason 和 next_step 说明卡点，避免回复「这就继续」「稍等」或承诺后台会重试。"
    "state=queued 时，effect=committed 和 payload.state=active 仅表示登记成功，payload.goal 是待办。"
    "这轮只简短确认收到手机请求，结果由后台另发。读屏失败就说明本次未查到，不能用历史回执补全当前状态。"
)
def _phone_statically_configured(phone, context) -> bool:
    """Return True when phone tools belong to this private window's static manifest.

    Uses only static role/window configuration (never live device/heartbeat
    availability) so ``companion_v2_phone_screen_read`` (``phone.screen.read``)
    and ``companion_v2_phone_task_start`` (``phone.task.start``) stay statically
    registered and never bust provider KV-Cache ``tools_hash`` when a device
    locks or disconnects (desktop ``screen.capture`` is already statically
    registered via ``external.catalog_for()``).
    """
    if phone is None or context is None:
        return False
    scope = getattr(context, "scope", None)
    if getattr(scope, "kind", None) is not ScopeKind.PRIVATE:
        return False
    static_checker = getattr(phone, "statically_configured", None)
    if callable(static_checker):
        try:
            return bool(static_checker(context))
        except Exception:
            return False
    settings_reader = getattr(phone, "settings", None)
    if callable(settings_reader):
        try:
            cfg = settings_reader(context)
            return bool(getattr(cfg, "enabled", False) and cfg.permits(context))
        except Exception:
            return False
    return True


PHONE_TASK_SPEC = ToolSpec(
    "phone.task.start",
    "登记当前私聊交办的手机任务，由后台逐步执行。登记回执为 queued。"
    "查最新配送或物流用新的普通查询，shopping=false，省略接续和修改参数。"
    "点餐、购买等任务用 shopping=true，付款按角色的付款确认方式处理。用户要求先确认时写入 goal。"
    "继续中断的原任务用 continue_previous=true。修改仍在执行的任务用 revise_current=true。"
    "仅从当前结账页接续时设置 resume_checkout=true。",
    encode({"type": "object", "properties": {
        "goal": {"type": "string", "minLength": 1, "maxLength": 500,
                 "description": "写成可验证的目标，保留用户指定的应用、商家、商品、数量、规格、配送方式、红包和优惠条件、备注和停止条件。重复交办同一件事时，将本轮新增要求合并到之前的目标。"},
        "delay_minutes": {"type": "integer", "minimum": 0, "maximum": 1440,
                          "description": "多少分钟后开始第一步；0 表示下一个空闲回合。"},
        "max_steps": {"type": "integer", "minimum": 1, "maximum": 20,
                      "description": "最多允许几步操作，默认按手机配置（最多 20 步）。"},
        "shopping": {"type": "boolean", "description": "用户交办点餐、购物或其他涉及付款的任务时设为 true。"},
        "continue_previous": {"type": "boolean", "description": "仅要求接续本私聊上次中断的任务时设为 true。沿用原目标，重新核对画面。"},
        "revise_current": {"type": "boolean", "description": "修改本私聊正在执行或待确认的同一手机任务时设为 true。goal 填更新后的完整要求。"},
        "resume_checkout": {"type": "boolean", "description": "从现有结账页或配送、红包等结账选项接续时设为 true。导航或更换商家时按新目标继续。"},
    }, "required": ["goal"], "additionalProperties": False}))
PHONE_SCREEN_ACTION = "phone.screen.read"
PHONE_SCREEN_INSTRUCTION = (
    "用户问 Android 手机上当前显示什么、App 是否已打开或页面写了什么时，调用 phone.screen.read。"
    "question 保留用户原问题。只在用户明确询问当前手机画面时使用。工具返回 queued 表示已排队等待观察，"
    "后台会把画面解读发回当前私聊。按回执说明结果，别用桌面屏幕或旧的手机场景摘要替代当前画面。"
)
PHONE_SCREEN_SPEC = ToolSpec(
    PHONE_SCREEN_ACTION, "只读查看当前 Android 手机屏幕，根据截图回答用户的问题。无点击或页面切换。"
    "结果由后台发送到原私聊。",
    encode({"type": "object", "properties": {
        "question": {"type": "string", "minLength": 1, "maxLength": 500, "description": "用户对手机当前画面的具体问题。"},
    }, "required": ["question"], "additionalProperties": False}))

CONTACT_PAUSE_SPEC = ToolSpec(
    "pause_proactive_contact",
    "在私聊中明确约好先别主动打扰时，随本次回复设置或改期。等对方回来找你用 until_message，"
    "约好具体时间后再聊用 until_time。到时恢复正常调度，已预约的提醒照常。"
    "对方只是去忙、允许随时联系或只想搁置某个话题时，照常聊天。"
    "用 status 查看约定，对方明确提前结束暂停时用 cancel。只管理这个私聊里的约定。",
    encode({"type": "object", "properties": {
        "action": {"type": "string", "enum": ["until_message", "until_time", "status", "cancel"]},
        "until": {"type": "string", "description": "仅 until_time 提供，按约定时区填写带偏移的 ISO 8601 日期时间。"},
    }, "required": ["action"], "additionalProperties": False}))


STATE_REVIEW_SPEC = ToolSpec(
    "schedule_state_review",
    "预约一次你自己的状态复核。确实想晚点根据当时情况再看看自己的心情、精力或睡意时，用 set 设置或改期。"
    "用 cancel 取消，用 status 查看当前预约。成功回执给出具体本地时间。"
    "预约只安排后台评估，不会主动给用户发提醒。用户在说自己的心情或困意时，自然回应即可。",
    encode({"type": "object", "properties": {
        "action": {"type": "string", "enum": ["set", "cancel", "status"]},
        "after_minutes": {"type": "integer", "minimum": 1, "maximum": STATE_REVIEW_MAX_MINUTES,
                          "description": "仅 set 提供，表示从现在到复核的分钟数。"},
    }, "required": ["action"], "additionalProperties": False}))


_GROUP_ADMIN_DENIAL_REASONS = {
    "screen_scope_denied": "桌面截屏在群聊中只允许核心管理员使用，本次操作已拒绝。",
    "reality_camera_private_required": "摄像头观察在群聊中只允许核心管理员使用，本次操作已拒绝。",
    "reality_admin_only": "该现实能力在群聊中只允许核心管理员使用，本次操作已拒绝。",
}


def native_tool_name(action: str) -> str:
    name = "companion_v2_" + re.sub(r"[^a-zA-Z0-9_]", "_", action)
    return name if len(name) <= 64 else name[:47] + "_" + digest(action)[:16]


def _field(prepared, name, default=None):
    return prepared.get(name, default) if isinstance(prepared, Mapping) else getattr(prepared, name, default)


_DEFERRED_TOOL_INVOKE_NAME = "astrbot_invoke_tool"


def unwrap_deferred_tool_call(name, arguments):
    """Unwrap AstrBot or Companion deferred tool proxy calls into (target_name, target_args)."""
    name, arguments = _unwrap_search_call(name, arguments)
    # Folded diagnostics still need the original assistant call ID for replay.
    # Dispatch authorization and target schema validation stay in session.call.
    if name == native_tool_name(CAPABILITY_DISPATCH_ACTION) and isinstance(arguments, Mapping):
        action = arguments.get("action")
        inner = arguments.get("arguments", {})
        if is_low_freq_private_capability(action) and isinstance(inner, Mapping):
            return native_tool_name(action), dict(inner)
    return name, arguments


def _unwrap_search_call(name, arguments):
    if name not in (_DEFERRED_TOOL_INVOKE_NAME, TOOL_SEARCH_NAME):
        return name, arguments
    parsed_outer = arguments
    if isinstance(parsed_outer, str):
        stripped_outer = parsed_outer.strip()
        if not stripped_outer:
            return name, arguments
        try:
            parsed_outer = json.loads(stripped_outer)
        except (TypeError, ValueError):
            return name, arguments
    if not isinstance(parsed_outer, Mapping):
        return name, arguments
    if name == TOOL_SEARCH_NAME:
        raw_target = parsed_outer.get("invoke_name")
        raw_target_args = parsed_outer.get("invoke_arguments")
    else:
        raw_target = parsed_outer.get("name")
        raw_target_args = parsed_outer.get("arguments")
    if not isinstance(raw_target, str) or not raw_target.strip():
        return name, arguments
    if raw_target_args is None:
        parsed_inner: Any = {}
    elif isinstance(raw_target_args, str):
        stripped_inner = raw_target_args.strip()
        if not stripped_inner:
            parsed_inner = {}
        else:
            try:
                parsed_inner = json.loads(stripped_inner)
            except (TypeError, ValueError):
                return name, arguments
    elif isinstance(raw_target_args, Mapping):
        parsed_inner = dict(raw_target_args)
    else:
        return name, arguments
    if not isinstance(parsed_inner, dict):
        return name, arguments
    return raw_target.strip(), parsed_inner


def native_call_id(wrapper, action, arguments):
    """Use the actual assistant tool call, never a model-supplied routing field."""
    event = getattr(getattr(wrapper, "context", None), "event", None)
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA) if event is not None else None
    session = state.get("_tool_session") if isinstance(state, dict) else None
    if isinstance(session, CoreReplyToolSession) and session.native_run_context is not None:
        if session.native_run_context is not wrapper:
            raise TaskError("core_tool_runner_mismatch", "tool execution belongs to another native runner")
        matching = [call for call in session.native_calls
                    if call["name"] == native_tool_name(action) and call["arguments"] == arguments]
        if matching:
            selected = next((call for call in matching if not call["used"]), matching[0])
            selected["used"] = True
            return selected["id"]
        raise TaskError("core_tool_call_missing", "the native runner did not request this operation")
    messages = getattr(wrapper, "messages", ())
    completed = {_field(message, "tool_call_id") for message in messages if _field(message, "role") == "tool"}
    for message in reversed(messages):
        if _field(message, "role") != "assistant":
            continue
        matches = []
        for call in _field(message, "tool_calls", ()) or ():
            function = _field(call, "function")
            call_name = _field(function, "name")
            raw_arguments = _field(function, "arguments")
            try:
                requested = (
                    dict(raw_arguments)
                    if isinstance(raw_arguments, Mapping)
                    else json.loads(raw_arguments or "{}")
                )
            except (TypeError, ValueError):
                continue
            resolved_name, resolved_requested = unwrap_deferred_tool_call(call_name, requested)
            if resolved_name != native_tool_name(action):
                continue
            identifier = _field(call, "id")
            if resolved_requested == arguments and isinstance(identifier, str) and identifier:
                matches.append(identifier)
        if matches:
            return next((identifier for identifier in matches if identifier not in completed), matches[0])
    raise TaskError("core_tool_call_missing", "an operation requires the actual native assistant tool call")


def observe_core_tool_calls(event, response, run_context):
    """Freeze the actual dispatch response before AstrBot executes its tools.

    AstrBot appends the assistant tool message after executing the batch. The
    host observer therefore supplies this response at the native dispatch point.
    The copy lives only on this admitted event and never enters telemetry.
    """
    if (getattr(response, "is_chunk", False)
            or getattr(getattr(run_context, "context", None), "event", None) is not event):
        return False
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    session = state.get("_tool_session") if isinstance(state, dict) else None
    if not isinstance(session, CoreReplyToolSession):
        return False
    session.assert_current()
    if session.native_response is response and session.native_run_context is run_context:
        return True
    calls = []
    for name, arguments, identifier in zip(getattr(response, "tools_call_name", ()) or (),
                                         getattr(response, "tools_call_args", ()) or (),
                                         getattr(response, "tools_call_ids", ()) or ()):
        if not isinstance(identifier, str) or not identifier:
            continue
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments) if arguments.strip() else {}
            except (TypeError, ValueError):
                continue
        arguments = {} if arguments is None else arguments
        if not isinstance(arguments, dict):
            continue
        resolved_name, resolved_arguments = unwrap_deferred_tool_call(name, arguments)
        if not isinstance(resolved_arguments, dict):
            continue
        calls.append({"name": resolved_name, "arguments": json.loads(encode(resolved_arguments)),
                      "id": identifier, "used": False})
    session.native_response, session.native_run_context = response, run_context
    session.native_calls = calls
    return True


@dataclass(frozen=True)
class _OfferedTool:
    spec: Any
    owner: str


class CoreReplyFunctionTool(FunctionTool):
    def __init__(self, session, offered, *, image_values=None):
        name, description, parameters, fixed_prompt_guided = self._resolved_schema(
            session, offered, image_values=image_values,
        )
        # Final gate for this request's declarations: the image contract above
        # rewrites parameters, and only what is handed to AstrBot reaches a
        # provider client.
        super().__init__(name=name, description=description, parameters=parameters)
        self._session, self._action = session, offered.spec.action
        self._fixed_prompt_guided = fixed_prompt_guided

    @staticmethod
    def _reference_limit(session, action: str):
        if action != "image.edit":
            return None
        try:
            from .model_route_material import image_edit_reference_limit
            return image_edit_reference_limit(
                getattr(session.application, "native_tool_port", None))
        except Exception:
            return None

    @staticmethod
    def _effective_image_values(session, image_values):
        return image_values if image_values is not None else getattr(session, "_image_tool_values", None)

    @staticmethod
    def _image_values_cache_key(action: str, image_values):
        if action not in IMAGE_ACTIONS or image_values is None:
            return None
        try:
            return json.dumps(image_values, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
        except (TypeError, ValueError):
            return id(image_values)

    @classmethod
    def _resolved_schema(cls, session, offered, *, image_values=None):
        from .core_reply_image_prompt import core_image_tool_contract, fixed_prompt_guidance
        action = offered.spec.action
        reference_limit = cls._reference_limit(session, action)
        effective_values = cls._effective_image_values(session, image_values)
        description, parameters = core_image_tool_contract(
            action, offered.spec.description,
            json.loads(offered.spec.parameters_json),
            reference_limit=reference_limit,
            image_values=effective_values,
        )
        if action in ("image.generate", "image.edit"):
            props = parameters.get("properties")
            if isinstance(props, dict) and "caption" not in props:
                props["caption"] = {
                    "type": "string",
                    "description": (
                        "可选：附在成图同一气泡里的简短自然配文（群聊自动随图和引用一并发出，"
                        "避免图文分离；留空则仅发图并在后续回复配文）。"
                    ),
                }
        portable_params = portable_tool_schema(parameters)
        fixed_prompt_guided = bool(
            effective_values and effective_values.get("fixed_prompt_mode") == "guide"
            and "prompt" in parameters.get("properties", {})
            and fixed_prompt_guidance(action, effective_values)
        )
        return native_tool_name(action), description, portable_params, fixed_prompt_guided

    @classmethod
    def bind_cached(cls, session, offered, *, image_values=None) -> "CoreReplyFunctionTool":
        """Clone a cached Pydantic-validated tool prototype and bind only this turn's session."""
        action = offered.spec.action
        reference_limit = cls._reference_limit(session, action)
        effective_values = cls._effective_image_values(session, image_values)
        values_key = cls._image_values_cache_key(action, effective_values)
        cache_key = (
            action,
            offered.spec.description,
            offered.spec.parameters_json,
            reference_limit,
            values_key,
        )
        with _STATIC_TOOL_TEMPLATE_LOCK:
            prototype = _STATIC_TOOL_TEMPLATE_CACHE.get(cache_key)
        if prototype is None:
            name, description, parameters, fixed_prompt_guided = cls._resolved_schema(
                session, offered, image_values=effective_values,
            )
            prototype = object.__new__(cls)
            FunctionTool.__init__(prototype, name=name, description=description, parameters=parameters)
            prototype._session = None
            prototype._action = action
            prototype._fixed_prompt_guided = fixed_prompt_guided
            with _STATIC_TOOL_TEMPLATE_LOCK:
                if len(_STATIC_TOOL_TEMPLATE_CACHE) >= _STATIC_TOOL_TEMPLATE_CACHE_MAX:
                    oldest = next(iter(_STATIC_TOOL_TEMPLATE_CACHE))
                    _STATIC_TOOL_TEMPLATE_CACHE.pop(oldest, None)
                _STATIC_TOOL_TEMPLATE_CACHE[cache_key] = prototype
        bound = copy(prototype)
        bound.parameters = _clone_json_value(prototype.parameters)
        bound._session = session
        bound._action = action
        bound._fixed_prompt_guided = prototype._fixed_prompt_guided
        return bound

    async def call(self, context, **kwargs):
        if self._fixed_prompt_guided:
            return await self._session.call(self._action, context, kwargs, fixed_prompt_guided=True)
        return await self._session.call(self._action, context, kwargs)


class CoreReplyToolSession:
    """Bind tools to the admitted native event without creating a reply batch."""

    def __init__(self, event, state, application):
        self.event, self.state, self.application = event, state, application
        self.prepared = state["prepared"]
        self._catalog_cache = {}
        self.context = _field(self.prepared, "context")
        if not isinstance(self.context, TaskContext) or not callable(state.get("authorize")):
            raise TaskError("core_tool_context_invalid", "core tools require the admitted event context")
        self.turn_id = "core-reply:" + digest([self.context.key, _field(self.prepared, "event_id")])
        profile = _field(self.prepared, "group_tool_profile", "full")
        self.group_tool_profile = profile if profile in ("lean", "standard", "full") else "full"
        private_profile = _field(self.prepared, "private_tool_profile", "full")
        self.private_tool_profile = private_profile if private_profile in PRIVATE_TOOL_PROFILES else "full"
        raw_private_groups = _field(self.prepared, "private_tool_groups", PRIVATE_TOOL_GROUPS)
        try:
            self.private_tool_groups = private_tool_groups_set(raw_private_groups)
        except Exception:
            self.private_tool_groups = PRIVATE_TOOL_GROUPS
        self.native_response = self.native_run_context = None
        self.native_calls = []
        from .core_reply_media import frozen_image_locators
        self.image_locators = frozen_image_locators(event, include_recent=True)
        semantic = getattr(application.tools, "semantic", None)
        original = _field(self.prepared, "native_input")
        decision = _field(self.prepared, "group_capability_decision")
        self._persist_group_dir = bool(
            decision is None or getattr(decision, "persist_in_group_directory", True)
        )
        if semantic is not None and original is not None and self._persist_group_dir:
            try:
                semantic.reaction_preferences.prepare_native(
                    self.context, self.turn_id,
                    event_id=original.event_id, text=original.text, at=original.at,
                    defer_feedback=True,
                )
            except TypeError:
                semantic.reaction_preferences.prepare_native(
                    self.context, self.turn_id,
                    event_id=original.event_id, text=original.text, at=original.at,
                )

    def _legacy_agenda_allowed(self, action: str) -> bool:
        if self.context.scope.kind is not ScopeKind.PRIVATE:
            return False
        app = self.application
        if not getattr(app.tools, "agenda", False):
            return False
        if self.private_tool_profile == "none":
            return False
        if self.private_tool_profile == "custom" and "agenda" not in self.private_tool_groups:
            return False
        return app.agenda.policy.feature_access(
            self.context.actor, scope=self.context.scope,
            action=action, observed_at=app.tasks.now(),
        ).is_success

    def _omit_group_participation_choose(self) -> bool:
        """Omit group.participation.choose strictly from static window pre-gate config.

        Never depends on per-turn outcomes (@mention, image-request protection,
        or transient Laya failures) so ``tools_hash`` remains invariant across
        turns in a group and preserves KV-Cache prefixes.
        """
        return self._group_pre_gate_configured()

    def _group_pre_gate_configured(self) -> bool:
        """Window-level static check for whether a group pre-gate handles admission."""
        if self.context.scope.kind is not ScopeKind.GROUP:
            return False
        from .core_reply_decision import group_admission_pre_gate_active
        return group_admission_pre_gate_active(self.application, self.context)

    def _prefer_memory_companion_enabled(self) -> bool:
        if _field(self.prepared, "prefer_memory_companion_memory") is True:
            return True
        for holder in (getattr(self.application, "config", None), getattr(self.application, "settings", None)):
            if isinstance(holder, Mapping) and holder.get("prefer_memory_companion_memory") is True:
                return True
            if getattr(holder, "prefer_memory_companion_memory", False) is True:
                return True
        return False

    def _group_memory_delegated_to_external(self) -> bool:
        """Return True when group memory is delegated to an external memory provider."""
        tools = getattr(self.application, "tools", None)
        group_is_external = getattr(tools, "_group_memory_is_external", None)
        if callable(group_is_external) and group_is_external(self.context):
            return True
        mem_ctx = getattr(getattr(self.application, "messages", None), "memory_context", None)
        memory_is_external = getattr(tools, "_memory_is_external", None)
        delegated = False
        if callable(memory_is_external):
            try:
                delegated = bool(memory_is_external(self.context))
            except Exception:
                delegated = False
        if not delegated and mem_ctx is not None and callable(getattr(mem_ctx, "delegated", None)):
            try:
                delegated = bool(mem_ctx.delegated(self.context))
            except TypeError:
                delegated = bool(mem_ctx.delegated())
            except Exception:
                delegated = False
        if not delegated:
            return False
        if self._prefer_memory_companion_enabled():
            return True
        if mem_ctx is not None and callable(getattr(mem_ctx, "ownership", None)):
            try:
                info = mem_ctx.ownership() or {}
                module = str(info.get("module") or "").casefold()
                provider = str(info.get("provider") or "").casefold()
                if "memory_companion" in module or "remember_you" in module or "memory_companion" in provider:
                    return True
            except Exception:
                pass
        return False

    def _group_people_delegated_to_external(self) -> bool:
        """Return True when an active external memory provider declares ``handles_group_people=True``."""
        from .group_roster import external_handles_group_people
        return external_handles_group_people(self.application, self.event)

    def _background_research_enabled(self) -> bool:
        """Static window/config switch for mounting ``research.delegate_background``."""
        from .core_reply_background_research import is_background_research_enabled
        return is_background_research_enabled(self.application, self.prepared)

    def _self_profile_account_id(self) -> str:
        """Unified QQ account extraction shared between catalog gating and execution."""
        scope = getattr(self.context, "scope", None)
        ev = getattr(self, "event", None)
        ev_msg_self_id = str(getattr(getattr(ev, "message_obj", None), "self_id", "") or "").strip()
        return str(
            getattr(scope, "account_id", "") or ev_msg_self_id or getattr(scope, "bot_id", "") or ""
        ).strip()

    def _self_profile_config(self) -> Mapping | None:
        """Read live plugin-level ``config["self_profile"]`` from host resolver or container."""
        app = getattr(self, "application", None)
        resolver = getattr(app, "host_config_resolver", None)
        if callable(resolver):
            try:
                cfg = resolver()
            except Exception:
                logger.warning("[CompanionV2] 读取宿主动态配置 self_profile 失败", exc_info=True)
                cfg = None
            if isinstance(cfg, Mapping):
                sec = cfg.get("self_profile")
                if isinstance(sec, Mapping):
                    return sec
        for container in (
            app,
            getattr(self, "prepared", None),
            getattr(self, "state", None),
        ):
            cfg = (
                container.get("config")
                if isinstance(container, Mapping)
                else getattr(container, "config", None)
            )
            if isinstance(cfg, Mapping):
                sec = cfg.get("self_profile")
                if isinstance(sec, Mapping):
                    return sec
        return None

    def _self_profile_policy_token(self) -> tuple:
        """Lock-free dedicated revision token avoiding global write_epoch churn."""
        runtime = getattr(self.application, "runtime", None)
        cfg_sec = self._self_profile_config()
        cfg_sig = (
            bool(cfg_sec.get("proactive_enabled") is True),
            bool(cfg_sec.get("allow_avatar") is True),
            bool(cfg_sec.get("allow_signature") is True),
            bool(cfg_sec.get("allow_nickname") is True),
            bool(cfg_sec.get("allow_group_card") is True),
        ) if isinstance(cfg_sec, Mapping) else (False, False, False, False, False)
        if runtime is None:
            return (0, 0, cfg_sig)
        from companion_v2.capabilities.privacy import group_sensitive_tools_epoch
        from companion_v2.ports.self_profile import self_profile_policy_epoch
        return (
            self_profile_policy_epoch(runtime),
            group_sensitive_tools_epoch(runtime),
            cfg_sig,
        )

    def _self_profile_enabled(self) -> bool:
        """Per-(role, account, scope) switch for mounting ``self_profile.update``.

        - Private chat: requires ``AuthorizationTier.CORE`` on the unique peer so
          non-core contacts never see or invoke account-wide profile mutations.
        - Group chat: reflects only window/role configuration (``group_sensitive_tools_allowed``
          and ``self_profile_allow_group_card``) — never current speaker — matching
          ``reality.camera.observe`` to keep an invariant ``tools_hash`` across alternating
          admin/member turns. Execution in ``_execute_self_profile`` strictly enforces ``is_core``.
        """
        runtime = getattr(self.application, "runtime", None)
        if runtime is None or self.context is None or not callable(getattr(runtime, "read_one", None)):
            return False
        role_id = str(getattr(getattr(getattr(self.context, "role_binding", None), "role", None), "subject_id", "") or "").strip()
        scope = getattr(self.context, "scope", None)
        account_id = self._self_profile_account_id()
        if not role_id or not account_id:
            return False
        from companion_v2.ports.self_profile import SelfProfileLedger
        cfg_override = self._self_profile_config()

        if getattr(scope, "kind", None) is ScopeKind.GROUP:
            if not group_sensitive_tools_allowed(runtime, self.context):
                return False
            policy = SelfProfileLedger(runtime, config_override=cfg_override).read_policy(role_id, account_id)
            return bool(policy.self_profile_allow_group_card)
        actor_subject = getattr(getattr(self.context, "actor", None), "subject", None)
        if actor_subject is None:
            return False
        from companion_v2.capabilities.privacy import is_core
        if not is_core(runtime, actor_subject):
            return False
        policy = SelfProfileLedger(runtime, config_override=cfg_override).read_policy(role_id, account_id)
        return bool(
            policy.self_profile_allow_avatar
            or policy.self_profile_allow_signature
            or policy.self_profile_allow_nickname
        )

    @staticmethod
    def _self_profile_media_segment(prefix: str, raw_value: str, *, hex_len: int = 16) -> str:
        """Derive a collision-free, OS-safe directory segment (never embeds raw characters)."""
        import hashlib
        clean = str(raw_value or "").strip()
        if not clean or set(clean) <= {"."}:
            return ""
        digest_hex = hashlib.sha256(clean.encode("utf-8")).hexdigest()[:hex_len]
        return f"{prefix}_{digest_hex}"

    def _self_profile_allowed_media_roots(self, role_id: str, account_id: str = "") -> list[Path]:
        """Return strictly account+role-scoped avatar directories (fail-closed, never raw ``data_root``)."""
        effective_account = str(account_id or self._self_profile_account_id() or "").strip()
        acct_seg = self._self_profile_media_segment("acct", effective_account, hex_len=12)
        role_seg = self._self_profile_media_segment("role", role_id, hex_len=16)
        if not acct_seg or not role_seg:
            return []
        roots: list[Path] = []
        explicit = getattr(self.application, "self_profile_media_roots", None)
        if explicit:
            for item in explicit:
                if item:
                    try:
                        p = Path(item).resolve(strict=False)
                        if p not in roots:
                            roots.append(p)
                    except (OSError, TypeError, ValueError):
                        pass
        base = (
            getattr(self.application, "data_root", None)
            or getattr(getattr(self.application, "runtime", None), "data_root", None)
        )
        if base:
            try:
                base_path = Path(base).resolve(strict=False)
                for sub in ("self_profile_avatars", "role_avatars", "role_media"):
                    sub_dir = (base_path / sub).resolve(strict=False)
                    acct_dir = (sub_dir / acct_seg).resolve(strict=False)
                    scoped = (acct_dir / role_seg).resolve(strict=False)
                    if (
                        acct_dir.parent == sub_dir
                        and scoped.parent == acct_dir
                        and scoped != acct_dir
                        and scoped != sub_dir
                        and scoped not in roots
                    ):
                        roots.append(scoped)
            except (OSError, TypeError, ValueError):
                pass
        return roots

    async def _execute_self_profile(self, arguments: Mapping) -> dict:
        """Execute an authorized ``self_profile.update`` call via SelfProfileService."""
        try:
            from companion_v2.foundation.async_work import run_sqlite_work_shielded
        except ImportError:
            async def run_sqlite_work_shielded(fn, /, *args, **kwargs):
                return await asyncio.to_thread(fn, *args, **kwargs)
        from companion_v2.ports.self_profile import SelfProfileLedger, SelfProfileService
        from .onebot_self_profile import OneBotSelfProfilePort

        runtime = getattr(self.application, "runtime", None)
        if runtime is None:
            return {"state": "failed", "effect": "none", "code": "self_profile_unavailable", "detail": "runtime unavailable"}
        role_id = str(getattr(getattr(getattr(self.context, "role_binding", None), "role", None), "subject_id", "") or "").strip()
        scope = getattr(self.context, "scope", None)
        action = str(arguments.get("action") or "").strip()
        is_group = getattr(scope, "kind", None) is ScopeKind.GROUP
        default_group = str(getattr(scope, "native_scope_id", "") or "").strip() if is_group else ""
        from companion_v2.capabilities.privacy import is_core
        actor_subject = getattr(getattr(self.context, "actor", None), "subject", None)

        def _check_self_profile_auth():
            core_ok = actor_subject is not None and is_core(runtime, actor_subject)
            group_ok = group_sensitive_tools_allowed(runtime, self.context) if is_group else True
            return core_ok, group_ok

        core_admin, group_allowed = await run_sqlite_work_shielded(_check_self_profile_auth)
        if not core_admin:
            return {
                "state": "failed",
                "effect": "none",
                "status": "denied",
                "action": action,
                "detail": "self-profile updates require core administrator permission",
            }
        if is_group:
            if not group_allowed:
                return {
                    "state": "failed",
                    "effect": "none",
                    "status": "denied",
                    "action": action,
                    "detail": "group sensitive tools are disabled for this group",
                }
            if action != "group_card":
                return {
                    "state": "failed",
                    "effect": "none",
                    "status": "denied",
                    "action": action,
                    "detail": "global self-profile updates (avatar/signature/nickname) are only allowed in private chat",
                }
            requested_group = str(arguments.get("group_id") or "").strip()
            if requested_group and requested_group != default_group:
                return {
                    "state": "failed",
                    "effect": "none",
                    "status": "invalid",
                    "action": action,
                    "detail": "group_card in group chat may only target the current group",
                }
            effective_group_id = default_group
        else:
            if action == "group_card":
                return {
                    "state": "failed",
                    "effect": "none",
                    "status": "denied",
                    "action": action,
                    "detail": "group_card updates are only allowed inside the target group chat",
                }
            effective_group_id = ""

        ev = getattr(self, "event", None)
        ev_msg_self_id = str(getattr(getattr(ev, "message_obj", None), "self_id", "") or "").strip()
        scope_account = str(getattr(scope, "account_id", "") or "").strip()
        account_id = self._self_profile_account_id()
        platform_meta = getattr(ev, "platform_meta", None)
        # In cross-account linked windows, the inbound event belongs to the secondary account while
        # scope targets the primary account. Never pass a mismatched event, platform_meta.id, or
        # secondary platform_meta.name!
        event_matches_scope = not (scope_account and ev_msg_self_id and scope_account != ev_msg_self_id)
        if event_matches_scope:
            matched_event = ev
            platform = str(getattr(platform_meta, "name", "") or "onebot")
            platform_id = str(
                getattr(scope, "platform", "")
                or getattr(platform_meta, "id", "")
                or getattr(scope, "bot_id", "")
                or ""
            ).strip()
        else:
            matched_event = None
            platform = ""
            platform_id = str(
                getattr(scope, "platform", "")
                or getattr(scope, "bot_id", "")
                or ""
            ).strip()
        astr_ctx = (
            (self.state.get("astrbot_context") if isinstance(getattr(self, "state", None), Mapping) else None)
            or getattr(self, "native_context", None)
            or getattr(self.application, "context", None)
        )
        from companion_v2.ports.self_profile import default_avatar_http_get_probe
        media_roots = self._self_profile_allowed_media_roots(role_id, account_id)
        port = OneBotSelfProfilePort(
            context=astr_ctx,
            event=matched_event,
            platform_id=platform_id,
            allowed_media_roots=media_roots,
            http_redirect_probe=default_avatar_http_get_probe,
        )
        service = SelfProfileService(
            port,
            SelfProfileLedger(runtime, config_override=self._self_profile_config()),
            allowed_media_roots=media_roots,
            http_redirect_probe=default_avatar_http_get_probe,
        )
        res = await service.apply_change(
            role_id=role_id,
            account_id=account_id,
            action=action,
            value=str(arguments.get("value") or ""),
            source_kind=str(arguments.get("source_kind") or ("wardrobe" if action == "avatar" else "")),
            group_id=effective_group_id,
            reason=str(arguments.get("reason") or ""),
            platform=platform,
            at=self.application.tasks.now(),
        )
        return {
            "state": "succeeded" if res.ok else "failed",
            "effect": "committed" if res.ok else "none",
            "status": res.status,
            "action": res.action,
            "new_value": res.new_value,
            "rollback_id": res.rollback_id,
            "cooldown_remaining_seconds": res.cooldown_remaining_seconds,
            "detail": res.detail,
        }

    def _group_poke_allowed(self) -> bool:
        """Honor frozen group capability guardrail (``allow_group_pokes_and_proactive``)."""
        if self.context.scope.kind is not ScopeKind.GROUP:
            return True
        decision = _field(getattr(self, "prepared", None), "group_capability_decision", None)
        if decision is None:
            from .group_scope_resolver import get_frozen_group_decision
            decision = get_frozen_group_decision(self.event)
        return decision is None or bool(decision.allow_group_pokes_and_proactive)

    def _semantic_manifest_token(self):
        """Return semantic.db settings revision and closed state for manifest cache keys."""
        tools = getattr(self.application, "tools", None)
        semantic = getattr(tools, "semantic", None)
        if semantic is None:
            return None
        closed = bool(getattr(semantic, "closed", False))
        sem_store = getattr(semantic, "store", None)
        sem_settings_fn = getattr(sem_store, "settings", None)
        sem_revision = None
        if callable(sem_settings_fn):
            try:
                sem_cfg = sem_settings_fn()
                if isinstance(sem_cfg, Mapping):
                    sem_revision = sem_cfg.get("revision")
            except Exception:
                sem_revision = None
        return (sem_revision, closed)

    def _ephemeral_non_persistent_group(self) -> bool:
        if self.context.scope.kind is not ScopeKind.GROUP:
            return False
        decision = _field(self.prepared, "group_capability_decision", None)
        if decision is None and self.event is not None:
            try:
                from .group_scope_resolver import get_frozen_group_decision
                decision = get_frozen_group_decision(self.event)
            except Exception:
                decision = None
        return decision is not None and not getattr(decision, "persist_in_group_directory", True)

    def _manifest_cache_key(self, revision, *, include_folded_capabilities: bool = False):
        runtime = getattr(self.application, "runtime", None)
        if revision is None:
            return None
        app = self.application
        context = self.context
        role_id = getattr(getattr(context, "role_binding", None), "role", None)
        scope = getattr(context, "scope", None)
        omit_choose = self._omit_group_participation_choose() if scope.kind is ScopeKind.GROUP else False
        tools = getattr(app, "tools", None)
        external = getattr(tools, "external", None)
        ext_providers = getattr(external, "providers", None)
        ext_key = (
            tuple(sorted((key, id(val)) for key, val in ext_providers.items()))
            if isinstance(ext_providers, Mapping)
            else id(external)
        )
        mem_external = False
        mem_fn = getattr(tools, "_memory_is_external", None)
        if callable(mem_fn):
            try:
                mem_external = bool(mem_fn(context))
            except Exception:
                mem_external = False
        grp_external = self._group_memory_delegated_to_external() if scope.kind is ScopeKind.GROUP else False
        grp_people_external = self._group_people_delegated_to_external() if scope.kind is ScopeKind.GROUP else False
        platform_name = getattr(getattr(getattr(self, "event", None), "platform_meta", None), "name", "")
        phone = getattr(app, "phone_actions", None)
        phone_configured = _phone_statically_configured(phone, context)
        tools_catalog_actions = tuple(
            getattr(spec, "action", "") for spec in (getattr(tools, "catalog", ()) or ())
        )
        actor_key = (
            getattr(getattr(context, "actor", None), "subject", "")
            if scope.kind is ScopeKind.PRIVATE else ""
        )
        component_flags = (
            bool(getattr(tools, "agenda", False)),
            getattr(tools, "diagnostics", None) is not None,
            getattr(tools, "memory", None) is not None,
            getattr(tools, "calendar", None) is not None,
            getattr(app, "state_maintenance", None) is not None,
            getattr(getattr(app, "proactive", None), "preferences", None) is not None,
            getattr(tools, "group_participation", None) is not None,
            getattr(tools, "group_memory", None) is not None,
            getattr(tools, "acquaintance", None) is not None,
            getattr(tools, "weather", None) is not None,
            getattr(tools, "semantic", None) is not None,
            getattr(tools, "authoring", None) is not None,
            getattr(app, "life_runtime", None) is not None,
            getattr(app, "relay_settings", None) is not None,
            phone_configured,
        )
        native_port = getattr(app, "native_tool_port", None)
        image_state_key = ()
        if native_port is not None:
            img_enabled = getattr(native_port, "image_enabled", None)
            img_enabled_key = (
                tuple(sorted((str(k), bool(v)) for k, v in img_enabled.items()))
                if isinstance(img_enabled, Mapping)
                else None
            )
            img_ops = None
            api_getter = getattr(native_port, "image_extension_api", None)
            if callable(api_getter):
                try:
                    img_api = api_getter()
                    img_provider = (
                        img_api.companion_v2_native()
                        if img_api is not None and callable(getattr(img_api, "companion_v2_native", None))
                        else None
                    )
                    img_backend = getattr(getattr(img_provider, "owner", None), "backend", None)
                    if img_backend is not None:
                        img_ops = (
                            getattr(img_backend, "revision", None),
                            tuple(getattr(img_backend, "operations", ()) or ()),
                        )
                except Exception:
                    img_ops = None
            image_cfg_fp = None
            try:
                from .model_route_material import image_configuration_fingerprint
                image_cfg_fp = image_configuration_fingerprint(native_port)
            except Exception:
                image_cfg_fp = None
            image_state_key = (img_enabled_key, img_ops, image_cfg_fp)
        return (
            revision,
            id(app),
            id(tools),
            role_id,
            context.key,
            scope.kind.value,
            actor_key,
            self.group_tool_profile,
            self.private_tool_profile,
            self.private_tool_groups,
            omit_choose,
            include_folded_capabilities,
            bool(_field(self.prepared, "consolidate_low_freq_tools", False)),
            # Group opt-in lives in runtime_metadata, outside the configuration epoch.
            group_sensitive_tools_allowed(runtime, context) if scope.kind is ScopeKind.GROUP else False,
            platform_name,
            ext_key,
            image_state_key,
            tools_catalog_actions,
            component_flags,
            mem_external,
            grp_external,
            grp_people_external,
            self._background_research_enabled(),
            self._self_profile_enabled(),
            self._group_poke_allowed(),
            self._ephemeral_non_persistent_group(),
            _field(self.prepared, "native_input") is not None,
            self._semantic_manifest_token(),
        )

    def _cached_catalog_if_fresh(self, *, include_folded_capabilities: bool = False):
        app = self.application
        revision = capability_config_epoch_token(getattr(app, "runtime", None))
        if revision is None:
            return None
        turn_token = (revision, self._semantic_manifest_token(), self._self_profile_policy_token())
        cached_turn = self._catalog_cache.get(bool(include_folded_capabilities))
        if cached_turn is not None and cached_turn[0] == turn_token:
            return cached_turn[1]
        return None

    async def _catalog_async(self, *, include_folded_capabilities: bool = False):
        catalog_fn = self.catalog
        if getattr(catalog_fn, "__func__", None) is CoreReplyToolSession.catalog:
            cached = self._cached_catalog_if_fresh(include_folded_capabilities=include_folded_capabilities)
            if cached is not None:
                return cached
        try:
            from companion_v2.foundation.async_work import run_sqlite_work_shielded
        except ImportError:
            async def run_sqlite_work_shielded(fn, /, *args, **kwargs):
                return await asyncio.to_thread(fn, *args, **kwargs)
        return await run_sqlite_work_shielded(
            catalog_fn,
            include_folded_capabilities=include_folded_capabilities,
        )

    def catalog(self, *, include_folded_capabilities: bool = False):
        app = self.application
        # A private grant can change while a tool is awaiting a model response.
        revision = capability_config_epoch_token(getattr(app, "runtime", None))
        semantic_token = self._semantic_manifest_token()
        self_profile_token = self._self_profile_policy_token()
        turn_token = (revision, semantic_token, self_profile_token) if revision is not None else None
        cache_slot = bool(include_folded_capabilities)
        cached_turn = self._catalog_cache.get(cache_slot)
        if turn_token is not None and cached_turn is not None and cached_turn[0] == turn_token:
            return cached_turn[1]
        app.require_running()
        cache_key = self._manifest_cache_key(
            revision, include_folded_capabilities=include_folded_capabilities,
        )
        if cache_key is not None:
            with _MANIFEST_CACHE_LOCK:
                app_bucket = _manifest_cache_bucket(app, create=False)
                cached = app_bucket.get(cache_key) if app_bucket is not None else None
            if cached is not None:
                self._catalog_cache[cache_slot] = (turn_token, cached)
                return cached
        result = self._build_catalog(
            include_folded_capabilities=include_folded_capabilities,
        )
        if cache_key is not None:
            with _MANIFEST_CACHE_LOCK:
                app_bucket = _manifest_cache_bucket(app, create=True)
                if app_bucket is not None:
                    if len(app_bucket) >= _MANIFEST_CACHE_MAX_PER_APP:
                        oldest = next(iter(app_bucket))
                        app_bucket.pop(oldest, None)
                    app_bucket[cache_key] = result
            self._catalog_cache[cache_slot] = (turn_token, result)
        return result

    def _build_catalog(self, *, include_folded_capabilities: bool = False):
        app, context = self.application, self.context
        tools = app.tools
        offered = []
        if context.scope.kind is ScopeKind.PRIVATE:
            for spec in tools.catalog:
                if spec.action == "source.read":
                    offered.append(_OfferedTool(spec, "source"))
            if getattr(tools, "diagnostics", None) is not None:
                for spec in tools.catalog:
                    if spec.action.startswith("diagnostics."):
                        offered.append(_OfferedTool(spec, "diagnostics"))
                # Keep repair confirmation/cancellation tools statically mounted
                # in the window-level private catalog so tools_hash stays
                # invariant across turns; execute_core_diagnostic strictly
                # enforces exact private command + proposal_id at execution time.
                from companion_v2.conversation.diagnostic_tools import diagnostic_control_specs
                existing_diag = {item.spec.action for item in offered if item.owner == "diagnostics"}
                for spec in diagnostic_control_specs():
                    if spec.action not in existing_diag:
                        offered.append(_OfferedTool(spec, "diagnostics"))
            if getattr(tools, "agenda", False):
                policy = app.agenda.policy
                now = app.tasks.now()
                authorized_agenda = tuple(
                    action_name for action_name in TOOL_FIELDS
                    if policy.feature_access(
                        context.actor, scope=context.scope,
                        action=action_name, observed_at=now,
                    ).is_success
                )
                from companion_v2.proactive.configuration import read_reminder_voice_settings
                voice_enabled = read_reminder_voice_settings(
                    getattr(app, "configuration", None), context, now,
                )["reminder_persona_voice_enabled"]
                offered.extend(
                    _OfferedTool(spec, "agenda")
                    for spec in consolidated_agenda_specs(
                        authorized_agenda,
                        reminder_persona_voice_enabled=voice_enabled,
                    )
                )
            phone = getattr(app, "phone_actions", None)
            if _phone_statically_configured(phone, context):
                offered.append(_OfferedTool(PHONE_TASK_SPEC, "phone"))
                offered.append(_OfferedTool(PHONE_SCREEN_SPEC, "phone"))
            memory = getattr(tools, "memory", None)
            if memory is not None and not tools._memory_is_external(context):
                offered.extend(_OfferedTool(spec, "memory") for spec in memory.catalog_for(context))
            calendar = getattr(tools, "calendar", None)
            if calendar is not None:
                offered.extend(_OfferedTool(spec, "calendar") for spec in calendar.catalog_for(context))
            maintenance = getattr(app, "state_maintenance", None)
            if maintenance is not None:
                try:
                    maintenance.service.access.check(context, STATE_KIND)
                except TaskError:
                    pass
                else:
                    offered.append(_OfferedTool(STATE_REVIEW_SPEC, "state_review"))
            if (_field(self.prepared, "native_input") is not None
                    and getattr(getattr(app, "proactive", None), "preferences", None) is not None):
                offered.append(_OfferedTool(CONTACT_PAUSE_SPEC, "contact_pause"))
            for owner in ("growth", "relationships", "timeline"):
                reader = getattr(tools, owner, None)
                if reader is not None:
                    offered.extend(_OfferedTool(spec, owner) for spec in reader.catalog_for(context))
        else:
            ephemeral_non_persistent = self._ephemeral_non_persistent_group()
            participation = getattr(tools, "group_participation", None)
            # Mount or omit group.participation.choose strictly by window-level
            # static pre-gate configuration (never by per-turn inference outcomes)
            # so req.func_tool and tools_hash stay 100% invariant across turns.
            if participation is not None:
                omit_choose = self._omit_group_participation_choose()
                offered.extend(
                    _OfferedTool(spec, "participation")
                    for spec in participation.catalog_for(context)
                    if not (omit_choose and spec.action == "group.participation.choose")
                )
                behavior = getattr(participation, "behavior", None)
                if behavior is not None and not ephemeral_non_persistent and _field(self.prepared, "native_input") is not None:
                    offered.extend(_OfferedTool(spec, "behavior") for spec in behavior.catalog_for(context))
            group = getattr(tools, "group_memory", None)
            if group is not None and not self._group_memory_delegated_to_external():
                offered.extend(
                    _OfferedTool(spec, "group")
                    for spec in group.catalog_for(context)
                    if not (ephemeral_non_persistent and spec.action in _EPHEMERAL_DISALLOWED_GROUP_ACTIONS)
                )
            if not self._group_people_delegated_to_external():
                offered.append(_OfferedTool(GROUP_PEOPLE_SPEC, "group_people"))
            pres = _field(self.prepared, "presentation_settings", None)
            if isinstance(pres, Mapping) and pres.get("group_voluntary_silence_enabled") is True:
                offered.append(_OfferedTool(GROUP_STAY_SILENT_SPEC, "group_silence"))
        ephemeral_non_persistent = self._ephemeral_non_persistent_group()
        acquaintance = getattr(tools, "acquaintance", None)
        if acquaintance is not None and not (
            context.scope.kind is ScopeKind.GROUP and self._group_people_delegated_to_external()
        ):
            offered.extend(_OfferedTool(spec, "acquaintance") for spec in acquaintance.catalog_for(context))
        weather = getattr(tools, "weather", None)
        if weather is not None:
            offered.extend(_OfferedTool(spec, "weather") for spec in weather.catalog_for(context))
        semantic = getattr(tools, "semantic", None)
        if semantic is not None:
            try:
                semantic_tools = tuple(semantic.catalog_for(context, self.turn_id, mount_stable=True))
            except Exception as error:
                logger.warning("[CompanionV2] 语义工具目录暂不可用，继续挂载其他能力 error_type=%s",
                               type(error).__name__)
            else:
                offered.extend(
                    _OfferedTool(spec, "semantic")
                    for spec in semantic_tools
                    if not (ephemeral_non_persistent and spec.action in _EPHEMERAL_DISALLOWED_GROUP_ACTIONS)
                )
            news = getattr(semantic, "news_context", None)
            if news is not None:
                offered.extend(_OfferedTool(spec, "news") for spec in news.catalog_for(context))
        external = getattr(tools, "external", None)
        if external is not None:
            native_tools = tuple(
                spec
                for spec in external.catalog_for(context)
                if supports_native_external(spec.action)
                and not (ephemeral_non_persistent and spec.action in _EPHEMERAL_DISALLOWED_GROUP_ACTIONS)
            )
            offered.extend(_OfferedTool(spec, "external") for spec in native_tools)
            authoring = getattr(tools, "authoring", None)
            if authoring is not None and not ephemeral_non_persistent:
                offered.extend(_OfferedTool(spec, "authoring") for spec in authoring.catalog_for(
                    context, (spec.action for spec in native_tools)))
        if not ephemeral_non_persistent:
            offered.append(_OfferedTool(EVIDENCE_SPEC, "evidence"))
        if ephemeral_non_persistent:
            offered = [
                item
                for item in offered
                if item.owner not in _EPHEMERAL_DISALLOWED_GROUP_OWNERS
                and item.spec.action not in _EPHEMERAL_DISALLOWED_GROUP_ACTIONS
            ]
        poke_platform = str(getattr(getattr(getattr(self, "event", None), "platform_meta", None), "name", "") or "")
        if (
            context.scope.kind in (ScopeKind.GROUP, ScopeKind.PRIVATE)
            and poke_platform in ("", "aiocqhttp")
            and self._group_poke_allowed()
        ):
            offered.append(_OfferedTool(POKE_SPEC, "interaction"))
        if (
            context.scope.kind in (ScopeKind.GROUP, ScopeKind.PRIVATE)
            and self._background_research_enabled()
            and not ephemeral_non_persistent
            and self._group_poke_allowed()
        ):
            offered.append(_OfferedTool(DELEGATE_RESEARCH_SPEC, "background_research"))
        if (
            context.scope.kind in (ScopeKind.GROUP, ScopeKind.PRIVATE)
            and poke_platform in ("", "aiocqhttp")
            and not ephemeral_non_persistent
            and self._self_profile_enabled()
        ):
            offered.append(_OfferedTool(SELF_PROFILE_SPEC, "self_profile"))
        if self.context.scope.kind is ScopeKind.GROUP and self.group_tool_profile in ("lean", "standard"):
            # Expose camera strictly by window/role configuration (already
            # filtered by external.catalog_for), never by current speaker, so
            # alternating admin/member turns keep an invariant tools_hash.
            # Execution-time admission strictly enforces core-admin permission.
            allow_camera = any(item.spec.action == "reality.camera.observe" for item in offered)
            allow_self_profile = any(item.spec.action == SELF_PROFILE_ACTION for item in offered)
            return group_tool_manifest(
                offered,
                self.group_tool_profile,
                allow_camera=allow_camera,
                allow_self_profile=allow_self_profile,
            )
        if self.context.scope.kind is ScopeKind.PRIVATE:
            from .core_reply_bookshelf import bookshelf_catalog
            offered.extend(_OfferedTool(spec, "bookshelf") for spec in bookshelf_catalog(app, context))
            offered = self._prune_disabled_private_relay(offered)
            offered = self._prune_disabled_private_qzone(offered)
            if self.private_tool_profile not in _FULL_PRIVATE_CATALOG_PROFILES:
                offered = list(private_tool_manifest(offered, self.private_tool_profile, self.private_tool_groups))
            if not include_folded_capabilities and bool(_field(self.prepared, "consolidate_low_freq_tools", False)):
                offered, _ = consolidate_low_freq_private_tools(offered, wrap_offered=_OfferedTool)
        return tuple(offered)

    def _prune_disabled_private_qzone(self, offered):
        """Omit Qzone tools whose static role-level switches are disabled."""
        from .qzone_access import prune_disabled_qzone_tools

        return prune_disabled_qzone_tools(
            self.application,
            self.context,
            offered,
            at=self.application.tasks.now(),
        )

    def _prune_disabled_private_relay(self, offered):
        """Omit relay tools in private chat when window relay is fully disabled."""
        relay_settings = getattr(self.application, "relay_settings", None)
        if relay_settings is None or not any(item.spec.action in RELAY_ACTIONS for item in offered):
            return offered
        try:
            settings = relay_settings.read(self.context, self.application.tasks.now())
        except Exception:
            return offered
        if (isinstance(settings, Mapping)
                and settings.get("enabled") is False
                and settings.get("member_relay_enabled") is False):
            return [item for item in offered if item.spec.action not in RELAY_ACTIONS]
        return offered

    def choose_participation(self, wrapper, arguments):
        from companion_v2.conversation.native_participation import AUTONOMOUS_REASONS, native_participation_turn
        from companion_v2.conversation.reply_settings import GROUP
        call_id = native_call_id(wrapper, "group.participation.choose", arguments)
        admission = _field(self.prepared, "group_admission", {}) or {}
        group_trigger = _field(self.prepared, "group_trigger")
        addressed = self._addressed_group_turn(admission, group_trigger)
        decision = self.state.get("group_participation")
        if decision is not None:
            # Issue #836: the latched decision may predate the authenticated
            # trigger facts (or belong to a batch without the mention).  When
            # the current facts show an explicit mention/wakeup the cache was
            # decided without that signal, so discard it and re-decide.
            if decision["mode"] == "skip" and addressed:
                self.state.pop("group_participation", None)
            else:
                if decision["mode"] != arguments["mode"]:
                    raise TaskError("group_participation_fixed", "the original native group choice is already fixed")
                return {"state": "succeeded", "effect": "none", "payload": dict(decision), "replayed": True}
        if arguments["mode"] == "skip":
            if self.state.get("_business_tools_started") or self.state.get("send_attempts", 0):
                raise TaskError("group_participation_started", "a group turn cannot revoke an operation that already began")
            if not self._skip_is_alone(wrapper):
                raise TaskError("group_participation_skip_alone", "listening may accompany learning notes, but no business operation")
            # Issue #836: a merged batch may contain an explicit @ or a host
            # wakeup even when the surrounding conversation is between other
            # members.  A skip decided on the whole batch would silently drop
            # that mention.  Refuse the skip unless the reason itself is an
            # independent conclusion about the mention (e.g. "@我但明说不用理我").
            if addressed:
                reason = arguments.get("reason", "")
                opted_out = (isinstance(reason, str)
                             and re.search(r"不用|别理|无需回复|不要打扰|不要理|不用理|不理|无需打扰|忙着|稍后|暂时不回复|不要回应", reason))
                force_reply = self._mention_force_reply_enabled()
                if not opted_out or force_reply:
                    # Issue #836: bounded rejection.  Allow the skip once the
                    # model has already been forced to reconsider and still
                    # chooses skip, so a stubborn re-judgement cannot loop the
                    # whole turn.  _latch_group_skip never latches mention
                    # batches, so a bypassed skip stays non-persistent.
                    # The mention_force_reply_enabled switch is a hard rule:
                    # it never uses the bounded bypass, so a mention batch
                    # cannot be dropped by repeated skip attempts.
                    rejections = self.state.get("_mention_skip_rejections", 0)
                    if force_reply or rejections < 1:
                        self.state["_mention_skip_rejections"] = rejections + 1
                        raise TaskError("group_participation_mention_skip_rejected",
                                        "the batch contains an explicit mention of the bot; decide on the mentioned message itself")
                    logger.warning("Mention skip allowed after bounded reconsideration")
        act, signature = "", ""
        if arguments["mode"] == "reply" and not addressed and admission.get("reason") in AUTONOMOUS_REASONS:
            try:
                snapshot = self.application.reply_settings.snapshot(self.context.actor, self.context, self.application.tasks.now())
                settings = {key.removeprefix(GROUP + "."): value for key, value in snapshot.values.items()}
                turn = native_participation_turn(self.application.tools.group_participation, self.context,
                                                _field(self.prepared, "native_input"), settings,
                                                group_trigger=group_trigger)
                act, signature = turn["act"], turn["signature"]
            except Exception:
                pass
        decision = {"mode": arguments["mode"], "reason": " ".join(arguments.get("reason", "").split())[:256],
                    "act": act, "signature": signature, "call_id": call_id}
        self.state["group_participation"] = decision
        from .core_reply_tracking import observe_core_group_participation
        observe_core_group_participation(self.event, decision)
        return {"state": "succeeded", "effect": "none", "payload": dict(decision), "replayed": False}

    def _skip_is_alone(self, wrapper):
        calls = self.native_calls
        if self.native_run_context is None:
            latest = next((message for message in reversed(getattr(wrapper, "messages", ()))
                           if _field(message, "role") == "assistant" and _field(message, "tool_calls")), None)
            calls = _field(latest, "tool_calls", ())
        from companion_v2.conversation.behavior.service import ANNOTATIONS
        annotation_names = {native_tool_name(action) for action in ANNOTATIONS}
        operations = [call for call in calls
                      if _field(call, "name", _field(_field(call, "function"), "name")) not in annotation_names]
        return len(operations) == 1

    def _mention_force_reply_enabled(self):
        """Whether the window opted in to the mention force-reply hard rule.

        Reads the registered ``conversation.group_participation`` window value.
        Any read failure keeps the default (off) so the guard stays identical
        to the pre-switch behaviour.
        """
        try:
            from companion_v2.conversation.participation import group_participation_settings
            settings = group_participation_settings(self.application.runtime, self.context)
            return bool(settings["mention_force_reply_enabled"])
        except Exception:  # noqa: BLE001 - configuration trouble must not change the guard
            logger.warning("mention_force_reply_enabled read failed; defaulting to off")
            return False

    def _addressed_group_turn(self, admission, trigger):
        facts = admission if trigger is None else trigger
        return (self.context.scope.kind is ScopeKind.GROUP
                and isinstance(facts, dict)
                and bool(facts.get("mentioned") or facts.get("native_wakeup")
                         or admission.get("reason") == "direct_word"
                         or admission.get("admin_bypass") is True))

    def _latch_group_skip(self, wrapper, action, arguments):
        reason = arguments.get("reason", "")
        admission = _field(self.prepared, "group_admission", {}) or {}
        group_trigger = _field(self.prepared, "group_trigger")
        if (action != "group.participation.choose" or arguments.get("mode") != "skip"
                or not isinstance(reason, str)
                or self.context.scope.kind is not ScopeKind.GROUP
                or self._addressed_group_turn(admission, group_trigger)
                or self.state.get("group_participation") is not None
                or self.state.get("_business_tools_started") or self.state.get("send_attempts", 0)):
            return
        try:
            call_id = native_call_id(wrapper, action, arguments)
        except TaskError:
            return
        if not self._skip_is_alone(wrapper):
            return
        decision = {"mode": "skip", "reason": " ".join(reason.split())[:256],
                    "act": "", "signature": "", "call_id": call_id}
        self.state["group_participation"] = decision
        from .core_reply_tracking import observe_core_group_participation
        observe_core_group_participation(self.event, decision)

    async def wait_source(self):
        pending = _field(self.prepared, "native_source_future")
        if pending is None:
            raise TaskError("native_tool_source_unavailable", "this native turn has no source observation")
        reference = await asyncio.shield(pending)
        self.assert_current()
        if reference is None:
            raise TaskError("native_tool_source_unavailable", "this message could not be recorded as evidence")
        return reference

    async def evidence(self):
        reference = await self.wait_source()
        from companion_v2.conversation.native_tool_sources import native_offers
        offers = native_offers(self.application.messages, self.context, self.turn_id)
        result = {"state": "succeeded", "effect": "none", "evidence_handles": list(offers)}
        if self.context.scope.kind is ScopeKind.GROUP:
            result["input_handle"] = "group-input-native"
        else:
            memory = getattr(self.application.tools, "memory", None)
            if memory is not None and not self.application.tools._memory_is_external(self.context):
                query = memory.memory.query
                query.begin(self.context, "memory:" + self.turn_id)
                captured = memory.memory.writer.access.capture(self.context, reference)
                result["memory_evidence_handle"] = query.offer(self.context, "memory:" + self.turn_id, captured)
        return result

    def _active_poke_settings(self):
        from companion_v2.conversation.pokes import (
            ACTIVE_POKE_PACING_MAX_MS,
            ACTIVE_POKE_PACING_MIN_MS,
            DEFAULT_POKE_PACING_MAX_MS,
            DEFAULT_POKE_PACING_MIN_MS,
            DEFAULT_TOOL_MAX_TIMES,
            DEFAULT_TOOL_RATE_LIMIT_PER_MIN,
            MAX_TOOL_POKE_TIMES,
            MAX_TOOL_RATE_LIMIT_PER_MIN,
            PokePolicy,
            ToolPokeRateLimiter,
        )

        policy = None
        resolver = getattr(self.application, "poke_policy_resolver", None)
        if callable(resolver):
            try:
                policy = resolver()
            except Exception:
                policy = None
        if policy is None:
            policy = getattr(self.application, "poke_policy", None) or _field(self.prepared, "poke_policy")
        if isinstance(policy, PokePolicy):
            max_times = max(0, min(MAX_TOOL_POKE_TIMES, int(policy.tool_max_times)))
            rate_limit = max(0, min(MAX_TOOL_RATE_LIMIT_PER_MIN, int(policy.tool_rate_limit_per_min)))
            if (
                policy.poke_pacing_min_ms != DEFAULT_POKE_PACING_MIN_MS
                or policy.poke_pacing_max_ms != DEFAULT_POKE_PACING_MAX_MS
            ):
                pacing_min_ms = int(policy.poke_pacing_min_ms)
                pacing_max_ms = max(pacing_min_ms, int(policy.poke_pacing_max_ms))
            else:
                pacing_min_ms = ACTIVE_POKE_PACING_MIN_MS
                pacing_max_ms = ACTIVE_POKE_PACING_MAX_MS
        else:
            max_times = DEFAULT_TOOL_MAX_TIMES
            rate_limit = DEFAULT_TOOL_RATE_LIMIT_PER_MIN
            pacing_min_ms = ACTIVE_POKE_PACING_MIN_MS
            pacing_max_ms = ACTIVE_POKE_PACING_MAX_MS
        limiter = getattr(self.application, "_tool_poke_rate_limiter", None)
        if not isinstance(limiter, ToolPokeRateLimiter):
            limiter = ToolPokeRateLimiter()
            try:
                setattr(self.application, "_tool_poke_rate_limiter", limiter)
            except Exception:
                pass
        return max_times, rate_limit, pacing_min_ms, pacing_max_ms, limiter

    async def poke(self, arguments):
        """戳一戳当前会话里的对象（支持自然连戳 times=1..tool_max_times）；私聊默认戳当前对话人。"""
        from companion_v2.conversation.pokes import sample_poke_pacing_seconds

        scope = self.context.scope
        if not self._group_poke_allowed():
            raise TaskError("interaction_poke_disallowed", "当前群聊模式已锁定禁止戳一戳。")
        target = arguments.get("target")
        hint = " ".join(target.split()) if isinstance(target, str) else ""
        raw_times = arguments.get("times", 1)
        if raw_times is None:
            raw_times = 1
        if isinstance(raw_times, bool) or not isinstance(raw_times, int) or raw_times < 1:
            raise TaskError("interaction_poke_invalid_times", "times 必须是大于等于 1 的整数。")
        requested_times = int(raw_times)

        tool_max_times, rate_limit_per_min, pacing_min_ms, pacing_max_ms, rate_limiter = self._active_poke_settings()
        poke_lock = self.state.get("_interaction_poke_lock")
        if not isinstance(poke_lock, asyncio.Lock):
            poke_lock = asyncio.Lock()
            self.state["_interaction_poke_lock"] = poke_lock

        from .core_reply import is_core_reply_turn_discarded
        from .core_reply_idempotency import record_turn_delivery
        from .core_reply_steering import mark_steering_side_effect_executed

        async with poke_lock:
            self.assert_current()
            if is_core_reply_turn_discarded(self.event):
                raise TaskError("interaction_poke_aborted", "当前回复已中止，取消戳一戳。")
            unconfirmed = self.state.setdefault("interaction_poke_unconfirmed", set())
            turn_delivered = int(self.state.get("interaction_poke_delivered", 0) or 0)
            if tool_max_times > 0:
                turn_remaining = max(0, tool_max_times - turn_delivered)
                if turn_remaining <= 0:
                    raise TaskError("interaction_poke_limit", f"本轮戳一戳次数已达上限（{tool_max_times} 次），先回应对方。")
            else:
                turn_remaining = None

            bot = getattr(self.event, "bot", None)
            call = getattr(bot, "call_action", None)
            if not callable(call):
                raise TaskError("interaction_unavailable", "当前平台没有可用的戳一戳通道。")
            if scope.kind is ScopeKind.PRIVATE:
                user_id, display = str(scope.native_scope_id), hint or str(scope.native_scope_id)
            else:
                if not hint:
                    raise TaskError("interaction_target_required", "群聊里要说明戳谁，填昵称、群名片或 QQ。")
                user_id, display = await self._resolve_group_member(call, hint)
            key = (str(scope.native_scope_id), user_id)
            if key in unconfirmed:
                raise TaskError("interaction_poke_unconfirmed", "上一次戳的结果没有确认，不要重复调用。")
            if not user_id.isdigit() or not str(scope.native_scope_id).isdigit():
                raise TaskError("interaction_unavailable", "当前会话不是数字账号，无法戳一戳。")
            if str(scope.account_id or "").strip() and str(user_id) == str(scope.account_id).strip():
                raise TaskError("interaction_poke_self_unsupported", "不能戳机器人自己。")

            effective_times = (
                min(requested_times, tool_max_times, turn_remaining)
                if tool_max_times > 0 and turn_remaining is not None
                else requested_times
            )
            rate_scope_key = f"{scope.platform}:{scope.account_id}:{scope.kind.value}:{scope.native_scope_id}"
            rate_limited = False
            rate_remaining = rate_limiter.remaining(rate_scope_key, limit_per_min=rate_limit_per_min)
            if rate_remaining is not None:
                if rate_remaining <= 0:
                    raise TaskError(
                        "interaction_poke_rate_limited",
                        f"当前会话一分钟内戳一戳已达防风控上限（{rate_limit_per_min} 次/分），稍后再戳。",
                    )
                if effective_times > rate_remaining:
                    effective_times = rate_remaining
                    rate_limited = True
            capped = effective_times < requested_times

            action = "group_poke" if scope.kind is ScopeKind.GROUP else "friend_poke"
            params = {"user_id": int(user_id)}
            if scope.kind is ScopeKind.GROUP:
                params["group_id"] = int(scope.native_scope_id)

            # Resolving a group member may yield to a newer turn. Claim the
            # side effect immediately before the first platform call.
            if is_core_reply_turn_discarded(self.event):
                raise TaskError("interaction_poke_aborted", "当前回复已中止，取消戳一戳。")
            mark_steering_side_effect_executed(
                self.event, "interaction.poke", side_effect=SideEffect.MESSAGE_DELIVERY, effect="unknown",
            )
            delivered = 0
            failed_midway = False
            aborted_midway = False
            in_flight_call = False
            try:
                for step in range(effective_times):
                    if step > 0:
                        delay = sample_poke_pacing_seconds(pacing_min_ms, pacing_max_ms, step_index=step)
                        if delay > 0:
                            await asyncio.sleep(delay)
                        try:
                            self.assert_current()
                        except TaskError:
                            aborted_midway = True
                            break
                        if is_core_reply_turn_discarded(self.event):
                            aborted_midway = True
                            break
                    in_flight_call = True
                    try:
                        await asyncio.wait_for(call(action, **params), timeout=10.0)
                    except asyncio.CancelledError:
                        unconfirmed.add(key)
                        raise
                    except Exception:  # noqa: BLE001 - 平台调用失败就是未确认，不盲目重试
                        unconfirmed.add(key)
                        if delivered == 0:
                            raise TaskError("interaction_poke_unknown", "戳一戳没有拿到平台确认；不要重复调用。") from None
                        failed_midway = True
                        break
                    finally:
                        in_flight_call = False
                    delivered += 1
                    self.state["interaction_poke_delivered"] = int(self.state.get("interaction_poke_delivered", 0) or 0) + 1
                    rate_limiter.record(rate_scope_key, count=1)
            except asyncio.CancelledError:
                if in_flight_call:
                    unconfirmed.add(key)
                raise
            finally:
                if delivered > 0:
                    record_turn_delivery(
                        self.event,
                        tool="companion_v2_interaction_poke",
                        target_session=getattr(self.event, "unified_msg_origin", ""),
                        current_session=getattr(self.event, "unified_msg_origin", ""),
                        modality="action_only",
                        has_text=False,
                        has_mention=False,
                        has_media=False,
                        finish_turn=False,
                        confirmed=True,
                    )

        logger.info(
            "[CompanionV2] 按需戳一戳 action=%s target=%s requested=%d effective=%d delivered=%d",
            action, user_id, requested_times, effective_times, delivered,
        )
        payload = {
            "action": action,
            "target": user_id,
            "display": display,
            "requested_times": requested_times,
            "effective_times": effective_times,
            "delivered_times": delivered,
            "capped": capped,
        }
        if rate_limited:
            payload["rate_limited"] = True
        if aborted_midway:
            payload["aborted_midway"] = True
            return {"state": "partial", "effect": "committed", "payload": payload}
        if failed_midway:
            payload["remaining_unconfirmed"] = effective_times - delivered
            return {"state": "partial", "effect": "committed", "payload": payload}
        return {"state": "succeeded", "effect": "committed", "payload": payload}

    def _resolve_multitarget_member(self, hint: str, *, candidates: list[str] | None = None):
        """Fallback member resolution using active non-recalled ``GROUP_MULTITARGET_EXTRA`` slots."""
        getter = getattr(self.event, "get_extra", None)
        if not callable(getter):
            return None
        try:
            from .core_reply_followup_guard import GROUP_MULTITARGET_EXTRA
            bundle = getter(GROUP_MULTITARGET_EXTRA)
        except Exception:
            return None
        if not isinstance(bundle, Mapping):
            return None
        active_rows: list[tuple[str, str]] = []
        for slot in bundle.get("slots") or ():
            if not isinstance(slot, Mapping) or slot.get("recalled"):
                continue
            sid = str(slot.get("sender_id") or "").strip()
            if not sid.isdigit():
                continue
            name = str(slot.get("display_name") or "").strip()
            active_rows.append((sid, name))
        if not active_rows:
            return None
        if candidates:
            cand_set = set(candidates)
            narrowed = [(sid, name) for sid, name in active_rows if sid in cand_set]
            unique = dict(narrowed)
            if len(unique) == 1:
                only_sid, only_name = next(iter(unique.items()))
                return only_sid, only_name or hint
            return None
        exact = [(sid, name) for sid, name in active_rows if hint in (sid, name)]
        matched = exact or [(sid, name) for sid, name in active_rows if hint and name and hint in name]
        unique = dict(matched)
        if len(unique) == 1:
            only_sid, only_name = next(iter(unique.items()))
            return only_sid, only_name or hint
        return None

    async def _resolve_group_member(self, call, hint):
        """Resolve one group member by QQ, nickname, card or relationship alias via shared GroupRosterService."""
        scope = self.context.scope
        group_id = str(scope.native_scope_id)
        if hint.isdigit():
            return hint, hint
        from .group_roster import group_roster_service, sanitize_roster_text
        roster = group_roster_service(self.application)
        roster_error = False
        rows = []
        try:
            snapshot = await roster.get_snapshot(
                self.event,
                call_action=call,
                platform_id=scope.platform,
                bot_self_id=scope.account_id,
                group_id=group_id,
                include_group_info=False,
                pass_self_id=False,
            )
        except Exception:  # noqa: BLE001 - 读不到成员列表时尝试本轮多目标槽位回退，否则要求给 QQ
            snapshot = None
            roster_error = True
        if snapshot is not None:
            if not snapshot.platform_roster_supported and not snapshot.members:
                roster_error = True
            else:
                rows = [
                    (member.user_id, member.nickname, member.card)
                    for member in snapshot.members
                    if member.user_id
                ]
        sanitized_hint = sanitize_roster_text(hint)
        match_hints = tuple(dict.fromkeys(h for h in (hint, sanitized_hint) if h))
        exact = [
            user_id for user_id, nickname, card in rows
            if any(candidate in (user_id, nickname, card) for candidate in match_hints)
        ]
        hits = exact or [
            user_id for user_id, nickname, card in rows
            if any(candidate and (candidate in nickname or candidate in card) for candidate in match_hints)
        ]
        if not hits:
            aliases = self._relationship_aliases(group_id)
            hits = [user_id for user_id, values in aliases.items() if hint in values]
        if len(hits) == 1:
            return hits[0], hint
        mt_hit = self._resolve_multitarget_member(hint, candidates=hits if len(hits) > 1 else None)
        if mt_hit is not None:
            return mt_hit
        if roster_error:
            raise TaskError("interaction_member_unavailable", "读不到群成员列表，请直接给 QQ 号。") from None
        if len(hits) > 1:
            raise TaskError("interaction_target_ambiguous", "匹配到多个人，请补充 QQ 号。")
        raise TaskError("interaction_target_not_found", "没有找到这个人，请补充 QQ 号。")

    def _relationship_aliases(self, group_id):
        """Known aliases for this group's members, never invented identities."""
        try:
            from companion_v2.relationships.group_network import route_owner_key
            scope = self.context.scope
            owner = route_owner_key(scope.installation_id, scope.platform, scope.bot_id,
                                    scope.account_id, group_id, self.context.role_binding.role.subject_id)
            network = self.application.messages.group_network.read_owner(owner)
        except Exception:  # noqa: BLE001 - optional local evidence must not block the platform read
            return {}
        members = network.get("members") if isinstance(network, dict) else None
        if not isinstance(members, dict):
            return {}
        result = {}
        for account_id, item in members.items():
            if not isinstance(item, dict):
                continue
            values = [str(entry.get("value") or "").strip()
                      for entry in item.get("aliases", ()) if isinstance(entry, dict)]
            result[str(account_id)] = tuple(value for value in values if value)
        return result

    async def _group_people(self, arguments) -> str:
        """Execute standalone single-install ``companion_v2_group_people`` strictly for current group."""
        if self.context.scope.kind is not ScopeKind.GROUP:
            raise TaskError("group_people_scope_required", "该工具仅限群聊使用。")
        group_id = str(self.context.scope.native_scope_id)
        from .group_roster import execute_group_people_query, group_roster_service
        from companion_v2.memory.person.service import read_group_person_clues

        runtime = getattr(self.application, "runtime", None)
        role_id = getattr(getattr(self.context, "role_binding", None), "role", None)
        role_subject = str(getattr(role_id, "subject_id", "") or role_id or "") or None
        clues = {}
        if runtime is not None:
            clues = await asyncio.to_thread(
                read_group_person_clues,
                runtime,
                group_id,
                None,
                platform=self.context.scope.platform,
                account_id=self.context.scope.account_id,
                bot_id=self.context.scope.bot_id,
                role_id=role_subject,
                include_msg_count=True,
            )
        aliases = self._relationship_aliases(group_id)
        roster = group_roster_service(self.application)
        _payload, compact_str = await execute_group_people_query(
            roster_service=roster,
            event=self.event,
            group_id=group_id,
            arguments=arguments,
            clues=clues,
            network_aliases=aliases,
        )
        return compact_str

    def assert_current(self):
        if (self.event.get_extra(CORE_REPLY_CONTEXT_EXTRA) is not self.state
                or self.state.get("prepared") is not self.prepared):
            raise TaskError("core_tool_context_changed", "the original admitted tool context changed")
        from .core_reply import assert_core_reply_connection
        assert_core_reply_connection(self.event)
        self.application.require_running()

    async def authorize(self, wrapper):
        native_event = getattr(getattr(wrapper, "context", None), "event", None)
        if native_event is not self.event or self.event.get_extra(CORE_REPLY_CONTEXT_EXTRA) is not self.state:
            raise TaskError("core_tool_event_mismatch", "tool execution belongs to another native event")
        self.assert_current()
        result = await self.state["authorize"](self.prepared)
        if not isinstance(result, Outcome):
            raise TypeError("core tool authorization must return an Outcome")
        require(result)

    async def call(self, action, wrapper, arguments, *, fixed_prompt_guided=False):
        guided_action = action if fixed_prompt_guided else None
        result = None
        try:
            self._latch_group_skip(wrapper, action, arguments)
            await self.authorize(wrapper)
            from companion_v2.conversation.behavior.service import ANNOTATIONS
            if (self.state.get("group_participation", {}).get("mode") == "skip"
                    and action not in ANNOTATIONS and action != "group.participation.choose"):
                raise TaskError("group_participation_skipped", "this group turn chose to keep listening")
            offered = next((item for item in await self._catalog_async() if item.spec.action == action), None)
            if offered is None:
                if action in TOOL_FIELDS and self._legacy_agenda_allowed(action):
                    offered = _OfferedTool(specification(action, *TOOL_FIELDS[action]), "agenda")
                elif is_low_freq_private_capability(action) and bool(_field(self.prepared, "consolidate_low_freq_tools", False)):
                    offered = next(
                        (item for item in await self._catalog_async(include_folded_capabilities=True)
                         if item.spec.action == action),
                        None,
                    )
            if offered is None:
                raise TaskError("core_tool_unavailable", "this tool is no longer authorized for this event")
            if self._ephemeral_non_persistent_group() and (
                offered.owner in _EPHEMERAL_DISALLOWED_GROUP_OWNERS
                or action in _EPHEMERAL_DISALLOWED_GROUP_ACTIONS
            ):
                raise TaskError("core_tool_unavailable", "this tool is unavailable in non-whitelisted temporary groups")
            native_arguments = arguments
            hitchhike_caption = ""
            if action in IMAGE_ACTIONS and isinstance(arguments, dict) and "caption" in arguments:
                raw_caption = arguments.get("caption")
                arguments = {k: v for k, v in arguments.items() if k != "caption"}
                if isinstance(raw_caption, str):
                    hitchhike_caption = " ".join(raw_caption.split()).strip()[:300]
            await _validate_tool_arguments_async(offered.spec.parameters_json, arguments)
            requested_action = action
            image_call_id = native_call_id(wrapper, action, native_arguments) if action in IMAGE_ACTIONS else None
            if action in {"image.generate", "image.edit"}:
                from .core_reply_image_prompt import resolve_identity_reference_call
                current_catalog = await self._catalog_async()
                action, arguments = resolve_identity_reference_call(
                    self, action, arguments, catalog=current_catalog,
                )
                offered = next((item for item in current_catalog if item.spec.action == action), None)
                if offered is None:
                    raise TaskError("core_tool_unavailable", "the identity-reference image route is unavailable")
                await _validate_tool_arguments_async(offered.spec.parameters_json, arguments)
            if offered.owner == "participation":
                result = self.choose_participation(wrapper, arguments)
            elif action not in ANNOTATIONS:
                self.state["_business_tools_started"] = True
            if offered.owner == "participation":
                pass
            elif offered.owner == "behavior":
                from .core_reply_behavior import execute_core_behavior
                result = execute_core_behavior(self, action, arguments, native_call_id(wrapper, action, arguments))
            elif offered.owner == "evidence":
                result = await self.evidence()
            elif offered.owner == "phone":
                result = self._phone_task(action, arguments)
            elif offered.owner == "contact_pause":
                from companion_v2.proactive.contact_pause import command as pause_contact
                original = _field(self.prepared, "native_input")
                if arguments["action"] == "status":
                    result = pause_contact(self.application, self.context, original, **arguments)
                else:
                    result = executor_for(self.application).local(
                        self, native_call_id(wrapper, action, arguments), action, arguments,
                        lambda _: pause_contact(self.application, self.context, original, **arguments))
            elif offered.owner == "state_review":
                maintenance = self.application.state_maintenance
                if arguments["action"] == "status":
                    result = maintenance.review_command(self.context, **arguments)
                else:
                    result = executor_for(self.application).local(
                        self, native_call_id(wrapper, action, arguments), action, arguments,
                        lambda _: maintenance.review_command(self.context, **arguments))
            elif offered.owner == "interaction":
                result = await self.poke(arguments)
            elif offered.owner == "self_profile":
                result = await self._execute_self_profile(arguments)
            elif offered.owner == "background_research":
                from .core_reply_background_research import execute_core_background_research
                try:
                    call_id = native_call_id(wrapper, action, arguments)
                except TaskError:
                    call_id = "subagent-" + digest([self.turn_id, action, arguments])[:16]
                receipt_json = await execute_core_background_research(self, wrapper, call_id, arguments)
                await self.authorize(wrapper)
                return receipt_json
            elif offered.owner == "group_people":
                compact_json = await self._group_people(arguments)
                await self.authorize(wrapper)
                return compact_json
            elif offered.owner == "group_silence":
                reason = " ".join(str(arguments.get("reason") or "").split())[:120]
                admission = _field(self.prepared, "group_admission", {}) or {}
                group_trigger = _field(self.prepared, "group_trigger")
                if self._mention_force_reply_enabled() and self._addressed_group_turn(admission, group_trigger):
                    result = {
                        "state": "declined",
                        "effect": "none",
                        "code": "explicit_mention_requires_reply",
                        "reason": "本轮属于群内明确点名必答消息，请简短自然回应对方。",
                    }
                else:
                    self.state["silent_suppressed"] = True
                    self.state["voluntary_silence_reason"] = reason or "model_chose_silence"
                    result = {
                        "state": "succeeded",
                        "effect": "none",
                        "silent_suppressed": True,
                        "reason": self.state["voluntary_silence_reason"],
                        "next_step": "stop_without_output",
                    }
                await self.authorize(wrapper)
                return encode(result)
            elif offered.owner == "capability_dispatch":
                full_offered = await self._catalog_async(include_folded_capabilities=True)
                allowed_actions = frozenset(
                    item.spec.action for item in full_offered
                    if is_low_freq_private_capability(item.spec.action)
                )
                target_action, target_args = resolve_capability_dispatch_call(
                    arguments,
                    allowed_actions=allowed_actions,
                )
                return await self.call(target_action, wrapper, target_args)
            elif offered.owner == "agenda":
                try:
                    canonical_action, canonical_args = resolve_agenda_action(action, arguments)
                except AgendaError as error:
                    raise TaskError(error.code, str(error)) from error
                require(self.application.agenda.policy.feature_access(
                    self.context.actor, scope=self.context.scope,
                    action=canonical_action, observed_at=self.application.tasks.now(),
                ))
                if canonical_action in READ_ACTIONS:
                    result = self._read("agenda", canonical_action, canonical_args)
                else:
                    call_id = native_call_id(wrapper, action, arguments)
                    result = executor_for(self.application).local(
                        self, call_id, canonical_action, canonical_args,
                        lambda identifier: self._command("agenda", canonical_action, canonical_args, call_id, identifier),
                    )
            elif offered.owner == "external":
                external = getattr(self.application.tools, "external", None)
                provider = external.providers.get(action) if external is not None else None
                if provider is not None:
                    external.admit(provider.descriptor, self.context, self.application.tasks.now())
                if action in ("image.edit", "image.mask_edit"):
                    # An explicit empty inbound selection means this edit only
                    # uses saved reference_ids. Capturing every current/quoted
                    # image first can fail on an unrelated local quoted file
                    # (host_image_location_invalid) before the reference edit
                    # ever starts.
                    only_saved_references = (
                        action == "image.edit"
                        and arguments.get("reference_indices") == []
                        and bool(arguments.get("reference_ids"))
                    )
                    if not only_saved_references:
                        from .core_reply_media import prepare_native_input_images
                        await prepare_native_input_images(self, wrapper)
                if action in ("reality.camera.observe", "content.work.create", "content.work.save_candidate"):
                    await self.wait_source()
                call_id = image_call_id or native_call_id(wrapper, action, arguments)
                if action in IMAGE_ACTIONS:
                    from .core_reply_image_prompt import (append_image_scene_context,
                                                           prepare_image_scene_context,
                                                           should_attach_image_scene_context)
                    if should_attach_image_scene_context(action, arguments):
                        if not self.state.get("_image_scene_context"):
                            await prepare_image_scene_context(self)
                        append_image_scene_context(self, action, arguments)
                if action in IMAGE_ACTIONS:
                    if isinstance(arguments, dict):
                        arguments.pop("explicit_scene_override", None)
                    from .core_reply_followup_guard import mark_active_turn_heavy
                    mark_active_turn_heavy(self.event, reason=action)
                    from .native_extensions.image_enrichment import image_enrichment_context
                    with image_enrichment_context(self.prepared, self.context, guided_action=guided_action):
                        result = await executor_for(self.application).execute(self, call_id, action, arguments)
                else:
                    result = await executor_for(self.application).execute(self, call_id, action, arguments)
                    if (
                        action == "qzone.post.publish"
                        and isinstance(result, Mapping)
                        and result.get("state") in {"succeeded", "unknown"}
                    ):
                        from .core_reply_image_delivery import observe_generated_image_publication
                        observe_generated_image_publication(self, arguments)
            elif offered.owner == "authoring":
                from .core_reply_authoring import execute_core_authoring
                result = await execute_core_authoring(self, wrapper, native_call_id(wrapper, action, arguments),
                                                      action, arguments)
            elif offered.owner == "bookshelf":
                from .core_reply_bookshelf import execute_core_bookshelf
                result = await execute_core_bookshelf(self, wrapper, native_call_id(wrapper, action, arguments),
                                                      action, arguments)
            elif offered.owner == "source":
                from .core_reply_sources import execute_core_source_read
                result = await execute_core_source_read(self, native_call_id(wrapper, action, arguments), arguments)
            elif offered.owner == "diagnostics":
                from .core_reply_diagnostics import execute_core_diagnostic
                result = await execute_core_diagnostic(self, native_call_id(wrapper, action, arguments), action, arguments)
            elif offered.owner == "weather":
                session = self

                class WeatherRead:
                    def validate(self):
                        session.assert_current()
                        require(session.application.tasks.check_context_access(session.context,
                            action="conversation.reply", observed_at=session.application.tasks.now()))

                result = await self.application.tools.weather.execute(WeatherRead(), self.context,
                    arguments, observed_at=self.application.tasks.now())
            elif offered.owner == "news":
                call_id = native_call_id(wrapper, action, arguments)
                news = self.application.tools.semantic.news_context
                result = await executor_for(self.application).local_async(self, call_id, action, arguments,
                    lambda: news.lookup_native(self.context, self.turn_id, call_id, arguments["query"]))
                result = news.validate_native(self.context, result)
            elif offered.owner == "semantic":
                call_id = native_call_id(wrapper, action, arguments)
                if action == "slang.learn":
                    await self.wait_source()
                semantic = self.application.tools.semantic
                read_only_semantic = not getattr(self, "_persist_group_dir", True)
                explicit_sticker = False
                if read_only_semantic and action == "reaction.search":
                    from .core_reply_reaction_delivery import _bundle_explicit_sticker
                    turn_bundle = (
                        _field(self.prepared, "laya_turn_bundle")
                        or _field(self.prepared, "turn_intent_bundle")
                    )
                    explicit_sticker = _bundle_explicit_sticker(turn_bundle)
                operation, result = await executor_for(self.application).local_async_operation(
                    self, call_id, action, arguments,
                    lambda owner_id: (
                        semantic.execute_native(
                            self.context, self.turn_id, owner_id, action, arguments,
                            read_only=True,
                            **({"explicit_request": True} if explicit_sticker else {}),
                        )
                        if read_only_semantic
                        else semantic.execute_native(
                            self.context, self.turn_id, owner_id, action, arguments
                        )
                    ),
                    effectful=action == "slang.learn",
                )
                owner_id = operation.get("owner_call_id", call_id)
                result = (
                    semantic.validate_native(
                        self.context, self.turn_id, owner_id, action, result, read_only=True
                    )
                    if read_only_semantic
                    else semantic.validate_native(
                        self.context, self.turn_id, owner_id, action, result
                    )
                )
                if result["state"] == "succeeded" and action == "reaction.search":
                    reaction = self.state.get("_reaction_reply")
                    if isinstance(reaction, dict):
                        reaction["attempted"] = True
                    result["_images"] = (
                        semantic.reactions.native_images(
                            self.context, self.turn_id, owner_id, result["payload"],
                            verify_offer=False,
                        )
                        if read_only_semantic
                        else semantic.reactions.native_images(
                            self.context, self.turn_id, owner_id, result["payload"]
                        )
                    )
                    from .core_reply_reactions import offer_core_reactions
                    offer_core_reactions(self.event, self, operation, result["payload"], result["_images"])
            elif ((offered.owner == "memory" and action not in MEMORY_READ_ACTIONS)
                    or action in ("calendar.command", "role.growth.propose", "role.growth.revise",
                                  "relationship.memory.propose", "group.memory.remember", "group.memory.retract")):
                call_id = native_call_id(wrapper, action, arguments)
                if offered.owner in ("calendar", "growth", "relationships", "group"):
                    await self.wait_source()
                result = await asyncio.to_thread(
                    executor_for(self.application).local,
                    self,
                    call_id,
                    action,
                    arguments,
                    lambda identifier: self._command(offered.owner, action, arguments, call_id, identifier),
                )
            else:
                result = await asyncio.to_thread(self._read, offered.owner, action, arguments)
            await self.authorize(wrapper)
            images = result.pop("_images", ())
            if images:
                if offered.owner == "external" and action in IMAGE_ACTIONS and result.get("state") == "succeeded":
                    auto_outcome = await self._maybe_auto_send_generated_images(
                        action, call_id, result, images, caption=hitchhike_caption,
                    )
                    if auto_outcome is not None:
                        return auto_outcome
                    from .core_reply_image_delivery import offer_generated_images_async
                    artifact_ids = result.get("artifact_ids", ())
                    if len(artifact_ids) == len(images):
                        await offer_generated_images_async(
                            self,
                            native_tool_name(requested_action),
                            call_id,
                            artifact_ids,
                        )
                return CallToolResult(content=[TextContent(type="text", text=encode(result)),
                    *(ImageContent(type="image", data=native_image_data(image), mimeType=image.descriptor.mime_type)
                      for image in images)])
            return encode(result)
        except TaskError as error:
            if isinstance(result, dict) and result.get("effect") in ("committed", "unknown"):
                return encode({key: value for key, value in {**result, "material_state": "unavailable", "code": error.code}.items()
                               if key in {"state", "effect", "invocation_id", "operation_id", "receipt_ref", "material_state",
                                          "code", "retry_disposition", "reason", "next_step"}})
            payload = {
                "state": "failed", "effect": "none", "code": error.code,
                "retry_disposition": "input_invalid" if error.code == "invalid_tool_arguments" else "stop",
            }
            denial_reason = _GROUP_ADMIN_DENIAL_REASONS.get(error.code)
            if denial_reason:
                payload["reason"] = denial_reason
            else:
                from companion_v2.conversation.tool_failures import failure_guidance
                guidance = failure_guidance(error.code, "failed", action=action)
                if guidance:
                    payload.update(guidance)
            return encode(payload)
        except (ValueError, ValidationError):
            return encode({"state": "failed", "effect": "none", "code": "invalid_tool_arguments",
                           "retry_disposition": "input_invalid"})

    def _auto_send_abort_reason(self) -> str | None:
        if self.state.get("recall_aborted"):
            return "recall_aborted"
        if self.state.get("soft_barge_in_aborted"):
            return "soft_barge_in_aborted"
        if self.state.get("silent_suppressed"):
            return "silent_suppressed"
        if self.state.get("reply_interrupted"):
            return "reply_interrupted"
        return None

    async def _maybe_auto_send_generated_images(
        self,
        action,
        call_id,
        result,
        images,
        *,
        caption: str = "",
    ):
        """Deliver generated images directly when ``image_delivery_mode == 'auto_send'``.

        Every group delivery passes through ``enforce_group_image_review_gate``
        (fail-closed) before touching the platform wire so ``auto_send`` can
        never bypass group NSFW image review. Group auto-send images ALWAYS
        carry ``Reply(id)`` quoting the requesting member's bubble via
        ``prepare_core_reply_outbound_message`` and support optional caption
        hitchhiking or bundled image+text delivery.
        """
        from companion_v2.conversation.media.output_settings import effective_settings
        try:
            prefs = await asyncio.to_thread(effective_settings, self.application.runtime, self.context)
        except Exception:
            prefs = {"image_delivery_mode": "auto_send", "inspect_generated_image": False}
        if prefs.get("image_delivery_mode", "auto_send") != "auto_send":
            return None
        command = self.state.get("functional_command")
        if getattr(command, "intent", None) == "manage_native":
            return None
        send_fn = self.state.get("_original_send") or getattr(self.event, "send", None)
        if not callable(send_fn):
            return None

        abort_reason = self._auto_send_abort_reason()
        if abort_reason is not None:
            result["delivered"] = False
            result["delivery_mode"] = "auto_send"
            result["aborted"] = True
            result["abort_reason"] = abort_reason
            result["status_summary"] = "当前回复已中止（消息已撤回、静默或被打断），已取消图片自动发送。"
            return encode(result)

        from astrbot.core.message.components import Image as _AstrImage, Plain as _AstrPlain
        from astrbot.core.message.message_event_result import MessageChain
        from .core_reply import assert_core_reply_connection
        from .core_reply_idempotency import record_core_reply_delivery
        from .core_reply_image_review_gate import enforce_group_image_review_gate
        from .core_reply_outbound import prepare_core_reply_outbound_message

        encoded_images = await asyncio.to_thread(lambda: [(img, native_image_data(img)) for img in images])
        image_pairs = []
        chain_parts = []
        for img, b64 in encoded_images:
            comp = _AstrImage.fromBase64(b64)
            image_pairs.append((comp, img, b64))
            chain_parts.append(comp)
        chain = MessageChain(chain=chain_parts)

        gate_outcome = await enforce_group_image_review_gate(
            self.event,
            chain,
            source="auto_send",
        )
        if gate_outcome.blocked_count > 0 and gate_outcome.message is None:
            result["delivered"] = False
            result["delivery_mode"] = "auto_send"
            result["blocked_by_image_review"] = True
            result["image_review_reason"] = gate_outcome.notice
            result["status_summary"] = (
                f"图片已生成，但未通过群聊安全审核（{gate_outcome.notice}），已拦截群聊发送。"
                "请勿重复调用生图工具，也不要尝试通过其他工具绕过发送。"
            )
            return encode(result)

        outbound = gate_outcome.message
        allowed_ids = {id(comp) for comp in getattr(outbound, "chain", ())}
        delivered_indices = [index for index, (comp, _, _) in enumerate(image_pairs) if id(comp) in allowed_ids]
        delivered_count = len(delivered_indices)

        clean_caption = " ".join(str(caption or "").split()).strip()[:300]
        wants_bundle = bool(prefs.get("image_bundle_with_first_text", False)) and not clean_caption
        unmanaged_stream = (
            wants_bundle
            and delivered_count > 0
            and _is_unmanaged_native_stream(self.event, self.state)
        )
        if unmanaged_stream:
            logger.info(
                "[CompanionV2][image] stage=auto_send event_ref=%s action=fallback_direct_send "
                "reason=unmanaged_native_stream",
                (self.prepared or {}).get("event_ref", "unknown") if isinstance(self.prepared, Mapping) else "unknown",
            )
        bundle_with_text = wants_bundle and not unmanaged_stream
        if bundle_with_text and delivered_count > 0:
            pending_list = self.state.setdefault("_pending_auto_send_images", [])
            if isinstance(pending_list, list):
                pending_list.extend(list(getattr(outbound, "chain", ())))
                self.state["_pending_auto_send_meta"] = {
                    "action": action,
                    "artifact_ids": tuple(result.get("artifact_ids") or ()),
                    "delivered_indices": tuple(delivered_indices),
                }
                result["delivered"] = True
                result["delivery_mode"] = "bundled_with_text"
                result["bundled_with_first_text"] = True
                result["delivered_image_count"] = delivered_count
                result["status_summary"] = (
                    f"图片已准备完毕（共 {delivered_count} 张），将随你的首条文字配文和引用锚点同气泡合发。"
                    "请直接用自然语言配文回复，不要重复调用生图工具或 send_message_to_user。"
                )
                return encode(result)

        if clean_caption and delivered_count > 0:
            raw_parts = list(getattr(outbound, "chain", ()))
            raw_parts.append(_AstrPlain(clean_caption))
            derive = getattr(outbound, "derive", None)
            outbound = derive(raw_parts) if callable(derive) else MessageChain(chain=raw_parts)

        # Apply outbound quote/mention/order plan so group auto_send images ALWAYS
        # carry Reply(id) quoting the requesting user's bubble (and order caption cleanly).
        outbound = prepare_core_reply_outbound_message(
            self.event,
            self.prepared,
            outbound,
            force_group_quote_for_media=True,
        )

        authorize_delivery = self.state.get("_authorize_delivery")
        if callable(authorize_delivery):
            await authorize_delivery()
        assert_core_reply_connection(self.event)

        abort_reason = self._auto_send_abort_reason()
        if abort_reason is not None:
            result["delivered"] = False
            result["delivery_mode"] = "auto_send"
            result["aborted"] = True
            result["abort_reason"] = abort_reason
            result["status_summary"] = "当前回复已中止（消息已撤回、静默或被打断），已取消图片自动发送。"
            return encode(result)

        pace_qq = self.state.get("_pace_qq_send")
        if callable(pace_qq):
            await pace_qq(current_has_record=False)
            abort_reason = self._auto_send_abort_reason()
            if abort_reason is not None:
                result["delivered"] = False
                result["delivery_mode"] = "auto_send"
                result["aborted"] = True
                result["abort_reason"] = abort_reason
                result["status_summary"] = "当前回复已中止（消息已撤回、静默或被打断），已取消图片自动发送。"
                return encode(result)

        from .core_reply import (
            is_ambiguous_onebot_send_error,
            is_definite_platform_rejection,
        )
        from .core_reply_steering import (
            claim_steering_first_bubble,
            mark_steering_side_effect_executed,
        )
        if not claim_steering_first_bubble(self.event):
            result["delivered"] = False
            result["delivery_mode"] = "auto_send"
            result["aborted"] = True
            result["abort_reason"] = "steering_aborted"
            result["status_summary"] = "当前回复已中止（首字前实时补话打断），已取消图片自动发送。"
            return encode(result)
        mark_steering_side_effect_executed(
            self.event,
            f"auto_send:{action}",
            side_effect=SideEffect.MESSAGE_DELIVERY,
            effect="unknown",
        )
        if "send_attempts" in self.state:
            self.state["send_attempts"] += 1
        notify = self.state.get("_notify_part") or self.state.get("_notify_delivery")
        if callable(notify):
            notify("started")
        try:
            send_result = await send_fn(outbound)
        except BaseException as error:
            if is_definite_platform_rejection(error):
                send_result = False
            elif is_ambiguous_onebot_send_error(error):
                self.state["send_ambiguous_ack"] = self.state.get("send_ambiguous_ack", 0) + 1
                if callable(notify):
                    try:
                        notify("unknown", continuing=True, ambiguous=True)
                    except TypeError:
                        try:
                            notify("unknown", continuing=True)
                        except TypeError:
                            notify("unknown")
                record_qq = self.state.get("_record_qq_send")
                if callable(record_qq):
                    try:
                        record_qq(had_record=False)
                    except TypeError:
                        record_qq()
                from .core_reply_idempotency import record_turn_delivery
                record_turn_delivery(
                    self.event,
                    tool=f"companion_v2_{action.replace('.', '_')}",
                    target_session=getattr(self.event, "unified_msg_origin", ""),
                    current_session=getattr(self.event, "unified_msg_origin", ""),
                    modality="media_and_text" if clean_caption else "media_only",
                    has_text=bool(clean_caption),
                    has_mention=False,
                    has_media=True,
                    has_generated_image=True,
                    finish_turn=False,
                    confirmed=False,
                )
                if clean_caption:
                    from .core_reply_native_send import _remember_sent_text
                    _remember_sent_text(self.event, MessageChain(chain=[_AstrPlain(clean_caption)]))
                ambiguous_summary = (
                    "图片与配文已同气泡发送，平台返回了模糊回执（大概率已送达，请勿重画或重复发送相同配文）；"
                    "如无必须补充的新内容，请仅输出 <pc_turn_done/> 静默结束本轮。"
                    if clean_caption
                    else "图片已发送，平台返回了模糊回执（大概率已送达，请勿重画或重发），请直接自然配文回应。"
                )
                ambiguous_payload = {
                    **result,
                    "delivery_status": "ambiguous_ack",
                    "delivered": None,
                    "delivered_image_count": 0,
                    "delivery_mode": "auto_send",
                    "non_fatal_ambiguous_ack": True,
                    "status_summary": ambiguous_summary,
                    "retry_disposition": "stop",
                }
                if prefs.get("inspect_generated_image", False):
                    allowed_contents = [
                        ImageContent(type="image", data=b64, mimeType=img.descriptor.mime_type)
                        for comp, img, b64 in image_pairs
                        if id(comp) in allowed_ids
                    ]
                    if allowed_contents:
                        return CallToolResult(
                            content=[TextContent(type="text", text=encode(ambiguous_payload)), *allowed_contents]
                        )
                return encode(ambiguous_payload)
            else:
                self.state["send_unknown"] = self.state.get("send_unknown", 0) + 1
                if callable(notify):
                    notify("unknown")
                if not isinstance(error, Exception):
                    raise
                return encode({
                    **result,
                    "delivery_status": "unknown",
                    "delivered": None,
                    "delivered_image_count": 0,
                    "delivery_mode": "auto_send",
                    "status_summary": "图片已生成，平台发送结果待核对。不要重复生图或投递。",
                    "retry_disposition": "stop",
                })
        if send_result is False:
            if "send_failed" in self.state:
                self.state["send_failed"] += 1
            if callable(notify):
                notify("failed")
            failed_artifacts = [aid for aid in (result.get("artifact_ids") or ()) if aid]
            if failed_artifacts:
                self.state.setdefault("_auto_send_failed_artifacts", set()).update(failed_artifacts)
            return None
        if callable(notify):
            try:
                notify("returned", result=send_result, part=outbound)
            except TypeError:
                notify("returned", part=outbound)
        record_qq = self.state.get("_record_qq_send")
        if callable(record_qq):
            record_qq(had_record=False)
        record_core_reply_delivery(self.event, outbound)
        from .core_reply_idempotency import record_turn_delivery
        record_turn_delivery(
            self.event,
            tool=f"companion_v2_{action.replace('.', '_')}",
            target_session=getattr(self.event, "unified_msg_origin", ""),
            current_session=getattr(self.event, "unified_msg_origin", ""),
            modality="media_and_text" if clean_caption else "media_only",
            has_text=bool(clean_caption),
            has_mention=False,
            has_media=True,
            has_generated_image=True,
            finish_turn=False,
            confirmed=True,
        )
        if "send_returns" in self.state:
            self.state["send_returns"] += 1

        artifact_ids = result.get("artifact_ids", ())
        if delivered_indices and len(artifact_ids) == len(image_pairs):
            from .core_reply_image_delivery import record_auto_generated_images
            record_auto_generated_images(self, artifact_ids, delivered_indices)
        result["delivered"] = True
        result["delivery_mode"] = "auto_send"
        result["delivered_image_count"] = delivered_count
        if clean_caption:
            result["caption_delivered"] = True
        if gate_outcome.blocked_count > 0:
            result["blocked_image_count"] = gate_outcome.blocked_count
            result["image_review_reason"] = gate_outcome.notice
        if clean_caption:
            result["status_summary"] = (
                f"图片与配文已同气泡自动投递给当前会话（共 {delivered_count} 张，已带引用）。"
                "请勿重复调用生图工具或重复发相同配文；若无需补充，简短自然收尾即可。"
            )
        else:
            result["status_summary"] = (
                f"图片生成并已自动投递给当前会话（共 {delivered_count} 张）。"
                "请勿重复调用生图工具，也无需再调用 send_message_to_user，直接用自然语言配文回复即可。"
            )
        if prefs.get("inspect_generated_image", False):
            allowed_contents = [
                ImageContent(type="image", data=b64, mimeType=img.descriptor.mime_type)
                for comp, img, b64 in image_pairs
                if id(comp) in allowed_ids
            ]
            if allowed_contents:
                return CallToolResult(content=[TextContent(type="text", text=encode(result)), *allowed_contents])
        return encode(result)

    def _phone_task(self, action, arguments):
        """Register one due phone task; execution happens in the background loop."""
        app, context = self.application, self.context
        service = getattr(app, "phone_actions", None)
        if service is None or not service.available(context):
            return {
                "state": "unavailable",
                "available": False,
                "effect": "none",
                "code": "phone_screen_unavailable" if action == PHONE_SCREEN_ACTION else "phone_unavailable",
                "reason": (
                    "当前手机屏幕通道暂不可用或设备离线，无法读取实时手机画面。"
                    if action == PHONE_SCREEN_ACTION
                    else "当前手机操作通道暂不可用或设备离线，无法登记手机任务。"
                ),
            }
        from .core_reply_steering import mark_steering_side_effect_executed
        if action == PHONE_SCREEN_ACTION:
            mark_steering_side_effect_executed(
                self.event,
                action,
                side_effect=SideEffect.EXTERNAL_DEVICE,
                effect="unknown",
            )
            document = service.create_screen_read(context, arguments["question"], request_id=self.turn_id)
            if document["state"] != "active":
                return {"state": document["state"], "effect": "none", "payload": document,
                        "reason": "本轮已登记过读屏请求，请查看原回执。"}
            return {"state": "queued", "effect": "committed", "payload": document,
                    "next_step": PHONE_QUEUED_NEXT_STEP,
                    "reason": "读屏请求已登记，解读结果会发回当前私聊。"}
        goal = arguments.get("goal")
        if not isinstance(goal, str) or not goal.strip():
            raise TaskError("invalid_tool_arguments", "a phone task needs a goal")
        mark_steering_side_effect_executed(
            self.event,
            action,
            side_effect=SideEffect.EXTERNAL_DEVICE,
            effect="unknown",
        )
        original = _field(self.prepared, "native_input")
        message = str(_field(original, "text", "")).strip().rstrip("。！!")
        resumed = arguments.get("resume_checkout") is True
        revised = arguments.get("revise_current") is True
        delay = arguments.get("delay_minutes")
        options = {"revise_current": True} if revised else {}
        if arguments.get("continue_previous") is True or message in ("继续", "重试"):
            options = {"continue_previous": True}
        document = service.create(context, goal,
                                  delay_minutes=delay if revised else int(delay or 0),
                                  max_steps=arguments.get("max_steps"),
                                  shopping=arguments.get("shopping") is True or resumed,
                                  resume_checkout=resumed, **options)
        return {"state": "queued", "effect": "committed", "payload": document,
                "next_step": PHONE_QUEUED_NEXT_STEP,
                "reason": ("已更新手机任务的目标。后续进展以新的回执为准。" if document.get("revised")
                           else "手机任务已登记，后续进展以手机回执为准。")}

    def _read(self, owner, action, arguments):
        app, context = self.application, self.context
        if owner == "agenda":
            if context.audience.recipients != (context.actor.subject,):
                raise TaskError("private_result_required", "agenda reads require the original private audience")
            target = AgendaTarget(context.scope, context.role_binding.role, context.actor.subject)
            parameters = dict(arguments)
            if action == "memo.list" and "after" in parameters:
                parameters["after"] = memo_cursor(parameters["after"])
            readers = {"memo.read": app.agenda.read_memo, "memo.list": app.agenda.list_memos,
                       "reminder.read": app.agenda.read_reminder, "reminder.list": app.agenda.list_reminders,
                       "operation.lookup": app.agenda.receipt}
            payload = require(readers[action](context.actor, target=target, observed_at=app.tasks.now(), **parameters))
            if action == "reminder.read":
                payload = app.agenda.present_reminder(payload)
            elif action == "reminder.list":
                payload = tuple(app.agenda.present_reminder(item) for item in payload)
            return {"state": "succeeded", "effect": "none", "payload": payload}
        if owner == "memory":
            memory = app.tools.memory
            memory.memory.query.begin(context, "memory:" + self.turn_id)
            result, _ = memory.execute(context, self.turn_id, "read", action, arguments)
            return result
        if owner == "calendar":
            payload = app.tools.calendar.calendar.inventory(context, **{"limit": 20, **arguments})
            return {"state": "succeeded", "effect": "none", "payload": payload}
        if owner in ("growth", "timeline"):
            reader = getattr(app.tools, owner)
            result, _ = reader.execute(context, self.turn_id, "read", action, arguments)
            return result
        reader = app.tools.group_memory if owner == "group" else app.tools.acquaintance
        result, _ = reader.execute(context, self.turn_id, "read", action, arguments)
        return result

    def _command(self, owner, action, arguments, call_id, identifier):
        app, context = self.application, self.context
        if owner == "memory":
            memory = app.tools.memory
            memory.memory.query.begin(context, "memory:" + self.turn_id)
            result, _ = memory.execute(context, self.turn_id, call_id, action, arguments)
            return result
        if owner in ("calendar", "growth", "relationships", "group"):
            reader = app.tools.group_memory if owner == "group" else getattr(app.tools, owner)
            result, _ = reader.execute(context, self.turn_id, call_id, action, arguments)
            return result
        if context.audience.recipients != (context.actor.subject,):
            raise TaskError("private_result_required", "agenda commands require the original private audience")
        target = AgendaTarget(context.scope, context.role_binding.role, context.actor.subject)
        operation = OperationRef(identifier, "agenda", target.scope, VersionRef(identifier, 1), identifier)
        parameters = dict(arguments)
        if "schedule" in parameters:
            parameters["schedule"] = AgendaRoleSession._schedule(parameters["schedule"])
        common = {"target": target, "operation": operation, "expected_role_revision": context.role_binding.revision,
                  "observed_at": app.tasks.now()}
        if action == "memo.create":
            receipt = require(app.agenda.create_memo(context.actor, memo_id="memo-" + identifier,
                                                    **common, **parameters))
        elif action.startswith("memo."):
            if action == "memo.edit":
                changes = dict(parameters["changes"])
                if "schedule" in changes:
                    changes["schedule"] = AgendaRoleSession._schedule(changes["schedule"])
                parameters["changes"] = changes
            receipt = require(app.agenda.change_memo(context.actor, action=action.split(".", 1)[1],
                                                     **common, **parameters))
        elif action == "reminder.create":
            receipt = require(app.agenda.create_reminder(context.actor, reminder_id="reminder-" + identifier,
                                                        **common, **parameters))
        else:
            receipt = require(app.agenda.change_reminder(context.actor, action=action.split(".", 1)[1],
                                                       **common, **parameters))
        return {"state": "succeeded", "effect": "committed", "payload": receipt,
                "operation_id": receipt.operation_id}


@dataclass(frozen=True)
class PrefetchedCoreReplyTools:
    """Off-loop tool manifest and scene data ready for deterministic application."""

    session: CoreReplyToolSession
    offered: tuple[Any, ...]
    image_values: Any
    image_scene_context: dict[str, Any] | None = None
    image_reference_material: Any = _UNSET
    reaction_inputs: Any = _UNSET
    group_pre_gate: Any = _UNSET
    unfolded_offered: tuple[Any, ...] | None = None


def _host_uses_tool_search(session, req, event):
    """Avoid nesting our proxy inside AstrBot's own deferred tool search."""
    if (_field(session.prepared, "tool_schema_mode") == "deferred_tool_search"
            or getattr(req, "tool_schema_mode", None) == "deferred_tool_search"):
        return True
    mounted = getattr(getattr(req, "func_tool", None), "tools", ())
    if any(getattr(tool, "name", "") == "astrbot_tool_search" for tool in mounted):
        return True
    get_config = getattr(getattr(session, "native_context", None), "get_config", None)
    if not callable(get_config):
        return False
    try:
        origin = getattr(event, "unified_msg_origin", None)
        config = get_config(origin) if origin else get_config()
        settings = config.get("provider_settings") if isinstance(config, Mapping) else None
        return isinstance(settings, Mapping) and settings.get("tool_schema_mode") == "deferred_tool_search"
    except Exception:
        return False


def inject_core_reply_tools(event, req, *, application, provision_image_access: bool = True,
                            provision_extension_access: bool = True, precomputed_catalog=None,
                            precomputed_image_tools=_UNSET,
                            precomputed_image_reference_material=_UNSET,
                            precomputed_reaction_inputs=_UNSET,
                            precomputed_group_pre_gate=_UNSET,
                            prefetched: PrefetchedCoreReplyTools | None = None):
    """Copy the request's ToolSet and append authorized tools for this event only."""
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(state, dict):
        return ()
    notes = state.setdefault("_turn_notes", {})
    if isinstance(notes, dict):
        notes.pop("reactions", None)
        notes.pop("image", None)
    else:
        state["_turn_notes"] = {}
    from .core_reply_image_prompt import apply_image_scene_context, core_image_tools, inject_core_image_prompt
    precomputed_unfolded = None
    if isinstance(prefetched, PrefetchedCoreReplyTools):
        session = prefetched.session
        state["_tool_session"] = session
        if prefetched.image_scene_context is not None:
            apply_image_scene_context(state, prefetched.image_scene_context)
        private_chat = session.context.scope.kind is ScopeKind.PRIVATE
        profile = session.private_tool_profile
        offered = prefetched.offered
        image_values = prefetched.image_values
        precomputed_image_reference_material = prefetched.image_reference_material
        precomputed_reaction_inputs = prefetched.reaction_inputs
        precomputed_group_pre_gate = prefetched.group_pre_gate
        precomputed_unfolded = prefetched.unfolded_offered
    else:
        session = state.get("_tool_session")
        if (not isinstance(session, CoreReplyToolSession) or session.application is not application
                or session.prepared is not state.get("prepared")):
            session = CoreReplyToolSession(event, state, application)
            state["_tool_session"] = session
        private_chat = session.context.scope.kind is ScopeKind.PRIVATE
        profile = session.private_tool_profile
        custom_groups = session.private_tool_groups if profile == "custom" else frozenset()
        if (provision_extension_access and private_chat
                and (profile in _FULL_PRIVATE_CATALOG_PROFILES or "extensions" in custom_groups)):
            from .content_access import ensure_content_access
            ensure_content_access(application.runtime, session.context, observed_at=application.tasks.now())
            from .qzone_access import ensure_qzone_access
            ensure_qzone_access(application, session.context, observed_at=application.tasks.now())
        media_enabled = (
            not private_chat or profile in _FULL_PRIVATE_CATALOG_PROFILES or "media" in custom_groups
        )
        if precomputed_image_tools is not _UNSET:
            offered, image_values = precomputed_image_tools
        elif media_enabled:
            from .image_access import ensure_image_access, is_chat_image_effectively_enabled
            chat_image_on = is_chat_image_effectively_enabled(
                application.runtime,
                session.context,
                native_tool_port=getattr(application, "native_tool_port", None),
            )
            if not chat_image_on:
                base_catalog = precomputed_catalog if precomputed_catalog is not None else session.catalog()
                offered = tuple(item for item in base_catalog if item.spec.action not in IMAGE_ACTIONS)
                image_values = None
            else:
                if provision_image_access and not session._ephemeral_non_persistent_group():
                    ensure_image_access(application.runtime, session.context, observed_at=application.tasks.now())
                base_catalog = precomputed_catalog if precomputed_catalog is not None else session.catalog()
                offered, image_values = core_image_tools(session, base_catalog)
        else:
            offered = precomputed_catalog if precomputed_catalog is not None else session.catalog()
            image_values = None
    session._image_tool_values = image_values
    semantic = getattr(application.tools, "semantic", None)
    if semantic is not None and (
            not private_chat or profile in _FULL_PRIVATE_CATALOG_PROFILES or any(item.owner == "semantic" for item in offered)):
        from .core_reply_reaction_delivery import inject_core_reaction_instruction
        if precomputed_reaction_inputs is not _UNSET:
            inject_core_reaction_instruction(
                event, req, semantic, session.turn_id, precomputed=precomputed_reaction_inputs,
            )
        else:
            inject_core_reaction_instruction(event, req, semantic, session.turn_id)
    existing = list(getattr(getattr(req, "func_tool", None), "tools", ()))
    existing = [tool for tool in existing if not isinstance(tool, (CoreReplyFunctionTool, CompanionToolSearchTool))]
    if session.group_tool_profile == "lean" and session.context.scope.kind is ScopeKind.GROUP:
        # The lean manifest owns the group tool surface.  Host shell, file and
        # python schemas are pruned, while KB search, external memory tools
        # (MemoryCompanion / LivingMemory), and read-only web search/fetch stay
        # preserved on a deterministic window-level allowlist.
        existing = [tool for tool in existing
                    if is_lean_preserved_host_tool(getattr(tool, "name", ""))]
    from .core_reply_background_research import BACKGROUND_RESEARCH_HOST_TOOLS_STATE_KEY
    state[BACKGROUND_RESEARCH_HOST_TOOLS_STATE_KEY] = tuple(existing)
    names = {tool.name for tool in existing}
    state.pop("_deferred_tool_registry", None)
    appended = [CoreReplyFunctionTool.bind_cached(session, item, image_values=image_values) for item in offered
                if native_tool_name(item.spec.action) not in names]
    if appended:
        # AstrBot only canonicalises the OpenAI schema; the Gemini and Anthropic
        # serialisers keep insertion order.  Sort here so every provider sees the
        # same declaration order no matter how the host registered its tools.
        combined_tools = sorted([*existing, *appended], key=lambda tool: tool.name)
        group_discovery = (
            session.context.scope.kind is ScopeKind.GROUP
            and isinstance(session.prepared, Mapping)
            and bool(
                session.prepared.get("group_tool_discovery_enabled")
                or session.prepared.get("deferred_tool_discovery_enabled")
            )
        )
        private_discovery = (
            private_chat and profile == "on_demand" and TOOL_SEARCH_NAME not in names
            and not _host_uses_tool_search(session, req, event)
        )
        if group_discovery or private_discovery:
            core_names = None
            if private_discovery:
                # Keep persona tools directly callable. Only defer Companion
                # tools already authorised for this event and this window.
                core_names = names | {
                    native_tool_name(item.spec.action) for item in private_tool_manifest(offered, "lean")
                }
            wire_toolset, deferred_registry = apply_kv_safe_tool_discovery(
                combined_tools,
                event=event,
                enabled=True,
                core_names=core_names,
            )
            req.func_tool = wire_toolset
            if deferred_registry.deferred_tools:
                state["_deferred_tool_registry"] = deferred_registry
        else:
            req.func_tool = build_fast_toolset(combined_tools)
        current = getattr(req, "system_prompt", "") or ""
        if TOOL_INSTRUCTION not in current:
            req.system_prompt = (current.rstrip() + "\n\n" + TOOL_INSTRUCTION).lstrip()
        if (private_discovery and "_deferred_tool_registry" in state
                and _PRIVATE_DISCOVERY_INSTRUCTION not in req.system_prompt):
            req.system_prompt += "\n" + _PRIVATE_DISCOVERY_INSTRUCTION
        if (any(tool._action == DELEGATE_RESEARCH_ACTION for tool in appended)
                and SUBAGENT_TOOL_LINE not in req.system_prompt):
            req.system_prompt = (req.system_prompt.rstrip() + "\n\n" + SUBAGENT_TOOL_LINE).lstrip()
        if session.group_tool_profile == "lean" and session.context.scope.kind is ScopeKind.GROUP:
            use_settled = (
                precomputed_group_pre_gate
                if precomputed_group_pre_gate is not _UNSET
                else session._group_pre_gate_configured()
            )
            lean_instruction = LEAN_GROUP_SETTLED_INSTRUCTION if use_settled else LEAN_GROUP_INSTRUCTION
            other_instruction = LEAN_GROUP_INSTRUCTION if use_settled else LEAN_GROUP_SETTLED_INSTRUCTION
            if other_instruction in req.system_prompt:
                req.system_prompt = (
                    req.system_prompt.replace("\n\n" + other_instruction, "", 1)
                    .replace(other_instruction, "", 1)
                    .strip()
                )
            if lean_instruction not in req.system_prompt:
                req.system_prompt = (req.system_prompt.rstrip() + "\n\n" + lean_instruction).lstrip()
        live_families = set()
        if any(item.owner == "phone" for item in offered):
            live_families.add("phone")
        if any(item.spec.action == PHONE_SCREEN_ACTION for item in offered):
            live_families.add("phone_screen")
        if any(item.owner == "authoring" for item in offered):
            live_families.add("authoring")
        if any(item.owner == "diagnostics" for item in offered):
            live_families.add("diagnostics")
        if any(item.spec.action == "qzone.post.publish" for item in offered):
            live_families.add("qzone")
        if any(item.spec.action == CAPABILITY_DISPATCH_ACTION for item in offered):
            unfolded = (
                precomputed_unfolded
                if precomputed_unfolded is not None
                else session.catalog(include_folded_capabilities=True)
            )
            if any(item.owner == "authoring" for item in unfolded):
                live_families.add("authoring")
            if any(item.owner == "diagnostics" for item in unfolded):
                live_families.add("diagnostics")
        raw_static_families = _field(session.prepared, "static_window_tool_families", None)
        static_families = (
            frozenset(str(f) for f in raw_static_families if isinstance(f, str))
            if isinstance(raw_static_families, (set, frozenset, list, tuple))
            else None
        )
        prompt_families = (live_families | static_families) if static_families is not None else live_families
        if static_families is not None:
            unavailable_now = sorted(static_families - live_families)
            if unavailable_now and isinstance(state.get("_turn_notes"), dict):
                state["_turn_notes"]["tool_availability"] = (
                    "本轮暂不可用的工具能力组（跳过调用，勿假设已生效）：" + ", ".join(unavailable_now)
                )
        if "phone" in prompt_families and PHONE_TASK_INSTRUCTION not in req.system_prompt:
            req.system_prompt += "\n\n" + PHONE_TASK_INSTRUCTION
        if "phone_screen" in prompt_families and PHONE_SCREEN_INSTRUCTION not in req.system_prompt:
            req.system_prompt += "\n\n" + PHONE_SCREEN_INSTRUCTION
        if "authoring" in prompt_families:
            from companion_v2.conversation.content.authoring_workflow import INSTRUCTION as AUTHORING_INSTRUCTION
            if AUTHORING_INSTRUCTION not in req.system_prompt:
                req.system_prompt += "\n\n" + AUTHORING_INSTRUCTION
        if "diagnostics" in prompt_families:
            from companion_v2.conversation.diagnostic_tools import DIAGNOSTIC_INSTRUCTION
            if DIAGNOSTIC_INSTRUCTION not in req.system_prompt:
                req.system_prompt += "\n\n" + DIAGNOSTIC_INSTRUCTION
        if "qzone" in prompt_families:
            from companion_v2.qzone.topic_prompt import (
                CONVERSATION_GUIDANCE as QZONE_CONVERSATION_GUIDANCE,
                DEFERRED_CONVERSATION_GUIDANCE as QZONE_DEFERRED_GUIDANCE,
            )
            if private_discovery or _host_uses_tool_search(session, req, event):
                if (
                    QZONE_DEFERRED_GUIDANCE not in req.system_prompt
                    and QZONE_CONVERSATION_GUIDANCE not in req.system_prompt
                ):
                    req.system_prompt += "\n\n" + QZONE_DEFERRED_GUIDANCE
            else:
                from companion_v2.qzone.capability import PUBLISH_ACTION, TOPIC_SCENE_MENU
                if QZONE_CONVERSATION_GUIDANCE not in req.system_prompt:
                    req.system_prompt += "\n\n" + QZONE_CONVERSATION_GUIDANCE
                # The system already includes the complete topic/scene table.
                # Only shorten the bound copy, never the searchable catalogue.
                for tool in appended:
                    if tool._action == PUBLISH_ACTION:
                        tool.description = tool.description.replace(
                            TOPIC_SCENE_MENU, "详见系统提示中的【QQ 空间发布：主题与场景目录】。",
                        )
    elif getattr(req, "func_tool", None) is not None:
        req.func_tool = build_fast_toolset(sorted(existing, key=lambda tool: tool.name))
    mounted_tools = getattr(getattr(req, "func_tool", None), "tools", ())
    if (any(getattr(tool, "name", "") == "astr_kb_search" for tool in mounted_tools)
            and KB_TOOL_INSTRUCTION not in (getattr(req, "system_prompt", "") or "")):
        current = getattr(req, "system_prompt", "") or ""
        req.system_prompt = (current.rstrip() + "\n\n" + KB_TOOL_INSTRUCTION).lstrip()
    if precomputed_image_reference_material is not _UNSET:
        inject_core_image_prompt(
            session, req, offered, image_values,
            precomputed_reference_material=precomputed_image_reference_material,
        )
    else:
        inject_core_image_prompt(session, req, offered, image_values)
    return tuple(tool._action for tool in appended)


async def prefetch_core_reply_tools_io(event, *, application) -> PrefetchedCoreReplyTools | None:
    """Build the authorized tool manifest and supporting reads without changing the request."""
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(state, dict):
        return None
    existing_session = state.get("_tool_session")
    reuse_session = (
        isinstance(existing_session, CoreReplyToolSession)
        and existing_session.application is application
        and existing_session.prepared is state.get("prepared")
    )

    def _provision_and_build_catalog():
        session = existing_session if reuse_session else CoreReplyToolSession(event, state, application)
        private_chat = session.context.scope.kind is ScopeKind.PRIVATE
        profile = session.private_tool_profile
        custom_groups = session.private_tool_groups if profile == "custom" else frozenset()
        media_enabled = not private_chat or profile in _FULL_PRIVATE_CATALOG_PROFILES or "media" in custom_groups
        ext_enabled = private_chat and (profile in _FULL_PRIVATE_CATALOG_PROFILES or "extensions" in custom_groups)
        now = application.tasks.now()
        if ext_enabled:
            from .content_access import ensure_content_access
            ensure_content_access(application.runtime, session.context, observed_at=now)
            from .qzone_access import ensure_qzone_access
            ensure_qzone_access(application, session.context, observed_at=now)
        from .image_access import ensure_image_access, is_chat_image_effectively_enabled
        chat_image_on = media_enabled and is_chat_image_effectively_enabled(
            application.runtime,
            session.context,
            native_tool_port=getattr(application, "native_tool_port", None),
        )
        if (
            chat_image_on
            and not session._ephemeral_non_persistent_group()
            and not (
                isinstance(session.prepared, Mapping) and session.prepared.get("_prewarm_image_access_warmed") is True
            )
        ):
            ensure_image_access(application.runtime, session.context, observed_at=now)
        base_catalog = session.catalog()
        from .core_reply_image_prompt import (
            core_image_tools,
            prefetch_core_image_reference_material,
        )
        if chat_image_on:
            offered, image_values = core_image_tools(session, base_catalog)
            image_ref_material = prefetch_core_image_reference_material(session, offered, image_values)
        else:
            offered = tuple(item for item in base_catalog if item.spec.action not in IMAGE_ACTIONS) if media_enabled else base_catalog
            image_values = None
            image_ref_material = None
        semantic = getattr(application.tools, "semantic", None)
        reaction_inputs = _UNSET
        if semantic is not None and (
            not private_chat or profile in _FULL_PRIVATE_CATALOG_PROFILES or any(item.owner == "semantic" for item in offered)
        ):
            from .core_reply_reaction_delivery import prefetch_core_reaction_inputs
            reaction_inputs = prefetch_core_reaction_inputs(session.prepared, semantic, session.turn_id)
        group_pre_gate = _UNSET
        if session.group_tool_profile == "lean" and session.context.scope.kind is ScopeKind.GROUP:
            group_pre_gate = session._group_pre_gate_configured()
        unfolded_offered = (
            tuple(session.catalog(include_folded_capabilities=True))
            if any(item.spec.action == CAPABILITY_DISPATCH_ACTION for item in offered)
            else None
        )
        return session, offered, image_values, image_ref_material, reaction_inputs, group_pre_gate, unfolded_offered

    try:
        from companion_v2.foundation.async_work import run_sqlite_work_shielded
    except ImportError:
        async def run_sqlite_work_shielded(fn, /, *args, **kwargs):
            return await asyncio.to_thread(fn, *args, **kwargs)

    (
        session,
        offered,
        image_values,
        image_ref_material,
        reaction_inputs,
        group_pre_gate,
        unfolded_offered,
    ) = await run_sqlite_work_shielded(_provision_and_build_catalog)
    image_scene_context = None
    if any(item.spec.action in IMAGE_ACTIONS for item in offered):
        from .core_reply_image_prompt import image_scene_context_requested, prefetch_image_scene_context
        if image_scene_context_requested(session):
            image_scene_context = await prefetch_image_scene_context(session)
    return PrefetchedCoreReplyTools(
        session=session,
        offered=tuple(offered),
        image_values=image_values,
        image_scene_context=image_scene_context,
        image_reference_material=image_ref_material,
        reaction_inputs=reaction_inputs,
        group_pre_gate=group_pre_gate,
        unfolded_offered=unfolded_offered,
    )


async def inject_core_reply_tools_async(
    event,
    req,
    *,
    application,
    prefetched: PrefetchedCoreReplyTools | None = None,
):
    """Apply the prefetched tool manifest, or prepare it for direct legacy callers."""
    if not isinstance(prefetched, PrefetchedCoreReplyTools):
        prefetched = await prefetch_core_reply_tools_io(event, application=application)
    if prefetched is None:
        return ()
    return inject_core_reply_tools(
        event,
        req,
        application=application,
        provision_image_access=False,
        provision_extension_access=False,
        prefetched=prefetched,
    )


def format_group_multitarget_turn_note(slots) -> str:
    """Render concise Zone C multi-target slot routing instructions (0 bytes in system_prompt)."""
    active_slots = [
        item for item in (slots or ())
        if isinstance(item, Mapping) and not item.get("recalled")
    ]
    if not active_slots:
        return ""
    lines = [
        "<companion_v2_group_multitarget>",
        f"本轮群聊同时收到 {len(active_slots)} 位成员的消息，请按槽位分别回应，不要把给不同人的内容揉进同一段：",
    ]
    for item in active_slots:
        slot_id = str(item.get("slot") or "").strip()
        speaker = str(item.get("display_name") or item.get("sender_id") or f"成员{slot_id}").strip()
        text = " ".join(str(item.get("text") or "").split())[:500]
        quoted = " ".join(str(item.get("quoted_text") or "").split())[:160]
        if quoted:
            lines.append(f'- [slot="{slot_id}"] 发言人：{speaker}（引用：{quoted}）｜内容：{text}')
        else:
            lines.append(f'- [slot="{slot_id}"] 发言人：{speaker}｜内容：{text}')
    lines.extend([
        "输出协议（严格遵守）：",
        '- 给某位成员的回复必须完整包裹在对应槽位标签内：<pc_reply slot="1">...</pc_reply>、<pc_reply slot="2">...</pc_reply>',
        "- 每个 <pc_reply> 块只写给该槽位发言人的自然回复；系统会自动分条并精准引用对应原消息，标签本身不会展示给群友。",
        "- 只使用上面列出的 slot 编号，不要编造槽位编号或输出原始账号/消息 ID。",
        "</companion_v2_group_multitarget>",
    ])
    return "\n".join(lines)


async def prefetch_group_turn_notes_io(event, prepared, *, application, now) -> dict[str, str] | None:
    """Read group burst recall filtering and joke boundary off-loop without mutating ``state``."""
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(state, Mapping) or not isinstance(prepared, Mapping):
        return None
    context = prepared.get("context")
    scope = getattr(context, "scope", None)
    if getattr(scope, "kind", None) is not ScopeKind.GROUP:
        return None

    from .group_debounce import format_group_burst_context, read_group_burst_context

    burst_records = read_group_burst_context(event) or prepared.get("group_burst_context") or ()
    recalls = getattr(getattr(application, "messages", None), "recalls", None)
    runtime = getattr(application, "runtime", None) if application is not None else None
    principal = getattr(getattr(context, "actor", None), "principal", None)
    speaker_id = str(getattr(principal, "native_account_id", "") or "").strip()

    async def _load_burst() -> str:
        if not burst_records or recalls is None:
            return ""

        def current_burst():
            return format_group_burst_context([
                item for item in burst_records
                if item.get("message_id") and item.get("sender_id")
                and not recalls.recalled(scope, item["message_id"], item["sender_id"])
            ])

        return await asyncio.to_thread(current_burst)

    async def _load_boundary() -> str:
        if runtime is None or not speaker_id:
            return ""

        def _read_boundary_hint():
            from companion_v2.conversation.group_joke_boundary import (
                GroupJokeBoundaryStore,
                joke_boundary_owner_key,
            )

            group_owner = joke_boundary_owner_key(context)
            if not group_owner:
                return ""
            observed_at = now() if callable(now) else now
            return GroupJokeBoundaryStore(runtime).boundary_hint(group_owner, speaker_id, at=observed_at)

        return await asyncio.to_thread(_read_boundary_hint)

    burst_text, boundary_text = await asyncio.gather(_load_burst(), _load_boundary())
    from .core_reply_followup_guard import GROUP_MULTITARGET_EXTRA

    multitarget_bundle = event.get_extra(GROUP_MULTITARGET_EXTRA)
    raw_slots = tuple(multitarget_bundle.get("slots") or ()) if isinstance(multitarget_bundle, Mapping) else ()
    multitarget_note = ""
    recalled_slot_ids: list[str] = []
    if raw_slots:
        def _filter_multitarget_slots():
            kept = []
            recalled_ids = []
            for item in raw_slots:
                if not isinstance(item, Mapping) or item.get("recalled"):
                    continue
                slot = dict(item)
                message_ids = tuple(slot.get("message_ids") or ())
                if not message_ids and slot.get("quote_msg_id"):
                    message_ids = (slot["quote_msg_id"],)
                sender_id = str(slot.get("sender_id") or "")
                if (recalls is not None and message_ids and sender_id
                        and all(recalls.recalled(scope, message_id, sender_id) for message_id in message_ids)):
                    slot_id = str(slot.get("slot") or "").strip()
                    if slot_id:
                        recalled_ids.append(slot_id)
                    continue
                kept.append(slot)
            return kept, recalled_ids

        surviving_slots, recalled_slot_ids = await asyncio.to_thread(_filter_multitarget_slots)
        multitarget_note = format_group_multitarget_turn_note(surviving_slots)
    return {
        "group_burst_context": burst_text,
        "group_joke_boundary": boundary_text,
        "group_multitarget": multitarget_note,
        "recalled_multitarget_slots": tuple(recalled_slot_ids),
    }


async def prepare_group_turn_notes(
    event,
    prepared,
    *,
    application,
    now,
    prefetched: Mapping[str, str] | None = None,
):
    """Apply temporary per-turn group notes without changing the system prompt."""
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(state, dict) or not isinstance(prepared, Mapping):
        return
    context = prepared.get("context")
    scope = getattr(context, "scope", None)
    if getattr(scope, "kind", None) is not ScopeKind.GROUP:
        return
    notes = state.setdefault("_turn_notes", {})
    if not isinstance(notes, dict):
        notes = {}
        state["_turn_notes"] = notes

    loaded = prefetched
    if not isinstance(loaded, Mapping):
        loaded = await prefetch_group_turn_notes_io(event, prepared, application=application, now=now)
    if isinstance(loaded, Mapping):
        recalled_ids = set(loaded.get("recalled_multitarget_slots") or ())
        if recalled_ids:
            from .core_reply_followup_guard import GROUP_MULTITARGET_EXTRA
            mt_bundle = event.get_extra(GROUP_MULTITARGET_EXTRA)
            if isinstance(mt_bundle, Mapping):
                for slot in mt_bundle.get("slots") or ():
                    if isinstance(slot, dict) and str(slot.get("slot") or "").strip() in recalled_ids:
                        slot["recalled"] = True
        notes["group_burst_context"] = str(loaded.get("group_burst_context") or "")
        notes["group_joke_boundary"] = str(loaded.get("group_joke_boundary") or "")
        notes["group_multitarget"] = str(loaded.get("group_multitarget") or "")


def inject_core_turn_notes(event, req):
    """Apply per-turn directives as user content, after the host cleared them.

    System prompt and tool definitions stay identical between turns; only this
    turn's directive rides the current user message, which no prefix cache
    covers anyway.
    """
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(state, dict):
        return
    notes = state.get("_turn_notes")
    if not isinstance(notes, dict):
        return
    prepared = state.get("prepared")
    lightweight_only = isinstance(prepared, dict) and prepared.get("lightweight_presentation_only") is True
    from .native_extensions.request_context import set_turn_context
    note_names = (
        ("voice",)
        if lightweight_only
        else (
            "voice",
            "reactions",
            "image",
            "passive_cadence",
            "same_target_antirepeat",
            "group_burst_context",
            "group_joke_boundary",
            "group_multitarget",
        )
    )
    for name in note_names:
        set_turn_context(req, name, str(notes.get(name) or ""))
    if not lightweight_only:
        from .core_reply_background_research import inject_background_research_wakeups
        inject_background_research_wakeups(event, req)


async def close_core_reply_tools(application):
    _clear_manifest_cache(application)
    from .core_reply_background_research import close_core_background_research
    await close_core_background_research(application)
    executor = getattr(application, "_core_reply_tool_executor", None)
    if executor is not None:
        await executor.close()


class DeferredAwareToolSet(ToolSet):
    """ToolSet whose wire declarations stay constant while resolving deferred tools by name.

    ``self.tools`` holds ONLY the static wire tools (core + ``companion_tool_search``),
    so ``openai_schema()``, ``anthropic_schema()``, ``google_schema()``, and
    ``tools_schema_hash(self.tools)`` stay 100% invariant across turns.
    ``get_tool(name)`` and ``get_func(name)`` additionally resolve deferred tools from
    ``_deferred_registry`` so discovered tools execute seamlessly in the tool loop.
    """

    def get_tool(self, name: str):
        found = super().get_tool(name)
        if found is not None:
            return found
        registry = getattr(self, "_deferred_registry", None)
        if registry is not None:
            return registry.deferred_by_name.get(name)
        return None

    def get_func(self, name: str):
        return self.get_tool(name)


def _build_deferred_toolset(wire_tools: list[Any], registry: DeferredToolRegistry) -> ToolSet:
    items = list(wire_tools)
    if all(isinstance(tool, FunctionTool) for tool in items):
        toolset = object.__new__(DeferredAwareToolSet)
        object.__setattr__(toolset, "tools", items)
    else:
        toolset = DeferredAwareToolSet(tools=items)
    object.__setattr__(toolset, "_deferred_registry", registry)
    return toolset


class CompanionToolSearchTool(FunctionTool):
    """KV-cache-safe event-scoped tool returning deferred schemas and proxying execution."""

    def __init__(self, event: Any, *, registry: DeferredToolRegistry) -> None:
        super().__init__(
            name=TOOL_SEARCH_NAME,
            description=TOOL_SEARCH_DESCRIPTION,
            parameters=_clone_json_value(TOOL_SEARCH_PARAMETERS),
        )
        self._event = event
        self._registry = registry

    async def call(self, context: Any, **kwargs: Any) -> Any:
        native_event = getattr(getattr(context, "context", None), "event", None)
        if self._event is not None and native_event is not None and native_event is not self._event:
            return json.dumps(
                {
                    "ok": False,
                    "code": "event_mismatch",
                    "tools_hash_unchanged": True,
                    "matches": [],
                },
                ensure_ascii=False,
            )
        invoke_name = str(kwargs.get("invoke_name") or "").strip()
        if invoke_name:
            target = self._registry.deferred_by_name.get(invoke_name)
            if target is None:
                return json.dumps(
                    {
                        "ok": False,
                        "code": "deferred_tool_not_found",
                        "tool": invoke_name,
                        "tools_hash_unchanged": True,
                    },
                    ensure_ascii=False,
                )
            raw_args = kwargs.get("invoke_arguments")
            if raw_args is None:
                parsed_args: dict[str, Any] = {}
            elif isinstance(raw_args, str):
                try:
                    loaded = json.loads(raw_args) if raw_args.strip() else {}
                except (TypeError, ValueError):
                    return json.dumps(
                        {
                            "ok": False,
                            "code": "invalid_invoke_arguments",
                            "tool": invoke_name,
                            "tools_hash_unchanged": True,
                        },
                        ensure_ascii=False,
                    )
                if not isinstance(loaded, dict):
                    return json.dumps(
                        {
                            "ok": False,
                            "code": "invalid_invoke_arguments",
                            "tool": invoke_name,
                            "tools_hash_unchanged": True,
                        },
                        ensure_ascii=False,
                    )
                parsed_args = loaded
            elif isinstance(raw_args, Mapping):
                parsed_args = dict(raw_args)
            else:
                return json.dumps(
                    {
                        "ok": False,
                        "code": "invalid_invoke_arguments",
                        "tool": invoke_name,
                        "tools_hash_unchanged": True,
                    },
                    ensure_ascii=False,
                )
            from inspect import isawaitable
            call_fn = getattr(target, "call", None)
            if not callable(call_fn):
                return json.dumps(
                    {
                        "ok": False,
                        "code": "deferred_tool_not_callable",
                        "tool": invoke_name,
                        "tools_hash_unchanged": True,
                    },
                    ensure_ascii=False,
                )
            result = call_fn(context, **parsed_args)
            if isawaitable(result):
                return await result
            return result
        query = str(kwargs.get("query") or "").strip()
        raw_limit = kwargs.get("limit", 5)
        limit = raw_limit if type(raw_limit) is int else 5
        result = self._registry.search(query, limit=limit)
        return json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def apply_kv_safe_tool_discovery(
    tools: list[Any],
    *,
    event: Any = None,
    enabled: bool = False,
    core_names: frozenset[str] | set[str] | None = None,
    core_actions: frozenset[str] | set[str] | None = None,
) -> tuple[ToolSet, DeferredToolRegistry | None]:
    """Optionally split tools into core wire tools + constant ``companion_tool_search``.

    When ``enabled=False`` (default), returns all ``tools`` unchanged for least surprise.
    When ``enabled=True``, keeps only static core tools plus ``companion_tool_search`` on
    the wire so ``tools_hash`` stays 100% constant across turns while shrinking tool
    schema bytes by >= 40%, AND resolves deferred tools for execution via both
    ``DeferredAwareToolSet.get_tool()`` and ``companion_tool_search(invoke_name=...)``.
    """
    if not enabled:
        return build_fast_toolset(list(tools)), None
    registry = DeferredToolRegistry(
        tools,
        core_names=core_names,
        core_actions=core_actions,
    )
    wire_tools = list(registry.core_tools)
    if registry.deferred_tools:
        wire_tools.append(CompanionToolSearchTool(event, registry=registry))
    return _build_deferred_toolset(wire_tools, registry), registry
