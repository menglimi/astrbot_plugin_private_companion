"""发动态那个工具：给原文就原样发，没给就让她自己决定。

这个动作是能力里唯一「主人开口就能发」的公开出口，所以除了功能本身，
这里还钉住两件事：写闸门被拒时要如实回报，以及主人给原文时不该被「今天发过一条」
挡住（他说了就发）。
"""

from datetime import datetime, timezone
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest

from astrbot_host.native_extensions.bili.runtime import BiliRuntime
from companion_v2.bili.provider import DYNAMIC_POST, NativeBiliError
from tests.test_bili_native_provider import VERSION, _request

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
DAY = "2026-12-09"


class FakeHost:
    def __init__(self, *, ok=True, allowed=True, draft='{"decision":"post","text":"自己写的一句"}'):
        self.ok, self.allowed, self.draft = ok, allowed, draft
        self.sent, self.prompts = [], []
        self.last_write_refusal = "" if allowed else "今日评论额度已用完"

    def _screen_write(self, kind):
        return self.allowed

    def _note_write_result(self, kind, code):
        return None

    async def _post_dynamic_text(self, text):
        self.sent.append(text)
        return self.ok

    async def _summary_llm_call(self, prompt, *, system_prompt="", max_tokens=0):
        self.prompts.append(prompt)
        return self.draft


class DynamicToolTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._dir = TemporaryDirectory(prefix="bili-dynamic-tool-")
        self.addCleanup(self._dir.cleanup)
        self.host = FakeHost()

    def runtime(self, **config):
        base = {"enabled": True, "auto_dynamic_enabled": True,
                "enabled_write_actions": True}
        base.update(config)
        runtime = BiliRuntime(NS(), base, self._dir.name, None)
        runtime._host = self.host
        return runtime

    async def call(self, runtime, **arguments):
        provider = runtime.build_native(VERSION)
        request = _request(provider, action=DYNAMIC_POST, arguments=arguments)
        return await provider.execute(request, before_dispatch=lambda: True)

    async def test_the_owners_own_words_are_posted_verbatim(self):
        runtime = self.runtime()
        result = await self.call(runtime, text="今天想说的这句话")
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(self.host.sent, ["今天想说的这句话"])
        self.assertEqual(self.host.prompts, [])  # 给了原文就不再让模型写一遍

    async def test_an_explicit_post_is_not_blocked_by_the_daily_limit(self):
        runtime = self.runtime(auto_dynamic_daily_limit=1)
        self.host.sent = []
        runtime.records().record_dynamic(text="先发过一条", posted_at=NOW)
        result = await self.call(runtime, text="他让我再发一条")
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(self.host.sent, ["他让我再发一条"])

    async def test_without_text_she_decides_herself(self):
        runtime = self.runtime()
        runtime.records().record(
            bvid="BV1xx411c7mD", title="夜航船", author="UP", duration_seconds=60,
            local_day=DAY, source="proactive", note="摘要", watched_at=NOW,
            evaluation={"score": 8.0, "review": "看完有点安静"})
        result = await self.call(runtime)
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(self.host.sent, ["自己写的一句"])
        self.assertTrue(self.host.prompts)

    async def test_her_own_decision_to_skip_is_reported(self):
        runtime = self.runtime()
        runtime.records().record(
            bvid="BV1xx411c7mD", title="夜航船", author="UP", duration_seconds=60,
            local_day=DAY, source="proactive", note="摘要", watched_at=NOW,
            evaluation={"score": 8.0, "review": "看完有点安静"})
        self.host.draft = '{"decision":"skip","reason":"没什么想说的"}'
        with self.assertRaises(Exception) as caught:
            await self.call(runtime)
        # 她有话说才发；这次没说，要报成「她跳过了」而不是笼统的失败
        self.assertEqual(getattr(caught.exception, "code", ""), "bili_dynamic_skipped")
        self.assertEqual(self.host.sent, [])

    async def test_a_refused_write_gate_is_reported_not_swallowed(self):
        self.host.allowed = False
        self.host.last_write_refusal = "今日评论额度已用完"
        runtime = self.runtime()
        result = await self.call(runtime, text="这句发不出去")
        self.assertEqual(result["state"], "failed")
        self.assertEqual(result["effect"], "not_committed")
        self.assertIsNone(result["result"])
        self.assertEqual(self.host.sent, [])

    async def test_a_failed_send_is_not_recorded(self):
        self.host.ok = False
        runtime = self.runtime()
        result = await self.call(runtime, text="发不出去")
        self.assertEqual(result["state"], "failed")
        self.assertEqual(result["effect"], "not_committed")
        self.assertEqual(runtime.records().dynamics_on_day(DAY), 0)

    async def test_given_text_longer_than_the_documented_limit_is_refused(self):
        # 声明是「最多 300 字」：超过就该在入参处拒绝，而不是收下再悄悄截断。
        runtime = self.runtime()
        with self.assertRaises(NativeBiliError) as caught:
            await self.call(runtime, text="船" * 1000)
        self.assertEqual(caught.exception.code, "invalid_bili_arguments")
        self.assertEqual(self.host.sent, [])
