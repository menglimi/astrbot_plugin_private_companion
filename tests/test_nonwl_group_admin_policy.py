"""Comprehensive tests for non-whitelisted group admin policy, group_access
configuration, pure-domain GroupCapabilityDecision, and ephemeral admin routing.
"""

from __future__ import annotations

import ast
from dataclasses import asdict
from datetime import timedelta
import json
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

import astrbot_host.voice as _canonical_astrbot_host_voice

# Ensure isolated main-entry test imports share the canonical astrbot_host.voice
# module so logger names stay invariant across subsequent tests in the same worker.
sys.modules.setdefault(
    "_companion_v2_handover_entry_test.astrbot_host.voice",
    _canonical_astrbot_host_voice,
)

from astrbot.api.message_components import At, Plain, Reply

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA, inject_core_reply_prompt, prepare_core_reply_event
from astrbot_host.core_reply_media_prompt import _resolve_media_presentation_block
from astrbot_host.core_reply_segmentation import prepare_core_reply_segmentation, segmentation_instruction
from astrbot_host.group_scope_resolver import (
    COMPANION_GROUP_ACCESS_ORIGIN_EXTRA,
    COMPANION_NON_WHITELISTED_MEMORY_MODE_EXTRA,
    get_frozen_group_decision,
)
from astrbot_host.group_settings import EphemeralGroupTarget, GroupTarget
from astrbot_host.pokes import capture_poke
from companion_v2.conversation.group_scope_policy import (
    GroupRouteOrigin,
    GroupScopeInput,
    NonWhitelistedAdminScope,
    NonWhitelistedGroupPolicy,
    NonWhitelistedMemoryMode,
    resolve_group_capability_decision,
)
from companion_v2.conversation.native_participation import native_participation_turn
from companion_v2.conversation.reply_settings import GROUP as REPLY_GROUP
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from tests.multi_host_support import MultiFixture, multi_config
from tests.test_outbound_protocol_floor import _FakeGroupEvent


REPO_ROOT = Path(__file__).resolve().parent.parent


class _Query(dict):
    def getlist(self, key):
        return [self[key]] if key in self else []


async def _call_api(handler, body=None, *, username="config-admin", query=None):
    async def read():
        return json.dumps(body, ensure_ascii=False).encode("utf-8")

    with patch(
        "astrbot_host.configuration_api.request",
        NS(username=username, query=_Query(query or {}), body=read),
    ):
        return await handler()


class GroupPolicyImportBoundaryTests(unittest.TestCase):
    """Verify zero astrbot/astrbot_host imports in pure-domain group policy modules."""

    def test_group_policy_modules_have_zero_astrbot_imports(self):
        for rel in (
            "companion_v2/conversation/group_scope_policy.py",
            "companion_v2/relationships/group_access.py",
        ):
            tree = ast.parse((REPO_ROOT / rel).read_text("utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(
                            alias.name.startswith("astrbot"),
                            f"Forbidden import {alias.name} in {rel}",
                        )
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    self.assertFalse(
                        mod.startswith("astrbot"),
                        f"Forbidden from-import {mod} in {rel}",
                    )


class PureDomainGroupPolicyTests(unittest.TestCase):
    """Exhaustive truth-table verification for GroupCapabilityDecision and EphemeralGroupTarget."""

    def test_ephemeral_group_target_preserves_binding_contract_asdict(self):
        normal = GroupTarget("grp-1", "qq-main", "100", "bot-a", "50000002")
        ephem = GroupTarget("ephem-1", "qq-main", "100", "bot-a", "50000002", ephemeral=True)
        self.assertFalse(normal.ephemeral)
        self.assertTrue(ephem.ephemeral)
        self.assertIsInstance(ephem, GroupTarget)
        self.assertIsInstance(ephem, EphemeralGroupTarget)
        self.assertEqual(
            list(asdict(normal).keys()),
            ["target_id", "platform_id", "account_id", "bot_id", "group_id"],
        )
        self.assertNotEqual(normal, ephem)

    def test_all_policies_and_guardrails_truth_table(self):
        for origin in (GroupRouteOrigin.EXPLICIT, GroupRouteOrigin.WILDCARD):
            d = resolve_group_capability_decision(
                GroupScopeInput(origin, True, True, False, False, False, NonWhitelistedGroupPolicy.OFF)
            )
            self.assertEqual(d.origin, origin)
            self.assertTrue(d.claim_turn)
            self.assertTrue(d.allow_passive_lurking_ingest)
            self.assertTrue(d.allow_eager_background_vision)
            self.assertTrue(d.allow_unsolicited_admission)
            self.assertTrue(d.allow_group_repeat)
            self.assertTrue(d.allow_group_pokes_and_proactive)
            self.assertTrue(d.persist_in_group_directory)
            self.assertTrue(d.enforce_protocol_floor)

        d_off = resolve_group_capability_decision(
            GroupScopeInput(
                GroupRouteOrigin.UNMANAGED, True, True, True, True, True,
                NonWhitelistedGroupPolicy.OFF,
            )
        )
        self.assertEqual(d_off.origin, GroupRouteOrigin.UNMANAGED)
        self.assertFalse(d_off.claim_turn)
        self.assertTrue(d_off.enforce_protocol_floor)

        d_sv = resolve_group_capability_decision(
            GroupScopeInput(
                GroupRouteOrigin.UNMANAGED, True, True, True, False, True,
                NonWhitelistedGroupPolicy.ADMIN_SPLIT_VOICE,
                NonWhitelistedAdminScope.ASTRBOT_ADMIN_OR_CORE,
                NonWhitelistedMemoryMode.READ_ONLY_ISOLATED,
            )
        )
        self.assertEqual(d_sv.origin, GroupRouteOrigin.ADMIN_BYPASS)
        self.assertTrue(d_sv.claim_turn)
        self.assertTrue(d_sv.lightweight_presentation_only)
        self.assertTrue(d_sv.allow_segmentation)
        self.assertTrue(d_sv.allow_voice)
        self.assertFalse(d_sv.allow_companion_prompt_and_tools)
        self.assertFalse(d_sv.allow_turn_vision_and_forwards)
        self.assertFalse(d_sv.allow_reactions_and_stickers)
        self.assertFalse(d_sv.allow_admin_turn_self_hosted_context)
        self.assertFalse(d_sv.allow_passive_lurking_ingest)
        self.assertFalse(d_sv.allow_eager_background_vision)
        self.assertFalse(d_sv.allow_unsolicited_admission)
        self.assertFalse(d_sv.allow_group_repeat)
        self.assertFalse(d_sv.allow_group_pokes_and_proactive)
        self.assertFalse(d_sv.persist_in_group_directory)

        d_full = resolve_group_capability_decision(
            GroupScopeInput(
                GroupRouteOrigin.UNMANAGED, True, True, True, False, True,
                NonWhitelistedGroupPolicy.ADMIN_FULL_COMPANION,
                NonWhitelistedAdminScope.ASTRBOT_ADMIN_OR_CORE,
                NonWhitelistedMemoryMode.FOLLOW_MEMORY_PLUGIN,
            )
        )
        self.assertEqual(d_full.origin, GroupRouteOrigin.ADMIN_BYPASS)
        self.assertTrue(d_full.claim_turn)
        self.assertFalse(d_full.lightweight_presentation_only)
        self.assertTrue(d_full.allow_segmentation)
        self.assertTrue(d_full.allow_voice)
        self.assertTrue(d_full.allow_companion_prompt_and_tools)
        self.assertTrue(d_full.allow_turn_vision_and_forwards)
        self.assertTrue(d_full.allow_reactions_and_stickers)
        self.assertTrue(d_full.allow_expression_style)
        self.assertTrue(d_full.allow_admin_turn_self_hosted_context)
        self.assertEqual(d_full.non_whitelisted_memory_mode, NonWhitelistedMemoryMode.FOLLOW_MEMORY_PLUGIN)
        for guardrail in (
            "allow_passive_lurking_ingest",
            "allow_eager_background_vision",
            "allow_unsolicited_admission",
            "allow_group_repeat",
            "allow_group_pokes_and_proactive",
            "persist_in_group_directory",
        ):
            self.assertFalse(getattr(d_full, guardrail), guardrail)

        d_stranger = resolve_group_capability_decision(
            GroupScopeInput(
                GroupRouteOrigin.UNMANAGED, True, True, False, False, True,
                NonWhitelistedGroupPolicy.ADMIN_FULL_COMPANION,
            )
        )
        self.assertFalse(d_stranger.claim_turn)
        self.assertEqual(d_stranger.origin, GroupRouteOrigin.UNMANAGED)

        d_unmentioned = resolve_group_capability_decision(
            GroupScopeInput(
                GroupRouteOrigin.UNMANAGED, True, True, True, True, False,
                NonWhitelistedGroupPolicy.ADMIN_FULL_COMPANION,
            )
        )
        self.assertFalse(d_unmentioned.claim_turn)
        self.assertEqual(d_unmentioned.origin, GroupRouteOrigin.UNMANAGED)

        d_core_blocked = resolve_group_capability_decision(
            GroupScopeInput(
                GroupRouteOrigin.UNMANAGED, True, True, True, False, True,
                NonWhitelistedGroupPolicy.ADMIN_FULL_COMPANION,
                NonWhitelistedAdminScope.CORE_ONLY,
            )
        )
        self.assertFalse(d_core_blocked.claim_turn)
        d_core_ok = resolve_group_capability_decision(
            GroupScopeInput(
                GroupRouteOrigin.UNMANAGED, True, True, False, True, True,
                NonWhitelistedGroupPolicy.ADMIN_FULL_COMPANION,
                NonWhitelistedAdminScope.CORE_ONLY,
            )
        )
        self.assertTrue(d_core_ok.claim_turn)
        self.assertEqual(d_core_ok.origin, GroupRouteOrigin.ADMIN_BYPASS)

        d_unmapped = resolve_group_capability_decision(
            GroupScopeInput(
                GroupRouteOrigin.UNMANAGED, True, False, True, True, True,
                NonWhitelistedGroupPolicy.ADMIN_FULL_COMPANION,
            )
        )
        self.assertFalse(d_unmapped.claim_turn)


class NonWhitelistedGroupEndToEndTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    """Real SQLite + MultiHostController + MultiHostSession integration tests."""

    async def _set_group_access(self, app, **changes):
        self._op_seq = getattr(self, "_op_seq", 0) + 1
        self.controller.register_routes()
        try:
            handlers = {route: handler for route, handler, _, _ in self.native.registered_web_apis}
            cfg_route = "/astrbot_plugin_private_companion/config"
            read_resp = await _call_api(handlers[cfg_route], query={"sections": "group_access"})
            self.assertEqual(read_resp["status"], "ok", read_resp)
            section = read_resp["data"]["sections"]["group_access"]
            save_resp = await _call_api(
                handlers[cfg_route + "/configure"],
                {
                    "section": "group_access",
                    "operation_key": f"set-group-access-{self._op_seq}",
                    "edit_token": section["edit_token"],
                    "changes": changes,
                },
            )
            self.assertEqual(save_resp["status"], "ok", save_resp)
            return save_resp["data"]
        finally:
            self.controller.unregister_routes()

    def _nonwl_event(
        self,
        *,
        group_id: str = "50000002",
        sender: str = "90000001",
        event_id: str = "5001",
        text: str = "测试非白名单群",
        role: str = "admin",
        mentioned_bot: bool = True,
        native_wakeup: bool = False,
        quoted_reply: Reply | None = None,
        sender_name: str = "管理员",
    ) -> _FakeGroupEvent:
        ev = _FakeGroupEvent(
            self.native.platforms["qq-main"],
            group_id=group_id,
            sender=sender,
            login="100",
            event_id=event_id,
            text=text,
            role=role,
            mentioned_bot=mentioned_bot,
            native_wakeup=native_wakeup,
            quoted_reply=quoted_reply,
            sender_name=sender_name,
        )
        self.window_personas[ev.unified_msg_origin] = "original"
        ev.created_at = self.clock.now().timestamp()
        return ev

    async def test_group_access_config_api_defaults_validation_and_immediate_apply(self):
        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()
        self.controller.register_routes()
        try:
            handlers = {route: handler for route, handler, _, _ in self.native.registered_web_apis}
            cfg_route = "/astrbot_plugin_private_companion/config"
            read_resp = await _call_api(handlers[cfg_route], query={"sections": "group_access"})
            self.assertEqual(read_resp["status"], "ok", read_resp)
            sec = read_resp["data"]["sections"]["group_access"]
            self.assertEqual(sec["scope"], "installation")
            self.assertEqual(sec["settings"]["non_whitelisted_policy"], "off")
            self.assertEqual(sec["settings"]["non_whitelisted_admin_scope"], "astrbot_admin_or_core")
            self.assertEqual(sec["settings"]["non_whitelisted_memory_mode"], "read_only_isolated")

            bad_resp = await _call_api(
                handlers[cfg_route + "/configure"],
                {
                    "section": "group_access",
                    "operation_key": "bad-enum",
                    "edit_token": sec["edit_token"],
                    "changes": {"non_whitelisted_policy": "invalid_value"},
                },
            )
            self.assertEqual(bad_resp["status"], "error")
            err_code = (
                bad_resp.get("code")
                or (bad_resp.get("error") or {}).get("code")
                or (bad_resp.get("data") or {}).get("code")
            )
            self.assertEqual(err_code, "group_access_configuration_invalid", bad_resp)

            before_contract = self.controller.settings.binding_contract
            good_resp = await _call_api(
                handlers[cfg_route + "/configure"],
                {
                    "section": "group_access",
                    "operation_key": "enable-full",
                    "edit_token": sec["edit_token"],
                    "changes": {
                        "non_whitelisted_policy": "admin_full_companion",
                        "non_whitelisted_memory_mode": "follow_memory_plugin",
                    },
                },
            )
            self.assertEqual(good_resp["status"], "ok", good_resp)
            self.assertEqual(self.controller.settings.binding_contract, before_contract)
            live = app.group_access_settings.policy_for_installation(app.runtime.installation_id)
            self.assertEqual(live["policy"], NonWhitelistedGroupPolicy.ADMIN_FULL_COMPANION)
            self.assertEqual(live["memory_mode"], NonWhitelistedMemoryMode.FOLLOW_MEMORY_PLUGIN)
        finally:
            self.controller.unregister_routes()

    async def test_policy_off_and_admin_split_voice_zero_db_write_and_symmetry(self):
        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()

        ev_off = self._nonwl_event(event_id="5100")
        early_off = await self.controller.observe_group_early(ev_off)
        self.assertIsNotNone(early_off.failure)
        self.assertFalse(self.controller.claims(ev_off))
        self.assertEqual(ev_off.get_extra(COMPANION_GROUP_ACCESS_ORIGIN_EXTRA), "unmanaged")
        self.assertEqual(ev_off.get_extra(COMPANION_NON_WHITELISTED_MEMORY_MODE_EXTRA), "read_only_isolated")

        await self._set_group_access(app, non_whitelisted_policy="admin_split_voice")
        before_counts = {
            table: app.runtime.read_one(f"SELECT COUNT(*) AS c FROM {table}", ())["c"]
            for table in ("identity_bindings", "identity_grants", "conversation_routes", "role_bindings")
        }

        ev_sv = self._nonwl_event(event_id="5101", text="帮我分段加语音回复")
        early_sv = await self.controller.observe_group_early(ev_sv)
        self.assertTrue(early_sv.is_success, early_sv.failure)
        self.assertTrue(early_sv.unwrap().get("lightweight_presentation_only"))
        self.assertEqual(ev_sv.get_extra(COMPANION_GROUP_ACCESS_ORIGIN_EXTRA), "admin_bypass")
        self.assertEqual(ev_sv.get_extra(COMPANION_NON_WHITELISTED_MEMORY_MODE_EXTRA), "read_only_isolated")
        self.assertTrue(self.controller.claims(ev_sv))
        target_sv = self.controller.target_for_event(ev_sv)
        self.assertIsNotNone(target_sv)
        self.assertTrue(target_sv.ephemeral)

        lw_res = await self.controller.prepare_lightweight_group_presentation(ev_sv, target_sv)
        self.assertTrue(lw_res.is_success, lw_res.failure)
        lw_prepared = lw_res.unwrap()
        self.assertTrue(lw_prepared["lightweight_presentation_only"])
        self.assertIsNone(lw_prepared["context"])
        self.assertIsNotNone(lw_prepared["segmentation_settings"])

        for table, prev in before_counts.items():
            now_c = app.runtime.read_one(f"SELECT COUNT(*) AS c FROM {table}", ())["c"]
            self.assertEqual(now_c, prev, f"admin_split_voice must not write to {table}")
        target_meta = app.runtime.read_one(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            ("host.multi.target:" + target_sv.target_id,),
        )
        self.assertIsNone(target_meta)

        lw_prepared["segmentation_settings"]["enabled"] = True
        lw_prepared["segmentation_settings"]["llm_controlled"] = True
        lw_prepared["voice_reply_policy"] = VoiceReplyPolicy(
            trigger_mode="always", generation_mode="model_tag", delivery_mode="voice_and_text",
        )
        lw_prepared["configured_voice_reply_policy"] = lw_prepared["voice_reply_policy"]
        prepare_core_reply_event(ev_sv, lw_prepared, authorize=lambda _p: None)
        prepare_core_reply_segmentation(ev_sv)
        ev_sv.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_reaction_reply"] = {"enabled": True, "capable": True}

        req = NS(system_prompt="基础人设")
        self.assertTrue(bool(segmentation_instruction(ev_sv, req)))
        inject_core_reply_prompt(ev_sv, req)
        self.assertIn("<pc_tts", req.system_prompt)
        media_block, _, _ = _resolve_media_presentation_block(ev_sv)
        self.assertIsNotNone(media_block)
        self.assertIn("<pc_tts", media_block)
        self.assertNotIn("<pc_reaction_expression>", media_block)

    async def test_admin_full_companion_isolated_context_and_guardrails(self):
        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()
        await self._set_group_access(
            app,
            non_whitelisted_policy="admin_full_companion",
            non_whitelisted_memory_mode="read_only_isolated",
        )
        before_targets = tuple(self.controller.settings.group_targets)
        before_contract = self.controller.settings.binding_contract

        # Non-admin strangers (even with @Bot) remain unmanaged
        for idx in range(3):
            s_ev = self._nonwl_event(
                sender=str(800001 + idx),
                event_id=str(6000 + idx),
                text=f"陌生群友水群消息 {idx}",
                role="member",
                mentioned_bot=(idx == 0),
                sender_name=f"路人{idx}",
            )
            s_early = await self.controller.observe_group_early(s_ev)
            self.assertIsNotNone(s_early.failure)
            self.assertFalse(self.controller.claims(s_ev))
            self.assertEqual(s_ev.get_extra(COMPANION_GROUP_ACCESS_ORIGIN_EXTRA), "unmanaged")

        # Untriggered admin message remains unmanaged
        untrig_ev = self._nonwl_event(
            event_id="6010",
            text="管理员随口说话没有叫机器人",
            role="admin",
            mentioned_bot=False,
        )
        u_early = await self.controller.observe_group_early(untrig_ev)
        self.assertIsNotNone(u_early.failure)
        self.assertFalse(self.controller.claims(untrig_ev))
        self.assertEqual(untrig_ev.get_extra(COMPANION_GROUP_ACCESS_ORIGIN_EXTRA), "unmanaged")

        # Admin Turn 1 with explicit @Bot enters admin_bypass
        turn1_ev = self._nonwl_event(
            event_id="7001",
            text="看看我拍的这张海边钢琴照片",
            role="admin",
            mentioned_bot=True,
            sender_name="管理员小和",
        )
        early1 = await self.controller.observe_group_early(turn1_ev)
        self.assertTrue(early1.is_success, early1.failure)
        ctx1 = early1.unwrap()
        decision1 = get_frozen_group_decision(turn1_ev)
        self.assertIsNotNone(decision1)
        self.assertEqual(decision1.origin, GroupRouteOrigin.ADMIN_BYPASS)
        self.assertEqual(turn1_ev.get_extra(COMPANION_GROUP_ACCESS_ORIGIN_EXTRA), "admin_bypass")
        self.assertEqual(turn1_ev.get_extra(COMPANION_NON_WHITELISTED_MEMORY_MODE_EXTRA), "read_only_isolated")
        self.assertFalse(decision1.allow_passive_lurking_ingest)
        self.assertFalse(decision1.allow_eager_background_vision)
        self.assertFalse(decision1.allow_unsolicited_admission)
        self.assertFalse(decision1.allow_group_repeat)
        self.assertFalse(decision1.allow_group_pokes_and_proactive)
        self.assertFalse(decision1.persist_in_group_directory)

        cand1 = await self.controller.group_reply_candidate(turn1_ev)
        self.assertTrue(cand1.is_success, cand1.failure)
        self.assertTrue(cand1.unwrap()["admitted"])
        self.assertTrue(cand1.unwrap().get("admin_bypass"))

        # group_targets, binding_contract, and host.multi.target:* stay untouched
        self.assertEqual(tuple(self.controller.settings.group_targets), before_targets)
        self.assertEqual(self.controller.settings.binding_contract, before_contract)
        ephem_target = self.controller.target_for_event(turn1_ev)
        self.assertTrue(ephem_target.ephemeral)
        self.assertIsNone(
            app.runtime.read_one(
                "SELECT value FROM runtime_metadata WHERE key = ?",
                ("host.multi.target:" + ephem_target.target_id,),
            )
        )

        # Record Bot Turn 1 reply and verify Turn 2 recalls Admin Turn 1 + Bot reply with zero stranger noise
        participation = app.tools.group_participation
        t1_reply_at = self.clock.now() + timedelta(seconds=5)
        participation.admission.record_core_reply(
            ctx1,
            "7001",
            instruction="你是原来的角色，比折的陪伴者。",
            reason="mention",
            mentioned=True,
            at=self.clock.now(),
        )
        participation.admission.mark_core_reply(
            ctx1,
            "7001",
            stage="send_returned",
            at=t1_reply_at,
            platform_ids=("88001",),
            text="这张海边钢琴的光影真温柔。",
        )

        self.clock.advance(timedelta(seconds=10))
        s_mid = self._nonwl_event(
            sender="800099",
            event_id="6099",
            text="路人甲插了一句无关的话",
            role="member",
            mentioned_bot=False,
        )
        self.assertIsNotNone((await self.controller.observe_group_early(s_mid)).failure)

        self.clock.advance(timedelta(seconds=10))
        turn2_ev = self._nonwl_event(
            event_id="7002",
            text="刚那张图你觉得色调怎么样？",
            role="admin",
            mentioned_bot=True,
            quoted_reply=Reply(id="7001", sender_id="90000001", chain=[]),
            sender_name="管理员小和",
        )
        early2 = await self.controller.observe_group_early(turn2_ev)
        self.assertTrue(early2.is_success, early2.failure)
        ctx2 = early2.unwrap()

        snap = app.reply_settings.snapshot(ctx2.actor, ctx2, self.clock.now())
        reply_vals = {k.removeprefix(REPLY_GROUP + "."): v for k, v in snap.values.items()}
        native_in2 = NS(
            event_id="7002",
            at=self.clock.now(),
            principal=ctx2.actor.principal,
            text="刚那张图你觉得色调怎么样？",
            group_message_text="刚那张图你觉得色调怎么样？",
            instruction="你是原来的角色，比折的陪伴者。",
            images=(),
            merged_event_ids=(),
        )
        turn_ctx = native_participation_turn(
            participation,
            ctx2,
            native_in2,
            reply_vals,
            group_trigger={
                "mentioned": True,
                "mentions_others": False,
                "mentions_all": False,
                "reply_ids": ("7001",),
            },
            display_names={"90000001": "管理员小和"},
            bot_messages=participation.admission.recent_bot_messages(ctx2, native_in2.instruction, at=self.clock.now()),
        )
        combined_ctx = turn_ctx["instruction"]
        self.assertIn("海边钢琴照片", combined_ctx)
        self.assertIn("光影真温柔", combined_ctx)
        self.assertNotIn("陌生群友水群消息", combined_ctx)
        self.assertNotIn("路人甲插了一句无关的话", combined_ctx)

        # Verify follow_memory_plugin extra propagation & core_only admin scope enforcement
        await self._set_group_access(
            app,
            non_whitelisted_policy="admin_full_companion",
            non_whitelisted_memory_mode="follow_memory_plugin",
            non_whitelisted_admin_scope="astrbot_admin_or_core",
        )
        ev_follow = self._nonwl_event(event_id="7003", text="测试 memory follow")
        self.assertTrue((await self.controller.observe_group_early(ev_follow)).is_success)
        self.assertEqual(ev_follow.get_extra(COMPANION_GROUP_ACCESS_ORIGIN_EXTRA), "admin_bypass")
        self.assertEqual(ev_follow.get_extra(COMPANION_NON_WHITELISTED_MEMORY_MODE_EXTRA), "follow_memory_plugin")

        await self._set_group_access(
            app,
            non_whitelisted_policy="admin_full_companion",
            non_whitelisted_admin_scope="core_only",
        )
        ev_non_core_admin = self._nonwl_event(sender="999000111", event_id="7004", text="非核心管理员")
        self.assertIsNotNone((await self.controller.observe_group_early(ev_non_core_admin)).failure)
        self.assertFalse(self.controller.claims(ev_non_core_admin))
        self.assertEqual(ev_non_core_admin.get_extra(COMPANION_GROUP_ACCESS_ORIGIN_EXTRA), "unmanaged")

        # Pokes remain blocked in non-whitelisted groups
        poke_ev = _FakeGroupEvent(
            self.native.platforms["qq-main"],
            group_id="50000002",
            sender="90000001",
            login="100",
            event_id="9001",
            text="",
            role="admin",
            mentioned_bot=False,
        )
        poke_ev.message_obj.raw_message = {
            "post_type": "notice",
            "notice_type": "notify",
            "sub_type": "poke",
            "self_id": 100,
            "user_id": 90000001,
            "target_id": 100,
            "group_id": 50000002,
            "time": int(self.clock.now().timestamp()),
        }
        self.assertIsNone(capture_poke(self.controller, poke_ev))

    async def test_admin_split_voice_e2e_through_main_authorize_observe_and_send(self):
        """End-to-end test driving admin_split_voice through main hooks, observation guards, and send()."""
        from astrbot.core.message.message_event_result import MessageChain, MessageEventResult
        from tests.test_core_reply_reload_delivery_handover import _loaded_main_entry

        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        cfg["segmentation"] = {"enabled": True, "llm_controlled": True}
        self.controller = self.make_controller(cfg)
        app = await self.start_host()
        await self._set_group_access(app, non_whitelisted_policy="admin_split_voice")

        ev = self._nonwl_event(event_id="evt-lw-e2e-1", text="帮我分段回复")
        with _loaded_main_entry() as plugin_main:
            plugin_cls = next(
                v for v in vars(plugin_main).values()
                if isinstance(v, type) and hasattr(v, "observe_companion_model_session")
            )
            plugin = object.__new__(plugin_cls)
            plugin.staging = self.controller
            plugin.context = NS(get_config=lambda _umo=None: {})
            plugin._core_reply_owner = None
            plugin._private_turn_lifecycle_tracker = None
            plugin._dsh_tasks = None
            plugin._core_followup_guard = None
            plugin._group_debounce = None
            plugin._recent_bare_image_cache_store = None
            plugin._observe_session = lambda _ev: None

            await plugin.receive_companion_message(ev)
            state = ev.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            self.assertIsInstance(state, dict)
            self.assertTrue(state["prepared"]["lightweight_presentation_only"])
            self.assertIsNone(state["prepared"]["context"])

            obs = self.controller.session.core_reply_observations
            self.assertIsNone(obs.output(state["prepared"], "test"))
            self.assertIsNone(obs.phase(state["prepared"], "completed"))
            self.assertIsNone(obs.media(ev, state["prepared"]))

            raw = "第一句\n<<PRIVATE_COMPANION_SPLIT>>\n第二句"
            response = NS(
                role="assistant",
                is_chunk=False,
                completion_text=raw,
                result_chain=MessageChain(chain=[Plain(raw)]),
                tools_call_name=[],
            )
            with patch.object(obs, "output", wraps=obs.output) as spy_output:
                await plugin.observe_companion_model_session(ev, response)
                spy_output.assert_not_called()

            from astrbot.core.message.message_event_result import ResultContentType
            ev.set_result(
                MessageEventResult()
                .message(raw)
                .set_result_content_type(ResultContentType.LLM_RESULT)
            )
            await plugin.guard_companion_core_delivery(ev)
            self.assertTrue(state.get("delivery_guard_active"), "LLM_RESULT must activate core delivery guard")
            await ev.send(MessageChain(chain=[Plain(raw)]))
            sent_texts = [
                "".join(getattr(c, "text", "") for c in getattr(m, "chain", ())).strip()
                for m in ev.sent
            ]
            self.assertEqual(sent_texts, ["第一句", "第二句"])
            for text_out in sent_texts:
                self.assertNotIn("<<PRIVATE_COMPANION_SPLIT>>", text_out)

    async def test_nonwl_admin_quote_reply_without_sender_id_admitted_via_bot_self_sent_id(self):
        """Non-whitelisted admin quoting Reply(id=bot_msg_id) without sender_id is admitted via real self-echo."""
        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()
        await self._set_group_access(app, non_whitelisted_policy="admin_full_companion")

        # Real OneBot self-echo (sender_id == self_id == "100") in a non-whitelisted group:
        # observe_group_early MUST NOT claim it, yet MUST record its message_id into _BOT_SELF_SENT_MSG_IDS!
        self_echo_ev = self._nonwl_event(
            sender="100",
            event_id="8899001",
            text="机器人上一句",
            role="member",
            mentioned_bot=False,
        )
        echo_res = await self.controller.observe_group_early(self_echo_ev)
        self.assertIsNotNone(echo_res.failure, "bot self-echo in non-whitelisted group must not be claimed")

        quote_only_ev = self._nonwl_event(
            event_id="evt-quote-follow",
            text="接着聊这句",
            role="admin",
            mentioned_bot=False,
            quoted_reply=Reply(id="8899001", sender_id="", chain=[]),
        )
        early = await self.controller.observe_group_early(quote_only_ev)
        self.assertTrue(early.is_success, early.failure)
        self.assertTrue(self.controller.claims(quote_only_ev))
        cand = await self.controller.group_reply_candidate(quote_only_ev)
        self.assertTrue(cand.is_success, cand.failure)
        unwrapped = cand.unwrap()
        self.assertTrue(unwrapped["admitted"], unwrapped)
        self.assertEqual(unwrapped["reason"], "quoted_reply")
        self.assertTrue(unwrapped["trigger_facts"]["quoted_bot"])
        self.assertTrue(unwrapped.get("admin_bypass"))

    async def test_active_interaction_poke_tool_blocked_in_admin_full_companion_and_allowed_in_whitelisted_group(self):
        from astrbot_host.core_reply_tools import CoreReplyToolSession
        from companion_v2.conversation.interaction_tools import POKE_ACTION
        from companion_v2.execution.models import TaskError

        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()
        await self._set_group_access(app, non_whitelisted_policy="admin_full_companion")

        # 1. Non-whitelisted group under admin_full_companion: interaction.poke MUST NOT be offered or executable.
        nonwl_ev = self._nonwl_event(group_id="50000002", event_id="poke-nonwl-1", text="戳我一下")
        early_nonwl = await self.controller.observe_group_early(nonwl_ev)
        self.assertTrue(early_nonwl.is_success, early_nonwl.failure)
        ctx_nonwl = early_nonwl.unwrap()
        call_action = AsyncMock(return_value={})
        nonwl_ev.bot = NS(call_action=call_action)
        decision_nonwl = get_frozen_group_decision(nonwl_ev)
        self.assertIsNotNone(decision_nonwl)
        self.assertFalse(decision_nonwl.allow_group_pokes_and_proactive)

        state_nonwl = {
            "prepared": {
                "context": ctx_nonwl,
                "event_id": "poke-nonwl-1",
                "group_tool_profile": "full",
            },
            "authorize": lambda: True,
        }
        nonwl_ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, state_nonwl)
        sess_nonwl = CoreReplyToolSession(nonwl_ev, state_nonwl, app)
        nonwl_actions = {item.spec.action for item in sess_nonwl.catalog()}
        self.assertNotIn(POKE_ACTION, nonwl_actions)
        with self.assertRaises(TaskError) as err_ctx:
            await sess_nonwl.poke({"target": "90000001"})
        self.assertEqual(err_ctx.exception.code, "interaction_poke_disallowed")
        call_action.assert_not_awaited()

        # 2. Whitelisted group: interaction.poke MUST remain offered and executable.
        wl_ev = self._nonwl_event(group_id="50000001", event_id="poke-wl-1", text="戳我一下")
        early_wl = await self.controller.observe_group_early(wl_ev)
        self.assertTrue(early_wl.is_success, early_wl.failure)
        ctx_wl = early_wl.unwrap()
        wl_call_action = AsyncMock(return_value={})
        wl_ev.bot = NS(call_action=wl_call_action)
        decision_wl = get_frozen_group_decision(wl_ev)
        self.assertIsNotNone(decision_wl)
        self.assertTrue(decision_wl.allow_group_pokes_and_proactive)

        state_wl = {
            "prepared": {
                "context": ctx_wl,
                "event_id": "poke-wl-1",
                "group_tool_profile": "full",
            },
            "authorize": lambda: True,
        }
        wl_ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, state_wl)
        sess_wl = CoreReplyToolSession(wl_ev, state_wl, app)
        wl_actions = {item.spec.action for item in sess_wl.catalog()}
        self.assertIn(POKE_ACTION, wl_actions)
        res = await sess_wl.poke({"target": "90000001"})
        self.assertEqual(res.get("state"), "succeeded", res)
        self.assertEqual(res.get("payload", {}).get("delivered_times"), 1, res)
        wl_call_action.assert_awaited_once_with("group_poke", user_id=90000001, group_id=50000001)

    async def test_admin_split_voice_real_native_voice_reply_render_succeeds_with_group_override_and_zero_db_writes(self):
        import tempfile
        from astrbot.api.message_components import Record
        from astrbot.core.message.message_event_result import MessageChain
        from astrbot_host.core_reply_voice import prepare_core_reply_voice_message
        from astrbot_host.voice import NativeVoiceReply
        from companion_v2.foundation.refs import ScopeKind

        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()
        await self._set_group_access(app, non_whitelisted_policy="admin_split_voice")
        before_counts = {
            table: app.runtime.read_one(f"SELECT COUNT(*) AS c FROM {table}", ())["c"]
            for table in ("identity_bindings", "identity_grants", "conversation_routes", "role_bindings")
        }

        ev = self._nonwl_event(group_id="50000002", event_id="tts-nonwl-1", text="语音说一句早安")
        early = await self.controller.observe_group_early(ev)
        self.assertTrue(early.is_success, early.failure)
        decision = get_frozen_group_decision(ev)
        target = self.controller.target_for_event(ev)
        lw_res = await self.controller.session.prepare_lightweight_group_presentation(ev, target, decision=decision)
        self.assertTrue(lw_res.is_success, lw_res.failure)
        lw_prepared = dict(lw_res.unwrap())

        # Zero-DB-write contract: context stays None while voice_render_context carries ephemeral Group ScopeRef.
        self.assertIsNone(lw_prepared["context"])
        render_ctx = lw_prepared.get("voice_render_context")
        self.assertIsNotNone(render_ctx)
        self.assertEqual(render_ctx.scope.kind, ScopeKind.GROUP)
        self.assertEqual(render_ctx.scope.native_scope_id, "50000002")

        with tempfile.TemporaryDirectory() as tmpdir:
            wav_path = Path(tmpdir) / "sample.wav"
            wav_path.write_bytes(b"RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\x40\x1f\x00\x00\x80\x3e\x00\x00\x02\x00\x10\x00data\x00\x00\x00\x00")
            called_providers: list[tuple[str, str]] = []

            class _StubTtsProvider:
                def __init__(self, pid: str):
                    self.provider_config = {"id": pid, "type": "openai_tts"}
                    self.provider_settings = {"timeout": 30}
                    self._pid = pid

                def meta(self):
                    return NS(id=self._pid, model="tts-1")

                async def get_audio(self, text):
                    called_providers.append((self._pid, text))
                    return str(wav_path)

            priv_tts = _StubTtsProvider("tts-private-default")
            grp_tts = _StubTtsProvider("tts-group-override")
            fake_tts_ctx = NS(
                get_all_tts_providers=lambda: [priv_tts, grp_tts],
                get_using_tts_provider=lambda _umo=None: priv_tts,
            )
            native_voice = NativeVoiceReply(fake_tts_ctx)

            # Configure active policy with distinct group override to verify kind="group" is preserved!
            lw_prepared["voice_reply_policy"] = VoiceReplyPolicy(
                trigger_mode="always",
                generation_mode="plain",
                language="zh",
                provider_id="tts-private-default",
                group_zh_provider_id="tts-group-override",
            )
            state = {"prepared": lw_prepared}
            ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, state)

            async def _auth():
                return True

            with patch("astrbot_host.voice.get_astrbot_temp_path", return_value=tmpdir):
                out_msg = await prepare_core_reply_voice_message(
                    ev,
                    lw_prepared,
                    MessageChain(chain=[Plain("早安，今天也要元气满满呀。")]),
                    renderer=native_voice.render,
                    delivery=None,
                    authorize=_auth,
                    segment_index=0,
                    segment_count=1,
                )
                # Direct NativeVoiceReply.render(None, ...) also stays defensive against None task_context.
                fallback_audio = await native_voice.render(None, "兜底测试", provider_id="tts-group-override")

            records = [c for c in out_msg.chain if isinstance(c, Record)]
            self.assertEqual(len(records), 1, f"expected synthesized Record, got {out_msg.chain!r} state={state.get('_voice_diagnostics')}")
            self.assertTrue(str(records[0].file).startswith("base64://"))
            self.assertEqual(called_providers[0][0], "tts-group-override", "group TTS override must be honored in admin_split_voice")
            self.assertIsInstance(fallback_audio, dict)
            self.assertTrue(str(fallback_audio["data"]["file"]).startswith("base64://"))

        # Confirm zero DB pollution on non-whitelisted group.
        for table, prev in before_counts.items():
            now_c = app.runtime.read_one(f"SELECT COUNT(*) AS c FROM {table}", ())["c"]
            self.assertEqual(now_c, prev, f"admin_split_voice TTS must not write to {table}")
        self.assertIsNone(
            app.runtime.read_one(
                "SELECT value FROM runtime_metadata WHERE key = ?",
                ("host.multi.target:" + target.target_id,),
            )
        )

        # Also exercise the raw-string role branch (non-SubjectRef) to ensure SubjectKind.BOT is used (no AttributeError).
        from companion_v2.foundation.refs import SubjectKind
        with patch.object(
            self.controller.session.bridge.groups,
            "_role",
            new=AsyncMock(return_value=("conv-raw-str", "persona-raw-str", "基础人设")),
        ):
            lw_raw = await self.controller.session.prepare_lightweight_group_presentation(ev, target, decision=decision)
        self.assertTrue(lw_raw.is_success, lw_raw.failure)
        raw_role = lw_raw.unwrap()["voice_render_context"].role_binding.role
        self.assertEqual(raw_role.kind, SubjectKind.BOT)
        self.assertEqual(raw_role.subject_id, "persona-raw-str")

        # Also verify prepare_deferred_whole_voice_stream resolves voice_render_context & kind="group"!
        from astrbot_host.core_reply_voice import prepare_deferred_whole_voice_stream

        lw_stream_prepared = dict(lw_prepared)
        lw_stream_prepared["voice_reply_policy"] = VoiceReplyPolicy(
            trigger_mode="always",
            generation_mode="plain",
            language="zh",
            provider_id="tts-private-default",
            group_zh_provider_id="tts-group-override",
            cooldown_seconds=30,
        )
        ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": lw_stream_prepared})
        claim_spy = NS(claim_core_route=AsyncMock(side_effect=AssertionError("must not claim cooldown when context is None")))
        plan = await prepare_deferred_whole_voice_stream(
            ev,
            lw_stream_prepared,
            visible_text="早安，今天也要开心呀。",
            spans=(),
            renderer=lambda *_a, **_kw: None,
            delivery=claim_spy,
            authorize=AsyncMock(return_value=True),
        )
        self.assertIsNotNone(plan)
        self.assertIs(plan.context, render_ctx)
        self.assertEqual(plan.kind, "group")
        self.assertIsNone(plan.claim)

    async def test_admin_full_companion_skips_core_send_and_phase_observations_and_offline_ephemeral_not_registered(self):
        from tests.test_core_reply_reload_delivery_handover import _loaded_main_entry
        from astrbot_host.group_scope_resolver import resolve_group_capability_for_event

        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()
        await self._set_group_access(app, non_whitelisted_policy="admin_full_companion")

        # 1. _observe_core_phase and observe_core_send MUST skip observer writes when persist_in_group_directory=False!
        ev = self._nonwl_event(group_id="50000002", event_id="obs-skip-1", text="你好")
        early = await self.controller.observe_group_early(ev)
        self.assertTrue(early.is_success, early.failure)
        decision = get_frozen_group_decision(ev)
        self.assertFalse(decision.persist_in_group_directory)

        with _loaded_main_entry() as plugin_main:
            plugin_cls = next(
                v for v in vars(plugin_main).values()
                if isinstance(v, type) and hasattr(v, "_observe_core_phase")
            )
            plugin = object.__new__(plugin_cls)
            plugin.staging = self.controller
            phase_calls = []
            output_calls = []
            feedback_calls = []
            media_calls = []
            fake_obs = NS(
                phase=lambda p, st: phase_calls.append((p, st)),
                output=lambda p, txt, **kw: output_calls.append((p, txt, kw)),
                finalize_feedback=lambda p, **kw: feedback_calls.append((p, kw)),
                media=lambda e, p, **kw: media_calls.append((e, p, kw)),
            )
            group_ctx = early.unwrap()
            from companion_v2.conversation.native_turns import (
                begin_inflight_turn,
                has_inflight_turn,
                has_inflight_turn_for_role,
            )
            from companion_v2.foundation.refs import ScopeKind, ScopeRef
            sibling_private_ctx = NS(
                key="sibling-private-key",
                scope=ScopeRef(
                    group_ctx.scope.installation_id,
                    group_ctx.scope.platform,
                    ScopeKind.PRIVATE,
                    "90000001",
                    bot_id=group_ctx.scope.bot_id,
                    account_id=group_ctx.scope.account_id,
                    conversation_id="conv-priv",
                    session_id="90000001",
                ),
                role_binding=group_ctx.role_binding,
            )
            prepared_nonwl = {
                "context": group_ctx,
                "turn_id": "turn-nonwl-inflight-1",
                "group_capability_decision": decision,
                "lightweight_presentation_only": False,
                "event_ref": "ev-nonwl",
            }
            with patch.object(self.controller.session, "core_reply_observations", fake_obs):
                # 1a. Inflight turn registered by prepare_core_reply MUST be released on completed/failed/absorbed
                #     so sibling private chats sharing the role are NEVER frozen in foreground_busy for 240s!
                for term_state in ("completed", "failed", "absorbed"):
                    begin_inflight_turn(app.runtime, group_ctx.key, prepared_nonwl["turn_id"], role_owner=group_ctx)
                    self.assertTrue(has_inflight_turn(app.runtime, group_ctx.key))
                    self.assertTrue(has_inflight_turn_for_role(app.runtime, sibling_private_ctx))
                    plugin._observe_core_phase(prepared_nonwl, term_state)
                    self.assertFalse(has_inflight_turn(app.runtime, group_ctx.key), f"{term_state} must clear inflight")
                    self.assertFalse(
                        has_inflight_turn_for_role(app.runtime, sibling_private_ctx),
                        f"{term_state} must clear role-wide inflight",
                    )

                plugin._observe_core_phase(prepared_nonwl, "started")
                self.assertTrue(plugin._skip_group_observation_for_prepared(prepared_nonwl, ev))
                self.assertEqual(phase_calls, [], "admin_full_companion must not call observer.phase")
                self.assertEqual(output_calls, [], "admin_full_companion must not call observer.output")

                # 1b. _finalize_trailing_user_feedback MUST skip observer.finalize_feedback & direct feedback writes!
                plugin._finalize_trailing_user_feedback(
                    prepared_nonwl,
                    NS(present=True, user_feedback={"target": "style", "valence": "positive"}),
                )
                self.assertEqual(feedback_calls, [], "admin_full_companion must not write deferred feedback")

                # Whitelisted group decision (persist_in_group_directory=True) STILL calls observer.phase!
                wl_dec = resolve_group_capability_decision(
                    GroupScopeInput(GroupRouteOrigin.EXPLICIT, True, True, False, False, True, NonWhitelistedGroupPolicy.OFF)
                )
                prepared_wl = {"context": group_ctx, "group_capability_decision": wl_dec}
                plugin._observe_core_phase(prepared_wl, "started")
                self.assertEqual(len(phase_calls), 1)

        # 2. Offline platform does NOT pollute bridge ephemeral LRU on connected=True,
        #    keeps GROUP_CAPABILITY_DECISION_EXTRA and companion_group_access_origin
        #    both synchronized as unmanaged when client auth fails,
        #    yet connected=False diagnostics still see the candidate target without
        #    clobbering live unmanaged extras or polluting bridge ephemeral LRU!
        offline_ev = self._nonwl_event(group_id="50000099", event_id="off-ephem-1", text="离线群")
        before_ephem = dict(getattr(self.controller.session.bridge.groups, "_ephemeral_targets", {}))
        with patch("astrbot_host.group_scope_resolver._platform_client_ready", side_effect=lambda _c, _e, _r, connected=True: not connected):
            dec_conn, tgt_conn = await resolve_group_capability_for_event(self.controller, offline_ev, connected=True)
            self.assertEqual(dec_conn.origin, GroupRouteOrigin.UNMANAGED)
            self.assertFalse(dec_conn.claim_turn)
            self.assertIsNone(tgt_conn)
            self.assertEqual(get_frozen_group_decision(offline_ev).origin, GroupRouteOrigin.UNMANAGED)
            self.assertEqual(
                offline_ev.get_extra(COMPANION_GROUP_ACCESS_ORIGIN_EXTRA),
                "unmanaged",
                "failed _platform_client_ready must keep decision and origin extra in sync as unmanaged",
            )
            self.assertEqual(
                dict(getattr(self.controller.session.bridge.groups, "_ephemeral_targets", {})),
                before_ephem,
                "offline rejected route must not be inserted into bridge ephemeral LRU",
            )
            dec_diag, tgt_diag = await resolve_group_capability_for_event(self.controller, offline_ev, connected=False)
            self.assertTrue(dec_diag.is_admin_bypass)
            self.assertIsNotNone(tgt_diag)
            self.assertEqual(tgt_diag.group_id, "50000099")
            self.assertEqual(
                offline_ev.get_extra(COMPANION_GROUP_ACCESS_ORIGIN_EXTRA),
                "unmanaged",
                "diagnostic connected=False probe must not clobber live unmanaged origin extra",
            )
            self.assertEqual(
                dict(getattr(self.controller.session.bridge.groups, "_ephemeral_targets", {})),
                before_ephem,
                "diagnostic connected=False probe must not insert ephemeral target into bridge LRU",
            )

    async def test_admin_split_voice_respects_role_voice_disabled_and_gates_pre_reply_reaction_and_skip_tags(self):
        from dataclasses import replace as dc_replace
        from astrbot.api.message_components import Plain
        from astrbot.core.message.message_event_result import MessageChain
        from tests.test_core_reply_reload_delivery_handover import _loaded_main_entry

        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()
        await self._set_group_access(app, non_whitelisted_policy="admin_split_voice")

        # Simulate upgraded legacy installation where common.voice_reply_enabled=True while role voice_enabled=False!
        legacy_pol = VoiceReplyPolicy(trigger_mode="always", generation_mode="plain", language="zh")
        self.controller.session.settings = dc_replace(
            self.controller.session.settings,
            common=dc_replace(
                self.controller.session.settings.common,
                voice_reply_enabled=True,
                voice_reply_policy=legacy_pol,
            ),
        )

        ev = self._nonwl_event(group_id="50000002", event_id="voice-off-1", text="早安")
        early = await self.controller.observe_group_early(ev)
        self.assertTrue(early.is_success, early.failure)
        decision = get_frozen_group_decision(ev)
        target = self.controller.target_for_event(ev)
        lw = await self.controller.session.prepare_lightweight_group_presentation(ev, target, decision=decision)
        self.assertTrue(lw.is_success, lw.failure)
        prepared = lw.unwrap()
        self.assertIsNone(prepared["voice_reply_policy"], "explicit role voice_enabled=False must not fall back to common")
        self.assertIsNone(prepared["configured_voice_reply_policy"])

        # Pre-reply QQ emoji reaction MUST be skipped in admin_split_voice (allow_reactions_and_stickers=False),
        # and guard_companion_core_delivery MUST strip inline [[PC_SKIP]] / <pc_skip/> / <pc_seg/>.
        with _loaded_main_entry() as plugin_main:
            plugin_cls = next(
                v for v in vars(plugin_main).values()
                if isinstance(v, type) and hasattr(v, "observe_companion_core_waiting_llm_request")
            )
            plugin = object.__new__(plugin_cls)
            plugin.config = {"qq_pre_reply_reaction": {"enabled": True}}
            plugin.staging = NS(now=self.controller.now, session=self.controller.session)
            plugin._laya_service_for_event = lambda _ev: None
            plugin._route_core_video_to_image_provider = AsyncMock(return_value=None)
            plugin._route_core_peak_provider = AsyncMock(return_value=None)
            plugin._adopt_core_reply_delivery = lambda _ev: None

            ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prepared})
            with (
                patch.object(plugin_main, "_is_host_wakeup_event", return_value=False),
                patch.object(plugin_main, "observe_core_waiting_llm_request"),
                patch(f"{plugin_main.__package__}.astrbot_host.qq_pre_reply_reaction.apply_pre_reply_reaction", new=AsyncMock()) as react_spy,
            ):
                await plugin.observe_companion_core_waiting_llm_request(ev)
                react_spy.assert_not_awaited()

            res_chain = MessageChain(chain=[Plain(text="早安 [[PC_SKIP]] <pc_skip/> <pc_seg/>今天加油")])
            ev.get_result = lambda: res_chain
            with (
                patch.object(plugin_main, "_is_host_wakeup_event", return_value=False),
                patch.object(plugin_main, "activate_core_reply_delivery_guard"),
                patch.object(plugin_main, "activate_core_reply_tracking"),
            ):
                await plugin.guard_companion_core_delivery(ev)
            cleaned_text = res_chain.chain[0].text
            self.assertNotIn("[[PC_SKIP]]", cleaned_text)
            self.assertNotIn("<pc_skip/>", cleaned_text)
            self.assertNotIn("<pc_seg/>", cleaned_text)
            self.assertIn("早安", cleaned_text)
            self.assertIn("今天加油", cleaned_text)

            # observe_companion_model_session (on_llm_response) also strips <pc_reply> in admin_split_voice
            # before response.completion_text enters persisted history while preserving split markers!
            llm_resp = NS(
                role="assistant",
                is_chunk=False,
                completion_text='<pc_reply target="123"/>早安<<PRIVATE_COMPANION_SPLIT>>今天加油',
                result_chain=MessageChain(chain=[Plain(text='<pc_reply target="123"/>早安<<PRIVATE_COMPANION_SPLIT>>今天加油')]),
                tools_call_name=(),
            )
            plugin._dsh_tasks = None
            plugin._observe_session = lambda _ev: None
            with (
                patch.object(plugin_main, "_is_host_wakeup_event", return_value=False),
                patch.object(plugin_main, "observe_native_host_response"),
                patch.object(plugin_main, "observe_core_llm_response"),
                patch("astrbot_host.core_reply_reaction_delivery.observe_core_reaction_response"),
                patch("astrbot_host.core_reply_voice.observe_core_voice_response"),
                patch("astrbot_host.core_reply_voice.clean_core_voice_response_text", return_value=0),
            ):
                await plugin.observe_companion_model_session(ev, llm_resp)
            self.assertNotIn("<pc_reply", llm_resp.completion_text)
            self.assertIn("<<PRIVATE_COMPANION_SPLIT>>", llm_resp.completion_text)
            self.assertNotIn("<pc_reply", llm_resp.result_chain.chain[0].text)

    async def test_persona_probe_timeout_fails_closed_borrowed_sticker_blocked_and_session_directory_untouched(self):
        from astrbot.api.message_components import Image, Plain
        from astrbot.core.message.message_event_result import MessageChain
        from astrbot_host.core_reply_outbound import (
            GroupStickerBorrowBuffer,
            attach_post_reply_sticker_to_message,
        )
        from astrbot_host.group_scope_resolver import resolve_group_capability_for_event
        from companion_v2.execution.models import TaskError
        from tests.test_core_reply_reload_delivery_handover import _loaded_main_entry

        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()
        await self._set_group_access(app, non_whitelisted_policy="admin_split_voice")

        # 1. Fail-closed on ANY persona-probe TaskError (e.g., host_native_lookup_timeout__*):
        #    event MUST be frozen as UNMANAGED and claims()/target_for_event() MUST NOT hand out an EphemeralGroupTarget!
        timeout_ev = self._nonwl_event(group_id="50000077", event_id="timeout-probe-1", text="你好")
        with patch.object(
            self.controller.session.bridge.groups,
            "_selected_persona",
            new=AsyncMock(side_effect=TaskError("host_native_lookup_timeout__conversation_id", "timeout")),
        ):
            dec_to, tgt_to = await resolve_group_capability_for_event(self.controller, timeout_ev)
        self.assertEqual(dec_to.origin, GroupRouteOrigin.UNMANAGED)
        self.assertFalse(dec_to.claim_turn)
        self.assertIsNone(tgt_to)
        self.assertEqual(get_frozen_group_decision(timeout_ev).origin, GroupRouteOrigin.UNMANAGED)
        self.assertFalse(self.controller.claims(timeout_ev))
        self.assertIsNone(self.controller.target_for_event(timeout_ev))

        # Unfrozen non-whitelisted group event MUST NOT receive an EphemeralGroupTarget via sync target_for_event/claims!
        unfrozen_ev = self._nonwl_event(group_id="50000078", event_id="unfrozen-sync-1", text="你好")
        self.assertIsNone(get_frozen_group_decision(unfrozen_ev))
        self.assertFalse(self.controller.claims(unfrozen_ev))
        self.assertIsNone(self.controller.target_for_event(unfrozen_ev))

        # 2. Post-reply borrowed sticker MUST NOT attach in admin_split_voice (allow_reactions_and_stickers=False)!
        sv_ev = self._nonwl_event(group_id="50000088", event_id="sticker-sv-1", text="太好笑了哈哈")
        early_sv = await self.controller.observe_group_early(sv_ev)
        self.assertTrue(early_sv.is_success, early_sv.failure)
        sv_dec = get_frozen_group_decision(sv_ev)
        sv_target = self.controller.target_for_event(sv_ev)
        lw_prepared = dict((await self.controller.session.prepare_lightweight_group_presentation(sv_ev, sv_target, decision=sv_dec)).unwrap())
        sv_ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": lw_prepared})

        borrow_buf = GroupStickerBorrowBuffer()
        borrow_buf.observe(
            sv_ev.unified_msg_origin,
            url="https://example.invalid/laugh-sticker.gif",
            summary="哈哈大笑",
            now=1000.0,
        )
        fake_app = NS(config={"runtime": {"post_reply_sticker_enabled": True, "post_reply_sticker_probability": 1.0, "post_reply_sticker_min_score": 0.0}})
        out_chain = attach_post_reply_sticker_to_message(
            sv_ev,
            lw_prepared,
            MessageChain(chain=[Plain(text="哈哈笑死我了")]),
            application=fake_app,
            borrow_buffer=borrow_buf,
            now=1005.0,
        )
        self.assertEqual([c for c in out_chain.chain if isinstance(c, Image)], [], "admin_split_voice must not attach borrowed stickers")

        # 3. REAL _observe_session (NOT stubbed!) MUST NOT write setup/session_directory.json for admin_split_voice or admin_full_companion!
        session_dir_path = self.controller.session_topology.path
        if session_dir_path.exists():
            session_dir_path.unlink()
        with _loaded_main_entry() as plugin_main:
            plugin_cls = next(
                v for v in vars(plugin_main).values()
                if isinstance(v, type) and hasattr(v, "_observe_session")
            )
            plugin = object.__new__(plugin_cls)
            plugin.staging = self.controller
            plugin._dsh_tasks = None

            llm_resp_sv = NS(
                role="assistant",
                is_chunk=False,
                completion_text="哈哈早安",
                result_chain=MessageChain(chain=[Plain(text="哈哈早安")]),
                tools_call_name=(),
            )
            with (
                patch.object(plugin_main, "_is_host_wakeup_event", return_value=False),
                patch.object(plugin_main, "observe_native_host_response"),
                patch.object(plugin_main, "observe_core_llm_response"),
                patch("astrbot_host.core_reply_reaction_delivery.observe_core_reaction_response"),
                patch("astrbot_host.core_reply_voice.observe_core_voice_response"),
                patch("astrbot_host.core_reply_voice.clean_core_voice_response_text", return_value=0),
            ):
                await plugin.observe_companion_model_session(sv_ev, llm_resp_sv)
            await self.controller.session_topology.close()
            self.assertFalse(session_dir_path.exists(), "admin_split_voice must not create setup/session_directory.json")

            # Also verify admin_full_companion skips session_directory.json via real _observe_session!
            await self._set_group_access(app, non_whitelisted_policy="admin_full_companion")
            fc_ev = self._nonwl_event(group_id="50000089", event_id="dir-fc-1", text="你好")
            self.controller.session_topology._closed = False
            early_fc = await self.controller.observe_group_early(fc_ev)
            self.assertTrue(early_fc.is_success, early_fc.failure)
            fc_dec = get_frozen_group_decision(fc_ev)
            fc_ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {"context": early_fc.unwrap(), "group_capability_decision": fc_dec}})
            plugin._observe_session(fc_ev)
            await self.controller.session_topology.close()
            self.assertFalse(session_dir_path.exists(), "admin_full_companion must not create setup/session_directory.json")

    async def test_admin_split_voice_wakes_senderless_quote_reply_native_wakeup_rhythm_pre_reply_default_and_ephemeral_revocation(self):
        from astrbot.api.message_components import Reply
        from astrbot_host.core_reply import is_bot_self_sent_message_id, record_bot_self_sent_message_id
        from astrbot_host.core_reply_decision import prepare_core_reply_decision
        from astrbot_host.multi_session import ReviewFallbackRoutes
        from companion_v2.execution.models import TaskError
        from tests.test_core_reply_reload_delivery_handover import _loaded_main_entry

        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()

        # 1. Default non_whitelisted_policy="off": UNMANAGED group turn MUST NOT suppress qq_pre_reply_reaction (scope="all")!
        off_ev = self._nonwl_event(group_id="50000060", event_id="pre-react-off-1", text="你好")
        await self.controller.observe_group_early(off_ev)
        self.assertEqual(get_frozen_group_decision(off_ev).origin, GroupRouteOrigin.UNMANAGED)
        with _loaded_main_entry() as plugin_main:
            plugin_cls = next(
                v for v in vars(plugin_main).values()
                if isinstance(v, type) and hasattr(v, "observe_companion_core_waiting_llm_request")
            )
            plugin = object.__new__(plugin_cls)
            plugin.config = {"qq_pre_reply_reaction": {"enabled": True, "scope": "all"}}
            plugin.staging = self.controller
            plugin._laya_service_for_event = lambda _ev: None
            plugin._route_core_video_to_image_provider = AsyncMock(return_value=None)
            plugin._route_core_peak_provider = AsyncMock(return_value=None)
            with (
                patch.object(plugin_main, "_is_host_wakeup_event", return_value=False),
                patch.object(plugin_main, "observe_core_waiting_llm_request"),
                patch(f"{plugin_main.__package__}.astrbot_host.qq_pre_reply_reaction.apply_pre_reply_reaction", new=AsyncMock()) as react_spy,
            ):
                await plugin.observe_companion_core_waiting_llm_request(off_ev)
                react_spy.assert_awaited_once()

            # 2. admin_split_voice: senderless quote-reply via recorded outbound bot mid MUST set is_wake & is_at_or_wake_command!
            await self._set_group_access(app, non_whitelisted_policy="admin_split_voice")
            q_ev = self._nonwl_event(
                group_id="50000061",
                event_id="sv-quote-1",
                text="顺着说下去",
                mentioned_bot=False,
                quoted_reply=Reply(id="bot-out-991", sender_id="", chain=[]),
            )
            q_ev.is_wake = False
            q_ev.is_at_or_wake_command = False
            record_bot_self_sent_message_id(q_ev, "bot-out-991", text="上一条回复")
            self.assertTrue(is_bot_self_sent_message_id(q_ev, "bot-out-991"))
            plugin._core_reply_owner_token = lambda: "owner-tok"
            plugin.staging_enabled = lambda: True
            with (
                patch.object(plugin_main, "_is_host_wakeup_event", return_value=False),
                patch.object(plugin_main, "prepare_core_reply_event"),
                patch.object(plugin_main, "prepare_core_reply_segmentation"),
                patch.object(plugin_main, "prepare_core_reply_streaming_boundary"),
            ):
                await plugin.receive_companion_message(q_ev)
            self.assertTrue(q_ev.is_wake, "admin_split_voice must set event.is_wake=True")
            self.assertTrue(q_ev.is_at_or_wake_command, "admin_split_voice must set event.is_at_or_wake_command=True")

        # 3. admin_full_companion native_wakeup: never suppressed by Laya/circuit-breaker & never schedules wait_watch!
        await self._set_group_access(app, non_whitelisted_policy="admin_full_companion")
        nw_ev = self._nonwl_event(group_id="50000062", event_id="fc-nw-1", text="和bot聊聊", mentioned_bot=False)
        nw_ev.is_at_or_wake_command = True
        nw_early = await self.controller.observe_group_early(nw_ev)
        self.assertTrue(nw_early.is_success, nw_early.failure)
        nw_ctx = nw_early.unwrap()
        nw_dec = get_frozen_group_decision(nw_ev)
        wait_spy = AsyncMock()
        fake_rhythm = NS(schedule_wait=wait_spy)
        fake_app = NS(
            group_rhythm_runtime=fake_rhythm,
            laya_decision_resolver=lambda _c: NS(decide=AsyncMock(return_value={"status": "ok", "decision": {"action": "wait"}})),
        )
        nw_prepared = {
            "channel": "group",
            "context": nw_ctx,
            "event_ref": "ev-nw",
            "turn_id": "turn-nw",
            "group_capability_decision": nw_dec,
            "group_admission": {"admitted": True, "reason": "native_wakeup", "mentioned": False, "admin_bypass": True},
            "group_trigger": {"mentioned": False, "quoted_bot": False, "native_wakeup": True},
        }
        dec_res = await prepare_core_reply_decision(nw_ev, nw_prepared, application=fake_app, now=self.controller.now)
        self.assertFalse(dec_res["suppress_reply"], "admin_bypass native_wakeup must not be suppressed")
        self.assertEqual(dec_res["applied_decision"].get("action"), "reply")
        wait_spy.assert_not_called()

        # Also verify non-bypass wait decision with allow_unsolicited_admission=False NEVER falls back to application.group_rhythm_runtime!
        no_rhythm_prepared = {
            "channel": "group",
            "context": nw_ctx,
            "event_ref": "ev-nr",
            "turn_id": "turn-nr",
            "group_capability_decision": nw_dec,
            "group_admission": {"admitted": True, "reason": "follow_up", "mentioned": False},
            "group_trigger": {"mentioned": False, "quoted_bot": False, "native_wakeup": False},
            "_presealed_laya": {"result": {"status": "ok", "decision": {"action": "wait"}, "enabled_fields": {"action": True}}},
        }
        nr_res = await prepare_core_reply_decision(nw_ev, no_rhythm_prepared, application=fake_app, now=self.controller.now)
        self.assertTrue(nr_res["suppress_reply"])
        wait_spy.assert_not_called()

        # 4. ReviewFallbackRoutes rejects EphemeralGroupTarget AND turning policy off revokes bridge lookup + validate_target!
        ephem_target = self.controller.target_for_event(nw_ev)
        self.assertIsNotNone(ephem_target)
        self.assertTrue(ephem_target.ephemeral)
        self.assertIsNone(ReviewFallbackRoutes(self.controller.session)(nw_ctx))

        await self._set_group_access(app, non_whitelisted_policy="off")
        self.assertIsNone(
            self.controller.session.bridge.groups.target_for_route(
                ephem_target.platform_id, ephem_target.account_id, ephem_target.group_id
            ),
            "disabling non_whitelisted_policy must evict/reject cached _ephemeral_targets",
        )
        with self.assertRaises(TaskError) as rev_err:
            self.controller.session.authority.group_delivery.validate_target(ephem_target)
        self.assertEqual(rev_err.exception.code, "host_group_target_required")

    async def test_live_policy_revocation_offline_reconnect_drift_and_cross_account_quote_isolation(self):
        from astrbot.api.message_components import Reply
        from astrbot_host.core_reply import is_bot_self_sent_message_id, record_bot_self_sent_message_id
        from astrbot_host.group_scope_resolver import (
            _probe_selected_persona_mapped,
            is_group_event_explicitly_triggered,
            resolve_group_capability_sync,
        )
        from companion_v2.foundation.outcome import Outcome
        from tests.test_core_reply_reload_delivery_handover import _loaded_main_entry

        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()
        await self._set_group_access(app, non_whitelisted_policy="admin_split_voice")

        # 1. Live policy revocation ("off") immediately invalidates cached frozen admin_split_voice,
        #    blocks claims()/target_for_event()/receive_companion_message(), prepare_lightweight_group_presentation(),
        #    and send-time _authorize_lightweight()!
        rev_ev = self._nonwl_event(group_id="50000070", event_id="rev-sv-1", text="你好")
        rev_ev.is_wake = False
        rev_ev.is_at_or_wake_command = False
        early = await self.controller.observe_group_early(rev_ev)
        self.assertTrue(early.is_success, early.failure)
        old_decision = get_frozen_group_decision(rev_ev)
        old_target = self.controller.target_for_event(rev_ev)
        self.assertTrue(old_decision.is_admin_bypass)
        self.assertIsNotNone(old_target)

        # Capture _authorize_lightweight on an active event BEFORE revoking policy, then revoke!
        auth_ev = self._nonwl_event(group_id="50000071", event_id="rev-auth-1", text="早安")
        await self.controller.observe_group_early(auth_ev)
        captured_auth = {}
        with _loaded_main_entry() as plugin_main:
            plugin_cls = next(
                v for v in vars(plugin_main).values()
                if isinstance(v, type) and hasattr(v, "receive_companion_message")
            )
            plugin = object.__new__(plugin_cls)
            plugin.config = {"qq_pre_reply_reaction": {"enabled": True, "scope": "all"}}
            plugin.staging = self.controller
            plugin._core_reply_owner_token = lambda: "owner-tok"
            plugin.staging_enabled = lambda: True
            plugin._laya_service_for_event = lambda _ev: None
            plugin._route_core_video_to_image_provider = AsyncMock(return_value=None)
            plugin._route_core_peak_provider = AsyncMock(return_value=None)

            def _capture_prepare(_ev, prepared, **kwargs):
                captured_auth["prepared"] = prepared
                captured_auth["authorize"] = kwargs.get("authorize")

            with (
                patch.object(plugin_main, "_is_host_wakeup_event", return_value=False),
                patch.object(plugin_main, "prepare_core_reply_event", side_effect=_capture_prepare),
                patch.object(plugin_main, "prepare_core_reply_segmentation"),
                patch.object(plugin_main, "prepare_core_reply_streaming_boundary"),
            ):
                await plugin.receive_companion_message(auth_ev)

            self.assertIn("authorize", captured_auth)
            ok_before = await captured_auth["authorize"](captured_auth["prepared"])
            self.assertTrue(ok_before.is_success, ok_before.failure)

            # Now revoke non_whitelisted_policy to "off" (IMMEDIATE kill-switch)!
            await self._set_group_access(app, non_whitelisted_policy="off")

            self.assertFalse(self.controller.claims(rev_ev), "revoked frozen event must not be claimed")
            self.assertIsNone(self.controller.target_for_event(rev_ev), "revoked frozen event must have None target")
            self.assertEqual(get_frozen_group_decision(rev_ev).origin, GroupRouteOrigin.UNMANAGED)
            self.assertEqual(rev_ev.get_extra(COMPANION_GROUP_ACCESS_ORIGIN_EXTRA), "unmanaged")

            with patch.object(plugin_main, "_is_host_wakeup_event", return_value=False):
                await plugin.receive_companion_message(rev_ev)
            self.assertFalse(rev_ev.is_wake, "revoked event must not force is_wake=True")
            self.assertIsNone(rev_ev.get_extra(CORE_REPLY_CONTEXT_EXTRA))

            lw_after = await self.controller.session.prepare_lightweight_group_presentation(
                rev_ev, old_target, decision=old_decision
            )
            self.assertFalse(lw_after.is_success)
            self.assertEqual(lw_after.failure.code, "host_group_target_required")

            auth_after = await captured_auth["authorize"](captured_auth["prepared"])
            self.assertFalse(auth_after.is_success, "_authorize_lightweight must fail closed after revocation")
            self.assertEqual(auth_after.failure.code, "host_group_target_required")

            # 2. Tightening admin_scope to core_only also invalidates a frozen non-CORE AstrBot admin event!
            await self._set_group_access(
                app,
                non_whitelisted_policy="admin_split_voice",
                non_whitelisted_admin_scope="astrbot_admin_or_core",
            )
            scope_ev = self._nonwl_event(group_id="50000072", event_id="rev-scope-1", text="你好", sender="777888")
            await self.controller.observe_group_early(scope_ev)
            self.assertTrue(self.controller.claims(scope_ev))
            await self._set_group_access(
                app,
                non_whitelisted_policy="admin_split_voice",
                non_whitelisted_admin_scope="core_only",
            )
            self.assertFalse(self.controller.claims(scope_ev), "tightening admin_scope to core_only must revoke frozen non-CORE admin")
            self.assertIsNone(self.controller.target_for_event(scope_ev))
            self.assertEqual(get_frozen_group_decision(scope_ev).origin, GroupRouteOrigin.UNMANAGED)

            # 3. Offline -> Online reconnect AND Online -> Offline drop keep decision & origin extras 100% synced,
            #    and unmanaged offline/lightweight-failure turns NEVER suppress apply_pre_reply_reaction!
            await self._set_group_access(
                app,
                non_whitelisted_policy="admin_split_voice",
                non_whitelisted_admin_scope="astrbot_admin_or_core",
            )
            flap_ev = self._nonwl_event(group_id="50000073", event_id="flap-1", text="你好")
            ready_state = {"online": False}
            with patch(
                "astrbot_host.group_scope_resolver._platform_client_ready",
                side_effect=lambda _c, _e, _r, connected=True: (not connected) or ready_state["online"],
            ):
                # Start offline: both extras are unmanaged, and pre-reply reaction (scope="all") runs!
                await self.controller.observe_group_early(flap_ev)
                self.assertEqual(get_frozen_group_decision(flap_ev).origin, GroupRouteOrigin.UNMANAGED)
                self.assertEqual(flap_ev.get_extra(COMPANION_GROUP_ACCESS_ORIGIN_EXTRA), "unmanaged")
                with (
                    patch.object(plugin_main, "_is_host_wakeup_event", return_value=False),
                    patch.object(plugin_main, "observe_core_waiting_llm_request"),
                    patch(f"{plugin_main.__package__}.astrbot_host.qq_pre_reply_reaction.apply_pre_reply_reaction", new=AsyncMock()) as react_spy,
                ):
                    await plugin.observe_companion_core_waiting_llm_request(flap_ev)
                    react_spy.assert_awaited_once()

                # Reconnect before receive_companion_message: both extras promote to admin_bypass!
                ready_state["online"] = True
                dec_up, tgt_up = resolve_group_capability_sync(self.controller, flap_ev, connected=True)
                self.assertTrue(dec_up.is_admin_bypass)
                self.assertIsNotNone(tgt_up)
                self.assertEqual(get_frozen_group_decision(flap_ev).origin, GroupRouteOrigin.ADMIN_BYPASS)
                self.assertEqual(flap_ev.get_extra(COMPANION_GROUP_ACCESS_ORIGIN_EXTRA), "admin_bypass")

                # Drop offline again: both extras downgrade back to unmanaged!
                ready_state["online"] = False
                dec_down, tgt_down = resolve_group_capability_sync(self.controller, flap_ev, connected=True)
                self.assertEqual(dec_down.origin, GroupRouteOrigin.UNMANAGED)
                self.assertIsNone(tgt_down)
                self.assertEqual(get_frozen_group_decision(flap_ev).origin, GroupRouteOrigin.UNMANAGED)
                self.assertEqual(flap_ev.get_extra(COMPANION_GROUP_ACCESS_ORIGIN_EXTRA), "unmanaged")

            # 4. Lightweight presentation failure freezes UNMANAGED & lets pre-reply reaction run!
            lw_fail_ev = self._nonwl_event(group_id="50000074", event_id="lw-fail-1", text="你好")
            await self.controller.observe_group_early(lw_fail_ev)
            self.assertEqual(lw_fail_ev.get_extra(COMPANION_GROUP_ACCESS_ORIGIN_EXTRA), "admin_bypass")
            with (
                patch.object(plugin_main, "_is_host_wakeup_event", return_value=False),
                patch.object(
                    self.controller,
                    "prepare_lightweight_group_presentation",
                    new=AsyncMock(return_value=Outcome.failed("lightweight_group_presentation_failed", "boom")),
                ),
            ):
                await plugin.receive_companion_message(lw_fail_ev)
            from astrbot_host.core_reply_tool_guard import managed_turn
            self.assertEqual(get_frozen_group_decision(lw_fail_ev).origin, GroupRouteOrigin.UNMANAGED)
            self.assertEqual(lw_fail_ev.get_extra(COMPANION_GROUP_ACCESS_ORIGIN_EXTRA), "unmanaged")
            self.assertIsNone(lw_fail_ev.get_extra(CORE_REPLY_CONTEXT_EXTRA))
            self.assertIsNone(managed_turn(lw_fail_ev), "failed lightweight prep must not leave MANAGED_TURN_EXTRA set")
            with (
                patch.object(plugin_main, "_is_host_wakeup_event", return_value=False),
                patch.object(plugin_main, "observe_core_waiting_llm_request"),
                patch(f"{plugin_main.__package__}.astrbot_host.qq_pre_reply_reaction.apply_pre_reply_reaction", new=AsyncMock()) as react_spy,
            ):
                await plugin.observe_companion_core_waiting_llm_request(lw_fail_ev)
                react_spy.assert_awaited_once()

        # 5. Selected persona lookup fails closed (False) when bridge is unavailable.
        no_bridge_ctrl = NS(session=None, settings=self.controller.settings)
        self.assertFalse(
            await _probe_selected_persona_mapped(
                no_bridge_ctrl,
                NS(bot_id="bot-a"),
                NS(platform_id="qq-main", account_id="100", session_id="50000075"),
            )
        )

        # 6. Two bot accounts sharing one OneBot platform_id in the same group do NOT cross-match self-sent mids.
        bot_a_ev = self._nonwl_event(
            group_id="50000076",
            event_id="multi-acct-a",
            text="接上条",
            mentioned_bot=False,
            quoted_reply=Reply(id="shared-mid-1", sender_id="", chain=[]),
        )
        bot_b_ev = self._nonwl_event(
            group_id="50000076",
            event_id="multi-acct-b",
            text="接上条",
            mentioned_bot=False,
            quoted_reply=Reply(id="shared-mid-1", sender_id="", chain=[]),
        )
        bot_b_ev.message_obj.self_id = "200"
        bot_b_ev.get_self_id = lambda: "200"
        self.assertEqual(bot_a_ev.unified_msg_origin, bot_b_ev.unified_msg_origin)
        record_bot_self_sent_message_id(bot_a_ev, "shared-mid-1", text="Bot A 回复")
        self.assertTrue(is_bot_self_sent_message_id(bot_a_ev, "shared-mid-1"))
        self.assertTrue(is_group_event_explicitly_triggered(bot_a_ev, "100"))
        self.assertFalse(is_bot_self_sent_message_id(bot_b_ev, "shared-mid-1"))
        self.assertFalse(is_group_event_explicitly_triggered(bot_b_ev, "200"))

        # 7. _intake_lock prunes evicted unlocked ephemeral-group-* locks once above capacity.
        sess = self.controller.session
        for idx in range(150):
            sess._intake_lock(f"ephemeral-group-{idx:020x}")
        ephem_locks = [k for k in sess._intake if k.startswith("ephemeral-group-")]
        self.assertLessEqual(len(ephem_locks), 129)

    async def test_admin_split_voice_mid_turn_revocation_before_llm_request_and_before_send(self):
        """Mid-turn core_only tightening, mode switch, and policy=off revoke lightweight path fail-closed."""
        from astrbot.api.message_components import Plain
        from astrbot.core.message.message_event_result import (
            MessageChain,
            MessageEventResult,
            ResultContentType,
        )
        from astrbot_host.core_reply_tool_guard import managed_turn
        from tests.test_core_reply_reload_delivery_handover import _loaded_main_entry

        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        cfg["segmentation"] = {"enabled": True, "llm_controlled": True}
        self.controller = self.make_controller(cfg)
        app = await self.start_host()

        with _loaded_main_entry() as plugin_main:
            plugin_cls = next(
                v for v in vars(plugin_main).values()
                if isinstance(v, type) and hasattr(v, "prepare_companion_core_request")
            )
            plugin = object.__new__(plugin_cls)
            plugin.staging = self.controller
            plugin.context = NS(get_config=lambda _umo=None: {})
            plugin._core_reply_owner = None
            plugin._private_turn_lifecycle_tracker = None
            plugin._dsh_tasks = None
            plugin._core_followup_guard = None
            plugin._group_debounce = None
            plugin._recent_bare_image_cache_store = None
            plugin._observe_session = lambda _ev: None

            # Case 1 & 2: Revocation BEFORE on_llm_request (core_only tightening AND policy=off AND mode switch)
            # must clear CORE_REPLY_CONTEXT_EXTRA & MANAGED_TURN_EXTRA, inject ZERO split/TTS prompt, and let send succeed cleanly!
            for label, post_changes in (
                ("core_only", {"non_whitelisted_policy": "admin_split_voice", "non_whitelisted_admin_scope": "core_only"}),
                ("policy_off", {"non_whitelisted_policy": "off", "non_whitelisted_admin_scope": "astrbot_admin_or_core"}),
                ("mode_switch", {"non_whitelisted_policy": "admin_full_companion", "non_whitelisted_admin_scope": "astrbot_admin_or_core"}),
            ):
                with self.subTest(pre_llm_revocation=label):
                    await self._set_group_access(
                        app,
                        non_whitelisted_policy="admin_split_voice",
                        non_whitelisted_admin_scope="astrbot_admin_or_core",
                    )
                    ev = self._nonwl_event(
                        group_id="50000081",
                        sender="777901",
                        event_id=f"pre-llm-{label}",
                        text="你好",
                    )
                    await plugin.receive_companion_message(ev)
                    self.assertIsInstance(ev.get_extra(CORE_REPLY_CONTEXT_EXTRA), dict)
                    self.assertIsNotNone(managed_turn(ev))

                    # Apply immediate revocation BEFORE prepare_companion_core_request runs!
                    await self._set_group_access(app, **post_changes)

                    req = NS(system_prompt="基础人设", prompt="你好", extra_user_content_parts=[])
                    await plugin.prepare_companion_core_request(ev, req)

                    self.assertEqual(req.system_prompt, "基础人设", f"{label}: must not inject split/tts prompt")
                    self.assertEqual(req.extra_user_content_parts, [], f"{label}: must not inject turn notes")
                    self.assertIsNone(ev.get_extra(CORE_REPLY_CONTEXT_EXTRA), f"{label}: core state must be cleared")
                    self.assertIsNone(managed_turn(ev), f"{label}: MANAGED_TURN_EXTRA must be cleared")
                    self.assertEqual(get_frozen_group_decision(ev).origin, GroupRouteOrigin.UNMANAGED)
                    self.assertEqual(ev.get_extra(COMPANION_GROUP_ACCESS_ORIGIN_EXTRA), "unmanaged")

                    # Native AstrBot send succeeds cleanly with protocol floor stripping stray tags & zero TaskError!
                    await ev.send(MessageChain(chain=[Plain("普通回复<<PRIVATE_COMPANION_SPLIT>>尾句")]))
                    self.assertEqual(len(ev.sent), 1)
                    delivered = "".join(getattr(c, "text", "") for c in ev.sent[0].chain)
                    self.assertNotIn("<<PRIVATE_COMPANION_SPLIT>>", delivered)
                    self.assertIn("普通回复", delivered)

            # Case 3: Direct prepare_lightweight_group_presentation rejects core_only & mode switch fail-closed!
            await self._set_group_access(
                app,
                non_whitelisted_policy="admin_split_voice",
                non_whitelisted_admin_scope="astrbot_admin_or_core",
            )
            direct_ev = self._nonwl_event(group_id="50000082", sender="777902", event_id="direct-rev-1", text="你好")
            await self.controller.observe_group_early(direct_ev)
            saved_dec = get_frozen_group_decision(direct_ev)
            saved_tgt = self.controller.target_for_event(direct_ev)
            await self._set_group_access(
                app,
                non_whitelisted_policy="admin_split_voice",
                non_whitelisted_admin_scope="core_only",
            )
            lw_core_denied = await self.controller.session.prepare_lightweight_group_presentation(
                direct_ev, saved_tgt, decision=saved_dec
            )
            self.assertFalse(lw_core_denied.is_success)
            self.assertEqual(lw_core_denied.failure.code, "host_group_target_required")

            await self._set_group_access(
                app,
                non_whitelisted_policy="admin_full_companion",
                non_whitelisted_admin_scope="astrbot_admin_or_core",
            )
            lw_mode_denied = await self.controller.session.prepare_lightweight_group_presentation(
                direct_ev, saved_tgt, decision=saved_dec
            )
            self.assertFalse(lw_mode_denied.is_success)
            self.assertEqual(lw_mode_denied.failure.code, "host_group_target_required")

            # Case 4: Late revocation BETWEEN on_llm_request and event.send() (policy=off AND core_only)
            # fails closed silently with 0 bubbles sent and ZERO unhandled TaskError!
            for label, late_changes in (
                ("late_policy_off", {"non_whitelisted_policy": "off", "non_whitelisted_admin_scope": "astrbot_admin_or_core"}),
                ("late_core_only", {"non_whitelisted_policy": "admin_split_voice", "non_whitelisted_admin_scope": "core_only"}),
            ):
                with self.subTest(post_llm_revocation=label):
                    await self._set_group_access(
                        app,
                        non_whitelisted_policy="admin_split_voice",
                        non_whitelisted_admin_scope="astrbot_admin_or_core",
                    )
                    ev = self._nonwl_event(
                        group_id="50000083",
                        sender="777903",
                        event_id=f"post-llm-{label}",
                        text="你好",
                    )
                    await plugin.receive_companion_message(ev)
                    req = NS(system_prompt="基础人设", prompt="你好", extra_user_content_parts=[])
                    await plugin.prepare_companion_core_request(ev, req)
                    state = ev.get_extra(CORE_REPLY_CONTEXT_EXTRA)
                    self.assertIsInstance(state, dict)

                    raw = "第一句\n<<PRIVATE_COMPANION_SPLIT>>\n第二句"
                    ev.set_result(
                        MessageEventResult()
                        .message(raw)
                        .set_result_content_type(ResultContentType.LLM_RESULT)
                    )
                    await plugin.guard_companion_core_delivery(ev)
                    self.assertTrue(state.get("delivery_guard_active"))

                    # Revoke right before event.send()!
                    await self._set_group_access(app, **late_changes)

                    await ev.send(MessageChain(chain=[Plain(raw)]))
                    self.assertEqual(ev.sent, [], f"{label}: revoked send must deliver 0 bubbles")
                    self.assertTrue(state.get("silent_suppressed"), f"{label}: must suppress cleanly without raising")

    async def test_admin_full_companion_mid_turn_revocation_send_stream_pre_llm_cleanup_and_telemetry_isolation(self):
        """Mid-turn revocation on admin_full_companion suppresses send/streaming silently, releases inflight+steering, and skips telemetry."""
        from astrbot.api.message_components import Plain
        from astrbot.core.message.message_event_result import (
            MessageChain,
            MessageEventResult,
            ResultContentType,
        )
        from astrbot_host.core_reply_tool_guard import managed_turn
        from companion_v2.conversation.native_turns import has_inflight_turn, has_inflight_turn_for_role
        from companion_v2.execution.models import TaskError
        from tests.test_core_reply_reload_delivery_handover import _loaded_main_entry

        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()

        with _loaded_main_entry() as plugin_main:
            plugin_cls = next(
                v for v in vars(plugin_main).values()
                if isinstance(v, type) and hasattr(v, "prepare_companion_core_request")
            )
            plugin = object.__new__(plugin_cls)
            plugin.staging = self.controller
            plugin.context = NS(get_config=lambda _umo=None: {})
            plugin.config = {}
            plugin._core_reply_owner = None
            plugin._private_turn_lifecycle_tracker = None
            plugin._dsh_tasks = None
            plugin._core_followup_guard = None
            plugin._group_debounce = None
            plugin._recent_bare_image_cache_store = None
            plugin._observe_session = lambda _ev: None
            plugin._record_no_reply = lambda *_a, **_kw: None

            # 1. Pre-LLM mid-turn revocation (policy=off, mode switch -> admin_split_voice, core_only)
            #    MUST release inflight_turn & reply_steering immediately and clear CORE_REPLY_CONTEXT_EXTRA/MANAGED_TURN_EXTRA!
            for label, pre_changes in (
                ("pre_off", {"non_whitelisted_policy": "off", "non_whitelisted_admin_scope": "astrbot_admin_or_core"}),
                ("pre_split_voice", {"non_whitelisted_policy": "admin_split_voice", "non_whitelisted_admin_scope": "astrbot_admin_or_core"}),
                ("pre_core_only", {"non_whitelisted_policy": "admin_full_companion", "non_whitelisted_admin_scope": "core_only"}),
            ):
                with self.subTest(full_pre_llm=label):
                    await self._set_group_access(
                        app,
                        non_whitelisted_policy="admin_full_companion",
                        non_whitelisted_admin_scope="astrbot_admin_or_core",
                    )
                    ev = self._nonwl_event(
                        group_id="50000091",
                        sender="778001",
                        event_id=f"fc-pre-{label}",
                        text="你好",
                    )
                    await self.controller.observe_group_early(ev)
                    await plugin.receive_companion_message(ev)
                    state = ev.get_extra(CORE_REPLY_CONTEXT_EXTRA)
                    self.assertIsInstance(state, dict)
                    prepared = state["prepared"]
                    ctx = prepared["context"]
                    self.assertTrue(has_inflight_turn(app.runtime, ctx.key))
                    self.assertTrue(has_inflight_turn_for_role(app.runtime, ctx))
                    self.assertTrue(self.controller.session.reply_steering.has_active_turn(ctx.scope.key))

                    # Verify production controller.authorize_core_reply rejects revoked ephemeral target
                    # AND releases its per-turn ephemeral lease immediately (no route leak).
                    ephem_target = self.controller.target_for_event(ev)
                    await self._set_group_access(app, **pre_changes)
                    direct_auth = await self.controller.authorize_core_reply(ev, ephem_target, prepared)
                    self.assertFalse(direct_auth.is_success)
                    self.assertEqual(direct_auth.failure.code, "host_group_target_required")
                    self.assertFalse(
                        self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_target),
                        f"{label}: controller.authorize_core_reply leaked ephemeral turn token",
                    )
                    self.assertEqual(
                        len(self.controller.session.bridge.groups._ephemeral_turn_tokens.get(ephem_target.route_key) or ()),
                        0,
                        f"{label}: controller.authorize_core_reply left non-zero ephemeral tokens",
                    )
                    self.assertIsNone(
                        self.controller.session.bridge.groups.target_for_route(
                            ephem_target.platform_id, ephem_target.account_id, ephem_target.group_id
                        )
                    )

                    req = NS(system_prompt="基础人设", prompt="你好", contexts=[], extra_user_content_parts=[])
                    await plugin.prepare_companion_core_request(ev, req)

                    self.assertFalse(has_inflight_turn(app.runtime, ctx.key), f"{label}: inflight turn leaked")
                    self.assertFalse(has_inflight_turn_for_role(app.runtime, ctx), f"{label}: role inflight leaked")
                    self.assertFalse(
                        self.controller.session.reply_steering.has_active_turn(ctx.scope.key),
                        f"{label}: steering turn leaked",
                    )
                    self.assertIsNone(ev.get_extra(CORE_REPLY_CONTEXT_EXTRA))
                    self.assertIsNone(managed_turn(ev))

            # 2. Switching admin_full_companion -> admin_split_voice immediately revokes bridge ephemeral lookup & validate_target!
            await self._set_group_access(
                app,
                non_whitelisted_policy="admin_full_companion",
                non_whitelisted_admin_scope="astrbot_admin_or_core",
            )
            sw_ev = self._nonwl_event(group_id="50000092", sender="778002", event_id="fc-sw-1", text="你好")
            await self.controller.observe_group_early(sw_ev)
            sw_target = self.controller.target_for_event(sw_ev)
            # Preflight releases its temporary route immediately; active turn acquires it cleanly.
            self.assertIsNone(
                self.controller.session.bridge.groups.target_for_route(
                    sw_target.platform_id, sw_target.account_id, sw_target.group_id
                )
            )
            prep_sw = (await self.controller.prepare_core_reply(sw_ev)).unwrap()
            self.assertIsNotNone(
                self.controller.session.bridge.groups.target_for_route(
                    sw_target.platform_id, sw_target.account_id, sw_target.group_id
                )
            )
            await self._set_group_access(app, non_whitelisted_policy="admin_split_voice")
            self.assertIsNone(
                self.controller.session.bridge.groups.target_for_route(
                    sw_target.platform_id, sw_target.account_id, sw_target.group_id
                )
            )
            with self.assertRaises(TaskError) as sw_err:
                self.controller.session.authority.group_delivery.validate_target(sw_target)
            self.assertEqual(sw_err.exception.code, "host_group_target_required")
            self.controller.session.release_ephemeral_turn_for_prepared(prep_sw)

            # 3. Late send-time AND streaming mid-turn revocation on admin_full_companion
            #    suppresses cleanly with 0 bubbles & ZERO unhandled TaskError,
            #    and active admin_full_companion skips prepare_core_reply_telemetry (0 observer.submit calls)!
            for idx, (label, post_changes, use_stream) in enumerate((
                ("send_off", {"non_whitelisted_policy": "off", "non_whitelisted_admin_scope": "astrbot_admin_or_core"}, False),
                ("send_split_voice", {"non_whitelisted_policy": "admin_split_voice", "non_whitelisted_admin_scope": "astrbot_admin_or_core"}, False),
                ("send_core_only", {"non_whitelisted_policy": "admin_full_companion", "non_whitelisted_admin_scope": "core_only"}, False),
                ("stream_off", {"non_whitelisted_policy": "off", "non_whitelisted_admin_scope": "astrbot_admin_or_core"}, True),
                ("stream_core_only", {"non_whitelisted_policy": "admin_full_companion", "non_whitelisted_admin_scope": "core_only"}, True),
            )):
                with self.subTest(full_post_llm=label):
                    await self._set_group_access(
                        app,
                        non_whitelisted_policy="admin_full_companion",
                        non_whitelisted_admin_scope="astrbot_admin_or_core",
                    )
                    ev = self._nonwl_event(
                        group_id=f"5000009{3 + idx}",
                        sender="778003",
                        event_id=f"fc-post-{label}",
                        text="你好",
                    )
                    streamed_chunks = []

                    async def _orig_send_streaming(gen, *_a, **_kw):
                        async for item in gen:
                            streamed_chunks.append(item)

                    ev.send_streaming = _orig_send_streaming
                    await self.controller.observe_group_early(ev)
                    await plugin.receive_companion_message(ev)
                    state = ev.get_extra(CORE_REPLY_CONTEXT_EXTRA)
                    self.assertIsInstance(state, dict)
                    prepared = state["prepared"]
                    ctx = prepared["context"]

                    req = NS(system_prompt="基础人设", prompt="你好", contexts=[], extra_user_content_parts=[])
                    with patch.object(plugin_main, "prepare_core_reply_telemetry") as telemetry_spy:
                        await plugin.prepare_companion_core_request(ev, req)
                        telemetry_spy.assert_not_called()

                    raw = "这是被撤销的回复"
                    if use_stream:
                        res = MessageEventResult().message(raw).set_result_content_type(ResultContentType.STREAMING_RESULT)
                        ev.set_result(res)
                        await self._set_group_access(app, **post_changes)

                        async def _gen():
                            yield MessageChain(chain=[Plain(raw)])

                        await ev.send_streaming(_gen())
                        self.assertEqual(streamed_chunks, [], f"{label}: revoked stream must emit 0 chunks")
                        self.assertEqual(ev.sent, [], f"{label}: revoked stream must emit 0 sends")
                        self.assertTrue(state.get("silent_suppressed"), f"{label}: stream must suppress silently")
                    else:
                        ev.set_result(
                            MessageEventResult()
                            .message(raw)
                            .set_result_content_type(ResultContentType.LLM_RESULT)
                        )
                        await plugin.guard_companion_core_delivery(ev)
                        self.assertTrue(state.get("delivery_guard_active"))
                        await self._set_group_access(app, **post_changes)

                        await ev.send(MessageChain(chain=[Plain(raw)]))
                        self.assertEqual(ev.sent, [], f"{label}: revoked send must emit 0 bubbles")
                        self.assertTrue(state.get("silent_suppressed"), f"{label}: send must suppress silently")

                    # Release inflight/steering after subtest so next subtest starts clean.
                    plugin._observe_core_phase(prepared, "failed")
                    self.assertFalse(has_inflight_turn(app.runtime, ctx.key))

    async def test_whitelisted_group_removal_fails_closed_and_core_reply_tracking_isolation_and_cleanup(self):
        """Removing a whitelisted group after observe_group_early fails closed; admin_full_companion writes zero group_core_reply rows; pre-LLM revocation clears _live_core_events."""
        from dataclasses import replace as dc_replace
        from tests.test_core_reply_reload_delivery_handover import _loaded_main_entry

        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()
        admission = app.tools.group_participation.admission

        # 1. Whitelisted group removed mid-turn (even with non_whitelisted_policy="off" and non-admin member!)
        #    MUST fail closed across target_for_event, claims, group_capability_decision, prepare_core_reply, authorize_core_reply!
        await self._set_group_access(app, non_whitelisted_policy="off")
        wl_ev = self._nonwl_event(
            group_id="50000001",
            sender="778100",
            role="member",
            event_id="wl-rm-1",
            text="普通群员消息",
        )
        early_wl = await self.controller.observe_group_early(wl_ev)
        self.assertTrue(early_wl.is_success, early_wl.failure)
        self.assertTrue(self.controller.claims(wl_ev))
        self.assertEqual(self.controller.group_capability_decision(wl_ev).origin, GroupRouteOrigin.EXPLICIT)
        old_wl_target = self.controller.target_for_event(wl_ev)
        self.assertIsNotNone(old_wl_target)

        # Operator removes 50000001 from settings.group_targets while wl_ev is already frozen!
        updated_settings = dc_replace(self.controller.settings, group_targets=())
        self.controller.settings = updated_settings
        self.controller.session.sync_settings(updated_settings)

        self.assertIsNone(self.controller.target_for_event(wl_ev), "removed whitelisted group must return None")
        self.assertFalse(self.controller.claims(wl_ev), "removed whitelisted group must not be claimed")
        self.assertEqual(
            self.controller.group_capability_decision(wl_ev).origin,
            GroupRouteOrigin.UNMANAGED,
            "removed whitelisted group must downgrade frozen decision to UNMANAGED",
        )
        prep_res = await self.controller.prepare_core_reply(wl_ev)
        self.assertFalse(prep_res.is_success, "prepare_core_reply must fail closed after group removal")
        auth_res = await self.controller.authorize_core_reply(wl_ev, old_wl_target, {"target_id": old_wl_target.target_id})
        self.assertFalse(auth_res.is_success, "authorize_core_reply must fail closed after group removal")

        # Restore whitelisted group for part 2 & 3!
        restored_settings = dc_replace(self.controller.settings, group_targets=(old_wl_target,))
        self.controller.settings = restored_settings
        self.controller.session.sync_settings(restored_settings)

        with _loaded_main_entry() as plugin_main:
            plugin_cls = next(
                v for v in vars(plugin_main).values()
                if isinstance(v, type) and hasattr(v, "prepare_companion_core_request")
            )
            plugin = object.__new__(plugin_cls)
            plugin.staging = self.controller
            plugin.context = NS(get_config=lambda _umo=None: {})
            plugin.config = {}
            plugin._core_reply_owner = None
            plugin._private_turn_lifecycle_tracker = None
            plugin._dsh_tasks = None
            plugin._core_followup_guard = None
            plugin._group_debounce = None
            plugin._recent_bare_image_cache_store = None
            plugin._observe_session = lambda _ev: None
            no_reply_calls = []
            plugin._record_no_reply = lambda *a, **kw: no_reply_calls.append((a, kw))

            # 2. admin_full_companion MUST NOT write conversation.group_core_reply.v1:* rows
            #    into runtime_metadata OR pollute admission._live_core_events, and silent pre-LLM revocation
            #    skips _record_no_reply!
            await self._set_group_access(app, non_whitelisted_policy="admin_full_companion")
            before_tracking_rows = app.runtime.read_one(
                "SELECT COUNT(*) AS c FROM runtime_metadata WHERE key LIKE 'conversation.group_core_reply.v1:%'",
                (),
            )["c"]
            nonwl_ev = self._nonwl_event(
                group_id="50000098",
                sender="778101",
                event_id="nonwl-track-1",
                text="测试跟踪隔离",
            )
            await self.controller.observe_group_early(nonwl_ev)
            await plugin.receive_companion_message(nonwl_ev)
            nonwl_state = nonwl_ev.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            self.assertIsInstance(nonwl_state, dict)
            nonwl_ctx = nonwl_state["prepared"]["context"]
            after_tracking_rows = app.runtime.read_one(
                "SELECT COUNT(*) AS c FROM runtime_metadata WHERE key LIKE 'conversation.group_core_reply.v1:%'",
                (),
            )["c"]
            self.assertEqual(
                after_tracking_rows,
                before_tracking_rows,
                "admin_full_companion must not persist conversation.group_core_reply.v1:* rows",
            )
            self.assertFalse(
                admission.has_concurrent_or_newer_core_turn(nonwl_ctx, "nonwl-track-2"),
                "admin_full_companion must not register non-whitelisted event into _live_core_events",
            )
            await self._set_group_access(app, non_whitelisted_policy="off")
            no_reply_calls.clear()
            req_silent = NS(system_prompt="基础人设", prompt="你好", contexts=[], extra_user_content_parts=[])
            await plugin.prepare_companion_core_request(nonwl_ev, req_silent)
            self.assertEqual(no_reply_calls, [], "silent host_group_target_required revocation must not log WARN no_reply")

            # 3. Whitelisted group turn that DOES call prepare_core_reply_tracking MUST release
            #    admission._live_core_events via finish_core_reply_tracking on pre-LLM authorization denial!
            wl_ev2 = self._nonwl_event(
                group_id="50000001",
                sender="778102",
                role="member",
                event_id="wl-track-1",
                text="白名单撤权清理测试",
            )
            await self.controller.observe_group_early(wl_ev2)
            await plugin.receive_companion_message(wl_ev2)
            wl_state = wl_ev2.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            self.assertIsInstance(wl_state, dict)
            wl_ctx = wl_state["prepared"]["context"]
            self.assertTrue(
                admission.has_concurrent_or_newer_core_turn(wl_ctx, "wl-track-2"),
                "whitelisted group turn should register into _live_core_events before LLM",
            )
            # Remove whitelisted group right before on_llm_request -> pre-LLM denial must clean up _live_core_events!
            self.controller.settings = dc_replace(self.controller.settings, group_targets=())
            self.controller.session.sync_settings(self.controller.settings)
            req_wl = NS(system_prompt="基础人设", prompt="你好", contexts=[], extra_user_content_parts=[])
            await plugin.prepare_companion_core_request(wl_ev2, req_wl)
            self.assertFalse(
                admission.has_concurrent_or_newer_core_turn(wl_ctx, "wl-track-2"),
                "pre-LLM authorization denial must call finish_core_reply_tracking and clear _live_core_events",
            )

    async def test_ephemeral_tool_isolation_turn_scoped_auth_layer_exclusion_zero_db_empty_reply_and_unique_session_quote(self):
        """Verifies ephemeral tool isolation, layer exclusion, turn-scoped route fencing, zero-DB empty reply, and unique_session quote correlation."""
        from astrbot.api.message_components import Reply
        from astrbot_host.core_reply import (
            is_bot_self_sent_message_id,
            record_bot_self_sent_message_id,
            restore_core_reply_event,
        )
        from astrbot_host.core_reply_tools import CoreReplyToolSession
        from astrbot_host.group_scope_resolver import is_group_event_explicitly_triggered
        from companion_v2.configuration.layer_service import ConfigurationLayerService
        from companion_v2.execution.models import Outcome, TaskError
        from tests.test_core_reply_reload_delivery_handover import _loaded_main_entry

        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()
        await self._set_group_access(app, non_whitelisted_policy="admin_full_companion")

        # 1. Active admin_full_companion turn:
        #    - hides observation-backed & persistent group-write tools across lean/standard/full
        #    - binds with authority="ephemeral-admin-bypass" and does NOT issue group.memory.write
        #    - writes ZERO behavior/topic/active-meta observation rows to runtime_metadata
        #    - is excluded from ConfigurationLayerService._active_bindings_index()
        #    - authorizes DURING active turn, then evicts & fails closed POST-turn!
        ev = self._nonwl_event(group_id="50000111", sender="778201", event_id="ephem-iso-1", text="测试工具与落盘隔离")
        before_obs_meta = app.runtime.read_one(
            "SELECT COUNT(*) AS c FROM runtime_metadata WHERE key LIKE 'conversation.group_behavior.%' OR key LIKE 'conversation.group_observation.%'",
            (),
        )["c"]
        early = await self.controller.observe_group_early(ev)
        self.assertTrue(early.is_success, early.failure)
        ephem_target = self.controller.target_for_event(ev)
        self.assertIsNotNone(ephem_target)
        self.assertTrue(ephem_target.ephemeral)

        # Before prepare_core_reply acquires a turn, validate_target MUST fail closed!
        with self.assertRaises(TaskError) as pre_err:
            self.controller.session.authority.group_delivery.validate_target(ephem_target)
        self.assertEqual(pre_err.exception.code, "host_group_target_required")

        # Verify observe_early did NOT write behavior/topic or host.group.active rows to SQLite runtime_metadata!
        after_obs_meta = app.runtime.read_one(
            "SELECT COUNT(*) AS c FROM runtime_metadata WHERE key LIKE 'conversation.group_behavior.%' OR key LIKE 'conversation.group_observation.%'",
            (),
        )["c"]
        self.assertEqual(after_obs_meta, before_obs_meta, "admin_full_companion must not persist behavior/topic metadata")
        active_meta_50000111 = app.runtime.read_one(
            "SELECT COUNT(*) AS c FROM runtime_metadata WHERE key LIKE 'host.group.active:%' AND value LIKE '%50000111%'",
            (),
        )["c"]
        self.assertEqual(active_meta_50000111, 0, "ephemeral admin bypass must not persist host.group.active metadata")

        # Verify binding reason is "ephemeral-admin-bypass" (NOT "configured-group-target"),
        # group.memory.write is NOT granted, and ConfigurationLayerService._active_bindings_index excludes 50000111!
        binding_rows = app.runtime.read_all("SELECT record_json FROM persona_binding_events", ())
        matched_authorities = [
            json.loads(r["record_json"]).get("authority")
            for r in binding_rows
            if "50000111" in r["record_json"]
        ]
        self.assertEqual(matched_authorities, ["ephemeral-admin-bypass"])
        grant_rows = app.runtime.read_all("SELECT capability, payload_json FROM identity_grants", ())
        write_grant = sum(
            1
            for r in grant_rows
            if r["capability"] == "group.memory.write" and "50000111" in r["payload_json"]
        )
        self.assertEqual(write_grant, 0, "ephemeral admin bypass must not grant group.memory.write")

        layer_svc = ConfigurationLayerService(app.runtime, app.configuration)
        _roles, bound_windows, known_routes = layer_svc._active_bindings_index(self.controller.now())
        self.assertFalse(any(nid == "50000111" for _r, _k, nid in bound_windows), "ephemeral group leaked into bound_windows")
        self.assertFalse(any(nid == "50000111" for _k, nid in known_routes), "ephemeral group leaked into known_routes")

        # Now admit full turn via prepare_core_reply -> active turn acquired!
        prep_outcome = await self.controller.prepare_core_reply(ev)
        self.assertTrue(prep_outcome.is_success, prep_outcome.failure)
        prepared = dict(prep_outcome.unwrap())
        ctx = prepared["context"]

        # During active turn, validate_target & session.authorize(ctx) SUCCEED!
        self.assertEqual(self.controller.session.authority.group_delivery.validate_target(ephem_target), ephem_target)
        auth_during = self.controller.session.authorize(ctx)
        self.assertEqual(auth_during["capability"], "message.group.delivery")

        # Tool catalog in lean/standard/full MUST omit observation-backed & persistent group-write tools!
        blocked_actions = {
            "group.memory.remember",
            "group.memory.retract",
            "group.behavior.learn",
            "group.behavior.feedback",
            "slang.learn",
            "turn.evidence",
            "reality.camera.observe",
            "content.work.create",
            "content.work.save_candidate",
            "interaction.poke",
        }
        for profile in ("lean", "standard", "full"):
            with self.subTest(ephem_tool_profile=profile):
                prof_prep = dict(prepared)
                prof_prep["group_tool_profile"] = profile
                tool_state = {
                    "prepared": prof_prep,
                    "authorize": AsyncMock(return_value=Outcome.success(True)),
                }
                ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, tool_state)
                sess = CoreReplyToolSession(ev, tool_state, app)
                offered_actions = {item.spec.action for item in sess.catalog()}
                leaked = offered_actions & blocked_actions
                self.assertEqual(leaked, set(), f"profile={profile} leaked blocked tools: {leaked}")
                # Direct invocation of blocked tools fails closed with core_tool_unavailable (never native_tool_source_unavailable)!
                wrapper = NS(context=NS(event=ev))
                for blocked_act, blocked_args in (
                    ("group.memory.remember", {"summary": "不该写入"}),
                    ("group.behavior.learn", {"note": "不该学习"}),
                    ("turn.evidence", {}),
                ):
                    raw_res = await sess.call(blocked_act, wrapper, blocked_args)
                    parsed_res = json.loads(raw_res) if isinstance(raw_res, str) else raw_res
                    self.assertEqual(
                        parsed_res.get("code"),
                        "core_tool_unavailable",
                        f"profile={profile} action={blocked_act} got {parsed_res}",
                    )

        # Complete turn -> ephemeral route evicted immediately & post-turn authorize/validate_target FAIL CLOSED!
        with _loaded_main_entry() as plugin_main:
            plugin_cls = next(
                v for v in vars(plugin_main).values()
                if isinstance(v, type) and hasattr(v, "observe_companion_core_reply_sent")
            )
            plugin = object.__new__(plugin_cls)
            plugin.staging = self.controller
            plugin.context = NS(get_config=lambda _umo=None: {})
            plugin.config = {}
            plugin._core_reply_owner = None
            plugin._private_turn_lifecycle_tracker = None
            plugin._dsh_tasks = None
            plugin._core_followup_guard = None
            plugin._group_debounce = None
            plugin._recent_bare_image_cache_store = None
            plugin._observe_session = lambda _ev: None
            no_reply_ledger_calls = []
            plugin._record_no_reply = lambda *a, **kw: no_reply_ledger_calls.append((a, kw))

            # Agent completion alone must keep the ephemeral route active until RespondStage delivery ends;
            # end-of-delivery release evicts the route and makes post-turn authorize/validate_target fail closed.
            plugin._observe_core_phase(prepared, "completed")
            self.assertIsNotNone(
                self.controller.session.bridge.groups.target_for_route(
                    ephem_target.platform_id, ephem_target.account_id, ephem_target.group_id
                ),
                "completed agent phase must retain ephemeral route until delivery finishes",
            )
            plugin._release_ephemeral_turn_when_delivery_done(ev, prepared)
            self.assertIsNone(
                self.controller.session.bridge.groups.target_for_route(
                    ephem_target.platform_id, ephem_target.account_id, ephem_target.group_id
                ),
                "end-of-delivery release must evict ephemeral target from bridge",
            )
            with self.assertRaises(TaskError) as post_err:
                self.controller.session.authority.group_delivery.validate_target(ephem_target)
            self.assertEqual(post_err.exception.code, "host_group_target_required")
            with self.assertRaises(TaskError) as post_auth_err:
                self.controller.session.authorize(ctx)
            self.assertEqual(post_auth_err.exception.code, "host_target_unavailable")

            # 2. admin_split_voice disables quote/mention cleanly in snapshot,
            #    empty delivery writes ZERO rows to inbound_no_replies,
            #    and restore_core_reply_event restores bridged enable_streaming.
            await self._set_group_access(app, non_whitelisted_policy="admin_split_voice")
            empty_sv = self._nonwl_event(group_id="50000112", sender="778202", event_id="sv-empty-1", text="你好")
            await plugin.receive_companion_message(empty_sv)
            sv_state = empty_sv.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            self.assertIsInstance(sv_state, dict)
            lw_outbound = sv_state["prepared"]["outbound_settings"]
            self.assertFalse(lw_outbound["reply_quote_enabled"])
            self.assertFalse(lw_outbound["reply_mention_speaker_enabled"])
            sv_state["delivery_guard_active"] = True
            sv_state["_streaming_boundary"] = {"bridged": True, "previous_enable_streaming": None}
            empty_sv.set_extra("enable_streaming", True)

            # Empty/not_started after_message_sent MUST NOT call _record_no_reply (0 DB writes to inbound_no_replies)!
            await plugin.observe_companion_core_reply_sent(empty_sv)
            self.assertEqual(no_reply_ledger_calls, [], "admin_split_voice empty reply must not write inbound_no_replies")
            self.assertIsNone(empty_sv.get_extra("enable_streaming"), "restore_core_reply_event must restore bridged enable_streaming")

            # Also verify note_core_send_denied skips _record_no_reply on silent host_group_target_required!
            cbs = plugin._core_reply_delivery_callbacks(empty_sv, {"channel": "group", "event_ref": "ev-silent"}, target=ephem_target)
            cbs["on_denied"]({"channel": "group", "event_ref": "ev-silent"}, TaskError("host_group_target_required", "disabled"))
            self.assertEqual(no_reply_ledger_calls, [], "note_core_send_denied must not write inbound_no_replies for silent denial")

        # 3. OneBot unique_session=True self-echo quote correlation matches across distinct UMOs (self_id_group vs admin_id_group).
        echo_ev = self._nonwl_event(group_id="50000113", sender="100", event_id="us-echo-1", text="机器人发的")
        echo_ev.unified_msg_origin = "qq-main:GroupMessage:100_50000113"
        quote_ev = self._nonwl_event(
            group_id="50000113",
            sender="778203",
            event_id="us-quote-1",
            text="接上句",
            mentioned_bot=False,
            quoted_reply=Reply(id="us-echo-1", sender_id="", chain=[]),
        )
        quote_ev.unified_msg_origin = "qq-main:GroupMessage:778203_50000113"
        record_bot_self_sent_message_id(echo_ev, "us-echo-1", text="机器人发的")
        self.assertTrue(is_bot_self_sent_message_id(quote_ev, "us-echo-1"))
        self.assertTrue(is_group_event_explicitly_triggered(quote_ev, "100"))
        # Different bot account in the same unique_session group STILL isolated!
        other_bot_ev = self._nonwl_event(
            group_id="50000113",
            sender="778203",
            event_id="us-quote-2",
            text="接上句",
            mentioned_bot=False,
            quoted_reply=Reply(id="us-echo-1", sender_id="", chain=[]),
        )
        other_bot_ev.unified_msg_origin = "qq-main:GroupMessage:778203_50000113"
        other_bot_ev.message_obj.self_id = "200"
        other_bot_ev.get_self_id = lambda: "200"
        self.assertFalse(is_bot_self_sent_message_id(other_bot_ev, "us-echo-1"))
        self.assertFalse(is_group_event_explicitly_triggered(other_bot_ev, "200"))

    async def test_multi_session_receive_skips_directory_writes_for_ephemeral_group_target(self):
        """Behaviorally verifies MultiHostSession.receive skips standing/platform directory writes and releases ephemeral fencing."""
        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()
        await self._set_group_access(app, non_whitelisted_policy="admin_full_companion")

        ev = self._nonwl_event(group_id="50000120", sender="778301", event_id="ephem-recv-1", text="测试入站不落群目录")
        early = await self.controller.observe_group_early(ev)
        self.assertTrue(early.is_success, early.failure)
        ephem_target = self.controller.target_for_event(ev)
        self.assertIsNotNone(ephem_target)
        self.assertTrue(ephem_target.ephemeral)
        # Early preflight must release its temporary route immediately after returning.
        self.assertFalse(self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_target))
        self.assertIsNone(
            self.controller.session.bridge.groups.target_for_route(
                ephem_target.platform_id, ephem_target.account_id, ephem_target.group_id
            )
        )

        with (
            patch.object(self.controller.session, "_record_group_standing") as spy_standing,
            patch.object(self.controller.session, "_record_platform_names") as spy_names,
        ):
            recv = await self.controller.session.receive(ev, ephem_target)
        self.assertTrue(recv.is_success, recv.failure)
        spy_standing.assert_not_called()
        spy_names.assert_not_called()
        self.assertFalse(self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_target))
        self.assertIsNone(
            self.controller.session.bridge.groups.target_for_route(
                ephem_target.platform_id, ephem_target.account_id, ephem_target.group_id
            )
        )

    async def test_background_research_mid_turn_core_revocation_concurrent_fencing_abort_cleanup_and_command_isolation(self):
        """Verifies background research blocking, mid-turn CORE revocation under default scope, concurrent fencing, pre-LLM abort cleanup, central _record_no_reply guard, non-OneBot quote keys, and ephemeral group command rejection."""
        from astrbot.api.message_components import Reply
        from astrbot_host.core_reply import (
            is_bot_self_sent_message_id,
            record_bot_self_sent_message_id,
        )
        from astrbot_host.core_reply_tools import CoreReplyToolSession
        from astrbot_host.group_command import receive_group_llm_command
        from astrbot_host.group_scope_resolver import (
            is_group_event_explicitly_triggered,
            live_admin_bypass_still_valid,
        )
        from astrbot_host.zero_token_commands import receive_zero_token_command
        from companion_v2.adapters.astrbot.group import group_event_route
        from companion_v2.execution.background_research import ResearchScopeEnvelope
        from companion_v2.execution.models import Outcome, TaskError
        from tests.test_core_reply_reload_delivery_handover import _loaded_main_entry

        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()
        await self._set_group_access(app, non_whitelisted_policy="admin_full_companion")

        # 1. Background research tool is excluded & rejected fail-closed on ephemeral turns,
        #    and wakeup handler suppresses unsolicited delivery to unconfigured non-whitelisted groups.
        ev_bg = self._nonwl_event(group_id="50000121", sender="778302", event_id="ephem-bg-1", text="帮我查资料")
        early_bg = await self.controller.observe_group_early(ev_bg)
        self.assertTrue(early_bg.is_success, early_bg.failure)
        prep_bg = await self.controller.prepare_core_reply(ev_bg)
        self.assertTrue(prep_bg.is_success, prep_bg.failure)
        prepared_bg = dict(prep_bg.unwrap())
        tool_state = {
            "prepared": prepared_bg,
            "authorize": AsyncMock(return_value=Outcome.success(True)),
        }
        ev_bg.set_extra(CORE_REPLY_CONTEXT_EXTRA, tool_state)
        sess_bg = CoreReplyToolSession(ev_bg, tool_state, app)
        with patch.object(sess_bg, "_background_research_enabled", return_value=True):
            offered = {item.spec.action for item in sess_bg.catalog()}
            self.assertNotIn("research.delegate_background", offered)
            raw = await sess_bg.call(
                "research.delegate_background",
                NS(context=NS(event=ev_bg)),
                {"goal": "查天气"},
            )
            parsed = json.loads(raw) if isinstance(raw, str) else raw
            self.assertEqual(parsed.get("code"), "core_tool_unavailable")

        sent_wakeups = []
        fake_host_ctx = NS(
            get_using_provider=lambda _o: NS(meta=lambda: NS(id="p-1")),
            llm_generate=AsyncMock(return_value=NS(completion_text="查到了")),
            send_message=AsyncMock(side_effect=lambda o, m: sent_wakeups.append((o, m)) or True),
        )
        wakeup_scope = ResearchScopeEnvelope(
            installation_id=app.runtime.installation_id,
            role_id="bot-a",
            scope_kind="group",
            platform="qq-main",
            account_id="100",
            bot_id="bot-a",
            native_scope_id="50000121",
            window_key="group:50000121",
            requester_id="778302",
            unified_msg_origin="qq-main:GroupMessage:50000121",
        )
        completion = NS(task_id="bg-nonwl-1", cancelled=False, wakeup_envelope="结果汇总", scope=wakeup_scope)
        orig_ctx = self.controller.session.bridge.context
        try:
            self.controller.session.bridge.context = fake_host_ctx
            res_wake = await self.controller.session._handle_background_research_wakeup(completion)
        finally:
            self.controller.session.bridge.context = orig_ctx
        self.assertEqual(res_wake.get("mode"), "suppressed_unconfigured_group")
        self.assertEqual(sent_wakeups, [])
        fake_host_ctx.llm_generate.assert_not_awaited()
        self.controller.session.release_ephemeral_turn_for_prepared(prepared_bg)

        # 2. Mid-turn CORE tier revocation under default astrbot_admin_or_core blocks non-AstrBot-admin.
        non_admin_core_ev = self._nonwl_event(
            group_id="50000122", sender="778303", event_id="core-rev-1", text="你好", role="member"
        )
        route_core = group_event_route(non_admin_core_ev)
        core_dec = resolve_group_capability_decision(
            GroupScopeInput(
                GroupRouteOrigin.UNMANAGED, True, True, False, True, True,
                NonWhitelistedGroupPolicy.ADMIN_FULL_COMPANION,
            )
        )
        with patch("astrbot_host.group_scope_resolver.is_sender_core_subject", return_value=True):
            self.assertTrue(live_admin_bypass_still_valid(self.controller, route_core, core_dec, event=non_admin_core_ev))
        with patch("astrbot_host.group_scope_resolver.is_sender_core_subject", return_value=False):
            self.assertFalse(live_admin_bypass_still_valid(self.controller, route_core, core_dec, event=non_admin_core_ev))

        # 3. Concurrent admin turns: revoking Admin A releases ONLY Admin A's refcount,
        #    keeping Admin B's active turn & target_for_route intact, and un-refcounted register does not expose route.
        ev_a = self._nonwl_event(group_id="50000123", sender="778304", event_id="conc-a", text="管理员A", role="admin")
        ev_b = self._nonwl_event(group_id="50000123", sender="778305", event_id="conc-b", text="管理员B", role="member")
        await self.controller.observe_group_early(ev_a)
        with patch("astrbot_host.group_scope_resolver.is_sender_core_subject", return_value=True):
            await self.controller.observe_group_early(ev_b)
        prep_a = (await self.controller.prepare_core_reply(ev_a)).unwrap()
        with patch("astrbot_host.group_scope_resolver.is_sender_core_subject", return_value=True):
            prep_b = (await self.controller.prepare_core_reply(ev_b)).unwrap()
        ephem_conc = self.controller.target_for_event(ev_a)
        self.assertEqual(len(self.controller.session.bridge.groups._ephemeral_turn_tokens.get(ephem_conc.route_key) or ()), 2)
        await self._set_group_access(
            app,
            non_whitelisted_policy="admin_full_companion",
            non_whitelisted_admin_scope="core_only",
        )
        # Admin A (AstrBot admin only, not CORE) fails production controller re-auth under core_only ->
        # releases only Admin A's lease immediately without killing Admin B!
        with patch("astrbot_host.group_scope_resolver.is_sender_core_subject", side_effect=lambda _c, r: r.sender_id == "778305"):
            auth_a = await self.controller.authorize_core_reply(ev_a, ephem_conc, prep_a)
            self.assertFalse(auth_a.is_success)
            self.assertEqual(auth_a.failure.code, "host_group_target_required")
            self.assertEqual(len(self.controller.session.bridge.groups._ephemeral_turn_tokens.get(ephem_conc.route_key) or ()), 1)
            self.assertTrue(self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_conc))
            self.assertIsNotNone(
                self.controller.session.bridge.groups.target_for_route(
                    ephem_conc.platform_id, ephem_conc.account_id, ephem_conc.group_id
                )
            )
            auth_b = await self.controller.authorize_core_reply(ev_b, ephem_conc, prep_b)
            self.assertTrue(auth_b.is_success, auth_b.failure)
        self.controller.session.release_ephemeral_turn_for_prepared(prep_b)
        self.assertEqual(len(self.controller.session.bridge.groups._ephemeral_turn_tokens.get(ephem_conc.route_key) or ()), 0)
        self.assertFalse(self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_conc))
        self.assertIsNone(
            self.controller.session.bridge.groups.target_for_route(
                ephem_conc.platform_id, ephem_conc.account_id, ephem_conc.group_id
            )
        )
        # Un-refcounted register_ephemeral_target must never expose target_for_route.
        self.controller.session.bridge.groups.register_ephemeral_target(ephem_conc)
        self.assertIsNone(
            self.controller.session.bridge.groups.target_for_route(
                ephem_conc.platform_id, ephem_conc.account_id, ephem_conc.group_id
            )
        )

        # 4. Pre-LLM recall_aborted releases ephemeral turn refcount and restores bridged enable_streaming,
        #    and central _record_no_reply writes ZERO inbound_no_replies rows on host_not_accepting under admin_split_voice.
        await self._set_group_access(
            app,
            non_whitelisted_policy="admin_full_companion",
            non_whitelisted_admin_scope="astrbot_admin_or_core",
        )
        ev_abort = self._nonwl_event(group_id="50000124", sender="778306", event_id="abort-1", text="马上撤回")
        await self.controller.observe_group_early(ev_abort)
        prep_abort = dict((await self.controller.prepare_core_reply(ev_abort)).unwrap())
        ephem_abort = self.controller.target_for_event(ev_abort)
        self.assertTrue(self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_abort))
        ev_abort.set_extra("enable_streaming", True)
        ev_abort.set_extra(
            CORE_REPLY_CONTEXT_EXTRA,
            {
                "prepared": prep_abort,
                "recall_aborted": True,
                "_original_send": ev_abort.send,
                "_streaming_boundary": {"bridged": True, "previous_enable_streaming": None},
            },
        )
        with _loaded_main_entry() as plugin_main:
            plugin_cls = next(
                v for v in vars(plugin_main).values()
                if isinstance(v, type) and hasattr(v, "prepare_companion_core_request")
            )
            plugin = object.__new__(plugin_cls)
            plugin.staging = self.controller
            plugin.context = NS(get_config=lambda _umo=None: {})
            plugin.config = {}
            plugin._core_reply_owner = None
            plugin._private_turn_lifecycle_tracker = None
            plugin._dsh_tasks = None
            plugin._core_followup_guard = None
            plugin._group_debounce = None
            plugin._recent_bare_image_cache_store = None
            plugin._observe_session = lambda _ev: None

            req_abort = NS(system_prompt="base", prompt="hi", extra_user_content_parts=[])
            with (
                patch.object(plugin_main, "_is_host_wakeup_event", return_value=False),
                patch.object(plugin_main, "prefer_group_mention_continuation", return_value=False),
                patch.object(plugin_main, "is_soft_barge_in_aborted", return_value=False),
                patch.object(plugin_main, "is_steering_aborted", return_value=False),
            ):
                await plugin.prepare_companion_core_request(ev_abort, req_abort)
            self.assertFalse(
                self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_abort),
                "recall_aborted in prepare_companion_core_request must release ephemeral turn refcount",
            )
            self.assertIsNone(
                ev_abort.get_extra("enable_streaming"),
                "recall_aborted must restore bridged enable_streaming",
            )

            # Central _record_no_reply guard: host_not_accepting under admin_split_voice writes 0 rows!
            await self._set_group_access(app, non_whitelisted_policy="admin_split_voice")
            before_nr = app.runtime.read_one("SELECT COUNT(*) AS c FROM inbound_no_replies", ())["c"]
            ev_paused = self._nonwl_event(group_id="50000125", sender="778307", event_id="paused-sv-1", text="你好")
            await self.controller.resolve_group_capability_for_event(ev_paused)
            plugin._record_no_reply(ev_paused, "host_not_accepting", channel="group", stage="intake")
            after_nr = app.runtime.read_one("SELECT COUNT(*) AS c FROM inbound_no_replies", ())["c"]
            self.assertEqual(after_nr, before_nr, "admin_split_voice must never write inbound_no_replies")

        # 5. Cross-platform non-OneBot (Lark) quote-reply anchor aligns platform_meta.id across write & read
        #    and recognizes real Lark Reply.sender_id values (bot open_id, app_id cli_*, "unknown", and ""),
        #    while rejecting quotes of unrecorded other-user messages and OneBot explicit other-sender quotes.
        lark_echo = NS(
            platform_meta=NS(name="lark", id="lark-prod"),
            message_obj=NS(
                type=NS(value="GroupMessage"),
                self_id="ou_bot_999",
                group_id="oc_group_1",
                sender=NS(user_id="ou_bot_999", nickname="Bot"),
                message=[],
                message_id="om_bot_1",
            ),
            session=NS(platform_id="lark-prod", session_id="oc_group_1"),
            unified_msg_origin="lark-prod:GroupMessage:oc_group_1",
            get_self_id=lambda: "ou_bot_999",
        )
        record_bot_self_sent_message_id(lark_echo, "om_bot_1", text="飞书回复")
        for lark_reply_sender in ("", "ou_bot_999", "cli_a1b2c3", "unknown"):
            with self.subTest(lark_reply_sender=lark_reply_sender):
                reply_comp = Reply(id="om_bot_1", sender_id=lark_reply_sender, chain=[])
                lark_quote = NS(
                    platform_meta=NS(name="lark", id="lark-prod"),
                    message_obj=NS(
                        type=NS(value="GroupMessage"),
                        self_id="ou_bot_999",
                        group_id="oc_group_1",
                        sender=NS(user_id="ou_admin_1", nickname="Admin"),
                        message=[reply_comp, Plain("继续说说")],
                        message_id="om_user_2",
                    ),
                    session=NS(platform_id="lark-prod", session_id="oc_group_1"),
                    unified_msg_origin="lark-prod:GroupMessage:oc_group_1",
                    get_self_id=lambda: "ou_bot_999",
                    get_messages=lambda rc=reply_comp: [rc, Plain("继续说说")],
                    is_at_or_wake_command=False,
                )
                self.assertTrue(is_bot_self_sent_message_id(lark_quote, "om_bot_1", account_id="lark-prod"))
                self.assertTrue(
                    is_group_event_explicitly_triggered(lark_quote, "lark-prod"),
                    f"Lark quote-reply with sender_id={lark_reply_sender!r} must trigger",
                )
        for other_sender in ("ou_other_user", "unknown"):
            with self.subTest(lark_unrecorded_other_sender=other_sender):
                other_reply = Reply(id="om_other_999", sender_id=other_sender, chain=[])
                lark_other_quote = NS(
                    platform_meta=NS(name="lark", id="lark-prod"),
                    message_obj=NS(
                        type=NS(value="GroupMessage"),
                        self_id="ou_bot_999",
                        group_id="oc_group_1",
                        sender=NS(user_id="ou_admin_1", nickname="Admin"),
                        message=[other_reply, Plain("引用别人")],
                        message_id="om_user_3",
                    ),
                    session=NS(platform_id="lark-prod", session_id="oc_group_1"),
                    unified_msg_origin="lark-prod:GroupMessage:oc_group_1",
                    get_self_id=lambda: "ou_bot_999",
                    get_messages=lambda rc=other_reply: [rc, Plain("引用别人")],
                    is_at_or_wake_command=False,
                )
                self.assertFalse(is_group_event_explicitly_triggered(lark_other_quote, "lark-prod"))
        onebot_other_quote = self._nonwl_event(
            group_id="50000125",
            sender="778307",
            event_id="ob-other-q1",
            text="引用别人",
            mentioned_bot=False,
            quoted_reply=Reply(id="ob_other_msg_1", sender_id="888888", chain=[]),
        )
        self.assertFalse(is_group_event_explicitly_triggered(onebot_other_quote, "100"))

        # 6. Ephemeral non-whitelisted group targets are rejected by group LLM & /陪伴群 control commands
        #    and by observe_context_reset.
        from astrbot_host.conversation_reset import SUCCESS_MARKER as RESET_SUCCESS_MARKER, observe_context_reset

        ev_cmd_llm = self._nonwl_event(group_id="50000126", sender="778308", event_id="cmd-llm-1", text="陪伴群 关闭LLM")
        ev_cmd_zt = self._nonwl_event(group_id="50000126", sender="778308", event_id="cmd-zt-1", text="/陪伴群 关闭")
        ephem_cmd = EphemeralGroupTarget("ephemeral-group-cmd", "qq-main", "100", "bot-a", "50000126")
        self.assertIsNone(await receive_group_llm_command(self.controller, ev_cmd_llm, target=ephem_cmd))
        self.assertIsNone(await receive_zero_token_command(self.controller, ev_cmd_zt, channel="group", target=ephem_cmd))
        ev_reset = self._nonwl_event(group_id="50000126", sender="778308", event_id="cmd-reset-1", text="/reset")
        ev_reset.set_extra(RESET_SUCCESS_MARKER, True)
        with patch.object(self.controller, "target_for_event", return_value=ephem_cmd):
            reset_res = await observe_context_reset(self.controller, ev_reset)
        self.assertTrue(reset_res.is_success)
        self.assertFalse(reset_res.unwrap().get("handled"))

        # 7. Non-OneBot voice anchor lookup aligns with canonical account_id (platform_meta.id != self_id).
        import time as _time
        from astrbot_host.core_reply import (
            _event_account_id_for_self_sent,
            lookup_recent_bot_self_sent_message_id,
        )
        lark_acct = _event_account_id_for_self_sent(lark_echo)
        self.assertEqual(lark_acct, "lark-prod")
        found_ev = lookup_recent_bot_self_sent_message_id(
            lark_echo,
            since_monotonic=_time.monotonic() - 10.0,
            expected_text="飞书回复",
            account_id=lark_acct,
        )
        found_sess = lookup_recent_bot_self_sent_message_id(
            "lark-prod:GroupMessage:oc_group_1",
            since_monotonic=_time.monotonic() - 10.0,
            expected_text="飞书回复",
            account_id=lark_acct,
        )
        self.assertEqual(found_ev, "om_bot_1")
        self.assertEqual(found_sess, "om_bot_1")

        # 8. Stale ephemeral turn release after a policy OFF -> ON toggle must NEVER evict a newer active turn.
        await self._set_group_access(
            app,
            non_whitelisted_policy="admin_full_companion",
            non_whitelisted_admin_scope="astrbot_admin_or_core",
        )
        ev_t1 = self._nonwl_event(group_id="50000127", sender="778309", event_id="toggle-t1", text="第一轮")
        await self.controller.observe_group_early(ev_t1)
        prep_t1 = dict((await self.controller.prepare_core_reply(ev_t1)).unwrap())
        ephem_tog = self.controller.target_for_event(ev_t1)
        self.assertTrue(self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_tog))
        # Toggle policy OFF -> clears active bridge state while prep_t1 cleanup hasn't run yet.
        await self._set_group_access(app, non_whitelisted_policy="off")
        self.assertFalse(self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_tog))
        # Toggle policy back ON -> Turn 2 acquires its own fresh lease token.
        await self._set_group_access(app, non_whitelisted_policy="admin_full_companion")
        ev_t2 = self._nonwl_event(group_id="50000127", sender="778309", event_id="toggle-t2", text="第二轮")
        await self.controller.observe_group_early(ev_t2)
        prep_t2 = dict((await self.controller.prepare_core_reply(ev_t2)).unwrap())
        self.assertTrue(self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_tog))
        # Turn 1's delayed cleanup is a no-op because its lease token was superseded.
        self.controller.session.release_ephemeral_turn_for_prepared(prep_t1)
        self.assertTrue(
            self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_tog),
            "stale turn release after policy toggle must not evict newer active turn",
        )
        self.controller.session.release_ephemeral_turn_for_prepared(prep_t2)
        self.assertFalse(self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_tog))

        # 9. Wire compaction disabled & 0 disk CAS writes on both admin_split_voice and admin_full_companion.
        import tempfile
        from astrbot.core.agent.tool import FunctionTool, ToolSet
        from astrbot_host.core_reply_tool_guard import mark_managed_turn
        from astrbot_host.core_reply_wire_projection import (
            READ_TOOL_RESULT_TOOL_NAME,
            WireCompactionRuntime,
            attach_core_reply_wire_compaction,
            project_wire_messages,
        )
        from astrbot_host.settings import parse_runtime_compaction_settings

        comp_cfg = parse_runtime_compaction_settings(
            {"runtime": {"tool_result_compaction_preset": "conservative_lossless"}},
            strict=False,
        )
        self.assertTrue(comp_cfg.tool_result.enabled)
        with tempfile.TemporaryDirectory() as cas_tmp:
            cas_dir = Path(cas_tmp) / "tool_result_cas"
            comp_rt = WireCompactionRuntime(cas_dir=cas_dir)
            for mode_name, is_lw in (("admin_split_voice", True), ("admin_full_companion", False)):
                await self._set_group_access(app, non_whitelisted_policy=mode_name)
                ev_comp = self._nonwl_event(
                    group_id="50000128" if is_lw else "50000129",
                    sender="778310",
                    event_id=f"comp-{mode_name}",
                    text="压缩隔离检查",
                )
                dec_comp, _ = await self.controller.resolve_group_capability_for_event(ev_comp)
                mark_managed_turn(ev_comp, channel="group", event_ref=f"ref-{mode_name}")
                ev_comp.set_extra(
                    CORE_REPLY_CONTEXT_EXTRA,
                    {
                        "prepared": {
                            "lightweight_presentation_only": is_lw,
                            "group_capability_decision": dec_comp,
                        }
                    },
                )
                native_tool = FunctionTool(
                    name="native_web_search",
                    description="search",
                    parameters={"type": "object", "properties": {}},
                )
                stale_reader = FunctionTool(
                    name=READ_TOOL_RESULT_TOOL_NAME,
                    description="read",
                    parameters={"type": "object", "properties": {}},
                )
                req_comp = NS(func_tool=ToolSet([native_tool, stale_reader]), conversation=None)
                attached = attach_core_reply_wire_compaction(
                    ev_comp, req_comp, config=comp_cfg, runtime=comp_rt,
                )
                self.assertFalse(attached, f"{mode_name} must not attach wire compaction")
                tool_names = [getattr(t, "name", "") for t in req_comp.func_tool.tools]
                self.assertNotIn(READ_TOOL_RESULT_TOOL_NAME, tool_names)
                self.assertIn("native_web_search", tool_names)
                big_msgs = [
                    {"role": "user", "content": "查一下"},
                    {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {"id": "call_1", "type": "function", "function": {"name": "native_web_search", "arguments": "{}"}}
                        ],
                    },
                    {"role": "tool", "tool_call_id": "call_1", "name": "native_web_search", "content": "X" * 8000},
                    {"role": "assistant", "content": "完成"},
                    {"role": "user", "content": "继续"},
                ]
                _, stats = project_wire_messages(
                    big_msgs,
                    event=ev_comp,
                    req=req_comp,
                    config=comp_cfg,
                    compaction_runtime=comp_rt,
                )
                self.assertEqual(stats.tool_results_condensed, 0)
            written_cas = list(cas_dir.rglob("*")) if cas_dir.exists() else []
            self.assertEqual(written_cas, [], f"non-whitelisted groups must write 0 CAS files, got {written_cas}")

    async def test_real_astrbot_pipeline_order_delivery_streaming_tail_and_post_prefetch_abort_cleanup(self):
        """Exercises real AstrBot pipeline ordering (on_agent_done -> RespondStage send -> after_message_sent), streaming with pending post-delivery task, suppressed/empty agent_done release, and post-prefetch abort / CancelledError cleanup."""
        import asyncio
        from astrbot.api.message_components import Plain
        from astrbot.core.message.message_event_result import (
            MessageChain,
            MessageEventResult,
            ResultContentType,
        )
        from astrbot_host.core_reply import restore_core_reply_event
        from astrbot_host.core_reply_tools import CoreReplyToolSession
        from companion_v2.conversation.native_turns import has_inflight_turn
        from companion_v2.foundation.refs import ScopeKind
        from tests.test_core_reply_reload_delivery_handover import _loaded_main_entry

        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()
        await self._set_group_access(app, non_whitelisted_policy="admin_full_companion")

        with _loaded_main_entry() as plugin_main:
            plugin_cls = next(
                v for v in vars(plugin_main).values()
                if isinstance(v, type) and hasattr(v, "observe_companion_core_agent_done")
            )
            plugin = object.__new__(plugin_cls)
            plugin.staging = self.controller
            plugin.context = NS(get_config=lambda _umo=None: {})
            plugin.config = {}
            plugin._core_reply_owner = None
            plugin._private_turn_lifecycle_tracker = None
            plugin._dsh_tasks = None
            plugin._core_followup_guard = None
            plugin._group_debounce = None
            plugin._recent_bare_image_cache_store = None
            plugin._observe_session = lambda _ev: None

            # 1. Real AstrBot non-streaming pipeline order:
            #    observe_group_early -> receive_companion_message -> prepare_companion_core_request
            #    -> observe_companion_core_agent_done -> guard_companion_core_delivery -> event.send -> after_message_sent.
            ev_ns = self._nonwl_event(group_id="50000130", sender="778401", event_id="pipe-ns-1", text="你好呀")
            await self.controller.observe_group_early(ev_ns)
            await plugin.receive_companion_message(ev_ns)
            ephem_ns = self.controller.target_for_event(ev_ns)
            self.assertTrue(self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_ns))

            req_ns = NS(system_prompt="base", prompt="你好呀", contexts=[], extra_user_content_parts=[], func_tool=None)
            await plugin.prepare_companion_core_request(ev_ns, req_ns)
            resp_ns = NS(role="assistant", completion_text="在呢，有什么事？", result_chain=None, tools_call_name=())
            await plugin.observe_companion_core_agent_done(ev_ns, NS(), resp_ns)
            # Crucially, ephemeral route MUST stay active after on_agent_done so RespondStage event.send succeeds!
            self.assertTrue(
                self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_ns),
                "on_agent_done with sendable text must NOT prematurely evict ephemeral turn before RespondStage",
            )
            result_ns = MessageEventResult(chain=[Plain("在呢，有什么事？")], result_content_type=ResultContentType.LLM_RESULT)
            ev_ns.set_result(result_ns)
            await plugin.guard_companion_core_delivery(ev_ns)
            await ev_ns.send(MessageChain(chain=[Plain("在呢，有什么事？")]))
            self.assertGreaterEqual(len(ev_ns.sent), 1, "non-streaming admin_full_companion delivery must succeed")
            await plugin.observe_companion_core_reply_sent(ev_ns)
            self.assertFalse(
                self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_ns),
                "after_message_sent must release ephemeral turn lease cleanly",
            )

            # 2. Streaming turn (AstrBot skips after_message_sent) with a pending _post_delivery_task:
            #    lease stays active until _post_delivery_task completes and can authorize_delivery(), then releases!
            ev_st = self._nonwl_event(group_id="50000131", sender="778402", event_id="pipe-st-1", text="流式测试")
            await self.controller.observe_group_early(ev_st)
            await plugin.receive_companion_message(ev_st)
            ephem_st = self.controller.target_for_event(ev_st)
            st_state = ev_st.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            tail_gate = asyncio.Event()
            tail_auth_ok = []

            async def _fake_tail():
                await tail_gate.wait()
                await st_state["_authorize_delivery"]()
                tail_auth_ok.append(True)

            tail_task = asyncio.create_task(_fake_tail())
            st_state["_post_delivery_task"] = tail_task
            # Simulate streaming end calling restore_core_reply_event (which triggers on_reply_end) without after_message_sent.
            restore_core_reply_event(ev_st)
            self.assertTrue(
                self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_st),
                "streaming finish must keep lease alive while _post_delivery_task is still running",
            )
            tail_gate.set()
            await tail_task
            await asyncio.sleep(0)
            self.assertEqual(tail_auth_ok, [True], "_post_delivery_task authorize_delivery must succeed")
            self.assertFalse(
                self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_st),
                "ephemeral lease must release immediately once _post_delivery_task finishes",
            )

            # 3. Suppressed turn AND empty non-sendable response in on_agent_done release lease immediately!
            for tag, setup_fn, resp_obj in (
                (
                    "suppressed",
                    lambda st: st.__setitem__("silent_suppressed", True),
                    NS(role="assistant", completion_text="被静默拦截", result_chain=None, tools_call_name=()),
                ),
                (
                    "empty",
                    lambda _st: None,
                    NS(role="assistant", completion_text="", result_chain=None, tools_call_name=()),
                ),
            ):
                ev_drop = self._nonwl_event(
                    group_id="50000132" if tag == "suppressed" else "50000133",
                    sender="778403",
                    event_id=f"pipe-drop-{tag}",
                    text="不回复测试",
                )
                await self.controller.observe_group_early(ev_drop)
                await plugin.receive_companion_message(ev_drop)
                ephem_drop = self.controller.target_for_event(ev_drop)
                setup_fn(ev_drop.get_extra(CORE_REPLY_CONTEXT_EXTRA))
                await plugin.observe_companion_core_agent_done(ev_drop, NS(), resp_obj)
                self.assertFalse(
                    self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_drop),
                    f"on_agent_done ({tag}) must release ephemeral lease immediately",
                )

            # 4. Post-prefetch steering abort AND CancelledError in prepare_companion_core_request
            #    must release ephemeral lease, inflight turn, reply_steering, and bridged enable_streaming!
            for group_id, kind in (
                ("50000134", "post_prefetch_steering"),
                ("50000135", "cancelled_before_prefetch"),
                ("50000136", "cancelled_after_prefetch"),
            ):
                ev_ab = self._nonwl_event(
                    group_id=group_id,
                    sender="778404",
                    event_id=f"pipe-ab-{kind}",
                    text="打断测试",
                )
                await self.controller.observe_group_early(ev_ab)
                await plugin.receive_companion_message(ev_ab)
                ephem_ab = self.controller.target_for_event(ev_ab)
                ab_state = ev_ab.get_extra(CORE_REPLY_CONTEXT_EXTRA)
                ab_prep = ab_state["prepared"]
                ab_ctx = ab_prep["context"]
                ab_state["_streaming_boundary"] = {"bridged": True, "previous_enable_streaming": None}
                ev_ab.set_extra("enable_streaming", True)
                req_ab = NS(system_prompt="base", prompt="打断测试", contexts=[], extra_user_content_parts=[], func_tool=None)

                # Media localization runs both before and after prefetch.
                calls = 0

                async def interrupt(*_args, **_kwargs):
                    nonlocal calls
                    calls += 1
                    if calls == 1 and kind != "cancelled_before_prefetch":
                        return
                    if kind == "post_prefetch_steering":
                        ab_state["_steering_aborted"] = True
                    else:
                        raise asyncio.CancelledError()

                with patch.object(plugin, "_localize_event_followup_images", side_effect=interrupt), \
                        patch.object(app.proactive, "record_foreground_prefix") as record_prefix:
                    if kind == "post_prefetch_steering":
                        await plugin.prepare_companion_core_request(ev_ab, req_ab)
                    else:
                        with self.assertRaises(asyncio.CancelledError):
                            await plugin.prepare_companion_core_request(ev_ab, req_ab)
                    self.assertEqual(calls, 1 if kind == "cancelled_before_prefetch" else 2)
                    record_prefix.assert_not_called()

                self.assertFalse(
                    self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_ab),
                    f"{kind}: ephemeral turn lease leaked",
                )
                self.assertFalse(has_inflight_turn(app.runtime, ab_ctx.key), f"{kind}: inflight turn leaked")
                self.assertFalse(
                    self.controller.session.reply_steering.has_active_turn(ab_ctx.scope.key),
                    f"{kind}: reply_steering turn leaked",
                )
                self.assertIsNone(ev_ab.get_extra("enable_streaming"), f"{kind}: enable_streaming not restored")

        # 5. CoreReplyToolSession._group_poke_allowed honors prepared["group_capability_decision"] even without event extra.
        dec_no_poke = resolve_group_capability_decision(
            GroupScopeInput(
                GroupRouteOrigin.UNMANAGED, True, True, True, False, True,
                NonWhitelistedGroupPolicy.ADMIN_FULL_COMPANION,
            )
        )
        sess_poke = object.__new__(CoreReplyToolSession)
        sess_poke.context = NS(scope=NS(kind=ScopeKind.GROUP))
        sess_poke.prepared = {"group_capability_decision": dec_no_poke}
        sess_poke.event = NS(get_extra=lambda _k, d=None: d)
        self.assertFalse(sess_poke._group_poke_allowed())

    async def test_controller_authorize_revocation_promotion_and_nonwl_isolation_guards(self):
        """Production controller.authorize_core_reply releases ephemeral leases immediately on
        CORE revocation, tool-call revocation, and mid-turn whitelist promotion; plus room_hint
        isolation and background research wakeup fallback UMO/wildcard guards.
        """
        from unittest.mock import MagicMock
        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        from astrbot_host.core_reply_tools import CoreReplyToolSession
        from astrbot_host.group_settings import GroupTarget
        from companion_v2.execution.models import TaskError
        from tests.test_core_reply_reload_delivery_handover import _loaded_main_entry

        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()
        await self._set_group_access(
            app,
            non_whitelisted_policy="admin_full_companion",
            non_whitelisted_admin_scope="astrbot_admin_or_core",
        )

        # 1. Single-turn mid-turn CORE revocation through production controller.authorize_core_reply
        #    (simulating mid-turn tool-call denial while the LLM loop continues before after_message_sent).
        ev_core = self._nonwl_event(
            group_id="50000141", sender="778501", event_id="ctrl-core-rev-1", text="帮我查下资料", role="member"
        )
        with patch("astrbot_host.group_scope_resolver.is_sender_core_subject", return_value=True):
            await self.controller.observe_group_early(ev_core)
            prep_core = (await self.controller.prepare_core_reply(ev_core)).unwrap()
            ephem_core = self.controller.target_for_event(ev_core)
        self.assertEqual(len(self.controller.session.bridge.groups._ephemeral_turn_tokens.get(ephem_core.route_key) or ()), 1)
        self.assertTrue(self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_core))

        # Revoke CORE mid-turn while global policy remains admin_full_companion; invoke tool-session authorize wrapper.
        async def _tool_auth(current):
            return await self.controller.authorize_core_reply(ev_core, ephem_core, current)

        tool_state = {"prepared": prep_core, "authorize": _tool_auth}
        ev_core.set_extra(CORE_REPLY_CONTEXT_EXTRA, tool_state)
        tool_sess = CoreReplyToolSession(ev_core, tool_state, app)
        offered_actions = [item.spec.action for item in tool_sess.catalog()]
        self.assertTrue(offered_actions, "ephemeral full-companion turn should expose read-only catalog actions")
        with patch("astrbot_host.group_scope_resolver.is_sender_core_subject", return_value=False):
            raw_tool_res = await tool_sess.call(
                offered_actions[0],
                NS(context=NS(event=ev_core)),
                {},
            )
        tool_res = json.loads(raw_tool_res) if isinstance(raw_tool_res, str) else raw_tool_res
        self.assertFalse(tool_res.get("ok"))
        self.assertEqual(len(self.controller.session.bridge.groups._ephemeral_turn_tokens.get(ephem_core.route_key) or ()), 0)
        self.assertFalse(self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_core))
        self.assertIsNone(
            self.controller.session.bridge.groups.target_for_route(
                ephem_core.platform_id, ephem_core.account_id, ephem_core.group_id
            )
        )
        with self.assertRaises(TaskError) as core_err:
            self.controller.session.authority.group_delivery.validate_target(ephem_core)
        self.assertEqual(core_err.exception.code, "host_group_target_required")

        # 2. Mid-turn whitelist promotion: both explicit requested_target (host_target_mismatch)
        #    and omitted requested_target (core_reply_target_changed) release the stale ephemeral lease.
        for idx, pass_requested_target in enumerate((True, False)):
            gid = f"5000014{2 + idx}"
            ev_promo = self._nonwl_event(
                group_id=gid, sender="778502", event_id=f"ctrl-promo-{idx}", text="晋升测试", role="admin"
            )
            await self.controller.observe_group_early(ev_promo)
            prep_promo = (await self.controller.prepare_core_reply(ev_promo)).unwrap()
            ephem_promo = self.controller.target_for_event(ev_promo)
            self.assertTrue(self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_promo))

            promoted_target = GroupTarget(
                target_id=f"group-promoted-{idx}",
                platform_id=ephem_promo.platform_id,
                account_id=ephem_promo.account_id,
                bot_id=ephem_promo.bot_id,
                group_id=ephem_promo.group_id,
                ephemeral=False,
            )
            with patch.object(self.controller, "target_for_event", return_value=promoted_target):
                if pass_requested_target:
                    promo_res = await self.controller.authorize_core_reply(ev_promo, ephem_promo, prep_promo)
                    self.assertFalse(promo_res.is_success)
                    self.assertEqual(promo_res.failure.code, "host_target_mismatch")
                else:
                    promo_res = await self.controller.authorize_core_reply(ev_promo, prep_promo)
                    self.assertFalse(promo_res.is_success)
                    self.assertEqual(promo_res.failure.code, "core_reply_target_changed")

            self.assertEqual(
                len(self.controller.session.bridge.groups._ephemeral_turn_tokens.get(ephem_promo.route_key) or ()),
                0,
            )
            self.assertFalse(self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_promo))

        # 3. Non-whitelisted admin_full_companion trailing_meta.room_hint must NOT dispatch room hints
        #    or emit role.state_changed onto extension_bus.
        ev_room = self._nonwl_event(
            group_id="50000144", sender="778503", event_id="ctrl-room-1", text="你在哪呢", role="admin"
        )
        await self.controller.observe_group_early(ev_room)
        prep_room = (await self.controller.prepare_core_reply(ev_room)).unwrap()
        ev_room.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prep_room})
        resp_room = NS(
            role="assistant",
            is_chunk=False,
            completion_text='在书房看书呢<pc_meta>{"room_hint":{"room":"书房","mood":"安静"}}</pc_meta>',
            result_chain=NS(chain=[]),
            tools_call_name=(),
        )
        fake_bus = NS(
            events=NS(has_subscribers=lambda _name: True),
            emit_event_nowait=MagicMock(),
        )
        with _loaded_main_entry() as plugin_main:
            plugin_cls = next(
                v for v in vars(plugin_main).values()
                if isinstance(v, type) and hasattr(v, "observe_companion_model_session")
            )
            plugin = object.__new__(plugin_cls)
            plugin.staging = self.controller
            plugin.context = self.controller.context
            plugin.config = {}
            plugin._dsh_tasks = None
            plugin._private_turn_lifecycle_tracker = None
            with (
                patch("astrbot_host.external_ownership.dispatch_room_hint") as mock_dispatch_room,
                patch("astrbot_host.extension_bus.extension_bus_for", return_value=fake_bus),
            ):
                await plugin.observe_companion_model_session(ev_room, resp_room)
            mock_dispatch_room.assert_not_called()
            fake_bus.emit_event_nowait.assert_not_called()
        self.controller.session.release_ephemeral_turn_for_prepared(prep_room)

        # 4. Background research wakeup fallback UMO parsing preserves opaque underscored QQ Official
        #    group openids, matches wildcard group_id="*", and still extracts numeric sender_group.
        from companion_v2.execution.background_research import ResearchScopeEnvelope

        def _make_partial_group_scope(origin: str, window_key: str) -> ResearchScopeEnvelope:
            env = ResearchScopeEnvelope(
                installation_id=app.runtime.installation_id,
                role_id="bot-a",
                scope_kind="group",
                platform="",
                account_id="",
                bot_id="bot-a",
                native_scope_id="placeholder",
                window_key=window_key,
                requester_id="u1",
                unified_msg_origin=origin,
            )
            object.__setattr__(env, "native_scope_id", "")
            return env

        orig_ctx = self.controller.session.bridge.context
        orig_settings = self.controller.session.settings
        fake_host_ctx = NS(
            llm_generate=AsyncMock(return_value=NS(completion_text="")),
            send_message=AsyncMock(return_value=True),
            get_using_provider=lambda _o: None,
        )
        try:
            self.controller.session.bridge.context = fake_host_ctx
            # Opaque openid "OPENID_ALPHA_99" must NOT falsely match configured group_id="99".
            t_only_99 = GroupTarget(
                target_id="group-99", platform_id="qq_off", account_id="bot-off",
                bot_id="bot-a", group_id="99", ephemeral=False,
            )
            self.controller.session.settings = NS(group_targets=(t_only_99,))
            scope_opaque = _make_partial_group_scope(
                "qq_off:GroupMessage:OPENID_ALPHA_99",
                "group:OPENID_ALPHA_99",
            )
            res_opaque_blocked = await self.controller.session._handle_background_research_wakeup(
                NS(task_id="bg-opaque-1", cancelled=False, wakeup_envelope="done", scope=scope_opaque)
            )
            self.assertEqual(res_opaque_blocked.get("mode"), "suppressed_unconfigured_group")

            # Wildcard group_id="*" allows the same opaque group openid past the unconfigured guard.
            t_wildcard = GroupTarget(
                target_id="group-wild", platform_id="qq_off", account_id="bot-off",
                bot_id="bot-a", group_id="*", ephemeral=False,
            )
            self.controller.session.settings = NS(group_targets=(t_wildcard,))
            res_wildcard = await self.controller.session._handle_background_research_wakeup(
                NS(task_id="bg-opaque-2", cancelled=False, wakeup_envelope="done", scope=scope_opaque)
            )
            self.assertNotEqual(res_wildcard.get("mode"), "suppressed_unconfigured_group")

            # Numeric OneBot sender_group "778001_50000002" extracts group_id="50000002".
            t_onebot = GroupTarget(
                target_id="group-50000002", platform_id="qq-main", account_id="100",
                bot_id="bot-a", group_id="50000002", ephemeral=False,
            )
            self.controller.session.settings = NS(group_targets=(t_onebot,))
            scope_onebot = _make_partial_group_scope(
                "qq-main:GroupMessage:778001_50000002",
                "group:50000002",
            )
            res_onebot = await self.controller.session._handle_background_research_wakeup(
                NS(task_id="bg-onebot-1", cancelled=False, wakeup_envelope="done", scope=scope_onebot)
            )
            self.assertNotEqual(res_onebot.get("mode"), "suppressed_unconfigured_group")
        finally:
            self.controller.session.bridge.context = orig_ctx
            self.controller.session.settings = orig_settings

    async def test_lark_e2e_client_matching_whitelisted_and_admin_full_companion_plus_voice_gate_engine(self):
        """End-to-end Lark group lifecycle (ws_client vs lark_api) for both whitelisted and
        admin_full_companion turns with real Lark Reply.sender_id values, offline None-client
        rejection, and voice_gate_engine propagation in admin_split_voice.
        """
        from astrbot_host.core_reply import record_bot_self_sent_message_id
        from companion_v2.configuration.models import ConfigLayer, ConfigTarget
        from companion_v2.foundation.refs import SubjectKind, SubjectRef
        from tests.native_adapter_support import FakeEvent, FakePlatform

        lark_plat = FakePlatform("lark-main")
        lark_plat.metadata.name = "lark"
        lark_plat.lark_api = object()
        self.native.platforms["lark-main"] = lark_plat
        self.native.selections["lark-main"] = "original"
        self.native.conversations["lark-main"] = "conversation-lark"
        self.window_personas["lark-main:FriendMessage:ou_user_1"] = "original"
        self.window_personas["lark-main:GroupMessage:oc_wl_1"] = "original"

        cfg = multi_config(
            delivery_mode="onebot_private",
            targets=[
                dict(target_id="first", platform_id="qq-main", account_id="100", bot_id="bot-a", participant_id="200"),
                dict(target_id="lark-priv", platform_id="lark-main", account_id="lark-main", bot_id="bot-b", participant_id="ou_user_1"),
            ],
            group_targets=[
                dict(target_id="wl-group-1", platform_id="qq-main", account_id="100", bot_id="bot-a", group_id="50000001"),
                dict(target_id="lark-wl", platform_id="lark-main", account_id="lark-main", bot_id="bot-b", group_id="oc_wl_1"),
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()
        await self._set_group_access(
            app,
            non_whitelisted_policy="admin_full_companion",
            non_whitelisted_admin_scope="astrbot_admin_or_core",
        )

        def _make_lark_group_event(
            *,
            group_id: str,
            sender: str = "ou_admin_1",
            event_id: str = "om_1",
            text: str = "飞书消息",
            role: str = "admin",
            mentioned_bot: bool = False,
            quoted_reply: Reply | None = None,
            bot_client=None,
        ):
            ev = FakeEvent(NS(platform=lark_plat), event_id=event_id, sender=sender, text=text)
            ev.bot = lark_plat.lark_api if bot_client is None else bot_client
            ev.platform_meta = lark_plat.meta()
            ev.role = role
            ev.is_at_or_wake_command = bool(mentioned_bot)
            parts = []
            if quoted_reply is not None:
                parts.append(quoted_reply)
            if mentioned_bot:
                parts.append(At(qq="ou_bot_999", name="Bot"))
            parts.append(Plain(text))
            ev.message_obj = NS(
                type=NS(value="GroupMessage"),
                self_id="ou_bot_999",
                group_id=group_id,
                session_id=group_id,
                message_id=event_id,
                sender=NS(user_id=sender, nickname="飞书用户"),
                message=parts,
                raw_message=NS(chat_type="group", message_id=event_id),
                message_str=text,
            )
            ev.message_str = text
            ev.session = NS(
                platform_id="lark-main",
                platform_name="lark-main",
                session_id=group_id,
                message_type=NS(value="GroupMessage"),
            )
            ev.unified_msg_origin = f"lark-main:GroupMessage:{group_id}"
            ev.created_at = self.clock.now().timestamp()
            ev.get_self_id = lambda: "ou_bot_999"
            ev.get_group_id = lambda: group_id
            ev.get_sender_id = lambda: sender
            ev.get_messages = lambda p=parts: list(p)
            ev.is_admin = lambda r=role: r == "admin"
            self.window_personas[ev.unified_msg_origin] = "original"
            return ev

        # 1. Whitelisted Lark group: observe_group_early -> target_for_event -> claims -> capture_text_only all succeed!
        wl_ev = _make_lark_group_event(group_id="oc_wl_1", event_id="om_wl_1", text="你好", mentioned_bot=True)
        wl_early = await self.controller.observe_group_early(wl_ev)
        self.assertTrue(wl_early.is_success, wl_early.failure)
        wl_target = self.controller.target_for_event(wl_ev, connected=True)
        self.assertIsNotNone(wl_target)
        self.assertEqual(wl_target.target_id, "lark-wl")
        self.assertIsNotNone(self.controller.target_for_event(wl_ev, connected=False))
        self.assertTrue(self.controller.claims(wl_ev))
        wl_cap = await self.controller.session.bridge.groups.capture_text_only(wl_ev)
        self.assertTrue(wl_cap.is_success, wl_cap.failure)

        # Wrong client on Lark group event fails closed with host_client_mismatch.
        bad_client_ev = _make_lark_group_event(
            group_id="oc_wl_1", event_id="om_wl_bad", text="伪造", mentioned_bot=True, bot_client=object()
        )
        self.assertIsNone(self.controller.target_for_event(bad_client_ev, connected=False))
        bad_cap = await self.controller.session.bridge.groups.capture_text_only(bad_client_ev)
        self.assertFalse(bad_cap.is_success)
        self.assertEqual(bad_cap.failure.code, "host_client_mismatch")

        # Offline None-client adapter must NOT pass target_for_event(..., connected=False) via None is None!
        orig_ws = lark_plat.client
        try:
            lark_plat.client = None
            offline_ev = _make_lark_group_event(group_id="oc_wl_1", event_id="om_wl_off", text="离线")
            offline_ev.bot = None
            self.assertIsNone(self.controller.target_for_event(offline_ev, connected=False))
        finally:
            lark_plat.client = orig_ws

        # 2. Non-whitelisted Lark admin_full_companion triggered by real Lark Reply(sender_id="cli_a1b2c3")
        #    walks observe_group_early -> target_for_event -> claims -> prepare_core_reply -> authorize_core_reply!
        lark_echo = _make_lark_group_event(group_id="oc_nonwl_1", sender="ou_bot_999", event_id="om_bot_lark_1", text="上条回复")
        record_bot_self_sent_message_id(lark_echo, "om_bot_lark_1", text="上条回复")
        nonwl_ev = _make_lark_group_event(
            group_id="oc_nonwl_1",
            sender="ou_admin_1",
            event_id="om_nonwl_1",
            text="接着聊",
            role="admin",
            mentioned_bot=False,
            quoted_reply=Reply(id="om_bot_lark_1", sender_id="cli_a1b2c3", chain=[]),
        )
        nonwl_early = await self.controller.observe_group_early(nonwl_ev)
        self.assertTrue(nonwl_early.is_success, nonwl_early.failure)
        nonwl_cand = await self.controller.group_reply_candidate(nonwl_ev)
        self.assertTrue(nonwl_cand.is_success, nonwl_cand.failure)
        early_data = nonwl_cand.unwrap()
        self.assertTrue(early_data.get("admitted"), early_data)
        self.assertEqual(early_data.get("reason"), "quoted_reply")
        self.assertTrue(early_data["trigger_facts"]["quoted_bot"])
        self.assertFalse(early_data["trigger_facts"]["quoted_other"])

        ephem_lark = self.controller.target_for_event(nonwl_ev)
        self.assertIsNotNone(ephem_lark)
        self.assertTrue(ephem_lark.ephemeral)
        self.assertTrue(self.controller.claims(nonwl_ev))
        prep_lark_res = await self.controller.prepare_core_reply(nonwl_ev)
        self.assertTrue(prep_lark_res.is_success, prep_lark_res.failure)
        prep_lark = prep_lark_res.unwrap()
        auth_lark = await self.controller.authorize_core_reply(nonwl_ev, ephem_lark, prep_lark)
        self.assertTrue(auth_lark.is_success, auth_lark.failure)
        self.controller.session.release_ephemeral_turn_for_prepared(prep_lark)

        # 3. admin_split_voice propagates custom role voice_gate_engine into lw_prepared.
        role_target = ConfigTarget(
            app.runtime.installation_id,
            ConfigLayer.ROLE,
            SubjectRef(app.runtime.installation_id, SubjectKind.BOT, "role-a"),
            bot_id="bot-a",
        )
        reply_defs = app.configuration.registry.group(REPLY_GROUP)
        reply_owner = app.configuration._owners[reply_defs[0].owner_id]
        reply_snap = reply_owner.read(role_target, reply_defs)
        reply_owner.write(
            role_target,
            reply_defs,
            changes={f"{REPLY_GROUP}.voice_gate_engine": "rules_only"},
            reset=(),
            expected_revision=reply_snap.revision,
            observed_at=self.clock.now(),
        )
        await self._set_group_access(app, non_whitelisted_policy="admin_split_voice")
        sv_ev = self._nonwl_event(group_id="50000149", sender="778509", event_id="sv-gate-1", text="语音门控测试")
        sv_dec, sv_target = await self.controller.resolve_group_capability_for_event(sv_ev)
        self.assertTrue(sv_dec.lightweight_presentation_only)
        lw_res = await self.controller.session.prepare_lightweight_group_presentation(
            sv_ev, sv_target, decision=sv_dec
        )
        self.assertTrue(lw_res.is_success, lw_res.failure)
        self.assertEqual(lw_res.unwrap().get("voice_gate_engine"), "rules_only")

    async def test_mid_stream_agent_done_lease_survival_and_per_turn_token_fencing(self):
        """Real AstrBot streaming pipeline (send_streaming -> send_managed_core_stream with
        on_agent_done firing mid-stream with empty completion_text & suppressed mid-stream),
        plus strictly token-scoped concurrent ephemeral turn authorization fencing.
        """
        import asyncio
        from astrbot.core.message.message_event_result import (
            MessageChain,
            MessageEventResult,
            ResultContentType,
        )
        from tests.test_core_reply_reload_delivery_handover import _loaded_main_entry

        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()
        await self._set_group_access(app, non_whitelisted_policy="admin_full_companion")

        with _loaded_main_entry() as plugin_main:
            plugin_cls = next(
                v for v in vars(plugin_main).values()
                if isinstance(v, type) and hasattr(v, "observe_companion_core_agent_done")
            )
            plugin = object.__new__(plugin_cls)
            plugin.staging = self.controller
            plugin.context = NS(get_config=lambda _umo=None: {})
            plugin.config = {}
            plugin._core_reply_owner = None
            plugin._private_turn_lifecycle_tracker = None
            plugin._dsh_tasks = None
            plugin._core_followup_guard = None
            plugin._group_debounce = None
            plugin._recent_bare_image_cache_store = None
            plugin._observe_session = lambda _ev: None

            # 1. Real streaming pipeline: on_agent_done fires mid-stream inside send_managed_core_stream
            #    with an empty completion_text (e.g. tag-stripped final_llm_resp) while buffered text
            #    and a deferred _post_delivery_task are still pending -> must NOT evict lease mid-stream!
            ev_st = self._nonwl_event(
                group_id="50000151", sender="778601", event_id="stream-done-1", text="流式测试"
            )
            sent_texts: list[str] = []

            async def _orig_send(msg):
                chain = getattr(msg, "chain", ()) or ()
                sent_texts.append("".join(getattr(p, "text", "") for p in chain if hasattr(p, "text")))

            async def _orig_send_streaming(gen, use_fallback=False):
                async for item in gen:
                    await ev_st.send(item)

            ev_st.send = _orig_send
            ev_st.send_streaming = _orig_send_streaming
            ev_st.get_result = lambda: MessageEventResult(
                result_content_type=ResultContentType.STREAMING_RESULT
            )
            await self.controller.observe_group_early(ev_st)
            await plugin.receive_companion_message(ev_st)
            ephem_st = self.controller.target_for_event(ev_st)
            st_state = ev_st.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            st_prep = st_state["prepared"]
            st_tok = st_prep["_ephemeral_turn_token"]
            req_st = NS(system_prompt="base", prompt="流式测试", contexts=[], extra_user_content_parts=[], func_tool=None)
            await plugin.prepare_companion_core_request(ev_st, req_st)

            tail_gate = asyncio.Event()
            tail_auth_results: list = []

            async def _deferred_tail():
                await tail_gate.wait()
                tail_auth_results.append(
                    await self.controller.authorize_core_reply(ev_st, ephem_st, st_prep)
                )

            tail_task_holder: list[asyncio.Task] = []

            async def _stream_gen():
                # Yield a buffered text chunk (held until finish/flush) and fire on_agent_done mid-stream.
                yield MessageEventResult(
                    chain=[Plain("好呀，我先帮你记着")],
                    result_content_type=ResultContentType.STREAMING_RESULT,
                )
                self.assertTrue(st_state.get("_presence_stream_active"))
                await plugin.observe_companion_core_agent_done(
                    ev_st,
                    NS(context=NS(event=ev_st)),
                    NS(role="assistant", completion_text="", result_chain=None, tools_call_name=()),
                )
                # Mid-stream on_agent_done MUST keep ephemeral lease alive for buffered tail & deferred media!
                self.assertTrue(
                    self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_st, token=st_tok),
                    "mid-stream on_agent_done must not evict active ephemeral lease",
                )
                self.assertFalse(bool(st_prep.get("_ephemeral_turn_released")))
                tail_task = asyncio.create_task(_deferred_tail())
                st_state["_post_delivery_task"] = tail_task
                tail_task_holder.append(tail_task)

            await ev_st.send_streaming(_stream_gen())
            # Buffered text flushed through guarded_send + authorize_core_reply with zero host_target_unavailable!
            self.assertTrue(
                any("好呀，我先帮你记着" in t for t in sent_texts),
                f"expected buffered streaming text to flush, got {sent_texts}",
            )
            # Deferred _post_delivery_task is still running -> lease stays active until it finishes.
            self.assertFalse(bool(st_state.get("_presence_stream_active")))
            self.assertTrue(
                self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_st, token=st_tok)
            )
            tail_gate.set()
            await tail_task_holder[0]
            await asyncio.sleep(0)
            self.assertEqual(len(tail_auth_results), 1)
            self.assertTrue(tail_auth_results[0].is_success, tail_auth_results[0].failure)
            self.assertTrue(bool(st_prep.get("_ephemeral_turn_released")))
            self.assertFalse(
                self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_st, token=st_tok)
            )

            # 2. Suppressed mid-stream on_agent_done must NOT tear down event.send wrapper while stream owns it.
            ev_sup = self._nonwl_event(
                group_id="50000153", sender="778602", event_id="stream-sup-1", text="中途打断"
            )
            await self.controller.observe_group_early(ev_sup)
            await plugin.receive_companion_message(ev_sup)
            sup_ephem = self.controller.target_for_event(ev_sup)
            sup_state = ev_sup.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            sup_prep = sup_state["prepared"]
            sup_tok = sup_prep["_ephemeral_turn_token"]
            wrapped_send_before = ev_sup.send
            sup_state["_presence_stream_active"] = True
            sup_state["recall_aborted"] = True
            await plugin.observe_companion_core_agent_done(
                ev_sup,
                NS(context=NS(event=ev_sup)),
                NS(role="assistant", completion_text="不应该发", result_chain=None, tools_call_name=()),
            )
            self.assertIs(ev_sup.send, wrapped_send_before)
            self.assertTrue(
                self.controller.session.bridge.groups.has_active_ephemeral_turn(sup_ephem, token=sup_tok)
            )
            # Once guarded_streaming clears _presence_stream_active in finally, release proceeds cleanly.
            sup_state["_presence_stream_active"] = False
            plugin._release_ephemeral_turn_when_delivery_done(ev_sup, sup_prep)
            self.assertFalse(
                self.controller.session.bridge.groups.has_active_ephemeral_turn(sup_ephem, token=sup_tok)
            )

        # 3. Concurrent two-turn per-turn token fencing: releasing Turn 1 while Turn 2 remains active
        #    on the SAME non-whitelisted group must immediately fail Turn 1's authorize_core_reply
        #    with host_group_target_required while keeping Turn 2 authorized!
        ev_t1 = self._nonwl_event(group_id="50000152", sender="778603", event_id="conc-tok-1", text="回合一")
        ev_t2 = self._nonwl_event(group_id="50000152", sender="778604", event_id="conc-tok-2", text="回合二")
        await self.controller.observe_group_early(ev_t1)
        await self.controller.observe_group_early(ev_t2)
        prep_t1 = (await self.controller.prepare_core_reply(ev_t1)).unwrap()
        prep_t2 = (await self.controller.prepare_core_reply(ev_t2)).unwrap()
        ephem_t1 = self.controller.target_for_event(ev_t1)
        ephem_t2 = self.controller.target_for_event(ev_t2)
        tok1 = prep_t1["_ephemeral_turn_token"]
        tok2 = prep_t2["_ephemeral_turn_token"]
        self.assertNotEqual(tok1, tok2)
        self.assertTrue(self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_t1, token=tok1))
        self.assertTrue(self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_t2, token=tok2))
        self.assertFalse(self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_t1, token="bogus-token"))

        # Release Turn 1 while Turn 2 stays active on the same route_key!
        self.controller.session.release_ephemeral_turn_for_prepared(prep_t1)
        self.assertFalse(self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_t1, token=tok1))
        self.assertTrue(self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_t2, token=tok2))

        auth_t1 = await self.controller.authorize_core_reply(ev_t1, ephem_t1, prep_t1)
        self.assertFalse(auth_t1.is_success)
        self.assertEqual(auth_t1.failure.code, "host_group_target_required")

        auth_t2 = await self.controller.authorize_core_reply(ev_t2, ephem_t2, prep_t2)
        self.assertTrue(auth_t2.is_success, auth_t2.failure)

        # Release Turn 2 -> route closes completely and late Turn 2 re-auth also returns host_group_target_required.
        self.controller.session.release_ephemeral_turn_for_prepared(prep_t2)
        self.assertFalse(self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_t2))
        auth_t2_late = await self.controller.authorize_core_reply(ev_t2, ephem_t2, prep_t2)
        self.assertFalse(auth_t2_late.is_success)
        self.assertEqual(auth_t2_late.failure.code, "host_group_target_required")

    async def test_streaming_denial_error_recall_lease_release_and_preadmission_whitelist_promotion(self):
        """Real ev.send_streaming(...) lease release on streaming denial (message_withdrawn),
        platform send error, and mid-stream recall (finish_core_reply_presence force=True);
        plus pre-admission whitelist promotion for admin_split_voice & admin_full_companion,
        sensitive-action blocking, _addressed_group_turn admin_bypass, and t2i_segmentation_mode.
        """
        from dataclasses import replace as dc_replace
        from astrbot.core.message.message_event_result import (
            MessageEventResult,
            ResultContentType,
        )
        from astrbot_host.core_reply import finish_core_reply_presence
        from astrbot_host.core_reply_tools import (
            CoreReplyToolSession,
            _EPHEMERAL_DISALLOWED_GROUP_ACTIONS,
        )
        from companion_v2.capabilities.privacy import GROUP_SENSITIVE_ACTIONS
        from companion_v2.execution.models import Outcome
        from companion_v2.foundation.refs import ScopeKind
        from tests.test_core_reply_reload_delivery_handover import _loaded_main_entry

        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()
        await self._set_group_access(app, non_whitelisted_policy="admin_full_companion")

        with _loaded_main_entry() as plugin_main:
            plugin_cls = next(
                v for v in vars(plugin_main).values()
                if isinstance(v, type) and hasattr(v, "receive_companion_message")
            )
            plugin = object.__new__(plugin_cls)
            plugin.staging = self.controller
            plugin.context = NS(get_config=lambda _umo=None: {})
            plugin.config = {}
            plugin._core_reply_owner = None
            plugin._private_turn_lifecycle_tracker = None
            plugin._dsh_tasks = None
            plugin._core_followup_guard = None
            plugin._group_debounce = None
            plugin._recent_bare_image_cache_store = None
            plugin._observe_session = lambda _ev: None

            # 1. Real ev.send_streaming(...) MUST release ephemeral turn token with ZERO manual cleanup on:
            #    (a) mid-stream silent denial (message_withdrawn),
            #    (b) mid-stream platform send RuntimeError, and
            #    (c) mid-stream recall calling finish_core_reply_presence(ev, force=True).
            for idx, mode in enumerate(("message_withdrawn", "send_error", "mid_stream_recall")):
                with self.subTest(streaming_abort_mode=mode):
                    ev_s = self._nonwl_event(
                        group_id=f"5000016{idx}",
                        sender="778701",
                        event_id=f"st-abort-{mode}",
                        text="流式异常释放",
                    )

                    async def _orig_send(msg, _mode=mode):
                        if _mode == "send_error":
                            raise RuntimeError("platform send timeout")

                    async def _orig_send_streaming(gen, use_fallback=False, _ev=ev_s):
                        async for item in gen:
                            await _ev.send(item)

                    ev_s.send = _orig_send
                    ev_s.send_streaming = _orig_send_streaming
                    ev_s.get_result = lambda: MessageEventResult(
                        result_content_type=ResultContentType.STREAMING_RESULT
                    )
                    await self.controller.observe_group_early(ev_s)
                    await plugin.receive_companion_message(ev_s)
                    ephem_s = self.controller.target_for_event(ev_s)
                    st_s = ev_s.get_extra(CORE_REPLY_CONTEXT_EXTRA)
                    prep_s = st_s["prepared"]
                    tok_s = prep_s["_ephemeral_turn_token"]
                    req_s = NS(system_prompt="base", prompt="流式异常释放", contexts=[], extra_user_content_parts=[], func_tool=None)
                    await plugin.prepare_companion_core_request(ev_s, req_s)
                    self.assertTrue(
                        self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_s, token=tok_s)
                    )

                    async def _gen(_mode=mode, _ev=ev_s):
                        yield MessageEventResult(
                            chain=[Plain("准备发送")],
                            result_content_type=ResultContentType.STREAMING_RESULT,
                        )
                        if _mode == "mid_stream_recall":
                            finish_core_reply_presence(_ev, force=True)

                    if mode == "message_withdrawn":
                        with patch.object(
                            self.controller,
                            "authorize_core_reply",
                            new=AsyncMock(return_value=Outcome.failed("message_withdrawn", "recalled")),
                        ):
                            await ev_s.send_streaming(_gen())
                    elif mode == "send_error":
                        with self.assertRaises(RuntimeError):
                            await ev_s.send_streaming(_gen())
                    else:
                        await ev_s.send_streaming(_gen())

                    self.assertFalse(bool(st_s.get("_presence_stream_active")))
                    self.assertTrue(bool(prep_s.get("_ephemeral_turn_released")))
                    self.assertFalse(
                        self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_s, token=tok_s),
                        f"{mode}: ephemeral turn token leaked after send_streaming exit",
                    )
                    self.assertNotIn(
                        ephem_s.route_key,
                        self.controller.session.bridge.groups._ephemeral_turn_tokens,
                        f"{mode}: route_key left behind in _ephemeral_turn_tokens",
                    )

            # 2. Pre-admission whitelist promotion between observe_group_early and receive_companion_message
            #    cleanly promotes BOTH admin_split_voice and admin_full_companion to full whitelisted turns,
            #    while post-admission promotion stays fail-closed.
            orig_settings = self.controller.settings
            orig_sess_settings = self.controller.session.settings
            orig_bridge_settings = self.controller.session.bridge.groups.settings
            try:
                for idx, policy_name in enumerate(("admin_split_voice", "admin_full_companion")):
                    with self.subTest(preadmission_promo=policy_name):
                        await self._set_group_access(app, non_whitelisted_policy=policy_name)
                        gid = f"5000017{idx}"
                        ev_p = self._nonwl_event(
                            group_id=gid, sender="778702", event_id=f"pre-promo-{idx}", text="晋升白名单测试"
                        )
                        if policy_name == "admin_split_voice":
                            dec_before, tgt_before = await self.controller.resolve_group_capability_for_event(ev_p)
                            self.assertTrue(dec_before.is_admin_bypass)
                            self.assertTrue(dec_before.lightweight_presentation_only)
                            self.assertTrue(tgt_before.ephemeral)
                        else:
                            early_p = await self.controller.observe_group_early(ev_p)
                            self.assertTrue(early_p.is_success, early_p.failure)
                            self.assertTrue(get_frozen_group_decision(ev_p).is_admin_bypass)

                        # Promote group into settings.group_targets BEFORE receive_companion_message!
                        promoted_gt = GroupTarget(f"wl-promoted-{idx}", "qq-main", "100", "bot-a", gid, ephemeral=False)
                        new_settings = dc_replace(
                            orig_settings,
                            group_targets=(*orig_settings.group_targets, promoted_gt),
                        )
                        self.controller.settings = new_settings
                        self.controller.session.settings = new_settings
                        self.controller.session.bridge.groups.settings = new_settings

                        dec_after, tgt_after = await self.controller.resolve_group_capability_for_event(ev_p)
                        self.assertEqual(dec_after.origin, GroupRouteOrigin.EXPLICIT)
                        self.assertFalse(dec_after.is_admin_bypass)
                        self.assertFalse(dec_after.lightweight_presentation_only)
                        self.assertTrue(dec_after.persist_in_group_directory)
                        self.assertEqual(tgt_after.target_id, promoted_gt.target_id)
                        self.assertFalse(tgt_after.ephemeral)

                        await plugin.receive_companion_message(ev_p)
                        st_p = ev_p.get_extra(CORE_REPLY_CONTEXT_EXTRA)
                        self.assertIsInstance(st_p, dict)
                        prep_p = st_p["prepared"]
                        self.assertFalse(bool(prep_p.get("lightweight_presentation_only")))
                        self.assertEqual(prep_p.get("target_id"), promoted_gt.target_id)
                        self.assertEqual(prep_p["group_capability_decision"].origin, GroupRouteOrigin.EXPLICIT)
                        self.assertTrue(prep_p["group_capability_decision"].persist_in_group_directory)

                # Verify t2i_segmentation_mode parity on admin_split_voice AND post-admission
                # admin_full_companion promotion stays fail-closed as host_target_mismatch.
                self.controller.settings = orig_settings
                self.controller.session.settings = orig_sess_settings
                self.controller.session.bridge.groups.settings = orig_bridge_settings
                await self._set_group_access(app, non_whitelisted_policy="admin_split_voice")
                ev_sv_t2i = self._nonwl_event(
                    group_id="50000178", sender="778703", event_id="sv-t2i-parity", text="分段模式测试"
                )
                await plugin.receive_companion_message(ev_sv_t2i)
                st_sv_t2i = ev_sv_t2i.get_extra(CORE_REPLY_CONTEXT_EXTRA)
                self.assertTrue(st_sv_t2i["prepared"]["lightweight_presentation_only"])
                self.assertEqual(
                    st_sv_t2i["prepared"]["segmentation_settings"].get("t2i_segmentation_mode"),
                    "per_segment",
                )

                await self._set_group_access(app, non_whitelisted_policy="admin_full_companion")
                ev_post = self._nonwl_event(
                    group_id="50000179", sender="778703", event_id="post-promo-fc", text="入站后晋升"
                )
                await self.controller.observe_group_early(ev_post)
                await plugin.receive_companion_message(ev_post)
                st_post = ev_post.get_extra(CORE_REPLY_CONTEXT_EXTRA)
                ephem_post = self.controller.target_for_event(ev_post)
                self.assertTrue(ephem_post.ephemeral)
                post_gt = GroupTarget("wl-post-179", "qq-main", "100", "bot-a", "50000179", ephemeral=False)
                post_settings = dc_replace(orig_settings, group_targets=(*orig_settings.group_targets, post_gt))
                self.controller.settings = post_settings
                self.controller.session.settings = post_settings
                self.controller.session.bridge.groups.settings = post_settings
                post_auth_res = await self.controller.authorize_core_reply(ev_post, ephem_post, st_post["prepared"])
                self.assertFalse(post_auth_res.is_success)
                self.assertEqual(post_auth_res.failure.code, "host_target_mismatch")
                self.assertFalse(self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_post))
            finally:
                self.controller.settings = orig_settings
                self.controller.session.settings = orig_sess_settings
                self.controller.session.bridge.groups.settings = orig_bridge_settings

        # 3. Defense-in-depth tool guards: GROUP_SENSITIVE_ACTIONS excluded on ephemeral turns,
        #    and _addressed_group_turn recognizes admin_bypass=True.
        self.assertTrue(GROUP_SENSITIVE_ACTIONS.issubset(_EPHEMERAL_DISALLOWED_GROUP_ACTIONS))
        tool_stub = object.__new__(CoreReplyToolSession)
        tool_stub.context = NS(scope=NS(kind=ScopeKind.GROUP))
        self.assertTrue(
            tool_stub._addressed_group_turn(
                {"admin_bypass": True, "reason": "quoted_reply"},
                {"mentioned": False, "native_wakeup": False},
            )
        )

    async def test_non_streaming_tool_send_and_pending_reaction_retain_ephemeral_lease(self):
        """Non-streaming send_message_to_user mid-turn and pending reaction stickers must keep the ephemeral lease alive until delivery finishes."""
        from astrbot.api.message_components import Plain
        from astrbot.core.message.message_event_result import MessageChain, MessageEventResult, ResultContentType
        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        from astrbot_host.core_reply_idempotency import (
            evaluate_completed_turn_suppression,
            record_turn_delivery,
        )
        from astrbot_host.core_reply_presence import agent_presence_begin, result_presence
        from tests.test_core_reply_reload_delivery_handover import _loaded_main_entry

        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()
        await self._set_group_access(app, non_whitelisted_policy="admin_full_companion")

        with _loaded_main_entry() as plugin_main:
            plugin_cls = next(
                v for v in vars(plugin_main).values()
                if isinstance(v, type) and hasattr(v, "receive_companion_message")
            )
            plugin = object.__new__(plugin_cls)
            plugin.staging = self.controller
            plugin.context = NS(get_config=lambda _umo=None: {})
            plugin.config = {}
            plugin._core_reply_owner = None
            plugin._private_turn_lifecycle_tracker = None
            plugin._dsh_tasks = None
            plugin._core_followup_guard = None
            plugin._group_debounce = None
            plugin._recent_bare_image_cache_store = None
            plugin._observe_session = lambda _ev: None
            plugin._record_no_reply = lambda *_a, **_kw: None

            # 1. Mid-turn send_message_to_user calls notify_delivery("finished") while
            #    _presence_agent_running=True on non-streaming turns; lease must survive for Round 2 & final send.
            ev1 = self._nonwl_event(
                group_id="50000181", sender="778801", event_id="tool-midturn-1", text="发张图再配文"
            )
            sent_captions = []
            ev1.send = AsyncMock(side_effect=lambda msg, *_a, **_kw: sent_captions.append(msg))
            await plugin.receive_companion_message(ev1)
            st1 = ev1.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            self.assertIsInstance(st1, dict)
            prep1 = st1["prepared"]
            ephem1 = self.controller.target_for_event(ev1)
            tok1 = prep1.get("_ephemeral_turn_token")
            self.assertTrue(self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem1, token=tok1))

            agent_presence_begin(ev1)
            self.assertTrue(st1.get("_presence_agent_running"))
            self.assertFalse(st1.get("_presence_stream_active"))
            # Simulate CurrentReplySendTool._send_message calling tool.observe("finished") mid-turn.
            st1["_notify_delivery"]("finished")
            self.assertFalse(bool(prep1.get("_ephemeral_turn_released")))
            self.assertTrue(
                self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem1, token=tok1),
                "mid-turn send_message_to_user finished signal must not release ephemeral lease while agent is running",
            )
            # Round 2 authorization and final caption delivery must still succeed.
            auth_round2 = await self.controller.authorize_core_reply(ev1, ephem1, prep1)
            self.assertTrue(auth_round2.is_success, auth_round2.failure)
            st1["delivery_guard_active"] = True
            await plugin.observe_companion_core_agent_done(
                ev1,
                NS(event=ev1),
                NS(role="assistant", completion_text="配文收尾啦", result_chain=MessageChain([Plain("配文收尾啦")])),
            )
            self.assertTrue(
                self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem1, token=tok1),
                "ephemeral lease must remain active until RespondStage finishes final delivery",
            )
            await ev1.send(MessageChain([Plain("配文收尾啦")]))
            self.assertEqual(len(sent_captions), 1)
            await plugin.observe_companion_core_reply_sent(ev1)
            self.assertTrue(bool(prep1.get("_ephemeral_turn_released")))
            self.assertFalse(self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem1, token=tok1))

            # 2a. Non-streaming send_message_to_user(finish_turn=True) + pending deferred reaction:
            #     on_agent_done & result_presence must NOT finish presence / release lease before RespondStage.
            ev2 = self._nonwl_event(
                group_id="50000182", sender="778802", event_id="rx-pending-1", text="说句早安并发表情"
            )
            await plugin.receive_companion_message(ev2)
            st2 = ev2.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            prep2 = st2["prepared"]
            ephem2 = self.controller.target_for_event(ev2)
            tok2 = prep2.get("_ephemeral_turn_token")
            agent_presence_begin(ev2)
            record_turn_delivery(
                ev2,
                tool="send_message_to_user",
                target_session=ev2.unified_msg_origin,
                current_session=ev2.unified_msg_origin,
                modality="message",
                has_text=True,
                text="早安呀",
                finish_turn=True,
                confirmed=True,
            )
            st2["_reaction_reply"] = {
                "enabled": True,
                "intent": "开心打招呼",
                "attempted": False,
            }
            dup_chain = MessageChain([Plain("早安呀")])
            suppressed, reaction_only, reason = evaluate_completed_turn_suppression(ev2, dup_chain)
            self.assertTrue(suppressed)
            self.assertTrue(reaction_only)
            self.assertEqual(reason, "native_tool_turn_completed_reaction_only")
            res2 = MessageEventResult(chain=[Plain("早安呀")], result_content_type=ResultContentType.LLM_RESULT)
            ev2.get_result = lambda: res2

            await plugin.observe_companion_core_agent_done(
                ev2,
                NS(event=ev2),
                NS(role="assistant", completion_text="早安呀", result_chain=dup_chain),
            )
            result_presence(ev2)
            self.assertFalse(bool(st2.get("_presence_finished")))
            self.assertFalse(bool(prep2.get("_ephemeral_turn_released")))
            self.assertTrue(
                self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem2, token=tok2),
                "reaction-only turn must keep ephemeral lease alive through on_agent_done and result_presence",
            )
            auth_respond2 = await self.controller.authorize_core_reply(ev2, ephem2, prep2)
            self.assertTrue(auth_respond2.is_success, auth_respond2.failure)
            await plugin.observe_companion_core_reply_sent(ev2)
            self.assertTrue(bool(prep2.get("_ephemeral_turn_released")))
            self.assertFalse(self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem2, token=tok2))

            # 2b. Reaction-only reply whose visible text strips to empty string must also keep lease alive
            #     across on_agent_done while _reaction_reply is still pending.
            ev3 = self._nonwl_event(
                group_id="50000183", sender="778803", event_id="rx-only-empty-1", text="发个表情就行"
            )
            await plugin.receive_companion_message(ev3)
            st3 = ev3.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            prep3 = st3["prepared"]
            ephem3 = self.controller.target_for_event(ev3)
            tok3 = prep3.get("_ephemeral_turn_token")
            agent_presence_begin(ev3)
            st3["_reaction_reply"] = {
                "enabled": True,
                "intent": "可爱比心",
                "attempted": False,
            }
            await plugin.observe_companion_core_agent_done(
                ev3,
                NS(event=ev3),
                NS(role="assistant", completion_text="", result_chain=MessageChain([])),
            )
            self.assertFalse(bool(st3.get("_presence_finished")))
            self.assertFalse(bool(prep3.get("_ephemeral_turn_released")))
            self.assertTrue(
                self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem3, token=tok3),
                "reaction-only empty text response must retain ephemeral lease until reaction delivery finishes",
            )
            await plugin.observe_companion_core_reply_sent(ev3)
            self.assertTrue(bool(prep3.get("_ephemeral_turn_released")))

    async def test_admin_full_companion_read_only_memory_and_zero_semantic_db_writes(self):
        """read_only_isolated blocks generated photo memory push, and ephemeral turns perform zero semantic.db writes."""
        import base64
        from astrbot.api.message_components import Image
        from astrbot.core.message.message_event_result import MessageChain
        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        from astrbot_host.core_reply_image_delivery import remember_returned_generated_images
        from astrbot_host.core_reply_reaction_delivery import (
            observe_core_reaction_returned,
            prepare_reaction_turn,
        )
        from astrbot_host.core_reply_tools import CoreReplyToolSession
        from companion_v2.execution.models import Outcome
        from tests.test_core_reply_reload_delivery_handover import _loaded_main_entry

        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()
        await self._set_group_access(
            app,
            non_whitelisted_policy="admin_full_companion",
            non_whitelisted_memory_mode="read_only_isolated",
        )

        semantic = getattr(app.tools, "semantic", None)
        self.assertIsNotNone(semantic)
        semantic.store.configure(
            {
                "enabled": True,
                "reactions_enabled": True,
                "reactions_group_enabled": True,
                "reactions_trigger_probability": 1.0,
                "reactions_cooldown_seconds": 0,
            },
            semantic.store.settings()["revision"],
        )

        def _semantic_counts(owner_key: str) -> dict[str, int]:
            with semantic.store.db(read_only=True) as db:
                return {
                    "reaction_turns": db.execute(
                        "SELECT COUNT(*) FROM reaction_turns WHERE owner=?", (owner_key,)
                    ).fetchone()[0],
                    "reaction_inputs": db.execute(
                        "SELECT COUNT(*) FROM reaction_inputs WHERE owner=?", (owner_key,)
                    ).fetchone()[0],
                    "reaction_preferences": db.execute(
                        "SELECT COUNT(*) FROM reaction_preferences WHERE owner=?", (owner_key,)
                    ).fetchone()[0],
                    "reaction_deliveries": db.execute(
                        "SELECT COUNT(*) FROM reaction_deliveries WHERE owner=?", (owner_key,)
                    ).fetchone()[0],
                    "reaction_owner_migrations": db.execute(
                        "SELECT COUNT(*) FROM reaction_owner_migrations WHERE source_owner=?", (owner_key,)
                    ).fetchone()[0],
                    "offers": db.execute("SELECT COUNT(*) FROM offers").fetchone()[0],
                    "uses": db.execute("SELECT COUNT(*) FROM uses").fetchone()[0],
                }

        ev = self._nonwl_event(
            group_id="50000184", sender="778804", event_id="iso-mem-sem-1", text="画只猫并发表情"
        )
        with _loaded_main_entry() as plugin_main:
            plugin_cls = next(
                v for v in vars(plugin_main).values()
                if isinstance(v, type) and hasattr(v, "receive_companion_message")
            )
            plugin = object.__new__(plugin_cls)
            plugin.staging = self.controller
            plugin.context = NS(get_config=lambda _umo=None: {})
            plugin.config = {}
            plugin._core_reply_owner = None
            plugin._private_turn_lifecycle_tracker = None
            plugin._dsh_tasks = None
            plugin._core_followup_guard = None
            plugin._group_debounce = None
            plugin._recent_bare_image_cache_store = None
            plugin._observe_session = lambda _ev: None
            plugin._record_no_reply = lambda *_a, **_kw: None

            await plugin.receive_companion_message(ev)
            state = ev.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            prepared = state["prepared"]
            ctx = prepared["context"]
            owner_key = semantic.owner(ctx)

            # 1. Generated-photo memory push MUST be skipped under read_only_isolated / non-persisted ephemeral group.
            state["_generated_image_delivery"] = {
                "application": app,
                "context": ctx,
                "caption": "一张猫猫图",
                "returned_artifacts": {"art-nonwl-1"},
                "pushed_artifacts": set(),
                "cached": {},
                "cached_artifacts": {},
                "offers": {},
            }
            with patch("astrbot_host.external_memory.push_generated_photo_memory", new_callable=AsyncMock) as spy_push:
                await remember_returned_generated_images(ev)
            spy_push.assert_not_called()

            # 2. prepare_core_reply + CoreReplyToolSession + delivery callbacks + read-only reaction retrieval
            #    must leave ZERO writes in semantic.db for the non-whitelisted group!
            tool_state = {
                "prepared": prepared,
                "authorize": AsyncMock(return_value=Outcome.success(True)),
            }
            CoreReplyToolSession(ev, tool_state, app)
            self.assertIsNone(
                state.get("media_submit"),
                "ephemeral admin_full_companion delivery callbacks must pass media_submit=None",
            )
            self.assertTrue(
                prepare_reaction_turn(
                    semantic,
                    ctx,
                    prepared["native_input"],
                    prepared["turn_id"],
                    read_only=True,
                )
                in (True, False)
            )
            # Simulate a returned reaction attachment with media_submit=None -> zero uses/reaction_deliveries writes.
            tiny_png = base64.b64encode(b"\x89PNG\r\n\x1a\n").decode("ascii")
            img_comp = Image.fromBase64(tiny_png)
            rx_dict = {
                "semantic": semantic,
                "context": ctx,
                "turn_id": prepared["turn_id"],
                "payload": {"kind": "reaction", "items": []},
                "content_hash": "hash-1",
            }
            object.__setattr__(img_comp, "_companion_v2_reaction_attachment", rx_dict)
            state["_reaction_reply"] = rx_dict
            observe_core_reaction_returned(ev, MessageChain([img_comp]), submit=state.get("media_submit"))

            # Verify read-only search_native(persist_offer=False) & native_images(verify_offer=False) write 0 offers/migrations!
            import hashlib
            role_owner = semantic.reaction_owner(ctx)
            raw_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
            semantic.store.put(
                role_owner,
                "reaction",
                "rx-item-1",
                {
                    "name": "比心",
                    "description": "开心比心",
                    "text": "开心比心",
                    "descriptor": {
                        "position": 0,
                        "mime_type": "image/png",
                        "width": 1,
                        "height": 1,
                        "byte_count": len(raw_png),
                        "content_hash": hashlib.sha256(raw_png).hexdigest(),
                    },
                },
                content=raw_png,
                expected=0,
                enabled=True,
            )
            saved_item = semantic.store.get(role_owner, "reaction", "rx-item-1")
            with patch.object(
                semantic.reactions,
                "_select",
                new=AsyncMock(
                    return_value=(
                        [{"id": "rx-item-1", "revision": saved_item["revision"], "payload": saved_item["payload"]}],
                        {"items": []},
                    )
                ),
            ):
                payload = await semantic.reactions.search_native(
                    ctx,
                    prepared["turn_id"],
                    "reply-attachment",
                    "开心比心",
                    gate_checked=True,
                    persist_offer=False,
                )
            imgs = semantic.reactions.native_images(
                ctx,
                prepared["turn_id"],
                "reply-attachment",
                payload,
                verify_offer=False,
            )
            self.assertEqual(len(imgs), 1)
            self.assertEqual(
                _semantic_counts(owner_key),
                {
                    "reaction_turns": 0,
                    "reaction_inputs": 0,
                    "reaction_preferences": 0,
                    "reaction_deliveries": 0,
                    "reaction_owner_migrations": 0,
                    "offers": 0,
                    "uses": 0,
                },
                "ephemeral non-whitelisted group must write zero rows to semantic.db",
            )
            plugin._release_ephemeral_turn_when_delivery_done(ev, prepared, force=True)

    async def test_admin_split_voice_restores_wrappers_on_empty_agent_done_task_exit_and_reconnect_decision(self):
        """admin_split_voice restores enable_streaming/send wrappers on empty on_agent_done and task-exit backstop; group_capability_decision recovers after reconnect."""
        import asyncio
        from astrbot.core.message.message_event_result import MessageChain
        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA, _ACTIVE_CORE_REPLY_EVENTS
        from astrbot_host.group_scope_resolver import (
            authorize_lightweight_group_presentation,
            publish_group_decision_extras,
        )
        from companion_v2.conversation.group_scope_policy import (
            GroupRouteOrigin,
            NonWhitelistedGroupPolicy,
            NonWhitelistedMemoryMode,
            resolve_group_capability_decision,
            GroupScopeInput,
        )
        from tests.test_core_reply_reload_delivery_handover import _loaded_main_entry

        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()
        await self._set_group_access(app, non_whitelisted_policy="admin_split_voice")

        with _loaded_main_entry() as plugin_main:
            plugin_cls = next(
                v for v in vars(plugin_main).values()
                if isinstance(v, type) and hasattr(v, "receive_companion_message")
            )
            plugin = object.__new__(plugin_cls)
            plugin.staging = self.controller
            plugin.context = NS(get_config=lambda _umo=None: {})
            plugin.config = {}
            plugin._core_reply_owner = None
            plugin._private_turn_lifecycle_tracker = None
            plugin._dsh_tasks = None
            plugin._core_followup_guard = None
            plugin._group_debounce = None
            plugin._recent_bare_image_cache_store = None
            plugin._observe_session = lambda _ev: None
            plugin._record_no_reply = lambda *_a, **_kw: None

            # 1. Empty non-streaming response on admin_split_voice without after_message_sent
            #    must restore enable_streaming, event.send, _streaming_boundary, and active registry.
            ev1 = self._nonwl_event(
                group_id="50000185", sender="778805", event_id="sv-empty-agent-1", text="你好"
            )
            orig_send1 = ev1.send
            self.assertIsNone(ev1.get_extra("enable_streaming"))
            await plugin.receive_companion_message(ev1)
            st1 = ev1.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            self.assertIsInstance(st1, dict)
            self.assertTrue(callable(st1.get("on_reply_end")))
            self.assertIsNotNone(st1.get("_presence_owner_task"))
            self.assertNotEqual(ev1.send, orig_send1)
            self.assertIs(ev1.get_extra("enable_streaming"), False)
            self.assertTrue(st1.get("_streaming_boundary", {}).get("bridged"))

            # Verify shared authorize_lightweight_group_presentation helper returns success.
            lw_target1 = self.controller.target_for_event(ev1)
            lw_auth = await authorize_lightweight_group_presentation(
                self.controller, ev1, lw_target1, st1["prepared"], decision=st1["prepared"]["group_capability_decision"]
            )
            self.assertTrue(lw_auth.is_success, lw_auth.failure)

            await plugin.observe_companion_core_agent_done(
                ev1,
                NS(event=ev1),
                NS(role="assistant", completion_text="", result_chain=MessageChain([])),
            )
            self.assertIsNone(ev1.get_extra("enable_streaming"), "enable_streaming must be restored on empty agent_done")
            self.assertEqual(ev1.send, orig_send1, "event.send must be unwrapped on empty agent_done")
            self.assertNotIn("_streaming_boundary", st1)
            self.assertNotIn(id(ev1), _ACTIVE_CORE_REPLY_EVENTS)

            # 2. Task-completion backstop: child task prepares admin_split_voice turn and exits
            #    without ever calling on_agent_done or after_message_sent -> reply_task_done restores everything!
            ev2 = self._nonwl_event(
                group_id="50000186", sender="778806", event_id="sv-task-exit-1", text="测试任务退出兜底"
            )
            ev2.set_extra("enable_streaming", True)
            orig_send2 = ev2.send
            orig_meta2 = ev2.platform_meta

            async def _child_turn():
                await plugin.receive_companion_message(ev2)
                self.assertNotEqual(ev2.send, orig_send2)
                self.assertIsNot(ev2.platform_meta, orig_meta2)

            await asyncio.create_task(_child_turn())
            await asyncio.sleep(0)
            self.assertIs(ev2.platform_meta, orig_meta2, "task exit backstop must restore platform_meta")
            self.assertEqual(ev2.send, orig_send2, "task exit backstop must restore event.send")
            self.assertNotIn(id(ev2), _ACTIVE_CORE_REPLY_EVENTS)

            # 3. group_capability_decision recovers when event was frozen UNMANAGED while offline
            #    but retained a valid claim_turn=True candidate_decision and platform is now online.
            from astrbot_host.group_scope_resolver import ephemeral_group_target_for
            from companion_v2.adapters.astrbot.group import group_event_route

            ev3 = self._nonwl_event(
                group_id="50000187", sender="778807", event_id="sv-reconnect-1", text="重连恢复"
            )
            candidate = resolve_group_capability_decision(
                GroupScopeInput(
                    configured_origin=GroupRouteOrigin.UNMANAGED,
                    account_registered=True,
                    persona_mapped=True,
                    is_astrbot_admin=True,
                    is_core_subject=False,
                    explicitly_triggered=True,
                    policy=NonWhitelistedGroupPolicy.ADMIN_SPLIT_VOICE,
                    memory_mode=NonWhitelistedMemoryMode.READ_ONLY_ISOLATED,
                )
            )
            offline_unmanaged = resolve_group_capability_decision(
                GroupScopeInput(
                    configured_origin=GroupRouteOrigin.UNMANAGED,
                    account_registered=False,
                    persona_mapped=False,
                    is_astrbot_admin=False,
                    is_core_subject=False,
                    explicitly_triggered=False,
                    policy=NonWhitelistedGroupPolicy.ADMIN_SPLIT_VOICE,
                    memory_mode=NonWhitelistedMemoryMode.READ_ONLY_ISOLATED,
                )
            )
            ephem_tgt3 = ephemeral_group_target_for(
                self.controller.settings.accounts[0], group_event_route(ev3)
            )
            publish_group_decision_extras(
                ev3,
                offline_unmanaged,
                target=ephem_tgt3,
                effective_origin=GroupRouteOrigin.UNMANAGED,
                candidate_decision=candidate,
            )
            recovered = self.controller.group_capability_decision(ev3)
            self.assertIsNotNone(recovered)
            self.assertTrue(recovered.claim_turn)
            self.assertTrue(recovered.lightweight_presentation_only)

    async def test_read_only_sticker_vectors_explicit_request_slang_guard_lark_capture_and_dedup_restore(self):
        """Verifies zero reaction_owner_migrations/vectors writes in read_only mode, explicit sticker under prob=0.0, execute_native slang.learn guard, Lark capture() with Image, task-exit/error wrapper restoration, and OFF/ephemeral polishes."""
        import asyncio
        import hashlib
        from astrbot.api.message_components import Image, Plain
        from astrbot.core.message.message_event_result import MessageChain
        from astrbot_host.core_reply import (
            CORE_REPLY_CONTEXT_EXTRA,
            _ACTIVE_CORE_REPLY_EVENTS,
            prepare_core_reply_event,
        )
        from astrbot_host.core_reply_outbound import (
            PostReplyStickerDecision,
            _sticker_image_component,
            attach_post_reply_sticker_to_message,
        )
        from astrbot_host.core_reply_presence import agent_presence_begin, agent_presence_done
        from astrbot_host.core_reply_reaction_delivery import (
            inject_core_reaction_instruction,
            prefetch_core_reaction_inputs,
            prepare_reaction_turn,
        )
        from astrbot_host.core_reply_segmentation import (
            prepare_core_reply_segmentation,
            prepare_core_reply_streaming_boundary,
        )
        from astrbot_host.group_scope_resolver import (
            resolve_group_capability_for_event,
            resolve_group_capability_sync,
        )
        from companion_v2.conversation.group_scope_policy import GroupRouteOrigin
        from companion_v2.decision.turn_intent_bundle import TurnIntentBundle
        from companion_v2.execution.models import Outcome, TaskError
        from tests.test_core_reply_reload_delivery_handover import _loaded_main_entry

        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()
        await self._set_group_access(
            app,
            non_whitelisted_policy="admin_full_companion",
            non_whitelisted_memory_mode="read_only_isolated",
        )

        semantic = getattr(app.tools, "semantic", None)
        self.assertIsNotNone(semantic)
        semantic.store.configure(
            {
                "enabled": True,
                "reactions_enabled": True,
                "reactions_group_enabled": True,
                "reactions_trigger_probability": 0.0,
                "reactions_cooldown_seconds": 999,
            },
            semantic.store.settings()["revision"],
        )

        ev = self._nonwl_event(
            group_id="50000188", sender="778808", event_id="ephem-iso-1", text="发个开心表情包"
        )
        with _loaded_main_entry() as plugin_main:
            plugin_cls = next(
                v for v in vars(plugin_main).values()
                if isinstance(v, type) and hasattr(v, "receive_companion_message")
            )
            plugin = object.__new__(plugin_cls)
            plugin.staging = self.controller
            plugin.context = NS(get_config=lambda _umo=None: {})
            plugin.config = {}
            plugin._core_reply_owner = None
            plugin._private_turn_lifecycle_tracker = None
            plugin._dsh_tasks = None
            plugin._core_followup_guard = None
            plugin._group_debounce = None
            plugin._recent_bare_image_cache_store = None
            plugin._observe_session = lambda _ev: None
            plugin._record_no_reply = lambda *_a, **_kw: None

            await plugin.receive_companion_message(ev)
            state = ev.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            prepared = state["prepared"]
            ctx = prepared["context"]
            owner_key = semantic.owner(ctx)
            role_owner = semantic.reaction_owner(ctx)

            # Seed one unvectorized reaction item under the role catalog owner.
            raw_png = b"\x89PNG\r\n\x1a\n" + b"\x01" * 32
            semantic.store.put(
                role_owner,
                "reaction",
                "rx-ephem-1",
                {
                    "name": "开心猫猫",
                    "description": "开心笑的猫猫表情包",
                    "text": "开心笑的猫猫表情包",
                    "descriptor": {
                        "position": 0,
                        "mime_type": "image/png",
                        "width": 1,
                        "height": 1,
                        "byte_count": len(raw_png),
                        "content_hash": hashlib.sha256(raw_png).hexdigest(),
                    },
                },
                content=raw_png,
                expected=0,
                enabled=True,
            )
            saved_item = semantic.store.get(role_owner, "reaction", "rx-ephem-1")

            # 1a. Post-reply sticker attachment on ephemeral group writes ZERO reaction_owner_migrations.
            sticker_dec = PostReplyStickerDecision(
                selected=True,
                source="local",
                item_id="rx-ephem-1",
                placement="inline",
                score=0.95,
                reason="matched",
                candidate={"catalog_revision": saved_item["revision"], "summary": "开心猫猫"},
            )
            comp = _sticker_image_component(sticker_dec, semantic=semantic, context=ctx, read_only=True)
            self.assertIsNotNone(comp)
            with patch(
                "astrbot_host.core_reply_outbound.maybe_select_post_reply_sticker",
                return_value=sticker_dec,
            ):
                attached = attach_post_reply_sticker_to_message(
                    ev,
                    {
                        **prepared,
                        "post_reply_sticker_candidates": [
                            {
                                "id": "rx-ephem-1",
                                "catalog_revision": saved_item["revision"],
                                "emotion_vector": (1.0, 0.0),
                                "content_vector": (1.0, 0.0),
                                "summary": "开心猫猫",
                            }
                        ],
                        "post_reply_sticker_emotion_vector": (1.0, 0.0),
                        "post_reply_sticker_content_vector": (1.0, 0.0),
                    },
                    MessageChain([Plain("今天真开心")]),
                    application=app,
                    settings={"post_reply_sticker_enabled": True, "post_reply_sticker_probability": 1.0},
                )
            self.assertTrue(any(isinstance(part, Image) for part in getattr(attached, "chain", ())))

            # 1b & 4a. Explicit sticker request in admin_full_companion under prob=0.0 & cooldown=999
            #          passes prepare_reaction_turn, prefetch/inject, AND search_native(persist_offer=False, explicit_request=True),
            #          while CatalogSearch.search(persist_vectors=False) writes ZERO rows to semantic.db:vectors!
            explicit_bundle = TurnIntentBundle(
                source="laya_bundle",
                media_request="sticker",
                evaluated_heads=frozenset({"media_request"}),
            )
            prepared["laya_turn_bundle"] = explicit_bundle
            self.assertTrue(
                prepare_reaction_turn(
                    semantic, ctx, prepared["native_input"], prepared["turn_id"],
                    turn_intent_bundle=explicit_bundle, read_only=True,
                )
            )
            precomputed = prefetch_core_reaction_inputs(prepared, semantic, prepared["turn_id"])
            self.assertTrue(precomputed[1], "explicit sticker under read_only must stay enabled in prefetch")
            req_stub = NS(system_prompt="", prompt="发个开心表情包", extra_user_content_parts=[])
            inject_core_reaction_instruction(ev, req_stub, semantic, prepared["turn_id"], precomputed=precomputed)
            self.assertTrue(state["_reaction_reply"]["enabled"])
            self.assertTrue(state["_reaction_reply"]["explicit_request"])

            async def _fake_embed(_owner, texts, _provider):
                return "test-embed-model", [[1.0, 0.0, 0.0] for _ in texts]

            with patch.object(semantic.gateway, "embed", side_effect=_fake_embed):
                payload = await semantic.reactions.search_native(
                    ctx,
                    prepared["turn_id"],
                    "reply-attachment",
                    "开心笑的猫猫表情包",
                    gate_checked=True,
                    explicit_request=True,
                    persist_offer=False,
                )
            self.assertTrue(payload["items"], "explicit read-only reaction search must match unvectorized item in memory")
            imgs = semantic.reactions.native_images(
                ctx, prepared["turn_id"], "reply-attachment", payload, verify_offer=False
            )
            self.assertEqual(len(imgs), 1)

            # 4b. execute_native(..., read_only=True) must fail-closed on slang.learn.
            with self.assertRaises(TaskError) as slang_err:
                await semantic.execute_native(
                    ctx,
                    prepared["turn_id"],
                    "call-slang-ro",
                    "slang.learn",
                    {"term": "测试黑话", "meaning": "测试含义", "input_handle": "h1"},
                    read_only=True,
                )
            self.assertEqual(slang_err.exception.code, "semantic_action_unavailable")

            # Verify ZERO writes across migrations, vectors, offers, reaction_turns, and capability_consents!
            with semantic.store.db(read_only=True) as db:
                self.assertEqual(
                    db.execute(
                        "SELECT COUNT(*) FROM reaction_owner_migrations WHERE source_owner=?", (owner_key,)
                    ).fetchone()[0],
                    0,
                )
                self.assertEqual(db.execute("SELECT COUNT(*) FROM vectors").fetchone()[0], 0)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM offers").fetchone()[0], 0)
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM reaction_turns WHERE owner=?", (owner_key,)).fetchone()[0],
                    0,
                )
            consent_rows = app.runtime.read_all("SELECT * FROM capability_authorizations", ())
            self.assertEqual(
                sum(1 for r in consent_rows if any("50000188" in str(v) for v in dict(r).values())),
                0,
                "ephemeral admin bypass must not persist capability_authorizations rows",
            )

            # 3a. Full-companion turn where send_message_to_user dedup finishes presence early
            #     and RespondStage skips after_message_sent: task exit still restores wrappers/streaming/platform_meta!
            ev_dedup = self._nonwl_event(
                group_id="50000189", sender="778809", event_id="ephem-dedup-1", text="去重恢复测试"
            )
            ev_dedup.set_extra("enable_streaming", True)
            orig_send_d = ev_dedup.send
            orig_stream_d = getattr(ev_dedup, "send_streaming", None)
            orig_meta_d = ev_dedup.platform_meta
            ended_d = []

            async def _dedup_task():
                prepare_core_reply_event(
                    ev_dedup,
                    {**prepared, "event_ref": "ev-dedup-1"},
                    owner=object(),
                    authorize=AsyncMock(return_value=Outcome.success(True)),
                    on_reply_end=lambda: ended_d.append("end"),
                )
                prepare_core_reply_segmentation(ev_dedup)
                prepare_core_reply_streaming_boundary(ev_dedup)
                ev_dedup.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_streaming_boundary"] = {
                    "bridged": True,
                    "previous_enable_streaming": None,
                }
                agent_presence_begin(ev_dedup)
                ev_dedup.set_extra("_send_message_to_user_current_session_plain_texts", ["已发正文"])
                agent_presence_done(
                    ev_dedup,
                    NS(role="assistant", completion_text="已发正文", result_chain=MessageChain([Plain("已发正文")])),
                )
                self.assertEqual(ended_d, ["end"])
                self.assertIsNotNone(ev_dedup.get_extra(CORE_REPLY_CONTEXT_EXTRA).get("_presence_owner_task"))

            await asyncio.create_task(_dedup_task())
            await asyncio.sleep(0)
            self.assertEqual(ev_dedup.send, orig_send_d, "task exit must unwrap event.send after dedup presence finish")
            if callable(orig_stream_d):
                self.assertEqual(ev_dedup.send_streaming, orig_stream_d)
            self.assertIsNone(ev_dedup.get_extra("enable_streaming"))
            self.assertIs(ev_dedup.platform_meta, orig_meta_d)
            self.assertNotIn(id(ev_dedup), _ACTIVE_CORE_REPLY_EVENTS)

            # 3b. Runner error (role != "assistant") in observe_companion_core_agent_done restores immediately!
            ev_err = self._nonwl_event(
                group_id="50000190", sender="778810", event_id="ephem-err-1", text="出错恢复测试"
            )
            orig_send_e = ev_err.send
            await plugin.receive_companion_message(ev_err)
            st_e = ev_err.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            prep_e = st_e["prepared"]
            ephem_e = self.controller.target_for_event(ev_err)
            tok_e = prep_e.get("_ephemeral_turn_token")
            self.assertNotEqual(ev_err.send, orig_send_e)
            self.assertIs(ev_err.get_extra("enable_streaming"), False)
            agent_presence_begin(ev_err)
            await plugin.observe_companion_core_agent_done(
                ev_err, NS(event=ev_err), NS(role="error", completion_text="", result_chain=None)
            )
            self.assertEqual(ev_err.send, orig_send_e, "runner error must restore event.send immediately")
            self.assertIsNone(ev_err.get_extra("enable_streaming"))
            self.assertTrue(bool(prep_e.get("_ephemeral_turn_released")))
            self.assertFalse(self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_e, token=tok_e))

            plugin._release_ephemeral_turn_when_delivery_done(ev, prepared, force=True)

        # 5. Polish 1: Under non_whitelisted_policy="off", unmanaged group resolution skips
        #    both is_sender_core_subject (SQLite) and is_group_event_explicitly_triggered!
        await self._set_group_access(app, non_whitelisted_policy="off")
        ev_off1 = self._nonwl_event(group_id="50000191", sender="778811", event_id="off-skip-1", text="闲聊")
        ev_off2 = self._nonwl_event(group_id="50000192", sender="778812", event_id="off-skip-2", text="闲聊")
        with (
            patch("astrbot_host.group_scope_resolver.is_sender_core_subject", side_effect=AssertionError("should skip")) as spy_core,
            patch("astrbot_host.group_scope_resolver.is_group_event_explicitly_triggered", side_effect=AssertionError("should skip")) as spy_trig,
        ):
            dec_s, tgt_s = resolve_group_capability_sync(self.controller, ev_off1, connected=False, freeze=False)
            dec_a, tgt_a = await resolve_group_capability_for_event(self.controller, ev_off2, connected=False)
        self.assertEqual(dec_s.origin, GroupRouteOrigin.UNMANAGED)
        self.assertIsNone(tgt_s)
        self.assertEqual(dec_a.origin, GroupRouteOrigin.UNMANAGED)
        self.assertIsNone(tgt_a)
        spy_core.assert_not_called()
        spy_trig.assert_not_called()

        # 2. Lark NativeGroupBridge.capture() with Image attachment succeeds via platform_client_matches
        #    on both normal post-media verification and allow_text_fallback recovery!
        import copy as _copy
        from companion_v2.conversation.media.models import CapturedImage, ImageDescriptor

        lark_ws = object()
        lark_api = object()
        lark_plat = NS(
            meta=lambda: NS(name="lark", id="lark-main"),
            get_client=lambda: lark_ws,
            lark_api=lark_api,
            bot_open_id="ou_bot_lark",
        )
        lark_event = NS(
            platform_meta=NS(name="lark", id="lark-main"),
            bot=lark_api,
            created_at=1700000000,
            session=NS(
                platform_id="lark-main",
                platform_name="lark-main",
                session_id="oc_grp_1",
                message_type=NS(value="GroupMessage"),
            ),
            message_obj=NS(
                type=NS(value="GroupMessage"),
                group_id="oc_grp_1",
                session_id="oc_grp_1",
                self_id="ou_bot_lark",
                message_id="om_img_1",
                timestamp=1700000000,
                sender=NS(user_id="ou_admin_lark", nickname="Admin"),
                message=[Plain("看图"), Image.fromBase64("iVBORw0KGgo=")],
                raw_message=None,
            ),
            unified_msg_origin="lark-main:GroupMessage:oc_grp_1",
            get_self_id=lambda: "ou_bot_lark",
        )
        lark_target = GroupTarget("lark-grp-1", "lark-main", "lark-main", "bot-a", "oc_grp_1", ephemeral=False)
        lark_account = NS(platform_id="lark-main", self_id="lark-main", bot_id="bot-a")
        lark_ctx = NS(get_platform_inst=lambda pid: lark_plat if pid == "lark-main" else None)
        fake_img_bytes = b"\x89PNG\r\n\x1a\n" + b"\x02" * 16
        fake_captured = CapturedImage(
            ImageDescriptor(
                position=1,
                mime_type="image/png",
                width=2,
                height=2,
                byte_count=len(fake_img_bytes),
                content_hash=hashlib.sha256(fake_img_bytes).hexdigest(),
            ),
            fake_img_bytes,
        )
        lark_bridge = _copy.copy(self.controller.session.bridge.groups)
        lark_bridge.context = lark_ctx
        lark_bridge.accounts = {("lark-main", "lark-main"): lark_account}
        lark_bridge.platforms = {"lark-main": (lark_plat, lark_ws)}
        lark_bridge.group_targets = {lark_target.route_key: lark_target}
        lark_bridge.connections = NS(
            acquire=lambda _acc: NS(platform=lark_plat, client=lark_ws, generation=1),
            assert_current=lambda _lease: None,
        )
        lark_bridge.image_loader = AsyncMock(return_value=fake_captured)
        lark_bridge.image_type = Image
        lark_bridge.component_reader = None
        lark_bridge.event_type = type(lark_event)
        lark_role = self.controller.session.bridge.personas[next(iter(self.controller.session.bridge.personas))].role
        lark_bridge._role = AsyncMock(return_value=("cid-1", lark_role, "人设"))
        lark_bridge.platform = lambda _scope: lark_plat
        lark_bridge.client = lambda _scope: lark_ws
        lark_bridge.target_for_scope = lambda _scope: lark_target
        lark_bridge.target_for_route = lambda pid, aid, gid: lark_target if (pid, aid, gid) == lark_target.route_key else None

        cap_out = await lark_bridge.capture(lark_event)
        self.assertTrue(cap_out.is_success, getattr(cap_out, "failure", None))
        self.assertEqual(len(cap_out.unwrap().images), 1)

        # Fallback path when image_loader fails also passes platform_client_matches!
        lark_bridge.image_loader = AsyncMock(side_effect=TaskError("host_image_fetch_failed", "fetch err"))
        cap_fb = await lark_bridge.capture(lark_event, allow_text_fallback=True)
        self.assertTrue(cap_fb.is_success, getattr(cap_fb, "failure", None))
        self.assertEqual(cap_fb.unwrap().images, ())

    async def test_configured_image_provider_ephemeral_isolation_pipeline_order_restore_and_native_reaction_tool(self):
        """Verifies zero capability_authorizations with a configured image provider, real pipeline order wrapper restoration (on_agent_done -> guard_companion_core_delivery -> suppress_companion_native_tool_repeat -> task exit), mounted explicit reaction.search tool under prob=0.0, read-only execute_native allowlist, and zero runtime_metadata core-tool rows on ephemeral reads."""
        import asyncio
        import hashlib
        from astrbot.api.message_components import Plain
        from astrbot.core.message.message_event_result import (
            MessageChain,
            MessageEventResult,
            ResultContentType,
        )
        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        from astrbot_host.core_reply_idempotency import remember_native_tool_message
        from astrbot_host.core_reply_presence import agent_presence_begin
        from astrbot_host.core_reply_tools import (
            CoreReplyToolSession,
            inject_core_reply_tools,
            prefetch_core_reply_tools_io,
        )
        from companion_v2.decision.turn_intent_bundle import TurnIntentBundle
        from companion_v2.execution.models import Outcome, TaskError
        from tests.test_core_reply_reload_delivery_handover import _loaded_main_entry

        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()
        await self._set_group_access(
            app,
            non_whitelisted_policy="admin_full_companion",
            non_whitelisted_memory_mode="read_only_isolated",
        )
        semantic = getattr(app.tools, "semantic", None)
        self.assertIsNotNone(semantic)
        semantic.store.configure(
            {
                "enabled": True,
                "reactions_enabled": True,
                "reactions_group_enabled": True,
                "reactions_trigger_probability": 0.0,
                "reactions_cooldown_seconds": 999,
            },
            semantic.store.settings()["revision"],
        )

        with _loaded_main_entry() as plugin_main:
            plugin_cls = next(
                v for v in vars(plugin_main).values()
                if isinstance(v, type) and hasattr(v, "receive_companion_message")
            )
            plugin = object.__new__(plugin_cls)
            plugin.staging = self.controller
            plugin.context = NS(
                get_config=lambda _umo=None: {
                    "platform_settings": {
                        "forward_threshold": 9999,
                        "reply_prefix": "",
                        "reply_with_quote": False,
                        "reply_with_mention": False,
                    }
                }
            )
            plugin.config = {}
            plugin._core_reply_owner = None
            plugin._private_turn_lifecycle_tracker = None
            plugin._dsh_tasks = None
            plugin._core_followup_guard = None
            plugin._group_debounce = None
            plugin._recent_bare_image_cache_store = None
            plugin._observe_session = lambda _ev: None
            plugin._record_no_reply = lambda *_a, **_kw: None

            # 1. With a configured image provider, BOTH prefetch_core_reply_tools_io and
            #    inject_core_reply_tools must persist 0 capability_authorizations rows for ephemeral groups!
            ev_img1 = self._nonwl_event(group_id="50000193", sender="778813", event_id="img-prov-1", text="画张图")
            ev_img2 = self._nonwl_event(group_id="50000194", sender="778814", event_id="img-prov-2", text="画张图")
            await plugin.receive_companion_message(ev_img1)
            await plugin.receive_companion_message(ev_img2)
            req_img1 = NS(system_prompt="", prompt="画张图", func_tool=NS(tools=[]), extra_user_content_parts=[])
            req_img2 = NS(system_prompt="", prompt="画张图", func_tool=NS(tools=[]), extra_user_content_parts=[])
            with patch(
                "astrbot_host.model_route_material._image_configuration",
                return_value={"provider": "fake-image-provider"},
            ):
                await prefetch_core_reply_tools_io(ev_img1, application=app)
                inject_core_reply_tools(ev_img2, req_img2, application=app, provision_image_access=True)
            auth_rows = app.runtime.read_all("SELECT * FROM capability_authorizations", ())
            for gid in ("50000193", "50000194"):
                self.assertEqual(
                    sum(1 for r in auth_rows if any(gid in str(v) for v in dict(r).values())),
                    0,
                    f"ephemeral group {gid} leaked capability_authorizations rows with configured image provider",
                )

            # 2. Mounted reaction.search native tool on admin_full_companion succeeds for explicit sticker
            #    requests even with prob=0.0 & cooldown=999, writes 0 runtime_metadata core-tool rows,
            #    and SemanticService.execute_native(..., read_only=True) rejects non-allowlisted actions!
            st_img1 = ev_img1.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            prep_img1 = st_img1["prepared"]
            ctx_img1 = prep_img1["context"]
            role_owner = semantic.reaction_owner(ctx_img1)
            raw_png = b"\x89PNG\r\n\x1a\n" + b"\x03" * 32
            semantic.store.put(
                role_owner,
                "reaction",
                "rx-tool-1",
                {
                    "name": "点赞猫猫",
                    "description": "竖起大拇指点赞的猫猫",
                    "text": "竖起大拇指点赞的猫猫",
                    "descriptor": {
                        "position": 0,
                        "mime_type": "image/png",
                        "width": 1,
                        "height": 1,
                        "byte_count": len(raw_png),
                        "content_hash": hashlib.sha256(raw_png).hexdigest(),
                    },
                },
                content=raw_png,
                expected=0,
                enabled=True,
            )
            prep_img1["laya_turn_bundle"] = TurnIntentBundle(
                source="laya_bundle",
                media_request="sticker",
                evaluated_heads=frozenset({"media_request"}),
            )
            before_core_tool_rows = app.runtime.read_one(
                "SELECT COUNT(*) AS c FROM runtime_metadata WHERE key LIKE 'astrbot.core-tool.%'", ()
            )["c"]
            from astrbot_host.core_reply_tools import native_tool_name

            tool_sess = CoreReplyToolSession(ev_img1, st_img1, app)
            self.assertIn("reaction.search", {item.spec.action for item in tool_sess.catalog()})

            async def _fake_embed(_owner, texts, _provider):
                return "test-embed-model", [[1.0, 0.0, 0.0] for _ in texts]

            wrapper = NS(context=NS(event=ev_img1))
            st_img1["_tool_session"] = tool_sess
            tool_sess.native_run_context = wrapper
            tool_sess.native_calls = [
                {
                    "id": "tc-rx-1",
                    "name": native_tool_name("reaction.search"),
                    "arguments": {"intent": "竖起大拇指点赞的猫猫"},
                    "used": False,
                }
            ]
            with patch.object(semantic.gateway, "embed", side_effect=_fake_embed):
                raw_tool_res = await tool_sess.call("reaction.search", wrapper, {"intent": "竖起大拇指点赞的猫猫"})
            if isinstance(raw_tool_res, str):
                parsed_tool_res = json.loads(raw_tool_res)
            elif hasattr(raw_tool_res, "content") and raw_tool_res.content:
                self.assertFalse(bool(getattr(raw_tool_res, "isError", False)), raw_tool_res)
                parsed_tool_res = json.loads(raw_tool_res.content[0].text)
                self.assertGreaterEqual(len(raw_tool_res.content), 2, "reaction.search should return text + image")
            else:
                parsed_tool_res = raw_tool_res
            self.assertEqual(parsed_tool_res.get("state"), "succeeded", parsed_tool_res)
            self.assertTrue(parsed_tool_res.get("payload", {}).get("items"))
            # Verify sending an offered native reaction on an ephemeral turn does not schedule
            # mark_native_returned (which would fail manifest check or write semantic.db uses).
            import tempfile
            from astrbot.core.message.components import Image as _CoreImg
            from astrbot_host.core_reply_reactions import (
                observe_core_cached_image,
                observe_core_media_send_returned,
            )
            from astrbot_host.core_reply_reaction_delivery import observe_core_reaction_returned
            with tempfile.TemporaryDirectory() as _rx_tmp:
                fake_cached_path = Path(_rx_tmp) / "ephem-rx-cached.png"
                fake_cached_path.write_bytes(raw_png)
                self.assertTrue(
                    observe_core_cached_image(
                        ev_img1,
                        NS(
                            tool_name="companion_v2_reaction_search",
                            tool_call_id="tc-rx-1",
                            file_path=str(fake_cached_path),
                        ),
                    )
                )
                submitted_rx_callbacks = []
                self.assertFalse(
                    observe_core_media_send_returned(
                        ev_img1,
                        MessageChain([_CoreImg(file=str(fake_cached_path))]),
                        submit=lambda fn: (submitted_rx_callbacks.append(fn), True)[1],
                    )
                )
                self.assertEqual(submitted_rx_callbacks, [])
            # Verify reply-attachment return observation also skips mark_reply_returned for read-only ephemeral turns.
            rx_attach_state = {
                "semantic": semantic,
                "context": ctx_img1,
                "turn_id": prep_img1["turn_id"],
                "payload": parsed_tool_res.get("payload", {}),
                "content_hash": hashlib.sha256(raw_png).hexdigest(),
                "dispatch_state": "pending",
                "read_only": True,
            }
            st_img1["_reaction_reply"] = rx_attach_state
            attach_img = _CoreImg.fromBase64("iVBORw0KGgo=")
            object.__setattr__(attach_img, "_companion_v2_reaction_attachment", rx_attach_state)
            submitted_reply_rx = []
            observe_core_reaction_returned(
                ev_img1,
                MessageChain([attach_img]),
                submit=lambda fn: (submitted_reply_rx.append(fn), True)[1],
            )
            self.assertEqual(rx_attach_state["dispatch_state"], "returned")
            self.assertEqual(submitted_reply_rx, [])
            after_core_tool_rows = app.runtime.read_one(
                "SELECT COUNT(*) AS c FROM runtime_metadata WHERE key LIKE 'astrbot.core-tool.%'", ()
            )["c"]
            self.assertEqual(
                after_core_tool_rows,
                before_core_tool_rows,
                "ephemeral read-only tool invocation must not write astrbot.core-tool.* rows into runtime_metadata",
            )
            with self.assertRaises(TaskError) as bad_act_err:
                await semantic.execute_native(
                    ctx_img1, prep_img1["turn_id"], "tc-bad", "custom.write_action", {}, read_only=True
                )
            self.assertEqual(bad_act_err.exception.code, "semantic_action_unavailable")

            plugin._release_ephemeral_turn_when_delivery_done(ev_img1, prep_img1, force=True)
            plugin._release_ephemeral_turn_when_delivery_done(ev_img2, ev_img2.get_extra(CORE_REPLY_CONTEXT_EXTRA)["prepared"], force=True)

            # 3. Real pipeline order (on_agent_done -> guard_companion_core_delivery -> task exit)
            #    after empty response, mid-turn dedup, AND suppress_companion_native_tool_repeat!
            ev_empty = self._nonwl_event(group_id="50000195", sender="778815", event_id="pipe-empty-1", text="空回复测试")
            orig_send_em = ev_empty.send
            orig_stream_em = getattr(ev_empty, "send_streaming", None)
            empty_res = MessageEventResult(chain=[], result_content_type=ResultContentType.LLM_RESULT)
            ev_empty.get_result = lambda: empty_res

            async def _run_empty_pipeline():
                await plugin.receive_companion_message(ev_empty)
                agent_presence_begin(ev_empty)
                await plugin.observe_companion_core_agent_done(
                    ev_empty, NS(event=ev_empty), NS(role="assistant", completion_text="", result_chain=MessageChain([]))
                )
                await plugin.guard_companion_core_delivery(ev_empty)
                self.assertEqual(ev_empty.send, orig_send_em, "guard_companion_core_delivery must not re-wrap closed turn")
                if callable(orig_stream_em):
                    self.assertEqual(ev_empty.send_streaming, orig_stream_em)

            await asyncio.create_task(_run_empty_pipeline())
            await asyncio.sleep(0)
            self.assertEqual(ev_empty.send, orig_send_em)
            if callable(orig_stream_em):
                self.assertEqual(ev_empty.send_streaming, orig_stream_em)

            # 3b. Eager restore on mid-turn dedup (text in sent) in observe_companion_core_agent_done
            #     + guard_companion_core_delivery does not re-wrap!
            ev_dd = self._nonwl_event(group_id="50000196", sender="778816", event_id="pipe-dedup-1", text="去重管线测试")
            orig_send_dd = ev_dd.send
            dd_res = MessageEventResult(chain=[Plain("刚刚发过了")], result_content_type=ResultContentType.LLM_RESULT)
            ev_dd.get_result = lambda: dd_res
            await plugin.receive_companion_message(ev_dd)
            agent_presence_begin(ev_dd)
            ev_dd.set_extra("_send_message_to_user_current_session_plain_texts", ["刚刚发过了"])
            await plugin.observe_companion_core_agent_done(
                ev_dd, NS(event=ev_dd), NS(role="assistant", completion_text="刚刚发过了", result_chain=MessageChain([Plain("刚刚发过了")]))
            )
            self.assertEqual(ev_dd.send, orig_send_dd, "mid-turn dedup must restore eagerly in on_agent_done")
            await plugin.guard_companion_core_delivery(ev_dd)
            self.assertEqual(ev_dd.send, orig_send_dd, "guard_companion_core_delivery must not re-wrap deduped turn")

            # 3c. suppress_companion_native_tool_repeat clears chain AND restores wrappers + releases ephemeral lease!
            ev_sup = self._nonwl_event(group_id="50000197", sender="778817", event_id="pipe-sup-1", text="重复抑制测试")
            orig_send_sup = ev_sup.send
            sup_res = MessageEventResult(chain=[Plain("工具已发内容")], result_content_type=ResultContentType.LLM_RESULT)
            ev_sup.get_result = lambda: sup_res
            await plugin.receive_companion_message(ev_sup)
            st_sup = ev_sup.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            prep_sup = st_sup["prepared"]
            ephem_sup = self.controller.target_for_event(ev_sup)
            tok_sup = prep_sup.get("_ephemeral_turn_token")
            remember_native_tool_message(ev_sup, MessageChain([Plain("工具已发内容")]))
            await plugin.guard_companion_core_delivery(ev_sup)
            await plugin.suppress_companion_native_tool_repeat(ev_sup)
            self.assertEqual(sup_res.chain, [])
            self.assertEqual(ev_sup.send, orig_send_sup, "suppress_companion_native_tool_repeat must restore event.send")
            self.assertTrue(bool(prep_sup.get("_ephemeral_turn_released")))
            self.assertFalse(self.controller.session.bridge.groups.has_active_ephemeral_turn(ephem_sup, token=tok_sup))

    async def test_non_llm_results_streaming_finish_ephemeral_voice_cooldown_and_lightweight_conn_check(self):
        """Verifies runner error / GENERAL_RESULT / STREAMING_FINISH never re-wrap event.send, ephemeral admin_full_companion TTS skips conversation_voice_cooldowns writes, and admin_split_voice wires assert_connection_current."""
        import asyncio
        from astrbot.api.message_components import Plain
        from astrbot.core.message.message_event_result import (
            MessageChain,
            MessageEventResult,
            ResultContentType,
        )
        from astrbot_host.core_reply import (
            CORE_REPLY_CONTEXT_EXTRA,
            assert_core_reply_connection,
        )
        from astrbot_host.core_reply_presence import agent_presence_begin
        from tests.test_core_reply_reload_delivery_handover import _loaded_main_entry

        cfg = multi_config(
            delivery_mode="onebot_private",
            group_targets=[
                dict(
                    target_id="wl-group-1",
                    platform_id="qq-main",
                    account_id="100",
                    bot_id="bot-a",
                    group_id="50000001",
                )
            ],
        )
        self.controller = self.make_controller(cfg)
        app = await self.start_host()
        await self._set_group_access(
            app,
            non_whitelisted_policy="admin_full_companion",
            non_whitelisted_memory_mode="read_only_isolated",
        )

        with _loaded_main_entry() as plugin_main:
            plugin_cls = next(
                v for v in vars(plugin_main).values()
                if isinstance(v, type) and hasattr(v, "receive_companion_message")
            )
            plugin = object.__new__(plugin_cls)
            plugin.staging = self.controller
            plugin.context = NS(
                get_config=lambda _umo=None: {
                    "platform_settings": {
                        "forward_threshold": 9999,
                        "reply_prefix": "",
                        "reply_with_quote": False,
                        "reply_with_mention": False,
                    }
                }
            )
            plugin.config = {}
            plugin._core_reply_owner = None
            plugin._private_turn_lifecycle_tracker = None
            plugin._dsh_tasks = None
            plugin._core_followup_guard = None
            plugin._group_debounce = None
            plugin._recent_bare_image_cache_store = None
            plugin._observe_session = lambda _ev: None
            plugin._record_no_reply = lambda *_a, **_kw: None

            # 1. AGENT_RUNNER_ERROR and GENERAL_RESULT after on_agent_done(role="err"):
            #    protocol tags are still stripped, but guard_companion_core_delivery must NOT re-wrap event.send!
            for idx, rtype in enumerate((ResultContentType.AGENT_RUNNER_ERROR, ResultContentType.GENERAL_RESULT), 1):
                ev_err = self._nonwl_event(
                    group_id=f"5000020{idx}",
                    sender=f"77882{idx}",
                    event_id=f"err-res-{idx}",
                    text="触发错误测试",
                )
                orig_send = ev_err.send
                orig_stream = getattr(ev_err, "send_streaming", None)
                err_result = MessageEventResult(
                    chain=[Plain("LLM 请求失败：<pc_turn_done/> 内部错误")],
                    result_content_type=rtype,
                )
                ev_err.get_result = lambda r=err_result: r

                async def _run_err_pipeline(ev=ev_err):
                    await plugin.receive_companion_message(ev)
                    agent_presence_begin(ev)
                    await plugin.observe_companion_core_agent_done(
                        ev, NS(event=ev), NS(role="err", completion_text="LLM 请求失败")
                    )
                    await plugin.guard_companion_core_delivery(ev)
                    await plugin.observe_companion_core_reply_sent(ev)

                await asyncio.create_task(_run_err_pipeline())
                await asyncio.sleep(0)
                self.assertEqual(ev_err.send, orig_send, f"{rtype.name} leaked wrapped event.send")
                if callable(orig_stream):
                    self.assertEqual(ev_err.send_streaming, orig_stream, f"{rtype.name} leaked wrapped send_streaming")
                self.assertNotIn("<pc_turn_done/>", err_result.chain[0].text)
                st_err = ev_err.get_extra(CORE_REPLY_CONTEXT_EXTRA)
                self.assertFalse(bool(st_err.get("delivery_guard_active")))

            # 2. STREAMING_FINISH after authorized_streaming finally: must NOT re-wrap event.send!
            ev_sf = self._nonwl_event(group_id="50000203", sender="778823", event_id="stream-fin-1", text="流式结束测试")
            streamed_chunks = []

            async def _orig_stream_fn(generator, *_a, **_kw):
                async for item in generator:
                    streamed_chunks.append(item)

            ev_sf.send_streaming = _orig_stream_fn
            orig_send_sf = ev_sf.send
            sf_result = MessageEventResult(
                chain=[Plain("流式收尾")],
                result_content_type=ResultContentType.STREAMING_FINISH,
            )
            ev_sf.get_result = lambda: sf_result

            async def _run_stream_finish():
                await plugin.receive_companion_message(ev_sf)
                agent_presence_begin(ev_sf)

                async def _gen():
                    yield MessageChain([Plain("第一段流式")])

                await ev_sf.send_streaming(_gen(), False)
                await plugin.guard_companion_core_delivery(ev_sf)
                await plugin.observe_companion_core_reply_sent(ev_sf)

            await asyncio.create_task(_run_stream_finish())
            await asyncio.sleep(0)
            self.assertEqual(ev_sf.send, orig_send_sf, "STREAMING_FINISH leaked wrapped event.send")
            self.assertEqual(ev_sf.send_streaming, _orig_stream_fn, "STREAMING_FINISH leaked wrapped send_streaming")

            # 3. Ephemeral admin_full_companion TTS passes delivery=None so 0 rows write to conversation_voice_cooldowns!
            ev_vc = self._nonwl_event(group_id="50000204", sender="778824", event_id="ephem-vc-1", text="语音隔离测试")
            await plugin.receive_companion_message(ev_vc)
            st_vc = ev_vc.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            prep_vc = st_vc["prepared"]
            seen_voice_delivery = []

            async def _spy_voice_prep(_ev, _cur, msg, **kw):
                seen_voice_delivery.append(kw.get("delivery"))
                return msg

            with (
                patch(
                    f"{plugin_main.__package__}.astrbot_host.core_reply_voice.prepare_core_reply_voice_message",
                    side_effect=_spy_voice_prep,
                ),
                patch(
                    f"{plugin_main.__package__}.astrbot_host.core_reply_reaction_delivery.prepare_core_reaction_message",
                    new=AsyncMock(side_effect=lambda _ev, msg, **_kw: msg),
                ),
            ):
                await st_vc["prepare_send"](
                    prep_vc, MessageChain([Plain("你好")]), AsyncMock(), 0, 1
                )
            self.assertEqual(seen_voice_delivery, [None], "ephemeral group TTS must pass delivery=None")
            vc_rows = app.runtime.read_all("SELECT * FROM conversation_voice_cooldowns", ())
            self.assertEqual(len(vc_rows), 0)
            plugin._release_ephemeral_turn_when_delivery_done(ev_vc, prep_vc, force=True)

            # 4. Lightweight admin_split_voice wires assert_connection_current into prepare_core_reply_event!
            await self._set_group_access(
                app,
                non_whitelisted_policy="admin_split_voice",
                non_whitelisted_memory_mode="read_only_isolated",
            )
            ev_lw = self._nonwl_event(group_id="50000205", sender="778825", event_id="lw-conn-1", text="轻量连接校验")
            await plugin.receive_companion_message(ev_lw)
            st_lw = ev_lw.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            self.assertTrue(callable(st_lw.get("assert_connection_current")))
            assert_core_reply_connection(ev_lw)
            with patch.object(
                self.controller.session,
                "assert_connection_current",
                side_effect=RuntimeError("conn_changed"),
            ):
                with self.assertRaisesRegex(RuntimeError, "conn_changed"):
                    assert_core_reply_connection(ev_lw)
            plugin_main.restore_core_reply_event(ev_lw)


class GroupScopeResolverSecurityAndPlatformClientTests(unittest.TestCase):
    def test_non_onebot_sender_cannot_escalate_via_onebot_core_tier_id_collision(self):
        from astrbot_host.group_scope_resolver import is_sender_core_subject

        core_subjects = {"onebot-user:123456"}

        class _FakeRuntime:
            def read_one(self, _sql, params):
                _kind, sid = params
                return {"tier": "core"} if sid in core_subjects else None

        controller = NS(runtime=_FakeRuntime())

        # Genuine OneBot platforms match the owner's onebot-user:123456 CORE entry.
        self.assertTrue(is_sender_core_subject(controller, NS(platform_name="aiocqhttp", sender_id="123456")))
        self.assertTrue(is_sender_core_subject(controller, NS(platform_name="onebot", sender_id="123456")))

        # Foreign platforms AND empty/whitespace platform_name with colliding numeric
        # sender_id MUST NEVER escalate via onebot-user: fallback!
        for foreign in ("", "   ", "telegram", "discord", "lark", "qq_official", "qq_official_webhook", "webridge"):
            with self.subTest(platform=foreign):
                self.assertFalse(
                    is_sender_core_subject(controller, NS(platform_name=foreign, sender_id="123456")),
                    f"cross-platform CORE escalation leaked on {foreign!r}",
                )

        # Native platform-scoped CORE entry still authorizes that exact platform only.
        core_subjects.add("telegram-user:123456")
        self.assertTrue(is_sender_core_subject(controller, NS(platform_name="telegram", sender_id="123456")))
        self.assertFalse(is_sender_core_subject(controller, NS(platform_name="discord", sender_id="123456")))

    def test_platform_client_ready_supports_lark_api_and_rejects_none_client(self):
        from astrbot_host.group_scope_resolver import _platform_client_ready

        ws_client = object()
        lark_api = object()

        class _FakeLarkPlatform:
            def __init__(self, *, connected_ws=True):
                self._meta = NS(name="lark", id="lark-main")
                self._ws = ws_client if connected_ws else None
                self.lark_api = lark_api
                self.bot_open_id = "ou_bot_1"

            def meta(self):
                return self._meta

            def get_client(self):
                return self._ws

        lark_platform = _FakeLarkPlatform(connected_ws=True)
        lark_event = NS(
            platform_meta=NS(name="lark", id="lark-main"),
            bot=lark_api,
            message_obj=NS(self_id="ou_bot_1"),
        )
        route = NS(platform_id="lark-main", account_id="ou_bot_1")
        controller = NS(context=NS(get_platform_inst=lambda pid: lark_platform if pid == "lark-main" else None))

        # Lark exposes ws_client from get_client() while event carries lark_api; platform_client_matches handles it!
        self.assertTrue(_platform_client_ready(controller, lark_event, route, connected=False))
        self.assertTrue(_platform_client_ready(controller, lark_event, route, connected=True))

        # Offline platform where both get_client() and event client are None must NEVER pass via `None is None`!
        offline_platform = NS(meta=lambda: NS(name="aiocqhttp", id="qq-off"), get_client=lambda: None)
        offline_event = NS(platform_meta=NS(name="aiocqhttp", id="qq-off"), bot=None)
        offline_ctrl = NS(context=NS(get_platform_inst=lambda pid: offline_platform if pid == "qq-off" else None))
        self.assertFalse(
            _platform_client_ready(offline_ctrl, offline_event, NS(platform_id="qq-off", account_id="100"), connected=False)
        )


class LightweightPresentationTurnNotesTests(unittest.IsolatedAsyncioTestCase):
    async def test_admin_split_voice_injects_voice_turn_notes_and_excludes_group_social_notes(self):
        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        from tests.test_core_reply_reload_delivery_handover import _loaded_main_entry

        extras: dict[str, object] = {}
        voice_note = "本轮不使用语音回复：不要输出 <pc_tts> 标签。"
        state = {
            "prepared": {
                "lightweight_presentation_only": True,
                "context": None,
                "voice_reply_policy": None,
                "static_voice_reply_policy": NS(
                    trigger_mode="auto",
                    generation_mode="model_tag",
                    language="zh",
                ),
            },
            "_turn_notes": {
                "group_burst_context": "SHOULD_NOT_INJECT_GROUP_BURST",
                "reactions": "SHOULD_NOT_INJECT_REACTIONS",
                "passive_cadence": "SHOULD_NOT_INJECT_PASSIVE",
            },
        }
        extras[CORE_REPLY_CONTEXT_EXTRA] = state
        event = NS(
            get_extra=lambda k, d=None: extras.get(k, d),
            set_extra=lambda k, v: extras.__setitem__(k, v),
            unified_msg_origin="qq-main:GroupMessage:50000002",
        )
        req = NS(system_prompt="基础人设", prompt="你好", extra_user_content_parts=[])

        def _fake_inject_prompt(ev, _req):
            st = ev.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            st.setdefault("_turn_notes", {})["voice"] = voice_note

        with _loaded_main_entry() as plugin_main:
            plugin_cls = next(
                v for v in vars(plugin_main).values()
                if isinstance(v, type) and hasattr(v, "prepare_companion_core_request")
            )
            plugin = object.__new__(plugin_cls)
            plugin.staging = NS(terminated=False)
            plugin._adopt_core_reply_delivery = lambda _ev: None
            plugin._call_apply_private_follow_ups = lambda _ev, _req, close_window=False: None
            plugin._localize_event_followup_images = AsyncMock(return_value=None)
            with (
                patch.object(plugin_main, "_is_host_wakeup_event", return_value=False),
                patch.object(plugin_main, "prefer_group_mention_continuation", return_value=False),
                patch.object(plugin_main, "inject_core_reply_prompt", side_effect=_fake_inject_prompt),
                patch.object(plugin_main, "mark_core_reply_inflight"),
                patch.object(plugin_main, "is_soft_barge_in_aborted", return_value=False),
                patch.object(plugin_main, "is_steering_aborted", return_value=False),
            ):
                await plugin.prepare_companion_core_request(event, req)

        joined_parts = "\n".join(str(getattr(p, "text", p)) for p in req.extra_user_content_parts)
        self.assertIn(voice_note, joined_parts)
        self.assertNotIn("SHOULD_NOT_INJECT_GROUP_BURST", joined_parts)
        self.assertNotIn("SHOULD_NOT_INJECT_REACTIONS", joined_parts)
        self.assertNotIn("SHOULD_NOT_INJECT_PASSIVE", joined_parts)

    async def test_admin_split_voice_cancel_during_lw_auth_restores_event_streaming(self):
        import asyncio
        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        from tests.test_core_reply_reload_delivery_handover import _loaded_main_entry

        async def _orig_send(_msg):
            return None

        async def _wrapped_send(_msg):
            return None

        async def _cancel_auth(_prepared):
            raise asyncio.CancelledError()

        extras: dict[str, object] = {
            "enable_streaming": True,
            CORE_REPLY_CONTEXT_EXTRA: {
                "prepared": {
                    "lightweight_presentation_only": True,
                    "context": None,
                },
                "authorize": _cancel_auth,
                "_original_send": _orig_send,
                "_streaming_boundary": {"bridged": True, "previous_enable_streaming": None},
            },
        }
        event = NS(
            get_extra=lambda k, d=None: extras.get(k, d),
            set_extra=lambda k, v: extras.__setitem__(k, v),
            send=_wrapped_send,
            unified_msg_origin="qq-main:GroupMessage:50000145",
        )
        req = NS(system_prompt="基础人设", prompt="你好", extra_user_content_parts=[])

        with _loaded_main_entry() as plugin_main:
            plugin_cls = next(
                v for v in vars(plugin_main).values()
                if isinstance(v, type) and hasattr(v, "prepare_companion_core_request")
            )
            plugin = object.__new__(plugin_cls)
            plugin.staging = NS(terminated=False)
            plugin._adopt_core_reply_delivery = lambda _ev: None
            plugin._call_apply_private_follow_ups = lambda _ev, _req, close_window=False: None
            plugin._localize_event_followup_images = AsyncMock(return_value=None)
            with (
                patch.object(plugin_main, "_is_host_wakeup_event", return_value=False),
                patch.object(plugin_main, "prefer_group_mention_continuation", return_value=False),
                patch.object(plugin_main, "is_soft_barge_in_aborted", return_value=False),
                patch.object(plugin_main, "is_steering_aborted", return_value=False),
            ):
                with self.assertRaises(asyncio.CancelledError):
                    await plugin.prepare_companion_core_request(event, req)

        self.assertIsNone(event.get_extra("enable_streaming"))
        self.assertIs(event.send, _orig_send)


if __name__ == "__main__":
    unittest.main()
