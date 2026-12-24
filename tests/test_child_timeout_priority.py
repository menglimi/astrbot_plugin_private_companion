"""全链路子项显式超时优先与 Laya 三车道余量/探针/信号量防夹断回归测试。"""

from __future__ import annotations

import asyncio
import inspect
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch
from urllib.error import URLError

from astrbot_host import astrbot_decision_compat, laya_client
from astrbot_host.core_reply_cadence import _classify_posture_via_jev
from astrbot_host.laya_client import (
    LayaDecisionClient,
    _EndpointCircuitBreaker,
    reset_laya_circuit_breakers,
)
from astrbot_host.private_semantic_debounce import LayaTurnCompleteness
from companion_v2.adapters.astrbot.provider import AstrBotTextProvider
from companion_v2.adapters.astrbot.provider_transport import build_provider_timeout
from companion_v2.conversation.multimodal_gate import _run_jev_micro_check
from companion_v2.conversation.passive_cadence import POSTURES
from companion_v2.decision import (
    LANE_BACKGROUND_MEMORY,
    LANE_REALTIME_CHAT,
    LayaDecisionPort,
    LayaDecisionService,
    LayaSettingsStore,
    expand_outer_timeout,
    resolve_effective_timeout,
)
from companion_v2.decision.client import LayaClientError


class ChildExplicitTimeoutPriorityTests(unittest.IsolatedAsyncioTestCase):
    def tearDown(self):
        reset_laya_circuit_breakers()

    def test_pure_timeout_helpers_honor_child_explicit_priority(self):
        self.assertEqual(resolve_effective_timeout(6.0, 8.0), 8.0)
        self.assertEqual(resolve_effective_timeout(6.0, 1.5), 1.5)
        self.assertEqual(resolve_effective_timeout(6.0, 0.8), 0.8)
        self.assertEqual(resolve_effective_timeout(6.0, None), 6.0)
        self.assertEqual(expand_outer_timeout(6.0, 8.0), 8.0)
        self.assertEqual(expand_outer_timeout(6.0, 1.5), 6.0)
        self.assertEqual(expand_outer_timeout(6.0, None), 6.0)

    def test_laya_client_effective_timeout_never_clamps_child_in_any_lane(self):
        for lane, isolated in (
            (LANE_REALTIME_CHAT, True),
            (LANE_BACKGROUND_MEMORY, True),
            (LANE_REALTIME_CHAT, False),
            (LANE_BACKGROUND_MEMORY, False),
        ):
            client = LayaDecisionClient(
                mode="remote",
                endpoint="https://timeout-test.example/v1/systemone",
                timeout_seconds=6,
                lane=lane,
                lane_isolation_enabled=isolated,
            )
            with self.subTest(lane=lane, isolated=isolated):
                self.assertEqual(client._effective_timeout(8.0), 8.0)
                self.assertEqual(client._effective_timeout(15.0), 15.0)
                # Remote modes enforce the 5.0s floor so legacy 0.8s-3.0s local-4B timeouts
                # do not prematurely guillotine remote HTTP calls.
                self.assertEqual(client._effective_timeout(1.5), 5.0)
                self.assertEqual(client._effective_timeout(0.8), 5.0)
                self.assertEqual(client._effective_timeout(None), 6.0)
            local_client = LayaDecisionClient(
                mode="local",
                timeout_seconds=6,
                lane=lane,
                lane_isolation_enabled=isolated,
            )
            with self.subTest(mode="local", lane=lane, isolated=isolated):
                self.assertEqual(local_client._effective_timeout(8.0), 8.0)
                self.assertEqual(local_client._effective_timeout(1.5), 1.5)
                self.assertEqual(local_client._effective_timeout(0.8), 0.8)
                self.assertEqual(local_client._effective_timeout(None), 6.0)

    async def test_laya_decision_port_and_client_expand_envelope_for_child_timeout(self):
        observed_httpx_timeouts: list[float] = []

        class _RecordingPoolClient:
            is_closed = False

            def stream(self, _method, _url, *, content=None, headers=None, timeout=None):
                observed_httpx_timeouts.append(float(timeout.read))

                class _Resp:
                    status_code = 200

                    async def __aenter__(self):
                        await asyncio.sleep(0.08)
                        return self

                    async def __aexit__(self, *_args):
                        return False

                    async def aiter_bytes(self):
                        yield json.dumps({
                            "answers": {"write_gate": {"type": "choice", "choice": "yes", "probabilities": {"yes": 0.9, "no": 0.1}}},
                        }).encode("utf-8")

                return _Resp()

        with TemporaryDirectory(prefix="companion-timeout-") as tmp:
            store = LayaSettingsStore(Path(tmp), "private", "timeout-role")
            store.update(
                store.raw()["revision"],
                {
                    "enabled": True,
                    "mode": "remote",
                    "endpoint": "https://timeout-port.example/v1/systemone",
                    "timeout_seconds": 6,
                },
            )
            service = LayaDecisionService(store, client_factory=LayaDecisionClient)
            port = LayaDecisionPort(lambda: service)

            with patch.object(laya_client, "_get_httpx_pool_client", return_value=_RecordingPoolClient()):
                res_8 = await port.ask_boolean(
                    "write_gate",
                    "判断是否写入记忆。",
                    "用户: 明天上午十点面试",
                    logical_source="memory_companion.write_gate",
                    timeout_seconds=8.0,
                )
                self.assertEqual(res_8["status"], "ok")
                self.assertEqual(observed_httpx_timeouts[-1], 8.0)

                res_15 = await port.ask_boolean(
                    "write_gate",
                    "判断是否写入记忆。",
                    "用户: 顺便记一下",
                    logical_source="memory_companion.write_gate",
                    timeout_seconds=1.5,
                )
                self.assertEqual(res_15["status"], "ok")
                self.assertEqual(observed_httpx_timeouts[-1], 5.0)

                res_none = await port.ask_boolean(
                    "write_gate",
                    "判断是否写入记忆。",
                    "用户: 继承母项超时",
                    logical_source="memory_companion.write_gate",
                    timeout_seconds=None,
                )
                self.assertEqual(res_none["status"], "ok")
                self.assertEqual(observed_httpx_timeouts[-1], 6.0)

    async def test_laya_client_does_not_kill_child_when_parent_is_shorter_than_child_runtime(self):
        class _SlowPoolClient:
            is_closed = False

            def stream(self, _method, _url, *, content=None, headers=None, timeout=None):
                class _Resp:
                    status_code = 200

                    async def __aenter__(self):
                        await asyncio.sleep(0.12)
                        return self

                    async def __aexit__(self, *_args):
                        return False

                    async def aiter_bytes(self):
                        yield json.dumps({
                            "answers": {"q": {"type": "choice", "choice": "yes", "probabilities": {"yes": 0.95, "no": 0.05}}},
                        }).encode("utf-8")

                return _Resp()

        client = LayaDecisionClient(
            mode="remote",
            endpoint="https://timeout-real-wait.example/v1/systemone",
            timeout_seconds=0.05,
            lane=LANE_REALTIME_CHAT,
        )
        questions = {"q": {"type": "choice", "instructions": "判断", "criteria": {"yes": "是", "no": "否"}}}
        with patch.object(laya_client, "_get_httpx_pool_client", return_value=_SlowPoolClient()):
            res = await client.classify_questions("state", questions, timeout_seconds=0.5)
        self.assertEqual(res["answers"]["q"]["choice"], "yes")

    async def test_astrbot_decision_compat_does_not_clamp_explicit_child_timeout(self):
        seen_timeouts: list[float] = []

        class _FakeResp:
            def raise_for_status(self):
                return None

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_args):
                return False

            async def aiter_bytes(self, chunk_size=65536):
                yield json.dumps({
                    "answers": {"q": {"type": "choice", "choice": "a", "confidence": 0.6, "probabilities": {"a": 0.6, "b": 0.4}}},
                }).encode("utf-8")

        class _FakeClient:
            is_closed = False

            def stream(self, _method, _url, *, json=None, timeout=None):
                seen_timeouts.append(float(timeout))
                return _FakeResp()

            async def post(self, _url, *, json=None, timeout=None):
                seen_timeouts.append(float(timeout))
                return _FakeResp()

        provider = NS(
            client=_FakeClient(),
            api_base="https://compat.example/v1/systemone",
            api_key="",
            proxy=None,
            provider_config={"api_base": "https://compat.example/v1/systemone", "model": "laya", "timeout": 6},
            timeout=6.0,
            total_timeout=6.0,
        )
        questions = {"q": {"type": "choice", "instructions": "判断", "criteria": {"a": "A", "b": "B"}}}
        await astrbot_decision_compat.ask_system_one_tolerant(provider, questions, "state", timeout_seconds=8.0)
        await astrbot_decision_compat.ask_system_one_tolerant(provider, questions, "state", timeout_seconds=45.0)
        await astrbot_decision_compat.ask_system_one_tolerant(provider, questions, "state", timeout_seconds=1.5)
        self.assertEqual(seen_timeouts, [8.0, 45.0, 1.5])

    def test_provider_timeout_helpers_honor_child_priority_for_openai_and_non_openai_transports(self):
        self.assertEqual(build_provider_timeout(8.0).read, 8.0)
        self.assertEqual(build_provider_timeout(1.5).read, 1.5)
        self.assertEqual(build_provider_timeout(0.8).read, 0.8)
        self.assertEqual(build_provider_timeout(720.0).read, 720.0)

        recorded_options: list[dict] = []

        class _FakeOpenAIClient:
            max_retries = 0

            def with_options(self, **kwargs):
                recorded_options.append(kwargs)
                return self

        openai_adapter = object.__new__(AstrBotTextProvider)
        openai_adapter.kind = "openai"
        openai_adapter.config = {"timeout": 6}
        openai_adapter.native = NS(timeout=6)
        openai_adapter.client = _FakeOpenAIClient()

        self.assertEqual(openai_adapter._effective_provider_timeout(8.0), 8.0)
        self.assertEqual(openai_adapter._effective_provider_timeout(1.5), 1.5)
        self.assertEqual(openai_adapter._effective_provider_timeout(None), 6.0)

        openai_adapter._configure_openai_client(8.0)
        openai_adapter._configure_openai_client(1.5)
        openai_adapter._configure_openai_client(None)
        self.assertEqual([opt["timeout"].read for opt in recorded_options], [8.0, 1.5, 6.0])

        anthropic_options: list[dict] = []

        class _FakeAnthropicClient:
            def with_options(self, **kwargs):
                anthropic_options.append(kwargs)
                return self

        gemini_adapter = object.__new__(AstrBotTextProvider)
        gemini_adapter.kind = "gemini"
        gemini_adapter.config = {"timeout": 6}
        gemini_adapter.native = NS(
            provider_config={"timeout": 6},
            timeout=6.0,
            client=_FakeAnthropicClient(),
        )
        per_call_copy = NS(
            provider_config={"timeout": 6},
            timeout=6.0,
            client=gemini_adapter.native.client,
        )
        eff = gemini_adapter._align_native_timeout(per_call_copy, 8.0)
        self.assertEqual(eff, 8.0)
        self.assertEqual(per_call_copy.provider_config["timeout"], 8.0)
        self.assertEqual(per_call_copy.timeout, 8.0)
        self.assertEqual(anthropic_options[-1]["timeout"].read, 8.0)
        self.assertEqual(gemini_adapter.config["timeout"], 6)

    def test_provider_downgrade_retry_realigns_native_timeout(self):
        src = inspect.getsource(AstrBotTextProvider)
        self.assertIn("native.provider_config = deepcopy(self.config)", src)
        idx_cfg = src.rindex("native.provider_config = deepcopy(self.config)")
        snippet = src[idx_cfg:idx_cfg + 260]
        self.assertIn("self._align_native_timeout(native, envelope.provider_timeout_seconds)", snippet)

    async def test_turn_intent_bundle_headroom_records_breaker_failure(self):
        reset_laya_circuit_breakers()
        client = LayaDecisionClient(
            mode="remote",
            endpoint="https://laya-test.invalid/predict",
            timeout_seconds=1.2,
            lane="realtime_chat",
        )

        async def _hang(*_args, **_kwargs):
            await asyncio.sleep(5.0)
            return "{}"

        client._post = _hang
        store = NS(raw=lambda: {
            "enabled": True,
            "mode": "remote",
            "endpoint": "https://laya-test.invalid/predict",
            "local_model_path": "",
            "remote_model": "laya-test",
            "timeout_seconds": 1.2,
            "api_key": "",
            "proxy": "",
        })
        service = LayaDecisionService(store, client_factory=lambda **_k: client)
        service._record_async = AsyncMock()

        with self.assertRaises(LayaClientError) as caught:
            await service.classify_questions(
                "state",
                {"wake_urgency": {"type": "choice", "choices": ["normal", "urgent"]}},
                logical_source="turn_intent_bundle",
                timeout_seconds=1.05,
                question_plan={"heads": ["wake_urgency"]},
            )
        self.assertEqual(caught.exception.code, "laya_inference_timeout")
        breaker = client._endpoint_breaker(lane="realtime_chat")
        self.assertGreaterEqual(breaker.consecutive_failures, 1)

    async def test_lane_semaphore_wait_is_bounded_by_effective_timeout(self):
        reset_laya_circuit_breakers()
        client = LayaDecisionClient(
            mode="remote",
            endpoint="https://laya-sem.invalid/predict",
            timeout_seconds=1.2,
            lane="realtime_chat",
        )
        sem = asyncio.Semaphore(1)
        await sem.acquire()
        try:
            client._lane_semaphore = lambda _lane: sem
            with self.assertRaises(LayaClientError) as caught:
                await asyncio.wait_for(
                    client._invoke("state", {"q": {}}, raw_state=True, timeout_seconds=0.15),
                    timeout=1.0,
                )
            self.assertEqual(caught.exception.code, "laya_inference_timeout")
        finally:
            sem.release()

    async def test_bypass_probe_race_and_urllib_timeout_classification(self):
        breaker = _EndpointCircuitBreaker(failure_threshold=1, backoff_steps=(60.0,))
        breaker.record_failure("laya_transport_failed", now=100.0)
        self.assertEqual(breaker.state, "open")

        allowed1, is_probe1, _ = breaker.before_call(now=110.0, bypass=True)
        self.assertEqual((allowed1, is_probe1), (True, True))
        self.assertEqual(breaker.state, "half_open")
        self.assertTrue(breaker.probe_in_flight)

        allowed2, is_probe2, _ = breaker.before_call(now=111.0, bypass=True)
        self.assertEqual((allowed2, is_probe2), (True, False))

        breaker.release_probe(now=112.0)
        self.assertEqual(breaker.state, "open")
        self.assertFalse(breaker.probe_in_flight)

        client = LayaDecisionClient(mode="remote", endpoint="https://laya-urllib.invalid/predict")
        with patch("astrbot_host.laya_client.urlopen", side_effect=TimeoutError("timed out")):
            with self.assertRaises(LayaClientError) as err1:
                await client._post_urllib(b"{}", {}, 0.5)
        self.assertEqual(err1.exception.code, "laya_inference_timeout")

        with patch("astrbot_host.laya_client.urlopen", side_effect=URLError(TimeoutError("read timed out"))):
            with self.assertRaises(LayaClientError) as err2:
                await client._post_urllib(b"{}", {}, 0.5)
        self.assertEqual(err2.exception.code, "laya_inference_timeout")

    async def test_cadence_debounce_and_multimodal_explicit_child_timeouts_not_clamped(self):
        captured: dict[str, float] = {}
        expected_posture = next(iter(POSTURES))

        async def _fake_posture(_facts, *, timeout_seconds):
            captured["cadence"] = timeout_seconds
            return {"status": "ok", "turn_posture": expected_posture}

        fake_svc = NS(
            store=NS(raw=lambda: {"enabled": True, "timeout_seconds": 1.0}),
            classify_passive_posture=_fake_posture,
        )
        fake_app = NS(laya_decision_resolver=lambda _ctx: fake_svc)
        out = await _classify_posture_via_jev(
            fake_app, object(), channel="private", current_user_text="今天怎么样",
            recent_dialogue=[], timeout_seconds=3.5,
        )
        self.assertEqual(out, expected_posture)
        self.assertEqual(captured["cadence"], 3.5)

        async def _fake_turn_state(_facts, *, timeout_seconds):
            captured["debounce"] = timeout_seconds
            return {"status": "ok", "turn_state": "complete"}

        debounce_svc = NS(
            store=NS(raw=lambda: {"enabled": True, "timeout_seconds": 1.0}),
            classify_turn_completeness=_fake_turn_state,
        )
        checker = LayaTurnCompleteness(lambda _ctx: debounce_svc, max_timeout=4.0)
        res = await checker.classify_turn_state("嗯", remaining=5.0, context=object())
        self.assertEqual(res["turn_state"], "complete")
        self.assertEqual(captured["debounce"], 4.0)

        async def _fake_gate(_facts, *, question_key, timeout_seconds):
            captured["multimodal"] = timeout_seconds
            return {"status": "ok", question_key: "yes"}

        mm_svc = NS(
            store=NS(raw=lambda: {"enabled": True, "mode": "local", "timeout_seconds": 1.0}),
            classify_multimodal_gate=_fake_gate,
        )
        mm_out = await _run_jev_micro_check(
            "sticker_appropriate", {"text": "哈哈"}, laya_service=mm_svc, timeout_seconds=3.2,
        )
        self.assertEqual(mm_out, "yes")
        self.assertEqual(captured["multimodal"], 3.2)


if __name__ == "__main__":
    unittest.main()
