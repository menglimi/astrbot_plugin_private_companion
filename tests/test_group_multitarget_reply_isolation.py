"""Regression tests for group multi-target reply isolation, <pc_reply> routing, and G1/G2/G5/G6/G7 fixes."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from astrbot.core.message.components import At, Image, Plain, Record, Reply
from astrbot.core.message.message_event_result import MessageChain

from astrbot_host.core_reply import (
    CORE_REPLY_CONTEXT_EXTRA,
    abort_active_core_reply,
    prepare_core_reply_event,
    register_active_core_reply,
    restore_core_reply_event,
)
from astrbot_host.core_reply_followup_guard import (
    GROUP_MULTITARGET_EXTRA,
    GROUP_MULTITARGET_MAX_SPEAKERS,
    CoreReplyFollowUpGuard,
)
from astrbot_host.core_reply_image_prompt import _attachment_guidance
from astrbot_host.core_reply_media import _QuotedImages, frozen_image_locators
from astrbot_host.core_reply_outbound import (
    MEMORY_OUTGOING_SEGMENTS_EXTRA,
    prepare_core_reply_outbound_message,
)
from astrbot_host.core_reply_segmentation import (
    prepare_core_reply_segmentation,
    send_managed_core_stream,
)
from astrbot_host.core_reply_tools import (
    format_group_multitarget_turn_note,
    inject_core_turn_notes,
    prepare_group_turn_notes,
)
from astrbot_host.group_debounce import (
    GroupDebounce,
    GroupHighIntensityQueueConfig,
    Policy,
)
from companion_v2.adapters.astrbot.native import NativeConversationInput, NativeImageLocator
from companion_v2.conversation.recalls import MessageRecall
from companion_v2.conversation.text_processing import (
    InternalExpressionProtocolFilter,
    split_reply_target_blocks,
    strip_internal_expression_protocol,
)
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind, ScopeRef


def _make_group_event(
    *,
    umo: str = "onebot_qq:GroupMessage:88001",
    sender_id: str = "50001",
    sender_name: str = "成员A",
    message_id: str = "90001",
    text: str = "你好",
    components: list | None = None,
    platform_name: str = "aiocqhttp",
):
    extras: dict = {}
    sent: list = []
    comps = list(components) if components is not None else [Plain(text)]
    ev = NS(
        unified_msg_origin=umo,
        session_id=umo,
        message_str=text,
        call_llm=False,
        is_wake=False,
        is_at_or_wake_command=False,
        _stopped=False,
        _has_send_oper=False,
        sent=sent,
        platform_meta=NS(id="onebot_qq", name=platform_name),
        message_obj=NS(
            message_id=message_id,
            message_str=text,
            message=comps,
            sender=NS(user_id=sender_id, nickname=sender_name, card=sender_name),
            raw_message={"message_id": message_id, "user_id": sender_id},
        ),
    )
    ev.get_sender_id = lambda: sender_id
    ev.get_sender_name = lambda: sender_name
    ev.get_messages = lambda: list(ev.message_obj.message)
    ev.get_platform_name = lambda: platform_name
    ev.get_extra = lambda key=None, default=None: extras if key is None else extras.get(key, default)
    ev.set_extra = lambda key, value: extras.__setitem__(key, value)
    ev.is_stopped = lambda: ev._stopped
    ev.stop_event = lambda: setattr(ev, "_stopped", True)

    async def _send(message, *args, **kwargs):
        sent.append(message)
        return True

    ev.send = _send
    return ev


def _make_scope(scope_id: str = "88001", kind: ScopeKind = ScopeKind.GROUP) -> ScopeRef:
    return ScopeRef(
        installation_id="inst-test",
        platform="onebot_qq",
        bot_id="bot-test",
        account_id="10000",
        kind=kind,
        native_scope_id=scope_id,
        conversation_id=f"conv-{scope_id}",
        session_id=scope_id,
    )


def _make_prepared(
    *,
    event_id: str = "90001",
    sender_id: str = "50001",
    channel: str = "group",
    reply_quote_enabled: bool = True,
    reply_mention_speaker_enabled: bool = False,
    voice_policy: VoiceReplyPolicy | None = None,
    scope: ScopeRef | None = None,
):
    resolved_scope = scope or _make_scope()
    principal = NS(native_account_id=sender_id)
    native_input = NativeConversationInput(
        event_id,
        principal,
        NS(scope=resolved_scope),
        NS(scope=resolved_scope),
        "测试消息",
        datetime.now(timezone.utc),
        "persona-a",
        "原人格",
    )
    prepared = {
        "channel": channel,
        "event_id": event_id,
        "event_ref": f"ref-{event_id}",
        "native_input": native_input,
        "context": NS(scope=resolved_scope, actor=NS(principal=principal)),
        "segmentation_settings": {
            "enabled": True,
            "streaming_mode": "incremental",
            "llm_controlled": True,
            "min_gap_seconds": 0.0,
            "max_gap_seconds": 0.0,
        },
        "outbound_settings": {
            "reply_quote_enabled": reply_quote_enabled,
            "reply_quote_group_enabled": True,
            "reply_quote_first_part_only": True,
            "reply_quote_skip_chars": 0,
            "reply_mention_speaker_enabled": reply_mention_speaker_enabled,
        },
        "post_delivery_sync": True,
    }
    if voice_policy is not None:
        prepared["voice_reply_policy"] = voice_policy
    return prepared


class GroupMultiTargetReplyIsolationTests(unittest.IsolatedAsyncioTestCase):
    async def test_three_concurrent_group_speakers_batch_into_short_slots_and_zone_c_only(self):
        guard = CoreReplyFollowUpGuard(active_runners_getter=lambda: {}, host_serializes_media=False)
        umo = "onebot_qq:GroupMessage:88001"
        ev_a = _make_group_event(umo=umo, sender_id="50001", sender_name="成员A", message_id="90001", text="第一轮")
        ev_b = _make_group_event(umo=umo, sender_id="50002", sender_name="成员B", message_id="90002", text="会弹李斯特的钟吗")
        ev_c = _make_group_event(umo=umo, sender_id="50003", sender_name="成员C", message_id="90003", text="最难的钢琴曲是什么")
        ev_d = _make_group_event(umo=umo, sender_id="50004", sender_name="成员D", message_id="90004", text="玩过白色相簿2吗")

        turn1_ready = asyncio.Event()
        turn1_release = asyncio.Event()

        async def run_a():
            out = await guard.enter(ev_a, event_ref="ea", channel="group")
            self.assertEqual(out["reason"], "immediate")
            turn1_ready.set()
            await turn1_release.wait()

        task_a = asyncio.create_task(run_a())
        await turn1_ready.wait()

        task_b = asyncio.create_task(guard.enter(ev_b, event_ref="eb", channel="group"))
        await asyncio.sleep(0.01)
        task_c = asyncio.create_task(guard.enter(ev_c, event_ref="ec", channel="group"))
        await asyncio.sleep(0.01)
        task_d = asyncio.create_task(guard.enter(ev_d, event_ref="ed", channel="group"))
        await asyncio.sleep(0.02)

        # None of B/C/D may penetrate into A's active turn.
        self.assertFalse(task_b.done())
        self.assertFalse(task_c.done())
        self.assertFalse(task_d.done())

        turn1_release.set()
        await task_a

        out_b = await asyncio.wait_for(task_b, timeout=1.0)
        out_c = await asyncio.wait_for(task_c, timeout=1.0)
        out_d = await asyncio.wait_for(task_d, timeout=1.0)

        self.assertEqual(out_b["reason"], "multitarget_batch")
        self.assertEqual(out_c["reason"], "multitarget_batched")
        self.assertEqual(out_d["reason"], "multitarget_batched")
        self.assertEqual(len(out_b["multitarget_slots"]), 3)
        self.assertEqual([s["slot"] for s in out_b["multitarget_slots"]], ["1", "2", "3"])
        self.assertEqual([s["sender_id"] for s in out_b["multitarget_slots"]], ["50002", "50003", "50004"])
        self.assertEqual([s["quote_msg_id"] for s in out_b["multitarget_slots"]], ["90002", "90003", "90004"])

        # Zone C injection: 0 bytes added to system_prompt; short slot tags ride extra_user_content_parts.
        prepared_b = _make_prepared(event_id="90002", sender_id="50002")
        ev_b.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prepared_b})
        await prepare_group_turn_notes(ev_b, prepared_b, application=NS(messages=None, runtime=None), now=datetime.now(timezone.utc))

        req = NS(system_prompt="固定系统人格前缀", extra_user_content_parts=[])
        inject_core_turn_notes(ev_b, req)

        self.assertEqual(req.system_prompt, "固定系统人格前缀")
        joined_user_parts = "\n".join(getattr(part, "text", str(part)) for part in req.extra_user_content_parts)
        self.assertIn("<companion_v2_group_multitarget>", joined_user_parts)
        self.assertIn('[slot="1"]', joined_user_parts)
        self.assertIn('[slot="2"]', joined_user_parts)
        self.assertIn('[slot="3"]', joined_user_parts)
        self.assertIn('<pc_reply slot="1">', joined_user_parts)
        # Never force the model to echo raw platform IDs.
        self.assertNotIn("90002", joined_user_parts)
        self.assertNotIn("50002", joined_user_parts)

        guard.finish_turn(ev_b)
        self.assertEqual(guard._keys, {})
        self.assertEqual(guard._group_waiters, {})

    async def test_batch_cap_four_speakers_and_exception_drains_remaining_without_starvation(self):
        guard = CoreReplyFollowUpGuard(active_runners_getter=lambda: {}, host_serializes_media=False)
        umo = "onebot_qq:GroupMessage:88002"
        ev0 = _make_group_event(umo=umo, sender_id="60000", message_id="91000", text="先跑")
        ready = asyncio.Event()
        release = asyncio.Event()

        async def run0():
            await guard.enter(ev0, event_ref="e0", channel="group")
            ready.set()
            await release.wait()

        t0 = asyncio.create_task(run0())
        await ready.wait()

        queued_events = [
            _make_group_event(umo=umo, sender_id=f"6000{i}", message_id=f"9100{i}", text=f"问题{i}")
            for i in range(1, 7)
        ]
        # Task 1 (batch 1 leader) deliberately raises an exception after waking to verify try/finally drain.
        batch1_started = asyncio.Event()
        batch1_outcome = {}

        async def run_leader_then_crash():
            out = await guard.enter(queued_events[0], event_ref="e1", channel="group")
            batch1_outcome.update(out)
            batch1_started.set()
            await asyncio.sleep(0.01)
            raise RuntimeError("simulated leader failure")

        tasks = [asyncio.create_task(run_leader_then_crash())]
        await asyncio.sleep(0.01)
        for idx, ev in enumerate(queued_events[1:], start=2):
            tasks.append(asyncio.create_task(guard.enter(ev, event_ref=f"e{idx}", channel="group")))
            await asyncio.sleep(0.005)

        release.set()
        await t0
        await asyncio.wait_for(batch1_started.wait(), timeout=1.0)

        # Batch 1 must cap strictly at 4 distinct speakers.
        self.assertEqual(batch1_outcome["reason"], "multitarget_batch")
        self.assertEqual(len(batch1_outcome["multitarget_slots"]), GROUP_MULTITARGET_MAX_SPEAKERS)
        self.assertEqual(
            [s["sender_id"] for s in batch1_outcome["multitarget_slots"]],
            ["60001", "60002", "60003", "60004"],
        )

        # Wait for crashed leader task; its done callback must wake speakers 5 & 6 with zero starvation.
        with self.assertRaises(RuntimeError):
            await tasks[0]
        outs_2_to_4 = await asyncio.wait_for(asyncio.gather(*tasks[1:4]), timeout=1.0)
        self.assertTrue(all(item["reason"] == "multitarget_batched" for item in outs_2_to_4))

        out_5, out_6 = await asyncio.wait_for(asyncio.gather(tasks[4], tasks[5]), timeout=1.0)
        self.assertEqual(out_5["reason"], "multitarget_batch")
        self.assertEqual(out_6["reason"], "multitarget_batched")
        self.assertEqual([s["sender_id"] for s in out_5["multitarget_slots"]], ["60005", "60006"])

        guard.finish_turn(queued_events[4])
        self.assertEqual(guard._keys, {})
        self.assertEqual(guard._group_waiters, {})

    async def test_g1_cross_speaker_media_never_merged_and_preserves_own_followup_order(self):
        guard = CoreReplyFollowUpGuard(active_runners_getter=lambda: {}, host_serializes_media=False)
        umo = "onebot_qq:GroupMessage:88003"
        ev_a = _make_group_event(umo=umo, sender_id="70001", message_id="92001", text="在跑")
        ev_b = _make_group_event(umo=umo, sender_id="70002", message_id="92002", text="纯文本B")
        ev_c_img = _make_group_event(
            umo=umo, sender_id="70003", message_id="92003", text="看图",
            components=[Plain("看图"), Image(file="pic.png")],
        )
        ev_c_txt = _make_group_event(umo=umo, sender_id="70003", message_id="92004", text="这张好看吗")
        ev_d = _make_group_event(umo=umo, sender_id="70004", message_id="92005", text="纯文本D")

        ready = asyncio.Event()
        release = asyncio.Event()

        async def run_a():
            await guard.enter(ev_a, event_ref="ea", channel="group")
            ready.set()
            await release.wait()

        ta = asyncio.create_task(run_a())
        await ready.wait()

        b_entered = asyncio.Event()
        b_release = asyncio.Event()
        b_out: dict = {}
        c_img_entered = asyncio.Event()
        c_img_release = asyncio.Event()
        c_img_out: dict = {}

        async def run_b():
            b_out.update(await guard.enter(ev_b, event_ref="eb", channel="group"))
            b_entered.set()
            await b_release.wait()

        async def run_c_img():
            c_img_out.update(await guard.enter(ev_c_img, event_ref="ec-img", channel="group"))
            c_img_entered.set()
            await c_img_release.wait()

        tb = asyncio.create_task(run_b())
        await asyncio.sleep(0.01)
        tc_img = asyncio.create_task(run_c_img())
        await asyncio.sleep(0.01)
        tc_txt = asyncio.create_task(guard.enter(ev_c_txt, event_ref="ec-txt", channel="group"))
        await asyncio.sleep(0.01)
        td = asyncio.create_task(guard.enter(ev_d, event_ref="ed", channel="group"))
        await asyncio.sleep(0.02)

        release.set()
        await ta

        await asyncio.wait_for(b_entered.wait(), timeout=1.0)
        out_d = await asyncio.wait_for(td, timeout=1.0)
        # B and D batch together; C's image AND C's follow-up text MUST stay out of that batch.
        self.assertEqual(b_out["reason"], "multitarget_batch")
        self.assertEqual(out_d["reason"], "multitarget_batched")
        self.assertEqual([s["sender_id"] for s in b_out["multitarget_slots"]], ["70002", "70004"])
        self.assertFalse(c_img_entered.is_set())
        self.assertFalse(tc_txt.done())

        # Finish B+D batch -> C's image runs in its own independent multimodal turn!
        b_release.set()
        await tb
        await asyncio.wait_for(c_img_entered.wait(), timeout=1.0)
        self.assertEqual(c_img_out["reason"], "prior_turn_finished")
        self.assertEqual(c_img_out["multitarget_slots"], ())
        self.assertFalse(tc_txt.done())

        # Once C's image begins in the agent runner, C's follow-up text releases in order.
        guard.mark_agent_begin(ev_c_img)
        out_c_txt = await asyncio.wait_for(tc_txt, timeout=1.0)
        self.assertEqual(out_c_txt["reason"], "prior_media_started")

        c_img_release.set()
        await tc_img
        guard.finish_turn(ev_c_txt)
        self.assertEqual(guard._keys, {})
        self.assertEqual(guard._group_waiters, {})

    async def test_no_45s_weak_followup_timeout_drop(self):
        """Per user instruction, waiting past 45s must NOT silently drop non-@ group messages."""
        now = [0.0]
        guard = CoreReplyFollowUpGuard(
            wait_timeout_seconds=180.0,
            clock=lambda: now[0],
            active_runners_getter=lambda: {},
            host_serializes_media=False,
        )
        umo = "onebot_qq:GroupMessage:88004"
        ev_a = _make_group_event(umo=umo, sender_id="71001", message_id="93001", text="长轮次")
        ev_b = _make_group_event(umo=umo, sender_id="71002", message_id="93002", text="继续聊")

        ready = asyncio.Event()
        release = asyncio.Event()

        async def run_a():
            await guard.enter(ev_a, event_ref="ea", channel="group")
            ready.set()
            await release.wait()

        ta = asyncio.create_task(run_a())
        await ready.wait()

        tb = asyncio.create_task(guard.enter(ev_b, event_ref="eb", channel="group"))
        await asyncio.sleep(0.02)
        # Advance monotonic clock by 65 seconds (> 45s, < 180s).
        now[0] += 65.0
        release.set()
        await ta

        out_b = await asyncio.wait_for(tb, timeout=1.0)
        self.assertEqual(out_b["reason"], "prior_turn_finished")
        self.assertGreaterEqual(out_b["waited_ms"], 65000)
        guard.finish_turn(ev_b)
        self.assertEqual(guard._keys, {})

    async def test_streaming_one_char_chunks_zero_leak_per_slot_quotes_and_memory_segments(self):
        ev = _make_group_event(sender_id="50002", message_id="90002", text="会弹李斯特的钟吗")
        prepared = _make_prepared(
            event_id="90002",
            sender_id="50002",
            reply_quote_enabled=True,
            reply_mention_speaker_enabled=True,
        )
        slots = (
            {"slot": "1", "sender_id": "50002", "display_name": "成员B", "quote_msg_id": "90002", "message_ids": ("90002",), "recalled": False},
            {"slot": "2", "sender_id": "50003", "display_name": "成员C", "quote_msg_id": "90003", "message_ids": ("90003",), "recalled": False},
            {"slot": "3", "sender_id": "50004", "display_name": "成员D", "quote_msg_id": "90004", "message_ids": ("90004",), "recalled": False},
        )
        ev.set_extra(GROUP_MULTITARGET_EXTRA, {
            "slots": slots,
            "slot_map": {s["slot"]: s for s in slots},
            "speaker_count": 3,
        })

        async def _prepare_send(current, message, _authorize, segment_index, _segment_count):
            return prepare_core_reply_outbound_message(ev, current, message, segment_index=segment_index)

        prepare_core_reply_event(
            ev,
            prepared,
            authorize=AsyncMock(return_value=Outcome.success(True)),
            prepare_send=_prepare_send,
        )
        prepare_core_reply_segmentation(ev)

        full_stream = (
            '<pc_reply slot="1">会弹李斯特的钟，高音跳度挺练手。</pc_reply>'
            '<pc_reply slot="2">最难的曲子还是看技术短板。</pc_reply>'
            '<pc_reply slot="3">白色相簿2我当然知道呀！</pc_reply>'
        )

        async def char_generator():
            for ch in full_stream:
                yield MessageChain(chain=[Plain(ch)])

        await send_managed_core_stream(ev, char_generator())

        self.assertEqual(len(ev.sent), 3)
        expected_quotes = ["90002", "90003", "90004"]
        expected_ats = ["50002", "50003", "50004"]
        expected_texts = [
            "会弹李斯特的钟，高音跳度挺练手。",
            "最难的曲子还是看技术短板。",
            "白色相簿2我当然知道呀！",
        ]
        for idx, msg in enumerate(ev.sent):
            chain = msg.chain
            replies = [c for c in chain if isinstance(c, Reply)]
            ats = [c for c in chain if isinstance(c, At)]
            plain = "".join(c.text for c in chain if isinstance(c, Plain))
            self.assertEqual([str(r.id) for r in replies], [expected_quotes[idx]])
            self.assertEqual([str(a.qq) for a in ats], [expected_ats[idx]])
            self.assertEqual(plain, expected_texts[idx])
            self.assertNotIn("<pc_reply", plain)
            self.assertNotIn("</pc_reply", plain)

        # PR-4 MC neutral contract: _memory_outgoing_segments populated with exact routing.
        segments = ev.get_extra(MEMORY_OUTGOING_SEGMENTS_EXTRA)
        self.assertEqual(
            segments,
            [
                {"target_sender_id": "50002", "target_sender_name": "成员B", "quote_msg_id": "90002", "text": expected_texts[0]},
                {"target_sender_id": "50003", "target_sender_name": "成员C", "quote_msg_id": "90003", "text": expected_texts[1]},
                {"target_sender_id": "50004", "target_sender_name": "成员D", "quote_msg_id": "90004", "text": expected_texts[2]},
            ],
        )
        restore_core_reply_event(ev)

    async def test_forged_unknown_slot_and_untagged_multitarget_degrade_without_wrong_quote(self):
        ev = _make_group_event(sender_id="50002", message_id="90002", text="你好")
        prepared = _make_prepared(
            event_id="90002",
            sender_id="50002",
            reply_quote_enabled=True,
            reply_mention_speaker_enabled=True,
        )
        slots = (
            {"slot": "1", "sender_id": "50002", "display_name": "成员B", "quote_msg_id": "90002", "message_ids": ("90002",), "recalled": False},
            {"slot": "2", "sender_id": "50003", "display_name": "成员C", "quote_msg_id": "90003", "message_ids": ("90003",), "recalled": False},
        )
        ev.set_extra(GROUP_MULTITARGET_EXTRA, {
            "slots": slots,
            "slot_map": {s["slot"]: s for s in slots},
            "speaker_count": 2,
        })

        async def _prepare_send(current, message, _authorize, segment_index, _segment_count):
            return prepare_core_reply_outbound_message(ev, current, message, segment_index=segment_index)

        prepare_core_reply_event(
            ev,
            prepared,
            authorize=AsyncMock(return_value=Outcome.success(True)),
            prepare_send=_prepare_send,
        )
        prepare_core_reply_segmentation(ev)

        async def forged_gen():
            yield MessageChain(chain=[Plain('<pc_reply slot="99">伪造槽位正文</pc_reply>未标注的公共句')])

        with self.assertLogs("astrbot_host.core_reply_outbound", level="WARNING"):
            await send_managed_core_stream(ev, forged_gen())

        self.assertEqual(len(ev.sent), 2)
        for msg in ev.sent:
            self.assertFalse(any(isinstance(c, Reply) for c in msg.chain))
            self.assertFalse(any(isinstance(c, At) for c in msg.chain))
            plain = "".join(c.text for c in msg.chain if isinstance(c, Plain))
            self.assertNotIn("<pc_reply", plain)
            self.assertNotIn("slot=", plain)
        segments = ev.get_extra(MEMORY_OUTGOING_SEGMENTS_EXTRA)
        self.assertEqual(len(segments), 2)
        self.assertTrue(all(seg["target_sender_id"] == "" and seg["quote_msg_id"] == "" for seg in segments))
        restore_core_reply_event(ev)

    async def test_non_streaming_send_parts_routes_multitarget_blocks(self):
        ev = _make_group_event(sender_id="50002", message_id="90002", text="你好")
        prepared = _make_prepared(event_id="90002", sender_id="50002", reply_quote_enabled=True)
        slots = (
            {"slot": "1", "sender_id": "50002", "display_name": "成员B", "quote_msg_id": "90002", "message_ids": ("90002",), "recalled": False},
            {"slot": "2", "sender_id": "50003", "display_name": "成员C", "quote_msg_id": "90003", "message_ids": ("90003",), "recalled": False},
        )
        ev.set_extra(GROUP_MULTITARGET_EXTRA, {
            "slots": slots,
            "slot_map": {s["slot"]: s for s in slots},
            "speaker_count": 2,
        })

        async def _prepare_send(current, message, _authorize, segment_index, _segment_count):
            return prepare_core_reply_outbound_message(ev, current, message, segment_index=segment_index)

        prepare_core_reply_event(
            ev,
            prepared,
            authorize=AsyncMock(return_value=Outcome.success(True)),
            prepare_send=_prepare_send,
        )
        prepare_core_reply_segmentation(ev)
        ev.get_extra(CORE_REPLY_CONTEXT_EXTRA)["delivery_guard_active"] = True

        await ev.send(MessageChain(chain=[Plain('<pc_reply slot="1">答复一</pc_reply><pc_reply slot="2">答复二</pc_reply>')]))

        self.assertEqual(len(ev.sent), 2)
        self.assertEqual([str(c.id) for c in ev.sent[0].chain if isinstance(c, Reply)], ["90002"])
        self.assertEqual([str(c.id) for c in ev.sent[1].chain if isinstance(c, Reply)], ["90003"])
        self.assertEqual(
            ev.get_extra(MEMORY_OUTGOING_SEGMENTS_EXTRA),
            [
                {"target_sender_id": "50002", "target_sender_name": "成员B", "quote_msg_id": "90002", "text": "答复一"},
                {"target_sender_id": "50003", "target_sender_name": "成员C", "quote_msg_id": "90003", "text": "答复二"},
            ],
        )
        restore_core_reply_event(ev)

    async def test_g2_recall_evicts_queued_group_waiter_and_revokes_host_pending_steer(self):
        guard = CoreReplyFollowUpGuard(active_runners_getter=lambda: {}, host_serializes_media=False)
        umo = "onebot_qq:GroupMessage:88005"
        scope = _make_scope("88005")
        ev_a = _make_group_event(umo=umo, sender_id="80001", message_id="94001", text="在跑")
        ev_b = _make_group_event(umo=umo, sender_id="80002", message_id="94002", text="马上撤回")
        ev_c = _make_group_event(umo=umo, sender_id="80003", message_id="94003", text="正常问题")

        ready = asyncio.Event()
        release = asyncio.Event()

        async def run_a():
            await guard.enter(ev_a, event_ref="ea", channel="group")
            ready.set()
            await release.wait()

        ta = asyncio.create_task(run_a())
        await ready.wait()

        tb = asyncio.create_task(guard.enter(ev_b, event_ref="eb", channel="group"))
        await asyncio.sleep(0.01)
        tc = asyncio.create_task(guard.enter(ev_c, event_ref="ec", channel="group"))
        await asyncio.sleep(0.02)

        # Mock an AstrBot 4.30 active turn exposing discard_pending_steer(mid).
        discarded_mids: list[str] = []

        class _FakeHostTurn:
            def discard_pending_steer(self, mid: str) -> bool:
                discarded_mids.append(mid)
                return mid == "94099"

        fake_runtime = NS(
            _active_main={umo: _FakeHostTurn()},
            active_turn=lambda key: _FakeHostTurn() if key == umo else None,
        )
        fake_ctx = NS(agent=NS(_runtimes={"astrbot": fake_runtime}))

        # 1. Recall queued ev_b -> evicted immediately with reason="recalled".
        recall_b = MessageRecall("inst-test", "onebot_qq", "bot-test", "10000", ScopeKind.GROUP, "88005", "94002", "80002")
        aborted_b = abort_active_core_reply(recall_b, "94002", astrbot_context=fake_ctx)
        self.assertGreaterEqual(aborted_b, 1)
        out_b = await asyncio.wait_for(tb, timeout=1.0)
        self.assertEqual(out_b["reason"], "recalled")

        # 2. Recall a steered message in host active turn -> discard_pending_steer invoked!
        recall_steer = MessageRecall("inst-test", "onebot_qq", "bot-test", "10000", ScopeKind.GROUP, "88005", "94099", "80001")
        aborted_steer = abort_active_core_reply(recall_steer, "94099", astrbot_context=fake_ctx)
        self.assertEqual(aborted_steer, 1)
        self.assertIn("94099", discarded_mids)

        # 3. Remaining speaker C still runs cleanly after A finishes.
        release.set()
        await ta
        out_c = await asyncio.wait_for(tc, timeout=1.0)
        self.assertEqual(out_c["reason"], "prior_turn_finished")
        guard.finish_turn(ev_c)
        self.assertEqual(guard._keys, {})
        self.assertEqual(guard._group_waiters, {})

    def test_g5_pure_text_reply_emits_zero_attachment_guidance(self):
        # 1. frozen_image_locators skips OneBot Reply whose chain is already populated with pure text.
        text_reply_ev = _make_group_event(
            components=[Reply(id="95001", sender_id="50001", chain=[Plain("纯文本消息")]), Plain("同意")],
        )
        self.assertEqual(frozen_image_locators(text_reply_ev), ())

        # 2. _attachment_guidance returns "" for _QuotedImages with empty images=().
        empty_quote = _QuotedImages(
            position=0, message_id="95002", sender_id="50001", sent_at=None, images=(), event=text_reply_ev, client=None,
        )
        self.assertEqual(_attachment_guidance(NS(image_locators=(empty_quote,))), "")

        # 3. Real direct image or quoted image STILL emits accurate attachment guidance.
        real_locator = NativeImageLocator(0, "https://example.invalid/pic.png")
        self.assertIn("本轮用户随消息附了 1 张图", _attachment_guidance(NS(image_locators=(real_locator,))))
        non_empty_quote = _QuotedImages(
            position=0, message_id="95003", sender_id="50001", sent_at=None, images=(real_locator,), event=text_reply_ev, client=None,
        )
        self.assertIn("本轮用户随消息附了 1 张图", _attachment_guidance(NS(image_locators=(non_empty_quote,))))

    async def test_g6_deferred_whole_voice_anchors_single_target_and_splits_multitarget(self):
        voice_policy = VoiceReplyPolicy(
            generation_mode="model_tag",
            trigger_mode="always",
            segment_mode="whole",
            delivery_mode="voice_and_text",
            language="zh",
        )

        # Case 1: Single-target group deferred whole-reply TTS attaches Reply(id=event_id).
        ev_single = _make_group_event(sender_id="50001", message_id="96001", text="说句话听听")
        prepared_single = _make_prepared(
            event_id="96001", sender_id="50001", reply_quote_enabled=True, voice_policy=voice_policy,
        )
        prepare_core_reply_event(
            ev_single, prepared_single, authorize=AsyncMock(return_value=Outcome.success(True)),
        )
        prepare_core_reply_segmentation(ev_single)
        core_single = ev_single.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        core_single["_voice_async_runtime"] = {"renderer": AsyncMock(), "delivery": None}

        async def _fake_synth_single(event, prepared, **kwargs):
            return MessageChain(chain=[Record(file="fake-single.wav")])

        async def single_gen():
            yield MessageChain(chain=[Plain("<pc_tts>你好呀</pc_tts>")])

        with patch("astrbot_host.core_reply_voice.synthesize_deferred_whole_voice", side_effect=_fake_synth_single):
            await send_managed_core_stream(ev_single, single_gen())

        voice_msgs_single = [m for m in ev_single.sent if any(isinstance(c, Record) for c in m.chain)]
        self.assertEqual(len(voice_msgs_single), 1)
        self.assertEqual([str(c.id) for c in voice_msgs_single[0].chain if isinstance(c, Reply)], ["96001"])
        restore_core_reply_event(ev_single)

        # Case 2: Multi-target group deferred whole-reply TTS splits per slot with per-slot Reply(id).
        ev_multi = _make_group_event(sender_id="50002", message_id="96002", text="你好")
        ev_multi.supports_voice_quote = True
        prepared_multi = _make_prepared(
            event_id="96002", sender_id="50002", reply_quote_enabled=True, voice_policy=voice_policy,
        )
        slots = (
            {"slot": "1", "sender_id": "50002", "display_name": "成员B", "quote_msg_id": "96002", "message_ids": ("96002",), "recalled": False},
            {"slot": "2", "sender_id": "50003", "display_name": "成员C", "quote_msg_id": "96003", "message_ids": ("96003",), "recalled": False},
        )
        ev_multi.set_extra(GROUP_MULTITARGET_EXTRA, {
            "slots": slots,
            "slot_map": {s["slot"]: s for s in slots},
            "speaker_count": 2,
        })
        prepare_core_reply_event(
            ev_multi, prepared_multi, authorize=AsyncMock(return_value=Outcome.success(True)),
        )
        prepare_core_reply_segmentation(ev_multi)
        core_multi = ev_multi.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        core_multi["_voice_async_runtime"] = {"renderer": AsyncMock(), "delivery": None}

        synth_calls: list[dict] = []

        async def _fake_synth_multi(event, prepared, **kwargs):
            synth_calls.append(kwargs)
            return MessageChain(chain=[Record(file=f"slot-{len(synth_calls)}.wav")])

        async def multi_gen():
            yield MessageChain(chain=[Plain('<pc_reply slot="1"><pc_tts>给B的语音</pc_tts></pc_reply><pc_reply slot="2"><pc_tts>给C的语音</pc_tts></pc_reply>')])

        with patch("astrbot_host.core_reply_voice.synthesize_deferred_whole_voice", side_effect=_fake_synth_multi):
            await send_managed_core_stream(ev_multi, multi_gen())

        self.assertEqual(len(synth_calls), 2)
        self.assertFalse(synth_calls[0].get("skip_cooldown_claim"))
        self.assertTrue(synth_calls[1].get("skip_cooldown_claim"))
        self.assertEqual(synth_calls[0]["visible_text"], "给B的语音")
        self.assertEqual(synth_calls[1]["visible_text"], "给C的语音")
        voice_msgs_multi = [m for m in ev_multi.sent if any(isinstance(c, Record) for c in m.chain)]
        self.assertEqual(len(voice_msgs_multi), 2)
        self.assertEqual([str(c.id) for c in voice_msgs_multi[0].chain if isinstance(c, Reply)], ["96002"])
        self.assertEqual([str(c.id) for c in voice_msgs_multi[1].chain if isinstance(c, Reply)], ["96003"])
        restore_core_reply_event(ev_multi)

    async def test_g7_merge_scope_group_never_suppresses_different_speaker_explicit_mentions(self):
        now = [0.0]
        cfg = GroupHighIntensityQueueConfig(
            enabled=True,
            burst_window_seconds=10.0,
            burst_rate_threshold=3,
            burst_merge_seconds=4.0,
            burst_max_messages=8,
            merge_scope="group",
        )
        manager = GroupDebounce(
            policy=Policy(min_seconds=0.05, max_seconds=0.08, total_seconds=0.2),
            high_intensity=cfg,
            clock=lambda: now[0],
        )
        self.addAsyncCleanup(manager.close)

        for idx in range(3):
            now[0] += 0.1
            manager.observe("g-at", f"warm-{idx}", eligible=False, event_id=f"w-{idx}")

        now[0] += 0.1
        ev_a = _make_group_event(sender_id="member_A", message_id="97001", text="你会弹李斯特的钟吗")
        ev_b = _make_group_event(sender_id="member_B", message_id="97002", text="最难的钢琴曲是什么")

        res_a = manager.reserve_group("g-at", "member_A", ev_a, "你会弹李斯特的钟吗", event_id="97001", priority=1)
        now[0] += 0.2
        res_b = manager.reserve_group("g-at", "member_B", ev_b, "最难的钢琴曲是什么", event_id="97002", priority=1)
        self.assertIsNotNone(res_a)
        self.assertIsNotNone(res_b)
        self.assertNotEqual(res_a.key, res_b.key)

        now[0] += 7.0
        self.assertEqual(await manager.wait_for_quiet(res_a, ev_a), "ready")
        self.assertEqual(await manager.wait_for_quiet(res_b, ev_b), "ready")
        entries_a = await manager.finish(res_a, ev_a)
        entries_b = await manager.finish(res_b, ev_b)
        self.assertEqual([e[1] for e in entries_a], ["你会弹李斯特的钟吗"])
        self.assertEqual([e[1] for e in entries_b], ["最难的钢琴曲是什么"])

    def test_text_processing_preserves_inner_prose_and_code_examples(self):
        # Code block example stays literal; prose <pc_reply> wrapper is unwrapped without losing body.
        sample = '<pc_reply slot="1">正常回复内容</pc_reply>\n```xml\n<pc_reply slot="1">示例</pc_reply>\n```'
        stripped = strip_internal_expression_protocol(sample)
        self.assertIn("正常回复内容", stripped)
        self.assertNotIn('<pc_reply slot="1">正常回复内容', stripped)
        self.assertIn('```xml\n<pc_reply slot="1">示例</pc_reply>\n```', stripped)

        blocks = split_reply_target_blocks('<pc_reply slot="1">第一段</pc_reply><pc_reply slot="2">第二段</pc_reply>')
        self.assertEqual(blocks, [
            {"attrs": {"slot": "1"}, "text": "第一段"},
            {"attrs": {"slot": "2"}, "text": "第二段"},
        ])

        # Streaming filter holds arbitrary split tags cleanly with zero leakage.
        flt = InternalExpressionProtocolFilter()
        streamed = '<pc_reply slot="1">你好</pc_reply><pc_reply slot="2">再见</pc_reply>'
        routed = []
        for ch in streamed:
            routed.extend(flt.feed_routed(ch))
        routed.extend(flt.finish_routed())
        self.assertEqual(flt.visible_text, "你好再见")
        self.assertEqual(routed[0], ("target_open", {"slot": "1"}))
        self.assertIn(("target_open", {"slot": "2"}), routed)

        note = format_group_multitarget_turn_note([
            {"slot": "1", "display_name": "成员A", "text": "问题一", "recalled": False},
            {"slot": "2", "display_name": "成员B", "text": "问题二", "recalled": True},
        ])
        self.assertIn("问题一", note)
        self.assertNotIn("问题二", note)

    async def test_multi_bubble_per_slot_quotes_only_first_bubble_of_each_slot(self):
        from companion_v2.conversation.segment_control import LLM_SEGMENT_MARKER

        ev = _make_group_event(sender_id="50002", message_id="98002", text="你好")
        prepared = _make_prepared(event_id="98002", sender_id="50002", reply_quote_enabled=True)
        slots = (
            {"slot": "1", "sender_id": "50002", "display_name": "成员B", "quote_msg_id": "98002", "message_ids": ("98002",), "recalled": False},
            {"slot": "2", "sender_id": "50003", "display_name": "成员C", "quote_msg_id": "98003", "message_ids": ("98003",), "recalled": False},
        )
        ev.set_extra(GROUP_MULTITARGET_EXTRA, {
            "slots": slots,
            "slot_map": {s["slot"]: s for s in slots},
            "speaker_count": 2,
        })

        async def _prepare_send(current, message, _authorize, segment_index, _segment_count):
            return prepare_core_reply_outbound_message(ev, current, message, segment_index=segment_index)

        prepare_core_reply_event(
            ev, prepared, authorize=AsyncMock(return_value=Outcome.success(True)), prepare_send=_prepare_send,
        )
        prepare_core_reply_segmentation(ev)

        payload = (
            f'<pc_reply slot="1">第一条给B\n{LLM_SEGMENT_MARKER}\n第二条补充给B</pc_reply>'
            f'<pc_reply slot="2">第一条给C</pc_reply>'
        )

        async def gen():
            yield MessageChain(chain=[Plain(payload)])

        await send_managed_core_stream(ev, gen())
        self.assertEqual(len(ev.sent), 3)
        self.assertEqual([str(c.id) for c in ev.sent[0].chain if isinstance(c, Reply)], ["98002"])
        self.assertEqual([str(c.id) for c in ev.sent[1].chain if isinstance(c, Reply)], [])
        self.assertEqual([str(c.id) for c in ev.sent[2].chain if isinstance(c, Reply)], ["98003"])
        restore_core_reply_event(ev)

    async def test_recalled_slot_filtered_by_turn_notes_and_rejected_at_outbound(self):
        scope = _make_scope("88009")
        ev = _make_group_event(umo="onebot_qq:GroupMessage:88009", sender_id="50002", message_id="99002", text="你好")
        prepared = _make_prepared(event_id="99002", sender_id="50002", scope=scope, reply_quote_enabled=True)
        slots = (
            {"slot": "1", "sender_id": "50002", "display_name": "成员B", "quote_msg_id": "99002", "message_ids": ("99002",), "text": "正常问题", "recalled": False},
            {"slot": "2", "sender_id": "50003", "display_name": "成员C", "quote_msg_id": "99003", "message_ids": ("99003",), "text": "已撤回问题", "recalled": False},
        )
        ev.set_extra(GROUP_MULTITARGET_EXTRA, {
            "slots": slots,
            "slot_map": {s["slot"]: s for s in slots},
            "speaker_count": 2,
        })
        ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prepared})
        fake_recalls = NS(recalled=lambda _s, mid, _spk: mid == "99003")
        await prepare_group_turn_notes(
            ev, prepared, application=NS(messages=NS(recalls=fake_recalls), runtime=None), now=datetime.now(timezone.utc),
        )
        note = ev.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_turn_notes"]["group_multitarget"]
        self.assertIn("正常问题", note)
        self.assertNotIn("已撤回问题", note)
        self.assertTrue(slots[1]["recalled"])

    async def test_buffered_stream_preserves_multitarget_slot_routing(self):
        ev = _make_group_event(sender_id="50002", message_id="99102", text="你好")
        prepared = _make_prepared(event_id="99102", sender_id="50002", reply_quote_enabled=True)
        prepared["segmentation_settings"]["streaming_mode"] = "buffered"
        slots = (
            {"slot": "1", "sender_id": "50002", "display_name": "成员B", "quote_msg_id": "99102", "message_ids": ("99102",), "recalled": False},
            {"slot": "2", "sender_id": "50003", "display_name": "成员C", "quote_msg_id": "99103", "message_ids": ("99103",), "recalled": False},
        )
        ev.set_extra(GROUP_MULTITARGET_EXTRA, {
            "slots": slots,
            "slot_map": {s["slot"]: s for s in slots},
            "speaker_count": 2,
        })

        async def _prepare_send(current, message, _authorize, segment_index, _segment_count):
            return prepare_core_reply_outbound_message(ev, current, message, segment_index=segment_index)

        prepare_core_reply_event(
            ev, prepared, authorize=AsyncMock(return_value=Outcome.success(True)), prepare_send=_prepare_send,
        )
        prepare_core_reply_segmentation(ev)

        async def buffered_gen():
            yield MessageChain(chain=[Plain('<pc_reply slot="1">缓冲答复B</pc_reply>')])
            yield MessageChain(chain=[Plain('<pc_reply slot="2">缓冲答复C</pc_reply>')])

        await send_managed_core_stream(ev, buffered_gen())
        self.assertEqual(len(ev.sent), 2)
        self.assertEqual([str(c.id) for c in ev.sent[0].chain if isinstance(c, Reply)], ["99102"])
        self.assertEqual([str(c.id) for c in ev.sent[1].chain if isinstance(c, Reply)], ["99103"])
        self.assertNotIn("<pc_reply", "".join(c.text for c in ev.sent[0].chain if isinstance(c, Plain)))
        restore_core_reply_event(ev)

    async def test_recalling_batch_leader_preserves_surviving_peer_slot_and_aborts_when_all_recalled(self):
        scope = _make_scope("88010")
        ev = _make_group_event(umo="onebot_qq:GroupMessage:88010", sender_id="50002", message_id="99202", text="你好")
        prepared = _make_prepared(event_id="99202", sender_id="50002", scope=scope, reply_quote_enabled=True)
        slots = (
            {"slot": "1", "sender_id": "50002", "display_name": "成员B", "quote_msg_id": "99202", "message_ids": ("99202",), "recalled": False},
            {"slot": "2", "sender_id": "50003", "display_name": "成员C", "quote_msg_id": "99203", "message_ids": ("99203",), "recalled": False},
        )
        ev.set_extra(GROUP_MULTITARGET_EXTRA, {
            "slots": slots,
            "slot_map": {s["slot"]: s for s in slots},
            "speaker_count": 2,
        })
        prepare_core_reply_event(ev, prepared, authorize=AsyncMock(return_value=Outcome.success(True)))
        try:
            # Leader B recalls 99202 -> slot 1 marked recalled, but whole turn stays alive for surviving slot 2 (C)!
            recall_leader = MessageRecall("inst-test", "onebot_qq", "bot-test", "10000", ScopeKind.GROUP, "88010", "99202", "50002")
            res1 = abort_active_core_reply(recall_leader, "99202")
            self.assertEqual(res1, 1)
            self.assertTrue(slots[0]["recalled"])
            self.assertFalse(slots[1]["recalled"])
            self.assertFalse(ev.get_extra(CORE_REPLY_CONTEXT_EXTRA).get("recall_aborted", False))

            # If slot 2 is ALSO recalled via its own peer message_id, 0 slots survive -> full turn aborts cleanly.
            recall_peer = MessageRecall("inst-test", "onebot_qq", "bot-test", "10000", ScopeKind.GROUP, "88010", "99203", "50003")
            res2 = abort_active_core_reply(recall_peer, "99203")
            self.assertEqual(res2, 1)
            self.assertTrue(slots[1]["recalled"])
            self.assertTrue(ev.get_extra(CORE_REPLY_CONTEXT_EXTRA).get("recall_aborted", False))
            self.assertTrue(ev.get_extra("agent_stop_requested"))
        finally:
            restore_core_reply_event(ev)

    async def test_p0_revoke_host_steer_real_astrbot_430_agent_turn_and_runner_fallback(self):
        umo = "onebot_qq:GroupMessage:88011"
        active_ev = _make_group_event(umo=umo, sender_id="50001", message_id="99300", text="在跑")

        # Real AstrBot 4.30 shape: _RuntimeActiveRunnersView unwraps turn.session._runner,
        # while AgentTurn exposes discard_pending_steer and ToolLoopAgentRunner exposes discard_pending_follow_up.
        turn_calls: list[str] = []
        runner_calls: list[str] = []

        class _FakeToolLoopRunner:
            def __init__(self, event):
                self.run_context = NS(context=NS(event=event))

            def discard_pending_follow_up(self, mid: str) -> bool:
                runner_calls.append(mid)
                return mid == "99312"

        class _FakeAgentTurn430:
            def __init__(self, runner, event):
                self.session = NS(_runner=runner)
                self.input = NS(event=event)

            def discard_pending_steer(self, mid: str) -> bool:
                turn_calls.append(mid)
                return mid == "99311"

        runner = _FakeToolLoopRunner(active_ev)
        turn = _FakeAgentTurn430(runner, active_ev)
        fake_runtime = NS(
            _active_main={umo: turn},
            active_turn=lambda key: turn if key == umo else None,
        )
        fake_ctx = NS(agent=NS(_runtimes={"astrbot": fake_runtime}))

        # 1. AstrBot 4.30 AgentTurn.discard_pending_steer is invoked directly (not lost to runner unwrapping),
        #    and does NOT double-invoke runner.discard_pending_follow_up once revoked.
        recall_turn = MessageRecall("inst-test", "onebot_qq", "bot-test", "10000", ScopeKind.GROUP, "88011", "99311", "50001")
        self.assertEqual(abort_active_core_reply(recall_turn, "99311", astrbot_context=fake_ctx), 1)
        self.assertEqual(turn_calls, ["99311"])
        self.assertEqual(runner_calls, [])

        # 2. Fallback: when a runner only exposes discard_pending_follow_up (no AgentTurn.discard_pending_steer),
        #    active_host_runners fallback invokes discard_pending_follow_up cleanly.
        legacy_turn = NS(session=NS(_runner=runner), input=NS(event=active_ev))
        legacy_runtime = NS(
            _active_main={umo: legacy_turn},
            active_turn=lambda key: legacy_turn if key == umo else None,
        )
        legacy_ctx = NS(agent=NS(_runtimes={"astrbot": legacy_runtime}))
        recall_runner = MessageRecall("inst-test", "onebot_qq", "bot-test", "10000", ScopeKind.GROUP, "88011", "99312", "50001")
        self.assertEqual(abort_active_core_reply(recall_runner, "99312", astrbot_context=legacy_ctx), 1)
        self.assertEqual(runner_calls, ["99312"])

    async def test_p0_recalled_multitarget_slot_silently_suppressed_in_stream_buffered_nonstream_and_voice(self):
        voice_policy = VoiceReplyPolicy(
            generation_mode="model_tag",
            trigger_mode="always",
            segment_mode="whole",
            delivery_mode="voice_and_text",
            language="zh",
        )

        # 1. Incremental streaming + deferred whole voice: slot 1 recalled -> 0 text/voice/memory leak;
        #    surviving slot 2 still delivered with Reply(id=slot2) and slot-2-only voice!
        ev_stream = _make_group_event(sender_id="50002", message_id="99401", text="秘密问题")
        prepared_stream = _make_prepared(
            event_id="99401", sender_id="50002", reply_quote_enabled=True, voice_policy=voice_policy,
        )
        slots_stream = (
            {"slot": "1", "sender_id": "50002", "display_name": "成员B", "quote_msg_id": "99401", "message_ids": ("99401",), "recalled": True},
            {"slot": "2", "sender_id": "50003", "display_name": "成员C", "quote_msg_id": "99402", "message_ids": ("99402",), "recalled": False},
        )
        ev_stream.set_extra(GROUP_MULTITARGET_EXTRA, {
            "slots": slots_stream,
            "slot_map": {s["slot"]: s for s in slots_stream},
            "speaker_count": 2,
        })

        async def _prep_stream(current, message, _authorize, segment_index, _segment_count):
            return prepare_core_reply_outbound_message(ev_stream, current, message, segment_index=segment_index)

        prepare_core_reply_event(
            ev_stream, prepared_stream, authorize=AsyncMock(return_value=Outcome.success(True)), prepare_send=_prep_stream,
        )
        prepare_core_reply_segmentation(ev_stream)
        ev_stream.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_voice_async_runtime"] = {"renderer": AsyncMock(), "delivery": None}

        voice_inputs: list[dict] = []

        async def _fake_synth(event, prepared, **kwargs):
            voice_inputs.append(kwargs)
            return MessageChain(chain=[Record(file="slot2-only.wav")])

        async def stream_gen():
            text = '<pc_reply slot="1"><pc_tts>绝密撤回内容</pc_tts></pc_reply><pc_reply slot="2"><pc_tts>正常给C的回复</pc_tts></pc_reply>'
            for ch in text:
                yield MessageChain(chain=[Plain(ch)])

        with patch("astrbot_host.core_reply_voice.synthesize_deferred_whole_voice", side_effect=_fake_synth):
            await send_managed_core_stream(ev_stream, stream_gen())

        text_msgs = [m for m in ev_stream.sent if any(isinstance(c, Plain) for c in m.chain)]
        voice_msgs = [m for m in ev_stream.sent if any(isinstance(c, Record) for c in m.chain)]
        self.assertEqual(len(text_msgs), 1)
        self.assertEqual("".join(c.text for c in text_msgs[0].chain if isinstance(c, Plain)), "正常给C的回复")
        self.assertEqual([str(c.id) for c in text_msgs[0].chain if isinstance(c, Reply)], ["99402"])
        self.assertEqual(len(voice_inputs), 1)
        self.assertEqual(voice_inputs[0]["visible_text"], "正常给C的回复")
        self.assertNotIn("绝密撤回内容", voice_inputs[0]["visible_text"])
        self.assertEqual(len(voice_msgs), 1)
        self.assertEqual([str(c.id) for c in voice_msgs[0].chain if isinstance(c, Reply)], ["99402"])
        self.assertEqual(
            ev_stream.get_extra(MEMORY_OUTGOING_SEGMENTS_EXTRA),
            [{"target_sender_id": "50003", "target_sender_name": "成员C", "quote_msg_id": "99402", "text": "正常给C的回复"}],
        )
        restore_core_reply_event(ev_stream)

        # 2. Non-streaming send_parts & buffered streaming: recalled slot 1 silently dropped, 0 leak.
        for mode in ("non_stream", "buffered"):
            ev_ns = _make_group_event(sender_id="50002", message_id="99403", text="秘密")
            prep_ns = _make_prepared(event_id="99403", sender_id="50002", reply_quote_enabled=True)
            if mode == "buffered":
                prep_ns["segmentation_settings"]["streaming_mode"] = "buffered"
            slots_ns = (
                {"slot": "1", "sender_id": "50002", "display_name": "成员B", "quote_msg_id": "99403", "message_ids": ("99403",), "recalled": True},
                {"slot": "2", "sender_id": "50003", "display_name": "成员C", "quote_msg_id": "99404", "message_ids": ("99404",), "recalled": False},
            )
            ev_ns.set_extra(GROUP_MULTITARGET_EXTRA, {
                "slots": slots_ns,
                "slot_map": {s["slot"]: s for s in slots_ns},
                "speaker_count": 2,
            })

            async def _prep_ns(current, message, _authorize, segment_index, _segment_count, _ev=ev_ns):
                return prepare_core_reply_outbound_message(_ev, current, message, segment_index=segment_index)

            prepare_core_reply_event(
                ev_ns, prep_ns, authorize=AsyncMock(return_value=Outcome.success(True)), prepare_send=_prep_ns,
            )
            prepare_core_reply_segmentation(ev_ns)
            if mode == "non_stream":
                ev_ns.get_extra(CORE_REPLY_CONTEXT_EXTRA)["delivery_guard_active"] = True
                await ev_ns.send(MessageChain(chain=[Plain('<pc_reply slot="1">撤回隐私</pc_reply><pc_reply slot="2">保留给C</pc_reply>')]))
            else:
                async def _buf_gen():
                    yield MessageChain(chain=[Plain('<pc_reply slot="1">撤回隐私</pc_reply><pc_reply slot="2">保留给C</pc_reply>')])
                await send_managed_core_stream(ev_ns, _buf_gen())
            self.assertEqual(len(ev_ns.sent), 1)
            self.assertEqual("".join(c.text for c in ev_ns.sent[0].chain if isinstance(c, Plain)), "保留给C")
            self.assertEqual([str(c.id) for c in ev_ns.sent[0].chain if isinstance(c, Reply)], ["99404"])
            self.assertEqual(
                ev_ns.get_extra(MEMORY_OUTGOING_SEGMENTS_EXTRA),
                [{"target_sender_id": "50003", "target_sender_name": "成员C", "quote_msg_id": "99404", "text": "保留给C"}],
            )
            restore_core_reply_event(ev_ns)

    async def test_p1_refresh_register_active_core_reply_after_multitarget_batch_aborts_when_peer_recalled_last(self):
        scope = _make_scope("88012")
        ev = _make_group_event(umo="onebot_qq:GroupMessage:88012", sender_id="50002", message_id="99501", text="A的问题")
        prepared = _make_prepared(event_id="99501", sender_id="50002", scope=scope, reply_quote_enabled=True)
        stop_called = []
        ev.cancel_agent = lambda: stop_called.append("aborted")

        # Mimic exact main.py lifecycle: prepare_core_reply_event runs BEFORE followup guard attaches batch slots.
        prepare_core_reply_event(ev, prepared, authorize=AsyncMock(return_value=Outcome.success(True)))
        slots = (
            {"slot": "1", "sender_id": "50002", "display_name": "成员A", "quote_msg_id": "99501", "message_ids": ("99501",), "recalled": False},
            {"slot": "2", "sender_id": "50003", "display_name": "成员B", "quote_msg_id": "99502", "message_ids": ("99502",), "recalled": False},
        )
        ev.set_extra(GROUP_MULTITARGET_EXTRA, {
            "slots": slots,
            "slot_map": {s["slot"]: s for s in slots},
            "speaker_count": 2,
        })
        # Refresh registration as main.py does on guard_reason == "multitarget_batch".
        register_active_core_reply(ev, prepared)
        try:
            # 1. Leader A recalls 99501 first -> slot 1 recalled, turn stays active for surviving B.
            recall_a = MessageRecall("inst-test", "onebot_qq", "bot-test", "10000", ScopeKind.GROUP, "88012", "99501", "50002")
            self.assertEqual(abort_active_core_reply(recall_a, "99501"), 1)
            self.assertTrue(slots[0]["recalled"])
            self.assertFalse(slots[1]["recalled"])
            self.assertFalse(ev.get_extra(CORE_REPLY_CONTEXT_EXTRA).get("recall_aborted", False))
            self.assertEqual(stop_called, [])

            # 2. Peer B recalls 99502 next -> indexed by peer mid 99502, 0 survivors -> immediately aborts LLM!
            recall_b = MessageRecall("inst-test", "onebot_qq", "bot-test", "10000", ScopeKind.GROUP, "88012", "99502", "50003")
            self.assertEqual(abort_active_core_reply(recall_b, "99502"), 1)
            self.assertTrue(slots[1]["recalled"])
            self.assertTrue(ev.get_extra(CORE_REPLY_CONTEXT_EXTRA).get("recall_aborted", False))
            self.assertTrue(ev.get_extra("agent_stop_requested"))
            self.assertEqual(stop_called, ["aborted"])
        finally:
            restore_core_reply_event(ev)

    async def test_multitarget_batch_captures_quoted_ids_and_preserves_slot_reply_image_locators(self):
        guard = CoreReplyFollowUpGuard(active_runners_getter=lambda: {}, host_serializes_media=False)
        umo = "onebot_qq:GroupMessage:88015"
        ev_running = _make_group_event(umo=umo, sender_id="51001", message_id="99600", text="先跑一轮")
        ev_slot1 = _make_group_event(umo=umo, sender_id="51002", sender_name="成员甲", message_id="99601", text="普通问题")
        ev_slot2 = _make_group_event(
            umo=umo,
            sender_id="51003",
            sender_name="成员乙",
            message_id="99602",
            text="赞同这条",
            components=[Reply(id="95100", sender_id="51009", chain=[Plain("原文字消息")]), Plain("赞同这条")],
        )
        ev_slot3 = _make_group_event(
            umo=umo,
            sender_id="51004",
            sender_name="成员丙",
            message_id="99603",
            text="这张猫猫太可爱了",
            components=[
                Reply(id="95200", sender_id="51008", chain=[Image(file="https://example.invalid/cat.png")]),
                Plain("这张猫猫太可爱了"),
            ],
        )

        ready = asyncio.Event()
        release = asyncio.Event()

        async def run_first():
            await guard.enter(ev_running, event_ref="ef0", channel="group")
            ready.set()
            await release.wait()

        t0 = asyncio.create_task(run_first())
        await ready.wait()

        t1 = asyncio.create_task(guard.enter(ev_slot1, event_ref="ef1", channel="group"))
        await asyncio.sleep(0.01)
        t2 = asyncio.create_task(guard.enter(ev_slot2, event_ref="ef2", channel="group"))
        await asyncio.sleep(0.01)
        t3 = asyncio.create_task(guard.enter(ev_slot3, event_ref="ef3", channel="group"))
        await asyncio.sleep(0.02)

        release.set()
        await t0

        out1 = await asyncio.wait_for(t1, timeout=1.0)
        out2 = await asyncio.wait_for(t2, timeout=1.0)
        out3 = await asyncio.wait_for(t3, timeout=1.0)
        self.assertEqual(out1["reason"], "multitarget_batch")
        self.assertEqual(out2["reason"], "multitarget_batched")
        self.assertEqual(out3["reason"], "multitarget_batched")

        slots = out1["multitarget_slots"]
        self.assertEqual(slots[1]["quoted_message_ids"], ("95100",))
        self.assertEqual(slots[2]["quoted_message_ids"], ("95200",))

        locators = frozen_image_locators(ev_slot1)
        self.assertEqual(len(locators), 1)
        self.assertIsInstance(locators[0], _QuotedImages)
        self.assertEqual(locators[0].message_id, "95200")

        # Recalling Slot 3 excludes its quoted image locator cleanly.
        slots[2]["recalled"] = True
        self.assertEqual(frozen_image_locators(ev_slot1), ())
        guard.finish_turn(ev_slot1)

    async def test_multitarget_per_slot_voice_and_sticker_gate_isolation(self):
        from astrbot_host.core_reply_reaction_delivery import (
            inject_core_reaction_instruction,
            prepare_deferred_core_reaction_image,
        )
        from astrbot_host.core_reply_voice import prepare_core_reply_voice, voice_turn_note
        from companion_v2.decision.turn_intent_bundle import TurnIntentBundle

        hostile_bundle = TurnIntentBundle(
            source="laya_bundle",
            scope_kind="group",
            turn_posture="hostile",
            media_request="none",
            evaluated_heads=("turn_posture", "media_request"),
        )
        casual_bundle = TurnIntentBundle(
            source="laya_bundle",
            scope_kind="group",
            turn_posture="casual",
            media_request="none",
            evaluated_heads=("turn_posture", "media_request"),
        )
        sticker_bundle = TurnIntentBundle(
            source="laya_bundle",
            scope_kind="group",
            turn_posture="casual",
            media_request="sticker",
            evaluated_heads=("turn_posture", "media_request"),
        )

        configured_voice = VoiceReplyPolicy(
            generation_mode="model_tag",
            trigger_mode="always",
            segment_mode="whole",
            delivery_mode="voice_and_text",
            language="zh",
        )
        ev = _make_group_event(sender_id="52001", sender_name="成员A", message_id="99701", text="有点失望")
        prepared = _make_prepared(
            event_id="99701",
            sender_id="52001",
            reply_quote_enabled=True,
            voice_policy=None,
        )
        ev.supports_voice_quote = True
        # Hostility suppresses this slot. Comforting a distressed speaker can use voice.
        prepared["configured_voice_reply_policy"] = configured_voice
        prepared["voice_reply_policy"] = None
        prepared["laya_turn_bundle"] = hostile_bundle

        slots = (
            {
                "slot": "1",
                "sender_id": "52001",
                "display_name": "成员A",
                "quote_msg_id": "99701",
                "message_ids": ("99701",),
                "text": "有点失望",
                "laya_turn_bundle": hostile_bundle,
                "reaction_reply_enabled": False,
                "recalled": False,
            },
            {
                "slot": "2",
                "sender_id": "52002",
                "display_name": "成员B",
                "quote_msg_id": "99702",
                "message_ids": ("99702",),
                "text": "今晚练什么曲子呀",
                "laya_turn_bundle": casual_bundle,
                "voice_reply_policy": configured_voice,
                "reaction_reply_enabled": True,
                "recalled": False,
            },
            {
                "slot": "3",
                "sender_id": "52003",
                "display_name": "成员C",
                "quote_msg_id": "99703",
                "message_ids": ("99703",),
                "text": "发个可爱表情包看看",
                "laya_turn_bundle": sticker_bundle,
                "voice_reply_policy": configured_voice,
                "reaction_reply_enabled": True,
                "recalled": False,
            },
        )
        ev.set_extra(
            GROUP_MULTITARGET_EXTRA,
            {"slots": slots, "slot_map": {s["slot"]: s for s in slots}, "speaker_count": 3},
        )

        async def _prep_send(current, message, _authorize, segment_index, _segment_count):
            return prepare_core_reply_outbound_message(ev, current, message, segment_index=segment_index)

        prepare_core_reply_event(
            ev,
            prepared,
            authorize=AsyncMock(return_value=Outcome.success(True)),
            prepare_send=_prep_send,
        )
        # 1. Voice gate isolation: Slot 1 stays suppressed while Slot 2 & 3 stay allowed and restore turn voice policy.
        v_note = voice_turn_note(prepared, event=ev)
        prepare_core_reply_voice(ev)
        self.assertIsNotNone(prepared["voice_reply_policy"])
        self.assertFalse(slots[0]["voice_allowed"])
        self.assertTrue(slots[1]["voice_allowed"])
        self.assertTrue(slots[2]["voice_allowed"])
        self.assertIn("slot1", v_note)
        self.assertIn("slot2", v_note)
        self.assertIn("slot3", v_note)

        # 2. Sticker gate isolation: Slot 1 hostile does NOT disable Slot 2/3 reaction stickers.
        fake_img_bytes = b"\x89PNG\r\n\x1a\nfake-sticker"
        search_calls: list[str] = []

        async def _fake_search_native(_ctx, _tid, _slot, intent, **_kw):
            search_calls.append(intent)
            return {"items": [{"review": {"state": "passed", "code": "ok"}}]}

        fake_semantic = NS(
            app=NS(runtime=None, now=lambda: datetime.now(timezone.utc)),
            store=NS(settings=lambda: {"reactions_delivery_mode": "separate_after", "reactions_image_format": "png", "vision_review": False}),
            reaction_capable=lambda _ctx: True,
            reaction_available=lambda _ctx, _tid: False,
            reaction_preferences=NS(allowed=lambda _ctx, _tid: True),
            reactions=NS(
                search_native=_fake_search_native,
                native_images=lambda _ctx, _tid, _slot, _payload: [
                    NS(content=fake_img_bytes, descriptor=NS(content_hash="abc123"))
                ],
                mark_reply_returned=lambda *a, **kw: None,
            ),
        )
        req = NS(system_prompt="base-sys")
        inject_core_reaction_instruction(ev, req, fake_semantic, "turn-mt-gate")
        core = ev.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        self.assertTrue(core["_reaction_reply"]["enabled"])
        self.assertFalse(slots[0]["reaction_allowed"])
        self.assertTrue(slots[1]["reaction_allowed"])
        self.assertTrue(slots[2]["reaction_allowed"])
        self.assertIn("slot1", core["_turn_notes"]["reactions"])
        self.assertIn("slot3", core["_turn_notes"]["reactions"])

        # 3. Streaming delivery: real voice delivery gate blocks Slot 1 only, synthesizes Slot 2 & 3 with per-slot quotes,
        #    and delivers Slot 3's sticker quoting Slot 3's message ID (ignoring any reaction tag in Slot 1).
        prepare_core_reply_segmentation(ev)
        rendered_texts: list[str] = []

        async def _fake_renderer(_ctx, text, **_opts):
            rendered_texts.append(text)
            return {"type": "record", "data": {"file": "base64://YQ=="}}

        core["_voice_async_runtime"] = {"renderer": _fake_renderer, "delivery": None}

        stream_payload = (
            '<pc_reply slot="1"><pc_tts>我明白你的心情</pc_tts>'
            '<pc_reaction_expression>{"intent":"不该发给冲突槽位"}</pc_reaction_expression></pc_reply>'
            '<pc_reply slot="2"><pc_tts>今晚练肖邦夜曲</pc_tts></pc_reply>'
            '<pc_reply slot="3"><pc_tts>好呀给你发一张</pc_tts>'
            '<pc_reaction_expression>{"intent":"开心俏皮比心"}</pc_reaction_expression></pc_reply>'
        )

        async def _gen():
            yield MessageChain(chain=[Plain(stream_payload)])

        await send_managed_core_stream(ev, _gen())

        voice_msgs = [m for m in ev.sent if any(isinstance(c, Record) for c in m.chain)]
        img_msgs = [m for m in ev.sent if any(isinstance(c, Image) for c in m.chain)]
        self.assertEqual(rendered_texts, ["今晚练肖邦夜曲", "好呀给你发一张"])
        self.assertEqual(len(voice_msgs), 2)
        self.assertEqual([str(c.id) for c in voice_msgs[0].chain if isinstance(c, Reply)], ["99702"])
        self.assertEqual([str(c.id) for c in voice_msgs[1].chain if isinstance(c, Reply)], ["99703"])
        self.assertEqual(search_calls, ["开心俏皮比心"])
        self.assertEqual(len(img_msgs), 1)
        self.assertEqual([str(c.id) for c in img_msgs[0].chain if isinstance(c, Reply)], ["99703"])
        restore_core_reply_event(ev)


if __name__ == "__main__":
    unittest.main()
