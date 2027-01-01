"""Regression tests for QQ Zone duplicate image and event-summary deduplication."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest

from PIL import Image

from astrbot_host.qzone_life_publish import QzoneLifePublisher
from companion_v2.execution.models import TaskError
from companion_v2.qzone import hybrid_gate, images as qzone_images, life_publish, policy
from companion_v2.qzone.images import PublishImage, list_album_candidates


UTC = timezone.utc


def _png_bytes(color: tuple[int, int, int], size: tuple[int, int] = (24, 24)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


class _DummyDescriptor:
    def __init__(self, *, content_hash: str, width: int = 24, height: int = 24, mime_type: str = "image/png"):
        self.content_hash = content_hash
        self.width = width
        self.height = height
        self.mime_type = mime_type


class _DummyAlbumItem:
    def __init__(self, image_id: str, content_hash: str, created_at: str, *, action: str = "image.generate", source_id: str = ""):
        self.image_id = image_id
        self.created_at = created_at
        self.action = action
        self.source_id = source_id
        self.descriptor = _DummyDescriptor(content_hash=content_hash)


class _PagedGeneratedImages:
    def __init__(self, pages: list[list[_DummyAlbumItem]]):
        self._pages = pages
        self.calls: list[tuple[int, object]] = []

    def album_page(self, context, at, *, limit=12, cursor=None):
        self.calls.append((limit, cursor))
        idx = 0 if cursor is None else int(cursor)
        items = self._pages[idx] if idx < len(self._pages) else []
        next_cursor = str(idx + 1) if idx + 1 < len(self._pages) else None
        return {"items": items, "next_cursor": next_cursor}

    def album_prompt_excerpt(self, context, at, image_id):
        return f"excerpt:{image_id}"


class TestQzoneImageAndEventDedup(unittest.TestCase):
    def test_runtime_state_restore_backward_compatible_and_bounded(self):
        legacy = {
            "publish_day": "2026-12-31",
            "publish_count": 1,
            "recent_publish_texts": ["短句一"],
            "recent_publish_media": ["mk-1"],
        }
        restored = policy.QzoneRuntimeState.restore(legacy)
        self.assertEqual(restored.recent_publish_image_hashes, ())
        self.assertEqual(restored.recent_publish_image_ids, ())
        self.assertEqual(restored.recent_publish_events, ())

        at = datetime(2027, 1, 1, 2, 0, tzinfo=UTC)
        state = restored
        for idx in range(40):
            state = policy.note_publish(
                state,
                text=f"动态{idx}",
                at=at + timedelta(minutes=idx),
                day="2027-01-01",
                media_key=f"mk-{idx}",
                image_hashes=(f"hash-{idx}",),
                image_ids=(f"img-{idx}",),
                event_summary=f"事件概要 {idx}",
            )
        self.assertEqual(len(state.recent_publish_image_hashes), policy.RECENT_PUBLISH_IMAGE_HASHES)
        self.assertEqual(state.recent_publish_image_hashes[-1], "hash-39")
        self.assertEqual(len(state.recent_publish_image_ids), policy.RECENT_PUBLISH_IMAGE_IDS)
        self.assertEqual(state.recent_publish_image_ids[-1], "img-39")
        self.assertEqual(len(state.recent_publish_events), policy.RECENT_PUBLISH_EVENTS)
        self.assertEqual(state.recent_publish_events[-1], "事件概要 39")

        roundtrip = policy.QzoneRuntimeState.restore(state.document())
        self.assertEqual(roundtrip.recent_publish_image_hashes, state.recent_publish_image_hashes)
        self.assertEqual(roundtrip.recent_publish_image_ids, state.recent_publish_image_ids)
        self.assertEqual(roundtrip.recent_publish_events, state.recent_publish_events)

    def test_publish_reason_blocks_same_image_with_different_caption_when_automatic(self):
        at = datetime(2027, 1, 1, 2, 30, tzinfo=UTC)
        settings = {
            "enabled": True,
            "publish_enabled": True,
            "publish_max_daily": 5,
            "daily_limits_enabled": True,
            "action_min_interval_minutes": 1,
        }
        img_hash = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
        state = policy.note_publish(
            policy.QzoneRuntimeState(),
            text="傍晚风有点凉，但拍出来的夕阳颜色刚好",
            at=at - timedelta(hours=14),
            day="2026-12-31",
            media_key="mk-first",
            image_hashes=(img_hash,),
            image_ids=("generated-image:item-1",),
            event_summary="傍晚在湖边散步拍了夕阳",
        )
        # Automatic life publish rejects the exact same image even with a brand new caption and media_key.
        blocked = policy.publish_reason(
            state,
            settings,
            text="昨天顺路去湖边散步，抬头刚好赶上一片橙色晚霞",
            media_key="mk-second-different-caption",
            image_hashes=(img_hash,),
            reject_duplicate_images=True,
            at=at,
            day="2027-01-01",
        )
        self.assertEqual(blocked, policy.DUPLICATE_IMAGE_REASON)

        # Manual publish keeps existing semantics when reject_duplicate_images is False.
        allowed = policy.publish_reason(
            state,
            settings,
            text="昨天顺路去湖边散步，抬头刚好赶上一片橙色晚霞",
            media_key="mk-second-different-caption",
            image_hashes=(img_hash,),
            reject_duplicate_images=False,
            at=at,
            day="2027-01-01",
        )
        self.assertEqual(allowed, "")

    def test_list_album_candidates_filters_used_images_across_pages(self):
        pages = [
            [
                _DummyAlbumItem("generated-image:old-by-id", "hash-a", "2027-01-01T09:00:00+00:00"),
                _DummyAlbumItem("generated-image:old-by-hash", "hash-b", "2027-01-01T08:00:00+00:00"),
                _DummyAlbumItem("generated-image:old-by-src", "hash-c", "2027-01-01T07:00:00+00:00", source_id="input-image-src-1"),
            ],
            [
                _DummyAlbumItem("generated-image:fresh-1", "hash-d", "2027-01-01T06:00:00+00:00"),
                _DummyAlbumItem("generated-image:fresh-2", "hash-e", "2027-01-01T05:00:00+00:00"),
            ],
        ]
        gen = _PagedGeneratedImages(pages)
        app = SimpleNamespace(
            runtime=object(),
            messages=SimpleNamespace(generated_images=gen),
        )
        at = datetime(2027, 1, 1, 10, 0, tzinfo=UTC)
        old_hidden = qzone_images.hidden_album_ids
        old_outfits = qzone_images.list_daily_outfit_records
        try:
            qzone_images.hidden_album_ids = lambda runtime, context: set()
            qzone_images.list_daily_outfit_records = lambda runtime, owner, hidden_ids=None: [
                {
                    "image_id": "wardrobe-outfit:used",
                    "created_at": "2027-01-01T08:30:00+00:00",
                    "action": "daily_outfit",
                    "width": 24,
                    "height": 24,
                    "mime_type": "image/png",
                    "content_hash": "hash-outfit-used",
                    "local_date": "2027-01-01",
                },
                {
                    "image_id": "wardrobe-outfit:fresh",
                    "created_at": "2027-01-01T06:30:00+00:00",
                    "action": "daily_outfit",
                    "width": 24,
                    "height": 24,
                    "mime_type": "image/png",
                    "content_hash": "hash-outfit-fresh",
                    "local_date": "2027-01-01",
                },
            ]
            items = list_album_candidates(
                app,
                SimpleNamespace(scope=SimpleNamespace(installation_id="i", bot_id="b"),
                                role_binding=SimpleNamespace(role=SimpleNamespace(subject_id="r"))),
                at,
                limit=3,
                exclude_image_ids=("generated-image:old-by-id", "input-image-src-1"),
                exclude_content_hashes=("hash-b", "hash-outfit-used"),
            )
        finally:
            qzone_images.hidden_album_ids = old_hidden
            qzone_images.list_daily_outfit_records = old_outfits

        got_ids = [item["image_id"] for item in items]
        self.assertEqual(got_ids, ["wardrobe-outfit:fresh", "generated-image:fresh-1", "generated-image:fresh-2"])
        self.assertGreaterEqual(len(gen.calls), 2)

    def test_build_request_and_hybrid_gate_include_recent_events_without_polluting_texts(self):
        at = datetime(2027, 1, 1, 2, 33, tzinfo=UTC)
        recent_texts = ("傍晚风有点凉，但拍出来的夕阳颜色刚好",)
        recent_events = ("傍晚在湖边散步看夕阳并拍照",)

        req = life_publish.build_request(
            {"name": "测试角色"},
            [{"local_date": "2026-12-31", "body": "下午整理书架后去湖边散步，看到了橙色晚霞。"}],
            now=at,
            recent_publish_texts=recent_texts,
            recent_publish_events=recent_events,
            album_candidates=(),
            can_generate_image=True,
        )
        self.assertIn("最近已发说说对应的事件概要", req["prompt"])
        self.assertIn("傍晚在湖边散步看夕阳并拍照", req["prompt"])
        # Cadence remains strictly derived from pure published texts.
        cadence = life_publish.cadence_profile(recent_texts, now=at)
        self.assertEqual(cadence.recent_lengths, (len("傍晚风有点凉，但拍出来的夕阳颜色刚好"),))

        summary = hybrid_gate._compact_materials_summary(
            diaries=[{"local_date": "2026-12-31", "body": "去湖边散步看了晚霞"}],
            recent_publish_texts=recent_texts,
            recent_publish_events=recent_events,
        )
        self.assertEqual(summary["recent_posts"], list(recent_texts))
        self.assertEqual(summary["recent_events"], list(recent_events))

        summary_without_events = hybrid_gate._compact_materials_summary(
            diaries=[{"local_date": "2026-12-31", "body": "去湖边散步看了晚霞"}],
            recent_publish_texts=recent_texts,
        )
        self.assertNotIn("recent_events", summary_without_events)

    def test_prepare_images_skips_recently_published_album_hash_and_falls_back_to_generate(self):
        img_bytes = _png_bytes((30, 90, 220))
        pub_img = PublishImage.read(img_bytes, mime_type="image/png", source_id="input-image-1")
        generated_bytes = _png_bytes((220, 120, 30))
        gen_img = PublishImage.read(generated_bytes, mime_type="image/png", source_id="generated-new")

        class _FakeLifeImages:
            def __init__(self):
                self.calls = []

            def available(self, context, at, **kwargs):
                return True

            async def generate(self, context, prompt, **kwargs):
                self.calls.append((prompt, kwargs))
                return gen_img

        life_images = _FakeLifeImages()
        app = SimpleNamespace(qzone_life_images=life_images)
        plan = life_publish.LifeDraft(
            text="换个新画面",
            event_summary="新事件",
            image_source="album",
            album_image_id="generated-image:dup",
            image_prompt="冬日街角的暖色路灯",
            include_character=False,
        )
        at = datetime(2027, 1, 1, 3, 0, tzinfo=UTC)
        old_album_images = qzone_images.album_images
        try:
            qzone_images.album_images = lambda application, context, ts, ids: ((pub_img,), ("cand-1",))
            imgs, refs = asyncio.run(
                QzoneLifePublisher._prepare_images(
                    app,
                    SimpleNamespace(),
                    plan,
                    at=at,
                    operation_key="op-test",
                    exclude_content_hashes=(pub_img.content_hash,),
                )
            )
        finally:
            qzone_images.album_images = old_album_images

        self.assertEqual(len(imgs), 1)
        self.assertEqual(imgs[0].content_hash, gen_img.content_hash)
        self.assertEqual(refs, ())
        self.assertEqual(len(life_images.calls), 1)


class TestQzoneServiceDedupEndToEnd(unittest.TestCase):
    def test_service_publish_records_hashes_ids_events_and_blocks_automatic_duplicate_image(self):
        from tests.test_qzone_extension import PUBLISH, QzoneServiceFixture
        from tests.test_qzone_images import ImageTransport

        fixture = QzoneServiceFixture()
        fixture.setUp()
        try:
            fixture.service.transport = ImageTransport(photos=1, text="第一条带图说说")
            fixture.settings.values.update({
                "life_publish_enabled": True,
                "life_publish_max_daily": 5,
                "publish_max_daily": 5,
                "action_min_interval_minutes": 1,
                "life_documentary_daily_max": 5,
                "life_documentary_cooldown_minutes": 1,
            })
            fixture.service.now = fixture.clock.now
            same_img = PublishImage.read(_png_bytes((20, 60, 180)), mime_type="image/png", source_id="input-image-sunset-1")

            first = asyncio.run(
                fixture.service.publish(
                    fixture.context,
                    text="傍晚风有点凉，但拍出来的夕阳颜色刚好",
                    images=(same_img,),
                    operation_key="life-op-1",
                    automatic_life=True,
                    event_summary="湖边散步看夕阳拍照",
                    album_image_ids=("generated-image:sunset-album-1",),
                    **PUBLISH,
                )
            )
            self.assertIn(first["status"], ("done", "accepted"))
            st = fixture.service.state(fixture.context)
            self.assertIn(same_img.content_hash, st.recent_publish_image_hashes)
            self.assertIn("generated-image:sunset-album-1", st.recent_publish_image_ids)
            self.assertIn("input-image-sunset-1", st.recent_publish_image_ids)
            self.assertIn("湖边散步看夕阳拍照", st.recent_publish_events)

            fixture.clock.advance(timedelta(hours=5))
            fixture.service.transport = ImageTransport(photos=1, text="换了完全不同的文案")
            with self.assertRaises(TaskError) as ctx:
                asyncio.run(
                    fixture.service.publish(
                        fixture.context,
                        text="昨天整理完书架顺路去湖边看晚霞",
                        images=(same_img,),
                        operation_key="life-op-2",
                        automatic_life=True,
                        event_summary="昨天湖边看晚霞",
                        album_image_ids=("generated-image:sunset-album-1",),
                        **PUBLISH,
                    )
                )
            self.assertEqual(ctx.exception.code, "qzone_action_blocked")
            self.assertIn(policy.DUPLICATE_IMAGE_REASON, str(ctx.exception))

            # Manual publish with a different caption is still allowed and records its own image hash too.
            second_img = PublishImage.read(_png_bytes((200, 80, 40)), mime_type="image/png", source_id="input-image-manual-2")
            manual = asyncio.run(
                fixture.service.publish(
                    fixture.context,
                    text="手动补发一条带同一张图的说说",
                    images=(same_img,),
                    operation_key="manual-op-1",
                    automatic_life=False,
                    **PUBLISH,
                )
            )
            self.assertIn(manual["status"], ("done", "accepted"))

            fixture.clock.advance(timedelta(hours=5))
            manual2 = asyncio.run(
                fixture.service.publish(
                    fixture.context,
                    text="手动发一张新图",
                    images=(second_img,),
                    operation_key="manual-op-2",
                    automatic_life=False,
                    **PUBLISH,
                )
            )
            self.assertIn(manual2["status"], ("done", "accepted"))
            st2 = fixture.service.state(fixture.context)
            self.assertIn(second_img.content_hash, st2.recent_publish_image_hashes)
        finally:
            fixture.tearDown()


if __name__ == "__main__":
    unittest.main()
