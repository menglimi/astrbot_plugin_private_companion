"""The Bilibili Companion's Watch report against a running private host."""

import asyncio
from datetime import timedelta
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from tests.multi_host_support import MultiFixture, multi_config
from tests.test_memory_linkage import FakeModule, FakeStar, RecordingBridge
from tests.test_qzone_life_publish import _patch_role_config
from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_perception import inject_core_reply_perception_context
from astrbot_host.external_activity import _private_origin
from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
from astrbot_host.management_identity import dashboard_operator
from companion_v2.configuration.management import DiaryAndRestManagement
from companion_v2.execution.models import TaskError
from companion_v2.foundation.refs import RoleOwnerRef, ScopeKind, ScopeRef
from companion_v2.memory.activity_receipts import RoleReceiptReader
from companion_v2.proactive.events import answered_in_chat
from companion_v2.role_work.life.management import RoleLifeManagement
from companion_v2.role_work.models import RoleActivityState
from companion_v2.role_profile.configuration import GROUP, OWNER, target_for
from companion_v2.role_work.journal import JournalContext, JournalKey, JournalKind, MaterialKind


META = {"bvid": "BV1xx411c7mD", "page": 2, "title": "雨声采样", "uploader": "小溪",
        "uploader_mid": 123, "duration": 86, "tags": ["音乐"], "source": "chat",
        "url": "https://www.bilibili.com/video/BV1xx411c7mD?p=2"}
ORIGIN = "qq-main:FriendMessage:200"
NOTES = "最后八秒只剩雨声。"
VERDICT = {"reaction": "我想把最后那段雨声留给下个晴天。", "like": True, "favorite": True, "follow": False}


class VideoWatchTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    def make_controller(self, config=None):
        config = multi_config()
        config["multi_host"]["targets"] = config["multi_host"]["targets"][:1]
        config["multi_host"]["personas"] = config["multi_host"]["personas"][:2]
        return super().make_controller(config)

    async def asyncSetUp(self):
        self.app = await self.start_host()
        session = self.controller.session
        self.context, _ = await session.synchronize(session.settings.target("first"))
        self.life_manager = RoleLifeManagement(self.app, self.context)
        self.operator = dashboard_operator(self.controller.runtime, "admin", at=self.clock.now())
        self.configure_life(True)
        self.api = UnifiedCompanionExtensionAPI(self.controller)
        self.chat = AsyncMock(return_value=NS(completion_text=json.dumps(VERDICT, ensure_ascii=False)))
        provider_patch = patch.object(self.native.provider, "text_chat", self.chat)
        provider_patch.start()
        self.addCleanup(provider_patch.stop)

    def configure_life(self, enabled):
        status = self.life_manager.status(self.operator)
        self.life_manager.configure(self.operator, {"changes": {"enabled": enabled},
            "edit_token": status["edit_token"], "operation_key": f"watch-life-{enabled}"})

    async def test_unknown_group_and_missing_chat_origins_do_not_start_a_watch(self):
        for origin in (None, "qq-main:GroupMessage:200", "qq-main:FriendMessage:201"):
            with self.subTest(origin=origin), self.assertRaises(TaskError):
                await self.api.react(NOTES, META, unified_msg_origin=origin)
        self.chat.assert_not_awaited()
        self.assertEqual(self.app.role_life.activities_for_role(self.life_manager.owner), ())

    async def test_revoking_role_life_while_model_runs_prevents_recording_and_push(self):
        async def revoke(**kwargs):
            self.configure_life(False)
            return NS(completion_text=json.dumps({**VERDICT, "creator_weight": 1.0}))

        self.chat.side_effect = revoke
        bridge = RecordingBridge()
        with patch.object(self.native, "get_all_stars", return_value=[FakeStar(FakeModule(bridge))], create=True):
            with self.assertRaises(TaskError):
                await self.api.react(NOTES, META, unified_msg_origin=ORIGIN)
            with self.assertRaises(TaskError):
                await self.api.react(NOTES, META, unified_msg_origin=ORIGIN)
        self.chat.assert_awaited_once()
        self.assertEqual(bridge.calls, [])
        self.assertFalse(any(item.evidence_count for item in self.app.role_interests.list(self.context, self.clock.now())))
        self.assertEqual(self.app.role_life.activities_for_role(self.life_manager.owner), ())

    async def test_native_chat_knows_her_own_interests_while_memory_companion_owns_memory(self):
        plugin = object()
        self.native.get_all_stars = lambda: [NS(star_cls=plugin, activated=True)]
        self.api.register_memory_provider("memory_companion", plugin=plugin, read=AsyncMock(),
                                          handles_model_memory=True)
        self.addCleanup(self.api.close_memory_providers)
        self.assertEqual(self.app.memory.context.ownership()["owner"], "external")
        self.chat.return_value = NS(completion_text=json.dumps({
            **VERDICT, "topics": [{"name": "声音采样", "weight": 0.9}], "creator_weight": 0.8}))
        await self.api.react(NOTES, META, unified_msg_origin=ORIGIN)
        for identifier in ("chat-one", "chat-two"):
            event = self.event(identifier=identifier, text="最近喜欢什么？")
            prepared = (await self.controller.prepare_core_reply(event)).unwrap()
            await prepared["native_source_future"]
            event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prepared})
            request = NS(system_prompt="", prompt="最近喜欢什么？", contexts=[], extra_user_content_parts=[])
            await inject_core_reply_perception_context(event, request)
            background = request.extra_user_content_parts[-1].text
            for interest in ("日本ACGN", "VTuber", "内容创作者", "编程", "声音采样", META["uploader"]):
                self.assertIn(interest, background)
            self.assertNotIn(NOTES, background)

    async def test_configured_seeds_belong_to_one_role_and_age_even_after_reopening(self):
        at = self.clock.now()
        store = self.app.role_interests
        original = store.list(self.context, at)
        self.assertTrue(all(item.state == "active" for item in original))
        self.clock.advance(timedelta(weeks=1))
        editor = DiaryAndRestManagement(self.app, self.context)
        operator = dashboard_operator(self.controller.runtime, "admin", at=self.clock.now())
        status = editor.status(operator).unwrap()
        self.assertEqual(status["fields"]["interest_seeds"]["write_layer"], "role")
        seeds = "编程\n天文\ncreator:小溪"
        editor.configure(operator, {"changes": {"interest_seeds": seeds},
            "edit_token": status["edit_token"], "operation_key": "seed-topics"}).unwrap()
        self.assertEqual(editor.status(operator).unwrap()["settings"]["interest_seeds"], seeds)
        current = {item.name: item for item in store.list(self.context, self.clock.now())}
        self.assertEqual(set(current), {"编程", "天文", "小溪"})
        self.assertEqual((current["小溪"].kind, current["小溪"].state), ("creator", "active"))
        self.assertAlmostEqual(current["编程"].weight, 0.54)
        self.assertEqual(current["编程"].last_evidence, at)
        self.assertEqual((current["天文"].state, current["天文"].last_evidence), ("active", self.clock.now()))
        self.window_personas["qq-main:FriendMessage:200"] = "second"
        self.native.selections["qq-main"] = "second"
        session = self.controller.session
        other, _ = await session.synchronize(session.settings.target("first"))
        self.assertEqual({item.name for item in store.list(other, self.clock.now())},
                         {"日本ACGN", "VTuber", "内容创作者", "编程"})
        self.clock.advance(timedelta(days=30))
        from companion_v2.role_work.interests import RoleInterests
        reopened = RoleInterests(self.controller.runtime)
        aged = reopened.list(self.context, self.clock.now())
        self.assertEqual({item.state for item in aged}, {"fading"})
        self.assertEqual(reopened.context_block(self.context, self.clock.now()), "")

    async def test_reaction_uses_selected_role_voice_and_neutral_video_material(self):
        at = self.clock.now()
        _patch_role_config(self.app, dashboard_operator(self.controller.runtime, "admin", at=at),
            target_for(self.context), GROUP, OWNER, {GROUP + ".speech_style": "用声音的细节讲心情"},
            at=at, key="watch-voice")
        reply = await self.api.react(NOTES, META, unified_msg_origin=ORIGIN)
        self.assertEqual(reply, VERDICT)
        sent = self.chat.await_args.kwargs
        self.assertIn("用声音的细节讲心情", sent["system_prompt"])
        self.assertNotIn(ORIGIN, sent["prompt"])
        for value in (NOTES, META["title"], META["uploader"]):
            self.assertIn(value, sent["prompt"])
            self.assertNotIn(value, sent["system_prompt"])

    async def test_reports_for_one_part_replay_one_completed_watch_and_its_verdict(self):
        concurrent = await asyncio.gather(self.api.react(NOTES, META, unified_msg_origin=ORIGIN), self.api.react(NOTES, META, unified_msg_origin=ORIGIN))
        self.assertEqual(concurrent, [VERDICT, VERDICT])
        reopened = UnifiedCompanionExtensionAPI(self.controller)
        replay = await reopened.react("另一份笔记", {**META, "source": "browse"})
        self.assertEqual(replay, VERDICT)
        self.chat.assert_awaited_once()
        await reopened.react(NOTES, {**META, "page": 3}, unified_msg_origin=ORIGIN)
        owner = RoleOwnerRef(self.context.scope.installation_id, self.context.scope.bot_id,
                             self.context.role_binding.role.subject_id)
        watches = self.app.role_life.activities_for_role(owner, state=RoleActivityState.COMPLETED)
        self.assertEqual(len(watches), 2)
        for activity in watches:
            self.assertEqual(activity.work.kind, "video_watch")
            self.assertEqual(activity.scope, self.context.scope)
            self.assertEqual(activity.checkpoint, VERDICT["reaction"])
            self.assertIn(META["title"], activity.description)

    async def test_a_reaction_given_to_the_chat_marks_the_watch_answered_there(self):
        await self.api.react(NOTES, META, unified_msg_origin=ORIGIN)
        await self.api.react(NOTES, {**META, "page": 3, "source": "browse"})
        owner = RoleOwnerRef(self.context.scope.installation_id, self.context.scope.bot_id,
                             self.context.role_binding.role.subject_id)

        def answered():
            watches = self.app.role_life.activities_for_role(owner, state=RoleActivityState.COMPLETED)
            return {activity.work.request_id: answered_in_chat(self.app.runtime, activity.activity_id)
                    for activity in watches}

        self.assertEqual(answered(), {"BV1xx411c7mD:p2": True, "BV1xx411c7mD:p3": False})
        with patch("astrbot_host.external_activity.push_memory", AsyncMock(side_effect=asyncio.CancelledError)):
            with self.assertRaises(asyncio.CancelledError):  # the chat never got this replay
                await self.api.react(NOTES, {**META, "page": 3}, unified_msg_origin=ORIGIN)
        self.assertEqual(answered(), {"BV1xx411c7mD:p2": True, "BV1xx411c7mD:p3": False})
        await self.api.react(NOTES, {**META, "page": 3}, unified_msg_origin=ORIGIN)  # replays the Browse Watch
        self.assertEqual(answered(), {"BV1xx411c7mD:p2": True, "BV1xx411c7mD:p3": True})

    async def test_distinct_watches_strengthen_only_reaction_topics_and_the_actual_creator(self):
        def verdict(topic_weight):
            return NS(completion_text=json.dumps({
                **VERDICT, "topics": [{"name": "雨声采样", "weight": topic_weight},
                                      {"name": " 雨声采样 ", "weight": 0.1}],
                "creator_weight": 0.7,
            }))

        def interests():
            return {(item.kind, item.name): item for item in
                    self.app.role_interests.list(self.context, self.clock.now())}

        self.chat.return_value = verdict(0.8)
        await self.api.react(NOTES, META, unified_msg_origin=ORIGIN)
        reopened = UnifiedCompanionExtensionAPI(self.controller)
        self.assertEqual(await reopened.react("另一份笔记", META, unified_msg_origin=ORIGIN), VERDICT)
        first = interests()
        topic, creator = first["topic", "雨声采样"], first["creator", "小溪"]
        self.assertEqual((topic.state, topic.evidence_count, topic.weight), ("trial", 1, 0.8))
        self.assertEqual((creator.state, creator.evidence_count), ("trial", 1))
        self.assertNotIn(("topic", "音乐"), first)
        self.assertEqual(topic.last_evidence, self.clock.now())
        self.clock.advance(timedelta(weeks=1))
        self.assertAlmostEqual(interests()["topic", "雨声采样"].weight, 0.72)
        self.chat.return_value = verdict(0.2)
        await self.api.react(NOTES, {**META, "page": 3}, unified_msg_origin=ORIGIN)
        second = interests()["topic", "雨声采样"]
        self.assertAlmostEqual(second.weight, 0.72)
        self.assertEqual((second.evidence_count, second.state), (2, "trial"))
        self.chat.return_value = verdict(0.95)
        await self.api.react(NOTES, {**META, "page": 4, "title": "新雨声", "uploader": "溪流",
                                     "uploader_mid": "123"}, unified_msg_origin=ORIGIN)
        result = interests()
        third = result["topic", "雨声采样"]
        self.assertEqual((third.evidence_count, third.state, third.weight), (3, "active", 0.95))
        creator = result["creator", "溪流"]
        self.assertEqual((creator.uploader_mid, creator.evidence_count, creator.state), (123, 3, "active"))
        self.assertNotIn(("creator", "小溪"), result)
        snapshot = self.app.role_interests.capture(self.context, self.clock.now())
        self.assertIn(["creator", "溪流"], snapshot["items"])
        self.clock.advance(timedelta(days=30))
        self.assertEqual(interests()["topic", "雨声采样"].state, "fading")

    async def test_legacy_creator_seed_and_evidence_adopt_a_mid_only_within_the_role(self):
        at = self.clock.now()
        store = self.app.role_interests
        editor = DiaryAndRestManagement(self.app, self.context)
        status = editor.status(self.operator).unwrap()
        editor.configure(self.operator, {"changes": {"interest_seeds": "creator:小溪"},
            "edit_token": status["edit_token"], "operation_key": "creator-seed"}).unwrap()
        seed, = store.list(self.context, at)
        self.assertEqual((seed.name, seed.evidence_count, seed.state), ("小溪", 0, "active"))

        # Restore the v1 JSON shape from before MIDs were persisted.
        with self.controller.runtime.transaction() as connection:
            row, = connection.execute(
                "SELECT key, value FROM runtime_metadata WHERE key LIKE 'role.interests.v1:%'")
            saved = json.loads(row["value"])
            saved["items"][0].pop("uploader_mid")
            saved["items"][0].pop("ambiguous_creator")
            saved["items"][0]["evidence_count"] = 1
            connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ?", (json.dumps(saved), row["key"]))

        self.chat.return_value = NS(completion_text=json.dumps({**VERDICT, "creator_weight": 0.5}))
        await self.api.react(NOTES, META, unified_msg_origin=ORIGIN)
        report = dict(META, page=3)
        del report["uploader_mid"]
        await self.api.react(NOTES, report, unified_msg_origin=ORIGIN)
        creator, = store.list(self.context, at)
        self.assertEqual((creator.uploader_mid, creator.state, creator.evidence_count, creator.weight),
                         (123, "active", 3, 0.6))

        self.window_personas[ORIGIN] = "second"
        self.native.selections["qq-main"] = "second"
        session = self.controller.session
        other, _ = await session.synchronize(session.settings.target("first"))
        store.apply_reaction(other, {"creator_weight": 1}, uploader="小溪", uploader_mid=123, at=at)
        other_creator, = [item for item in store.list(other, at) if item.kind == "creator"]
        self.assertEqual((other_creator.state, other_creator.evidence_count), ("trial", 1))
        self.assertEqual(store.list(self.context, at), [creator])

    async def test_same_named_mids_keep_separate_counts_with_ambiguous_name_only_evidence(self):
        self.chat.return_value = NS(completion_text=json.dumps({**VERDICT, "creator_weight": 0.8}))
        for page, mid in enumerate((123, 456, None, 456, False), start=1):
            await self.api.react(NOTES, {**META, "page": page, "uploader_mid": mid}, unified_msg_origin=ORIGIN)
        creators = [item for item in self.app.role_interests.list(self.context, self.clock.now())
                    if item.kind == "creator"]
        self.assertEqual({item.name for item in creators}, {"小溪"})
        self.assertEqual({item.uploader_mid: item.evidence_count for item in creators}, {123: 1, 456: 2, None: 2})
        await self.api.react(NOTES, {**META, "page": 6, "uploader": "溪流"}, unified_msg_origin=ORIGIN)
        await self.api.react(NOTES, {**META, "page": 7, "uploader_mid": 456}, unified_msg_origin=ORIGIN)
        counts = {item.uploader_mid: item.evidence_count for item in
                  self.app.role_interests.list(self.context, self.clock.now()) if item.kind == "creator"}
        self.assertEqual(counts, {123: 2, 456: 3, None: 2})

    async def test_two_facades_only_apply_the_winning_reaction(self):
        other = UnifiedCompanionExtensionAPI(self.controller)
        generating, release = asyncio.Event(), asyncio.Event()

        async def generate(**kwargs):
            if not generating.is_set():
                generating.set()
                await release.wait()
                name = "losing topic"
            else:
                name = "winning topic"
            return NS(completion_text=json.dumps({**VERDICT, "reaction": name,
                "topics": [{"name": name, "weight": 0.8}], "creator_weight": 0.7}))

        self.chat.side_effect = generate
        first = asyncio.create_task(self.api.react(NOTES, META, unified_msg_origin=ORIGIN))
        try:
            await asyncio.wait_for(generating.wait(), timeout=5)
            winner = await other.react(NOTES, META, unified_msg_origin=ORIGIN)
        finally:
            release.set()
            replay = await first
        self.assertEqual(self.chat.await_count, 2)
        self.assertEqual(replay, winner)
        self.assertEqual(winner["reaction"], "winning topic")
        counts = {item.name: item.evidence_count for item in
                  self.app.role_interests.list(self.context, self.clock.now()) if item.evidence_count}
        self.assertEqual(counts, {"winning topic": 1, META["uploader"]: 1})

    async def test_a_restart_replays_the_watch_without_recounting_its_topic(self):
        topics = [{"name": "Field Recording", "weight": 0.8}, {"name": "field   recording", "weight": 0.2},
                  {"name": "伪证据", "weight": True}, {"name": "超范围", "weight": 2}]
        self.chat.return_value = NS(completion_text=json.dumps(
            {**VERDICT, "topics": topics, "creator_weight": 0, "creator": "假作者"}))
        await self.api.react(NOTES, META, unified_msg_origin=ORIGIN)
        await self.controller.terminate()
        self.controller = self.make_controller()
        (await self.controller.load_existing()).unwrap()
        (await self.controller.start()).unwrap()
        session = self.controller.session
        await session.account_recovery.refresh(wait=True)
        restored_context, _ = await session.synchronize(session.settings.target("first"))
        restarted = UnifiedCompanionExtensionAPI(self.controller)
        self.assertEqual(await restarted.react("重启后重试", META, unified_msg_origin=ORIGIN), VERDICT)
        items = session.application.role_interests.list(restored_context, self.clock.now())
        learned = [(item.kind, item.name, item.weight, item.evidence_count) for item in items if item.evidence_count]
        self.assertEqual(learned, [("topic", "Field Recording", 0.8, 1)])
        self.chat.assert_awaited_once()

    async def test_weak_and_stale_topics_leave_the_role_at_the_cap(self):
        # Forty-two topics from seven Watches. The first six age for two weeks.
        for page in range(7):
            if page == 1:
                self.clock.advance(timedelta(weeks=2))
            topics = [{"name": f"关注{page}-{index}", "weight": 0.01 if index == 0 else 0.9}
                      for index in range(6)]
            self.chat.return_value = NS(completion_text=json.dumps({**VERDICT, "topics": topics}))
            await self.api.react(NOTES, {**META, "page": page + 1}, unified_msg_origin=ORIGIN)
        interests = self.app.role_interests.list(self.context, self.clock.now())
        names = {item.name for item in interests}
        self.assertEqual(len(names), 40)
        self.assertNotIn("关注0-0", names)
        self.assertIn("关注0-1", names)
        self.assertIn("关注6-5", names)

    async def test_an_interrupted_evidence_write_rolls_back_the_watch_and_can_be_retried(self):
        store = self.app.role_interests
        self.chat.return_value = NS(completion_text=json.dumps({
            **VERDICT, "topics": [{"name": "环境声音", "weight": 0.8}]}))
        apply_reaction = store.apply_reaction

        def interrupted(*args, **kwargs):
            apply_reaction(*args, **kwargs)
            raise OSError("simulated write failure")

        with patch.object(store, "apply_reaction", side_effect=interrupted):
            with self.assertRaises(OSError):
                await self.api.react(NOTES, META, unified_msg_origin=ORIGIN)
        self.assertNotIn("环境声音", {item.name for item in store.list(self.context, self.clock.now())})
        owner = RoleOwnerRef(self.context.scope.installation_id, self.context.scope.bot_id,
                             self.context.role_binding.role.subject_id)
        self.assertEqual(self.app.role_life.activities_for_role(owner, state=RoleActivityState.COMPLETED), ())
        for _ in range(2):
            self.assertEqual(await self.api.react(NOTES, META, unified_msg_origin=ORIGIN), VERDICT)
        topic, = [item for item in store.list(self.context, self.clock.now()) if item.name == "环境声音"]
        self.assertEqual(topic.evidence_count, 1)
        self.assertEqual(self.chat.await_count, 2)

    async def test_role_life_history_shows_the_watch_reaction_as_her_reflection(self):
        await self.api.react(NOTES, META, unified_msg_origin=ORIGIN)
        history = RoleLifeManagement(self.app, self.context).status(
            dashboard_operator(self.controller.runtime, "admin", at=self.clock.now()))
        watch, = [row for row in history["activities"] if row["kind"] == "video_watch"]
        self.assertEqual(watch["reflection"], VERDICT["reaction"])
        receipt = RoleReceiptReader(self.app.life_context).read(self.context, "activity",
            watch["activity_id"] + ":completed", self.clock.now())
        self.assertIn("观看后的主观感想（不作为用户事实）：" + VERDICT["reaction"], receipt.text)
        self.assertNotIn("进度说明", receipt.text)
        candidates = self.app.life_context.candidates(self.context, self.clock.now())
        material = next(item for variant in candidates.variants for item in variant
                        if item.reference.get("activity_id") == watch["activity_id"])
        self.assertEqual(json.loads(material.payload)["subjective_reflection"], VERDICT["reaction"])
        owner = RoleOwnerRef(self.context.scope.installation_id, self.context.scope.bot_id,
                             self.context.role_binding.role.subject_id)
        diary = self.app.journal_material_producer.for_day(JournalContext(
            JournalKey(owner, JournalKind.DIARY, self.clock.now().date().isoformat()), self.context.scope, "UTC"))
        action, = [item for item in diary.materials if item.kind is MaterialKind.ACTION]
        reflection, = [item for item in diary.materials if item.kind is MaterialKind.REFLECTION]
        self.assertNotIn(VERDICT["reaction"], action.text)
        self.assertEqual(reflection.text, "观看后的主观感想（不是视频事实或用户经历）：" + VERDICT["reaction"])
        self.assertEqual(reflection.activity, action.activity)

    async def test_queued_report_cannot_move_to_a_new_persona_while_waiting_for_the_model(self):
        entered, release = asyncio.Event(), asyncio.Event()

        async def delayed(**kwargs):
            entered.set()
            await release.wait()
            return NS(completion_text=json.dumps(VERDICT))

        self.chat.side_effect = delayed
        first = asyncio.create_task(self.api.react(NOTES, META, unified_msg_origin=ORIGIN))
        await asyncio.wait_for(entered.wait(), timeout=5)
        queued = asyncio.create_task(self.api.react(NOTES, {**META, "page": 3}, unified_msg_origin=ORIGIN))
        await asyncio.sleep(0)
        try:
            self.window_personas["qq-main:FriendMessage:200"] = "second"
            self.native.selections["qq-main"] = "second"
            session = self.controller.session
            context, instruction = await session.synchronize(session.settings.target("first"))
            self.app.life_runtime.bind(context, instruction, guard=session.bridge.verify_role)
        finally:
            release.set()
        outcomes = await asyncio.gather(first, queued, return_exceptions=True)
        self.assertTrue(all(isinstance(result, TaskError) for result in outcomes), outcomes)
        self.chat.assert_awaited_once()

    async def test_watch_notes_limit_and_normalized_title(self):
        with self.assertRaises(TaskError):
            await self.api.react("x" * 65537, META, unified_msg_origin=ORIGIN)
        self.chat.assert_not_awaited()
        for page, title, expected in ((1, " a \n" * 150, ("a " * 100).strip()), (2, None, META["bvid"])):
            await self.api.react(NOTES, {**META, "page": page, "title": title}, unified_msg_origin=ORIGIN)
            watches = self.app.role_life.activities_for_role(self.life_manager.owner)
            self.assertIn(f"看完了《{expected}》第 {page} P", [watch.description for watch in watches])

    async def test_only_a_complete_verdict_records_a_watch_and_reaches_memory(self):
        bridge = RecordingBridge()
        malformed = [
            {**VERDICT, "reaction": "  "},
            {"reaction": "OK", "like": True},
            {**VERDICT, "like": "true", "follow": 1},
        ]
        self.chat.side_effect = [NS(completion_text=json.dumps(reply)) for reply in [*malformed, VERDICT]]
        with patch.object(self.native, "get_all_stars", return_value=[FakeStar(FakeModule(bridge))], create=True):
            for reply in malformed:
                with self.subTest(reply=reply), self.assertRaises(TaskError) as raised:
                    await self.api.react(NOTES, META, unified_msg_origin=ORIGIN)
                self.assertEqual(raised.exception.code, "video_watch_reaction_invalid")
                self.assertEqual(self.app.role_life.activities_for_role(self.life_manager.owner), ())
                self.assertEqual(bridge.calls, [])
            self.assertEqual(await self.api.react(NOTES, META, unified_msg_origin=ORIGIN), VERDICT)
            self.assertIn(VERDICT["reaction"], bridge.only("record_persona_life")["content"])

    async def test_invalid_or_timed_out_model_response_leaves_watch_unrecorded(self):
        cases = (
            (NS(completion_text='{"result":{"reaction":"OK","like":true}'), "video_watch_reaction_invalid"),
            (NS(completion_text="[]"), "video_watch_reaction_invalid"),
            (NS(completion_text="plain text"), "video_watch_reaction_invalid"),
            (NS(role="tool", completion_text=json.dumps(VERDICT)), "video_watch_reaction_invalid"),
            (NS(tools_call_name=["tool"], completion_text=json.dumps(VERDICT)), "video_watch_reaction_invalid"),
            (asyncio.TimeoutError(), "external_activity_model_timeout"),
        )
        self.chat.side_effect = [result for result, _ in cases]
        for _, code in cases:
            with self.subTest(code=code), self.assertRaises(TaskError) as raised:
                await self.api.react(NOTES, META, unified_msg_origin=ORIGIN)
            self.assertEqual(raised.exception.code, code)
        self.assertEqual(self.app.role_life.activities_for_role(self.life_manager.owner), ())

    async def _react_after(self, model_seconds):
        """React while one second of model time and of the limit each take a millisecond."""
        limits, real_wait_for = [], asyncio.wait_for

        async def slow_reply(**kwargs):
            await asyncio.sleep(model_seconds / 1000)
            return NS(completion_text=json.dumps(VERDICT, ensure_ascii=False))

        async def scaled_wait_for(awaitable, timeout=None):
            if getattr(awaitable, "cr_code", None) is not slow_reply.__code__:
                return await real_wait_for(awaitable, timeout)
            limits.append(timeout)
            return await real_wait_for(awaitable, timeout / 1000)

        with patch.object(self.native.provider, "text_chat", slow_reply), \
                patch("astrbot_host.external_activity.asyncio.wait_for", scaled_wait_for):
            try:
                return await self.api.react(NOTES, META, unified_msg_origin=ORIGIN), limits
            except TaskError as error:
                return error, limits

    async def test_a_reaction_slower_than_a_minute_still_records_the_watch(self):
        reply, limits = await self._react_after(90)
        self.assertEqual((reply, limits), (VERDICT, [180]))
        watches = self.app.role_life.activities_for_role(self.life_manager.owner)
        self.assertEqual([watch.checkpoint for watch in watches], [VERDICT["reaction"]])

    async def test_a_reaction_past_the_configured_limit_fails_with_the_timeout_code(self):
        self.controller.config.setdefault("runtime", {})["watch_reaction_timeout_seconds"] = 60
        error, limits = await self._react_after(90)
        self.assertEqual((error.code, limits), ("external_activity_model_timeout", [60]))
        self.assertEqual(self.app.role_life.activities_for_role(self.life_manager.owner), ())

    async def test_memory_companion_receives_one_bot_self_experience_after_completion(self):
        bridge = RecordingBridge(fail=("record_persona_life",))
        with patch.object(self.native, "get_all_stars", return_value=[FakeStar(FakeModule(bridge))], create=True):
            self.assertEqual(await self.api.react(NOTES, META, unified_msg_origin=ORIGIN), VERDICT)
            first = bridge.only("record_persona_life")
        recovered = RecordingBridge()
        with patch.object(self.native, "get_all_stars", return_value=[FakeStar(FakeModule(recovered))], create=True):
            self.assertEqual(await self.api.react(NOTES, META, unified_msg_origin=ORIGIN), VERDICT)
        record = recovered.only("record_persona_life")
        self.assertEqual(record, first)
        self.chat.assert_awaited_once()
        self.assertIn(META["title"], record["content"])
        self.assertIn(VERDICT["reaction"], record["content"])
        self.assertNotIn(NOTES, record["content"])
        fields = record["kwargs"]
        self.assertEqual(fields["visibility"], "bot_self")
        self.assertEqual(fields["metadata"]["role_id"], self.context.role_binding.role.subject_id)
        self.assertEqual(fields["metadata"]["event_type"], "video_watch")
        self.assertNotIn("object", fields)


class AmbiguousVideoWatchTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    async def test_an_unaddressed_watch_cannot_select_between_two_role_owners(self):
        await self.start_host()
        api = UnifiedCompanionExtensionAPI(self.controller)
        with patch.object(self.native.provider, "text_chat", new_callable=AsyncMock) as chat:
            with self.assertRaises(TaskError) as error:
                await api.react(NOTES, {**META, "source": "browse"})
            self.assertEqual(error.exception.code, "external_activity_owner_unavailable")
            chat.assert_not_awaited()


class SameRoleWindowTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    def make_controller(self, config=None):
        config = multi_config()
        first, _ = config["multi_host"]["targets"]
        config["multi_host"]["targets"] = [first, {**first, "target_id": "another", "participant_id": "201"}]
        config["multi_host"]["personas"] = config["multi_host"]["personas"][:2]
        return super().make_controller(config)

    async def test_only_the_originating_private_window_receives_the_watch(self):
        app = await self.start_host()
        api = UnifiedCompanionExtensionAPI(self.controller)
        session = self.controller.session
        operator = dashboard_operator(self.controller.runtime, "admin", at=self.clock.now())
        contexts = []
        for key in ("first", "another"):
            context, _ = await session.synchronize(session.settings.target(key))
            manager = RoleLifeManagement(app, context)
            manager.configure(operator, {"changes": {"enabled": True},
                "edit_token": manager.status(operator)["edit_token"], "operation_key": key})
            contexts.append(context)
        bridge = RecordingBridge()
        with patch.object(self.native, "get_all_stars", return_value=[FakeStar(FakeModule(bridge))], create=True), \
             patch.object(self.native.provider, "text_chat", new_callable=AsyncMock) as chat:
            chat.return_value = NS(completion_text=json.dumps(VERDICT))
            with self.assertRaises(TaskError):
                await api.react(NOTES, {**META, "source": "browse"})
            await api.react(NOTES, META, unified_msg_origin="qq-main:FriendMessage:201")
            with self.assertRaises(TaskError):
                await api.react(NOTES, META, unified_msg_origin=ORIGIN)
        chat.assert_awaited_once()
        stored, = app.role_life.activities_for_role(manager.owner)
        self.assertEqual(stored.scope, contexts[1].scope)
        self.assertEqual(stored.work.context_key, contexts[1].key)
        bridge.only("record_persona_life")


class WatchRoutingTests(unittest.TestCase):
    def test_private_origin_keeps_complete_native_identifiers(self):
        platform, session = "p" * 81, "s" * 161
        scope = ScopeRef("install", platform, ScopeKind.PRIVATE, "participant",
                         "bot", "account", "conversation", session)
        self.assertEqual(_private_origin(scope), f"{platform}:FriendMessage:{session}")
        self.assertNotEqual(_private_origin(scope), f"{platform[:80]}:FriendMessage:{session[:160]}")
