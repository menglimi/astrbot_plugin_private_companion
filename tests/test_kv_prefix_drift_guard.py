"""Tests for zero-overhead, read-only KV-Cache prefix drift sentinel."""

from __future__ import annotations

import copy
from datetime import datetime, timezone
import logging
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.kv_prefix_drift_guard import (
    KVPrefixDriftGuard,
    _BEGIN_DIALOGS_SYSTEM_INSTRUCTION,
    observe_core_request_kv_prefix_drift,
    verify_agent_begin_system_prefix_invariant,
)


class _DummyTool:
    def __init__(self, name: str, *, description: str = "", parameters: dict | None = None, active: bool = True):
        self.name = name
        self.description = description or f"tool {name}"
        self.parameters = (
            parameters
            if parameters is not None
            else {"type": "object", "properties": {"q": {"type": "string"}}, "required": []}
        )
        self.active = active


class _FakeEvent:
    def __init__(self, state: dict | None = None, *, umo: str = "aiocqhttp:FriendMessage:u-1"):
        self._state = state
        self.unified_msg_origin = umo

    def get_extra(self, key: str, default=None):
        if key == CORE_REPLY_CONTEXT_EXTRA:
            return self._state
        return default


def _build_prepared(
    *,
    target_id: str = "win-private-1",
    channel: str = "private",
    role_id: str = "role-a",
    binding_revision: int = 1,
    instruction: str = "温柔自然的陪伴角色。",
    config_revision: str | None = None,
) -> dict:
    prepared = {
        "target_id": target_id,
        "channel": channel,
        "instruction": instruction,
        "context": NS(
            key=f"ctx:{target_id}",
            role_binding=NS(role=NS(subject_id=role_id), revision=binding_revision),
            scope=NS(kind=NS(value=channel)),
        ),
        "group_tool_profile": "full",
        "private_tool_profile": "full",
        "private_tool_groups": ("memory", "calendar"),
        "static_contract_features": {"voice": False, "reaction": True},
        "configured_voice_reply_policy": None,
        "configured_voice_singsing_enabled": False,
        "perception_options": (True, False, True),
        "presentation_settings": {
            "style_prompt": "口语自然",
            "prompt_style_mode": "append",
            "enable_humanized_expression": True,
        },
    }
    if config_revision is not None:
        prepared["config_revision"] = config_revision
    return prepared


class _ListHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)

    @property
    def messages(self) -> list[str]:
        return [record.getMessage() for record in self.records]


class KVPrefixDriftGuardTests(unittest.TestCase):
    def setUp(self) -> None:
        self._clock_now = 100.0
        self._logger = logging.getLogger(f"test.kv_prefix_drift_guard.{id(self)}")
        self._logger.propagate = False
        self._logger.setLevel(logging.DEBUG)
        self._handler = _ListHandler()
        self._logger.addHandler(self._handler)
        self.addCleanup(self._logger.removeHandler, self._handler)
        self.guard = KVPrefixDriftGuard(
            max_windows=64,
            alert_cooldown_seconds=1800.0,
            monotonic_clock=lambda: self._clock_now,
            guard_logger=self._logger,
        )

    def test_timestamp_injection_triggers_single_sanitized_warning_and_dedups_repeat(self) -> None:
        base_prompt = (
            "基础人格设定。\n"
            "\n【表达偏好】\n说话自然轻松。\n"
            "\n【角色成长】\n学会了做抹茶蛋糕。\n"
        )
        drifted_prompt_1 = (
            "基础人格设定。\n"
            "\n【表达偏好】\n说话自然轻松。\n"
            "\n【角色成长】\n学会了做抹茶蛋糕。\ncontext_at=2026-12-06T01:02:03.111111+00:00\n"
        )
        drifted_prompt_2 = (
            "基础人格设定。\n"
            "\n【表达偏好】\n说话自然轻松。\n"
            "\n【角色成长】\n学会了做抹茶蛋糕。\ncontext_at=2026-12-06T01:02:09.999999+00:00\n"
        )
        tools = NS(tools=[_DummyTool("memory_recall"), _DummyTool("calendar_read")])
        prepared = _build_prepared()
        event = _FakeEvent({"prepared": prepared, "_reaction_reply": {"capable": True, "enabled": False}})
        day1 = datetime(2026, 12, 6, 9, 0, tzinfo=timezone.utc)

        obs1 = observe_core_request_kv_prefix_drift(
            self.guard, event, NS(system_prompt=base_prompt, func_tool=tools), now=day1
        )
        self.assertIsNotNone(obs1)
        self.assertEqual(obs1.status, "baseline")
        self.assertEqual(self._handler.messages, [])

        # Turn 2: dynamic timestamp injected into 【角色成长】 on the same day & revision.
        req2 = NS(system_prompt=drifted_prompt_1, func_tool=tools)
        obs2 = observe_core_request_kv_prefix_drift(self.guard, event, req2, now=day1)
        self.assertIsNotNone(obs2)
        self.assertEqual(obs2.status, "drift")
        self.assertTrue(obs2.system_drifted)
        self.assertFalse(obs2.tools_drifted)
        self.assertTrue(obs2.alert_emitted)
        self.assertEqual(obs2.changed_blocks, ("~block#2[角色成长]",))
        self.assertEqual(obs2.first_diff_line, 8)
        self.assertEqual(len(self._handler.messages), 1)
        warning_text = self._handler.messages[0]
        self.assertIn("角色成长", warning_text)
        self.assertIn("first_diff_line=8", warning_text)
        # Never leak raw prompt content or raw target id into warnings.
        self.assertNotIn("抹茶蛋糕", warning_text)
        self.assertNotIn("2026-12-06T01:02:03", warning_text)
        self.assertNotIn("win-private-1", warning_text)
        # Request must remain byte-for-byte untouched.
        self.assertEqual(req2.system_prompt, drifted_prompt_1)

        # Turn 3: same block drifts again at the same line within cooldown -> deduped (0 spam).
        self._clock_now += 10.0
        obs3 = observe_core_request_kv_prefix_drift(
            self.guard, event, NS(system_prompt=drifted_prompt_2, func_tool=tools), now=day1
        )
        self.assertIsNotNone(obs3)
        self.assertEqual(obs3.status, "drift_suppressed")
        self.assertFalse(obs3.alert_emitted)
        self.assertEqual(len(self._handler.messages), 1)

    def test_private_user_text_and_custom_headers_never_leak_to_logs_or_memory(self) -> None:
        secret_header = "关于男朋友阿明的秘密"
        secret_body = "手机号13800138000住在静安区私密地址"
        prompt1 = f"基础人格。\n\n【{secret_header}】\n{secret_body}\n"
        prompt2 = f"基础人格。\n\n【{secret_header}】\n{secret_body} 追加内容\n"
        prepared = _build_prepared(target_id="qq-private-987654321")
        event = _FakeEvent({"prepared": prepared})
        now = datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc)

        observe_core_request_kv_prefix_drift(self.guard, event, NS(system_prompt=prompt1, func_tool=None), now=now)
        obs = observe_core_request_kv_prefix_drift(self.guard, event, NS(system_prompt=prompt2, func_tool=None), now=now)

        self.assertEqual(obs.status, "drift")
        self.assertEqual(obs.changed_blocks, ("~block#1[custom_section]",))
        self.assertEqual(len(self._handler.messages), 1)
        logged = self._handler.messages[0]
        self.assertNotIn(secret_header, logged)
        self.assertNotIn(secret_body, logged)
        self.assertNotIn("987654321", logged)
        # Stored in-memory state must also hold zero raw prompt text.
        stored_state = next(iter(self.guard._entries.values()))
        state_repr = repr((stored_state.block_hashes, stored_state.line_hashes, stored_state.system_hash))
        self.assertNotIn(secret_header, state_repr)
        self.assertNotIn(secret_body, state_repr)

    def test_stable_turns_emit_zero_warnings_zero_prompt_mutation_and_zero_sqlite_io(self) -> None:
        prompt = "固定人格。\n\n【表达偏好】\n自然简短。\n"
        tools_list = [_DummyTool("alpha_tool"), _DummyTool("beta_tool")]
        tools = NS(tools=tools_list)
        prepared = _build_prepared()
        event = _FakeEvent({"prepared": prepared})
        now = datetime(2026, 12, 6, 11, 0, tzinfo=timezone.utc)

        snapshot_prompt = copy.deepcopy(prompt)
        snapshot_tool_names = [t.name for t in tools.tools]
        snapshot_tool_params = [copy.deepcopy(t.parameters) for t in tools.tools]

        with patch("sqlite3.connect", side_effect=AssertionError("SQLite must never be touched")):
            first = observe_core_request_kv_prefix_drift(
                self.guard, event, NS(system_prompt=prompt, func_tool=tools), now=now
            )
            self.assertEqual(first.status, "baseline")
            for _ in range(25):
                req = NS(system_prompt=prompt, func_tool=tools)
                obs = observe_core_request_kv_prefix_drift(self.guard, event, req, now=now)
                self.assertEqual(obs.status, "stable")
                self.assertFalse(obs.alert_emitted)
                self.assertEqual(req.system_prompt, snapshot_prompt)
                self.assertEqual([t.name for t in req.func_tool.tools], snapshot_tool_names)
                self.assertEqual([t.parameters for t in req.func_tool.tools], snapshot_tool_params)

        self.assertEqual(self._handler.messages, [])

    def test_revision_upgrade_and_calendar_day_rollover_produce_zero_false_positives(self) -> None:
        tools = NS(tools=[_DummyTool("memory_recall")])
        day1 = datetime(2026, 12, 6, 23, 55, tzinfo=timezone.utc)
        day2 = datetime(2026, 12, 7, 0, 5, tzinfo=timezone.utc)

        ev_v1 = _FakeEvent({"prepared": _build_prepared(binding_revision=1)})
        ev_v2 = _FakeEvent({"prepared": _build_prepared(binding_revision=2)})

        # Baseline on day 1, rev 1.
        obs1 = observe_core_request_kv_prefix_drift(
            self.guard, ev_v1, NS(system_prompt="人格 v1", func_tool=tools), now=day1
        )
        self.assertEqual(obs1.status, "baseline")

        # Revision upgrade on same day -> clean rollover_revision, 0 warnings.
        obs2 = observe_core_request_kv_prefix_drift(
            self.guard, ev_v2, NS(system_prompt="人格 v2\n\n【表达偏好】\n更新后风格", func_tool=tools), now=day1
        )
        self.assertEqual(obs2.status, "rollover_revision")
        self.assertFalse(obs2.alert_emitted)

        # Next calendar day -> clean rollover_day even when daily pinned sections refresh, 0 warnings.
        obs3 = observe_core_request_kv_prefix_drift(
            self.guard, ev_v2, NS(system_prompt="人格 v2\n\n【表达偏好】\n更新后风格\n\n【角色成长】\n新的一天成长", func_tool=tools), now=day2
        )
        self.assertEqual(obs3.status, "rollover_day")
        self.assertFalse(obs3.alert_emitted)
        self.assertEqual(self._handler.messages, [])

    def test_tool_list_add_remove_modify_and_reorder_are_accurately_reported(self) -> None:
        prompt = "固定人格。"
        prepared = _build_prepared(channel="group", target_id="group-42")
        event = _FakeEvent({"prepared": prepared})
        now = datetime(2026, 12, 6, 14, 0, tzinfo=timezone.utc)

        t_a = _DummyTool("tool_alpha")
        t_b = _DummyTool("tool_beta")
        t_c = _DummyTool("tool_gamma")
        t_inactive = _DummyTool("tool_inactive", active=False)

        # Baseline: [tool_alpha, tool_beta] (inactive tool ignored).
        observe_core_request_kv_prefix_drift(
            self.guard, event, NS(system_prompt=prompt, func_tool=NS(tools=[t_a, t_b, t_inactive])), now=now
        )

        # 1. Add tool_gamma & remove tool_beta.
        obs_add_rm = observe_core_request_kv_prefix_drift(
            self.guard, event, NS(system_prompt=prompt, func_tool=NS(tools=[t_a, t_c])), now=now
        )
        self.assertEqual(obs_add_rm.status, "drift")
        self.assertTrue(obs_add_rm.tools_drifted)
        self.assertFalse(obs_add_rm.system_drifted)
        self.assertEqual(obs_add_rm.added_tools, ("tool_gamma",))
        self.assertEqual(obs_add_rm.removed_tools, ("tool_beta",))
        self.assertIn("added_tools=[tool_gamma]", self._handler.messages[-1])
        self.assertIn("removed_tools=[tool_beta]", self._handler.messages[-1])

        # 2. Reorder [tool_gamma, tool_alpha].
        obs_reorder = observe_core_request_kv_prefix_drift(
            self.guard, event, NS(system_prompt=prompt, func_tool=NS(tools=[t_c, t_a])), now=now
        )
        self.assertEqual(obs_reorder.status, "drift")
        self.assertTrue(obs_reorder.tools_reordered)
        self.assertIn("tools_reordered=true", self._handler.messages[-1])

        # 3. Schema change on tool_alpha.
        t_a_v2 = _DummyTool("tool_alpha", description="changed description")
        obs_mod = observe_core_request_kv_prefix_drift(
            self.guard, event, NS(system_prompt=prompt, func_tool=NS(tools=[t_c, t_a_v2])), now=now
        )
        self.assertEqual(obs_mod.status, "drift")
        self.assertEqual(obs_mod.modified_tools, ("tool_alpha",))
        self.assertIn("modified_tools=[tool_alpha]", self._handler.messages[-1])

    def test_bounded_lru_evicts_oldest_window_and_swallows_bad_inputs(self) -> None:
        tiny = KVPrefixDriftGuard(max_windows=2, guard_logger=self._logger)
        for idx in range(3):
            tiny.observe(
                window_key=f"win-{idx}",
                scope_kind="private",
                calendar_day="2026-12-06",
                expected_revision_signature="rev-1",
                system_prompt=f"prompt {idx}",
            )
        self.assertEqual(tiny.window_count(), 2)
        self.assertNotIn(("win-0", "private"), tiny._entries)
        self.assertIn(("win-1", "private"), tiny._entries)
        self.assertIn(("win-2", "private"), tiny._entries)

        # Broken event raising in get_extra is swallowed silently.
        class _BrokenEvent:
            def get_extra(self, _key):
                raise RuntimeError("boom")

        self.assertIsNone(observe_core_request_kv_prefix_drift(tiny, _BrokenEvent(), NS(system_prompt="x")))

    def test_main_hook_wiring_observes_without_mutating_and_skips_internal(self) -> None:
        import asyncio
        from tests.test_main_no_reply import ENTRY

        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        plugin._kv_prefix_drift_guard = self.guard
        plugin.staging = NS(now=lambda: datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc))

        event = _FakeEvent({"prepared": _build_prepared(target_id="hook-win")})
        req1 = NS(system_prompt="人格。\n\n【角色自我提醒】\n保持真诚。\n", func_tool=None)
        req2 = NS(system_prompt="人格。\n\n【角色自我提醒】\n保持真诚。\nnow=2026-12-06T12:00:05Z\n", func_tool=None)

        asyncio.run(plugin.observe_companion_kv_prefix_drift(event, req1))
        asyncio.run(plugin.observe_companion_kv_prefix_drift(event, req2))

        self.assertEqual(len(self._handler.messages), 1)
        self.assertIn("角色自我提醒", self._handler.messages[0])
        self.assertIn("now=2026-12-06T12:00:05Z", req2.system_prompt)

        # Internal DSH events must be skipped cleanly (0 extra observations/warnings).
        import importlib
        prov = importlib.import_module(f"{ENTRY.__package__}.astrbot_host.dsh.provenance")
        internal_event = _FakeEvent({"prepared": _build_prepared(target_id="hook-win")})
        prov.register_internal(
            internal_event,
            prov.InternalCause("ev-int-1", internal_event.unified_msg_origin, "dsh-sess-1"),
        )
        req3 = NS(system_prompt="内部汇报变化\n", func_tool=None)
        asyncio.run(plugin.observe_companion_kv_prefix_drift(internal_event, req3))
        self.assertEqual(len(self._handler.messages), 1)

    def test_agent_begin_allows_deterministic_host_begin_dialogs_instruction(self) -> None:
        base_prompt = "固定人格设定。\n\n【表达偏好】\n自然口语。\n"
        prepared = _build_prepared(target_id="win-bd-1")
        state = {"prepared": prepared}
        event = _FakeEvent(state)
        now = datetime(2026, 12, 28, 15, 30, tzinfo=timezone.utc)

        # Case 1: req.contexts carries static begin_dialogs; ToolLoopAgentRunner.reset()
        # deterministically appends _BEGIN_DIALOGS_SYSTEM_INSTRUCTION to messages[0].
        req = NS(
            system_prompt=base_prompt,
            func_tool=None,
            contexts=[
                {"role": "user", "content": "hi", "_is_begin_dialog": True},
                {"role": "assistant", "content": "hello", "_is_begin_dialog": True},
            ],
        )
        observe_core_request_kv_prefix_drift(self.guard, event, req, now=now)

        run_ctx = NS(
            messages=[
                NS(role="system", content=f"{base_prompt}{_BEGIN_DIALOGS_SYSTEM_INSTRUCTION}"),
                NS(role="user", content="hi", _is_begin_dialog=True),
                NS(role="assistant", content="hello", _is_begin_dialog=True),
                NS(role="user", content="live message", _is_begin_dialog=False),
            ]
        )
        with self.assertNoLogs("astrbot_host.kv_prefix_drift_guard", level="WARNING"):
            self.assertTrue(verify_agent_begin_system_prefix_invariant(event, run_ctx))

        # Case 2: begin_dialogs flag only present on run_context.messages (not req.contexts).
        state2 = {"prepared": prepared}
        event2 = _FakeEvent(state2)
        observe_core_request_kv_prefix_drift(
            self.guard, event2, NS(system_prompt=base_prompt, func_tool=None, contexts=[]), now=now
        )
        with self.assertNoLogs("astrbot_host.kv_prefix_drift_guard", level="WARNING"):
            self.assertTrue(verify_agent_begin_system_prefix_invariant(event2, run_ctx))

        # Case 3: system_prompt already included the tag before on_llm_request.
        already_framed = f"{base_prompt}{_BEGIN_DIALOGS_SYSTEM_INSTRUCTION}"
        state3 = {"prepared": prepared}
        event3 = _FakeEvent(state3)
        observe_core_request_kv_prefix_drift(
            self.guard, event3, NS(system_prompt=already_framed, func_tool=None, contexts=[]), now=now
        )
        with self.assertNoLogs("astrbot_host.kv_prefix_drift_guard", level="WARNING"):
            self.assertTrue(verify_agent_begin_system_prefix_invariant(event3, run_ctx))

    def test_agent_begin_still_catches_rogue_mutation_with_or_without_begin_dialogs(self) -> None:
        base_prompt = "固定人格设定。\n\n【表达偏好】\n自然口语。\n"
        prepared = _build_prepared(target_id="win-bd-rogue")
        now = datetime(2026, 12, 28, 15, 35, tzinfo=timezone.utc)

        # 1) Even with begin_dialogs present, ANY extra rogue suffix must still warn.
        state_bd = {"prepared": prepared}
        event_bd = _FakeEvent(state_bd)
        observe_core_request_kv_prefix_drift(
            self.guard,
            event_bd,
            NS(
                system_prompt=base_prompt,
                func_tool=None,
                contexts=[{"role": "user", "content": "hi", "_is_begin_dialog": True}],
            ),
            now=now,
        )
        rogue_with_bd = NS(
            messages=[
                NS(role="system", content=f"{base_prompt}{_BEGIN_DIALOGS_SYSTEM_INSTRUCTION}\nnow=2026-12-28T15:35:00Z"),
                NS(role="user", content="hi", _is_begin_dialog=True),
            ]
        )
        with self.assertLogs("astrbot_host.kv_prefix_drift_guard", level="WARNING") as captured:
            self.assertFalse(verify_agent_begin_system_prefix_invariant(event_bd, rogue_with_bd))
        self.assertTrue(any("越权改写" in line for line in captured.output))

        # 2) Without begin_dialogs, appending even the static block spuriously must still warn.
        state_no_bd = {"prepared": prepared}
        event_no_bd = _FakeEvent(state_no_bd)
        observe_core_request_kv_prefix_drift(
            self.guard,
            event_no_bd,
            NS(system_prompt=base_prompt, func_tool=None, contexts=[]),
            now=now,
        )
        spurious_no_bd = NS(
            messages=[
                NS(role="system", content=f"{base_prompt}{_BEGIN_DIALOGS_SYSTEM_INSTRUCTION}"),
                NS(role="user", content="live only", _is_begin_dialog=False),
            ]
        )
        with self.assertLogs("astrbot_host.kv_prefix_drift_guard", level="WARNING") as captured2:
            self.assertFalse(verify_agent_begin_system_prefix_invariant(event_no_bd, spurious_no_bd))
        self.assertTrue(any("越权改写" in line for line in captured2.output))


if __name__ == "__main__":
    unittest.main()
