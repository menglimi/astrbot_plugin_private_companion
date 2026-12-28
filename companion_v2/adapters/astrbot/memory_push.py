"""把 V2 已完成的记录交给注册的 writer，未注册时兼容 MemoryCompanion。

通用 writer 接收完整记录及规范化后的原始会话身份，不使用旧桥的专用方法或内容截断。
只有没有活动 writer 时才进入下面的兼容路径，调用失败不切换提供方。

句柄来自 :func:`companion_v2.adapters.astrbot.memory_owner.read_memory_owner`：它读
牢插件自己公开的声明，这里拿同一次探测交回的句柄调用它公开的 ``record_*`` 方法。
没有第二个 ``sys.modules`` 扫描，也没有第二遍注册表读取。

写什么、怎么归类和怎么召回由牢插件决定，这里只做翻译与身份规范化：把一条
:class:`~companion_v2.capabilities.memory_push.MemoryPushRecord` 统一补齐 AstrBot 规范
会话标识、Bot 归属、人设标识与私聊对象称呼，再发往注册的通用 writer 或兼容桥方法。
**不读它的库、不改它的状态、不替它做归属判定**——判定失败时它给的就是
「V2 自己来」，此处便不推。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
import inspect
import logging
import re

from companion_v2.adapters.astrbot.memory_owner import read_memory_owner
from companion_v2.adapters.astrbot.memory_providers import (
    PROVIDER_API_VERSION, memory_context_document, memory_provider_registry,
)
from companion_v2.capabilities.memory_push import (
    PUSH_PERSONA_LIFE,
    PUSH_PROACTIVE_MESSAGE,
    PUSH_SHARED_EXPERIENCE,
    MemoryPushRecord,
    sanitize_memory_push_id,
    sanitize_memory_push_name,
)
from companion_v2.foundation.refs import ScopeKind, ScopeRef


logger = logging.getLogger(__name__)

PUSH_SOURCE_PLUGIN = "astrbot_plugin_private_companion"
"""牢插件用它区分来源；必须稳定，重复推送同一条记录时不能被改写。"""

CONTENT_LIMIT = 4000
"""牢插件对一条记忆正文的上限（``clean_text(content, 4000)``）：超出部分在此截断。

截断放在适配层而不是核心：多长算「一条能召回的记录」是接收方的限制，V2 的领域
记录本身不该为了别家的实现缩短。
"""

BRIDGE_METHODS = {
    PUSH_PERSONA_LIFE: "record_persona_life",
    PUSH_PROACTIVE_MESSAGE: "record_proactive_message",
    PUSH_SHARED_EXPERIENCE: "record_event",
}
"""记录种类 → 牢插件公开的写入方法；只有这一张映射表，没有兜底方法。"""


def canonical_astrbot_session_id(scope: ScopeRef | None) -> str:
    """Build canonical AstrBot UMO ``{platform}:{FriendMessage|GroupMessage}:{session_id}`` from a ScopeRef."""

    if scope is None:
        return ""
    platform = sanitize_memory_push_id(getattr(scope, "platform", None), limit=80)
    raw_kind = getattr(scope, "kind", None)
    kind_value = raw_kind.value if isinstance(raw_kind, ScopeKind) else str(raw_kind or "").strip().lower()
    target = sanitize_memory_push_id(
        getattr(scope, "session_id", None) or getattr(scope, "native_scope_id", None),
        limit=160,
    )
    if not platform or not target:
        return ""
    if kind_value == "private":
        prefix = f"{platform}:FriendMessage:"
    elif kind_value == "group":
        prefix = f"{platform}:GroupMessage:"
    else:
        return ""
    return target if target.startswith(prefix) else prefix + target


def _clean_persona_id(value) -> str:
    cleaned = sanitize_memory_push_id(value, limit=96)
    return "" if cleaned == "[%None]" else cleaned


_V2_DERIVED_BOT_HASH_RE = re.compile(r"^bot-[0-9a-f]{32}$", re.IGNORECASE)


def _clean_bot_id(value) -> str:
    cleaned = sanitize_memory_push_id(value, limit=120)
    return "" if cleaned.casefold() in {"self", "bot", "bot_self"} else cleaned


def _clean_runtime_bot_id(value) -> str:
    cleaned = _clean_bot_id(value)
    if not cleaned or _V2_DERIVED_BOT_HASH_RE.fullmatch(cleaned):
        return ""
    return cleaned


def _is_v2_derived_bot_id(value: str, *, known_derived: tuple[str, ...] = ()) -> bool:
    if not value:
        return False
    if value in known_derived:
        return True
    lowered = value.casefold()
    return lowered.startswith("bot-") or lowered == "staging-bot"


def _prepare_push_fields(
    record: MemoryPushRecord,
    *,
    resolved_identity: Mapping | None = None,
) -> dict:
    """Produce canonical routing, metadata, visibility, and entity fields shared across both push paths."""

    resolved = resolved_identity if isinstance(resolved_identity, Mapping) else {}
    context = record.context
    scope_obj = getattr(context, "scope", None)
    role_obj = getattr(getattr(context, "role_binding", None), "role", None)
    principal_obj = getattr(getattr(context, "actor", None), "principal", None)

    metadata = dict(record.metadata)
    for name_key in ("user_name", "bot_name"):
        if name_key in metadata:
            cleaned_name = sanitize_memory_push_name(metadata.get(name_key))
            if cleaned_name:
                metadata[name_key] = cleaned_name
            else:
                metadata.pop(name_key, None)
    if "persona_id" in metadata:
        cleaned_persona = _clean_persona_id(metadata.get("persona_id"))
        if cleaned_persona:
            metadata["persona_id"] = cleaned_persona
        else:
            metadata.pop("persona_id", None)

    raw_platform = (
        sanitize_memory_push_id(record.platform, limit=80)
        or sanitize_memory_push_id(getattr(scope_obj, "platform", None), limit=80)
    )
    scope_platform_id = sanitize_memory_push_id(getattr(scope_obj, "platform", None), limit=80) or raw_platform
    adapter_platform_name = (
        sanitize_memory_push_id(resolved.get("adapter_platform_name"), limit=80)
        or sanitize_memory_push_id(metadata.get("adapter_platform_name"), limit=80)
    )
    platform = adapter_platform_name or raw_platform
    platform_instance_norms = {
        value.casefold() for value in (scope_platform_id, raw_platform) if value
    }
    if scope_platform_id and platform and scope_platform_id != platform:
        metadata["platform_instance_id"] = scope_platform_id

    scope_account_id = _clean_bot_id(getattr(scope_obj, "account_id", None))
    scope_bot_id = _clean_bot_id(getattr(scope_obj, "bot_id", None))
    resolved_runtime_self_id = _clean_runtime_bot_id(resolved.get("runtime_self_id"))
    meta_runtime_self_id = _clean_runtime_bot_id(metadata.get("runtime_self_id"))
    resolved_owner_bot_id = _clean_bot_id(resolved.get("owner_bot_id"))
    resolved_bot_id = _clean_bot_id(resolved.get("bot_id"))
    meta_owner_bot_id = _clean_bot_id(metadata.get("owner_bot_id"))
    meta_bot_id = _clean_bot_id(metadata.get("bot_id"))
    explicit_v2_derived = (
        _clean_bot_id(metadata.get("v2_derived_bot_id"))
        or _clean_bot_id(resolved.get("v2_derived_bot_id"))
    )
    known_derived = tuple(
        candidate
        for candidate in (explicit_v2_derived, scope_bot_id)
        if candidate and candidate not in (meta_runtime_self_id, resolved_runtime_self_id)
    )

    def _derived_candidate(value: str) -> str:
        return value if _is_v2_derived_bot_id(value, known_derived=known_derived) else ""

    v2_derived_bot_id = (
        explicit_v2_derived
        or scope_bot_id
        or _derived_candidate(resolved_bot_id)
        or _derived_candidate(meta_bot_id)
        or _derived_candidate(resolved_owner_bot_id)
        or _derived_candidate(meta_owner_bot_id)
    )

    def _concrete_candidate(value: str) -> str:
        if not value:
            return ""
        if value.casefold() in platform_instance_norms:
            return ""
        if _is_v2_derived_bot_id(value, known_derived=known_derived):
            return ""
        return value

    # Prefer real runtime_self_id (e.g. QQ Official "unknown_selfid" or Telegram bot username)
    # and concrete non-derived account IDs over V2's internal derived storage key.
    # Never emit conflicting metadata["owner_bot_id"] vs metadata["bot_id"]: keep V2's
    # derived key strictly in metadata["v2_derived_bot_id"] and align owner_bot_id, bot_id,
    # and subject["id"] to the single canonical bot identifier.
    concrete_owner_bot_id = (
        resolved_runtime_self_id
        or meta_runtime_self_id
        or _concrete_candidate(resolved_owner_bot_id)
        or _concrete_candidate(meta_owner_bot_id)
        or _concrete_candidate(scope_account_id)
        or _concrete_candidate(resolved_bot_id)
        or _concrete_candidate(meta_bot_id)
    )
    owner_bot_id = concrete_owner_bot_id or v2_derived_bot_id
    role_id = (
        sanitize_memory_push_id(metadata.get("role_id"), limit=120)
        or sanitize_memory_push_id(getattr(role_obj, "subject_id", None), limit=120)
        or sanitize_memory_push_id(resolved.get("role_id"), limit=120)
    )
    persona_id = _clean_persona_id(metadata.get("persona_id")) or _clean_persona_id(resolved.get("persona_id"))
    bot_name = (
        sanitize_memory_push_name(metadata.get("bot_name"))
        or sanitize_memory_push_name(resolved.get("bot_name"))
    )

    runtime_self_id = resolved_runtime_self_id or meta_runtime_self_id
    if runtime_self_id:
        metadata["runtime_self_id"] = runtime_self_id
    else:
        metadata.pop("runtime_self_id", None)
    if owner_bot_id:
        metadata["owner_bot_id"] = owner_bot_id
        metadata["bot_id"] = owner_bot_id
    else:
        metadata.pop("owner_bot_id", None)
        metadata.pop("bot_id", None)
    if v2_derived_bot_id:
        metadata["v2_derived_bot_id"] = v2_derived_bot_id
    if role_id:
        metadata["role_id"] = role_id
    if persona_id:
        metadata["persona_id"] = persona_id
    if bot_name:
        metadata["bot_name"] = bot_name

    scope_value = record.scope
    session_id = record.session_id
    visibility = record.visibility
    subject = None
    obj = None
    group_id = ""
    extra_kwargs: dict = {}

    if record.kind == PUSH_PROACTIVE_MESSAGE:
        canonical = canonical_astrbot_session_id(scope_obj)
        if canonical:
            if session_id and session_id != canonical and "synthetic_session_id" not in metadata:
                metadata["synthetic_session_id"] = session_id
            session_id = canonical

        scope_kind = getattr(scope_obj, "kind", None)
        is_private = scope_kind is ScopeKind.PRIVATE or (scope_kind is None and scope_value == "private")
        is_group = scope_kind is ScopeKind.GROUP or (scope_kind is None and scope_value == "group")

        subject_bot_id = owner_bot_id or "self"
        subject = {"kind": "bot", "id": subject_bot_id, "name": bot_name, "role": "companion"}

        if is_private:
            user_id = (
                sanitize_memory_push_id(metadata.get("user_id"), limit=120)
                or sanitize_memory_push_id(resolved.get("user_id"), limit=120)
                or sanitize_memory_push_id(getattr(scope_obj, "native_scope_id", None), limit=120)
                or sanitize_memory_push_id(getattr(principal_obj, "native_account_id", None), limit=120)
            )
            user_name = (
                sanitize_memory_push_name(metadata.get("user_name"))
                or sanitize_memory_push_name(resolved.get("user_name"))
            )
            if user_id:
                metadata["user_id"] = user_id
                obj = {"kind": "user", "id": user_id, "name": user_name, "role": "proactive_target"}
            if user_name:
                metadata["user_name"] = user_name
            visibility = visibility or "private_pair"
        elif is_group:
            group_id = (
                sanitize_memory_push_id(metadata.get("group_id"), limit=120)
                or sanitize_memory_push_id(getattr(scope_obj, "native_scope_id", None), limit=120)
            )
            if group_id:
                metadata["group_id"] = group_id
                obj = {"kind": "group", "id": group_id, "role": "proactive_target"}

    elif record.kind == PUSH_PERSONA_LIFE:
        # 日记/梦境属于角色级私人生活记录，保留 ``private_companion_v2:journal:<kind>``
        # 命名空间与 ``bot_self`` 可见性，只补齐 platform / owner_bot_id / persona_id / subject。
        visibility = visibility or "bot_self"
        subject_bot_id = owner_bot_id
        if subject_bot_id:
            subject = {"kind": "bot", "id": subject_bot_id, "name": bot_name, "role": "companion"}

    elif record.kind == PUSH_SHARED_EXPERIENCE:
        # 牢插件的可见性枚举用 private_pair 表示仅私聊双方可见（群聊与其他用户完全隔离）。
        # 同时在 metadata 中保留 source="together_room" 与 visibility="private_owner" 语义标记。
        canonical = canonical_astrbot_session_id(scope_obj)
        if canonical and not session_id:
            session_id = canonical
        memory_type = str(metadata.get("memory_type") or "shared_experience").strip() or "shared_experience"
        subject_bot_id = owner_bot_id or "self"
        user_id = (
            sanitize_memory_push_id(metadata.get("user_id"), limit=120)
            or sanitize_memory_push_id(resolved.get("user_id"), limit=120)
            or sanitize_memory_push_id(getattr(scope_obj, "native_scope_id", None), limit=120)
            or sanitize_memory_push_id(session_id, limit=120)
        )
        user_name = (
            sanitize_memory_push_name(metadata.get("user_name"))
            or sanitize_memory_push_name(resolved.get("user_name"))
        )
        if user_id:
            metadata["user_id"] = user_id
        if user_name:
            metadata["user_name"] = user_name
        scope_value = "private"
        visibility = "private_pair"
        is_dream_fragment = metadata.get("event_type") == "dream_fragment"
        extra_kwargs = {
            "memory_type": memory_type,
            "sayability": "indirect" if is_dream_fragment else "direct",
            "reality_level": "fictional_content" if is_dream_fragment else "bot_action",
            "lifecycle": "stable_memory",
            "review_status": "auto",
        }
        subject = {"kind": "bot", "id": subject_bot_id, "name": bot_name, "role": "companion"}
        if user_id:
            obj = {
                "kind": "user",
                "id": user_id,
                "name": user_name,
                "role": "shared_experience_partner",
            }

    return {
        "scope": scope_value,
        "session_id": session_id,
        "platform": platform,
        "metadata": metadata,
        "visibility": visibility,
        "subject": subject,
        "object": obj,
        "group_id": group_id,
        "extra_kwargs": extra_kwargs,
    }


def _accepts_event_time(method, bridge) -> bool:
    """旧版 record_persona_life 和 record_proactive_message 会透传关键字给 record_event。"""
    try:
        params = inspect.signature(method).parameters
        if "occurred_at" in params:
            return True
        if not any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
            return False
        event = getattr(bridge, "record_event", None)
        if not callable(event) or method == event:
            return True
        params = inspect.signature(event).parameters
        return "occurred_at" in params or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())
    except (TypeError, ValueError):
        return True


class AstrBotMemoryPush:
    """窄端口实现：探一次句柄，补齐规范身份后调用通用 writer 或 ``record_*``。"""

    def __init__(self, context=None, *, identity_resolver: Callable | None = None):
        self._context = context
        self._identity_resolver = identity_resolver

    def _resolve_identity(self, record: MemoryPushRecord) -> Mapping:
        info: dict = {}
        resolver = self._identity_resolver
        if callable(resolver) and record.context is not None:
            try:
                result = resolver(record.context)
            except Exception as error:
                logger.debug("[CompanionV2] 外部记忆推送身份补全降级 error_type=%s", type(error).__name__)
                result = None
            if isinstance(result, Mapping):
                info.update(result)
        if not info.get("adapter_platform_name") and self._context is not None:
            getter = getattr(self._context, "get_platform_inst", None)
            if callable(getter):
                scope_obj = getattr(record.context, "scope", None)
                platform_id = (
                    sanitize_memory_push_id(getattr(scope_obj, "platform", None), limit=80)
                    or sanitize_memory_push_id(record.platform, limit=80)
                )
                if platform_id:
                    try:
                        platform_inst = getter(platform_id)
                        if platform_inst is not None:
                            meta = platform_inst.meta()
                            adapter_name = sanitize_memory_push_id(getattr(meta, "name", None), limit=80)
                            if adapter_name:
                                info["adapter_platform_name"] = adapter_name
                    except Exception:
                        pass
        return info

    def _provider_write_payload(self, record: MemoryPushRecord) -> dict:
        prepared = _prepare_push_fields(record, resolved_identity=self._resolve_identity(record))
        payload = {
            **record.document(),
            "schema": PROVIDER_API_VERSION,
            "source_plugin": PUSH_SOURCE_PLUGIN,
            "scope": prepared["scope"],
            "session_id": prepared["session_id"],
            "platform": prepared["platform"],
            "metadata": prepared["metadata"],
            "context": memory_context_document(record.context) if record.context is not None else None,
        }
        if _is_video_watch(record):
            payload["content"] = _content(record)
        if prepared["visibility"]:
            payload["visibility"] = prepared["visibility"]
        if prepared["subject"] is not None:
            payload["subject"] = prepared["subject"]
        if prepared["object"] is not None:
            payload["object"] = prepared["object"]
        if prepared["group_id"]:
            payload["group_id"] = prepared["group_id"]
        return payload

    async def push(self, record: MemoryPushRecord) -> str | None:
        providers = memory_provider_registry(self._context)
        entry = providers.select("write") if providers is not None else None
        if entry is not None:
            result = await providers.invoke(entry, "write", self._provider_write_payload(record))
            return result if isinstance(result, str) and result else None
        owner = read_memory_owner(self._context)
        if not owner.ownership.delegated or owner.handle is None:
            # 牢插件不在／被停用／句柄读不到：当场放弃，不缓冲也不重试。V2 自己的库
            # 才是原始记录，补写是维护工作，不该混进正常推送路径里无限堆积。
            return None
        method = getattr(owner.handle, BRIDGE_METHODS[record.kind], None)
        if not callable(method):
            # 声明还在，但它这一版没有这个方法：当作对方没提供，不猜别的接口，
            # 也不退回写它的其它 API。
            return None
        arguments = self._arguments(record)
        if "occurred_at" in arguments and not _accepts_event_time(method, owner.handle):
            arguments["metadata"]["occurred_at"] = arguments.pop("occurred_at")
        result = await method(content=_content(record), **arguments)
        return result if isinstance(result, str) and result else None

    def _arguments(self, record: MemoryPushRecord) -> dict:
        """只放 V2 真正知道的规范事实；缺的字段交给牢插件自己的默认值。"""

        prepared = _prepare_push_fields(record, resolved_identity=self._resolve_identity(record))
        arguments = {
            "memory_id": record.memory_id,
            "source_plugin": PUSH_SOURCE_PLUGIN,
            "scope": prepared["scope"],
            "session_id": prepared["session_id"],
            "platform": prepared["platform"],
            "tags": list(record.tags),
            "metadata": prepared["metadata"],
        }
        if prepared["visibility"]:
            arguments["visibility"] = prepared["visibility"]
        if prepared["subject"] is not None:
            arguments["subject"] = prepared["subject"]
        if prepared["object"] is not None:
            arguments["object"] = prepared["object"]
        if prepared["group_id"]:
            arguments["group_id"] = prepared["group_id"]
        arguments.update(prepared["extra_kwargs"])
        if record.occurred_at:
            arguments["occurred_at"] = record.occurred_at
        if record.confidence is not None:
            arguments["confidence"] = record.confidence
        if record.importance is not None:
            arguments["importance"] = record.importance
        return arguments


def _is_video_watch(record: MemoryPushRecord) -> bool:
    return "video_watch" in record.tags and dict(record.metadata).get("event_type") == "video_watch"


def _content(record: MemoryPushRecord) -> str:
    text = record.content.strip()
    if _is_video_watch(record):
        text = "观看记录。以下文字描述看过的视频，情节和人物归属于视频内容。\n" + text
    return text[:CONTENT_LIMIT]


def memory_push_provider(context=None, *, identity_resolver: Callable | None = None):
    """组装用的窄端口：与 ``memory_owner_provider(context)`` 共用同一个 context。"""

    return AstrBotMemoryPush(context, identity_resolver=identity_resolver)


__all__ = [
    "AstrBotMemoryPush",
    "BRIDGE_METHODS",
    "CONTENT_LIMIT",
    "PUSH_SOURCE_PLUGIN",
    "canonical_astrbot_session_id",
    "memory_push_provider",
]
