"""Single-call combined state + calendar intervention with clean sequential fallback.

When Laya routes a private turn as ``intervention_need == "both"`` and both
``STATE_INTERVENTION`` and ``CALENDAR_INTERVENTION`` are authorized and enabled,
this module executes one model call carrying the shared persona, dialogue, and
both domains' materials, returning ``{"state": {...}, "calendar_changes": [...]}``.

Each domain keeps its existing deterministic validators and transactional commit
contracts; if the combined call degrades (schema/parse failure or domain
validation conflict), orchestration cleanly falls back to sequential execution
(state first, then calendar so calendar sees the updated state).
"""

from __future__ import annotations

import json
import logging

from companion_v2.agenda.planning import OWNER as CALENDAR_OWNER
from companion_v2.agenda.planning_inputs import capture as capture_calendar_job
from companion_v2.agenda.planning_inputs import validate as validate_calendar_job
from companion_v2.agenda.planning_output import (
    INTERVENTION_INSTRUCTION as CALENDAR_INTERVENTION_INSTRUCTION,
    parse_intervention,
    planning_schema_hint,
)
from companion_v2.conversation.foreground import PromptMaterial
from companion_v2.execution.models import TaskError, digest, encode_prompt
from companion_v2.role_work.state.model_wire import (
    LOCATION_ENUM_FORMAT_HINT,
    sanitize_location_enums,
)


logger = logging.getLogger(__name__)

# Explicit degradation codes that warrant falling back from the single combined
# call to sequential state -> calendar execution.  Any other error (real V2
# gateway timeouts/transport faults, budget exhaustion/deferral, permission
# revocation, superseded epochs, cancelled/expired attempts, HTTP errors, or
# unknown exceptions) MUST NOT amplify into 2x extra LLM calls.
FALLBACK_DEGRADATION_CODES = frozenset({
    "combined_intervention_output_invalid",
    "combined_intervention_unavailable",
    "planning_output_invalid",
    "role_state_contract",
    "role_mood_contract",
    "model_output_truncated",
    "planning_calendar_changed",
    "state_changed",
    "calendar_revision_conflict",
})

COMBINED_INTERVENTION_INSTRUCTION = (
    "\n本轮同时获授权复核角色状态与角色日程。请一次返回单个联合 JSON 对象，"
    '顶层精确包含 "state" 和 "calendar_changes" 两个字段：\n'
    '- "state"：按上述状态维护 JSON 协议输出完整角色状态对象（' + LOCATION_ENUM_FORMAT_HINT + "）；\n"
    '- "calendar_changes"：按下面日程干预协议输出变更数组（对应原 changes 数组；无日程调整时输出 []）。\n'
    "先结合对话与回执判断角色状态变化，再基于更新后的状态判断角色自身 role_plan 的最小日程调整，"
    "确保状态与日程完全一致；不得修改 user_report、commitment、他人日程、权限或人格。\n"
    + CALENDAR_INTERVENTION_INSTRUCTION
)


def combined_intervention_schema(state_schema: dict) -> dict:
    return {
        "type": "object",
        "required": ["state", "calendar_changes"],
        "additionalProperties": False,
        "properties": {
            "state": state_schema,
            "calendar_changes": planning_schema_hint("intervention")["properties"]["changes"],
        },
    }


def _decode_json_object(raw_text: str):
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise TaskError("combined_intervention_output_invalid", "combined intervention requires a JSON object")
    text = raw_text.strip()
    if text.startswith("```") and text.endswith("```"):
        if "\n" not in text:
            raise TaskError("combined_intervention_output_invalid", "empty combined intervention code fence")
        text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    try:
        data = json.loads(text)
    except (TypeError, ValueError) as error:
        raise TaskError("combined_intervention_output_invalid", "combined intervention output is not valid JSON") from error
    if type(data) is not dict:
        raise TaskError("combined_intervention_output_invalid", "combined intervention output must be a JSON object")
    return data


def prepare_combined_calendar_job(app, context, instruction, request_id, *, expected_input_epoch=None):
    """Run all CalendarPlanning intervention authorization and capture checks."""
    planner = getattr(app, "calendar_planning", None)
    if planner is None or getattr(planner, "closed", False):
        raise TaskError("planning_closed", "planning worker is closed")
    if getattr(planner, "app", None) is None:
        raise TaskError("combined_intervention_unavailable", "calendar planner is not attached")
    app.require_running()
    now = app.tasks.now()
    planner._check_intervention(context, now)
    current_epoch = app.state_maintenance._input_epochs.get(context.key, 0)
    if expected_input_epoch is not None and current_epoch != expected_input_epoch:
        raise TaskError("planning_inputs_changed", "new conversation input superseded this schedule intervention")
    app.calendar.access.check(context, "calendar.write")
    slot = "combined-intervention:" + digest([context.key, request_id])
    job = capture_calendar_job(
        planner,
        context,
        instruction,
        "intervention",
        slot,
        None,
        weather=None,
        weather_location=None,
        manual=True,
        refresh=False,
        role_global=False,
    )
    job["intervention"] = True
    job["input_epoch"] = expected_input_epoch if expected_input_epoch is not None else current_epoch
    return job


def validate_combined_calendar_job(app, calendar_job, at, *, committed=False):
    planner = getattr(app, "calendar_planning", None)
    if planner is None or getattr(planner, "closed", False):
        raise TaskError("planning_closed", "planning worker is closed")
    validate_calendar_job(planner, calendar_job, at, committed=committed)


def combined_calendar_material(calendar_job) -> PromptMaterial:
    return PromptMaterial(CALENDAR_OWNER, "planning_material", encode_prompt(calendar_job["material"]))


def parse_combined_intervention_output(raw_text: str, *, calendar_job, normalize_state=True):
    """Validate top-level ``{state, calendar_changes}`` and delegate calendar checks to ``parse_intervention``."""
    data = _decode_json_object(raw_text)
    if (
        set(data) != {"state", "calendar_changes"}
        or type(data["state"]) is not dict
        or type(data["calendar_changes"]) is not list
    ):
        raise TaskError(
            "combined_intervention_output_invalid",
            "combined intervention output must provide state object and calendar_changes list",
        )
    # Maintenance tracks explicit nulls before applying the same normalization.
    if normalize_state:
        sanitize_location_enums(data["state"])
    calendar_items, calendar_rejected = parse_intervention({"changes": data["calendar_changes"]}, calendar_job)
    return data["state"], calendar_items, calendar_rejected


def apply_combined_calendar_changes(app, context, calendar_job, items, *, task_id: str) -> None:
    """Apply validated calendar intervention changes inside the caller's transaction."""
    for index, change in enumerate(items):
        op_key = f"{task_id}:cal:{index}"
        if change["action"] == "create":
            identifier = "planned-intervention-" + digest([task_id, "cal", index])
            planning_meta = {"mode": "intervention", "slot": calendar_job["slot"]}
            for extra_key in ("interruptibility", "room_category", "outing_kind"):
                if change.get(extra_key):
                    planning_meta[extra_key] = change[extra_key]
            app.calendar.command(
                context,
                identifier=identifier,
                action="create",
                expected_revision=0,
                operation_key=op_key,
                data=change["data"],
                sources=calendar_job["sources"],
                planning=planning_meta,
            )
        else:
            app.calendar.command(
                context,
                identifier=change["id"],
                action={"move": "exception", "refine": "refine", "cancel": "cancel"}[change["action"]],
                expected_revision=change["expected_revision"],
                operation_key=op_key,
                data=change["data"],
                sources=calendar_job["sources"],
            )


def record_combined_calendar_result(app, context, *, task_id: str, saved: int, rejected) -> None:
    planner = getattr(app, "calendar_planning", None)
    if planner is not None and callable(getattr(planner, "_set_result", None)):
        planner._set_result(
            context,
            {
                "state": "succeeded",
                "mode": "intervention",
                "task_id": task_id,
                "saved": saved,
                "replaced": 0,
                "rejected": list(rejected),
                "combined": True,
            },
        )


def _should_fallback_sequential(outcome) -> bool:
    if isinstance(outcome, dict):
        if outcome.get("state") in ("succeeded", "deferred", "unknown", "cancelled"):
            return False
        if outcome.get("replayed") is True:
            return False
        if outcome.get("http_status") is not None:
            return False
        return (
            outcome.get("code") in FALLBACK_DEGRADATION_CODES
            or outcome.get("reason") in FALLBACK_DEGRADATION_CODES
        )
    if isinstance(outcome, TaskError):
        return outcome.code in FALLBACK_DEGRADATION_CODES
    return False


async def run_combined_intervention(app, context, instruction, request_id, *, expected_input_epoch=None):
    """Run one combined state+calendar intervention call via StateMaintenance."""
    calendar_job = prepare_combined_calendar_job(
        app,
        context,
        instruction,
        request_id,
        expected_input_epoch=expected_input_epoch,
    )
    return await app.state_maintenance.run(
        context,
        instruction,
        request_id + ":combined",
        intervention=True,
        expected_input_epoch=expected_input_epoch,
        combined_calendar_job=calendar_job,
    )


async def execute_both_interventions(app, context, instruction, request_id, *, expected_input_epoch=None):
    """Try single-call combined intervention; on degradation fall back to sequential state -> calendar."""
    try:
        combined_outcome = await run_combined_intervention(
            app,
            context,
            instruction,
            request_id,
            expected_input_epoch=expected_input_epoch,
        )
    except Exception as error:
        combined_outcome = error

    if not _should_fallback_sequential(combined_outcome):
        return [combined_outcome]

    logger.info(
        "[CompanionV2] 联合状态与日程干预降级为顺序执行 detail=%s",
        getattr(combined_outcome, "code", type(combined_outcome).__name__)
        if isinstance(combined_outcome, BaseException)
        else (combined_outcome.get("code") or combined_outcome.get("reason") or combined_outcome.get("state")
              if isinstance(combined_outcome, dict) else "unknown"),
    )
    # Sequential fallback: update state first so calendar intervention observes
    # the freshest state instead of racing concurrently.
    outcomes = []
    try:
        outcomes.append(
            await app.state_maintenance.run(
                context,
                instruction,
                request_id + ":state",
                intervention=True,
                expected_input_epoch=expected_input_epoch,
            )
        )
    except Exception as error:
        outcomes.append(error)
    try:
        outcomes.append(
            await app.calendar_planning.run_intervention(
                context,
                instruction,
                request_id + ":calendar",
                expected_input_epoch=expected_input_epoch,
            )
        )
    except Exception as error:
        outcomes.append(error)
    return outcomes


__all__ = [
    "COMBINED_INTERVENTION_INSTRUCTION",
    "FALLBACK_DEGRADATION_CODES",
    "apply_combined_calendar_changes",
    "combined_calendar_material",
    "combined_intervention_schema",
    "execute_both_interventions",
    "parse_combined_intervention_output",
    "prepare_combined_calendar_job",
    "record_combined_calendar_result",
    "run_combined_intervention",
    "validate_combined_calendar_job",
]
