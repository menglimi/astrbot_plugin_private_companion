"""Regression tests for Issue #1545: legacy window-layer proactive.contact cleanup,
setup_api reset without tombstones, sibling _pauses() guard, and honest layer inspector.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from companion_v2.configuration.layer_service import ConfigurationLayerService
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.configuration.service import ConfigurationService
from companion_v2.configuration.store import open_configuration_store
from companion_v2.foundation.refs import (
    OperationRef,
    ScopeKind,
    ScopeRef,
    SubjectKind,
    SubjectRef,
    VersionRef,
)
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, AuthorizationTier
from companion_v2.identity_policy.object_access import ObjectAccessPolicy
from companion_v2.identity_policy.personas import ConversationRoute, PersonaDirectory
from companion_v2.identity_policy.repository import PersistentIdentityDirectory
from companion_v2.proactive.configuration import (
    GROUP,
    ContactConfigurationOwner,
    configuration_fields,
    target_for,
)
from companion_v2.proactive.management import ContactManagement
from companion_v2.proactive.rhythm_configuration import (
    LEGACY_CONTACT_OPERATION_PREFIX,
    LEGACY_WINDOW_SHARED_CLEANUP_KEY,
    TEMPORARY_CONTACT_OPERATION_PREFIX,
    WINDOW_CONTACT_OPERATION_PREFIX,
    cleanup_legacy_window_shared_contact_values,
    is_superseded_legacy_window_contact_field,
    migrate_legacy_intensity,
    superseded_legacy_window_contact_fields,
)
from companion_v2.relationships.private_management import PrivateMemberSettings
from companion_v2.storage.runtime import StorageRuntime
from tests.proactive_support import ContactFixture
from tests.test_management_access import NOW


def _patch_with_op(config: ConfigurationService, actor, target: ConfigTarget, changes: dict, op_id: str, at: datetime):
    snap = config.read(actor, target=target, group_id=GROUP, observed_at=at).unwrap()
    return config.patch(
        actor,
        target=target,
        group_id=GROUP,
        operation=OperationRef(op_id, GROUP, target.authorization_scope, VersionRef(op_id, 1), op_id),
        expected_edit_token=snap.edit_token,
        changes={GROUP + "." + key: value for key, value in changes.items()},
        observed_at=at,
    ).unwrap()


class PureSupersededLegacyHelperTests(unittest.TestCase):
    def test_is_superseded_legacy_window_contact_field_boundaries(self):
        self.assertTrue(
            is_superseded_legacy_window_contact_field(
                layer="window",
                field_id="proactive.contact.enabled",
                operation_id="contact-config:abc123",
                is_private_operation=False,
                has_superseding_ancestor=True,
            )
        )
        self.assertTrue(
            is_superseded_legacy_window_contact_field(
                layer="window",
                field_id="proactive.contact.interval_seconds",
                operation_id="proactive.contact-config:legacy999",
                is_private_operation=False,
                has_superseding_ancestor=True,
            )
        )
        # Non-window layers are never flagged.
        for layer in ("installation", "role", "relationship", "scope"):
            self.assertFalse(
                is_superseded_legacy_window_contact_field(
                    layer=layer,
                    field_id="proactive.contact.enabled",
                    operation_id="contact-config:abc",
                    is_private_operation=False,
                    has_superseding_ancestor=True,
                )
            )
        # Non-shared rhythm fields are never flagged (e.g., news / note / pause_until).
        for field_id in ("proactive.contact.note", "proactive.contact.news_share_enabled", "proactive.contact.pause_until"):
            self.assertFalse(
                is_superseded_legacy_window_contact_field(
                    layer="window",
                    field_id=field_id,
                    operation_id="contact-config:abc",
                    is_private_operation=False,
                    has_superseding_ancestor=True,
                )
            )
        # Private overrides, unsuperseded rows, window-config prefix, or missing op_id stay False.
        self.assertFalse(
            is_superseded_legacy_window_contact_field(
                layer="window",
                field_id="proactive.contact.enabled",
                operation_id="proactive.contact-config:priv",
                is_private_operation=True,
                has_superseding_ancestor=True,
            )
        )
        self.assertFalse(
            is_superseded_legacy_window_contact_field(
                layer="window",
                field_id="proactive.contact.enabled",
                operation_id="contact-config:abc",
                is_private_operation=False,
                has_superseding_ancestor=False,
            )
        )
        self.assertFalse(
            is_superseded_legacy_window_contact_field(
                layer="window",
                field_id="proactive.contact.enabled",
                operation_id="proactive.contact-window-config:abc",
                is_private_operation=False,
                has_superseding_ancestor=True,
            )
        )
        self.assertFalse(
            is_superseded_legacy_window_contact_field(
                layer="window",
                field_id="proactive.contact.enabled",
                operation_id=None,
                is_private_operation=False,
                has_superseding_ancestor=True,
            )
        )
        # Strict prefix filtering for startup cleanup excludes proactive.contact-config:.
        self.assertFalse(
            is_superseded_legacy_window_contact_field(
                layer="window",
                field_id="proactive.contact.enabled",
                operation_id="proactive.contact-config:legacy",
                is_private_operation=False,
                has_superseding_ancestor=True,
                prefixes=(TEMPORARY_CONTACT_OPERATION_PREFIX,),
            )
        )


class LegacyWindowCleanupAndInspectorTests(ContactFixture, unittest.IsolatedAsyncioTestCase):
    def _clear_cleanup_marker(self, store: StorageRuntime) -> None:
        with store.transaction() as conn:
            conn.execute("DELETE FROM runtime_metadata WHERE key = ?", (LEGACY_WINDOW_SHARED_CLEANUP_KEY,))

    async def test_startup_cleanup_prunes_only_superseded_contact_config_shared_fields_and_keeps_audit(self):
        app = await self.enabled()
        window_target = target_for(self.contact_context())
        install_target = window_target.chain()[0]
        other_window = target_for(self.other_window_context())
        other_rel = other_window.chain()[2]
        store = app.configuration.store

        # Window 1: contact-config: writes both shared rhythm fields and non-shared fields.
        _patch_with_op(
            app.configuration, self.core, window_target,
            {"enabled": False, "interval_seconds": 1800, "note": "保留备注", "news_share_enabled": True},
            TEMPORARY_CONTACT_OPERATION_PREFIX + "win1-legacy",
            self.clock.now(),
        )
        # Installation explicitly supersedes enabled & interval_seconds (not quiet_start).
        self.clock.advance(timedelta(seconds=1))
        _patch_with_op(
            app.configuration, self.core, install_target,
            {"enabled": True, "interval_seconds": 3600},
            LEGACY_CONTACT_OPERATION_PREFIX + "install-global",
            self.clock.now(),
        )
        # Window 1 also has an unsuperseded shared field (quiet_start has no installation/relationship row).
        self.clock.advance(timedelta(seconds=1))
        _patch_with_op(
            app.configuration, self.core, window_target,
            {"quiet_start": "22:15"},
            TEMPORARY_CONTACT_OPERATION_PREFIX + "win1-unsuperseded",
            self.clock.now(),
        )
        # Window 2: superseded by relationship (quiet_end has relationship row, no installation row).
        self.clock.advance(timedelta(seconds=1))
        _patch_with_op(
            app.configuration, self.core, other_window,
            {"quiet_end": "06:30"},
            TEMPORARY_CONTACT_OPERATION_PREFIX + "win2-rel-superseded",
            self.clock.now(),
        )
        self.clock.advance(timedelta(seconds=1))
        _patch_with_op(
            app.configuration, self.core, other_rel,
            {"quiet_end": "07:15"},
            LEGACY_CONTACT_OPERATION_PREFIX + "rel-explicit",
            self.clock.now(),
        )

        # Snapshot audit ledger before cleanup — must remain 100% untouched.
        changes_before = store.read_all(
            "SELECT operation_id, target_key, group_id, changed, result_json FROM configuration_changes ORDER BY sequence",
            (),
        )
        self._clear_cleanup_marker(store)
        # Verify migrate_legacy_intensity still triggers cleanup even when legacy-intensity.v1 is already recorded!
        self.assertIsNotNone(
            store.read_one("SELECT value FROM runtime_metadata WHERE key = ?", ("proactive.contact.legacy-intensity.v1",))
        )
        migrate_legacy_intensity(app.runtime)

        # Superseded shared fields deleted from configuration_values.
        for tgt, fid in (
            (window_target, GROUP + ".enabled"),
            (window_target, GROUP + ".interval_seconds"),
            (other_window, GROUP + ".quiet_end"),
        ):
            self.assertIsNone(
                store.read_one(
                    "SELECT value_json FROM configuration_values WHERE target_key = ? AND field_id = ?",
                    (tgt.key, fid),
                ),
                f"{fid} on {tgt.key} should have been pruned",
            )
        # Non-shared fields and unsuperseded shared fields preserved intact.
        for fid, expected in (
            (GROUP + ".note", "保留备注"),
            (GROUP + ".news_share_enabled", True),
            (GROUP + ".quiet_start", "22:15"),
        ):
            row = store.read_one(
                "SELECT value_json FROM configuration_values WHERE target_key = ? AND field_id = ?",
                (window_target.key, fid),
            )
            self.assertIsNotNone(row, f"{fid} must be preserved")
            self.assertEqual(json.loads(row["value_json"]), expected)

        # Audit ledger untouched.
        changes_after = store.read_all(
            "SELECT operation_id, target_key, group_id, changed, result_json FROM configuration_changes ORDER BY sequence",
            (),
        )
        self.assertEqual(changes_before, changes_after)

        # Marker recorded and second call is strictly idempotent (returns 0 even if new row exists).
        marker = store.read_one(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            (LEGACY_WINDOW_SHARED_CLEANUP_KEY,),
        )
        self.assertEqual(marker["value"], "1")
        self.clock.advance(timedelta(seconds=1))
        _patch_with_op(
            app.configuration, self.core, window_target,
            {"enabled": False},
            TEMPORARY_CONTACT_OPERATION_PREFIX + "post-cleanup-new",
            self.clock.now(),
        )
        self.assertEqual(cleanup_legacy_window_shared_contact_values(app.runtime), 0)
        self.assertIsNotNone(
            store.read_one(
                "SELECT value_json FROM configuration_values WHERE target_key = ? AND field_id = ?",
                (window_target.key, GROUP + ".enabled"),
            )
        )

    async def test_startup_cleanup_preserves_private_window_overrides_and_legacy_public_prefix(self):
        app = await self.enabled()
        context = self.contact_context()
        window_target = target_for(context)
        install_target = window_target.chain()[0]
        other_window = target_for(self.other_window_context())
        store = app.configuration.store

        # Installation enables proactive contact globally.
        _patch_with_op(
            app.configuration, self.core, install_target,
            {"enabled": True},
            LEGACY_CONTACT_OPERATION_PREFIX + "install-on",
            self.clock.now(),
        )
        # Window 1: legitimate PrivateMemberSettings override (enabled=False).
        self.clock.advance(timedelta(seconds=1))
        member_editor = PrivateMemberSettings(app, context)
        status = member_editor.status(self.core).unwrap()
        member_editor.configure(
            self.core,
            {
                "operation_key": "private-window-disable",
                "sections": {
                    "contact": {
                        "edit_token": status["sections"]["contact"]["edit_token"],
                        "changes": {"enabled": False},
                    }
                },
            },
        ).unwrap()
        # Window 2: legacy public proactive.contact-config: row (not contact-config:).
        self.clock.advance(timedelta(seconds=1))
        _patch_with_op(
            app.configuration, self.core, other_window,
            {"enabled": False},
            LEGACY_CONTACT_OPERATION_PREFIX + "old-public-win2",
            self.clock.now(),
        )

        self._clear_cleanup_marker(store)
        deleted = cleanup_legacy_window_shared_contact_values(app.runtime)
        self.assertEqual(deleted, 0)
        # Private override still exists and takes effect over installation!
        self.assertFalse(self.preferences(app, context).values["enabled"])
        self.assertIsNotNone(
            store.read_one(
                "SELECT value_json FROM configuration_values WHERE target_key = ? AND field_id = ?",
                (window_target.key, GROUP + ".enabled"),
            )
        )
        # Legacy proactive.contact-config: row untouched by contact-config: cleanup.
        self.assertIsNotNone(
            store.read_one(
                "SELECT value_json FROM configuration_values WHERE target_key = ? AND field_id = ?",
                (other_window.key, GROUP + ".enabled"),
            )
        )

    def test_startup_cleanup_works_on_split_configuration_only_side_store(self):
        with TemporaryDirectory(prefix="companion-1545-split-") as tmp:
            root = Path(tmp) / "runtime"
            runtime = StorageRuntime.open(data_root=root, installation_id="inst-split-1545")
            try:
                identity = PersistentIdentityDirectory(runtime)
                policy = ObjectAccessPolicy(runtime)
                personas = PersonaDirectory(runtime)
                principal = AuthenticatedHostPrincipal("inst-split-1545", "astrbot", "qq", "admin-1")
                admin = SubjectRef("inst-split-1545", SubjectKind.HUMAN, "human-admin")
                role = SubjectRef("inst-split-1545", SubjectKind.BOT, "role-1")
                scope = ScopeRef(
                    "inst-split-1545", "qq", ScopeKind.PRIVATE, "10001",
                    bot_id="bot-1", account_id="acc-1", conversation_id="conv-1", session_id="sess-1",
                )
                identity.bind(binding_id="b-1", principal=principal, subject=admin, valid_from=NOW, expected_revision=1)
                policy.set_tier(admin, AuthorizationTier.CORE, expected_revision=policy.revision, observed_at=NOW)
                personas.register_route(ConversationRoute(scope, user=admin), observed_at=NOW)
                identity.bind_role(scope=scope, role=role, expected_revision=0)
                actor = identity.resolve_authenticated(principal, observed_at=NOW).unwrap()

                side_store = open_configuration_store(runtime)
                self.assertIsNotNone(side_store)
                self.assertTrue(getattr(side_store, "_configuration_only", False))

                registry = FieldRegistry(version="split.v1", fields=configuration_fields())
                config = ConfigurationService(
                    runtime, registry, store=side_store, owners=(ContactConfigurationOwner(runtime),)
                )
                win_target = ConfigTarget("inst-split-1545", ConfigLayer.WINDOW, role, scope, subject=admin)
                install_target = win_target.chain()[0]
                for idx, tgt in enumerate((install_target, win_target)):
                    for cap in ("configuration.read", "configuration.write"):
                        identity.issue_grant(
                            grant_id=f"split-g-{idx}-{cap}",
                            subject=admin,
                            scope=tgt.authorization_scope,
                            capability=cap,
                            tier=AuthorizationTier.CORE,
                            valid_from=NOW,
                            expected_revision=identity.revision,
                        )
                _patch_with_op(config, actor, win_target, {"enabled": False}, "contact-config:split-old", NOW)
                _patch_with_op(
                    config, actor, install_target, {"enabled": True},
                    "proactive.contact-config:split-install", NOW + timedelta(seconds=1),
                )

                # Run migrate_legacy_intensity directly against configuration_only side_store (as CompanionApplication does).
                migrate_legacy_intensity(side_store)

                self.assertIsNone(
                    side_store.read_one(
                        "SELECT value_json FROM configuration_values WHERE target_key = ? AND field_id = ?",
                        (win_target.key, GROUP + ".enabled"),
                    )
                )
                # Audit row still present.
                self.assertIsNotNone(
                    side_store.read_one(
                        "SELECT operation_id FROM configuration_changes WHERE operation_id = ?",
                        ("contact-config:split-old",),
                    )
                )
            finally:
                runtime.close()

    async def test_sibling_pauses_guard_ignores_superseded_legacy_contact_config_pause(self):
        app = await self.enabled()
        context = self.contact_context()
        window_target = target_for(context)
        install_target = window_target.chain()[0]

        # Seed a legacy contact-config: pause_until far in the future on window.
        stale_until = (NOW + timedelta(hours=6)).isoformat()
        _patch_with_op(
            app.configuration, self.core, window_target,
            {"pause_until": stale_until},
            TEMPORARY_CONTACT_OPERATION_PREFIX + "stale-pause",
            self.clock.now(),
        )
        # Before installation/relationship sets pause_until, the window pause still applies.
        self.assertEqual(self.preferences(app, context).reason("chat"), "proactive_paused")

        # Once installation explicitly clears pause_until (""), the stale contact-config: window pause is ignored!
        self.clock.advance(timedelta(seconds=1))
        _patch_with_op(
            app.configuration, self.core, install_target,
            {"enabled": True, "pause_until": ""},
            LEGACY_CONTACT_OPERATION_PREFIX + "install-clear-pause",
            self.clock.now(),
        )
        prefs = self.preferences(app, context)
        self.assertEqual(prefs.values["pause_until"], "")
        self.assertIsNone(prefs.reason("chat"))
        self.assertEqual(prefs.snapshot.fields[GROUP + ".pause_until"].source, install_target)

        # A legitimate private window override pause still takes effect over installation!
        self.clock.advance(timedelta(seconds=1))
        private_until = (NOW + timedelta(hours=2)).isoformat()
        member_editor = PrivateMemberSettings(app, context)
        status = member_editor.status(self.core).unwrap()
        member_editor.configure(
            self.core,
            {
                "operation_key": "private-window-pause",
                "sections": {
                    "contact": {
                        "edit_token": status["sections"]["contact"]["edit_token"],
                        "changes": {"pause_until": private_until},
                    }
                },
            },
        ).unwrap()
        prefs_after = self.preferences(app, context)
        self.assertEqual(prefs_after.values["pause_until"], private_until)
        self.assertEqual(prefs_after.reason("chat"), "proactive_paused")

    async def test_layer_inspector_flags_superseded_legacy_window_rows_honestly(self):
        app = await self.enabled()
        ctx_only_legacy = self.contact_context()
        ctx_mixed = self.other_window_context()
        win_legacy = target_for(ctx_only_legacy)
        win_mixed = target_for(ctx_mixed)
        install_target = win_legacy.chain()[0]
        rel_mixed = win_mixed.chain()[2]
        layer_svc = ConfigurationLayerService(app.runtime, app.configuration)

        # Grant global configuration read/write on installation for ConfigurationLayerService.
        for cap in ("configuration.read", "configuration.write"):
            self.grant(self.core, install_target.authorization_scope, cap)

        # Installation enables proactive.contact.enabled=True.
        _patch_with_op(
            app.configuration, self.core, install_target,
            {"enabled": True},
            LEGACY_CONTACT_OPERATION_PREFIX + "install-enabled",
            self.clock.now(),
        )
        # Window 1: ONLY superseded contact-config: enabled=False.
        self.clock.advance(timedelta(seconds=1))
        _patch_with_op(
            app.configuration, self.core, win_legacy,
            {"enabled": False},
            TEMPORARY_CONTACT_OPERATION_PREFIX + "legacy-only-window",
            self.clock.now(),
        )
        # Window 2: MIXED — superseded legacy proactive.contact-config: interval_seconds + active note.
        self.clock.advance(timedelta(seconds=1))
        _patch_with_op(
            app.configuration, self.core, rel_mixed,
            {"interval_seconds": 1200},
            LEGACY_CONTACT_OPERATION_PREFIX + "rel-interval",
            self.clock.now(),
        )
        self.clock.advance(timedelta(seconds=1))
        _patch_with_op(
            app.configuration, self.core, win_mixed,
            {"interval_seconds": 7200, "note": "有效备注"},
            LEGACY_CONTACT_OPERATION_PREFIX + "legacy-mixed-window",
            self.clock.now(),
        )

        # Verify pure store helper sees both windows accurately.
        superseded_map = superseded_legacy_window_contact_fields(app.runtime, store=app.configuration.store)
        self.assertEqual(superseded_map[win_legacy.key][GROUP + ".enabled"]["superseded_by"], "installation")
        self.assertEqual(superseded_map[win_mixed.key][GROUP + ".interval_seconds"]["superseded_by"], "relationship")
        self.assertNotIn(GROUP + ".note", superseded_map[win_mixed.key])

        # list_layers(): Window 1 -> ignored_legacy; Window 2 -> active with partial note.
        listed = layer_svc.list_layers(self.core, observed_at=self.clock.now()).unwrap()
        by_key = {item["target_key"]: item for item in listed["layers"]}

        item_legacy = by_key[win_legacy.key]
        self.assertEqual(item_legacy["status"], "ignored_legacy")
        self.assertIn("已被全局/个人设置覆盖，当前不生效", item_legacy["status_reason"])
        self.assertEqual(item_legacy["ignored_legacy_field_count"], 1)
        self.assertEqual(item_legacy["ignored_legacy_fields"], [GROUP + ".enabled"])
        self.assertEqual(listed["summary"]["ignored_legacy"], 1)

        item_mixed = by_key[win_mixed.key]
        self.assertEqual(item_mixed["status"], "active")
        self.assertIn("已被全局/个人设置覆盖，当前不生效", item_mixed["status_reason"])
        self.assertEqual(item_mixed["ignored_legacy_field_count"], 1)
        self.assertEqual(item_mixed["ignored_legacy_fields"], [GROUP + ".interval_seconds"])

        # inspect_diff(): Window 1 field flagged ignored_legacy with installation fallback.
        diff_legacy = layer_svc.inspect_diff(
            self.core, target_key=win_legacy.key, observed_at=self.clock.now()
        ).unwrap()
        self.assertEqual(diff_legacy["ignored_legacy_count"], 1)
        self.assertEqual(diff_legacy["ignored_legacy_fields"], [GROUP + ".enabled"])
        f_enabled = diff_legacy["fields"][0]
        self.assertEqual(f_enabled["field_id"], GROUP + ".enabled")
        self.assertEqual(f_enabled["value"], False)
        self.assertEqual(f_enabled["fallback_value"], True)
        self.assertEqual(f_enabled["fallback_source"], "installation")
        self.assertEqual(f_enabled["status"], "ignored_legacy")
        self.assertEqual(f_enabled["status_reason"], "已被全局/个人设置覆盖，当前不生效")
        self.assertEqual(f_enabled["superseded_by"], "installation")

        # inspect_diff(): Window 2 marks only interval_seconds as ignored_legacy, note stays active.
        diff_mixed = layer_svc.inspect_diff(
            self.core, target_key=win_mixed.key, observed_at=self.clock.now()
        ).unwrap()
        mixed_by_id = {f["field_id"]: f for f in diff_mixed["fields"]}
        self.assertEqual(mixed_by_id[GROUP + ".interval_seconds"]["status"], "ignored_legacy")
        self.assertEqual(mixed_by_id[GROUP + ".interval_seconds"]["superseded_by"], "relationship")
        self.assertEqual(mixed_by_id[GROUP + ".interval_seconds"]["fallback_value"], 1200)
        self.assertEqual(mixed_by_id[GROUP + ".interval_seconds"]["fallback_source"], "relationship")
        self.assertEqual(mixed_by_id[GROUP + ".note"]["status"], "active")
        self.assertEqual(mixed_by_id[GROUP + ".note"]["status_reason"], "")
        self.assertIsNone(mixed_by_id[GROUP + ".note"]["superseded_by"])

        # Once the stale row is pruned and replaced with a legitimate PrivateMemberSettings
        # override (enabled=False over installation enabled=True), the layer is genuinely active!
        self._clear_cleanup_marker(app.configuration.store)
        self.assertEqual(cleanup_legacy_window_shared_contact_values(app.runtime), 1)
        self.clock.advance(timedelta(seconds=1))
        member_editor = PrivateMemberSettings(app, ctx_only_legacy)
        status = member_editor.status(self.core).unwrap()
        member_editor.configure(
            self.core,
            {
                "operation_key": "legit-private-win1",
                "sections": {
                    "contact": {
                        "edit_token": status["sections"]["contact"]["edit_token"],
                        "changes": {"enabled": False},
                    }
                },
            },
        ).unwrap()
        self.assertFalse(self.preferences(app, ctx_only_legacy).values["enabled"])
        listed_after = layer_svc.list_layers(self.core, observed_at=self.clock.now()).unwrap()
        by_key_after = {item["target_key"]: item for item in listed_after["layers"]}
        self.assertEqual(by_key_after[win_legacy.key]["status"], "active")
        self.assertEqual(by_key_after[win_legacy.key]["ignored_legacy_field_count"], 0)
        self.assertEqual(listed_after["summary"]["ignored_legacy"], 0)
        diff_after = layer_svc.inspect_diff(
            self.core, target_key=win_legacy.key, observed_at=self.clock.now()
        ).unwrap()
        self.assertEqual(diff_after["ignored_legacy_count"], 0)
        self.assertEqual(diff_after["fields"][0]["status"], "active")
        self.assertIsNone(diff_after["fields"][0]["superseded_by"])


try:
    import asyncio
    from types import SimpleNamespace as NS
    from unittest.mock import AsyncMock, patch

    from astrbot_host.binding_store import PendingBinding, write_binding
    from astrbot_host.controller import AstrBotStagingController
    from astrbot_host.management_identity import dashboard_operator
    from astrbot_host.setup_api import SetupWebAPI
    from companion_v2.adapters.astrbot.staging import NativeAdapterTypes
    from companion_v2.configuration.management import ProactiveContactManagement
    from tests.native_adapter_support import FakeEvent, FakeProvider, FakeReverseApi, completion
    from tests.test_astrbot_staging_host import WebContext, host_config

    _HAS_ASTRBOT = True
except ModuleNotFoundError:
    _HAS_ASTRBOT = False


@unittest.skipUnless(_HAS_ASTRBOT, "requires astrbot package on PYTHONPATH")
class SetupApiTombstonePreventionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(prefix="companion-1545-setup-")
        self.root = Path(self.temporary.name)
        self.native = WebContext()
        self.types = NativeAdapterTypes("4.27.2", FakeEvent, FakeProvider, NS, NS, FakeReverseApi)
        self.config = host_config(staging={"profile_id": "setup-1545", "delivery_mode": "onebot_private"})
        self.controller = self.make_single_controller()
        self.api = SetupWebAPI(self.controller)
        self.native.get_all_providers = lambda: [self.native.provider]
        self.native.provider.meta = lambda: NS(id="native-model", name="Fixture model")

    def make_single_controller(self):
        return AstrBotStagingController(
            self.native, self.config, self.root, native_types=self.types, now=lambda: NOW
        )

    def attach_config_writer(self):
        def save(candidate):
            self.config.clear()
            self.config.update(candidate)
            self.controller.refresh_settings()

        self.controller.save_plugin_config = save

    async def asyncTearDown(self):
        await self.controller.terminate()
        self.temporary.cleanup()

    async def call(self, name, body=None, *, username="administrator"):
        payload = (
            b""
            if name in {"model_tasks", "profile"}
            else json.dumps(body if body is not None else {}, ensure_ascii=False).encode("utf-8")
        )
        req = NS(username=username, query={}, body=AsyncMock(return_value=payload))
        with patch("astrbot_host.setup_api.request", req):
            return await getattr(self.api, name)()

    async def prepare_ready_for_proactive_test(self):
        self.attach_config_writer()
        write_binding(self.controller.binding_root, PendingBinding("qq-main", "100", "200", "original"))
        self.assertEqual((await self.call("confirm_binding"))["status"], "ok")
        self.assertEqual((await self.call("model", {"provider_id": "native-model"}))["status"], "ok")
        for step in ("model", "knowledge", "relationships", "proactive", "life", "group"):
            self.assertEqual((await self.call("complete", {"step": step, "skipped": step != "model"}))["status"], "ok")

    def prepare_contact_model(self, text="你好呀，我来打个招呼。"):
        async def behavior(_payload, _tools):
            return completion(json.dumps({"decision": "send", "text": text, "decision_confidence": 0.96}, ensure_ascii=False))

        self.native.provider.client.state.behavior = behavior

    async def wait_for_test(self):
        for _ in range(500):
            receipt = self.api.progress.read()["proactive_test"]
            if receipt and receipt["state"] != "started":
                return receipt
            await asyncio.sleep(0.01)
        self.fail(f"proactive test did not reach a terminal receipt: {self.api.progress.read()['proactive_test']}")

    async def test_completed_setup_test_resets_window_enabled_without_leaving_tombstone(self):
        await self.prepare_ready_for_proactive_test()
        self.prepare_contact_model("你好呀，我来打个招呼。")
        self.native.platform.client._api._wsr_api.result = {"message_id": -777}

        started = await self.call("proactive_test", {"enable_proactive": True})
        self.assertEqual(started["data"]["state"], "started", started)
        receipt = await self.wait_for_test()
        self.assertEqual(receipt["state"], "delivered", receipt)
        self.assertTrue(receipt["contact_permission_restored"])

        session = self.controller.session or self.controller.last_session
        context = session.profile.target
        store = session.application.configuration.store
        window_row = store.read_one(
            "SELECT value_json FROM configuration_values WHERE target_key = ? AND field_id = ?",
            (target_for(context).key, GROUP + ".enabled"),
        )
        self.assertIsNone(
            window_row,
            "setup test restoration must reset window enabled instead of writing a false tombstone",
        )
        operator = dashboard_operator(self.controller.runtime, "administrator", at=NOW)
        status = ContactManagement(session.application, context).status(operator).unwrap()
        self.assertFalse(status["settings"]["enabled"])

    async def test_stopped_interrupted_restore_resets_window_row_even_after_startup_cleanup_already_ran(self):
        await self.prepare_ready_for_proactive_test()
        started_host = await self.controller.start()
        self.assertIsNone(started_host.failure, started_host.failure)
        session = self.controller.session
        context = session.profile.target
        operator = dashboard_operator(self.controller.runtime, "administrator", at=NOW)

        # Startup cleanup marker is already set on this DB; now simulate an interrupted setup test.
        store = session.application.configuration.store
        self.assertIsNotNone(
            store.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (LEGACY_WINDOW_SHARED_CLEANUP_KEY,))
        )
        public = ProactiveContactManagement(session.application, context)
        public.configure(
            operator,
            {
                "operation_key": "global-off-before-interrupted",
                "edit_token": public.status(operator).unwrap()["edit_token"],
                "changes": {"enabled": False},
            },
        ).unwrap()
        manager = ContactManagement(session.application, context)
        attempt_id = "interrupted-after-marker"
        self.api.progress.begin_proactive_test(attempt_id=attempt_id, started_at=NOW.isoformat())
        self.api.progress.record_test_contact_permission(attempt_id=attempt_id, enabled_before=False)
        manager.configure(
            operator,
            {
                "operation_key": "setup-test-" + attempt_id,
                "edit_token": manager.status(operator).unwrap()["edit_token"],
                "changes": {"enabled": True},
            },
        ).unwrap()
        # Confirm temporary window row exists before restart.
        self.assertIsNotNone(
            store.read_one(
                "SELECT value_json FROM configuration_values WHERE target_key = ? AND field_id = ?",
                (target_for(context).key, GROUP + ".enabled"),
            )
        )

        # Restart and recover while host is stopped: cleanup marker skips startup pass, so restore itself must reset!
        await self.controller.terminate()
        self.controller = self.make_single_controller()
        self.api = SetupWebAPI(self.controller)
        status = await self.call("status")
        self.assertEqual(status["status"], "ok", status)
        self.assertTrue(status["data"]["proactive_test"]["contact_permission_restored"])

        recovered = self.controller.session or self.controller.last_session
        window_row = recovered.application.configuration.store.read_one(
            "SELECT value_json FROM configuration_values WHERE target_key = ? AND field_id = ?",
            (target_for(context).key, GROUP + ".enabled"),
        )
        self.assertIsNone(window_row, "stopped restore must reset window enabled rather than writing false")
        restored = ContactManagement(recovered.application, context).status(
            dashboard_operator(self.controller.runtime, "administrator", at=NOW)
        ).unwrap()["settings"]
        self.assertFalse(restored["enabled"])
        self.assertTrue(
            any(
                grant.capability == GROUP
                and grant.grant_id.startswith("proactive-managed:")
                and grant.state.value == "active"
                for grant in recovered.application.tasks.identity.snapshot().grants
            )
        )

    async def test_setup_test_preserves_preexisting_legitimate_private_window_override(self):
        await self.prepare_ready_for_proactive_test()
        started_host = await self.controller.start()
        self.assertIsNone(started_host.failure, started_host.failure)
        session = self.controller.session
        context = session.profile.target
        operator = dashboard_operator(self.controller.runtime, "administrator", at=NOW)

        # Global default is enabled=True, while this private window has an explicit user override enabled=False.
        public = ProactiveContactManagement(session.application, context)
        public.configure(
            operator,
            {
                "operation_key": "global-on-before-setup-test",
                "edit_token": public.status(operator).unwrap()["edit_token"],
                "changes": {"enabled": True},
            },
        ).unwrap()
        member = PrivateMemberSettings(session.application, context)
        member_status = member.status(operator).unwrap()
        member.configure(
            operator,
            {
                "operation_key": "private-window-explicit-off",
                "sections": {
                    "contact": {
                        "edit_token": member_status["sections"]["contact"]["edit_token"],
                        "changes": {"enabled": False},
                    }
                },
            },
        ).unwrap()

        store = session.application.configuration.store
        before_row = store.read_one(
            "SELECT value_json, revision FROM configuration_values WHERE target_key = ? AND field_id = ?",
            (target_for(context).key, GROUP + ".enabled"),
        )
        self.assertIsNotNone(before_row)
        self.assertEqual(before_row["value_json"], "false")

        self.prepare_contact_model("这是一条主动联系测试消息。")
        self.native.platform.client._api._wsr_api.result = {"message_id": -778}
        started = await self.call("proactive_test", {"enable_proactive": True})
        self.assertEqual(started["data"]["state"], "started", started)
        receipt = await self.wait_for_test()
        self.assertEqual(receipt["state"], "delivered", receipt)
        self.assertTrue(receipt["contact_permission_restored"])

        after_row = store.read_one(
            "SELECT value_json, revision FROM configuration_values WHERE target_key = ? AND field_id = ?",
            (target_for(context).key, GROUP + ".enabled"),
        )
        self.assertIsNotNone(after_row, "pre-existing private window override must remain intact")
        self.assertEqual(after_row["value_json"], "false")
        self.assertEqual(after_row["revision"], before_row["revision"])
        effective = ContactManagement(session.application, context).status(operator).unwrap()["settings"]
        self.assertFalse(effective["enabled"])


if __name__ == "__main__":
    unittest.main()
