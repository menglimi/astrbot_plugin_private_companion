"""Let a turn say one thing, even when a tool round writes prose first.

AstrBot delivers a model round's text *before* it runs that round's tools, so a
turn that calls a tool and then answers says the tool-step prose and then the
answer.  The gate watches each round's model response stream:

* a round the host will dispatch a tool for -- the host's own predicate, the
  normalized tool call names it checks before running tools -- wrote a draft: its
  text is withheld from that round, streamed fragments included, and kept as the
  turn's draft candidate;
* a round without tool calls is the answer: its text is delivered unchanged and
  the draft is dropped, even when the two are word for word the same;
* a turn that ends without any text still delivers the retained draft once,
  unless the group participation decision explicitly chose to keep listening.

Withheld text goes back on the response object before the SDK dispatches the tool,
so the assistant history and the tool call IDs and arguments keep exactly what the
model said. A listening decision removes only fully withheld prose from this
turn's tool messages, keeping their calls, results and reasoning intact.
Every step fails open: when the gate cannot be installed, or a
decision raises, the round behaves exactly as it does without the gate.

The turn can also end *without* a final round: the step budget runs out, the user
stops the turn, the provider raises, or the provider answers with an error.  Each
of those exits releases the draft exactly once -- through the next round when one
exists, through the event when none does -- because a turn that wrote something
must never send nothing unless it chose to keep listening.

Why the response stream and not the yielded items: ``on_agent_begin`` -- the first
hook that carries the run context -- fires from inside the first ``step()`` call,
so a wrapper installed there can only see the second round on.  The response
stream is looked up after that hook, which is the one point that still sees the
round that writes the draft.

Known limitation: with true incremental streaming the downstream publishes every
fragment as it arrives, so a tool round whose prose differs from the answer still
sends two messages.  The gate only withholds text it can put back; it never
withholds fragments that already reached the reader.
"""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Mapping
import copy
import logging
import re
from types import SimpleNamespace

CORE_TURN_GATE_EXTRA = "_companion_v2_core_turn_gate"
RESPONSE_STREAM = "_iter_llm_responses_with_fallback"
STEP = "step"
# Only plain text is a draft.  A round that also carries a mention or a quote is
# shown as it is: losing the mention with the prose is worse than a second
# message, so the gate would rather not fix that round at all.
TEXT_COMPONENTS = frozenset({"Plain"})
DECORATION_COMPONENTS = frozenset({"At", "Reply"})
# Once an incremental round with tools attached streams this many visible prose
# characters (or emits an explicit multi-bubble split / completed voice reply
# tag / completed first user-facing sentence >= 18 visible chars) without any
# tool-call delta, release held fragments immediately so normal chat turns
# stream live while short tool-transition drafts stay withheld.
SAFE_NON_TOOL_PROSE_CHARS = 64
SAFE_FIRST_BUBBLE_PROSE_CHARS = 18
_GATE_VOICE_CLOSE_RE = re.compile(r"(?:<|＜|&lt;)\s*/\s*(?:p[\s._-]*c{1,2}[\s._-]*(?:tts|voice)|tts)\s*(?:>|＞|&gt;)", re.I)
_GATE_OPAQUE_BLOCK_RE = re.compile(
    r"<(?:think|thinking|pc_meta|pc_reaction_expression|pc_instr|pc_member_safety|personality_sync)\b[^>]*>.*?"
    r"</(?:think|thinking|pc_meta|pc_reaction_expression|pc_instr|pc_member_safety|personality_sync)\s*>",
    re.I | re.S,
)
_GATE_OPAQUE_OPEN_TAIL_RE = re.compile(
    r"<(?:think|thinking|pc_meta|pc_reaction_expression|pc_instr|pc_member_safety|personality_sync)\b.*$",
    re.I | re.S,
)
_GATE_TAG_STRIP_RE = re.compile(r"<[^<>]{1,120}>")
_GATE_UNCLOSED_TAG_TAIL_RE = re.compile(r"<[^<>]{0,120}$")
_GATE_SENTENCE_END_RE = re.compile(r"[。？！?!~～…\n]")

logger = logging.getLogger(__name__)
_NO_DISPATCH_OBSERVER_WARNED_SESSIONS: dict[str, None] = {}
_MAX_NO_DISPATCH_WARN_SESSIONS = 512


def _session_warn_key(event) -> str:
    origin = getattr(event, "unified_msg_origin", None)
    if isinstance(origin, str) and origin.strip():
        return origin.strip()
    return f"event:{id(event)}"


def _turn_expects_tools(event, run_context) -> bool:
    """Return False when the turn clearly has no tools mounted or Laya expects no tools."""
    if _laya_declares_no_tools(event):
        return False
    runner = discover_runner(event, run_context)
    if runner is not None:
        return _runner_has_tools(runner)
    from .core_reply import CORE_REPLY_CONTEXT_EXTRA
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA) if hasattr(event, "get_extra") else None
    if isinstance(core, Mapping):
        req = core.get("_active_provider_request")
        if req is not None:
            tools = getattr(getattr(req, "func_tool", None), "tools", None)
            if tools is not None:
                return bool(tools)
    return True


def _log_no_dispatch_observer(event, run_context) -> None:
    """Emit DEBUG for non-tool turns and rate-limit WARN to once per session."""
    if not _turn_expects_tools(event, run_context):
        logger.debug("[CompanionV2] 非工具轮跳过工具轮文本闸门 reason=no_dispatch_observer")
        return
    key = _session_warn_key(event)
    if key in _NO_DISPATCH_OBSERVER_WARNED_SESSIONS:
        logger.debug(
            "[CompanionV2] 工具轮文本闸门不可用（同会话已告警一次，降噪为 DEBUG） reason=no_dispatch_observer session=%s",
            key,
        )
        return
    if len(_NO_DISPATCH_OBSERVER_WARNED_SESSIONS) >= _MAX_NO_DISPATCH_WARN_SESSIONS:
        _NO_DISPATCH_OBSERVER_WARNED_SESSIONS.pop(next(iter(_NO_DISPATCH_OBSERVER_WARNED_SESSIONS)))
    _NO_DISPATCH_OBSERVER_WARNED_SESSIONS[key] = None
    logger.warning("[CompanionV2] 工具轮文本闸门不可用 reason=no_dispatch_observer session=%s", key)


def install_core_reply_turn(event, run_context):
    """Attach the round gate to this turn's runner.  Returns None when unusable."""
    try:
        from .core_reply import CORE_REPLY_CONTEXT_EXTRA
        from .core_reply_tool_dispatch import CORE_TOOL_DISPATCH_EXTRA
        existing = turn_gate(event)
        if not isinstance(event.get_extra(CORE_REPLY_CONTEXT_EXTRA), dict):
            _finish_gate(existing)
            return None
        if not isinstance(event.get_extra(CORE_TOOL_DISPATCH_EXTRA), dict):
            # The dispatch observer owns the point where withheld text goes back
            # before the tool runs; without it the gate could only corrupt history.
            _finish_gate(existing)
            _log_no_dispatch_observer(event, run_context)
            return None
        runner = discover_runner(event, run_context)
        if runner is None:
            _finish_gate(existing)
            logger.warning("[CompanionV2] 工具轮文本闸门不可用 reason=hook_missing")
            return None
        if isinstance(existing, dict):
            if (not existing.get("closed") and existing.get("runner") is runner
                    and not _turn_over(existing)):
                _maybe_reset_for_steered_continuation(existing, trigger="reinstall")
                return existing
            # The previous turn on this event ended without the runner reporting
            # done; drop its wrapper before this turn installs its own.
            _finish_gate(existing)
        source = getattr(runner, RESPONSE_STREAM, None)
        source_step = getattr(runner, STEP, None)
        if not callable(source) or not callable(getattr(runner, "_handle_function_tools", None)):
            logger.warning("[CompanionV2] 工具轮文本闸门不可用 reason=no_response_stream")
            return None
        downstream_buffered = (not getattr(runner, "streaming", False)) or _downstream_buffers(event)
        has_tools = _runner_has_tools(runner)
        no_tools_expected = _laya_declares_no_tools(event)
        gate = {"runner": runner, "run_context": run_context, "event": event, "methods": {},
                "downstream_buffered": downstream_buffered,
                "hold_fragments": downstream_buffered or (has_tools and not no_tools_expected), "draft": None,
                "withheld_rounds": [],
                "emitted": False, "blank": None, "failed": False, "rounds_with_tools": 0,
                "deferred": 0, "released": 0, "restored": False, "closed": False,
                "had_tools": has_tools,
                "seen_follow_up_seq": _follow_up_seq(runner),
                "seen_follow_up_marker": _pending_follow_up_marker(runner),
                "steered_continuations": 0}

        async def gated_responses(*args, **kwargs):
            _maybe_reset_for_steered_continuation(gate, trigger="round_begin")
            try:
                async for response in _turn_round(gate, source(*args, **kwargs)):
                    yield response
            except (GeneratorExit, asyncio.CancelledError):
                # The SDK stops reading a round once it has the response it needs.
                # That is normal: keep the wrapper and the withheld text for the
                # tool dispatch that follows, and let the turn close out.
                raise
            except BaseException as error:
                if _is_steering_interrupt(error):
                    # Host steering preempted this round to restart _step() with
                    # queued follow-ups. Reset per-continuation state and keep the
                    # gate installed so the steered continuation delivers cleanly.
                    _reset_gate_for_steered_continuation(gate, trigger="round_steering_interrupt")
                    raise
                # A provider that raises ends the turn here.  The draft is the
                # only thing the turn said, so it goes out before the error
                # unless this turn was already discarded (soft barge-in/recall).
                if _is_turn_discarded(event):
                    gate["draft"] = None
                else:
                    await _send_draft(gate, "provider_error")
                _finish_gate(gate)
                raise
            finally:
                if _done(runner) and not _has_pending_follow_ups(runner):
                    _finish_gate(gate)

        async def gated_step(*args, **kwargs):
            _maybe_reset_for_steered_continuation(gate, trigger="step_begin")
            observed_protocol = None
            try:
                async for item in source_step(*args, **kwargs):
                    if observed_protocol is None:
                        observed_protocol = _step_item_protocol(item)
                    if _is_cancelled_step_item(item, runner):
                        if _is_turn_discarded(event):
                            gate["draft"] = None
                        else:
                            # The abort/cancel response is not delivered as text; release the
                            # draft before it so the turn is not silent.
                            for extra in _draft_agent_responses(
                                gate,
                                "aborted",
                                use_runner_events=_uses_runner_events(runner, observed_protocol),
                            ):
                                yield extra
                    yield item
            except (GeneratorExit, asyncio.CancelledError):
                raise
            except BaseException as error:
                if _is_steering_interrupt(error):
                    _reset_gate_for_steered_continuation(gate, trigger="step_steering_interrupt")
                    raise
                if _is_turn_discarded(event):
                    gate["draft"] = None
                else:
                    await _send_draft(gate, "step_error")
                _finish_gate(gate)
                raise
            if _has_pending_follow_ups(runner):
                _maybe_reset_for_steered_continuation(gate, trigger="step_end_pending_follow_up")
                return
            if _turn_over(gate):
                # The step budget ran out (or the runner finished) with no round
                # left to carry the draft: say it now, once.
                if _is_turn_discarded(event):
                    gate["draft"] = None
                else:
                    reason = "aborted" if _aborted(runner) else "turn_end"
                    for extra in _draft_agent_responses(
                        gate,
                        reason,
                        use_runner_events=_uses_runner_events(runner, observed_protocol),
                    ):
                        yield extra
                _finish_gate(gate)
            else:
                _maybe_reset_for_steered_continuation(gate, trigger="step_end")

        local = getattr(runner, "__dict__", {})
        gate["methods"][RESPONSE_STREAM] = (RESPONSE_STREAM in local, local.get(RESPONSE_STREAM),
                                            gated_responses)
        if callable(source_step):
            gate["methods"][STEP] = (STEP in local, local.get(STEP), gated_step)
        try:
            setattr(runner, RESPONSE_STREAM, gated_responses)
            if callable(source_step):
                setattr(runner, STEP, gated_step)
        except Exception as error:
            _finish_gate(gate)
            logger.warning("[CompanionV2] 工具轮文本闸门不可用 reason=install_failed error_type=%s",
                           type(error).__name__)
            return None
        event.set_extra(CORE_TURN_GATE_EXTRA, gate)
        return gate
    except Exception as error:
        logger.warning("[CompanionV2] 工具轮文本闸门不可用 reason=install_failed error_type=%s",
                       type(error).__name__)
        return None


def turn_gate(event):
    """The gate installed on this event, if any."""
    getter = getattr(event, "get_extra", None)
    state = getter(CORE_TURN_GATE_EXTRA) if callable(getter) else None
    return state if isinstance(state, dict) else None


def discover_runner(event, run_context):
    """Locate the runner that drives *this* turn, or None.

    The plugin already addresses the active runner this way for tool dispatch,
    call binding and telemetry.  A host that drops that entry leaves all of them
    inert, and the gate follows the same contract instead of guessing from object
    graphs and risking another session's runner.
    """
    from .core_reply_tool_dispatch import active_core_runner
    return active_core_runner(event, run_context)


def restore_core_turn_text(event):
    """Put withheld text back.  Safe to call at any time, including never withheld."""
    gate = turn_gate(event)
    if isinstance(gate, dict):
        _restore_blank(gate)


def _is_skipped(event):
    from .core_reply import CORE_REPLY_CONTEXT_EXTRA
    getter = getattr(event, "get_extra", None)
    core = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
    return isinstance(core, dict) and core.get("group_participation", {}).get("mode") == "skip"


def _is_turn_discarded(event):
    from .core_reply import is_core_reply_turn_discarded
    return is_core_reply_turn_discarded(event)


def _clear_response_text(response):
    # Detach first: completion_text setters can rewrite the attached chain.
    response.result_chain = None
    response.completion_text = ""


def _without_text(content):
    if isinstance(content, str):
        return None
    return [part for part in content or () if getattr(part, "type", None) != "text"] or None


def _tool_batches(runner):
    batches = getattr(getattr(runner, "req", None), "tool_calls_result", None)
    if batches is None:
        return ()
    return tuple(batches) if isinstance(batches, (list, tuple)) else (batches,)


def _bind_completed_tool_batches(gate):
    batches = _tool_batches(gate.get("runner"))
    for withheld in gate.get("withheld_rounds", ()):
        index = withheld.get("batch_index")
        if index is not None and index < len(batches) and "message" not in withheld:
            withheld["message"] = batches[index].tool_calls_info


def begin_core_reply_tool_batch(event, response):
    """Bind withheld prose to the batch AstrBot is actually about to execute.

    The host appends one ToolCallsResult after dispatch returns. Its request's
    batch list survives context compression, and tool_calls_info is also the
    object appended to run_context.messages. Response identity stays stable
    when skills_like replaces the selected call IDs with executable calls.
    """
    gate = turn_gate(event)
    if gate is None:
        return
    _bind_completed_tool_batches(gate)
    for withheld in gate.get("withheld_rounds", ()):
        if withheld["response"] is response:
            withheld["batch_index"] = len(_tool_batches(gate.get("runner")))
            return


def discard_skipped_core_reply(event):
    """Discard this turn's fully withheld prose after a valid listening choice.

    Calls and results stay paired. Existing messages and rounds that exposed
    text incrementally, media, mentions or quotes are never rewritten.
    """
    if not _is_skipped(event):
        return False
    gate = turn_gate(event)
    if gate is None:
        return True
    gate["draft"] = None
    pending = gate.get("blank")
    if pending:
        _clear_response_text(pending[0])
        gate["blank"] = None
    # AstrBot appends each tool_calls_info object to run_context.messages too;
    # updating that object changes both histories without indexing a list that
    # context compression can shorten or replace.
    _bind_completed_tool_batches(gate)
    for withheld in gate.get("withheld_rounds", ()):
        _clear_response_text(withheld["response"])
        message = withheld.get("message")
        if message is not None:
            message.content = _without_text(message.content)
    return True


async def close_core_reply_turn(event, response=None, *, release=False):
    """Close the turn's gate: never leave withheld text or a wrapper behind.

    ``release`` is set by the agent-done hook, the one exit that knows the turn is
    over.  A send hook also calls this to clean up, but a send can happen in the
    middle of a tool turn, so it must not release or close anything early.
    """
    discard_skipped_core_reply(event)
    gate = turn_gate(event)
    if not isinstance(gate, dict) or gate.get("closed"):
        return
    runner = gate.get("runner")
    if _has_pending_follow_ups(runner):
        _maybe_reset_for_steered_continuation(
            gate,
            trigger="release_pending_follow_up" if release else "close_pending_follow_up",
        )
        return
    if release:
        if _is_turn_discarded(event):
            gate["draft"] = None
        elif _should_release_on_close(gate, response):
            await _send_draft(gate, "turn_end")
        elif gate.get("draft"):
            # The final answer is being delivered; the draft is superseded.
            gate["draft"] = None
            logger.info("[CompanionV2] 工具轮正文被最终回答取代 reason=answer_wins")
    if _turn_over(gate):
        _finish_gate(gate)
        if gate.get("rounds_with_tools") or gate.get("released") or gate.get("failed"):
            logger.info("[CompanionV2] 工具轮文本闸门结束 rounds_with_tools=%s deferred=%s "
                        "released=%s emitted=%s failed=%s", gate.get("rounds_with_tools"),
                        gate.get("deferred"), gate.get("released"), gate.get("emitted"),
                        gate.get("failed"))
    else:
        _restore_blank(gate)
        _maybe_reset_for_steered_continuation(gate, trigger="close_continue")


def _snapshot_chain(chain):
    if chain is None:
        return None
    parts = getattr(chain, "chain", None)
    if not isinstance(parts, list):
        return copy.copy(chain)
    cloned_parts = [copy.copy(part) for part in parts]
    derive = getattr(chain, "derive", None)
    if callable(derive):
        return derive(cloned_parts)
    cloned_chain = copy.copy(chain)
    cloned_chain.chain = cloned_parts
    return cloned_chain


def _snapshot_chunk(response):
    """Clone a streamed chunk so provider-side object reuse cannot mutate held fragments."""
    try:
        snap = copy.copy(response)
    except Exception:
        return response
    chain = getattr(snap, "result_chain", None)
    if chain is not None:
        try:
            snap.result_chain = _snapshot_chain(chain)
        except Exception:
            pass
    for attr in ("tools_call_name", "tools_call_ids"):
        value = getattr(snap, attr, None)
        if isinstance(value, list):
            try:
                setattr(snap, attr, list(value))
            except Exception:
                pass
    args_value = getattr(snap, "tools_call_args", None)
    if isinstance(args_value, list):
        try:
            snap.tools_call_args = [
                dict(item) if isinstance(item, dict) else copy.copy(item)
                for item in args_value
            ]
        except Exception:
            pass
    extra_value = getattr(snap, "tools_call_extra_content", None)
    if isinstance(extra_value, dict):
        try:
            snap.tools_call_extra_content = dict(extra_value)
        except Exception:
            pass
    return snap


async def _turn_round(gate, source):
    """Decide what one model round may show, then yield exactly that."""
    fragments, final = [], None
    hold_round = _hold_round_fragments(gate)
    adaptive_release = (
        hold_round
        and not gate.get("downstream_buffered")
        and bool(getattr(gate.get("runner"), "streaming", False))
    )
    saw_tool_chunk = False
    accumulated_text: list[str] = []
    seg_probe = None
    seg_filter = None
    segment_ready = False
    if adaptive_release:
        seg_policy = _incremental_segmentation_policy(gate.get("event"))
        if seg_policy is not None:
            try:
                from companion_v2.conversation.stream_segments import TextSegmentStream
                from companion_v2.conversation.text_processing import InternalExpressionProtocolFilter
                seg_probe = TextSegmentStream(seg_policy)
                seg_filter = InternalExpressionProtocolFilter()
            except Exception:
                seg_probe = None
                seg_filter = None
    try:
        async for response in source:
            if getattr(response, "is_chunk", False):
                if _is_skipped(gate.get("event")):
                    continue
                if _chunk_carries_tool_call(response):
                    saw_tool_chunk = True
                if hold_round:
                    snap = _snapshot_chunk(response)
                    fragments.append(snap)
                    if adaptive_release and not saw_tool_chunk:
                        piece = _text_of(snap)
                        if piece:
                            accumulated_text.append(piece)
                            if seg_probe is not None and seg_filter is not None and not segment_ready:
                                visible_piece = seg_filter.feed(piece)
                                if visible_piece and seg_probe.feed(visible_piece):
                                    segment_ready = True
                            if _prose_crosses_non_tool_threshold(
                                "".join(accumulated_text),
                                segment_ready=segment_ready,
                            ):
                                hold_round = False
                                for held in fragments:
                                    yield held
                                fragments.clear()
                else:
                    yield _snapshot_chunk(response)
                continue
            if final is not None:
                # A provider that ends one round twice is malformed.  Keep the
                # last response -- the newest word -- and say so; never drop it
                # silently.
                logger.warning("[CompanionV2] 工具轮文本闸门同轮出现第二个终响应，保留最后一个 "
                               "reason=extra_final")
            final = response
        if final is None:
            # The stream ended without a final response (stop requested, provider
            # gone).  Show what that round already produced unless discarded.
            if _is_turn_discarded(gate.get("event")):
                gate["draft"] = None
                return
            for response in (() if discard_skipped_core_reply(gate.get("event")) else fragments):
                yield response
            return
        if _is_turn_discarded(gate.get("event")):
            gate["draft"] = None
            return
        try:
            pending = (_round_plan(gate, fragments, final, hold_fragments=hold_round)
                       if not gate.get("failed") or _is_skipped(gate.get("event")) else None)
        except Exception as error:
            # Fail open with everything this round produced -- duplicating is
            # recoverable, swallowing a reply is not.
            gate["failed"] = True
            _restore_blank(gate)
            logger.warning("[CompanionV2] 工具轮文本闸门判定失败 reason=detector_error error_type=%s",
                           type(error).__name__)
            pending = None
        if pending is None:
            # Fail open with everything this round still holds.  (Unwithheld
            # fragments already went out above, so the list is empty then.)
            pending = [*fragments, final]
        for response in pending:
            yield response
    finally:
        if _error_round(final) and not _has_pending_follow_ups(gate.get("runner")):
            # An error response ends the turn without on_agent_done; close here so
            # the next turn on this event installs a fresh gate instead of
            # reusing this one.
            _finish_gate(gate)


def _round_plan(gate, fragments, final, *, hold_fragments=None):
    """The responses this round may expose, after the draft rules are applied."""
    if hold_fragments is None:
        hold_fragments = bool(gate.get("hold_fragments"))
    if discard_skipped_core_reply(gate.get("event")):
        _clear_response_text(final)
        return [final]
    kinds = set()
    for response in (*fragments, final):
        kinds |= _kinds(response)
    visible = bool(kinds - {"none"})
    if _tool_round(final):
        gate["rounds_with_tools"] += 1
        if "media" in kinds:
            # Media is a different delivery, never a repeat.
            if visible:
                gate["draft"], gate["emitted"] = None, True
            return [*fragments, final]
        if "decorated" in kinds:
            # A mention or a quote is part of what the turn said.  Withholding it
            # would drop the mention together with the prose, so show the round
            # as it is; a repeat is recoverable, a lost mention is not.
            if "text" in kinds:
                gate["draft"], gate["emitted"] = None, True
            return [*fragments, final]
        if "text" not in kinds:
            # A tool round without text says nothing that could become a draft.
            return [*fragments, final]
        withheld = {"fragments": fragments, "text": _text_of(final),
                    "chain": _snapshot_chain(getattr(final, "result_chain", None))}
        if hold_fragments:
            # Only the latest draft can be what the turn meant to say.
            gate["draft"], gate["deferred"] = withheld, gate["deferred"] + 1
        else:
            # These fragments already reached the reader; the turn's answer is
            # still the next round's, so nothing is left to release later.
            gate["draft"], gate["emitted"] = None, True
        if not _blank(gate, final):
            # The text could not be withheld, so this round is not a draft: show
            # everything it produced rather than hold a copy that is still live.
            gate["draft"], gate["emitted"] = None, True
            return [*fragments, final]
        if hold_fragments:
            gate.setdefault("withheld_rounds", []).append({"response": final})
        return [final]
    if _error_round(final):
        return _error_plan(gate, fragments, final)
    if not visible and gate["draft"]:
        # The turn ends without text: the draft is the only thing left to say, so
        # say it once rather than not at all.
        released = gate["draft"]
        gate["draft"], gate["emitted"], gate["released"] = None, True, gate["released"] + 1
        logger.info("[CompanionV2] 工具轮正文已释放 reason=released_draft rounds=%s",
                    gate.get("rounds_with_tools"))
        return _draft_responses(released)
    if visible:
        # The answer wins over every draft, including an identical one.
        gate["draft"], gate["emitted"] = None, True
    return [*fragments, final]


def _error_plan(gate, fragments, final):
    """An error round still says the draft the turn already wrote.

    The error response is the round's final response, so the draft rides on it:
    the turn says what it wrote and then what went wrong, instead of dropping the
    draft because the round is not a tool round.
    """
    draft = gate.get("draft")
    if not draft:
        return [*fragments, final]
    gate["draft"], gate["emitted"], gate["released"] = None, True, gate["released"] + 1
    text = _draft_text(draft)
    if text:
        current = getattr(final, "completion_text", "") or ""
        final.completion_text = text + ("\n" + current if current else "")
    logger.info("[CompanionV2] 工具轮正文随错误释放 reason=error_round rounds=%s",
                gate.get("rounds_with_tools"))
    return [*fragments, final]


def _kinds(response):
    """What one response would put on the wire: text, decoration, media, nothing."""
    chain = getattr(response, "result_chain", None)
    components = list(getattr(chain, "chain", None) or ()) if chain is not None else []
    kinds = set()
    for part in components:
        name = getattr(getattr(part, "type", None), "name", None)
        if name in TEXT_COMPONENTS:
            if isinstance(getattr(part, "text", None), str) and part.text.strip():
                kinds.add("text")
        elif name in DECORATION_COMPONENTS:
            kinds.add("decorated")
        else:
            kinds.add("media")
    if not kinds and _text_of(response):
        kinds.add("text")
    return kinds or {"none"}


def _draft_text(draft):
    """The words a withheld draft would say, from its final text or its fragments."""
    text = draft.get("text") or ""
    if text:
        return text
    return "".join(_text_of(fragment) for fragment in draft.get("fragments") or ())


def _draft_responses(draft):
    """The responses that put a withheld draft back on the wire."""
    fragments = list(draft.get("fragments") or ())
    # A streaming round keeps its words in the fragments, so the release has to
    # carry them too: the turn said this, and the assistant history should say so.
    return [*fragments, _release_response(_draft_text(draft), draft.get("chain"))]


_RUNNER_EVENT_TYPES = frozenset({
    "text.delta",
    "reasoning.delta",
    "message.completed",
    "request.started",
    "request.finished",
    "tool.started",
    "tool.progress",
    "tool.finished",
    "tool.rejected",
    "usage.updated",
    "turn.started",
    "turn.prepared",
    "turn.finished",
    "output.ready",
})


def _status_value(status):
    return getattr(status, "value", status)


def _step_item_protocol(item):
    item_type = getattr(item, "type", None)
    if item_type in _RUNNER_EVENT_TYPES:
        return "runner_event"
    if isinstance(item_type, str) and "." in item_type and callable(getattr(item, "model_copy", None)):
        return "runner_event"
    if item_type is not None:
        return "agent_response"
    return None


def _uses_runner_events(runner, observed_protocol=None):
    if observed_protocol == "runner_event":
        return True
    if observed_protocol == "agent_response":
        return False
    if runner is not None and (
        hasattr(runner, "_events") or callable(getattr(runner, "_finish_message", None))
    ):
        try:
            from astrbot.core.agent.events import MessageCompleted  # noqa: F401
            return True
        except ImportError:
            return False
    return False


def _is_cancelled_step_item(item, runner=None):
    item_type = getattr(item, "type", None)
    if item_type == "aborted":
        return True
    if item_type == "turn.finished":
        return _status_value(getattr(getattr(item, "result", None), "status", None)) == "cancelled"
    if _status_value(getattr(item, "status", None)) != "cancelled":
        return False
    if item_type == "message.completed":
        return True
    return _aborted(runner)


def _draft_agent_responses(gate, reason, *, use_runner_events=None):
    """Turn-end release: the draft as agent responses or 4.30 runner events."""
    if _is_turn_discarded(gate.get("event")) or discard_skipped_core_reply(gate.get("event")):
        gate["draft"] = None
        return []
    draft = gate.get("draft")
    if not draft:
        return []
    gate["draft"], gate["emitted"], gate["released"] = None, True, gate["released"] + 1
    logger.info("[CompanionV2] 工具轮正文已释放 reason=%s rounds=%s", reason,
                gate.get("rounds_with_tools"))
    runner = gate.get("runner")
    streaming = bool(getattr(runner, "streaming", False))
    if use_runner_events is None:
        use_runner_events = _uses_runner_events(runner)
    if use_runner_events:
        payloads = _runner_event_responses(draft, streaming=streaming)
        if payloads is not None:
            return payloads
    return _agent_responses(draft, streaming=streaming)


def _runner_event_responses(draft, *, streaming):
    """Build AstrBot 4.30+ ``RunnerEventPayload`` items for a released draft."""
    try:
        from uuid import uuid4
        from astrbot.core.agent.events import MessageCompleted, TextDelta, TurnStatus
        from astrbot.core.agent.output import PlainOutput
    except ImportError:
        return None
    try:
        from astrbot.core.agent_output_content import content_from_chain
    except ImportError:
        content_from_chain = None

    chain = draft.get("chain")
    content = ()
    if chain is not None and getattr(chain, "chain", None) and callable(content_from_chain):
        try:
            content = tuple(content_from_chain(chain))
        except Exception:
            content = ()
    text = _draft_text(draft)
    if not content and text:
        content = (PlainOutput(text=text),)
    if not content:
        return []

    message_id = str(uuid4())
    completed = MessageCompleted(
        message_id=message_id,
        content=content,
        status=TurnStatus.COMPLETED,
    )
    if not streaming:
        return [completed]

    deltas = []
    for fragment in draft.get("fragments") or ():
        chunk_text = _text_of(fragment)
        if chunk_text:
            deltas.append(TextDelta(message_id=message_id, part_index=0, text=chunk_text))
    if not deltas and text:
        deltas.append(TextDelta(message_id=message_id, part_index=0, text=text))
    return [*deltas, completed]


def _agent_responses(draft, *, streaming):
    """The agent responses that carry a draft when no model round is left.

    ``run_agent`` delivers a non-streaming turn from the ``llm_result`` chain and
    a streaming one from ``streaming_delta`` chains; the other type is dropped.
    Exactly one carrier is emitted so the draft is said once, never twice.
    """
    from astrbot.core.agent.response import AgentResponse, AgentResponseData
    from astrbot.core.message.message_event_result import MessageChain
    fragments = list(draft.get("fragments") or ())
    if streaming:
        responses = [AgentResponse(type="streaming_delta",
                                   data=AgentResponseData(chain=chain))
                     for chain in _fragment_chains(fragments)]
        if responses:
            return responses
        text = _draft_text(draft)
        return [AgentResponse(type="streaming_delta",
                              data=AgentResponseData(chain=MessageChain().message(text)))] if text else []
    chain = draft.get("chain")
    text = _draft_text(draft)
    if chain is None or not getattr(chain, "chain", None):
        chain = MessageChain().message(text) if text else None
    if chain is None:
        return []
    return [AgentResponse(type="llm_result", data=AgentResponseData(chain=chain))]


def _fragment_chains(fragments):
    """The chains a held streaming draft already produced, in order."""
    from astrbot.core.message.message_event_result import MessageChain
    chains = []
    for fragment in fragments:
        chain = getattr(fragment, "result_chain", None)
        if chain is None:
            text = _text_of(fragment)
            if not text:
                continue
            chain = MessageChain().message(text)
        chains.append(chain)
    return chains


async def _send_draft(gate, reason):
    """Release the draft through the event when no round is left to carry it."""
    if _is_turn_discarded(gate.get("event")) or discard_skipped_core_reply(gate.get("event")):
        gate["draft"] = None
        return False
    draft = gate.get("draft")
    if not draft:
        return False
    gate["draft"], gate["emitted"], gate["released"] = None, True, gate["released"] + 1
    text = _draft_text(draft)
    logger.info("[CompanionV2] 工具轮正文已释放 reason=%s rounds=%s", reason,
                gate.get("rounds_with_tools"))
    if not text:
        return False
    event = gate.get("event")
    send = getattr(event, "send", None)
    if not callable(send):
        return False
    try:
        chain = draft.get("chain")
        if chain is not None and getattr(chain, "chain", None):
            message = chain
        else:
            from astrbot.core.message.message_event_result import MessageChain
            message = MessageChain().message(text)
        await send(message)
    except Exception as error:
        logger.warning("[CompanionV2] 工具轮正文释放失败 reason=send_failed error_type=%s",
                       type(error).__name__)
        return False
    return True


def _release_response(text, chain):
    """A final response the SDK can finish a round with; it carries no tool call."""
    return SimpleNamespace(role="assistant", completion_text=text, result_chain=chain,
                           is_chunk=False, reasoning_content=None, reasoning_signature=None,
                           usage=None, tools_call_name=[], tools_call_args=[], tools_call_ids=[])


def _tool_round(response):
    """Whether the host will dispatch a tool for this round.

    This is the host's own predicate -- the normalized tool call names it checks
    before running tools -- so the gate cannot disagree with AstrBot about whether
    a round's text is a draft.  It is also provider neutral: every provider shape
    is normalized into these fields before this point, and an error response is
    never a tool round.
    """
    if _error_round(response):
        return False
    return bool(getattr(response, "tools_call_name", None))


def _error_round(response):
    return getattr(response, "role", None) == "err"


def _text_of(response):
    text = getattr(response, "completion_text", None)
    if isinstance(text, str) and text.strip():
        return text
    chain = getattr(response, "result_chain", None)
    getter = getattr(chain, "get_plain_text", None)
    plain = getter() if callable(getter) else ""
    return plain if isinstance(plain, str) else ""


def _blank(gate, response):
    """Withhold this response's text until the tool dispatch puts it back."""
    _restore_blank(gate)
    if gate.get("blank"):
        # The previous response could not be restored; do not withhold another.
        return False
    saved = (getattr(response, "completion_text", ""), getattr(response, "result_chain", None))
    # Record the restore point before mutating: a setter that raises halfway must
    # never leave the chain unrecoverable.
    gate["blank"] = (response, saved)
    try:
        # Detach the chain first: the text setter rewrites whatever chain is still
        # attached, which would otherwise empty the very chain saved above.
        response.result_chain = None
        response.completion_text = ""
    except Exception:
        try:
            response.result_chain = saved[1]
            response.completion_text = saved[0]
        except Exception:
            # Keep the restore point so a later restore can still try.
            return False
        gate["blank"] = None
        return False
    return True


def _restore_appended_tool_call_message(gate, response, text):
    """Restore withheld prose on AstrBot 4.30+ where assistant tool_calls append before dispatch."""
    if not isinstance(text, str) or not text:
        return
    expected_ids = [str(cid) for cid in (getattr(response, "tools_call_ids", None) or ()) if cid]
    if not expected_ids:
        return
    messages = getattr(getattr(gate.get("runner"), "run_context", None), "messages", None)
    if not isinstance(messages, list) or not messages:
        return
    tail = messages[-1]
    if getattr(tail, "role", None) != "assistant":
        return
    tail_calls = getattr(tail, "tool_calls", None) or ()
    tail_ids = [
        str(call["id"] if isinstance(call, dict) else getattr(call, "id", ""))
        for call in tail_calls
    ]
    if tail_ids != expected_ids:
        return
    content = getattr(tail, "content", None)
    if isinstance(content, str):
        if not content:
            tail.content = text
        return
    parts = list(content or ())
    if any(getattr(part, "type", None) == "text" for part in parts):
        return
    try:
        from astrbot.core.agent.message import TextPart
        parts.append(TextPart(text=text))
    except ImportError:
        parts.append(SimpleNamespace(type="text", text=text))
    tail.content = parts


def _restore_blank(gate):
    pending = gate.get("blank")
    if not pending:
        return
    response, (text, chain) = pending
    if _is_skipped(gate.get("event")):
        _clear_response_text(response)
        gate["blank"] = None
        return
    try:
        response.completion_text = text
        response.result_chain = chain
    except Exception:
        # Keep the restore point: a later attempt may still succeed.
        return
    try:
        _restore_appended_tool_call_message(gate, response, text)
    except Exception:
        pass
    gate["blank"] = None


def _finish_gate(gate):
    """Close the gate and put every rewritten object back."""
    if not isinstance(gate, dict):
        return
    discard_skipped_core_reply(gate.get("event"))
    gate["closed"] = True
    _restore_blank(gate)
    _restore_methods(gate)


def _restore_methods(gate):
    if gate.get("restored"):
        return
    gate["restored"] = True
    runner = gate.get("runner")
    for name, (had_local, old_local, wrapper) in (gate.get("methods") or {}).items():
        try:
            if getattr(runner, name, None) is wrapper:
                if had_local:
                    setattr(runner, name, old_local)
                else:
                    delattr(runner, name)
        except Exception:
            pass


def _runner_has_tools(runner):
    """Whether the runner currently exposes executable tools on this round."""
    tool_set = getattr(getattr(runner, "req", None), "func_tool", None)
    if tool_set is None:
        return False
    empty_check = getattr(tool_set, "empty", None)
    if callable(empty_check):
        try:
            return not bool(empty_check())
        except Exception:
            return True
    tools = getattr(tool_set, "tools", None)
    if tools is not None:
        return bool(tools)
    return True


def _laya_declares_no_tools(event):
    """Return True when Laya explicitly classified this turn as needing no tools."""
    if event is None or not callable(getattr(event, "get_extra", None)):
        return False
    try:
        from .core_reply import CORE_REPLY_CONTEXT_EXTRA
        core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    except Exception:
        return False
    if not isinstance(core, Mapping):
        return False
    prepared = core.get("prepared")
    if not isinstance(prepared, Mapping):
        return False
    decision = prepared.get("laya_decision")
    if not isinstance(decision, Mapping):
        return False
    applied = decision.get("applied_decision")
    if isinstance(applied, Mapping) and "tool_need" in applied:
        val = applied.get("tool_need")
        return val is False or (isinstance(val, str) and val.strip().lower() in {"none", "false", "no"})
    raw = decision.get("decision")
    if decision.get("status") == "ok" and isinstance(raw, Mapping) and "tool_need" in raw:
        enabled_fields = decision.get("enabled_fields")
        if isinstance(enabled_fields, Mapping) and not enabled_fields.get("tool_need", True):
            return False
        val = raw.get("tool_need")
        return val is False or (isinstance(val, str) and val.strip().lower() in {"none", "false", "no"})
    if "tool_need" in decision:
        val = decision.get("tool_need")
        return val is False or (isinstance(val, str) and val.strip().lower() in {"none", "false", "no"})
    return False


def _chunk_carries_tool_call(response):
    """Whether a streamed chunk already declares an active tool call."""
    return bool(getattr(response, "tools_call_name", None) or getattr(response, "tools_call_ids", None))


def _incremental_segmentation_policy(event):
    """Return the active incremental SegmentationPolicy for *event*, if any."""
    if event is None or not callable(getattr(event, "get_extra", None)):
        return None
    try:
        from .core_reply import CORE_REPLY_CONTEXT_EXTRA
        core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    except Exception:
        return None
    if not isinstance(core, Mapping):
        return None
    seg_state = core.get("_reply_segmentation") or core.get("_group_segmentation")
    policy = seg_state.get("policy") if isinstance(seg_state, Mapping) else None
    if (policy is not None
            and getattr(policy, "enabled", False)
            and getattr(policy, "streaming_mode", None) == "incremental"):
        return policy
    return None


def _strip_gate_non_visible(text):
    cleaned = _GATE_OPAQUE_BLOCK_RE.sub("", text)
    cleaned = _GATE_OPAQUE_OPEN_TAIL_RE.sub("", cleaned)
    cleaned = _GATE_TAG_STRIP_RE.sub("", cleaned)
    return _GATE_UNCLOSED_TAG_TAIL_RE.sub("", cleaned)


def _prose_crosses_non_tool_threshold(text, *, segment_ready=False):
    """Whether streamed prose clearly indicates a user-facing reply rather than a tool draft."""
    if not isinstance(text, str) or not text:
        return False
    try:
        from companion_v2.conversation.segment_control import LLM_SEGMENT_MARKER
        if LLM_SEGMENT_MARKER in text:
            return True
    except Exception:
        pass
    cleaned = _strip_gate_non_visible(text)
    visible_chars = sum(1 for ch in cleaned if not ch.isspace())
    if _GATE_VOICE_CLOSE_RE.search(text) and visible_chars >= 4:
        return True
    if visible_chars >= SAFE_NON_TOOL_PROSE_CHARS:
        return True
    if visible_chars >= SAFE_FIRST_BUBBLE_PROSE_CHARS:
        if segment_ready:
            return True
        last_end = -1
        for match in _GATE_SENTENCE_END_RE.finditer(cleaned):
            last_end = match.end()
        if last_end > 0:
            completed_chars = sum(1 for ch in cleaned[:last_end] if not ch.isspace())
            if completed_chars >= SAFE_FIRST_BUBBLE_PROSE_CHARS:
                return True
    return False


def _hold_round_fragments(gate):
    """Decide per round whether streamed chunks must wait initially for tool-call resolution.

    - Non-streaming rounds and buffered downstreams always hold (free).
    - Incremental rounds WITHOUT tools offered, or where Laya explicitly declared
      ``tool_need == "none"`` / ``False`` (with no prior tool round), pass every
      chunk through immediately from the first token.
    - Incremental rounds WITH tools offered and no Laya no-tool signal hold
      adaptively until either a tool-call chunk arrives (staying withheld to
      prevent partial-prose leaks) or visible prose crosses the safe non-tool
      reply threshold (releasing fragments live mid-stream).
    """
    if gate.get("downstream_buffered"):
        return True
    runner = gate.get("runner")
    if runner is None:
        return bool(gate.get("hold_fragments"))
    if not getattr(runner, "streaming", False):
        return True
    if not _runner_has_tools(runner):
        return False
    if gate.get("rounds_with_tools", 0) == 0 and _laya_declares_no_tools(gate.get("event")):
        return False
    return True


def _hold_fragments(event, runner):
    """Whether this turn's fragments start held to prevent tool-turn double-send."""
    if not getattr(runner, "streaming", False):
        return True
    if _downstream_buffers(event):
        return True
    if not _runner_has_tools(runner):
        return False
    return not _laya_declares_no_tools(event)


def _downstream_buffers(event):
    """Whether the plugin's own delivery already collects a whole turn's text.

    A missing dependency, a changed shape or a broken detector is *unknown*, not
    "not buffered": the gate reports the concrete reason and then declines to
    withhold fragments, because an unjudgeable stream must never cost a reply.
    """
    try:
        from .core_reply_segmentation import (
            core_stream_requires_buffering,
            uses_managed_core_stream,
            uses_managed_group_stream,
        )
    except ImportError as error:
        logger.warning("[CompanionV2] 工具轮文本闸门无法判定下游缓冲 reason=dependency_missing "
                       "error_type=%s", type(error).__name__)
        return False
    try:
        managed = bool(uses_managed_group_stream(event) or uses_managed_core_stream(event))
    except ImportError as error:
        logger.warning("[CompanionV2] 工具轮文本闸门无法判定下游缓冲 reason=dependency_missing "
                       "error_type=%s", type(error).__name__)
        return False
    except (AttributeError, TypeError, KeyError) as error:
        logger.warning("[CompanionV2] 工具轮文本闸门无法判定下游缓冲 reason=shape_changed "
                       "error_type=%s", type(error).__name__)
        return False
    except Exception as error:
        logger.warning("[CompanionV2] 工具轮文本闸门无法判定下游缓冲 reason=detector_error "
                       "error_type=%s", type(error).__name__)
        return False
    if managed:
        try:
            return bool(core_stream_requires_buffering(event))
        except (AttributeError, TypeError, KeyError) as error:
            logger.warning("[CompanionV2] 工具轮文本闸门无法判定下游缓冲 reason=shape_changed "
                           "error_type=%s", type(error).__name__)
            return False
        except Exception as error:
            logger.warning("[CompanionV2] 工具轮文本闸门无法判定下游缓冲 reason=detector_error "
                           "error_type=%s", type(error).__name__)
            return False
    getter = getattr(event, "get_extra", None)
    return callable(getter) and getter("enable_streaming") is False


def _should_release_on_close(gate, response):
    """Whether the turn ended without a round that could carry the draft."""
    if not gate.get("draft"):
        return False
    if _aborted(gate.get("runner")):
        return True
    if _error_round(response):
        return True
    if response is None:
        return False
    return not _text_of(response) and not getattr(response, "result_chain", None)


def _turn_over(gate):
    """Whether the turn has no step left that could carry the draft."""
    runner = gate.get("runner")
    if _done(runner) or _aborted(runner):
        return True
    if _has_pending_follow_ups(runner):
        return False
    if gate.get("had_tools") and getattr(getattr(runner, "req", None), "func_tool", None) is None:
        # run_agent removes the tool set before its forced final step. A model
        # may still return tool-call fields there, but no further step follows.
        return True
    return False


def _is_steering_interrupt(error):
    """Whether *error* is AstrBot's internal steering preemption signal."""
    if error is None:
        return False
    return any(cls.__name__ == "_ModelInterruptedBySteering" for cls in type(error).__mro__)


def _follow_up_seq(runner):
    """Return the runner's monotonic follow-up sequence counter when present."""
    if runner is None:
        return 0
    seq = getattr(runner, "_follow_up_seq", 0)
    return seq if type(seq) is int and seq >= 0 else 0


def _pending_follow_up_items(runner):
    """Return queued follow-up tickets on *runner* as a tuple, or empty tuple."""
    if runner is None:
        return ()
    pending = getattr(runner, "_pending_follow_ups", None)
    if isinstance(pending, (list, tuple, set, deque)):
        return tuple(pending)
    return ()


def _pending_follow_up_marker(runner):
    """Stable identity fingerprint of queued follow-up tickets on *runner*."""
    items = _pending_follow_up_items(runner)
    if not items:
        return ()
    return tuple(id(item) for item in items)


def _has_pending_follow_ups(runner):
    """Whether *runner* has queued steered follow-ups that will continue the turn."""
    if runner is None or _done(runner) or _aborted(runner):
        return False
    run_context = getattr(runner, "run_context", None)
    if getattr(run_context, "run_end_reason", None) == "max_steps":
        return False
    stop_check = getattr(runner, "_is_stop_requested", None)
    if callable(stop_check):
        try:
            if stop_check():
                return False
        except Exception:
            pass
    if _pending_follow_up_items(runner):
        return True
    signal = getattr(runner, "_steering_signal", None)
    is_set = getattr(signal, "is_set", None)
    if callable(is_set):
        try:
            if is_set() is True:
                return True
        except Exception:
            pass
    return False


def _reset_gate_for_steered_continuation(gate, *, trigger="steered_continuation"):
    """Reset per-continuation draft/emitted state without closing or detaching the gate."""
    if not isinstance(gate, dict) or gate.get("closed"):
        return False
    _restore_blank(gate)
    runner = gate.get("runner")
    seq = _follow_up_seq(runner)
    gate["seen_follow_up_seq"] = max(gate.get("seen_follow_up_seq", 0), seq)
    gate["seen_follow_up_marker"] = _pending_follow_up_marker(runner)
    gate["draft"] = None
    gate["emitted"] = False
    gate["failed"] = False
    gate["steered_continuations"] = gate.get("steered_continuations", 0) + 1
    logger.info(
        "[CompanionV2] 工具轮文本闸门随追发续跑重置 trigger=%s seq=%s continuations=%s",
        trigger,
        gate["seen_follow_up_seq"],
        gate["steered_continuations"],
    )
    return True


def _maybe_reset_for_steered_continuation(gate, *, trigger="steered_continuation"):
    """Detect newly accepted/pending steered follow-ups and reset gate continuation state."""
    if not isinstance(gate, dict) or gate.get("closed"):
        return False
    runner = gate.get("runner")
    if runner is None or _done(runner) or _aborted(runner):
        return False
    run_context = getattr(runner, "run_context", None)
    if getattr(run_context, "run_end_reason", None) == "max_steps":
        return False
    seq = _follow_up_seq(runner)
    seen_seq = gate.get("seen_follow_up_seq", 0)
    pending = _has_pending_follow_ups(runner)
    marker = _pending_follow_up_marker(runner) if pending else ()
    seen_marker = gate.get("seen_follow_up_marker", ())
    should_reset = False
    if seq > seen_seq:
        should_reset = True
    elif pending:
        if (
            (marker and marker != seen_marker)
            or gate.get("emitted")
            or gate.get("draft") is not None
            or gate.get("failed")
        ):
            should_reset = True
    if not pending and seen_marker:
        gate["seen_follow_up_marker"] = ()
    if not should_reset:
        return False
    return _reset_gate_for_steered_continuation(gate, trigger=trigger)


def _done(runner):
    check = getattr(runner, "done", None)
    if not callable(check):
        return False
    try:
        return bool(check())
    except Exception:
        return False


def _aborted(runner):
    check = getattr(runner, "was_aborted", None)
    if not callable(check):
        return False
    try:
        return bool(check())
    except Exception:
        return False
