"""One application serving private owners and independently authorized groups."""

import asyncio
from collections import Counter, OrderedDict, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
import json
import logging
import re
from uuid import uuid4

from companion_v2.adapters.astrbot.application import AstrBotCompanionHost
from companion_v2.adapters.astrbot.memory_identity import (
    ADAPTER_PLATFORM_NAME_METADATA_PREFIX as _ADAPTER_PLATFORM_NAME_METADATA_PREFIX,
    CanonicalMemoryIdentity,
    RUNTIME_SELF_ID_METADATA_PREFIX as _RUNTIME_SELF_ID_METADATA_PREFIX,
    SCOPE_DIVERGENT_SELF_ID_PLATFORMS as _SCOPE_DIVERGENT_SELF_ID_PLATFORMS,
    adapter_platform_name_storage_key as _adapter_platform_name_storage_key,
    bridge_adapter_platform_name,
    bridge_runtime_self_id,
    clean_concrete_runtime_self_id as _clean_concrete_runtime_self_id,
    clean_runtime_self_id as _clean_runtime_self_id,
    event_adapter_platform_name as _event_adapter_platform_name,
    event_runtime_scope_kind as _event_runtime_scope_kind,
    event_runtime_self_id as _event_runtime_self_id,
    flush_bridge_identity_persistence,
    is_main_thread_sync_sqlite_guard_error,
    lookup_bridge_cached_or_stored_runtime_self_id,
    normalize_identity_scope_kind as _normalize_runtime_scope_kind,
    probe_platform_adapter_name as _probe_platform_adapter_name,
    probe_platform_runtime_self_id as _probe_platform_runtime_self_id,
    remember_bridge_runtime_self_id,
    resolve_astrbot_adapter_platform_name,
    resolve_astrbot_memory_identity,
    resolve_astrbot_memory_identity_with_adapter,
    runtime_self_id_storage_key as _runtime_self_id_storage_key,
    store_bridge_adapter_platform_name,
    store_bridge_runtime_self_id,
)
from companion_v2.adapters.astrbot.memory_owner import memory_owner_provider
from companion_v2.adapters.astrbot.memory_push import memory_push_provider
from companion_v2.adapters.astrbot.native import (
    NativeConversationInput, NativePrivateBridge, bounded_native_lookup, event_account_id,
    event_peer_id, event_session_id, event_native_client, native_client_connected, native_id, native_user_subject_id,
    platform_client_matches,
    supported_platform_name,
)
from companion_v2.adapters.astrbot.group import NativeGroupBridge, _is_sticker_segment
from companion_v2.adapters.astrbot.onebot import OneBotPrivateSender
from companion_v2.adapters.astrbot.onebot_group import OneBotGroupSender
from companion_v2.adapters.astrbot.platform_sender import AstrBotPlatformSender
from companion_v2.adapters.astrbot.presence import native_presence_port
from companion_v2.adapters.astrbot.provider import AstrBotTextProvider, REPLY_TASK_CAPABILITIES
from companion_v2.configuration.store import open_configuration_store
from companion_v2.adapters.astrbot.provider_catalog import (TextProviderSettings, apply_global_fallback_profiles,
    assemble_providers, attach_native_video, loaded_routing)
from companion_v2.model_gateway.pricing import tariff_resolver_for
from companion_v2.adapters.astrbot.tools import CompositeAstrBotToolPort
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.conversation.content.authoring_tasks import authoring_output_budget, authoring_profiles
from companion_v2.conversation.delivery import DeliveryReceipt, LocalSender
from companion_v2.conversation.messages import REPLY_KIND
from companion_v2.conversation.multimodal_gate import MULTIMODAL_GATE_DEFAULTS, resolve_gate_engine
from companion_v2.conversation.pokes import poke_reply_profile
from companion_v2.conversation.participation import group_participation_settings
from companion_v2.conversation.group_timing import strip_address_markers
from companion_v2.conversation.group_debounce_settings import (
    from_legacy_host_config as group_debounce_from_host_config,
)
from companion_v2.conversation.reply_settings import (
    GROUP, expression_prompt_sections, private_debounce_settings,
)
from companion_v2.conversation.private_debounce import (
    DEFAULTS as PRIVATE_DEBOUNCE_DEFAULTS, Policy as PrivateDebouncePolicy,
)
from companion_v2.conversation.private_reply_decision import (
    DEFAULTS as PRIVATE_REPLY_DECISION_DEFAULTS, Settings as PrivateReplyDecisionSettings,
)
from companion_v2.conversation.media.review_service import image_review_profile
from companion_v2.conversation.media.context_caption import context_caption_profile
from companion_v2.conversation.media.image_narration import image_narration_profile
from companion_v2.conversation.media.video.narration import video_narration_profile
from companion_v2.conversation.media.understanding import intake_settings as file_intake_settings
from companion_v2.screen.interpretation import screen_interpretation_profile
from companion_v2.device.action_service import phone_profile
from companion_v2.reality.model_profile import reality_text_profile
from .settings import HostControlError
from .display_names import event_person_names
from .group_standing import group_sender_standing
from .huawei_health.service import get_huawei_health_service_for_root
from companion_v2.conversation.voice_reply import VoiceReplyDelivery
from companion_v2.storage.read_cache import cached_read
from companion_v2.execution.models import Lane, ProviderBinding, TaskContext, TaskError, digest, require, stamp
from companion_v2.foundation.outcome import Failure, Outcome
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, AuthorizationTier
from companion_v2.identity_policy.personas import ConversationRoute
from companion_v2.identity_policy.personas import RuntimeIdentity
from companion_v2.model_gateway.fallbacks import fallback_ids
from companion_v2.model_gateway.image_prompt_profile import image_prompt_authoring_profile
from companion_v2.model_gateway.models import MAX_MODEL_OUTPUT_TOKENS, ModelTaskProfile, provider_supports_task
from companion_v2.model_gateway.output_defaults import with_thinking_margins
from companion_v2.model_gateway.routing import configuration_fields
from companion_v2.memory.reflection import reflection_profile
from companion_v2.proactive.service import contact_profile, persona_judge_profile, plan_profile
from companion_v2.role_work.journal.writing import writing_profiles
from companion_v2.role_work.reader import reading_profile
from companion_v2.role_work.state.maintenance import state_output_budget, state_profile
from companion_v2.agenda.planning import planning_profile
from .weather_settings import configured_weather_ports
from companion_v2.role_work.growth.progress import growth_progress_profile
from companion_v2.role_work.journal.self_review_service import self_review_profile
from companion_v2.expression.style_service import expression_learning_profile
from companion_v2.expression.review import expression_review_profile
from companion_v2.conversation.relay_settings import configuration_fields as relay_configuration_fields
from .multi_authority import HOST_ID
from .live_provider_catalog import (
    catalog_signature as live_catalog_signature,
    get_live_provider,
    live_provider_ids_if_available,
)
from .model_settings import (
    PROVIDER_OUTPUT_FLOOR,
    background_reasoning_policy_resolver,
    background_thinking_output_cap_resolver,
    background_streaming_policy_resolver,
    conversation_provider_resolver,
    host_fallback_provider_resolver,
    live_global_auto_provider,
)
from .group_settings import GroupTarget
from .group_admission import group_trigger_facts, mentioned_account_ids, mentioned_other_account_ids
from .group_roster import cached_group_people
from .group_courtesy import GroupCourtesy, hold_reason, require_group_courtesy
from .audio.qq_voice import wrap_qq_voice_renderer
from .voice import NativeVoiceReply, singsing_config_origin, singsing_route_available
from .relay_tools import RelayToolPort


_WILDCARD_TARGET_TABLES = frozenset({"runtime_metadata", "conversation_routes", "persona_binding_events"})
logger = logging.getLogger(__name__)


async def _finalize_proactive_ability_signals(
    ability_signals,
    *,
    win_check,
    win_key: str,
    account_id: str = "",
    role_id: str = "",
    scope_key: str = "",
):
    """Re-verify proactive.ability grants off the event loop and fail-closed on empty/revoked versions."""
    if not callable(win_check) or not str(win_key or "").strip():
        return []
    verified = []
    clean_acct = str(account_id or "").strip()
    clean_role = str(role_id or "").strip()
    clean_scope = str(scope_key or "").strip()
    if clean_acct or clean_role or clean_scope:
        probe_ver = "proactive.ability:host_ctx:" + json.dumps(
            [clean_acct, clean_role, clean_scope], ensure_ascii=False, separators=(",", ":"),
        )
    else:
        probe_ver = "proactive.ability:"
    for sig in ability_signals:
        if not isinstance(sig, dict):
            continue
        if callable(win_check) and win_key:
            lookup_id = str(sig.get("extension_id") or sig.get("source_plugin") or "").strip()
            if not lookup_id:
                continue
            auth_ver = await asyncio.to_thread(win_check, lookup_id, win_key, probe_ver)
            if not auth_ver:
                continue
            sig["_authorization_version"] = auth_ver
            sig["source_plugin"] = lookup_id
        verified.append(sig)
    return verified


def persona_conversation(conversation_id, role):
    # Native conversation IDs alone would let raw sources from persona A appear
    # to belong to B after a switch. Preserve an immutable scope for each role.
    return conversation_id + ":v2-role:" + digest(role.subject_id)


def _confirm_current_persona_projection(bridge, account, selected, projection, instruction):
    fingerprint = digest(instruction)
    if fingerprint != projection.instruction_hash:
        # A prompt edit does not change the mapped character. Keep current
        # metadata so each live turn can compare against its captured text.
        projection = replace(projection, instruction_hash=fingerprint)
        if ((account.bot_id, selected) in bridge.personas
                or (account.bot_id, "[%None]") not in bridge.personas):
            bridge.personas[(account.bot_id, selected)] = projection
    return projection


async def _current_native_role(bridge, account, umo):
    """The selected persona ID fixes identity; its current text stays editable."""
    cid, selected, _, projection, instruction = await bridge._selected_role_snapshot(account, umo)
    projection = bridge._confirm_persona_projection(account, selected, projection, instruction)
    return bridge._conversation_key(umo, cid), projection.role, instruction


async def _run_intake_work(operation, *args, **kwargs):
    """Keep a cancelled intake's lock until its SQLite work has settled."""
    worker = asyncio.create_task(asyncio.to_thread(operation, *args, **kwargs))
    try:
        return await asyncio.shield(worker)
    except asyncio.CancelledError:
        # A second cancellation must not release the route while the original
        # worker can still commit. Observe failures but propagate cancellation.
        while not worker.done():
            try:
                await asyncio.shield(worker)
            except asyncio.CancelledError:
                continue
            except Exception:
                break
        if not worker.cancelled():
            worker.exception()
        raise


async def _call_observe_early_async(
    observe_early,
    context,
    *,
    max_attempts: int = 3,
    base_delay: float = 0.05,
    **kwargs,
):
    """Run ``observe_early`` off the asyncio event loop with bounded retry on writer busy."""
    from companion_v2.storage.runtime import StorageWriterBusyError

    attempts = max(1, int(max_attempts))
    for attempt in range(attempts):
        try:
            return await asyncio.to_thread(observe_early, context, **kwargs)
        except StorageWriterBusyError:
            if attempt >= attempts - 1:
                logger.warning(
                    "[CompanionV2] observe_early SQLite writer busy after %d attempts; continuing without blocking",
                    attempts,
                )
                return False
            await asyncio.sleep(float(base_delay) * (attempt + 1))


async def _verify_current_binding(bridge, scope, binding):
    resolved = await asyncio.to_thread(bridge.authority.personas.resolve, scope, observed_at=bridge.now())
    if require(resolved).binding != binding:
        raise TaskError("role_binding_changed", "the native role context was replaced")


class MultiPrivateBridge(NativePrivateBridge):
    def __init__(self, *args, settings, authority, group_quote_loader=None, group_forward_loader=None,
                 group_session_lookup=None,
                 group_component_reader=None, **kwargs):
        self.settings, self.authority = settings, authority
        self.targets = {target.route_key: target for target in settings.targets}
        self._runtime_self_ids: dict[tuple[str, ...], str] = {}
        self._persisted_runtime_self_ids: dict[tuple[str, ...], str] = {}
        self._adapter_platform_names: dict[str, str] = {}
        self._persisted_adapter_platform_names: dict[str, str] = {}
        super().__init__(*args, **kwargs)
        group_options = {**kwargs, "connection_manager": self.connections, "quote_loader": group_quote_loader, "component_reader": group_component_reader,
                         "reply_type": kwargs.get("reply_type") if group_quote_loader is not None else None,
                         "forward_loader": group_forward_loader,
                         "forward_type": kwargs.get("forward_type") if group_forward_loader is not None else None}
        self.groups = MultiGroupBridge(*args, group_targets=settings.group_targets, authority=authority,
                                       settings=settings, group_session_lookup=group_session_lookup, **group_options)

    def _store_adapter_platform_name(self, pid: str, platform_name: str) -> None:
        store_bridge_adapter_platform_name(self, pid, platform_name)

    def adapter_platform_name(self, platform_id: str) -> str:
        """Resolve adapter platform name (e.g. 'qq_official') from live instance, cache, or persisted metadata."""
        return bridge_adapter_platform_name(self, platform_id)

    def _store_runtime_self_id_entry(self, pid: str, aid: str, kind: str, self_id: str) -> None:
        store_bridge_runtime_self_id(self, pid, aid, kind, self_id)

    def _lookup_cached_or_stored_runtime_self_id(self, pid: str, aid: str, kind: str) -> str:
        return lookup_bridge_cached_or_stored_runtime_self_id(self, pid, aid, kind)

    def remember_runtime_self_id(
        self,
        event,
        *,
        platform_id: str = "",
        account_id: str = "",
        scope_kind: str = "",
        persist: bool = True,
    ) -> str:
        """Capture and optionally persist the real adapter ``event.get_self_id()`` and adapter platform name."""
        return remember_bridge_runtime_self_id(
            self,
            event,
            platform_id=platform_id,
            account_id=account_id,
            scope_kind=scope_kind,
            account_id_resolver=event_account_id,
            persist=persist,
        )

    def flush_identity_persistence(self) -> bool:
        """Persist queued adapter-name updates, stale-key invalidations, and runtime self_ids."""
        return flush_bridge_identity_persistence(self)

    def runtime_self_id(self, platform_id: str, account_id: str, scope_kind: str = "") -> str:
        """Look up the real adapter self_id from live probe, cache, persisted metadata, or static rules."""
        return bridge_runtime_self_id(self, platform_id, account_id, scope_kind=scope_kind)

    def remember_private_session(self, event):
        session_id = super().remember_private_session(event)
        try:
            self.remember_runtime_self_id(event, scope_kind="private", persist=False)
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                self.flush_identity_persistence()
            else:
                loop.run_in_executor(None, self.flush_identity_persistence)
        except Exception as exc:
            if is_main_thread_sync_sqlite_guard_error(exc):
                raise
        return session_id

    def sync_settings(self, settings):
        """Replace this bridge's routing snapshot with the confirmed mapping.

        Confirming the first core window adds a precise private target while the
        bridge keeps the wildcard snapshot it was assembled with. Without this,
        ``target_for_scope`` returns the old target and the admission check fails
        with ``host_target_mismatch`` until the plugin is reloaded.
        """
        self.settings = settings
        self.targets = {target.route_key: target for target in settings.targets}
        self.groups.sync_settings(settings)

    def target_for_scope(self, scope):
        if scope.kind is ScopeKind.GROUP:
            return self.groups.target_for_scope(scope)
        target = self.targets.get((scope.platform, scope.account_id, scope.native_scope_id))
        if target is None and scope.kind is ScopeKind.PRIVATE:
            target = self.settings.private_target(scope.platform, scope.account_id, scope.native_scope_id)
        if scope.kind is not ScopeKind.PRIVATE or target is None or target.bot_id != scope.bot_id:
            raise TaskError("host_target_unavailable", "the native private target is not configured")
        return target

    def client(self, scope):
        if scope.kind is ScopeKind.GROUP:
            return self.groups.client(scope)
        self.target_for_scope(scope)
        return super().client(scope)

    @staticmethod
    def _core_reply_non_forward_text(event) -> str:
        """Extract private baseline text (Plain, stickers, Face/Mface, trusted STT) without forwards."""
        from companion_v2.adapters.astrbot.voice_stt import VOICE_TRANSCRIPT_PREFIX, trusted_stt_transcript

        from .telegram_private_media import redact, sticker_label

        message = getattr(event, "message_obj", None)
        stt_text = trusted_stt_transcript(event)
        sticker = sticker_label(event)
        stt_used = False
        pieces = []
        for part in getattr(message, "message", ()):
            kind = getattr(getattr(part, "type", None), "value", getattr(part, "type", None))
            if kind == "Plain" and isinstance(getattr(part, "text", None), str):
                if stt_text and part.text.strip() == "[语音消息]" and not stt_used:
                    pieces.append(VOICE_TRANSCRIPT_PREFIX + stt_text)
                    stt_used = True
                elif sticker and part.text.startswith("Sticker: "):
                    continue
                else:
                    if stt_text and stt_text in part.text:
                        stt_used = True
                    pieces.append(part.text)
            elif kind in ("Face", "Mface"):
                # A sticker is an emotional expression, not an empty message:
                # keep a bounded marker so the model can answer the feeling
                # instead of seeing nothing (or refusing the whole turn).
                pieces.append("[表情]")
        if stt_text and not stt_used:
            pieces.append(VOICE_TRANSCRIPT_PREFIX + stt_text)
        raw_message = getattr(message, "raw_message", None)
        raw_segments = raw_message.get("message") if isinstance(raw_message, Mapping) else None
        if isinstance(raw_segments, list):
            for segment in raw_segments:
                if _is_sticker_segment(segment):
                    pieces.append("[表情包]")
        if sticker:
            pieces.append(sticker)
        return redact(event, "".join(pieces))

    def _resolve_core_actor(self, target, principal, at):
        self.authority.ensure_actor(target)
        return require(self.identities.resolve_authenticated(principal, observed_at=at))

    async def capture_core_reply(self, event):
        """Authenticate a private route for AstrBot's reply path without reading attachments."""
        try:
            if not isinstance(event, self.event_type):
                raise TaskError("host_event_unsupported", "core reply requires a verified native event")
            message, session, meta = event.message_obj, event.session, event.platform_meta
            platform_id = meta.id
            if (getattr(getattr(message, "type", None), "value", None) != "FriendMessage"
                    or getattr(getattr(session, "message_type", None), "value", None) != "FriendMessage"
                    or getattr(message, "group_id", None)):
                raise TaskError("host_scene_unsupported", "core private reply requires a native private route")
            sender, login = event_peer_id(event), event_account_id(event)
            session_id = event_session_id(event)
            account = self.accounts.get((platform_id, login))
            target = self.settings.private_target(platform_id, login, sender)
            if (not supported_platform_name(meta.name) or session.platform_id != platform_id
                    or session.platform_name != platform_id or session.session_id != session_id
                    or event.unified_msg_origin != self._umo(platform_id, session_id)
                    or account is None or target is None or target.bot_id != account.bot_id):
                raise TaskError("host_route_mismatch", "event fields do not identify one registered private route")
            event_client = event_native_client(self.context.get_platform_inst(platform_id), event)
            platform = self.context.get_platform_inst(platform_id)
            if (platform is None or not platform_client_matches(platform, event_client)
                    or not native_client_connected(platform, login)):
                raise TaskError("host_client_mismatch", "private event did not originate from the connected account client")

            connection_lease = self.connections.acquire(account)
            event_id = native_id(message.message_id)
            at = datetime.fromtimestamp(event.created_at, timezone.utc)
            principal = AuthenticatedHostPrincipal(self.installation_id, self.host_id, platform_id,
                                                   sender, account.bot_id, login)
            actor = await _run_intake_work(self._resolve_core_actor, target, principal, at)
            self.connections.assert_current(connection_lease)
            self.remember_private_session(event)
            conversation_id, role, instruction = await self._role(account, sender)
            self.connections.assert_current(connection_lease)
            scope = ScopeRef(self.installation_id, platform_id, ScopeKind.PRIVATE, sender,
                             account.bot_id, login, conversation_id, session_id)
            if not platform_client_matches(self.platform(scope), event_client):
                raise TaskError("host_client_mismatch", "private host account changed during persona lookup")
            self.client(scope)
            if meta.name == "discord":
                from companion_v2.adapters.astrbot.discord_private import restore_reply_images
                await restore_reply_images(event)
                self.connections.assert_current(connection_lease)
            recipients = AudienceRef(scope, (actor.subject,))
            from .core_reply_forwards import (
                combine_text_and_forward_summary, component_kind, get_parsed_forwards,
                top_level_forward_components,
            )
            text = combine_text_and_forward_summary(
                self._core_reply_non_forward_text(event), get_parsed_forwards(event))
            media_counts = ()
            if not text.strip():
                counts = Counter(component_kind(part) for part in getattr(message, "message", ()))
                counts["Forward"] = len(top_level_forward_components(event))
                media_counts = tuple(
                    (kind, counts[kind])
                    for kind in ("Image", "Record", "Video", "File", "Forward")
                    if counts[kind]
                )
            return Outcome.success(NativeConversationInput(
                event_id, principal, ConversationRoute(scope, user=actor.subject), recipients,
                text, at, role, instruction, observation_media_counts=media_counts,
            ))
        except TaskError as error:
            return Outcome.failed(error.code, str(error))
        except Exception:
            return Outcome.failed("host_core_reply_capture_failed", "private route or persona could not be verified")

    async def capture(self, event):
        if getattr(getattr(event.message_obj, "type", None), "value", None) == "GroupMessage":
            captured = await self.groups.capture(event, allow_text_fallback=True)
            if captured.is_success:
                await asyncio.to_thread(self.remember_runtime_self_id, event, scope_kind="group")
            return captured
        message, session, meta = event.message_obj, event.session, event.platform_meta
        if (not isinstance(event, self.event_type)
                or getattr(getattr(message, "type", None), "value", None) != "FriendMessage"
                or getattr(getattr(session, "message_type", None), "value", None) != "FriendMessage"
                or getattr(message, "group_id", None)):
            return await super().capture(event)
        try:
            sender, login = event_peer_id(event), event_account_id(event)
            session_id = event_session_id(event)
            if (not supported_platform_name(meta.name) or session.platform_id != meta.id
                    or session.platform_name != meta.id or session.session_id != session_id
                    or event.unified_msg_origin != f"{meta.id}:FriendMessage:{session_id}"):
                return await super().capture(event)
            target = self.settings.private_target(meta.id, login, sender)
            if target is None:
                return await super().capture(event)
            account = self.accounts.get((meta.id, login))
            platform = self.context.get_platform_inst(meta.id)
            if (account is None or account.bot_id != target.bot_id or platform is None
                    or not platform_client_matches(platform, event_native_client(platform, event))
                    or not native_client_connected(platform, login)):
                raise TaskError("host_client_mismatch", "private event did not originate from its registered Bot account")
            self.authority.ensure_actor(target)
            try:
                await asyncio.to_thread(
                    self.remember_runtime_self_id,
                    event,
                    platform_id=meta.id,
                    account_id=login,
                    scope_kind="private",
                )
            except Exception:
                pass
        except (ValueError, AttributeError, TypeError):
            return await super().capture(event)
        source_lease = self.connections.acquire(account)
        result = await super().capture(event)
        if not result.is_success:
            return result
        try:
            captured = await self._apply_window_link(target, result.unwrap())
            self.connections.assert_current(source_lease)
            return Outcome.success(captured)
        except (TaskError, HostControlError, ValueError, KeyError) as error:
            code = getattr(error, "code", "host_window_link_failed")
            return Outcome.failed(code, str(error))

    async def _apply_window_link(self, target, captured):
        """Apply one explicit user-window merge after the normal native capture."""
        link = self.settings.window_link_for_target(target.target_id)
        if link is None:
            return captured
        primary = self.settings.target(link.primary_target_id)
        if primary.participant_id == "*":
            raise TaskError("host_window_link_invalid", "the primary private window is not concrete")
        account = self.accounts.get((primary.platform_id, primary.account_id))
        if account is None or account.bot_id != primary.bot_id:
            raise TaskError("host_window_link_invalid", "the primary Bot account is not connected")
        primary_lease = self.connections.acquire(account)
        cid, role, instruction = await self._role(account, primary.participant_id)
        self.connections.assert_current(primary_lease)
        if link.mode == "role":
            # Keep the source window and its identity; only the memory owner and
            # character instruction come from the primary role.
            return replace(captured, role=role, instruction=instruction)

        self.authority.ensure_actor(primary)
        actor = self.authority.actor(primary)
        scope = ScopeRef(self.installation_id, primary.platform_id, ScopeKind.PRIVATE,
                         primary.participant_id, primary.bot_id, primary.account_id,
                         cid, primary.participant_id)
        principal = AuthenticatedHostPrincipal(self.installation_id, self.host_id, primary.platform_id,
                                               primary.participant_id, primary.bot_id, primary.account_id)
        return replace(captured, principal=principal,
                       route=ConversationRoute(scope, user=actor.subject),
                       recipients=AudienceRef(scope, (actor.subject,)),
                       role=role, instruction=instruction)

    async def capture_text_only(self, event, *, include_parsed_forwards=True):
        """Keep authenticated group text when optional native media is unavailable."""
        if getattr(getattr(event.message_obj, "type", None), "value", None) != "GroupMessage":
            return Outcome.failed("host_scene_unsupported", "text-only fallback requires a native group event")
        # 文本化捕获把每个视频折成一行「[视频不可用]」，位置到那一刻就不在任何
        # 返回值里了。趁组件还在，先按 capture() 的取值规则留给请求钩子；它按窗口
        # 的视频理解开关决定要不要真的补挂。取不到位置不影响这一轮正常回复。
        from .core_reply_video_sources import remember_capture, video_positions
        positions = video_positions(event, video_type=self.groups.video_type,
                                    component_reader=self.groups.component_reader)
        captured = await self.groups.capture_text_only(
            event, include_parsed_forwards=include_parsed_forwards)
        if captured.is_success:
            await asyncio.to_thread(self.remember_runtime_self_id, event, scope_kind="group")
            if positions:
                remember_capture(captured.unwrap(), positions)
        return captured

    @staticmethod
    def _role_conversation_id(conversation_id, role):
        return persona_conversation(conversation_id, role)

    async def _role_for_umo(self, account, umo):
        return await _current_native_role(self, account, umo)

    def _confirm_persona_projection(self, account, selected, projection, instruction):
        return _confirm_current_persona_projection(self, account, selected, projection, instruction)

    async def verify_role(self, scope, binding, instruction=None):
        if scope.kind is ScopeKind.GROUP:
            return await self.groups.verify_role(scope, binding, instruction)
        result = await super().verify_role(scope, binding, instruction)
        await _verify_current_binding(self, scope, binding)
        return result

    async def verified_persona(self, scope, binding):
        if scope.kind is ScopeKind.GROUP:
            return await self.groups.verified_persona(scope, binding)
        persona = await super().verified_persona(scope, binding)
        await _verify_current_binding(self, scope, binding)
        return persona


class MultiGroupBridge(NativeGroupBridge):
    _MAX_EPHEMERAL_TARGETS = 128

    def __init__(self, *args, authority, settings, group_session_lookup=None, **kwargs):
        self.group_session_lookup = group_session_lookup
        self.authority, self.settings = authority, settings
        self._ephemeral_targets: OrderedDict[tuple[str, str, str], GroupTarget] = OrderedDict()
        self._ephemeral_turn_tokens: dict[tuple[str, str, str], set[str]] = {}
        super().__init__(*args, **kwargs)

    def sync_settings(self, settings):
        """让运行中的桥接看到刚确认的群目标，而不必重载插件。"""
        self.settings = settings
        self.group_targets = {target.route_key: target for target in settings.group_targets}

    def platform(self, scope):
        platform = super().platform(scope)
        if platform.meta().name == "discord":
            umo = self._umo(scope.platform, scope.session_id)
            if not self.group_session_lookup or self.group_session_lookup(umo) != (
                    scope.platform, "group", scope.native_scope_id):
                raise TaskError("host_route_changed", "Discord channel was not observed under this Bot")
        return platform

    def register_ephemeral_target(self, target: GroupTarget) -> None:
        """Keep a bounded in-memory lookup for runtime-only non-whitelisted group targets."""
        if not isinstance(target, GroupTarget) or not getattr(target, "ephemeral", False):
            return
        full_check = (
            getattr(self.authority, "non_whitelisted_full_companion_enabled", None)
            or getattr(self.authority, "non_whitelisted_group_bypass_enabled", None)
        )
        if callable(full_check) and not full_check():
            self._ephemeral_targets.clear()
            self._ephemeral_turn_tokens.clear()
            return
        key = target.route_key
        self._ephemeral_targets[key] = target
        self._ephemeral_targets.move_to_end(key)
        while len(self._ephemeral_targets) > self._MAX_EPHEMERAL_TARGETS:
            inactive_key = next(
                (k for k in self._ephemeral_targets if not self._ephemeral_turn_tokens.get(k)),
                None,
            )
            if inactive_key is not None:
                self._ephemeral_targets.pop(inactive_key, None)
                self._ephemeral_turn_tokens.pop(inactive_key, None)
            else:
                evicted_key, _ = self._ephemeral_targets.popitem(last=False)
                self._ephemeral_turn_tokens.pop(evicted_key, None)

    def acquire_ephemeral_turn(self, target: GroupTarget) -> str:
        """Issue a unique per-turn lease token for an active ``admin_full_companion`` turn."""
        if not isinstance(target, GroupTarget) or not getattr(target, "ephemeral", False):
            return ""
        self.register_ephemeral_target(target)
        key = target.route_key
        if key not in self._ephemeral_targets:
            return ""
        token = uuid4().hex
        self._ephemeral_turn_tokens.setdefault(key, set()).add(token)
        return token

    def release_ephemeral_turn(self, target_or_route_key, token: str | None = None) -> None:
        """Release one specific turn lease; evict the route only once no active leases remain."""
        key = (
            target_or_route_key.route_key
            if isinstance(target_or_route_key, GroupTarget)
            else target_or_route_key
        )
        if not isinstance(key, tuple):
            return
        tokens = self._ephemeral_turn_tokens.get(key)
        if not tokens:
            self._ephemeral_turn_tokens.pop(key, None)
            self._ephemeral_targets.pop(key, None)
            return
        if token:
            if token not in tokens:
                return
            tokens.discard(token)
        else:
            return
        if not tokens:
            self._ephemeral_turn_tokens.pop(key, None)
            self._ephemeral_targets.pop(key, None)

    def has_active_ephemeral_turn(self, target_or_route_key, *, token: str | None = None) -> bool:
        """True only while an active ``admin_full_companion`` turn holds *target_or_route_key*."""
        key = (
            target_or_route_key.route_key
            if isinstance(target_or_route_key, GroupTarget)
            else target_or_route_key
        )
        if not isinstance(key, tuple):
            return False
        full_check = (
            getattr(self.authority, "non_whitelisted_full_companion_enabled", None)
            or getattr(self.authority, "non_whitelisted_group_bypass_enabled", None)
        )
        if callable(full_check) and not full_check():
            self._ephemeral_targets.clear()
            self._ephemeral_turn_tokens.clear()
            return False
        active_tokens = self._ephemeral_turn_tokens.get(key)
        if not active_tokens or key not in self._ephemeral_targets:
            return False
        if token is not None:
            return bool(token) and token in active_tokens
        return True

    def target_for_route(self, platform_id, account_id, group_id):
        configured = (super().target_for_route(platform_id, account_id, group_id)
                      or self.settings.group_target(platform_id, account_id, group_id))
        if configured is not None:
            return configured
        if not self._ephemeral_targets:
            return None
        full_check = (
            getattr(self.authority, "non_whitelisted_full_companion_enabled", None)
            or getattr(self.authority, "non_whitelisted_group_bypass_enabled", None)
        )
        if callable(full_check) and not full_check():
            self._ephemeral_targets.clear()
            self._ephemeral_turn_tokens.clear()
            return None
        key = (platform_id, account_id, group_id)
        if not self._ephemeral_turn_tokens.get(key):
            self._ephemeral_targets.pop(key, None)
            self._ephemeral_turn_tokens.pop(key, None)
            return None
        return self._ephemeral_targets.get(key)

    @staticmethod
    def _role_conversation_id(conversation_id, role):
        return persona_conversation(conversation_id, role)

    async def _role_for_umo(self, account, umo):
        return await _current_native_role(self, account, umo)

    async def verify_role(self, scope, binding, instruction=None):
        result = await super().verify_role(scope, binding, instruction)
        await _verify_current_binding(self, scope, binding)
        return result

    def _confirm_persona_projection(self, account, selected, projection, instruction):
        return _confirm_current_persona_projection(self, account, selected, projection, instruction)

    async def verified_persona(self, scope, binding):
        persona = await super().verified_persona(scope, binding)
        await _verify_current_binding(self, scope, binding)
        return persona


class MultiPresence:
    def __init__(self, session):
        self.session = session

    def port(self, context):
        session = self.session
        return native_presence_port(session.bridge, context.scope, reverse_api_type=session.types.reverse_api,
            authorize=lambda: session.authorize(context), now=session.now)

    async def typing(self, context, **kwargs):
        return await self.port(context).typing(context, **kwargs)

    async def custom_status(self, context, wording, **kwargs):
        return await self.port(context).custom_status(context, wording, **kwargs)

    async def online_status(self, context, mode, **kwargs):
        return await self.port(context).online_status(context, mode, **kwargs)


class ReviewFallbackRoutes:
    """Resolve a group member's own configured private route, or nothing.

    A group member is never given a private conversation implicitly. The route
    exists only when the same account already runs one of the installation's
    configured private targets for that member, that target still has current
    delivery authorization, and the group itself is an explicit group target.
    Anything else keeps the reviewed image out of every channel.
    """

    def __init__(self, session):
        self.session = session

    def __call__(self, group):
        session = self.session
        authority, settings = session.authority, session.settings
        try:
            group_target = session.bridge.target_for_scope(group.scope)
            if not isinstance(group_target, GroupTarget) or getattr(group_target, "ephemeral", False):
                return None
            member = group.actor.principal.native_account_id
            for target in settings.targets:
                if (target.platform_id, target.account_id, target.bot_id, target.participant_id) != (
                        group.scope.platform, group.scope.account_id, group.scope.bot_id, member):
                    continue
                # 正式版没有"投递授权"这道闸：解析到目标即可用（见 multi_authority.delivery_access）。
                try:
                    authority.delivery_access(target)
                except TaskError:
                    return None
                context = authority.context(target.target_id, group.role_binding.role.subject_id)
                return context
            return None
        except TaskError:
            return None


@dataclass(frozen=True)
class CoreReplyPlan:
    """Resolved identity plus the reply settings needed before model preparation."""

    captured: NativeConversationInput
    context: TaskContext
    debounce: PrivateDebouncePolicy | None = None
    connection_lease: object = None
    private_reply_decision: PrivateReplyDecisionSettings | None = None
    reply_settings_snapshot: object = None
    recent_dialogue: tuple[dict[str, str], ...] = ()
    prewarm: object = None


class PrivateDialogueDenied(TaskError):
    """A private refusal bound to the exact context that was denied."""

    def __init__(self, context):
        super().__init__("private_access_dialogue_denied",
                         "this private user has no dialogue permission")
        self.refusal = context


@dataclass(frozen=True)
class CoreReplyOutcome(Outcome):
    """Outcome that can carry the refusal belonging to this call only.

    The refused context never lives on the shared session: concurrent events
    for different Bot accounts must each keep their own copy, cooldown and
    route.  Success values remain the same ``CoreReplyPlan`` or prepared
    mapping as before.
    """

    refusal: TaskContext | None = None

    @classmethod
    def from_failure(cls, error):
        return cls(failure=Failure(error.code, str(error)),
                   refusal=getattr(error, "refusal", None))


class MultiHostSession:
    def sync_settings(self, settings):
        """Adopt a mapping confirmed while this session is already running."""
        self.settings = settings
        self.authority.settings = settings
        self.bridge.sync_settings(settings)

    def sync_native_bridge_pairs(self):
        """Latch each platform's baseline pair once an account on it is confirmed online."""
        private_snapshot, group_snapshot = self.native_bridge_pairs
        for bridge, snapshot in ((self.bridge, private_snapshot), (self.bridge.groups, group_snapshot)):
            connections = getattr(bridge, "connections", None)
            online = connections.online_platforms() if callable(getattr(connections, "online_platforms", None)) else {}
            for platform_id, pair in online.items():
                # Defer recording until the first confirmed online state so swapping
                # an unauthenticated/waiting client before first login does not look
                # like a live adapter reload.
                snapshot.setdefault(platform_id, pair)

    def __init__(self, runtime, native_context, *, settings, personas, authority, native_types,
                 provider_fingerprint, runtime_instance_id, now, native_tool_port=None, news_port=None,
                 solar_term_port=None, qzone_transport=None, balance_port=None, weather_ports=None,
                 persona_window_snapshot_lookup=None, persona_window_snapshot_update=None, private_session_lookup=None,
                 group_session_lookup=None,
                 search_port_factory=None, connection_manager=None, config_reader=None, group_roster=None):
        self.runtime, self.settings, self.authority, self.types, self.now = runtime, settings, authority, native_types, now
        self.native_context = native_context
        from .group_roster import GroupRosterService
        self.group_roster = group_roster if isinstance(group_roster, GroupRosterService) else GroupRosterService()
        from .group_repeat import GroupRepeatRuntime
        self.group_repeat_runtime = GroupRepeatRuntime()
        self._provider_fingerprint = provider_fingerprint
        self._config_reader = config_reader
        self.native_tool_port = native_tool_port
        self.search_port_factory = search_port_factory
        self.huawei_health = get_huawei_health_service_for_root(runtime.data_root, logger=logger)
        common = settings.common
        weather_port, weather_alert_port = weather_ports or configured_weather_ports(None)
        self.voice = NativeVoiceReply(native_context).render
        self._proactive_voice = wrap_qq_voice_renderer(
            self.voice,
            should_normalize=self._proactive_qq_voice_normalize_enabled,
            platform_type_for_context=lambda task_context: self.bridge.platform_name(task_context.scope),
        )
        self.voice_delivery = VoiceReplyDelivery(runtime, now)
        self.bridge = MultiPrivateBridge(native_context, settings=settings, authority=authority,
            version=native_types.version, event_type=native_types.event, installation_id=runtime.installation_id,
            host_id=HOST_ID, identities=authority.identities, accounts=settings.accounts, personas=personas,
            connection_manager=connection_manager,
            image_type=native_types.image, image_loader=native_types.image_loader,
            reply_type=native_types.reply, quote_loader=native_types.quote_loader,
            group_quote_loader=native_types.group_quote_loader,
            group_forward_loader=native_types.group_forward_loader,
            group_component_reader=native_types.group_component_reader,
            forward_type=native_types.forward, forward_loader=native_types.forward_loader, now=now,
            forward_intake=common.forward_intake,
            audio_type=native_types.audio, audio_loader=native_types.audio_loader, component_reader=native_types.component_reader,
            video_type=native_types.video, video_loader=native_types.video_loader,
            file_type=native_types.file, file_loader=native_types.file_loader,
            session_persona_override_lookup=native_types.session_persona_override_lookup,
            persona_snapshot_lookup=native_types.persona_snapshot_lookup,
            persona_selection_lookup=native_types.persona_selection_lookup,
            persona_window_snapshot_lookup=persona_window_snapshot_lookup,
            persona_window_snapshot_update=persona_window_snapshot_update,
            private_session_lookup=private_session_lookup, group_session_lookup=group_session_lookup,
            file_settings=lambda scope, role: file_intake_settings(runtime, scope, role))
        # Connection refresh updates bridge.platforms in place even when an account
        # is still waiting/offline. Record each platform's baseline only once an
        # account on it is confirmed online so adapter reloads remain detectable
        # without treating a pre-login client swap as a live session reload.
        self.native_bridge_pairs = ({}, {})
        self.sync_native_bridge_pairs()
        from .account_recovery import AccountRecovery
        self.account_recovery = AccountRecovery(self)
        self._tariff_resolver = tariff_resolver_for(runtime.data_root)
        self.model = AstrBotTextProvider(native_context, bridge=self.bridge,
            binding=ProviderBinding("model.text", common.provider_id, native_types.version, provider_fingerprint),
            provider_id=common.provider_id, version=native_types.version, provider_type=native_types.provider_types,
            function_tool_type=native_types.function_tool, tool_set_type=native_types.tool_set,
            tariff=common.tariff, maximum_output_tokens=max(common.max_output_tokens, PROVIDER_OUTPUT_FLOOR),
            maximum_input_estimate=common.maximum_input_estimate, output_parameter=common.output_parameter,
            streaming=common.streaming, tariff_resolver=self._tariff_resolver)
        self.model._current()
        self._model_defaults = TextProviderSettings(common.provider_id, common.tariff,
            max(common.max_output_tokens, PROVIDER_OUTPUT_FLOOR), common.maximum_input_estimate,
            common.output_parameter, common.streaming)
        self.model = attach_native_video(native_context, bridge=self.bridge, native_types=native_types,
            text=self.model, settings=self._model_defaults)
        self.models = (self.model,) + assemble_providers(native_context, bridge=self.bridge,
            native_types=native_types, primary_id=common.provider_id, additional=common.additional_providers,
            defaults=self._model_defaults, tariff_resolver=self._tariff_resolver)
        fallback_provider_id, replacement_rules = loaded_routing(common.fallback_provider_id,
            common.replacement_rules, (model.binding.provider for model in self.models))
        local_providers = tuple((model.binding.provider, model.local_provider()) for model in self.models)
        image_provider = next(
            (provider_id for provider_id, local in local_providers if "image" in local.capabilities),
            None,
        )
        # Resolve native video before relay lazily: passing an inner next() as
        # the outer next() default evaluates eagerly and raises StopIteration on
        # native-only (e.g. Gemini-only) deployments, turning into a PEP 479
        # RuntimeError at the coroutine boundary.
        video_provider = (
            next((provider_id for provider_id, local in local_providers if "video" in local.capabilities), None)
            or next((provider_id for provider_id, local in local_providers if local.supports_video_relay), None)
        )
        profiles = (ModelTaskProfile(REPLY_KIND, Lane.FOREGROUND, common.provider_id, common.task_prompt,
                    default_fallback=fallback_provider_id, replacement_rules=replacement_rules,
                    fallback_on_refusal=common.fallback_on_refusal,
                    max_output_tokens=common.max_output_tokens, capabilities=REPLY_TASK_CAPABILITIES,
                    prompt_sections=expression_prompt_sections()),
                    poke_reply_profile(common.provider_id, max_output_tokens=min(4096, common.max_output_tokens)),
                    contact_profile(common.provider_id, max_output_tokens=common.max_output_tokens),
                    plan_profile(common.provider_id, max_output_tokens=min(1024, common.max_output_tokens)),
                    persona_judge_profile(common.provider_id, max_output_tokens=common.max_output_tokens),
                    reflection_profile(common.provider_id, max_output_tokens=common.max_output_tokens),
                    state_profile(common.provider_id, max_output_tokens=state_output_budget(common.max_output_tokens, self.models)),
                    planning_profile(common.provider_id, max_output_tokens=common.max_output_tokens),
                    growth_progress_profile(common.provider_id, max_output_tokens=common.max_output_tokens),
                    self_review_profile(common.provider_id, max_output_tokens=common.max_output_tokens),
                    expression_learning_profile(common.provider_id, max_output_tokens=common.max_output_tokens),
                    expression_review_profile(common.provider_id, max_output_tokens=common.max_output_tokens),
                    expression_review_profile(common.provider_id, max_output_tokens=common.max_output_tokens, contact=True),
                    reading_profile(common.provider_id, max_output_tokens=common.max_output_tokens),
                    image_review_profile(common.provider_id),
                    context_caption_profile(common.provider_id),
                    screen_interpretation_profile(common.provider_id),
                    phone_profile(common.provider_id, max_output_tokens=min(1024, common.max_output_tokens)),
                    reality_text_profile(common.provider_id),
                    image_prompt_authoring_profile(common.provider_id, max_output_tokens=min(4096, common.max_output_tokens)),
                    *authoring_profiles(common.provider_id, draft_tokens=authoring_output_budget(common.max_output_tokens, self.models)),
                    *writing_profiles(common.provider_id, max_output_tokens=common.max_output_tokens),
                    *((image_narration_profile(image_provider),) if image_provider is not None else ()),
                    *((video_narration_profile(video_provider),) if video_provider is not None else ()))
        profiles = apply_global_fallback_profiles(profiles, fallback_provider_id, local_providers)
        # The host budget is a reply budget; structural tasks register a larger default.
        profiles = with_thinking_margins(profiles)
        local_providers_by_id = dict(local_providers)

        def _resolve_local_provider(provider_id):
            host = getattr(self, "host", None)
            router = getattr(getattr(host, "application", None), "router", None)
            if router is not None:
                return router.provider_for(provider_id)
            return local_providers_by_id.get(provider_id)

        auto_provider = (
            live_global_auto_provider(
                native_context,
                config_reader=config_reader,
                native_types=native_types,
                provider_resolver=_resolve_local_provider,
            )
            if config_reader is not None
            else None
        )
        modes = ["onebot_private", "onebot_group"]
        self.sender_binding = ProviderBinding("message.delivery", "astrbot-multi." + ".".join(modes),
            native_types.version, digest([runtime.installation_id, *modes]))
        relay_port = RelayToolPort(self.bridge, native_types=native_types, group_roster=self.group_roster)
        tool_port = CompositeAstrBotToolPort(native_tool_port, relay_port)
        registry_fields = configuration_fields(profiles)
        registry_ids = {item.field_id for item in registry_fields}
        registry_fields += tuple(field for field in relay_configuration_fields()
                                 if field.field_id not in registry_ids)
        from .role_reference_owner import RoleReferenceOwnerResolver
        configuration_store = open_configuration_store(runtime)
        self.host = AstrBotCompanionHost(runtime, event_port=self.bridge.ports, identity_port=self.bridge.ports,
            reference_owner_resolver=RoleReferenceOwnerResolver(runtime, self.bridge),
            role_port=self.bridge.ports, runtime_identity=RuntimeIdentity("companion", runtime_instance_id, "astrbot", HOST_ID),
            registry=FieldRegistry(version="astrbot-multi.v1", fields=registry_fields),
            profiles=profiles, providers=tuple(model.local_provider() for model in self.models), budget=common.budget,
            budget_soft=common.budget_soft,
            default_provider_resolver=conversation_provider_resolver(
                native_context, global_auto_provider=auto_provider),
            default_fallback_resolver=host_fallback_provider_resolver(
                native_context, config_reader=config_reader),
            reasoning_policy_resolver=(
                background_reasoning_policy_resolver(config_reader)
                if config_reader is not None
                else None
            ),
            thinking_output_cap_resolver=(
                background_thinking_output_cap_resolver(config_reader)
                if config_reader is not None
                else None
            ),
            streaming_policy_resolver=(
                background_streaming_policy_resolver(config_reader)
                if config_reader is not None
                else None
            ),
            provider_lookup=self._load_model_provider,
            live_provider_ids=self._live_provider_ids,
            catalog_signature=self._catalog_signature,
            sender=LocalSender(self.sender_binding, self.send, supports_images=True, supports_poke=True), policy=common.policy, limits=common.limits, now=now,
            tool_port=tool_port, segmentation=common.segmentation,
            # 记忆归属读的是别家插件自己公开的声明；跨插件读取只在这一个适配函数里，
            # 核心不反向导入宿主包。写入端口复用同一条发现路径：日记、梦境与主动
            # 消息完成后推给当前对外表达记忆的一方，失败不影响已完成的领域动作。
            memory_owner=memory_owner_provider(native_context),
            memory_push=memory_push_provider(native_context, identity_resolver=self._memory_push_identity),
            weather_port=weather_port,
            weather_alert_port=weather_alert_port,
            balance_port=balance_port,
            news_port=news_port,
            search_port_factory=search_port_factory,
            solar_term_port=solar_term_port,
            qzone_transport=qzone_transport,
            voice_policy=common.voice_reply_policy if common.voice_reply_enabled else None,
            group_debounce=(
                (lambda: group_debounce_from_host_config(config_reader()))
                if callable(config_reader)
                else None
            ),
            configuration_store=configuration_store,
            wake_port=self._wake_snapshot,
            presence_port=MultiPresence(self))
        self.application = self.host.application
        self.application.diagnostics.role_fallbacks[GROUP + ".group_talk_value"] = (
            lambda: self._resolve_group_talk_value({})
        )
        self.application.group_roster = self.group_roster
        self.application.host_context = native_context
        from companion_v2.conversation.history_compaction import GroupTopicCardCache
        self.group_topic_cards = GroupTopicCardCache()
        self._group_topic_card_cursors: dict[str, int] = {}
        self.application.group_topic_cards = self.group_topic_cards
        from .group_debounce import GroupRhythmRuntime
        participation_owner = getattr(getattr(self.application, "tools", None), "group_participation", None)
        self.group_rhythm = (
            GroupRhythmRuntime(
                participation_owner.admission,
                now=self.now,
                on_wake=self._on_group_rhythm_wake,
            )
            if participation_owner is not None and getattr(participation_owner, "admission", None) is not None
            else None
        )
        self.application.group_rhythm_runtime = self.group_rhythm
        from .core_reply_steering import PreFirstTokenSteeringCoordinator
        self.reply_steering = PreFirstTokenSteeringCoordinator(
            runtime=self.runtime,
            enabled_resolver=self._resolve_pre_first_token_steering_enabled,
        )
        self.application.reply_steering = self.reply_steering
        from .external_memory import (
            background_external_memory_reader,
            resolve_default_persona_id,
            resolve_linked_memory_scope_checked,
            resolve_linked_memory_scope_for_application,
        )
        self.application.proactive.attach_external_memory(
            background_external_memory_reader(native_context, self.application)
        )
        self.application.proactive.attach_application(self.application)
        from .core_reply_perception import eager_append_background_delivery_to_conversation
        self.application.on_background_delivery_confirmed = (
            lambda delivery: eager_append_background_delivery_to_conversation(
                native_context, delivery, runtime=self.runtime,
            )
        )
        from .account_recovery import AccountExecutionGuard
        connection_guard = AccountExecutionGuard(self.bridge.connections, self.runtime)
        self.application.tasks.bind_execution_guard(connection_guard)
        self.application.contact_schedule.bind_connection_gate(connection_guard.available)
        self.application.agenda_background.bind_connection_gate(connection_guard.available)
        self.application.outbound.bind_connection_gate(connection_guard.available)
        from companion_v2.relationships.account_link_context import persona_for
        self._resolve_default_persona = lambda member: resolve_default_persona_id(
            native_context, member, umo=self._linked_member_umo(member),
        )
        self.application.private_account_link_default_persona = self._resolve_default_persona
        self.application.private_account_link_persona = lambda member: persona_for(
            self.settings, member, resolve_default_persona=self._resolve_default_persona,
        )
        self.application.private_account_link_resolve = self._linked_private_context
        self.application.private_memory_window_persona = self._private_memory_window_persona
        self.application.private_account_link_active_binding = self._linked_active_binding
        self.application.private_account_link_memory_identity = self._linked_memory_identity
        self.application.runtime.private_account_link_persona = (
            lambda member: self.application.private_account_link_persona(member)
        )
        self.application.runtime.private_account_link_resolve = self._linked_private_context
        from companion_v2.proactive.linked_group import LinkedProactiveCoordinator
        linked_coordinator = LinkedProactiveCoordinator(
            self.runtime,
            resolve_context=self._linked_private_context,
            check_persona=self.application.private_account_link_persona,
            account_available=connection_guard.available,
        )
        self.application.contact_schedule.bind_linked_coordinator(linked_coordinator)
        self.application.proactive.bind_linked_coordinator(linked_coordinator)
        from companion_v2.adapters.astrbot.memory_providers import memory_provider_registry
        registry = memory_provider_registry(native_context)
        if registry is not None and callable(getattr(registry, "bind_linked_scope_resolver", None)):
            registry.bind_linked_scope_resolver(
                lambda session_id, *, purpose="recall", account_id="", role_id="": resolve_linked_memory_scope_for_application(
                    self.application,
                    session_id,
                    purpose=purpose,
                    account_id=account_id,
                    role_id=role_id,
                ),
                checked_resolver=lambda session_id, *, purpose="recall", account_id="", role_id="": resolve_linked_memory_scope_checked(
                    self.application,
                    session_id,
                    purpose=purpose,
                    account_id=account_id,
                    role_id=role_id,
                ),
            )
        from companion_v2.relationships.account_link_delivery import PrivateAccountDelivery
        self.application.outbound.private_account_router = PrivateAccountDelivery(
            self.application, self._linked_private_context, available=self._linked_private_available)
        self.application.contact_schedule.bind_linked_planning_peers(
            self.application.outbound.private_account_router.planning_peers,
        )
        if hasattr(self.application, "contact_schedule"):
            self.application.contact_schedule.bind_health_source(self.huawei_health)
            def _has_extension_proactive_providers():
                from .extension_bus import extension_bus_for
                bus = extension_bus_for(native_context)
                return bool(
                    bus is not None
                    and (bus.context_providers.has_providers() or bus.proactive_abilities.has_abilities())
                )

            async def _poll_extension_proactive(req_ctx, *, scope="private"):
                from .extension_bus import extension_bus_for
                bus = extension_bus_for(native_context)
                if bus is None:
                    return []
                results = []
                if bus.context_providers.has_providers():
                    results.extend(await bus.context_providers.poll_proactive(req_ctx, scope=scope))
                if scope == "private" and bus.proactive_abilities.has_abilities():
                    ctx_obj = req_ctx.get("context") if isinstance(req_ctx, dict) else None
                    if ctx_obj is not None:
                        try:
                            from companion_v2.diagnostics.extension_readonly import read_role_context_snapshot
                            run_async = getattr(self.runtime, "run_read_async", None)
                            if callable(run_async):
                                ro_ctx = await run_async(read_role_context_snapshot, self.application, ctx_obj, purpose="chat")
                            else:
                                ro_ctx = await asyncio.to_thread(read_role_context_snapshot, self.application, ctx_obj, purpose="chat")
                        except Exception:
                            ro_ctx = {}
                        scope_obj = getattr(ctx_obj, "scope", None)
                        uid = str(
                            getattr(scope_obj, "native_scope_id", "")
                            or getattr(getattr(getattr(ctx_obj, "actor", None), "principal", None), "native_account_id", "")
                            or ""
                        ).strip()
                        rid = str(
                            getattr(getattr(getattr(ctx_obj, "role_binding", None), "role", None), "subject_id", "") or ""
                        ).strip()
                        win_key = str(getattr(ctx_obj, "key", "") or "").strip()
                        scope_key = str(getattr(scope_obj, "key", "") or "").strip()
                        ability_signals = await bus.proactive_abilities.evaluate(
                            ro_ctx,
                            context_key=win_key,
                            user_id=uid,
                            role_id=rid,
                            window_ids=tuple(w for w in (win_key, scope_key) if w),
                        )
                        win_check = getattr(bus, "proactive_window", None)
                        verified_signals = await _finalize_proactive_ability_signals(
                            ability_signals,
                            win_check=win_check,
                            win_key=win_key,
                            account_id=uid,
                            role_id=rid,
                            scope_key=scope_key,
                        )
                        results.extend(verified_signals)
                return results

            self.application.contact_schedule.bind_extension_proactive_poller(
                _poll_extension_proactive,
                has_providers=_has_extension_proactive_providers,
            )

        def _has_extension_subscribers(topic):
            from .extension_bus import extension_bus_for
            bus = extension_bus_for(native_context)
            return bool(bus is not None and bus.events.has_subscribers(topic))

        def _emit_extension_event(topic, payload=None):
            from .extension_bus import extension_bus_for
            bus = extension_bus_for(native_context)
            if bus is not None and bus.events.has_subscribers(topic):
                bus.emit_event_nowait(topic, payload)

        def _has_external_busy_lease(context, *, include_peers=True):
            from .extension_bus import extension_bus_for
            bus = extension_bus_for(native_context)
            if bus is None or context is None:
                return False
            def _busy_for_one(ctx_obj):
                scope = getattr(ctx_obj, "scope", None)
                uid = str(
                    getattr(scope, "native_scope_id", "")
                    or getattr(getattr(getattr(ctx_obj, "actor", None), "principal", None), "native_account_id", "")
                    or ""
                ).strip()
                rid = str(
                    getattr(getattr(getattr(ctx_obj, "role_binding", None), "role", None), "subject_id", "") or ""
                ).strip()
                return bus.is_external_busy(user_id=uid, role_id=rid, window_id=ctx_obj.key)

            if _busy_for_one(context):
                return True
            if include_peers and getattr(getattr(context, "scope", None), "kind", None) is ScopeKind.PRIVATE:
                try:
                    prefs = None
                    pref_res = self.application.proactive.preferences.read(
                        context, observed_at=self.application.now(),
                    )
                    if pref_res.is_success:
                        prefs = pref_res.unwrap()
                    known = ()
                    schedule = getattr(self.application, "contact_schedule", None)
                    if schedule is not None and callable(getattr(schedule, "_known_linked_contexts", None)):
                        known = schedule._known_linked_contexts()
                    peers = linked_coordinator.suppression_peers(
                        context, preferences=prefs, known_contexts=known,
                    )
                    for peer in peers:
                        if peer is not None and peer.key != context.key and _busy_for_one(peer):
                            return True
                except Exception:
                    pass
            return False

        def _external_afterglows_for(context):
            from .extension_bus import extension_bus_for
            bus = extension_bus_for(native_context)
            if bus is None or context is None or not bus.afterglows.has_afterglows():
                return []
            scope = getattr(context, "scope", None)
            if getattr(scope, "kind", None) is not ScopeKind.PRIVATE:
                return []
            uid = str(
                getattr(scope, "native_scope_id", "")
                or getattr(getattr(getattr(context, "actor", None), "principal", None), "native_account_id", "")
                or ""
            ).strip()
            rid = str(
                getattr(getattr(getattr(context, "role_binding", None), "role", None), "subject_id", "") or ""
            ).strip()
            return bus.recent_external_afterglows(user_id=uid, role_id=rid, scope="private", limit=4)

        def _proactive_life_signals_for(context):
            from .core_reply_mobile import life_signals_scene_snapshot
            if context is None or getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
                return None
            return life_signals_scene_snapshot(self.application, context, None)

        def _proactive_driving_quiet_check(context, notice=None):
            if context is None or getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
                return False
            registry = getattr(self, "native_tool_port", None)
            getter = getattr(registry, "active_service", None) if registry is not None else None
            svc = getter("reality") if callable(getter) else None
            if svc is None:
                return False
            principal = getattr(getattr(context, "actor", None), "principal", None)
            uid = str(getattr(principal, "native_account_id", "") or getattr(getattr(context, "scope", None), "native_scope_id", "") or "").strip()
            if not uid:
                return False
            check_fn = getattr(svc, "is_driving_quiet_active", None)
            if not callable(check_fn) or not check_fn(uid):
                return False
            if isinstance(notice, dict):
                enq_fn = getattr(svc, "enqueue_car_quiet_notice", None)
                if callable(enq_fn):
                    try:
                        enq_fn(uid, notice)
                    except Exception:
                        pass
            return True

        def _link_extension_proactive_contact(signal_contact_id, *, linked_contact_id="", status="", reason=""):
            from .extension_bus import extension_bus_for
            bus = extension_bus_for(native_context)
            if bus is not None and signal_contact_id:
                bus.proactive_signals.link_dispatched(
                    signal_contact_id,
                    linked_contact_id=linked_contact_id,
                    status=status,
                    reason=reason,
                )

        self.application.has_extension_subscribers = _has_extension_subscribers
        self.runtime.has_extension_subscribers = _has_extension_subscribers
        self.application.emit_extension_event = _emit_extension_event
        self.runtime.emit_extension_event = _emit_extension_event
        self.application.has_external_busy_lease = _has_external_busy_lease
        self.runtime.has_external_busy_lease = _has_external_busy_lease
        self.application.external_afterglows_for = _external_afterglows_for
        self.runtime.external_afterglows_for = _external_afterglows_for
        self.application.proactive_life_signals_for = _proactive_life_signals_for
        self.runtime.proactive_life_signals_for = _proactive_life_signals_for
        self.application.proactive_driving_quiet_check = _proactive_driving_quiet_check
        self.runtime.proactive_driving_quiet_check = _proactive_driving_quiet_check
        self.application.link_extension_proactive_contact = _link_extension_proactive_contact
        self.runtime.link_extension_proactive_contact = _link_extension_proactive_contact
        def _list_active_cep_activities(*, owner_key="", role_id="", window_id="", now=None):
            from .extension_bus import extension_bus_for
            bus = extension_bus_for(native_context)
            if bus is None:
                return ()
            try:
                snap_fn = getattr(bus.activity_events, "snapshot_active_activities", None)
                # When filtering by canonical owner_key, do not pre-filter by role_id so
                # window_id-only active sessions (role_id="") stay visible before end.
                query_role_id = "" if owner_key else role_id
                if callable(snap_fn):
                    items = snap_fn(role_id=query_role_id, window_id=window_id, now=now)
                else:
                    items = bus.activity_events.list_active_activities(
                        role_id=query_role_id, window_id=window_id, now=now
                    )
                if owner_key:
                    return tuple(
                        item
                        for item in items
                        if self._resolve_homeostasis_owner_key(item) == owner_key
                    )
                return tuple(items)
            except Exception:
                return ()

        self.application.list_active_cep_activities = _list_active_cep_activities
        self.runtime.list_active_cep_activities = _list_active_cep_activities
        self._extension_bus_tokens = []
        self._activity_bus_tokens = []
        self._bg_research_wakeup_token = None
        self._bind_extension_media_moment_subscriber(native_context)
        self._bind_background_research_wakeup_subscriber(native_context)
        self._bind_homeostasis_activity_subscriber(native_context)
        self.application.image_fallback.attach_port(ReviewFallbackRoutes(self))
        # 私聊权限的**默认值**要在签发那一刻就读到：新用户一开始有没有对话/主动权限，
        # 由 `private_access` 那一组决定（见 companion_v2/relationships/private_access.py）。
        self.authority.attach_private_access(self.application.private_access_settings)
        self.authority.attach_group_access(self.application.group_access_settings)
        self.authority.attach_ephemeral_target_check(self.bridge.groups.has_active_ephemeral_turn)
        if callable(getattr(native_tool_port, "bind_role_guard", None)):
            native_tool_port.bind_role_guard(self.bridge.verify_role, self.bridge.verified_persona)
        self._intake = defaultdict(asyncio.Lock, {target.target_id: asyncio.Lock() for target in settings.all_targets})
        self.group_courtesy = GroupCourtesy(clock=lambda: self.now().timestamp())
        from .core_reply_maintenance import CoreReplyMaintenance
        self.core_reply_maintenance = CoreReplyMaintenance(self)
        self.core_reply_observations = None
        self._native_turns_recovered = False
        try:
            from .core_reply_observations import CoreReplyObservations
            self.core_reply_observations = CoreReplyObservations(self)
        except Exception as error:
            logger.warning("[CompanionV2] 原生聊天观察初始化降级 error_type=%s", type(error).__name__)

    def _live_provider_ids(self):
        return live_provider_ids_if_available(self.bridge.context, kind="text")

    def _catalog_signature(self):
        return live_catalog_signature(self.bridge.context, kind="text")

    def _load_model_provider(self, provider_id):
        if get_live_provider(self.bridge.context, provider_id, kind="text") is None:
            return None
        models = assemble_providers(self.bridge.context, bridge=self.bridge, native_types=self.types,
            primary_id=self.settings.common.provider_id,
            additional=self.settings.common.additional_providers, defaults=self._model_defaults,
            only_ids=(provider_id,), tariff_resolver=self._tariff_resolver)
        return models[0].local_provider() if models else None

    def rebind_global_model_defaults(
        self,
        new_settings=None,
        *,
        primary_id: str | None = None,
        fallback_provider_id: str | tuple[str, ...] | None = None,
        native_extensions=None,
        preferred_target_id: str = "",
        replace_from_id: str = "",
    ) -> dict[str, object]:
        """Atomically rebind in-memory model defaults, router profiles, registry, and together binding."""
        if new_settings is not None:
            self.sync_settings(new_settings)
        common = getattr(self.settings, "common", None)
        resolved_primary = (
            str(primary_id).strip()
            if primary_id is not None
            else str(getattr(common, "provider_id", "") or "").strip()
        )
        if not resolved_primary:
            try:
                from .bootstrap_provider import resolve_bootstrap_provider, text_provider_predicate

                selection = resolve_bootstrap_provider(
                    self.bridge.context, text_provider_predicate(self.types), ""
                )
                if selection.provider_id:
                    resolved_primary = selection.provider_id
            except Exception:
                pass
        if fallback_provider_id is not None:
            from companion_v2.model_gateway.fallbacks import fallback_ids

            resolved_fallback = "\n".join(
                pid for pid in fallback_ids(fallback_provider_id) if pid != resolved_primary
            )
        else:
            resolved_fallback = str(getattr(common, "fallback_provider_id", "") or "").strip()

        if common is not None and (
            (resolved_primary and resolved_primary != getattr(common, "provider_id", ""))
            or (fallback_provider_id is not None and resolved_fallback != getattr(common, "fallback_provider_id", ""))
        ):
            try:
                updated_common = replace(
                    common,
                    provider_id=resolved_primary or common.provider_id,
                    fallback_provider_id=resolved_fallback,
                )
                self.sync_settings(replace(self.settings, common=updated_common))
                common = updated_common
            except Exception:
                logger.debug("[CompanionV2] 同步 session.settings.common 跳过", exc_info=True)

        rebuilt_local_providers = None
        if resolved_primary and common is not None:
            try:
                self._model_defaults = TextProviderSettings(
                    resolved_primary,
                    common.tariff,
                    max(common.max_output_tokens, PROVIDER_OUTPUT_FLOOR),
                    common.maximum_input_estimate,
                    common.output_parameter,
                    common.streaming,
                )
                live_primary = get_live_provider(self.bridge.context, resolved_primary, kind="text")
                if live_primary is not None:
                    fp = getattr(self, "_provider_fingerprint", "") or ""
                    try:
                        from companion_v2.adapters.astrbot.provider import provider_fingerprint as _pfp
                        fp = _pfp(live_primary) or fp
                    except Exception:
                        pass
                    rebuilt_model = AstrBotTextProvider(
                        self.bridge.context,
                        bridge=self.bridge,
                        binding=ProviderBinding("model.text", resolved_primary, self.types.version, fp),
                        provider_id=resolved_primary,
                        version=self.types.version,
                        provider_type=self.types.provider_types,
                        function_tool_type=self.types.function_tool,
                        tool_set_type=self.types.tool_set,
                        tariff=common.tariff,
                        maximum_output_tokens=max(common.max_output_tokens, PROVIDER_OUTPUT_FLOOR),
                        maximum_input_estimate=common.maximum_input_estimate,
                        output_parameter=common.output_parameter,
                        streaming=common.streaming,
                        tariff_resolver=self._tariff_resolver,
                    )
                    rebuilt_model._current()
                    rebuilt_model = attach_native_video(
                        self.bridge.context,
                        bridge=self.bridge,
                        native_types=self.types,
                        text=rebuilt_model,
                        settings=self._model_defaults,
                    )
                    assembled = assemble_providers(
                        self.bridge.context,
                        bridge=self.bridge,
                        native_types=self.types,
                        primary_id=resolved_primary,
                        additional=common.additional_providers,
                        defaults=self._model_defaults,
                        tariff_resolver=self._tariff_resolver,
                    )
                    self.model = rebuilt_model
                    self.models = (self.model,) + assembled
                    rebuilt_local_providers = tuple(model.local_provider() for model in self.models)
            except Exception:
                logger.debug("[CompanionV2] 热重绑 session.model 适配器降级为路由刷新", exc_info=True)

        profiles_updated = 0
        router = getattr(getattr(self, "application", None), "router", None)
        if router is not None and callable(getattr(router, "rebind_profile_defaults", None)):
            profiles_updated = int(
                router.rebind_profile_defaults(
                    resolved_primary,
                    resolved_fallback,
                    providers=rebuilt_local_providers,
                    preferred_target_id=preferred_target_id,
                    replace_from_id=replace_from_id,
                )
                or 0
            )

        together_updated = False
        for ext_holder in (native_extensions, getattr(self, "native_tool_port", None)):
            binding = getattr(ext_holder, "together_execution", None)
            if isinstance(binding, dict) and resolved_primary:
                if binding.get("model_provider_id") != resolved_primary:
                    binding["model_provider_id"] = resolved_primary
                    together_updated = True

        return {
            "rebound": True,
            "primary_id": resolved_primary,
            "fallback_provider_id": resolved_fallback,
            "profiles_updated": profiles_updated,
            "together_updated": together_updated,
        }

    def scope(self, target, conversation_id):
        return ScopeRef(self.runtime.installation_id, target.platform_id, ScopeKind.PRIVATE, target.participant_id,
                        target.bot_id, target.account_id, conversation_id, self.bridge.private_session_id(
                            self.bridge.accounts[(target.platform_id, target.account_id)], target.participant_id))

    def _canonical_memory_identity(
        self,
        context,
        *,
        record_kind: str = "",
        native_context=None,
    ) -> CanonicalMemoryIdentity:
        """Resolve pure canonical external-memory identity without user_name/persona DB lookups."""
        return resolve_astrbot_memory_identity(
            context,
            record_kind=record_kind,
            native_context=native_context or getattr(getattr(self, "bridge", None), "context", None),
            bridge=getattr(self, "bridge", None),
            runtime=getattr(self, "runtime", None),
        )

    def _memory_push_identity(self, context, *, record_kind: str = ""):
        """Resolve AstrBot persona, bot, adapter platform name, and private user display identity via SSOT."""
        from companion_v2.capabilities.memory_push import (
            resolve_push_user_name,
            sanitize_memory_push_id,
            sanitize_memory_push_name,
        )

        scope = getattr(context, "scope", None)
        role = getattr(getattr(context, "role_binding", None), "role", None)
        role_id = sanitize_memory_push_id(getattr(role, "subject_id", None))
        bot_id = sanitize_memory_push_id(getattr(scope, "bot_id", None))
        bridge = getattr(self, "bridge", None)
        runtime = getattr(self, "runtime", None)

        canonical, adapter_platform_name = resolve_astrbot_memory_identity_with_adapter(
            context,
            record_kind=record_kind,
            bridge=bridge,
            runtime=runtime,
        )

        persona_id = ""
        for projection in tuple(getattr(bridge, "personas", {}).values()):
            proj_role = getattr(getattr(projection, "role", None), "subject_id", "")
            proj_bot = getattr(projection, "bot_id", "")
            candidate = sanitize_memory_push_id(getattr(projection, "persona_id", None), limit=96)
            if proj_role == role_id and (not bot_id or proj_bot == bot_id) and candidate and candidate != "[%None]":
                persona_id = candidate
                break
        if not persona_id:
            for item in tuple(getattr(self.settings, "personas", ()) or ()):
                candidate = sanitize_memory_push_id(getattr(item, "persona_id", None), limit=96)
                if (getattr(item, "role_id", "") == role_id
                        and (not bot_id or getattr(item, "bot_id", "") == bot_id)
                        and candidate and candidate != "[%None]"):
                    persona_id = candidate
                    break
        bot_name = (
            sanitize_memory_push_name(persona_id)
            if persona_id and persona_id.casefold() not in {"default", "[%none]"}
            else ""
        )
        user_name = resolve_push_user_name(runtime, context, at=self.now())
        info = {}
        if canonical.owner_bot_id:
            info["owner_bot_id"] = canonical.owner_bot_id
            info["bot_id"] = canonical.bot_id
        if canonical.runtime_self_id:
            info["runtime_self_id"] = canonical.runtime_self_id
        if canonical.v2_derived_bot_id:
            info["v2_derived_bot_id"] = canonical.v2_derived_bot_id
        if canonical.platform_instance_id:
            info["platform_instance_id"] = canonical.platform_instance_id
        if adapter_platform_name:
            info["adapter_platform_name"] = adapter_platform_name
        if role_id:
            info["role_id"] = role_id
        if persona_id:
            info["persona_id"] = persona_id
        if bot_name:
            info["bot_name"] = bot_name
        if user_name:
            info["user_name"] = user_name
        return info

    def _wake_snapshot(self, context):
        """Read the Reality wake signals for this exact private target.

        The port is deliberately narrow: it returns the gateway's typed mobile
        projection and the wake session state, never message bodies, feedback
        text or device identifiers.
        """
        registry = self.native_tool_port
        getter = getattr(registry, "api", None)
        api = getter("reality") if callable(getter) else None
        if api is None:
            return {}
        principal = getattr(getattr(context, "actor", None), "principal", None)
        user_id = getattr(principal, "native_account_id", "")
        if not isinstance(user_id, str) or not user_id.strip():
            return {}
        mobile_getter = getattr(api, "mobile_context", None)
        wakeup_getter = getattr(api, "wakeup_snapshot", None)
        mobile = mobile_getter(user_id.strip()) if callable(mobile_getter) else {}
        wakeup = wakeup_getter(user_id.strip()) if callable(wakeup_getter) else {}
        return {"mobile": mobile if isinstance(mobile, dict) else {},
                "wakeup": wakeup if isinstance(wakeup, dict) else {}}

    def assert_connection_current(self, prepared):
        self.application.require_running()
        self._assert_reply_lease(prepared)

    def _assert_reply_lease(self, prepared):
        lease = prepared.get("connection_lease")
        if lease is not None:
            self.bridge.connections.assert_current(lease)

    def rebind_connection_lease(self, prepared):
        lease = prepared.get("connection_lease")
        if lease is None:
            return prepared
        self.application.require_running()
        rebound = self.bridge.connections.rebind_lease(lease)
        return {**prepared, "connection_lease": rebound}

    async def wait_connection_changed(self, prepared):
        lease = prepared.get("connection_lease")
        if lease is not None:
            await self.bridge.connections.wait_changed(lease)

    async def synchronize(self, target):
        account = self.bridge.accounts[(target.platform_id, target.account_id)]
        connection_lease = self.bridge.connections.acquire(account)
        cid, role, instruction = await self.bridge._role(account, target.participant_id)
        self.bridge.connections.assert_current(connection_lease)
        scope = self.scope(target, cid)
        self.bridge.client(scope)
        context = await _run_intake_work(self.authority.select, target, scope, role)
        self.bridge.connections.assert_current(connection_lease)
        if self.application.presence is not None:
            self.application.presence.bind(context)
        return context, instruction

    def _prepared_wildcard_private_targets(self):
        """Return real private windows already materialized from a wildcard.

        A wildcard is an admission rule, never a person.  During startup we
        may nevertheless have concrete, authenticated scopes from the probe.
        Reusing those stored scopes lets background routines bind immediately
        without inventing a participant or waiting for the next message.
        """
        prefix = "host.multi.context:"
        wildcard_accounts = {
            (target.platform_id, target.account_id, target.bot_id)
            for target in self.settings.targets if target.participant_id == "*"
        }
        if not wildcard_accounts or self.runtime is None:
            return ()

        def load():
            found = {}
            for row in self.runtime.read_all(
                    "SELECT key, value FROM runtime_metadata WHERE substr(key, 1, ?) = ?",
                    (len(prefix), prefix)):
                try:
                    scope = ScopeRef.restore(json.loads(row["value"]))
                except (TypeError, ValueError, KeyError):
                    continue
                account = (scope.platform, scope.account_id, scope.bot_id)
                if (scope.kind is not ScopeKind.PRIVATE or scope.native_scope_id == "*"
                        or account not in wildcard_accounts):
                    continue
                target = self.settings.private_target(scope.platform, scope.account_id, scope.native_scope_id)
                if target is None or target.participant_id == "*":
                    continue
                template = self.settings.template_for(target)
                if template is None or template.participant_id != "*":
                    continue
                resolution = self.authority.personas.resolve(scope, observed_at=self.now())
                if resolution.failure is not None:
                    continue
                role_id = resolution.unwrap().binding.role.subject_id
                if not any(persona.bot_id == target.bot_id and persona.role_id == role_id
                           for persona in self.settings.personas):
                    continue
                found[target.target_id] = target
            return tuple(found.values())

        # Wildcard windows are re-read by every background tick and by page
        # status calls. Keying the projection on the metadata/route/binding
        # table epochs keeps it correct after any materialization or persona
        # change while removing the per-tick full-table scan.
        return cached_read(self.runtime, ("multi_session.wildcard_private_targets",),
                           _WILDCARD_TARGET_TABLES, load)

    async def start(self, *, expected_task_generation, expected_model_generation):
        if self.core_reply_observations is not None and not self._native_turns_recovered:
            from companion_v2.conversation.native_turns import NativeConversationTurns
            def interrupt_previous_runner():
                return NativeConversationTurns(self.runtime).interrupt_open(at=self.now())
            await asyncio.to_thread(interrupt_previous_runner)
            self._native_turns_recovered = True
        for model in self.models:
            model._current()
        if self.application.state != "new":
            raise TaskError("host_not_running", "shared host was closed during native preflight")
        if callable(getattr(self.native_tool_port, "register_catalog", None)):
            require(self.native_tool_port.register_catalog(observed_at=self.now()))
        result = await self.application.start(expected_task_generation=expected_task_generation,
                                               expected_model_generation=expected_model_generation)
        if result.is_success and callable(getattr(self.native_tool_port, "begin_start", None)):
            self.native_tool_port.begin_start()
        if result.is_success:
            await self.account_recovery.refresh()
            self.account_recovery.start()
        return result

    def _intake_lock(self, target_id: str) -> asyncio.Lock:
        lock = self._intake[target_id]
        max_locks = len(self.settings.all_targets) + MultiGroupBridge._MAX_EPHEMERAL_TARGETS
        if len(self._intake) > max_locks:
            active_ephemeral = {
                item.target_id
                for item in getattr(getattr(self.bridge, "groups", None), "_ephemeral_targets", {}).values()
            }
            for key in list(self._intake.keys()):
                if (
                    key != target_id
                    and key.startswith("ephemeral-group-")
                    and key not in active_ephemeral
                    and not self._intake[key].locked()
                ):
                    self._intake.pop(key, None)
        return lock

    async def receive(self, event, target, *, group_admission=None):
        async with self._intake_lock(target.target_id):
            captured = None
            ephem_token = ""
            try:
                self.application.require_running()
                if isinstance(target, GroupTarget) and getattr(target, "ephemeral", False):
                    ephem_token = self.bridge.groups.acquire_ephemeral_turn(target)
                captured = require(await self.bridge.capture(event))
                if self.bridge.target_for_scope(captured.route.scope) != target:
                    raise TaskError("host_target_mismatch", "input changed its configured native route")
                self.application.require_running()
                # Admission, active-role fencing and input publication are one
                # transaction. It is entirely synchronous, so run it on a worker
                # thread: a busy writer lock must never freeze the event loop
                # that is receiving every other chat message.
                def admit():
                    with self.runtime.transaction() as connection:
                        current = (self.authority.groups.select(target, captured)
                                   if captured.route.scope.kind is ScopeKind.GROUP
                                   else self.authority.select(target, captured.route.scope, captured.role))
                        if current.scope.kind is ScopeKind.PRIVATE:
                            # 私聊：对话权限按人判定。没有权限时不进对话；回话由控制器
                            # 在事务之外发（那里才有平台客户端），这里把对象随本次失败带出。
                            if self.application.private_access_gate.denied(current, at=self.now()):
                                raise PrivateDialogueDenied(current)
                        else:
                            require(self.application.tasks.check_context_access(
                                current, action="conversation.reply", observed_at=self.now()))
                            # Standing must be on record before this turn's prompt is
                            # composed, otherwise the very message that says "群主"
                            # is answered with the role still unknown. Ephemeral
                            # non-whitelisted bypass targets must never persist into
                            # group_network / acquaintance directory tables.
                            if not getattr(target, "ephemeral", False):
                                self._record_group_standing(event, current, connection=connection)

                        def admitted(original, batch_id, *, replayed):
                            if original.scope.kind is ScopeKind.GROUP:
                                self.authority.group_delivery.admit(target, original, batch_id,
                                    self.sender_binding, replayed=replayed)
                                if group_admission is not None:
                                    if (group_admission["context_key"] != original.key
                                            or group_admission["event_id"] != captured.event_id):
                                        raise TaskError("group_admission_changed", "group reply candidate changed during capture")
                                    self.application.tools.group_participation.admission.record(
                                        original, batch_id, reason=group_admission["reason"],
                                        mentioned=group_admission["mentioned"])
                        return require(self.host.receive(captured, on_admitted=admitted)), current

                result, context = await asyncio.to_thread(admit)
                if not getattr(target, "ephemeral", False):
                    await asyncio.to_thread(self._record_platform_names, event, context)
                if context.scope.kind is ScopeKind.PRIVATE:
                    self.application.life_runtime.bind(context, captured.instruction, guard=self.bridge.verify_role)
                    self.application.state_maintenance.bind(context, captured.instruction, guard=self.bridge.verify_role)
                    self.application.contact_schedule.bind_context(context)
                    if self.application.presence is not None:
                        self.application.presence.bind(context)
                return Outcome.success(result)
            except TaskError as error:
                if isinstance(target, GroupTarget):
                    scope = getattr(captured, "route", None)
                    scope = getattr(scope, "scope", None)
                    logger.warning(
                        "[CompanionV2] 群入站拒绝 code=%s target=%s platform=%s account=%s group=%s session=%s conversation=%s role=%s",
                        error.code, target.target_id, target.platform_id, target.account_id,
                        target.group_id, getattr(getattr(event, "session", None), "session_id", ""),
                        getattr(scope, "conversation_id", ""),
                        getattr(getattr(captured, "role", None), "subject_id", ""),
                    )
                return CoreReplyOutcome.from_failure(error)
            except Exception as error:
                if isinstance(target, GroupTarget):
                    logger.error("[CompanionV2] 群入站异常 target=%s error_type=%s",
                                 target.target_id, type(error).__name__)
                    return Outcome.failed("host_group_receive_failed", "group input could not be admitted")
                raise
            finally:
                if ephem_token:
                    self.bridge.groups.release_ephemeral_turn(target, token=ephem_token)

    async def _private_group_context(self, context, captured):
        """Bounded, redacted private-dialogue awareness for the current group speaker only.

        Strictly verifies ``(platform, account_id, bot_id, role_id)`` alignment before
        reading AstrBot's private conversation history so multi-bot / multi-persona
        deployments can never cross-read another role's private chat. All text passes
        through ``redact_public_text``. Summary mode records whether the two
        sides interacted recently.
        """
        from companion_v2.foundation.refs import ScopeKind
        from companion_v2.sources.privacy import redact_public_text
        if context.scope.kind is not ScopeKind.GROUP:
            return ""
        settings_owner = getattr(getattr(self.application, "messages", None), "acquaintance", None)
        settings_owner = getattr(settings_owner, "settings", None)
        if settings_owner is None:
            return ""
        try:
            values = await asyncio.to_thread(settings_owner.read, context)
        except Exception:
            return ""
        if values.get("group_relationship_mode") == "public" or values.get("group_private_recall_enabled") is True:
            from .group_public_contact import public_contact
            try:
                return await asyncio.to_thread(public_contact, self, context, captured, settings_owner, values)
            except (ValueError, TypeError, KeyError, AttributeError, TaskError):
                return ""
        mode = str(values.get("person.private_group_context_mode") or "base").strip().lower()
        if mode not in ("summary", "transparent"):
            return ""
        native = str(getattr(context.actor.principal, "native_account_id", "") or "").strip()
        platform = str(getattr(context.scope, "platform", "") or "default").strip()
        account_id = str(getattr(context.scope, "account_id", "") or "").strip()
        bot_id = str(getattr(context.scope, "bot_id", "") or "").strip()
        role_id = str(getattr(getattr(getattr(context, "role_binding", None), "role", None), "subject_id", "") or "").strip()
        if not native:
            return ""
        # Enforce strict (platform, account_id, bot_id, role_id) boundary when host
        # routing metadata is present, preventing cross-bot / cross-persona reads.
        host_settings = getattr(self, "settings", None)
        bridge = getattr(self, "bridge", None)
        confirmed_scope = None
        if host_settings is not None:
            if not platform or not account_id or not bot_id:
                return ""
            private_lookup = getattr(host_settings, "private_target", None)
            if callable(private_lookup):
                private_target = private_lookup(platform, account_id, native)
                if private_target is None:
                    return ""
                if (str(getattr(private_target, "platform_id", "") or "") != platform
                        or str(getattr(private_target, "account_id", "") or "") != account_id
                        or str(getattr(private_target, "bot_id", "") or "") != bot_id):
                    return ""
                authority = getattr(self, "authority", None)
                if authority is not None and role_id:
                    try:
                        stored = await asyncio.to_thread(authority.read, "host.multi.active:" + private_target.target_id)
                        if stored:
                            doc = json.loads(stored) if isinstance(stored, str) else stored
                            private_scope = ScopeRef.restore(doc)
                            if (private_scope.kind is not ScopeKind.PRIVATE
                                    or private_scope.native_scope_id != native
                                    or private_scope.platform != platform
                                    or private_scope.account_id != account_id
                                    or private_scope.bot_id != bot_id):
                                return ""
                            res = await asyncio.to_thread(authority.personas.resolve, private_scope, observed_at=self.now())
                            if res.failure is not None:
                                return ""
                            active_role = res.unwrap().binding.role.subject_id
                            canonical = getattr(host_settings, "canonical_role_id", None)
                            active_norm = canonical(active_role) if callable(canonical) else active_role
                            current_norm = canonical(role_id) if callable(canonical) else role_id
                            if not active_norm or active_norm != current_norm:
                                return ""
                            confirmed_scope = private_scope
                    except Exception:
                        return ""
        accounts = getattr(bridge, "accounts", None)
        if isinstance(accounts, Mapping) and account_id and bot_id:
            account = accounts.get((platform, account_id))
            if account is not None and str(getattr(account, "bot_id", "") or "") != bot_id:
                return ""
        manager = getattr(getattr(bridge, "context", None), "conversation_manager", None)
        if manager is None:
            return ""
        umo = f"{platform}:FriendMessage:{native}"
        try:
            cid = await bounded_native_lookup(manager.get_curr_conversation_id(umo),
                                              operation="private_group_context_conversation")
            if not cid:
                return ""
            if mode == "transparent" and (
                confirmed_scope is None or confirmed_scope.conversation_id != f"astrbot-conversation:{cid}"
            ):
                return ""
            conversation = await bounded_native_lookup(manager.get_conversation(umo, cid),
                                                      operation="private_group_context_history")
            if conversation is None:
                return ""
            native_user = getattr(conversation, "user_id", None)
            if (native_user or mode == "transparent") and native_user != umo:
                return ""
            # Verify conversation-level persona/bot/account binding when exposed by host.
            conv_bot = str(getattr(conversation, "bot_id", "") or "").strip()
            conv_account = str(getattr(conversation, "account_id", "") or "").strip()
            conv_role = str(getattr(conversation, "role_id", "") or "").strip()
            if conv_bot and bot_id and conv_bot != bot_id:
                return ""
            if conv_account and account_id and conv_account != account_id:
                return ""
            if conv_role and role_id and conv_role != role_id:
                return ""
            conv_persona = str(getattr(conversation, "persona_id", "") or "").strip()
            if conv_persona and role_id:
                if host_settings is not None:
                    personas = getattr(host_settings, "personas", ()) or ()
                    bot_mappings = [
                        item for item in personas
                        if getattr(item, "bot_id", None) == bot_id
                    ]
                    if bot_mappings:
                        canonical = getattr(host_settings, "canonical_role_id", None)
                        matched = next(
                            (item for item in bot_mappings if getattr(item, "persona_id", None) == conv_persona),
                            None,
                        )
                        if matched is None:
                            return ""
                        mapped_role = str(getattr(matched, "role_id", "") or "")
                        mapped_norm = canonical(mapped_role) if callable(canonical) else mapped_role
                        current_norm = canonical(role_id) if callable(canonical) else role_id
                        if mapped_norm and current_norm and mapped_norm != current_norm:
                            return ""
                else:
                    bridge_personas = getattr(bridge, "personas", None)
                    if isinstance(bridge_personas, Mapping) and bot_id:
                        projection = bridge_personas.get((bot_id, conv_persona))
                        if projection is not None:
                            proj_role = str(getattr(getattr(projection, "role", None), "subject_id", "") or "")
                            if proj_role and proj_role != role_id:
                                return ""
            raw = conversation.history
            history = raw if isinstance(raw, list) else json.loads(raw or "[]")
        except Exception:
            return ""
        if not isinstance(history, list):
            return ""
        limit = int(values.get("person.private_group_context_chars") or 600)
        limit = max(100, min(2000, limit))
        if mode == "transparent":
            limit = max(limit, 1200)
        minutes = int(values.get("person.private_group_context_minutes") or 120)
        minutes = max(5, min(1440, minutes))
        cutoff = self.now() - timedelta(minutes=minutes)
        rows = []
        for item in history[-48 if mode == "transparent" else -24:]:
            if not isinstance(item, dict):
                continue
            role = str(item.get("role") or "")
            if role not in ("user", "assistant"):
                continue
            moment = item.get("timestamp") or item.get("created_at") or item.get("time")
            if moment is not None:
                try:
                    when = (datetime.fromtimestamp(float(moment), timezone.utc) if isinstance(moment, (int, float))
                            else datetime.fromisoformat(str(moment).replace("Z", "+00:00")))
                    if when < cutoff:
                        continue
                except (TypeError, ValueError):
                    pass
            content = item.get("content")
            if isinstance(content, list):
                content = " ".join(str(part.get("text") or "") if isinstance(part, dict) else str(part or "")
                                   for part in content)
            text = " ".join(str(content or "").split())
            if not text:
                continue
            if mode == "summary":
                return "角色与当前发言者近期有私聊互动。"
            sanitized = redact_public_text(text)
            rows.append((role, sanitized[:300]))
        if not rows:
            return ""
        lines = []
        used = 0
        for role, text in reversed(rows):
            label = "用户" if role == "user" else "角色"
            line = f"{label}：{text}"
            if used + len(line) > limit:
                break
            lines.append(line)
            used += len(line) + 1
        return "\n".join(reversed(lines))


    async def _materialize_core_conversation(self, event, target, captured):
        """Fix the first native CID before V2 seals any optional turn background."""
        if not captured.route.scope.conversation_id.startswith("astrbot-conversation:unopened-"):
            return captured
        manager = self.bridge.context.conversation_manager
        umo = event.unified_msg_origin
        try:
            cid = await bounded_native_lookup(manager.get_curr_conversation_id(umo), operation="conversation_id")
            if not cid:
                create = getattr(manager, "new_conversation", None)
                if not callable(create):
                    raise TaskError("host_core_reply_conversation_unavailable",
                                    "AstrBot cannot create the first native conversation")
                cid = await bounded_native_lookup(create(umo, target.platform_id), operation="conversation_create")
            if not cid:
                raise TaskError("host_core_reply_conversation_unavailable",
                                "AstrBot did not return the first native conversation")
        except TaskError as error:
            raise TaskError("host_core_reply_conversation_unavailable",
                            "the first native conversation could not be prepared") from error
        except Exception as error:
            raise TaskError("host_core_reply_conversation_unavailable",
                            "the first native conversation could not be prepared") from error
        current = require(await (self.bridge.capture_text_only(event)
            if isinstance(target, GroupTarget) else self.bridge.capture_core_reply(event)))
        if (current.principal != captured.principal or current.role != captured.role
                or self.bridge.target_for_scope(current.route.scope) != target):
            raise TaskError("core_reply_context_changed", "identity or character changed while creating the native conversation")
        return current

    def _observe_group_joke_boundary(
        self,
        context,
        speaker_id: str,
        text: str,
        observed_at,
        *,
        turn_intent_bundle=None,
    ):
        """Record per-member group teasing sensitivity under each speaker's own identity."""
        try:
            from companion_v2.conversation.group_joke_boundary import (
                GroupJokeBoundaryStore,
                joke_boundary_owner_key,
            )

            group_owner = joke_boundary_owner_key(context)
            if not group_owner:
                return
            if speaker_id and isinstance(text, str) and text.strip():
                GroupJokeBoundaryStore(self.runtime).observe_message(
                    group_owner,
                    speaker_id,
                    text,
                    at=observed_at,
                    turn_intent_bundle=turn_intent_bundle,
                )
        except (NameError, UnboundLocalError):
            raise
        except Exception as error:
            logger.warning("[CompanionV2] 群玩笑边界记录暂不可用 error_type=%s", type(error).__name__)

    async def prepare_group(self, event, target, *, reply_candidate=False, merged_event_ids=(),
                            latest_native_text=None, decision=None):
        """Authenticate a group route before the normal inbound pipeline.

        AstrBot resolves the selected persona again while the V2 inbound
        adapter publishes the source.  Group routes used to create their
        persona binding only inside ``receive``; if that second resolution
        happened before the savepoint was visible, the whole message was
        rejected as ``role_binding_missing``.  V1's early observer avoided
        this coupling.  Materialize the same authenticated group binding here
        and commit it before the reply path starts.  Only an enabled semantic
        review can call a model during reply-candidate preflight.
        """
        if not isinstance(target, GroupTarget):
            return Outcome.failed("host_scene_unsupported", "group preflight requires a configured group target")
        from .group_scope_resolver import get_frozen_group_decision
        if decision is None:
            decision = get_frozen_group_decision(event)
        allow_unsolicited = decision is None or decision.allow_unsolicited_admission
        allow_passive_lurking = decision is None or decision.allow_passive_lurking_ingest
        allow_admin_self_ctx = decision is not None and decision.allow_admin_turn_self_hosted_context
        allow_repeat = decision is None or decision.allow_group_repeat
        persist_directory = decision is None or decision.persist_in_group_directory
        async with self._intake_lock(target.target_id):
            ephem_token = ""
            try:
                self.application.require_running()
                if getattr(target, "ephemeral", False):
                    ephem_token = self.bridge.groups.acquire_ephemeral_turn(target)
                connection_lease = self.bridge.connections.acquire((target.platform_id, target.account_id))
                from .core_reply_forwards import (
                    FORWARD_DISABLED_SUMMARY,
                    combine_text_and_forward_summary,
                    format_forwards_for_observation,
                    get_parsed_forwards,
                )
                courtesy_turn = self.group_courtesy.observe(event, target) if allow_unsolicited else None
                needs_courtesy_settings = (
                    self.group_courtesy.needs_wakeup_settings(courtesy_turn)
                    if courtesy_turn is not None
                    else False
                )
                if allow_unsolicited and reply_candidate and hold_reason(event) and not needs_courtesy_settings:
                    return Outcome.success({"admitted": False, "reason": hold_reason(event)})
                parsed_forwards = get_parsed_forwards(event)
                captured = require(await self.bridge.capture_text_only(
                    event, include_parsed_forwards=False if parsed_forwards is not None else True))
                if reply_candidate:
                    captured = await self._materialize_core_conversation(event, target, captured)
                self.bridge.connections.assert_current(connection_lease)
                if (captured.route.scope.kind is not ScopeKind.GROUP
                        or self.bridge.target_for_scope(captured.route.scope) != target):
                    raise TaskError("host_target_mismatch", "input changed its configured native group route")
                # Keep this transaction independent from the later source and
                # batch transaction.  The role binding must already be visible
                # when AstrBotInboundAdapter resolves the persona a second time.
                def select_group():
                    with self.runtime.transaction():
                        return self.authority.groups.select(target, captured)

                context = await _run_intake_work(select_group)
                self.bridge.connections.assert_current(connection_lease)
                self._require_core_reply_target(target, captured)
                participation = getattr(getattr(self.application, "tools", None), "group_participation", None)
                reply_snapshot = None
                if needs_courtesy_settings:
                    from companion_v2.conversation.reply_settings import GROUP, group_wakeup_settings
                    reply_snapshot = await asyncio.to_thread(
                        self.application.reply_settings.snapshot, context.actor, context, self.now(),
                    )
                    courtesy_settings = {
                        key.removeprefix(GROUP + "."): value for key, value in reply_snapshot.values.items()
                    }
                    reply_ids = courtesy_turn.facts["reply_ids"]
                    known_quote = bool(reply_ids and participation is not None and await asyncio.to_thread(
                        participation.admission._quoted_reply, context, reply_ids, captured.instruction, captured.at,
                    ))
                    self.group_courtesy.apply_wakeup_settings(
                        courtesy_turn, group_wakeup_settings(courtesy_settings), quoted_bot=known_quote,
                    )
                    if reply_candidate and hold_reason(event):
                        return Outcome.success({"admitted": False, "reason": hold_reason(event)})
                if parsed_forwards is not None:
                    from companion_v2.conversation.reply_settings import GROUP
                    from companion_v2.foundation.async_work import run_sqlite_work_shielded
                    try:
                        reply_snapshot = await run_sqlite_work_shielded(
                            self.application.reply_settings.snapshot,
                            context.actor, context, self.now(),
                        )
                        forward_adaptation_enabled = (
                            reply_snapshot.values.get(GROUP + ".forward_message_adaptation_enabled", True)
                            is not False
                        )
                    except Exception:
                        forward_adaptation_enabled = True
                    if forward_adaptation_enabled:
                        summary = format_forwards_for_observation(parsed_forwards)
                        if summary:
                            if FORWARD_DISABLED_SUMMARY in captured.text:
                                captured = replace(
                                    captured,
                                    text=captured.text.replace(FORWARD_DISABLED_SUMMARY, summary, 1),
                                )
                            else:
                                captured = replace(
                                    captured,
                                    text=combine_text_and_forward_summary(captured.text, parsed_forwards),
                                )
                from .turn_intent_router import get_event_turn_intent_bundle
                from .group_vision_runtime import (
                    extract_lossless_group_components,
                    extract_sender_identity,
                    schedule_inbound_group_vision_intake,
                )

                existing_event_bundle = get_event_turn_intent_bundle(event)
                speaker_name, speaker_role = extract_sender_identity(event)
                lossless_components, inbound_image_targets = extract_lossless_group_components(
                    event,
                    context.scope.account_id,
                    parsed_forwards=parsed_forwards,
                )
                msg_id_str = str(
                    getattr(getattr(event, "message_obj", None), "message_id", "") or captured.event_id
                )
                # V1 records the bounded group observation before its reply
                # handlers run.  Do the same after the authenticated binding is
                # committed, so a later media/model failure cannot erase this
                # message from the next group turn's reference material.
                # For non-whitelisted admin_full_companion turns, ONLY this
                # explicitly triggered admin turn enters the buffer (strangers
                # and untriggered messages never reach prepare_group).
                observe_early = getattr(participation, "observe_early", None)
                from .core_reply_outbound import (
                    _event_sender_platform_is_bot,
                    collect_host_peer_bot_ids,
                )
                configured_peer_bot_ids = self._configured_group_peer_bot_ids()
                sender_platform_is_bot = _event_sender_platform_is_bot(event)
                own_group_account = str(getattr(getattr(context, "scope", None), "account_id", "") or "").strip()
                native_host_ctx = getattr(self.bridge, "context", None) or getattr(self.application, "context", None)
                if native_host_ctx is not None and own_group_account:
                    collect_host_peer_bot_ids(
                        native_host_ctx,
                        exclude_self_id=own_group_account,
                        breaker=getattr(getattr(participation, "admission", None), "echo_breaker", None),
                    )
                if callable(observe_early) and (allow_passive_lurking or allow_admin_self_ctx):
                    await _call_observe_early_async(
                        observe_early,
                        context,
                        text=(latest_native_text if isinstance(latest_native_text, str) else captured.text),
                        speaker_id=captured.principal.native_account_id,
                        received_at=captured.at,
                        event_id=captured.event_id,
                        turn_intent_bundle=existing_event_bundle,
                        reply_ids=group_trigger_facts(event, context.scope.account_id)["reply_ids"],
                        speaker_name=speaker_name,
                        speaker_role=speaker_role,
                        components=lossless_components,
                        message_id=msg_id_str,
                        persist_records=persist_directory,
                        peer_bot_ids=configured_peer_bot_ids,
                        is_known_peer_bot=sender_platform_is_bot,
                    )
                if (allow_passive_lurking and inbound_image_targets
                        and getattr(self.application, "vision_cache", None) is not None):
                    try:
                        gp_vals = await asyncio.to_thread(group_participation_settings, self.runtime, context)
                        schedule_inbound_group_vision_intake(
                            self.application,
                            context,
                            event,
                            image_targets=inbound_image_targets,
                            settings=gp_vals,
                            message_id=msg_id_str,
                            speaker_id=captured.principal.native_account_id,
                            received_at=captured.at,
                            native_context=getattr(self.bridge, "context", None),
                            controller=getattr(self, "controller", None),
                        )
                    except Exception:
                        pass
                rhythm_runtime = getattr(self, "group_rhythm", None)
                if rhythm_runtime is not None and allow_unsolicited:
                    rhythm_runtime.preempt_on_message(
                        context,
                        timestamp=captured.at.timestamp(),
                        already_observed=callable(observe_early),
                    )
                speaker_text = latest_native_text if isinstance(latest_native_text, str) else captured.text
                repeat_runtime = getattr(self, "group_repeat_runtime", None)
                if repeat_runtime is not None and allow_repeat:
                    from companion_v2.memory.group.access import owner_key as _repeat_owner_key
                    repeat_runtime.on_group_message(
                        _repeat_owner_key(context),
                        text=speaker_text,
                        event_id=captured.event_id,
                        message_id=str(
                            getattr(getattr(event, "message_obj", None), "message_id", "") or captured.event_id
                        ),
                    )
                steering_runtime = getattr(self, "reply_steering", None)
                steering_session_key = getattr(getattr(context, "scope", None), "key", None) or context.key
                if persist_directory:
                    def record_group_observation():
                        self._record_platform_names(event, context)
                        self._record_group_standing(event, context)
                        self._observe_group_joke_boundary(
                            context,
                            captured.principal.native_account_id,
                            speaker_text,
                            captured.at,
                            turn_intent_bundle=existing_event_bundle,
                        )

                    await asyncio.to_thread(record_group_observation)
                if reply_candidate:
                    if not allow_unsolicited:
                        from .group_scope_resolver import is_group_event_explicitly_triggered
                        facts = group_trigger_facts(event, context.scope.account_id)
                        explicit_trigger = is_group_event_explicitly_triggered(
                            event, context.scope.account_id
                        )
                        if not explicit_trigger:
                            return Outcome.success({
                                "admitted": False,
                                "reason": "non_whitelisted_requires_explicit_trigger",
                                "trigger_facts": facts,
                                "mentioned": False,
                                "context_key": context.key,
                                "event_id": captured.event_id,
                            })
                        quoted_bot = bool(facts["quoted_bot"]) or (
                            not facts["mentioned"] and not facts["native_wakeup"]
                        )
                        if quoted_bot and not facts["quoted_bot"]:
                            facts = {**facts, "quoted_bot": True, "quoted_other": False}
                        bypass_reason = (
                            "mention" if facts["mentioned"]
                            else ("quoted_reply" if quoted_bot else "native_wakeup")
                        )
                        return Outcome.success({
                            "admitted": True,
                            "reason": bypass_reason,
                            "trigger_facts": facts,
                            "mentioned": bool(facts["mentioned"]),
                            "context_key": context.key,
                            "event_id": captured.event_id,
                            "admin_bypass": True,
                        })
                    if reason := hold_reason(event):
                        return Outcome.success({"admitted": False, "reason": reason})
                    from companion_v2.role_work.life.rest_gate import group_sleep_mute_decision
                    values = await asyncio.to_thread(group_participation_settings, self.runtime, context)
                    facts = group_trigger_facts(event, context.scope.account_id)
                    sleep_mute = await asyncio.to_thread(
                        group_sleep_mute_decision,
                        self.runtime,
                        context,
                        now=self.now(),
                        mute_enabled=values["sleep_mute_group_enabled"],
                        allow_wake=values["sleep_mute_group_allow_wake"],
                        mentioned=bool(facts["mentioned"]),
                        text=captured.text,
                        turn_intent_bundle=existing_event_bundle,
                    )
                    if sleep_mute["muted"]:
                        logger.info(
                            "[CompanionV2] 角色睡眠中，群聊静默拦截 target=%s event_id=%s allow_wake=%s source=%s",
                            target.target_id, captured.event_id,
                            sleep_mute["allow_wake"], sleep_mute.get("sleep_source") or "sleep",
                        )
                        return Outcome.success({
                            "admitted": False,
                            "reason": sleep_mute["reason"],
                            "sleep_mute": sleep_mute,
                            "trigger_facts": facts,
                            "mentioned": facts["mentioned"],
                            "context_key": context.key,
                            "event_id": captured.event_id,
                        })
                    from companion_v2.conversation.reply_settings import GROUP
                    if reply_snapshot is None:
                        reply_snapshot = await asyncio.to_thread(
                            self.application.reply_settings.snapshot, context.actor, context, self.now(),
                        )
                    settings = {key.removeprefix(GROUP + "."): value for key, value in reply_snapshot.values.items()}
                    if configured_peer_bot_ids:
                        settings["group_peer_bot_ids"] = list(configured_peer_bot_ids)
                    resolved_talk_value = self._resolve_group_talk_value(settings, reply_snapshot)
                    settings["group_talk_value"] = resolved_talk_value
                    projection = next((persona for persona in self.bridge.groups.personas.values()
                                       if persona.bot_id == context.scope.bot_id and persona.role == captured.role), None)
                    from companion_v2.foundation.async_work import run_sqlite_work_shielded
                    from .core_reply_decision import group_admission_pre_gate_active
                    group_bundle_kw = (
                        {"turn_intent_bundle": existing_event_bundle}
                        if existing_event_bundle is not None else {}
                    )
                    from companion_v2.conversation import group_high_intensity
                    from companion_v2.conversation.reply_settings import group_wakeup_settings
                    wakeup = group_wakeup_settings(settings)
                    semantic_review = None

                    def _evaluate_group_admission_sync():
                        laya_active = bool(
                            (existing_event_bundle is not None and existing_event_bundle.is_laya_bundle)
                            or group_admission_pre_gate_active(self.application, context)
                        )
                        cons_no_laya = not laya_active
                        try:
                            cont = participation.admission.continuation_status(
                                context, captured.instruction, captured.at, settings=settings,
                                event_id=captured.event_id, conservative_without_laya=cons_no_laya,
                            )
                        except Exception as error:
                            raise TaskError(
                                "group_continuation_unavailable",
                                "automatic group follow-up policy could not be verified",
                            ) from error
                        cand_reason = participation.admission.candidate(
                            context, text=captured.text, instruction=captured.instruction, at=captured.at,
                            settings=settings, participation=values,
                            persona_name=projection.persona_id if projection is not None else "",
                            event_id=captured.event_id, continuation=cont,
                            merged_event_ids=merged_event_ids,
                            conservative_without_laya=cons_no_laya,
                            peer_bot_ids=configured_peer_bot_ids,
                            is_known_peer_bot=sender_platform_is_bot,
                            **group_bundle_kw, **facts,
                        )
                        interj_rt = (
                            participation.interjection_runtime_policy(
                                context, values=values, settings=settings, at=captured.at,
                            )
                            if hasattr(participation, "interjection_runtime_policy")
                            else {}
                        )
                        q_ref = None
                        if (wakeup["group_wakeup_semantic_review_enabled"] and wakeup["group_wakeup_enabled"]
                                and cand_reason in ("", "question") and not cont["limit_reached"]
                                and not any(facts.get(name) for name in ("mentioned", "native_wakeup", "mentions_others", "reply_ids", "has_image"))
                                and wakeup["group_wakeup_question_enabled"]):
                            q_ref = participation.admission.question_reference(
                                context, text=captured.text, instruction=captured.instruction, at=captured.at,
                                settings=settings, event_id=captured.event_id, merged_event_ids=merged_event_ids,
                                **group_bundle_kw,
                            )
                        return cont, cand_reason, interj_rt, q_ref, cons_no_laya

                    continuation, reason, interjection_runtime, question, conservative_no_laya = await run_sqlite_work_shielded(
                        _evaluate_group_admission_sync,
                    )
                    if (wakeup["group_wakeup_semantic_review_enabled"] and wakeup["group_wakeup_enabled"]
                            and reason in ("", "question") and not continuation["limit_reached"]
                            and not any(facts.get(name) for name in ("mentioned", "native_wakeup", "mentions_others", "reply_ids", "has_image"))):
                        threshold = wakeup["group_wakeup_question_threshold"]
                        score = question["score"] if question else 0
                        near_threshold = (max(1, threshold - 20) <= score
                                          and (score <= threshold or (question or {}).get("source") == "structure"))
                        interest = not reason and any(word.casefold() in captured.text.casefold()
                                                       for word in wakeup["group_wakeup_interest_keywords"])
                        if near_threshold or interest:
                            from companion_v2.decision.conversation import decision_advice
                            from .core_reply_decision import review_group_candidate
                            candidate_reason = "question" if near_threshold else "interest"
                            semantic_review = await review_group_candidate(event, {
                                "channel": "group", "context": context, "native_input": captured,
                                "instruction": captured.instruction,
                                "group_trigger": facts, "group_admission": {
                                    "reason": candidate_reason, "question_reference": question,
                                    "continuation": continuation,
                                    "participation_policy": {
                                        "question_enabled": wakeup["group_wakeup_question_enabled"],
                                        "question_threshold": threshold,
                                        "interjection_enabled": values["enable_group_interjection"],
                                        "gray_zone_review": True,
                                        **interjection_runtime,
                                    },
                                },
                            }, application=self.application, at=captured.at)
                            active, _ = decision_advice(semantic_review)
                            if active.get("action") in ("wait", "silent"):
                                reason = ""
                            elif active.get("action") in ("reply", "clarify", "interject"):
                                reason = candidate_reason
                    courtesy_turn.unsolicited = reason in {"question", "interest", "natural_view", "interjection"}
                    if reason and hold_reason(event):
                        return Outcome.success({"admitted": False, "reason": hold_reason(event)})
                    # Issue #836: mention/wakeup candidates are direct addresses;
                    # the high-intensity closeout cooldown must not swallow them.
                    addressed = facts["mentioned"] or facts["native_wakeup"] or reason in group_high_intensity.BYPASS_REASONS

                    def _evaluate_group_guards_sync():
                        local_reason = reason
                        closeout_state = participation.high_intensity_state(
                            context, captured.instruction, at=captured.at, settings=settings,
                        )
                        if local_reason and not addressed:
                            air_dec = participation.evaluate_air_guard(
                                context,
                                captured.instruction,
                                at=captured.at,
                                settings=settings,
                                reason=local_reason,
                                addressed=addressed,
                                event_id=captured.event_id,
                                closeout=closeout_state,
                                is_known_peer_bot=sender_platform_is_bot,
                            )
                            if not air_dec.allowed:
                                return closeout_state, "", ("air", local_reason, air_dec), None
                        if local_reason:
                            gate_air = participation.air_settings(settings)
                            # Issue #836: an explicit mention or host wakeup is the
                            # member addressing the bot directly; the air-guard
                            # budget exists to damp autonomous chatter, so never let
                            # its window cap or budget silently drop these.
                            if gate_air["group_high_intensity_enabled"] and not addressed:
                                from companion_v2.conversation import group_topic_gate
                                reply_ids = facts.get("reply_ids") or ()
                                reply_to_id = str(reply_ids[0]) if reply_ids else ""
                                allowed_g, gate_info = group_topic_gate.decide(
                                    self.runtime, context, event_id=captured.event_id, reason=local_reason,
                                    text=captured.text, at=captured.at, enabled=True,
                                    window_seconds=gate_air["group_air_guard_window_seconds"],
                                    max_replies=max(2, gate_air["group_air_guard_max_bot_replies"]),
                                    reply_to_id=reply_to_id,
                                    commit=False,
                                )
                                if not allowed_g:
                                    return closeout_state, "", None, (local_reason, gate_info)
                        return closeout_state, local_reason, None, None

                    closeout, next_reason, air_skip_log, topic_skip_log = await run_sqlite_work_shielded(
                        _evaluate_group_guards_sync,
                    )
                    if air_skip_log is not None:
                        _, skipped_reason, air_decision = air_skip_log
                        logger.info(
                            "[CompanionV2] 群聊空气护栏跳过自主插话 reason=%s guard=%s debt=%s turns_since=%s prob=%s",
                            skipped_reason, air_decision.reason, air_decision.debt_turns,
                            air_decision.turns_since_bot_reply, air_decision.inspect_probability,
                        )
                    if topic_skip_log is not None:
                        skipped_reason, gate = topic_skip_log
                        logger.info(
                            "[CompanionV2] 群聊高压话题排队：本轮跳过 reason=%s decision=%s "
                            "score=%s pending=%s replies=%s",
                            skipped_reason, gate.get("decision"), gate.get("score"),
                            gate.get("pending"), gate.get("replies"),
                        )
                    reason = next_reason
                    repeat_runtime = getattr(self, "group_repeat_runtime", None)
                    if (
                        repeat_runtime is not None
                        and not reason
                        and values.get("enable_group_repeat_follow")
                        and values.get("group_repeat_interrupt_mode") in ("llm", "hybrid")
                        and values.get("group_repeat_interrupt_speculative_prefetch", True)
                    ):
                        repeat_runtime.maybe_prefetch_from_observation(
                            session=self,
                            context=context,
                            native=captured,
                            settings=values,
                            participation=participation,
                            event=event,
                        )
                    if not reason and resolved_talk_value > 0.0:
                        rhythm_runtime = getattr(self, "group_rhythm", None)
                        if rhythm_runtime is not None:
                            rhythm_runtime.schedule_silent_view(
                                context,
                                talk_value=resolved_talk_value,
                                event=event,
                                settings=settings,
                            )
                    if not reason and facts["has_image"] and self.core_reply_observations is not None:
                        try:
                            self.core_reply_observations.media(event, {
                                "context": context, "native_input": captured,
                                "event_id": captured.event_id,
                                "turn_id": "core-reply:" + digest([context.key, captured.event_id]),
                            }, collection_only=True)
                        except Exception as error:
                            logger.warning("[CompanionV2] 群表情后台收录调度降级 error_type=%s",
                                           type(error).__name__)
                    steering_decision = None
                    if (
                        bool(reason)
                        and reason != "repeat"
                        and steering_runtime is not None
                        and steering_runtime.has_active_turn(steering_session_key)
                    ):
                        from .core_reply_steering import extract_steering_attachments, format_steering_event_text
                        steer_mentioned_others = facts.get("mentioned_other_ids", ())
                        steer_display_names = (
                            cached_group_people(self.application, context, member_ids=steer_mentioned_others)[0]
                            if steer_mentioned_others
                            else None
                        )
                        steer_text = format_steering_event_text(
                            event,
                            fallback_text=speaker_text,
                            account_id=context.scope.account_id,
                            display_names=steer_display_names,
                            group_message_text=getattr(captured, "group_message_text", None),
                        )
                        decision = self.try_steer_inflight_turn(
                            event,
                            context=context,
                            session_key=steering_session_key,
                            speaker_id=captured.principal.native_account_id,
                            text=steer_text,
                            event_id=captured.event_id,
                            explicit_mention_bot=bool(facts.get("mentioned")),
                            channel="group",
                            mentioned_other_ids=steer_mentioned_others,
                            incoming_attachments=extract_steering_attachments(event),
                            reply_snapshot=reply_snapshot,
                        )
                        if decision.interrupted:
                            steering_decision = {
                                "interrupted": True,
                                "turn_id": decision.turn_id,
                                "interrupt_count": decision.interrupt_count,
                                "merged_text": decision.merged_text,
                            }
                    return Outcome.success({"admitted": bool(reason), "reason": reason,
                        **({"steering_decision": steering_decision} if steering_decision is not None else {}),
                        **({"semantic_review": semantic_review} if semantic_review is not None else {}),
                        "continuation": continuation,
                        "trigger_facts": facts,
                        "mentioned": facts["mentioned"], "context_key": context.key, "event_id": captured.event_id,
                        "participation_policy": {
                            "question_enabled": wakeup["group_wakeup_enabled"] and wakeup["group_wakeup_question_enabled"],
                            "question_threshold": wakeup["group_wakeup_question_threshold"],
                            "interjection_enabled": wakeup["group_wakeup_enabled"] and values["enable_group_interjection"],
                            "interest_probability": wakeup["group_wakeup_interest_probability"],
                            "cooldown_seconds": wakeup["group_wakeup_cooldown_seconds"],
                            **interjection_runtime,
                            **({"mention_force_reply_enabled": True}
                               if values["mention_force_reply_enabled"] else {}),
                        },
                        "question_reference": (question or participation.admission.question_reference(context,
                            text=captured.text, instruction=captured.instruction, at=captured.at,
                            settings=settings, event_id=captured.event_id,
                            merged_event_ids=merged_event_ids, **group_bundle_kw)) if reason == "question" else None})
                return Outcome.success(context)
            except TaskError as error:
                return Outcome.failed(error.code, str(error))
            except Exception as error:
                logger.error("[CompanionV2] 群消息早期预处理异常 target=%s error_type=%s",
                             target.target_id, type(error).__name__)
                return Outcome.failed("host_group_preflight_failed", "group route preflight failed")
            finally:
                if ephem_token:
                    self.bridge.groups.release_ephemeral_turn(target, token=ephem_token)

    def _require_core_reply_target(self, target, captured):
        if self.bridge.target_for_scope(captured.route.scope) != target:
            raise TaskError("host_target_mismatch", "input changed its configured native route")

    def _select_core_reply_context(self, target, captured):
        with self.runtime.transaction():
            context = (self.authority.groups.select(target, captured)
                       if captured.route.scope.kind is ScopeKind.GROUP
                       else self.authority.select(target, captured.route.scope, captured.role))
            if context.scope.kind is ScopeKind.PRIVATE:
                if self.application.private_access_gate.denied(context, at=self.now()):
                    raise PrivateDialogueDenied(context)
            else:
                require(self.application.tasks.check_context_access(
                    context, action="conversation.reply", observed_at=self.now()))
        return context

    @staticmethod
    def _validate_core_group_admission(group_admission, context, captured):
        if group_admission is None:
            return
        if (not isinstance(group_admission, Mapping)
                or group_admission.get("admitted") is not True
                or group_admission.get("context_key") != context.key
                or group_admission.get("event_id") != captured.event_id):
            raise TaskError("group_admission_changed", "group reply candidate changed during capture")

    async def prepare_core_reply_context(self, event, target, *, group_admission=None):
        """Resolve identity and reply settings without starting preparation.

        The private debounce needs the window configuration before it can start
        the quiet timer.  This bounded first phase captures the native input,
        authorizes the context and reads the reply snapshot; the full preparation
        can then reuse the returned plan while the quiet timer runs.
        """
        try:
            await asyncio.to_thread(self.application.require_running)
            connection_lease = self.bridge.connections.acquire((target.platform_id, target.account_id))
            captured = require(await (
                self.bridge.capture_text_only(event)
                if isinstance(target, GroupTarget)
                else self.bridge.capture_core_reply(event)
            ))
            try:
                remember_self = getattr(self.bridge, "remember_runtime_self_id", None)
                if callable(remember_self):
                    await asyncio.to_thread(
                        remember_self,
                        event,
                        platform_id=target.platform_id,
                        account_id=target.account_id,
                        scope_kind="group" if isinstance(target, GroupTarget) else "private",
                    )
            except Exception:
                pass
            captured = await self._materialize_core_conversation(event, target, captured)
            self.bridge.connections.assert_current(connection_lease)
            self._require_core_reply_target(target, captured)
            context = await _run_intake_work(self._select_core_reply_context, target, captured)
            self.bridge.connections.assert_current(connection_lease)
            self._require_core_reply_target(target, captured)
            self._validate_core_group_admission(group_admission, context, captured)
            debounce = None
            private_reply_decision = None
            reply_snapshot = None
            recent_dialogue: tuple[dict[str, str], ...] = ()
            try:
                reply_snapshot = await asyncio.to_thread(
                    self.application.reply_settings.snapshot, context.actor, context, self.now())
                values = {name: reply_snapshot.values[GROUP + "." + name]
                          for name in PRIVATE_DEBOUNCE_DEFAULTS
                          if (GROUP + "." + name) in reply_snapshot.values}
                debounce = private_debounce_settings(values)
                if context.scope.kind is ScopeKind.PRIVATE:
                    decision_values = {name: reply_snapshot.values.get(GROUP + "." + name, default)
                                       for name, default in PRIVATE_REPLY_DECISION_DEFAULTS.items()}
                    private_reply_decision = PrivateReplyDecisionSettings.from_values(decision_values)
            except Exception as error:
                logger.warning("[CompanionV2] 私聊防抖设置暂不可读，保留普通回复 error_type=%s",
                               type(error).__name__)
            if (
                context.scope.kind is ScopeKind.PRIVATE
                and debounce is not None
                and debounce.text_active
                and debounce.semantic_mode == "laya"
            ):
                try:
                    from .core_reply_decision import resolve_application_decision_context_limits
                    from .private_debounce_prewarm import read_recent_private_dialogue

                    deb_limits = resolve_application_decision_context_limits(self.application, context)
                    recent_dialogue = await asyncio.to_thread(
                        read_recent_private_dialogue,
                        self.application,
                        context,
                        at=self.now(),
                        limit=max(2, int(deb_limits.get("debounce_messages") or 2)),
                        max_chars_per_msg=max(150, int(deb_limits.get("debounce_msg_chars") or 150)),
                    )
                except Exception:
                    recent_dialogue = ()
            self.bridge.connections.assert_current(connection_lease)
            self._require_core_reply_target(target, captured)
            return CoreReplyOutcome.success(CoreReplyPlan(
                captured, context, debounce, connection_lease,
                private_reply_decision=private_reply_decision,
                reply_settings_snapshot=reply_snapshot,
                recent_dialogue=recent_dialogue,
            ))
        except TaskError as error:
            return CoreReplyOutcome.from_failure(error)
        except Exception as error:
            logger.error("[CompanionV2] 核心回复上下文解析失败 target=%s error_type=%s",
                         target.target_id, type(error).__name__)
            return Outcome.failed("host_core_reply_prepare_failed",
                                  "core reply admission could not be prepared")

    async def _huawei_health_material(self, context, at):
        if context.scope.kind is not ScopeKind.PRIVATE:
            return None
        try:
            snapshot = await asyncio.to_thread(self.application.perception_settings.capture, context, at)
            settings = snapshot["settings"]
            if settings.get("health_enabled") is not True:
                return None
            service = self.huawei_health
            await service.initialize()
            if not service.is_bound():
                return None
            if not service.allowed_for(context.actor.subject.subject_id,
                                       context.role_binding.role.subject_id):
                return None
            return await service.reply_context()
        except Exception as error:
            logger.warning("[CompanionV2] 华为健康感知读取降级 error_type=%s", type(error).__name__)
            return None

    async def _prepare_telegram_media(self, event, context):
        """Read Telegram attachments within the turn limits before AstrBot collects them."""
        from companion_v2.conversation.media.understanding import settings as understanding_settings
        from .telegram_private_media import needs_preparation, prepare_private_media

        if not needs_preparation(event):
            return
        try:
            settings = (self.bridge.file_settings(context.scope, context.role_binding.role)
                        if self.bridge.file_settings is not None else understanding_settings({}))
        except Exception as error:
            # Unreadable settings must not open documents or quoted videos.
            logger.warning("[CompanionV2] Telegram 附件设置暂不可读 error_type=%s", type(error).__name__)
            settings = None
        await prepare_private_media(event, context.scope, settings)

    def _is_recall_silenced(self, context, event_id, sender_id) -> bool:
        recalls = getattr(getattr(self.application, "messages", None), "recalls", None)
        if recalls is None or context is None or not event_id or not sender_id:
            return False
        if not recalls.recalled(context.scope, str(event_id), str(sender_id)):
            return False
        silence = True
        if self.application.reply_settings is not None:
            try:
                silence = self.application.reply_settings.capture(
                    context, self.now())["settings"].get("recall_silence_enabled", True)
            except Exception:
                silence = True
        return bool(silence)

    async def prewarm_core_reply_static(self, plan):
        """Speculatively pre-warm read-only, user-text-independent state during debounce."""
        if plan is None:
            return None
        context = getattr(plan, "context", None)
        if context is None or getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
            return None
        from .private_debounce_prewarm import prewarm_private_turn_static
        return await prewarm_private_turn_static(
            self.application,
            context,
            at=self.now(),
            reply_snapshot=getattr(plan, "reply_settings_snapshot", None),
        )

    def _resolve_early_voice_policy_hint(self, context, plan, *, now):
        """Read private voice policy hint for early sleep-hold intent routing."""
        try:
            from companion_v2.conversation.reply_settings import (
                GROUP,
                VOICE_FIELDS,
                voice_policy as parse_voice_policy,
            )

            snapshot = getattr(plan, "reply_settings_snapshot", None) if plan is not None else None
            if snapshot is None:
                snapshot = self.application.reply_settings.snapshot(context.actor, context, now)
            voice_names = ("voice_enabled", *("voice_" + name for name in VOICE_FIELDS))
            voice_values = {name: snapshot.values[GROUP + "." + name] for name in voice_names}
            return parse_voice_policy(voice_values)
        except Exception:
            return (
                self.settings.common.voice_reply_policy
                if self.settings.common.voice_reply_enabled else None
            )

    async def _prepare_private_sleep_hold_turn_bundle(self, *, event, context, captured, turn_id, plan):
        """Run single-pass Laya turn intent routing early only for an active sleep-hold candidate.

        Returns the exact 6-tuple shape consumed by ``prepare_core_reply`` so a
        wake-through turn reuses the bundle without calling Laya a second time.
        """
        try:
            from .turn_intent_router import prepare_turn_intent_bundle

            now = self.now()
            snapshot = getattr(plan, "reply_settings_snapshot", None) if plan is not None else None
            if snapshot is not None:
                voice_hint = self._resolve_early_voice_policy_hint(context, plan, now=now)
            else:
                voice_hint = await asyncio.to_thread(
                    self._resolve_early_voice_policy_hint, context, None, now=now,
                )
            bundle_carrier = {
                "channel": "private",
                "turn_id": turn_id,
                "event_id": captured.event_id,
                "context": context,
                "native_input": captured,
                "text": captured.text,
            }
            bundle = await prepare_turn_intent_bundle(
                event=event,
                application=self.application,
                context=context,
                captured=captured,
                prepared=bundle_carrier,
                scope_kind="private",
                at=now,
                voice_policy=voice_hint,
                rest_or_busy_active=True,
                host_context=getattr(getattr(self, "bridge", None), "context", None),
                include_group_decision=False,
            )
            return (
                bundle,
                bundle_carrier.get("_laya_bundle_decision"),
                bundle_carrier.get("_laya_bundle_service"),
                str(bundle_carrier.get("_laya_bundle_outcome") or ""),
                str(bundle_carrier.get("_laya_bundle_reason") or ""),
                bool(bundle_carrier.get("_laya_bundle_included_group_decision")),
            )
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.warning(
                "[CompanionV2] 睡眠挂起前置 Laya 意图路由准备降级 error_type=%s",
                type(error).__name__,
            )
            return None, None, None, "bundle_failed", type(error).__name__, False

    def release_ephemeral_turn_for_prepared(self, prepared) -> None:
        """Idempotently release the active ephemeral turn lease attached to *prepared*."""
        if not isinstance(prepared, dict) or prepared.get("_ephemeral_turn_released"):
            return
        route_key = prepared.get("_ephemeral_route_key")
        if route_key is None:
            return
        prepared["_ephemeral_turn_released"] = True
        token = str(prepared.get("_ephemeral_turn_token") or "")
        groups_bridge = getattr(getattr(self.bridge, "groups", None), "release_ephemeral_turn", None)
        if callable(groups_bridge):
            groups_bridge(route_key, token=token)

    async def prepare_core_reply(self, event, target, *, group_admission=None, plan=None):
        """Prepare only V2 identity and prompt data for AstrBot's normal reply pipeline."""
        async with self._intake_lock(target.target_id):
            presence, typing_context, typing_turn, prepared_ok = None, None, None, False
            inflight_context_key, inflight_turn_id = None, None
            steering_handle = None
            ephemeral_route_key = None
            ephemeral_turn_token = ""
            try:
                await asyncio.to_thread(self.application.require_running)
                if isinstance(target, GroupTarget) and getattr(target, "ephemeral", False):
                    ephemeral_turn_token = self.bridge.groups.acquire_ephemeral_turn(target)
                    if ephemeral_turn_token:
                        ephemeral_route_key = target.route_key
                connection_lease = (plan.connection_lease if plan is not None and plan.connection_lease is not None
                                    else self.bridge.connections.acquire((target.platform_id, target.account_id)))
                self.bridge.connections.assert_current(connection_lease)
                if plan is None:
                    if isinstance(target, GroupTarget):
                        from .core_reply_forwards import get_parsed_forwards as _get_parsed_forwards
                        captured = require(await self.bridge.capture_text_only(
                            event, include_parsed_forwards=_get_parsed_forwards(event) is None))
                    else:
                        captured = require(await self.bridge.capture_core_reply(event))
                    captured = await self._materialize_core_conversation(event, target, captured)
                else:
                    captured = plan.captured
                # Debounce may cross a persona/window change. Always re-resolve
                # under the intake lock and keep the whole transaction together.
                self.bridge.connections.assert_current(connection_lease)
                self._require_core_reply_target(target, captured)
                context = await _run_intake_work(self._select_core_reply_context, target, captured)
                self.bridge.connections.assert_current(connection_lease)
                self._require_core_reply_target(target, captured)
                self._validate_core_group_admission(group_admission, context, captured)
                if await asyncio.to_thread(
                    self._is_recall_silenced, context, captured.event_id, captured.principal.native_account_id
                ):
                    raise TaskError("message_withdrawn", "the trigger message was withdrawn before admission")
                turn_id = "core-reply:" + digest([context.key, captured.event_id])
                early_turn_bundle_result = None
                if context.scope.kind is ScopeKind.PRIVATE:
                    from companion_v2.role_work.life.rest_actions import (
                        PRIVATE_SLEEP_HOLD_REASON,
                        inspect_private_sleep_hold_candidate,
                        private_sleep_hold_decision,
                    )
                    from .turn_intent_router import get_event_turn_intent_bundle

                    sleep_probe = await asyncio.to_thread(
                        inspect_private_sleep_hold_candidate,
                        self.runtime,
                        context,
                        now=self.now(),
                        text=captured.text,
                    )
                    if sleep_probe["candidate"]:
                        sleep_bundle = get_event_turn_intent_bundle(event)
                        if sleep_bundle is None and sleep_probe["needs_intent"]:
                            early_turn_bundle_result = await self._prepare_private_sleep_hold_turn_bundle(
                                event=event,
                                context=context,
                                captured=captured,
                                turn_id=turn_id,
                                plan=plan,
                            )
                            sleep_bundle = early_turn_bundle_result[0]
                            self.bridge.connections.assert_current(connection_lease)
                            if await asyncio.to_thread(
                                self._is_recall_silenced, context, captured.event_id, captured.principal.native_account_id
                            ):
                                raise TaskError(
                                    "message_withdrawn",
                                    "the trigger message was withdrawn before admission",
                                )
                        sleep_hold = await asyncio.to_thread(
                            private_sleep_hold_decision,
                            self.runtime,
                            context,
                            now=self.now(),
                            text=captured.text,
                            event_id=captured.event_id,
                            turn_intent_bundle=sleep_bundle,
                            settings=sleep_probe["settings"],
                        )
                    else:
                        sleep_hold = sleep_probe["decision"]
                    if sleep_hold["held"]:
                        logger.info(
                            "[CompanionV2] 角色真睡眠静默挂起私聊 target=%s event_id=%s sleep=%s wake_at=%s",
                            target.target_id, captured.event_id,
                            sleep_hold.get("sleep"), sleep_hold.get("wake_at"),
                        )
                        return Outcome.failed(
                            PRIVATE_SLEEP_HOLD_REASON,
                            "role is actively sleeping and holding private messages until wake",
                        )
                    await self._prepare_telegram_media(event, context)
                    self.bridge.connections.assert_current(connection_lease)
                from companion_v2.conversation.native_turns import begin_inflight_turn
                begin_inflight_turn(self.runtime, context.key, turn_id, role_owner=context)
                inflight_context_key, inflight_turn_id = context.key, turn_id
                steering_enabled = self._resolve_pre_first_token_steering_enabled()
                steering_session_key = getattr(getattr(context, "scope", None), "key", None) or context.key
                steering_runtime = getattr(self, "reply_steering", None)
                steering_rerun = False
                steering_merged_text = ""
                pre_steering_text = captured.text
                pre_steering_group_text = None
                is_group_scope = context.scope.kind is ScopeKind.GROUP
                original_group_plain_text = (
                    "".join(
                        part.text
                        for part in getattr(event.message_obj, "message", ())
                        if getattr(getattr(part, "type", None), "value", getattr(part, "type", None)) == "Plain"
                        and isinstance(getattr(part, "text", None), str)
                    )
                    if is_group_scope
                    else None
                )
                group_trigger = None
                current_mentioned_other_ids = ()
                if is_group_scope:
                    trigger = (group_admission or {}).get("trigger_facts")
                    group_trigger = dict(trigger if trigger is not None else
                                         group_trigger_facts(event, context.scope.account_id))
                    current_mentioned_other_ids = group_trigger.get("mentioned_other_ids")
                    if current_mentioned_other_ids is None:
                        current_mentioned_other_ids = mentioned_other_account_ids(event, context.scope.account_id)
                steering_display_names = (
                    cached_group_people(self.application, context, member_ids=current_mentioned_other_ids)[0]
                    if current_mentioned_other_ids
                    else None
                )
                from .core_reply_steering import (
                    apply_steered_merged_attachments_to_event,
                    apply_steered_merged_text_to_event,
                    apply_steering_intent_floor,
                    extract_steering_attachments,
                    format_steering_event_text,
                )
                current_steering_attachments = extract_steering_attachments(event)
                steering_initial_text = (
                    format_steering_event_text(
                        event,
                        fallback_text=captured.text,
                        account_id=context.scope.account_id,
                        display_names=steering_display_names,
                        group_message_text=getattr(captured, "group_message_text", None),
                    )
                    if is_group_scope
                    else captured.text
                )
                if steering_runtime is not None:
                    tool_executor = getattr(self.application, "_core_reply_tool_executor", None)
                    pending_rerun = steering_runtime.consume_pending_rerun(
                        steering_session_key,
                        event_id=captured.event_id,
                        event=event,
                    )
                    if pending_rerun is None and steering_runtime.has_active_turn(steering_session_key):
                        steer_decision = self.try_steer_inflight_turn(
                            event,
                            context=context,
                            session_key=steering_session_key,
                            speaker_id=captured.principal.native_account_id,
                            text=steering_initial_text,
                            event_id=captured.event_id,
                            explicit_mention_bot=bool((group_admission or {}).get("mentioned")),
                            channel="group" if is_group_scope else "private",
                            mentioned_other_ids=current_mentioned_other_ids,
                            incoming_attachments=current_steering_attachments,
                            reply_snapshot=getattr(plan, "reply_settings_snapshot", None) if plan is not None else None,
                        )
                        if steer_decision.interrupted:
                            pending_rerun = steering_runtime.consume_pending_rerun(
                                steering_session_key,
                                event_id=captured.event_id,
                                event=event,
                            ) or steer_decision.previous_handle
                    if pending_rerun is not None:
                        steering_handle = steering_runtime.begin_rerun(
                            pending_rerun,
                            event=event,
                            event_id=captured.event_id,
                            tool_executor=tool_executor,
                        )
                        steering_rerun = True
                        steering_merged_text = steering_handle.merged_text
                        if steering_merged_text:
                            captured = self._replace_captured_text(
                                captured,
                                steering_merged_text,
                                update_group_text=is_group_scope,
                            )
                            apply_steered_merged_text_to_event(event, steering_merged_text)
                        merged_added = apply_steered_merged_attachments_to_event(
                            event,
                            steering_handle.merged_attachments,
                            source_events=steering_handle.merged_attachment_sources,
                        )
                        if (
                            is_group_scope
                            and isinstance(group_trigger, dict)
                            and any(
                                getattr(getattr(att, "type", None), "value", getattr(att, "type", None)) == "Image"
                                or type(att).__name__ == "Image"
                                for att in (*steering_handle.merged_attachments, *merged_added)
                            )
                        ):
                            group_trigger["has_image"] = True
                    else:
                        steering_handle = steering_runtime.begin_turn(
                            steering_session_key,
                            turn_id=turn_id,
                            channel="group" if is_group_scope else "private",
                            speaker_id=captured.principal.native_account_id,
                            initial_text=steering_initial_text,
                            origin_key=context.key,
                            event=event,
                            event_id=captured.event_id,
                            initial_mentioned=bool((group_admission or {}).get("mentioned")),
                            primary_quote_anchor_id=captured.event_id,
                            initial_mentioned_other_ids=current_mentioned_other_ids,
                            initial_attachments=current_steering_attachments,
                            enabled=steering_enabled,
                            tool_executor=tool_executor,
                        )
                presence = self.application.presence
                if presence is not None:
                    typing_context, typing_turn = context, turn_id
                    presence.begin_native_reply(context, turn_id)
                # The core request hook re-captures identity before provider dispatch.
                if is_group_scope:
                    if steering_rerun and steering_handle is not None and steering_handle.initial_mentioned:
                        group_trigger["mentioned"] = True
                    combined_mentioned_others = list(current_mentioned_other_ids)
                    if steering_rerun and steering_handle is not None:
                        for uid in steering_handle.all_mentioned_other_ids:
                            if uid not in combined_mentioned_others:
                                combined_mentioned_others.append(uid)
                    if combined_mentioned_others:
                        group_trigger["mentioned_other_ids"] = tuple(combined_mentioned_others)
                        group_trigger["mentions_others"] = True
                    # The captured skeleton retains mentions and media placeholders;
                    # the memory text below intentionally contains only plain words.
                    # A message quoting another message (reply_ids) is never a bare mention,
                    # even when resolved Reply components omit "[引用消息不可用]".
                    group_trigger["bare_mention"] = (
                        group_trigger["mentioned"]
                        and not group_trigger.get("reply_ids")
                        and not strip_address_markers(captured.text).strip()
                    )
                    # Native media fallbacks carry placeholders; only original
                    # Plain components may become a member's memory evidence.
                    pre_steering_group_text = original_group_plain_text
                    effective_group_text = steering_merged_text or original_group_plain_text
                    captured = self._replace_captured_text(
                        captured,
                        effective_group_text,
                        update_group_text=bool(steering_rerun and steering_merged_text),
                        merged_event_ids=tuple((group_admission or {}).get("debounced_event_ids", ())),
                    )
                prewarm = getattr(plan, "prewarm", None) if plan is not None else None
                if not (
                    prewarm is not None
                    and callable(getattr(prewarm, "is_valid_for", None))
                    and prewarm.is_valid_for(context.key)
                ):
                    prewarm = None
                segmentation_settings, presentation_settings = None, None
                group_tool_profile = "full"
                private_tool_profile = "full"
                private_tool_groups = None
                captured_voice_policy, voice_settings_available = None, False
                captured_outbound_settings = None
                captured_group_talk_value = self._resolve_group_talk_value({})
                gate_engines = MULTIMODAL_GATE_DEFAULTS
                astrbot_animated_image_understanding_enabled = False
                forward_adaptation_enabled = True
                if not group_admission or group_admission.get("reason") != "repeat":
                    try:
                        from companion_v2.conversation.segmentation import SegmentationPolicy
                        from companion_v2.conversation.reply_settings import (
                            GROUP, GROUP_RHYTHM_DEFAULTS, OUTBOUND_DEFAULTS, PRIVATE_TOOL_DEFAULTS,
                            PRIVATE_TOOL_PROFILES, RICH_SEND_DEFAULTS, VOICE_FIELDS,
                            group_rhythm_settings, outbound_settings, private_tool_groups_set,
                            rich_send_settings, voice_policy as parse_voice_policy,
                        )
                        from companion_v2.conversation.text_processing import OUTPUT_TEXT_FIELDS
                        from dataclasses import fields
                        snapshot = (
                            prewarm.reply_settings_snapshot
                            if prewarm is not None and prewarm.reply_settings_snapshot is not None
                            else await asyncio.to_thread(
                                self.application.reply_settings.snapshot, context.actor, context, self.now())
                        )
                        presentation_settings = {name: snapshot.values[GROUP + "." + name]
                                                 for name in OUTPUT_TEXT_FIELDS
                                                 if GROUP + "." + name in snapshot.values}
                        rhythm_raw = {
                            name: snapshot.values.get(GROUP + "." + name, default)
                            for name, default in GROUP_RHYTHM_DEFAULTS.items()
                        }
                        try:
                            presentation_settings.update(group_rhythm_settings(rhythm_raw))
                        except Exception:
                            presentation_settings.update(GROUP_RHYTHM_DEFAULTS)
                        rich_send_raw = {
                            name: snapshot.values.get(GROUP + "." + name, default)
                            for name, default in RICH_SEND_DEFAULTS.items()
                        }
                        try:
                            presentation_settings.update(rich_send_settings(rich_send_raw))
                        except Exception:
                            presentation_settings.update(RICH_SEND_DEFAULTS)
                        profile = snapshot.values.get(GROUP + ".group_tool_profile", "full")
                        group_tool_profile = profile if profile in ("lean", "standard", "full") else "full"
                        raw_private_profile = snapshot.values.get(
                            GROUP + ".private_tool_profile", PRIVATE_TOOL_DEFAULTS["private_tool_profile"])
                        private_tool_profile = (raw_private_profile if raw_private_profile in PRIVATE_TOOL_PROFILES
                                                else "full")
                        raw_private_groups = snapshot.values.get(
                            GROUP + ".private_tool_groups", PRIVATE_TOOL_DEFAULTS["private_tool_groups"])
                        try:
                            private_tool_groups = tuple(sorted(private_tool_groups_set(raw_private_groups)))
                        except Exception:
                            private_tool_groups = None
                        astrbot_animated_image_understanding_enabled = (
                            snapshot.values.get(GROUP + ".astrbot_animated_image_understanding_enabled") is True)
                        forward_adaptation_enabled = (
                            snapshot.values.get(GROUP + ".forward_message_adaptation_enabled", True) is not False)
                        names = {field.name for field in fields(SegmentationPolicy)} | {
                            "streaming", "part_gap_mode", "part_gap_ms", "part_gap_min_ms",
                            "part_gap_max_ms", "part_gap_log_base"}
                        segmentation_settings = {name: snapshot.values[GROUP + "." + name] for name in names}
                        t2i_mode = snapshot.values.get(GROUP + ".t2i_segmentation_mode", "per_segment")
                        if t2i_mode in ("per_segment", "whole_reply", "off"):
                            segmentation_settings["t2i_segmentation_mode"] = t2i_mode
                        else:
                            segmentation_settings["t2i_segmentation_mode"] = "per_segment"
                        raw_interrupt_mode = snapshot.values.get(GROUP + ".private_interrupt_mode", "text_only")
                        if raw_interrupt_mode in ("text_only", "off", "all"):
                            segmentation_settings["private_interrupt_mode"] = raw_interrupt_mode
                        else:
                            segmentation_settings["private_interrupt_mode"] = "text_only"
                        gate_settings = {name: snapshot.values.get(GROUP + "." + name)
                                         for name in MULTIMODAL_GATE_DEFAULTS}
                        gate_engines = {name: resolve_gate_engine(prepared=gate_settings, field=name)
                                        for name in MULTIMODAL_GATE_DEFAULTS}
                        if context.scope.kind is ScopeKind.PRIVATE:
                            try:
                                from companion_v2.role_work.state import humanized
                                simulation = (
                                    prewarm.role_state_simulation
                                    if prewarm is not None and isinstance(prewarm.role_state_simulation, dict)
                                    else await asyncio.to_thread(
                                        self.application.role_state.read, context, at=self.now(), injection=True)
                                )
                                values = simulation.get("values") if isinstance(simulation.get("values"), dict) else {}
                                if isinstance(values.get("energy"), int):
                                    segmentation_settings.setdefault("role_energy", values["energy"])
                                if humanized.is_sleepy(simulation):
                                    segmentation_settings.setdefault("role_sleepy", True)
                            except Exception:
                                pass
                        voice_names = ("voice_enabled", *("voice_" + name for name in VOICE_FIELDS))
                        voice_values = {name: snapshot.values[GROUP + "." + name] for name in voice_names}
                        captured_voice_policy = parse_voice_policy(voice_values)
                        outbound_values = {name: snapshot.values.get(
                            GROUP + "." + name, default) for name, default in OUTBOUND_DEFAULTS.items()}
                        try:
                            captured_outbound_settings = outbound_settings(outbound_values)
                        except Exception as error:
                            logger.warning("[CompanionV2] 核心回复出站设置无效，使用默认值 error_type=%s",
                                           type(error).__name__)
                            captured_outbound_settings = dict(OUTBOUND_DEFAULTS)
                        captured_outbound_settings["image_position"] = snapshot.values.get(
                            GROUP + ".image_position", "after_text")
                        captured_outbound_settings["group_auto_quote_policy"] = self._resolve_group_auto_quote_policy(snapshot)
                        outbound_peer_ids = self._configured_group_peer_bot_ids()
                        if outbound_peer_ids:
                            captured_outbound_settings["group_peer_bot_ids"] = list(outbound_peer_ids)
                        captured_outbound_settings["rich_send_orchestrator_enabled"] = bool(
                            presentation_settings.get("rich_send_orchestrator_enabled", False)
                        )
                        captured_group_talk_value = self._resolve_group_talk_value(
                            {key.removeprefix(GROUP + "."): value for key, value in snapshot.values.items()},
                            snapshot,
                        )
                        voice_settings_available = True
                        steering_enabled = self._resolve_pre_first_token_steering_enabled(snapshot)
                    except Exception as error:
                        logger.warning("[CompanionV2] 核心回复文字设置暂不可读，保留宿主发送 error_type=%s", type(error).__name__)
                from .core_reply_forwards import (
                    combine_text_and_forward_summary,
                    get_parsed_forwards,
                )
                parsed_forwards = get_parsed_forwards(event)
                if parsed_forwards is not None:
                    if context.scope.kind is ScopeKind.GROUP:
                        captured = replace(
                            captured,
                            text=combine_text_and_forward_summary(
                                captured.text, parsed_forwards,
                                adaptation_enabled=forward_adaptation_enabled,
                            ),
                        )
                    elif not forward_adaptation_enabled:
                        base_text = self.bridge._core_reply_non_forward_text(event)
                        captured = replace(
                            captured,
                            text=combine_text_and_forward_summary(
                                base_text, parsed_forwards, adaptation_enabled=False,
                            ),
                        )
                if steering_handle is not None:
                    steering_handle.enabled = steering_enabled
                    if not steering_rerun:
                        resolved_initial = steering_initial_text or captured.text
                        if parsed_forwards is not None:
                            resolved_initial = combine_text_and_forward_summary(
                                resolved_initial,
                                parsed_forwards,
                                adaptation_enabled=forward_adaptation_enabled,
                            )
                        steering_handle.initial_text = resolved_initial
                        if current_mentioned_other_ids:
                            steering_handle.initial_mentioned_other_ids = current_mentioned_other_ids
                channel = "group" if context.scope.kind is ScopeKind.GROUP else "private"
                laya_turn_bundle = None
                laya_bundle_decision = None
                laya_bundle_service = None
                laya_bundle_outcome = ""
                laya_bundle_reason = ""
                laya_bundle_included_group = False
                prompt_instruction, stable_prompt_instruction = "", ""
                prompt_context_instruction, prompt_context_blocks = "", ()
                context_section_snapshots = ()
                daily_pin_date = ""
                context_sections, expression_signal_ids = (), ()
                cross_window_coverage = "none"
                perception_options = None
                perception_context, perception_instructions, perception_guidance = "", (), ""
                perception_style = None
                perception_policy = None
                static_contract_features = None
                static_material_rules = None
                message_alias_map = None
                message_alias_meta = None
                group_lurking_context = ""
                native_contact_parts = ()
                context_materials, preparation_steps = (), ()
                presealed_laya_decision = None
                presealed_laya_cache = None
                presealed_style_decision = None
                try:
                    from .core_reply_context import (
                        build_core_reply_prompt_async,
                        prepare_live_style_recall,
                    )
                    if not group_admission or group_admission.get("reason") != "repeat":
                        build_started_at = self.now()
                        from .external_memory import prepare_external_memory
                        from .knowledge_sources import prepare_official_knowledge_hits

                        async def _load_keywords():
                            registry = getattr(self.application, "keyword_materials", None)
                            if registry is None:
                                return ()
                            try:
                                return await registry.prepare(
                                    context, getattr(captured, "text", "") or "", at=self.now())
                            except Exception as error:
                                logger.warning("[CompanionV2] 关键词材料未注入 error_type=%s",
                                               type(error).__name__)
                                return ()

                        async def _prepare_turn_bundle():
                            if early_turn_bundle_result is not None:
                                return early_turn_bundle_result
                            try:
                                from .turn_intent_router import prepare_turn_intent_bundle
                                voice_hint = (
                                    captured_voice_policy
                                    if voice_settings_available
                                    else (self.settings.common.voice_reply_policy
                                          if self.settings.common.voice_reply_enabled else None)
                                )
                                bundle_carrier = {
                                    "channel": channel,
                                    "turn_id": turn_id,
                                    "event_id": captured.event_id,
                                    "context": context,
                                    "native_input": captured,
                                    "text": captured.text,
                                    **({"steering_rerun": True, "steering_merged_text": steering_merged_text}
                                       if steering_rerun and steering_merged_text else {}),
                                    **({"group_admission": dict(group_admission)} if group_admission is not None else {}),
                                    **({"group_trigger": dict(group_trigger)} if group_trigger is not None else {}),
                                }
                                bundle = await prepare_turn_intent_bundle(
                                    event=event,
                                    application=self.application,
                                    context=context,
                                    captured=captured,
                                    prepared=bundle_carrier,
                                    scope_kind=channel,
                                    at=self.now(),
                                    voice_policy=voice_hint,
                                    host_context=getattr(getattr(self, "bridge", None), "context", None),
                                    group_admission=group_admission,
                                    group_trigger=group_trigger,
                                    include_group_decision=(channel == "group"),
                                )
                                return (
                                    bundle,
                                    bundle_carrier.get("_laya_bundle_decision"),
                                    bundle_carrier.get("_laya_bundle_service"),
                                    str(bundle_carrier.get("_laya_bundle_outcome") or ""),
                                    str(bundle_carrier.get("_laya_bundle_reason") or ""),
                                    bool(bundle_carrier.get("_laya_bundle_included_group_decision")),
                                )
                            except asyncio.CancelledError:
                                raise
                            except Exception as error:
                                logger.warning("[CompanionV2] Laya 单次意图路由准备降级 error_type=%s",
                                               type(error).__name__)
                                return None, None, None, "bundle_failed", type(error).__name__, False

                        async def _run_preseal_expression_style():
                            nonlocal presealed_laya_decision, presealed_laya_cache, presealed_style_decision
                            try:
                                from .core_reply_decision import preseal_laya_for_expression_style
                                draft_prepared = {
                                    "channel": channel,
                                    "context": context,
                                    "native_input": captured,
                                    "text": captured.text,
                                    "instruction": captured.instruction,
                                    "event_id": captured.event_id,
                                    "turn_id": turn_id,
                                    "group_trigger": group_trigger,
                                    **({"group_admission": dict(group_admission)} if group_admission is not None else {}),
                                }
                                presealed_laya_decision = await preseal_laya_for_expression_style(
                                    event, draft_prepared, application=self.application, at=self.now(),
                                )
                                presealed_laya_cache = draft_prepared.get("_presealed_laya")
                                presealed_style_decision = draft_prepared.get("laya_style_decision")
                            except asyncio.CancelledError:
                                raise
                            except Exception as error:
                                logger.debug("[CompanionV2] 表达风格前置 Laya 分类降级 error_type=%s",
                                             type(error).__name__)

                        async def _prepare_memory_and_laya():
                            nonlocal laya_turn_bundle, laya_bundle_decision, laya_bundle_service
                            nonlocal laya_bundle_outcome, laya_bundle_reason, laya_bundle_included_group
                            nonlocal presealed_laya_decision, presealed_style_decision
                            (
                                laya_turn_bundle,
                                laya_bundle_decision,
                                laya_bundle_service,
                                laya_bundle_outcome,
                                laya_bundle_reason,
                                laya_bundle_included_group,
                            ) = await _prepare_turn_bundle()
                            if laya_turn_bundle is not None:
                                if steering_handle is not None:
                                    if not steering_rerun:
                                        steering_handle.record_initial_intent(laya_turn_bundle)
                                    else:
                                        floored_bundle, floor_applied = apply_steering_intent_floor(
                                            laya_turn_bundle, steering_handle,
                                        )
                                        if floor_applied:
                                            laya_turn_bundle = floored_bundle
                                            try:
                                                from .turn_intent_router import TURN_INTENT_BUNDLE_EXTRA
                                                from .turn_semantics_bus import publish_turn_semantics
                                                setter = getattr(event, "set_extra", None)
                                                if callable(setter):
                                                    setter(TURN_INTENT_BUNDLE_EXTRA, laya_turn_bundle)
                                                publish_turn_semantics(
                                                    turn_id,
                                                    laya_turn_bundle,
                                                    host_context=getattr(getattr(self, "bridge", None), "context", None),
                                                    scope_kind=laya_turn_bundle.scope_kind,
                                                )
                                            except Exception:
                                                pass
                                presealed_style_decision = {
                                    name: choice for name in ("reply_intent", "reply_style")
                                    if (choice := getattr(laya_turn_bundle, name, None)) is not None
                                } or None
                                presealed_laya_decision = presealed_style_decision
                                return await prepare_external_memory(
                                    self.bridge.context, self.application, context, captured,
                                    turn_intent_bundle=laya_turn_bundle,
                                )
                            # Only fall back to standalone preseal expression style when the
                            # bundle feature itself was explicitly opted out. If the bundle
                            # was attempted and failed/timed out/circuit-opened on this turn,
                            # NEVER double-hit the failing Laya endpoint.
                            if laya_bundle_outcome in {"bundle_opt_in_disabled", "explicitly_disabled"}:
                                ext_mem, _ = await asyncio.gather(
                                    prepare_external_memory(
                                        self.bridge.context, self.application, context, captured,
                                    ),
                                    _run_preseal_expression_style(),
                                )
                                return ext_mem
                            return await prepare_external_memory(
                                self.bridge.context, self.application, context, captured,
                            )

                        async def _prepare_style_vector():
                            return await prepare_live_style_recall(
                                self.application, context, captured,
                            )

                        (
                            keyword_entries,
                            health_material,
                            external_memory,
                            official_knowledge_hits,
                            private_group_context,
                            style_query_vector,
                        ) = await asyncio.gather(
                            _load_keywords(),
                            self._huawei_health_material(context, self.now()),
                            _prepare_memory_and_laya(),
                            prepare_official_knowledge_hits(
                                self.application, context, getattr(captured, "text", "") or ""),
                            self._private_group_context(context, captured),
                            _prepare_style_vector(),
                        )
                        prompt_at = self.now()
                        group_topic_card = (
                            self._resolve_group_topic_card(context)
                            if channel == "group"
                            else None
                        )
                        # 组装提示词要遍历来源依赖并逐节点读库；放在事件循环上会
                        # 让整条消息（以及同进程的群聊）一起卡住十几秒。
                        # 这一步是纯读：放到工作线程，锁仍是同一把，顺序不变。
                        from .core_reply_context import extract_style_laya_selected_ids
                        style_laya_selected_ids = (
                            extract_style_laya_selected_ids(laya_turn_bundle)
                            or extract_style_laya_selected_ids(presealed_laya_decision)
                        )
                        prompt = await build_core_reply_prompt_async(
                            self.application, context, captured, at=prompt_at,
                            keyword_materials=keyword_entries,
                            health_material=health_material,
                            external_memory=external_memory,
                            group_trigger=group_trigger,
                            private_group_context=private_group_context,
                            official_knowledge_hits=official_knowledge_hits,
                            laya_decision=presealed_laya_decision,
                            prewarm=prewarm,
                            style_query_vector=style_query_vector,
                            style_laya_selected_ids=style_laya_selected_ids,
                            group_topic_card=group_topic_card)
                        prompt_instruction = getattr(prompt, "context_instruction", prompt.instruction)
                        prompt_context_instruction = prompt_instruction
                        prompt_context_blocks = getattr(prompt, "context_blocks", ())
                        context_section_snapshots = getattr(prompt, "section_snapshots", ())
                        daily_pin_date = getattr(prompt, "daily_pin_date", "")
                        stable_prompt_instruction = getattr(prompt, "stable_instruction", "")
                        context_sections = prompt.sections
                        cross_window_coverage = getattr(prompt, "cross_window_coverage", "none")
                        expression_signal_ids = getattr(prompt, "expression_signal_ids", ())
                        context_materials = getattr(prompt, "materials", ())
                        perception_options = getattr(prompt, "perception_options", None)
                        perception_context = getattr(prompt, "perception_context", "")
                        perception_instructions = getattr(prompt, "perception_instructions", ())
                        perception_guidance = getattr(prompt, "perception_guidance", "")
                        perception_style = getattr(prompt, "perception_style", None)
                        perception_policy = getattr(prompt, "perception_policy", None)
                        static_contract_features = getattr(prompt, "static_contract_features", None)
                        static_material_rules = getattr(prompt, "static_material_rules", None)
                        message_alias_map = getattr(prompt, "message_alias_map", None)
                        message_alias_meta = getattr(prompt, "message_alias_meta", None)
                        group_lurking_context = getattr(prompt, "group_lurking_context", "") or ""
                        native_contact_parts = getattr(prompt, "native_contact_parts", ())
                        preparation_steps = ({"name": "context_build", "state": "returned",
                            "started_at": stamp(build_started_at), "finished_at": stamp(self.now()),
                            "elapsed_ms": getattr(prompt, "build_ms", None)},)
                except Exception as error:
                    logger.warning("[CompanionV2] 核心回复背景准备降级 target=%s error_type=%s",
                                   target.target_id, type(error).__name__)
                reaction_reply_enabled = False
                if not group_admission or group_admission.get("reason") != "repeat":
                    try:
                        from .core_reply_reaction_delivery import prepare_reaction_turn
                        is_ephemeral_group = bool(
                            ephemeral_route_key is not None
                            or (isinstance(target, GroupTarget) and getattr(target, "ephemeral", False))
                        )
                        reaction_kwargs = {}
                        if laya_turn_bundle is not None:
                            reaction_kwargs["turn_intent_bundle"] = laya_turn_bundle
                        if is_ephemeral_group:
                            reaction_kwargs["read_only"] = True
                        reaction_reply_enabled = await _run_intake_work(
                            prepare_reaction_turn,
                            getattr(self.application.tools, "semantic", None), context, captured, turn_id,
                            **reaction_kwargs)
                    except Exception as error:
                        logger.warning("[CompanionV2] 表情回复准备降级 error_type=%s", type(error).__name__)
                voice_policy, configured_voice_policy = None, None
                singsing_enabled = False
                configured_singsing_enabled = False
                voice_primary_mention = False
                voice_explicit_request = False
                voice_random_flip = False
                voice_multimodal_gate = None
                is_group_repeat = group_admission and group_admission.get("reason") == "repeat"
                if not is_group_repeat:
                    from companion_v2.conversation.multimodal_gate import (
                        evaluate_voice_turn_gate,
                        is_explicit_voice_request,
                    )
                    from companion_v2.conversation.voice_reply import eligible, voice_policy_for_turn
                    if voice_settings_available:
                        configured_voice_policy = captured_voice_policy
                    else:
                        common_settings = self.settings.common
                        configured_voice_policy = (common_settings.voice_reply_policy
                                                   if common_settings.voice_reply_enabled else None)
                    admin_override = None
                    if await asyncio.to_thread(self._actor_is_core, context):
                        from .voice import admin_voice_override, tts_provider_catalog
                        admin_override = admin_voice_override(
                            configured_voice_policy, captured.text,
                            tts_provider_catalog(self.bridge.context))
                    if configured_voice_policy is not None and (
                            getattr(self.settings.common, "voice_singsing_enabled", False)
                            and configured_voice_policy.uses_model_tags
                            and configured_voice_policy.direction_mode != "off"):
                        configured_singsing_enabled = await singsing_route_available(
                            self.bridge.context, event.unified_msg_origin,
                            configured_voice_policy.provider_for_language(channel),
                            config_umo=singsing_config_origin(event))
                    if admin_override is not None:
                        configured_voice_policy = configured_voice_policy or admin_override
                        voice_policy = admin_override
                        voice_explicit_request = True
                    elif configured_voice_policy is not None:
                        bundle_kw = {"turn_intent_bundle": laya_turn_bundle} if laya_turn_bundle is not None else {}
                        candidate = voice_policy_for_turn(configured_voice_policy, captured.text, **bundle_kw)
                        primary_mention = self._core_user_mention_matches(
                            event, context, candidate, captured.text, captured.at)
                        voice_explicit_request = is_explicit_voice_request(
                            captured.text,
                            policy=candidate,
                            primary_mention=primary_mention,
                            **bundle_kw,
                        )
                        voice_random_flip = (
                            candidate.chance(channel) < 1.0 and not voice_explicit_request
                        )
                        allow_singing = (getattr(self.settings.common, "voice_singsing_enabled", False)
                                         and candidate.uses_model_tags and candidate.direction_mode != "off")
                        voice_eligible = eligible(candidate, input_text=captured.text, kind=channel,
                                                  batch_id=turn_id, primary_mention=primary_mention, **bundle_kw)
                        if allow_singing and (voice_eligible or eligible(
                                candidate, input_text=captured.text, kind=channel, batch_id=turn_id,
                                primary_mention=primary_mention, allow_singing=True, **bundle_kw)):
                            if (candidate.provider_for_language(channel)
                                    == configured_voice_policy.provider_for_language(channel)):
                                singsing_enabled = configured_singsing_enabled
                            else:
                                singsing_enabled = await singsing_route_available(
                                    self.bridge.context, event.unified_msg_origin,
                                    candidate.provider_for_language(channel), config_umo=singsing_config_origin(event))
                        if voice_eligible or singsing_enabled:
                            gate = evaluate_voice_turn_gate(
                                user_text=captured.text,
                                policy=candidate,
                                primary_mention=primary_mention,
                                turn_intent_bundle=laya_turn_bundle,
                                engine=gate_engines["voice_gate_engine"],
                                random_flip=voice_random_flip,
                            )
                            voice_multimodal_gate = gate.to_dict()
                            if gate.allow or singsing_enabled:
                                if primary_mention:
                                    voice_primary_mention = True
                                    mention_prompt = "主要用户的已认证账号在本轮原生消息中被提及，且正文命中定向语音词。"
                                    extra_prompt = "\n".join(part for part in (
                                        candidate.extra_prompt.strip(), mention_prompt,
                                        candidate.primary_mention_prompt.strip()) if part)
                                    candidate = replace(candidate, trigger_mode="adaptive", cooldown_seconds=0,
                                        private_cooldown_seconds=-1, group_cooldown_seconds=-1,
                                                        extra_prompt=extra_prompt)
                                voice_policy = candidate
                            else:
                                logger.info(
                                    "[CompanionV2][media] stage=gate media=voice state=suppressed reason=%s tier=%s",
                                    gate.reason, gate.tier,
                                )
                from .fish_audio import provider_direction, provider_is_breeze
                voice_direction = await provider_direction(self.bridge.context, voice_policy, event.unified_msg_origin, channel)
                # 可见正文的清洗按本轮真实 Provider 走：只有 Breeze 认那 34 个中文标签。
                voice_provider_is_breeze = await provider_is_breeze(
                    self.bridge.context, voice_policy, event.unified_msg_origin, channel)
                if configured_voice_policy is None:
                    configured_voice_direction = ""
                elif (
                    voice_policy == configured_voice_policy
                    and not any(
                        getattr(voice_policy, attr, "")
                        for attr in ("_provider_override", "_model_override", "_voice_override")
                    )
                ):
                    configured_voice_direction = voice_direction
                else:
                    configured_voice_direction = await provider_direction(
                        self.bridge.context, configured_voice_policy, event.unified_msg_origin, channel)
                stage_expression_signal_ids = expression_signal_ids
                if isinstance(presealed_laya_cache, Mapping):
                    pre_result = presealed_laya_cache.get("result")
                    if isinstance(pre_result, Mapping):
                        from companion_v2.decision.conversation import decision_advice as _decision_advice
                        pre_active, _ = _decision_advice(pre_result)
                        if pre_active.get("action") in ("wait", "silent"):
                            stage_expression_signal_ids = ()
                if await asyncio.to_thread(
                    self._is_recall_silenced, context, captured.event_id, captured.principal.native_account_id
                ):
                    raise TaskError("message_withdrawn", "the trigger message was withdrawn before admission")
                self.bridge.connections.assert_current(connection_lease)
                self._require_core_reply_target(target, captured)
                source_future = None
                maintenance_future = None
                from .dsh.provenance import is_internal
                from .dsh.commands import is_direct_command
                internal_report = is_internal(event) or is_direct_command(event)
                ledger_captured = (
                    replace(
                        captured,
                        text=(
                            pre_steering_group_text
                            if context.scope.kind is ScopeKind.GROUP and pre_steering_group_text is not None
                            else pre_steering_text
                        ),
                    )
                    if steering_rerun and steering_merged_text and parsed_forwards is None
                    else captured
                )
                from .group_scope_resolver import get_frozen_group_decision
                group_decision = get_frozen_group_decision(event) if context.scope.kind is ScopeKind.GROUP else None
                ephemeral_group = context.scope.kind is ScopeKind.GROUP and getattr(target, "ephemeral", False)
                persist_group_dir = (
                    (not ephemeral_group)
                    if group_decision is None
                    else group_decision.persist_in_group_directory
                )
                allow_group_rhythm = (
                    (not ephemeral_group)
                    if group_decision is None
                    else group_decision.allow_unsolicited_admission
                )
                if self.core_reply_observations is not None and not internal_report and persist_group_dir:
                    try:
                        source_future = self.core_reply_observations.input(context, ledger_captured, turn_id=turn_id,
                            expression_signal_ids=stage_expression_signal_ids)
                    except Exception as error:
                        logger.warning("[CompanionV2] 入站后台观察调度降级 error_type=%s", type(error).__name__)
                if not internal_report and persist_group_dir:
                    try:
                        maintenance_future = self.core_reply_maintenance.schedule(
                            context, captured.instruction, source_future=source_future,
                        )
                    except Exception as error:
                        logger.warning("[CompanionV2] 私聊后台绑定调度降级 error_type=%s", type(error).__name__)
                self.bridge.connections.assert_current(connection_lease)
                prepared_ok = True
                return Outcome.success({
                    "context": context,
                    **({"group_capability_decision": group_decision} if group_decision is not None else {}),
                    "connection_lease": connection_lease,
                    "instruction": captured.instruction,
                    "prompt_instruction": prompt_instruction,
                    "prompt_context_instruction": prompt_context_instruction,
                    "prompt_context_blocks": prompt_context_blocks,
                    "context_section_snapshots": context_section_snapshots,
                    "daily_pin_date": daily_pin_date,
                    "native_contact_parts": native_contact_parts,
                    "stable_prompt_instruction": stable_prompt_instruction,
                    "target_id": target.target_id,
                    "channel": channel,
                    "event_id": captured.event_id,
                    "text": captured.text,
                    "context_sections": context_sections,
                    "cross_window_coverage": cross_window_coverage,
                    "perception_options": perception_options,
                    "perception_context": perception_context,
                    "perception_instructions": perception_instructions,
                    "perception_guidance": perception_guidance,
                    "perception_style": perception_style,
                    "perception_policy": perception_policy,
                    "static_contract_features": static_contract_features,
                    "static_material_rules": static_material_rules,
                    **({"message_alias_map": dict(message_alias_map)} if isinstance(message_alias_map, Mapping) and message_alias_map else {}),
                    **({"message_alias_meta": dict(message_alias_meta)} if isinstance(message_alias_meta, Mapping) and message_alias_meta else {}),
                    **({"group_lurking_context": group_lurking_context} if channel == "group" and group_lurking_context else {}),
                    **({"group_talk_value": captured_group_talk_value} if channel == "group" else {}),
                    **({"group_rhythm_runtime": self.group_rhythm}
                       if channel == "group" and allow_group_rhythm and getattr(self, "group_rhythm", None) is not None else {}),
                    "pre_first_token_steering_enabled": steering_enabled,
                    **({"steering_handle": steering_handle} if steering_handle is not None else {}),
                    **({
                        "steering_rerun": True,
                        "steering_merged_text": steering_merged_text,
                        "steering_interrupt_count": steering_handle.interrupt_count,
                        **({"steering_merged_attachments": tuple(steering_handle.merged_attachments)}
                           if steering_handle.merged_attachments else {}),
                        **({"steering_quote_anchor_id": steering_handle.primary_quote_anchor_id}
                           if steering_handle.primary_quote_anchor_id else {}),
                        "steering_initial_was_banter": steering_handle.initial_was_banter,
                        **({"steering_initial_posture": steering_handle.initial_turn_posture}
                           if steering_handle.initial_turn_posture else {}),
                        **({"steering_initial_recall_need": steering_handle.initial_memory_recall_need}
                           if steering_handle.initial_memory_recall_need else {}),
                        **({"steering_initial_group_mood": steering_handle.initial_group_mood}
                           if steering_handle.initial_group_mood else {}),
                        **({"steering_initial_mentioned_other_ids": steering_handle.all_mentioned_other_ids}
                           if steering_handle.all_mentioned_other_ids else {}),
                    } if steering_rerun and steering_handle is not None else {}),
                    "context_materials": context_materials,
                    "preparation_steps": preparation_steps,
                    "expression_signal_ids": expression_signal_ids,
                    **({"_presealed_laya": presealed_laya_cache} if presealed_laya_cache is not None else {}),
                    **({"laya_style_decision": presealed_style_decision} if presealed_style_decision is not None else {}),
                    "turn_id": turn_id,
                    "native_input": ledger_captured,
                    "group_trigger": group_trigger,
                    "native_source_future": source_future,
                    "native_maintenance_future": maintenance_future,
                    "segmentation_settings": segmentation_settings,
                    "presentation_settings": presentation_settings,
                    "group_tool_profile": group_tool_profile,
                    "private_tool_profile": private_tool_profile,
                    **({"private_tool_groups": private_tool_groups} if private_tool_groups is not None else {}),
                    "outbound_settings": captured_outbound_settings,
                    "astrbot_animated_image_understanding_enabled": astrbot_animated_image_understanding_enabled,
                    "forward_adaptation_enabled": forward_adaptation_enabled,
                    "voice_reply_policy": voice_policy,
                    "voice_singsing_enabled": singsing_enabled,
                    "configured_voice_reply_policy": configured_voice_policy,
                    "configured_voice_singsing_enabled": configured_singsing_enabled,
                    "configured_voice_provider_instruction": configured_voice_direction,
                    "voice_primary_mention": voice_primary_mention,
                    "voice_explicit_request": voice_explicit_request,
                    "voice_random_flip": voice_random_flip,
                    "voice_multimodal_gate": voice_multimodal_gate,
                    **gate_engines,
                    "voice_provider_instruction": voice_direction,
                    "voice_provider_is_breeze": voice_provider_is_breeze,
                    "reaction_reply_enabled": reaction_reply_enabled,
                    "laya_turn_bundle": laya_turn_bundle,
                    **({
                        "_ephemeral_route_key": ephemeral_route_key,
                        "_ephemeral_turn_token": ephemeral_turn_token,
                    } if ephemeral_route_key is not None else {}),
                    **({"_laya_bundle_decision": laya_bundle_decision} if laya_bundle_decision is not None else {}),
                    **({"_laya_bundle_service": laya_bundle_service} if laya_bundle_service is not None else {}),
                    **({"_laya_bundle_outcome": laya_bundle_outcome} if laya_bundle_outcome else {}),
                    **({"_laya_bundle_reason": laya_bundle_reason} if laya_bundle_reason else {}),
                    **({"_laya_bundle_included_group_decision": True} if laya_bundle_included_group else {}),
                    **({
                        "_prewarm_relationship_profile": {
                            "context_key": prewarm.context_key,
                            "live": prewarm.relationship_profile_live,
                            "fields": prewarm.relationship_profile_fields,
                        },
                        # SpeculativePrewarmBundle does not carry this flag; keep the key
                        # (consumers check for True) but never raise when it is missing.
                        "_prewarm_image_access_warmed": getattr(prewarm, "image_access_warmed", False),
                        "debounce_prewarm": {
                            "reused": True,
                            "elapsed_ms": prewarm.elapsed_ms,
                        },
                    } if prewarm is not None else {}),
                })
            except TaskError as error:
                return CoreReplyOutcome.from_failure(error)
            except Exception as error:
                logger.error("[CompanionV2] 核心回复准入准备失败 target=%s error_type=%s",
                             target.target_id, type(error).__name__)
                return CoreReplyOutcome.failed("host_core_reply_prepare_failed", "core reply admission could not be prepared")
            finally:
                if not prepared_ok:
                    if ephemeral_route_key is not None:
                        self.bridge.groups.release_ephemeral_turn(ephemeral_route_key, token=ephemeral_turn_token)
                    if steering_handle is not None and getattr(self, "reply_steering", None) is not None:
                        self.reply_steering.finish_turn(steering_handle.session_key, handle=steering_handle)
                    if inflight_context_key and inflight_turn_id:
                        from companion_v2.conversation.native_turns import end_inflight_turn
                        end_inflight_turn(self.runtime, inflight_context_key, inflight_turn_id)
                    if presence is not None and typing_context is not None:
                        presence.finish_native_reply(typing_context, typing_turn)

    def _resolve_group_topic_card(self, context):
        """Return or incrementally update the bounded 5-bucket topic card for a group window."""
        cache = getattr(self, "group_topic_cards", None)
        if cache is None or context is None:
            return None
        scope = getattr(context, "scope", None)
        group_key = str(getattr(scope, "key", "") or getattr(context, "key", "") or "").strip()
        if not group_key:
            return None
        try:
            participation = getattr(getattr(self.application, "tools", None), "group_participation", None)
            admission = getattr(participation, "admission", None)
            if admission is not None and hasattr(admission, "observations") and callable(getattr(admission, "_key", None)):
                obs = tuple(admission.observations.get(admission._key(context), ()) or ())
                window_size = 16
                if len(obs) > window_size:
                    evicted_slice = obs[:-window_size]
                    cursors = getattr(self, "_group_topic_card_cursors", None)
                    if not isinstance(cursors, dict):
                        cursors = {}
                        self._group_topic_card_cursors = cursors
                    prev_seen = int(cursors.get(group_key, 0) or 0)
                    if prev_seen > len(evicted_slice):
                        prev_seen = 0
                    newly_evicted = evicted_slice[prev_seen:]
                    if newly_evicted:
                        messages = [
                            {"role": "user", "content": str(item.get("text") or "").strip()}
                            for item in newly_evicted
                            if isinstance(item, Mapping) and str(item.get("text") or "").strip()
                        ]
                        if messages:
                            cache.update(group_key, messages)
                        cursors[group_key] = len(evicted_slice)
        except Exception as error:
            logger.debug("[CompanionV2] 群聊话题卡增量更新降级 error_type=%s", type(error).__name__)
        return cache.get(group_key)

    async def prepare_lightweight_group_presentation(self, event, target, *, decision):
        """Zero-DB-write role-layer presentation snapshot for ``admin_split_voice`` turns.

        Reads ONLY installation/role configuration inside ``read_snapshot()``,
        never writing ``identity_bindings``, ``identity_grants``,
        ``conversation_routes``, ``group_lurking_messages``, or ``vision_cache``.
        """
        from dataclasses import fields as dataclass_fields
        from types import SimpleNamespace
        from companion_v2.adapters.astrbot.group import group_event_route
        from companion_v2.configuration.models import ConfigLayer, ConfigTarget
        from companion_v2.conversation.reply_settings import (
            GROUP as REPLY_GROUP,
            OUTBOUND_DEFAULTS,
            VOICE_FIELDS,
            outbound_settings as parse_outbound_settings,
            voice_policy as parse_voice_policy,
        )
        from companion_v2.conversation.segmentation import SegmentationPolicy
        from companion_v2.conversation.text_processing import OUTPUT_TEXT_FIELDS
        from companion_v2.conversation.voice_reply import eligible, voice_policy_for_turn
        from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
        from .fish_audio import provider_direction, provider_is_breeze

        try:
            await asyncio.to_thread(self.application.require_running)
            route = group_event_route(event)
            is_bypass_route = bool(
                getattr(target, "ephemeral", False)
                or (decision is not None and decision.is_admin_bypass)
            )
            if is_bypass_route:
                from .group_scope_resolver import live_admin_bypass_still_valid
                if decision is None or not live_admin_bypass_still_valid(self, route, decision, event=event):
                    return Outcome.failed(
                        "host_group_target_required",
                        "non-whitelisted group bypass is disabled",
                    )
            account = self.bridge.groups.accounts.get((target.platform_id, target.account_id))
            if account is None or account.bot_id != target.bot_id:
                return Outcome.failed("host_target_unavailable", "group account is not registered")
            connection_lease = self.bridge.connections.acquire((target.platform_id, target.account_id))
            self.bridge.connections.assert_current(connection_lease)
            _cid, role, _instruction = await self.bridge.groups._role(account, route.session_id)
            self.bridge.connections.assert_current(connection_lease)

            role_subject = (
                role
                if isinstance(role, SubjectRef)
                else SubjectRef(self.runtime.installation_id, SubjectKind.BOT, str(role))
            )
            role_target = ConfigTarget(
                self.runtime.installation_id,
                ConfigLayer.ROLE,
                role_subject,
                bot_id=target.bot_id,
            )

            def _read_role_reply_values():
                with self.application.configuration.store.read_snapshot():
                    definitions = self.application.configuration.registry.group(REPLY_GROUP)
                    reply_owner = self.application.configuration._owners[definitions[0].owner_id]
                    snap = reply_owner.read(role_target, definitions)
                    return {key: item.value for key, item in snap.fields.items()}

            values = await asyncio.to_thread(_read_role_reply_values)

            presentation_settings = {
                name: values[REPLY_GROUP + "." + name]
                for name in OUTPUT_TEXT_FIELDS
                if (REPLY_GROUP + "." + name) in values
            }

            segmentation_settings = None
            if decision.allow_segmentation:
                seg_names = {field.name for field in dataclass_fields(SegmentationPolicy)} | {
                    "streaming", "part_gap_mode", "part_gap_ms", "part_gap_min_ms",
                    "part_gap_max_ms", "part_gap_log_base",
                }
                segmentation_settings = {
                    name: values[REPLY_GROUP + "." + name]
                    for name in seg_names
                    if (REPLY_GROUP + "." + name) in values
                }
                t2i_mode = values.get(REPLY_GROUP + ".t2i_segmentation_mode", "per_segment")
                segmentation_settings["t2i_segmentation_mode"] = (
                    t2i_mode if t2i_mode in ("per_segment", "whole_reply", "off") else "per_segment"
                )

            outbound_vals = {
                name: values.get(REPLY_GROUP + "." + name, default)
                for name, default in OUTBOUND_DEFAULTS.items()
            }
            try:
                captured_outbound = dict(parse_outbound_settings(outbound_vals))
            except Exception:
                captured_outbound = dict(OUTBOUND_DEFAULTS)
            # Lightweight zero-DB presentation mode does not create a
            # NativeConversationInput capture record; explicitly disable
            # quote/@-mention here so runtime behavior matches the snapshot
            # while keeping component_order intact.
            captured_outbound["reply_quote_enabled"] = False
            captured_outbound["reply_quote_group_enabled"] = False
            captured_outbound["reply_mention_speaker_enabled"] = False

            voice_policy = None
            configured_voice_policy = None
            voice_direction = ""
            configured_voice_direction = ""
            voice_provider_is_breeze = False
            singsing_enabled = False
            configured_singsing_enabled = False
            input_text = str(getattr(event, "message_str", "") or "")
            turn_id = "lightweight-group:" + digest([target.target_id, route.event_id])
            if decision.allow_voice:
                voice_names = ("voice_enabled", *("voice_" + name for name in VOICE_FIELDS))
                voice_values = {
                    name: values[REPLY_GROUP + "." + name]
                    for name in voice_names
                    if (REPLY_GROUP + "." + name) in values
                }
                if voice_values:
                    configured_voice_policy = parse_voice_policy(voice_values)
                elif self.settings.common.voice_reply_enabled:
                    configured_voice_policy = self.settings.common.voice_reply_policy
                if configured_voice_policy is not None:
                    candidate = voice_policy_for_turn(configured_voice_policy, input_text)
                    if eligible(candidate, input_text=input_text, kind="group", batch_id=turn_id):
                        voice_policy = candidate
                    voice_direction = await provider_direction(
                        self.bridge.context, voice_policy, event.unified_msg_origin, "group"
                    )
                    voice_provider_is_breeze = await provider_is_breeze(
                        self.bridge.context, voice_policy, event.unified_msg_origin, "group"
                    )
                    configured_voice_direction = (
                        voice_direction
                        if voice_policy == configured_voice_policy
                        else await provider_direction(
                            self.bridge.context, configured_voice_policy, event.unified_msg_origin, "group"
                        )
                    )

            gate_settings = {
                name: values.get(REPLY_GROUP + "." + name)
                for name in MULTIMODAL_GATE_DEFAULTS
            }
            voice_gate_engine = resolve_gate_engine(
                prepared=gate_settings, field="voice_gate_engine"
            )
            group_trigger = group_trigger_facts(event, route.account_id)
            voice_session_id = str(route.session_id or route.group_id).strip()
            voice_conversation_id = str(_cid or voice_session_id).strip()
            voice_render_context = SimpleNamespace(
                scope=ScopeRef(
                    self.runtime.installation_id,
                    route.platform_id,
                    ScopeKind.GROUP,
                    route.group_id,
                    bot_id=str(target.bot_id).strip(),
                    account_id=str(route.account_id).strip(),
                    conversation_id=voice_conversation_id,
                    session_id=voice_session_id,
                ),
                role_binding=SimpleNamespace(role=role_subject),
            )
            if is_bypass_route:
                from .group_scope_resolver import live_admin_bypass_still_valid
                if decision is None or not live_admin_bypass_still_valid(self, route, decision, event=event):
                    return Outcome.failed(
                        "host_group_target_required",
                        "non-whitelisted group bypass is disabled",
                    )
            return Outcome.success({
                "context": None,
                "voice_render_context": voice_render_context,
                "connection_lease": connection_lease,
                "target_id": target.target_id,
                "channel": "group",
                "event_id": route.event_id,
                "turn_id": turn_id,
                "text": input_text,
                "lightweight_presentation_only": True,
                "group_capability_decision": decision,
                "group_trigger": group_trigger,
                "segmentation_settings": segmentation_settings,
                "presentation_settings": presentation_settings,
                "outbound_settings": captured_outbound,
                "voice_reply_policy": voice_policy,
                "voice_singsing_enabled": singsing_enabled,
                "configured_voice_reply_policy": configured_voice_policy,
                "configured_voice_singsing_enabled": configured_singsing_enabled,
                "configured_voice_provider_instruction": configured_voice_direction,
                "voice_provider_instruction": voice_direction,
                "voice_provider_is_breeze": voice_provider_is_breeze,
                "voice_gate_engine": voice_gate_engine,
                "reaction_reply_enabled": False,
                "static_contract_features": {"reaction": False, "send_message_to_user": False},
            })
        except TaskError as error:
            return Outcome.failed(error.code, str(error))
        except Exception as error:
            logger.warning(
                "[CompanionV2] 轻量非白名单群呈现准备失败 target=%s error_type=%s",
                getattr(target, "target_id", "unknown"),
                type(error).__name__,
            )
            return Outcome.failed("lightweight_group_presentation_failed", "lightweight presentation failed")

    def _raw_runtime_config(self) -> dict:
        reader = getattr(self, "_config_reader", None)
        if not callable(reader):
            return {}
        try:
            raw = reader()
        except Exception:
            return {}
        if not isinstance(raw, Mapping):
            return {}
        runtime_cfg = raw.get("runtime")
        return dict(runtime_cfg) if isinstance(runtime_cfg, Mapping) else {}

    async def _on_group_rhythm_wake(self, context, decision, *, reason="silent_view", event=None,
                                    prepared=None, watch=None):
        """Handle quiet-gap ``silent_view`` and ``wait_recheck`` wakeups without replaying user requests."""
        admission = self.application.tools.group_participation.admission
        if admission.has_concurrent_or_newer_core_turn(context, "__rhythm_wake__"):
            return False

        if reason == "silent_view":
            if decision is None or getattr(decision, "admit", False) is not True:
                return False

            def record_silent_pulse():
                self.application.require_running()
                at = self.now()
                require(self.application.tasks.check_context_access(context, action="conversation.reply", observed_at=at))
                return admission.note_rhythm_wake(context, reason="silent_view", at=at)

            recorded = await asyncio.to_thread(record_silent_pulse)
            if recorded:
                logger.info(
                    "[CompanionV2] 群聊静默窥屏就绪 scope=%s reason=%s",
                    getattr(getattr(context, "scope", None), "native_scope_id", "-"),
                    getattr(decision, "reason", "silent_view"),
                )
                hook = getattr(self, "_on_group_rhythm_admitted", None)
                if callable(hook):
                    result = hook(context, decision, reason="silent_view")
                    if asyncio.iscoroutine(result):
                        await result
            return bool(recorded)

        if reason != "wait_recheck" or watch is None:
            return False

        def close_original():
            self.application.require_running()
            at = self.now()
            require(self.application.tasks.check_context_access(context, action="conversation.reply", observed_at=at))
            closed = admission.close_wait(context, (prepared or {}).get("event_id"), wake_at=watch.wake_at, at=at)
            if closed and decision is not None and getattr(decision, "admit", False) is True:
                admission.note_rhythm_wake(context, reason="wait_recheck", at=at)
            return closed

        closed = await asyncio.to_thread(close_original)
        if closed and decision is not None and getattr(decision, "admit", False) is True:
            hook = getattr(self, "_on_group_rhythm_admitted", None)
            if callable(hook):
                result = hook(context, decision, reason="wait_recheck")
                if asyncio.iscoroutine(result):
                    await result
        return bool(closed)

    def _resolve_pre_first_token_steering_enabled(self, snapshot=None) -> bool:
        from .core_reply_steering import resolve_pre_first_token_steering_enabled
        return resolve_pre_first_token_steering_enabled(
            {"runtime": self._raw_runtime_config()},
            snapshot=snapshot,
        )

    @staticmethod
    def _replace_captured_text(captured, text: str, *, update_group_text: bool = False, merged_event_ids=None):
        """Update captured text (and group_message_text on steering reruns) safely."""
        kwargs = {"text": text}
        if update_group_text and hasattr(captured, "group_message_text"):
            kwargs["group_message_text"] = text
        if merged_event_ids is not None and hasattr(captured, "merged_event_ids"):
            kwargs["merged_event_ids"] = merged_event_ids
        try:
            return replace(captured, **kwargs)
        except TypeError:
            for attr, val in kwargs.items():
                try:
                    setattr(captured, attr, val)
                except Exception:
                    pass
            return captured

    def notify_active_reply_wakeup(self, context, *, now=None, explicit_awake: bool = False):
        """Notify the canonical physiological state coordinator when an active reply is delivered."""
        if context is None:
            return None
        life_runtime = getattr(self, "life_runtime", None)
        if life_runtime is None:
            life_runtime = getattr(getattr(self, "application", None), "life_runtime", None)
        notifier = getattr(life_runtime, "notify_active_reply_wakeup", None)
        if not callable(notifier):
            return None
        at = now if now is not None else self.now()
        try:
            result = notifier(context, at, explicit_awake=explicit_awake)
            if asyncio.iscoroutine(result) or hasattr(result, "__await__"):
                try:
                    loop = asyncio.get_running_loop()
                    tasks = getattr(self, "_background_tasks", None)
                    if tasks is None:
                        tasks = set()
                        self._background_tasks = tasks
                    task = loop.create_task(result, name="companion-v2:active-reply-wakeup")
                    tasks.add(task)

                    def _reap(done: asyncio.Task) -> None:
                        tasks.discard(done)
                        if done.cancelled():
                            return
                        exc = done.exception()
                        if exc is not None:
                            logger.debug(
                                "[CompanionV2] 生理状态异步唤醒回调失败 error_type=%s",
                                type(exc).__name__,
                            )

                    task.add_done_callback(_reap)
                except RuntimeError:
                    if hasattr(result, "close"):
                        result.close()
                return None
            return result
        except TypeError:
            try:
                return notifier(context, at)
            except Exception as error:
                logger.debug("[CompanionV2] 生理状态唤醒回调跳过 error_type=%s", type(error).__name__)
                return None
        except Exception as error:
            logger.debug("[CompanionV2] 生理状态唤醒回调跳过 error_type=%s", type(error).__name__)
            return None
    def _resolve_inflight_burst_settings(self, context, snapshot=None) -> tuple[bool, float]:
        from companion_v2.conversation.reply_settings import (
            GROUP,
            INFLIGHT_BURST_DEFAULTS,
            inflight_burst_settings,
        )

        active_snapshot = snapshot
        if active_snapshot is None and context is not None:
            reply_settings_svc = getattr(getattr(self, "application", None), "reply_settings", None)
            if reply_settings_svc is not None and callable(getattr(reply_settings_svc, "snapshot", None)):
                try:
                    active_snapshot = reply_settings_svc.snapshot(context.actor, context, self.now())
                except Exception as error:
                    logger.debug(
                        "[CompanionV2] 在途合并窗口设置暂不可读，使用默认值 error_type=%s",
                        type(error).__name__,
                    )
        values = getattr(active_snapshot, "values", None)
        if not isinstance(values, Mapping):
            return (
                bool(INFLIGHT_BURST_DEFAULTS["inflight_same_sender_burst_merge_enabled"]),
                float(INFLIGHT_BURST_DEFAULTS["inflight_same_sender_burst_window_seconds"]),
            )
        raw = {
            name: values.get(GROUP + "." + name, default)
            for name, default in INFLIGHT_BURST_DEFAULTS.items()
        }
        try:
            normalized = inflight_burst_settings(raw)
        except Exception:
            normalized = dict(INFLIGHT_BURST_DEFAULTS)
        return (
            bool(normalized["inflight_same_sender_burst_merge_enabled"]),
            float(normalized["inflight_same_sender_burst_window_seconds"]),
        )

    def try_steer_inflight_turn(
        self,
        event,
        *,
        context=None,
        session_key: str = "",
        speaker_id: str = "",
        text: str = "",
        event_id: str = "",
        explicit_mention_bot: bool = False,
        channel: str = "",
        mentioned_other_ids=(),
        same_sender_burst_merge_enabled: bool | None = None,
        same_sender_burst_window_seconds: float | None = None,
        incoming_attachments=(),
        reply_snapshot=None,
    ):
        """Attempt pre-first-token steering against an active turn in this session."""
        from .core_reply_steering import (
            DEFAULT_INFLIGHT_BURST_MERGE_ENABLED,
            SAME_SENDER_BURST_MERGE_WINDOW_SECONDS,
            SteeringBlockReason,
            SteeringDecision,
            extract_steering_attachments,
        )
        coordinator = getattr(self, "reply_steering", None)
        if coordinator is None:
            return SteeringDecision(
                interrupted=False,
                block_reason=SteeringBlockReason.NO_ACTIVE_TURN,
                defer_to_next_turn=False,
            )
        key = str(session_key or getattr(getattr(context, "scope", None), "key", "") or getattr(context, "key", "") or "").strip()
        if not key:
            return SteeringDecision(
                interrupted=False,
                block_reason=SteeringBlockReason.NO_ACTIVE_TURN,
                defer_to_next_turn=False,
            )
        if channel == "group":
            from .core_reply_followup_guard import group_event_superseded_reason
            if group_event_superseded_reason(event):
                return SteeringDecision(
                    interrupted=False,
                    block_reason=SteeringBlockReason.SUPERSEDED,
                    defer_to_next_turn=False,
                )
        burst_enabled = same_sender_burst_merge_enabled
        burst_window = same_sender_burst_window_seconds
        if (burst_enabled is None or burst_window is None) and (context is not None or reply_snapshot is not None):
            resolved_enabled, resolved_window = self._resolve_inflight_burst_settings(
                context, snapshot=reply_snapshot,
            )
            if burst_enabled is None:
                burst_enabled = resolved_enabled
            if burst_window is None:
                burst_window = resolved_window
        effective_attachments = incoming_attachments if incoming_attachments else extract_steering_attachments(event)
        return coordinator.try_interrupt(
            key,
            sender_id=speaker_id,
            text=text,
            event_id=event_id,
            explicit_mention_bot=explicit_mention_bot,
            event=event,
            tool_executor=getattr(self.application, "_core_reply_tool_executor", None),
            mentioned_other_ids=mentioned_other_ids,
            same_sender_burst_merge_enabled=bool(
                DEFAULT_INFLIGHT_BURST_MERGE_ENABLED if burst_enabled is None else burst_enabled
            ),
            same_sender_burst_window_seconds=float(
                SAME_SENDER_BURST_MERGE_WINDOW_SECONDS if burst_window is None else burst_window
            ),
            incoming_attachments=effective_attachments,
        )

    def _resolve_group_talk_value(self, settings, snapshot=None):
        from companion_v2.conversation.group_view_rhythm import resolve_talk_value
        from companion_v2.conversation.reply_settings import GROUP

        val = resolve_talk_value(
            settings.get("group_talk_value", 0.0) if isinstance(settings, Mapping) else 0.0,
            default=0.0,
        )
        field = snapshot.fields.get(GROUP + ".group_talk_value") if snapshot is not None else None
        if val == 0.0 and (field is None or not getattr(field, "explicit", False)):
            runtime_cfg = self._raw_runtime_config()
            if "group_talk_value" in runtime_cfg:
                val = resolve_talk_value(runtime_cfg.get("group_talk_value"), default=0.0)
        return val

    def _configured_group_peer_bot_ids(self) -> tuple[str, ...]:
        """Return operator-configured external peer-bot account IDs from runtime config."""
        runtime_cfg = self._raw_runtime_config()
        raw = runtime_cfg.get("group_peer_bot_ids") if isinstance(runtime_cfg, Mapping) else None
        if not isinstance(raw, (list, tuple, set, frozenset)):
            return ()
        out: list[str] = []
        seen: set[str] = set()
        for item in raw:
            clean = str(item or "").strip()
            if clean and clean not in seen:
                seen.add(clean)
                out.append(clean)
        return tuple(out)

    def _resolve_group_auto_quote_policy(self, snapshot=None):
        from companion_v2.conversation.reply_settings import GROUP, GROUP_AUTO_QUOTE_POLICIES

        field = snapshot.fields.get(GROUP + ".group_auto_quote_policy") if snapshot is not None else None
        policy = str(
            snapshot.values.get(GROUP + ".group_auto_quote_policy", "smart_pushed")
            if snapshot is not None else "smart_pushed"
        ).strip().lower()
        has_override = (
            self._has_effective_override(field)
            if hasattr(self, "_has_effective_override")
            else (field is not None and bool(getattr(field, "explicit", False)))
        )
        if not has_override:
            runtime_cfg = self._raw_runtime_config()
            raw_cfg_policy = runtime_cfg.get("group_auto_quote_policy")
            if isinstance(raw_cfg_policy, str) and raw_cfg_policy.strip().lower() in GROUP_AUTO_QUOTE_POLICIES:
                policy = raw_cfg_policy.strip().lower()
        return policy if policy in GROUP_AUTO_QUOTE_POLICIES else "smart_pushed"

    def _actor_is_core(self, context):
        try:
            subject = context.actor.subject
            row = self.runtime.read_one(
                "SELECT tier FROM subject_access_tiers WHERE subject_kind = ? AND subject_id = ?",
                (subject.kind.value, subject.subject_id))
            return bool(row and row["tier"] == AuthorizationTier.CORE.value)
        except Exception:
            return False

    def _core_user_mention_matches(self, event, context, policy, text, at):
        words = policy.primary_mention_words()
        if not words or policy.primary_mention_probability <= 0:
            return False
        compact = text.casefold()
        if not any(word in compact for word in words):
            return False
        scope = context.scope
        for account_id in mentioned_account_ids(event):
            principal = AuthenticatedHostPrincipal(scope.installation_id, HOST_ID, scope.platform,
                account_id, scope.bot_id, scope.account_id)
            try:
                resolved = self.authority.identities.resolve_authenticated(principal, observed_at=at)
                if not resolved.is_success:
                    continue
                subject = resolved.unwrap().subject
                tier = self.runtime.read_one(
                    "SELECT tier FROM subject_access_tiers WHERE subject_kind = ? AND subject_id = ?",
                    (subject.kind.value, subject.subject_id))
                if tier is not None and tier["tier"] == AuthorizationTier.CORE.value:
                    return True
            except Exception:
                continue
        return False

    def _check_reply_availability(self, target):
        self.application.require_running()
        if isinstance(target, GroupTarget):
            from companion_v2.conversation.group_llm_block import GroupLLMBlock
            if GroupLLMBlock(self.application.runtime, now=self.now()).status_for_target(target) is not None:
                raise TaskError("group_llm_blocked",
                                "model replies are temporarily blocked in this group")

    def _check_reply_access(self, target, captured, prepared):
        """Resolve identity, withdrawals and delivery grants on one worker."""
        self.application.require_running()
        actor = require(self.authority.identities.resolve_authenticated(
            captured.principal, observed_at=self.now()))
        persona = require(self.authority.personas.resolve(
            captured.route.scope, observed_at=self.now()))
        if persona.binding.role != captured.role:
            raise TaskError("host_persona_changed", "current native persona differs from the captured role")
        current = TaskContext(actor, persona.binding, captured.recipients)
        original = prepared.get("context")
        if not isinstance(original, TaskContext) or current.key != original.key:
            raise TaskError("core_reply_context_changed", "identity, route or role changed after admission")
        turn_event_ids = []
        surviving_ids = prepared.get("surviving_event_ids")
        if isinstance(surviving_ids, (list, tuple)):
            for item in surviving_ids:
                if isinstance(item, str) and item.strip() and item.strip() not in turn_event_ids:
                    turn_event_ids.append(item.strip())
        else:
            if captured.event_id:
                turn_event_ids.append(captured.event_id)
            merged_ids = prepared.get("merged_event_ids")
            if isinstance(merged_ids, (list, tuple)):
                for item in merged_ids:
                    if isinstance(item, str) and item.strip() and item.strip() not in turn_event_ids:
                        turn_event_ids.append(item.strip())
        sender_id = captured.principal.native_account_id
        recalls = self.application.messages.recalls
        live_event_ids = [
            eid for eid in turn_event_ids
            if not recalls.recalled(current.scope, eid, sender_id)
        ]
        if not live_event_ids and (turn_event_ids or recalls.recalled(
                current.scope, captured.event_id, sender_id)):
            silence = True
            if self.application.reply_settings is not None:
                try:
                    silence = self.application.reply_settings.capture(
                        current, self.now())["settings"].get("recall_silence_enabled", True)
                except Exception:
                    silence = True
            if silence:
                raise TaskError("message_withdrawn",
                                "the trigger message was withdrawn before delivery")
        if current.scope.kind is ScopeKind.PRIVATE:
            if self.application.private_access_gate.denied(current, at=self.now()):
                raise TaskError("private_access_dialogue_denied",
                                "this private user no longer has dialogue permission")
            self.authority.delivery_access(target)
        else:
            require(self.application.tasks.check_context_access(
                current, action="conversation.reply", observed_at=self.now()))
            self.authority.group_delivery.access(target)

    async def authorize_core_reply(self, event, target, prepared):
        """Re-capture the live route and permission immediately before core send."""
        async with self._intake_lock(target.target_id):
            try:
                if isinstance(target, GroupTarget) and getattr(target, "ephemeral", False):
                    groups_bridge = getattr(self.bridge, "groups", None)
                    ephem_token = (
                        str(prepared.get("_ephemeral_turn_token") or "")
                        if isinstance(prepared, Mapping)
                        else ""
                    )
                    has_active_token = (
                        isinstance(prepared, Mapping)
                        and not prepared.get("_ephemeral_turn_released")
                        and prepared.get("_ephemeral_route_key") == target.route_key
                        and bool(ephem_token)
                        and groups_bridge is not None
                        and callable(getattr(groups_bridge, "has_active_ephemeral_turn", None))
                        and groups_bridge.has_active_ephemeral_turn(target, token=ephem_token)
                    )
                    if not has_active_token:
                        raise TaskError(
                            "host_group_target_required",
                            "non-whitelisted group turn is no longer active",
                        )
                    from companion_v2.adapters.astrbot.group import group_event_route
                    from .group_scope_resolver import (
                        get_frozen_group_decision,
                        live_admin_bypass_still_valid,
                    )
                    ephem_route = group_event_route(event)
                    ephem_decision = (
                        prepared.get("group_capability_decision")
                        if isinstance(prepared, Mapping)
                        else None
                    ) or get_frozen_group_decision(event)
                    if (
                        ephem_decision is None
                        or not getattr(ephem_decision, "is_admin_bypass", False)
                        or getattr(ephem_decision, "lightweight_presentation_only", False)
                        or not live_admin_bypass_still_valid(self, ephem_route, ephem_decision, event=event)
                    ):
                        groups_bridge = getattr(self.bridge, "groups", None)
                        full_check = getattr(self.authority, "non_whitelisted_full_companion_enabled", None)
                        if callable(full_check) and not full_check():
                            ephem_map = getattr(groups_bridge, "_ephemeral_targets", None)
                            if isinstance(ephem_map, dict):
                                ephem_map.clear()
                            turn_tokens = getattr(groups_bridge, "_ephemeral_turn_tokens", None)
                            if isinstance(turn_tokens, dict):
                                turn_tokens.clear()
                            if isinstance(prepared, dict):
                                prepared["_ephemeral_turn_released"] = True
                        else:
                            self.release_ephemeral_turn_for_prepared(prepared)
                        raise TaskError("host_group_target_required", "non-whitelisted group bypass is disabled")
                await asyncio.to_thread(self._check_reply_availability, target)
                if not isinstance(prepared, Mapping):
                    raise TaskError("core_reply_context_invalid", "prepared core reply context is unavailable")
                self._assert_reply_lease(prepared)
                if prepared.get("target_id") != target.target_id:
                    self.release_ephemeral_turn_for_prepared(prepared)
                    raise TaskError("core_reply_target_changed", "core reply target changed after admission")
                captured = require(await (
                    self.bridge.capture_text_only(event)
                    if isinstance(target, GroupTarget)
                    else self.bridge.capture_core_reply(event)
                ))
                self._assert_reply_lease(prepared)
                current_target = self.bridge.target_for_scope(captured.route.scope)
                if current_target != target:
                    self.release_ephemeral_turn_for_prepared(prepared)
                    raise TaskError("host_target_mismatch", "core reply route changed after admission")
                if prepared.get("event_id") != captured.event_id:
                    raise TaskError("core_reply_event_changed", "core reply event changed after admission")
                if prepared.get("instruction") != captured.instruction:
                    raise TaskError("core_reply_instruction_changed", "core reply persona instruction changed after admission")

                await _run_intake_work(self._check_reply_access, target, captured, prepared)
                self.assert_connection_current(prepared)
                self._require_core_reply_target(target, captured)
                if isinstance(target, GroupTarget):
                    require_group_courtesy(event)
                return Outcome.success(True)
            except TaskError as error:
                return Outcome.failed(error.code, str(error))
            except Exception as error:
                logger.error("[CompanionV2] 核心回复发前复核失败 target=%s error_type=%s",
                             target.target_id, type(error).__name__)
                return Outcome.failed("host_core_reply_authorize_failed", "core reply authorization failed")

    async def _calendar_context(self, event, target):
        self.application.require_running()
        captured = require(await self.bridge.capture(event))
        if (captured.route.scope.kind is not ScopeKind.PRIVATE
                or self.bridge.target_for_scope(captured.route.scope) != target):
            raise TaskError("host_target_mismatch", "calendar commands require their configured private target")
        context = self.authority.select(target, captured.route.scope, captured.role)
        if self.application.private_access_gate.denied(context, at=self.now()):
            raise TaskError("private_access_dialogue_denied", "this private user has no dialogue permission")
        return captured, context

    async def _emit_schedule_state_changed(self, context, *, action, extra=None):
        emitter = getattr(self.application, "emit_extension_event", None)
        if not callable(emitter):
            return
        has_subs = getattr(self.application, "has_extension_subscribers", None)
        if callable(has_subs) and not has_subs("role.state_changed"):
            return
        from companion_v2.role_work.state.snapshot_projection import build_schedule_changed_payload

        payload = await asyncio.to_thread(
            build_schedule_changed_payload,
            self.application,
            self.runtime,
            context,
            now=self.now(),
            action=action,
            source="multi_session",
            extra=extra,
        )
        emitter("role.state_changed", payload)

    def notify_active_reply_wakeup(self, context, *, now=None, explicit_awake: bool = False):
        """Notify the canonical physiological state coordinator when an active reply is delivered."""
        if context is None:
            return None
        life_runtime = getattr(self, "life_runtime", None)
        if life_runtime is None:
            life_runtime = getattr(getattr(self, "application", None), "life_runtime", None)
        notifier = getattr(life_runtime, "notify_active_reply_wakeup", None)
        if not callable(notifier):
            return None
        at = now if now is not None else self.now()
        try:
            result = notifier(context, at, explicit_awake=explicit_awake)
            if asyncio.iscoroutine(result) or hasattr(result, "__await__"):
                try:
                    loop = asyncio.get_running_loop()
                    loop.create_task(result, name="companion-v2:active-reply-wakeup")
                except RuntimeError:
                    if hasattr(result, "close"):
                        result.close()
                return None
            return result
        except TypeError:
            try:
                return notifier(context, at)
            except Exception as error:
                logger.debug("[CompanionV2] 生理状态唤醒回调跳过 error_type=%s", type(error).__name__)
                return None
        except Exception as error:
            logger.debug("[CompanionV2] 生理状态唤醒回调跳过 error_type=%s", type(error).__name__)
            return None

    async def plan_calendar(self, event, target, *, mode, refresh=False):
        async with self._intake[target.target_id]:
            captured, context = await self._calendar_context(event, target)
            binding = self.application.state_maintenance.bindings.get(context.key)
            needs_bind = (
                binding is None
                or not binding[0].same_window(context)
                or binding[0].actor.policy_revision != context.actor.policy_revision
                or binding[1] != captured.instruction
            )
            if needs_bind:
                self.application.life_runtime.bind(context, captured.instruction, guard=self.bridge.verify_role)
                self.application.state_maintenance.bind(context, captured.instruction, guard=self.bridge.verify_role)
                self.application.contact_schedule.bind_context(context)
                if self.application.presence is not None:
                    self.application.presence.bind(context)
            instruction = captured.instruction
            result = await self.application.calendar_planning.run(
                context, instruction, mode=mode,
                slot="manual:" + mode + ":" + captured.event_id, manual=True, refresh=refresh,
            )
            await self._emit_schedule_state_changed(context, action="calendar.plan")
            return result

    async def accept_calendar_commitment(self, event, target, *, identifier, expected_revision):
        async with self._intake[target.target_id]:
            captured, context = await self._calendar_context(event, target)
            result = await asyncio.to_thread(self.application.calendar.accept_private_commitment, context,
                identifier=identifier, expected_revision=expected_revision, event_id=captured.event_id)
            self.application.notify()
            await self._emit_schedule_state_changed(
                context,
                action="calendar.commit",
                extra={"commitment_id": str(identifier or "")},
            )
            return result

    async def pending_calendar_commitments(self, event, target):
        async with self._intake[target.target_id]:
            _, context = await self._calendar_context(event, target)
            return await asyncio.to_thread(self.application.calendar.pending_commitments, context)

    def _record_platform_names(self, event, context):
        """Record platform display names from the already authenticated native
        event. Optional derivation: any failure only costs a name, never intake."""
        try:
            nickname, card = event_person_names(event)
            group = context.scope.kind is ScopeKind.GROUP
            if group and getattr(self, "group_roster", None) is not None:
                # O(1) live in-memory patch when group roster cache is warm (zero API calls).
                self.group_roster.patch_from_inbound_message(
                    platform_id=context.scope.platform,
                    bot_self_id=context.scope.account_id,
                    group_id=context.scope.native_scope_id,
                    user_id=context.actor.principal.native_account_id,
                    card=card,
                    nickname=nickname,
                )
            if not nickname and not card:
                return
            if not group and context.scope.native_scope_id != context.actor.principal.native_account_id:
                return
            self.application.messages.acquaintance.record_platform_names(
                context, group_id=context.scope.native_scope_id if group else None,
                nickname=nickname, card=card)
            if group:
                # Keep platform names in the same group relationship projection
                # as the acquaintance card; both remain display clues, never
                # identity proof.
                self.application.messages.group_network.record_names(
                    context, nickname=nickname, card=card, at=self.now())
        except Exception:
            pass

    def _record_group_standing(self, event, context, connection=None):
        """Remember the sender's platform standing for later group prompts.

        OneBot already reports whether the speaker is the group owner or an
        administrator. Without it the prompt only sees a display name, so a
        mention of "群主" reads like an unrelated third person. Optional
        derivation: any failure costs only the label, never intake.
        """
        if context.scope.kind is not ScopeKind.GROUP:
            return
        try:
            standing = group_sender_standing(event)
            if standing is None or standing["group_id"] not in ("", context.scope.native_scope_id):
                return
            from companion_v2.conversation.group_roles import GroupRoleStore
            store = GroupRoleStore(self.runtime)
            if connection is not None:
                store.remember(connection, context, account_id=standing["account_id"],
                               role=standing["role"], at=self.now())
                return
            with self.runtime.transaction() as own:
                store.remember(own, context, account_id=standing["account_id"],
                               role=standing["role"], at=self.now())
        except Exception:
            pass

    def authorize(self, context):
        self.application.require_running()
        target = self.bridge.target_for_scope(context.scope)
        require(self.application.tasks.check_context_access(context, action="conversation.reply", observed_at=self.now()))
        return (self.authority.group_delivery.access(target) if context.scope.kind is ScopeKind.GROUP
                else self.authority.delivery_access(target))

    def authorize_group(self, envelope):
        self.authorize(envelope.context)
        target = self.bridge.target_for_scope(envelope.context.scope)
        return self.authority.group_delivery.authorize_envelope(target, envelope)

    def _linked_private_context(self, member):
        target = self.settings.private_target(member["platform"], member["account_id"], member["native_account_id"])
        if target is None or target.bot_id != member["bot_id"]:
            raise TaskError("account_link_transport_unavailable", "associated account is no longer configured")
        context = self.authority.context(target.target_id, member["role_id"])
        from companion_v2.relationships.account_links import member_for
        if member_for(context) != member:
            raise TaskError("account_link_route_changed", "current identity no longer matches the associated account")
        return context

    def _linked_member_umo(self, member):
        """Resolve the host-confirmed conversation UMO for one linked private member."""
        if not isinstance(member, Mapping):
            return None
        explicit_sid = member.get("session_id")
        if isinstance(explicit_sid, str) and ":FriendMessage:" in explicit_sid.strip():
            return explicit_sid.strip()
        platform = str(member.get("platform") or "").strip()
        account_id = str(member.get("account_id") or "").strip()
        native_account_id = str(member.get("native_account_id") or "").strip()
        bot_id = str(member.get("bot_id") or "").strip()
        if not platform or not account_id or not native_account_id:
            return None
        target = self.settings.private_target(platform, account_id, native_account_id)
        if target is not None and (not bot_id or target.bot_id == bot_id):
            active = self.authority.read("host.multi.active:" + target.target_id)
            if isinstance(active, dict):
                try:
                    scope = ScopeRef.restore(active)
                except Exception:
                    scope = None
                if (
                    scope is not None
                    and scope.kind is ScopeKind.PRIVATE
                    and scope.platform == platform
                    and scope.account_id == account_id
                    and scope.native_scope_id == native_account_id
                    and scope.session_id
                ):
                    return f"{scope.platform}:FriendMessage:{scope.session_id}"
            role_id = str(member.get("role_id") or "").strip()
            if role_id:
                try:
                    context = self.authority.context(target.target_id, role_id)
                    if context.scope.kind is ScopeKind.PRIVATE and context.scope.session_id:
                        return f"{context.scope.platform}:FriendMessage:{context.scope.session_id}"
                except Exception:
                    pass
        account = self.bridge.accounts.get((platform, account_id))
        if account is not None:
            try:
                session_id = self.bridge.private_session_id(account, native_account_id)
                if session_id:
                    return f"{platform}:FriendMessage:{session_id}"
            except Exception:
                return None
        return f"{platform}:FriendMessage:{native_account_id}"

    def _linked_active_binding(self, member):
        """Return the host-verified active session, live account instance, and current role."""
        target = self.settings.private_target(member["platform"], member["account_id"], member["native_account_id"])
        if target is None or target.bot_id != member["bot_id"] or target.account_id != member["account_id"]:
            return None
        active = self.authority.read("host.multi.active:" + target.target_id)
        if not isinstance(active, dict):
            return None
        try:
            scope = ScopeRef.restore(active)
        except Exception:
            return None
        if (
            scope.kind is not ScopeKind.PRIVATE
            or scope.installation_id != self.runtime.installation_id
            or scope.platform != member["platform"]
            or scope.account_id != member["account_id"]
            or scope.bot_id != member["bot_id"]
            or scope.native_scope_id != member["native_account_id"]
            or not scope.session_id
            or not scope.conversation_id
        ):
            return None
        confirmed_sid = f"{scope.platform}:FriendMessage:{scope.session_id}"
        try:
            account = self.bridge.account(scope)
            self.bridge.platform(scope)
            conn_lease = self.bridge.connections.acquire(account)
        except TaskError:
            return {"ok": False, "reason": "account_instance_unavailable", "session_id": confirmed_sid}
        except Exception:
            return {"ok": False, "reason": "account_instance_unavailable", "session_id": confirmed_sid}

        resolution = self.authority.personas.resolve(scope, observed_at=self.now())
        if resolution.failure is not None:
            return None
        binding = resolution.unwrap().binding
        role_id = self.settings.canonical_role_id(binding.role.subject_id)
        try:
            context = self.authority.context(target.target_id, role_id)
        except Exception:
            return None
        if (
            context.scope != scope
            or context.role_binding.role != binding.role
            or context.role_binding.revision != binding.revision
        ):
            return {"ok": False, "reason": "persona_switched", "session_id": confirmed_sid}

        gate = getattr(self.application, "private_access_gate", None)
        if gate is not None and callable(getattr(gate, "denied", None)):
            try:
                if gate.denied(context, at=self.now()):
                    return {"ok": False, "reason": "access_denied", "session_id": confirmed_sid}
            except Exception:
                return {"ok": False, "reason": "access_denied", "session_id": confirmed_sid}

        try:
            mem_identity = self._linked_memory_identity(context)
        except Exception:
            return {"ok": False, "reason": "account_instance_unavailable", "session_id": confirmed_sid}
        owner_bot_id = str(mem_identity.get("owner_bot_id") or "").strip() if isinstance(mem_identity, Mapping) else ""
        if not owner_bot_id or owner_bot_id == "self":
            return {"ok": False, "reason": "account_instance_unavailable", "session_id": confirmed_sid}

        return {
            "ok": True,
            "session_id": confirmed_sid,
            "platform": scope.platform,
            "account_id": scope.account_id,
            "bot_id": scope.bot_id,
            "owner_bot_id": owner_bot_id,
            "platform_name": str(mem_identity.get("platform_name") or ""),
            "native_account_id": scope.native_scope_id,
            "role_id": role_id,
            "role_binding_revision": binding.revision,
            "scope_key": scope.key,
            "conversation_id": scope.conversation_id,
            "target_id": target.target_id,
            "connection_generation": conn_lease.generation,
        }

    def _private_memory_window_persona(self, member, context):
        """Disambiguate a single private read without establishing shared consent."""
        from companion_v2.relationships.account_link_context import has_legacy_takeover

        lookup = self.bridge.persona_window_snapshot_lookup
        if not callable(lookup) or has_legacy_takeover(self.settings, member):
            return None
        mapped = {row.persona_id for row in self.settings.personas
                  if row.bot_id == member["bot_id"] and row.role_id == member["role_id"]}
        if len(mapped) < 2:
            return None
        umo = f"{context.scope.platform}:FriendMessage:{context.scope.session_id}"
        snapshot = lookup(umo, member["account_id"])
        if (not isinstance(snapshot, Mapping) or snapshot.get("selection_source") not in ("verified", "verified_override")
                or snapshot.get("unified_msg_origin") != umo
                or snapshot.get("bot_id") != member["bot_id"] or snapshot.get("role_id") != member["role_id"]):
            return None
        selected = snapshot.get("persona_id")
        return selected if selected in mapped and selected != "[%None]" else None

    def _linked_memory_identity(self, context):
        # Resolve the live adapter, including its account-qualified session check,
        # and derive canonical owner_bot_id via the shared AstrBot identity SSOT.
        platform = self.bridge.platform(context.scope)
        platform_name = _probe_platform_adapter_name(platform) or str(getattr(platform.meta(), "name", "") or "").strip()
        if platform_name.casefold() == "wechat_native":
            from companion_v2.capabilities.memory_identity import is_v2_derived_bot_id

            scope_bot_id = str(getattr(context.scope, "bot_id", "") or "").strip()
            known_derived = (scope_bot_id,) if (scope_bot_id and is_v2_derived_bot_id(scope_bot_id)) else ()
            owner = _clean_concrete_runtime_self_id(
                _probe_platform_runtime_self_id(platform, scope_kind="private"),
                known_derived=known_derived,
            )
            if not owner:
                raise TaskError("account_link_memory_scope_unavailable", "native WeChat login identity is unavailable")
            return {"owner_bot_id": owner, "platform_name": "wechat_native"}
        canonical = resolve_astrbot_memory_identity(
            context,
            fallback_scope="private",
            platform_inst=platform,
            bridge=self.bridge,
            runtime=getattr(self, "runtime", None),
        )
        owner = canonical.owner_bot_id or str(getattr(context.scope, "account_id", "") or "").strip()
        return {"owner_bot_id": owner, "platform_name": platform_name or canonical.platform}

    def _linked_private_available(self, context):
        self.authorize(context)
        self.bridge.target_for_scope(context.scope)
        self.bridge.client(context.scope)
        return True

    def _proactive_qq_voice_normalize_enabled_sync(self, task_context) -> bool:
        try:
            app = getattr(self, "application", None)
            if app is not None:
                snapshot = app.reply_settings.snapshot(task_context.actor, task_context, self.now())
                return bool(snapshot.values.get(GROUP + ".voice_qq_voice_normalize", False))
        except Exception:
            pass
        policy = getattr(getattr(self.settings, "common", None), "voice_reply_policy", None)
        return bool(getattr(policy, "qq_voice_normalize", False))

    async def _proactive_qq_voice_normalize_enabled(self, task_context) -> bool:
        return await asyncio.to_thread(self._proactive_qq_voice_normalize_enabled_sync, task_context)

    async def send(self, envelope):
        self.application.outbound.private_account_router.authorize_media(envelope)
        # 正式版：不再有"预览/草稿"这一档，也不再需要投递授权——一律真发。
        group = envelope.context.scope.kind is ScopeKind.GROUP
        platform_name = self.bridge.platform_name(envelope.context.scope)
        if platform_name == "aiocqhttp":
            sender_type = OneBotGroupSender if group else OneBotPrivateSender
        else:
            sender_type = AstrBotPlatformSender
        sender = sender_type(self.bridge, binding=self.sender_binding, version=self.types.version,
            reverse_api_type=self.types.reverse_api,
            authorize=lambda: self.authorize_group(envelope) if group else self.authorize(envelope.context), now=self.now,
            voice=self._proactive_voice, voice_delivery=self.voice_delivery,
            reaction_image_format=lambda: self.application.semantics.store.settings()["reactions_image_format"]
                if self.application.semantics is not None else "image")
        return await sender.send(envelope)

    def _resolve_active_chat_origin(self, *, user_id: str = "", role_id: str = "") -> str:
        req_user = str(user_id or "").strip()
        req_role = str(role_id or "").strip()
        candidates = []
        app = getattr(self, "application", None)
        if app is not None:
            bindings = getattr(getattr(app, "state_maintenance", None), "bindings", None) or {}
            if isinstance(bindings, dict):
                for entry in bindings.values():
                    cand = entry[0] if isinstance(entry, tuple) and entry else None
                    if cand is not None and getattr(getattr(cand, "scope", None), "kind", None) is ScopeKind.PRIVATE:
                        candidates.append(cand)
            routines = getattr(getattr(app, "life_runtime", None), "routines", None) or {}
            if isinstance(routines, dict):
                for routine in routines.values():
                    cand = getattr(routine, "context", None)
                    if cand is not None and getattr(getattr(cand, "scope", None), "kind", None) is ScopeKind.PRIVATE:
                        candidates.append(cand)
        matched = None
        for cand in candidates:
            scope = getattr(cand, "scope", None)
            cand_user = str(getattr(scope, "native_scope_id", "") or "").strip()
            cand_role = str(getattr(getattr(getattr(cand, "role_binding", None), "role", None), "subject_id", "") or "").strip()
            if req_user and cand_user != req_user:
                continue
            if req_role and cand_role and cand_role != req_role:
                continue
            matched = cand
            break
        if matched is not None:
            scope = getattr(matched, "scope", None)
            platform = str(getattr(scope, "platform", "") or "").strip()
            session_id = str(getattr(scope, "session_id", "") or getattr(scope, "native_scope_id", "") or "").strip()
            bridge = getattr(self, "bridge", None)
            if bridge is not None and callable(getattr(bridge, "_umo", None)) and platform and session_id:
                try:
                    origin = str(bridge._umo(platform, session_id) or "")
                    if origin:
                        return origin
                except Exception:
                    pass
            if platform and session_id:
                return f"{platform}:FriendMessage:{session_id}"
        return ""

    async def _handle_active_chat_media_moment(self, payload, *, native_context=None) -> dict:
        """Dispatch an active-chat extension media moment via the host outbound path."""
        if not isinstance(payload, dict):
            return {"delivered": False, "reason": "invalid_payload"}
        host = native_context if native_context is not None else getattr(getattr(self, "bridge", None), "context", None)
        send_fn = getattr(host, "send_message", None) if host is not None else None
        if not callable(send_fn):
            return {"delivered": False, "reason": "send_unavailable"}
        origin = str(payload.get("origin") or "").strip() or self._resolve_active_chat_origin(
            user_id=str(payload.get("user_id") or ""),
            role_id=str(payload.get("role_id") or ""),
        )
        if not origin:
            return {"delivered": False, "reason": "target_origin_unavailable"}

        import base64
        from pathlib import Path
        from astrbot.api.message_components import Image, Plain
        from astrbot.core.message.message_event_result import MessageChain

        chain = []
        image_added = False
        img_path_raw = str(payload.get("image_path") or "").strip()
        if img_path_raw:
            try:
                p = Path(img_path_raw)
                if p.is_file():
                    chain.append(Image.fromFileSystem(str(p)))
                    image_added = True
            except Exception:
                pass
        if not image_added and isinstance(payload.get("image_base64"), str) and payload["image_base64"].strip():
            try:
                b64 = payload["image_base64"].strip()
                if "," in b64 and b64.lower().startswith("data:"):
                    b64 = b64.split(",", 1)[1]
                base64.b64decode(b64, validate=True)
                chain.append(Image.fromBase64(b64))
                image_added = True
            except Exception:
                pass
        if not image_added and isinstance(payload.get("image_id"), str) and payload["image_id"].startswith("external-image:"):
            try:
                from companion_v2.conversation.media.external_generated_album import image as read_ext_image
                loaded = read_ext_image(self.runtime, payload["image_id"])
                if isinstance(loaded, tuple) and len(loaded) >= 2 and isinstance(loaded[1], (bytes, bytearray)):
                    b64 = base64.b64encode(bytes(loaded[1])).decode("ascii")
                    chain.append(Image.fromBase64(b64))
                    image_added = True
            except Exception:
                pass
        caption = str(payload.get("caption") or "").strip()
        if caption:
            chain.append(Plain(caption))
        if not chain:
            return {"delivered": False, "reason": "empty_media_moment"}
        try:
            res = send_fn(origin, MessageChain(chain=chain))
            if asyncio.iscoroutine(res) or hasattr(res, "__await__"):
                res = await res
            if res is False:
                return {"delivered": False, "reason": "send_rejected"}
            return {"delivered": True, "origin": origin, "signal_id": str(payload.get("signal_id") or "")}
        except Exception as error:
            logger.debug("[CompanionV2] 主动扩展媒体瞬间下发失败 error_type=%s", type(error).__name__)
            return {"delivered": False, "reason": "send_failed"}

    def _bind_extension_media_moment_subscriber(self, native_context) -> None:
        from .extension_bus import extension_bus_for
        bus = extension_bus_for(native_context)
        if bus is None:
            return
        async def _on_active_chat_media_moment(payload):
            return await self._handle_active_chat_media_moment(payload, native_context=native_context)
        try:
            token = bus.subscribe_event(
                "extension.media_moment.active_chat",
                _on_active_chat_media_moment,
                subscriber_id="companion_host.active_chat_media_moment",
                is_active=lambda: not getattr(self.application, "closed", False),
            )
            self._extension_bus_tokens.append((bus, token))
        except Exception:
            pass

    def _resolve_homeostasis_owner_key(self, payload) -> str:
        """Resolve canonical role owner digest for a CEP activity payload (multi-bot safe)."""
        if not isinstance(payload, Mapping):
            return ""
        from companion_v2.execution.models import digest
        from companion_v2.foundation.refs import RoleOwnerRef
        from companion_v2.role_work.state.ownership import role_owner

        win_id = str(payload.get("window_id") or "").strip()
        role_id = str(payload.get("role_id") or "").strip()
        meta = payload.get("metadata") if isinstance(payload.get("metadata"), Mapping) else {}
        bot_id = str(meta.get("bot_id") or "").strip()

        def _snapshot_values(mapping) -> tuple:
            if not isinstance(mapping, Mapping):
                return ()
            for _ in range(3):
                try:
                    return tuple(mapping.values())
                except RuntimeError:
                    continue
            return ()

        # 1) Exact window match (unambiguous across multi-bot installations, verified against explicit bot_id).
        state_maint = getattr(self.application, "state_maintenance", None)
        bindings = getattr(state_maint, "bindings", None)
        if isinstance(bindings, Mapping) and win_id:
            direct = bindings.get(win_id)
            if direct:
                ctx = direct[0]
                if bot_id and ctx.scope.bot_id != bot_id:
                    return ""
                return digest(role_owner(ctx))

        life_rt = getattr(self.application, "life_runtime", None)
        routines = getattr(life_rt, "routines", None)
        if isinstance(routines, Mapping) and win_id:
            direct_routine = routines.get(win_id)
            if direct_routine is not None and getattr(direct_routine, "context", None) is not None:
                ctx = direct_routine.context
                if bot_id and ctx.scope.bot_id != bot_id:
                    return ""
                return digest(role_owner(ctx))

        # Inspect configured installation topology before any role-only fallback so cold-start
        # partial in-memory bindings or unknown window_ids can never cross-attribute across bots.
        settings = getattr(self, "settings", None)
        canonical_fn = getattr(settings, "canonical_role_id", None)
        norm_role = (
            str(canonical_fn(role_id) or "").strip()
            if role_id and callable(canonical_fn)
            else role_id
        )
        all_bot_ids: set[str] = set()
        persona_role_bots: set[str] = set()
        for t in tuple(getattr(settings, "all_targets", ()) or ()):
            bid = str(getattr(t, "bot_id", "") or "").strip()
            if bid:
                all_bot_ids.add(bid)
        for ab in tuple(getattr(settings, "account_bindings", ()) or ()):
            bid = str(getattr(ab, "bot_id", "") or "").strip()
            if bid:
                all_bot_ids.add(bid)
        for p in tuple(getattr(settings, "personas", ()) or ()):
            bid = str(getattr(p, "bot_id", "") or "").strip()
            if bid:
                all_bot_ids.add(bid)
            if role_id and bid:
                p_role = str(getattr(p, "role_id", "") or "").strip()
                p_norm = (
                    str(canonical_fn(p_role) or "").strip()
                    if p_role and callable(canonical_fn)
                    else p_role
                )
                if p_role == role_id or (norm_role and p_norm == norm_role):
                    persona_role_bots.add(bid)
        for entry in _snapshot_values(bindings):
            if entry:
                bid = str(getattr(getattr(entry[0], "scope", None), "bot_id", "") or "").strip()
                if bid:
                    all_bot_ids.add(bid)
        for routine in _snapshot_values(routines):
            ctx = getattr(routine, "context", None)
            if ctx is not None:
                bid = str(getattr(getattr(ctx, "scope", None), "bot_id", "") or "").strip()
                if bid:
                    all_bot_ids.add(bid)

        # If an explicit window_id missed Step 1 and no bot_id was provided, refuse to guess
        # across bots unless configuration proves a single bot owns the installation (or role).
        if win_id and not bot_id:
            if len(all_bot_ids) > 1 and len(persona_role_bots) != 1:
                return ""

        # 2) Role-scoped match: refuse whenever multiple bots could own this role without bot_id.
        if role_id:
            if not bot_id:
                if len(persona_role_bots) > 1:
                    return ""
                if not persona_role_bots and len(all_bot_ids) > 1:
                    return ""
                if len(persona_role_bots) == 1:
                    bot_id = next(iter(persona_role_bots))

            candidates: set[str] = set()
            for entry in _snapshot_values(bindings):
                if not entry:
                    continue
                ctx = entry[0]
                ctx_role = ctx.role_binding.role.subject_id
                ctx_norm = (
                    str(canonical_fn(ctx_role) or "").strip()
                    if callable(canonical_fn)
                    else ctx_role
                )
                role_match = ctx_role == role_id or (norm_role and ctx_norm == norm_role)
                if role_match and (not bot_id or ctx.scope.bot_id == bot_id):
                    candidates.add(digest(role_owner(ctx)))
            for routine in _snapshot_values(routines):
                ctx = getattr(routine, "context", None)
                if ctx is None:
                    continue
                ctx_role = ctx.role_binding.role.subject_id
                ctx_norm = (
                    str(canonical_fn(ctx_role) or "").strip()
                    if callable(canonical_fn)
                    else ctx_role
                )
                role_match = ctx_role == role_id or (norm_role and ctx_norm == norm_role)
                if role_match and (not bot_id or ctx.scope.bot_id == bot_id):
                    candidates.add(digest(role_owner(ctx)))
            if len(candidates) == 1:
                return next(iter(candidates))
            if len(candidates) > 1:
                return ""

            # 3) Fall back to canonical RoleOwnerRef only when bot_id is explicit or unique.
            if not bot_id and len(all_bot_ids) == 1:
                bot_id = next(iter(all_bot_ids))
            if bot_id:
                return digest(RoleOwnerRef(self.runtime.installation_id, bot_id, norm_role or role_id))
        return ""

    def _bind_homeostasis_activity_subscriber(self, native_context) -> None:
        from companion_v2.role_work.life.homeostasis import (
            bump_homeostasis_epoch,
            record_cep_homeostasis_event,
        )
        from .extension_bus import extension_bus_for

        bus = extension_bus_for(native_context)
        if bus is None:
            return

        try:
            async def _async_hook(payload):
                # Resolve owner_key on the event-loop thread before offloading SQLite I/O.
                if not isinstance(payload, Mapping):
                    return False
                owner_key = self._resolve_homeostasis_owner_key(payload)
                if not owner_key:
                    return False
                phase = str(payload.get("phase") or "").strip().lower()
                if phase == "start":
                    bump_homeostasis_epoch(self.runtime)
                    return True
                return await asyncio.to_thread(
                    record_cep_homeostasis_event, self.runtime, str(owner_key), payload
                )

            token = bus.activity_events.subscribe(
                _async_hook,
                extension_id="companion_host.homeostasis",
                phases=("start", "end"),
                subscriber_id="companion_host.homeostasis_activity",
            )
            self._activity_bus_tokens.append((bus.activity_events, token))
        except Exception:
            pass

    def _bind_background_research_wakeup_subscriber(self, native_context) -> None:
        from .core_reply_background_research import (
            BACKGROUND_RESEARCH_EVENT_TOPIC,
            register_background_research_wakeup_handler,
        )
        from .extension_bus import extension_bus_for

        try:
            self._bg_research_wakeup_token = register_background_research_wakeup_handler(
                self.application,
                self._handle_background_research_wakeup,
                subscriber_id="multi_session.background_research_wakeup",
            )
        except Exception as error:
            logger.debug(
                "[CompanionV2] 注册后台协查唤醒订阅跳过 error_type=%s",
                type(error).__name__,
            )
        bus = extension_bus_for(native_context)
        if bus is not None:
            async def _on_cep_research_completed(payload):
                if isinstance(payload, Mapping):
                    logger.debug(
                        "[CompanionV2] 收到后台协查 CEP 完成通知 task_id=%s status=%s",
                        str(payload.get("task_id") or ""),
                        str(payload.get("status") or ""),
                    )
                if not getattr(self.application, "closed", False):
                    self.application.notify()
                return {"acknowledged": True}

            try:
                token = bus.subscribe_event(
                    BACKGROUND_RESEARCH_EVENT_TOPIC,
                    _on_cep_research_completed,
                    subscriber_id="companion_host.background_research_completed",
                    is_active=lambda: not getattr(self.application, "closed", False),
                )
                self._extension_bus_tokens.append((bus, token))
            except Exception:
                pass

    async def _handle_background_research_wakeup(self, completion) -> dict:
        """Production wakeup handler for completed read-only background research tasks.

        Preserves the sole voice outlet invariant: the subagent never messages the
        user directly. When the session is busy, completions stay queued in the
        wakeup bus for Zone C injection; when idle, a custom host dispatcher or
        persona-voiced follow-up can deliver cleanly and drain the bus on success.
        """
        if completion is None or getattr(completion, "cancelled", False):
            return {"handled": False, "reason": "cancelled"}
        if getattr(self.application, "closed", False):
            return {"handled": False, "reason": "closed"}
        envelope = str(getattr(completion, "wakeup_envelope", "") or "").strip()
        if not envelope:
            return {"handled": False, "reason": "empty_envelope"}
        scope = getattr(completion, "scope", None)
        if scope is None:
            return {"handled": False, "reason": "missing_scope"}

        self.application.notify()

        # If a foreground turn is currently running in this scope, keep the
        # completion in the wakeup bus so Zone C drains it cleanly without colliding.
        steering = getattr(self, "reply_steering", None)
        if steering is not None and (
            steering.has_active_turn(scope.window_key)
            or (scope.unified_msg_origin and steering.has_active_turn(scope.unified_msg_origin))
        ):
            return {"handled": True, "mode": "deferred_to_active_turn", "task_id": completion.task_id}

        # Allow explicit host/application callback injection first.
        dispatcher = (
            getattr(self, "_background_research_wakeup_dispatcher", None)
            or getattr(self.application, "on_background_research_wakeup", None)
        )
        if callable(dispatcher):
            res = dispatcher(completion)
            if asyncio.iscoroutine(res) or hasattr(res, "__await__"):
                res = await res
            if res is True or (isinstance(res, Mapping) and res.get("delivered") is True):
                from .core_reply_background_research import background_research_manager_for
                manager = background_research_manager_for(self.application, create=False)
                if manager is not None:
                    manager.drain_wakeups(scope)
                return {"handled": True, "mode": "dispatched", "task_id": completion.task_id}
            return {"handled": True, "mode": "queued_for_zone_c", "task_id": completion.task_id}

        # Live AstrBot callback when idle: compose a persona-voiced follow-up via
        # the host model and send through native_context.send_message, then drain.
        host_ctx = getattr(getattr(self, "bridge", None), "context", None) or getattr(
            self.application, "host_context", None
        )
        origin = str(getattr(scope, "unified_msg_origin", "") or "").strip()
        llm_generate = getattr(host_ctx, "llm_generate", None) if host_ctx is not None else None
        send_message = getattr(host_ctx, "send_message", None) if host_ctx is not None else None
        if not (origin and callable(llm_generate) and callable(send_message)):
            return {"handled": True, "mode": "queued_for_zone_c", "task_id": completion.task_id}

        # Defense in depth: never push unsolicited background research wakeups
        # into unconfigured or ephemeral non-whitelisted groups.
        scope_kind = str(
            getattr(scope, "scope_kind", "")
            or getattr(getattr(scope, "kind", None), "value", "")
            or ""
        ).strip().lower()
        if scope_kind == "group" or ":GroupMessage:" in origin:
            group_platform = str(getattr(scope, "platform", "") or "").strip()
            group_account = str(getattr(scope, "account_id", "") or "").strip()
            group_id = str(getattr(scope, "native_scope_id", "") or "").strip()
            if not (group_platform and group_id) and ":GroupMessage:" in origin:
                from .session_topology import session_route
                parsed_route = session_route(origin)
                if parsed_route is not None and parsed_route[1] == "group":
                    group_platform = group_platform or parsed_route[0]
                    group_id = group_id or parsed_route[2]
                else:
                    parts = origin.split(":GroupMessage:", 1)
                    group_platform = group_platform or parts[0].strip()
                    raw_gid = parts[1].strip()
                    gid_parts = raw_gid.split("_")
                    if len(gid_parts) == 2 and gid_parts[0].isdigit() and gid_parts[1].isdigit():
                        raw_gid = gid_parts[1]
                    group_id = group_id or raw_gid
            settings_obj = getattr(self, "settings", None)
            configured_target = None
            if settings_obj is not None and group_platform and group_id:
                if group_account and callable(getattr(settings_obj, "group_target", None)):
                    configured_target = settings_obj.group_target(group_platform, group_account, group_id)
                if configured_target is None:
                    configured_target = next(
                        (
                            t
                            for t in (getattr(settings_obj, "group_targets", ()) or ())
                            if t.platform_id == group_platform
                            and t.group_id in (group_id, "*")
                            and (not group_account or t.account_id == group_account)
                        ),
                        None,
                    )
            if configured_target is None or getattr(configured_target, "ephemeral", False):
                from .core_reply_background_research import background_research_manager_for
                manager = background_research_manager_for(self.application, create=False)
                if manager is not None:
                    manager.drain_wakeups(scope)
                return {"handled": True, "mode": "suppressed_unconfigured_group", "task_id": completion.task_id}

        # Re-verify current binding and avoid disturbing an actively sleeping role.
        binding = getattr(getattr(self.application, "state_maintenance", None), "bindings", {}).get(scope.window_key)
        instruction = ""
        bound_ctx = None
        if isinstance(binding, tuple) and len(binding) >= 2:
            bound_ctx, instruction = binding[0], str(binding[1] or "")
        if bound_ctx is not None and getattr(getattr(bound_ctx, "scope", None), "kind", None) is ScopeKind.PRIVATE:
            try:
                from companion_v2.role_work.life import rest_gate
                settings = rest_gate.read_settings(self.runtime, bound_ctx)
                if rest_gate.sleep_context(self.runtime, bound_ctx, now=self.now(), settings=settings).get("resting"):
                    return {"handled": True, "mode": "deferred_while_sleeping", "task_id": completion.task_id}
            except Exception:
                pass

        try:
            provider_getter = getattr(host_ctx, "get_using_provider", None)
            provider = provider_getter(origin) if callable(provider_getter) else None
            provider_id = ""
            if provider is not None:
                meta = provider.meta() if callable(getattr(provider, "meta", None)) else None
                provider_id = str(getattr(meta, "id", "") or getattr(provider, "id", "") or "").strip()
            if not provider_id:
                return {"handled": True, "mode": "queued_for_zone_c", "task_id": completion.task_id}
            system_prompt = (
                f"{instruction}\n\n"
                "你刚刚交给后台查证的事情已经有了结果。请完全用你平时和对方说话的口吻，自然简短地把查到的重点告诉对方，"
                "不要暴露系统标签、JSON 或任务编号。"
            ).strip()
            llm_resp = await llm_generate(
                chat_provider_id=provider_id,
                prompt=envelope,
                system_prompt=system_prompt,
            )
            reply_text = str(getattr(llm_resp, "completion_text", "") or "").strip()
            if not reply_text:
                return {"handled": True, "mode": "queued_for_zone_c", "task_id": completion.task_id}
            from astrbot.api.message_components import Plain
            from astrbot.core.message.message_event_result import MessageChain
            sent = send_message(origin, MessageChain(chain=[Plain(reply_text)]))
            if asyncio.iscoroutine(sent) or hasattr(sent, "__await__"):
                sent = await sent
            if sent is False:
                return {"handled": False, "mode": "send_rejected", "task_id": completion.task_id}
            from .core_reply_background_research import background_research_manager_for
            manager = background_research_manager_for(self.application, create=False)
            if manager is not None:
                manager.drain_wakeups(scope)
            return {"handled": True, "mode": "delivered", "task_id": completion.task_id}
        except Exception as error:
            logger.debug(
                "[CompanionV2] 后台协查主动回呼降级为下轮注入 task_id=%s error_type=%s",
                completion.task_id,
                type(error).__name__,
            )
            return {"handled": True, "mode": "queued_for_zone_c", "task_id": completion.task_id}

    async def close(self, *, grace_seconds=0.5):
        if getattr(self, "_bg_research_wakeup_token", None):
            try:
                from .core_reply_background_research import unregister_background_research_wakeup_handler
                unregister_background_research_wakeup_handler(self.application, self._bg_research_wakeup_token)
            except Exception:
                pass
            self._bg_research_wakeup_token = None
        try:
            from .core_reply_background_research import close_core_background_research
            await close_core_background_research(self.application)
        except Exception:
            pass
        for bus, token in tuple(getattr(self, "_extension_bus_tokens", ()) or ()):
            try:
                bus.unsubscribe_event(token)
            except Exception:
                pass
        if hasattr(self, "_extension_bus_tokens"):
            self._extension_bus_tokens.clear()
        for act_bus, token in tuple(getattr(self, "_activity_bus_tokens", ()) or ()):
            try:
                act_bus.unsubscribe(token)
            except Exception:
                pass
        if hasattr(self, "_activity_bus_tokens"):
            self._activity_bus_tokens.clear()
        await self.account_recovery.close()
        rhythm_runtime = getattr(self, "group_rhythm", None)
        if rhythm_runtime is not None:
            await rhythm_runtime.close()
        repeat_runtime = getattr(self, "group_repeat_runtime", None)
        if repeat_runtime is not None:
            await repeat_runtime.close()
        steering_runtime = getattr(self, "reply_steering", None)
        if steering_runtime is not None:
            steering_runtime.close()
        await self.core_reply_maintenance.close()
        from .core_reply_tools import close_core_reply_tools
        await close_core_reply_tools(self.application)
        observer = getattr(self, "core_reply_observations", None)
        if observer is not None:
            await observer.close()
        if callable(getattr(self.native_tool_port, "aclose", None)):
            await self.native_tool_port.aclose()
        elif callable(getattr(self.native_tool_port, "close", None)):
            self.native_tool_port.close()
        return await self.application.close(grace_seconds=grace_seconds)
