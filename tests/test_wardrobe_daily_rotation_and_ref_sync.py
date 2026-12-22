"""Regression tests for daily wardrobe rotation filtering, outfit reference sync, and daily_outfit persistence."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
from io import BytesIO
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

from astrbot_host.native_extensions import NativeExtensionRegistry
from astrbot_host.native_extensions.images import ImageReferenceLease
from companion_v2.conversation.media.models import ImageDescriptor
from companion_v2.execution.models import TaskError
from companion_v2.foundation.refs import ScopeKind, ScopeRef
from companion_v2.references.configuration import GROUP as REF_GROUP, target_for as ref_target
from companion_v2.references.models import (
    ContentDigest,
    ReferenceAsset,
    ReferenceKind,
    ReferenceRole,
    ReferenceSource,
    ReferenceState,
    WardrobeItem,
    WardrobeOutfit,
    WardrobeSlot,
)
from companion_v2.references.photo_wardrobe_resolver import (
    NON_DAILY_STYLE_TAGS,
    is_daily_rotation_eligible_item,
    is_daily_rotation_eligible_outfit,
    resolve_outfit_for_context,
)
from companion_v2.references.service import OWNED_REFERENCE_PREFIX
from companion_v2.references.wardrobe import (
    GROUP as WARDROBE_GROUP,
    STARTER_WARDROBE_ITEMS,
    STARTER_WARDROBE_OUTFITS,
    target_for as wardrobe_target,
)
from tests.proactive_support import ContactFixture


def _png_bytes(color: str = "#5b7c99") -> bytes:
    buf = BytesIO()
    Image.new("RGB", (32, 32), color).save(buf, format="PNG")
    return buf.getvalue()


class DailyRotationEligibilityTests(unittest.TestCase):
    def test_starter_presets_and_regular_daily_tags_have_zero_side_effects(self):
        items_by_id = {item.item_id: item for item in STARTER_WARDROBE_ITEMS}
        for item in STARTER_WARDROBE_ITEMS:
            with self.subTest(item=item.item_id):
                self.assertTrue(is_daily_rotation_eligible_item(item))
        for outfit in STARTER_WARDROBE_OUTFITS:
            with self.subTest(outfit=outfit.outfit_id):
                self.assertTrue(is_daily_rotation_eligible_outfit(outfit, items_by_id))

        nuanced = WardrobeItem(
            item_id="daily-informal-knit",
            name="日常休闲针织衫",
            tags=("居家", "学院", "修身", "内搭"),
            slot=WardrobeSlot.UPPER,
            style_tags=("informal", "casual", "home", "elegant", "commute"),
            season_tags=("autumn", "winter"),
        )
        self.assertTrue(is_daily_rotation_eligible_item(nuanced))
        self.assertIn("wedding", NON_DAILY_STYLE_TAGS)
        self.assertIn("婚纱", NON_DAILY_STYLE_TAGS)

    def test_non_daily_special_items_excluded_even_when_all_daily_items_on_cooldown(self):
        today = "2026-12-22"
        daily_oldest = WardrobeItem(
            item_id="daily-coat-oldest",
            name="黑色长款羊毛大衣",
            slot=WardrobeSlot.WHOLE,
            style_tags=("daily", "commute", "warm"),
            season_tags=("winter",),
            last_worn_at="2026-12-17",
            rotation_cooldown_days=7,
            thermal_tier="cold",
        )
        daily_recent = WardrobeItem(
            item_id="daily-sweater-recent",
            name="米白高领羊绒毛衣配长裤",
            slot=WardrobeSlot.WHOLE,
            style_tags=("daily", "home", "warm"),
            season_tags=("winter",),
            last_worn_at="2026-12-21",
            rotation_cooldown_days=7,
            thermal_tier="cold",
        )
        special_items = (
            WardrobeItem(
                item_id="special-wedding",
                name="纯白抹胸婚纱",
                slot=WardrobeSlot.WHOLE,
                style_tags=("wedding",),
            ),
            WardrobeItem(
                item_id="special-formal-gown",
                name="黑色露背晚礼服",
                slot=WardrobeSlot.WHOLE,
                style_tags=("formal", "gown"),
            ),
            WardrobeItem(
                item_id="special-sleepwear",
                name="长袖开襟睡衣",
                slot=WardrobeSlot.WHOLE,
                style_tags=("sleepwear", "pajamas"),
            ),
            WardrobeItem(
                item_id="special-disguise",
                name="微服变装套装",
                slot=WardrobeSlot.WHOLE,
                style_tags=("disguise", "costume"),
            ),
            WardrobeItem(
                item_id="special-uniform",
                name="冬季高中校服",
                slot=WardrobeSlot.WHOLE,
                style_tags=("uniform",),
            ),
            WardrobeItem(
                item_id="special-swim",
                name="海边分体泳装",
                slot=WardrobeSlot.WHOLE,
                style_tags=("swimwear",),
            ),
            WardrobeItem(
                item_id="special-zh-wedding",
                name="教堂白纱",
                tags=("纯白婚纱",),
                slot=WardrobeSlot.WHOLE,
            ),
            WardrobeItem(
                item_id="special-zh-gown",
                name="独奏会礼服",
                tags=("晚礼服",),
                slot=WardrobeSlot.WHOLE,
            ),
            WardrobeItem(
                item_id="special-zh-pajamas",
                name="居家睡衣",
                tags=("睡衣",),
                slot=WardrobeSlot.WHOLE,
            ),
            WardrobeItem(
                item_id="special-zh-uniform",
                name="校园制服",
                tags=("高中校服",),
                slot=WardrobeSlot.WHOLE,
            ),
            WardrobeItem(
                item_id="special-intimate",
                name="贴身吊带",
                slot=WardrobeSlot.INTIMATE,
            ),
        )
        special_ids = {item.item_id for item in special_items}

        # Across multiple seeds, special items must never be selected; the least-recently-worn
        # daily item (2026-12-17) must beat the recently worn daily item (2026-12-21).
        for idx in range(12):
            resolved = resolve_outfit_for_context(
                (daily_recent, *special_items, daily_oldest),
                local_date=today,
                weather={"temperature_c": 6.0, "condition": "多云"},
                rotation_days=7,
                seed=f"rotation-seed-{idx}",
            )
            self.assertTrue(resolved.slots)
            self.assertTrue(special_ids.isdisjoint(resolved.item_ids))
            self.assertEqual(resolved.slots[WardrobeSlot.WHOLE.value].item_id, "daily-coat-oldest")

    def test_non_daily_outfits_and_mixed_bundles_are_excluded_and_oldest_daily_bundle_wins(self):
        today = "2026-12-22"
        daily_coat = WardrobeItem(
            item_id="item-coat",
            name="深灰羊毛大衣",
            slot=WardrobeSlot.OUTER,
            style_tags=("daily", "warm"),
            season_tags=("winter",),
            last_worn_at="2026-12-16",
            rotation_cooldown_days=7,
        )
        daily_knit = WardrobeItem(
            item_id="item-knit",
            name="黑色羊绒毛衣",
            slot=WardrobeSlot.UPPER,
            style_tags=("daily", "warm"),
            season_tags=("winter",),
            last_worn_at="2026-12-16",
            rotation_cooldown_days=7,
        )
        daily_cardigan = WardrobeItem(
            item_id="item-cardigan",
            name="深V针织开衫",
            slot=WardrobeSlot.WHOLE,
            style_tags=("home", "daily", "warm"),
            season_tags=("winter",),
            last_worn_at="2026-12-21",
            rotation_cooldown_days=7,
        )
        daily_scarf = WardrobeItem(
            item_id="item-scarf",
            name="格纹围巾",
            slot=WardrobeSlot.ACCESSORY,
            style_tags=("daily", "warm"),
            season_tags=("winter",),
        )
        wedding_gown = WardrobeItem(
            item_id="item-wedding",
            name="纯白婚纱",
            slot=WardrobeSlot.WHOLE,
            style_tags=("wedding",),
        )

        # Bundle 1: explicitly tagged formal.
        formal_bundle = WardrobeOutfit(
            outfit_id="outfit-formal",
            name="音乐会正式礼服套装",
            slot_items=(("whole", "item-cardigan"),),
            style_tags=("formal",),
            season_tags=("winter",),
            weather_tags=("cold",),
        )
        # Bundle 2: untagged bundle that mixes a wedding gown with a daily scarf.
        mixed_wedding_bundle = WardrobeOutfit(
            outfit_id="outfit-mixed-wedding",
            name="婚礼造型",
            slot_items=(("whole", "item-wedding"), ("accessory", "item-scarf")),
            season_tags=("winter",),
            weather_tags=("cold",),
        )
        # Bundle 3 & 4: both daily and on cooldown, different last_worn_at.
        daily_bundle_oldest = WardrobeOutfit(
            outfit_id="outfit-daily-oldest",
            name="冬日大衣通勤",
            slot_items=(("outer", "item-coat"), ("upper", "item-knit")),
            style_tags=("daily", "commute"),
            season_tags=("winter",),
            weather_tags=("cold",),
            last_worn_at="2026-12-16",
            rotation_cooldown_days=7,
        )
        daily_bundle_recent = WardrobeOutfit(
            outfit_id="outfit-daily-recent",
            name="冬日居家开衫",
            slot_items=(("whole", "item-cardigan"),),
            style_tags=("home", "daily"),
            season_tags=("winter",),
            weather_tags=("cold",),
            last_worn_at="2026-12-21",
            rotation_cooldown_days=7,
        )

        all_items = (daily_coat, daily_knit, daily_cardigan, daily_scarf, wedding_gown)
        resolved = resolve_outfit_for_context(
            all_items,
            (formal_bundle, mixed_wedding_bundle, daily_bundle_recent, daily_bundle_oldest),
            local_date=today,
            weather={"temperature_c": 7.0, "condition": "阴"},
            rotation_days=7,
            seed="bundle-check",
        )
        self.assertEqual(resolved.outfit_id, "outfit-daily-oldest")
        self.assertNotIn("item-wedding", resolved.item_ids)

    def test_wardrobe_with_only_special_items_returns_empty_unless_explicitly_allowed(self):
        wedding = WardrobeItem(
            item_id="only-wedding",
            name="纯白婚纱",
            slot=WardrobeSlot.WHOLE,
            style_tags=("wedding",),
        )
        pajamas = WardrobeItem(
            item_id="only-pajamas",
            name="丝绸睡衣",
            slot=WardrobeSlot.WHOLE,
            style_tags=("sleepwear",),
        )
        daily = resolve_outfit_for_context((wedding, pajamas), local_date="2026-12-22")
        self.assertEqual(daily.slots, {})
        self.assertIsNone(daily.suggested_garment)

        explicit = resolve_outfit_for_context(
            (wedding, pajamas), local_date="2026-12-22", allow_special_occasion=True,
        )
        self.assertIn(WardrobeSlot.WHOLE.value, explicit.slots)


class DailyOutfitRefAndSyncTests(ContactFixture, unittest.IsolatedAsyncioTestCase):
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

    def _register_owned_asset(
        self, app, context, asset_id: str, *, role: ReferenceRole, extra_roles=(),
        color: str = "#445566", base_identity: bool = False, owned: bool = True,
    ):
        payload = _png_bytes(color)
        media_ref = (OWNED_REFERENCE_PREFIX + f"test:{asset_id}") if owned else f"external:{asset_id}"
        now = self.clock.now()
        owner = app.references.owner(context)
        asset = app.references.assets.put(
            owner,
            ReferenceAsset(
                asset_id=asset_id,
                kind=ReferenceKind.REFERENCE_IMAGE,
                role=role,
                content_hash=ContentDigest(hashlib.sha256(payload).hexdigest()),
                size_bytes=len(payload),
                mime_type="image/png",
                media_ref=media_ref,
                source=ReferenceSource.OPERATOR,
                label=asset_id,
                revision=1,
                created_at=now,
                updated_at=now,
            ),
            created_at=now,
            payload=payload if owned else None,
        )
        for extra in extra_roles:
            app.references.assets.add_role(owner, asset_id, extra, created_at=now)
        if base_identity:
            from companion_v2.references.usage import default_usage
            roles = tuple(dict.fromkeys((role, *extra_roles)))
            app.references.assets.update_registration(
                owner,
                asset_id,
                label=asset_id,
                roles=roles,
                expected_revision=asset.revision,
                updated_at=now,
                usage={**default_usage(), "base_identity": True},
            )
        return asset, payload

    def _make_success_result(self, png: bytes):
        png_hash = hashlib.sha256(png).hexdigest()
        desc = ImageDescriptor(0, "image/png", 32, 32, len(png), png_hash)
        return SimpleNamespace(
            state="succeeded",
            effect="committed",
            error_code="",
            operation_id="op-daily-1",
            receipt_ref="rcpt-daily-1",
            images=(SimpleNamespace(content=png, descriptor=desc),),
        )

    async def test_daily_outfit_passes_identity_and_outfit_asset_and_syncs_daily_table_and_prompt_material(self):
        app, context = await self._boot_app()
        self._patch_group(app, ref_target(context), REF_GROUP, {"enabled": True, "daily_outfit_enabled": True})
        self._patch_group(app, wardrobe_target(context), WARDROBE_GROUP, {"enabled": True, "prompt_enabled": True})

        owner = app.references.owner(context)
        now = self.clock.now()
        today_iso = app.daily_outfit._day(context, now)[0].isoformat()

        self._register_owned_asset(
            app, context, "ref-base-id",
            role=ReferenceRole.IDENTITY, extra_roles=(ReferenceRole.OUTFIT,),
            color="#334455", base_identity=True,
        )
        self._register_owned_asset(
            app, context, "ref-winter-coat",
            role=ReferenceRole.OUTFIT, color="#111111",
        )

        # Seed a winter coat item bound to ref-winter-coat + a wedding item that must be excluded.
        app.references.assets.put_item(
            owner,
            WardrobeItem(
                item_id="item-winter-coat",
                name="黑色修身长款羊毛大衣",
                description="剪裁利落的黑色长款大衣配格纹围巾",
                tags=("大衣", "冬季"),
                asset_id="ref-winter-coat",
                slot=WardrobeSlot.OUTER,
                style_tags=("daily", "warm", "commute"),
                season_tags=("winter", "autumn", "spring"),
                rotation_cooldown_days=3,
            ),
            created_at=now,
        )
        app.references.assets.put_item(
            owner,
            WardrobeItem(
                item_id="item-shirt",
                name="象牙白长袖衬衫",
                description="垂坠象牙白衬衫",
                slot=WardrobeSlot.UPPER,
                style_tags=("daily",),
                season_tags=("winter", "autumn", "spring"),
            ),
            created_at=now,
        )
        app.references.assets.put_item(
            owner,
            WardrobeItem(
                item_id="item-trousers",
                name="深灰直筒长裤",
                description="利落深灰高腰长裤",
                slot=WardrobeSlot.LOWER,
                style_tags=("daily",),
                season_tags=("winter", "autumn", "spring"),
            ),
            created_at=now,
        )
        app.references.assets.put_item(
            owner,
            WardrobeItem(
                item_id="item-wedding-excluded",
                name="纯白婚纱",
                description="婚礼专用",
                slot=WardrobeSlot.WHOLE,
                style_tags=("wedding",),
            ),
            created_at=now,
        )
        app.references.assets.put_outfit(
            owner,
            WardrobeOutfit(
                outfit_id="outfit-winter-commute",
                name="冬日通勤大衣套装",
                description="黑大衣内搭白衬衫与长裤",
                slot_items=(("outer", "item-winter-coat"), ("upper", "item-shirt"), ("lower", "item-trousers")),
                style_tags=("daily", "commute"),
                season_tags=("winter", "autumn", "spring"),
                weather_tags=("cold", "cool", "mild"),
                rotation_cooldown_days=3,
            ),
            created_at=now,
        )

        # Before generation, wardrobe_daily_outfits is empty and foreground material has daily_outfit=None.
        before_material = app.references.prompt_material(context, local_date=today_iso)
        self.assertIsNone(before_material["daily_outfit"])

        captured_calls = []
        png = _png_bytes("#223344")

        async def fake_author(**kwargs):
            return SimpleNamespace(prompt="winter coat portrait", mode="natural", backend="test", strategy="test")

        async def fake_generate_outfit_image(run, prompt, identity, *, outfit_references=()):
            captured_calls.append((prompt, identity, tuple(outfit_references)))
            run.begin_effect()
            return self._make_success_result(png)

        app.daily_outfit.port = SimpleNamespace(
            outfit_image_route=lambda *_: True,
            outfit_persona=lambda *_: asyncio.sleep(0, result="沉静利落"),
            generate_outfit_image=fake_generate_outfit_image,
        )
        prepared = app.daily_outfit.prepare_request(context, at=now, operation_key="daily-sync-op-0001")
        self.assertIsNotNone(prepared)
        _key, task = prepared

        with patch("companion_v2.references.daily_outfit.author_daily_outfit_prompt", side_effect=fake_author):
            result = await app.daily_outfit.runner.run(context, task.spec.task_id)
        self.assertTrue(result.is_success, result.failure)

        # Both identity and the bound outfit asset_id are forwarded to the image port.
        self.assertEqual(len(captured_calls), 1)
        _prompt, passed_identity, passed_outfit_refs = captured_calls[0]
        self.assertEqual(passed_identity, "ref-base-id")
        self.assertEqual(passed_outfit_refs, ("ref-winter-coat",))

        # wardrobe_daily_outfits is synced and foreground prompt_material reads it consistently.
        committed_item = app.references.assets.daily_outfit_item(owner, today_iso)
        self.assertIsNotNone(committed_item)
        self.assertEqual(committed_item.item_id, "item-winter-coat")

        after_material = app.references.prompt_material(context, local_date=today_iso)
        self.assertIsNotNone(after_material["daily_outfit"])
        self.assertEqual(after_material["daily_outfit"]["item_id"], "item-winter-coat")
        self.assertEqual(after_material["daily_outfit"]["name"], "黑色修身长款羊毛大衣")
        self.assertEqual(after_material["daily_outfit"]["slot"], "outer")
        self.assertEqual(after_material["daily_outfit"]["asset_id"], "ref-winter-coat")
        self.assertIn("daily_outfit_photo", after_material)

        # runtime_metadata photo record remains intact.
        photo = app.daily_outfit.share_photo(context, now)
        self.assertIsNotNone(photo)
        self.assertEqual(photo["resolved_outfit"]["outfit_id"], "outfit-winter-commute")

    async def test_daily_outfit_deduplicates_identity_skips_invalid_assets_and_supports_legacy_3arg_port(self):
        app, context = await self._boot_app()
        self._patch_group(app, ref_target(context), REF_GROUP, {"enabled": True, "daily_outfit_enabled": True})
        self._patch_group(app, wardrobe_target(context), WARDROBE_GROUP, {"enabled": True, "prompt_enabled": True})

        owner = app.references.owner(context)
        now = self.clock.now()
        today_iso = app.daily_outfit._day(context, now)[0].isoformat()

        self._register_owned_asset(
            app, context, "ref-base-id",
            role=ReferenceRole.IDENTITY, extra_roles=(ReferenceRole.OUTFIT,),
            color="#334455", base_identity=True,
        )
        self._register_owned_asset(
            app, context, "ref-scene-only",
            role=ReferenceRole.SCENE, color="#667788",
        )
        self._register_owned_asset(
            app, context, "ref-withdrawn",
            role=ReferenceRole.OUTFIT, color="#778899",
        )
        app.references.assets.withdraw(owner, "ref-withdrawn", updated_at=now)
        self._register_owned_asset(
            app, context, "ref-valid-outfit",
            role=ReferenceRole.OUTFIT, color="#99aabb",
        )

        # Case 1: items pointing at identity, scene-only, and withdrawn assets must be skipped cleanly.
        same_as_id = WardrobeItem("i-same", "标志私服", asset_id="ref-base-id", slot=WardrobeSlot.WHOLE)
        scene_only = WardrobeItem("i-scene", "场景错绑", asset_id="ref-scene-only", slot=WardrobeSlot.OUTER)
        withdrawn = WardrobeItem("i-gone", "已下架图", asset_id="ref-withdrawn", slot=WardrobeSlot.UPPER)
        valid = WardrobeItem("i-ok", "有效穿搭图", asset_id="ref-valid-outfit", slot=WardrobeSlot.LOWER)
        resolved_refs = app.daily_outfit._valid_outfit_reference_ids(
            context, now, (same_as_id, scene_only, withdrawn, valid), identity="ref-base-id",
        )
        self.assertEqual(resolved_refs, ("ref-valid-outfit",))

        # Case 2: legacy 3-argument port stub (no outfit_references kwarg) works with zero TypeError.
        app.references.assets.put_item(
            owner,
            WardrobeItem(
                item_id="item-legacy-port",
                name="米白针织开衫",
                description="温柔日常开衫",
                asset_id="ref-valid-outfit",
                slot=WardrobeSlot.WHOLE,
                style_tags=("daily",),
            ),
            created_at=now,
        )
        legacy_calls = []
        png = _png_bytes("#335544")

        async def legacy_generate_outfit_image(run, prompt, identity):
            legacy_calls.append((prompt, identity))
            run.begin_effect()
            return self._make_success_result(png)

        async def fake_author(**kwargs):
            return SimpleNamespace(prompt="cardigan portrait", mode="natural", backend="test", strategy="test")

        app.daily_outfit.port = SimpleNamespace(
            outfit_image_route=lambda *_: True,
            outfit_persona=lambda *_: asyncio.sleep(0, result="温柔"),
            generate_outfit_image=legacy_generate_outfit_image,
        )
        _key, task = app.daily_outfit.prepare_request(context, at=now, operation_key="legacy-port-op-0001")
        with patch("companion_v2.references.daily_outfit.author_daily_outfit_prompt", side_effect=fake_author):
            res = await app.daily_outfit.runner.run(context, task.spec.task_id)
        self.assertTrue(res.is_success, res.failure)
        self.assertEqual(len(legacy_calls), 1)
        self.assertEqual(legacy_calls[0][1], "ref-base-id")
        self.assertEqual(app.references.assets.daily_outfit_item(owner, today_iso).item_id, "item-legacy-port")

    async def test_daily_outfit_sync_is_idempotent_upsert_and_survives_sync_failure(self):
        app, context = await self._boot_app()
        self._patch_group(app, ref_target(context), REF_GROUP, {"enabled": True, "daily_outfit_enabled": True})
        self._patch_group(app, wardrobe_target(context), WARDROBE_GROUP, {"enabled": True, "prompt_enabled": True})

        owner = app.references.owner(context)
        now = self.clock.now()
        today_iso = app.daily_outfit._day(context, now)[0].isoformat()

        app.references.assets.put_item(
            owner,
            WardrobeItem(
                item_id="item-day-a",
                name="米白针织衫",
                slot=WardrobeSlot.WHOLE,
                style_tags=("daily",),
                rotation_cooldown_days=5,
            ),
            created_at=now,
        )
        app.references.assets.put_item(
            owner,
            WardrobeItem(
                item_id="item-day-b",
                name="炭灰风衣",
                slot=WardrobeSlot.WHOLE,
                style_tags=("daily",),
                rotation_cooldown_days=5,
            ),
            created_at=now,
        )

        png_1 = _png_bytes("#224466")
        png_2 = _png_bytes("#664422")
        queue = [png_1, png_2]

        async def fake_author(**kwargs):
            return SimpleNamespace(prompt="daily portrait", mode="natural", backend="test", strategy="test")

        async def fake_gen(run, prompt, identity, *, outfit_references=()):
            run.begin_effect()
            return self._make_success_result(queue.pop(0))

        app.daily_outfit.port = SimpleNamespace(
            outfit_image_route=lambda *_: True,
            outfit_persona=lambda *_: asyncio.sleep(0, result="自然"),
            generate_outfit_image=fake_gen,
        )

        # First generation inserts into wardrobe_daily_outfits.
        _k1, t1 = app.daily_outfit.prepare_request(context, at=now, operation_key="upsert-op-0001")
        with patch("companion_v2.references.daily_outfit.author_daily_outfit_prompt", side_effect=fake_author):
            r1 = await app.daily_outfit.runner.run(context, t1.spec.task_id)
        self.assertTrue(r1.is_success, r1.failure)
        first_item = app.references.assets.daily_outfit_item(owner, today_iso)
        self.assertIsNotNone(first_item)

        # Second generation on the same date upserts cleanly (still 1 row for today, switched to the other item).
        _k2, t2 = app.daily_outfit.prepare_request(context, at=now, operation_key="upsert-op-0002")
        with patch("companion_v2.references.daily_outfit.author_daily_outfit_prompt", side_effect=fake_author):
            r2 = await app.daily_outfit.runner.run(context, t2.spec.task_id)
        self.assertTrue(r2.is_success, r2.failure)
        second_item = app.references.assets.daily_outfit_item(owner, today_iso)
        self.assertIsNotNone(second_item)
        self.assertNotEqual(second_item.item_id, first_item.item_id)
        row_count = app.runtime.read_one(
            "SELECT COUNT(*) AS n FROM wardrobe_daily_outfits WHERE owner_key = ? AND local_date = ?",
            (owner, today_iso),
        )["n"]
        self.assertEqual(row_count, 1)

        # Third generation where select_daily_item raises must NOT fail generate() or corrupt runtime_metadata.
        queue.append(_png_bytes("#887766"))
        _k3, t3 = app.daily_outfit.prepare_request(context, at=now, operation_key="upsert-op-0003")
        with patch("companion_v2.references.daily_outfit.author_daily_outfit_prompt", side_effect=fake_author), patch.object(
            app.references.assets,
            "select_daily_item",
            side_effect=TaskError("wardrobe_item_missing", "withdrawn mid-flight"),
        ):
            r3 = await app.daily_outfit.runner.run(context, t3.spec.task_id)
        self.assertTrue(r3.is_success, r3.failure)
        self.assertIsNotNone(app.daily_outfit.share_photo(context, now))

    async def test_native_extension_registry_forwards_identity_and_outfit_references_to_lease(self):
        app, context = await self._boot_app()
        self._patch_group(app, ref_target(context), REF_GROUP, {"enabled": True, "daily_outfit_enabled": True})

        self._register_owned_asset(
            app, context, "ref-id-1",
            role=ReferenceRole.IDENTITY, color="#334455", base_identity=True,
        )
        self._register_owned_asset(
            app, context, "ref-outfit-1",
            role=ReferenceRole.OUTFIT, color="#112233",
        )

        registry = NativeExtensionRegistry.__new__(NativeExtensionRegistry)
        registry.application = app
        registry.runtime = app.runtime
        registry.now = self.clock.now
        descriptor = SimpleNamespace(tool=SimpleNamespace(action="image.edit"))
        declaration = SimpleNamespace(host_tool_id="host-image-edit", descriptor=descriptor)
        registry.role_image_route = lambda ctx, anchor=None: declaration

        captured_invocations = []

        async def fake_invoke(host_tool_id, invocation, *, role_references_only=False, on_dispatch=None):
            lease = ImageReferenceLease(registry, invocation, role_references_only=role_references_only)
            captured_invocations.append((
                host_tool_id,
                json.loads(invocation.arguments_json),
                role_references_only,
                lease.selected_roles(),
                tuple(offer["reference_id"] for offer in lease.offers),
            ))
            return SimpleNamespace(state="succeeded")

        registry.invoke = fake_invoke

        now = self.clock.now()
        run = SimpleNamespace(
            task=SimpleNamespace(
                task_id="task-daily-1",
                spec=SimpleNamespace(
                    context=context,
                    request_ref="req-daily-1",
                    deadline_at=now + timedelta(minutes=5),
                ),
            ),
            begin_effect=lambda: None,
            validate=lambda: None,
        )

        # 1. With identity + outfit reference (and duplicate identity filtered out cleanly).
        await registry.generate_outfit_image(
            run, "winter coat portrait", "ref-id-1",
            outfit_references=("ref-id-1", "ref-outfit-1", "ref-outfit-1"),
        )
        _host_id, args, role_only, selected_roles, offer_ids = captured_invocations[-1]
        self.assertTrue(role_only)
        self.assertEqual(args["reference_ids"], ["ref-id-1", "ref-outfit-1"])
        self.assertEqual(args["reference_roles"], ["identity", "outfit"])
        self.assertEqual(args["reference_indices"], [])
        self.assertEqual(selected_roles, ("identity", "outfit"))
        self.assertEqual(offer_ids, ("ref-id-1", "ref-outfit-1"))

        # 2. Legacy 3-argument call stays 100% backward compatible.
        await registry.generate_outfit_image(run, "identity only portrait", "ref-id-1")
        _host_id, args_legacy, _role_only, selected_legacy, _offer_ids = captured_invocations[-1]
        self.assertEqual(args_legacy["reference_ids"], ["ref-id-1"])
        self.assertEqual(args_legacy["reference_roles"], ["identity"])
        self.assertEqual(args_legacy["reference_indices"], [])
        self.assertEqual(selected_legacy, ("identity",))
        self.assertNotIn("subject_mode", args_legacy)

        # 3. Outfit reference without identity routes cleanly with character subject_mode.
        await registry.generate_outfit_image(
            run, "outfit only portrait", None, outfit_references=("ref-outfit-1",),
        )
        _host_id, args_outfit_only, _role_only, selected_outfit_only, _offer_ids = captured_invocations[-1]
        self.assertEqual(args_outfit_only["reference_ids"], ["ref-outfit-1"])
        self.assertEqual(args_outfit_only["reference_roles"], ["outfit"])
        self.assertEqual(args_outfit_only["subject_mode"], "character")
        self.assertEqual(selected_outfit_only, ("outfit",))


if __name__ == "__main__":
    unittest.main()
