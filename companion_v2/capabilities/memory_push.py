"""把 V2 自己完成的角色记录交给当前对外提供记忆的一方。

## 为什么需要它

V2 与「我会牢牢记住你」（下称牢插件）同处一个进程时，V2 的记忆**表达**让位给
牢插件（见 :mod:`companion_v2.capabilities.ownership`），可是记录的**产生**仍然发生
在 V2 自己的领域里：日记、梦境、主动消息都只落进 V2 的库。结果是角色写了一篇
日记、做了一个梦、主动说了一句话，牢插件的记忆一无所知——用户在那边问起「你
昨天写了什么」，它答不出来。

这个端口就是那条单向链路：领域动作**完成之后**，把这条记录推给对外表达记忆的
一方。它只写不读，也不要回执。

## 三条纪律

1. **推送是旁路，不是动作的一部分**。日记提交、主动消息入队之后才推；牢插件不在、
   被停用、句柄坏掉、写库抛异常，领域动作照样算成功（见 :func:`push_memory`）。
2. **身份由 V2 自己给**。每条记录带一个从 V2 持久身份推导的 ``memory_id``
   （见 :func:`push_memory_id`）。牢插件的 ``record_event`` 没有幂等键，没有这个
   id 时它会按来源+会话+正文自行推导：同一记录重复推送就成了两条记忆，而两条
   不同记录又可能撞车。所以这个 id 必须稳定、且只由记录自身的身份决定。
3. **不缓冲、不重试**。对方不在就当场放弃：V2 的库才是原始记录，补写属于维护
   工作，不该伪装成正常推送路径，也不该在内存里越积越多。
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
from typing import Protocol

from companion_v2.execution.models import TaskContext, digest
from companion_v2.foundation.refs import ScopeKind


logger = logging.getLogger(__name__)

PUSH_PERSONA_LIFE = "persona_life"
"""角色自己的私人生活（日记、梦境）。"""

PUSH_PROACTIVE_MESSAGE = "proactive_message"
"""角色自己发起的主动消息。"""

PUSH_SHARED_EXPERIENCE = "shared_experience"
"""私聊一起房间结束后的脱敏共同经历摘要（仅限私聊主人本人可见）。"""

PUSH_KINDS = (PUSH_PERSONA_LIFE, PUSH_PROACTIVE_MESSAGE, PUSH_SHARED_EXPERIENCE)

MEMORY_PUSH_ID_PREFIX = "companion_v2"
"""id 前缀：让接收方一眼看出这条记忆的产地，也避免与别家 id 撞名。"""

MEMORY_ID_LIMIT = 120
"""接收方对 ``memory_id`` 的截断上限；超长的 id 会被截短后失去唯一性。"""

_UNKNOWN_NAME_SENTINELS = frozenset({"unknown", "none", "null", "n/a", "未知", "未知用户"})
_UNKNOWN_ID_SENTINELS = frozenset({"unknown", "none", "null", "n/a"})


def sanitize_memory_push_name(value, *, limit: int = 80) -> str:
    """Normalize a display name for external memory metadata; never emit literal 'unknown'."""

    if not isinstance(value, str):
        return ""
    cleaned = " ".join(value.split())
    if not cleaned or cleaned.casefold() in _UNKNOWN_NAME_SENTINELS:
        return ""
    return cleaned[:limit].strip()


def sanitize_memory_push_id(value, *, limit: int = 120) -> str:
    """Normalize an opaque identifier for external memory metadata; strip 'unknown' sentinels."""

    if not isinstance(value, str):
        return ""
    cleaned = value.strip()
    if not cleaned or cleaned.casefold() in _UNKNOWN_ID_SENTINELS:
        return ""
    return cleaned[:limit]


def resolve_push_user_name(runtime, context, *, at=None) -> str:
    """Resolve the private contact's preferred address or observed display name; never return 'unknown'."""

    if runtime is None or context is None:
        return ""
    scope = getattr(context, "scope", None)
    if getattr(scope, "kind", None) is not ScopeKind.PRIVATE:
        return ""
    try:
        from companion_v2.relationships.profile import ConversationRelationshipProfileContext

        snapshot = ConversationRelationshipProfileContext(runtime).capture(context, at)
        if isinstance(snapshot, dict):
            fields = snapshot.get("fields")
            if isinstance(fields, dict):
                preferred = sanitize_memory_push_name(fields.get("default_nickname"))
                if preferred:
                    return preferred
    except Exception:
        pass
    try:
        from companion_v2.memory.person.access import card_id, owner_key
        from companion_v2.memory.person.models import KIND as PERSON_CARD_KIND, display_name, legacy_nickname

        owner = owner_key(context)
        row = runtime.read_one(
            "SELECT state, document_json FROM memory_views WHERE view_id = ? AND owner_key = ? AND kind = ?",
            (card_id(owner), owner, PERSON_CARD_KIND),
        )
        if row is not None and row["state"] == "active":
            document = json.loads(row["document_json"])
            if isinstance(document, dict):
                observed, _ = display_name(document, scope)
                resolved = sanitize_memory_push_name(observed) or sanitize_memory_push_name(legacy_nickname(document))
                if resolved:
                    return resolved
    except Exception:
        pass
    return ""


@dataclass(frozen=True)
class MemoryPushRecord:
    """一条已经完成的角色记录：内容由领域写，身份由 :func:`push_memory_id` 给。

    ``metadata`` 用不可变的键值对元组而不是字典：它跨领域传递，谁也不该在推送
    途中改掉别人写下的字段。值可以是字符串、数字或列表（接收方按 JSON 存放）。
    """

    memory_id: str
    content: str
    kind: str = PUSH_PERSONA_LIFE
    scope: str = "unknown"
    session_id: str = ""
    platform: str = ""
    occurred_at: str = ""
    tags: tuple[str, ...] = ()
    metadata: tuple[tuple[str, object], ...] = ()
    confidence: float | None = None
    importance: float | None = None
    context: TaskContext | None = None
    visibility: str = ""

    def __post_init__(self):
        if self.context is not None and not isinstance(self.context, TaskContext):
            raise ValueError("memory push context must be a resolved task context")
        if self.kind not in PUSH_KINDS:
            raise ValueError("memory push needs a known record kind")
        if (not isinstance(self.memory_id, str) or not self.memory_id.strip()
                or len(self.memory_id) > MEMORY_ID_LIMIT):
            raise ValueError("memory push requires a bounded deterministic memory identity")
        if not isinstance(self.content, str) or not self.content.strip():
            raise ValueError("memory push requires recallable content")
        if (not isinstance(self.scope, str) or not isinstance(self.session_id, str)
                or not isinstance(self.platform, str) or not isinstance(self.visibility, str)):
            raise ValueError("memory push routing fields must be strings")
        if not isinstance(self.occurred_at, str):
            raise ValueError("memory push time must be an ISO string")
        if not isinstance(self.tags, tuple) or any(not isinstance(tag, str) or not tag for tag in self.tags):
            raise ValueError("memory push tags must be immutable non-empty strings")
        if (not isinstance(self.metadata, tuple)
                or any(not isinstance(item, tuple) or len(item) != 2
                       or not isinstance(item[0], str) or not item[0] for item in self.metadata)):
            raise ValueError("memory push metadata must be immutable key/value pairs")
        for field in (self.confidence, self.importance):
            if field is not None and (isinstance(field, bool) or not isinstance(field, (int, float))):
                raise ValueError("memory push weights must be numbers")

    def document(self) -> dict:
        """给日志和测试用的纯 JSON 文档；不参与接收方的写入形状。"""

        doc = {"memory_id": self.memory_id, "kind": self.kind, "content": self.content,
               "scope": self.scope, "session_id": self.session_id, "platform": self.platform,
               "occurred_at": self.occurred_at, "tags": list(self.tags),
               "metadata": dict(self.metadata), "confidence": self.confidence,
               "importance": self.importance}
        if self.visibility:
            doc["visibility"] = self.visibility
        return doc


def push_memory_id(kind: str, *identity) -> str:
    """从 V2 自己的持久身份推导稳定 id：同一记录重复推送只会有同一条记忆。

    ``identity`` 只能是这条记录在 V2 里的持久身份（日记是键+修订号，主动消息是
    contact_id）。**不要**掺进时间戳、随机数或运行时序号：那正是让「同一记录推送
    两次」变成两条记忆的原因。内容同样不进身份——一次改写是另一条记录，由修订号
    区分，正文不该参与身份判定。
    """

    if kind not in PUSH_KINDS:
        raise ValueError("memory push identity needs a known record kind")
    if not identity:
        raise ValueError("memory push identity requires the record's own durable identity")
    return MEMORY_PUSH_ID_PREFIX + "_" + kind + "_" + digest([MEMORY_PUSH_ID_PREFIX, kind, *identity])


class MemoryPushPort(Protocol):
    """宿主提供的窄端口：把一条已完成的记录推给当前对外表达记忆的一方。

    实现必须自己判断对方在不在、句柄活不活，并且**允许失败**：判定失败、对方不在
    或者写入抛异常，都由 :func:`push_memory` 吞掉，绝不抛给调用方的领域动作。
    端口因此不回答「推送成不成功」，只回答「对方给的记忆 id」（没有就是 ``None``）。
    """

    async def push(self, record: MemoryPushRecord) -> str | None:
        """Push one completed role record to the current memory owner."""


class NullMemoryPush:
    """没有接线时的默认端口：什么都不做，也永远不会失败。"""

    async def push(self, record: MemoryPushRecord) -> str | None:
        return None


DEFAULT_MEMORY_PUSH = NullMemoryPush()


async def push_memory(port, record: MemoryPushRecord) -> str | None:
    """安全的推送入口：推送的任何失败都不影响已经完成的领域动作。

    这是调用方唯一该用的方式。日记已经提交、主动消息已经入队，此时牢插件不在、
    被停用、句柄坏掉或者写库抛异常，都只能记一条日志然后继续——反过来让一次旁路
    推送掀掉一次已经落地的书写，是这条链路唯一不可接受的后果。
    """

    if port is None:
        return None
    try:
        result = await port.push(record)
    except Exception as error:  # noqa: BLE001 —— 见上：任何失败都止步于此，不外抛
        logger.debug("对外记忆推送失败（已忽略）：%s",
                     getattr(error, "code", None) or type(error).__name__)
        return None
    return result if isinstance(result, str) and result else None


def push_bot_identity_metadata(scope) -> tuple[str, list[tuple[str, str]]]:
    """Build non-conflicting owner/bot/v2_derived metadata pairs from a ScopeRef."""

    platform = sanitize_memory_push_id(getattr(scope, "platform", None), limit=80)
    account_id = sanitize_memory_push_id(getattr(scope, "account_id", None))
    v2_derived_bot_id = sanitize_memory_push_id(getattr(scope, "bot_id", None))
    platform_norm = platform.casefold()
    concrete_account_id = (
        account_id
        if (
            account_id
            and account_id.casefold() != platform_norm
            and not account_id.casefold().startswith("bot-")
            and account_id.casefold() != "staging-bot"
        )
        else ""
    )
    effective_bot_id = concrete_account_id or v2_derived_bot_id
    pairs: list[tuple[str, str]] = []
    if effective_bot_id:
        pairs.append(("owner_bot_id", effective_bot_id))
        pairs.append(("bot_id", effective_bot_id))
    if v2_derived_bot_id:
        pairs.append(("v2_derived_bot_id", v2_derived_bot_id))
    return effective_bot_id, pairs


def _context_push_identity(context):
    scope = getattr(context, "scope", None)
    role = getattr(getattr(context, "role_binding", None), "role", None)
    platform = sanitize_memory_push_id(getattr(scope, "platform", None), limit=80)
    owner_bot_id, meta = push_bot_identity_metadata(scope)
    role_id = sanitize_memory_push_id(getattr(role, "subject_id", None))
    if role_id:
        meta.append(("role_id", role_id))
    ctx_or_none = context if isinstance(context, TaskContext) else None
    identity_anchor = role_id or owner_bot_id or getattr(context, "key", "") or "default"
    return platform, identity_anchor, meta, ctx_or_none


def build_daily_outfit_push_record(
    context,
    *,
    local_date: str,
    outfit_summary: str,
    image_id: str = "",
    weather: str = "",
    occurred_at: str = "",
) -> MemoryPushRecord | None:
    """Build an idempotent MemoryPushRecord for a confirmed daily outfit."""
    summary = " ".join(str(outfit_summary or "").split()).strip()
    day = str(local_date or "").strip()[:32]
    if not summary or not day:
        return None
    platform, anchor, base_meta, ctx = _context_push_identity(context)
    weather_note = " ".join(str(weather or "").split()).strip()[:120]
    content = f"{day} 角色今日穿搭确认：{summary[:800]}"
    if weather_note:
        content += f"（天气参考：{weather_note}）"
    metadata = [
        *base_meta,
        ("event_type", "daily_outfit"),
        ("action_label", "今日穿搭"),
        ("local_date", day),
    ]
    if image_id:
        metadata.append(("image_id", str(image_id).strip()[:120]))
    if weather_note:
        metadata.append(("weather", weather_note))
    return MemoryPushRecord(
        memory_id=push_memory_id(PUSH_PERSONA_LIFE, "daily_outfit", anchor, day, str(image_id or "confirmed")),
        content=content,
        kind=PUSH_PERSONA_LIFE,
        scope="unknown",
        session_id="private_companion_v2:daily_outfit",
        platform=platform,
        occurred_at=str(occurred_at or ""),
        tags=("daily_outfit", "persona_life"),
        metadata=tuple(metadata),
        confidence=0.88,
        importance=0.48,
        context=ctx,
        visibility="bot_self",
    )


def build_generated_photo_push_record(
    context,
    *,
    artifact_id: str,
    caption: str,
    prompt: str = "",
    occurred_at: str = "",
) -> MemoryPushRecord | None:
    """Build an idempotent MemoryPushRecord for a delivered generated photo caption."""
    clean_artifact = str(artifact_id or "").strip()[:120]
    clean_caption = " ".join(str(caption or "").split()).strip()[:800]
    clean_prompt = " ".join(str(prompt or "").split()).strip()[:400]
    if not clean_artifact or not (clean_caption or clean_prompt):
        return None
    platform, anchor, base_meta, ctx = _context_push_identity(context)
    scope = getattr(context, "scope", None)
    is_private = getattr(scope, "kind", None) is ScopeKind.PRIVATE
    kind = PUSH_SHARED_EXPERIENCE if is_private else PUSH_PERSONA_LIFE
    visibility = "private_pair" if is_private else "bot_self"
    content = f"分享了一张生成的照片：{clean_caption or clean_prompt}"
    metadata = [
        *base_meta,
        ("event_type", "generated_photo"),
        ("action_label", "发送照片"),
        ("artifact_id", clean_artifact),
    ]
    if clean_prompt:
        metadata.append(("prompt_excerpt", clean_prompt[:240]))
    scope_anchor = getattr(context, "key", "") or anchor
    return MemoryPushRecord(
        memory_id=push_memory_id(kind, "generated_photo", scope_anchor, clean_artifact),
        content=content,
        kind=kind,
        scope="private" if is_private else "unknown",
        session_id="" if is_private else "private_companion_v2:generated_photo",
        platform=platform,
        occurred_at=str(occurred_at or ""),
        tags=("generated_photo", "visual_memory"),
        metadata=tuple(metadata),
        confidence=0.84,
        importance=0.45,
        context=ctx,
        visibility=visibility,
    )


def build_qzone_life_post_push_record(
    context,
    *,
    operation_id: str,
    text: str,
    image_count: int = 0,
    occurred_at: str = "",
) -> MemoryPushRecord | None:
    """Build an idempotent MemoryPushRecord for a published QZone life post."""
    op_id = str(operation_id or "").strip()[:120]
    clean_text = " ".join(str(text or "").split()).strip()[:1200]
    count = max(0, int(image_count or 0))
    if not op_id or (not clean_text and count <= 0):
        return None
    platform, anchor, base_meta, ctx = _context_push_identity(context)
    if clean_text and count > 0:
        content = f"发布了一条空间生活动态（附 {count} 张图）：{clean_text}"
    elif clean_text:
        content = f"发布了一条空间生活动态：{clean_text}"
    else:
        content = f"发布了一条纯图空间生活动态（附 {count} 张图）。"
    metadata = [
        *base_meta,
        ("event_type", "qzone_life_post"),
        ("action_label", "空间动态"),
        ("operation_id", op_id),
        ("image_count", count),
    ]
    return MemoryPushRecord(
        memory_id=push_memory_id(PUSH_PERSONA_LIFE, "qzone_life_post", anchor, op_id),
        content=content,
        kind=PUSH_PERSONA_LIFE,
        scope="unknown",
        session_id="private_companion_v2:qzone_life_post",
        platform=platform,
        occurred_at=str(occurred_at or ""),
        tags=("qzone", "life_post", "persona_life"),
        metadata=tuple(metadata),
        confidence=0.88,
        importance=0.5,
        context=ctx,
        visibility="bot_self",
    )


def build_dream_fragment_push_record(
    context,
    *,
    fragment_id: str,
    text: str,
    local_date: str = "",
    valence: float = 0.0,
    occurred_at: str = "",
) -> MemoryPushRecord | None:
    """Build an idempotent MemoryPushRecord for a grounded dream fragment."""
    fid = str(fragment_id or "").strip()[:120]
    clean_text = " ".join(str(text or "").split()).strip()[:400]
    if not fid or not clean_text:
        return None
    platform, _anchor, base_meta, ctx = _context_push_identity(context)
    if ctx is None or ctx.scope.kind is not ScopeKind.PRIVATE or ctx.audience.recipients != (ctx.actor.subject,):
        return None
    day = str(local_date or "").strip()[:32]
    prefix = f"{day} 梦境碎片：" if day else "梦境碎片："
    metadata = [
        *base_meta,
        ("event_type", "dream_fragment"),
        ("memory_type", "persona_life"),
        ("action_label", "梦境碎片"),
        ("fragment_id", fid),
        ("valence", round(max(-1.0, min(1.0, float(valence))), 3)),
    ]
    if day:
        metadata.append(("local_date", day))
    return MemoryPushRecord(
        memory_id=push_memory_id(PUSH_SHARED_EXPERIENCE, "dream_fragment", ctx.scope.key, fid),
        content=prefix + clean_text,
        kind=PUSH_SHARED_EXPERIENCE,
        scope="private",
        platform=platform,
        occurred_at=str(occurred_at or ""),
        tags=("dream_fragment", "dream", "persona_life"),
        metadata=tuple(metadata),
        confidence=0.78,
        importance=0.42,
        context=ctx,
        visibility="private_pair",
    )


__all__ = [
    "DEFAULT_MEMORY_PUSH",
    "MEMORY_ID_LIMIT",
    "MEMORY_PUSH_ID_PREFIX",
    "MemoryPushPort",
    "MemoryPushRecord",
    "NullMemoryPush",
    "PUSH_KINDS",
    "PUSH_PERSONA_LIFE",
    "PUSH_PROACTIVE_MESSAGE",
    "PUSH_SHARED_EXPERIENCE",
    "build_daily_outfit_push_record",
    "build_dream_fragment_push_record",
    "build_generated_photo_push_record",
    "build_qzone_life_post_push_record",
    "push_bot_identity_metadata",
    "push_memory",
    "push_memory_id",
    "resolve_push_user_name",
    "sanitize_memory_push_id",
    "sanitize_memory_push_name",
]
