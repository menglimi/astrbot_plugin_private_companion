"""Regression tests for per-field role.life cross-window inheritance after conversation rotation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.role_work.life.configuration import (
    GROUP,
    LifeConfigurationOwner,
    configuration_fields,
    values,
)
from companion_v2.storage.runtime import StorageRuntime


BASE_TIME = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
INSTALLATION_ID = "installation-life-inheritance-fixture"


def _private_target(
    conversation_id: str,
    *,
    peer_id: str = "peer-1",
    role_id: str = "role-a",
) -> ConfigTarget:
    scope = ScopeRef(
        INSTALLATION_ID,
        "chat-platform",
        ScopeKind.PRIVATE,
        peer_id,
        bot_id="bot-a",
        account_id="acc-a",
        conversation_id=conversation_id,
        session_id=peer_id,
    )
    role = SubjectRef(INSTALLATION_ID, SubjectKind.BOT, role_id)
    return ConfigTarget(INSTALLATION_ID, ConfigLayer.WINDOW, role, scope)


def _group_target(conversation_id: str, *, group_id: str = "group-1") -> ConfigTarget:
    scope = ScopeRef(
        INSTALLATION_ID,
        "chat-platform",
        ScopeKind.GROUP,
        group_id,
        bot_id="bot-a",
        account_id="acc-a",
        conversation_id=conversation_id,
        session_id=group_id,
    )
    role = SubjectRef(INSTALLATION_ID, SubjectKind.BOT, "role-a")
    return ConfigTarget(INSTALLATION_ID, ConfigLayer.WINDOW, role, scope)


def _role_target(role_id: str = "role-a") -> ConfigTarget:
    role = SubjectRef(INSTALLATION_ID, SubjectKind.BOT, role_id)
    return ConfigTarget(INSTALLATION_ID, ConfigLayer.ROLE, role, bot_id="bot-a")


class RoleLifeWindowInheritanceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = TemporaryDirectory(prefix="companion-life-inherit-", ignore_cleanup_errors=True)
        self.runtime = StorageRuntime.open(
            data_root=Path(self._tmp.name) / "runtime",
            installation_id=INSTALLATION_ID,
        )
        self.owner = LifeConfigurationOwner(self.runtime)
        self.fields = configuration_fields()

    def tearDown(self) -> None:
        self.runtime.close()
        self._tmp.cleanup()

    def _write(self, target: ConfigTarget, changes: dict, *, minutes: int = 0) -> None:
        snap = self.owner.read(target, self.fields)
        self.owner.write(
            target,
            self.fields,
            changes=changes,
            reset=(),
            expected_revision=snap.revision,
            observed_at=BASE_TIME + timedelta(minutes=minutes),
        )

    def test_writing_enabled_on_rotated_window_keeps_inherited_routine_fields(self) -> None:
        old_window = _private_target("conv-old")
        new_window = _private_target("conv-new")

        self._write(
            old_window,
            {
                GROUP + ".enabled": True,
                GROUP + ".diary_time": "23:10",
                GROUP + ".diary_style_prompt": "Write concisely in first person.",
                GROUP + ".dream_intimate_theme_enabled": True,
                GROUP + ".dream_mixed_themes_enabled": True,
                GROUP + ".dream_theme_candidates": "daily,fantasy,mystery",
                GROUP + ".rest_backlog_max_messages": 10,
                GROUP + ".rest_reply_active_windows": "00:00-07:00",
                GROUP + ".rest_reply_awake_grace_minutes": 0,
            },
            minutes=0,
        )

        # Writing only role.life.enabled on the rotated window must not drop the
        # remaining routine settings back to bare defaults.
        self._write(new_window, {GROUP + ".enabled": True}, minutes=5)

        snap = self.owner.read(new_window, self.fields)
        resolved = values(snap)
        self.assertTrue(resolved["enabled"])
        self.assertTrue(snap.fields[GROUP + ".enabled"].explicit)

        self.assertEqual(resolved["diary_time"], "23:10")
        self.assertEqual(resolved["diary_style_prompt"], "Write concisely in first person.")
        self.assertTrue(resolved["dream_intimate_theme_enabled"])
        self.assertTrue(resolved["dream_mixed_themes_enabled"])
        self.assertEqual(resolved["dream_theme_candidates"], "daily,fantasy,mystery")
        self.assertEqual(resolved["rest_backlog_max_messages"], 10)
        self.assertEqual(resolved["rest_reply_active_windows"], "00:00-07:00")
        self.assertEqual(resolved["rest_reply_awake_grace_minutes"], 0)
        self.assertFalse(snap.fields[GROUP + ".diary_time"].explicit)
        self.assertEqual(snap.fields[GROUP + ".diary_time"].source, old_window)

    def test_explicit_override_and_explicit_disable_on_new_window_win(self) -> None:
        old_window = _private_target("conv-1")
        new_window = _private_target("conv-2")

        self._write(
            old_window,
            {
                GROUP + ".enabled": True,
                GROUP + ".diary_time": "23:10",
                GROUP + ".diary_style_prompt": "Original diary style",
            },
            minutes=0,
        )
        self._write(
            new_window,
            {
                GROUP + ".enabled": False,
                GROUP + ".diary_time": "22:15",
            },
            minutes=10,
        )

        snap = self.owner.read(new_window, self.fields)
        resolved = values(snap)
        self.assertFalse(resolved["enabled"])
        self.assertTrue(snap.fields[GROUP + ".enabled"].explicit)
        self.assertEqual(resolved["diary_time"], "22:15")
        self.assertTrue(snap.fields[GROUP + ".diary_time"].explicit)
        # Unmodified field remains inherited so re-enabling preserves preferences.
        self.assertEqual(resolved["diary_style_prompt"], "Original diary style")
        self.assertFalse(snap.fields[GROUP + ".diary_style_prompt"].explicit)

        # Re-enabling later keeps both the new override and the inherited prompt.
        self._write(new_window, {GROUP + ".enabled": True}, minutes=20)
        reenabled = values(self.owner.read(new_window, self.fields))
        self.assertTrue(reenabled["enabled"])
        self.assertEqual(reenabled["diary_time"], "22:15")
        self.assertEqual(reenabled["diary_style_prompt"], "Original diary style")

    def test_multi_hop_rotation_inherits_newest_value_per_field(self) -> None:
        w1 = _private_target("conv-hop-1")
        w2 = _private_target("conv-hop-2")
        w3 = _private_target("conv-hop-3")

        self._write(
            w1,
            {
                GROUP + ".enabled": True,
                GROUP + ".diary_time": "23:10",
                GROUP + ".diary_style_prompt": "From first window",
                GROUP + ".dream_theme_candidates": "daily,retro",
            },
            minutes=0,
        )
        self._write(
            w2,
            {
                GROUP + ".enabled": True,
                GROUP + ".diary_time": "22:30",
            },
            minutes=10,
        )
        self._write(w3, {GROUP + ".enabled": True}, minutes=20)

        resolved = values(self.owner.read(w3, self.fields))
        self.assertEqual(resolved["diary_time"], "22:30")
        self.assertEqual(resolved["diary_style_prompt"], "From first window")
        self.assertEqual(resolved["dream_theme_candidates"], "daily,retro")

    def test_role_shared_fields_and_other_participants_are_strictly_isolated(self) -> None:
        w1 = _private_target("conv-a1", peer_id="peer-a")
        w2 = _private_target("conv-a2", peer_id="peer-a")
        other_peer = _private_target("conv-b1", peer_id="peer-b")
        group_win = _group_target("conv-group-1")
        role_target = _role_target()

        self._write(
            w1,
            {
                GROUP + ".enabled": True,
                GROUP + ".diary_time": "23:10",
                GROUP + ".sleep_minutes": 480,
                GROUP + ".timezone": "Europe/London",
            },
            minutes=0,
        )
        # Update role-shared sleep_minutes and timezone explicitly at the ROLE layer.
        role_snap = self.owner.read(role_target, self.fields)
        self.owner.write(
            role_target,
            self.fields,
            changes={GROUP + ".sleep_minutes": 420, GROUP + ".timezone": "Asia/Tokyo"},
            reset=(),
            expected_revision=role_snap.revision,
            observed_at=BASE_TIME + timedelta(minutes=5),
        )
        self._write(w2, {GROUP + ".enabled": True}, minutes=10)

        w2_values = values(self.owner.read(w2, self.fields))
        self.assertEqual(w2_values["diary_time"], "23:10")
        self.assertEqual(w2_values["sleep_minutes"], 420)
        self.assertEqual(w2_values["timezone"], "Asia/Tokyo")

        # Another private participant and group windows must never inherit peer-a's settings.
        other_values = values(self.owner.read(other_peer, self.fields))
        self.assertFalse(other_values["enabled"])
        self.assertEqual(other_values["diary_time"], "23:50")

        group_values = values(self.owner.read(group_win, self.fields))
        self.assertFalse(group_values["enabled"])
        self.assertEqual(group_values["diary_time"], "23:50")


if __name__ == "__main__":
    unittest.main()
