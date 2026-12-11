"""Regression tests for multi-account proactive coordination, linked memory pull leases,
proactive continuity watermarks, and time-awareness continuity hints.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import json
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from astrbot_host.core_reply_context import SENT_CONTINUATION_INSTRUCTION
import astrbot_host.core_reply_perception as core_reply_perception_mod
from astrbot_host.core_reply_perception import (
    CORE_REPLY_CONTEXT_EXTRA,
    _persist_synced_proactive_entries,
    _read_native_sync_watermark,
    _sync_native_contact_history,
    eager_append_background_delivery_to_conversation,
    flush_pending_proactive_history_persist,
    inject_core_reply_perception_context,
    schedule_post_turn_proactive_persist,
    sync_proactive_history_before_turn,
)
from astrbot_host.core_reply_zone_c_delta import (
    ZoneCStateFingerprintTracker,
    format_interaction_gap_phrase,
    format_proactive_scene_slot,
)
from astrbot_host.external_memory import (
    resolve_default_persona_id,
    resolve_linked_memory_scope_for_application,
)
from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
from companion_v2.adapters.astrbot.memory_providers import memory_provider_registry
from companion_v2.conversation.date_context import project_interaction_gap
from companion_v2.conversation.foreground import ContributionState
from companion_v2.execution.models import TaskError, digest, encode, require, stamp
from companion_v2.foundation.refs import ScopeKind
from companion_v2.proactive.configuration import GROUP, target_for
from companion_v2.proactive.linked_group import LinkedProactiveCoordinator
from companion_v2.relationships.account_link_context import (
    DEFAULT_PERSONA_PREFIX,
    linked_context,
    persona_for,
)
from companion_v2.relationships.account_link_memory import CONFIRMATION
from companion_v2.relationships.account_links import PrivateAccountLinks, member_for, member_key
from tests.multi_host_support import MultiFixture, multi_config
from tests.proactive_support import ContactFixture


def _extract_v2_context_payload(request):
    for part in getattr(request, "extra_user_content_parts", ()) or ():
        text = getattr(part, "text", "")
        if isinstance(text, str) and text.startswith("<companion_v2_context>\n"):
            raw = text.split("\n", 1)[1].removesuffix("\n</companion_v2_context>")
            return json.loads(raw)
    return None


class LinkedProactiveCoordinationTests(ContactFixture, unittest.IsolatedAsyncioTestCase):
    async def _setup_linked_pair(self, *, mode="specified", preferred="b", weights=None, share_context=True):
        app = await self.enabled()
        self.a = self.contact_context()
        self.b = self.other_window_context()
        self.settings(app, {"enabled": True, "quiet_enabled": False}, target=target_for(self.a)).unwrap()
        self.settings(app, {"enabled": True, "quiet_enabled": False}, target=target_for(self.b)).unwrap()
        app.private_account_link_persona = lambda member: "persona-main"
        app.private_account_link_resolve = lambda member: self.a if member == member_for(self.a) else self.b
        self.runtime.private_account_link_persona = app.private_account_link_persona
        self.runtime.private_account_link_resolve = app.private_account_link_resolve
        app.proactive.attach_application(app)
        proactive_policy = {"mode": mode}
        if mode == "specified":
            proactive_policy["preferred"] = member_for(self.b if preferred == "b" else self.a)
        elif mode == "random":
            proactive_policy["preferred"] = None
            if weights is not None:
                proactive_policy["weights"] = weights
        PrivateAccountLinks(self.runtime).configure(
            self.a,
            (self.a, self.b),
            persona_id="persona-main",
            expected_revision=0,
            share_context=share_context,
            operation_key="link-pair",
            operator_id="admin",
            at=self.clock.now(),
            proactive=proactive_policy,
        )
        return app

    async def test_leader_election_specified_and_failover(self):
        app = await self._setup_linked_pair(mode="specified", preferred="b")
        offline = set()
        coord = LinkedProactiveCoordinator(
            self.runtime,
            resolve_context=app.private_account_link_resolve,
            check_persona=app.private_account_link_persona,
            account_available=lambda ctx: ctx.key not in offline,
        )
        group = coord.active_group(self.a)
        self.assertIsNotNone(group)

        dec_a = coord.elect_leader(self.a, group, known_contexts=(self.a, self.b))
        dec_b = coord.elect_leader(self.b, group, known_contexts=(self.a, self.b))
        self.assertFalse(dec_a.is_leader)
        self.assertTrue(dec_b.is_leader)
        self.assertEqual(len(dec_b.member_contexts), 2)

        # Failover when preferred B goes offline -> A becomes sole leader.
        offline.add(self.b.key)
        dec_a2 = coord.elect_leader(self.a, group, known_contexts=(self.a, self.b))
        dec_b2 = coord.elect_leader(self.b, group, known_contexts=(self.a, self.b))
        self.assertTrue(dec_a2.is_leader)
        self.assertFalse(dec_b2.is_leader)

    async def test_leader_election_random_excludes_zero_weight_and_picks_one(self):
        app = await self._setup_linked_pair(mode="random")
        links = PrivateAccountLinks(self.runtime)
        weights = [
            {"member": member_for(self.a), "weight": 0},
            {"member": member_for(self.b), "weight": 3},
        ]
        links.configure(
            self.a,
            (self.a, self.b),
            persona_id="persona-main",
            expected_revision=links.read()["revision"],
            share_context=True,
            operation_key="link-weighted",
            operator_id="admin",
            at=self.clock.now(),
            proactive={"mode": "random", "preferred": None, "weights": weights},
        )
        coord = LinkedProactiveCoordinator(
            self.runtime,
            resolve_context=app.private_account_link_resolve,
            check_persona=app.private_account_link_persona,
        )
        group = coord.active_group(self.a)
        leaders = [
            ctx.key
            for ctx in (self.a, self.b)
            if coord.elect_leader(ctx, group, known_contexts=(self.a, self.b)).is_leader
        ]
        self.assertEqual(leaders, [self.b.key])

    async def test_group_budget_and_foreground_busy_block_sibling_leader(self):
        app = await self._setup_linked_pair(mode="specified", preferred="b")
        coord = LinkedProactiveCoordinator(
            self.runtime,
            resolve_context=app.private_account_link_resolve,
            check_persona=app.private_account_link_persona,
        )
        app.contact_schedule.bind_linked_coordinator(coord)
        app.proactive.bind_linked_coordinator(coord)

        # Limit max_contacts_24h to 1 on both accounts; deliver 1 contact on A.
        self.settings(app, {"max_contacts_24h": 1}, target=target_for(self.a)).unwrap()
        self.settings(app, {"max_contacts_24h": 1}, target=target_for(self.b)).unwrap()
        task = (await self.contact(app)).unwrap().task
        await self.delivery_state(app, task.task_id, "delivered")

        # Group budget must now reject leader B too (deduplicated across A + B).
        prefs_b = require(app.proactive.preferences.read(self.b, observed_at=self.clock.now()))
        with self.assertRaises(TaskError) as caught:
            app.proactive.budget.group_contacts((self.a, self.b), prefs_b, self.clock.now())
        self.assertEqual(caught.exception.code, "contact_delivery_budget")

        # Foreground busy on sibling A must make group_foreground_busy True for B.
        from companion_v2.conversation.native_turns import begin_inflight_turn, end_inflight_turn
        now = self.clock.now()
        begin_inflight_turn(self.runtime, self.a.key, "fg-turn-a")
        try:
            self.assertTrue(coord.group_foreground_busy((self.a, self.b), at=now))

            # Pre-compose skip gate on B must detect sibling A's foreground busy.
            opp = self.opportunity()
            job = NS(
                administrator_test=False,
                automatic_origin={},
                context=self.b,
                deadline_at=now + timedelta(minutes=10),
                intent=self.intent(opp),
                role_instruction="role",
                preference_token="tok",
            )
            skip = app.proactive._pre_compose_skip_reason(job, prefs_b, now)
            self.assertIsNotNone(skip)
            self.assertEqual(skip["skip_reason"], "foreground_busy")
        finally:
            end_inflight_turn(self.runtime, self.a.key, "fg-turn-a")

    async def test_linked_context_includes_proactive_deliveries_and_proactive_material_is_bounded(self):
        app = await self._setup_linked_pair(mode="specified", preferred="b", share_context=True)
        # Advance clock past context_since and deliver a proactive message on A.
        self.clock.advance(timedelta(seconds=5))
        task = (await self.contact(app)).unwrap().task
        await self.delivery_state(app, task.task_id, "delivered")
        self.clock.advance(timedelta(seconds=5))

        # Peer B reading linked_context() must see A's confirmed proactive delivery.
        raw = linked_context(app, self.b, at=self.clock.now(), max_chars=2000)
        self.assertTrue(raw)
        self.assertLessEqual(len(raw), 2000)
        items = json.loads(raw.strip().splitlines()[-1])
        proactive_items = [item for item in items if item.get("source") == "proactive"]
        self.assertGreaterEqual(len(proactive_items), 1)
        self.assertEqual(proactive_items[-1]["speaker"], "assistant")

        # ProactiveContacts._linked_account_context_materials exposes READY material.
        mats = app.proactive._linked_account_context_materials(self.b, self.clock.now(), max_chars=2000)
        self.assertEqual(len(mats), 1)
        self.assertEqual(mats[0].purpose, "linked_account_context")
        self.assertIs(mats[0].state, ContributionState.READY)
        self.assertLessEqual(len(mats[0].payload), 2000)


class DefaultPersonaResolutionTests(unittest.TestCase):
    def test_follow_window_persona_resolves_explicit_default_and_invalidates_on_change(self):
        member = {
            "subject_id": "sub-1",
            "platform": "aiocqhttp",
            "bot_id": "bot-1",
            "account_id": "acc-1",
            "native_account_id": "user-1",
            "role_id": "role-1",
        }
        settings = NS(personas=[NS(bot_id="bot-1", role_id="role-1", persona_id="[%None]")])
        # Without resolver, existing strict behavior stays None.
        self.assertIsNone(persona_for(settings, member))

        # With explicit default persona configured in AstrBot, resolves to stable token.
        host_ctx = NS(
            persona_manager=NS(selected_default_persona_v3={"name": "persona_alpha"}, default_persona="persona_alpha"),
            get_config=lambda umo=None: {},
        )
        token_a = persona_for(
            settings,
            member,
            resolve_default_persona=lambda m: resolve_default_persona_id(host_ctx, m),
        )
        self.assertEqual(token_a, f"{DEFAULT_PERSONA_PREFIX}persona_alpha]")

        # Changing global default persona immediately alters the token (revoking old consent).
        host_ctx.persona_manager.selected_default_persona_v3 = {"name": "persona_beta"}
        host_ctx.persona_manager.default_persona = "persona_beta"
        token_b = persona_for(
            settings,
            member,
            resolve_default_persona=lambda m: resolve_default_persona_id(host_ctx, m),
        )
        self.assertEqual(token_b, f"{DEFAULT_PERSONA_PREFIX}persona_beta]")
        self.assertNotEqual(token_a, token_b)

        # Unconfigured empty host stays None (never fabricates a default).
        empty_ctx = NS(persona_manager=NS(), get_config=lambda umo=None: {})
        self.assertIsNone(
            persona_for(
                settings,
                member,
                resolve_default_persona=lambda m: resolve_default_persona_id(empty_ctx, m),
            )
        )


class PullLinkedMemoryScopeTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = await self.start_host()
        self.observer = self.controller.session.core_reply_observations
        first = await self.controller.prepare_core_reply(self.event("first", "m1", "hello first"))
        self.assertTrue(first.is_success, first.failure)
        second = await self.controller.prepare_core_reply(self.event("second", "m2", "hello second"))
        self.assertTrue(second.is_success, second.failure)
        while pending := self.observer._pending - self.observer._intervention_tasks:
            await asyncio.gather(*tuple(pending))
        self.a = first.unwrap()["context"]
        self.b = second.unwrap()["context"]
        self.api = UnifiedCompanionExtensionAPI(self.controller, claim=True)
        self.addCleanup(self.api.close_memory_providers)
        self.session_a = f"{self.a.scope.platform}:FriendMessage:{self.a.scope.session_id}"
        self.session_b = f"{self.b.scope.platform}:FriendMessage:{self.b.scope.session_id}"
        self._stars = []
        self.controller.context.get_all_stars = lambda: list(self._stars)

    def _register_plugin_star(self, *, activated: bool = True):
        plugin = object()
        star = NS(star_cls=plugin, activated=activated)
        self._stars.append(star)
        return plugin, star

    def _register_memory_caller(
        self,
        provider_id: str = "memory_companion",
        *,
        linked_memory_read: bool = True,
        handles_model_memory: bool = True,
        with_read: bool = True,
        with_write: bool = False,
        is_active=None,
        plugin=None,
    ):
        star = None
        if plugin is None:
            plugin, star = self._register_plugin_star(activated=True)
        reg_id = self.api.register_memory_provider(
            provider_id,
            plugin=plugin,
            read=(lambda _req: {"items": []}) if with_read else None,
            write=(lambda _req: "") if with_write else None,
            handles_model_memory=handles_model_memory,
            linked_memory_read=linked_memory_read,
            is_active=is_active,
        )
        return provider_id, reg_id, plugin, star

    def _enable_linked_memory(self, ctx_a=None, ctx_b=None, *, persona_id=None, enabled=True, op_key="link-with-mem"):
        ctx_a = ctx_a or self.a
        ctx_b = ctx_b or self.b
        links = PrivateAccountLinks(self.controller.runtime)
        resolved_persona = persona_id or self.app.private_account_link_persona(member_for(ctx_a))
        memory_cfg = {"enabled": enabled, "history": "since_enabled"}
        if enabled:
            memory_cfg["confirmation"] = CONFIRMATION
        return links.configure(
            ctx_a,
            (ctx_a, ctx_b),
            persona_id=resolved_persona,
            expected_revision=links.read()["revision"],
            share_context=True,
            operation_key=op_key,
            operator_id="admin",
            at=self.clock.now(),
            memory=memory_cfg,
        )

    async def test_pull_lease_contract_and_live_revocation_on_both_surfaces(self):
        reg = memory_provider_registry(self.controller.context)
        self.assertIsNotNone(reg)
        caller_id, reg_id, _plugin, _star = self._register_memory_caller("memory_companion")

        # Unlinked -> None on both surfaces; GroupMessage -> None.
        self.assertIsNone(
            self.api.acquire_linked_memory_scope(
                self.session_a, caller_provider_id=caller_id, registration_id=reg_id,
            )
        )
        self.assertIsNone(
            reg.acquire_linked_memory_scope(
                self.session_a, caller_provider_id=caller_id, registration_id=reg_id,
            )
        )
        self.assertIsNone(
            self.api.acquire_linked_memory_scope(
                "aiocqhttp:GroupMessage:12345", caller_provider_id=caller_id, registration_id=reg_id,
            )
        )

        # Link with memory.enabled=False -> still None.
        persona_id = self.app.private_account_link_persona(member_for(self.a))
        self._enable_linked_memory(enabled=False, op_key="link-no-mem")
        self.assertIsNone(
            self.api.acquire_linked_memory_scope(
                self.session_a, caller_provider_id=caller_id, registration_id=reg_id,
            )
        )

        # Enable memory sharing -> both surfaces return exact pure-dict lease for authorized caller.
        self._enable_linked_memory(enabled=True, op_key="link-with-mem")
        lease = self.api.acquire_linked_memory_scope(
            self.session_a, purpose="recall", caller_provider_id=caller_id, registration_id=reg_id,
        )
        self.assertIsInstance(lease, dict)
        self.assertEqual(lease["schema"], "companion.linked-memory-read.v1")
        self.assertTrue(lease["group_id"])
        self.assertEqual(lease["persona_id"], persona_id)
        self.assertEqual(lease["role_id"], self.a.role_binding.role.subject_id)
        self.assertEqual(lease["reader_user_id"], self.a.scope.native_scope_id)
        self.assertEqual(lease["acl_revision"], lease["revision"])
        self.assertEqual(len(lease["members"]), 2)
        self.assertTrue(isinstance(lease["lease_id"], str) and lease["lease_id"])
        self.assertGreater(lease["expires_at"], 0)
        # Pure JSON-serializable check and secret registration_id must never leak.
        serialized = json.dumps(lease, ensure_ascii=False)
        self.assertNotIn(reg_id, serialized)
        self.assertNotIn(reg_id, json.dumps(self.api.list_memory_providers(), ensure_ascii=False))

        # Validation succeeds on both extension_api and registry directly for the owning caller.
        self.assertEqual(
            self.api.validate_linked_memory_scope(
                lease["lease_id"], caller_provider_id=caller_id, registration_id=reg_id,
            )["group_id"],
            lease["group_id"],
        )
        self.assertEqual(
            reg.validate_linked_memory_scope(
                lease["lease_id"], caller_provider_id=caller_id, registration_id=reg_id,
            )["group_id"],
            lease["group_id"],
        )

        # Direct registry pull also succeeds.
        reg_lease = reg.acquire_linked_memory_scope(
            self.session_b, purpose="recall", caller_provider_id=caller_id, registration_id=reg_id,
        )
        self.assertIsInstance(reg_lease, dict)
        self.assertEqual(reg_lease["group_id"], lease["group_id"])

        # Unlink -> immediate revocation on both existing leases and new calls!
        links = PrivateAccountLinks(self.controller.runtime)
        links.unlink(
            self.a,
            expected_revision=links.read()["revision"],
            operation_key="unlink-now",
            operator_id="admin",
            at=self.clock.now(),
        )
        self.assertIsNone(
            self.api.validate_linked_memory_scope(
                lease["lease_id"], caller_provider_id=caller_id, registration_id=reg_id,
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "link_revoked")
        self.assertIsNone(
            reg.validate_linked_memory_scope(
                reg_lease["lease_id"], caller_provider_id=caller_id, registration_id=reg_id,
            )
        )
        self.assertIsNone(
            self.api.acquire_linked_memory_scope(
                self.session_a, caller_provider_id=caller_id, registration_id=reg_id,
            )
        )

    async def test_different_caller_plugins_authorization_and_cross_plugin_replay_denial(self):
        reg = memory_provider_registry(self.controller.context)
        self._enable_linked_memory(enabled=True, op_key="link-callers")

        # 1) Registered external memory provider WITH linked-memory permission -> PASS.
        auth_id, auth_reg, _auth_plugin, _auth_star = self._register_memory_caller(
            "memory_companion", linked_memory_read=True, handles_model_memory=True,
        )
        # 2) Second authorized memory provider (for cross-plugin lease hijack test).
        peer_mem_id, peer_mem_reg, _peer_plugin, _peer_star = self._register_memory_caller(
            "other_memory_plugin", linked_memory_read=True, handles_model_memory=False,
        )
        # 3) Registered memory provider WITHOUT linked_memory_read permission -> DENIED.
        no_link_id, no_link_reg, _nl_plugin, _nl_star = self._register_memory_caller(
            "basic_memory_reader", linked_memory_read=False, handles_model_memory=False,
        )
        # 4) Write-only memory provider (no read / handles_model_memory) even with flag -> DENIED.
        write_only_id, write_only_reg, _wo_plugin, _wo_star = self._register_memory_caller(
            "memory_sink_only", linked_memory_read=True, handles_model_memory=False,
            with_read=False, with_write=True,
        )
        # 5) Non-memory plugins registered on ExtensionBus (game & map providers) -> DENIED.
        game_provider = NS(mobile_status=lambda *_a, **_kw: {}, mobile_create_room=lambda *_a, **_kw: {})
        game_token = self.api.register_mobile_game_provider("game_extension", game_provider)
        map_token = self.api.register_context_provider("map_extension", get_context=lambda _ctx: "")

        # Authorized provider succeeds.
        lease_a = self.api.acquire_linked_memory_scope(
            self.session_a, purpose="recall", caller_provider_id=auth_id, registration_id=auth_reg,
        )
        self.assertIsInstance(lease_a, dict)

        # Missing / empty / unregistered / forged callers -> fail-closed!
        self.assertIsNone(self.api.acquire_linked_memory_scope(self.session_a))
        self.assertEqual(reg.last_linked_scope_denial_reason, "unregistered_provider")
        self.assertIsNone(self.api.acquire_linked_memory_scope(self.session_a, caller_provider_id=""))
        self.assertEqual(reg.last_linked_scope_denial_reason, "unregistered_provider")
        self.assertIsNone(
            self.api.acquire_linked_memory_scope(
                self.session_a, caller_provider_id="rogue_plugin", registration_id="forged",
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "unregistered_provider")
        # Spoofing registered provider_id without its secret registration_id -> DENIED!
        self.assertIsNone(
            self.api.acquire_linked_memory_scope(self.session_a, caller_provider_id=auth_id)
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "caller_credential_required")
        self.assertIsNone(
            self.api.acquire_linked_memory_scope(
                self.session_a, caller_provider_id=auth_id, registration_id="wrong-token",
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "caller_credential_mismatch")

        # Registered plugins WITHOUT linked-memory permission -> DENIED!
        self.assertIsNone(
            self.api.acquire_linked_memory_scope(
                self.session_a, caller_provider_id=no_link_id, registration_id=no_link_reg,
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "provider_permission_denied")
        self.assertIsNone(
            self.api.acquire_linked_memory_scope(
                self.session_a, caller_provider_id=write_only_id, registration_id=write_only_reg,
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "provider_permission_denied")

        # ExtensionBus game/map plugins cannot acquire linked memory scope even with their bus tokens!
        self.assertIsNone(
            self.api.acquire_linked_memory_scope(
                self.session_a, caller_provider_id="game_extension", registration_id=str(game_token),
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "unregistered_provider")
        self.assertIsNone(
            self.api.acquire_linked_memory_scope(
                self.session_a, caller_provider_id="map_extension", registration_id=str(map_token),
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "unregistered_provider")

        # Validate without caller credentials -> DENIED!
        self.assertIsNone(self.api.validate_linked_memory_scope(lease_a["lease_id"]))
        self.assertEqual(reg.last_linked_scope_denial_reason, "unregistered_provider")

        # Cross-plugin lease replay: Plugin B (even with linked_memory_read=True) cannot validate Plugin A's lease!
        self.assertIsNone(
            self.api.validate_linked_memory_scope(
                lease_a["lease_id"], caller_provider_id=peer_mem_id, registration_id=peer_mem_reg,
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "caller_mismatch")

        # Non-permitted plugin attempting to validate Plugin A's lease -> DENIED!
        self.assertIsNone(
            self.api.validate_linked_memory_scope(
                lease_a["lease_id"], caller_provider_id=no_link_id, registration_id=no_link_reg,
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "provider_permission_denied")

        # Plugin A's own legitimate lease was NOT revoked by foreign validation probes!
        rechecked = self.api.validate_linked_memory_scope(
            lease_a["lease_id"], caller_provider_id=auth_id, registration_id=auth_reg,
        )
        self.assertIsInstance(rechecked, dict)
        self.assertEqual(rechecked["group_id"], lease_a["group_id"])

    async def test_post_revocation_reverification_on_link_and_provider_changes(self):
        reg = memory_provider_registry(self.controller.context)
        self._enable_linked_memory(enabled=True, op_key="link-revoke-suite")
        active_flag = True
        caller_id, reg_id, plugin, star = self._register_memory_caller(
            "memory_companion", is_active=lambda: active_flag,
        )

        # 1) Disable memory sharing (keeping link group) -> immediate 0ms denial.
        lease_1 = self.api.acquire_linked_memory_scope(
            self.session_a, caller_provider_id=caller_id, registration_id=reg_id,
        )
        self.assertIsInstance(lease_1, dict)
        self._enable_linked_memory(enabled=False, op_key="disable-mem-now")
        self.assertIsNone(
            self.api.validate_linked_memory_scope(
                lease_1["lease_id"], caller_provider_id=caller_id, registration_id=reg_id,
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "link_revoked")

        # Re-enable memory sharing for provider revocation checks.
        self._enable_linked_memory(enabled=True, op_key="reenable-mem-now")

        # 2) Provider is_active flips to False -> immediate 0ms denial!
        lease_2 = self.api.acquire_linked_memory_scope(
            self.session_a, caller_provider_id=caller_id, registration_id=reg_id,
        )
        self.assertIsInstance(lease_2, dict)
        active_flag = False
        self.assertIsNone(
            self.api.validate_linked_memory_scope(
                lease_2["lease_id"], caller_provider_id=caller_id, registration_id=reg_id,
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "provider_inactive")
        active_flag = True
        # Lease_2 was purged upon inactive denial -> stays invalid even if re-enabled!
        self.assertIsNone(
            self.api.validate_linked_memory_scope(
                lease_2["lease_id"], caller_provider_id=caller_id, registration_id=reg_id,
            )
        )

        # 3) Provider Star deactivated -> immediate 0ms denial!
        lease_3 = self.api.acquire_linked_memory_scope(
            self.session_a, caller_provider_id=caller_id, registration_id=reg_id,
        )
        self.assertIsInstance(lease_3, dict)
        star.activated = False
        self.assertIsNone(
            self.api.validate_linked_memory_scope(
                lease_3["lease_id"], caller_provider_id=caller_id, registration_id=reg_id,
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "provider_inactive")
        star.activated = True

        # 4) Strip linked-memory permission via re-registration -> immediate 0ms denial!
        lease_4 = self.api.acquire_linked_memory_scope(
            self.session_a, caller_provider_id=caller_id, registration_id=reg_id,
        )
        self.assertIsInstance(lease_4, dict)
        downgraded_reg_id = self.api.register_memory_provider(
            caller_id,
            plugin=plugin,
            read=lambda _req: {"items": []},
            handles_model_memory=True,
            linked_memory_read=False,
        )
        self.assertIsNone(
            self.api.validate_linked_memory_scope(
                lease_4["lease_id"], caller_provider_id=caller_id, registration_id=reg_id,
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "caller_credential_mismatch")
        self.assertIsNone(
            self.api.validate_linked_memory_scope(
                lease_4["lease_id"], caller_provider_id=caller_id, registration_id=downgraded_reg_id,
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "provider_permission_denied")

        # 5) Re-register with permission, acquire, then unregister provider -> immediate 0ms denial!
        fresh_reg_id = self.api.register_memory_provider(
            caller_id,
            plugin=plugin,
            read=lambda _req: {"items": []},
            handles_model_memory=True,
            linked_memory_read=True,
        )
        lease_5 = self.api.acquire_linked_memory_scope(
            self.session_a, caller_provider_id=caller_id, registration_id=fresh_reg_id,
        )
        self.assertIsInstance(lease_5, dict)
        self.assertTrue(self.api.unregister_memory_provider(fresh_reg_id))
        self.assertIsNone(
            self.api.validate_linked_memory_scope(
                lease_5["lease_id"], caller_provider_id=caller_id, registration_id=fresh_reg_id,
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "unregistered_provider")

        # 6) TTL expiry -> immediate denial!
        exp_reg_id = self.api.register_memory_provider(
            caller_id,
            plugin=plugin,
            read=lambda _req: {"items": []},
            handles_model_memory=True,
            linked_memory_read=True,
        )
        lease_6 = self.api.acquire_linked_memory_scope(
            self.session_a, caller_provider_id=caller_id, registration_id=exp_reg_id,
        )
        self.assertIsInstance(lease_6, dict)
        with patch("companion_v2.adapters.astrbot.memory_providers.monotonic", return_value=float("inf")):
            self.assertIsNone(
                self.api.validate_linked_memory_scope(
                    lease_6["lease_id"], caller_provider_id=caller_id, registration_id=exp_reg_id,
                )
            )
            self.assertEqual(reg.last_linked_scope_denial_reason, "lease_expired")

    async def test_active_role_switch_invalidates_old_lease_and_reacquire_uses_only_new_role_scope(self):
        reg = memory_provider_registry(self.controller.context)
        caller_id, reg_id, _plugin, _star = self._register_memory_caller("memory_companion")

        # Provision role-b ("second") on both accounts first so both role groups can be configured.
        self.window_personas[self.session_a] = "second"
        self.window_personas[self.session_b] = "second"
        self.native.selections["qq-main"] = "second"
        self.native.selections["qq-second"] = "second"
        first_b = await self.controller.prepare_core_reply(self.event("first", "m-role-b-1", "hi second"))
        self.assertTrue(first_b.is_success, first_b.failure)
        second_b = await self.controller.prepare_core_reply(self.event("second", "m-role-b-2", "hi second"))
        self.assertTrue(second_b.is_success, second_b.failure)
        while pending := self.observer._pending - self.observer._intervention_tasks:
            await asyncio.gather(*tuple(pending))
        ctx_a_role_b = first_b.unwrap()["context"]
        ctx_b_role_b = second_b.unwrap()["context"]

        # Switch first & second back to role-a ("original") as current active role.
        self.window_personas[self.session_a] = "original"
        self.window_personas[self.session_b] = "original"
        self.native.selections["qq-main"] = "original"
        self.native.selections["qq-second"] = "original"
        first_a = await self.controller.prepare_core_reply(self.event("first", "m-role-a-1", "back to original"))
        self.assertTrue(first_a.is_success, first_a.failure)
        second_a = await self.controller.prepare_core_reply(self.event("second", "m-role-a-2", "back to original"))
        self.assertTrue(second_a.is_success, second_a.failure)
        while pending := self.observer._pending - self.observer._intervention_tasks:
            await asyncio.gather(*tuple(pending))
        ctx_a_role_a = first_a.unwrap()["context"]
        ctx_b_role_a = second_a.unwrap()["context"]

        # Link Group A (role-a / "original") ONLY first.
        res_a = self._enable_linked_memory(ctx_a_role_a, ctx_b_role_a, enabled=True, op_key="link-role-a")
        group_a_id = res_a["group"]["id"]

        lease_a = self.api.acquire_linked_memory_scope(
            self.session_a, caller_provider_id=caller_id, registration_id=reg_id,
        )
        self.assertIsInstance(lease_a, dict)
        self.assertEqual(lease_a["group_id"], group_a_id)
        self.assertEqual(lease_a["persona_id"], "original")
        self.assertEqual(lease_a["role_id"], "role-a")

        # Switch first's active persona to "second" (role-b) while Group B is NOT linked yet.
        self.window_personas[self.session_a] = "second"
        self.native.selections["qq-main"] = "second"
        switched = await self.controller.prepare_core_reply(self.event("first", "m-switch-b", "switch to second"))
        self.assertTrue(switched.is_success, switched.failure)
        while pending := self.observer._pending - self.observer._intervention_tasks:
            await asyncio.gather(*tuple(pending))

        # Old lease_a MUST immediately fail with persona_switched!
        self.assertIsNone(
            self.api.validate_linked_memory_scope(
                lease_a["lease_id"], caller_provider_id=caller_id, registration_id=reg_id,
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "persona_switched")
        # Re-acquiring under role-b while Group B is unlinked MUST return None (never Group A)!
        self.assertIsNone(
            self.api.acquire_linked_memory_scope(
                self.session_a, caller_provider_id=caller_id, registration_id=reg_id,
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "persona_switched")

        # Now link Group B (role-b / "second") too!
        res_b = self._enable_linked_memory(ctx_a_role_b, ctx_b_role_b, enabled=True, op_key="link-role-b")
        group_b_id = res_b["group"]["id"]
        self.assertNotEqual(group_a_id, group_b_id)

        # Re-acquiring under role-b returns ONLY Group B (Persona B), NEVER Group A (Persona A)!
        lease_b = self.api.acquire_linked_memory_scope(
            self.session_a, caller_provider_id=caller_id, registration_id=reg_id,
        )
        self.assertIsInstance(lease_b, dict)
        self.assertEqual(lease_b["group_id"], group_b_id)
        self.assertEqual(lease_b["persona_id"], "second")
        self.assertEqual(lease_b["role_id"], "role-b")
        self.assertIsInstance(
            self.api.validate_linked_memory_scope(
                lease_b["lease_id"], caller_provider_id=caller_id, registration_id=reg_id,
            ),
            dict,
        )

        # Switch back to role-a -> lease_b immediately invalidates with persona_switched!
        self.window_personas[self.session_a] = "original"
        self.native.selections["qq-main"] = "original"
        switched_back = await self.controller.prepare_core_reply(self.event("first", "m-switch-a", "back again"))
        self.assertTrue(switched_back.is_success, switched_back.failure)
        while pending := self.observer._pending - self.observer._intervention_tasks:
            await asyncio.gather(*tuple(pending))
        self.assertIsNone(
            self.api.validate_linked_memory_scope(
                lease_b["lease_id"], caller_provider_id=caller_id, registration_id=reg_id,
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "persona_switched")

    async def test_default_persona_switch_invalidates_lease_and_reacquire_reflects_new_default(self):
        """Follow-default ([%None]) persona switch invalidates old lease in 0ms and isolates new default."""
        # Configure a dedicated controller where both bots follow AstrBot's global default persona ([%None]).
        cfg = multi_config(
            personas=[
                dict(bot_id="bot-a", persona_id="[%None]", role_id="role-default"),
                dict(bot_id="bot-b", persona_id="[%None]", role_id="role-default"),
            ],
        )
        self.native.persona_manager.selected_default_persona_v3 = {"name": "original"}
        self.native.persona_manager.default_persona = "original"
        self.window_personas["qq-main:FriendMessage:200"] = None
        self.window_personas["qq-second:FriendMessage:200"] = None
        self.native.selections["qq-main"] = "original"
        self.native.selections["qq-second"] = "original"
        default_root = self.root / "default-persona-host"
        default_root.mkdir(parents=True, exist_ok=True)
        from astrbot_host.multi_controller import AstrBotMultiController

        ctrl = AstrBotMultiController(self.native, cfg, default_root, native_types=self.types, now=self.clock.now)
        self.addAsyncCleanup(ctrl.terminate)
        init_res = await ctrl.initialize_profile()
        self.assertTrue(init_res.is_success, init_res.failure)
        start_res = await ctrl.start()
        self.assertTrue(start_res.is_success, start_res.failure)
        await ctrl.session.account_recovery.refresh(wait=True)

        # Prepare private routes under default persona "original".
        ev_a = self.event("first", "def-m1", "hi under default A")
        ev_b = self.event("second", "def-m2", "hi under default A")
        self.window_personas[ev_a.unified_msg_origin] = None
        self.window_personas[ev_b.unified_msg_origin] = None
        r_a = await ctrl.prepare_core_reply(ev_a)
        self.assertTrue(r_a.is_success, r_a.failure)
        r_b = await ctrl.prepare_core_reply(ev_b)
        self.assertTrue(r_b.is_success, r_b.failure)
        obs = ctrl.session.core_reply_observations
        while pending := obs._pending - obs._intervention_tasks:
            await asyncio.gather(*tuple(pending))
        ctx_a = r_a.unwrap()["context"]
        ctx_b = r_b.unwrap()["context"]

        api = UnifiedCompanionExtensionAPI(ctrl, claim=True)
        self.addCleanup(api.close_memory_providers)
        reg = memory_provider_registry(ctrl.context)
        plugin, _star = self._register_plugin_star(activated=True)
        reg_id = api.register_memory_provider(
            "memory_companion",
            plugin=plugin,
            read=lambda _req: {"items": []},
            handles_model_memory=True,
            linked_memory_read=True,
        )

        # Link Account A & B under default Persona A ("[%default:original]").
        app = ctrl.session.application
        persona_token_a = app.private_account_link_persona(member_for(ctx_a))
        self.assertEqual(persona_token_a, f"{DEFAULT_PERSONA_PREFIX}original]")
        links = PrivateAccountLinks(ctrl.runtime)
        links.configure(
            ctx_a,
            (ctx_a, ctx_b),
            persona_id=persona_token_a,
            expected_revision=links.read()["revision"],
            share_context=True,
            operation_key="link-default-a",
            operator_id="admin",
            at=self.clock.now(),
            memory={"enabled": True, "history": "since_enabled", "confirmation": CONFIRMATION},
        )
        session_a = f"{ctx_a.scope.platform}:FriendMessage:{ctx_a.scope.session_id}"
        lease_a = api.acquire_linked_memory_scope(
            session_a, caller_provider_id="memory_companion", registration_id=reg_id,
        )
        self.assertIsInstance(lease_a, dict)
        self.assertEqual(lease_a["persona_id"], f"{DEFAULT_PERSONA_PREFIX}original]")

        # Switch global AstrBot default persona from "original" -> "second"!
        self.native.persona_manager.selected_default_persona_v3 = {"name": "second"}
        self.native.persona_manager.default_persona = "second"
        self.native.agent_configuration = {"provider_settings": {"default_personality": "second"}}

        # 0ms immediate invalidation of lease_a -> persona_switched!
        self.assertIsNone(
            api.validate_linked_memory_scope(
                lease_a["lease_id"], caller_provider_id="memory_companion", registration_id=reg_id,
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "persona_switched")
        # Acquiring before re-consenting under new default persona -> None (never Persona A's scope)!
        self.assertIsNone(
            api.acquire_linked_memory_scope(
                session_a, caller_provider_id="memory_companion", registration_id=reg_id,
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "persona_switched")

        # Re-link explicitly under new default Persona B ("[%default:second]").
        persona_token_b = app.private_account_link_persona(member_for(ctx_a))
        self.assertEqual(persona_token_b, f"{DEFAULT_PERSONA_PREFIX}second]")
        links.configure(
            ctx_a,
            (ctx_a, ctx_b),
            persona_id=persona_token_b,
            expected_revision=links.read()["revision"],
            share_context=True,
            operation_key="link-default-b",
            operator_id="admin",
            at=self.clock.now(),
            memory={"enabled": True, "history": "since_enabled", "confirmation": CONFIRMATION},
        )
        # Re-acquire returns ONLY Persona B's scope, and lease_a stays permanently invalid!
        lease_b = api.acquire_linked_memory_scope(
            session_a, caller_provider_id="memory_companion", registration_id=reg_id,
        )
        self.assertIsInstance(lease_b, dict)
        self.assertEqual(lease_b["persona_id"], f"{DEFAULT_PERSONA_PREFIX}second]")
        self.assertNotEqual(lease_b["persona_id"], lease_a["persona_id"])
        self.assertIsNone(
            api.validate_linked_memory_scope(
                lease_a["lease_id"], caller_provider_id="memory_companion", registration_id=reg_id,
            )
        )
        self.assertIsInstance(
            api.validate_linked_memory_scope(
                lease_b["lease_id"], caller_provider_id="memory_companion", registration_id=reg_id,
            ),
            dict,
        )

    async def test_host_verified_session_account_instance_and_role_scoping(self):
        """Public leases bind strictly to host-confirmed session, live account instance, and current role."""
        reg = memory_provider_registry(self.controller.context)
        self._enable_linked_memory(enabled=True, op_key="link-host-verified")
        caller_id, reg_id, _plugin, _star = self._register_memory_caller("memory_companion")

        # 1) Valid acquire returns host-confirmed session, account instance, and role; matching assertions pass.
        lease = self.api.acquire_linked_memory_scope(
            self.session_a,
            caller_provider_id=caller_id,
            registration_id=reg_id,
            account_id=self.a.scope.account_id,
            role_id=self.a.role_binding.role.subject_id,
        )
        self.assertIsInstance(lease, dict)
        self.assertEqual(lease["session_id"], self.session_a)
        self.assertEqual(lease["account_id"], self.a.scope.account_id)
        self.assertEqual(lease["bot_id"], self.a.scope.bot_id)
        self.assertEqual(lease["owner_bot_id"], self.a.scope.account_id)
        self.assertEqual(lease["role_id"], self.a.role_binding.role.subject_id)

        # 2) Mismatched caller account_id or role_id on acquire fails closed (never trusts caller strings).
        self.assertIsNone(
            self.api.acquire_linked_memory_scope(
                self.session_a,
                caller_provider_id=caller_id,
                registration_id=reg_id,
                account_id="999999",
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "account_instance_mismatch")
        self.assertIsNone(
            self.api.acquire_linked_memory_scope(
                self.session_a,
                caller_provider_id=caller_id,
                registration_id=reg_id,
                role_id="role-b",
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "role_mismatch")

        # 3) Cross-session / cross-account / cross-role replay on validate fails closed without revoking valid lease.
        self.assertIsNone(
            self.api.validate_linked_memory_scope(
                lease["lease_id"],
                caller_provider_id=caller_id,
                registration_id=reg_id,
                session_id=self.session_b,
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "session_mismatch")
        self.assertIsNone(
            self.api.validate_linked_memory_scope(
                lease["lease_id"],
                caller_provider_id=caller_id,
                registration_id=reg_id,
                account_id=self.b.scope.account_id,
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "account_instance_mismatch")
        self.assertIsNone(
            self.api.validate_linked_memory_scope(
                lease["lease_id"],
                caller_provider_id=caller_id,
                registration_id=reg_id,
                role_id="role-b",
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "role_mismatch")
        # Owner revalidating with matching host-verified tuple still passes.
        self.assertIsInstance(
            self.api.validate_linked_memory_scope(
                lease["lease_id"],
                caller_provider_id=caller_id,
                registration_id=reg_id,
                session_id=self.session_a,
                account_id=self.a.scope.account_id,
                role_id=self.a.role_binding.role.subject_id,
            ),
            dict,
        )

        # 4) Live account instance disconnect immediately blocks validate & acquire (0ms fail-closed).
        platform_a = self.native.platforms["qq-main"]
        orig_clients = dict(platform_a.client._wsr_api_clients)
        platform_a.client._wsr_api_clients.pop("100", None)
        self.controller.session.bridge.connections.refresh()
        self.assertIsNone(
            self.api.validate_linked_memory_scope(
                lease["lease_id"], caller_provider_id=caller_id, registration_id=reg_id,
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "account_instance_unavailable")
        self.assertIsNone(
            self.api.acquire_linked_memory_scope(
                self.session_a, caller_provider_id=caller_id, registration_id=reg_id,
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "account_instance_unavailable")

        # 5) Reconnect with a fresh transport -> fresh lease works; replacing transport invalidates old lease!
        platform_a.client._wsr_api_clients["100"] = object()
        self.controller.session.bridge.connections.refresh()
        lease_2 = self.api.acquire_linked_memory_scope(
            self.session_a, caller_provider_id=caller_id, registration_id=reg_id,
        )
        self.assertIsInstance(lease_2, dict)
        platform_a.client._wsr_api_clients["100"] = object()
        self.controller.session.bridge.connections.refresh()
        self.assertIsNone(
            self.api.validate_linked_memory_scope(
                lease_2["lease_id"], caller_provider_id=caller_id, registration_id=reg_id,
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "account_instance_changed")
        platform_a.client._wsr_api_clients.update(orig_clients)
        self.controller.session.bridge.connections.refresh()

        # 6) Unconfirmed session (missing host.multi.active) fails closed!
        lease_3 = self.api.acquire_linked_memory_scope(
            self.session_a, caller_provider_id=caller_id, registration_id=reg_id,
        )
        self.assertIsInstance(lease_3, dict)
        with self.controller.runtime.transaction() as conn:
            conn.execute("DELETE FROM runtime_metadata WHERE key = ?", ("host.multi.active:first",))
        self.assertIsNone(
            self.api.validate_linked_memory_scope(
                lease_3["lease_id"], caller_provider_id=caller_id, registration_id=reg_id,
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "session_unconfirmed")
        self.assertIsNone(
            self.api.acquire_linked_memory_scope(
                self.session_a, caller_provider_id=caller_id, registration_id=reg_id,
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "session_unconfirmed")

    async def test_default_persona_uses_conversation_effective_config_over_global_manager(self):
        """Conversation effective config (get_config(umo=...)) takes precedence over global persona_manager."""
        cfg = multi_config(
            personas=[
                dict(bot_id="bot-a", persona_id="[%None]", role_id="role-default"),
                dict(bot_id="bot-b", persona_id="[%None]", role_id="role-default"),
            ],
        )
        per_umo_cfg = {
            "qq-main:FriendMessage:200": {
                "agent": {"runtime": "astrbot", "config": {"persona": {"persona_id": "original"}}},
            },
            "qq-second:FriendMessage:200": {
                "agent": {"runtime": "astrbot", "config": {"persona": {"persona_id": "original"}}},
            },
        }
        # Deliberately set a DIFFERENT stale global persona_manager default to prove effective config wins!
        self.native.persona_manager.selected_default_persona_v3 = {"name": "stale_global"}
        self.native.persona_manager.default_persona = "stale_global"
        orig_get_config = self.native.get_config
        self.native.get_config = lambda *, umo=None: dict(per_umo_cfg.get(umo, {}))
        self.addCleanup(setattr, self.native, "get_config", orig_get_config)

        self.window_personas["qq-main:FriendMessage:200"] = None
        self.window_personas["qq-second:FriendMessage:200"] = None
        self.native.selections["qq-main"] = "original"
        self.native.selections["qq-second"] = "original"
        eff_root = self.root / "effective-config-default-host"
        eff_root.mkdir(parents=True, exist_ok=True)
        from astrbot_host.multi_controller import AstrBotMultiController

        ctrl = AstrBotMultiController(self.native, cfg, eff_root, native_types=self.types, now=self.clock.now)
        self.addAsyncCleanup(ctrl.terminate)
        self.assertTrue((await ctrl.initialize_profile()).is_success)
        self.assertTrue((await ctrl.start()).is_success)
        await ctrl.session.account_recovery.refresh(wait=True)

        ev_a = self.event("first", "eff-m1", "hi effective")
        ev_b = self.event("second", "eff-m2", "hi effective")
        self.window_personas[ev_a.unified_msg_origin] = None
        self.window_personas[ev_b.unified_msg_origin] = None
        r_a = await ctrl.prepare_core_reply(ev_a)
        r_b = await ctrl.prepare_core_reply(ev_b)
        self.assertTrue(r_a.is_success, r_a.failure)
        self.assertTrue(r_b.is_success, r_b.failure)
        obs = ctrl.session.core_reply_observations
        while pending := obs._pending - obs._intervention_tasks:
            await asyncio.gather(*tuple(pending))
        ctx_a = r_a.unwrap()["context"]
        ctx_b = r_b.unwrap()["context"]

        api = UnifiedCompanionExtensionAPI(ctrl, claim=True)
        self.addCleanup(api.close_memory_providers)
        reg = memory_provider_registry(ctrl.context)
        plugin, _star = self._register_plugin_star(activated=True)
        reg_id = api.register_memory_provider(
            "memory_companion",
            plugin=plugin,
            read=lambda _req: {"items": []},
            handles_model_memory=True,
            linked_memory_read=True,
        )

        # Effective config says "original" (overriding stale_global) -> resolves [%default:original].
        app = ctrl.session.application
        token_a = app.private_account_link_persona(member_for(ctx_a))
        self.assertEqual(token_a, f"{DEFAULT_PERSONA_PREFIX}original]")
        links = PrivateAccountLinks(ctrl.runtime)
        links.configure(
            ctx_a,
            (ctx_a, ctx_b),
            persona_id=token_a,
            expected_revision=links.read()["revision"],
            share_context=True,
            operation_key="link-eff-orig",
            operator_id="admin",
            at=self.clock.now(),
            memory={"enabled": True, "history": "since_enabled", "confirmation": CONFIRMATION},
        )
        session_a = f"{ctx_a.scope.platform}:FriendMessage:{ctx_a.scope.session_id}"
        lease = api.acquire_linked_memory_scope(
            session_a, caller_provider_id="memory_companion", registration_id=reg_id,
        )
        self.assertIsInstance(lease, dict)
        self.assertEqual(lease["persona_id"], f"{DEFAULT_PERSONA_PREFIX}original]")

        # Switching ONLY session_a's effective config (global persona_manager unchanged!) -> 0ms persona_switched!
        per_umo_cfg[session_a] = {
            "agent": {"runtime": "astrbot", "config": {"persona": {"persona_id": "second"}}},
        }
        self.assertIsNone(
            api.validate_linked_memory_scope(
                lease["lease_id"], caller_provider_id="memory_companion", registration_id=reg_id,
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "persona_switched")
        # Per-conversation divergence (session_a="second", session_b="original") blocks acquire too!
        self.assertIsNone(
            api.acquire_linked_memory_scope(
                session_a, caller_provider_id="memory_companion", registration_id=reg_id,
            )
        )
        self.assertEqual(reg.last_linked_scope_denial_reason, "persona_switched")

        # Explicitly disabling default persona ([%None]) in conversation effective config MUST fail closed
        # and NEVER fall back to global persona_manager!
        per_umo_cfg[session_a] = {
            "agent": {"runtime": "astrbot", "config": {"persona": {"persona_id": "[%None]"}}},
        }
        self.assertIsNone(resolve_default_persona_id(self.native, member_for(ctx_a), umo=session_a))

        # Delegating to "default" in effective config uses persona_manager.selected_default_persona_v3.
        per_umo_cfg[session_a] = {
            "agent": {"runtime": "astrbot", "config": {"persona": {"persona_id": "default"}}},
        }
        self.assertEqual(resolve_default_persona_id(self.native, member_for(ctx_a), umo=session_a), "stale_global")

        # Raising get_config fails closed (never falls back to global persona_manager).
        def _boom(*, umo=None):
            raise RuntimeError("config unavailable")

        self.assertIsNone(
            resolve_default_persona_id(
                NS(persona_manager=self.native.persona_manager, get_config=_boom),
                member_for(ctx_a),
                umo=session_a,
            )
        )


class ProactiveContinuityAndTimeAwarenessTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = await self.start_host()
        self.observer = self.controller.session.core_reply_observations

    async def _flush(self):
        while pending := self.observer._pending - self.observer._intervention_tasks:
            await asyncio.gather(*tuple(pending))

    def _fake_conv_manager(self, umo: str, cid: str, initial_history=None):
        store = {
            (umo, cid): NS(
                user_id=umo,
                cid=cid,
                history=list(initial_history or []),
                updated_at=self.clock.now().timestamp(),
                seq=1304,
            )
        }
        update_calls = []

        async def get_curr_conversation_id(u):
            return cid if u == umo else None

        async def get_conversation(u, c, create_if_not_exists=False):
            return store.get((u, c))

        async def update_conversation(u, c, history=None, **kwargs):
            conv = store[(u, c)]
            if history is not None:
                delta = max(1, len(history) - len(conv.history))
                conv.history = list(history)
                conv.seq += delta
            conv.updated_at = self.clock.now().timestamp()
            update_calls.append((u, c, list(conv.history)))

        async def append_history(*args, **kwargs):
            raise AssertionError("append_history must never be invoked during on_llm_request")

        return NS(
            get_curr_conversation_id=get_curr_conversation_id,
            get_conversation=get_conversation,
            update_conversation=update_conversation,
            append_history=append_history,
            _store=store,
            _update_calls=update_calls,
        )

    async def test_durable_watermark_persists_beyond_turn1_and_survives_overnight_and_updated_at_bump(self):
        # Turn 0: initial conversation.
        res0 = await self.controller.prepare_core_reply(self.event("first", "t0", "晚安啦"))
        self.assertTrue(res0.is_success, res0.failure)
        await self._flush()
        prep0 = res0.unwrap()
        ctx = prep0["context"]
        umo = f"{ctx.scope.platform}:FriendMessage:{ctx.scope.session_id}"
        cid = ctx.scope.conversation_id.removeprefix("astrbot-conversation:").split(":v2-role:", 1)[0]

        # Simulate proactive message delivered in evening, then 16 hours overnight wait across midnight.
        self.clock.advance(timedelta(hours=14))
        proactive_at = stamp(self.clock.now())
        proactive_text = "刚在阳台看到超级好看的晚霞，拍下来给你看！"

        # Even 14+ hours later across midnight, durable watermark sync appends without 2h staleness drop!
        self.clock.advance(timedelta(hours=14))
        conv_mgr = self._fake_conv_manager(
            umo, cid, initial_history=[{"role": "user", "content": "晚安啦"}, {"role": "assistant", "content": "晚安"}]
        )
        # Simulate metadata bump on conversation.updated_at AFTER proactive delivery!
        conv_obj = conv_mgr._store[(umo, cid)]
        conv_obj.updated_at = (self.clock.now() - timedelta(minutes=1)).timestamp()

        # Turn 1: user finally replies 14h later; eager_append didn't run, so fallback sync must run AND persist!
        ev1 = self.event("first", "t1", "哇真的吗，快给我看看")
        res1 = await self.controller.prepare_core_reply(ev1)
        self.assertTrue(res1.is_success, res1.failure)
        await self._flush()
        prep1 = res1.unwrap()
        materials = [{
            "kind": "confirmed_background_message",
            "content": {
                "owner": "proactive.contact",
                "ref": "sent_overnight_1",
                "delivered_at": proactive_at,
                "text": proactive_text,
                "part": {"sequence": 1, "part_count": 1},
            },
        }]
        prep1.update(
            native_contact_parts=(("sent_overnight_1", 1),),
            prompt_instruction="主动消息",
            prompt_context_instruction="主动消息",
            prompt_context_blocks=({"title": "主动消息", "materials": materials},),
        )
        ev1.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prep1})

        base_system = "SYSTEM_PREFIX_BYTE_LOCKED"
        req1 = NS(
            system_prompt=base_system,
            prompt="哇真的吗，快给我看看",
            extra_user_content_parts=[],
            conversation=NS(cid=cid, updated_at=conv_obj.updated_at),
            contexts=[{"role": "user", "content": "晚安啦"}, {"role": "assistant", "content": "晚安"}],
        )
        prefix_before = list(req1.contexts)
        await inject_core_reply_perception_context(
            ev1,
            req1,
            native_context=NS(conversation_manager=conv_mgr),
            application=self.app,
        )

        # 1) 0% KV prefix mutation: system_prompt and earlier contexts[:-1] byte-identical!
        self.assertEqual(req1.system_prompt, base_system)
        self.assertEqual(req1.contexts[: len(prefix_before)], prefix_before)
        # 2) HARD INVARIANT: on_llm_request ONLY injects into in-memory req1.contexts and
        #    NEVER calls update_conversation() while ConversationEventWriter is open!
        self.assertEqual(req1.contexts[-1], {"role": "assistant", "content": proactive_text})
        self.assertEqual(len(conv_mgr._update_calls), 0)
        self.assertEqual(conv_obj.seq, 1304)
        # Post-turn fallback persists cleanly after turn.finished releases session_lock.
        flushed = await flush_pending_proactive_history_persist(
            ev1,
            native_context=NS(conversation_manager=conv_mgr),
            application=self.app,
        )
        self.assertTrue(flushed)
        self.assertEqual(conv_obj.history[-1], {"role": "assistant", "content": proactive_text})
        wm = _read_native_sync_watermark(self.app.runtime, umo, cid)
        self.assertEqual(len(wm["synced_keys"]), 1)

        # 3) Zone C interaction_gap carries awaiting_reply_to_proactive + intervening_messages=0 + hint!
        payload1 = _extract_v2_context_payload(req1)
        self.assertIsNotNone(payload1)
        gap = payload1["conversation"]["interaction_gap"]
        self.assertEqual(gap["band"], "overnight")
        self.assertEqual(gap["thread_state"], "awaiting_reply_to_proactive")
        self.assertEqual(gap["intervening_messages"], 0)
        self.assertTrue(gap["last_proactive_sent_local"])
        self.assertIn("主动", gap["continuity_hint"])

        # 4) Dedicated recent_proactive_messages slot & <companion_scene> formatters!
        self.assertIn("recent_proactive_messages", payload1)
        self.assertEqual(len(payload1["recent_proactive_messages"]), 1)
        self.assertLessEqual(len(payload1["recent_proactive_messages"][0]["text"]), 160)
        slot_text = format_proactive_scene_slot(payload1)
        self.assertIn("[刚发的主动消息]", slot_text)
        self.assertIn(proactive_text, slot_text)
        gap_phrase = format_interaction_gap_phrase(gap, current_period="上午")
        self.assertIn("主动发消息", gap_phrase)
        self.assertIn("期间没有其他插话", gap_phrase)

        # 5) Turn 2: persisted history STILL has the proactive message; watermark prevents duplicate append!
        req2 = NS(
            system_prompt=base_system,
            prompt="拍得真好",
            extra_user_content_parts=[],
            conversation=NS(cid=cid, updated_at=conv_obj.updated_at),
            contexts=list(conv_obj.history) + [
                {"role": "user", "content": "哇真的吗，快给我看看"},
                {"role": "assistant", "content": "诺，给你看！"},
            ],
        )
        before_len = len(req2.contexts)
        appended_again = _sync_native_contact_history(
            req2,
            prep1,
            {"before_input": [{
                "speaker": "assistant",
                "text": proactive_text,
                "at": proactive_at,
                "sent_ref": "sent_overnight_1",
                "part": {"sequence": 1},
            }]},
            runtime=self.app.runtime,
        )
        self.assertEqual(appended_again, [])
        self.assertEqual(len(req2.contexts), before_len)

        # 6) Zone C P-frame delta tracker never elides recent_proactive_messages.
        tracker = ZoneCStateFingerprintTracker()
        d_turn1 = {
            "companion_background": {
                "sections": [{
                    "title": "角色当前状态",
                    "instruction": "以下是当前角色的实时状态与背景参考信息，仅作理解用。",
                    "values": {
                        "mood": "开心",
                        "energy": 80,
                        "location": "书房窗边",
                        "summary": "刚泡好一杯热茶，窗外光线柔和，心情平稳放松，正准备继续看几页书。",
                    },
                }]
            },
            "recent_proactive_messages": payload1["recent_proactive_messages"],
        }
        tracker.slim_details(
            d_turn1,
            window_key=ctx.key,
            conversation_cid=cid,
            turn_ref="t1",
            host_history_len=3,
            persisted_in_history=True,
        )
        slim2, metrics2 = tracker.slim_details(
            d_turn1,
            window_key=ctx.key,
            conversation_cid=cid,
            turn_ref="t2",
            host_history_len=5,
            persisted_in_history=True,
        )
        self.assertEqual(metrics2["mode"], "delta")
        self.assertEqual(slim2["recent_proactive_messages"], payload1["recent_proactive_messages"])

    async def test_reset_boundary_blocks_pre_reset_proactive_sync_100_percent(self):
        res0 = await self.controller.prepare_core_reply(self.event("first", "r0", "你好"))
        self.assertTrue(res0.is_success, res0.failure)
        await self._flush()
        ctx = res0.unwrap()["context"]
        umo = f"{ctx.scope.platform}:FriendMessage:{ctx.scope.session_id}"
        cid = ctx.scope.conversation_id.removeprefix("astrbot-conversation:").split(":v2-role:", 1)[0]

        proactive_at = stamp(self.clock.now())
        self.clock.advance(timedelta(minutes=10))
        # Record /reset boundary after the proactive message!
        from companion_v2.conversation.reset import ConversationWindow, reset_window
        reset_window(
            self.app.runtime,
            ConversationWindow.from_scope(ctx.scope),
            reset_id="reset-test-proactive-1",
            at=self.clock.now(),
        )
        self.clock.advance(timedelta(minutes=5))

        conv_mgr = self._fake_conv_manager(umo, cid, initial_history=[])
        delivery = {
            "owner": "proactive.contact",
            "context": ctx,
            "delivered_at": proactive_at,
            "observed_at": stamp(self.clock.now()),
            "text": "重置前发过的主动消息",
            "part": {"sequence": 1, "part_count": 1},
        }
        # Eager append must refuse pre-reset delivery.
        wrote = await eager_append_background_delivery_to_conversation(
            NS(conversation_manager=conv_mgr), delivery, runtime=self.app.runtime,
        )
        self.assertFalse(wrote)
        self.assertEqual(conv_mgr._store[(umo, cid)].history, [])

        # Fallback sync must ALSO refuse pre-reset delivery.
        req = NS(conversation=NS(cid=cid, updated_at=0), contexts=[])
        prep = {"context": ctx, "native_contact_parts": (("sent_old", 1),)}
        appended = _sync_native_contact_history(
            req,
            prep,
            {"before_input": [{
                "speaker": "assistant",
                "text": "重置前发过的主动消息",
                "at": proactive_at,
                "sent_ref": "sent_old",
                "part": {"sequence": 1},
            }]},
            runtime=self.app.runtime,
        )
        self.assertEqual(appended, [])
        self.assertEqual(req.contexts, [])

    def test_project_interaction_gap_backwards_compat_and_proactive_time_anchors(self):
        t0 = datetime(2026, 12, 10, 22, 0, tzinfo=timezone(timedelta(hours=8)))
        # Default 3-key shape preserved verbatim.
        base = project_interaction_gap(t0 + timedelta(minutes=2), t0, "Asia/Shanghai")
        self.assertEqual(base, {"band": "in_flow", "elapsed_minutes": 2, "days_apart": 0})

        # 5 min, 3h (same_day_pause), 14h (overnight) with awaiting_proactive_reply=True.
        g5m = project_interaction_gap(t0 + timedelta(minutes=5), t0, "Asia/Shanghai", awaiting_proactive_reply=True)
        self.assertEqual(g5m["band"], "in_flow")
        self.assertEqual(g5m["thread_state"], "awaiting_reply_to_proactive")
        self.assertEqual(g5m["intervening_messages"], 0)
        self.assertEqual(g5m["last_proactive_sent_local"], "2026-12-10 22:00")

        g3h = project_interaction_gap(
            datetime(2026, 12, 10, 17, 0, tzinfo=timezone(timedelta(hours=8))),
            datetime(2026, 12, 10, 14, 0, tzinfo=timezone(timedelta(hours=8))),
            "Asia/Shanghai",
            awaiting_proactive_reply=True,
        )
        self.assertEqual(g3h["band"], "same_day_pause")
        self.assertEqual(g3h["thread_state"], "awaiting_reply_to_proactive")

        g14h = project_interaction_gap(t0 + timedelta(hours=14), t0, "Asia/Shanghai", awaiting_proactive_reply=True)
        self.assertEqual(g14h["band"], "overnight")
        self.assertEqual(g14h["thread_state"], "awaiting_reply_to_proactive")
        self.assertIn("awaiting_reply_to_proactive", SENT_CONTINUATION_INSTRUCTION)

    async def test_on_llm_request_does_not_deadlock_when_non_reentrant_session_lock_already_held(self):
        """Regression for P0 live deadlock: pipeline holds non-reentrant session_lock(umo) during on_llm_request."""
        res0 = await self.controller.prepare_core_reply(self.event("first", "dl0", "你好呀"))
        self.assertTrue(res0.is_success, res0.failure)
        await self._flush()
        ctx = res0.unwrap()["context"]
        umo = f"{ctx.scope.platform}:FriendMessage:{ctx.scope.session_id}"
        cid = ctx.scope.conversation_id.removeprefix("astrbot-conversation:").split(":v2-role:", 1)[0]

        self.clock.advance(timedelta(minutes=20))
        proactive_at = stamp(self.clock.now())
        proactive_text = "刚忙完过来找你聊两句"
        self.clock.advance(timedelta(minutes=15))

        conv_mgr = self._fake_conv_manager(
            umo, cid, initial_history=[{"role": "user", "content": "你好呀"}, {"role": "assistant", "content": "嗨"}]
        )
        conv_obj = conv_mgr._store[(umo, cid)]

        ev1 = self.event("first", "dl1", "我回来啦")
        res1 = await self.controller.prepare_core_reply(ev1)
        self.assertTrue(res1.is_success, res1.failure)
        await self._flush()
        prep1 = res1.unwrap()
        prep1.update(
            native_contact_parts=(("sent_dl_1", 1),),
            prompt_instruction="主动消息",
            prompt_context_instruction="主动消息",
            prompt_context_blocks=({"title": "主动消息", "materials": [{
                "kind": "confirmed_background_message",
                "content": {
                    "owner": "proactive.contact",
                    "ref": "sent_dl_1",
                    "delivered_at": proactive_at,
                    "text": proactive_text,
                    "part": {"sequence": 1, "part_count": 1},
                },
            }]},),
        )
        ev1.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prep1})

        req1 = NS(
            system_prompt="SYS",
            prompt="我回来啦",
            extra_user_content_parts=[],
            conversation=NS(cid=cid, updated_at=conv_obj.updated_at),
            contexts=[{"role": "user", "content": "你好呀"}, {"role": "assistant", "content": "嗨"}],
        )

        # Simulate AstrBot's non-reentrant asyncio.Lock ALREADY HELD by the active pipeline turn!
        non_reentrant_lock = asyncio.Lock()

        @asynccontextmanager
        async def held_session_lock(target_umo: str):
            assert target_umo == umo
            await non_reentrant_lock.acquire()
            try:
                yield
            finally:
                non_reentrant_lock.release()

        async with non_reentrant_lock:
            with patch.object(core_reply_perception_mod, "_acquire_session_lock", side_effect=held_session_lock):
                t0 = time.monotonic()
                await asyncio.wait_for(
                    inject_core_reply_perception_context(
                        ev1,
                        req1,
                        native_context=NS(conversation_manager=conv_mgr),
                        application=self.app,
                    ),
                    timeout=1.0,
                )
                elapsed_ms = (time.monotonic() - t0) * 1000.0
                self.assertLess(elapsed_ms, 500.0)
                # Hard invariant: on_llm_request NEVER calls update_conversation/append_history,
                # yet STILL injects proactive entry into in-memory req1.contexts!
                self.assertEqual(req1.contexts[-1], {"role": "assistant", "content": proactive_text})
                self.assertEqual(len(conv_mgr._update_calls), 0)
                self.assertEqual(conv_obj.seq, 1304)

                # Schedule post-turn persist while session_lock is still held (simulating on_agent_done);
                # it must NOT block and must wait until session_lock releases after turn.finished.
                post_task = schedule_post_turn_proactive_persist(
                    ev1,
                    native_context=NS(conversation_manager=conv_mgr),
                    application=self.app,
                    lock_timeout=2.0,
                )
                self.assertIsNotNone(post_task)
                await asyncio.sleep(0.02)
                self.assertFalse(post_task.done())
                self.assertEqual(len(conv_mgr._update_calls), 0)

                # External caller (acquire_lock=True) must also time out cleanly instead of hanging forever!
                t1 = time.monotonic()
                persisted = await asyncio.wait_for(
                    _persist_synced_proactive_entries(
                        NS(conversation_manager=conv_mgr),
                        umo,
                        cid,
                        [("ext-key-1", proactive_at, "assistant", "外部写入测试")],
                        runtime=self.app.runtime,
                        acquire_lock=True,
                        lock_timeout=0.05,
                    ),
                    timeout=1.0,
                )
                self.assertFalse(persisted)
                self.assertLess((time.monotonic() - t1) * 1000.0, 500.0)

        # Once session_lock is released (turn.finished), post_task finishes cleanly!
        with patch.object(core_reply_perception_mod, "_acquire_session_lock", side_effect=held_session_lock):
            self.assertTrue(await asyncio.wait_for(post_task, timeout=1.0))
        self.assertEqual(conv_obj.history[-1], {"role": "assistant", "content": proactive_text})
        self.assertEqual(len(conv_mgr._update_calls), 1)
        wm = _read_native_sync_watermark(self.app.runtime, umo, cid)
        self.assertEqual(len(wm["synced_keys"]), 1)

    async def test_pre_turn_admission_sync_eliminates_conversation_conflict_and_preserves_order(self):
        """Regression for P1 ConversationConflictError: pre-turn admission sync persists before
        AgentRuntime snapshots ConversationEventWriter.expected_seq, and on_llm_request never calls update_conv.
        """
        res0 = await self.controller.prepare_core_reply(self.event("first", "cc0", "早安呀"))
        self.assertTrue(res0.is_success, res0.failure)
        await self._flush()
        ctx = res0.unwrap()["context"]
        umo = f"{ctx.scope.platform}:FriendMessage:{ctx.scope.session_id}"
        cid = ctx.scope.conversation_id.removeprefix("astrbot-conversation:").split(":v2-role:", 1)[0]

        self.clock.advance(timedelta(minutes=25))
        proactive_at_1 = stamp(self.clock.now())
        proactive_text_1 = "刚才窗外起风了，记得添件外套"
        self.clock.advance(timedelta(seconds=3))
        proactive_at_2 = stamp(self.clock.now())
        proactive_text_2 = "我先泡杯热茶等你回来"
        self.clock.advance(timedelta(minutes=10))

        conv_mgr = self._fake_conv_manager(
            umo, cid, initial_history=[{"role": "user", "content": "早安呀"}, {"role": "assistant", "content": "早安"}]
        )
        conv_obj = conv_mgr._store[(umo, cid)]
        native_ctx = NS(conversation_manager=conv_mgr)

        ev1 = self.event("first", "cc1", "收到啦，刚到家")
        res1 = await self.controller.prepare_core_reply(ev1)
        self.assertTrue(res1.is_success, res1.failure)
        await self._flush()
        prep1 = res1.unwrap()
        prep1.update(
            native_contact_parts=(("sent_cc_1", 1), ("sent_cc_1", 2)),
            prompt_instruction="主动消息",
            prompt_context_instruction="主动消息",
            prompt_context_blocks=({"title": "主动消息", "materials": [
                {
                    "kind": "confirmed_background_message",
                    "content": {
                        "owner": "proactive.contact",
                        "ref": "sent_cc_1",
                        "delivered_at": proactive_at_1,
                        "text": proactive_text_1,
                        "part": {"sequence": 1, "part_count": 2},
                    },
                },
                {
                    "kind": "confirmed_background_message",
                    "content": {
                        "owner": "proactive.contact",
                        "ref": "sent_cc_1",
                        "delivered_at": proactive_at_2,
                        "text": proactive_text_2,
                        "part": {"sequence": 2, "part_count": 2},
                    },
                },
            ]},),
        )
        ev1.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prep1})

        # Step 1: Pre-turn admission sync runs BEFORE AgentRuntime snapshots expected_seq.
        synced_pre = await sync_proactive_history_before_turn(
            ev1, prep1, native_context=native_ctx, application=self.app,
        )
        self.assertTrue(synced_pre)
        self.assertEqual(conv_obj.seq, 1306)
        self.assertEqual(
            [m["content"] for m in conv_obj.history[-2:]],
            [proactive_text_1, proactive_text_2],
        )
        # Idempotent re-call must do 0 extra DB writes and 0 duplicates.
        self.assertFalse(
            await sync_proactive_history_before_turn(
                ev1, prep1, native_context=native_ctx, application=self.app,
            )
        )
        self.assertEqual(len(conv_mgr._update_calls), 1)

        # Step 2: AgentRuntime snapshots expected_seq=1306 and opens ConversationEventWriter.
        expected_seq = conv_obj.seq
        req1 = NS(
            system_prompt="SYS",
            prompt="收到啦，刚到家",
            extra_user_content_parts=[],
            conversation=NS(cid=cid, updated_at=conv_obj.updated_at),
            contexts=list(conv_obj.history),
        )
        updates_before_hook = len(conv_mgr._update_calls)

        # Step 3: on_llm_request runs -> MUST NOT mutate DB or bump seq, and produces 0 duplicates.
        await inject_core_reply_perception_context(
            ev1, req1, native_context=native_ctx, application=self.app,
        )
        self.assertEqual(len(conv_mgr._update_calls), updates_before_hook)
        self.assertEqual(conv_obj.seq, expected_seq)
        # Simulated ConversationEventWriter.start_turn() revision assertion:
        self.assertEqual(conv_obj.seq, expected_seq, "ConversationConflictError must never occur!")
        self.assertEqual(
            [m["content"] for m in req1.contexts],
            ["早安呀", "早安", proactive_text_1, proactive_text_2],
        )

        # Step 4: Even if a brand-new proactive msg arrives mid-flight AFTER snapshot (no pre-turn sync),
        # on_llm_request ONLY injects in-memory into req.contexts -> expected_seq STILL matches!
        self.clock.advance(timedelta(seconds=5))
        proactive_at_3 = stamp(self.clock.now())
        proactive_text_3 = "顺便给你热了点心"
        self.clock.advance(timedelta(seconds=5))
        ev2 = self.event("first", "cc2", "太好啦")
        res2 = await self.controller.prepare_core_reply(ev2)
        self.assertTrue(res2.is_success, res2.failure)
        await self._flush()
        prep2 = res2.unwrap()
        prep2.update(
            native_contact_parts=(("sent_cc_mid", 1),),
            prompt_instruction="主动消息",
            prompt_context_instruction="主动消息",
            prompt_context_blocks=({"title": "主动消息", "materials": [{
                "kind": "confirmed_background_message",
                "content": {
                    "owner": "proactive.contact",
                    "ref": "sent_cc_mid",
                    "delivered_at": proactive_at_3,
                    "text": proactive_text_3,
                    "part": {"sequence": 1, "part_count": 1},
                },
            }]},),
        )
        ev2.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prep2})
        expected_seq_2 = conv_obj.seq
        req2 = NS(
            system_prompt="SYS",
            prompt="太好啦",
            extra_user_content_parts=[],
            conversation=NS(cid=cid, updated_at=conv_obj.updated_at),
            contexts=list(conv_obj.history),
        )
        await inject_core_reply_perception_context(
            ev2, req2, native_context=native_ctx, application=self.app,
        )
        # In-memory req2.contexts has proactive_text_3, while DB seq stays unchanged (0 conflict!).
        self.assertEqual(req2.contexts[-1], {"role": "assistant", "content": proactive_text_3})
        self.assertEqual(conv_obj.seq, expected_seq_2)
        self.assertEqual(len(conv_mgr._update_calls), updates_before_hook)
        # Simulate AstrBot 4.30 ConversationHistoryObserver committing proactive_text_3 + turn2 at save_history:
        conv_obj.history.extend([
            {"role": "assistant", "content": proactive_text_3},
            {"role": "user", "content": "太好啦"},
            {"role": "assistant", "content": "快趁热吃吧"},
        ])
        # Post-turn flush sees proactive_text_3 already in history -> 0 redundant update_conv calls + updates watermark!
        flushed_mid = await flush_pending_proactive_history_persist(
            ev2, native_context=native_ctx, application=self.app,
        )
        self.assertFalse(flushed_mid)
        self.assertEqual(len(conv_mgr._update_calls), updates_before_hook)
        self.assertEqual(
            sum(1 for m in conv_obj.history if m.get("content") == proactive_text_3),
            1,
        )


if __name__ == "__main__":
    unittest.main()
