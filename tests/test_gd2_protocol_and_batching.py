"""Comprehensive unit tests for Gemini Decision 2 protocol, shared-prefix batching,
direct no-proxy guard, remote timeout floor, uniform fallback wiring, and native noul port.
"""

from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch

from astrbot_host import astrbot_decision_compat, laya_client
from astrbot_host.laya_client import (
    AUTO_DEFAULT_MAX_BATCH_TOKENS,
    AUTO_DEFAULT_MAX_QUESTIONS,
    AUTO_GD2_MAX_BATCH_TOKENS,
    GEMINI_DECISION_AUTO_MAX_QUESTIONS,
    GEMINI_DECISION_SAFE_STATE_TOKENS,
    LayaDecisionClient,
    _GeminiDecisionTransport,
    _normalize_multimodal_images,
    close_laya_http_pool,
    estimate_chunk_batch_tokens,
    pack_question_chunks,
    reset_laya_adaptive_caps,
    reset_laya_circuit_breakers,
    reset_multimodal_capability_cache,
    resolve_chunking_limits,
)
from companion_v2.decision.client import (
    GEMINI_DECISION_MIN_TIMEOUT_SECONDS,
    LayaClientError,
    REMOTE_DECISION_MIN_TIMEOUT_SECONDS,
    remote_decision_timeout_floor,
    resolve_effective_timeout,
)
from companion_v2.decision.port import LayaDecisionPort
from companion_v2.decision.service import LayaDecisionService
from companion_v2.decision.store import MODE_MODELS, LayaSettingsStore, clear_laya_settings_cache

TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)
TINY_PNG_B64 = base64.b64encode(TINY_PNG).decode("ascii")
TINY_AUDIO_B64 = base64.b64encode(b"RIFF\x00\x00\x00\x00WAVE").decode("ascii")
TINY_VIDEO_B64 = base64.b64encode(b"\x00\x00\x00\x18ftypmp42").decode("ascii")
TINY_PDF_B64 = base64.b64encode(b"%PDF-1.4\n%%EOF").decode("ascii")


def _fake_http_response(payload: dict):
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self, _n: int = -1):
            return raw

    return _Resp()


def _make_questions(count: int) -> dict[str, dict]:
    return {
        f"q_{i}": {
            "type": "choice",
            "instructions": f"判断维度 #{i} 是否符合当前语境",
            "criteria": {"yes": f"满足 #{i}", "no": f"不满足 #{i}"},
        }
        for i in range(count)
    }


class GD2ProtocolAndMultimodalTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        reset_laya_circuit_breakers()
        reset_laya_adaptive_caps()
        reset_multimodal_capability_cache()
        clear_laya_settings_cache()

    def tearDown(self) -> None:
        reset_laya_circuit_breakers()
        reset_laya_adaptive_caps()
        reset_multimodal_capability_cache()
        clear_laya_settings_cache()

    def test_mode_model_default_is_gemini_decision_2(self) -> None:
        self.assertEqual(MODE_MODELS["gemini_decision"], "gemini-decision-2")

    def test_decision_input_content_wire_format_and_smart_resolutions(self) -> None:
        # Single non-sticker image defaults to "medium" (529 tok, crisp Chinese text).
        single = _normalize_multimodal_images([{"mime_type": "image/png", "data": TINY_PNG_B64}])
        self.assertEqual(
            single,
            [{"type": "image", "mime_type": "image/png", "data": TINY_PNG_B64, "resolution": "medium"}],
        )

        # Single sticker defaults to "low" (256 tok, fastest RTT).
        sticker = _normalize_multimodal_images([
            {"mime_type": "image/png", "data": TINY_PNG_B64, "is_sticker": True},
        ])
        self.assertEqual(sticker[0]["resolution"], "low")

        # Multi-image batch (>=2 images) defaults to "low" for all images.
        batch = _normalize_multimodal_images([
            f"data:image/png;base64,{TINY_PNG_B64}",
            {"inline_data": {"mime_type": "image/png", "data": TINY_PNG_B64}},
        ])
        self.assertEqual(len(batch), 2)
        self.assertEqual(batch[0]["type"], "image")
        self.assertEqual(batch[0]["resolution"], "low")
        self.assertEqual(batch[1]["type"], "image")
        self.assertEqual(batch[1]["resolution"], "low")

        # Explicit per-item or default_resolution overrides smart defaults.
        explicit = _normalize_multimodal_images(
            [{"mime_type": "image/png", "data": TINY_PNG_B64, "resolution": "high"}],
            default_resolution="low",
        )
        self.assertEqual(explicit[0]["resolution"], "high")
        via_default = _normalize_multimodal_images(
            [{"mime_type": "image/png", "data": TINY_PNG_B64}],
            default_resolution="low",
        )
        self.assertEqual(via_default[0]["resolution"], "low")

        # Audio / video / document / text blocks normalize cleanly to Interactions DecisionInputContent.
        mixed = _normalize_multimodal_images([
            {"type": "audio", "mime_type": "audio/wav", "data": TINY_AUDIO_B64},
            {"type": "video", "mime_type": "video/mp4", "data": TINY_VIDEO_B64, "resolution": "low"},
            {"type": "document", "mime_type": "application/pdf", "data": TINY_PDF_B64},
        ])
        self.assertEqual(mixed[0], {"type": "audio", "mime_type": "audio/wav", "data": TINY_AUDIO_B64})
        self.assertEqual(
            mixed[1],
            {"type": "video", "mime_type": "video/mp4", "data": TINY_VIDEO_B64, "resolution": "low"},
        )
        self.assertEqual(mixed[2], {"type": "document", "mime_type": "application/pdf", "data": TINY_PDF_B64})

        # Payload emits official [{"type": "text", "text": ...}, {"type": "image", ...}]
        transport = _GeminiDecisionTransport("gemini-decision-2", endpoint="https://relay.example/v1beta/decisions")
        payload = transport.payload(
            "state-text",
            {"ok": {"type": "noul", "instructions": "is ok?"}},
            images=[{"mime_type": "image/png", "data": TINY_PNG_B64}],
        )
        self.assertEqual(payload["input"][0], {"type": "text", "text": "state-text"})
        self.assertEqual(payload["input"][1]["type"], "image")
        self.assertEqual(payload["input"][1]["resolution"], "medium")
        self.assertNotIn("inline_data", payload["input"][1])

    async def test_gd2_multimodal_unsupported_error_caches_negative_capability(self) -> None:
        client = LayaDecisionClient(
            mode="gemini_decision",
            endpoint="https://text-only-gd2.example",
            api_key="synthetic-key",
        )
        self.assertTrue(client.supports_multimodal_images)

        async def _reject_images(_body, _headers, _timeout):
            raise LayaClientError("laya_http_error", "Laya HTTP 400：image not supported on this relay", http_status=400)

        with patch.object(client, "_post_httpx", side_effect=_reject_images):
            with self.assertRaises(LayaClientError) as ctx:
                await client.classify_questions(
                    "state",
                    {"fit": {"type": "noul", "instructions": "fits?"}},
                    images=[{"mime_type": "image/png", "data": TINY_PNG_B64}],
                )
        self.assertEqual(ctx.exception.code, "laya_multimodal_unsupported")
        self.assertFalse(client.supports_multimodal_images)
        self.assertTrue(client.multimodal_image_capabilities["negative_cached"])

    def test_noul_calibration_and_score_255_levels_and_spread_aware_confidence(self) -> None:
        transport = _GeminiDecisionTransport("gemini-decision-2", endpoint="https://relay.example/v1beta/decisions")

        # Normalize both true/false and true_description/false_description cleanly.
        p1 = transport.payload(
            "s",
            {
                "b1": {"type": "noul", "instructions": "q1", "criteria": {"true": "是", "false": "否"}},
                "b2": {
                    "type": "noul",
                    "instructions": "q2",
                    "criteria": {"true_description": "肯定", "false_description": "否定"},
                },
                "rating": {
                    "type": "score",
                    "instructions": "rate 1..15",
                    "criteria": [f"L{i}" for i in range(1, 16)],
                },
                "max_rating": {
                    "type": "score",
                    "instructions": "rate 1..255",
                    "criteria": [f"S{i}" for i in range(1, 256)],
                },
            },
        )
        self.assertEqual(
            p1["questions"]["b1"]["criteria"],
            {"true_description": "是", "false_description": "否"},
        )
        self.assertEqual(
            p1["questions"]["b2"]["criteria"],
            {"true_description": "肯定", "false_description": "否定"},
        )
        self.assertEqual(len(p1["questions"]["rating"]["criteria"]), 15)
        self.assertEqual(len(p1["questions"]["max_rating"]["criteria"]), 255)

        # >255 levels rejected.
        with self.assertRaises(LayaClientError):
            transport.payload(
                "s",
                {"too_many": {"type": "score", "instructions": "x", "criteria": [f"L{i}" for i in range(256)]}},
            )

        # Infer noul from `"noul" in ans` even when `questions` & `"type"` are omitted;
        # preserve full [0.0, 1.0] extreme calibration & GD2 spread-aware score confidence!
        raw_doc = json.dumps({
            "answers": {
                "extreme_false": {"noul": 0.0001},
                "extreme_true": {"noul": 0.9999},
                "zero_exact": {"noul": 0.0},
                "one_exact": {"noul": 1.0},
                "bimodal_score": {
                    "score": 3.0,
                    "probabilities": {"1": 0.5, "2": 0.0, "3": 0.0, "4": 0.0, "5": 0.5},
                    "confidence": 0.31,
                },
                "tight_score": {
                    "score": 3.5,
                    "probabilities": {"1": 0.0, "2": 0.0, "3": 0.5, "4": 0.5, "5": 0.0},
                    "confidence": 0.91,
                },
            }
        })
        parsed = transport.document(raw_doc)
        self.assertFalse(parsed["answers"]["extreme_false"]["value"])
        self.assertAlmostEqual(parsed["answers"]["extreme_false"]["probability"], 0.0001, places=6)
        self.assertAlmostEqual(parsed["answers"]["extreme_false"]["answer_confidence"], 0.9999, places=6)
        self.assertTrue(parsed["answers"]["extreme_true"]["value"])
        self.assertAlmostEqual(parsed["answers"]["extreme_true"]["probability"], 0.9999, places=6)
        self.assertFalse(parsed["answers"]["zero_exact"]["value"])
        self.assertEqual(parsed["answers"]["zero_exact"]["probability"], 0.0)
        self.assertTrue(parsed["answers"]["one_exact"]["value"])
        self.assertEqual(parsed["answers"]["one_exact"]["probability"], 1.0)
        # Spread-aware confidence preserved verbatim (not overwritten by max(probs)=0.5).
        self.assertAlmostEqual(parsed["answers"]["bimodal_score"]["answer_confidence"], 0.31, places=4)
        self.assertAlmostEqual(parsed["answers"]["tight_score"]["answer_confidence"], 0.91, places=4)


class GD2SharedPrefixBatchingAndProxyTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        reset_laya_circuit_breakers()
        reset_laya_adaptive_caps()

    def tearDown(self) -> None:
        reset_laya_circuit_breakers()
        reset_laya_adaptive_caps()
        asyncio.run(close_laya_http_pool())

    def test_shared_prefix_accounting_and_128_auto_chunking(self) -> None:
        # Auto mode for gemini_decision defaults to 128 questions & 64K shared-prefix batch ceiling.
        self.assertEqual(
            resolve_chunking_limits(mode="gemini_decision"),
            (GEMINI_DECISION_AUTO_MAX_QUESTIONS, AUTO_GD2_MAX_BATCH_TOKENS),
        )
        # Legacy default stays 16 / 24_000.
        self.assertEqual(
            resolve_chunking_limits(),
            (AUTO_DEFAULT_MAX_QUESTIONS, AUTO_DEFAULT_MAX_BATCH_TOKENS),
        )
        # Multimodal AstrBot provider lifts auto cap to 128 / 64K.
        self.assertEqual(
            resolve_chunking_limits(supports_multimodal=True),
            (GEMINI_DECISION_AUTO_MAX_QUESTIONS, AUTO_GD2_MAX_BATCH_TOKENS),
        )

        # Shared-prefix token estimate charges state ONCE instead of N * state.
        big_state = json.dumps({"history": ["这是一段长对话历史用于验证共享前缀计费" * 10] * 12}, ensure_ascii=False)
        qs24 = _make_questions(24)
        shared_est = estimate_chunk_batch_tokens(big_state, qs24)
        legacy_est = estimate_chunk_batch_tokens(big_state, qs24, shared_prefix=False)
        self.assertLess(shared_est * 3, legacy_est)

        # 24+ heads with explicit 24K batch token cap STILL fit in 1 single chunk under shared_prefix=True!
        chunks_24 = pack_question_chunks(
            big_state,
            qs24,
            max_questions=128,
            max_batch_tokens=24_000,
            shared_prefix=True,
        )
        self.assertEqual(len(chunks_24), 1)
        self.assertEqual(len(chunks_24[0]), 24)

        # 129 heads pack into exactly 2 chunks (128 + 1).
        qs129 = _make_questions(129)
        chunks_129 = pack_question_chunks(
            big_state,
            qs129,
            max_questions=128,
            max_batch_tokens=None,
            shared_prefix=True,
        )
        self.assertEqual([len(c) for c in chunks_129], [128, 1])

    async def test_gd2_fires_32_heads_in_1_http_call_and_accepts_large_state(self) -> None:
        calls: list[int] = []
        seen_state_lens: list[int] = []

        def fake_urlopen(request, timeout=None):
            body = json.loads(request.data.decode("utf-8"))
            calls.append(len(body["questions"]))
            seen_state_lens.append(len(body["input"]))
            return _fake_http_response({
                "answers": {
                    k: {"type": "choice", "choice": "yes", "probabilities": {"yes": 0.9, "no": 0.1}}
                    for k in body["questions"]
                }
            })

        client = LayaDecisionClient(
            mode="gemini_decision",
            endpoint="https://relay.example",
            api_key="synthetic-key",
            max_questions_per_request=0,
            max_batch_tokens=0,
        )
        # State > 24,000 chars and > 6,500 tokens — must NOT be rejected or trimmed on GD2!
        large_state = json.dumps(
            {
                "current_message": "分析完整长对话",
                "facts": {
                    "recent_group_messages": [
                        {"speaker_id": str(i), "text": "长背景上下文内容测试" * 40}
                        for i in range(80)
                    ]
                },
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        self.assertGreater(len(large_state), 28_000)
        self.assertLess(laya_client.estimate_decision_tokens(large_state), GEMINI_DECISION_SAFE_STATE_TOKENS)
        qs32 = _make_questions(32)
        with patch.object(laya_client, "urlopen", fake_urlopen):
            res = await client.classify_questions(large_state, qs32)
        self.assertEqual(calls, [32])
        self.assertEqual(seen_state_lens, [len(large_state)])
        self.assertEqual(len(res["answers"]), 32)

        # classify_choice also lifts 8,000-char cap cleanly on GD2.
        choice_state = "长文本片段" * 3000  # 15,000 chars (> 8,000)
        seen_choice_len = {}

        def fake_choice_urlopen(request, timeout=None):
            body = json.loads(request.data.decode("utf-8"))
            seen_choice_len["len"] = len(body["input"])
            return _fake_http_response({
                "answers": {"cadence": {"type": "choice", "choice": "send", "probabilities": {"send": 0.9, "wait": 0.1}}}
            })

        with patch.object(laya_client, "urlopen", fake_choice_urlopen):
            chosen = await client.classify_choice(
                "cadence",
                {"type": "choice", "instructions": "decide", "criteria": {"send": "发", "wait": "等"}},
                choice_state,
                allowed_choices=("send", "wait"),
            )
        self.assertEqual(chosen, "send")
        self.assertEqual(seen_choice_len["len"], len(choice_state))

    async def test_direct_no_proxy_guard_sets_trust_env_false_for_primary_fallback_and_compat(self) -> None:
        recorded_kwargs: list[dict] = []

        class _FakeAsyncClient:
            def __init__(self, **kwargs):
                recorded_kwargs.append(dict(kwargs))
                self.is_closed = False

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_args):
                return False

            async def aclose(self):
                self.is_closed = True

            def stream(self, _method, _url, **_kw):
                class _Resp:
                    status_code = 200

                    async def __aenter__(self):
                        return self

                    async def __aexit__(self, *_args):
                        return False

                    async def aiter_bytes(self, chunk_size=65536):
                        yield json.dumps({
                            "answers": {
                                "q": {
                                    "type": "choice",
                                    "choice": "a",
                                    "confidence": 0.8,
                                    "probabilities": {"a": 0.8, "b": 0.2},
                                }
                            }
                        }).encode("utf-8")

                return _Resp()

        with patch.object(laya_client._httpx, "AsyncClient", _FakeAsyncClient):
            # Primary direct (proxy="") -> trust_env=False, no proxy key.
            c1 = laya_client._get_httpx_pool_client("https://direct-primary.example", "")
            self.assertIsNotNone(c1)
            self.assertIs(recorded_kwargs[-1]["trust_env"], False)
            self.assertNotIn("proxy", recorded_kwargs[-1])

            # Fallback direct (proxy="") -> trust_env=False, no proxy key.
            c2 = laya_client._get_httpx_pool_client("https://direct-fallback.example", "")
            self.assertIsNotNone(c2)
            self.assertIs(recorded_kwargs[-1]["trust_env"], False)
            self.assertNotIn("proxy", recorded_kwargs[-1])

            # Explicit proxy -> still sets trust_env=False AND passes explicit proxy.
            c3 = laya_client._get_httpx_pool_client("https://proxied.example", "http://127.0.0.1:12450")
            self.assertIsNotNone(c3)
            self.assertIs(recorded_kwargs[-1]["trust_env"], False)
            self.assertEqual(recorded_kwargs[-1]["proxy"], "http://127.0.0.1:12450")

        # astrbot_decision_compat direct client also enforces trust_env=False!
        compat_kwargs: list[dict] = []

        class _CompatFakeClient(_FakeAsyncClient):
            def __init__(self, **kwargs):
                compat_kwargs.append(dict(kwargs))
                super().__init__(**kwargs)

        provider = types.SimpleNamespace(
            client=None,
            api_base="https://direct-starbridge.example/v1/systemone",
            api_key="synthetic-key",
            proxy="",
            provider_config={
                "api_base": "https://direct-starbridge.example/v1/systemone",
                "model": "jev-latest",
                "proxy": "",
                "timeout": 6,
                "total_timeout": 10,
            },
            timeout=6.0,
            total_timeout=10.0,
        )
        with patch("httpx.AsyncClient", _CompatFakeClient):
            res = await astrbot_decision_compat.ask_system_one_tolerant(
                provider,
                {"q": {"type": "choice", "instructions": "pick", "criteria": {"a": "A", "b": "B"}}},
                "state",
            )
        self.assertEqual(res["answers"]["q"]["choice"], "a")
        self.assertIs(compat_kwargs[-1]["trust_env"], False)
        self.assertNotIn("proxy", compat_kwargs[-1])


class GD2TimeoutFloorFallbackAndPortTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        reset_laya_circuit_breakers()
        reset_laya_adaptive_caps()
        clear_laya_settings_cache()

    def tearDown(self) -> None:
        reset_laya_circuit_breakers()
        reset_laya_adaptive_caps()
        clear_laya_settings_cache()

    def test_remote_timeout_floor_vs_local_timeout_preservation(self) -> None:
        # Remote modes lift legacy 0.8s..3.0s local-4B timeouts to min(parent, mode floor):
        # 6.5s for gemini_decision, 5.0s for other remote modes.
        self.assertEqual(GEMINI_DECISION_MIN_TIMEOUT_SECONDS, 6.5)
        self.assertEqual(REMOTE_DECISION_MIN_TIMEOUT_SECONDS, 5.0)
        self.assertEqual(remote_decision_timeout_floor("gemini_decision"), 6.5)
        self.assertEqual(remote_decision_timeout_floor("remote"), 5.0)

        for mode in ("gemini_decision", "remote", "jev", "workers_ai", "astrbot"):
            expected_floor = remote_decision_timeout_floor(mode)
            with self.subTest(mode=mode):
                self.assertEqual(resolve_effective_timeout(15.0, 0.8, mode=mode), expected_floor)
                self.assertEqual(resolve_effective_timeout(15.0, 1.5, mode=mode), expected_floor)
                self.assertEqual(resolve_effective_timeout(15.0, 3.0, mode=mode), expected_floor)
                self.assertEqual(resolve_effective_timeout(15.0, 5.0, mode=mode), max(5.0, expected_floor))
                self.assertEqual(resolve_effective_timeout(15.0, 8.0, mode=mode), 8.0)
                # Operator parent timeout below the floor is never exceeded.
                self.assertEqual(resolve_effective_timeout(5.0, 3.0, mode=mode), 5.0)
                self.assertEqual(resolve_effective_timeout(3.0, 1.5, mode=mode), 3.0)
                self.assertEqual(resolve_effective_timeout(6.0, 8.0, mode=mode), 8.0)
                self.assertEqual(resolve_effective_timeout(15.0, None, mode=mode), 15.0)
                # Explicit remote_floor override stays honored.
                self.assertEqual(resolve_effective_timeout(15.0, 3.0, mode=mode, remote_floor=7.0), 7.0)
                # Ultra-short <0.5s soft probes stay respected.
                self.assertEqual(resolve_effective_timeout(15.0, 0.25, mode=mode), 0.25)

        # LayaDecisionClient honors the 6.5s floor for gemini_decision and respects lower parent caps.
        gd_client = LayaDecisionClient(mode="gemini_decision", timeout_seconds=18)
        self.assertEqual(gd_client._effective_timeout(3.0), GEMINI_DECISION_MIN_TIMEOUT_SECONDS)
        self.assertEqual(gd_client._effective_timeout(8.0), 8.0)
        gd_tight_client = LayaDecisionClient(mode="gemini_decision", timeout_seconds=5)
        self.assertEqual(gd_tight_client._effective_timeout(3.0), 5.0)

        # Local mode preserves snappy sub-second timeouts untouched!
        self.assertEqual(resolve_effective_timeout(15.0, 0.8, mode="local"), 0.8)
        self.assertEqual(resolve_effective_timeout(15.0, 1.5, mode="local"), 1.5)
        self.assertEqual(resolve_effective_timeout(15.0, 3.0, mode="local"), 3.0)
        self.assertEqual(resolve_effective_timeout(6.0, 8.0, mode="local"), 8.0)

    async def test_astrbot_gemini_decision_provider_and_qzone_afterglow_prescreen_cep_honors_6_5s_floor(self) -> None:
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from importlib.util import find_spec
        from types import SimpleNamespace as NS
        from unittest.mock import AsyncMock, patch

        from astrbot_host.cep_capabilities_bridge import CepCapabilitiesBridge
        from companion_v2.decision.port import LayaDecisionPort
        from companion_v2.decision.store import resolve_effective_timeout_mode
        from companion_v2.proactive.persona_judge import _resolve_prescreen_wait_budget
        from companion_v2.qzone.hybrid_gate import QzoneHybridGate

        gd_config = {"id": "gd_relay", "type": "gemini_decision", "model": "gd2-relay-fast", "key": "test-key"}
        # Exercise the real provider when the host bundles it.
        if find_spec("astrbot.core.provider.sources.gemini_decision_source") is not None:
            from astrbot.core.provider.sources.gemini_decision_source import GeminiDecisionProvider

            gd_provider = GeminiDecisionProvider(gd_config, {})
        else:
            gd_provider = NS(
                provider_config=gd_config,
                model=gd_config["model"],
                meta=lambda: NS(id=gd_config["id"], type=gd_config["type"]),
            )
        sysone_provider = NS(
            provider_config={"id": "sysone_jev", "type": "system_one", "model": "jev-latest"},
            model="jev-latest",
            meta=lambda: NS(id="sysone_jev", type="system_one"),
        )
        astrbot_ctx = NS(
            provider_manager=NS(
                curr_decision_provider_inst=gd_provider,
                decision_provider_insts=[gd_provider, sysone_provider],
            )
        )

        # 1) Direct GeminiDecisionProvider (with relay alias model & no .provider_type attr) resolves to gemini_decision.
        self.assertEqual(resolve_effective_timeout_mode(provider=gd_provider), "gemini_decision")
        self.assertEqual(resolve_effective_timeout_mode(provider=sysone_provider), "remote")

        # 2) LayaDecisionClient under mode="astrbot" honors 6.5s for GeminiDecisionProvider and 5.0s for SystemOne.
        astrbot_gd_client = LayaDecisionClient(
            mode="astrbot",
            astrbot_context=astrbot_ctx,
            astrbot_provider_id="gd_relay",
            timeout_seconds=18,
        )
        self.assertEqual(astrbot_gd_client._effective_timeout(3.0), GEMINI_DECISION_MIN_TIMEOUT_SECONDS)
        astrbot_sysone_client = LayaDecisionClient(
            mode="astrbot",
            astrbot_context=astrbot_ctx,
            astrbot_provider_id="sysone_jev",
            timeout_seconds=18,
        )
        self.assertEqual(astrbot_sysone_client._effective_timeout(3.0), REMOTE_DECISION_MIN_TIMEOUT_SECONDS)

        # 3) persona_judge._resolve_prescreen_wait_budget honors 6.5s for mode="astrbot" -> GeminiDecisionProvider.
        astrbot_gd_cfg = {
            "enabled": True,
            "mode": "astrbot",
            "astrbot_provider_id": "gd_relay",
            "timeout_seconds": 18,
        }
        fake_svc = NS(store=NS(raw=lambda: dict(astrbot_gd_cfg)), astrbot_context=astrbot_ctx)
        self.assertAlmostEqual(_resolve_prescreen_wait_budget(fake_svc, 3.0), 7.0, places=2)

        # 4) LayaDecisionService.classify_questions & LayaDecisionPort.classify_questions honor 6.5s outer wait_for
        #    under mode="astrbot" -> GeminiDecisionProvider.
        with TemporaryDirectory(prefix="companion-gd-astrbot-timeout-") as tmp:
            store = LayaSettingsStore(Path(tmp), "private", "role-gd")
            store.update(
                store.raw()["revision"],
                {"enabled": True, "mode": "astrbot", "astrbot_provider_id": "gd_relay", "timeout_seconds": 18},
            )

            class _StubAstrbotClient:
                supports_astrbot_context = True
                supports_mutate_breaker = True
                supports_lane_isolation = True
                supports_question_chunking = True
                supports_extended_transport = True

                def __init__(self, **kwargs):
                    self.mode = kwargs["mode"]
                    self.capability_tier = "gemini_decision"
                    self.last_trace = {}

                async def classify_questions(self, _state, _questions, **_kw):
                    return {"answers": {"h": {"type": "choice", "choice": "yes", "probabilities": {"yes": 0.9, "no": 0.1}}}}

            svc = LayaDecisionService(
                store,
                client_factory=_StubAstrbotClient,
                astrbot_context=astrbot_ctx,
            )
            seen_wait_for: list[float] = []
            real_wait_for = asyncio.wait_for

            async def _spy_wait_for(coro, timeout=None, *args, **kwargs):
                if timeout is not None:
                    seen_wait_for.append(float(timeout))
                return await real_wait_for(coro, timeout, *args, **kwargs)

            questions = {"h": {"type": "choice", "instructions": "q", "criteria": {"yes": "y", "no": "n"}}}
            with patch("companion_v2.decision.service.asyncio.wait_for", side_effect=_spy_wait_for):
                res = await svc.classify_questions(
                    "{}",
                    questions,
                    timeout_seconds=3.0,
                    question_plan={"heads": ["h"]},
                )
            self.assertEqual(res["status"], "ok")
            self.assertEqual(seen_wait_for, [6.85])

            port = LayaDecisionPort(lambda: svc)
            port_wait_for: list[float] = []

            async def _spy_port_wait_for(coro, timeout=None, *args, **kwargs):
                if timeout is not None:
                    port_wait_for.append(float(timeout))
                return await real_wait_for(coro, timeout, *args, **kwargs)

            with patch("companion_v2.decision.port.asyncio.wait_for", side_effect=_spy_port_wait_for):
                port_res = await port.classify_questions("{}", questions, timeout_seconds=3.0)
            self.assertEqual(port_res["status"], "ok")
            self.assertEqual(port_wait_for, [7.0])

            # 6) CepCapabilitiesBridge._inspect_decision_backend promotes mode="astrbot" -> GeminiDecisionProvider.
            meta = CepCapabilitiesBridge._inspect_decision_backend(port, lane="realtime_chat")
            self.assertEqual(meta["mode"], "astrbot")
            self.assertEqual(meta["timeout_mode"], "gemini_decision")
            self.assertEqual(
                resolve_effective_timeout(meta["parent_timeout"], 3.0, mode=meta["timeout_mode"]),
                GEMINI_DECISION_MIN_TIMEOUT_SECONDS,
            )

        # 7) QzoneHybridGate removes hardcoded 5.0s outer wait_for across gemini_decision,
        #    mode="astrbot" -> GeminiDecisionProvider, fallback, and local modes.
        for label, cfg, expected_timeout in (
            ("direct_gd2", {"enabled": True, "mode": "gemini_decision", "timeout_seconds": 18}, 7.0),
            ("astrbot_gd2", astrbot_gd_cfg, 7.0),
            (
                "gd2_with_remote_fallback",
                {"enabled": True, "mode": "gemini_decision", "timeout_seconds": 18, "fallback_mode": "remote"},
                12.0,
            ),
            ("local_mode", {"enabled": True, "mode": "local", "timeout_seconds": 18}, 4.0),
        ):
            with self.subTest(qzone_case=label):
                qzone_waits: list[float] = []

                async def _spy_qzone_wait(coro, timeout=None, *args, **kwargs):
                    if timeout is not None:
                        qzone_waits.append(float(timeout))
                    return await real_wait_for(coro, timeout, *args, **kwargs)

                q_svc = NS(
                    store=NS(raw=lambda c=cfg: dict(c)),
                    astrbot_context=astrbot_ctx,
                    classify_qzone_gate=AsyncMock(return_value={"status": "ok", "choice": "like_only"}),
                )
                gate = QzoneHybridGate(laya_resolver=lambda _ctx, s=q_svc: s, jev_timeout_seconds=3.5)
                with patch("companion_v2.qzone.hybrid_gate.asyncio.wait_for", side_effect=_spy_qzone_wait):
                    choice = await gate._classify_with_jev(NS(), "comment_triage", {"comment_text": "hi"})
                self.assertEqual(choice, "like_only")
                self.assertEqual(qzone_waits, [expected_timeout])

    async def test_all_classify_wrappers_failover_and_multimodal_strips_images_on_text_fallback(self) -> None:
        calls: list[dict] = []

        class _FailoverStubClient:
            supports_astrbot_context = True
            supports_mutate_breaker = True
            supports_lane_isolation = True
            supports_question_chunking = True
            supports_extended_transport = True

            def __init__(self, **kwargs):
                self.mode = kwargs["mode"]
                self.endpoint = kwargs.get("endpoint", "")
                self.model = kwargs.get("model", "")
                self.last_trace = {}
                self.supports_multimodal_images = self.mode == "gemini_decision"
                self.multimodal_image_capabilities = {
                    "supported": self.mode == "gemini_decision",
                    "kind": "gemini_decision" if self.mode == "gemini_decision" else "none",
                    "max_images": 4 if self.mode == "gemini_decision" else 0,
                    "single_question": False,
                    "is_small_jev": False,
                }

            def _maybe_fail(self, op: str, extra: dict | None = None):
                entry = {"mode": self.mode, "op": op, **(extra or {})}
                calls.append(entry)
                if self.mode == "gemini_decision":
                    raise LayaClientError("laya_http_error", "Laya HTTP 503：primary down", http_status=503)

            async def classify_intervention(self, _facts):
                self._maybe_fail("classify_intervention")
                return "none"

            async def classify_turn_completeness(self, _facts, **_kw):
                self._maybe_fail("classify_turn_completeness")
                return "complete"

            async def classify_multimodal_gate(self, _facts, *, question_key, **_kw):
                self._maybe_fail("classify_multimodal_gate", {"key": question_key})
                return "yes"

            async def classify_passive_posture(self, _facts, **_kw):
                self._maybe_fail("classify_passive_posture")
                return "casual"

            async def classify_poke_action(self, _facts, **_kw):
                self._maybe_fail("classify_poke_action")
                return "poke_back"

            async def classify_poke_context_gate(self, _facts, **_kw):
                self._maybe_fail("classify_poke_context_gate")
                return True

            async def classify_choice(self, _head, _question, _state, **_kw):
                self._maybe_fail("classify_choice")
                return "send"

            async def classify_state_delta(self, _facts, **_kw):
                self._maybe_fail("classify_state_delta")
                return "yes"

            async def classify_qzone_gate(self, _kind, _facts, **_kw):
                self._maybe_fail("classify_qzone_gate")
                return "post"

            async def classify_dsh_task(self, _summary):
                self._maybe_fail("classify_dsh_task")
                return {"completion": "supported", "notify": True, "notification": "completed"}

            async def classify_questions(self, _state, questions, *, images=None, **_kw):
                self._maybe_fail("classify_questions", {"images": images, "count": len(questions)})
                return {
                    "answers": {
                        k: {"type": "choice", "choice": "yes", "answer_confidence": 0.9}
                        for k in questions
                    }
                }

        with tempfile.TemporaryDirectory() as tmp:
            store = LayaSettingsStore(Path(tmp), "private", "fb-role")
            store.update(
                store.raw()["revision"],
                {
                    "enabled": True,
                    "mode": "gemini_decision",
                    "endpoint": "https://primary-gd2.example",
                    "remote_model": "gemini-decision-2",
                    "api_key": "synthetic-primary-key",
                    "fallback_mode": "remote",
                    "fallback_endpoint": "https://fallback-starbridge.example/v1/systemone",
                    "fallback_remote_model": "jev-latest",
                    "fallback_api_key": "synthetic-fb-key",
                },
            )
            svc = LayaDecisionService(store, client_factory=_FailoverStubClient)

            # Verify all 10 classify_* wrappers fail over cleanly to fallback mode="remote"!
            r1 = await svc.classify_intervention({"user_text": "hi"})
            self.assertEqual((r1["status"], r1["mode"]), ("ok", "remote"))
            r2 = await svc.classify_turn_completeness({"user_text": "hi"})
            self.assertEqual((r2["status"], r2["mode"]), ("ok", "remote"))
            r3 = await svc.classify_multimodal_gate({"user_text": "hi"}, question_key="sticker_appropriate")
            self.assertEqual((r3["status"], r3["mode"]), ("ok", "remote"))
            r4 = await svc.classify_passive_posture({"user_text": "hi"})
            self.assertEqual((r4["status"], r4["mode"]), ("ok", "remote"))
            r5 = await svc.classify_poke_action({"user_text": "poke"})
            self.assertEqual((r5["status"], r5["mode"]), ("ok", "remote"))
            r6 = await svc.classify_poke_context_gate({"user_text": "poke"})
            self.assertEqual((r6["status"], r6["mode"]), ("ok", "remote"))
            r7 = await svc.classify_choice(
                "cadence",
                {"type": "choice", "instructions": "decide", "criteria": {"send": "发", "wait": "等"}},
                "state",
                allowed_choices=("send", "wait"),
            )
            self.assertEqual((r7["status"], r7["mode"]), ("ok", "remote"))
            r8 = await svc.classify_state_delta({"scope_kind": "private", "dialogue": [{"text": "hi"}]})
            self.assertEqual((r8["status"], r8["mode"]), ("ok", "remote"))
            r9 = await svc.classify_qzone_gate("post_worthy", {"user_text": "diary"})
            self.assertEqual((r9["status"], r9["mode"]), ("ok", "remote"))
            r10 = await svc.classify_dsh_task({"summary": "done"})
            self.assertEqual(r10["status"], "ok")

            # Verify multimodal GD2 -> text-only remote failover strips images cleanly!
            calls.clear()
            r_mm = await svc.classify_questions(
                "state",
                _make_questions(5),
                images=[
                    {"mime_type": "image/png", "data": TINY_PNG_B64},
                    {"mime_type": "image/png", "data": TINY_PNG_B64},
                ],
            )
            self.assertEqual(r_mm["status"], "ok")
            self.assertEqual(r_mm["mode"], "remote")
            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[0]["mode"], "gemini_decision")
            self.assertIsNotNone(calls[0]["images"])
            self.assertEqual(calls[1]["mode"], "remote")
            self.assertIsNone(calls[1]["images"])

    async def test_port_ask_boolean_uses_native_noul_on_gd2_and_systemone(self) -> None:
        captured_bodies: list[dict] = []

        def fake_urlopen(request, timeout=None):
            body = json.loads(request.data.decode("utf-8"))
            captured_bodies.append(body)
            return _fake_http_response({
                "answers": {
                    "should_save": {"type": "noul", "noul": 0.94},
                }
            })

        with tempfile.TemporaryDirectory() as tmp:
            # 1) gemini_decision -> native noul with true_description/false_description!
            store_gd2 = LayaSettingsStore(Path(tmp) / "gd2", "private", "role-gd2")
            store_gd2.update(
                store_gd2.raw()["revision"],
                {
                    "enabled": True,
                    "mode": "gemini_decision",
                    "endpoint": "https://gd2-port.example",
                    "api_key": "synthetic-key",
                },
            )
            svc_gd2 = LayaDecisionService(store_gd2, client_factory=LayaDecisionClient)
            port_gd2 = LayaDecisionPort(lambda: svc_gd2)
            with patch.object(laya_client, "urlopen", fake_urlopen):
                ans = await port_gd2.ask_boolean(
                    "should_save",
                    "判断是否值得写入长期记忆。",
                    "用户：下周三我要去东京出差",
                    true_criteria="包含明确事实或计划",
                    false_criteria="纯寒暄无信息量",
                )
            self.assertEqual(ans["status"], "ok")
            self.assertIs(ans["answer"], True)
            self.assertAlmostEqual(ans["confidence"], 0.94, places=4)
            self.assertEqual(ans["mode"], "gemini_decision")
            self.assertIsInstance(ans["elapsed_ms"], int)
            sent_q = captured_bodies[-1]["questions"]["should_save"]
            self.assertEqual(sent_q["type"], "noul")
            self.assertEqual(
                sent_q["criteria"],
                {"true_description": "包含明确事实或计划", "false_description": "纯寒暄无信息量"},
            )

            # 2) remote SystemOne -> native noul with true/false!
            store_so = LayaSettingsStore(Path(tmp) / "so", "private", "role-so")
            store_so.update(
                store_so.raw()["revision"],
                {
                    "enabled": True,
                    "mode": "remote",
                    "endpoint": "https://so-port.example/v1/systemone",
                    "remote_model": "jev-latest",
                    "api_key": "synthetic-key",
                },
            )
            svc_so = LayaDecisionService(store_so, client_factory=LayaDecisionClient)
            port_so = LayaDecisionPort(lambda: svc_so)
            with patch.object(laya_client, "urlopen", fake_urlopen):
                ans_so = await port_so.ask_boolean(
                    "should_save",
                    "判断是否值得写入长期记忆。",
                    "用户：明天十点面试",
                )
            self.assertEqual(ans_so["status"], "ok")
            self.assertIs(ans_so["answer"], True)
            self.assertEqual(captured_bodies[-1]["questions"]["should_save"]["type"], "noul")
            self.assertIn("true", captured_bodies[-1]["questions"]["should_save"]["criteria"])

            # 3) jev (OpenAI chat wrapper) -> preserves choice("yes"/"no")!
            captured_jev: list[dict] = []

            def fake_jev_urlopen(request, timeout=None):
                body = json.loads(request.data.decode("utf-8"))
                inner = json.loads(body["messages"][0]["content"])
                captured_jev.append(inner)
                return _fake_http_response({
                    "choices": [{
                        "message": {
                            "content": json.dumps({
                                "answers": {
                                    "should_save": {
                                        "type": "choice",
                                        "choice": "no",
                                        "probabilities": {"yes": 0.1, "no": 0.9},
                                    }
                                }
                            })
                        }
                    }]
                })

            store_jev = LayaSettingsStore(Path(tmp) / "jev", "private", "role-jev")
            store_jev.update(
                store_jev.raw()["revision"],
                {
                    "enabled": True,
                    "mode": "jev",
                    "endpoint": "https://jev-port.example/v1/chat/completions",
                    "api_key": "synthetic-key",
                },
            )
            svc_jev = LayaDecisionService(store_jev, client_factory=LayaDecisionClient)
            port_jev = LayaDecisionPort(lambda: svc_jev)
            with patch.object(laya_client, "urlopen", fake_jev_urlopen):
                ans_jev = await port_jev.ask_boolean(
                    "should_save",
                    "判断是否值得写入长期记忆。",
                    "用户：嗯嗯",
                )
            self.assertEqual(ans_jev["status"], "ok")
            self.assertIs(ans_jev["answer"], False)
            self.assertEqual(captured_jev[-1]["questions"]["should_save"]["type"], "choice")


if __name__ == "__main__":
    unittest.main()
