"""The bundled bili provider satisfies the native host contract and refuses misuse."""

import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

from astrbot_host.native_extensions.bili.runtime import BiliRuntime
from tests.test_bili_role_activity import FakeLedger, _application
from companion_v2.bili.provider import (
    PLUGIN_ID,
    PROVIDER_ID,
    SCHEMA,
    STATUS,
    ACTIVITY_WATCH,
    LIVE_DANMAKU_SEND,
    COMMENT_REPLY,
    BANGUMI_SEARCH,
    BANGUMI_DETAIL,
    BANGUMI_TIMELINE,
    BANGUMI_FOLLOWED,
    PRIVATE_LIST,
    PRIVATE_REPLY,
    DYNAMIC_LIST,
    DYNAMIC_POST,
    BANGUMI_TRENDING,
    BANGUMI_WATCH,
    BANGUMI_FOLLOW,
    ACCOUNT_LINK,
    ACCOUNT_RESOLVE,
    VIDEO_COMMENT,
    VIDEO_COIN,
    VIDEO_FAVORITE,
    VIDEO_LOCAL,
    USER_FOLLOW,
    USER_BLOCK,
    VIDEO_DETAIL,
    VIDEO_LIKE,
    VIDEO_SEARCH,
    VIDEO_WATCH,
    WATCH_HISTORY,
    NativeBiliError,
    NativeBiliProvider,
)
from companion_v2.capabilities.native import parse_manifest


VERSION = "7.3.10"


def _runtime(config=None, *, data_root="."):
    runtime = BiliRuntime(NS(), config or {}, data_root, None)
    # 记忆桥会往能力目录写外发件箱；契约测试不验证那条链路，默认短路，
    # 否则每次跑测试都会在仓库根留下 data/memory_outbox.json。
    runtime.record_watch_memory = AsyncMock(return_value=False)
    return runtime


def _request(provider, *, action=STATUS, arguments=None):
    return {
        "schema": SCHEMA,
        "invocation_id": "invocation-1",
        "origin_key": "origin-1",
        "arguments_hash": "arguments-hash-1",
        "action": action,
        "context": {"actor": {"principal": {"native_account_id": "account-1"},
                              "subject": {"subject_id": "subject-1"}}},
        "binding": {"capability": action, "provider": PROVIDER_ID,
                    "version": provider.version, "generation": provider.generation},
        "arguments": {} if arguments is None else arguments,
        "deadline_at": "2026-12-08T00:00:00+00:00",
    }


def _full_context():
    """A complete encoded TaskContext, as a real native invocation carries it."""
    scope = {"installation_id": "install-1", "platform": "qq", "kind": "private",
             "native_scope_id": "private-1", "bot_id": "bot-1", "account_id": "account-1",
             "conversation_id": "conversation-1", "session_id": "session-1"}
    subject = {"installation_id": "install-1", "kind": "human", "subject_id": "subject-1"}
    role = {"installation_id": "install-1", "kind": "bot", "subject_id": "role-1"}
    return {
        "actor": {"principal": {"installation_id": "install-1", "host_id": "qq",
                                "platform": "qq", "native_account_id": "account-1",
                                "bot_id": "bot-1", "account_id": "account-1"},
                  "subject": subject, "binding_id": "binding-1",
                  "binding_revision": 1, "policy_revision": 1},
        "role_binding": {"scope": scope, "role": role, "revision": 1},
        "audience": {"scope": scope, "recipients": [subject]},
    }


class BiliNativeProviderTests(unittest.IsolatedAsyncioTestCase):
    # 镜像的 DATA_DIR 在首次 import 时固化，所以整组测试共用同一个能力目录；
    # 指到仓库根会让外发件箱写进工作区。
    @classmethod
    def setUpClass(cls):
        import os
        from tempfile import TemporaryDirectory

        cls._root = TemporaryDirectory(prefix="bili-provider-")
        cls.data_root = cls._root.name
        # 必须在任何 `BiliHost` 导入之前设好：镜像的 DATA_DIR 在 import 期固化，
        # 而 `StarTools.get_data_dir()` 基于 cwd，会往仓库根写 data/。
        os.environ.setdefault("ASTRBOT_BILI_DATA_DIR", cls.data_root)

    @classmethod
    def tearDownClass(cls):
        cls._root.cleanup()

    def setUp(self):
        self.provider = NativeBiliProvider(
            _runtime({"enabled": True, "sessdata": "",
                      "enabled_write_actions": False}, data_root=self.data_root),
            version=VERSION)

    def test_manifest_is_accepted_by_the_host_contract(self):
        manifest = parse_manifest(self.provider.manifest(), plugin_id=PLUGIN_ID, version=VERSION)
        self.assertEqual(manifest.plugin_id, PLUGIN_ID)
        self.assertEqual(manifest.provider_id, PROVIDER_ID)
        self.assertEqual([tool["action"] for tool in manifest.tools],
                         [STATUS, VIDEO_SEARCH, VIDEO_DETAIL, VIDEO_WATCH, WATCH_HISTORY,
                          VIDEO_LIKE, VIDEO_COIN, VIDEO_FAVORITE, USER_FOLLOW, USER_BLOCK,
                          VIDEO_COMMENT, ACTIVITY_WATCH, VIDEO_LOCAL,
                          ACCOUNT_LINK, ACCOUNT_RESOLVE, LIVE_DANMAKU_SEND,
                          BANGUMI_SEARCH, BANGUMI_DETAIL, BANGUMI_TIMELINE,
                          BANGUMI_FOLLOWED, BANGUMI_TRENDING, BANGUMI_WATCH,
                          BANGUMI_FOLLOW, DYNAMIC_LIST, DYNAMIC_POST, PRIVATE_LIST,
                          PRIVATE_REPLY, COMMENT_REPLY])
        effects = {tool["action"]: tool["side_effect"] for tool in manifest.tools}
        self.assertEqual(effects[STATUS], "none")
        self.assertEqual(effects[VIDEO_SEARCH], "none")
        self.assertEqual(effects[VIDEO_DETAIL], "none")
        self.assertEqual(effects[WATCH_HISTORY], "none")
        # 这三条不写 B 站，但会写本地状态（记录、角色活动、记忆、回执）。
        # 声明成 none 会让宿主以为失败「什么都没发生」而去重试已经部分生效的操作。
        self.assertEqual(effects[VIDEO_WATCH], "local")
        self.assertEqual(effects[ACTIVITY_WATCH], "local")
        self.assertEqual(effects[VIDEO_LOCAL], "local")
        # 写操作必须显式声明副作用，且不能是「消息投递」——那归 V2 的发送器。
        self.assertEqual(effects[VIDEO_LIKE], "external_network")
        self.assertEqual(effects[VIDEO_COMMENT], "external_network")
        self.assertEqual(effects[ACCOUNT_LINK], "local")
        # 发动态会真的发到主页上，撤不回来
        self.assertEqual(effects[DYNAMIC_POST], "external_network")
        self.assertEqual(effects[ACCOUNT_RESOLVE], "none")
        self.assertEqual(effects[LIVE_DANMAKU_SEND], "external_network")
        self.assertEqual(effects[COMMENT_REPLY], "external_network")
        self.assertEqual(effects[PRIVATE_LIST], "none")
        self.assertEqual(effects[PRIVATE_REPLY], "external_network")
        # 番剧与动态都只读，不写本地状态
        for action in (BANGUMI_SEARCH, BANGUMI_DETAIL, BANGUMI_TIMELINE,
                       BANGUMI_FOLLOWED, DYNAMIC_LIST):
            self.assertEqual(effects[action], "none")
        self.assertNotIn("message_delivery", set(effects.values()))

    async def test_status_read_reports_configuration_without_network(self):
        result = await self.provider.execute(_request(self.provider), before_dispatch=lambda: True)
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(result["effect"], "none")
        self.assertIsNone(result["operation_id"])
        self.assertTrue(result["result"]["enabled"])
        self.assertFalse(result["result"]["credential_configured"])
        self.assertFalse(result["result"]["write_actions_enabled"])

    async def test_video_search_shapes_the_provider_list(self):
        async def fake_search(keyword, ps):
            return [{"bvid": "BV1xx411c7mD", "title": "标题", "author": "UP 主",
                     "play": "1234", "duration": "03:21"}]

        self.provider.plugin._host = NS(search_bilibili_videos=fake_search)
        result = await self.provider.execute(
            _request(self.provider, action=VIDEO_SEARCH, arguments={"keyword": "编程", "limit": 3}),
            before_dispatch=lambda: True)
        payload = result["result"]
        self.assertEqual(payload["count"], 1)
        self.assertEqual(payload["items"][0]["bvid"], "BV1xx411c7mD")
        self.assertEqual(payload["items"][0]["play"], 1234)
        self.assertEqual(payload["items"][0]["duration"], "03:21")

    async def test_video_detail_shapes_the_video(self):
        async def fake_resolve(raw):
            return 170001, ""

        async def fake_info(aid):
            return {"bvid": "BV1xx411c7mD", "title": "  标题   带空格  ", "owner_name": "UP",
                    "owner_mid": "42", "tname": "科技", "duration": 754, "cid": 999,
                    "desc": "简介" * 400}

        self.provider.plugin._host = NS(_resolve_video_aid=fake_resolve, _get_video_info=fake_info)
        result = await self.provider.execute(
            _request(self.provider, action=VIDEO_DETAIL, arguments={"video": "BV1xx411c7mD"}),
            before_dispatch=lambda: True)
        payload = result["result"]
        self.assertEqual(payload["aid"], 170001)
        self.assertEqual(payload["title"], "标题 带空格")
        self.assertEqual(payload["owner_mid"], 42)
        self.assertEqual(payload["duration"], 754)
        self.assertEqual(len(payload["desc"]), 300)

    async def test_video_detail_refuses_unresolved_reference(self):
        async def fake_resolve(raw):
            return None, "无法识别"

        self.provider.plugin._host = NS(_resolve_video_aid=fake_resolve,
                                        _get_video_info=lambda aid: None)
        with self.assertRaises(NativeBiliError) as caught:
            await self.provider.execute(
                _request(self.provider, action=VIDEO_DETAIL, arguments={"video": "乱写"}),
                before_dispatch=lambda: True)
        self.assertEqual(caught.exception.code, "bili_video_unresolved")

    async def test_reads_require_the_capability_to_be_enabled(self):
        provider = NativeBiliProvider(_runtime({"enabled": False}, data_root=self.data_root),
                                      version=VERSION)
        for action, arguments in ((VIDEO_SEARCH, {"keyword": "编程"}),
                                  (VIDEO_DETAIL, {"video": "BV1xx411c7mD"})):
            with self.subTest(action=action):
                with self.assertRaises(NativeBiliError) as caught:
                    await provider.execute(
                        _request(provider, action=action, arguments=arguments),
                        before_dispatch=lambda: True)
                self.assertEqual(caught.exception.code, "bili_disabled")

    async def test_video_watch_analyzes_and_records(self):
        from companion_v2.bili.repository import BiliRecordRepository
        from tempfile import TemporaryDirectory

        async def fake_resolve(raw):
            return 170001, ""

        async def fake_info(aid):
            return {"bvid": "BV1xx411c7mD", "title": "标题", "owner_name": "UP",
                    "owner_mid": "42", "tname": "科技", "duration": 754, "cid": 999,
                    "desc": "简介", "pic": ""}

        async def fake_joint(info):
            self.assertEqual(info["_depth_source"], "proactive")
            return {"extra": "热门评论…", "subtitle": "", "free_signal": "",
                    "has_signal": True, "joint_hint": ""}

        async def fake_analyze(info, joint):
            return "这条视频讲了三个步骤。"

        with TemporaryDirectory() as temporary:
            self.provider.plugin._records = BiliRecordRepository(temporary)
            self.provider.plugin._host = NS(
                _resolve_video_aid=fake_resolve, _get_video_info=fake_info,
                _build_joint_context=fake_joint, _analyze_video_text=fake_analyze)
            result = await self.provider.execute(
                _request(self.provider, action=VIDEO_WATCH,
                         arguments={"video": "BV1xx411c7mD", "source": "proactive"}),
                before_dispatch=lambda: True)
            payload = result["result"]
            self.assertEqual(payload["analysis"], "这条视频讲了三个步骤。")
            self.assertTrue(payload["has_signal"])
            self.assertEqual(payload["record"]["source"], "proactive")
            self.assertEqual(payload["record"]["bvid"], "BV1xx411c7mD")
            stored = self.provider.plugin._records.recent()
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0].note, "这条视频讲了三个步骤。")

    async def test_video_watch_files_a_role_activity_when_a_profile_is_loaded(self):
        from companion_v2.bili.repository import BiliRecordRepository
        from tempfile import TemporaryDirectory

        async def fake_resolve(raw):
            return 170001, ""

        async def fake_info(aid):
            return {"bvid": "BV1xx411c7mD", "title": "标题", "owner_name": "UP",
                    "owner_mid": "42", "tname": "科技", "duration": 754, "cid": 999,
                    "desc": "", "pic": ""}

        async def fake_joint(info):
            return {"extra": "", "subtitle": "", "free_signal": "",
                    "has_signal": True, "joint_hint": ""}

        async def fake_analyze(info, joint):
            return "摘要"

        ledger = FakeLedger()

        with TemporaryDirectory() as temporary:
            runtime = BiliRuntime(
                NS(), {"enabled": True},
                Path(temporary),
                NS(session=NS(application=_application(ledger)), last_session=None))
            runtime.record_watch_memory = AsyncMock(return_value=False)
            runtime._host = NS(_resolve_video_aid=fake_resolve, _get_video_info=fake_info,
                               _build_joint_context=fake_joint, _analyze_video_text=fake_analyze)
            provider = runtime.build_native(VERSION)
            request = _request(provider, action=VIDEO_WATCH,
                               arguments={"video": "BV1xx411c7mD", "source": "proactive"})
            request["context"] = _full_context()
            result = await provider.execute(request, before_dispatch=lambda: True)
        self.assertEqual(len(ledger.added), 1)
        self.assertEqual(ledger.added[0].description, "看了 B 站视频《标题》")
        self.assertEqual(ledger.added[0].checkpoint, "摘要")
        self.assertTrue(result["result"]["role_activity"].startswith("bili-watch:"))

    async def test_watch_still_succeeds_without_a_role_profile(self):
        from companion_v2.bili.repository import BiliRecordRepository
        from tempfile import TemporaryDirectory

        async def fake_resolve(raw):
            return 170001, ""

        async def fake_info(aid):
            return {"bvid": "BV1xx411c7mD", "title": "标题", "owner_name": "UP",
                    "owner_mid": "42", "tname": "科技", "duration": 754, "cid": 999,
                    "desc": "", "pic": ""}

        async def fake_joint(info):
            return {"extra": "", "subtitle": "", "free_signal": "",
                    "has_signal": True, "joint_hint": ""}

        async def fake_analyze(info, joint):
            return "摘要"

        with TemporaryDirectory() as temporary:
            self.provider.plugin._records = BiliRecordRepository(temporary)
            self.provider.plugin._host = NS(
                _resolve_video_aid=fake_resolve, _get_video_info=fake_info,
                _build_joint_context=fake_joint, _analyze_video_text=fake_analyze)
            result = await self.provider.execute(
                _request(self.provider, action=VIDEO_WATCH, arguments={"video": "BV1xx411c7mD"}),
                before_dispatch=lambda: True)
        self.assertIsNone(result["result"]["role_activity"])
        self.assertEqual(result["result"]["analysis"], "摘要")

    async def test_video_watch_refuses_unresolved_reference(self):
        async def fake_resolve(raw):
            return None, "无法识别"

        self.provider.plugin._host = NS(_resolve_video_aid=fake_resolve, _get_video_info=None)
        with self.assertRaises(NativeBiliError) as caught:
            await self.provider.execute(
                _request(self.provider, action=VIDEO_WATCH, arguments={"video": "乱写"}),
                before_dispatch=lambda: True)
        self.assertEqual(caught.exception.code, "bili_video_unresolved")

    async def test_watch_arguments_are_bounded(self):
        for arguments in ({}, {"video": ""}, {"video": "x" * 201},
                          {"video": "ok", "source": "telepathy"}):
            with self.subTest(arguments=arguments):
                with self.assertRaises(NativeBiliError) as caught:
                    await self.provider.execute(
                        _request(self.provider, action=VIDEO_WATCH, arguments=arguments),
                        before_dispatch=lambda: True)
                self.assertEqual(caught.exception.code, "invalid_bili_arguments")

    async def test_watch_history_reads_the_record_store(self):
        from companion_v2.bili.repository import BiliRecordRepository
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as temporary:
            self.provider.plugin._records = BiliRecordRepository(temporary)
            self.provider.plugin._records.record(
                bvid="BV1xx411c7mD", title="标题", author="UP", duration_seconds=754,
                local_day="2026-12-08", source="proactive")
            result = await self.provider.execute(
                _request(self.provider, action=WATCH_HISTORY, arguments={"limit": 5}),
                before_dispatch=lambda: True)
        payload = result["result"]
        self.assertEqual(payload["count"], 1)
        self.assertEqual(payload["items"][0]["bvid"], "BV1xx411c7mD")
        self.assertEqual(payload["items"][0]["source"], "proactive")
        self.assertEqual(payload["items"][0]["duration_seconds"], 754)

    async def test_history_arguments_are_bounded(self):
        for arguments in ({"limit": 0}, {"limit": 51}, {"limit": "5"}, {"extra": 1}):
            with self.subTest(arguments=arguments):
                with self.assertRaises(NativeBiliError) as caught:
                    await self.provider.execute(
                        _request(self.provider, action=WATCH_HISTORY, arguments=arguments),
                        before_dispatch=lambda: True)
                self.assertEqual(caught.exception.code, "invalid_bili_arguments")

    async def test_write_actions_are_off_by_default(self):
        provider = NativeBiliProvider(
            _runtime({"enabled": True, "enabled_write_actions": False},
                     data_root=self.data_root), version=VERSION)
        for action, arguments in ((VIDEO_LIKE, {"video": "BV1xx411c7mD"}),
                                  (VIDEO_COMMENT, {"video": "BV1xx411c7mD", "text": "好看"})):
            with self.subTest(action=action):
                with self.assertRaises(NativeBiliError) as caught:
                    await provider.execute(
                        _request(provider, action=action, arguments=arguments),
                        before_dispatch=lambda: True)
                self.assertEqual(caught.exception.code, "bili_write_disabled")

    async def test_like_reports_a_committed_receipt(self):
        async def fake_resolve(raw):
            return 170001, ""

        async def fake_like(aid):
            return True

        host = NS(_resolve_video_aid=fake_resolve, _like_video=fake_like,
                  last_write_refusal="")
        provider = NativeBiliProvider(
            _runtime({"enabled": True, "enabled_write_actions": True},
                     data_root=self.data_root), version=VERSION)
        provider.plugin._host = host
        request = _request(provider, action=VIDEO_LIKE, arguments={"video": "BV1xx411c7mD"})
        result = await provider.execute(request, before_dispatch=lambda: True)
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(result["effect"], "committed")
        self.assertIsNotNone(result["operation_id"])
        self.assertIsNotNone(result["receipt_ref"])
        self.assertEqual(result["result"]["aid"], 170001)
        # 契约校验：写操作的收据必须能被宿主的解析器接受
        from companion_v2.capabilities.native import parse_result
        from companion_v2.execution.models import SideEffect

        parse_result(result, request=request, side_effect=SideEffect.EXTERNAL_NETWORK)

    async def test_like_refused_by_the_write_gate_is_not_committed(self):
        async def fake_resolve(raw):
            return 170001, ""

        async def fake_like(aid):
            host.last_write_refusal = "今天点赞投币已经 50 次了，先停一会儿"
            return False

        host = NS(_resolve_video_aid=fake_resolve, _like_video=fake_like,
                  last_write_refusal="")
        provider = NativeBiliProvider(
            _runtime({"enabled": True, "enabled_write_actions": True},
                     data_root=self.data_root), version=VERSION)
        provider.plugin._host = host
        request = _request(provider, action=VIDEO_LIKE, arguments={"video": "BV1xx411c7mD"})
        result = await provider.execute(request, before_dispatch=lambda: True)
        self.assertEqual(result["state"], "failed")
        self.assertEqual(result["effect"], "not_committed")
        self.assertIsNone(result["result"])
        self.assertIsNotNone(result["receipt_ref"])
        from companion_v2.capabilities.native import parse_result
        from companion_v2.execution.models import SideEffect

        parse_result(result, request=request, side_effect=SideEffect.EXTERNAL_NETWORK)

    async def test_comment_passes_the_text_and_reports_the_reply_id(self):
        async def fake_resolve(raw):
            return 170001, ""

        async def fake_comment(oid, text):
            self.assertEqual((oid, text), (170001, "好看"))
            return "rpid-1"

        host = NS(_resolve_video_aid=fake_resolve, _send_comment=fake_comment,
                  last_write_refusal="")
        provider = NativeBiliProvider(
            _runtime({"enabled": True, "enabled_write_actions": True},
                     data_root=self.data_root), version=VERSION)
        provider.plugin._host = host
        result = await provider.execute(
            _request(provider, action=VIDEO_COMMENT,
                     arguments={"video": "BV1xx411c7mD", "text": "  好看  "}),
            before_dispatch=lambda: True)
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(result["result"]["rpid"], "rpid-1")

    async def test_manual_comment_uses_resolved_bvid_for_the_comment_ledger(self):
        from unittest.mock import Mock

        async def fake_resolve(raw):
            self.assertIn(raw, ("170001", "av170001"))
            return 170001, ""

        async def fake_info(aid):
            self.assertEqual(aid, 170001)
            return {"bvid": "BV1xx411c7mD"}

        host, _ = self._write_host(_resolve_video_aid=fake_resolve,
                                   _get_video_info=fake_info,
                                   _send_comment=AsyncMock(return_value=123))
        provider = NativeBiliProvider(
            _runtime({"enabled": True, "enabled_write_actions": True},
                     data_root=self.data_root), version=VERSION)
        provider.plugin._host = host
        provider.plugin.note_comment = Mock()
        for raw in ("170001", "av170001"):
            provider.plugin.note_comment.reset_mock()
            result = await provider.execute(
                _request(provider, action=VIDEO_COMMENT,
                         arguments={"video": raw, "text": "好看"}),
                before_dispatch=lambda: True)
            self.assertEqual(result["state"], "succeeded")
            provider.plugin.note_comment.assert_called_once_with(
                "BV1xx411c7mD", "好看", 123)

    async def test_write_arguments_are_bounded(self):
        provider = NativeBiliProvider(
            _runtime({"enabled": True, "enabled_write_actions": True},
                     data_root=self.data_root), version=VERSION)
        cases = [
            (VIDEO_LIKE, {}),
            (VIDEO_LIKE, {"video": "x" * 201}),
            (VIDEO_COMMENT, {"video": "BV1", "text": ""}),
            (VIDEO_COMMENT, {"video": "BV1", "text": "x" * 501}),
            (VIDEO_COMMENT, {"video": "BV1", "text": "ok", "extra": 1}),
        ]
        for action, arguments in cases:
            with self.subTest(action=action, arguments=arguments):
                with self.assertRaises(NativeBiliError) as caught:
                    await provider.execute(
                        _request(provider, action=action, arguments=arguments),
                        before_dispatch=lambda: True)
                self.assertEqual(caught.exception.code, "invalid_bili_arguments")

    def _accounts_root(self):
        from tempfile import TemporaryDirectory

        temporary = TemporaryDirectory(prefix="bili-accounts-")
        self.addCleanup(temporary.cleanup)
        return temporary.name

    async def test_account_link_binds_and_resolves_the_speaker(self):
        provider = NativeBiliProvider(
            _runtime({"enabled": True}, data_root=self._accounts_root()), version=VERSION)
        request = _request(provider, action=ACCOUNT_LINK,
                           arguments={"mid": "123456789", "display_name": "小友"})
        request["context"] = _full_context()
        result = await provider.execute(request, before_dispatch=lambda: True)
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(result["effect"], "committed")
        self.assertEqual(result["result"]["mid"], "123456789")

        query = _request(provider, action=ACCOUNT_RESOLVE)
        query["context"] = _full_context()
        answer = await provider.execute(query, before_dispatch=lambda: True)
        self.assertTrue(answer["result"]["linked"])
        self.assertEqual(answer["result"]["mid"], "123456789")
        self.assertEqual(answer["result"]["display_name"], "小友")

    async def test_account_resolve_reports_unlinked(self):
        provider = NativeBiliProvider(
            _runtime({"enabled": True}, data_root=self._accounts_root()), version=VERSION)
        request = _request(provider, action=ACCOUNT_RESOLVE)
        request["context"] = _full_context()
        result = await provider.execute(request, before_dispatch=lambda: True)
        self.assertFalse(result["result"]["linked"])

    async def test_account_link_refuses_a_relinked_mid(self):
        from companion_v2.bili.accounts import ExternalAccounts

        root = self._accounts_root()
        accounts = ExternalAccounts(Path(root))
        accounts.bind("someone-else", mid="123456789")
        provider = NativeBiliProvider(
            _runtime({"enabled": True}, data_root=root), version=VERSION)
        request = _request(provider, action=ACCOUNT_LINK, arguments={"mid": "123456789"})
        request["context"] = _full_context()
        result = await provider.execute(request, before_dispatch=lambda: True)
        self.assertEqual(result["state"], "failed")
        self.assertEqual(result["effect"], "not_committed")
        self.assertIsNone(result["result"])

    async def test_account_arguments_are_bounded(self):
        provider = NativeBiliProvider(
            _runtime({"enabled": True}, data_root=self._accounts_root()), version=VERSION)
        for action, arguments in (
                (ACCOUNT_LINK, {}),
                (ACCOUNT_LINK, {"mid": ""}),
                (ACCOUNT_LINK, {"mid": "x" * 25}),
                (ACCOUNT_LINK, {"mid": "1", "source": "telepathy"}),
                (ACCOUNT_LINK, {"mid": "1", "display_name": "x" * 81}),
                (ACCOUNT_RESOLVE, {"mid": "1"})):
            with self.subTest(action=action, arguments=arguments):
                with self.assertRaises(NativeBiliError) as caught:
                    await provider.execute(
                        _request(provider, action=action, arguments=arguments),
                        before_dispatch=lambda: True)
                self.assertEqual(caught.exception.code, "invalid_bili_arguments")

    async def test_activity_watch_takes_the_pick_and_passes_its_bucket(self):
        from companion_v2.bili.repository import BiliRecordRepository
        from tempfile import TemporaryDirectory

        async def fake_resolve(raw):
            self.assertEqual(raw, "BV1fresh0002")
            return 170002, ""

        async def fake_info(aid):
            return {"bvid": "BV1fresh0002", "title": "没看过", "owner_name": "B",
                    "owner_mid": "7", "tname": "科技", "duration": 120, "cid": 5,
                    "desc": "", "pic": ""}

        async def fake_joint(info):
            return {"extra": "", "subtitle": "", "free_signal": "",
                    "has_signal": True, "joint_hint": ""}

        async def fake_analyze(info, joint):
            return "摘要"

        with TemporaryDirectory() as temporary:
            self.provider.plugin._records = BiliRecordRepository(temporary)
            self.provider.plugin._host = NS(
                _resolve_video_aid=fake_resolve, _get_video_info=fake_info,
                _build_joint_context=fake_joint, _analyze_video_text=fake_analyze)
            self.provider.plugin.record_role_activity = lambda *a, **k: None
            self.provider.plugin.record_watch_memory = AsyncMock(return_value=False)
            self.provider.plugin.publish_watch_receipt = lambda **k: True
            self.provider.plugin.pick_next_videos = AsyncMock(
                return_value=[{"bvid": "BV1fresh0002", "title": "没看过", "_bucket": "pool"}])
            result = await self.provider.execute(
                _request(self.provider, action=ACTIVITY_WATCH,
                         arguments={"keyword": "科技", "limit": 5}),
                before_dispatch=lambda: True)
        payload = result["result"]
        self.assertEqual(payload["record"]["bvid"], "BV1fresh0002")
        self.assertEqual(payload["bucket"], "pool")
        # 来源桶要落进记录，当天配额才算得对
        self.assertEqual(payload["record"]["source_detail"], "pool")
        self.assertEqual(payload["record"]["tname"], "科技")

    async def test_activity_watch_limit_sizes_the_pool_without_changing_count(self):
        """``limit`` 是候选池上限，不是「看几条」——看几条始终由 count 决定。"""
        provider = NativeBiliProvider(
            _runtime({"enabled": True}, data_root=self.data_root), version=VERSION)
        provider.plugin.pick_next_videos = AsyncMock(return_value=[])
        for count, limit, expected in ((1, 5, 1), (3, 1, 3), (2, 8, 2)):
            with self.subTest(count=count, limit=limit):
                provider.plugin.pick_next_videos.reset_mock()
                with self.assertRaises(NativeBiliError):
                    await provider._activity_watch("科技", limit, count=count)
                provider.plugin.pick_next_videos.assert_awaited_once_with(
                    count=expected, keyword="科技", pool_limit=limit)

        self.provider.plugin.pick_next_videos = AsyncMock(
            side_effect=LookupError("bili_nothing_to_watch"))
        with self.assertRaises(NativeBiliError) as caught:
            await self.provider.execute(
                _request(self.provider, action=ACTIVITY_WATCH, arguments={"keyword": "冷门"}),
                before_dispatch=lambda: True)
        self.assertEqual(caught.exception.code, "bili_nothing_to_watch")

    async def test_activity_watch_refuses_an_empty_result(self):
        async def fake_search(keyword, ps):
            return []

        self.provider.plugin._host = NS(search_bilibili_videos=fake_search)
        with self.assertRaises(NativeBiliError) as caught:
            await self.provider.execute(
                _request(self.provider, action=ACTIVITY_WATCH, arguments={"keyword": "冷门"}),
                before_dispatch=lambda: True)
        self.assertEqual(caught.exception.code, "bili_nothing_to_watch")

    async def test_visual_is_off_by_default_and_falls_back_to_subtitles(self):
        from companion_v2.bili.repository import BiliRecordRepository
        from tempfile import TemporaryDirectory

        async def fake_resolve(raw):
            return 170001, ""

        async def fake_info(aid):
            return {"bvid": "BV1xx411c7mD", "title": "标题", "owner_name": "UP",
                    "owner_mid": "42", "tname": "科技", "duration": 754, "cid": 999,
                    "desc": "", "pic": ""}

        async def fake_joint(info):
            return {"extra": "", "subtitle": "字幕", "free_signal": "",
                    "has_signal": True, "joint_hint": ""}

        async def fake_analyze(info, joint):
            return "字幕摘要"

        async def forbidden_visual(info):
            raise AssertionError("视觉未开启时不应被调用")

        with TemporaryDirectory() as temporary:
            self.provider.plugin._records = BiliRecordRepository(temporary)
            self.provider.plugin._host = NS(
                _resolve_video_aid=fake_resolve, _get_video_info=fake_info,
                _build_joint_context=fake_joint, _analyze_video_text=fake_analyze,
                _analyze_video_with_vision=forbidden_visual)
            result = await self.provider.execute(
                _request(self.provider, action=VIDEO_WATCH, arguments={"video": "BV1xx411c7mD"}),
                before_dispatch=lambda: True)
        self.assertEqual(result["result"]["basis"], "subtitles")
        self.assertEqual(result["result"]["analysis"], "字幕摘要")

    def test_vision_ready_follows_the_host_vision_provider(self):
        """画面分析够不够用，看宿主有没有能看图的模型。

        语义变更（2026-12-10）：以前要求单独配 provider id 或独立端点（api_key +
        model）；现在直接用 AstrBot 里已经配好的、支持看图的模型——同一个模型不
        该在两个地方各配一遍。独立端点那条路不再参与判断。
        """
        runtime = _runtime({"enabled": True}, data_root=self.data_root)
        # 没有任何 provider_id 配置时，回落到宿主挑选：麻瓜环境里挑不到 → 未就绪
        self.assertFalse(runtime.vision_ready())
        # 显式配了 provider id → 直接用它，不再看端点字段
        self.assertTrue(_runtime({"video_vision_provider_id": "p"},
                                 data_root=self.data_root).vision_ready())
        # 只剩端点字段（旧配置）→ 不再算就绪
        self.assertFalse(_runtime({"video_vision_api_key": "k", "video_vision_model": "m"},
                                  data_root=self.data_root).vision_ready())

    def test_vision_ready_picks_a_host_provider_that_takes_images(self):
        """没配置时自动挑：capabilities 含 image 的才算。"""
        runtime = _runtime({"enabled": True}, data_root=self.data_root)
        host = runtime.ensure_host()
        host.context = NS(get_all_providers=lambda: [
            NS(provider_config={"id": "text-only", "modalities": ["text"]},
               capabilities=["text"]),
            NS(provider_config={"id": "can-see", "modalities": ["text", "image"]},
               capabilities=["text", "image"]),
        ])
        self.assertEqual(host._vision_provider_id(), "can-see")
        self.assertTrue(runtime.vision_ready())

    async def test_danmaku_refuses_without_a_room(self):
        provider = NativeBiliProvider(
            _runtime({"enabled": True, "enabled_write_actions": True},
                     data_root=self.data_root), version=VERSION)
        provider.plugin._host = NS(_live_room_id=lambda: 0)
        with self.assertRaises(NativeBiliError) as caught:
            await provider.execute(
                _request(provider, action=LIVE_DANMAKU_SEND, arguments={"text": "你好"}),
                before_dispatch=lambda: True)
        self.assertEqual(caught.exception.code, "bili_live_room_missing")

    async def test_danmaku_refuses_without_credentials(self):
        provider = NativeBiliProvider(
            _runtime({"enabled": True, "enabled_write_actions": True},
                     data_root=self.data_root), version=VERSION)
        provider.plugin._host = NS(_live_room_id=lambda: 12345, _has_cookie=lambda: False,
                                   config={})
        with self.assertRaises(NativeBiliError) as caught:
            await provider.execute(
                _request(provider, action=LIVE_DANMAKU_SEND, arguments={"text": "你好"}),
                before_dispatch=lambda: True)
        self.assertEqual(caught.exception.code, "bili_live_credentials_missing")

    async def test_danmaku_reports_committed_bytes(self):
        host = NS(_live_room_id=lambda: 12345, _has_cookie=lambda: True,
                  config={"BILI_JCT": "csrf"},
                  _screen_write=lambda kind, sink=None: True,
                  _note_write_result=lambda kind, code, sink=None: None,
                  _live_send_last_error="")
        sent = []

        async def fake_send(text):
            sent.append(text)
            return 2

        host._send_live_danmaku_text = fake_send
        provider = NativeBiliProvider(
            _runtime({"enabled": True, "enabled_write_actions": True},
                     data_root=self.data_root), version=VERSION)
        provider.plugin._host = host
        request = _request(provider, action=LIVE_DANMAKU_SEND, arguments={"text": "你好"})
        result = await provider.execute(request, before_dispatch=lambda: True)
        self.assertEqual(sent, ["你好"])
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(result["effect"], "committed")
        self.assertEqual(result["result"]["chunks_sent"], 2)
        from companion_v2.capabilities.native import parse_result
        from companion_v2.execution.models import SideEffect

        parse_result(result, request=request, side_effect=SideEffect.EXTERNAL_NETWORK)

    async def test_danmaku_refusal_by_the_gate_is_not_committed(self):
        host = NS(_live_room_id=lambda: 12345, _has_cookie=lambda: True,
                  config={"BILI_JCT": "csrf"},
                  _screen_write=lambda kind, sink=None: False,
                  last_write_refusal="今天发评论已经 10 次了，先停一会儿")
        provider = NativeBiliProvider(
            _runtime({"enabled": True, "enabled_write_actions": True},
                     data_root=self.data_root), version=VERSION)
        provider.plugin._host = host
        result = await provider.execute(
            _request(provider, action=LIVE_DANMAKU_SEND, arguments={"text": "你好"}),
            before_dispatch=lambda: True)
        self.assertEqual(result["state"], "failed")
        self.assertIsNone(result["result"])

    async def test_danmaku_arguments_are_bounded(self):
        provider = NativeBiliProvider(
            _runtime({"enabled": True, "enabled_write_actions": True},
                     data_root=self.data_root), version=VERSION)
        for arguments in ({}, {"text": ""}, {"text": "x" * 121}, {"text": "ok", "room": 1}):
            with self.subTest(arguments=arguments):
                with self.assertRaises(NativeBiliError) as caught:
                    await provider.execute(
                        _request(provider, action=LIVE_DANMAKU_SEND, arguments=arguments),
                        before_dispatch=lambda: True)
                self.assertEqual(caught.exception.code, "invalid_bili_arguments")

    async def test_disabled_capability_refuses_scheduled_paths(self):
        # 日程链路不走 provider，provider 的 _require_enabled 管不到它，
        # 所以 runtime 自己必须问一次——否则 enabled=false 时照样请求 B 站。
        runtime = _runtime({"enabled": False}, data_root=self.data_root)
        self.assertFalse(runtime.enabled())
        self.assertFalse(await runtime.wants_to_watch_now())
        with self.assertRaises(LookupError) as caught:
            await runtime.pick_unseen("科技")
        self.assertEqual(str(caught.exception), "bili_disabled")
        with self.assertRaises(LookupError):
            await runtime.watch_video("BV1xx411c7mD")

    def test_vision_methods_exist_on_the_host(self):
        # enable_visual 开着时会调 _get_video_vision_client()，它在 VisionMixin 里。
        # 少了这个继承，开视觉必然 AttributeError 并被降级成「分析失败」。
        from astrbot_host.native_extensions.bili.host import BiliHost

        for name in ("_get_video_vision_client", "_get_image_vision_client",
                     "_vision_call", "_normalize_openai_base_url"):
            with self.subTest(name=name):
                self.assertTrue(hasattr(BiliHost, name))
        self.assertIn("VisionMixin", [c.__name__ for c in BiliHost.__mro__])

    def _write_host(self, *, allowed=True, refusal="", **extra):
        """只做写操作的最小 host：闸门可配，动作与额度记录都留在 calls 里。"""
        calls = []

        class _Host:
            def __init__(self):
                self._allowed = allowed
                self.last_write_refusal = "" if allowed else refusal
                self._resolve_video_aid = AsyncMock(return_value=(170001, ""))
                for key, value in extra.items():
                    setattr(self, key, value)

            def _screen_write(self, kind, error_sink=None):
                self.last_write_refusal = "" if self._allowed else refusal
                return self._allowed

            def _note_write_result(self, kind, code, error_sink=None):
                calls.append(("note", kind, code))

        return _Host(), calls

    async def test_coin_passes_the_write_gate_and_reports_committed(self):
        calls = []

        async def fake_coin(aid, count, error_sink=None):
            calls.append(("coin", aid, count))
            return True

        host, _ = self._write_host(_coin_video=fake_coin)
        provider = NativeBiliProvider(
            _runtime({"enabled": True, "enabled_write_actions": True},
                     data_root=self.data_root), version=VERSION)
        provider.plugin._host = host
        request = _request(provider, action=VIDEO_COIN,
                           arguments={"video": "BV1xx411c7mD", "count": 2})
        result = await provider.execute(request, before_dispatch=lambda: True)
        self.assertEqual(calls[0], ("coin", 170001, 2))
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(result["effect"], "committed")
        from companion_v2.capabilities.native import parse_result
        from companion_v2.execution.models import SideEffect

        parse_result(result, request=request, side_effect=SideEffect.EXTERNAL_NETWORK)

    async def test_coin_refused_by_the_gate_never_calls_bilibili(self):
        called = []

        async def fake_coin(aid, count, error_sink=None):
            called.append(aid)
            return True

        host, _ = self._write_host(_coin_video=fake_coin, allowed=False,
                                   refusal="今天点赞投币已经 50 次了")
        provider = NativeBiliProvider(
            _runtime({"enabled": True, "enabled_write_actions": True},
                     data_root=self.data_root), version=VERSION)
        provider.plugin._host = host
        result = await provider.execute(
            _request(provider, action=VIDEO_COIN, arguments={"video": "BV1xx411c7mD"}),
            before_dispatch=lambda: True)
        self.assertEqual(called, [])
        self.assertEqual(result["state"], "failed")
        self.assertIsNone(result["result"])

    async def test_favorite_and_follow_report_committed(self):
        async def fake_fav(aid, error_sink=None):
            return True

        async def fake_follow(mid, error_sink=None):
            return True

        for action, arguments, host_kwargs, expected in (
                (VIDEO_FAVORITE, {"video": "BV1xx411c7mD"},
                 {"_fav_video": fake_fav}, "favorite"),
                (USER_FOLLOW, {"mid": "123456789"},
                 {"_follow_user": fake_follow}, "follow")):
            with self.subTest(action=action):
                host, notes = self._write_host(**host_kwargs)
                provider = NativeBiliProvider(
                    _runtime({"enabled": True, "enabled_write_actions": True},
                             data_root=self.data_root), version=VERSION)
                provider.plugin._host = host
                result = await provider.execute(
                    _request(provider, action=action, arguments=arguments),
                    before_dispatch=lambda: True)
                self.assertEqual(result["state"], "succeeded")
                self.assertEqual(result["result"]["action"], expected)
                # 闸门通过后要记一笔额度，否则限额永远不涨
                self.assertEqual(notes[0][0], "note")

    async def test_new_write_arguments_are_bounded(self):
        provider = NativeBiliProvider(
            _runtime({"enabled": True, "enabled_write_actions": True},
                     data_root=self.data_root), version=VERSION)
        for action, arguments in (
                (VIDEO_COIN, {"video": "BV1", "count": 3}),
                (VIDEO_COIN, {"video": "BV1", "extra": 1}),
                (VIDEO_FAVORITE, {}),
                (USER_FOLLOW, {}),
                (USER_FOLLOW, {"mid": "x" * 25}),
                (USER_FOLLOW, {"mid": "1", "extra": 1})):
            with self.subTest(action=action, arguments=arguments):
                with self.assertRaises(NativeBiliError) as caught:
                    await provider.execute(
                        _request(provider, action=action, arguments=arguments),
                        before_dispatch=lambda: True)
                self.assertEqual(caught.exception.code, "invalid_bili_arguments")

    async def test_block_goes_through_the_gate(self):
        called = []

        async def fake_block(mid, error_sink=None):
            called.append(mid)
            return True

        host, notes = self._write_host(_block_user=fake_block)
        provider = NativeBiliProvider(
            _runtime({"enabled": True, "enabled_write_actions": True},
                     data_root=self.data_root), version=VERSION)
        provider.plugin._host = host
        result = await provider.execute(
            _request(provider, action=USER_BLOCK, arguments={"mid": "123456789"}),
            before_dispatch=lambda: True)
        self.assertEqual(called, ["123456789"])
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(result["result"]["action"], "block")
        self.assertEqual(notes[0][0], "note")

    async def test_block_is_refused_without_the_write_switch(self):
        provider = NativeBiliProvider(
            _runtime({"enabled": True, "enabled_write_actions": False},
                     data_root=self.data_root), version=VERSION)
        with self.assertRaises(NativeBiliError) as caught:
            await provider.execute(
                _request(provider, action=USER_BLOCK, arguments={"mid": "123456789"}),
                before_dispatch=lambda: True)
        self.assertEqual(caught.exception.code, "bili_write_disabled")

    async def test_unknown_action_is_refused(self):
        with self.assertRaises(NativeBiliError) as caught:
            await self.provider.execute(_request(self.provider, action="bili.video.download"),
                                        before_dispatch=lambda: True)
        self.assertEqual(caught.exception.code, "invalid_bili_request")

    async def test_status_read_takes_no_arguments(self):
        with self.assertRaises(NativeBiliError) as caught:
            await self.provider.execute(_request(self.provider, arguments={"url": "BV1"}),
                                        before_dispatch=lambda: True)
        self.assertEqual(caught.exception.code, "invalid_bili_arguments")

    async def test_search_arguments_are_bounded(self):
        for arguments in ({}, {"keyword": ""}, {"keyword": "x" * 81}, {"keyword": "ok", "limit": 9},
                          {"keyword": "ok", "extra": 1}):
            with self.subTest(arguments=arguments):
                with self.assertRaises(NativeBiliError) as caught:
                    await self.provider.execute(
                        _request(self.provider, action=VIDEO_SEARCH, arguments=arguments),
                        before_dispatch=lambda: True)
                self.assertEqual(caught.exception.code, "invalid_bili_arguments")

    async def test_detail_arguments_are_bounded(self):
        for arguments in ({}, {"video": ""}, {"video": "x" * 201}, {"video": "ok", "extra": 1}):
            with self.subTest(arguments=arguments):
                with self.assertRaises(NativeBiliError) as caught:
                    await self.provider.execute(
                        _request(self.provider, action=VIDEO_DETAIL, arguments=arguments),
                        before_dispatch=lambda: True)
                self.assertEqual(caught.exception.code, "invalid_bili_arguments")

    async def test_revoked_authority_stops_the_call(self):
        with self.assertRaises(NativeBiliError) as caught:
            await self.provider.execute(_request(self.provider), before_dispatch=lambda: False)
        self.assertEqual(caught.exception.code, "host_authority_revoked")

    async def test_closed_provider_stops_declaring_tools(self):
        await self.provider.close()
        with self.assertRaises(NativeBiliError) as caught:
            self.provider.manifest()
        self.assertEqual(caught.exception.code, "bili_provider_stopped")

    # ── 番剧与关注动态：必须真的走一遍 execute() ─────────────────────────
    #
    # 只断言 manifest 里存在是不够的。`_validate` 的兜底分支是 VIDEO_SEARCH 的
    # 校验（要求 keyword），新 action 落在那里会被静默拒掉——测试全绿、线上全空。

    async def test_bangumi_search_reaches_the_plugin(self):
        plugin = self.provider.plugin
        plugin.search_bangumi = AsyncMock(
            return_value=[{"season_id": 7, "title": "某番"}])
        result = await self.provider.execute(
            _request(self.provider, action=BANGUMI_SEARCH, arguments={"keyword": "某番"}),
            before_dispatch=lambda: True)
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(result["effect"], "none")
        self.assertEqual(result["result"]["count"], 1)
        self.assertEqual(plugin.search_bangumi.await_args.args[0], "某番")

    async def test_bangumi_detail_needs_a_target_and_passes_it(self):
        plugin = self.provider.plugin
        plugin.bangumi_detail = AsyncMock(return_value={"season_id": 7, "title": "某番"})
        result = await self.provider.execute(
            _request(self.provider, action=BANGUMI_DETAIL, arguments={"season_id": 7}),
            before_dispatch=lambda: True)
        self.assertEqual(result["result"]["season_id"], 7)
        # 两个都不给就没有目标
        with self.assertRaises(NativeBiliError) as caught:
            await self.provider.execute(
                _request(self.provider, action=BANGUMI_DETAIL, arguments={}),
                before_dispatch=lambda: True)
        self.assertEqual(caught.exception.code, "bili_bangumi_target_missing")

    async def test_bangumi_timeline_accepts_an_empty_argument_set(self):
        plugin = self.provider.plugin
        plugin.bangumi_timeline = AsyncMock(
            return_value=[{"date": "12-09", "episodes": [{"title": "某番"}]}])
        result = await self.provider.execute(
            _request(self.provider, action=BANGUMI_TIMELINE),
            before_dispatch=lambda: True)
        self.assertEqual(result["result"]["count"], 1)

    async def test_bangumi_timeline_rejects_days_out_of_range(self):
        with self.assertRaises(NativeBiliError) as caught:
            await self.provider.execute(
                _request(self.provider, action=BANGUMI_TIMELINE, arguments={"days": 30}),
                before_dispatch=lambda: True)
        self.assertEqual(caught.exception.code, "invalid_bili_arguments")

    async def test_followed_bangumi_is_reachable(self):
        plugin = self.provider.plugin
        plugin.followed_bangumi = AsyncMock(
            return_value=[{"season_id": 7, "title": "某番", "new_episode": "第 4 话"}])
        result = await self.provider.execute(
            _request(self.provider, action=BANGUMI_FOLLOWED),
            before_dispatch=lambda: True)
        self.assertEqual(result["result"]["count"], 1)

    async def test_dynamic_list_returns_items_and_summary(self):
        plugin = self.provider.plugin
        plugin.following_dynamics = AsyncMock(
            return_value={"items": [{"up_name": "老番茄"}], "count": 1, "summary": "老番茄"})
        result = await self.provider.execute(
            _request(self.provider, action=DYNAMIC_LIST, arguments={"limit": 10}),
            before_dispatch=lambda: True)
        self.assertEqual(result["result"]["count"], 1)

    async def test_runtime_errors_become_contract_error_codes(self):
        """runtime 抛的裸异常要翻成契约里的错误码，不能漏出去。"""
        plugin = self.provider.plugin
        plugin.search_bangumi = AsyncMock(
            side_effect=ValueError("bili_bangumi_keyword_missing"))
        with self.assertRaises(NativeBiliError) as caught:
            await self.provider.execute(
                _request(self.provider, action=BANGUMI_SEARCH, arguments={"keyword": "x"}),
                before_dispatch=lambda: True)
        self.assertEqual(caught.exception.code, "bili_bangumi_keyword_missing")
