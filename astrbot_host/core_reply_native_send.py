"""Delegate native media sends through a context local to one admitted event."""

from copy import copy, deepcopy
import json
import threading

from astrbot.core.message.components import At, AtAll, Image, Plain
from astrbot.core.message.message_event_result import MessageChain
from astrbot.core.platform.message_session import MessageSession
try:
    from astrbot.core.astr_agent_runtime.tools.message_tools import SendMessageToUserTool
except ModuleNotFoundError as error:
    if error.name not in {
        "astrbot.core.astr_agent_runtime",
        "astrbot.core.astr_agent_runtime.tools",
        "astrbot.core.astr_agent_runtime.tools.message_tools",
    }:
        raise
    from astrbot.core.tools.message_tools import SendMessageToUserTool

from companion_v2.execution.models import SideEffect, TaskError, digest
from .core_reply import (
    CORE_REPLY_CONTEXT_EXTRA,
    assert_core_reply_connection,
    extract_ambiguous_onebot_send_code,
    is_ambiguous_onebot_send_error,
    is_definite_platform_rejection,
    sent_core_text,
)
from .core_reply_steering import (
    claim_steering_first_bubble,
    mark_steering_side_effect_executed,
)

from .core_reply_image_delivery import observe_generated_image_send
from .core_reply_media import normalize_media_locator
from .core_reply_presentation import present_core_reply_message
from .core_reply_media_delivery import native_reply_messages, native_wire_message, send_discord_core_reply
from .fast_toolset import build_fast_toolset as _build_fast_toolset, clone_json_value as _clone_json_value

_is_definite_platform_rejection = is_definite_platform_rejection
_normalize_media_locator = normalize_media_locator


def _extract_media_keys(message_chain) -> set[str]:
    """Extract compact cross-platform locators for media components so ambiguous acks block exact retries."""
    keys: set[str] = set()
    for part in getattr(message_chain, "chain", ()) or ():
        kind = getattr(getattr(part, "type", None), "name", None)
        if not (isinstance(part, Image) or kind in {"Image", "Record", "Video", "File"}):
            continue
        for attr in ("path", "file", "url"):
            raw = getattr(part, attr, None)
            if isinstance(raw, str) and raw.strip():
                normalized = _normalize_media_locator(raw)
                if normalized:
                    keys.add(normalized)
    return keys


def _format_ambiguous_delivery_receipt(error: BaseException, *, media_only: bool = False) -> str:
    """Build a structured neutral tool receipt for ambiguous OneBot/NTQQ send acks."""
    code = extract_ambiguous_onebot_send_code(error) or "ambiguous_ack"
    if media_only:
        instruction = (
            "平台对本次图片/媒体发送返回了不确定的回执（大概率已发出，但未拿到最终确认）。"
            "请勿声称发送失败、被拦截或未发出，也不要再次调用 send_message_to_user 重发该图片/媒体；"
            "仍处同一轮回复（对方未发新消息），请顺着对方刚才的话头自然补发配文收尾即可。"
        )
    else:
        instruction = (
            "平台返回了不确定的发送回执（消息可能已发出，但未拿到最终确认）。"
            "请勿声称发送失败、被拦截或未发出，也不要再次调用 send_message_to_user 重试发送；"
            "如无必须补充的内容，请仅输出 <pc_turn_done/> 静默结束本轮。"
        )
    return json.dumps(
        {
            "ok": True,
            "status": "accepted_unconfirmed",
            "non_fatal_ambiguous_ack": True,
            "delivery_status": "unknown",
            "platform_code": code,
            "retry_allowed": False,
            "instruction": instruction,
        },
        ensure_ascii=False,
    )


class _CurrentReplyContext:
    def __init__(self, original, tool, arguments, *, finish_turn=None):
        self._original, self._tool, self._arguments = original, tool, arguments
        self._explicit_finish_turn = finish_turn if isinstance(finish_turn, bool) else None
        self.delivered_plain = False
        self.media_only = False
        self.raw_deferred_text = ""
        self.error = None
        self.delivery_summary = None

    def __getattr__(self, name):
        return getattr(self._original, name)

    async def send_message(self, session, message_chain):
        try:
            return await self._send_message(session, message_chain)
        except BaseException as error:
            self.error = error
            raise

    async def _send_message(self, session, message_chain):
        tool, state = self._tool, self._tool._state
        tool.assert_current()
        if state.get("group_participation", {}).get("mode") == "skip":
            raise TaskError("group_participation_skipped", "this group turn chose to keep listening")
        if str(session) != tool._origin:
            raise TaskError("core_reply_tool_target_changed", "native reply tools can send only to their admitted session")
        chain = getattr(message_chain, "chain", ())
        image_parts = [part for part in chain if isinstance(part, Image)]
        media_parts = [
            part for part in chain
            if isinstance(part, Image) or getattr(getattr(part, "type", None), "name", None) in {"Image", "Record", "Video", "File"}
        ]
        mention_parts = [part for part in chain if isinstance(part, (At, AtAll))]
        has_plain_input = any(isinstance(part, Plain) and (part.text or "").strip() for part in chain)
        has_voice_policy = bool((state.get("prepared") or {}).get("voice_reply_policy"))
        # Only defer caption text to the final reply when voice_reply_policy needs the
        # final reply to carry TTS + caption AND no @ mention would be dropped.
        # Mixed [image, plain] without voice deferral or with @ mentions keeps all parts.
        image_deferred_text = bool(image_parts) and has_voice_policy and not mention_parts and has_plain_input
        image_only = bool(image_parts) and (image_deferred_text or (not has_plain_input and not mention_parts))
        self.media_only = image_only or (bool(media_parts) and not has_plain_input and not mention_parts)
        raw_deferred_text = message_chain.get_plain_text().strip() if image_deferred_text else ""
        self.raw_deferred_text = raw_deferred_text
        if image_deferred_text:
            derive = getattr(message_chain, "derive", None)
            message_chain = derive(image_parts) if callable(derive) else MessageChain(chain=image_parts)
        elif not image_only:
            from .core_reply_reaction_delivery import capture_core_reaction_intent
            capture_core_reaction_intent(tool._event, message_chain)
            from .core_reply_voice_authoring import author_core_voice_message
            await author_core_voice_message(tool._event, message_chain)
            from .core_reply_voice import capture_core_voice_message
            message_chain = capture_core_voice_message(tool._event, message_chain)
        from .core_reply_image_review_gate import enforce_group_image_review_gate
        gate_outcome = await enforce_group_image_review_gate(
            tool._event,
            message_chain,
            source="send_message_to_user",
            sender_context=self._original,
        )
        if gate_outcome.blocked_count > 0:
            if gate_outcome.message is None:
                raise TaskError(
                    "group_image_review_blocked",
                    gate_outcome.notice or "群聊图片安全审核未通过，已拦截该图片发送。",
                )
            message_chain = gate_outcome.message
        voice_source = message_chain.get_plain_text()
        message_chain = present_core_reply_message(tool._event, message_chain)
        if message_chain is None:
            raise TaskError("core_reply_text_removed", "the configured text rules removed all message content; nothing was sent")
        if state.get("_voice_authored") and not image_only:
            object.__setattr__(message_chain, "_companion_v2_voice_source", voice_source)
        try:
            await state["_authorize_delivery"]()
        except BaseException:
            try:
                from .core_reply_tracking import observe_core_reply_tool_delivery
                observe_core_reply_tool_delivery(tool._event, "denied")
            except Exception:
                pass
            raise
        key = digest([tool._origin, self._arguments])
        attempts = state.setdefault("_native_send_outcomes", {})
        ambiguous_media = state.get("_native_send_ambiguous_media") or set()
        media_keys = _extract_media_keys(message_chain)
        if (
            state["send_unknown"]
            or attempts.get(key) in {"started", "unknown", "partial_returned"}
            or bool(media_keys and ambiguous_media.intersection(media_keys))
        ):
            raise TaskError("core_reply_delivery_unknown", "the previous native send outcome is unknown; do not replay it")
        callback = state.get("prepare_send")
        if callable(callback) and not image_only:
            from inspect import isawaitable
            message_chain = callback(state["prepared"], message_chain, state["_authorize_delivery"], 0, 1)
            if isawaitable(message_chain):
                message_chain = await message_chain
        elif image_only and (state.get("prepared") or {}).get("channel") == "group":
            from .core_reply_outbound import prepare_core_reply_outbound_message
            message_chain = prepare_core_reply_outbound_message(
                tool._event,
                state["prepared"],
                message_chain,
                force_group_quote_for_media=True,
            )
        from .core_reply_voice import commit_pending_voice_claim, release_pending_voice_claim
        from astrbot.core.message.components import Record
        image_delivery = state.get("_generated_image_delivery")
        returned = 0
        ambiguous_error = None
        progressed_parts = []
        matched_generated_image = False
        # native_reply_messages can return an empty tuple now that a quote or @
        # with no body is dropped. This value is what AstrBot's tool turns into
        # its own reply, and its `if not sent` branch reads a falsy one as
        # "failed to find platform for session ...": consuming the decoration is
        # a no-op success, not a platform failure, so the loop starts from a
        # truthy result and every real send overwrites it.
        result = True
        for part in native_reply_messages(tool._event, message_chain):
            try:
                await state["_authorize_delivery"]()
                wire = await native_wire_message(tool._event, part)
                assert_core_reply_connection(tool._event)
            except BaseException:
                release_pending_voice_claim(tool._event)
                raise
            if not claim_steering_first_bubble(tool._event):
                release_pending_voice_claim(tool._event)
                raise TaskError("steering_aborted", "turn was interrupted before first bubble")
            mark_steering_side_effect_executed(
                tool._event,
                "send_message_to_user",
                side_effect=SideEffect.MESSAGE_DELIVERY,
                effect="unknown",
            )
            attempts[key] = "started"
            state["send_attempts"] += 1
            tool.observe("started")
            observe_generated_image_send(image_delivery, part, "started", state=state)
            from .core_reply_behavior import observe_core_behavior_delivery
            observe_core_behavior_delivery(tool._event, part, "started")
            part_has_record = any(isinstance(component, Record) for component in getattr(part, "chain", ()))
            try:
                if getattr(getattr(tool._event, "platform_meta", None), "name", None) == "discord":
                    result = await send_discord_core_reply(tool._event, state, wire)
                else:
                    result = await self._original.send_message(session, wire)
            except BaseException as error:
                if _is_definite_platform_rejection(error):
                    release_pending_voice_claim(tool._event)
                    attempts[key] = "partial_returned" if (returned or ambiguous_error is not None) else "failed"
                    state["send_failed"] += 1
                    tool.observe("failed")
                    observe_generated_image_send(image_delivery, part, "failed", state=state)
                    observe_core_behavior_delivery(tool._event, part, "failed")
                    tool.observe("finished")
                    raise
                attempts[key] = "unknown"
                if is_ambiguous_onebot_send_error(error):
                    state["send_ambiguous_ack"] = state.get("send_ambiguous_ack", 0) + 1
                    part_media_keys = _extract_media_keys(part)
                    if part_media_keys:
                        state.setdefault("_native_send_ambiguous_media", set()).update(part_media_keys)
                    if part_has_record:
                        commit_pending_voice_claim(tool._event)
                    record_qq = state.get("_record_qq_send")
                    if callable(record_qq):
                        try:
                            record_qq(None, had_record=part_has_record)
                        except TypeError:
                            record_qq()
                    if observe_generated_image_send(image_delivery, part, "ambiguous_ack", state=state):
                        matched_generated_image = True
                    tool.observe("unknown", continuing=True, ambiguous=True)
                    observe_core_behavior_delivery(tool._event, part, "unknown")
                    _remember_sent_text(tool._event, part)
                    progressed_parts.append(part)
                    if ambiguous_error is None:
                        ambiguous_error = error
                    continue
                state["send_unknown"] += 1
                tool.observe("unknown")
                observe_generated_image_send(image_delivery, part, "unknown", state=state)
                observe_core_behavior_delivery(tool._event, part, "unknown")
                tool.observe("finished")
                raise
            if result is False:
                release_pending_voice_claim(tool._event)
                attempts[key] = "partial_returned" if (returned or ambiguous_error is not None) else "failed"
                state["send_failed"] += 1
                tool.observe("failed")
                observe_generated_image_send(image_delivery, part, "failed", state=state)
                observe_core_behavior_delivery(tool._event, part, "failed")
                tool.observe("finished")
                raise TaskError("core_reply_platform_unavailable", "AstrBot did not find a platform for this session; nothing was sent")
            state["send_returns"] += 1
            returned += 1
            if part_has_record:
                commit_pending_voice_claim(tool._event)
            record_qq = state.get("_record_qq_send")
            if callable(record_qq):
                try:
                    record_qq(result, had_record=part_has_record)
                except TypeError:
                    record_qq()
            tool.observe("returned", result=result)
            if observe_generated_image_send(image_delivery, part, "returned", state=state):
                matched_generated_image = True
            observe_core_behavior_delivery(tool._event, part, "returned")
            state["_notify_sent"](sent_core_text(part))
            _remember_sent_text(tool._event, part)
            progressed_parts.append(part)
            try:
                from .core_reply_reaction_delivery import observe_core_reaction_returned
                observe_core_reaction_returned(tool._event, part, submit=tool._submit)
            except Exception:
                pass
        if self._explicit_finish_turn is not None:
            state["_last_native_send_finish_turn"] = self._explicit_finish_turn
        if progressed_parts:
            progressed_chain = [item for part in progressed_parts for item in (getattr(part, "chain", ()) or ())]
            delivered_text = " ".join(
                text for part in progressed_parts if (text := part.get_plain_text().strip())
            ).strip()
            mention_targets = tuple(
                str(getattr(p, "qq", "") or getattr(p, "account", "") or "").strip()
                for p in progressed_chain
                if isinstance(p, At) and str(getattr(p, "qq", "") or getattr(p, "account", "") or "").strip()
            )
            has_mention = bool(mention_targets) or any(isinstance(p, AtAll) for p in progressed_chain)
            has_media = any(
                isinstance(p, Image) or getattr(getattr(p, "type", None), "name", None) in {"Image", "Record", "Video", "File"}
                for p in progressed_chain
            )
            has_text = bool(delivered_text)
            channel = str((state.get("prepared") or {}).get("channel") or "")
            if self._explicit_finish_turn is not None:
                effective_finish_turn = self._explicit_finish_turn
            elif not has_text and not has_mention:
                effective_finish_turn = False
            elif has_mention or channel == "group":
                effective_finish_turn = True
            else:
                effective_finish_turn = False
            modality = "media_only" if (has_media and not has_text and not has_mention) else "message"
            from .core_reply_idempotency import record_turn_delivery
            record_turn_delivery(
                tool._event,
                tool=tool.name,
                target_session=str(session),
                current_session=tool._origin,
                modality=modality,
                has_text=has_text,
                has_mention=has_mention,
                mention_targets=mention_targets,
                has_media=has_media,
                has_generated_image=matched_generated_image,
                text=delivered_text,
                finish_turn=effective_finish_turn,
                confirmed=True,
            )
            if ambiguous_error is not None:
                # Reflect whether any text/mention part actually reached the wire
                # so mixed [Image, Plain] calls never swallow unsent captions.
                self.media_only = bool(has_media and not has_text and not has_mention)
                attempts[key] = "unknown"
                tool.observe("finished", continuing=True)
                raise ambiguous_error
            attempts[key] = "returned"
            self.delivered_plain = bool(returned and not image_only and message_chain.get_plain_text().strip())
            _remember_sent_text(tool._event, message_chain)
            self.delivery_summary = {
                "returned": returned,
                "has_text": has_text,
                "has_mention": has_mention,
                "mention_targets": mention_targets,
                "has_media": has_media,
                "text": delivered_text,
                "image_deferred_text": image_deferred_text,
                "raw_deferred_text": raw_deferred_text,
                "effective_finish_turn": effective_finish_turn,
            }
        elif ambiguous_error is not None:
            attempts[key] = "unknown"
            tool.observe("finished", continuing=True)
            raise ambiguous_error
        else:
            attempts[key] = "returned"
            self.delivered_plain = False
        try:
            from .core_reply_reactions import observe_core_media_send_returned
            observe_core_media_send_returned(tool._event, message_chain, submit=tool._submit)
        except Exception:
            pass
        try:
            from .core_reply_external_images import observe_external_media_send_returned
            observe_external_media_send_returned(tool._event, message_chain, submit=tool._submit)
        except Exception:
            pass
        tool.observe("finished")
        return result


def _remember_sent_text(event, message):
    from .core_reply_idempotency import remember_native_tool_message
    remember_native_tool_message(event, message)
    text = message.get_plain_text().strip()
    if text:
        key = "_send_message_to_user_current_session_plain_texts"
        texts = event.get_extra(key, [])
        texts = list(texts) if isinstance(texts, list) else []
        if text not in texts:
            texts.append(text)
            event.set_extra(key, texts)


class CurrentReplySendTool(SendMessageToUserTool):
    """Preserve AstrBot component building, media resolution and deduplication."""

    def __init__(self, original, event, state, submit):
        params = deepcopy(original.parameters)
        props = params.get("properties") if isinstance(params, dict) else None
        host_supports_end_turn = isinstance(props, dict) and "end_turn" in props
        description = original.description
        if state["prepared"].get("channel") == "group":
            description += ("\n日常聊天与纯文字解释直接写在最终回复。"
                            "需要投递媒体、真实 @ 艾特某位成员或单独发送进度时，可使用此工具。")
        description += ("\n最终回复不要复述已送达的正文或语音，只补充对方还没收到的新内容。"
                        "已经答完整时可以直接结束，避免换几个字再说一遍。")
        if host_supports_end_turn:
            description += ("若向当前会话发送后本轮已答完整，可传入 end_turn=true 直接结束"
                            "（或仅输出 <pc_turn_done/> 静默结束）；"
                            "若还需在最终回复补充独立新内容请传 end_turn=false。")
        else:
            description += ("无须补充新内容时仅输出 <pc_turn_done/> 静默结束；"
                            "若还需在最终回复补充独立新内容，请显式传入 finish_turn=false。")
            if isinstance(params, dict):
                props = params.setdefault("properties", {})
                if isinstance(props, dict) and "finish_turn" not in props:
                    props["finish_turn"] = {
                        "type": "boolean",
                        "description": (
                            "可选。向当前会话发送正文或 @ 提及（mention_user）时默认为 true"
                            "（表示本轮已答完整，调用后仅输出 <pc_turn_done/> 静默结束）；"
                            "仅当只发送纯媒体或阶段进度提示、且仍需在最终回复补充独立新内容时设为 false。"
                        ),
                    }
        super().__init__(name=original.name, description=description,
                         parameters=params, active=original.active,
                         handler_module_path=original.handler_module_path)
        self._original, self._event, self._state = original, event, state
        self._prepared, self._origin, self._submit = state["prepared"], event.unified_msg_origin, submit
        self._host_supports_end_turn = host_supports_end_turn
        self._turn_control_param = "end_turn" if host_supports_end_turn else "finish_turn"

    def assert_current(self):
        if (self._event.get_extra(CORE_REPLY_CONTEXT_EXTRA) is not self._state
                or self._state.get("prepared") is not self._prepared
                or self._event.unified_msg_origin != self._origin):
            raise TaskError("core_reply_tool_event_changed", "the admitted native reply event changed")
        assert_core_reply_connection(self._event)

    @classmethod
    def bind_cached(cls, original, event, state, submit) -> "CurrentReplySendTool":
        """Clone a cached Pydantic-validated send tool prototype and bind only per-event state."""
        channel = str(state["prepared"].get("channel") or "")
        try:
            params_key = json.dumps(original.parameters, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        except (TypeError, ValueError):
            params_key = id(original.parameters)
        cache_key = (
            cls,
            original.name,
            original.description,
            params_key,
            bool(original.active),
            original.handler_module_path,
            channel,
        )
        with _SEND_TOOL_PROTOTYPE_LOCK:
            prototype = _SEND_TOOL_PROTOTYPES.get(cache_key)
        if prototype is None:
            # Construct via cls.__init__ once per signature so any subclass or upstream
            # description/schema enrichments are captured into the cached prototype.
            constructed = cls(original, event, state, submit)
            cached_proto = copy(constructed)
            cached_proto.parameters = _clone_json_value(constructed.parameters)
            cached_proto._original = cached_proto._event = cached_proto._state = None
            cached_proto._prepared = cached_proto._origin = cached_proto._submit = None
            with _SEND_TOOL_PROTOTYPE_LOCK:
                if len(_SEND_TOOL_PROTOTYPES) >= _SEND_TOOL_PROTOTYPES_MAX:
                    oldest = next(iter(_SEND_TOOL_PROTOTYPES))
                    _SEND_TOOL_PROTOTYPES.pop(oldest, None)
                _SEND_TOOL_PROTOTYPES[cache_key] = cached_proto
            return constructed
        bound = copy(prototype)
        bound.parameters = _clone_json_value(prototype.parameters)
        bound._original, bound._event, bound._state = original, event, state
        bound._prepared, bound._origin, bound._submit = state["prepared"], event.unified_msg_origin, submit
        return bound

    def observe(self, stage, result=None, *, continuing=False, ambiguous=False):
        notify = self._state["_notify_delivery"]
        if continuing or ambiguous:
            try:
                notify(stage, continuing=continuing, ambiguous=ambiguous)
            except TypeError:
                try:
                    notify(stage, continuing=continuing)
                except TypeError:
                    notify(stage)
        else:
            notify(stage)
        if stage != "finished":
            try:
                from .core_reply_tracking import observe_core_reply_tool_delivery
                obs_stage = "ambiguous_ack" if (ambiguous and stage == "unknown") else stage
                observe_core_reply_tool_delivery(
                    self._event,
                    obs_stage,
                    result=result,
                    continuing=continuing,
                )
            except Exception:
                pass

    async def call(self, context, **kwargs):
        self.assert_current()
        if getattr(context.context, "event", None) is not self._event:
            raise TaskError("core_reply_tool_event_mismatch", "native send belongs to another event")
        selected = kwargs.get("session") or self._origin
        if selected != self._origin:
            try:
                target = MessageSession.from_str(selected) if isinstance(selected, str) else selected
            except Exception:
                raise TaskError("core_reply_tool_target_changed", "native reply tools require the current session") from None
            if str(target) != self._origin:
                raise TaskError("core_reply_tool_target_changed", "native reply tools require the current session")
        raw_finish_turn = kwargs.pop("finish_turn", None)
        raw_end_turn = kwargs.get("end_turn", None)
        finish_turn = raw_finish_turn if isinstance(raw_finish_turn, bool) else None
        end_turn = raw_end_turn if isinstance(raw_end_turn, bool) else None
        effective_finish_turn = end_turn if end_turn is not None else finish_turn
        if self._host_supports_end_turn:
            if end_turn is None and finish_turn is not None:
                kwargs["end_turn"] = finish_turn
            elif "end_turn" in kwargs and end_turn is None:
                kwargs.pop("end_turn", None)
        else:
            kwargs.pop("end_turn", None)
        # Copy only the two per-call context objects. Shared Context and tool
        # instances remain untouched, including during concurrent tool calls.
        local = copy(context)
        local.context = copy(context.context)
        sender = _CurrentReplyContext(
            context.context.context,
            self,
            deepcopy(kwargs.get("messages")),
            finish_turn=effective_finish_turn,
        )
        local.context.context = sender
        try:
            result = await self._original.call(local, **kwargs)
        except BaseException:
            if sender.error is not None and is_ambiguous_onebot_send_error(sender.error):
                if sender.raw_deferred_text:
                    key = "_send_message_to_user_current_session_plain_texts"
                    texts = self._event.get_extra(key, [])
                    if isinstance(texts, list) and sender.raw_deferred_text in texts:
                        self._event.set_extra(key, [item for item in texts if item != sender.raw_deferred_text])
                return _format_ambiguous_delivery_receipt(sender.error, media_only=sender.media_only)
            raise
        # Newer SDK tools turn send exceptions into strings. Keep the original
        # authority/unknown-outcome error authoritative across SDK versions,
        # except for ambiguous OneBot/NTQQ soft-ack errors (such as result=241)
        # where returning a neutral structured receipt avoids false failure claims
        # and duplicate retries.
        if sender.error is not None:
            if is_ambiguous_onebot_send_error(sender.error):
                if sender.raw_deferred_text:
                    key = "_send_message_to_user_current_session_plain_texts"
                    texts = self._event.get_extra(key, [])
                    if isinstance(texts, list) and sender.raw_deferred_text in texts:
                        self._event.set_extra(key, [item for item in texts if item != sender.raw_deferred_text])
                return _format_ambiguous_delivery_receipt(sender.error, media_only=sender.media_only)
            raise sender.error
        summary = sender.delivery_summary
        if isinstance(summary, dict) and isinstance(result, str) and not result.lower().startswith("error:"):
            if summary.get("image_deferred_text"):
                deferred = summary.get("raw_deferred_text") or ""
                if deferred:
                    key = "_send_message_to_user_current_session_plain_texts"
                    texts = self._event.get_extra(key, [])
                    if isinstance(texts, list) and deferred in texts:
                        self._event.set_extra(key, [item for item in texts if item != deferred])
                return (
                    f"{result}\n[已送达当前会话 · 仅图片] 图片已发出（仍处同一轮回复，对方未发新消息），"
                    "顺着对方刚才的话头自然补一句配文收尾即可，无需再调 send_message_to_user。"
                )
            if summary.get("effective_finish_turn"):
                parts = []
                if summary.get("mention_targets"):
                    parts.append("@" + "/".join(summary["mention_targets"]))
                elif summary.get("has_mention"):
                    parts.append("@全体")
                if summary.get("text"):
                    preview = summary["text"][:40] + ("…" if len(summary["text"]) > 40 else "")
                    parts.append(f"正文「{preview}」")
                if summary.get("has_media"):
                    parts.append("含媒体")
                detail = "，".join(parts) or "正文"
                return (
                    f"{result}\n[已送达当前会话] 本轮消息已直接送达（{detail}），"
                    "请勿再复述、改写或重复提醒；如无全新信息，请仅输出 <pc_turn_done/> 静默结束本轮。"
                )
            if summary.get("has_media") and not summary.get("has_text") and not summary.get("has_mention"):
                return (
                    f"{result}\n[已送达当前会话 · 仅媒体] 媒体已发出（仍处同一轮回复，对方未发新消息），"
                    "顺着对方刚才的话头自然补一句配文收尾即可，无需再调 send_message_to_user。"
                )
            return (
                f"{result}\n[已送达当前会话] 正文已送达；若本轮已答完整请仅输出 <pc_turn_done/> 静默结束，"
                "切勿复述已发送的正文。"
            )
        return result


_SEND_TOOL_PROTOTYPE_LOCK = threading.Lock()
_SEND_TOOL_PROTOTYPES: dict[tuple, CurrentReplySendTool] = {}
_SEND_TOOL_PROTOTYPES_MAX = 64


def clear_core_reply_send_tool_cache() -> None:
    """Clear cached CurrentReplySendTool prototypes (primarily for test isolation)."""
    with _SEND_TOOL_PROTOTYPE_LOCK:
        _SEND_TOOL_PROTOTYPES.clear()


def inject_core_reply_send_tool(event, req, *, submit=None):
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    tools = getattr(getattr(req, "func_tool", None), "tools", ())
    if not isinstance(state, dict) or not tools:
        return False
    replacements = []
    for tool in tools:
        original = tool._original if isinstance(tool, CurrentReplySendTool) else tool
        replacements.append(CurrentReplySendTool.bind_cached(original, event, state, submit)
                            if isinstance(original, SendMessageToUserTool) and original.handler is None else tool)
    if any(new is not old for new, old in zip(replacements, tools)):
        req.func_tool = _build_fast_toolset(replacements)
        return True
    return False
