"""Unit tests for proactive context continuity (#1120), shared cache prefix, and persona-adaptive afterglow (#730)."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
import threading
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from astrbot_host.core_reply_perception import (
    _PROACTIVE_SESSION_START_ANCHOR,
    _host_history_keys,
    _sync_native_contact_history,
    eager_append_background_delivery_to_conversation,
)
from astrbot_host.external_memory import prepare_background_external_memory
from astrbot_host.multi_session import persona_conversation
from companion_v2.adapters.astrbot.model_wire import build_wire
from companion_v2.agenda.models import AgendaTarget, Schedule
from companion_v2.capabilities.memory_push import PUSH_PROACTIVE_MESSAGE
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.conversation.flow import ConversationPolicy
from companion_v2.conversation.foreground import (
    BackgroundPromptTrigger,
    PromptMaterial,
    PromptRequest,
    SealedForegroundContext,
)
from companion_v2.conversation.style_context import EXPRESSION_STYLE_INSTRUCTION
from companion_v2.decision.prompt import render_proactive_judge_prescreen_state
from companion_v2.delivery.service import DeliveryRequest
from companion_v2.execution.models import digest, encode, stamp
from companion_v2.foundation.refs import AudienceRef, ScopeKind, SourceRef, SubjectKind, SubjectRef, VersionRef
from companion_v2.model_gateway.cache_diagnostics import signature_for_payload
from companion_v2.model_gateway.models import ModelEnvelope
from companion_v2.model_gateway.routing import configuration_fields as model_fields
from companion_v2.proactive import afterglow, cadence, persona_judge, prompts, relationship_events, rhythm
from companion_v2.proactive.configuration import GROUP
from companion_v2.proactive.contact_models import ContactIntent
from companion_v2.proactive.models import EvidenceSnapshot, Opportunity, Thought, ThoughtKind
from companion_v2.proactive.prompt_templates import (
    CASUAL_IM_EXPRESSION_INSTRUCTION,
    CASUAL_IM_LENGTH_INSTRUCTION,
)
from companion_v2.proactive.service import (
    _PUSHED_CONTACT_CACHE_MAX,
    ProactiveContacts,
    contact_profile,
    persona_judge_profile,
    plan_profile,
)
from companion_v2.proactive.staged_prompts import plan_request_for, write_request_for
from companion_v2.role_work.state import continuity as state_continuity
from companion_v2.sources import governance as source_governance
from companion_v2.sources.models import SourceRecord
from companion_v2.storage.repositories import OperationRepository
from companion_v2.system_prompts import background_rules
from tests.contact_schedule_support import ContactScheduleFixture
from tests.test_management_access import NOW, ROLE, SCOPE
from tests.test_role_tool_loop import answered


class _RecordingMemoryPush:
    def __init__(self):
        self.records = []

    async def push(self, record):
        self.records.append(record)


class _FakeConvManager:
    def __init__(self, *, curr_cid="conv-live", initial_history=None):
        self.curr_cid = curr_cid
        self.conversations = {}
        if curr_cid:
            self.conversations[(None, curr_cid)] = list(initial_history or [])
        self.updates = []
        self.lock_entries = []

    def seed(self, umo, cid, history):
        self.conversations[(umo, cid)] = list(history)

    async def get_curr_conversation_id(self, umo):
        return self.curr_cid

    async def get_conversation(self, umo, cid, create_if_not_exists=False):
        key = (umo, cid)
        if key not in self.conversations:
            if (None, cid) in self.conversations:
                self.conversations[key] = list(self.conversations[(None, cid)])
            else:
                return None
        return NS(cid=cid, history=json.dumps(self.conversations[key], ensure_ascii=False))

    async def update_conversation(self, umo, cid, history=None, **_kwargs):
        self.conversations[(umo, cid)] = list(history or [])
        self.updates.append((umo, cid, list(history or [])))


class ProactiveArchiveSafeAndAncestryTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    async def test_historical_receipts_survive_5m_10m_45m_ttl_and_live_owner_guard_mutations(self):
        app = await self.enabled()
        self.settings(app, {"dedup_enabled": False, "max_contacts_24h": 20}).unwrap()
        context = self.contact_context()
        at = self.clock.now()
        ttl_cases = (
            ("loc-5m", "test.reality.location", timedelta(minutes=5), "刚看到你快到家附近啦。"),
            ("travel-10m", "test.reality.travel", timedelta(minutes=10), "路上顺顺利利的呀。"),
            ("weather-45m", "test.proactive.weather_change", timedelta(minutes=45), "外面起风了记得添件外套。"),
        )
        requests = []
        for idx, (sid, owner, ttl, body_text) in enumerate(ttl_cases):
            ref = SourceRef(sid, owner, SCOPE, VersionRef(sid, 1), at, expires_at=at + ttl)
            payload = json.dumps({"note": sid, "_receipt": "r"}, ensure_ascii=False)
            app.proactive.sources.publish(
                SourceRecord(ref, context.audience, digest(payload), payload),
                observed_at=at,
            ).unwrap()

            async def _reply(_env, txt=body_text):
                return answered(json.dumps({"decision": "send", "text": txt}, ensure_ascii=False))

            self.model_behavior = _reply
            opp = self.opportunity(f"ttl-{idx}")
            task = (await self.contact(app, opp, (self.intent(opp, sources=(ref,)),))).unwrap().task
            row = await self.delivery_state(app, task.task_id, "delivered")
            requests.append((DeliveryRequest.restore(row["request_json"]), body_text))
            self.advance(app, 1)

        # Bind a live owner guard that passes at send time, then fails later (simulating calendar rev 2->3 mutation).
        calendar_mutated = [False]
        def _cal_guard(_record, _at):
            if calendar_mutated[0]:
                raise ValueError("calendar revised to rev 3")
        guard = source_governance.bind(app.runtime, "test.proactive.calendar", _cal_guard)
        self.addCleanup(guard.close)

        mutated_ref = SourceRef("cal-rev", "test.proactive.calendar", SCOPE, VersionRef("cal-rev", 2), self.clock.now())
        cal_payload = json.dumps({"event": "meeting", "_receipt": "r"}, ensure_ascii=False)
        app.proactive.sources.publish(
            SourceRecord(mutated_ref, context.audience, digest(cal_payload), cal_payload),
            observed_at=self.clock.now(),
        ).unwrap()

        async def _cal_reply(_env):
            return answered(json.dumps({"decision": "send", "text": "下午的日程别忘了呀。"}, ensure_ascii=False))

        self.model_behavior = _cal_reply
        opp = self.opportunity("cal-rev-opp")
        cal_task = (await self.contact(app, opp, (self.intent(opp, sources=(mutated_ref,)),))).unwrap().task
        cal_row = await self.delivery_state(app, cal_task.task_id, "delivered")
        cal_req = DeliveryRequest.restore(cal_row["request_json"])

        # Advance 60 minutes: ALL 5m / 10m / 45m TTLs are now expired AND calendar owner guard fails!
        self.clock.advance(timedelta(minutes=60))
        calendar_mutated[0] = True
        now = self.clock.now()
        for req, expected_text in (*requests, (cal_req, "下午的日程别忘了呀。")):
            # Live non-historical read MUST still fail on expired TTL / mutated guard.
            with self.assertRaises(Exception):
                app.proactive._draft(req, now, historical=False)
            # Archive-safe historical read MUST succeed and preserve exact delivered text!
            hist = app.proactive.history_text(req, now).unwrap()
            self.assertEqual(hist.text, expected_text)

        recent = app.background_history.recent(context).unwrap()
        recent_texts = {item["text"] for item in recent}
        for _, expected_text in (*requests, (cal_req, "下午的日程别忘了呀。")):
            self.assertIn(expected_text, recent_texts)
        for item in recent:
            self.assertEqual(item["role"], "assistant")
            self.assertEqual(item["origin"], "proactive_self")

    async def test_completed_or_cancelled_reminder_stays_readable_in_history(self):
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        context = self.contact_context()
        target = AgendaTarget(SCOPE, context.role_binding.role, self.important.subject)
        app.agenda.create_reminder(
            self.important,
            target=target,
            reminder_id="rem-archive",
            message="记得吃维C呀。",
            schedule=Schedule(self.clock.now(), "UTC"),
            operation=self.operation(SCOPE, owner="agenda"),
            expected_role_revision=context.role_binding.revision,
            observed_at=self.clock.now(),
        ).unwrap()
        app.notify()
        await self.until(lambda: app.runtime.read_one(
            "SELECT 1 FROM background_deliveries WHERE owner = 'agenda.reminder' AND state = 'delivered'", (),
        ))
        # Cancel / dismiss the reminder after delivery (increments occurrence revision & sets state='cancelled').
        app.agenda.change_reminder(
            self.important,
            target=target,
            reminder_id="rem-archive",
            action="cancel",
            expected_revision=1,
            expected_role_revision=context.role_binding.revision,
            operation=self.operation(SCOPE, owner="agenda"),
            observed_at=self.clock.now(),
        ).unwrap()
        recent = app.background_history.recent(context).unwrap()
        self.assertEqual(len(recent), 1)
        self.assertEqual(recent[0]["owner"], "agenda.reminder")
        self.assertEqual(recent[0]["text"], "记得吃维C呀。")

    async def test_ancestry_non_cascade_and_warning_log_on_revoked_ancestor(self):
        app = await self.enabled()
        self.settings(app, {"dedup_enabled": False}).unwrap()
        source = self.source(app, "ancestor-src")
        opp1 = self.opportunity("anc-1")
        t1 = (await self.contact(app, opp1, (self.intent(opp1, sources=(source,)),))).unwrap().task
        await self.delivery_state(app, t1.task_id, "delivered")
        self.advance(app, 1)

        async def _second_reply(_env):
            return answered(json.dumps({"decision": "send", "text": "第二条独立确认的消息。"}, ensure_ascii=False))

        self.model_behavior = _second_reply
        opp2 = self.opportunity("anc-2")
        t2 = (await self.contact(app, opp2)).unwrap().task
        await self.delivery_state(app, t2.task_id, "delivered")

        # Explicitly revoke ancestor's source: Contact #1 hides, Contact #2 SURVIVES!
        app.proactive.sources.revoke(source, expected_governance_revision=1, observed_at=self.clock.now()).unwrap()
        with self.assertLogs("companion_v2.delivery.history", level="WARNING") as logs:
            recent = app.background_history.recent(self.contact_context()).unwrap()
        self.assertEqual([item["text"] for item in recent], ["第二条独立确认的消息。"])
        self.assertTrue(any("delivery_history_item_skipped" in line and "source_revoked" in line for line in logs.output))


class ProactiveEagerTailAppendAndPostDeliveryPushTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    async def test_eager_tail_append_times_out_while_session_is_busy(self):
        scope = NS(kind=ScopeKind.PRIVATE, platform="aiocqhttp", session_id="10001",
                   conversation_id="astrbot-conversation:cid-1")
        delivery = {"owner": "proactive.contact", "context": NS(scope=scope),
                    "delivered_at": "2026-12-05T11:15:21+00:00", "text": "外面起风啦"}
        manager = _FakeConvManager(curr_cid="cid-1", initial_history=[])
        native = NS(conversation_manager=manager)
        lock = asyncio.Lock()
        with (patch("astrbot_host.core_reply_perception._acquire_session_lock", return_value=lock),
              patch("astrbot_host.core_reply_perception._EAGER_APPEND_TIMEOUT_SECONDS", 0.05)):
            async with lock:
                with self.assertLogs("astrbot_host.core_reply_perception", level="WARNING"):
                    self.assertFalse(await asyncio.wait_for(
                        eager_append_background_delivery_to_conversation(native, delivery), timeout=1,
                    ))
                self.assertTrue(lock.locked())
                self.assertEqual(manager.updates, [])
            self.assertTrue(await eager_append_background_delivery_to_conversation(native, delivery))
            self.assertFalse(await eager_append_background_delivery_to_conversation(native, delivery))
        self.assertEqual(len(manager.updates), 1)

    async def test_eager_tail_append_anchor_idempotency_voice_image_group_unopened_and_lock(self):
        role = SubjectRef("inst-test", SubjectKind.BOT, "role-alpha")
        private_scope = NS(
            kind=ScopeKind.PRIVATE,
            platform="aiocqhttp",
            native_scope_id="10001",
            session_id="10001",
            conversation_id=persona_conversation("astrbot-conversation:cid-1", role),
        )
        ctx = NS(scope=private_scope, role_binding=NS(role=role))
        manager = _FakeConvManager(curr_cid="cid-1", initial_history=[])
        native_ctx = NS(conversation_manager=manager)
        locked_umos = []

        @asynccontextmanager
        async def _fake_lock(umo):
            locked_umos.append(umo)
            yield

        delivery = {
            "delivery_id": "del-1",
            "owner": "proactive.contact",
            "context": ctx,
            "delivered_at": "2026-12-05T11:15:21+00:00",
            "text": "外面起风啦",
            "voice_speech": "外面起风啦",
            "voice_delivery_mode": "voice_only",
            "image_count": 1,
            "image_caption": "傍晚街角微风",
        }
        with patch("astrbot_host.core_reply_perception._acquire_session_lock", side_effect=_fake_lock):
            wrote_first = await eager_append_background_delivery_to_conversation(native_ctx, delivery)
            wrote_dup = await eager_append_background_delivery_to_conversation(native_ctx, delivery)

        self.assertTrue(wrote_first)
        self.assertFalse(wrote_dup)
        self.assertEqual(locked_umos, ["aiocqhttp:FriendMessage:10001", "aiocqhttp:FriendMessage:10001"])
        saved = manager.conversations[("aiocqhttp:FriendMessage:10001", "cid-1")]
        self.assertEqual(len(saved), 2)
        self.assertEqual(saved[0], {"role": "user", "content": _PROACTIVE_SESSION_START_ANCHOR})
        self.assertEqual(saved[1]["role"], "assistant")
        self.assertNotIn("【已送达主动消息", saved[1]["content"])
        self.assertNotIn("+00:00", saved[1]["content"])
        self.assertIn("[语音] 外面起风啦", saved[1]["content"])
        self.assertIn("[图片] 傍晚街角微风", saved[1]["content"])

        # Tail-append on non-empty conversation preserves earlier prefix byte-identically (0% cache bust).
        prefix_before = list(saved)
        delivery2 = {
            "delivery_id": "del-2",
            "owner": "agenda.reminder",
            "context": ctx,
            "delivered_at": "2026-12-05T12:00:00+00:00",
            "text": "该喝水啦",
        }
        self.assertTrue(await eager_append_background_delivery_to_conversation(native_ctx, delivery2))
        after = manager.conversations[("aiocqhttp:FriendMessage:10001", "cid-1")]
        self.assertEqual(after[:2], prefix_before)
        self.assertEqual(len(after), 3)
        self.assertIn("该喝水啦", after[2]["content"])

        # Group scope + unopened-* cid resolves active cid via get_curr_conversation_id(umo) + device.notice!
        group_scope = NS(
            kind=ScopeKind.GROUP,
            platform="aiocqhttp",
            native_scope_id="90001",
            session_id="90001",
            conversation_id="astrbot-conversation:unopened-xyz",
        )
        group_ctx = NS(scope=group_scope, role_binding=NS(role=role))
        group_mgr = _FakeConvManager(curr_cid="grp-cid-9", initial_history=[{"role": "user", "content": "大家好"}])
        group_delivery = {
            "delivery_id": "del-grp",
            "owner": "device.notice",
            "context": group_ctx,
            "delivered_at": "2026-12-05T12:10:00+00:00",
            "text": "手机下单已完成。",
        }
        self.assertTrue(await eager_append_background_delivery_to_conversation(
            NS(conversation_manager=group_mgr), group_delivery,
        ))
        grp_hist = group_mgr.conversations[("aiocqhttp:GroupMessage:90001", "grp-cid-9")]
        self.assertEqual(grp_hist[0], {"role": "user", "content": "大家好"})
        self.assertIn("手机下单已完成。", grp_hist[1]["content"])

        # AstrBot v4.30+ ConversationRead shape (`.content` list instead of `.history` JSON string).
        v430_saved = []
        class _V430ConvManager:
            async def get_conversation(self, umo, cid, create_if_not_exists=False):
                return NS(cid=cid, content=[{"role": "user", "content": "在吗"}])
            async def update_conversation(self, umo, cid, history=None, **_kw):
                v430_saved.append((umo, cid, list(history or [])))

        self.assertTrue(await eager_append_background_delivery_to_conversation(
            NS(conversation_manager=_V430ConvManager()), delivery2,
        ))
        self.assertEqual(len(v430_saved), 1)
        self.assertEqual(v430_saved[0][2][0], {"role": "user", "content": "在吗"})
        self.assertIn("该喝水啦", v430_saved[0][2][1]["content"])

    async def test_failed_delivery_never_pushes_memory_and_delivered_pushes_idempotently(self):
        sink = _RecordingMemoryPush()
        app = await self.enabled(memory_push=sink)

        async def _fail_send(envelope):
            return self.receipt(envelope, "not_sent")

        self.send_behavior = _fail_send
        t_fail = (await self.contact(app, self.opportunity("fail-mem"))).unwrap().task
        await self.delivery_state(app, t_fail.task_id, "failed")
        await asyncio.sleep(0.05)
        self.assertEqual(sink.records, [])

        self.send_behavior = None
        t_ok = (await self.contact(app, self.opportunity("ok-mem"))).unwrap().task
        row = await self.delivery_state(app, t_ok.task_id, "delivered")
        await self.until(lambda: len(sink.records) == 1)
        # Repeated confirmation is 100% idempotent by contact_id.
        self.assertFalse(await app.proactive.push_delivered_contact(row["delivery_id"]))
        self.assertEqual(len(sink.records), 1)
        self.assertEqual(sink.records[0].kind, PUSH_PROACTIVE_MESSAGE)

    def test_host_history_keys_extracts_text_from_mixed_think_and_image_blocks(self):
        request = NS(contexts=[
            {
                "role": "assistant",
                "content": [
                    {"type": "think", "think": "先想一下怎么回答"},
                    {"type": "text", "text": "刚才那首歌挺好听的。"},
                ],
            },
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAA"}},
                    {"type": "text", "text": "你看这张夕阳"},
                ],
            },
        ])
        self.assertEqual(
            _host_history_keys(request),
            [("assistant", "刚才那首歌挺好听的。"), ("user", "你看这张夕阳")],
        )

    def test_lazy_sync_supports_group_and_unopened_scope(self):
        role = SubjectRef("inst-test", SubjectKind.BOT, "role-alpha")
        grp_ctx = NS(
            scope=NS(kind=ScopeKind.GROUP, conversation_id="astrbot-conversation:unopened-grp"),
            role_binding=NS(role=role),
        )
        prepared = {"context": grp_ctx, "native_contact_parts": (("sent_1", 1),)}
        timeline = {
            "before_input": [{
                "speaker": "assistant",
                "text": "群里通知：活动开始了。",
                "at": "2026-12-05T10:00:00+00:00",
                "sent_ref": "sent_1",
                "part": {"sequence": 1, "part_count": 1},
            }],
        }
        req = NS(conversation=NS(cid="grp-real-cid", updated_at=0), contexts=[])
        _sync_native_contact_history(req, prepared, timeline)
        self.assertEqual(len(req.contexts), 2)
        self.assertEqual(req.contexts[0]["role"], "user")
        self.assertIn("群里通知：活动开始了。", req.contexts[1]["content"])

    async def test_real_record_self_utterance_end_to_end_write_and_readback(self):
        app = await self.enabled()
        context = self.contact_context()
        task = (await self.contact(app, self.opportunity("self-utt-e2e"))).unwrap().task
        await self.delivery_state(app, task.task_id, "delivered")

        def _recorded_utterances():
            return state_continuity.read_recent_self_utterances(
                app.runtime, context, now=self.clock.now(),
            )

        await self.until(lambda: bool(_recorded_utterances()))
        items = _recorded_utterances()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["text"], "刚想起上次的话题。")
        self.assertEqual(items[0]["scope_kind"], "private")

        # Signature drift must NOT be silently swallowed via logger.debug when called directly.
        def _broken_sig(_rt, _ctx):
            return ()

        with patch.object(state_continuity, "record_self_utterance", _broken_sig):
            with self.assertRaises(TypeError):
                app._record_proactive_self_utterance({
                    "context": context,
                    "delivered_at": stamp(self.clock.now()),
                    "text": "测试签名校验",
                })

    async def test_restart_reconcile_never_replays_50_historical_deliveries_across_reset(self):
        from tests.test_semantic_integration import SemanticPort

        sink = _RecordingMemoryPush()
        host = await self.start(self.host(memory_push=sink))
        app = host.application
        context = self.contact_context()
        self.settings(app, {"enabled": True, "dedup_enabled": False, "max_contacts_24h": 100}).unwrap()

        # Pre-seed 50 historical delivered proactive contacts across >24h and <24h without memory_pushed_at.
        base_now = self.clock.now()
        ops = OperationRepository(app.runtime)
        seeded_delivery_ids = []
        with app.runtime.transaction() as conn:
            for idx in range(50):
                age_hours = 49 - idx  # mixes >24h old (idx 0..24) and recent <=24h (idx 25..49)
                delivered_dt = base_now - timedelta(hours=age_hours, minutes=(idx % 50) + 1)
                cid = f"hist-contact-{idx:02d}"
                tid = f"hist-task-{idx:02d}"
                op_ref = self.operation(context.scope, owner="proactive.contact")
                ops.reserve(op_ref, parameter_hash=f"hist-p-{idx}", observed_at=delivered_dt).unwrap()
                body = f"历史陈年主动消息 #{idx}"
                doc = {
                    "decision": "send",
                    "purpose": "chat",
                    "opened_at": stamp(delivered_dt - timedelta(minutes=1)),
                    "expires_at": stamp(delivered_dt + timedelta(minutes=10)),
                    "parts": [{"sequence": 0, "text": body, "payload_hash": digest(body)}],
                }
                req = DeliveryRequest(
                    GROUP, f"hist-logical-{idx:02d}", context, cid, digest(body),
                    delivered_dt - timedelta(minutes=1), delivered_dt + timedelta(minutes=10),
                    sequence=0, part_count=1,
                )
                did = req.delivery_id
                seeded_delivery_ids.append(did)
                conn.execute(
                    "INSERT INTO proactive_contacts VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (cid, tid, context.key, encode(doc), body, digest(body), op_ref.operation_id, stamp(delivered_dt)),
                )
                conn.execute(
                    """INSERT INTO background_deliveries
                       (delivery_id, owner, origin_key, request_json, payload_hash, sender_json,
                        task_id, state, operation_id, dispatched_at, receipt_ref, platform_ref, delivered_at, reason)
                       VALUES (?, ?, ?, ?, ?, '{}', ?, 'delivered', ?, ?, ?, ?, ?, '')""",
                    (did, GROUP, context.key, encode(req), digest(body), tid,
                     op_ref.operation_id, stamp(delivered_dt), f"rcpt-{idx}", f"plat-{idx}", stamp(delivered_dt)),
                )

        # Execute /reset on the conversation window before closing & restarting.
        from companion_v2.conversation.reset import ConversationWindow
        self.clock.advance(timedelta(seconds=10))
        app.reset_conversation_window(
            ConversationWindow.from_scope(context.scope),
            reset_id="reset-after-50-history",
        ).unwrap()
        await app.close()

        # Simulate restart #1: wire eager tail-append + memory_push + attach_semantics.
        self.clock.advance(timedelta(seconds=20))
        conv_mgr = _FakeConvManager(curr_cid=SCOPE.conversation_id, initial_history=[])
        native_ctx = NS(conversation_manager=conv_mgr)
        callback_calls = []
        sink_restarted = _RecordingMemoryPush()

        host2 = self.host(runtime=self.open_runtime(), memory_push=sink_restarted)
        app2 = host2.application

        async def _tracking_cb(delivery):
            callback_calls.append(delivery)
            return await eager_append_background_delivery_to_conversation(native_ctx, delivery, runtime=app2.runtime)

        app2.on_background_delivery_confirmed = _tracking_cb
        await self.start(host2, task_generation=1, model_generation=1)
        app2.attach_semantics(SemanticPort())
        await asyncio.sleep(0.05)

        self.assertEqual(callback_calls, [], "startup reconcile MUST NOT replay historical deliveries to conversation")
        self.assertEqual(conv_mgr.updates, [], "live conversation history must receive 0 backfilled messages")
        self.assertEqual(sink_restarted.records, [], "startup reconcile MUST NOT re-push historical memory")
        self.assertEqual(len(app2._post_delivery_tasks), 0, "startup reconcile MUST NOT spawn post-delivery tasks")
        self.assertEqual(
            state_continuity.read_recent_self_utterances(app2.runtime, context, now=self.clock.now()),
            (),
            "startup reconcile MUST NOT write historical deliveries into self-utterance continuity",
        )
        # Only <=24h rows should have been scanned on restart #1 (strictly < 50).
        self.assertLess(app2._last_reconcile_contact_stats["reactions_scanned"], 50)

        # Verify direct extraction rejects pre-reset deliveries even if live_delivery=True is called manually.
        self.assertIsNone(app2._extract_confirmed_background_delivery(seeded_delivery_ids[-1]))
        await app2.close()

        # Simulate restart #2: persistent watermark cursor means 0 rows scanned!
        live_sink = _RecordingMemoryPush()
        live_conv_mgr = _FakeConvManager(curr_cid=SCOPE.conversation_id, initial_history=[])
        live_native_ctx = NS(conversation_manager=live_conv_mgr)
        host3 = self.host(runtime=self.open_runtime(), memory_push=live_sink)
        app3 = host3.application
        app3.on_background_delivery_confirmed = (
            lambda delivery: eager_append_background_delivery_to_conversation(
                live_native_ctx, delivery, runtime=app3.runtime,
            )
        )
        app3.attach_semantics(SemanticPort())
        await self.start(host3, task_generation=2, model_generation=2)
        self.assertEqual(app3._last_reconcile_contact_stats, {"confirmed_scanned": 0, "reactions_scanned": 0})
        self.assertEqual(live_conv_mgr.updates, [])
        self.assertEqual(live_sink.records, [])

        # Deliver 1 brand-new post-reset live proactive contact: all 3 live hooks fire exactly once!
        self.clock.advance(timedelta(seconds=15))
        live_task = (await self.contact(app3, self.opportunity("post-reset-live"))).unwrap().task
        await self.delivery_state(app3, live_task.task_id, "delivered")
        await self.until(lambda: len(live_sink.records) == 1 and len(live_conv_mgr.updates) == 1)
        utterances = state_continuity.read_recent_self_utterances(app3.runtime, context, now=self.clock.now())
        self.assertEqual(len(utterances), 1)
        self.assertEqual(utterances[0]["text"], "刚想起上次的话题。")
        await app3.close()

    async def test_eager_append_rejects_cross_umo_mismatch_and_pre_reset_or_stale_deliveries(self):
        role = SubjectRef("inst-test", SubjectKind.BOT, "role-alpha")
        scope = NS(
            kind=ScopeKind.PRIVATE,
            platform="aiocqhttp",
            native_scope_id="10001",
            session_id="10001",
            conversation_id=persona_conversation("astrbot-conversation:cid-target", role),
        )
        ctx = NS(scope=scope, role_binding=NS(role=role))

        # 1. Cross-UMO mismatch: conv.user_id belongs to another user -> MUST refuse write.
        updates = []
        class _CrossUmoConvManager:
            async def get_conversation(self, umo, cid, create_if_not_exists=False):
                return NS(cid=cid, user_id="aiocqhttp:FriendMessage:99999", history="[]")
            async def update_conversation(self, umo, cid, history=None, **_kw):
                updates.append((umo, cid, history))

        base_delivery = {
            "delivery_id": "del-cross",
            "owner": "proactive.contact",
            "context": ctx,
            "delivered_at": "2026-12-05T12:00:00+00:00",
            "observed_at": "2026-12-05T12:01:00+00:00",
            "text": "绝对不能串写到别人会话里。",
        }
        self.assertFalse(await eager_append_background_delivery_to_conversation(
            NS(conversation_manager=_CrossUmoConvManager()), base_delivery,
        ))
        self.assertEqual(updates, [])

        # 2. Pre-/reset delivery (delivered_at <= reset_at) -> MUST refuse write.
        mgr = _FakeConvManager(curr_cid="cid-target", initial_history=[])
        pre_reset_delivery = {**base_delivery, "reset_at": "2026-12-05T12:00:30+00:00"}
        self.assertFalse(await eager_append_background_delivery_to_conversation(
            NS(conversation_manager=mgr), pre_reset_delivery,
        ))
        self.assertEqual(mgr.updates, [])

        # 3. Stale delivery (> 2h old) -> MUST refuse write.
        stale_delivery = {**base_delivery, "observed_at": "2026-12-05T15:00:00+00:00"}
        self.assertFalse(await eager_append_background_delivery_to_conversation(
            NS(conversation_manager=mgr), stale_delivery,
        ))
        self.assertEqual(mgr.updates, [])

    async def test_push_delivered_contact_offloads_sqlite_off_event_loop_and_bounds_cache(self):
        sink = _RecordingMemoryPush()
        app = await self.enabled(memory_push=sink)
        task = (await self.contact(app, self.opportunity("offload-mem"))).unwrap().task
        row = await self.delivery_state(app, task.task_id, "delivered")
        await self.until(lambda: len(sink.records) == 1)

        # Reset memory_pushed_at and cache to measure a clean push_delivered_contact call.
        delivery_id = row["delivery_id"]
        contact_id = DeliveryRequest.restore(row["request_json"]).source_ref
        with app.runtime.transaction() as conn:
            conn.execute(
                "UPDATE proactive_contacts SET record_json = json_remove(record_json, '$.memory_pushed_at') WHERE contact_id = ?",
                (contact_id,),
            )
        app.proactive._pushed_contact_ids.clear()

        loop_tid = threading.get_ident()
        db_tids = []
        orig_read_one = app.runtime.read_one
        orig_tx = app.runtime.transaction

        def _spy_read_one(*args, **kwargs):
            db_tids.append(("read_one", threading.get_ident()))
            return orig_read_one(*args, **kwargs)

        def _spy_tx(*args, **kwargs):
            db_tids.append(("transaction", threading.get_ident()))
            return orig_tx(*args, **kwargs)

        with patch.object(app.runtime, "read_one", side_effect=_spy_read_one), \
             patch.object(app.runtime, "transaction", side_effect=_spy_tx):
            pushed = await app.proactive.push_delivered_contact(delivery_id)

        self.assertTrue(pushed)
        self.assertTrue(db_tids, "expected SQLite operations during push_delivered_contact")
        for op, tid in db_tids:
            self.assertNotEqual(tid, loop_tid, f"{op} ran synchronously on main event loop!")

        # Bounded LRU cache: never exceeds _PUSHED_CONTACT_CACHE_MAX and evicts oldest first.
        app.proactive._pushed_contact_ids.clear()
        for idx in range(_PUSHED_CONTACT_CACHE_MAX + 50):
            app.proactive._remember_pushed_contact(f"cid-{idx}")
        self.assertEqual(len(app.proactive._pushed_contact_ids), _PUSHED_CONTACT_CACHE_MAX)
        self.assertNotIn("cid-0", app.proactive._pushed_contact_ids)
        self.assertNotIn("cid-49", app.proactive._pushed_contact_ids)
        self.assertIn(f"cid-{_PUSHED_CONTACT_CACHE_MAX + 49}", app.proactive._pushed_contact_ids)


class ProactiveCachePrefixAndAfterglowTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (
            plan_profile("primary", max_output_tokens=100),
            persona_judge_profile("primary", max_output_tokens=100),
        )
        self.registry = FieldRegistry(version="proactive-continuity-cache.v1", fields=model_fields(self.profiles))

    async def test_empty_saved_prompt_falls_back_and_plan_compose_judge_share_identical_system_hash(self):
        app = await self.enabled()
        context = self.contact_context()
        target = ConfigTarget(context.scope.installation_id, ConfigLayer.WINDOW, context.role_binding.role, context.scope)
        # Reproduce the live 47-char cache-killer bug: saved empty prompt on proactive.compose!
        snap = app.configuration.read(self.core, target=target, group_id="model.proactive.compose",
                                      observed_at=self.clock.now()).unwrap()
        app.configuration.patch(
            self.core, target=target, group_id="model.proactive.compose",
            expected_edit_token=snap.edit_token,
            changes={"model.proactive.compose.prompt": ""},
            operation=self.operation(target.authorization_scope, owner="configuration"),
            observed_at=self.clock.now(),
        ).unwrap()

        # Also set a custom non-default prompt on proactive.judge to verify it routes to round_guidance!
        judge_snap = app.configuration.read(self.core, target=target, group_id="model.proactive.judge",
                                            observed_at=self.clock.now()).unwrap()
        app.configuration.patch(
            self.core, target=target, group_id="model.proactive.judge",
            expected_edit_token=judge_snap.edit_token,
            changes={"model.proactive.judge.prompt": "自定义补充核查说明"},
            operation=self.operation(target.authorization_scope, owner="configuration"),
            observed_at=self.clock.now(),
        ).unwrap()

        opp = self.opportunity("cache-hash-test")
        job = NS(
            intent=self.intent(opp, purpose="chat"),
            context=context,
            automatic_origin=None,
            diagnostic_origin=None,
            interaction={"contacts_since_last_input": 0, "unresolved_contacts": 0},
            role_instruction="固定角色设定",
            administrator_test=False,
            voice_policy=None,
            plan={"decision": "send", "decision_confidence": 0.9, "angle": "聊书", "facts": [], "avoid": []},
        )
        prefs = self.preferences(app)
        compose_req = prompts.request_for(
            job, (), prefs,
            memory=(NS(owner="memory", purpose="external_memory", state=prompts.ContributionState.READY, payload='{"items":[{"content":"喜欢喝乌龙茶"}]}'),),
            dialogue=({"role": "user", "text": "今天下雨了", "received_at": stamp(NOW - timedelta(minutes=14)), "_history_same_window": True},),
        )
        plan_req = plan_request_for(compose_req, job, (), preferences=prefs)
        judge_req = persona_judge.judge_request({
            "context": context, "purpose": "chat", "body": "外面下雨啦", "at": stamp(NOW),
            "note": "", "confidence": 0.9, "role_instruction": "固定角色设定", "observed_at": NOW,
            "local": prompts.local_time_fields(NOW, "Asia/Shanghai"),
            "cause_id": "judge-1", "history": (), "dialogue": (), "last_reply": None,
        })

        # Resolve through ModelRouter to verify empty prompt & custom override routing.
        hashes = []
        wires = {}
        for kind, req in (("proactive.plan", plan_req), ("proactive.compose", compose_req), ("proactive.judge", judge_req)):
            fake_run = NS(
                supervisor=app.tasks,
                validate=lambda k=kind: NS(spec=NS(kind=k, context=context)),
            )
            plan = app.router.resolve(fake_run, req)
            self.assertEqual(plan.envelope.task_prompt, afterglow.PROACTIVE_SHARED_TASK_PROMPT)
            wire = build_wire(plan.envelope, model_name="shared-model")
            wires[kind] = wire
            sig = signature_for_payload("shared-model", wire.messages, [])
            hashes.append(sig.system_hash)

        self.assertEqual(len(set(hashes)), 1, "plan / compose / judge MUST share a 100% byte-identical system_hash")
        self.assertIn("自定义补充核查说明", wires["proactive.judge"].messages[1]["content"])

        # Verify cache-friendly user_document ordering: round_guidance & static memory BEFORE volatile dialogue/contact_intent.
        user_wire = wires["proactive.compose"].messages[1]["content"]
        self.assertLess(user_wire.index('"round_guidance"'), user_wire.index('"materials"'))
        self.assertLess(user_wire.index('"external_memory"'), user_wire.index('"recent_private_dialogue"'))
        self.assertLess(user_wire.index('"recent_private_dialogue"'), user_wire.index('"contact_intent"'))
        # Verify internal _history_* stripped and local HH:MM + relative age pre-rendered.
        self.assertNotIn("_history_same_window", user_wire)
        self.assertIn("14分钟前", user_wire)
        self.assertIn("local_time", user_wire)

    async def test_separated_history_budgets_preserve_dialogue_and_cap_proactive_monologue(self):
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        self.settings(app, {"enabled": True, "dedup_enabled": False, "max_contacts_24h": 50,
                            "cache_sharing_proactive": False}).unwrap()
        # Seed 7 real private dialogue turns.
        for idx in range(7):
            batch = host.receive(self.event(f"dlg-{idx}", text=f"真实对话第{idx}句")).unwrap()
            await self.done(app, batch)
            self.advance(app, 2)
        # Seed 6 bot proactive messages afterward.
        for idx in range(6):
            async def _p(_env, i=idx):
                return answered(json.dumps({"decision": "send", "text": f"主动消息第{i}句"}, ensure_ascii=False))
            self.model_behavior = _p
            task = (await self.contact(app, self.opportunity(f"bg-{idx}"))).unwrap().task
            await self.delivery_state(app, task.task_id, "delivered")
            self.advance(app, 2)

        last = (await self.contact(app, self.opportunity("budget-check"))).unwrap().task
        await self.delivery_state(app, last.task_id, "delivered")
        req = self.contact_calls()[-1].original
        dlg_mats = [m for m in req.context.materials if m.purpose == "recent_private_dialogue"]
        bg_mats = [
            m for m in req.context.materials
            if m.purpose in ("confirmed_background_message", "dedup_candidate", "arc_continuation")
        ]
        self.assertGreaterEqual(len(dlg_mats), 6, "must guarantee >= 6 real dialogue turns")
        self.assertLessEqual(len(bg_mats), 4, "must cap bot proactive history at <= 4 items")

    async def test_play_unanswered_gate_relationship_anchors_burst_and_indexed_event_cooldown(self):
        # Zero static wordlists: both _LEGACY_PURPOSE_CUES and _SLOT_ANCHOR_CUES are gone;
        # play / repair slots rely on structured semantic anchors instead.
        self.assertFalse(hasattr(relationship_events, "_LEGACY_PURPOSE_CUES"))
        self.assertFalse(hasattr(relationship_events, "_SLOT_ANCHOR_CUES"))

        host, _ = await self.scheduled(automatic=False)
        app = host.application
        context = self.contact_context()
        self.settings(app, {
            "enabled": True, "automatic_enabled": True, "enable_proactive_burst": True,
            "proactive_burst_max_messages": 2, "proactive_burst_gap_min_seconds": 60,
            "proactive_burst_gap_max_seconds": 60, "idle_seconds": 60, "chat.enabled": False,
            "play.enabled": True, "affection.enabled": False, "care.enabled": False,
            "repair.enabled": True, "invitation.enabled": False,
        }).unwrap()
        event = app.contact_schedule._origin(context, app.contact_schedule.latest_conversation(context)["batch_id"], self.clock.now())[2]
        prefs = self.preferences(app)
        opp = self.opportunity("unans-play")
        # Multi-purpose slot without structured semantic signal filters out unanchored play & repair cleanly.
        self.assertIsNone(app.contact_schedule.relationship_events.prompt_candidates(
            context, prefs, event, self.clock.now(), opportunity=opp, unanswered=0,
        ))
        # At unanswered >= 1, play is hard-blocked even with a structured playful signal!
        play_batch = host.receive(self.event("play-cue", text="今天也挺有意思的")).unwrap()
        await self.done(app, play_batch)
        play_event = app.contact_schedule._origin(context, play_batch, self.clock.now())[2]
        relationship_events.record_relationship_signal(
            app.runtime, context.key, signals=("play",), event_key=play_event.scoped_key,
            source="jev", at=self.clock.now(),
        )
        self.assertIsNone(app.contact_schedule.relationship_events.prompt_candidates(
            context, prefs, play_event, self.clock.now(), opportunity=self.opportunity("play-blocked"), unanswered=1,
        ))
        play_ok = app.contact_schedule.relationship_events.prompt_candidates(
            context, prefs, play_event, self.clock.now(), opportunity=self.opportunity("play-ok"), unanswered=0,
        )
        self.assertIsNotNone(play_ok)
        self.assertEqual(play_ok[1][0].purpose, "play")

        repair_batch = host.receive(self.event("repair-cue", text="刚刚那样我不太高兴")).unwrap()
        await self.done(app, repair_batch)
        repair_event = app.contact_schedule._origin(context, repair_batch, self.clock.now())[2]
        relationship_events.record_relationship_signal(
            app.runtime, context.key, signals=("repair",), event_key=repair_event.scoped_key,
            source="jev", at=self.clock.now(),
        )
        repair_ok = app.contact_schedule.relationship_events.prompt_candidates(
            context, prefs, repair_event, self.clock.now(), opportunity=self.opportunity("repair-ok"), unanswered=0,
        )
        self.assertIsNotNone(repair_ok)
        self.assertEqual(repair_ok[1][0].purpose, "repair")

        # Burst honors explicit config: works at run=1 < limit=2 and stops at run=2 >= limit=2.
        self.settings(app, {"chat.enabled": True}).unwrap()
        burst_prefs = self.preferences(app)
        burst_now = self.clock.now()
        last_c = {"contact_id": "c1", "delivered_at": burst_now - timedelta(seconds=65), "purpose": "chat"}
        slot = app.contact_schedule.rhythm.burst_slot(
            context, burst_prefs, burst_now,
            interaction={"contacts_since_last_input": 1, "unresolved_contacts": 0},
            last_contact=last_c,
        )
        self.assertIsNotNone(slot)
        self.assertEqual((slot.index, slot.limit), (1, 2))
        self.assertIsNone(app.contact_schedule.rhythm.burst_slot(
            context, burst_prefs, burst_now,
            interaction={"contacts_since_last_input": 2, "unresolved_contacts": 0},
            last_contact=last_c,
        ))
        # Disabled by default when enable_proactive_burst=False.
        self.settings(app, {"enable_proactive_burst": False}).unwrap()
        self.assertIsNone(app.contact_schedule.rhythm.burst_slot(
            context, self.preferences(app), burst_now,
            interaction={"contacts_since_last_input": 1, "unresolved_contacts": 0},
            last_contact=last_c,
        ))

        # Per-event-type skip cooldown: bounded by indexed created_at >= ? and handles 2x window span!
        self.clock.advance(timedelta(minutes=30))
        now = self.clock.now()
        ops = OperationRepository(app.runtime)
        for i, mins_ago in enumerate((25, 10)):
            cid = f"loc-skip-{i}"
            op_ref = self.operation(context.scope, owner="proactive.contact")
            ops.reserve(op_ref, parameter_hash=f"param-{cid}", observed_at=now - timedelta(minutes=mins_ago)).unwrap()
            doc = {
                "decision": "skip", "purpose": "environment", "skip_reason": "model_decision",
                "automatic_origin": {"reality_location_event": {"label": "company"}},
            }
            with app.runtime.transaction() as conn:
                conn.execute(
                    "INSERT INTO proactive_contacts VALUES (?, ?, ?, ?, '', 'h', ?, ?)",
                    (cid, f"task-{cid}", context.key, encode(doc), op_ref.operation_id, stamp(now - timedelta(minutes=mins_ago))),
                )
        plan_rows = app.runtime.read_all(
            """EXPLAIN QUERY PLAN
               SELECT record_json, created_at FROM proactive_contacts
               WHERE origin_key = ?
                 AND created_at >= ?
                 AND COALESCE(json_extract(record_json, '$.administrator_test'), 0) = 0
                 AND COALESCE(json_extract(record_json, '$.skip_reason'), '') != 'pre_compose_skip_cooldown'
                 AND json_extract(record_json, '$.automatic_origin.reality_location_event') IS NOT NULL
               ORDER BY created_at DESC LIMIT ?""",
            (context.key, stamp(now - timedelta(minutes=40)), 2),
        )
        plan_text = " ".join(str(row["detail"]) for row in plan_rows)
        self.assertIn("proactive_contacts_origin_recent_idx", plan_text)
        self.assertIn("created_at>?", plan_text)

        cd = app.proactive.skip_cooldown_state(
            context, purpose="environment",
            automatic_origin={"reality_location_event": {"label": "company"}},
            at=now,
        )
        self.assertIsNotNone(cd)
        self.assertEqual(cd["gate"], "reality_location_event_skip_cooldown")
        # Once newest skip ages beyond 20m, cooldown expires cleanly.
        self.assertIsNone(app.proactive.skip_cooldown_state(
            context, purpose="environment",
            automatic_origin={"reality_location_event": {"label": "company"}},
            at=now + timedelta(minutes=11),
        ))

    async def test_afterglow_judge_safety_floor_blocks_low_score_dangling_and_allows_borderline(self):
        host, batch_id = await self.scheduled(automatic=False)
        app = host.application
        context = self.contact_context()
        self.settings(app, {
            "enabled": True, "automatic_enabled": True, "dedup_enabled": False,
            "max_contacts_24h": 10, "contact_followup_after_minutes": 30,
            "enable_llm_proactive_persona_judge": False,
            "proactive_persona_judge_threshold": 62,
        }).unwrap()
        # Deliver one initial proactive contact so the followup_event marker validates end-to-end.
        first_task = (await self.contact(app, self.opportunity("ag-first"))).unwrap().task
        await self.delivery_state(app, first_task.task_id, "delivered")
        self.advance(app, 31 * 60)
        self.settings(app, {"enable_llm_proactive_persona_judge": True}).unwrap()

        at = self.clock.now()
        origin, batch, event = app.contact_schedule._origin(context, batch_id, at, check_foreground=False)
        interaction = app.background_history.interaction(context, at, action=GROUP)
        prefs = self.preferences(app)
        cand = app.contact_schedule._followup_candidate(
            context, event, interaction, prefs, at,
            role_instruction="你是一个黏人又傲娇、爱撒娇的青梅竹马。",
        )
        self.assertIsNotNone(cand)
        _opp, _intents, marker = cand
        afterglow_origin = {**origin, "followup_event": marker}
        # Each verdict is an independent example, with cooldown covered separately.
        cooldown = patch.object(app.proactive, "skip_cooldown_state", return_value=None)
        cooldown.start()
        self.addCleanup(cooldown.stop)

        async def _run_judged_case(case_id: str, judge_payload: dict):
            async def _behavior(envelope):
                if any(item.purpose == persona_judge.DRAFT_PURPOSE for item in envelope.original.context.materials):
                    return answered(json.dumps(judge_payload, ensure_ascii=False))
                return answered(json.dumps({"decision": "send", "text": f"余温追问 {case_id}"}, ensure_ascii=False))

            self.model_behavior = _behavior
            opp = self.opportunity(f"ag-{case_id}")
            intent = self.intent(opp, purpose="followup", identifier=f"th-{case_id}", summary="未回轻追问")
            res = (await app.proactive.contact(
                context, opp, (intent,),
                role_instruction=batch["role_instruction"],
                selection_seed=f"seed-{case_id}",
                automatic_origin=afterglow_origin,
            )).unwrap()
            await self.until(lambda: not app.proactive.active_handles)
            for _ in range(6):
                self.advance(app, 5)
                app.contact_schedule.advance()
                await self.until(lambda: not app.contact_schedule.active_handles, seconds=5)
                row = app.runtime.read_one(
                    "SELECT record_json FROM proactive_contacts WHERE task_id = ?",
                    (res.task.task_id,),
                )
                doc = json.loads(row["record_json"])
                if doc["decision"] != "judge_pending":
                    return doc
            return doc

        # Low-score dangling (score=15 and score=20 < floor 50) MUST stay dropped!
        low_15 = await _run_judged_case("low15", {
            "decision": "drop", "score": 15, "category": "dangling", "reason": "语无伦次残句",
        })
        self.assertEqual(low_15["decision"], "skip")
        self.assertFalse(low_15["judge"]["allowed"])

        low_20 = await _run_judged_case("low20", {
            "decision": "drop", "score": 20, "category": "dangling", "reason": "生硬跑题",
        })
        self.assertEqual(low_20["decision"], "skip")
        self.assertFalse(low_20["judge"]["allowed"])

        # Non-dangling category (cringe_self_talk) even above floor MUST stay dropped!
        cringe = await _run_judged_case("cringe", {
            "decision": "drop", "score": 58, "category": "cringe_self_talk", "reason": "自言自语冷笑话",
        })
        self.assertEqual(cringe["decision"], "skip")
        self.assertFalse(cringe["judge"]["allowed"])

        # Borderline dangling (score=55 >= max(50, 62-15)) is safely exempted!
        borderline = await _run_judged_case("border55", {
            "decision": "drop", "score": 55, "category": "dangling", "reason": "轻度回扣",
        })
        self.assertEqual(borderline["decision"], "send")
        self.assertTrue(borderline["judge"]["allowed"])

    async def test_persona_adaptive_unanswered_afterglow_and_dangling_exemption(self):
        from companion_v2.role_work.soul_compiled_card import SoulCompiledCard

        expressive_card = SoulCompiledCard(
            proactive_style="expressive",
            clingy_score=0.85,
            tsundere_score=0.65,
            playful_score=0.5,
            reserved_score=0.0,
        )
        reserved_card = SoulCompiledCard(
            proactive_style="reserved",
            clingy_score=0.0,
            tsundere_score=0.0,
            playful_score=0.0,
            reserved_score=0.95,
        )
        # Expressive vs Reserved compiled SoulCompiledCard profiles (negation-safe!)
        expressive = afterglow.analyze_persona_proactive_profile(
            "你是一个黏人又有点傲娇、爱撒娇的青梅竹马。", soul_card=expressive_card,
        )
        reserved = afterglow.analyze_persona_proactive_profile(
            "你是一个性格高冷克制，绝不傲娇，从不撒娇的学者。", soul_card=reserved_card,
        )
        self.assertTrue(expressive.allows_unanswered_afterglow)
        self.assertTrue(expressive.prefers_pre_poke)
        self.assertFalse(reserved.allows_unanswered_afterglow)
        self.assertFalse(reserved.prefers_pre_poke)
        self.assertEqual(reserved.afterglow_pre_poke_chance, 0.0)

        # Expressive persona gets unanswered_afterglow follow-up; reserved stays silent.
        host, _ = await self.scheduled(automatic=False)
        app = host.application
        context = self.contact_context()
        self.settings(app, {"enabled": True, "automatic_enabled": True, "contact_followup_after_minutes": 30}).unwrap()
        t1 = (await self.contact(app, self.opportunity("first-out"))).unwrap().task
        await self.delivery_state(app, t1.task_id, "delivered")
        self.advance(app, 31 * 60)
        at = self.clock.now()
        row = app.contact_schedule.latest_conversation(context)
        _, _, event = app.contact_schedule._origin(context, row["batch_id"], at, check_foreground=False)
        interaction = app.background_history.interaction(context, at, action=GROUP)
        prefs = self.preferences(app)

        reserved_cand = app.contact_schedule._followup_candidate(
            context, event, interaction, prefs, at,
            role_instruction="你是一个性格高冷克制，绝不傲娇，从不撒娇的人。",
            soul_card=reserved_card,
        )
        self.assertIsNone(reserved_cand)

        expressive_cand = app.contact_schedule._followup_candidate(
            context, event, interaction, prefs, at,
            role_instruction="你是一个黏人又傲娇、爱撒娇的青梅竹马。",
            soul_card=expressive_card,
        )
        self.assertIsNotNone(expressive_cand)
        _opp, _intents, marker = expressive_cand
        self.assertTrue(marker["afterglow"])
        self.assertTrue(marker["suggest_pre_poke"])

        # Exempt from _dangling_after_own_reply!
        afterglow_job = NS(
            last_reply={"observed_at": "2026-11-01T10:20:05+00:00"},
            interaction={"last_input_at": "2026-11-01T10:19:00+00:00"},
            automatic_origin={"followup_event": marker},
        )
        self.assertFalse(ProactiveContacts._dangling_after_own_reply(afterglow_job, ("所以呢",)))

    def test_prompt_detox_preserves_realism_gems_allows_warm_checkins_and_catches_cringe(self):
        # CONTACT_GUIDANCE slimmed drastically while keeping realism gems
        self.assertLessEqual(len(background_rules.CONTACT_GUIDANCE), 1800)
        self.assertIn("5–25", CASUAL_IM_EXPRESSION_INSTRUCTION)
        self.assertIn("5–25", CASUAL_IM_LENGTH_INSTRUCTION)
        self.assertTrue(EXPRESSION_STYLE_INSTRUCTION)
        self.assertIn("不用急着回", background_rules.CONTACT_GUIDANCE)
        self.assertIn("报备进度", background_rules.CONTACT_GUIDANCE)

        # Judge allows warm check-ins/teasing questions, bans solo cold-jokes via cringe_self_talk, exempts afterglow
        self.assertIn("又熬夜啦？", background_rules.PROACTIVE_JUDGE_GUIDANCE)
        self.assertIn("吃午饭没？", background_rules.PROACTIVE_JUDGE_GUIDANCE)
        self.assertIn("cringe_self_talk", background_rules.PROACTIVE_JUDGE_GUIDANCE)
        self.assertIn("unanswered_afterglow", background_rules.PROACTIVE_JUDGE_GUIDANCE)
        self.assertNotIn("路边有只橘猫在晒太阳", background_rules.PROACTIVE_JUDGE_GUIDANCE)
        self.assertNotIn("外面突然下太阳雨了", background_rules.PROACTIVE_JUDGE_GUIDANCE)
        self.assertIn("cringe_self_talk", persona_judge.REVIEW_CATEGORIES)
        verdict = persona_judge.judge_output(json.dumps({
            "decision": "drop", "score": 15, "category": "cringe_self_talk", "reason": "自言自语冷笑话无交流价值",
        }, ensure_ascii=False))
        self.assertEqual(verdict[3], "cringe_self_talk")

        # Voice instruction dialed back (no pushy "不要因为示例通常只写文字...就省略")
        self.assertNotIn("不要因为示例通常只写文字", prompts.VOICE_INSTRUCTION)
        self.assertIn("默认发文字即可", prompts.VOICE_INSTRUCTION)

        # Cadence ai_flavor catches cringe solo jokes
        self.assertIn("冷笑话", cadence.ai_flavor_question()["criteria"]["ai_formulaic"])

        # Prescreen state receives history, unanswered_streak, unanswered_afterglow, and role_state
        rendered = json.loads(render_proactive_judge_prescreen_state({
            "purpose": "followup",
            "body": "真不理我了？",
            "local": {"local_time": "21:07"},
            "awaiting_user_reply": True,
            "unanswered_streak": 1,
            "unanswered_afterglow": True,
            "history": ({"delivered_at": "2026-12-05T12:28:00+00:00", "text": "喂……"},),
            "role_state": {"mood": "有点想你", "energy": 72},
        }))
        facts = rendered["facts"]
        self.assertEqual(facts["unanswered_streak"], 1)
        self.assertTrue(facts["unanswered_afterglow"])
        self.assertEqual(len(facts["recent_proactive_history"]), 1)
        self.assertEqual(facts["role_state"]["mood"], "有点想你")

    async def test_external_memory_owner_fallback_graceful_when_absent_and_works_when_present(self):
        app = await self.enabled()
        context = self.contact_context()
        # Graceful None when memory_companion is absent.
        self.assertIsNone(await prepare_background_external_memory(NS(), app, context, query="测试"))

        # Works via read_memory_owner fallback when registry has no read entry.
        class _FakeBridge:
            async def recall_for_private_companion(self, _req):
                return {"items": [{"id": "m1", "content": "对方昨晚三点才睡"}]}

        fake_owner = NS(ownership=NS(delegated=True, plugin_id="memory_companion"), handle=_FakeBridge())
        with patch("companion_v2.adapters.astrbot.memory_owner.read_memory_owner", return_value=fake_owner):
            res = await prepare_background_external_memory(NS(), app, context, query="作息")
        self.assertIsNotNone(res)
        self.assertEqual(res["items"][0]["content"], "对方昨晚三点才睡")


if __name__ == "__main__":
    unittest.main()
