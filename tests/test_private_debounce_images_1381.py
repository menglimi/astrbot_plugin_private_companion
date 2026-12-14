"""Comprehensive regression tests for #1381 private debounce image preservation (all 7 bugs)."""

from __future__ import annotations

import asyncio
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from tests import astrbot_data_root  # noqa: F401 - isolate SDK before host imports
from tests.test_main_no_reply import ENTRY
from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_forwards import (
    PrivateDebounceInput,
    apply_debounced_private_merge,
    extract_private_debounce_input,
    private_debounce_input,
    sync_raw_message_images,
)
from astrbot_host.group_debounce import group_bare_image_attachments
from astrbot_host.private_debounce import (
    PrivateDebounce,
    STICKER_IMAGE_SUBTYPES,
    is_sticker_image_subtype,
    is_sticker_or_animated_image,
)
from astrbot_host.private_reply_followup import PrivateReplyFollowUps
from companion_v2.conversation.private_debounce import (
    DEFAULT_IMAGE_HOLD_TTL_MINUTES,
    DEFAULTS,
    LIMITS,
    Policy,
    quiet_seconds,
)
from companion_v2.conversation.reply_settings import (
    GROUP,
    ROLE_SHARED_FIELDS,
    configuration_fields,
    private_debounce_settings,
    validate,
)
from companion_v2.conversation.segmentation import SegmentationPolicy

PrivateCompanionV2StagingPlugin = ENTRY.PrivateCompanionV2StagingPlugin


class _FakeClock:
    def __init__(self, start: float = 1000.0):
        self.now = float(start)

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> float:
        self.now += float(seconds)
        return self.now


class _Part:
    def __init__(self, kind: str, **attrs):
        self.type = kind
        for key, value in attrs.items():
            setattr(self, key, value)


class _RemoteConvertibleImage(_Part):
    def __init__(self, url: str, target_local_path: str):
        super().__init__("Image", url=url, file=url, path="", sub_type=0)
        self._target_local_path = target_local_path
        self.convert_calls = 0

    async def convert_to_file_path(self) -> str:
        self.convert_calls += 1
        Path(self._target_local_path).write_bytes(b"\x89PNG\r\n\x1a\nfake")
        self.path = self._target_local_path
        self.file = self._target_local_path
        return self._target_local_path


class _FakeEvent:
    def __init__(
        self,
        parts,
        *,
        text: str = "",
        msg_type: str = "FriendMessage",
        message_id: str = "m-1",
        raw_message=None,
        platform: str = "aiocqhttp",
        sender_id: str = "u-1",
        self_id: str = "bot-1",
        group_id: str = "",
    ):
        self.message_obj = SimpleNamespace(
            type=msg_type,
            message=list(parts),
            message_str=text,
            message_id=message_id,
            raw_message=raw_message,
        )
        self.message_str = text
        self.created_at = 1700000000.0
        self.unified_msg_origin = f"{platform}:{msg_type}:{sender_id}"
        self._platform = platform
        self._sender_id = sender_id
        self._self_id = self_id
        self._group_id = group_id
        self._extras: dict = {}
        self._temporary_local_files: list[str] = []

    def get_platform_name(self):
        return self._platform

    def get_sender_id(self):
        return self._sender_id

    def get_self_id(self):
        return self._self_id

    def get_group_id(self):
        return self._group_id

    def get_extra(self, key, default=None):
        return self._extras.get(key, default)

    def set_extra(self, key, value):
        self._extras[key] = value

    def track_temporary_local_file(self, path: str) -> None:
        if path not in self._temporary_local_files:
            self._temporary_local_files.append(path)

    def untrack_temporary_local_file(self, path: str) -> None:
        if path in self._temporary_local_files:
            self._temporary_local_files.remove(path)


def _img(path: str, *, sub_type=0, url: str = "") -> _Part:
    return _Part("Image", file=path, path=path, url=url or path, sub_type=sub_type)


def _plain(text: str) -> _Part:
    return _Part("Plain", text=text)


def _face(face_id: int = 264) -> _Part:
    return _Part("Face", id=face_id)


def _record(path: str = "/tmp/voice.amr") -> _Part:
    return _Part("Record", file=path)


def _forward(fid: str = "fwd-1") -> _Part:
    return _Part("Forward", id=fid)


class PrivateDebounceImages1381Tests(unittest.IsolatedAsyncioTestCase):
    # --- Bug 1 [P0]: balanced/patient presets MUST respect explicit image_wait_ms ---

    def test_bug1_balanced_and_patient_presets_respect_explicit_image_wait_ms(self):
        for preset, timing in (
            ("balanced", (1200, 3000, 10000, "off")),
            ("patient", (1800, 3800, 12000, "laya")),
        ):
            min_ms, max_ms, total_ms, sem = timing
            for custom_ms in (600, 1800, 5000):
                pol = private_debounce_settings({
                    "private_debounce_enabled": True,
                    "private_debounce_preset": preset,
                    "private_debounce_min_ms": min_ms,
                    "private_debounce_max_ms": max_ms,
                    "private_debounce_total_ms": total_ms,
                    "private_debounce_semantic_mode": sem,
                    "private_debounce_image_enabled": True,
                    "private_debounce_image_mode": "timed",
                    "private_debounce_image_wait_ms": custom_ms,
                })
                self.assertEqual(pol.preset, preset)
                self.assertAlmostEqual(
                    quiet_seconds("", pol, has_attachment=True, image_only_burst=True),
                    custom_ms / 1000.0,
                    msg=f"preset={preset} custom_ms={custom_ms} was overridden",
                )

        # Legacy 4-field configs with image_wait_seconds=None keep 4.0s fallback.
        legacy_balanced = Policy.from_milliseconds(True, 1200, 3000, 10000, semantic_mode="off", preset="balanced")
        self.assertIsNone(legacy_balanced.image_wait_seconds)
        self.assertGreaterEqual(quiet_seconds("", legacy_balanced, has_attachment=True, image_only_burst=True), 4.0)

    # --- Bug 2 [P0]: Face, Record, Forward+Image, multi-image+text ---

    def test_bug2_extract_unified_input_supports_face_forward_image_and_rejects_record(self):
        ev_face_text = _FakeEvent([_plain("你看这个"), _face(264)], text="你看这个")
        parsed_ft = extract_private_debounce_input(ev_face_text)
        self.assertIsInstance(parsed_ft, PrivateDebounceInput)
        self.assertEqual(parsed_ft.plain_text, "你看这个")
        self.assertTrue(parsed_ft.has_face)
        self.assertEqual(parsed_ft.attachments, ())
        self.assertEqual(private_debounce_input(ev_face_text), ("你看这个", False))

        ev_bare_face = _FakeEvent([_face(264)], text="")
        parsed_bf = extract_private_debounce_input(ev_bare_face)
        self.assertIsNotNone(parsed_bf)
        self.assertTrue(parsed_bf.has_face)

        img = _img("/tmp/fwd_img.png")
        ev_fwd_img = _FakeEvent([_forward("f1"), img], text="")
        parsed_fi = extract_private_debounce_input(ev_fwd_img)
        self.assertIsNotNone(parsed_fi)
        self.assertTrue(parsed_fi.has_forward)
        self.assertEqual(parsed_fi.attachments, (img,))

        ev_face_img = _FakeEvent([_plain("看图"), _face(14), img], text="看图")
        trailing = PrivateDebounce.private_trailing_media(ev_face_img)
        self.assertIsNotNone(trailing)
        self.assertEqual(trailing[0], "看图")
        self.assertEqual(trailing[1], [img])

        ev_record = _FakeEvent([_record()], text="")
        self.assertIsNone(extract_private_debounce_input(ev_record))
        self.assertIsNone(private_debounce_input(ev_record))
        self.assertTrue(PrivateCompanionV2StagingPlugin._is_private_voice_message(ev_record))

    async def test_bug2_image_then_text_with_face_merges_in_timed_and_infinite_modes(self):
        for mode in ("timed", "infinite"):
            clock = _FakeClock()
            mgr = PrivateDebounce(clock=clock, log_enabled=False)
            pol = Policy(
                enabled=True,
                min_seconds=0.01,
                max_seconds=0.02,
                total_seconds=0.5,
                image_enabled=True,
                image_mode=mode,
                image_wait_seconds=0.05,
            )
            img1 = _img("/tmp/img_face_1.png")
            ev_img = _FakeEvent(
                [img1],
                message_id="m-img",
                raw_message={"message": [{"type": "image", "data": {"file": "/tmp/img_face_1.png", "sub_type": 0}}]},
            )
            ev_img.track_temporary_local_file("/tmp/img_face_1.png")

            r1 = mgr.reserve("t1", ev_img, "", attachments=(img1,))
            self.assertIsNotNone(r1)
            st1 = await mgr.configure(r1, ev_img, pol)
            if mode == "infinite":
                self.assertEqual(st1, "held")
                self.assertTrue(mgr.has_held_images("t1"))
            else:
                self.assertEqual(st1, "active")

            face_part = _face(264)
            ev_text_face = _FakeEvent(
                [_plain("你看这个"), face_part],
                text="你看这个",
                message_id="m-txt-face",
                raw_message={"message": [{"type": "text", "data": {"text": "你看这个"}}, {"type": "face", "data": {"id": 264}}]},
            )
            parsed = extract_private_debounce_input(ev_text_face)
            r2 = mgr.reserve("t1", ev_text_face, parsed.plain_text, attachments=parsed.attachments)
            self.assertIsNotNone(r2)
            st2 = await mgr.configure(r2, ev_text_face, pol)
            self.assertEqual(st2, "active")
            self.assertFalse(mgr.has_held_images("t1"))

            mgr.flush("t1")
            entries = await mgr.finish(r2, ev_text_face)
            self.assertEqual(len(entries), 2)
            merged_text = mgr.combined(r2, entries)
            ok = apply_debounced_private_merge(
                ev_text_face,
                merged_text,
                attachments=tuple(r2.pending.attachments),
                source_events=tuple(item[0] for item in entries),
            )
            self.assertTrue(ok)
            kinds = [part.type for part in ev_text_face.message_obj.message]
            self.assertIn("Plain", kinds)
            self.assertIn("Face", kinds)
            self.assertIn("Image", kinds)
            self.assertIn("/tmp/img_face_1.png", ev_text_face._temporary_local_files)
            # Raw message image segment synced from ev_img (Bug 5)
            raw_types = [seg["type"] for seg in ev_text_face.message_obj.raw_message["message"]]
            self.assertIn("image", raw_types)

    async def test_bug2_image_then_record_voice_drains_held_and_active_images_without_duplicate(self):
        # Case A: Infinite held image -> Record voice
        clock = _FakeClock()
        mgr = PrivateDebounce(clock=clock, log_enabled=False)
        pol_inf = Policy(enabled=True, image_enabled=True, image_mode="infinite")
        img1 = _img("/tmp/held_voice.png")
        ev_img = _FakeEvent(
            [img1],
            message_id="m-held-v1",
            raw_message={"message": [{"type": "image", "data": {"file": "/tmp/held_voice.png", "sub_type": 0}}]},
        )
        ev_img.track_temporary_local_file("/tmp/held_voice.png")
        r1 = mgr.reserve("t-voice", ev_img, "", attachments=(img1,))
        self.assertEqual(await mgr.configure(r1, ev_img, pol_inf), "held")

        rec = _record("/tmp/clip.amr")
        ev_voice = _FakeEvent(
            [rec],
            message_id="m-voice-1",
            raw_message={"message": [{"type": "record", "data": {"file": "/tmp/clip.amr"}}]},
        )
        drained_entries, drained_atts = await mgr.drain_images_for_non_text_event("t-voice", ev_voice)
        self.assertEqual(len(drained_entries), 1)
        self.assertEqual(drained_atts, (img1,))
        self.assertFalse(mgr.has_held_images("t-voice"))
        self.assertIn("/tmp/held_voice.png", ev_voice._temporary_local_files)
        ok = apply_debounced_private_merge(
            ev_voice,
            "",
            attachments=drained_atts,
            source_events=(ev_img,),
            preserve_existing_media=True,
        )
        self.assertTrue(ok)
        self.assertEqual([p.type for p in ev_voice.message_obj.message], ["Record", "Image"])
        self.assertEqual([s["type"] for s in ev_voice.message_obj.raw_message["message"]], ["record", "image"])

        # Case B: Timed active pure-image burst -> Record voice supersedes old image burst (0 duplicate!)
        pol_timed = Policy(enabled=True, image_enabled=True, image_mode="timed", image_wait_seconds=5.0)
        img2 = _img("/tmp/timed_voice.png")
        ev_img2 = _FakeEvent([img2], message_id="m-timed-v2")
        ev_img2.track_temporary_local_file("/tmp/timed_voice.png")
        r2 = mgr.reserve("t-voice-2", ev_img2, "", attachments=(img2,))
        self.assertEqual(await mgr.configure(r2, ev_img2, pol_timed), "active")
        self.assertTrue(mgr.has_active_pure_image("t-voice-2"))

        ev_voice2 = _FakeEvent([_record("/tmp/clip2.amr")], message_id="m-voice-2")
        d_entries2, d_atts2 = await mgr.drain_images_for_non_text_event("t-voice-2", ev_voice2)
        self.assertEqual(d_atts2, (img2,))
        self.assertEqual(len(d_entries2), 1)
        self.assertEqual(r2.pending.state, "superseded")
        self.assertIsNone(await mgr.finish(r2, ev_img2))
        self.assertIn("/tmp/timed_voice.png", ev_voice2._temporary_local_files)

    async def test_bug2_text_multi_image_text_and_forward_plus_image_never_held_as_bare_image(self):
        clock = _FakeClock()
        mgr = PrivateDebounce(clock=clock, log_enabled=False)
        pol_inf = Policy(enabled=True, min_seconds=0.01, max_seconds=0.02, total_seconds=1.0,
                         image_enabled=True, image_mode="infinite")

        # Forward + Image must NOT be classified as a pure-image burst and held indefinitely!
        img_f = _img("/tmp/fi.png")
        ev_fi = _FakeEvent([_forward("f9"), img_f], text="", message_id="m-fi")
        rf = mgr.reserve("t-fi", ev_fi, "", attachments=(img_f,))
        self.assertFalse(rf.pending.is_pure_image_burst)
        self.assertEqual(await mgr.configure(rf, ev_fi, pol_inf), "active")

        # Text -> 3 images -> Text merges in exact order
        ev_t1 = _FakeEvent([_plain("先看这几张")], text="先看这几张", message_id="m-1")
        rt = mgr.reserve("t-multi", ev_t1, "先看这几张")
        self.assertEqual(await mgr.configure(rt, ev_t1, pol_inf), "active")
        imgs = [_img(f"/tmp/mi_{i}.png") for i in range(3)]
        for i, im in enumerate(imgs):
            ev_im = _FakeEvent([im], message_id=f"m-im-{i}")
            rt = mgr.reserve("t-multi", ev_im, "", attachments=(im,))
            self.assertIsNotNone(rt)
        ev_t2 = _FakeEvent([_plain("你觉得哪张好看？")], text="你觉得哪张好看？", message_id="m-last")
        rt = mgr.reserve("t-multi", ev_t2, "你觉得哪张好看？")
        mgr.flush("t-multi")
        entries = await mgr.finish(rt, ev_t2)
        self.assertEqual(len(entries), 5)
        self.assertEqual(len(rt.pending.attachments), 3)
        self.assertEqual(mgr.combined(rt, entries), "先看这几张\n你觉得哪张好看？")

    # --- Bug 3 [P1]: NTQQ screenshot sub_type=13 is NOT a sticker ---

    def test_bug3_ntqq_screenshot_subtype_13_is_not_sticker(self):
        self.assertFalse(is_sticker_image_subtype(0))
        self.assertFalse(is_sticker_image_subtype("0"))
        self.assertFalse(is_sticker_image_subtype(13))
        self.assertFalse(is_sticker_image_subtype("13"))
        for code in STICKER_IMAGE_SUBTYPES:
            self.assertTrue(is_sticker_image_subtype(code))

        screenshot_part = _img("/tmp/ntqq_shot.png", sub_type=13)
        ev_shot = _FakeEvent(
            [screenshot_part],
            raw_message={"message": [{"type": "image", "data": {"file": "/tmp/ntqq_shot.png", "sub_type": 13}}]},
        )
        self.assertFalse(is_sticker_or_animated_image(ev_shot, (screenshot_part,)))

        # Group bare-image check also agrees sub_type=13 is NOT a sticker, while sub_type=1 IS.
        ev_grp_shot = _FakeEvent(
            [screenshot_part],
            msg_type="GroupMessage",
            group_id="g-1",
            raw_message={"message": [{"type": "image", "data": {"file": "/tmp/ntqq_shot.png", "sub_type": 13}}]},
        )
        self.assertIsNotNone(group_bare_image_attachments(ev_grp_shot, account_id="bot-1"))

        sticker_part = _img("/tmp/stk.png", sub_type=1)
        ev_stk = _FakeEvent(
            [sticker_part],
            raw_message={"message": [{"type": "image", "data": {"file": "/tmp/stk.png", "sub_type": 1}}]},
        )
        self.assertTrue(is_sticker_or_animated_image(ev_stk, (sticker_part,)))

    # --- Bug 4 [P1]: HeldImageSlot TTL + eager localization + missing local file filter ---

    async def test_bug4_held_image_ttl_expiry_and_eager_localization(self):
        self.assertEqual(DEFAULT_IMAGE_HOLD_TTL_MINUTES, 15)
        self.assertEqual(DEFAULTS["private_debounce_image_hold_ttl_minutes"], 15)
        self.assertEqual(LIMITS["private_debounce_image_hold_ttl_minutes"], (0, 1440))
        self.assertIn("private_debounce_image_hold_ttl_minutes", ROLE_SHARED_FIELDS)
        fields = {f.field_id.removeprefix(GROUP + "."): f for f in configuration_fields(SegmentationPolicy(), False, 0)}
        ttl_field = fields["private_debounce_image_hold_ttl_minutes"]
        self.assertEqual((ttl_field.default, ttl_field.minimum, ttl_field.maximum), (15, 0, 1440))

        # Legacy dict without ttl key still passes validate().
        legacy_defaults = {f.field_id.removeprefix(GROUP + "."): f.default for f in configuration_fields(SegmentationPolicy(), False, 0)}
        legacy_defaults.pop("private_debounce_image_hold_ttl_minutes")
        validate(legacy_defaults)

        with tempfile.TemporaryDirectory() as tmp:
            localized_file = str(Path(tmp) / "cached_rkey.png")
            clock = _FakeClock(start=1000.0)
            mgr = PrivateDebounce(clock=clock, log_enabled=False)
            pol = Policy(enabled=True, image_enabled=True, image_mode="infinite", image_hold_ttl_minutes=15)

            remote_img = _RemoteConvertibleImage("https://multimedia.nt.qq.com.cn/download?rkey=abc", localized_file)
            ev_img = _FakeEvent([remote_img], message_id="m-rkey")
            r1 = mgr.reserve("t-ttl", ev_img, "", attachments=(remote_img,))
            self.assertEqual(await mgr.configure(r1, ev_img, pol), "held")
            # Eager localization ran before holding!
            self.assertEqual(remote_img.convert_calls, 1)
            self.assertEqual(remote_img.path, localized_file)
            self.assertTrue(Path(localized_file).is_file())
            self.assertTrue(mgr.has_held_images("t-ttl"))

            # Still valid at +14m59s
            clock.advance(14 * 60 + 59)
            self.assertTrue(mgr.has_held_images("t-ttl"))

            # Expires after 15m and cleans up localized temp file so next day's chat isn't polluted!
            clock.advance(2.0)
            self.assertFalse(mgr.has_held_images("t-ttl"))
            self.assertFalse(Path(localized_file).exists())

            ev_next_day = _FakeEvent([_plain("早安")], text="早安", message_id="m-morning")
            r2 = mgr.reserve("t-ttl", ev_next_day, "早安")
            self.assertEqual(await mgr.configure(r2, ev_next_day, pol), "active")
            self.assertEqual(r2.pending.attachments, [])

            # ttl_minutes=0 disables expiry even after 48h.
            pol_no_ttl = Policy(enabled=True, image_enabled=True, image_mode="infinite", image_hold_ttl_minutes=0)
            img_forever = _img("/tmp/forever.png")
            ev_f = _FakeEvent([img_forever], message_id="m-forever")
            r3 = mgr.reserve("t-forever", ev_f, "", attachments=(img_forever,))
            self.assertEqual(await mgr.configure(r3, ev_f, pol_no_ttl), "held")
            clock.advance(48 * 3600)
            self.assertTrue(mgr.has_held_images("t-forever"))

            # Previously verified local file deleted on disk is gracefully skipped on drain.
            vanished = Path(tmp) / "vanished.png"
            vanished.write_bytes(b"\x89PNG\r\n\x1a\nbye")
            img_vanish = _img(str(vanished))
            ev_v = _FakeEvent([img_vanish], message_id="m-vanish")
            rv = mgr.reserve("t-vanish", ev_v, "", attachments=(img_vanish,))
            self.assertEqual(await mgr.configure(rv, ev_v, pol_no_ttl), "held")
            vanished.unlink()
            ev_txt = _FakeEvent([_plain("hi")], text="hi", message_id="m-vanish-txt")
            rt = mgr.reserve("t-vanish", ev_txt, "hi")
            self.assertEqual(await mgr.configure(rt, ev_txt, pol_no_ttl), "active")
            self.assertEqual(rt.pending.attachments, [])

    # --- Bug 5 [P1] & Bug 6 [P2]: raw_message sync, merged_event_ids, post-handoff image sync ---

    async def test_bug5_and_bug6_raw_message_sync_and_post_handoff_followup_image_localization(self):
        with tempfile.TemporaryDirectory() as tmp:
            local_file = str(Path(tmp) / "followup_local.png")
            remote_img = _RemoteConvertibleImage("https://multimedia.nt.qq.com.cn/download?rkey=xyz", local_file)
            ev_owner = _FakeEvent(
                [_plain("帮我看一下")],
                text="帮我看一下",
                message_id="m-owner",
                raw_message={"message": [{"type": "text", "data": {"text": "帮我看一下"}}]},
            )
            ev_followup = _FakeEvent(
                [remote_img],
                text="",
                message_id="m-fu-img",
                raw_message={"message": [{"type": "image", "data": {"url": remote_img.url, "sub_type": 0}}]},
            )

            followups = PrivateReplyFollowUps()
            followups.start("t-fu", ev_owner, "ref-1", ((ev_owner, "帮我看一下", 1.0),), allow_empty=True, allow_media_fold=True)
            folded = followups.fold("t-fu", ev_followup, "", allow_empty=True, attachments=(remote_img,))
            self.assertIsNotNone(folded)

            prepared = {"event_id": "m-owner", "event_ref": "ref-1", "text": "帮我看一下"}
            ev_owner.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prepared})

            plugin = PrivateCompanionV2StagingPlugin.__new__(PrivateCompanionV2StagingPlugin)
            plugin._private_followup = followups
            plugin.staging = SimpleNamespace(settings=None, session=None)
            req = SimpleNamespace(prompt="帮我看一下", image_urls=[])

            plugin._apply_private_follow_ups_to_request(ev_owner, req, close_window=True)
            # Bug 6: Image mirrored onto event.message_obj.message & raw_message!
            self.assertTrue(any(part is remote_img for part in ev_owner.message_obj.message))
            self.assertEqual(
                [seg["type"] for seg in ev_owner.message_obj.raw_message["message"]],
                ["text", "image"],
            )
            self.assertIn(remote_img.url, req.image_urls)
            self.assertEqual(prepared.get("merged_event_ids"), ("m-owner", "m-fu-img"))

            # Async localization replaces remote URL in req.image_urls with local path for FIX-8 / edit!
            localized_n = await plugin._localize_event_followup_images(ev_owner, req)
            self.assertEqual(localized_n, 1)
            self.assertEqual(remote_img.path, local_file)
            self.assertEqual(req.image_urls, [local_file])

            # Sync raw_message is idempotent and safe on non-dict raw_message.
            self.assertEqual(sync_raw_message_images(ev_owner, (ev_followup,)), 0)
            ev_non_dict = _FakeEvent([_plain("x")], raw_message="not-a-dict")
            self.assertEqual(sync_raw_message_images(ev_non_dict, (ev_followup,)), 0)

    async def test_bug5_early_merged_event_ids_populated_immediately_after_prepare_core_reply(self):
        from unittest.mock import AsyncMock, Mock
        from astrbot.core.message.components import Image, Plain
        from companion_v2.foundation.outcome import Outcome
        from tests.test_private_image_debounce import RecallResetShutdownAndMainE2ETests

        helper = RecallResetShutdownAndMainE2ETests("test_main_e2e_held_suppresses_reply_sticker_passes_and_text_carries_held_images")
        policy = Policy(enabled=True, text_enabled=False, image_enabled=True, image_mode="infinite")
        _entry, plugin, target = helper._build_plugin(policy=policy)
        self.addAsyncCleanup(plugin._private_debounce.close)

        captured_prepared = {}

        async def _capture_decision(event, prepared, **kwargs):
            captured_prepared["merged_event_ids"] = prepared.get("merged_event_ids")
            captured_prepared["debounced_message_count"] = prepared.get("debounced_message_count")
            return {"action": "reply"}

        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            p1 = Path(tmp) / "early_1.png"
            p1.write_bytes(b"\x89PNG\r\n\x1a\n1")
            ev1 = helper._make_e2e_event(text="", components=[Image(file=str(p1), url="")], message_id="early-img-1", temp_files=(str(p1),))
            await plugin.receive_companion_message(ev1)
            self.assertEqual(plugin._private_debounce.held_image_count(target.target_id), 1)

            ev2 = helper._make_e2e_event(text="看这张图", message_id="early-txt-2")
            with patch.object(ENTRY, "prepare_core_reply_decision", side_effect=_capture_decision):
                await plugin.receive_companion_message(ev2)

            self.assertEqual(captured_prepared.get("debounced_message_count"), 2)
            self.assertEqual(captured_prepared.get("merged_event_ids"), ("early-img-1", "early-txt-2"))

    def test_bug7_docstring_updated_and_reply_page_contains_ttl_field(self):
        doc = private_debounce_input.__doc__ or ""
        self.assertIn("extract_private_debounce_input", doc)
        self.assertIn("Face", doc)
        reply_page = (Path(__file__).resolve().parents[1] / "pages" / "陪伴小屋" / "reply-page.js").read_text(encoding="utf-8")
        self.assertIn("private_debounce_image_hold_ttl_minutes", reply_page)
        self.assertIn("无限图片暂存有效期（分钟）", reply_page)


if __name__ == "__main__":
    unittest.main()
