"""Late passive group messages already covered by an admitted turn are dropped once."""

from __future__ import annotations

import asyncio
import hashlib
from types import SimpleNamespace as NS
import unittest

from astrbot.core.message.components import At, Image, Plain, Reply

from astrbot_host.core_reply_followup_guard import (
    GROUP_TURN_LEDGER_MAX_ENTRIES,
    GROUP_TURN_LEDGER_TTL_SECONDS,
    SUPERSEDED_BY_NEWER_SAME_SPEAKER_TURN,
    SUPERSEDED_BY_QUOTING_TURN,
    CoreReplyFollowUpGuard,
    _image_component_sha256,
    group_event_superseded_reason,
    record_followup_quoted_image_hashes,
    record_followup_quoted_image_md5s,
    record_followup_quoted_message_ids,
)
from astrbot_host.core_reply_steering import (
    PreFirstTokenSteeringCoordinator,
    SteeringBlockReason,
)

BOT = "3000"
UMO = "onebot_qq:GroupMessage:10001"
IMAGE_MD5 = "0123456789abcdef0123456789abcdef"
SYNTH_IMAGE_BYTES = b"\x89PNG\r\n\x1a\nsynthetic-quoted-image-payload"
SYNTH_IMAGE_SHA256 = hashlib.sha256(SYNTH_IMAGE_BYTES).hexdigest()


def _event(
    message_id,
    components,
    *,
    sender="2001",
    created_at=100.0,
    umo=UMO,
    channel="group",
    self_id=BOT,
    raw_message=None,
):
    extras = {}
    event = NS(
        unified_msg_origin=umo,
        session_id=umo,
        created_at=created_at,
        message_str="",
        call_llm=False,
        is_at_or_wake_command=False,
        message_obj=NS(
            type=NS(value="FriendMessage" if channel == "private" else "GroupMessage"),
            message=list(components),
            message_id=message_id,
            raw_message=raw_message if raw_message is not None else {"post_type": "message"},
            self_id=self_id,
            sender=NS(user_id=sender),
        ),
    )
    event.get_sender_id = lambda: sender
    event.get_self_id = lambda: self_id
    event.get_messages = lambda: event.message_obj.message
    event.get_extra = lambda key, default=None: extras.get(key, default)
    event.set_extra = lambda key, value: extras.__setitem__(key, value)
    event.is_stopped = lambda: False
    return event


def _bare_image(message_id="msg-img-1", *, created_at=27.4, sender="2001"):
    return _event(message_id, [Image(file=f"{IMAGE_MD5}.jpg")], sender=sender, created_at=created_at)


def _quoting_cos(quoted_id="msg-img-1", *, created_at=34.9, sender="2001", message_id="msg-cos-2"):
    return _event(
        message_id,
        [Reply(id=quoted_id, sender_id=sender, chain=[]), At(qq=BOT), Plain("cos这个")],
        sender=sender,
        created_at=created_at,
    )


class _Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class SupersededGroupGuardTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.clock = _Clock()
        self.guard = CoreReplyFollowUpGuard(
            clock=self.clock,
            active_runners_getter=lambda: {},
            host_serializes_media=False,
        )
        self.addCleanup(self.guard.close)

    async def test_late_bare_image_quoted_by_admitted_cos_turn_is_dropped_once(self):
        cos = _quoting_cos()
        self.guard.record_group_turn(cos)
        late = _bare_image()
        self.assertEqual(self.guard.superseded_group_reason(late), SUPERSEDED_BY_QUOTING_TURN)
        self.assertEqual(group_event_superseded_reason(late), SUPERSEDED_BY_QUOTING_TURN)
        outcome = await self.guard.enter(late, channel="group")
        self.assertEqual(outcome["reason"], SUPERSEDED_BY_QUOTING_TURN)
        self.assertEqual(self.guard._keys, {})
        # The quoting turn itself is never superseded by its own record.
        self.assertEqual(self.guard.superseded_group_reason(cos), "")

    async def test_raw_onebot_reply_segment_and_async_quoted_id_supplement_are_recorded(self):
        raw_reply_turn = _event(
            "msg-raw-2",
            [At(qq=BOT), Plain("看看这张")],
            created_at=60.0,
            raw_message={
                "post_type": "message",
                "message": [{"type": "reply", "data": {"id": "msg-raw-1"}}, {"type": "text", "data": {"text": "看看这张"}}],
            },
        )
        self.guard.record_group_turn(raw_reply_turn)
        late_raw = _event("msg-raw-1", [Image(file="a.jpg")], sender="2005", created_at=55.0)
        self.assertEqual(self.guard.superseded_group_reason(late_raw), SUPERSEDED_BY_QUOTING_TURN)

        # Supplementing quoted IDs asynchronously after Reply resolution also triggers Rule A.
        record_followup_quoted_message_ids(raw_reply_turn, ("msg-async-q1",))
        late_async = _event("msg-async-q1", [Plain("旧消息")], sender="2006", created_at=58.0)
        self.assertEqual(self.guard.superseded_group_reason(late_async), SUPERSEDED_BY_QUOTING_TURN)

    async def test_older_unquoted_message_from_same_speaker_is_dropped_by_rule_b(self):
        self.guard.record_group_turn(_event("m-new", [Plain("后来的话")], created_at=50.0))
        older = _event("m-old", [Image(file="other.jpg")], created_at=49.5)
        self.assertEqual(self.guard.superseded_group_reason(older), SUPERSEDED_BY_NEWER_SAME_SPEAKER_TURN)
        # Another speaker's older message is untouched by rule B.
        other = _event("m-other", [Plain("我也说一句")], sender="2002", created_at=49.0)
        self.assertEqual(self.guard.superseded_group_reason(other), "")

    async def test_in_order_and_same_instant_passive_messages_always_pass(self):
        first = _event("m-1", [Plain("第一句")], created_at=10.0)
        self.assertEqual(self.guard.superseded_group_reason(first), "")
        self.guard.record_group_turn(first)
        second = _event("m-2", [Plain("第二句")], created_at=11.0)
        self.assertEqual(self.guard.superseded_group_reason(second), "")
        self.guard.record_group_turn(second)
        same_instant = _event("m-3", [Plain("同一时刻")], created_at=11.0)
        self.assertEqual(self.guard.superseded_group_reason(same_instant), "")
        # Distinct sub-second messages within the same whole second are never falsely dropped.
        same_sec_later = _event("m-same-sec-b", [Plain("同秒后发")], sender="2010", created_at=10.8)
        self.guard.record_group_turn(same_sec_later)
        same_sec_earlier = _event("m-same-sec-a", [Plain("同秒先发")], sender="2010", created_at=10.2)
        self.assertEqual(self.guard.superseded_group_reason(same_sec_earlier), "")
        # A message from a strictly earlier whole second is still caught by Rule B.
        newer_sec = _event("m-sec-20", [Plain("二十秒")], sender="2011", created_at=20.0)
        self.guard.record_group_turn(newer_sec)
        earlier_sec = _event("m-sec-15", [Plain("十五秒")], sender="2011", created_at=15.0)
        self.assertEqual(self.guard.superseded_group_reason(earlier_sec), SUPERSEDED_BY_NEWER_SAME_SPEAKER_TURN)
        # Millisecond stamps are normalized before comparison.
        later_ms = _event("m-4", [Plain("毫秒时间戳")], created_at=12_000.0 * 1000)
        self.assertEqual(self.guard.superseded_group_reason(later_ms), "")

    async def test_explicit_mention_reply_to_bot_private_and_unverifiable_events_are_exempt(self):
        self.guard.record_group_turn(_quoting_cos(created_at=40.0))
        mention = _event("msg-img-1", [At(qq=BOT), Image(file="x.jpg")], created_at=27.0)
        self.assertEqual(self.guard.superseded_group_reason(mention), "")
        reply_bot = _event("m-rb", [Reply(id="bot-msg", sender_id=BOT, chain=[]), Plain("嗯？")], created_at=30.0)
        self.assertEqual(self.guard.superseded_group_reason(reply_bot), "")
        unverifiable = _event("msg-img-1", [Image(file="x.jpg")], created_at=27.0, self_id="")
        self.assertEqual(self.guard.superseded_group_reason(unverifiable), "")
        private = _event("msg-img-1", [Image(file="x.jpg")], created_at=27.0, channel="private")
        private.unified_msg_origin = private.session_id = "onebot_qq:FriendMessage:2001"
        self.assertEqual(self.guard.superseded_group_reason(private), "")
        self.assertEqual((await self.guard.enter(private, channel="private"))["reason"], "immediate")

    async def test_queued_passive_waiter_is_released_as_superseded_not_replied(self):
        busy = _event("m-busy", [Plain("别人的问题")], sender="2009", created_at=20.0)
        await self.guard.enter(busy, channel="group")
        waiter_event = _bare_image(created_at=27.4)
        waiting = asyncio.create_task(self.guard.enter(waiter_event, channel="group"))
        await asyncio.sleep(0)
        self.assertFalse(waiting.done())
        self.guard.record_group_turn(_quoting_cos())
        outcome = await asyncio.wait_for(waiting, timeout=1.0)
        self.assertEqual(outcome["reason"], SUPERSEDED_BY_QUOTING_TURN)
        self.assertTrue(outcome["waited"])
        self.assertEqual(self.guard._group_waiters.get(UMO), None)

    async def test_late_image_cannot_steer_the_inflight_cos_turn(self):
        from astrbot_host.multi_session import MultiHostSession

        session = object.__new__(MultiHostSession)
        session.application = NS(_core_reply_tool_executor=None)
        session.reply_steering = PreFirstTokenSteeringCoordinator(runtime=None, enabled_resolver=lambda: True)
        handle = session.reply_steering.begin_turn(
            "scope:group:g1",
            turn_id="turn-cos",
            channel="group",
            speaker_id="2001",
            origin_key="origin:2001",
            initial_text="cos这个",
            event_id="msg-cos-4",
        )
        self.guard.record_group_turn(
            _quoting_cos(quoted_id="msg-img-3", message_id="msg-cos-4", created_at=20.6),
        )
        late = _event("msg-img-3", [Image(file="late.gif")], created_at=15.9)
        decision = session.try_steer_inflight_turn(
            late,
            session_key="scope:group:g1",
            speaker_id="2001",
            text="[图片]",
            event_id="msg-img-3",
            channel="group",
        )
        self.assertFalse(decision.interrupted)
        self.assertEqual(decision.block_reason, SteeringBlockReason.SUPERSEDED)
        self.assertFalse(handle.abort_signal.aborted)
        # A fresh same-speaker supplement still steers normally.
        fresh = _event("m-fresh", [Plain("要猫耳")], created_at=21.0)
        decision = session.try_steer_inflight_turn(
            fresh,
            session_key="scope:group:g1",
            speaker_id="2001",
            text="要猫耳",
            event_id="m-fresh",
            channel="group",
        )
        self.assertTrue(decision.interrupted)

    async def test_resolved_quoted_image_md5_and_content_sha256_enable_duplicate_detection(self):
        cos = _quoting_cos()
        record_followup_quoted_image_md5s(cos, (IMAGE_MD5.upper(), None, ""))
        md5_fp = _image_component_sha256(Image(file=f"{IMAGE_MD5}.jpg"))
        self.assertEqual(self.guard.find_recent_duplicate_image_ref(UMO, "2001", (md5_fp,)), md5_fp)
        self.assertIsNone(self.guard.find_recent_duplicate_image_ref(UMO, "2002", (md5_fp,)))

        # Content SHA-256 hash recorded after media byte recovery also catches same-speaker duplicates.
        record_followup_quoted_image_hashes(cos, sha256s=(SYNTH_IMAGE_SHA256.upper(), "not-a-sha256"))
        bytes_fp = _image_component_sha256(NS(bytes=SYNTH_IMAGE_BYTES))
        self.assertEqual(bytes_fp, SYNTH_IMAGE_SHA256)
        self.assertEqual(self.guard.find_recent_duplicate_image_ref(UMO, "2001", (bytes_fp,)), SYNTH_IMAGE_SHA256)
        self.assertIsNone(self.guard.find_recent_duplicate_image_ref(UMO, "2002", (bytes_fp,)))

    async def test_ledger_is_bounded_clears_on_reset_and_expires_without_leaking(self):
        for index in range(GROUP_TURN_LEDGER_MAX_ENTRIES + 6):
            self.guard.record_group_turn(
                _event(
                    f"q-{index}",
                    [Reply(id=f"quoted-{index}", sender_id="9", chain=[])],
                    sender=f"s-{index}",
                    created_at=float(index + 1),
                )
            )
        ledger = self.guard._group_turn_ledgers[UMO]
        self.assertEqual(len(ledger.quoted_ids), GROUP_TURN_LEDGER_MAX_ENTRIES)
        self.assertEqual(len(ledger.speaker_latest), GROUP_TURN_LEDGER_MAX_ENTRIES)
        self.assertNotIn("quoted-0", ledger.quoted_ids)
        self.assertEqual(
            self.guard.superseded_group_reason(_event("quoted-69", [Plain("x")], sender="z")),
            SUPERSEDED_BY_QUOTING_TURN,
        )
        # /reset or /new clears only the target group's ledger.
        other_umo = "onebot_qq:GroupMessage:10002"
        self.guard.record_group_turn(
            _event("q-other", [Reply(id="quoted-other", sender_id="9", chain=[])], umo=other_umo, created_at=10.0)
        )
        self.assertTrue(self.guard.clear_group_turn_ledger(UMO))
        self.assertFalse(self.guard.clear_group_turn_ledger(UMO))
        self.assertEqual(self.guard.superseded_group_reason(_event("quoted-69", [Plain("x")], sender="z")), "")
        self.assertEqual(
            self.guard.superseded_group_reason(_event("quoted-other", [Plain("x")], sender="z", umo=other_umo)),
            SUPERSEDED_BY_QUOTING_TURN,
        )
        # TTL expiration drops idle group ledgers cleanly.
        self.clock.now += GROUP_TURN_LEDGER_TTL_SECONDS + 1
        self.assertEqual(
            self.guard.superseded_group_reason(_event("quoted-other", [Plain("x")], sender="z", umo=other_umo)),
            "",
        )
        self.assertNotIn(other_umo, self.guard._group_turn_ledgers)
        for index in range(300):
            self.guard.record_group_turn(_event(f"g-{index}", [Plain("x")], umo=f"onebot_qq:GroupMessage:{index}"))
        self.assertLessEqual(len(self.guard._group_turn_ledgers), 256)
        self.guard.close()
        self.assertEqual(len(self.guard._group_turn_ledgers), 0)


if __name__ == "__main__":
    unittest.main()
