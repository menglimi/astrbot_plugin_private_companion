"""Tests for unified ConfigurationLayerService across all 5 ConfigLayer enums and shadowed-window diagnostics."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import tempfile
import unittest

from companion_v2.configuration.layer_service import (
    ConfigurationLayerService,
    shadowed_window_report_for_group,
)
from companion_v2.configuration.models import (
    ApplyMode,
    ConfigLayer,
    ConfigTarget,
    encode,
)
from companion_v2.configuration.registry import FieldDefinition, FieldRegistry, ValueKind
from companion_v2.configuration.service import ConfigurationService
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
from companion_v2.identity_policy.personas import (
    ConversationRoute,
    PersonaBinding,
    PersonaDirectory,
    PersonaSelector,
    SelectorKind,
)
from companion_v2.identity_policy.repository import PersistentIdentityDirectory
from companion_v2.storage.codec import encode_timestamp
from companion_v2.storage.runtime import StorageRuntime


NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


class ConfigurationLayerServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.runtime = StorageRuntime.open(data_root=self.tempdir.name, installation_id="inst-layer-test")
        self.addCleanup(self.runtime.close)
        self.identity = PersistentIdentityDirectory(self.runtime)
        self.policy = ObjectAccessPolicy(self.runtime)

        principal = AuthenticatedHostPrincipal("inst-layer-test", "astrbot", "qq", "admin-1")
        self.admin_subject = SubjectRef("inst-layer-test", SubjectKind.HUMAN, "human-admin")
        self.role_a = SubjectRef("inst-layer-test", SubjectKind.BOT, "role-a")
        self.role_orphan = SubjectRef("inst-layer-test", SubjectKind.BOT, "role-deleted")
        self.win_active = ScopeRef(
            "inst-layer-test", "qq", ScopeKind.PRIVATE, "10001",
            bot_id="bot-1", account_id="acc-1", conversation_id="conv-1", session_id="sess-1",
        )
        self.win_orphan = ScopeRef(
            "inst-layer-test", "qq", ScopeKind.GROUP, "88888",
            bot_id="bot-1", account_id="acc-1", conversation_id="conv-2", session_id="sess-2",
        )
        self.scope_only = ScopeRef(
            "inst-layer-test", "qq", ScopeKind.GROUP, "77777",
            bot_id="bot-1", account_id="acc-1", conversation_id="conv-3", session_id="sess-3",
        )

        self.identity.bind(
            binding_id="binding-admin",
            principal=principal,
            subject=self.admin_subject,
            valid_from=NOW,
            expected_revision=1,
        )
        self.policy.set_tier(self.admin_subject, AuthorizationTier.CORE, expected_revision=self.policy.revision, observed_at=NOW)
        self.identity.bind_role(scope=self.win_active, role=self.role_a, expected_revision=0)
        self.actor = self.identity.resolve_authenticated(principal, observed_at=NOW).unwrap()
        self.t_install = ConfigTarget("inst-layer-test", ConfigLayer.INSTALLATION)
        self.t_role = ConfigTarget("inst-layer-test", ConfigLayer.ROLE, self.role_a, bot_id="bot-1")
        self.t_rel = ConfigTarget(
            "inst-layer-test", ConfigLayer.RELATIONSHIP, self.role_a, bot_id="bot-1", subject=self.admin_subject
        )
        self.t_win_active = ConfigTarget("inst-layer-test", ConfigLayer.WINDOW, self.role_a, self.win_active)
        self.t_win_orphan = ConfigTarget("inst-layer-test", ConfigLayer.WINDOW, self.role_orphan, self.win_orphan)
        self.t_scope = ConfigTarget("inst-layer-test", ConfigLayer.SCOPE, scope=self.scope_only)
        for idx, tgt in enumerate((
            self.t_install, self.t_role, self.t_rel, self.t_win_active, self.t_win_orphan, self.t_scope
        )):
            for cap in ("configuration.read", "configuration.write"):
                self.identity.issue_grant(
                    grant_id=f"grant-{idx}-{cap}",
                    subject=self.admin_subject,
                    scope=tgt.authorization_scope,
                    capability=cap,
                    tier=AuthorizationTier.CORE,
                    valid_from=NOW,
                    expected_revision=self.identity.revision,
                )

        self.registry = FieldRegistry(
            version="layer-test.v1",
            fields=(
                FieldDefinition(
                    "demo.wait_ms",
                    "demo",
                    "demo-consumer",
                    ValueKind.INTEGER,
                    1500,
                    layers=(ConfigLayer.INSTALLATION, ConfigLayer.ROLE, ConfigLayer.RELATIONSHIP, ConfigLayer.WINDOW),
                    apply_mode=ApplyMode.IMMEDIATE,
                    minimum=0,
                    maximum=60000,
                    owner_id="configuration",
                ),
                FieldDefinition(
                    "demo.enabled",
                    "demo",
                    "demo-consumer",
                    ValueKind.BOOLEAN,
                    True,
                    layers=(ConfigLayer.INSTALLATION, ConfigLayer.ROLE, ConfigLayer.RELATIONSHIP, ConfigLayer.WINDOW),
                    apply_mode=ApplyMode.IMMEDIATE,
                    owner_id="configuration",
                ),
                FieldDefinition(
                    "scope_demo.flag",
                    "scope_demo",
                    "scope-consumer",
                    ValueKind.BOOLEAN,
                    False,
                    layers=(ConfigLayer.SCOPE,),
                    apply_mode=ApplyMode.IMMEDIATE,
                    owner_id="configuration",
                ),
            ),
        )
        self.config = ConfigurationService(self.runtime, self.registry)
        self.service = ConfigurationLayerService(self.runtime, self.config)

    def tearDown(self) -> None:
        pass

    def _patch(self, target: ConfigTarget, group_id: str, changes: dict, op_suffix: str) -> None:
        snap = self.config.read(self.actor, target=target, group_id=group_id, observed_at=NOW).unwrap()
        op_id = f"op-{op_suffix}"
        res = self.config.patch(
            self.actor,
            target=target,
            group_id=group_id,
            operation=OperationRef(op_id, "configuration", target.authorization_scope, VersionRef(op_id, 1), op_id),
            expected_edit_token=snap.edit_token,
            changes=changes,
            observed_at=NOW,
        )
        self.assertTrue(res.is_success, getattr(res, "failure", None))

    def test_all_five_layers_list_diff_delete_and_purge_ghosts(self) -> None:
        t_install = self.t_install
        t_role = self.t_role
        t_rel = self.t_rel
        t_win_active = self.t_win_active
        t_win_orphan = self.t_win_orphan
        t_scope = self.t_scope
        t_ghost = ConfigTarget("inst-layer-test", ConfigLayer.ROLE, self.role_orphan, bot_id="bot-1")

        self._patch(t_install, "demo", {"demo.wait_ms": 2000}, "install")
        self._patch(t_role, "demo", {"demo.wait_ms": 3000}, "role")
        self._patch(t_rel, "demo", {"demo.wait_ms": 4000}, "rel")
        self._patch(t_win_active, "demo", {"demo.wait_ms": 5000, "demo.enabled": False}, "win-active")
        # Bind win_orphan to role_orphan, write an override, then rebind to role_a so t_win_orphan becomes orphaned.
        self.identity.bind_role(scope=self.win_orphan, role=self.role_orphan, expected_revision=0)
        self._patch(t_win_orphan, "demo", {"demo.wait_ms": 6000}, "win-orphan")
        self.identity.bind_role(scope=self.win_orphan, role=self.role_a, expected_revision=1)
        self._patch(t_scope, "scope_demo", {"scope_demo.flag": True}, "scope")

        # Insert an empty ghost target row with 0 configuration_values rows.
        with self.runtime.transaction() as conn:
            conn.execute(
                "INSERT INTO configuration_targets VALUES (?, ?, 1, ?)",
                (t_ghost.key, encode(t_ghost.document()), encode_timestamp(NOW)),
            )

        listed = self.service.list_layers(self.actor, observed_at=NOW).unwrap()
        by_key = {item["target_key"]: item for item in listed["layers"]}
        self.assertEqual(len(by_key), 7)
        self.assertEqual(set(listed["summary"]["by_layer"].keys()), {"installation", "role", "relationship", "window", "scope"})
        self.assertTrue(by_key[t_install.key]["protected"])
        self.assertEqual(by_key[t_install.key]["status"], "active")
        self.assertEqual(by_key[t_role.key]["status"], "active")
        self.assertEqual(by_key[t_win_active.key]["status"], "active")
        self.assertEqual(by_key[t_win_orphan.key]["status"], "orphaned")
        self.assertEqual(by_key[t_ghost.key]["status"], "empty_ghost")
        self.assertEqual(by_key[t_scope.key]["layer"], "scope")

        # Shadowed-window report works for standard SparseConfigurationOwner groups!
        shadowed_fields, shadowed_windows = shadowed_window_report_for_group(
            self.config, t_role, "demo", current_scope=self.win_active
        )
        self.assertEqual(shadowed_fields, ["enabled", "wait_ms"])
        self.assertEqual(len(shadowed_windows), 1)
        self.assertTrue(shadowed_windows[0]["is_current_window"])

        # Inspect diff on active window: wait_ms falls back to role (3000), enabled falls back to default (True).
        diff = self.service.inspect_diff(self.actor, target_key=t_win_active.key, observed_at=NOW).unwrap()
        diff_by_id = {f["field_id"]: f for f in diff["fields"]}
        self.assertEqual(diff_by_id["demo.wait_ms"]["value"], 5000)
        self.assertEqual(diff_by_id["demo.wait_ms"]["fallback_value"], 3000)
        self.assertEqual(diff_by_id["demo.wait_ms"]["fallback_source"], "role")
        self.assertEqual(diff_by_id["demo.enabled"]["fallback_value"], True)
        self.assertEqual(diff_by_id["demo.enabled"]["fallback_source"], "default")

        # Protecting installation layer against deletion.
        prot = self.service.delete_layer(
            self.actor, target_key=t_install.key, operation_key="del-install", observed_at=NOW
        )
        self.assertFalse(prot.is_success)
        self.assertEqual(prot.failure.code, "layer_protected")

        # Revision conflict guard.
        conflict = self.service.delete_layer(
            self.actor,
            target_key=t_win_active.key,
            expected_revision=999,
            operation_key="del-conflict",
            observed_at=NOW,
        )
        self.assertFalse(conflict.is_success)
        self.assertEqual(conflict.failure.code, "configuration_revision_conflict")

        # Atomic FK-safe deletion with auto JSON undo snapshot + idempotent replay.
        deleted = self.service.delete_layer(
            self.actor,
            target_key=t_win_active.key,
            expected_revision=by_key[t_win_active.key]["revision"],
            operation_key="del-active-1",
            export_snapshot=True,
            observed_at=NOW,
        ).unwrap()
        self.assertTrue(deleted["deleted"])
        self.assertFalse(deleted["replayed"])
        self.assertEqual(deleted["deleted_values"], 2)
        self.assertEqual(deleted["snapshot"]["format"], "companion_v2.layer_snapshot.v1")
        self.assertEqual(len(deleted["snapshot"]["values"]), 2)

        # Replay with same operation_key succeeds idempotently.
        replayed = self.service.delete_layer(
            self.actor,
            target_key=t_win_active.key,
            expected_revision=by_key[t_win_active.key]["revision"],
            operation_key="del-active-1",
            export_snapshot=True,
            observed_at=NOW,
        ).unwrap()
        self.assertTrue(replayed["replayed"])

        # Effective value on window now inherits from role (3000)!
        after_snap = self.config.read(self.actor, target=t_win_active, group_id="demo", observed_at=NOW).unwrap()
        self.assertEqual(after_snap.values["demo.wait_ms"], 3000)
        self.assertEqual(after_snap.values["demo.enabled"], True)

        # Delete independent SCOPE layer too!
        del_scope = self.service.delete_layer(
            self.actor, target_key=t_scope.key, operation_key="del-scope-1", observed_at=NOW
        ).unwrap()
        self.assertTrue(del_scope["deleted"])
        self.assertEqual(del_scope["layer"], "scope")

        # Purge empty ghost layers cleanly (keeps installation protected).
        purged = self.service.purge_ghosts(self.actor, operation_key="purge-1", observed_at=NOW).unwrap()
        self.assertEqual(purged["purged_count"], 1)
        self.assertEqual(purged["purged_keys"], [t_ghost.key])

    def test_persona_directory_active_private_and_group_windows_are_not_orphaned(self) -> None:
        """Multi-host PersonaBinding events (empty role_bindings table) must classify active chats as active."""
        tempdir_obj = tempfile.TemporaryDirectory()
        self.addCleanup(tempdir_obj.cleanup)
        runtime = StorageRuntime.open(data_root=tempdir_obj.name, installation_id="inst-multi-persona")
        self.addCleanup(runtime.close)
        identity = PersistentIdentityDirectory(runtime)
        policy = ObjectAccessPolicy(runtime)
        personas = PersonaDirectory(runtime)

        principal = AuthenticatedHostPrincipal("inst-multi-persona", "astrbot", "qq", "admin-user")
        admin = SubjectRef("inst-multi-persona", SubjectKind.HUMAN, "human-admin")
        human_chat = SubjectRef("inst-multi-persona", SubjectKind.HUMAN, "human-peer")
        role_main = SubjectRef("inst-multi-persona", SubjectKind.BOT, "role-main")
        role_other = SubjectRef("inst-multi-persona", SubjectKind.BOT, "role-other")

        identity.bind(
            binding_id="b-admin",
            principal=principal,
            subject=admin,
            valid_from=NOW,
            expected_revision=1,
        )
        policy.set_tier(admin, AuthorizationTier.CORE, expected_revision=policy.revision, observed_at=NOW)
        actor = identity.resolve_authenticated(principal, observed_at=NOW).unwrap()

        private_scope = ScopeRef(
            "inst-multi-persona", "qq", ScopeKind.PRIVATE, "20001",
            bot_id="bot-1", account_id="acc-1", conversation_id="conv-priv-1", session_id="20001",
        )
        group_active_scope = ScopeRef(
            "inst-multi-persona", "qq", ScopeKind.GROUP, "30001",
            bot_id="bot-1", account_id="acc-1", conversation_id="conv-grp-1", session_id="30001",
        )
        group_selector_scope = ScopeRef(
            "inst-multi-persona", "qq", ScopeKind.GROUP, "30002",
            bot_id="bot-1", account_id="acc-1", conversation_id="30002", session_id="30002",
        )
        group_configured_only_scope = ScopeRef(
            "inst-multi-persona", "qq", ScopeKind.GROUP, "30003",
            bot_id="bot-1", account_id="acc-1", conversation_id="30003", session_id="30003",
        )
        group_revoked_scope = ScopeRef(
            "inst-multi-persona", "qq", ScopeKind.GROUP, "30004",
            bot_id="bot-1", account_id="acc-1", conversation_id="conv-grp-4", session_id="30004",
        )
        group_expired_scope = ScopeRef(
            "inst-multi-persona", "qq", ScopeKind.GROUP, "30005",
            bot_id="bot-1", account_id="acc-1", conversation_id="conv-grp-5", session_id="30005",
        )
        group_unbound_scope = ScopeRef(
            "inst-multi-persona", "qq", ScopeKind.GROUP, "39999",
            bot_id="bot-1", account_id="acc-1", conversation_id="39999", session_id="39999",
        )

        # Register live multi-host conversation_routes + PersonaBindings (role_bindings remains empty!).
        personas.register_route(ConversationRoute(private_scope, user=human_chat), observed_at=NOW)
        personas.register_route(ConversationRoute(group_active_scope, group_id="30001"), observed_at=NOW)
        personas.register_route(ConversationRoute(group_revoked_scope, group_id="30004"), observed_at=NOW)
        personas.register_route(ConversationRoute(group_expired_scope, group_id="30005"), observed_at=NOW)

        def session_selector(scope: ScopeRef) -> PersonaSelector:
            return PersonaSelector(
                installation_id=scope.installation_id,
                kind=SelectorKind.SESSION,
                bot_id=scope.bot_id,
                platform=scope.platform,
                account_id=scope.account_id,
                conversation_kind=scope.kind,
                conversation_id=scope.conversation_id,
                session_id=scope.session_id,
            )

        # Active private + active group via SelectorKind.SESSION
        personas.set_binding(
            PersonaBinding("host-multi:priv", session_selector(private_scope), role_main, 0, NOW, "multi", "priv"),
            expected_revision=0, observed_at=NOW,
        )
        personas.set_binding(
            PersonaBinding("host-multi:grp1", session_selector(group_active_scope), role_main, 0, NOW, "multi", "grp"),
            expected_revision=0, observed_at=NOW,
        )
        # Active group bound via SelectorKind.GROUP (without conversation_routes entry)
        personas.set_binding(
            PersonaBinding(
                "host-multi:grp2",
                PersonaSelector(
                    installation_id="inst-multi-persona",
                    kind=SelectorKind.GROUP,
                    bot_id="bot-1",
                    platform="qq",
                    account_id="acc-1",
                    group_id="30002",
                ),
                role_main, 0, NOW, "multi", "grp",
            ),
            expected_revision=0, observed_at=NOW,
        )
        # Revoked group binding -> must stay orphaned!
        personas.set_binding(
            PersonaBinding("host-multi:grp4", session_selector(group_revoked_scope), role_main, 0, NOW, "multi", "grp"),
            expected_revision=0, observed_at=NOW,
        )
        personas.revoke_binding("host-multi:grp4", expected_revision=1, observed_at=NOW)
        # Expired group binding -> must stay orphaned!
        earlier = NOW - timedelta(hours=2)
        personas.set_binding(
            PersonaBinding(
                "host-multi:grp5",
                session_selector(group_expired_scope),
                role_main,
                0,
                earlier,
                "multi",
                "grp",
                effective_until=NOW - timedelta(minutes=5),
            ),
            expected_revision=0, observed_at=NOW,
        )

        # Verify legacy role_bindings table is truly empty.
        self.assertEqual(runtime.read_one("SELECT COUNT(*) AS c FROM role_bindings", ())["c"], 0)

        cfg = ConfigurationService(runtime, self.registry)
        svc = ConfigurationLayerService(runtime, cfg)

        targets = {
            "role": ConfigTarget("inst-multi-persona", ConfigLayer.ROLE, role_main, bot_id="bot-1"),
            "priv": ConfigTarget("inst-multi-persona", ConfigLayer.WINDOW, role_main, private_scope),
            "grp1": ConfigTarget("inst-multi-persona", ConfigLayer.WINDOW, role_main, group_active_scope),
            "grp1_stale_role": ConfigTarget("inst-multi-persona", ConfigLayer.WINDOW, role_other, group_active_scope),
            "grp2": ConfigTarget("inst-multi-persona", ConfigLayer.WINDOW, role_main, group_selector_scope),
            "grp3_cfg_only": ConfigTarget("inst-multi-persona", ConfigLayer.WINDOW, role_main, group_configured_only_scope),
            "grp4_revoked": ConfigTarget("inst-multi-persona", ConfigLayer.WINDOW, role_main, group_revoked_scope),
            "grp5_expired": ConfigTarget("inst-multi-persona", ConfigLayer.WINDOW, role_main, group_expired_scope),
            "grp_unbound": ConfigTarget("inst-multi-persona", ConfigLayer.WINDOW, role_main, group_unbound_scope),
        }
        for idx, (label, tgt) in enumerate(targets.items()):
            for cap in ("configuration.read", "configuration.write"):
                identity.issue_grant(
                    grant_id=f"mgrant-{idx}-{cap}",
                    subject=admin,
                    scope=tgt.authorization_scope,
                    capability=cap,
                    tier=AuthorizationTier.CORE,
                    valid_from=NOW,
                    expected_revision=identity.revision,
                )
            snap = cfg.read(actor, target=tgt, group_id="demo", observed_at=NOW).unwrap()
            op_id = f"mop-{label}"
            res = cfg.patch(
                actor,
                target=tgt,
                group_id="demo",
                operation=OperationRef(op_id, "configuration", tgt.authorization_scope, VersionRef(op_id, 1), op_id),
                expected_edit_token=snap.edit_token,
                changes={"demo.wait_ms": 2000 + idx * 100},
                observed_at=NOW,
            )
            self.assertTrue(res.is_success, getattr(res, "failure", None))

        # Pass configured_windows including grp3 (not yet messaged) AND a dual-role candidate
        # for grp1 to verify runtime PersonaDirectory resolution wins over configured hints!
        listed = svc.list_layers(
            actor,
            observed_at=NOW,
            configured_roles={"role-main"},
            configured_windows={
                ("role-main", "private", "20001"),
                ("role-main", "group", "30003"),
                ("role-other", "group", "30001"),
            },
        ).unwrap()
        by_key = {item["target_key"]: item for item in listed["layers"]}

        # Active layers: role + private + grp1 + grp2 + configured-only grp3
        self.assertEqual(by_key[targets["role"].key]["status"], "active")
        self.assertEqual(by_key[targets["priv"].key]["status"], "active")
        self.assertEqual(by_key[targets["grp1"].key]["status"], "active")
        self.assertEqual(by_key[targets["grp2"].key]["status"], "active")
        self.assertEqual(by_key[targets["grp3_cfg_only"].key]["status"], "active")

        # Genuinely orphaned layers: wrong role on grp1, revoked grp4, expired grp5, unbound grp
        self.assertEqual(by_key[targets["grp1_stale_role"].key]["status"], "orphaned")
        self.assertEqual(by_key[targets["grp4_revoked"].key]["status"], "orphaned")
        self.assertEqual(by_key[targets["grp5_expired"].key]["status"], "orphaned")
        self.assertEqual(by_key[targets["grp_unbound"].key]["status"], "orphaned")
        self.assertEqual(listed["summary"]["orphaned"], 4)

    def test_configured_layer_bindings_extracts_multi_and_single_host_targets(self) -> None:
        """ConfigurationWebAPI._configured_layer_bindings collects private/group targets while skipping wildcards."""
        import sys
        from types import ModuleType, SimpleNamespace
        from unittest import mock

        astrbot_mod = ModuleType("astrbot")
        astrbot_api = ModuleType("astrbot.api")
        astrbot_web = ModuleType("astrbot.api.web")
        astrbot_web.request = SimpleNamespace()
        stubs = {
            "astrbot": astrbot_mod,
            "astrbot.api": astrbot_api,
            "astrbot.api.web": astrbot_web,
        }
        with mock.patch.dict(sys.modules, {k: v for k, v in stubs.items() if k not in sys.modules}):
            from astrbot_host.configuration_api import ConfigurationWebAPI

            multi_settings = SimpleNamespace(
                personas=(
                    SimpleNamespace(bot_id="bot-1", role_id="role-alias"),
                ),
                targets=(
                    SimpleNamespace(bot_id="bot-1", participant_id="20001"),
                    SimpleNamespace(bot_id="bot-1", participant_id="*"),
                ),
                group_targets=(
                    SimpleNamespace(bot_id="bot-1", group_id="30001"),
                    SimpleNamespace(bot_id="bot-1", group_id="*"),
                ),
                canonical_role_id=lambda rid: "role-canonical" if rid == "role-alias" else rid,
            )
            api = ConfigurationWebAPI(SimpleNamespace(settings=multi_settings))
            roles, windows = api._configured_layer_bindings()
            self.assertEqual(roles, {"role-canonical"})
            self.assertEqual(
                windows,
                {("role-canonical", "private", "20001"), ("role-canonical", "group", "30001")},
            )

            single_settings = SimpleNamespace(role_id="role-single", participant_id="20009")
            api_single = ConfigurationWebAPI(SimpleNamespace(settings=single_settings))
            s_roles, s_windows = api_single._configured_layer_bindings()
            self.assertEqual(s_roles, {"role-single"})
            self.assertEqual(s_windows, {("role-single", "private", "20009")})


if __name__ == "__main__":
    unittest.main()
