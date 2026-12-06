"""In-memory, zero-disk-write ring buffer for last-3-turns live prompt inspection.

Design invariants:
1. Strictly memory-only (bounded per-window deque(maxlen=3) + LRU window cap 128).
   NEVER opens or writes to SQLite or disk.
2. Strictly read-only observer of outgoing LLM requests. NEVER modifies
   ``request.system_prompt`` or ``extra_user_content_parts`` (0 KV-Cache impact).
3. All stored preview snippets are redacted and bounded (<= 160 chars) before
   entering memory so credentials or large payloads are never retained.
"""

from __future__ import annotations

from collections import OrderedDict, deque
from collections.abc import Mapping
from datetime import datetime, timezone
import hashlib
import json
import math
import re
import threading
from typing import Any

from companion_v2.execution.models import digest
from companion_v2.sources.privacy import REDACTED, redact_text


MAX_TURNS_PER_WINDOW = 3
MAX_WINDOWS = 128
MAX_BLOCKS_PER_TURN = 64
MAX_SNIPPET_CHARS = 160

_INSPECTOR_ATTACH_LOCK = threading.Lock()
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]+")
_WHITESPACE_RE = re.compile(r"\s+")
_EXTRA_KEY_RE = re.compile(r"(?<![A-Za-z0-9_])(?:AIza[0-9A-Za-z_-]{20,}|sk-[A-Za-z0-9_-]{8,})(?![A-Za-z0-9_-])")
_QUERY_SECRET_RE = re.compile(
    r"([?&](?:api_?key|key|token|secret|access_token|auth)=)([^&\s\"'<>]+)",
    re.IGNORECASE,
)
_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\u3000-\u303f\uff00-\uffef]")


def _jump_setting(group: str, section: str, field: str, *, label: str = "") -> dict[str, str]:
    return {
        "kind": "setting",
        "group": group,
        "section": section,
        "field": field,
        "label": label or f"{group}.{field}",
    }


def _jump_system_prompt(key: str) -> dict[str, str]:
    return {
        "kind": "system_prompt",
        "key": key,
        "field": f"system.prompts.{key}",
        "label": f"system.prompts.{key}",
    }


# Canonical metadata per block_id: (chinese_label, source_field, jump_target)
BLOCK_METADATA: dict[str, tuple[str, str, dict[str, str] | None]] = {
    # Zone A: static / cacheable system_prompt segments
    "host_persona_prefix": ("核心人格与宿主系统前缀", "", None),
    "system_perception_policy": (
        "陪伴感知规则与静态契约",
        "system.prompts.reply_style",
        _jump_system_prompt("reply_style"),
    ),
    "expression_preferences": (
        "表达偏好与拟人规则",
        "conversation.reply.style_prompt",
        _jump_setting("conversation.reply", "style", "style_prompt", label="回复表达偏好"),
    ),
    "task_prompt": (
        "对话附加提示词",
        "system.prompts.reply_policy",
        _jump_system_prompt("reply_policy"),
    ),
    "role_profile": (
        "角色资料档案",
        "role.profile.name",
        _jump_setting("role.profile", "basic", "name", label="角色资料"),
    ),
    "relationship_profile": (
        "关系档案与称呼",
        "relationship.profile.relationship_stage",
        _jump_setting("relationship.profile", "relationship", "relationship_stage", label="关系档案"),
    ),
    "person_card_static": (
        "相识静态档案",
        "person.acquaintance.auto_card_enabled",
        _jump_setting("person.acquaintance", "cards", "auto_card_enabled", label="相识档案"),
    ),
    "growth": (
        "角色成长与长期目标",
        "conversation.perception.growth_context_limit",
        _jump_setting("conversation.perception", "budget", "growth_context_limit", label="角色成长预算"),
    ),
    "self_review": (
        "角色自我提醒",
        "conversation.perception.self_review_context_limit",
        _jump_setting("conversation.perception", "budget", "self_review_context_limit", label="自我提醒预算"),
    ),
    "voice_rules": (
        "语音回复静态规则",
        "conversation.reply.voice_enabled",
        _jump_setting("conversation.reply", "voice", "voice_enabled", label="语音回复设置"),
    ),
    "stable_background": (
        "固定背景前缀",
        "system.prompts.background",
        _jump_system_prompt("background"),
    ),
    # Zone B: dynamic per-turn user context blocks
    "sent_messages": (
        "本窗口已发主动消息与提醒",
        "conversation.perception.sent_history_round_limit",
        _jump_setting("conversation.perception", "budget", "sent_history_round_limit", label="已发消息预算"),
    ),
    "proactive_inspirations": (
        "本窗口主动灵感清单",
        "conversation.perception.inspirations_context_limit",
        _jump_setting("conversation.perception", "budget", "inspirations_context_limit", label="灵感清单预算"),
    ),
    "memory": (
        "当前私聊长期记忆",
        "memory.context_items",
        _jump_setting("memory", "budget", "context_items", label="私聊记忆预算"),
    ),
    "external_memory": (
        "外部记忆插件上下文",
        "memory.automatic_context",
        _jump_setting("memory", "budget", "automatic_context", label="记忆读取策略"),
    ),
    "legacy_memory": (
        "迁入的历史资料",
        "memory.context_items",
        _jump_setting("memory", "budget", "context_items", label="记忆读取预算"),
    ),
    "relationship": (
        "相处背景与关系进展",
        "conversation.perception.relationship_context_limit",
        _jump_setting("conversation.perception", "budget", "relationship_context_limit", label="相处背景预算"),
    ),
    "life": (
        "角色生活与近期日记",
        "conversation.perception.life_max_chars",
        _jump_setting("conversation.perception", "budget", "life_max_chars", label="角色生活预算"),
    ),
    "public_reading": (
        "角色近期阅读书目",
        "conversation.perception.life_activity_limit",
        _jump_setting("conversation.perception", "budget", "life_activity_limit", label="生活活动预算"),
    ),
    "open_items": (
        "当前未完成事项",
        "conversation.perception.open_items_context_limit",
        _jump_setting("conversation.perception", "budget", "open_items_context_limit", label="未完成事项预算"),
    ),
    "role_state": (
        "角色当前状态与感受",
        "role.state.humanized_state_intensity",
        _jump_setting("role.state", "intensity", "humanized_state_intensity", label="状态表达强度与预算"),
    ),
    "cross_window": (
        "跨窗口在场感知",
        "conversation.perception.awareness_context_limit",
        _jump_setting("conversation.perception", "budget", "awareness_context_limit", label="跨窗口感知预算"),
    ),
    "person_card": (
        "当前相识动态资料",
        "person.acquaintance.auto_card_enabled",
        _jump_setting("person.acquaintance", "cards", "auto_card_enabled", label="相识资料"),
    ),
    "knowledge_reference": (
        "角色知识资料",
        "knowledge.enabled",
        _jump_setting("knowledge", "basic", "enabled", label="知识库设置"),
    ),
    "knowledge_member_clue": (
        "本窗口成员线索",
        "knowledge.enabled",
        _jump_setting("knowledge", "basic", "enabled", label="知识库设置"),
    ),
    "expression_style": (
        "表达习惯参考",
        "expression.learning.enabled",
        _jump_setting("expression.learning", "basic", "enabled", label="表达习惯学习"),
    ),
    "account_links": (
        "关联账号上下文",
        "conversation.perception.awareness_context_limit",
        _jump_setting("conversation.perception", "budget", "awareness_context_limit", label="跨窗口感知"),
    ),
    "keyword_materials": ("关键词实时材料", "", None),
    "group_participation": (
        "群聊参与参考",
        "group.participation.enabled",
        _jump_setting("group.participation", "basic", "enabled", label="群聊参与设置"),
    ),
    "group_speaker": (
        "当前群聊发言者",
        "group.participation.enabled",
        _jump_setting("group.participation", "basic", "enabled", label="群聊参与设置"),
    ),
    "group_network": (
        "群成员与近期互动",
        "group.participation.enabled",
        _jump_setting("group.participation", "basic", "enabled", label="群聊参与设置"),
    ),
    "group_memory": (
        "群公共记忆",
        "group.participation.enabled",
        _jump_setting("group.participation", "basic", "enabled", label="群聊参与设置"),
    ),
    "private_group_context": (
        "发言者私聊背景摘要",
        "group.participation.enabled",
        _jump_setting("group.participation", "basic", "enabled", label="群聊参与设置"),
    ),
    "background_additional_guidance": (
        "动态注意与补充提示",
        "system.prompts.background",
        _jump_system_prompt("background"),
    ),
    "companion_background": (
        "陪伴背景总块",
        "system.prompts.background",
        _jump_system_prompt("background"),
    ),
    "private_reply_context": (
        "私聊对话时序与撤回前文",
        "conversation.perception.private_reply_before_turn_limit",
        _jump_setting("conversation.perception", "budget", "private_reply_before_turn_limit", label="私聊时序预算"),
    ),
    "conversation_perception": (
        "时间日历与环境感知",
        "conversation.perception.calendar_enabled",
        _jump_setting("conversation.perception", "calendar", "calendar_enabled", label="日历与时间感知"),
    ),
    "environment": (
        "运行环境与模型模态",
        "conversation.perception.platform_enabled",
        _jump_setting("conversation.perception", "environment", "platform_enabled", label="环境信息感知"),
    ),
    "expression_guidance": (
        "感知表达补充指导",
        "conversation.perception.guidance",
        _jump_setting("conversation.perception", "guidance", "guidance", label="表达补充指导"),
    ),
    "group_participation_hint": (
        "群聊准入与续接提示",
        "group.participation.enabled",
        _jump_setting("group.participation", "basic", "enabled", label="群聊参与设置"),
    ),
    "reply_format_guidance": (
        "分段与回复格式要求",
        "conversation.reply.segmentation_enabled",
        _jump_setting("conversation.reply", "segmentation", "segmentation_enabled", label="分段与发送设置"),
    ),
    "image_reference_material": (
        "参考图素材",
        "photo.reference.enabled",
        _jump_setting("photo.reference", "basic", "enabled", label="参考图设置"),
    ),
    "recall_query": (
        "撤回记录查询",
        "conversation.recall.enabled",
        _jump_setting("conversation.recall", "basic", "enabled", label="撤回转述设置"),
    ),
    "emoji_expression": ("表情情绪承接提示", "", None),
    "audio_transcription": ("语音消息转写", "", None),
    "animated_image_understanding": (
        "动图理解提示",
        "conversation.reply.astrbot_animated_image_understanding_enabled",
        _jump_setting("conversation.reply", "checks", "astrbot_animated_image_understanding_enabled", label="动图理解设置"),
    ),
    "original_current_message": ("唤醒词原句补充", "", None),
}

_SECTION_TITLE_TO_ID: dict[str, str] = {
    "本窗口已发送的主动消息与提醒": "sent_messages",
    "本窗口主动灵感清单": "proactive_inspirations",
    "当前私聊记忆": "memory",
    "外部记忆": "external_memory",
    "迁入的历史资料": "legacy_memory",
    "相处背景": "relationship",
    "角色生活": "life",
    "角色近期阅读书目": "public_reading",
    "角色成长": "growth",
    "角色自我提醒": "self_review",
    "当前未完成事项": "open_items",
    "角色当前状态": "role_state",
    "跨窗口在场": "cross_window",
    "当前相识资料": "person_card",
    "当前相识静态档案": "person_card_static",
    "角色知识资料": "knowledge_reference",
    "本窗口成员资料": "knowledge_member_clue",
    "表达习惯参考": "expression_style",
    "群聊参与参考": "group_participation",
    "当前群聊发言者": "group_speaker",
    "群成员与近期互动": "group_network",
    "群公共记忆": "group_memory",
    "当前发言者的私聊上下文摘要": "private_group_context",
    "表达偏好": "expression_preferences",
    "对话附加提示": "task_prompt",
}


def window_key_for(context: Any) -> str:
    """Derive a stable per-window, per-role isolation key for live inspection."""
    if isinstance(context, str) and context.strip():
        return context.strip()
    scope = getattr(context, "scope", None)
    scope_key = getattr(scope, "key", None)
    role_binding = getattr(context, "role_binding", None)
    role = getattr(role_binding, "role", None)
    role_id = getattr(role, "subject_id", None)
    if isinstance(scope_key, str) and scope_key:
        return digest(["live-injection-window.v1", scope_key, str(role_id or "")])
    ctx_key = getattr(context, "key", None)
    if isinstance(ctx_key, str) and ctx_key:
        return ctx_key
    return ""


def estimate_tokens(text: Any) -> int:
    """Fast, deterministic token estimate for mixed CJK/ASCII prompt content."""
    if not isinstance(text, str) or not text:
        return 0
    cjk_count = len(_CJK_RE.findall(text))
    other_count = max(0, len(text) - cjk_count)
    return max(1, math.ceil(cjk_count / 1.5 + other_count / 4.0))


def sanitize_snippet(value: Any, *, max_chars: int = MAX_SNIPPET_CHARS) -> str:
    """Redact credentials, strip control characters, and cap snippet length."""
    if value is None:
        return ""
    if isinstance(value, str):
        raw = value
    else:
        try:
            raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        except (TypeError, ValueError):
            raw = str(value)
    if not raw:
        return ""
    # Bound work on giant strings while preserving head for redaction.
    bounded = raw[: max(max_chars * 4, 512)]
    try:
        cleaned = redact_text(bounded)
    except ValueError:
        cleaned = bounded
    cleaned = _EXTRA_KEY_RE.sub(REDACTED, cleaned)
    cleaned = _QUERY_SECRET_RE.sub(lambda m: m.group(1) + REDACTED, cleaned)
    cleaned = _CONTROL_CHARS_RE.sub(" ", cleaned)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip()
    if len(cleaned) > max_chars:
        return cleaned[: max(1, max_chars - 1)].rstrip() + "…"
    return cleaned


def _block_meta(block_id: str, fallback_label: str = "") -> tuple[str, str, dict[str, str] | None]:
    meta = BLOCK_METADATA.get(block_id)
    if meta is not None:
        label, source_field, jump_target = meta
        return label, source_field, dict(jump_target) if isinstance(jump_target, Mapping) else None
    return fallback_label or block_id, "", None


def _detect_truncation_in_value(value: Any) -> tuple[bool, str]:
    """Inspect structured section payload for explicit truncation/partial markers."""
    if isinstance(value, Mapping):
        if value.get("truncated") is True or value.get("before_truncated") is True or value.get("after_truncated") is True:
            return True, "触发预算字符或条数截断"
        if value.get("selection_partial") is True:
            return True, "按每轮预算节选部分条目"
        omitted = value.get("core_omitted") or value.get("omitted")
        if type(omitted) is int and omitted > 0:
            return True, f"受预算上限影响省略 {omitted} 条"
        for sub in value.values():
            found, reason = _detect_truncation_in_value(sub)
            if found:
                return True, reason
    elif isinstance(value, (list, tuple)):
        for item in value:
            found, reason = _detect_truncation_in_value(item)
            if found:
                return True, reason
    return False, ""


def _json_len(value: Any) -> int:
    if isinstance(value, str):
        return len(value)
    try:
        return len(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    except (TypeError, ValueError):
        return len(str(value))


def _normalize_block(raw: Mapping[str, Any]) -> dict[str, Any]:
    block_id = str(raw.get("block_id") or "unknown")[:80]
    zone = raw.get("zone") if raw.get("zone") in ("system_static", "user_dynamic") else "user_dynamic"
    default_label, default_source, default_jump = _block_meta(block_id, str(raw.get("label") or ""))
    label = str(raw.get("label") or default_label)[:80]
    chars = max(0, int(raw.get("chars") or 0))
    est_tokens = raw.get("estimated_tokens")
    if type(est_tokens) is not int or est_tokens < 0:
        est_tokens = max(0, math.ceil(chars / 2.2)) if chars else 0
    item_count = raw.get("item_count")
    if type(item_count) is not int or item_count < 0:
        item_count = None
    truncated = bool(raw.get("truncated", False))
    truncation_reason = str(raw.get("truncation_reason") or "")[:120] if truncated else ""
    source_field = str(raw.get("source_field") or default_source)[:120]
    raw_jump = raw.get("jump_target")
    jump_target = dict(raw_jump) if isinstance(raw_jump, Mapping) else default_jump
    snippet = sanitize_snippet(raw.get("snippet", ""))
    return {
        "block_id": block_id,
        "label": label,
        "zone": zone,
        "zone_label": "静态前缀" if zone == "system_static" else "动态注入",
        "injection_slot": "system" if zone == "system_static" else "user_context",
        "chars": chars,
        "estimated_tokens": est_tokens,
        "share_pct": 0.0,
        "item_count": item_count,
        "truncated": truncated,
        "truncation_reason": truncation_reason,
        "source_field": source_field,
        "jump_target": jump_target,
        "snippet": snippet,
    }


def _copy_turn(turn: Mapping[str, Any]) -> dict[str, Any]:
    return {
        **turn,
        "zone_summary": {
            zone: dict(summary)
            for zone, summary in (turn.get("zone_summary") or {}).items()
        },
        "blocks": [
            {
                **block,
                "jump_target": dict(block["jump_target"]) if isinstance(block.get("jump_target"), Mapping) else None,
            }
            for block in (turn.get("blocks") or ())
        ],
    }


class LiveInjectionInspector:
    """Thread-safe bounded in-memory ring buffer storing last 3 turns per window."""

    def __init__(
        self,
        *,
        max_turns_per_window: int = MAX_TURNS_PER_WINDOW,
        max_windows: int = MAX_WINDOWS,
    ) -> None:
        self.max_turns_per_window = max(1, int(max_turns_per_window))
        self.max_windows = max(1, int(max_windows))
        self._lock = threading.Lock()
        self._windows: OrderedDict[str, deque[dict[str, Any]]] = OrderedDict()

    def record_turn(
        self,
        window_key: str,
        *,
        turn_id: str = "",
        recorded_at: datetime | str | None = None,
        channel: str = "private",
        scope_kind: str = "private",
        scene: str = "reply",
        system_prompt: str = "",
        dynamic_context_chars: int | None = None,
        blocks: tuple[Mapping[str, Any], ...] | list[Mapping[str, Any]] = (),
    ) -> dict[str, Any] | None:
        key = str(window_key or "").strip()
        if not key:
            return None
        if isinstance(recorded_at, datetime):
            stamp = (
                recorded_at.astimezone(timezone.utc).isoformat(timespec="seconds")
                if recorded_at.tzinfo is not None
                else recorded_at.replace(tzinfo=timezone.utc).isoformat(timespec="seconds")
            )
        elif isinstance(recorded_at, str) and recorded_at.strip():
            stamp = recorded_at.strip()[:64]
        else:
            stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")

        system_text = system_prompt if isinstance(system_prompt, str) else ""
        sha256_hex = hashlib.sha256(system_text.encode("utf-8")).hexdigest()

        normalized = [_normalize_block(item) for item in list(blocks)[:MAX_BLOCKS_PER_TURN] if isinstance(item, Mapping)]
        static_chars = sum(b["chars"] for b in normalized if b["zone"] == "system_static")
        dynamic_chars = sum(b["chars"] for b in normalized if b["zone"] == "user_dynamic")
        if type(dynamic_context_chars) is int and dynamic_context_chars >= 0:
            measured_dynamic_chars = dynamic_context_chars
        else:
            measured_dynamic_chars = dynamic_chars
        total_chars = sum(b["chars"] for b in normalized)
        total_tokens = sum(b["estimated_tokens"] for b in normalized)
        for block in normalized:
            block["share_pct"] = round((block["chars"] / total_chars) * 100.0, 1) if total_chars > 0 else 0.0

        static_tokens = sum(b["estimated_tokens"] for b in normalized if b["zone"] == "system_static")
        dynamic_tokens = sum(b["estimated_tokens"] for b in normalized if b["zone"] == "user_dynamic")
        static_count = sum(1 for b in normalized if b["zone"] == "system_static")
        dynamic_count = sum(1 for b in normalized if b["zone"] == "user_dynamic")
        truncated_count = sum(1 for b in normalized if b["truncated"])

        record = {
            "turn_id": str(turn_id or "")[:80],
            "recorded_at": stamp,
            "channel": str(channel or scope_kind or "private")[:32],
            "scope_kind": str(scope_kind or "private")[:32],
            "scene": str(scene or "reply")[:32],
            "system_prompt_sha256": sha256_hex,
            "system_prompt_fingerprint": sha256_hex[:12],
            "system_prompt_chars": len(system_text),
            "dynamic_context_chars": measured_dynamic_chars,
            "total_chars": total_chars,
            "total_estimated_tokens": total_tokens,
            "block_count": len(normalized),
            "truncated_count": truncated_count,
            "zone_summary": {
                "system_static": {
                    "label": "静态前缀（可缓存）",
                    "chars": static_chars,
                    "estimated_tokens": static_tokens,
                    "block_count": static_count,
                    "share_pct": round((static_chars / total_chars) * 100.0, 1) if total_chars > 0 else 0.0,
                },
                "user_dynamic": {
                    "label": "本轮动态注入",
                    "chars": dynamic_chars,
                    "estimated_tokens": dynamic_tokens,
                    "block_count": dynamic_count,
                    "share_pct": round((dynamic_chars / total_chars) * 100.0, 1) if total_chars > 0 else 0.0,
                },
            },
            "blocks": normalized,
        }

        with self._lock:
            bucket = self._windows.get(key)
            if bucket is None:
                bucket = deque(maxlen=self.max_turns_per_window)
                self._windows[key] = bucket
            else:
                self._windows.move_to_end(key)
            bucket.append(record)
            while len(self._windows) > self.max_windows:
                self._windows.popitem(last=False)
        return _copy_turn(record)

    def recent_turns(self, window_key: str, *, limit: int = MAX_TURNS_PER_WINDOW) -> tuple[dict[str, Any], ...]:
        """Return newest-first snapshots for ``window_key`` without mutating storage."""
        key = str(window_key or "").strip()
        if not key:
            return ()
        clamped_limit = max(1, min(self.max_turns_per_window, int(limit or self.max_turns_per_window)))
        with self._lock:
            bucket = self._windows.get(key)
            if not bucket:
                return ()
            self._windows.move_to_end(key)
            items = list(reversed(bucket))[:clamped_limit]
            return tuple(_copy_turn(item) for item in items)

    def window_count(self) -> int:
        with self._lock:
            return len(self._windows)

    def clear(self, window_key: str | None = None) -> None:
        with self._lock:
            if window_key is None:
                self._windows.clear()
            else:
                self._windows.pop(str(window_key).strip(), None)


def get_live_injection_inspector(application: Any) -> LiveInjectionInspector | None:
    """Return the per-application in-memory LiveInjectionInspector (creating lazily)."""
    if application is None:
        return None
    existing = getattr(application, "_live_injection_inspector", None)
    if isinstance(existing, LiveInjectionInspector):
        return existing
    with _INSPECTOR_ATTACH_LOCK:
        existing = getattr(application, "_live_injection_inspector", None)
        if isinstance(existing, LiveInjectionInspector):
            return existing
        inspector = LiveInjectionInspector()
        try:
            setattr(application, "_live_injection_inspector", inspector)
        except (AttributeError, TypeError):
            return None
        return inspector


def build_live_injection_blocks(
    *,
    system_prompt: str,
    state: Mapping[str, Any] | None,
    prepared: Mapping[str, Any] | None,
    details: Mapping[str, Any] | None,
) -> list[dict[str, Any]]:
    """Decompose the outgoing system prompt and dynamic user context into inspectable blocks."""
    blocks: list[dict[str, Any]] = []
    state = state if isinstance(state, Mapping) else {}
    prepared = prepared if isinstance(prepared, Mapping) else {}
    details = details if isinstance(details, Mapping) else {}

    # ------------------------------------------------------------------
    # Zone A: static / cacheable system_prompt
    # ------------------------------------------------------------------
    sys_text = system_prompt if isinstance(system_prompt, str) else ""
    accounted_static_chars = 0

    perception_policy = state.get("_perception_policy")
    policy_block = None
    if isinstance(perception_policy, str) and perception_policy.strip() and perception_policy in sys_text:
        accounted_static_chars += len(perception_policy)
        policy_block = {
            "block_id": "system_perception_policy",
            "zone": "system_static",
            "chars": len(perception_policy),
            "estimated_tokens": estimate_tokens(perception_policy),
            "snippet": sanitize_snippet(perception_policy),
        }

    snapshots = prepared.get("context_section_snapshots")
    snapshot_list = list(snapshots) if isinstance(snapshots, (list, tuple)) else []
    stable_snapshots = [s for s in snapshot_list if isinstance(s, Mapping) and s.get("stable") is True]
    dynamic_snapshots_by_title: dict[str, list[Mapping[str, Any]]] = {}
    for snap in snapshot_list:
        if isinstance(snap, Mapping) and snap.get("stable") is not True:
            title = str(snap.get("title") or "")
            if title:
                dynamic_snapshots_by_title.setdefault(title, []).append(snap)

    stable_blocks: list[dict[str, Any]] = []
    injected_stable = state.get("_stable_prompt_instruction")
    stable_instruction = injected_stable if isinstance(injected_stable, str) and injected_stable else (
        prepared.get("stable_prompt_instruction") or ""
    )
    stable_present = bool(
        isinstance(stable_instruction, str) and stable_instruction.strip() and stable_instruction in sys_text
    )
    if stable_present and stable_snapshots:
        for snap in stable_snapshots:
            chars = max(0, int(snap.get("chars") or 0))
            if chars <= 0:
                continue
            accounted_static_chars += chars
            stable_blocks.append({
                "block_id": str(snap.get("section") or "stable_background"),
                "label": str(snap.get("title") or "") or _block_meta(str(snap.get("section") or ""))[0],
                "zone": "system_static",
                "chars": chars,
                "estimated_tokens": estimate_tokens(snap.get("snippet") or "") if chars <= MAX_SNIPPET_CHARS else max(1, math.ceil(chars / 2.0)),
                "item_count": snap.get("item_count"),
                "truncated": bool(snap.get("truncated", False)),
                "truncation_reason": str(snap.get("truncation_reason") or ""),
                "snippet": sanitize_snippet(snap.get("snippet") or ""),
            })
    elif stable_present:
        accounted_static_chars += len(stable_instruction)
        stable_blocks.append({
            "block_id": "stable_background",
            "zone": "system_static",
            "chars": len(stable_instruction),
            "estimated_tokens": estimate_tokens(stable_instruction),
            "snippet": sanitize_snippet(stable_instruction),
        })

    voice_instruction = state.get("_voice_prompt_instruction")
    voice_block = None
    if isinstance(voice_instruction, str) and voice_instruction.strip() and voice_instruction in sys_text:
        accounted_static_chars += len(voice_instruction)
        voice_block = {
            "block_id": "voice_rules",
            "zone": "system_static",
            "chars": len(voice_instruction),
            "estimated_tokens": estimate_tokens(voice_instruction),
            "snippet": sanitize_snippet(voice_instruction),
        }

    # Remaining host persona & system prompt prefix (never negative).
    host_chars = max(0, len(sys_text) - accounted_static_chars)
    if host_chars > 0:
        host_preview = sys_text[: min(host_chars, MAX_SNIPPET_CHARS * 2)]
        blocks.append({
            "block_id": "host_persona_prefix",
            "zone": "system_static",
            "chars": host_chars,
            "estimated_tokens": max(1, math.ceil(host_chars / 2.0)) if host_chars > len(host_preview) else estimate_tokens(host_preview),
            "snippet": sanitize_snippet(host_preview),
        })
    if policy_block is not None:
        blocks.append(policy_block)
    blocks.extend(stable_blocks)
    if voice_block is not None:
        blocks.append(voice_block)

    # ------------------------------------------------------------------
    # Zone B: dynamic per-turn <companion_v2_context> payload
    # ------------------------------------------------------------------
    handled_keys = set()

    background = details.get("companion_background")
    if background is not None:
        handled_keys.add("companion_background")
        if isinstance(background, Mapping) and isinstance(background.get("sections"), (list, tuple)):
            for section in background["sections"]:
                if not isinstance(section, Mapping):
                    continue
                title = str(section.get("title") or "").strip()
                matched_snap = None
                if title and dynamic_snapshots_by_title.get(title):
                    matched_snap = dynamic_snapshots_by_title[title].pop(0)
                block_id = (
                    str(matched_snap.get("section") or "")
                    if isinstance(matched_snap, Mapping) and matched_snap.get("section")
                    else _SECTION_TITLE_TO_ID.get(title, "")
                )
                if not block_id:
                    text_body = str(section.get("text") or "")
                    if text_body.startswith("【") and "】" in text_body:
                        extracted = text_body[1 : text_body.index("】")].strip()
                        block_id = _SECTION_TITLE_TO_ID.get(extracted, "companion_background")
                        title = title or extracted
                    else:
                        block_id = "companion_background"
                materials = section.get("materials")
                item_count = len(materials) if isinstance(materials, (list, tuple)) else (
                    matched_snap.get("item_count") if isinstance(matched_snap, Mapping) else None
                )
                chars = _json_len(section)
                truncated, reason = _detect_truncation_in_value(section)
                if not truncated and isinstance(matched_snap, Mapping) and matched_snap.get("truncated"):
                    truncated = True
                    reason = str(matched_snap.get("truncation_reason") or "触发预算截断")
                snippet_source = (
                    matched_snap.get("snippet")
                    if isinstance(matched_snap, Mapping) and matched_snap.get("snippet")
                    else section.get("text") or section.get("materials") or section
                )
                blocks.append({
                    "block_id": block_id,
                    "label": _block_meta(block_id, title)[0],
                    "zone": "user_dynamic",
                    "chars": chars,
                    "estimated_tokens": estimate_tokens(
                        json.dumps(section, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                    ),
                    "item_count": item_count,
                    "truncated": truncated,
                    "truncation_reason": reason,
                    "snippet": sanitize_snippet(snippet_source),
                })
            additional = background.get("additional_guidance")
            if isinstance(additional, str) and additional.strip():
                blocks.append({
                    "block_id": "background_additional_guidance",
                    "zone": "user_dynamic",
                    "chars": len(additional),
                    "estimated_tokens": estimate_tokens(additional),
                    "snippet": sanitize_snippet(additional),
                })
        else:
            raw_bg = background if isinstance(background, str) else json.dumps(background, ensure_ascii=False)
            blocks.append({
                "block_id": "companion_background",
                "zone": "user_dynamic",
                "chars": len(raw_bg),
                "estimated_tokens": estimate_tokens(raw_bg),
                "snippet": sanitize_snippet(raw_bg),
            })

    if "private_reply_context" in details:
        handled_keys.add("private_reply_context")
        prc = details["private_reply_context"]
        item_count = None
        if isinstance(prc, Mapping):
            item_count = sum(
                len(prc.get(k) or ())
                for k in ("before_input", "after_input", "current_inputs")
                if isinstance(prc.get(k), (list, tuple))
            )
        truncated, reason = _detect_truncation_in_value(prc)
        serialized = json.dumps(prc, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        blocks.append({
            "block_id": "private_reply_context",
            "zone": "user_dynamic",
            "chars": len(serialized),
            "estimated_tokens": estimate_tokens(serialized),
            "item_count": item_count,
            "truncated": truncated,
            "truncation_reason": reason,
            "snippet": sanitize_snippet(serialized),
        })

    if "conversation" in details:
        handled_keys.add("conversation")
        conv = details["conversation"]
        serialized = json.dumps(conv, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        blocks.append({
            "block_id": "conversation_perception",
            "zone": "user_dynamic",
            "chars": len(serialized),
            "estimated_tokens": estimate_tokens(serialized),
            "item_count": len(conv) if isinstance(conv, Mapping) else None,
            "snippet": sanitize_snippet(serialized),
        })

    direct_key_map = (
        ("environment", "environment"),
        ("expression_guidance", "expression_guidance"),
        ("group_participation_hint", "group_participation_hint"),
        ("reply_format_guidance", "reply_format_guidance"),
        ("image_reference_material", "image_reference_material"),
        ("recall_query", "recall_query"),
        ("emoji_expression", "emoji_expression"),
        ("audio_transcription", "audio_transcription"),
        ("astrbot_animated_image_understanding", "animated_image_understanding"),
        ("original_current_message", "original_current_message"),
    )
    for detail_key, block_id in direct_key_map:
        if detail_key not in details:
            continue
        handled_keys.add(detail_key)
        value = details[detail_key]
        serialized = value if isinstance(value, str) else json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        truncated, reason = _detect_truncation_in_value(value)
        item_count = None
        if detail_key == "recall_query" and isinstance(value, Mapping) and isinstance(value.get("entries"), (list, tuple)):
            item_count = len(value["entries"])
        elif isinstance(value, Mapping):
            item_count = len(value)
        blocks.append({
            "block_id": block_id,
            "zone": "user_dynamic",
            "chars": len(serialized),
            "estimated_tokens": estimate_tokens(serialized),
            "item_count": item_count,
            "truncated": truncated,
            "truncation_reason": reason,
            "snippet": sanitize_snippet(serialized),
        })

    # Capture any remaining top-level dynamic detail keys without hiding them.
    for extra_key, value in details.items():
        if extra_key in handled_keys:
            continue
        serialized = value if isinstance(value, str) else json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        blocks.append({
            "block_id": str(extra_key)[:80],
            "label": str(extra_key)[:80],
            "zone": "user_dynamic",
            "chars": len(serialized),
            "estimated_tokens": estimate_tokens(serialized),
            "snippet": sanitize_snippet(serialized),
        })

    return blocks


def record_core_reply_live_injection(
    application: Any,
    event: Any,
    request: Any,
    prepared: Mapping[str, Any] | None,
    details: Mapping[str, Any] | None,
    *,
    state: Mapping[str, Any] | None = None,
    dynamic_context_chars: int | None = None,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    """Passively record one outgoing core-reply prompt breakdown into memory.

    Never mutates ``request``, ``prepared``, ``details``, or any database state.
    """
    if application is None or not isinstance(prepared, Mapping):
        return None
    inspector = get_live_injection_inspector(application)
    if inspector is None:
        return None
    context = prepared.get("context")
    win_key = window_key_for(context)
    if not win_key:
        return None

    system_prompt = getattr(request, "system_prompt", "")
    if not isinstance(system_prompt, str):
        system_prompt = ""
    blocks = build_live_injection_blocks(
        system_prompt=system_prompt,
        state=state if isinstance(state, Mapping) else None,
        prepared=prepared,
        details=details if isinstance(details, Mapping) else None,
    )
    scope = getattr(context, "scope", None)
    scope_kind = getattr(getattr(scope, "kind", None), "value", "private")
    channel = str(prepared.get("channel") or scope_kind or "private")
    turn_id = str(prepared.get("turn_id") or "")
    recorded_at = now
    if recorded_at is None:
        tasks = getattr(application, "tasks", None)
        now_fn = getattr(tasks, "now", None) if tasks is not None else None
        if callable(now_fn):
            try:
                recorded_at = now_fn()
            except Exception:
                recorded_at = None
    return inspector.record_turn(
        win_key,
        turn_id=turn_id,
        recorded_at=recorded_at,
        channel=channel,
        scope_kind=scope_kind,
        scene="reply",
        system_prompt=system_prompt,
        dynamic_context_chars=dynamic_context_chars,
        blocks=blocks,
    )
