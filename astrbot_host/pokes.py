"""Handle authenticated OneBot poke notices on their original native route."""

import asyncio
import json
import logging
import re
import weakref
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from companion_v2.adapters.astrbot.native import NativeConversationInput, account_number
from companion_v2.capabilities.privacy import is_core
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.conversation.group_observation import parse_moment
from companion_v2.conversation.pokes import (
    DEFAULT_POKE_PACING_MAX_MS,
    DEFAULT_POKE_PACING_MIN_MS,
    POKE_ACTIONS,
    POKE_BACK_INTENSITIES,
    PokeDecision,
    SuperPokeRateLimiter,
    sample_poke_pacing_seconds,
)
from companion_v2.conversation.quotes.models import message_number
from companion_v2.conversation.reset import boundary as reset_boundary
from companion_v2.execution.models import TaskError, digest, require, stamp
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind, ScopeRef
from companion_v2.identity_policy.group_audience import group_audience
from companion_v2.identity_policy.personas import ConversationRoute
from companion_v2.storage.repositories import InboxRepository

from .recalls import authenticate_notice_route, is_notice_event


CONSUMER = "conversation.native_poke.v1"
POKE_REPLIES_PREFIX = "conversation.group_poke_replies.v1:"
POKE_WATERMARK_PREFIX = "conversation.group_poke_watermark.v1:"
CONTEXT_WINDOW_SECONDS = 90
MAX_POKE_REPLIES = 32
MAX_WATERMARK_IDS = 32
CONFLICT_LOOKBACK_SECONDS = 2
INFLIGHT_CONFLICT_WINDOW_SECONDS = 15
RECENT_POKE_WINDOW_SECONDS = 600
RECENT_ATMOSPHERE_WINDOW_SECONDS = 180
MAX_RECENT_ATMOSPHERE_CHARS = 300
MAX_RECENT_POKE_SCOPES = 128
LAYA_POKE_TIMEOUT_SECONDS = 2.0
LLM_POKE_GATE_TIMEOUT_SECONDS = 8.0
ONEBOT_ACTION_TIMEOUT_SECONDS = 10.0
_LIGHT_POKE_TASK_KINDS = (
    "conversation.poke_reply",
    "role.expression.review",
    "proactive.judge",
    "conversation.reply",
)
_JSON_OBJECT_RE = re.compile(r"\{[^{}]*\}", re.DOTALL)
logger = logging.getLogger(__name__)


def is_poke_notice(event):
    raw = getattr(getattr(event, "message_obj", None), "raw_message", None)
    return (is_notice_event(event) and raw.get("notice_type") == "notify"
            and raw.get("sub_type") == "poke")


def capture_poke(controller, event):
    if not is_poke_notice(event):
        return None
    raw = event.message_obj.raw_message
    kind = ScopeKind.GROUP if raw.get("group_id") is not None else ScopeKind.PRIVATE
    route = authenticate_notice_route(controller, event, kind)
    if route is None:
        return None
    if account_number(raw.get("target_id")) != route.login or route.sender == route.login:
        return None
    happened_at = raw.get("time")
    if type(happened_at) is not int or happened_at <= 0:
        raise TaskError("host_poke_invalid", "poke notice has no stable native event time")
    return route, happened_at


async def _authorize(controller, route, observed_at):
    session, settings = controller.session, controller.settings
    if hasattr(settings, "targets"):
        targets = settings.group_targets if route.kind is ScopeKind.GROUP else settings.targets
        target = (settings.group_target(route.platform_id, route.login, route.peer)
                  if route.kind is ScopeKind.GROUP
                  else settings.private_target(route.platform_id, route.login, route.peer))
        if target is None:
            raise TaskError("host_poke_route_changed", "poke target is no longer configured")
        if route.kind is ScopeKind.GROUP:
            # 正式版没有"预览/群投递授权"这两道闸：目标认得出来就能回。
            controller.authority.group_delivery.access(target)
            bridge = session.bridge.groups
            account = bridge.accounts[(route.platform_id, route.login)]
            conversation_id, role, instruction = await bridge._role(account, route.session_id)
            scope = ScopeRef(session.runtime.installation_id, route.platform_id, ScopeKind.GROUP, route.peer,
                             route.bot_id, route.login, conversation_id, route.session_id)
            actor = controller.authority.ensure_actor(target, route.sender)
            captured = NativeConversationInput("poke-" + digest([route.platform_id, route.login, route.peer,
                route.sender, observed_at]), controller.authority.principal(target, route.sender),
                ConversationRoute(scope, group_id=route.peer), group_audience(scope, actor.subject), "",
                observed_at, role, instruction)
            context = controller.authority.groups.select(target, captured)
            await bridge.verify_role(scope, context.role_binding, instruction)
        else:
            context, instruction = await session.synchronize(target)
            if (context.scope.kind is not route.kind
                    or (context.scope.platform, context.scope.account_id, context.scope.bot_id,
                        context.scope.native_scope_id)
                    != (route.platform_id, route.login, route.bot_id, route.peer)
                    or context.actor.principal.native_account_id != route.sender):
                raise TaskError("host_poke_route_changed", "poke target no longer matches its authenticated scope")
        session.authorize(context)
    else:
        session.require_delivery_authorization()
        context = session.profile.target
        scope = context.scope
        if (scope.kind is not route.kind
                or (scope.platform, scope.account_id, scope.bot_id, scope.native_scope_id)
                != (route.platform_id, route.login, route.bot_id, route.peer)
                or context.actor.principal.native_account_id != route.sender):
            raise TaskError("host_poke_route_changed", "poke target no longer matches the pinned scope")
        require(session.application.tasks.check_context_access(
            context, action="conversation.reply", observed_at=controller.now()))
        instruction = await session.bridge.verify_role(scope, context.role_binding)
    return context, instruction


def _transport(controller, route):
    client = route.client
    api = client._api._wsr_api
    if (type(api) is not controller.native_types.reverse_api or api._api_clients is not client._wsr_api_clients
            or not client._wsr_api_clients.get(route.login)):
        raise TaskError("host_poke_transport_changed", "native reverse-WebSocket account is unavailable")
    return api


async def _dispatch_guard(controller, event, captured):
    route, happened_at = captured
    await _authorize(controller, route, datetime.fromtimestamp(happened_at, timezone.utc))
    if capture_poke(controller, event) != captured:
        raise TaskError("host_poke_route_changed", "poke native route changed before dispatch")
    return _transport(controller, route)


def _poker_identity(route, event) -> str:
    """Return a concise, attributable label for whoever sent the poke."""
    message = getattr(event, "message_obj", None)
    raw = getattr(message, "raw_message", None)
    sender_obj = getattr(message, "sender", None)
    candidates = []
    if isinstance(raw, Mapping):
        raw_sender = raw.get("sender")
        if isinstance(raw_sender, Mapping):
            candidates.extend((raw_sender.get("card"), raw_sender.get("nickname")))
        candidates.extend((raw.get("user_card"), raw.get("nickname")))
    if sender_obj is not None:
        candidates.extend((getattr(sender_obj, "card", None), getattr(sender_obj, "nickname", None)))
    get_name = getattr(event, "get_sender_name", None)
    if callable(get_name):
        try:
            candidates.append(get_name())
        except Exception:
            pass
    for value in candidates:
        if isinstance(value, str):
            name = value.strip()[:40]
            if name and name != route.sender:
                return f"{name}({route.sender})"
    return route.sender


def _poke_scope_key(context) -> str:
    scope = context.scope
    return digest([
        scope.installation_id, scope.platform, scope.bot_id, scope.account_id,
        scope.native_scope_id, scope.session_id,
        context.role_binding.role.subject_id, getattr(context.role_binding, "revision", 0),
    ])


def _read_poke_replies(runtime, context) -> list[dict]:
    row = runtime.read_one(
        "SELECT value FROM runtime_metadata WHERE key = ?",
        (POKE_REPLIES_PREFIX + _poke_scope_key(context),),
    )
    if row is None:
        return []
    try:
        saved = json.loads(row["value"])
        items = saved.get("items") if isinstance(saved, dict) else None
        if not isinstance(items, list):
            return []
    except (TypeError, ValueError):
        return []
    reset = reset_boundary(runtime, context.scope)
    if reset is None:
        return [dict(item) for item in items if isinstance(item, dict)]
    return [dict(item) for item in items
            if isinstance(item, dict) and str(item.get("sent_at", "")) > reset["reset_at"]]


def _record_poke_reply(runtime, context, *, text: str, sent_at: datetime, source: str) -> None:
    clean = str(text or "").strip()[:160]
    if not clean:
        return
    key = POKE_REPLIES_PREFIX + _poke_scope_key(context)
    try:
        with runtime.transaction() as connection:
            items = _read_poke_replies(runtime, context)
            items.append({"sent_at": stamp(sent_at), "text": clean, "source": source})
            connection.execute(
                """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                (key, json.dumps({"version": 1, "items": items[-MAX_POKE_REPLIES:]},
                                 ensure_ascii=False, sort_keys=True)),
            )
    except Exception:
        logger.debug("[CompanionV2][poke-context] 记录戳一戳回复流水失败", exc_info=True)


def _read_context_watermark(runtime, context) -> tuple[datetime | None, set[str]]:
    row = runtime.read_one(
        "SELECT value FROM runtime_metadata WHERE key = ?",
        (POKE_WATERMARK_PREFIX + _poke_scope_key(context),),
    )
    if row is None:
        return None, set()
    try:
        saved = json.loads(row["value"])
        if not isinstance(saved, dict):
            return None, set()
        consumed_at = parse_moment(saved.get("consumed_at"))
        reset = reset_boundary(runtime, context.scope)
        if reset is not None and consumed_at is not None and stamp(consumed_at) <= reset["reset_at"]:
            return None, set()
        ids = {str(item) for item in (saved.get("event_ids") or ()) if item}
        return consumed_at, ids
    except (TypeError, ValueError):
        return None, set()


def _write_context_watermark(runtime, context, *, consumed_at: datetime, event_ids: list[str]) -> None:
    key = POKE_WATERMARK_PREFIX + _poke_scope_key(context)
    try:
        with runtime.transaction() as connection:
            prev_at, prev_ids = _read_context_watermark(runtime, context)
            final_at = consumed_at if prev_at is None or consumed_at >= prev_at else prev_at
            merged_ids = list(dict.fromkeys([*prev_ids, *event_ids]))[-MAX_WATERMARK_IDS:]
            connection.execute(
                """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                (key, json.dumps({"version": 1, "consumed_at": stamp(final_at), "event_ids": merged_ids},
                                 ensure_ascii=False, sort_keys=True)),
            )
    except Exception:
        logger.debug("[CompanionV2][poke-context] 更新流B水位失败", exc_info=True)


def _observation_key(item: Mapping) -> str:
    event_id = item.get("event_id")
    if isinstance(event_id, str) and event_id:
        return event_id
    return digest([item.get("speaker_id", ""), item.get("received_at", ""), item.get("text", "")])


def _has_conflicting_core_reply(controller, context, instruction, observed_at: datetime, at: datetime) -> bool:
    """Return True when the main group reply path is active or just answered around this poke."""
    participation = getattr(getattr(controller.session.application, "tools", None),
                            "group_participation", None)
    if participation is None:
        return False
    check = getattr(getattr(participation, "admission", None), "core_reply_conflict", None)
    if not callable(check):
        return False
    try:
        return bool(check(context, instruction, observed_at=observed_at, at=at,
                          inflight_seconds=INFLIGHT_CONFLICT_WINDOW_SECONDS,
                          returned_seconds=CONFLICT_LOOKBACK_SECONDS))
    except Exception:
        logger.debug("[CompanionV2][poke-context] 主群聊回复冲突检测不可用", exc_info=True)
        return False


def _group_context_lock(application, group_key) -> asyncio.Lock:
    locks = getattr(application, "poke_context_locks", None)
    if not isinstance(locks, weakref.WeakValueDictionary):
        locks = weakref.WeakValueDictionary()
        try:
            setattr(application, "poke_context_locks", locks)
        except Exception:
            return asyncio.Lock()
    lock = locks.get(group_key)
    if lock is None:
        lock = asyncio.Lock()
        locks[group_key] = lock
    return lock


def _session_poke_lock(application, session_key) -> asyncio.Lock:
    locks = getattr(application, "poke_session_locks", None)
    if not isinstance(locks, weakref.WeakValueDictionary):
        locks = weakref.WeakValueDictionary()
        try:
            setattr(application, "poke_session_locks", locks)
        except Exception:
            return asyncio.Lock()
    lock = locks.get(session_key)
    if lock is None:
        lock = asyncio.Lock()
        locks[session_key] = lock
    return lock


def _is_private_poke_blacklisted(runtime, event, route, *, at_ts: float) -> bool:
    """Check HarassmentGuard durable blacklist for private pokes."""
    if runtime is None or route.kind is not ScopeKind.PRIVATE:
        return False
    from companion_v2.relationships import harassment

    candidates = []
    origin = str(getattr(event, "unified_msg_origin", "") or "").strip()
    if origin:
        candidates.append(origin)
    session_id = str(getattr(event, "session_id", "") or "").strip()
    if session_id and session_id not in candidates:
        candidates.append(session_id)
    canonical = f"{route.platform_id}:FriendMessage:{route.sender}"
    if canonical not in candidates:
        candidates.append(canonical)
    for scope_key in candidates:
        try:
            if harassment.entry_for(runtime, scope_key, route.sender, at=at_ts) is not None:
                return True
        except Exception:
            continue
    return False


def _spawn_context_stream(controller, route, context, instruction, event_key, happened_at, poker_label):
    """Schedule the bounded context stream B after a configurable delay.

    Stream A stays exactly on the release path.  Stream B never raises: a
    skipped context reply is dropped, and a failed one is logged with its stable
    code, without touching the poke receipt, the stream A outcome, or the native
    acknowledgement. Rapid repeated pokes in the same group coalesce only while
    the earlier task is still in its delay sleep; once a task enters generation
    or delivery it runs to completion and updates the watermark under a
    per-group lock so later pokes never duplicate or abort an in-flight send.
    """
    policy = controller.poke_policy
    if (not policy.context_reply_enabled or route.kind is not ScopeKind.GROUP
            or not 0 <= int(policy.context_delay_seconds) <= 30):
        return
    application = controller.session.application
    pending = getattr(application, "poke_context_pending", None)
    if not isinstance(pending, dict):
        pending = {}
        try:
            setattr(application, "poke_context_pending", pending)
        except Exception:
            pending = None
    group_key = (route.platform_id, route.login, route.peer)
    if pending is not None:
        previous = pending.get(group_key)
        if previous is not None and not previous.done():
            previous.cancel()
            logger.info("[CompanionV2][poke-context] 合并同群连续戳一戳，取消较早等待中的流B group=%s", route.peer)
    logger.info("[CompanionV2][poke-context] 流B 已启动，延迟 %d 秒", policy.context_delay_seconds)
    task = asyncio.create_task(_poke_context_stream(controller, route, context, instruction,
        event_key + ":context", happened_at, policy.context_delay_seconds, poker_label, group_key, pending))
    if pending is not None:
        pending[group_key] = task

        def _cleanup_pending(done_task):
            if pending.get(group_key) is done_task:
                pending.pop(group_key, None)

        task.add_done_callback(_cleanup_pending)
    applications = getattr(application, "poke_context_tasks", None)
    if isinstance(applications, set):
        applications.add(task)
        task.add_done_callback(applications.discard)


def _group_poke_sleep_mute(runtime, context, now):
    from companion_v2.conversation.participation import group_participation_settings
    from companion_v2.role_work.life.rest_gate import group_sleep_mute_decision

    settings = group_participation_settings(runtime, context)
    return group_sleep_mute_decision(runtime, context, now=now,
                                     mute_enabled=settings["sleep_mute_group_enabled"],
                                     allow_wake=settings["sleep_mute_group_allow_wake"])


async def _poke_context_stream(controller, route, context, instruction, event_key, happened_at,
                               delay, poker_label, group_key=None, pending=None):
    try:
        await asyncio.sleep(delay)
        # Detach from the debounce map as soon as the delay finishes so later
        # pokes can never cancel an in-flight model call or platform send.
        if pending is not None and group_key is not None:
            current_task = asyncio.current_task()
            if pending.get(group_key) is current_task:
                pending.pop(group_key, None)
        application = controller.session.application
        key = group_key or (route.platform_id, route.login, route.peer)
        async with _group_context_lock(application, key):
            if (controller._terminated or application.state != "running"
                    or not controller.poke_policy.enabled or not controller.poke_policy.context_reply_enabled):
                return
            observed_at = datetime.fromtimestamp(happened_at, timezone.utc)
            now = controller.now()
            if route.kind is ScopeKind.GROUP:
                sleep_mute = await asyncio.to_thread(_group_poke_sleep_mute, controller.session.runtime, context, now)
                if sleep_mute["muted"]:
                    logger.info(
                        "[CompanionV2][poke-context] 角色睡眠中，群戳一戳流B静默跳过 group=%s source=%s",
                        route.peer, sleep_mute.get("sleep_source") or "sleep",
                    )
                    return
            if _has_conflicting_core_reply(controller, context, instruction, observed_at, now):
                logger.info("[CompanionV2][poke-context] 检测到主群聊回复正在处理或刚完成，跳过流B group=%s", route.peer)
                return
            # Reuse the poke-time context verbatim: the task ledger rejects a
            # re-authorized context whose authority inputs changed during the
            # delay, and re-authenticating here would rebuild exactly that.
            recent_lines, watermark_meta = _bounded_recent_lines(
                controller, context, instruction, now,
                observed_at=observed_at, poker_id=route.sender, poker_label=poker_label,
            )
            if not recent_lines:
                logger.info("[CompanionV2][poke-context] 近期窗口内无未回复新消息，跳过流B模型调用 group=%s", route.peer)
                return
            gate_join, gate_source = await _gate_context_stream(
                controller, context, route=route, recent_lines=recent_lines,
                poker_label=poker_label, at=now,
            )
            if not gate_join:
                _write_context_watermark(controller.session.runtime, context, **watermark_meta)
                logger.info("[CompanionV2][poke-context] 前置门控判断无需接话，跳过流B生成模型 source=%s group=%s",
                            gate_source, route.peer)
                return
            generated = await application.poke_reply_model.reply(
                context, instruction, event_key, mode="context",
                recent_context=recent_lines, poker_label=poker_label)
            if not generated or not generated.strip():
                _write_context_watermark(controller.session.runtime, context, **watermark_meta)
                logger.info("[CompanionV2][poke-context] 模型判断无需接话（[SKIP]），保持安静")
                return
            if _has_conflicting_core_reply(controller, context, instruction, observed_at, controller.now()):
                _write_context_watermark(controller.session.runtime, context, **watermark_meta)
                logger.info("[CompanionV2][poke-context] 模型生成期间主群聊已接管回复，放弃发送流B group=%s", route.peer)
                return
            api = _transport(controller, route)
            clean_reply = generated.strip()
            try:
                await asyncio.wait_for(
                    api.call_action("send_group_msg", self_id=route.login,
                        **{"group_id": int(route.peer)},
                        message=[{"type": "text", "data": {"text": clean_reply}}]),
                    timeout=ONEBOT_ACTION_TIMEOUT_SECONDS,
                )
                _record_poke_reply(controller.session.runtime, context,
                                   text=clean_reply, sent_at=controller.now(), source="poke_b")
                _write_context_watermark(controller.session.runtime, context, **watermark_meta)
                logger.info("[CompanionV2][poke-context] 已发送接话回复: %s", clean_reply[:60])
            except Exception as send_error:
                logger.warning("[CompanionV2][poke-context] 发送失败: %s", send_error)
                return
    except asyncio.CancelledError:
        return
    except TaskError as stream_error:
        logger.warning("[CompanionV2][poke-context] 流B 未完成 code=%s reason=%s",
                       stream_error.code, stream_error)
        return
    except Exception:
        logger.warning("[CompanionV2][poke-context] 流B 异常退出", exc_info=True)
        return


def _format_clock(moment: datetime) -> str:
    return moment.astimezone().strftime("%H:%M:%S")


def _bounded_recent_lines(controller, context, instruction, at, *,
                          observed_at: datetime | None = None,
                          poker_id: str = "", poker_label: str = ""):
    """Build a strict short-window interleaved timeline for poke context stream B.

    Returns ``(prompt_block, watermark_meta)``. When there is no fresh,
    unanswered human message inside the sliding window, returns ``("", None)``
    so stream B skips the model call at zero token cost instead of re-echoing
    stale history.
    """
    participation = getattr(getattr(controller.session.application, "tools", None),
                            "group_participation", None)
    if participation is None:
        return "", None
    anchor = observed_at or at
    window_start = anchor - timedelta(seconds=CONTEXT_WINDOW_SECONDS)
    window_end = max(at, anchor) + timedelta(seconds=2)
    items, turns = participation.admission.native_participation_history(
        context, instruction, at=at, max_age_hours=1)
    runtime = controller.session.runtime
    poke_replies = _read_poke_replies(runtime, context)
    consumed_at, consumed_ids = _read_context_watermark(runtime, context)

    answer_moments = []
    for turn in turns:
        returned = parse_moment(turn.get("returned_at"))
        if returned is not None:
            answer_moments.append(returned)
    for entry in poke_replies:
        if entry.get("source") == "poke_b":
            sent = parse_moment(entry.get("sent_at"))
            if sent is not None:
                answer_moments.append(sent)
    latest_answer_at = max(answer_moments) if answer_moments else None

    window_humans = []
    unanswered_humans = []
    for item in items:
        when = parse_moment(item.get("received_at"))
        body = str(item.get("text", "")).strip()[:160]
        if when is None or not body:
            continue
        if not (window_start <= when <= window_end):
            continue
        obs_key = _observation_key(item)
        window_humans.append((when, item, body, obs_key))
        already_consumed = (obs_key in consumed_ids
                            or (consumed_at is not None and when < consumed_at))
        already_answered = latest_answer_at is not None and when <= latest_answer_at
        if not already_consumed and not already_answered:
            unanswered_humans.append((when, obs_key))

    if not unanswered_humans:
        return "", None

    timeline = []
    for when, item, body, _obs_key in window_humans[-8:]:
        speaker = str(item.get("speaker_id", "")) or "群友"
        if poker_id and speaker == poker_id:
            display = f"{poker_label or speaker}[戳你的人]"
        else:
            display = speaker
        timeline.append((when, 0, f"[{_format_clock(when)}] {display}: {body}"))

    for turn in turns[-4:]:
        returned = parse_moment(turn.get("returned_at"))
        if returned is not None and window_start <= returned <= window_end:
            target_speaker = str(turn.get("speaker_id", "") or "")
            summary = f"（已回复了 {target_speaker} 的消息）" if target_speaker else "（已发出群聊回复）"
            timeline.append((returned, 1, f"[{_format_clock(returned)}] 我: {summary}"))

    for entry in poke_replies[-4:]:
        sent = parse_moment(entry.get("sent_at"))
        body = str(entry.get("text", "")).strip()[:160]
        if sent is not None and body and window_start <= sent <= window_end:
            tag = "我(刚回应了戳一戳)" if entry.get("source") == "poke_a" else "我"
            timeline.append((sent, 1, f"[{_format_clock(sent)}] {tag}: {body}"))

    timeline.sort(key=lambda row: (row[0], row[1]))
    recent_lines = [line for _, _, line in timeline[-10:]]
    watermark_meta = {
        "consumed_at": max(when for when, _ in unanswered_humans),
        "event_ids": [obs_key for _, _, _, obs_key in window_humans],
    }
    poker_hint = f"本次戳一戳由「{poker_label or poker_id}」于 {_format_clock(anchor)} 发起。" if (poker_label or poker_id) else ""
    header = (
        f"{poker_hint}以下是拍一拍前后 {CONTEXT_WINDOW_SECONDS} 秒内群里的最新聊天时间线"
        "（按时间顺序）：\n"
    )
    return header + "\n".join(recent_lines), watermark_meta


def _read_live_role_state(application, context, at) -> dict:
    """Read compact live mood/energy/busy/sleep values for poke decisions."""
    role_state = getattr(application, "role_state", None)
    if role_state is None:
        return {}
    try:
        view = role_state.read(context, at=at, injection=True)
    except Exception:
        return {}
    values = view.get("values") if isinstance(view, Mapping) else None
    if not isinstance(values, Mapping):
        return {}
    summary = {}
    if isinstance(values.get("energy"), int):
        summary["energy"] = values["energy"]
    for key in ("busy", "sleep"):
        raw = values.get(key)
        if isinstance(raw, str) and raw.strip():
            summary[key] = raw.strip()[:60]
    mood = values.get("mood")
    if isinstance(mood, str) and mood.strip():
        summary["mood"] = mood.strip()[:60]
    elif isinstance(mood, Mapping) and isinstance(mood.get("description"), str) and mood["description"].strip():
        summary["mood"] = mood["description"].strip()[:60]
    return summary


def _poker_is_core(application, context) -> bool:
    runtime = getattr(application, "runtime", None)
    subject = getattr(getattr(context, "actor", None), "subject", None)
    if runtime is None or subject is None:
        return False
    try:
        return bool(is_core(runtime, subject))
    except Exception:
        return False


def _resolve_relationship_tier(application, context, route, *, at: datetime, poker_is_core: bool) -> str:
    """Resolve read-only relationship tier: core / close / familiar / acquaintance / stranger."""
    if poker_is_core:
        return "core"
    runtime = getattr(application, "runtime", None)
    role_id = str(getattr(getattr(getattr(context, "role_binding", None), "role", None), "subject_id", "") or "").strip()
    user_key = str(getattr(getattr(context, "actor", None), "subject", None).subject_id
                   if getattr(getattr(context, "actor", None), "subject", None) is not None else route.sender or "").strip()
    bot_id = str(getattr(getattr(context, "scope", None), "bot_id", "") or "").strip()
    if runtime is not None and role_id and user_key:
        try:
            from companion_v2.relationships.affect_dynamics import AffectDynamicsStore

            state = AffectDynamicsStore(runtime).read_state(role_id, user_key, bot_id=bot_id, at=at)
            pos_level = float(getattr(state, "positive_level", 0.0) or 0.0)
            if pos_level >= 55.0:
                return "close"
            if pos_level >= 25.0:
                return "familiar"
            if pos_level > 0.0:
                return "acquaintance"
        except Exception:
            pass
    return "acquaintance" if route.kind is ScopeKind.PRIVATE else "stranger"


def _track_recent_poke_count(application, route, at: datetime, *, record: bool = True) -> int:
    """Count (and optionally record) recent pokes from this sender in this scope."""
    bucket = getattr(application, "_poke_recent_timestamps", None)
    if not isinstance(bucket, dict):
        bucket = {}
        try:
            setattr(application, "_poke_recent_timestamps", bucket)
        except Exception:
            return 1 if record else 0
    scope_key = (route.platform_id, route.login, route.kind.value, route.peer, route.sender)
    now_ts = at.timestamp() if isinstance(at, datetime) else datetime.now(timezone.utc).timestamp()
    cutoff = now_ts - RECENT_POKE_WINDOW_SECONDS
    history = [ts for ts in bucket.get(scope_key, ()) if ts >= cutoff]
    if record:
        history.append(now_ts)
    if history:
        bucket[scope_key] = history[-32:]
        while len(bucket) > MAX_RECENT_POKE_SCOPES:
            bucket.pop(next(iter(bucket)))
    else:
        bucket.pop(scope_key, None)
    return len(history)


def _track_recent_scope_poke_count(application, scope_rate_key: str, at: datetime, *, record: bool = True) -> int:
    """Count (and optionally record) recent pokes across the entire group/private scope."""
    bucket = getattr(application, "_poke_scope_recent_timestamps", None)
    if not isinstance(bucket, dict):
        bucket = {}
        try:
            setattr(application, "_poke_scope_recent_timestamps", bucket)
        except Exception:
            return 1 if record else 0
    now_ts = at.timestamp() if isinstance(at, datetime) else datetime.now(timezone.utc).timestamp()
    cutoff = now_ts - RECENT_POKE_WINDOW_SECONDS
    history = [ts for ts in bucket.get(scope_rate_key, ()) if ts >= cutoff]
    if record:
        history.append(now_ts)
    if history:
        bucket[scope_rate_key] = history[-64:]
        while len(bucket) > MAX_RECENT_POKE_SCOPES:
            bucket.pop(next(iter(bucket)))
    else:
        bucket.pop(scope_rate_key, None)
    return len(history)


def _recent_chat_atmosphere(controller, application, context, instruction, route, *, at: datetime) -> str:
    """Collect 2-4 fresh lines from the last 3 minutes (<= 300 chars, zero full DB scans)."""
    cutoff = at - timedelta(seconds=RECENT_ATMOSPHERE_WINDOW_SECONDS)
    upper = at + timedelta(seconds=2)
    lines: list[str] = []
    if route.kind is ScopeKind.GROUP:
        participation = getattr(getattr(application, "tools", None), "group_participation", None)
        admission = getattr(participation, "admission", None)
        if admission is not None and callable(getattr(admission, "native_participation_history", None)):
            try:
                items, _ = admission.native_participation_history(context, instruction, at=at, max_age_hours=1)
                for item in (items or ())[-8:]:
                    when = parse_moment(item.get("received_at"))
                    body = " ".join(str(item.get("text") or "").split()).strip()
                    if when is None or not body or not (cutoff <= when <= upper):
                        continue
                    speaker = str(item.get("speaker_id") or "群友")[:20]
                    lines.append(f"{speaker}: {body[:70]}")
            except Exception:
                pass
    else:
        bg_history = getattr(application, "background_history", None)
        if bg_history is not None:
            try:
                from companion_v2.conversation.private_history import PrivateConversationHistory

                history = PrivateConversationHistory(bg_history)
                snapshot = history.capture(context, at, limit=4, max_chars=400, action="conversation.reply")
                items = history.read(snapshot, context, at, action="conversation.reply")
                for item in (items or ())[-4:]:
                    when = parse_moment(item.get("received_at") or item.get("delivered_at"))
                    body = " ".join(str(item.get("text") or "").split()).strip()
                    if not body or (when is not None and not (cutoff <= when <= upper)):
                        continue
                    role = "对方" if item.get("role") == "user" else "我"
                    lines.append(f"{role}: {body[:70]}")
            except Exception:
                pass
    if not lines:
        return ""
    joined = " | ".join(lines[-4:])
    return joined[:MAX_RECENT_ATMOSPHERE_CHARS]


def _collect_poke_context(application, context, route, at: datetime, *,
                          poker_label: str = "", recent_poke_count: int = 1,
                          recent_scope_poke_count: int | None = None,
                          recent_chat_atmosphere: str = "",
                          super_poke_cooldown_ready: bool | None = None,
                          policy=None) -> dict:
    scope_kind = "group" if route.kind is ScopeKind.GROUP else "private"
    core_flag = _poker_is_core(application, context)
    tier = _resolve_relationship_tier(application, context, route, at=at, poker_is_core=core_flag)
    facts = {
        "scope_kind": scope_kind,
        "poker_is_core": core_flag,
        "relationship_tier": tier,
        "recent_poke_count": max(0, int(recent_poke_count)),
        "recent_scope_poke_count": max(
            0, int(recent_poke_count if recent_scope_poke_count is None else recent_scope_poke_count)
        ),
        "poker_label": str(poker_label or "")[:64],
        "role_state_summary": _read_live_role_state(application, context, at),
        "user_text": f"{'群聊' if scope_kind == 'group' else '私聊'}收到来自{poker_label or '对方'}的戳一戳",
    }
    if recent_chat_atmosphere:
        facts["recent_chat_atmosphere"] = str(recent_chat_atmosphere)[:MAX_RECENT_ATMOSPHERE_CHARS]
    if isinstance(super_poke_cooldown_ready, bool):
        facts["super_poke_cooldown_ready"] = super_poke_cooldown_ready
    if policy is not None:
        facts["poke_response_mode"] = policy.poke_response_mode
        facts["allowed_actions"] = list(policy.allowed_actions())
        facts["super_poke_enabled"] = bool(getattr(policy, "super_poke_enabled", False))
    return facts


def _resolve_laya_service(application, context):
    resolver = getattr(application, "laya_decision_resolver", None)
    if not callable(resolver):
        return None
    try:
        return resolver(context)
    except Exception:
        return None


def _resolve_routed_poke_provider(controller, application, context, *, at=None):
    """Reuse the existing V2 Task Model Router to resolve a lightweight LLM provider."""
    host_context = getattr(controller, "context", None)
    get_provider = getattr(host_context, "get_provider_by_id", None)
    if not callable(get_provider):
        return None
    router = getattr(application, "router", None) or getattr(getattr(application, "gateway", None), "router", None)
    configuration = getattr(application, "configuration", None) or getattr(router, "configuration", None)
    observed_at = at or (controller.now() if callable(getattr(controller, "now", None)) else datetime.now(timezone.utc))
    candidate_ids: list[str] = []
    if router is not None and configuration is not None and context is not None:
        try:
            target = ConfigTarget(
                context.scope.installation_id,
                ConfigLayer.WINDOW,
                context.role_binding.role,
                context.scope,
            )
        except Exception:
            target = None
        profiles = getattr(router, "profiles", None) or {}
        if target is not None:
            for kind in _LIGHT_POKE_TASK_KINDS:
                profile = profiles.get(kind)
                if profile is None:
                    continue
                try:
                    outcome = configuration.read(
                        context.actor, target=target, group_id=profile.group, observed_at=observed_at
                    )
                    snapshot = outcome.unwrap() if getattr(outcome, "is_success", False) else None
                    if snapshot is not None:
                        apply_default = getattr(router, "apply_provider_default", None)
                        provider_default = getattr(router, "provider_default", None)
                        if callable(apply_default) and callable(provider_default):
                            try:
                                snapshot = apply_default(
                                    profile, snapshot, provider_default(context, profile, snapshot)
                                )
                            except Exception:
                                pass
                        for suffix in (".provider", ".fallback"):
                            field = snapshot.fields.get(profile.group + suffix)
                            pid = str(getattr(field, "value", "") or "").strip()
                            if pid and pid not in candidate_ids:
                                candidate_ids.append(pid)
                except Exception:
                    pass
                default_pid = str(getattr(profile, "default_provider", "") or "").strip()
                if default_pid and default_pid not in candidate_ids:
                    candidate_ids.append(default_pid)
    for provider_id in candidate_ids:
        try:
            provider = get_provider(provider_id)
        except Exception:
            provider = None
        if provider is not None and callable(getattr(provider, "text_chat", None)):
            return provider
    get_using = getattr(host_context, "get_using_provider", None)
    if callable(get_using):
        try:
            provider = get_using()
            if provider is not None and callable(getattr(provider, "text_chat", None)):
                return provider
        except Exception:
            pass
    return None


def _parse_json_object(raw) -> dict | None:
    text = str(getattr(raw, "completion_text", raw) or "").strip()
    if not text:
        return None
    for candidate in (text, *(m.group(0) for m in _JSON_OBJECT_RE.finditer(text))):
        try:
            parsed = json.loads(candidate)
        except (TypeError, ValueError):
            continue
        if isinstance(parsed, dict):
            return parsed
    return None


async def _run_llm_poke_action(
    controller, application, context, facts: dict, allowed_actions: tuple[str, ...],
) -> tuple[str | None, str, bool]:
    provider = _resolve_routed_poke_provider(controller, application, context)
    if provider is None:
        return None, "normal", False
    system_prompt = (
        "你是戳一戳互动决策助手。结合场景、亲密层级、近期被戳次数、角色状态与近期聊天氛围，"
        "从 allowed_actions 中选最自然的 action，并从 normal（1下）/ playful_burst（2-3下）/ super_burst（4-5下）中选回戳强度 intensity。"
        '只输出单行 JSON：{"action":"<allowed>","intensity":"normal|playful_burst|super_burst"}。'
    )
    prompt = json.dumps(
        {
            "allowed_actions": list(allowed_actions),
            "scope_kind": facts.get("scope_kind"),
            "poker_is_core": facts.get("poker_is_core"),
            "relationship_tier": facts.get("relationship_tier"),
            "recent_poke_count": facts.get("recent_poke_count"),
            "recent_scope_poke_count": facts.get("recent_scope_poke_count"),
            "super_poke_cooldown_ready": facts.get("super_poke_cooldown_ready"),
            "recent_chat_atmosphere": facts.get("recent_chat_atmosphere") or "",
            "role_state": facts.get("role_state_summary") or {},
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    try:
        from .aux_llm import safe_aux_text_chat

        response = await asyncio.wait_for(
            safe_aux_text_chat(
                provider,
                prompt=prompt,
                system_prompt=system_prompt,
                contexts=[],
                max_tokens=64,
                controller=controller,
                runtime=getattr(application, "runtime", None),
            ),
            timeout=LLM_POKE_GATE_TIMEOUT_SECONDS,
        )
    except Exception:
        return None, "normal", False
    parsed = _parse_json_object(response)
    if not isinstance(parsed, dict):
        return None, "normal", False
    action = parsed.get("action")
    if not isinstance(action, str) or action not in POKE_ACTIONS:
        return None, "normal", False
    raw_intensity = parsed.get("intensity")
    if isinstance(raw_intensity, str) and raw_intensity in POKE_BACK_INTENSITIES:
        return action, raw_intensity, True
    return action, "normal", False


async def _run_llm_context_gate(controller, application, context, facts: dict) -> bool | None:
    provider = _resolve_routed_poke_provider(controller, application, context)
    if provider is None:
        return None
    system_prompt = (
        "判断群聊拍一拍后的最新消息是否值得机器人接话。只有存在明确提问、提及机器人或期待接话时才选 true；"
        "普通无关闲聊或已结束话题选 false。只输出单行 JSON：{\"join\": true} 或 {\"join\": false}。"
    )
    prompt = json.dumps(
        {
            "poker_is_core": facts.get("poker_is_core"),
            "poker_label": facts.get("poker_label"),
            "recent_context": str(facts.get("recent_context", ""))[:1600],
            "role_state": facts.get("role_state_summary") or {},
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    try:
        from .aux_llm import safe_aux_text_chat

        response = await asyncio.wait_for(
            safe_aux_text_chat(
                provider,
                prompt=prompt,
                system_prompt=system_prompt,
                contexts=[],
                max_tokens=32,
                controller=controller,
                runtime=getattr(application, "runtime", None),
            ),
            timeout=LLM_POKE_GATE_TIMEOUT_SECONDS,
        )
    except Exception:
        return None
    parsed = _parse_json_object(response)
    if not isinstance(parsed, dict):
        return None
    if isinstance(parsed.get("join"), bool):
        return parsed["join"]
    choice = str(parsed.get("choice") or "").strip().lower()
    if choice in ("join", "skip"):
        return choice == "join"
    return None


async def _decide_poke_action(controller, application, context, route, *,
                              event_key: str, at: datetime, poker_label: str,
                              recent_poke_count: int,
                              recent_scope_poke_count: int | None = None,
                              recent_chat_atmosphere: str = "",
                              super_poke_cooldown_ready: bool | None = None) -> PokeDecision:
    policy = controller.poke_policy
    local = policy.decide_local(event_key)
    allowed = policy.allowed_actions()
    if len(allowed) <= 1 or policy.poke_decision_engine == "rules_only":
        return local
    facts = _collect_poke_context(
        application, context, route, at,
        poker_label=poker_label,
        recent_poke_count=recent_poke_count,
        recent_scope_poke_count=recent_scope_poke_count,
        recent_chat_atmosphere=recent_chat_atmosphere,
        super_poke_cooldown_ready=super_poke_cooldown_ready,
        policy=policy,
    )
    if policy.poke_decision_engine == "auto_jev":
        service = _resolve_laya_service(application, context)
        classify = getattr(service, "classify_poke_action", None)
        if callable(classify):
            set_trace = getattr(service, "set_trace", None)
            if callable(set_trace):
                try:
                    set_trace(event_ref=f"poke-action-{event_key}", source="poke_action")
                except Exception:
                    pass
            try:
                result = await classify(facts, timeout_seconds=LAYA_POKE_TIMEOUT_SECONDS)
            except Exception as error:
                logger.debug("[CompanionV2][poke] Laya poke_action 降级本地规则 error_type=%s",
                             type(error).__name__)
            else:
                if isinstance(result, Mapping) and result.get("status") == "ok":
                    raw_action = result.get("poke_action")
                    if isinstance(raw_action, str) and raw_action in POKE_ACTIONS:
                        raw_intensity = result.get("poke_back_intensity")
                        has_intensity = isinstance(raw_intensity, str) and raw_intensity in POKE_BACK_INTENSITIES
                        from_semantic = (
                            bool(result["intensity_from_semantic"])
                            if "intensity_from_semantic" in result
                            else has_intensity
                        )
                        return PokeDecision.from_action(
                            policy.clamp_action(raw_action),
                            source="laya_jev",
                            intensity=raw_intensity if has_intensity else "normal",
                            intensity_from_semantic=from_semantic and has_intensity,
                        )
        return local
    if policy.poke_decision_engine == "llm":
        raw_action, raw_intensity, from_semantic = await _run_llm_poke_action(
            controller, application, context, facts, allowed,
        )
        if raw_action is not None:
            return PokeDecision.from_action(
                policy.clamp_action(raw_action),
                source="llm",
                intensity=raw_intensity,
                intensity_from_semantic=from_semantic,
            )
        return local
    return local


async def _gate_context_stream(controller, context, *, route, recent_lines: str,
                               poker_label: str, at: datetime) -> tuple[bool, str]:
    """Fast pre-gate before Stream B generative LLM; degrades to True on any unavailability."""
    policy = controller.poke_policy
    engine = getattr(policy, "poke_decision_engine", "rules_only")
    if engine == "rules_only":
        return True, "rules_only"
    application = controller.session.application
    recent_count = _track_recent_poke_count(application, route, at, record=False)
    facts = {
        "scope_kind": "group",
        "poker_is_core": _poker_is_core(application, context),
        "recent_poke_count": recent_count,
        "poker_label": str(poker_label or "")[:64],
        "recent_context": recent_lines,
        "role_state_summary": _read_live_role_state(application, context, at),
    }
    if engine == "auto_jev":
        service = _resolve_laya_service(application, context)
        classify = getattr(service, "classify_poke_context_gate", None)
        if callable(classify):
            set_trace = getattr(service, "set_trace", None)
            if callable(set_trace):
                try:
                    set_trace(event_ref=f"poke-context-{uuid4().hex[:12]}", source="poke_context_gate")
                except Exception:
                    pass
            try:
                result = await classify(facts, timeout_seconds=LAYA_POKE_TIMEOUT_SECONDS)
            except Exception as error:
                logger.debug("[CompanionV2][poke-context] Laya 流B前置门控降级放行 error_type=%s",
                             type(error).__name__)
            else:
                if isinstance(result, Mapping) and result.get("status") == "ok":
                    return bool(result.get("should_join")), "laya_jev"
        return True, "fallback"
    if engine == "llm":
        decision = await _run_llm_context_gate(controller, application, context, facts)
        if isinstance(decision, bool):
            return decision, "llm"
        return True, "fallback"
    return True, "fallback"


def _super_poke_limiter(application) -> SuperPokeRateLimiter:
    limiter = getattr(application, "_super_poke_rate_limiter", None)
    if not isinstance(limiter, SuperPokeRateLimiter):
        limiter = SuperPokeRateLimiter()
        try:
            setattr(application, "_super_poke_rate_limiter", limiter)
        except Exception:
            pass
    return limiter


def _playful_burst_limiter(application) -> SuperPokeRateLimiter:
    limiter = getattr(application, "_playful_burst_rate_limiter", None)
    if not isinstance(limiter, SuperPokeRateLimiter):
        limiter = SuperPokeRateLimiter(scope_gap_seconds=20)
        try:
            setattr(application, "_playful_burst_rate_limiter", limiter)
        except Exception:
            pass
    return limiter


async def _execute_poke_back(controller, event, captured, route, *, times: int,
                             interval_seconds: float | None = None,
                             pacing_min_ms: int = DEFAULT_POKE_PACING_MIN_MS,
                             pacing_max_ms: int = DEFAULT_POKE_PACING_MAX_MS) -> tuple[bool | str, int]:
    """Execute bounded native poke-back actions with human finger-tap jitter."""
    back_count = 0
    for idx in range(times):
        if idx > 0:
            delay = (
                float(interval_seconds)
                if interval_seconds is not None
                else sample_poke_pacing_seconds(pacing_min_ms, pacing_max_ms)
            )
            if delay > 0:
                await asyncio.sleep(delay)
        try:
            api = await _dispatch_guard(controller, event, captured)
        except (TaskError, ValueError, TypeError, AttributeError, KeyError):
            return ("partial" if back_count else False), back_count
        try:
            await asyncio.wait_for(
                api.call_action(
                    "group_poke" if route.kind is ScopeKind.GROUP else "friend_poke",
                    self_id=route.login,
                    **({"group_id": int(route.peer)} if route.kind is ScopeKind.GROUP else {}),
                    user_id=int(route.sender),
                ),
                timeout=ONEBOT_ACTION_TIMEOUT_SECONDS,
            )
        except Exception:
            return "unknown", back_count
        back_count += 1
    return True, back_count


async def receive_poke(controller, event):
    if not is_poke_notice(event) or not controller.poke_policy.enabled:
        return None
    # Hold _control_lock strictly for <1ms to capture immutable session/runtime
    # snapshots and authenticate the notice; all DB/LLM/OneBot I/O runs outside.
    try:
        async with controller._control_lock:
            if getattr(controller, "_terminated", False):
                return None
            captured = capture_poke(controller, event)
            if captured is None:
                return None
            session = controller.session
            if session is None:
                return None
            runtime = session.runtime
            application = session.application
            policy = controller.poke_policy
            now = controller.now()
    except TaskError as error:
        return Outcome.failed(error.code, str(error))
    except (ValueError, TypeError, AttributeError, KeyError, StopIteration):
        return Outcome.failed("host_poke_invalid", "native poke notice could not be authenticated")

    route, happened_at = captured
    session_key = (route.kind.value, route.platform_id, route.login, route.peer)
    async with _session_poke_lock(application, session_key):
        try:
            if route.kind is ScopeKind.PRIVATE:
                now_ts = now.timestamp() if hasattr(now, "timestamp") else datetime.now(timezone.utc).timestamp()
                if await asyncio.to_thread(_is_private_poke_blacklisted, runtime, event, route, at_ts=now_ts):
                    return Outcome.success({
                        "state": "skipped",
                        "replayed": False,
                        "poke_back": False,
                        "reason": "harassment_blocked",
                    })
            key = digest([runtime.installation_id, route.platform_id, route.login,
                          route.kind.value, route.peer, route.sender, happened_at])
            receipt = require(await asyncio.to_thread(
                InboxRepository(runtime).accept,
                consumer=CONSUMER,
                event_id=key,
                payload_hash=digest([route.kind.value, route.peer,
                    route.sender, route.login, happened_at]),
                observed_at=now,
            ))
            if receipt.replayed:
                return Outcome.success({"state": "replayed", "replayed": True})
            observed_at = datetime.fromtimestamp(happened_at, timezone.utc)
            context, instruction = await _authorize(controller, route, observed_at)
            poker_label = _poker_identity(route, event)
            recent_poke_count = _track_recent_poke_count(application, route, now, record=True)
            scope_rate_key = f"{route.platform_id}:{route.login}:{route.kind.value}:{route.peer}"
            recent_scope_poke_count = _track_recent_scope_poke_count(application, scope_rate_key, now, record=True)
            if route.kind is ScopeKind.GROUP:
                sleep_mute = await asyncio.to_thread(_group_poke_sleep_mute, controller.session.runtime, context, now)
                if sleep_mute["muted"]:
                    logger.info(
                        "[CompanionV2] 角色睡眠中，群戳一戳静默记录不回应 group=%s sender=%s source=%s",
                        route.peer, route.sender, sleep_mute.get("sleep_source") or "sleep",
                    )
                    return Outcome.success({
                        "state": "skipped",
                        "replayed": False,
                        "poke_back": False,
                        "poke_action": "ignore",
                        "decision_source": sleep_mute["reason"],
                        "reason": sleep_mute["reason"],
                    })
            super_enabled = bool(getattr(policy, "super_poke_enabled", False))
            super_cooldown_seconds = int(getattr(policy, "super_poke_cooldown_seconds", 300))
            super_cooldown_ready = (
                super_enabled
                and _super_poke_limiter(application).allow(
                    scope_rate_key,
                    route.sender,
                    at=now,
                    cooldown_seconds=super_cooldown_seconds,
                    record=False,
                )
            )
            recent_atmosphere = await asyncio.to_thread(
                _recent_chat_atmosphere, controller, application, context, instruction, route, at=now,
            )
            decision = await _decide_poke_action(
                controller, application, context, route,
                event_key=key, at=now, poker_label=poker_label,
                recent_poke_count=recent_poke_count,
                recent_scope_poke_count=recent_scope_poke_count,
                recent_chat_atmosphere=recent_atmosphere,
                super_poke_cooldown_ready=super_cooldown_ready,
            )
            # The selected action is authoritative. Combo intensity may only
            # scale the poke-back count, never add text or turn silence into a poke.
            back_times = int(getattr(policy, "back_times", 1))
            super_times = int(getattr(policy, "super_poke_times", 5))
            combo_eligible = (
                decision.should_poke_back
                and (decision.should_reply or bool(getattr(policy, "super_poke_back_only_enabled", False)))
                and bool(getattr(policy, "enabled", False))
                and float(getattr(policy, "trigger_probability", 0.0)) > 0.0
                and float(getattr(policy, "back_probability", 0.0)) > 0.0
                and super_enabled
                and super_times > back_times
            )
            trigger_mode = getattr(policy, "super_poke_trigger_mode", "laya_semantic")
            effective_intensity = "normal"
            super_poke_triggered = False
            poke_back_times = back_times
            if combo_eligible:
                if trigger_mode in ("laya_semantic", "hybrid") and decision.intensity_from_semantic:
                    if decision.intensity == "super_burst" and _super_poke_limiter(application).allow(
                        scope_rate_key,
                        route.sender,
                        at=now,
                        cooldown_seconds=policy.super_poke_cooldown_seconds,
                        record=True,
                    ):
                        effective_intensity = "super_burst"
                        super_poke_triggered = True
                        poke_back_times = policy.super_poke_times
                    elif decision.intensity == "playful_burst":
                        playful_cd = min(60, policy.super_poke_cooldown_seconds // 3) if policy.super_poke_cooldown_seconds > 0 else 0
                        if _playful_burst_limiter(application).allow(
                            scope_rate_key,
                            route.sender,
                            at=now,
                            cooldown_seconds=playful_cd,
                            record=True,
                        ):
                            effective_intensity = "playful_burst"
                            poke_back_times = policy.resolve_playful_burst_times(key)
                    elif (
                        trigger_mode == "hybrid"
                        and policy.should_super_poke(key, decision=decision)
                        and _super_poke_limiter(application).allow(
                            scope_rate_key,
                            route.sender,
                            at=now,
                            cooldown_seconds=policy.super_poke_cooldown_seconds,
                            record=True,
                        )
                    ):
                        effective_intensity = "super_burst"
                        super_poke_triggered = True
                        poke_back_times = policy.super_poke_times
                        decision = PokeDecision.from_action(
                            decision.action, source="super_poke_easter_egg", intensity="super_burst",
                        )
                else:
                    # Probability mode, rules_only, Laya offline/circuit-open, or legacy single-head stub:
                    # fall back smoothly to local probability + SuperPokeRateLimiter.
                    if (
                        policy.should_super_poke(key, decision=decision)
                        and _super_poke_limiter(application).allow(
                            scope_rate_key,
                            route.sender,
                            at=now,
                            cooldown_seconds=policy.super_poke_cooldown_seconds,
                            record=True,
                        )
                    ):
                        effective_intensity = "super_burst"
                        super_poke_triggered = True
                        poke_back_times = policy.super_poke_times
                        decision = PokeDecision.from_action(
                            decision.action, source="super_poke_easter_egg", intensity="super_burst",
                        )
            pacing_min_ms = getattr(policy, "poke_pacing_min_ms", DEFAULT_POKE_PACING_MIN_MS)
            pacing_max_ms = getattr(policy, "poke_pacing_max_ms", DEFAULT_POKE_PACING_MAX_MS)
            # Only spawn context stream B when not explicitly ignored by Laya/LLM semantic judgment.
            if not (decision.action == "ignore" and decision.source != "rules"):
                _spawn_context_stream(controller, route, context, instruction, key, happened_at, poker_label)
            if not decision.should_reply and not decision.should_poke_back:
                return Outcome.success({
                    "state": "skipped",
                    "replayed": False,
                    "poke_back": False,
                    "poke_action": decision.action,
                    "poke_back_intensity": effective_intensity,
                    "decision_source": decision.source,
                })
            if not decision.should_reply and decision.should_poke_back:
                poke_back_status, back_count = await _execute_poke_back(
                    controller, event, captured, route, times=poke_back_times,
                    pacing_min_ms=pacing_min_ms, pacing_max_ms=pacing_max_ms,
                )
                return Outcome.success({
                    "state": "delivered" if (poke_back_status is True or back_count > 0) else "unknown",
                    "replayed": False,
                    "poke_back": poke_back_status,
                    "poke_back_count": back_count,
                    "poke_back_intensity": effective_intensity,
                    "response_kind": "poke_back_only",
                    "poke_action": decision.action,
                    "decision_source": decision.source,
                })

            reply = policy.pick_super_poke_reply(key) if super_poke_triggered else policy.pick_reply(key)
            response_kind = "super_poke_preset" if super_poke_triggered else "preset"
            if policy.use_model_reply(key):
                try:
                    generated = await application.poke_reply_model.reply(
                        context, instruction, key, poker_label=poker_label,
                        super_poke=super_poke_triggered, recent_count=recent_poke_count,
                        poke_back_times=poke_back_times if decision.should_poke_back else 0,
                        poke_intensity=effective_intensity,
                    )
                    if generated:
                        reply, response_kind = generated, "model"
                except (TaskError, ValueError, TypeError, AttributeError, KeyError) as error:
                    logger.warning("[CompanionV2] 戳一戳模型回复未完成，使用预设短句 error_type=%s code=%s",
                                   type(error).__name__, getattr(error, "code", ""))
            api = await _dispatch_guard(controller, event, captured)
            action = "send_group_msg" if route.kind is ScopeKind.GROUP else "send_private_msg"
            target = {"group_id" if route.kind is ScopeKind.GROUP else "user_id": int(route.peer)}
            try:
                result = await asyncio.wait_for(
                    api.call_action(action, self_id=route.login, **target,
                        message=[{"type": "text", "data": {"text": reply}}]),
                    timeout=ONEBOT_ACTION_TIMEOUT_SECONDS,
                )
            except Exception:
                return Outcome.success({"state": "unknown", "replayed": False, "poke_back": False,
                                        "response_kind": response_kind,
                                        "poke_action": decision.action,
                                        "poke_back_intensity": effective_intensity,
                                        "decision_source": decision.source,
                                        **({"super_poke": True} if super_poke_triggered else {})})
            identifier = result.get("message_id") if isinstance(result, Mapping) else None
            try:
                message_id = message_number(identifier, error_code="host_poke_ack_invalid")
            except TaskError:
                return Outcome.success({"state": "unknown", "replayed": False, "poke_back": False,
                                        "response_kind": response_kind,
                                        "poke_action": decision.action,
                                        "poke_back_intensity": effective_intensity,
                                        "decision_source": decision.source,
                                        **({"super_poke": True} if super_poke_triggered else {})})
            confirm_delivery = getattr(application.poke_reply_model, "confirm_delivery", None)
            if callable(confirm_delivery):
                confirm_delivery(context, reply, at=controller.now())
            if route.kind is ScopeKind.GROUP:
                await asyncio.to_thread(
                    _record_poke_reply, runtime, context,
                    text=reply, sent_at=controller.now(), source="poke_a",
                )
            if not decision.should_poke_back:
                return Outcome.success({"state": "delivered", "replayed": False, "poke_back": False,
                                        "message_id": message_id, "response_kind": response_kind,
                                        "poke_action": decision.action,
                                        "poke_back_intensity": effective_intensity,
                                        "decision_source": decision.source})
            poke_back_status, back_count = await _execute_poke_back(
                controller, event, captured, route, times=poke_back_times,
                pacing_min_ms=pacing_min_ms, pacing_max_ms=pacing_max_ms,
            )
            return Outcome.success({"state": "delivered", "replayed": False,
                                    "poke_back": poke_back_status, "poke_back_count": back_count,
                                    "poke_back_intensity": effective_intensity,
                                    "message_id": message_id, "response_kind": response_kind,
                                    "poke_action": decision.action,
                                    "decision_source": decision.source,
                                    **({"super_poke": True} if super_poke_triggered else {})})
        except TaskError as error:
            return Outcome.failed(error.code, str(error))
        except (ValueError, TypeError, AttributeError, KeyError, StopIteration):
            return Outcome.failed("host_poke_invalid", "native poke notice could not be authenticated")
