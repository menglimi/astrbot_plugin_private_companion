"""Tests for two-stage proactive decoupling and reactive-prefix multi-turn continuation (proactive.speak)."""

from __future__ import annotations

from dataclasses import replace
import ast
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from companion_v2.adapters.astrbot.model_wire import build_wire, decode_text_response
from companion_v2.adapters.astrbot.provider import (
    AstrBotTextProvider,
    _background_prompt_cache_key,
    _tool_choice_none_unsupported,
)
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.conversation.foreground import (
    PromptMaterial,
    PromptRequest,
    SealedForegroundContext,
)
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.execution.models import TERMINAL
from companion_v2.foundation.refs import SourceRef, VersionRef
from companion_v2.model_gateway.routing import configuration_fields
from companion_v2.proactive.balance_events import SOURCE_OWNER as BALANCE_SOURCE_OWNER
from companion_v2.proactive.configuration import GROUP, configuration_fields as proactive_config_fields
from companion_v2.proactive.official_alert_events import SOURCE_OWNER as OFFICIAL_ALERT_SOURCE_OWNER
from companion_v2.proactive.reactive_continuation import (
    DEFAULT_COMPOSE_PROTOCOL,
    MAX_PROACTIVE_MOMENT_CHARS,
    PROACTIVE_PROSE_OUTPUT_FORMAT,
    ReactiveContinuationBuilder,
    ReactivePrefixSnapshot,
    ReactivePrefixStore,
    SKIP_SENTINEL_TOKEN,
    normalize_compose_protocol,
    parse_proactive_prose_output,
    should_use_reactive_continuation,
)
from companion_v2.proactive.service import contact_profile, persona_judge_profile, plan_profile
from companion_v2.proactive.staged_prompts import plan_output, plan_request_for
from companion_v2.sources.models import SourceRecord
from tests.native_adapter_support import NativeFixture, completion
from tests.proactive_support import ContactFixture
from tests.test_management_access import NOW, SCOPE
from tests.test_role_tool_loop import answered


class ReactiveContinuationPureDomainTests(unittest.TestCase):
    def test_zero_astrbot_imports_in_reactive_continuation(self):
        path = Path(__file__).resolve().parents[1] / "companion_v2" / "proactive" / "reactive_continuation.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        forbidden = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith(("astrbot", "astrbot_host")):
                        forbidden.append(alias.name)
            elif isinstance(node, ast.ImportFrom) and node.module:
                if node.module.startswith(("astrbot", "astrbot_host")):
                    forbidden.append(node.module)
        self.assertEqual(forbidden, [])

    def test_compose_protocol_schema_default_and_validation(self):
        fields = {f.field_id: f for f in proactive_config_fields()}
        field = fields[f"{GROUP}.compose_protocol"]
        self.assertEqual(DEFAULT_COMPOSE_PROTOCOL, "legacy_json")
        self.assertEqual(field.default, "legacy_json")
        self.assertEqual(field.validate("reactive_continuation_v2"), "reactive_continuation_v2")
        self.assertEqual(field.validate("legacy_json"), "legacy_json")
        self.assertEqual(normalize_compose_protocol("  REACTIVE_CONTINUATION_V2  "), "reactive_continuation_v2")
        with self.assertRaises(ValueError):
            field.validate("unknown_protocol")

    def test_strict_safety_routing_forces_legacy_json(self):
        self.assertTrue(should_use_reactive_continuation(compose_protocol="reactive_continuation_v2"))
        self.assertFalse(should_use_reactive_continuation(compose_protocol="legacy_json"))
        self.assertFalse(
            should_use_reactive_continuation(
                compose_protocol="reactive_continuation_v2",
                administrator_test=True,
            )
        )
        self.assertFalse(
            should_use_reactive_continuation(
                compose_protocol="reactive_continuation_v2",
                source_origin="automatic:official_alert_event:weather",
            )
        )
        self.assertFalse(
            should_use_reactive_continuation(
                compose_protocol="reactive_continuation_v2",
                source_origin="automatic:balance_event:low",
            )
        )
        self.assertFalse(
            should_use_reactive_continuation(
                compose_protocol="reactive_continuation_v2",
                source_origin="diagnostic:_diagnostic:preview",
            )
        )
        alert_rec = SimpleNamespace(reference=SimpleNamespace(owner=OFFICIAL_ALERT_SOURCE_OWNER))
        balance_rec = SimpleNamespace(reference=SimpleNamespace(owner=BALANCE_SOURCE_OWNER))
        self.assertFalse(
            should_use_reactive_continuation(
                compose_protocol="reactive_continuation_v2",
                records=(alert_rec,),
            )
        )
        self.assertFalse(
            should_use_reactive_continuation(
                compose_protocol="reactive_continuation_v2",
                records=(balance_rec,),
            )
        )

    def test_moment_tail_stays_bounded_under_350_chars(self):
        tail = ReactiveContinuationBuilder.build_proactive_moment_tail(
            local_weekday="周日",
            local_time="21:35",
            minutes_since_latest_dialogue=48.0,
            role_local_time="22:35",
            role_period="晚上",
            angle="刚才想起上次一起聊到的那本冷门悬疑小说，今天顺路翻到作者的新访谈" * 5,
            thought_summary="想顺手分享一个刚看到的小细节" * 5,
            role_state={"mood": "轻松惬意", "activity": "泡完红茶靠在窗边看夜景", "location": "书房"},
            facts=("事实一：" + "很长的描述" * 20, "事实二：" + "更多细节" * 20),
            avoid=("不要重复问晚饭吃没吃", "不要再提昨天加班"),
            posture="share_scene",
            voice_available=True,
            always_voice=True,
            voice_language="ja",
            allow_split=True,
            afterglow=False,
        )
        self.assertLessEqual(len(tail), MAX_PROACTIVE_MOMENT_CHARS)
        self.assertTrue(tail.startswith("<proactive_moment>\n"))
        self.assertTrue(tail.endswith("\n</proactive_moment>"))
        self.assertIn(SKIP_SENTINEL_TOKEN, tail)
        self.assertIn("别输出JSON", tail)

    def test_resolve_prefix_graceful_degradation_when_no_snapshot(self):
        from companion_v2.proactive.cache_sharing import BEGIN_DIALOGS_HEADER

        dialogs_json = json.dumps(
            [
                {"role": "user", "content": "晚上好呀"},
                {"role": "assistant", "content": "晚上好<<PRIVATE_COMPANION_SPLIT>>刚泡好茶"},
            ],
            ensure_ascii=False,
        )
        role_instruction = (
            "你是一个说话自然真诚的老朋友。\n\n"
            f"{BEGIN_DIALOGS_HEADER}\n"
            f"{dialogs_json}\n"
        )
        profile_block = "【角色稳定档案】\n姓名：林清\n喜好：爵士乐、冷萃咖啡"
        dialogue = (
            {"role": "user", "text": "今天下雨好凉快", "received_at": "2026-12-27T12:00:00+00:00"},
            {"role": "assistant", "text": "记得带伞呀", "delivered_at": "2026-12-27T12:00:10+00:00"},
        )
        resolved = ReactiveContinuationBuilder.resolve_prefix(
            snapshot=None,
            role_instruction=role_instruction,
            role_profile_block=profile_block,
            dialogue=dialogue,
            history=(),
            last_reply=None,
        )
        self.assertEqual(resolved.source, "synthesized_fallback")
        self.assertIn("【角色稳定档案】", resolved.system_prompt)
        self.assertIn("爵士乐", resolved.system_prompt)
        self.assertEqual(resolved.begin_dialogs, (("user", "晚上好呀"), ("assistant", "晚上好<<PRIVATE_COMPANION_SPLIT>>刚泡好茶")))
        self.assertEqual(
            resolved.history_turns,
            (("user", "今天下雨好凉快"), ("assistant", "记得带伞呀")),
        )
        self.assertEqual(resolved.tool_definitions, ())

    def test_parse_proactive_prose_output_split_tts_instr_skip_and_media(self):
        # 1. Free-form prose with <pc_instr>, <pc_tts>, <<PRIVATE_COMPANION_SPLIT>> + media_plan
        raw = (
            "<pc_instr>语气轻快自然带笑意</pc_instr>\n"
            "<pc_tts>刚路过路口那家面包店</pc_tts>"
            "<<PRIVATE_COMPANION_SPLIT>>"
            "香味飘得老远，突然想起你上次说喜欢牛角包。"
        )
        policy = VoiceReplyPolicy(generation_mode="model_tag", language="zh")
        decision, instr = parse_proactive_prose_output(
            raw,
            confidence=0.91,
            media_plan={"voice": True, "poke": True, "reaction_intent": "微笑点头"},
            voice_policy=policy,
            always_voice=False,
        )
        self.assertEqual(decision["decision"], "send")
        self.assertEqual(instr, "语气轻快自然带笑意")
        self.assertIn("<<PRIVATE_COMPANION_SPLIT>>", decision["text"])
        self.assertNotIn("<pc_tts>", decision["text"])
        self.assertNotIn("<pc_instr>", decision["text"])
        self.assertTrue(decision["voice_intent"])
        self.assertEqual(decision["voice_text"], "刚路过路口那家面包店")
        self.assertTrue(decision["poke_intent"])
        self.assertEqual(decision["reaction_intent"], "微笑点头")

        # 2. Explicit [[PC_SKIP]] sentinel
        skipped, skip_instr = parse_proactive_prose_output("  [[PC_SKIP]]  ", confidence=0.88)
        self.assertEqual(skipped["decision"], "skip")
        self.assertEqual(skipped["text"], "")
        self.assertEqual(skip_instr, "")

        # 3. Defensive accidental JSON unwrap
        unwrapped, _ = parse_proactive_prose_output('{"decision":"send","text":"顺手发给你看看"}', confidence=0.8)
        self.assertEqual(unwrapped["decision"], "send")
        self.assertEqual(unwrapped["text"], "顺手发给你看看")

        # 4. voice_reply_always forces voice_intent=True even without <pc_tts>
        always_dec, _ = parse_proactive_prose_output("今天风挺舒服的。", always_voice=True)
        self.assertTrue(always_dec["voice_intent"])

    def test_plan_output_accepts_optional_media_plan(self):
        parsed = plan_output(
            json.dumps(
                {
                    "decision": "send",
                    "decision_confidence": 0.9,
                    "angle": "分享刚泡好的茶",
                    "facts": ["刚泡了乌龙茶"],
                    "avoid": [],
                    "media_plan": {
                        "voice": True,
                        "poke": False,
                        "reaction_intent": "递茶",
                        "image_prompt": "",
                    },
                },
                ensure_ascii=False,
            )
        )
        self.assertEqual(parsed["decision"], "send")
        self.assertEqual(parsed["media_plan"], {"voice": True, "poke": False, "reaction_intent": "递茶"})

        # Backward compatible without media_plan
        legacy_parsed = plan_output(
            '{"decision":"send","decision_confidence":0.85,"angle":"聊近况","facts":[],"avoid":[]}'
        )
        self.assertNotIn("media_plan", legacy_parsed)


class ReactiveContinuationWireAndProviderTests(NativeFixture, unittest.IsolatedAsyncioTestCase):
    async def _proactive_prose_envelope(
        self,
        *,
        tools=(),
        cache_key="fg-cache-key-123",
        cache_provider_id=None,
    ):
        base_env = await self.envelope()
        resolved_provider_id = (
            self.native_model.provider_id if cache_provider_id is None else cache_provider_id
        )
        prose_req = replace(
            base_env.original,
            context=SealedForegroundContext((), (), ()),
            instruction="",
            user_instruction="<proactive_moment>\n现在是周日 21:00。\n像平时私聊自然开口。\n</proactive_moment>",
            output_format=PROACTIVE_PROSE_OUTPUT_FORMAT,
            response_format="text",
            response_schema_json=None,
            streaming=None,
            reply_images=False,
            reply_actions=("text",),
            images=(),
            audios=(),
            videos=(),
            native_video_input=False,
            user_input_image_sources=(),
            shared_system_prefix="你是角色本体。\n\n【角色稳定档案】\n姓名：林清",
            persona_examples=(("user", "嗨"), ("assistant", "在呢")),
            multi_turn_history=(
                ("user", "刚才在听一张老唱片"),
                ("assistant", "哪一张呀？"),
                ("user", "还没来得及说名字"),
            ),
            prefix_tool_definitions=tools,
            prefix_cache_key=cache_key,
            prefix_cache_provider_id=resolved_provider_id,
        )
        return replace(base_env, original=prose_req, tools=(), tool_history=())

    async def test_model_wire_proactive_prose_mounts_raw_prefix_and_no_json_wrapper(self):
        tools = (
            {
                "name": "search_memory",
                "description": "Search notes",
                "parameters": {"type": "object", "properties": {}},
            },
        )
        env = await self._proactive_prose_envelope(tools=tools)
        wire = build_wire(env)
        self.assertTrue(wire.disable_tool_choice)
        self.assertEqual(wire.tools, tools)
        self.assertEqual(wire.messages[0]["role"], "system")
        self.assertIn("【角色稳定档案】", wire.messages[0]["content"])
        self.assertEqual(wire.messages[1], {"role": "user", "content": "嗨"})
        self.assertEqual(wire.messages[2], {"role": "assistant", "content": "在呢"})
        self.assertIn("[Begin Dialogs End]", wire.messages[3]["content"])
        self.assertEqual(wire.messages[5], {"role": "user", "content": "刚才在听一张老唱片"})
        self.assertEqual(wire.messages[6], {"role": "assistant", "content": "哪一张呀？"})
        # When trailing history ends on user, merge ephemeral tail onto trailing user turn
        # instead of fabricating synthetic "（……）" assistant turns that models may imitate.
        self.assertEqual(len(wire.messages), 8)
        self.assertEqual(wire.messages[-1]["role"], "user")
        self.assertTrue(wire.messages[-1]["content"].startswith("还没来得及说名字\n\n<proactive_moment>"))
        self.assertTrue(wire.messages[-1]["content"].endswith("</proactive_moment>"))
        self.assertFalse(any("（……）" in str(m.get("content", "")) for m in wire.messages))
        self.assertNotIn("JSON", wire.messages[0]["content"])

        # Decode raw prose cleanly without JSON parsing
        draft, tool_calls = decode_text_response("  刚才窗外起风了<<PRIVATE_COMPANION_SPLIT>>你那边凉快点了吗  ", wire)
        self.assertEqual(draft.text, "刚才窗外起风了<<PRIVATE_COMPANION_SPLIT>>你那边凉快点了吗")
        self.assertEqual(tool_calls, ())

    async def test_cross_provider_prose_omits_cache_only_tools_for_budget_and_dispatch(self):
        tools = ({"name": "notes", "description": "Search notes " * 100,
                  "parameters": {"type": "object", "properties": {}}},)
        env = await self._proactive_prose_envelope(tools=tools, cache_provider_id="other-provider")
        without_tools = replace(env, original=replace(env.original, prefix_tool_definitions=()))
        expected = build_wire(without_tools)
        model = self.native_model
        self.assertEqual(model._build_wire(env), expected)
        self.assertLess(expected.input_estimate(), build_wire(env).input_estimate())
        self.assertEqual(model.reserve(env), model.reserve(without_tools))

        async def respond(payload, req_tools):
            return completion("看见晚霞了吗？")

        self.native.provider.client.state.behavior = respond
        self.assertEqual((await model.generate(env)).status, "generated")
        [(payload, sent_tools)] = self.native.provider.client.state.calls
        self.assertIsNone(sent_tools)
        self.assertNotIn("tool_choice", payload)
        self.assertEqual(payload["messages"], expected.messages)
        self.assertEqual(env.original.prefix_tool_definitions, tools)

    async def test_provider_temperature_cache_key_and_tool_choice_fallback(self):
        err_400 = RuntimeError("invalid tool_choice: none is not supported")
        err_400.status_code = 400
        self.assertTrue(_tool_choice_none_unsupported(err_400))
        self.assertFalse(_tool_choice_none_unsupported(RuntimeError("rate limit exceeded")))

        env = await self._proactive_prose_envelope(cache_key="fg-stable-key")
        # Temperature must NOT lock to 0.0 on proactive_prose even when background_temperature_locked=True
        locked_model = self.make_model(background_temperature_locked=True)
        self.assertEqual(locked_model._request_temperature("proactive_contact"), 0.0)
        self.assertNotEqual(locked_model._request_temperature(PROACTIVE_PROSE_OUTPUT_FORMAT), 0.0)
        # _background_prompt_cache_key reuses foreground prefix_cache_key
        self.assertEqual(_background_prompt_cache_key(env), "fg-stable-key")

    async def test_openai_provider_retries_without_tools_when_tool_choice_none_rejected(self):
        tools = (
            {"name": "get_weather", "description": "Check weather", "parameters": {"type": "object", "properties": {}}},
        )
        env = await self._proactive_prose_envelope(tools=tools)
        attempts = 0

        async def _flaky_behavior(payload, req_tools):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                err = RuntimeError("Bad Request: tool_choice 'none' is not supported by this relay")
                err.status_code = 400
                raise err
            return completion("刚下过小雨，空气挺舒服的。")

        self.native.provider.client.state.behavior = _flaky_behavior
        result = await self.native_model.generate(env)
        calls = self.native.provider.client.state.calls
        self.assertEqual(result.status, "generated")
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][0].get("tool_choice"), "none")
        self.assertEqual(calls[0][0].get("prompt_cache_key"), "fg-cache-key-123")
        self.assertIsNotNone(calls[0][1])
        self.assertNotIn("tool_choice", calls[1][0])
        self.assertEqual(calls[1][0].get("prompt_cache_key"), "fg-cache-key-123")
        self.assertIsNone(calls[1][1])
        self.assertEqual(result.draft.text, "刚下过小雨，空气挺舒服的。")

    async def test_openai_provider_400_unsupported_prompt_cache_key_keeps_prefix_tools_intact(self):
        from companion_v2.adapters.astrbot.provider import _PROMPT_CACHE_KEY_LOCK, _PROMPT_CACHE_KEY_UNSUPPORTED

        with _PROMPT_CACHE_KEY_LOCK:
            _PROMPT_CACHE_KEY_UNSUPPORTED.clear()
        tools = (
            {"name": "get_weather", "description": "Check weather", "parameters": {"type": "object", "properties": {}}},
        )
        env = await self._proactive_prose_envelope(tools=tools, cache_key="fg-cache-key-order")
        attempts = 0

        async def _reject_cache_key_unsupported(payload, req_tools):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                err = RuntimeError("400 unsupported parameter: prompt_cache_key")
                err.status_code = 400
                raise err
            return completion("风很舒服。")

        self.native.provider.client.state.behavior = _reject_cache_key_unsupported
        try:
            result = await self.native_model.generate(env)
            calls = self.native.provider.client.state.calls
            self.assertEqual(result.status, "generated")
            self.assertEqual(len(calls), 2)
            # Retry strips prompt_cache_key ONLY while preserving prefix tools & tool_choice="none"!
            self.assertEqual(calls[0][0].get("prompt_cache_key"), "fg-cache-key-order")
            self.assertNotIn("prompt_cache_key", calls[1][0])
            self.assertEqual(calls[1][0].get("tool_choice"), "none")
            self.assertIsNotNone(calls[1][1])
        finally:
            with _PROMPT_CACHE_KEY_LOCK:
                _PROMPT_CACHE_KEY_UNSUPPORTED.clear()

    async def test_openai_provider_wires_prompt_cache_key_and_degrades_on_400(self):
        from companion_v2.adapters.astrbot.provider import _PROMPT_CACHE_KEY_LOCK, _PROMPT_CACHE_KEY_UNSUPPORTED

        with _PROMPT_CACHE_KEY_LOCK:
            _PROMPT_CACHE_KEY_UNSUPPORTED.clear()
        env = await self._proactive_prose_envelope(cache_key="fg-sticky-replica-key")
        attempts = 0

        async def _reject_cache_key_once(payload, _req_tools):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                err = RuntimeError("Bad Request: unknown parameter 'prompt_cache_key'")
                err.status_code = 400
                raise err
            return completion("晚风挺舒服的。")

        self.native.provider.client.state.behavior = _reject_cache_key_once
        result = await self.native_model.generate(env)
        calls = self.native.provider.client.state.calls
        self.assertEqual(result.status, "generated")
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][0].get("prompt_cache_key"), "fg-sticky-replica-key")
        self.assertNotIn("prompt_cache_key", calls[1][0])
        with _PROMPT_CACHE_KEY_LOCK:
            _PROMPT_CACHE_KEY_UNSUPPORTED.clear()

    async def test_openai_provider_honors_opt_out_azure_and_ignores_unrelated_400(self):
        from companion_v2.adapters.astrbot.provider import (
            _PROMPT_CACHE_KEY_LOCK,
            _PROMPT_CACHE_KEY_UNSUPPORTED,
            _prompt_cache_key_negatively_cached,
        )

        with _PROMPT_CACHE_KEY_LOCK:
            _PROMPT_CACHE_KEY_UNSUPPORTED.clear()
        try:
            async def _ok(_p, _t):
                return completion("正常回复。")

            # 1. enable_prompt_cache_key="off" omits prompt_cache_key even when foreground key is set.
            self.native_model.config["enable_prompt_cache_key"] = "off"
            self.native.provider.provider_config["enable_prompt_cache_key"] = "off"
            env = await self._proactive_prose_envelope(cache_key="fg-opt-out")
            self.native.provider.client.state.calls.clear()
            self.native.provider.client.state.behavior = _ok
            res = await self.native_model.generate(env)
            self.assertEqual(res.status, "generated")
            self.assertNotIn("prompt_cache_key", self.native.provider.client.state.calls[-1][0])

            # 2. Azure api_version omits prompt_cache_key when enable_prompt_cache_key is unset.
            self.native_model.config.pop("enable_prompt_cache_key", None)
            self.native.provider.provider_config.pop("enable_prompt_cache_key", None)
            self.native_model.config["api_version"] = "2024-10-21"
            self.native.provider.provider_config["api_version"] = "2024-10-21"
            res_az = await self.native_model.generate(env)
            self.assertEqual(res_az.status, "generated")
            self.assertNotIn("prompt_cache_key", self.native.provider.client.state.calls[-1][0])

            # 3. 400 naming another parameter (reasoning_effort) must NOT trigger prompt_cache_key downgrade or poison cache.
            self.native_model.config.pop("api_version", None)
            self.native.provider.provider_config.pop("api_version", None)
            self.native.provider.client.state.calls.clear()

            async def _reject_reasoning(_payload, _req_tools):
                err = RuntimeError("Error code: 400 - {'error': {'message': 'Unknown parameter: reasoning_effort'}}")
                err.status_code = 400
                raise err

            self.native.provider.client.state.behavior = _reject_reasoning
            res_err = await self.native_model.generate(env)
            self.assertNotEqual(res_err.status, "generated")
            self.assertEqual(len(self.native.provider.client.state.calls), 1)
            self.assertEqual(self.native.provider.client.state.calls[0][0].get("prompt_cache_key"), "fg-opt-out")
            self.assertFalse(
                _prompt_cache_key_negatively_cached(self.native_model.provider_id, str(self.native_model.model or ""))
            )
        finally:
            self.native_model.config.pop("enable_prompt_cache_key", None)
            self.native.provider.provider_config.pop("enable_prompt_cache_key", None)
            self.native_model.config.pop("api_version", None)
            self.native.provider.provider_config.pop("api_version", None)
            with _PROMPT_CACHE_KEY_LOCK:
                _PROMPT_CACHE_KEY_UNSUPPORTED.clear()

    async def test_openai_provider_derived_fg_key_respects_relay_guard_and_preserves_custom_extra_body(self):
        from companion_v2.adapters.astrbot.provider import _PROMPT_CACHE_KEY_LOCK, _PROMPT_CACHE_KEY_UNSUPPORTED

        with _PROMPT_CACHE_KEY_LOCK:
            _PROMPT_CACHE_KEY_UNSUPPORTED.clear()
        orig_cfg = dict(self.native_model.config)
        orig_prov_cfg = dict(self.native.provider.provider_config)
        try:
            async def _ok(_p, _t):
                return completion("早安呀。")

            self.native.provider.client.state.behavior = _ok
            derived_key = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
            env_explicit = await self._proactive_prose_envelope(cache_key=derived_key)
            env_derived = replace(
                env_explicit,
                original=replace(env_explicit.original, prefix_cache_key_explicit=False),
            )

            # 1. Official OpenAI host -> emits exact AstrBot-derived foreground key!
            for d in (self.native_model.config, self.native.provider.provider_config):
                d.clear()
                d["api_base"] = "https://api.openai.com/v1"
            self.native.provider.client.state.calls.clear()
            res_official = await self.native_model.generate(env_derived)
            self.assertEqual(res_official.status, "generated")
            self.assertEqual(self.native.provider.client.state.calls[-1][0].get("prompt_cache_key"), derived_key)

            # 2. Unconfigured third-party relay (auto mode) -> derived key MUST NOT bypass host check!
            for d in (self.native_model.config, self.native.provider.provider_config):
                d.clear()
                d["api_base"] = "https://relay.example.invalid/v1"
            self.native.provider.client.state.calls.clear()
            res_relay_auto = await self.native_model.generate(env_derived)
            self.assertEqual(res_relay_auto.status, "generated")
            self.assertNotIn("prompt_cache_key", self.native.provider.client.state.calls[-1][0])

            # 3. Third-party relay with explicit enable_prompt_cache_key="on" -> emits derived foreground key!
            for d in (self.native_model.config, self.native.provider.provider_config):
                d["enable_prompt_cache_key"] = "on"
            self.native.provider.client.state.calls.clear()
            res_relay_on = await self.native_model.generate(env_derived)
            self.assertEqual(res_relay_on.status, "generated")
            self.assertEqual(self.native.provider.client.state.calls[-1][0].get("prompt_cache_key"), derived_key)

            # 4. User-configured custom_extra_body["prompt_cache_key"] (including nested extra_body) -> NEVER overwritten!
            for d in (self.native_model.config, self.native.provider.provider_config):
                d["custom_extra_body"] = {"prompt_cache_key": "user-pinned-key"}
            self.native.provider.client.state.calls.clear()
            res_custom = await self.native_model.generate(env_explicit)
            self.assertEqual(res_custom.status, "generated")
            self.assertNotIn("prompt_cache_key", self.native.provider.client.state.calls[-1][0])

            for d in (self.native_model.config, self.native.provider.provider_config):
                d["custom_extra_body"] = {"extra_body": {"prompt_cache_key": "nested-user-key"}}
            self.native.provider.client.state.calls.clear()
            res_nested = await self.native_model.generate(env_explicit)
            self.assertEqual(res_nested.status, "generated")
            self.assertNotIn("prompt_cache_key", self.native.provider.client.state.calls[-1][0])

            # 5. Cross-provider safety: explicit foreground key from Provider A must NOT bypass auto-mode relay guard on Provider B!
            for d in (self.native_model.config, self.native.provider.provider_config):
                d.clear()
                d["api_base"] = "https://relay.example.invalid/v1"
            env_other_provider = replace(
                env_explicit,
                original=replace(env_explicit.original, prefix_cache_provider_id="other-fg-provider"),
            )
            self.native.provider.client.state.calls.clear()
            res_xprov = await self.native_model.generate(env_other_provider)
            self.assertEqual(res_xprov.status, "generated")
            self.assertNotIn("prompt_cache_key", self.native.provider.client.state.calls[-1][0])

            # 6. Cross-provider safety on official/allowed Provider B: MUST fall back to pc-bg:<role_digest>, NEVER leak Provider A's fg key!
            for d in (self.native_model.config, self.native.provider.provider_config):
                d.clear()
                d["api_base"] = "https://api.openai.com/v1"
            self.native.provider.client.state.calls.clear()
            res_xprov_official = await self.native_model.generate(env_other_provider)
            self.assertEqual(res_xprov_official.status, "generated")
            emitted_xprov_key = self.native.provider.client.state.calls[-1][0].get("prompt_cache_key", "")
            self.assertTrue(emitted_xprov_key.startswith("pc-bg:"))
            self.assertNotEqual(emitted_xprov_key, derived_key)

            # 7. Empty prefix_cache_provider_id fails CLOSED on both auto relay and official host!
            env_empty_provider = replace(
                env_explicit,
                original=replace(env_explicit.original, prefix_cache_provider_id=""),
            )
            for d in (self.native_model.config, self.native.provider.provider_config):
                d.clear()
                d["api_base"] = "https://relay.example.invalid/v1"
            self.native.provider.client.state.calls.clear()
            res_empty_relay = await self.native_model.generate(env_empty_provider)
            self.assertEqual(res_empty_relay.status, "generated")
            self.assertNotIn("prompt_cache_key", self.native.provider.client.state.calls[-1][0])

            for d in (self.native_model.config, self.native.provider.provider_config):
                d.clear()
                d["api_base"] = "https://api.openai.com/v1"
            self.native.provider.client.state.calls.clear()
            res_empty_official = await self.native_model.generate(env_empty_provider)
            self.assertEqual(res_empty_official.status, "generated")
            emitted_empty_key = self.native.provider.client.state.calls[-1][0].get("prompt_cache_key", "")
            self.assertTrue(emitted_empty_key.startswith("pc-bg:"))
            self.assertNotEqual(emitted_empty_key, derived_key)

            # 8. Direct extra_body["prompt_cache_key"] on provider_config or prepared payload is never shadowed!
            for d in (self.native_model.config, self.native.provider.provider_config):
                d.clear()
                d["api_base"] = "https://api.openai.com/v1"
                d["extra_body"] = {"prompt_cache_key": "direct-extra-body-key"}
            self.native.provider.client.state.calls.clear()
            res_direct_extra = await self.native_model.generate(env_explicit)
            self.assertEqual(res_direct_extra.status, "generated")
            self.assertNotIn("prompt_cache_key", self.native.provider.client.state.calls[-1][0])

            for d in (self.native_model.config, self.native.provider.provider_config):
                d.clear()
                d["api_base"] = "https://api.openai.com/v1"
            orig_prepare = self.native.provider._prepare_chat_payload

            async def _prepare_with_extra_body(*args, **kwargs):
                payload, tools = await orig_prepare(*args, **kwargs)
                payload["extra_body"] = {"prompt_cache_key": "prepared-extra-body-key"}
                return payload, tools

            self.native.provider._prepare_chat_payload = _prepare_with_extra_body
            try:
                self.native.provider.client.state.calls.clear()
                res_payload_extra = await self.native_model.generate(env_explicit)
                self.assertEqual(res_payload_extra.status, "generated")
                sent_payload = self.native.provider.client.state.calls[-1][0]
                self.assertNotIn("prompt_cache_key", sent_payload)
                self.assertEqual(sent_payload["extra_body"]["prompt_cache_key"], "prepared-extra-body-key")
            finally:
                self.native.provider._prepare_chat_payload = orig_prepare
        finally:
            self.native_model.config.clear()
            self.native_model.config.update(orig_cfg)
            self.native.provider.provider_config.clear()
            self.native.provider.provider_config.update(orig_prov_cfg)
            with _PROMPT_CACHE_KEY_LOCK:
                _PROMPT_CACHE_KEY_UNSUPPORTED.clear()


class ReactivePrefixCaptureHostTests(unittest.TestCase):
    def test_host_capture_is_readonly_and_strips_ephemeral_and_duplicate_dialogs(self):
        from astrbot_host.reactive_prefix_capture import capture_foreground_reactive_prefix
        from companion_v2.proactive.cache_sharing import BEGIN_DIALOGS_HEADER

        req = SimpleNamespace(
            system_prompt="你是角色本体。\n\n【角色稳定档案】\n爱好：看电影",
            contexts=[
                {"role": "user", "content": "示范问候"},
                {"role": "assistant", "content": "示范回复"},
                {"role": "user", "content": "<companion_scene>背景提示</companion_scene>\n晚上好呀"},
                {"role": "assistant", "content": "晚上好，今天过得怎么样？"},
            ],
            prompt="刚吃完晚饭",
            func_tool=SimpleNamespace(
                tools=[
                    SimpleNamespace(
                        name="lookup_weather",
                        description="Check weather",
                        parameters={"type": "object", "properties": {}},
                    )
                ]
            ),
            extra_body={"prompt_cache_key": "pc:v2:fg:abc"},
        )
        dialogs_json = json.dumps(
            [{"role": "user", "content": "示范问候"}, {"role": "assistant", "content": "示范回复"}],
            ensure_ascii=False,
        )
        prepared = {
            "channel": "private",
            "instruction": f"你是角色本体。\n\n{BEGIN_DIALOGS_HEADER}\n{dialogs_json}",
            "stable_prompt_instruction": "",
        }
        contexts_before = json.dumps(req.contexts, ensure_ascii=False)
        captured = capture_foreground_reactive_prefix(req, prepared)
        # Zero mutation of req!
        self.assertEqual(json.dumps(req.contexts, ensure_ascii=False), contexts_before)
        self.assertIsNotNone(captured)
        self.assertIn("【角色稳定档案】", captured["system_prompt"])
        self.assertEqual(captured["begin_dialogs"], (("user", "示范问候"), ("assistant", "示范回复")))
        # Duplicate leading begin_dialogs stripped; <companion_scene> stripped
        self.assertEqual(
            captured["history_turns"],
            (
                ("user", "晚上好呀"),
                ("assistant", "晚上好，今天过得怎么样？"),
            ),
        )
        self.assertEqual(len(captured["tool_definitions"]), 1)
        self.assertEqual(captured["tool_definitions"][0]["name"], "lookup_weather")
        self.assertEqual(captured["prompt_cache_key"], "pc:v2:fg:abc")

    def test_reactive_prefix_capture_strips_native_functional_command_tags(self):
        from astrbot_host.reactive_prefix_capture import capture_foreground_reactive_prefix

        req = SimpleNamespace(
            system_prompt="你是自然聊天的角色。",
            contexts=[
                {
                    "role": "user",
                    "content": "<companion_v2_native_functional_command>cmd=ping</companion_v2_native_functional_command>\n晚上好呀",
                },
                {"role": "assistant", "content": "晚上好！"},
            ],
            func_tool=None,
            extra_body={},
        )
        captured = capture_foreground_reactive_prefix(
            req, {"channel": "private", "instruction": "你是自然聊天的角色。"},
        )
        self.assertIsNotNone(captured)
        self.assertEqual(captured["history_turns"], (("user", "晚上好呀"), ("assistant", "晚上好！")))


class ReactiveContinuationEndToEndTests(ContactFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (
            plan_profile("primary", max_output_tokens=160),
            persona_judge_profile("primary", max_output_tokens=100),
        )
        self.registry = FieldRegistry(version="reactive-v2.v1", fields=configuration_fields(self.profiles))

    async def test_reactive_v2_two_stage_plan_then_freeform_speak_with_live_prefix_and_voice(self):
        app = await self.enabled()
        self.settings(
            app,
            {
                "compose_protocol": "reactive_continuation_v2",
                "cache_sharing_proactive": True,
                "voice_action_enabled": True,
                "poke_action_enabled": True,
            },
        ).unwrap()
        ctx = self.contact_context()
        # Capture a live foreground reactive prefix snapshot
        await app.proactive.record_reactive_prefix(
            ctx,
            system_prompt="这是原角色人格，保持自然。\n\n【角色稳定档案】\n职业：咖啡师\n喜好：爵士乐",
            role_instruction="这是原角色人格，保持自然。",
            begin_dialogs=(("user", "早安"), ("assistant", "早安呀")),
            history_turns=(("user", "刚才喝了杯拿铁"), ("assistant", "拉花好看吗？")),
            tool_definitions=(
                {"name": "search_web", "description": "Search web", "parameters": {"type": "object", "properties": {}}},
            ),
            prompt_cache_key="fg-key-live-1",
        )

        async def two_stage_v2(envelope):
            if envelope.original.output_format == "proactive_plan":
                return answered(
                    json.dumps(
                        {
                            "decision": "send",
                            "decision_confidence": 0.92,
                            "angle": "顺着拿铁话题分享新豆子",
                            "facts": ["刚烘好一批耶加雪菲"],
                            "avoid": ["别重复问早安"],
                            "media_plan": {"voice": True, "poke": True},
                        },
                        ensure_ascii=False,
                    )
                )
            self.assertEqual(envelope.original.output_format, PROACTIVE_PROSE_OUTPUT_FORMAT)
            self.assertEqual(envelope.original.response_format, "text")
            self.assertIsNone(envelope.original.response_schema_json)
            self.assertIn("【角色稳定档案】", envelope.original.shared_system_prefix)
            self.assertEqual(envelope.original.persona_examples, (("user", "早安"), ("assistant", "早安呀")))
            self.assertEqual(
                envelope.original.multi_turn_history,
                (("user", "刚才喝了杯拿铁"), ("assistant", "拉花好看吗？")),
            )
            self.assertEqual(len(envelope.original.prefix_tool_definitions), 1)
            self.assertEqual(envelope.original.prefix_cache_key, "fg-key-live-1")
            self.assertLessEqual(len(envelope.original.user_instruction), MAX_PROACTIVE_MOMENT_CHARS)
            self.assertTrue(envelope.original.user_instruction.startswith("<proactive_moment>"))
            return answered(
                "<pc_instr>轻松带笑</pc_instr>\n"
                "<pc_tts>刚试了批新的耶加雪菲</pc_tts>"
                "<<PRIVATE_COMPANION_SPLIT>>"
                "香味特别干净，下次也给你带点。"
            )

        self.model_behavior = two_stage_v2
        task = (await self.contact(app, self.opportunity("reactive-v2-send"))).unwrap().task
        first_delivery = await self.delivery_state(app, task.task_id, "delivered")
        await self.until(
            lambda: app.runtime.read_one(
                "SELECT state FROM execution_tasks WHERE task_id = ?",
                (first_delivery["task_id"],),
            )[0]
            in TERMINAL
        )
        self.assertEqual(
            [call.original.output_format for call in self.called],
            ["proactive_plan", PROACTIVE_PROSE_OUTPUT_FORMAT],
        )
        self.assertGreaterEqual(len(self.sent), 1)
        joined = "".join(m.text for m in self.sent)
        self.assertIn("刚试了批新的耶加雪菲", joined)
        self.assertIn("下次也给你带点", joined)
        self.assertNotIn("<pc_tts>", joined)
        self.assertNotIn("<pc_instr>", joined)
        self.assertNotIn("<proactive_moment>", joined)
        # Verify persisted contact record records compose_protocol & voice/poke
        saved = json.loads(
            self.runtime.read_one(
                "SELECT record_json FROM proactive_contacts WHERE task_id = ?",
                (task.task_id,),
            )["record_json"]
        )
        self.assertEqual(saved["compose_protocol"], "reactive_continuation_v2")
        self.assertEqual(saved["reactive_prefix_source"], "foreground_snapshot")
        self.assertIn("刚试了批新的耶加雪菲", saved["voice"]["speech"])
        self.assertEqual(saved["voice"]["instructions"], "轻松带笑")
        self.assertEqual(saved["poke"], {"count": 1})
        # Verify ephemeral <proactive_moment> was NEVER written into persistent private history or delivery records
        for table in ("proactive_contacts", "delivery_parts", "inbound_events"):
            tbl_exists = self.runtime.read_one(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
            )
            if tbl_exists:
                for row in self.runtime.read_all(f"SELECT * FROM {table}", ()):
                    self.assertNotIn("<proactive_moment>", str(tuple(row)))

    async def test_reactive_v2_plan_skip_stops_before_flagship_speak_call(self):
        app = await self.enabled()
        self.settings(app, {"compose_protocol": "reactive_continuation_v2"}).unwrap()

        async def skip_plan(envelope):
            self.assertEqual(envelope.original.output_format, "proactive_plan")
            return answered('{"decision":"skip","decision_confidence":0.95,"skip_reason":"repetitive"}')

        self.model_behavior = skip_plan
        task = (await self.contact(app, self.opportunity("reactive-v2-plan-skip"))).unwrap().task
        observation = app.proactive.observe(self.contact_context(), task.task_id).unwrap()
        self.assertEqual(len(self.called), 1)
        self.assertEqual(self.sent, [])
        self.assertTrue(observation["skipped"])
        self.assertEqual(observation["model_skip_reason"], "repetitive")

    async def test_reactive_v2_speak_pc_skip_sentinel_skips_cleanly(self):
        app = await self.enabled()
        self.settings(
            app,
            {
                "compose_protocol": "reactive_continuation_v2",
                "proactive_expression_style": "classic_full",
            },
        ).unwrap()

        async def speak_skip(envelope):
            if envelope.original.output_format == "proactive_plan":
                return answered('{"decision":"send","decision_confidence":0.85,"angle":"试探","facts":[],"avoid":[]}')
            return answered("[[PC_SKIP]]")

        self.model_behavior = speak_skip
        task = (await self.contact(app, self.opportunity("reactive-v2-speak-skip"))).unwrap().task
        observation = app.proactive.observe(self.contact_context(), task.task_id).unwrap()
        self.assertEqual(len(self.called), 2)
        self.assertEqual(self.sent, [])
        self.assertTrue(observation["skipped"])

    async def test_administrator_test_always_stays_on_structured_legacy_json(self):
        app = await self.enabled()
        self.settings(app, {"compose_protocol": "reactive_continuation_v2"}).unwrap()

        async def assert_json_wire(envelope):
            self.assertEqual(envelope.original.output_format, "proactive_contact")
            return answered('{"decision":"send","text":"管理员诊断测试消息。"}')

        self.model_behavior = assert_json_wire
        task = (
            await self.contact(
                app,
                self.opportunity("admin-diag-stays-json"),
                administrator_test=True,
            )
        ).unwrap().task
        await self.delivery_state(app, task.task_id, "delivered")
        self.assertEqual([c.original.output_format for c in self.called], ["proactive_contact"])

    async def test_legacy_json_switch_restores_full_backward_compatible_contract(self):
        app = await self.enabled()
        self.settings(
            app,
            {"compose_protocol": "legacy_json", "generation_mode": "single"},
        ).unwrap()

        async def legacy_reply(envelope):
            self.assertEqual(envelope.original.output_format, "proactive_contact")
            return answered('{"decision":"send","text":"经典 JSON 模式正常发送。"}')

        self.model_behavior = legacy_reply
        task = (await self.contact(app, self.opportunity("legacy-json-mode"))).unwrap().task
        await self.delivery_state(app, task.task_id, "delivered")
        self.assertEqual([c.original.output_format for c in self.called], ["proactive_contact"])
        self.assertEqual([m.text for m in self.sent], ["经典 JSON 模式正常发送。"])

    async def test_reactive_prefix_store_persists_reloads_and_invalidates_on_reset(self):
        app = await self.enabled()
        ctx = self.contact_context()
        store = app.reactive_prefix_store
        system = "\n角色本体\r\n\r\n【角色稳定档案】\n爱好：摄影\n"
        tools = ({
            "name": "camera",
            "description": "镜头说明" * 300,
            "parameters": {"type": "object", "properties": {"zoom": {"type": "integer"}, "af": {"type": "boolean"}}},
        },)
        snap = store.record(
            ctx,
            system_prompt=system,
            tool_definitions=tools,
            role_instruction="角色本体",
            begin_dialogs=(("user", "你好"), ("assistant", "你好呀")),
            history_turns=(("user", "刚拍了夕阳"), ("assistant", "颜色一定很漂亮")),
            prompt_cache_key="k-persist-1",
        )
        self.assertIsNotNone(snap)
        store.persist_snapshot(snap)

        # Fresh store reading from SQLite simulates restart: static prefix & prompt_cache_key
        # survive, while rolling Turn-1 history_turns is NEVER reloaded across restarts.
        reloaded_store = ReactivePrefixStore(app.runtime)
        loaded = reloaded_store.get(ctx, role_instruction="角色本体")
        self.assertIsNotNone(loaded)
        for snapshot in (snap, loaded):
            self.assertEqual(snapshot.system_prompt, system)
            # dict equality alone would miss a change in the wire order.
            self.assertEqual(json.dumps(snapshot.tool_definitions), json.dumps(tools))
        self.assertEqual(loaded.static_fingerprint, snap.static_fingerprint)
        self.assertEqual(loaded.history_turns, ())
        self.assertEqual(loaded.begin_dialogs, (("user", "你好"), ("assistant", "你好呀")))
        self.assertEqual(loaded.prompt_cache_key, "k-persist-1")

        # After cold restart, resolve_prefix populates ONLY fresh stored dialogue without
        # splicing stale Turn-1 turns in front of today's conversation.
        cold_resolved = ReactiveContinuationBuilder.resolve_prefix(
            snapshot=loaded,
            role_instruction="角色本体",
            dialogue=[
                {"role": "user", "text": "今天雨停了", "received_at": "2026-04-10T09:00:00Z"},
                {"role": "assistant", "text": "空气一定很清新", "delivered_at": "2026-04-10T09:01:00Z"},
            ],
        )
        self.assertEqual(
            cold_resolved.history_turns,
            (("user", "今天雨停了"), ("assistant", "空气一定很清新")),
        )
        self.assertNotIn(("user", "刚拍了夕阳"), cold_resolved.history_turns)

        reordered = json.loads(json.dumps(tools, sort_keys=True))
        update = reloaded_store.record(
            ctx, system_prompt=system, tool_definitions=reordered, role_instruction="角色本体",
            begin_dialogs=loaded.begin_dialogs, persist=False,
        )
        self.assertNotEqual(update.static_fingerprint, loaded.static_fingerprint)
        self.assertNotEqual(update.prefix_fingerprint, loaded.prefix_fingerprint)

        # Persona mismatch invalidates hit
        self.assertIsNone(reloaded_store.get(ctx, role_instruction="完全换了另一个人设"))

        # /reset invalidates window snapshot cleanly AND clears _persisted_static so
        # re-recording the identical persona/tools persists cleanly back to SQLite.
        reloaded_store.invalidate_window(ctx, reset_at="2020-01-01T00:00:00+00:00")
        self.assertIsNone(reloaded_store.get(ctx, role_instruction="角色本体"))
        snap_after_reset = reloaded_store.record(
            ctx,
            system_prompt=system,
            tool_definitions=tools,
            role_instruction="角色本体",
            begin_dialogs=(("user", "你好"), ("assistant", "你好呀")),
            history_turns=(("user", "重新开始"), ("assistant", "好呀")),
            prompt_cache_key="k-persist-1",
            persist=False,
        )
        self.assertIsNotNone(snap_after_reset)
        self.assertTrue(reloaded_store.needs_persist(snap_after_reset))
        reloaded_store.persist_snapshot(snap_after_reset)
        reloaded_again = ReactivePrefixStore(app.runtime)
        self.assertIsNotNone(reloaded_again.get(ctx, role_instruction="角色本体"))

    async def test_real_contact_job_wires_always_voice_respecting_voice_enabled(self):
        """ContactJob.voice_reply_always reflects voice_enabled AND voice_trigger_mode=='always' across Stage 1/2."""
        from companion_v2.conversation.reply_management import ReplyManagement

        app = await self.enabled()
        self.settings(app, {
            "compose_protocol": "reactive_continuation_v2",
            "voice_action_enabled": True,
        }).unwrap()
        manager = ReplyManagement(app, self.contact_context())

        # Case 1: voice_enabled=False (even if voice_trigger_mode="always") -> always_voice MUST be False!
        status = manager.status(self.core).unwrap()
        manager.configure(self.core, {
            "operation_key": "voice-off-always",
            "edit_token": status["edit_token"],
            "changes": {"voice_enabled": False, "voice_trigger_mode": "always", "voice_language": "ja"},
        }).unwrap()

        plan_prompts: list[str] = []
        speak_tails: list[str] = []

        async def _staged(envelope):
            if envelope.original.output_format == "proactive_plan":
                plan_prompts.append(envelope.original.user_instruction)
                return answered('{"decision":"send","decision_confidence":0.9,"angle":"打招呼","facts":[],"avoid":[]}')
            speak_tails.append(envelope.original.user_instruction)
            return answered("晚风挺舒服的。")

        self.model_behavior = _staged
        t1 = (await self.contact(app, self.opportunity("always-voice-off"))).unwrap().task
        await self.delivery_state(app, t1.task_id, "delivered")
        self.assertTrue(plan_prompts and speak_tails)
        self.assertNotIn("当前总是语音请设为true", plan_prompts[-1])
        self.assertNotIn("请带<pc_tts>日语口语</pc_tts>", speak_tails[-1])
        self.assertIsNone(self.sent[-1].voice)

        # Case 2: voice_enabled=True AND voice_trigger_mode="always" -> always_voice MUST be True!
        status2 = manager.status(self.core).unwrap()
        manager.configure(self.core, {
            "operation_key": "voice-on-always",
            "edit_token": status2["edit_token"],
            "changes": {
                "voice_enabled": True,
                "voice_trigger_mode": "always",
                "voice_language": "ja",
                "voice_provider_id": "default-tts",
            },
        }).unwrap()

        async def _staged_ja(envelope):
            if envelope.original.output_format == "proactive_plan":
                plan_prompts.append(envelope.original.user_instruction)
                return answered('{"decision":"send","decision_confidence":0.9,"angle":"打招呼","facts":[],"avoid":[]}')
            speak_tails.append(envelope.original.user_instruction)
            return answered("<pc_tts>こんばんは</pc_tts>晚上好呀。")

        self.model_behavior = _staged_ja
        t2 = (await self.contact(app, self.opportunity("always-voice-on"))).unwrap().task
        await self.delivery_state(app, t2.task_id, "delivered")
        self.assertIn("当前总是语音请设为true", plan_prompts[-1])
        self.assertIn("请带<pc_tts>日语口语</pc_tts>", speak_tails[-1])
        self.assertIsNotNone(self.sent[-1].voice)
        self.assertEqual(self.sent[-1].voice.speech, "こんばんは")

    def test_proactive_prose_wire_drops_unpaired_trailing_user_example_and_handles_null_skip_confidence(self):
        from companion_v2.conversation.foreground import BackgroundPromptTrigger
        from companion_v2.foundation.refs import SubjectKind, SubjectRef
        from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, RoleBinding
        from companion_v2.model_gateway.models import ModelEnvelope

        # 1. Accidental JSON skip with null / non-numeric decision_confidence must never raise,
        # and accidental JSON with blank/missing text OR [[PC_SKIP]] with trailing rationale must NEVER leak!
        for raw_json in (
            '{"decision":"skip","decision_confidence":null,"skip_reason":"repetitive"}',
            '{"decision":"skip","decision_confidence":"not-a-number","skip_reason":"other"}',
            '{"decision":"send","text":""}',
            '{"decision":"send","text":"   "}',
            '{"decision":"send"}',
        ):
            parsed, _ = parse_proactive_prose_output(raw_json, confidence=0.77)
            self.assertEqual(parsed["decision"], "skip", raw_json)
            self.assertEqual(parsed["text"], "", raw_json)
            self.assertAlmostEqual(parsed["decision_confidence"], 0.77)

        for skip_with_rationale in (
            "[[PC_SKIP]] 刚才已经聊过了",
            "先不打扰了 [[PC_SKIP]]",
            "<pc_skip/> 对方刚说完要睡了",
        ):
            parsed, _ = parse_proactive_prose_output(skip_with_rationale, confidence=0.81)
            self.assertEqual(parsed["decision"], "skip", skip_with_rationale)
            self.assertEqual(parsed["text"], "", skip_with_rationale)

        # 2. Unpaired trailing user example must be dropped cleanly on proactive_prose wire.
        inst = SCOPE.installation_id
        principal = AuthenticatedHostPrincipal(
            inst, "host-1", SCOPE.platform, "u-1", SCOPE.bot_id, SCOPE.account_id,
        )
        binding = RoleBinding(SCOPE, SubjectRef(inst, SubjectKind.BOT, "role-1"), 1)
        trigger = BackgroundPromptTrigger("opp-unpaired", principal, SCOPE, NOW)
        prose_req = PromptRequest(
            trigger,
            "你是清冷的钢琴手。",
            SealedForegroundContext((), (), ()),
            "",
            binding,
            output_format=PROACTIVE_PROSE_OUTPUT_FORMAT,
            response_format="text",
            shared_system_prefix="你是清冷的钢琴手。",
            persona_examples=(("user", "示例问候"), ("assistant", "示例回复"), ("user", "悬空示例问题")),
            multi_turn_history=(("user", "真实用户消息"), ("assistant", "真实角色回复")),
            user_instruction="<proactive_moment>\n此刻 晚上。\n</proactive_moment>",
        )
        wire = build_wire(ModelEnvelope(prose_req, "", 256, "tok-unpaired"))
        contents = [m["content"] for m in wire.messages]
        self.assertFalse(any("悬空示例问题" in c for c in contents))
        self.assertIn("真实用户消息", contents)
        self.assertEqual(wire.messages[-1]["role"], "user")
        self.assertIn("<proactive_moment>", wire.messages[-1]["content"])

    async def test_reactive_continuation_preserves_emotional_spill_cep_external_scene_and_news_cues(self):
        from unittest.mock import patch

        app = await self.enabled()
        self.settings(app, {"compose_protocol": "reactive_continuation_v2"}).unwrap()

        # Inject CEP v2 external afterglow (e.g. map_companion) and active emotional spill signal.
        app.runtime.external_afterglows_for = lambda _ctx: (
            {"summary": "刚一起沿着海边走了半圈", "mood_cue": "微风惬意"},
        )
        fake_spill = SimpleNamespace(active=True, owner_chat_hint="心里还留着刚才聊天的那点柔软余温")

        seen_plan_prompts = []
        seen_speak_tails = []

        async def staged(envelope):
            if envelope.original.output_format == "proactive_plan":
                seen_plan_prompts.append(envelope.original.user_instruction)
                return answered(json.dumps({
                    "decision": "send",
                    "decision_confidence": 0.9,
                    "angle": "顺着海边散步的余温轻说一句",
                    "facts": ["刚一起沿着海边走了半圈"],
                    "avoid": [],
                }, ensure_ascii=False))
            seen_speak_tails.append(envelope.original.user_instruction)
            return answered("刚才那阵海风吹完，现在整个人还懒洋洋的。")

        self.model_behavior = staged
        with patch.object(
            app.proactive,
            "_emotional_spill_for_contact",
            return_value=(fake_spill, "【轻柔情绪外溢参考】" + fake_spill.owner_chat_hint),
        ):
            task = (await self.contact(app, self.opportunity("reactive-warmth-preserve"))).unwrap().task
            await self.delivery_state(app, task.task_id, "delivered")

        self.assertEqual(len(seen_plan_prompts), 1)
        self.assertIn("刚一起沿着海边走了半圈", seen_plan_prompts[0])
        self.assertIn("心里还留着刚才聊天的那点柔软余温", seen_plan_prompts[0])
        self.assertEqual(len(seen_speak_tails), 1)
        self.assertLessEqual(len(seen_speak_tails[0]), MAX_PROACTIVE_MOMENT_CHARS)
        self.assertIn("刚一起沿着海边走了半圈", seen_speak_tails[0])
        self.assertIn("柔软余温", seen_speak_tails[0])
        saved = json.loads(
            self.runtime.read_one(
                "SELECT record_json FROM proactive_contacts WHERE task_id = ?",
                (task.task_id,),
            )["record_json"]
        )
        self.assertTrue(saved.get("emotional_spill_used"))

    async def test_single_stage_without_plan_profile_falls_back_cleanly_to_legacy_json_with_materials(self):
        from types import MappingProxyType
        from unittest.mock import patch

        # Remove PLAN_KIND from router profiles to simulate single-stage/minimal host.
        app = await self.enabled()
        self.settings(app, {"compose_protocol": "reactive_continuation_v2"}).unwrap()

        seen_requests = []

        async def single_legacy(envelope):
            seen_requests.append(envelope.original)
            return answered('{"decision":"send","text":"单阶段安全回退，完整保留材料。"}')

        self.model_behavior = single_legacy
        profiles_without_plan = MappingProxyType({
            k: v for k, v in app.gateway.router.profiles.items() if k != "proactive.plan"
        })
        with patch.object(app.gateway.router, "profiles", profiles_without_plan):
            task = (await self.contact(app, self.opportunity("no-plan-fallback"))).unwrap().task
        await self.delivery_state(app, task.task_id, "delivered")
        self.assertEqual(len(seen_requests), 1)
        self.assertEqual(seen_requests[0].output_format, "proactive_contact")
        self.assertTrue(any(m.purpose == "contact_intent" for m in seen_requests[0].context.materials))
        saved = json.loads(
            self.runtime.read_one(
                "SELECT record_json FROM proactive_contacts WHERE task_id = ?",
                (task.task_id,),
            )["record_json"]
        )
        self.assertEqual(saved["compose_protocol"], "legacy_json")

    async def test_record_reactive_prefix_gated_by_opt_in_and_dedups_static_sqlite_writes(self):
        from unittest.mock import patch

        app = await self.enabled()
        ctx = self.contact_context()
        store = app.reactive_prefix_store

        # 1. Default legacy_json -> ZERO in-memory capture & ZERO SQLite writes!
        await app.proactive.record_reactive_prefix(
            ctx,
            system_prompt="角色本体",
            role_instruction="角色本体",
            history_turns=(("user", "hi"),),
            prompt_cache_key="k-gate-1",
        )
        self.assertIsNone(store.get_cached(ctx, role_instruction="角色本体"))
        rows = app.runtime.read_all(
            "SELECT key FROM runtime_metadata WHERE key LIKE 'reactive_prefix:v1:%'", (),
        )
        self.assertEqual(list(rows), [])

        # 2. reactive_continuation_v2 enabled BUT cache_sharing_proactive=False -> still ZERO writes!
        self.settings(app, {
            "compose_protocol": "reactive_continuation_v2",
            "cache_sharing_proactive": False,
        }).unwrap()
        await app.proactive.record_reactive_prefix(
            ctx,
            system_prompt="角色本体",
            role_instruction="角色本体",
            history_turns=(("user", "hi"),),
            prompt_cache_key="k-gate-1",
        )
        self.assertIsNone(store.get_cached(ctx, role_instruction="角色本体"))

        # 3. Both enabled -> 5 rolling foreground turns with identical static prefix write SQLite ONLY ONCE!
        self.settings(app, {
            "compose_protocol": "reactive_continuation_v2",
            "cache_sharing_proactive": True,
        }).unwrap()
        persist_calls = []
        orig_persist = store.persist_snapshot

        def _counting_persist(snap):
            persist_calls.append(snap)
            return orig_persist(snap)

        with patch.object(store, "persist_snapshot", side_effect=_counting_persist):
            for idx in range(1, 6):
                await app.proactive.record_reactive_prefix(
                    ctx,
                    system_prompt="角色本体\n\n【角色稳定档案】\n稳定不动",
                    role_instruction="角色本体",
                    history_turns=(("user", f"消息 {idx}"), ("assistant", f"回复 {idx}")),
                    tool_definitions=({"name": "weather", "description": "w", "parameters": {"type": "object", "properties": {}}},),
                    prompt_cache_key="k-static-1",
                    submit=lambda fn: fn(),
                )
        self.assertEqual(len(persist_calls), 1, "rolling history turns must NOT rewrite SQLite every turn")
        live_snap = store.get_cached(ctx, role_instruction="角色本体")
        self.assertIsNotNone(live_snap)
        self.assertEqual(live_snap.history_turns[-1], ("assistant", "回复 5"))

    async def test_proactive_prose_passes_interaction_and_linked_activity_to_recent_timing(self):
        from datetime import timedelta
        from unittest.mock import patch

        app = await self.enabled()
        self.settings(app, {"compose_protocol": "reactive_continuation_v2"}).unwrap()
        now = self.clock.now()
        linked_at = (now - timedelta(minutes=12)).isoformat()
        seen_tails = []

        async def staged(envelope):
            if envelope.original.output_format == "proactive_plan":
                return answered('{"decision":"send","decision_confidence":0.9,"angle":"打招呼","facts":[],"avoid":[]}')
            seen_tails.append(envelope.original.user_instruction)
            return answered("刚才聊完还没走远呢。")

        self.model_behavior = staged
        with patch.object(
            app.proactive,
            "_linked_activity_timing",
            return_value={"latest_input_at": linked_at, "latest_reply_at": linked_at},
        ):
            task = (await self.contact(app, self.opportunity("reactive-linked-timing"))).unwrap().task
            await self.delivery_state(app, task.task_id, "delivered")

        self.assertEqual(len(seen_tails), 1)
        self.assertIn("12 分钟", seen_tails[0])

    async def test_non_voice_purposes_never_synthesize_voice_even_with_always_voice_or_media_plan(self):
        """news/environment/screen NEVER synthesize voice even when voice_reply_always=True and Stage 1 sets media_plan.voice=True."""
        from datetime import timedelta
        from companion_v2.conversation.reply_management import ReplyManagement

        app = await self.enabled()
        self.settings(app, {
            "compose_protocol": "reactive_continuation_v2",
            "voice_action_enabled": True,
            "voice_action_cooldown_minutes": 0,
            "max_contacts_24h": 10,
            "interval_seconds": 60,
            "dedup_enabled": False,
        }).unwrap()
        manager = ReplyManagement(app, self.contact_context())
        status = manager.status(self.core).unwrap()
        manager.configure(self.core, {
            "operation_key": "non-voice-purpose-always",
            "edit_token": status["edit_token"],
            "changes": {
                "voice_enabled": True,
                "voice_trigger_mode": "always",
                "voice_generation_mode": "plain",
                "voice_language": "ja",
                "voice_foreign_text_mode": "translation",
                "voice_provider_id": "default-tts",
            },
        }).unwrap()

        for idx, purpose in enumerate(("news", "environment", "screen")):
            self.clock.advance(timedelta(minutes=5))
            plan_prompts: list[str] = []
            speak_tails: list[str] = []

            async def _staged(envelope, _purpose=purpose):
                if envelope.original.output_format == "proactive_plan":
                    plan_prompts.append(envelope.original.user_instruction)
                    return answered(
                        '{"decision":"send","decision_confidence":0.92,"angle":"分享近况","facts":[],"avoid":[],'
                        '"media_plan":{"voice":true,"poke":false}}'
                    )
                speak_tails.append(envelope.original.user_instruction)
                # Even if a misbehaving model still wraps stray <pc_tts>, visible text must stay clean and voice=None.
                return answered(f"<pc_tts>ニュースだよ。</pc_tts>刚看到一条挺有意思的动态（{_purpose}）。")

            self.model_behavior = _staged
            opp = self.opportunity(f"non-voice-{purpose}-{idx}")
            task = (await self.contact(app, opp, intents=(self.intent(opp, purpose=purpose, identifier=f"th-{purpose}-{idx}"),))).unwrap().task
            await self.delivery_state(app, task.task_id, "delivered")

            self.assertTrue(plan_prompts and speak_tails, purpose)
            self.assertNotIn("当前总是语音请设为true", plan_prompts[-1], purpose)
            self.assertNotIn("请带<pc_tts>", speak_tails[-1], purpose)
            self.assertNotIn("或<pc_tts>", speak_tails[-1], purpose)
            self.assertIsNone(self.sent[-1].voice, f"purpose={purpose} must never synthesize voice")
            self.assertNotIn("ニュース", self.sent[-1].text, f"purpose={purpose} must not leak raw Japanese")
            self.assertIn("刚看到一条挺有意思的动态", self.sent[-1].text, purpose)

    async def test_foreign_language_plain_mode_proactive_voice_e2e_always_and_media_plan(self):
        """E2E ja/en voice under generation_mode='plain' + foreign_text_mode='translation' separates Chinese text & foreign TTS."""
        from datetime import timedelta
        from companion_v2.conversation.reply_management import ReplyManagement

        app = await self.enabled()
        self.settings(app, {
            "compose_protocol": "reactive_continuation_v2",
            "voice_action_enabled": True,
            "voice_action_cooldown_minutes": 0,
            "max_contacts_24h": 10,
            "interval_seconds": 60,
            "dedup_enabled": False,
        }).unwrap()
        manager = ReplyManagement(app, self.contact_context())

        # Case 1: generation_mode="plain" + trigger_mode="always" + language="ja" + foreign_text_mode="translation"
        status1 = manager.status(self.core).unwrap()
        manager.configure(self.core, {
            "operation_key": "ja-plain-always-translation",
            "edit_token": status1["edit_token"],
            "changes": {
                "voice_enabled": True,
                "voice_trigger_mode": "always",
                "voice_generation_mode": "plain",
                "voice_language": "ja",
                "voice_foreign_text_mode": "translation",
                "voice_provider_id": "ja-tts",
            },
        }).unwrap()

        speak_tails: list[str] = []

        async def _staged_ja_always(envelope):
            if envelope.original.output_format == "proactive_plan":
                return answered('{"decision":"send","decision_confidence":0.91,"angle":"关心下班","facts":[],"avoid":[]}')
            speak_tails.append(envelope.original.user_instruction)
            return answered("<pc_tts>こんばんは、今日も疲れた？</pc_tts>晚上好呀，今天累不累？")

        self.model_behavior = _staged_ja_always
        t1 = (await self.contact(app, self.opportunity("ja-plain-always"))).unwrap().task
        await self.delivery_state(app, t1.task_id, "delivered")
        self.assertIn("请带<pc_tts>日语口语</pc_tts>", speak_tails[-1])
        self.assertEqual(self.sent[-1].text, "晚上好呀，今天累不累？")
        self.assertNotIn("こんばんは", self.sent[-1].text)
        self.assertIsNotNone(self.sent[-1].voice)
        self.assertEqual(self.sent[-1].voice.speech, "こんばんは、今日も疲れた？")

        # Case 2: Non-always (trigger_mode="request") + Stage 1 media_plan.voice=True -> Stage 2 MUST request <pc_tts>日语口语</pc_tts>!
        self.clock.advance(timedelta(minutes=5))
        status2 = manager.status(self.core).unwrap()
        manager.configure(self.core, {
            "operation_key": "ja-plain-request-media-plan",
            "edit_token": status2["edit_token"],
            "changes": {
                "voice_enabled": True,
                "voice_trigger_mode": "request",
                "voice_generation_mode": "plain",
                "voice_language": "ja",
                "voice_foreign_text_mode": "translation",
                "voice_provider_id": "ja-tts",
            },
        }).unwrap()

        async def _staged_ja_plan_voice(envelope):
            if envelope.original.output_format == "proactive_plan":
                return answered(
                    '{"decision":"send","decision_confidence":0.9,"angle":"轻声道晚安","facts":[],"avoid":[],'
                    '"media_plan":{"voice":true,"poke":false}}'
                )
            speak_tails.append(envelope.original.user_instruction)
            return answered("<pc_tts>おやすみ、また明日ね。</pc_tts>晚安，明天见呀。")

        self.model_behavior = _staged_ja_plan_voice
        t2 = (await self.contact(app, self.opportunity("ja-plain-plan-voice"))).unwrap().task
        await self.delivery_state(app, t2.task_id, "delivered")
        self.assertIn("请带<pc_tts>日语口语</pc_tts>", speak_tails[-1])
        self.assertEqual(self.sent[-1].text, "晚安，明天见呀。")
        self.assertNotIn("おやすみ", self.sent[-1].text)
        self.assertIsNotNone(self.sent[-1].voice)
        self.assertEqual(self.sent[-1].voice.speech, "おやすみ、また明日ね。")

        # Case 3: English translation mode unit check via parse_proactive_prose_output
        en_policy = VoiceReplyPolicy(
            trigger_mode="always",
            generation_mode="plain",
            language="en",
            foreign_text_mode="translation",
        )
        en_dec, _ = parse_proactive_prose_output(
            "<pc_tts>Hey, did you get some rest?</pc_tts>嘿，今天好好休息了吗？",
            voice_policy=en_policy,
            always_voice=True,
        )
        self.assertEqual(en_dec["text"], "嘿，今天好好休息了吗？")
        self.assertEqual(en_dec["voice_text"], "Hey, did you get some rest?")
        self.assertTrue(en_dec["voice_intent"])

    def test_resolve_prefix_preserves_repeated_short_replies_and_sorts_mixed_tz_timestamps(self):
        """Suffix-overlap merge preserves repeated short replies ('好'/'嗯') and sorts mixed-offset ISO timestamps accurately."""
        from companion_v2.proactive.reactive_continuation import (
            ReactivePrefixSnapshot,
            _extract_plain_history_turns,
        )

        snap = ReactivePrefixSnapshot(
            scope_key="s",
            window_key="w",
            role_id="r",
            role_revision=1,
            persona_sha256="h",
            system_prompt="角色本体",
            begin_dialogs=(),
            history_turns=(
                ("user", "你好"),
                ("assistant", "在呢"),
                ("user", "好"),
                ("assistant", "那我去忙啦"),
            ),
            tool_definitions=(),
            prefix_fingerprint="fp",
            captured_at="2026-04-06T09:00:00+00:00",
        )
        resolved = ReactiveContinuationBuilder.resolve_prefix(
            snapshot=snap,
            role_instruction="角色本体",
            dialogue=[
                {"role": "user", "text": "好", "received_at": "2026-04-06T16:50:00+08:00"},
                {"role": "assistant", "text": "那我去忙啦", "delivered_at": "2026-04-06T08:55:00Z"},
                {"role": "user", "text": "好", "received_at": "2026-04-06T17:05:00+08:00"},
                {"role": "assistant", "text": "嗯嗯", "delivered_at": "2026-04-06T09:10:00Z"},
            ],
        )
        self.assertEqual(
            resolved.history_turns,
            (
                ("user", "你好"),
                ("assistant", "在呢"),
                ("user", "好"),
                ("assistant", "那我去忙啦"),
                ("user", "好"),
                ("assistant", "嗯嗯"),
            ),
        )
        # Mixed +08:00 (09:05Z) vs Z (08:55Z) must sort chronologically by UTC epoch, not lexicographically.
        ordered = _extract_plain_history_turns(
            dialogue=[
                {"role": "user", "text": "后发的消息", "received_at": "2026-04-06T17:05:00+08:00"},
                {"role": "assistant", "text": "先发的消息", "delivered_at": "2026-04-06T08:55:00Z"},
            ],
            history=(),
        )
        self.assertEqual(ordered, (("assistant", "先发的消息"), ("user", "后发的消息")))

    async def test_capture_filters_no_save_temp_messages_and_parts_and_stage2_respects_cache_sharing_toggle(self):
        """_no_save=True parts/messages never leak into history_turns, optional foreign voice hint names target language, and cache_sharing_proactive=False bypasses persisted snapshots."""
        from astrbot_host.reactive_prefix_capture import capture_foreground_reactive_prefix

        # 1. AstrBot mark_as_temp() sets _no_save=True on parts and ephemeral messages.
        temp_part_obj = SimpleNamespace(type="text", text="[EPHEMERAL_TEMP_PART]", _no_save=True)
        real_part_obj = SimpleNamespace(type="text", text="你好呀", _no_save=False)
        temp_msg_obj = SimpleNamespace(role="user", content="[EPHEMERAL_NO_SAVE_OBJ]", _no_save=True)
        req = SimpleNamespace(
            system_prompt="你是清冷的钢琴手。",
            contexts=[
                {"role": "user", "content": [temp_part_obj, {"type": "text", "text": "[DICT_NO_SAVE]", "_no_save": True}, real_part_obj]},
                {"role": "user", "content": "[EPHEMERAL_NO_SAVE_DICT]", "_no_save": True},
                temp_msg_obj,
                {"role": "assistant", "content": "晚上好"},
            ],
            func_tool=None,
            prompt_cache_key="k-temp-test",
        )
        captured = capture_foreground_reactive_prefix(
            req,
            {"channel": "private", "instruction": "你是清冷的钢琴手。", "stable_prompt_instruction": "你是清冷的钢琴手。"},
        )
        self.assertIsNotNone(captured)
        self.assertEqual(captured["history_turns"], (("user", "你好呀"), ("assistant", "晚上好")))
        # Clean captured turn matches stored_tail in resolve_prefix without duplicating turns.
        snap_clean = ReactivePrefixSnapshot(
            scope_key="s", window_key="w", role_id="r", role_revision="1",
            persona_sha256="h", system_prompt="你是清冷的钢琴手。",
            begin_dialogs=(), history_turns=captured["history_turns"],
            tool_definitions=(), prefix_fingerprint="fp", captured_at="2026-04-06T09:00:00+00:00",
        )
        merged = ReactiveContinuationBuilder.resolve_prefix(
            snapshot=snap_clean,
            role_instruction="你是清冷的钢琴手。",
            dialogue=[
                {"role": "user", "text": "你好呀", "received_at": "2026-04-06T09:00:00Z"},
                {"role": "assistant", "text": "晚上好", "delivered_at": "2026-04-06T09:01:00Z"},
            ],
        )
        self.assertEqual(merged.history_turns, (("user", "你好呀"), ("assistant", "晚上好")))

        # 2. Optional foreign-language voice hint names the target language when always_voice=False.
        ja_opt_tail = ReactiveContinuationBuilder.build_proactive_moment_tail(
            local_weekday="周一", local_time="20:00", angle="随口聊聊",
            voice_available=True, always_voice=False, voice_language="ja",
        )
        self.assertIn("或<pc_tts>日语口语</pc_tts>", ja_opt_tail)
        en_opt_tail = ReactiveContinuationBuilder.build_proactive_moment_tail(
            local_weekday="周一", local_time="20:00", angle="随口聊聊",
            voice_available=True, always_voice=False, voice_language="en",
        )
        self.assertIn("或<pc_tts>英语口语</pc_tts>", en_opt_tail)

        # 3. Turning cache_sharing_proactive=False stops Stage 2 from loading stale persisted SQLite snapshots.
        app = await self.enabled()
        ctx = self.contact_context()
        self.settings(app, {
            "compose_protocol": "reactive_continuation_v2",
            "cache_sharing_proactive": True,
        }).unwrap()
        await app.proactive.record_reactive_prefix(
            ctx,
            system_prompt="STALE_PERSISTED_SYSTEM_PROMPT",
            role_instruction="这是原角色人格，保持自然。",
            tool_definitions=({"name": "stale_tool", "description": "old", "parameters": {"type": "object", "properties": {}}},),
            prompt_cache_key="stale-cache-key-999",
            submit=lambda fn: fn(),
        )
        # Now disable cache_sharing_proactive and verify Stage 2 falls back to synthesized_fallback.
        self.settings(app, {"cache_sharing_proactive": False}).unwrap()
        seen_speak = []

        async def _staged(envelope):
            if envelope.original.output_format == "proactive_plan":
                return answered('{"decision":"send","decision_confidence":0.9,"angle":"随便聊聊","facts":[],"avoid":[]}')
            seen_speak.append(envelope.original)
            return answered("今天天气不错呢。")

        self.model_behavior = _staged
        task = (await self.contact(app, self.opportunity("cache-sharing-off"))).unwrap().task
        await self.delivery_state(app, task.task_id, "delivered")
        self.assertEqual(len(seen_speak), 1)
        self.assertNotIn("STALE_PERSISTED_SYSTEM_PROMPT", seen_speak[0].shared_system_prefix or "")
        self.assertEqual(seen_speak[0].prefix_tool_definitions, ())
        self.assertEqual(seen_speak[0].prefix_cache_key, "")

    async def test_prompt_cache_key_strict_error_matching_provider_opt_out_and_day_rollover_expiry(self):
        """400 naming another parameter never triggers prompt_cache_key downgrade; enable_prompt_cache_key='off' & Azure omit it; schedule_persist rolls back on submit failure; local-day rollover expires cold snapshots."""
        from datetime import datetime, timedelta, timezone
        from companion_v2.adapters.astrbot.provider import (
            _PROMPT_CACHE_KEY_LOCK,
            _PROMPT_CACHE_KEY_UNSUPPORTED,
            _prompt_cache_key_negatively_cached,
            _prompt_cache_key_unsupported,
            _provider_allows_prompt_cache_key,
        )

        # 1. _prompt_cache_key_unsupported strictly requires "prompt_cache_key" in error text.
        unrelated_400 = RuntimeError("Error code: 400 - {'error': {'message': 'Unknown parameter: reasoning_effort'}}")
        unrelated_400.status_code = 400
        self.assertFalse(_prompt_cache_key_unsupported(unrelated_400))
        extra_422 = RuntimeError("422 extra inputs are not permitted: tool_choice")
        extra_422.status_code = 422
        self.assertFalse(_prompt_cache_key_unsupported(extra_422))
        real_400 = RuntimeError("400 Unknown parameter: 'prompt_cache_key'")
        real_400.status_code = 400
        self.assertTrue(_prompt_cache_key_unsupported(real_400))

        # 2. Respect enable_prompt_cache_key="off", Azure api_version, and third-party relay auto-guard.
        self.assertFalse(_provider_allows_prompt_cache_key({"enable_prompt_cache_key": "off"}, has_explicit_fg_key=True))
        self.assertFalse(_provider_allows_prompt_cache_key({"enable_prompt_cache_key": False}, has_explicit_fg_key=True))
        self.assertFalse(_provider_allows_prompt_cache_key({"api_version": "2024-10-21"}, has_explicit_fg_key=True))
        self.assertFalse(_provider_allows_prompt_cache_key({"api_base": "https://relay.example.com/v1"}, has_explicit_fg_key=False))
        self.assertTrue(_provider_allows_prompt_cache_key({"api_base": "https://relay.example.com/v1"}, has_explicit_fg_key=True))
        self.assertTrue(_provider_allows_prompt_cache_key({"api_base": "https://api.openai.com/v1"}, has_explicit_fg_key=False))
        self.assertTrue(_provider_allows_prompt_cache_key({"enable_prompt_cache_key": "on", "api_base": "https://relay.example.com/v1"}, has_explicit_fg_key=False))

        # Verify unrelated 400 does NOT poison the 30m negative cache.
        with _PROMPT_CACHE_KEY_LOCK:
            _PROMPT_CACHE_KEY_UNSUPPORTED.clear()
        self.assertFalse(_prompt_cache_key_negatively_cached("prov-strict", "gpt-5"))

        # 3. schedule_persist rolls back _persisted_static if submit() raises, AND local-day rollover expires persisted snapshots.
        app = await self.enabled()
        ctx = self.contact_context()
        store = app.reactive_prefix_store
        day1 = datetime(2026, 4, 6, 15, 0, tzinfo=timezone.utc)  # 23:00 Asia/Shanghai
        snap = store.record(
            ctx,
            system_prompt="角色本体\n\n【今日定锚背景】\n昨日穿搭",
            role_instruction="角色本体",
            prompt_cache_key="k-day1",
            at=day1,
            persist=False,
        )
        self.assertIsNotNone(snap)
        self.assertTrue(store.needs_persist(snap))
        store.schedule_persist(snap, submit=lambda _fn: (_ for _ in ()).throw(RuntimeError("queue_full")))
        self.assertTrue(store.needs_persist(snap), "failed submit must roll back _persisted_static for retry")

        store.persist_snapshot(snap)
        reloaded = ReactivePrefixStore(app.runtime)
        # Same local day (23:30 Asia/Shanghai) -> still valid.
        self.assertIsNotNone(
            reloaded.get(ctx, role_instruction="角色本体", at=day1 + timedelta(minutes=30), timezone_name="Asia/Shanghai")
        )
        # Next local day (00:30 Asia/Shanghai) -> expires cleanly!
        self.assertIsNone(
            reloaded.get(ctx, role_instruction="角色本体", at=day1 + timedelta(hours=1, minutes=30), timezone_name="Asia/Shanghai")
        )
        # Day-2 capture with IDENTICAL static prefix refreshes captured_at and persists to SQLite!
        day2 = day1 + timedelta(hours=1, minutes=30)
        snap_day2 = store.record(
            ctx,
            system_prompt="角色本体\n\n【今日定锚背景】\n昨日穿搭",
            role_instruction="角色本体",
            prompt_cache_key="k-day1",
            at=day2,
            timezone_name="Asia/Shanghai",
            persist=False,
        )
        self.assertIsNotNone(snap_day2)
        self.assertNotEqual(snap_day2.captured_at, snap.captured_at)
        self.assertTrue(store.needs_persist(snap_day2, timezone_name="Asia/Shanghai"))
        store.persist_snapshot(snap_day2)
        self.assertFalse(store.needs_persist(snap_day2, timezone_name="Asia/Shanghai"))
        reloaded_day2 = ReactivePrefixStore(app.runtime)
        self.assertIsNotNone(
            reloaded_day2.get(
                ctx,
                role_instruction="角色本体",
                at=day2 + timedelta(minutes=30),
                timezone_name="Asia/Shanghai",
            )
        )

    async def test_reactive_v2_preserves_expression_style_rules_for_stage_request_and_review(self):
        """build_speak_request preserves expression_style_rule materials without changing wire messages,
        so both expression_context.stage_request and style_review_enabled execute normally."""
        from datetime import datetime, timezone
        from unittest.mock import patch
        from companion_v2.conversation.foreground import (
            BackgroundPromptTrigger,
            PromptMaterial,
            PromptRequest,
            SealedForegroundContext,
        )
        from companion_v2.adapters.astrbot.model_wire import build_wire
        from companion_v2.model_gateway.models import ModelEnvelope
        from companion_v2.proactive.reactive_continuation import ResolvedReactivePrefix

        # 1. Closed <pc_tts> hint on Chinese non-always voice
        tail_zh = ReactiveContinuationBuilder.build_proactive_moment_tail(
            local_weekday="周三",
            local_time="19:15",
            angle="打个招呼",
            voice_available=True,
            always_voice=False,
            voice_language="zh",
            allow_split=True,
        )
        self.assertIn("或<pc_tts>语音</pc_tts>", tail_zh)

        # 2. Wire invariance + material preservation in build_speak_request
        app = await self.enabled()
        ctx = self.contact_context()
        at = datetime(2026, 12, 10, 11, 0, tzinfo=timezone.utc)
        rule_payload = json.dumps(
            {"signal_id": "sig-warm-tone", "rule": "句尾不用生硬反问，语气温和自然"},
            ensure_ascii=False,
        )
        expr_mat = PromptMaterial("role.expression", "expression_style_rule", rule_payload)
        other_mat = PromptMaterial("proactive", "contact_intent", '{"purpose":"chat"}')
        trigger = BackgroundPromptTrigger("trig-expr", ctx.actor.principal, ctx.scope, at)
        base_with_rule = PromptRequest(
            trigger,
            "角色本体",
            SealedForegroundContext((expr_mat, other_mat), (), ()),
            "inst",
            ctx.role_binding,
        )
        base_without_rule = PromptRequest(
            trigger,
            "角色本体",
            SealedForegroundContext((other_mat,), (), ()),
            "inst",
            ctx.role_binding,
        )
        prefix = ResolvedReactivePrefix(
            system_prompt="角色本体",
            begin_dialogs=(),
            history_turns=(("user", "在干嘛"), ("assistant", "刚忙完")),
            tool_definitions=(),
            prefix_fingerprint="fp-expr",
            source="foreground_snapshot",
            prompt_cache_key="k-expr",
        )
        speak_with = ReactiveContinuationBuilder.build_speak_request(
            base_with_rule, prefix=prefix, moment_tail=tail_zh,
        )
        speak_without = ReactiveContinuationBuilder.build_speak_request(
            base_without_rule, prefix=prefix, moment_tail=tail_zh,
        )
        self.assertEqual(speak_with.context.materials, (expr_mat,))
        self.assertEqual(speak_without.context.materials, ())
        wire_with = build_wire(ModelEnvelope(speak_with, "tp", 256, "cfg"))
        wire_without = build_wire(ModelEnvelope(speak_without, "tp", 256, "cfg"))
        self.assertEqual(wire_with.messages, wire_without.messages)
        self.assertEqual(wire_with.tools, wire_without.tools)

        # 3. End-to-end ProactiveContacts verification: stage_request AND expression_review.review both run!
        self.settings(
            app,
            {
                "compose_protocol": "reactive_continuation_v2",
                "proactive_expression_style": "classic_full",
            },
        ).unwrap()
        staged_signal_ids: list[str] = []
        reviewed_calls: list[tuple[str, tuple[str, ...]]] = []

        from companion_v2.conversation.foreground import ContextContribution, ContributionState

        orig_expr_ctx = app.proactive.expression_context
        orig_expr_review = app.proactive.expression_review

        class _SpyExpressionContext:
            def capture(self, _context, _at, *, policy=None, channel="proactive"):
                del policy, channel
                return {"style_review_enabled": True, "state": "ready", "references": ("sig-warm-tone",)}

            def contributions(self, _snapshot, _context, _at, *, policy=None, on_injection=None):
                del policy, on_injection
                return (
                    ContextContribution(
                        "expr-warm-1",
                        "role.expression",
                        "expression_style_rule",
                        ContributionState.READY,
                        rule_payload,
                    ),
                )

            def stage_request(self, request, _context, *, batch_id, at):
                del batch_id, at
                for item in request.context.materials:
                    if item.owner == "role.expression" and item.purpose == "expression_style_rule":
                        staged_signal_ids.append(json.loads(item.payload)["signal_id"])

        class _SpyExpressionReview:
            async def review(self, _run, request, draft, *, protected_statements=()):
                del protected_statements
                rules = tuple(
                    item.payload for item in request.context.materials
                    if item.purpose == "expression_style_rule"
                )
                reviewed_calls.append((draft.text, rules))
                return "刚听完那首曲子，忽然想起你啦。"

        app.proactive.expression_context = _SpyExpressionContext()
        app.proactive.expression_review = _SpyExpressionReview()

        async def two_stage_expr(envelope):
            if envelope.original.output_format == "proactive_plan":
                return answered('{"decision":"send","decision_confidence":0.9,"angle":"分享听歌","facts":[],"avoid":[]}')
            return answered("刚听完那首曲子，你怎么不说话？")

        self.model_behavior = two_stage_expr
        try:
            with patch(
                "companion_v2.proactive.service.expression_settings",
                return_value=SimpleNamespace(style_review_enabled=True),
            ):
                task = (await self.contact(app, self.opportunity("reactive-v2-expr-review"))).unwrap().task
                first_delivery = await self.delivery_state(app, task.task_id, "delivered")
                await self.until(
                    lambda: app.runtime.read_one(
                        "SELECT state FROM execution_tasks WHERE task_id = ?",
                        (first_delivery["task_id"],),
                    )[0]
                    in TERMINAL
                )
        finally:
            app.proactive.expression_context = orig_expr_ctx
            app.proactive.expression_review = orig_expr_review

        self.assertEqual(staged_signal_ids, ["sig-warm-tone"])
        self.assertEqual(len(reviewed_calls), 1)
        self.assertEqual(reviewed_calls[0][0], "刚听完那首曲子，你怎么不说话？")
        self.assertEqual(reviewed_calls[0][1], (rule_payload,))
        self.assertIn("忽然想起你啦", "".join(m.text for m in self.sent))

    async def test_capture_preserves_stripped_system_prompt_and_post_stabilization_hook_order(self):
        """Post-stabilization capture at priority=-1000005 captures canonical sorted tools and
        never resurrects CORE/admin stripped boundary rules from prepared['stable_prompt_instruction']."""
        from datetime import datetime, timezone
        from astrbot_host.reactive_prefix_capture import capture_foreground_reactive_prefix

        # Pure-Python contract: non-empty req.system_prompt is preserved byte-for-byte even when
        # prepared['stable_prompt_instruction'] holds an older unstripped boundary rule.
        unstripped_stable = (
            "固定表达说明。\n"
            '回复末尾附带 <pc_meta>{"mood":"calm","boundary":"none|push|harassment"}</pc_meta>'
        )
        stripped_sys = (
            "你是角色本体。\n\n固定表达说明。\n"
            '回复末尾附带 <pc_meta>{"mood":"calm"}</pc_meta>\n\n'
            "<companion_reply_presentation>自然口语</companion_reply_presentation>"
        )
        req = SimpleNamespace(
            system_prompt=stripped_sys,
            contexts=[{"role": "user", "content": "早安"}],
            func_tool=SimpleNamespace(
                tools=[
                    {"name": "alpha_ext_tool", "description": "plugin tool", "parameters": {"type": "object", "properties": {}}},
                    {"name": "zeta_core_tool", "description": "core tool", "parameters": {"type": "object", "properties": {}}},
                ]
            ),
            prompt_cache_key="k-final",
        )
        captured = capture_foreground_reactive_prefix(
            req,
            {
                "channel": "private",
                "instruction": "你是角色本体。",
                "stable_prompt_instruction": unstripped_stable,
            },
        )
        self.assertIsNotNone(captured)
        self.assertEqual(captured["system_prompt"], stripped_sys)
        self.assertNotIn("harassment", captured["system_prompt"])
        self.assertEqual([t["name"] for t in captured["tool_definitions"]], ["alpha_ext_tool", "zeta_core_tool"])

        # Live AstrBot hook order verification (skipped only in bare-Python env without astrbot SDK).
        try:
            from tests.test_main_no_reply import ENTRY
            from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        except Exception:
            return

        app = await self.enabled()
        ctx = self.contact_context()
        self.settings(
            app,
            {
                "compose_protocol": "reactive_continuation_v2",
                "cache_sharing_proactive": True,
                "quiet_timezone": "Asia/Shanghai",
            },
        ).unwrap()

        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        plugin._kv_prefix_drift_guard = None
        plugin.config = {}
        async def _live_using_provider(*, umo=None):
            return SimpleNamespace(meta=lambda: SimpleNamespace(id="fg-live-provider-1"))

        plugin.staging = SimpleNamespace(
            now=lambda: datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc),
            runtime=app.runtime,
            context=SimpleNamespace(get_using_provider_async=_live_using_provider),
            session=SimpleNamespace(application=app, core_reply_observations=None),
        )
        extras = {
            CORE_REPLY_CONTEXT_EXTRA: {
                "_active_provider_request": req,
                "prepared": {
                    "channel": "private",
                    "context": ctx,
                    "instruction": "你是角色本体。",
                    "stable_prompt_instruction": unstripped_stable,
                    "target_id": "priv-1",
                },
            }
        }
        event = SimpleNamespace(
            unified_msg_origin="onebot:FriendMessage:u1",
            is_admin=lambda: True,
            get_sender_id=lambda: "u1",
            get_extra=lambda k, d=None: extras.get(k, d),
            set_extra=lambda k, v: extras.__setitem__(k, v),
        )
        # Simulate unsorted tools before priority=-1000004 stabilization + real boundary clause before -1000001.
        from companion_v2.conversation.trailing_meta import TRAILING_META_BOUNDARY_FIELD_CLAUSE

        req_live = SimpleNamespace(
            system_prompt=(
                "你是角色本体。\n\n固定表达说明。"
                + TRAILING_META_BOUNDARY_FIELD_CLAUSE
                + "\n<companion_reply_presentation>自然口语</companion_reply_presentation>"
            ),
            contexts=[{"role": "user", "content": "晚上好"}],
            func_tool=SimpleNamespace(
                tools=[
                    SimpleNamespace(name="zeta_core_tool", description="core", parameters={"type": "object", "properties": {}}, active=True),
                    SimpleNamespace(name="alpha_plugin_tool", description="plugin", parameters={"type": "object", "properties": {}}, active=True),
                ]
            ),
            prompt_cache_key="k-live-post",
        )
        extras[CORE_REPLY_CONTEXT_EXTRA]["_active_provider_request"] = req_live
        extras[CORE_REPLY_CONTEXT_EXTRA]["prepared"]["stable_prompt_instruction"] = (
            "固定表达说明。" + TRAILING_META_BOUNDARY_FIELD_CLAUSE
        )
        await plugin.repair_companion_core_request_history(event, req_live)
        await plugin.stabilize_companion_request_tool_order(event, req_live)
        await plugin.observe_companion_kv_prefix_drift(event, req_live)

        snap = app.proactive.reactive_prefix_store.get_cached(ctx, role_instruction="你是角色本体。")
        self.assertIsNotNone(snap)
        self.assertEqual(snap.system_prompt, req_live.system_prompt)
        self.assertNotIn(TRAILING_META_BOUNDARY_FIELD_CLAUSE, snap.system_prompt)
        self.assertNotIn("harassment", snap.system_prompt)
        self.assertIn("<companion_reply_presentation>", snap.system_prompt)
        self.assertEqual([t["name"] for t in snap.tool_definitions], ["alpha_plugin_tool", "zeta_core_tool"])
        self.assertEqual(snap.provider_id, "fg-live-provider-1")

        # Opt-in guard: when compose_protocol reverts to legacy_json, observe hook performs zero capture.
        self.settings(app, {"compose_protocol": "legacy_json"}).unwrap()
        app.proactive.reactive_prefix_store.invalidate_window(ctx)
        await plugin.observe_companion_kv_prefix_drift(event, req_live)
        self.assertIsNone(app.proactive.reactive_prefix_store.get_cached(ctx, role_instruction="你是角色本体。"))

    def test_parse_proactive_prose_strips_echoed_proactive_moment_variants(self):
        """Paired, stray-closing, fullwidth, HTML-escaped, and tag-only <proactive_moment>
        echoes must never leak into visible text (and tag-only resolves to skip)."""
        from companion_v2.conversation.text_processing import (
            InternalExpressionProtocolFilter,
            strip_internal_expression_protocol,
        )

        # 1. Paired literal (even containing example <pc_tts> / [[PC_SKIP]] inside echoed block)
        d1, _ = parse_proactive_prose_output(
            "<proactive_moment>此刻 09:00；或<pc_tts>语音</pc_tts>，不想说只回[[PC_SKIP]]</proactive_moment>\n早安呀",
            confidence=0.9,
        )
        self.assertEqual(d1["decision"], "send")
        self.assertEqual(d1["text"], "早安呀")
        self.assertNotIn("voice_intent", d1)

        # 2. Stray closing tag
        d2, _ = parse_proactive_prose_output("早安呀</proactive_moment>", confidence=0.9)
        self.assertEqual(d2["decision"], "send")
        self.assertEqual(d2["text"], "早安呀")

        # 3. Fullwidth brackets
        d3, _ = parse_proactive_prose_output("＜proactive_moment＞此刻 09:00＜/proactive_moment＞\n起这么早呀", confidence=0.9)
        self.assertEqual(d3["decision"], "send")
        self.assertEqual(d3["text"], "起这么早呀")

        # 4. HTML-escaped tags
        d4, _ = parse_proactive_prose_output(
            "&lt;proactive_moment&gt;此刻 09:00&lt;/proactive_moment&gt;\n刚醒吗",
            confidence=0.9,
        )
        self.assertEqual(d4["decision"], "send")
        self.assertEqual(d4["text"], "刚醒吗")

        # 5. Tag-only output -> skip cleanly (never leaks empty or inner prompt text)
        d5, _ = parse_proactive_prose_output(
            "<proactive_moment>此刻 09:00；或<pc_tts>语音</pc_tts></proactive_moment>",
            confidence=0.9,
        )
        self.assertEqual(d5["decision"], "skip")
        self.assertEqual(d5["text"], "")

        # 6. text_processing non-streaming & streaming protocol cleaners strip proactive_moment too
        self.assertEqual(
            strip_internal_expression_protocol("<proactive_moment>meta</proactive_moment>早安呀</proactive_moment>").strip(),
            "早安呀",
        )
        stream_filter = InternalExpressionProtocolFilter()
        streamed = stream_filter.feed("<proactive_moment>meta</proactive_moment>早安呀") + stream_filter.finish()
        self.assertEqual(streamed.strip(), "早安呀")

    async def test_real_astrbot_conversation_cache_key_derivation_and_markup_begin_dialogs_dedup(self):
        """Derives AstrBot's exact sha256(f'{cid}:{persona_id}')[:32] foreground key (with
        prompt_cache_key_explicit=False), deduplicates markup-bearing begin_dialogs, and strips
        <system_reminder> / <private_companion_context> blocks cleanly."""
        import hashlib
        from astrbot_host.reactive_prefix_capture import capture_foreground_reactive_prefix
        from companion_v2.proactive.cache_sharing import BEGIN_DIALOGS_HEADER

        cid = "conv-real-astrbot-42"
        persona_id = "persona-demo"
        expected_key = hashlib.sha256(f"{cid}:{persona_id}".encode("utf-8")).hexdigest()[:32]
        dialogs_json = json.dumps(
            [
                {"role": "user", "content": "示范问候"},
                {"role": "assistant", "content": "<pc_instr>轻声</pc_instr>示范回复"},
            ],
            ensure_ascii=False,
        )
        req_astrbot = SimpleNamespace(
            system_prompt="你是角色本体。",
            conversation=SimpleNamespace(cid=cid, persona_id="fallback-persona"),
            contexts=[
                {"role": "user", "content": "示范问候"},
                {"role": "assistant", "content": "<pc_instr>轻声</pc_instr>示范回复"},
                {
                    "role": "user",
                    "content": "<system_reminder>系统提示</system_reminder>\n<private_companion_context>上下文</private_companion_context>\n刚下班呀",
                },
                {"role": "assistant", "content": "辛苦啦"},
            ],
            func_tool=None,
        )
        event_with_trace = SimpleNamespace(
            get_extra=lambda k, d=None: persona_id if k == "_trace_persona_id" else d,
        )
        captured = capture_foreground_reactive_prefix(
            req_astrbot,
            {
                "channel": "private",
                "instruction": f"你是角色本体。\n\n{BEGIN_DIALOGS_HEADER}\n{dialogs_json}",
            },
            event=event_with_trace,
        )
        self.assertIsNotNone(captured)
        self.assertEqual(captured["prompt_cache_key"], expected_key)
        self.assertFalse(captured["prompt_cache_key_explicit"])
        self.assertEqual(captured["history_turns"], (("user", "刚下班呀"), ("assistant", "辛苦啦")))

        # Persist and reload from SQLite -> prompt_cache_key_explicit=False survives cold restart!
        app = await self.enabled()
        ctx = self.contact_context()
        snap = app.reactive_prefix_store.record(
            ctx,
            system_prompt=captured["system_prompt"],
            role_instruction=captured["role_instruction"],
            begin_dialogs=captured["begin_dialogs"],
            history_turns=captured["history_turns"],
            tool_definitions=captured["tool_definitions"],
            prompt_cache_key=captured["prompt_cache_key"],
            prompt_cache_key_explicit=captured["prompt_cache_key_explicit"],
            persist=True,
        )
        self.assertIsNotNone(snap)
        self.assertFalse(snap.prompt_cache_key_explicit)
        reloaded = ReactivePrefixStore(app.runtime).get(ctx, role_instruction=captured["role_instruction"])
        self.assertIsNotNone(reloaded)
        self.assertEqual(reloaded.prompt_cache_key, expected_key)
        self.assertFalse(reloaded.prompt_cache_key_explicit)

    def test_proactive_prose_non_structured_retry_and_think_block_stripping_before_skip_and_tts(self):
        """proactive_prose is excluded from structured JSON retry, and <think>/<thinking> blocks
        quoting [[PC_SKIP]] or <pc_tts> are stripped before skip/voice extraction."""
        from companion_v2.model_gateway.service import is_background_structured_format

        # 1. LocalModelGateway must NEVER classify proactive_prose as structured JSON (no JSON-retry poisoning).
        self.assertFalse(is_background_structured_format(PROACTIVE_PROSE_OUTPUT_FORMAT))
        self.assertTrue(is_background_structured_format("proactive_contact"))
        self.assertTrue(is_background_structured_format("proactive_plan"))

        # 2. <think> quoting [[PC_SKIP]] must NOT falsely skip a real greeting.
        d_think_skip, _ = parse_proactive_prose_output(
            "<think>规则说不想说只回[[PC_SKIP]]，但现在挺想问候的</think>\n早安呀！",
            confidence=0.9,
        )
        self.assertEqual(d_think_skip["decision"], "send")
        self.assertEqual(d_think_skip["text"], "早安呀！")

        # 3. <think> & <thinking> quoting <pc_tts>/<pc_instr> must NOT synthesize spurious TTS or leak instructions.
        ja_policy = VoiceReplyPolicy(language="ja", foreign_text_mode="translation")
        d_think_tts, instr_tts = parse_proactive_prose_output(
            "<think>这次不需要用<pc_instr>温柔</pc_instr><pc_tts>日语口语</pc_tts>，直接打字就好</think>\n早安呀！",
            confidence=0.9,
            voice_policy=ja_policy,
            voice_allowed=True,
        )
        self.assertEqual(d_think_tts["decision"], "send")
        self.assertEqual(d_think_tts["text"], "早安呀！")
        self.assertNotIn("voice_intent", d_think_tts)
        self.assertNotIn("voice_text", d_think_tts)
        self.assertEqual(instr_tts, "")

        d_thinking_tts, _ = parse_proactive_prose_output(
            "<thinking>先考虑一下要不要回[[PC_SKIP]]或<pc_tts>おはよう</pc_tts></thinking>\n起床了吗？",
            confidence=0.9,
            voice_policy=ja_policy,
            voice_allowed=True,
        )
        self.assertEqual(d_thinking_tts["decision"], "send")
        self.assertEqual(d_thinking_tts["text"], "起床了吗？")
        self.assertNotIn("voice_intent", d_thinking_tts)

        # 4. Unclosed <think> / <thinking> (truncated reasoning) MUST resolve to skip, NEVER leak!
        for raw_unclosed in (
            "<think>内部推理：用户刚睡着还是别打扰了",
            "<thinking>内部推理：还在想怎么措辞...",
            "＜think＞全角未闭合推理内容",
            "&lt;think&gt;转义未闭合推理内容",
        ):
            d_unclosed, _ = parse_proactive_prose_output(raw_unclosed, confidence=0.9)
            self.assertEqual(d_unclosed["decision"], "skip", msg=raw_unclosed)
            self.assertEqual(d_unclosed["text"], "", msg=raw_unclosed)

        # 5. Trailing unclosed <think> after valid prose keeps only the visible prefix.
        d_tail, _ = parse_proactive_prose_output("早呀，刚醒吗？<think>补充说明用户昨晚熬夜了", confidence=0.9)
        self.assertEqual(d_tail["decision"], "send")
        self.assertEqual(d_tail["text"], "早呀，刚醒吗？")

        # 6. Orphan closing </think> / </thinking> (relay stripped opener) drops untagged leading reasoning.
        d_orphan, _ = parse_proactive_prose_output(
            "内部推理：先打个招呼吧。\n</think>\n早呀，今天睡得好吗？",
            confidence=0.9,
        )
        self.assertEqual(d_orphan["decision"], "send")
        self.assertEqual(d_orphan["text"], "早呀，今天睡得好吗？")

        d_orphan_skip, _ = parse_proactive_prose_output(
            "内部推理：别用 [[PC_SKIP]]，直接轻松问候就好。\n</thinking>\n早呀！",
            confidence=0.9,
        )
        self.assertEqual(d_orphan_skip["decision"], "send")
        self.assertEqual(d_orphan_skip["text"], "早呀！")

        d_orphan_escaped, _ = parse_proactive_prose_output(
            "内部推理：先打个招呼&lt;/think&gt;\n早安呀",
            confidence=0.9,
        )
        self.assertEqual(d_orphan_escaped["decision"], "send")
        self.assertEqual(d_orphan_escaped["text"], "早安呀")

        # 7. Paired <think> mentioning <think> inside, plus JSON-unwrapped orphan </think>.
        d_mention, _ = parse_proactive_prose_output(
            "<think>注意不要把 <think> 标签发出去</think>\n下午茶喝了什么呀？",
            confidence=0.9,
        )
        self.assertEqual(d_mention["decision"], "send")
        self.assertEqual(d_mention["text"], "下午茶喝了什么呀？")

        d_json_orphan, _ = parse_proactive_prose_output(
            '{"decision":"send","text":"内部想法</think>刚路过一家面包店"}',
            confidence=0.9,
        )
        self.assertEqual(d_json_orphan["decision"], "send")
        self.assertEqual(d_json_orphan["text"], "刚路过一家面包店")

        d_think_before_json, _ = parse_proactive_prose_output(
            '<think>先想一下怎么说</think>\n{"decision":"send","text":"刚路过一家面包店"}',
            confidence=0.9,
        )
        self.assertEqual(d_think_before_json["decision"], "send")
        self.assertEqual(d_think_before_json["text"], "刚路过一家面包店")

        d_json_unclosed, _ = parse_proactive_prose_output(
            '{"decision":"send","text":"<think>未闭合推理"}',
            confidence=0.9,
        )
        self.assertEqual(d_json_unclosed["decision"], "skip")
        self.assertEqual(d_json_unclosed["text"], "")

    async def test_default_foreground_provider_id_capture_and_legacy_persisted_row_fail_closed(self):
        """Default private turns resolve active foreground provider_id via native_context, and
        legacy persisted SQLite rows missing prompt_cache_key_explicit reload fail-closed with local_day."""
        from astrbot_host.reactive_prefix_capture import (
            capture_foreground_reactive_prefix,
            resolve_foreground_provider_id,
        )
        from companion_v2.proactive.cache_sharing import persona_sha256, role_id_for, scope_key_for
        from companion_v2.proactive.reactive_continuation import REACTIVE_PREFIX_METADATA_NS

        req = SimpleNamespace(
            system_prompt="你是角色本体。",
            prompt_cache_key="fg-key-A",
            contexts=[],
            func_tool=None,
        )
        prepared = {"channel": "private", "instruction": "你是角色本体。"}
        event = SimpleNamespace(
            unified_msg_origin="aiocqhttp:FriendMessage:1001",
            get_extra=lambda _k, d=None: d,
        )

        # 1. Async get_using_provider_async resolves meta().id on default foreground turn.
        async_provider = SimpleNamespace(meta=lambda: SimpleNamespace(id="provider-async-A"))

        async def _get_using_async(*, umo=None):
            self.assertEqual(umo, "aiocqhttp:FriendMessage:1001")
            return async_provider

        native_async = SimpleNamespace(get_using_provider_async=_get_using_async)
        resolved_async = await resolve_foreground_provider_id(
            req, prepared, event=event, native_context=native_async,
        )
        self.assertEqual(resolved_async, "provider-async-A")
        captured_async = capture_foreground_reactive_prefix(
            req, prepared, event=event, native_context=native_async, provider_id=resolved_async,
        )
        self.assertEqual(captured_async["provider_id"], "provider-async-A")

        # 2. Sync get_using_provider resolves provider_config["id"] synchronously too.
        sync_provider = SimpleNamespace(provider_config={"id": "provider-sync-B"})
        native_sync = SimpleNamespace(get_using_provider=lambda *, umo=None: sync_provider)
        captured_sync = capture_foreground_reactive_prefix(
            req, prepared, event=event, native_context=native_sync,
        )
        self.assertEqual(captured_sync["provider_id"], "provider-sync-B")

        # 3. Legacy persisted row missing prompt_cache_key_explicit reloads fail-closed (False) with local_day.
        app = await self.enabled()
        ctx = self.contact_context()
        scope_key = scope_key_for(ctx)
        role_inst = "你是角色本体。"
        legacy_row = json.dumps({
            "version": 1,
            "system_prompt": role_inst,
            "begin_dialogs": [],
            "history_turns": [],
            "tool_definitions": [],
            "captured_at": "2026-12-10T08:30:00+00:00",
            "scope_key": scope_key,
            "role_id": role_id_for(ctx),
            "persona_sha256": persona_sha256(role_inst),
            "prompt_cache_key": "legacy-fg-key",
        })
        with app.runtime.transaction() as conn:
            conn.execute(
                """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                   ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                (ReactivePrefixStore._meta_key(scope_key), legacy_row),
            )
        reloaded = ReactivePrefixStore(app.runtime).get(ctx, role_instruction=role_inst)
        self.assertIsNotNone(reloaded)
        self.assertFalse(reloaded.prompt_cache_key_explicit)
        self.assertEqual(reloaded.provider_id, "")
        self.assertEqual(reloaded.local_day, "2026-12-10")

    async def test_persist_snapshot_skips_when_reset_watermark_supersedes_capture(self):
        """An in-flight persist_snapshot after /reset must not write stale data or poison _persisted_static."""
        from datetime import datetime, timedelta, timezone

        app = await self.enabled()
        ctx = self.contact_context()
        store = app.reactive_prefix_store
        t0 = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
        snap = store.record(
            ctx,
            system_prompt="角色本体",
            role_instruction="角色本体",
            prompt_cache_key="k-pre-reset",
            at=t0,
            persist=False,
        )
        self.assertIsNotNone(snap)
        # Simulate /reset completing before in-flight persist runs.
        store.invalidate_window(ctx, reset_at=(t0 + timedelta(minutes=1)).isoformat())
        self.assertFalse(store.persist_snapshot(snap))
        # A subsequent post-reset turn with the same static prefix must still be eligible to persist!
        snap_after = store.record(
            ctx,
            system_prompt="角色本体",
            role_instruction="角色本体",
            prompt_cache_key="k-pre-reset",
            at=t0 + timedelta(minutes=2),
            persist=False,
        )
        self.assertIsNotNone(snap_after)
        self.assertTrue(store.needs_persist(snap_after))
        self.assertTrue(store.persist_snapshot(snap_after))


if __name__ == "__main__":
    unittest.main()
