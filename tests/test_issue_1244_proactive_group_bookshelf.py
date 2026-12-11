"""Regression tests for Issue #1244:
1. Proactive final-review merges all already-sent segments of the trigger turn
   and pre-send reply cursor guard invalidates stale proactive drafts when a
   newer foreground normal reply segment arrives.
2. Group delayed @other (10s window) cancels un-sent non-mentioned candidate
   replies, and temporary group mute works with ZERO hardcoded wordlists via
   structured tool / slash command / host API.
3. Private-chat bookshelf tools (`life.bookshelf.list` and
   `life.bookshelf.read_next`) inspect real books/progress and start reading
   the next unread segment cleanly.
"""

from __future__ import annotations

import ast
import asyncio
from dataclasses import replace
from datetime import timedelta
import json
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from companion_v2.conversation.flow import ConversationPolicy
from companion_v2.conversation.native_observations import NativeConversationObservations
from companion_v2.conversation.segmentation import SegmentationPolicy
from companion_v2.execution.models import TaskContext, TaskError, digest, encode, require
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import (
    AudienceRef,
    RoleOwnerRef,
    ScopeKind,
    ScopeRef,
    SourceRef,
    SubjectKind,
    SubjectRef,
    VersionRef,
)
from companion_v2.identity_policy.group_audience import group_audience
from companion_v2.identity_policy.personas import ConversationRoute
from companion_v2.proactive import persona_judge
from companion_v2.proactive.prompts import PROACTIVE_SHARED_SYSTEM_INSTRUCTION
from companion_v2.role_work.life.configuration import GROUP as LIFE_GROUP, target_for as life_target_for
from companion_v2.role_work.life.management import RoleLifeManagement
from companion_v2.role_work.models import RoleActivityState as State, RoleReadingReceipt
from companion_v2.sources.models import SourceRecord
from tests.test_host_application import HostFixture
from tests.test_management_access import NOW, SCOPE
from tests.test_proactive_appointments_and_judge import JudgeFixture
from tests.test_role_tool_loop import answered

from astrbot_host.core_reply_bookshelf import (
    BOOKSHELF_LIST_ACTION,
    BOOKSHELF_READ_NEXT_ACTION,
    execute_bookshelf_list,
    execute_bookshelf_read_next,
)
from astrbot_host.core_reply_group_guards import (
    GroupDelayedAtOtherTracker,
    GroupTemporaryMuteRegistry,
    group_mute_key,
    group_mute_registry_for,
    is_delayed_at_other_cancelled,
    is_standalone_at_other_message,
    parse_group_mute_command,
)

try:
    from tests import test_astrbot_staging_host as _host_import  # noqa: F401
    from astrbot.core.agent.message import Message, ToolCall
    from astrbot.core.provider.entities import ProviderRequest
    from astrbot_host.core_reply import (
        CORE_REPLY_CONTEXT_EXTRA,
        cancel_unsent_core_reply_event,
        is_core_reply_turn_discarded,
        prepare_core_reply_event,
    )
    from astrbot_host.core_reply_tools import (
        GROUP_MUTE_ACTION,
        close_core_reply_tools,
        group_tool_manifest,
        inject_core_reply_tools,
        native_tool_name,
    )
    from tests.astrbot_test_compat import import_call_local_llm_tool
    from tests.test_astrbot_core_reply import FakeEvent

    call_local_llm_tool = import_call_local_llm_tool()
    HAS_ASTRBOT_SDK = True
except Exception:  # pragma: no cover - pure Python fallback
    HAS_ASTRBOT_SDK = False
    call_local_llm_tool = None


ROOT = Path(__file__).resolve().parents[1]


class _At:
    def __init__(self, qq: str) -> None:
        self.qq = qq


class _AtAll:
    pass


class _Plain:
    def __init__(self, text: str) -> None:
        self.text = text


class _Reply:
    def __init__(self, msg_id: str) -> None:
        self.id = msg_id


class _Image:
    def __init__(self, file: str) -> None:
        self.file = file


At = type("At", (_At,), {})
AtAll = type("AtAll", (_AtAll,), {})
Plain = type("Plain", (_Plain,), {})
Reply = type("Reply", (_Reply,), {})
Image = type("Image", (_Image,), {})


class _MiniEvent:
    def __init__(
        self,
        *,
        components=(),
        sender_id: str = "10001",
        group_id: str = "888001",
        self_id: str = "90001",
        platform_id: str = "aiocqhttp",
        message_str: str = "",
    ) -> None:
        self._extras: dict = {}
        self.message_str = message_str
        self._sender_id = sender_id
        self._group_id = group_id
        self._self_id = self_id
        self._platform_id = platform_id
        self.platform_meta = NS(id=platform_id, name=platform_id)
        self.message_obj = NS(
            message=list(components),
            self_id=self_id,
            group_id=group_id,
            sender=NS(user_id=sender_id),
        )

    def get_extra(self, key, default=None):
        return self._extras.get(key, default)

    def set_extra(self, key, value):
        self._extras[key] = value

    def get_sender_id(self):
        return self._sender_id

    def get_group_id(self):
        return self._group_id

    def get_self_id(self):
        return self._self_id

    def get_platform_id(self):
        return self._platform_id


class ProactiveFinalReviewAndCursorGuardTests(JudgeFixture, unittest.IsolatedAsyncioTestCase):
    async def _setup_host(self, *, split_lines: bool = False, **proactive_settings):
        host_kwargs = {"policy": ConversationPolicy(0, 0, 180, 0)}
        if split_lines:
            host_kwargs["split"] = lambda text: tuple(text.splitlines(keepends=True)) or (text,)
        host = await self.start(self.host(**host_kwargs))
        app = host.application
        self.settings(
            app,
            {
                "enabled": True,
                "automatic_enabled": True,
                "interval_seconds": 60,
                "idle_seconds": 60,
                "max_contacts_24h": 5,
                "enable_llm_proactive_persona_judge": True,
                **{purpose + ".enabled": False for purpose in ("affection", "care", "play", "repair", "invitation")},
                **proactive_settings,
            },
        ).unwrap()
        return host, app

    async def test_latest_reply_turn_and_judge_merge_multi_segment_v2_batch(self):
        host, app = await self._setup_host(split_lines=True)

        async def _behavior(envelope):
            from companion_v2.conversation.foreground import BackgroundPromptTrigger
            if isinstance(envelope.original.event, BackgroundPromptTrigger):
                return answered(json.dumps({"decision": "send", "text": "晚饭吃好了吗？"}))
            return answered("我先把这件事记下来。\n等会儿晚饭后我再提醒你一次。")

        self.model_behavior = _behavior
        batch = host.receive(self.event("user-split", text="帮我记着晚饭后的安排")).unwrap()
        await self.done(app, batch)

        context = self.context(app, batch)
        merged = app.background_history.latest_reply_turn(context, self.clock.now(), within_minutes=60)
        self.assertIsNotNone(merged)
        self.assertEqual(merged["segment_count"], 2)
        self.assertIn("我先把这件事记下来", merged["text"])
        self.assertIn("等会儿晚饭后我再提醒你一次", merged["text"])
        self.assertEqual(len(merged["segments"]), 2)

        # Advance past idle window and run proactive compose + judge.
        self.advance(app, 90)
        record = await self.judged(app)
        self.assertEqual(record["decision"], "send")

        self.assertEqual(len(self.judge_calls), 1)
        judge_req = self.judge_calls[0].original
        self.assertEqual(judge_req.instruction, PROACTIVE_SHARED_SYSTEM_INSTRUCTION)
        self.assertIn(persona_judge.MERGED_REPLY_TURN_INSTRUCTION, judge_req.user_instruction)

        reply_mats = [
            json.loads(m.payload)
            for m in judge_req.context.materials
            if m.owner == "delivery.history" and m.purpose in ("last_confirmed_reply", "confirmed_reply_context")
        ]
        self.assertEqual(len(reply_mats), 1)
        self.assertEqual(reply_mats[0]["segment_count"], 2)
        self.assertIn("我先把这件事记下来", reply_mats[0]["text"])
        self.assertIn("等会儿晚饭后我再提醒你一次", reply_mats[0]["text"])

    async def test_native_turn_segments_merge_and_cursor_advances(self):
        host, app = await self._setup_host(split_lines=False)
        batch = host.receive(self.event("user-native-seed", text="你好呀")).unwrap()
        await self.done(app, batch)
        context = self.context(app, batch)

        self.clock.advance(timedelta(seconds=5))
        t1 = self.clock.now()
        observations = NativeConversationObservations(app.messages)
        ref1 = observations.capture_output(
            context,
            turn_id="native-turn-1",
            event_id="native-ev-1",
            text="第一段普通回复内容",
            at=t1,
            state="send_returned",
        )
        cursor_after_1 = app.background_history.latest_reply_cursor(context, t1)
        self.assertIsNotNone(cursor_after_1)
        self.assertEqual(cursor_after_1["kind"], "native_reply")
        self.assertEqual(cursor_after_1["latest_id"], ref1.source_id)
        self.assertEqual(cursor_after_1["segment_count"], 1)

        self.clock.advance(timedelta(seconds=2))
        t2 = self.clock.now()
        ref2 = observations.capture_output(
            context,
            turn_id="native-turn-1",
            event_id="native-ev-2",
            text="第二段普通回复补充",
            at=t2,
            state="send_returned",
        )
        cursor_after_2 = app.background_history.latest_reply_cursor(context, t2)
        self.assertNotEqual(cursor_after_1, cursor_after_2)
        self.assertEqual(cursor_after_2["latest_id"], ref2.source_id)
        self.assertEqual(cursor_after_2["segment_count"], 2)

        # Even starting from segment 1's reference, latest_reply_turn merges both segments.
        obs1_row = app.runtime.read_one(
            "SELECT * FROM conversation_native_observations WHERE observation_id = ?",
            (ref1.source_id,),
        )
        merged = app.background_history.latest_reply_turn(
            context,
            t2,
            reference={
                "kind": "native_reply",
                "observation_id": obs1_row["observation_id"],
                "content_hash": obs1_row["content_hash"],
                "observed_at": obs1_row["observed_at"],
            },
        )
        self.assertEqual(merged["segment_count"], 2)
        self.assertEqual(merged["text"], "第一段普通回复内容\n第二段普通回复补充")
        self.assertEqual([seg["text"] for seg in merged["segments"]], ["第一段普通回复内容", "第二段普通回复补充"])

    async def test_pre_send_reply_cursor_guard_invalidates_stale_proactive_draft(self):
        host, app = await self._setup_host(split_lines=False, enable_llm_proactive_persona_judge=False)
        batch = host.receive(self.event("user-cursor-seed", text="我刚到家")).unwrap()
        await self.done(app, batch)
        context = self.context(app, batch)

        # Advance past idle window so proactive generates a sendable contact + delivery request.
        self.advance(app, 90)
        await self.until(lambda: self.contacts(app) and self.deliveries(app))
        doc = self.records(app)[0]
        self.assertEqual(doc["decision"], "send")
        self.assertIn("reply_cursor", doc)
        self.assertIsNotNone(doc["reply_cursor"])

        deliv_rows = [row for row in self.deliveries(app) if row["owner"] == "proactive.contact"]
        self.assertTrue(deliv_rows)
        from companion_v2.delivery.service import DeliveryRequest

        req = DeliveryRequest.restore(deliv_rows[0]["request_json"])

        # While cursor is unchanged, delivery_text succeeds cleanly.
        ok_outcome = app.proactive.delivery_text(req, self.clock.now())
        self.assertTrue(ok_outcome.is_success, f"Expected unchanged cursor to pass: {ok_outcome}")

        # Now a newer foreground normal reply segment is delivered before dispatch!
        self.clock.advance(timedelta(seconds=3))
        t_new = self.clock.now()
        NativeConversationObservations(app.messages).capture_output(
            context,
            turn_id="native-turn-newer",
            event_id="native-ev-newer",
            text="刚发出的新普通回复分段",
            at=t_new,
            state="send_returned",
        )

        # Pre-send cursor guard must invalidate the stale proactive draft cleanly.
        stale_outcome = app.proactive.delivery_text(req, t_new)
        self.assertFalse(stale_outcome.is_success)
        self.assertEqual(stale_outcome.failure.code, "contact_reply_cursor_changed")

    async def test_judge_stage_drops_stale_draft_when_reply_cursor_advanced(self):
        host, app = await self._setup_host(split_lines=False, enable_llm_proactive_persona_judge=True)
        batch = host.receive(self.event("user-judge-cursor", text="今天有点累")).unwrap()
        await self.done(app, batch)
        context = self.context(app, batch)

        original_notify = app.proactive.notify
        injected_reply = {"done": False}

        def _notify_and_advance_cursor():
            if not injected_reply["done"]:
                pending = self.records(app)
                if pending and pending[0].get("decision") == "judge_pending":
                    injected_reply["done"] = True
                    self.clock.advance(timedelta(seconds=2))
                    t_new = self.clock.now()
                    NativeConversationObservations(app.messages).capture_output(
                        context,
                        turn_id="native-turn-before-judge",
                        event_id="native-ev-before-judge",
                        text="刚刚补发的普通回复",
                        at=t_new,
                        state="send_returned",
                    )
            return original_notify()

        with patch.object(app.proactive, "notify", side_effect=_notify_and_advance_cursor):
            self.advance(app, 90)
            record = await self.judged(app)

        self.assertTrue(injected_reply["done"])
        self.assertEqual(record["decision"], "skip")
        self.assertEqual(record["skip_reason"], "reply_cursor_changed")
        self.assertEqual(record["judge"]["decision"], "drop")
        # Dropped before spending a generative judge LLM call.
        self.assertEqual(len(self.judge_calls), 0)


class GroupDelayedAtOtherAndZeroWordlistMuteTests(unittest.TestCase):
    def test_standalone_at_other_detection_is_purely_structural(self):
        self.assertTrue(is_standalone_at_other_message(_MiniEvent(components=[At("20002")], self_id="90001")))
        self.assertTrue(
            is_standalone_at_other_message(_MiniEvent(components=[At("20002"), Plain("   \n ")], self_id="90001"))
        )
        self.assertTrue(
            is_standalone_at_other_message(_MiniEvent(components=[Reply("m1"), At("20002")], self_id="90001"))
        )
        # @bot, @all, mixed text, media, or plain text are NOT standalone @other.
        self.assertFalse(is_standalone_at_other_message(_MiniEvent(components=[At("90001")], self_id="90001")))
        self.assertFalse(is_standalone_at_other_message(_MiniEvent(components=[At("20002"), At("90001")], self_id="90001")))
        self.assertFalse(is_standalone_at_other_message(_MiniEvent(components=[At("all")], self_id="90001")))
        self.assertFalse(is_standalone_at_other_message(_MiniEvent(components=[AtAll()], self_id="90001")))
        self.assertFalse(
            is_standalone_at_other_message(_MiniEvent(components=[At("20002"), Plain("明天见")], self_id="90001"))
        )
        self.assertFalse(
            is_standalone_at_other_message(_MiniEvent(components=[At("20002"), Image("pic.png")], self_id="90001"))
        )
        self.assertFalse(is_standalone_at_other_message(_MiniEvent(components=[Plain("hello")], self_id="90001")))

    def test_delayed_at_other_cancels_unsent_candidate_within_10s_and_respects_boundaries(self):
        clock_now = [100.0]
        tracker = GroupDelayedAtOtherTracker(window_seconds=10.0, clock=lambda: clock_now[0])
        gkey = "group:aiocqhttp:90001:888001"

        cancelled_callbacks = []
        cand_unsent = _MiniEvent(components=[Plain("帮我看看")], sender_id="10001")
        cand_unsent.set_extra(
            "_companion_v2_core_reply_context",
            {"send_attempts": 0, "send_returns": 0, "silent_suppressed": False},
        )
        cand_mentioned = _MiniEvent(components=[At("90001"), Plain("在吗")], sender_id="10001")
        cand_other_speaker = _MiniEvent(components=[Plain("我也在问")], sender_id="10002")
        cand_already_sent = _MiniEvent(components=[Plain("刚发过")], sender_id="10001")
        cand_already_sent.set_extra(
            "_companion_v2_core_reply_context",
            {"send_attempts": 1, "send_returns": 1, "silent_suppressed": False},
        )

        tracker.register_candidate(
            gkey, "10001", cand_unsent, mentioned=False, on_cancel=lambda ev: cancelled_callbacks.append(ev)
        )
        tracker.register_candidate(gkey, "10001", cand_mentioned, mentioned=True)
        tracker.register_candidate(gkey, "10002", cand_other_speaker, mentioned=False)
        tracker.register_candidate(gkey, "10001", cand_already_sent, mentioned=False)

        # Same speaker sends standalone @other at t+3.5s -> cancels ONLY cand_unsent.
        clock_now[0] = 103.5
        at_other_ev = _MiniEvent(components=[At("30003")], sender_id="10001", self_id="90001")
        cancelled = tracker.handle_incoming_at_other(at_other_ev, group_key=gkey, speaker_id="10001")
        self.assertEqual(cancelled, 1)
        self.assertTrue(is_delayed_at_other_cancelled(cand_unsent))
        self.assertEqual(cancelled_callbacks, [cand_unsent])
        self.assertTrue(cand_unsent.get_extra("_companion_v2_core_reply_context")["silent_suppressed"])
        self.assertTrue(cand_unsent.get_extra("_companion_v2_core_reply_context")["delayed_at_other_cancelled"])
        self.assertFalse(is_delayed_at_other_cancelled(cand_mentioned))
        self.assertFalse(is_delayed_at_other_cancelled(cand_other_speaker))
        self.assertFalse(is_delayed_at_other_cancelled(cand_already_sent))
        if HAS_ASTRBOT_SDK:
            self.assertTrue(is_core_reply_turn_discarded(cand_unsent))

        # Beyond 10.0s window -> does NOT cancel.
        cand_late = _MiniEvent(components=[Plain("过一会再说")], sender_id="10001")
        clock_now[0] = 200.0
        tracker.register_candidate(gkey, "10001", cand_late, mentioned=False)
        clock_now[0] = 210.5
        self.assertEqual(tracker.handle_incoming_at_other(at_other_ev, group_key=gkey, speaker_id="10001"), 0)
        self.assertFalse(is_delayed_at_other_cancelled(cand_late))

    def test_zero_wordlist_group_mute_command_registry_and_key_alignment(self):
        # Slash commands work cleanly.
        cmd_default = parse_group_mute_command("/group_mute")
        self.assertEqual((cmd_default.action, cmd_default.minutes), ("mute", 10))
        cmd_custom = parse_group_mute_command("  /group_mute 45  ")
        self.assertEqual((cmd_custom.action, cmd_custom.minutes), ("mute", 45))
        self.assertEqual(parse_group_mute_command("/group_unmute").action, "unmute")
        self.assertEqual(parse_group_mute_command("/group_mute_status").action, "status")
        self.assertEqual(parse_group_mute_command("/group_mute 0").action, "invalid")
        self.assertEqual(parse_group_mute_command("/group_mute 9999").action, "invalid")
        self.assertEqual(parse_group_mute_command("/group_mute abc").action, "invalid")

        # Natural-language prose NEVER matches the command parser (zero wordlists).
        for prose in (
            "安静一下",
            "闭嘴十分钟",
            "退下吧别说话了",
            "shut up for 10 minutes",
            "please be quiet",
            "group_mute 10",
        ):
            self.assertIsNone(parse_group_mute_command(prose), f"Prose unexpectedly matched: {prose!r}")

        # ScopeRef and GroupEventRoute resolve to the exact same canonical group mute key.
        scope = ScopeRef("inst-1", "aiocqhttp", ScopeKind.GROUP, "888001", "bot-1", "90001", "cid-1", "888001")
        route = NS(platform_id="aiocqhttp", account_id="90001", group_id="888001")
        self.assertEqual(group_mute_key(scope), group_mute_key(route=route))
        self.assertEqual(group_mute_key(scope), "group:aiocqhttp:90001:888001")

        # Registry lifecycle: active before deadline, expired at/after deadline, clearable.
        reg = GroupTemporaryMuteRegistry()
        key = group_mute_key(scope)
        rec = reg.set_mute(key, minutes=15, now=NOW, reason="command", source="command")
        self.assertEqual(rec.minutes, 15)
        self.assertTrue(reg.is_muted(key, now=NOW + timedelta(minutes=14, seconds=59)))
        self.assertEqual(reg.remaining_seconds(key, now=NOW + timedelta(minutes=14)), 60)
        self.assertFalse(reg.is_muted(key, now=NOW + timedelta(minutes=15)))

        reg.set_mute(key, minutes=20, now=NOW, source="tool")
        self.assertTrue(reg.clear_mute(key))
        self.assertFalse(reg.is_muted(key, now=NOW))


class PrivateBookshelfToolsTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    async def _setup_bookshelf_app(self):
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        context = TaskContext(
            self.important,
            require(self.identity.resolve_role(SCOPE, observed_at=self.clock.now())),
            AudienceRef(SCOPE, (self.important.subject,)),
        )
        # Grant role.life permissions and enable role.life + reading.
        for cap in ("role.life.manage", "role.life.run", "role.life.read", "role.journal.write", "role.reading.record"):
            self.grant(self.important, SCOPE, cap)
            self.grant(self.core, SCOPE, cap)
        manager = RoleLifeManagement(app, context)
        status_snapshot = require(
            app.configuration.read(
                self.core,
                target=life_target_for(context),
                group_id=LIFE_GROUP,
                observed_at=self.clock.now(),
            )
        )
        manager.configure(
            self.core,
            {
                "operation_key": "enable-life-for-bookshelf-test",
                "edit_token": status_snapshot.edit_token,
                "changes": {"enabled": True, "reading_enabled": True},
            },
        )
        app.life_runtime.bind(context, "我是测试角色")
        return app, context, manager

    async def test_bookshelf_list_and_read_next_real_ledger_flow(self):
        app, context, manager = await self._setup_bookshelf_app()
        session = NS(application=app, context=context, turn_id="turn-bookshelf-1")

        # Empty shelf returns empty list and read_next fails honestly.
        empty_res = execute_bookshelf_list(session, {})
        self.assertEqual(empty_res["state"], "succeeded")
        self.assertEqual(empty_res["payload"]["books"], [])
        self.assertEqual(empty_res["payload"]["total_books"], 0)
        with self.assertRaises(TaskError) as empty_err:
            execute_bookshelf_read_next(session, {}, call_id="call-empty")
        self.assertEqual(empty_err.exception.code, "bookshelf_empty")

        # Add a real 2-part book (>6000 chars) and a second book whose source will be revoked.
        part_one_text = "第一章星海航行的真实原文。" * 520  # > 6000 chars -> splits into 2 parts
        added_real = manager._add_text({"title": "星海航行笔记", "text": part_one_text}, "op-book-real")
        self.assertEqual(len(added_real["activity_ids"]), 2)

        added_revoked = manager._add_text({"title": "已撤销草稿书", "text": "临时文本内容"}, "op-book-revoked")
        revoked_act = app.role_life.activity(
            added_revoked["activity_ids"][0],
            owner=RoleOwnerRef(SCOPE.installation_id, SCOPE.bot_id, context.role_binding.role.subject_id),
        )
        app.role_journal.sources.revoke(
            revoked_act.work.source,
            expected_governance_revision=1,
            observed_at=self.clock.now(),
        ).unwrap()

        # life.bookshelf.list sees ONLY the real non-revoked book and never exposes raw unread text.
        listed = execute_bookshelf_list(session, {})
        self.assertEqual(listed["state"], "succeeded")
        books = listed["payload"]["books"]
        self.assertEqual(len(books), 1)
        book = books[0]
        self.assertEqual(book["title"], "星海航行笔记")
        self.assertEqual(book["total_parts"], 2)
        self.assertEqual(book["completed_parts"], 0)
        self.assertEqual(book["progress_percent"], 0)
        self.assertEqual(book["state"], "unread")
        self.assertTrue(book["can_read_next"])
        self.assertIsNone(book["latest_reflection"])
        self.assertNotIn("第一章星海航行的真实原文", json.dumps(listed, ensure_ascii=False))

        # Unknown book fails honestly without fabricating.
        with self.assertRaises(TaskError) as missing_err:
            execute_bookshelf_read_next(session, {"title": "不存在的书"}, call_id="call-missing")
        self.assertEqual(missing_err.exception.code, "bookshelf_book_not_found")

        # Start reading next unread segment (stub background launch so test stays deterministic).
        routine = app.life_runtime.for_context(context)
        launched_keys = []
        with patch.object(routine, "launch", side_effect=lambda key, factory, **kw: launched_keys.append(key) or True):
            started = execute_bookshelf_read_next(
                session,
                {"book_id": book["book_id"]},
                call_id="call-start-1",
            )
        self.assertEqual(started["state"], "succeeded")
        self.assertEqual(started["effect"], "committed")
        self.assertEqual(started["payload"]["status"], "started")
        self.assertEqual(started["payload"]["part_index"], 1)
        self.assertEqual(started["payload"]["total_parts"], 2)
        self.assertEqual(started["payload"]["activity_id"], added_real["activity_ids"][0])
        self.assertEqual(launched_keys, [added_real["activity_ids"][0]])

        # Starting again while part 1 is ACTIVE fails honestly with life_reading_active.
        with self.assertRaises(TaskError) as busy_err:
            execute_bookshelf_read_next(session, {"book_id": book["book_id"]}, call_id="call-start-dup")
        self.assertEqual(busy_err.exception.code, "life_reading_active")

        # Complete both segments with real reading receipts -> progress reaches 100% and read_next reports completed.
        owner = RoleOwnerRef(SCOPE.installation_id, SCOPE.bot_id, context.role_binding.role.subject_id)
        for idx, act_id in enumerate(added_real["activity_ids"], start=1):
            cur = app.role_life.activity(act_id, owner=owner)
            if cur.state is State.PLANNED:
                cur = app.role_life.transition_activity(
                    act_id,
                    owner=owner,
                    expected_revision=cur.revision,
                    state=State.ACTIVE,
                    operation_id=f"test-activate-{idx}",
                    observed_at=self.clock.now(),
                )
            app.role_life.transition_activity(
                act_id,
                owner=owner,
                expected_revision=cur.revision,
                state=State.COMPLETED,
                operation_id=f"test-complete-{idx}",
                observed_at=self.clock.now() + timedelta(minutes=idx),
                reading=RoleReadingReceipt(
                    cur.work.source,
                    cur.work.content_hash,
                    len(part_one_text),
                    cur.work.start_offset,
                    cur.work.end_offset,
                    self.clock.now() + timedelta(minutes=idx),
                    reflection=f"第{idx}段读完后的真实感触",
                ),
            )

        listed_done = execute_bookshelf_list(session, {})
        done_book = listed_done["payload"]["books"][0]
        self.assertEqual(done_book["state"], "completed")
        self.assertEqual(done_book["progress_percent"], 100)
        self.assertEqual(done_book["completed_parts"], 2)
        self.assertEqual(done_book["latest_reflection"], "第2段读完后的真实感触")
        self.assertFalse(done_book["can_read_next"])

        # include_completed=False hides finished books cleanly.
        listed_unread_only = execute_bookshelf_list(session, {"include_completed": False})
        self.assertEqual(listed_unread_only["payload"]["books"], [])

        with self.assertRaises(TaskError) as completed_err:
            execute_bookshelf_read_next(session, {"book_id": book["book_id"]}, call_id="call-done")
        self.assertEqual(completed_err.exception.code, "bookshelf_book_completed")


@unittest.skipUnless(HAS_ASTRBOT_SDK, "AstrBot SDK required for CoreReplyToolSession mounting tests")
class CoreReplyToolMountingTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    async def test_group_mute_and_bookshelf_tool_scoping_and_execution(self):
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        self.addAsyncCleanup(close_core_reply_tools, app)

        private_ctx = TaskContext(
            self.important,
            require(self.identity.resolve_role(SCOPE, observed_at=self.clock.now())),
            AudienceRef(SCOPE, (self.important.subject,)),
        )
        group_scope = ScopeRef(
            SCOPE.installation_id,
            SCOPE.platform,
            ScopeKind.GROUP,
            "group-1244",
            SCOPE.bot_id,
            SCOPE.account_id,
            "conv-group-1244",
            "group-1244",
        )
        self.personas.register_route(
            ConversationRoute(group_scope, group_id=group_scope.native_scope_id),
            observed_at=self.clock.now(),
        )
        group_binding = require(self.identity.resolve_role(group_scope, observed_at=self.clock.now()))
        group_ctx = TaskContext(
            self.important,
            group_binding,
            group_audience(group_scope, self.important.subject),
        )
        for cap in ("conversation.reply", "text", "group.memory.read", "group.memory.write"):
            self.grant(self.important, group_scope, cap)

        # 1. Private chat mounts bookshelf tools in full & custom(records), NEVER group.mute_temporarily.
        def _inject(ctx, event_id, *, private_profile="full", private_groups=None, group_profile="full"):
            event = FakeEvent()
            prepared = {
                "context": ctx,
                "event_id": event_id,
                "private_tool_profile": private_profile,
                "group_tool_profile": group_profile,
            }
            if private_groups is not None:
                prepared["private_tool_groups"] = private_groups
            prepare_core_reply_event(
                event,
                prepared,
                authorize=lambda _: asyncio.sleep(0, result=Outcome.success(True)),
            )
            req = ProviderRequest(system_prompt="persona")
            offered = inject_core_reply_tools(event, req, application=app)
            return event, req, offered

        _, _, priv_full = _inject(private_ctx, "ev-priv-full", private_profile="full")
        self.assertIn(BOOKSHELF_LIST_ACTION, priv_full)
        self.assertIn(BOOKSHELF_READ_NEXT_ACTION, priv_full)
        self.assertNotIn(GROUP_MUTE_ACTION, priv_full)

        _, _, priv_records = _inject(
            private_ctx, "ev-priv-records", private_profile="custom", private_groups=("records",)
        )
        self.assertIn(BOOKSHELF_LIST_ACTION, priv_records)
        self.assertIn(BOOKSHELF_READ_NEXT_ACTION, priv_records)

        _, _, priv_lean = _inject(private_ctx, "ev-priv-lean", private_profile="lean")
        self.assertNotIn(BOOKSHELF_LIST_ACTION, priv_lean)
        self.assertNotIn(BOOKSHELF_READ_NEXT_ACTION, priv_lean)

        # 2. Group chat mounts group.mute_temporarily across lean/standard/full, NEVER bookshelf tools.
        for profile in ("lean", "standard", "full"):
            ev, req, grp_offered = _inject(group_ctx, f"ev-grp-{profile}", group_profile=profile)
            self.assertIn(GROUP_MUTE_ACTION, grp_offered, f"Expected {GROUP_MUTE_ACTION} in {profile}")
            self.assertNotIn(BOOKSHELF_LIST_ACTION, grp_offered)
            self.assertNotIn(BOOKSHELF_READ_NEXT_ACTION, grp_offered)

        # 3. Calling group.mute_temporarily updates the shared GroupTemporaryMuteRegistry cleanly.
        grp_ev, grp_req, _ = _inject(group_ctx, "ev-grp-call", group_profile="lean")
        tool = grp_req.func_tool.get_tool(native_tool_name(GROUP_MUTE_ACTION))
        self.assertIsNotNone(tool)
        args = {"minutes": 20, "reason": "group requested quiet"}
        call = ToolCall(
            id="mute-call-1",
            function=ToolCall.FunctionBody(name=native_tool_name(GROUP_MUTE_ACTION), arguments=json.dumps(args)),
        )
        wrapper = NS(context=NS(event=grp_ev), messages=[Message(role="assistant", tool_calls=[call])])
        output = [val async for val in call_local_llm_tool(wrapper, tool.call, "call", **args)]
        payload = json.loads(output[-1])
        self.assertEqual(payload["state"], "succeeded")
        self.assertEqual(payload["effect"], "committed")
        self.assertTrue(payload["payload"]["muted"])
        self.assertEqual(payload["payload"]["minutes"], 20)

        registry = group_mute_registry_for(app)
        self.assertTrue(registry.is_muted(group_mute_key(group_scope), now=self.clock.now()))
        self.assertFalse(registry.is_muted(group_mute_key(group_scope), now=self.clock.now() + timedelta(minutes=21)))

        # 4. cancel_unsent_core_reply_event suppresses un-sent turns and leaves already-sent turns alone.
        ev_unsent = FakeEvent()
        prepare_core_reply_event(
            ev_unsent,
            {"context": group_ctx, "event_id": "ev-cancel-unsent"},
            authorize=lambda _: asyncio.sleep(0, result=Outcome.success(True)),
        )
        self.assertTrue(cancel_unsent_core_reply_event(ev_unsent, reason="delayed_at_other"))
        self.assertTrue(is_core_reply_turn_discarded(ev_unsent))

        ev_sent = FakeEvent()
        prepare_core_reply_event(
            ev_sent,
            {"context": group_ctx, "event_id": "ev-cancel-sent"},
            authorize=lambda _: asyncio.sleep(0, result=Outcome.success(True)),
        )
        ev_sent.get_extra(CORE_REPLY_CONTEXT_EXTRA)["send_attempts"] = 1
        self.assertFalse(cancel_unsent_core_reply_event(ev_sent, reason="delayed_at_other"))
        self.assertFalse(is_core_reply_turn_discarded(ev_sent))


class DomainPurityAndZeroWordlistAstGuardsTests(unittest.TestCase):
    def test_companion_v2_touched_modules_have_zero_host_imports(self):
        modules = (
            "companion_v2/delivery/history.py",
            "companion_v2/proactive/persona_judge.py",
            "companion_v2/proactive/service.py",
        )
        violations = []
        for rel in modules:
            tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"), filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name.split(".")[0] in {"astrbot", "astrbot_host"}:
                            violations.append((rel, node.lineno, alias.name))
                elif isinstance(node, ast.ImportFrom):
                    if (node.module or "").split(".")[0] in {"astrbot", "astrbot_host"}:
                        violations.append((rel, node.lineno, node.module))
        self.assertEqual(violations, [], f"Forbidden host imports in companion_v2: {violations}")

    def test_new_group_guard_and_bookshelf_modules_have_zero_natural_language_wordlists(self):
        forbidden_tokens = ("闭嘴", "退下", "别说话", "别插嘴", "shut up", "be quiet", "stop talking")
        for rel in (
            "astrbot_host/core_reply_group_guards.py",
            "astrbot_host/core_reply_bookshelf.py",
        ):
            source = (ROOT / rel).read_text(encoding="utf-8")
            tree = ast.parse(source, filename=rel)
            # Zero regex matchers in structural guard / bookshelf modules.
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    self.assertFalse(
                        any(alias.name == "re" for alias in node.names),
                        f"{rel} must not use regex wordlists",
                    )
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    lowered = node.value.casefold()
                    for token in forbidden_tokens:
                        self.assertNotIn(token, lowered, f"{rel} must not embed phrase token {token!r}")


if __name__ == "__main__":
    unittest.main()
