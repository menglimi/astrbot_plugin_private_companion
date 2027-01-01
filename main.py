# -*- coding: utf-8 -*-
"""AstrBot entry for private conversation and explicitly authorized groups."""

from __future__ import annotations

import asyncio
import base64
import inspect
import time
from collections.abc import Mapping
from dataclasses import replace as replace_dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, StarTools, register

from .astrbot_host.upgrade_source import preserve_host_configuration

# Keep recent plugin log records in memory for the governance page. This is
# process-local and dashboard-only; it never creates or rotates a log file.
from .astrbot_host.log_buffer import install_log_buffer
install_log_buffer()

# AstrBot can prune keys unknown to the new schema before constructing the Star.
preserve_host_configuration()

from .astrbot_host.import_lifecycle import activate_plugin_imports, retire_plugin_imports

# AstrBot imports plugins as ``data.plugins.<directory>.main`` without adding
# the plugin directory itself to sys.path.  The isolated core intentionally
# keeps its release package name ``companion_v2``; this host entry owns that
# one import path and releases it after a clean plugin shutdown.
_PLUGIN_ROOT = str(Path(__file__).resolve().parent)
_CORE_PATH_INSERTED = activate_plugin_imports(_PLUGIN_ROOT, __name__)

# 宿主的 Provider 管理器可能早于插件 initialize() 就按配置里已保存的
# breezeblue_tts_api 实例化 Provider（页面访问时的 ensure 只是兜底），所以模块导入
# 阶段就补注册一次；pytest 没有宿主包时返回 "unavailable"，无任何副作用。
from .astrbot_host.breeze_provider import ensure_breeze_provider
ensure_breeze_provider(logger)

from .astrbot_host.multi_controller import AstrBotMultiController
from .astrbot_host.conversation_reset import install_native_reset_marker
from .astrbot_host.core_reply import (
    CORE_REPLY_CONTEXT_EXTRA,
    SILENT_SEND_DENIAL_CODES,
    activate_core_reply_delivery_guard,
    adopt_core_reply_event,
    finish_core_reply_presence,
    inject_core_reply_prompt,
    is_core_sendable_message,
    is_task_error,
    prepare_core_reply_event,
    register_active_core_reply,
    repair_tool_call_history,
    restore_core_reply_event,
    restore_core_reply_prepared,
    suppress_recalled_turn_history,
    task_error_code,
    unregister_active_core_reply,
)
from .astrbot_host.core_reply_tools import (
    inject_core_reply_tools,
    inject_core_reply_tools_async,
    inject_core_turn_notes,
    prepare_group_turn_notes,
)
from .astrbot_host.core_reply_prefetch import (
    prefetch_core_reply_hotpath_io,
    resolve_perception_prefetch,
    unwrap_prefetch,
)
from .astrbot_host.core_reply_preparation import measure_core_preparation
from .astrbot_host.core_reply_presence import agent_presence_begin, agent_presence_done, observe_native_reply_presence
from .astrbot_host.core_reply_decision import prepare_core_reply_decision
from .astrbot_host.core_reply_closing import (
    prepare_private_closing_decision,
    prepare_private_closing_decision_async,
)
from .astrbot_host.core_reply_cadence import prepare_core_reply_passive_cadence
from .astrbot_host.native import warm_session_settings
from .astrbot_host.core_reply_tool_dispatch import observe_core_tool_dispatch_begin, restore_core_tool_dispatch
from .astrbot_host.core_reply_turn_gate import close_core_reply_turn, install_core_reply_turn
from .astrbot_host.core_reply_tool_guard import (
    close_core_reply_tool_guard, install_core_reply_tool_guard, managed_turn, mark_managed_turn,
)
from .astrbot_host.core_reply_mentions import prefer_group_mention_continuation, prepare_bare_mention_request
from .astrbot_host.core_reply_forwards import (
    PARSED_FORWARDS_EXTRA,
    _extract_reply_snippet,
    apply_debounced_private_merge,
    await_event_forwards_parsed,
    claim_core_reply_forward_injection,
    coalesce_debounced_forwards,
    combine_text_and_forward_summary,
    component_kind,
    ensure_event_forwards_parsed,
    event_has_media_or_reply,
    event_has_top_level_forwards,
    event_will_enter_astrbot_llm,
    extract_private_debounce_input,
    format_forwards_for_observation,
    forward_burst_debounce_policy,
    get_parsed_forwards,
    inject_core_reply_forwards,
    merge_followup_forwards,
    merge_parsed_forward_payloads,
    parse_event_forwards,
    prepare_and_inject_core_reply_forwards,
    prepare_forward_only_request,
    private_debounce_input,
    resolve_forward_intake_policy,
    set_parsed_forwards,
    sync_raw_message_images,
)
from .astrbot_host.core_reply_native_send import inject_core_reply_send_tool
from .astrbot_host.core_reply_perception import (
    inject_core_reply_perception_context, inject_core_reply_perception_policy,
    schedule_post_turn_proactive_persist, sync_proactive_history_before_turn,
)
from .astrbot_host.relationship_authority_bridge import attach_v2_relationship_authority_async
from .astrbot_host.native_extensions.host_events import (
    prepare_native_host_request, observe_native_host_response, observe_native_host_result,
)
from .astrbot_host.core_reply_segmentation import (
    activate_core_reply_segmentation, prepare_core_reply_segmentation,
    prepare_core_reply_streaming_boundary, prepare_core_result_decoration,
)
from .astrbot_host.core_reply_tracking import (
    activate_core_reply_tracking, adopt_core_reply_tracking, finish_core_reply_tracking,
    mark_core_reply_inflight, observe_core_group_participation, prepare_core_reply_tracking,
)
from .astrbot_host.core_reply_telemetry import (
    finish_core_reply_telemetry, observe_core_agent_begin, observe_core_agent_done,
    observe_core_llm_response, observe_core_reply_delivery, observe_core_tool_finished,
    observe_core_tool_started, observe_core_waiting_llm_request, prepare_core_reply_telemetry,
    observe_core_reply_suppressed,
)
from .astrbot_host.calendar_command import parse_calendar_command
from .astrbot_host.functional_commands import classify_functional_command, inject_functional_command_instruction
from .astrbot_host.group_command import receive_group_llm_command
from .astrbot_host.group_courtesy import hold_reason as group_courtesy_reason
from .astrbot_host.diagnostic_command import receive_diagnostic_command
from .astrbot_host.reset_command import receive_reset_command
from .astrbot_host.phone_command import receive_phone_command
from .astrbot_host.zero_token_commands import receive_zero_token_command
from companion_v2.conversation.group_debounce_settings import GroupDebounceSettings
from companion_v2.conversation.group_llm_block import GroupLLMBlock
from companion_v2.conversation.group_timing import SELF_MENTION
from companion_v2.conversation import debounce_log
from .astrbot_host.private_debounce import PrivateDebounce, PrivateDeliveryDedup
from .astrbot_host.private_reply_decision import PrivateReplyDecision, log_decision as log_private_reply_decision
from .astrbot_host.group_debounce import (
    GROUP_DEBOUNCE_SCOPE,
    GroupDebounce,
    GroupHighIntensityQueueConfig,
    apply_group_debounced_merge,
    attach_group_burst_context,
    group_bare_image_attachments,
    group_debounce_text,
    replace_group_plain_text,
)
from companion_v2.adapters.astrbot.group import group_event_route
from companion_v2.adapters.astrbot.voice_stt import has_external_stt_extra, read_stt_extra
from .astrbot_host.private_reply_followup import PrivateReplyFollowUps
from .astrbot_host.private_turn_lifecycle import (
    PrivateTurnLifecycle,
    TurnStage,
    is_soft_barge_in_aborted,
)
from .astrbot_host.core_reply_steering import is_steering_aborted
from .astrbot_host.astrbot_compat import (
    inspect_active_host_turn,
    is_host_session_lock_held,
    resolve_active_host_turn,
    stop_active_host_turn,
)
from .astrbot_host.core_reply_followup_guard import (
    SUPERSEDED_GROUP_REASONS,
    CoreReplyFollowUpGuard,
    event_requires_media_serialization,
    event_umo,
)
from .astrbot_host.event_routing import (
    COMPANION_INTAKE_PRIORITY, competing_command_handler, suppress_default_reply,
)
from .astrbot_host.shared_host_migration import migrate_single_target_config
from .astrbot_host.storage_location import prepare_storage_root, resolve_data_root
from companion_v2.product import PRODUCT_VERSION
from companion_v2.execution.models import TaskError
from companion_v2.diagnostics.inbound import InboundNoReplyLedger, SUPPRESSED, UNMET
from companion_v2.conversation.private_reply_context import merged_input_sequence
from .astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
from .astrbot_host.recalls import is_notice_event
from .astrbot_host.stranger_notice import refuse_stranger
from .astrbot_host.telegram_forward import label_telegram_forward
from .astrbot_host.telegram_private_media import restore_voice_caption


PLUGIN_NAME = "astrbot_plugin_private_companion"
PLUGIN_VERSION = PRODUCT_VERSION
_ACTIVE_EXTENSION_API = None


def get_private_companion_api():
    """Return this loaded plugin generation's public API while it is active."""
    api = _ACTIVE_EXTENSION_API
    controller = getattr(api, "controller", None)
    if api is None or controller is None or getattr(controller, "_terminated", True):
        return None
    return api


# 婉拒陌生号里，只有"该发却发不出去"才算预期未回。开关关闭、冷却、当日额度、
# 权限或文案不可用，都是设计内的安静，连排障台账都不该记。
STRANGER_NOTICE_FAILURES = frozenset({
    "stranger_notice_session_unavailable",
    "stranger_notice_settings_unavailable",
    "stranger_notice_send_failed",
    "stranger_notice_processing_failed",
})
GROUP_INPUT_PASSTHROUGH_FAILURES = frozenset({
    "host_group_media_unsupported",
    "host_media_unsupported",
})
CORE_REPLY_IDENTITY_FAILURE_PREFIXES = (
    "host_persona_", "host_conversation_", "host_native_lookup_timeout", "host_core_reply_capture_failed",
)
RETRYABLE_HOST_STARTUP_CODES = frozenset({
    "host_platform_unavailable", "host_platform_changed", "host_account_unavailable",
    "host_account_changed", "host_persona_unavailable",
    "host_persona_window_unbound", "host_conversation_changed", "host_startup_failed",
    "host_provider_required", "host_provider_unavailable",
    "staging_preflight_failed",
})
# A denied final send is the one refusal the user feels as silence, and it is
# never replayed. Say which gate refused the reply and whether it can clear by
# itself, so an operator can tell a dropped account from a removed target.
CORE_REPLY_SEND_DENIAL_HINTS = {
    "host_client_offline": "该账号的原生连接在生成期间断开，本条回复作废（不会补发）",
    "host_not_claimed": "该事件已不在当前配置的目标里，本条回复作废",
    "host_not_accepting": "共享宿主已停止接收入站消息，本条回复作废",
    "host_not_running": "共享宿主未在运行，本条回复作废",
    "host_terminated": "共享宿主正在停止，本条回复作废",
    "host_target_mismatch": "本轮回复的目标在生成期间改变，本条回复作废",
    "host_connection_changed": "该账号的原生连接在热重载前后已被替换，本条回复作废（不会补发）",
    "core_reply_target_changed": "本轮回复的目标在准入之后改变，本条回复作废",
    "core_reply_event_changed": "原生事件在准入之后改变，本条回复作废",
    "core_reply_context_changed": "身份、路由或角色在准入之后改变，本条回复作废",
    "core_reply_instruction_changed": "人格提示词在准入之后改变，本条回复作废",
    "host_persona_changed": "当前人格与准入时不同，本条回复作废",
    "message_withdrawn": "触发消息已被撤回，本条回复按撤回静默",
    "group_quiet": "本群暂时安静，本条回复已取消",
    "group_addressed_elsewhere": "群友已接话或发言人改为点名其他成员，本条回复已取消",
    "group_llm_blocked": "该群已开启模型封锁，本条回复作废",
    "private_access_dialogue_denied": "该私聊用户已失去对话权限，本条回复作废",
}


def _can_continue_astrbot_core_reply(code):
    if isinstance(code, str) and code.startswith(CORE_REPLY_IDENTITY_FAILURE_PREFIXES):
        return False
    if code in {
        "host_reply_settings_unavailable", "host_core_reply_prepare_failed",
        "host_not_claimed", "application_not_running", "host_core_reply_conversation_unavailable",
        "host_session_settings_timeout",
    }:
        return True
    return False


def _chain_has_populated_content(chain: Any) -> bool:
    """Return True when a message result chain contains non-empty text or a non-Plain component."""
    if not chain:
        return False
    if not isinstance(chain, (list, tuple)):
        return True
    for part in chain:
        kind = getattr(getattr(part, "type", None), "value", getattr(part, "type", None))
        if kind == "Plain" or type(part).__name__ == "Plain":
            if str(getattr(part, "text", "") or "").strip():
                return True
            continue
        return True
    return False


def _has_populated_event_result(event: Any) -> bool:
    """Return True when an upstream handler already attached a concrete reply result on ``event``."""
    getter = getattr(event, "get_result", None)
    result = getter() if callable(getter) else None
    if result is None:
        return False
    if isinstance(result, str):
        return bool(result.strip())
    is_stopped = getattr(result, "is_stopped", None)
    if callable(is_stopped) and is_stopped():
        return True
    if _chain_has_populated_content(getattr(result, "chain", None)) or getattr(result, "async_stream", None) is not None:
        return True
    content_type = getattr(getattr(result, "result_content_type", None), "name", None)
    return content_type in {"LLM_RESULT", "STREAMING_RESULT", "STREAMING_FINISH", "AGENT_RUNNER_ERROR"}


def _is_external_stt_cache_only(event: Any) -> bool:
    """Return True when upstream ``astrbot_plugin_hear_voice``（兼容 ``_gemini_stt_*``）suppressed a group voice turn to cache-only."""
    return read_stt_extra(event, "cache_only") is True and read_stt_extra(event, "should_reply") is False


def _is_explicit_non_hijacking_external_stt(event: Any) -> bool:
    """Return True when upstream ``astrbot_plugin_hear_voice``（兼容 ``_gemini_stt_*``）explicitly declared a non-hijacking turn."""
    hijacked = read_stt_extra(event, "hijacked")
    non_hijacking = read_stt_extra(event, "non_hijacking")
    if hijacked is True or non_hijacking is False:
        return False
    if hijacked is False or non_hijacking is True:
        return True
    return read_stt_extra(event, "notify_only_sent") is True


def _should_skip_hijacked_external_stt(event: Any) -> bool:
    """Return True ONLY when an external STT plugin genuinely hijacked or replied to this turn.

    Non-hijacking ``astrbot_plugin_hear_voice``（兼容 ``_gemini_stt_*``）sets
    ``_hear_voice_should_reply=True`` and ``_hear_voice_cache_only=False`` alongside
    ``_hear_voice_non_hijacking=True`` and ``_hear_voice_hijacked=False`` (both on success and
    under ``on_stt_fail="pass"`` / ``"notify_pass"``; ``notify_pass`` may also set
    ``_hear_voice_notify_only_sent=True`` and fall back to ``event.send()`` which sets
    ``_has_send_oper=True``). Only legacy un-flagged STT plugins treat ``_has_send_oper`` as a
    hijack takeover clue. Events without any external STT extra are never treated as an
    external STT hijack.
    """
    if not has_external_stt_extra(event):
        return False
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return False
    hijacked = read_stt_extra(event, "hijacked")
    non_hijacking = read_stt_extra(event, "non_hijacking")
    notify_only_sent = read_stt_extra(event, "notify_only_sent")
    if hijacked is True or non_hijacking is False:
        return True
    if hijacked is False or non_hijacking is True or notify_only_sent is True:
        is_stopped = getattr(event, "is_stopped", None)
        if callable(is_stopped) and is_stopped():
            return True
        if getter("provider_request") is not None:
            return True
        return False
    if getattr(event, "_has_send_oper", False):
        return True
    is_stopped = getattr(event, "is_stopped", None)
    if callable(is_stopped) and is_stopped():
        return True
    if getter("provider_request") is not None:
        return True
    return _has_populated_event_result(event)


def _is_host_wakeup_event(event: Any) -> bool:
    """True for AstrBot native ``AgentWakeupEvent`` (cron / background_task) turns (#1243).

    Host wakeups run AstrBot's own scheduled prompt and deliver via
    ``send_message_to_user``; companion hooks must pass them through transparently.
    """
    return getattr(event, "event_kind", None) == "agent_wakeup"


@register(
    PLUGIN_NAME,
    "menglimi",
    "我会永远陪着你 V2.0 统一陪伴宿主，整合核心生活能力与公开拓展 API。",
    PLUGIN_VERSION,
)
class PrivateCompanionV2StagingPlugin(Star):
    PLATFORM_STARTUP_COALESCE_SECONDS = 1.5
    PLATFORM_BATCH_COALESCE_SECONDS = 0.05
    STARTUP_COLD_BOOT_GRACE_SECONDS = 15.0

    def __init__(self, context: Context, config: dict[str, Any] | None = None):
        self._imports_retired = False
        try:
            super().__init__(context, config)
            self._host_start_task = None
            self._core_reply_owner = None
            self._constructed_at = time.monotonic()
            self._startup_failure_key = None
            self._startup_failure_at = 0.0
            self._session_settings_warm_task = None
            self._qzone_life_publisher = None
            self._qzone_credential_watch = None
            self._dsh_tasks = None
            self._kv_prefix_drift_guard = None
            self.config = config if config is not None else {}
            default_data_root = resolve_data_root(Path(StarTools.get_data_dir(PLUGIN_NAME)).resolve())
            data_root = prepare_storage_root(default_data_root, self.config)
            data_root.mkdir(parents=True, exist_ok=True)
            migrated, changed = migrate_single_target_config(self.config)
            if changed:
                self.config.clear()
                self.config.update(migrated)
            self.staging = AstrBotMultiController(context, self.config, data_root)
            self._retire_context_reset_marker = install_native_reset_marker(context)
            self.staging.default_data_root = default_data_root
            config_object = config if hasattr(config, "save_config") else None
            if config_object is not None:
                self.staging.save_plugin_config = self._save_plugin_config
                if changed:
                    try:
                        config_object.save_config()
                    except Exception:
                        logger.warning("[CompanionV2] 旧单目标设置已在内存迁移，但持久化失败", exc_info=True)
            try:
                repaired = self.staging.repair_legacy_config()
            except Exception:
                repaired = {}
                logger.warning("[CompanionV2] 旧配置自愈检查失败", exc_info=True)
            if repaired:
                logger.warning("[CompanionV2] 启动时已自动修复旧策略字段：%s", repaired)
            # One public facade exposes the body and its seven internal modules.
            # Independent third-party integrations use their documented APIs.
            self.extension_api = UnifiedCompanionExtensionAPI(self.staging, claim=True)
            global _ACTIVE_EXTENSION_API
            _ACTIVE_EXTENSION_API = self.extension_api
            self._laya_decision_port = None
            try:
                from companion_v2.decision.port import LayaDecisionPort, register_laya_decision_port
                self._laya_decision_port = register_laya_decision_port(
                    LayaDecisionPort(self._laya_service_for_bus),
                    host_context=context,
                )
            except Exception:
                logger.warning("[CompanionV2] Laya 跨插件决策总线注册失败", exc_info=True)
            try:
                self.staging.register_routes()
            except Exception:
                logger.warning("[CompanionV2] 共享宿主管理 API 注册失败", exc_info=True)
        except BaseException:
            self._retire_failed_initialization()
            raise

    def _retire_failed_initialization(self) -> None:
        if self._imports_retired:
            return
        global _ACTIVE_EXTENSION_API
        if _ACTIVE_EXTENSION_API is getattr(self, "extension_api", None):
            _ACTIVE_EXTENSION_API = None
        close_ext = getattr(getattr(self, "extension_api", None), "close_extensions", None)
        if callable(close_ext):
            try:
                close_ext()
            except Exception:
                pass
        kv_guard = getattr(self, "_kv_prefix_drift_guard", None)
        self._kv_prefix_drift_guard = None
        if kv_guard is not None:
            try:
                kv_guard.clear()
            except Exception:
                pass
        laya_port = getattr(self, "_laya_decision_port", None)
        self._laya_decision_port = None
        if laya_port is not None:
            try:
                from companion_v2.decision.port import unregister_laya_decision_port
                unregister_laya_decision_port(laya_port, host_context=getattr(self, "context", None))
            except Exception:
                pass
        retire_reset_marker = getattr(self, "_retire_context_reset_marker", None)
        if callable(retire_reset_marker):
            try:
                retire_reset_marker()
            except Exception:
                logger.warning("[CompanionV2] 初始化失败后清理 reset 标记失败", exc_info=True)
        staging = getattr(self, "staging", None)
        unregister_routes = getattr(staging, "unregister_routes", None)
        if callable(unregister_routes):
            try:
                unregister_routes()
            except Exception:
                logger.warning("[CompanionV2] 初始化失败后注销管理路由失败", exc_info=True)
        try:
            retire_plugin_imports(_PLUGIN_ROOT, __name__, path_inserted=_CORE_PATH_INSERTED,
                                  entry_globals=globals())
        except Exception:
            logger.warning("[CompanionV2] 初始化失败后清理导入模块失败", exc_info=True)
        finally:
            self._imports_retired = True

    def _save_plugin_config(self, candidate: dict[str, Any]) -> None:
        from .astrbot_host.settings import normalize_legacy_model_fallback_ids

        normalize_legacy_model_fallback_ids(candidate)
        previous = dict(self.config)
        # Update keys in place before removing obsolete keys so concurrent readers
        # on the event loop never observe a clear() empty-dict window.
        for key, value in candidate.items():
            self.config[key] = value
        for stale_key in [key for key in tuple(self.config.keys()) if key not in candidate]:
            self.config.pop(stale_key, None)
        try:
            self.config.save_config()
        except Exception:
            for key, value in previous.items():
                self.config[key] = value
            for stale_key in [key for key in tuple(self.config.keys()) if key not in previous]:
                self.config.pop(stale_key, None)
            raise

    def _record_no_reply(self, event, reason_code, *, origin_key=None, channel=None, event_ref=None,
                         stage="intake", turn=None, expected=True, code=None):
        """Resolve one inbound that produced no reply.

        ``expected`` is the polarity, and it is the whole contract: only a reply
        that was genuinely expected and then not delivered reaches the platform
        log. Anything outside this plugin's targets, any disabled feature and
        any deliberate silence is recorded at most in the bounded ledger.
        """
        event_ref = event_ref or uuid4().hex
        if code in SILENT_SEND_DENIAL_CODES:
            return event_ref
        if event is not None:
            getter = getattr(event, "get_extra", None)
            state = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
            prepared = state.get("prepared") if isinstance(state, dict) else None
            if self._skip_group_observation_for_prepared(prepared, event):
                return event_ref
        if channel is None:
            kind = getattr(getattr(getattr(event, "message_obj", None), "type", None), "value", None)
            channel = "private" if kind == "FriendMessage" else "group" if kind == "GroupMessage" else "unknown"
        runtime = getattr(self.staging, "runtime", None)
        if runtime is not None:
            try:
                InboundNoReplyLedger(runtime).emit(
                    expectation=UNMET if expected else SUPPRESSED, stage=stage,
                    turn=turn or event_ref, reason_code=reason_code, observed_at=self.staging.now(),
                    channel=channel, origin_key=origin_key, event_ref=event_ref, code=code)
            except Exception as error:
                logger.error("[CompanionV2] 未回复排障记录写入失败 event_ref=%s error_type=%s",
                             event_ref, type(error).__name__)
        return event_ref

    def _harassment_guard(self):
        guard = getattr(self, "_harassment", None)
        if guard is None:
            from .astrbot_host.harassment import HarassmentGuard
            guard = HarassmentGuard()
            self._harassment = guard
        return guard

    def _harassment_recent_messages(self, scope: str, user_id: str, current_text: str) -> tuple[str, ...]:
        """Return prior recent raw messages for this private user and record the current one."""
        history = getattr(self, "_harassment_recent", None)
        if history is None:
            history = {}
            self._harassment_recent = history
        key = (str(scope or ""), str(user_id or ""))
        entries = list(history.get(key) or ())
        recent = tuple(entries[-6:])
        cleaned = str(current_text or "").strip()[:320]
        if cleaned:
            entries.append(cleaned)
            history[key] = entries[-8:]
            if len(history) > 1024:
                history.pop(next(iter(history)), None)
        return recent

    def _harassment_llm_fallback(self, event):
        """Build an optional lightweight routed LLM fallback callable for harassment triage."""
        context = getattr(self, "context", None)
        if context is None:
            return None

        async def _fallback(*, prompt: str, text: str = "", recent_messages=()):
            del text, recent_messages
            umo = str(getattr(event, "unified_msg_origin", "") or "").strip() or None
            provider = None
            # Prefer the companion plugin's configured lightweight task provider
            # before falling back to the main foreground chat model.
            staging = getattr(self, "staging", None)
            settings = getattr(staging, "settings", None)
            common = getattr(settings, "common", None)
            config_model = self.config.get("model", {}) if isinstance(getattr(self, "config", None), dict) else {}
            preferred_pid = str(
                getattr(common, "provider_id", "")
                or getattr(settings, "provider_id", "")
                or (config_model.get("provider_id", "") if isinstance(config_model, dict) else "")
                or ""
            ).strip()
            get_by_id = getattr(context, "get_provider_by_id", None)
            if preferred_pid and callable(get_by_id):
                try:
                    candidate = get_by_id(preferred_pid)
                    if candidate is not None and callable(getattr(candidate, "text_chat", None)):
                        provider = candidate
                except Exception:
                    provider = None
            if provider is None:
                get_provider = getattr(context, "get_using_provider", None)
                if callable(get_provider):
                    try:
                        provider = get_provider(umo) if umo else get_provider()
                    except TypeError:
                        provider = get_provider()
                    except Exception:
                        provider = None
            if provider is None or not callable(getattr(provider, "text_chat", None)):
                return None
            response = await provider.text_chat(prompt=prompt, contexts=[])
            completion = getattr(response, "completion_text", None)
            if isinstance(completion, str) and completion.strip():
                return completion
            if isinstance(response, str) and response.strip():
                return response
            return None

        return _fallback

    @staticmethod
    def _harassment_features(event):
        message = getattr(getattr(event, "message_obj", None), "message", None)
        mentions = 0
        media = False
        if isinstance(message, (list, tuple)):
            for part in message:
                kind = getattr(part, "type", None)
                name = getattr(kind, "value", kind)
                if name == "At":
                    mentions += 1
                elif name in ("Image", "Record", "Video", "File"):
                    media = True
        return mentions, media

    @staticmethod
    def _harassment_scope(event):
        origin = getattr(event, "unified_msg_origin", "")
        return str(origin or getattr(event, "session_id", "") or "")

    @staticmethod
    def _harassment_user(event):
        sender = getattr(getattr(event, "message_obj", None), "sender", None)
        user_id = getattr(sender, "user_id", "")
        if not user_id:
            getter = getattr(event, "get_sender_id", None)
            user_id = getter() if callable(getter) else ""
        return str(user_id or "")

    def _laya_debounce_service(self, context=None):
        staging = getattr(self, "staging", None)
        session = getattr(staging, "session", None) or getattr(staging, "last_session", None)
        application = getattr(session, "application", None)
        resolver = getattr(application, "laya_decision_resolver", None)
        if callable(resolver) and context is not None:
            try:
                return resolver(context)
            except Exception:
                return None
        return None

    def _laya_service_for_event(self, event=None):
        """Resolve an optional LayaDecisionService for intake/pre-reply gates without raising."""
        try:
            if event is not None and callable(getattr(event, "get_extra", None)):
                state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
                if isinstance(state, dict):
                    prepared = state.get("prepared")
                    context = prepared.get("context") if isinstance(prepared, dict) else None
                    if context is not None:
                        svc = self._laya_debounce_service(context)
                        if svc is not None:
                            return svc
            staging = getattr(self, "staging", None)
            data_root = getattr(staging, "data_root", None)
            if data_root is None:
                return None
            from .astrbot_host.laya_client import build_laya_decision_service
            runtime = getattr(staging, "runtime", None)
            origin_key = self._harassment_scope(event) if event is not None else None
            return build_laya_decision_service(
                data_root,
                runtime=runtime,
                origin_key=origin_key or None,
                astrbot_context=getattr(self, "context", None),
                config=lambda: getattr(self, "config", None),
            )
        except Exception:
            return None

    def _laya_service_for_bus(self):
        """Resolve a shared read-only LayaDecisionService for cross-plugin LayaDecisionPort."""
        try:
            staging = getattr(self, "staging", None)
            data_root = getattr(staging, "data_root", None)
            if data_root is None:
                return None
            from .astrbot_host.laya_client import build_laya_decision_service
            from companion_v2.decision.client import LANE_BACKGROUND_MEMORY
            session = getattr(staging, "session", None) or getattr(staging, "last_session", None)
            runtime = getattr(getattr(session, "application", None), "runtime", None) or getattr(staging, "runtime", None)
            return build_laya_decision_service(
                data_root,
                runtime=runtime,
                origin_key="external_plugin_bus",
                astrbot_context=getattr(self, "context", None),
                config=lambda: getattr(self, "config", None),
                default_lane=LANE_BACKGROUND_MEMORY,
            )
        except Exception:
            return None

    def _private_debounce_manager(self):
        manager = getattr(self, "_private_debounce", None)
        if manager is None:
            from .astrbot_host.private_semantic_debounce import (
                LayaTurnCompleteness, classifier_from_config,
            )
            config = getattr(self, "config", None) or {}
            manager = PrivateDebounce(
                semantic=classifier_from_config(config),
                laya_semantic=LayaTurnCompleteness(
                    self._laya_debounce_service,
                    options=config.get("private_debounce_semantic") if isinstance(config, dict) else None,
                ),
            )
            self._private_debounce = manager
        return manager

    def _private_reply_decider(self):
        decider = getattr(self, "_private_reply_decision", None)
        if decider is None:
            decider = self._private_reply_decision = PrivateReplyDecision()
        return decider

    async def _assess_private_reply(self, manager, reservation, event, plan, *, event_ref):
        pending = reservation.pending
        pending.waiting_for_reply_input = True
        try:
            application = getattr(getattr(self.staging, "session", None), "application", None)
            assessment = await self._private_reply_decider().assess(event, plan, application, event_ref=event_ref)
            if pending.force_ready:
                return "ready", None
            if assessment.action != "wait":
                return "ready", assessment
            log_private_reply_decision(event_ref, "wait", assessment.reason)
            status = await manager.wait_for_reply_input(
                reservation, event, seconds=plan.private_reply_decision.wait_seconds)
            return status, assessment
        finally:
            pending.waiting_for_reply_input = False

    def _group_debounce_manager(self):
        manager = getattr(self, "_group_debounce", None)
        if manager is None:
            config = getattr(self, "config", None)
            high_intensity = GroupHighIntensityQueueConfig.from_host_config(config)
            manager = GroupDebounce(high_intensity=high_intensity)
            self._group_debounce = manager
        return manager

    def _recent_bare_image_cache(self):
        cache = getattr(self, "_recent_bare_image_cache_store", None)
        if cache is None:
            from .astrbot_host.group_debounce import RecentBareImageCache
            cache = RecentBareImageCache()
            self._recent_bare_image_cache_store = cache
        return cache

    def _ensure_event_loop_watchdog(self):
        watchdog = getattr(self, "_event_loop_watchdog", None)
        if watchdog is None:
            from .astrbot_host.event_loop_watchdog import EventLoopStallWatchdog
            watchdog = EventLoopStallWatchdog(name="private_companion")
            self._event_loop_watchdog = watchdog
        if not watchdog.running:
            watchdog.start()
        return watchdog

    def _record_silent_group_bare_image(self, event, *, group_target: str, group_sender: str, prepared=None) -> bool:
        if not group_target or not group_sender:
            return False
        from .astrbot_host.group_debounce import extract_bare_image_locators
        locators = extract_bare_image_locators(event)
        if not locators:
            return False
        msg_obj = getattr(event, "message_obj", None)
        mid = str(getattr(msg_obj, "message_id", "") or "").strip()
        if not mid or self._is_event_id_recalled_silenced(prepared, mid):
            return False
        recorded = self._recent_bare_image_cache().record(
            group_target,
            group_sender,
            message_id=mid,
            locators=locators,
        )
        if recorded:
            logger.debug(
                "[CompanionV2] 群聊未消费裸图已暂存候选缓存 target=%s sender=%s count=%d",
                group_target, group_sender, len(locators),
            )
        return recorded

    async def _consume_group_bare_image_candidate(self, event, prepared, *, application) -> bool:
        from .astrbot_host.group_debounce import RECENT_BARE_IMAGE_EXTRA, is_bare_image_followup
        from .astrbot_host.turn_intent_router import get_event_turn_intent_bundle

        admission = prepared.get("group_admission") or {}
        trigger = prepared.get("group_trigger") or {}
        message_id = admission.get("recent_bare_image_id")
        cache = getattr(self, "_recent_bare_image_cache_store", None)
        if not message_id or cache is None or not is_bare_image_followup(event, trigger, reason=admission.get("reason")):
            return False
        if not trigger.get("bare_mention"):
            bundle = get_event_turn_intent_bundle(event)
            if (bundle is None or not bundle.has_head("group_image_reference")
                    or bundle.group_image_reference != "recent_image"):
                return False

        context = prepared["context"]
        sender = prepared["native_input"].principal.native_account_id
        recalls = application.messages.recalls
        if await asyncio.to_thread(recalls.recalled, context.scope, message_id, sender):
            cache.evict_message(message_id, group_target=prepared["target_id"])
            return False
        entries = cache.consume(prepared["target_id"], sender, message_id=message_id)
        if not entries:
            return False
        latest = entries[-1]
        event.set_extra(RECENT_BARE_IMAGE_EXTRA, {
            "locators": latest.locators[-1:],
            "message_ids": (latest.message_id,),
            "age_seconds": max(1.0, time.monotonic() - latest.recorded_at),
        })
        return True

    async def _attach_group_bare_image(self, event, request, prepared, application):
        from .astrbot_host.core_reply_media import attach_recent_bare_images_to_request

        sender = prepared["native_input"].principal.native_account_id
        scope = prepared["context"].scope
        recalls = application.messages.recalls

        async def source_recalled(message_id):
            return await asyncio.to_thread(recalls.recalled, scope, message_id, sender)

        return await attach_recent_bare_images_to_request(event, request, source_recalled=source_recalled)

    async def _attach_native_bare_mention_image(self, event, request):
        cache = getattr(self, "_recent_bare_image_cache_store", None)
        if cache is None:
            return
        route = group_event_route(event)
        target = self.staging.target_for_event(event)
        if target is None:
            return
        entries = cache.peek(target.target_id, route.sender_id)
        if not entries or not await self.staging.session_topology.reply_enabled(event):
            return
        candidate = await self.staging.group_reply_candidate(event)
        if candidate.failure is not None:
            return
        admission = candidate.unwrap()
        if not admission.get("admitted"):
            return
        result = await self.staging.prepare_core_reply_context(event, target, group_admission=admission)
        if result.failure is not None:
            return
        plan = result.unwrap()
        prepared = {
            "target_id": target.target_id,
            "context": plan.context,
            "connection_lease": plan.connection_lease,
            "event_id": plan.captured.event_id,
            "instruction": plan.captured.instruction,
            "native_input": plan.captured,
            "group_admission": {"recent_bare_image_id": entries[-1].message_id},
            "group_trigger": {**admission["trigger_facts"], "bare_mention": True},
        }
        authorize = await self.staging.authorize_core_reply(event, target, prepared)
        if authorize.failure is not None:
            return
        application = self.staging.session.application
        if await self._consume_group_bare_image_candidate(event, prepared, application=application):
            await self._attach_group_bare_image(event, request, prepared, application)

    def _evict_recalled_group_bare_image(self, event) -> int:
        cache = getattr(self, "_recent_bare_image_cache_store", None)
        if cache is None:
            return 0
        getter = getattr(event, "get_extra", None)
        record = getter("_companion_v2_authenticated_recall") if callable(getter) else None
        if record is None or getattr(getattr(record, "kind", None), "value", None) != "group":
            return 0
        session = getattr(self.staging, "session", None)
        groups = getattr(getattr(session, "bridge", None), "groups", None)
        lookup = getattr(groups, "target_for_route", None)
        target = lookup(record.platform, record.account_id, record.native_scope_id) if callable(lookup) else None
        if target is None:
            return 0
        removed = cache.evict_message(record.message_id, group_target=target.target_id)
        if removed > 0:
            logger.info("[CompanionV2] 撤回已清除群聊候选裸图缓存 message_id=%s removed=%d", record.message_id, removed)
        return removed

    async def _filter_group_image_recalls(self, event, entries, sender_id):
        scope = event.get_extra(GROUP_DEBOUNCE_SCOPE)
        application = getattr(getattr(self.staging, "session", None), "application", None)
        recalls = getattr(getattr(application, "messages", None), "recalls", None)
        if scope is None or recalls is None:
            return entries
        kept = []
        for item in entries:
            source, text = item[:2]
            if source is not event and not text.strip() and group_bare_image_attachments(source):
                mid = str(getattr(source.message_obj, "message_id", "") or "")
                try:
                    if await asyncio.to_thread(recalls.recalled, scope, mid, sender_id):
                        continue
                except Exception:
                    logger.warning("[CompanionV2] 群聊补图撤回状态不可用，跳过该图")
                    continue
            kept.append(item)
        return tuple(kept)

    async def _resolve_group_debounce_settings(self, event, target):
        """Read this group's live debounce policy (window > role > installation fallback)."""
        resolver = getattr(self.staging, "group_debounce_settings_for_event", None)
        if not callable(resolver):
            return None
        try:
            resolved = resolver(event, target)
            if inspect.isawaitable(resolved):
                resolved = await resolved
            if isinstance(resolved, GroupDebounceSettings):
                return resolved
            if isinstance(resolved, Mapping):
                return GroupDebounceSettings.from_values(resolved)
        except Exception as error:
            logger.warning(
                "[CompanionV2] 群聊防抖设置读取失败，回退默认策略 target=%s error_type=%s",
                getattr(target, "target_id", ""),
                type(error).__name__,
            )
        return None

    def _private_delivery_dedup(self):
        dedup = getattr(self, "_private_delivery_seen", None)
        if dedup is None:
            dedup = PrivateDeliveryDedup()
            self._private_delivery_seen = dedup
        return dedup

    def _private_delivery_duplicate(self, event, target):
        """Whether the platform delivered this exact native message twice."""
        raw_id = getattr(getattr(event, "message_obj", None), "message_id", None)
        normalized_id = str(raw_id).strip() if raw_id is not None else ""
        if not normalized_id or normalized_id.casefold() in {"none", "null"}:
            return False
        key = (str(getattr(target, "target_id", "") or ""), normalized_id)
        return self._private_delivery_dedup().duplicate(key)

    def _private_reply_followups(self):
        manager = getattr(self, "_private_followup", None)
        if manager is None:
            manager = PrivateReplyFollowUps()
            self._private_followup = manager
        return manager

    def _finish_private_followup_event(self, event, *, reason=None):
        followups = self._private_reply_followups()
        finisher = getattr(followups, "finish_event", None)
        if not callable(finisher):
            return False
        if reason is not None:
            try:
                return bool(finisher(event, reason=reason))
            except TypeError:
                return bool(finisher(event))
        return bool(finisher(event))

    def _private_turn_lifecycle(self):
        tracker = getattr(self, "_private_turn_lifecycle_tracker", None)
        if tracker is None:
            tracker = PrivateTurnLifecycle()
            self._private_turn_lifecycle_tracker = tracker
        return tracker

    def _finish_private_turn_lifecycle(self, event):
        tracker = getattr(self, "_private_turn_lifecycle_tracker", None)
        if tracker is not None:
            return tracker.finish(event)
        return False

    def _cancel_soft_barge_in_turn(self, aborted_event):
        self._finish_private_followup_event(aborted_event, reason="soft_barge_in")
        unregister_active_core_reply(aborted_event)
        finish_core_reply_tracking(aborted_event, log_completion=False)
        finish_core_reply_presence(aborted_event, force=True)
        followup_guard = getattr(self, "_core_followup_guard", None)
        if followup_guard is not None:
            followup_guard.finish_turn(aborted_event)

    @staticmethod
    def _has_unresolved_reply_attachment(attachments) -> bool:
        for part in attachments or ():
            if component_kind(part) != "Reply":
                continue
            chain = getattr(part, "chain", None)
            if isinstance(chain, (list, tuple)) and chain:
                continue
            msg_str = getattr(part, "message_str", None) or getattr(part, "text", None)
            if isinstance(msg_str, str) and msg_str.strip():
                continue
            return True
        return False

    def _core_reply_followup_guard(self):
        guard = getattr(self, "_core_followup_guard", None)
        if guard is None:
            guard = CoreReplyFollowUpGuard(host_context=getattr(self, "context", None))
            self._core_followup_guard = guard
        return guard

    def _cleanup_captured_core_followup(self, event, prepared, *, event_ref="", channel="",
                                        reason="follow_up_captured"):
        """Release plugin turn state when an admitted event never runs its own core turn."""
        followups = getattr(self, "_private_followup", None)
        if followups is not None:
            followups.finish_event(event)
        self._finish_private_turn_lifecycle(event)
        finish_core_reply_tracking(event, log_completion=False)
        if isinstance(prepared, dict):
            phase = ("absorbed" if reason in {"follow_up_captured", "multitarget_batched", *SUPERSEDED_GROUP_REASONS}
                     else "failed")
            self._observe_core_phase(prepared, phase)
        restore_core_reply_event(event)
        finish_core_reply_presence(event, force=True)
        if reason == "follow_up_captured":
            getter = getattr(event, "get_extra", None)
            captured = getter("_follow_up_captured") if callable(getter) else None
            target_run_id = captured.get("target_run_id") if isinstance(captured, Mapping) else None
            logger.info(
                "[CompanionV2] 核心追发消息已并入在途轮次，清理本条跟踪状态 "
                "event_ref=%s channel=%s target_run_id=%s",
                event_ref or "unknown", channel or "unknown", target_run_id or "-")

    async def _enter_core_reply_followup_guard(
        self, event, *, event_ref="", channel="", prepared=None, defer_text_behind_active=False,
    ):
        """Serialize media follow-ups and attach cleanup for host follow-up absorption."""
        def on_turn_done(done_event, done_task):
            if is_soft_barge_in_aborted(done_event):
                self._cleanup_captured_core_followup(
                    done_event, prepared, event_ref=event_ref, channel=channel,
                    reason="soft_barge_in")
                return
            getter = getattr(done_event, "get_extra", None)
            captured = getter("_follow_up_captured") if callable(getter) else None
            if captured:
                self._cleanup_captured_core_followup(
                    done_event, prepared, event_ref=event_ref, channel=channel,
                    reason="follow_up_captured")
                return
            state = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
            stalled = isinstance(state, dict) and state.get("_core_handoff_timeout") is True
            if done_task.cancelled() and not stalled:
                self._cleanup_captured_core_followup(
                    done_event, prepared, event_ref=event_ref, channel=channel,
                    reason="task_cancelled")
                return
            try:
                failed = not done_task.cancelled() and done_task.exception() is not None
            except Exception:
                failed = False
            if failed:
                self._cleanup_captured_core_followup(
                    done_event, prepared, event_ref=event_ref, channel=channel,
                    reason="task_failed")
                return
            is_stopped = getattr(done_event, "is_stopped", None)
            if (channel == "private" and isinstance(prepared, dict) and event_ref
                    and isinstance(state, dict) and state.get("prepared") is prepared
                    and state.get("_core_request_seen") is not True
                    and callable(is_stopped) and not is_stopped()
                    and not getattr(done_event, "_has_send_oper", False)
                    and not getattr(done_event, "call_llm", False)
                    and event_will_enter_astrbot_llm(done_event)):
                reason = "core_pipeline_stalled" if stalled else "core_pipeline_silent"
                self._cleanup_captured_core_followup(
                    done_event, prepared, event_ref=event_ref, channel=channel, reason=reason)
                self._record_no_reply(done_event, reason,
                    origin_key=prepared.get("origin_key"), channel=channel,
                    event_ref=event_ref, stage="core_handoff", turn=event_ref)
                if callable(getattr(self.staging, "authorize_core_reply", None)):
                    pending = self.__dict__.setdefault("_silent_core_notices", set())
                    notice = asyncio.create_task(
                        self._notice_silent_core_reply(done_event, prepared), name="companion:core-silent-notice")
                    pending.add(notice)
                    notice.add_done_callback(pending.discard)

        try:
            return await self._core_reply_followup_guard().enter(
                event,
                event_ref=event_ref,
                channel=channel,
                on_turn_done=on_turn_done,
                defer_text_behind_active=defer_text_behind_active,
            )
        except asyncio.CancelledError:
            self._cleanup_captured_core_followup(
                event, prepared, event_ref=event_ref, channel=channel, reason="wait_cancelled")
            raise

    async def _notice_silent_core_reply(self, event, prepared):
        """Send a one-line fallback after the native pipeline has exited."""
        staging = self.staging
        try:
            target = staging.target_for_event(event)
            if target is None or not await staging.session_topology.reply_enabled(event):
                return
            result = await staging.authorize_core_reply(event, target, prepared)
            followup = self._private_reply_followups().active_for(target.target_id)
            if (not result.is_success or getattr(staging, "_terminated", False) or event.is_stopped()
                    or getattr(event, "_has_send_oper", False)
                    or (followup is not None and followup.event is not event)
                    or self._core_reply_followup_guard().has_active_turn(event)):
                return
            from astrbot.core.message.components import Plain
            from astrbot.core.message.message_event_result import MessageChain

            await event.send(MessageChain([Plain("刚才这条消息没能处理完，可以再发一次。")]))
        except Exception as error:
            logger.warning("[CompanionV2] 私聊兜底提示发送失败 event_ref=%s error_type=%s",
                           prepared.get("event_ref"), type(error).__name__)

    _CORE_HANDOFF_HARD_STALL_SECONDS = 180.0

    def _host_context(self):
        staging_ctx = getattr(getattr(self, "staging", None), "context", None)
        if staging_ctx is not None:
            return staging_ctx
        own_ctx = getattr(self, "context", None)
        if own_ctx is not None:
            return own_ctx
        guard = getattr(self, "_core_followup_guard", None)
        return getattr(guard, "_host_context", None)

    def _watch_core_handoff_delay(
        self,
        event,
        event_ref,
        *,
        timeout_seconds=60,
        hard_stall_seconds=None,
    ):
        owner = asyncio.current_task()
        if owner is None:
            return
        admitted = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        loop = asyncio.get_running_loop()
        check_interval = max(0.0, float(timeout_seconds))
        stall_ceiling = (
            max(0.0, float(hard_stall_seconds))
            if hard_stall_seconds is not None
            else max(self._CORE_HANDOFF_HARD_STALL_SECONDS, check_interval * 3.0)
        )
        stop_grace_seconds = (
            min(5.0, max(0.05, check_interval))
            if check_interval > 0
            else 0.05
        )
        watch_started = loop.time()
        active_handle: list[asyncio.TimerHandle | None] = [None]
        control_tasks = self.__dict__.setdefault("_handoff_watchdog_tasks", set())
        tracker: dict[str, Any] = {
            "turn_key": None,
            "last_sig": None,
            "last_progress_mono": watch_started,
            "progress_observed": False,
            "logged_waiting_key": None,
            "stop_stage": 0,
            "stop_requested_at": None,
            "seen_prior_turn": False,
            "unblocked_since": None,
        }

        def schedule(delay: float) -> None:
            if owner.done() or getattr(owner, "cancelling", lambda: 0)():
                return
            if active_handle[0] is not None:
                active_handle[0].cancel()
            active_handle[0] = loop.call_later(max(0.0, delay), expire)

        def fail_stalled(*, reason_detail: str = "", lock_held: bool | None = None) -> None:
            state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            if not isinstance(state, dict) or state is not admitted:
                return
            state["_core_handoff_timeout"] = True
            if reason_detail:
                state["_core_handoff_timeout_detail"] = reason_detail
            if lock_held is not None:
                state["_core_handoff_session_lock_held"] = lock_held
            logger.warning(
                "[CompanionV2] 私聊交接等待超时 event_ref=%s seconds=%s code=core_pipeline_stalled "
                "detail=%s suspected_session_lock_wait=%s",
                event_ref,
                timeout_seconds,
                reason_detail or "handoff_timeout",
                "unknown" if lock_held is None else str(bool(lock_held)).lower(),
            )
            owner.cancel()

        def expire() -> None:
            active_handle[0] = None
            state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            get_result = getattr(event, "get_result", None)
            if (
                owner.done()
                or getattr(owner, "cancelling", lambda: 0)()
                or event.is_stopped()
                or getattr(event, "_has_send_oper", False)
                or getattr(event, "call_llm", False)
                or event.get_extra("_follow_up_captured")
                or not isinstance(state, dict)
                or state is not admitted
                or state.get("_core_request_seen")
                or state.get("send_attempts")
                or (callable(get_result) and get_result() is not None)
            ):
                return

            now = loop.time()
            umo = event_umo(event)
            prior_turn, prior_runner = resolve_active_host_turn(
                umo, context=self._host_context(), exclude_event=event,
            )

            if prior_turn is None and prior_runner is None:
                if tracker["seen_prior_turn"]:
                    if tracker["unblocked_since"] is None:
                        tracker["unblocked_since"] = now
                        tracker["turn_key"] = None
                        tracker["stop_stage"] = 0
                        tracker["stop_requested_at"] = None
                        schedule(check_interval if check_interval > 0 else stop_grace_seconds)
                        return
                    if (now - tracker["unblocked_since"]) + 1e-6 < check_interval:
                        schedule(check_interval - (now - tracker["unblocked_since"]))
                        return
                lock_held = is_host_session_lock_held(umo)
                detail = "suspected_session_lock_wait" if lock_held else "no_active_prior_turn"
                fail_stalled(reason_detail=detail, lock_held=lock_held)
                return

            tracker["seen_prior_turn"] = True
            tracker["unblocked_since"] = None
            info = inspect_active_host_turn(prior_turn, prior_runner)
            turn_key = info["turn_id"]
            sig = info["progress_signature"]

            if tracker["turn_key"] != turn_key:
                tracker["turn_key"] = turn_key
                tracker["last_sig"] = sig
                tracker["last_progress_mono"] = watch_started if tracker["logged_waiting_key"] is None else now
                tracker["progress_observed"] = False
                tracker["stop_stage"] = 0
                tracker["stop_requested_at"] = None
            elif sig != tracker["last_sig"]:
                tracker["last_sig"] = sig
                tracker["last_progress_mono"] = now
                tracker["progress_observed"] = True

            observed_idle = max(0.0, now - tracker["last_progress_mono"])
            explicit_idle = info["idle_seconds"]
            elapsed = info["elapsed_seconds"]
            if explicit_idle is not None:
                effective_idle = (
                    min(explicit_idle, observed_idle)
                    if tracker["progress_observed"]
                    else explicit_idle
                )
            elif elapsed is not None:
                effective_idle = (
                    observed_idle
                    if tracker["progress_observed"]
                    else max(elapsed, observed_idle)
                )
            else:
                effective_idle = observed_idle

            elapsed_str = f"{elapsed:.1f}s" if elapsed is not None else "unknown"

            if effective_idle < stall_ceiling:
                if tracker["logged_waiting_key"] != turn_key:
                    tracker["logged_waiting_key"] = turn_key
                    logger.info(
                        "[CompanionV2] 私聊消息正在排队等待在途前置轮次完成，暂不判为交接卡死 "
                        "event_ref=%s prior_turn_id=%s prior_elapsed=%s prior_idle_s=%.1f waited_s=%.1f",
                        event_ref,
                        turn_key,
                        elapsed_str,
                        effective_idle,
                        now - watch_started,
                    )
                remaining_to_stall = max(0.01, stall_ceiling - effective_idle)
                next_delay = (
                    min(check_interval, remaining_to_stall)
                    if check_interval > 0
                    else remaining_to_stall
                )
                schedule(next_delay)
                return

            if tracker["stop_stage"] == 0:
                action = stop_active_host_turn(
                    prior_turn, prior_runner, force_cancel=False, pending_tasks=control_tasks,
                )
                if action is not None:
                    tracker["stop_stage"] = 2 if action.endswith(".cancel") else 1
                    tracker["stop_requested_at"] = now
                    logger.warning(
                        "[CompanionV2] 私聊前置轮次疑似硬卡死，尝试停止以解锁会话 "
                        "event_ref=%s prior_turn_id=%s prior_elapsed=%s prior_idle_s=%.1f "
                        "ceiling_s=%.1f action=%s",
                        event_ref,
                        turn_key,
                        elapsed_str,
                        effective_idle,
                        stall_ceiling,
                        action,
                    )
                    schedule(stop_grace_seconds)
                    return
                fail_stalled(reason_detail=f"prior_turn_unstoppable:{turn_key}", lock_held=True)
                return

            if tracker["stop_stage"] == 1:
                action = stop_active_host_turn(
                    prior_turn, prior_runner, force_cancel=True, pending_tasks=control_tasks,
                )
                if action is not None:
                    tracker["stop_stage"] = 2
                    tracker["stop_requested_at"] = now
                    logger.warning(
                        "[CompanionV2] 私聊卡死前置轮次优雅停止未解锁，升级强制取消 "
                        "event_ref=%s prior_turn_id=%s prior_elapsed=%s prior_idle_s=%.1f action=%s",
                        event_ref,
                        turn_key,
                        elapsed_str,
                        effective_idle,
                        action,
                    )
                    schedule(stop_grace_seconds)
                    return

            if (
                tracker["stop_requested_at"] is not None
                and (now - tracker["stop_requested_at"]) + 1e-6 < stop_grace_seconds
            ):
                schedule(stop_grace_seconds - (now - tracker["stop_requested_at"]))
                return
            fail_stalled(reason_detail=f"prior_turn_cancel_unreleased:{turn_key}", lock_held=True)

        def cleanup(_done_task) -> None:
            if active_handle[0] is not None:
                active_handle[0].cancel()
                active_handle[0] = None

        schedule(check_interval)
        owner.add_done_callback(cleanup)

    async def _guard_passthrough_core_reply(self, event, *, event_ref="", channel=""):
        """Protect degraded AstrBot passthrough turns when they will enter core LLM."""
        from .astrbot_host.protocol_floor_guard import install_unmanaged_protocol_floor
        install_unmanaged_protocol_floor(event)
        if (not getattr(event, "is_at_or_wake_command", False)
                or getattr(event, "call_llm", False)
                or getattr(event, "_has_send_oper", False)):
            return
        outcome = await self._enter_core_reply_followup_guard(event, event_ref=event_ref, channel=channel)
        if outcome.get("reason") in {"closed", "multitarget_batched", "recalled", *SUPERSEDED_GROUP_REASONS}:
            suppress_default_reply(event)

    @staticmethod
    def _event_platform_message_id(event, *, fallback=None):
        message_obj = getattr(event, "message_obj", None)
        raw = getattr(message_obj, "raw_message", None)
        raw_mid = raw.get("message_id") if isinstance(raw, Mapping) else getattr(raw, "message_id", None)
        for candidate in (getattr(message_obj, "message_id", None), raw_mid, fallback):
            if candidate is None or isinstance(candidate, bool):
                continue
            if isinstance(candidate, int):
                if candidate != 0:
                    return str(candidate)
            elif isinstance(candidate, str):
                stripped = candidate.strip()
                if stripped:
                    return stripped
        return None

    def _is_event_id_recalled_silenced(self, prepared, event_id) -> bool:
        if not event_id or not isinstance(prepared, Mapping):
            return False
        application = getattr(getattr(self.staging, "session", None), "application", None)
        recalls = getattr(getattr(application, "messages", None), "recalls", None)
        if recalls is None:
            return False
        context = prepared.get("context")
        scope = getattr(context, "scope", None)
        if scope is None:
            return False
        sender_id = (
            getattr(getattr(prepared.get("native_input"), "principal", None), "native_account_id", None)
            or getattr(getattr(getattr(context, "actor", None), "principal", None), "native_account_id", None)
            or (getattr(scope, "native_scope_id", None)
                if getattr(getattr(scope, "kind", None), "value", None) == "private" else None)
        )
        if not sender_id:
            return False
        try:
            if not recalls.recalled(scope, str(event_id), str(sender_id)):
                return False
        except Exception:
            return False
        silence = True
        reply_settings = getattr(application, "reply_settings", None)
        if reply_settings is not None:
            try:
                now_fn = getattr(self.staging, "now", None)
                observed_at = now_fn() if callable(now_fn) else application.tasks.now()
                silence = reply_settings.capture(context, observed_at)["settings"].get(
                    "recall_silence_enabled", True)
            except Exception:
                silence = True
        return bool(silence)

    def _is_prepared_recalled_silenced(self, event, prepared, *, entries=None) -> bool:
        if not isinstance(prepared, Mapping):
            return False
        candidate_ids = []
        if entries:
            for item in entries:
                entry_event = item[0] if isinstance(item, (tuple, list)) and item else None
                fallback = prepared.get("event_id") if entry_event is event else None
                eid = self._event_platform_message_id(entry_event, fallback=fallback)
                if eid and eid not in candidate_ids:
                    candidate_ids.append(eid)
        if not candidate_ids:
            eid = self._event_platform_message_id(
                event,
                fallback=(prepared.get("event_id")
                          or getattr(prepared.get("native_input"), "event_id", None)),
            )
            if eid:
                candidate_ids.append(eid)
        if not candidate_ids:
            return False
        return all(self._is_event_id_recalled_silenced(prepared, eid) for eid in candidate_ids)

    def _fold_private_follow_up(self, event, target, event_ref, text, *, allow_empty=False, attachments=()):
        """Join a post-debounce message (text, quote, or image) to the pending turn."""
        target_key = getattr(target, "target_id", None)
        if not isinstance(target_key, str) or not target_key:
            return False
        followups = self._private_reply_followups()
        active_window = followups.active_for(target_key)
        if active_window is None:
            return False
        owner_event = active_window.event
        is_stopped = getattr(owner_event, "is_stopped", None)
        owner_getter = getattr(owner_event, "get_extra", None)
        owner_state = owner_getter(CORE_REPLY_CONTEXT_EXTRA) if callable(owner_getter) else None
        if (callable(is_stopped) and is_stopped()) or is_soft_barge_in_aborted(owner_event) or is_steering_aborted(owner_event) or (
                isinstance(owner_state, dict) and (
                    owner_state.get("recall_aborted") or owner_state.get("silent_suppressed"))):
            self._finish_private_followup_event(owner_event, reason="owner_aborted")
            return False
        owner_prepared = owner_state.get("prepared") if isinstance(owner_state, dict) else None
        if self._is_prepared_recalled_silenced(
                owner_event, owner_prepared, entries=active_window.entries):
            self._finish_private_followup_event(owner_event, reason="owner_recalled")
            return False
        # An unresolved Reply id needs build_main_agent to fetch quoted content.
        # Before handoff we can merge it directly onto owner_event; after handoff
        # decline fold so pre-first-token soft barge-in merges and resolves cleanly.
        if (attachments and self._has_unresolved_reply_attachment(attachments)
                and isinstance(owner_state, dict) and owner_state.get("_core_handoff_complete")):
            return False
        guard = getattr(self, "_core_followup_guard", None)
        if guard is not None and guard.has_pending_media_barrier(
                event, owner_event=owner_event):
            return False
        active = followups.fold(
            target_key, event, text, allow_empty=allow_empty, attachments=attachments)
        if active is None:
            return False
        lifecycle = getattr(self, "_private_turn_lifecycle_tracker", None)
        if lifecycle is not None:
            lifecycle.update_entries(
                owner_event, entries=active.entries, attachments=active.attachments,
            )
        self._suppress_merged_private_event(
            event, target, event_ref, reason="private_reply_follow_up_merged")
        logger.info(
            "[CompanionV2] 私聊后续消息并入待发送回复 event_ref=%s owner_event_ref=%s "
            "target=%s attachments=%d message=%s",
            event_ref, active.event_ref, target_key, len(attachments), str(text)[:120])
        return True

    @staticmethod
    def _extract_entry_image_refs(entry_event) -> tuple[str, ...]:
        """Collect image URL/file/path references carried by one follow-up/debounce entry event."""
        if entry_event is None:
            return ()
        refs: list[str] = []

        def _push(val) -> None:
            if isinstance(val, str):
                cleaned = val.strip()
                if cleaned and cleaned not in refs:
                    refs.append(cleaned)

        getter = getattr(entry_event, "get_extra", None)
        if callable(getter):
            try:
                extra_urls = getter("image_urls")
                if isinstance(extra_urls, (list, tuple)):
                    for item in extra_urls:
                        _push(item)
            except Exception:
                pass
        message = getattr(getattr(entry_event, "message_obj", None), "message", None)
        if isinstance(message, (list, tuple)):
            for part in message:
                kind = getattr(getattr(part, "type", None), "value", getattr(part, "type", None))
                if kind == "Image" or type(part).__name__ == "Image":
                    for attr in ("url", "file", "path"):
                        val = getattr(part, attr, None)
                        if isinstance(val, str) and val.strip():
                            _push(val)
                            break
        return tuple(refs)

    @classmethod
    def _sync_followup_attachments_to_request(cls, request, surviving_items, *, recalled_items=()) -> bool:
        """Remove recalled-only image URLs and retain/inject surviving follow-up image attachments."""
        surviving_refs: list[str] = []
        for item in surviving_items:
            if not item:
                continue
            for ref in cls._extract_entry_image_refs(item[0]):
                if ref not in surviving_refs:
                    surviving_refs.append(ref)
        surviving_set = set(surviving_refs)
        recalled_only_refs: set[str] = set()
        for item in recalled_items:
            if not item:
                continue
            for ref in cls._extract_entry_image_refs(item[0]):
                if ref not in surviving_set:
                    recalled_only_refs.add(ref)

        existing = getattr(request, "image_urls", None)
        has_attr = hasattr(request, "image_urls")
        if existing is None and not surviving_refs and not recalled_only_refs:
            return False
        if isinstance(existing, list):
            image_urls = existing
        elif isinstance(existing, tuple):
            image_urls = list(existing)
            try:
                request.image_urls = image_urls
            except (AttributeError, TypeError):
                return bool(surviving_refs or existing)
        elif surviving_refs or has_attr:
            image_urls = []
            try:
                request.image_urls = image_urls
            except (AttributeError, TypeError):
                return bool(surviving_refs)
        else:
            return False

        if recalled_only_refs:
            image_urls[:] = [url for url in image_urls if str(url).strip() not in recalled_only_refs]
        for ref in surviving_refs:
            if ref not in image_urls:
                image_urls.append(ref)
        return bool(image_urls)

    @staticmethod
    def _is_existing_local_file(value: Any) -> bool:
        if not isinstance(value, str):
            return False
        cleaned = value.strip()
        if not cleaned or cleaned.startswith(("http://", "https://", "data:", "base64://")):
            return False
        try:
            return Path(cleaned).is_file()
        except OSError:
            return False

    @classmethod
    def _extract_image_attachment_ref(cls, part) -> str:
        for attr in ("path", "file"):
            val = getattr(part, attr, None)
            if cls._is_existing_local_file(val):
                return val.strip()
        for attr in ("url", "file", "path"):
            val = getattr(part, attr, None)
            if isinstance(val, str) and val.strip():
                return val.strip()
        return ""

    @staticmethod
    def _is_private_voice_message(event) -> bool:
        message_obj = getattr(event, "message_obj", None)
        kind = getattr(getattr(message_obj, "type", None), "value",
                       getattr(message_obj, "type", None))
        if kind != "FriendMessage":
            return False
        parts = getattr(message_obj, "message", None)
        if not isinstance(parts, (list, tuple)) or not parts:
            return False
        has_record = False
        for part in parts:
            pk = component_kind(part)
            if pk == "Record":
                has_record = True
            elif pk in ("Video", "File"):
                return False
        return has_record

    @classmethod
    def _append_followup_image_to_event(cls, event, attachment) -> bool:
        """Mirror a post-handoff follow-up Image onto ``event.message_obj.message``."""
        message_obj = getattr(event, "message_obj", None)
        parts = getattr(message_obj, "message", None)
        if not isinstance(parts, list):
            return False
        from companion_v2.conversation.media.models import MAX_INPUT_IMAGES
        existing_images = [part for part in parts if component_kind(part) == "Image"]
        if len(existing_images) >= MAX_INPUT_IMAGES:
            return False
        target_ref = cls._extract_image_attachment_ref(attachment)
        for existing in existing_images:
            if existing is attachment:
                return False
            if target_ref and cls._extract_image_attachment_ref(existing) == target_ref:
                return False
        parts.append(attachment)
        return True

    @classmethod
    def _append_followup_reply_to_event(cls, event, reply) -> bool:
        """Mirror a post-handoff follow-up Reply onto ``event.message_obj.message``."""
        message_obj = getattr(event, "message_obj", None)
        parts = getattr(message_obj, "message", None)
        if not isinstance(parts, list):
            return False
        reply_id = str(getattr(reply, "id", "") or "").strip()
        for existing in parts:
            if existing is reply:
                return False
            if (
                component_kind(existing) == "Reply"
                and reply_id
                and str(getattr(existing, "id", "") or "").strip() == reply_id
            ):
                return False
        parts.append(reply)
        return True

    @classmethod
    async def _localize_event_followup_images(cls, event, request) -> int:
        """Ensure post-handoff folded remote/quoted images are localized on disk for VLM/edit/memory."""
        state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA) if callable(getattr(event, "get_extra", None)) else None
        pending_parts = state.pop("_followup_images_to_localize", None) if isinstance(state, dict) else None
        pending_replies = state.pop("_followup_replies_to_repair", None) if isinstance(state, dict) else None
        if not pending_parts and not pending_replies:
            return 0
        localized_count = 0
        image_urls = getattr(request, "image_urls", None)
        for part in (pending_parts or ()):
            if cls._is_existing_local_file(getattr(part, "path", None)) or cls._is_existing_local_file(getattr(part, "file", None)):
                continue
            old_refs = {
                str(getattr(part, attr, "") or "").strip()
                for attr in ("url", "file", "path")
                if str(getattr(part, attr, "") or "").strip()
            }
            converter = getattr(part, "convert_to_file_path", None)
            if not callable(converter):
                continue
            try:
                local_path = str((await converter()) or "").strip()
            except Exception as error:
                logger.debug("[CompanionV2] 追发图片本地化跳过 error_type=%s", type(error).__name__)
                continue
            if not local_path:
                continue
            try:
                if hasattr(part, "path"):
                    part.path = local_path
            except Exception:
                pass
            try:
                if hasattr(part, "file"):
                    part.file = local_path
            except Exception:
                pass
            if isinstance(image_urls, list):
                replaced = False
                for idx, existing in enumerate(image_urls):
                    if str(existing).strip() in old_refs:
                        image_urls[idx] = local_path
                        replaced = True
                        break
                if not replaced and local_path not in image_urls:
                    image_urls.append(local_path)
            localized_count += 1
        if pending_replies and isinstance(state, dict):
            prepared = state.get("prepared")
            application = state.get("application")
            if application is not None and isinstance(prepared, Mapping):
                try:
                    from .astrbot_host.core_reply_media import repair_quoted_images_for_core_llm
                    await repair_quoted_images_for_core_llm(
                        event,
                        prepared,
                        application=application,
                        native_context=state.get("astrbot_context"),
                        target_replies=pending_replies,
                    )
                except Exception as error:
                    logger.debug("[CompanionV2] 追发引用图补齐跳过 error_type=%s", type(error).__name__)
            for reply_part in pending_replies:
                for item in (getattr(reply_part, "chain", None) or ()):
                    if component_kind(item) != "Image":
                        continue
                    local_ref = ""
                    for attr in ("path", "file", "url"):
                        val = getattr(item, attr, None)
                        if cls._is_existing_local_file(val):
                            local_ref = str(val).strip()
                            break
                    if not local_ref:
                        continue
                    if not isinstance(image_urls, list):
                        try:
                            image_urls = list(image_urls) if image_urls else []
                            request.image_urls = image_urls
                        except Exception:
                            image_urls = None
                    if isinstance(image_urls, list) and local_ref not in image_urls:
                        image_urls.append(local_ref)
                        localized_count += 1
        return localized_count

    def _drain_pre_handoff_private_followups(self, event, prepared, debounced_entries):
        """Merge entries/attachments folded during prepare_core_reply before build_main_agent."""
        followups = self._private_reply_followups()
        drain = getattr(followups, "drain_for_request", None)
        if not callable(drain):
            return debounced_entries
        drained = drain(event, close_window=False)
        if drained is None:
            return debounced_entries
        pending_entries, all_entries, pending_attachments, all_attachments = drained
        if not pending_entries and not pending_attachments:
            return debounced_entries
        merged_text = "\n".join(str(item[1]).strip() for item in all_entries if str(item[1]).strip())
        existing_forwards = get_parsed_forwards(event)
        merged_forwards = merge_followup_forwards(
            event, pending_entries, policy=resolve_forward_intake_policy(self.staging),
        )
        apply_debounced_private_merge(
            event,
            merged_text,
            has_forwards=merged_forwards is not None,
            attachments=all_attachments,
            source_events=tuple(item[0] for item in all_entries if item),
        )
        if isinstance(prepared, dict):
            if merged_forwards is not None:
                adaptation_enabled = prepared.get("forward_adaptation_enabled", True) is not False
                prepared["text"] = combine_text_and_forward_summary(
                    merged_text, merged_forwards, adaptation_enabled=adaptation_enabled,
                )
            elif merged_text:
                prepared["text"] = merged_text
            prepared["debounced_inputs"] = merged_input_sequence(all_entries)
            prepared["debounced_message_count"] = len(all_entries)
            merged_ids = tuple(
                eid for item in all_entries
                if (eid := self._event_platform_message_id(
                    item[0], fallback=(prepared.get("event_id") if item[0] is event else None)
                ))
            )
            if len(merged_ids) > 1:
                prepared["merged_event_ids"] = merged_ids
                register_active_core_reply(event, prepared)
        lifecycle = getattr(self, "_private_turn_lifecycle_tracker", None)
        if lifecycle is not None:
            lifecycle.update_entries(event, entries=all_entries, attachments=all_attachments)
        logger.info(
            "[CompanionV2] 交接前合并准备期私聊追发 event_ref=%s entries=%d attachments=%d",
            (prepared or {}).get("event_ref") if isinstance(prepared, dict) else None,
            len(pending_entries), len(pending_attachments),
        )
        return all_entries

    def _call_apply_private_follow_ups(self, event, request, *, close_window: bool = True):
        """Invoke ``_apply_private_follow_ups_to_request`` while remaining compatible with 2-arg stubs."""
        fn = self._apply_private_follow_ups_to_request
        try:
            return fn(event, request, close_window=close_window)
        except TypeError as error:
            if "close_window" not in str(error) and "unexpected keyword" not in str(error):
                raise
            return fn(event, request)

    def _apply_private_follow_ups_to_request(self, event, request, *, close_window: bool = True):
        """Append messages and attachments that arrived before provider dispatch."""
        prepared_state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        followups = self._private_reply_followups()
        drain = getattr(followups, "drain_for_request", None)
        if callable(drain):
            resolved = drain(event, close_window=close_window)
            if resolved is None:
                return
            pending, entries, pending_attachments, _all_attachments = resolved
        else:
            legacy = followups.for_request(event)
            if legacy is None:
                return
            pending, entries = legacy
            pending_attachments = ()
        already_applied = isinstance(prepared_state, dict) and bool(prepared_state.get("_followups_applied"))
        prepared = prepared_state.get("prepared") if isinstance(prepared_state, dict) else None
        recalled_entries = []
        surviving_entries = []
        for item in entries:
            entry_event = item[0]
            fallback = (
                prepared.get("event_id")
                if entry_event is event and isinstance(prepared, Mapping)
                else None
            )
            entry_id = self._event_platform_message_id(entry_event, fallback=fallback)
            if entry_id and self._is_event_id_recalled_silenced(prepared, entry_id):
                recalled_entries.append((item, entry_id))
            else:
                surviving_entries.append((item, entry_id))
        recalled_ids = tuple(eid for _, eid in recalled_entries if eid)
        prev_recalled_ids = (
            tuple(prepared.get("recalled_event_ids") or ())
            if isinstance(prepared, Mapping)
            else ()
        )
        recall_changed = bool(recalled_entries) and (
            not already_applied or recalled_ids != prev_recalled_ids
        )
        if already_applied and not pending and not pending_attachments and not recall_changed:
            return
        if isinstance(prepared_state, dict):
            prepared_state["_followups_applied"] = True
        if recalled_entries:
            owner_recalled = any(item[0] is event for item, _ in recalled_entries)
            setter = getattr(event, "set_extra", None)
            recalled_items = tuple(item for item, _ in recalled_entries)
            if not surviving_entries:
                if callable(setter):
                    setter(PARSED_FORWARDS_EXTRA, None)
                self._sync_followup_attachments_to_request(request, (), recalled_items=recalled_items)
                if isinstance(prepared, dict):
                    prepared["surviving_event_ids"] = ()
                    prepared["recalled_event_ids"] = recalled_ids
                return
            surviving_items = tuple(item for item, _ in surviving_entries)
            surviving_ids = tuple(eid for _, eid in surviving_entries if eid)
            if owner_recalled and callable(setter):
                setter(PARSED_FORWARDS_EXTRA, None)
            forward_policy = resolve_forward_intake_policy(self.staging)
            recalled_id_set = {str(eid).strip() for eid in recalled_ids if str(eid).strip()}
            recalled_card_keys: set[tuple[str, str]] = set()
            for recalled_item, _ in recalled_entries:
                rec_parsed = get_parsed_forwards(recalled_item[0]) if recalled_item else None
                if isinstance(rec_parsed, Mapping):
                    for card in rec_parsed.get("cards") or ():
                        if isinstance(card, Mapping):
                            cmid = str(card.get("message_id") or "").strip()
                            cfid = str(card.get("forward_id") or "").strip()
                            if cmid or cfid:
                                recalled_card_keys.add((cmid, cfid))
            surviving_payloads: list[dict[str, Any]] = []
            for item in surviving_items:
                if not item:
                    continue
                parsed = get_parsed_forwards(item[0])
                if not isinstance(parsed, Mapping):
                    continue
                kept_cards = []
                for card in parsed.get("cards") or ():
                    if not isinstance(card, Mapping):
                        continue
                    cmid = str(card.get("message_id") or "").strip()
                    cfid = str(card.get("forward_id") or "").strip()
                    if (cmid and cmid in recalled_id_set) or (
                        (cmid or cfid) and (cmid, cfid) in recalled_card_keys
                    ):
                        continue
                    kept_cards.append(card)
                if kept_cards:
                    surviving_payloads.append({**parsed, "cards": kept_cards})
            merged_forwards = (
                merge_parsed_forward_payloads(surviving_payloads, policy=forward_policy)
                if surviving_payloads else None
            )
            if merged_forwards is not None:
                set_parsed_forwards(event, merged_forwards)
                claim_core_reply_forward_injection(event)
            elif callable(setter):
                setter(PARSED_FORWARDS_EXTRA, None)
            has_surviving_images = self._sync_followup_attachments_to_request(
                request, surviving_items, recalled_items=recalled_items,
            )
            surviving_text = "\n".join(
                str(item[1]).strip() for item in surviving_items if str(item[1]).strip())
            request.prompt = surviving_text or (
                " " if (merged_forwards is not None or has_surviving_images) else ""
            )
            if hasattr(request, "retrieval_query"):
                request.retrieval_query = surviving_text
            if isinstance(prepared, dict):
                if merged_forwards is not None:
                    adaptation_enabled = prepared.get("forward_adaptation_enabled", True) is not False
                    prepared["text"] = combine_text_and_forward_summary(
                        surviving_text, merged_forwards, adaptation_enabled=adaptation_enabled)
                else:
                    prepared["text"] = surviving_text
                prepared["debounced_inputs"] = merged_input_sequence(surviving_items)
                prepared["debounced_message_count"] = len(surviving_items)
                prepared["surviving_event_ids"] = surviving_ids
                prepared["recalled_event_ids"] = tuple(eid for _, eid in recalled_entries if eid)
                register_active_core_reply(event, prepared)
            logger.info(
                "[CompanionV2] 首轮模型请求前已剔除撤回消息，保留有效后续输入 "
                "event_ref=%s recalled=%d surviving=%d images=%s message=%s",
                (prepared or {}).get("event_ref") if isinstance(prepared, dict) else None,
                len(recalled_entries), len(surviving_items),
                has_surviving_images,
                (surviving_text or "[图片/合并转发]")[:120])
            return
        if isinstance(prepared, dict) and len(surviving_entries) > 1:
            merged_ids = tuple(eid for _, eid in surviving_entries if eid)
            if merged_ids:
                prepared["merged_event_ids"] = merged_ids
                if pending:
                    register_active_core_reply(event, prepared)
        if not pending and not pending_attachments:
            return
        existing_forwards = get_parsed_forwards(event)
        merged_forwards = merge_followup_forwards(
            event, pending, policy=resolve_forward_intake_policy(self.staging))
        forwards_updated = (merged_forwards is not None and merged_forwards is not existing_forwards)
        if forwards_updated:
            claim_core_reply_forward_injection(event)
        pending_images_added = self._sync_followup_attachments_to_request(request, pending)
        reply_snippets: list[str] = []
        image_added = 0
        new_followup_images: list[Any] = []
        new_followup_replies: list[Any] = []
        for item in pending:
            entry_ev = item[0] if item else None
            if entry_ev is None or entry_ev is event:
                continue
            entry_parts = getattr(getattr(entry_ev, "message_obj", None), "message", None)
            if isinstance(entry_parts, (list, tuple)):
                for part in entry_parts:
                    pk = component_kind(part)
                    if pk == "Image":
                        if self._append_followup_image_to_event(event, part):
                            new_followup_images.append(part)
                    elif pk == "Reply":
                        if self._append_followup_reply_to_event(event, part):
                            new_followup_replies.append(part)
        for attachment in pending_attachments:
            kind = component_kind(attachment)
            if kind == "Reply":
                if self._append_followup_reply_to_event(event, attachment):
                    new_followup_replies.append(attachment)
                snippet = _extract_reply_snippet(attachment)
                if snippet:
                    reply_snippets.append(snippet)
            elif kind == "Image":
                if self._append_followup_image_to_event(event, attachment):
                    new_followup_images.append(attachment)
                ref = self._extract_image_attachment_ref(attachment)
                if ref:
                    image_urls = getattr(request, "image_urls", None)
                    if not isinstance(image_urls, list):
                        try:
                            image_urls = list(image_urls) if image_urls else []
                            request.image_urls = image_urls
                        except Exception:
                            image_urls = None
                    if isinstance(image_urls, list) and ref not in image_urls:
                        image_urls.append(ref)
                        image_added += 1
        if pending and (image_added or pending_images_added or new_followup_images):
            sync_raw_message_images(event, tuple(item[0] for item in pending if item))
        if new_followup_images and isinstance(prepared_state, dict):
            queue = prepared_state.setdefault("_followup_images_to_localize", [])
            if isinstance(queue, list):
                for part in new_followup_images:
                    if part not in queue:
                        queue.append(part)
        if new_followup_replies and isinstance(prepared_state, dict):
            reply_queue = prepared_state.setdefault("_followup_replies_to_repair", [])
            if isinstance(reply_queue, list):
                for part in new_followup_replies:
                    if part not in reply_queue:
                        reply_queue.append(part)
        extra_pieces = [*reply_snippets, *(str(item[1]).strip() for item in pending if str(item[1]).strip())]
        extra_text = "\n".join(piece for piece in extra_pieces if piece)
        if not extra_text and not forwards_updated and not image_added and not pending_images_added:
            return
        if extra_text:
            prompt = getattr(request, "prompt", None)
            if isinstance(prompt, str) and prompt.strip():
                request.prompt = prompt.rstrip() + "\n" + extra_text
            else:
                request.prompt = extra_text
            if hasattr(request, "retrieval_query"):
                current_query = getattr(request, "retrieval_query", None)
                if isinstance(current_query, str) and current_query.strip():
                    request.retrieval_query = current_query.rstrip() + "\n" + extra_text
                else:
                    request.retrieval_query = request.prompt
        if isinstance(prepared, dict):
            base = str(prepared.get("text") or "").rstrip()
            if forwards_updated:
                old_summary = format_forwards_for_observation(existing_forwards)
                if old_summary and base.endswith(old_summary):
                    base = base[: -len(old_summary)].rstrip()
                elif old_summary and base == old_summary:
                    base = ""
                if extra_text:
                    base = (base + "\n" + extra_text).strip() if base else extra_text
                adaptation_enabled = prepared.get("forward_adaptation_enabled", True) is not False
                prepared["text"] = combine_text_and_forward_summary(
                    base, merged_forwards, adaptation_enabled=adaptation_enabled)
            elif extra_text:
                prepared["text"] = (base + "\n" + extra_text).strip() if base else extra_text
            prepared["debounced_inputs"] = merged_input_sequence(entries)
            prepared["debounced_message_count"] = len(entries)
        logger.info(
            "[CompanionV2] 首轮模型请求前合并私聊后续消息 event_ref=%s count=%d images=%d message=%s",
            (prepared or {}).get("event_ref") if isinstance(prepared, dict) else None,
            len(pending), image_added, (extra_text or "[图片/合并转发]")[:120])

    def _suppress_merged_private_event(self, event, target, event_ref, *, reason="private_debounce_merged"):
        suppress_default_reply(event)
        self._record_no_reply(event, reason, origin_key=getattr(target, "key", None),
                              channel="private", event_ref=event_ref, stage="intake",
                              turn=event_ref, expected=False)

    def _suppress_debounced_private_event(self, event, target, event_ref, manager, reservation,
                                          *, reason="private_debounce_merged"):
        if manager.superseded_by_same_event(reservation, event):
            return False
        self._suppress_merged_private_event(event, target, event_ref, reason=reason)
        return True

    @staticmethod
    def _core_reply_plan_with_text(plan, text):
        captured = getattr(plan, "captured", None)
        if captured is None:
            return plan
        try:
            updated = replace_dataclass(captured, text=text)
        except (TypeError, ValueError):
            try:
                captured.text = text
            except (AttributeError, TypeError):
                return plan
            return plan
        try:
            return replace_dataclass(plan, captured=updated)
        except (TypeError, ValueError):
            try:
                plan.captured = updated
            except (AttributeError, TypeError):
                return plan
            return plan

    def _origin_key_for_event(self, event):
        target_for_event = getattr(self.staging, "target_for_event", None)
        target = target_for_event(event) if callable(target_for_event) else None
        if target is None:
            session = getattr(self.staging, "session", None)
            target = getattr(getattr(session, "profile", None), "target", None)
        key = getattr(target, "key", None)
        return key if isinstance(key, str) and key else None

    def _claims_target(self, event) -> bool:
        """Whether this exact event resolves to one of the configured targets.

        A target that resolves but is not being accepted is still the plugin's
        own message; the difference matters because only the plugin's own
        inbounds may ever produce a reply outcome at all.
        """
        target_for_event = getattr(self.staging, "target_for_event", None)
        try:
            return bool(callable(target_for_event) and target_for_event(event) is not None)
        except Exception:
            return False

    def staging_enabled(self) -> bool:
        """Whether this installation ever asked the shared host to answer.

        With the host switched off, or its settings unreadable, nothing was ever
        promised to anybody: that is a configuration state, not a missed reply.
        """
        settings = getattr(self.staging, "settings", None)
        return bool(getattr(settings, "enabled", False))

    def _admission_reason(self) -> str:
        """Why the shared host could not take a message it owns."""
        session = getattr(self.staging, "session", None)
        app_state = getattr(getattr(session, "application", None), "state", None)
        return ("staging_terminated" if getattr(self.staging, "_terminated", False) else
                "staging_not_accepting" if not getattr(self.staging, "_accepting", False) else
                "staging_session_unavailable" if session is None else
                "staging_application_not_running" if app_state != "running" else
                "staging_target_not_claimed")

    def _platform_loaded_signal(self) -> asyncio.Event:
        signal = getattr(self, "_platform_loaded_event", None)
        if signal is None:
            signal = asyncio.Event()
            self._platform_loaded_event = signal
        return signal

    def _platform_loaded_lock(self) -> asyncio.Lock:
        lock = getattr(self, "_platform_loaded_hook_lock", None)
        if lock is None:
            lock = asyncio.Lock()
            self._platform_loaded_hook_lock = lock
        return lock

    async def initialize(self) -> None:
        from .astrbot_host.astrbot_compat import ensure_dashboard_registration

        ensure_dashboard_registration(self)
        extension_api = getattr(self, "extension_api", None)
        if extension_api is not None:
            try:
                extension_api.extension_bus.bind_loop(asyncio.get_running_loop())
            except Exception:
                pass
            notify_ready = getattr(extension_api, "notify_cep_ready", None)
            if callable(notify_ready):
                try:
                    await notify_ready()
                except Exception:
                    logger.warning("[CompanionV2] CEP v2 就绪通知派发失败", exc_info=True)
        self._private_debounce_manager()
        dsh_options = self.config.get("dsh_tasks", {})
        if isinstance(dsh_options, dict) and dsh_options.get("enabled") is True and self._dsh_tasks is None:
            from .astrbot_host.dsh.service import DshTasks
            self._dsh_tasks = DshTasks(self).start()
        if self._session_settings_warm_task is None or self._session_settings_warm_task.done():
            self._session_settings_warm_task = asyncio.create_task(
                warm_session_settings(), name="companion-v2-session-settings-warmup")
        # Start both drivers before host startup; each checks its own readiness.
        if getattr(self, "_automatic_backup", None) is None:
            from .astrbot_host.automatic_backup import AutomaticBackup
            self._automatic_backup = AutomaticBackup(self.staging).start()
        if self._qzone_life_publisher is None:
            from .astrbot_host.qzone_life_publish import QzoneLifePublisher
            self._qzone_life_publisher = QzoneLifePublisher(self.staging).start()
        watch = getattr(self, "config", {}).get("qzone_credential_watch", {})
        if isinstance(watch, dict) and watch.get("enabled") is True and getattr(self, "_qzone_credential_watch", None) is None:
            from .astrbot_host.qzone_credential_watch import QzoneCredentialWatch

            self._qzone_credential_watch = QzoneCredentialWatch(
                self.staging, notify_admin=watch.get("notify_admin", True) is True,
            ).start()
        if self.staging.settings is None or not self.staging.settings.enabled:
            logger.info("[CompanionV2] 共享宿主已加载，等待账号与人格配置")
            return
        should_wait = getattr(self.staging, "should_wait_for_initial_platform", None)
        if callable(should_wait) and should_wait():
            logger.info("[CompanionV2] 等待平台适配器加载完成后再装配共享宿主")
            self._schedule_host_start(wait_for_platform_seconds=self.PLATFORM_STARTUP_COALESCE_SECONDS)
            return
        if not await self._try_start_host_safely():
            self._schedule_host_start(initial_retry_delay=0.5)

    def _startup_should_stop(self) -> bool:
        return bool(self.staging._terminated or getattr(self.staging, "_stopped_by_user", False))

    async def _try_start_host_safely(self) -> bool:
        try:
            return await self._try_start_host()
        except asyncio.CancelledError:
            raise
        except Exception as error:
            if self._startup_should_stop():
                return True
            code = getattr(error, "code", None)
            if not isinstance(code, str) or not code.strip():
                if isinstance(error, (ImportError, SyntaxError)):
                    code = "host_module_unavailable"
                    retry = False
                else:
                    code = "startup_failed"
                    retry = True
            else:
                retry = self._retry_startup_failure(code)
            self._note_startup_failure("recover", code, type(error).__name__, retrying=retry)
            return not retry

    async def _try_start_host(self) -> bool:
        if getattr(self.staging, "_stopped_by_user", False):
            return True
        try:
            readiness = self.staging.startup_readiness()
        except Exception as error:
            code = getattr(error, "code", None) or "startup_readiness_failed"
            if code == "host_terminated":
                return True
            retry = self._retry_startup_failure(code)
            self._note_startup_failure("readiness", code, type(error).__name__, str(error), retrying=retry)
            return not retry
        if readiness in ("host_platform_unavailable", "host_account_unavailable"):
            return False
        if readiness is not None:
            retry = self._retry_startup_failure(readiness)
            self._note_startup_failure("readiness", readiness, retrying=retry)
            return not retry

        initialized_profile = False
        if self.staging.session is None:
            loaded = await self.staging.load_existing()
            if loaded.failure is not None:
                if loaded.failure.code == "host_terminated":
                    return True
                retry = self._retry_startup_failure(loaded.failure.code)
                self._note_startup_failure("load_existing", loaded.failure.code,
                                           detail=loaded.failure.reason, retrying=retry)
                return not retry
            if not loaded.unwrap()["loaded"]:
                # Account/persona mappings are sufficient to create the shared
                # installation. The old core-window binding was only a first-run bootstrap.
                initialized = await self.staging.initialize_profile(automatic=True)
                if initialized.failure is not None:
                    if initialized.failure.code == "host_terminated":
                        return True
                    retry = self._retry_startup_failure(initialized.failure.code)
                    self._note_startup_failure("initialize", initialized.failure.code,
                                               detail=initialized.failure.reason, retrying=retry)
                    return not retry
                initialized_profile = True

        if getattr(self.staging, "_stopped_by_user", False):
            return True
        started = await self.staging.start(automatic=True)
        if started.failure is not None:
            if started.failure.code in ("host_terminated", "host_manually_stopped"):
                return True
            retry = self._retry_startup_failure(started.failure.code)
            self._note_startup_failure("start", started.failure.code,
                                       detail=started.failure.reason, retrying=retry)
            return not retry
        self._startup_failure_key = None
        self._ensure_event_loop_watchdog()
        data_root = getattr(self.staging, "data_root", None)
        if data_root is not None:
            from companion_v2.decision import LayaSettingsStore
            from .astrbot_host.laya_client import start_laya_warmup

            start_laya_warmup(LayaSettingsStore(data_root))
        logger.info("[CompanionV2] staging profile %s并开始接收入站消息",
                    "已自动初始化" if initialized_profile else "已加载")
        return True

    @staticmethod
    def _retry_startup_failure(code: str) -> bool:
        return (isinstance(code, str)
                and (code in RETRYABLE_HOST_STARTUP_CODES
                     or code.startswith("host_native_lookup_timeout")))

    def _startup_monotonic_now(self) -> float:
        return time.monotonic()

    def _startup_elapsed_seconds(self, now: float | None = None) -> float:
        current = self._startup_monotonic_now() if now is None else float(now)
        constructed = getattr(self, "_constructed_at", None)
        if not isinstance(constructed, (int, float)):
            self._constructed_at = current
            return 0.0
        return max(0.0, current - float(constructed))

    def _is_cold_boot_grace_retry(self, stage: str, code: str, *, retrying: bool, now: float) -> bool:
        if not retrying or stage != "load_existing":
            return False
        if not self._retry_startup_failure(code):
            return False
        grace = float(getattr(self, "STARTUP_COLD_BOOT_GRACE_SECONDS", 15.0))
        return grace > 0.0 and self._startup_elapsed_seconds(now) < grace

    def _note_startup_failure(self, stage: str, code: str, error_type: str | None = None,
                              detail: str | None = None, *, retrying: bool = False) -> None:
        now = self._startup_monotonic_now()
        grace_info = self._is_cold_boot_grace_retry(stage, code, retrying=retrying, now=now)
        severity = "info" if grace_info else "warning"
        key = (stage, code, error_type, severity)
        previous_key = getattr(self, "_startup_failure_key", None)
        previous_at = getattr(self, "_startup_failure_at", 0.0)
        if previous_key == key and now - previous_at < 60.0:
            return
        self._startup_failure_key = key
        self._startup_failure_at = now
        if grace_info:
            if code in ("host_provider_unavailable", "host_provider_required"):
                logger.info(
                    "[CompanionV2] 等待宿主模型提供方就绪后自动载入… stage=%s code=%s detail=%s",
                    stage, code, detail or "unavailable",
                )
            else:
                logger.info(
                    "[CompanionV2] 等待宿主就绪后自动载入… stage=%s code=%s detail=%s",
                    stage, code, detail or "unavailable",
                )
            return
        suffix = "，将自动重试" if retrying else "，请修正配置或重新加载插件"
        if code == "host_provider_required":
            logger.warning(
                "[CompanionV2] 共享启动模型（model.provider_id）留空且 AstrBot 当前暂无可用的文本 Provider%s "
                "stage=%s code=%s detail=%s（请确认 AstrBot 已启用文本模型，或在插件配置中指定共享启动模型）",
                suffix, stage, code, detail or "unavailable")
        elif stage == "load_existing":
            logger.warning("[CompanionV2] 已固定 profile 加载失败%s code=%s detail=%s",
                           suffix, code, detail or "unavailable")
        elif stage == "initialize":
            logger.warning("[CompanionV2] staging profile 自动初始化失败%s code=%s detail=%s",
                           suffix, code, detail or "unavailable")
        elif stage == "start":
            logger.warning("[CompanionV2] staging profile 自动启动失败%s code=%s detail=%s",
                           suffix, code, detail or "unavailable")
        elif stage == "recover":
            logger.warning("[CompanionV2] 启动恢复失败%s code=%s error_type=%s",
                           suffix, code, error_type or "unknown")
        else:
            logger.warning("[CompanionV2] 保存的运行档暂不能启动%s code=%s error_type=%s detail=%s",
                           suffix, code, error_type or "unknown", detail or "unavailable")

    def _schedule_host_start(self, *, wait_for_platform_seconds: float = 0.0,
                             initial_retry_delay: float = 0.0) -> None:
        if self.staging._terminated or getattr(self.staging, "_stopped_by_user", False):
            return
        session = self.staging.session
        if (self.staging._accepting and session is not None
                and session.application.state == "running"):
            try:
                bridges_current = self.staging.native_bridges_current()
            except Exception as error:
                logger.warning("[CompanionV2] 平台桥接状态检查失败 error_type=%s", type(error).__name__)
                bridges_current = False
            if bridges_current:
                return
            self.staging._accepting = False
        task = getattr(self, "_host_start_task", None)
        if task is None or task.done():
            self._host_start_task = asyncio.create_task(
                self._wait_for_host_start(
                    wait_for_platform_seconds=wait_for_platform_seconds,
                    initial_retry_delay=initial_retry_delay,
                ),
                name="companion:host-startup")

    async def _wait_for_host_start(self, *, wait_for_platform_seconds: float = 0.0,
                                   initial_retry_delay: float = 0.0) -> None:
        loop = asyncio.get_running_loop()
        if (wait_for_platform_seconds > 0
                and not self.staging._terminated
                and not getattr(self.staging, "_stopped_by_user", False)):
            should_wait = getattr(self.staging, "should_wait_for_initial_platform", None)
            all_loaded = getattr(self.staging, "all_configured_platforms_loaded", None)
            if callable(should_wait) and should_wait():
                signal = self._platform_loaded_signal()
                signal.clear()
                try:
                    await asyncio.wait_for(signal.wait(), timeout=wait_for_platform_seconds)
                except asyncio.TimeoutError:
                    pass
                batch_window = getattr(self, "PLATFORM_BATCH_COALESCE_SECONDS", 0.05)
                if (not self.staging._terminated
                        and not getattr(self.staging, "_stopped_by_user", False)
                        and batch_window > 0
                        and callable(all_loaded)
                        and not all_loaded()):
                    deadline = loop.time() + batch_window
                    while loop.time() < deadline and not all_loaded():
                        signal.clear()
                        remaining = deadline - loop.time()
                        if remaining <= 0:
                            break
                        try:
                            await asyncio.wait_for(signal.wait(), timeout=remaining)
                        except asyncio.TimeoutError:
                            break
        if initial_retry_delay > 0 and not self._startup_should_stop():
            await asyncio.sleep(initial_retry_delay)
        started_at = loop.time()
        delay = 0.5
        warned = False
        while not self._startup_should_stop():
            generation_before = getattr(self, "_platform_loaded_generation", 0)
            finished = await self._try_start_host_safely()
            if finished:
                if (getattr(self, "_platform_loaded_generation", 0) != generation_before
                        and not self.staging._terminated
                        and not getattr(self.staging, "_stopped_by_user", False)
                        and self.staging.session is not None):
                    recover = getattr(self.staging, "recover_accounts", None)
                    if callable(recover):
                        await recover()
                    checker = getattr(self.staging, "native_bridges_current", None)
                    if callable(checker) and not checker():
                        self.staging._accepting = False
                        continue
                return
            if self._startup_should_stop():
                return
            if not warned and loop.time() - started_at >= 30:
                logger.warning("[CompanionV2] 运行档尚未进入接收状态，恢复任务仍在运行并会自动重试")
                warned = True
            await asyncio.sleep(delay)
            delay = min(delay * 1.8, 30.0)

    @filter.on_platform_loaded()
    async def on_companion_platform_loaded(self) -> None:
        self._platform_loaded_generation = getattr(self, "_platform_loaded_generation", 0) + 1
        signal = getattr(self, "_platform_loaded_event", None)
        if signal is not None:
            signal.set()
        if self.staging.settings is None or not self.staging.settings.enabled:
            return
        if self.staging._terminated or getattr(self.staging, "_stopped_by_user", False):
            return
        task = getattr(self, "_host_start_task", None)
        if task is not None and not task.done():
            return
        async with self._platform_loaded_lock():
            task = getattr(self, "_host_start_task", None)
            if task is not None and not task.done():
                return
            await self.staging.recover_accounts()
            self._schedule_host_start()

    def _clear_recalled_private_held_image(self, event) -> int:
        manager = getattr(self, "_private_debounce", None)
        if not isinstance(manager, PrivateDebounce):
            return 0
        getter = getattr(event, "get_extra", None)
        record = getter("_companion_v2_authenticated_recall") if callable(getter) else None
        if record is None or getattr(getattr(record, "kind", None), "value", None) != "private":
            return 0
        target_key = None
        settings = getattr(self.staging, "settings", None)
        if settings is not None:
            resolver = getattr(settings, "private_target", None)
            if callable(resolver):
                try:
                    raw_target = resolver(record.platform, record.account_id, record.native_scope_id)
                    if raw_target is not None:
                        eff = getattr(settings, "effective_private_target", None)
                        target_obj = eff(raw_target) if callable(eff) else raw_target
                        target_key = getattr(target_obj, "target_id", None)
                except Exception:
                    target_key = None
        scope_key = (
            str(getattr(record, "platform", "") or "").strip(),
            str(getattr(record, "account_id", "") or "").strip(),
            str(getattr(record, "native_scope_id", "") or "").strip(),
        )
        removed = manager.remove_recalled_held_image(
            getattr(record, "message_id", None),
            target_key=target_key,
            scope_key=scope_key if all(scope_key) else None,
        )
        if removed > 0:
            logger.info(
                "[CompanionV2] 撤回已移除暂存图片 target=%s message_id=%s removed=%d",
                target_key or record.native_scope_id,
                getattr(record, "message_id", ""),
                removed,
            )
        return removed

    def _clear_session_outbound_images_for_reset(self, *, target=None, event=None) -> int:
        try:
            from .astrbot_host.core_reply_media import clear_session_bot_sent_images
            installation_id = getattr(getattr(self.staging, "runtime", None), "installation_id", None)
            return clear_session_bot_sent_images(
                target=target,
                event=event,
                installation_id=installation_id,
            )
        except Exception:
            return 0

    def _clear_private_held_images_for_target(self, target) -> int:
        manager = getattr(self, "_private_debounce", None)
        if not isinstance(manager, PrivateDebounce) or target is None:
            return 0
        if getattr(target, "group_id", None):
            return 0
        target_key = getattr(target, "target_id", None)
        if not isinstance(target_key, str) or not target_key:
            return 0
        removed = manager.clear_held_images(target_key)
        if removed > 0:
            logger.info("[CompanionV2] 会话重置已清空暂存图片 target=%s removed=%d", target_key, removed)
        return removed

    @filter.event_message_type(filter.EventMessageType.ALL, priority=240000)
    async def observe_companion_recall(self, event: AstrMessageEvent):
        if _is_host_wakeup_event(event):
            return
        result = await self.staging.receive_notice(event)
        if result is not None and result.failure is not None:
            logger.warning("[CompanionV2] 原生通知未受理: %s", result.failure.code)
        elif result is not None and result.failure is None:
            self._clear_recalled_private_held_image(event)
            self._evict_recalled_group_bare_image(event)

    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE, priority=235000)
    async def observe_companion_group_early(self, event: AstrMessageEvent):
        """Prepare the authenticated group persona before reply admission.

        V1 captured group observations at a higher priority than its reply
        handlers.  Keep that ordering in V2 so a transient reply admission
        failure cannot prevent the group route from being established for the
        same event; this hook never sends or invokes a model.
        """
        if _is_host_wakeup_event(event) or is_notice_event(event):
            return
        # Track monotonic per-group scroll distance for adaptive auto-quoting.
        try:
            import time
            from .astrbot_host.core_reply_outbound import (
                GROUP_INBOUND_MONOTONIC_EXTRA,
                GROUP_INBOUND_SEQ_EXTRA,
                _observe_inbound_group_stickers,
                group_scroll_distance_tracker,
            )
            scroll_key = str(getattr(event, "unified_msg_origin", "") or "").strip()
            if scroll_key:
                seq = group_scroll_distance_tracker().observe_message(scroll_key)
                setter = getattr(event, "set_extra", None)
                if callable(setter):
                    setter(GROUP_INBOUND_SEQ_EXTRA, seq)
                    setter(GROUP_INBOUND_MONOTONIC_EXTRA, time.monotonic())
                try:
                    _observe_inbound_group_stickers(event, None, scroll_key)
                except Exception:
                    pass
        except Exception:
            pass
        # AstrBot has already resolved command filters before invoking adapter
        # handlers.  Let another plugin's explicit group command continue down
        # the normal dispatch chain; observing it here would add work and make
        # the companion look like it owns a command it does not handle.
        if competing_command_handler(event, own_module=__name__) is not None:
            return
        try:
            from .astrbot_host.qq_emoji_react import record_recent_group_message
            record_recent_group_message(event)
        except Exception:
            pass
        result = await self.staging.observe_group_early(event)
        if result is not None and result.failure is None:
            from .astrbot_host.group_scope_resolver import get_frozen_group_decision
            early_decision = get_frozen_group_decision(event)
            if early_decision is None or (
                not early_decision.lightweight_presentation_only
                and early_decision.persist_in_group_directory
            ):
                try:
                    target = self.staging.target_for_event(event)
                    processor = getattr(self.staging, "process_relay_group_presence", None)
                    if callable(processor):
                        await processor(event, target, result.unwrap())
                except Exception:
                    logger.warning("[CompanionV2] 延迟跨群转述触发失败", exc_info=True)
        if result is not None and result.failure is not None:
            # Unconfigured routes and attachment-only messages are normal
            # fall-through cases.  Unexpected failures are useful for the
            # operator, but must not stop AstrBot's remaining handlers.
            if result.failure.code not in {"host_target_unavailable", "host_text_invalid", "host_group_media_unsupported",
                                           "host_not_claimed"}:
                logger.warning("[CompanionV2] 群消息早期预处理未受理: %s", result.failure.code)

    @filter.event_message_type(filter.EventMessageType.PRIVATE_MESSAGE, priority=235000)
    async def receive_companion_binding(self, event: AstrMessageEvent):
        """First-run binding, handled before the staging target can claim anything.

        Runs after the notice listener and before ordinary plugin handlers:
        binding has to be seen while nothing is pinned -- ``claims``
        refuses every message until a target exists, so a bind command read at the
        intake priority would never be reached. Only the literal command is taken;
        ordinary private messages fall through to normal handling untouched.

        The reply is logged, never sent. Binding happens before any session exists,
        and the delivery boundary does not permit private sends without one, so the
        operator reads the outcome on the「开始使用」page instead. That ordering is
        what keeps this role's first real message the draft they reviewed.
        """
        if _is_host_wakeup_event(event) or not self.staging.handles_binding(event):
            return
        event.stop_event()
        result = await self.staging.receive_binding(event)
        if result.get("handled"):
            # 绑定回复不发给用户（此时还没有运行会话），但至少让日志带上
            # 面板/日志里能直接照做的下一步，例如先发 companion_unbind。
            logger.info("[CompanionV2] 首次绑定: %s%s", result.get("reason") or "ok",
                        (" reply=" + str(result.get("reply"))) if result.get("reply") else "")
        else:
            logger.warning("[CompanionV2] 绑定命令未被受理")

    @filter.event_message_type(filter.EventMessageType.PRIVATE_MESSAGE, priority=234000)
    async def receive_companion_dsh_command(self, event: AstrMessageEvent):
        if _is_host_wakeup_event(event):
            return
        from .astrbot_host.dsh.commands import handle_command
        await handle_command(self, event)

    def _core_reply_owner_token(self):
        # The token captures the running shared host session as well as this
        # plugin instance. A reload that keeps the instance but rebuilds
        # ``staging.session`` swaps the delivery callbacks (application, lease
        # and connection watcher) without changing the instance, so an in-flight
        # reply must be able to notice that handover too.
        session = getattr(getattr(self, "staging", None), "session", None)
        cached = getattr(self, "_core_reply_owner", None)
        if cached is not None and cached[0] is session:
            return cached[1]
        token = object()
        self._core_reply_owner = (session, token)
        return token

    def _core_reply_delivery_callbacks(self, event, prepared, *, target):
        event_ref = prepared.get("event_ref")
        origin_key = prepared.get("origin_key")
        channel = prepared.get("channel")

        def current_session():
            return getattr(self.staging, "session", None)

        def assert_current_connection():
            session = current_session()
            if session is None:
                raise TaskError("host_not_running", "the shared host is not running")
            session.assert_connection_current(prepared)

        install_session = current_session()

        async def wait_current_connection_changed():
            # Only installed while a session exists, so the fallback is never
            # None here: prefer the session running now (a rebuilt session inside
            # the same instance must be watched too) and never return early --
            # returning would cancel a healthy turn.
            session = current_session() or install_session
            await session.wait_connection_changed(prepared)

        connection_callbacks = {}
        if prepared.get("connection_lease") is not None:
            # Without a running session there is nothing to watch yet. Leaving
            # ``wait_connection_changed`` as None keeps the guard from cancelling
            # this turn immediately or from waiting forever; ``_adopt_core_reply_delivery``
            # re-installs a real watcher as soon as a session takes over.
            connection_callbacks = {
                "assert_connection_current": assert_current_connection,
                "wait_connection_changed": (
                    wait_current_connection_changed if install_session is not None else None
                ),
            }

        async def authorize_core_send(current):
            return await self.staging.authorize_core_reply(event, target, current)

        def note_core_send_denied(current, error):
            reason = getattr(error, "code", type(error).__name__)
            self._finish_private_followup_event(event, reason=reason or "send_denied")
            if reason not in SILENT_SEND_DENIAL_CODES and not self._skip_group_observation_for_prepared(current, event):
                self._record_no_reply(event, "core_reply_send_denied", origin_key=origin_key,
                                      channel=channel, event_ref=event_ref, stage="delivery",
                                      turn=event_ref, code=reason)
            hint = CORE_REPLY_SEND_DENIAL_HINTS.get(
                reason, "发送前复核未通过，这条已生成的回复没有发出")
            if reason in SILENT_SEND_DENIAL_CODES:
                logger.info("[CompanionV2] 核心回复静默跳过发送 event_ref=%s code=%s 说明=%s",
                            event_ref, reason, hint)
            else:
                logger.warning("[CompanionV2] 核心回复发送前复核失败，这条已生成的回复没有发出 "
                               "event_ref=%s code=%s 说明=%s", event_ref, reason, hint)

        def observe_core_send(current, text):
            dsh = getattr(self, "_dsh_tasks", None)
            if dsh is not None:
                dsh.confirm_sent(event, text)
            session = current_session()
            courtesy = getattr(session, "group_courtesy", None)
            if courtesy is not None:
                courtesy.note_sent(event)
            if self._skip_group_observation_for_prepared(current, event):
                return
            observer = getattr(session, "core_reply_observations", None)
            if observer is not None:
                observer.output(current, text, state="send_returned")

        def observe_core_delivery(stage):
            if stage == "finished":
                finish_core_reply_telemetry(event)
                self._release_ephemeral_turn_when_delivery_done(event, prepared)
            else:
                observe_core_reply_delivery(event, stage)
                if stage in {"started", "stream_started", "returned"}:
                    lifecycle = getattr(self, "_private_turn_lifecycle_tracker", None)
                    if lifecycle is not None:
                        lifecycle.mark_delivered(event)
                    presence_stage = "returned" if stage == "returned" else "delivering"
                    observe_native_reply_presence(getattr(current_session(), "application", None), prepared, presence_stage)

        def finish_core_reply_end():
            application = getattr(current_session(), "application", None)
            observe_native_reply_presence(application, prepared, "finished")
            self._release_ephemeral_turn_when_delivery_done(event, prepared)

        def release_followups_on_recall(aborted_event):
            self._finish_private_followup_event(aborted_event, reason="recall_aborted")
            followup_guard = getattr(self, "_core_followup_guard", None)
            if followup_guard is not None:
                followup_guard.finish_turn(aborted_event)

        def has_surviving_followups(active_event, recalled_message_id):
            current_state = active_event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            current_prepared = current_state.get("prepared") if isinstance(current_state, dict) else prepared
            if not isinstance(current_prepared, Mapping):
                return False
            from .astrbot_host.core_reply_followup_guard import GROUP_MULTITARGET_EXTRA
            mt_bundle = active_event.get_extra(GROUP_MULTITARGET_EXTRA) if callable(getattr(active_event, "get_extra", None)) else None
            if isinstance(mt_bundle, Mapping) and mt_bundle.get("slots"):
                for slot in mt_bundle.get("slots") or ():
                    if not isinstance(slot, dict):
                        continue
                    slot_mids = tuple(slot.get("message_ids") or ())
                    if recalled_message_id == slot.get("quote_msg_id") or recalled_message_id in slot_mids:
                        slot["recalled"] = True
                if any(isinstance(s, Mapping) and not s.get("recalled") for s in (mt_bundle.get("slots") or ())):
                    return True
            followups = self._private_reply_followups()
            active_lookup = getattr(followups, "active_for_event", None)
            active_window = active_lookup(active_event) if callable(active_lookup) else None
            if active_window is not None and not active_window.request_started and len(active_window.entries) > 1:
                for item in active_window.entries:
                    eid = self._event_platform_message_id(
                        item[0],
                        fallback=(current_prepared.get("event_id") if item[0] is active_event else None),
                    )
                    if not eid or eid == recalled_message_id:
                        continue
                    if not self._is_event_id_recalled_silenced(current_prepared, eid):
                        return True
                return False
            surviving_ids = current_prepared.get("surviving_event_ids")
            if isinstance(surviving_ids, (list, tuple)):
                for eid in surviving_ids:
                    if not isinstance(eid, str) or not eid.strip() or eid.strip() == recalled_message_id:
                        continue
                    if not self._is_event_id_recalled_silenced(current_prepared, eid.strip()):
                        return True
            return False

        async def prepare_core_voice(current, message, authorize, segment_index, segment_count):
            from .astrbot_host.core_reply_voice import prepare_core_reply_voice_message
            from .astrbot_host.core_reply_reaction_delivery import prepare_core_reaction_message
            from .astrbot_host.core_reply_outbound import prepare_core_reply_outbound_message
            session = current_session()
            message = await prepare_core_reaction_message(
                event, message, authorize=authorize,
                segment_index=segment_index, segment_count=segment_count)
            message = await prepare_core_reply_voice_message(
                event, current, message,
                renderer=getattr(session, "voice", None),
                delivery=(
                    None
                    if self._skip_group_observation_for_prepared(current, event)
                    else getattr(session, "voice_delivery", None)
                ),
                authorize=authorize,
                segment_index=segment_index,
                segment_count=segment_count,
            )
            return prepare_core_reply_outbound_message(
                event, current, message, segment_index=segment_index)

        def resolve_core_voice_runtime():
            session = current_session()
            return {
                "renderer": getattr(session, "voice", None),
                "delivery": getattr(session, "voice_delivery", None),
            }

        def submit_core_media(work):
            session = current_session()
            observer = getattr(session, "core_reply_observations", None)
            submit = getattr(observer, "submit", None)
            if callable(submit):
                return submit(work)
            if session is None or getattr(session, "application", None) is None:
                raise RuntimeError("shared host session is not running")
            return work()

        skip_group_obs = self._skip_group_observation_for_prepared(prepared, event)
        application = getattr(current_session(), "application", None)
        return {
            **connection_callbacks,
            "authorize": authorize_core_send,
            "on_denied": note_core_send_denied,
            "on_sent": observe_core_send,
            "on_delivery": observe_core_delivery,
            "on_reply_end": finish_core_reply_end,
            "on_recall_abort": release_followups_on_recall,
            "has_surviving_followups": has_surviving_followups,
            "prepare_send": prepare_core_voice,
            "voice_runtime_resolver": resolve_core_voice_runtime,
            "media_submit": None if skip_group_obs else submit_core_media,
            "application": application,
            "astrbot_context": getattr(self, "context", None),
        }

    def _adopt_core_reply_delivery(self, event) -> bool:
        """Rebind an in-flight reply after AstrBot replaces this plugin instance."""
        state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        if not isinstance(state, dict):
            return False
        prepared = state.get("prepared")
        if not isinstance(prepared, Mapping):
            return False
        if prepared.get("lightweight_presentation_only") is True:
            # Lightweight admin_split_voice turns keep their zero-DB-write
            # authorize/prepare_send callbacks and must never be overwritten
            # with full SQLite-backed delivery callbacks.
            return True
        try:
            target = self.staging.target_for_event(event)
        except Exception:
            target = None
        owner = self._core_reply_owner_token()
        changed_owner = state.get("owner") is not owner
        # A denial outlives this call. ``on_decorating_result`` re-enters adoption
        # under the same owner, and a second hot reload can hand the turn to yet
        # another instance; reading the denial back keeps both passes from
        # re-installing the watcher and washing the guard away.
        rebind_denied_error = state.get("_rebind_denied_error")
        if changed_owner:
            prepared = restore_core_reply_prepared(prepared)
            # A half-started replacement must never take ownership: switching the
            # owner before its shared host session can authorize would fence this
            # turn behind an instance that cannot deliver it.
            session = getattr(self.staging, "session", None)
            application = getattr(session, "application", None)
            if session is None or application is None:
                return False
            require_running = getattr(application, "require_running", None)
            if callable(require_running):
                try:
                    require_running()
                except BaseException as error:
                    if is_task_error(error):
                        return False
                    raise
            if rebind_denied_error is None and prepared.get("connection_lease") is not None:
                rebind = getattr(session, "rebind_connection_lease", None)
                if callable(rebind):
                    try:
                        prepared = rebind(prepared)
                    except BaseException as error:
                        code = task_error_code(error)
                        if code in {"host_not_running", "host_account_offline"}:
                            # Transient: the account may still come online under
                            # this very connection.  Keep the previous owner so a
                            # later attempt can rebind; a send attempted while the
                            # account stays offline is refused before delivery.
                            return False
                        if code == "host_connection_changed":
                            # Irreversible: the underlying connection was replaced.
                            # Adopt the owner so the new instance records the
                            # denial, but never let a background watcher cancel
                            # this turn around authorize_delivery / on_denied.
                            rebind_denied_error = error
                        else:
                            raise
        callbacks = self._core_reply_delivery_callbacks(event, prepared, target=target)
        if rebind_denied_error is not None:
            denied = rebind_denied_error

            def refuse_rebind_denied():
                raise denied

            callbacks["wait_connection_changed"] = None
            callbacks["assert_connection_current"] = refuse_rebind_denied
        if not adopt_core_reply_event(event, owner=owner, prepared=prepared, **callbacks):
            return False
        if rebind_denied_error is not None:
            # Keep the denial on the turn itself so every later adoption -- the
            # same owner in ``on_decorating_result`` or a newer instance after
            # another reload -- still refuses to send and never re-arms a watcher.
            state["_rebind_denied_error"] = rebind_denied_error
        if prepared.get("channel") == "group":
            try:
                application = getattr(getattr(self.staging, "session", None), "application", None)
                participation = getattr(getattr(application, "tools", None), "group_participation", None)
                admission = getattr(participation, "admission", None)
                if admission is not None:
                    adopt_core_reply_tracking(
                        event, admission=admission, now=self.staging.now,
                        submit=callbacks.get("media_submit"), prepared=prepared,
                        # A rebind denial is irreversible: the turn is already
                        # fenced for this delivery, so reopening the group
                        # tracking as in-flight would promise a send that can
                        # never happen.
                        reopen=changed_owner and rebind_denied_error is None)
            except Exception:
                logger.warning("[CompanionV2] 核心群回复跟踪接管失败", exc_info=True)
        return True

    @filter.event_message_type(filter.EventMessageType.PRIVATE_MESSAGE | filter.EventMessageType.GROUP_MESSAGE,
                               priority=COMPANION_INTAKE_PRIORITY)
    async def receive_companion_message(self, event: AstrMessageEvent):
        if _is_host_wakeup_event(event):
            self._install_host_wakeup_protocol_floor(event)
            return
        if is_notice_event(event):
            return
        competing = competing_command_handler(event, own_module=__name__)
        if competing is not None:
            logger.debug("[CompanionV2] 放行其他插件指令 handler=%s",
                         getattr(competing, "handler_full_name", "unknown"))
            return
        # Ordinary listeners (e.g. prefix-free sign-in) run before intake.
        # A plugin may answer without stopping propagation; respect that reply,
        # unless upstream astrbot_plugin_hear_voice（兼容 _gemini_stt_*）explicitly
        # declared a non-hijacking turn (e.g. notify_pass).
        if getattr(event, "_has_send_oper", False) and not _is_explicit_non_hijacking_external_stt(event):
            return
        if _is_external_stt_cache_only(event):
            suppress_default_reply(event)
            logger.debug("[CompanionV2] 外部 hear_voice/gemini_stt 群语音概率门控设为仅缓存，跳过本轮回复")
            return
        if _should_skip_hijacked_external_stt(event):
            logger.debug("[CompanionV2] 外部 hear_voice/gemini_stt 已接管本轮语音回复，跳过重复受理")
            return
        if getattr(getattr(getattr(event, "message_obj", None), "type", None), "value", None) == "GroupMessage":
            resolver = getattr(self.staging, "resolve_group_capability_for_event", None)
            if callable(resolver):
                try:
                    await resolver(event)
                except Exception:
                    from .astrbot_host.group_scope_resolver import (
                        freeze_unmanaged_group_decision,
                        get_frozen_group_decision,
                    )
                    if get_frozen_group_decision(event) is None:
                        freeze_unmanaged_group_decision(self.staging, event)
        if not self.staging.claims(event):
            # 不是本插件的目标：这条消息从来没有进入它的预期范围，回复与否都不是
            # 它的失败，既不写台账也不出日志——平台日志不该被别人的群消息刷屏。
            if self._claims_target(event):
                if self.staging_enabled():
                    # 目标确实是本插件的，只是这一刻没能受理（停机中、会话不在运行、
                    # 启动失败）。接不了这条本该由它回的消息，是预期未回。
                    self._record_no_reply(event, self._admission_reason(), stage="admission",
                                          origin_key=self._origin_key_for_event(event))
                return
            # 不属于任何目标（未绑定、也没配进来）的私聊：默认什么都不做，
            # 消息留给 AstrBot 自己的管线。只有配置里明确打开"婉拒陌生号"时，
            # 才由插件回一句固定文案，并关闭这一轮的默认模型回复。
            # 其他插件仍能继续检测这条消息。
            def observe_stranger_outcome(outcome):
                reason = outcome.get("reason_code", "stranger_notice_not_sent")
                if outcome.get("state") == "no_reply" and reason in STRANGER_NOTICE_FAILURES:
                    # 打开了婉拒、也确实该发：发不出去才是预期未回。
                    self._record_no_reply(event, reason, channel="private", stage="stranger_notice")
                elif outcome.get("state") == "replied":
                    logger.info("[CompanionV2] 陌生私聊婉拒已投递 event_ref=%s",
                                uuid4().hex)

            receipt = await refuse_stranger(self.staging, event, on_outcome=observe_stranger_outcome)
            if receipt is not None:
                suppress_default_reply(event)
            return
        try:
            target = self.staging.target_for_event(event)
        except Exception as error:
            from .astrbot_host.protocol_floor_guard import install_unmanaged_protocol_floor
            install_unmanaged_protocol_floor(event)
            logger.warning("[CompanionV2] V2 原生路由暂不可用，继续 AstrBot 核心回复 error_type=%s",
                           type(error).__name__)
            return
        if target is None:
            from .astrbot_host.protocol_floor_guard import install_unmanaged_protocol_floor
            install_unmanaged_protocol_floor(event)
            return
        # AstrBot owns the persona and reply; V2 contributes optional background.
        event_ref = uuid4().hex
        origin_key = self._origin_key_for_event(event)
        kind = getattr(getattr(getattr(event, "message_obj", None), "type", None), "value", None)
        channel = "private" if kind == "FriendMessage" else "group" if kind == "GroupMessage" else "unknown"
        from .astrbot_host.group_scope_resolver import get_frozen_group_decision
        group_decision = get_frozen_group_decision(event) if channel == "group" else None
        if channel == "group" and getattr(target, "ephemeral", False) and group_decision is None:
            from .astrbot_host.protocol_floor_guard import install_unmanaged_protocol_floor
            install_unmanaged_protocol_floor(event)
            return
        if channel == "group" and group_decision is not None and group_decision.lightweight_presentation_only:
            # Zero-DB-write lightweight presentation path (admin_split_voice):
            # inherits role segmentation + voice + cleanup without touching
            # identity/grant/lurking/directory tables.
            lw_prep = getattr(self.staging, "prepare_lightweight_group_presentation", None)
            lw_result = (
                await lw_prep(event, target, decision=group_decision)
                if callable(lw_prep)
                else None
            )
            if lw_result is None or lw_result.failure is not None:
                from .astrbot_host.protocol_floor_guard import install_unmanaged_protocol_floor
                freezer = getattr(self.staging, "freeze_unmanaged_group_decision", None)
                if callable(freezer):
                    freezer(event)
                else:
                    from .astrbot_host.group_scope_resolver import freeze_unmanaged_group_decision
                    freeze_unmanaged_group_decision(self.staging, event)
                install_unmanaged_protocol_floor(event)
                return
            mark_managed_turn(event, channel=channel, event_ref=event_ref)
            lw_prepared = dict(lw_result.unwrap())
            lw_prepared["event_ref"] = event_ref
            lw_prepared["origin_key"] = origin_key

            async def _authorize_lightweight(current):
                auth_fn = getattr(self.staging, "authorize_lightweight_group_presentation", None)
                if callable(auth_fn):
                    return await auth_fn(event, target, current, decision=group_decision)
                from .astrbot_host.group_scope_resolver import (
                    authorize_lightweight_group_presentation,
                )
                return await authorize_lightweight_group_presentation(
                    self.staging, event, target, current, decision=group_decision
                )

            async def _prepare_lightweight_send(current, message, authorize, segment_index, segment_count):
                from .astrbot_host.core_reply_voice import prepare_core_reply_voice_message
                from .astrbot_host.core_reply_outbound import prepare_core_reply_outbound_message
                session = getattr(self.staging, "session", None)
                if group_decision.allow_voice:
                    message = await prepare_core_reply_voice_message(
                        event, current, message,
                        renderer=getattr(session, "voice", None),
                        delivery=None,
                        authorize=authorize,
                        segment_index=segment_index,
                        segment_count=segment_count,
                    )
                return prepare_core_reply_outbound_message(
                    event, current, message, segment_index=segment_index
                )

            def _finish_lightweight_reply_end():
                restore_core_reply_event(event)

            def _assert_lightweight_connection_current():
                session = getattr(self.staging, "session", None)
                if session is None:
                    raise TaskError("host_not_running", "the shared host is not running")
                session.assert_connection_current(lw_prepared)

            prepare_core_reply_event(
                event,
                lw_prepared,
                owner=self._core_reply_owner_token(),
                authorize=_authorize_lightweight,
                on_reply_end=_finish_lightweight_reply_end,
                prepare_send=_prepare_lightweight_send,
                assert_connection_current=_assert_lightweight_connection_current,
                application=getattr(getattr(self.staging, "session", None), "application", None),
                astrbot_context=getattr(self.staging, "context", None),
            )
            prepare_core_reply_segmentation(event)
            prepare_core_reply_streaming_boundary(event)
            # Ensure AstrBot's ProcessStage invokes the LLM even when OneBot omits
            # Reply.sender_id on an admin quote-reply to a bot message.
            event.is_wake = True
            event.is_at_or_wake_command = True
            return
        if channel != "unknown":
            # This turn belongs to a conversation the plugin serves, even when V2
            # later declines it and AstrBot's own pipeline writes the reply. The
            # request-history and tool guards need that answer before any decision
            # is made, because a declined turn is exactly where the model echoes a
            # companion tool name our own history taught it.
            mark_managed_turn(event, channel=channel, event_ref=event_ref)
        if channel == "private" and self._private_delivery_duplicate(event, target):
            # AstrBot can surface one platform message twice (adapter reconnect,
            # duplicate file acknowledgement).  The first delivery already owns
            # the reply; the duplicate must not start a second model turn.
            suppress_default_reply(event)
            logger.info("[CompanionV2] 重复投递已忽略 event_ref=%s message_id=%s", event_ref,
                        getattr(getattr(event, "message_obj", None), "message_id", ""))
            self._record_no_reply(event, "duplicate_private_delivery", origin_key=origin_key,
                                  channel=channel, event_ref=event_ref, stage="intake", expected=False)
            return
        if channel == "private":
            now = self.staging.now()
            mentions, media = self._harassment_features(event)
            h_scope = self._harassment_scope(event)
            h_user = self._harassment_user(event)
            h_text = str(getattr(event, "message_str", "") or "")
            recent_messages = self._harassment_recent_messages(h_scope, h_user, h_text)
            verdict = await self._harassment_guard().check_async(
                self.staging.runtime, scope=h_scope,
                user_id=h_user,
                text=h_text,
                mentions=mentions, media=media,
                now=now.timestamp() if hasattr(now, "timestamp") else None,
                laya_service=self._laya_service_for_event(event),
                llm_fallback=self._harassment_llm_fallback(event),
                recent_messages=recent_messages)
            if verdict.get("blocked"):
                notice = verdict.get("notice") or ""
                if notice:
                    try:
                        from astrbot.core.message.components import Plain
                        from astrbot.core.message.message_event_result import MessageChain
                        await event.send(MessageChain([Plain(notice)]))
                    except Exception:
                        pass
                # 名单在决策页管理；命中后本条不再进入模型或记忆。
                suppress_default_reply(event)
                return
        if channel == "private":
            restore_voice_caption(event)
            label_telegram_forward(event)
        if channel == "private" and getattr(target, "participant_id", None):
            processor = getattr(self.staging, "process_private_relay_receipts", None)
            if callable(processor):
                await processor(event, target)
        if channel == "group":
            # 群 LLM 开关与零 Token /陪伴群 快捷指令先于候选准入处理，避免烧 LLM Token。
            try:
                group_zero_token = await receive_zero_token_command(
                    self.staging, event, channel=channel, target=target,
                )
            except Exception as error:
                group_zero_token = None
                logger.warning("[CompanionV2] 群零 Token 指令异常 event_ref=%s error_type=%s",
                               event_ref, type(error).__name__)
            if group_zero_token is not None:
                manager = getattr(self, "_group_debounce", None)
                if manager is not None:
                    manager.observe(str(getattr(target, "target_id", "") or ""), "", eligible=False)
                suppress_default_reply(event)
                if group_zero_token.failure is not None:
                    self._record_no_reply(event, group_zero_token.failure.code, origin_key=origin_key,
                                          channel=channel, event_ref=event_ref, stage="command")
                else:
                    logger.info("[CompanionV2] 群零 Token 指令由直发快路径处理 event_ref=%s", event_ref)
                return
            try:
                group_command = await receive_group_llm_command(self.staging, event, target=target)
            except Exception as error:
                group_command = None
                logger.warning("[CompanionV2] 群 LLM 指令处理异常 event_ref=%s error_type=%s",
                               event_ref, type(error).__name__)
            if group_command is not None:
                manager = getattr(self, "_group_debounce", None)
                if manager is not None:
                    manager.observe(str(getattr(target, "target_id", "") or ""), "", eligible=False)
                suppress_default_reply(event)
                if group_command.failure is not None:
                    self._record_no_reply(event, group_command.failure.code, origin_key=origin_key,
                                          channel=channel, event_ref=event_ref, stage="command")
                else:
                    logger.info("[CompanionV2] 群 LLM 指令由专用流程处理 event_ref=%s", event_ref)
                return
            if reason := group_courtesy_reason(event):
                suppress_default_reply(event)
                logger.info("[CompanionV2] 群聊本轮保持沉默 event_ref=%s reason=%s", event_ref, reason)
                return
            block = (GroupLLMBlock(self.staging.runtime, now=self.staging.now)
                     if getattr(self.staging, "runtime", None) is not None else None)
            if block is not None and await asyncio.to_thread(block.status_for_target, target) is not None:
                manager = getattr(self, "_group_debounce", None)
                if manager is not None:
                    manager.observe(str(getattr(target, "target_id", "") or ""), "", eligible=False)
                suppress_default_reply(event)
                self._record_no_reply(event, "group_llm_blocked", origin_key=origin_key,
                                      channel=channel, event_ref=event_ref, stage="admission")
                return
            group_now = self.staging.now()
            group_mentions, _ = self._harassment_features(event)
            flood = self._harassment_guard().check_group_member(
                scope=self._harassment_scope(event),
                user_id=self._harassment_user(event),
                text=str(getattr(event, "message_str", "") or ""),
                mentions=group_mentions,
                now=group_now.timestamp() if hasattr(group_now, "timestamp") else None,
            )
            if flood.get("blocked"):
                suppress_default_reply(event)
                self._record_no_reply(event, "group_member_flood_cooldown", origin_key=origin_key,
                                      channel=channel, event_ref=event_ref, stage="admission")
                return
        if channel == "private":
            try:
                private_zero_token = await receive_zero_token_command(
                    self.staging, event, channel=channel, target=target,
                )
            except Exception as error:
                private_zero_token = None
                logger.warning("[CompanionV2] 私聊零 Token 指令异常 event_ref=%s error_type=%s",
                               event_ref, type(error).__name__)
            if private_zero_token is not None:
                suppress_default_reply(event)
                if private_zero_token.failure is not None:
                    self._record_no_reply(event, private_zero_token.failure.code, origin_key=origin_key,
                                          channel=channel, event_ref=event_ref, stage="command")
                else:
                    logger.info("[CompanionV2] 私聊零 Token 指令由直发快路径处理 event_ref=%s", event_ref)
                return
            phone_command = await receive_phone_command(self.staging, event, target=target)
            if phone_command is not None:
                suppress_default_reply(event)
                if phone_command.failure is not None:
                    self._record_no_reply(event, phone_command.failure.code, origin_key=origin_key,
                                          channel=channel, event_ref=event_ref, stage="command")
                return
            # 全部重置必须在建批次之前执行并直发回执：窗口重置会取消在途批次。
            try:
                reset_command = await receive_reset_command(self.staging, event, target=target)
            except Exception as error:
                reset_command = None
                logger.warning("[CompanionV2] 全部重置指令处理异常 event_ref=%s error_type=%s",
                               event_ref, type(error).__name__)
            if reset_command is not None:
                suppress_default_reply(event)
                if reset_command.failure is not None:
                    self._record_no_reply(event, reset_command.failure.code, origin_key=origin_key,
                                          channel=channel, event_ref=event_ref, stage="command")
                else:
                    reset_payload = reset_command.unwrap() if callable(getattr(reset_command, "unwrap", None)) else {}
                    if isinstance(reset_payload, Mapping) and (
                        reset_payload.get("reset_executed") is True
                        or str(reset_payload.get("text") or "").startswith(("已执行：", "部分完成："))
                    ):
                        self._clear_private_held_images_for_target(target)
                        self._clear_session_outbound_images_for_reset(target=target, event=event)
                        reset_guard = getattr(self, "_core_followup_guard", None)
                        reset_umo = str(getattr(event, "unified_msg_origin", "") or "").strip()
                        if reset_guard is not None and reset_umo:
                            reset_guard.clear_group_turn_ledger(reset_umo)
                    logger.info("[CompanionV2] 全部重置由专用流程处理 event_ref=%s", event_ref)
                return
            # 答疑确认/取消走确定性直发快路径，免去 LLM 与 TTS 往返。
            try:
                diagnostic_command = await receive_diagnostic_command(self.staging, event, target=target)
            except Exception as error:
                diagnostic_command = None
                logger.warning("[CompanionV2] 答疑确认指令处理异常 event_ref=%s error_type=%s",
                               event_ref, type(error).__name__)
            if diagnostic_command is not None:
                suppress_default_reply(event)
                if diagnostic_command.failure is not None:
                    self._record_no_reply(event, diagnostic_command.failure.code, origin_key=origin_key,
                                          channel=channel, event_ref=event_ref, stage="command")
                else:
                    logger.info("[CompanionV2] 答疑确认/取消由专用快路径处理 event_ref=%s", event_ref)
                return
        is_calendar_command = (channel == "private"
                               and parse_calendar_command(str(getattr(event, "message_str", "") or "")))
        unified_debounce_input = (
            extract_private_debounce_input(event)
            if channel == "private" and not is_calendar_command
            else None
        )
        plain_text = (
            unified_debounce_input.plain_text
            if unified_debounce_input is not None
            and (
                unified_debounce_input.plain_text.strip()
                or unified_debounce_input.has_forward
                or unified_debounce_input.has_face
            )
            else None
        )
        event_has_forward = (
            unified_debounce_input.has_forward
            if unified_debounce_input is not None
            else event_has_top_level_forwards(event)
        )
        media_attachments = unified_debounce_input.attachments if unified_debounce_input is not None else ()
        can_coalesce = unified_debounce_input is not None
        coalesce_text = unified_debounce_input.plain_text if unified_debounce_input is not None else ""
        # A platform's Face placeholder can join a burst, but cannot own a follow-up window.
        can_start_followup = bool(coalesce_text.strip() or media_attachments or event_has_forward)
        forward_policy = (resolve_forward_intake_policy(self.staging)
                          if event_has_forward else None)
        target_key = getattr(target, "target_id", None) if channel == "private" else None
        if channel == "private" and not is_calendar_command and event_will_enter_astrbot_llm(event):
            observe_input = getattr(self.staging, "observe_private_window_input", None)
            if callable(observe_input):
                observe_input(event, target)
        if (can_coalesce and isinstance(target_key, str) and target_key
                and self._private_reply_followups().active_for(target_key) is not None):
            if event_has_forward:
                await parse_event_forwards(
                    event, policy=forward_policy,
                    native_context=getattr(self.staging, "context", None),
                )
            if self._fold_private_follow_up(
                    event, target, event_ref, coalesce_text,
                    allow_empty=(
                        event_has_forward
                        or bool(media_attachments)
                        or bool(unified_debounce_input and unified_debounce_input.has_face)
                    ),
                    attachments=media_attachments):
                return
        debounce_manager = None
        debounce_pending = None
        voice_drained_entries = None
        if can_coalesce and isinstance(target_key, str) and target_key:
            candidate_manager = self._private_debounce_manager()
            if not candidate_manager.has_active(target_key):
                lifecycle = self._private_turn_lifecycle()
                rollback = lifecycle.try_soft_rollback(
                    event,
                    target_key=target_key,
                    incoming_attachments=media_attachments,
                    cancel_turn_fn=self._cancel_soft_barge_in_turn,
                )
                if rollback is not None:
                    debounce_pending = candidate_manager.reserve(
                        target_key,
                        event,
                        coalesce_text,
                        attachments=media_attachments,
                        settle_override_seconds=rollback.settle_seconds,
                        rollback_count=rollback.rollback_count,
                        initial_entries=rollback.entries,
                        initial_attachments=rollback.attachments,
                        prewarm_bundle=rollback.prewarm_bundle,
                    )
                    if debounce_pending is not None:
                        debounce_pending.pending.rollback_source = rollback.aborted_event
                        debounce_pending.pending.rollback_payload = rollback
                        debounce_manager = candidate_manager
                    else:
                        await lifecycle.wait_soft_rollback_exit(
                            rollback, host_context=self._host_context(),
                        )
            if debounce_pending is None:
                debounce_pending = candidate_manager.reserve(
                    target_key,
                    event,
                    coalesce_text,
                    attachments=media_attachments,
                )
                if debounce_pending is not None:
                    debounce_manager = candidate_manager
            if debounce_pending is not None and debounce_pending.pending.rollback_source is not None:
                # Later follow-ups can take ownership of the same rollback reservation.
                from .astrbot_host.extension_bus import extension_bus_for
                bus = extension_bus_for(getattr(self, "context", None))
                if bus is not None:
                    bus.inherit_rollback_extras(debounce_pending.pending.rollback_source, event)
        if channel == "private" and debounce_pending is None and isinstance(target_key, str) and target_key:
            existing_debounce = getattr(self, "_private_debounce", None)
            if isinstance(existing_debounce, PrivateDebounce):
                if self._is_private_voice_message(event):
                    drained_entries, drained_attachments = await existing_debounce.drain_images_for_non_text_event(
                        target_key, event,
                    )
                    if drained_attachments:
                        voice_text = str(getattr(event, "message_str", "") or "")
                        voice_drained_entries = (
                            *drained_entries,
                            (event, voice_text, getattr(event, "created_at", None)),
                        )
                        apply_debounced_private_merge(
                            event,
                            voice_text,
                            has_forwards=event_has_forward,
                            attachments=drained_attachments,
                            source_events=tuple(item[0] for item in drained_entries if item),
                            preserve_existing_media=True,
                        )
                else:
                    existing_debounce.release_reply_wait(target_key)
                    if existing_debounce.has_active_pure_image(target_key):
                        existing_debounce.flush(target_key)
        forward_parse_task = None
        if event_has_forward:
            if debounce_pending is not None:
                forward_parse_task = ensure_event_forwards_parsed(
                    event, policy=forward_policy,
                    native_context=getattr(self.staging, "context", None),
                )
            else:
                await parse_event_forwards(
                    event, policy=forward_policy,
                    native_context=getattr(self.staging, "context", None),
                )
        group_debounce_manager = None
        group_pending = None
        group_debounced_entries = None
        group_owner_entries = None
        group_burst_context = ()
        group_target = ""
        group_sender = ""
        if channel == "group":
            early_guard = getattr(self, "_core_followup_guard", None)
            early_superseded = early_guard.superseded_group_reason(event) if early_guard is not None else ""
            if early_superseded:
                suppress_default_reply(event)
                logger.info("[CompanionV2] 群聊迟到被动消息已被后续轮次覆盖，静默跳过 event_ref=%s reason=%s",
                            event_ref, early_superseded)
                return
            group_target = str(getattr(target, "target_id", "") or "")
            try:
                group_route = group_event_route(event)
            except Exception:
                group_route = None
            group_sender = group_route.sender_id if group_route is not None else ""
            skip_nonwl_debounce = group_decision is not None and not group_decision.allow_unsolicited_admission
            if not skip_nonwl_debounce and not event_has_forward and not event_requires_media_serialization(event):
                followup_guard = getattr(self, "_core_followup_guard", None)
                if followup_guard is not None:
                    folded = followup_guard.fold_same_speaker_group_followup(
                        event,
                        event_ref=event_ref,
                        bot_account_id=(group_route.account_id if group_route is not None else None),
                    )
                    if folded is not None:
                        suppress_default_reply(event)
                        return
            group_debounce_cfg = (
                None if skip_nonwl_debounce
                else await self._resolve_group_debounce_settings(event, target)
            )
            if skip_nonwl_debounce:
                pass
            elif group_debounce_cfg is not None and not group_debounce_cfg.active:
                existing_group_debounce = getattr(self, "_group_debounce", None)
                if existing_group_debounce is not None and group_target:
                    existing_group_debounce.flush_target(group_target)
            else:
                group_debounce_manager = self._group_debounce_manager()
                resolved_group_policy = group_debounce_manager.resolve_target_policy(
                    group_target, group_debounce_cfg
                )
                if not resolved_group_policy.enabled:
                    if group_target:
                        group_debounce_manager.flush_target(group_target)
                else:
                    high_intensity = resolved_group_policy.high_intensity
                    group_sender = group_route.sender_id if group_route is not None else ""
                    account_id = None
                    if group_route is not None and high_intensity.enabled and high_intensity.merge_scope == "group":
                        # OneBot can give each group member a separate conversation and persona.
                        if group_route._platform_name == "aiocqhttp" and group_route.session_id != group_route.group_id:
                            high_intensity = replace_dataclass(high_intensity, merge_scope="speaker")
                        else:
                            account_id = group_route.account_id
                    group_route_account_id = group_route.account_id if group_route is not None else None
                    if group_debounce_manager.append_mention_images(group_target, group_sender, event):
                        cache = getattr(self, "_recent_bare_image_cache_store", None)
                        if cache is not None:
                            cache.evict_message(group_route.event_id, group_target=group_target)
                        suppress_default_reply(event)
                        return
                    bare_image_wait_enabled = False
                    if resolved_group_policy.settings is not None:
                        bare_plan = group_debounce_manager.plan_situational_wait(
                            resolved_group_policy.settings,
                            is_bare_image_without_text=True,
                        )
                        bare_image_wait_enabled = (
                            bare_plan.reason == "bare_image_wait_caption" and bare_plan.wait_seconds > 0
                        )
                    mention_account_id = account_id
                    if (
                        mention_account_id is None
                        and bare_image_wait_enabled
                        and group_sender
                        and group_route_account_id is not None
                        and group_debounce_manager.has_pending_bare_image(
                            group_target, group_sender, high_intensity=high_intensity
                        )
                    ):
                        mention_account_id = group_route_account_id
                    from .astrbot_host.group_admission import group_trigger_facts
                    explicit_mention = bool(group_sender and group_route_account_id
                                            and group_trigger_facts(event, group_route_account_id)["mentioned"])
                    standalone_mention = explicit_mention and mention_account_id is None
                    if explicit_mention:
                        mention_account_id = group_route_account_id
                    group_input = group_debounce_text(event, account_id=mention_account_id) if group_sender else None
                    group_bare_image_input = None
                    if group_input is None and bare_image_wait_enabled and group_sender:
                        group_bare_image_input = group_bare_image_attachments(
                            event,
                            account_id=mention_account_id or group_route_account_id,
                        )
                    group_eligible = (group_input is not None) or (group_bare_image_input is not None)
                    group_debounce_manager.observe(
                        group_target,
                        group_sender,
                        eligible=group_eligible and not (standalone_mention and group_input is not None),
                        event_id=event_ref,
                        policy=resolved_group_policy.policy,
                        high_intensity=high_intensity,
                    )
                    if standalone_mention and group_input is not None:
                        group_text, group_addressed = group_input
                        group_pending = group_debounce_manager.reserve_mention(
                            group_target, group_sender, event, group_text, resolved_group_policy.policy,
                        )
                    elif group_input is not None or group_bare_image_input is not None:
                        if group_input is not None:
                            group_text, group_addressed = group_input
                            group_attachments = ()
                            is_bare_image_turn = False
                        else:
                            group_attachments, group_addressed = group_bare_image_input
                            group_text = ""
                            is_bare_image_turn = True
                        priority = int(group_addressed)
                        if explicit_mention and group_text:
                            from .astrbot_host.turn_intent_router import get_event_turn_intent_bundle
                            from companion_v2.role_work.life.rest_gate import group_sleep_wake_urgency
                            urgency, _reason = group_sleep_wake_urgency(
                                group_text, turn_intent_bundle=get_event_turn_intent_bundle(event),
                            )
                            if urgency >= 100:
                                priority = 2
                        group_pending = group_debounce_manager.reserve_group(
                            group_target,
                            group_sender,
                            event,
                            group_text,
                            event_id=event_ref,
                            priority=priority,
                            policy=resolved_group_policy.policy,
                            high_intensity=high_intensity,
                            attachments=group_attachments,
                            is_bare_image=is_bare_image_turn,
                            settings=resolved_group_policy.settings,
                        )
                    if group_pending is not None and explicit_mention and group_input is not None:
                        group_debounce_manager.open_mention_window(group_pending, event)
            if group_pending is not None:
                try:
                    status = await group_debounce_manager.wait_for_quiet(group_pending, event)
                    if status == "ready":
                        group_debounced_entries = await group_debounce_manager.finish(group_pending, event)
                        if group_debounced_entries is None:
                            status = "superseded"
                except BaseException:
                    await group_debounce_manager.abort(group_pending, event=event)
                    raise
                if status == "superseded":
                    if not group_debounce_manager.superseded_by_same_event(group_pending, event):
                        suppress_default_reply(event)
                    return
                if status in {"closed", "aborted", "finished"}:
                    suppress_default_reply(event)
                    return
                if group_courtesy_reason(event):
                    suppress_default_reply(event)
                    return
                if group_debounced_entries:
                    group_debounced_entries = tuple(
                        item for item in group_debounced_entries if not group_courtesy_reason(item[0])
                    )
                    if group_addressed and group_pending.pending.attachments:
                        group_debounced_entries = await self._filter_group_image_recalls(
                            event, group_debounced_entries, group_sender,
                        )
                    merge_account_id = (
                        mention_account_id
                        or (group_route.account_id if group_route is not None else None)
                    )
                    partition = group_debounce_manager.partition_entries_by_owner(
                        group_debounced_entries,
                        event,
                        preserve_native_address=group_addressed,
                        account_id=merge_account_id,
                    )
                    group_owner_entries = partition.owner_entries
                    group_burst_context = partition.peer_context_records
                    if group_burst_context:
                        attach_group_burst_context(event, group_burst_context)
                        logger.info("[CompanionV2] 群聊集中回复候选 event_ref=%s count=%d addressed=%s",
                                    event_ref, len(group_debounced_entries), group_addressed)
                    if len(group_owner_entries) > 1:
                        if not apply_group_debounced_merge(event, partition, account_id=merge_account_id):
                            suppress_default_reply(event)
                            logger.warning("[CompanionV2] 群聊连续输入合并失败 target=%s", group_target)
                            return
                        if group_pending.pending.attachments:
                            from .astrbot_host.turn_intent_router import TURN_INTENT_BUNDLE_EXTRA
                            event.set_extra(TURN_INTENT_BUNDLE_EXTRA, None)
                        logger.info("[CompanionV2] 群聊连续输入合并 target=%s count=%d",
                                    group_target, len(group_owner_entries))
        group_admission = None
        if channel == "group":
            followup_guard = getattr(self, "_core_followup_guard", None)
            superseded = followup_guard.superseded_group_reason(event) if followup_guard is not None else ""
            if superseded:
                suppress_default_reply(event)
                logger.info("[CompanionV2] 群聊迟到被动消息已被后续轮次覆盖，静默跳过 event_ref=%s reason=%s",
                            event_ref, superseded)
                return
            try:
                candidate_kwargs = {}
                if group_debounced_entries and len(group_debounced_entries) > 1:
                    candidate_kwargs["merged_event_ids"] = tuple(
                        message_id for item in group_debounced_entries
                        if item[0] is not event
                        and (message_id := str(getattr(getattr(item[0], "message_obj", None),
                                                     "message_id", "") or "")))
                if group_owner_entries is not None and len(group_owner_entries) > 1:
                    latest_text = next(
                        (item[1] for item in reversed(group_owner_entries) if str(item[1] or "").strip()),
                        "",
                    )
                    if latest_text:
                        candidate_kwargs["latest_native_text"] = latest_text
                candidate = await self.staging.group_reply_candidate(event, **candidate_kwargs)
                if candidate.failure is not None:
                    if (candidate.failure.code in GROUP_INPUT_PASSTHROUGH_FAILURES
                            or _can_continue_astrbot_core_reply(candidate.failure.code)
                            or candidate.failure.code == "host_group_preflight_failed"):
                        logger.info("[CompanionV2] V2 群回复材料暂不可用，继续 AstrBot 核心处理 event_ref=%s code=%s",
                                    event_ref, candidate.failure.code)
                        await self._guard_passthrough_core_reply(event, event_ref=event_ref, channel=channel)
                        return
                    suppress_default_reply(event)
                    if candidate.failure.code == "host_text_invalid":
                        self._record_silent_group_bare_image(
                            event, group_target=group_target, group_sender=group_sender,
                        )
                        logger.debug("[CompanionV2] 群回复候选跳过无正文消息 event_ref=%s code=%s",
                                     event_ref, candidate.failure.code)
                    else:
                        logger.warning("[CompanionV2] 群回复候选检查失败 event_ref=%s code=%s",
                                       event_ref, candidate.failure.code)
                    return
                group_admission = candidate.unwrap()
            except Exception as error:
                logger.warning("[CompanionV2] 群回复候选检查异常，继续 AstrBot 核心处理 event_ref=%s error_type=%s",
                               event_ref, type(error).__name__)
                await self._guard_passthrough_core_reply(event, event_ref=event_ref, channel=channel)
                return
            if not group_admission["admitted"]:
                self._record_silent_group_bare_image(
                    event, group_target=group_target, group_sender=group_sender,
                )
                suppress_default_reply(event)
                # 群聊「故意不说话」不写台账（那是 SUPPRESSED 的语义），但也不能
                # 什么都不留：用户反馈「机器人不理我」时，这行是唯一能区分
                # 「判了不该说」和「根本没走到这里」的线索。只写码值，不带正文。
                logger.info("[CompanionV2] 群聊本轮保持沉默 event_ref=%s reason=%s mentioned=%s",
                            event_ref, group_admission.get("reason") or "role_choice",
                            bool(group_admission.get("mentioned")))
                return
            if (group_admission.get("mentioned")
                    or (group_admission.get("trigger_facts") or {}).get("quoted_bot")
                    or group_admission.get("reason") == "quoted_reply"):
                self._core_reply_followup_guard().record_group_turn(event)
            image_cache = getattr(self, "_recent_bare_image_cache_store", None)
            if image_cache is not None:
                from .astrbot_host.group_debounce import is_bare_image_followup
                if is_bare_image_followup(event, group_admission.get("trigger_facts") or {},
                                          reason=group_admission.get("reason")):
                    recent = image_cache.peek(group_target, group_sender)
                    if recent and recent[-1].message_id:
                        group_admission = {**group_admission, "recent_bare_image_id": recent[-1].message_id}
            if candidate_kwargs.get("merged_event_ids"):
                group_admission = dict(group_admission)
                group_admission["debounced_event_ids"] = candidate_kwargs["merged_event_ids"]
        logger.info("[CompanionV2] 核心回复准入检查 event_ref=%s channel=%s", event_ref, channel)
        try:
            reply_enabled = await self.staging.session_topology.reply_enabled(event)
        except Exception as error:
            reply_enabled = True
            logger.warning("[CompanionV2] 会话回复开关暂不可读，继续核心授权检查 event_ref=%s error_type=%s",
                           event_ref, type(error).__name__)
        except BaseException:
            if debounce_pending is not None:
                await debounce_manager.abort(debounce_pending, event=event)
            raise
        if not reply_enabled:
            aborted = True
            if debounce_pending is not None:
                aborted = await debounce_manager.abort(debounce_pending, event=event)
                if debounce_manager.superseded_by_same_event(debounce_pending, event):
                    return
            if aborted and forward_parse_task is not None and not forward_parse_task.done():
                forward_parse_task.cancel()
            suppress_default_reply(event)
            self._record_no_reply(event, "session_reply_disabled", origin_key=origin_key,
                                  channel=channel, event_ref=event_ref, turn=event_ref)
            return

        if channel == "group" and group_admission is not None and not group_admission.get("mentioned"):
            policy = group_admission.get("participation_policy") or {}
            reference = group_admission.get("question_reference") or {}
            logger.info("[CompanionV2] 非@群核心回复候选 event_ref=%s trigger=%s candidate_source=policy "
                        "question_enabled=%s interjection_enabled=%s question_score=%s question_threshold=%s",
                        event_ref, group_admission.get("reason") or "role_choice", policy.get("question_enabled"),
                        policy.get("interjection_enabled"), reference.get("score"), policy.get("question_threshold"))

        if is_calendar_command:
            suppress_default_reply(event)
            try:
                result = await self.staging.receive_core_command(event)
            except Exception as error:
                result = None
                logger.warning("[CompanionV2] 日程命令处理异常 event_ref=%s error_type=%s",
                               event_ref, type(error).__name__)
            if result is None or result.failure is not None:
                reason = result.failure.code if result is not None and result.failure is not None else "calendar_command_failed"
                self._record_no_reply(event, reason, origin_key=origin_key, channel=channel,
                                      event_ref=event_ref, stage="command", turn=event_ref)
            else:
                logger.info("[CompanionV2] 日程命令由专用流程处理 event_ref=%s", event_ref)
            return

        # Repeat candidates stay literal even if optional preparation fails.
        # The optional Laya decision may keep listening, but the main reply
        # model must never receive a repeat candidate as ordinary conversation.
        if channel == "group" and group_admission is not None and group_admission.get("reason") == "repeat":
            suppress_default_reply(event)
        core_reply_plan = None
        debounced_entries = voice_drained_entries
        private_assessment = None
        private_decision_settings = None
        tentatively_silent = False
        debounced_attachments: tuple = ()
        debounced_rollback_count = 0
        debounce_active_for_turn = False
        prewarm_bundle = None
        if debounce_pending is not None:
            try:
                prepare_context = getattr(self.staging, "prepare_core_reply_context", None)
                context_result = None
                if callable(prepare_context):
                    try:
                        context_result = await prepare_context(event, target, group_admission=None)
                    except Exception as error:
                        logger.warning("[CompanionV2] 私聊防抖上下文读取失败，保留原核心回复 event_ref=%s error_type=%s",
                                       event_ref, type(error).__name__)
                if context_result is not None and context_result.failure is None:
                    core_reply_plan = context_result.unwrap()
                    policy = getattr(core_reply_plan, "debounce", None)
                    private_decision_settings = getattr(core_reply_plan, "private_reply_decision", None)
                else:
                    policy = None
                burst_has_forwards = event_has_forward or any(
                    event_has_top_level_forwards(item[0])
                    for item in debounce_pending.pending.entries
                )
                effective_policy = forward_burst_debounce_policy(
                    policy, has_forwards=burst_has_forwards)
                real_text_debounce_enabled = bool(
                    effective_policy is not None and effective_policy.text_active
                )
                real_image_debounce_enabled = bool(
                    effective_policy is not None and effective_policy.image_active
                )
                real_debounce_enabled = real_text_debounce_enabled or real_image_debounce_enabled
                judge_private_text = (
                    private_decision_settings is not None
                    and private_decision_settings.enabled
                    and plain_text is not None
                    and not burst_has_forwards
                )
                if judge_private_text and not real_text_debounce_enabled:
                    from companion_v2.conversation.private_debounce import Policy
                    effective_policy = Policy(
                        enabled=True,
                        min_seconds=0.01,
                        max_seconds=0.01,
                        total_seconds=0.01,
                        text_enabled=True,
                        image_enabled=(
                            bool(effective_policy.image_enabled)
                            if effective_policy is not None and effective_policy.enabled
                            else False
                        ),
                        image_mode=(
                            effective_policy.image_mode
                            if effective_policy is not None
                            else "timed"
                        ),
                        image_wait_seconds=(
                            effective_policy.image_wait_seconds
                            if effective_policy is not None
                            else None
                        ),
                        image_hold_ttl_minutes=(
                            effective_policy.image_hold_ttl_minutes
                            if effective_policy is not None
                            else 15
                        ),
                    )
                prewarm_fn = getattr(self.staging, "prewarm_core_reply_static", None)
                prewarm_starter = (
                    (lambda _plan=core_reply_plan: prewarm_fn(_plan))
                    if real_debounce_enabled and core_reply_plan is not None and callable(prewarm_fn)
                    else None
                )
                status = await debounce_manager.configure(
                    debounce_pending, event, effective_policy,
                    context=getattr(core_reply_plan, "context", None),
                    event_ref=event_ref,
                    recent_dialogue=getattr(core_reply_plan, "recent_dialogue", None),
                    prewarm_starter=prewarm_starter,
                )
                if status == "configuring":
                    status = await debounce_manager.wait_for_resolution(debounce_pending, event)
                if status == "held":
                    self._suppress_debounced_private_event(
                        event, target, event_ref, debounce_manager, debounce_pending,
                        reason="private_image_debounce_held")
                    return
                if status == "active":
                    status = await debounce_manager.wait_for_quiet(debounce_pending, event)
                    if (status == "ready" and judge_private_text
                            and len(debounce_pending.pending.entries) == 1
                            and int(getattr(debounce_pending.pending, "rollback_count", 0) or 0) == 0
                            and not debounce_pending.pending.attachments
                            and not debounce_pending.pending.force_ready):
                        status, private_assessment = await self._assess_private_reply(
                            debounce_manager, debounce_pending, event, core_reply_plan, event_ref=event_ref)
                    if status == "ready":
                        debounced_entries = await debounce_manager.finish(debounce_pending, event)
                        if debounced_entries is None:
                            status = "superseded"
                    if status == "ready" and debounced_entries:
                        rollback_payload = getattr(debounce_pending.pending, "rollback_payload", None)
                        if rollback_payload is not None:
                            debounce_pending.pending.rollback_payload = None
                            await self._private_turn_lifecycle().wait_soft_rollback_exit(
                                rollback_payload, host_context=self._host_context(),
                            )
                        debounced_attachments = tuple(debounce_pending.pending.attachments)
                        debounce_active_for_turn = (
                            real_text_debounce_enabled
                            or (real_image_debounce_enabled and bool(debounced_attachments))
                        )
                        debounced_rollback_count = int(getattr(debounce_pending.pending, "rollback_count", 0) or 0)
                        prewarm_bundle = await debounce_manager.harvest_prewarm(debounce_pending, timeout=0.05)
                        tentatively_silent = (
                            private_assessment is not None and private_assessment.action == "silent"
                        )
                        # Open PrivateReplyFollowUps + PrivateTurnLifecycle IMMEDIATELY on finish
                        # so there is ZERO black-hole gap between debounce and prepare_core_reply,
                        # unless an earlier turn is still actively delivering (e.g. DELIVERED stage),
                        # or private_reply_decision tentatively selected silence.
                        resolved_target_key = target_key or getattr(target, "target_id", "")
                        merged_text = debounce_manager.combined(debounce_pending, debounced_entries)
                        can_start_followup = bool(merged_text.strip() or debounced_attachments or burst_has_forwards)
                        if (resolved_target_key and can_start_followup
                                and not tentatively_silent
                                and not self._core_reply_followup_guard().has_active_turn(event)):
                            self._private_reply_followups().start(
                                resolved_target_key,
                                event,
                                event_ref,
                                debounced_entries,
                                attachments=debounced_attachments,
                                allow_empty=bool(debounced_attachments or burst_has_forwards),
                                allow_media_fold=debounce_active_for_turn,
                            )
                            self._private_turn_lifecycle().begin_preparing(
                                event,
                                target_key=resolved_target_key,
                                event_ref=event_ref,
                                entries=debounced_entries,
                                attachments=debounced_attachments,
                                rollback_count=debounced_rollback_count,
                                rollback_enabled=debounce_active_for_turn,
                                prewarm_bundle=prewarm_bundle,
                            )
                        aggregated_forwards = await coalesce_debounced_forwards(
                            event, debounced_entries,
                            policy=forward_policy or resolve_forward_intake_policy(self.staging),
                            native_context=getattr(self.staging, "context", None),
                        )
                        if not apply_debounced_private_merge(
                                event,
                                merged_text,
                                has_forwards=aggregated_forwards is not None,
                                attachments=debounced_attachments,
                                source_events=tuple(item[0] for item in debounced_entries if item),
                        ):
                            self._finish_private_followup_event(event, reason="merge_failed")
                            self._finish_private_turn_lifecycle(event)
                            suppress_default_reply(event)
                            self._record_no_reply(event, "private_debounce_merge_failed", origin_key=origin_key,
                                                  channel="private", event_ref=event_ref, stage="intake",
                                                  turn=event_ref)
                            logger.warning("[CompanionV2] 私聊防抖合并失败 event_ref=%s", event_ref)
                            return
                        if core_reply_plan is not None:
                            plan_text = combine_text_and_forward_summary(merged_text, aggregated_forwards)
                            core_reply_plan = self._core_reply_plan_with_text(core_reply_plan, plan_text)
                            if prewarm_bundle is not None:
                                try:
                                    core_reply_plan = replace_dataclass(core_reply_plan, prewarm=prewarm_bundle)
                                except (TypeError, ValueError):
                                    pass
                if status == "bypass":
                    pending_obj = debounce_pending.pending
                    rollback_payload = getattr(pending_obj, "rollback_payload", None)
                    if rollback_payload is not None:
                        pending_obj.rollback_payload = None
                        await self._private_turn_lifecycle().wait_soft_rollback_exit(
                            rollback_payload, host_context=self._host_context(),
                        )
                    has_carried_rollback = (
                        int(getattr(pending_obj, "rollback_count", 0) or 0) > 0
                        or len(pending_obj.entries) > 1
                    )
                    if has_carried_rollback:
                        ordered = sorted(
                            zip(pending_obj.tickets, pending_obj.entries),
                            key=lambda item: item[0],
                        )
                        debounced_entries = tuple(entry for _, entry in ordered)
                        debounced_attachments = tuple(pending_obj.attachments)
                        debounced_rollback_count = int(getattr(pending_obj, "rollback_count", 0) or 0)
                        prewarm_bundle = pending_obj.prewarm_bundle
                        merged_text = debounce_manager.combined(debounce_pending, debounced_entries)
                        can_start_followup = bool(merged_text.strip() or debounced_attachments or burst_has_forwards)
                        aggregated_forwards = await coalesce_debounced_forwards(
                            event, debounced_entries,
                            policy=forward_policy or resolve_forward_intake_policy(self.staging),
                            native_context=getattr(self.staging, "context", None),
                        )
                        if not apply_debounced_private_merge(
                                event,
                                merged_text,
                                has_forwards=aggregated_forwards is not None,
                                attachments=debounced_attachments,
                                source_events=tuple(item[0] for item in debounced_entries if item),
                        ):
                            self._finish_private_followup_event(event, reason="merge_failed")
                            self._finish_private_turn_lifecycle(event)
                            suppress_default_reply(event)
                            self._record_no_reply(event, "private_debounce_merge_failed", origin_key=origin_key,
                                                  channel="private", event_ref=event_ref, stage="intake",
                                                  turn=event_ref)
                            logger.warning("[CompanionV2] 私聊软打断旁路合并失败 event_ref=%s", event_ref)
                            return
                        if core_reply_plan is not None:
                            plan_text = combine_text_and_forward_summary(merged_text, aggregated_forwards)
                            core_reply_plan = self._core_reply_plan_with_text(core_reply_plan, plan_text)
                            if prewarm_bundle is not None:
                                try:
                                    core_reply_plan = replace_dataclass(core_reply_plan, prewarm=prewarm_bundle)
                                except (TypeError, ValueError):
                                    pass
                    elif forward_parse_task is not None:
                        parsed = await await_event_forwards_parsed(
                            event, policy=forward_policy,
                            native_context=getattr(self.staging, "context", None),
                        )
                        if core_reply_plan is not None and parsed is not None:
                            plan_text = combine_text_and_forward_summary(plain_text or "", parsed)
                            core_reply_plan = self._core_reply_plan_with_text(core_reply_plan, plan_text)
                if status == "superseded":
                    if forward_parse_task is not None:
                        await await_event_forwards_parsed(
                            event, policy=forward_policy,
                            native_context=getattr(self.staging, "context", None),
                        )
                    self._suppress_debounced_private_event(
                        event, target, event_ref, debounce_manager, debounce_pending)
                    return
                if status == "finished":
                    if forward_parse_task is not None:
                        await await_event_forwards_parsed(
                            event, policy=forward_policy,
                            native_context=getattr(self.staging, "context", None),
                        )
                    self._suppress_debounced_private_event(
                        event, target, event_ref, debounce_manager, debounce_pending,
                        reason="private_debounce_cancelled")
                    return
                if status in {"closed", "aborted"}:
                    if forward_parse_task is not None and not forward_parse_task.done():
                        forward_parse_task.cancel()
                    self._suppress_debounced_private_event(
                        event, target, event_ref, debounce_manager, debounce_pending,
                        reason="private_debounce_cancelled")
                    return
            except BaseException:
                aborted = await debounce_manager.abort(debounce_pending, event=event)
                if aborted and forward_parse_task is not None and not forward_parse_task.done():
                    forward_parse_task.cancel()
                self._finish_private_followup_event(
                    event,
                    reason="soft_barge_in" if is_soft_barge_in_aborted(event) else "debounce_cancelled",
                )
                self._finish_private_turn_lifecycle(event)
                raise
        if (channel == "group" and group_admission is not None
                and group_admission.get("reason") != "repeat"):
            debounce_log.wake(
                "group", group_admission.get("reason") or "role_choice",
                getattr(event, "message_str", ""),
                target=getattr(target, "target_id", ""),
            )
        if (channel == "private" and can_coalesce and can_start_followup
                and isinstance(target_key, str) and target_key and not tentatively_silent
                and self._private_reply_followups().active_for_event(event) is None
                and not self._core_reply_followup_guard().has_active_turn(event)
                and event_will_enter_astrbot_llm(event)):
            initial_entries = (
                debounced_entries
                if debounced_entries
                else ((event, str(coalesce_text or getattr(event, "message_str", "") or ""),
                       getattr(event, "created_at", None)),)
            )
            initial_attachments = debounced_attachments if debounced_attachments else media_attachments
            self._private_reply_followups().start(
                target_key, event, event_ref, initial_entries,
                attachments=initial_attachments,
                allow_empty=bool(initial_attachments or event_has_forward),
                allow_media_fold=debounce_active_for_turn,
            )
            self._private_turn_lifecycle().begin_preparing(
                event, target_key=target_key, event_ref=event_ref,
                entries=initial_entries, attachments=initial_attachments,
                rollback_count=debounced_rollback_count,
                rollback_enabled=debounce_active_for_turn,
                prewarm_bundle=prewarm_bundle,
            )
        try:
            prepare_kwargs = {"group_admission": group_admission}
            if core_reply_plan is not None:
                prepare_kwargs["plan"] = core_reply_plan
            admission = await self.staging.prepare_core_reply(event, target, **prepare_kwargs)
        except Exception as error:
            self._finish_private_followup_event(event, reason="prepare_failed")
            self._finish_private_turn_lifecycle(event)
            logger.warning("[CompanionV2] V2 回复材料准备失败，继续 AstrBot 核心回复 event_ref=%s error_type=%s",
                         event_ref, type(error).__name__)
            await self._guard_passthrough_core_reply(event, event_ref=event_ref, channel=channel)
            return
        except BaseException:
            self._finish_private_followup_event(
                event,
                reason="soft_barge_in" if is_soft_barge_in_aborted(event) else "prepare_cancelled",
            )
            self._finish_private_turn_lifecycle(event)
            if is_soft_barge_in_aborted(event):
                suppress_default_reply(event)
            raise
        if is_soft_barge_in_aborted(event):
            self._finish_private_followup_event(event, reason="soft_barge_in")
            self._finish_private_turn_lifecycle(event)
            suppress_default_reply(event)
            return
        if admission.failure is not None:
            self._finish_private_followup_event(event, reason=admission.failure.code)
            self._finish_private_turn_lifecycle(event)
            failure = admission.failure
            if _can_continue_astrbot_core_reply(failure.code):
                logger.warning("[CompanionV2] V2 回复材料暂不可用，继续 AstrBot 核心回复 event_ref=%s code=%s",
                               event_ref, failure.code)
                await self._guard_passthrough_core_reply(event, event_ref=event_ref, channel=channel)
                return
            suppress_default_reply(event)
            if failure.code == "private_access_dialogue_denied":
                # Only this failed preparation owns the refused context; never
                # let a concurrent event's notice or cooldown stand in for it.
                await self.staging.refuse_core_reply(event, getattr(admission, "refusal", None))
            self._record_no_reply(event, failure.code, origin_key=origin_key,
                                  channel=channel, event_ref=event_ref, stage="admission",
                                  turn=event_ref, code=failure.code)
            logger.warning("[CompanionV2] 核心回复未获准 event_ref=%s code=%s",
                           event_ref, failure.code)
            return

        prepared = dict(admission.unwrap())
        prepared["event_ref"] = event_ref
        prepared["origin_key"] = origin_key
        prepared["channel"] = channel
        if debounced_entries is not None and len(debounced_entries) > 1:
            prepared["debounced_inputs"] = merged_input_sequence(debounced_entries)
            prepared["debounced_message_count"] = len(debounced_entries)
            early_merged_ids = tuple(
                eid for item in debounced_entries
                if item and (eid := self._event_platform_message_id(
                    item[0],
                    fallback=(prepared.get("event_id") if item[0] is event else None),
                ))
            )
            if early_merged_ids:
                prepared["merged_event_ids"] = early_merged_ids
        if group_owner_entries is not None and len(group_owner_entries) > 1:
            prepared["debounced_inputs"] = merged_input_sequence(group_owner_entries)
            prepared["debounced_message_count"] = len(group_owner_entries)
        if group_burst_context:
            prepared["group_burst_context"] = group_burst_context
        if group_admission is not None:
            prepared["group_admission"] = dict(group_admission)
        application = getattr(getattr(self.staging, "session", None), "application", None)
        handoff_to_llm = False
        try:
            decision = await prepare_core_reply_decision(event, prepared, application=application, now=self.staging.now)
            closing = {"suppress_reply": False, "action": "reply", "reason": "not_private"}
            private_silent = False
            if channel == "private":
                context_key = getattr(prepared.get("context"), "key", None)
                if private_assessment is not None and private_assessment.context_key != context_key:
                    private_assessment = None
                try:
                    if private_assessment is None or private_assessment.closing is None:
                        closing = await prepare_private_closing_decision_async(
                            event, prepared, application=application, now=self.staging.now)
                    else:
                        closing = private_assessment.closing
                        prepared["private_closing"] = closing
                        if closing.get("instruction"):
                            prepared["prompt_instruction"] = (
                                str(prepared.get("prompt_instruction") or "") + "\n\n" + closing["instruction"]
                            ).strip()
                    if (not closing.get("suppress_reply") and closing.get("categories")
                            and closing.get("status") == "ok"):
                        from companion_v2.conversation.private_closing import CLOSING_TAG_INSTRUCTION
                        prepared["prompt_instruction"] = (
                            str(prepared.get("prompt_instruction") or "") + "\n\n" + CLOSING_TAG_INSTRUCTION
                        ).strip()
                except Exception as error:
                    logger.warning("[CompanionV2] 私聊收尾判断暂不可用，继续核心回复 event_ref=%s error_type=%s",
                                   event_ref, type(error).__name__)
                if private_assessment is not None and not closing.get("suppress_reply"):
                    action, reason = private_assessment.action, private_assessment.reason
                    if action == "silent":
                        private_silent = self._private_reply_decider().allow_silent(
                            context_key, max_per_hour=private_decision_settings.max_silent_per_hour)
                        if not private_silent:
                            action, reason = "reply", "silence_limit"
                    elif action == "wait":
                        action, reason = "reply", "wait_ended"
                    log_private_reply_decision(event_ref, action, reason)
                decider = getattr(self, "_private_reply_decision", None)
                if decider is not None and not private_silent and not closing.get("suppress_reply"):
                    decider.note_reply(context_key)
                try:
                    model_tag_note = await asyncio.to_thread(
                        self._harassment_guard().model_tag_instruction, self.staging.runtime,
                    )
                    if model_tag_note:
                        prepared["prompt_instruction"] = (
                            str(prepared.get("prompt_instruction") or "") + "\n\n" + model_tag_note
                        ).strip()
                except Exception:
                    pass
            suppress_reply = bool(
                (decision.get("suppress_reply") and not prepared.get("steering_rerun"))
                or closing.get("suppress_reply")
                or private_silent
            )

            if (channel == "group" and group_admission is not None and group_admission.get("reason") == "repeat"
                    and not suppress_reply):
                suppress_default_reply(event)
                if not self._skip_session_directory_for_event(prepared, event):
                    self._observe_session(event)
                try:
                    result = await self.staging.receive_group_repeat(event, group_admission, prepared=prepared)
                    if result.failure is not None:
                        self._record_no_reply(event, result.failure.code, origin_key=origin_key,
                                              channel=channel, event_ref=event_ref, stage="repeat", turn=event_ref)
                    else:
                        outcome = result.unwrap()
                        logger.debug("[CompanionV2] 群复读判定 event_ref=%s action=%s state=%s reason=%s",
                                     event_ref, outcome.get("action"), outcome.get("state"), outcome.get("reason"))
                except Exception as error:
                    logger.warning("[CompanionV2] 群复读处理异常 event_ref=%s error_type=%s",
                                   event_ref, type(error).__name__)
                    self._record_no_reply(event, "group_repeat_failed", origin_key=origin_key,
                                          channel=channel, event_ref=event_ref, stage="repeat", turn=event_ref)
                finally:
                    self._observe_core_phase(prepared, "completed")
                return

            if channel == "group" and isinstance(prepared, dict):
                from .astrbot_host.settings import read_group_max_tool_steps
                plugin_config = getattr(self, "config", None)
                if not isinstance(plugin_config, dict):
                    plugin_config = getattr(getattr(self, "staging", None), "config", None)
                prepared["group_max_tool_steps"] = read_group_max_tool_steps(plugin_config)
                runtime_cfg = plugin_config.get("runtime", {}) if isinstance(plugin_config, dict) else {}
                if isinstance(runtime_cfg, dict):
                    if runtime_cfg.get("group_tool_discovery_enabled") is True:
                        prepared["group_tool_discovery_enabled"] = True
                    if runtime_cfg.get("post_reply_sticker_enabled") is True:
                        sticker_cfg = {"post_reply_sticker_enabled": True}
                        for key in (
                            "post_reply_sticker_min_score",
                            "post_reply_sticker_probability",
                            "post_reply_sticker_placement_mode",
                            "post_reply_sticker_context_borrow_enabled",
                            "post_reply_sticker_aesthetic_gate_enabled",
                            "post_reply_sticker_aesthetic_min_alignment",
                        ):
                            if key in runtime_cfg:
                                sticker_cfg[key] = runtime_cfg[key]
                        prepared["post_reply_sticker_settings"] = sticker_cfg
                    if runtime_cfg.get("group_banter_fast_path_enabled") is True:
                        banter_cfg = {"group_banter_fast_path_enabled": True}
                        for key in (
                            "group_banter_fast_path_provider_id",
                            "group_banter_fast_path_thinking_mode",
                            "group_banter_fast_path_max_turns",
                        ):
                            if key in runtime_cfg:
                                banter_cfg[key] = runtime_cfg[key]
                        prepared["group_banter_fast_path_config"] = banter_cfg
            delivery_callbacks = self._core_reply_delivery_callbacks(event, prepared, target=target)
            prepare_core_reply_event(
                event, prepared, owner=self._core_reply_owner_token(),
                **delivery_callbacks)
            observer = None
            if not self._skip_group_observation_for_prepared(prepared, event):
                observer = getattr(getattr(self.staging, "session", None), "core_reply_observations", None)
                media = getattr(observer, "media", None)
                if callable(media):
                    try:
                        media(event, prepared, collection_only=True)
                    except TypeError:
                        try:
                            media(event, prepared)
                        except Exception:
                            pass
                    except Exception:
                        pass
            if (
                channel == "group"
                and group_admission is not None
                and not self._skip_group_observation_for_prepared(prepared, event)
            ):
                application = getattr(getattr(self.staging, "session", None), "application", None)
                participation = getattr(getattr(application, "tools", None), "group_participation", None)
                if participation is not None:
                    prepare_core_reply_tracking(
                        event, prepared, admission=participation.admission, now=self.staging.now,
                        reason=group_admission.get("reason", ""), mentioned=group_admission.get("mentioned", False),
                        submit=delivery_callbacks.get("media_submit"))
            prepare_core_reply_segmentation(event)
            if not self._skip_session_directory_for_event(prepared, event):
                self._observe_session(event)
            if suppress_reply:
                self._finish_private_followup_event(event, reason="suppressed")
                self._finish_private_turn_lifecycle(event)
                suppress_default_reply(event)
                if decision.get("suppress_reply"):
                    action = decision["applied_decision"]["action"]
                    observe_core_group_participation(event, {
                        "mode": "skip", "reason": "Laya 判断本轮行动为 " + action,
                        "act": "", "signature": "", "source": "laya", "decision_action": action,
                        "wait_until": (decision.get("wait_watch") or {}).get("wake_at")})
                    reason_code, stage = "laya_" + action, "decision"
                elif private_silent:
                    reason_code, stage = "private_reply_decision_silent", "decision"
                else:
                    action = str(closing.get("action") or "silent")
                    reason_code = "private_closing_" + str(closing.get("reason") or "closing")
                    stage = "closing"
                finish_core_reply_tracking(event)
                observe_core_reply_suppressed(event, prepared, application=application,
                    submit=getattr(observer, "submit", None), now=self.staging.now)
                self._observe_core_phase(prepared, "completed")
                if not self._skip_group_observation_for_prepared(prepared, event):
                    self._record_no_reply(event, reason_code, origin_key=origin_key,
                        channel=channel, event_ref=event_ref, stage=stage, turn=prepared.get("turn_id"), expected=private_silent)
                restore_core_reply_event(event)
                if decision.get("suppress_reply"):
                    if channel == "group" and action == "silent" and not prepared.get("debounced_inputs"):
                        self._record_silent_group_bare_image(
                            event, group_target=group_target, group_sender=group_sender, prepared=prepared,
                        )
                    logger.info("[CompanionV2] Laya 决策跳过主模型 event_ref=%s turn_id=%s action=%s wait_scheduled=%s",
                                event_ref, prepared.get("turn_id"), action, bool(decision.get("wait_scheduled")))
                elif not private_silent:
                    logger.info("[CompanionV2] 私聊收尾判断跳过主模型 event_ref=%s turn_id=%s action=%s reason=%s",
                                event_ref, prepared.get("turn_id"), action, closing.get("reason"))
                return
            prepare_core_reply_streaming_boundary(event)
            if channel == "group":
                self._core_reply_followup_guard().record_group_turn(event)
            if (channel == "group"
                    and (prepared.get("group_trigger") or {}).get("bare_mention")
                    and not str(getattr(event, "message_str", "") or "").strip()):
                # AstrBot's aiocqhttp adapter strips the leading self-@ from
                # message_str; keep event.message_str clean via an explicit
                # conversation-bound request so _apply_kb() never embeds
                # "<提及自己>", falling back only if no session conversation can be bound.
                if not await prepare_bare_mention_request(
                        event, native_context=getattr(self.staging, "context", None)):
                    event.message_str = SELF_MENTION
                    if getattr(event, "message_obj", None) is not None:
                        event.message_obj.message_str = SELF_MENTION
            if get_parsed_forwards(event) is not None:
                if (not str(getattr(event, "message_str", "") or "").strip()
                        and not event_has_media_or_reply(event)):
                    if not await prepare_forward_only_request(
                            event, native_context=getattr(self.staging, "context", None)):
                        event.message_str = "[合并转发聊天记录]"
                        if getattr(event, "message_obj", None) is not None:
                            event.message_obj.message_str = "[合并转发聊天记录]"
                claim_core_reply_forward_injection(event)
            if is_soft_barge_in_aborted(event):
                self._cleanup_captured_core_followup(
                    event, prepared, event_ref=event_ref, channel=channel, reason="soft_barge_in")
                suppress_default_reply(event)
                return
            defer_text_behind_active = False
            if channel == "private" and not event_requires_media_serialization(event):
                guard = self._core_reply_followup_guard()
                if guard.has_active_turn(event):
                    lifecycle = self._private_turn_lifecycle()
                    active_turn = lifecycle.active_for(event, target_key=target_key or "")
                    if (active_turn is None
                            or getattr(active_turn.stage, "value", active_turn.stage) == TurnStage.DELIVERED.value):
                        active_text = active_turn.combined_text if active_turn is not None else ""
                        followup_cls = await guard.classify_text_followup(
                            event,
                            active_turn_text=active_text,
                            laya_service=self._laya_service_for_event(event),
                        )
                        if followup_cls.get("should_ignore_ack"):
                            self._cleanup_captured_core_followup(
                                event, prepared, event_ref=event_ref, channel=channel,
                                reason="followup_closing_ack")
                            suppress_default_reply(event)
                            self._record_no_reply(
                                event, "private_followup_closing_ack", origin_key=origin_key,
                                channel=channel, event_ref=event_ref, stage="admission",
                                turn=prepared.get("turn_id") or event_ref, expected=False)
                            logger.info(
                                "[CompanionV2] 投递期追发判定为纯收尾应声，静默跳过 event_ref=%s",
                                event_ref)
                            return
                        if followup_cls.get("should_defer"):
                            defer_text_behind_active = True
                            logger.info(
                                "[CompanionV2] 投递期追发判定为新话题，排在当前轮次之后 event_ref=%s",
                                event_ref)
            guard_outcome = await self._enter_core_reply_followup_guard(
                event, event_ref=event_ref, channel=channel, prepared=prepared,
                defer_text_behind_active=defer_text_behind_active)
            guard_reason = guard_outcome.get("reason")
            skipped_reasons = {"closed", "multitarget_batched", "recalled", "duplicate_image_ref",
                               "folded_into_queued_waiter", "stale_followup_expired", *SUPERSEDED_GROUP_REASONS}
            if guard_reason == "stopped" or guard_reason in skipped_reasons:
                if guard_reason in skipped_reasons:
                    suppress_default_reply(event)
                if guard_reason == "recalled":
                    suppress_recalled_turn_history(event)
                cleanup_reason = (
                    "wait_stopped" if guard_reason == "stopped"
                    else "wait_closed" if guard_reason == "closed"
                    else guard_reason
                )
                self._cleanup_captured_core_followup(
                    event, prepared, event_ref=event_ref, channel=channel, reason=cleanup_reason)
                return
            if guard_reason == "multitarget_batch":
                register_active_core_reply(event, prepared)
            if application is not None:
                try:
                    from .astrbot_host.core_reply_media import repair_quoted_images_for_core_llm
                    await repair_quoted_images_for_core_llm(
                        event,
                        prepared,
                        application=application,
                        native_context=getattr(self.staging, "context", None),
                    )
                except Exception as error:
                    logger.debug("[CompanionV2] 引用图自愈补齐跳过 event_ref=%s error_type=%s",
                                 event_ref, type(error).__name__)
            core_state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            is_stopped = getattr(event, "is_stopped", None)
            if ((callable(is_stopped) and is_stopped())
                    or is_soft_barge_in_aborted(event)
                    or (isinstance(core_state, dict) and (
                        core_state.get("recall_aborted") or core_state.get("silent_suppressed")))
                    or self._is_prepared_recalled_silenced(event, prepared, entries=debounced_entries)):
                if is_soft_barge_in_aborted(event):
                    self._cleanup_captured_core_followup(
                        event, prepared, event_ref=event_ref, channel=channel, reason="soft_barge_in")
                    suppress_recalled_turn_history(event)
                    return
                suppress_recalled_turn_history(event)
                self._finish_private_followup_event(event, reason="recall_before_handoff")
                self._finish_private_turn_lifecycle(event)
                finish_core_reply_tracking(event, log_completion=False)
                self._observe_core_phase(prepared, "completed")
                self._record_no_reply(
                    event, "message_withdrawn", origin_key=origin_key,
                    channel=channel, event_ref=event_ref, stage="admission",
                    turn=prepared.get("turn_id") or event_ref, code="message_withdrawn",
                )
                restore_core_reply_event(event)
                logger.info("[CompanionV2] 交接前检测到撤回，跳过核心管线与后续合并窗口 event_ref=%s", event_ref)
                return
            event.is_wake = True
            event.is_at_or_wake_command = True
            if (channel == "private" and not guard_outcome.get("had_active_turn")
                    and event_will_enter_astrbot_llm(event)
                    and (can_start_followup or (not can_coalesce and str(prepared.get("text") or "").strip()))):
                if self._private_reply_followups().active_for_event(event) is None:
                    entries = (debounced_entries if debounced_entries is not None else
                               ((event, str(prepared.get("text") or event.message_str or ""),
                                 getattr(event, "created_at", None)),))
                    if not any(len(entry) >= 2 and str(entry[1]).strip() for entry in entries) and not debounced_attachments:
                        entries = ((event, str(prepared.get("text") or event.message_str or "[合并转发聊天记录]"),
                                    getattr(event, "created_at", None)),)
                    resolved_target_key = target_key or getattr(target, "target_id", "")
                    self._private_reply_followups().start(
                        resolved_target_key, event, event_ref, entries,
                        attachments=debounced_attachments,
                        allow_empty=bool(debounced_attachments or event_has_forward or (get_parsed_forwards(event) is not None)),
                        allow_media_fold=debounce_active_for_turn,
                    )
                    if self._private_turn_lifecycle().active_for(event, target_key=resolved_target_key) is None:
                        self._private_turn_lifecycle().begin_preparing(
                            event, target_key=resolved_target_key, event_ref=event_ref,
                            entries=entries, attachments=debounced_attachments,
                            rollback_count=debounced_rollback_count,
                            rollback_enabled=debounce_active_for_turn,
                            prewarm_bundle=prewarm_bundle,
                        )
                else:
                    prev_debounced_count = len(debounced_entries or ())
                    debounced_entries = self._drain_pre_handoff_private_followups(
                        event, prepared, debounced_entries,
                    )
                    if application is not None and len(debounced_entries or ()) > prev_debounced_count:
                        try:
                            from .astrbot_host.core_reply_media import repair_quoted_images_for_core_llm
                            await repair_quoted_images_for_core_llm(
                                event,
                                prepared,
                                application=application,
                                native_context=getattr(self.staging, "context", None),
                            )
                        except Exception as error:
                            logger.debug("[CompanionV2] 准备期追发引用图补齐跳过 event_ref=%s error_type=%s",
                                         event_ref, type(error).__name__)
                if isinstance(core_state, dict):
                    core_state["_core_handoff_complete"] = True
            elif channel == "private":
                # A turn running concurrently behind an active turn should not keep a fold window open.
                self._finish_private_followup_event(event, reason="concurrent_turn")
            if (application is not None
                    and not guard_outcome.get("had_active_turn")
                    and event_will_enter_astrbot_llm(event)):
                try:
                    await sync_proactive_history_before_turn(
                        event,
                        prepared,
                        native_context=getattr(self.staging, "context", None),
                        application=application,
                    )
                except Exception as error:
                    logger.debug(
                        "[CompanionV2] 轮前主动消息历史预同步跳过 event_ref=%s error_type=%s",
                        event_ref, type(error).__name__,
                    )
            handoff_to_llm = True
        except asyncio.CancelledError:
            reason = "soft_barge_in" if is_soft_barge_in_aborted(event) else "prepare_cancelled"
            self._cleanup_captured_core_followup(
                event, prepared, event_ref=event_ref, channel=channel, reason=reason)
            unregister_active_core_reply(event)
            if is_soft_barge_in_aborted(event):
                suppress_default_reply(event)
                suppress_recalled_turn_history(event)
            raise
        finally:
            if not handoff_to_llm:
                session = getattr(self.staging, "session", None)
                rel = getattr(session, "release_ephemeral_turn_for_prepared", None)
                if callable(rel) and isinstance(prepared, dict):
                    rel(prepared)
                from .astrbot_host.core_reply_steering import finish_steering_turn
                finish_steering_turn(
                    event,
                    coordinator=getattr(session, "reply_steering", None),
                )
        logger.info("[CompanionV2] 交由 AstrBot 核心回复管线 event_ref=%s channel=%s",
                    event_ref, channel)
        if channel == "private" and callable(getattr(event, "is_stopped", None)) and event_will_enter_astrbot_llm(event):
            self._watch_core_handoff_delay(event, event_ref)

    def _video_fusion(self):
        fusion = getattr(self, "_video_fusion_service", None)
        if fusion is None:
            from .astrbot_host.video.fusion import VideoFusionService

            fusion = VideoFusionService()
            self._video_fusion_service = fusion
        return fusion

    async def _route_core_video_to_image_provider(self, event):
        from .astrbot_host.core_reply_perception import event_has_video
        from .astrbot_host.core_reply_video_sources import key_from_context, peek
        from companion_v2.conversation.media.understanding import media_scope_enabled

        state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        prepared = state.get("prepared") if isinstance(state, dict) else None
        context = prepared.get("context") if isinstance(prepared, Mapping) else None
        scope = getattr(context, "scope", None)
        if getattr(getattr(scope, "kind", None), "value", None) not in ("private", "group"):
            return
        has_remembered_video = bool(peek(key_from_context(context)))
        if not has_remembered_video and not event_has_video(event, include_quoted=True):
            return
        application = getattr(getattr(self.staging, "session", None), "application", None)
        settings = self._video_understanding_settings(application, context)
        if settings.get("video_understanding_enabled") is not True or not media_scope_enabled(
                settings, "video_understanding", scope):
            return
        include_quoted = bool(settings.get("video_understanding_quoted_enabled", True))
        if not include_quoted and not has_remembered_video and not event_has_video(event, include_quoted=False):
            return
        native = getattr(self.staging, "context", None)
        if native is None:
            return
        all_providers = getattr(native, "get_all_providers", None)
        config_getter = getattr(native, "get_config", None)
        if not all(callable(method) for method in (all_providers, config_getter)):
            return
        from .astrbot_host.astrbot_compat import fallback_chat_provider_ids
        from .astrbot_host.live_provider_catalog import get_live_provider, provider_supports_modality

        selected = event.get_extra("selected_provider")
        current = get_live_provider(native, selected, kind="text") if isinstance(selected, str) and selected else None
        if current is None:
            resolver = getattr(native, "get_using_provider_async", None)
            if callable(resolver):
                current = await resolver(umo=getattr(event, "unified_msg_origin", None))
        if current is not None and provider_supports_modality(current, "image"):
            return
        host_config = config_getter(umo=getattr(event, "unified_msg_origin", None))
        host_config = host_config if isinstance(host_config, Mapping) else {}
        provider_settings = host_config.get("provider_settings", {})
        preferred = provider_settings.get("default_image_caption_provider_id", "") if isinstance(provider_settings, Mapping) else ""
        _, fallbacks = fallback_chat_provider_ids(host_config)
        candidate_ids = (preferred, *(fallbacks if isinstance(fallbacks, (list, tuple)) else ()))
        loaded = all_providers()
        for provider_id in candidate_ids:
            candidate = (get_live_provider(native, provider_id, kind="text")
                         if isinstance(provider_id, str) and provider_id else None)
            if candidate is not None and candidate in loaded and provider_supports_modality(candidate, "image"):
                event.set_extra("selected_provider", provider_id)
                logger.info("[CompanionV2] 本轮视频切换到视觉模型 event_ref=%s provider=%s",
                            prepared.get("event_ref"), provider_id)
                return
        logger.warning("[CompanionV2] 本轮视频没有可用的图片输入模型 event_ref=%s",
                       prepared.get("event_ref"))

    async def _route_core_peak_provider(self, event):
        """Apply a saved time-window replacement to this core reply only.

        The core reads ``selected_provider`` from the event before resolving the
        provider, so a peak rule can switch this turn's model without rewriting
        the session's saved model (or whatever the dashboard selected).
        """
        if event.get_extra("selected_provider"):
            # Video routing already chose a vision provider for this turn.
            return
        state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        prepared = state.get("prepared") if isinstance(state, dict) else None
        if not isinstance(prepared, Mapping):
            return
        context = prepared.get("context")
        application = getattr(getattr(self.staging, "session", None), "application", None)
        if context is None or application is None:
            return
        if not hasattr(context, "scope") or not hasattr(context, "actor"):
            return
        from companion_v2.configuration.models import ConfigLayer, ConfigTarget
        from companion_v2.model_gateway.replacement_rules import checked_rules, match_route, replacement_applies_to_task
        at = application.tasks.now()
        target = ConfigTarget(context.scope.installation_id, ConfigLayer.WINDOW,
                              context.role_binding.role, context.scope)
        snapshot = application.configuration.read(context.actor, target=target,
            group_id="model.conversation.reply", observed_at=at)
        if not snapshot.is_success:
            return
        snapshot = snapshot.unwrap()
        values = {name.rsplit(".", 1)[1]: item.value for name, item in snapshot.fields.items()}
        if not replacement_applies_to_task(values.get("replacement_scope", "all"), "conversation.reply"):
            return
        try:
            rules = checked_rules(values.get("replacement_rules", "[]"))
        except ValueError:
            return
        match = match_route(rules, str(prepared.get("text") or ""), at)
        if match is None or not match.provider_id:
            return
        native = getattr(self.staging, "context", None)
        getter = getattr(native, "get_provider_by_id", None)
        provider = getter(match.provider_id) if callable(getter) else None
        if provider is None:
            logger.warning("[CompanionV2] 时段替换的 Provider 不可用 event_ref=%s provider=%s",
                           prepared.get("event_ref"), match.provider_id)
            return
        event.set_extra("selected_provider", match.provider_id)
        logger.info("[CompanionV2] 时段替换对话模型 event_ref=%s provider=%s rule=%s reason=%s",
                    prepared.get("event_ref"), match.provider_id, match.rule_id, match.reason)

    @filter.on_waiting_llm_request(priority=-1000000)
    async def observe_companion_core_waiting_llm_request(self, event: AstrMessageEvent):
        if _is_host_wakeup_event(event):
            self._install_host_wakeup_protocol_floor(event)
            return
        if event.get_extra(CORE_REPLY_CONTEXT_EXTRA) is None:
            from .astrbot_host.protocol_floor_guard import install_unmanaged_protocol_floor
            install_unmanaged_protocol_floor(event)
        from .astrbot_host.group_scope_resolver import get_frozen_group_decision
        from .astrbot_host.qq_pre_reply_reaction import apply_pre_reply_reaction

        observe_core_waiting_llm_request(event, now=self.staging.now)
        application = getattr(getattr(self.staging, "session", None), "application", None)
        claimed = event.get_extra(CORE_REPLY_CONTEXT_EXTRA) is not None
        frozen_group_decision = get_frozen_group_decision(event)
        if (
            not claimed
            or frozen_group_decision is None
            or not frozen_group_decision.claim_turn
            or frozen_group_decision.allow_reactions_and_stickers
        ):
            await apply_pre_reply_reaction(event, config=getattr(self, "config", {}),
                                           core_extra_key=CORE_REPLY_CONTEXT_EXTRA,
                                           laya_service=self._laya_service_for_event(event),
                                           semantic_service=getattr(application, "semantics", None))
        try:
            await self._route_core_video_to_image_provider(event)
        except Exception as error:
            logger.warning("[CompanionV2] 视频视觉路由暂不可用 error_type=%s", type(error).__name__)
        try:
            await self._route_core_peak_provider(event)
        except Exception as error:
            logger.warning("[CompanionV2] 时段替换暂不可用 error_type=%s", type(error).__name__, exc_info=True)

    @filter.on_llm_request(priority=250000)
    async def prepare_companion_core_request(self, event: AstrMessageEvent, req):
        if _is_host_wakeup_event(event):
            self._install_host_wakeup_protocol_floor(event)
            return
        # The built-in empty-mention handler can reach this hook before companion intake.
        native_bare_mention = prefer_group_mention_continuation(event, req)
        # Never mutate req.contexts in place here: AstrBot 4.30's
        # ConversationHistoryObserver treats any in-place history rewrite as
        # context.rebased(origin="plugin"), which rewrites persisted history and
        # breaks KV-cache prefixes. Outbound history legality is enforced via
        # read-only wire projection in on_agent_begin (install_core_reply_wire_projection).
        state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        if not isinstance(state, dict):
            from .astrbot_host.protocol_floor_guard import install_unmanaged_protocol_floor
            install_unmanaged_protocol_floor(event)
            if native_bare_mention:
                try:
                    await self._attach_native_bare_mention_image(event, req)
                except Exception as error:
                    logger.debug("[CompanionV2] 宿主单独提及的群图候选跳过 error_type=%s", type(error).__name__)
            prepare_native_host_request(self.staging, event, req)
            from .astrbot_host.qq_pre_reply_reaction import inject_pre_reply_reaction_turn_note
            inject_pre_reply_reaction_turn_note(event, req)
            return
        state["_core_request_seen"] = True
        from .astrbot_host.dsh.provenance import is_internal
        internal_report = is_internal(event)
        if not internal_report:
            if is_soft_barge_in_aborted(event) or is_steering_aborted(event):
                abort_reason = "soft_barge_in" if is_soft_barge_in_aborted(event) else "steering_aborted"
                self._cleanup_aborted_core_request(
                    event, state.get("prepared"), reason=abort_reason, req=req, suppress_history=True
                )
                return
            self._adopt_core_reply_delivery(event)
            # Drain follow-ups collected before on_llm_request while keeping the
            # window open until all async preparation gathers below complete.
            self._call_apply_private_follow_ups(event, req, close_window=False)
            try:
                await self._localize_event_followup_images(event, req)
            except asyncio.CancelledError:
                self._cleanup_cancelled_core_request(event, state, req)
                raise
        prepared = state.get("prepared")
        if isinstance(prepared, dict) and prepared.get("lightweight_presentation_only") is True:
            try:
                lw_auth = state.get("authorize")
                if callable(lw_auth):
                    try:
                        lw_auth_res = await lw_auth(prepared)
                    except Exception:
                        lw_auth_res = None
                    if lw_auth_res is None or getattr(lw_auth_res, "failure", None) is not None:
                        from .astrbot_host.core_reply_tool_guard import clear_managed_turn
                        from .astrbot_host.protocol_floor_guard import install_unmanaged_protocol_floor
                        freezer = getattr(self.staging, "freeze_unmanaged_group_decision", None)
                        if callable(freezer):
                            freezer(event)
                        else:
                            from .astrbot_host.group_scope_resolver import freeze_unmanaged_group_decision
                            freeze_unmanaged_group_decision(self.staging, event)
                        restore_core_reply_event(event)
                        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, None)
                        clear_managed_turn(event)
                        install_unmanaged_protocol_floor(event)
                        return
                state["_active_provider_request"] = req
                from .astrbot_host.core_reply_segmentation import segmentation_instruction
                seg_instruction = segmentation_instruction(event, request=req)
                if seg_instruction:
                    current_sp = getattr(req, "system_prompt", "") or ""
                    if seg_instruction not in current_sp:
                        req.system_prompt = (
                            f"{current_sp.rstrip()}\n\n{seg_instruction}"
                            if current_sp.strip() else seg_instruction
                        )
                    state["_lightweight_segmentation_instruction"] = seg_instruction
                inject_core_reply_prompt(event, req)
                inject_core_turn_notes(event, req)
                mark_core_reply_inflight(event)
                return
            except asyncio.CancelledError:
                restore_core_reply_event(event)
                raise
        if state.get("recall_aborted"):
            self._cleanup_aborted_core_request(
                event, prepared, reason="recall_aborted", req=req, suppress_history=True
            )
            return
        try:
            try:
                with measure_core_preparation(event, "request_authorization", now=self.staging.now):
                    target = self.staging.target_for_event(event)
                    result = await self.staging.authorize_core_reply(event, target, prepared)
            except Exception as error:
                result = None
                code = type(error).__name__
            else:
                code = result.failure.code if result.failure is not None else ""
            if result is None or result.failure is not None:
                event_ref = prepared.get("event_ref") if isinstance(prepared, dict) else None
                origin_key = prepared.get("origin_key") if isinstance(prepared, dict) else None
                channel = prepared.get("channel") if isinstance(prepared, dict) else None
                self._observe_core_phase(prepared, "failed")
                finish_core_reply_presence(event, force=True)
                finish_core_reply_tracking(event, log_completion=False)
                self._finish_private_followup_event(
                    event, reason=code or "authorization_denied")
                self._finish_private_turn_lifecycle(event)
                if code not in SILENT_SEND_DENIAL_CODES:
                    self._record_no_reply(event, "core_reply_authorization_changed", origin_key=origin_key,
                                          channel=channel, event_ref=event_ref, stage="model_request",
                                          turn=event_ref, code=code or "authorization_denied")
                else:
                    logger.info("[CompanionV2] 核心回复请求前静默跳过 event_ref=%s code=%s",
                                event_ref, code)
                # Mid-turn revocation of admin_full_companion intentionally stops the
                # partially prepared turn via suppress_recalled_turn_history rather
                # than falling through to an unmanaged reply, while still installing
                # the unmanaged protocol floor as defense-in-depth.
                suppress_recalled_turn_history(event, req=req)
                restore_core_reply_event(event)
                if code == "host_group_target_required":
                    from .astrbot_host.core_reply_tool_guard import clear_managed_turn
                    from .astrbot_host.protocol_floor_guard import install_unmanaged_protocol_floor
                    freezer = getattr(self.staging, "freeze_unmanaged_group_decision", None)
                    if callable(freezer):
                        freezer(event)
                    else:
                        from .astrbot_host.group_scope_resolver import freeze_unmanaged_group_decision
                        freeze_unmanaged_group_decision(self.staging, event)
                    event.set_extra(CORE_REPLY_CONTEXT_EXTRA, None)
                    clear_managed_turn(event)
                    install_unmanaged_protocol_floor(event)
                return
            state["_active_provider_request"] = req
            with measure_core_preparation(event, "prompt_injection", now=self.staging.now):
                inject_core_reply_perception_policy(event, req)
                inject_core_reply_prompt(event, req)
            mark_core_reply_inflight(event)
            application = getattr(getattr(self.staging, "session", None), "application", None)
            observer = getattr(getattr(self.staging, "session", None), "core_reply_observations", None)
            if not internal_report:
                self._observe_core_phase(prepared, "running")
                classify_functional_command(event, channel=str(prepared.get("channel") or ""), own_module=__name__)
                if application is not None and prepared.get("channel") == "group":
                    try:
                        await self._consume_group_bare_image_candidate(event, prepared, application=application)
                    except Exception as error:
                        logger.debug("[CompanionV2] 群聊近期裸图候选核验跳过 error_type=%s", type(error).__name__)
            # Stage 1: Concurrent read-only / non-mutating IO prefetch (no req/state writes,
            # no 300ms tool skip timeout, no detached orphan tasks).
            with measure_core_preparation(event, "parallel_prefetch", now=self.staging.now):
                prefetched = await prefetch_core_reply_hotpath_io(
                    event,
                    req,
                    prepared,
                    application=application,
                    native_context=getattr(self.staging, "context", None),
                    now=self.staging.now,
                    cache=state,
                    internal_report=internal_report,
                    dsh_service=getattr(self, "_dsh_tasks", None),
                )
            # Stage 2: Strictly serial, deterministic Apply preserving original block order
            # and KV-cache prefix byte identity across turns.
            try:
                await attach_v2_relationship_authority_async(
                    event, req, prepared, application=application, now=self.staging.now, cache=state,
                    prefetched_profile=unwrap_prefetch(prefetched.relationship),
                )
            except Exception as error:
                logger.warning("[CompanionV2] 关系权威桥接暂不可用，继续回复 error_type=%s",
                               type(error).__name__)
            if internal_report:
                await prepare_and_inject_core_reply_forwards(event, req, prepared=prepared)
                try:
                    await inject_core_reply_perception_context(
                        event, req, native_context=getattr(self.staging, "context", None),
                        application=application,
                        prefetched=resolve_perception_prefetch(prefetched, prepared=prepared, req=req),
                    )
                except Exception as error:
                    logger.warning("[CompanionV2] DSH 汇报背景暂不可用 error_type=%s", type(error).__name__)
                return
            if application is not None:
                try:
                    with measure_core_preparation(event, "tool_injection", now=self.staging.now):
                        await inject_core_reply_tools_async(
                            event, req, application=application,
                            prefetched=unwrap_prefetch(prefetched.tools),
                        )
                except Exception as error:
                    logger.warning("[CompanionV2] V2 工具暂不可用，保留 AstrBot 核心工具 error_type=%s",
                                   type(error).__name__)
            prepare_native_host_request(self.staging, event, req)
            try:
                with measure_core_preparation(event, "passive_cadence", now=self.staging.now):
                    await prepare_core_reply_passive_cadence(
                        event, req, application=application, now=self.staging.now,
                        prefetched=unwrap_prefetch(prefetched.passive_cadence),
                    )
            except Exception as error:
                logger.warning("[CompanionV2] 日常防单调节奏检测暂不可用，继续回复 error_type=%s",
                               type(error).__name__)
            if prepared.get("channel") == "group":
                try:
                    with measure_core_preparation(event, "group_turn_notes", now=self.staging.now):
                        await prepare_group_turn_notes(
                            event, prepared, application=application, now=self.staging.now,
                            prefetched=unwrap_prefetch(prefetched.group_turn_notes),
                        )
                except Exception as error:
                    logger.warning("[CompanionV2] 群聊轮次语境提醒暂不可用 error_type=%s", type(error).__name__)
                from .astrbot_host.group_debounce import RECENT_BARE_IMAGE_EXTRA
                if event.get_extra(RECENT_BARE_IMAGE_EXTRA):
                    try:
                        await self._attach_group_bare_image(event, req, prepared, application)
                    except Exception as error:
                        logger.debug("[CompanionV2] 群聊近期裸图候选注入跳过 error_type=%s", type(error).__name__)
                if application is not None and not self._skip_group_observation_for_prepared(prepared, event):
                    try:
                        from .astrbot_host.group_vision_runtime import (
                            attach_recent_unquoted_group_images_to_request,
                            emit_companion_image_observations,
                        )
                        from companion_v2.conversation.participation import group_participation_settings
                        ctx = prepared.get("context")
                        ev_id = str(prepared.get("event_id") or "")
                        gp_vision_settings = (
                            await asyncio.to_thread(group_participation_settings, application.runtime, ctx)
                            if ctx is not None
                            else {}
                        )
                        if gp_vision_settings.get("group_vision_caption_mode", "off") != "off":
                            self._ensure_vision_cep_bridge(application)
                            unquoted_assets = await attach_recent_unquoted_group_images_to_request(
                                application,
                                ctx,
                                event,
                                req,
                                at=self.staging.now(),
                                exclude_message_ids=(ev_id,) if ev_id else (),
                            )
                            await emit_companion_image_observations(
                                application,
                                ctx,
                                event,
                                req,
                                extra_assets=unquoted_assets,
                                settings=gp_vision_settings,
                                native_context=getattr(self.staging, "context", None),
                                controller=self.staging,
                            )
                    except Exception as error:
                        logger.debug("[CompanionV2] 群聊视觉观测与近期未引用图片桥接跳过 error_type=%s", type(error).__name__)
            inject_core_turn_notes(event, req)
            inject_functional_command_instruction(
                event, req, channel=str(prepared.get("channel") or ""), own_module=__name__,
                application=application,
                context=prepared.get("context") if isinstance(prepared, dict) else None)
            skip_group_obs = self._skip_group_observation_for_prepared(prepared, event)
            obs_submit = None if skip_group_obs else getattr(observer, "submit", None)
            with measure_core_preparation(event, "send_tool_injection", now=self.staging.now):
                inject_core_reply_send_tool(event, req, submit=obs_submit)
            # Refresh debounced inputs accumulated during async prep before perception reads them.
            self._call_apply_private_follow_ups(event, req, close_window=False)
            await self._localize_event_followup_images(event, req)
            try:
                with measure_core_preparation(event, "perception_injection", now=self.staging.now):
                    await inject_core_reply_perception_context(
                        event, req, native_context=getattr(self.staging, "context", None),
                        application=application,
                        prefetched=resolve_perception_prefetch(prefetched, prepared=prepared, req=req),
                    )
            except Exception as error:
                logger.warning("[CompanionV2] 核心回复感知信息暂不可用，继续回复 error_type=%s",
                               type(error).__name__)
            if (application is not None and not skip_group_obs and isinstance(prepared, dict)
                    and not is_soft_barge_in_aborted(event) and not is_steering_aborted(event)):
                try:
                    from .astrbot_host.core_reply_outbound import start_core_reply_rich_send_orchestrator
                    start_core_reply_rich_send_orchestrator(event, req, application=application)
                except Exception as error:
                    logger.debug("[CompanionV2] 并行富媒体编排器启动跳过 error_type=%s", type(error).__name__)
                try:
                    raw_fg_system = getattr(req, "system_prompt", None)
                    fg_system = raw_fg_system if isinstance(raw_fg_system, str) and raw_fg_system.strip() else ""
                    stable_inst = prepared.get("stable_prompt_instruction")
                    if isinstance(stable_inst, str) and stable_inst.strip() and stable_inst.strip() not in fg_system:
                        fg_system = f"{fg_system.rstrip()}\n\n{stable_inst.strip()}" if fg_system else stable_inst.strip()
                    await application.proactive.record_foreground_prefix(
                        prepared.get("context"),
                        role_instruction=prepared.get("instruction"),
                        system_prompt=fg_system or prepared.get("instruction"),
                        submit=obs_submit,
                    )
                except Exception as error:
                    logger.debug("[CompanionV2] 前台缓存前缀记录跳过 error_type=%s", type(error).__name__)
            if is_soft_barge_in_aborted(event) or is_steering_aborted(event):
                abort_reason = "soft_barge_in" if is_soft_barge_in_aborted(event) else "steering_aborted"
                self._cleanup_aborted_core_request(
                    event, prepared, reason=abort_reason, req=req, suppress_history=True
                )
                return
            # Close and drain the follow-up window AFTER all async prep awaits and
            # strictly BEFORE inject_core_reply_forwards so forwards arriving or
            # recalled during preparation are accurately reflected in the request.
            self._call_apply_private_follow_ups(event, req, close_window=True)
            await self._localize_event_followup_images(event, req)
            await prepare_and_inject_core_reply_forwards(event, req, prepared=prepared)
            if application is not None and not skip_group_obs:
                try:
                    with measure_core_preparation(event, "telemetry_capture", now=self.staging.now):
                        prepare_core_reply_telemetry(event, req, application=application,
                            submit=obs_submit, now=self.staging.now)
                except Exception as error:
                    logger.warning("[CompanionV2] 核心回复统计暂不可用，继续回复 error_type=%s", type(error).__name__)
            from .astrbot_host.core_reply_perception import is_group_banter_zero_tool_mode
            if not is_group_banter_zero_tool_mode(event):
                from .astrbot_host.dsh.tools import inject_tools as inject_dsh_tools
                inject_dsh_tools(
                    getattr(self, "_dsh_tasks", None),
                    event,
                    req,
                    prefetched=unwrap_prefetch(prefetched.dsh_tools),
                )
                if getattr(getattr(event, "platform_meta", None), "name", None) == "discord":
                    from .astrbot_host.discord_reaction import inject_discord_reaction
                    inject_discord_reaction(event, req)
                from .astrbot_host.qq_emoji_react import inject_qq_emoji_react_tool
                inject_qq_emoji_react_tool(event, req, config=getattr(self, "config", None))
            from .astrbot_host.qq_pre_reply_reaction import inject_pre_reply_reaction_turn_note
            inject_pre_reply_reaction_turn_note(event, req)
            from .astrbot_host.core_reply_presentation import capture_core_reply_tool_names
            capture_core_reply_tool_names(event, req)
            lifecycle = getattr(self, "_private_turn_lifecycle_tracker", None)
            if lifecycle is not None:
                lifecycle.mark_llm_pre_first_token(event)
        except asyncio.CancelledError:
            self._cleanup_cancelled_core_request(event, state, req)
            raise

    def _cleanup_cancelled_core_request(self, event, state, req):
        interrupted = is_soft_barge_in_aborted(event)
        self._cleanup_aborted_core_request(
            event, state.get("prepared"), reason="soft_barge_in" if interrupted else "request_cancelled",
            req=req, suppress_history=bool(interrupted or state.get("recall_aborted")),
        )

    def _cleanup_aborted_core_request(
        self,
        event,
        prepared,
        *,
        reason: str,
        req=None,
        suppress_history: bool = True,
    ) -> None:
        """Release inflight, steering, ephemeral-lease, and event-wrap state on pre-LLM abort/cancel."""
        if isinstance(prepared, dict):
            self._observe_core_phase(prepared, "failed")
        finish_core_reply_presence(event, force=True)
        finish_core_reply_tracking(event, log_completion=False)
        self._finish_private_followup_event(event, reason=reason)
        self._finish_private_turn_lifecycle(event)
        if suppress_history:
            suppress_recalled_turn_history(event, req=req)
        restore_core_reply_event(event)

    @staticmethod
    def _append_core_reply_video_frames(parts, videos, *, start_number=1):
        from astrbot.core.agent.message import ImageURLPart, TextPart

        for number, video in enumerate(videos, start_number):
            parts.append(TextPart(text=(
                f"本轮视频 {number} 已按时间顺序抽取 {len(video.frames)} 帧画面。请根据这些画面回应；"
                "抽帧不等于看完整段视频，音轨未读取，不猜测帧间动作或声音。"
            )).mark_as_temp())
            for frame, descriptor in zip(video.frames, video.descriptor.frames):
                parts.append(TextPart(text=f"视频 {number}，抽样画面帧 {descriptor.index + 1}/{video.descriptor.frame_count}：")
                             .mark_as_temp())
                url = "data:image/png;base64," + base64.b64encode(frame.content).decode("ascii")
                parts.append(ImageURLPart(image_url=ImageURLPart.ImageURL(
                    url=url, id=f"companion-video-frame:{video.descriptor.position}:{descriptor.index}"
                )).mark_as_temp())

    @staticmethod
    async def _call_video_loader_with_budget(loader, target, *, maximum_bytes: int):
        """Pass ``maximum_bytes`` on the first call; fall back only for 1-arg test stubs."""
        try:
            return await loader(target, maximum_bytes=maximum_bytes)
        except TypeError as error:
            if "maximum_bytes" not in str(error) and "unexpected keyword" not in str(error):
                raise
            return await loader(target)

    async def _attach_core_reply_video_material(self, event, prepared, request, originals,
                                                application, context, settings, *,
                                                question="", fetch_errors=()):
        """Try visual video understanding (native Gemini / OpenAI relay + compression), then sample frames on failure."""
        from pathlib import Path
        import threading
        import time
        from astrbot.core.agent.message import TextPart
        from companion_v2.conversation.media.models import MAX_TURN_BYTES, MAX_TURN_FRAMES
        from companion_v2.conversation.media.video.models import (
            MAX_DECODE_FRAMES,
            MAX_DECODE_PIXELS,
            MAX_TURN_VIDEO_MS,
            MAX_VIDEOS,
            MAX_VIDEO_BYTES,
            MAX_VIDEO_MS,
        )
        from .astrbot_host.core_reply_perception import neutralize_video_placeholder
        from .astrbot_host.video.compressor import MAX_DATA_URI_BYTES
        from .astrbot_host.video.container import inspect_container
        from .astrbot_host.video.core_understanding import (
            select_native_video_routes, summarize_original_video)
        from .astrbot_host.video.decoder import (
            DEFAULT_FALLBACK_TOTAL_TIMEOUT_S, sample_fallback_video_frames)
        from .astrbot_host.video.loader import decode_video

        parts = getattr(request, "extra_user_content_parts", None)
        if not isinstance(parts, list) or (not originals and not fetch_errors) or len(originals) > MAX_VIDEOS:
            return

        routes = ()
        if event is not None:
            try:
                routes = select_native_video_routes(
                    application, getattr(self.staging, "context", None), context,
                    event, self.staging.now())
            except Exception as error:
                logger.warning("[CompanionV2] 原生视频路由暂不可用 error_type=%s", type(error).__name__)

        fusion = self._video_fusion()
        staged = []
        pending_frame_videos = []
        fallback_deadline = time.monotonic() + DEFAULT_FALLBACK_TOTAL_TIMEOUT_S
        native_count = 0

        for number, entry in enumerate(originals, 1):
            if len(entry) == 2:
                position, content = entry
                suffix, placeholder_obj = ".mp4", None
            else:
                position, content, suffix, placeholder_obj = entry
            ext = (Path(f"clip{suffix}").suffix or ".mp4").lower()
            if ext == ".ts":
                continue

            outcome = await fusion.analyze_video(
                content,
                suffix=ext,
                routes=routes,
                settings=settings,
                question=question,
                summarize_fn=summarize_original_video,
            )
            if outcome.status == "summary":
                staged.append(TextPart(text=(
                    f"<companion_video_native_summary>视频 {number} 的原视频理解转述"
                    "（模型直接读取整段视频，转述可能有误差；据此回应，不自行补造细节）：\n"
                    f"{outcome.text}\n</companion_video_native_summary>"
                )).mark_as_temp())
                if placeholder_obj is not None:
                    label = placeholder_obj.name or f"视频{number}"
                    neutralize_video_placeholder(
                        placeholder_obj.part,
                        f"[视频内容已由陪伴理解服务完成转述（文件名 {label}），请直接参考下方转述，无需再次读取原文件。]",
                    )
                native_count += 1
                continue

            if outcome.status == "rejected":
                staged.append(TextPart(text=(
                    f"<companion_video_notice>视频 {number} 未处理：{outcome.error_reason}</companion_video_notice>"
                )).mark_as_temp())
                if placeholder_obj is not None:
                    label = placeholder_obj.name or f"视频{number}"
                    err_code = getattr(outcome, "error_code", "")
                    if err_code == "host_video_limit" or (
                        not err_code
                        and any(token in outcome.error_reason for token in ("超过上限", "预算", "超限"))
                    ):
                        rejected_note = f"[视频 {label} 超出配置限制未发送：{outcome.error_reason}]"
                    else:
                        rejected_note = f"[视频 {label} 容器校验未通过，未发送：{outcome.error_reason}]"
                    neutralize_video_placeholder(placeholder_obj.part, rejected_note)
                continue

            decoded_video = None
            candidate = outcome.prepared_bytes or content
            if 0 < len(candidate) <= MAX_DATA_URI_BYTES:
                try:
                    movie = await asyncio.to_thread(
                        inspect_container,
                        candidate,
                        max_duration_ms=MAX_TURN_VIDEO_MS,
                        enforce_decode_budget=False,
                    )
                    movie_duration = getattr(movie, "duration_ms", 0)
                    movie_frames = getattr(movie, "frame_count", 0)
                    movie_width = getattr(movie, "width", 0)
                    movie_height = getattr(movie, "height", 0)
                    if movie_duration <= MAX_TURN_VIDEO_MS:
                        within_full_decode_budget = (
                            len(candidate) <= MAX_VIDEO_BYTES
                            and movie_duration <= MAX_VIDEO_MS
                            and movie_frames <= MAX_DECODE_FRAMES
                            and movie_width * movie_height * movie_frames <= MAX_DECODE_PIXELS
                        )
                        if within_full_decode_budget:
                            decoded_video = await decode_video(candidate, position)
                        else:
                            remaining_fallback_s = fallback_deadline - time.monotonic()
                            cancel_event = threading.Event()
                            try:
                                decoded_video = await asyncio.to_thread(
                                    sample_fallback_video_frames,
                                    candidate,
                                    position,
                                    max_bytes=MAX_DATA_URI_BYTES,
                                    max_duration_ms=MAX_TURN_VIDEO_MS,
                                    total_timeout_s=remaining_fallback_s,
                                    cancel_event=cancel_event,
                                )
                            except asyncio.CancelledError:
                                cancel_event.set()
                                raise
                except Exception as error:
                    logger.warning("[CompanionV2] 视频抽帧失败 event_ref=%s position=%s code=%s",
                                   prepared.get("event_ref"), position,
                                   getattr(error, "code", type(error).__name__))
            if decoded_video is not None:
                # Defer appending frame parts and neutralizing placeholders until
                # after turn frame/byte budget enforcement so evicted frames never
                # leave misleading "已提取关键帧" placeholders or orphan captions.
                pending_frame_videos.append((number, decoded_video, placeholder_obj))
                continue

            reason = outcome.error_reason or "视频无法读取或抽帧。"
            staged.append(TextPart(text=(
                f"<companion_video_notice>视频 {number} 理解降级：{reason}</companion_video_notice>"
            )).mark_as_temp())
            if placeholder_obj is not None:
                label = placeholder_obj.name or f"视频{number}"
                neutralize_video_placeholder(
                    placeholder_obj.part,
                    f"[视频 {label} 理解失败（{reason}），切勿猜测或编造视频内容。]",
                )

        for index, placeholder_obj, error_reason in fetch_errors:
            label = (getattr(placeholder_obj, "name", "") if placeholder_obj is not None else "") or f"视频{index}"
            staged.append(TextPart(text=(
                f"<companion_video_notice>视频 {label} 获取失败：{error_reason}</companion_video_notice>"
            )).mark_as_temp())
            if placeholder_obj is not None:
                neutralize_video_placeholder(
                    placeholder_obj.part,
                    f"[视频 {label} 暂无法读取（{error_reason}），请如实告知对方。]",
                )

        total_frame_count = sum(len(video.frames) for _num, video, _ph in pending_frame_videos)
        # Only actual PNG frame payloads delivered to the LLM count toward MAX_TURN_BYTES;
        # the unsent source MP4 is independently bounded by MAX_DATA_URI_BYTES.
        total_frame_bytes = sum(
            len(frame.content)
            for _num, video, _ph in pending_frame_videos
            for frame in video.frames
        )
        attached_frame_count = 0
        if pending_frame_videos and (
                total_frame_bytes > MAX_TURN_BYTES or total_frame_count > MAX_TURN_FRAMES):
            logger.warning("[CompanionV2] 视频抽帧超过本轮预算 event_ref=%s", prepared.get("event_ref"))
            for number, _video, placeholder_obj in pending_frame_videos:
                staged.append(TextPart(text=(
                    f"<companion_video_notice>视频 {number} 理解降级：视频抽帧超出本轮上下文预算，未附带画面帧。</companion_video_notice>"
                )).mark_as_temp())
                if placeholder_obj is not None:
                    label = placeholder_obj.name or f"视频{number}"
                    neutralize_video_placeholder(
                        placeholder_obj.part,
                        f"[视频 {label} 抽帧超出本轮预算未能提供画面，切勿猜测或编造视频内容。]",
                    )
        else:
            for number, video, placeholder_obj in pending_frame_videos:
                self._append_core_reply_video_frames(staged, (video,), start_number=number)
                if placeholder_obj is not None:
                    label = placeholder_obj.name or f"视频{number}"
                    neutralize_video_placeholder(
                        placeholder_obj.part,
                        f"[视频 {label} 已由陪伴提取关键帧（共 {len(video.frames)} 帧），请直接参考画面帧。]",
                    )
            attached_frame_count = total_frame_count

        if staged:
            parts.extend(staged)
            logger.info("[CompanionV2] 视频已送入核心回复 event_ref=%s native=%s sampled_frames=%s",
                        prepared.get("event_ref"), native_count, attached_frame_count)

    async def _attach_core_reply_videos(self, prepared, request, *, event=None):
        """把上一条群消息里被文本化丢弃的视频补挂进这一轮请求。"""
        from .astrbot_host.core_reply_video_sources import key_from_context, take
        state = prepared if isinstance(prepared, Mapping) else {}
        context = state.get("context")
        scope = getattr(context, "scope", None)
        if scope is None or getattr(getattr(scope, "kind", None), "value", None) != "group":
            return
        locators = take(key_from_context(context))
        if not locators:
            return
        from .astrbot_host.core_reply_perception import extract_video_question, video_request_state
        if video_request_state(request) in ("native_summary", "sampled_frames", "native_and_sampled", "external_summary"):
            return
        application = getattr(getattr(self.staging, "session", None), "application", None)
        settings = self._video_understanding_settings(application, context)
        if settings.get("video_understanding_enabled") is not True:
            return
        from companion_v2.conversation.media.understanding import media_scope_enabled
        if not media_scope_enabled(settings, "video_understanding", scope):
            return
        from companion_v2.conversation.media.video.models import MAX_VIDEOS
        from .astrbot_host.video.fusion import MAX_CORE_VIDEO_DOWNLOAD_BYTES
        from .astrbot_host.video.loader import fetch_native_video_bytes
        from .astrbot_host.video.openai_compat_video import sanitize_video_error
        originals = []
        fetch_errors = []
        for idx, locator in enumerate(locators[:MAX_VIDEOS], 1):
            try:
                raw = await self._call_video_loader_with_budget(
                    fetch_native_video_bytes,
                    locator,
                    maximum_bytes=MAX_CORE_VIDEO_DOWNLOAD_BYTES,
                )
                originals.append((locator.position, raw, ".mp4", None))
            except Exception as error:
                logger.warning("[CompanionV2] 群聊视频补挂跳过 position=%s code=%s",
                               getattr(locator, "position", None),
                               getattr(error, "code", type(error).__name__))
                fetch_errors.append((idx, None, sanitize_video_error(error)))
        question = extract_video_question(event, request, state)
        await self._attach_core_reply_video_material(event, state, request, originals,
                                                     application, context, settings,
                                                     question=question, fetch_errors=fetch_errors)

    @staticmethod
    def _extract_core_reply_event_videos(event, *, include_quoted: bool = True):
        """当核心未产出文本视频占位符时，直接从事件消息段及引用链回退提取视频来源。"""
        from pathlib import Path
        from urllib.parse import urlparse
        from urllib.request import url2pathname
        from .astrbot_host.core_reply_video_sources import _EXCLUDED_VIDEO_FILE_SUFFIXES, file_is_video
        root_parts = getattr(getattr(event, "message_obj", None), "message", None)
        if not isinstance(root_parts, (list, tuple)) or not root_parts:
            return ()

        def _normalize_local_path(raw):
            if not isinstance(raw, str):
                return ""
            text = raw.strip()
            if not text or text.startswith(("http://", "https://", "base64://", "data:")):
                return ""
            if text.startswith("file://"):
                parsed = urlparse(text)
                if parsed.netloc not in ("", "localhost"):
                    return ""
                text = url2pathname(parsed.path)
            if "://" in text or text.replace("\\", "/").startswith("//"):
                return ""
            return text

        def _looks_like_filesystem_path(raw):
            if not isinstance(raw, str):
                return False
            text = raw.strip()
            if not text:
                return False
            return (
                text.startswith("file://")
                or "/" in text
                or "\\" in text
                or (len(text) >= 2 and text[1] == ":" and text[0].isalpha())
            )

        def _suffix_of(candidate):
            if not isinstance(candidate, str) or not candidate.strip() or candidate.startswith(("base64://", "data:")):
                return ""
            parsed = urlparse(candidate.strip()).path if "://" in candidate else candidate.strip()
            return Path(parsed).suffix.lower()

        found = []
        seen_ids = set()
        seen_sources = set()

        def visit(items, depth=0):
            if depth > 4 or not isinstance(items, (list, tuple)):
                return
            for part in items:
                part_id = id(part)
                if part_id in seen_ids:
                    continue
                seen_ids.add(part_id)
                kind = getattr(getattr(part, "type", None), "value", getattr(part, "type", None))
                if include_quoted and kind == "Reply":
                    visit(getattr(part, "chain", None), depth + 1)
                    continue
                is_video = (kind == "Video")
                is_video_file = (kind == "File" and file_is_video(part))
                if not (is_video or is_video_file):
                    continue
                raw_file = (
                    getattr(part, "file_", None)
                    if (is_video_file and hasattr(part, "file_"))
                    else getattr(part, "file", None)
                )
                raw_path = getattr(part, "path", None)
                raw_url = getattr(part, "url", None)
                raw_name = getattr(part, "name", None)
                if any(_suffix_of(cand) in _EXCLUDED_VIDEO_FILE_SUFFIXES for cand in (raw_name, raw_path, raw_file, raw_url)):
                    continue

                remote_url = ""
                for cand in (raw_url, raw_file, raw_path):
                    if isinstance(cand, str) and cand.strip().startswith(("http://", "https://")):
                        remote_url = cand.strip()
                        break

                location = ""
                value = ""
                fallback_ref = ""
                if isinstance(raw_file, str) and raw_file.strip().startswith("base64://"):
                    location = "base64"
                    value = raw_file.strip()
                else:
                    local_path = _normalize_local_path(raw_path)
                    local_file = _normalize_local_path(raw_file)
                    if local_path:
                        location = "path"
                        value = local_path
                        fallback_ref = remote_url
                    elif local_file and (not remote_url or _looks_like_filesystem_path(raw_file)):
                        location = "path"
                        value = local_file
                        fallback_ref = remote_url
                    elif remote_url:
                        location = "ref"
                        value = remote_url
                if not value:
                    continue
                dedup_key = ("ref", fallback_ref) if fallback_ref else (location, value)
                if dedup_key in seen_sources:
                    continue
                seen_sources.add(dedup_key)
                name = ""
                for cand in (raw_name, raw_path, raw_file, raw_url):
                    if isinstance(cand, str) and cand.strip() and not cand.strip().startswith(("base64://", "data:")):
                        name = cand.strip()
                        break
                found.append((location, value, fallback_ref, name))

        visit(root_parts)
        return tuple(found)

    async def _attach_core_reply_current_videos(self, event, request):
        """Supply current or quoted host-resolved / remote ref videos to the core chat request."""
        state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        prepared = state.get("prepared") if isinstance(state, dict) else None
        context = prepared.get("context") if isinstance(prepared, Mapping) else None
        scope = getattr(context, "scope", None)
        if getattr(getattr(scope, "kind", None), "value", None) not in ("private", "group"):
            return
        from .astrbot_host.core_reply_perception import (
            extract_video_question, neutralize_video_placeholder,
            video_placeholders, video_request_state)

        if video_request_state(request) in ("native_summary", "sampled_frames", "native_and_sampled", "external_summary"):
            return
        application = getattr(getattr(self.staging, "session", None), "application", None)
        settings = self._video_understanding_settings(application, context)
        if settings.get("video_understanding_enabled") is not True:
            return
        from companion_v2.conversation.media.understanding import media_scope_enabled

        if not media_scope_enabled(settings, "video_understanding", scope):
            return
        include_quoted = bool(settings.get("video_understanding_quoted_enabled", True))
        placeholders = video_placeholders(request, include_quoted=include_quoted)
        fallback_items = () if placeholders else self._extract_core_reply_event_videos(
            event, include_quoted=include_quoted,
        )
        if not placeholders and not fallback_items:
            return
        from pathlib import Path
        from urllib.parse import urlparse
        from companion_v2.adapters.astrbot.native import NativeVideoLocator
        from companion_v2.conversation.media.video.models import MAX_VIDEOS
        from .astrbot_host.video.fusion import MAX_CORE_VIDEO_DOWNLOAD_BYTES
        from .astrbot_host.video.loader import (
            fetch_native_video_bytes, fetch_placeholder_ref_video_bytes,
            read_host_resolved_video_bytes)
        from .astrbot_host.video.openai_compat_video import sanitize_video_error

        originals = []
        fetch_errors = []
        if placeholders:
            for position, item in enumerate(placeholders[:MAX_VIDEOS]):
                parsed_name = item.name or (urlparse(item.value).path if "://" in item.value else item.value)
                suffix = (Path(parsed_name).suffix or ".mp4").lower()
                try:
                    if item.location == "path":
                        raw = await self._call_video_loader_with_budget(
                            read_host_resolved_video_bytes,
                            item.value,
                            maximum_bytes=MAX_CORE_VIDEO_DOWNLOAD_BYTES,
                        )
                    else:
                        raw = await self._call_video_loader_with_budget(
                            fetch_placeholder_ref_video_bytes, item.value,
                            maximum_bytes=MAX_CORE_VIDEO_DOWNLOAD_BYTES,
                        )
                    originals.append((position, raw, suffix, item))
                except Exception as error:
                    logger.warning("[CompanionV2] 当前视频读取失败 event_ref=%s position=%s code=%s",
                                   prepared.get("event_ref"), position,
                                   getattr(error, "code", type(error).__name__))
                    fetch_errors.append((position + 1, item, sanitize_video_error(error)))
            for index, placeholder_obj in enumerate(placeholders[MAX_VIDEOS:], MAX_VIDEOS + 1):
                label = placeholder_obj.name or f"视频{index}"
                neutralize_video_placeholder(
                    placeholder_obj.part,
                    f"[视频 {label} 超出单轮理解数量上限（最多 {MAX_VIDEOS} 个），已跳过读取，请勿自行抓取外部链接。]",
                )
        else:
            for position, (location, value, fallback_ref, name) in enumerate(fallback_items[:MAX_VIDEOS]):
                parsed_name = name or (urlparse(value).path if "://" in value else value)
                suffix = (Path(parsed_name).suffix or ".mp4").lower()
                try:
                    if location == "base64":
                        raw = await self._call_video_loader_with_budget(
                            fetch_native_video_bytes,
                            NativeVideoLocator(position, value),
                            maximum_bytes=MAX_CORE_VIDEO_DOWNLOAD_BYTES,
                        )
                    elif location == "path":
                        try:
                            raw = await self._call_video_loader_with_budget(
                                read_host_resolved_video_bytes,
                                value,
                                maximum_bytes=MAX_CORE_VIDEO_DOWNLOAD_BYTES,
                            )
                        except Exception as path_error:
                            if fallback_ref and getattr(path_error, "code", None) == "host_video_location_invalid":
                                raw = await self._call_video_loader_with_budget(
                                    fetch_placeholder_ref_video_bytes,
                                    fallback_ref,
                                    maximum_bytes=MAX_CORE_VIDEO_DOWNLOAD_BYTES,
                                )
                            else:
                                raise
                    else:
                        raw = await self._call_video_loader_with_budget(
                            fetch_placeholder_ref_video_bytes,
                            value,
                            maximum_bytes=MAX_CORE_VIDEO_DOWNLOAD_BYTES,
                        )
                    originals.append((position, raw, suffix, None))
                except Exception as error:
                    logger.warning("[CompanionV2] 事件视频回退读取失败 event_ref=%s position=%s code=%s",
                                   prepared.get("event_ref"), position,
                                   getattr(error, "code", type(error).__name__))
                    fetch_errors.append((position + 1, None, sanitize_video_error(error)))
        question = extract_video_question(event, request, prepared)
        await self._attach_core_reply_video_material(event, prepared, request, originals,
                                                     application, context, settings,
                                                     question=question, fetch_errors=fetch_errors)

    def _video_understanding_settings(self, application, context):
        """读这个窗口的媒体理解设置；读不到就返回 {}（等于本轮不挂）。

        必须走 ``reply_settings.capture``：媒体理解字段属于
        ``conversation.presentation``（``companion_v2/conversation/reply_settings.py:24-26``
        导入的 ``UNDERSTANDING_DEFAULTS``），``capture`` 会补上文档化的默认值并跑
        一遍 ``understanding.settings`` 校验。读不到时必须等于不挂——这些开关的默认
        值是 True，把异常吞成默认开就成了绕过用户的显式关闭。
        """
        reader = getattr(application, "reply_settings", None) if application is not None else None
        if reader is None:
            return {}
        try:
            return dict(reader.capture(context, self.staging.now())["settings"])
        except Exception as error:
            logger.warning("[CompanionV2] 视频理解设置暂不可读，本轮不补挂 error_type=%s",
                           type(error).__name__)
            return {}

    @filter.on_agent_begin(priority=250000)
    async def attach_companion_desktop_live_capture(self, event: AstrMessageEvent, run_context):
        if _is_host_wakeup_event(event):
            return
        from .astrbot_host.core_reply_perception import attach_desktop_live_capture_on_agent_begin
        from .astrbot_host.dsh.provenance import is_internal

        application = getattr(getattr(self.staging, "session", None), "application", None)
        if application is None or is_internal(event):
            return
        try:
            await attach_desktop_live_capture_on_agent_begin(
                event,
                run_context,
                native_context=getattr(self.staging, "context", None),
                application=application,
                at=self.staging.now(),
            )
        except Exception as error:
            logger.warning("[CompanionV2] 入站实时桌面附屏跳过 error_type=%s", type(error).__name__)

    @filter.on_agent_begin(priority=-1000000)
    async def observe_companion_core_agent_begin(self, event: AstrMessageEvent, run_context):
        if _is_host_wakeup_event(event):
            self._install_host_wakeup_protocol_floor(event)
            return
        from .astrbot_host.dsh.provenance import is_internal
        if is_internal(event):
            return
        agent_presence_begin(event)
        from .astrbot_host.kv_prefix_drift_guard import verify_agent_begin_system_prefix_invariant
        verify_agent_begin_system_prefix_invariant(event, run_context)
        from .astrbot_host.core_reply_voice_authoring import prepare_core_voice_authoring
        prepare_core_voice_authoring(event, run_context)
        # One reply per turn: hold a tool round's prose until the turn says which
        # text is the answer. The dispatch observer installs first because it owns
        # the point where withheld text goes back before the tool runs. Neither
        # install raises; a host that cannot host the gate keeps today's delivery,
        # and the send-side net still applies.
        observe_core_tool_dispatch_begin(event, run_context, on_failure=lambda: self._observe_core_failure(event))
        install_core_reply_turn(event, run_context)
        # Outside the turn gate on purpose: a turn V2 declined has no gate, and it
        # is the turn where the model can still ask for a tool this request never
        # declared. Installed last so it sees a round before the dispatch observer.
        install_core_reply_tool_guard(event, run_context)
        observe_core_agent_begin(event, run_context)
        state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        if isinstance(state, dict):
            state["_core_agent_began"] = True
        followup_guard = getattr(self, "_core_followup_guard", None)
        if followup_guard is not None:
            followup_guard.mark_agent_begin(event)
        lifecycle = getattr(self, "_private_turn_lifecycle_tracker", None)
        if lifecycle is not None:
            lifecycle.mark_llm_pre_first_token(event)

    @filter.on_agent_done()
    async def observe_companion_core_agent_done(self, event: AstrMessageEvent, run_context, response):
        if _is_host_wakeup_event(event):
            return
        from .astrbot_host.dsh.provenance import is_internal
        if is_internal(event):
            return
        from .astrbot_host.core_reply_image_delivery import complete_generated_image_delivery
        from .astrbot_host.core_reply_steering import finish_steering_turn, is_steering_aborted
        from .astrbot_host.core_reply_tool_dispatch import active_core_runner
        from .astrbot_host.core_reply_voice_authoring import restore_core_voice_authoring
        from .astrbot_host.core_reply_wire_projection import restore_core_reply_wire_projection
        try:
            restore_core_reply_wire_projection(event, run_context)
            if is_soft_barge_in_aborted(event) or is_steering_aborted(event):
                abort_reason = "soft_barge_in" if is_soft_barge_in_aborted(event) else "steering_aborted"
                self._finish_private_followup_event(event, reason=abort_reason)
            else:
                self._private_reply_followups().finish(event)
            self._finish_private_turn_lifecycle(event)
            restore_core_voice_authoring(event)
            state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            runner = active_core_runner(event, run_context)
            recall_aborted = isinstance(state, dict) and bool(state.get("recall_aborted"))
            soft_barge_in = is_soft_barge_in_aborted(event)
            steering_aborted = is_steering_aborted(event)
            turn_suppressed = soft_barge_in or steering_aborted or (isinstance(state, dict) and (
                recall_aborted
                or bool(state.get("silent_suppressed"))
                or (state.get("group_participation") or {}).get("mode") == "skip"
                or bool(state.get("_text_presentation_removed"))
                or bool(state.get("denial_notified"))
            ))
            if turn_suppressed:
                suppress_recalled_turn_history(event, runner=runner)
            if not recall_aborted and not soft_barge_in and not steering_aborted:
                await complete_generated_image_delivery(event, response, runner=runner)
            await close_core_reply_turn(event, response, release=True)
            from .astrbot_host.core_reply import track_private_reply_history
            track_private_reply_history(event, run_context, response)
            close_core_reply_tool_guard(event, run_context)
            restore_core_tool_dispatch(event, run_context)
            observe_core_agent_done(event, run_context, response)
            agent_presence_done(event, response)
            prepared = state.get("prepared") if isinstance(state, dict) else None
            if recall_aborted or steering_aborted:
                from .astrbot_host.qq_pre_reply_reaction import clear_pre_reply_reaction
                await clear_pre_reply_reaction(
                    event,
                    reason="recall_aborted" if recall_aborted else "steering_aborted",
                )
                unregister_active_core_reply(event)
            if getattr(response, "role", None) == "assistant":
                self._observe_core_phase(prepared, "completed")
                # Release ephemeral group leases here ONLY when RespondStage will not
                # deliver (suppressed turn or empty non-sendable response). Active
                # deliveries release in finish_core_reply_end / after_message_sent
                # (deferring to _post_delivery_task when whole-reply voice/stickers run).
                stream_active = bool(isinstance(state, dict) and state.get("_presence_stream_active"))
                response_sendable = (
                    is_core_sendable_message(getattr(response, "completion_text", ""))
                    or is_core_sendable_message(getattr(response, "result_chain", None))
                )
                reaction_state = state.get("_reaction_reply") if isinstance(state, dict) else None
                has_pending_reaction = bool(
                    isinstance(reaction_state, dict)
                    and reaction_state.get("enabled")
                    and reaction_state.get("intent")
                    and not reaction_state.get("attempted")
                )
                voice_authored = state.get("_voice_authored") if isinstance(state, dict) else None
                has_pending_voice = bool(
                    isinstance(voice_authored, dict)
                    and voice_authored.get("spans")
                    and len(voice_authored.get("used") or ()) < len(voice_authored.get("spans") or ())
                )
                post_delivery_task = state.get("_post_delivery_task") if isinstance(state, dict) else None
                has_pending_tail = bool(
                    post_delivery_task is not None
                    and callable(getattr(post_delivery_task, "done", None))
                    and not post_delivery_task.done()
                )
                has_pending_deferred_delivery = (
                    has_pending_reaction or has_pending_voice or has_pending_tail
                )
                no_pending_delivery = bool(isinstance(state, dict) and state.get("_presence_no_delivery"))
                if turn_suppressed:
                    if not stream_active:
                        if isinstance(state, dict):
                            state["_presence_no_delivery"] = True
                        restore_core_reply_event(event)
                        self._release_ephemeral_turn_when_delivery_done(event, prepared, force=True)
                elif (not response_sendable or no_pending_delivery) and not stream_active and not has_pending_deferred_delivery:
                    if isinstance(state, dict):
                        state["_presence_no_delivery"] = True
                    restore_core_reply_event(event)
                    self._release_ephemeral_turn_when_delivery_done(event, prepared)
            else:
                self._observe_core_failure(event)
                stream_active = bool(isinstance(state, dict) and state.get("_presence_stream_active"))
                if not stream_active:
                    if isinstance(state, dict):
                        state["_presence_no_delivery"] = True
                        state["_turn_delivery_closed"] = True
                    restore_core_reply_event(event)
                    self._release_ephemeral_turn_when_delivery_done(event, prepared, force=True)
            # Empty/error results can end the runner without a final send hook.
            # A subsequent native delivery reopens the observation phase itself.
            finish_core_reply_tracking(event, log_completion=False)
            followup_guard = getattr(self, "_core_followup_guard", None)
            if followup_guard is not None:
                followup_guard.finish_turn(event)
            schedule_post_turn_proactive_persist(
                event,
                native_context=getattr(self.staging, "context", None),
                application=getattr(getattr(self.staging, "session", None), "application", None),
            )
            self._watch_empty_core_reply(event, state, prepared, response)
        finally:
            finish_steering_turn(
                event,
                coordinator=getattr(getattr(self.staging, "session", None), "reply_steering", None),
            )

    def _watch_empty_core_reply(self, event, state, prepared, response):
        if (not isinstance(prepared, dict) or prepared.get("channel") != "private"
                or not prepared.get("event_ref") or getattr(response, "role", None) != "assistant"
                or getattr(response, "tools_call_name", None)
                or is_core_sendable_message(getattr(response, "completion_text", ""))
                or is_core_sendable_message(getattr(response, "result_chain", None))):
            return

        # An empty result can skip after_message_sent. Let the native message
        # task finish first, so any remaining delivery can still be observed.
        owner = state.get("_delivery_net_task")
        if owner is None or owner.done():
            return

        def record_if_unsent(task):
            if (task.cancelled() or event.is_stopped()
                    or is_soft_barge_in_aborted(event) or is_steering_aborted(event)
                    or event.get_extra(CORE_REPLY_CONTEXT_EXTRA) is not state
                    or state.get("prepared") is not prepared
                    or state.get("silent_suppressed") or state.get("denial_notified")
                    or state.get("_text_presentation_removed")
                    or state.get("group_participation", {}).get("mode") == "skip"
                    or state.get("send_attempts") or getattr(event, "_has_send_oper", False)):
                return
            event_ref = prepared["event_ref"]
            self._record_no_reply(event, "core_reply_no_delivery", origin_key=prepared.get("origin_key"),
                                  channel="private", event_ref=event_ref, stage="delivery",
                                  turn=event_ref, code="empty_result")

        owner.add_done_callback(record_if_unsent)

    @filter.on_using_llm_tool()
    async def observe_companion_core_tool_begin(self, event: AstrMessageEvent, tool, tool_args):
        if _is_host_wakeup_event(event):
            return
        lifecycle = getattr(self, "_private_turn_lifecycle_tracker", None)
        if lifecycle is not None:
            lifecycle.mark_tool_started(event)
        observe_core_tool_started(event, tool)
        from .astrbot_host.core_reply_thinking_recovery import mark_thinking_recovery_tool_invoked
        mark_thinking_recovery_tool_invoked(event)
        from .astrbot_host.core_reply_external_images import observe_external_tool_begin
        observe_external_tool_begin(event, tool, tool_args)

    @filter.on_llm_tool_respond()
    async def observe_companion_core_tool_done(self, event: AstrMessageEvent, tool, tool_args, tool_result):
        if _is_host_wakeup_event(event):
            return
        observe_core_tool_finished(event, tool)
        from .astrbot_host.core_reply_external_images import observe_external_tool_end
        observe_external_tool_end(event, tool, tool_args, tool_result)

    def _wire_compaction_runtime(self):
        runtime = getattr(self, "_core_wire_compaction_runtime", None)
        staging = getattr(self, "staging", None)
        shared_cards = getattr(getattr(staging, "session", None), "group_topic_cards", None)
        data_root = getattr(staging, "data_root", None)
        cas_dir = (Path(data_root) / "tool_result_cas") if data_root is not None else None
        if runtime is None:
            from .astrbot_host.core_reply_wire_projection import WireCompactionRuntime
            runtime = WireCompactionRuntime(
                group_topic_cards=shared_cards,
                cas_dir=cas_dir,
            )
            self._core_wire_compaction_runtime = runtime
        else:
            if shared_cards is not None and runtime.group_topic_cards is not shared_cards:
                runtime.group_topic_cards = shared_cards
            if cas_dir is not None and runtime.persistent_store is None:
                runtime.attach_persistent_cas(cas_dir)
        return runtime

    def _ensure_vision_cep_bridge(self, application) -> None:
        """Lazily bind CEP v2 ``vision.caption.lookup`` / ``vision.caption.ready`` once per app."""
        if application is None:
            return
        from .astrbot_host.group_vision_runtime import ensure_vision_cep_bridge

        ensure_vision_cep_bridge(getattr(self, "context", None), application)

    # Keep tool order canonical here without mutating req.contexts in place;
    # outbound history sanitization and opt-in completed-turn compaction run as a
    # read-only wire projection on the active runner so AstrBot 4.30 emits zero
    # context.rebased(origin="plugin").
    @filter.on_llm_request(priority=-1000001)
    async def repair_companion_core_request_history(self, event: AstrMessageEvent, req):
        if _is_host_wakeup_event(event):
            return
        from .astrbot_host.core_reply_wire_projection import (
            attach_core_reply_wire_compaction,
            ensure_foreground_begin_dialogs_system_prompt,
        )
        from .astrbot_host.settings import parse_runtime_compaction_settings
        ensure_foreground_begin_dialogs_system_prompt(req)
        core_state_pre = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        prepared_pre = core_state_pre.get("prepared") if isinstance(core_state_pre, dict) else None
        skip_compaction = self._skip_group_observation_for_prepared(prepared_pre, event)
        compaction = parse_runtime_compaction_settings(getattr(self, "config", None), strict=False)
        attach_core_reply_wire_compaction(
            event,
            req,
            config=None if skip_compaction else compaction,
            runtime=(self._wire_compaction_runtime() if (compaction.any_enabled and not skip_compaction) else None),
        )
        from .astrbot_host.core_reply_history_guard import canonicalize_request_tools
        canonicalize_request_tools(req)
        # Community coexistence: strip overlapping AstrBot built-in group_icl
        # <system_reminder> in Zone C after extracting any unique [Image: ...] captions.
        core_state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        prepared_req = core_state.get("prepared") if isinstance(core_state, dict) else None
        if (isinstance(prepared_req, dict) and prepared_req.get("channel") == "group"
                and not self._skip_group_observation_for_prepared(prepared_req, event)):
            try:
                app_ref = getattr(getattr(self.staging, "session", None), "application", None)
                ctx_ref = prepared_req.get("context")
                dedupe_enabled = False
                if app_ref is not None and ctx_ref is not None:
                    from companion_v2.conversation.participation import group_participation_settings
                    gp_vals = await asyncio.to_thread(group_participation_settings, app_ref.runtime, ctx_ref)
                    dedupe_enabled = bool(
                        gp_vals.get("group_lurking_history_enabled", False)
                        and gp_vals.get("group_lurking_dedupe_host_icl", True)
                    )
                if dedupe_enabled:
                    from .astrbot_host.group_vision_runtime import dedupe_host_group_icl_parts
                    dedupe_host_group_icl_parts(req, application=app_ref, context=ctx_ref, enabled=True)
            except Exception:
                pass
        # Only expose trailing <pc_meta> boundary:"push"|"harassment" on private
        # turns when anti-harassment is actually enabled AND the speaker is not
        # an exempt admin / AuthorizationTier.CORE owner.
        if isinstance(prepared_req, dict) and prepared_req.get("channel") == "private":
            raw_sys = getattr(req, "system_prompt", None)
            if isinstance(raw_sys, str) and "boundary" in raw_sys:
                runtime_ref = getattr(getattr(self, "staging", None), "runtime", None)
                allow_boundary = False
                if runtime_ref is not None:
                    try:
                        from companion_v2.relationships import harassment as _harassment_cfg
                        h_cfg = _harassment_cfg.read_settings(runtime_ref)
                        if bool(h_cfg.get("enabled") and h_cfg.get("model_tag_enabled", True)):
                            exempt = False
                            if h_cfg.get("exempt_admins", True):
                                is_admin_fn = getattr(event, "is_admin", None)
                                if callable(is_admin_fn) and is_admin_fn():
                                    exempt = True
                                else:
                                    sender_fn = getattr(event, "get_sender_id", None)
                                    sender_id = str(sender_fn() if callable(sender_fn) else "")
                                    if sender_id:
                                        from .astrbot_host.harassment import HarassmentGuard
                                        exempt = HarassmentGuard._is_core_tier_user(runtime_ref, sender_id)
                            allow_boundary = not exempt
                    except Exception:
                        allow_boundary = False
                if not allow_boundary:
                    from companion_v2.conversation.trailing_meta import strip_boundary_from_trailing_meta_rule
                    req.system_prompt = strip_boundary_from_trailing_meta_rule(raw_sys)

    # 外部视频插件晚于感知注入，当前视频和跨轮视频也在这里补上。优先本轮视频，
    # 避免上一条群视频的缓存占用请求，使本轮视频只剩路径占位符。最后就地改写感知
    # JSON 的视频状态；同一份请求重复触发不会累加抽帧内容块。
    # 改写失败只记一行告警：一句感知标注不值得让整轮回复失败。
    @filter.on_llm_request(priority=-1000000)
    async def restate_companion_core_video_state(self, event: AstrMessageEvent, req):
        if _is_host_wakeup_event(event):
            return
        from .astrbot_host.core_reply_perception import rewrite_core_reply_video_state
        state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        prepared = state.get("prepared") if isinstance(state, dict) else None
        try:
            await self._attach_core_reply_current_videos(event, req)
        except Exception as error:
            logger.warning("[CompanionV2] 当前视频补挂跳过 error_type=%s",
                           type(error).__name__)
        try:
            await self._attach_core_reply_videos(prepared, req, event=event)
        except Exception as error:
            logger.warning("[CompanionV2] 跨轮视频补挂跳过 error_type=%s", type(error).__name__)
        try:
            rewrite_core_reply_video_state(req)
        except Exception as error:
            logger.warning("[CompanionV2] 视频输入状态重写失败 error_type=%s",
                           type(error).__name__)

    # Finalize <companion_reply_presentation> inside on_llm_request before
    # Telegram protection, tool sorting, and the KV-Cache drift sentinel so
    # on_agent_begin never mutates messages[0].
    @filter.on_llm_request(priority=-1000002)
    async def finalize_companion_core_media_request(self, event: AstrMessageEvent, req):
        if _is_host_wakeup_event(event):
            return
        from .astrbot_host.dsh.provenance import is_internal
        if is_internal(event):
            return
        from .astrbot_host.core_reply_media_prompt import finalize_core_reply_media_request
        finalize_core_reply_media_request(event, req)

    # Runs after every other mutating request hook, so history and late additions are covered too.
    @filter.on_llm_request(priority=-1000003)
    async def protect_companion_telegram_request(self, event: AstrMessageEvent, req):
        if _is_host_wakeup_event(event):
            return
        from .astrbot_host.telegram_request import protect_telegram_request
        protect_telegram_request(event, req)

    # Deterministic tool order prevents KV-cache prefix busts on AstrBot <= v4.29.4.
    @filter.on_llm_request(priority=-1000004)
    async def stabilize_companion_request_tool_order(self, event: AstrMessageEvent, req):
        if _is_host_wakeup_event(event):
            return
        from .astrbot_host.core_reply_perception import is_group_banter_zero_tool_mode

        if is_group_banter_zero_tool_mode(event):
            if hasattr(req, "func_tool"):
                req.func_tool = None
            raw_prompt = getattr(req, "system_prompt", None)
            if isinstance(raw_prompt, str) and raw_prompt:
                from companion_v2.conversation.group_banter_fast_path import strip_banter_tool_prompt_blocks
                req.system_prompt = strip_banter_tool_prompt_blocks(raw_prompt)
            return
        from .astrbot_host.core_reply_history_guard import canonicalize_request_tools

        canonicalize_request_tools(req)

    def _kv_prefix_guard(self):
        guard = getattr(self, "_kv_prefix_drift_guard", None)
        if guard is None:
            from .astrbot_host.kv_prefix_drift_guard import KVPrefixDriftGuard
            guard = KVPrefixDriftGuard()
            self._kv_prefix_drift_guard = guard
        return guard

    async def _capture_reactive_proactive_prefix(self, event: AstrMessageEvent, req):
        """Read-only post-stabilization reactive prefix capture for private turns."""
        getter = getattr(event, "get_extra", None)
        core_state = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
        if not isinstance(core_state, dict) or core_state.get("_active_provider_request") is not req:
            return
        if (core_state.get("recall_aborted")
                or is_soft_barge_in_aborted(event)
                or is_steering_aborted(event)):
            return
        prepared = core_state.get("prepared")
        if not isinstance(prepared, dict) or prepared.get("channel") != "private":
            return
        session = getattr(getattr(self, "staging", None), "session", None)
        application = getattr(session, "application", None)
        if application is None or getattr(application, "proactive", None) is None:
            return
        observer = getattr(session, "core_reply_observations", None)
        try:
            target_ctx = prepared.get("context")
            enabled, tz_name = await application.proactive.reactive_prefix_capture_options(target_ctx)
            if not enabled:
                return
            from .astrbot_host.reactive_prefix_capture import (
                capture_foreground_reactive_prefix,
                resolve_foreground_provider_id,
            )
            native_context = (
                getattr(getattr(self, "staging", None), "context", None)
                or getattr(self, "context", None)
            )
            active_provider_id = await resolve_foreground_provider_id(
                req, prepared, event=event, native_context=native_context,
            )
            reactive_payload = capture_foreground_reactive_prefix(
                req,
                prepared,
                event=event,
                native_context=native_context,
                provider_id=active_provider_id,
            )
            if reactive_payload is not None:
                await application.proactive.record_reactive_prefix(
                    target_ctx,
                    **reactive_payload,
                    submit=getattr(observer, "submit", None),
                    timezone_name=tz_name,
                    skip_enabled_check=True,
                )
        except Exception as error:
            logger.debug("[CompanionV2] 前台续写前缀快照捕获跳过 error_type=%s", type(error).__name__)

    # Purely read-only observation after every request hook (including third-party
    # hooks, CORE/admin boundary stripping, presentation finalization, and canonical
    # tool sorting). Never mutates req.
    @filter.on_llm_request(priority=-1000005)
    async def observe_companion_kv_prefix_drift(self, event: AstrMessageEvent, req):
        if _is_host_wakeup_event(event):
            return
        try:
            from .astrbot_host.dsh.provenance import is_internal
            if is_internal(event):
                return
        except Exception:
            pass
        try:
            from .astrbot_host.kv_prefix_drift_guard import observe_core_request_kv_prefix_drift
            staging_now = getattr(getattr(self, "staging", None), "now", None)
            clock = (lambda: staging_now().astimezone()) if callable(staging_now) else None
            observe_core_request_kv_prefix_drift(self._kv_prefix_guard(), event, req, now=clock)
        except Exception:
            pass
        await self._capture_reactive_proactive_prefix(event, req)

    # AstrBot rebuilds image notices after the request hooks; the assembled messages get the same pass.
    @filter.on_agent_begin(priority=-1000002)
    async def protect_companion_telegram_messages(self, event: AstrMessageEvent, run_context):
        if _is_host_wakeup_event(event):
            return
        from .astrbot_host.telegram_request import protect_telegram_messages
        protect_telegram_messages(event, run_context)

    @filter.on_agent_begin(priority=-1000001)
    async def repair_companion_core_runner_history(self, event: AstrMessageEvent, run_context):
        if _is_host_wakeup_event(event):
            return
        from .astrbot_host.core_reply_history_guard import parse_keep_recent_reasoning_turns
        from .astrbot_host.core_reply_media import parse_layered_image_budget_policy
        from .astrbot_host.core_reply_thinking_recovery import parse_thinking_recovery_policy
        from .astrbot_host.core_reply_wire_projection import install_core_reply_wire_projection
        from .astrbot_host.settings import parse_runtime_compaction_settings
        raw_config = getattr(self, "config", None)
        trim_historical_reasoning = (
            raw_config.get("trim_historical_reasoning", True) is not False
            if isinstance(raw_config, dict)
            else True
        )
        compaction = parse_runtime_compaction_settings(raw_config, strict=False)
        trim_signed = isinstance(raw_config, dict) and raw_config.get("trim_signed_historical_reasoning") is True
        keep_recent_reasoning_turns = (
            parse_keep_recent_reasoning_turns(raw_config.get("keep_recent_reasoning_turns", 0))
            if isinstance(raw_config, dict)
            else 0
        )
        layered_image_budget = parse_layered_image_budget_policy(raw_config, strict=False)
        thinking_recovery = parse_thinking_recovery_policy(raw_config, strict=False)
        core_state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        prepared_runner = core_state.get("prepared") if isinstance(core_state, dict) else None
        skip_runner_compaction = self._skip_group_observation_for_prepared(prepared_runner, event)
        if isinstance(core_state, dict):
            core_state["_thinking_recovery_policy"] = thinking_recovery
        if install_core_reply_wire_projection(
            event,
            run_context,
            trim_historical_reasoning=trim_historical_reasoning,
            trim_signed_historical_reasoning=trim_signed,
            keep_recent_reasoning_turns=keep_recent_reasoning_turns,
            config=None if skip_runner_compaction else compaction,
            compaction_runtime=(
                self._wire_compaction_runtime()
                if (compaction.any_enabled and not skip_runner_compaction)
                else None
            ),
            layered_image_budget=layered_image_budget,
            thinking_recovery=thinking_recovery,
        ):
            return
        from .astrbot_host.core_reply_history_guard import repair_run_context_history
        repair_run_context_history(event, run_context, trim_historical_reasoning=trim_historical_reasoning,
                                   trim_signed_historical_reasoning=trim_signed,
                                   keep_recent_reasoning_turns=keep_recent_reasoning_turns)

    @filter.after_message_sent(priority=1000000)
    async def observe_companion_core_reply_sent(self, event: AstrMessageEvent):
        if _is_host_wakeup_event(event):
            return
        from .astrbot_host.protocol_floor_guard import restore_unmanaged_protocol_floor
        restore_unmanaged_protocol_floor(event)
        from .astrbot_host.core_reply_image_delivery import remember_returned_generated_images
        from .astrbot_host.core_reply_steering import finish_steering_turn
        from .astrbot_host.core_reply_voice_authoring import restore_core_voice_authoring
        from .astrbot_host.qq_pre_reply_reaction import clear_pre_reply_reaction

        try:
            await clear_pre_reply_reaction(event)
            followup_guard = getattr(self, "_core_followup_guard", None)
            if followup_guard is not None:
                followup_guard.finish_turn(event)
            if is_soft_barge_in_aborted(event) or is_steering_aborted(event):
                abort_reason = "soft_barge_in" if is_soft_barge_in_aborted(event) else "steering_aborted"
                self._finish_private_followup_event(event, reason=abort_reason)
            else:
                self._private_reply_followups().finish(event)
            self._finish_private_turn_lifecycle(event)
            restore_core_voice_authoring(event)
            await close_core_reply_turn(event)
            schedule_post_turn_proactive_persist(
                event,
                native_context=getattr(self.staging, "context", None),
                application=getattr(getattr(self.staging, "session", None), "application", None),
            )
            state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            if isinstance(state, dict):
                getter = getattr(event, "get_result", None)
                result = getter() if callable(getter) else None
                runner_error = getattr(getattr(result, "result_content_type", None), "name", None) == "AGENT_RUNNER_ERROR"
                if runner_error:
                    self._observe_core_failure(event)
                if not state.get("delivery_guard_active"):
                    if runner_error:
                        restore_core_tool_dispatch(event)
                        finish_core_reply_tracking(event)
                        finish_core_reply_telemetry(event, delivery=state)
                        restore_core_reply_event(event)
                    return
                prepared = state.get("prepared")
                event_ref = prepared.get("event_ref") if isinstance(prepared, dict) else "unknown"
                tracked = finish_core_reply_tracking(event)
                send_attempted = (tracked["send_attempts"] if tracked is not None else state.get("send_attempts", 0)) > 0
                send_unknown = (tracked["unknown_sends"] if tracked is not None else state.get("send_unknown", 0)) > 0
                send_returned = (tracked["send_returns"] if tracked is not None else state.get("send_returns", 0)) > 0
                send_ambiguous = (
                    (tracked.get("ambiguous_sends", 0) if tracked is not None else state.get("send_ambiguous_ack", 0)) > 0
                    or state.get("send_ambiguous_ack", 0) > 0
                )
                send_state = (
                    "denied" if state.get("denial_notified")
                    else "unknown" if send_unknown
                    else "returned" if send_returned
                    else "ambiguous_ack" if send_ambiguous
                    else "failed" if state.get("send_failed")
                    else "not_started"
                )
                finish_core_reply_telemetry(event, delivery=state)
                restore_core_reply_event(event)
                await remember_returned_generated_images(event)
                logger.info("[CompanionV2] AstrBot 核心回复阶段结束 event_ref=%s send_attempted=%s send_state=%s",
                            event_ref, send_attempted, send_state)
                if (send_state in {"unknown", "not_started"} and isinstance(prepared, dict)
                        and not self._skip_group_observation_for_prepared(prepared, event)
                        and not is_soft_barge_in_aborted(event)
                        and not is_steering_aborted(event)
                        and not state.get("_text_presentation_removed")
                        and state.get("group_participation", {}).get("mode") != "skip"):
                    self._record_no_reply(
                        event, "core_reply_delivery_unknown" if send_unknown else "core_reply_no_delivery",
                        origin_key=prepared.get("origin_key"),
                        channel=prepared.get("channel"), event_ref=event_ref,
                        stage="delivery", turn=event_ref)
        finally:
            try:
                self._release_ephemeral_turn_when_delivery_done(event)
            except Exception:
                pass
            finish_steering_turn(
                event,
                coordinator=getattr(getattr(self.staging, "session", None), "reply_steering", None),
            )

    @staticmethod
    def _install_host_wakeup_protocol_floor(event: AstrMessageEvent) -> None:
        """Install only the outbound protocol floor on host wakeup turns without claiming them."""
        try:
            from .astrbot_host.wakeup_protocol_floor import install_wakeup_protocol_floor
            install_wakeup_protocol_floor(event)
        except Exception:
            pass

    def _enforce_host_wakeup_protocol_floor(self, event: AstrMessageEvent) -> None:
        """Keep wakeup isolation while stripping any leaked companion protocol tags before delivery."""
        self._install_host_wakeup_protocol_floor(event)
        try:
            getter = getattr(event, "get_result", None)
            result = getter() if callable(getter) else None
            if result is None:
                return
            from .astrbot_host.wakeup_protocol_floor import sanitize_wakeup_result_chain
            stripped = 0
            for owner in (result, getattr(result, "result_chain", None)):
                stripped += sanitize_wakeup_result_chain(owner)
            if stripped:
                logger.info("[CompanionV2] 唤醒外发边界清理内部标签 chars=%d", stripped)
        except Exception:
            pass

    @staticmethod
    def _sanitize_host_wakeup_response(response) -> None:
        """Purify internal companion tags from wakeup LLM responses before history persistence."""
        try:
            from .astrbot_host.wakeup_protocol_floor import sanitize_wakeup_llm_response
            stripped = sanitize_wakeup_llm_response(response)
            if stripped:
                logger.info("[CompanionV2] 唤醒回复历史边界清理内部标签 chars=%d", stripped)
        except Exception:
            pass

    @filter.on_decorating_result(priority=-1000000)
    async def guard_companion_core_delivery(self, event: AstrMessageEvent):
        if _is_host_wakeup_event(event):
            self._enforce_host_wakeup_protocol_floor(event)
            return
        if group_courtesy_reason(event) and managed_turn(event) and event.get_extra(CORE_REPLY_CONTEXT_EXTRA) is None:
            getter = getattr(event, "get_result", None)
            result = getter() if callable(getter) else None
            chain = getattr(result, "chain", None)
            if (isinstance(chain, list)
                    and getattr(getattr(result, "result_content_type", None), "name", None) == "LLM_RESULT"):
                suppress_recalled_turn_history(event)
                chain.clear()
                return
        if is_soft_barge_in_aborted(event) or is_steering_aborted(event):
            getter = getattr(event, "get_result", None)
            result = getter() if callable(getter) else None
            chain = getattr(result, "chain", None)
            if isinstance(chain, list):
                chain.clear()
            suppress_recalled_turn_history(event)
            return
        # Final boundary safety: a model may reach the core pipeline through a
        # path that does not run the V2 response observer (for example an empty
        # wake-prefix turn). Strip the reaction protocol before AstrBot sends it.
        try:
            getter = getattr(event, "get_result", None)
            result = getter() if callable(getter) else None
            from companion_v2.conversation.protocol_floor import strip_unhandled_companion_protocols
            from companion_v2.conversation.text_processing import strip_internal_expression_protocol
            from .astrbot_host.group_scope_resolver import get_frozen_group_decision
            unmanaged_event = event.get_extra(CORE_REPLY_CONTEXT_EXTRA) is None
            guard_decision = get_frozen_group_decision(event)
            # Both the sendable chain and the provider chain can carry the raw
            # model text; strip every plain part of each so a result assembled
            # after the response observer still cannot leak the protocol.
            stripped = 0
            for owner in (result, getattr(result, "result_chain", None)):
                for part in getattr(owner, "chain", None) or ():
                    text = getattr(part, "text", None)
                    if not isinstance(text, str):
                        continue
                    try:
                        if unmanaged_event:
                            cleaned = strip_unhandled_companion_protocols(
                                text,
                                allow_split=False,
                                allow_voice=False,
                                allow_reply_target=False,
                            )
                        elif guard_decision is not None and (
                            not guard_decision.allow_segmentation
                            or not guard_decision.allow_voice
                            or not guard_decision.allow_companion_prompt_and_tools
                        ):
                            cleaned = strip_unhandled_companion_protocols(
                                text,
                                allow_split=guard_decision.allow_segmentation,
                                allow_voice=guard_decision.allow_voice,
                                allow_reply_target=guard_decision.allow_companion_prompt_and_tools,
                            )
                        else:
                            cleaned = strip_internal_expression_protocol(text)
                        if cleaned != text:
                            part.text = cleaned
                            stripped += len(text) - len(cleaned)
                    except Exception:  # noqa: BLE001 - one odd part must not skip the rest
                        continue
            if stripped:
                logger.info("[CompanionV2] 外发边界清理内部标签 chars=%d", stripped)
        except Exception:
            pass
        from .astrbot_host.core_reply import _is_core_reply_result, is_core_reply_delivery_closed
        if not _is_core_reply_result(event) or is_core_reply_delivery_closed(event):
            return
        core_state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        if isinstance(core_state, dict) and core_state.get("_presence_no_delivery"):
            core_state["_presence_no_delivery"] = False
        self._adopt_core_reply_delivery(event)
        activate_core_reply_delivery_guard(event)
        activate_core_reply_tracking(event)
        activate_core_reply_segmentation(event)
        get_config = getattr(getattr(self, "context", None), "get_config", None)
        astrbot_config = get_config(event.unified_msg_origin) if callable(get_config) else None
        prepare_core_result_decoration(event, astrbot_config=astrbot_config)

    @filter.on_decorating_result(priority=-1000001)
    async def suppress_companion_native_tool_repeat(self, event: AstrMessageEvent):
        """Check the complete final result before AstrBot splits or speaks it."""
        if _is_host_wakeup_event(event):
            return
        state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        result = event.get_result()
        if (not isinstance(state, dict) or not state.get("delivery_guard_active")
                or getattr(getattr(result, "result_content_type", None), "name", None) != "LLM_RESULT"
                or not getattr(result, "chain", None)):
            return
        get_config = getattr(getattr(self, "context", None), "get_config", None)
        if not callable(get_config):
            return
        config = get_config(event.unified_msg_origin)
        settings = config.get("platform_settings") if isinstance(config, Mapping) else None
        if not isinstance(settings, Mapping):
            return
        if (config.get("t2i") or getattr(result, "use_t2i_", False)
                or settings.get("reply_prefix") or settings.get("reply_with_quote")
                or settings.get("reply_with_mention")):
            return
        if event.get_platform_name() == "aiocqhttp":
            try:
                if len(result.get_plain_text()) > int(settings["forward_threshold"]):
                    return
            except (KeyError, TypeError, ValueError):
                return
        from astrbot.core.message.message_event_result import MessageChain
        from .astrbot_host.core_reply_voice import capture_core_voice_message
        from .astrbot_host.core_reply_idempotency import should_drop_native_tool_response

        visible = capture_core_voice_message(event, MessageChain(chain=list(result.chain)))
        if should_drop_native_tool_response(event, visible):
            result.chain.clear()
            state["_turn_delivery_closed"] = True
            restore_core_reply_event(event)
            self._release_ephemeral_turn_when_delivery_done(event, state.get("prepared"), force=True)

    @staticmethod
    def _skip_session_directory_for_event(prepared, event=None) -> bool:
        """Skip session_directory.json persistence for non-whitelisted admin bypass turns."""
        if isinstance(prepared, Mapping):
            if prepared.get("lightweight_presentation_only") is True:
                return True
            decision = prepared.get("group_capability_decision")
            if (
                decision is not None
                and getattr(decision, "is_admin_bypass", False)
                and not getattr(decision, "persist_in_group_directory", True)
            ):
                return True
        if event is not None:
            from .astrbot_host.group_scope_resolver import get_frozen_group_decision
            frozen = get_frozen_group_decision(event)
            if frozen is not None and (
                frozen.lightweight_presentation_only
                or (frozen.is_admin_bypass and not frozen.persist_in_group_directory)
            ):
                return True
        return False

    def _observe_session(self, event: AstrMessageEvent) -> None:
        state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA) if callable(getattr(event, "get_extra", None)) else None
        prepared = state.get("prepared") if isinstance(state, dict) else None
        if self._skip_session_directory_for_event(prepared, event):
            return
        try:
            self.staging.session_topology.schedule_observe(event)
        except Exception:
            logger.warning("[CompanionV2] 会话目录更新失败", exc_info=True)

    @staticmethod
    def _skip_group_observation_for_prepared(prepared, event=None) -> bool:
        if isinstance(prepared, Mapping):
            if prepared.get("lightweight_presentation_only") is True:
                return True
            decision = prepared.get("group_capability_decision")
            if decision is not None and not getattr(decision, "persist_in_group_directory", True):
                return True
        if event is not None:
            from .astrbot_host.group_scope_resolver import get_frozen_group_decision
            frozen = get_frozen_group_decision(event)
            if frozen is not None and (
                frozen.lightweight_presentation_only or not frozen.persist_in_group_directory
            ):
                return True
        return False

    def _release_ephemeral_turn_when_delivery_done(self, event, prepared=None, *, force: bool = False) -> None:
        """Idempotently release an ephemeral group turn lease once delivery and any tail task finish."""
        state = (
            event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            if event is not None and callable(getattr(event, "get_extra", None))
            else None
        )
        if prepared is None and isinstance(state, dict):
            prepared = state.get("prepared")
        if not isinstance(prepared, dict) or prepared.get("_ephemeral_turn_released"):
            return
        if prepared.get("_ephemeral_route_key") is None:
            return
        if not force and isinstance(state, dict) and (
            state.get("_presence_agent_running") or state.get("_presence_stream_active")
        ):
            return
        session = getattr(self.staging, "session", None)
        rel = getattr(session, "release_ephemeral_turn_for_prepared", None)
        if not callable(rel):
            return
        pending_tail_tasks: list[Any] = []
        if isinstance(state, dict):
            tail = state.get("_post_delivery_task")
            if tail is not None and callable(getattr(tail, "done", None)) and not tail.done():
                pending_tail_tasks.append(tail)
            deferred_stickers = state.get("_deferred_sticker_tasks")
            if isinstance(deferred_stickers, set):
                for stk_task in tuple(deferred_stickers):
                    if stk_task is not None and callable(getattr(stk_task, "done", None)) and not stk_task.done():
                        pending_tail_tasks.append(stk_task)
        if pending_tail_tasks:
            attached = state.setdefault("_ephemeral_tail_release_tasks", set())
            attached_any = False
            for pending_task in pending_tail_tasks:
                if pending_task in attached:
                    attached_any = True
                    continue
                attached.add(pending_task)
                try:
                    pending_task.add_done_callback(
                        lambda _t, _ev=event, _prep=prepared: self._release_ephemeral_turn_when_delivery_done(
                            _ev, _prep
                        )
                    )
                    attached_any = True
                except Exception:
                    attached.discard(pending_task)
            if attached_any:
                return
        try:
            rel(prepared)
        except Exception:
            pass

    def _observe_core_phase(self, prepared, state):
        if self._skip_group_observation_for_prepared(prepared):
            if isinstance(prepared, Mapping) and state in ("completed", "failed", "absorbed"):
                session = getattr(self.staging, "session", None)
                context = prepared.get("context")
                runtime = getattr(session, "runtime", None) or getattr(self.staging, "runtime", None)
                if context is not None and runtime is not None:
                    try:
                        from companion_v2.conversation.native_turns import end_inflight_turn
                        end_inflight_turn(runtime, context.key, prepared.get("turn_id"), role_owner=context)
                    except Exception:
                        pass
                steering_handle = prepared.get("steering_handle")
                if steering_handle is not None:
                    try:
                        coordinator = getattr(session, "reply_steering", None)
                        if coordinator is not None and callable(getattr(coordinator, "finish_turn", None)):
                            coordinator.finish_turn(steering_handle.session_key, handle=steering_handle)
                        elif callable(getattr(steering_handle, "mark_completed", None)):
                            steering_handle.mark_completed()
                        else:
                            from .astrbot_host.core_reply_steering import finish_steering_turn
                            finish_steering_turn(steering_handle, coordinator=coordinator)
                    except Exception:
                        pass
                if state in ("failed", "absorbed"):
                    release_ephem = getattr(session, "release_ephemeral_turn_for_prepared", None)
                    if callable(release_ephem):
                        try:
                            release_ephem(prepared)
                        except Exception:
                            pass
            return
        observer = getattr(getattr(self.staging, "session", None), "core_reply_observations", None)
        phase = getattr(observer, "phase", None)
        if isinstance(prepared, dict) and callable(phase):
            try:
                # phase() only queues background observation, like output().
                phase(prepared, state)
            except Exception:
                pass

    def _observe_core_failure(self, event):
        state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        prepared = state.get("prepared") if isinstance(state, dict) else None
        if not isinstance(prepared, dict) or state.get("_generation_failure_observed"):
            return
        state["_generation_failure_observed"] = True
        self._observe_core_phase(prepared, "failed")
        logger.info("[CompanionV2] AstrBot 核心回复阶段结束 event_ref=%s generation_state=failed",
                    prepared.get("event_ref", "unknown"))

    def _finalize_trailing_user_feedback(self, prepared_meta, trailing_meta):
        """Finalize deferred style/sticker feedback post-LLM.

        When ``trailing_meta.present`` is True, Main LLM's ``user_feedback``
        (including explicit absence/null) is strictly authoritative and regex
        fallbacks do NOT fire. When ``trailing_meta.present`` is False, the
        deferred regex fallback runs cleanly post-LLM.
        """
        if not isinstance(prepared_meta, dict) or self._skip_group_observation_for_prepared(prepared_meta):
            return
        session = getattr(self.staging, "session", None)
        observer = getattr(session, "core_reply_observations", None)
        finalize = getattr(observer, "finalize_feedback", None)
        if callable(finalize):
            try:
                finalize(prepared_meta, trailing_meta=trailing_meta)
                return
            except Exception:
                pass
        user_feedback = getattr(trailing_meta, "user_feedback", None)
        if isinstance(user_feedback, dict):
            self._apply_trailing_user_feedback(prepared_meta, user_feedback)

    def _apply_trailing_user_feedback(self, prepared_meta, user_feedback):
        """Route authoritative trailing ``<pc_meta>`` ``user_feedback`` to style/sticker owners."""
        if not isinstance(prepared_meta, dict) or not isinstance(user_feedback, dict):
            return
        context = prepared_meta.get("context")
        if context is None:
            return
        target = user_feedback.get("target")
        session = getattr(self.staging, "session", None)
        application = getattr(session, "application", None)
        observer = getattr(session, "core_reply_observations", None)
        at = self.staging.now()

        def _apply():
            if target == "style":
                messages = getattr(application, "messages", None)
                expression = getattr(messages, "expression_style_context", None)
                runtime = getattr(self.staging, "runtime", None)
                if expression is None or runtime is None:
                    return
                from companion_v2.execution.models import digest
                from companion_v2.expression.feedback import apply_authoritative_user_feedback
                with runtime.transaction() as connection:
                    apply_authoritative_user_feedback(
                        connection,
                        owner_key=digest(expression.catalog.role_owner(context)),
                        scope_key=digest(context.scope),
                        channel=context.scope.kind.value,
                        user_feedback=user_feedback,
                        received_at=at,
                    )
            elif target == "sticker":
                semantic = getattr(application, "semantics", None) or getattr(
                    getattr(application, "tools", None), "semantic", None
                )
                prefs = getattr(semantic, "reaction_preferences", None)
                if prefs is None:
                    return
                prefs.apply_authoritative_feedback(
                    context,
                    event_key=str(prepared_meta.get("event_id") or prepared_meta.get("turn_id") or ""),
                    user_feedback=user_feedback,
                    at=at,
                )

        submit = getattr(observer, "submit", None)
        if callable(submit):
            try:
                submit(_apply)
                return
            except Exception as error:
                logger.warning(
                    "[CompanionV2] 末尾反馈入队失败，改走后台线程落盘 target=%s error_type=%s",
                    target, type(error).__name__,
                )
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            try:
                _apply()
            except Exception as error:
                logger.warning(
                    "[CompanionV2] 末尾反馈同步落盘失败 target=%s error_type=%s",
                    target, type(error).__name__,
                )
            return
        tasks = getattr(self, "_trailing_feedback_tasks", None)
        if tasks is None:
            tasks = set()
            self._trailing_feedback_tasks = tasks
        task = loop.create_task(asyncio.to_thread(_apply), name="companion-v2:trailing-user-feedback")
        tasks.add(task)

        def _on_feedback_done(done: asyncio.Task) -> None:
            tasks.discard(done)
            if done.cancelled():
                return
            exc = done.exception()
            if exc is not None:
                logger.warning(
                    "[CompanionV2] 末尾反馈后台落盘失败 target=%s error_type=%s",
                    target, type(exc).__name__,
                )

        task.add_done_callback(_on_feedback_done)

    @filter.on_llm_response()
    async def observe_companion_model_session(self, event: AstrMessageEvent, response):
        if _is_host_wakeup_event(event):
            self._sanitize_host_wakeup_response(response)
            return
        from .astrbot_host.dsh.provenance import is_internal
        if is_internal(event):
            return
        if response is not None and getattr(response, "role", None) == "assistant":
            has_visible = bool(
                str(getattr(response, "completion_text", "") or "").strip()
                or getattr(response, "tools_call_name", None)
                or is_core_sendable_message(getattr(response, "result_chain", None))
            )
            if has_visible:
                lifecycle = getattr(self, "_private_turn_lifecycle_tracker", None)
                if lifecycle is not None:
                    lifecycle.mark_first_token_or_delivered(event)
        raw_text = ""
        trailing_meta = None
        if (response is not None and getattr(response, "role", None) == "assistant"
                and not getattr(response, "is_chunk", False)):
            from companion_v2.conversation.text_processing import (
                strip_boundary_flag_protocol, strip_closing_protocol,
                strip_trailing_meta_protocol,
            )
            from companion_v2.conversation.trailing_meta import extract_trailing_meta
            orig_completion = getattr(response, "completion_text", "") or ""
            chain_parts = getattr(getattr(response, "result_chain", None), "chain", ()) or ()
            raw_text = orig_completion or "".join(
                part.text for part in chain_parts if type(getattr(part, "text", None)) is str
            )
            # 兜底收割：即使 provider 包装器没装上（非语音策略或第三方改动链路），
            # 这里也先把 <pc_instr> 收进回合缓存，再把标签从可见文本里剥掉。
            from .astrbot_host.core_reply_voice import remember_core_voice_instructions
            remember_core_voice_instructions(event, raw_text)
            _, trailing_meta = extract_trailing_meta(raw_text)
            state_pre = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            prepared_pre = None
            if isinstance(state_pre, dict):
                state_pre["_trailing_meta"] = trailing_meta
                prepared_pre = state_pre.get("prepared")
                if isinstance(prepared_pre, dict) and trailing_meta.present:
                    prepared_pre["trailing_meta"] = trailing_meta.to_dict()
                    if trailing_meta.room_hint is not None:
                        prepared_pre["room_hint"] = dict(trailing_meta.room_hint)
            # Strip invisible tags before reaction/voice/history observers run so
            # extract_reply_intent cannot swallow them before capture and no tag
            # ever leaks into voice capture, native history, or observer.output.
            from .astrbot_host.group_scope_resolver import get_frozen_group_decision
            unmanaged_turn = not isinstance(state_pre, dict)
            pre_decision = (
                (prepared_pre.get("group_capability_decision") if isinstance(prepared_pre, Mapping) else None)
                or get_frozen_group_decision(event)
            )
            strip_partial_protocols = (
                not unmanaged_turn
                and pre_decision is not None
                and (
                    not pre_decision.allow_segmentation
                    or not pre_decision.allow_voice
                    or not pre_decision.allow_companion_prompt_and_tools
                )
            )
            if unmanaged_turn or strip_partial_protocols:
                from companion_v2.conversation.protocol_floor import strip_unhandled_companion_protocols
                allow_split = False if unmanaged_turn else pre_decision.allow_segmentation
                allow_voice = False if unmanaged_turn else pre_decision.allow_voice
                allow_reply_target = False if unmanaged_turn else pre_decision.allow_companion_prompt_and_tools
                stripped_text = strip_unhandled_companion_protocols(
                    orig_completion,
                    allow_split=allow_split,
                    allow_voice=allow_voice,
                    allow_reply_target=allow_reply_target,
                )
            else:
                stripped_text = strip_boundary_flag_protocol(
                    strip_closing_protocol(strip_trailing_meta_protocol(orig_completion))
                )
            if stripped_text != orig_completion:
                response.completion_text = stripped_text
            for part in chain_parts:
                if type(getattr(part, "text", None)) is str:
                    if unmanaged_turn or strip_partial_protocols:
                        cleaned_part = strip_unhandled_companion_protocols(
                            part.text,
                            allow_split=allow_split,
                            allow_voice=allow_voice,
                            allow_reply_target=allow_reply_target,
                        )
                    else:
                        cleaned_part = strip_boundary_flag_protocol(
                            strip_closing_protocol(strip_trailing_meta_protocol(part.text))
                        )
                    if cleaned_part != part.text:
                        part.text = cleaned_part
        from .astrbot_host.core_reply_reaction_delivery import observe_core_reaction_response
        observe_core_reaction_response(event, response)
        from .astrbot_host.core_reply_cleanup import clean_reply_text
        if (response is not None and getattr(response, "role", None) == "assistant"
                and not getattr(response, "is_chunk", False)):
            text = getattr(response, "completion_text", "") or ""
            cleaned, removed = clean_reply_text(text)
            if removed:
                logger.info("[CompanionV2] 回复自重复清理 removed=%s", removed)
                response.completion_text = cleaned
                for part in getattr(getattr(response, "result_chain", None), "chain", ()) or ():
                    if type(getattr(part, "text", None)) is str:
                        part.text, _ = clean_reply_text(part.text)
            state_meta = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            prepared_meta = state_meta.get("prepared") if isinstance(state_meta, dict) else None
            if (isinstance(prepared_meta, dict) and trailing_meta is not None
                    and not getattr(response, "tools_call_name", ())):
                if prepared_meta.get("channel") == "private":
                    if trailing_meta.closing is True:
                        try:
                            from .astrbot_host.core_reply_closing import record_assistant_closing
                            closing_source = (cleaned + "<pc_closing/>") if removed else raw_text
                            await asyncio.to_thread(
                                record_assistant_closing,
                                self.staging.runtime,
                                prepared_meta.get("context"),
                                reply_text=closing_source,
                                at=self.staging.now(),
                                explicit_closing=True,
                            )
                        except Exception:
                            pass
                    if trailing_meta.boundary in ("push", "harassment"):
                        try:
                            now = self.staging.now()
                            await asyncio.to_thread(
                                self._harassment_guard().record_model_tag,
                                self.staging.runtime,
                                scope=self._harassment_scope(event),
                                user_id=self._harassment_user(event),
                                reason=trailing_meta.boundary_reason,
                                level=trailing_meta.boundary,
                                now=now.timestamp() if hasattr(now, "timestamp") else None,
                            )
                        except Exception:
                            pass
                skip_group_meta = self._skip_group_observation_for_prepared(prepared_meta, event)
                if not skip_group_meta:
                    self._finalize_trailing_user_feedback(prepared_meta, trailing_meta)
                if trailing_meta.room_hint is not None and not skip_group_meta:
                    try:
                        from .astrbot_host.external_ownership import dispatch_room_hint
                        runtime = getattr(self.staging, "runtime", None)
                        installation_id = getattr(runtime, "installation_id", "")
                        if installation_id:
                            dispatch_room_hint(
                                installation_id,
                                prepared_meta.get("context"),
                                trailing_meta.room_hint,
                                turn_id=str(prepared_meta.get("turn_id") or ""),
                                at=self.staging.now(),
                            )
                    except Exception:
                        pass
                    try:
                        from .astrbot_host.extension_bus import extension_bus_for
                        bus = extension_bus_for(getattr(self, "context", None))
                        if bus is not None and bus.events.has_subscribers("role.state_changed"):
                            meta_ctx = prepared_meta.get("context")
                            meta_scope = getattr(getattr(meta_ctx, "scope", None), "kind", None)
                            meta_role_id = str(
                                getattr(getattr(getattr(meta_ctx, "role_binding", None), "role", None), "subject_id", "") or ""
                            ).strip()
                            bus.emit_event_nowait("role.state_changed", {
                                "kind": "room_hint",
                                "source": "trailing_meta",
                                "room_hint": dict(trailing_meta.room_hint),
                                "turn_id": str(prepared_meta.get("turn_id") or ""),
                                "role_id": meta_role_id,
                                "scope_kind": getattr(meta_scope, "value", "private"),
                                "context_key": getattr(meta_ctx, "key", ""),
                            })
                    except Exception:
                        pass
        from .astrbot_host.core_reply_voice import clean_core_voice_response_text, observe_core_voice_response
        observe_core_voice_response(event, response)
        post_removed = clean_core_voice_response_text(event, response)
        if post_removed:
            logger.info("[CompanionV2] 语音解析后回复自重复清理 removed=%s", post_removed)
        dsh = getattr(self, "_dsh_tasks", None)
        if dsh is not None:
            dsh.decorate_response(event, response)
        observe_native_host_response(self.staging, event, response)
        observe_core_llm_response(event, response)
        if response is not None and getattr(response, "role", None) == "assistant":
            state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            prepared = state.get("prepared") if isinstance(state, dict) else None
            observer = getattr(getattr(self.staging, "session", None), "core_reply_observations", None)
            if observer is not None and isinstance(prepared, dict):
                group_decision = prepared.get("group_capability_decision")
                skip_observation = (
                    prepared.get("lightweight_presentation_only") is True
                    or prepared.get("context") is None
                    or (
                        group_decision is not None
                        and not getattr(group_decision, "persist_in_group_directory", True)
                    )
                )
                if not skip_observation:
                    observer.output(prepared, getattr(response, "completion_text", "") or "")
            if not self._skip_session_directory_for_event(prepared, event):
                self._observe_session(event)

    @filter.on_decorating_result(priority=-999999)
    async def observe_companion_native_presentation(self, event: AstrMessageEvent):
        if _is_host_wakeup_event(event):
            return
        observe_native_host_result(self.staging, event)

    @filter.on_decorating_result(priority=100000)
    async def observe_companion_context_reset(self, event: AstrMessageEvent):
        if _is_host_wakeup_event(event):
            return
        result = await self.staging.observe_context_reset(event)
        if result.failure is not None:
            logger.warning("[CompanionV2] 窗口临时上下文清理失败 code=%s", result.failure.code)
        elif result.unwrap().get("handled") and not result.unwrap().get("replayed"):
            target_for_event = getattr(self.staging, "target_for_event", None)
            reset_target = None
            if callable(target_for_event):
                try:
                    reset_target = target_for_event(event)
                except Exception:
                    reset_target = None
            if reset_target is not None:
                try:
                    self._clear_private_held_images_for_target(reset_target)
                except Exception:
                    pass
            self._clear_session_outbound_images_for_reset(target=reset_target, event=event)
            reset_guard = getattr(self, "_core_followup_guard", None)
            reset_umo = str(getattr(event, "unified_msg_origin", "") or "").strip()
            if reset_guard is not None and reset_umo:
                reset_guard.clear_group_turn_ledger(reset_umo)
            kv_guard = getattr(self, "_kv_prefix_drift_guard", None)
            if kv_guard is not None:
                from .astrbot_host.kv_prefix_drift_guard import forget_core_request_kv_prefix_window
                forget_core_request_kv_prefix_window(kv_guard, target=reset_target, event=event)
            compaction_rt = getattr(self, "_core_wire_compaction_runtime", None)
            if compaction_rt is not None:
                umo = str(getattr(event, "unified_msg_origin", "") or "").strip()
                if umo:
                    discard_scope = getattr(compaction_rt, "discard_scope", None)
                    if callable(discard_scope):
                        discard_scope(umo)
                    try:
                        await asyncio.to_thread(compaction_rt.handle_store.clear_scope, umo, prefix_match=True)
                    except Exception as error:
                        logger.warning("[CompanionV2] 工具结果清理失败 error_type=%s", type(error).__name__)
            logger.info("[CompanionV2] 窗口临时上下文已清理")

    async def terminate(self) -> None:
        async def _run_cleanup(label: str, action) -> None:
            try:
                outcome = action()
                if inspect.isawaitable(outcome):
                    await outcome
            except Exception as error:
                logger.warning("[CompanionV2] %s停机清理失败 error_type=%s", label, type(error).__name__)

        async def _cancel_task(label: str, attr: str) -> None:
            task = getattr(self, attr, None)
            setattr(self, attr, None)
            if task is None or task.done():
                return
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            except Exception as error:
                logger.warning("[CompanionV2] %s停机清理失败 error_type=%s", label, type(error).__name__)

        compaction = getattr(self, "_core_wire_compaction_runtime", None)
        if compaction is not None:
            await _run_cleanup("历史压缩", compaction.shutdown_warm_compaction)

        dsh_tasks = getattr(self, "_dsh_tasks", None)
        self._dsh_tasks = None
        if dsh_tasks is not None:
            await _run_cleanup("DSH 后台任务", dsh_tasks.close)

        async def _cancel_pre_reply() -> None:
            from .astrbot_host.qq_pre_reply_reaction import cancel_all_pre_reply_reactions
            await cancel_all_pre_reply_reactions()

        await _run_cleanup("QQ 预回复表情", _cancel_pre_reply)

        async def _drain_post_delivery() -> None:
            from .astrbot_host.core_reply import drain_or_cancel_post_delivery_chains
            await drain_or_cancel_post_delivery_chains(timeout=2.0)

        await _run_cleanup("异步后置媒体投递", _drain_post_delivery)
        notices = tuple(getattr(self, "_silent_core_notices", ()))
        if notices:
            async def _cancel_notices() -> None:
                for notice in notices:
                    notice.cancel()
                await asyncio.gather(*notices, return_exceptions=True)

            await _run_cleanup("静默核心通知", _cancel_notices)

        extension_api = getattr(self, "extension_api", None)
        close_memory = getattr(extension_api, "close_memory_providers", None)
        if callable(close_memory):
            await _run_cleanup("外部记忆提供方", close_memory)
        close_extensions = getattr(extension_api, "close_extensions", None)
        if callable(close_extensions):
            await _run_cleanup("通用扩展微内核", close_extensions)

        debounce_manager = getattr(self, "_private_debounce", None)
        if debounce_manager is not None:
            await _run_cleanup("私聊防抖", debounce_manager.close)

        group_debounce_manager = getattr(self, "_group_debounce", None)
        if group_debounce_manager is not None:
            await _run_cleanup("群聊防抖", group_debounce_manager.close)

        bare_cache = getattr(self, "_recent_bare_image_cache_store", None)
        self._recent_bare_image_cache_store = None
        if bare_cache is not None:
            await _run_cleanup("群聊裸图缓存", bare_cache.clear)

        event_loop_watchdog = getattr(self, "_event_loop_watchdog", None)
        self._event_loop_watchdog = None
        if event_loop_watchdog is not None:
            await _run_cleanup("事件循环卡顿哨兵", event_loop_watchdog.stop)

        followup_guard = getattr(self, "_core_followup_guard", None)
        if followup_guard is not None:
            await _run_cleanup("核心追发媒体保护", followup_guard.close)

        turn_lifecycle = getattr(self, "_private_turn_lifecycle_tracker", None)
        self._private_turn_lifecycle_tracker = None
        if turn_lifecycle is not None:
            await _run_cleanup("私聊轮次生命周期", turn_lifecycle.close)

        await _cancel_task("会话设置预热任务", "_session_settings_warm_task")
        credential_watch = getattr(self, "_qzone_credential_watch", None)
        self._qzone_credential_watch = None
        if credential_watch is not None:
            await _run_cleanup("空间凭据监听", credential_watch.close)

        qzone_publisher = getattr(self, "_qzone_life_publisher", None)
        self._qzone_life_publisher = None
        if qzone_publisher is not None:
            await _run_cleanup("生活说说", qzone_publisher.close)

        video_fusion = getattr(self, "_video_fusion_service", None)
        self._video_fusion_service = None
        if video_fusion is not None:
            await _run_cleanup("视频通道", video_fusion.close)

        await _cancel_task("宿主启动任务", "_host_start_task")

        automatic_backup = getattr(self, "_automatic_backup", None)
        self._automatic_backup = None
        if automatic_backup is not None:
            await _run_cleanup("自动滚动备份", automatic_backup.close)

        kv_guard = getattr(self, "_kv_prefix_drift_guard", None)
        self._kv_prefix_drift_guard = None
        if kv_guard is not None:
            await _run_cleanup("KV 前缀观测", kv_guard.clear)

        retire_reset_marker = getattr(self, "_retire_context_reset_marker", None)
        self._retire_context_reset_marker = None
        if retire_reset_marker is not None:
            await _run_cleanup("上下文重置钩子", retire_reset_marker)

        setup_api = (getattr(self.staging, "_setup_api", None)
                     or getattr(getattr(self.staging, "web_api", None), "setup", None))
        if setup_api is not None and callable(getattr(setup_api, "aclose", None)):
            await _run_cleanup("设置测试任务", setup_api.aclose)

        try:
            from .astrbot_host.native_perception_api import NativePerceptionWebAPI
            await NativePerceptionWebAPI.acancel_prewarm(self.staging)
        except Exception as error:
            logger.warning("[CompanionV2] 感知预热任务停机清理失败 error_type=%s", type(error).__name__)
        try:
            try:
                async def _flush_laya_ledger() -> None:
                    from companion_v2.decision.service import shutdown_laya_ledger_writer_async
                    await shutdown_laya_ledger_writer_async(timeout=1.5)

                async def _terminate_staging() -> None:
                    await self.staging.terminate()
                    logger.info("[CompanionV2] 共享宿主已停止" if self.staging.runtime is None
                                else "[CompanionV2] 共享宿主正在收尾")

                await _run_cleanup("Laya 账本", _flush_laya_ledger)
                await _run_cleanup("共享宿主", _terminate_staging)
            finally:
                async def _close_huawei() -> None:
                    from .astrbot_host.huawei_health.service import close_all_huawei_health_services
                    await close_all_huawei_health_services()

                async def _close_laya() -> None:
                    from .astrbot_host.laya_client import shutdown_laya_resources
                    await shutdown_laya_resources()

                def _close_balance() -> None:
                    from .astrbot_host.service_balance_script import shutdown_balance_script_workers
                    shutdown_balance_script_workers()

                await _run_cleanup("华为健康服务", _close_huawei)
                await _run_cleanup("Laya 资源", _close_laya)
                await _run_cleanup("余额脚本线程池", _close_balance)
        finally:
            laya_port = getattr(self, "_laya_decision_port", None)
            self._laya_decision_port = None
            if laya_port is not None:
                try:
                    from companion_v2.decision.port import unregister_laya_decision_port
                    unregister_laya_decision_port(laya_port, host_context=getattr(self, "context", None))
                except Exception:
                    pass
            global _ACTIVE_EXTENSION_API
            if _ACTIVE_EXTENSION_API is getattr(self, "extension_api", None):
                _ACTIVE_EXTENSION_API = None
            # Preserve the module graph during a deferred drain. Retire this
            # instance's path ownership once, even if an old stop is retried.
            if not getattr(self, "_imports_retired", False):
                retire_plugin_imports(_PLUGIN_ROOT, __name__, path_inserted=_CORE_PATH_INSERTED,
                                      entry_globals=globals(),
                                      preserve_modules=getattr(self.staging, "runtime", None) is not None)
                self._imports_retired = True
