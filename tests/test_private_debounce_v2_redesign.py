"""Comprehensive tests for the 4-layer adaptive private debounce, pre-warm, and pre-TTFT barge-in redesign."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

from tests import astrbot_data_root  # noqa: F401 - isolate SDK before host imports
from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA, inject_core_reply_prompt
from astrbot_host.core_reply_context import build_core_reply_prompt
from astrbot_host.core_reply_forwards import apply_debounced_private_merge
from astrbot_host.core_reply_followup_guard import CoreReplyFollowUpGuard
from astrbot_host.core_reply_perception import inject_core_reply_perception_policy
from astrbot_host.private_debounce import PrivateDebounce
from astrbot_host.private_debounce_prewarm import (
    SpeculativePrewarmBundle,
    prewarm_private_turn_static,
    read_recent_private_dialogue,
)
from astrbot_host.private_reply_followup import PrivateReplyFollowUps
from astrbot_host.private_semantic_debounce import (
    LayaTurnCompleteness,
    fast_path_complete_reason,
)
from astrbot_host.private_turn_lifecycle import (
    MAX_SOFT_ROLLBACKS_PER_BURST,
    SOFT_ROLLBACK_SETTLE_SECONDS,
    PrivateTurnLifecycle,
    TurnStage,
    is_soft_barge_in_aborted,
)
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.conversation.private_debounce import (
    DEFAULTS,
    PRESET_CONFIGS,
    Policy,
    classify_turn_signal,
    has_deferral_or_media_cue,
    infer_preset,
    quiet_seconds,
    resolve_semantic_mode,
)
from companion_v2.conversation.reply_settings import (
    GROUP,
    ReplyConfigurationOwner,
    configuration_fields,
    private_debounce_settings,
)
from companion_v2.conversation.segmentation import SegmentationPolicy
from astrbot_host.laya_client import LayaDecisionClient
from companion_v2.decision.prompt import render_model_state, render_turn_completeness_state
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.storage.runtime import StorageRuntime
from tests.multi_host_support import MultiFixture
from tests.test_management_access import NOW


def _private_event(
    *,
    umo: str = "onebot_qq:FriendMessage:u-42",
    sender_id: str = "u-42",
    text: str = "",
    parts=(),
    message_id: str = "m-1",
    created_at=None,
):
    if not parts and text:
        parts = [NS(type="Plain", text=text)]
    extras: dict = {}
    stopped = {"value": False}

    def get_extra(key=None, default=None):
        if key is None:
            return dict(extras)
        return extras.get(key, default)

    def set_extra(key, value):
        extras[key] = value

    def stop_event():
        stopped["value"] = True

    ev = NS(
        unified_msg_origin=umo,
        session_id=umo,
        message_str=text,
        message_obj=NS(
            type="FriendMessage",
            message=list(parts),
            message_str=text,
            message_id=message_id,
            sender=NS(user_id=sender_id),
            raw_message={"message_id": message_id},
        ),
        created_at=created_at or datetime(2026, 12, 5, 12, 0, 0, tzinfo=timezone.utc),
        get_platform_name=lambda: "aiocqhttp",
        get_sender_id=lambda: sender_id,
        get_session_id=lambda: umo,
        get_messages=lambda: list(ev.message_obj.message),
        get_extra=get_extra,
        set_extra=set_extra,
        is_stopped=lambda: stopped["value"],
        stop_event=stop_event,
        call_llm=False,
        is_wake=False,
        is_at_or_wake_command=False,
        _has_send_oper=False,
        send=AsyncMock(return_value=True),
        send_streaming=AsyncMock(return_value=True),
        get_result=lambda: None,
        set_result=lambda _r: None,
    )
    ev._extras = extras
    return ev


class Layer0SemanticSwitchAndFastPathTests(unittest.TestCase):
    def test_semantic_mode_is_single_source_of_truth_and_preserves_legacy_upgrade(self):
        # v7.5.3 DB upgrade pair: semantic_mode="laya" beside legacy semantic_enabled=False
        # must preserve Laya instead of silently downgrading to "off".
        pol1 = Policy.from_milliseconds(
            True, 1200, 3000, 10000, semantic_enabled=False, semantic_mode="laya"
        )
        self.assertEqual(pol1.semantic_mode, "laya")
        self.assertTrue(pol1.semantic_enabled)

        pol2 = private_debounce_settings({
            "private_debounce_enabled": True,
            "private_debounce_semantic_enabled": False,
            "private_debounce_semantic_mode": "laya",
        })
        self.assertEqual(pol2.semantic_mode, "laya")
        self.assertTrue(pol2.semantic_enabled)
        self.assertEqual(pol2.preset, "custom")

        # Direct Policy() keeps canonical semantic_mode over stale legacy False,
        # while explicit semantic_mode="off" overrides stale legacy True.
        pol3 = Policy(semantic_enabled=False, semantic_mode="laya")
        self.assertEqual(pol3.semantic_mode, "laya")
        self.assertTrue(pol3.semantic_enabled)

        pol4 = Policy.from_milliseconds(
            True, 1200, 3000, 10000, semantic_enabled=True, semantic_mode="off"
        )
        self.assertEqual(pol4.semantic_mode, "off")
        self.assertFalse(pol4.semantic_enabled)

        # Missing semantic_mode still falls back to legacy semantic_enabled cleanly.
        pol_legacy_on = private_debounce_settings({"private_debounce_semantic_enabled": True})
        self.assertEqual(pol_legacy_on.semantic_mode, "onnx")
        self.assertTrue(pol_legacy_on.semantic_enabled)

        pol_legacy_off = private_debounce_settings({"private_debounce_semantic_enabled": False})
        self.assertEqual(pol_legacy_off.semantic_mode, "off")
        self.assertFalse(pol_legacy_off.semantic_enabled)

        # Omitted legacy boolean + explicit mode="laya" activates Laya cleanly.
        pol5 = private_debounce_settings({"private_debounce_semantic_mode": "laya"})
        self.assertEqual(pol5.semantic_mode, "laya")
        self.assertTrue(pol5.semantic_enabled)

    def test_owner_read_preserves_v753_laya_and_aligns_writes_and_presets(self):
        with TemporaryDirectory(prefix="companion-v2-debounce-preset-") as directory:
            runtime = StorageRuntime.open(data_root=Path(directory) / "runtime", installation_id="inst-p")
            try:
                fields = configuration_fields(SegmentationPolicy(), False, 0)
                owner = ReplyConfigurationOwner(runtime)
                role = SubjectRef("inst-p", SubjectKind.BOT, "role-a")
                scope = ScopeRef("inst-p", "onebot", ScopeKind.PRIVATE, "u-1", "bot-1", "acc-1", "conv-1", "sess-1")
                target = ConfigTarget("inst-p", ConfigLayer.WINDOW, role, scope, bot_id="bot-1")

                # Simulate v7.5.3 DB row storing same-rev semantic_enabled=False + semantic_mode="laya"
                super(ReplyConfigurationOwner, owner).write(
                    target, fields,
                    changes={
                        GROUP + ".private_debounce_semantic_enabled": False,
                        GROUP + ".private_debounce_semantic_mode": "laya",
                    },
                    reset=(), expected_revision=0, observed_at=NOW,
                )
                snap = owner.read(target, fields)
                self.assertEqual(snap.fields[GROUP + ".private_debounce_semantic_mode"].value, "laya")
                self.assertTrue(snap.fields[GROUP + ".private_debounce_semantic_enabled"].value)
                self.assertEqual(snap.fields[GROUP + ".private_debounce_preset"].value, "custom")

                # Form submitting BOTH semantic_mode="laya" and stale semantic_enabled=False
                # force-aligns legacy semantic_enabled=True on disk.
                owner.write(
                    target, fields,
                    changes={
                        GROUP + ".private_debounce_semantic_mode": "laya",
                        GROUP + ".private_debounce_semantic_enabled": False,
                    },
                    reset=(), expected_revision=snap.revision, observed_at=NOW,
                )
                snap_aligned = owner.read(target, fields)
                self.assertEqual(snap_aligned.fields[GROUP + ".private_debounce_semantic_mode"].value, "laya")
                self.assertTrue(snap_aligned.fields[GROUP + ".private_debounce_semantic_enabled"].value)

                # Selecting patient preset expands timing + semantic_mode="laya" + semantic_enabled=True
                owner.write(
                    target, fields,
                    changes={GROUP + ".private_debounce_preset": "patient"},
                    reset=(), expected_revision=snap_aligned.revision, observed_at=NOW,
                )
                snap_patient = owner.read(target, fields)
                self.assertEqual(snap_patient.fields[GROUP + ".private_debounce_preset"].value, "patient")
                self.assertEqual(snap_patient.fields[GROUP + ".private_debounce_min_ms"].value, 1800)
                self.assertEqual(snap_patient.fields[GROUP + ".private_debounce_max_ms"].value, 3800)
                self.assertEqual(snap_patient.fields[GROUP + ".private_debounce_total_ms"].value, 12000)
                self.assertEqual(snap_patient.fields[GROUP + ".private_debounce_semantic_mode"].value, "laya")
                self.assertTrue(snap_patient.fields[GROUP + ".private_debounce_semantic_enabled"].value)

                # Manually changing min_ms without changing preset displays "custom" on read.
                owner.write(
                    target, fields,
                    changes={GROUP + ".private_debounce_min_ms": 1500},
                    reset=(), expected_revision=snap_patient.revision, observed_at=NOW,
                )
                snap_custom = owner.read(target, fields)
                self.assertEqual(snap_custom.fields[GROUP + ".private_debounce_preset"].value, "custom")

                # Selecting fast preset disables Laya cleanly
                owner.write(
                    target, fields,
                    changes={GROUP + ".private_debounce_preset": "fast"},
                    reset=(), expected_revision=snap_custom.revision, observed_at=NOW,
                )
                snap_fast = owner.read(target, fields)
                self.assertEqual(snap_fast.fields[GROUP + ".private_debounce_preset"].value, "fast")
                self.assertEqual(snap_fast.fields[GROUP + ".private_debounce_min_ms"].value, 900)
                self.assertEqual(snap_fast.fields[GROUP + ".private_debounce_semantic_mode"].value, "off")
                self.assertFalse(snap_fast.fields[GROUP + ".private_debounce_semantic_enabled"].value)
            finally:
                runtime.close()

    def test_fast_path_never_short_circuits_short_bare_punct_or_deferral_cues(self):
        # Structural guards (<=4 visible chars, bare punctuation, ellipsis) never fast-path.
        for tricky in (
            "？",
            "???",
            "啊？",
            "嗯！",
            "...",
            "……",
            "等一下！",
            "先别回。",
            "你看下！",
            "马上发！",
        ):
            with self.subTest(text=tricky):
                self.assertIsNone(fast_path_complete_reason(tricky, 5.0))
        # Semantic debounce_hold prevents fast-path even on longer punctuated sentences.
        for hold_text in ("我发个图！", "等一下我发张图。", "截个图给你看！"):
            with self.subTest(hold_text=hold_text):
                self.assertIsNone(fast_path_complete_reason(hold_text, 5.0, debounce_hold=True))
        self.assertEqual(fast_path_complete_reason("明天几点一起吃晚饭？", 5.0), "terminal_punctuation")
        self.assertEqual(fast_path_complete_reason("我刚到家已经洗完澡准备休息啦。", 5.0), "terminal_punctuation")


class Layer1AdaptiveEndpointingAndParallelJevTests(unittest.IsolatedAsyncioTestCase):
    def test_signal_tiered_quiet_windows_match_latency_targets(self):
        policy = Policy()  # default balanced: min=1.2s, max=3.0s, total=10.0s

        # 1. Clear complete utterance >=15 chars or complete question >=6 chars: 1.0-1.2s
        t_complete_q = quiet_seconds("明天上午几点出门？", policy)
        t_complete_long = quiet_seconds("我刚才在楼下买了一杯热美式准备回房间继续看书。", policy)
        self.assertGreaterEqual(t_complete_q, 1.0)
        self.assertLessEqual(t_complete_q, 1.2)
        self.assertGreaterEqual(t_complete_long, 1.0)
        self.assertLessEqual(t_complete_long, 1.2)

        # 2. Short / ambiguous / bare punctuation: 2.6-3.2s
        for short_text in ("？", "啊？", "嗯！", "在吗", "等下……", "我刚才看了一下，"):
            t_short = quiet_seconds(short_text, policy)
            self.assertGreaterEqual(t_short, 2.6, short_text)
            self.assertLessEqual(t_short, 3.2, short_text)

        # 3. Semantic deferral / media-coming hold: 6.0-8.0s (zero-wordlist: Fail-Open without signal)
        self.assertFalse(has_deferral_or_media_cue("等一下我发张图！"))
        t_cue = quiet_seconds("等一下我发张图！", policy, debounce_hold=True)
        self.assertGreaterEqual(t_cue, 6.0)
        self.assertLessEqual(t_cue, 8.0)
        self.assertTrue(has_deferral_or_media_cue("等一下我发张图！", debounce_hold=True))
        self.assertEqual(classify_turn_signal("等一下我发张图！", debounce_hold=True), "deferral_cue")

        # 4. Auto-release rapidly once promised image arrives
        t_released = quiet_seconds("", policy, has_attachment=True, deferral_satisfied=True)
        self.assertLessEqual(t_released, 0.6)

        # 5. Active burst extension (inputs >= 2): 1.8-2.0s
        t_burst = quiet_seconds("明天上午十点在咖啡店见吧。", policy, input_count=2)
        self.assertGreaterEqual(t_burst, 1.8)
        self.assertLessEqual(t_burst, 2.0)

    async def test_deferral_cue_auto_releases_early_when_image_arrives(self):
        policy = Policy(min_seconds=0.04, max_seconds=0.08, total_seconds=8.0, semantic_mode="off")
        manager = PrivateDebounce(policy, log_enabled=False)
        self.addAsyncCleanup(manager.close)

        e1 = _private_event(text="等一下我发张图", message_id="d-1")
        img = NS(type="Image", file="screenshot.png")
        e2 = _private_event(text="", parts=[img], message_id="d-2")

        r1 = manager.reserve("target", e1, "等一下我发张图", debounce_hold=True)
        self.assertTrue(r1.pending.deferral_cue_active)
        self.assertGreaterEqual(manager._quiet_for(r1.pending), 6.0)

        t_wait1 = asyncio.create_task(manager.wait_for_quiet(r1, e1))
        await asyncio.sleep(0.01)
        self.assertFalse(t_wait1.done())

        # Promised image arrives -> clears deferral hold and releases rapidly!
        r2 = manager.reserve("target", e2, "", attachments=(img,))
        self.assertIs(r2.pending, r1.pending)
        self.assertFalse(r2.pending.deferral_cue_active)
        self.assertTrue(r2.pending.deferral_satisfied)
        self.assertEqual(await asyncio.wait_for(t_wait1, 0.5), "superseded")

        started = asyncio.get_running_loop().time()
        self.assertEqual(await asyncio.wait_for(manager.wait_for_quiet(r2, e2), 0.5), "ready")
        elapsed = asyncio.get_running_loop().time() - started
        self.assertLess(elapsed, 0.35, "Deferral wait must auto-release rapidly after image arrives")

        entries = await manager.finish(r2, e2)
        self.assertEqual([item[1] for item in entries], ["等一下我发张图", ""])
        self.assertEqual(r2.pending.attachments, [img])

    async def test_parallel_jev_launches_at_t0_with_recent_dialogue_and_bounded_extensions(self):
        seen_facts: list[dict] = []
        jev_started = asyncio.Event()
        next_state = {"value": "uncertain"}

        class FakeService:
            store = NS(raw=lambda: {"enabled": True, "timeout_seconds": 6})

            def set_trace(self, **_kw):
                pass

            async def classify_turn_completeness(self, facts, *, timeout_seconds=None):
                seen_facts.append(dict(facts))
                jev_started.set()
                await asyncio.sleep(0.02)
                return {"status": "ok", "turn_state": next_state["value"]}

        # Confirm render_turn_completeness_state carries recent_dialogue[-2:] (<=150 chars each) + elapsed_ms + input_count
        long_bot = "你刚才说今晚要早点休息怎么还在熬夜写代码啊" * 20
        rendered = json.loads(render_turn_completeness_state({
            "user_text": "？",
            "input_parts": ["？"],
            "input_count": 1,
            "elapsed_ms": 120,
            "recent_dialogue": [
                {"speaker": "user", "text": "旧消息应该被裁掉"},
                {"speaker": "assistant", "text": long_bot},
                {"speaker": "user", "text": "上一句用户消息"},
            ],
        }))
        self.assertEqual(len(rendered["facts"]["recent_dialogue"]), 2)
        self.assertLessEqual(len(rendered["facts"]["recent_dialogue"][0]["text"]), 150)
        self.assertEqual(rendered["facts"]["elapsed_ms"], 120)
        self.assertEqual(rendered["facts"]["input_count"], 1)

        # Verify t=0ms concurrent launch (JEV starts BEFORE the quiet timer expires!)
        laya = LayaTurnCompleteness(
            lambda _ctx: FakeService(),
            unfinished_extension_seconds=0.10,
            uncertain_extension_seconds=0.05,
        )
        # Verify default bounded extension constants match Layer 1 spec (+2.5s / +1.2s)
        default_laya = LayaTurnCompleteness(lambda _ctx: None)
        self.assertEqual(default_laya.unfinished_extension_seconds, 2.5)
        self.assertEqual(default_laya.uncertain_extension_seconds, 1.2)

        policy = Policy(min_seconds=0.08, max_seconds=0.08, total_seconds=5.0, semantic_mode="laya")
        manager = PrivateDebounce(policy, laya_semantic=laya, log_enabled=False)
        self.addAsyncCleanup(manager.close)

        e1 = _private_event(text="？", message_id="j-1")
        r1 = manager.reserve("target", e1, "？")
        recent = [
            {"speaker": "user", "text": "刚才聊到一半"},
            {"speaker": "assistant", "text": "你这个小笨蛋又忘了带钥匙吧"},
        ]
        await manager.configure(r1, e1, policy, context="ctx-1", event_ref="ev-j1", recent_dialogue=recent)

        t_start = asyncio.get_running_loop().time()
        waiter = asyncio.create_task(manager.wait_for_quiet(r1, e1))
        # JEV MUST launch at t=0ms — well before the 80ms quiet window ends!
        await asyncio.wait_for(jev_started.wait(), 0.05)
        launch_delay = asyncio.get_running_loop().time() - t_start
        self.assertLess(launch_delay, 0.05, "JEV must launch at t=0ms concurrently with quiet timer")
        self.assertEqual(len(seen_facts), 1)
        self.assertEqual(seen_facts[0]["recent_dialogue"], recent)
        self.assertIn("elapsed_ms", seen_facts[0])
        self.assertEqual(seen_facts[0]["input_count"], 1)

        # "uncertain" extends by bounded +uncertain_extension_seconds (not immediate release and not 8s/15s cliff!)
        self.assertEqual(await asyncio.wait_for(waiter, 1.0), "ready")
        total_elapsed = asyncio.get_running_loop().time() - t_start
        self.assertGreaterEqual(total_elapsed, 0.11, "uncertain must extend beyond base 80ms quiet window")
        self.assertLess(total_elapsed, 0.5, "uncertain extension must stay bounded")

    async def test_deferral_cue_forces_incomplete_in_laya_classifier_even_with_terminal_punct(self):
        called = AsyncMock()
        fake_svc = NS(store=NS(raw=lambda: {"enabled": True, "timeout_seconds": 6}), classify_turn_completeness=called)
        laya = LayaTurnCompleteness(lambda _ctx: fake_svc)
        outcome = await laya.classify_turn_state("等一下我发个图！", 5.0, debounce_hold=True)
        self.assertIsNotNone(outcome)
        self.assertEqual(outcome["turn_state"], "unfinished")
        self.assertEqual(outcome["reason"], "deferral_cue")
        called.assert_not_awaited()

    async def test_render_model_state_preserves_turn_completeness_context_fields_end_to_end(self):
        long_reply = "刚才讨论的那个计划要不要明天再确认一下" * 15
        facts = {
            "scope_kind": "private",
            "user_text": "等一下我补充张截图",
            "input_parts": ["在吗", "等一下我补充张截图"],
            "input_count": 2,
            "recent_dialogue": [
                {"speaker": "user", "text": "较早的一句应该被裁剪掉"},
                {"speaker": "assistant", "text": long_reply},
                {"speaker": "user", "text": "好的我找一下"},
            ],
            "elapsed_ms": 480,
            "attachment_kinds": ["Image", "Plain"],
            "deferral_cue": True,
        }
        raw_state = render_turn_completeness_state(facts)
        model_payload = json.loads(render_model_state(raw_state))
        self.assertEqual(model_payload["decision_fields"], ["turn_state"])
        model_facts = model_payload["facts"]
        self.assertEqual(model_facts["input_count"], 2)
        self.assertEqual(model_facts["input_parts"], ["在吗", "等一下我补充张截图"])
        self.assertEqual(len(model_facts["recent_dialogue"]), 2)
        self.assertEqual(model_facts["recent_dialogue"][0]["speaker"], "assistant")
        self.assertLessEqual(len(model_facts["recent_dialogue"][0]["text"]), 150)
        self.assertEqual(model_facts["recent_dialogue"][1], {"speaker": "user", "text": "好的我找一下"})
        self.assertEqual(model_facts["elapsed_ms"], 480)
        self.assertEqual(model_facts["attachment_kinds"], ["Image", "Plain"])
        self.assertIs(model_facts["deferral_cue"], True)

        # False/absent optional debounce fields stay omitted.
        minimal = json.loads(render_model_state(render_turn_completeness_state({
            "scope_kind": "private",
            "user_text": "嗯嗯",
            "deferral_cue": False,
            "attachment_kinds": [],
        })))["facts"]
        self.assertNotIn("deferral_cue", minimal)
        self.assertNotIn("attachment_kinds", minimal)
        self.assertNotIn("elapsed_ms", minimal)
        self.assertNotIn("recent_dialogue", minimal)

        # Unrelated Laya tasks must not inherit turn_state-only fields.
        other_task = json.loads(render_model_state(json.dumps({
            "facts": {
                "scope_kind": "private",
                "user_text": "你好",
                "elapsed_ms": 480,
                "attachment_kinds": ["Image"],
                "deferral_cue": True,
            },
            "decision_fields": ["turn_posture"],
        }, ensure_ascii=False)))["facts"]
        self.assertNotIn("elapsed_ms", other_task)
        self.assertNotIn("attachment_kinds", other_task)
        self.assertNotIn("deferral_cue", other_task)

        # End-to-end via LayaDecisionClient.classify_turn_completeness -> _post receives preserved fields.
        captured: dict = {}
        client = LayaDecisionClient(mode="remote", endpoint="https://laya.example.test/v1/systemone")

        async def fake_post(state, questions):
            captured["state"] = json.loads(state)
            captured["questions"] = questions
            return json.dumps({"answers": {"turn_state": {"type": "choice", "choice": "unfinished"}}})

        client._post = fake_post
        choice = await client.classify_turn_completeness(facts, timeout_seconds=1.5)
        self.assertEqual(choice, "unfinished")
        sent_facts = captured["state"]["facts"]
        self.assertEqual(len(sent_facts["recent_dialogue"]), 2)
        self.assertEqual(sent_facts["elapsed_ms"], 480)
        self.assertEqual(sent_facts["attachment_kinds"], ["Image", "Plain"])
        self.assertIs(sent_facts["deferral_cue"], True)


class Layer2SpeculativePrewarmAndCacheInvarianceTests(unittest.IsolatedAsyncioTestCase):
    async def test_speculative_prewarm_reused_after_burst_merge_with_byte_identical_system_hash(self):
        role = SubjectRef("inst-w", SubjectKind.BOT, "role-w")
        user = SubjectRef("inst-w", SubjectKind.HUMAN, "user-w")
        scope = ScopeRef("inst-w", "onebot", ScopeKind.PRIVATE, "u-w", "bot-1", "acc-1", "conv-w", "sess-w")
        context = NS(
            key="ctx-prewarm-1",
            scope=scope,
            actor=NS(subject=user, principal=NS(native_account_id="u-w")),
            audience=NS(recipients=(user,)),
            role_binding=NS(role=role),
        )
        reply_values = {
            GROUP + ".style_prompt": "说话自然温和，不要客服腔。",
            GROUP + ".prompt_style_mode": "guided",
            GROUP + ".enable_humanized_expression": True,
            GROUP + ".humanized_expression_prompt": "日常口语即可。",
        }
        snapshot_reads = {"count": 0}
        perception_reads = {"count": 0}
        role_state_reads = {"count": 0}

        def read_reply_snapshot(_actor, _ctx, _at):
            snapshot_reads["count"] += 1
            return NS(values=dict(reply_values))

        def read_perception(_ctx, _at):
            perception_reads["count"] += 1
            return {"settings": {"current_time_enabled": True, "calendar_enabled": False}}

        def read_role_state(_ctx, *, at, injection=True):
            role_state_reads["count"] += 1
            return {"values": {"energy": 80}}

        fake_app = NS(
            runtime=NS(read_one=lambda *_a, **_kw: None, read_all=lambda *_a, **_kw: ()),
            reply_settings=NS(snapshot=read_reply_snapshot),
            perception_settings=NS(capture=read_perception),
            role_state=NS(read=read_role_state),
            router=NS(profiles={}),
            messages=NS(
                role_state_context=None,
                expression_style_context=None,
                relationship_profile_context=None,
                cross_window_context=None,
                knowledge=None,
            ),
        )

        # 1. Start debounce burst with Msg 1; prewarm runs in background while waiting
        policy = Policy(min_seconds=0.05, max_seconds=0.08, total_seconds=1.0, semantic_mode="off")
        manager = PrivateDebounce(policy, log_enabled=False)
        self.addAsyncCleanup(manager.close)

        e1 = _private_event(text="？", message_id="pw-1")
        quote = NS(type="Reply", id="q-1", chain=[NS(type="Plain", text="你猜我今天干嘛了")])
        e2 = _private_event(text="笨蛋", parts=[quote, NS(type="Plain", text="笨蛋")], message_id="pw-2")

        r1 = manager.reserve("target-pw", e1, "？")
        prewarm_runs = {"count": 0}

        async def start_prewarm():
            prewarm_runs["count"] += 1
            return await prewarm_private_turn_static(fake_app, context, at=NOW)

        await manager.configure(r1, e1, policy, context=context, event_ref="ev-pw-1", prewarm_starter=start_prewarm)
        wait1 = asyncio.create_task(manager.wait_for_quiet(r1, e1))
        await asyncio.sleep(0.015)

        # 2. Msg 2 ([Quote] 笨蛋) merges into the SAME burst -> prewarm MUST NOT restart or duplicate!
        r2 = manager.reserve("target-pw", e2, "笨蛋", attachments=(quote,))
        self.assertIs(r2.pending, r1.pending)
        await manager.configure(r2, e2, policy, context=context, event_ref="ev-pw-2", prewarm_starter=start_prewarm)
        self.assertEqual(await asyncio.wait_for(wait1, 0.5), "superseded")
        self.assertEqual(await asyncio.wait_for(manager.wait_for_quiet(r2, e2), 0.5), "ready")

        prewarm = await manager.harvest_prewarm(r2, timeout=0.5)
        entries = await manager.finish(r2, e2)
        self.assertIsInstance(prewarm, SpeculativePrewarmBundle)
        self.assertEqual(prewarm_runs["count"], 1, "Pre-warm must run once per burst and be reused across merges")
        self.assertEqual([item[1] for item in entries], ["？", "笨蛋"])
        self.assertEqual(r2.pending.attachments, [quote])

        # 3. Build prompt COLD vs PRE-WARMED and verify 100% byte-identical stable_instruction & system_hash!
        merged_input = NS(text="？\n笨蛋", event_id="pw-2", at=NOW, instruction="？\n笨蛋")
        reads_before_prewarmed = snapshot_reads["count"]
        prompt_prewarmed = build_core_reply_prompt(fake_app, context, merged_input, at=NOW, prewarm=prewarm)
        self.assertEqual(
            snapshot_reads["count"], reads_before_prewarmed,
            "Pre-warmed prompt build must reuse cached reply_settings without re-reading SQLite",
        )
        prompt_cold = build_core_reply_prompt(fake_app, context, merged_input, at=NOW, prewarm=None)

        self.assertEqual(prompt_prewarmed.stable_instruction, prompt_cold.stable_instruction)
        self.assertEqual(prompt_prewarmed.static_contract_features, prompt_cold.static_contract_features)

        def _system_hash_for(prompt_obj):
            ev = _private_event(text="？\n笨蛋")
            ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {
                "prepared": {
                    "context": context,
                    "channel": "private",
                    "prompt_instruction": prompt_obj.context_instruction,
                    "stable_prompt_instruction": prompt_obj.stable_instruction,
                    "static_contract_features": prompt_obj.static_contract_features,
                    "perception_style": prompt_obj.perception_style,
                    "perception_policy": prompt_obj.perception_policy,
                }
            })
            req = NS(system_prompt="BASE_PERSONA", prompt="？\n笨蛋", extra_user_content_parts=[])
            inject_core_reply_perception_policy(ev, req)
            inject_core_reply_prompt(ev, req)
            return hashlib.sha256(req.system_prompt.encode("utf-8")).hexdigest(), req.system_prompt

        hash_prewarmed, sys_prewarmed = _system_hash_for(prompt_prewarmed)
        hash_cold, sys_cold = _system_hash_for(prompt_cold)
        self.assertEqual(hash_prewarmed, hash_cold, "system_hash must be 100% byte-invariant with pre-warming")
        self.assertEqual(sys_prewarmed, sys_cold)

        # Invalidated cleanly if context_key changes (persona switch)
        self.assertFalse(prewarm.is_valid_for("other-context-key"))


class Layer3PreFirstTokenBargeInAndSmokingGunTests(unittest.IsolatedAsyncioTestCase):
    async def test_smoking_gun_question_mark_plus_quote_merges_across_all_three_windows(self):
        # Window 1: Inside PrivateDebounce (COLLECTING) — both orders!
        policy = Policy(min_seconds=0.03, max_seconds=0.05, total_seconds=0.5, semantic_mode="off")
        manager = PrivateDebounce(policy, log_enabled=False)
        self.addAsyncCleanup(manager.close)

        e1 = _private_event(text="？", message_id="sg-1")
        quote = NS(type="Reply", id="q-bot", chain=[NS(type="Plain", text="我刚说的话")])
        e2 = _private_event(text="笨蛋", parts=[quote, NS(type="Plain", text="笨蛋")], message_id="sg-2")

        r1 = manager.reserve("t-sg", e1, "？")
        r2 = manager.reserve("t-sg", e2, "笨蛋", attachments=(quote,))
        self.assertIs(r2.pending, r1.pending)
        self.assertEqual(await manager.wait_for_quiet(r2, e2), "ready")
        entries = await manager.finish(r2, e2)
        merged_text = manager.combined(r2, entries)
        self.assertEqual(merged_text, "？\n笨蛋")
        self.assertTrue(apply_debounced_private_merge(e2, merged_text, attachments=r2.pending.attachments))
        self.assertEqual(e2.message_str, "？\n笨蛋")
        self.assertIs(e2.message_obj.message[-1], quote)

        # Window 2: Pre-LLM black-hole gap (PrivateReplyFollowUps open from finish() through END of on_llm_request!)
        followups = PrivateReplyFollowUps()
        e3 = _private_event(text="？", message_id="sg-3")
        quote2 = NS(type="Reply", id="q-bot-2", chain=[NS(type="Plain", text="上一句")])
        e4 = _private_event(text="笨蛋", parts=[quote2, NS(type="Plain", text="笨蛋")], message_id="sg-4")
        img2 = NS(type="Image", url="https://example.test/pic.png")
        e5 = _private_event(text="", parts=[img2], message_id="sg-5")

        followups.start("t-sg", e3, "ev-sg-3", ((e3, "？", e3.created_at),), allow_media_fold=True)
        # Fold [Quote] 笨蛋 during prepare_core_reply gap
        self.assertIsNotNone(followups.fold("t-sg", e4, "笨蛋", attachments=(quote2,)))
        # Intermediate drain at start of on_llm_request keeps window OPEN!
        p1, all1, pa1, aa1 = followups.drain_for_request(e3, close_window=False)
        self.assertEqual([x[1] for x in p1], ["笨蛋"])
        self.assertEqual(pa1, (quote2,))
        # Late [Image] arrives DURING on_llm_request async gathers -> STILL folds!
        self.assertIsNotNone(followups.fold("t-sg", e5, "", attachments=(img2,)))
        # Final drain at END of on_llm_request closes window cleanly!
        p2, all2, pa2, aa2 = followups.drain_for_request(e3, close_window=True)
        self.assertEqual(len(p2), 1)
        self.assertEqual(pa2, (img2,))
        self.assertEqual(aa2, (quote2, img2))
        self.assertIsNone(followups.fold("t-sg", _private_event(text="太晚了"), "太晚了"))

        # Window 3: LLM_PRE_FIRST_TOKEN Soft Barge-In & Rollback-Merge!
        lifecycle = PrivateTurnLifecycle()
        req1 = NS(conversation=NS(cid="conv-1"), prompt="？")
        stop_called = {"count": 0}
        runner1 = NS(
            req=req1,
            request_stop=lambda: stop_called.__setitem__("count", stop_called["count"] + 1),
        )
        t1_ev = _private_event(text="？", message_id="barge-1")
        t1_ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"_active_provider_request": req1})
        t1_ev.set_extra("agent_runner", runner1)

        lifecycle.begin_preparing(
            t1_ev, target_key="t-sg", event_ref="ev-b1",
            entries=((t1_ev, "？", t1_ev.created_at),),
            rollback_enabled=True,
        )
        self.assertEqual(lifecycle.stage_for(t1_ev), TurnStage.PREPARING)
        lifecycle.mark_llm_pre_first_token(t1_ev)
        self.assertEqual(lifecycle.stage_for(t1_ev), TurnStage.LLM_PRE_FIRST_TOKEN)

        t2_ev = _private_event(text="笨蛋", parts=[quote, NS(type="Plain", text="笨蛋")], message_id="barge-2")
        payload = lifecycle.try_soft_rollback(t2_ev, target_key="t-sg", incoming_attachments=(quote,))
        self.assertIsNotNone(payload)
        self.assertEqual(payload.rollback_count, 1)
        self.assertEqual(payload.settle_seconds, SOFT_ROLLBACK_SETTLE_SECONDS)
        self.assertEqual(payload.aborted_stage, TurnStage.LLM_PRE_FIRST_TOKEN)
        self.assertEqual([e[1] for e in payload.entries], ["？"])
        # Turn 1 was cleanly aborted with ZERO history write (req.conversation cleared!)
        self.assertTrue(is_soft_barge_in_aborted(t1_ev))
        self.assertTrue(t1_ev.is_stopped())
        self.assertIsNone(req1.conversation)
        self.assertEqual(stop_called["count"], 1)

        # Seeded into fresh 0.8s settle debounce burst merging Turn 1 + Turn 2!
        r_merged = manager.reserve(
            "t-sg-barge", t2_ev, "笨蛋",
            attachments=(quote,),
            settle_override_seconds=payload.settle_seconds,
            rollback_count=payload.rollback_count,
            initial_entries=payload.entries,
            initial_attachments=payload.attachments,
        )
        self.assertAlmostEqual(manager._quiet_for(r_merged.pending), 0.5)  # clamped by policy.total_seconds=0.5
        self.assertEqual(r_merged.pending.rollback_count, 1)
        self.assertEqual([item[1] for item in r_merged.pending.entries], ["？", "笨蛋"])
        self.assertEqual(r_merged.pending.attachments, [quote])

    def test_max_two_soft_rollbacks_cap_and_lockout_on_delivered_or_tool_start(self):
        lifecycle = PrivateTurnLifecycle(max_rollbacks=MAX_SOFT_ROLLBACKS_PER_BURST)
        self.assertEqual(MAX_SOFT_ROLLBACKS_PER_BURST, 2)

        # Rollback 1 -> allowed (count becomes 1)
        e1 = _private_event(text="第一句", message_id="cap-1")
        lifecycle.begin_preparing(e1, target_key="t-cap", entries=((e1, "第一句", e1.created_at),))
        e2 = _private_event(text="第二句", message_id="cap-2")
        p1 = lifecycle.try_soft_rollback(e2, target_key="t-cap")
        self.assertIsNotNone(p1)
        self.assertEqual(p1.rollback_count, 1)

        # Rollback 2 -> allowed (count becomes 2)
        lifecycle.begin_preparing(
            e2, target_key="t-cap",
            entries=(*p1.entries, (e2, "第二句", e2.created_at)),
            rollback_count=p1.rollback_count,
        )
        e3 = _private_event(text="第三句", message_id="cap-3")
        p2 = lifecycle.try_soft_rollback(e3, target_key="t-cap")
        self.assertIsNotNone(p2)
        self.assertEqual(p2.rollback_count, 2)

        # Rollback 3 -> REFUSED (starvation cap reached!)
        lifecycle.begin_preparing(
            e3, target_key="t-cap",
            entries=(*p2.entries, (e3, "第三句", e3.created_at)),
            rollback_count=p2.rollback_count,
        )
        e4 = _private_event(text="第四句", message_id="cap-4")
        self.assertFalse(lifecycle.can_soft_rollback(e4, target_key="t-cap"))
        self.assertIsNone(lifecycle.try_soft_rollback(e4, target_key="t-cap"))
        lifecycle.finish(e3)

        # Lockout after tool starts
        et1 = _private_event(text="查一下日程", message_id="tool-1")
        lifecycle.begin_preparing(et1, target_key="t-tool", entries=((et1, "查一下日程", et1.created_at),))
        lifecycle.mark_llm_pre_first_token(et1)
        lifecycle.mark_tool_started(et1)
        et2 = _private_event(text="顺便问下", message_id="tool-2")
        self.assertFalse(lifecycle.can_soft_rollback(et2, target_key="t-tool"))
        self.assertIsNone(lifecycle.try_soft_rollback(et2, target_key="t-tool"))
        lifecycle.finish(et1)

        # Lockout after first token / DELIVERED
        ed1 = _private_event(text="晚上吃什么", message_id="del-1")
        lifecycle.begin_preparing(ed1, target_key="t-del", entries=((ed1, "晚上吃什么", ed1.created_at),))
        lifecycle.mark_llm_pre_first_token(ed1)
        lifecycle.mark_first_token_or_delivered(ed1)
        self.assertEqual(lifecycle.stage_for(ed1), TurnStage.DELIVERED)
        ed2 = _private_event(text="火锅吧", message_id="del-2")
        self.assertFalse(lifecycle.can_soft_rollback(ed2, target_key="t-del"))
        self.assertIsNone(lifecycle.try_soft_rollback(ed2, target_key="t-del"))
        lifecycle.finish(ed1)

    async def test_post_delivered_classify_text_followup_wires_closing_ack_and_new_topic_defer(self):
        guard = CoreReplyFollowUpGuard(active_runners_getter=lambda: {}, host_serializes_media=False)
        ev1 = _private_event(text="今晚早点睡", message_id="cd-1")
        ev_ack = _private_event(text="嗯嗯好哒", message_id="cd-2")
        ev_new = _private_event(text="对了明天天气怎么样？", message_id="cd-3")

        ev1_entered = asyncio.Event()
        ev1_release = asyncio.Event()

        async def _run_turn1():
            res1 = await guard.enter(ev1, event_ref="cd-1", channel="private")
            self.assertFalse(res1["waited"])
            ev1_entered.set()
            await ev1_release.wait()
            guard.finish_turn(ev1)

        t1 = asyncio.create_task(_run_turn1())
        await asyncio.wait_for(ev1_entered.wait(), 0.5)

        try:
            # 1. closing_ack -> should_ignore_ack=True
            laya_ack = NS(classify_questions=AsyncMock(return_value={
                "status": "ok",
                "answers": {"followup_relation": {"choice": "closing_ack", "answer_confidence": 0.92}},
            }))
            out_ack = await guard.classify_text_followup(ev_ack, active_turn_text="今晚早点睡", laya_service=laya_ack)
            self.assertTrue(out_ack["should_ignore_ack"])
            self.assertFalse(out_ack["should_defer"])

            # 2. new_topic -> should_defer=True -> enter(defer_text_behind_active=True) waits for ev1!
            laya_new = NS(classify_questions=AsyncMock(return_value={
                "status": "ok",
                "answers": {"followup_relation": {"choice": "new_topic", "answer_confidence": 0.95}},
            }))
            out_new = await guard.classify_text_followup(ev_new, active_turn_text="今晚早点睡", laya_service=laya_new)
            self.assertTrue(out_new["should_defer"])
            self.assertFalse(out_new["should_ignore_ack"])

            waiter = asyncio.create_task(
                guard.enter(ev_new, event_ref="cd-3", channel="private", defer_text_behind_active=True)
            )
            await asyncio.sleep(0.02)
            self.assertFalse(waiter.done(), "new_topic follow-up after DELIVERED must serialize behind Turn 1")
            ev1_release.set()
            await asyncio.wait_for(t1, 0.5)
            outcome_new = await asyncio.wait_for(waiter, 0.5)
            self.assertTrue(outcome_new["waited"])
            self.assertEqual(outcome_new["reason"], "prior_turn_finished")
            guard.finish_turn(ev_new)
        finally:
            ev1_release.set()
            if not t1.done():
                await asyncio.wait_for(t1, 0.5)


class Layer4PresetInferenceTests(unittest.TestCase):
    def test_preset_inference_matches_all_named_presets_and_falls_back_to_custom(self):
        for name, cfg in PRESET_CONFIGS.items():
            self.assertEqual(
                infer_preset(
                    cfg["private_debounce_min_ms"],
                    cfg["private_debounce_max_ms"],
                    cfg["private_debounce_total_ms"],
                    cfg["private_debounce_semantic_mode"],
                ),
                name,
            )
        self.assertEqual(infer_preset(1500, 4000, 8000, "off"), "custom")
        self.assertEqual(DEFAULTS["private_debounce_preset"], "balanced")
        self.assertEqual(resolve_semantic_mode(semantic_mode="laya"), "laya")


class _MainPipelineTestMixin:
    """Shared plugin/event builders for main.py end-to-end debounce & soft barge-in tests."""

    def _build_private_plugin(
        self,
        *,
        policy: Policy | None = None,
        prepare_hook=None,
        laya_service=None,
        active_runners: dict | None = None,
    ):
        from tests.test_main_no_reply import ENTRY
        from companion_v2.execution.models import TaskContext
        from companion_v2.foundation.outcome import Outcome
        from companion_v2.foundation.refs import (
            AudienceRef,
            ScopeKind,
            ScopeRef,
            SubjectKind,
            SubjectRef,
        )
        from companion_v2.identity_policy.models import (
            AuthenticatedHostPrincipal,
            ResolvedIdentity,
            RoleBinding,
        )

        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        runners_map = active_runners if active_runners is not None else {}
        plugin._core_followup_guard = CoreReplyFollowUpGuard(
            active_runners_getter=lambda: runners_map,
            host_serializes_media=False,
        )
        plugin._private_debounce = PrivateDebounce(log_enabled=False)
        if laya_service is not None:
            plugin._laya_service_for_event = lambda _ev: laya_service
        else:
            plugin._laya_service_for_event = lambda _ev: None

        target = NS(key="priv-e2e-key", target_id="priv-e2e-target")
        scope = ScopeRef(
            installation_id="inst",
            platform="onebot_qq",
            kind=ScopeKind.PRIVATE,
            native_scope_id="u-e2e",
            bot_id="bot-1",
            account_id="100",
            conversation_id="conv-e2e",
            session_id="u-e2e",
        )
        principal = AuthenticatedHostPrincipal(
            installation_id="inst",
            host_id="host",
            platform="onebot_qq",
            native_account_id="u-e2e",
        )
        subject = SubjectRef("inst", SubjectKind.HUMAN, "u-e2e")
        role = SubjectRef("inst", SubjectKind.BOT, "role-1")
        context = TaskContext(
            actor=ResolvedIdentity(
                principal=principal,
                subject=subject,
                binding_id="b-1",
                binding_revision=1,
                policy_revision=1,
            ),
            role_binding=RoleBinding(scope=scope, role=role, revision=1),
            audience=AudienceRef(scope=scope, recipients=(subject,)),
        )
        debounce_policy = policy or Policy(
            min_seconds=0.02, max_seconds=0.04, total_seconds=0.4, semantic_mode="off",
        )

        async def prepare_core_reply_context(event, _target, **_kwargs):
            return Outcome.success(NS(
                context=context,
                debounce=debounce_policy,
                text=event.message_str,
                recent_dialogue=(),
                prewarm=None,
            ))

        async def prepare_core_reply(event, _target, **kwargs):
            if callable(prepare_hook):
                await prepare_hook(event, kwargs)
            msg_id = str(getattr(event.message_obj, "message_id", "evt"))
            return Outcome.success({
                "context": context,
                "instruction": "companion persona",
                "prompt_instruction": "reply naturally",
                "stable_prompt_instruction": "stable persona",
                "target_id": target.target_id,
                "channel": "private",
                "event_id": msg_id,
                "turn_id": f"core-reply:{msg_id}",
                "text": event.message_str,
            })

        plugin.staging = NS(
            runtime=None,
            now=lambda: datetime(2026, 12, 5, 12, 0, 0, tzinfo=timezone.utc),
            claims=lambda _event: True,
            target_for_event=lambda _event: target,
            settings=NS(enabled=True),
            session=NS(
                profile=NS(target=target),
                application=None,
                core_reply_observations=NS(phase=lambda *_a, **_kw: None, submit=None),
            ),
            session_topology=NS(
                reply_enabled=AsyncMock(return_value=True),
                schedule_observe=Mock(),
            ),
            prepare_core_reply_context=AsyncMock(side_effect=prepare_core_reply_context),
            prepare_core_reply=AsyncMock(side_effect=prepare_core_reply),
            authorize_core_reply=AsyncMock(return_value=Outcome.success(True)),
        )
        plugin._record_no_reply = Mock()
        return plugin

    def _make_e2e_event(self, *, text: str, components: list | None = None, message_id: str = "e2e-1"):
        from astrbot.core.message.components import Plain
        from tests.test_core_reply_followup_guard import _stub_event

        comps = list(components) if components is not None else ([Plain(text=text)] if text else [])
        ev = _stub_event(
            text=text,
            components=comps,
            umo="onebot_qq:FriendMessage:u-e2e",
            sender_id="u-e2e",
            channel="private",
            message_id=message_id,
        )
        ev.set_extra("parsed_message_str", text)
        return ev


class MainPluginEndToEndDebounceBargeInTests(_MainPipelineTestMixin, unittest.IsolatedAsyncioTestCase):
    """End-to-end tests exercising main.py hooks across debounce, black-hole fold, pre-TTFT barge-in, and post-DELIVERED."""

    async def test_main_e2e_smoking_gun_folds_quote_during_prepare_black_hole_gap(self):
        from astrbot.core.message.components import Plain, Reply

        entered_prepare = asyncio.Event()
        release_prepare = asyncio.Event()

        async def _hook(ev, _kw):
            if getattr(ev.message_obj, "message_id", "") == "e2e-bh-1":
                entered_prepare.set()
                await release_prepare.wait()

        plugin = self._build_private_plugin(prepare_hook=_hook)
        self.addAsyncCleanup(plugin._private_debounce.close)

        ev1 = self._make_e2e_event(text="？", message_id="e2e-bh-1")
        quote = Reply(id="bot-prev-1", chain=[Plain(text="今天心情不错")])
        ev2 = self._make_e2e_event(
            text="笨蛋",
            components=[quote, Plain(text="笨蛋")],
            message_id="e2e-bh-2",
        )

        t1 = asyncio.create_task(plugin.receive_companion_message(ev1))
        await asyncio.wait_for(entered_prepare.wait(), 1.0)

        # Turn 2 arrives DURING the prepare_core_reply black-hole gap -> folds into Turn 1!
        await plugin.receive_companion_message(ev2)
        self.assertTrue(ev2.call_llm, "Follow-up [Quote] 笨蛋 during black-hole gap must fold & suppress default LLM")

        release_prepare.set()
        await asyncio.wait_for(t1, 1.0)

        self.assertFalse(ev1.call_llm)
        self.assertFalse(ev1.is_stopped())
        self.assertEqual(ev1.message_str, "？\n笨蛋")
        self.assertTrue(any(isinstance(part, Reply) for part in ev1.get_messages()))

    async def test_main_e2e_smoking_gun_pre_first_token_soft_barge_in_cancels_and_merges(self):
        from astrbot.core.message.components import Plain, Reply
        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        from tests.test_core_reply_followup_guard import _FakeRunner

        runners: dict = {}
        plugin = self._build_private_plugin(active_runners=runners)
        self.addAsyncCleanup(plugin._private_debounce.close)

        ev1 = self._make_e2e_event(text="？", message_id="e2e-bi-1")
        await plugin.receive_companion_message(ev1)

        # Enter on_llm_request -> transitions Turn 1 to LLM_PRE_FIRST_TOKEN with active request + runner
        req1 = NS(
            prompt="？",
            system_prompt="",
            contexts=[],
            conversation=NS(cid="conv-e2e"),
            image_urls=[],
            extra_user_content_parts=[],
        )
        runner1 = _FakeRunner(ev1)
        runners["run-bi-1"] = runner1
        state1 = ev1.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        state1["agent_runner"] = runner1
        await plugin.prepare_companion_core_request(ev1, req1)
        stage1 = plugin._private_turn_lifecycle().stage_for(ev1)
        self.assertEqual(getattr(stage1, "value", stage1), TurnStage.LLM_PRE_FIRST_TOKEN.value)

        # Now [Quote] 笨蛋 arrives BEFORE first token / bubble!
        quote = Reply(id="bot-prev-2", chain=[Plain(text="晚上想吃啥")])
        ev2 = self._make_e2e_event(
            text="笨蛋",
            components=[quote, Plain(text="笨蛋")],
            message_id="e2e-bi-2",
        )
        # Patch runner abort onto the fake runner via active runners lookup
        ev1.set_extra("agent_runner", runner1)
        await plugin.receive_companion_message(ev2)

        # Turn 1 must be cleanly aborted with zero history write!
        self.assertTrue(is_soft_barge_in_aborted(ev1))
        self.assertTrue(ev1.is_stopped())
        self.assertIsNone(req1.conversation, "Aborted pre-TTFT turn must not write to conversation history")
        self.assertTrue(runner1._is_stop_requested())

        # Turn 2 must emerge as ONE unified merged turn carrying both "？" and [Quote] 笨蛋!
        self.assertFalse(ev2.is_stopped())
        self.assertEqual(ev2.message_str, "？\n笨蛋")
        self.assertTrue(any(isinstance(part, Reply) for part in ev2.get_messages()))

    async def test_main_e2e_post_delivered_closing_ack_suppressed_and_new_topic_deferred(self):
        laya_mock = NS(classify_questions=AsyncMock())
        plugin = self._build_private_plugin(laya_service=laya_mock)
        self.addAsyncCleanup(plugin._private_debounce.close)

        ev1 = self._make_e2e_event(text="今晚早点睡", message_id="e2e-del-1")
        ev1_ready = asyncio.Event()
        ev1_done = asyncio.Event()

        async def _turn1_task():
            await plugin.receive_companion_message(ev1)
            # Mark DELIVERED (first bubble sent) and close the pre-LLM fold window
            plugin._private_reply_followups().finish_event(ev1, reason="delivered")
            plugin._private_turn_lifecycle().mark_delivered(ev1)
            ev1_ready.set()
            await ev1_done.wait()
            plugin._core_reply_followup_guard().finish_turn(ev1)
            plugin._private_turn_lifecycle().finish(ev1)

        t1 = asyncio.create_task(_turn1_task())
        await asyncio.wait_for(ev1_ready.wait(), 1.0)

        try:
            # 1. closing_ack -> suppressed cleanly without entering LLM!
            laya_mock.classify_questions.return_value = {
                "status": "ok",
                "answers": {"followup_relation": {"choice": "closing_ack", "answer_confidence": 0.94}},
            }
            ev_ack = self._make_e2e_event(text="嗯嗯晚安", message_id="e2e-del-ack")
            await plugin.receive_companion_message(ev_ack)
            self.assertTrue(ev_ack.call_llm, "Post-DELIVERED closing_ack must be silently suppressed (call_llm=True)")

            # 2. new_topic -> deferred behind active Turn 1!
            laya_mock.classify_questions.return_value = {
                "status": "ok",
                "answers": {"followup_relation": {"choice": "new_topic", "answer_confidence": 0.95}},
            }
            ev_new = self._make_e2e_event(text="对了明天天气怎么样？", message_id="e2e-del-new")
            t_new = asyncio.create_task(plugin.receive_companion_message(ev_new))
            await asyncio.sleep(0.08)
            self.assertFalse(t_new.done(), "Post-DELIVERED new_topic must wait for Turn 1 to finish")
            ev1_done.set()
            await asyncio.wait_for(t1, 1.0)
            await asyncio.wait_for(t_new, 1.0)
            self.assertFalse(ev_new.call_llm)
            self.assertFalse(ev_new.is_stopped())
        finally:
            ev1_done.set()
            if not t1.done():
                await asyncio.wait_for(t1, 1.0)


class RealControllerPrewarmTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    """Integration test exercising prewarm_core_reply_static through a real AstrBotMultiController."""

    async def test_real_multi_controller_exposes_prewarm_and_produces_valid_bundle(self):
        from dataclasses import fields as dataclass_fields
        from astrbot_host.controller import AstrBotStagingController
        from tests.multi_host_support import multi_config

        self.assertTrue(callable(getattr(AstrBotStagingController, "prewarm_core_reply_static", None)))
        self.assertNotIn("recent_dialogue", {f.name for f in dataclass_fields(SpeculativePrewarmBundle)})

        self.controller = self.make_controller(multi_config(delivery_mode="onebot_private"))
        await self.start_host()
        self.assertTrue(callable(getattr(self.controller, "prewarm_core_reply_static", None)))

        target = self.controller.settings.target("first")
        event = self.event("first", identifier="pw-real-1", text="今天晚上吃什么呀")
        ctx_outcome = await self.controller.prepare_core_reply_context(event, target)
        self.assertIsNone(ctx_outcome.failure, ctx_outcome.failure)
        plan = ctx_outcome.unwrap()

        with patch("companion_v2.conversation.native_history.dialogue", return_value=[
            {"speaker": "user", "text": "刚才我们谈到晚饭。"},
        ]) as dialogue:
            application = self.controller.session.application
            recent = read_recent_private_dialogue(application, plan.context, at=NOW)
            self.assertEqual(recent, ({"speaker": "user", "text": "刚才我们谈到晚饭。"},))
            self.assertEqual(dialogue.call_args.args, (application.messages, plan.context, NOW))

        with patch(
            "astrbot_host.private_debounce_prewarm.read_recent_private_dialogue"
        ) as read_recent_mock, patch("astrbot_host.image_access.ensure_image_access_async") as image_access:
            bundle = await self.controller.prewarm_core_reply_static(plan)
        self.assertIsInstance(bundle, SpeculativePrewarmBundle)
        self.assertTrue(bundle.is_valid_for(plan.context.key))
        read_recent_mock.assert_not_called()
        image_access.assert_not_called()

        # Verify build_core_reply_prompt reuses the real controller prewarm bundle with identical system_hash.
        cold = build_core_reply_prompt(
            self.controller.session.application,
            plan.context,
            plan.captured,
            at=self.controller.now(),
        )
        warm = build_core_reply_prompt(
            self.controller.session.application,
            plan.context,
            plan.captured,
            at=self.controller.now(),
            prewarm=bundle,
        )
        self.assertTrue(cold.stable_instruction)
        self.assertEqual(cold.stable_instruction, warm.stable_instruction)
        self.assertEqual(cold.instruction, warm.instruction)
        self.assertEqual(
            hashlib.sha256(cold.stable_instruction.encode("utf-8")).hexdigest(),
            hashlib.sha256(warm.stable_instruction.encode("utf-8")).hexdigest(),
        )


class AdaptiveDebounceHardeningRegressionTests(_MainPipelineTestMixin, unittest.IsolatedAsyncioTestCase):
    """Regression coverage for concurrent soft-barge-in isolation, prewarm cleanup,
    stream/turn-gate guards, bypass merges, request ordering, and timing edge cases."""

    async def test_concurrent_soft_barge_in_turn1_exit_never_destroys_turn2_window_or_turn3(self):
        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        from tests.test_core_reply_followup_guard import _FakeRunner

        runners: dict = {}
        plugin = self._build_private_plugin(active_runners=runners)
        self.addAsyncCleanup(plugin._private_debounce.close)

        ev1 = self._make_e2e_event(text="第一句", message_id="conc-1")
        await plugin.receive_companion_message(ev1)
        req1 = NS(
            prompt="第一句",
            system_prompt="",
            contexts=[],
            conversation=NS(cid="conv-conc"),
            image_urls=[],
            extra_user_content_parts=[],
        )
        runner1 = _FakeRunner(ev1)
        ev1.set_extra("agent_runner", runner1)
        ev1.get_extra(CORE_REPLY_CONTEXT_EXTRA)["agent_runner"] = runner1
        await plugin.prepare_companion_core_request(ev1, req1)

        # Turn 2 triggers soft barge-in rollback and opens a NEW follow-up window W2!
        ev2 = self._make_e2e_event(text="第二句", message_id="conc-2")
        await plugin.receive_companion_message(ev2)
        self.assertTrue(is_soft_barge_in_aborted(ev1))
        w2 = plugin._private_reply_followups().active_for("priv-e2e-target")
        self.assertIsNotNone(w2)
        self.assertIs(w2.event, ev2)

        # Turn 3 arrives and folds into Turn 2's window W2!
        ev3 = self._make_e2e_event(text="第三句补充", message_id="conc-3")
        await plugin.receive_companion_message(ev3)
        self.assertTrue(ev3.call_llm)

        # Now aborted Turn 1 asynchronously finishes on_agent_done + after_message_sent!
        await plugin.observe_companion_core_agent_done(ev1, runner1.run_context, NS(role="assistant"))
        await plugin.observe_companion_core_reply_sent(ev1)

        # Turn 2's window W2 MUST remain alive and drain Turn 3 completely!
        self.assertIs(plugin._private_reply_followups().active_for("priv-e2e-target"), w2)
        req2 = NS(
            prompt="第一句\n第二句",
            system_prompt="",
            contexts=[],
            conversation=NS(cid="conv-conc"),
            image_urls=[],
            extra_user_content_parts=[],
        )
        await plugin.prepare_companion_core_request(ev2, req2)
        self.assertIn("第三句补充", req2.prompt)

    async def test_harvest_prewarm_propagates_outer_cancellation_and_close_reclaims_tasks(self):
        started = asyncio.Event()
        never_done = asyncio.Event()
        policy = Policy(min_seconds=0.01, max_seconds=0.02, total_seconds=0.2, semantic_mode="off")
        manager = PrivateDebounce(log_enabled=False)

        async def slow_prewarm():
            started.set()
            await never_done.wait()
            return SpeculativePrewarmBundle(context_key="ctx", created_monotonic=0.0, elapsed_ms=1)

        ev = object()
        res = manager.reserve("pw-cancel", ev, "你好")
        status = await manager.configure(res, ev, policy, prewarm_starter=slow_prewarm)
        self.assertEqual(status, "active")
        await asyncio.wait_for(started.wait(), 1.0)
        # Detach from _pending via finish(), leaving prewarm_task in flight.
        entries = await manager.finish(res, ev)
        self.assertEqual(len(entries), 1)
        prewarm_task = res.pending.prewarm_task
        self.assertIsNotNone(prewarm_task)
        self.assertFalse(prewarm_task.done())

        # Cancelling the outer caller awaiting harvest_prewarm MUST propagate CancelledError!
        harvester = asyncio.create_task(manager.harvest_prewarm(res, timeout=5.0))
        await asyncio.sleep(0.01)
        harvester.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await harvester

        # Calling close() MUST cancel and reclaim detached prewarm tasks cleanly!
        await manager.close()
        self.assertTrue(prewarm_task.done())
        self.assertTrue(prewarm_task.cancelled())
        self.assertEqual(len(manager._active_prewarm_tasks), 0)

    async def test_unmanaged_native_stream_blocks_all_chunks_on_soft_barge_in(self):
        from astrbot_host.core_reply import (
            CORE_REPLY_CONTEXT_EXTRA,
            prepare_core_reply_event,
        )
        from astrbot_host.private_turn_lifecycle import _mark_event_soft_aborted

        received_chunks: list = []
        chunk_gate = asyncio.Event()

        async def orig_send_streaming(generator, *args, **kwargs):
            async for item in generator:
                received_chunks.append(item)
            return True

        extras: dict = {}
        ev = NS(
            message_str="第一句",
            unified_msg_origin="telegram:FriendMessage:u-1",
            get_platform_name=lambda: "telegram",
            get_extra=lambda k, d=None: extras.get(k, d),
            set_extra=lambda k, v: extras.__setitem__(k, v),
            send=AsyncMock(return_value=True),
            send_streaming=orig_send_streaming,
            get_result=lambda: None,
            set_result=lambda _r: None,
            stop_event=Mock(),
        )
        req = NS(conversation=NS(cid="conv-tg"))
        prepared = {"event_ref": "ev-tg-1", "channel": "private", "context": NS(key="ctx-tg")}
        prepare_core_reply_event(
            ev,
            prepared,
            owner=object(),
            authorize=AsyncMock(return_value=Outcome.success(True)),
            on_denied=Mock(),
            on_sent=Mock(),
        )
        state = ev.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        state["delivery_guard_active"] = True
        state["_active_provider_request"] = req

        async def llm_stream():
            await chunk_gate.wait()
            yield NS(chain=[NS(type="Plain", text="不该发出的旧回复")], get_plain_text=lambda: "不该发出的旧回复")

        streaming_task = asyncio.create_task(ev.send_streaming(llm_stream()))
        await asyncio.sleep(0.01)

        # Trigger soft barge-in BEFORE first token arrives!
        _mark_event_soft_aborted(ev)
        chunk_gate.set()
        await asyncio.wait_for(streaming_task, 1.0)

        self.assertEqual(received_chunks, [], "Unmanaged native stream must yield 0 chunks after soft barge-in")
        self.assertEqual(state["send_attempts"], 0)
        self.assertIsNone(req.conversation, "Aborted stream must suppress Turn 1 conversation history")

    async def test_turn_gate_drops_withheld_draft_on_soft_barge_in(self):
        from astrbot_host.core_reply_turn_gate import (
            CORE_TURN_GATE_EXTRA,
            _draft_agent_responses,
            _is_turn_discarded,
            _send_draft,
            close_core_reply_turn,
        )
        from astrbot_host.private_turn_lifecycle import _mark_event_soft_aborted

        extras: dict = {CORE_REPLY_CONTEXT_EXTRA: {}}
        ev = NS(
            get_extra=lambda k, d=None: extras.get(k, d),
            set_extra=lambda k, v: extras.__setitem__(k, v),
            send=AsyncMock(return_value=True),
        )
        _mark_event_soft_aborted(ev)
        self.assertTrue(_is_turn_discarded(ev))

        gate = {
            "event": ev,
            "runner": NS(streaming=False, done=lambda: True, was_aborted=lambda: True),
            "draft": {"text": "不应吐出的工具轮草稿", "chain": None, "fragments": []},
            "methods": {},
            "withheld_rounds": [],
            "rounds_with_tools": 1,
            "emitted": False,
            "released": 0,
            "restored": False,
            "closed": False,
            "had_tools": True,
        }
        extras[CORE_TURN_GATE_EXTRA] = gate

        self.assertEqual(_draft_agent_responses(gate, "aborted"), [])
        self.assertIsNone(gate["draft"])

        gate["draft"] = {"text": "残稿2", "chain": None, "fragments": []}
        self.assertFalse(await _send_draft(gate, "step_error"))
        ev.send.assert_not_awaited()
        self.assertIsNone(gate["draft"])

        gate["draft"] = {"text": "残稿3", "chain": None, "fragments": []}
        await close_core_reply_turn(ev, NS(role="assistant", completion_text="", result_chain=None), release=True)
        ev.send.assert_not_awaited()
        self.assertIsNone(gate["draft"])

    async def test_try_soft_rollback_cancels_owner_task_and_prepare_cancel_clears_windows(self):
        lifecycle = PrivateTurnLifecycle()
        session_lock = asyncio.Lock()
        lock_acquired = asyncio.Event()
        lock_released = asyncio.Event()
        ev1 = _private_event(text="第一句", message_id="own-1")
        ev2 = _private_event(text="第二句", message_id="own-2")

        async def turn1_worker():
            async with session_lock:
                lifecycle.begin_preparing(ev1, target_key="t-own", event_ref="ev-own-1", entries=((ev1, "第一句", None),))
                lifecycle.mark_llm_pre_first_token(ev1)
                lock_acquired.set()
                try:
                    await asyncio.sleep(10.0)
                finally:
                    lock_released.set()

        t1 = asyncio.create_task(turn1_worker())
        await asyncio.wait_for(lock_acquired.wait(), 1.0)
        self.assertTrue(session_lock.locked())

        payload = lifecycle.try_soft_rollback(ev2, target_key="t-own")
        self.assertIsNotNone(payload)
        await asyncio.wait_for(lock_released.wait(), 0.2)
        with self.assertRaises(asyncio.CancelledError):
            await t1
        self.assertFalse(session_lock.locked(), "Cancelled owner_task must release session_lock immediately")

        # CancelledError inside prepare_core_reply must clean up BOTH PrivateReplyFollowUps and PrivateTurnLifecycle.
        entered = asyncio.Event()

        async def cancel_inside_prepare(_ev, _kwargs):
            entered.set()
            await asyncio.sleep(10.0)

        plugin = self._build_private_plugin(prepare_hook=cancel_inside_prepare)
        self.addAsyncCleanup(plugin._private_debounce.close)
        ev_c = self._make_e2e_event(text="准备期被取消", message_id="prep-cancel-1")
        task = asyncio.create_task(plugin.receive_companion_message(ev_c))
        await asyncio.wait_for(entered.wait(), 1.0)
        self.assertIsNotNone(plugin._private_reply_followups().active_for("priv-e2e-target"))
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertIsNone(plugin._private_reply_followups().active_for("priv-e2e-target"))
        self.assertIsNone(plugin._private_turn_lifecycle().active_for(ev_c, target_key="priv-e2e-target"))

    async def test_soft_barge_in_bypass_paths_merge_turn1_text_and_attachments(self):
        from astrbot.core.message.components import Image, Plain

        for case_name, bypass_policy in (
            ("policy_none", None),
            ("policy_disabled", Policy(enabled=False)),
        ):
            with self.subTest(case=case_name):
                plugin = self._build_private_plugin()
                self.addAsyncCleanup(plugin._private_debounce.close)

                img = Image(file="/tmp/turn1-pic.jpg", url="https://example.test/turn1-pic.jpg")
                ev1 = self._make_e2e_event(
                    text="看这张图",
                    components=[img, Plain(text="看这张图")],
                    message_id=f"bp-1-{case_name}",
                )
                await plugin.receive_companion_message(ev1)
                req1 = NS(prompt="看这张图", system_prompt="", contexts=[], conversation=NS(cid="c1"),
                          image_urls=[], extra_user_content_parts=[])
                await plugin.prepare_companion_core_request(ev1, req1)

                # Switch context lookup to trigger status=="bypass" on Turn 2!
                if bypass_policy is None:
                    plugin.staging.prepare_core_reply_context = AsyncMock(side_effect=RuntimeError("transient"))
                else:
                    orig_ctx = plugin.staging.prepare_core_reply_context

                    async def disabled_ctx(event, target, **kwargs):
                        res = await orig_ctx(event, target, **kwargs)
                        plan = res.unwrap()
                        plan.debounce = bypass_policy
                        return Outcome.success(plan)

                    plugin.staging.prepare_core_reply_context = AsyncMock(side_effect=disabled_ctx)

                ev2 = self._make_e2e_event(text="我补充一句说明", message_id=f"bp-2-{case_name}")
                await plugin.receive_companion_message(ev2)

                self.assertTrue(is_soft_barge_in_aborted(ev1))
                self.assertFalse(ev2.is_stopped())
                self.assertEqual(ev2.message_str, "看这张图\n我补充一句说明")
                self.assertTrue(any(isinstance(part, Image) for part in ev2.get_messages()))

    async def test_on_llm_request_drains_followups_before_forward_injection_for_arrival_and_recall(self):
        from astrbot_host.core_reply_forwards import (
            FORWARD_REQUEST_BLOCK_PREFIX,
            PARSED_FORWARDS_EXTRA,
            set_parsed_forwards,
        )

        # Case 1: Forward card arrives DURING on_llm_request async preparation -> MUST be injected once!
        plugin = self._build_private_plugin()
        self.addAsyncCleanup(plugin._private_debounce.close)

        ev1 = self._make_e2e_event(text="帮你看一下", message_id="fwd-ord-1")
        await plugin.receive_companion_message(ev1)

        fwd_ev = self._make_e2e_event(text="", message_id="fwd-ord-2")
        set_parsed_forwards(fwd_ev, {
            "version": 1,
            "cards": [{
                "forward_id": "f-arrived",
                "message_id": "fwd-ord-2",
                "node_count": 1,
                "summary_text": "[合并转发聊天记录 · 共1条]\n群友A: 周末去爬山",
                "image_urls": [],
            }],
            "combined_text": "[合并转发聊天记录 · 共1条]\n群友A: 周末去爬山",
            "image_urls": [],
        })

        orig_auth = plugin.staging.authorize_core_reply

        async def auth_with_late_forward(event, target, prepared):
            res = await orig_auth(event, target, prepared)
            # Simulate a merged forward folding while on_llm_request is awaiting async I/O!
            plugin._private_reply_followups().fold(
                "priv-e2e-target", fwd_ev, "", allow_empty=True,
            )
            return res

        plugin.staging.authorize_core_reply = AsyncMock(side_effect=auth_with_late_forward)
        req = NS(
            prompt="帮你看一下",
            system_prompt="",
            contexts=[],
            conversation=NS(cid="c-fwd"),
            image_urls=[],
            extra_user_content_parts=[],
        )
        await plugin.prepare_companion_core_request(ev1, req)
        fwd_parts = [
            p for p in req.extra_user_content_parts
            if str(getattr(p, "text", "") or "").startswith(FORWARD_REQUEST_BLOCK_PREFIX)
        ]
        self.assertEqual(len(fwd_parts), 1, "Late-arriving merged forward must be injected exactly once")
        self.assertIn("周末去爬山", fwd_parts[0].text)

        # Case 2: Forward card is recalled DURING on_llm_request async preparation -> MUST NOT be injected!
        plugin2 = self._build_private_plugin()
        self.addAsyncCleanup(plugin2._private_debounce.close)
        recalled_ids: set[str] = set()
        plugin2._is_event_id_recalled_silenced = lambda _prep, eid: eid in recalled_ids

        ev_text = self._make_e2e_event(text="发错了一条", message_id="fwd-rec-1")
        await plugin2.receive_companion_message(ev_text)
        ev_fwd = self._make_e2e_event(text="", message_id="fwd-rec-2")
        set_parsed_forwards(ev_fwd, {
            "version": 1,
            "cards": [{
                "forward_id": "f-recalled",
                "message_id": "fwd-rec-2",
                "node_count": 1,
                "summary_text": "[合并转发聊天记录 · 共1条]\n隐私记录",
                "image_urls": [],
            }],
            "combined_text": "[合并转发聊天记录 · 共1条]\n隐私记录",
            "image_urls": [],
        })
        plugin2._private_reply_followups().fold("priv-e2e-target", ev_fwd, "", allow_empty=True)

        orig_auth2 = plugin2.staging.authorize_core_reply

        async def auth_with_recall(event, target, prepared):
            res = await orig_auth2(event, target, prepared)
            recalled_ids.add("fwd-rec-2")
            return res

        plugin2.staging.authorize_core_reply = AsyncMock(side_effect=auth_with_recall)
        req2 = NS(
            prompt="发错了一条",
            system_prompt="",
            contexts=[],
            conversation=NS(cid="c-fwd2"),
            image_urls=[],
            extra_user_content_parts=[],
        )
        await plugin2.prepare_companion_core_request(ev_text, req2)
        fwd_parts2 = [
            p for p in req2.extra_user_content_parts
            if str(getattr(p, "text", "") or "").startswith(FORWARD_REQUEST_BLOCK_PREFIX)
        ]
        self.assertEqual(fwd_parts2, [], "Recalled forward during prep must not be injected into request")
        self.assertIsNone(ev_text.get_extra(PARSED_FORWARDS_EXTRA))

    async def test_settle_override_respects_deferral_and_cancelled_semantic_refunds_quota_and_long_tilde(self):
        from astrbot_host.private_debounce import MAX_SEMANTIC_JUDGMENTS_PER_TURN

        # 1. settle_override_seconds (0.8s) must NOT short-circuit semantic deferral hold!
        policy = Policy()  # min=1.2, max=3.0, total=10.0
        self.assertGreaterEqual(
            quiet_seconds("等一下我找张图", policy, settle_override_seconds=0.8, debounce_hold=True),
            6.0,
        )
        self.assertAlmostEqual(
            quiet_seconds("顺便帮我查下天气", policy, settle_override_seconds=0.8),
            0.8,
            places=2,
        )

        # 2. Long complete sentence (>15 chars) ending in "~" / "～" must NOT wait max_seconds (3.0s)!
        long_tilde = "今晚有点睡不着，用个简单的小清单给我推荐两首适合深夜听的钢琴曲吧，顺便加粗一下曲名，多聊两句为什么适合晚上听~"
        self.assertEqual(classify_turn_signal(long_tilde), "clear_complete")
        self.assertAlmostEqual(quiet_seconds(long_tilde, policy), policy.min_seconds, places=2)
        self.assertEqual(fast_path_complete_reason(long_tilde, 5.0), "long_complete")

        # Short tilde, bare repeated tilde, or hard incomplete before tilde stay short_ambiguous.
        for ambiguous in ("在吗~", "在干嘛～", "~~~~~~~~~~~~~~~~~~~~", "刚才说到一半，~"):
            with self.subTest(text=ambiguous):
                self.assertEqual(classify_turn_signal(ambiguous), "short_ambiguous")
                self.assertAlmostEqual(quiet_seconds(ambiguous, policy), policy.max_seconds, places=2)
                self.assertIsNone(fast_path_complete_reason(ambiguous, 5.0))

        # 3. Cancelled parallel Laya tasks must NOT burn MAX_SEMANTIC_JUDGMENTS_PER_TURN=3 quota!
        completed_texts: list[str] = []
        started_events: list[asyncio.Event] = []

        class SlowFakeLaya:
            def __init__(self):
                self.store = NS(raw=lambda: {"enabled": True, "timeout_seconds": 6})

            async def classify_turn_completeness(self, facts, *, timeout_seconds=None):
                ev = asyncio.Event()
                ev.set()
                started_events.append(ev)
                await asyncio.sleep(0.08)
                completed_texts.append(facts["user_text"])
                return {"status": "ok", "turn_state": "complete"}

        laya = LayaTurnCompleteness(lambda _ctx: SlowFakeLaya(), wait_seconds=1.0, max_timeout=2.0)
        fast_policy = Policy(min_seconds=0.05, max_seconds=0.06, total_seconds=2.0, semantic_mode="laya")
        manager = PrivateDebounce(fast_policy, laya_semantic=laya, log_enabled=False)
        self.addAsyncCleanup(manager.close)

        # Send 4 bubbles rapidly: first 3 are cancelled mid-flight; 4th pauses and MUST be judged by Laya!
        events = [object() for _ in range(MAX_SEMANTIC_JUDGMENTS_PER_TURN + 1)]
        res = manager.reserve("refund-target", events[0], "第0句半截")
        for idx in range(1, len(events)):
            waiter = asyncio.create_task(manager.wait_for_quiet(res, events[idx - 1]))
            await asyncio.sleep(0.015)
            res = manager.reserve("refund-target", events[idx], f"第{idx}句半截")
            self.assertEqual(await asyncio.wait_for(waiter, 1.0), "superseded")
        self.assertEqual(await asyncio.wait_for(manager.wait_for_quiet(res, events[-1]), 1.0), "ready")
        self.assertEqual(len(completed_texts), 1, "4th bubble must still complete Laya judgment after 3 cancellations")
        self.assertIn("第3句半截", completed_texts[0])


if __name__ == "__main__":
    unittest.main()
