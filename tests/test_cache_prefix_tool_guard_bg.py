"""Regression tests for KV-cache prefix preservation, delegated reflection convergence,
and background structured-output resilience.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from tests import astrbot_data_root  # noqa: F401  (must precede astrbot imports)

from astrbot.core.agent.tool import FunctionTool, ToolSet
from astrbot.core.provider.entities import ProviderRequest

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_context import (
    _ensure_daily_pin_cache,
    build_core_reply_prompt,
    invalidate_daily_pin_cache,
)
from astrbot_host.core_reply_extra_slimmer import (
    DAILY_PIN_METADATA_NS,
    DailyPinnedHoistCache,
    VOLATILE_PINNED_CONTEXT_KEYS,
    normalize_pinned_timestamps,
)
from astrbot_host.core_reply_tool_guard import (
    MANAGED_TURN_EXTRA,
    close_core_reply_tool_guard,
    install_core_reply_tool_guard,
)
from companion_v2.adapters.astrbot.model_wire import build_wire
from companion_v2.conversation.foreground import (
    BackgroundPromptTrigger,
    ContextContribution,
    ContributionState,
    PromptMaterial,
    PromptRequest,
    SealedForegroundContext,
)
from companion_v2.execution.models import TaskContext, digest, stamp
from companion_v2.foundation.refs import (
    AudienceRef,
    ScopeKind,
    ScopeRef,
    SourceRef,
    SubjectKind,
    SubjectRef,
    VersionRef,
)
from companion_v2.identity_policy.models import (
    AuthenticatedHostPrincipal,
    ResolvedIdentity,
    RoleBinding,
)
from companion_v2.memory.configuration import configuration_fields as memory_configuration_fields
from companion_v2.memory.context import MemoryContext
from companion_v2.memory.scheduling import MemorySchedule
from companion_v2.model_gateway.models import ModelEnvelope
from companion_v2.proactive import persona_judge, prompts as proactive_prompts
from companion_v2.proactive.cache_sharing import ForegroundPrefixCache, apply_cache_sharing
from companion_v2.proactive.contact_models import ContactIntent, ContactJob
from companion_v2.proactive.models import EvidenceSnapshot, Opportunity, Thought, ThoughtKind
from companion_v2.role_work.journal import JournalMaterial, MaterialKind, self_review
from companion_v2.role_work.journal.selection import selection_output
from companion_v2.role_work.journal.self_review_service import self_review_profile
from companion_v2.role_work.journal.writing_output import JournalOutputError
from companion_v2.sources.models import SourceRecord
from companion_v2.storage.runtime import StorageRuntime


NOW = datetime(2026, 12, 6, 6, 30, 12, 123456, tzinfo=timezone.utc)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _private_context(key: str = "priv:win-cache", role_id: str = "role-a") -> TaskContext:
    scope = ScopeRef(
        "inst-cache",
        "aiocqhttp",
        ScopeKind.PRIVATE,
        "user-100",
        "bot-1",
        "acct-1",
        "conv-1",
        key,
    )
    principal = AuthenticatedHostPrincipal("inst-cache", "host-1", "aiocqhttp", "user-100", "bot-1", "acct-1")
    actor = ResolvedIdentity(
        principal,
        SubjectRef("inst-cache", SubjectKind.HUMAN, "user-100"),
        "bind-1",
        1,
        1,
    )
    role_binding = RoleBinding(
        scope,
        SubjectRef("inst-cache", SubjectKind.BOT, role_id),
        1,
    )
    return TaskContext(actor, role_binding, AudienceRef(scope, (actor.subject,)))


def _stub_messages(**overrides):
    base = {
        "acquaintance": NS(card_contribution=lambda *_a, **_kw: None),
        "relationship_profile_context": None,
        "memory_context": None,
        "relationship_context": None,
        "life_context": None,
        "role_growth_context": None,
        "role_self_review_context": None,
        "open_items_context": None,
        "role_state_context": None,
        "expression_style_context": None,
        "proactive_inspirations": None,
        "calendar_context": None,
        "knowledge": None,
        "cross_window_context": None,
    }
    base.update(overrides)
    return NS(**base)


class _DummyTool(FunctionTool):
    def __init__(self, name: str):
        super().__init__(name=name, parameters={"type": "object", "properties": {}}, description="dummy")

    async def call(self, context, **kwargs):
        return "ok"


class _StubEvent:
    def __init__(self, umo: str):
        self.unified_msg_origin = umo
        self._extras: dict[str, object] = {}

    def get_extra(self, key: str, default=None):
        return self._extras.get(key, default)

    def set_extra(self, key: str, value: object) -> None:
        self._extras[key] = value


class ToolGuardKVCachePreservationTests(unittest.IsolatedAsyncioTestCase):
    def tearDown(self):
        logging.getLogger("astrbot_host.core_reply_tool_guard").setLevel(logging.NOTSET)

    async def test_group_tool_cap_preserves_wire_tools_sets_tool_choice_none_and_refuses_dispatch(self):
        event = _StubEvent("onebot:GroupMessage:888001")
        event.set_extra(MANAGED_TURN_EXTRA, {"turn": "t-cap", "reference": "ev-cap"})
        event.set_extra(
            CORE_REPLY_CONTEXT_EXTRA,
            {"prepared": {"channel": "group", "event_ref": "ev-cap", "group_max_tool_steps": 2}},
        )

        orig_tools = ToolSet([_DummyTool("memory_companion_sources"), _DummyTool("astr_kb_search")])
        req = ProviderRequest(prompt="查一下", system_prompt="sys", func_tool=orig_tools)
        req.extra_body = {"custom_flag": True}
        run_context = NS(context=NS(event=event), messages=[], tools=orig_tools)

        orig_calls: list[str] = []

        async def _orig_handle_tools(r, llm_resp):
            call_ids = list(getattr(llm_resp, "tools_call_ids", ()))
            orig_calls.extend(call_ids)
            blocks = [NS(tool_call_id=cid, content=f"result:{cid}") for cid in call_ids]
            yield NS(kind="tool_call_result_blocks", tool_call_result_blocks=blocks)

        class _ProviderWithToolChoice:
            async def text_chat(self, prompt=None, tool_choice="auto", **kwargs):
                return None

        class _MinimalProviderNoToolChoice:
            async def text_chat(self, prompt=None, func_tool=None):
                return None

        class _FakeRunner:
            def __init__(self):
                self.req = req
                self.run_context = run_context
                self._step_budget_max = 12

            def _model_arguments(self, active_provider, func_tool, *, include_model=True):
                return {"func_tool": func_tool, "session_id": "s1"}

            async def _handle_function_tools(self, r, llm_resp):
                async for item in _orig_handle_tools(r, llm_resp):
                    yield item

        runner = _FakeRunner()
        with patch("astrbot_host.core_reply_tool_dispatch.active_core_runner", return_value=runner):
            state = install_core_reply_tool_guard(event, run_context)
            self.assertIsNotNone(state)
            self.assertEqual(runner._step_budget_max, 2)

            # Round 1: under cap -> tools unchanged, no tool_choice override yet.
            resp1 = NS(tools_call_name=["memory_companion_sources"], tools_call_ids=["c1"])
            out1 = [item async for item in runner._handle_function_tools(req, resp1)]
            self.assertEqual(len(out1), 1)
            self.assertIs(runner.req.func_tool, orig_tools)
            self.assertIs(runner.run_context.tools, orig_tools)
            self.assertEqual(runner.req.extra_body, {"custom_flag": True})
            self.assertNotIn("tool_choice", runner._model_arguments(_ProviderWithToolChoice(), orig_tools))

            # Round 2: hits cap=2 -> wire tools stay byte-identical, tool_choice="none" applied.
            resp2 = NS(tools_call_name=["astr_kb_search"], tools_call_ids=["c2"])
            out2 = [item async for item in runner._handle_function_tools(req, resp2)]
            self.assertEqual(len(out2), 1)
            self.assertIs(runner.req.func_tool, orig_tools)
            self.assertIs(runner.run_context.tools, orig_tools)
            self.assertEqual(runner.req.extra_body, {"custom_flag": True, "tool_choice": "none"})
            self.assertIn("Group turn tool-step limit reached (2/2)", out2[0].tool_call_result_blocks[-1].content)

            # Provider supporting tool_choice receives tool_choice="none" with unchanged func_tool.
            payload_supported = runner._model_arguments(_ProviderWithToolChoice(), orig_tools)
            self.assertIs(payload_supported["func_tool"], orig_tools)
            self.assertEqual(payload_supported["tool_choice"], "none")

            # Minimal provider without tool_choice kwarg is NOT broken.
            payload_minimal = runner._model_arguments(_MinimalProviderNoToolChoice(), orig_tools)
            self.assertNotIn("tool_choice", payload_minimal)

            # Round 3: rogue tool calls (even with mismatched names list) refused at dispatch.
            resp3 = NS(tools_call_name=[], tools_call_ids=["c3", "c4"])
            out3 = [item async for item in runner._handle_function_tools(req, resp3)]
            self.assertEqual(len(out3), 1)
            self.assertEqual(orig_calls, ["c1", "c2"])
            self.assertEqual(
                [block.tool_call_id for block in out3[0].tool_call_result_blocks],
                ["c3", "c4"],
            )
            self.assertTrue(
                all("limit reached" in str(block.content) for block in out3[0].tool_call_result_blocks)
            )

            # Close restores extra_body, _model_arguments, and _step_budget_max cleanly.
            close_core_reply_tool_guard(event, run_context)
            self.assertIs(runner.req.func_tool, orig_tools)
            self.assertIs(runner.run_context.tools, orig_tools)
            self.assertEqual(runner.req.extra_body, {"custom_flag": True})
            self.assertNotIn("tool_choice", runner._model_arguments(_ProviderWithToolChoice(), orig_tools))
            self.assertEqual(runner._step_budget_max, 12)


class GrowthTimestampAndDailyPinPersistenceTests(unittest.TestCase):
    def test_invalidation_before_delayed_write_survives_restart(self):
        with TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="pin-race")
            try:
                cache = DailyPinnedHoistCache(runtime=runtime)
                original = cache._persist_to_runtime
                key = dict(role_key="role", scope_kind="private", local_day="2026-12-21", section="growth")

                def delayed_write(*args, **kwargs):
                    cache.invalidate(role_key="role")
                    original(*args, **kwargs)

                with patch.object(cache, "_persist_to_runtime", delayed_write):
                    cache.get_or_pin(**key, loader=lambda: "old")
                restored = DailyPinnedHoistCache(runtime=runtime)
                self.assertEqual(restored.get_or_pin(**key, loader=lambda: "new"), "new")
            finally:
                runtime.close()

    def _make_app(self, runtime, growth_owner, review_owner=None):
        return NS(
            runtime=runtime,
            background_history=None,
            messages=_stub_messages(
                role_growth_context=growth_owner,
                role_self_review_context=review_owner,
            ),
            perception_settings=NS(capture=lambda *_a: {"settings": {
                "guidance": "",
                "calendar_enabled": False,
                "current_time_enabled": False,
                "calendar_timezone": "Asia/Shanghai",
                "platform_enabled": False,
                "model_route_enabled": False,
                "configured_modalities_enabled": False,
            }}),
            router=NS(profiles={}),
        )

    def test_self_review_rechecks_pinned_members_after_expiry_withdrawal_and_restart(self):
        ctx = _private_context()
        expires = {"上午提醒": NOW + timedelta(minutes=5), "下午提醒": NOW + timedelta(hours=1)}

        class Review:
            def capture(self, ctx, at, **options):
                return [note for note, deadline in expires.items() if deadline > at]

            def contributions(self, notes, ctx, at):
                return tuple(
                    ContextContribution(
                        "self-review:" + digest(note), "role.self_review", "self_review_guidance",
                        ContributionState.READY, json.dumps({"observation": note, "expires_at": stamp(expires[note])}),
                    )
                    for note in notes
                )

        def prompt(app, minutes):
            result = build_core_reply_prompt(
                app, ctx, NS(text="你好", event_id=f"e{minutes}"), at=NOW + timedelta(minutes=minutes),
            )
            return result.stable_instruction

        with TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="review-pins")
            try:
                # Older installations persisted only rendered text, with no member IDs.
                DailyPinnedHoistCache(runtime=runtime).get_or_pin(
                    role_key=ctx.key, scope_kind="private", local_day="2026-12-06",
                    section="self_review", loader=lambda: "旧版过期提醒",
                )
                app = self._make_app(runtime, None, Review())
                initial = prompt(app, 0)
                self.assertNotIn("旧版过期提醒", initial)
                self.assertIn("上午提醒", initial)
                self.assertIn("下午提醒", initial)

                expires["新增提醒"] = NOW + timedelta(hours=2)
                self.assertEqual(prompt(app, 1), initial)
                app = self._make_app(runtime, None, Review())
                self.assertEqual(prompt(app, 4), initial)
                updated = prompt(app, 5)
                self.assertNotIn("上午提醒", updated)
                self.assertIn("下午提醒", updated)
                self.assertIn("新增提醒", updated)

                del expires["新增提醒"]
                self.assertNotIn("新增提醒", prompt(app, 10))
                expires["替换提醒"] = NOW + timedelta(hours=3)
                app = self._make_app(runtime, None, Review())
                replaced = prompt(app, 60)
                self.assertNotIn("下午提醒", replaced)
                self.assertIn("替换提醒", replaced)
                self.assertNotIn("替换提醒", prompt(app, 180))
            finally:
                runtime.close()

    def test_growth_strips_volatile_timestamps_and_persists_daily_pin_across_restart(self):
        self.assertTrue({"context_at", "captured_at", "updated_at", "occurred_at", "recorded_at"} <= VOLATILE_PINNED_CONTEXT_KEYS)
        normalized = normalize_pinned_timestamps({
            "updated_at": "2026-12-06T08:15:33.123456+08:00",
            "occurred_at": "2026-12-06T08:15:33Z",
            "recorded_at": "2026-12-06T08:15:33+08:00",
            "note": "上次练习 2026-12-06T09:12:45.654321+08:00 完成视奏",
            "date": "2026-12-06",
        })
        self.assertNotIn("updated_at", normalized)
        self.assertNotIn("occurred_at", normalized)
        self.assertNotIn("recorded_at", normalized)
        self.assertEqual(normalized["note"], "上次练习 2026-12-06 完成视奏")
        self.assertEqual(normalized["date"], "2026-12-06")

        title_box = ["练钢琴视奏（最初版）"]
        ts_box = ["2026-12-06T06:30:12.123456+00:00"]

        class _GrowthOwner:
            def capture(self, ctx, at, **_kw):
                return {"captured_at": stamp(at), "title": title_box[0], "updated_at": ts_box[0]}

            def contributions(self, snap, ctx, at):
                info = json.dumps({"context_at": snap["captured_at"], "selection_partial": False}, ensure_ascii=False)
                item = json.dumps(
                    {
                        "basis": "confirmed_subjective_role_growth",
                        "title": snap["title"],
                        "state": "active",
                        "updated_at": snap["updated_at"],
                        "occurred_at": snap["updated_at"],
                        "summary": f"记录于 {snap['updated_at']} 的阶段进展",
                        "progress_history": [
                            {"revision": 1, "recorded_at": snap["updated_at"], "summary": "第一次练习"}
                        ],
                    },
                    ensure_ascii=False,
                )
                return (
                    ContextContribution("role-growth-context", "role.growth", "role_growth_context",
                                        ContributionState.READY, info),
                    ContextContribution("growth:g1", "role.growth", "role_growth_skill",
                                        ContributionState.READY, item),
                )

        with TemporaryDirectory(prefix="daily-pin-persist-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="pin-persist")
            try:
                ctx = _private_context()
                app1 = self._make_app(runtime, _GrowthOwner())
                p1 = build_core_reply_prompt(app1, ctx, NS(text="你好", event_id="e1"), at=NOW)

                # Volatile timestamp keys stripped & inline ISO timestamp truncated to date only.
                self.assertIn("练钢琴视奏（最初版）", p1.stable_instruction)
                self.assertNotIn("updated_at", p1.stable_instruction)
                self.assertNotIn("occurred_at", p1.stable_instruction)
                self.assertNotIn("recorded_at", p1.stable_instruction)
                self.assertNotIn("06:30:12", p1.stable_instruction)
                self.assertIn("记录于 2026-12-06 的阶段进展", p1.stable_instruction)

                # Simulate mid-day DB change + full process restart (fresh app instance, empty memory cache).
                title_box[0] = "练钢琴视奏（午后改版）"
                ts_box[0] = "2026-12-06T11:22:33.999999+00:00"
                app2 = self._make_app(runtime, _GrowthOwner())
                p2 = build_core_reply_prompt(app2, ctx, NS(text="午安", event_id="e2"), at=NOW + timedelta(hours=3))
                self.assertEqual(p2.stable_instruction, p1.stable_instruction)
                self.assertEqual(_sha256(p2.stable_instruction), _sha256(p1.stable_instruction))

                # Explicit invalidation on a cold app3 (before any turn) clears SQLite persisted snapshot.
                app3 = self._make_app(runtime, _GrowthOwner())
                removed = invalidate_daily_pin_cache(app3, context_key=ctx.key, section="growth")
                self.assertEqual(removed, 1)
                p3 = build_core_reply_prompt(app3, ctx, NS(text="刷新后", event_id="e3"), at=NOW + timedelta(hours=4))
                self.assertIn("练钢琴视奏（午后改版）", p3.stable_instruction)
                self.assertNotIn("11:22:33", p3.stable_instruction)
            finally:
                runtime.close()

    def test_daily_pin_persistence_prunes_stale_days_bounds_rows_and_preserves_meta_types(self):
        with TemporaryDirectory(prefix="daily-pin-ttl-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="pin-ttl")
            try:
                cache1 = DailyPinnedHoistCache(max_entries=16, runtime=runtime)
                edges = frozenset({("u1", "u2"), ("u2", "u3")})
                text, meta = cache1.get_or_pin_with_meta(
                    role_key="group:g1",
                    scope_kind="group",
                    local_day="2026-12-01",
                    section="group_network_static",
                    loader=lambda: ("静态群关系", edges),
                )
                self.assertEqual(text, "静态群关系")
                self.assertEqual(meta, edges)

                # Restart cache restores exact frozenset[tuple[str, str]] metadata from SQLite.
                cache2 = DailyPinnedHoistCache(max_entries=16, runtime=runtime)
                restored_text, restored_meta = cache2.get_or_pin_with_meta(
                    role_key="group:g1",
                    scope_kind="group",
                    local_day="2026-12-01",
                    section="group_network_static",
                    loader=lambda: ("新值不应生效", frozenset()),
                )
                self.assertEqual(restored_text, "静态群关系")
                self.assertEqual(restored_meta, edges)
                self.assertIsInstance(restored_meta, frozenset)

                # Writing on a newer day prunes stale 2026-12-01 rows automatically.
                cache2.get_or_pin(
                    role_key="group:g1",
                    scope_kind="group",
                    local_day="2026-12-06",
                    section="growth",
                    loader=lambda: "今日快照",
                )
                rows = runtime.read_all(
                    "SELECT key FROM runtime_metadata WHERE key LIKE ?",
                    (DAILY_PIN_METADATA_NS + "%",),
                )
                self.assertEqual(len(rows), 1)
                self.assertIn("2026-12-06", rows[0]["key"])

                # Exceeding max_entries caps persisted rows cleanly.
                for idx in range(25):
                    cache2.get_or_pin(
                        role_key=f"priv:u-{idx}",
                        scope_kind="private",
                        local_day="2026-12-06",
                        section="growth",
                        loader=lambda i=idx: f"snap-{i}",
                    )
                bounded_rows = runtime.read_all(
                    "SELECT key FROM runtime_metadata WHERE key LIKE ?",
                    (DAILY_PIN_METADATA_NS + "%",),
                )
                self.assertLessEqual(len(bounded_rows), 16)
            finally:
                runtime.close()


class DelegatedMemoryReflectionConvergenceTests(unittest.IsolatedAsyncioTestCase):
    def test_pause_background_reflection_when_delegated_defaults_true(self):
        fields = {field.field_id: field for field in memory_configuration_fields()}
        self.assertIs(fields["memory.pause_background_reflection_when_delegated"].default, True)

        ctx = _private_context()
        settings = NS(read=lambda _c: ({"memory.ownership_mode": "auto"}, "tok-1"))
        base_mem = NS(delegated=lambda: True, settings=settings)
        mem_ctx = MemoryContext(base_mem)
        self.assertTrue(mem_ctx.delegated(ctx))
        self.assertTrue(mem_ctx.pause_background_reflection(ctx))

        # Explicit opt-out restores background reflection even when delegated.
        settings_opt_out = NS(read=lambda _c: ({
            "memory.ownership_mode": "auto",
            "memory.pause_background_reflection_when_delegated": False,
        }, "tok-2"))
        self.assertFalse(MemoryContext(NS(delegated=lambda: True, settings=settings_opt_out)).pause_background_reflection(ctx))

        # Switching ownership_mode to self disables delegation pause.
        settings_self = NS(read=lambda _c: ({"memory.ownership_mode": "self"}, "tok-3"))
        self.assertFalse(MemoryContext(NS(delegated=lambda: True, settings=settings_self)).pause_background_reflection(ctx))

    async def test_memory_schedule_skips_automatically_when_delegated_by_default(self):
        ctx = _private_context()
        values = {
            "memory.enabled": True,
            "memory.reflection_enabled": True,
            "memory.reflection_response_format": "text",
            "memory.reflection_timezone": "Asia/Shanghai",
            "memory.reflection_time": "23:50",
            "memory.ownership_mode": "auto",
        }
        fake_mem = NS(
            delegated=lambda: True,
            settings=NS(read=lambda _c: (dict(values), "tok-default")),
            writer=NS(access=NS(check=lambda *_a, **_kw: None)),
        )
        fake_mem.context = MemoryContext(fake_mem)
        schedule = object.__new__(MemorySchedule)
        schedule.reflection = NS(memory=fake_mem)
        schedule.runtime = None

        self.assertTrue(schedule._paused_for_delegation(ctx))
        self.assertTrue(schedule._paused_for_delegation(ctx, values))
        schedule.reflection.prepare = AsyncMock(side_effect=AssertionError("automatic reflection must not run when delegated"))
        with patch("companion_v2.memory.scheduling.TaskContext.restore", return_value=ctx):
            res = await schedule._run({"context_json": "{}", "settings_json": "{}"}, NOW)
        self.assertEqual(res, {"state": "skipped", "code": "memory_reflection_paused_when_delegated"})

        # Explicit manual operator trigger bypasses background schedule pause cleanly.
        from companion_v2.foundation.outcome import Outcome
        from companion_v2.memory.reflection import MemoryReflection
        with TemporaryDirectory(prefix="manual-reflect-delegated-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="manual-reflect")
            try:
                fake_mem.writer.pending = lambda *_a, **_kw: Outcome.success([])
                reflection = MemoryReflection(runtime)
                reflection.memory = fake_mem
                reflection.tasks = NS(now=lambda: NOW, check_generation=lambda: None)
                # Direct manual prepare does NOT inspect _paused_for_delegation; it validates
                # access/bounds and creates a durable batch cleanly even while delegated.
                with patch.object(reflection.selection, "advance", side_effect=lambda _ctx, row: row):
                    prepared = reflection.prepare(
                        ctx,
                        request_id="manual-op-1",
                        start=NOW - timedelta(hours=1),
                        end=NOW,
                        role_instruction="保持原人格",
                    )
                self.assertTrue(prepared.is_success, getattr(prepared, "failure", None))
                self.assertIn("batch_id", prepared.unwrap())
            finally:
                runtime.close()


class SelfReviewSelectionAndProactiveResilienceTests(unittest.TestCase):
    def test_self_review_profile_budget_and_tolerant_parser(self):
        profile = self_review_profile("primary")
        self.assertEqual(profile.max_output_tokens, 2048)

        # Markdown fenced JSON + trailing commentary
        fenced = (
            "以下是本窗口的简短复盘：\n"
            "```json\n"
            '{"summary": "回复自然贴切。", "guidance": [{"kind": "keep", '
            '"observation": "回应及时", "next_action": "继续保持简洁节奏", '
            '"evidence_handles": "reply:a"}]}\n'
            "```\n"
            "供参考。"
        )
        parsed = self_review.parse_output(fenced, allowed_evidence={"reply:a"}, now=NOW)
        self.assertEqual(parsed.summary, "回复自然贴切。")
        self.assertEqual(len(parsed.guidance), 1)
        self.assertEqual(parsed.guidance[0].kind, "keep")
        self.assertEqual(parsed.guidance[0].confidence, 0.5)
        self.assertEqual(parsed.guidance[0].evidence_handles, ("reply:a",))

        # Omitted / null guidance with valid summary defaults cleanly to empty tuple
        only_summary = self_review.parse_output('{"summary": "本轮没有需要调整的地方"}', allowed_evidence=set(), now=NOW)
        self.assertEqual(only_summary.summary, "本轮没有需要调整的地方")
        self.assertEqual(only_summary.guidance, ())

        null_guidance = self_review.parse_output('{"summary": "正常", "guidance": null}', allowed_evidence=set(), now=NOW)
        self.assertEqual(null_guidance.guidance, ())

        # Unrecoverable shapes & invalid JSON still reject cleanly
        with self.assertRaises(ValueError) as bad_shape:
            self_review.parse_output('{"review": "neither summary nor guidance"}', allowed_evidence=set(), now=NOW)
        self.assertEqual(str(bad_shape.exception), "invalid_shape")

        with self.assertRaises(ValueError) as bad_json:
            self_review.parse_output("{not valid json", allowed_evidence=set(), now=NOW)
        self.assertEqual(str(bad_json.exception), "invalid_json")

    def test_selection_output_filters_invented_duplicates_and_excess_gracefully(self):
        scope = _private_context().scope
        ref = SourceRef("src-1", "test", scope, VersionRef("src-1", 1), NOW)
        materials = tuple(
            JournalMaterial(f"m{i}", MaterialKind.ACTION, f"素材 {i}", f"orig-{i}", "2026-12-06", ref)
            for i in range(1, 6)
        )

        noisy_reply = (
            "选好的素材如下：\n"
            "```json\n"
            '{"material_ids": ["invented-1", "m2", "m2", " m4 ", 123, "m1", "m5"], "note": "挑了三条"}\n'
            "```"
        )
        with self.assertLogs("companion_v2.role_work.journal.selection", level="WARNING") as logs:
            selected = selection_output(noisy_reply, materials, limit=2)
        self.assertEqual(selected, ("m2", "m4"))
        self.assertTrue(any("unknown=2 duplicate=1 excess=2 kept=2" in line for line in logs.output))

        # Explicit empty selection stays allowed
        self.assertEqual(selection_output('{"material_ids": []}', materials, limit=4), ())

        # All-invented non-empty list raises named JournalOutputError (subclasses ValueError)
        with self.assertRaises(JournalOutputError) as all_bad:
            selection_output('{"material_ids": ["fake-a", "fake-b"]}', materials, limit=4)
        self.assertEqual(all_bad.exception.code, "journal_selection_invalid")

        # Non-list material_ids raises named JournalOutputError
        with self.assertRaises(JournalOutputError) as bad_type:
            selection_output('{"material_ids": "m1"}', materials, limit=4)
        self.assertEqual(bad_type.exception.code, "journal_selection_invalid")

    def test_proactive_compose_and_judge_keep_byte_identical_shared_system_prefix(self):
        ctx = _private_context()
        persona = "你是林小满，温柔爱操心的小院住客。\n\n【回复表达】\n短句自然口语。"
        dirty_fg = (
            persona
            + "\n\n【陪伴感知与自然表达】\n不要输出 JSON。\n"
            + "【角色成长】\nupdated_at: 2026-12-06T09:00:00.123456+08:00\n"
        )
        prefix_cache = ForegroundPrefixCache()
        snap = prefix_cache.record(ctx, dirty_fg, role_instruction=persona, at=NOW)
        self.assertIsNotNone(snap)

        opp = Opportunity("opp-prefix", ctx.scope, NOW, NOW + timedelta(minutes=10))
        rec_ref = SourceRef("src-p", "proactive.weather", ctx.scope, VersionRef("src-p", 1), NOW)
        rec_payload = json.dumps({"city": "杭州", "condition": "小雨"}, ensure_ascii=False)
        rec = SourceRecord(rec_ref, ctx.audience, digest(rec_payload), rec_payload)
        intent = ContactIntent(
            "chat",
            Thought("t-1", opp, ThoughtKind.CONVERSATION, "下雨关心", EvidenceSnapshot(ctx.scope, NOW, (rec_ref,)), 1.0),
        )
        job = ContactJob(ctx, intent, persona, "req-p", "pref-t", ("s1",), 1, False)
        from companion_v2.proactive.configuration import GROUP as PROACTIVE_GROUP, configuration_fields as proactive_config_fields
        prefix = PROACTIVE_GROUP + "."
        default_values = {
            (field.field_id[len(prefix):] if field.field_id.startswith(prefix) else field.field_id): field.default
            for field in proactive_config_fields()
        }
        default_values["quiet_timezone"] = "Asia/Shanghai"
        prefs = NS(
            observed_at=NOW,
            values=default_values,
            dedup_applies=lambda *_a, **_kw: False,
        )
        history_turns = (("user", "刚才下雨了"), ("assistant", "记得带伞呀"))

        compose_req = apply_cache_sharing(
            proactive_prompts.request_for(job, (rec,), prefs),
            shared_system_prefix=snap.system_prompt,
            multi_turn_history=history_turns,
        )
        judge_req = persona_judge.judge_request(
            {
                "context": ctx,
                "purpose": "chat",
                "body": "杭州下小雨啦，出门记得带伞。",
                "at": stamp(NOW),
                "note": "",
                "confidence": 0.9,
                "role_instruction": persona,
                "observed_at": NOW,
                "local": proactive_prompts.local_time_fields(NOW, "Asia/Shanghai"),
                "records": (rec,),
                "cause_id": "judge-1",
            },
            shared_system_prefix=snap.system_prompt,
            multi_turn_history=history_turns,
        )
        self.assertEqual(compose_req.shared_system_prefix, judge_req.shared_system_prefix)
        wire_compose = build_wire(ModelEnvelope(compose_req, "", 512, "tok-c"))
        wire_judge = build_wire(ModelEnvelope(judge_req, "", 512, "tok-j"))
        self.assertEqual(wire_compose.messages[0], wire_judge.messages[0])
        self.assertEqual(
            _sha256(wire_compose.messages[0]["content"]),
            _sha256(wire_judge.messages[0]["content"]),
        )


if __name__ == "__main__":
    unittest.main()
