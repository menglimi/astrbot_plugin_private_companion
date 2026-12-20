"""Unit and integration tests for multi-image layered visual budget.

Verifies:
1. 8-image consecutive group chat benchmark:
   - Visual input bytes and estimated vision tokens drop by 45%-65%.
   - Recent 3 images stay 640px HD with zero pixel/byte loss.
   - 4th-6th historical images downscale to 128px via existing `_maybe_downscale`.
   - 7th-8th older images degrade cleanly to text descriptions with 0 image/text duplication.
   - Evicted old images trigger strictly 0 lazy loads and 0 PIL encode calls.
2. Strict image/text mutual exclusion & lossless sliding-window restoration.
3. High-spec `layered_image_active_max_edge=1024` support.
4. Copy-on-write wire projection (`install_core_reply_wire_projection`) with zero
   persisted history mutation and zero `context.rebased(origin="plugin")`.
5. `_conf_schema.json`, `parse_layered_image_budget_policy`, and search catalog exposure.
"""

from __future__ import annotations

import base64
import copy
import io
import json
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from tests import astrbot_data_root  # noqa: F401 - Establish isolation before SDK import.

from astrbot.core.agent.message import ImageURLPart, Message, TextPart, dump_messages
from astrbot.core.astr_agent_runtime.history import ConversationHistoryObserver
from astrbot.core.provider.entities import LLMResponse, ProviderRequest
from PIL import Image as PILImage

from astrbot_host import core_reply_image_review_gate as review_gate
from astrbot_host import core_reply_media as media_mod
from astrbot_host.core_reply_media import (
    DEFAULT_LAYERED_IMAGE_ACTIVE_MAX_EDGE,
    DEFAULT_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE,
    DeferredImagePlaceholder,
    DeferredImageRegistry,
    LayeredImageBudgetPolicy,
    apply_layered_image_budget,
    deferred_image_scope,
    estimate_visual_tokens,
    parse_layered_image_budget_policy,
    strip_redundant_image_captions,
)
from astrbot_host.core_reply_tool_guard import mark_managed_turn
from astrbot_host.core_reply_wire_projection import (
    install_core_reply_wire_projection,
    project_wire_messages,
    restore_core_reply_wire_projection,
)
from astrbot_host.search_catalog import build_search_catalog

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_textured_jpeg(width: int, height: int, *, seed: int) -> bytes:
    """Create a deterministic, realistic textured RGB JPEG image."""
    buf = bytearray(width * height * 3)
    idx = 0
    for y in range(height):
        for x in range(width):
            buf[idx] = (x * 5 + y * 3 + seed * 37) % 256
            buf[idx + 1] = (x * 2 + y * 7 + seed * 61) % 256
            buf[idx + 2] = ((x ^ y) * 3 + seed * 89) % 256
            idx += 3
    img = PILImage.frombytes("RGB", (width, height), bytes(buf))
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=88)
    return out.getvalue()


def _decode_data_url_image(url: str) -> tuple[bytes, tuple[int, int]]:
    assert url.startswith("data:image/"), url[:64]
    _, b64 = url.split(",", 1)
    raw = base64.b64decode(b64)
    with PILImage.open(io.BytesIO(raw)) as img:
        return raw, img.size


def _message_text(msg: Message | dict) -> str:
    content = msg["content"] if isinstance(msg, dict) else msg.content
    if isinstance(content, str):
        return content
    return "\n".join(
        (p["text"] if isinstance(p, dict) else p.text)
        for p in (content or ())
        if (p.get("type") if isinstance(p, dict) else getattr(p, "type", None)) == "text"
    )


def _message_image_urls(msg: Message | dict) -> list[str]:
    content = msg["content"] if isinstance(msg, dict) else msg.content
    if not isinstance(content, list):
        return []
    urls: list[str] = []
    for part in content:
        ptype = part.get("type") if isinstance(part, dict) else getattr(part, "type", None)
        if ptype != "image_url":
            continue
        iu = part.get("image_url") if isinstance(part, dict) else getattr(part, "image_url", None)
        url = iu.get("url") if isinstance(iu, dict) else getattr(iu, "url", "")
        urls.append(str(url))
    return urls


class _FakeEvent:
    def __init__(self, umo: str = "qq:GroupMessage:g-layered"):
        self.unified_msg_origin = umo
        self._extra: dict = {}

    def get_extra(self, key, default=None):
        return self._extra.get(key, default)

    def set_extra(self, key, value):
        self._extra[key] = value


class _RecordingHistoryWriter:
    def __init__(self, initial_history: list[dict]):
        self.closed = False
        self.current = copy.deepcopy(initial_history)
        self.events: list[tuple[str, str]] = []

    def stage_history(self, history: list[dict], *, origin: str = "unknown") -> None:
        normalized = copy.deepcopy(history)
        if normalized == self.current:
            return
        if len(normalized) >= len(self.current) and normalized[: len(self.current)] == self.current:
            self.events.append(("context.appended", origin))
        else:
            self.events.append(("context.rebased", origin))
        self.current = normalized


class _FakeRunner430:
    def __init__(self, event, req, messages: list[Message] | list[dict]):
        self.req = req
        self.streaming = False
        self.run_context = NS(
            messages=messages,
            context=NS(
                event=event,
                _output_turn=NS(session=NS(_runner=self)),
            ),
        )
        self.wire_snapshots: list[list[Message] | list[dict]] = []
        self.last_payload: dict = {}

    async def _recorded_responses(self, payload, *, contexts, streaming, provider=None):
        self.last_payload = payload
        self.wire_snapshots.append(list(contexts))
        yield LLMResponse(role="assistant", completion_text="看到了")


class LayeredImageDecayBudgetTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        media_mod._LAYERED_ENCODE_CACHE.clear()

    def test_eight_image_group_chat_tiered_decay_mutual_exclusion_and_zero_evicted_pil(self):
        """Simulate 8 consecutive group images: 45%-65% byte & token reduction, 0 evicted PIL calls."""
        raw_images = [_make_textured_jpeg(640, 640, seed=i + 1) for i in range(8)]
        descriptions = [f"第{i + 1}张群友照片-场景{i + 1}" for i in range(8)]

        def build_chat(*, registry: DeferredImageRegistry, load_counts: list[int]) -> list[Message]:
            msgs: list[Message] = [Message(role="system", content="你是群聊成员。")]
            for i in range(8):
                def _loader(idx=i):
                    load_counts[idx] += 1
                    return raw_images[idx]

                uri = registry.register(
                    _loader,
                    image_id=f"grp-img-{i + 1}",
                    mime_type="image/jpeg",
                    description=descriptions[i],
                )
                msgs.append(
                    Message(
                        role="user",
                        content=[
                            TextPart(text=f"群友{i + 1}说：快看这个 [图片：{descriptions[i]}]"),
                            ImageURLPart(image_url=ImageURLPart.ImageURL(url=uri, id=f"grp-img-{i + 1}")),
                        ],
                    )
                )
                msgs.append(Message(role="assistant", content=f"收到第{i + 1}张"))
            return msgs

        # 1) Baseline pass (layered decay OFF): all 8 images stay 640px un-decayed.
        base_loads = [0] * 8
        with deferred_image_scope() as base_reg:
            base_messages = build_chat(registry=base_reg, load_counts=base_loads)
            base_out, base_stats = apply_layered_image_budget(
                base_messages,
                policy=LayeredImageBudgetPolicy(enabled=False),
                use_cache=False,
            )
        self.assertEqual(base_loads, [1] * 8)
        self.assertEqual(base_stats.total_images, 8)
        baseline_bytes = base_stats.output_image_bytes
        baseline_tokens = base_stats.estimated_tokens_after
        self.assertEqual(baseline_tokens, 8 * estimate_visual_tokens(640, 640))

        # 2) Layered decay pass (ON): track lazy loads AND actual `_maybe_downscale` calls.
        layered_loads = [0] * 8
        downscale_calls: list[tuple[int, int]] = []
        original_downscale = review_gate._maybe_downscale

        def spy_downscale(raw: bytes, max_dimension: int):
            # Identify which source image (0..7) triggered PIL downscale.
            matched_idx = next((idx for idx, blob in enumerate(raw_images) if blob == raw), -1)
            downscale_calls.append((matched_idx, max_dimension))
            return original_downscale(raw, max_dimension)

        with patch.object(review_gate, "_maybe_downscale", side_effect=spy_downscale):
            with deferred_image_scope() as layered_reg:
                layered_messages = build_chat(registry=layered_reg, load_counts=layered_loads)
                layered_out, stats = apply_layered_image_budget(
                    layered_messages,
                    policy=LayeredImageBudgetPolicy(enabled=True),
                    use_cache=False,
                )

        # Tier counts: 3 HD + 3 thumbnail + 2 evicted = 8 total.
        self.assertEqual(stats.total_images, 8)
        self.assertEqual(stats.hd_images, 3)
        self.assertEqual(stats.thumbnail_images, 3)
        self.assertEqual(stats.evicted_images, 2)
        self.assertEqual(stats.captions_stripped, 6)
        self.assertEqual(stats.captions_restored, 2)
        self.assertEqual(stats.evicted_pil_encode_calls, 0)
        self.assertEqual(stats.lazy_loads_skipped, 2)
        self.assertEqual(stats.lazy_loads_performed, 6)

        # Evicted oldest 2 images (indices 0 and 1): 0 lazy loads, 0 PIL calls!
        self.assertEqual(layered_loads[0], 0)
        self.assertEqual(layered_loads[1], 0)
        self.assertEqual(layered_loads[2:], [1, 1, 1, 1, 1, 1])
        evicted_pil = [item for item in downscale_calls if item[0] in (0, 1)]
        self.assertEqual(evicted_pil, [], f"Evicted images must never hit PIL: {evicted_pil}")
        # Only thumbnails (#3..#5, indices 2,3,4) actually re-encoded via PIL save!
        self.assertEqual(stats.pil_encode_calls, 3)

        # Inspect each user message (indices 1, 3, 5, 7, 9, 11, 13, 15 in layered_out).
        for img_idx in range(8):
            user_msg = layered_out[1 + img_idx * 2]
            urls = _message_image_urls(user_msg)
            txt = _message_text(user_msg)
            if img_idx in (0, 1):
                # 7th-8th oldest images: pure text description, 0 ImageURLParts!
                self.assertEqual(urls, [])
                self.assertIn(f"[图片：{descriptions[img_idx]}]", txt)
            elif img_idx in (2, 3, 4):
                # 4th-6th images: 128px thumbnail + redundant [图片：...] stripped (0 duplication)!
                self.assertEqual(len(urls), 1)
                raw_out, (w, h) = _decode_data_url_image(urls[0])
                self.assertLessEqual(max(w, h), DEFAULT_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE)
                self.assertEqual(max(w, h), 128)
                self.assertNotIn("[图片", txt)
                self.assertIn(f"群友{img_idx + 1}说：快看这个", txt)
            else:
                # Most recent 3 images (indices 5, 6, 7): 640px HD zero-loss + 0 duplication!
                self.assertEqual(len(urls), 1)
                raw_out, (w, h) = _decode_data_url_image(urls[0])
                self.assertEqual((w, h), (640, 640))
                self.assertEqual(raw_out, raw_images[img_idx], "Active HD 640px image must be zero-loss")
                self.assertNotIn("[图片", txt)
                self.assertIn(f"群友{img_idx + 1}说：快看这个", txt)

        # Hard quantitative gate: 45%-65% reduction in BOTH visual bytes and estimated tokens!
        byte_reduction = (baseline_bytes - stats.output_image_bytes) / baseline_bytes
        token_reduction = (baseline_tokens - stats.estimated_tokens_after) / baseline_tokens
        self.assertGreaterEqual(byte_reduction, 0.45, f"byte_reduction={byte_reduction:.4f}")
        self.assertLessEqual(byte_reduction, 0.65, f"byte_reduction={byte_reduction:.4f}")
        self.assertGreaterEqual(token_reduction, 0.45, f"token_reduction={token_reduction:.4f}")
        self.assertLessEqual(token_reduction, 0.65, f"token_reduction={token_reduction:.4f}")

        # Verify source messages were NEVER mutated (copy-on-write invariant).
        for img_idx in range(8):
            src_msg = layered_messages[1 + img_idx * 2]
            self.assertIn(f"[图片：{descriptions[img_idx]}]", _message_text(src_msg))
            self.assertEqual(len(_message_image_urls(src_msg)), 1)

    def test_sliding_window_losslessly_restores_caption_when_image_evicted(self):
        """Image #1 is stripped of [图片：...] while inside quota, then restored losslessly on Turn 7."""
        blobs = [_make_textured_jpeg(320, 320, seed=100 + i) for i in range(7)]
        with deferred_image_scope() as reg:
            history: list[Message] = []
            for i in range(6):
                uri = reg.register(blobs[i], image_id=f"s-{i}", description=f"窗台橘猫#{i + 1}")
                # Test BOTH inline caption (even indices) AND placeholder-only description (odd indices).
                text = f"看图{i + 1} [图片：窗台橘猫#{i + 1}]" if i % 2 == 0 else f"看图{i + 1}"
                history.append(
                    Message(
                        role="user",
                        content=[
                            TextPart(text=text),
                            ImageURLPart(image_url=ImageURLPart.ImageURL(url=uri, id=f"s-{i}")),
                        ],
                    )
                )

            # Turn 6: all 6 images fit in quota -> #1 (idx 0) has real image & caption stripped!
            turn6_out, stats6 = apply_layered_image_budget(history, use_cache=False)
            self.assertEqual(stats6.evicted_images, 0)
            self.assertEqual(len(_message_image_urls(turn6_out[0])), 1)
            self.assertNotIn("[图片", _message_text(turn6_out[0]))
            self.assertEqual(len(_message_image_urls(turn6_out[1])), 1)
            self.assertNotIn("[图片", _message_text(turn6_out[1]))

            # Turn 7: 7th image arrives -> idx 0 slides out -> inline caption losslessly restored!
            uri7 = reg.register(blobs[6], image_id="s-6", description="窗台橘猫#7")
            history.append(
                Message(
                    role="user",
                    content=[
                        TextPart(text="看图7 [图片：窗台橘猫#7]"),
                        ImageURLPart(image_url=ImageURLPart.ImageURL(url=uri7, id="s-6")),
                    ],
                )
            )
            turn7_out, stats7 = apply_layered_image_budget(history, use_cache=False)
            self.assertEqual(stats7.evicted_images, 1)
            self.assertEqual(_message_image_urls(turn7_out[0]), [])
            self.assertIn("[图片：窗台橘猫#1]", _message_text(turn7_out[0]))

            # Turn 8: 8th image arrives -> idx 1 (placeholder-only description) slides out -> restored!
            uri8 = reg.register(blobs[6], image_id="s-7", description="窗台橘猫#8")
            history.append(
                Message(
                    role="user",
                    content=[
                        TextPart(text="看图8"),
                        ImageURLPart(image_url=ImageURLPart.ImageURL(url=uri8, id="s-7")),
                    ],
                )
            )
            turn8_out, stats8 = apply_layered_image_budget(history, use_cache=False)
            self.assertEqual(stats8.evicted_images, 2)
            self.assertEqual(_message_image_urls(turn8_out[1]), [])
            self.assertIn("[图片：窗台橘猫#2]", _message_text(turn8_out[1]))

    def test_high_spec_1024px_active_tier_and_640px_cap_for_oversized_images(self):
        large = _make_textured_jpeg(1024, 768, seed=42)
        with deferred_image_scope() as reg:
            uri = reg.register(large, image_id="hi-1", description="高清风景")
            msgs = [Message(role="user", content=[ImageURLPart(image_url=ImageURLPart.ImageURL(url=uri, id="hi-1"))])]

            # Default 640px caps 1024x768 down to 640x480.
            out_640, _ = apply_layered_image_budget(
                msgs,
                policy=LayeredImageBudgetPolicy(enabled=True, active_max_edge=640),
                use_cache=False,
            )
            _, size_640 = _decode_data_url_image(_message_image_urls(out_640[0])[0])
            self.assertEqual(size_640, (640, 480))

            # High-spec 1024px preserves 1024x768 zero-loss!
            out_1024, _ = apply_layered_image_budget(
                msgs,
                policy=LayeredImageBudgetPolicy(enabled=True, active_max_edge=1024),
                use_cache=False,
            )
            raw_1024, size_1024 = _decode_data_url_image(_message_image_urls(out_1024[0])[0])
            self.assertEqual(size_1024, (1024, 768))
            self.assertEqual(raw_1024, large)

    def test_mixed_tier_single_message_and_pure_text_isolation(self):
        """A message with 2 images (1 evicted, 1 kept) keeps only the evicted caption; pure text stays untouched."""
        blobs = [_make_textured_jpeg(320, 320, seed=200 + i) for i in range(7)]
        msgs = [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "纯文字讨论一下 [图片：示例占位] 不要误删"},
                ],
            },
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "[图片：旧猫] 和 [图片：新狗]"},
                    DeferredImagePlaceholder(image_id="m0", source=blobs[0], description="旧猫"),
                    DeferredImagePlaceholder(image_id="m1", source=blobs[1], description="新狗"),
                ],
            },
            *[
                {
                    "role": "user",
                    "content": [
                        DeferredImagePlaceholder(image_id=f"m{i}", source=blobs[i], description=f"图{i}"),
                    ],
                }
                for i in range(2, 7)
            ],
        ]
        out, stats = apply_layered_image_budget(msgs, use_cache=False)
        self.assertEqual(stats.evicted_images, 1)
        # Pure text message was NOT stripped.
        self.assertIn("[图片：示例占位]", _message_text(out[0]))
        # Mixed message keeps [图片：旧猫] (evicted) and strips [图片：新狗] (kept as 128px thumbnail).
        mixed_text = _message_text(out[1])
        mixed_urls = _message_image_urls(out[1])
        self.assertIn("[图片：旧猫]", mixed_text)
        self.assertNotIn("[图片：新狗]", mixed_text)
        self.assertEqual(len(mixed_urls), 1)
        _, (w, h) = _decode_data_url_image(mixed_urls[0])
        self.assertEqual(max(w, h), 128)

    async def test_wire_projection_applies_layered_budget_copy_on_write_zero_rebased(self):
        """End-to-end wire projection applies layered decay without mutating persisted history."""
        blobs = [_make_textured_jpeg(640, 640, seed=300 + i) for i in range(8)]
        messages: list[Message] = [Message(role="system", content="系统提示")]
        for i in range(8):
            b64 = base64.b64encode(blobs[i]).decode("ascii")
            messages.append(
                Message(
                    role="user",
                    content=[
                        TextPart(text=f"消息{i + 1} [图片：内容{i + 1}]"),
                        ImageURLPart(image_url=ImageURLPart.ImageURL(url=f"data:image/jpeg;base64,{b64}", id=f"w-{i}")),
                    ],
                )
            )
            messages.append(Message(role="assistant", content=f"好{i + 1}"))

        event = _FakeEvent()
        mark_managed_turn(event, channel="group", event_ref="ev-layered-1")
        initial_contexts = dump_messages(messages[1:], include_temporary=True)
        req = ProviderRequest(prompt="继续聊", contexts=copy.deepcopy(initial_contexts))
        runner = _FakeRunner430(event, req, messages)

        initial_dump = dump_messages(messages, include_temporary=True)
        writer = _RecordingHistoryWriter(initial_contexts)
        observer = ConversationHistoryObserver(writer, request=req)
        observer("unknown")
        observer.runtime_context = runner.run_context

        installed = install_core_reply_wire_projection(
            event,
            runner.run_context,
            layered_image_budget=LayeredImageBudgetPolicy(enabled=True),
        )
        self.assertTrue(installed)
        try:
            async for _ in runner._recorded_responses({}, contexts=runner.run_context.messages, streaming=False):
                pass
            observer("plugin")
        finally:
            restore_core_reply_wire_projection(event, runner.run_context)

        # Persisted messages untouched -> ZERO context.rebased(origin="plugin")!
        self.assertEqual(dump_messages(runner.run_context.messages, include_temporary=True), initial_dump)
        self.assertEqual(writer.events, [])

        # Outbound wire snapshot applied 3 HD + 3 thumbnail + 2 text-only!
        self.assertEqual(len(runner.wire_snapshots), 1)
        wire = runner.wire_snapshots[0]
        self.assertEqual(_message_image_urls(wire[1]), [])
        self.assertIn("[图片：内容1]", _message_text(wire[1]))
        self.assertEqual(_message_image_urls(wire[3]), [])
        self.assertIn("[图片：内容2]", _message_text(wire[3]))
        for idx in (5, 7, 9):
            _, (w, h) = _decode_data_url_image(_message_image_urls(wire[idx])[0])
            self.assertEqual(max(w, h), 128)
            self.assertNotIn("[图片", _message_text(wire[idx]))
        for idx in (11, 13, 15):
            _, (w, h) = _decode_data_url_image(_message_image_urls(wire[idx])[0])
            self.assertEqual((w, h), (640, 640))
            self.assertNotIn("[图片", _message_text(wire[idx]))

        # When disabled via config, project_wire_messages leaves all 8 images untouched.
        unmodified, off_stats = project_wire_messages(
            messages,
            event=event,
            req=req,
            layered_image_budget={"media": {"layered_image_decay_enabled": False}},
        )
        self.assertEqual(off_stats.layered_images_decayed, 0)
        self.assertEqual(off_stats.layered_images_evicted, 0)
        self.assertEqual(len(_message_image_urls(unmodified[1])), 1)

    async def test_acp_matches_saved_user_on_replay_after_caption_and_image_projection(self):
        event = _FakeEvent()
        mark_managed_turn(event, channel="group", event_ref="ev-acp-images")
        parts = [
            TextPart(text="帮我看看 [图片：第一张] [图片：第二张] [图片：第三张]"),
            TextPart(text="仅本轮可见").mark_as_temp(),
        ]
        for i in range(3):
            raw = _make_textured_jpeg(800, 160, seed=i)
            url = "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii")
            parts.append(ImageURLPart(image_url=ImageURLPart.ImageURL(url=url, id=str(i))))
        user = Message(role="user", content=parts)
        saved = dump_messages([user])[0]
        original = dump_messages([user], include_temporary=True)
        runner = _FakeRunner430(event, ProviderRequest(prompt="帮我看看"), [user])
        runner.provider = NS(agy_persisted_user_version=1)
        policy = LayeredImageBudgetPolicy(active_image_limit=1, thumbnail_image_limit=1)
        self.assertTrue(install_core_reply_wire_projection(event, runner.run_context, layered_image_budget=policy))
        self.addCleanup(restore_core_reply_wire_projection, event, runner.run_context)

        payload = {"session_id": "stable"}
        async for _ in runner._recorded_responses(payload, contexts=runner.run_context.messages, streaming=False):
            pass
        projected = runner.wire_snapshots[-1][-1]
        self.assertIn("[图片：第一张]", _message_text(projected))
        self.assertNotIn("[图片：第二张]", _message_text(projected))
        self.assertIn("仅本轮可见", _message_text(projected))
        sizes = [max(_decode_data_url_image(url)[1]) for url in _message_image_urls(projected)]
        self.assertEqual(sizes, [128, 640])
        self.assertNotIn("agy_persisted_user", payload)
        self.assertEqual(dump_messages([user], include_temporary=True), original)
        expected = runner.last_payload["agy_persisted_user"]
        self.assertEqual(expected, saved)

        # Replay the actual saved user plus a newly appended assistant reply.
        runner.run_context.messages = [
            Message.model_validate(saved),
            Message(role="assistant", content="看到了"),
            Message(role="user", content="再讲讲"),
        ]
        async for _ in runner._recorded_responses(payload, contexts=runner.run_context.messages, streaming=True):
            pass
        self.assertEqual(dump_messages(runner.wire_snapshots[-1][:1]), [expected])
        self.assertEqual(runner.last_payload["agy_persisted_user"], {"role": "user", "content": "再讲讲"})

    async def test_acp_snapshot_only_for_the_actual_stable_first_attempt(self):
        event = _FakeEvent()
        mark_managed_turn(event, channel="private", event_ref="ev-acp-routing")
        user = {
            "role": "user",
            "content": [
                {"type": "text", "text": "看图"},
                {"type": "image_url", "image_url": {"url": "https://example.test/a.jpg"}},
                {"type": "text", "text": "临时提示", "_no_save": True},
            ],
        }
        messages = [user]
        runner = _FakeRunner430(event, ProviderRequest(prompt="看图"), messages)
        acp = NS(agy_persisted_user_version=1)
        runner.provider = acp
        self.assertTrue(install_core_reply_wire_projection(event, runner.run_context))
        self.addCleanup(restore_core_reply_wire_projection, event, runner.run_context)

        async def send(*, contexts=messages, provider=None, conversation_id="cid", **options):
            payload = {"conversation_id": conversation_id, **options}
            async for _ in runner._recorded_responses(payload, contexts=contexts, streaming=False, provider=provider):
                pass
            return runner.last_payload.get("agy_persisted_user")

        runner._attempt_provider = NS()
        self.assertIsNone(await send())
        snapshot = await send(provider=acp)
        self.assertEqual(snapshot["content"], user["content"][:2])
        snapshot["content"][1]["image_url"]["url"] = "changed"
        self.assertEqual(user["content"][1]["image_url"]["url"], "https://example.test/a.jpg")
        runner._attempt_provider = acp
        for provider in (NS(), NS(agy_persisted_user_version=True), NS(agy_persisted_user_version=2)):
            self.assertIsNone(await send(provider=provider))
        self.assertIsNone(await send(conversation_id=" "))
        self.assertIsNone(await send(prompt="额外提问"))
        self.assertIsNone(await send(tool_calls_result=[object()]))
        self.assertIsNone(await send(contexts=[user, {"role": "user", "content": "重新发起工具调用"}]))
        for tail in (
            {**user, "_turn_continuation": True},
            {**user, "_no_save": True},
            {"role": "user", "content": [user["content"][-1]]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t"}]},
            {"role": "assistant", "content": "主动消息"},
        ):
            messages[-1] = tail
            self.assertIsNone(await send())

    def test_conf_schema_policy_parsing_and_search_catalog_exposure(self):
        schema = json.loads((REPO_ROOT / "_conf_schema.json").read_text(encoding="utf-8-sig"))
        media_items = schema["media"]["items"]
        decay = media_items["layered_image_decay_enabled"]
        self.assertEqual(decay["description"], "多图分层清晰度衰减与图文互斥")
        self.assertEqual(decay["type"], "bool")
        self.assertIs(decay["default"], True)
        self.assertTrue(decay["hint"].strip())

        edge = media_items["layered_image_active_max_edge"]
        self.assertEqual(edge["type"], "int")
        self.assertEqual(edge["default"], DEFAULT_LAYERED_IMAGE_ACTIVE_MAX_EDGE)
        self.assertEqual(edge["max"], 1024)

        self.assertEqual(parse_layered_image_budget_policy(None), LayeredImageBudgetPolicy())
        self.assertFalse(
            parse_layered_image_budget_policy({"media": {"layered_image_decay_enabled": False}}).enabled
        )
        self.assertEqual(
            parse_layered_image_budget_policy({"media": {"layered_image_active_max_edge": 1024}}).active_max_edge,
            1024,
        )
        with self.assertRaises(ValueError):
            parse_layered_image_budget_policy({"media": {"layered_image_active_max_edge": 4096}}, strict=True)

        # Strip helper unit sanity.
        cleaned, count = strip_redundant_image_captions("看这个 [图片：橘猫] 还有 [图片: 蓝猫]", keep_indices=frozenset({0}))
        self.assertEqual(count, 1)
        self.assertIn("[图片：橘猫]", cleaned)
        self.assertNotIn("[图片: 蓝猫]", cleaned)

        catalog = build_search_catalog()
        by_path = {item["path"]: item for item in catalog["plugin_config"]}
        self.assertIn("media.layered_image_decay_enabled", by_path)
        self.assertEqual(by_path["media.layered_image_decay_enabled"]["label"], "多图分层清晰度衰减与图文互斥")
        self.assertEqual(by_path["media.layered_image_decay_enabled"]["location"]["tab"], "understanding")
        self.assertIn("media.layered_image_active_max_edge", by_path)

    def test_layered_image_budget_preserves_unpaired_inline_placeholders(self) -> None:
        msg = {
            "role": "user",
            "content": [
                {"type": "text", "text": "[图片：保留新图] [图片：已撤回旧图文字描述]"},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64,iVBORw0KGgo="}},
            ],
        }
        policy = LayeredImageBudgetPolicy(enabled=True, active_image_limit=3, thumbnail_image_limit=3)
        projected, stats = apply_layered_image_budget([msg], policy=policy)
        text_parts = [p["text"] for p in projected[0]["content"] if p.get("type") == "text"]
        combined = "\n".join(text_parts)
        self.assertNotIn("保留新图", combined)
        self.assertIn("已撤回旧图文字描述", combined)
        self.assertEqual(stats.captions_stripped, 1)


if __name__ == "__main__":
    unittest.main()
