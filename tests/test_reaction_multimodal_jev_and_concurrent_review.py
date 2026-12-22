"""Synthetic unit tests for 3-tier sticker review, multimodal SystemOne Jev, and concurrent top-2 review."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image as PILImage

from astrbot.core.message.components import Plain
from astrbot.core.message.message_event_result import MessageChain
from astrbot_host import astrbot_decision_compat, laya_client
from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_reaction_delivery import (
    _reaction_retrieval_timeout_seconds,
    observe_core_reaction_response,
    prepare_deferred_core_reaction_image,
)
from astrbot_host.laya_client import (
    LayaClientError,
    LayaDecisionClient,
    _SystemOneTransport,
    clear_multimodal_image_unsupported,
    is_multimodal_image_unsupported,
    mark_multimodal_image_unsupported,
    reset_multimodal_capability_cache,
)
from companion_v2.conversation.media.animation import (
    AnimationDescriptor,
    CapturedAnimation,
    FrameDescriptor,
    selected_indices,
)
from companion_v2.conversation.media.models import CapturedImage, ImageDescriptor
from companion_v2.expression.reaction_configuration import ReactionSettings
from companion_v2.expression.reactions import (
    ReactionLibrary,
    compose_multimodal_contact_sheet,
)
from companion_v2.storage.semantic import SemanticStore, VISION_REVIEW_ENGINES


def _make_png_bytes(width: int, height: int, rgb: tuple[int, int, int]) -> bytes:
    img = PILImage.new("RGB", (width, height), rgb)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_encoded_bytes(width: int, height: int, rgb: tuple[int, int, int], fmt: str) -> bytes:
    img = PILImage.new("RGB", (width, height), rgb)
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def _captured_encoded(width: int, height: int, rgb: tuple[int, int, int], fmt: str, mime_type: str, position: int = 0) -> CapturedImage:
    raw = _make_encoded_bytes(width, height, rgb, fmt)
    desc = ImageDescriptor(
        position=position,
        mime_type=mime_type,
        width=width,
        height=height,
        byte_count=len(raw),
        content_hash=hashlib.sha256(raw).hexdigest(),
    )
    return CapturedImage(desc, raw)


def _make_gif_bytes(colors: list[tuple[int, int, int]], size: tuple[int, int] = (128, 128)) -> bytes:
    frames = [PILImage.new("RGB", size, color) for color in colors]
    buf = io.BytesIO()
    frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:], duration=100, loop=0)
    return buf.getvalue()


def _captured_static(width: int, height: int, rgb: tuple[int, int, int], position: int = 0) -> CapturedImage:
    raw = _make_png_bytes(width, height, rgb)
    desc = ImageDescriptor(
        position=position,
        mime_type="image/png",
        width=width,
        height=height,
        byte_count=len(raw),
        content_hash=hashlib.sha256(raw).hexdigest(),
    )
    return CapturedImage(desc, raw)


def _captured_animation(colors: list[tuple[int, int, int]]) -> CapturedAnimation:
    gif_bytes = _make_gif_bytes(colors)
    chosen = selected_indices(len(colors))
    frame_caps = tuple(_captured_static(128, 128, colors[idx], position=pos) for pos, idx in enumerate(chosen))
    frame_descs = tuple(
        FrameDescriptor(index=idx, start_ms=idx * 100, duration_ms=100, image=cap.descriptor)
        for idx, cap in zip(chosen, frame_caps)
    )
    desc = AnimationDescriptor(
        position=0,
        mime_type="image/gif",
        width=128,
        height=128,
        byte_count=len(gif_bytes),
        content_hash=hashlib.sha256(gif_bytes).hexdigest(),
        frame_count=len(colors),
        duration_ms=len(colors) * 100,
        loop_count=0,
        default_image=False,
        frames=frame_descs,
    )
    return CapturedAnimation(desc, gif_bytes, frame_caps)


class SemanticVisionReviewEngineStoreTests(unittest.TestCase):
    def test_vision_review_engine_defaults_and_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SemanticStore(Path(tmp))
            try:
                settings = store.settings()
                self.assertEqual(settings["vision_review_engine"], "auto")
                rev = settings["revision"]
                for mode in VISION_REVIEW_ENGINES:
                    updated = store.configure({"vision_review_engine": mode}, rev)
                    self.assertEqual(updated["vision_review_engine"], mode)
                    rev = updated["revision"]
                for bad in ("unknown_engine", " auto ", "", 123, True):
                    with self.assertRaises(ValueError):
                        store.validate_changes({"vision_review_engine": bad})
            finally:
                store.close()


class ContactSheetTests(unittest.TestCase):
    def test_static_small_png_uses_fast_path(self):
        cap = _captured_static(480, 360, (240, 120, 60))
        uri, is_sheet = compose_multimodal_contact_sheet(cap)
        self.assertFalse(is_sheet)
        self.assertTrue(uri.startswith("data:image/png;base64,"))
        self.assertEqual(base64.b64decode(uri.split(",", 1)[1]), cap.content)

    def test_static_jpeg_and_webp_normalize_to_bounded_png(self):
        jpg_cap = _captured_encoded(370, 370, (210, 140, 80), "JPEG", "image/jpeg")
        uri_jpg, is_sheet_jpg = compose_multimodal_contact_sheet(jpg_cap)
        self.assertFalse(is_sheet_jpg)
        self.assertTrue(uri_jpg.startswith("data:image/png;base64,"))
        raw_jpg = base64.b64decode(uri_jpg.split(",", 1)[1])
        self.assertLessEqual(len(raw_jpg), 256 * 1024)
        with PILImage.open(io.BytesIO(raw_jpg)) as im:
            self.assertEqual(im.format, "PNG")
            self.assertLessEqual(max(im.size), 384)

        webp_cap = _captured_encoded(270, 270, (80, 160, 210), "WEBP", "image/webp")
        uri_webp, is_sheet_webp = compose_multimodal_contact_sheet(webp_cap)
        self.assertFalse(is_sheet_webp)
        self.assertTrue(uri_webp.startswith("data:image/png;base64,"))
        raw_webp = base64.b64decode(uri_webp.split(",", 1)[1])
        self.assertLessEqual(len(raw_webp), 256 * 1024)
        with PILImage.open(io.BytesIO(raw_webp)) as im:
            self.assertEqual(im.format, "PNG")
            self.assertLessEqual(max(im.size), 384)

    def test_static_oversized_png_resizes_and_bounds_bytes(self):
        cap = _captured_static(960, 720, (50, 150, 220))
        uri, is_sheet = compose_multimodal_contact_sheet(cap, max_side=384, max_bytes=256 * 1024)
        self.assertFalse(is_sheet)
        self.assertTrue(uri.startswith("data:image/png;base64,"))
        raw = base64.b64decode(uri.split(",", 1)[1])
        self.assertLessEqual(len(raw), 256 * 1024)
        with PILImage.open(io.BytesIO(raw)) as im:
            self.assertEqual(im.format, "PNG")
            self.assertLessEqual(max(im.size), 384)

    def test_high_entropy_jpeg_quantizes_and_shrinks_within_png_byte_cap(self):
        # Deterministic high-entropy noise image that would exceed 256KB as raw RGB PNG.
        noise = bytes((i * 131 + 17) % 256 for i in range(640 * 640 * 3))
        img = PILImage.frombytes("RGB", (640, 640), noise)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=92)
        raw_jpg = buf.getvalue()
        cap = CapturedImage(
            ImageDescriptor(0, "image/jpeg", 640, 640, len(raw_jpg), hashlib.sha256(raw_jpg).hexdigest()),
            raw_jpg,
        )
        uri, is_sheet = compose_multimodal_contact_sheet(cap, max_side=384, max_bytes=256 * 1024)
        self.assertFalse(is_sheet)
        self.assertTrue(uri.startswith("data:image/png;base64,"))
        raw_png = base64.b64decode(uri.split(",", 1)[1])
        self.assertLessEqual(len(raw_png), 256 * 1024)
        with PILImage.open(io.BytesIO(raw_png)) as im:
            self.assertEqual(im.format, "PNG")
            self.assertLessEqual(max(im.size), 384)

    def test_animated_gif_composes_2x2_png_contact_sheet_in_memory(self):
        cap = _captured_animation(
            [(230, 30, 30), (30, 220, 30), (30, 40, 230), (235, 215, 30), (200, 50, 200)]
        )
        uri, is_sheet = compose_multimodal_contact_sheet(cap, max_side=384, max_bytes=256 * 1024)
        self.assertTrue(is_sheet)
        self.assertTrue(uri.startswith("data:image/png;base64,"))
        raw = base64.b64decode(uri.split(",", 1)[1])
        self.assertLessEqual(len(raw), 256 * 1024)
        with PILImage.open(io.BytesIO(raw)) as im:
            self.assertEqual(im.format, "PNG")
            self.assertLessEqual(max(im.size), 384)
            rgb = im.convert("RGB")
            w, h = rgb.size
            # Top-left quadrant should be reddish; bottom-right should be magenta (last frame).
            tl = rgb.getpixel((w // 4, h // 4))
            br = rgb.getpixel((w * 3 // 4, h * 3 // 4))
            self.assertGreater(tl[0], 180)
            self.assertLess(tl[2], 80)
            self.assertGreater(br[0], 150)
            self.assertGreater(br[2], 150)


class SystemOneMultimodalTransportTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        reset_multimodal_capability_cache()

    def tearDown(self):
        reset_multimodal_capability_cache()

    def test_systemone_transport_payload_single_image_and_guard(self):
        transport = _SystemOneTransport("NeoHorse-Jev-4B")
        png_uri = "data:image/png;base64," + base64.b64encode(_make_png_bytes(32, 32, (200, 10, 10))).decode()
        q1 = {"fit": {"type": "noul", "instructions": "Is it suitable?"}}
        payload = transport.payload("state text", q1, images=[png_uri])
        self.assertEqual(payload["image"], png_uri)
        self.assertEqual(payload["model"], "NeoHorse-Jev-4B")

        q2 = {
            "fit": {"type": "noul", "instructions": "q1"},
            "tone": {"type": "noul", "instructions": "q2"},
        }
        with self.assertRaises(LayaClientError) as ctx:
            transport.payload("state text", q2, images=[png_uri])
        self.assertEqual(ctx.exception.code, "laya_contract_invalid")

    async def test_remote_systemone_422_unsupported_caches_negative_capability(self):
        png_uri = "data:image/png;base64," + base64.b64encode(_make_png_bytes(32, 32, (200, 10, 10))).decode()
        client = LayaDecisionClient(
            mode="remote",
            endpoint="https://example.invalid/v1/systemone",
            api_key="synthetic-key",
            model="NeoHorse-Jev-4B",
            mutate_breaker=False,
        )
        self.assertTrue(client.supports_multimodal_images)
        self.assertEqual(client.multimodal_image_capabilities["max_images"], 1)

        async def _fake_post_httpx(body, headers, timeout):
            parsed = json.loads(body.decode("utf-8"))
            self.assertEqual(parsed["image"], png_uri)
            raise LayaClientError("laya_http_error", "Laya HTTP 422：unsupported field image", http_status=422)

        with patch.object(client, "_post_httpx", side_effect=_fake_post_httpx):
            with self.assertRaises(LayaClientError) as ctx:
                await client.classify_questions(
                    "test state",
                    {"fit": {"type": "noul", "instructions": "fits?"}},
                    images=[png_uri],
                )
        self.assertEqual(ctx.exception.code, "laya_multimodal_unsupported")
        self.assertTrue(is_multimodal_image_unsupported(client._adaptive_cap_key()))
        self.assertFalse(client.supports_multimodal_images)

    async def test_generic_single_image_422_does_not_poison_cache_and_200_clears_negative_flag(self):
        png_uri = "data:image/png;base64," + base64.b64encode(_make_png_bytes(32, 32, (200, 10, 10))).decode()
        client = LayaDecisionClient(
            mode="remote",
            endpoint="https://example.invalid/v1/systemone",
            api_key="synthetic-key",
            model="NeoHorse-Jev-4B",
            mutate_breaker=False,
        )

        # 1. Generic JEV_INVALID_REQUEST 422 on one bad image must NOT poison the endpoint cache.
        async def _generic_422(body, headers, timeout):
            raise LayaClientError(
                "laya_http_error",
                'Laya HTTP 422：{"code":"JEV_INVALID_REQUEST","message":"JEV 请求参数不符合协议"}',
                http_status=422,
            )

        with patch.object(client, "_post_httpx", side_effect=_generic_422):
            with self.assertRaises(LayaClientError) as ctx:
                await client.classify_questions(
                    "test state",
                    {"fit": {"type": "noul", "instructions": "fits?"}},
                    images=[png_uri],
                )
        self.assertEqual(ctx.exception.code, "laya_http_error")
        self.assertFalse(is_multimodal_image_unsupported(client._adaptive_cap_key()))
        self.assertTrue(client.supports_multimodal_images)

        # 2. Multi-question image guard error must also NOT poison the endpoint cache.
        async def _single_q_422(body, headers, timeout):
            raise LayaClientError(
                "laya_http_error",
                'Laya HTTP 422：{"code":"JEV_INVALID_REQUEST","message":"图片请求只能包含一个问题"}',
                http_status=422,
            )

        with patch.object(client, "_post_httpx", side_effect=_single_q_422):
            with self.assertRaises(LayaClientError) as ctx2:
                await client.classify_questions(
                    "test state",
                    {"fit": {"type": "noul", "instructions": "fits?"}},
                    images=[png_uri],
                )
        self.assertEqual(ctx2.exception.code, "laya_http_error")
        self.assertFalse(is_multimodal_image_unsupported(client._adaptive_cap_key()))

        # 3. Successful HTTP 200 image response clears a stale negative cache entry.
        cap_key = client._adaptive_cap_key()
        mark_multimodal_image_unsupported(cap_key)
        self.assertTrue(is_multimodal_image_unsupported(cap_key))
        ok_body = json.dumps({"answers": {"fit": {"type": "noul", "noul": 0.85}}}).encode("utf-8")

        async def _ok_200(body, headers, timeout):
            return ok_body

        with patch.object(client, "_post_httpx", side_effect=_ok_200):
            await client._post("test state", {"fit": {"type": "noul", "instructions": "fits?"}}, images=[png_uri])
        self.assertFalse(is_multimodal_image_unsupported(cap_key))
        self.assertTrue(client.supports_multimodal_images)

        # Explicit helper sanity check
        mark_multimodal_image_unsupported(cap_key)
        clear_multimodal_image_unsupported(cap_key)
        self.assertFalse(is_multimodal_image_unsupported(cap_key))

    async def test_astrbot_native_image_provider_and_systemone_compat_bridge(self):
        png_uri = "data:image/png;base64," + base64.b64encode(_make_png_bytes(32, 32, (20, 40, 220))).decode()

        # 1. Native image-capable AstrBot DecisionProvider with supports_image_decisions=True
        seen_calls = []

        class _NativeProvider:
            id = "native-mm"
            model = "gemini-decision-2"
            provider_config = {"id": "native-mm", "model": "gemini-decision-2"}
            supports_image_decisions = True
            max_images_per_request = 4
            single_question_for_image = False

        class _DecisionSvc:
            async def ask(self, questions, state, *, provider_id=None, images=None):
                seen_calls.append((provider_id, state, images))
                return {"fit": SimpleNamespace(probability=0.84)}

        native_prov = _NativeProvider()
        ctx_obj = SimpleNamespace(
            decision=_DecisionSvc(),
            provider_manager=SimpleNamespace(
                decision_provider_insts=[native_prov],
                curr_decision_provider_inst=native_prov,
                curr_decision_provider_id="native-mm",
            ),
        )
        client = LayaDecisionClient(
            mode="astrbot",
            astrbot_context=ctx_obj,
            astrbot_provider_id="native-mm",
            mutate_breaker=False,
        )
        caps = client.multimodal_image_capabilities
        self.assertTrue(caps["supported"])
        self.assertFalse(caps["is_small_jev"])
        self.assertEqual(caps["max_images"], 4)
        res = await client.classify_questions(
            "check sticker",
            {"fit": {"type": "noul", "instructions": "fits?"}},
            images=[png_uri],
        )
        self.assertAlmostEqual(res["answers"]["fit"]["probability"], 0.84, places=4)
        self.assertEqual(seen_calls[0][2], [png_uri])

        # 2. Legacy SystemOneDecisionProvider bridged via ask_system_one_tolerant(..., image=...)
        class _LegacySystemOne:
            id = "sysone-legacy"
            model = "NeoHorse-Jev-4B"
            base_url = "https://example.invalid/v1/systemone"
            api_key = "synthetic-key"
            provider_config = {"id": "sysone-legacy", "type": "system_one_decision", "model": "NeoHorse-Jev-4B"}

        legacy_prov = _LegacySystemOne()
        legacy_ctx = SimpleNamespace(
            decision=SimpleNamespace(ask=lambda q, s, provider_id=None: None),
            provider_manager=SimpleNamespace(
                decision_provider_insts=[legacy_prov],
                curr_decision_provider_inst=legacy_prov,
                curr_decision_provider_id="sysone-legacy",
            ),
        )
        client2 = LayaDecisionClient(
            mode="astrbot",
            astrbot_context=legacy_ctx,
            astrbot_provider_id="sysone-legacy",
            mutate_breaker=False,
        )
        self.assertTrue(client2.supports_multimodal_images)
        self.assertTrue(client2.multimodal_image_capabilities["is_small_jev"])

        seen_tolerant = []

        async def _fake_tolerant(provider, questions, state, *, image=None, timeout_seconds=None, allow_partial=False):
            seen_tolerant.append((provider, image, state))
            return {"answers": {"fit": {"type": "noul", "noul": 0.92, "probability": 0.92, "value": True}}}

        with patch.object(laya_client, "ask_system_one_tolerant", side_effect=_fake_tolerant):
            res2 = await client2.classify_questions(
                "check sticker",
                {"fit": {"type": "noul", "instructions": "fits?"}},
                images=[png_uri],
            )
        self.assertAlmostEqual(res2["answers"]["fit"]["probability"], 0.92, places=4)
        self.assertEqual(seen_tolerant[0][1], png_uri)

        # Also verify compat builder + noul validator directly
        built = astrbot_decision_compat._build_system_one_payload(
            "NeoHorse-Jev-4B",
            "state",
            {"fit": {"type": "noul", "instructions": "fits?"}},
            image=png_uri,
        )
        self.assertEqual(built["image"], png_uri)
        parsed = astrbot_decision_compat.validate_system_one_answers(
            {"answers": {"fit": {"type": "noul", "noul": 0.87}}},
            {"fit": {"type": "noul", "instructions": "fits?"}},
        )
        self.assertAlmostEqual(parsed["answers"]["fit"]["probability"], 0.87, places=4)

    async def test_stock_astrbot_systemone_streaming_422_caches_negative_capability(self):
        png_uri = "data:image/png;base64," + base64.b64encode(_make_png_bytes(32, 32, (90, 90, 200))).decode()

        class _FakeStreamResponse:
            status_code = 422

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            async def aiter_bytes(self, chunk_size=1024):
                yield b'{"error":{"code":"UNSUPPORTED","message":"unsupported field image"}}'

        class _FakeHttpxClient:
            is_closed = False
            headers = {"Authorization": "Bearer synthetic-key"}

            def post(self, *args, **kwargs):
                raise AssertionError("should prefer streaming client")

            def stream(self, method, url, **kwargs):
                return _FakeStreamResponse()

        class _StockSystemOneProvider:
            id = "sysone-stock"
            model = "NeoHorse-Jev-4B"
            base_url = "https://example.invalid/v1/systemone"
            api_key = "synthetic-key"
            proxy = None
            timeout = 2.0
            total_timeout = 5.0
            client = _FakeHttpxClient()
            provider_config = {
                "id": "sysone-stock",
                "type": "system_one_decision",
                "api_base": "https://example.invalid/v1/systemone",
                "key": "synthetic-key",
                "model": "NeoHorse-Jev-4B",
            }

        prov = _StockSystemOneProvider()
        ctx_obj = SimpleNamespace(
            decision=SimpleNamespace(ask=lambda q, s, provider_id=None: None),
            provider_manager=SimpleNamespace(
                decision_provider_insts=[prov],
                curr_decision_provider_inst=prov,
                curr_decision_provider_id="sysone-stock",
            ),
        )
        client = LayaDecisionClient(
            mode="astrbot",
            astrbot_context=ctx_obj,
            astrbot_provider_id="sysone-stock",
            mutate_breaker=False,
        )
        self.assertTrue(client.supports_multimodal_images)
        with self.assertRaises(LayaClientError) as ctx:
            await client.classify_questions(
                "check sticker",
                {"fit": {"type": "noul", "instructions": "fits?"}},
                images=[png_uri],
            )
        self.assertEqual(ctx.exception.code, "laya_multimodal_unsupported")
        self.assertEqual(ctx.exception.http_status, 422)
        self.assertIn("unsupported field image", ctx.exception.reason)
        self.assertFalse(client.supports_multimodal_images)

    async def test_stock_astrbot_systemone_generic_422_keeps_capability_and_200_clears_cache(self):
        png_uri = "data:image/png;base64," + base64.b64encode(_make_png_bytes(32, 32, (60, 180, 90))).decode()
        responses = [
            (422, b'{"code":"JEV_INVALID_REQUEST","message":"JEV \xe8\xaf\xb7\xe6\xb1\x82\xe5\x8f\x82\xe6\x95\xb0\xe4\xb8\x8d\xe7\xac\xa6\xe5\x90\x88\xe5\x8d\x8f\xe8\xae\xae"}'),
            (200, b'{"answers":{"fit":{"type":"noul","noul":0.91}}}'),
        ]

        class _SeqStreamResponse:
            def __init__(self, status_code, payload):
                self.status_code = status_code
                self._payload = payload

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            async def aiter_bytes(self, chunk_size=1024):
                yield self._payload

        class _SeqClient:
            is_closed = False
            headers = {"Authorization": "Bearer synthetic-key"}

            def post(self, *args, **kwargs):
                raise AssertionError("should prefer streaming client")

            def stream(self, method, url, **kwargs):
                status, payload = responses.pop(0)
                return _SeqStreamResponse(status, payload)

        class _StockProvider:
            id = "sysone-seq"
            model = "NeoHorse-Jev-4B"
            base_url = "https://example.invalid/v1/systemone"
            api_key = "synthetic-key"
            proxy = None
            timeout = 2.0
            total_timeout = 5.0
            client = _SeqClient()
            provider_config = {
                "id": "sysone-seq",
                "type": "system_one_decision",
                "api_base": "https://example.invalid/v1/systemone",
                "key": "synthetic-key",
                "model": "NeoHorse-Jev-4B",
            }

        prov = _StockProvider()
        ctx_obj = SimpleNamespace(
            decision=SimpleNamespace(ask=lambda q, s, provider_id=None: None),
            provider_manager=SimpleNamespace(
                decision_provider_insts=[prov],
                curr_decision_provider_inst=prov,
                curr_decision_provider_id="sysone-seq",
            ),
        )
        client = LayaDecisionClient(
            mode="astrbot",
            astrbot_context=ctx_obj,
            astrbot_provider_id="sysone-seq",
            mutate_breaker=False,
        )
        # 1. Generic JEV_INVALID_REQUEST 422 does NOT poison endpoint capability cache
        with self.assertRaises(LayaClientError) as ctx:
            await client.classify_questions(
                "check sticker",
                {"fit": {"type": "noul", "instructions": "fits?"}},
                images=[png_uri],
            )
        self.assertEqual(ctx.exception.code, "laya_http_error")
        self.assertTrue(client.supports_multimodal_images)

        # 2. Stale negative flag is cleared by a successful 200 through _astrbot_ask
        cap_key = client._adaptive_cap_key()
        mark_multimodal_image_unsupported(cap_key)
        self.assertTrue(is_multimodal_image_unsupported(cap_key))
        # Bypass the pre-check directly via _astrbot_ask simulating an in-flight concurrent winner
        clear_multimodal_image_unsupported(cap_key)
        mark_multimodal_image_unsupported(cap_key)
        with patch.object(laya_client, "is_multimodal_image_unsupported", return_value=False):
            res = await client._astrbot_ask(
                "check sticker",
                {"fit": {"type": "noul", "instructions": "fits?"}},
                images=[png_uri],
            )
        self.assertAlmostEqual(res["answers"]["fit"]["probability"], 0.91, places=4)
        self.assertFalse(is_multimodal_image_unsupported(cap_key))


class _FakeReactionService:
    def __init__(self, store: SemanticStore, analyze_fn, search_items):
        self.store = store
        self.app = SimpleNamespace(
            messages=SimpleNamespace(runtime=None),
            now=lambda: SimpleNamespace(timestamp=lambda: 1700000000.0),
            laya_decision_resolver=None,
        )
        self.gateway = SimpleNamespace(port=SimpleNamespace(analyze=analyze_fn, binding=lambda *a: "bind"))
        self._search_items = search_items
        self.search = SimpleNamespace(search=self._search)
        self.reaction_preferences = SimpleNamespace(scores=lambda ctx: {})
        self.circuit_open = False

    async def _search(self, *args, **kwargs):
        return {"items": list(self._search_items)}

    def ensure_reaction_catalog(self, context):
        return "owner-role"

    def reaction_settings(self, context):
        return ReactionSettings.from_values(
            {"vision_verify_mode": "always", "candidate_limit": 3, "low_latency_enabled": False}
        ), 1

    def schedule_reaction_backfill(self, context, settings):
        return None

    def provider_circuit_open(self, scope_name, key):
        return self.circuit_open

    def record_provider_success(self, *args, **kwargs):
        return None

    def record_provider_failure(self, *args, **kwargs):
        return None


class _FakeLayaService:
    def __init__(self, caps: dict, responder):
        self.multimodal_image_capabilities = dict(caps)
        self.supports_multimodal_images = bool(caps.get("supported"))
        self._responder = responder
        self.calls = []

    async def classify_questions(self, state, questions, *, images=None, timeout_seconds=None, logical_source=None, lane=None):
        self.calls.append({"state": state, "questions": questions, "images": images, "source": logical_source})
        return await self._responder(state, questions, images)


class ThreeTierAndConcurrentReviewTests(unittest.IsolatedAsyncioTestCase):
    def _build_lib(self, tmp: str, items_spec: list[tuple[str, dict, tuple[int, int, int]]], analyze_fn):
        store = SemanticStore(Path(tmp))
        search_items = []
        service = _FakeReactionService(store, analyze_fn, search_items)
        lib = ReactionLibrary(service)
        created_ids = {}
        for idx, (alias, payload, rgb) in enumerate(items_spec):
            cap = _captured_static(64, 64, rgb, position=0)
            saved = lib.import_image("owner-role", cap, payload, enabled=True)
            created_ids[alias] = saved["id"]
            search_items.append({
                "id": saved["id"],
                "revision": saved["revision"],
                "score": 0.9 - idx * 0.05,
                "similarity": 0.65 - idx * 0.02,
                "basis": "embedding",
            })
        return store, service, lib, created_ids

    async def test_auto_mode_4b_jev_accept_reject_escalate_and_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            vlm_calls = []

            async def _analyze(provider_id, prompt, urls, **kwargs):
                vlm_calls.append(provider_id)
                return {"fit": True, "reason": "vlm confirmed"}

            store, service, lib, ids = self._build_lib(
                tmp,
                [("s1", {"name": "smile", "description": "warm smile", "intents": "warm greeting"}, (250, 220, 80))],
                _analyze,
            )
            try:
                rev = store.settings()["revision"]
                store.configure(
                    {"vision_review_engine": "auto", "vision_review_provider": "vlm-asp"},
                    rev,
                )
                item = store.get("owner-role", "reaction", ids["s1"])
                settings = ReactionSettings.from_values({"vision_verify_mode": "always", "candidate_limit": 3})
                cand = {"id": ids["s1"], "basis": "embedding", "similarity": 0.62}

                # 1. High-confidence accept (0.88 >= 0.72) -> zero VLM calls
                laya_hi = _FakeLayaService(
                    {"supported": True, "max_images": 1, "is_small_jev": True},
                    lambda s, q, imgs: asyncio.sleep(0, result={"status": "ok", "answers": {"fit": {"noul": 0.88}}}),
                )
                res_hi = await lib._review("ctx", settings, cand, item, "warm reply", laya_service=laya_hi)
                self.assertEqual(res_hi["state"], "passed")
                self.assertEqual(res_hi["engine"], "decision_multimodal")
                self.assertEqual(len(vlm_calls), 0)

                # 2. High-confidence reject (0.18 <= 0.35) -> zero VLM calls
                laya_lo = _FakeLayaService(
                    {"supported": True, "max_images": 1, "is_small_jev": True},
                    lambda s, q, imgs: asyncio.sleep(0, result={"status": "ok", "answers": {"fit": {"noul": 0.18}}}),
                )
                res_lo = await lib._review("ctx", settings, cand, item, "warm reply", laya_service=laya_lo)
                self.assertEqual(res_lo["state"], "rejected")
                self.assertEqual(res_lo["engine"], "decision_multimodal")
                self.assertEqual(len(vlm_calls), 0)

                # 3. Uncertain middle band (0.52) -> escalates to Tier-2 VLM
                laya_mid = _FakeLayaService(
                    {"supported": True, "max_images": 1, "is_small_jev": True},
                    lambda s, q, imgs: asyncio.sleep(0, result={"status": "ok", "answers": {"fit": {"noul": 0.52}}}),
                )
                res_mid = await lib._review("ctx", settings, cand, item, "warm reply", laya_service=laya_mid)
                self.assertEqual(res_mid["state"], "passed")
                self.assertEqual(res_mid["engine"], "vlm")
                self.assertEqual(res_mid["escalated_from"], "decision_multimodal")
                self.assertEqual(vlm_calls, ["vlm-asp"])

                # 4. Unsupported endpoint -> transparently falls back to Tier-2 VLM
                laya_unsup = _FakeLayaService(
                    {"supported": True, "max_images": 1, "is_small_jev": True},
                    lambda s, q, imgs: asyncio.sleep(0, result={"status": "skipped", "reason": "laya_multimodal_unsupported"}),
                )
                res_fb = await lib._review("ctx", settings, cand, item, "warm reply", laya_service=laya_unsup)
                self.assertEqual(res_fb["state"], "passed")
                self.assertEqual(res_fb["engine"], "vlm")
                self.assertEqual(len(vlm_calls), 2)

                # 5. Frontier gemini_decision (is_small_jev=False) -> direct >= 0.55 threshold, zero VLM hop
                laya_frontier = _FakeLayaService(
                    {"supported": True, "max_images": 4, "is_small_jev": False},
                    lambda s, q, imgs: asyncio.sleep(0, result={"status": "ok", "answers": {"fit": {"noul": 0.58}}}),
                )
                res_fr = await lib._review("ctx", settings, cand, item, "warm reply", laya_service=laya_frontier)
                self.assertEqual(res_fr["state"], "passed")
                self.assertEqual(res_fr["code"], "frontier_decision_pass")
                self.assertEqual(len(vlm_calls), 2)
            finally:
                store.close()

    async def test_explicit_vlm_and_decision_text_and_decision_multimodal_modes(self):
        with tempfile.TemporaryDirectory() as tmp:
            vlm_calls = []

            async def _analyze(provider_id, prompt, urls, **kwargs):
                vlm_calls.append(provider_id)
                return {"fit": True, "reason": "ok"}

            store, service, lib, ids = self._build_lib(
                tmp,
                [
                    ("annotated", {"name": "cat", "description": "cute waving cat", "intents": "friendly hello"}, (200, 200, 200)),
                    ("bare", {"name": ""}, (100, 100, 100)),
                ],
                _analyze,
            )
            try:
                settings = ReactionSettings.from_values({"vision_verify_mode": "always", "candidate_limit": 3})
                cand = {"id": ids["annotated"], "basis": "embedding", "similarity": 0.6}
                item_ok = store.get("owner-role", "reaction", ids["annotated"])
                item_bare = store.get("owner-role", "reaction", ids["bare"])

                laya = _FakeLayaService(
                    {"supported": True, "max_images": 1, "is_small_jev": True},
                    lambda s, q, imgs: asyncio.sleep(0, result={"status": "ok", "answers": {"fit": {"noul": 0.52}}}),
                )

                # Explicit "vlm" ignores Laya completely
                rev = store.settings()["revision"]
                rev = store.configure({"vision_review_engine": "vlm"}, rev)["revision"]
                res_vlm = await lib._review("ctx", settings, cand, item_ok, "hi", laya_service=laya)
                self.assertEqual(res_vlm["engine"], "vlm")
                self.assertEqual(len(laya.calls), 0)
                self.assertEqual(len(vlm_calls), 1)

                # Explicit "decision_multimodal" does NOT escalate uncertain band to VLM
                rev = store.configure({"vision_review_engine": "decision_multimodal"}, rev)["revision"]
                res_mm = await lib._review("ctx", settings, cand, item_ok, "hi", laya_service=laya)
                self.assertEqual(res_mm["engine"], "decision_multimodal")
                self.assertEqual(res_mm["state"], "rejected")  # 0.52 < conservative 0.60
                self.assertEqual(len(vlm_calls), 1)

                # Explicit "decision_text": sends text-only (images=None) and safely rejects bare unanalyzed stickers
                rev = store.configure({"vision_review_engine": "decision_text"}, rev)["revision"]
                laya_text = _FakeLayaService(
                    {"supported": False, "max_images": 0, "is_small_jev": True},
                    lambda s, q, imgs: asyncio.sleep(0, result={"status": "ok", "answers": {"fit": {"noul": 0.74}}}),
                )
                res_txt = await lib._review("ctx", settings, cand, item_ok, "hi", laya_service=laya_text)
                self.assertEqual(res_txt["state"], "passed")
                self.assertEqual(res_txt["engine"], "decision_text")
                self.assertIsNone(laya_text.calls[0]["images"])

                res_bare = await lib._review("ctx", settings, cand, item_bare, "hi", laya_service=laya_text)
                self.assertEqual(res_bare["state"], "rejected")
                self.assertEqual(res_bare["code"], "decision_text_unanalyzed")
                self.assertEqual(len(laya_text.calls), 1)
            finally:
                store.close()

    async def test_concurrent_top2_review_preserves_rank_order_and_overlaps_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            inflight = 0
            max_inflight = 0
            seen_order = []

            async def _analyze(provider_id, prompt, urls, **kwargs):
                nonlocal inflight, max_inflight
                inflight += 1
                max_inflight = max(max_inflight, inflight)
                try:
                    # Candidate 1 is slower than Candidate 2, yet both pass -> rank 1 must still win!
                    delay = 0.08 if len(seen_order) == 0 else 0.02
                    seen_order.append(len(seen_order))
                    await asyncio.sleep(delay)
                    return {"fit": True, "reason": "fits"}
                finally:
                    inflight -= 1

            store, service, lib, ids = self._build_lib(
                tmp,
                [
                    ("c1", {"name": "first", "description": "first"}, (250, 10, 10)),
                    ("c2", {"name": "second", "description": "second"}, (10, 250, 10)),
                    ("c3", {"name": "third", "description": "third"}, (10, 10, 250)),
                ],
                _analyze,
            )
            try:
                rev = store.settings()["revision"]
                store.configure({"vision_review_engine": "vlm"}, rev)
                accepted, _ = await lib._select(
                    "ctx",
                    "friendly chat",
                    lambda item, ctx: True,
                    lambda ctx: None,
                    gate_checked=True,
                    use_softmax=False,
                )
                self.assertEqual(len(accepted), 1)
                self.assertEqual(accepted[0]["id"], ids["c1"])
                self.assertEqual(max_inflight, 2)
                self.assertEqual(len(seen_order), 2)  # c3 never needed review
            finally:
                store.close()

    async def test_concurrent_top2_falls_through_to_wave2_only_when_both_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls = []

            async def _analyze(provider_id, prompt, urls, **kwargs):
                idx = len(calls)
                calls.append(idx)
                await asyncio.sleep(0.01)
                return {"fit": idx == 2, "reason": "only third fits"}

            store, service, lib, ids = self._build_lib(
                tmp,
                [
                    ("c1", {"name": "first", "description": "first"}, (250, 10, 10)),
                    ("c2", {"name": "second", "description": "second"}, (10, 250, 10)),
                    ("c3", {"name": "third", "description": "third"}, (10, 10, 250)),
                ],
                _analyze,
            )
            try:
                rev = store.settings()["revision"]
                store.configure({"vision_review_engine": "vlm"}, rev)
                accepted, _ = await lib._select(
                    "ctx",
                    "friendly chat",
                    lambda item, ctx: True,
                    lambda ctx: None,
                    gate_checked=True,
                    use_softmax=False,
                )
                self.assertEqual(len(accepted), 1)
                self.assertEqual(accepted[0]["id"], ids["c3"])
                self.assertEqual(len(calls), 3)
            finally:
                store.close()


class EarlyPrefetchAndTailWaitTests(unittest.IsolatedAsyncioTestCase):
    def test_outer_timeout_reflects_concurrent_waves_and_decision_engine(self):
        vlm_budget = _reaction_retrieval_timeout_seconds(
            {"timeout_seconds": 8, "vision_review": True, "vision_review_engine": "vlm", "vision_review_timeout_seconds": 15}
        )
        decision_budget = _reaction_retrieval_timeout_seconds(
            {"timeout_seconds": 8, "vision_review": True, "vision_review_engine": "decision_multimodal", "vision_review_timeout_seconds": 15}
        )
        # VLM: preserves generous outer ceiling 16 + 15*3 + 5 = 66s
        self.assertEqual(vlm_budget, 66.0)
        # Decision: bounded by 2 concurrent waves * 6s = 16 + 6*2 + 5 = 33s
        self.assertEqual(decision_budget, 33.0)

    async def test_early_prefetch_and_post_tts_tail_wait_cap(self):
        started = asyncio.Event()

        async def _slow_retrieve(event, reaction, *, authorize, delivery_mode):
            started.set()
            await asyncio.sleep(0.5)
            return None

        semantic = SimpleNamespace(
            store=SimpleNamespace(settings=lambda: {"reactions_delivery_mode": "separate_after"}),
        )
        core = {
            "prepared": {"event_ref": "ev-1", "text": "hello", "voice_reply_policy": None},
            "_authorize_media_prefetch": lambda: asyncio.sleep(0),
            "_reaction_reply": {
                "semantic": semantic,
                "context": "ctx",
                "turn_id": "turn-1",
                "enabled": True,
                "capable": True,
                "reason": "eligible",
            },
        }
        event = SimpleNamespace(
            get_extra=lambda key, default=None: core if key == CORE_REPLY_CONTEXT_EXTRA else default,
            get_result=lambda: None,
        )
        response = SimpleNamespace(
            is_chunk=False,
            role="assistant",
            tools_call_name=(),
            completion_text='轻松聊两句 <pc_reaction_expression>{"intent":"开心微笑"}</pc_reaction_expression>',
            result_chain=MessageChain(chain=[Plain('轻松聊两句 <pc_reaction_expression>{"intent":"开心微笑"}</pc_reaction_expression>')]),
        )

        with patch("astrbot_host.core_reply_reaction_delivery._retrieve_core_reaction_image", side_effect=_slow_retrieve):
            observe_core_reaction_response(event, response)
            self.assertIn("prefetch_task", core["_reaction_reply"])
            await asyncio.wait_for(started.wait(), timeout=0.5)

            core["_reaction_reply"]["deferred_after_text"] = True
            t0 = asyncio.get_running_loop().time()
            chain = await prepare_deferred_core_reaction_image(
                event,
                authorize=lambda: asyncio.sleep(0),
                max_tail_wait_seconds=0.06,
            )
            elapsed = asyncio.get_running_loop().time() - t0
            self.assertIsNone(chain)
            self.assertLess(elapsed, 0.3)
            self.assertEqual(core["_reaction_reply"]["reason"], "reaction_tail_timeout")

    async def test_early_prefetch_cancels_when_subsequent_response_declines(self):
        cancelled = asyncio.Event()
        started = asyncio.Event()

        async def _blocking_retrieve(event, reaction, *, authorize, delivery_mode):
            started.set()
            try:
                await asyncio.sleep(5.0)
            except asyncio.CancelledError:
                cancelled.set()
                raise

        semantic = SimpleNamespace(
            store=SimpleNamespace(settings=lambda: {"reactions_delivery_mode": "separate_after"}),
        )
        core = {
            "prepared": {"event_ref": "ev-2", "text": "hello", "voice_reply_policy": None},
            "_authorize_media_prefetch": lambda: asyncio.sleep(0),
            "_reaction_reply": {
                "semantic": semantic,
                "context": "ctx",
                "turn_id": "turn-2",
                "enabled": True,
                "capable": True,
                "reason": "eligible",
            },
        }
        event = SimpleNamespace(
            get_extra=lambda key, default=None: core if key == CORE_REPLY_CONTEXT_EXTRA else default,
            get_result=lambda: None,
        )
        first_resp = SimpleNamespace(
            is_chunk=False,
            role="assistant",
            tools_call_name=(),
            completion_text='先聊着 <pc_reaction_expression>{"intent":"挥手"}</pc_reaction_expression>',
            result_chain=MessageChain(chain=[Plain('先聊着 <pc_reaction_expression>{"intent":"挥手"}</pc_reaction_expression>')]),
        )
        decline_resp = SimpleNamespace(
            is_chunk=False,
            role="assistant",
            tools_call_name=(),
            completion_text='还是先说正事 <pc_reaction_expression>{"intent":""}</pc_reaction_expression>',
            result_chain=MessageChain(chain=[Plain('还是先说正事 <pc_reaction_expression>{"intent":""}</pc_reaction_expression>')]),
        )

        with patch("astrbot_host.core_reply_reaction_delivery._retrieve_core_reaction_image", side_effect=_blocking_retrieve):
            observe_core_reaction_response(event, first_resp)
            await asyncio.wait_for(started.wait(), timeout=0.5)
            observe_core_reaction_response(event, decline_resp)
            await asyncio.wait_for(cancelled.wait(), timeout=0.5)
            self.assertNotIn("prefetch_task", core["_reaction_reply"])
            self.assertEqual(core["_reaction_reply"]["reason"], "model_declined")


if __name__ == "__main__":
    unittest.main()
