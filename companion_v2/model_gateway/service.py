"""A local asynchronous gateway that never retries an unknown model invocation."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace
from datetime import timedelta
import inspect
import json
from logging import getLogger
import math
from time import perf_counter
from uuid import uuid4

from companion_v2.conversation.foreground import BackgroundPromptTrigger, ModelDraft, PromptRequest
from companion_v2.execution.models import Lane, TaskContext, TaskDeferred, TaskError, digest, encode, require, stamp
from companion_v2.execution.runner import TaskRun
from companion_v2.execution.sap_json_repair import format_validation_feedback
from companion_v2.execution.service import TaskSupervisor, outcome
from companion_v2.role_profile.task_reference import TaskRoleReference
from companion_v2.sources.repositories import SourceRepository
from companion_v2.sources.dependencies import validation_batch

from .background_circuit import BackgroundProviderCircuitBreaker
from .budget import BudgetDeferral, BudgetLedger
from .failures import ModelFailure, is_permanent_model_config_error, routing_change_signature
from .media_budget import ImageHistoryBudgetPolicy
from .models import (MAX_MODEL_OUTPUT_TOKENS, MAX_TOOL_CATALOG, RELEASE_WITHOUT_USAGE, Amount, LocalProvider,
                     ModelCompletion, ModelEnvelope, ProviderResponse, ToolSpec)
from .refusal import matches_refusal_text
from .routing import ModelRouter
from .response_diagnostics import ResponseDiagnostics, checked_response_diagnostics


logger = getLogger(__name__)
PROACTIVE_PROMPT_SNAPSHOT_LIMIT = 10
# Background tasks use the self-page role profile as their role reference.
# Conversation and image safety review keep their own captured instructions.
TASK_ROLE_REFERENCE_KINDS = frozenset({
    "conversation.poke_reply",
    "proactive.plan", "proactive.compose", "proactive.judge",
    "role.journal.diary", "role.journal.dream", "role.journal.derive", "role.journal.select",
    "role.self_review", "role.growth.progress",
    "role.expression.learn", "role.expression.review", "role.expression.contact_review",
    "role.state.maintain", "role.reading.consume",
    "calendar.plan", "memory.reflect",
    "screen.interpretation",
    "content.authoring.draft",
    "image.prompt_authoring",
    "conversation.image_narration", "conversation.video_narration",
    "conversation.context_image_caption",
})
# Output formats whose owner checks the parts that arrived whole, so a body cut off
# by the model's output ceiling is still worth handing to it. Every other format
# needs a whole result and hears the ceiling's own code instead. The private memory
# owner is not listed: it has always received its raw body through the capture path.
CEILING_BODY_FORMATS = frozenset({"calendar_planning"})
# 本地估算越界是可测的确定性结论，不是"估不出来"：把 adapter 的这两个 code 原样交给
# 任务台账，运维才分得清该调输入上限还是输出上限（由 provider._estimate 产出）。
PROVIDER_LIMIT_CODES = frozenset({"host_model_limit_input", "host_model_limit_output"})
# 与 expression/learning.py 的 (9, 5) 同一口径：可见正文的 token 由字符数折算，
# 不用 provider 的 output_tokens —— 它在不同 adapter 上是否包含思考并不一致。
CHARS_PER_TOKEN = 1.8
# 有界审计：只回答"发生过多少次升限重试、结果如何"，不参与任何判定。
CEILING_RETRY_AUDIT_KEY = "model.output_ceiling_retry.v1"
CEILING_RETRY_AUDIT_LIMIT = 32
# 重试时不能被预算/估算拒绝"接管"：任务已经有一次确定的截断结论，把它改成延期
# 等于让调度器挂起一批已知结果的活。这些 code 一律回到 model_output_truncated。
CEILING_RETRY_REFUSAL_CODES = frozenset({
    "model_budget_exhausted", "model_budget_soft_deferred", "model_estimation_failed",
    "host_model_limit_input", "host_model_limit_output",
})
CONTEXT_BLOCKING_TASK_CODES = frozenset({
    "host_persona_changed",
    "host_persona_window_unbound",
    "host_persona_unmapped",
    "host_persona_unavailable",
    "role_binding_changed",
    "host_account_offline",
    "host_platform_unavailable",
    "host_route_changed",
    "host_conversation_missing",
    "host_conversation_changed",
})
_PERSONA_MISMATCH_CODES = frozenset({
    "host_persona_changed",
    "host_persona_window_unbound",
    "host_persona_unmapped",
    "host_persona_unavailable",
    "role_binding_changed",
    "host_conversation_missing",
    "host_conversation_changed",
})
_ACCOUNT_OFFLINE_CODES = frozenset({"host_account_offline", "host_platform_unavailable"})
_CONNECT_TIMEOUT_TYPES = frozenset({"ConnectTimeout", "PoolTimeout"})
_CONNECT_FAILED_TYPES = frozenset({"ConnectError", "UnsupportedProtocol"})
ACCOUNT_OFFLINE_DEFER_SECONDS = 15.0
TRANSIENT_UPSTREAM_FALLBACK_STATUSES = frozenset({408, 429, 500, 502, 503, 504, 520, 521, 522, 524, 530})
BACKGROUND_FALLBACK_MIN_SECONDS = 5
BACKGROUND_FALLBACK_RESERVE_SECONDS = 30
BACKGROUND_PRIMARY_FLOOR_SECONDS = 35
BACKGROUND_PRIMARY_SHARE = 0.6


def _background_attempt_timeout(
    configured_timeout: float,
    remaining: float,
    *,
    reserve_for_fallback: bool,
) -> float:
    """Compute per-attempt timeout for background calls without starving primary under tight deadlines.

    With comfortable remaining budget (``>= 75s``), preserves the full
    ``BACKGROUND_FALLBACK_RESERVE_SECONDS`` (30s) for fallback attempts. Under tighter
    windows, allocates at least ``min(configured_timeout, remaining, max(35s, remaining * 0.6))``
    to the primary attempt so large-context reasoning models are never truncated to ~15s.
    """
    capped = min(float(configured_timeout), float(remaining))
    if not reserve_for_fallback:
        return capped
    primary_floor = min(
        capped,
        max(float(BACKGROUND_PRIMARY_FLOOR_SECONDS), float(remaining) * BACKGROUND_PRIMARY_SHARE),
    )
    reserve_split = float(remaining) - float(BACKGROUND_FALLBACK_RESERVE_SECONDS)
    return min(capped, max(reserve_split, primary_floor))
BACKGROUND_TRANSIENT_TRANSPORT_ERRORS = frozenset({
    "ReadTimeout", "WriteTimeout", "APITimeoutError",
    "APIConnectionError", "RemoteProtocolError",
})
BACKGROUND_EMPTY_PARSE_ERRORS = frozenset({"EmptyModelOutputError"})
_NON_STRUCTURED_RETRY_FORMATS = frozenset({"conversation", "memory_reflection", "proactive_prose"})


def is_background_structured_format(output_format: object) -> bool:
    """Return True for every non-interactive structured JSON background format.

    Interactive foreground ``conversation`` and raw-capture ``memory_reflection``
    (which owns its own durable repair queue) are excluded; all other host
    structured formats automatically qualify for same-channel format retry before
    falling back to another provider.
    """
    return (
        isinstance(output_format, str)
        and bool(output_format)
        and output_format not in _NON_STRUCTURED_RETRY_FORMATS
    )


BACKGROUND_WIRE_RETRY_FORMATS = frozenset({
    "calendar_planning",
    "proactive_contact",
    "proactive_plan",
    "role_expression_learning",
    "role_expression_review",
    "poke_reply",
    "role_self_review",
    "role_growth_progress",
    "journal",
    "journal_derivatives",
    "journal_selection",
    "role_reading",
    "content_authoring",
    "image_review",
    "screen_interpretation",
})
BACKGROUND_VALIDATION_RETRY_FORMATS = frozenset({
    "calendar_planning", "role_state", "phone_action", *BACKGROUND_WIRE_RETRY_FORMATS,
})
MAX_BACKGROUND_VALIDATION_RETRIES = 1
VALIDATION_RETRY_MIN_SECONDS = 5


def _classify_not_started(attempts: list[dict]) -> tuple[str, str, dict]:
    """Classify sanitized ``not_started`` attempt diagnostics into cause, hint, and details."""
    chosen = None
    for item in attempts:
        if item.get("task_error_code") in CONTEXT_BLOCKING_TASK_CODES:
            chosen = item
            break
    if chosen is None:
        for item in attempts:
            if (item.get("task_error_code") or item.get("status_code") is not None
                    or item.get("error_type")):
                chosen = item
                break
    if chosen is None and attempts:
        chosen = attempts[-1]
    chosen = chosen or {}
    task_error_code = chosen.get("task_error_code")
    status_code = chosen.get("status_code")
    error_type = chosen.get("error_type")

    if task_error_code in _PERSONA_MISMATCH_CODES:
        cause = "persona_binding_mismatch"
        hint = "会话人格与陪伴角色映射不一致或已切换；请到「陪伴小屋 → 账号与会话」核对角色映射，或在聊天窗口 /reset 后重载插件"
    elif task_error_code == "staging_provider_missing":
        cause = "provider_config_changed"
        hint = "配置的模型提供方不存在（可能已被删除或改名）；请到「宿主管理」重新绑定模型提供方"
    elif task_error_code == "host_provider_changed":
        cause = "provider_config_changed"
        hint = "模型 Provider 配置或模型 ID 在运行期间变更；请检查「模型与连接」配置并重载插件"
    elif task_error_code in _ACCOUNT_OFFLINE_CODES:
        cause = "host_account_offline"
        hint = "Bot 协议端账号当前离线或尚未连上，待重连后会自动恢复"
    elif error_type in _CONNECT_TIMEOUT_TYPES:
        cause = "connect_timeout"
        hint = "连接模型接口超时（请求尚未发出），请检查代理或中转站连通性并适当调大超时"
    elif error_type in _CONNECT_FAILED_TYPES:
        cause = "connect_failed"
        hint = "无法连接到模型接口（DNS/端口/代理失败），请检查 API Base URL 与代理设置"
    elif status_code == 404:
        cause = "model_or_endpoint_not_found"
        hint = "上游返回 HTTP 404（常见为模型 ID 填写错误或接口路径不对），请核对模型名与 Provider 地址"
    elif status_code in (401, 403):
        cause = "provider_auth_rejected"
        hint = "上游返回 HTTP 401/403（API Key 无效、过期或无权限），请检查提供商密钥"
    elif status_code in (400, 405, 415, 422):
        cause = "provider_request_rejected"
        hint = "上游返回 HTTP 400/422 等请求拒绝（参数或模型名不被支持），请核对模型配置"
    else:
        cause = "preparation_or_prestart_failed"
        hint = "模型请求在发送前准备失败，请结合上方 provider 警告日志核对模型与会话配置"

    details: dict[str, object] = {"cause": cause, "hint": hint, "attempts": len(attempts)}
    if chosen.get("provider"):
        details["provider"] = chosen["provider"]
    if chosen.get("model"):
        details["model"] = chosen["model"]
    if task_error_code:
        details["task_error_code"] = task_error_code
    if type(status_code) is int:
        details["status_code"] = status_code
    if error_type:
        details["upstream_error_type"] = error_type
    return cause, hint, details
# 一轮网关调用最多派发 3 次：provider 链本身 1 次 + 合同回退 1 次 + 升限重试 1 次
# （没有备用 provider 或没发生合同回退时是 2 次）。owner 对同一学习轮还有一次
# 整轮降载重试，所以同一任务叠加后的上界是 2 × 3 = 6 次。


@dataclass(frozen=True)
class CeilingRetryPolicy:
    """思考型截断的升限重试阈值；只在构造网关时注入，不新增用户可见配置。

    ``visible_ratio`` 是"可见正文 token / 声明上限"的百分比：思考模型只留下
    个位数百分比，真正需要更长正文的模型会写满接近上限。把它做成
    ``StagingConfiguration`` 字段会扰动 pinned profile 的指纹，因此本版只保留
    构造函数注入点。
    """

    enabled: bool = True
    visible_ratio: int = 15
    factor: int = 4
    min_seconds: int = 30
    finish_reserve_seconds: int = 30
    max_dispatches_per_task: int = 2

    def __post_init__(self):
        if type(self.enabled) is not bool:
            raise ValueError("ceiling retry needs an explicit switch")
        if type(self.visible_ratio) is not int or not 1 <= self.visible_ratio <= 100:
            raise ValueError("the visible-output ratio must be a bounded percentage")
        if type(self.factor) is not int or not 2 <= self.factor <= 8:
            raise ValueError("the raised ceiling factor must stay bounded")
        if type(self.min_seconds) is not int or self.min_seconds < 1:
            raise ValueError("ceiling retry needs a positive time budget")
        if type(self.finish_reserve_seconds) is not int or self.finish_reserve_seconds < 0:
            raise ValueError("ceiling retry must reserve nonnegative finishing time")
        if type(self.max_dispatches_per_task) is not int or self.max_dispatches_per_task < 1:
            raise ValueError("ceiling retry max_dispatches_per_task must be >= 1")


def _visible_tokens(text: str) -> int:
    return math.ceil(len(text) / CHARS_PER_TOKEN)


@dataclass(frozen=True)
class _CeilingRetry:
    """The second attempt's only differences: a wider ceiling and its own round."""

    envelope: ModelEnvelope
    provider: LocalProvider
    provider_position: int
    timeout_seconds: float
    visible_tokens: int
    visible_chars: int
    floor: int
    raised: int


class _CeilingCut(Exception):
    """A captured body cut by the declared ceiling; the gateway may retry it wider."""

    def __init__(self, retry: _CeilingRetry):
        super().__init__("the output ceiling cut this result before its contract was complete")
        self.retry = retry


class _PhoneFormatRejected(Exception):
    def __init__(self, provider_position: int, timeout_seconds: float):
        self.provider_position = provider_position
        self.timeout_seconds = timeout_seconds


class _BackgroundFormatRejected(Exception):
    def __init__(self, provider_position: int, timeout_seconds: float, providers: tuple = ()):
        self.provider_position = provider_position
        self.timeout_seconds = timeout_seconds
        self.providers = providers


class BackgroundValidationError(Exception):
    """Structured parse/schema validation error returned by a background task validator."""

    def __init__(self, original: Exception, feedback: str, *, parsed_json: bool = False):
        super().__init__(feedback)
        self.original = original
        self.feedback = feedback
        self.parsed_json = bool(parsed_json)


def _redact_prompt_media(value):
    if isinstance(value, list):
        return [_redact_prompt_media(item) for item in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for key, item in value.items():
        if key == "image_url" and isinstance(item, dict):
            image = dict(item)
            if isinstance(image.get("url"), str) and image["url"].startswith("data:"):
                image["url"] = "[inline image payload omitted]"
            result[key] = _redact_prompt_media(image)
        elif key in ("input_audio", "video_data") and isinstance(item, dict):
            media = dict(item)
            if "data" in media:
                media["data"] = f"[{key} payload omitted]"
            result[key] = _redact_prompt_media(media)
        else:
            result[key] = _redact_prompt_media(item)
    return result


class LocalModelGateway:
    def __init__(self, router: ModelRouter, ledger: BudgetLedger, tasks: TaskSupervisor, *,
                 ceiling_retry: CeilingRetryPolicy | None = None,
                 image_history_budget: ImageHistoryBudgetPolicy | None = None,
                 background_circuit: BackgroundProviderCircuitBreaker | None = None):
        if router.configuration.runtime is not tasks.runtime or ledger.runtime is not tasks.runtime:
            raise ValueError("gateway components must share the original runtime")
        policy = CeilingRetryPolicy() if ceiling_retry is None else ceiling_retry
        if not isinstance(policy, CeilingRetryPolicy):
            raise ValueError("ceiling retry policy must be explicit")
        image_budget = ImageHistoryBudgetPolicy() if image_history_budget is None else image_history_budget
        if not isinstance(image_budget, ImageHistoryBudgetPolicy):
            raise ValueError("image history budget policy must be explicit")
        circuit = BackgroundProviderCircuitBreaker() if background_circuit is None else background_circuit
        if not isinstance(circuit, BackgroundProviderCircuitBreaker):
            raise ValueError("background circuit breaker must be explicit")
        self.router = router
        self.ledger = ledger
        self.tasks = tasks
        self.ceiling_retry = policy
        self.image_history_budget = image_budget
        self.background_circuit = circuit
        self.runtime = tasks.runtime
        self.role_reference = TaskRoleReference(self.runtime)

    def image_session(self, run, invocation):
        from .images import ImageModelSession
        return ImageModelSession(self, run, invocation)

    async def generate(self, run: TaskRun, request: PromptRequest, *,
                       allow_ceiling_retry: bool | None = None) -> ModelCompletion:
        """Open this task's one model session and generate its first round.

        ``open_session`` records the task's single ``model_requests`` row before
        any dispatch and never releases it, so this method may be called at most
        once per task: a second call fails with ``model_request_already_started``
        rather than re-dispatching an invocation whose outcome may already be
        unknown. An owner that wants a bounded retry gets it inside the provider
        chain (one contract fallback, one raised ceiling), never by calling
        ``generate`` again for the same run.
        """
        session = self.open_session(run, request)
        # open_session may replace the captured persona with the task role
        # reference. Continue with the exact request frozen into the plan so
        # ModelSession's first-round context check compares like with like.
        original = session.plan.envelope.original
        retry_format = (is_background_structured_format(original.output_format)
                        and session.plan.audit["profile"]["lane"] == Lane.BACKGROUND.value)
        return await session.generate(original, allow_ceiling_retry=allow_ceiling_retry,
                                      allow_background_format_retry=retry_format)

    async def generate_with_validation_retry(
        self,
        run: TaskRun,
        request: PromptRequest,
        validator,
        *,
        max_validation_retries: int = MAX_BACKGROUND_VALIDATION_RETRIES,
        allow_ceiling_retry: bool | None = None,
        before_retry=None,
    ):
        """Generate and validate a non-interactive background structured payload with <= 1 retry.

        Strictly forbidden for interactive foreground conversation turns. When native
        strict ``json_schema`` is not enforced (or was downgraded by an upstream
        provider/proxy) and schema/parse validation still fails after SAP repair,
        performs at most one bounded retry passing concise error feedback in
        ``user_instruction`` (preserving the static system prompt prefix).
        """
        registration = run.supervisor.registrations.get(run.task.spec.kind)
        is_background_lane = (
            registration is not None and registration.definition.lane is Lane.BACKGROUND
        )
        if (not is_background_structured_format(request.output_format)
                or not is_background_lane):
            raise ValueError(
                "bounded validation retries are permitted strictly for non-interactive background structured tasks"
            )
        if (type(max_validation_retries) is not int
                or not 0 <= max_validation_retries <= MAX_BACKGROUND_VALIDATION_RETRIES):
            raise ValueError(
                f"max_validation_retries must be between 0 and {MAX_BACKGROUND_VALIDATION_RETRIES}"
            )

        session = self.open_session(run, request)
        base_request = session.plan.envelope.original
        completion = await session.generate(
            base_request,
            allow_ceiling_retry=allow_ceiling_retry,
            allow_background_format_retry=(max_validation_retries > 0),
        )
        first_error: BackgroundValidationError | None = None
        try:
            validated = validator(completion)
            return completion, validated
        except BackgroundValidationError as caught:
            first_error = caught
        except BaseException:
            await asyncio.to_thread(self.ledger.discard, completion.call_id)
            raise
        assert first_error is not None

        def _round_stats():
            row = self.runtime.read_one(
                "SELECT COUNT(*) AS n, COALESCE(MAX(round_no), -1) AS max_round "
                "FROM model_rounds WHERE task_id = ?",
                (run.task.task_id,),
            )
            dispatched_row = self.runtime.read_one(
                "SELECT COUNT(*) AS n FROM model_calls WHERE task_id = ? AND state != 'not_started'",
                (run.task.task_id,),
            )
            dispatched = int(dispatched_row["n"]) if dispatched_row is not None else 0
            return (int(row["n"]), int(row["max_round"]), dispatched) if row is not None else (0, -1, dispatched)

        round_count, max_round, dispatched_count = await asyncio.to_thread(_round_stats)
        strict_schema_enforced = (
            base_request.response_format == "json_schema"
            and not completion.response_format_downgraded
        )
        downgraded_or_unconstrained = (
            completion.response_format_downgraded
            or base_request.response_format == "text"
        )
        eligible_for_retry = (
            max_validation_retries > 0
            and round_count <= 1
            and dispatched_count < self.ceiling_retry.max_dispatches_per_task
            and completion.usage_known
            and not strict_schema_enforced
            and (downgraded_or_unconstrained or first_error.parsed_json or base_request.output_format == "phone_action")
        )
        if not eligible_for_retry:
            await asyncio.to_thread(
                self.ledger.discard,
                completion.call_id,
                failure=ModelFailure.WIRE_DECODE,
                observed_at=self.tasks.now(),
            )
            raise first_error.original from None

        if before_retry is not None:
            try:
                guard_result = before_retry()
                if inspect.isawaitable(guard_result):
                    await guard_result
            except BaseException:
                await asyncio.to_thread(self.ledger.discard, completion.call_id)
                raise

        try:
            remaining = (run.validate().spec.deadline_at - self.tasks.now()).total_seconds()
        except BaseException:
            await asyncio.to_thread(self.ledger.discard, completion.call_id)
            raise

        timeout_seconds = min(
            float(session.plan.audit["timeout_seconds"]),
            remaining - VALIDATION_RETRY_MIN_SECONDS,
        )
        if timeout_seconds < VALIDATION_RETRY_MIN_SECONDS:
            await asyncio.to_thread(
                self.ledger.discard,
                completion.call_id,
                failure=ModelFailure.WIRE_DECODE,
                observed_at=self.tasks.now(),
            )
            raise first_error.original from None

        await asyncio.to_thread(
            self.ledger.discard,
            completion.call_id,
            failure=ModelFailure.WIRE_DECODE,
            observed_at=self.tasks.now(),
        )
        feedback = format_validation_feedback(first_error.feedback)
        retry_user_instruction = (
            (base_request.user_instruction + "\n\n" + feedback)
            if base_request.user_instruction else feedback
        )
        retry_request = replace(base_request, user_instruction=retry_user_instruction)
        retry_round = max_round + 1
        retry_envelope = replace(session.plan.envelope, original=retry_request, tools=(), tool_history=())
        logger.warning(
            "[CompanionV2] 后台结构化输出校验失败，附校验反馈重试 1 次 task=%s output_format=%s downgraded=%s",
            run.task.task_id, base_request.output_format, completion.response_format_downgraded,
        )
        try:
            retry_completion = await self._generate_chain(
                run,
                session.plan,
                retry_envelope,
                retry_round,
                tuple(enumerate(session.plan.providers)),
                allow_fallback=False,
                allow_ceiling_retry=False,
                allow_background_format_retry=False,
                retry_round=True,
                record_deferral=False,
                timeout_seconds=timeout_seconds,
                begin_round=lambda: self._begin_round(run, session.plan, retry_envelope, retry_round),
            )
        except BudgetDeferral:
            raise first_error.original from None
        except TaskError as retry_error:
            if retry_error.code in CEILING_RETRY_REFUSAL_CODES:
                raise first_error.original from None
            raise

        try:
            validated = validator(retry_completion)
            return retry_completion, validated
        except BackgroundValidationError as retry_validation_error:
            await asyncio.to_thread(
                self.ledger.discard,
                retry_completion.call_id,
                failure=ModelFailure.WIRE_DECODE,
                observed_at=self.tasks.now(),
            )
            raise retry_validation_error.original from None
        except BaseException:
            await asyncio.to_thread(self.ledger.discard, retry_completion.call_id)
            raise

    def _task_role_request(self, run: TaskRun, request: PromptRequest) -> PromptRequest:
        """Apply the self page to the task role while preserving the host persona guard."""
        if run.task.spec.kind not in TASK_ROLE_REFERENCE_KINDS:
            return request
        observed_at = self.tasks.now()
        reference = self.role_reference.instruction(
            run.task.spec.context, observed_at, captured_persona=request.role_instruction,
        )
        if not reference or reference == request.role_instruction:
            return request
        # Check the captured AstrBot persona even when the model sees the self page.
        guard = request.role_guard_instruction if request.role_guard_instruction is not None else request.role_instruction
        output_format = getattr(request, "output_format", "")
        updated_shared_prefix = getattr(request, "shared_system_prefix", None)
        if updated_shared_prefix is not None:
            if output_format in ("proactive_contact", "proactive_plan", "proactive_judge", "proactive_prose"):
                merge_fn = getattr(self.role_reference, "merge_into_prefix", None)
                if callable(merge_fn):
                    merged = merge_fn(updated_shared_prefix, run.task.spec.context, observed_at)
                    if merged:
                        updated_shared_prefix = merged
                else:
                    from companion_v2.role_profile.task_reference import (
                        extract_role_profile_section,
                        merge_role_profile_into_prefix,
                    )
                    section = extract_role_profile_section(reference)
                    if section:
                        updated_shared_prefix = merge_role_profile_into_prefix(updated_shared_prefix, section)
            else:
                from companion_v2.role_work.background_prefix import build_background_zone_a
                bundle, _suffix = build_background_zone_a(request.role_binding, reference)
                if bundle is not None and bundle.rendered_system_text:
                    updated_shared_prefix = bundle.rendered_system_text
        if hasattr(request, "shared_system_prefix"):
            return replace(
                request,
                role_instruction=reference,
                role_guard_instruction=guard,
                shared_system_prefix=updated_shared_prefix,
            )
        return replace(
            request,
            role_instruction=reference,
            role_guard_instruction=guard,
        )

    def estimate(self, run: TaskRun, request: PromptRequest):
        """Read-only: would this request fit the route it would be dispatched on?

        ``open_session`` replaces the captured persona with the task role
        reference before it resolves the route and reserves the provider, so a
        caller that preflights the request it captured judges a different
        envelope. That cuts both ways: a host persona longer than the self page
        lets a window through that still fails at dispatch, and a shorter one
        trims — or rejects — a window that would have fitted. This applies the
        same substitution first, then resolves the same read-only route and asks
        the first provider to reserve the same envelope ``_generate`` reserves,
        so the request judged here is exactly the one ``generate`` would send.

        Only the primary route is preflighted: a fallback is a later execution
        route with its own model override, so judging it with the primary
        envelope would reject a fitting primary for no reason.

        Nothing is recorded here: no ``model_requests`` row, no adopted plan, no
        budget hold, no ledger entry and no request leaving the process. Only an
        exception from ``reserve`` means "does not fit"; a routing error is a
        real failure and is raised unchanged. It returns the fit flag and the
        declared ceiling, not an amount: what dispatch still enforces on top of
        ``reserve`` (its ``Amount`` contract, the declared output ceiling) is not
        repeated here, so a third-party adapter that breaks that contract still
        fails at dispatch, not in this preflight.
        """
        request = self._task_role_request(run, request)
        plan = self.router.resolve(run, request)
        if not plan.providers:
            return True, None
        provider = plan.providers[0]
        ceiling = provider.maximum_input_estimate
        try:
            provider.reserve(replace(plan.envelope, provider_capabilities=provider.capabilities,
                                     image_history_budget=self.image_history_budget))
        except Exception:
            logger.debug("[CompanionV2][开发者追踪] 预检未通过模型档案 task=%s provider=%s",
                         run.task.task_id, provider.binding, exc_info=True)
            return False, ceiling
        return True, ceiling

    def output_ceiling(self, run: TaskRun, request: PromptRequest) -> int:
        """Read-only: the output ceiling this request would be dispatched with.

        ``open_session`` resolves the route once and freezes the resulting
        ceiling into the plan envelope, so that number is what a caller may size
        its own ask from: it is the value this window saved for the task, and a
        provider that cannot emit it refuses the plan instead of being asked for
        it. The registered profile default is only what an installation that
        never saved one inherits, so it must not stand in for this value.

        ``_task_role_request`` and ``resolve`` are exactly what ``open_session``
        runs before it records anything, so the request judged here is the one
        that would be sent, and the peek costs no ``model_requests`` row, no
        adopted plan and no budget hold.
        """
        plan = self.router.resolve(run, self._task_role_request(run, request))
        return plan.envelope.max_output_tokens

    def open_session(self, run: TaskRun, request: PromptRequest, *, tools: tuple[ToolSpec, ...] = (),
                     tool_filters: tuple[dict, ...] = (), independent_providers=None):
        """Open the one model session and decide this round's effective tools.

        This is the **single** authority for the tool-capability gate.  Callers
        pass the full catalog; this method compares it with the authoritative
        ``plan.providers`` from ``router.resolve()``, drops it for a round whose
        chain cannot use tools, records the reason in ``plan.audit`` and returns
        the effective catalog in the session.  Do not add a caller-side
        prediction (for example with ``router.selected_route()``): it reads the
        configuration snapshot a second time and can see a different provider
        chain than the plan that actually executes.
        """
        if run.supervisor is not self.tasks:
            raise ValueError("gateway must execute against its original supervisor")
        if len(tools) > MAX_TOOL_CATALOG or len({tool.action for tool in tools}) != len(tools):
            raise ValueError("tool registration requires a bounded unique catalog")
        if independent_providers is not None and (
                type(independent_providers) is not tuple or not 1 <= len(independent_providers) <= 2
                or any(type(value) is not str for value in independent_providers) or tools):
            raise ValueError("independent checks require one or two captured providers and no tools")
        with self.runtime.transaction() as connection:
            run.validate()
            if connection.execute("SELECT 1 FROM model_requests WHERE task_id = ?", (run.task.task_id,)).fetchone():
                raise TaskError("model_request_already_started", "inspect the original model calls instead of regenerating")
            request = self._task_role_request(run, request)
            plans = (tuple(self.router.resolve(run, request, provider_id=value or None)
                           for value in independent_providers) if independent_providers is not None else ())
            if plans:
                stride = max(item.provider_slot_stride for item in plans)
                plans = tuple(replace(item, audit={**item.audit, "provider_slot_stride": stride}) for item in plans)
            plan = plans[0] if plans else self.router.resolve(run, request)
            if tools and any("tools" not in provider.capabilities for provider in plan.providers):
                # 与宿主同语义（tool_loop_agent_runner：``modalities`` 不含
                # ``tool_use`` 时只清空本轮 tools，不判整轮失败）。这里丢弃目录并
                # 记录原因，而不是让一条本来能发的文本回复失败；整条 provider 链
                # 都有 tools 能力时，下面的行为与改动前完全一致。
                # 这是唯一判定点：generation 原样传入目录，不再用
                # router.selected_route() 另做一次预测（那会多读一次配置，且可能
                # 与这里真正执行的 plan 分叉）。
                logger.warning(
                    "[CompanionV2] 本轮降级为无工具对话 task=%s providers=%s actions=%d",
                    run.task.task_id, [provider.binding.provider for provider in plan.providers], len(tools))
                tool_filters = (*tool_filters, {"action": "*", "reason": "provider_without_tool_use"})
                tools = ()
            if tools or tool_filters:
                plan = replace(plan, audit={**plan.audit, "tool_catalog_hash": digest(tools),
                                          "tool_actions": [tool.action for tool in tools],
                                          "tool_filters": list(tool_filters[:128])})
            self.router.adopt(run, plan)
            if plans:
                plan = replace(plan, audit={**plan.audit,
                    "independent_checks": [item.audit for item in plans]})
            connection.execute("INSERT INTO model_requests VALUES (?, ?, ?, ?)",
                               (run.task.task_id, digest(request), encode(plan.audit), stamp(self.tasks.now())))
        return ModelSession(self, run, plan, tools, independent_plans=plans)

    async def _generate(self, run, plan, envelope, round_no, on_reply_prefix=None, reply_prefix_ready=None,
                        allow_ceiling_retry=False, allow_background_format_retry=False):
        """Dispatch the provider chain, and once more wider when thinking ate the budget.

        The first attempt is exactly the pre-existing chain. A ``length`` cut whose
        visible body is a small fraction of the declared ceiling can be a thinking
        model using most of the budget for reasoning; that one gets a second,
        structurally bounded attempt with a higher ceiling on the same provider and
        the same request. Anything else keeps today's outcome and error code.

        A rejected phone decision can instead retry with a format correction
        before falling back. Neither retry can dispatch tools, and each uses
        its own round so the original provider calls stay accounted for.
        """
        try:
            return await self._generate_chain(
                run, plan, envelope, round_no, tuple(enumerate(plan.providers)),
                allow_fallback=True, allow_ceiling_retry=allow_ceiling_retry,
                allow_background_format_retry=allow_background_format_retry,
                on_reply_prefix=on_reply_prefix, reply_prefix_ready=reply_prefix_ready)
        except _PhoneFormatRejected as error:
            retry_round = round_no + 1
            request = envelope.original
            repair = ("上一次输出无法解析，手机尚未执行这一步。根据同一画面与目标重发一个完整 JSON 对象。"
                      "从 { 开始、到 } 结束，字段名和字符串用英文双引号，坐标用整数。"
                      "使用本轮允许的一个 kind，填写该动作所需字段。")
            user_instruction = "\n\n".join(filter(None, (request.user_instruction, repair)))
            retry = replace(envelope, original=replace(request, user_instruction=user_instruction))
            logger.warning("Retrying an invalid phone decision with a format correction task=%s", run.task.task_id)
            return await self._generate_chain(
                run, plan, retry, retry_round, tuple(enumerate(plan.providers))[error.provider_position:],
                allow_fallback=True, retry_round=True, record_deferral=False, timeout_seconds=error.timeout_seconds,
                begin_round=lambda: self._begin_round(run, plan, retry, retry_round))
        except _BackgroundFormatRejected as error:
            retry_round = round_no + 1
            request = envelope.original
            feedback = format_validation_feedback("上次返回缺少有效的 JSON 对象。按本轮字段要求重新输出完整 JSON，正文只能写在对应字段里。")
            retry_user_instruction = (
                (request.user_instruction + "\n\n" + feedback)
                if request.user_instruction else feedback
            )
            task_kind = plan.audit["profile"]["kind"]
            fallback_mode = ""
            if request.output_format == "poke_reply":
                fallback_mode = "poke_reply"
            elif task_kind == "proactive.compose" and request.output_format == "proactive_contact":
                fallback_mode = (
                    "proactive_write"
                    if "发送决定由前一步负责" in (request.user_instruction or "")
                    else "proactive_contact"
                )
            retry = replace(
                envelope,
                original=replace(request, user_instruction=retry_user_instruction),
                plain_text_fallback_mode=fallback_mode,
            )
            logger.warning(
                "[CompanionV2] 后台结构化输出无法解析 JSON，附校验反馈重试 1 次 task=%s output_format=%s",
                run.task.task_id, request.output_format,
            )
            retry_providers = error.providers or tuple(enumerate(plan.providers))[error.provider_position:]
            return await self._generate_chain(
                run, plan, retry, retry_round, retry_providers,
                allow_fallback=True, allow_ceiling_retry=False, allow_background_format_retry=False,
                retry_round=True, record_deferral=False, timeout_seconds=error.timeout_seconds,
                begin_round=lambda: self._begin_round(run, plan, retry, retry_round))
        except _CeilingCut as cut:
            retry = cut.retry
            kind = plan.audit["profile"]["kind"]
            logger.warning(
                "[CompanionV2] 模型输出被思考占用（可见输出远低于上限），升限重试 "
                "task=%s kind=%s output_format=%s provider=%s round=%d position=%d "
                "from=%d to=%d visible_tokens=%d visible_ratio=%d%% reason=reasoning_headroom",
                run.task.task_id, kind, retry.envelope.original.output_format,
                retry.provider.binding.provider, round_no,
                round_no * plan.provider_slot_stride + retry.provider_position,
                retry.floor, retry.raised, retry.visible_tokens,
                retry.visible_tokens * 100 // retry.floor)
            try:
                completion = await self._generate_chain(
                    run, plan, retry.envelope, round_no + 1,
                    ((retry.provider_position, retry.provider),),
                    allow_fallback=False, allow_ceiling_retry=False, retry_round=True,
                    timeout_seconds=retry.timeout_seconds, record_deferral=False,
                    begin_round=lambda: self._begin_round(run, plan, retry.envelope, round_no + 1))
            except _CeilingCut:
                self._remember_ceiling_retry(run, plan, retry, "truncated")
                raise TaskError("model_output_truncated",
                                "the output ceiling cut this result before its contract was complete") from None
            except BudgetDeferral as error:
                self._remember_ceiling_retry(run, plan, retry, "refused")
                logger.info("[CompanionV2] 升限重试未被预算接纳，保留原截断结论 task=%s kind=%s provider=%s",
                            run.task.task_id, kind, retry.provider.binding.provider)
                raise TaskError("model_output_truncated",
                                "the output ceiling cut this result before its contract was complete") from error
            except TaskError as error:
                if error.code in CEILING_RETRY_REFUSAL_CODES:
                    self._remember_ceiling_retry(run, plan, retry, "refused")
                    logger.info("[CompanionV2] 升限重试未被预算接纳，保留原截断结论 "
                                "task=%s kind=%s provider=%s code=%s",
                                run.task.task_id, kind, retry.provider.binding.provider, error.code)
                    raise TaskError("model_output_truncated",
                                    "the output ceiling cut this result before its contract was complete") from None
                self._remember_ceiling_retry(run, plan, retry, "failed")
                raise
            except Exception:
                self._remember_ceiling_retry(run, plan, retry, "failed")
                raise
            self._remember_ceiling_retry(run, plan, retry, "succeeded")
            return completion

    async def _generate_chain(self, run, plan, envelope, round_no, providers, *, allow_fallback,
                              allow_ceiling_retry=False, allow_background_format_retry=False,
                              timeout_seconds=None, record_deferral=True,
                              begin_round=None, retry_round=False,
                              on_reply_prefix=None, reply_prefix_ready=None):
        def before_dispatch():
            at = self.tasks.now()
            with validation_batch(self.runtime, at):
                run.validate()
                self.router.validate_plan(plan)
                # Recheck explicit original references in the cached envelope, too:
                # task input validation need not include later tool materials.
                sources = SourceRepository(self.runtime)
                references = {material.source for material in envelope.original.context.materials
                              if material.source is not None}
                reference = getattr(envelope.original.event, "source", None)
                if reference is not None:
                    references.add(reference)
                for reference in references:
                    require(sources.validate_reference(reference, observed_at=at))

        not_started_attempts: list[dict] = []
        is_background = plan.audit["profile"]["lane"] == Lane.BACKGROUND.value
        routing_sig = await asyncio.to_thread(routing_change_signature, self.router) if is_background else ""

        def record_background_config_failure(diagnostics):
            reason = (f"http_{diagnostics.status_code}"
                      if type(diagnostics.status_code) is int else
                      str(diagnostics.error_code or "permanent_config_error"))
            self.background_circuit.record_failure(
                provider_id, at=self.tasks.now(), immediate=True, reason=reason, signature=routing_sig,
            )
            remaining_probes.discard(provider_id)
            logger.warning(
                "[CompanionV2] 后台模型配置暂不可用，优先使用备选 provider=%s task=%s kind=%s reason=%s",
                provider_id, run.task.task_id, plan.audit["profile"]["kind"], reason,
            )
        background_uncommitted = (
            is_background and allow_fallback and not envelope.tools and on_reply_prefix is None
        )
        background_timeout_fallback = background_uncommitted and len(providers) > 1 and round_no == 0
        ordered_providers = tuple(providers)
        probed_providers: frozenset[str] = frozenset()
        if background_timeout_fallback:
            ordered_providers, probed_providers = self.background_circuit.prioritize(
                ordered_providers, at=self.tasks.now(), signature=routing_sig,
            )
            if ordered_providers[0][0] != providers[0][0]:
                logger.info(
                    "[CompanionV2] 后台模型熔断生效，暂优先切换备用模型 task=%s kind=%s deprioritized=%s active=%s",
                    run.task.task_id, plan.audit["profile"]["kind"],
                    providers[0][1].binding.provider, ordered_providers[0][1].binding.provider,
                )
        if is_background and round_no == 0 and allow_fallback and ordered_providers:
            now_check = self.tasks.now()
            connect_retries = [
                self.background_circuit.connect_retry_at(
                    cand.binding.provider, at=now_check, signature=routing_sig,
                )
                for _, cand in ordered_providers
            ]
            if connect_retries and all(retry is not None for retry in connect_retries):
                earliest_retry = min(connect_retries)
                logger.info(
                    "[CompanionV2] 后台模型全链路处于连接熔断退避中，跳过空转请求 task=%s kind=%s retry_at=%s",
                    run.task.task_id, plan.audit["profile"]["kind"], stamp(earliest_retry),
                )
                raise TaskDeferred(
                    "provider_circuit_open",
                    "all background providers are in transport connect backoff",
                    retry_at=earliest_retry,
                )
        configured_timeout = plan.audit["timeout_seconds"] if timeout_seconds is None else timeout_seconds
        effective_reasoning_policy = plan.audit.get("reasoning_policy", envelope.reasoning_policy)
        effective_streaming_policy = plan.audit.get("streaming_policy", "inherit")
        remaining_probes = set(probed_providers)
        try:
            for attempt_idx, (provider_position, provider) in enumerate(ordered_providers):
                has_next_fallback = allow_fallback and (attempt_idx + 1 < len(ordered_providers))
                provider_id = provider.binding.provider
                await asyncio.to_thread(before_dispatch)
                provider_timeout = configured_timeout
                if background_timeout_fallback or len(plan.providers) > 2:
                    remaining = (run.task.spec.deadline_at - self.tasks.now()).total_seconds()
                    if remaining <= 0 or (attempt_idx > 0 and remaining < BACKGROUND_FALLBACK_MIN_SECONDS):
                        raise TaskError("model_timeout", "the task has no time remaining for another provider attempt")
                    provider_timeout = _background_attempt_timeout(
                        configured_timeout,
                        remaining,
                        reserve_for_fallback=(background_timeout_fallback and has_next_fallback),
                    )
                if is_background and effective_streaming_policy == "off":
                    resolved_keepalive = False
                elif is_background and effective_streaming_policy == "on":
                    resolved_keepalive = True
                else:
                    resolved_keepalive = (
                        True if (is_background and envelope.keepalive_streaming is None
                                 and envelope.original.streaming is None)
                        else envelope.keepalive_streaming
                    )
                provider_envelope = replace(envelope,
                    model_override=envelope.model_override if provider_position == 0 else "",
                    provider_capabilities=provider.capabilities,
                    image_history_budget=self.image_history_budget,
                    provider_timeout_seconds=float(provider_timeout),
                    keepalive_streaming=resolved_keepalive,
                    reasoning_policy=effective_reasoning_policy)
                position = round_no * plan.provider_slot_stride + provider_position
                logger.debug("[CompanionV2][开发者追踪] 模型网关回合开始 task=%s round=%d provider=%s position=%d output_format=%s",
                             run.task.task_id, round_no, provider.binding, position, envelope.original.output_format)
                try:
                    amount = provider.reserve(provider_envelope)
                except TaskError as error:
                    # 越界是本地可测的确定性结论，不是未知的上游状态：保留 adapter 的稳定
                    # code，但不把 provider 报文与提示词正文带进日志或 reason。这两个 limit
                    # code 的 reason 由适配器按估算值与上限生成，可以原样记录。
                    detail = f" detail={error}" if error.code in PROVIDER_LIMIT_CODES else ""
                    logger.warning("[CompanionV2] 模型网关预留失败 task=%s round=%d provider=%s code=%s error_type=%s%s",
                                   run.task.task_id, round_no, provider.binding, error.code, type(error).__name__, detail)
                    if error.code in PROVIDER_LIMIT_CODES:
                        raise
                    raise TaskError("model_estimation_failed",
                                    f"local reservation estimation failed ({error.code})") from error
                except Exception as error:
                    # 真·内部错误：保留 error_type，同样不转发异常正文。
                    logger.warning("[CompanionV2] 模型网关预估异常 task=%s round=%d provider=%s error_type=%s",
                                   run.task.task_id, round_no, provider.binding, type(error).__name__, exc_info=True)
                    raise TaskError("model_estimation_failed",
                                    f"local reservation estimation failed ({type(error).__name__})") from error
                if not isinstance(amount, Amount):
                    raise TaskError("model_estimation_failed", "adapter did not provide a reservation ceiling")
                if amount.tokens < envelope.max_output_tokens:
                    raise TaskError("model_estimation_failed", "reservation must cover the declared output ceiling")
                call_id = "model-call-" + uuid4().hex

                def _reserve_and_dispatch(round_starter=begin_round, binding=provider.binding,
                                          call_identifier=call_id, pos=position, amt=amount):
                    try:
                        with self.runtime.transaction():
                            self.router.validate_plan(plan)
                            if round_starter is not None:
                                # 回合行先于任何预算 hold 落库，并且和 hold 在同一个事务里：
                                # 之后 run.validate()/validate_plan/reserve/dispatch 任何一步
                                # 失败，回滚后既没有 hold，也不会留下"已派发但没有 settle/
                                # discard"的 model_calls 行。回合行本身也因此不会单独残留。
                                round_starter()
                            self.ledger.reserve(run, call_id=call_identifier, position=pos, provider=binding, amount=amt)
                            self.ledger.dispatch(run, call_identifier)
                    except BudgetDeferral as error:
                        if record_deferral:
                            self.ledger.record_deferral(run, error)
                        raise

                await asyncio.to_thread(_reserve_and_dispatch)
                begin_round = None

                captured_sig = [None]

                def record_cache_signature(signature):
                    captured_sig[0] = signature
                    self.ledger.record_cache_signature(run, call_id, provider.binding, signature)

                prefix_committed = False

                async def publish_prefix(draft):
                    nonlocal prefix_committed
                    await asyncio.to_thread(before_dispatch)
                    committed = await on_reply_prefix(call_id, draft)
                    prefix_committed = prefix_committed or committed
                    return committed

                def record_prompt_snapshot(messages):
                    if envelope.original.output_format not in ("proactive_contact", "proactive_prose"):
                        return
                    try:
                        self._record_proactive_prompt_snapshot(
                            run.task.task_id, call_id, provider.binding.provider,
                            provider_envelope.model_override or provider.model, messages)
                    except Exception as error:
                        logger.debug("[CompanionV2] proactive prompt snapshot failed task=%s call=%s error_type=%s",
                                     run.task.task_id, call_id, type(error).__name__, exc_info=True)

                started = perf_counter()
                try:
                    response = await asyncio.wait_for(
                        provider.generate(replace(provider_envelope, before_dispatch=before_dispatch,
                                                  record_cache_signature=record_cache_signature,
                                                  record_prompt_snapshot=(record_prompt_snapshot
                                                      if envelope.original.output_format in ("proactive_contact", "proactive_prose") else None),
                                                  on_reply_prefix=publish_prefix if on_reply_prefix is not None else None,
                                                  reply_prefix_ready=reply_prefix_ready)),
                        timeout=provider_timeout)
                    if not isinstance(response, ProviderResponse):
                        raise TypeError("provider returned no trusted outcome")
                    logger.debug("[CompanionV2][开发者追踪] 模型网关回合结果 task=%s round=%d provider=%s status=%s failure=%s draft=%r claims=%r tool_calls=%r diagnostics=%r",
                                 run.task.task_id, round_no, provider.binding, response.status,
                                 response.failure.value if response.failure is not None else None,
                                 response.draft.text if response.draft is not None else None,
                                 response.draft.claims if response.draft is not None else None,
                                 response.tool_calls, response.diagnostics.to_record() if response.diagnostics is not None else None)
                except TimeoutError as error:
                    logger.debug("[CompanionV2][开发者追踪] 模型网关超时 task=%s round=%d provider=%s",
                                 run.task.task_id, round_no, provider.binding, exc_info=True)
                    timeout_seconds_int = max(1, int(round(provider_timeout)))
                    timeout_diag = ResponseDiagnostics(
                        completion_present=False,
                        finish_reason="missing",
                        parse_state="not_received",
                        failure=ModelFailure.TIMEOUT,
                        error_type="TimeoutError",
                        error_code=f"timeout_{timeout_seconds_int}s",
                    )
                    await asyncio.to_thread(
                        self.ledger.settle, call_id, provider.binding,
                        ProviderResponse("unknown", failure=ModelFailure.TIMEOUT, diagnostics=timeout_diag),
                        observed_at=self.tasks.now(), latency_ms=(perf_counter() - started) * 1000,
                    )
                    if is_background:
                        tripped = self.background_circuit.record_failure(provider_id, at=self.tasks.now())
                        remaining_probes.discard(provider_id)
                        if tripped:
                            logger.warning(
                                "[CompanionV2] 后台模型连续超时/故障，进入短暂熔断降权 provider=%s task=%s kind=%s",
                                provider_id, run.task.task_id, plan.audit["profile"]["kind"],
                            )
                    if background_timeout_fallback and has_next_fallback:
                        remaining = (run.task.spec.deadline_at - self.tasks.now()).total_seconds()
                        if remaining >= BACKGROUND_FALLBACK_MIN_SECONDS:
                            await asyncio.to_thread(
                                self.ledger.release, call_id,
                                reason=RELEASE_WITHOUT_USAGE, observed_at=self.tasks.now(),
                            )
                            logger.warning(
                                "[CompanionV2] 后台模型等待超时，释放未确认预留并切换备用模型重试 "
                                "task=%s kind=%s provider=%s timeout_s=%d",
                                run.task.task_id, plan.audit["profile"]["kind"],
                                provider_id, timeout_seconds_int,
                            )
                            continue
                    raise TaskError(
                        "model_timeout",
                        "provider wait timed out; original result is unknown",
                        details={"provider": provider_id, "timeout_seconds": timeout_seconds_int},
                    ) from error
                except asyncio.CancelledError:
                    logger.debug("[CompanionV2][开发者追踪] 模型网关取消 task=%s round=%d provider=%s",
                                 run.task.task_id, round_no, provider.binding, exc_info=True)
                    def _settle_and_release_interrupted(
                        call_identifier=call_id,
                        binding=provider.binding,
                        elapsed_ms=(perf_counter() - started) * 1000,
                        release_on_interrupt=is_background,
                    ):
                        now_at = self.tasks.now()
                        known = self.ledger.settle(
                            call_identifier, binding,
                            ProviderResponse("unknown", failure=ModelFailure.INTERRUPTED),
                            observed_at=now_at, latency_ms=elapsed_ms,
                        )
                        if release_on_interrupt and not known:
                            self.ledger.release(
                                call_identifier,
                                reason=RELEASE_WITHOUT_USAGE,
                                observed_at=now_at,
                            )
                    try:
                        await asyncio.shield(asyncio.to_thread(_settle_and_release_interrupted))
                    except asyncio.CancelledError:
                        _settle_and_release_interrupted()
                    raise
                except TaskError:
                    # A trusted provider may return a structured product error (for
                    # example, a model budget refusal). Keep its safe code so the
                    # owning workflow can explain the actual cause instead of
                    # collapsing it into a generic transport failure. The request
                    # still has an unknown provider outcome, so record the call as
                    # an adapter failure and never expose the private reason text.
                    logger.debug("[CompanionV2][开发者追踪] 模型网关任务错误 task=%s round=%d provider=%s",
                                 run.task.task_id, round_no, provider.binding, exc_info=True)
                    await asyncio.to_thread(
                        self.ledger.settle, call_id, provider.binding,
                        ProviderResponse("unknown", failure=ModelFailure.ADAPTER),
                        observed_at=self.tasks.now(), latency_ms=(perf_counter() - started) * 1000,
                    )
                    raise
                except Exception as error:
                    logger.debug("[CompanionV2][开发者追踪] 模型网关传输异常 task=%s round=%d provider=%s error_type=%s",
                                 run.task.task_id, round_no, provider.binding, type(error).__name__, exc_info=True)
                    await asyncio.to_thread(
                        self.ledger.settle, call_id, provider.binding,
                        ProviderResponse("unknown", failure=ModelFailure.ADAPTER),
                        observed_at=self.tasks.now(), latency_ms=(perf_counter() - started) * 1000,
                    )
                    raise TaskError("model_transport_failed", "local provider failed; private details omitted") from error

                def _settle_and_recheck(call_identifier=call_id, binding=provider.binding, resp=response,
                                        elapsed_ms=(perf_counter() - started) * 1000):
                    settled_at = self.tasks.now()
                    known = self.ledger.settle(call_identifier, binding, resp, observed_at=settled_at,
                                               latency_ms=elapsed_ms)
                    discarded = False
                    try:
                        with self.runtime.read_snapshot():
                            before_dispatch()
                    except TaskError:
                        discarded = True
                        now_at = self.tasks.now()
                        self.ledger.discard(call_identifier, failure=ModelFailure.GATEWAY_RECHECK,
                                            observed_at=now_at)
                        if is_background and not known:
                            self.ledger.release(call_identifier, reason=RELEASE_WITHOUT_USAGE, observed_at=now_at)
                        raise
                    finally:
                        try:
                            data_root = getattr(self.runtime, "data_root", None) or getattr(self.runtime, "_data_root", None)
                            if data_root is not None:
                                from companion_v2.telemetry.token_cache_telemetry import (
                                    normalize_task_kind,
                                    record_directory_event,
                                )
                                sig_obj = captured_sig[0]
                                sig_dict = sig_obj.to_record() if hasattr(sig_obj, "to_record") else (sig_obj if isinstance(sig_obj, dict) else None)
                                task_spec = getattr(run.task, "spec", None)
                                task_ctx = getattr(task_spec, "context", None) or getattr(run.task, "context", None)
                                raw_kind = str(
                                    getattr(task_spec, "kind", None)
                                    or plan.audit.get("profile", {}).get("kind", "")
                                    or "background"
                                )
                                norm_kind = normalize_task_kind(raw_kind)
                                base_sk = str(getattr(task_ctx, "key", None) or run.task.task_id)
                                isolated_sk = base_sk if norm_kind == "main_chat" else f"gw:{norm_kind}:{base_sk}"
                                pid = str(getattr(binding, "provider", "") or "")
                                provider_cfg = getattr(provider, "config", None)
                                cfg_model = (
                                    str(provider_cfg.get("model") or provider_cfg.get("model_id") or "")
                                    if isinstance(provider_cfg, dict)
                                    else ""
                                )
                                mid = str(
                                    getattr(provider_envelope, "model_override", None)
                                    or getattr(provider, "model", "")
                                    or cfg_model
                                    or ""
                                ).strip()
                                if not mid and "/" in pid:
                                    mid = pid.rsplit("/", 1)[1].strip()
                                if not mid and pid:
                                    mid = pid
                                orig_req = getattr(provider_envelope, "original", None)
                                raw_pck_sent = getattr(resp, "prompt_cache_key_sent", None)
                                prompt_cache_key_present = (
                                    raw_pck_sent
                                    if type(raw_pck_sent) is bool
                                    else bool(
                                        getattr(provider_envelope, "cache_key", None)
                                        or getattr(orig_req, "prefix_cache_key", "")
                                    )
                                )
                                record_directory_event(
                                    data_root,
                                    usage=getattr(resp, "usage", None),
                                    fingerprints=sig_dict,
                                    session_key=isolated_sk,
                                    provider_id=pid,
                                    model_id=mid,
                                    task_kind=raw_kind,
                                    prompt_cache_key_present=prompt_cache_key_present,
                                    latency_ms=int(round(elapsed_ms)),
                                    status="ok" if (not discarded and getattr(resp, "status", "") == "generated") else "error",
                                    timestamp=settled_at,
                                )
                        except Exception:
                            pass
                    return known

                usage_known = await asyncio.to_thread(_settle_and_recheck)
                if response.status == "generated":
                    if is_background:
                        self.background_circuit.record_success(provider_id, at=self.tasks.now())
                        remaining_probes.discard(provider_id)
                    provider_refusal = (response.captured_output is not None
                                        and response.captured_output.finish_reason == "refusal")
                    text_refusal = (plan.audit["fallback_on_refusal"] and response.draft is not None
                                    and matches_refusal_text(response.draft.text, envelope.refusal_terms))
                    if ((provider_refusal and (envelope.original.output_format != "memory_reflection"
                                               or plan.audit["fallback_on_refusal"])) or text_refusal):
                        await asyncio.to_thread(
                            self.ledger.discard, call_id, failure=ModelFailure.REFUSAL, observed_at=self.tasks.now()
                        )
                        if not prefix_committed and plan.audit["fallback_on_refusal"] and has_next_fallback:
                            continue
                        raise TaskError("model_refused", "provider explicitly refused the request")
                    captured = response.captured_output
                    draft = response.draft
                    if captured is not None and envelope.original.output_format != "memory_reflection":
                        if captured.finish_reason != "length":
                            await asyncio.to_thread(self.ledger.discard, call_id)
                            raise TaskError("model_capture_unavailable", "unvalidated output requires its private memory owner")
                        if envelope.original.output_format not in CEILING_BODY_FORMATS:
                            # The ceiling cut this body and the format needs a whole
                            # result. Naming the ceiling keeps one glance enough to tell
                            # it from a refused or malformed answer.
                            logger.warning("[CompanionV2] 模型输出被上限截断，任务拒绝不完整结果 task=%s kind=%s "
                                           "output_format=%s max_output_tokens=%d provider=%s raw_chars=%d",
                                           run.task.task_id, plan.audit["profile"]["kind"],
                                           envelope.original.output_format, envelope.max_output_tokens,
                                           provider.binding.provider, len(captured.text))
                            await asyncio.to_thread(
                                self.ledger.discard, call_id, failure=ModelFailure.WIRE_DECODE, observed_at=self.tasks.now()
                            )
                            retry = (self._ceiling_retry_plan(
                                run, plan, envelope, round_no, provider, provider_position, captured,
                                usage_known=usage_known, prefix_committed=prefix_committed,
                                tool_calls=response.tool_calls)
                                if allow_ceiling_retry else None)
                            if retry is not None:
                                raise _CeilingCut(retry)
                            raise TaskError("model_output_truncated",
                                            "the output ceiling cut this result before its contract was complete")
                        # The owner validates the parts that arrived whole, so the body
                        # becomes its draft unchanged: the gateway does not judge it.
                        logger.warning("[CompanionV2] 模型正文被输出上限截断，交由任务取舍 task=%s kind=%s "
                                       "output_format=%s raw_chars=%d", run.task.task_id,
                                       plan.audit["profile"]["kind"], envelope.original.output_format,
                                       len(captured.text))
                        draft = ModelDraft(captured.text, ())
                    if retry_round and response.tool_calls:
                        # 升限重试已经把下一回合号写进了 model_rounds；若它带回工具调用，
                        # 会话会带着同一个回合号再 INSERT 一次而撞主键。这里不让它成为
                        # 工具回合：按原截断结论安全失败（错误码不变），也不做下一轮。
                        logger.warning("[CompanionV2] 升限重试带回工具调用，按原截断结论失败 "
                                       "task=%s round=%d provider=%s tool_calls=%d",
                                       run.task.task_id, round_no, provider.binding.provider, len(response.tool_calls))
                        await asyncio.to_thread(
                            self.ledger.discard, call_id, failure=ModelFailure.WIRE_DECODE, observed_at=self.tasks.now()
                        )
                        raise TaskError("model_output_truncated",
                                        "the raised ceiling produced a tool round; the retry cannot continue")
                    if response.tool_calls and not envelope.tools:
                        await asyncio.to_thread(self.ledger.discard, call_id)
                        raise TaskError("model_tools_unavailable", "no tool dispatch is allowed for this model round")
                    if prefix_committed and response.tool_calls:
                        await asyncio.to_thread(self.ledger.discard, call_id)
                        raise TaskError("model_stream_changed", "a published reply cannot become a tool round")

                    def _complete_round_sync(call_identifier=call_id, tool_calls=response.tool_calls):
                        with self.runtime.transaction() as connection:
                            connection.execute("""UPDATE model_rounds SET state = ?, call_id = ?, tool_calls_json = ?
                                WHERE task_id = ? AND round_no = ?""", (
                                "tools" if tool_calls else "final", call_identifier, encode(tool_calls),
                                run.task.task_id, round_no))

                    await asyncio.to_thread(_complete_round_sync)
                    return ModelCompletion(
                        call_id, draft, usage_known, response.tool_calls, captured,
                        response_format_downgraded=response.response_format_downgraded,
                    )
                if not prefix_committed and response.status == "not_started":
                    diagnostics = response.diagnostics
                    failure = response.failure or (diagnostics.failure if diagnostics is not None else None)
                    phase = failure.document()["phase"] if failure is not None else "unclassified"
                    task_error_code = diagnostics.error_code if diagnostics is not None else None
                    not_started_attempts.append({
                        "provider": provider.binding.provider,
                        "model": provider_envelope.model_override or provider.model,
                        "phase": phase,
                        "failure": failure.value if failure is not None else "unclassified",
                        "error_type": diagnostics.error_type if diagnostics is not None else None,
                        "task_error_code": task_error_code,
                        "status_code": diagnostics.status_code if diagnostics is not None else None,
                    })
                    if is_background and is_permanent_model_config_error(diagnostics):
                        record_background_config_failure(diagnostics)
                    elif (is_background and diagnostics is not None
                          and diagnostics.error_type in (_CONNECT_FAILED_TYPES | _CONNECT_TIMEOUT_TYPES)):
                        tripped, backoff_s = self.background_circuit.record_connect_failure(
                            provider_id,
                            at=self.tasks.now(),
                            reason=str(diagnostics.error_type),
                            signature=routing_sig,
                        )
                        remaining_probes.discard(provider_id)
                        if tripped:
                            logger.warning(
                                "[CompanionV2] 后台模型连续连接失败，进入指数退避熔断 provider=%s task=%s kind=%s error_type=%s backoff_s=%d",
                                provider_id, run.task.task_id, plan.audit["profile"]["kind"],
                                diagnostics.error_type, int(backoff_s),
                            )
                    if task_error_code in CONTEXT_BLOCKING_TASK_CODES:
                        if task_error_code == "host_account_offline":
                            registration = run.supervisor.registrations.get(run.task.spec.kind)
                            if registration is not None and registration.definition.lane is Lane.BACKGROUND:
                                raise TaskDeferred(
                                    "host_account_offline",
                                    "host account is offline; deferring background task",
                                    retry_at=self.tasks.now() + timedelta(seconds=ACCOUNT_OFFLINE_DEFER_SECONDS),
                                )
                        break
                    continue
                if prefix_committed or response.status != "not_started":
                    diagnostics = response.diagnostics
                    failure = response.failure or (diagnostics.failure if diagnostics is not None else None)
                    phase = failure.document()["phase"] if failure is not None else "unclassified"
                    transient_upstream = (
                        not prefix_committed
                        and not response.tool_calls
                        and failure is ModelFailure.TRANSPORT
                        and diagnostics is not None
                        and type(diagnostics.status_code) is int
                        and diagnostics.status_code in TRANSIENT_UPSTREAM_FALLBACK_STATUSES
                        and not diagnostics.completion_present
                    )
                    background_transport_drop = (
                        is_background
                        and not prefix_committed
                        and not envelope.tools
                        and not response.tool_calls
                        and failure is ModelFailure.TRANSPORT
                        and diagnostics is not None
                        and not diagnostics.completion_present
                        and diagnostics.error_type in BACKGROUND_TRANSIENT_TRANSPORT_ERRORS
                    )
                    visible_chars = (
                        diagnostics.visible.chars if diagnostics is not None and diagnostics.visible is not None
                        else diagnostics.parsed.chars if diagnostics is not None and diagnostics.parsed is not None
                        else diagnostics.raw.chars if diagnostics is not None and diagnostics.raw is not None
                        else 0
                    )
                    background_empty_parse = (
                        is_background
                        and not prefix_committed
                        and not envelope.tools
                        and not response.tool_calls
                        and failure is ModelFailure.NATIVE_PARSE
                        and diagnostics is not None
                        and diagnostics.error_type in BACKGROUND_EMPTY_PARSE_ERRORS
                        and visible_chars == 0
                    )
                    if (background_uncommitted and not prefix_committed and not response.tool_calls
                            and failure is ModelFailure.TRANSPORT and diagnostics is not None
                            and not diagnostics.completion_present
                            and is_permanent_model_config_error(diagnostics)):
                        record_background_config_failure(diagnostics)
                        if has_next_fallback:
                            await asyncio.to_thread(
                                self.ledger.release, call_id,
                                reason=RELEASE_WITHOUT_USAGE, observed_at=self.tasks.now(),
                            )
                            continue
                    if is_background and (transient_upstream or background_transport_drop):
                        tripped = self.background_circuit.record_failure(provider_id, at=self.tasks.now())
                        remaining_probes.discard(provider_id)
                        if tripped:
                            logger.warning(
                                "[CompanionV2] 后台模型连续瞬态故障，进入短暂熔断降权 provider=%s task=%s kind=%s",
                                provider_id, run.task.task_id, plan.audit["profile"]["kind"],
                            )
                    if transient_upstream:
                        if has_next_fallback:
                            # No reply prefix, completion, or tool call was produced by this
                            # provider. Keep the call's ``unknown`` audit state, release the
                            # unconfirmed reservation so fallback attempts never leak or starve
                            # the daily budget ceiling, and try the configured fallback provider.
                            await asyncio.to_thread(
                                self.ledger.release, call_id,
                                reason=RELEASE_WITHOUT_USAGE, observed_at=self.tasks.now(),
                            )
                            logger.warning(
                                "[CompanionV2] 上游模型瞬态不可用，释放未确认预留并切换备用模型重试 "
                                "task=%s kind=%s provider=%s status_code=%s error_type=%s",
                                run.task.task_id, plan.audit["profile"]["kind"],
                                provider.binding.provider, diagnostics.status_code,
                                diagnostics.error_type or "unavailable",
                            )
                            continue
                        if envelope.original.output_format == "phone_action" and diagnostics.status_code == 429:
                            raise TaskError("phone_model_rate_limited", "the phone decision provider returned HTTP 429")
                    if background_transport_drop and has_next_fallback:
                        await asyncio.to_thread(
                            self.ledger.release, call_id,
                            reason=RELEASE_WITHOUT_USAGE, observed_at=self.tasks.now(),
                        )
                        logger.warning(
                            "[CompanionV2] 后台模型传输超时或连接断开，释放未确认预留并切换备用模型重试 "
                            "task=%s kind=%s provider=%s error_type=%s",
                            run.task.task_id, plan.audit["profile"]["kind"],
                            provider.binding.provider, diagnostics.error_type or "unavailable",
                        )
                        continue
                    if background_empty_parse and has_next_fallback:
                        if not usage_known:
                            await asyncio.to_thread(
                                self.ledger.release, call_id,
                                reason=RELEASE_WITHOUT_USAGE, observed_at=self.tasks.now(),
                            )
                        logger.warning(
                            "[CompanionV2] 后台模型返回空正文，切换备用模型重试 "
                            "task=%s kind=%s provider=%s error_type=%s",
                            run.task.task_id, plan.audit["profile"]["kind"],
                            provider.binding.provider, diagnostics.error_type or "unavailable",
                        )
                        continue
                    logger.warning(
                        "[CompanionV2] 模型结果无法确认 task=%s kind=%s round=%d provider=%s "
                        "phase=%s failure=%s parse_state=%s wire_shape=%s finish_reason=%s completion_present=%s "
                        "raw_chars=%s parsed_chars=%s visible_chars=%s prefix_committed=%s",
                        run.task.task_id, plan.audit["profile"]["kind"], round_no + 1,
                        provider.binding.provider, phase,
                        failure.value if failure is not None else "unclassified",
                        diagnostics.parse_state if diagnostics is not None else "unavailable",
                        diagnostics.wire_shape if diagnostics is not None and diagnostics.wire_shape else "unavailable",
                        diagnostics.finish_reason if diagnostics is not None else "unavailable",
                        diagnostics.completion_present if diagnostics is not None else "unavailable",
                        diagnostics.raw.chars if diagnostics is not None and diagnostics.raw is not None else "unavailable",
                        diagnostics.parsed.chars if diagnostics is not None and diagnostics.parsed is not None else "unavailable",
                        diagnostics.visible.chars if diagnostics is not None and diagnostics.visible is not None else "unavailable",
                        prefix_committed)
                    if (round_no == 0 and envelope.original.output_format == "phone_action"
                            and failure is ModelFailure.WIRE_DECODE and usage_known and not prefix_committed
                            and not envelope.tools and not response.tool_calls):
                        remaining = (run.task.spec.deadline_at - self.tasks.now()).total_seconds()
                        seconds = min(plan.audit["timeout_seconds"], remaining - 5)
                        if seconds >= 5:
                            raise _PhoneFormatRejected(provider_position, seconds)
                    if (round_no == 0 and allow_background_format_retry
                            and is_background_structured_format(envelope.original.output_format)
                            and failure is ModelFailure.WIRE_DECODE and usage_known and not prefix_committed
                            and not envelope.tools and not response.tool_calls):
                        remaining = (run.task.spec.deadline_at - self.tasks.now()).total_seconds()
                        seconds = min(plan.audit["timeout_seconds"], remaining - VALIDATION_RETRY_MIN_SECONDS)
                        if seconds >= VALIDATION_RETRY_MIN_SECONDS:
                            raise _BackgroundFormatRejected(
                                provider_position, seconds, ordered_providers[attempt_idx:],
                            )
                    if (has_next_fallback and not prefix_committed and not response.tool_calls
                            and failure is ModelFailure.WIRE_DECODE and usage_known):
                        # 结构化任务拿不到合法 JSON，但这次调用的用量已由 Provider 确认：
                        # 没有已发出的正文前缀，也没有执行过工具，换备用模型重试不会
                        # 造成重复投递；这一次的用量照常入账，不计入"未知不可重试"。
                        logger.warning(
                            "[CompanionV2] 结构化输出不符合契约，用量已确认，切换备用模型重试 "
                            "task=%s provider=%s phase=%s parse_state=%s",
                            run.task.task_id, provider.binding.provider, phase,
                            diagnostics.parse_state if diagnostics is not None else "unavailable")
                        continue
                    unknown_details: dict[str, object] = {
                        "provider": provider.binding.provider,
                        "model": provider_envelope.model_override or provider.model,
                    }
                    if diagnostics is not None:
                        if type(diagnostics.status_code) is int:
                            unknown_details["status_code"] = diagnostics.status_code
                        if diagnostics.error_type:
                            unknown_details["upstream_error_type"] = diagnostics.error_type
                        if diagnostics.error_code:
                            unknown_details["task_error_code"] = diagnostics.error_code
                    if transient_upstream:
                        unknown_details["cause"] = "upstream_transient_error"
                        unknown_details["hint"] = "上游模型返回瞬态错误且无可用备用模型，请检查主/备用模型可用性后重试"
                    raise TaskError("model_usage_unknown", "provider processing is unknown; no fallback was dispatched",
                                    details=unknown_details)
        finally:
            for pid in remaining_probes:
                self.background_circuit.release_probe(pid)
        cause, _hint, details = _classify_not_started(not_started_attempts)
        logger.warning(
            "[CompanionV2] 模型请求未开始 task=%s kind=%s cause=%s attempts=%d "
            "provider=%s model=%s task_error_code=%s status_code=%s upstream_error_type=%s",
            run.task.task_id, plan.audit["profile"]["kind"], cause, len(not_started_attempts),
            details.get("provider", "unavailable"), details.get("model", "unavailable"),
            details.get("task_error_code", "unavailable"), details.get("status_code", "unavailable"),
            details.get("upstream_error_type", "unavailable"),
        )
        raise TaskError("model_not_started", "configured providers confirmed they did not process the request",
                        details=details)

    def _ceiling_retry_plan(self, run, plan, envelope, round_no, provider, provider_position, captured,
                            *, usage_known, prefix_committed, tool_calls):
        """The one wider retry this cut may take, or ``None`` to keep the failure.

        Strictly gated on ``captured.finish_reason == "length"`` and bounded by
        ``policy.max_dispatches_per_task`` (default <= 2 total dispatches per task).
        """
        policy = self.ceiling_retry
        if not policy.enabled or round_no != 0:
            return None
        if getattr(captured, "finish_reason", None) != "length":
            return None
        if prefix_committed or tool_calls or not usage_known:
            return None
        dispatched_row = self.runtime.read_one(
            "SELECT COUNT(*) AS n FROM model_calls WHERE task_id = ? AND state != 'not_started'",
            (run.task.task_id,),
        )
        dispatched_count = int(dispatched_row["n"]) if dispatched_row is not None else 0
        if dispatched_count >= policy.max_dispatches_per_task:
            return None
        visible = _visible_tokens(captured.text)
        if visible * 100 > envelope.max_output_tokens * policy.visible_ratio:
            return None
        raised = min(envelope.max_output_tokens * policy.factor, provider.maximum_output_tokens,
                     MAX_MODEL_OUTPUT_TOKENS)
        if raised <= envelope.max_output_tokens:
            return None
        try:
            remaining = (run.validate().spec.deadline_at - self.tasks.now()).total_seconds()
        except Exception:
            return None
        seconds = min(float(plan.audit["timeout_seconds"]), remaining - policy.finish_reserve_seconds)
        if seconds < policy.min_seconds:
            return None
        return _CeilingRetry(replace(envelope, max_output_tokens=raised), provider, provider_position,
                             float(seconds), visible, len(captured.text),
                             envelope.max_output_tokens, raised)

    def _begin_round(self, run, plan, envelope, round_no):
        """Write the retry's own ``model_rounds`` row inside the dispatch transaction.

        It runs before the budget hold exists and shares the caller's transaction,
        so a ``run.validate()``/``validate_plan`` failure here rolls back the row
        together with any reservation instead of leaving a dispatched
        ``model_calls`` row that nothing would ever settle or discard.
        """
        with self.runtime.transaction() as connection:
            run.validate()
            self.router.validate_plan(plan)
            connection.execute("""INSERT INTO model_rounds
                (task_id, round_no, attempt_id, request_hash, state) VALUES (?, ?, ?, ?, 'started')""",
                (run.task.task_id, round_no, run.claim.attempt_id, digest(envelope)))

    def _remember_ceiling_retry(self, run, plan, retry, outcome):
        """Best-effort bounded audit: how often a retry happened, and how it ended."""
        record = {"at": stamp(self.tasks.now()), "task_id": run.task.task_id,
                  "kind": plan.audit["profile"]["kind"], "provider": retry.provider.binding.provider,
                  "from": retry.floor,
                  "to": retry.raised, "visible_chars": retry.visible_chars, "outcome": outcome}
        try:
            with self.runtime.transaction() as connection:
                row = connection.execute("SELECT value FROM runtime_metadata WHERE key = ?",
                                         (CEILING_RETRY_AUDIT_KEY,)).fetchone()
                records = json.loads(row["value"]).get("records") if row is not None else []
                if type(records) is not list:
                    records = []
                records.append(record)
                connection.execute("""INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                    (CEILING_RETRY_AUDIT_KEY, encode({"records": records[-CEILING_RETRY_AUDIT_LIMIT:]})))
        except Exception as error:
            logger.debug("[CompanionV2] 升限重试审计写入失败 task=%s error_type=%s",
                         run.task.task_id, type(error).__name__, exc_info=True)

    def ceiling_retry_audit(self):
        """Read the bounded ceiling-retry audit without exposing prompt text."""
        row = self.runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?",
                                    (CEILING_RETRY_AUDIT_KEY,))
        if row is None:
            return None
        try:
            value = json.loads(row["value"])
        except (TypeError, ValueError):
            return None
        return value if type(value) is dict else None

    def _record_proactive_prompt_snapshot(self, task_id, call_id, provider_id, model_name, messages):
        snapshot = _redact_prompt_media(messages)
        with self.runtime.transaction() as connection:
            connection.execute("""INSERT INTO proactive_prompt_snapshots
                (task_id, call_id, provider_id, model_name, prompt_hash, messages_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(call_id) DO UPDATE SET provider_id=excluded.provider_id,
                    model_name=excluded.model_name, prompt_hash=excluded.prompt_hash,
                    messages_json=excluded.messages_json, created_at=excluded.created_at""",
                (task_id, call_id, provider_id, model_name, digest(snapshot), encode(snapshot), stamp(self.tasks.now())))
            connection.execute("""DELETE FROM proactive_prompt_snapshots
                WHERE snapshot_id NOT IN (
                    SELECT snapshot_id FROM proactive_prompt_snapshots
                    ORDER BY snapshot_id DESC LIMIT ?
                )""", (PROACTIVE_PROMPT_SNAPSHOT_LIMIT,))
    @outcome
    def observe(self, context: TaskContext, task_id: str) -> dict:
        with self.runtime.read_snapshot():
            require(self.tasks.read(context, task_id))
            plan = self.runtime.read_one("SELECT plan_json FROM model_requests WHERE task_id = ?", (task_id,))
            if plan is None:
                return {"state": "not_observed", "transport": "local_test_adapter", "calls": []}
            audit = json.loads(plan["plan_json"])
            stride = audit.get("provider_slot_stride", 2)
            rows = self.runtime.read_all("""SELECT c.*, f.code AS failure_code, f.observed_at AS failure_observed_at,
                    d.summary_json AS response_summary_json
                FROM model_calls c LEFT JOIN model_call_failures f USING(call_id)
                LEFT JOIN model_call_diagnostics d USING(call_id)
                WHERE c.task_id = ? ORDER BY c.position""", (task_id,))
            return {"state": "observed", "transport": audit["transport"], "plan": audit,
                    "calls": [{"call_id": row["call_id"], "position": row["position"], "round": row["position"] // stride,
                               "provider_position": row["position"] % stride, "state": row["state"],
                               "provider": json.loads(row["provider_json"]),
                               "reserved_tokens": row["reserved_tokens"], "reserved_cost_microusd": row["reserved_cost"],
                               "actual_tokens": row["actual_tokens"], "actual_cost_microusd": row["actual_cost"],
                               "input_tokens": row["input_tokens"], "cached_input_tokens": row["cached_input_tokens"],
                               "cache_creation_tokens": row["cache_creation_tokens"], "output_tokens": row["output_tokens"],
                               "usage_state": "unknown" if row["actual_tokens"] is None else "settled",
                               "over_reservation": None if row["actual_tokens"] is None else (
                                   row["actual_tokens"] > row["reserved_tokens"]
                                   or (row["actual_cost"] is not None and row["actual_cost"] > row["reserved_cost"])),
                               "provider_latency_ms": row["latency_ms"],
                               "response_diagnostics": checked_response_diagnostics(row["response_summary_json"]),
                               "failure": None if row["failure_code"] is None else {
                                   **ModelFailure(row["failure_code"]).document(),
                                   "observed_at": row["failure_observed_at"]},
                               "latency_basis": "local_wait_until_receipt_or_interruption"} for row in rows]}


class ModelSession:
    """One in-memory continuation controller; a restart cannot reopen its plan."""

    def __init__(self, gateway, run, plan, tools, *, independent_plans=()):
        self.gateway = gateway
        self.run = run
        self.plan = plan
        self.independent_plans = independent_plans
        self.tools = tools
        self.round_no = 0
        self.history = ()
        self.pending = ()
        self.closed = False
        self.busy = False

    def _context_mismatch(self, *fields):
        logger.warning("[CompanionV2] 模型续答上下文不一致 task=%s round=%d fields=%s",
                       self.run.task.task_id, self.round_no + 1, ",".join(fields))
        raise TaskError("model_context_mismatch", "continuation must preserve its original authorized context")

    async def generate(self, request, *, history=(), owner_refresh=None, media_refresh=None, on_reply_prefix=None,
                       allow_ceiling_retry=None, allow_background_format_retry=False,
                       reply_prefix_ready=None):
        if self.closed or self.busy or self.round_no > 8:
            raise TaskError("model_session_closed", "original model session cannot generate again")
        original = self.plan.envelope.original
        if self.independent_plans and (request != original or history):
            self._context_mismatch("independent_check_input")
        reasons = [name for name, pair in (("event", (request.event, original.event)),
                ("role_binding", (request.role_binding, original.role_binding)),
                ("audios", (request.audios, original.audios)), ("videos", (request.videos, original.videos)),
                ("native_video_input", (request.native_video_input, original.native_video_input)),
                ("role_instruction", (request.role_instruction, original.role_instruction)),
                ("host_role_instruction", (request.host_role_instruction, original.host_role_instruction)),
                ("context.deferred", (request.context.deferred, original.context.deferred)),
                ("context.unavailable", (request.context.unavailable, original.context.unavailable)),
                ("output_format", (request.output_format, original.output_format)),
                ("response_format", (request.response_format, original.response_format)),
                ("streaming", (request.streaming, original.streaming)),
                ("streaming_mode", (request.streaming_mode, original.streaming_mode)),
                ("response_schema_json", (request.response_schema_json, original.response_schema_json)))
                if pair[0] != pair[1]]
        style_instruction_removed = False
        if not request.instruction.startswith(original.instruction):
            from companion_v2.conversation.style_context import EXPRESSION_STYLE_INSTRUCTION
            style_suffix = "\n" + EXPRESSION_STYLE_INSTRUCTION
            style_instruction_removed = (style_suffix in original.instruction
                and request.instruction == original.instruction.replace(style_suffix, "", 1))
            if not style_instruction_removed:
                reasons.append("instruction")
        if reasons:
            self._context_mismatch(*reasons)
        image_instruction_refresh = False
        if (request.images != original.images or request.reply_images != original.reply_images):
            if media_refresh is None or not media_refresh(original, request):
                self._context_mismatch("images")
            if request.images and any("image" not in provider.capabilities for provider in self.plan.providers):
                raise TaskError("model_capability_mismatch", "generated images require image-capable continuation providers")
            from companion_v2.conversation.media.generated import INSTRUCTION as GENERATED_INSTRUCTION
            from companion_v2.conversation.media.screen import INSTRUCTION as SCREEN_INSTRUCTION, ScreenPromptImage
            # The media owner verified the original images and their material above.
            media_instruction = original.instruction
            if any(isinstance(image, ScreenPromptImage) for image in request.images):
                media_instruction += "\n" + SCREEN_INSTRUCTION
            image_instruction_refresh = request.instruction in (
                media_instruction, media_instruction + "\n" + GENERATED_INSTRUCTION,
            )
        if not isinstance(history, tuple) or len(history) < len(self.history) or tuple(item.call for item in history[len(self.history):]) != self.pending:
            raise TaskError("model_tool_results_missing", "every requested tool needs its ordered original result")
        changed = []
        if request.context.materials[:len(original.context.materials)] != original.context.materials:
            changed.append("context.materials")
        if history[:len(self.history)] != self.history:
            changed.append("tool_history")
        if request.instruction != original.instruction and not style_instruction_removed and not image_instruction_refresh:
            changed.append("instruction")
        if changed and (owner_refresh is None or not owner_refresh(original, request, self.history, history)):
            self._context_mismatch(*changed)
        self.busy = True
        try:
            envelope = replace(self.plan.envelope, original=request, tools=self.tools if self.round_no < 8 else (),
                               tool_history=history)
            with self.gateway.runtime.transaction() as connection:
                self.run.validate()
                self.gateway.router.validate_plan(self.plan)
                connection.execute("""INSERT INTO model_rounds
                    (task_id, round_no, attempt_id, request_hash, state) VALUES (?, ?, ?, ?, 'started')""",
                    (self.run.task.task_id, self.round_no, self.run.claim.attempt_id, digest(envelope)))
            completion = await self.gateway._generate(self.run, self.plan, envelope, self.round_no,
                                                      on_reply_prefix, reply_prefix_ready,
                                                      allow_ceiling_retry=(not self.independent_plans)
                                                      if allow_ceiling_retry is None else allow_ceiling_retry,
                                                      allow_background_format_retry=allow_background_format_retry)
            self.history = history
            self.pending = completion.tool_calls
            self.round_no += 1
            self.closed = completion.draft is not None or completion.captured_output is not None
            if self.independent_plans:
                # These are separate, predeclared classifications of the same
                # sealed input. A failed or unknown call closes the session in
                # the exception path; it can never be replayed as another check.
                self.closed = completion.draft is None or self.round_no >= len(self.independent_plans)
                if not self.closed:
                    self.plan = self.independent_plans[self.round_no]
            return completion
        except BaseException:
            self.closed = True
            raise
        finally:
            self.busy = False
