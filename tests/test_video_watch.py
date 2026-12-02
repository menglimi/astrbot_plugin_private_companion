"""The Bilibili Companion's two-argument Watch report against a running private host."""

import asyncio
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from tests.multi_host_support import MultiFixture, multi_config
from tests.test_memory_linkage import FakeModule, FakeStar, RecordingBridge
from tests.test_qzone_life_publish import _patch_role_config
from astrbot_host.external_activity import _private_origin
from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
from astrbot_host.management_identity import dashboard_operator
from companion_v2.execution.models import TaskError
from companion_v2.foundation.refs import RoleOwnerRef, ScopeKind, ScopeRef
from companion_v2.memory.activity_receipts import RoleReceiptReader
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
            return NS(completion_text=json.dumps(VERDICT))

        self.chat.side_effect = revoke
        bridge = RecordingBridge()
        with patch.object(self.native, "get_all_stars", return_value=[FakeStar(FakeModule(bridge))], create=True):
            with self.assertRaises(TaskError):
                await self.api.react(NOTES, META, unified_msg_origin=ORIGIN)
            with self.assertRaises(TaskError):
                await self.api.react(NOTES, META, unified_msg_origin=ORIGIN)
        self.chat.assert_awaited_once()
        self.assertEqual(bridge.calls, [])
        self.assertEqual(self.app.role_life.activities_for_role(self.life_manager.owner), ())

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
