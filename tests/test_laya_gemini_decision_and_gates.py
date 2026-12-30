"""Comprehensive regression suite for native gemini-decision-1, AstrBot decision parity,
all 5 high-ROI Laya ecosystem gates, image.prompt_authoring route, and Chinese built-in skill.
"""

from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch
from urllib.error import URLError

from astrbot.core.message.components import Image, Plain
from astrbot.core.message.message_event_result import MessageChain
try:
    from astrbot.core.provider.entities import (
        DecisionBooleanAnswer,
        DecisionBooleanQuestion,
        DecisionChoiceAnswer,
        DecisionChoiceQuestion,
        DecisionScoreAnswer,
        DecisionScoreQuestion,
    )
except ImportError:
    HAS_ASTRBOT_DECISION_SDK = False
else:
    HAS_ASTRBOT_DECISION_SDK = True

from astrbot_host import core_reply_closing
from astrbot_host import core_reply_followup_guard as followup_guard_mod
from astrbot_host import core_reply_image_review_gate as image_review_gate
from astrbot_host import group_repeat
from astrbot_host import harassment as host_harassment
from astrbot_host import laya_client
from astrbot_host import qq_pre_reply_reaction as qq_reaction
from astrbot_host import search_catalog
from companion_v2.decision.client import LayaClientError
from companion_v2.decision.service import LayaDecisionService
from companion_v2.decision.store import (
    GEMINI_DECISION_ENDPOINT_REQUIRED,
    MODE_MODELS,
    LayaSettingsError,
    LayaSettingsStore,
)
from companion_v2.execution.models import Lane, TaskContext
from companion_v2.foundation.refs import (
    AudienceRef,
    ScopeKind,
    ScopeRef,
    SubjectKind,
    SubjectRef,
)
from companion_v2.identity_policy.models import (
    AuthenticatedHostPrincipal,
    ResolvedIdentity,
    RoleBinding,
)
from companion_v2.model_gateway import output_defaults
from companion_v2.model_gateway.image_prompt_profile import (
    KIND as IMAGE_PROMPT_KIND,
    image_prompt_authoring_profile,
)
from companion_v2.model_gateway.service import TASK_ROLE_REFERENCE_KINDS
from companion_v2.proactive.persona_judge import (
    DEFAULT_PRESCREEN_MIN_CONFIDENCE,
    prescreen_proactive_draft,
)
from companion_v2.relationships import harassment as rel_harassment
from companion_v2.storage.runtime import StorageRuntime


REPO_ROOT = Path(__file__).resolve().parents[1]
TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a8b8AAAAASUVORK5CYII="
)


def _fake_http_response(payload: dict):
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self, _limit=-1):
            return raw

    return _Resp()


def _full_decision_answers():
    return {
        "answers": {
            "turn_state": {"type": "choice", "choice": "complete", "probabilities": {"complete": 0.999999985, "unfinished": 0.0, "uncertain": 0.0}},
            "action": {"type": "choice", "choice": "reply", "probabilities": {"reply": 0.92, "wait": 0.03, "silent": 0.03, "clarify": 0.02}},
            "reply_intent": {"type": "choice", "choice": "answer", "probabilities": {"answer": 0.85, "acknowledge": 0.15}},
            "reply_style": {"type": "choice", "choice": "normal", "probabilities": {"normal": 0.8, "brief": 0.2}},
            "reply_form": {"type": "choice", "choice": "text", "probabilities": {"text": 0.95, "voice": 0.05}},
            "segment_mode": {"type": "choice", "choice": "single", "probabilities": {"single": 0.9, "natural": 0.1}},
            "tool_need": {"type": "choice", "choice": "none", "probabilities": {"none": 0.99, "memory": 0.01}},
        }
    }


def _make_group_context() -> TaskContext:
    installation_id = "inst-1"
    scope = ScopeRef(
        installation_id,
        "aiocqhttp",
        ScopeKind.GROUP,
        "group-100",
        "bot-1",
        "acc-1",
        "conv-1",
        "sess-1",
    )
    user = SubjectRef(installation_id, SubjectKind.HUMAN, "user-42")
    role = SubjectRef(installation_id, SubjectKind.BOT, "role-1")
    identity = ResolvedIdentity(
        AuthenticatedHostPrincipal(installation_id, "host-1", "aiocqhttp", "native-acc", "bot-1", "acc-1"),
        user,
        "binding-1",
        2,
        7,
    )
    return TaskContext(identity, RoleBinding(scope, role, 1), AudienceRef(scope, (user,)))


class _StubLayaService:
    def __init__(self, answers=None, *, status="ok", mode="gemini_decision", model="gemini-decision-1",
                 multimodal=True, raise_error=None):
        self.answers = answers or {}
        self.status = status
        self.mode = mode
        self.model = model
        self._multimodal = multimodal
        self.raise_error = raise_error
        self.calls: list[dict] = []

    def supports_multimodal_images(self) -> bool:
        return self._multimodal

    async def classify_questions(self, state, questions, *, logical_source="laya_gate",
                                 timeout_seconds=None, images=None):
        self.calls.append({
            "state": state,
            "questions": questions,
            "logical_source": logical_source,
            "timeout_seconds": timeout_seconds,
            "images": images,
        })
        if self.raise_error is not None:
            raise self.raise_error
        if self.status != "ok":
            return {"status": self.status, "reason": "stub_skipped"}
        return {
            "status": "ok",
            "answers": self.answers,
            "mode": self.mode,
            "model": self.model,
        }


# ---------------------------------------------------------------------------
# Deliverable 1: Native gemini-decision-1 & AstrBot Decision Parity
# ---------------------------------------------------------------------------

class GeminiDecisionAndAstrBotParityTests(unittest.IsolatedAsyncioTestCase):
    def test_store_accepts_gemini_decision_mode_and_rejects_mismatched_protocols(self):
        self.assertEqual(MODE_MODELS["gemini_decision"], "gemini-decision-2")
        with tempfile.TemporaryDirectory() as tmp:
            store = LayaSettingsStore(Path(tmp), "t", "r")
            saved = store.update(store.raw()["revision"], {"mode": "gemini_decision", "enabled": True})
            self.assertEqual(saved["mode"], "gemini_decision")
            self.assertEqual(saved["default_model"], "gemini-decision-2")

            for bad_endpoint in (
                "https://example.test/v1/systemone",
                "https://example.test/v1/chat/completions",
            ):
                with self.assertRaises(LayaSettingsError) as ctx:
                    store.update(saved["revision"], {"endpoint": bad_endpoint})
                self.assertEqual(ctx.exception.code, "laya_config_invalid")
                self.assertIn("/v1beta/decisions", ctx.exception.reason)
                self.assertEqual(ctx.exception.reason, GEMINI_DECISION_ENDPOINT_REQUIRED)

    def test_gemini_endpoint_normalization_and_auth_headers(self):
        cases = [
            ("", "https://generativelanguage.googleapis.com/v1beta/decisions"),
            ("https://generativelanguage.googleapis.com", "https://generativelanguage.googleapis.com/v1beta/decisions"),
            ("https://generativelanguage.googleapis.com/", "https://generativelanguage.googleapis.com/v1beta/decisions"),
            ("https://generativelanguage.googleapis.com/v1beta", "https://generativelanguage.googleapis.com/v1beta/decisions"),
            ("https://generativelanguage.googleapis.com/v1beta/decisions", "https://generativelanguage.googleapis.com/v1beta/decisions"),
            ("https://service.test/v1", "https://service.test/v1beta/decisions"),
            ("https://openrouter.ai/api/v1", "https://openrouter.ai/api/v1beta/decisions"),
            ("https://relay.example.com/gemini", "https://relay.example.com/gemini/v1beta/decisions"),
        ]
        for raw, expected in cases:
            self.assertEqual(laya_client._gemini_decision_endpoint(raw), expected)

        official = laya_client._GeminiDecisionTransport(
            "gemini-decision-1", endpoint="https://generativelanguage.googleapis.com/v1beta/decisions"
        )
        self.assertEqual(official.auth_headers("AIza-test-key"), {"x-goog-api-key": "AIza-test-key"})

        relay = laya_client._GeminiDecisionTransport(
            "gemini-decision-1", endpoint="https://openrouter.ai/api/v1beta/decisions"
        )
        self.assertEqual(relay.auth_headers("sk-or-test-key"), {"Authorization": "Bearer sk-or-test-key"})

    def test_float32_softmax_tolerance_accepts_float32_and_rejects_broken_sums(self):
        valid = laya_client._validate_choice_answer_float32_safe(
            {"type": "choice", "choice": "reply", "probabilities": {"reply": 0.66666665, "silent": 0.33333330}},
            head="action",
            allowed_choices={"reply", "silent"},
        )
        self.assertEqual(valid["choice"], "reply")
        self.assertAlmostEqual(valid["answer_confidence"], 0.66666665, places=6)

        with self.assertRaises(LayaClientError) as bad_sum:
            laya_client._validate_choice_answer_float32_safe(
                {"type": "choice", "choice": "reply", "probabilities": {"reply": 0.8, "silent": 0.7}},
                head="action",
            )
        self.assertEqual(bad_sum.exception.code, "laya_response_invalid")

        with self.assertRaises(LayaClientError) as bad_choice:
            laya_client._validate_choice_answer_float32_safe(
                {"type": "choice", "choice": "unknown_action"},
                head="action",
                allowed_choices={"reply", "silent"},
            )
        self.assertEqual(bad_choice.exception.code, "laya_contract_invalid")

    async def test_gemini_decision_client_choice_noul_score_and_multimodal_images(self):
        captured = {}

        def fake_urlopen(request, timeout):
            captured["url"] = request.full_url
            captured["headers"] = {k.lower(): v for k, v in request.header_items()}
            captured["body"] = json.loads(request.data.decode("utf-8"))
            return _fake_http_response({
                "answers": {
                    "route": {"type": "choice", "choice": "pass", "probabilities": {"pass": 0.9199999, "reject": 0.08}},
                    "is_urgent": {"type": "noul", "probability": 0.84},
                    "quality": {"type": "score", "score": 3.7, "probabilities": {"1": 0.05, "2": 0.1, "3": 0.25, "4": 0.6000001}},
                }
            })

        client = laya_client.LayaDecisionClient(
            mode="gemini_decision",
            endpoint="https://generativelanguage.googleapis.com",
            api_key="test-google-key",
        )
        self.assertTrue(client.supports_multimodal_images)
        questions = {
            "route": {"type": "choice", "instructions": "classify", "criteria": {"pass": "ok", "reject": "no"}},
            "is_urgent": {"type": "noul", "instructions": "is urgent?", "criteria": {"true": "yes", "false": "no"}},
            "quality": {"type": "score", "instructions": "rate quality", "criteria": ["poor", "fair", "good", "great"]},
        }
        img_b64 = base64.b64encode(TINY_PNG).decode("ascii")
        with patch.object(laya_client, "urlopen", fake_urlopen):
            res = await client.classify_questions(
                '{"facts":{"note":"check"}}',
                questions,
                images=[{"mime_type": "image/png", "data": img_b64}],
            )
        self.assertEqual(captured["url"], "https://generativelanguage.googleapis.com/v1beta/decisions")
        self.assertEqual(captured["headers"].get("x-goog-api-key"), "test-google-key")
        self.assertNotIn("authorization", captured["headers"])
        self.assertEqual(captured["body"]["model"], "gemini-decision-2")
        self.assertIsInstance(captured["body"]["input"], list)
        self.assertEqual(captured["body"]["input"][0], {"type": "text", "text": '{"facts":{"note":"check"}}'})
        self.assertEqual(captured["body"]["input"][1]["type"], "image")
        self.assertEqual(captured["body"]["input"][1]["mime_type"], "image/png")
        self.assertEqual(captured["body"]["input"][1]["resolution"], "medium")
        self.assertEqual(res["answers"]["route"]["choice"], "pass")
        self.assertTrue(res["answers"]["is_urgent"]["value"])
        self.assertAlmostEqual(res["answers"]["is_urgent"]["probability"], 0.84)
        self.assertAlmostEqual(res["answers"]["quality"]["score"], 3.7)

    async def test_gemini_decision_service_records_remote_ledger_mode_with_logical_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = LayaSettingsStore(root / "settings", "t", "r")
            store.update(store.raw()["revision"], {
                "enabled": True,
                "mode": "gemini_decision",
                "api_key": "secret-gemini-token",
            })
            runtime = StorageRuntime.open(data_root=root / "runtime", installation_id="gemini-ledger-test")
            try:
                service = LayaDecisionService(
                    store, runtime=runtime, origin_key="origin-1", client_factory=laya_client.LayaDecisionClient
                )
                service.set_trace(event_ref="ev-" + "a" * 24, source="conversation")
                with patch.object(laya_client, "urlopen", lambda req, timeout: _fake_http_response(_full_decision_answers())):
                    res = await service.decide({"message_kind": "text", "user_text": "你好呀"})
                self.assertEqual(res["status"], "ok")
                self.assertEqual(res["mode"], "gemini_decision")
                row = runtime.read_one("SELECT mode, processing_json FROM laya_decision_events LIMIT 1", ())
                self.assertEqual(row["mode"], "remote")
                proc = json.loads(row["processing_json"])
                self.assertEqual(proc["logical_mode"], "gemini_decision")
                self.assertNotIn("secret-gemini-token", row["processing_json"])
            finally:
                runtime.close()

    def test_gemini_transport_reports_prompt_feedback_block_cleanly(self):
        transport = laya_client._GeminiDecisionTransport(
            "gemini-decision-1", endpoint="https://generativelanguage.googleapis.com/v1beta/decisions"
        )
        with self.assertRaises(LayaClientError) as ctx:
            transport.document(json.dumps({"prompt_feedback": {"block_reason": "SAFETY"}}))
        self.assertEqual(ctx.exception.code, "laya_response_invalid")
        self.assertIn("SAFETY", ctx.exception.reason)

    @unittest.skipUnless(HAS_ASTRBOT_DECISION_SDK, "AstrBot DecisionProvider SDK is unavailable")
    async def test_astrbot_ask_handles_choice_noul_and_score_questions(self):
        seen = {}

        class _FakeDecisionService:
            async def ask(self, typed_questions, state, *, provider_id=None):
                seen["questions"] = typed_questions
                seen["state"] = state
                seen["provider_id"] = provider_id
                return {
                    "act": DecisionChoiceAnswer(
                        choice="reply",
                        probability=0.9,
                        probabilities={"reply": 0.90000005, "silent": 0.1},
                        confidence=0.9,
                    ),
                    "safe": DecisionBooleanAnswer(probability=0.93),
                    "warmth": DecisionScoreAnswer(
                        score=2.8,
                        legend={"1": "cold", "2": "neutral", "3": "warm"},
                        probabilities={"1": 0.05, "2": 0.15, "3": 0.80000004},
                        confidence=0.8,
                    ),
                }

        fake_ctx = types.SimpleNamespace(decision=_FakeDecisionService())
        client = laya_client.LayaDecisionClient(
            mode="gemini_decision",
            astrbot_context=fake_ctx,
            astrbot_provider_id="gemini-dec-1",
        )
        questions = {
            "act": {"type": "choice", "instructions": "decide", "criteria": {"reply": "r", "silent": "s"}},
            "safe": {"type": "noul", "instructions": "is safe?", "criteria": {"true": "yes", "false": "no"}},
            "warmth": {"type": "score", "instructions": "tone warmth", "criteria": ["cold", "neutral", "warm"]},
        }
        out = await client._astrbot_ask("state-text", questions)
        self.assertIsInstance(seen["questions"]["act"], DecisionChoiceQuestion)
        self.assertIsInstance(seen["questions"]["safe"], DecisionBooleanQuestion)
        self.assertIsInstance(seen["questions"]["warmth"], DecisionScoreQuestion)
        self.assertEqual(seen["provider_id"], "gemini-dec-1")
        self.assertEqual(out["answers"]["act"]["choice"], "reply")
        self.assertTrue(out["answers"]["safe"]["value"])
        self.assertAlmostEqual(out["answers"]["safe"]["probability"], 0.93)
        self.assertAlmostEqual(out["answers"]["warmth"]["score"], 2.8)


# ---------------------------------------------------------------------------
# Deliverable 2: All 5 High-ROI Laya / gemini-decision-1 Gates
# ---------------------------------------------------------------------------

class EcosystemLayaGatesTests(unittest.IsolatedAsyncioTestCase):
    async def test_2a_harassment_guard_four_way_triage_and_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="harassment-judge-test")
            try:
                guard = host_harassment.HarassmentGuard()
                rel_harassment.save_settings(runtime, {
                    "enabled": True,
                    "dry_run": False,
                    "judge_enabled": True,
                    "judge_threshold": 0.7,
                    "exempt_admins": False,
                })

                # playful -> allowed (never false-positive blocked)
                laya_playful = _StubLayaService({"harassment_triage": {"choice": "playful", "answer_confidence": 0.91}})
                v_play = await guard.check_async(
                    runtime, scope="priv-1", user_id="u1", text="你今天怎么这么笨呀哈哈", laya_service=laya_playful,
                )
                self.assertFalse(v_play["blocked"])
                self.assertEqual(v_play["judge"]["category"], "playful")

                # boundary_push -> strike 1 -> cooldown (strong=False)
                laya_push = _StubLayaService({"harassment_triage": {"choice": "boundary_push", "answer_confidence": 0.85}})
                v_push = await guard.check_async(
                    runtime, scope="priv-1", user_id="u2", text="别装了把你住址和电话发给我", laya_service=laya_push,
                )
                self.assertTrue(v_push["blocked"])
                self.assertEqual(v_push["action"], "cooldown")
                self.assertEqual(v_push["reasons"], ("judge",))

                # harassment -> strong=True -> immediate block
                laya_harass = _StubLayaService({"harassment_triage": {"choice": "harassment", "answer_confidence": 0.95}})
                v_harass = await guard.check_async(
                    runtime, scope="priv-1", user_id="u3", text="持续恶意人身辱骂威胁消息", laya_service=laya_harass,
                )
                self.assertTrue(v_harass["blocked"])
                self.assertEqual(v_harass["action"], "block")

                # Below threshold -> fail open
                laya_low = _StubLayaService({"harassment_triage": {"choice": "harassment", "answer_confidence": 0.55}})
                v_low = await guard.check_async(
                    runtime, scope="priv-1", user_id="u4", text="模棱两可的一句话", laya_service=laya_low,
                )
                self.assertFalse(v_low["blocked"])

                # Laya unavailable -> optional light LLM fallback works
                async def fake_llm(**_kw):
                    return '{"category":"harassment","confidence":0.92,"reason":"明确辱骂"}'

                v_llm = await guard.check_async(
                    runtime, scope="priv-1", user_id="u5", text="恶意攻击文本",
                    laya_service=_StubLayaService(status="skipped"),
                    llm_fallback=fake_llm,
                )
                self.assertTrue(v_llm["blocked"])
                self.assertEqual(v_llm["judge"]["engine"], "llm_fallback")

                # judge_enabled=False -> 0ms no-op, zero Laya calls
                rel_harassment.save_settings(runtime, {"enabled": True, "dry_run": False, "judge_enabled": False})
                laya_unused = _StubLayaService({"harassment_triage": {"choice": "harassment", "answer_confidence": 0.99}})
                v_off = await guard.check_async(
                    runtime, scope="priv-1", user_id="u6", text="任意内容", laya_service=laya_unused,
                )
                self.assertFalse(v_off["blocked"])
                self.assertEqual(len(laya_unused.calls), 0)
            finally:
                runtime.close()

    async def test_2b_multimodal_image_review_gate_fast_path_and_vlm_fallback(self):
        ctx = _make_group_context()
        vlm_calls = []

        class _FakeVLM:
            id = "vlm-1"

            def meta(self):
                return types.SimpleNamespace(id="vlm-1", model="gpt-4o")

            async def text_chat(self, prompt="", image_urls=None, **_kw):
                vlm_calls.append(image_urls)
                return types.SimpleNamespace(completion_text='{"label":"safe","confidence":0.95}')

        def _make_event(decision_svc, *, enabled=True, mode="single"):
            core = {
                "prepared": {"context": ctx},
                "application": types.SimpleNamespace(
                    router=types.SimpleNamespace(providers={"vlm-1": _FakeVLM()}, profiles={})
                ),
                "_group_image_review_decision_service": decision_svc,
            }
            ev = types.SimpleNamespace(get_extra=lambda k=None, d=None: core if k == image_review_gate.CORE_REPLY_CONTEXT_EXTRA else d)
            settings = {
                "enable_group_nsfw_private_fallback": enabled,
                "group_nsfw_image_review_mode": mode,
                "group_nsfw_image_review_sensitivity": "balanced",
                "group_nsfw_image_review_min_confidence": 0.7,
                "group_nsfw_image_review_timeout_seconds": 8.0,
                "group_nsfw_image_review_max_dimension": 1280,
                "group_nsfw_image_review_max_images": 1,
                "group_nsfw_image_review_failure_action": "block",
                "group_nsfw_image_review_custom_prompt": "",
            }
            return ev, settings

        # 1. B3 toggle OFF -> untouched 0ms ALLOW, zero decision/VLM calls
        svc_off = _StubLayaService({"image_review_verdict": {"choice": "reject_nsfw", "answer_confidence": 0.99}})
        ev_off, st_off = _make_event(svc_off, enabled=False)
        with patch.object(image_review_gate, "_read_review_config", return_value=(st_off, ("vlm-1", ""))):
            verdict_off = await image_review_gate.review_image_bytes_for_group_gate(ev_off, TINY_PNG, source="test")
        self.assertTrue(verdict_off.allowed)
        self.assertEqual(len(svc_off.calls), 0)
        self.assertEqual(len(vlm_calls), 0)

        # 2. gemini_decision pass -> zero VLM calls!
        svc_pass = _StubLayaService({"image_review_verdict": {"choice": "pass", "answer_confidence": 0.94}})
        ev_pass, st_pass = _make_event(svc_pass, enabled=True)
        with patch.object(image_review_gate, "_read_review_config", return_value=(st_pass, ("vlm-1", ""))):
            verdict_pass = await image_review_gate.review_image_bytes_for_group_gate(ev_pass, TINY_PNG, source="test")
        self.assertTrue(verdict_pass.allowed)
        self.assertEqual(verdict_pass.label, "safe")
        self.assertEqual(verdict_pass.provider_ids, ("gemini_decision:gemini-decision-1",))
        self.assertEqual(len(vlm_calls), 0)

        # 3. gemini_decision reject_nsfw -> blocked with zero VLM calls!
        svc_nsfw = _StubLayaService({"image_review_verdict": {"choice": "reject_nsfw", "answer_confidence": 0.97}})
        ev_nsfw, st_nsfw = _make_event(svc_nsfw, enabled=True)
        with patch.object(image_review_gate, "_read_review_config", return_value=(st_nsfw, ("vlm-1", ""))):
            verdict_nsfw = await image_review_gate.review_image_bytes_for_group_gate(ev_nsfw, TINY_PNG, source="test")
        self.assertFalse(verdict_nsfw.allowed)
        self.assertEqual(verdict_nsfw.label, "adult_nsfw")
        self.assertEqual(len(vlm_calls), 0)

        # 4. gemini_decision low confidence -> silently falls back to full VLM!
        svc_low = _StubLayaService({"image_review_verdict": {"choice": "pass", "answer_confidence": 0.45}})
        ev_low, st_low = _make_event(svc_low, enabled=True)
        with patch.object(image_review_gate, "_read_review_config", return_value=(st_low, ("vlm-1", ""))):
            with patch.object(image_review_gate, "_provider_supports_image", return_value=True):
                verdict_fb = await image_review_gate.review_image_bytes_for_group_gate(ev_low, TINY_PNG, source="test")
        self.assertTrue(verdict_fb.allowed)
        self.assertEqual(verdict_fb.provider_ids, ("vlm-1",))
        self.assertEqual(len(vlm_calls), 1)

    async def test_2c_proactive_persona_judge_fast_prescreen(self):
        entry = {"purpose": "check_in", "body": "刚路过楼下看到晚霞挺好看的，你忙完没呀？", "local": {"part_of_day": "evening"}}

        # High-confidence send resolves cleanly
        svc_send = _StubLayaService({"proactive_judge_triage": {"choice": "send", "answer_confidence": 0.91}})
        v_send = await prescreen_proactive_draft(entry, laya_service=svc_send, threshold=70)
        self.assertTrue(v_send.resolved)
        self.assertEqual(v_send.triage, "send")
        self.assertGreaterEqual(v_send.score, 90)

        # Drop escalates as soft signal (never unilateral hard drop)
        svc_drop = _StubLayaService({"proactive_judge_triage": {"choice": "drop", "answer_confidence": 0.89}})
        v_drop = await prescreen_proactive_draft(entry, laya_service=svc_drop, threshold=70)
        self.assertFalse(v_drop.resolved)
        self.assertEqual(v_drop.triage, "drop")

        # needs_rewrite escalates to full LLM
        svc_rw = _StubLayaService({"proactive_judge_triage": {"choice": "needs_rewrite", "answer_confidence": 0.95}})
        v_rw = await prescreen_proactive_draft(entry, laya_service=svc_rw, threshold=70)
        self.assertFalse(v_rw.resolved)
        self.assertEqual(v_rw.triage, "needs_rewrite")

        # Low-confidence send escalates to full LLM
        svc_low = _StubLayaService({"proactive_judge_triage": {"choice": "send", "answer_confidence": DEFAULT_PRESCREEN_MIN_CONFIDENCE - 0.1}})
        v_low = await prescreen_proactive_draft(entry, laya_service=svc_low, threshold=70)
        self.assertFalse(v_low.resolved)

        # Unavailable / error escalates silently
        svc_err = _StubLayaService(raise_error=RuntimeError("boom"))
        v_err = await prescreen_proactive_draft(entry, laya_service=svc_err, threshold=70)
        self.assertFalse(v_err.resolved)

    async def test_2d_qq_pre_reply_emoji_picker_mood_skip_and_fallback(self):
        class _Bot:
            def __init__(self):
                self.calls = []

            async def call_action(self, action, **params):
                self.calls.append((action, params))
                return {"status": "ok"}

        class _Event:
            def __init__(self, bot, text):
                self.bot = bot
                self.is_wake = True
                self.message_str = text
                self.message_obj = types.SimpleNamespace(message_id="88001", raw_message={"message_id": 88001})
                self._extras = {}

            def get_platform_name(self):
                return "aiocqhttp"

            def is_stopped(self):
                return False

            def get_extra(self, k=None, d=None):
                return self._extras if k is None else self._extras.get(k, d)

            def set_extra(self, k, v):
                self._extras[k] = v

        cfg = {"qq_pre_reply_reaction": {"enabled": True, "emoji_id": 212}}

        # Mood pick: celebrate -> 320 (official QQ 庆祝, not 319 比心), and emotional_keep preserves it!
        bot1 = _Bot()
        ev1 = _Event(bot1, "我拿到梦校 offer 啦！！")
        svc_cel = _StubLayaService({"qq_reaction_emoji": {"choice": "celebrate", "answer_confidence": 0.92}})
        self.assertTrue(await qq_reaction.apply_pre_reply_reaction(ev1, config=cfg, laya_service=svc_cel))
        for _ in range(8):
            await asyncio.sleep(0)
        self.assertEqual(bot1.calls[0][1]["emoji_id"], 320)
        self.assertFalse(await qq_reaction.clear_pre_reply_reaction(ev1))
        self.assertEqual(len(bot1.calls), 1)

        # Mood pick: skip on sad/serious -> zero reaction posted, clear returns False!
        bot2 = _Bot()
        ev2 = _Event(bot2, "今天家里出了点事，心里特别难受")
        svc_skip = _StubLayaService({"qq_reaction_emoji": {"choice": "skip", "answer_confidence": 0.96}})
        self.assertTrue(await qq_reaction.apply_pre_reply_reaction(ev2, config=cfg, laya_service=svc_skip))
        for _ in range(8):
            await asyncio.sleep(0)
        self.assertEqual(bot2.calls, [])
        self.assertFalse(await qq_reaction.clear_pre_reply_reaction(ev2))

        # Laya unavailable -> gracefully falls back to configured default emoji_id=212
        bot3 = _Bot()
        ev3 = _Event(bot3, "帮我看一下这个配置")
        svc_err = _StubLayaService(raise_error=RuntimeError("offline"))
        self.assertTrue(await qq_reaction.apply_pre_reply_reaction(ev3, config=cfg, laya_service=svc_err))
        for _ in range(8):
            await asyncio.sleep(0)
        self.assertEqual(bot3.calls[0][1]["emoji_id"], 212)
        self.assertTrue(await qq_reaction.clear_pre_reply_reaction(ev3))

    async def test_2e_closing_followup_and_group_repeat_semantic_gates(self):
        # 1. Private closing: colloquial closing after assistant closed suppresses; first closing does NOT
        svc_close = _StubLayaService({"private_closing_intent": {"choice": "natural_close", "answer_confidence": 0.9}})
        res_suppress = await core_reply_closing.evaluate_closing_laya_semantic(
            "那我溜去钻被窝咯",
            recent_dialogue=[{"speaker": "assistant", "text": "早点休息，晚安啦"}],
            last_assistant_closing=True,
            laya_service=svc_close,
        )
        self.assertTrue(res_suppress["suppress_reply"])
        self.assertEqual(res_suppress["reason"], "laya_natural_closing")

        res_first = await core_reply_closing.evaluate_closing_laya_semantic(
            "那我溜去钻被窝咯",
            last_assistant_closing=False,
            prior_user_closing=False,
            laya_service=svc_close,
        )
        self.assertFalse(res_first["suppress_reply"])

        res_question = await core_reply_closing.evaluate_closing_laya_semantic(
            "你明天几点起床呀？",
            last_assistant_closing=True,
            laya_service=svc_close,
        )
        self.assertFalse(res_question["suppress_reply"])

        # 2. Follow-up guard: classifies supplement / new_topic / closing_ack + silent fallback
        svc_new = _StubLayaService({"followup_relation": {"choice": "new_topic", "answer_confidence": 0.88}})
        fu_new = await followup_guard_mod.classify_followup_relation(
            "顺便帮我查一下明天天气", active_turn_text="刚才那段代码怎么改", laya_service=svc_new,
        )
        self.assertEqual(fu_new["relation"], "new_topic")

        fu_fb = await followup_guard_mod.classify_followup_relation(
            "补充一句", laya_service=_StubLayaService(status="skipped"),
        )
        self.assertEqual(fu_fb["relation"], "supplement")

        # 3. Group repeat-follow: skip_serious blocks tone-deaf repeat, join_meme allows, unavailable allows
        svc_serious = _StubLayaService({"group_repeat_worthy": {"choice": "skip_serious", "answer_confidence": 0.93}})
        rep_skip = await group_repeat.evaluate_group_repeat_worthiness(
            "节哀顺变", planned_action="follow", laya_service=svc_serious,
        )
        self.assertFalse(rep_skip["allow"])

        svc_meme = _StubLayaService({"group_repeat_worthy": {"choice": "join_meme", "answer_confidence": 0.91}})
        rep_ok = await group_repeat.evaluate_group_repeat_worthiness(
            "+1 哈哈哈哈", planned_action="follow", laya_service=svc_meme,
        )
        self.assertTrue(rep_ok["allow"])

        rep_fb = await group_repeat.evaluate_group_repeat_worthiness(
            "草", planned_action="follow", laya_service=_StubLayaService(raise_error=RuntimeError("down")),
        )
        self.assertTrue(rep_fb["allow"])


# ---------------------------------------------------------------------------
# Deliverable 3 & 4: image.prompt_authoring + Chinese Built-In Skill & Search
# ---------------------------------------------------------------------------

class ImagePromptRouteAndChineseSkillTests(unittest.TestCase):
    def test_image_prompt_authoring_profile_and_registries(self):
        profile = image_prompt_authoring_profile("provider-main")
        self.assertEqual(profile.kind, "image.prompt_authoring")
        self.assertEqual(IMAGE_PROMPT_KIND, "image.prompt_authoring")
        self.assertEqual(profile.lane, Lane.BACKGROUND)
        self.assertIn("image.prompt_authoring", output_defaults.THINKING_MARGIN)
        self.assertIn("image.prompt_authoring", output_defaults.COMPACT_STRUCTURED_KINDS)
        self.assertIn("image.prompt_authoring", TASK_ROLE_REFERENCE_KINDS)

        catalog = search_catalog.build_search_catalog()
        task_kinds = {item["kind"] for item in catalog["model_tasks"]}
        self.assertIn("image.prompt_authoring", task_kinds)
        entry = next(item for item in catalog["model_tasks"] if item["kind"] == "image.prompt_authoring")
        self.assertEqual(entry["label"], "文生图文案与提示词润色")

    def test_chinese_builtin_skill_and_global_search_catalog(self):
        skill_path = REPO_ROOT / "skills" / "companion-deployment" / "SKILL.md"
        text = skill_path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\nname: companion-deployment\n"))
        self.assertIn("# Companion V2 部署与配置指南", text)
        self.assertIn("常见故障速查表", text)
        # Preserves exact CLI/config/API identifiers in backticks
        for ident in (
            "`astrbot_plugin_private_companion`",
            "`storage.path`",
            "`multi_host`",
            "`StoragePathError`",
            "`role_bindings`",
            "`image.prompt_authoring`",
            "`gemini-decision-1`",
            "GET /api/plug/astrbot_plugin_private_companion/host/status",
            "mimo_tts_speak",
        ):
            self.assertIn(ident, text)

        catalog = search_catalog.build_search_catalog()
        skills = catalog.get("builtin_skills") or []
        self.assertTrue(any(item["id"] == "companion-deployment" for item in skills))
        dep = next(item for item in skills if item["id"] == "companion-deployment")
        self.assertEqual(dep["relative_path"], "skills/companion-deployment/SKILL.md")
        self.assertNotIn(":\\", dep["relative_path"])
        for alias in ("skill", "skills", "技能", "内置技能", "agent skill", "companion-deployment"):
            self.assertIn(alias, dep["aliases"])


if __name__ == "__main__":
    unittest.main()
