"""Regression tests for Group Banter Fast-Path (main+low-thinking & optional fast-model split)."""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from tests import test_astrbot_staging_host as _astrbot_test_runtime  # noqa: F401
from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_perception import (
    _maybe_apply_group_banter_fast_path,
    is_group_banter_zero_tool_mode,
)
from astrbot_host.core_reply_tool_dispatch import (
    observe_core_tool_dispatch_begin,
    restore_core_tool_dispatch,
)
from astrbot_host.core_reply_wire_projection import (
    attach_core_reply_wire_compaction,
    install_core_reply_wire_projection,
    project_wire_messages,
    restore_core_reply_wire_projection,
)
from companion_v2.conversation.group_banter_fast_path import (
    GROUP_BANTER_FAST_SYSTEM,
    GROUP_BANTER_MODE_INDEPENDENT_PROVIDER,
    GROUP_BANTER_MODE_SAME_MODEL,
    GroupBanterFastPathConfig,
    evaluate_group_banter_fast_path,
    slice_pure_banter_history,
    slim_group_banter_details,
    strip_banter_tool_prompt_blocks,
)
from companion_v2.foundation.outcome import Outcome


def _laya_bundle(**overrides):
    base = {
        "is_laya_bundle": True,
        "source": "laya",
        "turn_posture": "playful",
        "turn_tone": "neutral",
        "group_mood": "banter",
        "tool_need": "none",
        "media_request": "none",
        "memory_recall_need": "none",
        "host_tool_hint": "none",
        "active_extension_control": "none",
    }
    base.update(overrides)
    return NS(**base)


class _StubEvent:
    def __init__(self, umo="onebot:GroupMessage:grp-1"):
        self.unified_msg_origin = umo
        self._extras = {}

    def get_extra(self, key, default=None):
        return self._extras.get(key, default)

    def set_extra(self, key, value):
        self._extras[key] = value


class GroupBanterFastPathDomainTests(unittest.TestCase):
    def test_default_off_and_zero_wordlist_laya_routing(self):
        # Default upstream config is disabled for least surprise
        default_cfg = GroupBanterFastPathConfig()
        self.assertFalse(default_cfg.enabled)
        self.assertEqual(default_cfg.provider_id, "")
        self.assertEqual(default_cfg.thinking_mode, "inherit")
        self.assertEqual(default_cfg.max_turns, 30)

        dec_off = evaluate_group_banter_fast_path(
            default_cfg, scope_kind="group", turn_intent_bundle=_laya_bundle()
        )
        self.assertFalse(dec_off.use_fast_path)
        self.assertEqual(dec_off.reason, "disabled")

        # Enabled Mode 1 (same flagship model + thinking_mode="low") admits playful/casual group banter
        cfg_3a = GroupBanterFastPathConfig(enabled=True, provider_id="", thinking_mode="low", max_turns=24)
        dec_ok = evaluate_group_banter_fast_path(
            cfg_3a, scope_kind="group", turn_intent_bundle=_laya_bundle(turn_posture="casual")
        )
        self.assertTrue(dec_ok.use_fast_path)
        self.assertEqual(dec_ok.mode, GROUP_BANTER_MODE_SAME_MODEL)
        self.assertFalse(dec_ok.zero_tool_wire)
        self.assertEqual(dec_ok.thinking_mode, "low")
        self.assertEqual(dec_ok.provider_id, "")
        self.assertEqual(dec_ok.max_turns, 24)

        # Enabled Mode 2 (independent fast provider) sets independent_fast_provider + zero_tool_wire=True
        cfg_3b = GroupBanterFastPathConfig(enabled=True, provider_id="fast-flash", thinking_mode="low", max_turns=20)
        dec_3b = evaluate_group_banter_fast_path(cfg_3b, scope_kind="group", turn_intent_bundle=_laya_bundle())
        self.assertTrue(dec_3b.use_fast_path)
        self.assertEqual(dec_3b.mode, GROUP_BANTER_MODE_INDEPENDENT_PROVIDER)
        self.assertTrue(dec_3b.zero_tool_wire)

        # Tightened gate rejects private, non-Laya, help_request, tool_need, media_request,
        # BOTH light & deep memory recall, upset/distressed/angry/hostile turn_tone,
        # serious posture, uncaptioned media, and steering_rerun when initial turn was not banter!
        self.assertFalse(evaluate_group_banter_fast_path(cfg_3a, scope_kind="private", turn_intent_bundle=_laya_bundle()).use_fast_path)
        self.assertFalse(evaluate_group_banter_fast_path(cfg_3a, scope_kind="group", turn_intent_bundle=None).use_fast_path)
        self.assertFalse(evaluate_group_banter_fast_path(cfg_3a, scope_kind="group", turn_intent_bundle=_laya_bundle(is_laya_bundle=False, source="fallback")).use_fast_path)
        self.assertFalse(evaluate_group_banter_fast_path(cfg_3a, scope_kind="group", turn_intent_bundle=_laya_bundle(group_mood="help_request")).use_fast_path)
        self.assertFalse(evaluate_group_banter_fast_path(cfg_3a, scope_kind="group", turn_intent_bundle=_laya_bundle(tool_need="external")).use_fast_path)
        self.assertFalse(evaluate_group_banter_fast_path(cfg_3a, scope_kind="group", turn_intent_bundle=_laya_bundle(media_request="image")).use_fast_path)
        dec_light = evaluate_group_banter_fast_path(cfg_3a, scope_kind="group", turn_intent_bundle=_laya_bundle(memory_recall_need="light"))
        self.assertFalse(dec_light.use_fast_path)
        self.assertEqual(dec_light.reason, "memory_recall_need:light")
        self.assertFalse(evaluate_group_banter_fast_path(cfg_3a, scope_kind="group", turn_intent_bundle=_laya_bundle(memory_recall_need="deep")).use_fast_path)
        self.assertFalse(evaluate_group_banter_fast_path(cfg_3a, scope_kind="group", turn_intent_bundle=_laya_bundle(group_mood="heated")).use_fast_path)
        for bad_tone in ("upset", "stressed", "distressed", "angry", "hostile"):
            dec_tone = evaluate_group_banter_fast_path(cfg_3a, scope_kind="group", turn_intent_bundle=_laya_bundle(turn_tone=bad_tone))
            self.assertFalse(dec_tone.use_fast_path, bad_tone)
            self.assertEqual(dec_tone.reason, f"turn_tone:{bad_tone}")
        self.assertFalse(evaluate_group_banter_fast_path(cfg_3a, scope_kind="group", turn_intent_bundle=_laya_bundle(turn_posture="serious")).use_fast_path)
        self.assertFalse(evaluate_group_banter_fast_path(cfg_3a, scope_kind="group", turn_intent_bundle=_laya_bundle(), has_uncaptioned_media=True).use_fast_path)
        dec_steer_blocked = evaluate_group_banter_fast_path(
            cfg_3a, scope_kind="group", turn_intent_bundle=_laya_bundle(), steering_rerun=True, initial_was_banter=False
        )
        self.assertFalse(dec_steer_blocked.use_fast_path)
        self.assertEqual(dec_steer_blocked.reason, "steering_rerun")
        dec_steer_allowed = evaluate_group_banter_fast_path(
            cfg_3a, scope_kind="group", turn_intent_bundle=_laya_bundle(), steering_rerun=True, initial_was_banter=True
        )
        self.assertTrue(dec_steer_allowed.use_fast_path)

    def test_strip_banter_tool_prompt_blocks_removes_deferred_tools_and_skills_only(self):
        raw = (
            "你是冬马和纱，性格直爽傲娇。\n\n"
            "<skills_instructions>\nAvailable skills: memory-steward/SKILL.md\n</skills_instructions>\n\n"
            "<deferred_tool_instructions>\nUse astrbot_tool_search\n</deferred_tool_instructions>\n\n"
            "<skills><skill>demo</skill></skills>\n\n"
            "【群聊自然纯聊通道】\n直接随口接话。"
        )
        cleaned = strip_banter_tool_prompt_blocks(raw)
        self.assertIn("你是冬马和纱，性格直爽傲娇。", cleaned)
        self.assertIn("【群聊自然纯聊通道】", cleaned)
        self.assertNotIn("deferred_tool_instructions", cleaned)
        self.assertNotIn("skills_instructions", cleaned)
        self.assertNotIn("memory-steward", cleaned)
        self.assertNotIn("<skills>", cleaned)

    def test_pure_banter_history_slicer_drops_tool_spans_and_keeps_summary(self):
        history = [
            {"role": "user", "content": "【较早对话材料】先前聊到吉他", "_pc_compaction_summary": True},
        ]
        for idx in range(25):
            history.append({"role": "user", "content": f"闲聊 {idx}"})
            history.append({"role": "assistant", "content": f"回聊 {idx}"})
            if idx % 5 == 0:
                history.append({"role": "assistant", "content": "", "tool_calls": [{"id": f"c{idx}"}]})
                history.append({"role": "tool", "name": "search", "content": "tool dump"})
        sliced = slice_pure_banter_history(history, max_turns=16)
        self.assertEqual(len(sliced), 17)  # 1 summary + 16 dialogue msgs
        self.assertTrue(sliced[0]["_pc_compaction_summary"])
        self.assertFalse(any(m.get("role") == "tool" or m.get("tool_calls") for m in sliced))
        self.assertEqual(sliced[-1]["content"], "回聊 24")

    def test_slim_details_trims_bloat_and_keeps_top2_style_rules(self):
        details = {
            "group_participation_hint": {"reason": "natural_view"},
            "companion_background": {
                "sections": [
                    {"title": "群聊参与参考", "content": "timeline"},
                    {"title": "角色当前状态与作息", "content": "heavy private state"},
                    {"title": "表达习惯参考", "items": ["rule1", "rule2", "rule3", "rule4"]},
                ]
            },
            "conversation": {"almanac": "宜忌"},
            "world_location": {"city": "Tokyo"},
        }
        slim = slim_group_banter_details(details)
        self.assertIn("group_participation_hint", slim)
        self.assertNotIn("conversation", slim)
        self.assertNotIn("world_location", slim)
        secs = slim["companion_background"]["sections"]
        titles = [s["title"] for s in secs]
        self.assertEqual(titles, ["群聊参与参考", "表达习惯参考"])
        self.assertEqual(secs[1]["items"], ["rule1", "rule2"])


class GroupBanterFastPathHostIntegrationTests(unittest.TestCase):
    def test_failed_fast_path_render_keeps_full_request(self):
        req = NS(system_prompt="persona policy extra", func_tool="tools", contexts=[])
        state = {"_perception_policy": "policy", "_extension_prefix": "extra"}
        prepared = {
            "channel": "group", "laya_turn_bundle": _laya_bundle(),
            "group_banter_fast_path_config": {
                "group_banter_fast_path_enabled": True, "group_banter_fast_path_provider_id": "fast",
            },
        }
        with patch("companion_v2.conversation.group_banter_fast_path.slim_group_banter_details",
                   side_effect=ValueError("invalid scene")), self.assertRaises(ValueError):
            _maybe_apply_group_banter_fast_path(
                _StubEvent(), req, state=state, prepared=prepared, details={}, parts=[],
                native_context=NS(get_provider_by_id=lambda _: NS()),
            )
        self.assertEqual(req.system_prompt, "persona policy extra")
        self.assertEqual(req.func_tool, "tools")
        self.assertEqual(state, {"_perception_policy": "policy", "_extension_prefix": "extra"})

    def test_mode1_same_model_preserves_kv_prefix_tools_and_history_and_only_lowers_reasoning(self):
        ev = _StubEvent()
        original_prompt = (
            "你是冬马和纱，性格直爽傲娇。\n"
            "<skills_instructions>memory-steward</skills_instructions>\n"
            "<deferred_tool_instructions>astrbot_tool_search</deferred_tool_instructions>\n\n"
            "【陪伴感知与自然表达】\n保持正常策略"
        )
        original_tools = NS(tools=["memory_companion_recall", "astr_kb_search"])
        original_contexts = [
            {"role": "user", "content": "早啊"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "t1"}]},
            {"role": "tool", "content": "result"},
            {"role": "assistant", "content": "早"},
        ]
        original_parts = [NS(text="【本轮陪伴背景】keep-me")]
        req = NS(
            system_prompt=original_prompt,
            func_tool=original_tools,
            contexts=original_contexts,
            image_urls=[],
            audio_urls=[],
            extra_user_content_parts=original_parts,
        )
        state = {"_perception_policy": "\n\n【陪伴感知与自然表达】\n保持正常策略"}
        ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, state)
        app = NS(
            config={
                "runtime": {
                    "group_banter_fast_path_enabled": True,
                    "group_banter_fast_path_provider_id": "",
                    "group_banter_fast_path_thinking_mode": "low",
                    "group_banter_fast_path_max_turns": 20,
                }
            }
        )
        prepared = {"channel": "group", "laya_turn_bundle": _laya_bundle(turn_posture="playful")}

        activated = _maybe_apply_group_banter_fast_path(
            ev, req, state=state, prepared=prepared,
            details={"group_participation_hint": {"reason": "natural_view"}},
            native_context=NS(get_provider_by_id=lambda _pid: None),
            application=app, parts=req.extra_user_content_parts,
        )
        self.assertTrue(activated)
        self.assertEqual(state["_group_banter_fast_path"]["mode"], GROUP_BANTER_MODE_SAME_MODEL)
        self.assertFalse(state["_group_banter_fast_path"]["zero_tool_wire"])
        self.assertFalse(is_group_banter_zero_tool_mode(ev))
        # 100% KV-Cache prefix preservation: system_prompt, func_tool, contexts, and parts untouched!
        self.assertEqual(req.system_prompt, original_prompt)
        self.assertIs(req.func_tool, original_tools)
        self.assertIs(req.contexts, original_contexts)
        self.assertEqual(len(req.contexts), 4)
        self.assertEqual(req.extra_user_content_parts, original_parts)

        # Mode 1 wire projection MUST NOT slice history or strip XML (keeps 100% KV prefix stability)
        wire_m1 = [
            {"role": "system", "content": original_prompt},
            *original_contexts,
            {"role": "user", "content": "哈哈"},
        ]
        proj_m1, stats_m1 = project_wire_messages(wire_m1, event=ev, req=req)
        self.assertEqual(stats_m1.banter_history_sliced, 0)
        self.assertEqual(stats_m1.banter_prompt_blocks_stripped, 0)
        self.assertIn("deferred_tool_instructions", proj_m1[0]["content"])

        # Runner keeps main provider & tools verbatim, ONLY sets reasoning_effort="low"!
        main_provider = NS(
            provider_config={"id": "sta1n/gemini-4-hydrogen"},
            text_chat=lambda prompt="", reasoning_effort=None: None,
            text_chat_stream=lambda prompt="", reasoning_effort=None: None,
        )

        class _StubRunner:
            def __init__(self, run_context):
                self.run_context = run_context
                self.provider = main_provider
                self._configured_provider = main_provider

            async def _handle_function_tools(self, *a, **kw):
                if False:
                    yield None

            async def step(self, *a, **kw):
                if False:
                    yield None

            def _model_arguments(self, active_provider, func_tool, *, include_model=True):
                return {"func_tool": func_tool, "model": "gemini-4-hydrogen"}

        run_ctx = NS(context=NS(event=ev, _output_turn=None))
        runner = _StubRunner(run_ctx)
        run_ctx.context._output_turn = NS(session=NS(_runner=runner))

        observe_core_tool_dispatch_begin(ev, run_ctx)
        self.assertIs(runner.provider, main_provider)
        payload = runner._model_arguments(main_provider, original_tools)
        self.assertIs(payload["func_tool"], original_tools)
        self.assertEqual(payload["model"], "gemini-4-hydrogen")
        self.assertEqual(payload["reasoning_effort"], "low")
        restore_core_tool_dispatch(ev, run_ctx)

    def test_mode2_independent_provider_uses_zero_tool_wire_and_readonly_history_projection(self):
        ev = _StubEvent()
        heavy_policy = "\n\n【陪伴感知与自然表达】\n超长私聊与设备规则<pc_meta>"
        original_contexts = [
            {"role": "user", "content": "早啊"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "t1"}]},
            {"role": "tool", "content": "result"},
            {"role": "assistant", "content": "早"},
        ]
        req = NS(
            system_prompt=(
                "你是冬马和纱，性格直爽傲娇。\n"
                "<skills_instructions>Read SKILL.md via astrbot_file_read_tool</skills_instructions>\n"
                "<deferred_tool_instructions>Call astrbot_tool_search</deferred_tool_instructions>"
                + heavy_policy
            ),
            func_tool=NS(tools=["tool_a", "tool_b"]),
            contexts=original_contexts,
            image_urls=[],
            audio_urls=[],
            extra_user_content_parts=[],
        )
        state = {"_perception_policy": heavy_policy}
        ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, state)
        app = NS(
            config={
                "runtime": {
                    "group_banter_fast_path_enabled": True,
                    "group_banter_fast_path_provider_id": "fast-flash",
                    "group_banter_fast_path_thinking_mode": "low",
                    "group_banter_fast_path_max_turns": 20,
                }
            }
        )
        prepared = {
            "channel": "group",
            "laya_turn_bundle": _laya_bundle(turn_posture="playful"),
        }
        fast_provider = NS(
            provider_config={"id": "fast-flash"},
            text_chat=lambda prompt="", reasoning_effort=None, **kw: None,
            text_chat_stream=lambda prompt="", reasoning_effort=None, **kw: None,
        )
        native_ctx = NS(get_provider_by_id=lambda pid: fast_provider if pid == "fast-flash" else None)

        activated = _maybe_apply_group_banter_fast_path(
            ev,
            req,
            state=state,
            prepared=prepared,
            details={"group_participation_hint": {"reason": "natural_view"}, "conversation": {"almanac": "x"}},
            native_context=native_ctx,
            application=app,
            parts=req.extra_user_content_parts,
        )
        self.assertTrue(activated)
        self.assertEqual(state["_group_banter_fast_path"]["mode"], GROUP_BANTER_MODE_INDEPENDENT_PROVIDER)
        self.assertTrue(is_group_banter_zero_tool_mode(ev))
        # 100% user persona preserved, heavy plugin policy + deferred_tool/skills XML stripped!
        self.assertIn("你是冬马和纱，性格直爽傲娇。", req.system_prompt)
        self.assertIn(GROUP_BANTER_FAST_SYSTEM, req.system_prompt)
        self.assertNotIn("<pc_meta>", req.system_prompt)
        self.assertNotIn("deferred_tool_instructions", req.system_prompt)
        self.assertNotIn("skills_instructions", req.system_prompt)
        self.assertIsNone(req.func_tool)
        # CRITICAL: request.contexts is NEVER mutated in place (ZERO context.rebased)!
        self.assertIs(req.contexts, original_contexts)
        self.assertEqual(len(req.contexts), 4)

        # Wire compaction refuses to inject companion_v2_read_tool_result in Mode 2
        self.assertFalse(attach_core_reply_wire_compaction(ev, req, config={"runtime": {"tool_result_compaction_enabled": True}}))

        # Read-only outbound wire projection strips XML from system msg & slices history tool spans without mutating caller!
        wire_input = [
            {
                "role": "system",
                "content": "你是冬马和纱。\n<deferred_tool_instructions>late</deferred_tool_instructions>\n" + GROUP_BANTER_FAST_SYSTEM,
            },
            *original_contexts,
            {"role": "user", "content": "哈哈太草了"},
        ]
        wire_snapshot = [dict(m) for m in wire_input]
        projected, stats = project_wire_messages(wire_input, event=ev, req=req)
        self.assertEqual(wire_input, wire_snapshot)  # Caller list & items 100% unmutated!
        self.assertEqual([m["role"] for m in projected], ["system", "user", "assistant", "user"])
        self.assertNotIn("deferred_tool_instructions", projected[0]["content"])
        self.assertEqual(projected[-1]["content"], "哈哈太草了")
        self.assertEqual(stats.banter_history_sliced, 2)
        self.assertEqual(stats.banter_prompt_blocks_stripped, 1)

        # Now wire runner via observe_core_tool_dispatch_begin and verify reasoning_effort="low" + provider switch + clean restore!
        main_provider = NS(
            provider_config={"id": "sta1n/gemini-4-hydrogen"},
            text_chat=lambda prompt="", reasoning_effort=None: None,
            text_chat_stream=lambda prompt="", reasoning_effort=None: None,
        )
        legacy_provider = NS(
            provider_config={"id": "legacy"},
            text_chat=lambda prompt="": None,
        )

        class _StubRunner:
            def __init__(self, run_context):
                self.run_context = run_context
                self.provider = main_provider
                self._configured_provider = main_provider

            async def _handle_function_tools(self, *a, **kw):
                if False:
                    yield None

            async def step(self, *a, **kw):
                if False:
                    yield None

            def _model_arguments(self, active_provider, func_tool, *, include_model=True):
                return {"func_tool": func_tool}

        run_ctx = NS(context=NS(event=ev, _output_turn=None))
        runner = _StubRunner(run_ctx)
        run_ctx.context._output_turn = NS(session=NS(_runner=runner))

        observe_core_tool_dispatch_begin(ev, run_ctx)
        # Mode 2 optional provider switched cleanly for this turn
        self.assertIs(runner.provider, fast_provider)
        # Gemini/modern provider receives reasoning_effort="low" AND func_tool=None even if late hooks re-added tools!
        payload_modern = runner._model_arguments(main_provider, NS(tools=["late_injected_tool"]))
        self.assertIsNone(payload_modern.get("func_tool"))
        self.assertEqual(payload_modern.get("reasoning_effort"), "low")
        # Legacy provider without reasoning_effort parameter is NOT broken and still gets func_tool=None
        payload_legacy = runner._model_arguments(legacy_provider, NS(tools=["late_injected_tool"]))
        self.assertIsNone(payload_legacy.get("func_tool"))
        self.assertNotIn("reasoning_effort", payload_legacy)

        # Clean restore puts original provider & original method back
        restore_core_tool_dispatch(ev, run_ctx)
        self.assertIs(runner.provider, main_provider)
        self.assertIs(runner._configured_provider, main_provider)
        self.assertNotIn("reasoning_effort", runner._model_arguments(main_provider, None))

    def test_steering_rerun_from_non_banter_turn_is_blocked_in_perception(self):
        ev = _StubEvent()
        req = NS(
            system_prompt="你是冬马和纱。",
            func_tool=NS(tools=["memory_companion_recall"]),
            contexts=[],
            image_urls=[],
            audio_urls=[],
            extra_user_content_parts=[],
        )
        state = {}
        ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, state)
        app = NS(
            config={
                "runtime": {
                    "group_banter_fast_path_enabled": True,
                    "group_banter_fast_path_provider_id": "fast-flash",
                    "group_banter_fast_path_thinking_mode": "low",
                }
            }
        )
        # Simulates steering rerun ("O.o" after serious memory query): interrupt_count=1, initial_was_banter=False
        prepared = {
            "channel": "group",
            "laya_turn_bundle": _laya_bundle(turn_posture="casual", memory_recall_need="none"),
            "steering_handle": NS(interrupt_count=1, initial_posture="serious", initial_recall_need="light"),
        }
        activated = _maybe_apply_group_banter_fast_path(
            ev, req, state=state, prepared=prepared, details={},
            native_context=NS(get_provider_by_id=lambda _pid: NS()),
            application=app, parts=req.extra_user_content_parts,
        )
        self.assertFalse(activated)
        self.assertIsNotNone(req.func_tool)
        self.assertNotIn("_group_banter_fast_path", state)

        # Also verify exact B1 contract: steering_rerun=True with steering_initial_was_banter=None/False blocks,
        # while steering_initial_was_banter=True permits banter fast-path!
        for initial_flag, expected in ((False, False), (None, False), (True, True)):
            ev_b1 = _StubEvent()
            req_b1 = NS(
                system_prompt="你是冬马和纱。",
                func_tool=NS(tools=["memory_companion_recall"]),
                contexts=[],
                image_urls=[],
                audio_urls=[],
                extra_user_content_parts=[],
            )
            state_b1 = {}
            ev_b1.set_extra(CORE_REPLY_CONTEXT_EXTRA, state_b1)
            prep_b1 = {
                "channel": "group",
                "laya_turn_bundle": _laya_bundle(turn_posture="casual", memory_recall_need="none"),
                "steering_rerun": True,
                "steering_initial_was_banter": initial_flag,
                "steering_initial_posture": "serious" if initial_flag is False else "playful",
                "steering_initial_recall_need": "light" if initial_flag is False else "none",
                "steering_initial_group_mood": "help_request" if initial_flag is False else "banter",
            }
            res = _maybe_apply_group_banter_fast_path(
                ev_b1, req_b1, state=state_b1, prepared=prep_b1, details={},
                native_context=NS(get_provider_by_id=lambda _pid: NS()),
                application=app, parts=req_b1.extra_user_content_parts,
            )
            self.assertIs(res, expected, f"steering_initial_was_banter={initial_flag!r}")

    def test_inline_runner_payload_uses_fast_model_and_restores_provider(self):
        ev = _StubEvent()
        primary = NS(provider_config={"id": "main"})
        fast = NS(provider_config={"id": "fast"}, get_model=lambda: "small", text_chat=AsyncMock())
        ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {
            "_group_banter_fast_path": {"active": True, "thinking_mode": "low", "provider_id": "fast"},
            "_native_context": NS(get_provider_by_id=lambda pid: fast),
        })
        sent = []

        async def record(payload, *, contexts, streaming):
            sent.append(payload)
            yield NS(role="assistant", completion_text="嗯", is_chunk=False)

        ctx = NS(context=NS(event=ev), messages=[{"role": "user", "content": "hi"}])
        runner = NS(run_context=ctx, provider=primary, req=NS(model="large"), step=AsyncMock(),
                    _handle_function_tools=AsyncMock(), _recorded_responses=record)
        ctx.context._output_turn = NS(session=NS(_runner=runner))
        original = {"func_tool": NS(tools=[]), "model": "large"}

        async def send():
            async for _ in runner._recorded_responses(original, contexts=ctx.messages, streaming=False):
                pass

        observe_core_tool_dispatch_begin(ev, ctx)
        self.assertTrue(install_core_reply_wire_projection(ev, ctx))
        try:
            self.assertIs(runner.provider, fast)
            asyncio.run(send())
            self.assertEqual(sent[0]["model"], "small")
            self.assertEqual(sent[0]["reasoning_effort"], "low")
            self.assertIsNone(sent[0]["func_tool"])
            self.assertEqual(original["model"], "large")
            self.assertIsNotNone(original["func_tool"])
        finally:
            restore_core_reply_wire_projection(ev, ctx)
            restore_core_tool_dispatch(ev, ctx)
        self.assertIs(runner.provider, primary)
        self.assertIs(runner._recorded_responses, record)

    def test_provider_split_replaces_flagship_model_and_maps_off_to_none(self):
        main_provider = NS(
            provider_config={"id": "sta1n/gemini-4-hydrogen"},
            get_model=lambda: "gemini-4-hydrogen",
            text_chat=lambda prompt="", reasoning_effort=None, **kw: None,
            text_chat_stream=lambda prompt="", reasoning_effort=None, **kw: None,
        )
        fast_provider = NS(
            provider_config={"id": "deepseek/deepseek-flash"},
            get_model=lambda: "deepseek-flash",
            text_chat=lambda prompt="", reasoning_effort=None, **kw: None,
            text_chat_stream=lambda prompt="", reasoning_effort=None, **kw: None,
        )
        fast_provider_no_model = NS(
            provider_config={"id": "ollama/local"},
            get_model=lambda: "",
            text_chat=lambda prompt="", reasoning_effort=None, **kw: None,
        )

        class _MirroredToolLoopRunner:
            """Mirrors AstrBot ToolLoopAgentRunner._model_arguments model injection."""

            def __init__(self, run_context):
                self.run_context = run_context
                self.provider = main_provider
                self._configured_provider = main_provider
                self.req = NS(model="gemini-4-hydrogen")

            async def _handle_function_tools(self, *a, **kw):
                if False:
                    yield None

            async def step(self, *a, **kw):
                if False:
                    yield None

            def _model_arguments(self, active_provider, func_tool, *, include_model=True):
                payload = {"func_tool": func_tool}
                if include_model and active_provider is self._configured_provider:
                    payload["model"] = self.req.model
                return payload

        # 1. Fast provider with get_model()="deepseek-flash" & thinking_mode="off" -> "none"
        ev = _StubEvent()
        native_ctx = NS(get_provider_by_id=lambda pid: fast_provider if pid == "deepseek/deepseek-flash" else None)
        ev.set_extra(
            CORE_REPLY_CONTEXT_EXTRA,
            {
                "_group_banter_fast_path": {
                    "active": True,
                    "thinking_mode": "off",
                    "provider_id": "deepseek/deepseek-flash",
                    "max_turns": 24,
                },
                "_native_context": native_ctx,
            },
        )
        run_ctx = NS(context=NS(event=ev, _output_turn=None))
        runner = _MirroredToolLoopRunner(run_ctx)
        run_ctx.context._output_turn = NS(session=NS(_runner=runner))

        observe_core_tool_dispatch_begin(ev, run_ctx)
        self.assertIs(runner.provider, fast_provider)
        payload = runner._model_arguments(fast_provider, NS(tools=["late_tool"]), include_model=True)
        self.assertIsNone(payload.get("func_tool"))
        self.assertEqual(payload.get("model"), "deepseek-flash")
        self.assertEqual(payload.get("reasoning_effort"), "none")
        # include_model=False omits model cleanly
        payload_no_model = runner._model_arguments(fast_provider, None, include_model=False)
        self.assertNotIn("model", payload_no_model)
        restore_core_tool_dispatch(ev, run_ctx)
        self.assertIs(runner.provider, main_provider)
        self.assertIs(runner._configured_provider, main_provider)

        # 2. Fast provider with empty get_model() pops flagship "gemini-4-hydrogen" rather than leaking it!
        ev2 = _StubEvent()
        native_ctx2 = NS(get_provider_by_id=lambda pid: fast_provider_no_model if pid == "ollama/local" else None)
        ev2.set_extra(
            CORE_REPLY_CONTEXT_EXTRA,
            {
                "_group_banter_fast_path": {
                    "active": True,
                    "thinking_mode": "low",
                    "provider_id": "ollama/local",
                    "max_turns": 24,
                },
                "_native_context": native_ctx2,
            },
        )
        run_ctx2 = NS(context=NS(event=ev2, _output_turn=None))
        runner2 = _MirroredToolLoopRunner(run_ctx2)
        run_ctx2.context._output_turn = NS(session=NS(_runner=runner2))

        observe_core_tool_dispatch_begin(ev2, run_ctx2)
        payload2 = runner2._model_arguments(fast_provider_no_model, None, include_model=True)
        self.assertNotIn("model", payload2)
        self.assertEqual(payload2.get("reasoning_effort"), "low")
        restore_core_tool_dispatch(ev2, run_ctx2)

    def test_main_entry_forwards_group_banter_fast_path_config_without_application_config(self):
        root = Path(__file__).resolve().parents[1]
        pkg_name = "_companion_v2_pr3_banter_entry_test"
        if pkg_name not in sys.modules:
            pkg = ModuleType(pkg_name)
            pkg.__path__ = [str(root)]
            sys.modules[pkg_name] = pkg
        mod_name = pkg_name + ".main"
        entry = sys.modules.get(mod_name)
        if entry is None:
            spec = importlib.util.spec_from_file_location(mod_name, root / "main.py")
            entry = importlib.util.module_from_spec(spec)
            sys.modules[mod_name] = entry
            spec.loader.exec_module(entry)

        async def _capture_prepared(runtime_cfg: dict) -> dict:
            plugin = entry.PrivateCompanionV2StagingPlugin.__new__(entry.PrivateCompanionV2StagingPlugin)
            plugin.config = {"runtime": dict(runtime_cfg)}
            plugin._group_debounce = None
            plugin._private_debounce = None
            target = NS(key="grp-route", target_id="grp-live-banter")
            # Mirror live production: session.application has NO `.config` attribute.
            plugin.staging = NS(
                runtime=None,
                now=lambda: 2000.0,
                claims=lambda _event: True,
                target_for_event=lambda _event: target,
                settings=NS(enabled=True),
                settings_error=None,
                _accepting=True,
                _terminated=False,
                session=NS(profile=NS(target=target), application=NS()),
                session_topology=NS(reply_enabled=AsyncMock(return_value=True), schedule_observe=lambda _e: None),
                persona_mapping_for_event=AsyncMock(return_value=NS(role_id="role-kazusa")),
                group_reply_candidate=AsyncMock(return_value=Outcome.success(
                    {"admitted": True, "reason": "role_choice", "mentioned": False}
                )),
                prepare_core_reply=AsyncMock(return_value=Outcome.success(
                    {"channel": "group", "turn_id": "turn-banter-fwd"}
                )),
            )
            captured: dict = {}

            def _capture_prepare_event(_ev, prepared_arg, **_kw):
                captured.update(prepared_arg)

            ev = _StubEvent(umo="onebot:GroupMessage:grp-live-banter")
            ev.platform_meta = NS(name="aiocqhttp")
            ev.message_obj = NS(type=NS(value="GroupMessage"), raw_message={"post_type": "message"}, message=[])
            ev.message_str = "哈哈太草了"
            ev.stop_event = lambda: None

            with (
                patch.object(entry, "prepare_core_reply_decision", new=AsyncMock(return_value={"suppress_reply": False})),
                patch.object(entry, "prepare_core_reply_event", side_effect=_capture_prepare_event),
                patch.object(entry, "prepare_core_reply_segmentation", lambda _e: None),
                patch.object(entry, "prepare_core_reply_streaming_boundary", lambda _e: None),
                patch.object(plugin, "_observe_session", lambda _e: None),
                patch.object(plugin, "_core_reply_delivery_callbacks", lambda _e, _p, target=None: {}),
                patch.object(plugin, "_core_reply_owner_token", lambda: "owner-tok"),
            ):
                await plugin.receive_companion_message(ev)
            return captured

        prepared = asyncio.run(_capture_prepared({
            "group_banter_fast_path_enabled": True,
            "group_banter_fast_path_thinking_mode": "low",
            "group_banter_fast_path_provider_id": "deepseek-fast",
            "group_banter_fast_path_max_turns": 24,
        }))
        self.assertEqual(
            prepared.get("group_banter_fast_path_config"),
            {
                "group_banter_fast_path_enabled": True,
                "group_banter_fast_path_thinking_mode": "low",
                "group_banter_fast_path_provider_id": "deepseek-fast",
                "group_banter_fast_path_max_turns": 24,
            },
        )
        # End-to-end: feed real `prepared` into `_maybe_apply_group_banter_fast_path` with application=NS() (no `.config`)!
        # 1) With a verified independent fast provider -> Mode 2 (zero_tool_wire=True, tools stripped, contexts unmutated)
        prepared["laya_turn_bundle"] = _laya_bundle(turn_posture="playful")
        ev = _StubEvent(umo="onebot:GroupMessage:grp-live-banter")
        req = NS(
            system_prompt="你是冬马和纱。<deferred_tool_instructions>tool</deferred_tool_instructions>",
            func_tool=NS(tools=["memory_search"]),
            contexts=[{"role": "user", "content": "哈哈"}, {"role": "assistant", "content": "笑死"}],
            extra_user_content_parts=[],
            image_urls=[],
            audio_urls=[],
        )
        state = {}
        ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, state)
        fast_stub = NS(provider_config={"id": "deepseek-fast"})
        activated = _maybe_apply_group_banter_fast_path(
            ev,
            req,
            state=state,
            prepared=prepared,
            details={"group_participation_hint": {"reason": "natural_view"}},
            native_context=NS(get_provider_by_id=lambda pid: fast_stub if pid == "deepseek-fast" else None),
            application=NS(),
            parts=req.extra_user_content_parts,
        )
        self.assertTrue(activated)
        self.assertIsNone(req.func_tool)
        self.assertEqual(state["_group_banter_fast_path"]["mode"], GROUP_BANTER_MODE_INDEPENDENT_PROVIDER)
        self.assertTrue(state["_group_banter_fast_path"]["zero_tool_wire"])
        self.assertEqual(state["_group_banter_fast_path"]["thinking_mode"], "low")
        self.assertEqual(state["_group_banter_fast_path"]["provider_id"], "deepseek-fast")
        self.assertEqual(state["_group_banter_fast_path"]["max_turns"], 24)
        # Also verify priority=-1000002 hook clears late 3rd-party tools & XML in Mode 2!
        req.func_tool = NS(tools=["astr_kb_search"])
        req.system_prompt += "\n<skills_instructions>late</skills_instructions>"
        plugin_stub = entry.PrivateCompanionV2StagingPlugin.__new__(entry.PrivateCompanionV2StagingPlugin)
        asyncio.run(plugin_stub.stabilize_companion_request_tool_order(ev, req))
        self.assertIsNone(req.func_tool)
        self.assertNotIn("skills_instructions", req.system_prompt)

        # 2) If configured provider_id is missing/unregistered -> safe degrade to Mode 1 (tools & KV prefix kept intact!)
        ev_missing = _StubEvent(umo="onebot:GroupMessage:grp-live-banter")
        req_missing = NS(
            system_prompt="你是冬马和纱。<deferred_tool_instructions>tool</deferred_tool_instructions>",
            func_tool=NS(tools=["memory_search"]),
            contexts=[{"role": "user", "content": "哈哈"}],
            extra_user_content_parts=[],
            image_urls=[],
            audio_urls=[],
        )
        state_missing = {}
        ev_missing.set_extra(CORE_REPLY_CONTEXT_EXTRA, state_missing)
        activated_missing = _maybe_apply_group_banter_fast_path(
            ev_missing, req_missing, state=state_missing, prepared=prepared,
            details={}, native_context=NS(get_provider_by_id=lambda _pid: None),
            application=NS(), parts=req_missing.extra_user_content_parts,
        )
        self.assertTrue(activated_missing)
        self.assertEqual(state_missing["_group_banter_fast_path"]["mode"], GROUP_BANTER_MODE_SAME_MODEL)
        self.assertFalse(state_missing["_group_banter_fast_path"]["zero_tool_wire"])
        self.assertIsNotNone(req_missing.func_tool)
        self.assertIn("deferred_tool_instructions", req_missing.system_prompt)

    def test_host_options_api_reads_saves_and_resets_group_banter_fast_path(self):
        import json
        from astrbot_host.host_options_api import HostOptionsWebAPI

        config = {"voice_reply": {"enabled": False}, "poke": {}, "runtime": {}}
        saved = []

        def _save(candidate):
            saved.append(candidate)
            config.clear()
            config.update(candidate)

        controller = NS(
            config=config,
            runtime=NS(installation_id="banter-host-inst"),
            _control_lock=asyncio.Lock(),
            _terminated=False,
            now=lambda: None,
            save_plugin_config=_save,
            refresh_settings=lambda: None,
            settings_error=None,
            poke_policy=None,
            settings=NS(),
            session=NS(),
            last_session=None,
        )
        api = HostOptionsWebAPI(controller)

        async def _call(name, body=None):
            payload = json.dumps(body or {}, ensure_ascii=False).encode("utf-8")
            req_obj = NS(username="administrator", query={}, body=AsyncMock(return_value=payload))
            with patch("astrbot_host.host_options_api.request", req_obj), \
                 patch("astrbot_host.host_options_api.require_management_operator", return_value=object()):
                return await getattr(api, name)()

        async def _run():
            snap = await _call("status")
            self.assertEqual(snap["status"], "ok")
            data = snap["data"]
            self.assertEqual(data["group_banter_fast_path"]["group_banter_fast_path_enabled"], False)
            self.assertEqual(data["group_banter_fast_path"]["group_banter_fast_path_thinking_mode"], "inherit")
            self.assertEqual(data["group_banter_fast_path"]["group_banter_fast_path_provider_id"], "")
            self.assertEqual(data["group_banter_fast_path"]["group_banter_fast_path_max_turns"], 30)

            res = await _call("group_banter_fast_path", {
                "edit_token": data["edit_tokens"]["group_banter_fast_path"],
                "changes": {
                    "group_banter_fast_path_enabled": True,
                    "group_banter_fast_path_thinking_mode": "low",
                    "group_banter_fast_path_provider_id": "deepseek/flash",
                    "group_banter_fast_path_max_turns": 24,
                },
            })
            self.assertEqual(res["status"], "ok", res)
            updated = res["data"]["group_banter_fast_path"]
            self.assertTrue(updated["group_banter_fast_path_enabled"])
            self.assertEqual(updated["group_banter_fast_path_thinking_mode"], "low")
            self.assertEqual(updated["group_banter_fast_path_provider_id"], "deepseek/flash")
            self.assertEqual(updated["group_banter_fast_path_max_turns"], 24)
            self.assertEqual(config["runtime"]["group_banter_fast_path_provider_id"], "deepseek/flash")

            reset_res = await _call("group_banter_fast_path", {
                "edit_token": res["data"]["edit_tokens"]["group_banter_fast_path"],
                "changes": {},
                "reset": ["group_banter_fast_path_provider_id"],
            })
            self.assertEqual(reset_res["status"], "ok", reset_res)
            self.assertNotIn("group_banter_fast_path_provider_id", config["runtime"])

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
