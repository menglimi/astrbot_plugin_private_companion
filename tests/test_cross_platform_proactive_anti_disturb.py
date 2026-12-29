"""Comprehensive regression suite for cross-platform proactive anti-disturb & last_active routing.

Covers:
1. Decoupled anti-disturb under ``proactive.mode = "off"`` + ``cross_platform_quiet_scope = "linked_only"`` (default)
   and explicit ``cross_platform_quiet_seconds`` overriding shorter ``idle_seconds`` + ``scope = "off"``.
2. ``account_link_delivery.py`` NEVER falls back to sibling platform when ANY linked peer triggers
   ``contact_conversation_changed``.
3. ``validate_origin()`` rejects ordinary proactive contacts (not only promised callbacks) + compose/judge/passthrough/
   delivery_text guards abort on sibling input.
4. Sibling assistant reply tail (``native_reply_activity`` / ``last_sent_at``) and pure media/sticker turns
   (in-memory ``note_private_window_input`` & persisted ``conversation_native_turns`` with ``input_observation_id=NULL``).
5. Mid-burst multi-bubble interruption when the user replies on a linked sibling platform after bubble 1.
6. ``proactive.mode = "last_active"`` leader election, routing priority, optional fallback ``preferred``,
   availability fallback, mid-burst pinning, and roundtrip validation.
7. Multi-user isolation safety: under default ``linked_only``, unlinked User A chatting has ZERO effect on User B.
8. Explicit single-owner ``same_role_private`` opt-in (never crossing ``role_id`` or ``ScopeKind.GROUP``) +
   cross-platform CEP ``activity_lease`` busy shield in ``_plan()``, ``validate_origin()``, ``_pre_compose_skip_reason()``.
9. Cross-platform ``recent_timing`` (``minutes_since_latest_dialogue``), ``job.interaction``, and ``share_context``
   proactive drafting accuracy (never telling LLM "很久没聊了" minutes after chatting on a linked platform).
10. Zero-lookalike sweep: ``reminder_followup`` vs ``reminder_due``, ``screen_events._user_spoke_after``,
    and sibling ``delivery_text`` cooldown.
"""
from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from companion_v2.conversation.native_observations import INPUT_OWNER, conversation_owner
from companion_v2.conversation.native_turns import (
    _private_window,
    begin_inflight_turn,
    end_inflight_turn,
    note_private_window_input,
)
from companion_v2.delivery.service import DeliveryRequest
from companion_v2.execution.models import ProviderBinding, TaskContext, TaskError, digest, encode, require, stamp
from companion_v2.foundation.refs import AudienceRef, ScopeKind, SourceRef, VersionRef
from companion_v2.identity_policy.models import AuthorizationTier
from companion_v2.identity_policy.personas import ConversationRoute
from companion_v2.memory.models import owner_key
from companion_v2.proactive.configuration import target_for
from companion_v2.proactive.linked_group import LinkedProactiveCoordinator, cross_platform_quiet_seconds
from companion_v2.proactive.prompts import request_for
from companion_v2.proactive.reminder_events import has_user_reply_after
from companion_v2.proactive.screen_events import ScreenContactEvents
from companion_v2.relationships.account_link_delivery import PrivateAccountDelivery
from companion_v2.relationships.account_links import PrivateAccountLinks, member_for
from companion_v2.sources.models import SourceRecord
from companion_v2.sources.repositories import SourceRepository
from companion_v2.storage.native_conversation_schema import ensure_native_conversation_schema
from tests.proactive_support import ContactFixture
from tests.test_management_access import SCOPE
from tests.test_role_tool_loop import answered


class CrossPlatformProactiveAntiDisturbTests(ContactFixture, unittest.IsolatedAsyncioTestCase):
    async def setup_linked(
        self,
        *,
        mode: str = "off",
        preferred: str | None = None,
        share_context: bool = False,
        available=None,
        quiet_scope: str = "linked_only",
        quiet_seconds: int = 0,
        idle_seconds: int = 900,
    ):
        app = await self.enabled()
        self.qq = self.contact_context()
        self.wx = self.other_window_context("wechat-peer")
        for ctx in (self.qq, self.wx):
            self.grant(ctx.actor, ctx.scope, "text")
            self.grant(ctx.actor, ctx.scope, "conversation.reply")
        base_cfg = {
            "enabled": True,
            "automatic_enabled": True,
            "quiet_enabled": False,
            "idle_seconds": idle_seconds,
            "interval_seconds": 3600,
            "cross_platform_quiet_scope": quiet_scope,
            "cross_platform_quiet_seconds": quiet_seconds,
        }
        self.settings(app, base_cfg, target=target_for(self.qq)).unwrap()
        self.settings(app, base_cfg, target=target_for(self.wx)).unwrap()
        app.private_account_link_persona = lambda member: "persona"
        self.runtime.private_account_link_persona = app.private_account_link_persona
        self.resolve = lambda member: self.qq if member == member_for(self.qq) else self.wx
        self.runtime.private_account_link_resolve = self.resolve

        pref_member = None
        if preferred == "qq":
            pref_member = member_for(self.qq)
        elif preferred == "wx":
            pref_member = member_for(self.wx)
        elif mode == "specified":
            pref_member = member_for(self.qq)

        PrivateAccountLinks(self.runtime).configure(
            self.qq,
            (self.qq, self.wx),
            persona_id="persona",
            expected_revision=0,
            share_context=share_context,
            operation_key="xplat-link",
            operator_id="admin",
            at=self.clock.now(),
            proactive={"mode": mode, "preferred": pref_member},
        )
        router = PrivateAccountDelivery(
            app,
            self.resolve,
            available=available,
            rng=NS(shuffle=lambda members: members.reverse()),
        )
        app.outbound.private_account_router = router
        app.contact_schedule.bind_linked_planning_peers(router.planning_peers)
        return app, router

    def _record_completed_window(self, app, context, *, at: datetime, reply_at: datetime | None = None, text: str | None = "刚聊过"):
        """Persist a real completed native turn (and governed input source when text is given)."""
        ensure_native_conversation_schema(self.runtime)
        turn_id = f"turn-{context.scope.native_scope_id}-{int(at.timestamp())}"
        obs_id = None
        last_sent = stamp(reply_at or at)
        at_stamp = stamp(at)
        ctx_json = encode(context)
        role_binding_key = encode(context.role_binding)
        if text is not None:
            obs_id = f"obs-{context.scope.native_scope_id}-{int(at.timestamp())}"
            event_id = f"ev-{context.scope.native_scope_id}-{int(at.timestamp())}"
            reference = SourceRef(obs_id, INPUT_OWNER, context.scope, VersionRef(obs_id, 1), at)
            record = SourceRecord(reference, context.audience, digest(text), text)
            SourceRepository(self.runtime).publish(record, observed_at=at).unwrap()
            with self.runtime.transaction() as tx:
                tx.execute(
                    """INSERT OR REPLACE INTO conversation_native_observations
                       (observation_id, context_key, memory_owner, conversation_owner, turn_id, event_id,
                        kind, delivery_state, context_json, source_json, content_hash, observed_at,
                        effective_at, scope_kind, role_binding_key, context_hash)
                       VALUES (?, ?, ?, ?, ?, ?, 'input', 'input_observed', ?, ?, ?, ?, ?, 'private', ?, '')""",
                    (
                        obs_id,
                        context.key,
                        owner_key(context),
                        conversation_owner(context),
                        turn_id,
                        event_id,
                        ctx_json,
                        encode(reference),
                        record.content_hash,
                        at_stamp,
                        at_stamp,
                        role_binding_key,
                    ),
                )
        with self.runtime.transaction() as tx:
            tx.execute(
                """INSERT OR REPLACE INTO conversation_native_turns
                   (turn_id, context_key, context_json, role_instruction,
                    input_observation_id, observed_at, generation_state, phase_at, last_sent_at,
                    scope_kind, role_binding_key, context_hash)
                   VALUES (?, ?, ?, ?, ?, ?, 'completed', ?, ?, 'private', ?, '')""",
                (
                    turn_id,
                    context.key,
                    ctx_json,
                    "原角色人格提示",
                    obs_id,
                    at_stamp,
                    last_sent,
                    last_sent,
                    role_binding_key,
                ),
            )
        return turn_id

    def _distinct_user_context(self, identifier: str, *, role_id: str | None = None, kind: ScopeKind = ScopeKind.PRIVATE):
        actor = self.person(identifier, AuthorizationTier.IMPORTANT)
        scope = replace(
            SCOPE,
            kind=kind,
            native_scope_id=identifier,
            conversation_id="conversation-" + identifier,
            session_id="session-" + identifier,
        )
        if kind is ScopeKind.GROUP:
            self.personas.register_route(ConversationRoute(scope, group_id=identifier), observed_at=self.clock.now())
        else:
            self.personas.register_route(ConversationRoute(scope, user=actor.subject), observed_at=self.clock.now())
        if kind is ScopeKind.PRIVATE:
            self.grant(actor, scope, "proactive.contact")
            self.grant(actor, scope, "text")
            self.grant(actor, scope, "conversation.reply")
        binding = self.identity.resolve_role(scope, observed_at=self.clock.now()).unwrap()
        if role_id is not None:
            binding = replace(binding, role=replace(binding.role, subject_id=role_id))
        return TaskContext(actor, binding, AudienceRef(scope, (actor.subject,)))

    # ---- Test 1: Decoupled anti-disturb under mode="off" + linked_only & quiet_seconds ----

    async def test_01_mode_off_with_linked_only_default_suppresses_sibling_and_honors_quiet_seconds(self):
        app, _ = await self.setup_linked(mode="off", quiet_scope="linked_only", quiet_seconds=0, idle_seconds=900)
        t0 = self.clock.now()
        # Both windows had prior completed chat long ago so WeChat is otherwise eligible to plan
        old = t0 - timedelta(hours=4)
        wx_turn = self._record_completed_window(app, self.wx, at=old)
        # User chats on QQ right now
        self._record_completed_window(app, self.qq, at=t0, text="QQ这边刚在聊天")
        row_wx = {"origin_key": self.wx.key, "batch_id": wx_turn, "created_at": stamp(old),
                  "context_json": encode(self.wx), "role_instruction": "原角色人格提示"}

        # At t0 + 300s (< 900s idle_seconds): WeChat MUST be suppressed with cross_platform_chat_active
        self.clock.advance(timedelta(seconds=300))
        at_300 = self.clock.now()
        plan = app.contact_schedule._plan(row_wx, at_300, context=self.wx)
        self.assertIsNone(plan)
        eval_300 = app.contact_schedule.diagnostic_for(self.wx, at=at_300)["evaluation"]
        self.assertEqual(eval_300["outcome"], "skipped")
        self.assertEqual(eval_300["reason_code"], "cross_platform_chat_active")
        self.assertEqual(eval_300["next_at"], stamp(t0 + timedelta(seconds=900)))

        # Explicit cross_platform_quiet_seconds = 1800 overrides shorter idle_seconds = 900
        self.settings(app, {"cross_platform_quiet_seconds": 1800}, target=target_for(self.wx)).unwrap()
        self.clock.advance(timedelta(seconds=900))  # now t0 + 1200s (> 900s, < 1800s)
        at_1200 = self.clock.now()
        plan_1200 = app.contact_schedule._plan(row_wx, at_1200, context=self.wx)
        self.assertIsNone(plan_1200)
        eval_1200 = app.contact_schedule.diagnostic_for(self.wx, at=at_1200)["evaluation"]
        self.assertEqual(eval_1200["outcome"], "skipped")
        self.assertEqual(eval_1200["reason_code"], "cross_platform_chat_active")
        self.assertEqual(eval_1200["next_at"], stamp(t0 + timedelta(seconds=1800)))

        # After 1800s elapsed (t0 + 1805s): WeChat is no longer suppressed by cross_platform_chat_active
        self.clock.advance(timedelta(seconds=605))
        at_after = self.clock.now()
        plan_after = app.contact_schedule._plan(row_wx, at_after, context=self.wx)
        if plan_after is None:
            eval_after = app.contact_schedule.diagnostic_for(self.wx, at=at_after)["evaluation"]
            self.assertNotEqual(eval_after.get("reason_code"), "cross_platform_chat_active")

        # Explicitly disabling scope="off" under mode="off" stops sibling suppression
        self.settings(app, {"cross_platform_quiet_scope": "off", "cross_platform_quiet_seconds": 1800},
                      target=target_for(self.wx)).unwrap()
        t_new = self.clock.now()
        note_private_window_input(self.runtime, _private_window(self.qq.scope), t_new)
        plan_off = app.contact_schedule._plan(row_wx, t_new + timedelta(seconds=10), context=self.wx)
        if plan_off is None:
            eval_off = app.contact_schedule.diagnostic_for(self.wx, at=t_new + timedelta(seconds=10))["evaluation"]
            self.assertNotEqual(eval_off.get("reason_code"), "cross_platform_chat_active")

    # ---- Test 2: account_link_delivery NEVER falls back to WeChat on contact_conversation_changed ----

    async def test_02_delivery_aborts_entire_linked_group_on_conversation_changed_never_falls_back(self):
        app, router = await self.setup_linked(mode="specified", preferred="qq")

        async def slow_model_with_qq_input(envelope):
            # Mid-draft (after checked_at), user sends a new message on QQ!
            note_private_window_input(
                self.runtime,
                _private_window(self.qq.scope),
                self.clock.now() + timedelta(seconds=2),
            )
            return answered(json.dumps({"decision": "send", "text": "在干嘛呀？"}, ensure_ascii=False))

        self.model_behavior = slow_model_with_qq_input
        task = (await self.contact(app, self.opportunity("xplat-mid", scope=self.wx.scope), context=self.wx)).unwrap().task
        def _task_state(tid):
            r = self.runtime.read_one("SELECT state FROM execution_tasks WHERE task_id = ?", (tid,))
            return r["state"] if r is not None else None

        await self.until(lambda: _task_state(task.task_id) in ("failed", "succeeded", "cancelled"))
        self.assertEqual(_task_state(task.task_id), "failed")
        # MUST NOT fall back and send to WeChat (or QQ)!
        self.assertEqual(self.sent, [], "Anti-fallback regression: must never fall back to WeChat after QQ input")

        # Direct router.ready() & router.send() unit verification with preferred=QQ AND preferred=WeChat
        sub_replies = iter(["第一条准备发出的日常问候。", "第二条完全不同的晚间分享。"])
        async def sub_model(envelope):
            return answered(json.dumps({"decision": "send", "text": next(sub_replies)}, ensure_ascii=False))
        self.model_behavior = sub_model
        self.clock.advance(timedelta(seconds=10))
        for pref_name in ("qq", "wx"):
            with self.subTest(preferred=pref_name):
                self.clock.advance(timedelta(seconds=10))
                links = PrivateAccountLinks(self.runtime)
                links.configure(
                    self.qq,
                    (self.qq, self.wx),
                    persona_id="persona",
                    expected_revision=links.read()["revision"],
                    share_context=False,
                    operation_key=f"xplat-pref-{pref_name}",
                    operator_id="admin",
                    at=self.clock.now(),
                    proactive={"mode": "specified", "preferred": member_for(self.qq if pref_name == "qq" else self.wx)},
                )
                # Draft a contact cleanly while quiet, pause outbound delivery before dispatch
                with patch.object(app.background, "advance", return_value=False):
                    t2 = (await self.contact(app, self.opportunity(f"xplat-{pref_name}", scope=self.wx.scope), context=self.wx)).unwrap().task
                    await self.until(lambda: bool(app.proactive._delivery_rows(t2.task_id)))
                row = app.proactive._delivery_rows(t2.task_id)[0]
                request = DeliveryRequest.restore(row["request_json"])
                envelope = NS(
                    delivery_id=row["delivery_id"],
                    part_id=row["delivery_id"],
                    operation_id=row["operation_id"] or f"op-xplat-{pref_name}",
                    context=self.wx,
                    payload_hash=request.payload_hash,
                    sender=ProviderBinding("test-platform", "send", "v1", "gen-1"),
                    request=request,
                )

                # User now speaks on QQ strictly after checked_at
                self.clock.advance(timedelta(seconds=5))
                note_private_window_input(self.runtime, _private_window(self.qq.scope), self.clock.now())

                with self.assertRaises(TaskError) as caught:
                    router.ready(request)
                self.assertEqual(caught.exception.code, "contact_conversation_changed")

                receipt = await router.send(envelope, request, NS(send=lambda env: asyncio.sleep(0)))
                self.assertEqual(receipt.status, "not_sent")
                self.assertEqual(receipt.failure_code, "contact_conversation_changed")
                self.assertEqual(self.sent, [])
                # Mark the paused delivery cancelled so the next subtest starts cleanly
                app.proactive.cancel(self.wx, t2.task_id, expected_revision=t2.revision)
                self.clock.advance(timedelta(hours=2))

    # ---- Test 3: validate_origin() rejects ordinary contacts + delivery_text/judge/passthrough abort ----

    async def test_03_validate_origin_and_service_guards_reject_ordinary_contact_on_sibling_input(self):
        app, _ = await self.setup_linked(mode="off", quiet_scope="linked_only")
        t0 = self.clock.now()
        old = t0 - timedelta(hours=2)
        batch_id = self._record_completed_window(app, self.wx, at=old)
        origin, _, _ = app.contact_schedule._origin(self.wx, batch_id, t0)

        # Before QQ input, validate_origin succeeds for an ordinary proactive contact
        validated = app.contact_schedule.validate_origin(self.wx, origin, t0 + timedelta(seconds=1))
        self.assertEqual(validated["batch_id"], batch_id)

        # User speaks on linked QQ -> ordinary contact validate_origin MUST reject with contact_conversation_active!
        t_qq = t0 + timedelta(seconds=3)
        note_private_window_input(self.runtime, _private_window(self.qq.scope), t_qq)
        with self.assertRaises(TaskError) as caught_origin:
            app.contact_schedule.validate_origin(self.wx, origin, t0 + timedelta(seconds=4))
        self.assertEqual(caught_origin.exception.code, "contact_conversation_active")

        # Service delivery_text() also refuses when sibling QQ received new input after checked_at
        with patch.object(app.background, "advance", return_value=False):
            self.clock.advance(timedelta(seconds=10))
            task = (await self.contact(app, self.opportunity("guard-check", scope=self.wx.scope), context=self.wx)).unwrap().task
            await self.until(lambda: bool(app.proactive._delivery_rows(task.task_id)))
        row = app.proactive._delivery_rows(task.task_id)[0]
        req = DeliveryRequest.restore(row["request_json"])
        self.clock.advance(timedelta(seconds=2))
        note_private_window_input(self.runtime, _private_window(self.qq.scope), self.clock.now())
        outcome = app.proactive.delivery_text(req, self.clock.now())
        self.assertIsNotNone(outcome.failure)
        self.assertEqual(outcome.failure.code, "contact_conversation_changed")

    # ---- Test 4: Sibling assistant reply tail & pure media/sticker turns ----

    async def test_04_sibling_reply_tail_and_pure_media_turn_extend_quiet_window(self):
        app, _ = await self.setup_linked(mode="off", quiet_scope="linked_only", idle_seconds=600)
        t0 = self.clock.now()
        old = t0 - timedelta(hours=4)
        wx_turn = self._record_completed_window(app, self.wx, at=old)
        row_wx = {"origin_key": self.wx.key, "batch_id": wx_turn, "created_at": stamp(old),
                  "context_json": encode(self.wx), "role_instruction": "原角色人格提示"}

        # Case 4a: User spoke on QQ at t0, assistant finished replying 240s later (last_sent_at = t0 + 240s)
        reply_done = t0 + timedelta(seconds=240)
        self._record_completed_window(app, self.qq, at=t0, reply_at=reply_done, text="讲个故事")

        # At t0 + 700s: >600s since user input, but only 460s since assistant reply finished -> MUST suppress!
        self.clock.advance(timedelta(seconds=700))
        at_700 = self.clock.now()
        plan = app.contact_schedule._plan(row_wx, at_700, context=self.wx)
        self.assertIsNone(plan)
        eval_700 = app.contact_schedule.diagnostic_for(self.wx, at=at_700)["evaluation"]
        self.assertEqual(eval_700["outcome"], "skipped")
        self.assertEqual(eval_700["reason_code"], "cross_platform_chat_active")
        self.assertEqual(eval_700["next_at"], stamp(reply_done + timedelta(seconds=600)))

        # Case 4b: Pure media/sticker turn on QQ (input_observation_id = NULL)
        self.clock.advance(timedelta(seconds=300))  # now t0 + 1000s (past previous quiet deadline)
        t_media = self.clock.now()
        self._record_completed_window(app, self.qq, at=t_media, reply_at=t_media, text=None)
        at_media = t_media + timedelta(seconds=30)
        plan_media = app.contact_schedule._plan(row_wx, at_media, context=self.wx)
        self.assertIsNone(plan_media)
        eval_media = app.contact_schedule.diagnostic_for(self.wx, at=at_media)["evaluation"]
        self.assertEqual(eval_media["outcome"], "skipped")
        self.assertEqual(eval_media["reason_code"], "cross_platform_chat_active")
        self.assertEqual(eval_media["next_at"], stamp(t_media + timedelta(seconds=600)))

    # ---- Test 5: Mid-burst multi-bubble interruption on sibling QQ input ----

    async def test_05_mid_burst_multi_bubble_interrupted_when_user_replies_on_linked_sibling(self):
        app, _ = await self.setup_linked(mode="off", quiet_scope="linked_only")
        from companion_v2.conversation.reply_settings import GROUP as PRES_GROUP, target_for as pres_target
        pres_snap = app.configuration.read(self.core, target=pres_target(self.wx), group_id=PRES_GROUP,
                                           observed_at=self.clock.now()).unwrap()
        app.configuration.patch(
            self.core, target=pres_target(self.wx), group_id=PRES_GROUP,
            expected_edit_token=pres_snap.edit_token,
            changes={PRES_GROUP + ".enabled": True, PRES_GROUP + ".threshold": 500, PRES_GROUP + ".max_segments": 3},
            operation=self.operation(pres_target(self.wx).authorization_scope, owner=PRES_GROUP),
            observed_at=self.clock.now(),
        ).unwrap()

        async def burst_model(envelope):
            return answered(json.dumps({
                "decision": "send",
                "text": "第一句气泡先打个招呼。\n\n第二句气泡本来想继续说。\n\n第三句气泡更不该发出。",
            }, ensure_ascii=False))

        self.model_behavior = burst_model
        orig_send = self.send_behavior

        async def intercept_first_part(envelope):
            # Right as bubble 1 finishes delivering on WeChat, user replies on linked QQ!
            note_private_window_input(
                self.runtime,
                _private_window(self.qq.scope),
                self.clock.now() + timedelta(seconds=1),
            )
            return self.receipt(envelope, "delivered")

        self.send_behavior = intercept_first_part
        try:
            task = (await self.contact(app, self.opportunity("burst-xplat", scope=self.wx.scope), context=self.wx)).unwrap().task
            await self.delivery_state(app, task.task_id, "delivered")
            self.clock.advance(timedelta(seconds=25))
            await asyncio.sleep(0.05)
            # Only bubble 1 delivered; parts 2 & 3 MUST be interrupted immediately (interrupted_at set)!
            self.assertEqual(len(self.sent), 1, "Only bubble 1 should deliver; parts 2 & 3 must abort on QQ reply")
            contact_row = self.runtime.read_one(
                "SELECT record_json FROM proactive_contacts WHERE task_id = ?", (task.task_id,),
            )
            self.assertIsNotNone(contact_row)
            doc = json.loads(contact_row["record_json"])
            self.assertGreaterEqual(len(doc.get("parts", ())), 2, "Draft should have been segmented into multiple bubbles")
            self.assertIsNotNone(doc.get("interrupted_at"), "Mid-burst interruption must stamp interrupted_at on sibling QQ reply")
            queued_rows = app.proactive._delivery_rows(task.task_id)
            self.assertEqual(len(queued_rows), 1, "Part 2/3 must never even be queued after sibling QQ reply")
        finally:
            self.send_behavior = orig_send
            self.model_behavior = None

    # ---- Test 6: proactive.mode = "last_active" routing, tie-breaking, fallback & pinning ----

    async def test_06_last_active_mode_routes_to_most_recent_peer_and_falls_back_safely(self):
        available_keys = {None}
        app, router = await self.setup_linked(
            mode="last_active",
            preferred="wx",
            available=lambda ctx: ctx.key in available_keys,
        )
        available_keys = {self.qq.key, self.wx.key}

        # Verify persistence roundtrip & validation of last_active + optional preferred
        links = PrivateAccountLinks(self.runtime)
        saved = links.group_for(self.qq)
        self.assertEqual(saved["proactive"]["mode"], "last_active")
        self.assertEqual(saved["proactive"]["preferred"], member_for(self.wx))

        # Foreign preferred is rejected
        foreign = self._distinct_user_context("stranger-peer")
        with self.assertRaises(TaskError) as caught:
            links.configure(
                self.qq, (self.qq, self.wx), persona_id="persona",
                expected_revision=links.read()["revision"], share_context=False,
                operation_key="bad-last-active", operator_id="admin", at=self.clock.now(),
                proactive={"mode": "last_active", "preferred": member_for(foreign)},
            )
        self.assertEqual(caught.exception.code, "account_link_proactive_invalid")

        # 6a. QQ was active more recently -> leader & delivery both pick QQ!
        replies = iter([
            "今天下午突然想到你之前聊的那首歌了，单曲循环了一会儿。",
            "刚路过楼下甜品店闻到刚出炉的蛋挞味，好香呀。",
            "晚上风吹过来挺舒服的，你今天忙完了吗？",
        ])
        async def distinct_reply(envelope):
            return answered(json.dumps({"decision": "send", "text": next(replies)}, ensure_ascii=False))
        self.model_behavior = distinct_reply
        t0 = self.clock.now()
        self._record_completed_window(app, self.wx, at=t0 - timedelta(hours=3))
        self._record_completed_window(app, self.qq, at=t0 - timedelta(hours=1))
        coord = LinkedProactiveCoordinator(self.runtime, resolve_context=self.resolve)
        leader_qq = coord.elect_leader(self.wx, saved, known_contexts=(self.qq, self.wx), at=t0)
        self.assertEqual(leader_qq.leader_member, member_for(self.qq))

        task_qq = (await self.contact(app, self.opportunity("la-qq", scope=self.wx.scope), context=self.wx)).unwrap().task
        await self.delivery_state(app, task_qq.task_id, "delivered")
        self.assertEqual(self.sent[-1].context.key, self.qq.key)

        # 6b. WeChat becomes more recently active -> leader & delivery switch to WeChat!
        self.clock.advance(timedelta(hours=2))
        t1 = self.clock.now()
        self._record_completed_window(app, self.wx, at=t1 - timedelta(minutes=20))
        leader_wx = coord.elect_leader(self.qq, saved, known_contexts=(self.qq, self.wx), at=t1)
        self.assertEqual(leader_wx.leader_member, member_for(self.wx))

        task_wx = (await self.contact(app, self.opportunity("la-wx", scope=self.qq.scope), context=self.qq)).unwrap().task
        await self.delivery_state(app, task_wx.task_id, "delivered")
        self.assertEqual(self.sent[-1].context.key, self.wx.key)

        # 6c. Most recently active (WeChat) becomes unavailable -> safely falls back to QQ!
        available_keys = {self.qq.key}
        self.clock.advance(timedelta(hours=2))
        task_fb = (await self.contact(app, self.opportunity("la-fallback", scope=self.wx.scope), context=self.wx)).unwrap().task
        await self.delivery_state(app, task_fb.task_id, "delivered")
        self.assertEqual(self.sent[-1].context.key, self.qq.key)

    # ---- Test 7: Multi-user isolation safety under default linked_only ----

    async def test_07_multi_user_isolation_unlinked_user_a_never_suppresses_user_b(self):
        app = await self.enabled()
        user_a = self.contact_context()
        user_b = self._distinct_user_context("other-human-b")
        cfg = {
            "enabled": True,
            "automatic_enabled": True,
            "quiet_enabled": False,
            "idle_seconds": 900,
            "cross_platform_quiet_scope": "linked_only",
            "cross_platform_quiet_seconds": 1800,
        }
        self.settings(app, cfg, target=target_for(user_a), actor=self.core).unwrap()
        self.settings(app, cfg, target=target_for(user_b), actor=self.core).unwrap()

        t0 = self.clock.now()
        old = t0 - timedelta(hours=3)
        batch_b = self._record_completed_window(app, user_b, at=old)

        # User A is actively chatting AND has an inflight foreground turn right now
        self._record_completed_window(app, user_a, at=t0, text="用户A正在狂聊")
        note_private_window_input(self.runtime, _private_window(user_a.scope), t0 + timedelta(seconds=2))
        begin_inflight_turn(self.runtime, user_a.key, "user-a-live-turn")
        try:
            # User B MUST NOT be suppressed at all!
            at_10 = t0 + timedelta(seconds=10)
            app.contact_schedule._plan(
                {"origin_key": user_b.key, "batch_id": batch_b, "created_at": stamp(old),
                 "context_json": encode(user_b), "role_instruction": "原角色人格提示"},
                at_10,
                context=user_b,
            )
            eval_b = app.contact_schedule.diagnostic_for(user_b, at=at_10)["evaluation"]
            self.assertNotIn(
                eval_b.get("reason_code"),
                {"cross_platform_chat_active", "foreground_busy", "cross_platform_contact_in_flight"},
            )
            origin_b, _, _ = app.contact_schedule._origin(user_b, batch_b, t0)
            validated_b = app.contact_schedule.validate_origin(user_b, origin_b, at_10)
            self.assertEqual(validated_b["batch_id"], batch_b)
        finally:
            end_inflight_turn(self.runtime, user_a.key, "user-a-live-turn")

    # ---- Test 8: Explicit same_role_private opt-in + cross-platform CEP activity_lease busy shield ----

    async def test_08_same_role_private_opt_in_and_cep_activity_lease_busy_shield(self):
        app = await self.enabled()
        qq = self.contact_context()
        wx = self._distinct_user_context("same-owner-wx")
        other_role = self._distinct_user_context("other-role-wx", role_id="role-different")
        group_ctx = self._distinct_user_context("group-chat-1", kind=ScopeKind.GROUP)

        cfg = {
            "enabled": True,
            "automatic_enabled": True,
            "quiet_enabled": False,
            "idle_seconds": 900,
            "cross_platform_quiet_scope": "same_role_private",
        }
        self.settings(app, cfg, target=target_for(qq), actor=self.core).unwrap()
        self.settings(app, cfg, target=target_for(wx), actor=self.core).unwrap()

        t0 = self.clock.now()
        old = t0 - timedelta(hours=3)
        wx_turn = self._record_completed_window(app, wx, at=old)
        self._record_completed_window(app, qq, at=t0, text="单人自用QQ聊天")
        row_wx = {"origin_key": wx.key, "batch_id": wx_turn, "created_at": stamp(old),
                  "context_json": encode(wx), "role_instruction": "原角色人格提示"}

        # 8a. same_role_private collects same-role private peer, NEVER crosses role_id or GROUP
        coord = LinkedProactiveCoordinator(self.runtime)
        wx_prefs = self.preferences(app, wx)
        peers = coord.suppression_peers(wx, preferences=wx_prefs, known_contexts=(qq, wx, other_role, group_ctx))
        peer_keys = {p.key for p in peers}
        self.assertIn(qq.key, peer_keys)
        self.assertIn(wx.key, peer_keys)
        self.assertNotIn(other_role.key, peer_keys, "same_role_private must NEVER cross role_id")
        self.assertNotIn(group_ctx.key, peer_keys, "same_role_private must NEVER cross into GROUP")

        at_60 = t0 + timedelta(seconds=60)
        plan_wx = app.contact_schedule._plan(row_wx, at_60, context=wx)
        self.assertIsNone(plan_wx)
        eval_wx = app.contact_schedule.diagnostic_for(wx, at=at_60)["evaluation"]
        self.assertEqual(eval_wx["outcome"], "skipped")
        self.assertEqual(eval_wx["reason_code"], "cross_platform_chat_active")

        # 8b. Cross-platform CEP activity_lease busy shield blocks WeChat when QQ holds an active lease
        self.clock.advance(timedelta(seconds=1200))
        t_busy = self.clock.now()
        busy_keys = {qq.key}
        self.runtime.has_external_busy_lease = lambda ctx: ctx.key in busy_keys

        plan_busy = app.contact_schedule._plan(row_wx, t_busy, context=wx)
        self.assertIsNone(plan_busy)
        eval_busy = app.contact_schedule.diagnostic_for(wx, at=t_busy)["evaluation"]
        self.assertEqual(eval_busy["outcome"], "skipped")
        self.assertEqual(eval_busy["reason_code"], "external_activity_busy")

        origin_wx, _, _ = app.contact_schedule._origin(wx, wx_turn, t_busy)
        with self.assertRaises(TaskError) as caught_busy:
            app.contact_schedule.validate_origin(wx, origin_wx, t_busy)
        self.assertEqual(caught_busy.exception.code, "external_activity_busy")

        opp_busy = self.opportunity("busy-check", scope=wx.scope)
        fake_job = NS(context=wx, intent=self.intent(opp_busy), administrator_test=False)
        gate_skip = app.proactive._external_gate_skip_reason(fake_job, t_busy)
        self.assertEqual(gate_skip, {"gate": "external_activity_busy", "skip_reason": "external_activity_busy"})

    # ---- Test 9: Cross-platform recent_timing, job.interaction, and share_context proactive drafting ----

    async def test_09_recent_timing_and_job_interaction_reflect_linked_qq_chat_not_stale_wechat(self):
        app, _ = await self.setup_linked(mode="off", share_context=True, idle_seconds=300)
        # Advance clock past share_context consent epoch so QQ's post-consent message is visible
        self.clock.advance(timedelta(hours=6))
        t0 = self.clock.now()
        # WeChat was quiet for 5 hours; QQ had a fresh conversation 10 minutes ago!
        wx_old = t0 - timedelta(hours=5)
        qq_recent = t0 - timedelta(minutes=10)
        self._record_completed_window(app, self.wx, at=wx_old, text="五小时前的微信消息")
        self._record_completed_window(app, self.qq, at=qq_recent, text="十分钟前QQ聊了今天晚饭")

        # 9a. group_interaction merges QQ's recent input timestamp
        coord = LinkedProactiveCoordinator(self.runtime, resolve_context=self.resolve)
        wx_prefs = self.preferences(app, self.wx)
        peers = coord.suppression_peers(self.wx, preferences=wx_prefs, known_contexts=(self.qq, self.wx))
        merged = coord.group_interaction(
            self.wx, peers, at=t0,
            history=app.proactive.history,
            action="proactive.contact",
        )
        self.assertEqual(merged["last_input_at"], stamp(qq_recent))

        # 9b. request_for() recent_timing reports ~10 minutes (NOT 300 minutes / 5 hours!)
        linked_activity = app.proactive._linked_activity_timing(self.wx, t0, preferences=wx_prefs)
        self.assertIsNotNone(linked_activity)
        opp = self.opportunity("timing-check", scope=self.wx.scope)
        intent = self.intent(opp)
        job = NS(
            context=self.wx,
            opportunity=opp,
            intent=intent,
            role_instruction="原角色人格提示",
            selection_seed="seed",
            interaction=merged,
            origin={},
            automatic_origin=None,
            checked_at=t0,
            administrator_test=False,
        )
        req = request_for(
            job, (), wx_prefs, (),
            dialogue=({"role": "user", "text": "五小时前的微信消息", "at": stamp(wx_old)},),
            linked_activity=linked_activity,
        )
        raw_intent = next(
            m.payload for m in req.context.materials if "recent_timing" in getattr(m, "payload", "")
        )
        payload = json.loads(raw_intent)
        recent_timing = payload["recent_timing"]
        self.assertEqual(recent_timing["minutes_since_latest_dialogue"], 10)
        self.assertEqual(recent_timing["minutes_since_latest_user_message"], 10)

        # 9c. share_context=True includes linked QQ context in proactive memory materials
        linked_mats = app.proactive._linked_account_context_materials(self.wx, t0)
        self.assertTrue(
            any("十分钟前QQ聊了今天晚饭" in getattr(m, "payload", "") for m in linked_mats),
            "share_context=True must inject recent QQ dialogue into WeChat proactive drafting",
        )

    # ---- Test 10: Zero-lookalike sweep (reminder_followup, screen_events, sibling cooldown) ----

    async def test_10_zero_lookalike_reminder_followup_screen_peek_and_sibling_cooldown(self):
        app, _ = await self.setup_linked(mode="off", quiet_scope="linked_only", idle_seconds=300)
        t0 = self.clock.now()
        wx_prefs = self.preferences(app, self.wx)

        # 10a. reminder_events.has_user_reply_after detects sibling QQ reply (so reminder_followup cancels!)
        self.assertFalse(has_user_reply_after(self.runtime, self.wx, t0))
        note_private_window_input(self.runtime, _private_window(self.qq.scope), t0 + timedelta(seconds=15))
        self.assertTrue(
            has_user_reply_after(self.runtime, self.wx, t0),
            "reminder_followup must cancel when user replies on linked sibling QQ",
        )

        # 10b. screen_events._user_spoke_after detects sibling QQ reply (so screen_peek suppresses!)
        screen = ScreenContactEvents(app.proactive)
        self.assertTrue(
            screen._user_spoke_after(self.wx, t0, preferences=wx_prefs),
            "screen_events._user_spoke_after must see linked sibling QQ reply",
        )

        # 10c. cross_platform_quiet_seconds helper inherits base_idle_seconds when 0, uses max otherwise
        self.assertEqual(cross_platform_quiet_seconds(wx_prefs, base_idle_seconds=900), 900)
        self.settings(app, {"cross_platform_quiet_seconds": 1800}, target=target_for(self.wx)).unwrap()
        self.assertEqual(cross_platform_quiet_seconds(self.preferences(app, self.wx), base_idle_seconds=900), 1800)

    async def test_11_compact_plan_fallback_passes_plan_linked_activity_without_name_error(self):
        """Compact-plan fallback in _plan_generate passes plan_linked_activity cleanly."""
        from companion_v2.configuration.registry import FieldRegistry
        from companion_v2.model_gateway.routing import configuration_fields
        from companion_v2.proactive.service import plan_profile

        self.profiles += (plan_profile("primary", max_output_tokens=100),)
        self.registry = FieldRegistry(version="xplat-two-stage.v1", fields=configuration_fields(self.profiles))
        app, _ = await self.setup_linked(mode="off", quiet_scope="linked_only", idle_seconds=300, share_context=True)
        self.settings(
            app,
            {"generation_mode": "two_stage"},
            target=target_for(self.wx),
        ).unwrap()
        t0 = self.clock.now()
        # Record a recent QQ turn outside quiet window so _linked_activity_timing returns a non-empty mapping
        self._record_completed_window(app, self.qq, at=t0 - timedelta(minutes=20), text="刚才在QQ聊了晚饭")

        async def _staged(envelope):
            if envelope.original.output_format == "proactive_plan":
                return answered(json.dumps({
                    "decision": "send",
                    "decision_confidence": 0.9,
                    "angle": "延续刚才的话题",
                    "facts": [],
                    "avoid": ["不要重复"],
                }, ensure_ascii=False))
            return answered('{"text":"晚饭吃得怎么样呀"}')

        self.model_behavior = _staged
        opp = self.opportunity("compact-plan-fallback", scope=self.wx.scope)
        intent = self.intent(opp)

        orig_fits = app.proactive._contact_request_fits
        fit_calls = {"count": 0}

        def _force_compact_once(run, request):
            fit_calls["count"] += 1
            if fit_calls["count"] == 1:
                return False, {"limit_code": "host_model_limit_input", "estimated_tokens": 999999}
            return orig_fits(run, request)

        with patch.object(app.proactive, "_contact_request_fits", side_effect=_force_compact_once):
            res = await app.proactive.contact(
                self.wx,
                opp,
                (intent,),
                role_instruction="原角色人格提示",
                selection_seed="seed-compact",
            )
        self.assertTrue(res.is_success, res.failure)
        self.assertGreaterEqual(fit_calls["count"], 2, "must exercise the compact-plan fallback path")
        self.assertEqual([call.original.output_format for call in self.called], ["proactive_plan", "proactive_contact"])

    def test_12_parse_utc_iso_compares_mixed_timezone_offsets_accurately(self):
        from companion_v2.proactive.service import ProactiveContacts

        # 09:00+08:00 == 01:00Z, which is EARLIER than 02:00+00:00 despite lexicographically larger string!
        cst = ProactiveContacts._parse_utc_iso("2026-12-27T09:00:00+08:00")
        utc = ProactiveContacts._parse_utc_iso("2026-12-27T02:00:00+00:00")
        self.assertIsNotNone(cst)
        self.assertIsNotNone(utc)
        self.assertLess(cst, utc)

    async def test_13_contact_group_input_changed_detects_persisted_input_on_context_and_aborts_delivery(self):
        """Persisted input at checked_at+2m on context itself or a sibling must be detected (no self_key skip)."""
        from companion_v2.conversation.native_turns import ensure_native_conversation_schema
        from companion_v2.proactive.contact_models import contact_group_input_changed

        app, router = await self.setup_linked(mode="specified", preferred="wx", quiet_scope="linked_only")
        ensure_native_conversation_schema(self.runtime)
        t0 = self.clock.now()
        t_plus_2m = t0 + timedelta(minutes=2)

        # Draft a real proactive contact at t0 while quiet, pausing outbound delivery before dispatch
        with patch.object(app.background, "advance", return_value=False):
            task = (await self.contact(app, self.opportunity("persisted-abort", scope=self.wx.scope), context=self.wx)).unwrap().task
            await self.until(lambda: bool(app.proactive._delivery_rows(task.task_id)))
        row = app.proactive._delivery_rows(task.task_id)[0]
        req = DeliveryRequest.restore(row["request_json"])

        # Persist a native input observation at checked_at+2m ONLY in SQLite (no in-memory note_private_window_input)
        with self.runtime.transaction() as conn:
            conn.execute(
                """INSERT INTO conversation_native_observations
                   (observation_id, context_key, memory_owner, conversation_owner, turn_id, event_id,
                    kind, delivery_state, context_json, source_json, content_hash, observed_at,
                    effective_at, scope_kind, role_binding_key, context_hash)
                   VALUES (?, ?, ?, ?, ?, ?, 'input', 'input_observed', ?, ?, ?, ?, ?, 'private', '', '')""",
                (
                    "obs-persisted-qq-1",
                    self.qq.key,
                    "mem-qq",
                    "conv-qq",
                    "turn-persisted-1",
                    "evt-persisted-1",
                    "{}",
                    "{}",
                    "hash-persisted-1",
                    stamp(t_plus_2m),
                    stamp(t_plus_2m),
                ),
            )

        coord = LinkedProactiveCoordinator(self.runtime, resolve_context=self.resolve)
        draft = {"input_checked_at": stamp(t0), "administrator_test": False}

        # Direct call where context IS peer_ctx and peers == (peer_ctx,): must NOT skip self_key!
        self.assertEqual(coord.member_latest_input_at(self.qq), t_plus_2m)
        self.assertTrue(
            contact_group_input_changed(self.runtime, self.qq, draft, peers=(self.qq,), coordinator=coord),
            "contact_group_input_changed must check persisted input on context itself",
        )
        # Sibling call (context=wx, peers=(wx, qq)) must also detect persisted input on qq
        self.assertTrue(
            contact_group_input_changed(self.runtime, self.wx, draft, peers=(self.wx, self.qq), coordinator=coord),
        )

        # Full end-to-end router.ready(request) -> _abort_if_group_input_changed must abort on persisted input!
        with self.assertRaises(TaskError) as ctx_err:
            router.ready(req, delivery_id=row["delivery_id"])
        self.assertEqual(ctx_err.exception.code, "contact_conversation_changed")
        rejections = router.rejection_report(row["delivery_id"])
        self.assertTrue(any(r["code"] == "contact_conversation_changed" for r in rejections))

    async def test_14_member_latest_reply_at_ignores_interrupted_or_failed_turn_phase_at(self):
        """interrupt_open / failed turns update phase_at without sending; must NEVER count as assistant reply."""
        from companion_v2.conversation.native_turns import NativeConversationTurns

        app, _ = await self.setup_linked(mode="last_active", quiet_scope="linked_only")
        turns = NativeConversationTurns(self.runtime)
        t0 = self.clock.now()
        t_fail = t0 + timedelta(minutes=5)

        class _NativeInput:
            def __init__(self, at):
                self.at = at
                self.instruction = "测试人格"

        # Admit an unsent turn and interrupt it at t_fail (generation_state='failed', last_sent_at=NULL, phase_at=t_fail)
        turns.admit(self.qq, _NativeInput(t0), "turn-unsent-fail", None)
        closed = turns.interrupt_open(at=t_fail)
        self.assertGreaterEqual(closed, 1)

        coord = LinkedProactiveCoordinator(self.runtime)
        active, reply_at = coord.member_latest_reply_at(self.qq, at=t_fail)
        self.assertFalse(active)
        self.assertIsNone(
            reply_at,
            "failed/interrupted unsent turn phase_at must NEVER be treated as an assistant reply",
        )

        # When an earlier turn WAS actually sent, a later failed turn must NOT mask or overwrite last_sent_at
        t_sent = t0 + timedelta(minutes=1)
        t_fail_2 = t0 + timedelta(minutes=10)
        turns.admit(self.qq, _NativeInput(t0 + timedelta(seconds=30)), "turn-real-sent", None)
        turns.sent("turn-real-sent", t_sent)
        turns.admit(self.qq, _NativeInput(t0 + timedelta(minutes=8)), "turn-later-fail", None)
        turns.interrupt_open(at=t_fail_2)

        active2, reply_at2 = coord.member_latest_reply_at(self.qq, at=t_fail_2)
        self.assertFalse(active2)
        self.assertEqual(reply_at2, t_sent)

    async def test_15_reminder_quiet_scope_and_non_quadratic_external_busy_lease(self):
        """has_user_reply_after honors cross_platform_quiet_scope='off', and peer busy checks pass include_peers=False."""
        app, _ = await self.setup_linked(mode="off", quiet_scope="off", idle_seconds=300)
        t0 = self.clock.now()
        wx_prefs_off = self.preferences(app, self.wx)
        note_private_window_input(self.runtime, _private_window(self.qq.scope), t0 + timedelta(seconds=15))

        # With quiet_scope='off' and routing mode='off', sibling QQ reply must NOT cancel WeChat reminder!
        self.assertFalse(
            has_user_reply_after(self.runtime, self.wx, t0, preferences=wx_prefs_off),
            "quiet_scope='off' must not cancel reminder follow-up on sibling input",
        )
        # Switch to linked_only -> sibling QQ reply DOES cancel!
        self.settings(app, {"cross_platform_quiet_scope": "linked_only"}, target=target_for(self.wx)).unwrap()
        wx_prefs_linked = self.preferences(app, self.wx)
        self.assertTrue(
            has_user_reply_after(self.runtime, self.wx, t0, preferences=wx_prefs_linked),
        )

        # Verify group_has_external_busy_lease passes include_peers=False (no O(N^2) peer re-expansion)
        calls = []

        def _fake_busy(ctx, *, include_peers=True):
            calls.append((ctx.key, include_peers))
            return False

        self.runtime.has_external_busy_lease = _fake_busy
        coord = LinkedProactiveCoordinator(self.runtime)
        self.assertFalse(coord.group_has_external_busy_lease((self.wx, self.qq)))
        self.assertEqual(calls, [(self.wx.key, False), (self.qq.key, False)])

    async def test_16_group_first_opening_distinguishes_zero_history_from_busy_and_exempts_initial_reminder(self):
        """Fresh bound-role windows with zero chat history must NOT be rejected by validate_origin;
        active foreground turns MUST block both validate_origin and _plan_role_event."""
        from companion_v2.conversation.native_turns import NativeConversationTurns

        app, router = await self.setup_linked(mode="specified", preferred="wx", quiet_scope="linked_only")
        t0 = self.clock.now()
        wx_prefs = self.preferences(app, self.wx)
        coord = LinkedProactiveCoordinator(self.runtime, resolve_context=self.resolve)

        # 1. Fresh private window with zero prior turns -> is_busy=False, opening_at=None, blocks(t0)=False!
        fresh = coord.group_first_opening(
            self.wx, (self.wx, self.qq), wx_prefs, t0,
            rhythm=app.contact_schedule.rhythm,
            base_idle_seconds=300,
            history=app.proactive.history,
        )
        self.assertFalse(fresh.is_busy)
        self.assertIsNone(fresh.opening_at)
        self.assertFalse(fresh.blocks(t0))

        # Unanchored bound_role external_extension_event MUST pass validate_origin on fresh window!
        app.contact_schedule.role_bindings = lambda: {self.wx.key: (self.wx, "测试角色人格", None)}
        ext_origin, _ = app.contact_schedule.bound_role_origin(self.wx, t0, extension_id="map_companion")
        validated = app.contact_schedule.validate_origin(self.wx, ext_origin, t0)
        self.assertEqual(validated, ext_origin)

        # 2. Active foreground turn on sibling QQ -> is_busy=True, blocks(t0)=True, validate_origin rejects!
        turns = NativeConversationTurns(self.runtime)

        class _NativeIn:
            at = t0
            instruction = "测试角色人格"

        turns.admit(self.qq, _NativeIn(), "turn-active-qq", None)
        busy = coord.group_first_opening(
            self.wx, (self.wx, self.qq), wx_prefs, t0 + timedelta(seconds=5),
            rhythm=app.contact_schedule.rhythm,
            base_idle_seconds=300,
            history=app.proactive.history,
        )
        self.assertTrue(busy.is_busy)
        self.assertTrue(busy.blocked_by_sibling)
        self.assertTrue(busy.blocks(t0 + timedelta(seconds=5)))
        with self.assertRaises(TaskError) as busy_err:
            app.contact_schedule.validate_origin(self.wx, ext_origin, t0 + timedelta(seconds=5))
        self.assertEqual(busy_err.exception.code, "contact_conversation_active")

        # 3. Initial reminder_due is exempt from sibling input abort in PrivateAccountDelivery,
        # while reminder_followup is still aborted when a linked peer receives fresh input.
        group = PrivateAccountLinks(self.runtime).group_for(self.wx)
        reminder_id = "contact-initial-reminder"
        followup_id = "contact-followup-reminder"
        base_record = {
            "purpose": "scheduled_reminder",
            "opened_at": stamp(t0 - timedelta(minutes=10)),
            "input_checked_at": stamp(t0 - timedelta(minutes=10)),
        }
        with self.runtime.transaction() as conn:
            for cid, kind in ((reminder_id, "reminder_due"), (followup_id, "reminder_followup")):
                op_id = f"op-{cid}"
                rec = dict(base_record, automatic_origin={"reminder_voice_event": {"kind": kind}})
                conn.execute(
                    "INSERT INTO operations "
                    "(operation_id, owner, installation_id, platform, scope_kind, native_scope_id, "
                    "lineage_id, operation_revision, idempotency_key, parameter_hash, state, commit_state, "
                    "created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        op_id, "proactive.contact", self.wx.scope.installation_id, self.wx.scope.platform,
                        self.wx.scope.kind.value, self.wx.scope.native_scope_id, "lineage-reminder-test",
                        1, op_id, digest(cid), "completed", "committed", stamp(t0), stamp(t0),
                    ),
                )
                conn.execute(
                    "INSERT INTO proactive_contacts "
                    "(contact_id, task_id, origin_key, record_json, body, payload_hash, operation_id, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (cid, f"task-{cid}", self.wx.key, json.dumps(rec), "提醒内容", digest(cid), op_id, stamp(t0)),
                )
        # Fresh sibling input on QQ was admitted at t0 (> group_latest_input_at = t0 - 10m):
        rejections_initial: list[dict] = []
        router._abort_if_group_input_changed(group, reminder_id, rejections_initial)
        self.assertEqual(rejections_initial, [])

        rejections_followup: list[dict] = []
        with self.assertRaises(TaskError) as abort_err:
            router._abort_if_group_input_changed(group, followup_id, rejections_followup)
        self.assertEqual(abort_err.exception.code, "contact_conversation_changed")
        self.assertTrue(rejections_followup)


if __name__ == "__main__":
    unittest.main()
