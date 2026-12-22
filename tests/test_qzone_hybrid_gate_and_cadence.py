"""QQ Zone hybrid gate, material-delta fingerprint, anti-essay cadence, and comment triage tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

# Import the host fixture before companion_v2 / AstrBot SDK imports so ASTRBOT_ROOT stays isolated.
from tests.multi_host_support import MultiFixture
from tests.test_qzone_extension import FakeTransport
from tests.test_qzone_life_publish import _configure_qzone_role, _patch_role_config, _save_role_profile_and_diary

from astrbot_host.laya_client import LayaDecisionClient
from astrbot_host.management_identity import dashboard_operator
from astrbot_host.qzone_life_publish import QzoneLifePublisher
from companion_v2.capabilities.qzone_access import QzoneAccess
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.configuration.service import ConfigurationService
from companion_v2.decision.client import LayaClientError
from companion_v2.decision.prompt import QZONE_GATE_CHOICES
from companion_v2.decision.service import LayaDecisionService
from companion_v2.decision.store import LayaSettingsStore
from companion_v2.execution.models import TaskContext
from companion_v2.foundation.refs import (
    AudienceRef,
    OperationRef,
    RoleOwnerRef,
    ScopeKind,
    ScopeRef,
    SubjectKind,
    SubjectRef,
    VersionRef,
)
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, AuthorizationTier, RoleBinding
from companion_v2.identity_policy.personas import (
    ConversationRoute,
    PersonaBinding,
    PersonaDirectory,
    PersonaSelector,
    SelectorKind,
)
from companion_v2.identity_policy.repository import PersistentIdentityDirectory
from companion_v2.qzone import life_publish
from companion_v2.qzone.comment_scan import CommentScanner
from companion_v2.qzone.configuration import (
    GATE_ENGINES,
    GROUP as QZONE_GROUP,
    OWNER as QZONE_OWNER,
    QzoneConfigurationOwner,
    QzoneSettings,
    configuration_fields,
    target_for as qzone_target_for,
)
from companion_v2.qzone.hybrid_gate import (
    QzoneHybridGate,
    normalize_gate_engine,
    parse_llm_gate_choice,
    resolve_routed_light_provider,
)
from companion_v2.qzone.inbox import CommentInbox, LIKE_ONLY, READY, SKIP_LOW_INFO, triage_comment
from companion_v2.qzone.policy import QzoneRuntimeState, note_material_fingerprint, note_publish
from companion_v2.qzone.references import QzonePost
from companion_v2.qzone.service import owner_key
from companion_v2.role_work.models import RoleActivity, RoleActivityState
from companion_v2.storage.runtime import StorageRuntime


NOW = datetime(2026, 11, 10, 4, 0, tzinfo=timezone.utc)  # 12:00 Asia/Shanghai
DAY = "2026-11-10"


class GateConfigTests(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory(prefix="companion-qzone-gate-cfg-")
        self.runtime = StorageRuntime.open(
            data_root=Path(self._tmp.name) / "v2", installation_id="inst-qzone-gate-cfg",
        )
        scope = ScopeRef("inst-qzone-gate-cfg", "qq-main", ScopeKind.PRIVATE, "u-1", bot_id="bot-1",
                         account_id="100", conversation_id="conv-1", session_id="u-1")
        subject = SubjectRef("inst-qzone-gate-cfg", SubjectKind.HUMAN, "u-1")
        role = SubjectRef("inst-qzone-gate-cfg", SubjectKind.BOT, "role-1")
        identities = PersistentIdentityDirectory(self.runtime)
        identities.bind(
            binding_id="binding-gate-cfg",
            principal=AuthenticatedHostPrincipal("inst-qzone-gate-cfg", "fixture-host", "qq-main", "100"),
            subject=subject, valid_from=NOW, expected_revision=1,
        )
        for capability in ("conversation.reply", "configuration.read", "configuration.write"):
            identities.issue_grant(
                grant_id=f"grant-{capability}", subject=subject, scope=scope,
                capability=capability, tier=AuthorizationTier.CORE, valid_from=NOW,
                expected_revision=identities.revision,
            )
        self.actor = identities.resolve_authenticated(
            AuthenticatedHostPrincipal("inst-qzone-gate-cfg", "fixture-host", "qq-main", "100"),
            observed_at=NOW,
        ).unwrap()
        personas = PersonaDirectory(self.runtime)
        personas.register_route(ConversationRoute(scope, user=subject), observed_at=NOW)
        personas.set_binding(
            PersonaBinding("base", PersonaSelector("inst-qzone-gate-cfg", SelectorKind.BOT, bot_id="bot-1"),
                           role, 0, NOW, "fixture", "admin"),
            expected_revision=0, observed_at=NOW,
        )
        self.context = TaskContext(self.actor, RoleBinding(scope, role, 1), AudienceRef(scope, (subject,)))
        self.owner = QzoneConfigurationOwner(self.runtime)
        self.service = ConfigurationService(
            self.runtime,
            FieldRegistry(version="qzone-config-gate.v1", fields=configuration_fields()),
            owners=(self.owner,),
        )
        self.settings = QzoneSettings(self.service)

    def tearDown(self):
        self.runtime.close()
        self._tmp.cleanup()

    def _patch(self, value, key):
        target = qzone_target_for(self.context)
        snap = self.service.read(self.actor, target=target, group_id=QZONE_GROUP, observed_at=NOW).unwrap()
        return self.service.patch(
            self.actor, target=target, group_id=QZONE_GROUP,
            operation=OperationRef(key, self.owner.owner_id, self.context.scope,
                                   VersionRef(key + "-lin", 1), key),
            expected_edit_token=snap.edit_token,
            changes={f"{QZONE_GROUP}.qzone_gate_engine": value},
            observed_at=NOW,
        )

    def test_gate_engine_defaults_to_auto_jev_and_validates_closed_modes(self):
        self.assertEqual(self.settings.read(self.context, NOW)["qzone_gate_engine"], "auto_jev")
        for idx, engine in enumerate(GATE_ENGINES):
            self._patch(engine, f"gate-ok-{idx}").unwrap()
            self.assertEqual(self.settings.read(self.context, NOW)["qzone_gate_engine"], engine)
        for idx, bad in enumerate(("", "jev", "auto", "off", 1, True)):
            with self.subTest(bad=bad):
                self.assertFalse(self._patch(bad, f"gate-bad-{idx}").is_success)
        self.assertEqual(normalize_gate_engine({"qzone_gate_engine": "llm"}), "llm")
        self.assertEqual(normalize_gate_engine({"qzone_gate_engine": "unknown"}), "auto_jev")
        self.assertEqual(normalize_gate_engine(None), "auto_jev")


class Tier1MaterialDeltaAndCadenceTests(unittest.TestCase):
    def test_material_fingerprint_is_deterministic_and_sensitive_to_real_changes(self):
        self.assertEqual(life_publish.material_fingerprint(), "")
        self.assertTrue(life_publish.has_material_delta("", "abc123"))
        self.assertTrue(life_publish.has_material_delta("abc123", ""))

        fp1 = life_publish.material_fingerprint(
            diaries=[{"local_date": DAY, "body": "午后煮了红茶，翻完半本旧画册。"}],
            activities=[{"state": "completed", "description": "整理书桌", "checkpoint": "理完抽屉"}],
            schedules=[{"state": "accepted", "title": "去买花", "detail": "路口花店",
                        "start": "2026-11-10T10:00", "end": "2026-11-10T11:00"}],
        )
        # Reordered dict keys & extra whitespace must produce identical fingerprint.
        fp1_same = life_publish.material_fingerprint(
            diaries=[{"body": "午后煮了红茶，   翻完半本旧画册。", "local_date": DAY}],
            activities=[{"checkpoint": "理完抽屉", "description": "整理书桌", "state": "completed"}],
            schedules=[{"end": "2026-11-10T11:00", "start": "2026-11-10T10:00",
                        "detail": "路口花店", "title": "去买花", "state": "accepted"}],
        )
        self.assertTrue(fp1)
        self.assertEqual(fp1, fp1_same)
        self.assertFalse(life_publish.has_material_delta(fp1_same, fp1))

        # Changing any material (checkpoint / reflection / diary / schedule) invalidates match.
        fp2 = life_publish.material_fingerprint(
            diaries=[{"local_date": DAY, "body": "午后煮了红茶，翻完半本旧画册。"}],
            activities=[{"state": "completed", "description": "整理书桌", "checkpoint": "又翻出旧胶片"}],
            schedules=[{"state": "accepted", "title": "去买花", "detail": "路口花店",
                        "start": "2026-11-10T10:00", "end": "2026-11-10T11:00"}],
        )
        self.assertNotEqual(fp1, fp2)
        self.assertTrue(life_publish.has_material_delta(fp2, fp1))

        # Runtime state round-trip preserves last_material_fingerprint.
        st = note_material_fingerprint(QzoneRuntimeState(), fp2)
        restored = QzoneRuntimeState.restore(st.document())
        self.assertEqual(restored.last_material_fingerprint, fp2)
        st2 = note_publish(restored, text="翻出几卷旧胶片。", at=NOW, day=DAY)
        self.assertEqual(st2.last_material_fingerprint, fp2)

    def test_anti_essay_cadence_replaces_rigid_length_and_bans_consecutive_openers(self):
        # Plain text and JSON image modes must NOT contain the rigid 60-150 word essay directive.
        plain_req = life_publish.build_request({"name": "清河"}, "傍晚去河堤吹风。", now=NOW)
        json_req = life_publish.build_request(
            {"name": "清河"}, "傍晚去河堤吹风。", now=NOW, can_generate_image=True,
        )
        self.assertNotIn("60 到 150 字", plain_req["prompt"])
        self.assertNotIn("60到150字", plain_req["prompt"])
        self.assertNotIn("60 到 150 字", json_req["prompt"])
        self.assertNotIn("60到150字", json_req["prompt"])
        self.assertIn("12 到 35 字", plain_req["prompt"])

        # After a longer post (>40 chars), cadence shifts to short_fragment (12-35 chars).
        long_post = "下午在窗边泡了一壶乌龙茶，阳光顺着木桌斜斜铺开，翻完两章旧杂志整个人松快了不少。"
        short_cadence = life_publish.cadence_profile((long_post,), now=NOW)
        self.assertEqual(short_cadence.mode, "short_fragment")
        self.assertEqual((short_cadence.min_chars, short_cadence.max_chars), (12, 35))
        req_after_long = life_publish.build_request(
            {"name": "清河"}, "阳台风很大。", now=NOW, recent_publish_texts=(long_post,),
        )
        self.assertIn("12 到 35 字", req_after_long["prompt"])

        # After two consecutive short fragments, cadence opens a 50-100 char medium_share slot.
        two_shorts = ("热茶刚泡好，窗外风有点凉。", "路口花店的桔梗今天挺新鲜。")
        med_cadence = life_publish.cadence_profile(two_shorts, now=NOW)
        self.assertEqual(med_cadence.mode, "medium_share")
        self.assertEqual((med_cadence.min_chars, med_cadence.max_chars), (50, 100))

        # Consecutive "刚" and "今天" openers are explicitly banned.
        gang_cadence = life_publish.cadence_profile(("刚把书架擦干净，手有点酸。",), now=NOW)
        self.assertIn("刚", gang_cadence.banned_openers)
        self.assertIn("刚刚", gang_cadence.banned_openers)
        gang_req = life_publish.build_request(
            {"name": "清河"}, "煮了面。", now=NOW, recent_publish_texts=("刚把书架擦干净，手有点酸。",),
        )
        self.assertIn("禁止连续以", gang_req["prompt"])
        self.assertIn("刚", gang_req["prompt"])

        jintian_cadence = life_publish.cadence_profile(("今天在阳台晒了半小时太阳。",), now=NOW)
        self.assertIn("今天", jintian_cadence.banned_openers)
        self.assertIn("今早", jintian_cadence.banned_openers)

        # Heuristic essay detector flags overlong text and banned consecutive openers
        # (semantic essay detection lives in Tier-2 Laya/LLM draft_quality gate).
        is_essay, reasons = life_publish.looks_like_ai_diary_essay(
            "今天真是治愈的一天，忙碌之余感受到了生活的温柔与小确幸。\n\n第二段继续写写感想。\n\n第三段再总结一下。",
            cadence=jintian_cadence,
        )
        self.assertTrue(is_essay)
        self.assertIn("banned_consecutive_opener", reasons)
        self.assertIn("multi_paragraph", reasons)

        is_natural, natural_reasons = life_publish.looks_like_ai_diary_essay(
            "窗台风突然大了，收衣服差点吹跑一只袜子。", cadence=short_cadence,
        )
        self.assertFalse(is_natural)
        self.assertEqual(natural_reasons, ())


class Tier1CommentTriageTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory(prefix="companion-qzone-triage-")
        self.runtime = StorageRuntime.open(
            data_root=Path(self._tmp.name) / "v2", installation_id="inst-qzone-triage",
        )
        self.inbox = CommentInbox(self.runtime, now=lambda: NOW)

    def tearDown(self):
        self.runtime.close()
        self._tmp.cleanup()

    def test_pure_emoji_and_single_word_low_info_route_to_like_only_or_skip_in_0ms(self):
        # Structural low-info tokens (emoji, QQ face codes, repeated chars/digits) route in 0ms.
        for text in ("666", "👍", "👍👍", "哈哈哈", "[em]e100[/em]", "[doge]", "❤️❤️"):
            with self.subTest(like_only=text):
                res = triage_comment(text)
                self.assertEqual(res.action, "like_only")
                self.assertEqual(res.reason, LIKE_ONLY)
                self.assertFalse(res.ambiguous)

        # Short semantic words defer to Tier-2 Laya comment_triage (gate_choice) instead of a static lexicon.
        for text in ("赞", "好耶", "好耶！", "nb", "yyds", "打卡", "贴贴", "nice!"):
            with self.subTest(ambiguous_short=text):
                tier1 = triage_comment(text)
                self.assertTrue(tier1.ambiguous)
                routed = triage_comment(text, gate_choice="like_only")
                self.assertEqual(routed.action, "like_only")
                self.assertEqual(routed.reason, LIKE_ONLY)

        for text in ("", "   ", "...", "！！！", "。。。"):
            with self.subTest(skip=text):
                res = triage_comment(text)
                self.assertEqual(res.action, "skip")
                self.assertEqual(res.reason, SKIP_LOW_INFO)

        # Explicit question marks & longer substantive replies never get marked ambiguous.
        for text in ("好看吗？", "我也去过这家店，他们家的桂花拿铁特别香！"):
            with self.subTest(reply=text):
                res = triage_comment(text)
                self.assertEqual(res.action, "reply")
                self.assertEqual(res.reason, READY)
                self.assertFalse(res.ambiguous)

        # Short ambiguous comments pass Tier 1 as READY + ambiguous=True for optional Tier 2.
        amb = triage_comment("真羡慕啊")
        self.assertEqual(amb.action, "reply")
        self.assertEqual(amb.reason, READY)
        self.assertTrue(amb.ambiguous)

    async def test_inbox_and_scanner_route_low_info_without_consuming_reply_budget(self):
        low = self.inbox.decide(
            platform="qq-main", login="100", post_tid="tid-1", comment_id="c-low",
            uin="7", name="路人甲", content="666 👍", at=NOW,
        )
        self.assertFalse(low.should_reply)
        self.assertTrue(low.should_like_only)
        self.assertEqual(low.reason, LIKE_ONLY)

        class _FakeService:
            def __init__(self, settings, items):
                self._settings = settings
                self._items = items

            def configuration(self, _ctx, _at):
                return self._settings

            def state(self, _ctx):
                return QzoneRuntimeState()

            async def scan(self, _ctx, *, scope, limit, detail):
                return {"scope": scope, "count": len(self._items), "items": self._items}

        service = _FakeService(
            {"enabled": True, "comment_enabled": True, "comment_recent_posts": 5,
             "action_min_interval_minutes": 30, "max_actions_per_tick": 1,
             "qzone_gate_engine": "rules_only"},
            [{"post_ref": "ref-1", "post_id": "tid-1", "author": "角色", "text": "午后喝了柠檬茶",
              "comments": [
                  {"author_uin": "11", "author": "甲", "text": "👍", "at": "1759000001"},
                  {"author_uin": "12", "author": "乙", "text": "666", "at": "1759000002"},
                  {"author_uin": "13", "author": "丙", "text": "这家柠檬茶好喝吗？", "at": "1759000003"},
              ]}],
        )
        scanner = CommentScanner(
            service=service, inbox=self.inbox, runtime=self.runtime,
            platform="qq-main", login="100", now=lambda: NOW,
        )
        plan = await scanner.scan(owner="owner-1", context=NS(), at=NOW)
        self.assertTrue(plan.due)
        # Budget is 1: both low-info comments routed to like_only, leaving the budget intact for the real question!
        self.assertEqual(len(plan.like_only), 2)
        self.assertEqual([c.author for c in plan.like_only], ["甲", "乙"])
        self.assertEqual(len(plan.candidates), 1)
        self.assertEqual(plan.candidates[0].author, "丙")
        self.assertEqual(plan.candidates[0].text, "这家柠檬茶好喝吗？")


class Tier2LayaJevAndHybridGateUnitTests(unittest.IsolatedAsyncioTestCase):
    async def test_laya_client_and_service_classify_qzone_gate_jev_and_record_ledger(self):
        with TemporaryDirectory(prefix="companion-qzone-jev-") as tmp:
            root = Path(tmp)
            runtime = StorageRuntime.open(data_root=root / "v2", installation_id="inst-jev")
            try:
                store = LayaSettingsStore(root)
                # Disabled by default -> skipped in 0ms without calling client.
                svc_off = LayaDecisionService(
                    store, runtime=runtime, origin_key="origin-qzone", client_factory=LayaDecisionClient,
                )
                skipped = await svc_off.classify_qzone_gate("post_worthy", {"user_text": "素材"})
                self.assertEqual(skipped, {"status": "skipped", "reason": "laya_disabled"})

                # Enable JEV mode and mock _post response for each of the 3 closed-vocab kinds.
                store.update(
                    store.read()["revision"],
                    {"enabled": True, "mode": "jev", "endpoint": "https://jev.example.test/v1"},
                )
                svc_on = LayaDecisionService(
                    store, runtime=runtime, origin_key="origin-qzone", client_factory=LayaDecisionClient,
                )
                svc_on.set_trace(event_ref="qzone-test-1", source="qzone_gate")

                for kind, choice in (("post_worthy", "skip"),
                                     ("draft_quality", "ai_diary_essay"),
                                     ("comment_triage", "like_only")):
                    jev_body = json.dumps({
                        "choices": [{"message": {"content": json.dumps({
                            "answers": {kind: {"type": "choice", "choice": choice}}
                        })}}]
                    })
                    with patch.object(LayaDecisionClient, "_post", AsyncMock(return_value=jev_body)):
                        res = await svc_on.classify_qzone_gate(kind, {"user_text": "测试文本"})
                    self.assertEqual(res["status"], "ok")
                    self.assertEqual(res["choice"], choice)
                    self.assertIn(choice, QZONE_GATE_CHOICES[kind])

                # Verify ledger recorded safely under allowed source + logical_source="qzone_gate".
                row = runtime.read_one(
                    "SELECT source, status, mode, processing_json FROM laya_decision_events "
                    "WHERE origin_key = ? AND status = 'ok' ORDER BY rowid DESC LIMIT 1",
                    ("origin-qzone",),
                )
                self.assertIsNotNone(row)
                self.assertEqual(row["mode"], "jev")
                processing = json.loads(row["processing_json"])
                self.assertEqual(processing.get("logical_source"), "qzone_gate")

                # Reject unsupported choices strictly.
                bad_body = json.dumps({
                    "choices": [{"message": {"content": json.dumps({
                        "answers": {"post_worthy": {"type": "choice", "choice": "invented"}}
                    })}}]
                })
                with patch.object(LayaDecisionClient, "_post", AsyncMock(return_value=bad_body)):
                    with self.assertRaises(LayaClientError) as ctx_err:
                        await svc_on.classify_qzone_gate("post_worthy", {"user_text": "测试"})
                self.assertEqual(ctx_err.exception.code, "laya_contract_invalid")
            finally:
                runtime.close()

    async def test_hybrid_gate_modes_auto_jev_llm_and_rules_only_for_comments_and_drafts(self):
        jev_service = NS(
            store=NS(raw=lambda: {"enabled": True}),
            classify_qzone_gate=AsyncMock(return_value={"status": "ok", "choice": "like_only"}),
        )
        llm_provider = NS(
            text_chat=AsyncMock(return_value=NS(completion_text='{"decision":"like_only","reason":"轻附和"}')),
        )
        gate = QzoneHybridGate(
            laya_resolver=lambda _ctx: jev_service,
            llm_provider_resolver=lambda _ctx, **_kw: llm_provider,
        )

        # 1. rules_only: zero JEV, zero LLM calls!
        r_rules = await gate.triage_comment(
            NS(), {"qzone_gate_engine": "rules_only"},
            post_text="今天出门买了花", comment_text="真羡慕啊", author="小雨", at=NOW,
        )
        self.assertEqual(r_rules.choice, "reply")
        self.assertEqual(r_rules.tier, "rules")
        jev_service.classify_qzone_gate.assert_not_awaited()
        llm_provider.text_chat.assert_not_awaited()

        # 2. auto_jev with Laya enabled: uses JEV (~30ms), zero LLM calls!
        r_jev = await gate.triage_comment(
            NS(), {"qzone_gate_engine": "auto_jev"},
            post_text="今天出门买了花", comment_text="真羡慕啊", author="小雨", at=NOW,
        )
        self.assertEqual(r_jev.choice, "like_only")
        self.assertEqual(r_jev.tier, "jev")
        jev_service.classify_qzone_gate.assert_awaited_once()
        llm_provider.text_chat.assert_not_awaited()

        # 3. auto_jev when JEV errors -> silent fallback to Tier 1 (never crashes, zero LLM calls).
        jev_down = NS(
            store=NS(raw=lambda: {"enabled": True}),
            classify_qzone_gate=AsyncMock(side_effect=LayaClientError("laya_transport_failed", "down")),
        )
        gate_fallback = QzoneHybridGate(
            laya_resolver=lambda _ctx: jev_down,
            llm_provider_resolver=lambda _ctx, **_kw: llm_provider,
        )
        r_fb = await gate_fallback.triage_comment(
            NS(), {"qzone_gate_engine": "auto_jev"},
            post_text="买了花", comment_text="真羡慕啊", author="小雨", at=NOW,
        )
        self.assertEqual(r_fb.choice, "reply")
        self.assertTrue(r_fb.fallback)
        self.assertEqual(r_fb.tier, "rules")
        llm_provider.text_chat.assert_not_awaited()

        # 4. llm mode: uses routed light LLM directly!
        r_llm = await gate.triage_comment(
            NS(), {"qzone_gate_engine": "llm"},
            post_text="买了花", comment_text="真羡慕啊", author="小雨", at=NOW,
        )
        self.assertEqual(r_llm.choice, "like_only")
        self.assertEqual(r_llm.tier, "llm")
        llm_provider.text_chat.assert_awaited_once()

        # parse_llm_gate_choice handles fenced JSON and rejects invalid payloads.
        self.assertEqual(
            parse_llm_gate_choice('```json\n{"decision":"ai_diary_essay"}\n```',
                                  allowed=QZONE_GATE_CHOICES["draft_quality"]),
            "ai_diary_essay",
        )
        self.assertIsNone(parse_llm_gate_choice("nonsense", allowed=QZONE_GATE_CHOICES["post_worthy"]))

    async def test_comment_scanner_tier2_downgrades_ambiguous_short_comment_and_skips_clear_question(self):
        with TemporaryDirectory(prefix="companion-qzone-scan-tier2-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="inst-scan-t2")
            try:
                inbox = CommentInbox(runtime, now=lambda: NOW)
                jev_calls = []

                async def _classify(kind, facts, timeout_seconds=None):
                    jev_calls.append((kind, facts["comment_text"]))
                    return {"status": "ok", "choice": "like_only"}

                jev_service = NS(store=NS(raw=lambda: {"enabled": True}), classify_qzone_gate=_classify)
                gate = QzoneHybridGate(laya_resolver=lambda _ctx: jev_service)

                class _FakeSvc:
                    def configuration(self, _ctx, _at):
                        return {"enabled": True, "comment_enabled": True, "comment_recent_posts": 5,
                                "action_min_interval_minutes": 30, "max_actions_per_tick": 2,
                                "qzone_gate_engine": "auto_jev"}

                    def state(self, _ctx):
                        return QzoneRuntimeState()

                    async def scan(self, _ctx, *, scope, limit, detail):
                        return {"scope": scope, "count": 1, "items": [{
                            "post_ref": "ref-9", "post_id": "tid-9", "author": "角色", "text": "午后煮了红茶",
                            "comments": [
                                {"author_uin": "21", "author": "甲", "text": "真羡慕啊", "at": "1759000010"},
                                {"author_uin": "22", "author": "乙", "text": "什么牌子的红茶呀？", "at": "1759000011"},
                            ],
                        }]}

                scanner = CommentScanner(
                    service=_FakeSvc(), inbox=inbox, runtime=runtime,
                    platform="qq-main", login="100", now=lambda: NOW, gate=gate,
                )
                plan = await scanner.scan(owner="owner-t2", context=NS(), at=NOW)
                # Only the ambiguous short comment ("真羡慕啊") called JEV; clear question bypassed Tier 2.
                self.assertEqual(jev_calls, [("comment_triage", "真羡慕啊")])
                self.assertEqual(len(plan.like_only), 1)
                self.assertEqual(plan.like_only[0].author, "甲")
                self.assertEqual(plan.like_only[0].triage_tier, "jev")
                self.assertEqual(len(plan.candidates), 1)
                self.assertEqual(plan.candidates[0].author, "乙")
            finally:
                runtime.close()


class EndToEndLifePublisherHybridGateTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.clock.advance(timedelta(hours=1))  # 09:00 Asia/Shanghai

    async def test_material_delta_gate_skips_stale_materials_and_publishes_immediately_on_change(self):
        transport = FakeTransport()
        with patch("astrbot_host.multi_controller.build_qzone_transport", return_value=transport):
            app = await self.start_host()
        session = self.controller.session
        context, _ = await session.synchronize(session.settings.target("first"))
        at = self.clock.now()
        _configure_qzone_role(self.controller, context, at, op_prefix="delta-gate")
        _save_role_profile_and_diary(
            self.controller, context, at,
            name="云舒", personality="自在清爽",
            diary_body="早上在阳台浇花，薄荷冒出两片新叶。", op_prefix="delta-gate",
        )
        fake_port = NS(
            role_image_route=lambda ctx, identity=None: NS(descriptor=NS(tool=NS(action="image.generate"))),
            generate_role_image=AsyncMock(),
        )
        app.qzone_life_images.port = fake_port

        publisher = QzoneLifePublisher(self.controller, draw=lambda: 0.0)
        reply1 = NS(completion_text=json.dumps({
            "event_summary": "薄荷长新叶",
            "text": "阳台那盆薄荷早上又冒了两片新叶。",
            "image_source": "none", "album_image_id": "", "image_prompt": "",
        }, ensure_ascii=False))
        with patch.object(self.native.provider, "text_chat", AsyncMock(return_value=reply1)) as chat:
            first = await publisher.tick(now=at)
            self.assertEqual(first["reason"], "published", first)
            self.assertEqual(chat.await_count, 1)
            saved_fp = app.qzone.state(context).last_material_fingerprint
            self.assertTrue(saved_fp)

            # 8h later (past min interval), materials are UNCHANGED -> 0ms skip, ZERO LLM & T2I!
            self.clock.advance(timedelta(hours=8))
            stale_at = self.clock.now()
            stale = await publisher.tick(now=stale_at)
            self.assertEqual(stale, {"reason": "no_new_material"})
            self.assertEqual(chat.await_count, 1)
            fake_port.generate_role_image.assert_not_awaited()

            # 15m later (no ATTEMPT_KEY lock!), a new completed activity arrives -> publishes immediately!
            self.clock.advance(timedelta(minutes=15))
            fresh_at = self.clock.now()
            app.role_life.add_activity(
                RoleActivity(
                    activity_id="act-fresh-1",
                    role_id=context.role_binding.role.subject_id,
                    scope=context.scope,
                    started_at=fresh_at - timedelta(minutes=25),
                    updated_at=fresh_at - timedelta(minutes=5),
                    state=RoleActivityState.COMPLETED,
                    description="楼下买了刚出炉的蛋挞",
                    checkpoint="趁热吃了一口",
                )
            )
            chat.return_value = NS(completion_text=json.dumps({
                "event_summary": "楼下买蛋挞",
                "text": "楼下烘焙店刚出炉的蛋挞，热乎着咬开酥皮特别香。",
                "image_source": "none", "album_image_id": "", "image_prompt": "",
            }, ensure_ascii=False))
            second = await publisher.tick(now=fresh_at)
            self.assertEqual(second["reason"], "published", second)
            self.assertEqual(chat.await_count, 2)
            self.assertNotEqual(app.qzone.state(context).last_material_fingerprint, saved_fp)

    async def test_auto_jev_post_worthy_skip_and_post_draft_single_concise_trim(self):
        transport = FakeTransport()
        with patch("astrbot_host.multi_controller.build_qzone_transport", return_value=transport):
            app = await self.start_host()
        session = self.controller.session
        context, _ = await session.synchronize(session.settings.target("first"))
        at = self.clock.now()
        _configure_qzone_role(self.controller, context, at, op_prefix="jev-life")
        _save_role_profile_and_diary(
            self.controller, context, at,
            name="星河", personality="自然爽朗",
            diary_body="午后去公园长椅晒了会儿太阳，遇见一只三花猫。", op_prefix="jev-life",
        )

        # Case 1: Laya JEV pre-draft post_worthy returns "skip" -> 0 draft LLM calls, 0 T2I calls!
        jev_skip = NS(
            store=NS(raw=lambda: {"enabled": True}),
            classify_qzone_gate=AsyncMock(return_value={"status": "ok", "choice": "skip"}),
        )
        app.attach_laya_decision(lambda _ctx: jev_skip)
        publisher = QzoneLifePublisher(self.controller, draw=lambda: 0.0)
        with patch.object(self.native.provider, "text_chat", AsyncMock()) as chat:
            res_skip = await publisher.tick(now=at)
            self.assertEqual(res_skip["reason"], "not_post_worthy")
            self.assertEqual(res_skip["gate_tier"], "jev")
            chat.assert_not_awaited()
            self.assertEqual(jev_skip.classify_qzone_gate.await_count, 1)
            # Next tick with unchanged materials hits 0ms cached skip without re-calling JEV.
            res_cached = await publisher.tick(now=at + timedelta(minutes=15))
            self.assertEqual(res_cached, {"reason": "not_post_worthy"})
            self.assertEqual(jev_skip.classify_qzone_gate.await_count, 1)

        # Case 2: JEV post_worthy="post", draft_quality="ai_diary_essay" -> AT MOST 1 concise trim!
        jev_responses = iter([
            {"status": "ok", "choice": "post"},
            {"status": "ok", "choice": "ai_diary_essay"},
        ])
        jev_trim = NS(
            store=NS(raw=lambda: {"enabled": True}),
            classify_qzone_gate=AsyncMock(side_effect=lambda *_a, **_kw: next(jev_responses)),
        )
        app.attach_laya_decision(lambda _ctx: jev_trim)
        publisher2 = QzoneLifePublisher(self.controller, draw=lambda: 0.0)
        essay_draft = "今天真是治愈的一天，忙碌之余在公园长椅晒太阳遇见三花猫，内心感到无比平静，或许这就是生活的温柔与小确幸吧。"
        concise_trimmed = "公园长椅晒太阳，脚边凑过来一只三花猫晒肚皮。"
        with patch.object(
            self.native.provider, "text_chat",
            AsyncMock(side_effect=[NS(completion_text=essay_draft), NS(completion_text=concise_trimmed)]),
        ) as chat2:
            res_pub = await publisher2.tick(now=at)
        self.assertEqual(res_pub["reason"], "published", res_pub)
        # Exactly 1 draft call + 1 concise trim call = 2 calls total (never loops!).
        self.assertEqual(chat2.await_count, 2)
        self.assertEqual(jev_trim.classify_qzone_gate.await_count, 2)
        self.assertEqual(app.qzone.state(context).recent_publish_texts[-1], concise_trimmed)

    async def test_sustained_skip_gets_one_review_per_local_day_and_never_forces_a_draft(self):
        transport = FakeTransport()
        with patch("astrbot_host.multi_controller.build_qzone_transport", return_value=transport):
            app = await self.start_host()
        session = self.controller.session
        context, _ = await session.synchronize(session.settings.target("first"))
        at = self.clock.now()
        _configure_qzone_role(self.controller, context, at, op_prefix="review")
        _save_role_profile_and_diary(self.controller, context, at, name="小星", personality="爽朗",
                                     diary_body="下楼买水时老板送了张猫猫贴纸。", op_prefix="review")
        jev = NS(classify_qzone_gate=AsyncMock(side_effect=lambda kind, *_a, **_kw: {
            "status": "ok", "choice": "skip" if kind == "post_worthy" else "natural_moment",
        }))
        app.attach_laya_decision(lambda _ctx: jev)
        publisher = QzoneLifePublisher(self.controller, draw=lambda: 0.0)
        replies = [NS(completion_text='{"decision":"duplicate"}'),
                   NS(completion_text='{"decision":"post"}'),
                   NS(completion_text="买水还附赠一张猫猫贴纸，贴杯子上刚好。")]
        with patch.object(self.native.provider, "text_chat", AsyncMock(side_effect=replies)) as chat:
            self.assertEqual((await publisher.tick())["gate_tier"], "jev")
            self.clock.advance(timedelta(minutes=15))
            self.assertEqual(await publisher.tick(), {"reason": "not_post_worthy"})
            chat.assert_not_awaited()
            self.clock.advance(timedelta(minutes=15))
            self.assertEqual((await publisher.tick())["gate_tier"], "review")
            gate = app.qzone.status(context, self.clock.now())["life_gate"]
            self.assertEqual(gate["reason"], "duplicate")
            self.assertNotIn("贴纸", json.dumps(gate, ensure_ascii=False))
            self.assertNotIn(life_publish.ATTEMPT_KEY, app.qzone.state(context).last_action_at)
            self.clock.advance(timedelta(hours=1))
            publisher = QzoneLifePublisher(self.controller, draw=lambda: 0.0)
            self.assertEqual((await publisher.tick())["reason"], "not_post_worthy")
            self.assertEqual(chat.await_count, 1)
            self.assertEqual(transport.sent, [])
            self.clock.advance(timedelta(days=1))
            self.assertEqual((await publisher.tick())["reason"], "published")
            self.assertEqual(chat.await_count, 3)
            self.assertEqual(app.qzone.state(context).life_gate["tier"], "review")

    async def test_scheduled_friends_are_read_only_scoped_and_independent_of_publishing(self):
        transport = FakeTransport()
        with patch("astrbot_host.multi_controller.build_qzone_transport", return_value=transport):
            app = await self.start_host()
        session = self.controller.session
        context, _ = await session.synchronize(session.settings.target("first"))
        at = self.clock.now()
        _configure_qzone_role(self.controller, context, at, publish_enabled=False, op_prefix="browse")
        publisher = QzoneLifePublisher(self.controller)
        operator = dashboard_operator(self.controller.runtime, "admin", at=at)
        access = QzoneAccess(app, context, service=app.qzone)
        post = QzonePost(post_id="one", author_uin="42", author_name="朋友", excerpt="散步遇到一只小猫")
        with patch.object(app.qzone, "_friends", AsyncMock(return_value=(post,))) as friends:
            await publisher.tick()
            friends.assert_not_awaited()
            _patch_role_config(app, operator, qzone_target_for(context), QZONE_GROUP, QZONE_OWNER,
                               {"qzone.auto_feed_enabled": True}, at=at, key="auto-browse")
            with patch.object(app.qzone, "_rest_pause_reason", return_value="role_sleeping"):
                await publisher.tick()
            friends.assert_not_awaited()
            self.assertEqual((await publisher.tick())["reason"], "publish_disabled")
            friends.assert_awaited_once()
            batch = access.status(operator, at)["runtime"]["auto_feed"]
            self.assertEqual(batch["items"][0]["excerpt"], post.excerpt)
            self.assertNotIn(post.excerpt, json.dumps(app.qzone.state(context).document(), ensure_ascii=False))
            self.clock.advance(timedelta(minutes=40))
            await QzoneLifePublisher(self.controller).tick()
            self.assertNotIn("items", access.status(operator, self.clock.now())["runtime"]["auto_feed"])
            friends.assert_awaited_once()
            self.clock.advance(timedelta(minutes=80))
            await publisher.tick()
            self.assertEqual(friends.await_count, 2)
            _configure_qzone_role(self.controller, context, self.clock.now(), consent=False,
                                  publish_enabled=False, op_prefix="revoke-browse")
            self.clock.advance(timedelta(hours=2))
            await publisher.tick()
            self.assertEqual(friends.await_count, 2)
            self.assertNotIn("auto_feed", access.status(operator, self.clock.now())["runtime"])
            self.assertEqual(transport.sent, [])

    async def test_draft_abstention_never_becomes_public_text_or_image(self):
        transport = FakeTransport()
        with patch("astrbot_host.multi_controller.build_qzone_transport", return_value=transport):
            app = await self.start_host()
        session = self.controller.session
        context, _ = await session.synchronize(session.settings.target("first"))
        _configure_qzone_role(self.controller, context, self.clock.now(), op_prefix="draft-skip")
        publisher = QzoneLifePublisher(self.controller, draw=lambda: 0.0)
        reply = NS(completion_text='{"skip":true,"text":"不能公开","image_source":"generate"}')
        with patch.object(self.native.provider, "text_chat", AsyncMock(return_value=reply)), \
                patch.object(publisher, "_prepare_images", AsyncMock()) as images:
            result = await publisher.tick()
        self.assertEqual(result, {"reason": "not_post_worthy", "gate_tier": "draft"})
        self.assertEqual(transport.sent, [])
        images.assert_not_awaited()
        self.assertEqual(app.qzone.state(context).life_gate["reason"], "no_public_detail")

    async def test_llm_mode_reuses_task_model_router_and_rules_only_skips_tier2(self):
        transport = FakeTransport()
        with patch("astrbot_host.multi_controller.build_qzone_transport", return_value=transport):
            app = await self.start_host()
        session = self.controller.session
        context, _ = await session.synchronize(session.settings.target("first"))
        at = self.clock.now()
        _configure_qzone_role(self.controller, context, at, op_prefix="llm-router")
        _save_role_profile_and_diary(
            self.controller, context, at,
            name="南溪", personality="率真随性",
            diary_body="晚饭后去巷口书店翻了半小时漫画。", op_prefix="llm-router",
        )
        # Configure qzone_gate_engine = "llm" AND set Task Model Router role.expression.review -> light-fast-provider!
        operator = dashboard_operator(self.controller.runtime, "admin", at=at)
        _patch_role_config(
            app, operator, qzone_target_for(context), QZONE_GROUP, QZONE_OWNER,
            {f"{QZONE_GROUP}.qzone_gate_engine": "llm"},
            at=at, key="qzone-set-llm-mode",
        )
        light_provider = NS(
            text_chat=AsyncMock(side_effect=[
                NS(completion_text='{"decision":"post","reason":"有新书店经历"}'),
                NS(completion_text='{"decision":"ai_diary_essay","reason":"结尾鸡汤"}'),
                NS(completion_text="巷口书店翻了半小时漫画，差点忘了回家。"),
            ]),
        )
        model_target = ConfigTarget(
            context.scope.installation_id, ConfigLayer.WINDOW,
            context.role_binding.role, context.scope, subject=context.actor.subject,
        )
        _patch_role_config(
            app, operator, model_target, "model.role.expression.review", "configuration",
            {"model.role.expression.review.provider": "light-fast-provider"},
            at=at, key="route-light-review",
        )
        original_get_provider = self.controller.context.get_provider_by_id

        def _get_provider(pid):
            if pid == "light-fast-provider":
                return light_provider
            return original_get_provider(pid)

        with patch.object(self.controller.context, "get_provider_by_id", side_effect=_get_provider):
            resolved = resolve_routed_light_provider(self.controller, session, app, context, at=at)
            self.assertIs(resolved, light_provider)
            publisher = QzoneLifePublisher(self.controller, draw=lambda: 0.0)
            essay = "今天真是治愈的一天，去巷口书店翻了半小时漫画，感受到生活的温柔。"
            with patch.object(self.native.provider, "text_chat", AsyncMock(return_value=NS(completion_text=essay))) as main_chat:
                res = await publisher.tick(now=at)

        self.assertEqual(res["reason"], "published", res)
        # Main draft provider called ONCE; routed light provider handled post_worthy + draft_quality + 1 trim!
        self.assertEqual(main_chat.await_count, 1)
        self.assertEqual(light_provider.text_chat.await_count, 3)
        self.assertEqual(
            app.qzone.state(context).recent_publish_texts[-1],
            "巷口书店翻了半小时漫画，差点忘了回家。",
        )

        # Switch to rules_only -> neither Laya JEV nor routed light LLM is ever called!
        self.clock.advance(timedelta(hours=8))
        later = self.clock.now()
        _patch_role_config(
            app, operator, qzone_target_for(context), QZONE_GROUP, QZONE_OWNER,
            {f"{QZONE_GROUP}.qzone_gate_engine": "rules_only"},
            at=later, key="qzone-set-rules-only",
        )
        app.role_life.add_activity(
            RoleActivity(
                activity_id="act-rules-only-1",
                role_id=context.role_binding.role.subject_id,
                scope=context.scope,
                started_at=later - timedelta(minutes=20),
                updated_at=later - timedelta(minutes=5),
                state=RoleActivityState.COMPLETED,
                description="窗边泡了杯热牛奶",
                checkpoint="喝完准备睡了",
            )
        )
        jev_spy = NS(store=NS(raw=lambda: {"enabled": True}), classify_qzone_gate=AsyncMock())
        app.attach_laya_decision(lambda _ctx: jev_spy)
        light_spy = NS(text_chat=AsyncMock())

        def _get_provider2(pid):
            if pid == "light-fast-provider":
                return light_spy
            return original_get_provider(pid)

        with patch.object(self.controller.context, "get_provider_by_id", side_effect=_get_provider2), \
             patch.object(self.native.provider, "text_chat",
                          AsyncMock(return_value=NS(completion_text="窗边热了杯牛奶，喝完准备睡了。"))) as main_chat2:
            res_rules = await publisher.tick(now=later)

        self.assertEqual(res_rules["reason"], "published", res_rules)
        self.assertEqual(main_chat2.await_count, 1)
        jev_spy.classify_qzone_gate.assert_not_awaited()
        light_spy.text_chat.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
