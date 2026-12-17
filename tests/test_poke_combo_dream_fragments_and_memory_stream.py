"""End-to-end unit and integration tests for 5-combo super poke,
real daily-grounded dream fragments (with KV-Cache preservation and single-use
post-wake energy consumption), and expanded external memory stream pushes.
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from astrbot.core.message.components import Image, Plain
from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_image_delivery import (
    complete_generated_image_delivery,
    observe_generated_image_cache,
    observe_generated_image_send,
    offer_generated_images,
    remember_returned_generated_images,
)
from astrbot_host.external_memory import (
    push_daily_outfit_memory,
    push_generated_photo_memory,
    push_qzone_life_post_memory,
)
from astrbot_host.host_options_api import HostOptionsWebAPI, POKE_FIELDS
from astrbot_host.image_material_api import ImageMaterialsWebAPI
from companion_v2.adapters.astrbot.model_wire import build_wire
from companion_v2.capabilities.memory_push import (
    MemoryPushRecord,
    PUSH_PERSONA_LIFE,
    PUSH_SHARED_EXPERIENCE,
)
from companion_v2.conversation.foreground import BackgroundPromptTrigger
from companion_v2.conversation.pokes import (
    POKE_FLAVOR_HINTS,
    PokePolicy,
    SUPER_POKE_DEFAULT_PROBABILITY,
    SUPER_POKE_REPLIES,
    SuperPokeRateLimiter,
)
from companion_v2.execution.models import TaskContext, digest
from companion_v2.foundation.refs import (
    AudienceRef,
    RoleOwnerRef,
    ScopeKind,
    ScopeRef,
    SubjectKind,
    SubjectRef,
)
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.role_work.journal.models import (
    DreamRecall,
    JournalContext,
    JournalDraft,
    JournalKey,
    JournalKind,
    JournalOrigin,
)
from companion_v2.role_work.journal.prompts import dream_instruction, request_for
from companion_v2.role_work.journal.writing import RoleJournalWriter
from companion_v2.role_work.life.dream_fragments import (
    DreamEnergyEffect,
    DreamFragmentPool,
    MAX_DREAM_ENERGY_DELTA,
    MAX_DREAM_FRAGMENTS,
    MIN_DREAM_ENERGY_DELTA,
    apply_post_wake_energy_delta,
    build_dream_material_prompt,
    compute_dream_energy_delta,
    dream_owner_key,
    mood_to_valence,
)
from companion_v2.role_work.life.runtime import RoleLifeRuntime
from companion_v2.role_work.reader import RoleReader
from companion_v2.role_work.state.maintenance import StateMaintenance, _round_user_instruction
from companion_v2.role_work.state.ownership import RoleStateRecords
from companion_v2.storage.runtime import StorageRuntime
from tests.group_host_support import GroupFixture, group_config
from tests.test_astrbot_poke_host import poke_notice
from tests.test_management_access import NOW


UTC = timezone.utc


def _open_temp_runtime(test_case: unittest.TestCase) -> StorageRuntime:
    tmp = TemporaryDirectory(prefix="companion-16a-")
    test_case.addCleanup(tmp.cleanup)
    runtime = StorageRuntime.open(data_root=Path(tmp.name), installation_id="inst-16a")
    test_case.addCleanup(runtime.close)
    return runtime


def _fake_context(scope_kind: ScopeKind = ScopeKind.PRIVATE, *, role_id: str = "role-aria", window: str = "1"):
    scope = ScopeRef(
        "inst-16a",
        "aiocqhttp",
        scope_kind,
        "10001" if scope_kind is ScopeKind.PRIVATE else "90001",
        bot_id="bot-1",
        account_id="bot-1",
        conversation_id=f"conv-{window}",
        session_id=f"sess-{window}",
    )
    principal = AuthenticatedHostPrincipal(
        "inst-16a",
        "host-1",
        "aiocqhttp",
        "user-1",
        bot_id="bot-1",
        account_id="bot-1",
    )
    subject = SubjectRef("inst-16a", SubjectKind.HUMAN, "human-1")
    role = SubjectRef("inst-16a", SubjectKind.BOT, role_id)
    actor = ResolvedIdentity(principal, subject, "binding-1", 1, 1)
    binding = RoleBinding(scope=scope, role=role, revision=1)
    return TaskContext(actor, binding, AudienceRef(scope, (subject,)))


class _RecordingPushPort:
    def __init__(self) -> None:
        self.records: list[MemoryPushRecord] = []

    async def push(self, record: MemoryPushRecord) -> str:
        self.records.append(record)
        return record.memory_id


class SuperPokeBoundaryTests(GroupFixture, unittest.IsolatedAsyncioTestCase):
    def configure_poke(
        self,
        *,
        trigger: float = 1.0,
        back: float = 1.0,
        super_enabled: bool = True,
        super_prob: float = 1.0,
        super_times: int = 5,
        cooldown: int = 300,
        mode: str = "independent",
        engine: str = "rules_only",
    ):
        config = group_config(delivery_mode="onebot_private", group_delivery_mode="onebot_group")
        config["poke"] = {
            "enabled": True,
            "trigger_probability": trigger,
            "replies": ["在呢。"],
            "back_probability": back,
            "back_times": 1,
            "poke_response_mode": mode,
            "poke_decision_engine": engine,
            "super_poke_enabled": super_enabled,
            "super_poke_probability": super_prob,
            "super_poke_times": super_times,
            "super_poke_cooldown_seconds": cooldown,
        }
        self.controller = self.make_controller(config)
        return config

    def test_super_poke_policy_parsing_and_rate_limiter_bounds(self):
        default_policy = PokePolicy.parse(None)
        self.assertEqual(default_policy.super_poke_probability, SUPER_POKE_DEFAULT_PROBABILITY)
        self.assertEqual(default_policy.super_poke_times, 5)
        self.assertFalse(default_policy.super_poke_enabled)
        self.assertTrue({"super_poke_enabled", "super_poke_probability", "super_poke_times", "super_poke_cooldown_seconds"}.issubset(POKE_FIELDS))
        self.assertGreaterEqual(len(POKE_FLAVOR_HINTS), 6)
        self.assertGreaterEqual(len(SUPER_POKE_REPLIES), 4)

        zero_trigger = PokePolicy.parse({
            "enabled": True,
            "trigger_probability": 0.0,
            "back_probability": 1.0,
            "super_poke_enabled": True,
            "super_poke_probability": 1.0,
        })
        self.assertFalse(zero_trigger.should_super_poke("any-event"))

        limiter = SuperPokeRateLimiter(max_keys=8, scope_gap_seconds=60)
        t0 = datetime(2026, 6, 1, 10, 0, tzinfo=UTC)
        self.assertTrue(limiter.allow("scope-1", "u1", at=t0, cooldown_seconds=300))
        self.assertFalse(limiter.allow("scope-1", "u1", at=t0 + timedelta(seconds=120), cooldown_seconds=300))
        self.assertFalse(limiter.allow("scope-1", "u2", at=t0 + timedelta(seconds=30), cooldown_seconds=300))
        self.assertTrue(limiter.allow("scope-1", "u2", at=t0 + timedelta(seconds=61), cooldown_seconds=300))
        self.assertTrue(limiter.allow("scope-1", "u1", at=t0 + timedelta(seconds=362), cooldown_seconds=300))

    async def test_super_poke_fires_five_poke_backs_when_eligible(self):
        self.configure_poke(trigger=1.0, back=1.0, super_prob=1.0, super_times=5, cooldown=300)
        await self.start_host()
        api = self.native.platform.client._api._wsr_api

        first = (await self.controller.receive_notice(poke_notice(self.event(identifier="811")))).unwrap()
        self.assertEqual(first["state"], "delivered")
        self.assertTrue(first.get("super_poke"))
        self.assertEqual(first["decision_source"], "super_poke_easter_egg")
        self.assertEqual(first["poke_back_count"], 5)
        self.assertEqual([action for action, _ in api.calls], ["send_private_msg", *(["friend_poke"] * 5)])

        # Second poke inside cooldown does not trigger super poke again.
        second = (await self.controller.receive_notice(
            poke_notice(self.event(identifier="812"), time=int(NOW.timestamp()) + 10))).unwrap()
        self.assertEqual(second["state"], "delivered")
        self.assertFalse(second.get("super_poke", False))
        self.assertEqual(second["poke_back_count"], 1)

    async def test_super_poke_respects_zero_trigger_probability(self):
        self.configure_poke(trigger=0.0, back=1.0, super_prob=1.0, super_times=5, mode="independent", engine="rules_only")
        await self.start_host()
        api = self.native.platform.client._api._wsr_api

        result = (await self.controller.receive_notice(poke_notice(self.event(identifier="813")))).unwrap()
        self.assertEqual(result["state"], "delivered")
        self.assertEqual(result["poke_action"], "poke_back_only")
        self.assertFalse(result.get("super_poke", False))
        self.assertEqual(result["poke_back_count"], 1)
        self.assertEqual([action for action, _ in api.calls], ["friend_poke"])

    async def test_super_poke_respects_laya_ignore_decision(self):
        self.configure_poke(trigger=1.0, back=1.0, super_prob=1.0, super_times=5, mode="independent", engine="auto_jev")
        await self.start_host()
        app = self.controller.session.application
        api = self.native.platform.client._api._wsr_api

        class _IgnoreLaya:
            async def classify_poke_action(self, facts, *, timeout_seconds=None):
                return {"status": "ok", "poke_action": "ignore"}

        app.laya_decision_resolver = lambda _ctx: _IgnoreLaya()

        ignored = (await self.controller.receive_notice(poke_notice(self.event(identifier="814")))).unwrap()
        self.assertEqual(ignored["state"], "skipped")
        self.assertEqual(ignored["poke_action"], "ignore")
        self.assertFalse(ignored.get("super_poke", False))
        self.assertEqual(api.calls, [])

        # Confirm the ignored poke did not consume the super-poke cooldown slot.
        class _AllowLaya:
            async def classify_poke_action(self, facts, *, timeout_seconds=None):
                return {"status": "ok", "poke_action": "reply_and_poke_back"}

        app.laya_decision_resolver = lambda _ctx: _AllowLaya()
        triggered = (await self.controller.receive_notice(
            poke_notice(self.event(identifier="815"), time=int(NOW.timestamp()) + 5))).unwrap()
        self.assertEqual(triggered["state"], "delivered")
        self.assertTrue(triggered.get("super_poke"))
        self.assertEqual(triggered["poke_back_count"], 5)

    async def test_super_poke_keeps_text_only_reply(self):
        self.configure_poke(back=0.0)
        await self.start_host()
        api = self.native.platform.client._api._wsr_api

        result = (await self.controller.receive_notice(poke_notice(self.event(identifier="816")))).unwrap()
        self.assertFalse(result.get("super_poke", False))
        self.assertEqual(result.get("poke_back_count", 0), 0)
        self.assertEqual([action for action, _ in api.calls], ["send_private_msg"])

    async def test_laya_dual_head_drives_super_burst_playful_burst_human_pacing_and_offline_fallback(self):
        # super_prob=0.0 proves semantic dual-head (NOT dice) triggers super_burst / playful_burst!
        self.configure_poke(
            trigger=1.0, back=1.0, super_enabled=True, super_prob=0.0,
            super_times=5, cooldown=300, mode="independent", engine="auto_jev",
        )
        await self.start_host()
        app = self.controller.session.application
        api = self.native.platform.client._api._wsr_api

        seen_facts: list[dict] = []
        scripted = [
            ("reply_and_poke_back", "super_burst"),
            ("reply_and_poke_back", "playful_burst"),
            ("reply_and_poke_back", "normal"),
        ]

        class _DualHeadLaya:
            async def classify_poke_action(self, facts, *, timeout_seconds=None):
                seen_facts.append(dict(facts))
                action, intensity = scripted.pop(0)
                return {
                    "status": "ok",
                    "poke_action": action,
                    "poke_back_intensity": intensity,
                    "intensity_from_semantic": True,
                }

        from companion_v2.conversation.pokes import sample_poke_pacing_seconds as real_pacing

        app.laya_decision_resolver = lambda _ctx: _DualHeadLaya()
        sleeps: list[float] = []

        def record_pacing(min_ms, max_ms):
            gap = real_pacing(min_ms, max_ms)
            sleeps.append(gap)
            return 0.0

        with patch("astrbot_host.pokes.sample_poke_pacing_seconds", side_effect=record_pacing):
            # 1) super_burst -> 5 pokes with 350-700ms human jitter (no 50ms machine-gun!).
            r1 = (await self.controller.receive_notice(
                poke_notice(self.event(identifier="821"), time=int(NOW.timestamp()) + 1))).unwrap()
            self.assertEqual(r1["poke_back_count"], 5)
            self.assertEqual(r1["poke_back_intensity"], "super_burst")
            self.assertTrue(r1["super_poke"])
            self.assertEqual(len(sleeps), 4)
            for gap in sleeps:
                self.assertGreaterEqual(gap, 0.35)
                self.assertLessEqual(gap, 0.70)

            # 2) playful_burst -> 2-3 pokes; cooldown_ready passed to Laya is now False.
            sleeps.clear()
            r2 = (await self.controller.receive_notice(
                poke_notice(self.event(identifier="822"), time=int(NOW.timestamp()) + 5))).unwrap()
            self.assertEqual(r2["poke_back_intensity"], "playful_burst")
            self.assertIn(r2["poke_back_count"], (2, 3))
            self.assertFalse(r2.get("super_poke", False))
            self.assertIs(seen_facts[0]["super_poke_cooldown_ready"], True)
            self.assertIs(seen_facts[1]["super_poke_cooldown_ready"], False)
            self.assertIn("relationship_tier", seen_facts[0])
            self.assertEqual(seen_facts[1]["recent_scope_poke_count"], 2)

            # 3) normal -> 1 poke.
            r3 = (await self.controller.receive_notice(
                poke_notice(self.event(identifier="823"), time=int(NOW.timestamp()) + 10))).unwrap()
            self.assertEqual(r3["poke_back_intensity"], "normal")
            self.assertEqual(r3["poke_back_count"], 1)

            # 4) Laya offline / circuit open -> smooth fallback to local probability + SuperPokeRateLimiter.
            class _OfflineLaya:
                async def classify_poke_action(self, facts, *, timeout_seconds=None):
                    return {"status": "skipped", "reason": "laya_circuit_open"}

            app.laya_decision_resolver = lambda _ctx: _OfflineLaya()
            self.controller.poke_policy = PokePolicy.parse({
                "enabled": True,
                "trigger_probability": 1.0,
                "back_probability": 1.0,
                "poke_response_mode": "independent",
                "poke_decision_engine": "auto_jev",
                "super_poke_enabled": True,
                "super_poke_probability": 1.0,
                "super_poke_times": 5,
                "super_poke_cooldown_seconds": 0,
            })
            r4 = (await self.controller.receive_notice(
                poke_notice(self.event(identifier="824"), time=int(NOW.timestamp()) + 20))).unwrap()
            self.assertEqual(r4["decision_source"], "super_poke_easter_egg")
            self.assertTrue(r4["super_poke"])
            self.assertEqual(r4["poke_back_count"], 5)
            self.assertGreaterEqual([a for a, _ in api.calls].count("friend_poke"), 13)


class DailyOutfitAndMemoryStreamTests(unittest.IsolatedAsyncioTestCase):
    async def test_select_daily_outfit_api_pushes_memory_without_name_error(self):
        """Regression for P0 NameError in ImageMaterialsWebAPI._run('select_daily_outfit')."""
        port = _RecordingPushPort()
        ctx = _fake_context(ScopeKind.PRIVATE)
        observed_at = datetime(2026, 6, 15, 8, 30, tzinfo=UTC)
        fake_app = NS(memory_push=port)
        fake_session = NS(application=fake_app)
        fake_controller = NS(
            _control_lock=asyncio.Lock(),
            session=fake_session,
            runtime=object(),
            now=lambda: observed_at,
        )
        api = ImageMaterialsWebAPI(fake_controller)

        class _FakeManager:
            def select_daily_outfit(self, operator, target_ctx, item_id, *, at):
                assert target_ctx is ctx
                assert at == observed_at
                return {
                    "local_date": "2026-06-15",
                    "item_id": item_id,
                    "name": "浅蓝色亚麻衬衫配白裙",
                    "asset_id": "asset-outfit-77",
                    "revision": 2,
                }

        api._request_username = lambda allowed_query=(): "admin"
        api._snapshot = lambda: (fake_session, fake_controller.runtime, ctx, observed_at)
        api._authorize_material_access = lambda u, s, r, c, a: (NS(username=u), ctx, observed_at, _FakeManager())

        captured_outcome = {}

        def _fake_outcome_response(outcome):
            captured_outcome["outcome"] = outcome
            return outcome

        with patch("astrbot_host.web_api.outcome_response", side_effect=_fake_outcome_response):
            result = await api._run("select_daily_outfit", body={"item_id": "item-blue-linen"})

        self.assertTrue(result.is_success, result.failure)
        self.assertEqual(len(port.records), 1)
        record = port.records[0]
        self.assertEqual(record.kind, PUSH_PERSONA_LIFE)
        self.assertEqual(record.visibility, "bot_self")
        self.assertEqual(record.occurred_at, observed_at.isoformat())
        self.assertIn("2026-06-15", record.content)
        self.assertIn("浅蓝色亚麻衬衫配白裙", record.content)
        meta = dict(record.metadata)
        self.assertEqual(meta["event_type"], "daily_outfit")
        self.assertEqual(meta["local_date"], "2026-06-15")
        self.assertEqual(meta["image_id"], "asset-outfit-77")

    async def test_select_daily_outfit_does_not_swallow_name_error(self):
        ctx = _fake_context(ScopeKind.PRIVATE)
        observed_at = datetime(2026, 6, 15, 8, 30, tzinfo=UTC)
        fake_session = NS(application=NS(memory_push=_RecordingPushPort()))
        fake_controller = NS(_control_lock=asyncio.Lock(), session=fake_session, runtime=object())
        api = ImageMaterialsWebAPI(fake_controller)
        api._request_username = lambda allowed_query=(): "admin"
        api._snapshot = lambda: (fake_session, fake_controller.runtime, ctx, observed_at)
        api._authorize_material_access = lambda u, s, r, c, a: (
            NS(username=u),
            ctx,
            observed_at,
            NS(select_daily_outfit=lambda *_args, **_kw: {"local_date": "2026-06-15", "item_id": "w1", "name": "风衣"}),
        )

        async def _boom(*_args, **_kwargs):
            raise NameError("simulated scoping regression")

        with patch("astrbot_host.external_memory.push_daily_outfit_memory", side_effect=_boom):
            with self.assertRaises(NameError):
                await api._run("select_daily_outfit", body={"item_id": "w1"})

    async def test_generated_photo_and_qzone_life_post_stream_pushes(self):
        port = _RecordingPushPort()
        priv_ctx = _fake_context(ScopeKind.PRIVATE)
        group_ctx = _fake_context(ScopeKind.GROUP)
        app = NS(memory_push=port)

        extras = {
            CORE_REPLY_CONTEXT_EXTRA: {
                "prepared": {"context": priv_ctx, "native_input": NS(text="发张自拍给我看看", images=())},
                "application": app,
            }
        }
        event = NS(
            get_extra=lambda k, d=None: extras.get(k, d),
            is_stopped=lambda: False,
        )
        session = NS(
            context=priv_ctx,
            application=app,
            prepared=extras[CORE_REPLY_CONTEXT_EXTRA]["prepared"],
            state=extras[CORE_REPLY_CONTEXT_EXTRA],
        )
        offer_generated_images(session, "generate_photo", "call-1", ("art-photo-01", "art-photo-02"))
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        first, second = (Path(tmp.name) / name for name in ("first.png", "second.png"))
        for path in (first, first, second):
            observe_generated_image_cache(event, NS(tool_name="generate_photo", tool_call_id="call-1",
                                                     file_path=str(path)))
        delivery = session.state["_generated_image_delivery"]
        response = NS(
            role="assistant",
            tools_call_name=(),
            completion_text="刚在江边拍到的落日余晖",
            result_chain=NS(chain=[Image(file=second.as_uri()), Plain(text="刚在江边拍到的落日余晖")]),
        )
        await complete_generated_image_delivery(event, response, runner=None)
        self.assertEqual(port.records, [])
        observe_generated_image_send(delivery, NS(chain=[Image(file=first.as_uri())]), "failed")
        await remember_returned_generated_images(event)
        self.assertEqual(port.records, [])
        for _ in range(2):
            observe_generated_image_send(delivery, response.result_chain, "returned")
            await remember_returned_generated_images(event)

        self.assertEqual(len(port.records), 1)
        self.assertEqual(dict(port.records[0].metadata)["artifact_id"], "art-photo-02")
        self.assertEqual(port.records[0].kind, PUSH_SHARED_EXPERIENCE)
        self.assertEqual(port.records[0].visibility, "private_pair")
        self.assertIn("江边拍到的落日余晖", port.records[0].content)

        # Group photo keeps bot_self visibility.
        await push_generated_photo_memory(app, group_ctx, artifact_id="art-g1", caption="群里分享的夕阳")
        self.assertEqual(port.records[-1].visibility, "bot_self")
        self.assertEqual(port.records[-1].kind, PUSH_PERSONA_LIFE)

        # QZone life post push.
        mid = await push_qzone_life_post_memory(
            app,
            priv_ctx,
            operation_id="qzone-op-99",
            text="傍晚绕着湖边走了两圈，风里带着青草香。",
            image_count=2,
            occurred_at="2026-06-15T11:20:00+00:00",
        )
        self.assertIsNotNone(mid)
        self.assertEqual(port.records[-1].visibility, "bot_self")
        self.assertEqual(dict(port.records[-1].metadata)["event_type"], "qzone_life_post")

        # Direct helper smoke test for daily outfit idempotency.
        id_a = await push_daily_outfit_memory(
            port, priv_ctx, local_date="2026-06-15", outfit_summary="白色针织开衫", image_id="img-1"
        )
        id_b = await push_daily_outfit_memory(
            port, priv_ctx, local_date="2026-06-15", outfit_summary="白色针织开衫", image_id="img-1"
        )
        self.assertEqual(id_a, id_b)


class DreamFragmentPoolEndToEndTests(unittest.IsolatedAsyncioTestCase):
    def test_dream_pool_keeps_same_role_windows_separate(self):
        pool = DreamFragmentPool(_open_temp_runtime(self))
        owner = dream_owner_key(_fake_context())
        other_owner = dream_owner_key(_fake_context(window="2"))
        pool.add_fragment(owner, text="把毕业答辩用的图放在桌面上", source_kind="chat", at=NOW)

        self.assertTrue(pool.list_active(owner, at=NOW))
        self.assertEqual(pool.list_active(other_owner, at=NOW), ())

    def test_single_transaction_concurrent_writes_lose_zero_fragments(self):
        runtime = _open_temp_runtime(self)
        pool = DreamFragmentPool(runtime, max_fragments=32)
        owner = "role-concurrency-owner"
        base_time = datetime(2026, 6, 10, 12, 0, tzinfo=UTC)

        def _write(idx: int):
            return pool.add_fragment(
                owner,
                text=f"海边夜市第 {idx} 摊的炭火烤鱿鱼香气飘了很远",
                source_kind="chat",
                at=base_time + timedelta(seconds=idx),
                valence=0.4,
                fragment_id=f"conc-{idx}",
            )

        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(_write, range(16)))
        self.assertEqual(len([r for r in results if r is not None]), 16)
        active = pool.list_active(owner, at=base_time + timedelta(minutes=5))
        self.assertEqual({item.fragment_id for item in active}, {f"conc-{i}" for i in range(16)})

    def test_daily_diary_reading_chat_seed_pool_and_no_dream_echo_chamber(self):
        runtime = _open_temp_runtime(self)
        ctx = _fake_context(ScopeKind.PRIVATE)
        owner = dream_owner_key(ctx)
        now = datetime(2026, 6, 12, 22, 0, tzinfo=UTC)

        # Persist a real happy four-axis mood so diary/reading inherit non-zero valence.
        mood_doc = {
            "baseline": 6,
            "joy": 9,
            "anger": 1,
            "sorrow": 1,
            "fear": 1,
            "intensity": "moderate",
            "description": "今天和对方聊完特别开心",
        }
        self.assertGreater(mood_to_valence(mood_doc), 0.5)
        RoleStateRecords(runtime).change(
            ctx,
            "current",
            expected_revision=0,
            operation_key="seed-mood-1",
            parameters={"seed": True},
            transform=lambda _cur: {"values": {"mood": mood_doc, "energy": 78}, "sources": []},
            at=now,
        )

        # 1) Diary writer records a real diary fragment with positive valence.
        writer = object.__new__(RoleJournalWriter)
        writer.runtime = runtime
        writer.tasks = NS(now=lambda: now)
        role_owner = RoleOwnerRef(ctx.scope.installation_id, ctx.scope.bot_id, ctx.role_binding.role.subject_id)
        jkey = JournalKey(role_owner, JournalKind.DIARY, "2026-06-12")
        jctx = JournalContext(jkey, ctx.scope, "Asia/Shanghai")
        draft = JournalDraft(
            context=jctx,
            body="今晚在天台看到了很清晰的猎户座星云，风吹得人心里发亮。",
            summary="在天台看到猎户座星云，心情特别明亮。",
            origin=JournalOrigin.GENERATED,
        )
        writer._record_diary_dream_fragment(
            NS(context=ctx, target=NS(key=jkey)),
            draft,
            NS(head=NS(revision=1, updated_at=now)),
        )

        # 2) Reader records a real reading fragment.
        reader = object.__new__(RoleReader)
        reader.runtime = runtime
        reader.tasks = NS(now=lambda: now + timedelta(minutes=10))
        reader._record_reading_dream_fragment(
            NS(context=ctx, activity=NS(activity_id="act-read-1", revision=1)),
            "书里提到北极航线上的破冰船灯光，让人忍不住一直想那片海。",
            now + timedelta(minutes=10),
        )

        # 3) StateMaintenance records a real private chat fragment with distressed mood valence.
        maintenance = StateMaintenance(runtime)
        maintenance._record_chat_dream_fragment(
            {
                "context": ctx,
                "request_id": "state-req-1",
                "at": now + timedelta(minutes=20),
                "recent_dialogue": [{"speaker": "user", "text": "明天要答辩好紧张，怕讲错。"}],
            },
            {"mood": {"baseline": 6, "joy": 4, "anger": 1, "sorrow": 3, "fear": 7, "intensity": "moderate", "description": "替他有点揪心"}},
        )

        pool = DreamFragmentPool(runtime)

        active = pool.list_active(owner, at=now + timedelta(hours=1))
        kinds = {item.source_kind for item in active}
        self.assertEqual(kinds, {"diary", "reading", "chat"})
        self.assertTrue(any(item.valence > 0.5 for item in active if item.source_kind == "diary"))
        self.assertTrue(any(item.valence < -0.3 for item in active if item.source_kind == "chat"))

        # 4) Post-wake dream feedback computes real valence from daily fragments,
        #    pushes grounded dream snippets to external memory, and NEVER feeds "dream" back into pool!
        wake_at = now + timedelta(hours=9)
        dream_key = JournalKey(role_owner, JournalKind.DREAM, "2026-06-13")
        dream_entry = NS(draft=NS(context=NS(scope=ctx.scope), recall=DreamRecall.FULL))
        dream_derivs = NS(material=NS(dream_fragments=("梦见乘坐破冰船驶向星空海面", "")))
        life = object.__new__(RoleLifeRuntime)
        life.runtime = runtime
        life.context = ctx
        life.settings = {"dream_afterglow_mode": "标准"}
        life.app = NS(
            now=lambda: wake_at,
            role_journal=NS(
                get=lambda _k: dream_entry,
                derivatives=lambda _k, _validated_entry=None: dream_derivs,
            ),
            memory_push=_RecordingPushPort(),
        )
        activity = NS(sleep=NS(quality_min=86.0, quality_max=92.0, interruptions=0))
        push_items = life._record_post_wake_dream_feedback(activity, NS(key=dream_key))
        self.assertEqual(len(push_items), 1)
        self.assertIn("破冰船驶向星空海面", push_items[0]["text"])
        self.assertNotEqual(push_items[0]["valence"], 0.0)
        asyncio.run(life._push_dream_fragments(push_items, local_date=dream_key.local_date))
        record, = life.app.memory_push.records
        self.assertEqual((record.kind, record.visibility, record.context), (PUSH_SHARED_EXPERIENCE, "private_pair", ctx))

        # Pool must contain ZERO "dream" echo-chamber fragments!
        after_wake = pool.list_active(owner, at=wake_at)
        self.assertFalse(any(item.source_kind == "dream" for item in after_wake))

        # Even if a legacy "dream" fragment somehow existed, sample_for_dream skips it.
        pool.add_fragment(owner, text="历史旧梦残留片段", source_kind="dream", at=wake_at, base_weight=2.0)
        sampled = pool.sample_for_dream(owner, at=wake_at + timedelta(minutes=5), limit=4, seed="2026-06-13")
        self.assertTrue(sampled)
        self.assertTrue(all(item.source_kind != "dream" for item in sampled))

    def test_post_wake_energy_consumed_once_in_state_maintenance(self):
        runtime = _open_temp_runtime(self)
        ctx = _fake_context(ScopeKind.PRIVATE)
        owner = dream_owner_key(ctx)
        pool = DreamFragmentPool(runtime)
        wake_at = datetime(2026, 6, 13, 7, 30, tzinfo=UTC)

        effect = compute_dream_energy_delta(
            sleep_quality=32.0,
            dream_valence=-0.8,
            recall_clarity="vivid",
            afterglow_mode="明显",
            interruptions=2,
            at=wake_at,
        )
        self.assertLess(effect.energy_delta, 0)
        self.assertGreaterEqual(effect.energy_delta, MIN_DREAM_ENERGY_DELTA)
        self.assertLessEqual(effect.energy_delta, MAX_DREAM_ENERGY_DELTA)
        pool.record_post_wake_effect(owner, effect)

        maintenance = StateMaintenance(runtime)
        check_at = wake_at + timedelta(minutes=15)
        pending_1 = maintenance._pending_post_wake_effect(ctx, check_at)
        self.assertIsNotNone(pending_1)
        self.assertEqual(pending_1.energy_delta, effect.energy_delta)

        # User-side round guidance carries the gentle afterglow reference (not system prompt).
        guidance = _round_user_instruction(
            {"settings": {"mood_enabled": False}, "growth_refs": (), "skills_partial": False},
            {"axes": None, "gate": "closed"},
            post_wake_effect=pending_1,
        )
        self.assertIn("醒后梦境余温参考", guidance)
        self.assertIn(effect.summary, guidance)

        # First commit consumes the effect atomically and shifts energy once.
        with runtime.transaction() as conn:
            adjusted = maintenance._apply_post_wake_energy_in_txn(
                conn, ctx, {"energy": 60, "mood": None}, pending_1, at=check_at
            )
        self.assertEqual(adjusted["energy"], apply_post_wake_energy_delta(60, effect.energy_delta))

        # Second round must NOT re-consume or double-apply the delta!
        pending_2 = maintenance._pending_post_wake_effect(ctx, check_at + timedelta(minutes=30))
        self.assertIsNone(pending_2)
        with runtime.transaction() as conn:
            second_attempt = maintenance._apply_post_wake_energy_in_txn(
                conn, ctx, {"energy": 60, "mood": None}, pending_1, at=check_at + timedelta(minutes=30)
            )
        self.assertEqual(second_attempt["energy"], 60)

    def test_dream_fragments_sink_to_user_instruction_preserving_system_kv_cache(self):
        """Two dream prompts on different dates with different fragments must share identical system SHA-256."""
        runtime = _open_temp_runtime(self)
        ctx = _fake_context(ScopeKind.PRIVATE)
        owner = dream_owner_key(ctx)
        pool = DreamFragmentPool(runtime)
        t1 = datetime(2026, 6, 12, 20, 0, tzinfo=UTC)
        t2 = datetime(2026, 6, 13, 20, 0, tzinfo=UTC)

        f1 = pool.add_fragment(owner, text="和对方在雨夜地铁口分享一把黑伞", source_kind="chat", at=t1, valence=0.6)
        f2 = pool.add_fragment(owner, text="读完海底两万里里鹦鹉螺号潜入珊瑚礁的章节", source_kind="reading", at=t2, valence=0.3)

        role_owner = RoleOwnerRef(ctx.scope.installation_id, ctx.scope.bot_id, ctx.role_binding.role.subject_id)
        settings = {
            "dream_theme_candidates": "海边、星空",
            "dream_mixed_themes_enabled": False,
            "dream_intimate_theme_enabled": False,
            "dream_afterglow_mode": "标准",
        }
        static_dream = dream_instruction(settings)

        def _make_job(day: str, at: datetime):
            jkey = JournalKey(role_owner, JournalKind.DREAM, day)
            return NS(
                target=JournalContext(jkey, ctx.scope, "Asia/Shanghai"),
                event=BackgroundPromptTrigger(f"dream-{day}", ctx.actor.principal, ctx.scope, at),
                role_instruction="你是温柔细腻的星澜。",
                context=ctx,
                materials=(),
            )

        req_a = request_for(_make_job("2026-06-12", t1), (), dream=static_dream, dream_fragments=(f1,))
        req_b = request_for(_make_job("2026-06-13", t2), (), dream=static_dream, dream_fragments=(f2,))

        # System instruction must be byte-identical and free of per-turn dynamic fragments!
        self.assertEqual(req_a.instruction, req_b.instruction)
        self.assertNotIn("黑伞", req_a.instruction)
        self.assertNotIn("珊瑚礁", req_b.instruction)
        # Dynamic fragments live in user_instruction!
        self.assertIn("黑伞", req_a.user_instruction)
        self.assertIn("珊瑚礁", req_b.user_instruction)

        # Verify through the real model_wire serializer that messages[0] (system) SHA-256 matches 100%!
        env_a = NS(original=req_a, task_prompt="写一段梦境记录。", tools=(), tool_history=(), capabilities=("text",), record_prompt_snapshot=None)
        env_b = NS(original=req_b, task_prompt="写一段梦境记录。", tools=(), tool_history=(), capabilities=("text",), record_prompt_snapshot=None)
        wired_a = build_wire(env_a, model_name="test-model")
        wired_b = build_wire(env_b, model_name="test-model")

        sys_a = [m["content"] for m in wired_a.messages if m["role"] == "system"]
        sys_b = [m["content"] for m in wired_b.messages if m["role"] == "system"]
        sha_a = hashlib.sha256(json.dumps(sys_a, ensure_ascii=False).encode("utf-8")).hexdigest()
        sha_b = hashlib.sha256(json.dumps(sys_b, ensure_ascii=False).encode("utf-8")).hexdigest()
        self.assertEqual(sha_a, sha_b)

        user_a = json.loads(wired_a.messages[-1]["content"])
        user_b = json.loads(wired_b.messages[-1]["content"])
        self.assertIn("黑伞", user_a["round_guidance"])
        self.assertIn("珊瑚礁", user_b["round_guidance"])
        self.assertIn("梦中的想象", build_dream_material_prompt((f1,)))
        self.assertLessEqual(MAX_DREAM_FRAGMENTS, 64)


if __name__ == "__main__":
    unittest.main()
