"""Wardrobe changes made through the same tools offered to a private reply."""

from datetime import timedelta
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from tests import astrbot_data_root as _astrbot_test_root  # Isolate SDK caches before any host imports.
from astrbot_host.core_reply_tools import native_tool_name
from astrbot_host.multi_controller import AstrBotMultiController
from tests.group_host_support import GroupFixture
from tests.multi_host_support import MultiFixture
from tests.test_core_reply_owner_tools import NativeOwnerCalls
from tests.test_host_application import HostFixture
from tests.test_management_access import ROLE, SCOPE
from tests.test_role_tool_loop import answered, requested
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.conversation.media.output_settings import (
    ImageOutputConfigurationOwner, configuration_fields as output_fields,
)
from companion_v2.execution.models import encode
from companion_v2.identity_policy.models import AuthorizationTier
from companion_v2.model_gateway.models import ToolCall
from companion_v2.references.configuration import configuration_fields as reference_fields
from companion_v2.references.management import ReferenceMaterialManagement
from companion_v2.references.models import ReferenceState
from companion_v2.references.wardrobe import WardrobeConfigurationOwner, configuration_fields


def enable_wardrobe(runtime, target, at, **overrides):
    owner = WardrobeConfigurationOwner(runtime)
    fields = configuration_fields()
    settings = {"enabled": True, "prompt_enabled": True, **overrides}
    owner.write(target, fields, changes={"wardrobe." + key: value for key, value in settings.items()},
                reset=(), expected_revision=owner.read(target, fields).revision, observed_at=at)


class WardrobeToolTests(NativeOwnerCalls, MultiFixture, unittest.IsolatedAsyncioTestCase):
    controller: AstrBotMultiController

    async def asyncSetUp(self):
        self.app = await self.start_host()
        self.controller.authority.ensure_core_admin_tier(self.controller.settings.target("first"))
        self.context = self.controller.authority.context("first", "role-a")
        self.configure_wardrobe()

    async def restart_host(self):
        await self.controller.terminate()
        self.controller = self.make_controller()
        self.app = await self.start_host()
        self.context = self.controller.authority.context("first", "role-a")

    def configure_wardrobe(self, **changes):
        target = self.app.wardrobe_settings.target(self.context)
        enable_wardrobe(self.app.runtime, target, self.clock.now(), **changes)

    def register(self, name, *, description="", tags=()):
        # Use the dashboard API to ensure the model sees the very same items.
        result = ReferenceMaterialManagement(self.app).register_wardrobe_item(
            self.context.actor, self.context, at=self.clock.now(), name=name, description=description,
            tags=list(tags), operation_key="test-wardrobe-" + self.clock.now().isoformat())
        self.clock.advance(timedelta(seconds=1))
        return result["item_id"]

    def enable_daily_outfit(self, *, photos=True):
        settings = self.app.reference_settings
        target = settings.target(self.context)
        fields = reference_fields()
        settings.owner.write(target, fields, changes={"photo.reference.enabled": photos,
                                                      "photo.reference.daily_outfit_enabled": True},
                             reset=(), expected_revision=settings.owner.read(target, fields).revision,
                             observed_at=self.clock.now())

    async def proactive_prompt(self, scene, *, mode="character", backend="natural", before_dispatch=None):
        owner = ImageOutputConfigurationOwner(self.app.runtime)
        target = self.app.wardrobe_settings.target(self.context)
        fields = output_fields()
        owner.write(target, fields, changes={"conversation.image_output.proactive_enabled": True,
                                             "conversation.image_output.proactive_probability": 1.0},
                    reset=(), expected_revision=owner.read(target, fields).revision, observed_at=self.clock.now())
        prompts = []

        async def capture(run, prompt, identity, **kwargs):
            if before_dispatch:
                before_dispatch()
                kwargs["on_dispatch"]()
            prompts.append(prompt)
            return NS(state="failed", effect="not_committed", error_code="provider_offline")

        images = self.app.proactive.images
        images.port = NS(application=self.app, role_image_route=lambda ctx: True,
                         image_prompt_backend_info=lambda ctx, **kw: {"mode": backend},
                         generate_role_image=capture)
        run = NS(task=NS(spec=NS(context=self.context)), supervisor=self.app.tasks,
                 validate=lambda: None, begin_effect=lambda: None)
        result, _ = await images.generate(run, "contact", scene, "hash", subject_mode=mode, gate_engine="rules_only")
        if before_dispatch:
            self.assertEqual(result["code"], "proactive_image_outfit_changed", result)
            self.assertEqual(prompts, [])
            return
        self.assertEqual(result["code"], "provider_offline", result)
        return prompts[0]

    async def test_add_persists_in_the_role_wardrobe_across_native_turns(self):
        event = self.event(text="把新买的针织衫放进衣柜")
        _, request = await self.bind(event)
        arguments = {"action": "add", "name": "针织衫", "description": "米白色开衫", "tags": ["居家"]}
        added = await self.call(event, request, "wardrobe.manage", arguments, "add-cardigan")
        self.assertEqual(added["effect"], "committed", added)
        replay = await self.call(event, request, "wardrobe.manage", arguments, "add-cardigan")
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["payload"], added["payload"])

        later = self.event(identifier="outfit-check", text="衣柜里有什么？")
        _, request = await self.bind(later)
        listed = await self.call(later, request, "wardrobe.manage", {"action": "list"})
        self.assertEqual(listed["effect"], "none", listed)
        item, = listed["payload"]["items"]
        self.assertEqual(item["item_id"], added["payload"]["item_id"])
        self.assertEqual(item["name"], "针织衫")
        self.assertEqual(item["tags"], ["居家"])
        self.assertFalse(listed["payload"]["wear_enabled"])
        stored, = self.app.references.wardrobe_material(self.context)["items"]
        self.assertEqual((stored.item_id, stored.description, stored.tags), (item["item_id"], "米白色开衫", ("居家",)))

    async def test_invalid_list_rejects_write_fields_without_reading_the_write_source(self):
        event = self.event(text="衣柜里有什么？")
        _, request = await self.bind(event)
        with patch("companion_v2.conversation.native_tool_sources.input_row") as source:
            result = await self.call(event, request, "wardrobe.manage", {"action": "list", "name": "外套"})
        source.assert_not_called()
        self.assertEqual(result["code"], "invalid_tool_arguments", result)

    async def test_disabling_prompt_access_blocks_a_previously_mounted_tool(self):
        event = self.event(text="把裙子放进衣柜")
        _, request = await self.bind(event)
        self.configure_wardrobe(prompt_enabled=False)
        result = await self.call(event, request, "wardrobe.manage", {"action": "add", "name": "裙子"})
        self.assertEqual(result["state"], "failed", result)
        self.assertEqual(self.app.references.list_items(self.context, allow_disabled=True), ())
        _, disabled = await self.bind(self.event(identifier="disabled"))
        self.assertIsNone(disabled.func_tool.get_tool(native_tool_name("wardrobe.manage")))

    async def test_another_persona_cannot_list_or_remove_the_first_personas_item(self):
        other_id = self.register("外套")
        switch = self.event(identifier="switch")
        self.window_personas[switch.unified_msg_origin] = "second"
        prepared, _ = await self.bind(switch)
        self.context = prepared["context"]
        self.assertEqual(self.context.role_binding.role.subject_id, "role-b")
        self.configure_wardrobe()
        event = self.event(identifier="own-closet", text="查看我的衣柜")
        _, request = await self.bind(event)
        result = await self.call(event, request, "wardrobe.manage", {"action": "list"})
        self.assertEqual(result["payload"]["items"], [])
        remove = await self.call(event, request, "wardrobe.manage", {"action": "remove", "item_id": other_id})
        self.assertEqual(remove.get("code"), "wardrobe_item_missing", remove)

    async def test_list_can_find_new_clothes_beyond_the_prompt_limit(self):
        self.configure_wardrobe(prompt_max_items=1)
        for name in ("cardigan", "new-coat"):
            self.register(name)
        event = self.event(text="衣柜里还有什么？")
        _, request = await self.bind(event)
        first = await self.call(event, request, "wardrobe.manage", {"action": "list"})
        self.assertEqual([item["name"] for item in first["payload"]["items"]], ["cardigan"])
        more = await self.call(event, request, "wardrobe.manage",
                               {"action": "list", "offset": first["payload"]["next_offset"]})
        self.assertEqual([item["name"] for item in more["payload"]["items"]], ["new-coat"])
        self.assertIsNone(more["payload"]["next_offset"])

    async def test_a_full_wardrobe_with_long_tags_fits_the_tool_result_budget_in_pages(self):
        self.configure_wardrobe(prompt_max_items=24)
        tags = ["材质" * 18 + str(i) for i in range(16)]
        for index in range(24):
            self.register(f"开衫{index}", description="针织" * 100, tags=tags)
        event = self.event(text="列出衣柜里的衣服")
        _, request = await self.bind(event)
        offset = 0
        seen: set[str] = set()
        while offset is not None:
            raw = await self.invoke(event, request, "wardrobe.manage", {"action": "list", "offset": offset})
            self.assertLessEqual(len(raw.encode()), 65536)
            payload = json.loads(raw)["payload"]
            seen.update(item["item_id"] for item in payload["items"])
            self.assertTrue(payload["items"])
            self.assertEqual(len(seen), offset + len(payload["items"]))
            offset = payload["next_offset"]
            self.assertIn(offset, (None, len(seen)))
        self.assertEqual(len(seen), 24)

    async def test_remove_withdraws_only_the_requested_item_and_replays_once(self):
        references = self.app.references
        red = self.register("开衫", description="红色")
        blue = self.register("开衫", description="蓝色")
        event = self.event(text="从衣柜删除红开衫，保留蓝色的")
        _, request = await self.bind(event)
        arguments = {"action": "remove", "item_id": red}
        removed = await self.call(event, request, "wardrobe.manage", arguments, "remove-red")
        self.assertEqual(removed["effect"], "committed", removed)
        self.assertEqual(removed["payload"]["state"], "withdrawn")
        replay = await self.call(event, request, "wardrobe.manage", arguments, "remove-red")
        self.assertTrue(replay["replayed"])
        self.assertEqual([item.item_id for item in references.wardrobe_material(self.context)["items"]], [blue])
        withdrawn, = references.list_items(self.context, state=ReferenceState.WITHDRAWN, allow_disabled=True)
        self.assertEqual((withdrawn.item_id, withdrawn.revision), (red, 2))

    async def test_wear_overrides_a_daily_choice_on_the_local_day_without_generating_a_photo(self):
        self.enable_daily_outfit()
        self.clock.advance(timedelta(hours=18))  # 02:00 on the 22nd in Asia/Shanghai
        references = self.app.references
        self.register("通勤装")
        references.prepare_daily_outfit(self.context, local_date="2026-09-22")
        home = self.register("居家服", description="棉质短袖套装")
        event = self.event(text="今天换居家服吧")
        _, request = await self.bind(event)
        worn = await self.call(event, request, "wardrobe.manage", {"action": "wear", "item_id": home})
        self.assertEqual(worn["effect"], "committed", worn)
        self.assertEqual(worn["payload"]["local_date"], "2026-09-22")
        self.assertEqual(worn["payload"]["description"], "棉质短袖套装")
        listed = await self.call(event, request, "wardrobe.manage", {"action": "list"}, "outfit-check")
        self.assertTrue(listed["payload"]["wear_enabled"])
        self.assertEqual(listed["payload"]["today_item_id"], home)
        selected = references.prepare_daily_outfit(self.context, local_date="2026-09-22")
        self.assertEqual(selected.item_id, home)
        material = references.prompt_material(self.context, local_date="2026-09-22")
        self.assertEqual(material["daily_outfit"]["name"], "居家服")
        self.assertEqual(material["references"], ())

    async def test_halloween_garment_is_stored_and_manually_wearable_outside_october(self):
        self.enable_daily_outfit()
        event = self.event(text="万圣节魔女裙放进衣柜，今天先试穿")
        _, request = await self.bind(event)
        added = await self.call(event, request, "wardrobe.manage",
                                {"action": "add", "name": "魔女裙", "tags": ["halloween_costume"]}, "witch")
        item_id = added["payload"]["item_id"]
        references = self.app.references
        self.assertIsNone(references.prepare_daily_outfit(self.context, local_date="2026-09-21"))
        listed = await self.call(event, request, "wardrobe.manage", {"action": "list"})
        self.assertFalse(listed["payload"]["items"][0]["eligible_today"])
        worn = await self.call(event, request, "wardrobe.manage", {"action": "wear", "item_id": item_id}, "try")
        self.assertEqual(worn["effect"], "committed", worn)
        for day in ("2026-09-21", "2026-10-31"):
            self.assertEqual(references.prepare_daily_outfit(self.context, local_date=day).item_id, item_id)
        self.assertIsNone(references.prepare_daily_outfit(self.context, local_date="2026-12-11"))

    async def test_wear_needs_the_same_switches_as_the_private_command(self):
        item_id = self.register("居家服")
        event = self.event(text="今天换上居家服")
        _, request = await self.bind(event)
        result = await self.call(event, request, "wardrobe.manage", {"action": "wear", "item_id": item_id})
        self.assertEqual(result.get("code"), "photo_reference_disabled", result)
        inventory = ReferenceMaterialManagement(self.app).inventory(self.context.actor, self.context, at=self.clock.now())
        self.assertIsNone(inventory["daily_outfit"])

    async def test_list_still_reports_the_text_outfit_when_new_photo_selections_are_disabled(self):
        self.enable_daily_outfit()
        home = self.register("居家服")
        ReferenceMaterialManagement(self.app).select_daily_outfit(
            self.context.actor, self.context, home, at=self.clock.now())
        self.enable_daily_outfit(photos=False)
        event = self.event(text="今天穿的是什么？")
        _, request = await self.bind(event)
        listed = await self.call(event, request, "wardrobe.manage", {"action": "list"})
        self.assertFalse(listed["payload"]["wear_enabled"])
        self.assertEqual(listed["payload"]["today_item_id"], home)
        self.assertIn("居家服", await self.proactive_prompt("窗边自拍"))

    async def test_delayed_wear_overrides_rotation_after_the_request(self):
        self.enable_daily_outfit()
        home = self.register("居家服")
        event = self.event(text="今天穿外套")
        _, request = await self.bind(event)
        self.clock.advance(timedelta(minutes=1))
        references = self.app.references
        rotated = references.prepare_daily_outfit(self.context, local_date="2026-09-21")
        self.assertEqual(rotated.item_id, home)
        jacket = self.register("外套")
        worn = await self.call(event, request, "wardrobe.manage", {"action": "wear", "item_id": jacket})
        self.assertEqual(worn["effect"], "committed", worn)
        selected = references.prepare_daily_outfit(self.context, local_date="2026-09-21")
        self.assertEqual(selected.item_id, jacket)

    async def test_delayed_wear_does_not_overwrite_a_newer_dashboard_choice(self):
        self.enable_daily_outfit()
        jacket = self.register("外套")
        home = self.register("居家服")
        event = self.event(text="今天穿外套")
        _, request = await self.bind(event)
        self.clock.advance(timedelta(minutes=1))
        manager = ReferenceMaterialManagement(self.app)
        manager.select_daily_outfit(self.context.actor, self.context, home, at=self.clock.now())
        stale = await self.call(event, request, "wardrobe.manage", {"action": "wear", "item_id": jacket})
        self.assertEqual(stale.get("code"), "wardrobe_choice_stale", stale)
        daily = manager.inventory(self.context.actor, self.context, at=self.clock.now())["daily_outfit"]
        self.assertEqual(daily["item_id"], home)

    async def test_changing_while_a_selfie_is_prepared_stops_the_stale_image_before_dispatch(self):
        self.enable_daily_outfit()
        manager = ReferenceMaterialManagement(self.app)
        initial = self.register("外套")
        home = self.register("居家服")
        manager.select_daily_outfit(self.context.actor, self.context, initial, at=self.clock.now())

        def change():
            manager.select_daily_outfit(self.context.actor, self.context, home, at=self.clock.now())

        await self.proactive_prompt("坐在窗边自拍", before_dispatch=change)
        self.assertIn("居家服", await self.proactive_prompt("坐在窗边自拍"))

    async def test_first_selection_during_a_selfie_also_stops_the_outdated_prompt(self):
        self.enable_daily_outfit()

        def choose_first_outfit():
            home = self.register("居家服")
            ReferenceMaterialManagement(self.app).select_daily_outfit(
                self.context.actor, self.context, home, at=self.clock.now())

        await self.proactive_prompt("坐在窗边自拍", before_dispatch=choose_first_outfit)
        self.assertIn("居家服", await self.proactive_prompt("坐在窗边自拍"))

    async def test_proactive_selfies_follow_changes_and_withdrawals_without_dressing_a_scene(self):
        self.enable_daily_outfit()
        now = self.clock.now()
        self.clock.advance(now.replace(month=12, day=11) - now)
        self.register("开衫")
        self.register("万圣节魔女")
        self.assertIn("开衫", await self.proactive_prompt("窗边自拍"))
        event = self.event(text="换上新居家服")
        _, request = await self.bind(event)
        added = await self.call(event, request, "wardrobe.manage",
                                {"action": "add", "name": "居家服", "description": "米色纯棉"}, "add")
        item_id = added["payload"]["item_id"]
        worn = await self.call(event, request, "wardrobe.manage", {"action": "wear", "item_id": item_id}, "wear")
        self.assertEqual(worn["payload"]["local_date"], "2026-12-11")

        await self.restart_host()
        prompt = await self.proactive_prompt("坐在扶手椅上自拍", mode=None)
        for expected in ("坐在扶手椅上自拍", "居家服", "米色纯棉"):
            self.assertIn(expected, prompt)
        self.assertNotIn("开衫", prompt)
        self.assertEqual(await self.proactive_prompt("窗边的书桌和茶几", mode="scene_only"), "窗边的书桌和茶几")
        event = self.event(identifier="remove-home", text="把居家服从衣柜移除")
        _, request = await self.bind(event)
        removed = await self.call(event, request, "wardrobe.manage", {"action": "remove", "item_id": item_id}, "remove")
        self.assertEqual(removed["effect"], "committed", removed)

        await self.restart_host()
        items = self.app.references.wardrobe_material(self.context)["items"]
        self.assertCountEqual([item.name for item in items], ["开衫", "万圣节魔女"])
        prompt = await self.proactive_prompt("沙发上自拍")
        self.assertIn("开衫", prompt)
        self.assertNotIn("万圣节魔女", prompt)
        self.assertNotIn("居家服", prompt)

    async def test_tag_based_selfie_keeps_loungewear_without_a_prompt_authoring_provider(self):
        self.enable_daily_outfit()
        self.register("居家服")
        # A valid scene can use the whole 1,500 character proactive prompt budget.
        scene = ("坐在窗边的扶手椅上自拍。" + "窗边有书桌，桌上有热茶。" * 150)[:1500]
        prompt = await self.proactive_prompt(scene, backend="tag")
        self.assertIn("loungewear", prompt)
        self.assertIn("selfie", prompt)
        self.assertTrue(prompt.isascii(), prompt)

    async def test_english_selfie_tags_keep_the_selected_chinese_garment_and_color(self):
        self.enable_daily_outfit()
        self.register("米色开衫")
        prompt = await self.proactive_prompt("1girl, selfie, window, indoors", backend="tag")
        self.assertIn("beige", prompt)
        self.assertIn("cardigan", prompt)
        self.assertIn("selfie", prompt)
        self.assertTrue(prompt.isascii(), prompt)

    async def test_optional_tag_author_cannot_omit_the_december_outfit_or_restore_halloween(self):
        self.enable_daily_outfit()
        now = self.clock.now()
        self.clock.advance(now.replace(month=12, day=11) - now)
        self.register("米色开衫")
        for tags in ("1girl, solo, selfie, halloween costume, witch hat, window",
                     "1girl, solo, selfie, indoors, window, warm lighting"):
            with self.subTest(tags=tags):
                author = NS(generate=AsyncMock(return_value=NS(status="generated", draft=NS(text=tags))))
                router = NS(profiles={"image.prompt_authoring": {}},
                            selected_route=lambda *a, **kw: ("test", "", [author]))
                with patch.object(self.app, "router", router):
                    prompt = await self.proactive_prompt("窗边自拍", backend="tag")
                author.generate.assert_awaited_once()
                self.assertNotIn("halloween", prompt)
                self.assertIn("beige", prompt)
                self.assertIn("cardigan", prompt)
                self.assertIn("selfie", prompt)


class GroupWardrobeTests(NativeOwnerCalls, GroupFixture, unittest.IsolatedAsyncioTestCase):
    async def test_group_member_cannot_use_the_same_roles_private_wardrobe_tool(self):
        self.app = await self.start_host()
        self.controller.authority.ensure_core_admin_tier(self.controller.settings.target("first"))
        context = self.controller.authority.context("first", "role-a")
        target = self.app.wardrobe_settings.target(context)
        enable_wardrobe(self.app.runtime, target, self.clock.now())
        _, private = await self.bind(self.event())
        _, group = await self.bind(self.group_event())
        self.assertIsNotNone(private.func_tool.get_tool(native_tool_name("wardrobe.manage")))
        self.assertIsNone(group.func_tool.get_tool(native_tool_name("wardrobe.manage")))

    async def test_image_access_does_not_grant_a_standard_contact_wardrobe_management(self):
        self.app = await self.start_host()
        authority = self.controller.authority
        context = authority.context("first", "role-a")
        target = self.app.wardrobe_settings.target(context)
        enable_wardrobe(self.app.runtime, target, self.clock.now())

        def grant(scope, action):
            identities = authority.identities
            identities.issue_grant(grant_id="wardrobe-test-" + action, subject=context.actor.subject, scope=scope,
                capability=action, tier=AuthorizationTier.STANDARD, valid_from=self.clock.now(),
                expected_revision=identities.revision)

        grant(target.authorization_scope, "configuration.read")
        grant(context.scope, "extension.tool.invoke")
        _, initial = await self.bind(self.event(identifier="image-access"))
        self.assertTrue(self.app.references.wardrobe_options(context)["prompt_enabled"])
        self.assertIsNone(initial.func_tool.get_tool(native_tool_name("wardrobe.manage")))


class LocalWardrobeToolTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    async def test_model_round_can_save_and_read_back_an_item_before_replying(self):
        target = ConfigTarget(SCOPE.installation_id, ConfigLayer.ROLE, ROLE, bot_id=SCOPE.bot_id)
        self.policy.set_tier(self.important.subject, AuthorizationTier.CORE,
                             expected_revision=self.policy.revision, observed_at=self.clock.now())
        enable_wardrobe(self.runtime, target, self.clock.now())

        async def model(envelope):
            if not envelope.tool_history:
                return requested(ToolCall("save", "wardrobe.manage", encode({"action": "add", "name": "居家服"})))
            if len(envelope.tool_history) == 1:
                return requested(ToolCall("check", "wardrobe.manage", encode({"action": "list"})))
            return answered("居家服放进衣柜了。")

        self.model_behavior = model
        host = await self.start()
        batch = host.receive(self.event(text="把居家服收进衣柜")).unwrap()
        self.advance(host.application)
        await self.done(host.application, batch)
        self.assertIn("wardrobe.manage", {tool.action for tool in self.called[0].tools})
        saved, listed = [json.loads(exchange.result_json) for exchange in self.called[-1].tool_history]
        self.assertEqual(saved["effect"], "committed", saved)
        self.assertEqual(listed["payload"]["items"][0]["name"], "居家服")
        self.assertEqual(len(self.sent), 1)
