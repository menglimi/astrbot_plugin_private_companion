"""Tests for 3-tier decision capability resolution, 5 independent context knobs, and adaptive 400/422 chunking."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from astrbot_host import laya_client
from astrbot_host.core_reply_decision import _recent_private_messages
from astrbot_host.core_reply_steering import evaluate_post_gen_freshness_gate
from astrbot_host.laya_client import (
    AUTO_DEFAULT_MAX_BATCH_TOKENS,
    AUTO_DEFAULT_MAX_QUESTIONS,
    AUTO_GD2_MAX_BATCH_TOKENS,
    AUTO_OFFICIAL_JEV_MAX_BATCH_TOKENS,
    DECISION_TIER_COMPACT_4B,
    DECISION_TIER_GEMINI,
    DECISION_TIER_OFFICIAL_JEV,
    GEMINI_DECISION_AUTO_MAX_QUESTIONS,
    LayaDecisionClient,
    OFFICIAL_JEV_AUTO_MAX_QUESTIONS,
    close_laya_http_pool,
    get_laya_adaptive_cap,
    reset_laya_adaptive_caps,
    reset_laya_circuit_breakers,
    resolve_chunking_limits,
    resolve_decision_capability_tier,
    resolve_decision_context_limits,
)
from companion_v2.decision.port import LayaDecisionPort
from companion_v2.decision.prompt import (
    build_state,
    render_followup_relation_state,
    render_model_state,
    render_passive_posture_state,
    render_post_gen_still_fits_state,
    render_private_closing_state,
    render_proactive_judge_prescreen_state,
    render_qq_pre_reply_reaction_state,
    render_state_delta_state,
    render_turn_completeness_state,
)
from companion_v2.decision.service import LayaDecisionService
from companion_v2.decision.store import LayaSettingsError, LayaSettingsStore
from companion_v2.decision.turn_intent_bundle import render_turn_intent_state
from companion_v2.proactive.persona_judge import prescreen_proactive_draft
from companion_v2.role_work.background_gate import _run_jev_state_delta_gate


class _FakeHTTPResponse:
    def __init__(self, payload: dict, status: int = 200):
        self._data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.status = status

    def read(self, _n: int = -1) -> bytes:
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _make_questions(count: int) -> dict[str, dict]:
    return {
        f"q_{i}": {
            "type": "choice",
            "instructions": f"判定第 {i} 项条件是否成立",
            "criteria": {"yes": "成立", "no": "不成立"},
        }
        for i in range(count)
    }


def _make_http_error(status: int, body: str, url: str = "https://relay.example/v1/systemone") -> HTTPError:
    return HTTPError(url, status, f"HTTP {status}", hdrs=None, fp=io.BytesIO(body.encode("utf-8")))


class DecisionCapabilityTierAndKnobsTests(unittest.TestCase):
    def test_three_tier_exact_classification_and_strict_4b_guards(self) -> None:
        # Tier 1: Gemini Decision (direct mode, model name, or AstrBot provider capabilities)
        self.assertEqual(
            resolve_decision_capability_tier({"mode": "gemini_decision"}),
            DECISION_TIER_GEMINI,
        )
        self.assertEqual(
            resolve_decision_capability_tier({"mode": "gemini_decision", "remote_model": "gemini-decision-2"}),
            DECISION_TIER_GEMINI,
        )
        self.assertEqual(
            resolve_decision_capability_tier({"mode": "remote", "remote_model": "gemini-decision-1"}),
            DECISION_TIER_GEMINI,
        )
        gd_provider = SimpleNamespace(
            provider_config={"id": "hajimi_gd2", "type": "gemini_decision", "model": "gemini-decision-2"},
            supports_multimodal=True,
            max_questions=128,
        )
        self.assertEqual(
            resolve_decision_capability_tier({"mode": "astrbot"}, provider=gd_provider),
            DECISION_TIER_GEMINI,
        )
        mm_provider = SimpleNamespace(
            provider_config={"id": "custom_mm", "type": "custom", "model": "vision-judge"},
            supports_multimodal=True,
            max_questions=32,
        )
        self.assertEqual(
            resolve_decision_capability_tier({"mode": "astrbot"}, provider=mm_provider),
            DECISION_TIER_GEMINI,
        )

        # Tier 2: Official Jev (StarBridge jev-latest / jev-1.14.0 / jev-1.13.0 / jev-preview / decider-*)
        for model_name in ("jev-latest", "jev-1.14.0", "jev-1.13.0", "jev-preview", "decider-flash-latest", "typesafe/jev-latest"):
            with self.subTest(official_jev_model=model_name):
                self.assertEqual(
                    resolve_decision_capability_tier({
                        "mode": "remote",
                        "endpoint": "https://aiapi.starbridge.zone/v1/systemone",
                        "remote_model": model_name,
                    }),
                    DECISION_TIER_OFFICIAL_JEV,
                )
        starbridge_provider = SimpleNamespace(
            provider_config={
                "id": "starbridge_jev",
                "type": "system_one_decision",
                "api_base": "https://aiapi.starbridge.zone/v1/systemone",
                "model": "jev-1.14.0",
            },
            supports_multimodal=False,
            max_questions=64,
        )
        self.assertEqual(
            resolve_decision_capability_tier({"mode": "astrbot"}, provider=starbridge_provider),
            DECISION_TIER_OFFICIAL_JEV,
        )

        # Tier 3: Strict compact_4b guards (NeoHorse-Jev-4B, any *4b*, tokenrhythm, local, unknown custom)
        compact_cases = [
            ("neohorse_tokenrhythm", {
                "mode": "remote",
                "endpoint": "https://api.tokenrhythm.studio/v1/systemone",
                "remote_model": "NeoHorse-Jev-4B",
            }, None),
            ("tokenrhythm_even_if_named_jev_latest", {
                "mode": "remote",
                "endpoint": "https://api.tokenrhythm.studio/v1/systemone",
                "remote_model": "jev-latest",
            }, None),
            ("tokenrhythm_astrbot_provider", {
                "mode": "astrbot",
                "astrbot_provider_id": "tokenrhythm_jev",
            }, SimpleNamespace(
                provider_config={"id": "tokenrhythm_jev", "type": "system_one_decision", "model": "jev-latest"},
                supports_multimodal=False,
                max_questions=64,
            )),
            ("any_4b_model_uppercase", {
                "mode": "remote",
                "endpoint": "https://relay.example/v1/systemone",
                "remote_model": "Custom-Jev-4B-Q8",
            }, None),
            ("local_mode_never_escalates", {
                "mode": "local",
                "remote_model": "jev-latest",
            }, None),
            ("unknown_custom_endpoint_blank_model", {
                "mode": "remote",
                "endpoint": "https://custom.example/v1/systemone",
                "remote_model": "",
            }, None),
            ("unknown_jev_gateway_blank_model", {
                "mode": "jev",
                "endpoint": "https://custom.example/v1/chat/completions",
                "remote_model": "",
            }, None),
            ("workers_ai_cloudflare", {
                "mode": "workers_ai",
                "remote_model": "@cf/cloudflare/clef",
            }, None),
        ]
        for label, cfg, prov in compact_cases:
            with self.subTest(compact_case=label):
                self.assertEqual(
                    resolve_decision_capability_tier(cfg, provider=prov),
                    DECISION_TIER_COMPACT_4B,
                )

    def test_exact_chunking_limits_for_all_three_tiers(self) -> None:
        # Gemini Decision 2 -> 128 questions, 64_000 batch tokens
        self.assertEqual(
            resolve_chunking_limits(mode="gemini_decision", model="gemini-decision-2"),
            (GEMINI_DECISION_AUTO_MAX_QUESTIONS, AUTO_GD2_MAX_BATCH_TOKENS),
        )
        # StarBridge jev-latest / jev-1.14.0 -> 64 questions, 32_000 batch tokens
        self.assertEqual(
            resolve_chunking_limits(
                mode="remote",
                model="jev-1.14.0",
                endpoint="https://aiapi.starbridge.zone/v1/systemone",
            ),
            (OFFICIAL_JEV_AUTO_MAX_QUESTIONS, AUTO_OFFICIAL_JEV_MAX_BATCH_TOKENS),
        )
        # NeoHorse-Jev-4B on tokenrhythm.studio -> 16 questions, 24_000 batch tokens
        self.assertEqual(
            resolve_chunking_limits(
                mode="remote",
                model="NeoHorse-Jev-4B",
                endpoint="https://api.tokenrhythm.studio/v1/systemone",
            ),
            (AUTO_DEFAULT_MAX_QUESTIONS, AUTO_DEFAULT_MAX_BATCH_TOKENS),
        )
        # question_limit helper matches all 3 tiers strictly
        self.assertEqual(
            LayaDecisionClient.question_limit({"mode": "gemini_decision", "remote_model": "gemini-decision-2"}),
            128,
        )
        self.assertEqual(
            LayaDecisionClient.question_limit({
                "mode": "remote",
                "endpoint": "https://aiapi.starbridge.zone/v1/systemone",
                "remote_model": "jev-latest",
            }),
            64,
        )
        self.assertEqual(
            LayaDecisionClient.question_limit({
                "mode": "remote",
                "endpoint": "https://api.tokenrhythm.studio/v1/systemone",
                "remote_model": "NeoHorse-Jev-4B",
            }),
            16,
        )

    def test_context_limits_defaults_and_zero_hidden_coupling(self) -> None:
        gd2 = resolve_decision_context_limits({"mode": "gemini_decision", "remote_model": "gemini-decision-2"})
        self.assertEqual(gd2["tier"], DECISION_TIER_GEMINI)
        self.assertEqual(gd2["private_messages"], 16)
        self.assertEqual(gd2["group_messages"], 28)
        self.assertEqual(gd2["private_msg_chars"], 480)
        self.assertEqual(gd2["group_msg_chars"], 380)
        self.assertEqual(gd2["debounce_messages"], 4)
        self.assertEqual(gd2["proactive_messages"], 12)
        self.assertEqual(gd2["background_messages"], 20)
        self.assertEqual(gd2["auto_max_questions"], 128)
        self.assertEqual(gd2["auto_max_batch_tokens"], 64_000)
        self.assertTrue(gd2["shared_prefix"])

        jev = resolve_decision_context_limits({
            "mode": "remote",
            "endpoint": "https://aiapi.starbridge.zone/v1/systemone",
            "remote_model": "jev-1.14.0",
        })
        self.assertEqual(jev["tier"], DECISION_TIER_OFFICIAL_JEV)
        self.assertEqual(jev["private_messages"], 12)
        self.assertEqual(jev["group_messages"], 24)
        self.assertEqual(jev["private_msg_chars"], 400)
        self.assertEqual(jev["group_msg_chars"], 320)
        self.assertEqual(jev["debounce_messages"], 4)
        self.assertEqual(jev["proactive_messages"], 10)
        self.assertEqual(jev["background_messages"], 16)
        self.assertEqual(jev["auto_max_questions"], 64)
        self.assertEqual(jev["auto_max_batch_tokens"], 32_000)
        self.assertTrue(jev["shared_prefix"])

        c4b = resolve_decision_context_limits({
            "mode": "remote",
            "endpoint": "https://api.tokenrhythm.studio/v1/systemone",
            "remote_model": "NeoHorse-Jev-4B",
        })
        self.assertEqual(c4b["tier"], DECISION_TIER_COMPACT_4B)
        self.assertEqual(c4b["private_messages"], 6)
        self.assertEqual(c4b["group_messages"], 18)
        self.assertEqual(c4b["private_msg_chars"], 360)
        self.assertEqual(c4b["group_msg_chars"], 280)
        self.assertEqual(c4b["debounce_messages"], 2)
        self.assertEqual(c4b["proactive_messages"], 6)
        self.assertEqual(c4b["background_messages"], 12)
        self.assertEqual(c4b["auto_max_questions"], 16)
        self.assertEqual(c4b["auto_max_batch_tokens"], 24_000)
        self.assertFalse(c4b["shared_prefix"])

        # ZERO hidden proportional coupling: raising private_context_messages to 36 does NOT
        # alter debounce / proactive / background defaults!
        manual_main = resolve_decision_context_limits({
            "mode": "gemini_decision",
            "decision_private_context_messages": 36,
            "decision_group_context_messages": 54,
        })
        self.assertEqual(manual_main["private_messages"], 36)
        self.assertEqual(manual_main["group_messages"], 54)
        self.assertEqual(manual_main["debounce_messages"], 4)
        self.assertEqual(manual_main["proactive_messages"], 12)
        self.assertEqual(manual_main["background_messages"], 20)

        # Explicit sub-scene overrides apply independently without touching main knobs.
        manual_sub = resolve_decision_context_limits({
            "mode": "local",
            "decision_debounce_context_messages": 9,
            "decision_proactive_context_messages": 18,
            "decision_background_context_messages": 32,
        })
        self.assertEqual(manual_sub["private_messages"], 6)
        self.assertEqual(manual_sub["group_messages"], 18)
        self.assertEqual(manual_sub["debounce_messages"], 9)
        self.assertEqual(manual_sub["proactive_messages"], 18)
        self.assertEqual(manual_sub["background_messages"], 32)

    def test_store_validation_and_persistence_for_all_five_knobs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = LayaSettingsStore(Path(tmp))
            initial = store.read()
            for key in (
                "decision_private_context_messages",
                "decision_group_context_messages",
                "decision_debounce_context_messages",
                "decision_proactive_context_messages",
                "decision_background_context_messages",
            ):
                self.assertEqual(initial[key], 0)

            updated = store.update(initial["revision"], {
                "decision_private_context_messages": 24,
                "decision_group_context_messages": 42,
                "decision_debounce_context_messages": 6,
                "decision_proactive_context_messages": 16,
                "decision_background_context_messages": 28,
            })
            self.assertEqual(updated["decision_private_context_messages"], 24)
            self.assertEqual(updated["decision_group_context_messages"], 42)
            self.assertEqual(updated["decision_debounce_context_messages"], 6)
            self.assertEqual(updated["decision_proactive_context_messages"], 16)
            self.assertEqual(updated["decision_background_context_messages"], 28)

            # Resetting back to 0 (auto) succeeds
            reset = store.update(updated["revision"], {
                "decision_private_context_messages": 0,
                "decision_group_context_messages": 0,
                "decision_debounce_context_messages": 0,
                "decision_proactive_context_messages": 0,
                "decision_background_context_messages": 0,
            })
            self.assertEqual(reset["decision_private_context_messages"], 0)

            # Out-of-range / invalid-type rejections
            invalid_cases = [
                {"decision_private_context_messages": 3},
                {"decision_private_context_messages": 41},
                {"decision_private_context_messages": -1},
                {"decision_private_context_messages": True},
                {"decision_group_context_messages": 7},
                {"decision_group_context_messages": 61},
                {"decision_debounce_context_messages": 1},
                {"decision_debounce_context_messages": 13},
                {"decision_proactive_context_messages": 3},
                {"decision_proactive_context_messages": 25},
                {"decision_background_context_messages": 5},
                {"decision_background_context_messages": 41},
            ]
            for bad in invalid_cases:
                with self.subTest(bad_change=bad):
                    with self.assertRaises(LayaSettingsError):
                        store.update(reset["revision"], bad)

    def test_prompt_and_bundle_renderers_honor_context_limits_and_zero_history_microgates(self) -> None:
        gd2_limits = resolve_decision_context_limits({"mode": "gemini_decision"})
        jev_limits = resolve_decision_context_limits({
            "mode": "remote",
            "endpoint": "https://aiapi.starbridge.zone/v1/systemone",
            "remote_model": "jev-1.14.0",
        })
        c4b_limits = resolve_decision_context_limits({"mode": "local"})

        priv_msgs = [{"role": "user" if i % 2 == 0 else "assistant", "text": f"私聊消息{i}_" + ("文" * 520)} for i in range(30)]
        grp_msgs = [{"speaker_id": f"u{i}", "text": f"群聊消息{i}_" + ("字" * 420), "received_at": f"2026-12-24T10:{i:02d}:00Z"} for i in range(40)]
        bot_msgs = [{"text": f"机器人{i}_" + ("答" * 420), "returned_at": f"2026-12-24T10:{i:02d}:30Z"} for i in range(20)]

        # TurnIntentBundle private + group scaling
        b_gd2 = json.loads(render_turn_intent_state(
            {"scope_kind": "private", "user_text": "继续刚才的话题", "recent_private_messages": priv_msgs},
            {"turn_posture": {}},
            context_limits=gd2_limits,
        ))
        self.assertEqual(len(b_gd2["facts"]["recent_private_messages"]), 16)
        self.assertEqual(len(b_gd2["facts"]["recent_private_messages"][0]["text"]), 480)

        b_jev = json.loads(render_turn_intent_state(
            {"scope_kind": "group", "user_text": "大家看", "recent_group_messages": grp_msgs, "recent_group_bot_messages": bot_msgs},
            {"turn_posture": {}},
            context_limits=jev_limits,
        ))
        self.assertEqual(len(b_jev["facts"]["recent_group_messages"]), 24)
        self.assertEqual(len(b_jev["facts"]["recent_group_messages"][0]["text"]), 320)
        self.assertEqual(len(b_jev["facts"]["recent_group_bot_messages"]), jev_limits["group_bot_messages"])

        # Core render_model_state private + group + debounce + state_delta + conversation scaling
        m_gd2 = json.loads(render_model_state(
            build_state({"scope_kind": "private", "user_text": "ok", "recent_private_messages": priv_msgs}),
            context_limits=gd2_limits,
        ))
        self.assertEqual(len(m_gd2["facts"]["past_private_context"]), 16)
        self.assertEqual(len(m_gd2["facts"]["past_private_context"][0]["message"]), 480)

        m_grp = json.loads(render_model_state(
            build_state({"scope_kind": "group", "user_text": "hi", "recent_group_messages": grp_msgs, "recent_group_bot_messages": bot_msgs}),
            context_limits=gd2_limits,
        ))
        self.assertEqual(len(m_grp["facts"]["past_group_context"]), 28)
        self.assertEqual(len(m_grp["facts"]["past_group_context"][0]["message"]), 380)

        # Debounce turn_state (GD2: 4, 4B: 2)
        deb_dialogue = [{"speaker": "user", "text": f"补话历史{i}_" + ("字" * 260)} for i in range(10)]
        deb_gd2 = json.loads(render_model_state(
            render_turn_completeness_state({"user_text": "等等", "recent_dialogue": deb_dialogue}, context_limits=gd2_limits),
            context_limits=gd2_limits,
        ))
        deb_4b = json.loads(render_model_state(
            render_turn_completeness_state({"user_text": "等等", "recent_dialogue": deb_dialogue}, context_limits=c4b_limits),
            context_limits=c4b_limits,
        ))
        self.assertEqual(len(deb_gd2["facts"]["recent_dialogue"]), 4)
        self.assertEqual(len(deb_gd2["facts"]["recent_dialogue"][0]["text"]), 220)
        self.assertEqual(len(deb_4b["facts"]["recent_dialogue"]), 2)
        self.assertEqual(len(deb_4b["facts"]["recent_dialogue"][0]["text"]), 150)

        # Proactive prescreen (GD2: 12, Jev: 10, 4B: 6)
        pro_dialogue = [{"role": "user", "text": f"主动历史{i}_" + ("字" * 400)} for i in range(20)]
        self.assertEqual(len(json.loads(render_proactive_judge_prescreen_state({"body": "早安", "dialogue": pro_dialogue}, context_limits=gd2_limits))["facts"]["recent_dialogue"]), 12)
        self.assertEqual(len(json.loads(render_proactive_judge_prescreen_state({"body": "早安", "dialogue": pro_dialogue}, context_limits=jev_limits))["facts"]["recent_dialogue"]), 10)
        self.assertEqual(len(json.loads(render_proactive_judge_prescreen_state({"body": "早安", "dialogue": pro_dialogue}, context_limits=c4b_limits))["facts"]["recent_dialogue"]), 6)

        # Background state_delta + closing + passive posture + post_gen
        bg_dialogue = [{"speaker": "user", "text": f"后台{i}_" + ("字" * 520)} for i in range(30)]
        self.assertEqual(len(json.loads(render_state_delta_state({"dialogue": bg_dialogue}, context_limits=gd2_limits))["facts"]["dialogue"]), 20)
        self.assertEqual(len(json.loads(render_private_closing_state("晚安啦", recent_dialogue=bg_dialogue, context_limits=gd2_limits))["facts"]["recent_dialogue"]), 16)
        self.assertEqual(len(json.loads(render_passive_posture_state({"scope_kind": "private", "user_text": "嗯嗯", "recent_dialogue": bg_dialogue}, context_limits=gd2_limits))["facts"]["recent_dialogue"]), 16)
        self.assertEqual(len(json.loads(render_post_gen_still_fits_state("草稿", new_group_messages=grp_msgs, context_limits=gd2_limits))["facts"]["new_group_messages"]), gd2_limits["post_gen_group_messages"])

        # Single-object micro-gates strictly carry ZERO dialogue history
        fu = json.loads(render_followup_relation_state("第二句", active_turn_text="第一句"))
        qq = json.loads(render_qq_pre_reply_reaction_state("太棒了"))
        self.assertNotIn("recent_dialogue", fu["facts"])
        self.assertNotIn("recent_private_messages", fu["facts"])
        self.assertNotIn("recent_dialogue", qq["facts"])

    def test_upstream_private_fetch_fetches_full_tier_limit_without_truncating_at_6(self) -> None:
        captured_capture_kwargs: dict = {}

        class _FakePrivateHistory:
            def __init__(self, _bg):
                pass

            def capture(self, _ctx, _at, **kwargs):
                captured_capture_kwargs.update(kwargs)
                return "snap"

            def read(self, _snap, _ctx, _at, **_kwargs):
                return [{"role": "user" if i % 2 == 0 else "assistant", "text": f"消息{i}"} for i in range(18)]

        app = SimpleNamespace(background_history=object())
        gd2_limits = resolve_decision_context_limits({"mode": "gemini_decision"})
        with patch("companion_v2.conversation.private_history.PrivateConversationHistory", _FakePrivateHistory):
            result = _recent_private_messages(app, object(), "ev-now", datetime.now(timezone.utc), context_limits=gd2_limits)
        self.assertGreaterEqual(captured_capture_kwargs["limit"], 16)
        self.assertEqual(len(result), 16)


class OfficialJevAndAdaptiveFallbackAsyncTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        reset_laya_circuit_breakers()
        reset_laya_adaptive_caps()

    def tearDown(self) -> None:
        reset_laya_circuit_breakers()
        reset_laya_adaptive_caps()
        asyncio.run(close_laya_http_pool())

    async def test_official_jev_fires_64_questions_in_one_shared_prefix_call(self) -> None:
        calls: list[int] = []

        def fake_urlopen(request, timeout=None):
            body = json.loads(request.data.decode("utf-8"))
            calls.append(len(body["questions"]))
            return _FakeHTTPResponse({
                "answers": {
                    k: {"type": "choice", "choice": "yes", "probabilities": {"yes": 0.91, "no": 0.09}}
                    for k in body["questions"]
                }
            })

        client = LayaDecisionClient(
            mode="remote",
            endpoint="https://aiapi.starbridge.zone/v1/systemone",
            api_key="synthetic-key",
            model="jev-1.14.0",
            max_questions_per_request=0,
            max_batch_tokens=0,
        )
        self.assertEqual(client.capability_tier, DECISION_TIER_OFFICIAL_JEV)
        long_state = json.dumps({"history": [f"对话行{i}: 这是星桥原研长上下文测试" for i in range(80)]}, ensure_ascii=False)
        with patch.object(laya_client, "urlopen", fake_urlopen):
            res64 = await client.classify_questions(long_state, _make_questions(64))
        self.assertEqual(calls, [64])
        self.assertEqual(len(res64["answers"]), 64)

        # 65 questions split cleanly into 64 + 1 (not at 16!)
        calls.clear()
        with patch.object(laya_client, "urlopen", fake_urlopen):
            res65 = await client.classify_questions(long_state, _make_questions(65))
        self.assertEqual(calls, [64, 1])
        self.assertEqual(len(res65["answers"]), 65)

    async def test_neohorse_4b_strictly_caps_at_16_questions(self) -> None:
        calls: list[int] = []

        def fake_urlopen(request, timeout=None):
            body = json.loads(request.data.decode("utf-8"))
            calls.append(len(body["questions"]))
            return _FakeHTTPResponse({
                "answers": {
                    k: {"type": "choice", "choice": "yes", "probabilities": {"yes": 0.85, "no": 0.15}}
                    for k in body["questions"]
                }
            })

        client = LayaDecisionClient(
            mode="remote",
            endpoint="https://api.tokenrhythm.studio/v1/systemone",
            api_key="synthetic-key",
            model="NeoHorse-Jev-4B",
            max_questions_per_request=0,
            max_batch_tokens=0,
        )
        self.assertEqual(client.capability_tier, DECISION_TIER_COMPACT_4B)
        with patch.object(laya_client, "urlopen", fake_urlopen):
            res = await client.classify_questions('{"user_text":"测试"}', _make_questions(24))
        self.assertEqual(calls, [16, 8])
        self.assertEqual(len(res["answers"]), 24)

    async def test_misnamed_relay_http_400_on_over_16q_splits_to_16_and_remembers_cap(self) -> None:
        calls: list[int] = []

        def fake_urlopen(request, timeout=None):
            body = json.loads(request.data.decode("utf-8"))
            q_count = len(body["questions"])
            calls.append(q_count)
            if q_count > 16:
                raise _make_http_error(400, '{"error":"too many questions: max 16"}')
            return _FakeHTTPResponse({
                "answers": {
                    k: {"type": "choice", "choice": "yes", "probabilities": {"yes": 0.88, "no": 0.12}}
                    for k in body["questions"]
                }
            })

        client = LayaDecisionClient(
            mode="remote",
            endpoint="https://misnamed-relay.example/v1/systemone",
            api_key="synthetic-key",
            model="jev-latest",
            max_questions_per_request=0,
            max_batch_tokens=0,
        )
        self.assertEqual(client.capability_tier, DECISION_TIER_OFFICIAL_JEV)
        with patch.object(laya_client, "urlopen", fake_urlopen):
            res1 = await client.classify_questions('{"user_text":"hi"}', _make_questions(40))
            self.assertEqual(len(res1["answers"]), 40)
            # First attempt tried 40 -> HTTP 400 -> immediately fell back to chunks <= 16 (16+16+8)
            self.assertEqual(calls[0], 40)
            self.assertTrue(all(c <= 16 for c in calls[1:]))
            learned = get_laya_adaptive_cap(client._adaptive_cap_key())
            self.assertIsNotNone(learned)
            self.assertLessEqual(learned[0], 16)

            # Second call remembers the learned 16-question cap: zero HTTP 400 retries!
            calls.clear()
            res2 = await client.classify_questions('{"user_text":"hi again"}', _make_questions(32))
            self.assertEqual(len(res2["answers"]), 32)
            self.assertEqual(calls, [16, 16])

    async def test_service_and_port_expose_tier_and_context_limits_and_callers_use_them(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = LayaSettingsStore(Path(tmp))
            rev = store.read()["revision"]
            store.update(rev, {
                "enabled": True,
                "mode": "gemini_decision",
                "remote_model": "gemini-decision-2",
                "decision_private_context_messages": 22,
                "decision_proactive_context_messages": 15,
                "decision_background_context_messages": 26,
            })
            service = LayaDecisionService(store, client_factory=LayaDecisionClient)
            status = service.status()
            self.assertEqual(status["capability_tier"], DECISION_TIER_GEMINI)
            self.assertEqual(status["context_limits"]["private_messages"], 22)
            self.assertEqual(status["context_limits"]["proactive_messages"], 15)
            self.assertEqual(status["context_limits"]["background_messages"], 26)
            self.assertEqual(status["context_limits"]["debounce_messages"], 4)

            port = LayaDecisionPort(lambda: service)
            self.assertEqual(port.capability_tier(), DECISION_TIER_GEMINI)
            self.assertEqual(port.context_limits()["private_messages"], 22)
            self.assertEqual(port.status()["capability_tier"], DECISION_TIER_GEMINI)

            # Verify prescreen_proactive_draft passes 15 proactive messages
            seen_pro_states: list[dict] = []

            async def _fake_classify(state, questions, **_kw):
                seen_pro_states.append(json.loads(state))
                return {"status": "ok", "mode": "gemini_decision", "answers": {"proactive_judge_triage": {"choice": "send", "answer_confidence": 0.95}}}

            pro_svc = SimpleNamespace(
                context_limits=service.context_limits,
                store=store,
                classify_questions=_fake_classify,
            )
            await prescreen_proactive_draft(
                {"body": "今晚早点休息呀", "dialogue": [{"role": "user", "text": f"消息{i}"} for i in range(25)]},
                laya_service=pro_svc,
            )
            self.assertEqual(len(seen_pro_states[0]["facts"]["recent_dialogue"]), 15)

            # Verify background_gate._run_jev_state_delta_gate passes 26 background messages
            seen_bg_facts: list[dict] = []

            async def _fake_state_delta(facts, **_kw):
                seen_bg_facts.append(facts)
                return {"status": "ok", "state_delta_present": "no"}

            bg_app = SimpleNamespace(
                laya_decision_resolver=lambda _ctx: SimpleNamespace(
                    context_limits=service.context_limits,
                    classify_state_delta=_fake_state_delta,
                )
            )
            await _run_jev_state_delta_gate(
                bg_app,
                object(),
                request_id="req-1",
                dialogue_slice=[{"speaker": "user", "text": f"行{i}"} for i in range(35)],
            )
            self.assertEqual(len(seen_bg_facts[0]["dialogue"]), 26)

            # Verify evaluate_post_gen_freshness_gate honors context_limits
            seen_pg_states: list[dict] = []

            async def _pg_eval(state_json, _qs):
                seen_pg_states.append(json.loads(state_json))
                return {"answers": {"still_fits": {"choice": "fit"}}}

            await evaluate_post_gen_freshness_gate(
                draft_reply="草稿回复",
                new_group_messages=[{"speaker": f"u{i}", "text": f"新消息{i}"} for i in range(20)],
                generation_elapsed_seconds=20.0,
                enabled=True,
                laya_evaluator=_pg_eval,
                context_limits=service.context_limits(),
            )
            self.assertEqual(len(seen_pg_states[0]["facts"]["new_group_messages"]), service.context_limits()["post_gen_group_messages"])


if __name__ == "__main__":
    unittest.main()
