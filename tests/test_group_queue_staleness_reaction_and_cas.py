"""Regression tests for group queue coalescing, staleness TTL,
reaction delivery budget, async CAS GC, recall stub hint, and steering prefix hygiene.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from tests import astrbot_data_root  # noqa: F401 - Isolate AstrBot SDK paths before host imports.

from astrbot.core.message.components import At, File, Image, Plain, Reply

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_followup_guard import (
    DELAYED_TURN_AGE_EXTRA,
    CoreReplyFollowUpGuard,
    event_media_kinds,
    mark_active_turn_heavy,
)
from astrbot_host.core_reply_outbound import (
    GROUP_INBOUND_SEQ_EXTRA,
    GROUP_SCROLL_KEY_EXTRA,
    group_scroll_distance_tracker,
)
from astrbot_host.core_reply_reaction_delivery import (
    DEFAULT_DEFERRED_REACTION_STALENESS_SECONDS,
    clear_reaction_group_turn_epochs,
    inject_core_reaction_instruction,
    prepare_core_reaction_message,
    prepare_deferred_core_reaction_image,
)
from astrbot_host.core_reply_steering import (
    SteeringSupplement,
    apply_steered_merged_text_to_event,
    merge_steering_input,
)
from companion_v2.conversation.tool_result_condenser import (
    PersistentToolResultCAS,
    ToolCondenserConfig,
    ToolResultCondenser,
    ToolResultHandleStore,
    deterministic_condense_payload,
)


def _group_event(
    *,
    umo: str = "onebot_qq:GroupMessage:10001",
    sender_id: str = "20001",
    sender_name: str = "成员A",
    message_id: str = "m-1",
    text: str = "你好",
    components: list | None = None,
    mentioned: bool | None = None,
    bot_id: str = "900001",
    extras: dict | None = None,
):
    extra_store = dict(extras or {})
    if mentioned is not None:
        core = dict(extra_store.get(CORE_REPLY_CONTEXT_EXTRA) or {})
        prepared = dict(core.get("prepared") or {})
        prepared["channel"] = "group"
        prepared["text"] = text
        prepared["group_admission"] = {
            "admitted": True,
            "mentioned": bool(mentioned),
            "reason": "explicit_mention" if mentioned else "active_follow_up",
        }
        core["prepared"] = prepared
        extra_store[CORE_REPLY_CONTEXT_EXTRA] = core
    comps = list(components) if components is not None else [Plain(text)]
    if mentioned is True and not any(isinstance(c, At) for c in comps):
        comps.insert(0, At(qq=bot_id))
    ev = NS(
        unified_msg_origin=umo,
        session_id=umo,
        message_str=text,
        call_llm=False,
        is_wake=bool(mentioned),
        is_at_or_wake_command=bool(mentioned),
        _stopped=False,
        platform_meta=NS(id="onebot_qq", name="aiocqhttp"),
        message_obj=NS(
            type=NS(value="GroupMessage"),
            self_id=bot_id,
            message_id=message_id,
            message_str=text,
            message=comps,
            sender=NS(user_id=sender_id, nickname=sender_name, card=sender_name),
            raw_message={"message_id": message_id, "user_id": sender_id},
        ),
    )
    ev.get_sender_id = lambda: sender_id
    ev.get_sender_name = lambda: sender_name
    ev.get_self_id = lambda: bot_id
    ev.get_messages = lambda: ev.message_obj.message
    ev.get_message_str = lambda: ev.message_str
    ev.get_extra = lambda key=None, default=None: extra_store if key is None else extra_store.get(key, default)
    ev.set_extra = lambda key, value: extra_store.__setitem__(key, value)
    ev.should_call_llm = lambda value: setattr(ev, "call_llm", bool(value))
    ev.is_stopped = lambda: ev._stopped
    ev.stop_event = lambda: setattr(ev, "_stopped", True)
    return ev


class _LiveHostRunner:
    def __init__(self, event, *, supports_concurrent_light_lane: bool = False):
        self.run_context = NS(context=NS(event=event), messages=[])
        self._done = False
        self._stop = False
        self.supports_concurrent_light_lane = supports_concurrent_light_lane

    def done(self):
        return self._done

    def _is_stop_requested(self):
        return self._stop

    def finish(self):
        self._done = True


class NestedReplyAndSteeringHygieneTests(unittest.TestCase):
    def test_nested_second_hop_reply_and_resolved_reply_text_do_not_emit_reply_unresolved(self):
        # 1. Nested 2nd-hop Reply (aiocqhttp get_reply=False) inside a text reply -> NOT reply_unresolved.
        nested_text_reply = _group_event(
            text="刚才那段推荐再说说",
            components=[
                Reply(
                    id="outer-1",
                    chain=[
                        Reply(id="inner-2", chain=[]),
                        Plain("前面那条纯文本引用内容"),
                    ],
                ),
                At(qq="900001"),
                Plain("刚才那段推荐再说说"),
            ],
        )
        self.assertEqual(event_media_kinds(nested_text_reply), ())

        # 2. Nested 2nd-hop Reply with real media STILL emits reply_file.
        nested_media_reply = _group_event(
            text="看看这个文件",
            components=[
                Reply(
                    id="outer-2",
                    chain=[Reply(id="inner-file", chain=[File(name="score.pdf")])],
                ),
                Plain("看看这个文件"),
            ],
        )
        self.assertEqual(event_media_kinds(nested_media_reply), ("reply_file",))

        # 3. Top-level Reply with empty chain but resolved message_str / text -> NOT reply_unresolved.
        resolved_msg_str = _group_event(
            text="同意",
            components=[
                NS(type="Reply", id="r-101", chain=[], message_str="前一条纯文本"),
                Plain("同意"),
            ],
        )
        self.assertEqual(event_media_kinds(resolved_msg_str), ())

        resolved_text_attr = _group_event(
            text="好",
            components=[
                NS(type="Reply", id="r-102", chain=None, text="纯文本引用"),
                Plain("好"),
            ],
        )
        self.assertEqual(event_media_kinds(resolved_text_attr), ())

        # 4. Top-level truly unresolved Reply (empty chain + empty text) STILL returns reply_unresolved.
        truly_unresolved = _group_event(
            text="看看这条",
            components=[NS(type="Reply", id="r-103", chain=[]), Plain("看看这条")],
        )
        self.assertEqual(event_media_kinds(truly_unresolved), ("reply_unresolved",))

    def test_steering_merge_strips_duplicate_self_mention_prefix(self):
        merged = merge_steering_input(
            "<提及自己> 第一条消息内容",
            [
                SteeringSupplement(
                    event_id="m-2",
                    text="<提及自己> 补充的第二条消息",
                    received_at=1.0,
                ),
            ],
        )
        self.assertEqual(
            merged,
            "第一条消息内容\n补充的第二条消息",
        )
        self.assertNotIn("<提及自己>", merged)

        # Bare self-mention without body stays non-empty.
        self.assertEqual(merge_steering_input("<提及自己>", []), "<提及自己>")

        # Applying steered text onto an event with native At strips duplicate <提及自己> prefixes.
        ev = _group_event(
            text="原文本",
            components=[At(qq="900001"), Plain("原文本")],
        )
        self.assertTrue(
            apply_steered_merged_text_to_event(
                ev,
                "<提及自己> 第一句\n<提及自己> 第二句",
            )
        )
        self.assertEqual(ev.message_str, "第一句\n第二句")
        self.assertEqual(ev.message_obj.message_str, "第一句\n第二句")
        self.assertEqual(str(ev.message_obj.message[0].qq), "900001")
        self.assertEqual(ev.message_obj.message[1].text, "第一句\n第二句")


class GroupQueueCoalesceAndStalenessTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        group_scroll_distance_tracker().clear()

    def tearDown(self):
        group_scroll_distance_tracker().clear()

    async def test_non_blocking_media_bypass_drains_text_batch_and_never_starves_media(self):
        guard = CoreReplyFollowUpGuard(active_runners_getter=lambda: {}, host_serializes_media=False)
        umo = "onebot_qq:GroupMessage:test-bypass-1"
        ev_a = _group_event(umo=umo, sender_id="uA", message_id="m-a", text="先跑一轮", mentioned=True)
        ev_c_img = _group_event(
            umo=umo, sender_id="uC", sender_name="成员C", message_id="m-c-img", text="",
            components=[Image(file="gif1.gif")], mentioned=False,
        )
        ev_c_txt = _group_event(
            umo=umo, sender_id="uC", sender_name="成员C", message_id="m-c-txt", text="紧跟在图片后的文本",
            mentioned=True,
        )
        ev_b = _group_event(
            umo=umo, sender_id="uB", sender_name="成员B", message_id="m-b", text="测试问题一",
            mentioned=True,
        )
        ev_d = _group_event(
            umo=umo, sender_id="uD", sender_name="成员D", message_id="m-d", text="测试问题二",
            mentioned=True,
        )

        a_ready = asyncio.Event()
        a_release = asyncio.Event()

        async def run_a():
            out = await guard.enter(ev_a, event_ref="ea", channel="group")
            self.assertEqual(out["reason"], "immediate")
            a_ready.set()
            await a_release.wait()

        ta = asyncio.create_task(run_a())
        await a_ready.wait()

        # Queue order mirrors live incident: [C_img, C_txt, B_txt, D_txt].
        c_img_entered = asyncio.Event()
        c_img_release = asyncio.Event()
        c_img_out: dict = {}

        async def run_c_img():
            c_img_out.update(await guard.enter(ev_c_img, event_ref="ec-img", channel="group"))
            c_img_entered.set()
            await c_img_release.wait()

        tc_img = asyncio.create_task(run_c_img())
        await asyncio.sleep(0.01)
        tc_txt = asyncio.create_task(guard.enter(ev_c_txt, event_ref="ec-txt", channel="group"))
        await asyncio.sleep(0.01)

        b_entered = asyncio.Event()
        b_release = asyncio.Event()
        b_out: dict = {}

        async def run_b():
            b_out.update(await guard.enter(ev_b, event_ref="eb", channel="group"))
            b_entered.set()
            await b_release.wait()

        tb = asyncio.create_task(run_b())
        await asyncio.sleep(0.01)
        td = asyncio.create_task(guard.enter(ev_d, event_ref="ed", channel="group"))
        await asyncio.sleep(0.02)

        # Finish A -> B+D bypass C_img as ONE multi-target batch while C_txt stays behind C_img!
        a_release.set()
        await ta

        await asyncio.wait_for(b_entered.wait(), timeout=1.0)
        out_d = await asyncio.wait_for(td, timeout=1.0)
        self.assertEqual(b_out["reason"], "multitarget_batch")
        self.assertEqual(out_d["reason"], "multitarget_batched")
        self.assertEqual([s["sender_id"] for s in b_out["multitarget_slots"]], ["uB", "uD"])
        self.assertFalse(c_img_entered.is_set(), "C_img yielded once to let B+D text batch drain")
        self.assertFalse(tc_txt.done(), "C_txt must stay ordered behind C_img")

        # Even if E and F arrive while B+D is running, C_img (bypassed_once=True) runs NEXT without starvation!
        ev_e = _group_event(umo=umo, sender_id="uE", message_id="m-e", text="我也问一句", mentioned=True)
        ev_f = _group_event(umo=umo, sender_id="uF", message_id="m-f", text="再问一句", mentioned=True)
        te = asyncio.create_task(guard.enter(ev_e, event_ref="ee", channel="group"))
        await asyncio.sleep(0.01)
        tf = asyncio.create_task(guard.enter(ev_f, event_ref="ef", channel="group"))
        await asyncio.sleep(0.01)

        b_release.set()
        await tb

        await asyncio.wait_for(c_img_entered.wait(), timeout=1.0)
        self.assertEqual(c_img_out["reason"], "prior_turn_finished")
        self.assertFalse(tc_txt.done())
        self.assertFalse(te.done())

        # Once C_img starts, C_txt releases behind C_img.
        guard.mark_agent_begin(ev_c_img)
        out_c_txt = await asyncio.wait_for(tc_txt, timeout=1.0)
        self.assertEqual(out_c_txt["reason"], "prior_media_started")
        guard.finish_turn(ev_c_txt)

        c_img_release.set()
        await tc_img

        out_e, out_f = await asyncio.wait_for(asyncio.gather(te, tf), timeout=1.0)
        self.assertEqual(out_e["reason"], "multitarget_batch")
        self.assertEqual(out_f["reason"], "multitarget_batched")
        guard.finish_turn(ev_e)
        self.assertEqual(guard._keys, {})
        self.assertEqual(guard._group_waiters, {})

    async def test_live_host_runner_prevents_45s_leak_and_exclusive_lock_blocks_premature_heavy_bypass(self):
        now = [1000.0]
        umo = "onebot_qq:GroupMessage:test-live-300"
        ev_a = _group_event(umo=umo, sender_id="uA", message_id="m-a", text="生图任务", mentioned=True)
        ev_b = _group_event(umo=umo, sender_id="uB", sender_name="成员B", message_id="m-b", text="第一条文本", mentioned=True)
        ev_c = _group_event(umo=umo, sender_id="uC", sender_name="成员C", message_id="m-c", text="另一位成员消息", mentioned=True)

        runner_a = _LiveHostRunner(ev_a, supports_concurrent_light_lane=False)
        exec_lock = asyncio.Lock()
        await exec_lock.acquire()
        session = NS(_runner=runner_a, _execution_lock=exec_lock, supports_concurrent_light_lane=False)
        turn = NS(session=session, input=NS(event=ev_a))
        runtime = NS(active_turn=lambda key: turn if key == umo else None)
        host_ctx = NS(agent=NS(_runtimes={"astrbot": runtime}))

        guard = CoreReplyFollowUpGuard(
            wait_timeout_seconds=180.0,
            light_group_wait_timeout_seconds=45.0,
            light_group_live_hard_timeout_seconds=300.0,
            host_poll_interval_seconds=0.01,
            clock=lambda: now[0],
            active_runners_getter=lambda: {umo: runner_a},
            host_serializes_media=False,
            host_context=host_ctx,
        )

        a_ready = asyncio.Event()
        a_release = asyncio.Event()

        async def run_a():
            await guard.enter(ev_a, event_ref="ea", channel="group")
            a_ready.set()
            await a_release.wait()

        ta = asyncio.create_task(run_a())
        await a_ready.wait()

        tb = asyncio.create_task(guard.enter(ev_b, event_ref="eb", channel="group"))
        await asyncio.sleep(0.01)
        tc = asyncio.create_task(guard.enter(ev_c, event_ref="ec", channel="group"))
        await asyncio.sleep(0.02)

        # 1. mark_heavy_turn while AstrBot's _execution_lock IS held must NOT leak B/C out of _group_waiters!
        self.assertTrue(mark_active_turn_heavy(ev_a, reason="image.generate"))
        await asyncio.sleep(0.03)
        self.assertFalse(tb.done(), "Must NOT dump B into blind FIFO _execution_lock while lock is held")
        self.assertFalse(tc.done(), "Must NOT dump C into blind FIFO _execution_lock while lock is held")

        # 2. Advance clock past old 45s light_cap (to +120s): runner_a is live -> STILL stays in _group_waiters!
        now[0] += 120.0
        guard._notify_group(umo)
        await asyncio.sleep(0.04)
        self.assertFalse(tb.done(), "Live host runner must extend past 45s light_cap up to 300s")
        self.assertFalse(tc.done())

        # 3. Same-speaker follow-up from uB folds cleanly because uB is STILL in _group_waiters!
        ev_b2 = _group_event(umo=umo, sender_id="uB", sender_name="成员B", message_id="m-b2", text="今天天气真好", mentioned=True)
        out_b2 = await guard.enter(ev_b2, event_ref="eb2", channel="group")
        self.assertEqual(out_b2["reason"], "folded_into_queued_waiter")

        # 4. Finish A + unlock session -> B (with folded B2) + C drain together as ONE multi-target batch!
        runner_a.finish()
        exec_lock.release()
        a_release.set()
        await ta

        out_b, out_c = await asyncio.wait_for(asyncio.gather(tb, tc), timeout=1.0)
        self.assertEqual(out_b["reason"], "multitarget_batch")
        self.assertEqual(out_c["reason"], "multitarget_batched")
        self.assertEqual([s["sender_id"] for s in out_b["multitarget_slots"]], ["uB", "uC"])
        self.assertIn("第一条文本", out_b["multitarget_slots"][0]["text"])
        self.assertIn("今天天气真好", out_b["multitarget_slots"][0]["text"])
        guard.finish_turn(ev_b)
        self.assertEqual(guard._keys, {})

    async def test_passive_bare_image_expires_by_staleness_ttl_while_delayed_mention_gets_age_tag(self):
        now = [2000.0]
        umo = "onebot_qq:GroupMessage:test-stale"
        tracker = group_scroll_distance_tracker()

        guard = CoreReplyFollowUpGuard(
            wait_timeout_seconds=180.0,
            light_group_wait_timeout_seconds=45.0,
            light_group_live_hard_timeout_seconds=300.0,
            passive_staleness_ttl_seconds=90.0,
            passive_staleness_min_newer_messages=3,
            delayed_mention_age_notice_seconds=180.0,
            host_poll_interval_seconds=0.01,
            clock=lambda: now[0],
            active_runners_getter=lambda: {},
            host_serializes_media=False,
        )

        ev_a = _group_event(umo=umo, sender_id="uA", message_id="s-a", text="当前长轮次", mentioned=True)
        seq_gif = tracker.observe_message(umo, sender_id="uGif")
        ev_gif = _group_event(
            umo=umo, sender_id="uGif", message_id="s-gif", text="",
            components=[Image(file="bare.gif")], mentioned=False,
            extras={GROUP_SCROLL_KEY_EXTRA: umo, GROUP_INBOUND_SEQ_EXTRA: seq_gif},
        )
        seq_at = tracker.observe_message(umo, sender_id="uAt")
        ev_at = _group_event(
            umo=umo, sender_id="uAt", sender_name="成员B", message_id="s-at", text="帮我看一下",
            mentioned=True,
            extras={GROUP_SCROLL_KEY_EXTRA: umo, GROUP_INBOUND_SEQ_EXTRA: seq_at},
        )
        # 3 newer messages arrive in the group after ev_gif.
        tracker.observe_message(umo, sender_id="uX1")
        tracker.observe_message(umo, sender_id="uX2")

        runner_a = _LiveHostRunner(ev_a)
        guard._active_runners_getter = lambda: {umo: runner_a}

        a_ready = asyncio.Event()
        a_release = asyncio.Event()

        async def run_a():
            await guard.enter(ev_a, event_ref="sa", channel="group")
            a_ready.set()
            await a_release.wait()

        ta = asyncio.create_task(run_a())
        await a_ready.wait()

        t_gif = asyncio.create_task(guard.enter(ev_gif, event_ref="s-gif", channel="group"))
        await asyncio.sleep(0.01)
        t_at = asyncio.create_task(guard.enter(ev_at, event_ref="s-at", channel="group"))
        await asyncio.sleep(0.02)

        # Duplicate retry from uAt while queued -> deduplicated fold!
        ev_at_dup = _group_event(
            umo=umo, sender_id="uAt", sender_name="成员B", message_id="s-at-2", text="帮我看一下",
            mentioned=True,
        )
        dup_out = await guard.enter(ev_at_dup, event_ref="s-at-2", channel="group")
        self.assertEqual(dup_out["reason"], "folded_into_queued_waiter")

        # Advance clock to +240s (>90s passive TTL AND >180s delayed-@ threshold).
        now[0] += 240.0
        guard._notify_group(umo)

        # Non-@ bare GIF must expire cleanly as stale_followup_expired and suppress reply!
        out_gif = await asyncio.wait_for(t_gif, timeout=1.0)
        self.assertEqual(out_gif["reason"], "stale_followup_expired")
        self.assertTrue(ev_gif.call_llm, "Expired passive waiter must suppress default reply")
        self.assertFalse(t_at.done(), "Explicit @ mention must NEVER expire as passive stale")

        # Release A -> delayed @ turn proceeds with deduplicated text and compact [延迟 4 分钟] tag!
        runner_a.finish()
        a_release.set()
        await ta

        out_at = await asyncio.wait_for(t_at, timeout=1.0)
        self.assertEqual(out_at["reason"], "prior_turn_finished")
        self.assertEqual(out_at.get("delay_notice"), "[延迟 4 分钟]")
        self.assertEqual(ev_at.message_str, "[延迟 4 分钟] 帮我看一下")
        self.assertEqual(ev_at.get_extra(DELAYED_TURN_AGE_EXTRA)["delay_minutes"], 4)
        guard.finish_turn(ev_at)
        self.assertEqual(guard._keys, {})

    async def test_delayed_explicit_mention_media_turn_also_receives_age_tag(self):
        now = [3000.0]
        umo = "onebot_qq:GroupMessage:test-stale-media-at"
        guard = CoreReplyFollowUpGuard(
            wait_timeout_seconds=180.0,
            light_group_wait_timeout_seconds=45.0,
            light_group_live_hard_timeout_seconds=300.0,
            passive_staleness_ttl_seconds=90.0,
            passive_staleness_min_newer_messages=3,
            delayed_mention_age_notice_seconds=180.0,
            host_poll_interval_seconds=0.01,
            clock=lambda: now[0],
            active_runners_getter=lambda: {},
            host_serializes_media=False,
        )
        ev_a = _group_event(umo=umo, sender_id="uA", message_id="ma-1", text="长轮次", mentioned=True)
        ev_img_at = _group_event(
            umo=umo, sender_id="uB", message_id="ma-2", text="帮我看看这张图",
            components=[Image(file="photo.png"), Plain("帮我看看这张图")], mentioned=True,
        )
        runner_a = _LiveHostRunner(ev_a)
        guard._active_runners_getter = lambda: {umo: runner_a}

        a_ready = asyncio.Event()
        a_release = asyncio.Event()

        async def run_a():
            await guard.enter(ev_a, event_ref="ma1", channel="group")
            a_ready.set()
            await a_release.wait()

        ta = asyncio.create_task(run_a())
        await a_ready.wait()

        t_img = asyncio.create_task(guard.enter(ev_img_at, event_ref="ma2", channel="group"))
        await asyncio.sleep(0.02)

        now[0] += 210.0
        guard._notify_group(umo)
        await asyncio.sleep(0.02)
        self.assertFalse(t_img.done(), "Live runner must extend media wait past 180s")

        runner_a.finish()
        a_release.set()
        await ta

        out_img = await asyncio.wait_for(t_img, timeout=1.0)
        self.assertEqual(out_img["reason"], "prior_turn_finished")
        self.assertEqual(out_img.get("delay_notice"), "[延迟 4 分钟]")
        self.assertEqual(ev_img_at.message_str, "[延迟 4 分钟] 帮我看看这张图")
        guard.finish_turn(ev_img_at)
        self.assertEqual(guard._keys, {})


class ReactionStalenessBudgetTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        clear_reaction_group_turn_epochs()

    def tearDown(self):
        clear_reaction_group_turn_epochs()

    async def test_delayed_reaction_cancelled_when_elapsed_exceeds_budget_or_newer_group_turn_starts(self):
        umo = "onebot_qq:GroupMessage:test-react-budget"
        fake_semantic = NS(
            store=NS(settings=lambda: {"reactions_delivery_mode": "separate_after", "timeout_seconds": 5.0}),
        )

        # Case 1: Elapsed > 18s after main text sent -> cancelled immediately without sending!
        self.assertEqual(DEFAULT_DEFERRED_REACTION_STALENESS_SECONDS, 18.0)
        now = [500.0]
        ev1 = _group_event(umo=umo, sender_id="u1", message_id="r-1", text="测试发言一")
        ev1.set_extra(
            CORE_REPLY_CONTEXT_EXTRA,
            {
                "prepared": {"event_ref": "ref-r1", "channel": "group", "turn_id": "turn-1"},
                "_reaction_reply": {
                    "enabled": True,
                    "intent": "轻笑回应",
                    "deferred_after_text": True,
                    "attempted": False,
                    "semantic": fake_semantic,
                    "context": NS(),
                    "turn_id": "turn-1",
                    "text_sent_monotonic": now[0],
                    "_group_epoch_at_defer": 1,
                },
            },
        )
        now[0] += DEFAULT_DEFERRED_REACTION_STALENESS_SECONDS + 1.0
        result_expired = await prepare_deferred_core_reaction_image(
            ev1,
            authorize=AsyncMock(),
            clock=lambda: now[0],
        )
        self.assertIsNone(result_expired)
        reaction1 = ev1.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_reaction_reply"]
        self.assertEqual(reaction1["reason"], "reaction_stale_expired")
        self.assertTrue(reaction1["attempted"])

        # Case 2: Slow retrieval exceeds remaining staleness budget -> cancelled at budget!
        ev2 = _group_event(umo=umo, sender_id="u1", message_id="r-2", text="第二句")
        ev2.set_extra(
            CORE_REPLY_CONTEXT_EXTRA,
            {
                "prepared": {"event_ref": "ref-r2", "channel": "group", "turn_id": "turn-2"},
                "_reaction_reply": {
                    "enabled": True,
                    "intent": "无奈摇头",
                    "deferred_after_text": True,
                    "attempted": False,
                    "semantic": fake_semantic,
                    "context": NS(),
                    "turn_id": "turn-2",
                    "text_sent_monotonic": time.monotonic(),
                },
            },
        )

        async def _slow_retrieve(*_args, **_kwargs):
            await asyncio.sleep(2.0)
            return Image.fromBase64("AAAA")

        with patch("astrbot_host.core_reply_reaction_delivery._retrieve_core_reaction_image", side_effect=_slow_retrieve):
            t0 = time.monotonic()
            result_timeout = await prepare_deferred_core_reaction_image(
                ev2,
                authorize=AsyncMock(),
                max_staleness_seconds=0.05,
            )
            elapsed = time.monotonic() - t0
        self.assertIsNone(result_timeout)
        self.assertLess(elapsed, 0.5)
        self.assertEqual(ev2.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_reaction_reply"]["reason"], "reaction_stale_expired")

        # Case 3: A newer group turn starts on the same group before sticker delivers -> superseded & cancelled!
        ev3 = _group_event(umo=umo, sender_id="u1", message_id="r-3", text="旧轮次")
        ev3.set_extra(
            CORE_REPLY_CONTEXT_EXTRA,
            {
                "prepared": {"event_ref": "ref-r3", "channel": "group", "turn_id": "turn-3"},
                "_reaction_reply": {
                    "enabled": True,
                    "intent": "笑一下",
                    "attempted": False,
                    "semantic": fake_semantic,
                    "context": NS(),
                    "turn_id": "turn-3",
                },
            },
        )
        await prepare_core_reaction_message(ev3, NS(chain=[Plain("旧回复")]), authorize=AsyncMock())

        # Newer group turn starts and runs inject_core_reaction_instruction on the same umo.
        ev4 = _group_event(umo=umo, sender_id="u2", message_id="r-4", text="新轮次")
        ev4.set_extra(
            CORE_REPLY_CONTEXT_EXTRA,
            {"prepared": {"event_ref": "ref-r4", "channel": "group", "turn_id": "turn-4", "context": NS(), "text": "新轮次"}},
        )
        fake_sem_new = NS(
            reaction_capable=lambda _ctx: False,
            reaction_available=lambda _ctx, _tid: False,
            app=None,
        )
        inject_core_reaction_instruction(ev4, NS(system_prompt="sys"), fake_sem_new, "turn-4")

        result_superseded = await prepare_deferred_core_reaction_image(ev3, authorize=AsyncMock())
        self.assertIsNone(result_superseded)
        self.assertEqual(
            ev3.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_reaction_reply"]["reason"],
            "reaction_superseded_by_newer_turn",
        )


class AsyncCasGcAndRecallCondenserStubTests(unittest.IsolatedAsyncioTestCase):
    def test_cas_write_after_metadata_scan_survives_until_scope_reset(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cas = PersistentToolResultCAS(tmpdir, async_gc=False, wall_clock=lambda: 100.0)
            store = ToolResultHandleStore(persistent_store=cas)
            original_sweep = cas._sweep_orphan_blobs
            entries = []

            def write_then_sweep(referenced):
                entries.append(store.put("late result", tool_name="lookup", scope="g:1"))
                return original_sweep(referenced)

            cas._sweep_orphan_blobs = write_then_sweep
            cas.gc(force=True)
            cas._sweep_orphan_blobs = original_sweep
            entry = entries[0]
            self.assertIsNotNone(cas.get(entry.handle_id, scope="g:1"))
            self.assertEqual(cas.clear_scope("g:1"), 1)
            self.assertFalse((cas.blobs_dir / f"{entry.sha256}.txt").exists())

    async def test_async_cas_gc_never_blocks_event_loop_and_reclaims_off_loop(self):
        now_wall = [1_700_000_000.0]
        gc_started = asyncio.Event()
        loop = asyncio.get_running_loop()

        with tempfile.TemporaryDirectory() as tmpdir:
            cas = PersistentToolResultCAS(
                Path(tmpdir) / "tool_result_cas",
                max_age_seconds=60.0,
                max_total_bytes=2048,
                gc_interval_seconds=0.0,
                wall_clock=lambda: now_wall[0],
            )
            orig_gc_locked = cas._gc_locked

            def _slow_gc_locked(*, force: bool = False):
                loop.call_soon_threadsafe(gc_started.set)
                time.sleep(0.18)
                return orig_gc_locked(force=force)

            cas._gc_locked = _slow_gc_locked  # type: ignore[method-assign]
            store = ToolResultHandleStore(persistent_store=cas, clock=lambda: now_wall[0])

            t0 = time.monotonic()
            e1 = store.put("A" * 800, tool_name="t1", scope="g:1")
            now_wall[0] += 1.0
            e2 = store.put("B" * 800, tool_name="t2", scope="g:1")
            now_wall[0] += 1.0
            e3 = store.put("C" * 800, tool_name="t3", scope="g:1")
            put_elapsed = time.monotonic() - t0

            # Event-loop put() must return immediately without waiting for the 180ms disk GC!
            self.assertLess(put_elapsed, 0.12)
            await asyncio.wait_for(gc_started.wait(), timeout=1.0)

            # While background GC is sleeping inside _gc_lock, foreground put()/get() must NOT block!
            t_fg = time.monotonic()
            self.assertIsNotNone(cas.get(e3.handle_id, scope="g:1"))
            e4 = store.put("D" * 800, tool_name="t4", scope="g:1")
            self.assertLess(time.monotonic() - t_fg, 0.08)

            await cas.await_pending_gc()
            # Trigger one more clean GC to enforce cap after e4; e4's freshly written blob stays intact.
            cas.gc(force=True)
            self.assertIsNone(cas.get(e1.handle_id, scope="g:1"))
            self.assertIsNotNone(cas.get(e4.handle_id, scope="g:1"))
            self.assertIsNotNone(e2)

    async def test_memory_companion_recall_condensed_stub_includes_fresh_recall_hint(self):
        payload = '{"memories": [' + ", ".join(f'{{"id": "mem_{i}", "content": "历史条目示例 {i}"}}' for i in range(60)) + "]}"
        condensed = deterministic_condense_payload(
            payload,
            handle_id="tr_sample000001",
            tool_name="memory_companion_recall",
            max_chars=600,
            lookup_tool_name="companion_v2_read_tool_result",
        )
        self.assertLessEqual(len(condensed), 600)
        self.assertIn("tr_sample000001", condensed)
        self.assertIn("memory_companion_recall", condensed)
        self.assertIn("新话题", condensed)
        self.assertIn("companion_v2_read_tool_result", condensed)

        # Async summarizer path also includes the recall slice reminder.
        condenser = ToolResultCondenser(ToolCondenserConfig(enabled=True, threshold_chars=200, max_condensed_chars=600))
        res = await condenser.condense(
            payload,
            tool_name="memory_companion_recall",
            lookup_tool_name="companion_v2_read_tool_result",
            summarizer=AsyncMock(return_value="上次召回摘要：历史条目示例汇总"),
        )
        self.assertTrue(res.condensed)
        self.assertIn("memory_companion_recall", res.text)
        self.assertIn("新话题", res.text)

        # Non-recall tool keeps standard generic footer (no spurious memory_companion_recall mention).
        web_stub = deterministic_condense_payload(
            "X" * 3000,
            handle_id="tr_1234567890ab",
            tool_name="web_fetch",
            max_chars=600,
            lookup_tool_name="companion_v2_read_tool_result",
        )
        self.assertNotIn("memory_companion_recall", web_stub)
        self.assertIn("companion_v2_read_tool_result", web_stub)


if __name__ == "__main__":
    unittest.main()
