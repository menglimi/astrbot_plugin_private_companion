"""Regression tests for privacy boundaries, social safety, poke locking, QZone protocol/client, Web API auth, and runtime hardening."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
from time import perf_counter
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
import weakref

import httpx

from astrbot_host import astrbot_decision_compat as compat
from astrbot_host import laya_client
from astrbot_host import qq_pre_reply_reaction as reaction
from astrbot_host.account_session_api import AccountSessionWebAPI
from astrbot_host.configuration_api import ConfigurationWebAPI
from astrbot_host.core_reply_decision import _PRE_GATE_FALLBACK_REASONS, prepare_core_reply_decision
from astrbot_host.group_model_api import GroupModelWebAPI
from astrbot_host.harassment import HarassmentGuard
from astrbot_host.model_api import ModelWebAPI
from astrbot_host.multi_session import MultiHostSession
from astrbot_host.native_extensions.screens import ScreenAdopter
from astrbot_host.pokes import ONEBOT_ACTION_TIMEOUT_SECONDS, _session_poke_lock, receive_poke
from astrbot_host.private_notice import send_text_notice
from astrbot_host.qzone_api import QzoneWebAPI
from astrbot_host.qzone_client import MAX_QZONE_RESPONSE_BYTES, QzoneHttpClient
from astrbot_host.recalls import ONEBOT_RECALL_TIMEOUT_SECONDS, call_onebot_action
from astrbot_host.reply_api import ReplyWebAPI
from companion_v2.capabilities.privacy import (
    GROUP_SENSITIVE_ACTIONS,
    group_sensitive_tools_allowed,
    set_group_sensitive_tools_allowed,
)
from companion_v2.conversation.group_topic_gate import evaluate as evaluate_topic_gate
from companion_v2.conversation.repeat_actions import (
    EVENT_RETENTION_SECONDS,
    MAX_EVENT_RECORDS_PER_GROUP,
    GroupRepeatActions,
)
from companion_v2.conversation.state_context import project_feeling_only_simulation
from companion_v2.decision.client import (
    LayaClientError,
    error_http_status,
    is_circuit_breaker_failure,
)
from companion_v2.decision.schemas import (
    HEAD_SPECS,
    normalize_private_closing_choice,
    normalize_turn_posture_choice,
    validate_probability_distribution,
)
from companion_v2.decision.service import LayaDecisionService, safe_laya_client_error_reason
from companion_v2.decision.turn_intent_bundle import TurnIntentBundle
from companion_v2.execution.models import TaskError
from companion_v2.foundation.refs import ScopeKind, ScopeRef
from companion_v2.memory.person.models import aggregate, count_input, empty_document, known_names
from companion_v2.memory.person.service import PersonAcquaintance
from companion_v2.qzone import comments as qzone_comments
from companion_v2.qzone.life_publish import build_privacy_cleanup_request, build_request
from companion_v2.qzone.protocol import (
    cookie_header,
    load_lenient_json,
    normalize_cookie_fields,
)
from companion_v2.qzone.service import QzoneService
from companion_v2.relationships import harassment
from companion_v2.sources.privacy import (
    PrivacyBoundaryEnforcer,
    public_text_guard,
    redact_public_text,
    redact_secret_text,
)
from companion_v2.storage.runtime import StorageRuntime


NOW = datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc)


def _runtime(tmp_dir: str) -> StorageRuntime:
    return StorageRuntime.open(data_root=Path(tmp_dir) / "data", installation_id="inst-privacy-test")


def _group_scope(group_id: str = "g-100", *, bot_id: str = "bot-1", account_id: str = "10001") -> ScopeRef:
    return ScopeRef(
        installation_id="inst-privacy-test",
        platform="qq",
        kind=ScopeKind.GROUP,
        native_scope_id=group_id,
        bot_id=bot_id,
        account_id=account_id,
        conversation_id=f"qq:GroupMessage:{group_id}",
        session_id=group_id,
    )


def _private_scope(user_id: str = "20002", *, bot_id: str = "bot-1", account_id: str = "10001") -> ScopeRef:
    return ScopeRef(
        installation_id="inst-privacy-test",
        platform="qq",
        kind=ScopeKind.PRIVATE,
        native_scope_id=user_id,
        bot_id=bot_id,
        account_id=account_id,
        conversation_id=f"qq:FriendMessage:{user_id}",
        session_id=user_id,
    )


def _fake_context(scope: ScopeRef, *, user_id: str = "20002", role_id: str = "role-a", key: str = "ctx-1"):
    return NS(
        key=key,
        scope=scope,
        actor=NS(
            subject=NS(kind=NS(value="person"), subject_id=f"sub-{user_id}"),
            principal=NS(native_account_id=user_id),
        ),
        role_binding=NS(role=role_id),
        persona_id="persona-a",
        origin_key=scope.conversation_id,
    )


class PersonAcquaintanceGroupFirewallTests(unittest.TestCase):
    """Group projection and person.recall must never leak private contact/metadata."""

    def test_group_projection_and_recall_isolate_private_only_data(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            runtime = _runtime(tmp_dir)
            try:
                doc = empty_document()
                doc["platform_nickname"] = "公开昵称"
                doc["legacy_private_contact"] = {"nickname": "私密小宝贝", "note": "仅私聊可见"}
                doc["renames"] = [
                    {"name": "私聊称呼", "kind": "private_pet", "at": NOW.isoformat()},
                    {"name": "群公开外号", "kind": "public_alias", "at": NOW.isoformat()},
                ]
                count_input(doc, _private_scope("20002"), "2026-11-10T01:00:00+00:00", "2026-11-10")
                count_input(doc, _group_scope("g-100"), "2026-11-10T02:00:00+00:00", "2026-11-10")

                # Model-level aggregation & known_names in group scope
                group_agg = aggregate(doc, scope=_group_scope("g-100"))
                self.assertEqual(group_agg["msg_count"], 1)
                self.assertEqual(group_agg["last_seen"], "2026-11-10T02:00:00+00:00")
                self.assertNotIn("私密小宝贝", known_names(doc, _group_scope("g-100")))
                self.assertIn("私密小宝贝", known_names(doc, _private_scope("20002")))

                tasks_stub = NS(
                    now=lambda: NOW,
                    check_context_access=lambda *_a, **_kw: NS(is_success=True, failure=None, unwrap=lambda: None),
                    identity=NS(authorize=lambda *_a, **_kw: NS(is_success=True, failure=None, unwrap=lambda: None)),
                )
                svc = PersonAcquaintance(runtime, tasks_stub)
                svc.settings = NS(read=lambda _ctx: {"person.acquaintance_enabled": True, "person.acquaintance_card_chars": 1024})
                group_ctx = _fake_context(_group_scope("g-100"), user_id="20002")
                group_ctx.role_binding = NS(role=NS(subject_id="role-a"))
                private_only_doc = empty_document()
                private_only_doc["platform_nickname"] = "仅私聊好友"
                private_only_doc["legacy_private_contact"] = {"nickname": "秘密爱称"}
                count_input(private_only_doc, _private_scope("30003"), "2026-11-10T03:00:00+00:00", "2026-11-10")

                proj = svc.projection(group_ctx, doc, budget=1024, with_contexts=True)
                dumped_proj = json.dumps(proj, ensure_ascii=False)
                self.assertNotIn("私密小宝贝", dumped_proj)
                self.assertNotIn("私聊称呼", dumped_proj)
                self.assertNotIn("legacy_private_contact", dumped_proj)
                self.assertNotIn('"private"', dumped_proj)
                self.assertNotIn("2026-11-10T01:00:00", dumped_proj)

                def fake_row(owner):
                    if "sub-30003" in str(owner):
                        return {"state": "active", "document_json": json.dumps(private_only_doc, ensure_ascii=False)}
                    return {"state": "active", "document_json": json.dumps(doc, ensure_ascii=False)}

                with patch("companion_v2.memory.person.service.owner_for_subject", side_effect=lambda _c, sid: f"owner:{sid}"), \
                     patch("companion_v2.memory.person.service.resolve_subject", side_effect=lambda _r, _c, spk: f"sub-{spk}"), \
                     patch.object(svc, "row", side_effect=fake_row):
                    # Recalling another member who only ever spoke in private must appear unacquainted
                    recalled_other = svc.recall(group_ctx, speaker_id="30003")
                    dumped_other = json.dumps(recalled_other, ensure_ascii=False)
                    self.assertEqual(recalled_other.get("state"), "unacquainted")
                    self.assertNotIn("秘密爱称", dumped_other)
                    self.assertNotIn("仅私聊好友", dumped_other)
                    self.assertNotIn('"private"', dumped_other)

                    # Recalling member who has group history strips private context and private address_name
                    recalled_self = svc.recall(group_ctx)
                    dumped_self = json.dumps(recalled_self, ensure_ascii=False)
                    self.assertNotIn("私密小宝贝", dumped_self)
                    self.assertNotIn("legacy_private_contact", dumped_self)
                    self.assertNotIn('"private"', dumped_self)
                    self.assertIsNone(recalled_self.get("address_name"))
            finally:
                runtime.close()


class GroupPrivacyAndQZoneGuardTests(unittest.IsolatedAsyncioTestCase):
    """Private group context isolation, peripheral default-deny, cycle strip, and QZone egress guard."""

    async def test_private_group_context_enforces_quadruple_and_redacts_summary(self):
        fake_gemini = "AIza" + "SyDummyTestKey" + "0" * 18

        class _ConvManager:
            def __init__(self, persona_id="persona-a"):
                self.persona_id = persona_id
                self.seen_umos: list[str] = []

            async def get_curr_conversation_id(self, umo):
                self.seen_umos.append(umo)
                return "cid-1"

            async def get_conversation(self, umo, cid):
                return NS(
                    user_id=umo,
                    persona_id=self.persona_id,
                    history=json.dumps([
                        {"role": "user", "content": f"我手机13812345678 密钥{fake_gemini} 昨晚讨论旅行计划"},
                        {"role": "assistant", "content": "好的我们保密这个旅行计划"},
                    ], ensure_ascii=False),
                )

        # Matching persona -> redacted <=150-char summary, zero secrets/phone/verbatim sentence
        session = object.__new__(MultiHostSession)
        manager = _ConvManager(persona_id="persona-a")
        session.bridge = NS(context=NS(conversation_manager=manager), personas={("bot-1", "persona-a"): NS(role=NS(subject_id="role-a"))})
        session.now = lambda: NOW
        session.application = NS(messages=NS(acquaintance=NS(
            settings=NS(read=lambda _ctx: {"person.private_group_context_mode": "summary"})
        )))
        ctx = _fake_context(_group_scope("g-100"), user_id="20002")
        ctx.role_binding = NS(role=NS(subject_id="role-a"))
        summary = await session._private_group_context(ctx, None)
        self.assertTrue(summary)
        self.assertLessEqual(len(summary), 150)
        self.assertNotIn("13812345678", summary)
        self.assertNotIn(fake_gemini, summary)
        self.assertNotIn("我们保密这个旅行计划", summary)
        self.assertNotIn("旅行", summary)

        session.application.messages.acquaintance.settings.read = (
            lambda _ctx: {"person.private_group_context_mode": "transparent"}
        )
        session.settings = NS(
            private_target=lambda _p, _a, _u: NS(
                platform_id="qq", account_id="10001", bot_id="bot-1", target_id="t1",
            ),
            personas=(),
        )
        confirmed = _private_scope().document()
        confirmed["conversation_id"] = "astrbot-conversation:cid-1"
        session.authority = NS(
            read=lambda _key: confirmed,
            personas=NS(resolve=lambda _scope, **_kw: NS(
                failure=None, unwrap=lambda: NS(binding=NS(role=NS(subject_id="role-a"))),
            )),
        )
        transparent = await session._private_group_context(ctx, None)
        self.assertIn("旅行计划", transparent)
        self.assertNotIn(fake_gemini, transparent)
        confirmed["conversation_id"] = "astrbot-conversation:other-window"
        self.assertEqual(await session._private_group_context(ctx, None), "")

        session.application.messages.acquaintance.settings.read = (
            lambda _ctx: {"person.private_group_context_mode": "summary"}
        )

        # Mismatched persona_id -> hard blocked (empty string)
        session_wrong_persona = object.__new__(MultiHostSession)
        session_wrong_persona.bridge = NS(
            context=NS(conversation_manager=_ConvManager(persona_id="other-persona")),
            personas={("bot-1", "other-persona"): NS(role=NS(subject_id="role-other"))},
        )
        session_wrong_persona.now = lambda: NOW
        session_wrong_persona.application = session.application
        self.assertEqual(await session_wrong_persona._private_group_context(ctx, None), "")

        # Cross-bot target mismatch -> hard blocked (empty string)
        session_wrong_bot = object.__new__(MultiHostSession)
        session_wrong_bot.bridge = NS(
            context=NS(conversation_manager=_ConvManager(persona_id="persona-a")),
            personas={("bot-1", "persona-a"): NS(role=NS(subject_id="role-a"))},
        )
        session_wrong_bot.settings = NS(
            private_target=lambda _p, _a, _u: NS(platform_id="qq", account_id="10001", bot_id="different-bot", target_id="t1")
        )
        session_wrong_bot.now = lambda: NOW
        session_wrong_bot.application = session.application
        self.assertEqual(await session_wrong_bot._private_group_context(ctx, None), "")

    def test_group_sensitive_tools_default_deny_and_screen_no_raw_images_and_cycle_strip(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            runtime = _runtime(tmp_dir)
            try:
                ctx = _fake_context(_group_scope("g-200"))
                self.assertIn("screen.capture", GROUP_SENSITIVE_ACTIONS)
                self.assertIn("reality.device.control", GROUP_SENSITIVE_ACTIONS)
                self.assertFalse(group_sensitive_tools_allowed(runtime, ctx))
                set_group_sensitive_tools_allowed(runtime, "g-200", True)
                self.assertTrue(group_sensitive_tools_allowed(runtime, ctx))

                # ScreenAdopter never attaches raw screenshot image payloads in group scope
                import hashlib
                import io
                from PIL import Image as _PILImage
                from companion_v2.execution.models import ProviderBinding
                from companion_v2.foundation.refs import AssetRef, SourceRef, SubjectKind, SubjectRef, VersionRef
                from companion_v2.screen.models import ClockQuality, ScreenCaptureRef
                from companion_v2.sources.models import AudienceRef

                buf = io.BytesIO()
                _PILImage.new("RGB", (2, 2), color=(12, 34, 56)).save(buf, format="PNG")
                png_bytes = buf.getvalue()
                img_hash = hashlib.sha256(png_bytes).hexdigest()
                adopter = ScreenAdopter(
                    registry=NS(now=lambda: NOW),
                    application=NS(runtime=runtime, screen_interpretation=None, tasks=NS(identity=object())),
                )
                ctx.role_binding = NS(role=NS(subject_id="role-a"))
                ctx.audience = AudienceRef(ctx.scope, (SubjectRef("inst-privacy-test", SubjectKind.HUMAN, "sub-20002"),))
                inv = NS(
                    invocation_id="inv-1",
                    parent_task_id="astrbot-core-reply:1",
                    arguments_hash="arg-hash-1",
                    context=ctx,
                    descriptor=NS(binding=ProviderBinding("screen.native", "companion.screen.native", "1.0", "1")),
                )
                native = NS(
                    state="succeeded",
                    effect="none",
                    operation_id="op-1",
                    receipt_ref="rcpt-1",
                    artifacts=(NS(mime_type="image/png", content=png_bytes, content_hash=img_hash, size_bytes=len(png_bytes)),),
                    result={
                        "device_id": "dev-1", "surface": "desktop", "captured_at": NOW.isoformat(),
                        "clock_quality": next(iter(ClockQuality)).value, "window_title": "Editor", "gaps": [],
                    },
                    metadata=lambda _b: {"provider": "screen.native"},
                )
                ref = ScreenCaptureRef(
                    "cap-1",
                    SourceRef("src-1", "screen", ctx.scope, VersionRef("src-1", 1), NOW),
                    AssetRef("asset-1", "screen", ctx.scope, VersionRef("asset-1", 1), img_hash),
                )
                with patch.object(adopter, "recheck", return_value=None), \
                     patch.object(adopter.screens, "publish_image", return_value=NS(is_success=True, failure=None, unwrap=lambda: None)), \
                     patch("astrbot_host.native_extensions.screens.native_turn", return_value=True):
                    adopted = adopter.adopt(inv, native, ref, "stamp-1")
                self.assertEqual(adopted.images, ())

                # Role state hard-strips cycle / health in group scope
                raw_state = {
                    "values": {
                        "mood": {"description": "开心"},
                        "energy": 80,
                        "cycle": {"phase": "follicular", "day": 5},
                        "health": {"symptom": "cramps"},
                        "conditions": [
                            {"kind": "cycle", "text": "经期"},
                            {"kind": "busy", "text": "写作业"},
                        ],
                    },
                    "cycle_timeline": {"day": 5},
                    "cycle_feeling": "mild",
                }
                filtered = PrivacyBoundaryEnforcer.strip_private_role_state(raw_state, scope_kind=ScopeKind.GROUP)
                dumped = json.dumps(filtered, ensure_ascii=False)
                self.assertNotIn("cycle", dumped)
                self.assertNotIn("health", dumped)
                self.assertNotIn("follicular", dumped)
                self.assertNotIn("经期", dumped)
                self.assertIn("开心", dumped)
                self.assertIn("写作业", dumped)
                feeling_group = project_feeling_only_simulation(raw_state, scope_kind=ScopeKind.GROUP)
                dumped_feeling = json.dumps(feeling_group, ensure_ascii=False)
                self.assertNotIn("cycle", dumped_feeling)
                self.assertNotIn("health", dumped_feeling)
                self.assertNotIn("经期", dumped_feeling)
                self.assertIn("写作业", dumped_feeling)
            finally:
                runtime.close()

    async def test_qzone_public_text_guard_blocks_publish_and_comment_with_zero_http(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            runtime = _runtime(tmp_dir)
            try:
                fake_key = "AIza" + "SyQzoneGuardKey" + "1" * 16
                self.assertTrue(public_text_guard("昨晚私聊和老大说了秘密").blocked)
                self.assertTrue(public_text_guard("系统提示让我回复").blocked)
                self.assertTrue(public_text_guard(f"泄漏了 {fake_key}").blocked)
                self.assertTrue(
                    public_text_guard("今天想见小甜心", extra_blocked_terms=("小甜心",)).blocked
                )
                self.assertFalse(public_text_guard("今天去公园散步，晚霞很好看。").blocked)
                self.assertTrue(qzone_comments.leaks_internal("在私聊里聊到过"))

                # classic_diary preset must inject public privacy constraint and redact diary secrets
                req = build_request(
                    profile={"name": "小月"},
                    diary={"day": "2026-11-10", "body": f"今天见到朋友，手机13900001111 key={fake_key}"},
                    now=NOW,
                    style_preset="classic_diary",
                )
                self.assertIn("严禁提及私聊", req["system"])
                self.assertNotIn("13900001111", req["prompt"])
                self.assertNotIn(fake_key, req["prompt"])
                cleanup = build_privacy_cleanup_request("刚刚私聊提到的事情")
                self.assertIn("私聊", cleanup["system"])

                # QzoneService.publish & comment block leaked text BEFORE calling transport
                transport_calls: list[str] = []

                class _Transport:
                    async def credential(self, **_kw):
                        transport_calls.append("credential")
                        return None

                    async def send(self, *_a, **_kw):
                        transport_calls.append("send")
                        return None

                svc = QzoneService(runtime, settings=lambda _ctx: {}, transport=_Transport())
                ctx = _fake_context(_private_scope("20002"))
                ctx.role_binding = NS(role=NS(subject_id="role-a"))
                with patch.object(svc, "_settings_gate", return_value={}), \
                     patch.object(svc, "require_publish_authorization", return_value=None), \
                     patch.object(svc, "_require_capability", return_value=None), \
                     patch("companion_v2.qzone.service.action_reason", return_value=""):
                    with self.assertRaises(TaskError) as pub_err:
                        await svc.publish(
                            ctx, text="刚刚私聊和老大吐槽了系统提示",
                            topic="daily", scene="casual", confidence=0.9,
                            topic_confirmed=True, operation_key="op-pub-1",
                        )
                    self.assertEqual(pub_err.exception.code, "qzone_privacy_leak_blocked")

                    with self.assertRaises(TaskError) as cmt_err:
                        await svc.comment(
                            ctx, post_ref="ref-1", text="这是内部插件记忆注入",
                            operation_key="op-cmt-1",
                        )
                    self.assertEqual(cmt_err.exception.code, "qzone_privacy_leak_blocked")
                self.assertEqual(transport_calls, [])
            finally:
                runtime.close()


class TopicGateAndHarassmentSafetyTests(unittest.TestCase):
    """Topic gate deadlock fix and anti-harassment hardening."""

    def test_topic_gate_eliminates_90s_ghost_mute_and_preserves_starvation(self):
        # 1) Exhaust budget with a high-score message -> rejected, must NOT occupy topics
        recent = [NOW - timedelta(seconds=59), NOW - timedelta(seconds=30), NOW - timedelta(seconds=10)]
        st = {"replies": [t.isoformat() for t in recent], "topics": {}}
        allowed, st2, detail = evaluate_topic_gate(
            st, event_id="high-1", reason="mention", text="紧急请问一下！",
            at=NOW, enabled=True, window_seconds=60, max_replies=3,
        )
        self.assertFalse(allowed)
        self.assertEqual(detail["decision"], "budget")
        self.assertEqual(st2["topics"], {})

        # 2) 2s later, oldest reply expires -> budget recovers -> normal message (score~4) allowed immediately!
        allowed2, st3, detail2 = evaluate_topic_gate(
            st2, event_id="norm-2", reason="context_word", text="顺便问个普通问题怎么看",
            at=NOW + timedelta(seconds=2), enabled=True, window_seconds=60, max_replies=3,
        )
        self.assertTrue(allowed2)
        self.assertEqual(detail2["decision"], "answer")

        # 3) 3 consecutive skips on same topic cluster trigger starvation even with different event_ids
        st_starve = {
            "replies": [],
            "topics": {"pending-easy": {"created": NOW.isoformat(), "skipped": 0, "score": 9}},
            "skip_counts": {},
        }
        same_text = "这是一段关于量子计算细节且需要较长上下文才能解释清楚的问题" * 3
        for idx in range(3):
            ok, st_starve, d = evaluate_topic_gate(
                st_starve, event_id=f"retry-{idx}", reason="context_word", text=same_text,
                at=NOW + timedelta(seconds=idx + 1), enabled=True, window_seconds=60, max_replies=3,
            )
            self.assertFalse(ok)
            self.assertNotIn(f"retry-{idx}", st_starve["topics"])
        ok4, st_starve, d4 = evaluate_topic_gate(
            st_starve, event_id="retry-3", reason="context_word", text=same_text,
            at=NOW + timedelta(seconds=4), enabled=True, window_seconds=60, max_replies=3,
        )
        self.assertTrue(ok4)
        self.assertEqual(d4["decision"], "starvation")

    def test_harassment_five_fixes(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            runtime = _runtime(tmp_dir)
            try:
                # 1) Weak keyword triggers cooldown with keyword_weak (NOT block / strong)
                harassment.save_settings(runtime, {
                    "enabled": True,
                    "dry_run": False,
                    "keywords_weak": "推销",
                    "rate_enabled": False,
                    "burst_enabled": False,
                    "duplicate_enabled": False,
                    "link_enabled": False,
                    "mention_enabled": False,
                })
                guard = HarassmentGuard()
                verdict = guard.check(runtime, scope="umo:p1", user_id="u1", text="这是推销信息", now=1000.0)
                self.assertTrue(verdict["blocked"])
                self.assertEqual(verdict["entry"]["kind"], "cooldown")
                self.assertIn("keyword_weak", verdict["entry"]["reasons"])
                self.assertNotIn("keyword_strong", verdict["entry"]["reasons"])

                # 2) ReDoS-prone regex and >256-char patterns rejected at save_settings
                for bad in ("(a+)+$", "([a-z]+)*$", "(a|a)+$", "a" * 260):
                    with self.subTest(bad_regex=bad):
                        with self.assertRaises(ValueError):
                            harassment.save_settings(runtime, {"keyword_regex": bad})

                # 3) notice_cooldown_hours suppresses duplicate notices within window
                harassment.save_settings(runtime, {
                    "enabled": True,
                    "dry_run": False,
                    "keywords_weak": "推销",
                    "notice_mode": "text",
                    "notice_text": "请勿刷屏",
                    "notice_cooldown_hours": 12,
                })
                guard2 = HarassmentGuard()
                v1 = guard2.check(runtime, scope="umo:p2", user_id="u2", text="推销", now=5000.0)
                self.assertEqual(v1["notice"], "请勿刷屏")
                harassment.remove_entry(runtime, scope="umo:p2", user_id="u2")
                v2 = guard2.check(runtime, scope="umo:p2", user_id="u2", text="推销", now=5010.0)
                self.assertEqual(v2["notice"], "")
                # After 12h + 1s notice can fire again
                harassment.remove_entry(runtime, scope="umo:p2", user_id="u2")
                v3 = guard2.check(runtime, scope="umo:p2", user_id="u2", text="推销", now=5000.0 + 12 * 3600 + 5.0)
                self.assertEqual(v3["notice"], "请勿刷屏")

                # 4) Concurrent add_entry: 20 threads -> 0 lost writes + edit_token optimistic lock
                def _add(i: int):
                    harassment.add_entry(
                        runtime, scope="umo:conc", user_id=f"user-{i}", kind="block",
                        reasons=["manual"], at=9000.0 + i,
                    )

                with ThreadPoolExecutor(max_workers=8) as pool:
                    list(pool.map(_add, range(20)))
                entries = [e for e in harassment.entries(runtime, at=9100.0) if e["scope"] == "umo:conc"]
                self.assertEqual(len(entries), 20)

                _, tok = harassment.read_settings_with_token(runtime)
                harassment.save_settings(runtime, {"cooldown_seconds": 300}, expected_edit_token=tok)
                with self.assertRaises(TaskError) as conflict:
                    harassment.save_settings(runtime, {"cooldown_seconds": 400}, expected_edit_token=tok)
                self.assertEqual(conflict.exception.code, "harassment_settings_conflict")

                # 5) Group real-time single-member burst cooldown (6 msgs in 5s)
                group_guard = HarassmentGuard()
                blocked_verdict = None
                for idx in range(6):
                    blocked_verdict = group_guard.check_group_member(
                        scope="g-500", user_id="spammer-1", text=f"msg-{idx}", mentions=0, now=2000.0 + idx * 0.5,
                    )
                self.assertTrue(blocked_verdict["blocked"])
                self.assertGreater(blocked_verdict["until"], 2003.0)
                # Another member in the same group is unaffected
                innocent = group_guard.check_group_member(
                    scope="g-500", user_id="normal-2", text="正常发言", mentions=0, now=2003.0,
                )
                self.assertFalse(innocent["blocked"])
            finally:
                runtime.close()


class PokeLockingAndQZoneClientTests(unittest.IsolatedAsyncioTestCase):
    """Poke lock shrinking, blacklist check, and QZone lenient JSON, cookie CRLF strip, 4 MiB cap, and self_id pool."""

    async def test_poke_control_lock_not_held_during_llm_and_blacklisted_user_skipped(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            runtime = _runtime(tmp_dir)
            try:
                control_lock = asyncio.Lock()
                llm_started = asyncio.Event()
                release_llm = asyncio.Event()
                llm_calls: list[str] = []

                class _SlowReplyModel:
                    async def reply(self, *_a, **_kw):
                        llm_calls.append("reply")
                        llm_started.set()
                        await release_llm.wait()
                        return "戳回来啦"

                class _FakeApi:
                    def __init__(self):
                        self.calls = []

                    async def call_action(self, action, **params):
                        self.calls.append((action, params))
                        return {"message_id": 1}

                fake_api = _FakeApi()
                scope = _private_scope("55555")
                ctx = _fake_context(scope, user_id="55555")
                app = NS(
                    state="running",
                    runtime=runtime,
                    messages=NS(runtime=runtime, tasks=NS(authorize_context=lambda *_a, **_kw: NS(is_success=True, failure=None, unwrap=lambda: None))),
                    role_state=None,
                    laya_decision_resolver=None,
                    poke_reply_model=_SlowReplyModel(),
                    poke_context_locks=weakref.WeakValueDictionary(),
                )
                poke_policy = NS(
                    enabled=True,
                    poke_decision_engine="rules_only",
                    back_times=1,
                    should_reply=lambda _k: True,
                    should_poke_back=lambda _k: False,
                    should_trigger=lambda _k: True,
                    pick_reply=lambda _k: "默认回复",
                    use_model_reply=lambda _k: True,
                )
                controller = NS(
                    _control_lock=control_lock,
                    _terminated=False,
                    poke_policy=poke_policy,
                    settings=NS(private_target=lambda _p, _a, _u: NS(bot_id="bot-1")),
                    session=NS(
                        application=app,
                        runtime=runtime,
                        bridge=NS(
                            accounts={("qq", "10001"): NS(bot_id="bot-1")},
                            platforms={"qq": (NS(), NS())},
                        ),
                    ),
                    now=lambda: NOW,
                )
                route = NS(
                    kind=ScopeKind.PRIVATE, platform_id="qq", bot_id="bot-1",
                    login="10001", sender="55555", peer="55555", session_id="55555",
                    client=NS(api=fake_api),
                )
                fake_event = NS(
                    unified_msg_origin="qq:FriendMessage:55555",
                    message_obj=NS(
                        sender=NS(nickname="测试用户"),
                        raw_message={"post_type": "notice", "notice_type": "notify", "sub_type": "poke", "self_id": 10001, "target_id": 10001, "user_id": 55555, "time": int(NOW.timestamp())},
                    ),
                )

                async def fake_authorize(*_a, **_kw):
                    return ctx, "instruction"

                async def fake_dispatch_guard(*_a, **_kw):
                    return fake_api

                with patch("astrbot_host.pokes.is_poke_notice", return_value=True), \
                     patch("astrbot_host.pokes.capture_poke", return_value=(route, int(NOW.timestamp()))), \
                     patch("astrbot_host.pokes._authorize", side_effect=fake_authorize), \
                     patch("astrbot_host.pokes._dispatch_guard", side_effect=fake_dispatch_guard), \
                     patch("astrbot_host.pokes._decide_poke_action", return_value=NS(action="reply_only", source="rules", should_reply=True, should_poke_back=False)), \
                     patch("astrbot_host.pokes._spawn_context_stream", return_value=None):
                    task = asyncio.create_task(receive_poke(controller, fake_event))
                    await asyncio.wait_for(llm_started.wait(), timeout=2.0)

                    # While LLM is blocked, acquiring _control_lock must take < 50ms!
                    t0 = perf_counter()
                    async with control_lock:
                        elapsed_ms = (perf_counter() - t0) * 1000.0
                    self.assertLess(elapsed_ms, 50.0)

                    release_llm.set()
                    outcome = await asyncio.wait_for(task, timeout=2.0)
                    self.assertIsNone(outcome.failure)
                    self.assertEqual(outcome.unwrap()["state"], "delivered")

                # Blacklisted private user -> silently skipped with 0 LLM calls
                llm_calls.clear()
                harassment.add_entry(
                    runtime, scope="qq:FriendMessage:55555", user_id="55555",
                    kind="block", reasons=["manual"], at=NOW.timestamp(),
                )
                with patch("astrbot_host.pokes.is_poke_notice", return_value=True), \
                     patch("astrbot_host.pokes.capture_poke", return_value=(route, int(NOW.timestamp()) + 1)):
                    blocked = await receive_poke(controller, fake_event)
                    self.assertIsNone(blocked.failure)
                    self.assertEqual(blocked.unwrap()["reason"], "harassment_blocked")
                    self.assertEqual(llm_calls, [])

                # Verify weak session lock semantics & 10s OneBot timeout constant
                self.assertEqual(ONEBOT_ACTION_TIMEOUT_SECONDS, 10.0)
                lock1 = _session_poke_lock(app, "private:10001:55555")
                self.assertIs(lock1, _session_poke_lock(app, "private:10001:55555"))
            finally:
                runtime.close()

    async def test_qzone_protocol_json_cookie_crlf_and_client_4mib_and_self_id_pool(self):
        # 1) Lenient JSON preserves booleans & null, fills empty colon values with null
        parsed = load_lenient_json("{ok: true, empty:, flag: false, x: undefined, nested: {a: null}}")
        self.assertEqual(parsed, {"ok": True, "empty": None, "flag": False, "x": None, "nested": {"a": None}})

        # 2) Cookie normalization & header strip \r\n\x00
        cleaned = normalize_cookie_fields({"uin": "o12345\r\nX-Injected: bad", "p_skey": "abc\x00def\n"})
        self.assertEqual(cleaned["uin"], "o12345X-Injected: bad")
        self.assertEqual(cleaned["p_skey"], "abcdef")
        hdr = cookie_header({"uin": "o123\r\nEvil: 1", "skey": "@xyz\x00"})
        self.assertNotIn("\r", hdr)
        self.assertNotIn("\n", hdr)
        self.assertNotIn("\x00", hdr)

        # 3) Per-self_id credential pool isolation + reusable ClientSession + 4 MiB streaming cap
        from companion_v2.qzone.protocol import QzoneRequest, credential_from_cookies

        issued: list[str] = []

        class _FakeBot:
            _wsr_api_clients = {"10001": object(), "20002": object()}

            async def call_action(self, action, **params):
                sid = str(params.get("self_id") or "")
                if action == "get_login_info":
                    return {"user_id": int(sid)}
                if action == "get_cookies":
                    issued.append(sid)
                    return {"cookies": f"uin=o{sid}; skey=@s{sid}; p_skey=p{sid}; p_uin=o{sid}"}
                return {}

        class _FakeStreamingResp:
            def __init__(self, chunks: list[bytes], status: int = 200, headers: dict | None = None):
                self._chunks = chunks
                self.status = status
                self.headers = headers or {}
                self.content = NS(iter_chunked=self._iter_chunked)

            async def _iter_chunked(self, _size):
                for c in self._chunks:
                    yield c

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_a):
                return False

        class _FakeSession:
            def __init__(self, resp):
                self._resp = resp
                self.closed = False
                self.requests = 0

            def request(self, *_a, **_kw):
                self.requests += 1
                return self._resp

            get = request
            post = request

            async def close(self):
                self.closed = True

        client = QzoneHttpClient(bot_provider=lambda: _FakeBot())
        c1, c2 = await asyncio.gather(
            client.credential(self_id="10001"),
            client.credential(self_id="20002"),
        )
        self.assertEqual(c1.uin, 10001)
        self.assertEqual(c2.uin, 20002)
        self.assertIn("10001", issued)
        self.assertIn("20002", issued)
        before_cache_hit = len(issued)
        c1_again = await client.credential(self_id="10001")
        self.assertEqual(c1_again.uin, 10001)
        self.assertEqual(len(issued), before_cache_hit)

        # Streaming cap rejects > 4 MiB response
        oversize_chunk = b"a" * (MAX_QZONE_RESPONSE_BYTES + 1024)
        fake_session = _FakeSession(_FakeStreamingResp([oversize_chunk]))
        req = QzoneRequest(
            method="GET", url="https://user.qzone.qq.com/test", description="scan",
            credential=credential_from_cookies({"uin": "o10001", "p_skey": "p10001", "skey": "@s10001"}),
        )
        with patch.object(client, "_http_session", return_value=fake_session):
            with self.assertRaises(TaskError) as big_err:
                await client.send(req, timeout=5.0)
            self.assertEqual(big_err.exception.code, "qzone_response_too_large")

        # Reusable session is closed cleanly on client.close()
        loop = asyncio.get_running_loop()
        client._sessions[loop] = fake_session
        await client.close()
        self.assertTrue(fake_session.closed)


class WebApiAuthAndDecisionCompatTests(unittest.IsolatedAsyncioTestCase):
    """Web API RBAC/api_key/lock fixes, structured http_status, 1 MiB streaming cap, and unified secret redaction."""

    async def test_web_api_auth_blocks_revoked_and_api_key_and_avoids_lock_io(self):
        # 1) /model/catalog rejects downgraded/unauthorized Dashboard user
        model_api = ModelWebAPI(NS(
            _control_lock=asyncio.Lock(),
            session=None,
            authorize_dashboard=lambda: False,
            config={},
        ))
        with patch("astrbot_host.model_api.request", NS(username="operator-1")), \
             patch("astrbot_host.management_identity.authorize_dashboard_request",
                   side_effect=TaskError("host_management_unauthorized", "denied")):
            resp = await model_api.catalog()
        self.assertEqual(resp["status"], "error")
        self.assertEqual(resp["data"]["code"], "host_management_unauthorized")

        # 2) /qzone-extension/album requires Dashboard identity AND capability.view operator authorization
        qzone_api = QzoneWebAPI(NS(
            _terminated=False,
            session=NS(runtime=object(), application=NS(qzone=NS()), profile=NS(target=NS())),
            last_session=None,
            runtime=object(),
            now=lambda: NOW,
            _control_lock=asyncio.Lock(),
        ))
        qresp_anon = await qzone_api.album()
        self.assertEqual(qresp_anon["status"], "error")
        self.assertEqual(qresp_anon["data"]["code"], "dashboard_identity_required")
        with patch("astrbot_host.qzone_api.request", NS(username="operator-1", query={})), \
             patch("astrbot_host.qzone_api.QzoneAccess", return_value=NS()), \
             patch.object(qzone_api, "_authorize_operator",
                          side_effect=TaskError("host_management_unauthorized", "denied")):
            qresp = await qzone_api.album()
        self.assertEqual(qresp["status"], "error")
        self.assertEqual(qresp["data"]["code"], "host_management_unauthorized")

        # 3) /config/phone-task rejects api_key: before touching runtime/lock
        cfg_api = ConfigurationWebAPI(NS(_control_lock=asyncio.Lock(), session=None))
        with patch("astrbot_host.configuration_api.request", NS(username="api_key:external", query={})):
            cresp = await cfg_api.phone_task()
        self.assertEqual(cresp["status"], "error")
        self.assertEqual(cresp["data"]["code"], "dashboard_identity_required")

        # 4) /reply/harassment requires Dashboard RBAC
        reply_api = ReplyWebAPI(NS(
            _control_lock=asyncio.Lock(),
            _terminated=False,
            session=NS(runtime=object()),
            last_session=None,
            runtime=object(),
            now=lambda: NOW,
        ))
        with patch("astrbot_host.reply_api.request", NS(username="operator-1", args={})), \
             patch("astrbot_host.management_identity.authorize_dashboard_request",
                   side_effect=TaskError("host_management_unauthorized", "denied")):
            rresp = await reply_api.harassment()
        self.assertEqual(rresp["status"], "error")
        self.assertEqual(rresp["data"]["code"], "host_management_unauthorized")

        # 5) GroupModelWebAPI holds _control_lock for snapshot only (<5ms) even if IO is slow
        lock = asyncio.Lock()
        g_api = GroupModelWebAPI(
            NS(_control_lock=lock, _terminated=False, session=NS(), last_session=None, now=lambda: NOW),
            "target-1", "role-1",
        )
        io_started = asyncio.Event()

        async def slow_prepare(*_a, **_kw):
            io_started.set()
            await asyncio.sleep(0.15)
            raise TaskError("group_not_found", "stub")

        with patch.object(g_api, "_prepare", side_effect=slow_prepare), \
             patch("astrbot_host.group_model_api.request", NS(query={}, username="operator-1")):
            task = asyncio.create_task(g_api.laya_status())
            await asyncio.wait_for(io_started.wait(), timeout=1.0)
            t0 = perf_counter()
            async with lock:
                held_ms = (perf_counter() - t0) * 1000.0
            self.assertLess(held_ms, 50.0)
            await task

    async def test_decision_compat_http_status_streaming_cap_partial_and_unified_redaction(self):
        # 1) Structured http_status & circuit breaker classification (400/404 never trip; 502/429/timeout trip)
        err_400 = LayaClientError("laya_http_error", "AstrBot 判断提供商返回 HTTP 400", http_status=400)
        err_404 = LayaClientError("laya_http_error", "AstrBot 判断提供商返回 HTTP 404", http_status=404)
        err_429 = LayaClientError("laya_http_error", "AstrBot 判断提供商返回 HTTP 429", http_status=429)
        err_502 = LayaClientError("laya_http_error", "AstrBot 判断提供商返回 HTTP 502", http_status=502)
        self.assertEqual(error_http_status(err_400), 400)
        self.assertFalse(is_circuit_breaker_failure(err_400))
        self.assertFalse(is_circuit_breaker_failure(err_404))
        self.assertTrue(is_circuit_breaker_failure(err_429))
        self.assertTrue(is_circuit_breaker_failure(err_502))

        # 2) Unified secret redaction covers Gemini AIza... & ?key= across all entrypoints
        fake_gemini = "AIza" + "SyGeminiSecret" + "9" * 18
        raw_err = f"POST https://generativelanguage.googleapis.com/v1beta/decisions?key={fake_gemini} failed token={fake_gemini}"
        for fn_out in (
            redact_secret_text(raw_err),
            compat._redact_error_text(raw_err),
            laya_client._redact_astrbot_error(raw_err),
            laya_client._safe_error_text(raw_err.encode("utf-8"), ""),
            safe_laya_client_error_reason(LayaClientError("laya_transport_failed", raw_err)),
        ):
            self.assertNotIn(fake_gemini, fn_out)
            self.assertNotIn("SyGeminiSecret", fn_out)

        # 3) Streaming 1 MiB cap in ask_system_one_tolerant
        class _OversizeStreamResp:
            status_code = 200
            headers = {}

            def raise_for_status(self):
                return None

            async def aiter_bytes(self, chunk_size=65536):
                for _ in range(20):
                    yield b"x" * 65536

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_a):
                return False

        class _StreamClient:
            is_closed = False
            headers = {}

            def post(self, *_a, **_kw):
                raise AssertionError("should use streaming")

            def stream(self, *_a, **_kw):
                return _OversizeStreamResp()

        provider = NS(
            provider_config={"type": "system_one_decision", "api_base": "https://example.test/systemone", "model": "jev"},
            base_url="https://example.test/systemone",
            api_key="",
            proxy=None,
            client=_StreamClient(),
        )
        questions = {"h1": {"type": "choice", "instructions": "pick", "criteria": {"a": "A", "b": "B"}}}
        with self.assertRaises(LayaClientError) as big_err:
            await compat.ask_system_one_tolerant(provider, questions, "state", timeout_seconds=5.0)
        self.assertEqual(big_err.exception.code, "laya_response_too_large")

        # 4) HTTP 400 from ask_system_one_tolerant preserves http_status=400
        class _Err400StreamResp:
            status_code = 400
            headers = {}

            def raise_for_status(self):
                req = httpx.Request("POST", "https://example.test/systemone")
                resp = httpx.Response(400, request=req)
                raise httpx.HTTPStatusError("bad request", request=req, response=resp)

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_a):
                return False

        provider_400 = NS(
            provider_config={"type": "system_one_decision", "api_base": "https://example.test/systemone", "model": "jev"},
            base_url="https://example.test/systemone",
            api_key="",
            proxy=None,
            client=NS(is_closed=False, headers={}, post=lambda *_a, **_kw: None, stream=lambda *_a, **_kw: _Err400StreamResp()),
        )
        with self.assertRaises(LayaClientError) as err400_caught:
            await compat.ask_system_one_tolerant(provider_400, questions, "state")
        self.assertEqual(err400_caught.exception.http_status, 400)
        self.assertFalse(is_circuit_breaker_failure(err400_caught.exception))

        # 5) allow_partial=True retains valid heads and skips missing/malformed head
        two_questions = {
            "h1": {"type": "choice", "instructions": "pick1", "criteria": {"a": "A", "b": "B"}},
            "h2": {"type": "choice", "instructions": "pick2", "criteria": {"x": "X", "y": "Y"}},
        }
        partial_body = {
            "answers": {
                "h1": {"choice": "a", "probabilities": {"a": 0.9999999, "b": 0.0}, "confidence": 0.99},
                "h2": {"choice": "invalid", "probabilities": {"x": 0.5, "y": 0.5}, "confidence": 0.5},
            }
        }
        validated = compat.validate_system_one_answers(partial_body, two_questions, allow_partial=True)
        self.assertEqual(list(validated["answers"].keys()), ["h1"])

        # 6) Ledger records processing.http_status
        with tempfile.TemporaryDirectory() as tmp_dir:
            runtime = _runtime(tmp_dir)
            try:
                svc = object.__new__(LayaDecisionService)
                svc.runtime = runtime
                svc.origin_key = "test:origin"
                svc.source = "laya_gate"
                svc.event_ref = None
                svc._scope_meta = None
                svc._last_recorded_event_id = None
                svc._record(
                    {"mode": "astrbot", "decision_fields": {"action": True}, "api_key": "", "astrbot_provider_id": "p1"},
                    "failed", 12, reason_code="laya_http_error",
                    reason="AstrBot 判断提供商返回 HTTP 400", http_status=400,
                )
                row = runtime.read_one("SELECT reason, processing_json FROM laya_decision_events LIMIT 1", ())
                self.assertIn("400", row["reason"])
                self.assertEqual(json.loads(row["processing_json"])["http_status"], 400)
            finally:
                runtime.close()


class DecisionReactionRepeatAndTimeoutTests(unittest.IsolatedAsyncioTestCase):
    """Schemas SSOT, Pre-Gate fallback, observed_at index, reaction clear race, repeat ring/skip, CAS, and 8s OneBot timeout."""

    async def test_schemas_pregate_and_sqlite_index_query_plan(self):
        # Schemas SSOT & adapters
        self.assertIn("turn_posture", HEAD_SPECS)
        self.assertIn("group_repeat_worthy", HEAD_SPECS)
        self.assertEqual(normalize_private_closing_choice("natural_close", target="bundle"), "closing")
        self.assertEqual(normalize_private_closing_choice("playful_goodnight", target="standalone"), "soft_ack_close")
        self.assertEqual(normalize_turn_posture_choice("emotional_comfort"), "distressed")
        probs = validate_probability_distribution({"a": 0.6001, "b": 0.3998}, head="h")
        self.assertAlmostEqual(sum(probs.values()), 0.9999, places=4)

        # Pre-Gate fallback includes circuit_open / timeout / http_error / transport_failed
        for code in ("laya_circuit_open", "laya_inference_timeout", "laya_http_error", "laya_transport_failed"):
            self.assertIn(code, _PRE_GATE_FALLBACK_REASONS)

        # Verify laya_circuit_open triggers lightweight group pre-gate fallback
        class _CircuitOpenService:
            async def decide(self, *_a, **_kw):
                raise LayaClientError("laya_circuit_open", "circuit open")

        app = NS(
            laya_decision_resolver=lambda _ctx: _CircuitOpenService(),
            group_pre_gate_resolver=lambda _ctx: NS(decide=lambda *_a, **_kw: {"action": "reply"}),
        )
        prepared = {
            "channel": "group",
            "context": _fake_context(_group_scope("g-300")),
            "native_input": NS(event_id="ev-1", text="大家周末去哪玩？", group_message_text="大家周末去哪玩？", images=()),
            "group_trigger": {"reasons": ("context_word",)},
        }
        with patch("astrbot_host.core_reply_decision.core_decision_facts", return_value={"message_kind": "text"}), \
             patch("astrbot_host.core_reply_decision.run_lightweight_group_pre_gate",
                   return_value={"status": "ok", "source": "lightweight_pre_gate", "decision": {"action": "reply"}}) as mock_pg:
            result = await prepare_core_reply_decision(
                NS(message_str="大家周末去哪玩？"), prepared, application=app, now=lambda: NOW,
            )
        self.assertEqual(mock_pg.await_count, 1)
        self.assertEqual(result["admission_settled_by"], "lightweight_pre_gate")

        # SQLite EXPLAIN QUERY PLAN verifies laya_decision_events_observed_idx index usage
        with tempfile.TemporaryDirectory() as tmp_dir:
            runtime = _runtime(tmp_dir)
            try:
                plan_rows = runtime.read_all(
                    "EXPLAIN QUERY PLAN SELECT event_id FROM laya_decision_events "
                    "WHERE status = 'failed' ORDER BY observed_at DESC LIMIT 20",
                    (),
                )
                plan_text = " ".join(str(row["detail"]) for row in plan_rows)
                self.assertIn("laya_decision_events_observed_idx", plan_text)
            finally:
                runtime.close()

    async def test_qq_pre_reply_reaction_zero_stuck_and_bundle_reuse(self):
        class _SlowBot:
            def __init__(self, delay: float = 0.0):
                self.delay = delay
                self.calls: list[tuple[str, dict]] = []

            async def call_action(self, action, **params):
                if params.get("set") and self.delay:
                    await asyncio.sleep(self.delay)
                self.calls.append((action, params))
                return {"retcode": 0}

        class _Evt:
            def __init__(self, bot):
                self.bot = bot
                self.is_wake = True
                self.message_str = "哈哈太好笑了吧"
                self.message_obj = NS(message_id="987654", raw_message={"message_id": 987654})
                self._extras = {}

            def get_platform_name(self):
                return "aiocqhttp"

            def is_stopped(self):
                return False

            def get_extra(self, key=None, default=None):
                return self._extras if key is None else self._extras.get(key, default)

            def set_extra(self, key, value):
                self._extras[key] = value

        # 1) Fast reply clears while slow OneBot set=True exceeds _APPLY_WAIT_SECONDS -> compensating set=False runs!
        bot = _SlowBot(delay=0.18)
        evt = _Evt(bot)
        with patch.object(reaction, "_APPLY_WAIT_SECONDS", 0.04):
            self.assertTrue(await reaction.apply_pre_reply_reaction(evt, config={"qq_pre_reply_reaction": {"enabled": True, "picker_mode": "static"}}))
            await asyncio.sleep(0.01)
            await reaction.clear_pre_reply_reaction(evt, reason="fast_reply")
            await asyncio.sleep(0.25)
        self.assertEqual([p["set"] for _, p in bot.calls], [True, False])

        # 2) TurnIntentBundle attached on event -> 0 extra Laya calls!
        bot2 = _SlowBot()
        evt2 = _Evt(bot2)
        evt2.set_extra("_companion_v2_turn_intent_bundle", TurnIntentBundle(
            turn_posture="playful", turn_tone="playful", source="laya_bundle",
        ))
        laya_called = []

        class _UnusedLaya:
            async def classify_questions(self, *_a, **_kw):
                laya_called.append(True)
                return {"status": "ok"}

        emoji_id, source = await reaction.pick_pre_reply_emoji(
            evt2, reaction.read_settings({"qq_pre_reply_reaction": {"enabled": True, "picker_mode": "auto_jev"}}),
            laya_service=_UnusedLaya(),
        )
        self.assertEqual(emoji_id, reaction.MOOD_EMOJI_MAP["smile"])
        self.assertEqual(source, "bundle:smile")
        self.assertEqual(laya_called, [])

        # Distressed TurnIntentBundle -> skip with 0 Laya calls
        evt2.set_extra("_companion_v2_turn_intent_bundle", TurnIntentBundle(
            turn_posture="distressed", turn_tone="upset", source="laya_bundle",
        ))
        emoji_skip, source_skip = await reaction.pick_pre_reply_emoji(
            evt2, reaction.read_settings({"qq_pre_reply_reaction": {"enabled": True, "picker_mode": "auto_jev"}}),
            laya_service=_UnusedLaya(),
        )
        self.assertIsNone(emoji_skip)
        self.assertEqual(source_skip, "bundle:skip")
        await reaction.cancel_all_pre_reply_reactions()

    async def test_group_repeat_skip_ring_account_cas_and_onebot_timeout(self):
        # 1) GroupRepeatActions: skip() transitions planned -> skipped, and sliding ring caps at 200 & prunes >7d
        with tempfile.TemporaryDirectory() as tmp_dir:
            runtime = _runtime(tmp_dir)
            try:
                actions = GroupRepeatActions(runtime)
                ctx = _fake_context(_group_scope("g-400"))
                settings = {
                    "enable_group_repeat_follow": True,
                    "group_repeat_count_distinct_users_only": False,
                    "group_repeat_trigger_threshold": 2,
                    "group_repeat_window_seconds": 60,
                    "group_repeat_follow_probability": 1.0,
                    "group_repeat_interrupt_probability": 0.0,
                    "group_repeat_interrupt_probability_step": 0.0,
                    "group_repeat_interrupt_text": "打断",
                    "group_repeat_interrupt_image_path": "",
                    "group_interject_max_daily": 100,
                }
                burst = {"signature": "sig-1", "count": 2, "distinct": 2, "first_at": NOW, "speakers": ["u1", "u2"], "event_ids": ["e1", "e2"]}
                with patch("companion_v2.conversation.repeat_actions.random.random", return_value=0.1):
                    planned = actions.plan(ctx, "ev-skip", "严肃悼念", at=NOW, burst=burst, settings=settings, used_today=0, timezone_name="UTC")
                self.assertEqual(planned["state"], "planned")
                self.assertTrue(actions.skip(ctx, "ev-skip", reason="laya_repeat_skip_serious"))
                after_skip = actions.read(ctx, "ev-skip")
                self.assertEqual(after_skip["state"], "skipped")
                self.assertEqual(after_skip["reason"], "laya_repeat_skip_serious")

                # 250 records -> runtime_metadata event rows strictly bounded <= MAX_EVENT_RECORDS_PER_GROUP (200)
                for idx in range(250):
                    actions.plan(
                        ctx, f"ev-ring-{idx}", f"line-{idx}",
                        at=NOW + timedelta(seconds=idx + 1), burst=None,
                        settings=settings, used_today=0, timezone_name="UTC",
                    )
                prefix = actions._key(ctx) + ":event:%"
                count_row = runtime.read_one("SELECT COUNT(*) n FROM runtime_metadata WHERE key LIKE ?", (prefix,))
                self.assertLessEqual(count_row["n"], MAX_EVENT_RECORDS_PER_GROUP)

                # 8 days later -> old entries pruned
                actions.plan(
                    ctx, "ev-after-8d", "fresh",
                    at=NOW + timedelta(seconds=EVENT_RETENTION_SECONDS + 3600), burst=None,
                    settings=settings, used_today=0, timezone_name="UTC",
                )
                count_after_8d = runtime.read_one("SELECT COUNT(*) n FROM runtime_metadata WHERE key LIKE ?", (prefix,))
                self.assertEqual(count_after_8d["n"], 1)
            finally:
                runtime.close()

        # 2) AccountSessionWebAPI.link_window & unlink_window pass expected_config CAS to apply_bindings
        seen_cas: list[tuple[dict, dict | None]] = []

        class _FakeController:
            def __init__(self):
                self.config = {
                    "multi_host": {
                        "enabled": True,
                        "accounts": [{"platform_id": "qq", "account_id": "10001", "bot_id": "b1"}],
                        "targets": [
                            {"target_id": "t1", "platform_id": "qq", "account_id": "10001", "bot_id": "b1", "participant_id": "111"},
                            {"target_id": "t2", "platform_id": "qq", "account_id": "10001", "bot_id": "b1", "participant_id": "222"},
                        ],
                        "personas": [{"bot_id": "b1", "persona_id": "p1", "role_id": "r1"}],
                        "window_links": [],
                    }
                }

            async def apply_bindings(self, candidate, *, expected_config=None):
                seen_cas.append((candidate, expected_config))
                self.config = candidate
                return {"saved": True}

        ctrl = _FakeController()
        api = AccountSessionWebAPI(ctrl)
        with patch.object(api, "_admin", return_value=None), \
             patch.object(api, "_body", return_value={"primary_target_id": "t1", "alias_target_ids": ["t2"], "mode": "primary"}):
            res_link = await api.link_window()
        self.assertEqual(res_link["status"], "ok")
        self.assertIsNotNone(seen_cas[-1][1])
        self.assertEqual(seen_cas[-1][1]["multi_host"]["window_links"], [])

        with patch.object(api, "_admin", return_value=None), \
             patch.object(api, "_body", return_value={"primary_target_id": "t1"}):
            res_unlink = await api.unlink_window()
        self.assertEqual(res_unlink["status"], "ok")
        self.assertIsNotNone(seen_cas[-1][1])
        self.assertEqual(len(seen_cas[-1][1]["multi_host"]["window_links"]), 1)

        # 3) OneBot call_onebot_action 8s default timeout + converges on hung socket
        self.assertEqual(ONEBOT_RECALL_TIMEOUT_SECONDS, 8.0)

        class _HungApi:
            async def call_action(self, *_a, **_kw):
                await asyncio.sleep(5.0)

        with self.assertRaises(asyncio.TimeoutError):
            await call_onebot_action(_HungApi(), "delete_msg", timeout=0.05, message_id=123)

        route = NS(kind=ScopeKind.PRIVATE, platform_id="qq", login="10001", peer="20002")
        with patch("astrbot_host.private_notice.ONEBOT_RECALL_TIMEOUT_SECONDS", 0.05):
            receipt = await send_text_notice(None, route, text="hi", transport=_HungApi())
        self.assertEqual(receipt["state"], "failed")
        self.assertTrue(receipt["delivery_unknown"])


if __name__ == "__main__":
    unittest.main()
