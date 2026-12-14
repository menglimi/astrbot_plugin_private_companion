"""Unit and integration tests for configurable 5-tier group debounce settings and hot-reload."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock

from tests import astrbot_data_root  # noqa: F401 - isolate SDK before host imports
from astrbot_host.group_debounce import (
    GROUP_POLICY,
    GroupDebounce,
    GroupHighIntensityQueueConfig,
    group_plain_text,
)
from companion_v2.configuration.models import ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.conversation.group_debounce_settings import (
    DEFAULTS,
    LIMITS,
    PRESET_CONFIGS,
    PRESET_MODES,
    GroupDebounceSettings,
    from_legacy_host_config,
    infer_preset,
)
from companion_v2.conversation.reply_management import ReplyManagement
from companion_v2.conversation.reply_settings import (
    GROUP,
    ReplyConfigurationOwner,
    configuration_fields,
    group_debounce_settings,
    validate,
)
from companion_v2.conversation.segmentation import SegmentationPolicy
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.storage.runtime import StorageRuntime
from tests.group_host_support import GroupFixture
from tests.test_management_access import NOW


def _group_event(text: str, message_id: str = "1", *, sender: str = "200", nickname: str = ""):
    extras: dict = {}
    part = NS(type="Plain", text=text)
    sender_obj = NS(user_id=sender, nickname=nickname or f"用户{sender}", card="")
    message = NS(
        type=NS(value="GroupMessage"),
        message=[part],
        message_id=message_id,
        sender=sender_obj,
        message_str=text,
    )
    return NS(
        message_obj=message,
        message_str=text,
        created_at=1_700_000_000,
        get_extra=lambda k, d=None: extras.get(k, d),
        set_extra=lambda k, v: extras.__setitem__(k, v),
        _extras=extras,
    )


class GroupDebounceDomainContractTests(unittest.TestCase):
    def test_five_presets_parse_and_infer_bidirectionally(self):
        self.assertEqual(
            PRESET_MODES,
            frozenset({"off", "standard", "speaker_burst", "group_burst", "smart_natural", "custom"}),
        )

        off = GroupDebounceSettings.from_preset("off")
        self.assertFalse(off.enabled)
        self.assertFalse(off.active)
        self.assertEqual(off.preset, "off")
        self.assertEqual(off.effective_preset, "off")
        self.assertIsNone(off.base_policy())
        self.assertEqual(infer_preset(**{k.removeprefix("group_debounce_").removeprefix("group_"): v
                                         for k, v in PRESET_CONFIGS["off"].items()}), "off")

        standard = GroupDebounceSettings.from_preset("standard")
        self.assertTrue(standard.enabled)
        self.assertTrue(standard.active)
        self.assertEqual(standard.preset, "standard")
        self.assertEqual((standard.min_ms, standard.max_ms, standard.total_ms), (800, 1600, 3000))
        self.assertFalse(standard.burst_enabled)
        base_pol = standard.base_policy()
        self.assertIsNotNone(base_pol)
        self.assertEqual((base_pol.min_seconds, base_pol.max_seconds, base_pol.total_seconds), (0.8, 1.6, 3.0))

        speaker = GroupDebounceSettings.from_preset("speaker_burst")
        self.assertTrue(speaker.active)
        self.assertTrue(speaker.burst_enabled)
        self.assertEqual(speaker.burst_merge_scope, "speaker")
        self.assertEqual(
            (speaker.burst_window_seconds, speaker.burst_rate_threshold,
             speaker.burst_merge_seconds, speaker.burst_max_messages),
            (10, 4, 6, 8),
        )
        self.assertEqual(
            infer_preset(
                enabled=True, min_ms=800, max_ms=1600, total_ms=3000,
                burst_enabled=True, burst_merge_scope="speaker",
                burst_window_seconds=10, burst_rate_threshold=4,
                burst_merge_seconds=6, burst_max_messages=8,
            ),
            "speaker_burst",
        )

        group_b = GroupDebounceSettings.from_preset("group_burst")
        self.assertTrue(group_b.active)
        self.assertTrue(group_b.burst_enabled)
        self.assertEqual(group_b.burst_merge_scope, "group")
        self.assertEqual(
            infer_preset(
                enabled=True, min_ms=800, max_ms=1600, total_ms=3000,
                burst_enabled=True, burst_merge_scope="group",
                burst_window_seconds=10, burst_rate_threshold=4,
                burst_merge_seconds=6, burst_max_messages=8,
            ),
            "group_burst",
        )

        # Partial preset dict expands cleanly; modifying a field infers custom.
        expanded = GroupDebounceSettings.from_values({"group_debounce_preset": "speaker_burst"})
        self.assertEqual(expanded, speaker)

        tweaked = GroupDebounceSettings.from_values({
            "group_debounce_preset": "speaker_burst",
            "group_burst_merge_seconds": 5,
        })
        self.assertEqual(tweaked.preset, "custom")
        self.assertEqual(tweaked.burst_merge_seconds, 5)
        self.assertTrue(tweaked.burst_enabled)

        # Both enabled=False and preset="off" short-circuit active -> False.
        preset_off_with_flag = GroupDebounceSettings.from_values({
            "group_debounce_enabled": True,
            "group_debounce_preset": "off",
        })
        self.assertFalse(preset_off_with_flag.active)
        self.assertEqual(preset_off_with_flag.effective_preset, "off")
        self.assertIsNone(preset_off_with_flag.base_policy())

        flag_off_with_preset = GroupDebounceSettings.from_values({
            "group_debounce_enabled": False,
            "group_debounce_preset": "speaker_burst",
        })
        self.assertFalse(flag_off_with_preset.active)
        self.assertEqual(flag_off_with_preset.effective_preset, "off")
        self.assertIsNone(flag_off_with_preset.base_policy())

    def test_boundary_and_type_validation_rejects_invalid_values(self):
        # min_ms > max_ms and max_ms > total_ms rejected.
        with self.assertRaises(ValueError):
            GroupDebounceSettings(min_ms=2000, max_ms=1500, total_ms=3000)
        with self.assertRaises(ValueError):
            GroupDebounceSettings(min_ms=800, max_ms=4000, total_ms=3000)
        with self.assertRaises(ConfigurationError):
            group_debounce_settings({"group_debounce_min_ms": 2000, "group_debounce_max_ms": 1200})
        with self.assertRaises(ConfigurationError):
            group_debounce_settings({"group_debounce_max_ms": 5000, "group_debounce_total_ms": 3000})

        # Out-of-bounds checks for every numeric field in LIMITS.
        for key, (low, high) in LIMITS.items():
            with self.subTest(key=key, case="below_min"):
                with self.assertRaises(ValueError):
                    GroupDebounceSettings.from_values({key: low - 1})
            with self.subTest(key=key, case="above_max"):
                with self.assertRaises(ValueError):
                    GroupDebounceSettings.from_values({key: high + 1})
            with self.subTest(key=key, case="bool_rejected"):
                with self.assertRaises(ValueError):
                    GroupDebounceSettings.from_values({key: True})

        # Invalid enum / bool values rejected.
        for bad in (
            {"group_debounce_enabled": 1},
            {"group_burst_enabled": "yes"},
            {"group_debounce_preset": "turbo"},
            {"group_burst_merge_scope": "everyone"},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    GroupDebounceSettings.from_values(bad)

    def test_legacy_host_config_fallback_mapping(self):
        # Missing or disabled legacy config falls back to standard.
        self.assertEqual(from_legacy_host_config(None).preset, "standard")
        self.assertEqual(from_legacy_host_config({}).preset, "standard")
        self.assertEqual(
            from_legacy_host_config({"group_high_intensity_queue": {"enabled": False}}).preset,
            "standard",
        )

        # Standard speaker / group burst defaults map to exact named presets.
        speaker = from_legacy_host_config({
            "group_high_intensity_queue": {
                "enabled": True,
                "merge_scope": "speaker",
                "burst_window_seconds": 10.0,
                "burst_rate_threshold": 4,
                "burst_merge_seconds": 6.0,
                "burst_max_messages": 8,
            }
        })
        self.assertEqual(speaker.preset, "speaker_burst")
        self.assertTrue(speaker.burst_enabled)
        self.assertEqual(speaker.burst_merge_scope, "speaker")

        group_b = from_legacy_host_config({
            "group_high_intensity_queue": {
                "enabled": True,
                "merge_scope": "group",
                "burst_window_seconds": 10.0,
                "burst_rate_threshold": 4,
                "burst_merge_seconds": 6.0,
                "burst_max_messages": 8,
            }
        })
        self.assertEqual(group_b.preset, "group_burst")
        self.assertEqual(group_b.burst_merge_scope, "group")

        # Non-default legacy numbers map losslessly to custom.
        custom = from_legacy_host_config({
            "group_high_intensity_queue": {
                "enabled": True,
                "merge_scope": "speaker",
                "burst_window_seconds": 12.0,
                "burst_rate_threshold": 5,
                "burst_merge_seconds": 5.0,
                "burst_max_messages": 6,
            }
        })
        self.assertEqual(custom.preset, "custom")
        self.assertEqual((custom.burst_window_seconds, custom.burst_rate_threshold,
                          custom.burst_merge_seconds, custom.burst_max_messages), (12, 5, 5, 6))

        # Invalid legacy config fails open to safe standard default.
        for bad_cfg in (
            {"group_high_intensity_queue": {"enabled": True, "merge_scope": "bad"}},
            {"group_high_intensity_queue": {"enabled": True, "burst_merge_seconds": float("nan")}},
            {"group_high_intensity_queue": {"enabled": True, "burst_rate_threshold": True}},
            {"group_high_intensity_queue": {"enabled": "yes"}},
        ):
            with self.subTest(bad_cfg=bad_cfg):
                fallback = from_legacy_host_config(bad_cfg)
                self.assertEqual(fallback.preset, "standard")
                self.assertFalse(fallback.burst_enabled)


class ReplyConfigurationGroupDebounceLayerTests(unittest.TestCase):
    def test_three_layer_inheritance_legacy_fallback_and_window_reset(self):
        legacy_default = from_legacy_host_config({
            "group_high_intensity_queue": {
                "enabled": True,
                "merge_scope": "group",
                "burst_window_seconds": 10.0,
                "burst_rate_threshold": 4,
                "burst_merge_seconds": 6.0,
                "burst_max_messages": 8,
            }
        })
        fields = configuration_fields(SegmentationPolicy(), False, 0)
        role = SubjectRef("inst-gd", SubjectKind.BOT, "role-1")
        role_target = ConfigTarget("inst-gd", ConfigLayer.ROLE, role, bot_id="bot-1")
        group_a = ConfigTarget(
            "inst-gd", ConfigLayer.WINDOW, role,
            ScopeRef("inst-gd", "qq", ScopeKind.GROUP, "10001", "bot-1", "acc-1", "10001", "10001"),
            bot_id="bot-1",
        )
        group_b = ConfigTarget(
            "inst-gd", ConfigLayer.WINDOW, role,
            ScopeRef("inst-gd", "qq", ScopeKind.GROUP, "10002", "bot-1", "acc-1", "10002", "10002"),
            bot_id="bot-1",
        )

        with TemporaryDirectory(prefix="companion-gd-layers-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-gd")
            try:
                owner = ReplyConfigurationOwner(runtime, group_debounce=legacy_default)

                # 1) Unconfigured role/window inherits installation legacy config losslessly.
                snap_a = owner.read(group_a, fields)
                self.assertEqual(snap_a.fields[GROUP + ".group_debounce_preset"].value, "group_burst")
                self.assertTrue(snap_a.fields[GROUP + ".group_burst_enabled"].value)
                self.assertEqual(snap_a.fields[GROUP + ".group_burst_merge_scope"].value, "group")

                # 2) Role default write overrides installation fallback for all groups.
                owner.write(
                    role_target, fields,
                    changes={GROUP + ".group_debounce_preset": "speaker_burst"},
                    reset=(), expected_revision=0, observed_at=NOW,
                )
                snap_a = owner.read(group_a, fields)
                snap_b = owner.read(group_b, fields)
                self.assertEqual(snap_a.fields[GROUP + ".group_debounce_preset"].value, "speaker_burst")
                self.assertEqual(snap_a.fields[GROUP + ".group_burst_merge_scope"].value, "speaker")
                self.assertEqual(snap_b.fields[GROUP + ".group_debounce_preset"].value, "speaker_burst")

                # 3) Window override on group B -> "off"; group A -> custom min_ms=500.
                owner.write(
                    group_b, fields,
                    changes={GROUP + ".group_debounce_preset": "off"},
                    reset=(), expected_revision=snap_b.revision, observed_at=NOW,
                )
                owner.write(
                    group_a, fields,
                    changes={GROUP + ".group_debounce_min_ms": 500},
                    reset=(), expected_revision=snap_a.revision, observed_at=NOW,
                )
                snap_a2 = owner.read(group_a, fields)
                snap_b2 = owner.read(group_b, fields)
                self.assertEqual(snap_a2.fields[GROUP + ".group_debounce_preset"].value, "custom")
                self.assertEqual(snap_a2.fields[GROUP + ".group_debounce_min_ms"].value, 500)
                self.assertTrue(snap_a2.fields[GROUP + ".group_burst_enabled"].value)
                self.assertEqual(snap_b2.fields[GROUP + ".group_debounce_preset"].value, "off")
                self.assertFalse(group_debounce_settings(
                    {k.removeprefix(GROUP + "."): v.value for k, v in snap_b2.fields.items()}
                ).active)

                # 4) Invalid min_ms > max_ms is rejected by preview_set and write.
                with self.assertRaises(ConfigurationError):
                    owner.preview_set(
                        group_a, fields,
                        changes={GROUP + ".group_debounce_min_ms": 2500, GROUP + ".group_debounce_max_ms": 1500},
                    )

                # 5) Resetting group B window override restores role default (speaker_burst).
                owner.write(
                    group_b, fields,
                    changes={},
                    reset=tuple(GROUP + "." + key for key in DEFAULTS),
                    expected_revision=snap_b2.revision,
                    observed_at=NOW,
                )
                snap_b3 = owner.read(group_b, fields)
                self.assertEqual(snap_b3.fields[GROUP + ".group_debounce_preset"].value, "speaker_burst")
                self.assertTrue(snap_b3.fields[GROUP + ".group_burst_enabled"].value)
            finally:
                runtime.close()

    def test_off_preset_persists_disabled_switch_and_explicit_restore_is_lossless(self):
        fields = configuration_fields(SegmentationPolicy(), False, 0)
        role = SubjectRef("inst-gd", SubjectKind.BOT, "role-1")
        group = ConfigTarget(
            "inst-gd", ConfigLayer.WINDOW, role,
            ScopeRef("inst-gd", "qq", ScopeKind.GROUP, "10003", "bot-1", "acc-1", "10003", "10003"),
            bot_id="bot-1",
        )
        concrete = tuple(key for key in DEFAULTS if key != "group_debounce_preset")
        with TemporaryDirectory(prefix="companion-gd-off-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-gd")
            try:
                owner = ReplyConfigurationOwner(runtime)
                snap = owner.read(group, fields)
                # "off" now writes the disabled switch instead of leaving enabled=True behind.
                owner.write(group, fields, changes={GROUP + ".group_debounce_preset": "off"},
                            reset=(), expected_revision=snap.revision, observed_at=NOW)
                snap = owner.read(group, fields)
                self.assertEqual(snap.fields[GROUP + ".group_debounce_preset"].value, "off")
                self.assertIs(snap.fields[GROUP + ".group_debounce_enabled"].value, False)

                # A user's hand-tuned timings survive a preset round trip when the undo
                # restores every concrete key alongside the preset label.
                owner.write(group, fields, changes={GROUP + ".group_debounce_preset": "standard",
                                                    GROUP + ".group_debounce_min_ms": 1200,
                                                    GROUP + ".group_debounce_max_ms": 2400},
                            reset=(), expected_revision=snap.revision, observed_at=NOW)
                custom = owner.read(group, fields)
                self.assertEqual(custom.fields[GROUP + ".group_debounce_preset"].value, "custom")
                before = {key: custom.fields[GROUP + "." + key].value for key in concrete}
                owner.write(group, fields, changes={GROUP + ".group_debounce_preset": "smart_natural"},
                            reset=(), expected_revision=custom.revision, observed_at=NOW)
                upgraded = owner.read(group, fields)
                self.assertEqual(upgraded.fields[GROUP + ".group_debounce_min_ms"].value, 2000)
                owner.write(group, fields,
                            changes={GROUP + ".group_debounce_preset": "custom",
                                     **{GROUP + "." + key: value for key, value in before.items()}},
                            reset=(), expected_revision=upgraded.revision, observed_at=NOW)
                restored = owner.read(group, fields)
                self.assertEqual({key: restored.fields[GROUP + "." + key].value for key in concrete}, before)
                self.assertEqual(restored.fields[GROUP + ".group_debounce_preset"].value, "custom")
            finally:
                runtime.close()


class GroupDebounceMultiGroupIsolationTests(unittest.IsolatedAsyncioTestCase):
    async def test_group_a_speaker_burst_and_group_b_off_isolated_in_single_instance(self):
        now = [0.0]
        manager = GroupDebounce(clock=lambda: now[0])

        policy_a = manager.resolve_target_policy("group-a", GroupDebounceSettings.from_preset("speaker_burst"))
        policy_b = manager.resolve_target_policy("group-b", GroupDebounceSettings.from_preset("off"))
        policy_c = manager.resolve_target_policy("group-c", GroupDebounceSettings.from_values({
            "group_debounce_preset": "custom",
            "group_debounce_min_ms": 300,
            "group_debounce_max_ms": 600,
            "group_debounce_total_ms": 1200,
            "group_burst_enabled": False,
        }))

        self.assertTrue(policy_a.enabled)
        self.assertTrue(policy_a.high_intensity.enabled)
        self.assertEqual(policy_a.high_intensity.merge_scope, "speaker")
        self.assertFalse(policy_b.enabled)
        self.assertIsNone(policy_b.policy)
        self.assertTrue(policy_c.enabled)
        self.assertEqual((policy_c.policy.min_seconds, policy_c.policy.max_seconds, policy_c.policy.total_seconds),
                         (0.3, 0.6, 1.2))

        # Group B ("off") passes straight through with 0 pending state and 0 rate tracking.
        ev_b1 = _group_event("立刻回我", "b-1", sender="u-b")
        manager.observe("group-b", "u-b", eligible=True, event_id="b-1",
                        policy=policy_b.policy, high_intensity=policy_b.high_intensity)
        res_b1 = manager.reserve_group("group-b", "u-b", ev_b1, "立刻回我", event_id="b-1",
                                       policy=policy_b.policy, high_intensity=policy_b.high_intensity)
        # Passing policy=None falls back to instance default; passing disabled policy explicitly bypasses!
        self.assertIsNotNone(res_b1)  # when caller did not check policy_b.enabled
        await manager.abort(res_b1, event=ev_b1)

        # Explicit disabled Policy also short-circuits reserve_group directly to None.
        disabled_pol = GroupDebounceSettings.from_preset("standard").base_policy()
        from companion_v2.conversation.private_debounce import Policy
        off_pol = Policy(enabled=False, min_seconds=0.8, max_seconds=1.6, total_seconds=3.0)
        res_b_off = manager.reserve_group("group-b", "u-b", ev_b1, "立刻回我", event_id="b-2",
                                          policy=off_pol, high_intensity=policy_b.high_intensity)
        self.assertIsNone(res_b_off)
        self.assertEqual(manager.recent_group_rate("group-b", high_intensity=policy_a.high_intensity), 0)

        # Warm up Group A above speaker_burst threshold (4 msgs in 10s).
        for idx in range(4):
            now[0] += 0.1
            manager.observe("group-a", f"peer-{idx}", eligible=False, event_id=f"warm-{idx}",
                            policy=policy_a.policy, high_intensity=policy_a.high_intensity)
        self.assertTrue(manager.is_high_intensity("group-a", high_intensity=policy_a.high_intensity))
        self.assertFalse(manager.is_high_intensity("group-c", high_intensity=policy_c.high_intensity))

        # Group A enters 6s speaker-scoped burst while Group C uses its own 0.3s-0.6s custom policy.
        ev_a1 = _group_event("第一句", "a-1", sender="u-1")
        ev_a2 = _group_event("另一人的话", "a-2", sender="u-2")
        ev_c1 = _group_event("自定义窗口", "c-1", sender="u-3")
        res_a1 = manager.reserve_group("group-a", "u-1", ev_a1, "第一句", event_id="a-1",
                                       policy=policy_a.policy, high_intensity=policy_a.high_intensity)
        res_a2 = manager.reserve_group("group-a", "u-2", ev_a2, "另一人的话", event_id="a-2",
                                       policy=policy_a.policy, high_intensity=policy_a.high_intensity)
        res_c1 = manager.reserve_group("group-c", "u-3", ev_c1, "自定义窗口", event_id="c-1",
                                       policy=policy_c.policy, high_intensity=policy_c.high_intensity)

        self.assertEqual(res_a1.key, "group-a\x00u-1")
        self.assertEqual(res_a2.key, "group-a\x00u-2")
        self.assertEqual(res_a1.pending.policy.min_seconds, 6.0)
        self.assertEqual(res_a2.pending.policy.min_seconds, 6.0)
        self.assertEqual(res_c1.pending.policy.min_seconds, 0.3)
        self.assertEqual(res_c1.pending.policy.max_seconds, 0.6)

        # Hot-switching Group A to off flushes its pending buckets without disturbing Group C.
        manager.flush_target("group-a")
        self.assertEqual(await manager.wait_for_quiet(res_a1, ev_a1), "ready")
        self.assertEqual(await manager.wait_for_quiet(res_a2, ev_a2), "ready")
        self.assertTrue(manager.has_active(res_c1.key))

        await manager.close()


class GroupDebounceHotReloadIntegrationTests(GroupFixture, unittest.IsolatedAsyncioTestCase):
    async def test_controller_hot_reads_per_group_window_and_role_overrides(self):
        await self.start_host()
        session = self.controller.session
        app = session.application
        target_a = self.controller.settings.target("group-a")
        target_b = self.controller.settings.target("group-b")

        ev_a = self.group_event(target="group-a", identifier="h-1", sender="201", text="在吗")
        ev_b = self.group_event(target="group-b", identifier="h-2", sender="201", text="在吗")

        # Default resolves to standard on both groups and executes SQLite read off the main event-loop thread.
        import threading
        caller_thread = threading.get_ident()
        read_threads: list[int] = []
        reply_owner = app.configuration._owners["conversation.presentation"]
        orig_read = reply_owner.read

        def _tracked_read(*args, **kwargs):
            read_threads.append(threading.get_ident())
            return orig_read(*args, **kwargs)

        reply_owner.read = _tracked_read
        try:
            initial_a = await self.controller.group_debounce_settings_for_event(ev_a, target_a)
            initial_b = await self.controller.group_debounce_settings_for_event(ev_b, target_b)
        finally:
            reply_owner.read = orig_read
        self.assertEqual(len(read_threads), 2)
        self.assertTrue(all(tid != caller_thread for tid in read_threads),
                        "group_debounce_settings_for_event must offload SQLite read off the asyncio main thread")
        self.assertIsNotNone(initial_a)
        self.assertEqual(initial_a.preset, "standard")
        self.assertEqual(initial_b.preset, "standard")

        # Save per-group overrides through ReplyManagement (exact WebUI write path).
        ctx_a = session.authority.groups.select(
            target_a, (await session.bridge.capture_text_only(ev_a)).unwrap()
        )
        ctx_b = session.authority.groups.select(
            target_b, (await session.bridge.capture_text_only(ev_b)).unwrap()
        )
        from astrbot_host.management_identity import dashboard_operator
        operator = dashboard_operator(session.runtime, "admin", at=session.now())

        mgr_a = ReplyManagement(
            app,
            target=ConfigTarget(
                ctx_a.scope.installation_id, ConfigLayer.WINDOW, ctx_a.role_binding.role, ctx_a.scope
            ),
            layer=ConfigLayer.WINDOW,
        )
        st_a = mgr_a.status(operator).unwrap()
        res_a = mgr_a.configure(operator, {
            "operation_key": "set-group-a-speaker-burst",
            "edit_token": st_a["edit_token"],
            "changes": {"group_debounce_preset": "speaker_burst"},
        })
        self.assertTrue(res_a.is_success, res_a.failure)

        mgr_b = ReplyManagement(
            app,
            target=ConfigTarget(
                ctx_b.scope.installation_id, ConfigLayer.WINDOW, ctx_b.role_binding.role, ctx_b.scope
            ),
            layer=ConfigLayer.WINDOW,
        )
        st_b = mgr_b.status(operator).unwrap()
        res_b = mgr_b.configure(operator, {
            "operation_key": "set-group-b-off",
            "edit_token": st_b["edit_token"],
            "changes": {"group_debounce_preset": "off"},
        })
        self.assertTrue(res_b.is_success, res_b.failure)

        # Next group message immediately sees the hot-reloaded policies without restart!
        hot_a = await self.controller.group_debounce_settings_for_event(ev_a, target_a)
        hot_b = await self.controller.group_debounce_settings_for_event(ev_b, target_b)
        self.assertEqual(hot_a.preset, "speaker_burst")
        self.assertTrue(hot_a.active)
        self.assertTrue(hot_a.burst_enabled)
        self.assertEqual(hot_a.burst_merge_scope, "speaker")

        self.assertEqual(hot_b.preset, "off")
        self.assertFalse(hot_b.active)
        self.assertIsNone(hot_b.base_policy())

        # Resetting group B window override immediately restores role default ("standard").
        reset_b = mgr_b.reset_window_overrides(operator, {"operation_key": "reset-b-window"})
        self.assertTrue(reset_b.is_success, reset_b.failure)
        after_reset_b = await self.controller.group_debounce_settings_for_event(ev_b, target_b)
        self.assertEqual(after_reset_b.preset, "standard")
        self.assertTrue(after_reset_b.active)

    async def test_main_group_intake_short_circuits_zero_overhead_when_off(self):
        from unittest.mock import patch
        from tests.test_main_no_reply import ENTRY

        for label, cfg in (
            ("preset_off", GroupDebounceSettings.from_preset("off")),
            ("enabled_false", GroupDebounceSettings.from_values({"group_debounce_enabled": False})),
        ):
            with self.subTest(case=label):
                plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
                plugin.config = {}
                plugin._group_debounce = None
                called_candidate = AsyncMock(return_value=NS(failure=NS(code="host_text_invalid")))
                plugin.staging = NS(
                    claims=lambda _ev: True,
                    target_for_event=lambda _ev: NS(target_id="group-off"),
                    now=lambda: datetime(2026, 12, 6, tzinfo=timezone.utc),
                    runtime=None,
                    group_debounce_settings_for_event=AsyncMock(return_value=cfg),
                    group_reply_candidate=called_candidate,
                )
                plugin._claims_target = lambda _ev: True
                plugin._origin_key_for_event = lambda _ev: "group-off"
                plugin._record_no_reply = Mock()

                ev = _group_event("你好呀", f"off-{label}", sender="200")
                ev.platform_meta = NS(name="aiocqhttp")
                ev.stop_event = Mock()
                ev.set_result = Mock()

                with patch.object(ENTRY, "receive_zero_token_command", AsyncMock(return_value=None)), \
                     patch.object(ENTRY, "receive_group_llm_command", AsyncMock(return_value=None)), \
                     patch.object(ENTRY, "group_event_route", return_value=NS(sender_id="200")):
                    await plugin.receive_companion_message(ev)

                # Zero overhead: GroupDebounce was never even instantiated, and candidate ran directly!
                self.assertIsNone(plugin._group_debounce)
                called_candidate.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
