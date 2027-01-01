"""Comprehensive tests for Wave 7 Smart Group Repeat Interruption (3-pillar architecture)."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from astrbot_host.aux_llm import resolve_thinking_effort_kwargs, safe_aux_text_chat
from astrbot_host.configuration_api import ConfigurationWebAPI
from astrbot_host.group_repeat import (
    GroupRepeatRuntime,
    build_interrupt_prompts,
    parse_prewarm_lines,
    resolve_group_repeat_provider,
    sanitize_interrupt_line,
)
from companion_v2.configuration.models import ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.conversation.group_timing import RepeatPolicy, repeat_decision, repeat_signature
from companion_v2.conversation.participation import (
    CONFIG_DEFAULTS,
    CONFIG_GROUP,
    GROUP_REPEAT_INTERRUPT_MODES,
    GROUP_REPEAT_INTERRUPT_THINKING_EFFORTS,
    GroupParticipationConfigurationOwner,
    MAX_INTERRUPT_LINES,
    MAX_INTERRUPT_TEXT,
    MAX_INTERRUPT_TEXT_TOTAL,
    configuration_fields,
    group_participation_settings,
    parse_interrupt_text_pool,
    validate_interrupt_mode,
    validate_interrupt_provider_id,
    validate_interrupt_text,
    validate_interrupt_thinking_effort,
    validate_interrupt_timeout_seconds,
)
from companion_v2.conversation.repeat_actions import (
    GroupRepeatActions,
    MAX_RECENT_INTERRUPTS,
    choose_non_repeating_line,
)
from companion_v2.decision.turn_intent_bundle import TurnIntentBundle
from tests.group_host_support import GroupFixture, group_config
from tests.test_main_no_reply import ENTRY


class _FakeTextProvider:
    """Minimal AstrBot-like chat provider recording every text_chat call."""

    def __init__(
        self,
        provider_id: str,
        *,
        model: str = "fake-chat-model",
        reply: str | list[str] = "好啦好啦别刷屏啦",
        delay: float = 0.0,
        gate: asyncio.Event | None = None,
        accepts_reasoning_effort: bool = True,
        raise_error: Exception | None = None,
    ):
        self.provider_id = provider_id
        self.model = model
        self.provider_config = {"id": provider_id, "model": model}
        self._replies = list(reply) if isinstance(reply, list) else [reply]
        self._delay = delay
        self._gate = gate
        self._raise_error = raise_error
        self.calls: list[dict] = []
        self.started_events: list[asyncio.Event] = []
        if not accepts_reasoning_effort:
            self.text_chat = self._text_chat_no_effort

    def meta(self):
        return {"id": self.provider_id}

    def get_model(self):
        return self.model

    def _next_reply(self) -> str:
        idx = min(len(self.calls) - 1, len(self._replies) - 1)
        return self._replies[max(0, idx)]

    async def text_chat(self, prompt="", system_prompt="", contexts=None, max_tokens=None, **kwargs):
        ev = asyncio.Event()
        self.started_events.append(ev)
        self.calls.append({
            "prompt": prompt,
            "system_prompt": system_prompt,
            "contexts": list(contexts or ()),
            "max_tokens": max_tokens,
            **kwargs,
        })
        ev.set()
        if self._gate is not None:
            await self._gate.wait()
        if self._delay > 0:
            await asyncio.sleep(self._delay)
        if self._raise_error is not None:
            raise self._raise_error
        return NS(completion_text=self._next_reply())

    async def _text_chat_no_effort(self, prompt="", system_prompt="", contexts=None, max_tokens=None):
        self.calls.append({
            "prompt": prompt,
            "system_prompt": system_prompt,
            "contexts": list(contexts or ()),
            "max_tokens": max_tokens,
        })
        return NS(completion_text=self._next_reply())


class ValidationAndPureLogicTests(unittest.TestCase):
    def test_multiline_pool_parsing_and_legacy_single_line_compat(self):
        self.assertEqual(CONFIG_DEFAULTS["group_repeat_interrupt_text"], "禁止复读")
        self.assertEqual(CONFIG_DEFAULTS["group_repeat_interrupt_mode"], "pool")
        self.assertEqual(CONFIG_DEFAULTS["group_repeat_interrupt_provider_id"], "")
        self.assertEqual(CONFIG_DEFAULTS["group_repeat_interrupt_thinking_effort"], "follow")
        self.assertEqual(CONFIG_DEFAULTS["group_repeat_interrupt_timeout_seconds"], 8.0)
        self.assertTrue(CONFIG_DEFAULTS["group_repeat_interrupt_speculative_prefetch"])
        self.assertTrue(CONFIG_DEFAULTS["group_repeat_interrupt_prewarm_enabled"])
        self.assertEqual(CONFIG_DEFAULTS["group_repeat_interrupt_cancel_after_other_msgs"], 2)
        self.assertTrue(CONFIG_DEFAULTS["group_repeat_interrupt_quote_on_interleave"])

        self.assertEqual(parse_interrupt_text_pool("禁止复读"), ("禁止复读",))
        self.assertEqual(
            parse_interrupt_text_pool("  第一句 \r\n\n 第二句 \n第一句\n  第三句  "),
            ("第一句", "第二句", "第三句"),
        )
        self.assertEqual(validate_interrupt_text("第一句\n第二句\n第三句"), "第一句\n第二句\n第三句")
        twenty = "\n".join(f"打断句{i}" for i in range(MAX_INTERRUPT_LINES))
        self.assertEqual(validate_interrupt_text(twenty), twenty)

        for bad in (
            "",
            "   \n  \r\n ",
            "bad\x07bell",
            "bad\ttab",
            "bad\x00null",
            "bad\x7fdel",
            "x" * (MAX_INTERRUPT_TEXT + 1),
            "\n".join(f"行{i}" for i in range(MAX_INTERRUPT_LINES + 1)),
            "x" * (MAX_INTERRUPT_TEXT_TOTAL + 1),
        ):
            with self.subTest(bad=repr(bad)):
                with self.assertRaises(ConfigurationError):
                    validate_interrupt_text(bad)

    def test_new_knobs_validators_and_repeat_policy_multiline(self):
        for mode in GROUP_REPEAT_INTERRUPT_MODES:
            self.assertEqual(validate_interrupt_mode(mode), mode)
        with self.assertRaises(ConfigurationError):
            validate_interrupt_mode("invalid")

        for effort in GROUP_REPEAT_INTERRUPT_THINKING_EFFORTS:
            self.assertEqual(validate_interrupt_thinking_effort(effort), effort)
        with self.assertRaises(ConfigurationError):
            validate_interrupt_thinking_effort("turbo")

        self.assertEqual(validate_interrupt_provider_id(""), "")
        self.assertEqual(validate_interrupt_provider_id("openai-fast"), "openai-fast")
        with self.assertRaises(ConfigurationError):
            validate_interrupt_provider_id("bad\nid")
        with self.assertRaises(ConfigurationError):
            validate_interrupt_provider_id("x" * 129)

        self.assertEqual(validate_interrupt_timeout_seconds(1.0), 1.0)
        self.assertEqual(validate_interrupt_timeout_seconds(8.5), 8.5)
        self.assertEqual(validate_interrupt_timeout_seconds(30.0), 30.0)
        for bad_timeout in (0.5, 30.5, True, False, float("nan"), float("inf"), "8"):
            with self.assertRaises(ConfigurationError):
                validate_interrupt_timeout_seconds(bad_timeout)

        policy = RepeatPolicy(interrupt_text="别刷屏啦\n歇一歇吧", follow_probability=0.1, interrupt_probability=0.8)
        decision = repeat_decision(
            policy,
            {"signature": "哈哈", "text": "哈哈", "count": 4, "distinct": 4},
        )
        self.assertEqual(decision["action"], "interrupt")
        self.assertEqual(decision["text"], "别刷屏啦")
        for bad in ("", "\n", "   \n  ", "bad\x07line"):
            with self.subTest(interrupt_text=repr(bad)):
                with self.assertRaises(ValueError):
                    RepeatPolicy(interrupt_text=bad)

    def test_choose_non_repeating_line_never_repeats_consecutive_and_respects_echo_guard(self):
        pool = ("句一", "句二", "句三")
        recent: list[str] = []
        picked_seq: list[str] = []
        for _ in range(12):
            line = choose_non_repeating_line(pool, recent)
            if picked_seq:
                self.assertNotEqual(line, picked_seq[-1])
            picked_seq.append(line)
            recent = [x for x in recent if x != line][-5:] + [line]
        # First 3 picks cover all 3 distinct lines without any repeat.
        self.assertEqual(len(set(picked_seq[:3])), 3)

        # Echo guard avoids picking a line whose repeat_signature equals the burst.
        chosen = choose_non_repeating_line(("哈哈！", "停一停吧"), (), burst_signature="哈哈")
        self.assertEqual(chosen, "停一停吧")

    def test_echo_guard_and_prewarm_parser(self):
        self.assertEqual(sanitize_interrupt_line("「哈哈！」", burst_signature="哈哈"), "")
        self.assertEqual(sanitize_interrupt_line("「队形先停一下啦」", burst_signature="哈哈"), "队形先停一下啦")
        lines = parse_prewarm_lines(
            "1. 停一下队形啦\n2. 复读机该充电了\n- 换个词再刷嘛\n「停一下队形啦」\n"
        )
        self.assertEqual(lines, ("停一下队形啦", "复读机该充电了", "换个词再刷嘛"))

        json_lines = parse_prewarm_lines('```json\n["别刷啦", "换个话题嘛", "队形碎掉啦"]\n```')
        self.assertEqual(json_lines, ("别刷啦", "换个话题嘛", "队形碎掉啦"))

    def test_thinking_effort_mapping_respects_follow_and_overrides(self):
        prov = _FakeTextProvider("p1")
        policy, extra = resolve_thinking_effort_kwargs(prov, "follow")
        self.assertEqual((policy, extra), ("inherit", {}))

        policy, extra = resolve_thinking_effort_kwargs(prov, "off")
        self.assertEqual((policy, extra), ("off", {"reasoning_effort": "none"}))

        for level in ("minimal", "low", "medium", "high"):
            policy, extra = resolve_thinking_effort_kwargs(prov, level)
            self.assertEqual((policy, extra), ("inherit", {"reasoning_effort": level}))

        no_effort_prov = _FakeTextProvider("p2", accepts_reasoning_effort=False)
        policy, extra = resolve_thinking_effort_kwargs(no_effort_prov, "low")
        self.assertEqual((policy, extra), ("inherit", {}))


class AuxLLMThinkingEffortTests(unittest.IsolatedAsyncioTestCase):
    async def test_safe_aux_text_chat_follow_sends_no_reasoning_override(self):
        prov = _FakeTextProvider("p-follow", model="gemini-2.5-pro")
        await safe_aux_text_chat(prov, prompt="hi", system_prompt="sys", contexts=[], max_tokens=64, thinking_effort="follow")
        self.assertEqual(len(prov.calls), 1)
        self.assertNotIn("reasoning_effort", prov.calls[0])
        # Thinking model under follow/inherit does not get truncated to tiny 64 max_tokens.
        self.assertIsNone(prov.calls[0]["max_tokens"])

    async def test_safe_aux_text_chat_explicit_off_and_low(self):
        prov = _FakeTextProvider("p-explicit", model="gemini-2.5-pro")
        await safe_aux_text_chat(prov, prompt="hi", system_prompt="sys", contexts=[], max_tokens=64, thinking_effort="off")
        self.assertEqual(prov.calls[-1]["reasoning_effort"], "none")
        self.assertEqual(prov.calls[-1]["max_tokens"], 64)

        await safe_aux_text_chat(prov, prompt="hi", system_prompt="sys", contexts=[], max_tokens=64, thinking_effort="high")
        self.assertEqual(prov.calls[-1]["reasoning_effort"], "high")
        self.assertIsNone(prov.calls[-1]["max_tokens"])


class SmartGroupRepeatRuntimeHostTests(GroupFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.controller = self.make_controller(group_config(group_delivery_mode="onebot_group"))
        self.app = await self.start_host()
        self.plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        self.plugin.staging = self.controller
        self.sequence = 0
        self.live_providers: dict[str, _FakeTextProvider] = {}
        self._install_live_provider_catalog()
        self.context = await self.configure()

    def _install_live_provider_catalog(self):
        native_ctx = self.controller.context
        native_ctx.get_all_providers = lambda: list(self.live_providers.values())
        native_ctx.get_provider_by_id = lambda pid: self.live_providers.get(pid)
        native_ctx.get_using_provider = lambda umo=None: next(iter(self.live_providers.values()), None)

    def register_provider(self, provider: _FakeTextProvider) -> _FakeTextProvider:
        self.live_providers[provider.provider_id] = provider
        return provider

    def event(self, text, *, identifier=None, sender="200", target="group-a"):
        self.sequence += 1
        event = self.group_event(
            identifier=identifier or f"smart-repeat-{self.sequence}",
            text=text,
            sender=sender,
            target=target,
        )
        event.stopped = False
        event.stop_event = lambda: setattr(event, "stopped", True)
        return event

    async def configure(self, *, target="group-a", **changes):
        context = (await self.controller.observe_group_early(self.event("配置前的普通消息", target=target))).unwrap()
        owner, fields = GroupParticipationConfigurationOwner(self.app.runtime), configuration_fields()
        config_target = ConfigTarget(
            context.scope.installation_id,
            ConfigLayer.WINDOW,
            context.role_binding.role,
            context.scope,
        )
        merged = {
            "enable_group_interjection": False,
            "group_repeat_trigger_threshold": 3,
            "group_repeat_follow_probability": 0.0,
            "group_repeat_interrupt_probability": 0.9,
            "group_repeat_interrupt_probability_step": 0.12,
            "group_repeat_interrupt_cooldown_minutes": 0,
            "group_interject_max_daily": 20,
            **changes,
        }
        owner.write(
            config_target,
            fields,
            changes={CONFIG_GROUP + "." + key: value for key, value in merged.items()},
            reset=(),
            expected_revision=owner.read(config_target, fields).revision,
            observed_at=self.clock.now(),
        )
        return context

    async def feed(self, text: str, *, sender: str = "201", target: str = "group-a"):
        self.clock.advance(timedelta(seconds=1))
        ev = self.event(text, sender=sender, target=target)
        await self.plugin.observe_companion_group_early(ev)
        decision = (await self.controller.group_reply_candidate(ev)).unwrap()
        return ev, decision

    def sent_plain(self, event) -> str:
        self.assertEqual(len(event.sent), 1)
        plains = [item.text for item in event.sent[0].chain if getattr(item.type, "value", "") == "Plain"]
        self.assertEqual(len(plains), 1)
        return plains[0]

    async def test_pool_mode_cycles_multiline_without_consecutive_repeats_and_persists_ring(self):
        pool_text = "别复读啦\n队形断一下\n歇歇嗓子吧"
        await self.configure(
            group_repeat_interrupt_mode="pool",
            group_repeat_interrupt_text=pool_text,
        )
        sent_lines: list[str] = []
        for idx in range(6):
            burst_word = f"梗{idx}"
            await self.feed(burst_word, sender="201")
            await self.feed(burst_word, sender="202")
            self.clock.advance(timedelta(seconds=1))
            ev = self.event(burst_word, sender="203")
            with patch("companion_v2.conversation.repeat_actions.random.random", return_value=0.05):
                await self.plugin.receive_companion_message(ev)
            line = self.sent_plain(ev)
            self.assertIn(line, ("别复读啦", "队形断一下", "歇歇嗓子吧"))
            if sent_lines:
                self.assertNotEqual(line, sent_lines[-1])
            sent_lines.append(line)
        # First 3 lines are all distinct.
        self.assertEqual(len(set(sent_lines[:3])), 3)
        actions = GroupRepeatActions(self.app.runtime)
        recent = actions.recent_interrupts(self.context)
        self.assertTrue(1 <= len(recent) <= MAX_RECENT_INTERRUPTS)
        self.assertEqual(recent[-1], sent_lines[-1])
        # Zero LLM calls in pool mode!
        self.assertEqual(self.live_providers, {})

    async def test_pillar1_n_minus_1_speculative_prefetch_0ms_hit_and_recent_prompt(self):
        prov = self.register_provider(_FakeTextProvider("fast-llm", reply="好啦别齐刷刷复读啦"))
        await self.configure(
            group_repeat_interrupt_mode="hybrid",
            group_repeat_interrupt_provider_id="fast-llm",
            group_repeat_interrupt_text="先歇歇\n别刷屏啦",
            group_repeat_interrupt_speculative_prefetch=True,
            group_repeat_interrupt_prewarm_enabled=False,
        )
        actions = GroupRepeatActions(self.app.runtime)
        actions.record_interrupt_used(self.context, "上次用过的打断语")

        # Threshold is 3 -> message #1 does not prefetch; message #2 (N-1) launches silent prefetch!
        await self.feed("起飞", sender="201")
        self.assertEqual(len(prov.calls), 0)

        await self.feed("起飞", sender="202")
        # Wait briefly for background prefetch task to finish before N arrives.
        for _ in range(50):
            if prov.calls:
                break
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.02)
        self.assertEqual(len(prov.calls), 1)
        self.assertEqual(prov.calls[0]["contexts"], [])  # strictly stateless, zero KV pollution!
        self.assertIn("最近用过的打断语（请换新花样，不要重复）", prov.calls[0]["prompt"])
        self.assertIn("上次用过的打断语", prov.calls[0]["prompt"])
        self.assertIn("口吻参考示例", prov.calls[0]["prompt"])

        # Message N arrives -> 0ms instant hit, ZERO second LLM call!
        self.clock.advance(timedelta(seconds=1))
        ev_n = self.event("起飞", sender="203")
        admission = (await self.controller.group_reply_candidate(ev_n)).unwrap()
        self.assertEqual(admission["reason"], "repeat")
        t0 = time.monotonic()
        with patch("companion_v2.conversation.repeat_actions.random.random", return_value=0.05):
            outcome = (await self.controller.receive_group_repeat(ev_n, admission)).unwrap()
        elapsed_ms = (time.monotonic() - t0) * 1000
        self.assertEqual(outcome["interrupt_source"], "prefetch_hit")
        self.assertEqual(self.sent_plain(ev_n), "好啦别齐刷刷复读啦")
        self.assertEqual(len(prov.calls), 1)
        self.assertLess(elapsed_ms, 500.0)

    async def test_pillar1_inflight_prefetch_dedup_and_silent_abort_when_burst_breaks(self):
        gate = asyncio.Event()
        prov = self.register_provider(_FakeTextProvider("slow-llm", reply="等等这队形也太整齐了", gate=gate))
        await self.configure(
            group_repeat_interrupt_mode="llm",
            group_repeat_interrupt_provider_id="slow-llm",
            group_repeat_interrupt_speculative_prefetch=True,
            group_repeat_interrupt_prewarm_enabled=False,
        )

        # Case A: Burst breaks after N-1 -> prefetch silently cancelled, nothing sent!
        await self.feed("开摆", sender="201")
        await self.feed("开摆", sender="202")
        for _ in range(50):
            if prov.calls:
                break
            await asyncio.sleep(0.01)
        self.assertEqual(len(prov.calls), 1)
        await self.feed("换个话题吃饭去", sender="203")
        await asyncio.sleep(0.02)
        runtime: GroupRepeatRuntime = self.controller.session.group_repeat_runtime
        from companion_v2.memory.group.access import owner_key
        self.assertFalse(runtime.has_prefetch(owner_key(self.context)))

        # Case B: Message N arrives while N-1 prefetch is STILL in-flight -> deduplicates & awaits SAME task!
        gate2 = asyncio.Event()
        prov2 = self.register_provider(_FakeTextProvider("dedup-llm", reply="打断施法成功", gate=gate2))
        await self.configure(
            group_repeat_interrupt_mode="llm",
            group_repeat_interrupt_provider_id="dedup-llm",
            group_repeat_interrupt_speculative_prefetch=True,
            group_repeat_interrupt_prewarm_enabled=False,
        )
        await self.feed("冲冲冲", sender="201")
        await self.feed("冲冲冲", sender="202")
        for _ in range(50):
            if prov2.calls:
                break
            await asyncio.sleep(0.01)
        self.assertEqual(len(prov2.calls), 1)

        self.clock.advance(timedelta(seconds=1))
        ev_n = self.event("冲冲冲", sender="203")
        admission = (await self.controller.group_reply_candidate(ev_n)).unwrap()
        prepared = (await self.controller.prepare_core_reply(ev_n, group_admission=admission)).unwrap()

        async def _release():
            runtime: GroupRepeatRuntime = self.controller.session.group_repeat_runtime
            from companion_v2.memory.group.access import owner_key as _ok
            owner = _ok(self.context)
            for _ in range(100):
                if owner in runtime._active:
                    break
                await asyncio.sleep(0.005)
            gate2.set()

        releaser = asyncio.create_task(_release())
        with patch("companion_v2.conversation.repeat_actions.random.random", return_value=0.05):
            outcome = (await self.controller.receive_group_repeat(ev_n, admission, prepared=prepared)).unwrap()
        await releaser
        self.assertEqual(outcome["interrupt_source"], "prefetch_inflight")
        self.assertEqual(self.sent_plain(ev_n), "打断施法成功")
        self.assertEqual(len(prov2.calls), 1)  # ZERO duplicate call!

    async def test_pillar2_dynamic_cancel_on_k_other_msgs_does_not_consume_quota(self):
        gate = asyncio.Event()
        prov = self.register_provider(_FakeTextProvider("cancel-llm", reply="应该被取消的台词", gate=gate))
        await self.configure(
            group_repeat_interrupt_mode="llm",
            group_repeat_interrupt_provider_id="cancel-llm",
            group_repeat_interrupt_speculative_prefetch=False,
            group_repeat_interrupt_prewarm_enabled=False,
            group_repeat_interrupt_cancel_after_other_msgs=2,
            group_interject_max_daily=1,
        )
        await self.feed("刷屏词", sender="201")
        await self.feed("刷屏词", sender="202")
        self.clock.advance(timedelta(seconds=1))
        ev_n = self.event("刷屏词", sender="203")
        admission = (await self.controller.group_reply_candidate(ev_n)).unwrap()

        async def _interleave_two_other_msgs():
            for _ in range(50):
                if prov.calls:
                    break
                await asyncio.sleep(0.01)
            # First non-repeat message (both observe_early & group_reply_candidate must count it ONCE!)
            m1 = self.event("聊点正事吧", sender="204")
            await self.plugin.observe_companion_group_early(m1)
            await self.controller.group_reply_candidate(m1)
            await asyncio.sleep(0.02)
            # Second non-repeat message hits K=2 -> triggers dynamic cancel!
            m2 = self.event("晚饭吃什么", sender="205")
            await self.plugin.observe_companion_group_early(m2)

        interleaver = asyncio.create_task(_interleave_two_other_msgs())
        with patch("companion_v2.conversation.repeat_actions.random.random", return_value=0.05):
            outcome = (await self.controller.receive_group_repeat(ev_n, admission)).unwrap()
        await interleaver
        gate.set()

        self.assertEqual(outcome["state"], "skipped")
        self.assertEqual(outcome["reason"], "repeat_interleaved_cancelled")
        self.assertEqual(outcome["other_msgs"], 2)
        self.assertEqual(ev_n.sent, [])

        # Verify daily quota (max=1) was NOT consumed! Next burst still succeeds!
        await self.configure(
            group_repeat_interrupt_mode="pool",
            group_repeat_interrupt_text="额度还在呢",
            group_interject_max_daily=1,
        )
        await self.feed("新梗", sender="201")
        await self.feed("新梗", sender="202")
        self.clock.advance(timedelta(seconds=1))
        ev_next = self.event("新梗", sender="203")
        with patch("companion_v2.conversation.repeat_actions.random.random", return_value=0.05):
            await self.plugin.receive_companion_message(ev_next)
        self.assertEqual(self.sent_plain(ev_next), "额度还在呢")

    async def test_pillar2_auto_quote_on_interleave_below_k_and_never_cancel_when_k_zero(self):
        gate = asyncio.Event()
        prov = self.register_provider(_FakeTextProvider("quote-llm", reply="慢半拍也要把队形拆了", gate=gate))
        await self.configure(
            group_repeat_interrupt_mode="llm",
            group_repeat_interrupt_provider_id="quote-llm",
            group_repeat_interrupt_speculative_prefetch=False,
            group_repeat_interrupt_prewarm_enabled=False,
            group_repeat_interrupt_cancel_after_other_msgs=3,
            group_repeat_interrupt_quote_on_interleave=True,
        )
        await self.feed("绝了", sender="201")
        await self.feed("绝了", sender="202")
        self.clock.advance(timedelta(seconds=1))
        ev_n = self.event("绝了", identifier="msg-repeat-anchor-99", sender="203")
        admission = (await self.controller.group_reply_candidate(ev_n)).unwrap()

        async def _interleave_one():
            for _ in range(50):
                if prov.calls:
                    break
                await asyncio.sleep(0.01)
            m1 = self.event("顺便问一句", sender="204")
            await self.plugin.observe_companion_group_early(m1)
            await asyncio.sleep(0.01)
            gate.set()

        helper = asyncio.create_task(_interleave_one())
        with patch("companion_v2.conversation.repeat_actions.random.random", return_value=0.05):
            outcome = (await self.controller.receive_group_repeat(ev_n, admission)).unwrap()
        await helper

        self.assertEqual(outcome["state"], "returned")
        self.assertTrue(outcome.get("quoted"))
        self.assertEqual(outcome.get("quoted_message_id"), "msg-repeat-anchor-99")
        self.assertEqual(len(ev_n.sent), 1)
        chain = ev_n.sent[0].chain
        self.assertEqual(len(chain), 2)
        self.assertEqual(chain[0].type.value, "Reply")
        self.assertEqual(str(chain[0].id), "msg-repeat-anchor-99")
        self.assertEqual(chain[1].type.value, "Plain")
        self.assertEqual(chain[1].text, "慢半拍也要把队形拆了")

        # Now verify cancel_after == 0 NEVER cancels even with 3 other messages, and quote_on_interleave=False omits Reply.
        gate2 = asyncio.Event()
        prov2 = self.register_provider(_FakeTextProvider("nocancel-llm", reply="照发不误", gate=gate2))
        await self.configure(
            group_repeat_interrupt_mode="llm",
            group_repeat_interrupt_provider_id="nocancel-llm",
            group_repeat_interrupt_speculative_prefetch=False,
            group_repeat_interrupt_prewarm_enabled=False,
            group_repeat_interrupt_cancel_after_other_msgs=0,
            group_repeat_interrupt_quote_on_interleave=False,
        )
        await self.feed("稳了", sender="201")
        await self.feed("稳了", sender="202")
        self.clock.advance(timedelta(seconds=1))
        ev_n2 = self.event("稳了", sender="203")
        admission2 = (await self.controller.group_reply_candidate(ev_n2)).unwrap()

        async def _interleave_three():
            for _ in range(50):
                if prov2.calls:
                    break
                await asyncio.sleep(0.01)
            for idx in range(3):
                await self.plugin.observe_companion_group_early(self.event(f"插话{idx}", sender="204"))
            gate2.set()

        helper2 = asyncio.create_task(_interleave_three())
        with patch("companion_v2.conversation.repeat_actions.random.random", return_value=0.05):
            outcome2 = (await self.controller.receive_group_repeat(ev_n2, admission2)).unwrap()
        await helper2
        self.assertEqual(outcome2["state"], "returned")
        self.assertFalse(outcome2.get("quoted", False))
        self.assertEqual(len(ev_n2.sent[0].chain), 1)
        self.assertEqual(ev_n2.sent[0].chain[0].text, "照发不误")

    async def test_pillar3_prewarm_pool_fallback_half_refill_and_echo_guard(self):
        # Provider times out on live call, then succeeds on background prewarm refill!
        call_count = 0

        class _TimeoutThenRefillProvider(_FakeTextProvider):
            async def text_chat(self, prompt="", system_prompt="", contexts=None, max_tokens=None, **kwargs):
                nonlocal call_count
                call_count += 1
                self.calls.append({"prompt": prompt, "contexts": list(contexts or ()), **kwargs})
                if "预热" in system_prompt or "生成" in prompt:
                    return NS(completion_text="\n".join(f"新预热句{i}" for i in range(1, 15)))
                await asyncio.sleep(2.0)  # Exceeds 1.0s user timeout!
                return NS(completion_text="太慢了")

        prov = self.register_provider(_TimeoutThenRefillProvider("prewarm-llm"))
        await self.configure(
            group_repeat_interrupt_mode="hybrid",
            group_repeat_interrupt_provider_id="prewarm-llm",
            group_repeat_interrupt_timeout_seconds=1.0,
            group_repeat_interrupt_speculative_prefetch=False,
            group_repeat_interrupt_prewarm_enabled=True,
            group_repeat_interrupt_text="兜底一句",
        )
        # Seed a small 2-line prewarmed pool (initial_count=2, popping 1 leaves 1 <= 2//2 -> triggers async refill!).
        actions = GroupRepeatActions(self.app.runtime)
        ev_probe = self.event("探测", sender="201")
        prepared_probe = (await self.controller.prepare_core_reply(ev_probe)).unwrap()
        from astrbot_host.group_repeat import _persona_pool_hash
        p_hash = _persona_pool_hash(prepared_probe["native_input"].instruction, ("兜底一句",))
        actions.save_prewarm_pool(self.context, ("预热人设句A", "预热人设句B"), persona_hash=p_hash, at=self.clock.now())

        await self.feed("起哄", sender="201")
        await self.feed("起哄", sender="202")
        self.clock.advance(timedelta(seconds=1))
        ev_n = self.event("起哄", sender="203")
        admission = (await self.controller.group_reply_candidate(ev_n)).unwrap()
        with patch("companion_v2.conversation.repeat_actions.random.random", return_value=0.05):
            outcome = (await self.controller.receive_group_repeat(ev_n, admission)).unwrap()

        self.assertEqual(outcome["interrupt_source"], "prewarm_pool")
        self.assertIn(self.sent_plain(ev_n), ("预热人设句A", "预热人设句B"))

        # Wait briefly for async stateless refill (<= half left triggered it!).
        for _ in range(50):
            st = actions.prewarm_status(self.context, persona_hash=p_hash)
            if st["remaining"] >= 12:
                break
            await asyncio.sleep(0.02)
        st = actions.prewarm_status(self.context, persona_hash=p_hash)
        self.assertEqual(st["remaining"], 14)
        self.assertFalse(st["needs_refill"])
        # Confirm prewarm call was strictly stateless (contexts == []).
        self.assertTrue(all(call["contexts"] == [] for call in prov.calls))

        # Echo guard test: LLM echoes burst -> rejected & falls back cleanly to prewarm/custom pool!
        echo_prov = self.register_provider(_FakeTextProvider("echo-llm", reply="干杯！"))
        await self.configure(
            group_repeat_interrupt_mode="llm",
            group_repeat_interrupt_provider_id="echo-llm",
            group_repeat_interrupt_speculative_prefetch=False,
            group_repeat_interrupt_prewarm_enabled=False,
            group_repeat_interrupt_text="别跟风喊啦",
        )
        await self.feed("干杯", sender="201")
        await self.feed("干杯", sender="202")
        self.clock.advance(timedelta(seconds=1))
        ev_echo = self.event("干杯", sender="203")
        admission_echo = (await self.controller.group_reply_candidate(ev_echo)).unwrap()
        with patch("companion_v2.conversation.repeat_actions.random.random", return_value=0.05):
            outcome_echo = (await self.controller.receive_group_repeat(ev_echo, admission_echo)).unwrap()
        self.assertEqual(outcome_echo["interrupt_source"], "custom_pool_fallback")
        self.assertEqual(self.sent_plain(ev_echo), "别跟风喊啦")
        self.assertEqual(len(echo_prov.calls), 1)

    async def test_user_controls_provider_thinking_effort_and_generous_timeout(self):
        # Verify user-chosen provider, explicit thinking effort, and timeout > 2s (NO hardcoded 2s cutoff!).
        custom_prov = self.register_provider(
            _FakeTextProvider("my-reasoning-model", model="gemini-2.5-pro", reply="我慢悠悠地把队形拆掉", delay=0.15)
        )
        banter_prov = self.register_provider(_FakeTextProvider("banter-fast", reply="不该选到我"))
        self.controller.config["runtime"] = {"group_banter_fast_path_provider_id": "banter-fast"}

        # 1. Explicit provider + thinking_effort="medium" + generous 12.0s timeout.
        await self.configure(
            group_repeat_interrupt_mode="llm",
            group_repeat_interrupt_provider_id="my-reasoning-model",
            group_repeat_interrupt_thinking_effort="medium",
            group_repeat_interrupt_timeout_seconds=12.0,
            group_repeat_interrupt_speculative_prefetch=False,
            group_repeat_interrupt_prewarm_enabled=False,
        )
        await self.feed("测试尊重选择", sender="201")
        await self.feed("测试尊重选择", sender="202")
        self.clock.advance(timedelta(seconds=1))
        ev_n = self.event("测试尊重选择", sender="203")
        admission = (await self.controller.group_reply_candidate(ev_n)).unwrap()
        with patch("companion_v2.conversation.repeat_actions.random.random", return_value=0.05):
            outcome = (await self.controller.receive_group_repeat(ev_n, admission)).unwrap()
        self.assertEqual(self.sent_plain(ev_n), "我慢悠悠地把队形拆掉")
        self.assertEqual(outcome["interrupt_source"], "live_llm")
        self.assertEqual(len(custom_prov.calls), 1)
        self.assertEqual(len(banter_prov.calls), 0)
        self.assertEqual(custom_prov.calls[0]["reasoning_effort"], "medium")

        # 2. Blank provider_id follows banter fast-path provider & thinking_effort="follow" sends NO override!
        resolved_prov, resolved_id = resolve_group_repeat_provider(
            host_context=self.controller.context,
            application=self.app,
            context=self.context,
            provider_id="",
            controller=self.controller,
        )
        self.assertIs(resolved_prov, banter_prov)
        self.assertEqual(resolved_id, "banter-fast")

    async def test_laya_interrupt_playful_signal_biases_follow_only_when_interrupt_prob_positive(self):
        class _StubLayaRepeatService:
            def __init__(self, verdict: str, confidence: float):
                self._verdict = verdict
                self._confidence = confidence

            async def classify_questions(self, state, questions, **kwargs):
                return {
                    "status": "ok",
                    "answers": {
                        "group_repeat_worthy": {
                            "choice": self._verdict,
                            "answer_confidence": self._confidence,
                        }
                    },
                }

        # Case 1: interrupt_probability > 0, roll chooses "follow", Laya says interrupt_playful -> interrupts!
        await self.configure(
            group_repeat_follow_probability=0.8,
            group_repeat_interrupt_probability=0.1,
            group_repeat_interrupt_mode="pool",
            group_repeat_interrupt_text="俏皮拆队形啦",
        )
        await self.feed("喵喵喵", sender="201")
        await self.feed("喵喵喵", sender="202")
        self.clock.advance(timedelta(seconds=1))
        ev = self.event("喵喵喵", sender="203")
        admission = (await self.controller.group_reply_candidate(ev)).unwrap()
        prepared = (await self.controller.prepare_core_reply(ev, group_admission=admission)).unwrap()
        orig_resolver = getattr(self.app, "laya_decision_resolver", None)
        self.app.laya_decision_resolver = lambda _ctx: _StubLayaRepeatService("interrupt_playful", 0.9)
        try:
            # roll=0.5 >= interrupt(0.1) and < follow+interrupt(0.9) -> initial plan is "follow", biased to "interrupt"!
            with patch("companion_v2.conversation.repeat_actions.random.random", return_value=0.5):
                outcome = (await self.controller.receive_group_repeat(ev, admission, prepared=prepared)).unwrap()
            self.assertEqual(outcome["action"], "interrupt")
            self.assertEqual(outcome["reason"], "repeat_interrupt_laya_playful")
            self.assertEqual(outcome["laya_verdict"], "interrupt_playful")
            self.assertEqual(self.sent_plain(ev), "俏皮拆队形啦")

            # Case 2: interrupt_probability == 0 -> strictly respect user (keep "follow"!).
            await self.configure(
                group_repeat_follow_probability=0.8,
                group_repeat_interrupt_probability=0.0,
                group_repeat_interrupt_mode="pool",
                group_repeat_interrupt_text="不该发我",
            )
            await self.feed("汪汪汪", sender="201")
            await self.feed("汪汪汪", sender="202")
            self.clock.advance(timedelta(seconds=1))
            ev2 = self.event("汪汪汪", sender="203")
            admission2 = (await self.controller.group_reply_candidate(ev2)).unwrap()
            prepared2 = (await self.controller.prepare_core_reply(ev2, group_admission=admission2)).unwrap()
            self.app.laya_decision_resolver = lambda _ctx: _StubLayaRepeatService("interrupt_playful", 0.95)
            with patch("companion_v2.conversation.repeat_actions.random.random", return_value=0.2):
                outcome2 = (await self.controller.receive_group_repeat(ev2, admission2, prepared=prepared2)).unwrap()
            self.assertEqual(outcome2["action"], "follow")
            self.assertEqual(self.sent_plain(ev2), "汪汪汪")
        finally:
            self.app.laya_decision_resolver = orig_resolver

    async def test_configuration_api_enriches_group_participation_with_live_chat_providers(self):
        self.register_provider(_FakeTextProvider("deepseek-chat", model="deepseek-v3"))
        self.register_provider(_FakeTextProvider("gemini-flash", model="gemini-2.5-flash"))
        sections = {"group_participation": {"settings": dict(CONFIG_DEFAULTS)}}
        ConfigurationWebAPI._enrich_group_participation_section(sections, host_context=self.controller.context)
        providers = sections["group_participation"]["chat_providers"]
        self.assertEqual(
            [(item["id"], item["model"]) for item in providers],
            [("deepseek-chat", "deepseek-v3"), ("gemini-flash", "gemini-2.5-flash")],
        )


if __name__ == "__main__":
    unittest.main()
