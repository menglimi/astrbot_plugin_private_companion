"""Comprehensive regression tests for proactive storm cooldowns, background resilience, telemetry hashing, and cold archiving."""

from __future__ import annotations

import asyncio
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import tempfile
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from astrbot_host.core_reply_cadence import _classify_posture_via_routed_llm, _invoke_local_provider
from astrbot_host.core_reply_telemetry import _request_signature, incremental_history_signature
from astrbot_host.native_extensions.live.runtime import BoundedLRUSet
from astrbot_host.native_extensions.live.state import LiveStateStore
from companion_v2.conversation.native_observations import (
    INPUT_OWNER,
    conversation_owner,
)
from companion_v2.conversation.native_turns import input_event
from companion_v2.conversation.private_reply_context import (
    _is_substantial_repeat,
    _simhash64,
    _suppress_repeated_assistant_turns,
    capture_private_reply_context,
)
from companion_v2.execution.models import TaskContext, TaskError, digest, encode, stamp
from companion_v2.foundation.outcome import Outcome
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
from companion_v2.memory.models import owner_key
from companion_v2.model_gateway.aux_dispatch import (
    adapt_aux_llm_timeout,
    build_live_aux_fence,
    is_thinking_model_provider,
    prefer_fast_non_thinking_providers,
)
from companion_v2.model_gateway.models import CapturedModelOutput, ModelDraft, ModelFailure, ProviderResponse
from companion_v2.model_gateway.service import CeilingRetryPolicy
from companion_v2.proactive.configuration import GROUP as PROACTIVE_GROUP, configuration_fields as proactive_config_fields
from companion_v2.proactive.scheduling import ContactSchedule
from companion_v2.proactive.service import (
    EVENT_SKIP_BACKOFF_MINUTES,
    PROACTIVE_WINDOW_HOURLY_CAP,
    ProactiveContacts,
    _COOLDOWN_EVENT_TRIGGERS,
)
from companion_v2.role_work.background_gate import _run_routed_llm_state_delta_gate
from companion_v2.storage.history_archive import (
    HISTORY_ARCHIVE_FILENAME,
    HistoryArchiveStore,
    archive_cold_history,
)
from companion_v2.storage.native_conversation_schema import TABLE_STATEMENTS as NATIVE_TABLE_STMTS
from companion_v2.sources.models import SourceRecord
from companion_v2.sources.repositories import SourceRepository
from companion_v2.storage.runtime import StorageRuntime


class _FakeRuntimeRows:
    """In-memory fake SQLite runtime for unit-testing proactive skip cooldowns & hourly cap."""

    def __init__(self, rows: list[dict]):
        self.rows = rows

    def read_all(self, query: str, params=()):
        origin_key = params[0]
        cutoff = params[1]
        limit = params[-1]
        matched = []
        for row in self.rows:
            if row["origin_key"] != origin_key or row["created_at"] < cutoff:
                continue
            doc = json.loads(row["record_json"])
            if doc.get("administrator_test"):
                continue
            if doc.get("skip_reason") == "pre_compose_skip_cooldown":
                continue
            if "$.automatic_origin." in query:
                # Extract event key from query
                marker = "$.automatic_origin."
                part = query.split(marker, 1)[1]
                event_key = part.split("'", 1)[0]
                if not isinstance(doc.get("automatic_origin"), dict) or doc["automatic_origin"].get(event_key) is None:
                    continue
            elif "$.automatic_origin') IS NOT NULL" in query:
                if doc.get("automatic_origin") is None:
                    continue
            matched.append(row)
        matched.sort(key=lambda r: r["created_at"], reverse=True)
        return matched[:limit]


class ProactiveCooldownAndHourlyCapTests(unittest.TestCase):
    def test_all_13_plus_event_triggers_covered_and_exponential_backoff_applies(self):
        required_13 = {
            "reality_location_event", "news_event", "screen_event", "weather_event",
            "weather_change_event", "balance_event", "calendar_event", "meal_event",
            "greeting_event", "followup_event", "open_loop_event", "activity_event",
            "growth_event",
        }
        self.assertTrue(required_13 <= _COOLDOWN_EVENT_TRIGGERS)
        self.assertEqual(EVENT_SKIP_BACKOFF_MINUTES, (20, 60, 180))
        fields = {f.field_id: f for f in proactive_config_fields()}
        self.assertIs(fields[PROACTIVE_GROUP + ".cache_sharing_proactive"].default, True)

        now = datetime(2026, 12, 7, 11, 0, 0, tzinfo=timezone.utc)
        ctx = NS(key="win-evt-1")

        def _make_skip(minutes_ago: int, event_key: str):
            ts = stamp(now - timedelta(minutes=minutes_ago))
            return {
                "origin_key": ctx.key,
                "created_at": ts,
                "record_json": json.dumps({
                    "purpose": "chat",
                    "decision": "skip",
                    "skip_reason": "model_decision",
                    "automatic_origin": {event_key: {"id": "e1"}},
                }),
            }

        # Streak=2 on weather_change_event -> 20m backoff
        svc = ProactiveContacts.__new__(ProactiveContacts)
        svc.runtime = _FakeRuntimeRows([_make_skip(5, "weather_change_event"), _make_skip(12, "weather_change_event")])
        svc.tasks = NS(now=lambda: now)
        svc._has_user_input_after = lambda _c, _ts: False
        cd2 = svc.skip_cooldown_state(ctx, purpose="chat", automatic_origin={"weather_change_event": {"id": "e1"}}, at=now)
        self.assertIsNotNone(cd2)
        self.assertEqual(cd2["gate"], "weather_change_event_skip_cooldown")
        self.assertEqual(cd2["backoff_minutes"], 20)

        # Streak=3 -> 60m backoff
        svc.runtime = _FakeRuntimeRows([
            _make_skip(10, "screen_event"),
            _make_skip(35, "screen_event"),
            _make_skip(60, "screen_event"),
        ])
        cd3 = svc.skip_cooldown_state(ctx, purpose="chat", automatic_origin={"screen_event": {"id": "e1"}}, at=now)
        self.assertIsNotNone(cd3)
        self.assertEqual(cd3["backoff_minutes"], 60)

        # Streak=4 -> 180m backoff
        svc.runtime = _FakeRuntimeRows([
            _make_skip(15, "calendar_event"),
            _make_skip(45, "calendar_event"),
            _make_skip(90, "calendar_event"),
            _make_skip(140, "calendar_event"),
        ])
        cd4 = svc.skip_cooldown_state(ctx, purpose="chat", automatic_origin={"calendar_event": {"id": "e1"}}, at=now)
        self.assertIsNotNone(cd4)
        self.assertEqual(cd4["backoff_minutes"], 180)

        # Fresh user input clears cooldown immediately!
        svc._has_user_input_after = lambda _c, _ts: True
        cd_cleared = svc.skip_cooldown_state(ctx, purpose="chat", automatic_origin={"calendar_event": {"id": "e1"}}, at=now)
        self.assertIsNone(cd_cleared)

    def test_per_window_hourly_hard_cap_blocks_runaway_burst_but_exempts_reminders(self):
        now = datetime(2026, 12, 7, 11, 0, 0, tzinfo=timezone.utc)
        ctx = NS(key="win-hourly")
        rows = []
        for idx in range(PROACTIVE_WINDOW_HOURLY_CAP):
            rows.append({
                "origin_key": ctx.key,
                "created_at": stamp(now - timedelta(minutes=idx * 5 + 1)),
                "record_json": json.dumps({
                    "purpose": "chat",
                    "decision": "send",
                    "automatic_origin": {"greeting_event": {"n": idx}},
                }),
            })
        svc = ProactiveContacts.__new__(ProactiveContacts)
        svc.runtime = _FakeRuntimeRows(rows)
        svc.tasks = NS(now=lambda: now)
        svc._has_user_input_after = lambda _c, _ts: False

        cd = svc.skip_cooldown_state(ctx, purpose="chat", automatic_origin={"meal_event": {"id": "m1"}}, at=now)
        self.assertIsNotNone(cd)
        self.assertEqual(cd["gate"], "proactive_hourly_window_cap")

        # Explicit scheduled reminder_voice_event is exempt from hourly cap.
        cd_rem = svc.skip_cooldown_state(ctx, purpose="reminder", automatic_origin={"reminder_voice_event": {"id": "r1"}}, at=now)
        self.assertIsNone(cd_rem)


class BackgroundDispatchAndJudgeRaceTests(unittest.IsolatedAsyncioTestCase):
    async def test_before_dispatch_fence_present_on_all_three_aux_sites(self):
        """Verify proactive cadence, background_gate, and passive cadence all supply non-None before_dispatch."""
        now = datetime(2026, 12, 7, 11, 0, 0, tzinfo=timezone.utc)
        seen_fences = []

        class _StrictFenceProvider:
            model = "gemini-3-flash"
            binding = NS(provider="fast-flash")
            maximum_output_tokens = 256
            capabilities = ("text",)

            async def generate(self, envelope):
                # Mirrors AstrBotTextProvider guard at companion_v2/adapters/astrbot/provider.py:1167
                if envelope.before_dispatch is None:
                    raise ValueError("native model dispatch requires the live owner's fence")
                envelope.before_dispatch()
                seen_fences.append(envelope.before_dispatch)
                return ProviderResponse("generated", ModelDraft('{"state_delta_present": false, "posture": "chat"}', ()))

        provider = _StrictFenceProvider()
        scope = ScopeRef("inst-f", "qq", ScopeKind.PRIVATE, "u1", "bot-1", "acc-1", "win-1", "conv-1")
        principal = AuthenticatedHostPrincipal("inst-f", "host-1", "qq", "u1", "bot-1", "acc-1")
        role_binding = RoleBinding(
            scope=scope,
            role=SubjectRef("inst-f", SubjectKind.BOT, "role-1"),
            revision=1,
        )
        ctx = NS(
            key="win-fence",
            actor=NS(principal=principal),
            scope=scope,
            role_binding=role_binding,
        )
        router = NS(
            profiles={"proactive.judge": object(), "role.state.maintain": object()},
            selected_route=lambda _c, _k, _r, at=None: ("fast-flash", "gemini-3-flash", [provider]),
        )

        # 1. proactive/service.py _call_routed_cadence_llm
        svc = ProactiveContacts.__new__(ProactiveContacts)
        svc.gateway = NS(router=router)
        svc.runtime = NS(_closed=False)
        svc.tasks = NS(generation=1, now=lambda: now)
        job = NS(context=ctx, role_instruction="温柔角色", request_hash="rh1")
        out = await svc._call_routed_cadence_llm(
            job, stage="posture", instruction="json", payload={"a": 1}, at=now,
        )
        self.assertIn("posture", out)

        # 2. role_work/background_gate.py _run_routed_llm_state_delta_gate
        gateway = NS(router=router, runtime=NS(_closed=False), tasks=NS(generation=1))
        decision = await _run_routed_llm_state_delta_gate(
            gateway, ctx, task_kind="role.state.maintain",
            request_id="req-1", at=now,
            dialogue_slice=[{"speaker": "user", "text": "嗯嗯"}],
            previous={"values": {"mood": "平静"}},
        )
        self.assertFalse(decision.should_run)

        # 3. astrbot_host/core_reply_cadence.py _invoke_local_provider
        out3 = await _invoke_local_provider(
            provider, ctx, user_prompt="测试", model="gemini-3-flash", at=now,
            application=NS(runtime=NS(_closed=False), tasks=NS(generation=1)),
        )
        self.assertIn("posture", out3)
        self.assertEqual(len(seen_fences), 3)

        # Verify rotated generation fails closed in live fence!
        tasks_obj = NS(generation=1)
        fence = build_live_aux_fence(runtime=NS(_closed=False), tasks=tasks_obj)
        fence()  # OK on gen 1
        tasks_obj.generation = 2
        with self.assertRaises(TaskError) as err:
            fence()
        self.assertEqual(err.exception.code, "aux_dispatch_fenced")

    def test_prepare_judges_does_not_withhold_active_running_or_admitted_task(self):
        now = datetime(2026, 12, 7, 11, 0, 0, tzinfo=timezone.utc)
        future_deadline = stamp(now + timedelta(minutes=5))
        past_deadline = stamp(now - timedelta(minutes=1))

        rows = [
            # Active running judge in current generation (NOT in active_judge_ids snapshot!) -> MUST NOT withhold!
            {
                "contact_id": "c-running", "origin_key": "k1",
                "contact_record": json.dumps({"decision": "judge_pending"}),
                "judge_task_id": "j-running", "judge_state": "running",
                "judge_record": json.dumps({"spec": {"deadline_at": future_deadline}}),
                "judge_generation": 3, "judge_deadline_at": future_deadline,
            },
            # Admitted judge in current generation -> MUST NOT withhold!
            {
                "contact_id": "c-admitted", "origin_key": "k1",
                "contact_record": json.dumps({"decision": "judge_pending"}),
                "judge_task_id": "j-admitted", "judge_state": "admitted",
                "judge_record": json.dumps({"spec": {"deadline_at": future_deadline}}),
                "judge_generation": 3, "judge_deadline_at": future_deadline,
            },
            # Expired running judge -> withhold as judge_expired!
            {
                "contact_id": "c-expired", "origin_key": "k1",
                "contact_record": json.dumps({"decision": "judge_pending"}),
                "judge_task_id": "j-expired", "judge_state": "running",
                "judge_record": json.dumps({"spec": {"deadline_at": past_deadline}}),
                "judge_generation": 3, "judge_deadline_at": past_deadline,
            },
            # Dead old-generation orphan -> withhold as judge_unknown!
            {
                "contact_id": "c-orphan", "origin_key": "k1",
                "contact_record": json.dumps({"decision": "judge_pending"}),
                "judge_task_id": "j-orphan", "judge_state": "running",
                "judge_record": json.dumps({"spec": {"deadline_at": future_deadline}}),
                "judge_generation": 1, "judge_deadline_at": future_deadline,
            },
        ]
        withheld = []
        scheduler = ContactSchedule.__new__(ContactSchedule)
        scheduler.tasks = NS(generation=3)
        scheduler.contacts = NS(
            judge_runner=object(),
            gateway=NS(router=NS(profiles={"proactive.judge": object()})),
            outstanding_judgements=lambda limit=4: rows,
        )
        scheduler._withhold = lambda row, failure, reason: withheld.append((row["contact_id"], failure))

        to_spawn = scheduler._prepare_judges(now, available=4, active_judge_count=0, active_judge_ids=frozenset())
        self.assertEqual(to_spawn, ())
        self.assertEqual(withheld, [("c-expired", "judge_expired"), ("c-orphan", "judge_unknown")])

    def test_thinking_model_detection_fast_preference_and_timeout_adaptation(self):
        thinking = NS(model="sta1n/[AN]gemini-4-hydrogen-high", provider_config={"reasoning_effort": "high"})
        fast = NS(model="gemini-2.5-flash", provider_config={"reasoning_effort": "none"})
        self.assertTrue(is_thinking_model_provider(thinking))
        self.assertFalse(is_thinking_model_provider(fast))

        ordered = prefer_fast_non_thinking_providers([thinking, fast], primary_model="sta1n/[AN]gemini-4-hydrogen-high")
        self.assertIs(ordered[0][0], fast)
        self.assertIs(ordered[1][0], thinking)

        self.assertGreaterEqual(adapt_aux_llm_timeout(5.0, thinking, thinking_floor=25.0), 25.0)
        self.assertEqual(adapt_aux_llm_timeout(5.0, fast, thinking_floor=25.0), 5.0)

    def test_ceiling_retry_policy_strictly_requires_length_and_caps_dispatches(self):
        from companion_v2.model_gateway.service import LocalModelGateway

        gw = LocalModelGateway.__new__(LocalModelGateway)
        gw.ceiling_retry = CeilingRetryPolicy(enabled=True, max_dispatches_per_task=2)
        gw.tasks = NS(now=lambda: datetime(2026, 12, 7, 11, 0, tzinfo=timezone.utc))
        gw.runtime = NS(read_one=lambda _q, _p: {"n": 1})
        run = NS(
            task=NS(task_id="t-1"),
            validate=lambda: NS(spec=NS(deadline_at=datetime(2026, 12, 7, 11, 5, tzinfo=timezone.utc))),
        )
        plan = NS(audit={"timeout_seconds": 120})
        from dataclasses import dataclass

        @dataclass(frozen=True)
        class _FakeEnv:
            max_output_tokens: int

        env = _FakeEnv(max_output_tokens=1000)
        provider = NS(maximum_output_tokens=8000)

        # Non-length finish_reason MUST NOT trigger ceiling retry!
        stop_out = CapturedModelOutput(text="{}", finish_reason="stop")
        self.assertIsNone(gw._ceiling_retry_plan(
            run, plan, env, 0, provider, 0, stop_out,
            usage_known=True, prefix_committed=False, tool_calls=(),
        ))

        # finish_reason == "length" with dispatched_count=1 -> allowed (2nd dispatch)!
        len_out = CapturedModelOutput(text="{", finish_reason="length")
        retry = gw._ceiling_retry_plan(
            run, plan, env, 0, provider, 0, len_out,
            usage_known=True, prefix_committed=False, tool_calls=(),
        )
        self.assertIsNotNone(retry)

        # Already dispatched 2 calls -> cap blocks 3rd dispatch!
        gw.runtime = NS(read_one=lambda _q, _p: {"n": 2})
        self.assertIsNone(gw._ceiling_retry_plan(
            run, plan, env, 0, provider, 0, len_out,
            usage_known=True, prefix_committed=False, tool_calls=(),
        ))

    def test_idle_day_bucket_flip_applies_deterministic_decay_without_llm(self):
        from companion_v2.role_work.state.maintenance import StateMaintenance, _local_day_bucket

        # 10:30 CST (morning) -> 11:15 CST (noon): bucket flips, env identical!
        t_morning = datetime(2026, 12, 7, 2, 30, 0, tzinfo=timezone.utc)
        t_noon = datetime(2026, 12, 7, 3, 15, 0, tzinfo=timezone.utc)
        self.assertNotEqual(_local_day_bucket(t_morning, "Asia/Shanghai"), _local_day_bucket(t_noon, "Asia/Shanghai"))

        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-decay")
            try:
                maint = StateMaintenance.__new__(StateMaintenance)
                maint.runtime = runtime
                ctx = NS(
                    key="win-decay",
                    scope=NS(kind=ScopeKind.PRIVATE, installation_id="inst-decay", platform="qq",
                             bot_id="b1", account_id="a1", native_scope_id="u1", conversation_id="c1"),
                    role_binding=NS(role=NS(subject_id="r1"), scope=NS(installation_id="inst-decay", bot_id="b1")),
                )
                settings = {"calendar_timezone": "Asia/Shanghai", "cycle_enabled": False}
                record = {"revision": 5, "updated_at": stamp(t_morning), "values": {"energy": 90, "stress": 40, "conditions": []}}
                maint.service = NS(
                    records=NS(get=lambda _c, _k: record),
                    activity_context=lambda _c: {"items": []},
                    body_clock=NS(read=lambda _c, now=None: None),
                )
                maint._calendar = lambda _c, _now, start=None: {"items": []}
                maint._skills = lambda _c, _now: ((), (), ())
                maint._idle_timezone = lambda _settings, _context: "Asia/Shanghai"

                env_fp = maint._idle_env_fingerprint(ctx, settings, "tok-1", t_morning)
                old_fp = digest({"env_fingerprint": env_fp, "local_day_bucket": _local_day_bucket(t_morning, "Asia/Shanghai")})
                with runtime.transaction() as conn:
                    maint._save_idle_fingerprint(
                        conn, ctx, revision=5, settled_at=t_morning, fingerprint=old_fp, env_fingerprint=env_fp,
                    )

                unchanged = maint._non_dialogue_environment_unchanged(ctx, settings, "tok-1", t_noon)
                self.assertIsNotNone(unchanged)
                returned_rec, elapsed = unchanged
                self.assertAlmostEqual(elapsed, 45.0, delta=0.5)
                # Deterministic resting decay nudged elevated energy/stress toward resting baseline without LLM!
                self.assertLess(returned_rec["values"]["energy"], 90)
                self.assertLess(returned_rec["values"]["stress"], 40)
            finally:
                runtime.close()


class TelemetryO1HashingAndPrivateCursorSimHashTests(unittest.TestCase):
    def test_incremental_rolling_hash_is_sub_millisecond_on_5000_messages(self):
        history = [
            {"role": "user" if i % 2 == 0 else "assistant", "content": f"第{i}轮对话消息内容示例"}
            for i in range(5000)
        ]
        req = NS(
            model="test-model",
            system_prompt="固定系统提示词",
            prompt="最新一轮问题",
            contexts=history,
            conversation=NS(cid="conv-5k-bench"),
            func_tool=None,
            image_urls=[],
            audio_urls=[],
            extra_user_content_parts=[],
        )
        # Cold pass builds rolling cache.
        sig1 = _request_signature(req)
        self.assertEqual(sig1["context_material_count"], 5000)

        # Append 2 new messages (steady-state turn T+1) and benchmark O(1) incremental path!
        history.append({"role": "user", "content": "最新一轮问题"})
        history.append({"role": "assistant", "content": "好的收到啦"})
        req.prompt = "下一轮消息"

        started = time.perf_counter()
        sig2 = _request_signature(req)
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        self.assertEqual(sig2["context_material_count"], 5002)
        self.assertNotEqual(sig2["context_sequence_hash"], sig1["context_sequence_hash"])
        # O(1) incremental append on 5,000+ messages must stay well under 5ms (typically <0.5ms).
        self.assertLess(elapsed_ms, 5.0, f"Incremental 5000-msg hash too slow: {elapsed_ms:.3f}ms")

        # Mutating message 0 must invalidate anchor and produce a different hash!
        history[0] = {"role": "user", "content": "被篡改的首条消息"}
        sig3 = _request_signature(req)
        self.assertNotEqual(sig3["context_sequence_hash"], sig2["context_sequence_hash"])

    def test_private_reply_context_uses_adaptive_cursor_not_1536_row_overfetch_and_simhash_dedups(self):
        calls = []
        now = datetime(2026, 12, 7, 11, 0, 0, tzinfo=timezone.utc)

        def fake_dialogue(_msgs, _ctx, _at, **kw):
            calls.append(kw)
            # Return 10 logical turns (10 rows < initial_limit=96 -> stops in 1 small query!).
            return tuple(
                {
                    "speaker": "user" if i % 2 == 0 else "assistant",
                    "text": f"测试消息 {i}",
                    "at": stamp(now - timedelta(minutes=20 - i)),
                    "turn_id": f"t-{i}",
                    "event_id": f"e-{i}",
                }
                for i in range(10)
            )

        messages = NS(tasks=NS(authorize_context=lambda *_a, **_kw: Outcome.success(True)))
        ctx = NS(scope=NS(kind=ScopeKind.PRIVATE))
        native_in = NS(text="你好", at=now, event_id="ev-cur")
        with patch("companion_v2.conversation.private_reply_context.dialogue", fake_dialogue):
            res = capture_private_reply_context(messages, ctx, native_in, at=now, before_turns=24, after_turns=0)
        self.assertIsNotNone(res)
        self.assertEqual(len(calls), 1)
        self.assertLessEqual(calls[0]["limit"], 128)  # 96 instead of 24*64=1536!

        # Verify SimHash pre-filter keeps 100% recall on >=0.85 near-duplicates and rejects distinct texts fast.
        a = "今天下午在书房窗边喝着热乌龙茶看雨滴慢慢滑过玻璃的感觉真的太治愈啦"
        b = "今天下午在书房窗边喝着热乌龙茶看雨滴慢慢滑过玻璃的感觉真的超治愈啦"
        c = "晚上记得检查服务器磁盘空间和定时归档日志确保数据库体积稳定在合理范围"
        ha, hb, hc = _simhash64(a), _simhash64(b), _simhash64(c)
        self.assertTrue(_is_substantial_repeat(a, b, first_hash=ha, second_hash=hb))
        self.assertFalse(_is_substantial_repeat(a, c, first_hash=ha, second_hash=hc))

        entries = [
            {"speaker": "assistant", "text": a, "at": "t1", "turn_id": "1"},
            {"speaker": "assistant", "text": b, "at": "t2", "turn_id": "2"},
            {"speaker": "assistant", "text": c, "at": "t3", "turn_id": "3"},
        ]
        suppressed = _suppress_repeated_assistant_turns(entries)
        self.assertEqual(suppressed, 1)
        self.assertTrue(entries[1].get("repeat_suppressed"))
        self.assertIn("text", entries[2])


class _SQLiteArchiveRuntime:
    """Minimal SQLite runtime for deterministic archive transaction-boundary tests."""

    def __init__(self, data_root):
        root = Path(data_root)
        root.mkdir(parents=True, exist_ok=True)
        self.data_root = root
        self._conn = sqlite3.connect(str(root / "companion-v2.sqlite3"), isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")

    def has_table(self, name):
        return self._conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,),
        ).fetchone() is not None

    def read_all(self, sql, params=()):
        return self._conn.execute(sql, params).fetchall()

    def read_one(self, sql, params=()):
        return self._conn.execute(sql, params).fetchone()

    @contextmanager
    def transaction(self):
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            yield self._conn
            self._conn.execute("COMMIT")
        except BaseException:
            if self._conn.in_transaction:
                self._conn.execute("ROLLBACK")
            raise

    def close(self):
        self._conn.close()


class SixTableColdHistoryArchiveTests(unittest.TestCase):
    def test_proactive_contact_kept_while_live_delivery_json_source_ref_points_to_it(self):
        now = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)
        old_ts = stamp(now - timedelta(days=45))
        new_ts = stamp(now - timedelta(days=2))
        recent_delivery_ts = stamp(now - timedelta(days=1))

        def insert_contact(conn, operation_id, contact_id, created_at):
            conn.execute(
                "INSERT INTO operations (operation_id, owner, installation_id, platform, scope_kind, "
                "native_scope_id, lineage_id, operation_revision, idempotency_key, parameter_hash, "
                "state, commit_state, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (operation_id, "proactive", "inst-arch-live-ref", "qq", "private", "u1",
                 "lin-" + operation_id, 1, "idem-" + operation_id, "ph", "completed", "committed",
                 created_at, created_at),
            )
            conn.execute(
                "INSERT INTO proactive_contacts VALUES (?,?,?,?,?,?,?,?)",
                (contact_id, "task-" + contact_id, "ctx1", '{"decision":"send"}', "hi", "ph",
                 operation_id, created_at),
            )

        def insert_delivery(conn, delivery_id, source_ref, delivered_at):
            request = json.dumps({
                "owner": "proactive.contact",
                "logical_key": source_ref,
                "source_ref": source_ref,
            })
            conn.execute(
                "INSERT INTO background_deliveries VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (delivery_id, "proactive.contact", "ctx1", request, "ph", "{}",
                 "task-" + delivery_id, "delivered", None, delivered_at, "r1", "p1",
                 delivered_at, ""),
            )

        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-arch-live-ref")
            try:
                with runtime.transaction() as conn:
                    insert_contact(conn, "op-contact-old", "contact-old", old_ts)
                    insert_contact(conn, "op-contact-new", "contact-new", new_ts)
                    insert_delivery(conn, "delivery-old", "contact-old", old_ts)
                    insert_delivery(conn, "delivery-live", "contact-old", recent_delivery_ts)

                stats = archive_cold_history(runtime, ttl_days=30, now=now)
                self.assertEqual(stats["background_deliveries_archived"], 1)
                self.assertEqual(stats["proactive_contacts_archived"], 0)
                self.assertEqual(
                    {r["contact_id"] for r in runtime.read_all("SELECT contact_id FROM proactive_contacts", ())},
                    {"contact-old", "contact-new"},
                )
                self.assertEqual(
                    {r["delivery_id"] for r in runtime.read_all("SELECT delivery_id FROM background_deliveries", ())},
                    {"delivery-live"},
                )
                self.assertEqual(runtime.read_all(
                    """SELECT d.delivery_id FROM background_deliveries d
                       WHERE d.owner = 'proactive.contact'
                         AND COALESCE(json_extract(d.request_json, '$.source_ref'), '') != ''
                         AND NOT EXISTS (
                             SELECT 1 FROM proactive_contacts c
                             WHERE c.contact_id = json_extract(d.request_json, '$.source_ref')
                         )""",
                    (),
                ), ())

                later = now + timedelta(days=40)
                stats = archive_cold_history(runtime, ttl_days=30, now=later)
                self.assertEqual(stats["background_deliveries_archived"], 1)
                self.assertEqual(stats["proactive_contacts_archived"], 1)
                self.assertEqual(
                    {r["contact_id"] for r in runtime.read_all("SELECT contact_id FROM proactive_contacts", ())},
                    {"contact-new"},
                )
                self.assertEqual(runtime.read_all("SELECT delivery_id FROM background_deliveries", ()), ())

                archive_path = Path(tmp) / HISTORY_ARCHIVE_FILENAME
                with closing(sqlite3.connect(str(archive_path))) as arch:
                    self.assertEqual(
                        arch.execute("SELECT COUNT(*) FROM archived_proactive_contacts").fetchone()[0], 1,
                    )
                    self.assertEqual(
                        arch.execute("SELECT COUNT(*) FROM archived_background_deliveries").fetchone()[0], 2,
                    )
            finally:
                runtime.close()

    @staticmethod
    def _insert_observation(conn, observation_id, context_key, turn_id, *, kind, delivery_state, observed_at):
        conn.execute(
            """INSERT INTO conversation_native_observations
               (observation_id, context_key, memory_owner, conversation_owner,
                turn_id, event_id, kind, delivery_state, context_json,
                source_json, content_hash, observed_at, effective_at,
                scope_kind, role_binding_key, context_hash)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (observation_id, context_key, "m", "c", turn_id, "evt-" + observation_id,
             kind, delivery_state, "{}", "{}", "h", observed_at, observed_at,
             "private", "rb", "ch"),
        )

    @staticmethod
    def _insert_turn(conn, turn_id, context_key, input_observation_id, observed_at, state="completed"):
        conn.execute(
            """INSERT INTO conversation_native_turns VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (turn_id, context_key, "{}", "role", input_observation_id, observed_at,
             state, observed_at, observed_at, "private", "rb", "ch"),
        )

    def test_input_reference_delete_guard_rechecks_concurrent_turn_and_releases_later(self):
        now = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)
        old_ts = stamp(now - timedelta(days=45))
        newer_old_ts = stamp(now - timedelta(days=45) + timedelta(minutes=5))
        new_ts = stamp(now - timedelta(days=1))
        with tempfile.TemporaryDirectory() as tmp:
            runtime = _SQLiteArchiveRuntime(tmp)
            try:
                with runtime.transaction() as conn:
                    for stmt in NATIVE_TABLE_STMTS:
                        conn.execute(stmt)
                    self._insert_observation(
                        conn, "obs-protected", "ctx-race", "turn-race",
                        kind="input", delivery_state="input_observed", observed_at=old_ts,
                    )
                    self._insert_observation(
                        conn, "obs-protected-newer", "ctx-race", "turn-race",
                        kind="assistant", delivery_state="send_returned", observed_at=newer_old_ts,
                    )
                    conn.execute(
                        "INSERT INTO conversation_native_sends VALUES (?,?,?)",
                        ("obs-protected", "turn-race", old_ts),
                    )
                    self._insert_observation(
                        conn, "obs-free", "ctx-free", "turn-free",
                        kind="assistant", delivery_state="send_returned", observed_at=old_ts,
                    )
                    self._insert_observation(
                        conn, "obs-free-newer", "ctx-free", "turn-free",
                        kind="assistant", delivery_state="send_returned", observed_at=newer_old_ts,
                    )
                    conn.execute(
                        "INSERT INTO conversation_native_sends VALUES (?,?,?)",
                        ("obs-free", "turn-free", old_ts),
                    )

                original_insert = HistoryArchiveStore._insert_rows
                injected = False

                def insert_rows_with_concurrent_turn(store, table, columns, rows):
                    nonlocal injected
                    inserted = original_insert(store, table, columns, rows)
                    if table == "archived_conversation_native_observations" and not injected:
                        injected = True
                        with runtime.transaction() as conn:
                            self._insert_turn(
                                conn, "turn-concurrent", "ctx-race", "obs-protected", old_ts,
                            )
                    return inserted

                with patch.object(HistoryArchiveStore, "_insert_rows", insert_rows_with_concurrent_turn):
                    stats = archive_cold_history(runtime, ttl_days=30, now=now)

                self.assertTrue(injected)
                self.assertEqual(stats["turns_archived"], 0)
                self.assertEqual(stats["observations_archived"], 1)
                self.assertEqual(stats["sends_archived"], 1)
                remaining_obs = {
                    row["observation_id"]
                    for row in runtime.read_all("SELECT observation_id FROM conversation_native_observations", ())
                }
                self.assertEqual(remaining_obs, {"obs-protected", "obs-protected-newer", "obs-free-newer"})
                remaining_sends = {
                    row["observation_id"]
                    for row in runtime.read_all("SELECT observation_id FROM conversation_native_sends", ())
                }
                self.assertEqual(remaining_sends, {"obs-protected"})
                concurrent_turn = runtime.read_one(
                    "SELECT input_observation_id FROM conversation_native_turns WHERE turn_id = ?",
                    ("turn-concurrent",),
                )
                self.assertEqual(concurrent_turn["input_observation_id"], "obs-protected")

                with runtime.transaction() as conn:
                    self._insert_turn(conn, "turn-newer", "ctx-race", None, new_ts)

                released = archive_cold_history(runtime, ttl_days=30, now=now)
                self.assertEqual(released["turns_archived"], 1)
                self.assertEqual(released["observations_archived"], 1)
                self.assertEqual(released["sends_archived"], 1)
                self.assertIsNone(runtime.read_one(
                    "SELECT 1 FROM conversation_native_observations WHERE observation_id = ?",
                    ("obs-protected",),
                ))
                self.assertIsNone(runtime.read_one(
                    "SELECT 1 FROM conversation_native_sends WHERE observation_id = ?",
                    ("obs-protected",),
                ))
                self.assertIsNone(runtime.read_one(
                    "SELECT 1 FROM conversation_native_turns WHERE turn_id = ?",
                    ("turn-concurrent",),
                ))
            finally:
                runtime.close()

    def test_observation_delete_transaction_rolls_back_with_send_on_failure(self):
        now = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)
        old_ts = stamp(now - timedelta(days=45))
        newer_old_ts = stamp(now - timedelta(days=45) + timedelta(minutes=5))
        with tempfile.TemporaryDirectory() as tmp:
            runtime = _SQLiteArchiveRuntime(tmp)
            try:
                with runtime.transaction() as conn:
                    for stmt in NATIVE_TABLE_STMTS:
                        conn.execute(stmt)
                    self._insert_observation(
                        conn, "obs-rollback", "ctx-rollback", "turn-rollback",
                        kind="input", delivery_state="input_observed", observed_at=old_ts,
                    )
                    self._insert_observation(
                        conn, "obs-rollback-newer", "ctx-rollback", "turn-rollback",
                        kind="assistant", delivery_state="send_returned", observed_at=newer_old_ts,
                    )
                    conn.execute(
                        "INSERT INTO conversation_native_sends VALUES (?,?,?)",
                        ("obs-rollback", "turn-rollback", old_ts),
                    )
                    conn.execute(
                        """CREATE TRIGGER fail_archive_send_delete
                           BEFORE DELETE ON conversation_native_sends
                           WHEN OLD.observation_id = 'obs-rollback'
                           BEGIN
                               SELECT RAISE(ABORT, 'simulated archive rollback');
                           END"""
                    )

                with self.assertRaises(sqlite3.IntegrityError):
                    archive_cold_history(runtime, ttl_days=30, now=now)

                self.assertIsNotNone(runtime.read_one(
                    "SELECT 1 FROM conversation_native_observations WHERE observation_id = ?",
                    ("obs-rollback",),
                ))
                self.assertIsNotNone(runtime.read_one(
                    "SELECT 1 FROM conversation_native_sends WHERE observation_id = ?",
                    ("obs-rollback",),
                ))
                archive_path = Path(tmp) / HISTORY_ARCHIVE_FILENAME
                with closing(sqlite3.connect(str(archive_path))) as arch:
                    self.assertEqual(
                        arch.execute(
                            "SELECT COUNT(*) FROM archived_conversation_native_observations "
                            "WHERE observation_id = ?",
                            ("obs-rollback",),
                        ).fetchone()[0],
                        1,
                    )
                    self.assertEqual(
                        arch.execute(
                            "SELECT COUNT(*) FROM archived_conversation_native_sends "
                            "WHERE observation_id = ?",
                            ("obs-rollback",),
                        ).fetchone()[0],
                        1,
                    )

                with runtime.transaction() as conn:
                    conn.execute("DROP TRIGGER fail_archive_send_delete")
                stats = archive_cold_history(runtime, ttl_days=30, now=now)
                self.assertEqual(stats["observations_archived"], 1)
                self.assertEqual(stats["sends_archived"], 1)
                self.assertIsNone(runtime.read_one(
                    "SELECT 1 FROM conversation_native_observations WHERE observation_id = ?",
                    ("obs-rollback",),
                ))
                self.assertIsNone(runtime.read_one(
                    "SELECT 1 FROM conversation_native_sends WHERE observation_id = ?",
                    ("obs-rollback",),
                ))
                with closing(sqlite3.connect(str(archive_path))) as arch:
                    self.assertEqual(
                        arch.execute(
                            "SELECT COUNT(*) FROM archived_conversation_native_observations "
                            "WHERE observation_id = ?",
                            ("obs-rollback",),
                        ).fetchone()[0],
                        1,
                    )
                    self.assertEqual(
                        arch.execute(
                            "SELECT COUNT(*) FROM archived_conversation_native_sends "
                            "WHERE observation_id = ?",
                            ("obs-rollback",),
                        ).fetchone()[0],
                        1,
                    )
            finally:
                runtime.close()

    def test_orphan_send_delete_rechecks_live_observation_created_concurrently(self):
        now = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)
        old_ts = stamp(now - timedelta(days=45))
        with tempfile.TemporaryDirectory() as tmp:
            runtime = _SQLiteArchiveRuntime(tmp)
            try:
                with runtime.transaction() as conn:
                    for stmt in NATIVE_TABLE_STMTS:
                        conn.execute(stmt)
                    conn.execute(
                        "INSERT INTO conversation_native_sends VALUES (?,?,?)",
                        ("send-keep", "turn-keep", old_ts),
                    )
                    conn.execute(
                        "INSERT INTO conversation_native_sends VALUES (?,?,?)",
                        ("send-drop", "turn-drop", old_ts),
                    )

                original_insert = HistoryArchiveStore._insert_rows
                injected = False

                def insert_rows_with_concurrent_observation(store, table, columns, rows):
                    nonlocal injected
                    inserted = original_insert(store, table, columns, rows)
                    if (table == "archived_conversation_native_sends" and not injected
                            and any(row[0] == "send-keep" for row in rows)):
                        injected = True
                        with runtime.transaction() as conn:
                            self._insert_observation(
                                conn, "send-keep", "ctx-send", "turn-keep",
                                kind="assistant", delivery_state="send_returned", observed_at=old_ts,
                            )
                    return inserted

                with patch.object(HistoryArchiveStore, "_insert_rows", insert_rows_with_concurrent_observation):
                    stats = archive_cold_history(runtime, ttl_days=30, now=now)

                self.assertTrue(injected)
                self.assertEqual(stats["observations_archived"], 0)
                self.assertEqual(stats["sends_archived"], 1)
                remaining_sends = {
                    row["observation_id"]
                    for row in runtime.read_all("SELECT observation_id FROM conversation_native_sends", ())
                }
                self.assertEqual(remaining_sends, {"send-keep"})
                self.assertIsNotNone(runtime.read_one(
                    "SELECT 1 FROM conversation_native_observations WHERE observation_id = ?",
                    ("send-keep",),
                ))
            finally:
                runtime.close()

    def test_archives_old_rows_across_all_6_tables_with_zero_loss_and_protects_live_refs(self):
        now = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)
        old_ts = stamp(now - timedelta(days=45))
        new_ts = stamp(now - timedelta(days=2))

        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-arch")
            try:
                with runtime.transaction() as conn:
                    for stmt in NATIVE_TABLE_STMTS:
                        conn.execute(stmt)
                    # 1 & 2 & 3: observations + sends + turns (old + new for ctx1, plus open turn).
                    conn.execute(
                        "INSERT INTO conversation_native_turns VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        ("turn-old", "ctx1", "{}", "role", "obs-old", old_ts, "completed", old_ts, old_ts, "private", "rb", "ch"),
                    )
                    conn.execute(
                        "INSERT INTO conversation_native_turns VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        ("turn-new", "ctx1", "{}", "role", "obs-new", new_ts, "completed", new_ts, new_ts, "private", "rb", "ch"),
                    )
                    conn.execute(
                        "INSERT INTO conversation_native_turns VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        ("turn-open", "ctx2", "{}", "role", None, old_ts, "running", old_ts, None, "private", "rb", "ch"),
                    )
                    conn.execute(
                        "INSERT INTO conversation_native_observations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        ("obs-old", "ctx1", "m", "c", "turn-old", "e1", "assistant", "send_returned", "{}",
                         '{"source_id":"src-old-free"}', "h1", old_ts, old_ts, "private", "rb", "ch"),
                    )
                    conn.execute(
                        "INSERT INTO conversation_native_observations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        ("obs-new", "ctx1", "m", "c", "turn-new", "e2", "assistant", "send_returned", "{}",
                         '{"source_id":"src-kept-live"}', "h2", new_ts, new_ts, "private", "rb", "ch"),
                    )
                    conn.execute("INSERT INTO conversation_native_sends VALUES (?,?,?)", ("obs-old", "turn-old", old_ts))
                    conn.execute("INSERT INTO conversation_native_sends VALUES (?,?,?)", ("obs-new", "turn-new", new_ts))

                    # 4: operations + proactive_contacts (old + new)
                    for op_id, cid, ts in (("op-old", "pc-old", old_ts), ("op-new", "pc-new", new_ts)):
                        conn.execute(
                            "INSERT INTO operations (operation_id, owner, installation_id, platform, scope_kind, "
                            "native_scope_id, lineage_id, operation_revision, idempotency_key, parameter_hash, "
                            "state, commit_state, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (op_id, "proactive", "inst-arch", "qq", "private", "u1", "lin-" + op_id,
                             1, "idem-" + op_id, "ph", "completed", "committed", ts, ts),
                        )
                        conn.execute(
                            "INSERT INTO proactive_contacts VALUES (?,?,?,?,?,?,?,?)",
                            (cid, "t-" + cid, "ctx1", '{"decision":"send"}', "hi", "ph", op_id, ts),
                        )

                    # 5: background_deliveries (old delivered + old pending)
                    conn.execute(
                        "INSERT INTO background_deliveries VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        ("del-old", "proactive.contact", "ctx1", "{}", "ph", "{}", "td1", "delivered", None, old_ts, "r1", "p1", old_ts, ""),
                    )
                    conn.execute(
                        "INSERT INTO background_deliveries VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        ("del-pending", "proactive.contact", "ctx1", "{}", "ph", "{}", "td2", "pending", None, old_ts, None, None, None, ""),
                    )

                    # 6: sources (old unreferenced after obs-old archives, old referenced by obs-new kept)
                    for sid, ts in (("src-old-free", old_ts), ("src-kept-live", old_ts)):
                        conn.execute(
                            "INSERT INTO sources (source_id, lineage_id, source_revision, owner, installation_id, "
                            "platform, scope_kind, native_scope_id, bot_id, account_id, conversation_id, session_id, "
                            "issued_at, expires_at, recipients_json, content_hash, payload_json, state, "
                            "governance_revision, created_at, updated_at) "
                            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (sid, "lin-" + sid, 1, "owner", "inst-arch", "qq", "private", "u1",
                             "b1", "a1", "c1", "s1",
                             ts, None, "[]", "ch", '{"text":"x"}', "active", 1, ts, ts),
                        )

                stats = archive_cold_history(runtime, ttl_days=30, now=now)
                self.assertEqual(stats["observations_archived"], 1)
                self.assertEqual(stats["sends_archived"], 1)
                self.assertEqual(stats["turns_archived"], 1)
                self.assertEqual(stats["proactive_contacts_archived"], 1)
                self.assertEqual(stats["background_deliveries_archived"], 1)
                self.assertEqual(stats["sources_archived"], 1)
                self.assertEqual(stats["total_archived"], 6)

                # Verify live DB kept newest/open/pending/referenced rows!
                self.assertEqual(runtime.read_one("SELECT COUNT(*) AS n FROM conversation_native_observations", ())["n"], 1)
                self.assertEqual(runtime.read_one("SELECT COUNT(*) AS n FROM conversation_native_turns", ())["n"], 2)  # turn-new + turn-open
                self.assertEqual(runtime.read_one("SELECT COUNT(*) AS n FROM proactive_contacts", ())["n"], 1)
                self.assertEqual(runtime.read_one("SELECT COUNT(*) AS n FROM background_deliveries", ())["n"], 1)  # del-pending
                self.assertEqual(runtime.read_one("SELECT COUNT(*) AS n FROM sources", ())["n"], 1)  # src-kept-live

                # Verify archive sidecar contains ALL 6 archived rows (zero data loss!).
                archive_path = Path(tmp) / HISTORY_ARCHIVE_FILENAME
                self.assertTrue(archive_path.is_file())
                with closing(sqlite3.connect(str(archive_path))) as arch:
                    for tbl in (
                        "archived_conversation_native_observations",
                        "archived_conversation_native_sends",
                        "archived_conversation_native_turns",
                        "archived_proactive_contacts",
                        "archived_background_deliveries",
                        "archived_sources",
                    ):
                        count = arch.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
                        self.assertEqual(count, 1, f"Expected 1 archived row in {tbl}")

                # Repeat run must be strictly idempotent (0 errors, 0 duplicates).
                repeat = archive_cold_history(runtime, ttl_days=30, now=now)
                self.assertEqual(repeat["total_archived"], 0)
            finally:
                runtime.close()

    def test_latest_turn_input_observation_survives_archive_and_input_event_reads(self):
        now = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)
        input_at = now - timedelta(days=45)
        reply_at = input_at + timedelta(minutes=5)
        installation_id = "inst-dangling-input"
        scope = ScopeRef(
            installation_id, "qq", ScopeKind.PRIVATE, "u1",
            "bot-1", "acc-1", "conv-1", "win-1",
        )
        human = SubjectRef(installation_id, SubjectKind.HUMAN, "user-sub")
        role = SubjectRef(installation_id, SubjectKind.BOT, "role-1")
        context = TaskContext(
            ResolvedIdentity(
                AuthenticatedHostPrincipal(
                    installation_id, "host-1", "qq", "u1", "bot-1", "acc-1",
                ),
                human, "bind-1", 1, 1,
            ),
            RoleBinding(scope, role, 1),
            AudienceRef(scope, (human,)),
        )
        input_text = "最早那条输入"
        input_observation_id = "core-input-dangling"
        source_ref = SourceRef(
            input_observation_id, INPUT_OWNER, scope,
            VersionRef(input_observation_id, 1), input_at,
        )
        turn_id = "turn-latest"

        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id=installation_id)
            try:
                SourceRepository(runtime).publish(
                    SourceRecord(source_ref, context.audience, digest(input_text), input_text),
                    observed_at=input_at,
                ).unwrap()
                with runtime.transaction() as conn:
                    for stmt in NATIVE_TABLE_STMTS:
                        conn.execute(stmt)
                    ctx_json = encode(context)
                    role_key = encode(context.role_binding)
                    memory_owner = owner_key(context)
                    owner = conversation_owner(context)
                    conn.execute(
                        """INSERT INTO conversation_native_turns
                           (turn_id, context_key, context_json, role_instruction,
                            input_observation_id, observed_at, generation_state,
                            phase_at, last_sent_at, scope_kind, role_binding_key, context_hash)
                           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (turn_id, context.key, ctx_json, "原角色人格提示",
                         input_observation_id, stamp(input_at), "completed",
                         stamp(reply_at), stamp(reply_at), "private", role_key, ""),
                    )
                    conn.execute(
                        """INSERT INTO conversation_native_observations
                           (observation_id, context_key, memory_owner, conversation_owner,
                            turn_id, event_id, kind, delivery_state, context_json,
                            source_json, content_hash, observed_at, effective_at,
                            scope_kind, role_binding_key, context_hash)
                           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (input_observation_id, context.key, memory_owner, owner,
                         turn_id, "evt-dangling", "input", "input_observed", ctx_json,
                         encode(source_ref), digest(input_text), stamp(input_at),
                         stamp(input_at), "private", role_key, ""),
                    )
                    conn.execute(
                        """INSERT INTO conversation_native_observations
                           (observation_id, context_key, memory_owner, conversation_owner,
                            turn_id, event_id, kind, delivery_state, context_json,
                            source_json, content_hash, observed_at, effective_at,
                            scope_kind, role_binding_key, context_hash)
                           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        ("core-output-dangling", context.key, memory_owner, owner,
                         turn_id, "evt-reply", "assistant", "send_returned", ctx_json,
                         '{"source_id":"src-reply"}', digest("收到"), stamp(reply_at),
                         stamp(reply_at), "private", role_key, ""),
                    )

                stats = archive_cold_history(runtime, ttl_days=30, now=now)
                self.assertEqual(stats["turns_archived"], 0)
                self.assertEqual(stats["observations_archived"], 0)

                observation = runtime.read_one(
                    "SELECT * FROM conversation_native_observations WHERE observation_id = ?",
                    (input_observation_id,),
                )
                self.assertIsNotNone(observation)
                turn = runtime.read_one(
                    "SELECT * FROM conversation_native_turns WHERE turn_id = ?", (turn_id,),
                )
                self.assertEqual(turn["input_observation_id"], input_observation_id)

                def read_source(reference, context_arg, capability, at):
                    checked = SourceRepository(runtime).validate_reference(
                        reference, observed_at=at,
                    )
                    self.assertTrue(checked.is_success, checked.failure)
                    return NS(content_hash=digest(input_text))

                event = input_event(
                    NS(runtime=runtime, _read_source=read_source), turn, now,
                )
                self.assertEqual(event.event_id, "evt-dangling")
                self.assertEqual(event.source, source_ref)
            finally:
                runtime.close()

    def test_sources_fk_protection_savepoint_and_query_plan_indexes(self):
        from companion_v2.storage.history_archive import (
            _delete_row_fk_safe,
            _discover_foreign_key_guards,
            archive_cold_history,
        )
        from companion_v2.storage.native_conversation_schema import STATEMENTS as NATIVE_STMTS
        from companion_v2.storage.runtime import StorageRuntime

        now = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
        old_ts = stamp(now - timedelta(days=45))
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-fk-idx")
            try:
                with runtime.transaction() as conn:
                    for stmt in NATIVE_STMTS:
                        conn.execute(stmt)
                    # Add a media-payload-style table with TWO FKs referencing sources (parent + source).
                    conn.execute(
                        """CREATE TABLE custom_media_payloads (
                            parent_id TEXT NOT NULL,
                            parent_lineage TEXT NOT NULL,
                            parent_revision INTEGER NOT NULL,
                            source_id TEXT NOT NULL,
                            source_lineage TEXT NOT NULL,
                            source_revision INTEGER NOT NULL,
                            PRIMARY KEY(parent_id, parent_lineage, parent_revision),
                            UNIQUE(source_id, source_lineage, source_revision),
                            FOREIGN KEY(parent_id, parent_lineage, parent_revision)
                                REFERENCES sources(source_id, lineage_id, source_revision),
                            FOREIGN KEY(source_id, source_lineage, source_revision)
                                REFERENCES sources(source_id, lineage_id, source_revision)
                        )"""
                    )
                    for sid in ("src-free", "src-parent-fk", "src-child-fk"):
                        conn.execute(
                            "INSERT INTO sources (source_id, lineage_id, source_revision, owner, installation_id, "
                            "platform, scope_kind, native_scope_id, bot_id, account_id, conversation_id, session_id, "
                            "issued_at, expires_at, recipients_json, content_hash, payload_json, state, "
                            "governance_revision, created_at, updated_at) "
                            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (sid, "lin-" + sid, 1, "owner", "inst-fk-idx", "qq", "private", "u1",
                             "b1", "a1", "c1", "s1",
                             old_ts, None, "[]", "ch", '{"text":"x"}', "active", 1, old_ts, old_ts),
                        )
                    conn.execute(
                        "INSERT INTO custom_media_payloads VALUES (?,?,?,?,?,?)",
                        ("src-parent-fk", "lin-src-parent-fk", 1, "src-child-fk", "lin-src-child-fk", 1),
                    )

                # Must NOT raise IntegrityError; archives only unreferenced src-free while protecting both FK rows.
                stats = archive_cold_history(runtime, ttl_days=30, now=now)
                self.assertEqual(stats["sources_archived"], 1)
                remaining = {
                    r["source_id"]
                    for r in runtime.read_all("SELECT source_id FROM sources", ())
                }
                self.assertEqual(remaining, {"src-parent-fk", "src-child-fk"})

                # Savepoint guard skips live FK conflict safely instead of failing transaction.
                with runtime.transaction() as conn:
                    deleted = _delete_row_fk_safe(
                        conn,
                        "DELETE FROM sources WHERE source_id = ? AND lineage_id = ? AND source_revision = ?",
                        ("src-parent-fk", "lin-src-parent-fk", 1),
                    )
                    self.assertEqual(deleted, 0)

                # Verify EXPLAIN QUERY PLAN for hot native_turns & cold archive queries (0 SCAN / 0 ANY / 0 TEMP B-TREE).
                def plan_text(sql, params):
                    return "\n".join(str(row[3]) for row in runtime.read_all("EXPLAIN QUERY PLAN " + sql, params))

                p_turn = plan_text(
                    "SELECT * FROM conversation_native_turns "
                    "WHERE context_key = ? AND generation_state != 'absorbed' "
                    "ORDER BY observed_at DESC, rowid DESC LIMIT 1",
                    ("ctx1",),
                )
                self.assertIn("idx_native_turns_ctx_active_observed", p_turn)
                self.assertNotIn("TEMP B-TREE", p_turn)

                p_obs = plan_text(
                    "SELECT o.* FROM conversation_native_observations o "
                    "WHERE o.observed_at < ? "
                    "AND NOT EXISTS (SELECT 1 FROM conversation_native_turns t "
                    "WHERE t.turn_id = o.turn_id AND t.generation_state IN ('prepared', 'running')) "
                    "AND NOT EXISTS (SELECT 1 FROM conversation_native_turns t "
                    "WHERE t.input_observation_id = o.observation_id) "
                    "AND EXISTS (SELECT 1 FROM conversation_native_observations newer "
                    "WHERE newer.context_key = o.context_key AND newer.observed_at >= o.observed_at "
                    "AND (newer.observed_at > o.observed_at OR newer.observation_id > o.observation_id)) "
                    "ORDER BY o.observed_at ASC, o.observation_id ASC LIMIT ?",
                    (old_ts, 500),
                )
                self.assertIn("idx_native_obs_observed_at", p_obs)
                self.assertIn("idx_native_obs_ctx_observed_id", p_obs)
                self.assertIn("idx_native_turns_input_observation", p_obs)
                self.assertNotIn("ANY(", p_obs)
                self.assertNotIn("TEMP B-TREE", p_obs)

                fk_guards = " ".join(_discover_foreign_key_guards(runtime, "sources", "s"))
                p_src = plan_text(
                    f"SELECT s.* FROM sources s WHERE s.created_at < ? {fk_guards} "
                    "AND NOT EXISTS (SELECT 1 FROM conversation_native_observations o "
                    "WHERE json_extract(o.source_json, '$.source_id') = +s.source_id) "
                    "ORDER BY s.created_at ASC, s.source_id ASC, s.lineage_id ASC, s.source_revision ASC LIMIT ?",
                    (old_ts, 500),
                )
                self.assertIn("idx_sources_created_at", p_src)
                self.assertIn("idx_evidence_source_ref", p_src)
                self.assertIn("SEARCH o USING COVERING INDEX conversation_native_source_idx", p_src)
                self.assertNotIn("SCAN ", p_src)
                self.assertNotIn("TEMP B-TREE", p_src)

                p_pc = plan_text(
                    "SELECT c.* FROM proactive_contacts c WHERE c.created_at < ? "
                    "AND COALESCE(json_extract(c.record_json, '$.decision'), '') != 'judge_pending' "
                    "AND NOT EXISTS (SELECT 1 FROM background_deliveries ref "
                    "WHERE ref.owner = 'proactive.contact' AND json_valid(ref.request_json) "
                    "AND json_extract(ref.request_json, '$.source_ref') = +c.contact_id) "
                    "AND EXISTS (SELECT 1 FROM proactive_contacts newer "
                    "WHERE newer.origin_key = c.origin_key AND newer.created_at >= c.created_at "
                    "AND (newer.created_at > c.created_at OR newer.contact_id > c.contact_id)) "
                    "ORDER BY c.created_at ASC, c.contact_id ASC LIMIT ?",
                    (old_ts, 500),
                )
                self.assertIn("idx_proactive_contacts_created_at", p_pc)
                self.assertRegex(
                    p_pc,
                    r"SEARCH ref USING (?:COVERING )?INDEX idx_background_deliveries_owner_source_",
                )
                self.assertNotIn("ANY(", p_pc)
                self.assertNotIn("TEMP B-TREE", p_pc)
            finally:
                runtime.close()


class LiveStateDebounceAndBoundedLRUTests(unittest.IsolatedAsyncioTestCase):
    async def test_live_state_async_debounce_compact_json_and_30d_viewer_ttl(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = NS(controller=None, data_dir=tmp)
            store = LiveStateStore(runtime)
            store._debounce_seconds = 0.08
            now_ts = time.time()
            store.data["live_stream_companion"]["viewer_observations"] = {
                "old_viewer": {"name": "old", "last_seen": now_ts - 40 * 86400},
                "fresh_viewer": {"name": "fresh", "last_seen": now_ts - 2 * 86400},
            }
            # First save persists compact JSON and prunes stale viewer.
            store.save(force=True)
            raw = store.path.read_text(encoding="utf-8")
            self.assertNotIn("\n  ", raw)  # Compact JSON (no indent=2 bloat)
            self.assertNotIn("old_viewer", raw)
            self.assertIn("fresh_viewer", raw)

            # Burst saves coalesce via async debounce rather than doing 20 sync disk writes.
            write_calls = 0
            real_write = store._write_serialized

            def counting_write(payload):
                nonlocal write_calls
                write_calls += 1
                return real_write(payload)

            store._write_serialized = counting_write
            for i in range(20):
                store.data["daily_state"]["counter"] = i
                store.save()
            await asyncio.sleep(0.15)
            self.assertLessEqual(write_calls, 2)
            saved = json.loads(store.path.read_text(encoding="utf-8"))
            self.assertEqual(saved["daily_state"]["counter"], 19)

    def test_bounded_lru_set_caps_memory_at_2048_and_evicts_oldest(self):
        lru = BoundedLRUSet(maxlen=2048)
        for i in range(5000):
            lru.add(f"ev-{i}")
        self.assertEqual(len(lru), 2048)
        self.assertNotIn("ev-0", lru)
        self.assertIn("ev-4999", lru)
        lru.discard("ev-4999")
        self.assertNotIn("ev-4999", lru)


if __name__ == "__main__":
    unittest.main()
