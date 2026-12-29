"""Verification for companion-owned lossless group lurking context,
Zone A/B KV-Cache invariance, AstrBot group_icl coexistence, QQ face & stage-cue
sanitization, multi-platform opt-in defaults, and 5-tier context_media tuning.
"""

from __future__ import annotations

import ast
import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest

from tests import astrbot_data_root  # noqa: F401 - Isolate data root before AstrBot imports.

from astrbot.api.message_components import Plain, Reply
from astrbot.core.agent.message import TextPart

from astrbot_host.core_reply_perception import (
    CORE_REPLY_CONTEXT_EXTRA,
    inject_core_reply_perception_context,
)
from astrbot_host.core_reply_tracking import _extract_sent_text
from astrbot_host.group_lurking_runtime import (
    dedupe_host_group_icl_parts,
    extract_lossless_group_components,
)
from astrbot_host.tuning_api import apply_host_performance_tuning
from companion_v2.adapters.astrbot.group import NativeGroupBridge
from companion_v2.adapters.astrbot.group_mentions import (
    format_qq_face_marker,
    group_message_text,
)
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.conversation.group_lurking_buffer import (
    LURKING_ZONE_C_HEADER,
    GroupLurkingBuffer,
    sanitize_bot_lurking_text,
)
from companion_v2.conversation.participation import (
    CONFIG_DEFAULTS,
    CONFIG_GROUP,
    GroupParticipationConfigurationOwner,
    configuration_fields as gp_configuration_fields,
    group_participation_settings,
)
from companion_v2.conversation.recalls import MessageRecall
from companion_v2.conversation.reset import ConversationWindow, reset_window
from companion_v2.execution.models import TaskContext, stamp
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.group_audience import group_audience
from companion_v2.identity_policy.models import (
    AuthenticatedHostPrincipal,
    ResolvedIdentity,
    RoleBinding,
)
from companion_v2.storage.group_lurking_schema import (
    TABLE as LURKING_TABLE,
    ensure_group_lurking_schema,
)
from companion_v2.storage.runtime import StorageRuntime
from companion_v2.storage.tuning_config import (
    clear_active_performance_plan,
    resolve_performance_plan,
    set_active_performance_plan,
)


NOW = datetime(2026, 12, 27, 4, 0, 0, tzinfo=timezone.utc)


def _make_group_context(
    installation_id: str = "inst-ctx",
    *,
    group_id: str = "group-1001",
    role_id: str = "role-alpha",
    speaker_id: str = "10001",
    conv_id: str = "conv-1",
    bot_id: str = "bot-1",
    account_id: str = "99999",
) -> TaskContext:
    scope = ScopeRef(
        installation_id,
        "aiocqhttp",
        ScopeKind.GROUP,
        group_id,
        bot_id,
        account_id,
        conv_id,
        group_id,
    )
    role = SubjectRef(installation_id, SubjectKind.BOT, role_id)
    human = SubjectRef(installation_id, SubjectKind.HUMAN, f"qq:{speaker_id}")
    principal = AuthenticatedHostPrincipal(installation_id, "host-1", "aiocqhttp", speaker_id, bot_id, account_id)
    actor = ResolvedIdentity(principal, human, f"bind-{speaker_id}", 1, 1)
    binding = RoleBinding(scope, role, revision=1)
    return TaskContext(actor, binding, group_audience(scope, human))


class _StubEvent:
    def __init__(self, *, message_id: str = "msg-cur", group_id: str = "group-1001", sender_id: str = "10001", parts=(), raw_segments=()):
        self._extras: dict = {}
        self.unified_msg_origin = f"aiocqhttp:GroupMessage:{group_id}"
        self.platform_meta = NS(id="aiocqhttp", name="aiocqhttp")
        self.message_obj = NS(
            message_id=message_id,
            group_id=group_id,
            self_id="99999",
            sender=NS(user_id=sender_id, nickname="春希"),
            message=list(parts),
            raw_message={
                "post_type": "message",
                "message_type": "group",
                "self_id": 99999,
                "user_id": int(sender_id) if sender_id.isdigit() else sender_id,
                "group_id": group_id,
                "message_id": message_id,
                "sender": {"user_id": sender_id, "card": "北原春希", "nickname": "春希", "role": "member"},
                "message": list(raw_segments),
            },
        )

    def get_extra(self, key, default=None):
        return self._extras.get(key, default)

    def set_extra(self, key, value):
        self._extras[key] = value

    def get_sender_name(self):
        return "北原春希"


class GroupLurkingContextTests(unittest.TestCase):
    def setUp(self) -> None:
        clear_active_performance_plan()
        self.addCleanup(clear_active_performance_plan)

    def test_a_pre_upgrade_sqlite_auto_migration_zero_data_loss(self) -> None:
        with TemporaryDirectory(prefix="ctx-upgrade-") as tmp:
            root = Path(tmp)
            with StorageRuntime.open(data_root=root, installation_id="inst-upgrade") as runtime:
                with runtime.transaction() as conn:
                    conn.execute(
                        "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                        ("legacy.user.key", json.dumps({"preserved": True, "count": 42})),
                    )
                    conn.execute(
                        """CREATE TABLE group_lurking_messages (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            scope_key TEXT NOT NULL,
                            role_binding_key TEXT NOT NULL,
                            event_id TEXT NOT NULL,
                            kind TEXT NOT NULL CHECK(kind IN ('member', 'bot')),
                            speaker_id TEXT NOT NULL DEFAULT '',
                            text TEXT NOT NULL DEFAULT '',
                            received_at TEXT NOT NULL,
                            UNIQUE(scope_key, role_binding_key, event_id)
                        )"""
                    )
                    conn.execute(
                        """INSERT INTO group_lurking_messages(
                               scope_key, role_binding_key, event_id, kind, speaker_id, text, received_at
                           ) VALUES ('legacy-scope', 'role:r1', 'ev-old-1', 'member', '10001', '升级前的历史群聊', ?)""",
                        (stamp(NOW - timedelta(hours=1)),),
                    )

            with StorageRuntime.open(data_root=root, installation_id="inst-upgrade") as runtime:
                ensure_group_lurking_schema(runtime)
                ensure_group_lurking_schema(runtime)

                meta = runtime.read_one("SELECT value FROM runtime_metadata WHERE key = 'legacy.user.key'", ())
                self.assertIsNotNone(meta)
                self.assertEqual(json.loads(meta["value"]), {"preserved": True, "count": 42})

                old_row = runtime.read_one(
                    f"SELECT text, route_key, window_key, components_json, withdrawn FROM {LURKING_TABLE} WHERE event_id = 'ev-old-1'",
                    (),
                )
                self.assertIsNotNone(old_row)
                self.assertEqual(old_row["text"], "升级前的历史群聊")
                self.assertEqual(old_row["withdrawn"], 0)
                self.assertEqual(old_row["components_json"], "{}")

    def test_b_incremental_5_120_500_restart_and_no_4500_truncation(self) -> None:
        with TemporaryDirectory(prefix="ctx-lurk-") as tmp:
            root = Path(tmp)
            ctx = _make_group_context("inst-lurk")
            with StorageRuntime.open(data_root=root, installation_id="inst-lurk") as runtime:
                buf = GroupLurkingBuffer(runtime)

                for i in range(10):
                    buf.record_member_message(
                        ctx,
                        event_id=f"pre-{i}",
                        speaker_id="10001",
                        speaker_name="春希",
                        text=f"回复前旧消息 {i}",
                        received_at=NOW - timedelta(minutes=60 - i),
                    )
                buf.record_bot_reply(
                    ctx,
                    event_id="bot-turn-1",
                    message_id="bot-msg-1",
                    text="我刚才回复过了",
                    received_at=NOW - timedelta(minutes=45),
                )

                for i in range(5):
                    buf.record_member_message(
                        ctx,
                        event_id=f"inc5-{i}",
                        speaker_id=f"2000{i}",
                        speaker_name=f"群友{i}",
                        text=f"五条新消息中的第 {i + 1} 条",
                        received_at=NOW - timedelta(minutes=40 - i),
                    )
                res5 = buf.render_incremental_context(ctx, at=NOW, inject_max_messages=300)
                self.assertEqual(res5.total_injected, 5)
                self.assertEqual(len(res5.earlier_lines), 0)
                self.assertEqual(len(res5.recent_lines), 5)
                self.assertNotIn("回复前旧消息", res5.text)

                buf.record_bot_reply(
                    ctx,
                    event_id="bot-turn-2",
                    message_id="bot-msg-2",
                    text="收到这五条了",
                    received_at=NOW - timedelta(minutes=30),
                )
                for i in range(120):
                    buf.record_member_message(
                        ctx,
                        event_id=f"inc120-{i}",
                        speaker_id=f"30{i % 10:03d}",
                        speaker_name=f"讨论者{i % 10}",
                        text=f"第一百二十段讨论#{i:03d}：" + ("这是一段完整的自然群聊发言绝对不能被静默截断。" * 4),
                        received_at=NOW - timedelta(minutes=29) + timedelta(seconds=i * 10),
                    )
                res120 = buf.render_incremental_context(ctx, at=NOW, inject_max_messages=300)
                self.assertEqual(res120.total_injected, 120)
                self.assertEqual(len(res120.earlier_lines), 100)
                self.assertEqual(len(res120.recent_lines), 20)
                self.assertGreater(len(res120.text), 8000, "Must NOT apply a hidden 4,500-char truncation!")
                self.assertIn("第一百二十段讨论#000", res120.text)
                self.assertIn("第一百二十段讨论#119", res120.text)
                self.assertNotIn("五条新消息", res120.text)

                night_now = NOW + timedelta(hours=9)
                buf.record_bot_reply(
                    ctx,
                    event_id="bot-turn-3",
                    message_id="bot-msg-3",
                    text="晚安大家",
                    received_at=NOW + timedelta(minutes=5),
                )
                base_night = NOW + timedelta(minutes=15)
                for i in range(500):
                    buf.record_member_message(
                        ctx,
                        event_id=f"night-{i}",
                        speaker_id=f"40{i % 8:03d}",
                        speaker_name=f"夜猫{i % 8}",
                        text=f"隔夜热聊消息#{i:03d}",
                        received_at=base_night + timedelta(seconds=i * 45),
                        persist_max_messages=700,
                    )

            with StorageRuntime.open(data_root=root, installation_id="inst-lurk") as runtime2:
                buf2 = GroupLurkingBuffer(runtime2)
                res500 = buf2.render_incremental_context(ctx, at=night_now, inject_max_messages=300)
                self.assertEqual(res500.total_injected, 300)
                self.assertEqual(len(res500.earlier_lines), 280)
                self.assertEqual(len(res500.recent_lines), 20)
                self.assertNotIn("隔夜热聊消息#199", res500.text)
                self.assertIn("隔夜热聊消息#200", res500.text)
                self.assertIn("隔夜热聊消息#499", res500.text)
                older_lookup = buf2.lookup_message_by_id(ctx, "night-50", at=night_now)
                self.assertIsNotNone(older_lookup)
                self.assertEqual(older_lookup.text, "隔夜热聊消息#050")

    def test_b2_tuning_smart_defaults_and_manual_override_precedence(self) -> None:
        with TemporaryDirectory(prefix="ctx-cfg-") as tmp:
            with StorageRuntime.open(data_root=Path(tmp), installation_id="inst-cfg") as runtime:
                ctx = _make_group_context("inst-cfg")
                turbo_plan = resolve_performance_plan(
                    {"profile": "turbo"}, total_memory_bytes=24 * (1024 ** 3), cpu_count=16, is_32bit=False
                )
                set_active_performance_plan(turbo_plan)
                effective_auto = group_participation_settings(runtime, ctx)
                self.assertEqual(effective_auto["group_lurking_persist_max_messages"], 2500)
                self.assertEqual(effective_auto["group_lurking_inject_max_messages"], 600)

                owner = GroupParticipationConfigurationOwner(runtime)
                target = ConfigTarget("inst-cfg", ConfigLayer.WINDOW, ctx.role_binding.role, ctx.scope)
                owner.write(
                    target,
                    gp_configuration_fields(),
                    changes={
                        f"{CONFIG_GROUP}.group_lurking_persist_max_messages": 4200,
                        f"{CONFIG_GROUP}.group_lurking_inject_max_messages": 888,
                    },
                    reset=(),
                    expected_revision=0,
                    observed_at=NOW,
                )
                effective_manual = group_participation_settings(runtime, ctx)
                self.assertEqual(effective_manual["group_lurking_persist_max_messages"], 4200)
                self.assertEqual(effective_manual["group_lurking_inject_max_messages"], 888)

    def test_c_lossless_components_older_reply_lookup_zero_dup_at_zero_guessed_arrows(self) -> None:
        with TemporaryDirectory(prefix="ctx-comp-") as tmp:
            with StorageRuntime.open(data_root=Path(tmp), installation_id="inst-comp") as runtime:
                ctx = _make_group_context("inst-comp")
                buf = GroupLurkingBuffer(runtime)

                buf.record_member_message(
                    ctx,
                    event_id="m-ancient",
                    message_id="m-ancient",
                    speaker_id="10001",
                    speaker_name="春希",
                    text="下周六晚七点在轻音部排练",
                    received_at=NOW - timedelta(minutes=50),
                )
                for i in range(25):
                    buf.record_member_message(
                        ctx,
                        event_id=f"fill-{i}",
                        message_id=f"fill-{i}",
                        speaker_id="10002",
                        speaker_name="雪菜",
                        text=f"日常闲聊 {i}",
                        received_at=NOW - timedelta(minutes=45) + timedelta(seconds=i * 30),
                    )

                raw_segments = [
                    {"type": "reply", "data": {"id": "fill-24"}},
                    {"type": "at", "data": {"qq": "10001", "name": "春希"}},
                    {"type": "at", "data": {"qq": "10002", "name": "雪菜"}},
                    {"type": "at", "data": {"qq": "all"}},
                    {"type": "text", "data": {"text": "收到 @雪菜 看看这些资料"}},
                    {"type": "image", "data": {"url": "https://example.com/p.png", "file": "abcdef0123456789abcdef0123456789.png"}},
                    {"type": "record", "data": {"duration": 8}},
                    {"type": "video", "data": {"duration": 15, "file": "rehearsal.mp4"}},
                    {"type": "forward", "data": {"id": "fwd-1"}},
                    {"type": "json", "data": {"data": json.dumps({"prompt": "[B站]", "meta": {"news": {"title": "白色相簿音乐会", "desc": "完整排练录像"}}})}},
                    {"type": "file", "data": {"name": "score_v2.pdf", "file_size": 102400}},
                    {"type": "face", "data": {"id": "14", "summary": "微笑"}},
                ]
                native_parts = [
                    Reply(id="fill-24", sender_id="10002", sender_nickname="雪菜", message_str="日常闲聊 24"),
                    Plain("收到 @雪菜 看看这些资料"),
                ]
                ev = _StubEvent(message_id="m-rich", sender_id="10003", parts=native_parts, raw_segments=raw_segments)
                ev.set_extra("_hear_voice_transcript", "大家记得带琴谱")
                comps, _ = extract_lossless_group_components(
                    ev,
                    "99999",
                    parsed_forwards={"cards": [{"id": 1}, {"id": 2}], "combined_text": "排练日程确认"},
                )
                comps["images"][0]["caption"] = "黑色三角钢琴和乐谱架"
                buf.record_member_message(
                    ctx,
                    event_id="m-rich",
                    message_id="m-rich",
                    speaker_id="10003",
                    speaker_name="武也",
                    text="收到 @雪菜 看看这些资料",
                    reply_to_id="fill-24",
                    components=comps,
                    received_at=NOW - timedelta(minutes=2),
                )

                buf.record_member_message(
                    ctx,
                    event_id="m-quote-old",
                    message_id="m-quote-old",
                    speaker_id="10004",
                    speaker_name="依绪",
                    text="那我提前十分钟到",
                    reply_to_id="m-ancient",
                    components={"plain_text": "那我提前十分钟到", "reply": {"reply_to_message_id": "m-ancient"}},
                    received_at=NOW - timedelta(minutes=1),
                )

                buf.record_member_message(
                    ctx,
                    event_id="m-plain",
                    message_id="m-plain",
                    speaker_id="10005",
                    speaker_name="朋",
                    text="今天天气真好啊",
                    received_at=NOW - timedelta(seconds=20),
                )

                rendered = buf.render_incremental_context(ctx, at=NOW, inject_max_messages=300)
                rich_line = next(line for line in rendered.recent_lines if "武也(*0003)" in line)
                self.assertRegex(rich_line, r"武也\(\*0003\) 回复 m\d+\(雪菜\)")
                self.assertIn("@春希", rich_line)
                self.assertIn("@全体成员", rich_line)
                self.assertEqual(rich_line.count("@雪菜"), 1)
                self.assertIn("[图片: 黑色三角钢琴和乐谱架]", rich_line)
                self.assertIn("[语音 8s: 大家记得带琴谱]", rich_line)
                self.assertIn("[视频 15s: rehearsal.mp4]", rich_line)
                self.assertIn("[合并转发(2条): 排练日程确认]", rich_line)
                self.assertIn("[卡片: 白色相簿音乐会 - 完整排练录像]", rich_line)
                self.assertIn("[文件: score_v2.pdf]", rich_line)
                self.assertIn("[表情: 微笑]", rich_line)

                old_quote_line = next(line for line in rendered.recent_lines if "依绪(*0004)" in line)
                self.assertIn("回复 春希(「下周六晚七点在轻音部排练」)", old_quote_line)

                plain_line = next(line for line in rendered.recent_lines if "朋(*0005)" in line)
                self.assertNotIn("回复", plain_line)
                self.assertNotIn("->", plain_line)
                self.assertNotIn("→", plain_line)

    def test_d_recall_reset_and_cross_group_isolation(self) -> None:
        with TemporaryDirectory(prefix="ctx-iso-") as tmp:
            with StorageRuntime.open(data_root=Path(tmp), installation_id="inst-iso") as runtime:
                ctx_a = _make_group_context("inst-iso", group_id="group-A", role_id="role-alpha")
                ctx_b = _make_group_context("inst-iso", group_id="group-B", role_id="role-alpha")
                ctx_a_other_role = _make_group_context("inst-iso", group_id="group-A", role_id="role-beta")

                buf = GroupLurkingBuffer(runtime)
                buf.record_member_message(ctx_a, event_id="100", message_id="100", speaker_id="10001", speaker_name="A君", text="A群秘密消息", received_at=NOW - timedelta(minutes=10))
                buf.record_member_message(ctx_b, event_id="100", message_id="100", speaker_id="20001", speaker_name="B君", text="B群正常消息", received_at=NOW - timedelta(minutes=10))
                buf.record_member_message(ctx_a_other_role, event_id="101", message_id="101", speaker_id="10001", speaker_name="A君", text="另一角色消息", received_at=NOW - timedelta(minutes=9))

                recall_a = MessageRecall.from_scope(ctx_a.scope, "100", "10001")
                buf.withdraw_message(recall_a)

                self.assertEqual(buf.render_incremental_context(ctx_a, at=NOW).total_injected, 0)
                res_b = buf.render_incremental_context(ctx_b, at=NOW)
                self.assertEqual(res_b.total_injected, 1)
                self.assertIn("B群正常消息", res_b.text)
                self.assertNotIn("A群秘密消息", res_b.text)
                self.assertNotIn("另一角色消息", buf.render_incremental_context(ctx_a, at=NOW).text)

                buf.record_member_message(ctx_a, event_id="pre-reset", message_id="pre-reset", speaker_id="10001", text="重置前不能看", received_at=NOW - timedelta(minutes=5))
                win_a = ConversationWindow.from_scope(ctx_a.scope)
                reset_window(runtime, win_a, reset_id="reset-1", at=NOW - timedelta(minutes=2))
                buf.reset_window(win_a, reset_at=stamp(NOW - timedelta(minutes=2)))

                buf.record_member_message(ctx_a, event_id="post-reset", message_id="post-reset", speaker_id="10001", text="重置后的新聊天", received_at=NOW - timedelta(minutes=1))
                after_reset = buf.render_incremental_context(ctx_a, at=NOW)
                self.assertEqual(after_reset.total_injected, 1)
                self.assertIn("重置后的新聊天", after_reset.text)
                self.assertNotIn("重置前不能看", after_reset.text)
                self.assertEqual(buf.render_incremental_context(ctx_b, at=NOW).total_injected, 1)

    def test_e_zone_ab_byte_identical_kv_cache_invariance_and_icl_dedup(self) -> None:
        async def _run():
            initial_system = "你是角色A，静态人设与规则保持完全稳定。"
            initial_contexts = [
                {"role": "user", "content": "昨天练琴了吗？"},
                {"role": "assistant", "content": "练了两小时。"},
            ]
            ctx_snapshot = json.dumps(initial_contexts, ensure_ascii=False)

            ev = _StubEvent()
            req = NS(
                system_prompt=initial_system,
                contexts=list(initial_contexts),
                prompt="大家在聊什么？",
                extra_user_content_parts=[],
                image_urls=[],
                audio_urls=[],
            )
            prepared = {
                "channel": "group",
                "native_input": NS(text="大家在聊什么？", group_message_text="大家在聊什么？"),
                "group_lurking_context": f"{LURKING_ZONE_C_HEADER}\n[09:00][m1][春希(*0001)] 早上好",
            }
            ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prepared})

            await inject_core_reply_perception_context(ev, req)
            self.assertEqual(req.system_prompt, initial_system)
            self.assertEqual(json.dumps(req.contexts, ensure_ascii=False), ctx_snapshot)
            lurking_parts_t1 = [p for p in req.extra_user_content_parts if LURKING_ZONE_C_HEADER in str(getattr(p, "text", ""))]
            self.assertEqual(len(lurking_parts_t1), 1)

            prepared["group_lurking_context"] = f"{LURKING_ZONE_C_HEADER}\n[09:00][m1][春希(*0001)] 早上好\n[09:05][m2][雪菜(*0002)] 带早餐了"
            await inject_core_reply_perception_context(ev, req)
            self.assertEqual(req.system_prompt, initial_system)
            self.assertEqual(json.dumps(req.contexts, ensure_ascii=False), ctx_snapshot)
            lurking_parts_t2 = [p for p in req.extra_user_content_parts if LURKING_ZONE_C_HEADER in str(getattr(p, "text", ""))]
            self.assertEqual(len(lurking_parts_t2), 1)
            self.assertIn("带早餐了", lurking_parts_t2[0].text)

            icl_req = NS(
                system_prompt="static-zone-a",
                contexts=[{"role": "user", "content": "hi"}],
                extra_user_content_parts=[
                    TextPart(
                        text=(
                            "<system_reminder>You are in a group chat. Belows are group chat context after your last reply:\n"
                            "--- BEGIN CONTEXT ---\n"
                            "Alice: 看这个 [Image: 一只正在弹吉他的白猫]\n"
                            "--- END CONTEXT ---</system_reminder>"
                        )
                    ),
                    TextPart(text=f"{LURKING_ZONE_C_HEADER}\n[10:00][m1][Alice(*0001)] 看这个").mark_as_temp(),
                ],
            )
            dedup_res = dedupe_host_group_icl_parts(icl_req, enabled=True)
            self.assertEqual(dedup_res["stripped"], 1)
            self.assertIn("一只正在弹吉他的白猫", dedup_res["extracted_captions"])
            joined_parts = "\n".join(str(getattr(p, "text", "")) for p in icl_req.extra_user_content_parts)
            self.assertNotIn("<system_reminder>", joined_parts)
            self.assertIn("一只正在弹吉他的白猫", joined_parts)
            self.assertEqual(icl_req.system_prompt, "static-zone-a")

        asyncio.run(_run())

    def test_tuning_context_media_bool_and_threshold(self) -> None:
        GIB = 1024 ** 3
        plan_12g = resolve_performance_plan({"profile": "auto"}, total_memory_bytes=12 * GIB, cpu_count=8, is_32bit=False)
        plan_13g = resolve_performance_plan({"profile": "auto"}, total_memory_bytes=13 * GIB, cpu_count=8, is_32bit=False)
        self.assertEqual(plan_12g.resolved_profile, "balanced")
        self.assertEqual(plan_13g.resolved_profile, "turbo")

        plan_bool = resolve_performance_plan(
            {"profile": "balanced", "overrides": {"group_lurking_history_enabled": True}},
            total_memory_bytes=8 * GIB,
            cpu_count=4,
            is_32bit=False,
            strict=True,
        )
        self.assertIs(plan_bool.values["group_lurking_history_enabled"], True)

        with self.assertRaises(ValueError):
            resolve_performance_plan(
                {"profile": "balanced", "overrides": {"group_lurking_history_enabled": "yes"}},
                strict=True,
            )

        ctrl = NS(
            config={"performance": {"profile": "turbo", "overrides": {"group_lurking_history_enabled": True}}},
            runtime=None,
            session=None,
            last_session=None,
        )
        plan_applied, applied = apply_host_performance_tuning(ctrl, total_memory_bytes=32 * GIB, cpu_count=16, is_32bit=False)
        self.assertIs(applied["group_lurking_history_enabled"], True)
        self.assertEqual(plan_applied.values["group_lurking_persist_max_messages"], 2500)

    def test_multiplatform_opt_in_defaults_and_graceful_degradation(self) -> None:
        self.assertIs(CONFIG_DEFAULTS["group_lurking_history_enabled"], False)
        main_src = (Path(__file__).resolve().parents[1] / "main.py").read_text(encoding="utf-8")
        self.assertNotIn('gp_vals.get("group_lurking_history_enabled", True)', main_src)
        self.assertIn('gp_vals.get("group_lurking_history_enabled", False)', main_src)
        self.assertIn("dedupe_enabled = False", main_src)

        for prof, exp_persist, exp_inject in (("eco", 300, 120), ("balanced", 700, 300), ("turbo", 2500, 600)):
            plan = resolve_performance_plan({"profile": prof}, total_memory_bytes=16 * (1024 ** 3), cpu_count=8, is_32bit=False)
            self.assertIs(plan.values["group_lurking_history_enabled"], False, f"{prof} must default opt-in lurking=False")
            self.assertEqual(plan.values["group_lurking_persist_max_messages"], exp_persist)
            self.assertEqual(plan.values["group_lurking_inject_max_messages"], exp_inject)

        class _GenericAt:
            user_id = "tg_998877"
            name = "Haruki"

        class _GenericReply:
            message_id = "dc-msg-42"
            sender_id = "dc_112233"

        _GenericAt.__name__ = "At"
        _GenericReply.__name__ = "Reply"

        multiplatform_ev = NS(
            message_obj=NS(message=[_GenericAt(), _GenericReply()], raw_message={}),
        )
        comp, targets = extract_lossless_group_components(multiplatform_ev, "tg_bot_1")
        self.assertEqual(comp["mentions"][0]["target_id"], "tg_998877")
        self.assertEqual(comp["reply"]["reply_to_message_id"], "dc-msg-42")
        self.assertEqual(comp["reply"]["quoted_sender_id"], "dc_112233")
        self.assertEqual(targets, ())

    def test_qq_face_preservation_and_bot_stage_cue_sanitization(self) -> None:
        self.assertEqual(format_qq_face_marker({"id": "13"}), "[QQ表情:呲牙#13]")
        self.assertEqual(format_qq_face_marker({"id": "478"}), "[QQ表情:478]")
        self.assertEqual(format_qq_face_marker({"id": "999", "summary": "[捂脸]"}), "[QQ表情:捂脸#999]")
        self.assertEqual(format_qq_face_marker({}), "[表情]")

        event = NS(
            message_obj=NS(
                raw_message={
                    "message": [
                        {"type": "reply", "data": {"id": "2000001"}},
                        {"type": "face", "data": {"id": "478"}},
                        {"type": "at", "data": {"qq": "1000001"}},
                    ]
                },
                message=[
                    NS(type="Reply", id="2000001", chain=[NS(type="Plain", text="看着就冷")]),
                    NS(type="Face", id="478"),
                    NS(type="At", qq="1000001"),
                ],
                self_id="1000001",
            ),
        )
        route = NS(account_id="1000001")
        self.assertIn("[QQ表情:478]", NativeGroupBridge._text_only_parts(event, route))
        mentions_text = group_message_text(event, "1000001")
        self.assertIn("[QQ表情:478]", mentions_text)
        self.assertIn("<提及自己>", mentions_text)

        raw_bot = "<pc_instr>语气懒洋洋</pc_instr>还没呢 [気だるげに]まだだよ。[pause] [whisper]有点困"
        cleaned = sanitize_bot_lurking_text(raw_bot)
        self.assertNotIn("[気だるげに]", cleaned)
        self.assertNotIn("[pause]", cleaned)
        self.assertNotIn("[whisper]", cleaned)
        self.assertNotIn("<pc_instr>", cleaned)
        self.assertIn("还没呢", cleaned)

        msg_with_record = NS(chain=[
            NS(type="Plain", text="还没呢"),
            NS(type="Record", file="voice.amr", text="[気だるげに]まだだよ。[pause]"),
        ])
        self.assertEqual(_extract_sent_text(msg_with_record), "还没呢")

    def test_companion_v2_domain_has_zero_astrbot_imports(self) -> None:
        root = Path(__file__).resolve().parents[1]
        domain_root = root / "companion_v2"
        adapter_root = domain_root / "adapters" / "astrbot"
        astrbot_offenders: list[str] = []
        for py_file in sorted(domain_root.rglob("*.py")):
            if adapter_root in py_file.parents or py_file == adapter_root:
                continue
            tree = ast.parse(py_file.read_text(encoding="utf-8-sig"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name == "astrbot" or alias.name.startswith("astrbot."):
                            astrbot_offenders.append(f"{py_file.relative_to(root)}: import {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    if node.module == "astrbot" or node.module.startswith("astrbot."):
                        astrbot_offenders.append(f"{py_file.relative_to(root)}: from {node.module}")
        self.assertEqual(astrbot_offenders, [])

        # All companion_v2 modules owned/modified by this PR must have 0 astrbot AND 0 astrbot_host imports.
        pr_domain_files = (
            "companion_v2/storage/group_lurking_schema.py",
            "companion_v2/conversation/group_lurking_buffer.py",
            "companion_v2/conversation/group_view_rhythm.py",
            "companion_v2/conversation/group_admission.py",
            "companion_v2/conversation/native_participation.py",
            "companion_v2/conversation/participation.py",
            "companion_v2/conversation/voice_markup.py",
            "companion_v2/host/application.py",
            "companion_v2/storage/tuning_config.py",
            "companion_v2/storage/sqlite_tuning.py",
        )
        host_offenders: list[str] = []
        for rel in pr_domain_files:
            py_file = root / rel
            tree = ast.parse(py_file.read_text(encoding="utf-8-sig"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name.split(".", 1)[0] in ("astrbot", "astrbot_host"):
                            host_offenders.append(f"{rel}: import {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    if node.module.split(".", 1)[0] in ("astrbot", "astrbot_host"):
                        host_offenders.append(f"{rel}: from {node.module}")
        self.assertEqual(host_offenders, [])

    def test_opt_in_gating_and_high_persist_retention_on_bot_reply(self) -> None:
        from companion_v2.conversation.group_admission import GroupReplyAdmission

        with TemporaryDirectory(prefix="ctx-optin-") as tmp:
            with StorageRuntime.open(data_root=Path(tmp), installation_id="inst-optin") as runtime:
                ctx = _make_group_context("inst-optin")
                stub_messages = NS(
                    runtime=runtime,
                    group_context=NS(authorize=lambda *a, **kw: None),
                    tasks=NS(now=lambda: NOW),
                    recalls=NS(recalled=lambda *a, **kw: False),
                )
                admission = GroupReplyAdmission(stub_messages)

                # Default persist_lurking=False does not create lurking table.
                admission.observe(ctx, text="hello", speaker_id="10001", received_at=NOW, event_id="ev-def")
                admission.record_core_reply(ctx, "ev-def", reason="mention", mentioned=True, instruction="sys", at=NOW)
                admission.mark_core_reply(
                    ctx, "ev-def", stage="send_returned", at=NOW + timedelta(seconds=2),
                    platform_ids=("bot-m-1",), text="hi there",
                )
                admission.observations.clear()
                items, _ = admission.native_participation_history(ctx, "sys", at=NOW + timedelta(seconds=5))
                self.assertEqual(items, ())
                table_row = runtime.read_one(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name = ?",
                    (LURKING_TABLE,),
                )
                self.assertIsNone(table_row, "lurking table must not be created when group_lurking_history_enabled=False")

                # Enable lurking with persist_max_messages=1200; bot reply must NOT truncate rows 701..850!
                owner = GroupParticipationConfigurationOwner(runtime)
                target = ConfigTarget("inst-optin", ConfigLayer.WINDOW, ctx.role_binding.role, ctx.scope)
                owner.write(
                    target,
                    gp_configuration_fields(),
                    changes={
                        f"{CONFIG_GROUP}.group_lurking_history_enabled": True,
                        f"{CONFIG_GROUP}.group_lurking_persist_max_messages": 1200,
                    },
                    reset=(),
                    expected_revision=0,
                    observed_at=NOW,
                )
                for i in range(850):
                    admission.lurking_buffer.record_member_message(
                        ctx,
                        event_id=f"m-{i:04d}",
                        message_id=f"m-{i:04d}",
                        speaker_id="10001",
                        text=f"msg #{i}",
                        received_at=NOW + timedelta(seconds=i),
                        persist_max_messages=1200,
                    )
                admission.record_core_reply(ctx, "ev-ret", reason="mention", mentioned=True, instruction="sys", at=NOW + timedelta(seconds=900))
                admission.mark_core_reply(
                    ctx, "ev-ret", stage="send_returned", at=NOW + timedelta(seconds=901),
                    platform_ids=("bot-m-2",), text="reply ok",
                )
                row_count = runtime.read_one(f"SELECT COUNT(*) AS cnt FROM {LURKING_TABLE}", ())["cnt"]
                self.assertEqual(row_count, 851, "bot reply must preserve configured persist_max_messages=1200")

    def test_observe_early_async_offloads_to_worker_thread_and_retries_busy(self) -> None:
        import threading
        from astrbot_host.multi_session import _call_observe_early_async
        from companion_v2.storage.runtime import StorageWriterBusyError

        async def _run():
            loop_tid = threading.get_ident()
            seen_tids: list[int] = []
            attempts = {"n": 0}

            def flaky_observe(ctx, **kwargs):
                seen_tids.append(threading.get_ident())
                attempts["n"] += 1
                if attempts["n"] < 2:
                    raise StorageWriterBusyError("busy")
                return True

            ok = await _call_observe_early_async(flaky_observe, object(), base_delay=0.005, text="hi")
            self.assertTrue(ok)
            self.assertEqual(attempts["n"], 2)
            self.assertTrue(all(tid != loop_tid for tid in seen_tids))

            def always_busy(ctx, **kwargs):
                raise StorageWriterBusyError("still busy")

            res = await _call_observe_early_async(always_busy, object(), max_attempts=2, base_delay=0.005, text="hi")
            self.assertIs(res, False)

        asyncio.run(_run())

    def test_upsert_preserves_media_refs_and_multi_image_slot_caption_isolation(self) -> None:
        with TemporaryDirectory(prefix="ctx-slot-") as tmp:
            with StorageRuntime.open(data_root=Path(tmp), installation_id="inst-slot") as runtime:
                ctx_a = _make_group_context("inst-slot", role_id="role-alpha")
                ctx_b = _make_group_context("inst-slot", role_id="role-beta")
                buf = GroupLurkingBuffer(runtime)

                two_imgs = {
                    "plain_text": "看这两张图",
                    "images": [
                        {"slot_index": 0, "sha256": "", "md5": "", "is_sticker": False, "is_animated": False},
                        {"slot_index": 1, "sha256": "", "md5": "", "is_sticker": False, "is_animated": False},
                    ],
                }
                buf.record_member_message(
                    ctx_a, event_id="multi-1", message_id="multi-1", speaker_id="10001",
                    text="看这两张图", components=two_imgs, received_at=NOW,
                )
                buf.record_member_message(
                    ctx_b, event_id="multi-1", message_id="multi-1", speaker_id="10001",
                    text="看这两张图", components=two_imgs, received_at=NOW,
                )

                # Slot-scoped caption update must ONLY touch slot 0, never slot 1!
                updated = buf.update_media_caption(
                    caption="一只橘猫",
                    sha256="a" * 64,
                    md5="1" * 32,
                    scope_key=ctx_a.scope.key,
                    message_id="multi-1",
                    slot_index=0,
                )
                self.assertEqual(updated, 2)

                # Duplicate upsert with fresh empty hashes must preserve backfilled media_refs_json!
                buf.record_member_message(
                    ctx_a, event_id="multi-1", message_id="multi-1", speaker_id="10001",
                    text="看这两张图", components=two_imgs, received_at=NOW,
                )
                rec = buf.lookup_message_by_id(ctx_a, "multi-1", at=NOW + timedelta(seconds=1))
                self.assertIsNotNone(rec)
                self.assertEqual(rec.components["images"][0]["caption"], "一只橘猫")
                self.assertEqual(rec.components["images"][0]["sha256"], "a" * 64)
                self.assertEqual(rec.components["images"][1]["caption"], "")
                self.assertEqual(rec.components["images"][1]["sha256"], "")
                self.assertEqual(rec.media_refs[0]["caption"], "一只橘猫")
                self.assertEqual(rec.media_refs[0]["sha256"], "a" * 64)
                self.assertEqual(rec.media_refs[1]["caption"], "")

                # bind_media_hashes updates all role partitions sharing scope_key.
                bound = buf.bind_media_hashes(
                    scope_key=ctx_a.scope.key, message_id="multi-1", slot_index=1,
                    sha256="b" * 64, md5="2" * 32,
                )
                self.assertTrue(bound)
                rec_a = buf.lookup_message_by_id(ctx_a, "multi-1", at=NOW + timedelta(seconds=1))
                rec_b = buf.lookup_message_by_id(ctx_b, "multi-1", at=NOW + timedelta(seconds=1))
                self.assertEqual(rec_a.components["images"][1]["sha256"], "b" * 64)
                self.assertEqual(rec_b.components["images"][1]["sha256"], "b" * 64)

    def test_batch_older_quote_lookup_sticker_summary_and_non_mutating_icl_dedup(self) -> None:
        with TemporaryDirectory(prefix="ctx-batch-") as tmp:
            with StorageRuntime.open(data_root=Path(tmp), installation_id="inst-batch") as runtime:
                ctx = _make_group_context("inst-batch")
                buf = GroupLurkingBuffer(runtime)
                for idx in range(3):
                    buf.record_member_message(
                        ctx, event_id=f"old-{idx}", message_id=f"old-{idx}",
                        speaker_id="10001", speaker_name="用户甲", text=f"旧内容{idx}",
                        received_at=NOW - timedelta(minutes=60 - idx),
                    )
                for idx in range(22):
                    buf.record_member_message(
                        ctx, event_id=f"mid-{idx}", message_id=f"mid-{idx}",
                        speaker_id="10002", speaker_name="用户乙", text=f"过渡{idx}",
                        received_at=NOW - timedelta(minutes=40) + timedelta(seconds=idx * 10),
                    )
                for idx in range(3):
                    buf.record_member_message(
                        ctx, event_id=f"q-{idx}", message_id=f"q-{idx}",
                        speaker_id="10003", speaker_name="用户丙", text=f"回应旧内容{idx}",
                        reply_to_id=f"old-{idx}",
                        components={"plain_text": f"回应旧内容{idx}", "reply": {"reply_to_message_id": f"old-{idx}"}},
                        received_at=NOW - timedelta(minutes=2) + timedelta(seconds=idx * 5),
                    )
                single_calls = {"n": 0}
                orig_single = buf.lookup_message_by_id

                def _counting_single(*a, **kw):
                    single_calls["n"] += 1
                    return orig_single(*a, **kw)

                buf.lookup_message_by_id = _counting_single  # type: ignore[method-assign]
                rendered = buf.render_incremental_context(ctx, at=NOW, inject_max_messages=25)
                self.assertEqual(single_calls["n"], 0, "older quotes must use batched lookup_messages_by_ids")
                self.assertIn("旧内容0", rendered.text)
                self.assertIn("旧内容2", rendered.text)

                # Sticker summary is preserved by extract_lossless_group_components.
                ev = _StubEvent(
                    message_id="m-stk",
                    raw_segments=[{"type": "image", "data": {"url": "https://example.com/s.png", "sub_type": 1, "summary": "[猫猫叹气]"}}],
                )
                comps, _ = extract_lossless_group_components(ev, "99999")
                self.assertEqual(comps["images"][0]["summary"], "[猫猫叹气]")

                # dedupe_host_group_icl_parts must not mutate the original TextPart in-place.
                orig_text = (
                    "保留前缀\n"
                    "<system_reminder>You are in a group chat. Belows are group chat context after your last reply:\n"
                    "Alice: hi\n</system_reminder>"
                )
                orig_part = TextPart(text=orig_text)
                req = NS(extra_user_content_parts=[orig_part])
                dedupe_host_group_icl_parts(req, enabled=True)
                self.assertEqual(orig_part.text, orig_text)
                self.assertIsNot(req.extra_user_content_parts[0], orig_part)
                self.assertEqual(req.extra_user_content_parts[0].text, "保留前缀")

                # render_incremental_context reuses preloaded records without a second SQLite read.
                read_calls = {"n": 0}
                orig_read = buf.read_incremental_lurking_messages

                def _counting_read(*a, **kw):
                    read_calls["n"] += 1
                    return orig_read(*a, **kw)

                buf.read_incremental_lurking_messages = _counting_read  # type: ignore[method-assign]
                pre = buf.read_incremental_lurking_messages(ctx, at=NOW, inject_max_messages=25)
                self.assertEqual(read_calls["n"], 1)
                rendered_pre = buf.render_incremental_context(ctx, at=NOW, inject_max_messages=25, preloaded=pre)
                self.assertEqual(read_calls["n"], 1, "preloaded records must avoid a duplicate SQLite read")
                self.assertEqual(rendered_pre.text, rendered.text)


if __name__ == "__main__":
    unittest.main()
