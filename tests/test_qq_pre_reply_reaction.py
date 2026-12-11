# -*- coding: utf-8 -*-
"""QQ 表情预回应（NapCat / OneBot v11）离线单测。

不启动 AstrBot、不连 QQ：用 fake event / fake bot 驱动宿主适配模块，
断言「只有命中回复才贴」「动作参数正确」「失败不影响回复」「收尾必撤销」。
"""

from __future__ import annotations

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from astrbot_host import qq_pre_reply_reaction as reaction


class _FakeBot:
    def __init__(self, fail: bool = False):
        self.calls: list[tuple[str, dict]] = []
        self.fail = fail

    async def call_action(self, action: str, **params):
        self.calls.append((action, params))
        if self.fail:
            raise RuntimeError("napcat offline")
        return {"status": "ok", "retcode": 0, "data": {"result": True}}


class _FakeMessageObj:
    def __init__(self, message_id: str, raw: bool = True):
        self.message_id = message_id
        self.raw_message = (
            {"message_id": int(message_id), "time": 1700000000, "self_id": 10001}
            if raw else None
        )


class _FakeEvent:
    def __init__(self, bot, *, wake=True, core=True, platform="aiocqhttp",
                 stopped=False, raw=True, message_id="123456"):
        self.bot = bot
        self.is_wake = wake
        self._stopped = stopped
        self._platform = platform
        self.message_obj = _FakeMessageObj(message_id, raw)
        self._extras: dict = {}
        if core:
            self.set_extra(reaction.CORE_REPLY_CONTEXT_EXTRA_DEFAULT,
                           {"prepared": {"event_ref": "trial"}})

    def get_platform_name(self):
        return self._platform

    def is_stopped(self):
        return self._stopped

    def get_extra(self, key=None, default=None):
        if key is None:
            return self._extras
        return self._extras.get(key, default)

    def set_extra(self, key, value):
        self._extras[key] = value


def _config(**overrides):
    settings = {"enabled": True}
    settings.update(overrides)
    return {"qq_pre_reply_reaction": settings}


async def _settle():
    for _ in range(8):
        await asyncio.sleep(0)


class QQPreReplyReactionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncTearDown(self):
        await reaction.cancel_all_pre_reply_reactions()

    async def test_hit_reaction_set_then_clear(self):
        bot, event = _FakeBot(), _FakeEvent(_FakeBot())
        event.bot = bot
        self.assertTrue(await reaction.apply_pre_reply_reaction(
            event, config=_config(), core_extra_key=reaction.CORE_REPLY_CONTEXT_EXTRA_DEFAULT))
        await _settle()
        self.assertEqual(bot.calls, [(reaction.ACTION, {
            "message_id": 123456, "emoji_id": 212, "set": True, "emoji_type": "1"})])
        self.assertTrue(await reaction.clear_pre_reply_reaction(event))
        self.assertEqual([params["set"] for _, params in bot.calls], [True, False])
        self.assertEqual(bot.calls[1][1]["message_id"], 123456)
        self.assertFalse(await reaction.clear_pre_reply_reaction(event))  # 幂等

    async def test_not_wake_is_ignored(self):
        bot = _FakeBot()
        event = _FakeEvent(bot, wake=False)
        self.assertFalse(await reaction.apply_pre_reply_reaction(event, config=_config()))
        await _settle()
        self.assertEqual(bot.calls, [])

    async def test_companion_scope_ignores_event_without_context(self):
        bot = _FakeBot()
        event = _FakeEvent(bot, core=False)
        self.assertFalse(await reaction.apply_pre_reply_reaction(
            event, config=_config(scope="companion")))
        await _settle()
        self.assertEqual(bot.calls, [])

    async def test_default_scope_all_covers_non_companion_reply(self):
        # 真机回归：is_wake=True 但陪伴小屋未接管（core_reply_context 缺失）时，
        # 默认 all 仍然要在等待 LLM 期间贴表情，这是需求本身。
        bot = _FakeBot()
        event = _FakeEvent(bot, core=False)
        self.assertTrue(await reaction.apply_pre_reply_reaction(event, config=_config()))
        await _settle()
        self.assertEqual(bot.calls[0][1]["set"], True)

    async def test_disabled_non_onebot_bad_emoji_and_stopped(self):
        cases = [
            ("disabled", _config(enabled=False), {}),
            ("non_onebot", _config(), {"platform": "telegram"}),
            ("bad_emoji", _config(emoji_id="not-a-number"), {}),
            ("stopped", _config(), {"stopped": True}),
        ]
        for name, config, kwargs in cases:
            with self.subTest(name=name):
                bot = _FakeBot()
                event = _FakeEvent(bot, **kwargs)
                self.assertFalse(await reaction.apply_pre_reply_reaction(event, config=config))
                await _settle()
                self.assertEqual(bot.calls, [])

    async def test_napcat_failure_is_isolated(self):
        bot = _FakeBot(fail=True)
        event = _FakeEvent(bot)
        self.assertTrue(await reaction.apply_pre_reply_reaction(event, config=_config()))
        await _settle()
        self.assertEqual(len(bot.calls), 1)  # 尝试过贴
        self.assertFalse(await reaction.clear_pre_reply_reaction(event))  # 没贴上就不撤
        self.assertEqual(len(bot.calls), 1)

    async def test_scope_all_and_keep_reaction(self):
        bot = _FakeBot()
        event = _FakeEvent(bot, core=False)  # 别的插件触发的 LLM 回复
        self.assertTrue(await reaction.apply_pre_reply_reaction(
            event, config=_config(scope="all", clear_after_reply=False)))
        await _settle()
        self.assertEqual(len(bot.calls), 1)
        self.assertFalse(await reaction.clear_pre_reply_reaction(event))  # 配置要求保留
        self.assertEqual(len(bot.calls), 1)

    async def test_idempotent_apply_and_fast_reply_race(self):
        bot = _FakeBot()
        event = _FakeEvent(bot)
        self.assertTrue(await reaction.apply_pre_reply_reaction(event, config=_config()))
        self.assertFalse(await reaction.apply_pre_reply_reaction(event, config=_config()))
        # 模拟「模型特别快、回复发出时贴表情的后台任务还没跑完」
        self.assertTrue(await reaction.clear_pre_reply_reaction(event))
        self.assertEqual([params["set"] for _, params in bot.calls], [True, False])

    async def test_message_id_falls_back_to_astrbot_message(self):
        bot = _FakeBot()
        event = _FakeEvent(bot, raw=False, message_id="987654")
        self.assertTrue(await reaction.apply_pre_reply_reaction(event, config=_config()))
        await _settle()
        self.assertEqual(bot.calls[0][1]["message_id"], 987654)
        await reaction.clear_pre_reply_reaction(event)

    async def test_timeout_helper_clears_when_no_reply(self):
        bot = _FakeBot()
        event = _FakeEvent(bot)
        self.assertTrue(await reaction.apply_pre_reply_reaction(event, config=_config()))
        await _settle()
        await reaction._timeout_clear(event, 0.01)
        self.assertEqual([params["set"] for _, params in bot.calls], [True, False])

    def test_read_settings_defaults_and_clamps(self):
        settings = reaction.read_settings({})
        self.assertFalse(settings["enabled"])
        self.assertEqual(settings["emoji_id"], 212)
        self.assertEqual(settings["scope"], "all")
        self.assertEqual(settings["picker_mode"], "auto_jev")
        self.assertEqual(settings["semantics_mode"], "auto")
        self.assertEqual(settings["channel_scope"], "group_only")
        self.assertTrue(settings["turn_note_enabled"])
        self.assertEqual(reaction.read_settings(_config(picker_mode="static"))["picker_mode"], "static")
        self.assertEqual(reaction.read_settings(_config(picker_mode="fixed"))["picker_mode"], "static")
        self.assertEqual(reaction.read_settings(_config(semantics_mode="emotional_keep"))["semantics_mode"], "emotional_keep")
        self.assertEqual(reaction.read_settings(_config(semantics_mode="keep"))["semantics_mode"], "emotional_keep")
        self.assertEqual(reaction.read_settings(_config(semantics_mode="processing_ack"))["semantics_mode"], "processing_ack")
        self.assertEqual(reaction.read_settings(_config(semantics_mode="indicator"))["semantics_mode"], "processing_ack")
        self.assertEqual(reaction.read_settings(_config(channel_scope="all"))["channel_scope"], "all")
        self.assertEqual(reaction.read_settings(_config(timeout_seconds=0))["timeout_seconds"], 5.0)


class _GroupEvent(_FakeEvent):
    def __init__(
        self,
        bot,
        *,
        message_id="2038021728",
        group_id="10001",
        text="哈哈太好笑了吧",
        core=True,
        channel="group",
        umo=None,
        raw_message_type=None,
        msg_type=None,
        is_private=False,
    ):
        super().__init__(bot, wake=True, core=core, platform="aiocqhttp", message_id=str(message_id))
        self.message_str = text
        self._is_private = is_private
        self._group_id = group_id
        if umo is not None:
            self.unified_msg_origin = umo
        elif group_id:
            self.unified_msg_origin = f"onebot_qq:GroupMessage:{group_id}"
        self.message_obj.group_id = group_id
        if msg_type is not None:
            self.message_obj.type = msg_type
        if raw_message_type is not None:
            self.message_obj.raw_message["message_type"] = raw_message_type
        elif group_id:
            self.message_obj.raw_message["message_type"] = "group"
            self.message_obj.raw_message["group_id"] = int(group_id)
        if core:
            self.set_extra(
                reaction.CORE_REPLY_CONTEXT_EXTRA_DEFAULT,
                {"prepared": {"event_ref": "trial", "channel": channel}},
            )

    def get_group_id(self):
        return self._group_id

    def is_private_chat(self):
        return self._is_private

    async def send(self, *args, **kwargs):
        return "sent"

    async def send_streaming(self, *args, **kwargs):
        return "streamed"


class _CountingLayaService:
    def __init__(self, choice: str = "smile", delay: float = 0.0, fail: bool = False):
        self.choice = choice
        self.delay = delay
        self.fail = fail
        self.calls: list[dict] = []

    async def classify_questions(self, state, questions, **kwargs):
        self.calls.append({"state": state, "questions": questions, "kwargs": kwargs})
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise RuntimeError("laya unavailable")
        return {
            "status": "ok",
            "answers": {"qq_reaction_emoji": {"choice": self.choice, "answer_confidence": 0.95}},
        }


class QQEmojiReactionSemanticsAndFixesTests(unittest.IsolatedAsyncioTestCase):
    async def asyncTearDown(self):
        await reaction.cancel_all_pre_reply_reactions()

    async def test_embedding_reaction_reuses_authorized_context_and_never_calls_laya(self):
        event = _GroupEvent(_FakeBot())
        context = SimpleNamespace(key="authorized-qq-window")
        event.get_extra(reaction.CORE_REPLY_CONTEXT_EXTRA_DEFAULT)["prepared"]["context"] = context
        semantics = SimpleNamespace(
            check=Mock(),
            route_qq_pre_reply_reaction=AsyncMock(return_value=(0, "surprised")),
        )
        laya = _CountingLayaService()
        config = _config(picker_mode="embedding")

        self.assertTrue(await reaction.apply_pre_reply_reaction(
            event, config=config, semantic_service=semantics, laya_service=laya))
        self.assertFalse(await reaction.apply_pre_reply_reaction(
            event, config=config, semantic_service=semantics, laya_service=laya))
        entry = event.get_extra(reaction.STATE_EXTRA)
        self.assertTrue(await entry["apply_task"])

        semantics.route_qq_pre_reply_reaction.assert_awaited_once_with(
            context, event.message_str, strict=True)
        self.assertEqual(laya.calls, [])
        self.assertEqual(event.bot.calls[0][1]["emoji_id"], 0)
        self.assertEqual(entry["effective_track"], "emotional_keep")
        self.assertIn("惊讶", reaction.build_kept_reaction_turn_note(event))
        self.assertFalse(await reaction.clear_pre_reply_reaction(event))
        self.assertFalse(await reaction.apply_pre_reply_reaction(
            event, config=config, semantic_service=semantics, laya_service=laya))
        self.assertEqual(len(event.bot.calls), 1)

    async def test_hybrid_abstention_does_not_fall_back_and_requires_authorization(self):
        event = _GroupEvent(_FakeBot())
        laya = _CountingLayaService(choice="smile")
        semantic_route = AsyncMock(return_value=None)
        semantics = SimpleNamespace(check=Mock(), route_qq_pre_reply_reaction=semantic_route)
        settings = reaction.read_settings(_config(picker_mode="hybrid"))

        self.assertEqual(await reaction.pick_pre_reply_emoji(
            event, settings, semantic_service=semantics, laya_service=laya), (None, "hybrid:unavailable"))
        semantic_route.assert_not_called()
        context = SimpleNamespace(key="authorized-qq-window")
        event.get_extra(reaction.CORE_REPLY_CONTEXT_EXTRA_DEFAULT)["prepared"]["context"] = context

        self.assertEqual(await reaction.pick_pre_reply_emoji(
            event, settings, semantic_service=semantics, laya_service=laya), (None, "hybrid:abstain"))
        self.assertEqual(laya.calls, [])
        semantic_route.assert_awaited_once_with(context, event.message_str, strict=False)

        semantic_route.side_effect = RuntimeError("embedding offline")
        self.assertEqual(await reaction.pick_pre_reply_emoji(
            event, settings, semantic_service=semantics, laya_service=laya), (21, "laya:smile"))
        self.assertEqual(len(laya.calls), 1)

        event.set_extra(reaction.TURN_INTENT_BUNDLE_EXTRA, {
            "source": "laya_bundle", "media_request": "qq_bubble_react",
        })
        self.assertEqual(await reaction.pick_pre_reply_emoji(
            event, settings, semantic_service=semantics, laya_service=laya), (None, "bundle:skip_explicit_react"))
        self.assertEqual(semantic_route.await_count, 2)

    async def test_embedding_picker_checks_revocation_and_cancels_on_reply_completion(self):
        for finish_reason in ("revoked", "reply_sent"):
            with self.subTest(finish_reason=finish_reason):
                event = _GroupEvent(_FakeBot())
                context = SimpleNamespace(key="authorized-qq-window")
                event.get_extra(reaction.CORE_REPLY_CONTEXT_EXTRA_DEFAULT)["prepared"]["context"] = context
                started, ready = asyncio.Event(), asyncio.Event()

                async def delayed_pick(context, text, *, strict):
                    started.set()
                    await ready.wait()
                    return 76, "thumbs_up"

                semantics = SimpleNamespace(check=Mock(), route_qq_pre_reply_reaction=delayed_pick)
                self.assertTrue(await reaction.apply_pre_reply_reaction(
                    event, config=_config(picker_mode="embedding"), semantic_service=semantics))
                task = event.get_extra(reaction.STATE_EXTRA)["apply_task"]
                await asyncio.wait_for(started.wait(), 1)
                if finish_reason == "revoked":
                    semantics.check.side_effect = RuntimeError("authorization revoked")
                    ready.set()
                    self.assertFalse(await task)
                else:
                    self.assertFalse(await reaction.clear_pre_reply_reaction(event))
                    self.assertTrue(task.cancelled())
                self.assertEqual(event.bot.calls, [])

    async def test_embedding_prototypes_build_once_and_cache_user_text_per_window(self):
        from companion_v2.decision.prototype_router import PrototypeRouterCache
        from companion_v2.decision.qq_emoji_prototypes import QQ_REACTION_ROUTES
        from companion_v2.expression.semantic_service import SemanticService
        from companion_v2.model_gateway.embedding import EmbeddingGateway

        anchors = {
            text: index
            for index, route in enumerate(QQ_REACTION_ROUTES)
            for text in route.anchors
        }
        first_route = QQ_REACTION_ROUTES[0]
        decline_index = next(i for i, route in enumerate(QQ_REACTION_ROUTES) if route.abstain_route)

        class Port:
            def __init__(self):
                self.batches = []
                self.started, self.ready = asyncio.Event(), asyncio.Event()

            def binding(self, provider_id, kind):
                return "test-embedding-model"

            async def embed(self, provider_id, texts):
                self.batches.append(tuple(texts))
                self.started.set()
                await self.ready.wait()
                vectors = []
                for text in texts:
                    index = anchors.get(text, decline_index if text == "普通问答" else 0)
                    vector = [0.0] * len(QQ_REACTION_ROUTES)
                    vector[index] = 1.0
                    vectors.append(vector)
                return vectors

        port = Port()
        cache = PrototypeRouterCache()
        service = SimpleNamespace(
            check=Mock(),
            store=SimpleNamespace(settings=lambda: {"enabled": True, "embedding_provider": "test", "batch_size": 64}),
            gateway=EmbeddingGateway(port),
            _qq_reaction_routers=cache,
        )
        context_a = SimpleNamespace(key="window-a")
        context_b = SimpleNamespace(key="window-b")

        async def pick(context, text):
            return await SemanticService.route_qq_pre_reply_reaction(service, context, text, strict=True)

        waiter = asyncio.create_task(pick(context_a, "今天搞定了"))
        try:
            await asyncio.wait_for(port.started.wait(), 1)
            waiter.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await waiter
            port.ready.set()
            self.assertEqual(await pick(context_a, "今天搞定了"), (76, first_route.name))
            self.assertEqual(await pick(context_b, "今天搞定了"), (76, first_route.name))
            self.assertEqual(await pick(context_a, "今天搞定了"), (76, first_route.name))
            self.assertIsNone(await pick(context_a, "普通问答"))

            anchor_batches = [batch for batch in port.batches if batch[0] in anchors]
            self.assertLessEqual(max(map(len, anchor_batches)), 32)
            self.assertCountEqual([text for batch in anchor_batches for text in batch], anchors.keys())
            self.assertEqual(port.batches.count(("今天搞定了",)), 2)
        finally:
            await cache.cancel_pending()

    # --- 1. Dual-track semantics: processing_ack vs emotional_keep + auto compat ---

    async def test_processing_ack_track_uses_neutral_emoji_skips_laya_and_clears_after_reply(self):
        from companion_v2.decision.turn_intent_bundle import TurnIntentBundle

        # 1a) Standard QQ neutral 212 (托腮)
        bot = _FakeBot()
        event = _GroupEvent(bot, text="太棒了拿 offer 啦！")
        event.set_extra(
            reaction.TURN_INTENT_BUNDLE_EXTRA,
            TurnIntentBundle(turn_posture="playful", turn_tone="playful", source="laya_bundle"),
        )
        laya = _CountingLayaService(choice="celebrate")
        cfg = _config(semantics_mode="processing_ack", picker_mode="auto_jev", emoji_id=212, clear_after_reply=True)

        self.assertTrue(await reaction.apply_pre_reply_reaction(event, config=cfg, laya_service=laya))
        await _settle()
        self.assertEqual(laya.calls, [])
        self.assertEqual(
            bot.calls,
            [(reaction.ACTION, {"message_id": 2038021728, "emoji_id": 212, "set": True, "emoji_type": "1"})],
        )
        # Neutral indicator must NOT emit kept-reaction footnote to the LLM.
        self.assertEqual(reaction.build_kept_reaction_turn_note(event), "")
        self.assertTrue(await reaction.clear_pre_reply_reaction(event, reason="reply_sent"))
        self.assertEqual(
            bot.calls[1],
            (reaction.ACTION, {"message_id": 2038021728, "emoji_id": 212, "set": False, "emoji_type": "1"}),
        )

        # 1b) Unicode neutral indicator 👀 (128064) and ⏳ (9203) auto-select emoji_type="2"
        for codepoint in (128064, 9203):
            with self.subTest(unicode_ack=codepoint):
                ubot = _FakeBot()
                uev = _GroupEvent(ubot)
                ucfg = _config(semantics_mode="processing_ack", emoji_id=codepoint, clear_after_reply=True)
                self.assertTrue(await reaction.apply_pre_reply_reaction(uev, config=ucfg))
                await _settle()
                self.assertEqual(ubot.calls[0][1]["emoji_id"], codepoint)
                self.assertEqual(ubot.calls[0][1]["emoji_type"], "2")
                self.assertTrue(await reaction.clear_pre_reply_reaction(uev, reason="reply_sent"))
                self.assertEqual(ubot.calls[1][1]["set"], False)
                self.assertEqual(ubot.calls[1][1]["emoji_type"], "2")

    async def test_emotional_keep_and_auto_compat_never_retract_emotional_reactions(self):
        from companion_v2.decision.turn_intent_bundle import TurnIntentBundle

        # Legacy production config: picker_mode="auto_jev", clear_after_reply=True, no semantics_mode.
        legacy_cfg = _config(picker_mode="auto_jev", clear_after_reply=True, emoji_id=212)
        bot = _FakeBot()
        event = _GroupEvent(bot, text="哈哈哈好可爱")
        event.set_extra(
            reaction.TURN_INTENT_BUNDLE_EXTRA,
            TurnIntentBundle(turn_posture="playful", turn_tone="playful", source="laya_bundle"),
        )
        self.assertTrue(await reaction.apply_pre_reply_reaction(event, config=legacy_cfg))
        await _settle()
        self.assertEqual(bot.calls[0][1]["emoji_id"], 21)
        self.assertEqual(bot.calls[0][1]["set"], True)
        # Replying must NOT retract the emotional reaction!
        self.assertFalse(await reaction.clear_pre_reply_reaction(event, reason="reply_sent"))
        self.assertEqual(len(bot.calls), 1)
        self.assertNotIn(id(event), reaction._PENDING)

        # Explicit emotional_keep also never retracts on timeout or shutdown, and cleans up _PENDING.
        bot2 = _FakeBot()
        event2 = _GroupEvent(bot2, text="帮我听首歌")
        explicit_cfg = _config(semantics_mode="emotional_keep", picker_mode="static", emoji_id=76, clear_after_reply=True)
        self.assertTrue(await reaction.apply_pre_reply_reaction(event2, config=explicit_cfg))
        await _settle()
        self.assertEqual(bot2.calls[0][1]["emoji_id"], 76)
        await reaction._timeout_clear(event2, 0.01)
        self.assertEqual(len(bot2.calls), 1)
        self.assertNotIn(id(event2), reaction._PENDING)

    # --- 2. Dynamic applied_emoji_id coordination (same/different/race) ---

    async def test_dynamic_applied_emoji_coordination_and_races(self):
        import json
        from types import SimpleNamespace as NS
        from unittest.mock import AsyncMock

        from astrbot_host.core_reply import prepare_core_reply_event, restore_core_reply_event
        from astrbot_host.qq_emoji_react import QQEmojiReactTool
        from companion_v2.foundation.outcome import Outcome

        def _prep_tool_event(ev, *, quotes=()):
            prepare_core_reply_event(
                ev,
                {"channel": "group", "native_input": NS(quotes=quotes)},
                authorize=AsyncMock(return_value=Outcome.success(True)),
            )
            self.addCleanup(restore_core_reply_event, ev)
            return QQEmojiReactTool(ev), NS(context=NS(event=ev))

        # 2a) False-negative bug fix: pre-reply dynamically picked 21 (NOT static 212),
        #     forced processing_ack-like clearing via entry settings; LLM sticks same 21 -> MUST preserve 21!
        bot_same = _FakeBot()
        ev_same = _GroupEvent(bot_same, message_id="-9001")
        tool_same, ctx_same = _prep_tool_event(ev_same)
        ev_same.set_extra(
            reaction.STATE_EXTRA,
            {
                "bot": bot_same,
                "message_id": -9001,
                "settings": reaction.read_settings(_config(semantics_mode="processing_ack", emoji_id=212, clear_after_reply=True)),
                "applied_emoji_id": 21,
                "applied_emoji_type": "1",
                "picker_source": "laya:smile",
                "effective_track": "processing_ack",
                "preserved_emojis": set(),
                "superseded_by_tool": False,
                "send_started": True,
                "applied": True,
                "cleared": False,
                "clear_finished": False,
                "removed": False,
                "apply_task": None,
                "timeout_task": None,
            },
        )
        res_same = json.loads(await tool_same.call(ctx_same, emoji="微笑"))
        self.assertTrue(res_same["ok"], res_same)
        self.assertEqual(res_same["emoji_id"], 21)
        self.assertFalse(await reaction.clear_pre_reply_reaction(ev_same, reason="reply_sent"))
        # Only the tool's set=True call; zero set=False removal of 21!
        self.assertEqual(
            bot_same.calls,
            [(reaction.ACTION, {"message_id": -9001, "emoji_id": 21, "set": True, "emoji_type": "1"})],
        )

        # 2b) False-positive bug fix: pre-reply dynamically picked 124 (OK) while static fallback is 212;
        #     LLM sticks 212 -> MUST replace 124 (not falsely preserve 124 because settings.emoji_id == 212)!
        bot_diff = _FakeBot()
        ev_diff = _GroupEvent(bot_diff, message_id="-9002")
        tool_diff, ctx_diff = _prep_tool_event(ev_diff)
        laya_ok = _CountingLayaService(choice="ok")
        self.assertTrue(await reaction.apply_pre_reply_reaction(
            ev_diff, config=_config(emoji_id=212, picker_mode="auto_jev"), laya_service=laya_ok,
        ))
        await _settle()
        self.assertEqual(bot_diff.calls[0][1]["emoji_id"], 124)

        res_diff = json.loads(await tool_diff.call(ctx_diff, emoji="212"))
        self.assertTrue(res_diff["ok"], res_diff)
        # Bubble now has 212 set=True, AND old pre-reply 124 immediately replaced (set=False)!
        self.assertEqual(bot_diff.calls[1][1], {"message_id": -9002, "emoji_id": 212, "set": True, "emoji_type": "1"})
        self.assertEqual(bot_diff.calls[2][1], {"message_id": -9002, "emoji_id": 124, "set": False, "emoji_type": "1"})
        # After reply finishes, 212 stays untouched and no duplicate set=False happens.
        self.assertFalse(await reaction.clear_pre_reply_reaction(ev_diff, reason="reply_sent"))
        self.assertEqual(len(bot_diff.calls), 3)

        # 2c) Emotional replace: pre-reply stuck 21 (smile), user asked for 66 (爱心) -> 21 replaced cleanly!
        bot_rep = _FakeBot()
        ev_rep = _GroupEvent(bot_rep, message_id="-9003")
        tool_rep, ctx_rep = _prep_tool_event(ev_rep)
        self.assertTrue(await reaction.apply_pre_reply_reaction(
            ev_rep, config=_config(semantics_mode="emotional_keep", emoji_id=21, picker_mode="static"),
        ))
        await _settle()
        res_rep = json.loads(await tool_rep.call(ctx_rep, emoji="66"))
        self.assertTrue(res_rep["ok"], res_rep)
        self.assertEqual(
            [(p["emoji_id"], p["set"]) for _, p in bot_rep.calls],
            [(21, True), (66, True), (21, False)],
        )
        self.assertFalse(await reaction.clear_pre_reply_reaction(ev_rep, reason="reply_sent"))
        self.assertEqual(len(bot_rep.calls), 3)

        # 2d) In-flight Laya picker race: LLM sticks 66 BEFORE slow Laya picker returns -> pre-reply cancelled!
        bot_race = _FakeBot()
        ev_race = _GroupEvent(bot_race, message_id="-9004")
        tool_race, ctx_race = _prep_tool_event(ev_race)
        slow_laya = _CountingLayaService(choice="ok", delay=0.15)
        self.assertTrue(await reaction.apply_pre_reply_reaction(
            ev_race, config=_config(picker_mode="auto_jev"), laya_service=slow_laya,
        ))
        await asyncio.sleep(0.01)
        res_race = json.loads(await tool_race.call(ctx_race, emoji="爱心"))
        self.assertTrue(res_race["ok"], res_race)
        await asyncio.sleep(0.2)
        self.assertEqual(
            [(p["emoji_id"], p["set"]) for _, p in bot_race.calls],
            [(66, True)],
        )

        # 2d-2) In-flight slow OneBot set=True race: pre-reply already dispatched 124 on wire,
        #       LLM sticks 66 before 124 returns -> slow 124 self-compensates with set=False!
        class _SlowApplyBot(_FakeBot):
            async def call_action(self, action: str, **params):
                if params.get("emoji_id") == 124 and params.get("set") is True:
                    await asyncio.sleep(0.12)
                return await super().call_action(action, **params)

        bot_slow = _SlowApplyBot()
        ev_slow = _GroupEvent(bot_slow, message_id="-9006")
        tool_slow, ctx_slow = _prep_tool_event(ev_slow)
        self.assertTrue(await reaction.apply_pre_reply_reaction(
            ev_slow, config=_config(semantics_mode="emotional_keep", picker_mode="static", emoji_id=124),
        ))
        await asyncio.sleep(0.02)
        res_slow = json.loads(await tool_slow.call(ctx_slow, emoji="66"))
        self.assertTrue(res_slow["ok"], res_slow)
        await asyncio.sleep(0.18)
        self.assertEqual(
            [(p["emoji_id"], p["set"]) for _, p in bot_slow.calls],
            [(66, True), (124, True), (124, False)],
        )

        # 2e) LLM explicitly removes same emoji (set=False) -> clear_pre_reply_reaction avoids duplicate set=False.
        bot_unreact = _FakeBot()
        ev_unreact = _GroupEvent(bot_unreact, message_id="-9007")
        tool_unreact, ctx_unreact = _prep_tool_event(ev_unreact)
        self.assertTrue(await reaction.apply_pre_reply_reaction(
            ev_unreact, config=_config(semantics_mode="processing_ack", emoji_id=212, clear_after_reply=True),
        ))
        await _settle()
        res_unreact = json.loads(await tool_unreact.call(ctx_unreact, emoji="212", set=False))
        self.assertTrue(res_unreact["ok"], res_unreact)
        self.assertFalse(await reaction.clear_pre_reply_reaction(ev_unreact, reason="reply_sent"))
        self.assertEqual(
            [(p["emoji_id"], p["set"]) for _, p in bot_unreact.calls],
            [(212, True), (212, False)],
        )

        # 2f) Different quoted message_id must NOT touch trigger message's pre-reply reaction.
        bot_quote = _FakeBot()
        ev_quote = _GroupEvent(bot_quote, message_id="-9005")
        tool_quote, ctx_quote = _prep_tool_event(ev_quote, quotes=(NS(message_id="-7777"),))
        self.assertTrue(await reaction.apply_pre_reply_reaction(
            ev_quote, config=_config(semantics_mode="emotional_keep", picker_mode="static", emoji_id=76),
        ))
        await _settle()
        res_quote = json.loads(await tool_quote.call(ctx_quote, emoji="爱心", message_id="-7777"))
        self.assertTrue(res_quote["ok"], res_quote)
        self.assertEqual(
            [(p["message_id"], p["emoji_id"], p["set"]) for _, p in bot_quote.calls],
            [(-9005, 76, True), (-7777, 66, True)],
        )

    # --- 3. Official QQ emoji IDs verified & zero 14 death smile in positive pool ---

    def test_verified_qq_official_emoji_ids_and_no_death_smile_14(self):
        from astrbot_host.qq_emoji_react import resolve_qq_emoji

        self.assertEqual(reaction.MOOD_EMOJI_MAP["thinking"], 212)
        self.assertEqual(reaction.MOOD_EMOJI_MAP["ok"], 124)
        self.assertEqual(reaction.MOOD_EMOJI_MAP["thumbs_up"], 76)
        self.assertEqual(reaction.MOOD_EMOJI_MAP["celebrate"], 320)
        self.assertEqual(reaction.MOOD_EMOJI_MAP["surprised"], 0)
        self.assertEqual(reaction.MOOD_EMOJI_MAP["smile"], 21)
        self.assertIsNone(reaction.MOOD_EMOJI_MAP["skip"])
        # Death smile 14 must never appear in the default pre-reply mood pool!
        self.assertNotIn(14, reaction.MOOD_EMOJI_MAP.values())
        self.assertNotIn(324, reaction.MOOD_EMOJI_MAP.values())
        self.assertNotIn(351, reaction.MOOD_EMOJI_MAP.values())
        self.assertNotIn(319, reaction.MOOD_EMOJI_MAP.values())

        expected_aliases = {
            "ok": (124, "1"),
            "收到": (124, "1"),
            "👌": (124, "1"),
            "吃糖": (324, "1"),
            "赞": (76, "1"),
            "点赞": (76, "1"),
            "厉害": (76, "1"),
            "666": (76, "1"),
            "👍": (76, "1"),
            "敲敲": (351, "1"),
            "庆祝": (320, "1"),
            "🎉": (320, "1"),
            "比心": (319, "1"),
            "爱心": (66, "1"),
            "打勾": (9989, "2"),
            "完成": (9989, "2"),
            "check": (9989, "2"),
            "✅": (9989, "2"),
            "疑问": (32, "1"),
            "❓": (32, "1"),
            "微笑": (21, "1"),
            "开心": (21, "1"),
            "smile": (21, "1"),
            "happy": (21, "1"),
            "😊": (21, "1"),
            "🙂": (21, "1"),
            # Classic 14 remains reachable ONLY when explicitly named or given numerically.
            "死亡微笑": (14, "1"),
            "14": (14, "1"),
            "👀": (128064, "2"),
            "⏳": (9203, "2"),
        }
        for alias, expected in expected_aliases.items():
            with self.subTest(alias=alias):
                self.assertEqual(resolve_qq_emoji(alias), expected)

    # --- 4. 0ms TurnIntentBundle reuse via canonical laya_ keys ---

    async def test_reuses_canonical_laya_turn_intent_bundle_with_zero_extra_laya_calls(self):
        from astrbot_host.turn_intent_router import TURN_INTENT_BUNDLE_EXTRA
        from companion_v2.decision.turn_intent_bundle import TurnIntentBundle

        self.assertEqual(reaction.TURN_INTENT_BUNDLE_EXTRA, TURN_INTENT_BUNDLE_EXTRA)

        # 4a) Canonical event extra _companion_v2_laya_turn_bundle
        laya = _CountingLayaService(choice="celebrate")
        bot = _FakeBot()
        ev = _GroupEvent(bot, text="哈哈哈")
        ev.set_extra(
            TURN_INTENT_BUNDLE_EXTRA,
            TurnIntentBundle(turn_posture="playful", turn_tone="playful", source="laya_bundle"),
        )
        self.assertTrue(await reaction.apply_pre_reply_reaction(ev, config=_config(), laya_service=laya))
        await _settle()
        self.assertEqual(laya.calls, [])
        self.assertEqual(bot.calls[0][1]["emoji_id"], 21)
        self.assertEqual(ev.get_extra(reaction.STATE_EXTRA)["picker_source"], "bundle:smile")

        # 4b) Canonical prepared["laya_turn_bundle"] (both dataclass and serialized mapping)
        for bundle_obj in (
            TurnIntentBundle(turn_posture="casual", turn_tone="warm", source="laya_bundle"),
            {"source": "laya_bundle", "turn_posture": "casual", "turn_tone": "warm", "media_request": "none"},
        ):
            with self.subTest(bundle_type=type(bundle_obj).__name__):
                bot2 = _FakeBot()
                ev2 = _GroupEvent(bot2, text="谢谢你呀")
                ev2.get_extra(reaction.CORE_REPLY_CONTEXT_EXTRA_DEFAULT)["prepared"]["laya_turn_bundle"] = bundle_obj
                self.assertTrue(await reaction.apply_pre_reply_reaction(ev2, config=_config(), laya_service=laya))
                await _settle()
                self.assertEqual(laya.calls, [])
                self.assertEqual(bot2.calls[0][1]["emoji_id"], 76)

        # 4c) Explicit qq_bubble_react or heated group mood skips pre-reply cleanly (0 OneBot, 0 Laya calls)
        for skip_bundle in (
            TurnIntentBundle(turn_posture="casual", turn_tone="neutral", media_request="qq_bubble_react", source="laya_bundle"),
            TurnIntentBundle(turn_posture="casual", turn_tone="neutral", group_mood="heated", source="laya_bundle"),
            TurnIntentBundle(turn_posture="distressed", turn_tone="upset", source="laya_bundle"),
        ):
            with self.subTest(skip_bundle=skip_bundle):
                bot_skip = _FakeBot()
                ev_skip = _GroupEvent(bot_skip, text="测试跳过")
                ev_skip.set_extra(TURN_INTENT_BUNDLE_EXTRA, skip_bundle)
                self.assertFalse(await reaction.apply_pre_reply_reaction(ev_skip, config=_config(), laya_service=laya))
                await _settle()
                self.assertEqual(bot_skip.calls, [])
                self.assertEqual(laya.calls, [])

    # --- 5. Private chat graceful skip + KV-Cache-safe ephemeral turn note ---

    async def test_private_chat_gracefully_skips_set_msg_emoji_like(self):
        from types import SimpleNamespace as NS

        private_cases = [
            ("raw_message_private", {"group_id": None, "umo": "", "raw_message_type": "private", "channel": ""}),
            ("friend_umo", {"group_id": None, "umo": "onebot_qq:FriendMessage:88888", "channel": ""}),
            ("msg_type_enum", {"group_id": None, "umo": "", "msg_type": NS(value="FriendMessage"), "channel": ""}),
            ("is_private_chat", {"group_id": None, "umo": "", "is_private": True, "channel": ""}),
            ("prepared_private", {"group_id": None, "umo": "", "channel": "private"}),
        ]
        for label, kwargs in private_cases:
            with self.subTest(case=label):
                bot = _FakeBot(fail=True)  # Would fail with ActionFailed if ever called!
                ev = _GroupEvent(bot, **kwargs)
                self.assertFalse(await reaction.apply_pre_reply_reaction(ev, config=_config()))
                await _settle()
                self.assertEqual(bot.calls, [])

        # Explicit channel_scope="all" still permits private if a user opts in.
        bot_opt = _FakeBot()
        ev_opt = _GroupEvent(bot_opt, group_id=None, umo="onebot_qq:FriendMessage:88888", channel="private")
        self.assertTrue(await reaction.apply_pre_reply_reaction(ev_opt, config=_config(channel_scope="all")))
        await _settle()
        self.assertEqual(len(bot_opt.calls), 1)

    async def test_ephemeral_turn_note_only_for_kept_emotional_and_zero_kv_cache_drift(self):
        from types import SimpleNamespace as NS

        from astrbot_host.kv_prefix_drift_guard import KVPrefixDriftGuard, observe_core_request_kv_prefix_drift
        from astrbot_host.turn_intent_router import TURN_INTENT_BUNDLE_EXTRA
        from companion_v2.decision.turn_intent_bundle import TurnIntentBundle

        static_system_prompt = "【角色稳定档案】\n你是测试陪伴角色。"
        guard = KVPrefixDriftGuard()

        def _make_req():
            return NS(system_prompt=static_system_prompt, func_tool=None, extra_user_content_parts=[])

        # 5a) Baseline turn without reaction
        req_base = _make_req()
        ev_base = _GroupEvent(_FakeBot(), message_id="1001")
        ev_base.get_extra(reaction.CORE_REPLY_CONTEXT_EXTRA_DEFAULT)["prepared"]["origin_key"] = "g:10001"
        self.assertFalse(reaction.inject_pre_reply_reaction_turn_note(ev_base, req_base))
        self.assertEqual(req_base.extra_user_content_parts, [])
        obs_base = observe_core_request_kv_prefix_drift(guard, ev_base, req_base)

        # 5b) Kept emotional reaction -> ephemeral TextPart in extra_user_content_parts, 0 system_prompt drift!
        bot_emo = _FakeBot()
        ev_emo = _GroupEvent(bot_emo, message_id="1002", text="哈哈太好笑了")
        ev_emo.get_extra(reaction.CORE_REPLY_CONTEXT_EXTRA_DEFAULT)["prepared"]["origin_key"] = "g:10001"
        ev_emo.set_extra(
            TURN_INTENT_BUNDLE_EXTRA,
            TurnIntentBundle(turn_posture="playful", turn_tone="playful", source="laya_bundle"),
        )
        self.assertTrue(await reaction.apply_pre_reply_reaction(ev_emo, config=_config()))
        await _settle()

        req_emo = _make_req()
        self.assertTrue(reaction.inject_pre_reply_reaction_turn_note(ev_emo, req_emo))
        # Idempotent re-injection must replace rather than duplicate.
        self.assertTrue(reaction.inject_pre_reply_reaction_turn_note(ev_emo, req_emo))
        self.assertEqual(len(req_emo.extra_user_content_parts), 1)
        note_text = req_emo.extra_user_content_parts[0].text
        self.assertIn("可爱微笑", note_text)
        self.assertIn("qq_pre_reply_reaction", note_text)
        self.assertEqual(req_emo.system_prompt, static_system_prompt)
        obs_emo = observe_core_request_kv_prefix_drift(guard, ev_emo, req_emo)
        self.assertFalse(obs_emo.system_drifted)
        self.assertFalse(obs_emo.tools_drifted)
        self.assertEqual(obs_emo.system_hash, obs_base.system_hash)

        # 5c) processing_ack indicator -> NO footnote injected!
        bot_ack = _FakeBot()
        ev_ack = _GroupEvent(bot_ack, message_id="1003")
        self.assertTrue(await reaction.apply_pre_reply_reaction(
            ev_ack, config=_config(semantics_mode="processing_ack", emoji_id=212),
        ))
        await _settle()
        req_ack = _make_req()
        self.assertFalse(reaction.inject_pre_reply_reaction_turn_note(ev_ack, req_ack))
        self.assertEqual(req_ack.extra_user_content_parts, [])

        # 5d) Failed OneBot apply -> NO footnote (never lie to the model!)
        bot_fail = _FakeBot(fail=True)
        ev_fail = _GroupEvent(bot_fail, message_id="1004")
        ev_fail.set_extra(
            TURN_INTENT_BUNDLE_EXTRA,
            TurnIntentBundle(turn_posture="playful", turn_tone="playful", source="laya_bundle"),
        )
        self.assertTrue(await reaction.apply_pre_reply_reaction(ev_fail, config=_config()))
        await _settle()
        req_fail = _make_req()
        self.assertFalse(reaction.inject_pre_reply_reaction_turn_note(ev_fail, req_fail))
        self.assertEqual(req_fail.extra_user_content_parts, [])

        # 5e) turn_note_enabled=False -> NO footnote!
        bot_off = _FakeBot()
        ev_off = _GroupEvent(bot_off, message_id="1005")
        ev_off.set_extra(
            TURN_INTENT_BUNDLE_EXTRA,
            TurnIntentBundle(turn_posture="playful", turn_tone="playful", source="laya_bundle"),
        )
        self.assertTrue(await reaction.apply_pre_reply_reaction(ev_off, config=_config(turn_note_enabled=False)))
        await _settle()
        req_off = _make_req()
        self.assertFalse(reaction.inject_pre_reply_reaction_turn_note(ev_off, req_off))
        self.assertEqual(req_off.extra_user_content_parts, [])


if __name__ == "__main__":
    unittest.main()
