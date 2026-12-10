"""3-tier「开箱即活 · 灵魂预设」(Soul Presets) domain catalog, preview, and atomic apply.

Pure domain module (zero AstrBot imports).

Every field referenced by every preset MUST belong to a real registered
configuration group (``proactive.contact``, ``role.state``, ``role.life``,
``wardrobe``). Zero fake or unimplemented keys are permitted.
"""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType
from typing import Any

from companion_v2.configuration.models import ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.execution.models import TaskError, digest, require
from companion_v2.foundation.refs import OperationRef, ScopeKind, VersionRef
from companion_v2.proactive.configuration import GROUP as PROACTIVE_GROUP
from companion_v2.references.wardrobe import GROUP as WARDROBE_GROUP, OWNER as WARDROBE_OWNER
from companion_v2.role_work.life.configuration import (
    GROUP as LIFE_GROUP,
    OWNER as LIFE_OWNER,
    SLEEP_FIELDS as LIFE_SLEEP_FIELDS,
)
from companion_v2.role_work.state.configuration import (
    GROUP as STATE_GROUP,
    OWNER as STATE_OWNER,
)


PRESET_IDS = ("quiet_light", "natural_daily", "affectionate_clingy")
DEFAULT_RECOMMENDED_PRESET = "natural_daily"

GROUP_LABELS = MappingProxyType({
    PROACTIVE_GROUP: "主动与联系",
    STATE_GROUP: "状态与日程",
    LIFE_GROUP: "作息与日记",
    WARDROBE_GROUP: "衣柜与日常分享",
})

GROUP_OWNERS = MappingProxyType({
    PROACTIVE_GROUP: PROACTIVE_GROUP,
    STATE_GROUP: STATE_OWNER,
    LIFE_GROUP: LIFE_OWNER,
    WARDROBE_GROUP: WARDROBE_OWNER,
})

LAYER_LABELS = MappingProxyType({
    ConfigLayer.INSTALLATION.value: "全局生效（影响全部角色）",
    ConfigLayer.ROLE.value: "当前角色生效",
    ConfigLayer.WINDOW.value: "当前私聊窗口生效",
})

FIELD_LABELS = MappingProxyType({
    f"{PROACTIVE_GROUP}.enabled": "开启主动联系",
    f"{PROACTIVE_GROUP}.automatic_enabled": "自动主动联系",
    f"{PROACTIVE_GROUP}.proactive_intensity_preset": "主动节律档位",
    f"{PROACTIVE_GROUP}.interval_seconds": "主动基础间隔（秒）",
    f"{PROACTIVE_GROUP}.idle_seconds": "回复后静默等待（秒）",
    f"{PROACTIVE_GROUP}.max_contacts_24h": "24 小时主动上限",
    f"{PROACTIVE_GROUP}.enable_daily_greetings": "每日早午晚问候",
    f"{PROACTIVE_GROUP}.allow_insomnia_night_message": "深夜失眠轻聊",
    f"{PROACTIVE_GROUP}.enable_proactive_burst": "连发短句气泡",
    f"{PROACTIVE_GROUP}.proactive_burst_max_messages": "单轮最多连发条数",
    f"{PROACTIVE_GROUP}.poke_action_enabled": "主动戳一戳",
    f"{PROACTIVE_GROUP}.poke_action_daily_limit": "每日戳一戳上限",
    f"{PROACTIVE_GROUP}.voice_action_enabled": "主动语音合成",
    f"{PROACTIVE_GROUP}.unanswered_slowdown_start": "未回减速起点",
    f"{PROACTIVE_GROUP}.unanswered_pause_after": "连续未回暂停阈值",
    f"{STATE_GROUP}.enabled": "角色实时状态维护",
    f"{STATE_GROUP}.mood_enabled": "情绪自然起伏",
    f"{STATE_GROUP}.planning_enabled": "日常日程与作息规划",
    f"{STATE_GROUP}.planning_density": "日程安排密度",
    f"{LIFE_GROUP}.enabled": "生活节律总开关",
    f"{LIFE_GROUP}.sleep_enabled": "昼夜睡眠作息",
    f"{LIFE_GROUP}.diary_enabled": "每日私人日记",
    f"{WARDROBE_GROUP}.enabled": "角色衣柜开关",
    f"{WARDROBE_GROUP}.prompt_enabled": "日常穿搭融入对话",
})


@dataclass(frozen=True)
class SoulPresetDefinition:
    preset_id: str
    label: str
    badge: str
    tagline: str
    description: str
    highlights: tuple[str, ...]
    recommended: bool
    groups: Mapping[str, Mapping[str, Any]]

    def summary(self) -> dict[str, Any]:
        return {
            "id": self.preset_id,
            "preset_id": self.preset_id,
            "label": self.label,
            "title": self.label,
            "badge": self.badge,
            "tagline": self.tagline,
            "description": self.description,
            "highlights": list(self.highlights),
            "recommended": self.recommended,
            "group_counts": {group: len(values) for group, values in self.groups.items()},
            "total_keys": sum(len(values) for values in self.groups.values()),
        }


SOUL_PRESETS: Mapping[str, SoulPresetDefinition] = MappingProxyType({
    "quiet_light": SoulPresetDefinition(
        preset_id="quiet_light",
        label="安静轻伴",
        badge="低耗克制",
        tagline="省 Token · 温柔留白",
        description="降低后台轮询与主动打扰，仅保留克制的日常开口，适合安静陪伴或节省额度。",
        highlights=(
            "每日主动上限 2 次，连续未回 2 次即静默留白",
            "关闭高频连发、主动戳一戳、主动语音与后台状态维护",
            "大幅压低后台任务与主动联系消耗",
        ),
        recommended=False,
        groups=MappingProxyType({
            PROACTIVE_GROUP: MappingProxyType({
                "enabled": True,
                "automatic_enabled": True,
                "proactive_intensity_preset": "custom",
                "interval_seconds": 7200,
                "idle_seconds": 1800,
                "max_contacts_24h": 2,
                "enable_daily_greetings": False,
                "allow_insomnia_night_message": False,
                "enable_proactive_burst": False,
                "poke_action_enabled": False,
                "voice_action_enabled": False,
                "unanswered_slowdown_start": 1,
                "unanswered_pause_after": 2,
            }),
            STATE_GROUP: MappingProxyType({
                "enabled": False,
                "mood_enabled": False,
                "planning_enabled": False,
            }),
            LIFE_GROUP: MappingProxyType({
                "enabled": False,
                "sleep_enabled": False,
                "diary_enabled": False,
            }),
            WARDROBE_GROUP: MappingProxyType({
                "enabled": False,
                "prompt_enabled": False,
            }),
        }),
    ),
    "natural_daily": SoulPresetDefinition(
        preset_id="natural_daily",
        label="自然日常",
        badge="推荐 · 开箱即活",
        tagline="鲜活有度 · 贴近真人节奏",
        description="兼顾鲜活陪伴感与自然边界：开启早晚问候、深夜失眠轻聊、角色状态、昼夜作息与每日日记。",
        highlights=(
            "早午晚问候 + 深夜失眠轻聊 + 均衡主动节律（上限 5 次/日）",
            "开启角色情绪状态、昼夜作息、每日日记与日程规划",
            "开启适度主动戳一戳互动，默认关闭衣柜以保持轻量",
        ),
        recommended=True,
        groups=MappingProxyType({
            PROACTIVE_GROUP: MappingProxyType({
                "enabled": True,
                "automatic_enabled": True,
                "proactive_intensity_preset": "balanced",
                "interval_seconds": 3600,
                "idle_seconds": 900,
                "max_contacts_24h": 5,
                "enable_daily_greetings": True,
                "allow_insomnia_night_message": True,
                "enable_proactive_burst": False,
                "poke_action_enabled": True,
                "poke_action_daily_limit": 2,
                "voice_action_enabled": False,
                "unanswered_slowdown_start": 2,
                "unanswered_pause_after": 4,
            }),
            STATE_GROUP: MappingProxyType({
                "enabled": True,
                "mood_enabled": True,
                "planning_enabled": True,
                "planning_density": "balanced",
            }),
            LIFE_GROUP: MappingProxyType({
                "enabled": True,
                "sleep_enabled": True,
                "diary_enabled": True,
            }),
            WARDROBE_GROUP: MappingProxyType({
                "enabled": False,
                "prompt_enabled": False,
            }),
        }),
    ),
    "affectionate_clingy": SoulPresetDefinition(
        preset_id="affectionate_clingy",
        label="热恋高黏",
        badge="高频浓情",
        tagline="满满仪式感 · 黏人互动",
        description="开启更丰富的未回余温、连发气泡、戳一戳与主动语音亲和，同步开启衣柜穿搭与日常分享。",
        highlights=(
            "高频私聊节律 + 连发短气泡 + 更宽容的未回余温（上限 9 次/日）",
            "同时开启主动戳一戳（4 次/日）与主动语音合成",
            "开启角色衣柜穿搭与日常状态、作息、日记全套生活感",
        ),
        recommended=False,
        groups=MappingProxyType({
            PROACTIVE_GROUP: MappingProxyType({
                "enabled": True,
                "automatic_enabled": True,
                "proactive_intensity_preset": "high_private",
                "interval_seconds": 2400,
                "idle_seconds": 600,
                "max_contacts_24h": 9,
                "enable_daily_greetings": True,
                "allow_insomnia_night_message": True,
                "enable_proactive_burst": True,
                "proactive_burst_max_messages": 2,
                "poke_action_enabled": True,
                "poke_action_daily_limit": 4,
                "voice_action_enabled": True,
                "unanswered_slowdown_start": 2,
                "unanswered_pause_after": 6,
            }),
            STATE_GROUP: MappingProxyType({
                "enabled": True,
                "mood_enabled": True,
                "planning_enabled": True,
                "planning_density": "balanced",
            }),
            LIFE_GROUP: MappingProxyType({
                "enabled": True,
                "sleep_enabled": True,
                "diary_enabled": True,
            }),
            WARDROBE_GROUP: MappingProxyType({
                "enabled": True,
                "prompt_enabled": True,
            }),
        }),
    ),
})


def get_preset(preset_id: str) -> SoulPresetDefinition:
    key = str(preset_id or "").strip().lower()
    preset = SOUL_PRESETS.get(key)
    if preset is None:
        raise ValueError(f"unknown soul preset: {preset_id!r}")
    return preset


def list_presets() -> list[dict[str, Any]]:
    return [SOUL_PRESETS[pid].summary() for pid in PRESET_IDS]


def validate_preset_definitions(registry: Any) -> tuple[str, ...]:
    """Verify every field in every Soul Preset exists in the registered ``FieldRegistry``."""
    registered = set(getattr(registry, "fields", {}).keys())
    missing: list[str] = []
    for preset in SOUL_PRESETS.values():
        for group_id, fields in preset.groups.items():
            for short_name in fields:
                field_id = f"{group_id}.{short_name}"
                if field_id not in registered:
                    missing.append(field_id)
    return tuple(sorted(set(missing)))


def _target_for_group(group_id: str, context: Any) -> tuple[ConfigTarget | None, tuple[str, ...] | None]:
    """Return ``(ConfigTarget, allowed_short_keys_or_None)`` for one preset group."""
    installation_id = context.scope.installation_id
    if group_id == PROACTIVE_GROUP:
        return ConfigTarget(installation_id, ConfigLayer.INSTALLATION), None
    role = context.role_binding.role
    bot_id = context.scope.bot_id
    if group_id in (STATE_GROUP, WARDROBE_GROUP):
        return ConfigTarget(installation_id, ConfigLayer.ROLE, role, bot_id=bot_id), None
    if group_id == LIFE_GROUP:
        if getattr(context.scope, "kind", None) is ScopeKind.PRIVATE and context.scope.is_resolved:
            return ConfigTarget(installation_id, ConfigLayer.WINDOW, role, context.scope), None
        return ConfigTarget(installation_id, ConfigLayer.ROLE, role, bot_id=bot_id), tuple(sorted(LIFE_SLEEP_FIELDS))
    return None, None


class SoulPresetService:
    """Preview and atomically apply 3-tier Soul Presets over real V2 configuration owners."""

    def __init__(self, app: Any) -> None:
        self.app = app

    def _plan_groups(
        self,
        context: Any,
        preset: SoulPresetDefinition,
        *,
        operator: Any,
        observed_at: datetime,
    ) -> tuple[list[dict[str, Any]], list[tuple[str, ConfigTarget, Any, dict[str, Any]]], str]:
        missing = validate_preset_definitions(self.app.configuration.registry)
        if missing:
            raise ConfigurationError(
                "soul_preset_unknown_fields",
                f"preset references unregistered fields: {', '.join(missing)}",
            )

        changes: list[dict[str, Any]] = []
        group_plans: list[tuple[str, ConfigTarget, Any, dict[str, Any]]] = []
        token_parts: list[list[str]] = []
        for group_id, desired in preset.groups.items():
            target, allowed_keys = _target_for_group(group_id, context)
            if target is None:
                continue
            scoped_desired = (
                {k: v for k, v in desired.items() if k in allowed_keys}
                if allowed_keys is not None else dict(desired)
            )
            if not scoped_desired:
                continue
            full_desired = {f"{group_id}.{k}": v for k, v in scoped_desired.items()}
            preview = require(self.app.configuration.preview_changes(
                operator,
                target=target,
                group_id=group_id,
                changes=full_desired,
                observed_at=observed_at,
            ))
            token_parts.append([group_id, target.key, str(preview.snapshot.edit_token)])
            layer_value = target.layer.value
            layer_label = LAYER_LABELS.get(layer_value, layer_value)
            affects_all_roles = target.layer is ConfigLayer.INSTALLATION
            patch_changes: dict[str, Any] = {}
            for short_name, _target_value in scoped_desired.items():
                field_id = f"{group_id}.{short_name}"
                before = preview.snapshot.values[field_id]
                after = preview.after[field_id].value
                changed = before != after
                changes.append({
                    "group": group_id,
                    "group_label": GROUP_LABELS.get(group_id, group_id),
                    "layer": layer_value,
                    "layer_label": layer_label,
                    "affects_all_roles": affects_all_roles,
                    "key": short_name,
                    "field_id": field_id,
                    "label": FIELD_LABELS.get(field_id, short_name),
                    "before": before,
                    "after": after,
                    "changed": changed,
                })
                if changed:
                    patch_changes[field_id] = after
            if patch_changes:
                group_plans.append((group_id, target, preview.snapshot, patch_changes))
        # Wall-clock-free composite edit_token over all persisted group snapshots.
        edit_token = digest(["soul-presets-edit-token.v1", context.key, sorted(token_parts)])
        return changes, group_plans, edit_token

    def _current_edit_token(
        self,
        context: Any,
        *,
        operator: Any,
        observed_at: datetime,
    ) -> str:
        _, _, edit_token = self._plan_groups(
            context,
            SOUL_PRESETS[DEFAULT_RECOMMENDED_PRESET],
            operator=operator,
            observed_at=observed_at,
        )
        return edit_token

    def detect_active_preset(
        self,
        context: Any,
        *,
        operator: Any,
        observed_at: datetime | None = None,
    ) -> str | None:
        now = observed_at or self.app.now()
        for preset_id in PRESET_IDS:
            preset = SOUL_PRESETS[preset_id]
            try:
                changes, _, _ = self._plan_groups(context, preset, operator=operator, observed_at=now)
            except (TaskError, ConfigurationError, ValueError):
                continue
            if changes and all(not item["changed"] for item in changes):
                return preset_id
        return None

    def status(
        self,
        context: Any,
        *,
        operator: Any,
        observed_at: datetime | None = None,
    ) -> dict[str, Any]:
        now = observed_at or self.app.now()
        active: str | None = None
        edit_token = ""
        for preset_id in PRESET_IDS:
            preset = SOUL_PRESETS[preset_id]
            try:
                changes, _, token = self._plan_groups(context, preset, operator=operator, observed_at=now)
                if not edit_token:
                    edit_token = token
            except (TaskError, ConfigurationError, ValueError):
                continue
            if active is None and changes and all(not item["changed"] for item in changes):
                active = preset_id
        return {
            "active_preset": active,
            "recommended_preset": DEFAULT_RECOMMENDED_PRESET,
            "edit_token": edit_token,
            "presets": list_presets(),
        }

    def preview(
        self,
        context: Any,
        preset_id: str,
        *,
        operator: Any,
        observed_at: datetime | None = None,
    ) -> dict[str, Any]:
        preset = get_preset(preset_id)
        now = observed_at or self.app.now()
        changes, _, edit_token = self._plan_groups(context, preset, operator=operator, observed_at=now)
        changed_items = [item for item in changes if item["changed"]]
        global_changed = [item for item in changed_items if item.get("affects_all_roles")]
        return {
            "preset_id": preset.preset_id,
            "title": preset.label,
            "label": preset.label,
            "preset": preset.summary(),
            "edit_token": edit_token,
            "changes": changed_items,
            "all_items": changes,
            "changed_count": len(changed_items),
            "global_changed_count": len(global_changed),
            "has_global_changes": bool(global_changed),
            "total_keys": len(changes),
            "already_active": len(changed_items) == 0,
        }

    def apply(
        self,
        context: Any,
        preset_id: str,
        *,
        operator: Any,
        operation_key: str = "",
        expected_edit_token: str | None = None,
        observed_at: datetime | None = None,
    ) -> dict[str, Any]:
        """Atomically apply every changed configuration group for *preset_id* with CAS locking."""
        preset = get_preset(preset_id)
        now = observed_at or self.app.now()
        op_seed = str(operation_key or "").strip() or digest([
            "soul-preset-apply", preset.preset_id, context.key, now.isoformat(),
        ])

        with ExitStack() as stack:
            stack.enter_context(self.app.runtime.transaction())
            if self.app.configuration.store is not self.app.runtime:
                stack.enter_context(self.app.configuration.store.transaction())
            changes, group_plans, live_edit_token = self._plan_groups(
                context, preset, operator=operator, observed_at=now,
            )
            if expected_edit_token is not None and str(expected_edit_token) != live_edit_token:
                raise ConfigurationError(
                    "configuration_revision_conflict",
                    "preset configuration changed concurrently; refresh preview and retry",
                )
            applied_groups: list[str] = []
            for group_id, target, snapshot, patch_changes in group_plans:
                owner_id = GROUP_OWNERS[group_id]
                op_id = f"soul-preset:{preset.preset_id}:{group_id}:{digest([op_seed, target.key, group_id])[:24]}"
                operation = OperationRef(
                    op_id,
                    owner_id,
                    target.authorization_scope,
                    VersionRef(digest([group_id, target.key]), 1),
                    op_id,
                )
                receipt = require(self.app.configuration.patch(
                    operator,
                    target=target,
                    group_id=group_id,
                    operation=operation,
                    expected_edit_token=snapshot.edit_token,
                    changes=patch_changes,
                    observed_at=now,
                ))
                if receipt.changed_fields:
                    applied_groups.append(group_id)
            next_edit_token = self._current_edit_token(context, operator=operator, observed_at=now)

        changed_items = [item for item in changes if item["changed"]]
        global_changed = [item for item in changed_items if item.get("affects_all_roles")]
        return {
            "preset_id": preset.preset_id,
            "title": preset.label,
            "label": preset.label,
            "preset": preset.summary(),
            "active_preset": preset.preset_id,
            "edit_token": next_edit_token,
            "applied_groups": applied_groups,
            "changed_count": len(changed_items),
            "global_changed_count": len(global_changed),
            "has_global_changes": bool(global_changed),
            "changes": changed_items,
        }
