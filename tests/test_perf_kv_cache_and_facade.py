"""Regression tests for Layer-1 system_prompt freeze, capability facade, and KV drift attribution."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
from types import SimpleNamespace as NS
import unittest

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_media_prompt import finalize_core_reply_media_request
from astrbot_host.core_reply_capability_dispatch import (
    CAPABILITY_DISPATCH_ACTION,
    consolidate_low_freq_private_tools,
    resolve_capability_dispatch_call,
)
from astrbot_host.kv_prefix_drift_guard import KVPrefixDriftGuard
from companion_v2.execution.models import TaskError, encode
from companion_v2.model_gateway.models import ToolSpec


class _FakeEvent:
    def __init__(self, state: dict):
        self._state = state

    def get_extra(self, key, default=None):
        if key == CORE_REPLY_CONTEXT_EXTRA:
            return self._state
        return default


class _Offered:
    def __init__(self, spec: ToolSpec, owner: str):
        self.spec = spec
        self.owner = owner


class KvCacheFreezeAndFacadeTests(unittest.TestCase):
    def test_media_prompt_freezes_layer1_on_static_contract_and_routes_turn_toggle_to_turn_notes(self):
        base_prepared = {
            "static_contract_features": {"reaction": True, "send_message_to_user": False},
            "configured_voice_reply_policy": None,
            "configured_voice_singsing_enabled": False,
        }
        # Turn 1: reaction enabled
        state_on = {
            "prepared": base_prepared,
            "_reaction_reply": {"capable": True, "enabled": True},
            "_turn_notes": {},
        }
        req1 = NS(system_prompt="BASE_PERSONA")
        finalize_core_reply_media_request(_FakeEvent(state_on), req1)

        # Turn 2: reaction disabled on this turn (cooldown / toggle), static contract still True
        state_off = {
            "prepared": base_prepared,
            "_reaction_reply": {"capable": False, "enabled": False},
            "_turn_notes": {},
        }
        req2 = NS(system_prompt="BASE_PERSONA")
        finalize_core_reply_media_request(_FakeEvent(state_off), req2)

        # Layer-1 system_prompt stays 100% byte-identical!
        self.assertEqual(req1.system_prompt, req2.system_prompt)
        # Per-turn disable notice rides ephemeral _turn_notes["media_state"] instead of system_prompt.
        self.assertIn("media_state", state_off["_turn_notes"])
        self.assertTrue(state_off["_turn_notes"]["media_state"])
        self.assertNotIn("media_state", state_on["_turn_notes"])

    def test_low_freq_private_capability_facade_folds_schemas_and_resolves_cleanly(self):
        schema = encode({"type": "object", "properties": {"id": {"type": "string"}}, "required": []})
        offered = [
            _Offered(ToolSpec("memory.read", "read memory", schema), "memory"),
            _Offered(ToolSpec("diagnostics.inspect", "inspect", schema), "diagnostics"),
            _Offered(ToolSpec("diagnostics.repair.confirm", "confirm", schema), "diagnostics"),
            _Offered(ToolSpec("authoring.create", "author", schema), "authoring"),
            _Offered(ToolSpec("reality.device.status", "device status", schema), "external"),
            _Offered(ToolSpec("reality.device.ring", "device ring", schema), "external"),
        ]
        consolidated, folded = consolidate_low_freq_private_tools(offered, wrap_offered=_Offered)
        self.assertEqual(
            folded,
            (
                "authoring.create",
                "diagnostics.inspect",
                "diagnostics.repair.confirm",
                "reality.device.ring",
                "reality.device.status",
            ),
        )
        actions = [item.spec.action for item in consolidated]
        # 5 low-freq tools collapsed into 1 static capability.dispatch facade (+ memory.read kept directly)
        self.assertEqual(actions, ["memory.read", CAPABILITY_DISPATCH_ACTION])
        dispatch_spec = consolidated[1].spec
        params = json.loads(dispatch_spec.parameters_json)
        self.assertEqual(params["properties"]["action"]["enum"], list(folded))

        target_action, target_args = resolve_capability_dispatch_call(
            {"action": "diagnostics.inspect", "arguments": {"id": "d-1"}},
            allowed_actions=frozenset(folded),
        )
        self.assertEqual(target_action, "diagnostics.inspect")
        self.assertEqual(target_args, {"id": "d-1"})

        with self.assertRaises(TaskError) as err:
            resolve_capability_dispatch_call(
                {"action": "memory.read", "arguments": {}},
                allowed_actions=frozenset(folded),
            )
        self.assertEqual(err.exception.code, "core_tool_unavailable")

    def test_kv_drift_guard_emits_privacy_safe_diff_attribution(self):
        records: list[str] = []

        class _Capture(logging.Handler):
            def emit(self, record):
                records.append(record.getMessage())

        log = logging.getLogger(f"test.kv.attr.{id(self)}")
        log.propagate = False
        log.setLevel(logging.WARNING)
        h = _Capture()
        log.addHandler(h)
        self.addCleanup(log.removeHandler, h)

        guard = KVPrefixDriftGuard(guard_logger=log)
        base = "固定人格。\n\n【角色成长】\n稳定条目。\n"
        drifted = "固定人格。\n\n【角色成长】\n稳定条目。\ncontext_at=2026-12-10T16:02:31+00:00\n"
        guard.observe(
            window_key="w1", scope_kind="private", calendar_day="2026-12-10",
            expected_revision_signature="rev1", system_prompt=base,
        )
        obs = guard.observe(
            window_key="w1", scope_kind="private", calendar_day="2026-12-10",
            expected_revision_signature="rev1", system_prompt=drifted,
        )
        self.assertEqual(obs.status, "drift")
        self.assertIn("kv:context_at", obs.diff_attribution)
        self.assertIn("iso_ts", obs.diff_attribution)
        self.assertEqual(len(records), 1)
        self.assertIn("diff_attr=kv:context_at|iso_ts", records[0])
        self.assertNotIn("2026-12-10T16:02:31", records[0])


if __name__ == "__main__":
    unittest.main()
