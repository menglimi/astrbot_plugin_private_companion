"""Asynchronous local observation jobs, outside AstrBot generation and send."""

import asyncio
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from companion_v2.execution.models import digest, stamp
from companion_v2.foundation.refs import ScopeKind
from companion_v2.identity_policy.interventions import (CALENDAR_INTERVENTION,
    REST_WAKE_INTERVENTION, STATE_INTERVENTION, authorized_capabilities)
from companion_v2.conversation.native_observations import NativeConversationObservations
from companion_v2.sources.privacy import redact_text


logger = logging.getLogger(__name__)
INTERVENTION_DEBOUNCE_SECONDS = 6
INTERVENTION_POST_REPLY_COALESCE_SECONDS = 2.5
INTERVENTION_INPUT_WINDOW = timedelta(minutes=3)
_ERROR_DETAIL_MAX_CHARS = 120
_MORNING_WAKE_MIN_SLEPT_MINUTES = 180
_MORNING_WAKE_APPROACH_MINUTES = 90
_MORNING_WAKE_AWAKE_CUES = (
    "醒了", "刚醒", "起床", "洗漱", "早八", "教室", "上课",
    "吃早饭", "吃早餐", "早呀", "早安", "出门了", "到学校",
)
_MORNING_WAKE_SLEEPING_CUES = (
    "继续睡", "接着睡", "闭眼睡", "闭眼睛睡", "再眯会", "再睡会",
    "睡回笼觉", "准备睡", "去睡了", "晚安",
    "还没起", "没起床", "还没醒", "没睡醒", "不想起",
)


def _parse_iso_dt(raw, *, fallback_tz=None):
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None and fallback_tz is not None:
        parsed = parsed.replace(tzinfo=fallback_tz)
    return parsed


def _sanitize_error_detail(error: BaseException, *, limit: int = _ERROR_DETAIL_MAX_CHARS) -> str:
    detail = " ".join(redact_text(str(error)).split())
    if not detail:
        return "none"
    return detail[:limit]


class CoreReplyObservations:
    def __init__(self, session):
        self.session = session
        self.owner = NativeConversationObservations(session.application.messages)
        from .core_reply_media import bind_native_quoted_image_sources
        self._quoted_image_guard = bind_native_quoted_image_sources(session.application)
        self._pending = set()
        self._tails = {}
        self._intervention_latest = {}
        self._intervention_locks = {}
        self._intervention_tasks = set()
        self._latest_state_delta = {}
        self._deferred_inputs = {}
        self._closed = False

    def _schedule(self, work, *, context_key=None, before=None):
        if self._closed:
            return None

        preceding = self._tails.get(context_key) if context_key is not None else None

        async def record():
            try:
                for prior in (preceding, before):
                    if prior is not None:
                        await asyncio.shield(prior)
                return await asyncio.to_thread(work)
            except Exception as error:
                logger.warning(
                    "[CompanionV2] 核心聊天后台观察失败 error_type=%s code=%s detail=%s",
                    type(error).__name__,
                    getattr(error, "code", "unavailable"),
                    _sanitize_error_detail(error),
                )
                return None
            finally:
                current = asyncio.current_task()
                if current is not None:
                    self._pending.discard(current)
                    if context_key is not None and self._tails.get(context_key) is current:
                        self._tails.pop(context_key, None)

        task = asyncio.create_task(record(), name="companion-v2-native-observation")
        self._pending.add(task)
        task.add_done_callback(self._pending.discard)
        if context_key is not None:
            self._tails[context_key] = task
            def release(done):
                if self._tails.get(context_key) is done:
                    self._tails.pop(context_key, None)
            task.add_done_callback(release)
        return task

    def submit(self, work):
        """Schedule local telemetry work with the same shutdown drain as sources."""
        return self._schedule(work)

    def input(self, context, native_input, *, turn_id, expression_signal_ids=()):
        from companion_v2.conversation.native_turns import begin_inflight_turn
        begin_inflight_turn(self.session.runtime, context.key, turn_id, role_owner=context)
        if len(self._deferred_inputs) >= 512:
            oldest = next(iter(self._deferred_inputs), None)
            if oldest is not None:
                self._deferred_inputs.pop(oldest, None)
        self._deferred_inputs[turn_id] = {
            "context": context,
            "event_id": native_input.event_id,
            "text": native_input.text,
            "at": native_input.at,
            "feedback_done": False,
            "stale_done": False,
        }
        intervention_ticket = None
        if context.scope.kind is ScopeKind.PRIVATE and native_input.text.strip():
            intervention_ticket = object()
            self._intervention_latest[context.key] = intervention_ticket
            note_input = getattr(self.session.application.state_maintenance, "note_input", None)
            if callable(note_input):
                note_input(context, native_input.event_id)

        def record():
            self.session.authorize(context)
            reference = self.owner.capture_input(context, native_input, turn_id=turn_id)
            if expression_signal_ids:
                from companion_v2.execution.models import digest, stamp
                from companion_v2.expression.feedback import stage_injection
                expression = self.session.application.messages.expression_style_context
                try:
                    with self.session.runtime.transaction() as connection:
                        stage_key = "astrbot.core-expression-stage." + digest(turn_id)
                        if connection.execute("SELECT 1 FROM runtime_metadata WHERE key = ?", (stage_key,)).fetchone() is None:
                            stage_injection(self.session.runtime, batch_id=turn_id,
                                owner_key=digest(expression.catalog.role_owner(context)), scope_key=digest(context.scope),
                                signal_ids=expression_signal_ids, at=native_input.at)
                            connection.execute(
                                "INSERT INTO runtime_metadata VALUES (?, ?)",
                                (stage_key, stamp(native_input.at)),
                            )
                except Exception as error:
                    logger.warning("[CompanionV2] 核心表达注入观察降级 error_type=%s", type(error).__name__)
            return reference

        pending = self._schedule(record, context_key=context.key)
        if pending is not None:
            def observed(done):
                if done.cancelled() or done.exception() is not None or done.result() is None:
                    return
                self.session.application.notify()
                semantic = getattr(self.session.application.tools, "semantic", None)
                schedule = getattr(semantic, "schedule_native_input", None)
                if callable(schedule):
                    try:
                        schedule(context, turn_id)
                    except Exception as error:
                        logger.warning("[CompanionV2] 核心聊天语义观察调度降级 error_type=%s", type(error).__name__)
                if (intervention_ticket is not None
                        and self._intervention_latest.get(context.key) is intervention_ticket):
                    self._queue_intervention(context, intervention_ticket)
            pending.add_done_callback(observed)
        return pending

    def _queue_intervention(self, context, ticket, *, delay=INTERVENTION_DEBOUNCE_SECONDS):
        if self._closed or context.scope.kind is not ScopeKind.PRIVATE:
            return None

        async def observe():
            try:
                await asyncio.sleep(delay)
                lock = self._intervention_locks.setdefault(context.key, asyncio.Lock())
                async with lock:
                    if self._closed or self._intervention_latest.get(context.key) is not ticket:
                        return
                    await self._classify_intervention(context, ticket)
            except asyncio.CancelledError:
                raise
            except Exception as error:
                logger.warning("[CompanionV2] 私聊干预复核降级 error_type=%s", type(error).__name__)
            finally:
                current = asyncio.current_task()
                if current is not None:
                    self._intervention_tasks.discard(current)
                    self._pending.discard(current)

        task = asyncio.create_task(observe(), name="companion-v2-role-intervention")
        self._intervention_tasks.add(task)
        self._pending.add(task)
        task.add_done_callback(self._intervention_tasks.discard)
        task.add_done_callback(self._pending.discard)
        return task

    def _intervention_inputs(self, context, at):
        from companion_v2.conversation.native_history import dialogue

        messages = dialogue(self.session.application.messages, context, at,
                            start=stamp(at - INTERVENTION_INPUT_WINDOW), end=stamp(at),
                            limit=16, max_chars=8000)
        text = "\n".join(f"{item['speaker']}: {item['text']}" for item in messages)
        return messages, text

    def _intervention_material(self, context, capabilities, at):
        if CALENDAR_INTERVENTION not in capabilities:
            return {}
        try:
            inventory = self.session.application.calendar.inventory(context, limit=30)
        except Exception:
            return {"calendar_unavailable": True}
        plans = []
        for item in inventory.get("items", ()):
            if item.get("kind") != "role_plan" or item.get("state") != "accepted":
                continue
            plans.append({name: item.get(name) for name in (
                "id", "revision", "title", "detail", "schedule", "duration_minutes", "exceptions")})
            if len(plans) >= 12:
                break
        return {"role_plans": plans, "partial": bool(inventory.get("next_cursor") or inventory.get("skipped"))}

    def _resting(self, context, at):
        from companion_v2.role_work.life import rest_gate
        settings = rest_gate.read_settings(self.session.runtime, context)
        return rest_gate.sleep_context(self.session.runtime, context, now=at, settings=settings)["resting"]

    async def _classify_intervention(self, context, ticket):
        app = self.session.application
        binding = app.state_maintenance.bindings.get(context.key)
        if binding is None or binding[0] != context:
            return
        await asyncio.to_thread(self.session.authorize, context)
        if binding[2] is not None:
            await binding[2](context.scope, context.role_binding, binding[1])
        at = self.session.now()
        capabilities = await asyncio.to_thread(authorized_capabilities, app.tasks, context, at=at)
        domains = {name for capability, name in ((STATE_INTERVENTION, "state"),
            (CALENDAR_INTERVENTION, "calendar")) if capability in capabilities}
        state_settings = app.role_state.settings(context)[0]
        if not state_settings.get("enabled"):
            domains.discard("state")
        if not state_settings.get("calendar_enabled"):
            domains.discard("calendar")
        saved_delta = self._latest_state_delta.get(context.key)
        current_epoch = getattr(app.state_maintenance, "_input_epochs", {}).get(context.key, 0)
        if saved_delta is not None and saved_delta[0] == current_epoch and saved_delta[1] is False:
            domains.discard("state")
        if not domains:
            return
        resting = await asyncio.to_thread(self._resting, context, at)
        if resting and REST_WAKE_INTERVENTION not in capabilities:
            return

        for _ in range(60):
            if self._closed or self._intervention_latest.get(context.key) is not ticket:
                return
            if not await asyncio.to_thread(app.state_maintenance.foreground_busy, context):
                break
            await asyncio.sleep(0.5)
        else:
            return

        try:
            messages, user_text = await asyncio.to_thread(self._intervention_inputs, context, self.session.now())
        except Exception:
            return
        if not messages or not user_text:
            return
        if self._closed or self._intervention_latest.get(context.key) is not ticket:
            return
        input_epoch = app.state_maintenance._input_epochs.get(context.key, 0)
        request_id = "role-intervention-" + digest(
            [(item["observation_id"], item["content_hash"]) for item in messages])
        intervention_material = await asyncio.to_thread(
            self._intervention_material, context, capabilities, self.session.now())
        if (self._closed or self._intervention_latest.get(context.key) is not ticket
                or app.state_maintenance._input_epochs.get(context.key, 0) != input_epoch):
            return
        facts = {"scope_kind": "private", "user_text": user_text,
            "conversation": messages, "assistant_reply_returned": any(
                item["speaker"] == "assistant" for item in messages),
            "allowed_domains": sorted(domains),
            "resting": resting, "rest_wake_allowed": REST_WAKE_INTERVENTION in capabilities,
            "intervention_material": intervention_material}
        resolver = getattr(app, "laya_decision_resolver", None)
        service = resolver(context) if callable(resolver) else None
        if service is None or not callable(getattr(service, "classify_intervention", None)):
            return
        set_trace = getattr(service, "set_trace", None)
        if callable(set_trace):
            set_trace(event_ref=request_id, source="role_intervention")
        try:
            result = await service.classify_intervention(facts)
        except Exception as error:
            logger.info("[CompanionV2] 私聊干预分类未采用 reason=%s",
                        getattr(error, "code", type(error).__name__))
            return
        if (self._closed or self._intervention_latest.get(context.key) is not ticket
                or not isinstance(result, dict) or result.get("status") != "ok"):
            return

        current_at = self.session.now()
        current_capabilities = await asyncio.to_thread(
            authorized_capabilities, app.tasks, context, at=current_at)
        current_domains = {name for capability, name in ((STATE_INTERVENTION, "state"),
            (CALENDAR_INTERVENTION, "calendar")) if capability in current_capabilities}
        current_domains.intersection_update(domains)
        if not current_domains:
            return
        if await asyncio.to_thread(self._resting, context, current_at):
            if REST_WAKE_INTERVENTION not in current_capabilities:
                return
        if await asyncio.to_thread(app.state_maintenance.foreground_busy, context):
            return
        binding = app.state_maintenance.bindings.get(context.key)
        if binding is None or binding[0] != context:
            return
        await asyncio.to_thread(self.session.authorize, context)
        if binding[2] is not None:
            await binding[2](context.scope, context.role_binding, binding[1])
        current_settings = app.role_state.settings(context)[0]
        if not current_settings.get("enabled"):
            current_domains.discard("state")
        if not current_settings.get("calendar_enabled"):
            current_domains.discard("calendar")
        if (self._closed or self._intervention_latest.get(context.key) is not ticket
                or app.state_maintenance._input_epochs.get(context.key, 0) != input_epoch):
            return
        choice = result.get("intervention_need")
        requested = ({"state", "calendar"} if choice == "both" else
                     {choice} if choice in {"state", "calendar"} else set())
        selected = requested & current_domains
        if not selected:
            return

        if selected == {"state", "calendar"}:
            from companion_v2.role_work.combined_intervention import execute_both_interventions
            outcomes = await execute_both_interventions(
                app, context, binding[1], request_id, expected_input_epoch=input_epoch,
            )
        else:
            jobs = []
            if "state" in selected:
                jobs.append(app.state_maintenance.run(context, binding[1], request_id + ":state",
                    intervention=True, expected_input_epoch=input_epoch))
            if "calendar" in selected:
                jobs.append(app.calendar_planning.run_intervention(context, binding[1], request_id + ":calendar",
                    expected_input_epoch=input_epoch))
            outcomes = await asyncio.gather(*jobs, return_exceptions=True)
        for outcome in outcomes:
            if isinstance(outcome, BaseException):
                logger.info("[CompanionV2] 获授权的角色内容更新未完成 error_type=%s",
                            type(outcome).__name__)
        app.notify()

    def _apply_deferred_feedback_sync(self, prepared, *, trailing_meta=None):
        """Consume deferred style and sticker feedback post-LLM or on suppressed turns."""
        if not isinstance(prepared, dict):
            return
        context = prepared.get("context")
        if context is None:
            return
        turn_id = prepared.get("turn_id")
        entry = self._deferred_inputs.get(turn_id) if turn_id is not None else None
        if prepared.get("_user_feedback_finalized") or (entry is not None and entry.get("feedback_done")):
            return
        prepared["_user_feedback_finalized"] = True
        if entry is not None:
            entry["feedback_done"] = True
        native_input = prepared.get("native_input")
        user_text = (
            entry["text"] if entry is not None
            else getattr(native_input, "text", None) if native_input is not None
            else prepared.get("text", "")
        ) or ""
        user_at = (
            entry["at"] if entry is not None
            else getattr(native_input, "at", None) if native_input is not None
            else self.session.now()
        )
        event_id = str(
            (entry["event_id"] if entry is not None else None)
            or prepared.get("event_id")
            or turn_id
            or ""
        )
        meta_source = trailing_meta if trailing_meta is not None else prepared.get("trailing_meta")
        if meta_source is not None and not isinstance(meta_source, dict):
            meta_present = bool(getattr(meta_source, "present", False))
            user_feedback = getattr(meta_source, "user_feedback", None)
        elif isinstance(meta_source, dict):
            meta_present = True
            user_feedback = meta_source.get("user_feedback")
        else:
            meta_present = False
            user_feedback = None
        authoritative = {"evaluated": True, "user_feedback": user_feedback} if meta_present else None
        has_signal_input = bool(isinstance(user_text, str) and user_text.strip()) or user_feedback is not None
        if not has_signal_input:
            return
        app = self.session.application
        expression = getattr(getattr(app, "messages", None), "expression_style_context", None)
        if expression is not None:
            try:
                with self.session.runtime.transaction() as connection:
                    expression.consume_feedback(
                        connection,
                        context=context,
                        text=user_text,
                        received_at=user_at,
                        authoritative_feedback=authoritative,
                    )
            except Exception as error:
                logger.warning("[CompanionV2] 核心表达延迟反馈处理降级 error_type=%s", type(error).__name__)
        semantic = getattr(app, "semantics", None) or getattr(getattr(app, "tools", None), "semantic", None)
        prefs = getattr(semantic, "reaction_preferences", None)
        if prefs is not None:
            try:
                observe_fb = getattr(prefs, "observe_native_feedback", None)
                if callable(observe_fb):
                    observe_fb(
                        context,
                        event_id=event_id,
                        text=user_text,
                        at=user_at,
                        authoritative_feedback=authoritative,
                    )
                elif user_feedback is not None and callable(getattr(prefs, "apply_authoritative_feedback", None)):
                    prefs.apply_authoritative_feedback(
                        context,
                        event_key=event_id,
                        user_feedback=user_feedback,
                        at=user_at,
                    )
            except Exception as error:
                logger.warning("[CompanionV2] 表情偏好延迟反馈处理降级 error_type=%s", type(error).__name__)

    def finalize_feedback(self, prepared, *, trailing_meta=None):
        """Schedule post-LLM deferred feedback strictly in per-context observation order."""
        if not isinstance(prepared, dict):
            return None
        context = prepared.get("context")
        if context is None or prepared.get("_user_feedback_scheduled"):
            return None
        prepared["_user_feedback_scheduled"] = True

        def record():
            self._apply_deferred_feedback_sync(prepared, trailing_meta=trailing_meta)
            return True

        return self._schedule(record, context_key=context.key, before=prepared.get("native_source_future"))

    def _maybe_wake_from_morning_reply(self, context, assistant_text, now) -> bool:
        """Bounded morning private-chat wake-up when an active night sleep lags real wake-up.

        All four guardrails must hold simultaneously:
        (a) live ``body_clock`` shows ``state == "sleeping"`` with ``kind == "night"``
            and valid ``started_at`` / ``planned_wake_at``;
        (b) slept duration >= 180 minutes AND (local time in 05:30..11:59 OR
            within 90 minutes of ``planned_wake_at``);
        (c) ``assistant_text`` carries clear awake/morning activity cues without
            sleeping/back-to-sleep cues;
        (d) ends the active night sleep and immediately schedules wake state refresh.
        """
        if (context is None
                or getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE):
            return False
        if not isinstance(assistant_text, str) or not assistant_text.strip():
            return False
        from companion_v2.conversation.text_processing import strip_internal_expression_protocol
        cleaned = " ".join(strip_internal_expression_protocol(assistant_text).split())
        if not cleaned:
            return False
        if any(cue in cleaned for cue in _MORNING_WAKE_SLEEPING_CUES):
            return False
        if not any(cue in cleaned for cue in _MORNING_WAKE_AWAKE_CUES):
            return False
        app = getattr(self.session, "application", None)
        body_clock = getattr(getattr(app, "role_state", None), "body_clock", None)
        if body_clock is None:
            return False
        try:
            sleep = body_clock.read(context, now=now)
        except Exception:
            return False
        if not isinstance(sleep, dict):
            return False
        sleep_kind = sleep.get("kind") if "kind" in sleep else sleep.get("sleep_kind")
        if sleep.get("state") != "sleeping" or sleep_kind != "night":
            return False
        started_at = _parse_iso_dt(sleep.get("started_at"), fallback_tz=now.tzinfo)
        planned_wake_at = _parse_iso_dt(sleep.get("planned_wake_at"), fallback_tz=now.tzinfo)
        if started_at is None or planned_wake_at is None:
            return False
        elapsed_minutes = (now - started_at).total_seconds() / 60.0
        raw_slept = sleep.get("slept_minutes")
        if isinstance(raw_slept, (int, float)) and not isinstance(raw_slept, bool):
            slept_minutes = min(elapsed_minutes, float(raw_slept))
        else:
            slept_minutes = elapsed_minutes
        if slept_minutes < _MORNING_WAKE_MIN_SLEPT_MINUTES:
            return False
        tz_name = str(sleep.get("timezone") or "").strip() or "Asia/Shanghai"
        try:
            zone = ZoneInfo(tz_name)
        except (ZoneInfoNotFoundError, ValueError, KeyError):
            zone = now.tzinfo
        local_now = now.astimezone(zone) if zone is not None else now
        in_morning_window = (
            5 <= local_now.hour <= 11
            and (local_now.hour > 5 or local_now.minute >= 30)
        )
        near_planned_wake = (planned_wake_at - now) <= timedelta(minutes=_MORNING_WAKE_APPROACH_MINUTES)
        if not (in_morning_window or near_planned_wake):
            return False

        woke = False
        life_runtime = getattr(app, "life_runtime", None)
        direct_wake = getattr(life_runtime, "wake", None)
        if callable(direct_wake):
            try:
                direct_wake(context, reason="morning_dialogue_wake")
                woke = True
            except TypeError:
                woke = False
        if not woke:
            active_sleeps = body_clock.active(context, "sleep")
            target = next(
                (
                    item for item in active_sleeps
                    if getattr(item, "work", None) is not None
                    and item.work.kind == "sleep"
                    and (item.sleep is None or item.sleep.kind == "night")
                ),
                None,
            )
            if target is None or now <= target.started_at:
                return False
            op_id = "morning-dialogue-wake-" + digest([target.activity_id, target.revision])
            routines = getattr(life_runtime, "routines", None)
            routine = None
            if isinstance(routines, dict):
                routine = routines.get(target.work.context_key) or routines.get(context.key)
            app_now_fn = getattr(app, "now", None)
            app_now = app_now_fn() if callable(app_now_fn) else None
            if (routine is not None
                    and getattr(routine, "instruction", None) is not None
                    and app_now is not None
                    and abs((app_now - now).total_seconds()) <= 5
                    and app_now > target.started_at):
                try:
                    routine.wake(
                        target.activity_id,
                        expected_revision=target.revision,
                        operation_id=op_id,
                    )
                    woke = True
                except Exception:
                    woke = False
            if not woke:
                body_clock.finish(
                    context,
                    target,
                    operation_id=op_id,
                    observed_at=now,
                    checkpoint="早晨私聊确认已醒来，提前结束夜间睡眠",
                )
                notify = getattr(app, "notify", None)
                if callable(notify):
                    notify()
                woke = True
        if woke:
            sm = getattr(app, "state_maintenance", None)
            schedule_wake = getattr(sm, "schedule_wake_refresh", None)
            if callable(schedule_wake):
                schedule_wake(context, now)
            logger.info(
                "[CompanionV2] 早晨私聊确认角色已醒，结束夜间睡眠并立即安排状态刷新 context=%s slept_min=%.0f",
                context.key[:12],
                slept_minutes,
            )
        return woke

    def output(self, prepared, text, *, state="output_observed"):
        context, at = prepared["context"], self.session.now()
        trailing_meta = prepared.get("trailing_meta")
        state_delta = trailing_meta.get("state_delta") if isinstance(trailing_meta, dict) else None
        life_lease = trailing_meta.get("life_lease") if isinstance(trailing_meta, dict) else None
        if isinstance(state_delta, dict) and type(state_delta.get("needs_maintain")) is bool:
            epochs = getattr(getattr(self.session.application, "state_maintenance", None), "_input_epochs", None)
            epoch = epochs.get(context.key, 0) if isinstance(epochs, dict) else 0
            self._latest_state_delta[context.key] = (epoch, state_delta["needs_maintain"])
        should_finalize_feedback = not prepared.get("_user_feedback_scheduled")
        if should_finalize_feedback:
            prepared["_user_feedback_scheduled"] = True
        should_apply_lease = (state == "send_returned" and isinstance(life_lease, dict)
                              and not prepared.get("_life_lease_applied"))
        if should_apply_lease:
            prepared["_life_lease_applied"] = True
        trailing_meta_active = (
            prepared.get("trailing_meta_enabled")
            if type(prepared.get("trailing_meta_enabled")) is bool
            else bool(getattr(getattr(self.session.application, "messages", None), "trailing_meta_active", True))
        )

        def record():
            self.session.authorize(context)
            if should_finalize_feedback:
                self._apply_deferred_feedback_sync(prepared)
            reference = self.owner.capture_output(context, turn_id=prepared["turn_id"], event_id=prepared["event_id"],
                                                  text=text, at=at, state=state)
            if should_apply_lease:
                try:
                    from companion_v2.role_work.state.continuity import apply_life_lease
                    lease_result = apply_life_lease(
                        self.session.runtime, context, life_lease, at=at,
                    )
                    if isinstance(lease_result, dict) and lease_result.get("done") is True:
                        mark_cont = getattr(self.session.application.state_maintenance, "mark_continuity_changed", None)
                        if callable(mark_cont):
                            mark_cont(context, at=at, reason="life_lease_released")
                except Exception as error:
                    logger.debug("[CompanionV2] 活动租约写入跳过 error_type=%s", type(error).__name__)
            if state == "send_returned" and context.scope.kind is ScopeKind.PRIVATE:
                if isinstance(text, str) and text.strip():
                    try:
                        from companion_v2.role_work.state.continuity import record_self_utterance
                        record_self_utterance(
                            self.session.runtime, context, text, at=at, scope_kind="private",
                        )
                    except Exception as error:
                        logger.debug("[CompanionV2] 私聊自述缓冲写入跳过 error_type=%s", type(error).__name__)
                    try:
                        self._maybe_wake_from_morning_reply(context, text, at)
                    except Exception as error:
                        logger.debug("[CompanionV2] 早晨私聊唤醒检查跳过 error_type=%s", type(error).__name__)
                entry = self._deferred_inputs.get(prepared.get("turn_id"))
                if entry is not None:
                    entry["stale_done"] = True
                native_input = prepared.get("native_input")
                user_text = (
                    entry["text"] if entry is not None
                    else getattr(native_input, "text", None) if native_input is not None
                    else prepared.get("text", "")
                ) or ""
                combined_text = "\n".join(
                    part for part in (user_text, text)
                    if isinstance(part, str) and part.strip()
                )
                if combined_text or isinstance(state_delta, dict):
                    mark_stale = getattr(self.session.application.state_maintenance, "mark_dialogue_stale", None)
                    if callable(mark_stale):
                        turn_bundle = prepared.get("laya_turn_bundle") or prepared.get("turn_intent_bundle")
                        try:
                            try:
                                mark_stale(
                                    context,
                                    text=combined_text,
                                    source="dialogue",
                                    at=at,
                                    state_delta=state_delta,
                                    turn_intent_bundle=turn_bundle,
                                )
                            except TypeError:
                                try:
                                    mark_stale(context, text=combined_text, source="dialogue", at=at, state_delta=state_delta)
                                except TypeError:
                                    mark_stale(context, text=combined_text, source="dialogue", at=at)
                        except Exception as error:
                            logger.debug("[CompanionV2] 私聊回复状态刷新标记跳过 error_type=%s", type(error).__name__)
            return reference

        pending = self._schedule(record, context_key=context.key, before=prepared.get("native_source_future"))
        if pending is not None:
            def observed(done):
                if done.cancelled() or done.exception() is not None:
                    return
                self.session.application.notify()
                if (state == "send_returned" and not trailing_meta_active
                        and not isinstance(life_lease, dict) and not self._closed
                        and isinstance(text, str) and text.strip()):
                    wakeup = getattr(
                        getattr(self.session.application, "state_maintenance", None),
                        "maybe_laya_semantic_wakeup", None,
                    )
                    if callable(wakeup):
                        async def _run_wakeup():
                            try:
                                await wakeup(context, text=text, at=at, trailing_meta_enabled=False)
                            except Exception:
                                pass
                        try:
                            task = asyncio.create_task(_run_wakeup(), name="companion-v2-laya-continuity-wakeup")
                            self._pending.add(task)
                            task.add_done_callback(self._pending.discard)
                        except RuntimeError:
                            pass
            pending.add_done_callback(observed)
        return pending

    def phase(self, prepared, state):
        context, at = prepared["context"], self.session.now()

        def record():
            try:
                self.session.authorize(context)
                if state in ("completed", "failed", "absorbed"):
                    entry = self._deferred_inputs.pop(prepared.get("turn_id"), None)
                    if entry is not None and not entry.get("feedback_done") and not prepared.get("_user_feedback_scheduled"):
                        prepared["_user_feedback_scheduled"] = True
                        self._apply_deferred_feedback_sync(prepared)
                    if (state == "completed" and entry is not None and not entry.get("stale_done")
                            and context.scope.kind is ScopeKind.PRIVATE):
                        trailing_meta = prepared.get("trailing_meta")
                        state_delta = trailing_meta.get("state_delta") if isinstance(trailing_meta, dict) else None
                        user_text = entry.get("text", "")
                        if (isinstance(user_text, str) and user_text.strip()) or isinstance(state_delta, dict):
                            mark_stale = getattr(self.session.application.state_maintenance, "mark_dialogue_stale", None)
                            if callable(mark_stale):
                                turn_bundle = prepared.get("laya_turn_bundle") or prepared.get("turn_intent_bundle")
                                try:
                                    try:
                                        mark_stale(
                                            context,
                                            text=user_text,
                                            source="dialogue",
                                            at=entry["at"],
                                            state_delta=state_delta,
                                            turn_intent_bundle=turn_bundle,
                                        )
                                    except TypeError:
                                        try:
                                            mark_stale(context, text=user_text, source="dialogue", at=entry["at"],
                                                       state_delta=state_delta)
                                        except TypeError:
                                            mark_stale(context, text=user_text, source="dialogue", at=entry["at"])
                                except Exception as error:
                                    logger.debug("[CompanionV2] 静默轮次状态刷新标记跳过 error_type=%s", type(error).__name__)
                from companion_v2.conversation.native_turns import NativeConversationTurns
                NativeConversationTurns(self.session.runtime).mark(prepared, state, at=at)
            finally:
                if state in ("completed", "failed", "absorbed"):
                    from companion_v2.conversation.native_turns import end_inflight_turn
                    end_inflight_turn(self.session.runtime, context.key, prepared.get("turn_id"), role_owner=context)

        pending = self._schedule(record, context_key=context.key)
        if pending is not None:
            def phase_observed(done):
                if done.cancelled() or done.exception() is not None:
                    return
                self.session.application.notify()
                if (state == "completed"
                        and context.scope.kind is ScopeKind.PRIVATE
                        and self._intervention_latest.get(context.key) is not None):
                    ticket = object()
                    self._intervention_latest[context.key] = ticket
                    self._queue_intervention(context, ticket, delay=INTERVENTION_POST_REPLY_COALESCE_SECONDS)
            pending.add_done_callback(phase_observed)
        elif state in ("completed", "failed", "absorbed"):
            from companion_v2.conversation.native_turns import end_inflight_turn
            end_inflight_turn(self.session.runtime, context.key, prepared.get("turn_id"), role_owner=context)
        return pending

    def media(self, event, prepared, *, collection_only=False):
        """Capture direct native images after admission; generation never awaits it."""
        if self._closed:
            return None
        context = prepared["context"]
        if collection_only:
            semantic = getattr(self.session.application.tools, "semantic", None)
            if semantic is None or not semantic.reaction_collection_allowed(context, prepared["turn_id"]):
                return None
        from .core_reply_media import capture_native_input_images, frozen_image_locators
        locators = frozen_image_locators(event)
        if not locators:
            return None

        async def capture():
            try:
                image_event = await capture_native_input_images(self.session.application, prepared, locators,
                    authorize=lambda: self.session.authorize(context))
                if image_event is not None:
                    semantic = getattr(self.session.application.tools, "semantic", None)
                    schedule = getattr(semantic, "schedule_native_reaction_collection", None)
                    if callable(schedule):
                        schedule(context, prepared["turn_id"], image_event)
                    self.session.application.notify()
                return image_event
            except Exception as error:
                logger.warning("[CompanionV2] 核心媒体后台观察降级 error_type=%s code=%s",
                               type(error).__name__, getattr(error, "code", "unavailable"))
                return None
            finally:
                current = asyncio.current_task()
                if current is not None:
                    self._pending.discard(current)

        task = asyncio.create_task(capture(), name="companion-v2-native-media-observation")
        self._pending.add(task)
        task.add_done_callback(self._pending.discard)
        return task

    async def close(self):
        self._closed = True
        for task in tuple(self._intervention_tasks):
            task.cancel()
        # Thread-backed SQLite writes must finish before the application's data
        # root closes. Cancelling an asyncio wrapper would leave its thread live.
        if self._pending:
            await asyncio.gather(*tuple(self._pending), return_exceptions=True)
        from companion_v2.conversation.native_turns import NativeConversationTurns
        await asyncio.to_thread(lambda: NativeConversationTurns(self.session.runtime).interrupt_open(at=self.session.now()))
        self._quoted_image_guard.close()
