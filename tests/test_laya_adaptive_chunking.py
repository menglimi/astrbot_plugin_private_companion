# -*- coding: utf-8 -*-
"""回归测试：Laya 自适应并行拆批、0=自动与高容量模型上限、422 自动二分与端点软记忆、单题超长裁切及兜底回退。"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock

from astrbot_host.core_reply_decision import prepare_core_reply_decision
from astrbot_host.laya_client import (
    ADAPTIVE_CAP_TTL_SECONDS,
    AUTO_DEFAULT_MAX_BATCH_TOKENS,
    AUTO_DEFAULT_MAX_QUESTIONS,
    AUTO_GD2_MAX_BATCH_TOKENS,
    LayaDecisionClient,
    estimate_decision_tokens,
    get_laya_adaptive_cap,
    is_retryable_payload_limit_error,
    pack_question_chunks,
    record_laya_adaptive_cap,
    reset_laya_adaptive_caps,
    reset_laya_circuit_breakers,
    resolve_chunking_limits,
    trim_oversized_state_for_single_question,
)
from astrbot_host.search_catalog import laya_control_center_catalog
from companion_v2.decision.client import LayaClientError
from companion_v2.decision.service import LayaDecisionService
from companion_v2.decision.store import LayaSettingsError, LayaSettingsStore


def _make_questions(n: int, *, pad: int = 0) -> dict[str, dict]:
    suffix = (" 补充判断说明" * pad) if pad else ""
    return {
        f"head_{i}": {
            "type": "choice",
            "instructions": f"判断维度 #{i} 的语义倾向{suffix}",
            "criteria": {
                "yes": f"明确满足条件 #{i}{suffix}",
                "no": f"不满足条件 #{i}{suffix}",
            },
        }
        for i in range(n)
    }


def _make_choice_answer(choice: str = "yes") -> NS:
    return NS(choice=choice, confidence=0.92, probabilities={"yes": 0.92, "no": 0.08})


class LayaChunkingStoreAndLimitsTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_laya_circuit_breakers()
        reset_laya_adaptive_caps()

    def tearDown(self) -> None:
        reset_laya_circuit_breakers()
        reset_laya_adaptive_caps()

    def test_store_defaults_validation_and_high_capacity_range(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = LayaSettingsStore(Path(tmp))
            initial = store.read()
            self.assertEqual(initial["max_questions_per_request"], 0)
            self.assertEqual(initial["max_batch_tokens"], 0)

            # High-capacity decision model values (e.g. Google decision-2 / self-hosted Jev) save cleanly.
            updated = store.update(
                initial["revision"],
                {"max_questions_per_request": 128, "max_batch_tokens": 500_000},
            )
            self.assertEqual(updated["max_questions_per_request"], 128)
            self.assertEqual(updated["max_batch_tokens"], 500_000)

            maxed = store.update(
                updated["revision"],
                {"max_questions_per_request": 256, "max_batch_tokens": 1_000_000},
            )
            self.assertEqual(maxed["max_questions_per_request"], 256)
            self.assertEqual(maxed["max_batch_tokens"], 1_000_000)

            # Invalid bounds and types are strictly rejected.
            for bad in (
                {"max_questions_per_request": -1},
                {"max_questions_per_request": 257},
                {"max_questions_per_request": True},
                {"max_batch_tokens": -1},
                {"max_batch_tokens": 1_000_001},
                {"max_batch_tokens": False},
            ):
                with self.assertRaises(LayaSettingsError):
                    store.update(maxed["revision"], bad)

            # Service passes both fields through to client_factory when supported.
            captured: dict = {}

            class _CaptureClient:
                supports_astrbot_context = True
                supports_lane_isolation = True
                supports_question_chunking = True

                def __init__(self, **kwargs):
                    captured.update(kwargs)

            svc = LayaDecisionService(store, client_factory=_CaptureClient)
            svc._client(store.raw())
            self.assertEqual(captured["max_questions_per_request"], 256)
            self.assertEqual(captured["max_batch_tokens"], 1_000_000)

    def test_resolve_chunking_limits_auto_vs_high_cap_and_ttl_decay(self) -> None:
        # 0 = auto -> safe defaults (16 heads, 24000 batched tokens)
        self.assertEqual(
            resolve_chunking_limits(configured_max_questions=0, configured_max_batch_tokens=0),
            (AUTO_DEFAULT_MAX_QUESTIONS, AUTO_DEFAULT_MAX_BATCH_TOKENS),
        )
        # <= 16 with auto batch tokens keeps 24000 safe cap
        self.assertEqual(
            resolve_chunking_limits(configured_max_questions=12, configured_max_batch_tokens=0),
            (12, AUTO_DEFAULT_MAX_BATCH_TOKENS),
        )
        # > 16 with auto batch tokens lifts artificial 24K cap (e.g. Google decision-2)
        self.assertEqual(
            resolve_chunking_limits(configured_max_questions=64, configured_max_batch_tokens=0),
            (64, None),
        )
        # Explicit max_batch_tokens is always honored even when max_questions > 16
        self.assertEqual(
            resolve_chunking_limits(configured_max_questions=64, configured_max_batch_tokens=400_000),
            (64, 400_000),
        )
        # Provider advertising >= 64 lifts auto ceiling to 64K GD2 shared-prefix budget
        self.assertEqual(
            resolve_chunking_limits(
                configured_max_questions=0,
                configured_max_batch_tokens=0,
                provider_max_questions=64,
            ),
            (64, AUTO_GD2_MAX_BATCH_TOKENS),
        )

        # Learned soft endpoint cap tightens and decays automatically after TTL.
        key = ("astrbot", "test_prov", "model-x", "scope-1")
        record_laya_adaptive_cap(key, max_questions=8, max_batch_tokens=18_000, now=100.0)
        self.assertEqual(get_laya_adaptive_cap(key, now=150.0), (8, 18_000))
        self.assertEqual(
            resolve_chunking_limits(
                configured_max_questions=64,
                configured_max_batch_tokens=0,
                learned_cap=get_laya_adaptive_cap(key, now=150.0),
            ),
            (8, 18_000),
        )
        # Expired after TTL -> returns None and self-heals!
        self.assertIsNone(get_laya_adaptive_cap(key, now=100.0 + ADAPTIVE_CAP_TTL_SECONDS + 1.0))

    def test_single_question_oversize_guard_trims_only_oldest_history(self) -> None:
        short_state = json.dumps(
            {"current_message": "你好", "facts": {"recent_group_messages": [{"text": "短消息"}]}},
            ensure_ascii=False,
        )
        self.assertEqual(trim_oversized_state_for_single_question(short_state), short_state)

        huge_items = [
            {"speaker_id": str(i), "text": f"历史第{i}条消息：" + ("群聊讨论内容很长" * 45)}
            for i in range(30)
        ]
        huge_state = json.dumps(
            {
                "current_message": "当前用户问题必须完整保留",
                "facts": {
                    "recent_group_messages": huge_items,
                    "recent_group_bot_messages": [{"text": "机器人旧回复" * 30} for _ in range(6)],
                },
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        self.assertGreater(estimate_decision_tokens(huge_state), 6500)
        trimmed = trim_oversized_state_for_single_question(huge_state)
        self.assertLessEqual(estimate_decision_tokens(trimmed), 6500)
        doc = json.loads(trimmed)
        self.assertEqual(doc["current_message"], "当前用户问题必须完整保留")
        kept = doc["facts"]["recent_group_messages"]
        self.assertGreaterEqual(len(kept), 1)
        self.assertEqual(kept[-1]["speaker_id"], "29")  # Newest preserved!


class LayaParallelChunkingAndBisectionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        reset_laya_circuit_breakers()
        reset_laya_adaptive_caps()

    def tearDown(self) -> None:
        reset_laya_circuit_breakers()
        reset_laya_adaptive_caps()

    async def test_parallel_chunking_merges_all_16_answers_on_large_group_state_and_stays_single_on_short(self) -> None:
        in_flight = 0
        max_concurrent = 0
        seen_sizes: list[int] = []

        async def _fake_ask(typed_questions, _state_payload, provider_id=None):
            nonlocal in_flight, max_concurrent
            seen_sizes.append(len(typed_questions))
            in_flight += 1
            max_concurrent = max(max_concurrent, in_flight)
            await asyncio.sleep(0.03)
            in_flight -= 1
            return {k: _make_choice_answer("yes") for k in typed_questions}

        provider = NS(provider_config={"id": "jev_test", "model": "NeoHorse-Jev-4B"})
        ctx = NS(
            decision=NS(ask=_fake_ask, get_provider_by_id=lambda _pid=None: provider),
            get_all_decision_providers=lambda: [provider],
        )
        client = LayaDecisionClient(
            mode="astrbot",
            astrbot_context=ctx,
            astrbot_provider_id="jev_test",
            max_questions_per_request=0,
            max_batch_tokens=0,
        )
        questions = _make_questions(16, pad=4)

        # 1) Large 18-line group state -> auto-splits into parallel chunks and merges all 16 answers in order.
        big_state = json.dumps(
            {
                "current_message": "什么时候会用这个的？",
                "facts": {
                    "recent_group_messages": [
                        {"speaker_id": str(i), "text": f"群聊第{i}条：大家讨论焦糖布丁练琴与功能触发条件" * 4}
                        for i in range(18)
                    ]
                },
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        res = await client.classify_questions(big_state, questions)
        self.assertEqual(list(res["answers"].keys()), list(questions.keys()))
        self.assertGreaterEqual(len(seen_sizes), 2)
        self.assertGreaterEqual(max_concurrent, 2, "Planned chunks must execute concurrently via asyncio.gather")
        chunk_meta = client.last_trace["processing"].get("chunking")
        self.assertIsNotNone(chunk_meta)
        self.assertEqual(chunk_meta["chunks_planned"], len(seen_sizes))
        self.assertFalse(chunk_meta["bisected"])

        # 2) Short state -> single HTTP call (zero extra round-trips).
        seen_sizes.clear()
        short_state = json.dumps({"current_message": "早安", "facts": {}}, ensure_ascii=False)
        res_short = await client.classify_questions(short_state, questions)
        self.assertEqual(len(res_short["answers"]), 16)
        self.assertEqual(seen_sizes, [16])

        # 3) High-capacity model config (max_questions_per_request=64, max_batch_tokens=0) sends 24 heads in ONE call!
        seen_sizes.clear()
        high_cap_client = LayaDecisionClient(
            mode="astrbot",
            astrbot_context=ctx,
            astrbot_provider_id="jev_test",
            max_questions_per_request=64,
            max_batch_tokens=0,
        )
        qs24 = _make_questions(24, pad=2)
        res24 = await high_cap_client.classify_questions(big_state, qs24)
        self.assertEqual(list(res24["answers"].keys()), list(qs24.keys()))
        self.assertEqual(seen_sizes, [24])

    async def test_failed_chunk_drains_sibling_before_returning(self):
        started = asyncio.Event()
        finished = asyncio.Event()

        async def ask(state, questions, **kwargs):
            if "head_0" in questions:
                await started.wait()
                raise LayaClientError("laya_auth_failed", "denied")
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                finished.set()

        client = LayaDecisionClient(mode="astrbot", astrbot_context=NS(), max_questions_per_request=1)
        client._astrbot_ask = ask
        with self.assertRaises(LayaClientError):
            await client.classify_questions("state", _make_questions(2))
        self.assertTrue(finished.is_set())

    async def test_adaptive_422_bisection_recovers_remembers_cap_and_does_not_trip_breaker(self) -> None:
        from astrbot.core.provider.entities import DecisionError

        calls: list[int] = []

        async def _strict_ask(typed_questions, _state_payload, provider_id=None):
            calls.append(len(typed_questions))
            if len(typed_questions) > 6:
                raise DecisionError(
                    'System One endpoint returned HTTP 422: {"code":"JEV_UPSTREAM_REJECTED","message":"JEV 上游拒绝请求内容或输入长度"}'
                )
            return {k: _make_choice_answer("no") for k in typed_questions}

        provider = NS(provider_config={"id": "jev_strict", "model": "custom-jev"})
        ctx = NS(
            decision=NS(ask=_strict_ask, get_provider_by_id=lambda _pid=None: provider),
            get_all_decision_providers=lambda: [provider],
        )
        # User set 32 heads with auto batch tokens -> initial attempt sends 16 -> 422 -> bisects 8+8 -> 422 -> 4+4+4+4 OK!
        client = LayaDecisionClient(
            mode="astrbot",
            astrbot_context=ctx,
            astrbot_provider_id="jev_strict",
            max_questions_per_request=32,
            max_batch_tokens=0,
        )
        qs16 = _make_questions(16)
        state = json.dumps({"current_message": "测试二分拆批", "facts": {}}, ensure_ascii=False)
        res1 = await client.classify_questions(state, qs16)
        self.assertEqual(list(res1["answers"].keys()), list(qs16.keys()))
        self.assertTrue(client.last_trace["processing"]["chunking"]["bisected"])
        # Breaker must remain closed with 0 failures after clean recovery!
        breaker = client._endpoint_breaker()
        self.assertIsNotNone(breaker)
        self.assertEqual(breaker.snapshot()["state"], "closed")
        self.assertEqual(breaker.snapshot()["consecutive_failures"], 0)

        # Second call reuses soft learned cap -> zero 422s on first try!
        calls.clear()
        res2 = await client.classify_questions(state, qs16)
        self.assertEqual(len(res2["answers"]), 16)
        self.assertTrue(all(n <= 6 for n in calls), f"expected learned cap <= 6, got calls={calls}")
        self.assertFalse(client.last_trace["processing"]["chunking"]["bisected"])

        # Auth error must NEVER be bisected.
        self.assertFalse(
            is_retryable_payload_limit_error(LayaClientError("laya_auth_failed", "HTTP 401 unauthorized"))
        )
        self.assertFalse(
            is_retryable_payload_limit_error(LayaClientError("laya_inference_timeout", "timed out"))
        )


class CoreReplyDecisionBundleFallbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_bundle_provider_error_falls_back_to_standalone_decide_while_circuit_open_short_circuits(self) -> None:
        standalone_decide = AsyncMock(
            return_value={
                "status": "ok",
                "decision": {"action": "reply"},
                "enabled_fields": {"action": True},
                "elapsed_ms": 120,
            }
        )
        service = NS(
            decide=standalone_decide,
            set_trace=lambda **_kw: None,
            record_application=lambda *_a, **_kw: None,
        )
        app = NS(laya_decision_resolver=lambda _ctx: service, tools=None, role_state=None)
        event = NS(message_str="什么时候会用这个的？", message_obj=NS(message=()))
        now_dt = datetime(2026, 12, 21, 3, 35, tzinfo=timezone.utc)

        # 1) Bundled turn-intent hit laya_astrbot_provider_error (e.g. 422) -> falls back to standalone decide!
        prepared_422 = {
            "channel": "group",
            "text": "什么时候会用这个的？",
            "event_ref": "ev-422",
            "turn_id": "turn-422",
            "group_admission": {"reason": "reply_follow_up"},
            "group_trigger": {
                "mentioned": False,
                "native_wakeup": False,
                "mentions_others": False,
                "has_image": False,
                "quoted_bot": False,
                "quoted_other": False,
            },
            "native_input": NS(at=now_dt, principal=NS(native_account_id="175190288"), images=(), audios=(), videos=()),
            "context": NS(scope=NS(account_id="3884021973")),
            "_laya_bundle_outcome": "bundle_failed",
            "_laya_bundle_included_group_decision": True,
            "_laya_bundle_reason": "laya_astrbot_provider_error",
            "_laya_bundle_elapsed_ms": 380,
        }
        res_422 = await prepare_core_reply_decision(event, prepared_422, application=app, now=lambda: now_dt)
        self.assertEqual(res_422["status"], "ok")
        self.assertEqual(res_422["applied_decision"]["action"], "reply")
        standalone_decide.assert_awaited_once()

        # 2) Bundled turn-intent hit laya_circuit_open -> still short-circuits (zero extra call)!
        standalone_decide.reset_mock()
        prepared_open = {**prepared_422, "_laya_bundle_reason": "laya_circuit_open"}
        res_open = await prepare_core_reply_decision(event, prepared_open, application=app, now=lambda: now_dt)
        self.assertEqual(res_open["status"], "failed")
        self.assertEqual(res_open["reason"], "laya_circuit_open")
        standalone_decide.assert_not_called()


class LayaChunkingUiAndSearchContractTests(unittest.TestCase):
    def test_ui_and_search_catalog_expose_both_chunking_settings_with_exact_bounds(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        models_js = (repo_root / "pages" / "陪伴小屋" / "models-page.js").read_text(encoding="utf-8")
        laya_hub_js = (repo_root / "pages" / "陪伴小屋" / "laya-control-center.js").read_text(encoding="utf-8")
        search_js = (repo_root / "pages" / "陪伴小屋" / "search-engine.js").read_text(encoding="utf-8")

        for field_name in ("max_questions_per_request", "max_batch_tokens"):
            self.assertIn(f'"{field_name}"', models_js)
            self.assertIn(f'id: "laya.{field_name}"', laya_hub_js)
            self.assertIn(f'resolvedAdv["laya.{field_name}"]', laya_hub_js)
            self.assertIn(f'path: "laya.{field_name}"', search_js)
            self.assertIn(f'[data-laya-field="{field_name}"]', search_js)
        self.assertIn("renderAdvancedNumericRow(maxQuestionsEntry)", laya_hub_js)
        self.assertIn("renderAdvancedNumericRow(maxBatchTokensEntry)", laya_hub_js)

        self.assertIn("max: 256, step: 1", models_js)
        self.assertIn("max: 1000000, step: 1", models_js)

        laya_keys = {item["key"] for item in laya_control_center_catalog()}
        self.assertIn("max_questions_per_request", laya_keys)
        self.assertIn("max_batch_tokens", laya_keys)


if __name__ == "__main__":
    unittest.main()
