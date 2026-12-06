"""Regression tests for private/group debounce ordering, token dedup, shutdown drain, and deferred voice claims."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

from astrbot.core.message.message_event_result import MessageChain

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA, prepare_core_reply_event
from astrbot_host.core_reply_voice import (
    _synthesize_chunks,
    synthesize_deferred_whole_voice,
)
from astrbot_host.group_debounce import (
    GroupDebounce,
    GroupHighIntensityQueueConfig,
    OBSERVED_RESERVE_TTL_SECONDS,
    group_plain_text,
)
from astrbot_host.private_debounce import PrivateDebounce
from companion_v2.conversation.media.models import MAX_INPUT_IMAGES
from companion_v2.conversation.private_debounce import Policy
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.foundation.outcome import Outcome
from tests.test_astrbot_core_reply import FakeEvent


async def _allow(_prepared):
    return Outcome.success(True)


def _group_event(text: str, message_id: str = "", *, sender: str = "200", nickname: str = ""):
    extras: dict = {}
    part = NS(type="Plain", text=text)
    sender_obj = NS(user_id=sender, nickname=nickname or f"用户{sender}", card="")
    message = NS(
        type=NS(value="GroupMessage"),
        message=[part],
        message_id=message_id,
        sender=sender_obj,
        message_str=text,
    )
    return NS(
        message_obj=message,
        message_str=text,
        created_at=1_700_000_000,
        get_extra=lambda k, d=None: extras.get(k, d),
        set_extra=lambda k, v: extras.__setitem__(k, v),
        _extras=extras,
    )


class PrivateDebounceOrderingTicketAndCloseTests(unittest.IsolatedAsyncioTestCase):
    async def test_reply_cap_rejection_flushes_existing_active_batch_immediately(self):
        policy = Policy(min_seconds=3.0, max_seconds=5.0, total_seconds=10.0, semantic_mode="off")
        manager = PrivateDebounce(policy, log_enabled=False)
        self.addAsyncCleanup(manager.close)

        e1 = NS(created_at=100)
        e2 = NS(created_at=101)
        e3 = NS(created_at=102)
        reply1 = NS(type="Reply", id="q-1")
        reply2 = NS(type="Reply", id="q-2")

        r1 = manager.reserve("u-1", e1, "你看这个", attachments=(reply1,))
        self.assertIsNotNone(r1)
        wait1 = asyncio.create_task(manager.wait_for_quiet(r1, e1))
        await asyncio.sleep(0)
        self.assertFalse(wait1.done())

        # Second Reply exceeds cap (1): must flush r1 immediately instead of letting e2 jump ahead.
        r2 = manager.reserve("u-1", e2, "还有这个", attachments=(reply2,))
        self.assertIsNone(r2)
        self.assertTrue(r1.pending.force_ready)
        # Subsequent message arriving before r1 finishes must not steal the flushed batch.
        self.assertIsNone(manager.reserve("u-1", e3, "补一句"))

        self.assertEqual(await asyncio.wait_for(wait1, 0.2), "ready")
        entries = await manager.finish(r1, e1)
        self.assertEqual([item[1] for item in entries], ["你看这个"])
        self.assertEqual(r1.pending.attachments, [reply1])

    async def test_image_cap_rejection_flushes_existing_batch_including_collecting_state(self):
        # Test collecting state (policy=None) as well as active state.
        policy = Policy(min_seconds=3.0, max_seconds=5.0, total_seconds=10.0, semantic_mode="off")
        manager = PrivateDebounce(None, log_enabled=False)
        self.addAsyncCleanup(manager.close)

        e1 = NS(created_at=100)
        e2 = NS(created_at=101)
        imgs = tuple(NS(type="Image", file=f"img-{i}.png") for i in range(MAX_INPUT_IMAGES))
        extra_img = NS(type="Image", file="overflow.png")

        r1 = manager.reserve("u-img", e1, "先看这些", attachments=imgs)
        self.assertIsNotNone(r1)
        self.assertEqual(r1.pending.state, "collecting")

        # Overflow image arrives while r1 is still collecting -> flush sets force_ready.
        r2 = manager.reserve("u-img", e2, "再加一张", attachments=(extra_img,))
        self.assertIsNone(r2)
        self.assertTrue(r1.pending.force_ready)

        # Once configure() activates r1, wait_for_quiet releases immediately.
        self.assertEqual(await manager.configure(r1, e1, policy), "active")
        self.assertEqual(await asyncio.wait_for(manager.wait_for_quiet(r1, e1), 0.2), "ready")
        entries = await manager.finish(r1, e1)
        self.assertEqual([item[1] for item in entries], ["先看这些"])
        self.assertEqual(len(r1.pending.attachments), MAX_INPUT_IMAGES)

    async def test_initial_entries_reentry_assigns_strictly_monotonic_unique_tickets(self):
        policy = Policy(min_seconds=0.05, max_seconds=0.08, total_seconds=0.5, semantic_mode="off")
        manager = PrivateDebounce(policy, log_enabled=False)
        self.addAsyncCleanup(manager.close)

        e_prev_1 = NS(created_at=1)
        e_prev_2 = NS(created_at=2)
        r_prev_1 = manager.reserve("u-seq", e_prev_1, "第一句")
        r_prev_2 = manager.reserve("u-seq", e_prev_2, "第二句")
        seen_tickets = list(r_prev_2.pending.tickets)
        self.assertEqual(seen_tickets, [1, 2])
        await manager.finish(r_prev_2, e_prev_2)

        # Re-enter with initial_entries (soft-rollback path): must NEVER collide with prior ticket 2!
        e_new = NS(created_at=3)
        r_reentry = manager.reserve(
            "u-seq",
            e_new,
            "补充第三句",
            initial_entries=((e_prev_1, "第一句", 1), (e_prev_2, "第二句", 2)),
        )
        self.assertIsNotNone(r_reentry)
        reentry_tickets = list(r_reentry.pending.tickets)
        self.assertEqual(reentry_tickets, [3, 4, 5])
        self.assertEqual(r_reentry.ticket, 5)
        self.assertEqual(r_reentry.pending.owner_ticket, 5)

        # Also check merging additional initial_entries into an existing active pending batch.
        e_more = NS(created_at=4)
        e_extra_init = NS(created_at=3.5)
        r_merged = manager.reserve(
            "u-seq",
            e_more,
            "第四句",
            initial_entries=((e_extra_init, "插入句", 3.5),),
        )
        self.assertIsNotNone(r_merged)
        all_tickets = seen_tickets + list(r_merged.pending.tickets)
        self.assertEqual(all_tickets, [1, 2, 3, 4, 5, 6, 7])
        self.assertEqual(len(all_tickets), len(set(all_tickets)))

    async def test_close_awaits_parallel_semantic_tasks_before_closing_laya_client(self):
        events: list[str] = []
        started = asyncio.Event()
        second_started = asyncio.Event()
        call_count = {"n": 0}

        class SlowLayaClassifier:
            unfinished_extension_seconds = 1.0
            uncertain_extension_seconds = 0.5
            wait_seconds = 1.0

            async def classify_turn_state(self, text, remaining, **_kwargs):
                call_count["n"] += 1
                idx = call_count["n"]
                if idx == 1:
                    started.set()
                else:
                    second_started.set()
                try:
                    await asyncio.sleep(10.0)
                    return {"turn_state": "complete", "fast_path": False}
                except asyncio.CancelledError:
                    await asyncio.sleep(0.02)
                    events.append(f"sem_cancelled_{idx}")
                    raise

            def close(self):
                events.append("laya_closed")

        classifier = SlowLayaClassifier()
        policy = Policy(min_seconds=1.0, max_seconds=2.0, total_seconds=5.0, semantic_mode="laya")
        manager = PrivateDebounce(policy, laya_semantic=classifier, log_enabled=False)

        e1 = NS(created_at=10)
        r1 = manager.reserve("u-close", e1, "？")
        waiter1 = asyncio.create_task(manager.wait_for_quiet(r1, e1))
        await asyncio.wait_for(started.wait(), 0.5)
        first_sem_task = r1.pending.parallel_semantic_task
        self.assertIsNotNone(first_sem_task)

        # Send a follow-up that cancels the first semantic task and launches a second one.
        e2 = NS(created_at=11)
        r2 = manager.reserve("u-close", e2, "嗯")
        waiter2 = asyncio.create_task(manager.wait_for_quiet(r2, e2))
        await asyncio.wait_for(second_started.wait(), 0.5)
        second_sem_task = r2.pending.parallel_semantic_task
        self.assertIsNotNone(second_sem_task)

        await manager.close()
        self.assertTrue(first_sem_task.done())
        self.assertTrue(second_sem_task.done())
        self.assertIn("laya_closed", events)
        close_idx = events.index("laya_closed")
        self.assertIn("sem_cancelled_1", events[:close_idx])
        self.assertIn("sem_cancelled_2", events[:close_idx])
        self.assertEqual(await asyncio.wait_for(waiter1, 0.5), "superseded")
        self.assertEqual(await asyncio.wait_for(waiter2, 0.5), "closed")


class GroupDebounceTokenAndPriorityTests(unittest.IsolatedAsyncioTestCase):
    def test_observed_token_uses_5s_ttl_and_avoids_gc_double_count_and_sender_collision(self):
        now = [0.0]
        cfg = GroupHighIntensityQueueConfig(enabled=True, burst_rate_threshold=4, merge_scope="speaker")
        manager = GroupDebounce(high_intensity=cfg, clock=lambda: now[0])

        # 1) Simulate a 250ms GC stall (> old 50ms window, <= 5s OBSERVED_RESERVE_TTL_SECONDS):
        # must NOT double-count!
        ev1 = _group_event("第一条", "msg-1", sender="u-a")
        manager.observe("g-gc", "u-a", eligible=True, event_id="ref-1")
        self.assertEqual(manager.recent_group_rate("g-gc"), 1)
        now[0] += 0.25
        self.assertIsNotNone(manager.reserve_group("g-gc", "u-a", ev1, "第一条", event_id="ref-1"))
        self.assertEqual(manager.recent_group_rate("g-gc"), 1)

        # 2) Explicit observed_token up to near OBSERVED_RESERVE_TTL_SECONDS: still deduplicated.
        ev2 = _group_event("第二条", "", sender="u-b")
        manager.observe("g-gc", "u-b", eligible=True, observed_token="tok-b1")
        now[0] += OBSERVED_RESERVE_TTL_SECONDS - 0.5
        self.assertIsNotNone(
            manager.reserve_group("g-gc", "u-b", ev2, "第二条", observed_token="tok-b1")
        )
        self.assertEqual(manager.recent_group_rate("g-gc"), 2)

        # 3) Empty message_id + empty event_id with event=ev: two fast messages from the SAME sender
        # must NOT collide on sender_id or steal each other's dedup token.
        now[0] = 20.0
        ev_same_1 = _group_event("连发一", "", sender="u-same")
        ev_same_2 = _group_event("连发二", "", sender="u-same")
        manager.observe("g-empty-id", "u-same", eligible=True, event=ev_same_1)
        now[0] += 0.005
        manager.observe("g-empty-id", "u-same", eligible=True, event=ev_same_2)
        self.assertEqual(manager.recent_group_rate("g-empty-id"), 2)

        now[0] += 0.12  # > 50ms stall
        self.assertIsNotNone(manager.reserve_group("g-empty-id", "u-same", ev_same_1, "连发一"))
        self.assertIsNotNone(manager.reserve_group("g-empty-id", "u-same", ev_same_2, "连发二"))
        self.assertEqual(manager.recent_group_rate("g-empty-id"), 2)

        # 4) Beyond OBSERVED_RESERVE_TTL_SECONDS the stale token expires and re-observes cleanly.
        now[0] = 50.0
        ev_late = _group_event("过期后", "msg-late", sender="u-c")
        manager.observe("g-ttl", "u-c", eligible=True, event_id="ref-late")
        now[0] += OBSERVED_RESERVE_TTL_SECONDS + 0.5
        self.assertIsNotNone(manager.reserve_group("g-ttl", "u-c", ev_late, "过期后", event_id="ref-late"))
        self.assertEqual(manager.recent_group_rate("g-ttl"), 2)

    async def test_group_scope_protects_substantive_question_owner_from_low_signal_preemption(self):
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
            manager.observe("g-burst", f"warm-{idx}", eligible=False, event_id=f"w-{idx}")
        self.assertTrue(manager.is_high_intensity("g-burst"))

        # Member A asks a genuine question; 0.8s later Member B sends low-signal "6".
        now[0] += 0.1
        ev_a = _group_event("小星，帮我看一下这个报错怎么修？", "m-a1", sender="member_A", nickname="提问群员A")
        res_a = manager.reserve_group("g-burst", "member_A", ev_a, group_plain_text(ev_a), event_id="m-a1")
        self.assertIsNotNone(res_a)

        now[0] += 0.8
        ev_b = _group_event("6", "m-b1", sender="member_B", nickname="路人B")
        res_b = manager.reserve_group("g-burst", "member_B", ev_b, group_plain_text(ev_b), event_id="m-b1")
        self.assertIsNotNone(res_b)

        # Member B's "6" must be immediately superseded as non-owning peer context;
        # Member A remains the bucket owner and finishes ready with their full question!
        self.assertEqual(await manager.wait_for_quiet(res_b, ev_b), "superseded")
        now[0] += 7.0
        self.assertEqual(await manager.wait_for_quiet(res_a, ev_a), "ready")
        entries = await manager.finish(res_a, ev_a)
        self.assertEqual(len(entries), 2)
        partition = manager.partition_entries_by_owner(entries, ev_a)
        self.assertEqual(partition.owner_sender_id, "member_A")
        self.assertEqual(partition.owner_text, "小星，帮我看一下这个报错怎么修？")
        self.assertEqual(len(partition.peer_context_records), 1)
        self.assertEqual(partition.peer_context_records[0]["sender_id"], "member_B")
        self.assertEqual(partition.peer_context_records[0]["text"], "6")
        self.assertIs(partition.peer_context_records[0]["privileged"], False)

    async def test_group_scope_preserves_question_owner_across_own_followup_and_explicit_priority(self):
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
            manager.observe("g-prio", f"warm-{idx}", eligible=False, event_id=f"wp-{idx}")

        # Scenario 1: Speaker A asks question, follows up with plain fragment, then B sends "哈哈哈".
        now[0] += 0.1
        ev_a1 = _group_event("明天几点开会？", "p-1", sender="speaker_A")
        ev_a2 = _group_event("在三楼吗", "p-2", sender="speaker_A")
        ev_b = _group_event("哈哈哈", "p-3", sender="speaker_B")
        r_a1 = manager.reserve_group("g-prio", "speaker_A", ev_a1, "明天几点开会？", event_id="p-1")
        now[0] += 0.2
        r_a2 = manager.reserve_group("g-prio", "speaker_A", ev_a2, "在三楼吗", event_id="p-2")
        now[0] += 0.3
        r_b = manager.reserve_group("g-prio", "speaker_B", ev_b, "哈哈哈", event_id="p-3")

        self.assertEqual(await manager.wait_for_quiet(r_a1, ev_a1), "superseded")
        self.assertEqual(await manager.wait_for_quiet(r_b, ev_b), "superseded")
        now[0] += 7.0
        self.assertEqual(await manager.wait_for_quiet(r_a2, ev_a2), "ready")
        entries = await manager.finish(r_a2, ev_a2)
        partition = manager.partition_entries_by_owner(entries, ev_a2)
        self.assertEqual(partition.owner_sender_id, "speaker_A")
        self.assertEqual(partition.owner_text, "明天几点开会？\n在三楼吗")
        self.assertEqual([item["text"] for item in partition.peer_context_records], ["哈哈哈"])

        # Scenario 2: Explicit priority (e.g. core admin) supersedes low-priority noise and
        # cannot be preempted by an ordinary member's question.
        now[0] += 0.1
        for idx in range(3):
            manager.observe("g-prio", f"warm2-{idx}", eligible=False, event_id=f"wp2-{idx}")
        ev_noise = _group_event("6", "p-4", sender="member_1")
        ev_admin = _group_event("看下设置", "p-5", sender="admin_9")
        ev_member_q = _group_event("怎么截个屏发群里？", "p-6", sender="member_2")
        r_noise = manager.reserve_group("g-prio", "member_1", ev_noise, "6", event_id="p-4", priority=0)
        r_admin = manager.reserve_group("g-prio", "admin_9", ev_admin, "看下设置", event_id="p-5", priority=1)
        r_member_q = manager.reserve_group(
            "g-prio", "member_2", ev_member_q, "怎么截个屏发群里？", event_id="p-6", priority=0
        )

        self.assertEqual(await manager.wait_for_quiet(r_noise, ev_noise), "superseded")
        self.assertEqual(await manager.wait_for_quiet(r_member_q, ev_member_q), "superseded")
        now[0] += 7.0
        self.assertEqual(await manager.wait_for_quiet(r_admin, ev_admin), "ready")
        entries2 = await manager.finish(r_admin, ev_admin)
        part2 = manager.partition_entries_by_owner(entries2, ev_admin)
        self.assertEqual(part2.owner_sender_id, "admin_9")
        self.assertEqual(part2.owner_text, "看下设置")
        self.assertTrue(all(rec["privileged"] is False for rec in part2.peer_context_records))


class DeferredVoiceEmptyRecordsClaimReleaseTests(unittest.IsolatedAsyncioTestCase):
    async def test_synthesize_deferred_whole_voice_releases_claim_when_records_empty(self):
        policy = VoiceReplyPolicy(
            generation_mode="model_tag",
            trigger_mode="always",
            segment_mode="whole",
            cooldown_seconds=120,
        )
        core: dict = {}
        event = NS(get_extra=lambda k, default=None: core if k == CORE_REPLY_CONTEXT_EXTRA else default)
        prepared = {
            "event_ref": "deferred-empty-1",
            "event_id": "ev-empty-1",
            "voice_reply_policy": policy,
            "context": NS(scope=NS(kind=NS(value="private"))),
            "native_input": NS(text="给我发段语音"),
        }
        claim = {"claim_id": "c-1", "part_id": "p-1"}
        delivery = NS(
            claim_core_route=Mock(return_value=claim),
            release=Mock(),
        )

        async def empty_synth(*_args, report=None, **_kwargs):
            if isinstance(report, dict):
                report.update(total=2, succeeded=0, failed=2, errors=["TimeoutError", "TimeoutError"])
            return [], "zh"

        with patch("astrbot_host.core_reply_voice._synthesize_chunks", side_effect=empty_synth):
            result = await synthesize_deferred_whole_voice(
                event,
                prepared,
                visible_text="你好呀，今天过得怎么样？",
                spans=((0, "你好呀，今天过得怎么样？"),),
                renderer=AsyncMock(),
                delivery=delivery,
                authorize=AsyncMock(),
            )

        self.assertIsNone(result)
        delivery.claim_core_route.assert_called_once()
        delivery.release.assert_called_once_with(claim, "p-1")
        self.assertNotIn("_voice_reply_pending_claim", core)
        note = core["_voice_reply_diagnostics"][-1]
        self.assertEqual(note["state"], "synthesis_failed")
        self.assertEqual(note["failed_chunks"], 2)

    async def test_synthesize_chunks_empty_without_errors_does_not_raise_index_error(self):
        policy = VoiceReplyPolicy(generation_mode="model_tag", trigger_mode="always", segment_mode="whole")
        report: dict = {}
        with patch(
            "astrbot_host.core_reply_voice._render_chunk_with_retry",
            new=AsyncMock(return_value=([], "zh")),
        ):
            records, lang = await _synthesize_chunks(
                NS(),
                None,
                ["第一句", "第二句"],
                policy,
                kind="private",
                singing=False,
                renderer=AsyncMock(),
                segment_index=0,
                segment_count=1,
                whole=True,
                report=report,
            )
        self.assertEqual(records, [])
        self.assertEqual(lang, "zh")

    async def test_send_deferred_media_chain_releases_pending_voice_claim_when_no_parts_delivered(self):
        event = FakeEvent()
        event.get_platform_name = lambda: "aiocqhttp"
        event.unified_msg_origin = "onebot:FriendMessage:empty-voice-chain"
        claim = {"claim_id": "c-empty-chain", "part_id": "p-empty-chain"}
        delivery = NS(release=Mock())
        prepared = {
            "channel": "private",
            "event_id": "ev-empty-chain",
            "event_ref": "ev-empty-chain",
            "context": NS(scope=NS(kind=NS(value="private"))),
        }
        prepare_core_reply_event(event, prepared, authorize=_allow)
        core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)

        async def fake_synth_returns_empty_chain(*_args, **_kwargs):
            core["_voice_reply_pending_claim"] = (delivery, claim)
            return MessageChain(chain=[])

        with patch(
            "astrbot_host.core_reply_voice.synthesize_deferred_whole_voice",
            side_effect=fake_synth_returns_empty_chain,
        ):
            task = core["_dispatch_post_text_delivery"](
                voice_spec={
                    "visible_text": "测试",
                    "spans": ((0, "测试"),),
                    "renderer": AsyncMock(),
                    "delivery": delivery,
                },
                deliver_reaction=False,
            )
            await asyncio.wait_for(task, 1.0)

        delivery.release.assert_called_once_with(claim, "p-empty-chain")
        self.assertNotIn("_voice_reply_pending_claim", core)


if __name__ == "__main__":
    unittest.main()
