"""Tests for unified vision provider resolution via LiveProviderCatalog and provider_supports_modality."""

from __future__ import annotations

import asyncio
import io
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock

from PIL import Image

from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
from astrbot_host.native_extensions.game.activity_methods import GameActivityMethods
from astrbot_host.native_extensions.reality import reality_touch_camera
from astrbot_host.native_extensions.reality.reality_touch_camera import RealityTouchCameraMixin
from astrbot_host.native_extensions.together.model_methods import TogetherModelMethods
from astrbot_host.native_extensions.together.rooms_methods import TogetherRoomsMethods
from astrbot_host.qzone_transport import make_host_qzone_vision_resolver
from astrbot_host.semantic_models import NativeSemanticModels
from astrbot_host.video.core_understanding import select_native_video_routes
from companion_v2.conversation.media.review import sanitize_review_provider
from companion_v2.conversation.media.review_service import (
    GroupImageReviewService,
    _WARNED_INVALID_REVIEW_PROVIDERS,
)
from companion_v2.qzone import media as qzone_media


def _prov(pid: str, *, modalities=None, text='{"ok":true}'):
    cfg = {"id": pid, "type": "openai_chat_completion", "model": f"m-{pid}"}
    if modalities is not None:
        cfg["modalities"] = modalities
    return NS(
        provider_config=cfg,
        meta=lambda: NS(id=pid, name=pid),
        get_model=lambda: f"m-{pid}",
        text_chat=AsyncMock(return_value=NS(completion_text=text)),
    )


def _tiny_jpeg_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), color=(120, 180, 200)).save(buf, format="JPEG")
    return buf.getvalue()


class SevenVisionSilosTests(unittest.IsolatedAsyncioTestCase):
    async def test_silo1_semantic_models_empty_modalities_and_dynamic_default(self):
        forbidden = Mock(side_effect=AssertionError("must not call get_provider_by_id"))
        prov_b = _prov("model-b", modalities=[], text='{"suitable":true}')
        prov_c = _prov("model-c", modalities=None, text='{"suitable":true}')
        current_default = ["model-b"]
        ctx = NS(get_all_providers=lambda: [prov_b, prov_c], get_provider_by_id=forbidden)
        models = NativeSemanticModels(ctx, default_analysis=lambda: current_default[0])

        # Empty modalities=[] must be accepted as image-capable (no fallback to deleted A!).
        res = await models.analyze("model-b", "inspect sticker", ("data:image/png;base64,AA==",))
        self.assertEqual(res, {"suitable": True})
        prov_b.text_chat.assert_awaited_once()

        # Dynamic default_analysis reflects updated provider without restart.
        current_default[0] = "model-c"
        self.assertEqual(models.default_analysis, "model-c")
        res2 = await models.analyze("", "inspect sticker", ("data:image/png;base64,AA==",))
        self.assertEqual(res2, {"suitable": True})
        prov_c.text_chat.assert_awaited_once()
        forbidden.assert_not_called()

    async def test_silo2_reality_camera_has_zero_hardcoded_author_ids_and_uses_live_catalog(self):
        source = Path(reality_touch_camera.__file__).read_text(encoding="utf-8")
        for forbidden_id in (
            "deepseek/deepseek-v4-flash-vision-exp",
            "qhaigc/gemini-3-flash-preview",
            "google_gemini/gemini-3.7-flash",
            "_CAMERA_VISION_FALLBACK_IDS",
        ):
            self.assertNotIn(forbidden_id, source)
        self.assertEqual(RealityTouchCameraMixin.reality_touch_camera_vision_fallback_ids, ())

        completion = (
            '{"scene_description":"书桌","purpose_answer":"在学习","visible_evidence":["书本"],'
            '"uncertainty":"","answer_status":"answered","presence":"present","activity":"at_desk",'
            '"activity_detail":"读书","interruptibility":"medium","brightness":"normal",'
            '"food_visibility":"uncertain","visible_food":"","confidence":0.9}'
        )
        forbidden = Mock(side_effect=AssertionError("must not call get_provider_by_id"))
        live_vision = _prov("live-vision", modalities=[], text=completion)
        ctx = NS(get_all_providers=lambda: [live_vision], get_provider_by_id=forbidden)

        class Harness(RealityTouchCameraMixin):
            plugin_vision_provider_id = "deleted-old-vision"
            reality_touch_camera_analysis_timeout_seconds = 5
            context = ctx

            def _record_llm_usage(self, **_kwargs):
                return None

        obs = await Harness()._analyze_reality_touch_camera_frame(
            {"jpeg_bytes": b"frame", "brightness": "normal", "width": 640, "height": 480},
            "看看书桌",
        )
        self.assertTrue(obs["analyzed"])
        self.assertEqual(obs["activity"], "at_desk")
        live_vision.text_chat.assert_awaited_once()
        forbidden.assert_not_called()

    def test_silo3_image_review_sanitizes_astrbot_first_and_stale_providers(self):
        router = NS(provider_for=lambda pid: object() if pid == "live-vision" else None)
        self.assertEqual(sanitize_review_provider("astrbot_first", router), ("", "legacy_sentinel"))
        self.assertEqual(sanitize_review_provider("deleted-a", router), ("", "stale_provider"))
        self.assertEqual(sanitize_review_provider("live-vision", router), ("live-vision", None))
        self.assertEqual(sanitize_review_provider("", router), ("", None))

    async def test_silo3_review_service_dedupes_warning_and_falls_back_to_v2_slot(self):
        _WARNED_INVALID_REVIEW_PROVIDERS.clear()
        seen_wanted = []

        def open_session(_run, _req, *, independent_providers=()):
            seen_wanted.append(independent_providers)
            raise TimeoutError("stop after capturing sanitized providers")

        service = GroupImageReviewService(runtime=NS())
        service.gateway = NS(
            router=NS(provider_for=lambda pid: object() if pid == "live-vision" else None),
            open_session=open_session,
        )
        service.review = NS(
            row=lambda _tid: {"state": "pending", "review_json": '{"target":"group","revision":0}'},
            settings_for=lambda _ctx: {
                "group_nsfw_image_review_mode": "single",
                "group_nsfw_image_review_min_confidence": 0.7,
                "group_nsfw_image_review_sensitivity": "balanced",
                "group_nsfw_image_review_timeout_seconds": 5.0,
                "group_nsfw_image_review_custom_prompt": "",
            },
            providers=lambda _ctx: ("astrbot_first", ""),
        )
        service._request = lambda *_a, **_kw: object()
        service._record = lambda _run, _row, _settings, _mode, _rev, _ans, _provs, reason: {"reason": reason}
        service.pending["t1"] = {"context": NS()}
        service.pending["t2"] = {"context": NS()}

        with self.assertLogs("companion_v2.conversation.media.review_service", level="WARNING") as captured:
            await service.generate(NS(task=NS(task_id="t1"), validate=lambda: None))
            await service.generate(NS(task=NS(task_id="t2"), validate=lambda: None))
        # Both runs sanitized 'astrbot_first' -> '' (falls back to V2 conversation.image_review slot),
        # and warning was emitted only once (deduped).
        self.assertEqual(seen_wanted, [("",), ("",)])
        self.assertEqual(len([line for line in captured.output if "astrbot_first" in line]), 1)

    def test_silo4_integration_registry_uses_effective_router_resolution(self):
        registry = UnifiedCompanionExtensionAPI.__new__(UnifiedCompanionExtensionAPI)
        effective_calls = []
        app = NS(
            now=lambda: "now-ts",
            router=NS(
                resolve_effective_route=lambda ctx, kind, *, at=None: (
                    effective_calls.append((kind, at)) or {"provider": "live-b", "fallback": ""}
                )
            ),
            configuration=NS(read=Mock(side_effect=AssertionError("must not bypass router self-heal"))),
        )
        route = registry._task_model_route(app, NS(), "screen.interpretation")
        self.assertEqual(route, {"provider": "live-b", "fallback": ""})
        self.assertEqual(effective_calls, [("screen.interpretation", "now-ts")])

    def test_silo5_video_core_understanding_skips_stale_caption_and_fallback_without_core_warn(self):
        forbidden = Mock(side_effect=AssertionError("must not call get_provider_by_id"))
        live_openai = _prov("live-openai", modalities=["text", "image"])
        ctx = NS(
            get_all_providers=lambda: [live_openai],
            get_provider_by_id=forbidden,
            get_config=lambda **_kw: {
                "provider_settings": {"default_image_caption_provider_id": "deleted-caption"},
                "agent_runner": {"config": {"model": {"fallback_provider_ids": ["deleted-fb"]}}},
            },
        )
        event = NS(unified_msg_origin="qq:FriendMessage:1", get_extra=lambda _k: "deleted-selected")
        routes = select_native_video_routes(NS(router=None), ctx, None, event, None)
        self.assertTrue(any(item[0] is live_openai for item in routes))
        forbidden.assert_not_called()

    def test_silo6_together_and_game_route_via_live_catalog_with_graceful_fallback(self):
        forbidden = Mock(side_effect=AssertionError("must not call get_provider_by_id"))
        live_vision = _prov("live-vision", modalities=[])
        ctx = NS(
            get_all_providers=lambda: [live_vision],
            get_provider_by_id=forbidden,
            get_config=lambda: {"provider_settings": {"default_image_caption_provider_id": "deleted-caption"}},
            get_using_provider=lambda *_a: None,
        )

        class TogetherHarness(TogetherRoomsMethods, TogetherModelMethods):
            def __init__(self):
                self.context = ctx
                self.chat_provider_id = "deleted-chat"
                self.vision_provider_id = "deleted-vision"
                self._provider_warn_ids = set()

        t = TogetherHarness()
        room = NS(user_id="u1", session_id="s1", native_v2=NS(model_provider_id="deleted-room-model"))
        self.assertIs(t._room_vision_provider(room), live_vision)

        class GameHarness(GameActivityMethods):
            def __init__(self):
                self.context = ctx
                self.draw_guess_vision_provider_id = "deleted-draw-vision"

            def _game_image_capable(self, _p):
                return True

        g = GameHarness()
        self.assertIs(g._resolve_vision_provider(user_id="", session_id=""), live_vision)
        forbidden.assert_not_called()

    def test_silo7_qzone_media_prefers_host_live_catalog_and_keeps_standalone_fallback(self):
        forbidden = Mock(side_effect=AssertionError("must not call get_provider_by_id"))
        live_vision = _prov("live-vision", modalities=[], text="一只橘猫趴在窗台上晒太阳。")
        ctx = NS(get_all_providers=lambda: [live_vision], get_provider_by_id=forbidden)

        qzone_media.register_host_vision_resolver(make_host_qzone_vision_resolver(ctx))
        try:
            text = qzone_media.describe_image(_tiny_jpeg_bytes(), use_cache=False)
            self.assertEqual(text, "一只橘猫趴在窗台上晒太阳。")
            live_vision.text_chat.assert_awaited_once()
        finally:
            qzone_media.clear_host_vision_resolver()
        forbidden.assert_not_called()

    async def test_silo7_qzone_describe_image_async_runs_host_vision_on_caller_event_loop(self):
        caller_loop = asyncio.get_running_loop()
        observed_loops = []

        async def _loop_checked_chat(**_kwargs):
            observed_loops.append(asyncio.get_running_loop())
            return NS(completion_text="蓝天白云和一棵梧桐树。")

        live_vision = NS(
            provider_config={"id": "live-async-vision", "modalities": []},
            meta=lambda: NS(id="live-async-vision"),
            text_chat=_loop_checked_chat,
        )
        forbidden = Mock(side_effect=AssertionError("must not call get_provider_by_id"))
        ctx = NS(get_all_providers=lambda: [live_vision], get_provider_by_id=forbidden)

        qzone_media.register_host_vision_resolver(make_host_qzone_vision_resolver(ctx))
        try:
            text = await qzone_media.describe_image_async(_tiny_jpeg_bytes(), use_cache=False)
            self.assertEqual(text, "蓝天白云和一棵梧桐树。")
        finally:
            qzone_media.clear_host_vision_resolver()
        self.assertEqual(len(observed_loops), 1)
        self.assertIs(observed_loops[0], caller_loop)
        forbidden.assert_not_called()

    async def test_extension_route_consumers_iterate_multi_fallback_and_skip_non_vision_fb1(self):
        text_only_fb1 = _prov("fb1-text-only", modalities=["text"])
        vision_fb2 = _prov(
            "fb2-vision",
            modalities=["text", "image"],
            text='{"scene_description":"桌上有咖啡","purpose_answer":"看到咖啡","visible_evidence":["咖啡"],"uncertainty":"","answer_status":"answered","presence":"present","activity":"at_desk","activity_detail":"","interruptibility":"medium","brightness":"normal","food_visibility":"uncertain","visible_food":"","confidence":0.9}',
        )
        ctx = NS(get_all_providers=lambda: [text_only_fb1, vision_fb2], get_provider_by_id=Mock(side_effect=AssertionError))
        multi_route = {"provider": "deleted-primary", "fallback": "fb1-text-only", "fallbacks": ("fb1-text-only", "fb2-vision")}
        integration = NS(
            task_model_route=lambda _uid, _kind: multi_route,
            reality_model_route=lambda _uid, _kind: multi_route,
        )

        # 1. Game extension skips deleted primary + text-only fb1 and picks fb2-vision.
        class GameHarness(GameActivityMethods):
            def __init__(self):
                self.context = ctx
                self.controller = NS(integration=integration)
                self.draw_guess_vision_provider_id = ""

        self.assertIs(GameHarness()._task_vision_provider_for_user("u1"), vision_fb2)

        # 2. Together extension skips deleted primary + text-only fb1 and picks fb2-vision.
        class TogetherHarness(TogetherRoomsMethods, TogetherModelMethods):
            def __init__(self):
                self.context = ctx
                self.controller = NS(integration=integration)
                self._provider_warn_ids = set()

        self.assertIs(TogetherHarness()._task_route_provider("u1", "screen.interpretation"), vision_fb2)

        # 3. Reality camera skips deleted primary + text-only fb1 and calls fb2-vision.
        class CamHarness(RealityTouchCameraMixin):
            def __init__(self):
                self.context = ctx
                self.controller = NS(integration=integration)
                self.plugin_vision_provider_id = ""
                self.reality_touch_camera_vision_fallback_ids = ()

        cam = CamHarness()
        res = await cam._analyze_reality_touch_camera_frame(
            frame={"jpeg_bytes": _tiny_jpeg_bytes(), "width": 1, "height": 1, "brightness": "normal"},
            purpose="look",
            user_id="u1",
        )
        self.assertTrue(res.get("analyzed"))
        text_only_fb1.text_chat.assert_not_awaited()
        vision_fb2.text_chat.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
