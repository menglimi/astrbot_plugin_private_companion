"""Versioned role simulation; never a diagnosis or observation of the user."""

from collections import deque
from datetime import datetime, timedelta
import json

from companion_v2.execution.models import TaskError, digest, encode, require, stamp
from companion_v2.foundation.refs import RoleOwnerRef, SourceRef, VersionRef
from companion_v2.identity_policy.private_domain import source_ref
from companion_v2.sources.models import SourceRecord
from companion_v2.sources.dependencies import key as dependency_key, link, validation_batch
from companion_v2.storage.codec import decode_timestamp, scope_from_row
from .configuration import FEATURE_SWITCHES, GROUP, target_for
from . import cycle
from . import cycle_feelings
from . import mood
from .cycle_state import CycleState
from .ownership import RoleStateRecords
from .evidence import StateEvidence
from .model_wire import (
    LOCATION_ENUMS,
    OUTING_KINDS,
    ROOM_CATEGORIES,
    validate_location_enums,
)
from companion_v2.role_work.life.body_clock import RoleBodyClock
from .access import RoleStateAccess
from .projection_policy import ROLE_STATE_CROSS_TURN_ANTI_REPETITION_INSTRUCTION

FIELDS = ("energy", "hunger", "health", "sleep", "busy", "mood", "location", "cycle", "presence", "online_mode", "conditions")
STATUS_LEVELS = {
    "health_level": frozenset({"well", "recovering", "strained"}),
    "hunger_level": frozenset({"sated", "hungry", "full"}),
    "sleep_level": frozenset({"awake", "sleepy", "restless", "rest"}),
    "busy_level": frozenset({"free", "busy"}),
}
STATUS_LEVEL_FOR_FIELD = {
    "health": "health_level",
    "hunger": "hunger_level",
    "sleep": "sleep_level",
    "busy": "busy_level",
}
REQUIRED_FIELDS = frozenset(FIELDS) - {"online_mode"}
OPTIONAL_FIELDS = frozenset({"online_mode", *STATUS_LEVELS, *LOCATION_ENUMS})
PERSONA_STATE_FIELDS = frozenset(FIELDS) | OPTIONAL_FIELDS
ONLINE_MODES = frozenset({"online", "away", "busy", "invisible"})
STATE_CHAIN_OWNERS = frozenset({"role.state", "role.state.cycle"})
MAX_ROLE_STATE_ANCESTOR_DEPTH = 16
ROLE_STATE_DEPENDENCY_WINDOW = timedelta(days=3)
MAX_ROLE_STATE_CHECKPOINT_SOURCES = 64


def bound_state_dependencies(
    runtime,
    dependencies,
    *,
    at: datetime,
    max_depth: int = MAX_ROLE_STATE_ANCESTOR_DEPTH,
    max_window: timedelta = ROLE_STATE_DEPENDENCY_WINDOW,
    max_sources: int = MAX_ROLE_STATE_CHECKPOINT_SOURCES,
) -> tuple[SourceRef, ...]:
    """Keep role-state dependency chains strictly bounded in depth and node count.

    Shallow chains (depth < ``max_depth``) retain direct ancestor links so normal
    multi-step withdrawal propagation is unchanged. Once an ancestor chain
    reaches ``max_depth`` state hops (including legacy deep chains), re-anchor
    directly onto the active, non-expired, non-state evidence sources from the
    recent window instead of extending an unbounded linked list.
    """
    if not dependencies:
        return ()
    cutoff = at - max_window
    result: list[SourceRef] = []
    for dep in dependencies:
        if dep.owner not in STATE_CHAIN_OWNERS:
            result.append(dep)
            continue
        root_key = dependency_key(dep)
        queue: deque[tuple[tuple[str, str, int], int]] = deque([(root_key, 1)])
        visited_state = {root_key}
        max_seen_depth = 1
        collected: dict[tuple[str, str, int], SourceRef] = {}
        while queue:
            current_key, depth = queue.popleft()
            if depth > max_seen_depth:
                max_seen_depth = depth
            if depth >= max_depth:
                continue
            rows = runtime.read_all(
                """SELECT s.source_id, s.lineage_id, s.source_revision, s.owner, s.state,
                          s.issued_at, s.expires_at,
                          s.installation_id, s.platform, s.scope_kind, s.native_scope_id,
                          s.bot_id, s.account_id, s.conversation_id, s.session_id
                   FROM source_dependencies d
                   JOIN sources s
                     ON s.source_id = d.input_id
                    AND s.lineage_id = d.input_lineage
                    AND s.source_revision = d.input_revision
                   WHERE d.dependent_id = ? AND d.dependent_lineage = ? AND d.dependent_revision = ?""",
                current_key,
            )
            for row in rows:
                child_key = (row["source_id"], row["lineage_id"], row["source_revision"])
                if row["owner"] in STATE_CHAIN_OWNERS:
                    if child_key not in visited_state:
                        visited_state.add(child_key)
                        next_depth = depth + 1
                        if next_depth > max_seen_depth:
                            max_seen_depth = next_depth
                        queue.append((child_key, next_depth))
                    continue
                if child_key in collected or row["state"] != "active":
                    continue
                issued_at = decode_timestamp(row["issued_at"])
                expires_at = decode_timestamp(row["expires_at"]) if row["expires_at"] else None
                if issued_at > at or issued_at < cutoff or (expires_at is not None and at >= expires_at):
                    continue
                collected[child_key] = SourceRef(
                    row["source_id"],
                    row["owner"],
                    scope_from_row(row),
                    VersionRef(row["lineage_id"], row["source_revision"]),
                    issued_at,
                    expires_at,
                )
        if max_seen_depth < max_depth:
            result.append(dep)
        else:
            recent = sorted(collected.values(), key=lambda ref: (ref.issued_at, ref.source_id), reverse=True)
            result.extend(recent[:max_sources])
    return tuple(dict.fromkeys(result))
INSTRUCTION = """role_state 描述角色自身的人格模拟感受，不是用户身体信息或医疗结论。精力、饥饿、健康、忙碌、心情、周期和位置是当前角色的持续体验，不按阈值拒答，也不播报数值或套台词。
每轮参考当前最相关的一两项，让状态自然影响具体反应、措辞、情绪浓度、回应节奏或主动性；话题合适时可以用第一人称带出感受。即使不直接说，也留下一点可感知的状态色彩，不要把它藏成无关的后台资料；不逐项复述，也不压过对方正在聊的事。
状态只作为语气底色，不能改写成连续的状态汇报；对方没问时，不把饥饿、健康、忙碌等自身状态当聊天主线。""" + ROLE_STATE_CROSS_TURN_ANTI_REPETITION_INSTRUCTION + """
life_lease 的 elapsed_minutes 是活动已过的分钟数，remaining_minutes 是预计还需的分钟数。paused_life_lease 的 paused_minutes 是活动已暂停的分钟数，remaining_minutes 是恢复后预计剩余的分钟数，可结合对话自然决定是否接着做或结束。结合当前对话里的进展自然接话，消息轮数不能代替实际经过的时间，计时本身也不能证明活动内容或完成情况。
提到身体、睡眠、精力或情绪时，用第一人称说清角色自己的感受，例如“我现在精神还不错”。角色自己的状态不表示用户也有同样经历，也不单独作为询问用户“好点了吗”“睡好了吗”的依据；是否跟进用户近况，由当前对话和明确相关的历史决定。
计划、主观感受与实际执行分开：醒来、睡眠结束或读完只认相应执行回执，时间经过不证明吃饭、服药、到达或完成日程。主观不适可以随生活和照顾自然缓解，临时条件到期不等于已痊愈。observed_at 是观测时点，旧症状不当新发病，重复保存不证明持续恶化；没有吃睡记录不等于没吃没睡，缺少依据时保持日常体验或未知。
同一 Bot 的同一角色跨窗口共用状态，换窗口不意味着又吃过饭、醒来、换心情或开始新周期。互动可以影响角色概括感受，但聊天对象身份、他人的位置/活动/情绪、私人对话和具体窗口日程不写入共享状态，也不复述其他窗口原文。当前窗口没观察到，不证明自身状态或其他窗口经历改变。"""


def validate_state(data, at):
    if (type(data) is not dict
            or not REQUIRED_FIELDS.issubset(data)
            or not set(data).issubset(PERSONA_STATE_FIELDS)):
        raise TaskError("role_state_contract", "provide the complete state object")
    data = {**data, "online_mode": data.get("online_mode")}
    energy = data["energy"]
    if energy is not None and (type(energy) is not int or not 0 <= energy <= 100):
        raise TaskError("role_state_contract", "energy is an optional integer from 0 to 100")
    for name in FIELDS[1:-1]:
        if name == "cycle":
            cycle.validate_assertion(data[name])
            continue
        if name == "mood":
            continue  # structured mood is validated after the scalar slots
        if name == "online_mode":
            if data[name] is not None and (type(data[name]) is not str or data[name] not in ONLINE_MODES):
                raise TaskError("role_state_contract", "online mode must be online, away, busy, invisible or null")
            continue
        if data[name] is not None and (type(data[name]) is not str or len(data[name]) > (8 if name == "presence" else 256)):
            raise TaskError("role_state_contract", "state descriptions must be bounded text or null")
    for level_key, allowed in STATUS_LEVELS.items():
        if level_key not in data:
            continue
        level_value = data[level_key]
        if level_value is None:
            data.pop(level_key, None)
            continue
        if type(level_value) is not str or level_value not in allowed:
            raise TaskError("role_state_contract", f"{level_key} must be a declared status level or null")
    for field_name, level_key in STATUS_LEVEL_FOR_FIELD.items():
        raw_value = data.get(field_name)
        if not isinstance(raw_value, str) or not raw_value.strip():
            data.pop(level_key, None)
    validate_location_enums(data)
    if type(data["conditions"]) is not list or len(data["conditions"]) > 16:
        raise TaskError("role_state_contract", "state conditions must be bounded")
    for condition in data["conditions"]:
        if (type(condition) is not dict or set(condition) != {"kind", "text", "expires_at"}
                or condition["kind"] not in ("hunger", "health", "sleep", "busy", "mood", "cycle", "other")
                or type(condition["text"]) is not str or not condition["text"].strip()
                or len(condition["text"]) > 512):
            raise TaskError("role_state_contract", "invalid temporary condition")
        if condition["expires_at"] is not None:
            if type(condition["expires_at"]) is not str:
                raise TaskError("role_state_contract", "condition expiry must be an ISO timestamp")
            stamp(datetime.fromisoformat(condition["expires_at"]))
    data["mood"] = mood.validate(data["mood"])
    return json.loads(encode(data))


def mood_config(values):
    return {"enabled": values["mood_enabled"], "cross_window": True,
            "half_life_minutes": values["mood_decay_half_life_minutes"],
            "neutral_band": values["mood_neutral_band"], "max_delta": values["mood_update_max_delta"]}


def mood_previous(record):
    """The last structured axes and their observation time; dynamics errors degrade to none."""
    if not record:
        return None
    previous = mood.previous_axes(record.get("values", {}).get("mood"), record.get("mood_dynamics"))
    if previous is None:
        return None
    return previous


def _parse_iso_datetime(value):
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else None
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _format_sleep_minutes(minutes):
    total = max(0, int(minutes))
    hours, rem = divmod(total, 60)
    if hours and rem:
        return f"{hours}小时{rem}分钟"
    if hours:
        return f"{hours}小时"
    return f"{rem}分钟"


def _isolate_stale_mood(values):
    """Clear stale pre-bedtime mood description while preserving numeric axes if present."""
    raw_mood = values.get("mood")
    if isinstance(raw_mood, dict):
        if raw_mood.get("description") is not None:
            values["mood"] = {**raw_mood, "description": None}
    elif isinstance(raw_mood, str):
        values["mood"] = None


def frame_active_sleep_state(result, sleep, *, at):
    """Annotate active or freshly-ended sleep progress and suppress stale pre-bedtime prose.

    During overnight sleep, background ``role.state.maintain`` is paused so the
    stored ``role_state`` record can remain frozen from before bedtime
    (``updated_at < sleep_execution.started_at``). While sleeping, or during the
    brief transition right after waking before the post-wake refresh commits,
    compute exact ``slept_minutes`` and ``minutes_until_wake`` deterministically
    at ``at`` and strip outdated pre-bedtime sleep/busy/mood/presence prose so
    the model never echoes last night's outdated state.
    """
    if not isinstance(result, dict) or not isinstance(sleep, dict):
        return result, sleep
    sleep_state = sleep.get("state")
    if sleep_state not in ("sleeping", "awake", "interrupted"):
        return result, sleep

    anchor = _parse_iso_datetime(at)
    started = _parse_iso_datetime(sleep.get("started_at"))
    planned_wake = _parse_iso_datetime(sleep.get("planned_wake_at"))
    updated = _parse_iso_datetime(result.get("updated_at"))
    stale_pre_bedtime = started is not None and updated is not None and updated < started

    if sleep_state != "sleeping":
        if not stale_pre_bedtime:
            return result, sleep
        framed_sleep = dict(sleep)
        framed_sleep["pre_bedtime_state_stale"] = True
        values = dict(result.get("values") or {})
        values["sleep"] = None
        values["sleep_level"] = "awake" if sleep_state == "awake" else "sleepy"
        if values.get("presence"):
            values["presence"] = None
        if values.get("busy") is not None:
            values["busy"] = None
            values.pop("busy_level", None)
        _isolate_stale_mood(values)
        if isinstance(values.get("conditions"), (list, tuple)):
            values["conditions"] = [
                c for c in values["conditions"]
                if not (isinstance(c, dict) and c.get("kind") in ("sleep", "busy"))
            ]
        if sleep_state == "awake":
            framed_sleep["sleep_progress_note"] = (
                "刚刚结束睡眠醒来，状态快照尚未完成醒后刷新，请按刚醒来的自然状态回应，"
                "切勿复述入睡之前的旧活动或旧心情。"
            )
        else:
            framed_sleep["sleep_progress_note"] = (
                "睡眠刚被消息打断，处于清醒宽限中，状态快照尚未刷新，"
                "请按刚被吵醒的半醒状态回应，切勿复述入睡之前的旧活动或旧心情。"
            )
        return {**result, "values": values}, framed_sleep

    framed_sleep = dict(sleep)
    existing_slept = sleep.get("slept_minutes")
    slept_minutes = (
        max(0, int(round(existing_slept)))
        if isinstance(existing_slept, (int, float)) and not isinstance(existing_slept, bool)
        else None
    )
    minutes_until_wake = None
    if slept_minutes is None and anchor is not None and started is not None:
        slept_minutes = max(0, int((anchor - started).total_seconds() // 60))
        framed_sleep["slept_minutes"] = slept_minutes
    if anchor is not None and planned_wake is not None:
        minutes_until_wake = max(0, int((planned_wake - anchor).total_seconds() // 60))
        framed_sleep["minutes_until_wake"] = minutes_until_wake

    framed_result = result
    if stale_pre_bedtime:
        framed_sleep["pre_bedtime_state_stale"] = True
        values = dict(result.get("values") or {})
        values["sleep"] = None
        values["sleep_level"] = "rest"
        if values.get("presence"):
            values["presence"] = "睡眠中"
        if values.get("busy") is not None:
            values["busy"] = None
            values.pop("busy_level", None)
        _isolate_stale_mood(values)
        if isinstance(values.get("conditions"), (list, tuple)):
            values["conditions"] = [
                c for c in values["conditions"]
                if not (isinstance(c, dict) and c.get("kind") in ("sleep", "busy"))
            ]
        framed_result = {**result, "values": values}

    if slept_minutes is not None:
        slept_label = _format_sleep_minutes(slept_minutes)
        if minutes_until_wake is not None:
            until_label = _format_sleep_minutes(minutes_until_wake)
            if minutes_until_wake <= 45 and slept_minutes >= 180:
                note = (
                    f"已持续入睡 {slept_label}，距计划醒来仅剩 {until_label}，"
                    "属于快到起床时间或半睡半醒被消息吵醒的状态，绝非刚准备睡觉。"
                )
            elif slept_minutes >= 60:
                note = (
                    f"已持续入睡 {slept_label}（距计划醒来约 {until_label}），"
                    "当前是已睡了一段后被消息打断的迷糊状态，并非还没去睡。"
                )
            else:
                note = f"刚入睡 {slept_label}（距计划醒来约 {until_label}），被消息打断时会有些迷糊。"
        elif slept_minutes >= 60:
            note = f"已持续入睡 {slept_label}，当前是睡眠中被消息打断的迷糊状态，并非还没去睡。"
        else:
            note = f"刚入睡 {slept_label}，被消息打断时会有些迷糊。"
        framed_sleep["sleep_progress_note"] = note

    return framed_result, framed_sleep


class RoleStateService:
    def __init__(self, tasks, configuration, life):
        self.tasks, self.runtime, self.configuration, self.life = tasks, tasks.runtime, configuration, life
        self.access = RoleStateAccess(tasks, self.settings)
        self.records = RoleStateRecords(self.runtime)
        self.evidence = StateEvidence(self)
        self.cycles = CycleState(self)
        self.body_clock = RoleBodyClock(tasks, life)

    def settings(self, context):
        """Trusted runtime consumption; configuration management remains core-only."""
        with self.runtime.read_snapshot():
            self.tasks._context(context, self.tasks.now())
            definitions = self.configuration.registry.group(GROUP)
            owner = self.configuration._owners[definitions[0].owner_id]
            snapshot = owner.read(target_for(context), definitions)
            values = {key.rsplit(".", 1)[-1]: field.value for key, field in snapshot.fields.items()}
            token = digest([(key, field.value, field.source_revision) for key, field in snapshot.fields.items()])
            # Kept for old configuration records; role simulation is always persona-wide.
            values["mood_cross_window"] = True
            return values, token

    def planning_settings_token(self, context):
        """Version the planning preferences independently of home display edits."""
        with self.runtime.read_snapshot():
            self.tasks._context(context, self.tasks.now())
            definitions = tuple(field for field in self.configuration.registry.group(GROUP)
                if field.field_id.rsplit(".", 1)[-1] in ("calendar_enabled", "schedule_simulation_mode")
                or field.field_id.rsplit(".", 1)[-1].startswith("planning_"))
            owner = self.configuration._owners[definitions[0].owner_id]
            snapshot = owner.read(target_for(context), definitions)
            return digest([(key, field.value, field.source_revision) for key, field in snapshot.fields.items()])

    @staticmethod
    def cycle_settings_token(values):
        # Local QQ display and maintenance frequency do not change calibration.
        return digest(["cycle-calibration.v1", {key: value for key, value in values.items()
            if key in ("hunger_enabled", "health_enabled") or key.startswith("cycle_")}])

    def write(self, context, *, data, expected_revision, operation_key, sources=(), operator=None, reason="maintenance",
              cycle_alignment=None, projected_inputs=False, expected_settings_token=None, mood_interest=None,
              preserve_mood_dynamics=False):
        with self.runtime.transaction():
            self.access.check(context, "role.state.maintain", operator=operator)
            if projected_inputs:
                if len(sources) > 128:
                    raise TaskError("domain_sources_invalid", "source dependency budget exceeded")
                self.evidence.validate(context, sources)
            else:
                self.access.evidence(context, sources, limit=128)
            sources = tuple(source_ref(s) if isinstance(s, dict) else s for s in sources)
            now = self.tasks.now()
            values, _ = self.settings(context)
            if not values["enabled"] and operator is None:
                raise TaskError("role_state_disabled", "role state maintenance is disabled")
            if preserve_mood_dynamics and (not projected_inputs or operator is not None):
                raise TaskError("role_mood_preserve_invalid", "only model maintenance may preserve a prior mood snapshot")
            data = validate_state(data, now)
            # Guarded human calibration fingerprints its original payload, including
            # feelings later hidden by settings, so receipt recovery survives edits.
            original_data = dict(data)
            assertion = data["cycle"]
            if type(assertion) is dict:
                data["cycle"] = assertion["description"] if assertion["applicability"] == "applicable" else None
            if cycle_alignment is not None and operator is None:
                raise TaskError("role_cycle_operator_required", "only a core operator may align the simulated calendar")
            for name in ("hunger", "health", "cycle"):
                if not values[name + "_enabled"]:
                    data[name] = None
                    level_key = STATUS_LEVEL_FOR_FIELD.get(name)
                    if level_key:
                        data.pop(level_key, None)
                    data["conditions"] = [c for c in data["conditions"] if c["kind"] != name]
            actor = operator.subject if operator else context.role_binding.role
            parameters = [original_data if expected_settings_token is not None else dict(data), sources, actor, reason]
            if preserve_mood_dynamics:
                parameters.append({"preserve_mood_dynamics": True})
            if type(assertion) is dict or cycle_alignment is not None:
                parameters.append({"cycle_assertion": assertion, "cycle_alignment": cycle_alignment})
            if expected_settings_token is not None:
                parameters.append({"cycle_settings_token": expected_settings_token})
            if not values["cycle_discomfort_enabled"] or type(assertion) is dict and assertion["applicability"] != "applicable":
                data["conditions"] = [c for c in data["conditions"] if c["kind"] != "cycle"]
            def transform(current):
                with validation_batch(self.runtime, now):
                    return _write_transform(current)

            def _write_transform(current):
                if expected_settings_token is not None and self.cycle_settings_token(values) != expected_settings_token:
                    raise TaskError("role_cycle_settings_conflict", "cycle settings changed; review the current configuration")
                clock, clock_sources, cycle_shared = self.cycles.save(context, current, assertion, values, now,
                    operation_key=operation_key, sources=sources, alignment=cycle_alignment)
                dependencies = [*sources, *clock_sources]
                body_dependencies = list(sources)
                feeling = None
                if clock and clock["applicability"] != "applicable":
                    data["cycle"] = None
                    data["conditions"] = [c for c in data["conditions"] if c["kind"] != "cycle"]
                elif values["cycle_enabled"] and values["cycle_discomfort_enabled"] and cycle_alignment is None:
                    previous_feeling = None
                    requested = assertion.get("feeling") if type(assertion) is dict else None
                    if requested and requested["episode_id"] is not None and current:
                        self.evidence.validate(context, current["sources"])
                        previous_feeling = current.get("cycle_feeling")
                        dependencies.extend(source_ref(s) for s in current["sources"])
                        body_dependencies.extend(source_ref(s) for s in current["sources"])
                    feeling = cycle_feelings.update(previous_feeling, assertion, now, key=[context.key, operation_key])
                # One bounded step per axis; an operator write is explicit calibration.
                previous_mood = mood_previous(current)
                if operator is None and not preserve_mood_dynamics:
                    mood.validate_update(previous_mood, data["mood"], at=now,
                        half_life_minutes=values["mood_decay_half_life_minutes"],
                        max_delta=values["mood_update_max_delta"])
                if preserve_mood_dynamics:
                    dynamics = current.get("mood_dynamics") if current and mood.axes(data["mood"]) else None
                else:
                    dynamics = (mood.document(data["mood"], previous_mood, at=now,
                        half_life_minutes=values["mood_decay_half_life_minutes"], interest_level=mood_interest,
                        cross_window=True) if mood.axes(data["mood"]) else None)
                dependencies = tuple(dict.fromkeys(dependencies))
                self.evidence.validate(context, dependencies, control=True)
                link_dependencies = bound_state_dependencies(self.runtime, dependencies, at=now)
                # A derived source retains bounded prior dependencies without expanding every prompt.
                identifier = "role-state-" + digest([context.key, operation_key])
                source = SourceRef(identifier, "role.state", context.scope, VersionRef(identifier, 1), now)
                payload = encode({"values": data, "cycle_clock": clock, "cycle_feeling": feeling,
                                  "mood_dynamics": dynamics}) if clock or feeling or dynamics else encode(data)
                require(self.access.sources.publish(SourceRecord(source, context.audience, digest(payload), payload), observed_at=now))
                link(self.runtime, source, link_dependencies, now)
                return {"state": "saved", "basis": "role_simulation", "values": data,
                    "body_shared": True, "cycle_shared": cycle_shared,
                    **({"cycle_clock": clock, "cycle_sources": json.loads(encode(clock_sources))} if clock else {}),
                    **({"cycle_feeling": feeling} if feeling else {}),
                    **({"mood_dynamics": dynamics} if dynamics else {}),
                    "sources": json.loads(encode((source,))), "reason": reason,
                    "changed_by": json.loads(encode(actor))}
            return self.records.change(context, "current", expected_revision=expected_revision,
                operation_key=operation_key, parameters=parameters, at=now,
                transform=transform)

    def align_cycle(self, context, *, data, expected_revision, operation_key, operator, expected_settings_token=None):
        """An explicit one-shot operation, never a startup offset that re-applies."""
        if type(data) is not dict or set(data) != {"applicability", "day"}:
            raise TaskError("role_cycle_alignment", "provide applicability and day")
        cycle.validate_alignment(data["applicability"], data["day"])
        with self.runtime.transaction():
            self.access.check(context, "role.state.maintain", operator=operator)
            # Resolve a retry against its original version, even after later state writes.
            original = self.records.version(context, "current", expected_revision) if expected_revision else None
            if original:
                self.evidence.validate(context, original["sources"])
            payload = dict(original["values"]) if original else {
                key: [] if key == "conditions" else None for key in FIELDS}
            if (original and self.records.storage(context) != "role"
                    and source_ref(original["sources"][0]).scope != context.scope):
                for name in ("mood", "location", "busy", "presence"):
                    payload[name] = None
                payload.pop("busy_level", None)
                payload.pop("mood_dynamics", None)
                payload["conditions"] = [c for c in payload["conditions"] if c["kind"] in ("hunger", "health", "sleep", "cycle")]
            payload["cycle"] = None
            payload["conditions"] = [c for c in payload["conditions"] if c["kind"] != "cycle"]
            return self.write(context, data=payload, expected_revision=expected_revision, operation_key=operation_key,
                sources=tuple(source_ref(s) for s in original["sources"]) if original else (),
                operator=operator, reason="cycle_alignment", cycle_alignment=data, projected_inputs=True,
                expected_settings_token=expected_settings_token)

    def read(self, context, *, operator=None, at=None, cycle_at=None, injection=False):
        at = at or self.tasks.now()
        if cycle_at is not None and cycle_at > at:
            raise TaskError("state_snapshot_invalid", "cycle observation cannot be in the future")
        if injection and operator is None:
            self.access.check_injection(context, at=at)
        else:
            self.access.check(context, "role.state.read", operator=operator, at=at)
        with validation_batch(self.runtime, at):
            values, _ = self.settings(context)
            record = self.records.get(context, "current")
            if record:
                self.evidence.validate(context, record["sources"], at=at, control=True)
            if not values["enabled"] and operator is None:
                return {"state": "disabled", "revision": record["revision"] if record else 0}
            if record is None:
                result = {"state": "unknown", "revision": 0, "values": {key: [] if key == "conditions" else None for key in FIELDS}}
            else:
                result = self._project(record, values, at, context=context, cycle_at=cycle_at, control_validated=True)
            sleep = self.body_clock.read(context, now=at)
            if injection and sleep:
                result, sleep = frame_active_sleep_state(result, sleep, at=cycle_at or at)
            from .continuity import read_active_life_lease, read_paused_life_lease
            lease = read_active_life_lease(self.runtime, context, now=at)
            paused_lease = read_paused_life_lease(self.runtime, context, now=at) if lease is None else None
            return {
                **result,
                **({"sleep_execution": sleep} if sleep else {}),
                **({"life_lease": lease, "active_episode": lease} if lease else {}),
                **({"paused_life_lease": paused_lease} if paused_lease else {}),
            }

    def read_revision(self, context, revision, *, captured_at, observed_at, storage=None, sleep_reference=None,
                      include_sleep=False, injection=False):
        """Confirmed replies retain their historical simulation, with current source authority."""
        if injection:
            self.access.check_injection(context, at=observed_at)
        else:
            self.access.check(context, "role.state.read", at=observed_at)
        with validation_batch(self.runtime, observed_at):
            values, _ = self.settings(context)
            if not values["enabled"]:
                raise TaskError("role_state_disabled", "role state reading is disabled")
            record = self.records.version(context, "current", revision, storage=storage) if revision else None
            if record:
                self.evidence.validate(context, record["sources"], at=observed_at, control=True)
            if record and record["updated_at"] > stamp(captured_at) or captured_at > observed_at:
                raise TaskError("state_snapshot_invalid", "state was not available at the captured time")
            result = self._project(record, values, captured_at, context=context, authority_at=observed_at,
                                   control_validated=True) if record else {
                "state": "unknown", "revision": 0, "values": {key: [] if key == "conditions" else None for key in FIELDS}}
            sleep = self.body_clock.read(context, reference=sleep_reference, historical=True) if include_sleep else None
            if sleep and (sleep["started_at"] > stamp(captured_at) or sleep["ended_at"] and sleep["ended_at"] > stamp(captured_at)):
                raise TaskError("state_snapshot_invalid", "sleep receipt was not available at capture")
            if injection and sleep:
                result, sleep = frame_active_sleep_state(result, sleep, at=captured_at)
            return {**result, **({"sleep_execution": sleep} if sleep else {})}

    def maintenance_cycle(self, context, settings, at):
        """Preview configuration adoption before generating feelings for the next state."""
        if not settings["cycle_enabled"]:
            return None
        self.access.check(context, "role.state.read")
        return self.cycles.preview(context, settings, at)[0]

    def publish_projection(self, context, state, *, at):
        """Seal only the authorized view; link its originals for withdrawal propagation."""
        payload = encode(state)
        identifier = "role-body-view-" + digest([context.key, at, payload])
        reference = SourceRef(identifier, "role.state.projection", context.scope, VersionRef(identifier, 1), at)
        record = self.records.get(context, "current")
        dependencies = tuple(source_ref(s) for s in record["sources"]) if record else ()
        with self.runtime.transaction():
            require(self.access.sources.publish(SourceRecord(reference, context.audience, digest(payload), payload), observed_at=at))
            link(self.runtime, reference, dependencies, at)
        return json.loads(encode(reference))

    def _project(self, record, values, at, *, context, cycle_at=None, authority_at=None, control_validated=False,
                 scope_kind=None):
        from companion_v2.foundation.refs import ScopeKind
        from companion_v2.sources.privacy import PrivacyBoundaryEnforcer

        effective_scope_kind = (
            scope_kind if scope_kind is not None
            else getattr(getattr(context, "scope", None), "kind", None)
        )
        result = {**record, "values": dict(record["values"])}
        result.pop("body_shared", None)
        result.pop("cycle_shared", None)
        original = source_ref(record["sources"][0])
        local = original.scope == context.scope
        visible = self.evidence.visible(context, record["sources"], at=authority_at or at,
                                        control_validated=control_validated)
        role_shared = self.records.storage(context) == "role"
        if not local or not visible:
            allowed = PERSONA_STATE_FIELDS if role_shared else set()
            result["values"] = {key: (value if key in allowed else [] if key == "conditions" else None)
                                for key, value in record["values"].items()
                                if key in allowed or key in FIELDS}
            result.pop("changed_by", None)
            result.pop("reason", None)
            if not visible and not role_shared:
                result.pop("cycle_feeling", None)
        result.pop("mood_dynamics", None)
        if values["mood_enabled"] and type(record["values"]["mood"]) is dict and (local or role_shared):
            result["mood_dynamics"] = mood.project(record["values"]["mood"], record.get("mood_dynamics"),
                at=cycle_at or at, half_life_minutes=values["mood_decay_half_life_minutes"],
                band=values["mood_neutral_band"], cross_window=not local and role_shared)
        clock = result.pop("cycle_clock", None)
        result.pop("cycle_sources", None)
        if (clock and not local and not role_shared
                and not self.evidence.visible(context, record.get("cycle_sources", record["sources"]),
                                              at=authority_at or at, control_validated=control_validated)):
            clock = None
            result["values"]["cycle"] = None
            result.pop("cycle_feeling", None)
        if clock and values["cycle_enabled"] and effective_scope_kind is not ScopeKind.GROUP:
            result["cycle_timeline"] = cycle.project(clock, cycle_at or at, discomfort_enabled=values["cycle_discomfort_enabled"])
            if clock["applicability"] != "applicable":
                result["values"]["cycle"] = None
        eligible = [c for c in record["values"]["conditions"]
                    if (local and visible) or role_shared]
        live_conditions = [c for c in eligible if c["expires_at"] is None or datetime.fromisoformat(c["expires_at"]) > at]
        result["expired_conditions"] = len(eligible) - len(live_conditions)
        for name, option in FEATURE_SWITCHES.items():
            if not values[option]:
                result["values"][name] = None
                level_key = STATUS_LEVEL_FOR_FIELD.get(name)
                if level_key:
                    result["values"].pop(level_key, None)
                if name == "location":
                    for loc_key in LOCATION_ENUMS:
                        result["values"].pop(loc_key, None)
                live_conditions = [c for c in live_conditions if c["kind"] != name]
        if clock and (clock["applicability"] != "applicable" or not values["cycle_discomfort_enabled"]
                      or not clock.get("discomfort_enabled", False)):
            live_conditions = [c for c in live_conditions if c["kind"] != "cycle"]
        if not values["cycle_enabled"] or not values["cycle_discomfort_enabled"] or clock and clock["applicability"] != "applicable":
            result.pop("cycle_feeling", None)
        result["values"]["conditions"] = live_conditions
        result.pop("sources")
        if effective_scope_kind is ScopeKind.GROUP:
            result = PrivacyBoundaryEnforcer.strip_private_role_state(result, scope_kind=ScopeKind.GROUP)
        return result

    def activity_context(self, context, *, references=None, partial=False):
        # Only actual ledger state is projected. A plan's end time is not a completion receipt.
        try:
            self.access.check(context, "role.life.read")
        except TaskError:
            if references:
                raise
            return {"items": [], "partial": False, "state": "unavailable"}
        owner = RoleOwnerRef(context.scope.installation_id, context.scope.bot_id, context.role_binding.role.subject_id)
        if references is None:
            records = self.life.activities_for_role(owner, limit=100)
        else:
            if type(references) is not list or len(references) > 16:
                raise TaskError("state_snapshot_invalid", "invalid activity references")
            try:
                records = tuple(self.life.activity_revision(ref["id"], ref["revision"], owner=owner) for ref in references)
            except (ValueError, KeyError, TypeError) as error:
                raise TaskError("state_activity_unavailable", "original activity version is unavailable") from error
        rows = [a for a in records if a.scope == context.scope]
        rows.sort(key=lambda a: a.updated_at, reverse=True)
        items = []
        for a in rows[:16]:
            if a.work is not None and a.work.context_key != context.key:
                if references is not None:
                    raise TaskError("state_activity_scope", "activity belongs to another authority")
                continue
            if a.work and a.work.source:
                try:
                    self.access.evidence(context, (a.work.source,))
                except TaskError:
                    if references is not None:
                        raise
                    continue
            items.append({"id": a.activity_id, "revision": a.revision, "state": a.state.value,
                "kind": a.work.kind if a.work else "activity", "description": a.description,
                "started_at": stamp(a.started_at), "updated_at": stamp(a.updated_at),
                "due_at": stamp(a.work.due_at) if a.work and a.work.due_at else None,
                "sources": json.loads(encode((a.work.source,))) if a.work and a.work.source else []})
        if references is not None and len(rows) != len(records):
            raise TaskError("state_activity_scope", "activity belongs to another scope")
        return {"items": items, "partial": partial if references is not None else len(records) == 100 or len(rows) > 16}


_TERMINAL_ACTIVITY_STATES = frozenset({"completed", "cancelled", "canceled", "aborted", "expired"})


def project_foreground_activities(
    activities: dict | None,
    *,
    max_completed: int = 2,
) -> dict:
    """Compact activity ledger for foreground prompts without exposing internal source JSON.

    Keeps all in-progress activities plus at most ``max_completed`` newest completed
    summaries, stripping raw ``sources`` references (server-side provenance is already
    attached by ``ConversationStateContext`` before calling this projection).
    """
    if not isinstance(activities, dict):
        return {"items": [], "partial": False}
    if activities.get("state") == "unavailable":
        return {"items": [], "partial": False, "state": "unavailable"}
    raw_items = activities.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        return {"items": [], "partial": bool(activities.get("partial", False))}

    cap_completed = max(0, int(max_completed))
    projected = []
    completed_kept = 0
    omitted_completed = 0
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        state = str(item.get("state") or "").strip().lower()
        is_terminal = state in _TERMINAL_ACTIVITY_STATES
        if is_terminal:
            if completed_kept >= cap_completed:
                omitted_completed += 1
                continue
            completed_kept += 1
        compact = {
            "id": item.get("id"),
            "state": item.get("state"),
            "kind": item.get("kind"),
            "description": item.get("description"),
            "updated_at": item.get("updated_at"),
        }
        if not is_terminal:
            if item.get("started_at"):
                compact["started_at"] = item["started_at"]
            if item.get("due_at"):
                compact["due_at"] = item["due_at"]
        projected.append(compact)
    return {
        "items": projected,
        "partial": bool(activities.get("partial", False) or omitted_completed > 0),
    }
