"""Tests for PC #730 tail items (advanced config limits + inspector SSOT config_path) and proactive SQLite N+1 batching."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
import json
from time import perf_counter
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from companion_v2.conversation.request_assembly_inspector import SCENARIOS, inspect_request_assembly
from companion_v2.configuration.models import ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.conversation.media.models import ImageDescriptor
from companion_v2.conversation.media.understanding import DEFAULTS as UNDERSTANDING_DEFAULTS, settings as understanding_settings
from companion_v2.conversation.media.video.models import (
    MAX_CONFIGURABLE_SELECTED_FRAMES,
    MAX_SELECTED_FRAMES,
    VideoDescriptor,
    VideoFrameDescriptor,
    selected_indices,
)
from companion_v2.conversation.native_history import reference as native_reference
from companion_v2.conversation.native_observations import NativeConversationObservations
from companion_v2.conversation.private_history import VERSION as PRIVATE_HISTORY_VERSION
from companion_v2.conversation.recalls import MessageRecall
from companion_v2.conversation.reply_settings import PRIVATE_TOOL_DEFAULTS, private_tool_settings
from companion_v2.conversation.web_tools import WebSearchTools
from companion_v2.delivery.history import BackgroundHistory
from companion_v2.delivery.media import manifest_hash
from companion_v2.delivery.models import DeliveryReceipt
from companion_v2.delivery.service import DeliveryOwner, DeliveryRequest
from companion_v2.execution.models import TaskContext, TaskError, digest, encode, stamp
from companion_v2.foundation.refs import AudienceRef, OperationRef, ScopeKind, SourceRef, VersionRef
from companion_v2.proactive.configuration import configuration_fields as proactive_config_fields
from companion_v2.proactive.date_events import DateContactEvents
from companion_v2.proactive.service import GROUP as PROACTIVE_GROUP
from companion_v2.proactive.weather_events import WeatherContactEvents
from companion_v2.role_work.life.configuration import (
    DEFAULTS as LIFE_DEFAULTS,
    LifeConfigurationOwner,
    configuration_fields as life_config_fields,
    values as life_values,
)
from companion_v2.role_work.life.scheduling import sleep_rhythm
from companion_v2.sources.models import SourceRecord
from companion_v2.storage.models import OperationState
from companion_v2.system_prompts import configuration as prompt_config
from companion_v2.system_prompts.context import DISABLED_SENTINEL
from tests.test_host_application import HostFixture
from tests.test_management_access import ManagementFixture, NOW, ROLE, SCOPE


class Issue730TailConfigTests(unittest.TestCase):
    def test_life_sleep_rhythm_config_fields_validate_and_drive_sleep_rhythm(self):
        fields = {f.field_id: f for f in life_config_fields()}
        self.assertEqual(fields["role.life.sleepy_minutes"].default, 60)
        self.assertEqual((fields["role.life.sleepy_minutes"].minimum, fields["role.life.sleepy_minutes"].maximum), (10, 240))
        self.assertEqual(fields["role.life.wind_down_minutes"].default, 20)
        self.assertEqual((fields["role.life.wind_down_minutes"].minimum, fields["role.life.wind_down_minutes"].maximum), (5, 120))
        self.assertEqual(fields["role.life.wake_recovery_minutes"].default, 30)
        self.assertEqual((fields["role.life.wake_recovery_minutes"].minimum, fields["role.life.wake_recovery_minutes"].maximum), (5, 180))

        # Out-of-range values are rejected.
        with self.assertRaises(ValueError):
            life_values(NS(values={f"role.life.{k}": v for k, v in {**LIFE_DEFAULTS, "sleepy_minutes": 5}.items()}))
        with self.assertRaises(ValueError):
            life_values(NS(values={f"role.life.{k}": v for k, v in {**LIFE_DEFAULTS, "wind_down_minutes": 180}.items()}))
        with self.assertRaises(ValueError):
            life_values(NS(values={f"role.life.{k}": v for k, v in {**LIFE_DEFAULTS, "wake_recovery_minutes": 1}.items()}))

        now = datetime(2026, 12, 16, 14, 0, 0, tzinfo=timezone.utc)
        custom = {"sleepy_minutes": 120, "wind_down_minutes": 10, "wake_recovery_minutes": 60}
        # 90m before sleep: awake under default (60m), sleepy under custom (120m).
        self.assertEqual(sleep_rhythm(now, now + timedelta(minutes=90), None)["phase"], "awake")
        self.assertEqual(sleep_rhythm(now, now + timedelta(minutes=90), None, settings=custom)["phase"], "sleepy")
        # 15m before sleep: winding_down under default (20m), sleepy under custom (wind_down=10m).
        self.assertEqual(sleep_rhythm(now, now + timedelta(minutes=15), None)["phase"], "winding_down")
        self.assertEqual(sleep_rhythm(now, now + timedelta(minutes=15), None, settings=custom)["phase"], "sleepy")
        # 45m after wake: awake under default (30m), recovering under custom (60m).
        woke = {"state": "awake", "ended_at": (now - timedelta(minutes=45)).isoformat()}
        self.assertEqual(sleep_rhythm(now, None, woke)["phase"], "awake")
        self.assertEqual(sleep_rhythm(now, None, woke, settings=custom)["phase"], "recovering")

    def test_proactive_date_and_weather_event_windows_validate_and_apply(self):
        fields = {f.field_id: f for f in proactive_config_fields()}
        self.assertEqual(fields["proactive.contact.date_event_window_minutes"].default, 45)
        self.assertEqual((fields["proactive.contact.date_event_window_minutes"].minimum,
                          fields["proactive.contact.date_event_window_minutes"].maximum), (5, 240))
        self.assertEqual(fields["proactive.contact.weather_event_window_minutes"].default, 45)
        self.assertEqual((fields["proactive.contact.weather_event_window_minutes"].minimum,
                          fields["proactive.contact.weather_event_window_minutes"].maximum), (5, 240))

        # DateContactEvents._slot honors custom date_event_window_minutes.
        # 2026-01-01 is 元旦 (fixed Gregorian holiday).
        base_at = datetime(2026, 1, 1, 1, 0, 0, tzinfo=timezone.utc)  # 09:00 Asia/Shanghai
        fake_ctx = NS(key="win-date", scope=SCOPE, role_binding=NS(role=ROLE))
        date_events = DateContactEvents(NS(runtime=None))
        date_events._personal_entries = lambda *_a, **_kw: ()
        date_events._auto_anniversary_entries = lambda *_a, **_kw: ()

        prefs_120 = NS(
            values={
                "date_checkin_enabled": True,
                "quiet_timezone": "Asia/Shanghai",
                "important_dates": "[]",
                "important_date_lookahead_days": 0,
                "date_checkin_time": "09:00",
                "date_event_window_minutes": 120,
            },
            reason=lambda _p: None,
        )
        # +90m is outside default 45m, inside custom 120m.
        slot_120 = date_events._slot(fake_ctx, prefs_120, base_at + timedelta(minutes=90))
        self.assertIsNotNone(slot_120)
        self.assertEqual(slot_120[0].expires_at, base_at + timedelta(minutes=120))

        prefs_15 = NS(values={**prefs_120.values, "date_event_window_minutes": 15}, reason=lambda _p: None)
        self.assertIsNone(date_events._slot(fake_ctx, prefs_15, base_at + timedelta(minutes=20)))

        # WeatherContactEvents._slot honors custom weather_event_window_minutes.
        fake_runtime = NS()
        loc_json = json.dumps({"name": "上海", "latitude": 31.23, "longitude": 121.47}, ensure_ascii=False)
        fake_role_state = NS(runtime=fake_runtime, settings=lambda _c: ({"planning_weather_location": loc_json}, None))
        with patch("companion_v2.proactive.weather_events.bind", return_value=NS(close=lambda: None)):
            weather_events = WeatherContactEvents(NS(runtime=fake_runtime), fake_role_state, port=object())
        w_base = datetime(2026, 1, 1, 0, 30, 0, tzinfo=timezone.utc)  # 08:30 Asia/Shanghai
        w_prefs_120 = NS(
            values={
                "weather_checkin_enabled": True,
                "quiet_timezone": "Asia/Shanghai",
                "weather_checkin_time": "08:30",
                "weather_event_window_minutes": 120,
            },
            reason=lambda _p: None,
        )
        w_slot = weather_events._slot(fake_ctx, w_prefs_120, w_base + timedelta(minutes=80))
        self.assertIsNotNone(w_slot)
        self.assertEqual(w_slot[0].expires_at, w_base + timedelta(minutes=120))
        w_prefs_10 = NS(values={**w_prefs_120.values, "weather_event_window_minutes": 10}, reason=lambda _p: None)
        self.assertIsNone(weather_events._slot(fake_ctx, w_prefs_10, w_base + timedelta(minutes=15)))

    def test_web_search_turn_limit_and_video_max_selected_frames_config_and_runtime(self):
        # 1. Reply presentation config validation.
        self.assertEqual(PRIVATE_TOOL_DEFAULTS["web_search_max_per_turn"], 2)
        self.assertEqual(private_tool_settings({"web_search_max_per_turn": 5})["web_search_max_per_turn"], 5)
        with self.assertRaises(ConfigurationError):
            private_tool_settings({"web_search_max_per_turn": 0})
        with self.assertRaises(ConfigurationError):
            private_tool_settings({"web_search_max_per_turn": 9})

        self.assertEqual(UNDERSTANDING_DEFAULTS["video_max_selected_frames"], MAX_SELECTED_FRAMES)
        self.assertEqual(understanding_settings({"video_max_selected_frames": 6})["video_max_selected_frames"], 6)
        with self.assertRaises(ConfigurationError):
            understanding_settings({"video_max_selected_frames": 0})
        with self.assertRaises(ConfigurationError):
            understanding_settings({"video_max_selected_frames": 9})

        # 2. WebSearchTools respects configured resolver ceiling (4 allowed, 5th rejected).
        class FakePort:
            async def fetch(self):
                return NS(items=(NS(title="结果", url="https://example.com", source="test", summary="摘要", published_at=None),))

        tools = WebSearchTools(lambda _ctx, _q, _c: FakePort(), max_searches_resolver=lambda _ctx: 4)
        fake_run = NS(task=NS(task_id="turn-1"), validate=lambda: None)
        fake_ctx = NS(scope=SCOPE)

        async def run_five():
            outcomes = []
            for idx in range(5):
                outcomes.append(await tools.execute(fake_run, fake_ctx, {"query": f"问题 {idx}"}, observed_at=NOW))
            return outcomes

        outcomes = asyncio.run(run_five())
        self.assertEqual([o["state"] for o in outcomes[:4]], ["succeeded"] * 4)
        self.assertEqual(outcomes[4]["state"], "failed")
        self.assertEqual(outcomes[4]["code"], "web_search_turn_limit")

        # 3. Video selected_indices & VideoDescriptor accept configured 1..8 uniform frame caps.
        self.assertEqual(selected_indices(20), (0, 6, 12, 19))
        idx_6 = selected_indices(20, max_frames=6)
        self.assertEqual(len(idx_6), 6)
        self.assertEqual(idx_6, (0, 3, 7, 11, 15, 19))
        self.assertEqual(len(selected_indices(20, max_frames=MAX_CONFIGURABLE_SELECTED_FRAMES + 5)), 8)

        img_hash = hashlib.sha256(b"png-bytes").hexdigest()
        frames_6 = tuple(
            VideoFrameDescriptor(
                frame_idx,
                slot * 1000,
                ImageDescriptor(slot, "image/png", 320, 240, 128, img_hash),
            )
            for slot, frame_idx in enumerate(idx_6)
        )
        desc = VideoDescriptor(
            0, "video/mp4", 4096, hashlib.sha256(b"mp4").hexdigest(),
            320, 240, 20, 10000, 1, frames_6, "decoder_elapsed_ms", "opencv:4.10.0",
        )
        self.assertEqual(len(desc.frames), 6)


class RequestAssemblyInspectorConfigPathTests(ManagementFixture):
    def test_every_segment_exposes_exact_ssot_config_path_and_override_state(self):
        context = NS(key="win-path-1", scope=SCOPE, role_binding=NS(role=ROLE))
        app = NS(runtime=self.runtime)

        owner = prompt_config.RoleSystemPromptConfigurationOwner(self.runtime)
        target = prompt_config.target_for(context)
        fields = prompt_config.configuration_fields()
        before = owner.read(target, fields)
        owner.write(
            target, fields,
            changes={
                "system.prompts.reply_policy": "自定义私聊感知规则。",
                "system.prompts.contact_write": DISABLED_SENTINEL,
            },
            reset=(), expected_revision=before.revision, observed_at=NOW,
        )

        for scenario in SCENARIOS:
            result = inspect_request_assembly(app, context, scenario=scenario, now=NOW)
            self.assertEqual(result["llm_calls"], 0)
            self.assertEqual(result["sqlite_writes"], 0)
            for seg in result["segments"]:
                self.assertIn("config_path", seg)
                self.assertTrue(seg["config_path"] and "." in seg["config_path"], seg)
                self.assertTrue(seg["config_view"], seg)
                self.assertIn(seg["override_state"], ("default", "override", "disabled"))

        priv = {s["editable_key"]: s for s in inspect_request_assembly(app, context, scenario="private", now=NOW)["segments"]}
        self.assertEqual(priv["system.prompts.reply_policy"]["config_path"], "system.prompts.reply_policy")
        self.assertEqual(priv["system.prompts.reply_policy"]["override_state"], "override")
        self.assertEqual(priv["perception.memory"]["config_path"], "memory.context_items")
        self.assertEqual(priv["perception.life"]["config_path"], "conversation.perception.life_activity_limit")
        self.assertEqual(priv["perception.role_state"]["config_path"], "role.state.reply_state_injection_mode")
        self.assertEqual(priv["perception.private_reply_context"]["config_path"], "conversation.perception.private_reply_before_turns")

        staged = {s["editable_key"]: s for s in inspect_request_assembly(app, context, scenario="proactive_staged", now=NOW)["segments"]}
        self.assertEqual(staged["proactive.cache_sharing_proactive"]["config_path"], "proactive.contact.cache_sharing_proactive")
        self.assertEqual(staged["system.prompts.contact_write"]["config_path"], "system.prompts.contact_write")
        self.assertEqual(staged["system.prompts.contact_write"]["override_state"], "disabled")

        state_m = {s["editable_key"]: s for s in inspect_request_assembly(app, context, scenario="state_maintenance", now=NOW)["segments"]}
        self.assertEqual(state_m["role_state.maintenance_dialogue_limit"]["config_path"], "role.state.maintenance_dialogue_limit")


class ProactiveAdmissionN1BatchingTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    async def _seed_production_scale_history(self, *, contact_count=24, parts_per_contact=2,
                                             sources_per_contact=3, dialogue_window=12):
        """Seed a realistic multi-contact, multi-part, sliding-native-dialogue proactive history."""
        self.grant(self.important, SCOPE, PROACTIVE_GROUP)
        self.grant(self.important, SCOPE, "conversation.reply")
        self.grant(self.important, SCOPE, "text")
        self.host_instance = await self.start(self.host())
        self.app = self.host_instance.application
        trigger = self.host_instance.inbound.ingest(self.event("seed-input"), capability="text").unwrap()
        self.task_context = TaskContext(
            self.important,
            trigger.runtime_scope.persona,
            AudienceRef(SCOPE, (self.important.subject,)),
        )
        runtime = self.runtime
        obs_service = NativeConversationObservations(self.app.messages)

        # Create realistic sliding native dialogue observations across the conversation timeline
        # (each contact captures the most recent `dialogue_window` turns at the time it was sent).
        total_obs = dialogue_window + contact_count * 2
        native_refs = []
        for idx in range(total_obs):
            ts = NOW - timedelta(hours=6) + timedelta(minutes=idx * 2)
            turn_id = f"turn-{idx // 2:03d}"
            if idx % 2 == 0:
                native_in = NS(
                    route=NS(scope=SCOPE),
                    principal=self.task_context.actor.principal,
                    role=self.task_context.role_binding.role,
                    recipients=self.task_context.audience,
                    event_id=f"native-in-{idx:03d}",
                    text=f"用户日常消息第 {idx} 句",
                    at=ts,
                    instruction="保留的人格",
                    quotes=(),
                )
                ref_src = obs_service.capture_input(self.task_context, native_in, turn_id=turn_id)
                obs_id = ref_src.source_id
            else:
                ref_src = obs_service.capture_output(
                    self.task_context,
                    turn_id=turn_id,
                    event_id=f"native-out-{idx:03d}",
                    text=f"角色自然回复第 {idx} 句",
                    at=ts,
                    state="send_returned",
                )
                obs_id = ref_src.source_id
            row = runtime.read_one(
                "SELECT * FROM conversation_native_observations WHERE observation_id = ?",
                (obs_id,),
            )
            native_refs.append(native_reference(row))

        seeded_contacts = []
        for c_idx in range(contact_count):
            contact_at = NOW - timedelta(minutes=(contact_count - c_idx) * 3)
            contact_id = f"contact-n1-{c_idx:03d}"
            op_id = f"op-n1-{c_idx:03d}"
            window_slice = native_refs[c_idx * 2 : c_idx * 2 + dialogue_window]
            last_reply_ref = next(r for r in reversed(window_slice) if r["kind"] == "native_reply")
            dialogue_snapshot = {
                "version": PRIVATE_HISTORY_VERSION,
                "context_key": self.task_context.key,
                "references": window_slice,
            }

            # Publish provenance sources for this contact.
            src_docs = []
            src_hashes = []
            src_refs = []
            for s_idx in range(sources_per_contact):
                sid = f"src-n1-{c_idx:03d}-{s_idx}"
                payload = f"主动素材 {c_idx}-{s_idx}"
                sref = SourceRef(sid, "proactive.seed", SCOPE, VersionRef(sid, 1), contact_at - timedelta(seconds=5))
                self.app.proactive.sources.publish(
                    SourceRecord(sref, self.task_context.audience, digest(payload), payload),
                    observed_at=contact_at - timedelta(seconds=5),
                ).unwrap()
                src_refs.append(sref)
                src_docs.append(json.loads(encode(sref)))
                src_hashes.append(digest(payload))

            part_texts = [f"主动联系第 {c_idx} 轮第 {p + 1} 段消息。" for p in range(parts_per_contact)]
            full_body = "".join(part_texts)
            full_hash = manifest_hash(full_body, ())
            part_docs = [{"text": text, "payload_hash": manifest_hash(text, ())} for text in part_texts]

            # Record completed operation for the contact draft.
            op_ref = OperationRef(op_id, PROACTIVE_GROUP, SCOPE, VersionRef(contact_id, 1), op_id)
            self.app.proactive.operations.reserve(op_ref, parameter_hash=digest(contact_id), observed_at=contact_at).unwrap()
            self.app.proactive.operations.transition(
                op_id, expected_state=OperationState.ACCEPTED, next_state=OperationState.COMPLETED, observed_at=contact_at,
            ).unwrap()

            record_doc = {
                "decision": "send",
                "purpose": "chat",
                "parts": part_docs,
                "sources": src_docs,
                "source_hashes": src_hashes,
                "last_reply": last_reply_ref,
                "dialogue_history": dialogue_snapshot,
            }
            with runtime.transaction() as conn:
                conn.execute(
                    "INSERT INTO proactive_contacts VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        contact_id, f"task-{contact_id}", self.task_context.key,
                        encode(record_doc), full_body, full_hash, op_id, stamp(contact_at),
                    ),
                )
                for seq, pdoc in enumerate(part_docs):
                    req = DeliveryRequest(
                        PROACTIVE_GROUP,
                        contact_id,
                        self.task_context,
                        contact_id,
                        pdoc["payload_hash"],
                        contact_at,
                        contact_at + timedelta(minutes=10),
                        sequence=seq,
                        part_count=len(part_docs),
                    )
                    deliv_op_id = f"deliv-op-{c_idx:03d}-{seq}"
                    deliv_op = OperationRef(deliv_op_id, "delivery", SCOPE, VersionRef(req.delivery_id, 1), deliv_op_id)
                    self.app.outbound.operations.reserve(
                        deliv_op, parameter_hash=req.payload_hash, observed_at=contact_at,
                    ).unwrap()
                    self.app.outbound.operations.transition(
                        deliv_op_id, expected_state=OperationState.ACCEPTED,
                        next_state=OperationState.COMPLETED, observed_at=contact_at,
                    ).unwrap()
                    delivered_at = stamp(contact_at + timedelta(seconds=seq + 1))
                    platform_ref = f"onebot-message:{digest([SCOPE.platform, SCOPE.account_id])[:24]}:msg-{c_idx}-{seq}"
                    receipt_ref = f"rcpt-{c_idx:03d}-{seq}"
                    sender_doc = json.loads(encode(self.app.outbound.sender.binding))
                    proof = {
                        "part_id": req.delivery_id,
                        "operation_id": deliv_op_id,
                        "origin_key": self.task_context.key,
                        "payload_hash": req.payload_hash,
                        "status": "delivered",
                        "delivered_at": delivered_at,
                        "sender": sender_doc,
                        "platform_ref": platform_ref,
                        "receipt_ref": receipt_ref,
                    }
                    conn.execute(
                        """INSERT INTO background_deliveries(
                            delivery_id, owner, origin_key, request_json, payload_hash, sender_json,
                            task_id, state, operation_id, receipt_ref, platform_ref, dispatched_at, delivered_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, 'delivered', ?, ?, ?, ?, ?)""",
                        (
                            req.delivery_id, PROACTIVE_GROUP, self.task_context.key,
                            encode(req), req.payload_hash, encode(sender_doc),
                            f"send-{req.delivery_id}", deliv_op_id, receipt_ref,
                            platform_ref, delivered_at, delivered_at,
                        ),
                    )
                    conn.execute(
                        "INSERT INTO background_delivery_receipts VALUES (?, ?, ?, ?)",
                        (req.delivery_id, receipt_ref, encode(proof), delivered_at),
                    )
            seeded_contacts.append((contact_id, src_refs))
        return seeded_contacts, native_refs

    def _measure_admission_snapshot(self, *, limit=24):
        """Measure exact SQL read_count & wall-clock latency inside service.py:1669 read_snapshot and full admission."""
        runtime = self.runtime
        total_counts = {"read_one": 0, "read_all": 0}
        snapshot_counts = {"read_one": 0, "read_all": 0}
        in_tx = [False]
        snapshot_depth = [0]
        snapshot_elapsed = [0.0]
        orig_one = runtime.read_one
        orig_all = runtime.read_all
        orig_read_snapshot = runtime.read_snapshot
        orig_tx = runtime.transaction

        from contextlib import contextmanager

        @contextmanager
        def tracked_read_snapshot():
            outermost = not in_tx[0] and snapshot_depth[0] == 0
            if not in_tx[0]:
                snapshot_depth[0] += 1
            t_start = perf_counter() if outermost else 0.0
            try:
                with orig_read_snapshot() as conn:
                    yield conn
            finally:
                if not in_tx[0]:
                    snapshot_depth[0] -= 1
                if outermost:
                    snapshot_elapsed[0] += (perf_counter() - t_start) * 1000.0

        @contextmanager
        def tracked_tx(*args, **kwargs):
            in_tx[0] = True
            try:
                with orig_tx(*args, **kwargs) as conn:
                    yield conn
            finally:
                in_tx[0] = False

        def count_one(sql, params):
            total_counts["read_one"] += 1
            if not in_tx[0] and snapshot_depth[0] > 0:
                snapshot_counts["read_one"] += 1
            return orig_one(sql, params)

        def count_all(sql, params):
            total_counts["read_all"] += 1
            if not in_tx[0] and snapshot_depth[0] > 0:
                snapshot_counts["read_all"] += 1
            return orig_all(sql, params)

        captured = None
        t0 = perf_counter()
        admission_tx = getattr(self.app.proactive, "_admission_transaction", None)
        with patch.object(runtime, "read_snapshot", side_effect=tracked_read_snapshot), \
             patch.object(runtime, "transaction", side_effect=tracked_tx), \
             patch.object(runtime, "read_one", side_effect=count_one), \
             patch.object(runtime, "read_all", side_effect=count_all):
            if callable(admission_tx):
                with admission_tx(
                    self.task_context, capture={"limit": limit, "max_chars": 8192},
                ) as history:
                    captured = history
            else:
                from companion_v2.sources.dependencies import validation_batch
                at = self.app.tasks.now()
                with (runtime.read_snapshot(), validation_batch(runtime, at),
                      self.app.proactive.history.validation_scope()):
                    captured = self.app.proactive.history.capture(
                        self.task_context, at, action=PROACTIVE_GROUP, limit=limit, max_chars=8192,
                    )
                    self.app.proactive.history.read(
                        captured, self.task_context, at, action=PROACTIVE_GROUP,
                    )
        total_ms = (perf_counter() - t0) * 1000.0
        snap_reads = snapshot_counts["read_one"] + snapshot_counts["read_all"]
        total_reads = total_counts["read_one"] + total_counts["read_all"]
        return snap_reads, snapshot_elapsed[0], total_reads, total_ms, captured, snapshot_counts

    async def test_admission_snapshot_n1_batching_reduces_reads_to_under_20_with_exact_parity(self):
        seeded_contacts, _ = await self._seed_production_scale_history(
            contact_count=24, parts_per_contact=2, sources_per_contact=3, dialogue_window=12,
        )

        # Warm up once then measure optimized batched path (avg over 5 runs for stable latency).
        self._measure_admission_snapshot(limit=24)
        batched_samples = [self._measure_admission_snapshot(limit=24) for _ in range(5)]
        batched_snap_reads = batched_samples[0][0]
        batched_snap_ms = sum(s[1] for s in batched_samples) / len(batched_samples)
        batched_total_reads = batched_samples[0][2]
        batched_total_ms = sum(s[3] for s in batched_samples) / len(batched_samples)
        batched_history = batched_samples[0][4]
        batched_breakdown = batched_samples[0][5]

        self.assertGreaterEqual(len(batched_history["references"]), 20)
        # Strict batching target: <= 20 SQL reads inside read_snapshot() (unbatched exceeded 700).
        self.assertLessEqual(
            batched_snap_reads, 20,
            f"Expected <= 20 SQL reads in read_snapshot, got {batched_snap_reads} ({batched_breakdown})",
        )

        # 2. Measure pre-Commit-3 unbatched baseline (disabling batch prefetch + new scope/batch caches)
        #    for exact parity & speedup verification.
        original_owner = self.app.outbound.owners[PROACTIVE_GROUP]
        unbatched_owner = replace(original_owner, history_prefetch=None)
        unbatched_owners = dict(self.app.outbound.owners)
        unbatched_owners[PROACTIVE_GROUP] = unbatched_owner

        from contextlib import contextmanager
        orig_vs = BackgroundHistory.validation_scope

        class _DisabledCache(dict):
            def get(self, _k, default=None):
                return default
            def __contains__(self, _k):
                return False
            def __setitem__(self, _k, _v):
                pass

        @contextmanager
        def _legacy_validation_scope(self_hist):
            with orig_vs(self_hist) as scope:
                for key in ("dialogue_snapshots", "reset", "parsed_requests", "parsed_contexts", "reply_ref_recalled"):
                    scope[key] = _DisabledCache()
                yield scope

        with patch.object(self.app.outbound, "owners", unbatched_owners), \
             patch.object(BackgroundHistory, "validation_scope", _legacy_validation_scope), \
             patch.object(BackgroundHistory, "_prefetch_delivery_batch", lambda *a, **kw: None), \
             patch("companion_v2.conversation.native_history.prefetch_references", lambda *a, **kw: None), \
             patch("companion_v2.sources.dependencies.active_validation_batch", lambda *a, **kw: None):
            baseline_samples = [self._measure_admission_snapshot(limit=24) for _ in range(5)]

        baseline_snap_reads = baseline_samples[0][0]
        baseline_snap_ms = sum(s[1] for s in baseline_samples) / len(baseline_samples)
        baseline_total_reads = baseline_samples[0][2]
        baseline_total_ms = sum(s[3] for s in baseline_samples) / len(baseline_samples)
        baseline_history = baseline_samples[0][4]

        self.assertEqual(batched_history, baseline_history, "Batched history must match unbatched byte-for-byte")
        self.assertGreaterEqual(baseline_snap_reads, 700, f"Baseline should match prod ~703 reads, got {baseline_snap_reads}")
        query_drop_pct = (1.0 - batched_snap_reads / baseline_snap_reads) * 100.0
        latency_drop_pct = (1.0 - batched_snap_ms / baseline_snap_ms) * 100.0
        # Production observed 2,418ms / 703 reads (~3.44ms/read on disk-backed WAL SQLite).
        # Even at a conservative 0.5ms/read I/O cost (7x faster than prod), measure realistic I/O latency reduction:
        io_per_read_ms = 0.5
        baseline_io_ms = baseline_snap_ms + baseline_snap_reads * io_per_read_ms
        batched_io_ms = batched_snap_ms + batched_snap_reads * io_per_read_ms
        io_latency_drop_pct = (1.0 - batched_io_ms / baseline_io_ms) * 100.0
        # Also measure actual wall-clock latency under real 0.5ms/read sleep (1 sample each) to verify end-to-end speedup.
        import time as _time
        orig_one_io = self.runtime.read_one
        orig_all_io = self.runtime.read_all

        def _slow_one(sql, params):
            _time.sleep(0.0005)
            return orig_one_io(sql, params)

        def _slow_all(sql, params):
            _time.sleep(0.0005)
            return orig_all_io(sql, params)

        with patch.object(self.runtime, "read_one", side_effect=_slow_one), \
             patch.object(self.runtime, "read_all", side_effect=_slow_all):
            _, batched_real_io_ms, _, _, _, _ = self._measure_admission_snapshot(limit=24)
            with patch.object(self.app.outbound, "owners", unbatched_owners), \
                 patch.object(BackgroundHistory, "validation_scope", _legacy_validation_scope), \
                 patch.object(BackgroundHistory, "_prefetch_delivery_batch", lambda *a, **kw: None), \
                 patch("companion_v2.conversation.native_history.prefetch_references", lambda *a, **kw: None), \
                 patch("companion_v2.sources.dependencies.active_validation_batch", lambda *a, **kw: None):
                _, baseline_real_io_ms, _, _, _, _ = self._measure_admission_snapshot(limit=24)
        real_io_drop_pct = (1.0 - batched_real_io_ms / baseline_real_io_ms) * 100.0

        self.assertGreaterEqual(query_drop_pct, 97.0)
        # In tiny RAM-cached SQLite (~0.04ms/read), pure-Python digest/JSON checks take ~13ms;
        # wall-clock still drops >50%, and under realistic disk I/O (0.5ms/read vs prod 3.44ms/read) drops >90% (>85% target).
        self.assertGreaterEqual(latency_drop_pct, 50.0)
        self.assertGreaterEqual(io_latency_drop_pct, 90.0)
        self.assertGreaterEqual(real_io_drop_pct, 85.0)
        print(
            f"\n[Proactive N+1 Benchmark] contacts=24 parts=48 sources=72 sliding_dialogue=60 (12/contact):\n"
            f"  read_snapshot (RAM): baseline={baseline_snap_reads} reads ({baseline_snap_ms:.2f}ms) -> "
            f"batched={batched_snap_reads} reads ({batched_snap_ms:.2f}ms) "
            f"[query_drop={query_drop_pct:.1f}%, ram_latency_drop={latency_drop_pct:.1f}%]\n"
            f"  read_snapshot (0.5ms/read I/O): baseline={baseline_real_io_ms:.1f}ms -> "
            f"batched={batched_real_io_ms:.1f}ms [io_latency_drop={real_io_drop_pct:.1f}%]\n"
            f"  full_admission: baseline={baseline_total_reads} reads ({baseline_total_ms:.2f}ms) -> "
            f"batched={batched_total_reads} reads ({batched_total_ms:.2f}ms)"
        )

        # 3. Security & revocation parity: revoking one contact's provenance source MUST exclude it cleanly!
        newest_contact_id, newest_sources = seeded_contacts[-1]
        newest_delivery_ids = {
            row["delivery_id"]
            for row in self.runtime.read_all(
                "SELECT delivery_id FROM background_deliveries WHERE json_extract(request_json, '$.source_ref') = ?",
                (newest_contact_id,),
            )
        }
        before_ids = {ref["delivery_id"] for ref in batched_history["references"]}
        self.assertTrue(newest_delivery_ids and newest_delivery_ids.issubset(before_ids))
        revoked_ref = newest_sources[0]
        gov_row = self.runtime.read_one(
            "SELECT governance_revision FROM sources WHERE source_id = ?", (revoked_ref.source_id,),
        )
        self.app.proactive.sources.revoke(
            revoked_ref,
            expected_governance_revision=gov_row["governance_revision"],
            observed_at=self.clock.now(),
        ).unwrap()

        after_revoke_reads, _, _, _, after_revoke_history, _ = self._measure_admission_snapshot(limit=24)
        self.assertLessEqual(after_revoke_reads, 20)
        after_revoke_ids = {ref["delivery_id"] for ref in after_revoke_history["references"]}
        self.assertTrue(newest_delivery_ids.isdisjoint(after_revoke_ids))

        # 4. Security parity: platform recall on a delivered reply MUST exclude that part!
        target_deliv_id = after_revoke_history["references"][-1]["delivery_id"]
        target_row = self.runtime.read_one(
            "SELECT platform_ref FROM background_deliveries WHERE delivery_id = ?", (target_deliv_id,),
        )
        prefix = self.app.messages.recalls.platform_reference(SCOPE, "")
        msg_id = target_row["platform_ref"][len(prefix):]
        self.app.messages.recalls.accept(
            MessageRecall.from_scope(SCOPE, msg_id, SCOPE.account_id),
        ).unwrap()

        after_recall_reads, _, _, _, after_recall_history, _ = self._measure_admission_snapshot(limit=24)
        self.assertLessEqual(after_recall_reads, 20)
        remaining_ids = {ref["delivery_id"] for ref in after_recall_history["references"]}
        self.assertNotIn(target_deliv_id, remaining_ids)


if __name__ == "__main__":
    unittest.main()
