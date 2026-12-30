"""Background model maintenance on the shared supervisor, budget and host lifecycle."""

import asyncio
from collections.abc import Mapping
import copy
from datetime import datetime, timedelta, timezone
import json
import math
import random
import re
from logging import getLogger
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from companion_v2.foundation.refs import ScopeKind, normalize_utc
from companion_v2.foundation.worker_reaping import is_supervisor_fencing_error, reap_done_workers

from companion_v2.system_prompts.background_rules import (
    STATE_CYCLE_GUIDANCE, STATE_EVIDENCE, STATE_EXPRESSION_GUIDANCE, STATE_MAINTENANCE_GUIDANCE,
    STATE_MAINTENANCE_FORMAT, STATE_MOOD_GUIDANCE,
)
from companion_v2.system_prompts.context import SystemPromptContext
from companion_v2.conversation.foreground import BackgroundPromptTrigger, PromptMaterial, PromptRequest, SealedForegroundContext
from companion_v2.conversation.messages import event_from_document
from companion_v2.conversation.reset import boundary as reset_boundary
from companion_v2.execution.models import (Lane, ProviderBinding, SideEffect, TaskContext, TaskDefinition,
    TaskError, TaskRegistration, TaskResult, TaskSpec, digest, encode, encode_prompt_ordered, require, stamp)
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
from companion_v2.role_work.background_prefix import (
    BACKGROUND_ROLE_WORK_SYSTEM_INSTRUCTION,
    BACKGROUND_ROLE_WORK_TASK_PROMPT,
    split_background_role_instruction,
)
from companion_v2.role_work.growth.configuration import skills_enabled
from companion_v2.role_work.life.scheduling import sleep_schedule_summary
from .service import (
    FIELDS,
    ONLINE_MODES,
    PERSONA_STATE_FIELDS,
    REQUIRED_FIELDS,
    STATUS_LEVELS,
)
from . import cycle
from . import cycle_feelings
from . import maintenance_context
from .model_wire import LOCATION_ENUMS, sanitize_location_enums
from . import review_appointment
from .configuration import FEATURE_SWITCHES
from .ownership import role_owner, role_schedule_key
from . import humanized
from . import mood
from .continuity import infer_mid_chat_routine_lease, read_active_life_lease, read_recent_self_utterances
from .routine_settlement import (
    RECENTLY_ENDED_LOOKBACK,
    SETTLED_ROUTINE_LOOKBACK,
    build_settled_routine_receipts,
    classify_routine_kind,
)
from .cycle_prompts import (
    MAINTENANCE as CYCLE_MAINTENANCE,
    PHASE_HINTS as CYCLE_PHASE_HINTS,
    maintenance_instruction as cycle_maintenance_instruction,
)
from ..background_gate import (
    evaluate_state_maintain_gate,
    evaluate_state_maintenance_gate,
    is_trivial_phatic_dialogue,
)
from .watchdog import StateWatchdog


logger = getLogger(__name__)

KIND = "role.state.maintain"
# One ceiling, two derived layers. The declared budget is 180 s, so the model round
# that fills it must expire first and leave the margin for parsing the returned JSON
# and committing the state record. Before this the round inherited
# ModelTaskProfile's untouched 60 s default: the task promised three minutes while its
# only slow step was cut at one minute, and the operator's configured value had no
# relation to the time the round could actually spend.
STATE_BUDGET_SECONDS = 180
STATE_WORKER_TIMEOUT_SECONDS = STATE_BUDGET_SECONDS + 30
STATE_MARGIN_SECONDS = 30
STATE_PROVIDER_TIMEOUT_SECONDS = STATE_BUDGET_SECONDS - STATE_MARGIN_SECONDS
PREFLIGHT_RETRY_SECONDS = 30
# The local patrol reads state once per bound role and never calls a model; the
# throttle only keeps the wake loop from re-reading configuration on every tick.
PATROL_CHECK_SECONDS = 60
INTERVENTION_DIALOGUE_WINDOW = timedelta(minutes=3)
IDLE_FINGERPRINT_PREFIX = "role.state.idle-fingerprint.v1:"
IDLE_REFRESH_MAX_MINUTES = 360
DIALOGUE_STALE_PREFIX = "role.state.dialogue-stale.v1:"
STATE_STALE_PREFIX = "role.state.stale.v1:"
DIALOGUE_REFRESH_DEBOUNCE_SECONDS = 240
EXPLICIT_STATE_DELTA_DEBOUNCE_SECONDS = 15
DIALOGUE_STALE_FALLBACK_MINUTES = 15
_REPORTED_USER_SPEECH_PREFIX = "[用户发言] "
PROMPT = STATE_MAINTENANCE_GUIDANCE + STATE_MAINTENANCE_FORMAT
STATE_INTERVENTION_INSTRUCTION = (
    "\n本轮是获授权私聊引发的角色状态复核。结合 intervention_dialogue、previous_simulation 与真实经过分钟数（绝不按消息条数快进），"
    "判断角色是否发生了真实地点转移、手头活动切换或心境变化：准确归属主体，不把用户处境移给角色。"
    "正式入睡/醒来、服药与现实外部约定仍须对应回执；日常短时起居过渡态按真实时长自然推进，若刚开启一段有预计时长的活动，请同步填写 review_after_minutes 预约到点收口。"
)


def _tag_reported_user_speech(text: str) -> str:
    clipped = text[:4096]
    if not clipped or clipped.startswith(_REPORTED_USER_SPEECH_PREFIX):
        return clipped
    return _REPORTED_USER_SPEECH_PREFIX + clipped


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


_IDLE_ENERGY_TARGETS = {
    "morning": 70,
    "noon": 70,
    "afternoon": 66,
    "evening": 55,
    "night": 45,
    "late_night": 35,
}
_IDLE_NO_UPWARD_ENERGY_PERIODS = frozenset({"evening", "night", "late_night"})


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


def _compute_state_age_minutes(previous, *, at: datetime):
    if not isinstance(previous, Mapping):
        return None
    raw_updated = previous.get("updated_at")
    if not isinstance(raw_updated, str) or not raw_updated.strip():
        return None
    try:
        updated_at = _parse_iso_moment(raw_updated)
    except ValueError:
        return None
    if updated_at.tzinfo is None and at.tzinfo is not None:
        updated_at = updated_at.replace(tzinfo=at.tzinfo)
    return max(0, int((at - updated_at).total_seconds() // 60))


def _build_recent_turn_clock(dialogue_items, *, at: datetime, timezone_name: str, limit: int = 4):
    """Build up to ``limit`` chronological turn-clock anchors strictly from this window."""
    if not dialogue_items:
        return []
    try:
        zone = ZoneInfo(timezone_name or "Asia/Shanghai")
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        zone = at.tzinfo
    parsed = []
    seen = set()
    for item in dialogue_items:
        if not isinstance(item, Mapping):
            continue
        raw_at = item.get("at")
        if not isinstance(raw_at, str) or not raw_at.strip():
            continue
        try:
            moment = _parse_iso_moment(raw_at)
        except ValueError:
            continue
        if moment.tzinfo is None and at.tzinfo is not None:
            moment = moment.replace(tzinfo=at.tzinfo)
        speaker = str(item.get("speaker") or "assistant").strip() or "assistant"
        obs_id = str(item.get("observation_id") or "")
        dedup_key = (obs_id or stamp(moment), speaker)
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        parsed.append((moment, speaker))
    if not parsed:
        return []
    parsed.sort(key=lambda pair: pair[0])
    tail = parsed[-max(1, int(limit)):]
    clock = []
    prev_moment = None
    for moment, speaker in tail:
        entry = {
            "speaker": speaker,
            "local_time": moment.astimezone(zone).strftime("%H:%M") if zone is not None else moment.strftime("%H:%M"),
            "minutes_ago": max(0, int((at - moment).total_seconds() // 60)),
        }
        if prev_moment is not None:
            entry["gap_from_prev_minutes"] = max(0, int((moment - prev_moment).total_seconds() // 60))
        clock.append(entry)
        prev_moment = moment
    return clock


def _build_active_chat_window(
    dialogue_items,
    *,
    at: datetime,
    timezone_name: str,
    max_lookback_minutes: int = 90,
):
    """Summarize the recent active conversation span without dumping full transcripts."""
    if not dialogue_items:
        return None
    try:
        zone = ZoneInfo(timezone_name or "Asia/Shanghai")
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        zone = at.tzinfo
    max_age_seconds = max(60.0, float(max_lookback_minutes) * 60.0)
    moments = []
    seen = set()
    for item in dialogue_items:
        if not isinstance(item, Mapping):
            continue
        raw_at = item.get("at")
        if not isinstance(raw_at, str) or not raw_at.strip():
            continue
        try:
            moment = _parse_iso_moment(raw_at)
        except ValueError:
            continue
        if moment.tzinfo is None and at.tzinfo is not None:
            moment = moment.replace(tzinfo=at.tzinfo)
        age_seconds = (at - moment).total_seconds()
        if age_seconds < -5.0 or age_seconds > max_age_seconds:
            continue
        speaker = str(item.get("speaker") or "assistant").strip() or "assistant"
        obs_id = str(item.get("observation_id") or "")
        dedup_key = (obs_id or stamp(moment), speaker)
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        moments.append(moment)
    if not moments:
        return None
    moments.sort()
    first_at = moments[0]
    last_at = moments[-1]
    return {
        "first_turn_at": (
            first_at.astimezone(zone).isoformat(timespec="minutes")
            if zone is not None else first_at.isoformat(timespec="minutes")
        ),
        "last_turn_at": (
            last_at.astimezone(zone).isoformat(timespec="minutes")
            if zone is not None else last_at.isoformat(timespec="minutes")
        ),
        "span_minutes": max(0, int((last_at - first_at).total_seconds() // 60)),
        "turn_count": len(moments),
        "minutes_since_last_turn": max(0, int((at - last_at).total_seconds() // 60)),
    }


def _schedule_at(calendar, at, timezone_name):
    try:
        zone = ZoneInfo(timezone_name or "Asia/Shanghai")
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        zone = at.tzinfo
    current, upcoming, recently_ended = [], [], []
    recent_cutoff = at - RECENTLY_ENDED_LOOKBACK
    for item in calendar.get("items", ()):
        if item["kind"] not in ("role_plan", "commitment") or item["state"] != "accepted":
            continue
        start = _parse_iso_moment(item["start"])
        end = _parse_iso_moment(item["end"])
        if end <= at:
            if end >= recent_cutoff:
                ended_entry = {
                    "title": item["title"],
                    "start": start.astimezone(zone).isoformat(timespec="minutes"),
                    "end": end.astimezone(zone).isoformat(timespec="minutes"),
                    "ended_minutes_ago": max(0, int((at - end).total_seconds() // 60)),
                }
                routine_kind = classify_routine_kind(item)
                if routine_kind is not None:
                    ended_entry["activity_kind"] = routine_kind
                recently_ended.append((end, ended_entry))
            continue
        period = {"title": item["title"],
                  "start": start.astimezone(zone).isoformat(timespec="minutes"),
                  "end": end.astimezone(zone).isoformat(timespec="minutes")}
        if start <= at:
            current.append(period)
        else:
            upcoming.append((start, period))
    next_start = min((start for start, _ in upcoming), default=None)
    recently_ended.sort(key=lambda pair: pair[0], reverse=True)
    return {"now_local": at.astimezone(zone).isoformat(timespec="minutes"),
            "partial": calendar.get("partial", False) or calendar.get("state") == "unavailable",
            "current": current,
            "next": [period for start, period in upcoming if start == next_start],
            "recently_ended": [entry for _, entry in recently_ended[:4]]}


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
_CYCLE_SCHEDULE_CONFIG_KEYS = frozenset({
    *(f"cycle_{phase}_days" for phase in cycle.PHASES),
    "cycle_mode",
    "cycle_timezone",
    "cycle_initialization",
    "cycle_link_intensity",
    "cycle_variation_enabled",
    "cycle_discomfort_chance",
    "cycle_discomfort_types",
})
_PREVIOUS_CYCLE_SUMMARY_KEYS = (
    "applicability",
    "phase",
    "cycle_day",
    "cycle_number",
    "phase_day",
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


def _maintenance_settings(settings, *, has_cycle_timeline=False):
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
        if has_cycle_timeline and key in _CYCLE_SCHEDULE_CONFIG_KEYS:
            continue
        result[key] = value
    return result


def _compact_previous_simulation(previous):
    """Mark previous simulation explicitly as historical and strip duplicated cycle/mood configs."""
    if not isinstance(previous, dict):
        return previous
    compacted = dict(previous)
    if compacted.get("state") == "saved":
        compacted["basis"] = "previous_simulation"
    compacted.pop("mood_dynamics", None)
    previous_cycle = compacted.get("cycle_timeline")
    if isinstance(previous_cycle, dict):
        compacted["cycle_timeline"] = {
            key: previous_cycle[key]
            for key in _PREVIOUS_CYCLE_SUMMARY_KEYS
            if key in previous_cycle
        }
    return compacted


def _compact_current_cycle_timeline(timeline, *, settings):
    """Deduplicate current cycle preferences already present in ``maintenance_basis.settings``."""
    if not isinstance(timeline, dict):
        return timeline
    compacted = dict(timeline)
    if compacted.get("applicability") == "not_applicable":
        compacted.pop("expression_prompt", None)
        compacted.pop("discomfort_guidance", None)
        compacted.pop("phase_expression", None)
        return compacted
    if (isinstance(settings, dict)
            and "cycle_expression_prompt" in settings
            and compacted.get("expression_prompt") == settings.get("cycle_expression_prompt")):
        compacted.pop("expression_prompt", None)
    return compacted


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


def _round_user_instruction(
    job,
    mood_round,
    *,
    post_wake_effect=None,
    tz_policy=None,
    mid_chat_routine_lease=None,
):
    """Per-round dynamic notes placed in the user message so the system prefix stays KV-cacheable."""
    parts = []
    if tz_policy is not None and getattr(tz_policy, "effective_mode", None) == "follow_user":
        parts.append(
            '同频陪伴模式（timezone_mode="follow_user"）：角色当前钟点、昼夜与作息严格以 now_schedule.now_local'
            f"（{tz_policy.effective_role_timezone}）为准，绝不按角色设定城市的异地太阳钟点描写白天、午后日光或阳光。"
        )
    if isinstance(mid_chat_routine_lease, Mapping) and mid_chat_routine_lease:
        parts.append(
            "当前处于活跃对话窗口内（存在 mid_chat_routine_lease，最近 15 分钟内刚有回复）："
            "若对话中没有明确的晚安、告别或去睡收尾信号，不要将 busy 或 presence 改写成已放下手机、闭眼继续睡或已入睡的状态。"
        )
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
        self._pending_reaped = []
        self.closed = False
        self.bindings = {}
        self.patrol_results = {}
        self._patrol_checked_at = None
        self._scan_after = None
        self._budget_checks = {}
        self._preflight_checks = {}
        self._periodic_failure_counts = {}
        self._config_backoff = ConfigErrorBackoff(base_seconds=300, max_seconds=3600, log_interval_seconds=3600)
        self._input_epochs = {}
        self._last_noted_inputs = {}
        self._last_input_at = {}
        self._dispatched = set()
        self._trailing_refresh_dirty = {}
        self.registrations = (TaskRegistration(TaskDefinition(KIND, "role.state", KIND, Lane.BACKGROUND,
            side_effect=SideEffect.LOCAL, binding=ProviderBinding("role.state", "local", "1", "state-1"),
            timeout_seconds=STATE_BUDGET_SECONDS, max_attempts=1, concurrency=1), self.validate),)
        self._watchdog = StateWatchdog(self)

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
            self._watchdog.note_chat_input(context, event_id, at=now)
            if any(
                task_id in self._dispatched
                and not job.get("intervention")
                and role_schedule_key(job["context"]) == schedule_key
                for task_id, job in tuple(self.pending.items())
            ):
                self._trailing_refresh_dirty[schedule_key] = now

    def check_stale_watchdog(self, now=None):
        """Run the activity-gated staleness watchdog for bound roles."""
        return self._watchdog.check(now)

    def watchdog_stats(self, context=None, *, now=None):
        """Return read-only 24-hour watchdog recovery statistics."""
        return self._watchdog.stats(context, now=now)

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
        """Defer automatic state refresh until the quiet window expires after recent input.

        Explicit structured ``trailing_meta.state_delta`` transitions shorten the
        quiet debounce to ``EXPLICIT_STATE_DELTA_DEBOUNCE_SECONDS`` (15s); all
        other dialogue/periodic refreshes keep the full 240s quiet window.
        """
        last_at = self._last_input_at.get(role_schedule_key(context))
        if last_at is None:
            return None
        stale = self._read_dialogue_stale(context)
        debounce_seconds = (
            EXPLICIT_STATE_DELTA_DEBOUNCE_SECONDS
            if isinstance(stale, dict) and stale.get("explicit_state_delta") is True
            else DIALOGUE_REFRESH_DEBOUNCE_SECONDS
        )
        quiet_at = last_at + timedelta(seconds=debounce_seconds)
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

    def schedule_wake_refresh(self, context, at: datetime | None = None) -> bool:
        """Pull state maintenance forward to ``at`` immediately when sleep ends.

        Leaves any overdue ``review_appointment`` intact and clears stale scan/idle
        cursors so the next tick refreshes ``role_state`` with zero delay.
        """
        if self.closed or self.app is None or self.tasks is None or context is None:
            return False
        now = normalize_utc(at, field="wake refresh time") if at is not None else self.tasks.now()
        schedule_key = role_schedule_key(context)
        row = self.runtime.read_one(
            "SELECT next_at, enabled FROM role_state_schedules WHERE context_key = ?",
            (schedule_key,),
        )
        if row is None or not row["enabled"]:
            return False
        due_at = stamp(now)
        with self.runtime.transaction() as connection:
            moved = connection.execute(
                """UPDATE role_state_schedules SET next_at = ?
                   WHERE context_key = ? AND enabled = 1 AND next_at > ?""",
                (due_at, schedule_key, due_at),
            ).rowcount
            connection.execute(
                "DELETE FROM runtime_metadata WHERE key = ?",
                (self._idle_fingerprint_key(context),),
            )
        self._scan_after = None
        self.app.notify()
        return bool(moved)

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

    def _restore_schedule_context(self, row):
        try:
            return TaskContext.restore(json.loads(row["context_json"]))
        except (IndexError, KeyError, TypeError, ValueError) as error:
            if is_supervisor_fencing_error(error):
                raise
            self._record_preflight(row, None, state="blocked", code="state_schedule_context_invalid",
                                   stage="row_restore")
            return None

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
            WHERE CASE WHEN json_valid(context_json) THEN
                    json_extract(context_json, '$.role_binding.scope.installation_id') = ?
                    AND json_extract(context_json, '$.role_binding.scope.bot_id') = ?
                    AND json_extract(context_json, '$.role_binding.role.subject_id') = ?
                END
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
        # to wake maintenance if it was recorded after (or on the same turn as explicit state_delta)
        # the lease was issued.
        stale = self._read_dialogue_stale(context)
        if isinstance(stale, dict) and (stale.get("transition") or stale.get("forced")):
            marked_at = str(stale.get("marked_at") or "")
            lease_updated = str(lease.get("updated_at") or "")
            if marked_at and lease_updated:
                if marked_at > lease_updated or (
                    stale.get("explicit_state_delta") is True and marked_at >= lease_updated
                ):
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
        now = self.tasks.now()
        if foreground_busy(self.runtime, context, at=now, role_wide=True):
            return True
        return self.runtime.read_one("""SELECT 1 FROM conversation_flows f JOIN conversation_batches b USING(batch_id)
            WHERE f.state IN ('collecting','generating','delivering') AND f.deadline_at > ?
              AND json_extract(b.context_json, '$.role_binding.scope.installation_id') = ?
              AND json_extract(b.context_json, '$.role_binding.scope.bot_id') = ?
              AND json_extract(b.context_json, '$.role_binding.role.subject_id') = ? LIMIT 1""",
            (stamp(now), context.scope.installation_id, context.scope.bot_id,
             context.role_binding.role.subject_id)) is not None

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
            payload = (
                _tag_reported_user_speech(source.payload)
                if event.source.owner == "conversation.native_input"
                else source.payload[:4096]
            )
            materials.append(PromptMaterial(event.source.owner, "reported_conversation", payload, event.source))
            sources.append(event.source)
        return tuple(materials), tuple(sources)

    def _intervention_dialogue(self, context, at, *, validate_at=None):
        """Freeze the dialogue window at capture while rechecking current access."""
        from companion_v2.conversation.native_history import dialogue

        return dialogue(self.app.messages, context, validate_at or at,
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
                materials.append(PromptMaterial(
                    event.source.owner,
                    "reported_conversation",
                    _tag_reported_user_speech(source.payload),
                    event.source,
                ))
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
        from companion_v2.role_work.life.timezone_policy import resolve_role_timezone_policy

        try:
            calendars = configured_annual_calendars(settings.get("planning_annual_calendars") or "")
            perception = read_perception_values(self.app, context, at)
            solar_term_port = getattr(getattr(self.app, "messages", None), "solar_term_port", None)
            effective_tz = settings.get("planning_timezone") or "Asia/Shanghai"
            if context is not None:
                tz_policy = resolve_role_timezone_policy(
                    self.runtime, context, planning_timezone=effective_tz)
                effective_tz = tz_policy.effective_role_timezone
            return project_local_date(
                at,
                effective_tz,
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

    def _idle_timezone(self, settings, context=None):
        if context is not None:
            from companion_v2.role_work.life.timezone_policy import resolve_role_timezone_policy
            tz_policy = resolve_role_timezone_policy(
                self.runtime, context, planning_timezone=settings.get("planning_timezone"))
            return tz_policy.effective_role_timezone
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
        timezone = self._idle_timezone(settings, context)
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
        retry_at = review_appointment.next_retry_at(review, at) if review is not None else None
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
        is_manual = self._is_manual_queued(row)
        if periodic:
            # Advance next_at before dispatch so restart doesn't repeat an unknown request.
            request_id = "state-period-" + digest([context.key, row["revision"], row["next_at"]])
        else:
            request_id = "state-review-" + digest([row["context_key"], review["revision"], retry_at])

        async def run_with_deadline():
            try:
                return await asyncio.wait_for(
                    self.run(context, instruction, request_id,
                             review_revision=None if periodic else review["revision"], manual=is_manual),
                    timeout=STATE_WORKER_TIMEOUT_SECONDS,
                )
            except asyncio.TimeoutError as error:
                raise TaskError("state_worker_timeout", "state maintenance exceeded its worker deadline") from error

        worker = asyncio.create_task(run_with_deadline())
        self.workers[context.key] = worker
        self.worker_schedules[context.key] = (
            row["context_key"],
            row["revision"],
            periodic,
            review["revision"] if review is not None else None,
        )
        worker.add_done_callback(lambda done: self.app.notify())

    def _idle_env_fingerprint(self, context, settings, token, now, *, calendar=None, activities=None,
                              sleep_execution=None, cycle_timeline=None, growth_refs=None,
                              active_life_lease=None):
        """Environment-only fingerprint (excluding local_day_bucket) for deterministic idle decay."""
        if calendar is None:
            calendar = self._calendar(context, now)
        if activities is None:
            activities = self.service.activity_context(context)
        if sleep_execution is None:
            try:
                sleep_settings_fn = getattr(self.service.body_clock, "sleep_settings", None)
                sleep_cfg = sleep_settings_fn(context) if callable(sleep_settings_fn) else None
                sleep_enabled = (
                    True
                    if sleep_cfg is None
                    else bool(sleep_cfg.get("sleep_enabled", False))
                )
                try:
                    sleep_execution = self.service.body_clock.read(
                        context,
                        now=now,
                        sleep_enabled=sleep_enabled,
                    )
                except TypeError:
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
        idle_tz = self._idle_timezone(settings, context)
        settled_nodes = [
            (r["occurrence_id"], r["sequence"], r["activity_kind"], r["ended_at_utc"])
            for r in build_settled_routine_receipts(
                calendar,
                at=now,
                timezone_name=idle_tz,
                sleep_execution=sleep_execution,
                activities=activities,
                active_life_lease=active_life_lease,
            )
        ]
        return digest({
            "settings_token": token,
            "effective_timezone": idle_tz,
            "calendar": calendar_nodes,
            "settled_routines": settled_nodes,
            "activities": activity_nodes,
            "sleep": sleep_node,
            "cycle": cycle_node,
            "growth": growth_refs,
            "life_lease": lease_node,
        })

    def _idle_fingerprint(self, context, settings, token, now, *, calendar=None, activities=None,
                          sleep_execution=None, cycle_timeline=None, growth_refs=None,
                          active_life_lease=None):
        env_fp = self._idle_env_fingerprint(
            context, settings, token, now,
            calendar=calendar, activities=activities, sleep_execution=sleep_execution,
            cycle_timeline=cycle_timeline, growth_refs=growth_refs, active_life_lease=active_life_lease,
        )
        return digest({
            "env_fingerprint": env_fp,
            "local_day_bucket": _local_day_bucket(now, self._idle_timezone(settings, context)),
        })

    def _save_idle_fingerprint(self, connection, context, *, revision, settled_at, fingerprint, env_fingerprint=None):
        payload = {"revision": revision, "settled_at": stamp(settled_at), "fingerprint": fingerprint}
        if isinstance(env_fingerprint, str) and env_fingerprint:
            payload["env_fingerprint"] = env_fingerprint
        connection.execute("""INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
            (self._idle_fingerprint_key(context), encode(payload)))
    def _state_stale_key(self, context):
        return STATE_STALE_PREFIX + role_schedule_key(context)

    def _read_state_stale(self, context):
        row = self.runtime.read_one(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            (self._state_stale_key(context),),
        )
        if row is None:
            return None
        try:
            saved = json.loads(row["value"])
        except (TypeError, ValueError):
            return None
        return saved if isinstance(saved, dict) and saved.get("state_stale") is True else None

    def _clear_state_stale(self, connection, context, *, through):
        key = self._state_stale_key(context)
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

    def mark_state_stale(self, context, *, reason="timezone_changed", at=None):
        """Force the next role-state maintenance tick to refresh without idle_no_change skip."""
        if self.closed or self.runtime is None:
            return False
        now = normalize_utc(at, field="state stale time") if at is not None else self.tasks.now()
        schedule_key = role_schedule_key(context)
        due_at = stamp(now)
        with self.runtime.transaction() as connection:
            connection.execute(
                """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                (self._state_stale_key(context), encode({
                    "state_stale": True,
                    "reason": str(reason or "state_stale"),
                    "marked_at": due_at,
                })),
            )
            connection.execute(
                "DELETE FROM runtime_metadata WHERE key = ?",
                (self._idle_fingerprint_key(context),),
            )
            connection.execute(
                """UPDATE role_state_schedules SET next_at = ?
                WHERE context_key = ? AND enabled = 1 AND next_at > ?""",
                (due_at, schedule_key, due_at),
            )
        self._scan_after = None
        if self.app is not None:
            self.app.notify()
        return True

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
                            state_delta=None, turn_intent_bundle=None, turn_id=""):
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
        # Piggyback zero-extra-call <pc_meta>.state_delta.chat_load into the dual-track
        # homeostasis ring buffer regardless of whether LLM state maintenance needs to run.
        if isinstance(state_delta, Mapping):
            raw_chat_load = state_delta.get("chat_load")
            if isinstance(raw_chat_load, str) and raw_chat_load.strip():
                try:
                    from companion_v2.role_work.life.homeostasis import record_chat_load_signal
                    record_chat_load_signal(
                        self.runtime,
                        digest(role_owner(context)),
                        chat_load=raw_chat_load,
                        at=now,
                        turn_id=str(turn_id or ""),
                    )
                except Exception:
                    pass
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
        explicit_trailing_delta = gate.source == "trailing_meta" and gate.should_run
        existing_stale = self._read_dialogue_stale(context)
        already_marked = existing_stale is not None
        preserve_explicit = bool(
            isinstance(existing_stale, dict) and existing_stale.get("explicit_state_delta") is True
        )
        debounce_seconds = (
            EXPLICIT_STATE_DELTA_DEBOUNCE_SECONDS
            if explicit_trailing_delta
            else DIALOGUE_REFRESH_DEBOUNCE_SECONDS
        )
        due_at = stamp(now + timedelta(seconds=debounce_seconds))
        pulled_earlier = row["next_at"] > due_at
        marker_doc = {
            "reason": "stale_by_dialogue",
            "source": str(source or "dialogue"),
            "marked_at": stamp(now),
            "transition": transition_hit,
            "forced": bool(force),
        }
        if explicit_trailing_delta or preserve_explicit:
            marker_doc["explicit_state_delta"] = True
        if gate.source == "trailing_meta":
            delta_hints = {}
            if gate.mood_shift or gate.activity:
                delta_hints["mood_shift"] = gate.mood_shift
                delta_hints["activity"] = gate.activity
            if isinstance(state_delta, Mapping):
                location = " ".join(str(state_delta.get("location") or "").split())[:160]
                busy = " ".join(str(state_delta.get("busy") or "").split())[:160]
                if location:
                    delta_hints.setdefault("mood_shift", gate.mood_shift)
                    delta_hints.setdefault("activity", gate.activity)
                    delta_hints["location"] = location
                if busy and busy != delta_hints.get("activity"):
                    delta_hints.setdefault("mood_shift", gate.mood_shift)
                    delta_hints.setdefault("activity", gate.activity)
                    delta_hints["busy"] = busy
            if delta_hints:
                marker_doc["state_delta"] = delta_hints
        elif isinstance(existing_stale, dict) and isinstance(existing_stale.get("state_delta"), dict):
            marker_doc["state_delta"] = existing_stale["state_delta"]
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
        current_env_fp = self._idle_env_fingerprint(
            context, settings, token, now,
            calendar=calendar if calendar is not None else cal_for_check,
            activities=activities,
            sleep_execution=sleep_execution,
            cycle_timeline=cycle_timeline,
            growth_refs=growth_refs,
        )
        day_bucket = _local_day_bucket(now, self._idle_timezone(settings, context))
        current_fp = digest({
            "env_fingerprint": current_env_fp,
            "local_day_bucket": day_bucket,
        })
        if current_fp == saved.get("fingerprint"):
            return record, elapsed_minutes
        # Idle day-bucket flip with zero external/calendar/condition/dialogue changes:
        # apply circadian-aware deterministic resting decay and persist without calling LLM.
        if saved.get("env_fingerprint") and current_env_fp == saved.get("env_fingerprint"):
            self._apply_deterministic_idle_bucket_decay(
                context, record=record, now=now, elapsed_minutes=elapsed_minutes,
                new_fingerprint=current_fp, env_fingerprint=current_env_fp,
                local_period=day_bucket[1],
                settings=settings,
            )
            return record, elapsed_minutes
        return None

    def _persist_idle_decay_record(self, connection, context, record) -> bool:
        """Persist updated resting values back into role_state_records with optimistic revision guard."""
        revision = record.get("revision") if isinstance(record, dict) else None
        if type(revision) is not int or revision < 1:
            return False
        payload = encode(record)
        if len(payload.encode("utf-8")) > 131072:
            return False
        owner_keys = [digest(["role-body.v1", role_owner(context)])]
        actor = getattr(context, "actor", None)
        subject = getattr(actor, "subject", None) if actor is not None else None
        if subject is not None:
            owner_keys.append(digest([context.scope, context.role_binding.role, subject]))
        for key in owner_keys:
            cursor = connection.execute(
                """UPDATE role_state_records SET record_json = ?
                WHERE owner_key = ? AND record_id = 'current' AND revision = ?""",
                (payload, key, revision),
            )
            if cursor.rowcount:
                return True
        return False

    def _apply_deterministic_idle_bucket_decay(
        self, context, *, record, now, elapsed_minutes: float, new_fingerprint: str, env_fingerprint: str,
        local_period: str | None = None, settings=None,
    ) -> None:
        """Advance resting numeric dimensions gently on an idle day-bucket flip without calling LLM."""
        try:
            from companion_v2.role_work.life.homeostasis import apply_idle_homeostasis_decay

            period = (
                local_period
                if local_period in _IDLE_ENERGY_TARGETS
                else _local_day_bucket(now, "UTC")[1]
            )
            local_hour: float | None = None
            try:
                tz_name = (
                    self._idle_timezone(settings if isinstance(settings, Mapping) else {}, context)
                    if hasattr(self, "_idle_timezone")
                    else "UTC"
                )
                local_dt = normalize_utc(now, field="idle decay clock").astimezone(ZoneInfo(tz_name))
                local_hour = local_dt.hour + local_dt.minute / 60.0
            except Exception:
                local_hour = None

            hom_snapshot = None
            sleep_pressure = None
            body_clock = getattr(getattr(self, "service", None), "body_clock", None)
            if body_clock is not None:
                hom_enabled = True
                sleep_settings_fn = getattr(body_clock, "sleep_settings", None)
                if callable(sleep_settings_fn):
                    try:
                        life_cfg = sleep_settings_fn(context)
                        if isinstance(life_cfg, Mapping) and type(life_cfg.get("homeostasis_enabled")) is bool:
                            hom_enabled = life_cfg["homeostasis_enabled"]
                    except Exception:
                        pass
                if hom_enabled:
                    hom_fn = getattr(body_clock, "homeostasis", None)
                    if callable(hom_fn):
                        try:
                            hom_snapshot = hom_fn(context, now=now)
                        except Exception:
                            hom_snapshot = None
                    if hom_snapshot is not None and isinstance(
                        getattr(hom_snapshot, "borbely_sleep_pressure", None), (int, float)
                    ):
                        sleep_pressure = float(hom_snapshot.borbely_sleep_pressure)
                    else:
                        read_fn = getattr(body_clock, "read", None)
                        if callable(read_fn):
                            try:
                                sleep_doc = read_fn(context, now=now)
                                if isinstance(sleep_doc, Mapping) and isinstance(sleep_doc.get("sleep_pressure"), (int, float)):
                                    sleep_pressure = float(sleep_doc["sleep_pressure"])
                            except Exception:
                                sleep_pressure = None

            values = record.get("values") if isinstance(record, dict) else None
            updated = (
                apply_idle_homeostasis_decay(
                    values,
                    elapsed_minutes=elapsed_minutes,
                    local_period=period,
                    local_hour=local_hour,
                    homeostasis_snapshot=hom_snapshot,
                    sleep_pressure=sleep_pressure,
                )
                if isinstance(values, dict)
                else False
            )
            persisted = False
            with self.runtime.transaction() as connection:
                if updated:
                    persisted = self._persist_idle_decay_record(connection, context, record)
                self._save_idle_fingerprint(
                    connection, context,
                    revision=record.get("revision"),
                    settled_at=datetime.fromisoformat(record["updated_at"]) if isinstance(record.get("updated_at"), str) else now,
                    fingerprint=new_fingerprint,
                    env_fingerprint=env_fingerprint,
                )
            logger.info(
                "[CompanionV2] 空闲时段桶翻转采用确定性稳态回落（跳过 LLM） schedule=%s period=%s elapsed_min=%.1f decayed=%s persisted=%s",
                role_schedule_key(context)[:12], period, elapsed_minutes, updated, persisted,
            )
        except Exception:
            logger.debug("[CompanionV2] 空闲时段桶确定性回落降级", exc_info=True)

    def _event_is_trivial_phatic(self, candidate, event):
        try:
            source = self.app.messages._read_source(event.source, candidate, event.capability, self.tasks.now())
        except TaskError:
            return False
        return is_trivial_phatic_dialogue(source.payload)

    def _idle_skip_reason(self, context, settings, token, now):
        """Return ``idle_no_change`` when no dialogue, schedule, condition or body signal moved."""
        if self._read_state_stale(context) is not None:
            return None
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
                raw_text = str(material.payload)
                if raw_text.startswith(_REPORTED_USER_SPEECH_PREFIX):
                    raw_text = raw_text[len(_REPORTED_USER_SPEECH_PREFIX):]
                items.append({
                    "speaker": "user",
                    "at": "",
                    "text": raw_text,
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
        dialogue_limit = settings.get("maintenance_dialogue_limit", maintenance_context.DEFAULT_DIALOGUE_LIMIT)
        dialogue_chars = settings.get("maintenance_dialogue_max_chars", maintenance_context.DEFAULT_DIALOGUE_MAX_CHARS)
        recent_dialogue = (() if intervention else maintenance_context.recent_dialogue(
            self, context, now, start=dialogue_start, end=stamp(now),
            limit=dialogue_limit, max_chars=dialogue_chars,
        ))
        # Keep a small amount of recent role dialogue across maintenance rounds in
        # this same window, including post-turn intervention runs so active-chat
        # routine leases stay live instead of starving on intervention=True.
        recent_assistant_replies = (
            maintenance_context.recent_dialogue(
                self, context, now, start=stamp(now - timedelta(hours=2)), end=stamp(now),
                limit=max(0, min(6, dialogue_limit)),
                max_chars=max(0, min(1080, dialogue_chars)),
                kind="assistant",
            )
            if intervention
            else maintenance_context.recent_dialogue(
                self, context, now, start=stamp(now - timedelta(hours=2)), end=min(dialogue_start, stamp(now)),
                limit=max(0, min(6, dialogue_limit - len(recent_dialogue))),
                max_chars=max(0, min(1080, dialogue_chars - sum(len(item["text"]) for item in recent_dialogue))),
                kind="assistant",
            )
        )
        dialogue_source_refs = maintenance_context.dialogue_sources(
            self, (*recent_dialogue, *recent_assistant_replies),
        )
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
        recent_calendar = (
            calendar
            if calendar.get("state") == "unavailable"
            else self._calendar(context, now, start=now - SETTLED_ROUTINE_LOOKBACK)
        )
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
        window_reset = reset_boundary(self.runtime, context.scope)
        return {"context": context, "instruction": instruction, "request_id": request_id, "at": now,
            "revision": record["revision"] if record else 0, "record_hash": digest(record), "record": record,
            "previous": previous,
            "review_appointment": review,
            "settings": settings, "token": token, "sources": sources, "materials": materials,
            "calendar": calendar, "recent_calendar": recent_calendar,
            "activities": activities, "cycle_timeline": cycle_timeline,
            "today": self._today(settings, now, context),
            "mood_round": mood_round,
            "sleep_execution": self.service.body_clock.read(context, now=now, sleep_enabled=sleep_enabled),
            "sleep_profile": self.service.body_clock.profile(context, now=now, sleep_enabled=sleep_enabled),
            "sleep_schedule": sleep_schedule_summary(sleep_cfg),
            "simulation_history": maintenance_context.simulation_history(self.service, context, now),
            "recent_dialogue": recent_dialogue, "dialogue_start": dialogue_start,
            "dialogue_stale": None if intervention else self._read_dialogue_stale(context),
            "active_life_lease": active_life_lease,
            "recent_assistant_replies": recent_assistant_replies,
            "growth_refs": growth_refs, "skills_partial": skills_partial,
            "intervention": bool(intervention),
            "intervention_dialogue": intervention_dialogue,
            "intervention_dialogue_fingerprint": intervention_dialogue_fingerprint,
            "input_epoch": (expected_input_epoch if expected_input_epoch is not None
                            else self._input_epochs.get(context.key, 0)),
            "input_fingerprint": input_fingerprint,
            "reset_boundary": window_reset,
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
                dialogue = self._intervention_dialogue(spec.context, job["at"], validate_at=at)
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
            if ("recent_calendar" in job
                    and job["calendar"].get("state") != "unavailable"
                    and self._calendar(spec.context, job["at"], start=job["at"] - SETTLED_ROUTINE_LOOKBACK) != job["recent_calendar"]):
                raise TaskError("state_material_changed", "recent calendar changed during maintenance")
            sleep_cfg = self.service.body_clock.sleep_settings(spec.context)
            sleep_enabled = True if sleep_cfg is None else bool(sleep_cfg.get("sleep_enabled", False))
            if self.service.body_clock.read(spec.context, now=job["at"], sleep_enabled=sleep_enabled) != job["sleep_execution"]:
                raise TaskError("state_material_changed", "physical sleep changed in another window")
            if self._skills_changed(job, spec.context, at):
                raise TaskError("state_material_changed", "the role's skills changed during maintenance")
        return True

    async def run(self, context, instruction, request_id, *, intervention=False, expected_input_epoch=None,
                  combined_calendar_job=None, review_revision=None, manual=False):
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
            if self.foreground_busy(context) or (not manual and self._sleep_wake_at(context, now) is not None):
                return {"state": "deferred", "retry_at": review["retry_at"]}
        # Pre-flight foreground busy gate: defer periodic background state
        # maintenance BEFORE preparing/firing a 37k-char LLM call instead of
        # burning 26s of inference only to discard on state_foreground_busy.
        _SUBMIT_RACE_RETRY_CODES = frozenset({
            "state_material_changed",
            "state_changed",
            "state_inputs_changed",
        })
        max_submit_attempts = 2
        background_gate_checked = False
        for submit_attempt in range(max_submit_attempts):
            if not manual and not intervention and self.foreground_busy(context):
                retry_at = self.tasks.now() + timedelta(seconds=60)
                logger.info(
                    "[CompanionV2] 状态维护前置忙检跳过：前台会话活跃，延迟至 %s 再执行",
                    stamp(retry_at),
                )
                return {"state": "deferred", "reason": "state_foreground_busy", "retry_at": stamp(retry_at)}
            job = self.prepare(context, instruction, request_id, intervention=intervention,
                               expected_input_epoch=expected_input_epoch,
                               combined_calendar_job=combined_calendar_job)
            if review_revision is not None and job["review_appointment"]["revision"] != review_revision:
                return {"state": "skipped", "reason": "state_review_changed"}
            if not manual and not background_gate_checked:
                background_gate_checked = True
                gated = await self._maybe_skip_by_background_gate(context, job, request_id)
                if gated is not None:
                    return gated
            self.pending[key] = job
            try:
                require(self.tasks.submit(TaskSpec(key, context, KIND, digest(job), request_id,
                    job["at"], job["at"] + timedelta(seconds=STATE_BUDGET_SECONDS))))
            except TaskError as error:
                self.pending.pop(key, None)
                if error.code not in _SUBMIT_RACE_RETRY_CODES or (
                    intervention and error.code == "state_inputs_changed"
                ):
                    raise
                if submit_attempt + 1 < max_submit_attempts:
                    logger.info(
                        "[CompanionV2] 状态维护提交前检测到并发状态变化(%s)，重新快照重试一次",
                        error.code,
                    )
                    continue
                if manual or intervention:
                    raise
                retry_at = self.tasks.now() + timedelta(seconds=30)
                logger.info(
                    "[CompanionV2] 状态维护提交前状态仍在并发变化(%s)，已优雅顺延至 %s",
                    error.code,
                    stamp(retry_at),
                )
                return {"state": "deferred", "reason": error.code, "retry_at": stamp(retry_at)}
            break
        try:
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

    _PRESENCE_BREAK_CHARS = frozenset("，,、；;。！!？?·/|-~～ ")
    _PRESENCE_TRAILING_TRIM = "，,、；;：:·/|-~～ "
    _ONLINE_MODE_ALIASES = {
        "online": "online", "active": "online", "available": "online", "在线": "online",
        "away": "away", "idle": "away", "afk": "away", "离开": "away",
        "busy": "busy", "dnd": "busy", "do_not_disturb": "busy", "忙碌": "busy", "勿扰": "busy",
        "invisible": "invisible", "offline": "invisible", "hidden": "invisible", "隐身": "invisible", "离线": "invisible",
    }
    _CONDITION_KINDS = frozenset({"hunger", "health", "sleep", "busy", "mood", "cycle", "other"})
    _CYCLE_APPLICABILITY_ALIASES = {
        "applicable": "applicable",
        "not_applicable": "not_applicable",
        "not-applicable": "not_applicable",
        "na": "not_applicable",
        "n/a": "not_applicable",
        "none": "not_applicable",
        "unknown": "unknown",
    }

    @classmethod
    def _truncate_presence(cls, text: str, limit: int = 8) -> str:
        """Gently bound ``presence`` to ``limit`` characters along natural boundaries."""
        cleaned = " ".join(text.split()).strip()
        if len(cleaned) <= limit:
            return cleaned
        head = cleaned[:limit]
        # Prefer cutting before a clause/word separator in the latter half of the window.
        best_break = -1
        for idx in range(len(head) - 1, 2, -1):
            if head[idx] in cls._PRESENCE_BREAK_CHARS:
                best_break = idx
                break
        if best_break >= 3 and (cleaned[limit] not in cls._PRESENCE_BREAK_CHARS or head[best_break] != " "):
            candidate = head[:best_break].rstrip(cls._PRESENCE_TRAILING_TRIM)
            if len(candidate) >= 3:
                return candidate
        trimmed = head.rstrip(cls._PRESENCE_TRAILING_TRIM)
        return trimmed if trimmed else head

    @classmethod
    def _coerce_energy(cls, raw):
        if raw is None or type(raw) is bool:
            return raw
        if type(raw) is int:
            return max(0, min(100, raw))
        if type(raw) is float:
            if math.isfinite(raw):
                return max(0, min(100, int(round(raw))))
            return raw
        if type(raw) is str:
            text = raw.strip()
            if not text or text.lower() in ("null", "none"):
                return None
            if text.endswith("%"):
                text = text[:-1].strip()
            try:
                numeric = float(text)
            except ValueError:
                return raw
            if math.isfinite(numeric):
                return max(0, min(100, int(round(numeric))))
        return raw

    @classmethod
    def _coerce_condition_expires(cls, raw, *, at=None):
        if raw is None:
            return None
        if type(raw) is not str:
            return None
        text = raw.strip()
        if not text or text.lower() in ("null", "none"):
            return None
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo is None:
            tz = at.tzinfo if isinstance(at, datetime) and at.tzinfo is not None else timezone.utc
            parsed = parsed.replace(tzinfo=tz)
        try:
            return stamp(parsed)
        except (TypeError, ValueError):
            return None

    _PERIODIC_FAILURE_BACKOFF_MINUTES = (5, 15, 30, 60)

    @classmethod
    def _coerce_state_candidate(cls, data, *, previous_values=None, at=None, mood_round=None):
        """Leniently normalize minor LLM wire drift before strict ``validate_state()``.

        Strips unknown redundant keys, gently bounds ``presence`` / text slots,
        coerces numeric ``energy`` into ``0..100``, fills missing condition
        ``expires_at`` with ``None`` while dropping single malformed condition
        items, and falls back to previous values only for missing/malformed
        optional or recoverable slots. Returns the model-supplied fields that
        did not fall back, independently of whether their values changed.
        """
        prev = previous_values if isinstance(previous_values, Mapping) else None

        unknown_keys = sorted(key for key in data if key not in PERSONA_STATE_FIELDS)
        if unknown_keys:
            for key in unknown_keys:
                data.pop(key, None)
            logger.debug("[CompanionV2] 状态维护忽略未知附加键 keys=%s", unknown_keys)
        supplied = set(data)

        for field_name in REQUIRED_FIELDS:
            if field_name not in data and prev is not None and field_name in prev:
                data[field_name] = copy.deepcopy(prev[field_name])
                logger.debug("[CompanionV2] 状态维护缺失字段沿用旧值 field=%s", field_name)

        if "energy" in data:
            coerced_energy = cls._coerce_energy(data["energy"])
            if coerced_energy is None or (type(coerced_energy) is int and 0 <= coerced_energy <= 100):
                data["energy"] = coerced_energy
            else:
                supplied.discard("energy")
                if prev is not None and "energy" in prev:
                    logger.debug("[CompanionV2] 状态维护无效 energy 回退旧值 raw=%r", data["energy"])
                    data["energy"] = prev["energy"]

        if "presence" in data and type(data["presence"]) is str:
            raw_presence = data["presence"]
            bounded_presence = cls._truncate_presence(raw_presence, limit=8)
            if bounded_presence != raw_presence:
                logger.debug("[CompanionV2] 状态维护温和截断 presence original_len=%d new_len=%d",
                             len(raw_presence), len(bounded_presence))
            data["presence"] = bounded_presence

        for text_field in ("hunger", "health", "sleep", "busy", "location"):
            if text_field not in data or data[text_field] is None:
                continue
            val = data[text_field]
            if type(val) is str:
                if len(val) > 256:
                    data[text_field] = val.strip()[:256]
                    logger.debug("[CompanionV2] 状态维护温和截断超长文本 field=%s original_len=%d",
                                 text_field, len(val))
            else:
                supplied.discard(text_field)
                if prev is not None and text_field in prev:
                    logger.debug("[CompanionV2] 状态维护非文本字段回退旧值 field=%s", text_field)
                    data[text_field] = copy.deepcopy(prev[text_field])

        if "online_mode" in data and data["online_mode"] is not None:
            raw_mode = data["online_mode"]
            if type(raw_mode) is str:
                cleaned_mode = raw_mode.strip().lower().replace("-", "_").replace(" ", "_")
                if not cleaned_mode or cleaned_mode in ("null", "none"):
                    data["online_mode"] = None
                else:
                    mapped_mode = cls._ONLINE_MODE_ALIASES.get(cleaned_mode) or cls._ONLINE_MODE_ALIASES.get(raw_mode.strip())
                    if mapped_mode in ONLINE_MODES:
                        data["online_mode"] = mapped_mode
                    else:
                        supplied.discard("online_mode")
                        logger.debug("[CompanionV2] 状态维护忽略未知 online_mode=%r", raw_mode)
                        data["online_mode"] = prev.get("online_mode") if prev is not None else None
            else:
                supplied.discard("online_mode")
                data["online_mode"] = prev.get("online_mode") if prev is not None else None

        if "cycle" in data and data["cycle"] is not None:
            raw_cycle = data["cycle"]
            if type(raw_cycle) is str and len(raw_cycle) > 256:
                data["cycle"] = raw_cycle.strip()[:256]
            elif type(raw_cycle) is dict:
                coerced_cycle = {}
                raw_app = raw_cycle.get("applicability")
                if type(raw_app) is str:
                    app_key = raw_app.strip().lower().replace(" ", "_")
                    coerced_cycle["applicability"] = cls._CYCLE_APPLICABILITY_ALIASES.get(app_key, app_key)
                else:
                    coerced_cycle["applicability"] = raw_app
                desc = raw_cycle.get("description")
                if type(desc) is str and len(desc) > 256:
                    desc = desc.strip()[:256]
                coerced_cycle["description"] = desc if (desc is None or type(desc) is str) else None
                if "feeling" in raw_cycle and raw_cycle["feeling"] is not None:
                    try:
                        cycle_feelings.validate_feeling(raw_cycle["feeling"])
                        coerced_cycle["feeling"] = raw_cycle["feeling"]
                    except TaskError:
                        logger.debug("[CompanionV2] 状态维护丢弃畸形 cycle.feeling")
                try:
                    cycle.validate_assertion(coerced_cycle)
                    data["cycle"] = coerced_cycle
                except TaskError:
                    supplied.discard("cycle")
                    if prev is not None and "cycle" in prev:
                        logger.debug("[CompanionV2] 状态维护畸形 cycle 回退旧值")
                        data["cycle"] = copy.deepcopy(prev["cycle"])
                    else:
                        data["cycle"] = coerced_cycle

        if "conditions" in data:
            raw_conditions = data["conditions"]
            if raw_conditions is None:
                data["conditions"] = []
            elif type(raw_conditions) is list:
                cleaned_conditions = []
                dropped = 0
                for item in raw_conditions:
                    if type(item) is not dict:
                        dropped += 1
                        continue
                    text = item.get("text")
                    if type(text) is not str or not text.strip():
                        dropped += 1
                        continue
                    text = text.strip()
                    if len(text) > 512:
                        text = text[:512]
                    raw_kind = item.get("kind")
                    kind = (
                        raw_kind.strip().lower()
                        if type(raw_kind) is str and raw_kind.strip().lower() in cls._CONDITION_KINDS
                        else "other"
                    )
                    expires_at = cls._coerce_condition_expires(item.get("expires_at"), at=at)
                    cleaned_conditions.append({"kind": kind, "text": text, "expires_at": expires_at})
                    if len(cleaned_conditions) >= 16:
                        break
                if dropped:
                    logger.debug("[CompanionV2] 状态维护剔除 %d 条畸形临时状态条件", dropped)
                if raw_conditions and not cleaned_conditions:
                    supplied.discard("conditions")
                    if prev is not None and isinstance(prev.get("conditions"), list):
                        cleaned_conditions = copy.deepcopy(prev["conditions"])
                data["conditions"] = cleaned_conditions
            else:
                supplied.discard("conditions")
                if prev is not None and isinstance(prev.get("conditions"), list):
                    logger.debug("[CompanionV2] 状态维护非列表 conditions 回退旧值")
                    data["conditions"] = copy.deepcopy(prev["conditions"])

        if data.get("mood") is not None:
            data["mood"] = cls._coerce_mood(
                data["mood"], previous_mood=prev.get("mood") if prev is not None else None,
                mood_round=mood_round, supplied=supplied,
            )
        return supplied

    _RETAIN_MOOD_DESCRIPTION_MAX_AGE = timedelta(hours=2)

    @classmethod
    def _coerce_mood_axis(cls, raw, fallback: int | None) -> int | None:
        if type(raw) is int:
            val = raw
        elif type(raw) is float and math.isfinite(raw):
            val = int(round(raw))
        elif type(raw) is str:
            cleaned = raw.strip()
            try:
                parsed = float(cleaned)
                val = int(round(parsed)) if math.isfinite(parsed) else fallback
            except ValueError:
                val = fallback
        else:
            val = fallback
        return None if val is None else max(mood.MINIMUM, min(mood.MAXIMUM, val))

    @classmethod
    def _coerce_mood(cls, raw_mood, *, previous_mood=None, mood_round=None, supplied=None):
        """Resiliently clean model-authored mood while preserving fresh descriptions."""
        if raw_mood is None:
            return None
        prev_dict = previous_mood if type(previous_mood) is dict else None
        gate = mood_round.get("gate") if isinstance(mood_round, Mapping) else None

        if type(raw_mood) is str:
            cleaned = raw_mood.strip()
            if not cleaned:
                if supplied is not None:
                    supplied.discard("mood")
                return None
            if len(cleaned) > 256:
                cleaned = cleaned[:256]
            if gate == "hold" and prev_dict is not None:
                try:
                    base_prev = mood.validate(prev_dict)
                    if type(base_prev) is dict:
                        return {**base_prev, "description": cleaned}
                except TaskError:
                    pass
            return cleaned

        if type(raw_mood) is not dict:
            if supplied is not None:
                supplied.discard("mood")
            return raw_mood

        allowed_keys = set(mood.KEYS)
        unknown_keys = sorted(key for key in raw_mood if key not in allowed_keys)
        if unknown_keys:
            logger.debug("[CompanionV2] 状态维护忽略 mood 未知键 keys=%s", unknown_keys)

        round_baseline = (
            mood_round.get("baseline")
            if isinstance(mood_round, Mapping) and type(mood_round.get("baseline")) is int
            else None
        )
        fallback_baseline = (
            prev_dict["baseline"]
            if prev_dict is not None and type(prev_dict.get("baseline")) is int
            else (round_baseline if round_baseline is not None else mood.DEFAULT_BASELINE)
        )
        fallback_baseline = max(mood.MINIMUM, min(mood.MAXIMUM, int(fallback_baseline)))

        model_baseline = cls._coerce_mood_axis(raw_mood.get("baseline"), None)
        authored = model_baseline is not None
        baseline = model_baseline if authored else fallback_baseline

        result = {"baseline": baseline}
        round_ref = (
            mood_round.get("reference")
            if isinstance(mood_round, Mapping) and isinstance(mood_round.get("reference"), Mapping)
            else None
        )
        for axis_name in mood.AXES:
            default_axis = int(round(mood.resting_target(axis_name, baseline)))
            if prev_dict is not None and type(prev_dict.get(axis_name)) is int:
                fallback_axis = prev_dict[axis_name]
            elif round_ref is not None and axis_name in round_ref:
                fallback_axis = cls._coerce_mood_axis(round_ref[axis_name], default_axis)
            else:
                fallback_axis = default_axis
            model_axis = cls._coerce_mood_axis(raw_mood.get(axis_name), None)
            if model_axis is not None:
                authored = True
                result[axis_name] = model_axis
            else:
                result[axis_name] = max(mood.MINIMUM, min(mood.MAXIMUM, int(fallback_axis)))

        prev_intensity = (
            prev_dict.get("intensity")
            if prev_dict is not None and prev_dict.get("intensity") in (*mood.INTENSITIES, None)
            else None
        )
        if "intensity" not in raw_mood:
            intensity = prev_intensity
        else:
            raw_int = raw_mood.get("intensity")
            if raw_int is None:
                intensity = None
            elif type(raw_int) is str:
                norm_int = raw_int.strip().lower()
                if norm_int in mood.INTENSITIES:
                    authored = True
                    intensity = norm_int
                elif norm_int in ("", "none", "null"):
                    intensity = None
                else:
                    intensity = prev_intensity
            else:
                intensity = prev_intensity
        result["intensity"] = intensity

        raw_desc = raw_mood.get("description")
        description = raw_desc.strip()[:256] if type(raw_desc) is str else None
        result["description"] = description or None
        if supplied is not None and not (authored or description or
                                         ("description" in raw_mood and raw_desc is None)):
            supplied.discard("mood")
        return result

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
        """Isolate a malformed mood field so it cannot discard the rest of a valid round.

        Never carries forward a stale ``description`` once the previous mood is
        older than 2 hours or crosses a local time-of-day bucket.
        """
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
                retained = mood.validate(previous_value)
            except TaskError:
                data["mood"] = None
                return error
            stale_prev = False
            if record is not None and retained is not None:
                prev_stamp = (
                    (record.get("mood_dynamics") or {}).get("updated_at")
                    if isinstance(record.get("mood_dynamics"), Mapping)
                    else None
                ) or record.get("updated_at")
                prev_at = None
                if isinstance(prev_stamp, str) and prev_stamp.strip():
                    try:
                        prev_at = datetime.fromisoformat(prev_stamp)
                        if prev_at.tzinfo is None and job["at"].tzinfo is not None:
                            prev_at = prev_at.replace(tzinfo=job["at"].tzinfo)
                    except ValueError:
                        prev_at = None
                if prev_at is not None:
                    tz_name = self._idle_timezone(job["settings"], job.get("context"))
                    age = job["at"] - prev_at
                    if (age > self._RETAIN_MOOD_DESCRIPTION_MAX_AGE
                            or _local_day_bucket(prev_at, tz_name) != _local_day_bucket(job["at"], tz_name)):
                        stale_prev = True
            if stale_prev:
                if type(retained) is dict:
                    retained = {**retained, "description": None}
                else:
                    retained = None
            data["mood"] = retained
            return error
        return None

    def _validate_state_candidate(self, job, data):
        from .service import validate_state

        record = job.get("record")
        previous_values = record.get("values") if isinstance(record, Mapping) else None
        supplied = self._coerce_state_candidate(data, previous_values=previous_values,
                                                at=job["at"], mood_round=job.get("mood_round"))
        # Explicit null is valid even for optional enums whose nulls are elided.
        supplied_nulls = {field for field in supplied if data[field] is None}
        self._sanitize_status_levels(data)
        mood_error = self._retain_previous_mood(job, data)
        if mood_error is not None:
            supplied.discard("mood")
        validated = validate_state(data, job["at"])
        if not supplied.intersection(validated.keys() | supplied_nulls):
            raise TaskError("role_state_contract", "provide at least one valid state field")
        return mood_error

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

    # Ask providers for the full state without tightening the tolerant SAP repair hint.
    _STATE_RESPONSE_SCHEMA = {
        "type": "object",
        "required": sorted(REQUIRED_FIELDS),
        "additionalProperties": False,
        "properties": {
            **_STATE_OUTPUT_SCHEMA_HINT["properties"],
            **{field: {"type": ["string", "null"], "maxLength": 8 if field == "presence" else 256}
               for field in ("hunger", "health", "sleep", "busy", "location", "presence")},
            **{field: {"type": ["string", "null"], "enum": [*sorted(values), None]}
               for field, values in {**STATUS_LEVELS, **LOCATION_ENUMS, "online_mode": ONLINE_MODES}.items()},
            "mood": {"anyOf": [
                {"type": "object", "required": ["baseline", *mood.AXES, "intensity"],
                 "additionalProperties": False, "properties": {
                    **{axis: {"type": "integer", "minimum": mood.MINIMUM, "maximum": mood.MAXIMUM}
                       for axis in ("baseline", *mood.AXES)},
                    "intensity": {"type": ["string", "null"], "enum": [*mood.INTENSITIES, None]},
                    "description": {"type": ["string", "null"], "minLength": 1, "maxLength": 256},
                }},
                {"type": "string", "maxLength": 256}, {"type": "null"},
            ]},
            "cycle": {"anyOf": [
                {"type": "object", "required": ["applicability", "description"],
                 "additionalProperties": False, "properties": {
                    "applicability": {"type": "string", "enum": list(cycle.APPLICABILITY)},
                    "description": {"type": ["string", "null"], "maxLength": 256},
                    "feeling": {"anyOf": [
                        {"type": "object", "required": ["episode_id", "trend"],
                         "additionalProperties": False, "properties": {
                            "episode_id": {"type": ["string", "null"], "minLength": 1, "maxLength": 128},
                            "trend": {"type": "string", "enum": list(cycle_feelings.TRENDS)},
                        }},
                        {"type": "null"},
                    ]},
                }},
                {"type": "string", "maxLength": 256}, {"type": "null"},
            ]},
            "conditions": {
                "type": "array", "maxItems": 16,
                "items": {
                    "type": "object", "required": ["kind", "text", "expires_at"],
                    "additionalProperties": False,
                    "properties": {
                        "kind": {"type": "string", "enum": sorted(_CONDITION_KINDS)},
                        "text": {"type": "string", "minLength": 1, "maxLength": 512},
                        "expires_at": {"type": ["string", "null"]},
                    },
                },
            },
            "review_after_minutes": {"type": ["integer", "null"], "minimum": 1,
                                     "maximum": review_appointment.MAX_MINUTES},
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
        from companion_v2.role_work.life.timezone_policy import (
            resolve_role_timezone_policy,
            sleep_receipt_plausible_for_wake,
        )
        tz_policy = resolve_role_timezone_policy(
            self.runtime, context, planning_timezone=job["settings"].get("planning_timezone"))
        sleep_execution = job["sleep_execution"]
        if (isinstance(sleep_execution, dict)
                and sleep_execution.get("state") not in ("sleeping", "interrupted")
                and sleep_execution.get("has_sleep_history") is False):
            sleep_execution = None
        elif (isinstance(sleep_execution, dict)
                and not sleep_receipt_plausible_for_wake(self.runtime, context, sleep_execution, policy=tz_policy)):
            sleep_execution = None
        previous = _compact_previous_simulation(job["previous"])
        maintenance_settings = _maintenance_settings(
            job["settings"], has_cycle_timeline=isinstance(job["cycle_timeline"], dict),
        )
        current_cycle_timeline = _compact_current_cycle_timeline(
            job["cycle_timeline"], settings=maintenance_settings,
        )
        combined_cal = job.get("combined_calendar_job")
        combined_extra_materials = ()
        combined_extra_instruction = ""
        if combined_cal is not None:
            from companion_v2.role_work.combined_intervention import (
                COMBINED_INTERVENTION_INSTRUCTION,
                apply_combined_calendar_changes,
                combined_calendar_material,
                combined_intervention_schema, parse_combined_intervention_output,
                record_combined_calendar_result,
            )
            combined_extra_materials = (combined_calendar_material(combined_cal),)
            combined_extra_instruction = COMBINED_INTERVENTION_INSTRUCTION
        overrides = self.system_prompts.overrides(context)
        cycle_phase_hint, cycle_unknown_phase = _cycle_round_context(
            job["cycle_timeline"], enabled=job["settings"]["cycle_enabled"],
            default_guidance="state_cycle" not in overrides,
        )
        schedule_source = job.get("recent_calendar") or job["calendar"]
        lease_reply_candidates = list(job.get("recent_assistant_replies") or ())
        turn_source = (
            job.get("intervention_dialogue")
            if job.get("intervention")
            else job.get("recent_dialogue")
        ) or ()
        for item in turn_source:
            if isinstance(item, Mapping) and item.get("speaker") == "assistant":
                lease_reply_candidates.append(item)
        if not lease_reply_candidates:
            try:
                lease_reply_candidates.extend(
                    read_recent_self_utterances(self.runtime, context, now=job["at"], limit=6)
                )
            except Exception:
                pass
        mid_chat_routine_lease = infer_mid_chat_routine_lease(
            lease_reply_candidates,
            now=job["at"],
            existing_lease=job.get("active_life_lease"),
        )
        effective_life_lease = job.get("active_life_lease") or mid_chat_routine_lease
        settled_routine_receipts = build_settled_routine_receipts(
            schedule_source,
            at=job["at"],
            timezone_name=tz_policy.effective_role_timezone,
            sleep_execution=sleep_execution,
            activities=job["activities"],
            active_life_lease=effective_life_lease,
        )
        raw_today = job.get("today")
        if isinstance(raw_today, Mapping):
            today_static = {
                k: v for k, v in raw_today.items()
                if k not in ("local_time", "period")
            }
            today_volatile_clock = {
                k: raw_today[k] for k in ("local_time", "period")
                if k in raw_today
            }
        else:
            today_static = raw_today
            today_volatile_clock = {}
        now_schedule = {
            **_schedule_at(schedule_source, job["at"], tz_policy.effective_role_timezone),
            "timezone": tz_policy.effective_role_timezone,
            "timezone_mode": tz_policy.effective_mode,
            "is_cross_timezone": tz_policy.is_cross_timezone,
            **today_volatile_clock,
        }
        state_age_minutes = _compute_state_age_minutes(job["previous"], at=job["at"])
        clock_source_turns = (
            (*job["recent_assistant_replies"], *job["intervention_dialogue"])
            if job.get("intervention")
            else (*job["recent_dialogue"], *job["recent_assistant_replies"])
        )
        recent_turn_clock = _build_recent_turn_clock(
            clock_source_turns,
            at=job["at"],
            timezone_name=tz_policy.effective_role_timezone,
            limit=4,
        )
        active_chat_window = _build_active_chat_window(
            clock_source_turns,
            at=job["at"],
            timezone_name=tz_policy.effective_role_timezone,
        )
        # Order top-level keys from static/daily-stable prefix to volatile
        # per-round tail so consecutive rounds share a byte-identical KV prefix.
        basis_document = {
            "today": today_static,
            "timezone_mode": tz_policy.effective_mode,
            "effective_timezone": tz_policy.effective_role_timezone,
            "is_cross_timezone": tz_policy.is_cross_timezone,
            "settings": maintenance_settings,
            "sleep_profile": job["sleep_profile"],
            "sleep_schedule": job.get("sleep_schedule"),
            "cycle_timeline": current_cycle_timeline,
            **({"cycle_phase_hint": cycle_phase_hint, "cycle_unknown_phase": cycle_unknown_phase}
               if job["settings"]["cycle_enabled"] else {}),
            "calendar_plans": job["calendar"],
            "skills_context": {
                "available": bool(job["growth_refs"]),
                "partial": bool(job["skills_partial"]),
            },
            "actual_activity_records": job["activities"],
            "settled_routine_receipts": settled_routine_receipts,
            "sleep_execution": sleep_execution,
            "simulation_history": job["simulation_history"],
            "review_due_at": job["review_appointment"]["due_at"],
            "review_due": review_appointment.is_due(job["review_appointment"], job["at"]),
            "at": job["at"],
            "now_schedule": now_schedule,
            "previous_simulation": previous,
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
            **({"state_age_minutes": state_age_minutes} if state_age_minutes is not None else {}),
            **({"recent_turn_clock": recent_turn_clock} if recent_turn_clock else {}),
            **({"active_chat_window": active_chat_window} if active_chat_window else {}),
            **({"active_life_lease": job["active_life_lease"]} if job.get("active_life_lease") else {}),
            **({"mid_chat_routine_lease": mid_chat_routine_lease} if mid_chat_routine_lease else {}),
            **({"dialogue_refresh_reason": "stale_by_dialogue"} if job.get("dialogue_stale") else {}),
            **({"dialogue_state_delta": job["dialogue_stale"]["state_delta"]}
               if isinstance(job.get("dialogue_stale"), dict) and job["dialogue_stale"].get("state_delta") else {}),
            "recent_dialogue": job["recent_dialogue"],
            "recent_assistant_replies": [
                {"at": item["at"], "text": item["text"]} for item in job["recent_assistant_replies"]
            ],
        }
        # Emit intervention_dialogue once (as its dedicated conversation material) instead of
        # duplicating the entire array inside maintenance_basis.
        materials = (PromptMaterial("role.state", "maintenance_basis", encode_prompt_ordered(basis_document)),) + (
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
        round_guidance = _round_user_instruction(
            job,
            mood_round,
            post_wake_effect=pending_post_wake,
            tz_policy=tz_policy,
            mid_chat_routine_lease=mid_chat_routine_lease,
        )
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
            response_schema_json=encode(
                self._STATE_RESPONSE_SCHEMA if combined_cal is None
                else combined_intervention_schema(self._STATE_RESPONSE_SCHEMA)
            ),
            user_instruction=full_user_instruction,
            role_guard_instruction=job["instruction"])
        from companion_v2.role_work.background_prefix import PrefixChannel, apply_background_zone_prefix
        request = apply_background_zone_prefix(
            request,
            channel=PrefixChannel.STATE_MAINTENANCE,
            role_instruction=job["instruction"],
        )
        logger.debug("[CompanionV2][开发者追踪] 状态维护提示词 task=%s instruction=%r role_instruction=%r materials=%r",
                     run.task.task_id, request.instruction, request.role_instruction,
                     tuple(material.payload for material in request.context.materials))
        if not job.get("manual") and not job.get("intervention") and self.foreground_busy(context):
            raise TaskError(
                "state_foreground_busy",
                "defer state maintenance before LLM call while foreground conversation is active",
            )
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
                after_minutes = review_appointment.minutes(data.pop("review_after_minutes", None))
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
                try:
                    attempt_mood_error = self._validate_state_candidate(job, candidate)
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
                    raise TaskError("state_foreground_active", "defer state changes while an original reply is using them")

            result, (data, after_minutes, mood_error) = await self.gateway.generate_with_validation_retry(
                run,
                request,
                _validate_state_attempt,
                max_validation_retries=MAX_BACKGROUND_VALIDATION_RETRIES,
                before_retry=_before_state_retry,
            )
            logger.debug("[CompanionV2][开发者追踪] 状态维护正文解析 task=%s data=%r",
                         run.task.task_id, data)
        try:
            with self.runtime.transaction() as connection:
                run.validate()
                if self.foreground_busy(context):
                    raise TaskError("state_foreground_active", "defer state changes while an original reply is using them")
                if combined_cal is not None:
                    mood_error = self._validate_state_candidate(job, data)
                run.begin_effect()
                if pending_post_wake is not None:
                    data = self._apply_post_wake_energy_in_txn(
                        connection, context, data, pending_post_wake, at=job["at"],
                    )
                receipt = self.service.write(context, data=data, expected_revision=job["revision"],
                    operation_key=run.task.task_id, sources=job["sources"], projected_inputs=True,
                    mood_interest=(mood_round["interest"] if mood_round["gate"] == "open" and mood_error is None
                                   else None),
                    preserve_mood_dynamics=mood_error is not None)
                if not job.get("intervention"):
                    maintenance_context.settle_dialogue(self, context, job["at"])
                idle_env_fp = self._idle_env_fingerprint(
                    context, job["settings"], job["token"], job["at"],
                    calendar=job["calendar"], activities=job["activities"],
                    sleep_execution=job["sleep_execution"],
                    cycle_timeline=job["cycle_timeline"], growth_refs=job["growth_refs"],
                    active_life_lease=job.get("active_life_lease"))
                idle_fp = digest({
                    "env_fingerprint": idle_env_fp,
                    "local_day_bucket": _local_day_bucket(job["at"], self._idle_timezone(job["settings"], context)),
                })
                committed_revision = receipt.get("revision") if isinstance(receipt, dict) else None
                if type(committed_revision) is not int:
                    committed_revision = job["revision"] + 1
                self._save_idle_fingerprint(connection, context, revision=committed_revision,
                                            settled_at=job["at"], fingerprint=idle_fp,
                                            env_fingerprint=idle_env_fp)
                self._clear_dialogue_stale(connection, context, through=job["at"])
                self._clear_state_stale(connection, context, through=job["at"])
                review = job["review_appointment"]
                review_appointment.settle(self.runtime, connection, role_schedule_key(context), review,
                    after_minutes=after_minutes, due=review_appointment.is_due(review, job["at"]),
                    at=self.tasks.now())
                if combined_cal is not None:
                    apply_combined_calendar_changes(
                        self.app, context, combined_cal, calendar_items, task_id=run.task.task_id)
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
            self._emit_role_state_changed(
                context,
                revision=committed_revision,
                data=data,
                receipt=receipt,
                source="state_maintenance",
            )
            if combined_cal is not None and calendar_items:
                await self._emit_schedule_changed_async(
                    context,
                    action="calendar.plan.intervention",
                    source="state_maintenance.combined",
                    extra={"mode": "intervention", "saved": len(calendar_items)},
                )
            return TaskResult("succeeded", effect="committed", result_ref=digest(receipt),
                receipt_ref=receipt["operation_id"], operation_id=receipt["operation_id"])
        except BaseException as error:
            if isinstance(error, TaskError) and error.code == "role_mood_contract":
                logger.warning("[CompanionV2] 状态维护情绪字段校验失败 task=%s detail=%s",
                               run.task.task_id, str(error))
            logger.debug("[CompanionV2][开发者追踪] 状态维护处理失败 task=%s error_type=%s",
                         run.task.task_id, type(error).__name__, exc_info=True)
            if run.task.task_id not in self.committed:
                self.gateway.ledger.discard(result.call_id)
            raise

    def _extension_event_channel(self):
        emitter = (
            getattr(self.app, "emit_extension_event", None)
            or getattr(self.runtime, "emit_extension_event", None)
        )
        if not callable(emitter):
            return None
        has_subs = (
            getattr(self.app, "has_extension_subscribers", None)
            or getattr(self.runtime, "has_extension_subscribers", None)
        )
        if callable(has_subs) and not has_subs("role.state_changed"):
            return None
        return emitter

    def _emit_role_state_changed(
        self,
        context,
        *,
        revision,
        data,
        receipt=None,
        source="state_maintenance",
    ):
        emitter = self._extension_event_channel()
        if emitter is None:
            return
        try:
            from .snapshot_projection import build_role_state_changed_payload

            payload = build_role_state_changed_payload(
                context,
                revision=revision,
                data=data,
                receipt=receipt,
                updated_at=(receipt.get("updated_at") if isinstance(receipt, dict) else None) or stamp(self.tasks.now()),
                action="state.maintain",
                source=source,
            )
            emitter("role.state_changed", payload)
        except Exception:
            pass

    async def _emit_schedule_changed_async(
        self,
        context,
        *,
        action="calendar.plan.intervention",
        source="state_maintenance.combined",
        extra=None,
    ):
        emitter = self._extension_event_channel()
        if emitter is None:
            return
        try:
            from .snapshot_projection import build_schedule_changed_payload

            payload = await asyncio.to_thread(
                build_schedule_changed_payload,
                self.app,
                self.runtime,
                context,
                now=self.tasks.now(),
                action=action,
                source=source,
                extra=extra,
            )
            emitter("role.state_changed", payload)
        except Exception:
            pass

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

    def collect_reaped_workers(self):
        """Reap completed background workers on the owning event loop."""
        pending = self.__dict__.setdefault("_pending_reaped", [])
        updates = list(pending)
        pending.clear()
        def record(key, result, *, failed):
            schedule_ref = self.worker_schedules.pop(key, None)
            if isinstance(schedule_ref, tuple) and len(schedule_ref) >= 2:
                schedule_key, expected_revision = schedule_ref[0], schedule_ref[1]
            else:
                schedule_key, expected_revision = schedule_ref, None
            if failed and isinstance(result, dict):
                result = {**result, "retryable": True}
            self.results[key] = result
            if schedule_key is not None:
                periodic = not isinstance(schedule_ref, tuple) or len(schedule_ref) < 3 or schedule_ref[2]
                review_revision = (
                    schedule_ref[3]
                    if isinstance(schedule_ref, tuple) and len(schedule_ref) >= 4
                    else None
                )
                updates.append((
                    schedule_key,
                    encode(self.results[key]),
                    failed and periodic,
                    expected_revision,
                    failed,
                    review_revision,
                ))

        def on_result(key, _, result):
            record(key, result, failed=isinstance(result, dict) and result.get("state") == "failed")

        def on_error(key, _, error):
            record(key, {"state": "failed", "code": getattr(error, "code", "state_worker_failed")}, failed=True)

        try:
            reap_done_workers(self.workers, on_result=on_result, on_error=on_error, log=logger,
                              label="state_maintenance")
        except BaseException:
            self.requeue_reaped_workers(updates)
            raise
        finally:
            for key in tuple(self.worker_schedules):
                if key not in self.workers:
                    self.worker_schedules.pop(key, None)
        return tuple(updates)

    def requeue_reaped_workers(self, updates):
        """Restore unpersisted reaped updates so a transient lock or abort never drops them."""
        if not updates:
            return
        pending = self.__dict__.setdefault("_pending_reaped", [])
        pending[:0] = list(updates)

    def persist_reaped_workers(self, updates):
        """Persist reaped worker results, pulling transient failures forward by 5 minutes.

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
                if len(item) >= 6:
                    schedule_key, encoded_result, failed, expected_revision, worker_failed, review_revision = item[:6]
                elif len(item) >= 4:
                    schedule_key, encoded_result, failed, expected_revision = item[:4]
                    worker_failed, review_revision = failed, None
                else:
                    schedule_key, encoded_result, failed = item
                    expected_revision = None
                    worker_failed, review_revision = failed, None
                parsed_payload = None
                failure_code_val = ""
                if failed or worker_failed:
                    try:
                        parsed = json.loads(encoded_result)
                        if isinstance(parsed, dict):
                            parsed_payload = parsed
                            if isinstance(parsed.get("code"), str):
                                failure_code_val = parsed["code"]
                    except (TypeError, ValueError):
                        failure_code_val = ""
                else:
                    self._config_backoff.record_success(schedule_key)
                    self._periodic_failure_counts.pop(schedule_key, None)
                if worker_failed and review_revision is not None:
                    outcome_info = review_appointment.record_failure(
                        self.runtime,
                        connection,
                        schedule_key,
                        review_revision,
                        code=failure_code_val,
                        at=now,
                    )
                    if isinstance(outcome_info, dict):
                        if outcome_info.get("action") == "settled":
                            logger.warning(
                                "[CompanionV2] 状态复查预约连续 %d 次同原因契约失败已自动结案转入常规周期 "
                                "schedule=%s code=%s",
                                outcome_info.get("same_code_failures", 0),
                                schedule_key[:12],
                                failure_code_val or "unknown",
                            )
                        elif outcome_info.get("action") == "backoff":
                            logger.info(
                                "[CompanionV2] 状态复查预约失败已指数退避 schedule=%s code=%s "
                                "failures=%d delay_minutes=%d",
                                schedule_key[:12],
                                failure_code_val or "unknown",
                                outcome_info.get("failures", 0),
                                outcome_info.get("delay_minutes", 0),
                            )
                permanent_config_err = failed and is_permanent_model_config_error(
                    parsed_payload if parsed_payload is not None else failure_code_val
                )
                periodic_backoff_count = 0
                if permanent_config_err:
                    self._periodic_failure_counts.pop(schedule_key, None)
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
                elif failed:
                    periodic_backoff_count = self._periodic_failure_counts.get(schedule_key, 0) + 1
                    self._periodic_failure_counts[schedule_key] = periodic_backoff_count
                    delay_minutes = self._PERIODIC_FAILURE_BACKOFF_MINUTES[
                        min(periodic_backoff_count - 1, len(self._PERIODIC_FAILURE_BACKOFF_MINUTES) - 1)
                    ]
                    retry_at = stamp(now + timedelta(minutes=delay_minutes))
                else:
                    retry_at = stamp(now + timedelta(minutes=5))
                if expected_revision is not None:
                    if permanent_config_err:
                        connection.execute(
                            """UPDATE role_state_schedules
                            SET result_json = ?,
                                next_at = CASE WHEN next_at < ? THEN ? ELSE next_at END
                            WHERE context_key = ? AND revision = ?""",
                            (encoded_result, retry_at, retry_at, schedule_key, expected_revision))
                    elif failed:
                        if periodic_backoff_count >= 2:
                            connection.execute(
                                """UPDATE role_state_schedules
                                SET result_json = ?,
                                    next_at = ?
                                WHERE context_key = ? AND revision = ?""",
                                (encoded_result, retry_at, schedule_key, expected_revision))
                        else:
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
                elif failed:
                    if periodic_backoff_count >= 2:
                        connection.execute(
                            """UPDATE role_state_schedules
                            SET result_json = ?,
                                next_at = ?
                            WHERE context_key = ?""",
                            (encoded_result, retry_at, schedule_key))
                    else:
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
            context = self._restore_schedule_context(row)
            if context is None:
                continue
            active_binding = self._current_role_binding(context)
            if active_binding is None:
                self._record_preflight(row, context, state="waiting", code="state_role_context_unavailable",
                                       stage="binding")
                continue
            context, instruction, guard = active_binding
            if self._budget_checks.get(context.key, self.tasks.now()) > self.tasks.now():
                continue
            stage = "schedule_refresh"
            try:
                self.bind(context, instruction, guard=guard)
                row = self._read_scheduled_cycle(context)
                if row is None:
                    continue
                context = self._restore_schedule_context(row)
                if context is None:
                    continue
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
                manual_queued = self._is_manual_queued(row)
                deferred_until = None
                if not manual_queued:
                    deferred_until = self._sleep_wake_at(context, now)
                if deferred_until is None and not manual_queued:
                    deferred_until = self._life_lease_defer_until(context, now)
                if deferred_until is None and not manual_queued:
                    deferred_until = self._dialogue_debounce_until(context, now)
                if deferred_until is not None:
                    if periodic:
                        self._defer_periodic(row, deferred_until)
                    continue
                context, instruction, guard = self._conversation_anchor((context, instruction, guard), now)
                self._clear_preflight(context)
                idle_reason = (
                    self._idle_skip_reason(context, settings, token, now)
                    if (review is None and not manual_queued)
                    else None
                )
                if idle_reason is not None:
                    skipped = {"state": "skipped", "reason": idle_reason, "checked_at": stamp(now)}
                    next_due = self._next_periodic_due(context, settings["maintenance_minutes"], now)
                    with self.runtime.transaction() as connection:
                        connection.execute("""UPDATE role_state_schedules
                            SET next_at = ?, result_json = ?
                            WHERE context_key = ? AND next_at = ? AND revision = ? AND enabled = 1""",
                            (stamp(next_due),
                             encode(skipped), row["context_key"], row["next_at"], row["revision"]))
                    self._periodic_failure_counts.pop(row["context_key"], None)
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
            except TaskError as error:
                if is_supervisor_fencing_error(error):
                    raise
                self._record_preflight(row, context, state="blocked", code=error.code, stage=stage, error=error)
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
        try:
            self.check_stale_watchdog(now)
        except Exception as error:
            if is_supervisor_fencing_error(error):
                raise
            logger.warning("[CompanionV2] 状态看门狗巡检异常已隔离 error_type=%s", type(error).__name__)

    def cancel_running(self):
        for worker in self.workers.values():
            worker.cancel()

    @property
    def active_handles(self):
        return self.runner.active_handles + tuple("state-maintenance:" + k for k, w in self.workers.items() if not w.done())

    async def close(self):
        self.closed = True
        self.cancel_running()
        await self.runner.close()
        if self.workers:
            await asyncio.wait(tuple(self.workers.values()), timeout=0.25)
