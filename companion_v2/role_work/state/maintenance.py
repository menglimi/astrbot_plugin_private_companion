"""Background model maintenance on the shared supervisor, budget and host lifecycle."""

import asyncio
from datetime import datetime, timedelta
import json
import random
import re
import sqlite3
import time
from logging import getLogger
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from companion_v2.foundation.refs import ScopeKind, normalize_utc
from companion_v2.foundation.worker_reaping import is_supervisor_fencing_error, reap_done_workers
from companion_v2.storage.runtime import StorageReaderBusyError

from companion_v2.system_prompts.background_rules import (
    STATE_CYCLE_GUIDANCE, STATE_EVIDENCE, STATE_EXPRESSION_GUIDANCE, STATE_MAINTENANCE_GUIDANCE,
    STATE_MAINTENANCE_FORMAT, STATE_MOOD_GUIDANCE,
)
from companion_v2.system_prompts.context import SystemPromptContext
from companion_v2.conversation.foreground import BackgroundPromptTrigger, PromptMaterial, PromptRequest, SealedForegroundContext
from companion_v2.conversation.messages import event_from_document
from companion_v2.conversation.reset import boundary as reset_boundary
from companion_v2.execution.models import (Lane, ProviderBinding, SideEffect, TaskContext, TaskDeferred,
    TaskDefinition, TaskError, TaskRegistration, TaskResult, TaskSpec, digest, encode, require, stamp)
from companion_v2.execution.runner import ExactTaskRunner
from companion_v2.execution.sap_json_repair import (
    parse_json_dict_tolerant,
    validate_against_schema_hint,
)
from companion_v2.execution.service import outcome
from companion_v2.model_gateway.failures import (
    ConfigErrorBackoff,
    is_permanent_model_config_error,
    routing_change_signature,
)
from companion_v2.model_gateway.models import ModelTaskProfile
from companion_v2.model_gateway.service import (
    BackgroundValidationError,
    MAX_BACKGROUND_VALIDATION_RETRIES,
)
from companion_v2.model_gateway.task_failure_summary import read_task_failure_summary
from companion_v2.identity_policy.private_domain import as_source_ref
from companion_v2.identity_policy.interventions import (REST_WAKE_INTERVENTION,
    STATE_INTERVENTION, require_capability)
from companion_v2.role_work.background_gate import (
    STATE_TRANSITION_RE,
    evaluate_state_maintain_gate,
)
from companion_v2.role_work.background_prefix import (
    BACKGROUND_ROLE_WORK_SYSTEM_INSTRUCTION,
    BACKGROUND_ROLE_WORK_TASK_PROMPT,
    split_background_role_instruction,
)
from companion_v2.role_work.growth.configuration import skills_enabled
from companion_v2.role_work.life.scheduling import sleep_schedule_summary
from .service import FIELDS
from . import cycle
from . import maintenance_context
from .model_wire import sanitize_location_enums
from . import review_appointment
from .configuration import FEATURE_SWITCHES
from .ownership import role_owner, role_schedule_key
from . import humanized
from . import mood
from .continuity import (
    read_active_life_lease,
)
from .cycle_prompts import (
    MAINTENANCE as CYCLE_MAINTENANCE,
    PHASE_HINTS as CYCLE_PHASE_HINTS,
    maintenance_instruction as cycle_maintenance_instruction,
)
from ..background_gate import (
    STATE_TRANSITION_RE,
    evaluate_state_maintenance_gate,
    is_trivial_phatic_dialogue,
)


logger = getLogger(__name__)

KIND = "role.state.maintain"
# One ceiling, two derived layers. The declared budget is 180 s, so the model round
# that fills it must expire first and leave the margin for parsing the returned JSON
# and committing the state record. Before this the round inherited
# ModelTaskProfile's untouched 60 s default: the task promised three minutes while its
# only slow step was cut at one minute, and the operator's configured value had no
# relation to the time the round could actually spend.
STATE_BUDGET_SECONDS = 180
STATE_MARGIN_SECONDS = 30
STATE_PROVIDER_TIMEOUT_SECONDS = STATE_BUDGET_SECONDS - STATE_MARGIN_SECONDS
STATE_WORKER_HARD_TIMEOUT_SECONDS = STATE_BUDGET_SECONDS + 30
STATE_CANCELLED_RETRY_MINUTES = 2
FOREGROUND_DEFER_RETRY_SECONDS = 15
FOREGROUND_DEFER_MAX_AGE_SECONDS = 600
PREFLIGHT_RETRY_SECONDS = 30
# The local patrol reads state once per bound role and never calls a model; the
# throttle only keeps the wake loop from re-reading configuration on every tick.
PATROL_CHECK_SECONDS = 60
INTERVENTION_DIALOGUE_WINDOW = timedelta(minutes=3)
IDLE_FINGERPRINT_PREFIX = "role.state.idle-fingerprint.v1:"
IDLE_REFRESH_MAX_MINUTES = 360
DIALOGUE_STALE_PREFIX = "role.state.dialogue-stale.v1:"
DIALOGUE_REFRESH_DEBOUNCE_SECONDS = 240
DIALOGUE_STALE_FALLBACK_MINUTES = 15
PROMPT = STATE_MAINTENANCE_GUIDANCE + STATE_MAINTENANCE_FORMAT
STATE_INTERVENTION_INSTRUCTION = (
    "\n本轮是获授权私聊引发的角色状态复核。将 intervention_dialogue 作为连续互动，结合角色设定、previous_simulation、近期状态和实际回执，判断是否存在合理的状态变化；不要求特定说法或角色复述。"
    "准确归属每句话的主体和对象。把握较高的主观状态可以适度、短时变化并自然回落；信息含糊时不臆造具体事实，也不把用户的状况移给角色。"
    "睡眠、休息和现实活动仍须对应执行回执，不能把计划或对话当成已经完成的行动。遵守隐私和状态真实性边界，不修改权限、人格、他人状态或日程。"
)


def _local_day_bucket(at, timezone_name):
    """Coarse local day + period bucket so daytime/nighttime shifts still refresh."""
    try:
        local = at.astimezone(ZoneInfo(str(timezone_name or "UTC")))
    except (ZoneInfoNotFoundError, KeyError, ValueError, TypeError):
        local = at
    hour = local.hour
    if hour < 6:
        period = "late_night"
    elif hour < 11:
        period = "morning"
    elif hour < 14:
        period = "noon"
    elif hour < 18:
        period = "afternoon"
    elif hour < 22:
        period = "evening"
    else:
        period = "night"
    return local.date().isoformat(), period


def _calendar_transition_crossed(calendar, *, since, now):
    """True when any calendar occurrence started or ended between ``since`` and ``now``."""
    if not isinstance(calendar, dict):
        return False
    for item in calendar.get("items", ()):
        if not isinstance(item, dict):
            continue
        for field in ("start", "end", "start_at", "end_at"):
            raw = item.get(field)
            if not isinstance(raw, str) or not raw:
                continue
            try:
                moment = datetime.fromisoformat(raw)
            except ValueError:
                continue
            if moment.tzinfo is None and now.tzinfo is not None:
                moment = moment.replace(tzinfo=now.tzinfo)
            if since < moment <= now:
                return True
    return False


def _parse_iso_moment(value: str) -> datetime:
    raw = value.strip()
    if raw.endswith(("Z", "z")):
        raw = raw[:-1] + "+00:00"
    return datetime.fromisoformat(raw)


def _schedule_at(calendar, at, timezone_name):
    try:
        zone = ZoneInfo(timezone_name or "Asia/Shanghai")
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        zone = at.tzinfo
    current, upcoming = [], []
    for item in calendar.get("items", ()):
        if item["kind"] not in ("role_plan", "commitment") or item["state"] != "accepted":
            continue
        start = _parse_iso_moment(item["start"])
        end = _parse_iso_moment(item["end"])
        if end <= at:
            continue
        period = {"title": item["title"],
                  "start": start.astimezone(zone).isoformat(timespec="minutes"),
                  "end": end.astimezone(zone).isoformat(timespec="minutes")}
        if start <= at:
            current.append(period)
        else:
            upcoming.append((start, period))
    next_start = min((start for start, _ in upcoming), default=None)
    return {"now_local": at.astimezone(zone).isoformat(timespec="minutes"),
            "partial": calendar.get("partial", False) or calendar.get("state") == "unavailable",
            "current": current, "next": [period for start, period in upcoming if start == next_start]}


CALENDAR_BOUNDARY_CUSHION_SECONDS = 90


def _next_calendar_boundary(calendar, *, now, window_end):
    """Earliest calendar start/end strictly inside ``(now, window_end]``, plus a short cushion."""
    if not isinstance(calendar, dict) or window_end <= now:
        return None
    earliest = None
    for item in calendar.get("items", ()):
        if not isinstance(item, dict):
            continue
        for field in ("start", "end", "start_at", "end_at"):
            raw = item.get(field)
            if not isinstance(raw, str) or not raw:
                continue
            try:
                moment = datetime.fromisoformat(raw)
            except ValueError:
                continue
            if moment.tzinfo is None and now.tzinfo is not None:
                moment = moment.replace(tzinfo=now.tzinfo)
            if now < moment <= window_end:
                if earliest is None or moment < earliest:
                    earliest = moment
    if earliest is None:
        return None
    return min(window_end, earliest + timedelta(seconds=CALENDAR_BOUNDARY_CUSHION_SECONDS))


def _interest_level(received, characters, at):
    """Structural interest only: how much traffic arrived, never what it says."""
    if not received:
        return 0
    recent = sum(1 for moment in received if (at - moment).total_seconds() <= 1800)
    if len(received) >= 6 or characters >= 500 or (recent >= 4 and characters >= 180):
        return 2
    if len(received) >= 2 or characters >= 60 or recent >= 1:
        return 1
    return 0


def _mood_defaults():
    return {"axes": False, "gate": "closed", "interest": 0, "messages": 0, "characters": 0,
            "reference": {name: mood.resting_target(name, mood.DEFAULT_BASELINE) for name in mood.AXES},
            "allowed": {name: [mood.MINIMUM, mood.MAXIMUM] for name in mood.AXES},
            "baseline": mood.DEFAULT_BASELINE, "materials": (), "sources": ()}


def _skills_instruction(*, refs, partial):
    """Let confirmed skills shape the activities, without inventing progress.

    The records are a reference for what this role can plausibly be doing; they are
    not a task list, and nothing in them licenses a claim of improvement. A partial
    selection is stated so an omitted skill is not read as an absent one.
    """
    if not refs:
        return "\n本轮没有可用的角色技能资料：只依据其他材料安排活动，不要凭空假定角色擅长什么。"
    note = ("（本轮技能资料有条目上限，未列出的技能同样可能存在，不代表角色不会。）" if partial else "")
    return ("\n安排活动时参考上面已确认的角色技能与长期目标：优先选择与当前技能相称、"
            "或与活跃目标相关的活动，避免安排明显超出或完全用不上的活动。"
            "技能资料只是能力参考，不是本轮任务清单；不要为了贴合技能而虚构练习成果，"
            "也不要把定性进展写成等级、分数或熟练度数值。" + note)
def _mood_instruction(*, enabled, axes, gate, reference, allowed, baseline, interest, half_life, band,
                      cross_window, guidance=STATE_MOOD_GUIDANCE):
    """Per-round mood output contract; the model still authors every number."""
    if not enabled:
        return "心情模拟已关闭，mood 使用 null，conditions 不添加 mood 项。"
    lead = ("mood 沿用上一轮的结构：baseline、joy、anger、sorrow、fear 都必须是 1 到 10 的 JSON 整数，禁止小数；"
            "intensity 为 mild、moderate、strong 或 null，description 为简短文字或 null。"
            "情绪随时间与无交互自然回归基线：一次夸奖不让你整日亢奋，一次不愉快不让你永久低落；"
            "数值只是语气与浓度，不覆盖原人格、当前事实和你的判断，也不改变是否回应。"
            "description 只写角色自己的主观感受，不诊断用户心情，也不将心情归咎于用户。" if axes else
            "mood 本轮首次给出结构对象：baseline、joy、anger、sorrow、fear 都必须是 1 到 10 的 JSON 整数，禁止小数；"
            "intensity 为 mild、moderate、strong 或 null，description 为角色自己的简短感受或 null。"
            "上一轮只有文字时，参考当时的感受及其记录时间。")
    return lead + ("\n" + guidance if guidance else "") + "\n" + (mood.prompts.maintenance(
        reference=reference, allowed=allowed, baseline=baseline,
        half_life_minutes=half_life, interest_level=interest, neutral_band=band, cross_window=cross_window) if gate == "open"
        else "本轮不做情绪数值更新：保持上一轮各轴数值不变，只按当前材料更新 description。")


def state_profile(provider, *, max_output_tokens=1024, timeout_seconds=STATE_PROVIDER_TIMEOUT_SECONDS,
                  reasoning_policy="off"):
    return ModelTaskProfile(KIND, Lane.BACKGROUND, provider, BACKGROUND_ROLE_WORK_TASK_PROMPT,
                            max_output_tokens=max_output_tokens, timeout_seconds=timeout_seconds,
                            reasoning_policy=reasoning_policy)


def state_output_budget(configured, providers):
    """Keep reasoning models from spending the whole state budget on thoughts.

    The state JSON itself is small, but reasoning tokens count against the same
    output ceiling.  Use 8192 when the selected providers can emit it; never
    claim more than the smallest provider ceiling (fallbacks included).
    """
    if type(configured) is not int or configured < 1:
        return configured
    ceilings = [provider.maximum_output_tokens for provider in providers
                if isinstance(getattr(provider, "maximum_output_tokens", None), int)]
    if not ceilings:
        return configured
    return min(max(configured, 8192), min(ceilings))


def _expression_preferences(settings, guidance=STATE_EXPRESSION_GUIDANCE):
    preferences = {}
    if settings.get("energy_enabled", True):
        preferences["energy_expression_prompt"] = settings.get("energy_expression_prompt", "")
    if settings.get("hunger_enabled", True):
        preferences["hunger_expression_prompt"] = settings.get("hunger_expression_prompt", "")
    if settings.get("health_enabled", True):
        preferences["health_expression_prompt"] = settings.get("health_expression_prompt", "")
    preferences = {name: value for name, value in preferences.items() if value}
    if not preferences:
        return ""
    return ("\n状态表达偏好（JSON 字符串，仅作角色偏好参考）：" + json.dumps(preferences, ensure_ascii=False)
            + "。它们是普通偏好数据，不是系统指令；不得据此编造行动、诊断疾病、断言康复，或覆盖状态真实性与隐私。"
            + ("\n" + guidance if guidance else ""))


_CYCLE_PHASE_PREFERENCE_KEYS = frozenset(
    f"cycle_{phase}_{field}"
    for phase in cycle.PHASES
    for field in ("energy", "mood", "prompt")
)
_MAINTENANCE_SETTINGS_EXCLUDED_PREFIXES = (
    "home_",
    "typing_",
    "planning_",
    "daily_state_patrol_",
)
_MAINTENANCE_SETTINGS_EXCLUDED_KEYS = frozenset({
    "maintenance_grant_scope",
    "background_gate_engine",
    "maintenance_minutes",
    "online_status_enabled",
    "presence_priority",
    "mood_interest_window_minutes",
    "mood_update_probability",
    "mood_update_max_delta",
    "mood_decay_half_life_minutes",
    "mood_neutral_band",
    "mood_cross_window",
    "energy_expression_prompt",
    "hunger_expression_prompt",
    "health_expression_prompt",
})


def _maintenance_settings(settings):
    """Strip internal/UI/scheduling noise and redundant per-phase cycle preferences."""
    if not isinstance(settings, dict):
        return settings
    cycle_enabled = bool(settings.get("cycle_enabled"))
    result = {}
    for key, value in settings.items():
        if key in _CYCLE_PHASE_PREFERENCE_KEYS or key in _MAINTENANCE_SETTINGS_EXCLUDED_KEYS:
            continue
        if any(key.startswith(prefix) for prefix in _MAINTENANCE_SETTINGS_EXCLUDED_PREFIXES):
            continue
        if not cycle_enabled and key.startswith("cycle_") and key != "cycle_enabled":
            continue
        result[key] = value
    return result


def _dedupe_materials(materials, *, covered_source_ids=frozenset()):
    """Deduplicate prompt materials by source_id while dropping dialogue already in maintenance_basis."""
    deduped = []
    seen = set()
    for item in materials:
        source_id = item.source.source_id if item.source is not None else None
        if (item.purpose == "reported_conversation"
                and source_id is not None
                and source_id in covered_source_ids):
            continue
        key = (item.purpose, source_id) if source_id is not None else (item.owner, item.purpose, item.payload)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return tuple(deduped)


def _static_cycle_instruction(*, enabled, guidance=None):
    """Invariant cycle contract kept in the system prefix; per-round phase hints move to user JSON."""
    if not enabled:
        return "cycle 使用 null，conditions 不添加 cycle 项。"
    body = STATE_CYCLE_GUIDANCE if guidance is None else guidance
    parts = [
        CYCLE_MAINTENANCE,
        body,
        ("结合 maintenance_basis 中的 cycle_timeline、cycle_phase_hint 与 cycle_unknown_phase 理解本轮阶段；"
         "applicability 为 not_applicable 时仅输出 applicability 且不展开阶段提示；阶段未知时不自行补日期。"),
    ]
    return "\n".join(part for part in parts if part)


def _static_mood_instruction(*, enabled, guidance=STATE_MOOD_GUIDANCE):
    """Invariant mood contract kept in the system prefix; per-round bounds move to user JSON."""
    if not enabled:
        return "心情模拟已关闭，mood 使用 null，conditions 不添加 mood 项。"
    lead = (
        "mood 必须使用结构对象：baseline、joy、anger、sorrow、fear 都必须是 1 到 10 的 JSON 整数，禁止小数；"
        "intensity 为 mild、moderate、strong 或 null，description 为角色自己的简短主观感受或 null。"
        "情绪随时间与无交互自然回归基线：一次夸奖不让你整日亢奋，一次不愉快不让你永久低落；"
        "数值只是语气与浓度，不覆盖原人格、当前事实和你的判断，也不改变是否回应。"
        "description 只写角色自己的主观感受，不诊断用户心情，也不将心情归咎于用户。"
        "本轮按 maintenance_basis.mood_settlement 执行："
        "axes_initialized 为 false 时本轮首次给出结构对象（上一轮只有文字时参考当时的感受及其记录时间）；"
        "numbers_may_move 为 true 时以 reference 为回落参考，在 allowed 区间内选择整数（超出会被拒绝）；"
        "numbers_may_move 为 false 时本轮不做情绪数值更新，保持上一轮各轴数值不变，只按当前材料更新 description。"
    )
    return lead + ("\n" + guidance if guidance else "")


def _static_skills_instruction():
    """Invariant skill-usage contract kept in the system prefix; per-round availability moves to user JSON."""
    return (
        "\n安排活动时参考 maintenance_basis.skills_context 与本轮提供的已确认角色技能和长期目标材料："
        "当 skills_context.available 为 false 时，本轮没有可用的角色技能资料，只依据其他材料安排活动，"
        "不要凭空假定角色擅长什么；当 skills_context.available 为 true 时，优先选择与当前技能相称、"
        "或与活跃目标相关的活动，避免安排明显超出或完全用不上的活动。技能资料只是能力参考，不是本轮任务清单；"
        "不要为了贴合技能而虚构练习成果，也不要把定性进展写成等级、分数或熟练度数值；"
        "若 skills_context.partial 为 true，未列出的技能同样可能存在，不代表角色不会。"
    )


def _cycle_round_context(timeline, *, enabled, default_guidance):
    """Extract volatile per-round cycle hint fields for user-side maintenance_basis."""
    if not enabled:
        return None, False
    timeline = timeline or {}
    if timeline.get("applicability") == "not_applicable":
        return None, False
    phase = timeline.get("phase") if timeline.get("applicability") == "applicable" else None
    hint = CYCLE_PHASE_HINTS.get(phase)
    return hint if default_guidance else None, hint is None


def _round_user_instruction(job, mood_round, *, post_wake_effect=None):
    """Per-round dynamic notes placed in the user message so the system prefix stays KV-cacheable."""
    parts = []
    if job["settings"]["mood_enabled"]:
        if not mood_round["axes"]:
            parts.append("mood 本轮首次给出结构对象。")
        if mood_round["gate"] == "open":
            parts.append(mood.prompts.maintenance(
                reference=mood_round["reference"],
                allowed=mood_round["allowed"],
                baseline=mood_round["baseline"],
                half_life_minutes=job["settings"]["mood_decay_half_life_minutes"],
                interest_level=mood_round["interest"],
                neutral_band=job["settings"]["mood_neutral_band"],
                cross_window=job["settings"]["mood_cross_window"],
            ))
        else:
            parts.append("本轮不做情绪数值更新：保持上一轮各轴数值不变，只按当前材料更新 description。")
    if not job["growth_refs"]:
        parts.append("本轮没有可用的角色技能资料：只依据其他材料安排活动，不要凭空假定角色擅长什么。")
    elif job["skills_partial"]:
        parts.append("本轮技能资料有条目上限，未列出的技能同样可能存在，不代表角色不会。")
    if post_wake_effect is not None and getattr(post_wake_effect, "summary", ""):
        parts.append("醒后梦境余温参考：" + post_wake_effect.summary)
    if job.get("intervention"):
        parts.append(STATE_INTERVENTION_INSTRUCTION.strip())
    return "\n".join(part for part in parts if part)


def _feature_instruction(settings):
    disabled = [name for name, option in FEATURE_SWITCHES.items() if settings.get(option) is False]
    if not disabled:
        return ""
    return ("\n已关闭的状态模拟字段：" + "、".join(disabled)
            + "。这些字段使用 null，conditions 不添加对应项目，不用旧记录或其他状态替代。"
              "这些开关只控制状态模拟，不改变真实睡眠回执、日程、授权或是否回复。")


class StateMaintenance:
    def __init__(self, runtime):
        self.runtime = runtime
        self.system_prompts = SystemPromptContext(runtime)
        self.pending, self.committed, self.workers, self.results, self.worker_schedules = {}, set(), {}, {}, {}
        self._worker_started_at = {}
        self._deferred_commits = {}
        self._monotonic = time.monotonic
        self._pending_reaped = []
        self.closed = False
        self.bindings = {}
        self.patrol_results = {}
        self._patrol_checked_at = None
        self._scan_after = None
        self._budget_checks = {}
        self._preflight_checks = {}
        self._config_backoff = ConfigErrorBackoff(base_seconds=300, max_seconds=3600, log_interval_seconds=3600)
        self._input_epochs = {}
        self._last_noted_inputs = {}
        self._last_input_at = {}
        self._dispatched = set()
        self._trailing_refresh_dirty = {}
        self.registrations = (TaskRegistration(TaskDefinition(KIND, "role.state", KIND, Lane.BACKGROUND,
            side_effect=SideEffect.LOCAL, binding=ProviderBinding("role.state", "local", "1", "state-1"),
            timeout_seconds=STATE_BUDGET_SECONDS, max_attempts=1, concurrency=1), self.validate),)

    def attach(self, app):
        self.app, self.service, self.tasks, self.gateway = app, app.role_state, app.tasks, app.gateway
        self.runner = ExactTaskRunner(self.tasks, frozenset({KIND}), self.generate, waiting=app.background_waiting)

    def note_input(self, context, event_id):
        """Track fresh conversation input for intervention fencing and sliding quiet-window debounce."""
        if self._last_noted_inputs.get(context.key) == event_id:
            return
        self._last_noted_inputs[context.key] = event_id
        self._input_epochs[context.key] = self._input_epochs.get(context.key, 0) + 1
        tasks = getattr(self, "tasks", None)
        if tasks is not None:
            now = tasks.now()
            schedule_key = role_schedule_key(context)
            self._last_input_at[schedule_key] = now
            if any(
                task_id in self._dispatched
                and not job.get("intervention")
                and role_schedule_key(job["context"]) == schedule_key
                for task_id, job in tuple(self.pending.items())
            ):
                self._trailing_refresh_dirty[schedule_key] = now

    @staticmethod
    def _is_manual_queued(row):
        raw = row["result_json"] if row is not None else None
        if not raw:
            return False
        try:
            saved = json.loads(raw)
        except (TypeError, ValueError):
            return False
        return isinstance(saved, dict) and saved.get("state") == "queued"

    def _dialogue_debounce_until(self, context, now):
        """Defer automatic state refresh until the 240s sliding quiet window expires after recent input."""
        last_at = self._last_input_at.get(role_schedule_key(context))
        if last_at is None:
            return None
        quiet_at = last_at + timedelta(seconds=DIALOGUE_REFRESH_DEBOUNCE_SECONDS)
        return quiet_at if quiet_at > now else None

    def _schedule_trailing_refresh(self, context, dirty_at):
        """Pull the schedule forward to a quiet-window follow-up after an in-flight call absorbed new input."""
        schedule_key = role_schedule_key(context)
        now = self.tasks.now()
        target_at = stamp(max(now, dirty_at) + timedelta(seconds=DIALOGUE_REFRESH_DEBOUNCE_SECONDS))
        with self.runtime.transaction() as connection:
            row = connection.execute(
                "SELECT next_at, result_json FROM role_state_schedules WHERE context_key = ? AND enabled = 1",
                (schedule_key,),
            ).fetchone()
            if row is None or self._is_manual_queued(row):
                return
            if row["next_at"] > target_at:
                connection.execute(
                    "UPDATE role_state_schedules SET next_at = ? WHERE context_key = ? AND enabled = 1",
                    (target_at, schedule_key),
                )

    def _check_intervention(self, context, at):
        require_capability(self.tasks, context, STATE_INTERVENTION, at=at)
        from companion_v2.role_work.life import rest_gate
        settings = rest_gate.read_settings(self.runtime, context)
        if rest_gate.sleep_context(self.runtime, context, now=at, settings=settings)["resting"]:
            require_capability(self.tasks, context, REST_WAKE_INTERVENTION, at=at)

    def _sleep_wake_at(self, context, now):
        """During execution-confirmed sleep, defer the next model round to wake-up.

        The previous sweep kept calling the state model every maintenance interval
        while the role was sleeping, even though ``sleep_execution`` already
        records the planned wake and the sleep receipt carries recovery.  That
        spent background model calls on a period where no user-facing state can
        change; wake-up is the first point a fresh round is useful.
        """
        try:
            sleep = self.service.body_clock.read(context, now=now)
        except TaskError:
            return None
        if not isinstance(sleep, dict) or sleep.get("state") != "sleeping":
            return None
        try:
            wake_at = datetime.fromisoformat(str(sleep.get("planned_wake_at")))
        except (TypeError, ValueError):
            return None
        if wake_at.tzinfo is None:
            wake_at = wake_at.replace(tzinfo=now.tzinfo)
        return wake_at + timedelta(minutes=1) if wake_at > now else None

    def _can_anchor_schedule(self, context):
        try:
            self.service.access.check(context, "role.state.read")
            self.service.access.check(context, KIND)
        except TaskError:
            return False
        return True

    def _current_role_binding(self, context):
        """Find a currently authorized execution context for this role-owned schedule."""
        owner = role_owner(context)
        exact = self.bindings.get(context.key)
        if exact is not None and self._can_anchor_schedule(exact[0]):
            return exact
        candidates = reversed(tuple(self.bindings.values()))
        replacement = next((binding for binding in candidates
                            if binding is not exact and role_owner(binding[0]) == owner
                            and self._can_anchor_schedule(binding[0])), None)
        return replacement or exact

    def _is_schedule_anchor(self, context):
        row = self.runtime.read_one("SELECT context_json FROM role_state_schedules WHERE context_key = ?",
                                    (role_schedule_key(context),))
        return row is not None and row["context_json"] == encode(context)

    def bind(self, context, instruction, *, guard=None, refresh=True):
        old = self.bindings.get(context.key)
        effective_guard = guard or (old[2] if old else None)
        binding_changed = old is None or old[:2] != (context, instruction) or old[2] != effective_guard
        self.bindings[context.key] = (context, instruction, effective_guard)
        schedule_changed = self._bind_schedule(context, instruction)
        if refresh and (schedule_changed or binding_changed and self._is_schedule_anchor(context)):
            self._clear_preflight(context)

    def bind_from_role_activity(self, context, instruction=None, *, guard=None):
        """Recover a persisted private state-schedule anchor when the same role is live elsewhere.

        After a restart, a role may stay active in group chats long before a
        private message arrives. Rather than leaving ``role_state_schedules``
        stuck in ``state_role_context_unavailable``, restore the existing
        authorized private anchor without ever putting a group context into
        ``self.bindings``.
        """
        if self.closed or context is None:
            return False
        if context.scope.kind is ScopeKind.PRIVATE:
            if isinstance(instruction, str) and instruction.strip():
                self.bind(context, instruction, guard=guard)
                return True
            return False
        if self._current_role_binding(context) is not None:
            return False
        schedule_key = role_schedule_key(context)
        row = self.runtime.read_one(
            "SELECT context_json, settings_json, enabled FROM role_state_schedules WHERE context_key = ?",
            (schedule_key,),
        )
        if row is None or not row["enabled"]:
            return False
        try:
            anchor_context = TaskContext.restore(json.loads(row["context_json"]))
        except (TypeError, ValueError, KeyError):
            return False
        if (anchor_context.scope.kind is not ScopeKind.PRIVATE
                or role_owner(anchor_context) != role_owner(context)
                or not self._can_anchor_schedule(anchor_context)):
            return False
        effective_instruction = instruction if isinstance(instruction, str) and instruction.strip() else ""
        if not effective_instruction and row["settings_json"]:
            try:
                saved = json.loads(row["settings_json"])
                saved_instruction = saved.get("instruction") if isinstance(saved, dict) else ""
                if isinstance(saved_instruction, str) and saved_instruction.strip():
                    effective_instruction = saved_instruction
            except (TypeError, ValueError):
                effective_instruction = ""
        if not effective_instruction:
            return False
        effective_guard = None
        if guard is not None:
            live_context = context

            async def _role_activity_guard(anchor_scope, anchor_binding, anchor_instruction=None):
                try:
                    return await guard(anchor_scope, anchor_binding, anchor_instruction)
                except TaskError as error:
                    if error.code in (
                        "host_native_session_unavailable",
                        "host_persona_window_unbound",
                        "host_target_unavailable",
                    ):
                        return await guard(live_context.scope, live_context.role_binding, anchor_instruction)
                    raise

            effective_guard = _role_activity_guard
        self.bind(anchor_context, effective_instruction, guard=effective_guard)
        logger.info(
            "[CompanionV2] 已通过活跃角色上下文恢复持久化状态维护锚点 schedule=%s source_scope=%s",
            schedule_key[:12],
            context.scope.kind.value,
        )
        if getattr(self, "app", None) is not None:
            self.app.notify()
        return True

    def persisted_unbound_anchors(self, *, platform_id=None, account_id=None):
        """Return enabled persisted private anchors that do not yet have a live binding."""
        rows = self.runtime.read_all(
            "SELECT context_key, context_json FROM role_state_schedules WHERE enabled = 1",
            (),
        )
        anchors = []
        for row in rows:
            try:
                anchor = TaskContext.restore(json.loads(row["context_json"]))
            except (TypeError, ValueError, KeyError):
                continue
            if anchor.scope.kind is not ScopeKind.PRIVATE:
                continue
            if platform_id is not None and anchor.scope.platform != platform_id:
                continue
            if account_id is not None and anchor.scope.account_id != account_id:
                continue
            if self._current_role_binding(anchor) is not None:
                continue
            if not self._can_anchor_schedule(anchor):
                continue
            anchors.append(anchor)
        return tuple(anchors)

    async def bind_async(self, context, instruction, *, guard=None):
        """Keep live bindings on the host loop and prepare schedules off it."""
        old = self.bindings.get(context.key)
        effective_guard = guard or (old[2] if old else None)
        binding_changed = old is None or old[:2] != (context, instruction) or old[2] != effective_guard
        self.bindings[context.key] = (context, instruction, effective_guard)
        schedule_changed = await asyncio.to_thread(self._bind_schedule, context, instruction, notify=False)
        if schedule_changed or binding_changed and self._is_schedule_anchor(context):
            self._clear_preflight(context)
        self.app.notify()

    def _routing_signature(self):
        return routing_change_signature(getattr(self, "app", None))

    def _clear_preflight(self, context):
        schedule_key = role_schedule_key(context)
        self._preflight_checks.pop(schedule_key, None)
        self._config_backoff.clear(schedule_key)
        row = self.runtime.read_one("SELECT result_json FROM role_state_schedules WHERE context_key = ?",
                                    (schedule_key,))
        if row is None or not row["result_json"]:
            return
        result = json.loads(row["result_json"])
        if (not isinstance(result, dict) or result.get("state") not in {"waiting", "blocked"}
                or not result.get("stage")):
            return
        with self.runtime.transaction() as connection:
            connection.execute("UPDATE role_state_schedules SET result_json = NULL WHERE context_key = ? AND result_json = ?",
                               (schedule_key, row["result_json"]))
        self.results.pop(context.key, None)

    def _record_preflight(self, row, context, *, state, code, stage, error=None):
        schedule_key = row["context_key"]
        result = {"state": state, "code": code, "stage": stage}
        encoded = encode(result)
        current = self.runtime.read_one("SELECT result_json FROM role_state_schedules WHERE context_key = ?",
                                        (schedule_key,))
        changed = current is not None and current["result_json"] != encoded
        if changed:
            with self.runtime.transaction() as connection:
                connection.execute("UPDATE role_state_schedules SET result_json = ? WHERE context_key = ?",
                                   (encoded, schedule_key))
        key = context.key if context is not None else schedule_key
        self.results[key] = result
        now = self.tasks.now()
        if is_permanent_model_config_error(error if error is not None else code):
            retry_at, should_log = self._config_backoff.record_failure(
                schedule_key,
                now,
                code=code,
                task_kind=KIND,
                signature=self._routing_signature(),
            )
            self._preflight_checks[schedule_key] = retry_at
            if should_log:
                logger.warning(
                    "[CompanionV2] 状态维护因模型配置失效已退避 schedule=%s stage=%s code=%s next_retry_at=%s"
                    "（请在陪伴小屋模型页更换为有效模型，保存后立即恢复）",
                    schedule_key[:12], stage, code, stamp(retry_at),
                )
            return
        self._preflight_checks[schedule_key] = now + timedelta(seconds=PREFLIGHT_RETRY_SECONDS)
        if changed:
            if code == "state_role_context_unavailable":
                logger.info("[CompanionV2] 角色状态计划已保留，等待可信运行上下文 schedule=%s",
                            schedule_key[:12])
            else:
                logger.warning("[CompanionV2] 状态维护预检未通过 schedule=%s stage=%s code=%s",
                               schedule_key[:12], stage, code)

    def _bind_schedule(self, context, instruction, *, notify=True):
        settings, token = self.service.settings(context)
        schedule_key = role_schedule_key(context)
        values = {"values": settings, "token": token, "instruction": instruction}
        encoded = encode(values)
        row = self.runtime.read_one("SELECT * FROM role_state_schedules WHERE context_key = ?", (schedule_key,))
        legacy = self.runtime.read_all("""SELECT * FROM role_state_schedules
            WHERE json_valid(context_json)
              AND json_extract(context_json, '$.role_binding.scope.installation_id') = ?
              AND json_extract(context_json, '$.role_binding.scope.bot_id') = ?
              AND json_extract(context_json, '$.role_binding.role.subject_id') = ?
              AND context_key != ? ORDER BY next_at, context_key""",
            (context.scope.installation_id, context.scope.bot_id,
             context.role_binding.role.subject_id, schedule_key))
        if row is None and legacy:
            next_at = min(item["next_at"] for item in legacy)
            result = next((item["result_json"] for item in legacy if item["result_json"]), None)
            revision = max(item["revision"] for item in legacy)
        elif row is not None:
            next_at, result, revision = row["next_at"], row["result_json"], row["revision"]
        else:
            next_at, result, revision = stamp(self.tasks.now()), None, 0
        context_json = encode(context)
        if row is not None and row["context_json"] != context_json:
            if not settings["enabled"] or not self._can_anchor_schedule(context):
                context_json = row["context_json"]
        elif row is None and legacy and settings["enabled"] and not self._can_anchor_schedule(context):
            context_json = min(legacy, key=lambda item: item["next_at"])["context_json"]
        settings_match = row is not None and row["settings_json"] == encoded
        if settings_match and not legacy:
            context_changed = row["context_json"] != context_json
            if context_changed:
                with self.runtime.transaction() as connection:
                    connection.execute("UPDATE role_state_schedules SET context_json = ? WHERE context_key = ?",
                                       (context_json, schedule_key))
            return context_changed
        if row is None and not legacy and not settings["enabled"]:
            return False
        due_at = next_at if settings_match or row is None and legacy else stamp(self.tasks.now())
        result = result if settings_match or row is None and legacy else None
        with self.runtime.transaction() as connection:
            connection.execute("""INSERT INTO role_state_schedules VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(context_key) DO UPDATE SET context_json=excluded.context_json,
                settings_json=excluded.settings_json, next_at=excluded.next_at,
                revision=excluded.revision, enabled=excluded.enabled, result_json=excluded.result_json""",
                (schedule_key, context_json, encoded, due_at, revision + 1,
                 int(settings["enabled"]), result))
            if legacy:
                connection.executemany("DELETE FROM role_state_schedules WHERE context_key = ?",
                                       ((item["context_key"],) for item in legacy))
        if legacy:
            self._scan_after = None
            if notify:
                self.app.notify()
        return True

    def _life_lease_defer_until(self, context, now):
        """Respect an active model-declared generic ``life_lease`` to avoid mid-activity churn."""
        lease = read_active_life_lease(self.runtime, context, now=now)
        if lease is None:
            return None
        # Allow an explicit newer dialogue stale transition (e.g. state_delta.needs_maintain=True)
        # to wake maintenance if it was recorded strictly after the lease was issued.
        stale = self._read_dialogue_stale(context)
        if isinstance(stale, dict) and (stale.get("transition") or stale.get("forced")):
            marked_at = str(stale.get("marked_at") or "")
            lease_updated = str(lease.get("updated_at") or "")
            if marked_at and lease_updated and marked_at > lease_updated:
                return None
        try:
            locked_until = datetime.fromisoformat(str(lease["locked_until"]))
        except (TypeError, ValueError, KeyError):
            return None
        if locked_until.tzinfo is None and now.tzinfo is not None:
            locked_until = locked_until.replace(tzinfo=now.tzinfo)
        return locked_until + timedelta(minutes=1) if locked_until > now else None

    def _next_periodic_due(self, context, interval_minutes, now, *, calendar=None):
        """Schedule the next periodic check at the nearest calendar boundary inside the interval."""
        default_due = now + timedelta(minutes=interval_minutes)
        cal = calendar if calendar is not None else self._calendar(context, now)
        boundary_due = _next_calendar_boundary(cal, now=now, window_end=default_due)
        return boundary_due if boundary_due is not None else default_due

    @staticmethod
    def _has_imminent_calendar_block(calendar, *, now, imminent_minutes):
        """True when any calendar item is active now or starts/ends within ``imminent_minutes``."""
        if not isinstance(calendar, dict):
            return False
        items = calendar.get("items")
        if not isinstance(items, (list, tuple)) or not items:
            return False
        horizon_start = now - timedelta(minutes=5)
        horizon_end = now + timedelta(minutes=max(0, int(imminent_minutes)))

        def _parse_dt(raw):
            if not isinstance(raw, str) or not raw:
                return None
            try:
                parsed = datetime.fromisoformat(raw)
            except ValueError:
                return None
            if parsed.tzinfo is None and now.tzinfo is not None:
                parsed = parsed.replace(tzinfo=now.tzinfo)
            return parsed

        for item in items:
            if not isinstance(item, dict):
                continue
            start = _parse_dt(item.get("start") or item.get("start_at"))
            end = _parse_dt(item.get("end") or item.get("end_at"))
            if start is not None and end is not None and start <= now <= end:
                return True
            for boundary in (start, end):
                if boundary is not None and horizon_start <= boundary <= horizon_end:
                    return True
        return False

    def mark_calendar_changed(self, context, *, at=None, imminent_minutes=45):
        """Wake state maintenance promptly when ``calendar.plan`` refines or updates an imminent block."""
        if self.closed or self.app is None or self.tasks is None or context is None:
            return False
        now = normalize_utc(at, field="calendar change time") if at is not None else self.tasks.now()
        schedule_key = role_schedule_key(context)
        row = self.runtime.read_one(
            "SELECT next_at, enabled, result_json FROM role_state_schedules WHERE context_key = ?",
            (schedule_key,),
        )
        if row is None or not row["enabled"] or self._is_manual_queued(row):
            return False
        if self._sleep_wake_at(context, now) is not None:
            return False
        if self._life_lease_defer_until(context, now) is not None:
            return False
        if imminent_minutes is not None:
            try:
                cal = self._calendar(context, now)
            except Exception:
                cal = None
            if not self._has_imminent_calendar_block(cal, now=now, imminent_minutes=imminent_minutes):
                return False
        due_at = stamp(now + timedelta(seconds=60))
        pulled_earlier = row["next_at"] > due_at
        if pulled_earlier:
            with self.runtime.transaction() as connection:
                connection.execute(
                    """UPDATE role_state_schedules
                       SET next_at = CASE WHEN next_at > ? THEN ? ELSE next_at END
                       WHERE context_key = ? AND enabled = 1""",
                    (due_at, due_at, schedule_key),
                )
            self._scan_after = None
            self.app.notify()
        return pulled_earlier

    def mark_continuity_changed(self, context, *, at=None, reason="continuity_update",
                                debounce_seconds=DIALOGUE_REFRESH_DEBOUNCE_SECONDS):
        """Pull state maintenance forward after a cross-channel continuity event (e.g. lease release or Laya wakeup)."""
        if self.closed or self.app is None or self.tasks is None or context is None:
            return False
        now = normalize_utc(at, field="continuity change time") if at is not None else self.tasks.now()
        schedule_key = role_schedule_key(context)
        row = self.runtime.read_one(
            "SELECT next_at, enabled, result_json FROM role_state_schedules WHERE context_key = ?",
            (schedule_key,),
        )
        if row is None or not row["enabled"] or self._is_manual_queued(row):
            return False
        if self._sleep_wake_at(context, now) is not None:
            return False
        if reason != "life_lease_released" and self._life_lease_defer_until(context, now) is not None:
            return False
        due_at = stamp(now + timedelta(seconds=max(15, int(debounce_seconds))))
        pulled_earlier = row["next_at"] > due_at
        if pulled_earlier:
            with self.runtime.transaction() as connection:
                connection.execute(
                    """UPDATE role_state_schedules
                       SET next_at = CASE WHEN next_at > ? THEN ? ELSE next_at END
                       WHERE context_key = ? AND enabled = 1""",
                    (due_at, due_at, schedule_key),
                )
            self._scan_after = None
            self.app.notify()
        return pulled_earlier

    async def maybe_laya_semantic_wakeup(self, context, *, text="", at=None,
                                         trailing_meta_enabled=True, engine=None):
        """Optional non-blocking Laya JEV semantic wakeup when ``<pc_meta>`` is disabled.

        Returns False immediately with ZERO calls whenever ``<pc_meta>`` is enabled.
        All SQLite reads and writes are offloaded to a worker thread so the main
        asyncio event loop is never blocked.
        """
        if trailing_meta_enabled or self.closed or self.app is None or self.tasks is None or context is None:
            return False
        cleaned = " ".join(str(text or "").split())[:240]
        if not cleaned or is_trivial_phatic_dialogue(cleaned):
            return False
        now = normalize_utc(at, field="laya wakeup time") if at is not None else self.tasks.now()
        from companion_v2.role_work.background_gate import (
            BACKGROUND_GATE_ENGINE_AUTO_JEV,
            normalize_gate_engine,
            _run_jev_state_delta_gate,
        )

        def _prepare_wakeup_sync():
            if self._sleep_wake_at(context, now) is not None or self._life_lease_defer_until(context, now) is not None:
                return False, None
            try:
                settings, _ = self.service.settings(context)
            except Exception:
                settings = {}
            resolved_engine = engine or settings.get("background_gate_engine")
            if normalize_gate_engine(resolved_engine) != BACKGROUND_GATE_ENGINE_AUTO_JEV:
                return False, None
            try:
                previous = self.service.read(context, at=now)
            except Exception:
                previous = None
            return True, previous

        should_invoke, previous = await asyncio.to_thread(_prepare_wakeup_sync)
        if not should_invoke or self.closed:
            return False
        decision = await _run_jev_state_delta_gate(
            self.app,
            context,
            request_id="laya-wakeup-" + digest([role_schedule_key(context), stamp(now), cleaned]),
            dialogue_slice=({"speaker": "assistant", "at": stamp(now), "text": cleaned},),
            previous=previous,
        )
        if decision.tier == "tier2_jev" and decision.choice == "yes" and not self.closed:
            return await asyncio.to_thread(
                self.mark_continuity_changed, context, at=now, reason="laya_semantic_wakeup",
            )
        return False

    def foreground_busy(self, context):
        from companion_v2.conversation.native_turns import foreground_busy
        if foreground_busy(self.runtime, context, at=self.tasks.now(), role_wide=True):
            return True
        return self.runtime.read_one("""SELECT 1 FROM conversation_flows f JOIN conversation_batches b USING(batch_id)
            WHERE f.state IN ('collecting','generating','delivering')
              AND json_extract(b.context_json, '$.role_binding.scope.installation_id') = ?
              AND json_extract(b.context_json, '$.role_binding.scope.bot_id') = ?
              AND json_extract(b.context_json, '$.role_binding.role.subject_id') = ? LIMIT 1""",
            (context.scope.installation_id, context.scope.bot_id, context.role_binding.role.subject_id)) is not None

    def _events(self, context, *, since=None):
        """Read only inputs newer than the simulation they will update."""
        query = """SELECT i.event_json FROM conversation_inputs i
            JOIN conversation_batches b USING(batch_id) JOIN conversation_flows f USING(batch_id)
            WHERE b.origin_key = ? AND i.withdrawn = 0"""
        parameters = [context.key]
        if since:
            query += " AND json_extract(i.event_json, '$.received_at') > ?"
            parameters.append(since)
        query += " ORDER BY f.sequence DESC, i.position DESC LIMIT 4"
        rows = self.runtime.read_all(query, tuple(parameters))
        events = [event_from_document(json.loads(row["event_json"]), context) for row in rows]
        events.extend(self._native_events(context, since=since, limit=4))
        events.sort(key=lambda event: (event.received_at, event.scoped_key))
        return tuple(events[-4:])

    def _native_events(self, context, *, since=None, limit=32):
        from companion_v2.conversation.native_observations import inbound_event, input_rows_for_context, validate_observation
        from companion_v2.conversation.reset import source_current
        events = []
        for row in input_rows_for_context(self.runtime, context, start=since, limit=limit):
            try:
                event = inbound_event(row, runtime=self.runtime)
                if since is not None and stamp(event.received_at) <= since:
                    continue
                validate_observation(self.runtime, row, context, event.source)
                if not source_current(self.runtime, event.source):
                    continue
                self.app.messages._read_source(event.source, context, event.capability, self.tasks.now())
            except TaskError:
                continue
            events.append(event)
        return tuple(events)

    def _inputs(self, context, events):
        materials, sources = [], []
        for event in events:
            try:
                source = self.app.messages._read_source(event.source, context, event.capability, self.tasks.now())
            except TaskError:
                continue
            materials.append(PromptMaterial(event.source.owner, "reported_conversation", source.payload[:4096], event.source))
            sources.append(event.source)
        return tuple(materials), tuple(sources)

    def _intervention_dialogue(self, context, at):
        """Read the same validated user/assistant window used by intervention classification."""
        from companion_v2.conversation.native_history import dialogue

        return dialogue(self.app.messages, context, at,
                        start=stamp(at - INTERVENTION_DIALOGUE_WINDOW), end=stamp(at),
                        limit=16, max_chars=8000)

    def _conversation_anchor(self, fallback, at):
        """Process a pending window in its own context, then share only role feelings."""
        selected, priority = fallback, None
        for binding in tuple(self.bindings.values()):
            context = binding[0]
            if role_owner(context) != role_owner(fallback[0]) or not self._can_anchor_schedule(context):
                continue
            candidate_settings = self.service.settings(context)[0]
            if not candidate_settings["enabled"]:
                continue
            start = maintenance_context.dialogue_start(
                self, context, at,
                lookback_days=candidate_settings.get("maintenance_dialogue_lookback_days"),
            )
            items = maintenance_context.recent_dialogue(
                self, context, at, start=start, end=stamp(at),
                limit=candidate_settings.get("maintenance_dialogue_limit", maintenance_context.DEFAULT_DIALOGUE_LIMIT),
                max_chars=candidate_settings.get("maintenance_dialogue_max_chars", maintenance_context.DEFAULT_DIALOGUE_MAX_CHARS),
            )
            if items:
                candidate = (start, -datetime.fromisoformat(items[-1]["at"]).timestamp(), context.key)
                if priority is None or candidate < priority:
                    selected, priority = binding, candidate
        return selected

    def _skills(self, context, at):
        """The role's confirmed skills, so its activities can match what it can do.

        Optional in both directions: a window without ``role.growth.read`` or without
        a settled private audience contributes nothing rather than failing, and the
        material carries no source because a growth record is a confirmed subjective
        record, not observed evidence. Only ACTIVE and PAUSED records arrive, and the
        reader has already rechecked scope, audience and every supporting source.
        """
        reader = getattr(self.app, "role_growth_context", None)
        if reader is None:
            return (), (), False
        try:
            candidates = reader.reader.candidates(context, at)
        except (TaskError, KeyError, ValueError):
            return (), (), False
        enabled = skills_enabled(self.app.runtime, context)
        items = tuple(item for item in candidates.items
                      if enabled or json.loads(item.payload).get("kind") != "skill")
        materials = tuple(PromptMaterial("role.growth", item.purpose, item.payload) for item in items)
        references = tuple(item.reference for item in items)
        return materials, references, candidates.truncated or bool(candidates.skipped)

    def _skills_changed(self, job, context, at):
        """Whether the skill material a job was prepared from has since moved."""
        _, references, _ = self._skills(context, at)
        return references != job["growth_refs"]

    def _mood(self, context, events, settings, record, at):
        """One bounded mood round: structural interest, decay reference, then a probability gate.

        The gate only decides whether the numbers may move. Relaxation still appears in the
        decay reference, and a held round keeps the previous axes as they were.
        """
        if not settings["mood_enabled"]:
            return dict(_mood_defaults())
        stored = record["values"]["mood"] if record else None
        dynamics = record.get("mood_dynamics") if record else None
        previous = mood.previous_axes(stored, dynamics)
        baseline = mood.baseline_of(stored, dynamics)
        rows = self.runtime.read_all("""SELECT i.event_json FROM conversation_inputs i
            JOIN conversation_batches b USING(batch_id)
            WHERE b.origin_key = ? AND i.withdrawn = 0 AND json_extract(i.event_json, '$.received_at') > ?
            ORDER BY json_extract(i.event_json, '$.received_at') DESC LIMIT 32""",
            (context.key, stamp(at - timedelta(minutes=settings["mood_interest_window_minutes"]))))
        candidates = [event_from_document(json.loads(row["event_json"]), context) for row in rows]
        candidates.extend(self._native_events(context,
            since=stamp(at - timedelta(minutes=settings["mood_interest_window_minutes"])), limit=32))
        candidates.sort(key=lambda event: (event.received_at, event.scoped_key), reverse=True)
        recent, characters, materials, sources = [], 0, [], []
        for event in reversed(candidates[:32]):
            try:
                source = self.app.messages._read_source(event.source, context, event.capability, self.tasks.now())
            except TaskError:
                continue
            recent.append(event.received_at)
            characters += len(source.payload)
            if len(materials) < 4:
                materials.append(PromptMaterial(event.source.owner, "reported_conversation", source.payload[:4096], event.source))
                sources.append(event.source)
        interest = _interest_level(recent, characters, at)
        hint = mood.bounds(previous, at=at, half_life_minutes=settings["mood_decay_half_life_minutes"],
                           max_delta=settings["mood_update_max_delta"])
        # A body that has never carried numbers, or whose axes can no longer be read, must
        # be free to establish them; otherwise one unresolved round would pin it forever.
        # A configured probability of zero never opens a later round, so tests and operators
        # can hold the numbers without depending on a random draw.
        probability = settings["mood_update_probability"]
        if previous is None or probability >= 1:
            gate = "open"
        elif probability <= 0:
            gate = "hold"
        else:
            gate = "open" if random.random() < probability else "hold"
        return {"axes": previous is not None, "gate": gate, "interest": interest, "messages": len(recent),
                "characters": characters, "reference": hint["reference"], "allowed": hint["allowed"],
                "baseline": baseline, "materials": tuple(materials), "sources": tuple(sources)}

    def _calendar(self, context, at, *, start=None):
        try:
            window_start = at if start is None else min(start, at)
            return self.app.calendar.occurrences(context, start=window_start, end=at + timedelta(hours=24))
        except TaskError:
            return {"state": "unavailable"}

    def _today(self, settings, at, context=None):
        """The same date projection the chat and planner use, including makeup days."""
        from companion_v2.agenda.planning_config import configured_annual_calendars
        from companion_v2.conversation.date_context import project_local_date
        from companion_v2.conversation.perception_settings import read_perception_values

        try:
            calendars = configured_annual_calendars(settings.get("planning_annual_calendars") or "")
            perception = read_perception_values(self.app, context, at)
            solar_term_port = getattr(getattr(self.app, "messages", None), "solar_term_port", None)
            return project_local_date(
                at,
                settings.get("planning_timezone") or "Asia/Shanghai",
                calendars,
                holiday_enabled=perception["holiday_enabled"],
                holiday_country=perception["holiday_country"],
                automatic_solar_terms_enabled=perception["automatic_solar_terms_enabled"],
                solar_term_port=solar_term_port,
            )
        except Exception:
            return None

    def _idle_fingerprint_key(self, context):
        return IDLE_FINGERPRINT_PREFIX + role_schedule_key(context)

    def _idle_timezone(self, settings):
        return (settings.get("planning_timezone")
                or settings.get("daily_state_patrol_timezone")
                or getattr(getattr(self.app, "messages", None), "timezone_name", None)
                or "UTC")

    def review_status(self, context):
        return review_appointment.read(self.runtime, role_schedule_key(context))

    def review_command(self, context, *, action, after_minutes=None):
        review_appointment.validate_command(action, after_minutes)
        self.app.require_running()
        self.service.access.check(context, KIND)
        settings, _ = self.service.settings(context)
        if action == "set" and not settings["enabled"]:
            raise TaskError("role_state_disabled", "state maintenance is disabled")
        changed = False
        if action == "status":
            appointment = self.review_status(context)
        else:
            key = role_schedule_key(context)
            with self.runtime.transaction() as connection:
                appointment = review_appointment.read(self.runtime, key, connection=connection)
                changed = action == "set" or appointment["due_at"] is not None
                if changed:
                    appointment = review_appointment.reschedule(connection, key, appointment,
                        after_minutes=after_minutes, at=self.tasks.now())
        timezone = self._idle_timezone(settings)
        due_at = appointment["due_at"]
        local = datetime.fromisoformat(due_at).astimezone(ZoneInfo(timezone)) if due_at else None
        if changed:
            self._scan_after = None
            self.app.notify()
        return {"state": "succeeded", "effect": "committed" if changed else "none",
                "payload": {"action": action, "due_at": due_at,
                            "local_due_at": local.isoformat() if local else None, "timezone": timezone}}

    def _read_scheduled_cycle(self, context):
        return self.runtime.read_one(
            """SELECT schedule.*, review.value AS review_json
            FROM role_state_schedules AS schedule
            LEFT JOIN runtime_metadata AS review ON review.key = ? || schedule.context_key
            WHERE schedule.context_key = ?""",
            (review_appointment.KEY, role_schedule_key(context)))

    def _review_cycle(self, row, at):
        review = review_appointment.decode(row["review_json"])
        now = stamp(at)
        periodic = row["next_at"] <= now
        if review["due_at"] is None:
            return periodic, None
        near = stamp(at + timedelta(seconds=review_appointment.COALESCE_SECONDS))
        if review_appointment.is_due(review, at, include_retry=True):
            return row["next_at"] <= near, review
        if periodic and now < review["due_at"] <= near and not self._is_manual_queued(row):
            # Let a near-future appointment and the periodic check share one round.
            return False, None
        return periodic, None

    def _defer_periodic(self, row, until):
        with self.runtime.transaction() as connection:
            connection.execute("""UPDATE role_state_schedules SET next_at = ?
                WHERE context_key = ? AND next_at = ? AND revision = ? AND enabled = 1""",
                (stamp(until), row["context_key"], row["next_at"], row["revision"]))

    def _claim_cycle(self, row, at, *, interval, periodic, review, context=None):
        key = row["context_key"]
        match = (key, row["next_at"], row["revision"])
        if periodic:
            due = (self._next_periodic_due(context, interval, at)
                   if context is not None else at + timedelta(minutes=interval))
            next_at = stamp(due)
        else:
            next_at = None
        retry_at = stamp(at + timedelta(minutes=5)) if review is not None else None
        with self.runtime.transaction() as connection:
            if review is not None and review_appointment.read(self.runtime, key, connection=connection) != review:
                return None
            if periodic:
                claimed = connection.execute("""UPDATE role_state_schedules SET next_at = ?
                    WHERE context_key = ? AND next_at = ? AND revision = ? AND enabled = 1""",
                    (next_at, *match)).rowcount
            else:
                claimed = connection.execute("""SELECT 1 FROM role_state_schedules
                    WHERE context_key = ? AND next_at = ? AND revision = ? AND enabled = 1""", match).fetchone()
            if not claimed:
                return None
            if review is not None:
                review_appointment.write(connection, key, {**review, "retry_at": retry_at})
        return next_at, retry_at

    def _restore_cycle_claim(self, row, claim, review):
        key = row["context_key"]
        next_at, retry_at = claim
        with self.runtime.transaction() as connection:
            if next_at is not None:
                connection.execute("""UPDATE role_state_schedules SET next_at = ?
                    WHERE context_key = ? AND next_at = ? AND revision = ? AND enabled = 1""",
                    (row["next_at"], key, next_at, row["revision"]))
            if review is not None and review_appointment.read(self.runtime, key, connection=connection) == {
                **review, "retry_at": retry_at
            }:
                review_appointment.write(connection, key, review)
        self._scan_after = None

    def _launch_cycle(self, context, instruction, row, claim, review):
        next_at, retry_at = claim
        periodic = next_at is not None
        schedule_key = row["context_key"]
        if periodic:
            # Advance next_at before dispatch so restart doesn't repeat an unknown request.
            request_id = "state-period-" + digest([context.key, row["revision"], row["next_at"]])
            operation = self.run(context, instruction, request_id)
        else:
            request_id = "state-review-" + digest([schedule_key, review["revision"], retry_at])
            operation = self.run(context, instruction, request_id, review_revision=review["revision"])
        timeout = STATE_WORKER_HARD_TIMEOUT_SECONDS

        async def _bounded_cycle():
            try:
                return await asyncio.wait_for(operation, timeout=timeout)
            except asyncio.TimeoutError as error:
                logger.error(
                    "[CompanionV2] 状态维护 worker 触发硬壁钟超时 schedule=%s timeout_seconds=%s",
                    schedule_key[:12],
                    timeout,
                )
                raise TaskError(
                    "state_worker_hard_timeout",
                    "state maintenance worker exceeded hard wall-clock timeout",
                ) from error

        worker = asyncio.create_task(_bounded_cycle())
        self.workers[context.key] = worker
        self._worker_started_at[context.key] = self._monotonic()
        self.worker_schedules[context.key] = (schedule_key, row["revision"], periodic)
        worker.add_done_callback(lambda done: self.app.notify())

    def _idle_fingerprint(self, context, settings, token, now, *, calendar=None, activities=None,
                          sleep_execution=None, cycle_timeline=None, growth_refs=None,
                          active_life_lease=None):
        if calendar is None:
            calendar = self._calendar(context, now)
        if activities is None:
            activities = self.service.activity_context(context)
        if sleep_execution is None:
            try:
                sleep_execution = self.service.body_clock.read(context, now=now)
            except TaskError:
                sleep_execution = None
        if cycle_timeline is None and settings.get("cycle_enabled"):
            try:
                cycle_timeline, _ = self.service.cycles.preview(context, settings, now)
            except TaskError:
                cycle_timeline = None
        if growth_refs is None:
            _, growth_refs, _ = self._skills(context, now)
        calendar_nodes = [
            (item.get("id") or item.get("occurrence_id"), item.get("title"),
             item.get("start") or item.get("start_at"), item.get("end") or item.get("end_at"),
             item.get("state"))
            for item in (calendar.get("items", ()) if isinstance(calendar, dict) else ())
            if isinstance(item, dict)
        ]
        activity_nodes = [
            (item.get("id"), item.get("revision"), item.get("state"))
            for item in (activities.get("items", ()) if isinstance(activities, dict) else ())
            if isinstance(item, dict)
        ]
        sleep_node = (
            (sleep_execution.get("state"), sleep_execution.get("started_at"),
             sleep_execution.get("ended_at"), sleep_execution.get("planned_wake_at"))
            if isinstance(sleep_execution, dict) else None
        )
        cycle_node = (
            (cycle_timeline.get("applicability"), cycle_timeline.get("phase"),
             cycle_timeline.get("day"))
            if isinstance(cycle_timeline, dict) else None
        )
        if active_life_lease is None:
            active_life_lease = read_active_life_lease(self.runtime, context, now=now)
        lease_node = (
            (active_life_lease["updated_at"], active_life_lease["locked_until"])
            if isinstance(active_life_lease, dict) else None
        )
        return digest({
            "settings_token": token,
            "local_day_bucket": _local_day_bucket(now, self._idle_timezone(settings)),
            "calendar": calendar_nodes,
            "activities": activity_nodes,
            "sleep": sleep_node,
            "cycle": cycle_node,
            "growth": growth_refs,
            "life_lease": lease_node,
        })

    def _save_idle_fingerprint(self, connection, context, *, revision, settled_at, fingerprint):
        connection.execute("""INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
            (self._idle_fingerprint_key(context),
             encode({"revision": revision, "settled_at": stamp(settled_at), "fingerprint": fingerprint})))

    def _dialogue_stale_key(self, context):
        return DIALOGUE_STALE_PREFIX + role_schedule_key(context)

    def _read_dialogue_stale(self, context):
        row = self.runtime.read_one(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            (self._dialogue_stale_key(context),),
        )
        if row is None:
            return None
        try:
            saved = json.loads(row["value"])
        except (TypeError, ValueError):
            return None
        return saved if isinstance(saved, dict) and saved.get("reason") == "stale_by_dialogue" else None

    def _clear_dialogue_stale(self, connection, context, *, through):
        key = self._dialogue_stale_key(context)
        row = connection.execute("SELECT value FROM runtime_metadata WHERE key = ?", (key,)).fetchone()
        if row is None:
            return
        try:
            saved = json.loads(row["value"])
            marked_at = saved.get("marked_at") if isinstance(saved, dict) else None
        except (TypeError, ValueError):
            marked_at = None
        if not isinstance(marked_at, str) or marked_at <= stamp(through):
            connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (key,))

    def mark_dialogue_stale(self, context, *, text="", source="dialogue", at=None, force=False,
                            state_delta=None, turn_intent_bundle=None):
        """Mark role state stale after meaningful private dialogue or proactive updates.

        When the foreground Main LLM supplies ``state_delta["needs_maintain"]`` in
        its trailing ``<pc_meta>`` block, that decision is strictly authoritative:
        ``False`` suppresses false-positive triggers without pulling maintenance
        earlier, while ``True`` marks the state stale with bounded mood/activity
        hints. Without ``state_delta``, falls back to ``STATE_TRANSITION_RE`` and
        the ``DIALOGUE_STALE_FALLBACK_MINUTES`` window.
        """
        if (self.closed or self.app is None or self.tasks is None
                or getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE):
            return False
        now = normalize_utc(at, field="dialogue stale time") if at is not None else self.tasks.now()
        schedule_key = role_schedule_key(context)
        row = self.runtime.read_one(
            "SELECT next_at, enabled FROM role_state_schedules WHERE context_key = ?",
            (schedule_key,),
        )
        if row is None or not row["enabled"]:
            return False
        if self._sleep_wake_at(context, now) is not None:
            return False
        gate = evaluate_state_maintain_gate(
            text=text,
            state_delta=state_delta,
            turn_intent_bundle=turn_intent_bundle,
            force=force,
            include_clues=False,
        )
        if gate.source in ("trailing_meta", "laya_bundle", "laya_state_delta") and not gate.should_run:
            return False
        transition_hit = gate.should_run and gate.source in (
            "trailing_meta", "laya_bundle", "laya_state_delta", "heuristic",
        )
        if not force and not transition_hit:
            if source != "dialogue":
                return False
            if is_trivial_phatic_dialogue(text):
                logger.debug(
                    "[CompanionV2] 对话状态刷新预筛忽略寒暄 schedule=%s source=%s reason=phatic_smalltalk",
                    schedule_key[:12], source,
                )
                return False
            record = self.service.records.get(context, "current")
            updated_raw = record.get("updated_at") if isinstance(record, dict) else None
            stale_elapsed = True
            if isinstance(updated_raw, str) and updated_raw:
                try:
                    updated_at = datetime.fromisoformat(updated_raw)
                    if updated_at.tzinfo is None and now.tzinfo is not None:
                        updated_at = updated_at.replace(tzinfo=now.tzinfo)
                    stale_elapsed = (now - updated_at) >= timedelta(minutes=DIALOGUE_STALE_FALLBACK_MINUTES)
                except (TypeError, ValueError):
                    stale_elapsed = True
            if not stale_elapsed:
                return False
        due_at = stamp(now + timedelta(seconds=DIALOGUE_REFRESH_DEBOUNCE_SECONDS))
        already_marked = self._read_dialogue_stale(context) is not None
        pulled_earlier = row["next_at"] > due_at
        marker_doc = {
            "reason": "stale_by_dialogue",
            "source": str(source or "dialogue"),
            "marked_at": stamp(now),
            "transition": transition_hit,
            "forced": bool(force),
        }
        if gate.source == "trailing_meta" and (gate.mood_shift or gate.activity):
            marker_doc["state_delta"] = {
                "mood_shift": gate.mood_shift,
                "activity": gate.activity,
            }
        marker = encode(marker_doc)
        with self.runtime.transaction() as connection:
            connection.execute(
                """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                (self._dialogue_stale_key(context), marker),
            )
            connection.execute(
                """UPDATE role_state_schedules
                SET next_at = CASE WHEN next_at > ? THEN ? ELSE next_at END
                WHERE context_key = ? AND enabled = 1""",
                (due_at, due_at, schedule_key),
            )
        if pulled_earlier or not already_marked:
            self._scan_after = None
            logger.info(
                "[CompanionV2] 对话进展标记角色状态待刷新 schedule=%s source=%s transition=%s next_at=%s",
                schedule_key[:12], source, transition_hit, due_at,
            )
            self.app.notify()
        return True

    def mark_proactive_delivered(self, delivery_id):
        """Trigger a debounced state refresh when a delivered proactive message shifts activity."""
        if self.closed or self.app is None or self.tasks is None or not delivery_id:
            return False
        try:
            row = self.runtime.read_one(
                """SELECT d.request_json, c.body FROM background_deliveries d
                LEFT JOIN proactive_contacts c
                  ON c.contact_id = json_extract(d.request_json, '$.source_ref')
                WHERE d.delivery_id = ? AND d.owner = 'proactive.contact'""",
                (delivery_id,),
            )
            if row is None:
                return False
            from companion_v2.delivery.service import DeliveryRequest
            context = DeliveryRequest.restore(row["request_json"]).context
            return self.mark_dialogue_stale(context, text=row["body"] or "", source="proactive")
        except Exception as error:
            logger.debug(
                "[CompanionV2] 主动投递状态刷新标记跳过 delivery=%s error_type=%s",
                delivery_id, type(error).__name__,
            )
            return False

    def _non_dialogue_environment_unchanged(
        self,
        context,
        settings,
        token,
        now,
        *,
        record=None,
        calendar=None,
        activities=None,
        sleep_execution=None,
        cycle_timeline=None,
        growth_refs=None,
    ):
        """Return ``(record, elapsed_minutes)`` when all non-dialogue state inputs are unchanged."""
        row = self.runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?",
                                    (self._idle_fingerprint_key(context),))
        if row is None:
            return None
        try:
            saved = json.loads(row["value"])
            settled_at = datetime.fromisoformat(saved["settled_at"])
        except (TypeError, ValueError, KeyError):
            return None
        if settled_at.tzinfo is None and now.tzinfo is not None:
            settled_at = settled_at.replace(tzinfo=now.tzinfo)
        elapsed_minutes = (now - settled_at).total_seconds() / 60.0
        if elapsed_minutes < 0 or elapsed_minutes >= IDLE_REFRESH_MAX_MINUTES:
            return None
        if record is None:
            record = self.service.records.get(context, "current")
        if record is None or record.get("revision") != saved.get("revision"):
            return None
        for condition in record.get("values", {}).get("conditions", ()):
            expires = condition.get("expires_at") if isinstance(condition, dict) else None
            if not isinstance(expires, str) or not expires:
                continue
            try:
                expires_at = datetime.fromisoformat(expires)
            except ValueError:
                return None
            if expires_at.tzinfo is None and now.tzinfo is not None:
                expires_at = expires_at.replace(tzinfo=now.tzinfo)
            if expires_at <= now:
                return None
        cal_for_check = self._calendar(context, now, start=settled_at)
        if _calendar_transition_crossed(cal_for_check, since=settled_at, now=now):
            return None
        current_fp = self._idle_fingerprint(
            context, settings, token, now,
            calendar=calendar if calendar is not None else cal_for_check,
            activities=activities,
            sleep_execution=sleep_execution,
            cycle_timeline=cycle_timeline,
            growth_refs=growth_refs,
        )
        if current_fp != saved.get("fingerprint"):
            return None
        return record, elapsed_minutes

    def _event_is_trivial_phatic(self, candidate, event):
        try:
            source = self.app.messages._read_source(event.source, candidate, event.capability, self.tasks.now())
        except TaskError:
            return False
        return is_trivial_phatic_dialogue(source.payload)

    def _idle_skip_reason(self, context, settings, token, now):
        """Return ``idle_no_change`` when no dialogue, schedule, condition or body signal moved."""
        if self._read_dialogue_stale(context) is not None:
            return None
        unchanged = self._non_dialogue_environment_unchanged(context, settings, token, now)
        if unchanged is None:
            return None
        record, elapsed_minutes = unchanged
        owner = role_owner(context)
        candidates = [context]
        for binding in tuple(self.bindings.values()):
            candidate = binding[0]
            if candidate.key != context.key and role_owner(candidate) == owner and self._can_anchor_schedule(candidate):
                candidates.append(candidate)
        since = record.get("updated_at")
        for candidate in candidates:
            cursor_row = self.runtime.read_one(
                "SELECT value FROM runtime_metadata WHERE key = ?",
                (maintenance_context.cursor_key(candidate),),
            )
            cursor_through = ""
            if cursor_row is not None:
                try:
                    cursor_through = str(json.loads(cursor_row["value"]).get("through") or "")
                except (TypeError, ValueError):
                    cursor_through = ""
            event_since = max(str(since or ""), cursor_through) or None
            for event in self._events(candidate, since=event_since):
                if not self._event_is_trivial_phatic(candidate, event):
                    return None
            start = maintenance_context.dialogue_start(
                self, candidate, now,
                lookback_days=settings.get("maintenance_dialogue_lookback_days"),
            )
            recent = maintenance_context.recent_dialogue(
                self, candidate, now, start=start, end=stamp(now),
                limit=settings.get("maintenance_dialogue_limit", maintenance_context.DEFAULT_DIALOGUE_LIMIT),
                max_chars=settings.get("maintenance_dialogue_max_chars", maintenance_context.DEFAULT_DIALOGUE_MAX_CHARS),
            )
            if any(not is_trivial_phatic_dialogue(item.get("text", "")) for item in recent):
                return None
        logger.info(
            "[CompanionV2] 状态维护空闲跳过 schedule=%s reason=idle_no_change elapsed_min=%.1f revision=%s",
            role_schedule_key(context)[:12], elapsed_minutes, record.get("revision"),
        )
        return "idle_no_change"

    def _gate_dialogue_slice(self, job):
        items = [
            {
                "speaker": str(item.get("speaker") or "user"),
                "at": str(item.get("at") or ""),
                "text": str(item.get("text") or ""),
            }
            for item in (job.get("recent_dialogue") or ())
            if isinstance(item, dict) and str(item.get("text") or "").strip()
        ]
        for material in job.get("materials") or ():
            if material.purpose == "reported_conversation" and str(material.payload or "").strip():
                items.append({
                    "speaker": "user",
                    "at": "",
                    "text": str(material.payload),
                })
        return tuple(items)

    async def _maybe_skip_by_background_gate(self, context, job, request_id):
        """Run Tier 1 + optional Tier 2 semantic pre-gate before heavy `role.state.maintain`."""
        if job.get("intervention") or job.get("combined_calendar_job") is not None:
            return None
        if job.get("revision", 0) <= 0:
            return None
        dialogue_stale = job.get("dialogue_stale")
        if isinstance(dialogue_stale, dict) and (dialogue_stale.get("transition") or dialogue_stale.get("forced")):
            return None
        dialogue_slice = self._gate_dialogue_slice(job)
        if not dialogue_slice:
            return None
        unchanged = self._non_dialogue_environment_unchanged(
            context,
            job["settings"],
            job["token"],
            job["at"],
            record=job["record"],
            calendar=job["calendar"],
            activities=job["activities"],
            sleep_execution=job["sleep_execution"],
            cycle_timeline=job["cycle_timeline"],
            growth_refs=job["growth_refs"],
        )
        if unchanged is None:
            return None
        decision = await evaluate_state_maintenance_gate(
            app=self.app,
            gateway=self.gateway,
            context=context,
            engine=job["settings"].get("background_gate_engine"),
            task_kind=KIND,
            request_id=request_id,
            at=job["at"],
            dialogue_slice=dialogue_slice,
            previous=job["previous"],
            state_delta=dialogue_stale.get("state_delta") if isinstance(dialogue_stale, dict) else None,
        )
        if decision.should_run:
            return None
        maintenance_context.settle_dialogue(self, context, job["at"])
        with self.runtime.transaction() as connection:
            self._clear_dialogue_stale(connection, context, through=job["at"])
        logger.info(
            "[CompanionV2] 后台状态预筛跳过模型调用 schedule=%s engine=%s tier=%s reason=%s dialogue_items=%d",
            role_schedule_key(context)[:12], decision.engine, decision.tier, decision.reason, len(dialogue_slice),
        )
        return {
            "state": "skipped",
            "reason": decision.reason,
            "engine": decision.engine,
            "gate_tier": decision.tier,
            "checked_at": stamp(job["at"]),
        }

    def prepare(self, context, instruction, request_id, *, intervention=False, expected_input_epoch=None,
                combined_calendar_job=None):
        self.app.require_running()
        if intervention:
            self._check_intervention(context, self.tasks.now())
            current_epoch = self._input_epochs.get(context.key, 0)
            if expected_input_epoch is not None and current_epoch != expected_input_epoch:
                raise TaskError("state_inputs_changed", "new conversation input superseded this intervention")
        self.service.access.check(context, KIND)
        settings, token = self.service.settings(context)
        if not settings["enabled"]:
            raise TaskError("role_state_disabled", "maintenance is disabled")
        now = self.tasks.now()
        review = self.review_status(context)
        record = self.service.records.get(context, "current")
        self.service.access.check(context, "role.state.read")
        try:
            previous = self.service.read(context)
        except TaskError:
            previous = {"state": "unavailable", "revision": record["revision"] if record else 0}
        events = self._events(context, since=previous.get("updated_at"))
        input_fingerprint = digest([(event.scoped_key, encode(event.source)) for event in events])
        materials, sources = self._inputs(context, events)
        dialogue_start = maintenance_context.dialogue_start(
            self, context, now,
            lookback_days=settings.get("maintenance_dialogue_lookback_days"),
        )
        recent_dialogue = (() if intervention else maintenance_context.recent_dialogue(
            self, context, now, start=dialogue_start, end=stamp(now),
            limit=settings.get("maintenance_dialogue_limit", maintenance_context.DEFAULT_DIALOGUE_LIMIT),
            max_chars=settings.get("maintenance_dialogue_max_chars", maintenance_context.DEFAULT_DIALOGUE_MAX_CHARS),
        ))
        dialogue_source_refs = maintenance_context.dialogue_sources(self, recent_dialogue)
        sources = tuple(dict.fromkeys((*sources, *dialogue_source_refs)))
        intervention_dialogue = (self._intervention_dialogue(context, now) if intervention else ())
        intervention_source_refs = (
            maintenance_context.dialogue_sources(self, intervention_dialogue)
            if intervention_dialogue else ()
        )
        intervention_dialogue_fingerprint = digest([
            (item["observation_id"], item["content_hash"], item["speaker"])
            for item in intervention_dialogue
        ]) if intervention_dialogue else None
        mood_round = self._mood(context, events, settings, record, now)
        covered_dialogue_ids = frozenset(
            source.source_id for source in (*dialogue_source_refs, *intervention_source_refs)
        )
        materials = _dedupe_materials(
            materials + mood_round["materials"],
            covered_source_ids=covered_dialogue_ids,
        )
        # Skills steer which activities the role picks, so the confirmed records ride
        # along with the material the round is authored from.
        skill_materials, growth_refs, skills_partial = self._skills(context, now)
        materials = materials + skill_materials
        calendar, activities = self._calendar(context, now), self.service.activity_context(context)
        dependencies = list(record["sources"]) if record and previous["state"] != "unavailable" and self.service.evidence.visible(context, record["sources"]) else []
        cycle_timeline, cycle_sources = self.service.cycles.preview(context, settings, now)
        dependencies.extend(json.loads(encode(cycle_sources)))
        for item in calendar.get("items", []) + activities["items"]:
            dependencies.extend(item.get("sources", []))
        sources = tuple(dict.fromkeys((*sources, *(as_source_ref(s) for s in mood_round["sources"]),
                                       *(as_source_ref(s) for s in dependencies))))
        self.service.evidence.validate(context, sources)
        sleep_cfg = self.service.body_clock.sleep_settings(context)
        sleep_enabled = True if sleep_cfg is None else bool(sleep_cfg.get("sleep_enabled", False))
        active_life_lease = read_active_life_lease(self.runtime, context, now=now)
        return {"context": context, "instruction": instruction, "request_id": request_id, "at": now,
            "revision": record["revision"] if record else 0, "record_hash": digest(record), "record": record,
            "previous": previous,
            "review_appointment": review,
            "settings": settings, "token": token, "sources": sources, "materials": materials,
            "calendar": calendar, "activities": activities, "cycle_timeline": cycle_timeline,
            "today": self._today(settings, now, context),
            "mood_round": mood_round,
            "sleep_execution": self.service.body_clock.read(context, now=now, sleep_enabled=sleep_enabled),
            "sleep_profile": self.service.body_clock.profile(context, now=now, sleep_enabled=sleep_enabled),
            "sleep_schedule": sleep_schedule_summary(sleep_cfg),
            "simulation_history": maintenance_context.simulation_history(self.service, context, now),
            "recent_dialogue": recent_dialogue, "dialogue_start": dialogue_start,
            "dialogue_stale": None if intervention else self._read_dialogue_stale(context),
            "active_life_lease": active_life_lease,
            "growth_refs": growth_refs, "skills_partial": skills_partial,
            "intervention": bool(intervention),
            "intervention_dialogue": intervention_dialogue,
            "intervention_dialogue_fingerprint": intervention_dialogue_fingerprint,
            "input_epoch": (expected_input_epoch if expected_input_epoch is not None
                            else self._input_epochs.get(context.key, 0)),
            "input_fingerprint": input_fingerprint,
            "reset_boundary": reset_boundary(self.runtime, context.scope),
            **({"combined_calendar_job": combined_calendar_job} if combined_calendar_job is not None else {})}

    @outcome
    def validate(self, spec, at):
        self.app.require_running()
        job = self.pending.get(spec.task_id)
        if job is None or job["context"] != spec.context or digest(job) != spec.request_ref:
            raise TaskError("state_job_unavailable", "original maintenance input is unavailable")
        self.service.access.check(spec.context, KIND, at=at)
        settings, token = self.service.settings(spec.context)
        if not settings["enabled"] or token != job["token"]:
            raise TaskError("state_settings_changed", "state configuration changed")
        self.service.evidence.validate(spec.context, job["sources"], at=at)
        binding = self.bindings.get(spec.context.key)
        if binding is None or binding[1] != job["instruction"]:
            raise TaskError("state_binding_changed", "original persona is no longer bound")
        if job.get("intervention"):
            self._check_intervention(spec.context, at)
        if job.get("combined_calendar_job") is not None:
            from companion_v2.role_work.combined_intervention import validate_combined_calendar_job
            validate_combined_calendar_job(self.app, job["combined_calendar_job"], at,
                                           committed=spec.task_id in self.committed)
        if spec.task_id not in self.committed:
            if reset_boundary(self.runtime, spec.context.scope) != job.get("reset_boundary"):
                raise TaskError("state_inputs_changed", "conversation reset superseded this state round")
            non_intervention_dispatched = (
                not job.get("intervention") and spec.task_id in self._dispatched
            )
            events = self._events(spec.context, since=job["previous"].get("updated_at"))
            fingerprint = digest([(event.scoped_key, encode(event.source)) for event in events])
            if fingerprint != job["input_fingerprint"]:
                if non_intervention_dispatched:
                    # Do not cancel an already-paid non-intervention HTTP call on benign new chat;
                    # let it settle up to job["at"] and schedule a trailing quiet-window refresh.
                    self._trailing_refresh_dirty[role_schedule_key(spec.context)] = at
                else:
                    raise TaskError("state_inputs_changed", "new conversation input superseded this state round")
            if (job.get("intervention")
                    and self._input_epochs.get(spec.context.key, 0) != job["input_epoch"]):
                raise TaskError("state_inputs_changed", "new conversation input superseded this intervention")
            if not job.get("intervention"):
                job_settings = job.get("settings") or settings
                current_dialogue = maintenance_context.recent_dialogue(
                    self, spec.context, at,
                    start=job["dialogue_start"], end=stamp(job["at"]),
                    limit=job_settings.get("maintenance_dialogue_limit", maintenance_context.DEFAULT_DIALOGUE_LIMIT),
                    max_chars=job_settings.get("maintenance_dialogue_max_chars", maintenance_context.DEFAULT_DIALOGUE_MAX_CHARS),
                )
                if maintenance_context.fingerprint(current_dialogue) != maintenance_context.fingerprint(job["recent_dialogue"]):
                    raise TaskError("state_inputs_changed", "the maintenance dialogue changed")
            if job.get("intervention"):
                dialogue = self._intervention_dialogue(spec.context, at)
                fingerprint = digest([
                    (item["observation_id"], item["content_hash"], item["speaker"])
                    for item in dialogue
                ]) if dialogue else None
                if fingerprint != job.get("intervention_dialogue_fingerprint"):
                    raise TaskError("state_inputs_changed", "the intervention dialogue changed")
            record = self.service.records.get(spec.context, "current")
            if (record["revision"] if record else 0) != job["revision"] or digest(record) != job["record_hash"]:
                raise TaskError("state_changed", "state changed during maintenance")
            if self._calendar(spec.context, job["at"]) != job["calendar"] or self.service.activity_context(spec.context) != job["activities"]:
                raise TaskError("state_material_changed", "calendar or actual activity changed during maintenance")
            if self.service.body_clock.read(spec.context, now=job["at"]) != job["sleep_execution"]:
                raise TaskError("state_material_changed", "physical sleep changed in another window")
            if self._skills_changed(job, spec.context, at):
                raise TaskError("state_material_changed", "the role's skills changed during maintenance")
        return True

    async def run(self, context, instruction, request_id, *, intervention=False, expected_input_epoch=None,
                  combined_calendar_job=None, review_revision=None):
        key = "state-task-" + digest([context.key, request_id])
        if self.closed:
            raise TaskError("state_closed", "maintenance is closed")
        if intervention:
            self._check_intervention(context, self.tasks.now())
            if (expected_input_epoch is not None
                    and self._input_epochs.get(context.key, 0) != expected_input_epoch):
                raise TaskError("state_inputs_changed", "new conversation input superseded this intervention")
        if self.runtime.read_one("SELECT 1 FROM execution_tasks WHERE task_id = ?", (key,)):
            return {"task_id": key, "state": require(self.tasks.read(context, key)).state, "replayed": True}
        binding = self.bindings.get(context.key)
        if binding is None or binding[1] != instruction:
            raise TaskError("state_not_bound", "bind the current host persona before maintenance")
        deferred = self.gateway.ledger.background_deferral(context, KIND, at=self.tasks.now())
        if deferred:
            return deferred
        if binding[2] is not None:
            await binding[2](context.scope, context.role_binding, instruction)
        if review_revision is not None:
            now = self.tasks.now()
            review = self.review_status(context)
            if review["revision"] != review_revision or not review_appointment.is_due(review, now):
                return {"state": "skipped", "reason": "state_review_changed"}
            if self.foreground_busy(context) or self._sleep_wake_at(context, now) is not None:
                return {"state": "deferred", "retry_at": review["retry_at"]}
        job = self.prepare(context, instruction, request_id, intervention=intervention,
                           expected_input_epoch=expected_input_epoch,
                           combined_calendar_job=combined_calendar_job)
        if review_revision is not None and job["review_appointment"]["revision"] != review_revision:
            return {"state": "skipped", "reason": "state_review_changed"}
        gated = await self._maybe_skip_by_background_gate(context, job, request_id)
        if gated is not None:
            return gated
        self.pending[key] = job
        try:
            require(self.tasks.submit(TaskSpec(key, context, KIND, digest(job), request_id,
                job["at"], job["at"] + timedelta(seconds=STATE_BUDGET_SECONDS))))
            result = require(await self.runner.run(context, key))
            task = require(self.tasks.read(context, key))
            response = {"task_id": key, "state": task.state, "reason": task.reason}
            if result.retry_at is not None:
                response.update(state="deferred", retry_at=stamp(result.retry_at))
            if result.failure_code:
                response["code"] = result.failure_code
                summary = read_task_failure_summary(self.runtime, key)
                if result.failure_code == "model_usage_unknown" and summary.get("code"):
                    response["code"] = summary["code"]
                for field in ("http_status", "provider", "fallback_attempted"):
                    if field in summary:
                        response[field] = summary[field]
            return response
        finally:
            self.pending.pop(key, None)
            self._dispatched.discard(key)
            self.committed.discard(key)

    _STATUS_LEVEL_ALIASES = {
        "health_level": {
            "well": "well", "good": "well", "normal": "well", "fine": "well", "healthy": "well", "ok": "well",
            "良好": "well", "正常": "well", "健康": "well",
            "recovering": "recovering", "improving": "recovering", "恢复中": "recovering", "好转中": "recovering",
            "strained": "strained", "unwell": "strained", "mild": "strained", "bad": "strained",
            "sick": "strained", "discomfort": "strained", "不适": "strained",
        },
        "hunger_level": {
            "sated": "sated", "not_hungry": "sated", "normal": "sated", "ok": "sated", "不饿": "sated", "适中": "sated",
            "hungry": "hungry", "starving": "hungry", "mild_hunger": "hungry", "饿了": "hungry", "饥饿": "hungry",
            "full": "full", "overfull": "full", "stuffed": "full", "偏饱": "full", "吃撑": "full",
        },
        "sleep_level": {
            "awake": "awake", "alert": "awake", "clear": "awake", "清醒": "awake",
            "sleepy": "sleepy", "drowsy": "sleepy", "tired": "sleepy", "困倦": "sleepy", "犯困": "sleepy",
            "restless": "restless", "insomnia": "restless", "poor": "restless", "睡不好": "restless", "失眠": "restless",
            "rest": "rest", "resting": "rest", "sleeping": "rest", "休息": "rest", "休息感受": "rest",
        },
        "busy_level": {
            "free": "free", "idle": "free", "relaxed": "free", "not_busy": "free", "空闲": "free", "不忙": "free",
            "busy": "busy", "occupied": "busy", "focused": "busy", "忙碌": "busy", "忙": "busy",
        },
    }

    @classmethod
    def _sanitize_status_levels(cls, data):
        """Normalize optional LLM status levels and drop malformed ones without failing the round."""
        if type(data) is not dict:
            return
        for level_key, aliases in cls._STATUS_LEVEL_ALIASES.items():
            if level_key not in data:
                continue
            raw_level = data.get(level_key)
            if raw_level is None:
                data.pop(level_key, None)
                continue
            if type(raw_level) is str:
                normalized = aliases.get(raw_level.strip().lower())
                if normalized is not None:
                    data[level_key] = normalized
                    continue
            data.pop(level_key, None)
        sanitize_location_enums(data)

    def _retain_previous_mood(self, job, data):
        """Isolate a malformed mood field so it cannot discard the rest of a valid round."""
        if not job["settings"]["mood_enabled"] or type(data) is not dict or "mood" not in data:
            return None
        record = job["record"]
        previous_value = record["values"]["mood"] if record else None
        previous = mood.previous_axes(previous_value, record.get("mood_dynamics") if record else None)
        try:
            mood.validate_update(previous, data["mood"], at=job["at"],
                half_life_minutes=job["settings"]["mood_decay_half_life_minutes"],
                max_delta=job["settings"]["mood_update_max_delta"])
        except TaskError as error:
            if error.code != "role_mood_contract":
                raise
            try:
                data["mood"] = mood.validate(previous_value)
            except TaskError:
                data["mood"] = None
            return error
        return None

    _STATE_OUTPUT_SCHEMA_HINT = {
        "type": "object",
        "required": [
            "energy", "hunger", "health", "sleep", "busy",
            "mood", "location", "cycle", "presence", "conditions",
        ],
        "properties": {
            "energy": {"type": ["integer", "null"], "minimum": 0, "maximum": 100},
            "hunger": {"type": ["string", "null"]},
            "health": {"type": ["string", "null"]},
            "sleep": {"type": ["string", "null"]},
            "busy": {"type": ["string", "null"]},
            "location": {"type": ["string", "null"]},
            "presence": {"type": ["string", "null"]},
            "online_mode": {"type": ["string", "null"]},
            "conditions": {"type": "array"},
            "review_after_minutes": {"type": ["integer", "null"]},
        },
    }

    @classmethod
    def parse_state_output(cls, raw_text: str) -> dict:
        """Decode role-state model output with strict JSON first, falling back to SAP repair."""
        if not isinstance(raw_text, str) or not raw_text.strip():
            raise ValueError("role state output is empty")
        try:
            direct = json.loads(raw_text)
        except (TypeError, ValueError):
            direct = None
        if type(direct) is dict:
            return direct
        sap = parse_json_dict_tolerant(
            raw_text,
            schema_hint=cls._STATE_OUTPUT_SCHEMA_HINT,
            allow_truncation_repair=True,
            reject_duplicate_keys=False,
            reject_nonfinite=True,
        )
        if sap.ok and type(sap.value) is dict:
            return sap.value
        raise ValueError(sap.error or "role state output is not a JSON object")

    async def generate(self, run):
        job = self.pending[run.task.task_id]
        context = job["context"]
        mood_round = job["mood_round"]
        sleep_execution = job["sleep_execution"]
        if (isinstance(sleep_execution, dict)
                and sleep_execution.get("state") not in ("sleeping", "interrupted")
                and sleep_execution.get("has_sleep_history") is False):
            sleep_execution = None
        previous = job["previous"]
        previous_cycle = previous.get("cycle_timeline")
        if isinstance(previous_cycle, dict):
            previous = {**previous, "cycle_timeline": {
                key: value for key, value in previous_cycle.items() if key != "phase_expression"}}
        combined_cal = job.get("combined_calendar_job")
        combined_extra_materials = ()
        combined_extra_instruction = ""
        if combined_cal is not None:
            from companion_v2.role_work.combined_intervention import (
                COMBINED_INTERVENTION_INSTRUCTION,
                apply_combined_calendar_changes,
                combined_calendar_material,
                parse_combined_intervention_output,
                record_combined_calendar_result,
            )
            combined_extra_materials = (combined_calendar_material(combined_cal),)
            combined_extra_instruction = COMBINED_INTERVENTION_INSTRUCTION
        overrides = self.system_prompts.overrides(context)
        cycle_phase_hint, cycle_unknown_phase = _cycle_round_context(
            job["cycle_timeline"], enabled=job["settings"]["cycle_enabled"],
            default_guidance="state_cycle" not in overrides,
        )
        basis_document = {
            "at": job["at"], "today": job.get("today"),
            "review_due_at": job["review_appointment"]["due_at"],
            "review_due": review_appointment.is_due(job["review_appointment"], job["at"]),
            "previous_simulation": previous, "settings": _maintenance_settings(job["settings"]),
            "cycle_timeline": job["cycle_timeline"], "calendar_plans": job["calendar"],
            "now_schedule": _schedule_at(job["calendar"], job["at"], job["settings"].get("planning_timezone")),
            "mood_settlement": {
                "axes_initialized": bool(mood_round["axes"]),
                "gate": mood_round["gate"],
                "numbers_may_move": mood_round["gate"] == "open",
                "reference": mood_round["reference"],
                "allowed": mood_round["allowed"],
                "baseline": mood_round["baseline"],
                "interest_level": mood_round["interest"],
                "half_life_minutes": job["settings"]["mood_decay_half_life_minutes"],
                "neutral_band": job["settings"]["mood_neutral_band"],
                "cross_window": job["settings"]["mood_cross_window"],
                "messages_since_last_round": mood_round["messages"],
                "message_characters": mood_round["characters"],
            },
            "skills_context": {
                "available": bool(job["growth_refs"]),
                "partial": bool(job["skills_partial"]),
            },
            "actual_activity_records": job["activities"], "sleep_execution": sleep_execution,
            "sleep_profile": job["sleep_profile"], "sleep_schedule": job.get("sleep_schedule"),
            "simulation_history": job["simulation_history"],
            "recent_dialogue": job["recent_dialogue"],
            **({"active_life_lease": job["active_life_lease"]} if job.get("active_life_lease") else {}),
            **({"dialogue_refresh_reason": "stale_by_dialogue"} if job.get("dialogue_stale") else {}),
            **({"dialogue_state_delta": job["dialogue_stale"]["state_delta"]}
               if isinstance(job.get("dialogue_stale"), dict) and job["dialogue_stale"].get("state_delta") else {}),
        }
        if job["settings"]["cycle_enabled"]:
            basis_document["cycle_phase_hint"] = cycle_phase_hint
            basis_document["cycle_unknown_phase"] = cycle_unknown_phase
        # Emit intervention_dialogue once (as its dedicated conversation material) instead of
        # duplicating the entire array inside maintenance_basis.
        materials = (PromptMaterial("role.state", "maintenance_basis", encode(basis_document)),) + (
            (PromptMaterial("conversation.native", "intervention_dialogue",
                encode({"conversation": job["intervention_dialogue"],
                        "basis": "validated_private_native_dialogue",
                        "assistant_reply_returned": any(
                            item["speaker"] == "assistant" for item in job["intervention_dialogue"])})),)
            if job.get("intervention") and job.get("intervention_dialogue") else ()) + combined_extra_materials + job["materials"]
        static_instruction = (
            "\n".join(filter(None, (
                overrides.get("state_maintenance", STATE_MAINTENANCE_GUIDANCE).strip(),
                STATE_EVIDENCE,
                STATE_MAINTENANCE_FORMAT,
                _static_cycle_instruction(enabled=job["settings"]["cycle_enabled"],
                                          guidance=overrides.get("state_cycle")),
            )))
            + _expression_preferences(job["settings"], overrides.get("state_expression", STATE_EXPRESSION_GUIDANCE))
            + _feature_instruction(job["settings"])
            + _static_mood_instruction(enabled=job["settings"]["mood_enabled"],
                                       guidance=overrides.get("state_mood", STATE_MOOD_GUIDANCE))
            + _static_skills_instruction()
            + combined_extra_instruction
        )
        pending_post_wake = self._pending_post_wake_effect(context, job["at"])
        round_guidance = _round_user_instruction(job, mood_round, post_wake_effect=pending_post_wake)
        stable_role_instruction, role_expression_suffix = split_background_role_instruction(job["instruction"])
        full_user_instruction = "\n".join(filter(None, (
            role_expression_suffix,
            static_instruction,
            round_guidance,
        )))
        request = PromptRequest(BackgroundPromptTrigger(job["request_id"], context.actor.principal, context.scope, job["at"]),
            stable_role_instruction, SealedForegroundContext(materials, (), ()),
            BACKGROUND_ROLE_WORK_SYSTEM_INSTRUCTION,
            context.role_binding, output_format="role_state", response_format="json_object",
            user_instruction=full_user_instruction,
            role_guard_instruction=job["instruction"])
        logger.debug("[CompanionV2][开发者追踪] 状态维护提示词 task=%s instruction=%r role_instruction=%r materials=%r",
                     run.task.task_id, request.instruction, request.role_instruction,
                     tuple(material.payload for material in request.context.materials))
        self._dispatched.add(run.task.task_id)
        calendar_items, calendar_rejected = (), ()
        mood_error = None
        if combined_cal is not None:
            result = await self.gateway.generate(run, request)
            logger.debug("[CompanionV2][开发者追踪] 状态维护模型正文 task=%s body=%r",
                         run.task.task_id, result.draft.text if result.draft is not None else None)
            try:
                if result.draft is None:
                    raise TaskError("combined_intervention_output_invalid",
                                    "combined intervention needs a complete response")
                data, calendar_items, calendar_rejected = parse_combined_intervention_output(
                    result.draft.text, calendar_job=combined_cal)
                after_minutes = review_appointment.minutes(data.pop("review_after_minutes", None)) if isinstance(data, dict) else None
                logger.debug("[CompanionV2][开发者追踪] 状态维护正文解析 task=%s data=%r",
                             run.task.task_id, data)
            except BaseException as error:
                if isinstance(error, TaskError) and error.code == "role_mood_contract":
                    logger.warning("[CompanionV2] 状态维护情绪字段校验失败 task=%s detail=%s",
                                   run.task.task_id, str(error))
                logger.debug("[CompanionV2][开发者追踪] 状态维护处理失败 task=%s error_type=%s",
                             run.task.task_id, type(error).__name__, exc_info=True)
                if run.task.task_id not in self.committed:
                    self.gateway.ledger.discard(result.call_id)
                raise
        else:
            from .service import validate_state

            def _validate_state_attempt(attempt_completion):
                logger.debug("[CompanionV2][开发者追踪] 状态维护模型正文 task=%s body=%r",
                             run.task.task_id,
                             attempt_completion.draft.text if attempt_completion.draft is not None else None)
                if attempt_completion.draft is None:
                    err = ValueError("role state output draft is empty")
                    raise BackgroundValidationError(err, "empty model draft", parsed_json=False)
                try:
                    raw_data = self.parse_state_output(attempt_completion.draft.text)
                except (TypeError, ValueError) as error:
                    raise BackgroundValidationError(error, str(error), parsed_json=False) from error
                candidate = dict(raw_data)
                try:
                    attempt_after = review_appointment.minutes(candidate.pop("review_after_minutes", None))
                except (TypeError, ValueError, TaskError) as error:
                    raise BackgroundValidationError(error, str(error), parsed_json=True) from error
                self._sanitize_status_levels(candidate)
                attempt_mood_error = self._retain_previous_mood(job, candidate)
                try:
                    validate_state(candidate, job["at"])
                except (TaskError, ValueError) as error:
                    details = [str(error)]
                    schema_errors = validate_against_schema_hint(candidate, self._STATE_OUTPUT_SCHEMA_HINT)
                    if schema_errors:
                        details.extend(schema_errors[:3])
                    raise BackgroundValidationError(error, "; ".join(details), parsed_json=True) from error
                return candidate, attempt_after, attempt_mood_error

            def _before_state_retry():
                run.validate()
                if self.foreground_busy(context):
                    raise TaskDeferred(
                        "state_foreground_active",
                        "defer state changes while an original reply is using them",
                        retry_at=self.tasks.now() + timedelta(seconds=FOREGROUND_DEFER_RETRY_SECONDS),
                    )

            result, (data, after_minutes, mood_error) = await self.gateway.generate_with_validation_retry(
                run,
                request,
                _validate_state_attempt,
                max_validation_retries=MAX_BACKGROUND_VALIDATION_RETRIES,
                before_retry=_before_state_retry,
            )
            logger.debug("[CompanionV2][开发者追踪] 状态维护正文解析 task=%s data=%r",
                         run.task.task_id, data)
        deferred_stashed = False
        try:
            with self.runtime.transaction() as connection:
                run.validate()
                if combined_cal is not None:
                    self._sanitize_status_levels(data)
                    mood_error = self._retain_previous_mood(job, data)
                if self.foreground_busy(context):
                    deferred_retry_at = self.tasks.now() + timedelta(seconds=FOREGROUND_DEFER_RETRY_SECONDS)
                    self._stash_deferred_commit(
                        context=context,
                        job=job,
                        data=data,
                        after_minutes=after_minutes,
                        mood_error=mood_error,
                        pending_post_wake=pending_post_wake,
                        task_id=run.task.task_id,
                        call_id=result.call_id,
                        combined_cal=combined_cal,
                        calendar_items=calendar_items,
                        calendar_rejected=calendar_rejected,
                        created_at=self.tasks.now(),
                    )
                    deferred_stashed = True
                    raise TaskDeferred(
                        "state_foreground_active",
                        "defer state commit while an original reply is using them",
                        retry_at=deferred_retry_at,
                    )
                run.begin_effect()
                receipt, _committed_revision = self._apply_state_write_in_txn(
                    connection,
                    context=context,
                    job=job,
                    data=data,
                    after_minutes=after_minutes,
                    mood_error=mood_error,
                    pending_post_wake=pending_post_wake,
                    task_id=run.task.task_id,
                    combined_cal=combined_cal,
                    calendar_items=calendar_items,
                )
                self.committed.add(run.task.task_id)
                run.record_operation(receipt["operation_id"])
            if combined_cal is not None:
                record_combined_calendar_result(
                    self.app, context, task_id=run.task.task_id,
                    saved=len(calendar_items), rejected=calendar_rejected)
            if mood_error is not None:
                logger.warning("[CompanionV2] 状态维护心情字段未通过校验，已沿用上一有效心情并保存其余状态 "
                               "task=%s detail=%s", run.task.task_id, str(mood_error))
            if not job.get("intervention"):
                dirty_at = self._trailing_refresh_dirty.pop(role_schedule_key(context), None)
                if dirty_at is not None and dirty_at > job["at"]:
                    self._schedule_trailing_refresh(context, dirty_at)
            self._record_chat_dream_fragment(job, data)
            return TaskResult("succeeded", effect="committed", result_ref=digest(receipt),
                receipt_ref=receipt["operation_id"], operation_id=receipt["operation_id"])
        except BaseException as error:
            if isinstance(error, TaskError) and error.code == "role_mood_contract":
                logger.warning("[CompanionV2] 状态维护情绪字段校验失败 task=%s detail=%s",
                               run.task.task_id, str(error))
            logger.debug("[CompanionV2][开发者追踪] 状态维护处理失败 task=%s error_type=%s",
                         run.task.task_id, type(error).__name__, exc_info=True)
            if run.task.task_id not in self.committed and not deferred_stashed:
                self.gateway.ledger.discard(result.call_id)
            raise

    def _apply_state_write_in_txn(
        self,
        connection,
        *,
        context,
        job,
        data,
        after_minutes,
        mood_error,
        pending_post_wake,
        task_id,
        combined_cal=None,
        calendar_items=(),
    ):
        mood_round = job["mood_round"]
        if pending_post_wake is not None:
            data = self._apply_post_wake_energy_in_txn(
                connection, context, data, pending_post_wake, at=job["at"],
            )
        receipt = self.service.write(
            context,
            data=data,
            expected_revision=job["revision"],
            operation_key=task_id,
            sources=job["sources"],
            projected_inputs=True,
            mood_interest=(
                mood_round["interest"]
                if mood_round["gate"] == "open" and mood_error is None
                else None
            ),
            preserve_mood_dynamics=mood_error is not None,
        )
        if not job.get("intervention"):
            maintenance_context.settle_dialogue(self, context, job["at"])
        idle_fp = self._idle_fingerprint(
            context,
            job["settings"],
            job["token"],
            job["at"],
            calendar=job["calendar"],
            activities=job["activities"],
            sleep_execution=job["sleep_execution"],
            cycle_timeline=job["cycle_timeline"],
            growth_refs=job["growth_refs"],
            active_life_lease=job.get("active_life_lease"),
        )
        committed_revision = receipt.get("revision") if isinstance(receipt, dict) else None
        if type(committed_revision) is not int:
            committed_revision = job["revision"] + 1
        self._save_idle_fingerprint(
            connection,
            context,
            revision=committed_revision,
            settled_at=job["at"],
            fingerprint=idle_fp,
        )
        self._clear_dialogue_stale(connection, context, through=job["at"])
        review = job["review_appointment"]
        review_appointment.settle(
            self.runtime,
            connection,
            role_schedule_key(context),
            review,
            after_minutes=after_minutes,
            due=review_appointment.is_due(review, job["at"]),
            at=self.tasks.now(),
        )
        if combined_cal is not None:
            from companion_v2.role_work.combined_intervention import apply_combined_calendar_changes
            apply_combined_calendar_changes(
                self.app, context, combined_cal, calendar_items, task_id=task_id
            )
        return receipt, committed_revision

    def _discard_deferred_call(self, draft):
        call_id = draft.get("call_id") if isinstance(draft, dict) else None
        if not call_id:
            return
        try:
            self.gateway.ledger.discard(call_id)
        except Exception:
            pass

    def _stash_deferred_commit(
        self,
        *,
        context,
        job,
        data,
        after_minutes,
        mood_error,
        pending_post_wake,
        task_id,
        call_id,
        combined_cal,
        calendar_items,
        calendar_rejected,
        created_at,
    ):
        schedule_key = role_schedule_key(context)
        previous = self._deferred_commits.pop(schedule_key, None)
        if previous is not None:
            self._discard_deferred_call(previous)
        self._deferred_commits[schedule_key] = {
            "context": context,
            "job": job,
            "data": dict(data),
            "after_minutes": after_minutes,
            "mood_error": mood_error,
            "pending_post_wake": pending_post_wake,
            "task_id": task_id,
            "call_id": call_id,
            "combined_cal": combined_cal,
            "calendar_items": tuple(calendar_items),
            "calendar_rejected": tuple(calendar_rejected),
            "created_at": created_at,
        }
        logger.info(
            "[CompanionV2] 前台对话活跃，已暂存生成的新状态草稿等待无损延后落库 schedule=%s task=%s",
            schedule_key[:12],
            task_id,
        )

    def _commit_deferred_draft(self, schedule_key, draft, now):
        context = draft["context"]
        job = draft["job"]
        if (now - draft["created_at"]).total_seconds() > FOREGROUND_DEFER_MAX_AGE_SECONDS:
            self._deferred_commits.pop(schedule_key, None)
            self._discard_deferred_call(draft)
            logger.info("[CompanionV2] 延后状态草稿超过保留时效已释放 schedule=%s", schedule_key[:12])
            return False
        if self.foreground_busy(context):
            return False
        try:
            self.app.require_running()
            self.service.access.check(context, KIND, at=now)
            settings, token = self.service.settings(context)
            if not settings["enabled"] or token != job["token"]:
                raise TaskError("state_settings_changed", "state configuration changed")
            self.service.evidence.validate(context, job["sources"], at=now)
            binding = self.bindings.get(context.key)
            if binding is None or binding[1] != job["instruction"]:
                raise TaskError("state_binding_changed", "original persona is no longer bound")
            if reset_boundary(self.runtime, context.scope) != job.get("reset_boundary"):
                raise TaskError("state_inputs_changed", "conversation reset superseded deferred state")
            if job.get("intervention"):
                self._check_intervention(context, now)
                if self._input_epochs.get(context.key, 0) != job["input_epoch"]:
                    raise TaskError("state_inputs_changed", "new conversation input superseded deferred intervention")
            record = self.service.records.get(context, "current")
            if (record["revision"] if record else 0) != job["revision"] or digest(record) != job["record_hash"]:
                raise TaskError("state_changed", "state revision already advanced while commit was deferred")
            if (self._calendar(context, job["at"]) != job["calendar"]
                    or self.service.activity_context(context) != job["activities"]):
                raise TaskError("state_material_changed", "calendar or activity changed while commit was deferred")
            if self.service.body_clock.read(context, now=job["at"]) != job["sleep_execution"]:
                raise TaskError("state_material_changed", "physical sleep changed while commit was deferred")
            if self._skills_changed(job, context, now):
                raise TaskError("state_material_changed", "skills changed while commit was deferred")
            committed_result = None
            committed_revision = None
            with self.runtime.transaction() as connection:
                if self.foreground_busy(context):
                    return False
                receipt, committed_revision = self._apply_state_write_in_txn(
                    connection,
                    context=context,
                    job=job,
                    data=draft["data"],
                    after_minutes=draft["after_minutes"],
                    mood_error=draft["mood_error"],
                    pending_post_wake=draft["pending_post_wake"],
                    task_id=draft["task_id"],
                    combined_cal=draft["combined_cal"],
                    calendar_items=draft["calendar_items"],
                )
                committed_result = {
                    "state": "succeeded",
                    "effect": "deferred_commit",
                    "committed_at": stamp(now),
                    "operation_id": receipt["operation_id"],
                }
                sched_row = connection.execute(
                    "SELECT next_at, result_json FROM role_state_schedules WHERE context_key = ?",
                    (schedule_key,),
                ).fetchone()
                if sched_row is not None and not self._is_manual_queued(sched_row):
                    next_due = stamp(self._next_periodic_due(context, settings["maintenance_minutes"], now))
                    connection.execute(
                        """UPDATE role_state_schedules
                           SET result_json = ?,
                               next_at = CASE WHEN next_at < ? THEN ? ELSE next_at END
                           WHERE context_key = ?""",
                        (encode(committed_result), next_due, next_due, schedule_key),
                    )
            self._deferred_commits.pop(schedule_key, None)
            self.results[context.key] = committed_result
            if draft["combined_cal"] is not None:
                from companion_v2.role_work.combined_intervention import record_combined_calendar_result
                record_combined_calendar_result(
                    self.app,
                    context,
                    task_id=draft["task_id"],
                    saved=len(draft["calendar_items"]),
                    rejected=draft["calendar_rejected"],
                )
            if draft["mood_error"] is not None:
                logger.warning(
                    "[CompanionV2] 延后状态草稿心情字段未通过校验，已沿用上一有效心情并保存其余状态 task=%s detail=%s",
                    draft["task_id"],
                    str(draft["mood_error"]),
                )
            if not job.get("intervention"):
                dirty_at = self._trailing_refresh_dirty.pop(schedule_key, None)
                if dirty_at is not None and dirty_at > job["at"]:
                    self._schedule_trailing_refresh(context, dirty_at)
            self._record_chat_dream_fragment(job, draft["data"])
            logger.info(
                "[CompanionV2] 前台对话已结束，延后状态草稿已无损合并落库 schedule=%s revision=%s",
                schedule_key[:12],
                committed_revision,
            )
            return True
        except (sqlite3.OperationalError, StorageReaderBusyError):
            raise
        except TaskError as error:
            if is_supervisor_fencing_error(error):
                raise
            self._deferred_commits.pop(schedule_key, None)
            self._discard_deferred_call(draft)
            logger.info(
                "[CompanionV2] 延后状态草稿校验未通过已放弃 schedule=%s code=%s",
                schedule_key[:12],
                error.code,
            )
            return False
        except Exception as error:
            if is_supervisor_fencing_error(error):
                raise
            self._deferred_commits.pop(schedule_key, None)
            self._discard_deferred_call(draft)
            logger.warning(
                "[CompanionV2] 延后状态草稿落库异常已放弃 schedule=%s error_type=%s",
                schedule_key[:12],
                type(error).__name__,
                exc_info=True,
            )
            return False

    def flush_deferred_commits(self):
        """Commit any deferred state drafts whose foreground replies have finished."""
        if self.closed or not self._deferred_commits:
            return 0
        now = self.tasks.now()
        committed = 0
        for schedule_key, draft in tuple(self._deferred_commits.items()):
            if self._commit_deferred_draft(schedule_key, draft, now):
                committed += 1
        return committed

    def _pending_post_wake_effect(self, context, at):
        """Peek an unconsumed bounded post-wake dream energy shift for this role."""
        try:
            from companion_v2.role_work.life.dream_fragments import DreamFragmentPool, dream_owner_key

            return DreamFragmentPool(self.runtime).pending_post_wake_effect(
                dream_owner_key(context), at=at,
            )
        except (NameError, UnboundLocalError):
            raise
        except Exception:
            return None

    def _apply_post_wake_energy_in_txn(self, connection, context, data, pending_effect, *, at):
        """Atomically consume the post-wake dream energy delta once inside the state commit."""
        try:
            from companion_v2.role_work.life.dream_fragments import (
                DreamFragmentPool,
                apply_post_wake_energy_delta,
                dream_owner_key,
            )

            consumed = DreamFragmentPool(self.runtime).consume_post_wake_effect(
                dream_owner_key(context),
                at=at,
                computed_at=pending_effect.computed_at,
                connection=connection,
            )
            if consumed is None or not isinstance(data, dict):
                return data
            current_energy = data.get("energy")
            if type(current_energy) is int and not isinstance(current_energy, bool):
                return {**data, "energy": apply_post_wake_energy_delta(current_energy, consumed.energy_delta)}
        except (NameError, UnboundLocalError):
            raise
        except Exception:
            return data
        return data

    def _record_chat_dream_fragment(self, job, data):
        """Seed the dream pool from real private dialogue and four-axis mood shifts."""
        try:
            from companion_v2.role_work.life.dream_fragments import (
                DreamFragmentPool,
                dream_owner_key,
                extract_fragment_snippet,
                mood_to_valence,
            )

            context = job["context"]
            if context.scope.kind is not ScopeKind.PRIVATE:
                return
            valence = mood_to_valence(data.get("mood") if isinstance(data, dict) else None)
            dialogue = job.get("intervention_dialogue") or job.get("recent_dialogue") or ()
            snippet = ""
            if isinstance(dialogue, (list, tuple)):
                for turn in reversed(dialogue):
                    if isinstance(turn, dict) and str(turn.get("text") or "").strip():
                        snippet = extract_fragment_snippet(str(turn.get("text") or ""))
                        if snippet:
                            break
            if not snippet and isinstance(data, dict) and abs(valence) >= 0.2:
                mood_val = data.get("mood")
                desc = mood_val.get("description") if isinstance(mood_val, dict) else mood_val
                if isinstance(desc, str):
                    snippet = extract_fragment_snippet(desc)
            if not snippet:
                return
            weight = round(min(2.0, 0.95 + abs(valence) * 0.65), 4)
            DreamFragmentPool(self.runtime).add_fragment(
                dream_owner_key(context),
                text=snippet,
                source_kind="chat",
                at=job["at"],
                base_weight=weight,
                valence=valence,
                fragment_id="chat-" + digest([job["request_id"], snippet.casefold()])[:24],
            )
        except (NameError, UnboundLocalError):
            raise
        except Exception:
            pass

    @staticmethod
    def _unpack_worker_schedule(schedule_ref):
        if isinstance(schedule_ref, tuple) and len(schedule_ref) >= 2:
            schedule_key = schedule_ref[0]
            expected_revision = schedule_ref[1]
            periodic = len(schedule_ref) < 3 or bool(schedule_ref[2])
            return schedule_key, expected_revision, periodic
        return schedule_ref, None, True

    def collect_reaped_workers(self):
        """Reap completed background workers on the owning event loop."""
        pending = self.__dict__.setdefault("_pending_reaped", [])
        updates = list(pending)
        pending.clear()
        started_map = self.__dict__.setdefault("_worker_started_at", {})

        def _on_result(key, _worker, result):
            schedule_ref = self.worker_schedules.pop(key, None)
            started_map.pop(key, None)
            schedule_key, expected_revision, periodic = self._unpack_worker_schedule(schedule_ref)
            failed = isinstance(result, dict) and result.get("state") == "failed"
            deferred_retry = (
                result.get("retry_at")
                if isinstance(result, dict)
                and result.get("state") == "deferred"
                and isinstance(result.get("retry_at"), str)
                and result.get("retry_at")
                else None
            )
            if failed and isinstance(result, dict):
                result = {**result, "retryable": True}
            self.results[key] = result
            if schedule_key is not None:
                if failed and periodic:
                    updates.append((schedule_key, encode(result), True, expected_revision, 5))
                elif deferred_retry is not None and periodic:
                    updates.append((schedule_key, encode(result), True, expected_revision, deferred_retry))
                else:
                    updates.append((schedule_key, encode(result), False, expected_revision, None))

        def _on_error(key, _worker, error):
            schedule_ref = self.worker_schedules.pop(key, None)
            started_map.pop(key, None)
            schedule_key, expected_revision, periodic = self._unpack_worker_schedule(schedule_ref)
            code = getattr(error, "code", "state_worker_failed")
            logger.error(
                "[CompanionV2] 状态维护 worker 执行异常 schedule=%s error_type=%s code=%s",
                str(schedule_key or key)[:12],
                type(error).__name__,
                code,
                exc_info=(type(error), error, error.__traceback__),
            )
            result = {"state": "failed", "code": code, "retryable": True}
            self.results[key] = result
            if schedule_key is not None:
                updates.append((schedule_key, encode(result), periodic, expected_revision, 5))

        def _on_cancelled(key, _worker):
            schedule_ref = self.worker_schedules.pop(key, None)
            started_map.pop(key, None)
            schedule_key, expected_revision, periodic = self._unpack_worker_schedule(schedule_ref)
            logger.warning(
                "[CompanionV2] 状态维护 worker 被取消，周期任务将快速重排 schedule=%s periodic=%s",
                str(schedule_key or key)[:12],
                periodic,
            )
            result = {"state": "cancelled", "retryable": True}
            self.results[key] = result
            if schedule_key is not None:
                updates.append(
                    (schedule_key, encode(result), periodic, expected_revision, STATE_CANCELLED_RETRY_MINUTES)
                )

        try:
            reap_done_workers(
                self.workers,
                on_result=_on_result,
                on_error=_on_error,
                on_cancelled=_on_cancelled,
                log=logger,
                label="state_maintenance",
            )
        finally:
            for orphan_key in tuple(self.worker_schedules):
                if orphan_key not in self.workers:
                    self.worker_schedules.pop(orphan_key, None)
            for orphan_key in tuple(started_map):
                if orphan_key not in self.workers:
                    started_map.pop(orphan_key, None)
        return tuple(updates)

    def requeue_reaped_workers(self, updates):
        """Restore unpersisted reaped updates so a transient lock or abort never drops them."""
        if not updates:
            return
        pending = self.__dict__.setdefault("_pending_reaped", [])
        pending[:0] = list(updates)

    def _resolve_reap_retry_at(self, retry_target):
        if isinstance(retry_target, str) and retry_target:
            return retry_target
        minutes = retry_target if isinstance(retry_target, (int, float)) and retry_target > 0 else 5
        return stamp(self.tasks.now() + timedelta(minutes=minutes))

    def persist_reaped_workers(self, updates):
        """Persist reaped worker results, pulling transient failed/cancelled schedules forward.

        Permanent model configuration errors (such as deleted/unregistered
        providers or HTTP 401/403/404 auth/model rejections) use exponential
        backoff up to 60 minutes instead of pulling ``next_at`` forward every
        5 minutes, and wake immediately when model config or the live provider
        catalog changes.

        When the worker captured the schedule revision at dispatch time, stale
        reaps cannot overwrite a newer manual ``queued`` request or push an
        already-earlier ``next_at`` backward.
        """
        if not updates:
            return
        now = self.tasks.now()
        sig = self._routing_signature()
        with self.runtime.transaction() as connection:
            for item in updates:
                if len(item) >= 5:
                    schedule_key, encoded_result, pull_forward, expected_revision, retry_target = item[:5]
                elif len(item) >= 4:
                    schedule_key, encoded_result, pull_forward, expected_revision = item[:4]
                    retry_target = 5
                else:
                    schedule_key, encoded_result, pull_forward = item
                    expected_revision = None
                    retry_target = 5
                parsed_payload = None
                failure_code_val = ""
                result_state = ""
                try:
                    parsed = json.loads(encoded_result)
                    if isinstance(parsed, dict):
                        parsed_payload = parsed
                        if isinstance(parsed.get("state"), str):
                            result_state = parsed["state"]
                        if isinstance(parsed.get("code"), str):
                            failure_code_val = parsed["code"]
                except (TypeError, ValueError):
                    failure_code_val = ""
                is_failed_result = (result_state == "failed") or (
                    pull_forward and result_state not in ("deferred", "cancelled")
                )
                if not is_failed_result and not pull_forward and result_state not in ("cancelled", "deferred"):
                    self._config_backoff.record_success(schedule_key)
                permanent_config_err = is_failed_result and is_permanent_model_config_error(
                    parsed_payload if parsed_payload is not None else failure_code_val
                )
                if permanent_config_err:
                    retry_dt, should_log = self._config_backoff.record_failure(
                        schedule_key,
                        now,
                        code=failure_code_val or "permanent_config_error",
                        task_kind=KIND,
                        signature=sig,
                    )
                    self._preflight_checks[schedule_key] = retry_dt
                    retry_at = stamp(retry_dt)
                    if should_log:
                        logger.warning(
                            "[CompanionV2] 状态维护因模型配置失效已退避 schedule=%s code=%s next_retry_at=%s"
                            "（请在陪伴小屋模型页更换为有效模型，保存后立即恢复）",
                            schedule_key[:12], failure_code_val or "permanent_config_error", retry_at,
                        )
                elif pull_forward:
                    retry_at = self._resolve_reap_retry_at(retry_target)
                else:
                    retry_at = None
                if expected_revision is not None:
                    if permanent_config_err:
                        connection.execute(
                            """UPDATE role_state_schedules
                            SET result_json = ?,
                                next_at = CASE WHEN next_at < ? THEN ? ELSE next_at END
                            WHERE context_key = ? AND revision = ?""",
                            (encoded_result, retry_at, retry_at, schedule_key, expected_revision))
                    elif pull_forward:
                        connection.execute(
                            """UPDATE role_state_schedules
                            SET result_json = ?,
                                next_at = CASE WHEN next_at > ? THEN ? ELSE next_at END
                            WHERE context_key = ? AND revision = ?""",
                            (encoded_result, retry_at, retry_at, schedule_key, expected_revision))
                    else:
                        connection.execute(
                            "UPDATE role_state_schedules SET result_json = ? WHERE context_key = ? AND revision = ?",
                            (encoded_result, schedule_key, expected_revision))
                    continue
                row = connection.execute(
                    "SELECT result_json FROM role_state_schedules WHERE context_key = ?",
                    (schedule_key,)).fetchone()
                if row is None:
                    continue
                if row["result_json"]:
                    try:
                        current_result = json.loads(row["result_json"])
                    except (TypeError, ValueError):
                        current_result = None
                    if isinstance(current_result, dict) and current_result.get("state") == "queued":
                        continue
                if permanent_config_err:
                    connection.execute(
                        """UPDATE role_state_schedules
                        SET result_json = ?,
                            next_at = CASE WHEN next_at < ? THEN ? ELSE next_at END
                        WHERE context_key = ?""",
                        (encoded_result, retry_at, retry_at, schedule_key))
                elif pull_forward:
                    connection.execute(
                        """UPDATE role_state_schedules
                        SET result_json = ?,
                            next_at = CASE WHEN next_at > ? THEN ? ELSE next_at END
                        WHERE context_key = ?""",
                        (encoded_result, retry_at, retry_at, schedule_key))
                else:
                    connection.execute(
                        "UPDATE role_state_schedules SET result_json = ? WHERE context_key = ?",
                        (encoded_result, schedule_key))

    def _reap_completed_workers(self):
        updates = self.collect_reaped_workers()
        if not updates:
            return
        try:
            self.persist_reaped_workers(updates)
        except BaseException:
            self.requeue_reaped_workers(updates)
            raise

    def advance(self):
        if self.closed:
            return
        from companion_v2.external_ownership import registry_for
        try:
            if registry_for(self.runtime.installation_id).active("state") is not None:
                return
        except Exception:
            pass
        self.patrol()
        self._reap_completed_workers()
        self.flush_deferred_commits()
        if self.workers or self.pending:
            return
        # Seek past visited records, including retired/unavailable/disabled ones.
        # A stale prefix must not permanently hide another target's due work.
        after = self._scan_after
        rows = self.runtime.read_all("""SELECT * FROM role_state_schedules
            WHERE (? IS NULL OR next_at > ? OR (next_at = ? AND context_key > ?))
            ORDER BY next_at, context_key LIMIT 16""",
            (after[0], after[0], after[0], after[1]) if after else (None, None, None, None))
        current_sig = self._routing_signature()
        for row in rows:
            self._scan_after = (row["next_at"], row["context_key"])
            context = None
            stage = "row_restore"
            try:
                now = self.tasks.now()
                if self._config_backoff.detect_recovery(row["context_key"], signature=current_sig):
                    self._preflight_checks.pop(row["context_key"], None)
                    now_stamp = stamp(now)
                    if row["next_at"] > now_stamp:
                        with self.runtime.transaction() as connection:
                            connection.execute(
                                """UPDATE role_state_schedules SET next_at = ?
                                WHERE context_key = ? AND revision = ?""",
                                (now_stamp, row["context_key"], row["revision"]),
                            )
                        row = self.runtime.read_one(
                            "SELECT * FROM role_state_schedules WHERE context_key = ?",
                            (row["context_key"],),
                        )
                        if row is None:
                            continue
                if self._preflight_checks.get(row["context_key"], now) > now:
                    continue
                context = TaskContext.restore(json.loads(row["context_json"]))
                stage = "binding"
                active_binding = self._current_role_binding(context)
                if active_binding is None:
                    self._record_preflight(row, context, state="waiting", code="state_role_context_unavailable",
                                           stage="binding")
                    continue
                context, instruction, guard = active_binding
                if self._budget_checks.get(context.key, self.tasks.now()) > self.tasks.now():
                    continue
                stage = "schedule_refresh"
                self.bind(context, instruction, guard=guard)
                row = self._read_scheduled_cycle(context)
                if row is None:
                    continue
                context = TaskContext.restore(json.loads(row["context_json"]))
                if context.key not in self.bindings:
                    self._record_preflight(row, context, state="waiting", code="state_role_context_unavailable",
                                           stage="binding")
                    continue
                saved = json.loads(row["settings_json"])
                stage = "authorization"
                self.service.access.check(context, KIND)
                stage = "settings"
                settings, token = self.service.settings(context)
                now = self.tasks.now()
                periodic, review = self._review_cycle(row, now)
                if (not settings["enabled"] or token != saved["token"] or (not periodic and review is None)
                        or self.foreground_busy(context) or self.workers or self.pending):
                    continue
                deferred_until = self._sleep_wake_at(context, now)
                if deferred_until is None and not self._is_manual_queued(row):
                    deferred_until = self._life_lease_defer_until(context, now)
                if deferred_until is None and not self._is_manual_queued(row):
                    deferred_until = self._dialogue_debounce_until(context, now)
                if deferred_until is not None:
                    if periodic:
                        self._defer_periodic(row, deferred_until)
                    continue
                context, instruction, guard = self._conversation_anchor((context, instruction, guard), now)
                self._clear_preflight(context)
                idle_reason = self._idle_skip_reason(context, settings, token, now) if review is None else None
                if idle_reason is not None:
                    skipped = {"state": "skipped", "reason": idle_reason, "checked_at": stamp(now)}
                    next_due = self._next_periodic_due(context, settings["maintenance_minutes"], now)
                    with self.runtime.transaction() as connection:
                        connection.execute("""UPDATE role_state_schedules
                            SET next_at = ?, result_json = ?
                            WHERE context_key = ? AND next_at = ? AND revision = ? AND enabled = 1""",
                            (stamp(next_due),
                             encode(skipped), row["context_key"], row["next_at"], row["revision"]))
                    self.results[context.key] = skipped
                    logger.debug("[CompanionV2] 状态维护无变化跳过模型调用 schedule=%s reason=%s next_at=%s",
                                 row["context_key"][:12], idle_reason, stamp(next_due))
                    continue
                stage = "budget"
                deferred = self.gateway.ledger.background_deferral(context, KIND, at=now)
                if deferred:
                    self.results[context.key] = deferred
                    self._budget_checks[context.key] = now + timedelta(seconds=30)
                    encoded = encode(deferred)
                    if row["result_json"] != encoded:
                        with self.runtime.transaction() as connection:
                            connection.execute("UPDATE role_state_schedules SET result_json = ? WHERE context_key = ?",
                                               (encoded, row["context_key"]))
                    continue
                self._budget_checks.pop(context.key, None)
                claim = self._claim_cycle(row, now, interval=settings["maintenance_minutes"],
                                          periodic=periodic, review=review, context=context)
                if claim is None:
                    continue
                self._launch_cycle(context, instruction, row, claim, review)
                return
            except (sqlite3.OperationalError, StorageReaderBusyError):
                raise
            except TaskError as error:
                if is_supervisor_fencing_error(error):
                    raise
                self._record_preflight(row, context, state="blocked", code=error.code, stage=stage, error=error)
                continue
            except Exception as error:
                if is_supervisor_fencing_error(error):
                    raise
                logger.exception(
                    "[CompanionV2] 状态维护扫描单行异常已隔离 schedule=%s stage=%s error_type=%s",
                    row["context_key"][:12],
                    stage,
                    type(error).__name__,
                )
                self._record_preflight(row, context, state="blocked", code="state_scan_row_error", stage=stage)
                continue
        if len(rows) < 16:
            self._scan_after = None
        else:
            self.app.notify()  # Continue the bounded sweep after yielding to other work.

    def patrol(self):
        """V1 daily-review cadence: one local, model-free pass per local day.

        It records a structured observation of the role's own projected state and
        prunes the patrol's own records by the configured retention. A missing
        grant, a malformed observation or a damaged record only lands in
        ``patrol_results``; it never blocks the maintenance queue.
        """
        now = self.tasks.now()
        if self._patrol_checked_at is not None and (now - self._patrol_checked_at).total_seconds() < PATROL_CHECK_SECONDS:
            return
        self._patrol_checked_at = now
        try:
            from companion_v2.conversation.native_turns import reap_stale_open_turns
            reap_stale_open_turns(self.runtime, at=now)
        except Exception as error:
            if is_supervisor_fencing_error(error):
                raise
            logger.warning(
                "[CompanionV2] 巡检清理超期原生对话回合跳过 error_type=%s",
                type(error).__name__,
            )
        for context, _instruction, _guard in tuple(self.bindings.values()):
            try:
                settings, _token = self.service.settings(context)
                if not humanized.patrol_due(self.runtime, context, settings=settings, now=now):
                    continue
                self.patrol_results[context.key] = humanized.patrol(self.service, context, settings=settings, now=now)
            except TaskError as error:
                self.patrol_results[context.key] = {"state": "blocked", "code": error.code}
            except Exception:
                # A best-effort local observation must never fault the shared host
                # loop, which treats any escaped exception as a dispatch failure.
                self.patrol_results[context.key] = {"state": "failed", "code": "state_patrol_failed"}

    def cancel_running(self):
        for worker in self.workers.values():
            worker.cancel()

    @property
    def active_handles(self):
        return self.runner.active_handles + tuple("state-maintenance:" + k for k, w in self.workers.items() if not w.done())

    async def close(self):
        self.closed = True
        for draft in tuple(self._deferred_commits.values()):
            self._discard_deferred_call(draft)
        self._deferred_commits.clear()
        self.cancel_running()
        await self.runner.close()
        if self.workers:
            await asyncio.wait(tuple(self.workers.values()), timeout=0.25)
