"""Regression tests for two-phase hotpath read-only prefetch concurrency.

Verifies:
1. Stage 1 read-only IO prefetches overlap concurrently via ``asyncio.gather``.
2. Stage 1 never mutates ``req``, ``event``, ``state["_turn_notes"]``, or ``prepared``.
3. Stage 2 serial Apply produces byte-identical ``system_prompt``, tool order,
   ``extra_user_content_parts``, and ``_turn_notes`` regardless of Stage 1 completion order.
4. Slow tool catalog (>350ms) is NEVER skipped by an artificial 300ms timeout.
5. Cancelling mid-Stage-1 leaves zero orphan background tasks.
6. Mid-prep follow-up arrival invalidates stale ``private_bundle`` / ``recall`` while
   preserving valid prefetched entries.
7. Per-step exceptions in Stage 1 are isolated and handled identically in Stage 2.
8. ``internal_report=True`` skips tools, passive_cadence, and group_turn_notes prefetch.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from time import perf_counter
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from astrbot_host import core_reply_prefetch as prefetch_mod
from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_prefetch import (
    HotpathPrefetchBundle,
    prefetch_core_reply_hotpath_io,
    resolve_perception_prefetch,
    unwrap_prefetch,
)
from astrbot_host.core_reply_tools import (
    PrefetchedCoreReplyTools,
    inject_core_turn_notes,
    prepare_group_turn_notes,
)
from astrbot_host.core_reply_cadence import prepare_core_reply_passive_cadence
from astrbot_host.relationship_authority_bridge import attach_v2_relationship_authority_async
from companion_v2.foundation.refs import ScopeKind


class _FakeEvent:
    def __init__(self, state=None, text="hello"):
        self._extras = {}
        if state is not None:
            self._extras[CORE_REPLY_CONTEXT_EXTRA] = state
        self.message_str = text

    def get_extra(self, key, default=None):
        return self._extras.get(key, default)

    def set_extra(self, key, value):
        self._extras[key] = value


class _FakeRequest:
    def __init__(self, prompt="hi", system_prompt="SYS"):
        self.prompt = prompt
        self.system_prompt = system_prompt
        self.func_tool = None
        self.extra_user_content_parts = []
        self.contexts = []


def _group_prepared():
    ctx = SimpleNamespace(
        key="group:1001",
        scope=SimpleNamespace(kind=ScopeKind.GROUP, native_scope_id="1001"),
        actor=SimpleNamespace(principal=SimpleNamespace(native_account_id="u1")),
    )
    return {
        "channel": "group",
        "context": ctx,
        "turn_id": "turn-1",
        "event_id": "ev-1",
        "event_ref": "ref-1",
        "debounced_inputs": (),
        "native_contact_parts": (),
    }


def _private_prepared():
    ctx = SimpleNamespace(
        key="private:u1",
        scope=SimpleNamespace(kind=ScopeKind.PRIVATE, native_scope_id="u1"),
        actor=SimpleNamespace(principal=SimpleNamespace(native_account_id="u1")),
    )
    return {
        "channel": "private",
        "context": ctx,
        "turn_id": "turn-priv-1",
        "event_id": "ev-priv-1",
        "event_ref": "ref-priv-1",
        "debounced_inputs": (),
        "native_contact_parts": (),
        "context_sections": ("relationship_profile",),
        "relationship_profile": {"preferred_address": "旧称呼"},
    }


class TestHotpathReadonlyPrefetchConcurrency(unittest.IsolatedAsyncioTestCase):
    async def test_stage1_runs_concurrently_without_mutating_shared_objects(self):
        prepared = _group_prepared()
        state = {"prepared": prepared}
        event = _FakeEvent(state=state)
        req = _FakeRequest(prompt="group chat", system_prompt="BASE_SYS")
        app = SimpleNamespace(runtime=object())

        active = 0
        peak_concurrency = 0
        mutation_observations = []

        async def _track(name, delay, payload):
            nonlocal active, peak_concurrency
            active += 1
            peak_concurrency = max(peak_concurrency, active)
            # Assert Stage 1 sees completely untouched req/state
            mutation_observations.append((
                name,
                req.system_prompt,
                req.func_tool,
                list(req.extra_user_content_parts),
                state.get("_turn_notes"),
                state.get("_tool_session"),
            ))
            await asyncio.sleep(delay)
            active -= 1
            return payload

        def _make_tracker(name, delay, payload):
            async def _fn(*args, **kwargs):
                return await _track(name, delay, payload)
            return _fn

        with patch.object(prefetch_mod, "prefetch_v2_relationship_authority_io",
                          side_effect=_make_tracker("rel", 0.06, (True, {"preferred_address": "小羽"}))), \
             patch.object(prefetch_mod, "prefetch_core_reply_tools_io",
                          side_effect=_make_tracker("tools", 0.06, "TOOLS_PREFETCH")), \
             patch.object(prefetch_mod, "prefetch_core_reply_passive_cadence_io",
                          side_effect=_make_tracker("cadence", 0.06, {"cue": "短一点", "status": "ok"})), \
             patch.object(prefetch_mod, "prefetch_group_turn_notes_io",
                          side_effect=_make_tracker("group_notes", 0.06, {
                              "group_burst_context": "burst", "group_joke_boundary": "boundary"
                          })), \
             patch.object(prefetch_mod, "prefetch_core_reply_perception_io",
                          side_effect=_make_tracker("perception", 0.06, {"selected_provider": "p1"})):
            started = perf_counter()
            bundle = await prefetch_core_reply_hotpath_io(
                event, req, prepared, application=app, internal_report=False,
            )
            elapsed = perf_counter() - started

        # 5 tasks x 60ms serially would be >= 300ms; concurrent gather finishes well under 220ms
        self.assertGreaterEqual(peak_concurrency, 5)
        self.assertLess(elapsed, 0.22)
        self.assertEqual(bundle.tools, "TOOLS_PREFETCH")
        self.assertEqual(bundle.perception, {"selected_provider": "p1"})
        # Zero mutation during or after Stage 1
        self.assertEqual(req.system_prompt, "BASE_SYS")
        self.assertIsNone(req.func_tool)
        self.assertEqual(req.extra_user_content_parts, [])
        self.assertNotIn("_turn_notes", state)
        self.assertNotIn("_tool_session", state)
        for obs in mutation_observations:
            self.assertEqual(obs[1:], ("BASE_SYS", None, [], None, None))

    async def test_stage2_apply_is_byte_deterministic_under_reversed_completion_orders(self):
        async def _run_with_delays(delays: dict[str, float]):
            prepared = _group_prepared()
            state = {"prepared": prepared}
            event = _FakeEvent(state=state)
            req = _FakeRequest(prompt="test", system_prompt="SYS")
            app = SimpleNamespace(runtime=object())

            async def _delayed(key, payload):
                await asyncio.sleep(delays[key])
                return payload

            cadence_res = {
                "status": "ok", "triggered": True, "cue": "节奏提醒A",
                "engine": "auto_jev", "engine_used": "jev", "posture": "chat",
                "reasons": ("repeat",), "elapsed_ms": 1.0,
            }
            group_res = {
                "group_burst_context": "同屏补充B",
                "group_joke_boundary": "边界提醒C",
            }
            def _make_delayed(key, payload):
                async def _fn(*args, **kwargs):
                    return await _delayed(key, payload)
                return _fn

            with patch.object(prefetch_mod, "prefetch_v2_relationship_authority_io",
                              side_effect=_make_delayed("rel", None)), \
                 patch.object(prefetch_mod, "prefetch_core_reply_tools_io",
                              side_effect=_make_delayed("tools", None)), \
                 patch.object(prefetch_mod, "prefetch_core_reply_passive_cadence_io",
                              side_effect=_make_delayed("cadence", cadence_res)), \
                 patch.object(prefetch_mod, "prefetch_group_turn_notes_io",
                              side_effect=_make_delayed("group", group_res)), \
                 patch.object(prefetch_mod, "prefetch_core_reply_perception_io",
                              side_effect=_make_delayed("perception", {})):
                bundle = await prefetch_core_reply_hotpath_io(
                    event, req, prepared, application=app, internal_report=False,
                )

            # Deterministic Stage 2 Apply
            await attach_v2_relationship_authority_async(
                event, req, prepared, application=app, cache=state,
                prefetched_profile=unwrap_prefetch(bundle.relationship),
            )
            await prepare_core_reply_passive_cadence(
                event, req, application=app,
                prefetched=unwrap_prefetch(bundle.passive_cadence),
            )
            await prepare_group_turn_notes(
                event, prepared, application=app, now=lambda: datetime.now(timezone.utc),
                prefetched=unwrap_prefetch(bundle.group_turn_notes),
            )
            inject_core_turn_notes(event, req)
            return (
                req.system_prompt,
                [getattr(p, "text", str(p)) for p in req.extra_user_content_parts],
                dict(state.get("_turn_notes") or {}),
            )

        order_a = await _run_with_delays({"rel": 0.01, "tools": 0.02, "cadence": 0.03, "group": 0.04, "perception": 0.05})
        order_b = await _run_with_delays({"rel": 0.05, "tools": 0.04, "cadence": 0.03, "group": 0.02, "perception": 0.01})
        self.assertEqual(order_a, order_b)
        self.assertEqual(len(order_a[1]), 3)
        self.assertIn("节奏提醒A", order_a[1][0])
        self.assertIn("同屏补充B", order_a[1][1])
        self.assertIn("边界提醒C", order_a[1][2])

    async def test_slow_tool_catalog_over_350ms_is_never_skipped_by_timeout(self):
        prepared = _private_prepared()
        state = {"prepared": prepared}
        event = _FakeEvent(state=state)
        req = _FakeRequest()
        app = SimpleNamespace(runtime=object())
        sentinel_tools = PrefetchedCoreReplyTools(
            session=SimpleNamespace(),
            offered=("tool_a", "tool_b"),
            image_values=None,
        )

        async def _slow_tools(*args, **kwargs):
            await asyncio.sleep(0.36)
            return sentinel_tools

        with patch.object(prefetch_mod, "prefetch_v2_relationship_authority_io", return_value=None), \
             patch.object(prefetch_mod, "prefetch_core_reply_tools_io", side_effect=_slow_tools), \
             patch.object(prefetch_mod, "prefetch_core_reply_passive_cadence_io", return_value=None), \
             patch.object(prefetch_mod, "prefetch_core_reply_perception_io", return_value={}):
            bundle = await prefetch_core_reply_hotpath_io(
                event, req, prepared, application=app, internal_report=False,
            )

        self.assertIs(unwrap_prefetch(bundle.tools), sentinel_tools)
        self.assertEqual(bundle.tools.offered, ("tool_a", "tool_b"))

    async def test_cancellation_leaves_zero_orphan_tasks(self):
        prepared = _group_prepared()
        state = {"prepared": prepared}
        event = _FakeEvent(state=state)
        req = _FakeRequest()
        app = SimpleNamespace(runtime=object())
        entered = asyncio.Event()
        cancelled_flags = []

        async def _hang(tag):
            entered.set()
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                cancelled_flags.append(tag)
                raise

        def _make_hang(tag):
            async def _fn(*args, **kwargs):
                return await _hang(tag)
            return _fn

        before_tasks = set(asyncio.all_tasks())
        with patch.object(prefetch_mod, "prefetch_v2_relationship_authority_io", side_effect=_make_hang("rel")), \
             patch.object(prefetch_mod, "prefetch_core_reply_tools_io", side_effect=_make_hang("tools")), \
             patch.object(prefetch_mod, "prefetch_core_reply_passive_cadence_io", side_effect=_make_hang("cadence")), \
             patch.object(prefetch_mod, "prefetch_group_turn_notes_io", side_effect=_make_hang("group")), \
             patch.object(prefetch_mod, "prefetch_core_reply_perception_io", side_effect=_make_hang("perception")):
            task = asyncio.create_task(
                prefetch_core_reply_hotpath_io(event, req, prepared, application=app, internal_report=False)
            )
            await entered.wait()
            await asyncio.sleep(0.01)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

        await asyncio.sleep(0.01)
        after_tasks = set(asyncio.all_tasks()) - before_tasks
        self.assertEqual(after_tasks, set())
        self.assertEqual(set(cancelled_flags), {"rel", "tools", "cadence", "group", "perception"})

    async def test_followup_arrival_invalidates_stale_perception_bundle_only(self):
        prepared = _private_prepared()
        req = _FakeRequest(prompt="first message")
        bundle = HotpathPrefetchBundle(
            perception={
                "attention": "lease-1",
                "private_bundle": {"stale": True},
                "recall": "old-recall",
                "selected_provider": "prov-1",
                "tts_route": "tts-1",
            },
            debounced_inputs_snapshot=(),
            prompt_snapshot="first message",
        )
        # No follow-up -> intact
        same = resolve_perception_prefetch(bundle, prepared=prepared, req=req)
        self.assertIn("private_bundle", same)
        self.assertIn("recall", same)

        # Follow-up appended to debounced_inputs -> drop private_bundle, keep attention/provider/recall
        prepared["debounced_inputs"] = ({"text": "extra"},)
        updated = resolve_perception_prefetch(bundle, prepared=prepared, req=req)
        self.assertNotIn("private_bundle", updated)
        self.assertIn("recall", updated)
        self.assertEqual(updated["attention"], "lease-1")
        self.assertEqual(updated["selected_provider"], "prov-1")

        # Prompt also changed -> drop both private_bundle and recall
        req.prompt = "first message\nextra"
        prompt_updated = resolve_perception_prefetch(bundle, prepared=prepared, req=req)
        self.assertNotIn("private_bundle", prompt_updated)
        self.assertNotIn("recall", prompt_updated)
        self.assertEqual(prompt_updated["tts_route"], "tts-1")

    async def test_stage1_exception_isolation_and_internal_report_skip(self):
        prepared = _group_prepared()
        state = {"prepared": prepared}
        event = _FakeEvent(state=state)
        req = _FakeRequest()
        app = SimpleNamespace(runtime=object())

        async def _boom(*args, **kwargs):
            raise RuntimeError("cadence db locked")

        with patch.object(prefetch_mod, "prefetch_v2_relationship_authority_io", return_value=(True, {"preferred_address": "A"})), \
             patch.object(prefetch_mod, "prefetch_core_reply_tools_io", return_value="OK_TOOLS"), \
             patch.object(prefetch_mod, "prefetch_core_reply_passive_cadence_io", side_effect=_boom), \
             patch.object(prefetch_mod, "prefetch_group_turn_notes_io", return_value={"group_burst_context": "", "group_joke_boundary": ""}), \
             patch.object(prefetch_mod, "prefetch_core_reply_perception_io", return_value={"ok": 1}):
            bundle = await prefetch_core_reply_hotpath_io(
                event, req, prepared, application=app, internal_report=False,
            )

        self.assertEqual(unwrap_prefetch(bundle.tools), "OK_TOOLS")
        self.assertEqual(unwrap_prefetch(bundle.perception), {"ok": 1})
        with self.assertRaisesRegex(RuntimeError, "cadence db locked"):
            unwrap_prefetch(bundle.passive_cadence)

        # internal_report=True must NOT invoke tools/cadence/group prefetches
        tools_called = False
        cadence_called = False
        group_called = False

        async def _mark_tools(*a, **kw):
            nonlocal tools_called
            tools_called = True

        async def _mark_cadence(*a, **kw):
            nonlocal cadence_called
            cadence_called = True

        async def _mark_group(*a, **kw):
            nonlocal group_called
            group_called = True

        with patch.object(prefetch_mod, "prefetch_v2_relationship_authority_io", return_value=None), \
             patch.object(prefetch_mod, "prefetch_core_reply_tools_io", side_effect=_mark_tools), \
             patch.object(prefetch_mod, "prefetch_core_reply_passive_cadence_io", side_effect=_mark_cadence), \
             patch.object(prefetch_mod, "prefetch_group_turn_notes_io", side_effect=_mark_group), \
             patch.object(prefetch_mod, "prefetch_core_reply_perception_io", return_value={"ok": 2}):
            internal_bundle = await prefetch_core_reply_hotpath_io(
                event, req, prepared, application=app, internal_report=True,
            )

        self.assertFalse(tools_called)
        self.assertFalse(cadence_called)
        self.assertFalse(group_called)
        self.assertEqual(unwrap_prefetch(internal_bundle.perception), {"ok": 2})


if __name__ == "__main__":
    unittest.main()
