"""Verification for companion-owned lossless group lurking context,
Zone A/B KV-Cache invariance, AstrBot group_icl coexistence, QQ face & stage-cue
sanitization, multi-platform opt-in defaults, and 5-tier context_media tuning.
"""

from __future__ import annotations

import ast
import asyncio
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from tests import astrbot_data_root  # noqa: F401 - Isolate data root before AstrBot imports.

from PIL import Image as PILImage

from astrbot.api.message_components import Image as CompImage, Plain, Reply
from astrbot.core.agent.message import TextPart

from astrbot_host.core_reply_media import (
    _repair_reply_components,
    extract_bare_image_md5,
    is_qq_sticker_segment,
)
from astrbot_host.core_reply_perception import (
    CORE_REPLY_CONTEXT_EXTRA,
    inject_core_reply_perception_context,
)
from astrbot_host.core_reply_tracking import _extract_sent_text
from astrbot_host.extension_bus import CompanionExtensionBus
from astrbot_host.group_vision_runtime import (
    IMAGE_OBSERVATIONS_EXTRA,
    InboundGroupImageTarget,
    QUOTED_CAPTION_FALLBACKS_EXTRA,
    attach_recent_unquoted_group_images_to_request,
    dedupe_host_group_icl_parts,
    emit_companion_image_observations,
    extract_lossless_group_components,
    make_host_vision_caller,
    register_vision_cep_bridge,
    schedule_inbound_group_vision_intake,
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
from companion_v2.conversation.media.vision_cache import (
    DEFAULT_PHOTO_MAX_TOKENS,
    DEFAULT_STICKER_MAX_TOKENS,
    DEFAULT_VISION_MODE,
    GroupVisionCacheService,
    STICKER_CAPTION_PROMPT,
    compute_md5,
    compute_sha256,
)
from companion_v2.conversation.participation import (
    CONFIG_DEFAULTS,
    CONFIG_GROUP,
    GroupParticipation,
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
from companion_v2.storage.vision_cache_schema import (
    ASSETS_TABLE,
    INDEX_TABLE,
    ensure_vision_cache_schema,
)


NOW = datetime(2026, 12, 27, 4, 0, 0, tzinfo=timezone.utc)


def _make_png_bytes(
    color: tuple[int, int, int] = (40, 120, 210),
    size: tuple[int, int] = (900, 600),
    *,
    pattern: str | None = None,
    fmt: str = "PNG",
    quality: int = 92,
) -> bytes:
    if pattern is not None:
        img = PILImage.new("RGB", (64, 64))
        px = img.load()
        for y in range(64):
            for x in range(64):
                if pattern == "gradient":
                    v = int(128 + 100 * ((x % 16) < 8) - 60 * ((y % 12) < 6) + (x * 3 + y * 5) % 40)
                    px[x, y] = (max(0, min(255, v)), (x * 4 + y * 2) % 256, max(0, min(255, 255 - v)))
                elif pattern == "checker":
                    c = 240 if ((x // 8 + y // 8) % 2 == 0) else 20
                    px[x, y] = (c, (x * 3) % 256, 255 - c)
                elif pattern == "solid_black":
                    px[x, y] = (0, 0, 0)
                elif pattern == "solid_white":
                    px[x, y] = (255, 255, 255)
                else:
                    px[x, y] = ((x * 7) % 256, (y * 5) % 256, 128)
        buf = io.BytesIO()
        img.save(buf, format="JPEG" if fmt.upper() == "JPEG" else "PNG", **({"quality": quality} if fmt.upper() == "JPEG" else {}))
        return buf.getvalue()

    img = PILImage.new("RGB", size, color)
    for x in range(min(200, size[0])):
        for y in range(min(200, size[1])):
            img.putpixel((x, y), ((color[0] + 120) % 256, (color[1] + 80) % 256, (color[2] + 40) % 256))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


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
                ensure_vision_cache_schema(runtime)
                ensure_vision_cache_schema(runtime)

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
                for tbl in (ASSETS_TABLE, INDEX_TABLE):
                    exists = runtime.read_one("SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?", (tbl,))
                    self.assertIsNotNone(exists)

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
            root = Path(tmp)
            with StorageRuntime.open(data_root=root, installation_id="inst-iso") as runtime:
                ctx_a = _make_group_context("inst-iso", group_id="group-A", role_id="role-alpha")
                ctx_b = _make_group_context("inst-iso", group_id="group-B", role_id="role-alpha")
                ctx_a_other_role = _make_group_context("inst-iso", group_id="group-A", role_id="role-beta")

                buf = GroupLurkingBuffer(runtime)
                vcache = GroupVisionCacheService(runtime, thumb_root=root / "thumbs", lurking_buffer=buf, now_fn=lambda: NOW)
                img_bytes = _make_png_bytes((20, 80, 160), (400, 400))

                buf.record_member_message(ctx_a, event_id="100", message_id="100", speaker_id="10001", speaker_name="A君", text="A群秘密消息", received_at=NOW - timedelta(minutes=10))
                buf.record_member_message(ctx_b, event_id="100", message_id="100", speaker_id="20001", speaker_name="B君", text="B群正常消息", received_at=NOW - timedelta(minutes=10))
                buf.record_member_message(ctx_a_other_role, event_id="101", message_id="101", speaker_id="10001", speaker_name="A君", text="另一角色消息", received_at=NOW - timedelta(minutes=9))
                vcache.preserve_image_bytes(ctx_a, img_bytes, message_id="100", speaker_id="10001", received_at=NOW - timedelta(minutes=10))
                vcache.preserve_image_bytes(ctx_b, img_bytes, message_id="100", speaker_id="20001", received_at=NOW - timedelta(minutes=10))

                recall_a = MessageRecall.from_scope(ctx_a.scope, "100", "10001")
                buf.withdraw_message(recall_a)
                vcache.withdraw_message(recall_a)

                self.assertEqual(buf.render_incremental_context(ctx_a, at=NOW).total_injected, 0)
                self.assertEqual(vcache.lookup_recoverable_media(ctx_a, message_id="100", at=NOW), ())
                res_b = buf.render_incremental_context(ctx_b, at=NOW)
                self.assertEqual(res_b.total_injected, 1)
                self.assertIn("B群正常消息", res_b.text)
                self.assertNotIn("A群秘密消息", res_b.text)
                self.assertEqual(len(vcache.lookup_recoverable_media(ctx_b, message_id="100", at=NOW)), 1)
                self.assertNotIn("另一角色消息", buf.render_incremental_context(ctx_a, at=NOW).text)

                buf.record_member_message(ctx_a, event_id="pre-reset", message_id="pre-reset", speaker_id="10001", text="重置前不能看", received_at=NOW - timedelta(minutes=5))
                vcache.preserve_image_bytes(ctx_a, img_bytes, message_id="pre-reset", speaker_id="10001", received_at=NOW - timedelta(minutes=5))
                win_a = ConversationWindow.from_scope(ctx_a.scope)
                reset_window(runtime, win_a, reset_id="reset-1", at=NOW - timedelta(minutes=2))
                reset_at_a = stamp(NOW - timedelta(minutes=2))
                buf.reset_window(win_a, reset_at=reset_at_a)
                vcache.reset_window(win_a, reset_at=reset_at_a)

                buf.record_member_message(ctx_a, event_id="post-reset", message_id="post-reset", speaker_id="10001", text="重置后的新聊天", received_at=NOW - timedelta(minutes=1))
                after_reset = buf.render_incremental_context(ctx_a, at=NOW)
                self.assertEqual(after_reset.total_injected, 1)
                self.assertIn("重置后的新聊天", after_reset.text)
                self.assertNotIn("重置前不能看", after_reset.text)
                self.assertEqual(vcache.lookup_recoverable_media(ctx_a, message_id="pre-reset", at=NOW), ())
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

    def test_f_vision_dedup_unquoted_pixels_tier5_icl_dedup_and_cep_bridge(self) -> None:
        async def _run():
            with TemporaryDirectory(prefix="group-vision-") as tmp:
                root = Path(tmp)
                ctx = _make_group_context("inst-vis")
                with StorageRuntime.open(data_root=root, installation_id="inst-vis") as runtime:
                    buf = GroupLurkingBuffer(runtime)
                    vcache = GroupVisionCacheService(
                        runtime,
                        thumb_root=root / "vision_thumbs",
                        max_concurrency=3,
                        thumb_cache_mb=64,
                        lurking_buffer=buf,
                        now_fn=lambda: NOW,
                    )
                    app = NS(runtime=runtime, vision_cache=vcache, messages=NS(recalls=None))

                    bus = CompanionExtensionBus()
                    ready_events: list[dict] = []
                    bus.subscribe_event("vision.caption.ready", lambda payload: ready_events.append(payload), subscriber_id="test_mc")
                    register_vision_cep_bridge(bus, app)

                    photo_bytes = _make_png_bytes((30, 140, 220), (1200, 800))
                    photo_sha = compute_sha256(photo_bytes)
                    photo_md5 = compute_md5(photo_bytes)
                    sticker_bytes = _make_png_bytes((240, 180, 30), (300, 300))

                    buf.record_member_message(
                        ctx,
                        event_id="img-msg-1",
                        message_id="img-msg-1",
                        speaker_id="10001",
                        speaker_name="春希",
                        components={"images": [{"slot_index": 0, "md5": photo_md5, "is_sticker": False}]},
                        received_at=NOW - timedelta(seconds=60),
                    )
                    asset = vcache.preserve_image_bytes(
                        ctx,
                        photo_bytes,
                        message_id="img-msg-1",
                        speaker_id="10001",
                        is_sticker=False,
                        received_at=NOW - timedelta(seconds=60),
                    )
                    self.assertTrue(asset.thumb_exists)
                    self.assertLessEqual(max(asset.width, asset.height), 640)
                    self.assertEqual(asset.sha256, photo_sha)
                    self.assertEqual(asset.md5, photo_md5)
                    self.assertEqual(len(asset.dhash64), 16)
                    bound_rec = buf.lookup_message_by_id(ctx, "img-msg-1", at=NOW)
                    self.assertIsNotNone(bound_rec)
                    self.assertEqual(bound_rec.components["images"][0]["sha256"], photo_sha)

                    vlm_calls: list[float] = []

                    async def fake_vlm(img_b: bytes, mime: str, prompt: str, timeout_s: float):
                        vlm_calls.append(timeout_s)
                        await asyncio.sleep(0.03)
                        return "黄昏海边的一架黑色三角钢琴，海面泛着橙金色反光", "vision:demo"

                    c1, c2, c3 = await asyncio.gather(
                        vcache.caption_asset(asset, vision_caller=fake_vlm, timeout_seconds=75),
                        vcache.caption_asset(asset, vision_caller=fake_vlm, timeout_seconds=75),
                        vcache.caption_asset(asset, vision_caller=fake_vlm, timeout_seconds=75),
                    )
                    c4 = await vcache.caption_asset(asset, vision_caller=fake_vlm, timeout_seconds=75)
                    self.assertEqual(len(vlm_calls), 1)
                    self.assertEqual(vlm_calls[0], 75.0)
                    self.assertEqual(c1, "黄昏海边的一架黑色三角钢琴，海面泛着橙金色反光")
                    self.assertEqual((c1, c2, c3, c4), (c1, c1, c1, c1))

                    s_asset_1 = vcache.preserve_image_bytes(ctx, sticker_bytes, message_id="st-1", is_sticker=True, received_at=NOW - timedelta(seconds=50))
                    s_asset_2 = vcache.preserve_image_bytes(ctx, sticker_bytes, message_id="st-2", is_sticker=True, received_at=NOW - timedelta(seconds=45))
                    sticker_calls = 0

                    async def fake_sticker_vlm(img_b, mime, prompt, timeout_s):
                        nonlocal sticker_calls
                        sticker_calls += 1
                        return "一只戴着墨镜竖大拇指的橘猫表情包", "vision:demo"

                    sc1 = await vcache.caption_asset(s_asset_1, vision_caller=fake_sticker_vlm, sticker_policy="dedup_once")
                    sc2 = await vcache.caption_asset(s_asset_2, vision_caller=fake_sticker_vlm, sticker_policy="dedup_once")
                    self.assertEqual(sticker_calls, 1)
                    self.assertEqual(sc1, sc2)

                    lurk = buf.render_incremental_context(ctx, at=NOW)
                    self.assertIn("[图片: 黄昏海边的一架黑色三角钢琴，海面泛着橙金色反光]", lurk.text)

                    await asyncio.sleep(0.02)
                    self.assertTrue(any(e.get("sha256") == photo_sha and "三角钢琴" in e.get("caption", "") for e in ready_events))
                    lookup_res = await bus.emit_event("vision.caption.lookup", {"sha256": photo_sha})
                    self.assertTrue(lookup_res["merged"].get("found"))
                    self.assertEqual(lookup_res["merged"].get("dhash64"), asset.dhash64)
                    self.assertIn("三角钢琴", lookup_res["merged"].get("caption", ""))

                    wake_ev = _StubEvent(message_id="wake-1", sender_id="10002", parts=[Plain("@角色A 如何评价？")])
                    wake_req = NS(
                        system_prompt="static",
                        contexts=[],
                        prompt="@角色A 如何评价？",
                        image_urls=[],
                        extra_user_content_parts=[],
                    )
                    attached = await attach_recent_unquoted_group_images_to_request(
                        app, ctx, wake_ev, wake_req, at=NOW, exclude_message_ids=("wake-1",),
                    )
                    self.assertEqual(len(attached), 1)
                    self.assertEqual(attached[0].sha256, photo_sha)
                    self.assertTrue(
                        any(hasattr(p, "image_url") and "data:image/" in p.image_url.url for p in wake_req.extra_user_content_parts)
                    )
                    obs = await emit_companion_image_observations(app, ctx, wake_ev, wake_req, extra_assets=attached)
                    self.assertEqual(len(obs), 1)
                    self.assertEqual(obs[0]["sha256"], photo_sha)
                    self.assertEqual(obs[0]["caption_status"], "ready")
                    self.assertEqual(wake_ev.get_extra(IMAGE_OBSERVATIONS_EXTRA), obs)
                    self.assertEqual(getattr(wake_req, IMAGE_OBSERVATIONS_EXTRA), obs)

                    buf.record_bot_reply(ctx, event_id="bot-after-photo", text="这张海边钢琴很有氛围。", received_at=NOW + timedelta(seconds=5))
                    later_ev = _StubEvent(message_id="wake-2", sender_id="10003", parts=[Plain("@角色A 今晚吃什么？")])
                    later_req = NS(system_prompt="static", contexts=[], prompt="@角色A 今晚吃什么？", image_urls=[], extra_user_content_parts=[])
                    attached_after_reply = await attach_recent_unquoted_group_images_to_request(
                        app, ctx, later_ev, later_req, at=NOW + timedelta(seconds=30), exclude_message_ids=("wake-2",),
                    )
                    self.assertEqual(attached_after_reply, ())

                    expired_img = CompImage(
                        file=f"{photo_md5}.jpg",
                        url="https://multimedia.nt.qq.com.cn/download?expired_rkey=403",
                    )
                    reply_comp = Reply(id="img-msg-1", sender_id="10001", chain=[expired_img])
                    quote_ev = _StubEvent(message_id="quote-1", sender_id="10002", parts=[reply_comp, Plain("这张图真好看")])
                    repaired, t1, local_cnt = await _repair_reply_components(
                        quote_ev,
                        [reply_comp],
                        context=ctx,
                        original_event_id="quote-1",
                        application=app,
                        path_mappings=(),
                    )
                    self.assertEqual(repaired, 1)
                    self.assertEqual(local_cnt, 1)
                    self.assertTrue(Path(expired_img.file).is_file())
                    self.assertGreater(Path(expired_img.file).stat().st_size, 100)

                    Path(asset.thumb_path).unlink()
                    expired_img_2 = CompImage(file=f"{photo_md5}.jpg", url="https://expired.example/403")
                    reply_comp_2 = Reply(id="img-msg-1", sender_id="10001", chain=[expired_img_2])
                    quote_ev_2 = _StubEvent(message_id="quote-2", sender_id="10002", parts=[reply_comp_2])
                    await _repair_reply_components(
                        quote_ev_2,
                        [reply_comp_2],
                        context=ctx,
                        original_event_id="quote-2",
                        application=app,
                        path_mappings=(),
                    )
                    fallbacks = quote_ev_2.get_extra(QUOTED_CAPTION_FALLBACKS_EXTRA) or ()
                    self.assertTrue(any("三角钢琴" in c for c in fallbacks))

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
                    dedup_res = dedupe_host_group_icl_parts(icl_req, application=app, context=ctx, enabled=True)
                    self.assertEqual(dedup_res["stripped"], 1)
                    self.assertIn("一只正在弹吉他的白猫", dedup_res["extracted_captions"])
                    await vcache.close()

        asyncio.run(_run())

    def test_g_live_vision_fixes_dhash64_sweeper_concurrent_dedup_and_sticker_cap(self) -> None:
        async def _run():
            with TemporaryDirectory(prefix="vision-live-fix-") as tmp:
                root = Path(tmp)
                ctx = _make_group_context("inst-live-fix")
                with StorageRuntime.open(data_root=root, installation_id="inst-live-fix") as runtime:
                    buf = GroupLurkingBuffer(runtime)
                    vcache = GroupVisionCacheService(
                        runtime,
                        thumb_root=root / "thumbs",
                        lurking_buffer=buf,
                        now_fn=lambda: NOW,
                    )
                    try:
                        # 1. Non-degenerate dhash64 reuse vs solid-color skip
                        sea_q95 = _make_png_bytes(pattern="gradient", fmt="JPEG", quality=95)
                        sea_q70 = _make_png_bytes(pattern="gradient", fmt="JPEG", quality=70)
                        self.assertNotEqual(hashlib.sha256(sea_q95).hexdigest(), hashlib.sha256(sea_q70).hexdigest())

                        first = vcache.preserve_image_bytes(ctx, sea_q95, message_id="m-orig", received_at=NOW)
                        self.assertEqual(first.caption_status, "pending")
                        vcache.save_caption(first.sha256, caption="海面与远山钓鱼实拍图", model_key="m:test", status="ready")

                        second = vcache.preserve_image_bytes(ctx, sea_q70, message_id="m-quote", received_at=NOW)
                        self.assertEqual(second.dhash64, first.dhash64)
                        self.assertEqual(second.caption_status, "ready")
                        self.assertEqual(second.caption, "海面与远山钓鱼实拍图")

                        black = vcache.preserve_image_bytes(ctx, _make_png_bytes(pattern="solid_black"), message_id="m-black", received_at=NOW)
                        vcache.save_caption(black.sha256, caption="全黑画面", model_key="m:test", status="ready")
                        white = vcache.preserve_image_bytes(ctx, _make_png_bytes(pattern="solid_white"), message_id="m-white", received_at=NOW)
                        self.assertEqual(white.caption_status, "pending")
                        self.assertEqual(white.caption, "")

                        # 2. emit_companion_image_observations eager caption trigger for quoted photo
                        photo = _make_png_bytes(pattern="checker")
                        data_url = "data:image/png;base64," + base64.b64encode(photo).decode("ascii")
                        called = []

                        class _FakeProvider:
                            provider_config = {"id": "p-fast", "model": "gpt-4o-mini"}

                            def get_model(self):
                                return "gpt-4o-mini"

                            async def text_chat(self, **kwargs):
                                called.append(kwargs)
                                return NS(completion_text="棋盘格测试图片")

                        native_ctx = NS(get_provider_by_id=lambda _pid: _FakeProvider())
                        app = NS(vision_cache=vcache, runtime=runtime)
                        event = NS(message_obj=NS(message_id="m-quote-1"), set_extra=lambda _k, _v: None)
                        request = NS(image_urls=[data_url])
                        settings = {
                            "group_vision_caption_mode": "eager_background",
                            "group_vision_sticker_policy": "dedup_once",
                            "group_vision_coexistence_mode": "companion_primary",
                            "group_vision_provider_id": "p-fast",
                            "group_vision_timeout_seconds": 30,
                        }
                        obs = await emit_companion_image_observations(
                            app, ctx, event, request, settings=settings, native_context=native_ctx,
                        )
                        self.assertEqual(len(obs), 1)
                        if vcache._bg_tasks:
                            await asyncio.gather(*tuple(vcache._bg_tasks), return_exceptions=True)
                        self.assertEqual(len(called), 1)
                        self.assertEqual(called[0]["max_tokens"], DEFAULT_PHOTO_MAX_TOKENS)
                        self.assertEqual(vcache.lookup_asset(sha256=obs[0]["sha256"]).caption, "棋盘格测试图片")

                        # 3. sweep_stale_pending heals bounded batch (use distinct unseen images)
                        old_time = NOW - timedelta(minutes=10)
                        fresh_time = NOW - timedelta(minutes=1)
                        a_no_thumb = vcache.preserve_image_bytes(ctx, _make_png_bytes((17, 111, 211), (320, 240)), message_id="m-stale-1", received_at=old_time)
                        Path(a_no_thumb.thumb_path).unlink()
                        a_thumb = vcache.preserve_image_bytes(ctx, _make_png_bytes((211, 111, 17), (360, 240)), message_id="m-stale-2", received_at=old_time)
                        a_fresh = vcache.preserve_image_bytes(ctx, _make_png_bytes((55, 195, 95), (280, 280)), message_id="m-fresh", received_at=fresh_time)

                        async def fake_sweep_caller(_b, _m, _p, _t):
                            return "海景渐变图", "m:sweep"

                        stats = vcache.sweep_stale_pending(vision_caller=fake_sweep_caller, min_age_seconds=300, limit=5, now=NOW)
                        if vcache._bg_tasks:
                            await asyncio.gather(*tuple(vcache._bg_tasks), return_exceptions=True)
                        self.assertEqual(stats["inspected"], 2)
                        self.assertEqual(stats["expired_no_thumb"], 1)
                        self.assertEqual(stats["scheduled"], 1)
                        self.assertEqual(vcache.lookup_asset(sha256=a_no_thumb.sha256).caption_status, "failed")
                        self.assertEqual(vcache.lookup_asset(sha256=a_thumb.sha256).caption_status, "ready")
                        self.assertEqual(vcache.lookup_asset(sha256=a_fresh.sha256).caption_status, "pending")

                        # 4. Concurrent intake dedup + error logging
                        raw = _make_png_bytes(pattern="gradient")
                        target = InboundGroupImageTarget(slot_index=0, file_ref="base64://" + base64.b64encode(raw).decode("ascii"))
                        lazy_settings = {"group_vision_caption_mode": "pre_expiry_lazy"}
                        t1 = schedule_inbound_group_vision_intake(app, ctx, None, image_targets=(target,), settings=lazy_settings, message_id="msg-dup-1", speaker_id="u1", received_at=NOW)
                        t2 = schedule_inbound_group_vision_intake(app, ctx, None, image_targets=(target,), settings=lazy_settings, message_id="msg-dup-1", speaker_id="u1", received_at=NOW)
                        self.assertIsNotNone(t1)
                        self.assertIsNone(t2)
                        await t1

                        with (
                            patch.object(vcache, "preserve_image_bytes", side_effect=ValueError("bad_pixel_layout")),
                            self.assertLogs("astrbot_host.group_vision_runtime", level="DEBUG") as logs,
                        ):
                            t3 = schedule_inbound_group_vision_intake(app, ctx, None, image_targets=(target,), settings=lazy_settings, message_id="msg-err-1", speaker_id="u1", received_at=NOW)
                            self.assertIsNotNone(t3)
                            await t3
                        self.assertIn("bad_pixel_layout", "\n".join(logs.output))

                        # 5. Sticker max_tokens=120 & bounded thinking cap (<=512)
                        stk_asset = vcache.preserve_image_bytes(ctx, _make_png_bytes((220, 40, 140), (240, 240)), message_id="m-stk", is_sticker=True, received_at=NOW)
                        thinking_calls = []

                        class _ThinkingProvider:
                            provider_config = {"id": "vision-think", "model": "gemini-4-hydrogen"}

                            def get_model(self):
                                return "gemini-4-hydrogen"

                            async def text_chat(self, **kwargs):
                                thinking_calls.append(kwargs)
                                return NS(completion_text="一只歪头疑惑的小猫表情包")

                        caller = make_host_vision_caller(NS(get_provider_by_id=lambda _pid: _ThinkingProvider()), configured_provider_id="vision-think")
                        await vcache.caption_asset(stk_asset, vision_caller=caller, sticker_policy="dedup_once")
                        self.assertEqual(thinking_calls[0]["prompt"], STICKER_CAPTION_PROMPT)
                        self.assertLessEqual(thinking_calls[0]["max_tokens"], 512)

                        fast_calls = []

                        class _FastStickerProvider:
                            provider_config = {"id": "fast", "model": "gpt-4o-mini"}

                            def get_model(self):
                                return "gpt-4o-mini"

                            async def text_chat(self, **kwargs):
                                fast_calls.append(kwargs)
                                return NS(completion_text="开心猫猫")

                        fast_caller = make_host_vision_caller(NS(get_provider_by_id=lambda _pid: _FastStickerProvider()), configured_provider_id="fast")
                        stk_asset_2 = vcache.preserve_image_bytes(ctx, _make_png_bytes((33, 210, 180), (220, 220)), message_id="m-stk-2", is_sticker=True, received_at=NOW)
                        await vcache.caption_asset(stk_asset_2, vision_caller=fast_caller, sticker_policy="dedup_once")
                        self.assertEqual(fast_calls[0]["max_tokens"], DEFAULT_STICKER_MAX_TOKENS)
                        self.assertEqual(fast_calls[0]["prompt"], STICKER_CAPTION_PROMPT)
                    finally:
                        await vcache.close()

        asyncio.run(_run())

    def test_tuning_context_media_bool_and_threshold(self) -> None:
        GIB = 1024 ** 3
        plan_12g = resolve_performance_plan({"profile": "auto"}, total_memory_bytes=12 * GIB, cpu_count=8, is_32bit=False)
        plan_13g = resolve_performance_plan({"profile": "auto"}, total_memory_bytes=13 * GIB, cpu_count=8, is_32bit=False)
        self.assertEqual(plan_12g.resolved_profile, "balanced")
        self.assertEqual(plan_13g.resolved_profile, "turbo")

        plan_bool = resolve_performance_plan(
            {"profile": "balanced", "overrides": {"group_lurking_history_enabled": True, "group_vision_caption_mode": "pre_expiry_lazy"}},
            total_memory_bytes=8 * GIB,
            cpu_count=4,
            is_32bit=False,
            strict=True,
        )
        self.assertIs(plan_bool.values["group_lurking_history_enabled"], True)
        self.assertEqual(plan_bool.values["group_vision_caption_mode"], "pre_expiry_lazy")

        with self.assertRaises(ValueError):
            resolve_performance_plan(
                {"profile": "balanced", "overrides": {"group_lurking_history_enabled": "yes"}},
                strict=True,
            )

        plan_low = resolve_performance_plan(
            {"profile": "turbo", "overrides": {"visual_byte_cache_mb": 512}},
            total_memory_bytes=1 * GIB,
            cpu_count=2,
            is_32bit=False,
        )
        self.assertLessEqual(plan_low.values["visual_byte_cache_mb"], 52)
        self.assertIn("visual_byte_cache_mb", {c.field for c in plan_low.clamped_fields})

        ctrl = NS(
            config={"performance": {"profile": "turbo", "overrides": {"group_lurking_history_enabled": True, "visual_byte_cache_mb": 192}}},
            runtime=None,
            session=None,
            last_session=None,
        )
        plan_applied, applied = apply_host_performance_tuning(ctrl, total_memory_bytes=32 * GIB, cpu_count=16, is_32bit=False)
        self.assertIs(applied["group_lurking_history_enabled"], True)
        self.assertTrue(applied["visual_byte_cache_applied"])
        self.assertEqual(applied["visual_byte_cache_mb"], 192)
        self.assertEqual(plan_applied.values["group_lurking_persist_max_messages"], 2500)

    def test_multiplatform_opt_in_defaults_and_graceful_degradation(self) -> None:
        self.assertIs(CONFIG_DEFAULTS["group_lurking_history_enabled"], False)
        self.assertEqual(CONFIG_DEFAULTS["group_vision_caption_mode"], "off")
        self.assertEqual(DEFAULT_VISION_MODE, "off")
        main_src = (Path(__file__).resolve().parents[1] / "main.py").read_text(encoding="utf-8")
        self.assertNotIn('gp_vals.get("group_lurking_history_enabled", True)', main_src)
        self.assertNotIn('gp_vision_settings.get("group_vision_caption_mode", "eager_background")', main_src)
        self.assertIn('gp_vals.get("group_lurking_history_enabled", False)', main_src)
        self.assertIn('gp_vision_settings.get("group_vision_caption_mode", "off")', main_src)
        self.assertIn("dedupe_enabled = False", main_src)

        for prof, exp_persist, exp_inject in (("eco", 300, 120), ("balanced", 700, 300), ("turbo", 2500, 600)):
            plan = resolve_performance_plan({"profile": prof}, total_memory_bytes=16 * (1024 ** 3), cpu_count=8, is_32bit=False)
            self.assertIs(plan.values["group_lurking_history_enabled"], False, f"{prof} must default opt-in lurking=False")
            self.assertEqual(plan.values["group_vision_caption_mode"], "off", f"{prof} must default opt-in vision=off")
            self.assertEqual(plan.values["group_lurking_persist_max_messages"], exp_persist)
            self.assertEqual(plan.values["group_lurking_inject_max_messages"], exp_inject)

        class _GenericAt:
            user_id = "tg_998877"
            name = "Haruki"

        class _GenericReply:
            message_id = "dc-msg-42"
            sender_id = "dc_112233"

        class _GenericImage:
            file_id = "AgACAgUAAxkBAAIB"
            url = ""
            file = ""
            path = ""

        _GenericAt.__name__ = "At"
        _GenericReply.__name__ = "Reply"
        _GenericImage.__name__ = "Image"

        multiplatform_ev = NS(
            message_obj=NS(message=[_GenericAt(), _GenericReply(), _GenericImage()], raw_message={}),
        )
        comp, targets = extract_lossless_group_components(multiplatform_ev, "tg_bot_1")
        self.assertEqual(comp["mentions"][0]["target_id"], "tg_998877")
        self.assertEqual(comp["reply"]["reply_to_message_id"], "dc-msg-42")
        self.assertEqual(comp["reply"]["quoted_sender_id"], "dc_112233")
        self.assertEqual(len(comp["images"]), 1)
        self.assertEqual(len(targets), 1)
        self.assertEqual(targets[0].file_id, "AgACAgUAAxkBAAIB")
        self.assertFalse(extract_bare_image_md5(_GenericImage()))
        self.assertFalse(is_qq_sticker_segment(_GenericImage()))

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
            "companion_v2/storage/vision_cache_schema.py",
            "companion_v2/conversation/group_lurking_buffer.py",
            "companion_v2/conversation/media/vision_cache.py",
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
                # Admin access to an unlisted group stays temporary even with history enabled.
                temporary = GroupParticipation(stub_messages)
                self.assertTrue(temporary.observe_early(
                    ctx, text="temporary", speaker_id="10001", received_at=NOW,
                    event_id="ev-nonwl", persist_records=False,
                ))
                self.assertIsNone(runtime.read_one(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name = ?", (LURKING_TABLE,),
                ))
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

    def test_vision_opt_in_off_and_private_chat_isolation(self) -> None:
        from companion_v2.storage.vision_cache_schema import ASSETS_TABLE

        async def _run():
            with TemporaryDirectory(prefix="vis-optin-") as tmp:
                root = Path(tmp)
                group_ctx = _make_group_context("inst-vopt")
                priv_scope = ScopeRef("inst-vopt", "aiocqhttp", ScopeKind.PRIVATE, "u-1", "bot-1", "99999", "c-1", "u-1")
                priv_role = SubjectRef("inst-vopt", SubjectKind.BOT, "role-alpha")
                priv_ctx = NS(scope=priv_scope, actor=group_ctx.actor, role_binding=RoleBinding(priv_scope, priv_role, revision=1))
                with StorageRuntime.open(data_root=root, installation_id="inst-vopt") as runtime:
                    vcache = GroupVisionCacheService(runtime, thumb_root=root / "thumbs", now_fn=lambda: NOW)
                    app = NS(runtime=runtime, vision_cache=vcache)
                    photo = _make_png_bytes((40, 120, 200), (200, 200))
                    data_url = "data:image/png;base64," + base64.b64encode(photo).decode("ascii")
                    ev = _StubEvent(message_id="m-off-1")
                    req = NS(image_urls=[data_url])

                    # Mode == "off": ZERO WebP files written, ZERO SQLite rows!
                    obs_off = await emit_companion_image_observations(
                        app, group_ctx, ev, req, settings={"group_vision_caption_mode": "off"},
                    )
                    self.assertEqual(obs_off, [])
                    self.assertFalse((root / "thumbs").exists())
                    tbl = runtime.read_one("SELECT name FROM sqlite_master WHERE type='table' AND name = ?", (ASSETS_TABLE,))
                    self.assertIsNone(tbl)

                    # Private chat even when eager_background passed: MUST return [] and write nothing!
                    obs_priv = await emit_companion_image_observations(
                        app, priv_ctx, ev, req, settings={"group_vision_caption_mode": "eager_background"},
                    )
                    self.assertEqual(obs_priv, [])
                    self.assertFalse((root / "thumbs").exists())

                    # Read-only lookup, lifecycle cleanup, and Tier 5 quote repair on private chat or
                    # fresh "off" mode MUST NOT trigger ensure_schema() DDL writes or create cache tables.
                    from companion_v2.storage.vision_cache_schema import INDEX_TABLE
                    from astrbot_host.group_vision_runtime import (
                        InboundGroupImageTarget,
                        schedule_inbound_group_vision_intake,
                    )

                    tx_calls = {"n": 0}
                    orig_tx = runtime.transaction

                    def _spy_tx(*a, **kw):
                        tx_calls["n"] += 1
                        return orig_tx(*a, **kw)

                    runtime.transaction = _spy_tx  # type: ignore[method-assign]
                    try:
                        self.assertIsNone(vcache.lookup_asset(sha256="a" * 64))
                        self.assertEqual(vcache.lookup_recoverable_media(group_ctx, message_id="m-off-1", at=NOW), ())
                        self.assertEqual(vcache.lookup_recoverable_media(priv_ctx, message_id="m-priv-1", at=NOW), ())
                        self.assertEqual(vcache.recent_unquoted_images(group_ctx, at=NOW), ())
                        self.assertEqual(vcache.lookup_captions_for_context(group_ctx, shas=["a" * 64], md5s=["b" * 32]), {})
                        self.assertEqual(vcache.lookup_for_cep({"scope_key": group_ctx.scope.key, "message_id": "m-off-1"}), {"found": False})
                        self.assertEqual(vcache.find_stale_pending_assets(now=NOW), ())
                        self.assertEqual(vcache.withdraw_message(NS(kind=ScopeKind.PRIVATE, message_id="m-priv-1")), 0)
                        self.assertEqual(vcache.withdraw_message(NS(kind=ScopeKind.GROUP, message_id="m-off-1")), 0)
                        self.assertEqual(vcache.reset_window(priv_scope), 0)
                        self.assertEqual(vcache.reset_window(group_ctx.scope), 0)
                        self.assertIsNone(
                            schedule_inbound_group_vision_intake(
                                app,
                                priv_ctx,
                                ev,
                                image_targets=(InboundGroupImageTarget(slot_index=0, base64_data=base64.b64encode(photo).decode("ascii")),),
                                settings={"group_vision_caption_mode": "eager_background"},
                                message_id="m-priv-intake",
                                speaker_id="u-1",
                                received_at=NOW,
                            )
                        )
                        self.assertEqual(
                            await attach_recent_unquoted_group_images_to_request(app, priv_ctx, ev, NS(image_urls=[], extra_user_content_parts=[]), at=NOW),
                            (),
                        )
                        for scope_ctx in (priv_ctx, group_ctx):
                            expired_img = CompImage(file=f"{'c' * 32}.jpg", url="https://expired.example/403")
                            reply_comp = Reply(id="quoted-off-1", sender_id="10001", chain=[expired_img])
                            quote_ev = _StubEvent(message_id="quote-off-1", sender_id="10002", parts=[reply_comp])
                            rep, _, _ = await _repair_reply_components(
                                quote_ev,
                                [reply_comp],
                                context=scope_ctx,
                                original_event_id="quote-off-1",
                                application=app,
                                path_mappings=(),
                            )
                            self.assertEqual(rep, 0)
                    finally:
                        runtime.transaction = orig_tx  # type: ignore[method-assign]

                    self.assertEqual(tx_calls["n"], 0, "private chat and off-mode lookups/hooks must perform zero DDL/write transactions")
                    tables = runtime.read_all(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name IN (?, ?)",
                        (ASSETS_TABLE, INDEX_TABLE),
                    )
                    self.assertEqual(list(tables), [])

                    # Even after group vision creates tables, private-chat hooks/repairs remain isolated with 0 writes.
                    vcache.preserve_image_bytes(group_ctx, photo, message_id="m-grp-real", received_at=NOW)
                    tx_calls["n"] = 0
                    runtime.transaction = _spy_tx  # type: ignore[method-assign]
                    try:
                        self.assertEqual(vcache.lookup_recoverable_media(priv_ctx, message_id="m-grp-real", at=NOW), ())
                        self.assertEqual(vcache.withdraw_message(NS(kind=ScopeKind.PRIVATE, message_id="m-grp-real")), 0)
                        self.assertEqual(vcache.reset_window(priv_scope), 0)
                        expired_priv = CompImage(file=f"{compute_md5(photo)}.jpg", url="https://expired.example/403")
                        reply_priv = Reply(id="m-grp-real", sender_id="10001", chain=[expired_priv])
                        quote_priv = _StubEvent(message_id="quote-priv-2", sender_id="10002", parts=[reply_priv])
                        rep_priv, _, _ = await _repair_reply_components(
                            quote_priv,
                            [reply_priv],
                            context=priv_ctx,
                            original_event_id="quote-priv-2",
                            application=app,
                            path_mappings=(),
                        )
                        self.assertEqual(rep_priv, 0)
                    finally:
                        runtime.transaction = orig_tx  # type: ignore[method-assign]
                    self.assertEqual(tx_calls["n"], 0)
                    await vcache.close()

        asyncio.run(_run())

    def test_vision_bomb_magic_path_containment_and_ssrf_guards(self) -> None:
        import struct
        import zlib
        from astrbot_host.group_vision_runtime import (
            _is_safe_http_image_url,
            _read_local_or_data_image_bytes,
            download_group_image_bytes,
        )
        from companion_v2.conversation.media.vision_cache import (
            decode_and_encode_bounded_webp,
            detect_image_mime,
            encode_bounded_webp_thumbnail,
        )

        # Build a minimal valid PNG header claiming 20000x20000 (400 MP bomb) without allocating pixels.
        def _png_chunk(tag: bytes, data: bytes) -> bytes:
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

        ihdr = struct.pack(">IIBBBBB", 20000, 20000, 8, 2, 0, 0, 0)
        bomb_png = b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IEND", b"")

        # 1. Decompression bomb must be rejected (NEVER fallback to raw bytes!).
        with self.assertRaises(ValueError):
            decode_and_encode_bounded_webp(bomb_png)
        with self.assertRaises(ValueError):
            encode_bounded_webp_thumbnail(bomb_png)

        # 2. Non-image secret bytes must NOT default to image/jpeg and must be rejected!
        secret_bytes = b"SECRET_API_KEY=sk-1234567890"
        self.assertEqual(detect_image_mime(secret_bytes), "")
        with self.assertRaises(ValueError):
            encode_bounded_webp_thumbnail(secret_bytes)

        # 3. Arbitrary file:// outside authorized roots, UNC paths, and symlinks must be rejected.
        with TemporaryDirectory(prefix="vis-sec-") as tmp:
            outside_dir = Path(tmp) / "outside"
            allowed_dir = Path(tmp) / "allowed"
            outside_dir.mkdir()
            allowed_dir.mkdir()
            valid_png = _make_png_bytes((90, 100, 110), (64, 64))
            outside_img = outside_dir / "secret.png"
            outside_img.write_bytes(valid_png)
            allowed_img = allowed_dir / "ok.png"
            allowed_img.write_bytes(valid_png)
            allowed_txt = allowed_dir / "not_img.png"
            allowed_txt.write_bytes(secret_bytes)

            self.assertIsNone(_read_local_or_data_image_bytes(outside_img.as_uri(), allowed_roots=(allowed_dir,)))
            self.assertIsNone(_read_local_or_data_image_bytes(str(outside_img), allowed_roots=(allowed_dir,)))
            self.assertIsNone(_read_local_or_data_image_bytes(r"\\evil-host\share\leak.png", allowed_roots=(allowed_dir,)))
            self.assertIsNone(_read_local_or_data_image_bytes("file://evil-host/share/leak.png", allowed_roots=(allowed_dir,)))
            self.assertIsNone(_read_local_or_data_image_bytes(str(allowed_txt), allowed_roots=(allowed_dir,)))
            self.assertEqual(_read_local_or_data_image_bytes(str(allowed_img), allowed_roots=(allowed_dir,)), valid_png)

        # 4. SSRF guard blocks loopback / private / metadata URLs.
        async def _check_ssrf():
            self.assertFalse(await _is_safe_http_image_url("http://127.0.0.1/img.png"))
            self.assertFalse(await _is_safe_http_image_url("http://169.254.169.254/latest/meta-data/"))
            self.assertFalse(await _is_safe_http_image_url("http://10.0.0.5/secret.png"))
            self.assertFalse(await _is_safe_http_image_url("http://localhost:8080/a.png"))
            self.assertFalse(await _is_safe_http_image_url("file:///etc/passwd"))
            bad_b64_target = InboundGroupImageTarget(slot_index=0, base64_data=base64.b64encode(secret_bytes).decode("ascii"))
            self.assertIsNone(await download_group_image_bytes(bad_b64_target))

        asyncio.run(_check_ssrf())

    def test_vision_single_flight_cancellation_offloop_chunked_in_and_sticker_always(self) -> None:
        import threading

        async def _run():
            with TemporaryDirectory(prefix="vis-concurrency-") as tmp:
                root = Path(tmp)
                ctx = _make_group_context("inst-vis-conc")
                with StorageRuntime.open(data_root=root, installation_id="inst-vis-conc") as runtime:
                    vcache = GroupVisionCacheService(
                        runtime,
                        thumb_root=root / "thumbs",
                        max_concurrency=2,
                        thumb_cache_mb=99999,  # Must clamp to MAX_THUMB_CACHE_MB (4096).
                        now_fn=lambda: NOW,
                    )
                    self.assertEqual(vcache._thumb_cache_bytes, 4096 * 1024 * 1024)

                    try:
                        # Cancelled single-flight owner must wake shielded waiters instead of deadlocking.
                        img = _make_png_bytes((15, 25, 35), (128, 128))
                        asset = vcache.preserve_image_bytes(ctx, img, message_id="m-cancel", received_at=NOW)
                        started = asyncio.Event()

                        async def slow_vlm(_b, _m, _p, _t):
                            started.set()
                            await asyncio.sleep(10.0)
                            return "never", "m:slow"

                        owner_task = asyncio.create_task(vcache.caption_asset(asset, vision_caller=slow_vlm))
                        await started.wait()
                        waiter_task = asyncio.create_task(vcache.caption_asset(asset, vision_caller=slow_vlm))
                        await asyncio.sleep(0.01)
                        owner_task.cancel()
                        with self.assertRaises(asyncio.CancelledError):
                            await owner_task
                        waiter_res = await asyncio.wait_for(waiter_task, timeout=1.0)
                        self.assertEqual(waiter_res, "")

                        # caption_asset lookup and sweep_stale_pending_async run off the event loop.
                        loop_tid = threading.get_ident()
                        lookup_tids: list[int] = []
                        orig_lookup = vcache.lookup_asset

                        def _spy_lookup(*a, **kw):
                            lookup_tids.append(threading.get_ident())
                            return orig_lookup(*a, **kw)

                        vcache.lookup_asset = _spy_lookup  # type: ignore[method-assign]
                        await vcache.caption_asset(asset, vision_caller=lambda _b, _m, _p, _t: asyncio.sleep(0, result=("ok", "m:ok")))
                        self.assertTrue(lookup_tids and all(tid != loop_tid for tid in lookup_tids))

                        sweep_tids: list[int] = []
                        orig_find = vcache.find_stale_pending_assets

                        def _spy_find(*a, **kw):
                            sweep_tids.append(threading.get_ident())
                            return orig_find(*a, **kw)

                        vcache.find_stale_pending_assets = _spy_find  # type: ignore[method-assign]
                        await vcache.sweep_stale_pending_async(now=NOW + timedelta(minutes=10))
                        self.assertTrue(sweep_tids and all(tid != loop_tid for tid in sweep_tids))

                        # Chunked IN (...) handles > 1200 shas & md5s without SQLITE_MAX_VARIABLE_NUMBER error.
                        many_shas = [f"{i:064x}" for i in range(1200)] + [asset.sha256, asset.sha256]
                        many_md5s = [f"{i:032x}" for i in range(1200)] + [asset.md5]
                        caps = vcache.lookup_captions_for_context(ctx, shas=many_shas, md5s=many_md5s)
                        self.assertEqual(caps.get(asset.sha256), "ok")
                        self.assertEqual(caps.get(asset.md5), "ok")

                        # sticker_policy="always" invokes VLM freshly instead of reusing cached sticker caption.
                        stk_img = _make_png_bytes((180, 90, 40), (160, 160))
                        stk = vcache.preserve_image_bytes(ctx, stk_img, message_id="m-stk-always", is_sticker=True, sticker_policy="always", received_at=NOW)
                        stk_calls = {"n": 0}

                        async def _stk_vlm(_b, _m, _p, _t):
                            stk_calls["n"] += 1
                            return f"表情描述#{stk_calls['n']}", "m:stk"

                        c_first = await vcache.caption_asset(stk, vision_caller=_stk_vlm, sticker_policy="always")
                        c_second = await vcache.caption_asset(stk, vision_caller=_stk_vlm, sticker_policy="always")
                        self.assertEqual(stk_calls["n"], 2)
                        self.assertEqual(c_first, "表情描述#1")
                        self.assertEqual(c_second, "表情描述#2")

                        # Tier 5 Case B must still fall back to 30-day caption when thumb_exists=True
                        # on disk but loading/validating the thumbnail file fails.
                        corrupt_img = _make_png_bytes((55, 110, 220), (180, 120))
                        corrupt_asset = vcache.preserve_image_bytes(
                            ctx, corrupt_img, message_id="m-corrupt-thumb", received_at=NOW,
                        )
                        vcache.save_caption(
                            corrupt_asset.sha256,
                            caption="夜空中绽放的蓝色烟花",
                            model_key="m:test",
                            status="ready",
                        )
                        assert corrupt_asset.thumb_path is not None
                        Path(corrupt_asset.thumb_path).write_bytes(b"corrupted-not-an-image")
                        self.assertTrue(Path(corrupt_asset.thumb_path).is_file())
                        app_tier5 = NS(runtime=runtime, vision_cache=vcache, messages=NS(recalls=None))
                        expired_case_b = CompImage(
                            file=f"{corrupt_asset.md5}.jpg",
                            url="https://expired.example/403",
                        )
                        reply_case_b = Reply(id="m-corrupt-thumb", sender_id="10001", chain=[expired_case_b])
                        quote_case_b = _StubEvent(message_id="quote-corrupt-1", sender_id="10002", parts=[reply_case_b])
                        repaired_b, _, _ = await _repair_reply_components(
                            quote_case_b,
                            [reply_case_b],
                            context=ctx,
                            original_event_id="quote-corrupt-1",
                            application=app_tier5,
                            path_mappings=(),
                        )
                        self.assertEqual(repaired_b, 0)
                        fallbacks_b = quote_case_b.get_extra(QUOTED_CAPTION_FALLBACKS_EXTRA) or ()
                        self.assertIn("夜空中绽放的蓝色烟花", fallbacks_b)
                    finally:
                        await vcache.close()

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
