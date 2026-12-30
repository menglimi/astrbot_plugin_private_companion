"""Tests for background SSE keep-alive, reasoning control, timeout alignment, fallback, circuit breaker & diagnostics."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import timedelta
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from astrbot_host.model_settings import (
    background_reasoning_policy_resolver,
    host_fallback_provider_resolver,
    read_astrbot_fallback_provider_ids,
)
from companion_v2.adapters.astrbot.provider import AstrBotTextProvider, UsageTariff, provider_fingerprint
from companion_v2.adapters.astrbot.provider_transport import (
    TRANSIENT_TRANSPORT_ERROR_TYPES,
    definitely_not_sent,
    transient_transport_error_type,
)
from companion_v2.agenda.planning import (
    PLANNING_BUDGET_SECONDS,
    PLANNING_PROVIDER_TIMEOUT_SECONDS,
    planning_profile,
)
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.configuration.service import ConfigurationService
from companion_v2.conversation.foreground import (
    BackgroundPromptTrigger,
    ModelDraft,
    PromptRequest,
    SealedForegroundContext,
)
from companion_v2.execution.models import (
    Lane,
    ProviderBinding,
    SideEffect,
    TaskDefinition,
    TaskError,
    TaskRegistration,
    TaskResult,
    TaskSpec,
)
from companion_v2.execution.runner import TaskRun
from companion_v2.foundation.outcome import Outcome
from companion_v2.memory.reflection import (
    REFLECTION_BUDGET_SECONDS,
    REFLECTION_PROVIDER_TIMEOUT_SECONDS,
    reflection_profile,
)
from companion_v2.model_gateway.background_circuit import BackgroundProviderCircuitBreaker
from companion_v2.model_gateway.budget import BudgetLedger
from companion_v2.model_gateway.failures import ModelFailure
from companion_v2.model_gateway.models import (
    Amount,
    BudgetPolicy,
    LocalProvider,
    ModelEnvelope,
    ModelTaskProfile,
    ProviderResponse,
    is_released,
)
from companion_v2.model_gateway.response_diagnostics import ResponseDiagnostics, ResponseTextSummary
from companion_v2.model_gateway.routing import ModelRouter, configuration_fields
from companion_v2.model_gateway.service import (
    BACKGROUND_FALLBACK_RESERVE_SECONDS,
    BACKGROUND_PRIMARY_FLOOR_SECONDS,
    BACKGROUND_PRIMARY_SHARE,
    LocalModelGateway,
    _background_attempt_timeout,
)
from companion_v2.proactive.service import (
    CONTACT_BUDGET_SECONDS,
    CONTACT_PROVIDER_TIMEOUT_SECONDS,
    JUDGE_PROVIDER_TIMEOUT_SECONDS,
    JUDGE_TIMEOUT_SECONDS,
    PLAN_BUDGET_SECONDS,
    PLAN_PROVIDER_TIMEOUT_SECONDS,
    contact_profile,
    persona_judge_profile,
    plan_profile,
)
from companion_v2.role_work.growth.progress import (
    GROWTH_BUDGET_SECONDS,
    GROWTH_PROVIDER_TIMEOUT_SECONDS,
    growth_progress_profile,
)
from companion_v2.role_work.journal.self_review_service import (
    SELF_REVIEW_BUDGET_SECONDS,
    SELF_REVIEW_PROVIDER_TIMEOUT_SECONDS,
    self_review_profile,
)
from companion_v2.role_work.journal.writing import (
    JOURNAL_BUDGET_SECONDS,
    JOURNAL_PROVIDER_TIMEOUT_SECONDS,
    SELECT_KIND,
    writing_profiles,
)
from companion_v2.role_work.reader import (
    READING_BUDGET_SECONDS,
    READING_PROVIDER_TIMEOUT_SECONDS,
    reading_profile,
)
from companion_v2.role_work.state.maintenance import (
    STATE_BUDGET_SECONDS,
    STATE_PROVIDER_TIMEOUT_SECONDS,
    state_profile,
)
from tests.test_management_access import NOW
from tests.test_model_gateway import ModelFixture


class _HttpStatusError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


class BackgroundProfileAlignmentTests(unittest.TestCase):
    """Every background profile derives its provider timeout strictly inside its task budget."""

    def test_all_background_profiles_have_aligned_timeouts_and_reasoning_defaults(self):
        cases = (
            (self_review_profile("p"), SELF_REVIEW_PROVIDER_TIMEOUT_SECONDS, SELF_REVIEW_BUDGET_SECONDS, "off"),
            (reflection_profile("p"), REFLECTION_PROVIDER_TIMEOUT_SECONDS, REFLECTION_BUDGET_SECONDS, "off"),
            (planning_profile("p"), PLANNING_PROVIDER_TIMEOUT_SECONDS, PLANNING_BUDGET_SECONDS, "off"),
            (state_profile("p"), STATE_PROVIDER_TIMEOUT_SECONDS, STATE_BUDGET_SECONDS, "off"),
            (growth_progress_profile("p"), GROWTH_PROVIDER_TIMEOUT_SECONDS, GROWTH_BUDGET_SECONDS, "off"),
            (contact_profile("p"), CONTACT_PROVIDER_TIMEOUT_SECONDS, CONTACT_BUDGET_SECONDS, "inherit"),
            (plan_profile("p"), PLAN_PROVIDER_TIMEOUT_SECONDS, PLAN_BUDGET_SECONDS, "off"),
            (persona_judge_profile("p"), JUDGE_PROVIDER_TIMEOUT_SECONDS, JUDGE_TIMEOUT_SECONDS, "off"),
            (reading_profile("p"), READING_PROVIDER_TIMEOUT_SECONDS, READING_BUDGET_SECONDS, "inherit"),
        )
        for profile, expected_timeout, task_budget, expected_reasoning in cases:
            with self.subTest(kind=profile.kind):
                self.assertEqual(profile.timeout_seconds, expected_timeout)
                self.assertGreater(profile.timeout_seconds, 60)
                self.assertLess(profile.timeout_seconds, task_budget)
                self.assertEqual(profile.reasoning_policy, expected_reasoning)

        for profile in writing_profiles("p"):
            with self.subTest(kind=profile.kind):
                self.assertEqual(profile.timeout_seconds, JOURNAL_PROVIDER_TIMEOUT_SECONDS)
                self.assertGreater(profile.timeout_seconds, 60)
                self.assertLess(profile.timeout_seconds, JOURNAL_BUDGET_SECONDS)
                self.assertEqual(
                    profile.reasoning_policy,
                    "off" if profile.kind == SELECT_KIND else "inherit",
                )

    def test_invalid_reasoning_policy_rejected_on_profile(self):
        with self.assertRaises(ValueError):
            ModelTaskProfile("bg.bad", Lane.BACKGROUND, "p", "prompt", reasoning_policy="turbo")


class AstrBotFallbackInheritanceTests(ModelFixture, unittest.IsolatedAsyncioTestCase):
    """Honor AstrBot <= 4.29 and 4.30+ fallback_provider_ids as lowest-priority fallbacks."""

    def test_read_astrbot_fallback_provider_ids_supports_429_and_430_and_legacy(self):
        ctx_429 = NS(get_config=lambda umo=None: {
            "agent_runner": {"config": {"model": {"fallback_provider_ids": ["fb-429-a", "fb-429-b"]}}}
        })
        self.assertEqual(read_astrbot_fallback_provider_ids(ctx_429), ("fb-429-a", "fb-429-b"))

        ctx_430_nested = NS(get_config=lambda umo=None: {
            "agent": {"config": {"model": {"fallback_provider_ids": ["fb-430-a", "fb-430-b"]}}}
        })
        self.assertEqual(read_astrbot_fallback_provider_ids(ctx_430_nested), ("fb-430-a", "fb-430-b"))

        ctx_430_dotted = NS(get_config=lambda umo=None: {
            "agent.config.model.fallback_provider_ids": ["fb-430-dotted"]
        })
        self.assertEqual(read_astrbot_fallback_provider_ids(ctx_430_dotted), ("fb-430-dotted",))

        ctx_legacy = NS(get_config=lambda umo=None: {
            "provider_settings": {"fallback_chat_models": ["fb-legacy"]}
        })
        self.assertEqual(read_astrbot_fallback_provider_ids(ctx_legacy), ("fb-legacy",))

    def _router_with_host_fallbacks(self, host_cfg, *, profile_fallback="", providers=None):
        profiles = (
            ModelTaskProfile("fixture.read", Lane.FOREGROUND, "primary", "Task", "", 10),
            ModelTaskProfile("fixture.background", Lane.BACKGROUND, "primary", "BG", profile_fallback, 10),
        )
        base_fields = tuple(
            field for field in self.registry.fields.values()
            if not field.field_id.startswith("model.fixture.")
        )
        self.registry = FieldRegistry(
            version="host-fb.v1",
            fields=base_fields + configuration_fields(profiles),
        )
        self.configuration = ConfigurationService(self.runtime, self.registry)
        ctx = NS(get_config=lambda umo=None: host_cfg)
        provider_list = providers if providers is not None else (
            self.provider("primary"),
            self.provider("fb-a"),
            self.provider("fb-b"),
        )
        router = ModelRouter(
            self.configuration,
            profiles,
            provider_list,
            default_fallback_resolver=host_fallback_provider_resolver(ctx),
        )
        gen = getattr(self, "_router_gen", 1)
        router.start(expected_generation=gen)
        self._router_gen = gen + 1
        return router

    def test_inherits_astrbot_429_and_430_fallbacks_filtered_by_capability_and_priority(self):
        # 1. AstrBot 4.29 config: inherits loaded capability-compatible fallbacks, skips unloaded.
        run = self.model_run("bg-host-fb", kind="fixture.background")
        router_429 = self._router_with_host_fallbacks({
            "agent_runner": {"config": {"model": {"fallback_provider_ids": ["missing", "fb-a", "fb-b"]}}}
        })
        plan_429 = router_429.resolve(run, self.request())
        self.assertEqual([p.binding.provider for p in plan_429.providers], ["primary", "fb-a", "fb-b"])
        self.assertEqual(
            plan_429.audit["fields"]["model.fixture.background.fallback"]["source"],
            "host_fallback",
        )

        # 2. AstrBot 4.30 config: inherits loaded fallbacks and skips providers below output ceiling.
        small_fb = replace(self.provider("fb-small"), maximum_output_tokens=5)
        router_430 = self._router_with_host_fallbacks(
            {"agent": {"config": {"model": {"fallback_provider_ids": ["fb-small", "fb-b"]}}}},
            providers=(self.provider("primary"), small_fb, self.provider("fb-b")),
        )
        plan_430 = router_430.resolve(run, self.request())
        self.assertEqual([p.binding.provider for p in plan_430.providers], ["primary", "fb-b"])

        # 3. Explicit plugin global fallback takes precedence over AstrBot host fallback.
        router_global = self._router_with_host_fallbacks(
            {"agent": {"config": {"model": {"fallback_provider_ids": ["fb-b"]}}}},
            profile_fallback="fb-a",
        )
        plan_global = router_global.resolve(run, self.request())
        self.assertEqual([p.binding.provider for p in plan_global.providers], ["primary", "fb-a"])

        # 4. Explicit task blank fallback ("") disables fallback and must NOT inherit host fallback.
        self.patch_model(kind="fixture.background", fallback="")
        plan_disabled = router_429.resolve(run, self.request())
        self.assertEqual([p.binding.provider for p in plan_disabled.providers], ["primary"])


class BackgroundTimeoutFailoverAndCircuitTests(ModelFixture, unittest.IsolatedAsyncioTestCase):
    """Generalized background failover on timeout, transport drops, empty parse, and circuit breaker."""

    def _setup_named_background_tasks(self, *, timeout_seconds=150, task_deadline_seconds=180,
                                      circuit: BackgroundProviderCircuitBreaker | None = None,
                                      budget_tokens=100):
        extra_regs = (
            TaskRegistration(TaskDefinition(
                "role.self_review", "role.self_review", "configuration.read", Lane.BACKGROUND,
                side_effect=SideEffect.NONE,
                timeout_seconds=task_deadline_seconds, max_attempts=1, concurrency=2,
            ), lambda _s, _at: Outcome.success(True)),
            TaskRegistration(TaskDefinition(
                "memory.reflect", "memory", "configuration.read", Lane.BACKGROUND,
                side_effect=SideEffect.NONE,
                timeout_seconds=max(180, 2 * timeout_seconds + 30), max_attempts=1, concurrency=2,
            ), lambda _s, _at: Outcome.success(True)),
        )
        self.registrations = self.registrations + extra_regs
        self.tasks = self.supervisor()
        self.tasks.start(expected_generation=1).unwrap()
        profiles = (
            ModelTaskProfile("fixture.read", Lane.FOREGROUND, "primary", "FG", "fallback", 10, timeout_seconds=60),
            ModelTaskProfile("fixture.background", Lane.BACKGROUND, "primary", "BG", "fallback", 10,
                             timeout_seconds=timeout_seconds, reasoning_policy="off"),
            ModelTaskProfile("role.self_review", Lane.BACKGROUND, "primary", "SR", "fallback", 10,
                             timeout_seconds=timeout_seconds, reasoning_policy="off"),
            ModelTaskProfile("memory.reflect", Lane.BACKGROUND, "primary", "MR", "fallback", 10,
                             timeout_seconds=timeout_seconds, reasoning_policy="off"),
        )
        base_fields = tuple(
            field for field in self.registry.fields.values()
            if not field.field_id.startswith("model.")
        )
        self.registry = FieldRegistry(version="bg-failover.v1", fields=base_fields + configuration_fields(profiles))
        self.configuration = ConfigurationService(self.runtime, self.registry)
        self.profiles = profiles
        self.router = ModelRouter(self.configuration, profiles, self.providers)
        self.router.start(expected_generation=1)
        ceiling = Amount(budget_tokens, budget_tokens * 10)
        self.ledger = BudgetLedger(self.runtime, BudgetPolicy(ceiling, ceiling, ceiling, ceiling, ceiling))
        self.gateway = LocalModelGateway(
            self.router, self.ledger, self.tasks,
            background_circuit=circuit or BackgroundProviderCircuitBreaker(),
        )

    def _run_with_deadline(self, task_id: str, *, kind: str, deadline_seconds: int = 180) -> TaskRun:
        now = self.clock.now()
        spec = TaskSpec(task_id, self.context, kind, "ref-" + task_id, "key-" + task_id,
                        now, now + timedelta(seconds=deadline_seconds))
        self.tasks.submit(spec).unwrap()
        claim = self.tasks.claim(Lane.BACKGROUND).unwrap().claim
        self.assertIsNotNone(claim)
        self.tasks.begin(claim).unwrap()
        task = self.tasks.read(self.context, task_id).unwrap()
        return TaskRun(self.tasks, claim, task)

    async def test_self_review_and_memory_reflect_timeout_failover_releases_held_tokens_and_records_diagnostics(self):
        # Budget ceiling = 50, reserve estimate = 30 -> only 1 hold fits at a time;
        # without releasing the timed-out primary hold, fallback would hit BudgetDeferral!
        self._setup_named_background_tasks(timeout_seconds=180, task_deadline_seconds=180, budget_tokens=50)
        observed_timeouts = []

        async def slow_primary(envelope):
            observed_timeouts.append((envelope.provider_timeout_seconds, envelope.keepalive_streaming, envelope.reasoning_policy))
            raise TimeoutError("simulated gateway timeout")

        self.responses["primary"] = slow_primary

        for task_id, kind, deadline_s in (
            ("sr-timeout-1", "role.self_review", 180),
            ("mr-timeout-1", "memory.reflect", 330),
        ):
            with self.subTest(kind=kind):
                self.called.clear()
                observed_timeouts.clear()
                # Reset circuit breaker & accounts per subtest so attempt 1 hits primary.
                self.gateway.background_circuit.record_success("primary", at=self.clock.now())
                with self.runtime.transaction() as conn:
                    conn.execute("DELETE FROM model_call_accounts")
                    conn.execute("DELETE FROM model_budget_accounts")
                run = self._run_with_deadline(task_id, kind=kind, deadline_seconds=deadline_s)
                completion = await self.gateway.generate(run, self.request())
                self.tasks.finish(run.claim, TaskResult("succeeded")).unwrap()

                self.assertEqual(completion.draft.text, "private draft")
                self.assertEqual([name for name, _ in self.called], ["primary", "fallback"])
                # Attempt 1 timeout was capped to leave >= 30s reserve within deadline!
                first_timeout, keepalive, reasoning_policy = observed_timeouts[0]
                self.assertLessEqual(first_timeout, deadline_s - BACKGROUND_FALLBACK_RESERVE_SECONDS)
                self.assertTrue(keepalive)
                self.assertEqual(reasoning_policy, "off")

                # No held_tokens leaked; timeout call settled with structured ResponseDiagnostics!
                self.assertTrue(all(a["held_tokens"] == 0 for a in self.accounts()))
                calls = self.gateway.observe(self.context, task_id).unwrap()["calls"]
                self.assertEqual(calls[0]["failure"]["code"], ModelFailure.TIMEOUT.value)
                diag = calls[0]["response_diagnostics"]
                self.assertIsNotNone(diag)
                self.assertFalse(diag["completion_present"])
                self.assertEqual(diag["finish_reason"], "missing")
                self.assertEqual(diag["parse_state"], "not_received")
                self.assertEqual(diag["error_type"], "TimeoutError")
                self.assertEqual(diag["error_code"], f"timeout_{int(round(first_timeout))}s")
                row = self.runtime.read_one("SELECT receipt_ref FROM model_calls WHERE call_id = ?", (calls[0]["call_id"],))
                self.assertTrue(is_released(row["receipt_ref"]))

    async def test_tight_budget_background_timeout_protects_primary_floor_and_scales_proportionally(self):
        # Pure split curve across ample, tight, and ultra-tight budgets.
        self.assertEqual(_background_attempt_timeout(150.0, 180.0, reserve_for_fallback=True), 150.0)
        self.assertEqual(_background_attempt_timeout(180.0, 180.0, reserve_for_fallback=True), 150.0)
        self.assertEqual(_background_attempt_timeout(150.0, 100.0, reserve_for_fallback=True), 70.0)
        self.assertEqual(_background_attempt_timeout(150.0, 75.0, reserve_for_fallback=True), 45.0)
        self.assertAlmostEqual(_background_attempt_timeout(150.0, 60.0, reserve_for_fallback=True), 36.0)
        self.assertEqual(_background_attempt_timeout(150.0, 52.8, reserve_for_fallback=True), float(BACKGROUND_PRIMARY_FLOOR_SECONDS))
        self.assertEqual(_background_attempt_timeout(150.0, 44.9, reserve_for_fallback=True), float(BACKGROUND_PRIMARY_FLOOR_SECONDS))
        self.assertEqual(_background_attempt_timeout(150.0, 40.0, reserve_for_fallback=True), float(BACKGROUND_PRIMARY_FLOOR_SECONDS))
        self.assertEqual(_background_attempt_timeout(150.0, 28.0, reserve_for_fallback=True), 28.0)
        # Never exceeds configured_timeout or remaining.
        self.assertEqual(_background_attempt_timeout(20.0, 45.0, reserve_for_fallback=True), 20.0)
        self.assertEqual(_background_attempt_timeout(150.0, 45.0, reserve_for_fallback=False), 45.0)

        # End-to-end gateway dispatch with a tight 45s remaining deadline:
        # primary receives >= 35s (not starved to 15s), and fallback still runs if primary times out.
        self._setup_named_background_tasks(timeout_seconds=150, task_deadline_seconds=180, budget_tokens=50)
        observed: list[tuple[str, float]] = []

        async def slow_primary(envelope):
            observed.append(("primary", envelope.provider_timeout_seconds))
            self.clock.advance(timedelta(seconds=envelope.provider_timeout_seconds))
            raise TimeoutError("simulated primary timeout")

        async def ok_fallback(envelope):
            observed.append(("fallback", envelope.provider_timeout_seconds))
            return ProviderResponse("generated", ModelDraft("fallback draft", ()), Amount(10, 20), "fb-tight")

        self.responses["primary"] = slow_primary
        self.responses["fallback"] = ok_fallback
        run = self._run_with_deadline("tight-budget-45s", kind="role.self_review", deadline_seconds=45)
        completion = await self.gateway.generate(run, self.request())
        self.tasks.finish(run.claim, TaskResult("succeeded")).unwrap()

        self.assertEqual(completion.draft.text, "fallback draft")
        self.assertEqual([name for name, _ in observed], ["primary", "fallback"])
        self.assertGreaterEqual(observed[0][1], float(BACKGROUND_PRIMARY_FLOOR_SECONDS))
        self.assertLessEqual(observed[0][1], 45.0)
        self.assertAlmostEqual(
            observed[0][1],
            max(float(BACKGROUND_PRIMARY_FLOOR_SECONDS), 45.0 * BACKGROUND_PRIMARY_SHARE),
            places=2,
        )
        # After primary consumes its 35s window, fallback receives the remaining ~10s budget.
        self.assertAlmostEqual(observed[1][1], 45.0 - observed[0][1], places=2)
        self.assertGreaterEqual(observed[1][1], 9.0)

    async def test_background_transport_timeout_and_socket_drop_failover_releases_hold(self):
        self._setup_named_background_tasks(budget_tokens=50)
        for error_type in sorted(TRANSIENT_TRANSPORT_ERROR_TYPES):
            with self.subTest(error_type=error_type):
                self.assertTrue(transient_transport_error_type(error_type))
                self.called.clear()
                self.gateway.background_circuit.record_success("primary", at=self.clock.now())
                with self.runtime.transaction() as conn:
                    conn.execute("DELETE FROM model_call_accounts")
                    conn.execute("DELETE FROM model_budget_accounts")
                self.responses["primary"] = ProviderResponse(
                    "unknown",
                    failure=ModelFailure.TRANSPORT,
                    diagnostics=ResponseDiagnostics(
                        completion_present=False,
                        failure=ModelFailure.TRANSPORT,
                        error_type=error_type,
                    ),
                )
                run = self._run_with_deadline(f"bg-drop-{error_type}", kind="role.self_review")
                completion = await self.gateway.generate(run, self.request())
                self.tasks.finish(run.claim, TaskResult("succeeded")).unwrap()
                self.assertEqual(completion.draft.text, "private draft")
                self.assertEqual([name for name, _ in self.called], ["primary", "fallback"])
                self.assertTrue(all(a["held_tokens"] == 0 for a in self.accounts()))

    async def test_background_empty_model_output_error_fails_over_when_visible_chars_zero(self):
        self._setup_named_background_tasks(budget_tokens=50)
        self.responses["primary"] = ProviderResponse(
            "unknown",
            failure=ModelFailure.NATIVE_PARSE,
            diagnostics=ResponseDiagnostics(
                completion_present=True,
                finish_reason="stop",
                parse_state="native_rejected",
                raw=ResponseTextSummary.from_text(""),
                failure=ModelFailure.NATIVE_PARSE,
                error_type="EmptyModelOutputError",
            ),
        )
        run = self._run_with_deadline("bg-empty-parse", kind="role.self_review")
        completion = await self.gateway.generate(run, self.request())
        self.tasks.finish(run.claim, TaskResult("succeeded")).unwrap()
        self.assertEqual(completion.draft.text, "private draft")
        self.assertEqual([name for name, _ in self.called], ["primary", "fallback"])
        self.assertTrue(all(a["held_tokens"] == 0 for a in self.accounts()))

    async def test_background_circuit_breaker_trips_deprioritizes_and_recovers_on_half_open_probe(self):
        circuit = BackgroundProviderCircuitBreaker(
            failure_threshold=2, failure_window_seconds=300.0, cooldown_seconds=240.0,
        )
        self._setup_named_background_tasks(circuit=circuit, budget_tokens=1000)
        self.responses["primary"] = lambda _env: (_ for _ in ()).throw(TimeoutError())

        async def timeout_primary(_env):
            raise TimeoutError("primary dead")

        self.responses["primary"] = timeout_primary

        # 1st & 2nd background jobs hit primary, time out, and fail over to fallback -> trips circuit!
        for idx in (1, 2):
            self.called.clear()
            run = self._run_with_deadline(f"cb-trip-{idx}", kind="role.self_review")
            completion = await self.gateway.generate(run, self.request())
            self.tasks.finish(run.claim, TaskResult("succeeded")).unwrap()
            self.assertEqual(completion.draft.text, "private draft")
            self.assertEqual([name for name, _ in self.called], ["primary", "fallback"])

        self.assertEqual(circuit.snapshot("primary", at=self.clock.now())["state"], "open")

        # 3rd background job during cooldown goes straight to fallback (zero hang on dead primary!).
        self.called.clear()
        run3 = self._run_with_deadline("cb-open-3", kind="memory.reflect")
        completion3 = await self.gateway.generate(run3, self.request())
        self.tasks.finish(run3.claim, TaskResult("succeeded")).unwrap()
        self.assertEqual(completion3.draft.text, "private draft")
        self.assertEqual([name for name, _ in self.called], ["fallback"])

        # Foreground task is NEVER affected by background circuit breaker!
        self.called.clear()
        self.responses["primary"] = ProviderResponse("generated", ModelDraft("fg primary", ()), Amount(10, 20), "fg-1")
        fg_run = self.model_run("cb-fg-unaffected", kind="fixture.read")
        fg_comp = await self.gateway.generate(fg_run, self.request())
        self.tasks.finish(fg_run.claim, TaskResult("succeeded")).unwrap()
        self.assertEqual(fg_comp.draft.text, "fg primary")
        self.assertEqual([name for name, _ in self.called], ["primary"])
        # Still open for background because foreground did not mutate background breaker.
        self.assertEqual(circuit.snapshot("primary", at=self.clock.now())["state"], "open")

        # Advance past cooldown -> half-open probe fails -> circuit immediately re-opens!
        self.clock.advance(timedelta(seconds=250))
        self.assertEqual(circuit.snapshot("primary", at=self.clock.now())["state"], "half_open")
        self.called.clear()
        self.responses["primary"] = timeout_primary
        run_probe_fail = self._run_with_deadline("cb-probe-fail", kind="role.self_review")
        comp_probe_fail = await self.gateway.generate(run_probe_fail, self.request())
        self.tasks.finish(run_probe_fail.claim, TaskResult("succeeded")).unwrap()
        self.assertEqual(comp_probe_fail.draft.text, "private draft")
        self.assertEqual([name for name, _ in self.called], ["primary", "fallback"])
        self.assertEqual(circuit.snapshot("primary", at=self.clock.now())["state"], "open")

        # Advance past second cooldown -> verify only 1 concurrent half-open probe is admitted,
        # and once probe succeeds, circuit closes & restores primary cache affinity!
        self.clock.advance(timedelta(seconds=250))
        ordered_1, probed_1 = circuit.prioritize(tuple(enumerate(self.providers)), at=self.clock.now())
        self.assertEqual([p.binding.provider for _, p in ordered_1], ["primary", "fallback"])
        self.assertEqual(probed_1, frozenset({"primary"}))
        # Second concurrent caller while probe_in_flight sees primary deprioritized.
        ordered_2, probed_2 = circuit.prioritize(tuple(enumerate(self.providers)), at=self.clock.now())
        self.assertEqual([p.binding.provider for _, p in ordered_2], ["fallback", "primary"])
        self.assertEqual(probed_2, frozenset())
        circuit.release_probe("primary")

        self.called.clear()
        self.responses["primary"] = ProviderResponse("generated", ModelDraft("recovered primary", ()), Amount(10, 20), "bg-rec")
        run4 = self._run_with_deadline("cb-probe-4", kind="role.self_review")
        completion4 = await self.gateway.generate(run4, self.request())
        self.tasks.finish(run4.claim, TaskResult("succeeded")).unwrap()
        self.assertEqual(completion4.draft.text, "recovered primary")
        self.assertEqual([name for name, _ in self.called], ["primary"])
        self.assertEqual(circuit.snapshot("primary", at=self.clock.now())["state"], "closed")

        # When both primary and fallback are half-open and primary succeeds on attempt 0,
        # fallback's unused probe slot must be cleanly released (no stuck probe_in_flight).
        for provider_name in ("primary", "fallback"):
            circuit.record_failure(provider_name, at=self.clock.now())
            circuit.record_failure(provider_name, at=self.clock.now())
        self.clock.advance(timedelta(seconds=250))
        self.called.clear()
        run5 = self._run_with_deadline("cb-dual-probe-5", kind="role.self_review")
        completion5 = await self.gateway.generate(run5, self.request())
        self.tasks.finish(run5.claim, TaskResult("succeeded")).unwrap()
        self.assertEqual(completion5.draft.text, "recovered primary")
        self.assertEqual([name for name, _ in self.called], ["primary"])
        self.assertEqual(circuit.snapshot("primary", at=self.clock.now())["state"], "closed")
        self.assertFalse(circuit.snapshot("fallback", at=self.clock.now())["probe_in_flight"])


class ProviderKeepaliveReasoningAndHttpxTimeoutTests(ModelFixture, unittest.IsolatedAsyncioTestCase):
    """Verify background SSE keepalive + NotImplementedError fallback, reasoning downgrade, and httpx.Timeout."""

    def _make_openai_adapter(self, *, model="glm-5.3-flash", api_base="https://open.bigmodel.cn/api/paas/v4",
                             streaming=False, custom_extra_body=None):
        from astrbot.core.agent.tool import FunctionTool, ToolSet as AstrToolSet
        from astrbot.core.provider.sources.openai_source import ProviderOpenAIOfficial

        state = NS(calls=[], with_options_calls=[], behavior=None, stream_behavior=None)

        class _TimeoutClient:
            def __init__(self, max_retries=2, timeout=None):
                self.max_retries = max_retries
                self.timeout = timeout
                self.state = state
                self.base_url = NS(host="api.example.invalid")
                self.chat = NS(completions=NS(create=self._create))

            def with_options(self, *, max_retries=None, timeout=None):
                state.with_options_calls.append({"max_retries": max_retries, "timeout": timeout})
                return _TimeoutClient(
                    max_retries=self.max_retries if max_retries is None else max_retries,
                    timeout=timeout,
                )

            async def _create(self, **kwargs):
                state.calls.append(dict(kwargs))
                if kwargs.get("stream"):
                    return await state.stream_behavior(kwargs)
                return await state.behavior(kwargs)

        cfg = {
            "id": "test-openai",
            "type": "openai_chat_completion",
            "model": model,
            "key": ["sk-test-not-a-real-key"],
            "api_base": api_base,
        }
        if custom_extra_body is not None:
            cfg["custom_extra_body"] = dict(custom_extra_body)
        native = ProviderOpenAIOfficial(cfg, {})
        native.client = _TimeoutClient()
        context = NS(get_provider_by_id=lambda pid: native if pid == "test-openai" else None)
        adapter = AstrBotTextProvider(
            context,
            bridge=NS(verify_role=AsyncMock(return_value=True)),
            binding=ProviderBinding("model.text", "test-openai", "4.29.4", provider_fingerprint(native)),
            provider_id="test-openai",
            version="4.29.4",
            provider_type=ProviderOpenAIOfficial,
            function_tool_type=FunctionTool,
            tool_set_type=AstrToolSet,
            tariff=UsageTariff(3, 1, 9),
            maximum_output_tokens=16384,
            streaming=streaming,
        )
        return adapter, native, state

    async def test_background_keepalive_streams_even_when_model_streaming_false_and_aligns_httpx_timeout(self):
        from tests.segmentation_stream_support import ScriptedStream, USAGE, chunk

        adapter, _native, state = self._make_openai_adapter(model="glm-5.3-flash", streaming=False)

        async def stream_ok(_kwargs):
            return ScriptedStream([
                chunk(content='{"items":'),
                chunk(content='[{"title":"ok"}]}'),
                chunk(finish="stop"),
                chunk(usage=USAGE),
            ])

        state.stream_behavior = stream_ok
        req = replace(self.request(), output_format="calendar_planning", response_format="json_object")
        env = ModelEnvelope(
            req, "task prompt", 256, "cfg",
            before_dispatch=lambda: None,
            provider_timeout_seconds=150.0,
            keepalive_streaming=True,
            reasoning_policy="off",
        )
        result = await adapter.generate(env)

        self.assertEqual(result.status, "generated")
        self.assertEqual(result.draft.text, '{"items":[{"title":"ok"}]}')
        # Keep-alive enabled SSE even though model.streaming == False!
        self.assertEqual(len(state.calls), 1)
        self.assertTrue(state.calls[0].get("stream"))
        # GLM reasoning_policy="off" injected thinking: {"type": "disabled"} via extra_body!
        self.assertEqual(state.calls[0].get("extra_body", {}).get("thinking"), {"type": "disabled"})
        # Inner httpx.Timeout aligned with provider_timeout_seconds=150.0 and connect=10.0!
        self.assertEqual(len(state.with_options_calls), 1)
        opt = state.with_options_calls[0]
        self.assertEqual(opt["max_retries"], 0)
        self.assertIsInstance(opt["timeout"], httpx.Timeout)
        self.assertEqual(opt["timeout"].read, 150.0)
        self.assertEqual(opt["timeout"].connect, 10.0)

    async def test_openai_keepalive_falls_back_to_non_streaming_on_not_implemented(self):
        from openai.types.chat import ChatCompletion, ChatCompletionMessage
        from openai.types.chat.chat_completion import Choice
        from openai.types.completion_usage import CompletionUsage

        adapter, native, state = self._make_openai_adapter(model="gpt-4o-mini", streaming=False)

        async def raise_not_impl(*_args, **_kwargs):
            raise NotImplementedError("sse disabled")
            yield  # pragma: no cover

        native._query_stream = raise_not_impl

        async def sync_ok(_kwargs):
            return ChatCompletion(
                id="chatcmpl-sync-1",
                choices=[Choice(finish_reason="stop", index=0, message=ChatCompletionMessage(
                    role="assistant", content='{"items":[{"title":"sync"}]}',
                ))],
                created=1,
                model="gpt-4o-mini",
                object="chat.completion",
                usage=CompletionUsage(prompt_tokens=20, completion_tokens=10, total_tokens=30),
            )

        state.behavior = sync_ok
        req = replace(self.request(), output_format="calendar_planning", response_format="json_object")
        env = ModelEnvelope(
            req, "task prompt", 256, "cfg",
            before_dispatch=lambda: None,
            provider_timeout_seconds=120.0,
            keepalive_streaming=True,
            reasoning_policy="off",
        )
        result = await adapter.generate(env)

        self.assertEqual(result.status, "generated")
        self.assertEqual(result.draft.text, '{"items":[{"title":"sync"}]}')
        self.assertEqual(len(state.calls), 1)
        self.assertFalse(state.calls[0].get("stream"))

    async def test_reasoning_policy_maps_qwen_and_openai_and_downgrades_on_unsupported_relay(self):
        from openai.types.chat import ChatCompletion, ChatCompletionMessage
        from openai.types.chat.chat_completion import Choice
        from openai.types.completion_usage import CompletionUsage

        def _completion(content='{"items":[]}', model="qwen3-max"):
            return ChatCompletion(
                id="chatcmpl-r-1",
                choices=[Choice(finish_reason="stop", index=0, message=ChatCompletionMessage(
                    role="assistant", content=content,
                ))],
                created=1, model=model, object="chat.completion",
                usage=CompletionUsage(prompt_tokens=20, completion_tokens=5, total_tokens=25),
            )

        # 1. Qwen relay rejects enable_thinking with HTTP 400 -> automatic single-attempt downgrade succeeds!
        qwen_adapter, _native, qwen_state = self._make_openai_adapter(
            model="qwen3-max", api_base="https://dashscope.aliyuncs.com/compatible-mode/v1", streaming=False,
        )

        async def reject_thinking_then_ok(kwargs):
            if "enable_thinking" in (kwargs.get("extra_body") or {}):
                raise _HttpStatusError(400, "unknown parameter: enable_thinking")
            return _completion()

        qwen_state.behavior = reject_thinking_then_ok
        req = replace(self.request(), output_format="calendar_planning", response_format="json_object")
        env = ModelEnvelope(
            req, "task prompt", 256, "cfg",
            before_dispatch=lambda: None, keepalive_streaming=False, reasoning_policy="off",
        )
        result = await qwen_adapter.generate(env)
        self.assertEqual(result.status, "generated")
        self.assertEqual(len(qwen_state.calls), 2)
        self.assertIs(qwen_state.calls[0].get("extra_body", {}).get("enable_thinking"), False)
        self.assertNotIn("enable_thinking", qwen_state.calls[1].get("extra_body", {}))

        # 2. OpenAI o3 receives reasoning_effort="low" (and "inherit" sends nothing).
        o3_adapter, _o3_native, o3_state = self._make_openai_adapter(
            model="o3-mini", api_base="https://api.openai.com/v1", streaming=False,
        )
        o3_state.behavior = lambda _kwargs: asyncio.sleep(0, result=_completion(model="o3-mini"))
        env_o3 = ModelEnvelope(
            req, "task prompt", 256, "cfg",
            before_dispatch=lambda: None, keepalive_streaming=False, reasoning_policy="off",
        )
        await o3_adapter.generate(env_o3)
        first_call = o3_state.calls[-1]
        sent_effort = first_call.get("reasoning_effort") or first_call.get("extra_body", {}).get("reasoning_effort")
        self.assertEqual(sent_effort, "low")

        env_inherit = replace(env_o3, reasoning_policy="inherit")
        await o3_adapter.generate(env_inherit)
        second_call = o3_state.calls[-1]
        self.assertNotIn("reasoning_effort", second_call)
        self.assertNotIn("reasoning_effort", second_call.get("extra_body", {}))

        # 3. Explicit provider custom_extra_body is 100% respected under inherit and smart,
        #    while explicit "off" overrides per-call without mutating self.config!
        glm_custom, _glm_native, glm_state = self._make_openai_adapter(
            model="glm-5.3-flash", custom_extra_body={"thinking": {"type": "enabled"}}, streaming=False,
        )
        glm_state.behavior = lambda _kwargs: asyncio.sleep(0, result=_completion(model="glm-5.3-flash"))
        await glm_custom.generate(replace(env, reasoning_policy="inherit"))
        self.assertEqual(glm_state.calls[-1].get("extra_body", {}).get("thinking"), {"type": "enabled"})
        await glm_custom.generate(replace(env, reasoning_policy="smart"))
        self.assertEqual(glm_state.calls[-1].get("extra_body", {}).get("thinking"), {"type": "enabled"})
        await glm_custom.generate(replace(env, reasoning_policy="off"))
        self.assertEqual(glm_state.calls[-1].get("extra_body", {}).get("thinking"), {"type": "disabled"})
        self.assertEqual(glm_custom.config["custom_extra_body"]["thinking"], {"type": "enabled"})

    def test_background_reasoning_policy_resolver_and_not_sent_contract(self):
        resolver = background_reasoning_policy_resolver(lambda: {
            "model": {"background_reasoning_policy": "minimal", "reasoning_policies": {"role.self_review": "inherit"}}
        })
        self.assertEqual(resolver(None, self_review_profile("p")), "inherit")
        self.assertEqual(resolver(None, reflection_profile("p")), "minimal")
        fg = ModelTaskProfile("conversation.reply", Lane.FOREGROUND, "p", "reply")
        self.assertIsNone(resolver(None, fg))
        # ReadTimeout is still NOT treated as definitely_not_sent (accounting safety preserved).
        self.assertFalse(definitely_not_sent(httpx.ReadTimeout("read timeout")))

    async def test_stream_first_chunk_telemetry_recorded_on_transcript_and_native_accumulator(self):
        from companion_v2.adapters.astrbot.streaming import NativeStreamAccumulator, StreamTranscript
        from tests.segmentation_stream_support import ScriptedStream, USAGE, chunk

        async def _fake_create(**_kwargs):
            return ScriptedStream([chunk(content="hi"), chunk(finish="stop"), chunk(usage=USAGE)])

        client = NS(chat=NS(completions=NS(create=_fake_create)))
        transcript = StreamTranscript(client)

        class _Native:
            async def _query_stream(self, _payload, _tools, request_max_retries=1):
                stream = await self.client.chat.completions.create(stream=True)
                async for _item in stream:
                    pass
                yield NS(is_chunk=False, completion_text="hi")

        native = _Native()
        await transcript.query(native, {}, None)
        self.assertIsNotNone(transcript.first_chunk_ms)
        self.assertGreaterEqual(transcript.first_chunk_ms, 0.0)
        self.assertEqual(transcript.chunks, 3)

        acc = NativeStreamAccumulator()

        class _NativeStream:
            async def _query_stream(self, _payload, _tools, request_max_retries=1):
                yield NS(is_chunk=True, id="n-1", completion_text="hello")
                yield NS(is_chunk=False, id="n-1", completion_text="hello")

        await acc.query(_NativeStream(), {}, None)
        self.assertIsNotNone(acc.first_chunk_ms)
        self.assertGreaterEqual(acc.first_chunk_ms, 0.0)
        self.assertEqual(acc.chunks, 2)


if __name__ == "__main__":
    unittest.main()
