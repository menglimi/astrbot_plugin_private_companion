"""One turn never delivers the same body twice in a row.

These tests go through the real reply guard: ``prepare_core_reply_event`` installs
it, ``activate_core_reply_delivery_guard`` arms it and ``event.send`` is the one
call the host makes per delivery.  Everything below is therefore the sequence the
platform would see, not a private helper's verdict.

Coverage: only deliveries that re-enter the guarded native loop are compared.
``event.send_streaming`` implementations that never call ``event.send`` (native
streaming bubbles) are deliberately outside this net; the tests below only pin the
guarded path.
"""

from dataclasses import dataclass
import asyncio
import inspect
import unittest

from tests import astrbot_data_root  # noqa: F401  (message components need the SDK)

from astrbot.core.message.components import At, Image, Plain, Record, Reply
from astrbot.core.message.message_event_result import MessageChain

from astrbot_host.core_reply import (
    CORE_REPLY_CONTEXT_EXTRA, activate_core_reply_delivery_guard, prepare_core_reply_event,
    restore_core_reply_event,
)
from astrbot_host.core_reply_idempotency import (
    begin_core_reply_delivery_turn, remember_native_tool_message,
    should_drop_core_reply_duplicate, should_drop_native_tool_duplicate,
    should_drop_native_tool_response,
)
from companion_v2.execution.models import TaskError
from companion_v2.foundation.outcome import Outcome

BODY = "我先看看这事的来龙去脉。"
OTHER = "其实我刚查了，是服务器在维护。"


@dataclass
class PreparedContext:
    instruction: str = "Speak naturally."
    context: object = None
    target_id: str = "target-1"
    channel: str = "private"
    prompt_instruction: str = ""
    stable_prompt_instruction: str = ""


class DeliveryEvent:
    """The event surface the reply guard and the delivery net actually use."""

    def __init__(self):
        self.extra = {}
        self.sent = []
        self.reject_next = False
        self.explode_next = False
        self.send = self._send
        self.send_streaming = self._send_streaming

    def set_extra(self, key, value):
        self.extra[key] = value

    def get_extra(self, key, default=None):
        return self.extra.get(key, default)

    async def _send(self, message, *args, **kwargs):
        if self.explode_next:
            self.explode_next = False
            raise RuntimeError("platform call failed")
        if self.reject_next:
            self.reject_next = False
            return False
        self.sent.append(message)
        return "sent"

    async def _send_streaming(self, *args, **kwargs):
        self.sent.append(args)
        return "streamed"


async def authorize(_prepared):
    return Outcome.success(True)


async def resolve(value):
    return await value if inspect.isawaitable(value) else value


def chain(text, *parts):
    return MessageChain(chain=[Plain(text), *parts])


def texts(event):
    return [part.get_plain_text() for part in event.sent]


class ReplyDeliveryNetTests(unittest.IsolatedAsyncioTestCase):
    def test_final_response_does_not_repeat_a_native_tool_send(self):
        event = DeliveryEvent()
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"send_unknown": 0, "send_failed": 0})
        body = chain(BODY)
        remember_native_tool_message(event, body)

        self.assertTrue(should_drop_native_tool_duplicate(event, chain(BODY)))
        self.assertFalse(should_drop_native_tool_duplicate(event, chain(BODY)),
                         "only the adjacent final copy is removed")

    def test_native_tool_dedupe_keeps_a_different_decoration(self):
        event = DeliveryEvent()
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"send_unknown": 0, "send_failed": 0})
        remember_native_tool_message(event, chain(BODY))

        self.assertFalse(should_drop_native_tool_duplicate(
            event, chain(BODY, At(qq="200"))))

    def test_group_final_response_skips_minor_variations_of_confirmed_tool_text(self):
        event = DeliveryEvent()
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {"channel": "group"}})
        for sent, repeated in (("左边那两个我看到了", "左边那两个我都看到了。"),
                               ("这链接打不开", "这个链接打不开")):
            remember_native_tool_message(event, chain(sent))
            self.assertTrue(should_drop_native_tool_response(event, chain(repeated)))
            self.assertFalse(should_drop_native_tool_response(event, chain(repeated)))

    def test_group_final_response_keeps_meaningful_changes_and_private_reply(self):
        event = DeliveryEvent()
        for channel in ("group", "private"):
            event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {"channel": channel}})
            remember_native_tool_message(event, chain("左边那两个我看到了"))
            for new_text in ("左边那三个我看到了", "左边那两个我没看到", "左边那两个我看到了吗？"):
                self.assertFalse(should_drop_native_tool_response(event, chain(new_text)))
            self.assertFalse(should_drop_native_tool_response(
                event, chain("左边那两个我都看到了", At(qq="200"))))
        self.assertFalse(should_drop_native_tool_response(event, chain("左边那两个我都看到了")))

    def test_voice_attachment_records_the_complete_tool_body(self):
        event = DeliveryEvent()
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"send_unknown": 0, "send_failed": 0})
        remember_native_tool_message(event, chain(BODY, Record(file="base64://YQ==")))

        self.assertTrue(should_drop_native_tool_duplicate(event, chain(BODY)))

    def test_final_media_and_pending_reaction_are_not_suppressed(self):
        event = DeliveryEvent()
        state = {"send_unknown": 0, "send_failed": 0}
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, state)
        remember_native_tool_message(event, chain(BODY, Record(file="base64://YQ==")))

        self.assertFalse(should_drop_native_tool_response(event, chain(BODY, Image(file="x.png"))))
        state["_reaction_reply"] = {"enabled": True, "intent": "smile", "attempted": False}
        self.assertFalse(should_drop_native_tool_response(event, chain(BODY)))
        state.pop("_reaction_reply")
        self.assertFalse(should_drop_native_tool_response(event, chain(BODY, At(qq="200"))))
        self.assertTrue(should_drop_native_tool_response(event, chain(BODY)))

    def test_failed_or_unknown_native_send_does_not_suppress_the_final_reply(self):
        event = DeliveryEvent()
        state = {"send_unknown": 0, "send_failed": 0}
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, state)
        remember_native_tool_message(event, chain(BODY, Record(file="base64://YQ==")))
        state["send_failed"] = 1
        self.assertFalse(should_drop_native_tool_response(event, chain(BODY)))
        state["send_failed"], state["send_unknown"] = 0, 1
        self.assertFalse(should_drop_native_tool_response(event, chain(BODY)))
        state["send_unknown"] = 0
        self.assertTrue(should_drop_native_tool_response(event, chain(BODY)))

    async def prepare(self, event=None, prepared=None, **kwargs):
        event = event or DeliveryEvent()
        if prepared is None:
            prepared = PreparedContext()
        await resolve(prepare_core_reply_event(event, prepared, authorize=authorize, **kwargs))
        activate_core_reply_delivery_guard(event)
        return event

    def core(self, event):
        return event.get_extra(CORE_REPLY_CONTEXT_EXTRA)

    # -- the repeat that started all of this ---------------------------------
    async def test_the_same_body_right_after_an_accepted_one_is_delivered_once(self):
        event = await self.prepare()
        await event.send(chain(BODY))
        await event.send(chain(BODY))
        self.assertEqual(texts(event), [BODY])
        state = self.core(event)
        self.assertEqual((state["send_attempts"], state["send_returns"]), (1, 1))
        self.assertEqual(state["_delivery_net"]["dropped"], 1)

    async def test_only_the_adjacent_second_copy_is_dropped(self):
        event = await self.prepare()
        for _ in range(3):
            await event.send(chain(BODY))
        # A third identical body is a real repeat from somewhere else: keep it
        # visible instead of hiding it behind this net.
        self.assertEqual(texts(event), [BODY, BODY])

    async def test_a_third_identical_body_is_still_delivered(self):
        event = await self.prepare()
        await event.send(chain(BODY))
        await event.send(chain(BODY))
        await event.send(chain(BODY))
        self.assertEqual(len(event.sent), 2, "the third identical body must still reach the platform")

    async def test_a_different_answer_is_always_delivered(self):
        event = await self.prepare()
        await event.send(chain(BODY))
        await event.send(chain(OTHER))
        await event.send(chain(BODY))
        self.assertEqual(texts(event), [BODY, OTHER, BODY])

    # -- decorations are part of the identity --------------------------------
    async def test_the_same_body_with_the_same_mention_is_one_delivery(self):
        event = await self.prepare()
        await event.send(chain(BODY, At(qq="10001")))
        await event.send(chain(BODY, At(qq="10001")))
        self.assertEqual(len(event.sent), 1, "an identical mention is the same delivery")

    async def test_a_second_body_that_mentions_another_account_is_delivered(self):
        event = await self.prepare()
        await event.send(chain(BODY, At(qq="10001")))
        await event.send(chain(BODY, At(qq="10002")))
        self.assertEqual(len(event.sent), 2, "a different @ target must not be swallowed")

    async def test_a_second_body_that_adds_a_mention_is_delivered(self):
        event = await self.prepare()
        await event.send(chain(BODY))
        await event.send(chain(BODY, At(qq="10002")))
        self.assertEqual(len(event.sent), 2, "a body that adds a mention is a new delivery")

    async def test_the_same_body_quoting_the_same_message_is_one_delivery(self):
        event = await self.prepare()
        await event.send(chain(BODY, Reply(id="m1", sender_id=1)))
        await event.send(chain(BODY, Reply(id="m1", sender_id=1)))
        self.assertEqual(len(event.sent), 1, "the identical quote is the same delivery")

    async def test_a_second_body_that_quotes_another_message_is_delivered(self):
        event = await self.prepare()
        await event.send(chain(BODY, Reply(id="m1", sender_id=1)))
        await event.send(chain(BODY, Reply(id="m2", sender_id=1)))
        self.assertEqual(len(event.sent), 2, "a different quoted message must not be swallowed")

    async def test_a_second_body_that_adds_a_quote_is_delivered(self):
        event = await self.prepare()
        await event.send(chain(BODY))
        await event.send(chain(BODY, Reply(id="m2", sender_id=1)))
        self.assertEqual(len(event.sent), 2, "a body that adds a quote is a new delivery")

    # -- the turn owns the net ----------------------------------------------
    async def test_a_new_turn_may_repeat_the_last_turns_words(self):
        event = await self.prepare()
        await event.send(chain(BODY))
        await self.prepare(event)
        await event.send(chain(BODY))
        self.assertEqual(texts(event), [BODY, BODY], "the same words in two turns are two replies")
        self.assertEqual(len(event.sent), 2)

    async def test_a_second_turn_still_drops_its_own_adjacent_copy(self):
        event = await self.prepare()
        await event.send(chain(BODY))
        await self.prepare(event)
        await event.send(chain(BODY))
        await event.send(chain(BODY))
        # Cross-turn words are delivered, and the new turn keeps its own dedupe.
        self.assertEqual(texts(event), [BODY, BODY])
        self.assertEqual(self.core(event)["_delivery_net"]["dropped"], 1)

    async def test_re_preparing_the_same_turn_snapshot_keeps_the_net(self):
        snapshot = PreparedContext()
        event = await self.prepare(prepared=snapshot)
        await event.send(chain(BODY))
        # A re-entry with the same reply snapshot is the same turn: it must not
        # silently forget what was already accepted.
        await self.prepare(event, prepared=snapshot)
        await event.send(chain(BODY))
        self.assertEqual(len(event.sent), 1, "re-preparing the same turn must not lose dedupe")

    async def test_a_missed_net_reset_cannot_swallow_the_next_turns_words(self):
        event = await self.prepare()
        await event.send(chain(BODY))
        state = self.core(event)
        # The next turn's snapshot is installed and its identity bound, but the
        # net reset is deliberately skipped.  Identity alone must fence the old net.
        state["prepared"] = PreparedContext()
        self.assertTrue(begin_core_reply_delivery_turn(event))
        await event.send(chain(BODY))
        self.assertEqual(len(event.sent), 2,
                         "a net that lost its reset must not swallow the next turn's words")
        await event.send(chain(BODY))
        self.assertEqual(texts(event), [BODY, BODY])
        self.assertEqual(state["_delivery_net"]["dropped"], 1,
                         "the new turn still drops its own adjacent copy")

    async def test_a_new_delivery_phase_in_the_same_turn_keeps_the_net(self):
        event = await self.prepare()
        await event.send(chain(BODY))
        # AstrBot closes one delivery phase after each result; a tool loop yields
        # another result on the same turn and the guard is re-armed for it.
        restore_core_reply_event(event)
        activate_core_reply_delivery_guard(event)
        await event.send(chain(BODY))
        self.assertEqual(len(event.sent), 1,
                         "a delivery phase boundary inside one turn is not a new turn")

    async def test_the_net_dies_with_the_reply_turn(self):
        event = DeliveryEvent()

        async def turn():
            await self.prepare(event, on_reply_end=lambda: None)
            await event.send(chain(BODY))
            self.assertIn("_delivery_net", self.core(event))
            self.assertIn("_delivery_turn", self.core(event))

        await asyncio.create_task(turn())
        await asyncio.sleep(0)
        state = self.core(event)
        self.assertNotIn("_delivery_net", state, "a finished turn must not keep its net")
        self.assertNotIn("_delivery_turn", state, "a finished turn must not keep its identity")

    # -- never swallow what the turn only said once --------------------------
    async def test_a_picture_is_a_different_delivery_not_a_repeat(self):
        event = await self.prepare()
        await event.send(chain(BODY, Image(file="fixture.png")))
        await event.send(chain(BODY, Image(file="fixture.png")))
        self.assertEqual(len(event.sent), 2)

    async def test_a_rejected_body_is_offered_again(self):
        event = await self.prepare()
        event.reject_next = True
        with self.assertRaises(TaskError):
            await event.send(chain(BODY))
        net = self.core(event).get("_delivery_net") or {}
        self.assertFalse(net.get("confirmed", False),
                         "a rejected delivery never authorises dropping the next copy")
        await event.send(chain(BODY))
        self.assertEqual(texts(event), [BODY])

    async def test_an_unknown_outcome_never_authorises_a_drop(self):
        event = await self.prepare()
        await event.send(chain(BODY))
        self.core(event)["send_unknown"] = 1
        self.assertFalse(should_drop_core_reply_duplicate(event, chain(BODY)))
        self.core(event)["send_unknown"] = 0
        self.core(event)["send_failed"] = 1
        self.assertFalse(should_drop_core_reply_duplicate(event, chain(BODY)))

    async def test_the_net_only_compares_plain_text_deliveries(self):
        event = await self.prepare()
        await event.send(chain(BODY))
        self.assertFalse(should_drop_core_reply_duplicate(event, BODY))
        self.assertFalse(should_drop_core_reply_duplicate(event, chain(BODY, Image(file="x.png"))))

    async def test_dropping_a_repeat_does_not_report_a_send(self):
        event = await self.prepare()
        await event.send(chain(BODY))
        result = await event.send(chain(BODY))
        self.assertIsNone(result, "a fully dropped delivery must not claim a send")
        self.assertFalse(self.core(event)["send_unknown"])
        self.assertFalse(self.core(event)["send_failed"])

    async def test_a_turn_without_a_net_still_delivers(self):
        event = DeliveryEvent()
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {"event_ref": "turn-x"}})
        self.assertFalse(should_drop_core_reply_duplicate(event, chain(BODY)))

    # -- TurnDeliveryLedger, decoration subset & sentinel tests ----------
    def test_tool_with_mention_still_dedupes_plain_final_repeat_while_keeping_new_mention(self):
        event = DeliveryEvent()
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {"channel": "group"}, "send_unknown": 0, "send_failed": 0})
        remember_native_tool_message(event, MessageChain(chain=[At(qq="200"), Plain("被点名了，出来一下")]))
        # Final reply loses At(200) -> still duplicate!
        self.assertTrue(should_drop_native_tool_duplicate(event, chain("被点名了，出来一下")))
        # Final reply adds a brand-new At(300) not in tool decorations -> kept!
        remember_native_tool_message(event, MessageChain(chain=[At(qq="200"), Plain("被点名了，出来一下")]))
        self.assertFalse(should_drop_native_tool_duplicate(
            event, MessageChain(chain=[At(qq="300"), Plain("被点名了，出来一下")])))

    def test_turn_delivery_ledger_whitelist_protects_all_legitimate_scenarios(self):
        from astrbot_host.core_reply_idempotency import (
            evaluate_completed_turn_suppression, record_turn_delivery,
        )
        # 1. Cross-session relay never suppresses current session reply
        event = DeliveryEvent()
        event.unified_msg_origin = "qq:GroupMessage:100"
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {"channel": "group"}, "send_unknown": 0, "send_failed": 0})
        record_turn_delivery(
            event, tool="relay_send", target_session="qq:FriendMessage:200",
            current_session="qq:GroupMessage:100", has_text=True, finish_turn=True,
        )
        self.assertEqual(evaluate_completed_turn_suppression(event, chain("已帮你转达给对方"))[0], False)

        # 2. Pure media send allows caption
        event2 = DeliveryEvent()
        event2.unified_msg_origin = "qq:GroupMessage:100"
        event2.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {"channel": "group"}, "send_unknown": 0, "send_failed": 0})
        record_turn_delivery(
            event2, tool="companion_v2_image_generate", target_session="qq:GroupMessage:100",
            current_session="qq:GroupMessage:100", modality="media_only", has_media=True, finish_turn=False,
        )
        self.assertEqual(evaluate_completed_turn_suppression(event2, chain("刚画好的图"))[0], False)

        # 3. Action-only poke allows reply
        event3 = DeliveryEvent()
        event3.unified_msg_origin = "qq:GroupMessage:100"
        event3.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {"channel": "group"}, "send_unknown": 0, "send_failed": 0})
        record_turn_delivery(
            event3, tool="companion_v2_interaction_poke", target_session="qq:GroupMessage:100",
            current_session="qq:GroupMessage:100", modality="action_only", finish_turn=False,
        )
        self.assertEqual(evaluate_completed_turn_suppression(event3, chain("戳了一下"))[0], False)

        # 4. Explicit finish_turn=False allows distinct follow-up
        event4 = DeliveryEvent()
        event4.unified_msg_origin = "qq:GroupMessage:100"
        event4.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {"channel": "group"}, "send_unknown": 0, "send_failed": 0})
        record_turn_delivery(
            event4, tool="send_message_to_user", target_session="qq:GroupMessage:100",
            current_session="qq:GroupMessage:100", has_text=True, has_mention=True,
            mention_targets=("200",), finish_turn=False,
        )
        self.assertEqual(evaluate_completed_turn_suppression(event4, chain("顺便回你刚问的事"))[0], False)

        # 5. Completed current-session mention suppresses reworded final prose, but keeps new @ target / new media / failed send
        event5 = DeliveryEvent()
        event5.unified_msg_origin = "qq:GroupMessage:100"
        state5 = {"prepared": {"channel": "group"}, "send_unknown": 0, "send_failed": 0}
        event5.set_extra(CORE_REPLY_CONTEXT_EXTRA, state5)
        record_turn_delivery(
            event5, tool="send_message_to_user", target_session="qq:GroupMessage:100",
            current_session="qq:GroupMessage:100", has_text=True, has_mention=True,
            mention_targets=("200",), text="被点名了，出来一下", finish_turn=True,
        )
        suppress, reaction_only, _ = evaluate_completed_turn_suppression(event5, chain("对方，被点名了，出来说两句"))
        self.assertTrue(suppress)
        self.assertFalse(reaction_only)
        # New media is allowed
        self.assertFalse(evaluate_completed_turn_suppression(event5, chain("附图", Image(file="x.png")))[0])
        # New @ target outside ledger is allowed
        self.assertFalse(evaluate_completed_turn_suppression(event5, chain("也叫你", At(qq="300")))[0])
        # Pending reaction returns reaction_only=True
        state5["_reaction_reply"] = {"enabled": True, "intent": "smile", "attempted": False}
        suppress, reaction_only, _ = evaluate_completed_turn_suppression(event5, chain("出来说两句"))
        self.assertTrue(suppress)
        self.assertTrue(reaction_only)
        # Failed or unknown send fails open
        state5["send_failed"] = 1
        self.assertFalse(evaluate_completed_turn_suppression(event5, chain("出来说两句"))[0])

    def test_turn_done_sentinel_strips_cleanly_in_static_and_streaming_paths(self):
        from companion_v2.conversation.text_processing import (
            InternalExpressionProtocolFilter, has_turn_done_sentinel, strip_internal_expression_protocol,
        )
        self.assertTrue(has_turn_done_sentinel("<pc_turn_done/>"))
        self.assertEqual(strip_internal_expression_protocol("<pc_turn_done/>").strip(), "")
        self.assertTrue(has_turn_done_sentinel('<pc_meta done="true"/>'))
        self.assertEqual(strip_internal_expression_protocol('<pc_meta done="true"/>').strip(), "")
        # Preserved inside markdown code spans
        code_sample = "示例 `'<pc_turn_done/>'` 保留"
        self.assertFalse(has_turn_done_sentinel(code_sample))
        self.assertEqual(strip_internal_expression_protocol(code_sample), code_sample)
        # Streaming chunk split across boundary
        filt = InternalExpressionProtocolFilter()
        out = filt.feed("<pc_tu") + filt.feed("rn_done/>") + filt.finish()
        self.assertEqual(out, "")

    def test_steered_continuation_resets_delivery_ledger_and_finish_turn_flag(self):
        from astrbot_host.core_reply_idempotency import (
            DELIVERY_NET_KEY,
            DELIVERY_SEQUENCE_KEY,
            DELIVERY_TURN_KEY,
            NATIVE_TOOL_KEYS_KEY,
            TURN_DELIVERY_LEDGER_KEY,
            begin_core_reply_delivery_turn,
            evaluate_completed_turn_suppression,
            record_turn_delivery,
            remember_native_tool_message,
            should_drop_native_tool_response,
        )
        from astrbot_host.core_reply_turn_gate import _reset_gate_for_steered_continuation

        event = DeliveryEvent()
        event.unified_msg_origin = "qq:FriendMessage:3781297206"
        core_state = {
            "prepared": {"channel": "private"},
            "send_unknown": 0,
            "send_failed": 0,
        }
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, core_state)
        begin_core_reply_delivery_turn(event)
        orig_turn = core_state[DELIVERY_TURN_KEY]
        orig_seq = core_state[DELIVERY_SEQUENCE_KEY]

        # First subturn sends a message with finish_turn=True and records native send flag
        first_msg = MessageChain([Plain("第一子轮已发送回复")])
        remember_native_tool_message(event, first_msg)
        record_turn_delivery(
            event,
            tool="send_message_to_user",
            target_session="qq:FriendMessage:3781297206",
            current_session="qq:FriendMessage:3781297206",
            has_text=True,
            text="第一子轮已发送回复",
            finish_turn=True,
        )
        core_state["_last_native_send_finish_turn"] = True

        # Before steered reset, a new prose reply would be suppressed
        self.assertTrue(
            evaluate_completed_turn_suppression(
                event, MessageChain([Plain("续跑后的新回复")])
            )[0]
        )

        # Steered continuation resets the gate and per-subturn delivery state
        gate = {
            "event": event,
            "rounds_with_tools": 2,
            "deferred": ["old"],
            "released": 1,
            "emitted": True,
            "failed": False,
            "steered_continuations": 0,
        }
        _reset_gate_for_steered_continuation(gate, trigger="round_steering_interrupt")

        # Per-subturn state and _last_native_send_finish_turn are cleared
        self.assertNotIn(TURN_DELIVERY_LEDGER_KEY, core_state)
        self.assertNotIn(NATIVE_TOOL_KEYS_KEY, core_state)
        self.assertNotIn(DELIVERY_NET_KEY, core_state)
        self.assertNotIn("_last_native_send_finish_turn", core_state)

        # Turn-level identity is preserved
        self.assertEqual(core_state[DELIVERY_TURN_KEY], orig_turn)
        self.assertEqual(core_state[DELIVERY_SEQUENCE_KEY], orig_seq)

        # Continuation reply is no longer suppressed by prior subturn ledger
        continued_msg = MessageChain([Plain("续跑后的新回复")])
        self.assertFalse(evaluate_completed_turn_suppression(event, continued_msg)[0])
        self.assertFalse(should_drop_native_tool_response(event, continued_msg))

        # Dedupe still works normally within the new subturn
        remember_native_tool_message(event, continued_msg)
        record_turn_delivery(
            event,
            tool="send_message_to_user",
            target_session="qq:FriendMessage:3781297206",
            current_session="qq:FriendMessage:3781297206",
            has_text=True,
            text="续跑后的新回复",
            finish_turn=True,
        )
        self.assertTrue(should_drop_native_tool_response(event, continued_msg))
        self.assertTrue(
            evaluate_completed_turn_suppression(
                event, MessageChain([Plain("新子轮的重复收尾")])
            )[0]
        )


if __name__ == "__main__":
    unittest.main()
