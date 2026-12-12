"""Regression tests for background token & resilience optimizations:

1. proactive.compose optional `self_check` strictly preserves independent
   `proactive.judge` final review for every send candidate (low/mid/high risk
   and same-turn foreground-reply cases alike), while permitting conservative
   early drop when compose itself flags `defer` or `in_character=False`.
2. calendar.plan 15-minute `context_hash` idempotency dedupes 40s duplicate triggers.
3. Cross-task BackgroundProviderCircuitBreaker `ConnectError` exponential backoff
   (60s -> 300s -> 900s) and fast-fail deferral when all background providers are open.
4. NightBurstCoalescer serializes nightly tasks per role inside a 60s warm-cache window.
5. Zero natural-language wordlist in `companion_v2/role_work/background_gate.py`,
   and no hardcoded `reasoning_policy="off"` override (respects provider `inherit` default).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace as NS
import unittest

from companion_v2.agenda.planning import (
    PLANNING_CONTEXT_DEDUP_WINDOW_MINUTES,
    _planning_context_dedup_key,
    _planning_context_hash,
)
from companion_v2.foundation import ScopeKind
from companion_v2.model_gateway.background_circuit import BackgroundProviderCircuitBreaker
from companion_v2.model_gateway.models import ModelEnvelope
from companion_v2.proactive.prompts import (
    CONTACT_SELF_CHECK_INSTRUCTION,
    contact_output,
    extract_proactive_self_check,
)
from companion_v2.proactive.service import ProactiveContacts
from companion_v2.proactive.staged_prompts import write_output
from companion_v2.role_work import background_gate
from companion_v2.role_work.night_burst import NIGHT_BURST_WINDOW_SECONDS, NightBurstCoalescer


NOW = datetime(2026, 12, 10, 16, 2, 31, tzinfo=timezone.utc)


class BackgroundPerfOptimizationTests(unittest.TestCase):
    def test_proactive_compose_self_check_preserves_independent_final_review_and_allows_conservative_veto(self):
        payload = {
            "decision": "send",
            "text": "刚刚看到窗外云很厚，记得带把伞呀。",
            "decision_confidence": 0.9,
            "self_check": {
                "in_character": True,
                "intrusive_risk": "low",
                "send_decision": "send",
                "reason": "贴合天气且口吻自然",
            },
        }
        body, _ = contact_output(json.dumps(payload, ensure_ascii=False))
        self.assertEqual(body, payload["text"])
        extracted = extract_proactive_self_check(payload)
        self.assertEqual(extracted["intrusive_risk"], "low")
        self.assertTrue(extracted["in_character"])

        staged = write_output(
            json.dumps({"text": "路过花店想到你了。", "self_check": payload["self_check"]}, ensure_ascii=False),
            0.88,
        )
        self.assertEqual(staged["self_check"]["send_decision"], "send")

        with self.assertRaises(ValueError):
            contact_output(json.dumps({
                "decision": "send",
                "text": "测试",
                "self_check": {"in_character": True, "intrusive_risk": "extreme", "send_decision": "send"},
            }, ensure_ascii=False))

        # Test _judge_plan resolution directly via lightweight fake ProactiveContacts
        cache_calls = []
        svc = ProactiveContacts.__new__(ProactiveContacts)
        svc.persona_judge = NS(cached=lambda *a, **k: cache_calls.append((a, k)) or None)
        svc.gateway = NS(router=NS(profiles={"proactive.judge": object()}))
        prefs = NS(
            values={
                "enable_llm_proactive_persona_judge": True,
                "proactive_persona_judge_exempt_purposes": "",
                "proactive_persona_judge_cache_minutes": 180,
                "proactive_persona_judge_threshold": 62,
                "dedup_last_message_enabled": True,
            },
            dedup_applies=lambda purpose, origin: purpose == "chat",
        )
        job = NS(
            administrator_test=False,
            automatic_origin=None,
            role_instruction="role",
            preference_token="tok",
            intent=NS(
                purpose="thought",
                thought=NS(
                    evidence=NS(sources=()),
                    summary="rain",
                    opportunity=NS(expires_at=NOW + timedelta(minutes=30)),
                ),
            ),
            source_hashes=(),
            dialogue_history=(),
            history=(),
            last_reply=None,
            context=NS(key="ctx-1", scope=NS(kind=ScopeKind.PRIVATE)),
            request_hash="req-hash-1",
        )

        # Low, mid, and high risk with send_decision="send" MUST ALL still schedule
        # the independent proactive.judge final review (never bypassed!).
        for risk in ("low", "mid", "high"):
            with self.subTest(risk=risk):
                verdict, task = svc._judge_plan(
                    job,
                    payload["text"],
                    prefs,
                    NOW,
                    self_check={
                        "in_character": True,
                        "intrusive_risk": risk,
                        "send_decision": "send",
                        "reason": f"risk={risk}",
                    },
                )
                self.assertIsNotNone(task)
                self.assertTrue(verdict.pending)
                self.assertFalse(verdict.allowed)

        # Same-turn foreground reply (core-reply:*) MUST bypass judge cache AND
        # still require independent proactive.judge final review even with low-risk self_check.
        cache_calls.clear()
        same_turn_job = NS(
            **{
                **job.__dict__,
                "automatic_origin": {"batch_id": "core-reply:turn-99"},
                "intent": NS(
                    purpose="chat",
                    thought=job.intent.thought,
                ),
            }
        )
        verdict_st, task_st = svc._judge_plan(
            same_turn_job, payload["text"], prefs, NOW, self_check=extracted,
        )
        self.assertEqual(cache_calls, [])
        self.assertIsNotNone(task_st)
        self.assertTrue(verdict_st.pending)
        self.assertFalse(verdict_st.allowed)

        # Conservative fail-closed veto: defer OR in_character=False drops early with 0 judge task.
        verdict_defer, task_defer = svc._judge_plan(
            job, payload["text"], prefs, NOW,
            self_check={"in_character": True, "intrusive_risk": "mid", "send_decision": "defer", "reason": "刚聊完"},
        )
        self.assertIsNone(task_defer)
        self.assertFalse(verdict_defer.allowed)
        self.assertEqual(verdict_defer.decision, "drop")
        self.assertEqual(verdict_defer.profile, "proactive.compose.self_check")

        verdict_ooc, task_ooc = svc._judge_plan(
            job, payload["text"], prefs, NOW,
            self_check={"in_character": False, "intrusive_risk": "low", "send_decision": "send", "reason": "语气偏离"},
        )
        self.assertIsNone(task_ooc)
        self.assertFalse(verdict_ooc.allowed)
        self.assertEqual(verdict_ooc.decision, "drop")
        self.assertEqual(verdict_ooc.profile, "proactive.compose.self_check")
        self.assertIn("self_check", CONTACT_SELF_CHECK_INSTRUCTION)
        self.assertIn("不跳过", CONTACT_SELF_CHECK_INSTRUCTION)

    def test_calendar_plan_context_hash_15m_bucket_dedup_ignores_40s_clock_drift(self):
        job_a = {
            "mode": "daily",
            "intervention": False,
            "material": {
                "calendar_context": {
                    "today": {
                        "local_date": "2026-12-10",
                        "local_now": "2026-12-10T16:02:31+08:00",
                        "local_time": "16:02",
                        "minutes_until_midnight": 478,
                    }
                },
                "events": [{"id": "e1", "title": "练琴"}],
            },
        }
        job_b = {
            "mode": "daily",
            "intervention": False,
            "material": {
                "calendar_context": {
                    "today": {
                        "local_date": "2026-12-10",
                        "local_now": "2026-12-10T16:03:11+08:00",
                        "local_time": "16:03",
                        "minutes_until_midnight": 477,
                    }
                },
                "events": [{"id": "e1", "title": "练琴"}],
            },
        }
        h_a = _planning_context_hash("role-1", "daily", job_a)
        h_b = _planning_context_hash("role-1", "daily", job_b)
        self.assertEqual(h_a, h_b)

        k_a = _planning_context_dedup_key("role-1", "daily", h_a, NOW)
        k_b = _planning_context_dedup_key("role-1", "daily", h_b, NOW + timedelta(seconds=40))
        self.assertEqual(k_a, k_b)

        k_next = _planning_context_dedup_key(
            "role-1", "daily", h_a, NOW + timedelta(minutes=PLANNING_CONTEXT_DEDUP_WINDOW_MINUTES + 1),
        )
        self.assertNotEqual(k_a, k_next)

    def test_connect_error_circuit_breaker_exponential_backoff_60_300_900_and_reset(self):
        cb = BackgroundProviderCircuitBreaker()
        tripped1, delay1 = cb.record_connect_failure("p1", at=NOW, reason="ConnectError")
        self.assertFalse(tripped1)
        self.assertEqual(delay1, 0.0)
        self.assertIsNone(cb.connect_retry_at("p1", at=NOW + timedelta(seconds=5)))

        tripped2, delay2 = cb.record_connect_failure("p1", at=NOW + timedelta(seconds=10), reason="ConnectError")
        self.assertTrue(tripped2)
        self.assertEqual(delay2, 60.0)
        self.assertEqual(cb.connect_retry_at("p1", at=NOW + timedelta(seconds=30)), NOW + timedelta(seconds=70))

        # After 60s expires, next connect failure escalates to 300s, then 900s!
        t_probe1 = NOW + timedelta(seconds=75)
        self.assertIsNone(cb.connect_retry_at("p1", at=t_probe1))
        tripped3, delay3 = cb.record_connect_failure("p1", at=t_probe1, reason="ConnectError")
        self.assertTrue(tripped3)
        self.assertEqual(delay3, 300.0)

        t_probe2 = t_probe1 + timedelta(seconds=305)
        tripped4, delay4 = cb.record_connect_failure("p1", at=t_probe2, reason="ConnectError")
        self.assertTrue(tripped4)
        self.assertEqual(delay4, 900.0)

        # Success resets completely
        cb.record_success("p1", at=t_probe2 + timedelta(seconds=905))
        self.assertIsNone(cb.connect_retry_at("p1", at=t_probe2 + timedelta(seconds=906)))

    def test_night_burst_coalescer_serializes_and_shares_60s_warm_window(self):
        burst = NightBurstCoalescer()
        self.assertEqual(NIGHT_BURST_WINDOW_SECONDS, 60.0)
        ok1, reason1 = burst.try_acquire("role-1", "role.self_review", at=NOW, provider_id="p-main")
        self.assertTrue(ok1)
        self.assertEqual(reason1, "burst_leader")

        # Sibling diary waits while self_review holds slot
        ok2, reason2 = burst.try_acquire("role-1", "role.journal.diary", at=NOW + timedelta(seconds=5))
        self.assertFalse(ok2)
        self.assertIn("waiting_for", reason2)
        self.assertTrue(burst.is_busy("role-1", "role.journal.diary"))
        self.assertEqual(burst.next_waiting("role-1"), "role.journal.diary")

        # Release opens 60s warm window and reports waiting sibling
        has_waiters = burst.release("role-1", "role.self_review", at=NOW + timedelta(seconds=20), provider_id="p-main")
        self.assertTrue(has_waiters)
        self.assertEqual(burst.warm_provider_for("role-1", at=NOW + timedelta(seconds=45)), "p-main")
        self.assertEqual(burst.warm_provider_for("role-1", at=NOW + timedelta(seconds=90)), "")

        # Diary immediately acquires inside the warm window
        ok3, reason3 = burst.try_acquire("role-1", "role.journal.diary", at=NOW + timedelta(seconds=21))
        self.assertTrue(ok3)
        self.assertEqual(reason3, "burst_warm_hit")

    def test_background_gate_has_zero_legacy_wordlists(self):
        src = Path(background_gate.__file__).read_text(encoding="utf-8")
        self.assertFalse(hasattr(background_gate, "_PHATIC_TOKENS"))
        self.assertNotIn("_CONCRETE_STATE_TRANSITION_PATTERN", src)
        self.assertNotIn("_MOOD_STATE_TRANSITION_PATTERN", src)
        self.assertIsNone(background_gate.STATE_CLUE_RE.search("发烧感冒起床熬夜早安哈哈"))
        self.assertFalse(background_gate.has_explicit_state_transition("发烧感冒起床熬夜"))
        self.assertFalse(background_gate.is_trivial_phatic_dialogue("好的"))
        self.assertTrue(background_gate.is_trivial_phatic_dialogue("[CQ:face,id=178]"))

    def test_background_gate_respects_default_inherit_reasoning_policy(self):
        src = Path(background_gate.__file__).read_text(encoding="utf-8")
        self.assertNotIn('reasoning_policy="off"', src)
        self.assertNotIn("reasoning_policy='off'", src)
        env = ModelEnvelope(NS(), "probe", 32, "k1")
        self.assertEqual(env.reasoning_policy, "inherit")


if __name__ == "__main__":
    unittest.main()
