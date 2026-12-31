"""Regression & unit tests for group admission, bare-image cache, queue isolation,
auto_send quoting/captioning, scroll-distance auto-quote, and event-loop stall watchdog.
"""

from __future__ import annotations

import asyncio
import json
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

from astrbot.core.message.components import At, Image, Plain, Reply
from astrbot.core.message.message_event_result import MessageChain
from astrbot.core.provider.entities import ProviderRequest

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_followup_guard import (
    CoreReplyFollowUpGuard,
    event_media_kinds,
    extract_event_image_fingerprints,
    is_blocking_group_media,
)
from astrbot_host.core_reply_media import (
    attach_recent_bare_images_to_request,
    frozen_image_locators,
    recent_bare_image_locators,
)
from astrbot_host.core_reply_outbound import (
    GROUP_INBOUND_MONOTONIC_EXTRA,
    GROUP_INBOUND_SEQ_EXTRA,
    GroupScrollDistanceTracker,
    group_scroll_distance_tracker,
    prepare_core_reply_outbound_message,
)
from astrbot_host.core_reply_tools import CoreReplyFunctionTool, CoreReplyToolSession
from astrbot_host.event_loop_watchdog import EventLoopStallWatchdog
from astrbot_host.group_debounce import (
    RECENT_BARE_IMAGE_EXTRA,
    RecentBareImageCache,
    extract_bare_image_locators,
    is_bare_image_followup,
)
from astrbot_host.turn_intent_router import TURN_INTENT_BUNDLE_EXTRA
from companion_v2.adapters.astrbot.native import NativeConversationInput, NativeImageLocator
from companion_v2.decision.turn_intent_bundle import TurnIntentBundle
from companion_v2.foundation.refs import ScopeKind
from tests.group_host_support import GroupFixture, group_config


class _StubGroupEvent:
    def __init__(
        self,
        *,
        umo="onebot_qq:GroupMessage:1001",
        sender_id="u1",
        text="",
        components=None,
        message_id="5001",
        raw_message=None,
        extras=None,
        is_wake=True,
    ):
        self.unified_msg_origin = umo
        self.message_str = text
        self.is_wake = is_wake
        self.is_at_or_wake_command = False
        self._stopped = False
        self._extras = dict(extras or {})
        self.sent = []
        self.message_obj = NS(
            message_id=str(message_id),
            message=list(components if components is not None else ([Plain(text)] if text else [])),
            raw_message=raw_message,
            sender=NS(user_id=str(sender_id), nickname=f"User-{sender_id}", card=""),
            type="GroupMessage",
        )

    def get_sender_id(self):
        return self.message_obj.sender.user_id

    def get_messages(self):
        return self.message_obj.message

    def get_extra(self, key=None, default=None):
        if key is None:
            return self._extras
        return self._extras.get(key, default)

    def set_extra(self, key, value):
        self._extras[key] = value

    def is_stopped(self):
        return self._stopped

    def stop_event(self):
        self._stopped = True

    async def send(self, message):
        self.sent.append(message)
        return {"message_id": "99001"}


class GroupAdmissionMentionsOthersTests(GroupFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.controller = self.make_controller(group_config(group_delivery_mode="onebot_group"))
        self.app = await self.start_host()

    async def test_quoting_bot_while_mentioning_another_member_never_hijacks_queue(self):
        # Bot (100) sent an image message "bot-img-1". User 200 replies to it
        # while explicitly @-mentioning peer 300 (NOT @100).
        ev = self.group_event(identifier="peer-chat-1", text="这是啥", sender="200", target="group-a")
        reply_part = NS(type="Reply", id="bot-img-1", sender_id="100")
        ev.message_obj.message.insert(0, NS(type="At", qq="300"))
        ev.message_obj.message.insert(0, reply_part)
        ev.is_at_or_wake_command = True  # Even if host set wake from the quote!

        decision = (await self.controller.group_reply_candidate(ev)).unwrap()
        self.assertFalse(decision["admitted"])
        self.assertNotIn(decision["reason"], ("native_quote", "quoted_reply", "native_wakeup"))

        # Explicit @bot alongside @other STILL wakes as "mention".
        ev_both = self.group_event(identifier="peer-chat-2", text="你也看看", sender="200", target="group-a")
        ev_both.message_obj.message.insert(0, NS(type="At", qq="300"))
        ev_both.message_obj.message.insert(0, NS(type="At", qq="100"))
        ev_both.message_obj.message.insert(0, NS(type="Reply", id="bot-img-1", sender_id="100"))
        decision_both = (await self.controller.group_reply_candidate(ev_both)).unwrap()
        self.assertTrue(decision_both["admitted"])
        self.assertEqual(decision_both["reason"], "mention")

        # Quoting bot WITHOUT @-mentioning another member STILL wakes as "native_quote".
        ev_quote = self.group_event(identifier="peer-chat-3", text="好看", sender="200", target="group-a")
        ev_quote.message_obj.message.insert(0, NS(type="Reply", id="bot-img-1", sender_id="100"))
        decision_quote = (await self.controller.group_reply_candidate(ev_quote)).unwrap()
        self.assertTrue(decision_quote["admitted"])
        self.assertEqual(decision_quote["reason"], "native_quote")


class RecentBareImageCacheTests(unittest.IsolatedAsyncioTestCase):
    async def test_direct_name_question_can_reference_own_recent_photo(self):
        from tests.test_main_no_reply import ENTRY
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        cache = plugin._recent_bare_image_cache()
        photo = NativeImageLocator(0, "https://example.invalid/photo.png")
        cache.record("room", "200", message_id="p1", locators=(photo,))
        event = _StubGroupEvent(sender_id="200", text="小雨，刚才的图是什么？")
        facts = {"mentioned": False}
        for field in ("mentions_others", "mentions_all", "reply_ids", "has_image"):
            self.assertFalse(is_bare_image_followup(event, {**facts, field: True}, reason="direct_word"))
        self.assertFalse(is_bare_image_followup(event, facts))
        self.assertTrue(is_bare_image_followup(event, {**facts, "native_wakeup": True}))
        event.set_extra(TURN_INTENT_BUNDLE_EXTRA, TurnIntentBundle(
            source="laya_bundle", scope_kind="group", group_image_reference="recent_image",
            evaluated_heads=("group_image_reference",),
        ))
        prepared = {"target_id": "room", "context": NS(scope=object()),
                    "native_input": NS(principal=NS(native_account_id="200")),
                    "group_admission": {"reason": "direct_word", "recent_bare_image_id": "p1"},
                    "group_trigger": facts}
        app = NS(messages=NS(recalls=NS(recalled=lambda *args: False)))
        self.assertTrue(await plugin._consume_group_bare_image_candidate(event, prepared, application=app))
        self.assertEqual(frozen_image_locators(event, include_recent=True), (photo,))
        self.assertFalse(facts["mentioned"])
        self.assertFalse(cache.peek("room", "200"))

    async def test_mention_collects_only_own_unrecalled_photos_before_handoff(self):
        from astrbot_host.group_debounce import GROUP_DEBOUNCE_SCOPE, GroupDebounce, apply_group_debounced_merge
        from tests.test_main_no_reply import ENTRY

        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        recalls = NS(recalled=lambda scope, mid, sender: mid == "recalled")
        plugin.staging = NS(session=NS(application=NS(messages=NS(recalls=recalls))))
        manager = GroupDebounce()
        owner = _StubGroupEvent(text="看看这个", components=[At(qq="100"), Plain("看看这个")],
                                extras={GROUP_DEBOUNCE_SCOPE: object()})
        pending = manager.reserve_mention("g", "u1", owner, owner.message_str, manager.policy)
        manager.open_mention_window(pending, owner)
        def photo(mid, sender="u1"):
            return _StubGroupEvent(sender_id=sender, message_id=mid, components=[Image(file=f"https://example.invalid/{mid}.jpg")])
        self.assertFalse(manager.append_mention_images("other", "u1", photo("x")))
        self.assertFalse(manager.append_mention_images("g", "u2", photo("y", "u2")))
        self.assertFalse(manager.append_mention_images("g", "u1", _StubGroupEvent(text="下一句")))
        for mid in ("first", "recalled", "second", "second"):
            self.assertTrue(manager.append_mention_images("g", "u1", photo(mid)))
        entries = await manager.finish(pending, owner)
        self.assertFalse(manager.append_mention_images("g", "u1", photo("late")))
        entries = await plugin._filter_group_image_recalls(owner, entries, "u1")
        partition = manager.partition_entries_by_owner(entries, owner, preserve_native_address=True, account_id="100")
        self.assertTrue(apply_group_debounced_merge(owner, partition, account_id="100"))
        self.assertEqual(owner.message_str, "看看这个")
        self.assertIsInstance(owner.message_obj.message[0], At)
        self.assertEqual([item.file for item in owner.message_obj.message if isinstance(item, Image)],
                         ["https://example.invalid/first.jpg", "https://example.invalid/second.jpg"])
        await manager.close()

    async def test_45s_cache_bridges_bare_photo_to_followup_multimodal_and_edit_locators(self):
        now = [100.0]
        cache = RecentBareImageCache(ttl_seconds=45.0, clock=lambda: now[0])

        bare_ev = _StubGroupEvent(
            sender_id="200",
            text="",
            components=[Image(file="https://example.invalid/cos_ref.jpg", url="https://example.invalid/cos_ref.jpg")],
            message_id="m-img-1",
        )
        locators = extract_bare_image_locators(bare_ev)
        self.assertEqual(len(locators), 1)
        self.assertTrue(cache.record("g1", "200", message_id="m-img-1", locators=locators))

        # Animated sticker should NOT be extracted as a bare photo.
        sticker_ev = _StubGroupEvent(
            sender_id="200",
            text="",
            components=[Image(file="https://example.invalid/sticker.gif")],
            raw_message={"message": [{"type": "image", "data": {"sub_type": 1, "summary": "[动画表情]"}}]},
            message_id="m-sticker",
        )
        self.assertEqual(extract_bare_image_locators(sticker_ev), ())

        # Other speaker cannot see speaker 200's bare image.
        self.assertEqual(cache.peek("g1", "300"), ())

        # 25s later (well past 5s debounce, within 45s TTL), same speaker follows up.
        now[0] = 125.0
        entries = cache.consume("g1", "200")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].message_id, "m-img-1")
        # Consumed once — second consume returns empty.
        self.assertEqual(cache.consume("g1", "200"), ())

        followup_ev = _StubGroupEvent(sender_id="200", text="cos这个", message_id="m-txt-2")
        followup_ev.set_extra(
            RECENT_BARE_IMAGE_EXTRA,
            {
                "locators": entries[0].locators,
                "message_ids": ("m-img-1",),
                "age_seconds": 25.0,
            },
        )
        # Both frozen_image_locators (for image.edit) and attach_recent_bare_images_to_request (for VLM) see it.
        self.assertEqual(frozen_image_locators(followup_ev), ())
        frozen = frozen_image_locators(followup_ev, include_recent=True)
        self.assertEqual(len(frozen), 1)
        self.assertIsInstance(frozen[0], NativeImageLocator)
        self.assertEqual(recent_bare_image_locators(followup_ev)[0].position, 0)

        req = ProviderRequest(prompt="cos这个", system_prompt="sys", extra_user_content_parts=[])
        image = NS(content=b"image-data", descriptor=NS(mime_type="image/jpeg"))
        with patch("astrbot_host.core_reply_media.load_native_image", AsyncMock(return_value=image)) as load:
            attached = await attach_recent_bare_images_to_request(followup_ev, req)
        load.assert_awaited_once_with(frozen[0])
        self.assertEqual(attached, 1)
        self.assertEqual(len(req.extra_user_content_parts), 2)
        self.assertTrue(getattr(req.extra_user_content_parts[0], "_no_save", False))
        self.assertIn("近期附图上下文", req.extra_user_content_parts[1].text)
        self.assertIn("25 秒前", req.extra_user_content_parts[1].text)

        # Expiration past 45s TTL and recall eviction.
        self.assertTrue(cache.record("g1", "200", message_id="m-img-2", locators=locators))
        self.assertEqual(cache.evict_message("m-img-2"), 1)
        self.assertEqual(cache.peek("g1", "200"), ())

        self.assertTrue(cache.record("g1", "200", message_id="m-img-3", locators=locators))
        now[0] = 171.0  # +46s
        self.assertEqual(cache.peek("g1", "200"), ())

    async def test_unrelated_text_does_not_consume_recent_group_image(self):
        from tests.test_main_no_reply import ENTRY

        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        cache = plugin._recent_bare_image_cache()
        older = NativeImageLocator(0, "https://example.invalid/older.png")
        latest = NativeImageLocator(0, "https://example.invalid/latest.png")
        cache.record("target", "200", message_id="older", locators=(older,))
        cache.record("target", "200", message_id="latest", locators=(older, latest))
        recalls = Mock()
        recalls.recalled.return_value = False
        application = NS(messages=NS(recalls=recalls))
        prepared = {
            "target_id": "target",
            "context": NS(scope=object()),
            "native_input": NS(principal=NS(native_account_id="200")),
            "group_admission": {"recent_bare_image_id": "latest"},
            "group_trigger": {"mentioned": False},
        }
        plain = _StubGroupEvent(sender_id="200", text="聊聊周末")
        self.assertFalse(await plugin._consume_group_bare_image_candidate(
            plain, prepared, application=application))
        self.assertEqual(frozen_image_locators(plain, include_recent=True), ())
        self.assertEqual(len(cache.peek("target", "200")), 2)
        recalls.recalled.assert_not_called()

        prepared["group_trigger"] = {"mentioned": True}
        addressed = _StubGroupEvent(sender_id="200", components=[At(qq="100"), Plain("聊聊周末")])
        self.assertFalse(await plugin._consume_group_bare_image_candidate(
            addressed, prepared, application=application))
        self.assertEqual(len(cache.peek("target", "200")), 2)

        addressed.message_obj.message[-1] = Plain("把我刚发的图片转成线稿")
        addressed.set_extra(TURN_INTENT_BUNDLE_EXTRA, TurnIntentBundle(
            source="laya_bundle", scope_kind="group", group_image_reference="recent_image",
            evaluated_heads=("group_image_reference",),
        ))
        self.assertTrue(await plugin._consume_group_bare_image_candidate(
            addressed, prepared, application=application))
        self.assertEqual(frozen_image_locators(addressed, include_recent=True), (latest,))
        self.assertEqual(cache.peek("target", "200"), ())
        recalls.recalled.assert_called_once_with(prepared["context"].scope, "latest", "200")

    async def test_bare_mention_respects_explicit_quote_and_recall(self):
        from tests.test_main_no_reply import ENTRY

        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        cache = plugin._recent_bare_image_cache()
        image = NativeImageLocator(0, "https://example.invalid/latest.png")
        cache.record("target", "200", message_id="latest", locators=(image,))
        recalls = Mock()
        recalls.recalled.side_effect = (True, False)
        application = NS(messages=NS(recalls=recalls))
        prepared = {
            "target_id": "target",
            "context": NS(scope=object()),
            "native_input": NS(principal=NS(native_account_id="200")),
            "group_admission": {"recent_bare_image_id": "latest"},
            "group_trigger": {"mentioned": True, "bare_mention": True},
        }
        quote = _StubGroupEvent(sender_id="200", components=[At(qq="100"), Reply(id="other")])
        self.assertFalse(await plugin._consume_group_bare_image_candidate(
            quote, prepared, application=application))
        recalls.recalled.assert_not_called()

        bare = _StubGroupEvent(sender_id="200", components=[At(qq="100")])
        self.assertFalse(await plugin._consume_group_bare_image_candidate(
            bare, prepared, application=application))
        self.assertEqual(cache.peek("target", "200"), ())

        cache.record("target", "200", message_id="latest", locators=(image,))
        self.assertTrue(await plugin._consume_group_bare_image_candidate(
            bare, prepared, application=application))
        self.assertEqual(frozen_image_locators(bare, include_recent=True), (image,))

    async def test_host_empty_mention_adds_image_only_after_group_authorization(self):
        from astrbot_host.core_reply_mentions import _HOST_EMPTY_MENTION_PROMPTS
        from companion_v2.foundation.outcome import Outcome
        from tests.test_main_no_reply import ENTRY

        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        cache = plugin._recent_bare_image_cache()
        cache.record("target", "200", message_id="latest", locators=(
            NativeImageLocator(0, "https://example.invalid/latest.png"),
        ))
        event = _StubGroupEvent(sender_id="200", components=[At(qq="100")])
        event.message_obj.group_id = "1001"
        event.message_obj.self_id = "100"
        target = NS(target_id="target")
        captured = NS(
            event_id=event.message_obj.message_id, instruction="persona",
            principal=NS(native_account_id="200"),
        )
        plan = NS(context=NS(scope=object()), captured=captured, connection_lease=object())
        application = NS(messages=NS(recalls=NS(recalled=Mock(return_value=False))))
        plugin.staging = NS(
            session=NS(application=application),
            target_for_event=Mock(return_value=target),
            session_topology=NS(reply_enabled=AsyncMock(return_value=True)),
            group_reply_candidate=AsyncMock(return_value=Outcome.success({
                "admitted": True, "trigger_facts": {"mentioned": True},
            })),
            prepare_core_reply_context=AsyncMock(return_value=Outcome.success(plan)),
            authorize_core_reply=AsyncMock(side_effect=(
                Outcome.failed("host_not_claimed", "unavailable"),
                Outcome.success(True),
            )),
        )
        original_prompt = next(iter(_HOST_EMPTY_MENTION_PROMPTS))
        image = NS(content=b"image-data", descriptor=NS(mime_type="image/jpeg"))
        loader_path = f"{ENTRY.__package__}.astrbot_host.core_reply_media.load_native_image"
        with patch.object(ENTRY, "group_event_route", return_value=NS(sender_id="200")), \
                patch(loader_path, AsyncMock(return_value=image)) as load:
            denied = ProviderRequest(prompt=original_prompt, extra_user_content_parts=[])
            await plugin.prepare_companion_core_request(event, denied)
            self.assertEqual(denied.extra_user_content_parts, [])
            self.assertEqual(len(cache.peek("target", "200")), 1)
            load.assert_not_awaited()

            allowed = ProviderRequest(prompt=original_prompt, extra_user_content_parts=[])
            await plugin.prepare_companion_core_request(event, allowed)

        self.assertEqual(len(allowed.extra_user_content_parts), 2)
        self.assertIn("近期附图上下文", allowed.extra_user_content_parts[-1].text)
        load.assert_awaited_once()
        self.assertEqual(cache.peek("target", "200"), ())


class GroupQueueAndDedupTests(unittest.IsolatedAsyncioTestCase):
    async def test_repeated_photo_with_mention_or_changed_caption_is_a_new_turn(self):
        guard = CoreReplyFollowUpGuard(image_ref_dedup_window_seconds=180, host_serializes_media=False)
        image = Image(file="3a5d8385aabbccdd1122334455667788.jpg")
        for index, (target, text, reason) in enumerate((
                ("", "看图", "immediate"), ("300", "看图", "duplicate_image_ref"),
                ("100", "看图", "immediate"), ("", "上面写的是什么？", "immediate"))):
            event = _StubGroupEvent(message_id=str(index + 1), text=text,
                                    components=[image, Plain(text)] + ([At(qq=target)] if target else []))
            event.message_obj.self_id = "100"
            result = await guard.enter(event, event_ref=str(index), channel="group")
            self.assertEqual(result["reason"], reason)
            guard.finish_turn(event)

    async def test_pure_text_quoting_old_image_batches_in_multitarget(self):
        guard = CoreReplyFollowUpGuard(active_runners_getter=lambda: {}, host_serializes_media=False)
        umo = "onebot_qq:GroupMessage:batch-quote"
        ev_active = _StubGroupEvent(umo=umo, sender_id="u1", text="画一张", message_id="m1")
        ev_praise_a = _StubGroupEvent(
            umo=umo,
            sender_id="u2",
            text="太可爱了",
            components=[Reply(id="bot-img-1", chain=[Image(file="bot1.png")]), Plain("太可爱了")],
            message_id="m2",
            extras={TURN_INTENT_BUNDLE_EXTRA: TurnIntentBundle(source="laya_bundle", media_request="none")},
        )
        ev_praise_b = _StubGroupEvent(
            umo=umo,
            sender_id="u3",
            text="帅",
            components=[Reply(id="bot-img-1", chain=[Image(file="bot1.png")]), Plain("帅")],
            message_id="m3",
            extras={TURN_INTENT_BUNDLE_EXTRA: TurnIntentBundle(source="laya_bundle", media_request="none")},
        )
        # event_media_kinds still reports ("reply_image",) for raw callers, while
        # is_blocking_group_media returns False so pure-text praise batches cleanly!
        self.assertEqual(event_media_kinds(ev_praise_a), ("reply_image",))
        self.assertFalse(is_blocking_group_media(ev_praise_a, ("reply_image",)))

        # Explicit media_request="image_edit" or empty text quoting an image stays blocking media.
        ev_cos = _StubGroupEvent(
            umo=umo,
            sender_id="u4",
            text="cos这个",
            components=[Reply(id="ref-1", chain=[Image(file="ref.png")]), Plain("cos这个")],
            message_id="m4",
            extras={TURN_INTENT_BUNDLE_EXTRA: TurnIntentBundle(source="laya_bundle", media_request="image_edit")},
        )
        self.assertTrue(is_blocking_group_media(ev_cos, ("reply_image",)))
        ev_empty_quote = _StubGroupEvent(
            umo=umo,
            sender_id="u5",
            text="",
            components=[Reply(id="ref-2", chain=[Image(file="ref2.png")])],
            message_id="m5",
        )
        self.assertTrue(is_blocking_group_media(ev_empty_quote, ("reply_image",)))

        # Verify actual multi-target batching of ev_praise_a + ev_praise_b behind ev_active.
        out1 = await guard.enter(ev_active, event_ref="e1", channel="group")
        self.assertEqual(out1["reason"], "immediate")
        t_a = asyncio.create_task(guard.enter(ev_praise_a, event_ref="e2", channel="group"))
        t_b = asyncio.create_task(guard.enter(ev_praise_b, event_ref="e3", channel="group"))
        await asyncio.sleep(0.01)
        guard.finish_turn(ev_active)
        out_a, out_b = await asyncio.gather(t_a, t_b)
        self.assertEqual(out_a["reason"], "multitarget_batch")
        self.assertEqual(out_b["reason"], "multitarget_batched")
        self.assertEqual([s["sender_id"] for s in out_a["multitarget_slots"]], ["u2", "u3"])
        guard.finish_turn(ev_praise_a)

    async def test_timeout_release_registers_active_turn_to_prevent_concurrent_collision(self):
        guard = CoreReplyFollowUpGuard(
            wait_timeout_seconds=0.04,
            active_runners_getter=lambda: {},
            host_serializes_media=False,
        )
        umo = "onebot_qq:GroupMessage:timeout-reg"
        ev1 = _StubGroupEvent(umo=umo, sender_id="u1", text="slow", message_id="m1")
        ev2 = _StubGroupEvent(umo=umo, sender_id="u2", text="cos", components=[Image(file="a.png")], message_id="m2")
        ev3 = _StubGroupEvent(umo=umo, sender_id="u3", text="评价一下", message_id="m3")

        ev1_ready = asyncio.Event()
        ev1_release = asyncio.Event()
        ev2_released = asyncio.Event()
        ev2_finish = asyncio.Event()

        async def run1():
            await guard.enter(ev1, event_ref="e1", channel="group")
            ev1_ready.set()
            await ev1_release.wait()
            guard.finish_turn(ev1)

        async def run2():
            out2 = await guard.enter(ev2, event_ref="e2", channel="group")
            self.assertEqual(out2["reason"], "timeout")
            # ev2 MUST be registered as an active turn after timeout release!
            self.assertTrue(guard.has_active_group_turn(ev3))
            ev2_released.set()
            await ev2_finish.wait()
            guard.finish_turn(ev2)

        t1 = asyncio.create_task(run1())
        await ev1_ready.wait()
        t2 = asyncio.create_task(run2())
        await asyncio.wait_for(ev2_released.wait(), timeout=1.0)
        # Release ev1 while ev2 is STILL active; u3 must wait for ev2 instead of colliding!
        ev1_release.set()
        await t1
        t3 = asyncio.create_task(guard.enter(ev3, event_ref="e3", channel="group"))
        await asyncio.sleep(0.015)
        self.assertFalse(t3.done())
        ev2_finish.set()
        await t2
        out3 = await asyncio.wait_for(t3, timeout=1.0)
        self.assertEqual(out3["reason"], "prior_turn_finished")
        guard.finish_turn(ev3)

    async def test_same_speaker_reference_image_sha256_dedup(self):
        now = [1000.0]
        guard = CoreReplyFollowUpGuard(
            image_ref_dedup_window_seconds=180.0,
            clock=lambda: now[0],
            active_runners_getter=lambda: {},
            host_serializes_media=False,
        )
        umo = "onebot_qq:GroupMessage:dedup"
        img_a1 = _StubGroupEvent(
            umo=umo, sender_id="u1", text="cos这个",
            components=[Image(file="3a5d8385aabbccdd1122334455667788.jpg"), Plain("cos这个")],
            message_id="d1",
        )
        img_a2 = _StubGroupEvent(
            umo=umo, sender_id="u1", text="COS这个",
            components=[Image(file="3a5d8385aabbccdd1122334455667788.jpg"), Plain("COS这个")],
            message_id="d2",
        )
        img_other_speaker = _StubGroupEvent(
            umo=umo, sender_id="u2", text="我也cos这个",
            components=[Image(file="3a5d8385aabbccdd1122334455667788.jpg"), Plain("我也cos这个")],
            message_id="d3",
        )
        self.assertEqual(extract_event_image_fingerprints(img_a1), extract_event_image_fingerprints(img_a2))

        out1 = await guard.enter(img_a1, event_ref="d1", channel="group")
        self.assertEqual(out1["reason"], "immediate")
        guard.finish_turn(img_a1)

        # Same speaker resubmitting identical reference image within 180s -> deduplicated!
        now[0] = 1090.0
        out2 = await guard.enter(img_a2, event_ref="d2", channel="group")
        self.assertEqual(out2["reason"], "duplicate_image_ref")
        self.assertTrue(out2.get("duplicate_image_sha256"))

        # Different speaker with same image is NOT blocked!
        out3 = await guard.enter(img_other_speaker, event_ref="d3", channel="group")
        self.assertEqual(out3["reason"], "immediate")
        guard.finish_turn(img_other_speaker)

        # After 180s window expires, same speaker can request again.
        now[0] = 1200.0
        out4 = await guard.enter(img_a2, event_ref="d4", channel="group")
        self.assertEqual(out4["reason"], "immediate")
        guard.finish_turn(img_a2)


class GroupAutoSendQuoteAndScrollDistanceTests(unittest.IsolatedAsyncioTestCase):
    def _prepared(self, *, event_id="8001", speaker="200", settings=None, **extra):
        captured = NativeConversationInput(
            event_id, NS(native_account_id=speaker), None, None, "trigger", None, None, "",
        )
        return {
            "channel": "group",
            "event_id": event_id,
            "native_input": captured,
            "outbound_settings": settings if settings is not None else {},
            **extra,
        }

    def test_adaptive_scroll_distance_and_elapsed_auto_quoting(self):
        tracker = group_scroll_distance_tracker()
        tracker.clear()
        umo = "onebot_qq:GroupMessage:scroll-test"
        seq1 = tracker.observe_message(umo)
        ev = _StubGroupEvent(umo=umo, sender_id="200", text="问一下", message_id="8001")
        ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"outbound_first_text_segment": 0})
        ev.set_extra(GROUP_INBOUND_SEQ_EXTRA, seq1)
        ev.set_extra(GROUP_INBOUND_MONOTONIC_EXTRA, time.monotonic())

        # Scrolled 0 messages and <25s elapsed: short reply with reply_quote_enabled=False is NOT quoted.
        msg = MessageChain(chain=[Plain("好呀")])
        res_near = prepare_core_reply_outbound_message(ev, self._prepared(settings={}), msg)
        self.assertIs(res_near, msg)

        # Two newer messages scroll past -> adaptive auto-quote kicks in automatically!
        tracker.observe_message(umo)
        tracker.observe_message(umo)
        res_scrolled = prepare_core_reply_outbound_message(ev, self._prepared(settings={}), msg)
        self.assertEqual([type(p) for p in res_scrolled.chain], [Reply, Plain])
        self.assertEqual(res_scrolled.chain[0].id, "8001")

        # Policy "never" opts out cleanly.
        res_never = prepare_core_reply_outbound_message(
            ev, self._prepared(settings={"group_auto_quote_policy": "never"}), msg,
        )
        self.assertIs(res_never, msg)

        # Under default "smart_pushed", 30s elapsed with 0 scrolled messages stays unquoted
        # (avoids clutter on adjacent replies), while >=60s or explicit "auto" (25s) quotes.
        tracker.clear()
        seq_new = tracker.observe_message(umo)
        ev.set_extra(GROUP_INBOUND_SEQ_EXTRA, seq_new)
        ev.set_extra(GROUP_INBOUND_MONOTONIC_EXTRA, time.monotonic() - 30.0)
        res_smart_30 = prepare_core_reply_outbound_message(ev, self._prepared(settings={}), msg)
        self.assertIs(res_smart_30, msg)

        res_slow_auto = prepare_core_reply_outbound_message(
            ev, self._prepared(settings={"group_auto_quote_policy": "auto"}), msg,
        )
        self.assertIsInstance(res_slow_auto.chain[0], Reply)
        self.assertEqual(res_slow_auto.chain[0].id, "8001")

        ev.set_extra(GROUP_INBOUND_MONOTONIC_EXTRA, time.monotonic() - 65.0)
        res_smart_65 = prepare_core_reply_outbound_message(ev, self._prepared(settings={}), msg)
        self.assertIsInstance(res_smart_65.chain[0], Reply)
        self.assertEqual(res_smart_65.chain[0].id, "8001")
        tracker.clear()

    async def test_group_auto_send_always_attaches_reply_quote_and_optional_caption(self):
        ev = _StubGroupEvent(umo="onebot_qq:GroupMessage:img-quote", sender_id="200", text="cos这个", message_id="8801")
        prep = self._prepared(event_id="8801", speaker="200", settings={"reply_quote_enabled": False})
        state = {"prepared": prep, "send_attempts": 0, "send_returns": 0, "send_failed": 0, "send_unknown": 0}
        ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, state)

        session = object.__new__(CoreReplyToolSession)
        session.event = ev
        session.state = state
        session.prepared = prep
        session.context = NS(scope=NS(kind=ScopeKind.GROUP, platform="aiocqhttp", native_scope_id="1001"))
        session.application = NS(runtime=object())

        fake_image = NS(descriptor=NS(mime_type="image/png"), content=b"\x89PNG\r\n\x1a\n")
        gate_allow = lambda _ev, chain, source="auto_send": NS(blocked_count=0, notice="", message=chain)

        with patch("companion_v2.conversation.media.output_settings.effective_settings",
                   return_value={"image_delivery_mode": "auto_send", "inspect_generated_image": False}), \
             patch("astrbot_host.core_reply_image_review_gate.enforce_group_image_review_gate",
                   new=AsyncMock(side_effect=gate_allow)), \
             patch("astrbot_host.core_reply.assert_core_reply_connection"), \
             patch("astrbot_host.core_reply_tools.native_image_data", return_value="iVBORw0KGgo="):
            # 1) Plain auto_send without caption STILL attaches Reply(id="8801")!
            out_raw = await session._maybe_auto_send_generated_images(
                "image.edit", "call-1", {"state": "succeeded"}, (fake_image,),
            )
            parsed = json.loads(out_raw)
            self.assertTrue(parsed["delivered"])
            self.assertEqual(len(ev.sent), 1)
            self.assertEqual([type(c) for c in ev.sent[0].chain], [Reply, Image])
            self.assertEqual(ev.sent[0].chain[0].id, "8801")

            # 2) Auto_send WITH hitchhiked caption delivers [Reply(id), Plain, Image] (or Image+Plain) in one bubble!
            ev.sent.clear()
            out_cap = await session._maybe_auto_send_generated_images(
                "image.edit", "call-2", {"state": "succeeded"}, (fake_image,), caption="拿去吧，这套还挺合身。",
            )
            parsed_cap = json.loads(out_cap)
            self.assertTrue(parsed_cap["delivered"])
            self.assertTrue(parsed_cap["caption_delivered"])
            self.assertEqual(len(ev.sent), 1)
            self.assertIsInstance(ev.sent[0].chain[0], Reply)
            self.assertEqual(ev.sent[0].chain[0].id, "8801")
            self.assertTrue(any(isinstance(c, Image) for c in ev.sent[0].chain))
            self.assertTrue(any(isinstance(c, Plain) and "挺合身" in c.text for c in ev.sent[0].chain))

            # 3) Bundled image+text mode stashes image and attaches it to the first visible text message!
            ev.sent.clear()
        with patch("companion_v2.conversation.media.output_settings.effective_settings",
                   return_value={"image_delivery_mode": "auto_send", "image_bundle_with_first_text": True}), \
             patch("astrbot_host.core_reply_image_review_gate.enforce_group_image_review_gate",
                   new=AsyncMock(side_effect=gate_allow)), \
             patch("astrbot_host.core_reply_tools.native_image_data", return_value="iVBORw0KGgo="):
            out_bundle = await session._maybe_auto_send_generated_images(
                "image.edit", "call-3", {"state": "succeeded"}, (fake_image,),
            )
            parsed_bundle = json.loads(out_bundle)
            self.assertTrue(parsed_bundle["bundled_with_first_text"])
            self.assertEqual(ev.sent, [])
            bundled = prepare_core_reply_outbound_message(
                ev, self._prepared(event_id="8801", settings={"reply_quote_enabled": True}),
                MessageChain(chain=[Plain("画好了！")]),
            )
            self.assertIsInstance(bundled.chain[0], Reply)
            self.assertTrue(any(isinstance(c, Image) for c in bundled.chain))
            self.assertTrue(any(isinstance(c, Plain) and c.text == "画好了！" for c in bundled.chain))

    def test_image_tool_schema_exposes_optional_caption_parameter(self):
        offered = NS(spec=NS(
            action="image.edit",
            description="edit",
            parameters_json=json.dumps({"type": "object", "properties": {"prompt": {"type": "string"}}, "required": ["prompt"]}),
        ))
        fake_session = NS(application=NS(native_tool_port=None), _image_tool_values=None)
        _name, _desc, params, _guided = CoreReplyFunctionTool._resolved_schema(fake_session, offered)
        self.assertIn("caption", params["properties"])
        self.assertEqual(params["properties"]["caption"]["type"], "string")


class EventLoopStallWatchdogTests(unittest.IsolatedAsyncioTestCase):
    async def test_detects_blocking_stall_and_stops_cleanly(self):
        stalls = []
        watchdog = EventLoopStallWatchdog(
            name="test-loop",
            check_interval_seconds=0.02,
            stall_threshold_seconds=0.05,
            min_log_interval_seconds=0.0,
            startup_grace_seconds=0.0,
            on_stall=stalls.append,
        )
        self.assertTrue(watchdog.start())
        self.assertFalse(watchdog.start())  # idempotent
        await asyncio.sleep(0.03)
        # Simulate a synchronous blocking stall on the event loop thread.
        time.sleep(0.12)
        await asyncio.sleep(0.05)
        await watchdog.stop()
        self.assertFalse(watchdog.running)
        self.assertGreaterEqual(len(stalls), 1)
        snap = watchdog.snapshot()
        self.assertGreaterEqual(snap["stall_count"], 1)
        self.assertGreaterEqual(snap["max_lag_ms"], 50)

    async def test_startup_grace_window_suppresses_cold_boot_warnings_and_alerts_after_warmup(self):
        default_wd = EventLoopStallWatchdog(name="default-grace")
        self.assertEqual(default_wd.snapshot()["startup_grace_ms"], 20000)
        with self.assertRaises(ValueError):
            EventLoopStallWatchdog(startup_grace_seconds=-1.0)

        stalls = []
        now = [100.0]
        watchdog = EventLoopStallWatchdog(
            name="grace-loop",
            check_interval_seconds=0.01,
            stall_threshold_seconds=0.05,
            min_log_interval_seconds=0.0,
            startup_grace_seconds=15.0,
            on_stall=stalls.append,
            clock=lambda: now[0],
        )
        # Simulate ticks inside the 15s cold-boot grace window: zero WARNING, counted as startup_grace_stalls.
        real_sleep = asyncio.sleep
        step = [0]

        async def _fake_sleep(_interval):
            step[0] += 1
            if step[0] == 1:
                now[0] += 0.25  # +0.24s lag while elapsed=0.25s < 15.0s -> suppressed
            elif step[0] == 2:
                now[0] = 116.0  # advance past 15s warmup grace with large lag -> warns!
            else:
                watchdog._stopping = True
            await real_sleep(0)

        with patch("astrbot_host.event_loop_watchdog.asyncio.sleep", side_effect=_fake_sleep):
            with self.assertLogs("astrbot_host.event_loop_watchdog", level="WARNING") as captured:
                self.assertTrue(watchdog.start())
                while watchdog.running:
                    await real_sleep(0.005)
                await watchdog.stop()

        self.assertEqual(len(captured.records), 1)
        self.assertIn("事件循环卡顿告警", captured.records[0].getMessage())
        self.assertEqual(len(stalls), 1)
        snap = watchdog.snapshot()
        self.assertEqual(snap["startup_grace_stalls"], 1)
        self.assertEqual(snap["stall_count"], 1)


if __name__ == "__main__":
    unittest.main()
