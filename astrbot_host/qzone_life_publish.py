"""Background driver for the QQ Zone life post (V1 ``enable_qzone_life_publish``).

The decision and text rules live in ``companion_v2/qzone/life_publish.py``; this
module only supplies the host pieces the pure module must not own: the running
session, the selected provider, the role's latest diary, and the Qzone service.

Three failure rules:

* **The attempt is recorded before any model spend.** A failed draft or a
  publish error therefore spaces the next try by ``life_publish_min_interval_hours``
  instead of retrying every check tick.
* **An unknown publish result is never retried.** The attempt marker stays, and
  the operation key of that attempt is never reused.
* **Every publish still passes the normal Qzone gates** (installation, role
  enablement, window consent, credentials, policy interval/caps). This driver
  does not grant anything; a disabled or unauthorized Zone is a logged no-op.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import replace
from datetime import timedelta
import inspect
import json
import logging
import random

from companion_v2.execution.models import TaskError, stamp
from companion_v2.foundation.refs import RoleOwnerRef, ScopeRef
from companion_v2.qzone import life_publish
from companion_v2.qzone.capability import PUBLISH_CONVERSATION_CHANGED
from companion_v2.qzone.hybrid_gate import (
    QzoneHybridGate,
    normalize_gate_engine,
    resolve_routed_light_provider,
)
from companion_v2.qzone.policy import (
    DUPLICATE_IMAGE_REASON,
    life_publish_pause_reason,
    local_day,
    note_material_fingerprint,
)
from companion_v2.qzone.service import owner_key

logger = logging.getLogger(__name__)

CHECK_SECONDS = 900
DRAFT_TIMEOUT_SECONDS = 120
_QUIET_REASONS = frozenset({
    "host_not_running", "qzone_unavailable", "life_publish_disabled",
    "publish_disabled", "qzone_disabled", "interval", "probability_miss", "out_of_window", "role_sleeping",
    "no_new_material", "not_post_worthy",
})
_UNKNOWN_DELIVERY_CODES = frozenset({
    "qzone_delivery_unknown", "qzone_operation_unresolved",
})
_SHORT_RETRY_PUBLISH_CODES = frozenset({
    "qzone_operation_failed", "qzone_credential_missing", "qzone_credential_timeout", "qzone_publish_failed",
})
_DUPLICATE_PUBLISH_REASONS = frozenset({
    "这条说说和刚发过的重复",
    "这条说说和刚发过的太像",
    "这条说说和刚发过的图文重复",
    DUPLICATE_IMAGE_REASON,
})


def _accepts_kwarg(func, name: str) -> bool:
    try:
        params = inspect.signature(func).parameters
    except (TypeError, ValueError):
        return False
    return name in params or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())
_REASON_PRIORITY = {
    "published": 0,
    "publish_failed": 1,
    "draft_failed": 2,
    "draft_unavailable": 2,
    "qzone_unauthorized": 3,
    PUBLISH_CONVERSATION_CHANGED: 3,
    "qzone_settings_unavailable": 3,
    "daily_limit": 4,
    "qzone_topic_daily_limit": 4,
    "retry_wait": 4,
    "no_new_material": 5,
    "not_post_worthy": 5,
    "probability_miss": 5,
    "interval": 5,
    "qzone_topic_cooldown": 5,
    "out_of_window": 5,
    "role_sleeping": 5,
    "life_publish_disabled": 6,
    "publish_disabled": 6,
    "qzone_disabled": 6,
    "qzone_unavailable": 7,
    "host_not_running": 7,
}


class QzoneLifePublisher:
    def __init__(self, controller, *, interval_seconds=CHECK_SECONDS, draw=random.random, gate=None):
        self.controller = controller
        self.interval_seconds = max(60, int(interval_seconds))
        self.draw = draw
        self._injected_gate = gate
        self._skipped_worthy_fingerprints: dict[str, tuple[str, str, str]] = {}
        self._task = None
        self._closed = False

    # ---- lifecycle -----------------------------------------------------

    def start(self):
        if self._closed or (self._task is not None and not self._task.done()):
            return self
        self._task = asyncio.create_task(self._run(), name="companion:qzone-life-publish")
        logger.info("[CompanionV2] 生活说说检查已启动 interval_seconds=%s，按角色配置检查好友动态", self.interval_seconds)
        return self

    async def close(self):
        self._closed = True
        task, self._task = self._task, None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001 - shutdown is best effort
                pass

    async def _run(self):
        while not self._closed:
            try:
                await asyncio.sleep(self.interval_seconds)
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception as error:  # noqa: BLE001 - one bad tick must not stop the loop
                logger.warning("[CompanionV2] 生活说说检查失败 error_type=%s", type(error).__name__)

    # ---- one check -----------------------------------------------------

    async def tick(self, now=None):
        result = await self._tick(now)
        if result.get("reason") not in _QUIET_REASONS:
            logger.info("[CompanionV2] 生活说说检查 reason=%s", result.get("reason"))
        return result

    async def _tick(self, now):
        controller = self.controller
        session = getattr(controller, "session", None)
        if session is None or getattr(getattr(session, "application", None), "state", "") != "running":
            return {"reason": "host_not_running"}
        application = session.application
        service = getattr(application, "qzone", None)
        if service is None:
            return {"reason": "qzone_unavailable"}
        at = now or controller.now()
        # Context resolution reads role bindings/metadata; keep it off the event
        # loop so a busy storage pool cannot stall every other task.
        contexts = await asyncio.to_thread(self._target_contexts, session, at)
        candidates = await asyncio.to_thread(self._select_contexts_by_owner, service, contexts)
        if not candidates:
            return {"reason": "qzone_unavailable"}
        results = []
        for context, _authorized in candidates:
            results.append(await self._tick_context(
                session, application, service, context, now or controller.now()))
        if len(results) == 1:
            return results[0]
        return min(results, key=lambda item: _REASON_PRIORITY.get(item.get("reason"), 99))

    async def _tick_context(self, session, application, service, context, at, *, authorized=None):
        if self._closed or getattr(application, "state", "") != "running":
            return {"reason": "host_not_running"}
        # Re-verify active target/role binding and publish authorization right
        # before drafting so revocations or persona switches that occur while a
        # previous role awaits model drafting never send stale materials to LLM.
        owner = owner_key(context)
        live_contexts = await asyncio.to_thread(self._target_contexts, session, at)
        live_for_owner = [item for item in live_contexts if owner_key(item) == owner]
        if not live_for_owner:
            return {"reason": "qzone_unavailable"}
        selected = await asyncio.to_thread(self._select_contexts_by_owner, service, live_for_owner)
        context, authorization_reason = selected[0]
        try:
            settings = await asyncio.to_thread(application.qzone_settings.read, context, at)
        except Exception:  # noqa: BLE001 - an unreadable Zone config is a no-op, not a crash
            return {"reason": "qzone_settings_unavailable"}
        result = await self._publish_if_due(
            session, application, service, context, settings, authorization_reason, at)
        if (settings.get("enabled") and settings.get("auto_feed_enabled")
                and not self._closed and getattr(application, "state", "") == "running"):
            try:
                checked_at = max(at, self.controller.now())
                live = await asyncio.to_thread(self._target_contexts, session, checked_at)
                count = await service.browse_friends_if_due(
                    [item for item in live if owner_key(item) == owner], at=checked_at)
                if count is not None:
                    logger.info("[CompanionV2] QQ 空间定时浏览完成 count=%s", count)
            except Exception as error:  # A failed read must not obscure the publish result.
                logger.warning("[CompanionV2] QQ 空间定时浏览失败 code=%s",
                               getattr(error, "code", type(error).__name__))
        return result

    async def _publish_if_due(self, session, application, service, context, settings, authorization_reason, at):
        owner = owner_key(context)
        role_timezone = await asyncio.to_thread(self._role_timezone, session, application, service, context)
        state = await asyncio.to_thread(service.state, context)
        decision = life_publish.decide(settings, state, now=at, timezone_name=role_timezone)
        if not decision.due:
            return {"reason": decision.reason}
        if authorization_reason:
            return {"reason": authorization_reason}
        if pause := await asyncio.to_thread(
                service.automatic_life_pause_reason, context, settings, at, timezone_name=role_timezone):
            return {"reason": pause}
        if blocked := life_publish.publish_preflight_reason(state, settings, at=at, day=decision.day):
            return {"reason": blocked}
        if not life_publish.should_attempt(settings, self.draw()):
            return {"reason": "probability_miss"}
        # Tier-1 0ms Material-Delta Gate: inspect recent diary/activity/schedule
        # materials BEFORE recording ATTEMPT_KEY or spending any LLM / T2I budget.
        diaries, activities, schedules = await asyncio.to_thread(
            self._collect_materials, session, context, at,
            settings=settings, timezone_name=role_timezone,
        )
        material_fp = life_publish.material_fingerprint(
            diaries=diaries, activities=activities, schedules=schedules,
        )
        if not life_publish.has_material_delta(material_fp, state.last_material_fingerprint):
            return {"reason": "no_new_material"}
        gate = self._gate(session, application)
        gate_engine = normalize_gate_engine(settings)
        cache_key = (context.key, gate_engine, material_fp)
        cached = bool(material_fp) and self._skipped_worthy_fingerprints.get(owner) == cache_key
        review_due = life_publish.review_due(
            settings, state, context_key=context.key, at=at, timezone_name=role_timezone,
            diaries=diaries, activities=activities,
        )
        if cached and not review_due:
            return {"reason": "not_post_worthy"}
        recent_events = getattr(state, "recent_publish_events", ())
        facts = dict(diaries=diaries, activities=activities, schedules=schedules,
                     recent_publish_texts=state.recent_publish_texts, at=at)
        if recent_events and _accepts_kwarg(gate.check_post_worthy, "recent_publish_events"):
            facts["recent_publish_events"] = recent_events
        worthy = None if cached else await gate.check_post_worthy(context, settings, **facts)
        if review_due and (cached or (worthy.tier == "jev" and worthy.choice == "skip")):
            if reason := await self._review_pause(session, service, context, at):
                return {"reason": reason}
            if await asyncio.to_thread(service.store.claim_check, owner, "life_publish_review",
                                       at=at, timezone_name=role_timezone):
                worthy = await gate.check_post_worthy(context, settings, review=True, **facts)
        if worthy is None:
            return {"reason": "not_post_worthy"}
        report = {"window": context.key, "at": stamp(at), "tier": worthy.tier,
                  "choice": worthy.choice, "reason": worthy.reason}
        if worthy.choice == "skip":
            report["skipped_since"] = stamp(at)
            previous = state.life_gate
            if (previous.get("window") == context.key and previous.get("choice") == "skip"
                    and previous.get("tier") in ("jev", "review") and worthy.tier in ("jev", "review")):
                report["skipped_since"] = previous.get("skipped_since") or stamp(at)
            await asyncio.to_thread(service.store.update, owner, lambda current: replace(current, life_gate=report), at=at)
            if material_fp:
                self._skipped_worthy_fingerprints[owner] = cache_key
            logger.info("[CompanionV2] 生活说说跳过 tier=%s reason=%s diaries=%d activities=%d schedules=%d",
                        worthy.tier, worthy.reason, len(diaries), len(activities), len(schedules))
            return {"reason": "not_post_worthy", "gate_tier": worthy.tier}
        self._skipped_worthy_fingerprints.pop(owner, None)
        if self._closed or getattr(application, "state", "") != "running":
            return {"reason": "host_not_running"}
        if worthy.tier == "review":
            if reason := await self._review_pause(session, service, context, at):
                return {"reason": reason}
        # Record the attempt before the model call and clear any expired short
        # retry marker so a crash or deterministic block respects the normal
        # interval instead of looping on a stale retry timestamp.
        def record_attempt(current):
            actions = {**current.last_action_at, life_publish.ATTEMPT_KEY: stamp(at)}
            actions.pop(life_publish.RETRY_KEY, None)
            return replace(current, last_action_at=actions, life_gate=report)

        await asyncio.to_thread(service.store.update, owner, record_attempt, at=at)
        profile = await asyncio.to_thread(self._profile, session, context)
        spill_signal = await asyncio.to_thread(self._emotional_spill_signal, session, application, context, at)
        spill_hint = spill_signal.qzone_hint if spill_signal.active else ""
        try:
            draft_kwargs = dict(
                recent_publish_texts=state.recent_publish_texts,
                timezone_name=role_timezone,
                diaries=diaries, activities=activities, schedules=schedules,
                profile=profile,
                emotional_spill_hint=spill_hint,
            )
            if _accepts_kwarg(self._draft_plan, "recent_publish_events"):
                draft_kwargs["recent_publish_events"] = recent_events
            if _accepts_kwarg(self._draft_plan, "exclude_image_ids"):
                draft_kwargs["exclude_image_ids"] = getattr(state, "recent_publish_image_ids", ())
            if _accepts_kwarg(self._draft_plan, "exclude_content_hashes"):
                draft_kwargs["exclude_content_hashes"] = getattr(state, "recent_publish_image_hashes", ())
            plan = await self._draft_plan(
                session, application, context, settings, at,
                **draft_kwargs,
            )
        except Exception as error:  # noqa: BLE001 - no draft means no public post
            logger.warning("[CompanionV2] 生活说说草稿生成失败 error_type=%s", type(error).__name__)
            await asyncio.to_thread(self._schedule_retry, service, context, at, settings)
            return {"reason": "draft_failed"}
        if getattr(plan, "skipped", False):
            if material_fp:
                self._skipped_worthy_fingerprints[owner] = cache_key
            report = {**report, "tier": "draft", "choice": "skip", "reason": "no_public_detail"}
            await asyncio.to_thread(self._schedule_retry, service, context, at, settings, gate_report=report)
            logger.info("[CompanionV2] 生活说说跳过 tier=draft reason=no_public_detail")
            return {"reason": "not_post_worthy", "gate_tier": "draft"}
        if not plan or (not plan.text and plan.image_source == "none"):
            await asyncio.to_thread(self._schedule_retry, service, context, at, settings)
            return {"reason": "draft_unavailable"}
        # Re-verify the exact drafted context is still active and authorized
        # right before post-draft screening, image resolution, or publishing so
        # mid-draft revocations or persona switches never spend extra model
        # calls or act with stale consent.
        if self._closed or getattr(application, "state", "") != "running":
            return {"reason": "host_not_running"}
        live_contexts = await asyncio.to_thread(self._target_contexts, session, at)
        if not self._is_context_active(context, live_contexts):
            return {"reason": "qzone_unavailable"}
        authorization_reason = await asyncio.to_thread(
            self._publish_authorization_reason, service, context)
        if authorization_reason:
            return {"reason": authorization_reason}
        # Tier-2 optional post-draft natural_moment vs ai_diary_essay screen
        # (at most 1 concise trim if essay-like).
        if plan.text and settings.get("life_publish_style_preset", "natural_feed") == "natural_feed":
            cadence = life_publish.cadence_profile(state.recent_publish_texts, now=at)
            draft_provider = self._draft_provider(self.controller, session)
            draft_screen = await gate.screen_draft(
                context, settings,
                text=plan.text, recent_publish_texts=state.recent_publish_texts,
                cadence=cadence, at=at, fallback_provider=draft_provider,
            )
            if draft_screen.choice == "ai_diary_essay":
                trimmed = await gate.trim_essay_draft(
                    context, settings,
                    text=plan.text, profile=profile,
                    style=settings.get("life_publish_style_prompt", ""),
                    cadence=cadence, at=at, fallback_provider=draft_provider,
                )
                if trimmed and trimmed != plan.text:
                    plan = replace(plan, text=trimmed)
            if draft_screen.tier != "rules":
                if self._closed or getattr(application, "state", "") != "running":
                    return {"reason": "host_not_running"}
                live_contexts = await asyncio.to_thread(self._target_contexts, session, at)
                if not self._is_context_active(context, live_contexts):
                    return {"reason": "qzone_unavailable"}
                authorization_reason = await asyncio.to_thread(
                    self._publish_authorization_reason, service, context)
                if authorization_reason:
                    return {"reason": authorization_reason}
        image_at = self.controller.now()
        tz_now = await asyncio.to_thread(self._role_timezone, session, application, service, context)
        try:
            current_settings = await asyncio.to_thread(
                application.qzone_settings.read, context, image_at)
            pause = await asyncio.to_thread(
                service.automatic_life_pause_reason, context, current_settings, image_at, timezone_name=tz_now)
        except (TaskError, ValueError):
            return {"reason": "qzone_settings_unavailable"}
        if pause:
            return {"reason": pause}
        current_state = await asyncio.to_thread(service.state, context)
        if blocked := life_publish.publish_preflight_reason(
                current_state, current_settings, at=image_at, day=local_day(image_at, timezone_name=tz_now)):
            return {"reason": blocked}
        op_key = life_publish.operation_key(owner, decision.day, at)
        preferred_image_route = str(current_settings.get("life_publish_image_route") or "").strip()
        prepare_kwargs = dict(
            at=at,
            operation_key=op_key,
            preferred_route=preferred_image_route,
        )
        if _accepts_kwarg(self._prepare_images, "exclude_content_hashes"):
            prepare_kwargs["exclude_content_hashes"] = getattr(current_state, "recent_publish_image_hashes", ())
        images, source_refs = await self._prepare_images(
            application,
            context,
            plan,
            **prepare_kwargs,
        )
        publish_text = plan.text
        if not publish_text and not images:
            publish_text = plan.fallback_text
            if not publish_text:
                await asyncio.to_thread(self._schedule_retry, service, context, at, settings)
                return {"reason": "draft_unavailable"}
        if publish_text:
            from companion_v2.qzone.service import _private_nicknames_for_role
            from companion_v2.sources.privacy import public_text_guard

            blocked_terms = await asyncio.to_thread(
                _private_nicknames_for_role,
                getattr(service, "runtime", None),
                context,
            )
            if public_text_guard(publish_text, extra_blocked_terms=blocked_terms).blocked:
                cleaned = await self._rewrite_privacy_draft(
                    session, publish_text, profile=profile,
                    style=settings.get("life_publish_style_prompt", ""),
                )
                if cleaned and not public_text_guard(cleaned, extra_blocked_terms=blocked_terms).blocked:
                    publish_text = cleaned
                else:
                    logger.warning("[CompanionV2] 生活说说草稿命中隐私防火墙，放弃本轮发布")
                    await asyncio.to_thread(
                        self._schedule_retry, service, context, at, settings, defer_interval=True,
                    )
                    return {"reason": "qzone_privacy_leak_blocked"}
        if self._closed or getattr(application, "state", "") != "running":
            return {"reason": "host_not_running"}
        live_contexts = await asyncio.to_thread(self._target_contexts, session, at)
        if not self._is_context_active(context, live_contexts):
            return {"reason": "qzone_unavailable"}
        authorization_reason = await asyncio.to_thread(
            self._publish_authorization_reason, service, context)
        if authorization_reason:
            return {"reason": authorization_reason}
        try:
            publish_kwargs = dict(
                text=publish_text, topic=life_publish.TOPIC.value,
                scene=life_publish.SCENE.value, confidence=life_publish.TOPIC_CONFIDENCE, topic_confirmed=True,
                source_refs=source_refs, images=images, operation_key=op_key,
                automatic_life=True, timezone_name=tz_now,
            )
            if _accepts_kwarg(service.publish, "event_summary") and getattr(plan, "event_summary", ""):
                publish_kwargs["event_summary"] = plan.event_summary
            if (_accepts_kwarg(service.publish, "album_image_ids")
                    and getattr(plan, "image_source", "") == "album"
                    and getattr(plan, "album_image_id", "")):
                publish_kwargs["album_image_ids"] = (plan.album_image_id,)
            result = await service.publish(context, **publish_kwargs)
        except Exception as error:  # noqa: BLE001 - publish reports its own codes; log and space the retry
            code = getattr(error, "code", "qzone_publish_failed")
            reason_text = str(error) if isinstance(error, TaskError) and code == "qzone_action_blocked" else ""
            if reason_text in _DUPLICATE_PUBLISH_REASONS:
                logger.warning("[CompanionV2] 生活说说发布未完成 code=%s error_type=%s reason=%s",
                               code, type(error).__name__, reason_text)
            else:
                logger.warning("[CompanionV2] 生活说说发布未完成 code=%s error_type=%s",
                               code, type(error).__name__)
            await asyncio.to_thread(
                self._schedule_retry,
                service, context, at, settings,
                unknown=code in _UNKNOWN_DELIVERY_CODES,
                defer_interval=code not in _SHORT_RETRY_PUBLISH_CODES,
            )
            return {"reason": "publish_failed", "code": code}
        if result.get("status") == "skipped":
            return {"reason": result["reason"]}
        if spill_signal.active:
            await asyncio.to_thread(self._mark_emotional_spill_emitted, session, application, context, at)
        if material_fp:
            try:
                await asyncio.to_thread(service.store.update, owner,
                                        lambda current: note_material_fingerprint(current, material_fp), at=at)
            except Exception:  # noqa: BLE001 - post already succeeded; never fail delivery receipt
                pass
        logger.info("[CompanionV2] 生活说说已发布 status=%s image_count=%s", result.get("status"), len(images))
        if result.get("verified") is True:
            try:
                from .external_memory import push_qzone_life_post_memory

                await push_qzone_life_post_memory(
                    application, context, operation_id=str(result.get("operation_id") or op_key),
                    text=publish_text, image_count=len(images), occurred_at=at.isoformat(),
                )
            except Exception as error:
                logger.warning("[CompanionV2] 推送空间生活动态记忆失败 error_type=%s", type(error).__name__)
        reply = {"reason": "published", "status": result.get("status"),
                 "operation_id": result.get("operation_id")}
        if images:
            reply["image_count"] = len(images)
        return reply

    # ---- target resolution ---------------------------------------------

    @classmethod
    def _target_contexts(cls, session, at):
        """Resolve active task contexts from single-host or multi-host sessions."""
        profile_target = getattr(getattr(session, "profile", None), "target", None)
        if profile_target is not None:
            return (profile_target,)
        authority = getattr(session, "authority", None)
        settings = getattr(session, "settings", None)
        if authority is None or settings is None:
            return ()
        return cls._resolve_multi_contexts(session, authority, settings, at)

    @classmethod
    def _resolve_multi_contexts(cls, session, authority, settings, at):
        targets = []
        seen_targets = set()
        candidates = [
            *(getattr(settings, "primary_targets", ()) or ()),
            *(getattr(settings, "targets", ()) or ()),
        ]
        prepared = getattr(session, "_prepared_wildcard_private_targets", None)
        if callable(prepared):
            candidates.extend(prepared() or ())
        for target in candidates:
            target_id = getattr(target, "target_id", "")
            participant_id = getattr(target, "participant_id", "*")
            if (not target_id or getattr(target, "group_id", None) is not None
                    or participant_id == "*" or target_id in seen_targets):
                continue
            seen_targets.add(target_id)
            targets.append(target)

        canonical = getattr(settings, "canonical_role_id", None)
        personas = getattr(settings, "personas", ()) or ()
        contexts = []
        for target in targets:
            bot_roles = cls._bot_role_ids(personas, target.bot_id, canonical)
            active_role = cls._active_role_id(authority, target.target_id, at, canonical)
            if active_role and (not bot_roles or active_role in bot_roles):
                role_ids = (active_role,)
            else:
                role_ids = bot_roles
            for role_id in role_ids:
                context = cls._authority_context(authority, target.target_id, role_id)
                if context is not None:
                    contexts.append(context)
        return tuple(contexts)

    @staticmethod
    def _bot_role_ids(personas, bot_id, canonical):
        roles = []
        seen = set()
        for persona in personas:
            if getattr(persona, "bot_id", None) != bot_id:
                continue
            raw_role = getattr(persona, "role_id", "")
            role_id = canonical(raw_role) if callable(canonical) and raw_role else raw_role
            if role_id and role_id not in seen:
                seen.add(role_id)
                roles.append(role_id)
        return tuple(roles)

    @staticmethod
    def _active_role_id(authority, target_id, at, canonical):
        try:
            stored = authority.read("host.multi.active:" + target_id)
            if not stored:
                return ""
            document = json.loads(stored) if isinstance(stored, str) else stored
            scope = ScopeRef.restore(document)
            resolution = authority.personas.resolve(scope, observed_at=at)
            if resolution.failure is not None:
                return ""
            role_id = resolution.unwrap().binding.role.subject_id
            return canonical(role_id) if callable(canonical) else role_id
        except (TaskError, ValueError, KeyError, TypeError):
            return ""

    @staticmethod
    def _authority_context(authority, target_id, role_id):
        try:
            return authority.context(target_id, role_id)
        except (TaskError, ValueError, KeyError, TypeError):
            return None

    @classmethod
    def _select_contexts_by_owner(cls, service, contexts):
        """Deduplicate candidate windows per role owner, preferring authorized ones."""
        selected = {}
        for context in contexts:
            key = owner_key(context)
            authorization_reason = cls._publish_authorization_reason(service, context)
            previous = selected.get(key)
            if previous is None or (previous[1] and not authorization_reason):
                selected[key] = (context, authorization_reason)
        return tuple(selected.values())

    @staticmethod
    def _is_context_active(context, live_contexts):
        same_window = getattr(context, "same_window", None)
        if callable(same_window):
            return any(same_window(candidate) for candidate in live_contexts)
        return any(candidate == context for candidate in live_contexts)

    @staticmethod
    def _publish_authorization_reason(service, context):
        try:
            service.require_publish_authorization(context)
        except TaskError as error:
            if error.code == PUBLISH_CONVERSATION_CHANGED:
                return error.code
            return "qzone_unauthorized"
        return ""

    async def _review_pause(self, session, service, context, at):
        """Check the exact window and current settings on both sides of the model call."""
        if self._closed or session.application.state != "running":
            return "host_not_running"
        now = max(at, self.controller.now())
        live = await asyncio.to_thread(self._target_contexts, session, now)
        if not self._is_context_active(context, live):
            return "qzone_unavailable"
        if reason := await asyncio.to_thread(self._publish_authorization_reason, service, context):
            return reason
        try:
            settings = await asyncio.to_thread(session.application.qzone_settings.read, context, now)
        except (TaskError, ValueError):
            return "qzone_settings_unavailable"
        if not settings.get("life_publish_review_enabled") or normalize_gate_engine(settings) != "auto_jev":
            return "not_post_worthy"
        return await asyncio.to_thread(service.automatic_life_pause_reason, context, settings, now)

    @staticmethod
    def _schedule_retry(service, context, at, settings, *, unknown=False, defer_interval=False, gate_report=None):
        def record_retry(current):
            actions = {**current.last_action_at, life_publish.ATTEMPT_KEY: stamp(at)}
            if unknown or defer_interval:
                # Unknown delivery or deterministic policy block: wait the normal interval.
                actions.pop(life_publish.RETRY_KEY, None)
            else:
                actions[life_publish.RETRY_KEY] = stamp(at + life_publish.retry_interval(settings))
            return replace(current, last_action_at=actions, life_gate=gate_report or current.life_gate)

        service.store.update(owner_key(context), record_retry, at=at)

    @staticmethod
    def _role_timezone(session, application, service, context):
        """Read role IANA timezone via QzoneService or life/rest_gate, defaulting cleanly."""
        role_tz = getattr(service, "role_timezone", None)
        if callable(role_tz):
            try:
                tz_name = str(role_tz(context) or "").strip()
                if tz_name:
                    return tz_name
            except Exception:  # noqa: BLE001
                pass
        runtime = getattr(session, "runtime", None) or getattr(application, "runtime", None)
        if runtime is None:
            return "Asia/Shanghai"
        try:
            from companion_v2.role_work.life import rest_gate

            life_settings = rest_gate.read_settings(runtime, context)
            if isinstance(life_settings, dict):
                tz_name = str(life_settings.get("timezone") or life_settings.get("sleep_timezone") or "").strip()
            else:
                tz_name = str(
                    getattr(life_settings, "sleep_timezone", "")
                    or getattr(life_settings, "timezone", "")
                    or ""
                ).strip()
            return tz_name or rest_gate.DEFAULT_TIMEZONE
        except Exception:  # noqa: BLE001 - unreadable rest settings degrade gracefully to default tz
            return "Asia/Shanghai"

    def _slot_draw(self):
        try:
            return float(self.draw())
        except Exception:
            return 0.5

    # ---- drafting & images ---------------------------------------------

    def _gate(self, session, application):
        if self._injected_gate is not None:
            return self._injected_gate
        laya_resolver = getattr(application, "laya_decision_resolver", None)
        from .persona_workshop_api import _session_provider_id

        return QzoneHybridGate(
            laya_resolver=laya_resolver,
            llm_provider_resolver=lambda ctx, *, at=None, fallback_provider=None: resolve_routed_light_provider(
                self.controller, session, application, ctx, at=at, fallback_provider=fallback_provider,
                session_provider_id_resolver=_session_provider_id,
            ),
        )

    @classmethod
    def _draft_provider(cls, controller, session):
        provider_id = cls._provider_id(controller, session)
        if not provider_id:
            return None
        getter = getattr(getattr(controller, "context", None), "get_provider_by_id", None)
        if not callable(getter):
            return None
        provider = getter(provider_id)
        return provider if (provider is not None and callable(getattr(provider, "text_chat", None))) else None

    @staticmethod
    def _diary_lookback_days(settings) -> int:
        if isinstance(settings, Mapping):
            try:
                raw = int(settings.get("life_publish_diary_lookback_days", 1))
                return max(1, min(7, raw))
            except (TypeError, ValueError):
                return 1
        return 1

    @classmethod
    def _collect_materials(cls, session, context, at, *, settings=None, timezone_name=None):
        from companion_v2.role_work.journal.models import JournalKind

        lookback = cls._diary_lookback_days(settings)
        diary_limit = min(3, lookback)
        diaries = cls._recent_diaries(
            session, context, at, JournalKind,
            limit=diary_limit, lookback_days=lookback, timezone_name=timezone_name,
        )
        activities = cls._recent_activities(session, context, at)
        schedules = cls._recent_schedules(session, context, at)
        return diaries, activities, schedules

    @staticmethod
    def _emotional_spill_signal(session, application, context, at):
        from companion_v2.relationships.affect_dynamics import EmotionalSpillSignal, emotional_spill_context_for

        runtime = getattr(session, "runtime", None) or getattr(application, "runtime", None)
        if runtime is None:
            return EmotionalSpillSignal(active=False, reason="no_runtime")
        try:
            return emotional_spill_context_for(runtime, context, at)
        except Exception:  # noqa: BLE001 - optional spill hint must never disrupt QZone drafting
            return EmotionalSpillSignal(active=False, reason="unavailable")

    @staticmethod
    def _mark_emotional_spill_emitted(session, application, context, at):
        from companion_v2.relationships.affect_dynamics import AffectDynamicsStore, pair_from_context

        runtime = getattr(session, "runtime", None) or getattr(application, "runtime", None)
        pair = pair_from_context(context)
        if runtime is None or pair is None:
            return
        role_id, user_key, bot_id = pair
        try:
            AffectDynamicsStore(runtime).mark_spill_emitted(role_id, user_key, at=at, bot_id=bot_id)
        except Exception:  # noqa: BLE001 - post already published; never fail receipt
            pass

    async def _draft(self, session, context, settings, at, *, recent_publish_texts=()):
        plan = await self._draft_plan(
            session, session.application, context, settings, at,
            recent_publish_texts=recent_publish_texts,
        )
        return plan.text

    async def _draft_plan(self, session, application, context, settings, at, *,
                          recent_publish_texts=(), recent_publish_events=(),
                          exclude_image_ids=(), exclude_content_hashes=(),
                          timezone_name=None,
                          diaries=None, activities=None, schedules=None, profile=None,
                          emotional_spill_hint=None):
        from companion_v2.role_work.journal.models import JournalKind

        controller = self.controller
        provider_id = self._provider_id(controller, session)
        provider = controller.context.get_provider_by_id(provider_id) if provider_id else None
        if provider is None or not callable(getattr(provider, "text_chat", None)):
            raise RuntimeError("text provider unavailable")
        def _load_draft_materials():
            draft_profile = self._profile(session, context) if profile is None else profile
            lookback = self._diary_lookback_days(settings)
            draft_diaries = (
                self._recent_diaries(
                    session, context, at, JournalKind,
                    limit=min(3, lookback), lookback_days=lookback, timezone_name=timezone_name,
                )
                if diaries is None else diaries
            )
            draft_activities = self._recent_activities(session, context, at) if activities is None else activities
            draft_schedules = self._recent_schedules(session, context, at) if schedules is None else schedules
            if (exclude_image_ids or exclude_content_hashes) and _accepts_kwarg(
                    self._album_candidates, "exclude_content_hashes"):
                candidates = self._album_candidates(
                    session, context, at,
                    exclude_image_ids=exclude_image_ids,
                    exclude_content_hashes=exclude_content_hashes,
                )
            else:
                candidates = self._album_candidates(session, context, at)
            life_images = getattr(application, "qzone_life_images", None)
            preferred_image_route = str(settings.get("life_publish_image_route") or "").strip()
            can_generate = self._life_images_available(
                life_images, context, at, preferred_route=preferred_image_route,
            )
            if emotional_spill_hint is None:
                spill = self._emotional_spill_signal(session, application, context, at)
                resolved_spill_hint = spill.qzone_hint if spill.active else ""
            else:
                resolved_spill_hint = str(emotional_spill_hint or "")
            return draft_profile, draft_diaries, draft_activities, draft_schedules, candidates, can_generate, resolved_spill_hint

        profile, diaries, activities, schedules, album_candidates, can_generate, resolved_spill_hint = await asyncio.to_thread(
            _load_draft_materials,
        )
        can_attach_image = bool(can_generate or album_candidates)
        allow_photo_only = bool(settings.get("life_publish_allow_photo_only", False))
        style_preset = settings.get("life_publish_style_preset", "natural_feed")
        slot = life_publish.choose_length_slot(
            settings,
            self._slot_draw(),
            can_attach_image=can_attach_image,
        )
        request = life_publish.build_request(
            profile, diaries, now=at,
            style=settings.get("life_publish_style_prompt", ""),
            recent_publish_texts=recent_publish_texts,
            recent_publish_events=recent_publish_events,
            activities=activities,
            schedules=schedules,
            album_candidates=album_candidates,
            can_generate_image=can_generate,
            style_preset=style_preset,
            slot=slot,
            allow_photo_only=allow_photo_only,
            timezone_name=timezone_name,
            emotional_spill_hint=resolved_spill_hint,
        )
        from .aux_llm import safe_aux_text_chat

        max_tokens = slot.max_tokens_json if can_attach_image else slot.max_tokens_plain
        response = await asyncio.wait_for(
            safe_aux_text_chat(
                provider,
                prompt=request["prompt"],
                system_prompt=request["system"],
                contexts=[],
                max_tokens=max_tokens,
                controller=self.controller,
            ),
            timeout=DRAFT_TIMEOUT_SECONDS)
        return life_publish.parse_plan(
            getattr(response, "completion_text", response),
            allowed_album_ids=[item["image_id"] for item in album_candidates],
            allow_generate=can_generate,
            allow_photo_only=allow_photo_only,
        )

    async def _rewrite_privacy_draft(self, session, text: str, *, profile=None, style: str = "") -> str:
        provider = self._draft_provider(self.controller, session)
        if provider is None:
            return ""
        try:
            from .aux_llm import safe_aux_text_chat

            request = life_publish.build_privacy_cleanup_request(text, profile=profile, style=style)
            response = await asyncio.wait_for(
                safe_aux_text_chat(
                    provider,
                    prompt=request["prompt"],
                    system_prompt=request["system"],
                    contexts=[],
                    max_tokens=220,
                    controller=self.controller,
                ),
                timeout=DRAFT_TIMEOUT_SECONDS,
            )
            return str(getattr(response, "completion_text", response) or "").strip()
        except Exception:  # noqa: BLE001 - failed cleanup aborts publishing
            return ""

    @staticmethod
    def _life_images_available(life_images, context, at, *, include_character=False, preferred_route=""):
        if life_images is None:
            return False
        kwargs = {}
        if include_character:
            kwargs["include_character"] = True
        if preferred_route:
            kwargs["preferred_route"] = preferred_route
        try:
            return bool(life_images.available(context, at, **kwargs))
        except TypeError:
            kwargs.pop("preferred_route", None)
            return bool(life_images.available(context, at, **kwargs))

    @classmethod
    async def _prepare_images(cls, application, context, plan, *, at, operation_key, preferred_route="",
                              exclude_content_hashes=()):
        life_images = getattr(application, "qzone_life_images", None)
        cleaned_route = str(preferred_route or "").strip()
        excluded_hashes = {str(item).strip() for item in (exclude_content_hashes or ()) if str(item or "").strip()}
        if plan.image_source == "album" and plan.album_image_id:
            try:
                from companion_v2.qzone.images import album_images
                images, _ = await asyncio.to_thread(
                    album_images, application, context, at, [plan.album_image_id],
                )
                if excluded_hashes and any(
                        getattr(image, "content_hash", "") in excluded_hashes for image in images):
                    logger.info("[CompanionV2] 生活说说相册配图近期已发过空间，跳过重复配图")
                    if not (plan.image_prompt and life_images is not None
                            and await asyncio.to_thread(
                                cls._life_images_available,
                                life_images,
                                context,
                                at,
                                include_character=plan.include_character,
                                preferred_route=cleaned_route,
                            )):
                        return (), ()
                else:
                    refs = tuple(image.source_id for image in images if image.source_id)
                    return images, refs
            except Exception as error:  # noqa: BLE001 - fall back to generation or text-only
                logger.warning("[CompanionV2] 生活说说相册配图读取失败 error_type=%s", type(error).__name__)
                if not (plan.image_prompt and life_images is not None
                        and await asyncio.to_thread(
                            cls._life_images_available,
                            life_images,
                            context,
                            at,
                            include_character=plan.include_character,
                            preferred_route=cleaned_route,
                        )):
                    return (), ()
        if plan.image_source in ("generate", "album") and plan.image_prompt and life_images is not None:
            try:
                gen_kwargs = {
                    "operation_key": operation_key,
                    "include_character": plan.include_character,
                }
                if cleaned_route:
                    gen_kwargs["preferred_route"] = cleaned_route
                generated = await life_images.generate(
                    context,
                    plan.image_prompt,
                    **gen_kwargs,
                )
                if generated is not None:
                    return (generated,), ()
            except Exception as error:  # noqa: BLE001 - image failure never aborts text post
                logger.warning("[CompanionV2] 生活说说生图失败 error_type=%s", type(error).__name__)
        return (), ()

    @staticmethod
    def _provider_id(controller, session):
        if controller is not None:
            cfg = getattr(controller, "config", None)
            model_cfg = cfg.get("model") if isinstance(cfg, Mapping) else None
            configured = model_cfg.get("provider_id") if isinstance(model_cfg, Mapping) else None
            if isinstance(configured, str) and configured.strip():
                return configured.strip()
        from astrbot_host.persona_workshop_api import _session_provider_id

        for source in (controller, session):
            if source is None:
                continue
            found = _session_provider_id(source)
            if found:
                return found
        return ""

    @staticmethod
    def _profile(session, context=None):
        try:
            from astrbot_host.persona_workshop_api import current_role_profile
            return current_role_profile(session.runtime, session, context=context)
        except Exception:  # noqa: BLE001 - drafting can proceed on the diary alone
            return {}

    @staticmethod
    def _recent_diaries(session, context, at, journal_kind, *, limit=1, lookback_days=1, timezone_name=None):
        entries = []
        try:
            from companion_v2.qzone.policy import _resolve_timezone
            from companion_v2.sources.dependencies import validation_batch

            effective_limit = max(1, min(3, int(limit)))
            cutoff_date = None
            today_date = None
            if lookback_days is not None:
                days = max(1, min(7, int(lookback_days)))
                local_today = at.astimezone(_resolve_timezone(timezone_name)).date()
                today_date = local_today.isoformat()
                cutoff_date = (local_today - timedelta(days=days)).isoformat()
            owner = RoleOwnerRef(context.scope.installation_id, context.scope.bot_id,
                                 context.role_binding.role.subject_id)
            journal = session.application.role_journal
            runtime = getattr(session, "runtime", None) or getattr(journal, "runtime", None)
            with validation_batch(runtime, at):
                heads = journal.context_days(owner, context.scope, observed_at=at, limit=16)
                for head in heads:
                    if head.key.kind is not journal_kind.DIARY:
                        continue
                    if cutoff_date is not None and head.key.local_date < cutoff_date:
                        continue
                    if today_date is not None and head.key.local_date > today_date:
                        continue
                    try:
                        entry = journal.get_for_audience(
                            head.key, scope=context.scope,
                            recipient=context.actor.subject, observed_at=at,
                        )
                    except TaskError:
                        continue
                    body = entry.draft.body.strip()
                    if body:
                        from companion_v2.sources.privacy import redact_public_text
                        entries.append({"local_date": head.key.local_date, "body": redact_public_text(body)})
                        if len(entries) >= effective_limit:
                            break
        except Exception:  # noqa: BLE001 - no diary is a valid drafting context
            return ()
        return tuple(entries)

    @staticmethod
    def _recent_activities(session, context, at, *, limit=6):
        try:
            role_life = getattr(session.application, "role_life", None)
            if role_life is None:
                return ()
            owner = RoleOwnerRef(context.scope.installation_id, context.scope.bot_id,
                                 context.role_binding.role.subject_id)
            activities = role_life.context_activities(owner, context.scope, observed_at=at, limit=limit)
            items = []
            for activity in activities:
                if activity.owner != owner or activity.scope != context.scope:
                    continue
                observed = activity.updated_at or activity.started_at
                if observed is not None and observed > at:
                    continue
                if activity.work is not None and activity.work.context_key != context.key:
                    continue
                from companion_v2.sources.privacy import redact_public_text
                entry = {
                    "state": activity.state.value,
                    "kind": activity.work.kind if activity.work else "",
                    "description": redact_public_text(activity.description),
                    "checkpoint": redact_public_text(activity.checkpoint),
                    "updated_at": observed.isoformat() if observed is not None else "",
                }
                if activity.reading is not None and activity.reading.reflection:
                    entry["reflection"] = redact_public_text(activity.reading.reflection)
                items.append((observed.timestamp() if observed is not None else float("-inf"), entry))
            items.sort(key=lambda pair: pair[0], reverse=True)
            return tuple(entry for _, entry in items)
        except Exception:  # noqa: BLE001 - optional life context
            return ()

    @staticmethod
    def _recent_schedules(session, context, at, *, limit=6):
        try:
            calendar = getattr(session.application, "calendar", None)
            if calendar is None:
                return ()
            page = calendar.occurrences(
                context,
                start=at - timedelta(hours=24),
                end=at + timedelta(hours=24),
                kinds=("role_plan",),
            )
            items = []
            for item in page.get("items") or ():
                if item.get("kind") != "role_plan" or item.get("state") == "cancelled":
                    continue
                from companion_v2.sources.privacy import redact_public_text
                items.append({
                    "state": item.get("state", ""),
                    "title": redact_public_text(item.get("title", "")),
                    "detail": redact_public_text(item.get("detail", "")),
                    "start": item.get("start", ""),
                    "end": item.get("end", ""),
                })
                if len(items) >= limit:
                    break
            return tuple(items)
        except Exception:  # noqa: BLE001 - missing calendar access degrades gracefully
            return ()

    @staticmethod
    def _album_candidates(session, context, at, *, limit=8,
                          exclude_image_ids=(), exclude_content_hashes=()):
        try:
            from companion_v2.qzone.images import list_album_candidates
            return tuple(list_album_candidates(
                session.application, context, at, limit=limit,
                exclude_image_ids=exclude_image_ids,
                exclude_content_hashes=exclude_content_hashes,
            ))
        except Exception:  # noqa: BLE001 - optional album listing
            return ()

    @staticmethod
    def _latest_diary(session, context, at, journal_kind):
        entries = QzoneLifePublisher._recent_diaries(session, context, at, journal_kind, limit=1)
        return entries[0]["body"] if entries else ""


__all__ = ["CHECK_SECONDS", "QzoneLifePublisher"]
