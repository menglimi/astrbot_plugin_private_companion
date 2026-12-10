"""End-to-end tests for multi-slot wardrobe, cross-modal voice care, and shared activity seeds."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
from io import BytesIO
import json
from threading import get_ident
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

from astrbot_host import core_reply_image_prompt as image_prompt
from astrbot_host.native_extensions.game.rooms_methods import GameRoomsMethods
from companion_v2.adapters.astrbot.onebot import _voice_supports_instructions
from companion_v2.conversation.media.models import ImageDescriptor
from companion_v2.conversation.media.output_settings import DEFAULTS as IMAGE_OUTPUT_DEFAULTS
from companion_v2.delivery.plan import VoicePlan
from companion_v2.execution.models import TaskError, require
from companion_v2.foundation.refs import ScopeKind, ScopeRef
from companion_v2.proactive.material_pool import _record_projection
from companion_v2.proactive.outfit_events import OutfitContactEvents
from companion_v2.references.configuration import GROUP as REF_GROUP, target_for as ref_target
from companion_v2.references.management import ReferenceMaterialManagement
from companion_v2.references.models import ReferenceState, WardrobeItem, WardrobeOutfit, WardrobeSlot
from companion_v2.references.repositories import ReferenceAssetRepository
from companion_v2.references.service import owner_key as role_owner_key
from companion_v2.references.wardrobe import GROUP as WARDROBE_GROUP, seed_starter_wardrobe, target_for as wardrobe_target
from companion_v2.role_work.journal.materials import MaterialKind
from companion_v2.role_work.shared_activity_seed import (
    MAX_SEED_RETENTION_DAYS,
    SHARED_ACTIVITY_SEED_PREFIX,
    build_game_diary_seed,
    build_together_diary_seed,
    get_shared_activity_diary_seed,
    list_shared_activity_diary_seeds,
    record_shared_activity_diary_seed,
)
from companion_v2.storage.reference_asset_schema import (
    REFERENCE_ASSET_STATEMENTS,
    REFERENCE_ASSET_TABLES,
    WARDROBE_EXTENSION_TABLES,
    ensure_wardrobe_extension_tables,
)
from companion_v2.storage.runtime import StorageRuntime
from tests.proactive_support import ContactFixture
from tests.test_management_access import NOW
from tests.test_role_reading import ReadingFixture


def _png_bytes(color="#6b8e78") -> bytes:
    buf = BytesIO()
    Image.new("RGB", (32, 32), color).save(buf, format="PNG")
    return buf.getvalue()


class MultiSlotWardrobeAndCrossModalTests(ContactFixture, unittest.IsolatedAsyncioTestCase):
    async def _boot_app(self):
        host = await self.start(self.host())
        app = host.application
        context = self.contact_context()
        self.grant(self.important, context.scope, "wardrobe.manage")
        self.grant(self.important, context.scope, "reference.register")
        self.grant(self.important, context.scope, "extension.tool.invoke")
        self.grant(self.important, context.scope, "proactive.contact")
        self.grant(self.important, wardrobe_target(context).authorization_scope, "configuration.read")
        mgmt_scope = ScopeRef(app.runtime.installation_id, "companion", ScopeKind.SYSTEM, "page.management")
        self.grant(self.core, mgmt_scope, "memory.manage")
        return app, context

    def _patch_group(self, app, target, group_id, changes):
        snapshot = app.configuration.read(
            self.core, target=target, group_id=group_id, observed_at=self.clock.now()
        ).unwrap()
        return app.configuration.patch(
            self.core,
            target=target,
            group_id=group_id,
            expected_edit_token=snapshot.edit_token,
            changes={f"{group_id}.{k}": v for k, v in changes.items()},
            operation=self.operation(target.authorization_scope, owner=group_id),
            observed_at=self.clock.now(),
        ).unwrap()

    async def test_additive_tables_stay_outside_frozen_schema_and_persist_across_restart(self):
        self.assertTrue(WARDROBE_EXTENSION_TABLES.isdisjoint(REFERENCE_ASSET_TABLES))
        joined = "\n".join(REFERENCE_ASSET_STATEMENTS)
        for table in WARDROBE_EXTENSION_TABLES:
            self.assertNotIn(table, joined)

        app, context = await self._boot_app()
        owner = app.references.owner(context)
        repo = app.references.assets
        with app.runtime.read_snapshot():
            self.assertTrue(all(app.runtime.has_table(table) for table in WARDROBE_EXTENSION_TABLES))
            self.assertEqual(repo.list_items(owner), ())
        self.assertFalse(ensure_wardrobe_extension_tables(app.runtime))

        item = WardrobeItem(
            item_id="item-top-1",
            name="米白针织衫",
            description="温柔针织",
            tags=("针织",),
            slot=WardrobeSlot.UPPER,
            style_tags=("cozy",),
            season_tags=("autumn", "winter"),
            rotation_cooldown_days=3,
        )
        repo.put_item(owner, item, created_at=self.clock.now())
        reopened = StorageRuntime.open(data_root=app.runtime.data_root, installation_id=app.runtime.installation_id)
        try:
            loaded = ReferenceAssetRepository(reopened).get_item(owner, "item-top-1")
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded.slot, WardrobeSlot.UPPER)
            self.assertEqual(loaded.style_tags, ("cozy",))
            self.assertEqual(loaded.season_tags, ("autumn", "winter"))
            self.assertEqual(loaded.rotation_cooldown_days, 3)
        finally:
            reopened.close()

    async def test_put_outfit_validates_active_items_slot_conflicts_and_starter_24_cap(self):
        app, context = await self._boot_app()
        owner = app.references.owner(context)
        repo = app.references.assets
        now = self.clock.now()
        repo.put_item(owner, WardrobeItem("u1", "上衣", slot=WardrobeSlot.UPPER), created_at=now)
        repo.put_item(owner, WardrobeItem("l1", "长裤", slot=WardrobeSlot.LOWER), created_at=now)
        repo.put_item(owner, WardrobeItem("w1", "连衣裙", slot=WardrobeSlot.WHOLE), created_at=now)

        with self.assertRaises(TaskError) as missing_ctx:
            repo.put_outfit(
                owner,
                WardrobeOutfit("bad-missing", "悬空套装", slot_items=(("upper", "u1"), ("lower", "missing-item"))),
                created_at=now,
            )
        self.assertEqual(missing_ctx.exception.code, "wardrobe_outfit_item_missing")

        with self.assertRaises(TaskError) as conflict_ctx:
            repo.put_outfit(
                owner,
                WardrobeOutfit("bad-conflict", "冲突套装", slot_items=(("whole", "w1"), ("upper", "u1"))),
                created_at=now,
            )
        self.assertEqual(conflict_ctx.exception.code, "wardrobe_outfit_slot_conflict")

        repo.withdraw_item(owner, "l1", updated_at=now)
        with self.assertRaises(TaskError) as withdrawn_ctx:
            repo.put_outfit(
                owner,
                WardrobeOutfit("bad-withdrawn", "下架单品套装", slot_items=(("upper", "u1"), ("lower", "l1"))),
                created_at=now,
            )
        self.assertEqual(withdrawn_ctx.exception.code, "wardrobe_outfit_item_missing")

        # Fill up to 20 active items (already have u1, w1 -> add 18 more)
        for idx in range(18):
            repo.put_item(
                owner,
                WardrobeItem(f"custom-{idx:02d}", f"自定义衣服{idx}", slot=WardrobeSlot.WHOLE),
                created_at=now,
            )
        self.assertEqual(repo.count_active_items(owner), 20)
        summary = seed_starter_wardrobe(repo, owner, created_at=now)
        self.assertEqual(summary["items_added"], 4)
        self.assertEqual(repo.count_active_items(owner), 24)
        self.assertGreater(summary["outfits_skipped"], 0)
        active_ids = {item.item_id for item in repo.list_items(owner, state=ReferenceState.ACTIVE)}
        for outfit in repo.list_outfits(owner, state=ReferenceState.ACTIVE):
            for _, ref_id in outfit.slot_items:
                self.assertIn(ref_id, active_ids, f"dangling item {ref_id} in outfit {outfit.outfit_id}")

    async def test_mark_outfit_and_items_worn_batches_into_single_transaction(self):
        app, context = await self._boot_app()
        owner = app.references.owner(context)
        repo = app.references.assets
        seed_starter_wardrobe(repo, owner, created_at=self.clock.now())
        target_outfit = next(o for o in repo.list_outfits(owner) if len(o.item_ids) >= 4)

        tx_count = 0
        orig_tx = app.runtime.transaction

        def counted_tx():
            nonlocal tx_count
            tx_count += 1
            return orig_tx()

        with patch.object(app.runtime, "transaction", side_effect=counted_tx):
            stats = repo.mark_outfit_and_items_worn(
                owner,
                target_outfit.item_ids,
                target_outfit.outfit_id,
                worn_at="2026-04-20",
                updated_at=self.clock.now(),
            )
        self.assertEqual(tx_count, 1)
        self.assertEqual(stats["items_updated"], len(target_outfit.item_ids))
        self.assertEqual(stats["outfit_updated"], 1)
        for item_id in target_outfit.item_ids:
            self.assertEqual(repo.get_item(owner, item_id).last_worn_at, "2026-04-20")
        self.assertEqual(repo.get_outfit(owner, target_outfit.outfit_id).last_worn_at, "2026-04-20")

    async def test_management_facade_multi_slot_api_and_outfit_lifecycle(self):
        app, context = await self._boot_app()
        self._patch_group(app, wardrobe_target(context), WARDROBE_GROUP, {"enabled": True, "prompt_enabled": True})
        self._patch_group(app, ref_target(context), REF_GROUP, {"enabled": True, "daily_outfit_enabled": True})
        manager = ReferenceMaterialManagement(app)
        now = self.clock.now()

        top = manager.register_wardrobe_item(
            self.core, context, at=now,
            operation_key="op-wardrobe-top-0001", name="米白卫衣", description="宽松卫衣",
            tags=["日常"], asset_id=None, slot="upper",
            style_tags=["casual", "cozy"], season_tags=["spring", "autumn"], rotation_cooldown_days=4,
        )
        bottom = manager.register_wardrobe_item(
            self.core, context, at=now,
            operation_key="op-wardrobe-low-0002", name="灰蓝牛仔裤", description="直筒牛仔",
            tags=["牛仔"], asset_id=None, slot="lower",
            style_tags=["casual"], season_tags=["spring", "autumn"], rotation_cooldown_days=2,
        )
        self.assertEqual(top["slot"], "upper")
        self.assertEqual(top["rotation_cooldown_days"], 4)
        self.assertEqual(bottom["slot"], "lower")

        outfit = manager.register_wardrobe_outfit(
            self.core, context, at=now,
            operation_key="op-outfit-create-0001", name="周末休闲套装",
            description="卫衣配牛仔裤",
            slot_items={"upper": top["item_id"], "lower": bottom["item_id"]},
            style_tags=["casual"], season_tags=["spring"], weather_tags=["mild"],
            rotation_cooldown_days=3,
        )
        self.assertEqual(outfit["slot_items"], {"lower": bottom["item_id"], "upper": top["item_id"]})
        # Idempotent replay returns same outfit
        replay = manager.register_wardrobe_outfit(
            self.core, context, at=now,
            operation_key="op-outfit-create-0001", name="周末休闲套装",
            description="卫衣配牛仔裤",
            slot_items={"upper": top["item_id"], "lower": bottom["item_id"]},
            style_tags=["casual"], season_tags=["spring"], weather_tags=["mild"],
            rotation_cooldown_days=3,
        )
        self.assertEqual(replay["outfit_id"], outfit["outfit_id"])

        listed = manager.list_wardrobe_outfits(self.core, context, at=now)
        self.assertEqual(listed["counts"]["active"], 1)
        inv = manager.inventory(self.core, context, at=now)
        self.assertEqual(len(inv["wardrobe_outfits"]), 1)
        self.assertEqual(inv["wardrobe"][0]["slot"], "upper")

        withdrawn = manager.withdraw_wardrobe_outfit(self.core, context, outfit["outfit_id"], at=now)
        self.assertTrue(withdrawn["withdrawn"])

        starter = manager.install_starter_wardrobe(self.core, context, at=now, season="winter")
        self.assertGreater(starter["items_added"], 0)
        self.assertGreater(starter["outfits_added"], 0)

    async def test_daily_outfit_separates_voice_care_from_image_prompt_and_routes_to_voice_plan(self):
        app, context = await self._boot_app()
        self._patch_group(app, ref_target(context), REF_GROUP, {"enabled": True, "daily_outfit_enabled": True})
        self._patch_group(app, wardrobe_target(context), WARDROBE_GROUP, {"enabled": True, "prompt_enabled": True})
        self.settings(app, {"enabled": True, "voice_action_enabled": True}).unwrap()

        owner = app.references.owner(context)
        now = self.clock.now()
        seed_starter_wardrobe(app.references.assets, owner, created_at=now)
        app.sleep_context_provider = lambda ctx, at: {"duration_minutes": 280.0, "late_sleep": True}

        captured_material: dict = {}
        png = _png_bytes()
        png_hash = hashlib.sha256(png).hexdigest()
        main_thread = get_ident()
        rotation_threads: list[int] = []
        orig_batch = app.references.assets.mark_outfit_and_items_worn

        def tracked_batch(*args, **kwargs):
            rotation_threads.append(get_ident())
            return orig_batch(*args, **kwargs)

        async def fake_author(**kwargs):
            captured_material.update(kwargs["material"])
            return SimpleNamespace(prompt="winter coat portrait", mode="fallback", backend="test", strategy="test")

        async def fake_generate_outfit_image(run, prompt, identity):
            run.begin_effect()
            desc = ImageDescriptor(0, "image/png", 32, 32, len(png), png_hash)
            return SimpleNamespace(
                state="succeeded",
                effect="committed",
                error_code="",
                operation_id="op-img-1",
                receipt_ref="rcpt-img-1",
                images=(SimpleNamespace(content=png, descriptor=desc),),
            )

        app.daily_outfit.port = SimpleNamespace(
            outfit_image_route=lambda *_: True,
            outfit_persona=lambda *_: asyncio.sleep(0, result="温柔体贴"),
            generate_outfit_image=fake_generate_outfit_image,
        )
        prepared = app.daily_outfit.prepare_request(context, at=now, operation_key="daily-gen-key-0001")
        self.assertIsNotNone(prepared)
        _key, task = prepared

        with patch("companion_v2.references.daily_outfit.author_daily_outfit_prompt", side_effect=fake_author), patch.object(
            app.references.assets, "mark_outfit_and_items_worn", side_effect=tracked_batch
        ):
            result = await app.daily_outfit.runner.run(context, task.spec.task_id)
        self.assertTrue(result.is_success, result.failure)

        # 1. Image prompt authoring material never receives voice_cue or cross_modal_care
        self.assertNotIn("cross_modal_care", captured_material)
        self.assertNotIn("voice_cue", json.dumps(captured_material, ensure_ascii=False))

        # 2. Rotation update was offloaded off the event loop in 1 atomic batch
        self.assertEqual(len(rotation_threads), 1)
        self.assertNotEqual(rotation_threads[0], main_thread)

        # 3. Stored photo carries cross_modal_care and flows through OutfitContactEvents -> VoicePlan
        photo = app.daily_outfit.share_photo(context, now)
        self.assertIsNotNone(photo)
        care = photo.get("cross_modal_care")
        self.assertIsInstance(care, dict)
        self.assertTrue(care["voice_cue"])
        self.assertIn("late_sleep", care["reasons"])

        object.__setattr__(app.proactive.delivery.sender, "supports_images", True)
        prefs = self.preferences(app, context=context, at=now)
        events = OutfitContactEvents(app.proactive, app.daily_outfit)
        selected, _ = events.select(context, prefs, now)
        self.assertIsNotNone(selected)
        _opportunity, intents, marker = selected
        self.assertEqual(marker["voice_cue"], care["voice_cue"])

        src_rec = require(
            app.proactive.sources.read(
                intents[0].thought.evidence.sources[0],
                resolved=context.actor,
                capability="proactive.contact",
                observed_at=now,
                authorizer=self.identity,
            )
        )
        src_doc = json.loads(src_rec.payload)
        self.assertEqual(src_doc["care_hint"], care["hint"])
        self.assertNotIn("voice_cue", src_doc)

        with patch.object(app.proactive, "_voice_available", return_value=True):
            voice_plan, _poke = app.proactive._expression_plans(
                context,
                prefs,
                "昨晚睡得晚，今天有空记得早点歇会儿。",
                {"voice_worthy": None, "voice_intent": None},
                now,
                voice_instructions=marker["voice_cue"],
            )
        self.assertIsNotNone(voice_plan)
        self.assertEqual(voice_plan.instructions, care["voice_cue"])
        self.assertEqual(VoicePlan.parse(voice_plan.document()), voice_plan)
        plain_voice = VoicePlan("普通语音")
        self.assertNotIn("instructions", plain_voice.document())
        self.assertEqual(VoicePlan.parse(plain_voice.document()), plain_voice)

        async def modern_voice(ctx, speech, *, provider_id="", timeout_seconds=30, instructions=None):
            return instructions

        async def legacy_voice(ctx, speech, *, provider_id="", timeout_seconds=30):
            return speech

        self.assertTrue(_voice_supports_instructions(modern_voice))
        self.assertFalse(_voice_supports_instructions(legacy_voice))

    async def test_game_result_parsing_ttl_pruning_and_reminiscence_seed_consumption(self):
        app, context = await self._boot_app()
        other_context = self.other_window_context("other-private-window")
        self.settings(app, {"enabled": True}).unwrap()
        owner = role_owner_key(context)
        now = self.clock.now()
        today_iso = now.date().isoformat()
        expired_day = (now - timedelta(days=35)).date().isoformat()
        past_day = (now - timedelta(days=3)).date().isoformat()

        # Pre-seed an expired row (35 days old) and a 3-day-old reminiscence seed
        old_seed = build_together_diary_seed(
            owner_key=owner, scope_key=context.key, room_id="room-old",
            mode="watch", title="旧电影", local_date=expired_day,
            observed_at=now - timedelta(days=35),
        )
        past_seed = build_together_diary_seed(
            owner_key=owner, scope_key=context.key, room_id="room-past",
            mode="watch", title="星际穿越", chapter_or_progress="黑洞那段",
            local_date=past_day, observed_at=now - timedelta(days=3),
        )
        record_shared_activity_diary_seed(app.runtime, old_seed)
        record_shared_activity_diary_seed(app.runtime, past_seed)

        # Trigger GameRoomsMethods._record_game_diary_seed with real payload['result'] values
        fake_rooms = SimpleNamespace(_background_tasks=set())
        resolved_ctx = SimpleNamespace(application=app, context=context)
        created_tasks = []
        for idx, result_val in enumerate(("human_win", "bot_win", "draw", "cooperative_success")):
            room = SimpleNamespace(
                source="private",
                room_id=f"game-room-{idx}",
                game_type="gomoku",
                current_score=SimpleNamespace(human_wins=2, bot_wins=1, draws=0),
                game=SimpleNamespace(history=list(range(15 + idx))),
            )
            with patch(
                "astrbot_host.native_extensions.game.rooms_methods.current_room_context",
                return_value=resolved_ctx,
            ):
                task = GameRoomsMethods._record_game_diary_seed(fake_rooms, room, {"result": result_val})
                if task is not None:
                    created_tasks.append(task)
        if created_tasks:
            await asyncio.gather(*created_tasks)

        today_seeds = list_shared_activity_diary_seeds(app.runtime, owner, local_date=today_iso)
        self.assertEqual(
            {seed.outcome for seed in today_seeds},
            {"player_win", "bot_win", "draw", "milestone"},
        )

        # 30-day TTL pruning deleted the 35-day-old row while retaining the 3-day-old row
        self.assertEqual(MAX_SEED_RETENTION_DAYS, 30)
        expired_row = app.runtime.read_one(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            (f"{SHARED_ACTIVITY_SEED_PREFIX}{owner}:{expired_day}",),
        )
        self.assertIsNone(expired_row)
        self.assertIsNotNone(get_shared_activity_diary_seed(app.runtime, owner, past_day, past_seed.seed_id))

        # ReminiscenceContactEvents selects past_seed, validates & projects it cleanly
        prefs = self.preferences(app, context=context, at=now)
        rem = app.proactive.schedule.reminiscence_events
        selected, more = rem.select(context, prefs, now)
        self.assertIsNotNone(selected)
        self.assertTrue(more)
        _opp, intents, marker = selected
        self.assertEqual(marker["kind"], "shared_activity_seed")
        self.assertEqual(marker["seed_id"], past_seed.seed_id)
        rem.validate(context, marker, now + timedelta(minutes=10))

        src_ref = intents[0].thought.evidence.sources[0]
        src_rec = require(
            app.proactive.sources.read(
                src_ref,
                resolved=context.actor,
                capability="proactive.contact",
                observed_at=now,
                authorizer=self.identity,
            )
        )
        projection = _record_projection(src_rec, {}, now)
        self.assertIsNotNone(projection)
        self.assertIn("星际穿越", projection["title"])

        # Another private window does NOT receive context's seed
        prefs_other = self.preferences(app, context=other_context, at=now)
        selected_other, _ = rem.select(other_context, prefs_other, now)
        self.assertIsNone(selected_other)

        # Deleting the backing seed fails both validate() and _validate_source()
        with app.runtime.transaction() as conn:
            conn.execute(
                "DELETE FROM runtime_metadata WHERE key = ?",
                (f"{SHARED_ACTIVITY_SEED_PREFIX}{owner}:{past_day}",),
            )
        with self.assertRaises(TaskError):
            rem.validate(context, marker, now + timedelta(minutes=10))
        with self.assertRaises(TaskError):
            rem._validate_source(src_rec, now + timedelta(minutes=10))


class JournalSeedCollectionTests(ReadingFixture, unittest.IsolatedAsyncioTestCase):
    async def test_evening_journal_collector_consumes_today_seeds_with_scope_isolation(self):
        await self.setup_reading()
        owner = role_owner_key(self.reading_context)
        target = self.target()
        seed_same = build_game_diary_seed(
            owner_key=owner,
            scope_key=self.reading_context.key,
            room_id="r-same",
            game_type="xiangqi",
            outcome="human_win",
            moves=26,
            local_date=target.key.local_date,
            observed_at=NOW,
        )
        seed_other = build_game_diary_seed(
            owner_key=owner,
            scope_key="other-window-scope-key",
            room_id="r-other",
            game_type="gomoku",
            outcome="bot_win",
            moves=19,
            local_date=target.key.local_date,
            observed_at=NOW,
        )
        record_shared_activity_diary_seed(self.app.runtime, seed_same)
        record_shared_activity_diary_seed(self.app.runtime, seed_other)

        gathered = self.app.journal_material_collector.for_day(self.reading_context, target)
        seed_mats = [m for m in gathered.materials if m.material_id.startswith("shared-activity-seed:")]
        self.assertEqual(len(seed_mats), 1)
        self.assertEqual(seed_mats[0].kind, MaterialKind.REFLECTION)
        self.assertIn("中国象棋", seed_mats[0].text)
        self.assertNotIn("五子棋", seed_mats[0].text)
        await self.app.close()


class LiveChatImagePromptWiringTests(unittest.TestCase):
    def test_fake_weight_and_broken_load_guard_removed(self):
        self.assertFalse(hasattr(image_prompt, "FACE_MISMATCH_IDENTITY_WEIGHT"))
        self.assertFalse(hasattr(image_prompt, "LocalPhotoLoadGuardConfig"))
        self.assertFalse(hasattr(image_prompt, "sample_local_host_load"))
        self.assertFalse(hasattr(image_prompt, "evaluate_local_photo_load_guard"))

    def test_kv_cache_stable_and_face_mismatch_mirror_and_garment_strip_wired(self):
        base_id = "ref_base_identity_01"
        outfit_ref = "ref_outfit_01"
        daily_outfit = {
            "local_date": "2026-04-20",
            "item_id": "preset-whole-floral-dress",
            "name": "奶黄碎花连衣裙",
            "slot": "whole",
            "description": "轻盈收腰小碎花连衣裙",
            "tags": ("dress",),
            "bottom_kind": "dress",
            "asset_id": outfit_ref,
        }
        material = {
            "references": (
                {"id": base_id, "label": "基础人设", "roles": ("identity",), "usage": {"base_identity": True}},
                {"id": outfit_ref, "label": "穿搭图", "roles": ("outfit",), "usage": {"base_identity": False}},
            ),
            "daily_outfit": daily_outfit,
        }
        offered = (
            SimpleNamespace(spec=SimpleNamespace(action="image.generate")),
            SimpleNamespace(spec=SimpleNamespace(action="image.edit")),
        )
        values = {
            **IMAGE_OUTPUT_DEFAULTS,
            "trigger_mode": "rules",
            "image_delivery_mode": "auto_send",
        }

        def make_session(user_text: str):
            app = SimpleNamespace(
                native_tool_port=None,
                tasks=SimpleNamespace(now=lambda: datetime(2026, 4, 20, 9, 0, tzinfo=timezone.utc)),
                messages=SimpleNamespace(
                    timezone_name="Asia/Shanghai",
                    reference_materials=SimpleNamespace(prompt_material=lambda ctx, local_date: material),
                ),
            )
            return SimpleNamespace(
                application=app,
                context="ctx",
                state={},
                prepared={"native_input": SimpleNamespace(text=user_text, images=(), at=None)},
                catalog=lambda: offered,
                image_locators=(),
            )

        # 1. Cached system instruction stays byte-identical across ordinary / face-mismatch / mirror-selfie turns
        req_plain = SimpleNamespace(system_prompt="")
        sess_plain = make_session("今天天气真好")
        image_prompt.inject_core_image_prompt(sess_plain, req_plain, offered, values)

        req_face = SimpleNamespace(system_prompt="")
        sess_face = make_session("这张脸有点不像你，重画一下")
        image_prompt.inject_core_image_prompt(sess_face, req_face, offered, values)

        req_mirror = SimpleNamespace(system_prompt="")
        sess_mirror = make_session("拍一张全身对镜自拍给我看")
        image_prompt.inject_core_image_prompt(sess_mirror, req_mirror, offered, values)

        self.assertEqual(req_plain.system_prompt, req_face.system_prompt)
        self.assertEqual(req_plain.system_prompt, req_mirror.system_prompt)
        self.assertNotIn("1.35", sess_face.state["_turn_notes"]["image"])
        self.assertIn("base_identity", sess_face.state["_turn_notes"]["image"])
        self.assertIn("对镜自拍构图", sess_mirror.state["_turn_notes"]["image"])

        # 2. resolve_identity_reference_call consumes _image_face_mismatch: drops stale artifact_id & puts base first
        act1, args1 = image_prompt.resolve_identity_reference_call(
            sess_face,
            "image.edit",
            {"prompt": "重画清晰正脸", "artifact_id": "imgart_stale", "subject_mode": "character"},
        )
        self.assertEqual(act1, "image.edit")
        self.assertNotIn("artifact_id", args1)
        self.assertEqual(args1["reference_ids"], [base_id])
        self.assertEqual(args1["reference_roles"], ["identity"])

        act2, args2 = image_prompt.resolve_identity_reference_call(
            sess_face,
            "image.edit",
            {
                "prompt": "重画穿搭",
                "reference_ids": [outfit_ref, base_id],
                "reference_indices": [],
                "reference_roles": ["outfit", "identity"],
                "subject_mode": "character",
            },
        )
        self.assertEqual(act2, "image.edit")
        self.assertEqual(args2["reference_ids"], [base_id, outfit_ref])
        self.assertEqual(args2["reference_roles"], ["identity", "outfit"])

        # 3. append_image_scene_context strips contradictory garment nouns when daily outfit is active
        args_outfit = {
            "prompt": "floral sundress, blue jeans, smiling in a cozy cafe",
            "reference_ids": [base_id, outfit_ref],
            "subject_mode": "character",
        }
        image_prompt.append_image_scene_context(sess_mirror, "image.edit", args_outfit)
        self.assertIn("floral sundress", args_outfit["prompt"])
        self.assertNotIn("jeans", args_outfit["prompt"])
        self.assertIn("mirror selfie", args_outfit["prompt"])

        # 4. Explicit non-daily-outfit user request is NOT stripped
        args_custom = {
            "prompt": "穿着浅蓝牛仔裤和白T恤在海边散步",
            "reference_ids": [base_id],
            "subject_mode": "character",
        }
        image_prompt.append_image_scene_context(sess_plain, "image.edit", args_custom)
        self.assertIn("浅蓝牛仔裤", args_custom["prompt"])

    def test_image_material_api_exposes_distinct_multi_slot_routes_and_whitelist(self):
        from astrbot_host.image_material_api import ImageMaterialsWebAPI, PREFIX

        api = ImageMaterialsWebAPI(None)
        routes = api.routes()
        paths = [path for path, _, _, _ in routes]
        self.assertEqual(len(paths), len(set(paths)), "route paths must stay distinct")
        route_map = {(path.removeprefix(PREFIX), tuple(methods)) for path, _, methods, _ in routes}
        self.assertIn(("/wardrobe/outfits", ("GET",)), route_map)
        self.assertIn(("/wardrobe/outfits/register", ("POST",)), route_map)
        self.assertIn(("/wardrobe/outfits/withdraw", ("POST",)), route_map)
        self.assertIn(("/wardrobe/starter", ("POST",)), route_map)

        raw = json.dumps({
            "operation_key": "op-multi-slot-0001",
            "name": "针织上衣",
            "description": "米白色",
            "tags": ["针织"],
            "asset_id": None,
            "slot": "upper",
            "style_tags": ["cozy"],
            "season_tags": ["autumn"],
            "rotation_cooldown_days": 3,
        }, ensure_ascii=False).encode("utf-8")
        parsed = api._document(
            raw,
            {"operation_key", "name", "description", "tags", "asset_id"},
            optional={"slot", "style_tags", "season_tags", "rotation_cooldown_days"},
        )
        self.assertEqual(parsed["slot"], "upper")
        self.assertEqual(parsed["rotation_cooldown_days"], 3)


if __name__ == "__main__":
    unittest.main()
