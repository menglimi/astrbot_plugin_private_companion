"""Tests for deterministic zero-token ``/陪伴`` and ``/陪伴群`` commands."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.memory.models import owner_key as memory_owner_key
from companion_v2.references.daily_outfit import PREFIX as OUTFIT_PREFIX
from companion_v2.references.repositories import ReferenceAssetRepository
from companion_v2.references.service import owner_key as reference_owner_key
from companion_v2.storage.runtime import StorageRuntime


class ZeroTokenCommandsTests(unittest.TestCase):
    def test_parser_matches_slash_commands_and_leaves_natural_language_intact(self):
        from astrbot_host.zero_token_commands import parse_zero_token_command

        self.assertEqual(parse_zero_token_command("/陪伴 状态").action, "status")
        self.assertEqual(parse_zero_token_command("/陪伴状态").action, "status")
        self.assertEqual(parse_zero_token_command("／陪伴 状态").action, "status")
        self.assertEqual(parse_zero_token_command("/陪伴 日程").action, "schedule")
        self.assertEqual(parse_zero_token_command("/陪伴 穿搭").action, "outfit")
        mem = parse_zero_token_command("/陪伴 记忆 咖啡")
        self.assertEqual(mem.action, "memory")
        self.assertEqual(mem.argument, "咖啡")
        voice = parse_zero_token_command("/陪伴 语音 开启")
        self.assertEqual(voice.action, "voice")
        self.assertEqual(voice.argument, "开启")
        self.assertEqual(parse_zero_token_command("/陪伴 帮助").action, "help")

        self.assertEqual(parse_zero_token_command("/陪伴群 状态").action, "group_status")
        self.assertEqual(parse_zero_token_command("/陪伴群 开关 关闭").action, "group_toggle")
        self.assertEqual(parse_zero_token_command("/陪伴群 帮助").action, "group_help")

        # Natural language & non-zero-token commands must never be intercepted.
        self.assertIsNone(parse_zero_token_command("陪伴 状态怎么样呀"))
        self.assertIsNone(parse_zero_token_command("陪伴 帮我记一下明天开会"))
        self.assertIsNone(parse_zero_token_command("/陪伴 画图 一只橘猫"))
        self.assertIsNone(parse_zero_token_command("/陪伴 清空记忆"))
        self.assertIsNone(parse_zero_token_command("今天天气真好"))

    def test_status_reads_production_mood_description_and_never_leaks_json(self):
        from astrbot_host.zero_token_commands import _format_private_status

        fake_app = SimpleNamespace(
            role_state=SimpleNamespace(read=lambda ctx: {
                "state": "ready",
                "updated_at": "2026-12-05T16:03:13+08:00",
                "values": {
                    "energy": 48,
                    "mood": {
                        "anger": 1,
                        "baseline": 6,
                        "joy": 4,
                        "description": "外面冷飕飕的，屋里暖和又清静，窝着挺舒服的。",
                    },
                    "hunger": {"summary": "晚饭早消化得差不多了"},
                    "health": {"_internal": "x", "score": 92},
                    "sleep": "已经醒了快十六个小时",
                    "busy": {"status": "正窝在被炉里歇着放空"},
                    "location": "维也纳公寓客厅",
                },
            }),
        )

        rendered = _format_private_status(fake_app, SimpleNamespace())
        self.assertIn("外面冷飕飕的，屋里暖和又清静，窝着挺舒服的。", rendered)
        self.assertIn("晚饭早消化得差不多了", rendered)
        self.assertIn("正窝在被炉里歇着放空", rendered)
        self.assertIn("score:92", rendered)
        self.assertNotIn("{", rendered)
        self.assertNotIn("}", rendered)
        self.assertNotIn('"anger"', rendered)
        self.assertNotIn("_internal", rendered)

    def test_schedule_passes_active_since_and_filters_cancelled_and_expired_items(self):
        from astrbot_host.zero_token_commands import _format_private_schedule

        now = datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc)
        seen_active_since: list[datetime | None] = []

        class _FakeRecords:
            def list(self, ctx, *, active_since=None):
                seen_active_since.append(active_since)
                return [
                    {
                        "id": "expired-once",
                        "kind": "role_plan",
                        "state": "active",
                        "title": "昨天已经过期的旧安排",
                        "schedule": {"frequency": "once", "anchor": "2026-12-05T08:00:00+00:00", "duration_minutes": 60},
                        "exceptions": {},
                    },
                    {
                        "id": "cancelled-future",
                        "kind": "commitment",
                        "state": "cancelled",
                        "title": "已取消的下午约会",
                        "schedule": {"frequency": "once", "anchor": "2026-12-06T15:00:00+00:00", "duration_minutes": 60},
                        "exceptions": {},
                    },
                    {
                        "id": "ongoing-now",
                        "kind": "role_plan",
                        "state": "active",
                        "title": "正在进行的练琴",
                        "presence": "练琴中",
                        "schedule": {"frequency": "once", "anchor": "2026-12-06T09:30:00+00:00", "duration_minutes": 90},
                        "exceptions": {},
                    },
                    {
                        "id": "future-once",
                        "kind": "commitment",
                        "state": "active",
                        "title": "晚上一起听黑胶",
                        "schedule": {"frequency": "once", "anchor": "2026-12-06T12:00:00+00:00", "duration_minutes": 60},
                        "exceptions": {},
                    },
                    {
                        "id": "rescheduled-exc",
                        "kind": "user_report",
                        "state": "active",
                        "title": "改期到明天的汇报",
                        "schedule": {"frequency": "once", "anchor": "2026-12-04T09:00:00+00:00", "duration_minutes": 30},
                        "exceptions": {"0": "2026-12-07T09:00:00+00:00"},
                    },
                    {
                        "id": "daily-habit",
                        "kind": "role_plan",
                        "state": "active",
                        "title": "每天晚间散步",
                        "schedule": {"frequency": "daily", "anchor": "2026-11-01T11:00:00+00:00", "duration_minutes": 30},
                        "exceptions": {},
                    },
                ]

        fake_app = SimpleNamespace(
            now=lambda: now,
            calendar=SimpleNamespace(records=_FakeRecords()),
        )

        rendered = _format_private_schedule(fake_app, SimpleNamespace())
        self.assertEqual(seen_active_since, [now])
        self.assertIn("共 4 项", rendered)
        self.assertIn("正在进行的练琴", rendered)
        self.assertIn("晚上一起听黑胶", rendered)
        self.assertIn("改期到明天的汇报", rendered)
        self.assertIn("每天晚间散步", rendered)
        self.assertNotIn("昨天已经过期的旧安排", rendered)
        self.assertNotIn("已取消的下午约会", rendered)

    def test_memory_unpacks_production_proposal_schema_and_flat_fallback(self):
        from astrbot_host.zero_token_commands import _format_private_memory

        with tempfile.TemporaryDirectory() as tmpdir:
            runtime = StorageRuntime.open(data_root=Path(tmpdir), installation_id="inst-mem")
            try:
                scope = ScopeRef(
                    "inst-mem", "qq", ScopeKind.PRIVATE, "u1",
                    bot_id="bot-1", account_id="bot-1", conversation_id="c1", session_id="s1",
                )
                ctx = SimpleNamespace(
                    key="ctx:u1",
                    actor=SimpleNamespace(subject=SubjectRef("inst-mem", SubjectKind.HUMAN, "u1")),
                    scope=scope,
                    role_binding=SimpleNamespace(role=SubjectRef("inst-mem", SubjectKind.BOT, "role-1"), scope=scope),
                )
                owner = memory_owner_key(ctx)
                with runtime.transaction() as conn:
                    # Production writer.py nested proposal schema
                    conn.execute(
                        """INSERT INTO memory_atoms
                           (atom_id, owner_key, namespace, subject, fact_key, single_value,
                            revision, state, scope_json, record_json, source_json, updated_at)
                           VALUES ('atom-nested', ?, 'facts', 'self', 'piano', 1, 1, 'active', '{}', ?, '[]', '2026-12-06T03:00:00+00:00')""",
                        (
                            owner,
                            json.dumps({
                                "accepted_by": "reflection",
                                "change_token": "tok-a",
                                "observed_at": "2026-12-06T03:00:00+00:00",
                                "proposal": {
                                    "representation": "周末晚上喜欢挑肖邦夜曲黑胶唱片",
                                    "predicate": "音乐偏好",
                                    "object": "肖邦夜曲",
                                },
                            }, ensure_ascii=False),
                        ),
                    )
                    # Nested proposal with predicate + object only (no representation)
                    conn.execute(
                        """INSERT INTO memory_atoms
                           (atom_id, owner_key, namespace, subject, fact_key, single_value,
                            revision, state, scope_json, record_json, source_json, updated_at)
                           VALUES ('atom-po', ?, 'facts', 'self', 'drink', 1, 1, 'active', '{}', ?, '[]', '2026-12-06T02:00:00+00:00')""",
                        (
                            owner,
                            json.dumps({
                                "proposal": {
                                    "predicate": "热饮习惯",
                                    "object": "少糖热可可",
                                },
                            }, ensure_ascii=False),
                        ),
                    )
                    # Flat top-level fallback schema
                    conn.execute(
                        """INSERT INTO memory_atoms
                           (atom_id, owner_key, namespace, subject, fact_key, single_value,
                            revision, state, scope_json, record_json, source_json, updated_at)
                           VALUES ('atom-flat', ?, 'facts', 'self', 'cat', 1, 1, 'active', '{}', ?, '[]', '2026-12-06T01:00:00+00:00')""",
                        (
                            owner,
                            json.dumps({
                                "representation": "家里养了一只叫团子的橘猫",
                            }, ensure_ascii=False),
                        ),
                    )
                    # Archived inside record_json must be skipped from active snippets
                    conn.execute(
                        """INSERT INTO memory_atoms
                           (atom_id, owner_key, namespace, subject, fact_key, single_value,
                            revision, state, scope_json, record_json, source_json, updated_at)
                           VALUES ('atom-archived', ?, 'facts', 'self', 'old', 1, 1, 'active', '{}', ?, '[]', '2026-12-06T04:00:00+00:00')""",
                        (
                            owner,
                            json.dumps({
                                "archive": {"state": "archived"},
                                "proposal": {"representation": "已归档不应展示的记忆"},
                            }, ensure_ascii=False),
                        ),
                    )

                app = SimpleNamespace(runtime=runtime)
                out_all = _format_private_memory(app, ctx)
                self.assertIn("周末晚上喜欢挑肖邦夜曲黑胶唱片", out_all)
                self.assertIn("热饮习惯：少糖热可可", out_all)
                self.assertIn("家里养了一只叫团子的橘猫", out_all)
                self.assertNotIn("已归档不应展示的记忆", out_all)
                self.assertNotIn("暂无可展示的匹配记忆条目", out_all)

                out_query = _format_private_memory(app, ctx, query="肖邦")
                self.assertIn("周末晚上喜欢挑肖邦夜曲黑胶唱片", out_query)
                self.assertNotIn("橘猫", out_query)
            finally:
                runtime.close()

    def test_single_host_controller_without_prepare_core_reply_context_handles_private_commands(self):
        from astrbot_host.zero_token_commands import receive_zero_token_command

        with tempfile.TemporaryDirectory() as tmpdir:
            runtime = StorageRuntime.open(data_root=Path(tmpdir), installation_id="inst-single")
            try:
                scope = ScopeRef(
                    "inst-single", "qq", ScopeKind.PRIVATE, "u-single",
                    bot_id="bot-s", account_id="bot-s", conversation_id="c-s", session_id="s-s",
                )
                pinned_ctx = SimpleNamespace(
                    key="ctx:single:u-single",
                    actor=SimpleNamespace(subject=SubjectRef("inst-single", SubjectKind.HUMAN, "u-single")),
                    scope=scope,
                    role_binding=SimpleNamespace(role=SubjectRef("inst-single", SubjectKind.BOT, "role-s"), scope=scope),
                )
                owner = memory_owner_key(pinned_ctx)
                with runtime.transaction() as conn:
                    conn.execute(
                        """INSERT INTO memory_atoms
                           (atom_id, owner_key, namespace, subject, fact_key, single_value,
                            revision, state, scope_json, record_json, source_json, updated_at)
                           VALUES ('s-1', ?, 'facts', 'self', 'tea', 1, 1, 'active', '{}', ?, '[]', '2026-12-06T03:00:00+00:00')""",
                        (owner, json.dumps({"proposal": {"representation": "单宿主用户爱喝乌龙茶"}}, ensure_ascii=False)),
                    )

                worker_threads: list[int] = []
                loop_thread_holder: list[int] = []

                def _read_status(ctx):
                    worker_threads.append(threading.get_ident())
                    return {
                        "state": "ready",
                        "values": {
                            "energy": 77,
                            "mood": {"description": "单宿主心情明朗"},
                        },
                    }

                fake_app = SimpleNamespace(
                    state="running",
                    runtime=runtime,
                    now=lambda: datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc),
                    role_state=SimpleNamespace(read=_read_status),
                )
                # Notice: controller intentionally has NO prepare_core_reply_context!
                single_session = SimpleNamespace(
                    runtime=runtime,
                    application=fake_app,
                    profile=SimpleNamespace(target=pinned_ctx),
                )
                single_controller = SimpleNamespace(
                    session=single_session,
                    now=lambda: datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc),
                )
                route_ok = SimpleNamespace(platform_id="qq", bot_id="bot-s", login="bot-s", peer="u-single", sender="u-single")
                route_other = SimpleNamespace(platform_id="qq", bot_id="bot-s", login="bot-s", peer="u-stranger", sender="u-stranger")

                async def _fake_send(ctrl, ev, *, text, route=None):
                    return {"state": "delivered"}

                async def _run():
                    loop_thread_holder.append(threading.get_ident())
                    with patch("astrbot_host.zero_token_commands.authenticate_notice_route", return_value=route_ok), \
                         patch("astrbot_host.zero_token_commands.send_private_notice", side_effect=_fake_send):
                        res_status = await receive_zero_token_command(
                            single_controller, SimpleNamespace(text="/陪伴 状态", message_str="/陪伴 状态"), channel="private",
                        )
                        res_mem = await receive_zero_token_command(
                            single_controller, SimpleNamespace(text="/陪伴 记忆", message_str="/陪伴 记忆"), channel="private",
                        )
                    with patch("astrbot_host.zero_token_commands.authenticate_notice_route", return_value=route_other), \
                         patch("astrbot_host.zero_token_commands.send_private_notice", side_effect=_fake_send):
                        res_mismatch = await receive_zero_token_command(
                            single_controller, SimpleNamespace(text="/陪伴 状态", message_str="/陪伴 状态"), channel="private",
                        )
                    return res_status, res_mem, res_mismatch

                res_status, res_mem, res_mismatch = asyncio.run(_run())
                self.assertIsNotNone(res_status)
                self.assertTrue(res_status.is_success)
                self.assertIn("单宿主心情明朗", res_status.unwrap()["text"])
                self.assertIsNotNone(res_mem)
                self.assertIn("单宿主用户爱喝乌龙茶", res_mem.unwrap()["text"])
                # Mismatched peer on single-host must NOT leak pinned target state
                self.assertIsNone(res_mismatch)
                # Verify SQLite/service read ran off the event-loop thread via asyncio.to_thread
                self.assertTrue(worker_threads)
                self.assertNotEqual(worker_threads[0], loop_thread_holder[0])
            finally:
                runtime.close()

    def test_group_rate_limiter_and_paused_group_silence_prevent_spam(self):
        from astrbot_host.zero_token_commands import GroupCommandRateLimiter, receive_zero_token_command

        with tempfile.TemporaryDirectory() as tmpdir:
            runtime = StorageRuntime.open(data_root=Path(tmpdir), installation_id="inst-grp")
            try:
                clock = {"now": datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)}
                is_admin_flag = {"value": False}
                fake_session = SimpleNamespace(
                    runtime=runtime,
                    application=SimpleNamespace(semantics=None),
                    is_core_sender=lambda route, target, at=None: is_admin_flag["value"],
                )
                fake_target = SimpleNamespace(
                    platform_id="qq", account_id="bot-1", bot_id="bot-1", group_id="g-spam",
                )
                controller = SimpleNamespace(
                    session=fake_session,
                    now=lambda: clock["now"],
                    settings=SimpleNamespace(group_target=lambda p, l, peer: fake_target),
                    _zero_token_group_limiter=GroupCommandRateLimiter(
                        member_cooldown_seconds=10.0,
                        group_capacity=3.0,
                        group_window_seconds=30.0,
                    ),
                )
                sent: list[str] = []

                async def _fake_send_text(ctrl, route, *, text):
                    sent.append(text)
                    return {"state": "delivered"}

                # 1. Ordinary member spamming /陪伴群 状态 5 times within 1s -> only 1 sent, 4 silently suppressed
                route_m1 = SimpleNamespace(platform_id="qq", bot_id="bot-1", login="bot-1", peer="g-spam", sender="member-1")
                with patch("astrbot_host.zero_token_commands.authenticate_notice_route", return_value=route_m1), \
                     patch("astrbot_host.zero_token_commands.send_text_notice", side_effect=_fake_send_text):
                    outcomes = [
                        asyncio.run(receive_zero_token_command(
                            controller, SimpleNamespace(text="/陪伴群 状态", message_str="/陪伴群 状态"),
                            channel="group", target=fake_target,
                        ))
                        for _ in range(5)
                    ]
                self.assertEqual(len(sent), 1)
                self.assertTrue(all(o is not None and o.is_success for o in outcomes))
                self.assertTrue(all(o.unwrap().get("suppressed") for o in outcomes[1:]))

                # 2. Additional members hit per-group token bucket (capacity 3)
                for uid in ("member-2", "member-3", "member-4"):
                    route_u = SimpleNamespace(platform_id="qq", bot_id="bot-1", login="bot-1", peer="g-spam", sender=uid)
                    with patch("astrbot_host.zero_token_commands.authenticate_notice_route", return_value=route_u), \
                         patch("astrbot_host.zero_token_commands.send_text_notice", side_effect=_fake_send_text):
                        asyncio.run(receive_zero_token_command(
                            controller, SimpleNamespace(text="/陪伴群 帮助", message_str="/陪伴群 帮助"),
                            channel="group", target=fake_target,
                        ))
                # member-1 (1) + member-2 (2) + member-3 (3) allowed; member-4 (4) silenced!
                self.assertEqual(len(sent), 3)

                # 3. Core admin bypasses member rate limit and pauses the group
                is_admin_flag["value"] = True
                route_admin = SimpleNamespace(platform_id="qq", bot_id="bot-1", login="bot-1", peer="g-spam", sender="admin-1")
                with patch("astrbot_host.zero_token_commands.authenticate_notice_route", return_value=route_admin), \
                     patch("astrbot_host.zero_token_commands.send_text_notice", side_effect=_fake_send_text):
                    res_off = asyncio.run(receive_zero_token_command(
                        controller, SimpleNamespace(text="/陪伴群 开关 关闭", message_str="/陪伴群 开关 关闭"),
                        channel="group", target=fake_target,
                    ))
                self.assertIn("已关闭本群陪伴回复", res_off.unwrap()["text"])
                self.assertEqual(len(sent), 4)

                # 4. Advance clock well past cooldown: while paused, ordinary member commands & cross-channel /陪伴 are silent!
                clock["now"] += timedelta(minutes=2)
                is_admin_flag["value"] = False
                for cmd_text in ("/陪伴群 状态", "/陪伴 状态"):
                    with patch("astrbot_host.zero_token_commands.authenticate_notice_route", return_value=route_m1), \
                         patch("astrbot_host.zero_token_commands.send_text_notice", side_effect=_fake_send_text):
                        silenced = asyncio.run(receive_zero_token_command(
                            controller, SimpleNamespace(text=cmd_text, message_str=cmd_text),
                            channel="group", target=fake_target,
                        ))
                    self.assertTrue(silenced.is_success)
                    self.assertTrue(silenced.unwrap().get("suppressed"))
                self.assertEqual(len(sent), 4)

                # 5. Core admin can still unpause the group!
                is_admin_flag["value"] = True
                with patch("astrbot_host.zero_token_commands.authenticate_notice_route", return_value=route_admin), \
                     patch("astrbot_host.zero_token_commands.send_text_notice", side_effect=_fake_send_text):
                    res_on = asyncio.run(receive_zero_token_command(
                        controller, SimpleNamespace(text="/陪伴群 开关 开启", message_str="/陪伴群 开关 开启"),
                        channel="group", target=fake_target,
                    ))
                self.assertIn("已开启本群陪伴回复", res_on.unwrap()["text"])
                self.assertEqual(len(sent), 5)
            finally:
                runtime.close()

    def test_private_and_group_full_dispatch_voice_toggle_and_isolation(self):
        from companion_v2.conversation.reply_settings import GROUP as REPLY_GROUP
        from astrbot_host.zero_token_commands import (
            _format_group_status,
            _format_private_memory,
            _format_private_outfit,
            receive_zero_token_command,
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            runtime = StorageRuntime.open(data_root=Path(tmpdir), installation_id="inst-full")
            try:
                def _make_ctx(user_id: str, role_id: str):
                    scope = ScopeRef(
                        "inst-full", "qq", ScopeKind.PRIVATE, user_id,
                        bot_id="bot-1", account_id="bot-1", conversation_id=f"c-{user_id}", session_id=f"s-{user_id}",
                    )
                    return SimpleNamespace(
                        key=f"ctx:{user_id}:{role_id}",
                        actor=SimpleNamespace(subject=SubjectRef("inst-full", SubjectKind.HUMAN, user_id)),
                        scope=scope,
                        role_binding=SimpleNamespace(role=SubjectRef("inst-full", SubjectKind.BOT, role_id), scope=scope),
                    )

                ctx_a_r1 = _make_ctx("user-a", "role-1")
                ctx_b_r1 = _make_ctx("user-b", "role-1")
                ctx_a_r2 = _make_ctx("user-a", "role-2")

                owner_a_r1 = memory_owner_key(ctx_a_r1)
                owner_b_r1 = memory_owner_key(ctx_b_r1)
                owner_a_r2 = memory_owner_key(ctx_a_r2)
                ref_r1 = reference_owner_key(ctx_a_r1)
                ref_r2 = reference_owner_key(ctx_a_r2)

                with runtime.transaction() as conn:
                    conn.execute(
                        """INSERT INTO memory_atoms
                           (atom_id, owner_key, namespace, subject, fact_key, single_value,
                            revision, state, scope_json, record_json, source_json, updated_at)
                           VALUES ('a1', ?, 'facts', 'self', 'beach', 0, 1, 'active', '{}', ?, '[]', '2026-12-05T12:00:00+00:00')""",
                        (owner_a_r1, json.dumps({"proposal": {"representation": "用户A喜欢周末去海边散步"}}, ensure_ascii=False)),
                    )
                    conn.execute(
                        """INSERT INTO memory_atoms
                           (atom_id, owner_key, namespace, subject, fact_key, single_value,
                            revision, state, scope_json, record_json, source_json, updated_at)
                           VALUES ('b1', ?, 'facts', 'self', 'secret-b', 0, 1, 'active', '{}', ?, '[]', '2026-12-05T12:01:00+00:00')""",
                        (owner_b_r1, json.dumps({"proposal": {"representation": "用户B的绝密医疗隐私"}}, ensure_ascii=False)),
                    )
                    conn.execute(
                        """INSERT INTO memory_atoms
                           (atom_id, owner_key, namespace, subject, fact_key, single_value,
                            revision, state, scope_json, record_json, source_json, updated_at)
                           VALUES ('r2-1', ?, 'facts', 'self', 'role2-only', 0, 1, 'active', '{}', ?, '[]', '2026-12-05T12:02:00+00:00')""",
                        (owner_a_r2, json.dumps({"proposal": {"representation": "仅角色2可见的专属回忆"}}, ensure_ascii=False)),
                    )
                    conn.execute(
                        """INSERT INTO wardrobe_items
                           (owner_key, item_id, asset_id, name, description, tags_json,
                            source, state, revision, created_at, updated_at)
                           VALUES (?, 'item-r1', NULL, '焦糖羊绒大衣', '冬日外套', '[]', 'operator', 'active', 1, '2026-12-05T09:00:00+00:00', '2026-12-05T09:00:00+00:00')""",
                        (ref_r1,),
                    )
                    conn.execute(
                        """INSERT INTO wardrobe_items
                           (owner_key, item_id, asset_id, name, description, tags_json,
                            source, state, revision, created_at, updated_at)
                           VALUES (?, 'item-r2', NULL, '角色2专属礼服', '', '[]', 'operator', 'active', 1, '2026-12-05T09:00:00+00:00', '2026-12-05T09:00:00+00:00')""",
                        (ref_r2,),
                    )
                    from companion_v2.storage.image_payloads import store_image

                    marker = store_image(runtime.data_root, b"\x89PNG\r\n\x1a\n" + b"\x00" * 32).decode("ascii")
                    conn.execute(
                        "INSERT INTO runtime_metadata (key, value) VALUES (?, ?)",
                        (
                            f"{OUTFIT_PREFIX}{ref_r1}:2026-12-05",
                            json.dumps({
                                "photo": {
                                    "marker": marker,
                                    "content_hash": "a" * 64,
                                    "created_at": "2026-12-05T08:00:00+00:00",
                                    "mime_type": "image/png",
                                    "weather": {"summary": "晴 · 12°C"},
                                    "activities": ["逛书店", "喝热可可"],
                                },
                            }, ensure_ascii=False),
                        ),
                    )

                voice_state = {
                    REPLY_GROUP + ".voice_enabled": False,
                    REPLY_GROUP + ".voice_language": "zh",
                    REPLY_GROUP + ".voice_trigger_mode": "rules",
                }

                class _FakeConfig:
                    def read(self, actor, *, target, group_id, observed_at):
                        return Outcome.success(SimpleNamespace(values=dict(voice_state), edit_token="tok-1"))

                    def patch(self, actor, *, target, group_id, operation, expected_edit_token, changes, observed_at):
                        voice_state.update(changes)
                        return Outcome.success({"patched": True})

                app = SimpleNamespace(
                    runtime=runtime,
                    now=lambda: datetime(2026, 12, 5, 14, 0, tzinfo=timezone.utc),
                    references=SimpleNamespace(assets=ReferenceAssetRepository(runtime)),
                    configuration=_FakeConfig(),
                )
                # Isolation checks
                mem_a_r1 = _format_private_memory(app, ctx_a_r1)
                self.assertIn("海边散步", mem_a_r1)
                self.assertNotIn("用户B的绝密医疗隐私", mem_a_r1)
                self.assertNotIn("仅角色2可见的专属回忆", mem_a_r1)

                outfit_r1 = _format_private_outfit(app, ctx_a_r1)
                self.assertIn("焦糖羊绒大衣", outfit_r1)
                self.assertIn("逛书店", outfit_r1)
                self.assertNotIn("角色2专属礼服", outfit_r1)

                # Group slang count with real semantics store
                fake_sem = SimpleNamespace(
                    owner=lambda ctx: "sem-owner-g-real",
                    store=SimpleNamespace(
                        list=lambda owner, kind, after="": (
                            [{"id": "s1"}, {"id": "s2"}, {"id": "s3"}]
                            if owner == "sem-owner-g-real" and kind == "slang" and not after
                            else []
                        )
                    ),
                )
                status_with_sem = _format_group_status(
                    SimpleNamespace(runtime=runtime, application=SimpleNamespace(semantics=fake_sem)),
                    SimpleNamespace(group_id="g-real"),
                    None,
                    context=ctx_a_r1,
                )
                self.assertIn("群黑话词条数：3", status_with_sem)

                # Voice toggle via async dispatch
                async def _prepare(ev, tgt):
                    return Outcome.success(SimpleNamespace(context=ctx_a_r1))

                controller = SimpleNamespace(
                    session=SimpleNamespace(runtime=runtime, application=app),
                    now=lambda: datetime(2026, 12, 5, 14, 0, tzinfo=timezone.utc),
                    prepare_core_reply_context=_prepare,
                )
                route_private = SimpleNamespace(platform_id="qq", bot_id="bot-1", login="bot-1", peer="user-a", sender="user-a")

                async def _fake_send(ctrl, ev, *, text, route=None):
                    return {"state": "delivered"}

                with patch("astrbot_host.zero_token_commands.authenticate_notice_route", return_value=route_private), \
                     patch("astrbot_host.zero_token_commands.send_private_notice", side_effect=_fake_send), \
                     patch("companion_v2.conversation.reply_settings.target_for",
                           return_value=SimpleNamespace(authorization_scope=ctx_a_r1.scope)):
                    res_on = asyncio.run(receive_zero_token_command(
                        controller, SimpleNamespace(text="/陪伴 语音 开启", message_str="/陪伴 语音 开启"), channel="private",
                    ))
                    res_ja = asyncio.run(receive_zero_token_command(
                        controller, SimpleNamespace(text="/陪伴 语音 日语", message_str="/陪伴 语音 日语"), channel="private",
                    ))
                self.assertIn("已开启当前窗口语音回复", res_on.unwrap()["text"])
                self.assertIn("日语", res_ja.unwrap()["text"])
                self.assertTrue(voice_state[REPLY_GROUP + ".voice_enabled"])
                self.assertEqual(voice_state[REPLY_GROUP + ".voice_language"], "ja")
            finally:
                runtime.close()


if __name__ == "__main__":
    unittest.main()
