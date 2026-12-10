"""Regression tests for AstrBot native DecisionProvider mode, OpenAI/NAI mask_edit,
and Model Center tab health badges + stale provider scan/replace APIs.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

try:
    from astrbot.core.provider.entities import DecisionChoiceAnswer, DecisionChoiceQuestion, DecisionError
    from astrbot.core.provider.sources.system_one_decision_source import SystemOneDecisionProvider
except ImportError:
    SystemOneDecisionProvider = None

from astrbot_host.astrbot_decision_compat import (
    clear_system_one_compat_cache,
    is_float32_softmax_validation_error,
    is_system_one_compat_cached,
    validate_system_one_answers,
)
from astrbot_host.laya_client import LayaDecisionClient, astrbot_decision_catalog
from astrbot_host.model_api import ModelWebAPI, PREFIX as MODEL_PREFIX
from astrbot_host.native_extensions.image_native.nai_backend import NAIImageBackend
from astrbot_host.native_extensions.image_native.output_configuration import (
    public_configuration as image_public_configuration,
    save_configuration as image_save_configuration,
)
from astrbot_host.native_extensions.image_native.output_routing import (
    OnlineImageBackend,
    _openai_mask_png_bytes,
)
from astrbot_host.native_extensions.image_native.types import NativeImageError
from astrbot_host.private_semantic_debounce import _laya_readiness
from astrbot_host.stale_model_service import (
    live_text_provider_ids,
    replace_stale_provider,
    scan_stale_providers,
)
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.decision.client import LayaClientError
from companion_v2.decision.service import LayaDecisionService
from companion_v2.decision.store import LayaSettingsError, LayaSettingsStore
from companion_v2.execution.models import TaskError, encode as canonical_encode
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.storage.codec import encode_timestamp
from companion_v2.storage.runtime import StorageRuntime
from companion_v2.storage.semantic import SemanticStore
from companion_v2.together.models import NativeRoomBinding, RoomSession


def _png_bytes(width: int = 4, height: int = 4, color=(120, 140, 160, 255), mode: str = "RGBA") -> bytes:
    img = Image.new(mode, (width, height), color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _fake_decision_provider(pid: str, model: str, api_base: str = "", api_key: str = "sk-secret-value"):
    return SimpleNamespace(
        provider_config={
            "id": pid,
            "model": model,
            "api_base": api_base,
            "api_key": api_key,
        },
        meta=lambda: SimpleNamespace(id=pid, model=model),
    )


def _fake_decision_context(
    *,
    supported: bool = True,
    providers=None,
    default_id: str = "dec-default",
    ask_impl=None,
):
    if not supported:
        return SimpleNamespace(decision=None, provider_manager=None)

    insts = list(providers) if providers is not None else [
        _fake_decision_provider("dec-default", "laya-small", "https://user:pass@api.example.com:8443/v1/secret?token=abc"),
        _fake_decision_provider("dec-alt", "laya-pro", "http://127.0.0.1:9988/decide"),
    ]

    async def _default_ask(questions, state, *, provider_id=None, **kwargs):
        answers = {}
        for head, q in questions.items():
            opts = list(q.criteria.keys()) if isinstance(q, DecisionChoiceQuestion) else list(q["criteria"].keys())
            val = opts[0]
            answers[head] = DecisionChoiceAnswer(
                choice=val,
                confidence=0.92,
                probability=0.87,
                probabilities={opt: (0.87 if opt == val else 0.13 / max(1, len(opts) - 1)) for opt in opts},
            )
        return answers

    return SimpleNamespace(
        decision=SimpleNamespace(ask=ask_impl or _default_ask),
        provider_manager=SimpleNamespace(
            decision_provider_insts=insts,
            curr_decision_provider_id=default_id,
        ),
    )


@unittest.skipIf(SystemOneDecisionProvider is None, "AstrBot DecisionProvider SDK is unavailable")
class AstrBotDecisionProviderTests(unittest.TestCase):
    def test_store_accepts_astrbot_mode_and_provider_id_with_empty_endpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = LayaSettingsStore(Path(tmp))
            initial = store.read()
            self.assertEqual(initial["astrbot_provider_id"], "")
            updated = store.update(
                initial["revision"],
                {
                    "enabled": True,
                    "mode": "astrbot",
                    "astrbot_provider_id": "dec-main",
                    "endpoint": "",
                },
            )
            self.assertEqual(updated["mode"], "astrbot")
            self.assertEqual(updated["astrbot_provider_id"], "dec-main")
            self.assertEqual(updated["default_model"], "")
            self.assertEqual(updated["endpoint"], "")

            with self.assertRaises(LayaSettingsError):
                store.update(updated["revision"], {"astrbot_provider_id": "x" * 257})
            with self.assertRaises(LayaSettingsError):
                store.update(updated["revision"], {"astrbot_provider_id": 123})

    def test_astrbot_decision_catalog_is_defensive_and_secret_free(self):
        unsupported = astrbot_decision_catalog(_fake_decision_context(supported=False))
        self.assertEqual(unsupported, {"supported": False, "default_provider_id": "", "providers": []})

        ctx = _fake_decision_context(supported=True, default_id="dec-default")
        catalog = astrbot_decision_catalog(ctx)
        self.assertTrue(catalog["supported"])
        self.assertEqual(catalog["default_provider_id"], "dec-default")
        self.assertEqual(len(catalog["providers"]), 2)
        first = catalog["providers"][0]
        self.assertEqual(first["id"], "dec-default")
        self.assertEqual(first["model"], "laya-small")
        self.assertEqual(first["api_origin"], "https://api.example.com:8443")
        self.assertTrue(first["is_default"])
        serialized = json.dumps(catalog, ensure_ascii=False)
        self.assertNotIn("sk-secret-value", serialized)
        self.assertNotIn("user:pass", serialized)
        self.assertNotIn("token=abc", serialized)
        self.assertNotIn("/v1/secret", serialized)

    def test_client_astrbot_mode_routes_all_decision_tasks_and_redacts_errors(self):
        recorded_calls = []

        async def _ask(questions, state, *, provider_id=None, **kwargs):
            recorded_calls.append((state, dict(questions), provider_id))
            out = {}
            for head, q in questions.items():
                self.assertIsInstance(q, DecisionChoiceQuestion)
                opts = list(q.criteria.keys())
                if head == "action":
                    val = "reply" if "reply" in opts else opts[0]
                elif head == "intervention_need":
                    val = "state" if "state" in opts else opts[0]
                elif head == "turn_state":
                    val = "incomplete" if "incomplete" in opts else opts[0]
                else:
                    val = opts[0]
                out[head] = DecisionChoiceAnswer(
                    choice=val,
                    confidence=0.81,
                    probability=0.91,
                    probabilities={val: 0.91},
                )
            return out

        ctx = _fake_decision_context(supported=True, ask_impl=_ask)
        client = LayaDecisionClient(
            mode="astrbot",
            endpoint="",
            astrbot_context=ctx,
            astrbot_provider_id="dec-alt",
        )

        async def _run():
            decision = await client.decide({"scope": "private", "message_kind": "text", "user_text": "hello"})
            self.assertEqual(decision.action, "reply")
            self.assertAlmostEqual(decision.action_confidence, 0.91)

            intervene = await client.classify_intervention(
                {
                    "scope_kind": "private",
                    "allowed_domains": ["state", "none"],
                    "user_text": "I feel much better today",
                }
            )
            self.assertEqual(intervene, "state")

            turn = await client.classify_turn_completeness(
                {
                    "scope_kind": "private",
                    "user_text": "wait I also want",
                }
            )
            self.assertIn(turn, ("complete", "incomplete", "unfinished"))

            dsh = await client.classify_dsh_task({"goal": "verify build", "verified": True})
            self.assertEqual(dsh["completion"], "supported")
            self.assertTrue(dsh["notify"])

            probe = await client.probe()
            self.assertEqual(probe.action, "reply")

        asyncio.run(_run())
        self.assertEqual(len(recorded_calls), 5)
        self.assertTrue(all(pid == "dec-alt" for _, _, pid in recorded_calls))

        # DecisionError redaction
        async def _failing_ask(questions, state, *, provider_id=None, **kwargs):
            raise DecisionError("upstream failed https://secret.host/key?api_key=sk-leak12345 Bearer tok999")

        bad_client = LayaDecisionClient(
            mode="astrbot",
            endpoint="",
            astrbot_context=_fake_decision_context(supported=True, ask_impl=_failing_ask),
            astrbot_provider_id="dec-alt",
        )
        with self.assertRaises(LayaClientError) as exc_ctx:
            asyncio.run(bad_client.decide({"scope": "private", "message_kind": "text", "user_text": "hi"}))
        self.assertEqual(exc_ctx.exception.code, "laya_astrbot_provider_error")
        self.assertNotIn("sk-leak12345", str(exc_ctx.exception))
        self.assertNotIn("tok999", str(exc_ctx.exception))
        self.assertNotIn("secret.host", str(exc_ctx.exception))

        # Unsupported context
        unsupported_client = LayaDecisionClient(
            mode="astrbot",
            endpoint="",
            astrbot_context=_fake_decision_context(supported=False),
        )
        with self.assertRaises(LayaClientError) as unsup_ctx:
            asyncio.run(unsupported_client.decide({"scope": "private", "message_kind": "text", "user_text": "hi"}))
        self.assertEqual(unsup_ctx.exception.code, "laya_astrbot_provider_unavailable")

    def test_service_astrbot_mode_persists_remote_ledger_and_restores_logical_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = StorageRuntime.open(data_root=root, installation_id="inst-pr10")
            try:
                store = LayaSettingsStore(root)
                init = store.read()
                store.update(
                    init["revision"],
                    {
                        "enabled": True,
                        "mode": "astrbot",
                        "astrbot_provider_id": "dec-default",
                        "endpoint": "",
                    },
                )
                ctx = _fake_decision_context(supported=True, default_id="dec-default")
                scope = ScopeRef("inst-pr10", "qq", ScopeKind.PRIVATE, "u-1")
                svc = LayaDecisionService(
                    store,
                    runtime=runtime,
                    origin_key="origin-1",
                    scope=scope,
                    client_factory=LayaDecisionClient,
                    astrbot_context=ctx,
                )
                status = svc.status()
                self.assertEqual(status["mode"], "astrbot")
                self.assertIn("astrbot_decision", status)
                self.assertTrue(status["astrbot_decision"]["supported"])

                outcome = asyncio.run(svc.decide({"scope": "private", "message_kind": "text", "user_text": "hi"}))
                self.assertEqual(outcome["status"], "ok")

                # Raw SQLite row uses 'remote' to satisfy CHECK constraint
                raw_row = runtime.read_one(
                    "SELECT mode, processing_json FROM laya_decision_events ORDER BY rowid DESC LIMIT 1",
                    (),
                )
                self.assertIsNotNone(raw_row)
                self.assertEqual(raw_row["mode"], "remote")
                proc = json.loads(raw_row["processing_json"])
                self.assertEqual(proc["logical_mode"], "astrbot")
                self.assertEqual(proc["astrbot_provider_id"], "dec-default")

                # Materialized recent() restores logical mode 'astrbot'
                recent = svc.recent()
                self.assertEqual(len(recent["events"]), 1)
                self.assertEqual(recent["events"][0]["mode"], "astrbot")
                self.assertEqual(recent["events"][0]["astrbot_provider_id"], "dec-default")
            finally:
                runtime.close()

    def test_private_debounce_laya_readiness_supports_astrbot_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = LayaSettingsStore(root)
            init = store.read()
            store.update(
                init["revision"],
                {"enabled": True, "mode": "astrbot", "astrbot_provider_id": "dec-default"},
            )
            ok_ctx = _fake_decision_context(supported=True, default_id="dec-default")
            ok_info = _laya_readiness(root, context=ok_ctx)
            self.assertTrue(ok_info["ready"])
            self.assertEqual(ok_info["mode"], "astrbot")
            self.assertEqual(ok_info["model"], "laya-small")

            unsupported_ctx = _fake_decision_context(supported=False)
            unsup_info = _laya_readiness(root, context=unsupported_ctx)
            self.assertFalse(unsup_info["ready"])
            self.assertTrue(unsup_info["reason"])

            missing_ctx = _fake_decision_context(
                supported=True,
                providers=[_fake_decision_provider("other-dec", "laya-small")],
                default_id="other-dec",
            )
            missing_info = _laya_readiness(root, context=missing_ctx)
            self.assertFalse(missing_info["ready"])
            self.assertTrue(missing_info["reason"])


@unittest.skipIf(SystemOneDecisionProvider is None, "AstrBot DecisionProvider SDK is unavailable")
class SystemOneFloat32SoftmaxCompatTests(unittest.TestCase):
    def setUp(self):
        clear_system_one_compat_cache()
        self.addCleanup(clear_system_one_compat_cache)

    def _build_unpatched_provider(self, handler, *, pid="tokenrhythm_jev", model="NeoHorse-Jev-4B",
                                  api_base="https://jev.example.com/v1", api_key="sk-jev-secret"):
        import httpx

        transport = httpx.MockTransport(handler)
        cfg = {
            "id": pid,
            "type": "system_one_decision",
            "api_base": api_base,
            "model": model,
            "key": api_key,
            "timeout": 5.0,
            "total_timeout": 10.0,
        }
        provider = SystemOneDecisionProvider(cfg, {}, transport=transport)
        return provider

    def test_patched_native_provider_succeeds_without_fallback_or_compat_cache(self):
        import httpx

        http_calls = []

        def _handler(request):
            http_calls.append(request)
            return httpx.Response(200, json={"answers": {}})

        provider = self._build_unpatched_provider(_handler)
        native_calls = []

        async def _patched_ask(questions, state, *, provider_id=None, **kwargs):
            native_calls.append(provider_id)
            return {
                "turn_state": DecisionChoiceAnswer(
                    choice="complete",
                    confidence=0.7650908827781677,
                    probability=0.7650908827781677,
                    probabilities={
                        "complete": 0.7650908827781677,
                        "unfinished": 0.15275856852531433,
                        "uncertain": 0.08215053379,
                    },
                )
            }

        ctx = _fake_decision_context(
            supported=True,
            providers=[provider],
            default_id="tokenrhythm_jev",
            ask_impl=_patched_ask,
        )
        client = LayaDecisionClient(
            mode="astrbot",
            endpoint="",
            astrbot_context=ctx,
            astrbot_provider_id="tokenrhythm_jev",
        )

        async def _run():
            try:
                res = await client.classify_turn_completeness({"scope_kind": "private", "user_text": "你好呀"})
                self.assertEqual(res, "complete")
            finally:
                await provider.terminate()

        asyncio.run(_run())
        self.assertEqual(len(native_calls), 1)
        self.assertEqual(len(http_calls), 0)
        self.assertFalse(is_system_one_compat_cached(provider, "tokenrhythm_jev", decision_service=ctx.decision))
        self.assertNotIn("compat_fallback", client.last_trace.get("request", {}))

    def test_unpatched_system_one_float32_softmax_recovers_and_caches_for_turn_2(self):
        import httpx

        original_cls_ask = SystemOneDecisionProvider.ask
        http_calls = []
        # Exact NeoHorse-Jev-4B float32 softmax sum = 0.999999985093482 (fails rel_tol=1e-9, passes 1e-3)
        float32_turn_payload = {
            "answers": {
                "turn_state": {
                    "choice": "complete",
                    "probabilities": {
                        "complete": 0.7650908827781677,
                        "unfinished": 0.15275856852531433,
                        "uncertain": 0.08215053379,
                    },
                    "confidence": 0.7650908827781677,
                }
            }
        }

        def _handler(request):
            http_calls.append({
                "url": str(request.url),
                "auth": request.headers.get("authorization"),
                "body": json.loads(request.content.decode("utf-8")),
            })
            return httpx.Response(200, json=float32_turn_payload)

        provider = self._build_unpatched_provider(_handler)
        native_attempts = []

        async def _unpatched_native_ask(questions, state, *, provider_id=None, **kwargs):
            native_attempts.append(provider_id)
            # Simulate strict unpatched AstrBot v4.29.4/v4.30.0 (rel_tol=1e-9) regardless of host patch state.
            resp = await provider.client.post(
                provider.base_url,
                json={"model": provider.model, "state": state, "questions": {}},
            )
            doc = resp.json()["answers"]["turn_state"]
            raise DecisionError(
                f"System One endpoint returned an invalid choice answer for turn_state: "
                f"{json.dumps(doc, ensure_ascii=False)}"
            )

        ctx = _fake_decision_context(
            supported=True,
            providers=[provider],
            default_id="tokenrhythm_jev",
            ask_impl=_unpatched_native_ask,
        )
        client = LayaDecisionClient(
            mode="astrbot",
            endpoint="",
            astrbot_context=ctx,
            astrbot_provider_id="tokenrhythm_jev",
        )

        async def _run():
            try:
                # Turn 1: native fails on 0.999999985 -> fallback recovers & caches fingerprint
                res1 = await client.classify_turn_completeness({"scope_kind": "private", "user_text": "今晚去散步吧"})
                self.assertEqual(res1, "complete")
                self.assertEqual(client.last_trace["request"].get("compat_fallback"), "system_one_float32_softmax")
                self.assertEqual(len(native_attempts), 1)
                self.assertEqual(len(http_calls), 2)
                self.assertTrue(
                    is_system_one_compat_cached(provider, "tokenrhythm_jev", decision_service=ctx.decision)
                )

                # Turn 2: cached compat mode skips failing native call -> ONLY 1 HTTP call total!
                res2 = await client.classify_turn_completeness({"scope_kind": "private", "user_text": "顺便买杯热茶"})
                self.assertEqual(res2, "complete")
                self.assertEqual(
                    client.last_trace["request"].get("compat_fallback"),
                    "system_one_float32_softmax_cached",
                )
                self.assertEqual(len(native_attempts), 1)
                self.assertEqual(len(http_calls), 3)
            finally:
                await provider.terminate()

        asyncio.run(_run())
        self.assertIs(SystemOneDecisionProvider.ask, original_cls_ask)
        self.assertEqual(http_calls[-1]["url"], "https://jev.example.com/v1/systemone")
        self.assertEqual(http_calls[-1]["auth"], "Bearer sk-jev-secret")
        self.assertEqual(http_calls[-1]["body"]["model"], "NeoHorse-Jev-4B")
        self.assertIn("turn_state", http_calls[-1]["body"]["questions"])

    def test_malformed_probabilities_and_upstream_errors_strictly_rejected(self):
        import httpx

        http_calls = []
        mode = {"response": None}

        def _handler(request):
            http_calls.append(request)
            return mode["response"]

        provider = self._build_unpatched_provider(_handler)

        # 1) Sum = 0.5, negative probabilities, NaN, and non-float32 errors must NOT trigger fallback
        for bad_probs in (
            {"complete": 0.3, "unfinished": 0.2, "uncertain": 0.0},
            {"complete": 1.1, "unfinished": -0.1, "uncertain": 0.0},
            {"complete": float("nan"), "unfinished": 0.5, "uncertain": 0.5},
        ):
            bad_doc = {"choice": "complete", "probabilities": bad_probs, "confidence": 0.5}
            err = ValueError(
                f"System One endpoint returned an invalid choice answer for turn_state: "
                f"{json.dumps(bad_doc, allow_nan=True)}"
            )
            self.assertFalse(is_float32_softmax_validation_error(err, provider))

            async def _bad_ask(questions, state, *, provider_id=None, _e=err, **kwargs):
                raise _e

            ctx = _fake_decision_context(
                supported=True,
                providers=[provider],
                default_id="tokenrhythm_jev",
                ask_impl=_bad_ask,
            )
            client = LayaDecisionClient(
                mode="astrbot",
                endpoint="",
                astrbot_context=ctx,
                astrbot_provider_id="tokenrhythm_jev",
            )
            with self.assertRaises(LayaClientError) as exc_ctx:
                asyncio.run(client.classify_turn_completeness({"scope_kind": "private", "user_text": "hi"}))
            self.assertEqual(exc_ctx.exception.code, "laya_astrbot_provider_error")
            self.assertEqual(len(http_calls), 0)
            self.assertFalse(is_system_one_compat_cached(provider, "tokenrhythm_jev", decision_service=ctx.decision))

        # 2) Direct validator strictly rejects malformed sums/NaN/negatives and accepts float32 score sums
        q_choice = {"turn_state": {"type": "choice", "criteria": {"complete": "a", "incomplete": "b"}}}
        with self.assertRaises(LayaClientError):
            validate_system_one_answers(
                {"answers": {"turn_state": {"choice": "complete", "probabilities": {"complete": 0.3, "incomplete": 0.2}, "confidence": 0.3}}},
                q_choice,
            )
        with self.assertRaises(LayaClientError):
            validate_system_one_answers(
                {"answers": {"turn_state": {"choice": "complete", "probabilities": {"complete": 1.1, "incomplete": -0.1}, "confidence": 0.9}}},
                q_choice,
            )
        with self.assertRaises(LayaClientError):
            validate_system_one_answers(
                {"answers": {"turn_state": {"choice": "complete", "probabilities": {"complete": float("nan"), "incomplete": 0.5}, "confidence": 0.5}}},
                q_choice,
            )
        score_ok = validate_system_one_answers(
            {
                "answers": {
                    "urgency": {
                        "score": 1.0,
                        "probabilities": {"0": 0.24999999, "1": 0.75},
                        "confidence": 0.75,
                        "legend": {"0": "low", "1": "high"},
                    }
                }
            },
            {"urgency": {"type": "score", "criteria": ["low", "high"]}},
        )
        self.assertAlmostEqual(score_ok["answers"]["urgency"]["score"], 1.0)

        # 3) Real 401/500 errors during compat fallback are never swallowed
        float32_err = ValueError(
            'System One endpoint returned an invalid choice answer for turn_state: '
            '{"choice": "complete", "probabilities": {"complete": 0.7650908827781677, '
            '"unfinished": 0.15275856852531433, "uncertain": 0.08215053379}, "confidence": 0.7650908827781677}'
        )

        async def _raise_float32(questions, state, *, provider_id=None, **kwargs):
            raise float32_err

        ctx_err = _fake_decision_context(
            supported=True,
            providers=[provider],
            default_id="tokenrhythm_jev",
            ask_impl=_raise_float32,
        )
        client_err = LayaDecisionClient(
            mode="astrbot",
            endpoint="",
            astrbot_context=ctx_err,
            astrbot_provider_id="tokenrhythm_jev",
        )

        async def _run_status_checks():
            try:
                mode["response"] = httpx.Response(401, json={"error": "unauthorized"})
                with self.assertRaises(LayaClientError) as e401:
                    await client_err.classify_turn_completeness({"scope_kind": "private", "user_text": "hi"})
                self.assertEqual(e401.exception.code, "laya_auth_failed")
                self.assertFalse(is_system_one_compat_cached(provider, "tokenrhythm_jev", decision_service=ctx_err.decision))

                mode["response"] = httpx.Response(503, json={"error": "unavailable"})
                with self.assertRaises(LayaClientError) as e503:
                    await client_err.classify_turn_completeness({"scope_kind": "private", "user_text": "hi"})
                self.assertEqual(e503.exception.code, "laya_http_error")
                self.assertFalse(is_system_one_compat_cached(provider, "tokenrhythm_jev", decision_service=ctx_err.decision))
            finally:
                await provider.terminate()

        asyncio.run(_run_status_checks())

    def test_provider_config_change_resets_cached_compat_flag(self):
        import httpx

        float32_body = {
            "answers": {
                "turn_state": {
                    "choice": "complete",
                    "probabilities": {
                        "complete": 0.7650908827781677,
                        "unfinished": 0.15275856852531433,
                        "uncertain": 0.08215053379,
                    },
                    "confidence": 0.7650908827781677,
                }
            }
        }
        http_calls = []

        def _handler(request):
            http_calls.append(request)
            return httpx.Response(200, json=float32_body)

        provider = self._build_unpatched_provider(_handler)
        native_state = {"patched": False, "calls": 0}

        async def _ask(questions, state, *, provider_id=None, **kwargs):
            native_state["calls"] += 1
            if not native_state["patched"]:
                raise DecisionError(
                    'System One endpoint returned an invalid choice answer for turn_state: '
                    + json.dumps(float32_body["answers"]["turn_state"])
                )
            return {
                "turn_state": DecisionChoiceAnswer(
                    choice="unfinished",
                    confidence=0.9,
                    probability=0.9,
                    probabilities={"complete": 0.05, "unfinished": 0.9, "uncertain": 0.05},
                )
            }

        ctx = _fake_decision_context(
            supported=True,
            providers=[provider],
            default_id="tokenrhythm_jev",
            ask_impl=_ask,
        )
        client = LayaDecisionClient(
            mode="astrbot",
            endpoint="",
            astrbot_context=ctx,
            astrbot_provider_id="tokenrhythm_jev",
        )

        async def _run():
            try:
                res1 = await client.classify_turn_completeness({"scope_kind": "private", "user_text": "第一轮"})
                self.assertEqual(res1, "complete")
                self.assertEqual(native_state["calls"], 1)
                self.assertEqual(len(http_calls), 1)
                self.assertTrue(is_system_one_compat_cached(provider, "tokenrhythm_jev", decision_service=ctx.decision))

                # Mutating provider_config invalidates cached compat flag cleanly
                provider.provider_config["model"] = "NeoHorse-Jev-4B-v2"
                self.assertFalse(is_system_one_compat_cached(provider, "tokenrhythm_jev", decision_service=ctx.decision))

                # Next turn tries native ask() first again; once native succeeds, 0 fallback HTTP calls happen
                native_state["patched"] = True
                res2 = await client.classify_turn_completeness({"scope_kind": "private", "user_text": "配置已更新"})
                self.assertEqual(res2, "unfinished")
                self.assertEqual(native_state["calls"], 2)
                self.assertEqual(len(http_calls), 1)
            finally:
                await provider.terminate()

        asyncio.run(_run())

    def test_real_system_one_decision_provider_end_to_end_recovers_float32_softmax(self):
        import httpx

        float32_body = {
            "answers": {
                "turn_state": {
                    "choice": "complete",
                    "probabilities": {
                        "complete": 0.7650908827781677,
                        "unfinished": 0.15275856852531433,
                        "uncertain": 0.08215053379,
                    },
                    "confidence": 0.7650908827781677,
                }
            }
        }
        http_calls = []

        def _handler(request):
            http_calls.append(request)
            return httpx.Response(200, json=float32_body)

        provider = self._build_unpatched_provider(_handler)

        async def _real_provider_ask(questions, state, *, provider_id=None, **kwargs):
            return await provider.ask(questions, state)

        ctx = _fake_decision_context(
            supported=True,
            providers=[provider],
            default_id="tokenrhythm_jev",
            ask_impl=_real_provider_ask,
        )
        client = LayaDecisionClient(
            mode="astrbot",
            endpoint="",
            astrbot_context=ctx,
            astrbot_provider_id="tokenrhythm_jev",
        )

        async def _run():
            try:
                # Works identically on both unpatched AstrBot v4.29.4/v4.30.0 (fallback+cache)
                # and future patched AstrBot (native directly): Turn 2 always costs exactly 1 HTTP call!
                res1 = await client.classify_turn_completeness({"scope_kind": "private", "user_text": "晚安呀"})
                self.assertEqual(res1, "complete")
                calls_after_turn_1 = len(http_calls)
                self.assertIn(calls_after_turn_1, (1, 2))

                res2 = await client.classify_turn_completeness({"scope_kind": "private", "user_text": "明天见"})
                self.assertEqual(res2, "complete")
                self.assertEqual(len(http_calls), calls_after_turn_1 + 1)
            finally:
                await provider.terminate()

        asyncio.run(_run())


class ImageMaskEditBackendTests(unittest.TestCase):
    def test_online_backend_mask_edit_capability_and_config_flag(self):
        gpt_img = OnlineImageBackend({
            "id": "ep-gpt",
            "platform": "openai",
            "base_url": "https://api.openai.com/v1",
            "api_key": "sk-test",
            "model": "gpt-image-1",
            "enabled": True,
            "width": 1024,
            "height": 1024,
            "max_reference_images": 4,
        })
        self.assertIn("mask_edit", gpt_img.operations)

        dalle2 = OnlineImageBackend({
            "id": "ep-d2",
            "platform": "openai",
            "base_url": "https://api.openai.com/v1",
            "api_key": "sk-test",
            "model": "dall-e-2",
            "enabled": True,
            "width": 1024,
            "height": 1024,
            "max_reference_images": 1,
        })
        self.assertIn("mask_edit", dalle2.operations)

        dalle3 = OnlineImageBackend({
            "id": "ep-d3",
            "platform": "openai",
            "base_url": "https://api.openai.com/v1",
            "api_key": "sk-test",
            "model": "dall-e-3",
            "enabled": True,
            "width": 1024,
            "height": 1024,
            "max_reference_images": 1,
        })
        self.assertNotIn("mask_edit", dalle3.operations)

        no_ref = OnlineImageBackend({
            "id": "ep-noref",
            "platform": "openai",
            "base_url": "https://api.openai.com/v1",
            "api_key": "sk-test",
            "model": "gpt-image-1",
            "enabled": True,
            "width": 1024,
            "height": 1024,
            "max_reference_images": 0,
        })
        self.assertNotIn("mask_edit", no_ref.operations)

        custom_without_flag = OnlineImageBackend({
            "id": "ep-custom",
            "platform": "openai",
            "base_url": "https://relay.example.com/v1",
            "api_key": "sk-test",
            "model": "flux-edit",
            "enabled": True,
            "width": 1024,
            "height": 1024,
            "max_reference_images": 2,
        })
        self.assertNotIn("mask_edit", custom_without_flag.operations)

        custom_with_flag = OnlineImageBackend({
            "id": "ep-custom2",
            "platform": "openai",
            "base_url": "https://relay.example.com/v1",
            "api_key": "sk-test",
            "model": "flux-edit",
            "enabled": True,
            "width": 1024,
            "height": 1024,
            "max_reference_images": 2,
            "supports_mask_edit": True,
        })
        self.assertIn("mask_edit", custom_with_flag.operations)

        minimax_with_flag = OnlineImageBackend({
            "id": "ep-mm",
            "platform": "minimax",
            "base_url": "https://api.minimax.chat/v1",
            "api_key": "mk-test",
            "model": "image-01",
            "enabled": True,
            "width": 1024,
            "height": 1024,
            "max_reference_images": 2,
            "supports_mask_edit": True,
        })
        self.assertNotIn("mask_edit", minimax_with_flag.operations)

        # Output configuration persists supports_mask_edit boolean
        class _FakeConfig(dict):
            def save_config(self):
                pass

        with tempfile.TemporaryDirectory() as tmp:
            fake_provider = SimpleNamespace(
                owner=SimpleNamespace(backend=None, _tasks={}),
                task_timeout_seconds=lambda: 180,
                wait_budget_seconds=180,
                _closed=False,
            )
            plugin = SimpleNamespace(
                config=_FakeConfig(),
                context=None,
                data_dir=Path(tmp),
                _native_v2_provider=fake_provider,
            )
            current = image_public_configuration(plugin)
            ep = {
                "id": "openai-mask",
                "name": "OpenAI Mask",
                "platform": "openai",
                "base_url": "https://api.openai.com/v1",
                "api_key": "sk-test",
                "model": "flux-custom",
                "enabled": True,
                "width": 1024,
                "height": 1024,
                "supports_mask_edit": True,
            }
            updated = image_save_configuration(plugin, current["revision"], {"endpoints": [ep]})
            saved_ep = next(item for item in updated["settings"]["endpoints"] if item["id"] == "openai-mask")
            self.assertIs(saved_ep["supports_mask_edit"], True)

    def test_openai_mask_png_inverts_grayscale_to_rgba_alpha_and_posts_multipart(self):
        source = _png_bytes(4, 4, (80, 90, 100, 255), "RGBA")
        # V2 mask: left half white (255 = edit), right half black (0 = keep)
        mask_img = Image.new("L", (4, 4), 0)
        for y in range(4):
            for x in range(2):
                mask_img.putpixel((x, y), 255)
        buf = io.BytesIO()
        mask_img.save(buf, format="PNG")
        mask_bytes = buf.getvalue()

        source_png, openai_mask = _openai_mask_png_bytes(source, mask_bytes)
        self.assertTrue(source_png.startswith(b"\x89PNG"))
        decoded = Image.open(io.BytesIO(openai_mask))
        self.assertEqual(decoded.mode, "RGBA")
        self.assertEqual(decoded.size, (4, 4))
        # Left half (edit): alpha MUST be 0 (transparent for OpenAI /images/edits)
        self.assertEqual(decoded.getpixel((0, 0))[3], 0)
        self.assertEqual(decoded.getpixel((1, 3))[3], 0)
        # Right half (keep): alpha MUST be 255 (opaque)
        self.assertEqual(decoded.getpixel((2, 0))[3], 255)
        self.assertEqual(decoded.getpixel((3, 3))[3], 255)

        # Verify OnlineImageBackend.execute("mask_edit") calls /images/edits with image + mask multipart
        backend = OnlineImageBackend({
            "id": "ep-gpt",
            "platform": "openai",
            "base_url": "https://api.openai.com/v1",
            "api_key": "sk-test",
            "model": "gpt-image-1",
            "enabled": True,
            "width": 1024,
            "height": 1024,
            "max_reference_images": 4,
        })

        captured = {}
        import base64

        out_png = _png_bytes(4, 4, (200, 100, 50, 255), "RGBA")
        response_bytes = json.dumps({"data": [{"b64_json": base64.b64encode(out_png).decode("ascii")}]}).encode("utf-8")

        class _FakeContent:
            def __init__(self, payload: bytes):
                self._payload = payload

            async def iter_chunked(self, _size):
                yield self._payload

        class _FakeResponse:
            status = 200
            headers = {"content-type": "application/json"}
            content = _FakeContent(response_bytes)

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def read(self):
                return response_bytes

        class _FakeSession:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            def post(self, url, *, headers=None, allow_redirects=False, data=None, json=None):
                captured["url"] = url
                captured["data"] = data
                captured["json"] = json
                return _FakeResponse()

        invocation = SimpleNamespace(
            operation="mask_edit",
            prompt="replace hair with blue ribbon",
            negative_prompt="",
            parameters={},
            outfit_prompt_receipt=lambda prompt, neg="": {"prompt": prompt},
        )
        refs = (
            SimpleNamespace(role="edit_source", data=source),
            SimpleNamespace(role="edit_mask", data=mask_bytes),
        )
        with patch("astrbot_host.native_extensions.image_native.output_routing.aiohttp.ClientSession", _FakeSession):
            result = asyncio.run(backend.execute(invocation, refs, lambda: None))
        self.assertEqual(captured["url"], "https://api.openai.com/v1/images/edits")
        field_names = [entry[0]["name"] for entry in captured["data"]._fields]
        self.assertIn("image", field_names)
        self.assertIn("mask", field_names)
        self.assertEqual(result.images, (out_png,))

        # Missing mask reference raises NativeImageError
        with self.assertRaises(NativeImageError):
            asyncio.run(backend.execute(invocation, (SimpleNamespace(role="edit_source", data=source),), lambda: None))

    def test_nai_backend_supports_mask_edit_and_infill_alias(self):
        def _ctx_with_ops(ops):
            ext_api = SimpleNamespace(
                status=lambda: {"call_mode": "novelai", "operations": list(ops)},
                capability_status=lambda _backend: {"available": True, "operations": list(ops)},
                generate_for_companion=lambda **kwargs: None,
            )
            star = SimpleNamespace(
                name="astrbot_plugin_nai_image",
                activated=True,
                star_cls=SimpleNamespace(extension_api=ext_api),
            )
            return SimpleNamespace(get_registered_star=lambda name: star if name == "astrbot_plugin_nai_image" else None)

        with tempfile.TemporaryDirectory() as tmp:
            nai_dir = Path(tmp) / "nai"
            b1 = NAIImageBackend(_ctx_with_ops(["generate", "edit", "mask_edit"]), nai_dir)
            self.assertEqual(b1.operations, ("generate", "edit", "mask_edit"))

            b2 = NAIImageBackend(_ctx_with_ops(["generate", "edit", "infill"]), nai_dir)
            self.assertIn("mask_edit", b2.operations)
            self.assertEqual(b2.operations, ("generate", "edit", "mask_edit"))

            b3 = NAIImageBackend(_ctx_with_ops(["generate", "edit"]), nai_dir)
            self.assertEqual(b3.operations, ("generate", "edit"))


class ModelCenterBadgesAndStaleProviderTests(unittest.TestCase):
    def _make_stale_fixture(self, tmp: Path):
        runtime = StorageRuntime.open(data_root=tmp, installation_id="inst-stale")
        role_ref = SubjectRef("inst-stale", SubjectKind.BOT, "bot-role-1")
        scope_ref = ScopeRef("inst-stale", "qq", ScopeKind.PRIVATE, "priv-1")
        t_inst = ConfigTarget("inst-stale", ConfigLayer.INSTALLATION)
        t_role = ConfigTarget("inst-stale", ConfigLayer.ROLE, role_ref)
        t_win = ConfigTarget("inst-stale", ConfigLayer.WINDOW, role_ref, scope_ref)
        ts = encode_timestamp(datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc))

        with runtime.transaction() as conn:
            for target in (t_inst, t_role, t_win):
                conn.execute(
                    "INSERT INTO configuration_targets(target_key, target_json, revision, updated_at) VALUES (?, ?, 1, ?)",
                    (target.key, canonical_encode(target.document()), ts),
                )
            rows = [
                (t_inst.key, "model.conversation.reply.provider", canonical_encode("old-gpt")),
                (t_role.key, "model.memory.synthesis.fallback", canonical_encode("old-gpt,live-a")),
                (
                    t_role.key,
                    "model.conversation.reply.replacement_rules",
                    canonical_encode(json.dumps([{"id": "night", "provider_id": "old-gpt", "keywords": ["hi"]}])),
                ),
                (t_win.key, "conversation.image_review.review_provider", canonical_encode("astrbot_first")),
                (t_win.key, "conversation.image_review.review_dual_provider", canonical_encode("old-gpt")),
            ]
            for tk, fid, val in rows:
                conn.execute(
                    "INSERT INTO configuration_values(target_key, field_id, value_json, revision) VALUES (?, ?, ?, 1)",
                    (tk, fid, val),
                )

        # 4. semantic-catalog.sqlite3
        sem = SemanticStore(tmp)
        with sem.db() as conn:
            conn.execute(
                "UPDATE settings SET revision = 2, payload = ?, explicit = ? WHERE id = 1",
                (
                    canonical_encode({
                        "analysis_provider": "old-gpt",
                        "vision_review_provider": "old-gpt",
                        "vision_review_fallback_provider": "live-b",
                    }),
                    canonical_encode(["analysis_provider", "vision_review_provider", "vision_review_fallback_provider"]),
                ),
            )

        # 6. extensions configs (together nested, reality flat, game nested)
        ext_root = tmp / "extensions"
        (ext_root / "together").mkdir(parents=True, exist_ok=True)
        (ext_root / "together" / "config.json").write_text(
            json.dumps({
                "conversation": {
                    "chat_provider_id": "old-gpt",
                    "vision_provider_id": "old-gpt",
                }
            }),
            encoding="utf-8",
        )
        (ext_root / "reality").mkdir(parents=True, exist_ok=True)
        (ext_root / "reality" / "config.json").write_text(
            json.dumps({"vision_provider_id": "old-gpt"}),
            encoding="utf-8",
        )
        (ext_root / "game").mkdir(parents=True, exist_ok=True)
        (ext_root / "game" / "config.json").write_text(
            json.dumps({"draw_guess": {"vision_provider_id": "old-gpt"}}),
            encoding="utf-8",
        )

        # Live extensions + real RoomSession with NativeRoomBinding
        room_active = RoomSession(
            room_id="r-1",
            ticket_token="tk-1",
            mode="call",
            user_id="u-1",
            websocket=None,
            native_v2=NativeRoomBinding(
                scope_key="sk-1",
                bot_id="b-1",
                account_id="acc-1",
                persona_id="p-1",
                prompt="hello",
                model_provider_id="old-gpt",
            ),
        )
        room_detached = RoomSession(
            room_id="r-2",
            ticket_token="tk-2",
            mode="watch",
            user_id="u-1",
            websocket=None,
            native_v2=NativeRoomBinding(
                scope_key="sk-2",
                bot_id="b-1",
                account_id="acc-1",
                persona_id="p-1",
                prompt="hello",
                model_provider_id="old-gpt",
            ),
        )
        together_svc = SimpleNamespace(
            config={"conversation": {"chat_provider_id": "old-gpt", "vision_provider_id": "old-gpt"}},
            chat_provider_id="old-gpt",
            vision_provider_id="old-gpt",
            rooms={"r-1": room_active},
            detached_rooms={"tok-2": room_detached},
        )
        reality_svc = SimpleNamespace(
            config={"vision_provider_id": "old-gpt"},
            plugin_vision_provider_id="old-gpt",
        )
        game_svc = SimpleNamespace(
            config={"draw_guess": {"vision_provider_id": "old-gpt"}},
            draw_guess_vision_provider_id="old-gpt",
        )
        services = {"together": together_svc, "reality": reality_svc, "game": game_svc}
        native_extensions = SimpleNamespace(service=lambda name: services.get(name))

        # 5. Global defaults & 7. AstrBot main config
        plugin_config = {
            "model": {
                "provider_id": "old-gpt",
                "fallback_provider_id": "live-b",
                "fallback_provider_ids": ["old-gpt", "live-b"],
            }
        }
        astrbot_main_cfg = {
            "provider_settings": {
                "default_image_caption_provider_id": "old-gpt",
            },
            "agent_runner": {
                "config": {
                    "model": {
                        "fallback_provider_ids": ["old-gpt", "live-a"],
                    }
                }
            },
        }

        get_by_id_calls = []

        def _forbidden_get_by_id(pid):
            get_by_id_calls.append(pid)
            raise AssertionError("stale_model_service must NEVER call context.get_provider_by_id")

        live_providers = [
            SimpleNamespace(id="live-a", text_chat=lambda *a, **kw: None, meta=lambda: SimpleNamespace(id="live-a")),
            SimpleNamespace(id="live-b", text_chat=lambda *a, **kw: None, meta=lambda: SimpleNamespace(id="live-b")),
        ]
        context = SimpleNamespace(
            get_all_providers=lambda: list(live_providers),
            get_provider_by_id=_forbidden_get_by_id,
            get_config=lambda: astrbot_main_cfg,
        )
        saved_configs = []

        def _save_plugin_config(cfg):
            saved_configs.append(cfg)
            plugin_config.clear()
            plugin_config.update(cfg)

        controller = SimpleNamespace(
            context=context,
            config=plugin_config,
            save_plugin_config=_save_plugin_config,
            refresh_settings=lambda: None,
            native_extensions=native_extensions,
            data_root=tmp,
            runtime=runtime,
            session=None,
            last_session=None,
        )
        return runtime, controller, get_by_id_calls, astrbot_main_cfg, services, (t_inst, t_role, t_win)

    def test_stale_scanner_and_atomic_replacer_cover_all_seven_locations(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime, controller, get_by_id_calls, astrbot_main_cfg, services, targets = self._make_stale_fixture(root)
            try:
                self.assertEqual(live_text_provider_ids(controller), ["live-a", "live-b"])
                report = scan_stale_providers(controller, runtime)
                self.assertEqual(get_by_id_calls, [])
                self.assertEqual(report["live_providers"], ["live-a", "live-b"])
                self.assertEqual(report["stale_provider_ids"], ["astrbot_first", "old-gpt"])

                scopes_found = {item["scope"] for item in report["items"]}
                self.assertEqual(
                    scopes_found,
                    {
                        "model_tasks",
                        "replacement_rules",
                        "image_review",
                        "semantic_catalog",
                        "global_defaults",
                        "together",
                        "reality",
                        "game",
                    },
                )
                # Read-only AstrBot advisories detected
                adv_paths = {adv["path"] for adv in report["astrbot_advisories"]}
                self.assertEqual(
                    adv_paths,
                    {
                        "provider_settings.default_image_caption_provider_id",
                        "agent_runner.config.model.fallback_provider_ids",
                    },
                )
                self.assertTrue(all(adv["read_only"] for adv in report["astrbot_advisories"]))

                # Target validation rejects unloaded provider
                with self.assertRaises(TaskError) as err_ctx:
                    replace_stale_provider(
                        controller,
                        runtime,
                        from_provider_id="old-gpt",
                        to_provider_id="ghost-model",
                    )
                self.assertEqual(err_ctx.exception.code, "stale_replace_target_unavailable")

                # Scoped replace touches ONLY semantic_catalog
                sem_res = replace_stale_provider(
                    controller,
                    runtime,
                    from_provider_id="old-gpt",
                    to_provider_id="live-a",
                    scopes=["semantic_catalog"],
                )
                self.assertEqual(sem_res["replaced_count"], 2)
                self.assertTrue(all(d["scope"] == "semantic_catalog" for d in sem_res["details"]))
                # Verify semantic catalog revision bumped
                conn = sqlite3.connect(str(root / "semantic-catalog.sqlite3"))
                try:
                    rev, payload_raw = conn.execute("SELECT revision, payload FROM settings WHERE id=1").fetchone()
                    self.assertEqual(rev, 3)
                    payload = json.loads(payload_raw)
                    self.assertEqual(payload["analysis_provider"], "live-a")
                    self.assertEqual(payload["vision_review_provider"], "live-a")
                finally:
                    conn.close()

                # Full replace updates all remaining old-gpt references across all writable layers
                full_res = replace_stale_provider(
                    controller,
                    runtime,
                    from_provider_id="old-gpt",
                    to_provider_id="live-a",
                )
                self.assertGreaterEqual(full_res["replaced_count"], 10)
                self.assertEqual(full_res["remaining_stale_provider_ids"], ["astrbot_first"])

                # Verify SQLite configuration_targets revision bumped and values updated
                t_inst, t_role, t_win = targets
                self.assertEqual(
                    runtime.read_one("SELECT revision FROM configuration_targets WHERE target_key=?", (t_inst.key,))["revision"],
                    2,
                )
                fallback_val = json.loads(
                    runtime.read_one(
                        "SELECT value_json FROM configuration_values WHERE target_key=? AND field_id=?",
                        (t_role.key, "model.memory.synthesis.fallback"),
                    )["value_json"]
                )
                self.assertEqual(fallback_val, "live-a")

                rules_val = json.loads(
                    json.loads(
                        runtime.read_one(
                            "SELECT value_json FROM configuration_values WHERE target_key=? AND field_id=?",
                            (t_role.key, "model.conversation.reply.replacement_rules"),
                        )["value_json"]
                    )
                )
                self.assertEqual(rules_val[0]["provider_id"], "live-a")

                # Verify global defaults + extensions + live rooms (RoomSession.native_v2) updated
                # Primary/fallback collision dedup strips "live-a" from fallback_provider_ids and syncs legacy fallback_provider_id
                self.assertEqual(controller.config["model"]["provider_id"], "live-a")
                self.assertEqual(controller.config["model"]["fallback_provider_ids"], ["live-b"])
                self.assertEqual(controller.config["model"]["fallback_provider_id"], "live-b")
                self.assertEqual(services["together"].chat_provider_id, "live-a")
                self.assertEqual(services["together"].rooms["r-1"].native_v2.model_provider_id, "live-a")
                self.assertEqual(services["together"].detached_rooms["tok-2"].native_v2.model_provider_id, "live-a")
                self.assertEqual(services["reality"].plugin_vision_provider_id, "live-a")
                self.assertEqual(services["game"].draw_guess_vision_provider_id, "live-a")

                # Verify AstrBot main config was NEVER mutated
                self.assertEqual(astrbot_main_cfg["provider_settings"]["default_image_caption_provider_id"], "old-gpt")
                self.assertEqual(astrbot_main_cfg["agent_runner"]["config"]["model"]["fallback_provider_ids"], ["old-gpt", "live-a"])

                # Clear invalid legacy 'astrbot_first' with empty string
                clear_res = replace_stale_provider(
                    controller,
                    runtime,
                    from_provider_id="astrbot_first",
                    to_provider_id="",
                    scopes=["image_review"],
                )
                self.assertEqual(clear_res["replaced_count"], 1)
                self.assertEqual(clear_res["remaining_stale"], [])
                self.assertEqual(len(clear_res["astrbot_advisories"]), 2)
                self.assertEqual(get_by_id_calls, [])
            finally:
                runtime.close()

    def test_tab_badges_states_and_model_api_route_aliases(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            laya_store = LayaSettingsStore(root)
            ctx = _fake_decision_context(supported=True, default_id="dec-default")
            controller = SimpleNamespace(
                context=ctx,
                data_root=root,
                native_extensions=None,
                session=None,
                last_session=None,
                runtime=None,
                _control_lock=asyncio.Lock(),
                _terminated=False,
                now=lambda: datetime.now(timezone.utc),
            )
            api = ModelWebAPI(controller)
            route_pairs = {(path, tuple(methods)) for path, _handler, methods, _doc in api.routes()}
            self.assertIn((MODEL_PREFIX + "/status", ("GET",)), route_pairs)
            self.assertIn((MODEL_PREFIX + "/stale-report", ("GET",)), route_pairs)
            self.assertIn((MODEL_PREFIX + "/replace-stale", ("POST",)), route_pairs)
            self.assertIn(("/astrbot_plugin_private_companion/models/replace-stale", ("POST",)), route_pairs)

            # 1. All-off baseline
            with (
                patch.object(api, "_voice_projection", return_value={"voice_enabled": False, "effective_voice_enabled": False, "providers": [], "languages": [], "channels": []}),
                patch.object(api, "_image_projection", return_value={"actions": [{"action": "generate", "enabled": False, "state": "disabled"}]}),
                patch.object(api, "_search_status", return_value={"deepseek_provider_id": "", "provider_available": True}),
            ):
                badges = api._tab_badges(None, None)
            self.assertEqual(set(badges.keys()), {"laya", "voice", "image", "search"})
            for name, badge in badges.items():
                self.assertEqual(set(badge.keys()), {"enabled", "healthy", "status", "label", "error_count"}, name)
                self.assertFalse(badge["enabled"], name)
                self.assertEqual(badge["status"], "off", name)
                self.assertEqual(badge["error_count"], 0, name)

            # 2. All-healthy (including Laya in AstrBot native mode)
            init = laya_store.read()
            laya_store.update(init["revision"], {"enabled": True, "mode": "astrbot", "astrbot_provider_id": "dec-default"})
            with (
                patch.object(api, "_voice_projection", return_value={
                    "voice_enabled": True,
                    "effective_voice_enabled": True,
                    "active_provider_id": "tts-1",
                    "providers": [{"id": "tts-1"}],
                    "languages": [{"k": "zh", "bind": "tts-1"}],
                    "channels": [],
                    "catalog_state": "ready",
                }),
                patch.object(api, "_image_projection", return_value={
                    "actions": [{"action": "generate", "enabled": True, "state": "ready"}],
                }),
                patch.object(api, "_search_status", return_value={
                    "deepseek_provider_id": "ds-main",
                    "provider_available": True,
                }),
            ):
                ok_badges = api._tab_badges(None, None)
            for name, badge in ok_badges.items():
                self.assertTrue(badge["enabled"], name)
                self.assertTrue(badge["healthy"], name)
                self.assertEqual(badge["status"], "ok", name)
                self.assertEqual(badge["error_count"], 0, name)

            # 3. All-degraded
            cur = laya_store.read()
            laya_store.update(cur["revision"], {"astrbot_provider_id": "missing-dec"})
            with (
                patch.object(api, "_voice_projection", return_value={
                    "voice_enabled": True,
                    "effective_voice_enabled": True,
                    "active_provider_id": "stale-tts",
                    "providers": [{"id": "tts-1"}],
                    "languages": [{"k": "zh", "bind": "stale-tts"}],
                    "channels": [],
                    "catalog_state": "ready",
                }),
                patch.object(api, "_image_projection", return_value={
                    "actions": [{"action": "generate", "enabled": True, "state": "unavailable"}],
                }),
                patch.object(api, "_search_status", return_value={
                    "deepseek_provider_id": "missing-ds",
                    "provider_available": False,
                }),
            ):
                deg_badges = api._tab_badges(None, None)
            for name, badge in deg_badges.items():
                self.assertTrue(badge["enabled"], name)
                self.assertFalse(badge["healthy"], name)
                self.assertEqual(badge["status"], "degraded", name)
                self.assertGreaterEqual(badge["error_count"], 1, name)

            # 4. Laya workers_ai mode reads api_key_set cleanly (degraded when unset, ok when set)
            cur = laya_store.read()
            laya_store.update(
                cur["revision"],
                {
                    "enabled": True,
                    "mode": "workers_ai",
                    "endpoint": "https://api.cloudflare.com/client/v4/accounts/acc-1/ai/run",
                },
            )
            with (
                patch.object(api, "_voice_projection", return_value={"voice_enabled": False, "effective_voice_enabled": False, "providers": [], "languages": [], "channels": []}),
                patch.object(api, "_image_projection", return_value={"actions": []}),
                patch.object(api, "_search_status", return_value={"deepseek_provider_id": "", "provider_available": True}),
            ):
                wai_missing = api._tab_badges(None, None)["laya"]
            self.assertTrue(wai_missing["enabled"])
            self.assertFalse(wai_missing["healthy"])
            self.assertEqual(wai_missing["status"], "degraded")
            self.assertEqual(wai_missing["error_count"], 1)

            cur = laya_store.read()
            laya_store.update(cur["revision"], {"api_key": "cf-token-value"})
            with (
                patch.object(api, "_voice_projection", return_value={"voice_enabled": False, "effective_voice_enabled": False, "providers": [], "languages": [], "channels": []}),
                patch.object(api, "_image_projection", return_value={"actions": []}),
                patch.object(api, "_search_status", return_value={"deepseek_provider_id": "", "provider_available": True}),
            ):
                wai_ok = api._tab_badges(None, None)["laya"]
            self.assertTrue(wai_ok["enabled"])
            self.assertTrue(wai_ok["healthy"])
            self.assertEqual(wai_ok["status"], "ok")
            self.assertEqual(wai_ok["error_count"], 0)

    def test_model_api_http_stale_report_replace_and_laya_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime, controller, _calls, _main_cfg, _svcs, _targets = self._make_stale_fixture(root)
            try:
                # Attach decision catalog and auth stub on controller
                dec_ctx = _fake_decision_context(supported=True, default_id="dec-default")
                controller.context.decision = dec_ctx.decision
                controller.context.provider_manager = dec_ctx.provider_manager
                controller._control_lock = asyncio.Lock()
                controller._terminated = False
                controller.now = lambda: datetime.now(timezone.utc)
                fake_session = SimpleNamespace(application=SimpleNamespace(runtime=runtime))
                controller.session = fake_session

                api = ModelWebAPI(controller)
                fake_auth = (fake_session, SimpleNamespace(actor_id="admin"), SimpleNamespace(), None)

                class _FakeRequest:
                    def __init__(self, body_obj=None, query=None):
                        self.username = "admin"
                        self.query = query or {}
                        self._raw = json.dumps(body_obj).encode("utf-8") if body_obj is not None else b""

                    async def body(self):
                        return self._raw

                async def _exercise():
                    # 1. GET /model/laya exposes astrbot_decision
                    with (
                        patch("astrbot_host.model_api.request", _FakeRequest()),
                        patch.object(api, "_authorized", return_value=fake_auth),
                    ):
                        laya_resp = await api.laya_status()
                    self.assertEqual(laya_resp["status"], "ok", laya_resp)
                    self.assertTrue(laya_resp["data"]["astrbot_decision"]["supported"])
                    self.assertEqual(laya_resp["data"]["astrbot_decision"]["default_provider_id"], "dec-default")

                    # 2. GET /model/stale-report returns stale items + advisories
                    with (
                        patch("astrbot_host.model_api.request", _FakeRequest()),
                        patch.object(api, "_authorized", return_value=fake_auth),
                    ):
                        rep = await api.stale_report()
                    self.assertEqual(rep["status"], "ok", rep)
                    self.assertIn("old-gpt", rep["data"]["stale_provider_ids"])
                    self.assertEqual(len(rep["data"]["astrbot_advisories"]), 2)

                    # 3. POST /model/replace-stale atomically replaces old-gpt -> live-a
                    req_body = {"from_provider_id": "old-gpt", "to_provider_id": "live-a"}
                    with (
                        patch("astrbot_host.model_api.request", _FakeRequest(req_body)),
                        patch.object(api, "_authorized", return_value=fake_auth),
                    ):
                        replaced = await api.replace_stale()
                    self.assertEqual(replaced["status"], "ok", replaced)
                    self.assertGreaterEqual(replaced["data"]["replaced_count"], 10)
                    self.assertEqual(replaced["data"]["remaining_stale_provider_ids"], ["astrbot_first"])
                    self.assertEqual(len(replaced["data"]["astrbot_advisories"]), 2)

                asyncio.run(_exercise())
            finally:
                runtime.close()


if __name__ == "__main__":
    unittest.main()
