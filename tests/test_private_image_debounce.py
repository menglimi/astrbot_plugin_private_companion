# -*- coding: utf-8 -*-
"""Comprehensive unit and integration tests for split private text/image debounce."""

from __future__ import annotations

import asyncio
import base64
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

from PIL import Image as PILImage

from tests import astrbot_data_root  # noqa: F401 - isolate SDK before host imports
from astrbot_host.core_reply_followup_guard import CoreReplyFollowUpGuard
from astrbot_host.private_debounce import PrivateDebounce, is_sticker_or_animated_image
from astrbot_host import recalls as host_recalls
from astrbot_host import reset_command as host_reset_command
from companion_v2.configuration.models import ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.configuration.registry import ValueKind
from companion_v2.conversation.media.models import MAX_INPUT_IMAGES
from companion_v2.conversation.private_debounce import (
    DEFAULTS,
    DEFAULT_IMAGE_WAIT_MS,
    IMAGE_MODES,
    LIMITS,
    Policy,
    quiet_seconds,
)
from companion_v2.conversation.recalls import MessageRecall
from companion_v2.conversation.reply_settings import (
    GROUP,
    ROLE_SHARED_FIELDS,
    ReplyConfigurationOwner,
    configuration_fields,
    private_debounce_settings,
    validate as validate_reply_settings,
)
from companion_v2.conversation.segmentation import SegmentationPolicy
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.storage.runtime import StorageRuntime
from tests.test_management_access import NOW


_GIF89A_MINIMAL_B64 = base64.b64encode(
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,"
    b"\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
).decode("ascii")
_GIF87A_MINIMAL_B64 = base64.b64encode(b"GIF87a\x01\x00\x01\x00").decode("ascii")


def _make_temp_image_file(directory: str | Path, name: str, *, payload: bytes = b"fake-png-bytes") -> str:
    path = Path(directory) / name
    path.write_bytes(payload)
    return str(path)


def _write_animated_gif(path: Path) -> str:
    frame1 = PILImage.new("RGB", (8, 8), (255, 0, 0))
    frame2 = PILImage.new("RGB", (8, 8), (0, 0, 255))
    frame1.save(path, format="GIF", save_all=True, append_images=[frame2], duration=80, loop=0)
    return str(path)


def _write_static_png(path: Path) -> str:
    PILImage.new("RGB", (8, 8), (12, 34, 56)).save(path, format="PNG")
    return str(path)


def _write_static_webp(path: Path) -> str:
    PILImage.new("RGB", (8, 8), (65, 43, 21)).save(path, format="WEBP")
    return str(path)


def _make_event(
    *,
    umo: str = "onebot_qq:FriendMessage:u-img",
    platform_id: str = "onebot_qq",
    self_id: str = "100",
    sender_id: str = "u-img",
    text: str = "",
    parts=(),
    message_id: str = "m-1",
    raw_message=None,
    temp_files: tuple[str, ...] | list[str] = (),
    created_at=None,
):
    if not parts and text:
        parts = [NS(type="Plain", text=text)]
    extras: dict = {}
    stopped = {"value": False}
    tracked_files: set[str] = set(temp_files)
    track_log: list[str] = []
    untrack_log: list[str] = []

    def track_temporary_local_file(path: str):
        tracked_files.add(path)
        track_log.append(path)

    def untrack_temporary_local_file(path: str):
        tracked_files.discard(path)
        untrack_log.append(path)

    def get_extra(key=None, default=None):
        if key is None:
            return dict(extras)
        return extras.get(key, default)

    def set_extra(key, value):
        extras[key] = value

    def stop_event():
        stopped["value"] = True

    ev = NS(
        platform_meta=NS(id=platform_id, name="aiocqhttp"),
        unified_msg_origin=umo,
        session_id=umo,
        message_str=text,
        message_obj=NS(
            type="FriendMessage",
            message=list(parts),
            message_str=text,
            message_id=message_id,
            self_id=self_id,
            sender=NS(user_id=sender_id),
            raw_message=raw_message if raw_message is not None else {"message_id": message_id},
        ),
        created_at=created_at or datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone.utc),
        get_platform_name=lambda: "aiocqhttp",
        get_sender_id=lambda: sender_id,
        get_session_id=lambda: umo,
        get_messages=lambda: list(ev.message_obj.message),
        get_extra=get_extra,
        set_extra=set_extra,
        is_stopped=lambda: stopped["value"],
        stop_event=stop_event,
        call_llm=False,
        is_wake=False,
        is_at_or_wake_command=False,
        _has_send_oper=False,
        _temporary_local_files=tracked_files,
        track_temporary_local_file=track_temporary_local_file,
        untrack_temporary_local_file=untrack_temporary_local_file,
        _track_log=track_log,
        _untrack_log=untrack_log,
        send=AsyncMock(return_value=True),
        send_streaming=AsyncMock(return_value=True),
        get_result=lambda: None,
        set_result=lambda _r: None,
    )
    ev._extras = extras
    return ev


def _static_image_part(path: str = "/tmp/static_photo.png", **extra):
    attrs = {"type": "Image", "file": path, "path": path, "url": ""}
    attrs.update(extra)
    return NS(**attrs)


class PolicyAndSettingsValidationTests(unittest.TestCase):
    """Contract 1: Policy & settings validation, limits, backward compat, and preset preservation."""

    def test_new_fields_defaults_limits_valid_values_and_role_shared(self):
        self.assertEqual(IMAGE_MODES, frozenset({"timed", "infinite"}))
        self.assertEqual(DEFAULT_IMAGE_WAIT_MS, 1800)
        self.assertIs(DEFAULTS["private_debounce_text_enabled"], True)
        self.assertIs(DEFAULTS["private_debounce_image_enabled"], True)
        self.assertEqual(DEFAULTS["private_debounce_image_mode"], "timed")
        self.assertEqual(DEFAULTS["private_debounce_image_wait_ms"], 1800)
        self.assertEqual(LIMITS["private_debounce_image_wait_ms"], (10, 120000))

        for field_name in (
            "private_debounce_text_enabled",
            "private_debounce_image_enabled",
            "private_debounce_image_mode",
            "private_debounce_image_wait_ms",
        ):
            self.assertIn(field_name, ROLE_SHARED_FIELDS)

        fields = {
            f.field_id.removeprefix(GROUP + "."): f
            for f in configuration_fields(SegmentationPolicy(), False, 0)
        }
        self.assertEqual(fields["private_debounce_text_enabled"].kind, ValueKind.BOOLEAN)
        self.assertIs(fields["private_debounce_text_enabled"].default, True)
        self.assertEqual(fields["private_debounce_image_enabled"].kind, ValueKind.BOOLEAN)
        self.assertIs(fields["private_debounce_image_enabled"].default, True)
        self.assertEqual(fields["private_debounce_image_mode"].kind, ValueKind.TEXT)
        self.assertEqual(fields["private_debounce_image_mode"].default, "timed")
        wait_field = fields["private_debounce_image_wait_ms"]
        self.assertEqual(wait_field.kind, ValueKind.INTEGER)
        self.assertEqual(wait_field.default, 1800)
        self.assertEqual((wait_field.minimum, wait_field.maximum), (10, 120000))

        # Direct Policy defaults & computed properties.
        default_policy = Policy()
        self.assertTrue(default_policy.text_active)
        self.assertTrue(default_policy.image_active)
        self.assertFalse(default_policy.image_infinite)
        self.assertTrue(default_policy.any_active)
        self.assertIsNone(default_policy.image_wait_seconds)
        self.assertAlmostEqual(default_policy.effective_image_wait_seconds, 1.2 + (3.0 - 1.2) * 0.30)

        # Explicit valid combinations via private_debounce_settings.
        inf_policy = private_debounce_settings({
            "private_debounce_enabled": True,
            "private_debounce_text_enabled": False,
            "private_debounce_image_enabled": True,
            "private_debounce_image_mode": "infinite",
            "private_debounce_image_wait_ms": 10,
        })
        self.assertFalse(inf_policy.text_active)
        self.assertTrue(inf_policy.image_active)
        self.assertTrue(inf_policy.image_infinite)
        self.assertTrue(inf_policy.any_active)
        self.assertAlmostEqual(inf_policy.effective_image_wait_seconds, 0.01)

        max_timed = private_debounce_settings({
            "private_debounce_enabled": True,
            "private_debounce_text_enabled": True,
            "private_debounce_image_enabled": True,
            "private_debounce_image_mode": "timed",
            "private_debounce_image_wait_ms": 120000,
        })
        self.assertEqual(max_timed.image_wait_seconds, 120.0)
        self.assertEqual(max_timed.effective_image_wait_seconds, 120.0)
        self.assertFalse(max_timed.image_infinite)

        # Master switch False dominates child switches.
        master_off = Policy(
            enabled=False,
            text_enabled=True,
            image_enabled=True,
            image_mode="infinite",
            image_wait_seconds=5.0,
        )
        self.assertFalse(master_off.text_active)
        self.assertFalse(master_off.image_active)
        self.assertFalse(master_off.image_infinite)
        self.assertFalse(master_off.any_active)

    def test_invalid_types_modes_and_ranges_rejected(self):
        # Direct Policy validation errors.
        for bad_kwargs in (
            {"text_enabled": 1},
            {"text_enabled": "true"},
            {"text_enabled": None},
            {"image_enabled": 0},
            {"image_enabled": "false"},
            {"image_enabled": None},
            {"image_mode": "forever"},
            {"image_mode": ""},
            {"image_mode": None},
            {"image_mode": 1},
            {"image_mode": True},
            {"image_wait_seconds": 0.009},
            {"image_wait_seconds": 0},
            {"image_wait_seconds": -1.0},
            {"image_wait_seconds": 120.01},
            {"image_wait_seconds": True},
            {"image_wait_seconds": "1.8"},
            {"image_wait_seconds": float("nan")},
            {"image_wait_seconds": float("inf")},
        ):
            with self.subTest(policy_kwargs=bad_kwargs):
                with self.assertRaises(ValueError):
                    Policy(**bad_kwargs)

        # private_debounce_settings ConfigurationError validation.
        for bad_values in (
            {"private_debounce_text_enabled": 1},
            {"private_debounce_text_enabled": "yes"},
            {"private_debounce_text_enabled": None},
            {"private_debounce_image_enabled": 0},
            {"private_debounce_image_enabled": "no"},
            {"private_debounce_image_enabled": None},
            {"private_debounce_image_mode": "forever"},
            {"private_debounce_image_mode": ""},
            {"private_debounce_image_mode": 123},
            {"private_debounce_image_mode": None},
            {"private_debounce_image_wait_ms": 9},
            {"private_debounce_image_wait_ms": 0},
            {"private_debounce_image_wait_ms": -50},
            {"private_debounce_image_wait_ms": 120001},
            {"private_debounce_image_wait_ms": 1800.0},
            {"private_debounce_image_wait_ms": True},
            {"private_debounce_image_wait_ms": "1800"},
            {"private_debounce_image_wait_ms": None},
        ):
            with self.subTest(settings_values=bad_values):
                with self.assertRaises(ConfigurationError):
                    private_debounce_settings(bad_values)

        # Full reply_settings.validate() also rejects bad image mode / range.
        base_reply = {
            **asdict(SegmentationPolicy()),
            "streaming": False,
            "part_gap_ms": 0,
            "private_debounce_enabled": True,
            "private_debounce_min_ms": 1200,
            "private_debounce_max_ms": 3000,
            "private_debounce_total_ms": 10000,
        }
        for bad_patch in (
            {"private_debounce_image_mode": "always"},
            {"private_debounce_image_wait_ms": 5},
            {"private_debounce_text_enabled": "true"},
            {"private_debounce_image_enabled": 1},
        ):
            with self.subTest(validate_patch=bad_patch):
                with self.assertRaises(ConfigurationError):
                    validate_reply_settings({**base_reply, **bad_patch})

    def test_legacy_four_field_dict_passes_validate_and_scales_image_wait(self):
        legacy_4 = {
            "private_debounce_enabled": True,
            "private_debounce_min_ms": 1000,
            "private_debounce_max_ms": 3000,
            "private_debounce_total_ms": 8000,
        }
        legacy_reply_dict = {
            **asdict(SegmentationPolicy()),
            "streaming": False,
            "part_gap_ms": 0,
            **legacy_4,
        }
        validate_reply_settings(legacy_reply_dict)

        pol = private_debounce_settings(legacy_4)
        self.assertTrue(pol.enabled)
        self.assertTrue(pol.text_enabled)
        self.assertTrue(pol.image_enabled)
        self.assertEqual(pol.image_mode, "timed")
        self.assertIsNone(pol.image_wait_seconds)
        self.assertAlmostEqual(pol.effective_image_wait_seconds, 1.0 + (3.0 - 1.0) * 0.30)
        self.assertAlmostEqual(
            quiet_seconds("", pol, has_attachment=True, image_only_burst=True),
            1.6,
        )

        fixed_legacy = private_debounce_settings({
            "private_debounce_enabled": True,
            "private_debounce_min_ms": 2500,
            "private_debounce_max_ms": 2500,
            "private_debounce_total_ms": 6000,
        })
        self.assertIsNone(fixed_legacy.image_wait_seconds)
        self.assertAlmostEqual(fixed_legacy.effective_image_wait_seconds, 2.5)

    def test_reply_configuration_owner_preserves_preset_across_split_toggles(self):
        with TemporaryDirectory(prefix="companion-v2-img-debounce-preset-") as directory:
            runtime = StorageRuntime.open(data_root=Path(directory) / "runtime", installation_id="inst-img")
            try:
                fields = configuration_fields(SegmentationPolicy(), False, 0)
                owner = ReplyConfigurationOwner(runtime)
                role = SubjectRef("inst-img", SubjectKind.BOT, "role-1")
                scope = ScopeRef(
                    "inst-img", "onebot", ScopeKind.PRIVATE,
                    "u-1", "bot-1", "acc-1", "conv-1", "sess-1",
                )
                target = ConfigTarget("inst-img", ConfigLayer.WINDOW, role, scope, bot_id="bot-1")

                for preset_name in ("fast", "balanced", "patient"):
                    snap0 = owner.read(target, fields)
                    owner.write(
                        target,
                        fields,
                        changes={GROUP + ".private_debounce_preset": preset_name},
                        reset=(),
                        expected_revision=snap0.revision,
                        observed_at=NOW,
                    )
                    snap1 = owner.read(target, fields)
                    self.assertEqual(snap1.fields[GROUP + ".private_debounce_preset"].value, preset_name)

                    # Toggle text/image switches, mode, and wait time — preset must stay intact!
                    changes = {
                        GROUP + ".private_debounce_text_enabled": False,
                        GROUP + ".private_debounce_image_enabled": True,
                        GROUP + ".private_debounce_image_mode": "infinite",
                        GROUP + ".private_debounce_image_wait_ms": 5000,
                    }
                    preview = owner.preview_set(target, fields, changes=changes)
                    self.assertEqual(preview[GROUP + ".private_debounce_preset"].value, preset_name)

                    owner.write(
                        target,
                        fields,
                        changes=changes,
                        reset=(),
                        expected_revision=snap1.revision,
                        observed_at=NOW,
                    )
                    snap2 = owner.read(target, fields)
                    self.assertEqual(snap2.fields[GROUP + ".private_debounce_preset"].value, preset_name)
                    self.assertIs(snap2.fields[GROUP + ".private_debounce_text_enabled"].value, False)
                    self.assertIs(snap2.fields[GROUP + ".private_debounce_image_enabled"].value, True)
                    self.assertEqual(snap2.fields[GROUP + ".private_debounce_image_mode"].value, "infinite")
                    self.assertEqual(snap2.fields[GROUP + ".private_debounce_image_wait_ms"].value, 5000)

                    # Switch back to timed & disable image — preset still preserved!
                    owner.write(
                        target,
                        fields,
                        changes={
                            GROUP + ".private_debounce_text_enabled": True,
                            GROUP + ".private_debounce_image_enabled": False,
                            GROUP + ".private_debounce_image_mode": "timed",
                            GROUP + ".private_debounce_image_wait_ms": 2400,
                        },
                        reset=(),
                        expected_revision=snap2.revision,
                        observed_at=NOW,
                    )
                    snap3 = owner.read(target, fields)
                    self.assertEqual(snap3.fields[GROUP + ".private_debounce_preset"].value, preset_name)
            finally:
                runtime.close()


class SplitTextImageDebounceTests(unittest.IsolatedAsyncioTestCase):
    """Contract 2: All split text/image combinations."""

    async def test_text_off_image_timed_on_bypasses_text_waits_image_beyond_total_and_merges_followup(self):
        # 1. Policy-level timing check for exact 5s image_wait_ms vs 1s total_ms.
        long_policy = Policy.from_milliseconds(
            True, 100, 200, 1000,
            text_enabled=False,
            image_enabled=True,
            image_mode="timed",
            image_wait_ms=5000,
        )
        self.assertEqual(quiet_seconds("你好", long_policy), 0.0)
        self.assertEqual(
            quiet_seconds("", long_policy, has_attachment=True, image_only_burst=True),
            5.0,
        )

        # Deterministic fake-clock check proving image_wait_ms=5s is NOT truncated by total_ms=1s.
        clock = {"now": 100.0}
        clock_mgr = PrivateDebounce(clock=lambda: clock["now"], log_enabled=False)
        self.addAsyncCleanup(clock_mgr.close)

        ev_text = _make_event(text="纯文字立即放行", message_id="ti-text")
        res_text = clock_mgr.reserve("t-clock", ev_text, "纯文字立即放行")
        self.assertEqual(await clock_mgr.configure(res_text, ev_text, long_policy), "bypass")

        img0 = _static_image_part("/tmp/timed-5s.png")
        ev_img = _make_event(text="", parts=[img0], message_id="ti-img-5s")
        res_img = clock_mgr.reserve("t-clock", ev_img, "", attachments=(img0,))
        self.assertEqual(await clock_mgr.configure(res_img, ev_img, long_policy), "active")

        wait_task = asyncio.create_task(clock_mgr.wait_for_quiet(res_img, ev_img))
        await asyncio.sleep(0.01)
        # Advance past total_ms (1.0s) to t+2.0s and wake — MUST still be waiting (image_wait_ms=5.0s)!
        clock["now"] = 102.0
        res_img.pending.wake.set()
        await asyncio.sleep(0.02)
        self.assertFalse(wait_task.done(), "Timed image wait (5s) must not be cut short by text total_ms (1s)")

        # Advance to t+5.0s and wake — releases cleanly now!
        clock["now"] = 105.0
        res_img.pending.wake.set()
        self.assertEqual(await asyncio.wait_for(wait_task, 0.5), "ready")
        entries_5s = await clock_mgr.finish(res_img, ev_img)
        self.assertEqual(len(entries_5s), 1)
        self.assertEqual(res_img.pending.attachments, [img0])

        # 2. Real-time verification with scaled windows (total_ms=40ms vs image_wait_ms=150ms).
        short_policy = Policy.from_milliseconds(
            True, 20, 30, 40,
            text_enabled=False,
            image_enabled=True,
            image_mode="timed",
            image_wait_ms=150,
        )
        mgr = PrivateDebounce(log_enabled=False)
        self.addAsyncCleanup(mgr.close)

        img1 = _static_image_part("/tmp/timed-rt.png")
        ev_rt = _make_event(text="", parts=[img1], message_id="ti-rt-1")
        r_rt = mgr.reserve("t-rt", ev_rt, "", attachments=(img1,))
        self.assertEqual(await mgr.configure(r_rt, ev_rt, short_policy), "active")
        t0 = asyncio.get_running_loop().time()
        self.assertEqual(await asyncio.wait_for(mgr.wait_for_quiet(r_rt, ev_rt), 1.0), "ready")
        elapsed = asyncio.get_running_loop().time() - t0
        self.assertGreaterEqual(elapsed, 0.11, "Real-time pure image must wait image_wait_ms > total_ms")
        await mgr.finish(r_rt, ev_rt)

        # 3. Follow-up text arriving during image wait merges image + text and releases IMMEDIATELY.
        with TemporaryDirectory(prefix="companion-v2-timed-merge-") as tmp:
            f_img = _make_temp_image_file(tmp, "timed_followup.png")
            img2 = _static_image_part(f_img)
            ev_i2 = _make_event(text="", parts=[img2], message_id="ti-fu-1", temp_files=(f_img,))
            ev_t2 = _make_event(text="帮我看这张图", message_id="ti-fu-2")

            r_i2 = mgr.reserve("t-fu", ev_i2, "", attachments=(img2,))
            self.assertEqual(await mgr.configure(r_i2, ev_i2, long_policy), "active")
            wait_i2 = asyncio.create_task(mgr.wait_for_quiet(r_i2, ev_i2))
            await asyncio.sleep(0.02)
            self.assertFalse(wait_i2.done())

            r_t2 = mgr.reserve("t-fu", ev_t2, "帮我看这张图")
            self.assertIs(r_t2.pending, r_i2.pending)
            self.assertEqual(await asyncio.wait_for(wait_i2, 0.5), "superseded")
            self.assertEqual(await mgr.configure(r_t2, ev_t2, long_policy), "active")

            t_start = asyncio.get_running_loop().time()
            self.assertEqual(await asyncio.wait_for(mgr.wait_for_quiet(r_t2, ev_t2), 0.5), "ready")
            self.assertLess(
                asyncio.get_running_loop().time() - t_start,
                0.15,
                "Follow-up text with text_enabled=False must release merged image+text immediately",
            )
            entries = await mgr.finish(r_t2, ev_t2)
            self.assertEqual([item[1] for item in entries], ["", "帮我看这张图"])
            self.assertEqual(r_t2.pending.attachments, [img2])
            self.assertIn(f_img, ev_t2._temporary_local_files)
            self.assertNotIn(f_img, ev_i2._temporary_local_files)

    async def test_text_off_image_infinite_on_holds_seven_transfers_temp_files_and_drains_on_text(self):
        policy = Policy.from_milliseconds(
            True, 100, 200, 1000,
            text_enabled=False,
            image_enabled=True,
            image_mode="infinite",
        )
        mgr = PrivateDebounce(log_enabled=False)
        self.addAsyncCleanup(mgr.close)

        # Pure text with no held images bypasses immediately.
        ev_plain = _make_event(text="先随便聊一句", message_id="inf-plain-0")
        r_plain = mgr.reserve("t-inf", ev_plain, "先随便聊一句")
        self.assertEqual(await mgr.configure(r_plain, ev_plain, policy), "bypass")
        self.assertEqual(mgr.held_image_count("t-inf"), 0)

        with TemporaryDirectory(prefix="companion-v2-inf-hold-") as tmp:
            temp_paths: list[str] = []
            img_parts: list[NS] = []
            img_events: list[NS] = []

            for idx in range(1, 8):
                fpath = _make_temp_image_file(tmp, f"photo_{idx}.png")
                img = _static_image_part(fpath)
                ev = _make_event(
                    text="",
                    parts=[img],
                    message_id=f"inf-img-{idx}",
                    temp_files=(fpath,),
                )
                t0 = asyncio.get_running_loop().time()
                res = mgr.reserve("t-inf", ev, "", attachments=(img,))
                status = await mgr.configure(res, ev, policy)
                elapsed = asyncio.get_running_loop().time() - t0

                self.assertEqual(status, "held")
                self.assertLess(elapsed, 0.2, "Infinite image hold must return non-blockingly")
                self.assertEqual(mgr.held_image_count("t-inf"), idx)
                self.assertTrue(mgr.has_held_images("t-inf"))
                # Temp file detached from held event, yet still exists on disk!
                self.assertEqual(ev._untrack_log, [fpath])
                self.assertEqual(ev._temporary_local_files, set())
                self.assertTrue(Path(fpath).is_file())

                temp_paths.append(fpath)
                img_parts.append(img)
                img_events.append(ev)

            # Follow-up text drains all 7 held images in exact order and returns "bypass".
            ev_txt = _make_event(text="这七张照片帮我挑一张最好看的", message_id="inf-txt-1")
            r_txt = mgr.reserve("t-inf", ev_txt, "这七张照片帮我挑一张最好看的")
            self.assertEqual(await mgr.configure(r_txt, ev_txt, policy), "bypass")
            self.assertEqual(mgr.held_image_count("t-inf"), 0)
            self.assertFalse(mgr.has_held_images("t-inf"))

            self.assertEqual(r_txt.pending.attachments, img_parts)
            self.assertEqual([item[0] for item in r_txt.pending.entries], [*img_events, ev_txt])
            self.assertEqual(mgr.combined(r_txt), "这七张照片帮我挑一张最好看的")
            # All 7 detached temp files are reattached to the follow-up owner event!
            self.assertEqual(ev_txt._track_log, temp_paths)
            self.assertEqual(ev_txt._temporary_local_files, set(temp_paths))

    async def test_text_on_image_infinite_on_prepends_held_images_to_text_debounce_burst(self):
        policy = Policy(
            enabled=True,
            min_seconds=0.04,
            max_seconds=0.08,
            total_seconds=0.6,
            semantic_mode="off",
            text_enabled=True,
            image_enabled=True,
            image_mode="infinite",
        )
        mgr = PrivateDebounce(log_enabled=False)
        self.addAsyncCleanup(mgr.close)

        with TemporaryDirectory(prefix="companion-v2-both-on-") as tmp:
            held_imgs = []
            held_files = []
            for idx in range(1, 4):
                fpath = _make_temp_image_file(tmp, f"both_{idx}.png")
                img = _static_image_part(fpath)
                ev = _make_event(text="", parts=[img], message_id=f"both-i-{idx}", temp_files=(fpath,))
                r = mgr.reserve("t-both", ev, "", attachments=(img,))
                self.assertEqual(await mgr.configure(r, ev, policy), "held")
                held_imgs.append(img)
                held_files.append(fpath)
            self.assertEqual(mgr.held_image_count("t-both"), 3)

            # Text 1 drains held images and enters active text debounce.
            ev_t1 = _make_event(text="你看这三张", message_id="both-t-1")
            r_t1 = mgr.reserve("t-both", ev_t1, "你看这三张")
            self.assertEqual(await mgr.configure(r_t1, ev_t1, policy), "active")
            self.assertEqual(mgr.held_image_count("t-both"), 0)
            self.assertEqual(r_t1.pending.attachments, held_imgs)
            self.assertEqual(ev_t1._temporary_local_files, set(held_files))

            wait_t1 = asyncio.create_task(mgr.wait_for_quiet(r_t1, ev_t1))
            await asyncio.sleep(0.015)

            # Text 2 arrives mid-debounce -> supersedes Text 1, merges into one burst, releases once!
            ev_t2 = _make_event(text="第二张是不是最好看", message_id="both-t-2")
            r_t2 = mgr.reserve("t-both", ev_t2, "第二张是不是最好看")
            self.assertIs(r_t2.pending, r_t1.pending)
            self.assertEqual(await asyncio.wait_for(wait_t1, 0.5), "superseded")
            self.assertEqual(await mgr.configure(r_t2, ev_t2, policy), "active")
            self.assertEqual(await asyncio.wait_for(mgr.wait_for_quiet(r_t2, ev_t2), 0.5), "ready")

            entries = await mgr.finish(r_t2, ev_t2)
            self.assertEqual(len(entries), 5)
            self.assertEqual(mgr.combined(r_t2, entries), "你看这三张\n第二张是不是最好看")
            self.assertEqual(r_t2.pending.attachments, held_imgs)
            # Temp file ownership cleanly transferred from ev_t1 to final owner ev_t2.
            self.assertEqual(ev_t2._temporary_local_files, set(held_files))
            self.assertEqual(ev_t1._temporary_local_files, set())

    async def test_text_on_image_off_debounces_text_bypasses_standalone_image_and_joins_cue_trailing_image(self):
        policy = Policy(
            enabled=True,
            min_seconds=0.04,
            max_seconds=0.08,
            total_seconds=8.0,
            semantic_mode="off",
            text_enabled=True,
            image_enabled=False,
        )
        mgr = PrivateDebounce(log_enabled=False)
        self.addAsyncCleanup(mgr.close)

        # 1. Standalone pure image bypasses immediately.
        img_alone = _static_image_part("/tmp/alone.png")
        ev_alone = _make_event(text="", parts=[img_alone], message_id="toio-alone")
        r_alone = mgr.reserve("t-toio", ev_alone, "", attachments=(img_alone,))
        self.assertEqual(await mgr.configure(r_alone, ev_alone, policy), "bypass")

        # 2. Normal text burst still debounces cleanly.
        ev_a = _make_event(text="在吗", message_id="toio-a")
        ev_b = _make_event(text="聊两句", message_id="toio-b")
        r_a = mgr.reserve("t-toio", ev_a, "在吗")
        self.assertEqual(await mgr.configure(r_a, ev_a, policy), "active")
        wait_a = asyncio.create_task(mgr.wait_for_quiet(r_a, ev_a))
        await asyncio.sleep(0.015)
        r_b = mgr.reserve("t-toio", ev_b, "聊两句")
        self.assertEqual(await asyncio.wait_for(wait_a, 0.5), "superseded")
        self.assertEqual(await mgr.configure(r_b, ev_b, policy), "active")
        self.assertEqual(await asyncio.wait_for(mgr.wait_for_quiet(r_b, ev_b), 0.5), "ready")
        entries_ab = await mgr.finish(r_b, ev_b)
        self.assertEqual(mgr.combined(r_b, entries_ab), "在吗\n聊两句")

        # 3. Trailing image arriving after "等一下我发张图" joins active text burst and releases rapidly.
        ev_cue = _make_event(text="等一下我发张图", message_id="toio-cue")
        r_cue = mgr.reserve("t-toio", ev_cue, "等一下我发张图")
        self.assertEqual(await mgr.configure(r_cue, ev_cue, policy), "active")
        self.assertTrue(r_cue.pending.deferral_cue_active)
        self.assertGreaterEqual(mgr._quiet_for(r_cue.pending), 6.0)

        wait_cue = asyncio.create_task(mgr.wait_for_quiet(r_cue, ev_cue))
        await asyncio.sleep(0.015)
        self.assertFalse(wait_cue.done())

        img_promised = _static_image_part("/tmp/promised.png")
        ev_img = _make_event(text="", parts=[img_promised], message_id="toio-img")
        r_img = mgr.reserve("t-toio", ev_img, "", attachments=(img_promised,))
        self.assertIs(r_img.pending, r_cue.pending)
        self.assertFalse(r_img.pending.deferral_cue_active)
        self.assertTrue(r_img.pending.deferral_satisfied)
        self.assertEqual(await asyncio.wait_for(wait_cue, 0.5), "superseded")
        self.assertEqual(await mgr.configure(r_img, ev_img, policy), "active")

        t0 = asyncio.get_running_loop().time()
        self.assertEqual(await asyncio.wait_for(mgr.wait_for_quiet(r_img, ev_img), 0.5), "ready")
        self.assertLess(asyncio.get_running_loop().time() - t0, 0.35)
        entries_cue = await mgr.finish(r_img, ev_img)
        self.assertEqual([item[1] for item in entries_cue], ["等一下我发张图", ""])
        self.assertEqual(r_img.pending.attachments, [img_promised])

    async def test_both_switches_off_while_master_enabled_bypasses_text_and_image(self):
        policy = Policy(enabled=True, text_enabled=False, image_enabled=False)
        self.assertFalse(policy.any_active)

        # Host pattern (policy installed during configure): both return "bypass".
        mgr = PrivateDebounce(log_enabled=False)
        self.addAsyncCleanup(mgr.close)

        ev_t = _make_event(text="直接通过", message_id="bo-1")
        r_t = mgr.reserve("t-bo", ev_t, "直接通过")
        self.assertEqual(await mgr.configure(r_t, ev_t, policy), "bypass")

        img = _static_image_part("/tmp/bo.png")
        ev_i = _make_event(text="", parts=[img], message_id="bo-2")
        r_i = mgr.reserve("t-bo", ev_i, "", attachments=(img,))
        self.assertEqual(await mgr.configure(r_i, ev_i, policy), "bypass")
        self.assertEqual(mgr.held_image_count("t-bo"), 0)

        # Direct pre-configured policy pattern: reserve returns None immediately.
        direct_mgr = PrivateDebounce(policy=policy, log_enabled=False)
        self.addAsyncCleanup(direct_mgr.close)
        self.assertIsNone(direct_mgr.reserve("t-bo", ev_t, "直接通过"))
        self.assertIsNone(direct_mgr.reserve("t-bo", ev_i, "", attachments=(img,)))

    async def test_mode_switch_drains_previously_held_images_and_semantic_skipped_for_pure_image(self):
        inf_policy = Policy(
            enabled=True, text_enabled=False, image_enabled=True, image_mode="infinite",
        )
        timed_policy = Policy(
            enabled=True,
            min_seconds=0.02,
            max_seconds=0.04,
            total_seconds=0.3,
            semantic_mode="laya",
            text_enabled=True,
            image_enabled=True,
            image_mode="timed",
            image_wait_seconds=0.04,
        )
        laya_mock = NS(
            classify_turn_state=AsyncMock(return_value={"turn_state": "unfinished", "fast_path": False}),
            close=Mock(),
        )
        onnx_mock = NS(score=AsyncMock(return_value=0.1), threshold=0.5, wait_seconds=1.0, close=Mock())
        mgr = PrivateDebounce(semantic=onnx_mock, laya_semantic=laya_mock, log_enabled=False)
        self.addAsyncCleanup(mgr.close)

        # Hold 1 image under infinite mode, then switch to timed mode on 2nd image -> drains 1st and waits timed window.
        img1 = _static_image_part("/tmp/sw-1.png")
        img2 = _static_image_part("/tmp/sw-2.png")
        ev1 = _make_event(text="", parts=[img1], message_id="sw-1")
        ev2 = _make_event(text="", parts=[img2], message_id="sw-2")
        self.assertEqual(await mgr.configure(mgr.reserve("t-sw", ev1, "", attachments=(img1,)), ev1, inf_policy), "held")
        self.assertEqual(mgr.held_image_count("t-sw"), 1)

        r2 = mgr.reserve("t-sw", ev2, "", attachments=(img2,))
        self.assertEqual(await mgr.configure(r2, ev2, timed_policy), "active")
        self.assertEqual(mgr.held_image_count("t-sw"), 0)
        self.assertEqual(await asyncio.wait_for(mgr.wait_for_quiet(r2, ev2), 0.5), "ready")
        entries = await mgr.finish(r2, ev2)
        self.assertEqual(len(entries), 2)
        self.assertEqual(r2.pending.attachments, [img1, img2])
        # Neither Laya nor ONNX semantic classifier may be invoked for pure-image bursts!
        laya_mock.classify_turn_state.assert_not_awaited()
        onnx_mock.score.assert_not_awaited()

        # Hold 1 image under infinite mode, then disable image debounce -> next static image drains held on bypass.
        img3 = _static_image_part("/tmp/sw-3.png")
        img4 = _static_image_part("/tmp/sw-4.png")
        ev3 = _make_event(text="", parts=[img3], message_id="sw-3")
        ev4 = _make_event(text="", parts=[img4], message_id="sw-4")
        self.assertEqual(await mgr.configure(mgr.reserve("t-sw2", ev3, "", attachments=(img3,)), ev3, inf_policy), "held")
        img_off_policy = Policy(enabled=True, text_enabled=True, image_enabled=False)
        r4 = mgr.reserve("t-sw2", ev4, "", attachments=(img4,))
        self.assertEqual(await mgr.configure(r4, ev4, img_off_policy), "bypass")
        self.assertEqual(mgr.held_image_count("t-sw2"), 0)
        self.assertEqual(r4.pending.attachments, [img3, img4])


class StickerAndAnimatedAutoPassTests(unittest.IsolatedAsyncioTestCase):
    """Contract 3: Stickers, memes, and animated GIFs auto-pass without draining held static photos."""

    async def test_all_sticker_meme_and_animated_signals_bypass_without_draining_held_static_photos(self):
        policy = Policy(
            enabled=True,
            text_enabled=False,
            image_enabled=True,
            image_mode="infinite",
        )
        mgr = PrivateDebounce(log_enabled=False)
        self.addAsyncCleanup(mgr.close)

        with TemporaryDirectory(prefix="companion-v2-sticker-media-") as tmp:
            tmp_dir = Path(tmp)
            real_gif = _write_animated_gif(tmp_dir / "dance_anim.gif")
            real_gif_no_ext = _write_animated_gif(tmp_dir / "dance_anim_blob.img")
            real_png = _write_static_png(tmp_dir / "static_photo.png")
            real_webp = _write_static_webp(tmp_dir / "static_photo.webp")

            # Hold 2 real static photos (PNG + WebP) first — neither should be detected as animated/sticker!
            png_part = _static_image_part(real_png)
            ev_png = _make_event(
                text="",
                parts=[png_part],
                message_id="st-static-png",
                raw_message={"message": [{"type": "image", "data": {"sub_type": 0, "file": real_png}}]},
            )
            self.assertFalse(is_sticker_or_animated_image(ev_png, (png_part,)))
            r_png = mgr.reserve("t-st", ev_png, "", attachments=(png_part,))
            self.assertEqual(await mgr.configure(r_png, ev_png, policy), "held")

            webp_part = _static_image_part(real_webp)
            ev_webp = _make_event(
                text="",
                parts=[webp_part],
                message_id="st-static-webp",
                raw_message={"message": [{"type": "image", "data": {"sub_type": "0", "file": real_webp}}]},
            )
            self.assertFalse(is_sticker_or_animated_image(ev_webp, (webp_part,)))
            r_webp = mgr.reserve("t-st", ev_webp, "", attachments=(webp_part,))
            self.assertEqual(await mgr.configure(r_webp, ev_webp, policy), "held")
            self.assertEqual(mgr.held_image_count("t-st"), 2)

            # Every sticker / meme / animated GIF case MUST auto-pass AND leave the 2 held static photos intact!
            sticker_cases = [
                (
                    "onebot_raw_sub_type_1",
                    _static_image_part("/tmp/a.jpg"),
                    {"message": [{"type": "image", "data": {"sub_type": 1, "file": "a.jpg"}}]},
                ),
                (
                    "onebot_raw_emoji_id",
                    _static_image_part("/tmp/b.jpg"),
                    {"message": [{"type": "image", "data": {"emoji_id": "998877", "file": "b.jpg"}}]},
                ),
                (
                    "onebot_raw_summary_animated",
                    _static_image_part("/tmp/c.jpg"),
                    {"message": [{"type": "image", "data": {"summary": "[动画表情]", "file": "c.jpg"}}]},
                ),
                (
                    "onebot_raw_type_mface",
                    _static_image_part("/tmp/d.jpg"),
                    {"message": [{"type": "mface", "data": {"emoji_id": "123", "summary": "[商城表情]"}}]},
                ),
                (
                    "component_attr_sub_type_1",
                    _static_image_part("/tmp/e.jpg", sub_type=1),
                    {"message_id": "comp-1"},
                ),
                (
                    "component_attr_summary_meme",
                    _static_image_part("/tmp/f.jpg", summary="[表情包]"),
                    {"message_id": "comp-2"},
                ),
                (
                    "component_attr_is_sticker",
                    _static_image_part("/tmp/g.jpg", is_sticker=True),
                    {"message_id": "comp-3"},
                ),
                (
                    "gif_url",
                    NS(type="Image", file="", path="", url="https://cdn.example.test/meme.gif?v=2"),
                    {"message_id": "gif-url"},
                ),
                (
                    "gif_path",
                    _static_image_part("/tmp/local_meme.gif"),
                    {"message_id": "gif-path"},
                ),
                (
                    "data_uri_gif",
                    NS(type="Image", file=f"data:image/gif;base64,{_GIF89A_MINIMAL_B64}", path="", url=""),
                    {"message_id": "gif-data"},
                ),
                (
                    "base64_gif89a",
                    NS(type="Image", file=f"base64://{_GIF89A_MINIMAL_B64}", path="", url=""),
                    {"message_id": "gif-b64-89a"},
                ),
                (
                    "base64_gif87a",
                    NS(type="Image", file=f"base64://{_GIF87A_MINIMAL_B64}", path="", url=""),
                    {"message_id": "gif-b64-87a"},
                ),
                (
                    "real_multiframe_gif_on_disk",
                    _static_image_part(real_gif),
                    {"message_id": "gif-disk"},
                ),
                (
                    "real_multiframe_gif_no_gif_ext",
                    _static_image_part(real_gif_no_ext),
                    {"message_id": "gif-disk-noext"},
                ),
                (
                    "telegram_raw_message_sticker",
                    _static_image_part("/tmp/tg_sticker.webp"),
                    NS(message=NS(sticker=NS(file_id="CAACAgIAAxkBAAI"))),
                ),
                (
                    "mapping_raw_message_top_sticker",
                    _static_image_part("/tmp/map_sticker_top.webp"),
                    {"sticker": {"file_id": "top-sticker-1"}},
                ),
                (
                    "mapping_raw_message_nested_sticker",
                    _static_image_part("/tmp/map_sticker_nested.webp"),
                    {"message": {"sticker": {"file_id": "nested-sticker-1"}}},
                ),
            ]

            for idx, (label, part, raw_msg) in enumerate(sticker_cases, start=1):
                with self.subTest(case=label):
                    ev = _make_event(
                        text="",
                        parts=[part],
                        message_id=f"sticker-{idx}",
                        raw_message=raw_msg,
                    )
                    self.assertTrue(is_sticker_or_animated_image(ev, (part,)), f"{label} should be detected")
                    res = mgr.reserve("t-st", ev, "", attachments=(part,))
                    status = await mgr.configure(res, ev, policy)
                    self.assertEqual(status, "bypass", f"{label} must bypass infinite hold")
                    self.assertEqual(len(res.pending.entries), 1, f"{label} must not drain held photos")
                    self.assertEqual(res.pending.attachments, [part])
                    self.assertEqual(
                        mgr.held_image_count("t-st"),
                        2,
                        f"{label} must leave unrelated held static photos untouched",
                    )

            # Confirm the 2 static photos are still drained cleanly when real text finally arrives.
            ev_txt = _make_event(text="这两张静态图还在吗", message_id="st-drain")
            r_txt = mgr.reserve("t-st", ev_txt, "这两张静态图还在吗")
            self.assertEqual(await mgr.configure(r_txt, ev_txt, policy), "bypass")
            self.assertEqual(mgr.held_image_count("t-st"), 0)
            self.assertEqual(r_txt.pending.attachments, [png_part, webp_part])

            # Mixed static photo + sticker in one bubble must NOT be misclassified as pure sticker.
            mixed_sticker = _static_image_part("/tmp/mixed_s.jpg", sub_type=1)
            ev_photo_plus_sticker = _make_event(
                text="",
                parts=[png_part, mixed_sticker],
                message_id="st-mix-bubble",
                raw_message={
                    "message": [
                        {"type": "image", "data": {"sub_type": 0, "file": real_png}},
                        {"type": "image", "data": {"sub_type": 1, "file": "mixed_s.jpg"}},
                    ]
                },
            )
            self.assertFalse(is_sticker_or_animated_image(ev_photo_plus_sticker, (png_part, mixed_sticker)))

            # Two stickers in one bubble ARE recognized as pure sticker and bypass cleanly.
            sticker2 = _static_image_part("/tmp/mixed_s2.jpg", summary="[表情包]")
            ev_two_stickers = _make_event(
                text="",
                parts=[mixed_sticker, sticker2],
                message_id="st-two-stickers",
                raw_message={
                    "message": [
                        {"type": "image", "data": {"sub_type": 1, "file": "mixed_s.jpg"}},
                        {"type": "image", "data": {"summary": "[表情包]", "file": "mixed_s2.jpg"}},
                    ]
                },
            )
            self.assertTrue(is_sticker_or_animated_image(ev_two_stickers, (mixed_sticker, sticker2)))

    async def test_mixed_text_plus_image_and_reply_plus_image_drain_held_and_never_hold(self):
        policy_text_off = Policy(
            enabled=True, text_enabled=False, image_enabled=True, image_mode="infinite",
        )
        policy_text_on = Policy(
            enabled=True, min_seconds=0.02, max_seconds=0.04, total_seconds=0.3,
            semantic_mode="off", text_enabled=True, image_enabled=True, image_mode="infinite",
        )
        mgr = PrivateDebounce(log_enabled=False)
        self.addAsyncCleanup(mgr.close)

        # Case 1: Mixed text + image drains held images and does NOT hold.
        img1 = _static_image_part("/tmp/mix-1.png")
        img2 = _static_image_part("/tmp/mix-2.png")
        img3 = _static_image_part("/tmp/mix-3.png")
        for idx, img in enumerate((img1, img2), start=1):
            ev = _make_event(text="", parts=[img], message_id=f"mix-h-{idx}")
            r = mgr.reserve("t-mix", ev, "", attachments=(img,))
            self.assertEqual(await mgr.configure(r, ev, policy_text_off), "held")
        self.assertEqual(mgr.held_image_count("t-mix"), 2)

        ev_mix = _make_event(
            text="加上这张一起看",
            parts=[NS(type="Plain", text="加上这张一起看"), img3],
            message_id="mix-3",
        )
        r_mix = mgr.reserve("t-mix", ev_mix, "加上这张一起看", attachments=(img3,))
        self.assertEqual(await mgr.configure(r_mix, ev_mix, policy_text_off), "bypass")
        self.assertEqual(mgr.held_image_count("t-mix"), 0)
        self.assertEqual(r_mix.pending.attachments, [img1, img2, img3])
        self.assertEqual(mgr.combined(r_mix), "加上这张一起看")

        # Case 2: Reply + image drains held images and does NOT hold (both text_off and text_on).
        for label, pol, expected_status in (
            ("reply_img_text_off", policy_text_off, "bypass"),
            ("reply_img_text_on", policy_text_on, "active"),
        ):
            with self.subTest(case=label):
                key = f"t-{label}"
                h_img = _static_image_part(f"/tmp/{label}-held.png")
                ev_h = _make_event(text="", parts=[h_img], message_id=f"{label}-h")
                r_h = mgr.reserve(key, ev_h, "", attachments=(h_img,))
                self.assertEqual(await mgr.configure(r_h, ev_h, pol), "held")
                self.assertEqual(mgr.held_image_count(key), 1)

                quote = NS(type="Reply", id="q-1", chain=[NS(type="Plain", text="之前那句")])
                r_img = _static_image_part(f"/tmp/{label}-reply.png")
                ev_rep = _make_event(text="", parts=[quote, r_img], message_id=f"{label}-rep")
                res_rep = mgr.reserve(key, ev_rep, "", attachments=(quote, r_img))
                status = await mgr.configure(res_rep, ev_rep, pol)
                self.assertEqual(status, expected_status)
                self.assertEqual(mgr.held_image_count(key), 0)
                self.assertEqual(res_rep.pending.attachments, [h_img, quote, r_img])
                if status == "active":
                    self.assertEqual(await asyncio.wait_for(mgr.wait_for_quiet(res_rep, ev_rep), 0.5), "ready")
                    await mgr.finish(res_rep, ev_rep)


class ImageCapAutoFlushTests(unittest.IsolatedAsyncioTestCase):
    """Contract 4: MAX_INPUT_IMAGES = 8 auto-flush, overflow retention, and mixed-bubble cap."""

    async def test_seven_held_plus_eighth_image_auto_flushes_immediately_in_order(self):
        self.assertEqual(MAX_INPUT_IMAGES, 8)
        policy = Policy(
            enabled=True,
            min_seconds=10.0,
            max_seconds=20.0,
            total_seconds=60.0,
            text_enabled=False,
            image_enabled=True,
            image_mode="infinite",
            image_wait_seconds=30.0,
        )
        mgr = PrivateDebounce(log_enabled=False)
        self.addAsyncCleanup(mgr.close)

        with TemporaryDirectory(prefix="companion-v2-cap8-") as tmp:
            imgs = []
            files = []
            events = []
            for idx in range(1, 8):
                fp = _make_temp_image_file(tmp, f"cap_{idx}.png")
                img = _static_image_part(fp)
                ev = _make_event(text="", parts=[img], message_id=f"cap-{idx}", temp_files=(fp,))
                r = mgr.reserve("t-cap", ev, "", attachments=(img,))
                self.assertEqual(await mgr.configure(r, ev, policy), "held")
                imgs.append(img)
                files.append(fp)
                events.append(ev)
            self.assertEqual(mgr.held_image_count("t-cap"), 7)

            fp8 = _make_temp_image_file(tmp, "cap_8.png")
            img8 = _static_image_part(fp8)
            ev8 = _make_event(text="", parts=[img8], message_id="cap-8", temp_files=(fp8,))
            r8 = mgr.reserve("t-cap", ev8, "", attachments=(img8,))
            status = await mgr.configure(r8, ev8, policy)

            self.assertEqual(status, "active")
            self.assertTrue(r8.pending.force_ready)
            self.assertEqual(mgr.held_image_count("t-cap"), 0)

            t0 = asyncio.get_running_loop().time()
            self.assertEqual(await asyncio.wait_for(mgr.wait_for_quiet(r8, ev8), 0.5), "ready")
            self.assertLess(asyncio.get_running_loop().time() - t0, 0.15)

            entries = await mgr.finish(r8, ev8)
            self.assertEqual([item[0] for item in entries], [*events, ev8])
            self.assertEqual(r8.pending.attachments, [*imgs, img8])
            self.assertEqual(len(r8.pending.attachments), MAX_INPUT_IMAGES)
            # All 7 held temp files reattached onto ev8 alongside fp8.
            self.assertEqual(ev8._temporary_local_files, {*files, fp8})

    async def test_overflow_seven_held_plus_two_image_bubble_flushes_eight_and_retains_ninth(self):
        policy = Policy(
            enabled=True, text_enabled=False, image_enabled=True, image_mode="infinite",
        )
        mgr = PrivateDebounce(log_enabled=False)
        self.addAsyncCleanup(mgr.close)

        with TemporaryDirectory(prefix="companion-v2-overflow-") as tmp:
            imgs = []
            files = []
            for idx in range(1, 8):
                fp = _make_temp_image_file(tmp, f"ov_{idx}.png")
                img = _static_image_part(fp)
                ev = _make_event(text="", parts=[img], message_id=f"ov-{idx}", temp_files=(fp,))
                r = mgr.reserve("t-ov", ev, "", attachments=(img,))
                self.assertEqual(await mgr.configure(r, ev, policy), "held")
                imgs.append(img)
                files.append(fp)

            fp8 = _make_temp_image_file(tmp, "ov_8.png")
            fp9 = _make_temp_image_file(tmp, "ov_9.png")
            img8 = _static_image_part(fp8)
            img9 = _static_image_part(fp9)
            ev_pair = _make_event(
                text="",
                parts=[img8, img9],
                message_id="ov-pair",
                temp_files=(fp8, fp9),
            )
            r_pair = mgr.reserve("t-ov", ev_pair, "", attachments=(img8, img9))
            self.assertEqual(await mgr.configure(r_pair, ev_pair, policy), "active")
            self.assertTrue(r_pair.pending.force_ready)
            self.assertEqual(await asyncio.wait_for(mgr.wait_for_quiet(r_pair, ev_pair), 0.5), "ready")

            entries = await mgr.finish(r_pair, ev_pair)
            self.assertEqual(len(entries), 8)
            self.assertEqual(r_pair.pending.attachments, [*imgs, img8])
            self.assertEqual(len(r_pair.pending.attachments), MAX_INPUT_IMAGES)

            # 9th image is retained in _held_images; its temp file is detached from ev_pair and preserved.
            self.assertEqual(mgr.held_image_count("t-ov"), 1)
            self.assertIn(fp8, ev_pair._temporary_local_files)
            self.assertNotIn(fp9, ev_pair._temporary_local_files)
            self.assertTrue(Path(fp9).is_file())

            # Subsequent text drains the retained 9th image cleanly.
            ev_next = _make_event(text="最后这一张", message_id="ov-next")
            r_next = mgr.reserve("t-ov", ev_next, "最后这一张")
            self.assertEqual(await mgr.configure(r_next, ev_next, policy), "bypass")
            self.assertEqual(mgr.held_image_count("t-ov"), 0)
            self.assertEqual(r_next.pending.attachments, [img9])
            self.assertIn(fp9, ev_next._temporary_local_files)

    async def test_six_held_plus_mixed_text_with_three_images_keeps_three_incoming_and_five_held(self):
        policy = Policy(
            enabled=True, text_enabled=False, image_enabled=True, image_mode="infinite",
        )
        mgr = PrivateDebounce(log_enabled=False)
        self.addAsyncCleanup(mgr.close)

        with TemporaryDirectory(prefix="companion-v2-mixcap-") as tmp:
            held_imgs = []
            held_files = []
            for idx in range(1, 7):
                fp = _make_temp_image_file(tmp, f"mc_{idx}.png")
                img = _static_image_part(fp)
                ev = _make_event(text="", parts=[img], message_id=f"mc-{idx}", temp_files=(fp,))
                r = mgr.reserve("t-mc", ev, "", attachments=(img,))
                self.assertEqual(await mgr.configure(r, ev, policy), "held")
                held_imgs.append(img)
                held_files.append(fp)
            self.assertEqual(mgr.held_image_count("t-mc"), 6)

            in_files = [_make_temp_image_file(tmp, f"mc_in_{i}.png") for i in range(1, 4)]
            in_imgs = [_static_image_part(fp) for fp in in_files]
            ev_mix = _make_event(
                text="请一起看这些图",
                parts=[NS(type="Plain", text="请一起看这些图"), *in_imgs],
                message_id="mc-mix",
                temp_files=in_files,
            )
            r_mix = mgr.reserve("t-mc", ev_mix, "请一起看这些图", attachments=in_imgs)
            self.assertEqual(await mgr.configure(r_mix, ev_mix, policy), "bypass")
            self.assertEqual(mgr.held_image_count("t-mc"), 0)

            self.assertEqual(len(r_mix.pending.attachments), MAX_INPUT_IMAGES)
            self.assertEqual(r_mix.pending.attachments, [*held_imgs[:5], *in_imgs])
            # Carried 5 held files are tracked on owner; dropped 6th held file is cleaned up from disk.
            for fp in held_files[:5]:
                self.assertIn(fp, ev_mix._temporary_local_files)
                self.assertTrue(Path(fp).is_file())
            self.assertNotIn(held_files[5], ev_mix._temporary_local_files)
            self.assertFalse(Path(held_files[5]).exists())


class ConcurrencyAndRaceTests(unittest.IsolatedAsyncioTestCase):
    """Contract 5: Concurrent arrivals while state == 'collecting'."""

    async def test_two_static_images_concurrent_while_collecting_both_held_as_separate_entries(self):
        policy = Policy(
            enabled=True, text_enabled=False, image_enabled=True, image_mode="infinite",
        )
        for owner_configures_first in (False, True):
            with self.subTest(owner_configures_first=owner_configures_first):
                mgr = PrivateDebounce(log_enabled=False)
                self.addAsyncCleanup(mgr.close)
                with TemporaryDirectory(prefix="companion-v2-conc-img-") as tmp:
                    fp1 = _make_temp_image_file(tmp, "c1.png")
                    fp2 = _make_temp_image_file(tmp, "c2.png")
                    img1 = _static_image_part(fp1)
                    img2 = _static_image_part(fp2)
                    ev1 = _make_event(text="", parts=[img1], message_id="conc-i-1", temp_files=(fp1,))
                    ev2 = _make_event(text="", parts=[img2], message_id="conc-i-2", temp_files=(fp2,))

                    # Both reserve synchronously while state == "collecting".
                    r1 = mgr.reserve("t-ci", ev1, "", attachments=(img1,))
                    r2 = mgr.reserve("t-ci", ev2, "", attachments=(img2,))
                    self.assertIs(r1.pending, r2.pending)
                    self.assertEqual(r1.pending.state, "collecting")

                    if owner_configures_first:
                        s2 = await mgr.configure(r2, ev2, policy)
                        s1 = await mgr.configure(r1, ev1, policy)
                    else:
                        s1_init = await mgr.configure(r1, ev1, policy)
                        self.assertEqual(s1_init, "configuring")
                        waiter1 = asyncio.create_task(mgr.wait_for_resolution(r1, ev1))
                        await asyncio.sleep(0.01)
                        s2 = await mgr.configure(r2, ev2, policy)
                        s1 = await asyncio.wait_for(waiter1, 0.5)

                    self.assertEqual(s1, "held")
                    self.assertEqual(s2, "held")
                    self.assertEqual(mgr.held_image_count("t-ci"), 2)

                    slot = mgr._held_images["t-ci"]
                    self.assertEqual(len(slot.entries), 2)
                    self.assertEqual([e.message_id for e in slot.entries], ["conc-i-1", "conc-i-2"])
                    self.assertEqual(slot.entries[0].temp_files, (fp1,))
                    self.assertEqual(slot.entries[1].temp_files, (fp2,))
                    self.assertEqual(ev1._temporary_local_files, set())
                    self.assertEqual(ev2._temporary_local_files, set())

                    # Recalling only conc-i-1 leaves conc-i-2 intact!
                    self.assertEqual(mgr.remove_recalled_held_image("conc-i-1", target_key="t-ci"), 1)
                    self.assertEqual(mgr.held_image_count("t-ci"), 1)
                    self.assertFalse(Path(fp1).exists())
                    self.assertTrue(Path(fp2).is_file())

    async def test_two_texts_concurrent_while_collecting_text_off_and_held_images_no_duplicate_reply(self):
        policy = Policy(
            enabled=True, text_enabled=False, image_enabled=True, image_mode="infinite",
        )
        for owner_configures_first in (False, True):
            with self.subTest(owner_configures_first=owner_configures_first):
                mgr = PrivateDebounce(log_enabled=False)
                self.addAsyncCleanup(mgr.close)

                # Pre-hold 2 static images.
                img1 = _static_image_part("/tmp/ct-1.png")
                img2 = _static_image_part("/tmp/ct-2.png")
                ev_i1 = _make_event(text="", parts=[img1], message_id="ct-i-1")
                ev_i2 = _make_event(text="", parts=[img2], message_id="ct-i-2")
                self.assertEqual(await mgr.configure(mgr.reserve("t-ct", ev_i1, "", attachments=(img1,)), ev_i1, policy), "held")
                self.assertEqual(await mgr.configure(mgr.reserve("t-ct", ev_i2, "", attachments=(img2,)), ev_i2, policy), "held")
                self.assertEqual(mgr.held_image_count("t-ct"), 2)

                # Two text messages arrive concurrently while state == "collecting".
                ev_t1 = _make_event(text="第一句", message_id="ct-t-1")
                ev_t2 = _make_event(text="第二句", message_id="ct-t-2")
                r1 = mgr.reserve("t-ct", ev_t1, "第一句")
                r2 = mgr.reserve("t-ct", ev_t2, "第二句")
                self.assertIs(r1.pending, r2.pending)
                self.assertEqual(r1.pending.state, "collecting")

                if owner_configures_first:
                    s2 = await mgr.configure(r2, ev_t2, policy)
                    s1 = await mgr.configure(r1, ev_t1, policy)
                else:
                    s1_init = await mgr.configure(r1, ev_t1, policy)
                    self.assertEqual(s1_init, "configuring")
                    waiter1 = asyncio.create_task(mgr.wait_for_resolution(r1, ev_t1))
                    await asyncio.sleep(0.01)
                    s2 = await mgr.configure(r2, ev_t2, policy)
                    s1 = await asyncio.wait_for(waiter1, 0.5)

                # Owner gets "bypass" carrying held images + both texts; non-owner gets "superseded"!
                self.assertEqual(s2, "bypass")
                self.assertEqual(s1, "superseded")
                self.assertEqual(mgr.held_image_count("t-ct"), 0)
                self.assertEqual(r2.pending.attachments, [img1, img2])
                self.assertEqual(mgr.combined(r2), "第一句\n第二句")
                self.assertEqual(
                    [item[0] for item in r2.pending.entries],
                    [ev_i1, ev_i2, ev_t1, ev_t2],
                )

    async def test_preconfigured_infinite_policy_concurrent_hold_detaches_temp_files_without_leak(self):
        policy = Policy(
            enabled=True, text_enabled=False, image_enabled=True, image_mode="infinite",
        )
        mgr = PrivateDebounce(policy=policy, log_enabled=False)
        self.addAsyncCleanup(mgr.close)

        with TemporaryDirectory(prefix="companion-v2-precfg-hold-") as tmp:
            fp1 = _make_temp_image_file(tmp, "pc1.png")
            fp2 = _make_temp_image_file(tmp, "pc2.png")
            img1 = _static_image_part(fp1)
            img2 = _static_image_part(fp2)
            ev1 = _make_event(text="", parts=[img1], message_id="pc-1", temp_files=(fp1,))
            ev2 = _make_event(text="", parts=[img2], message_id="pc-2", temp_files=(fp2,))

            r1 = mgr.reserve("t-pc", ev1, "", attachments=(img1,))
            r2 = mgr.reserve("t-pc", ev2, "", attachments=(img2,))
            self.assertIs(r1.pending, r2.pending)
            # Before configure(), eager temp-file transfer must NOT have moved fp1 onto ev2.
            self.assertEqual(ev1._temporary_local_files, {fp1})
            self.assertEqual(ev2._temporary_local_files, {fp2})

            self.assertEqual(await mgr.configure(r2, ev2, policy), "held")
            self.assertEqual(await mgr.configure(r1, ev1, policy), "held")
            self.assertEqual(mgr.held_image_count("t-pc"), 2)
            self.assertEqual(ev1._temporary_local_files, set())
            self.assertEqual(ev2._temporary_local_files, set())
            slot = mgr._held_images["t-pc"]
            self.assertEqual(slot.entries[0].temp_files, (fp1,))
            self.assertEqual(slot.entries[1].temp_files, (fp2,))

            ev_txt = _make_event(text="合并两张图", message_id="pc-txt")
            r_txt = mgr.reserve("t-pc", ev_txt, "合并两张图")
            self.assertEqual(await mgr.configure(r_txt, ev_txt, policy), "bypass")
            self.assertEqual(ev_txt._temporary_local_files, {fp1, fp2})

    async def test_sticker_and_static_photo_collision_while_collecting_both_orders(self):
        policy = Policy(
            enabled=True, text_enabled=False, image_enabled=True, image_mode="infinite",
        )
        mgr = PrivateDebounce(log_enabled=False)
        self.addAsyncCleanup(mgr.close)

        # Order A: static photo reserves first while collecting, then pure sticker arrives -> sticker returns None.
        photo_a = _static_image_part("/tmp/col_a.png")
        sticker_a = _static_image_part("/tmp/col_a.gif", sub_type=1)
        ev_photo_a = _make_event(text="", parts=[photo_a], message_id="col-pa")
        ev_sticker_a = _make_event(text="", parts=[sticker_a], message_id="col-sa")

        r_pa = mgr.reserve("t-col-a", ev_photo_a, "", attachments=(photo_a,))
        self.assertIsNotNone(r_pa)
        self.assertIsNone(mgr.reserve("t-col-a", ev_sticker_a, "", attachments=(sticker_a,)))
        self.assertEqual(await mgr.configure(r_pa, ev_photo_a, policy), "held")
        self.assertEqual(mgr.held_image_count("t-col-a"), 1)
        self.assertEqual([e.message_id for e in mgr._held_images["t-col-a"].entries], ["col-pa"])

        # Order B: pure sticker reserves first while collecting, then static photo arrives ->
        # sticker is released as "bypass" and static photo gets a fresh pending that holds cleanly.
        sticker_b = _static_image_part("/tmp/col_b.gif", summary="[动画表情]")
        photo_b = _static_image_part("/tmp/col_b.png")
        ev_sticker_b = _make_event(text="", parts=[sticker_b], message_id="col-sb")
        ev_photo_b = _make_event(text="", parts=[photo_b], message_id="col-pb")

        r_sb = mgr.reserve("t-col-b", ev_sticker_b, "", attachments=(sticker_b,))
        r_pb = mgr.reserve("t-col-b", ev_photo_b, "", attachments=(photo_b,))
        self.assertIsNotNone(r_pb)
        self.assertIsNot(r_pb.pending, r_sb.pending)
        self.assertEqual(await mgr.configure(r_sb, ev_sticker_b, policy), "bypass")
        self.assertEqual(await mgr.configure(r_pb, ev_photo_b, policy), "held")
        self.assertEqual(mgr.held_image_count("t-col-b"), 1)
        self.assertEqual([e.message_id for e in mgr._held_images["t-col-b"].entries], ["col-pb"])


class RecallResetShutdownAndMainE2ETests(unittest.IsolatedAsyncioTestCase):
    """Contract 6: Recall, reset, shutdown cleanup + end-to-end main.py plugin harness."""

    def _build_plugin(self, *, policy: Policy):
        from tests.test_main_no_reply import ENTRY
        from companion_v2.execution.models import TaskContext
        from companion_v2.foundation.refs import AudienceRef
        from companion_v2.identity_policy.models import (
            AuthenticatedHostPrincipal,
            ResolvedIdentity,
            RoleBinding,
        )

        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        plugin._imports_retired = True
        plugin._core_followup_guard = CoreReplyFollowUpGuard(
            active_runners_getter=lambda: {},
            host_serializes_media=False,
        )
        plugin._private_debounce = ENTRY.PrivateDebounce(log_enabled=False)
        plugin._laya_service_for_event = lambda _ev: None

        target = NS(key="priv-img-key", target_id="priv-img-target", group_id="")
        scope = ScopeRef(
            installation_id="inst",
            platform="onebot_qq",
            kind=ScopeKind.PRIVATE,
            native_scope_id="u-img",
            bot_id="bot-1",
            account_id="100",
            conversation_id="conv-img",
            session_id="u-img",
        )
        principal = AuthenticatedHostPrincipal(
            installation_id="inst",
            host_id="host",
            platform="onebot_qq",
            native_account_id="u-img",
        )
        subject = SubjectRef("inst", SubjectKind.HUMAN, "u-img")
        role = SubjectRef("inst", SubjectKind.BOT, "role-1")
        context = TaskContext(
            actor=ResolvedIdentity(
                principal=principal,
                subject=subject,
                binding_id="b-1",
                binding_revision=1,
                policy_revision=1,
            ),
            role_binding=RoleBinding(scope=scope, role=role, revision=1),
            audience=AudienceRef(scope=scope, recipients=(subject,)),
        )

        async def prepare_core_reply_context(event, _target, **_kwargs):
            return Outcome.success(NS(
                context=context,
                debounce=policy,
                text=event.message_str,
                recent_dialogue=(),
                prewarm=None,
            ))

        async def prepare_core_reply(event, _target, **_kwargs):
            msg_id = str(getattr(event.message_obj, "message_id", "evt"))
            return Outcome.success({
                "context": context,
                "instruction": "companion persona",
                "prompt_instruction": "reply naturally",
                "stable_prompt_instruction": "stable persona",
                "target_id": target.target_id,
                "channel": "private",
                "event_id": msg_id,
                "turn_id": f"core-reply:{msg_id}",
                "text": event.message_str,
            })

        settings = NS(
            enabled=True,
            private_target=lambda platform, account, peer: (
                target if (platform, account, peer) == ("onebot_qq", "100", "u-img") else None
            ),
            effective_private_target=lambda raw: raw,
        )
        plugin.staging = NS(
            runtime=None,
            now=lambda: datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone.utc),
            claims=lambda _event: True,
            target_for_event=lambda _event: target,
            settings=settings,
            session=NS(
                profile=NS(target=target),
                application=None,
                core_reply_observations=NS(phase=lambda *_a, **_kw: None, submit=None),
            ),
            session_topology=NS(
                reply_enabled=AsyncMock(return_value=True),
                schedule_observe=Mock(),
            ),
            prepare_core_reply_context=AsyncMock(side_effect=prepare_core_reply_context),
            prepare_core_reply=AsyncMock(side_effect=prepare_core_reply),
            authorize_core_reply=AsyncMock(return_value=Outcome.success(True)),
            receive_notice=AsyncMock(return_value=None),
            observe_context_reset=AsyncMock(return_value=Outcome.success({"handled": False})),
            terminate=AsyncMock(),
        )
        plugin._record_no_reply = Mock()
        return ENTRY, plugin, target

    def _make_e2e_event(
        self,
        *,
        text: str = "",
        components: list | None = None,
        message_id: str = "e2e-1",
        raw_message=None,
        temp_files: tuple[str, ...] | list[str] = (),
    ):
        from astrbot.core.message.components import Plain
        from tests.test_core_reply_followup_guard import _stub_event

        comps = list(components) if components is not None else ([Plain(text=text)] if text else [])
        ev = _stub_event(
            text=text,
            components=comps,
            umo="onebot_qq:FriendMessage:u-img",
            sender_id="u-img",
            channel="private",
            message_id=message_id,
        )
        ev.platform_meta = NS(id="onebot_qq", name="aiocqhttp")
        ev.message_obj.self_id = "100"
        if raw_message is not None:
            ev.message_obj.raw_message = raw_message
        ev.set_extra("parsed_message_str", text)

        tracked: set[str] = set(temp_files)
        ev._temporary_local_files = tracked
        ev._track_log = []
        ev._untrack_log = []

        def track_temporary_local_file(path: str):
            tracked.add(path)
            ev._track_log.append(path)

        def untrack_temporary_local_file(path: str):
            tracked.discard(path)
            ev._untrack_log.append(path)

        ev.track_temporary_local_file = track_temporary_local_file
        ev.untrack_temporary_local_file = untrack_temporary_local_file
        return ev

    async def test_remove_recalled_held_image_selective_empty_nonmatching_wrong_target_and_scope(self):
        policy = Policy(enabled=True, text_enabled=False, image_enabled=True, image_mode="infinite")
        mgr = PrivateDebounce(log_enabled=False)
        self.addAsyncCleanup(mgr.close)

        with TemporaryDirectory(prefix="companion-v2-recall-unit-") as tmp:
            f1 = _make_temp_image_file(tmp, "r1.png")
            f2 = _make_temp_image_file(tmp, "r2.png")
            f3 = _make_temp_image_file(tmp, "r3.png")
            fb1 = _make_temp_image_file(tmp, "rb1.png")

            for mid, fp in (("msg-1", f1), ("msg-2", f2), ("msg-3", f3)):
                img = _static_image_part(fp)
                ev = _make_event(
                    text="", parts=[img], message_id=mid, temp_files=(fp,),
                    platform_id="onebot_qq", self_id="100", sender_id="u-A",
                )
                self.assertEqual(await mgr.configure(mgr.reserve("target-A", ev, "", attachments=(img,)), ev, policy), "held")

            img_b = _static_image_part(fb1)
            ev_b = _make_event(
                text="", parts=[img_b], message_id="msg-1", temp_files=(fb1,),
                platform_id="onebot_qq", self_id="100", sender_id="u-B",
            )
            self.assertEqual(await mgr.configure(mgr.reserve("target-B", ev_b, "", attachments=(img_b,)), ev_b, policy), "held")

            # Non-matching message_id / empty id / wrong target leave held images intact.
            self.assertEqual(mgr.remove_recalled_held_image("msg-999", target_key="target-A"), 0)
            self.assertEqual(mgr.remove_recalled_held_image(None, target_key="target-A"), 0)
            self.assertEqual(mgr.remove_recalled_held_image("msg-1", target_key="target-C"), 0)
            self.assertEqual(mgr.held_image_count("target-A"), 3)
            self.assertEqual(mgr.held_image_count("target-B"), 1)

            # Recall only msg-2 on target-A -> removes only msg-2 and deletes f2.
            self.assertEqual(mgr.remove_recalled_held_image("msg-2", target_key="target-A"), 1)
            self.assertFalse(Path(f2).exists())
            self.assertTrue(Path(f1).is_file())
            self.assertTrue(Path(f3).is_file())
            self.assertEqual(mgr.held_image_count("target-A"), 2)

            # Recall msg-1 on target-A -> deletes f1, leaves target-B's msg-1 (fb1) intact!
            self.assertEqual(mgr.remove_recalled_held_image("msg-1", target_key="target-A"), 1)
            self.assertFalse(Path(f1).exists())
            self.assertTrue(Path(fb1).is_file())
            self.assertEqual(mgr.held_image_count("target-B"), 1)

            # Recall last remaining image msg-3 via scope_key fallback -> empties target-A slot completely.
            self.assertEqual(
                mgr.remove_recalled_held_image("msg-3", scope_key=("onebot_qq", "100", "u-A")),
                1,
            )
            self.assertFalse(Path(f3).exists())
            self.assertNotIn("target-A", mgr._held_images)
            self.assertEqual(mgr.held_image_count("target-A"), 0)
            self.assertEqual(mgr.held_image_count("target-B"), 1)

            # Empty/whitespace message_obj.message_id falls back to raw_message['message_id'] for recall.
            f_fallback = _make_temp_image_file(tmp, "r_fallback.png")
            img_fb = _static_image_part(f_fallback)
            ev_fb = _make_event(
                text="",
                parts=[img_fb],
                message_id="   ",
                raw_message={"message_id": "raw-fb-99"},
                temp_files=(f_fallback,),
            )
            self.assertEqual(
                await mgr.configure(mgr.reserve("target-FB", ev_fb, "", attachments=(img_fb,)), ev_fb, policy),
                "held",
            )
            self.assertEqual(mgr.remove_recalled_held_image("raw-fb-99", target_key="target-FB"), 1)
            self.assertEqual(mgr.held_image_count("target-FB"), 0)
            self.assertFalse(Path(f_fallback).exists())

    async def test_clear_held_images_and_close_clean_up_detached_temp_files(self):
        policy = Policy(enabled=True, text_enabled=False, image_enabled=True, image_mode="infinite")
        mgr = PrivateDebounce(log_enabled=False)

        with TemporaryDirectory(prefix="companion-v2-clear-close-") as tmp:
            f1 = _make_temp_image_file(tmp, "cc1.png")
            f2 = _make_temp_image_file(tmp, "cc2.png")
            f3 = _make_temp_image_file(tmp, "cc3.png")
            f4 = _make_temp_image_file(tmp, "cc4.png")

            for key, pairs in (("target-A", (("a1", f1), ("a2", f2))), ("target-B", (("b1", f3), ("b2", f4)))):
                for mid, fp in pairs:
                    img = _static_image_part(fp)
                    ev = _make_event(text="", parts=[img], message_id=mid, temp_files=(fp,))
                    self.assertEqual(await mgr.configure(mgr.reserve(key, ev, "", attachments=(img,)), ev, policy), "held")

            self.assertEqual(mgr.clear_held_images("target-A"), 2)
            self.assertEqual(mgr.clear_held_images("target-A"), 0)
            self.assertEqual(mgr.held_image_count("target-A"), 0)
            self.assertFalse(Path(f1).exists())
            self.assertFalse(Path(f2).exists())
            self.assertTrue(Path(f3).is_file())
            self.assertTrue(Path(f4).is_file())

            await mgr.close()
            self.assertTrue(mgr.closed)
            self.assertEqual(mgr.held_image_count("target-B"), 0)
            self.assertFalse(Path(f3).exists())
            self.assertFalse(Path(f4).exists())

    async def test_main_e2e_held_suppresses_reply_sticker_passes_and_text_carries_held_images(self):
        from astrbot.core.message.components import Image, Plain

        policy = Policy(enabled=True, text_enabled=False, image_enabled=True, image_mode="infinite")
        _ENTRY, plugin, target = self._build_plugin(policy=policy)
        self.addAsyncCleanup(plugin._private_debounce.close)

        with TemporaryDirectory(prefix="companion-v2-e2e-hold-") as tmp:
            f1 = _make_temp_image_file(tmp, "e2e_1.png")
            f2 = _make_temp_image_file(tmp, "e2e_2.png")
            img1 = Image(file=f1, url="")
            img2 = Image(file=f2, url="")
            ev1 = self._make_e2e_event(text="", components=[img1], message_id="e2e-i-1", temp_files=(f1,))
            ev2 = self._make_e2e_event(text="", components=[img2], message_id="e2e-i-2", temp_files=(f2,))

            # 1. Static photos are held: default reply suppressed with private_image_debounce_held, expected=False.
            await plugin.receive_companion_message(ev1)
            await plugin.receive_companion_message(ev2)

            self.assertTrue(ev1.call_llm)
            self.assertTrue(ev2.call_llm)
            plugin.staging.prepare_core_reply.assert_not_awaited()
            self.assertEqual(plugin._private_debounce.held_image_count(target.target_id), 2)
            self.assertEqual(plugin._record_no_reply.call_count, 2)
            for call in plugin._record_no_reply.call_args_list:
                self.assertEqual(call.args[1], "private_image_debounce_held")
                self.assertIs(call.kwargs.get("expected"), False)

            # 2. Animated sticker bypasses immediately without draining the 2 held static photos.
            sticker = Image(file="/tmp/e2e_sticker.gif", url="https://cdn.example.test/laugh.gif")
            ev_sticker = self._make_e2e_event(text="", components=[sticker], message_id="e2e-st-1")
            await plugin.receive_companion_message(ev_sticker)
            self.assertFalse(ev_sticker.call_llm)
            self.assertEqual(plugin.staging.prepare_core_reply.await_count, 1)
            self.assertEqual(plugin._private_debounce.held_image_count(target.target_id), 2)
            # Finish sticker's turn windows before sending follow-up text.
            plugin._finish_private_followup_event(ev_sticker, reason="done")
            plugin._finish_private_turn_lifecycle(ev_sticker)
            plugin._core_reply_followup_guard().finish_turn(ev_sticker)

            # 3. Follow-up text drains both held images onto ev_txt.message_obj.message and starts LLM turn.
            ev_txt = self._make_e2e_event(text="看看这两张图", message_id="e2e-t-1")
            await plugin.receive_companion_message(ev_txt)

            self.assertFalse(ev_txt.call_llm)
            self.assertFalse(ev_txt.is_stopped())
            self.assertEqual(plugin.staging.prepare_core_reply.await_count, 2)
            self.assertEqual(plugin._private_debounce.held_image_count(target.target_id), 0)
            self.assertEqual(ev_txt.message_str, "看看这两张图")
            attached_images = [part for part in ev_txt.message_obj.message if isinstance(part, Image)]
            self.assertEqual(attached_images, [img1, img2])
            self.assertTrue(any(isinstance(part, Plain) and part.text == "看看这两张图" for part in ev_txt.message_obj.message))
            self.assertEqual(ev_txt._temporary_local_files, {f1, f2})

            # Finish text turn and verify 8-image auto-flush end-to-end through main.py!
            plugin._finish_private_followup_event(ev_txt, reason="done")
            plugin._finish_private_turn_lifecycle(ev_txt)
            plugin._core_reply_followup_guard().finish_turn(ev_txt)

            cap_imgs = []
            for idx in range(1, 9):
                fp = _make_temp_image_file(tmp, f"e2e_cap_{idx}.png")
                part = Image(file=fp, url="")
                cap_imgs.append(part)
                ev_c = self._make_e2e_event(text="", components=[part], message_id=f"e2e-cap-{idx}", temp_files=(fp,))
                await plugin.receive_companion_message(ev_c)
                if idx < 8:
                    self.assertTrue(ev_c.call_llm)
                    self.assertEqual(plugin.staging.prepare_core_reply.await_count, 2)
                else:
                    self.assertFalse(ev_c.call_llm)
                    self.assertEqual(plugin.staging.prepare_core_reply.await_count, 3)
                    self.assertEqual(
                        [p for p in ev_c.message_obj.message if isinstance(p, Image)],
                        cap_imgs,
                    )
                    self.assertEqual(plugin._private_debounce.held_image_count(target.target_id), 0)

    async def test_main_e2e_observe_companion_recall_and_receive_notice_extra_remove_held_image(self):
        from astrbot.core.message.components import Image

        policy = Policy(enabled=True, text_enabled=False, image_enabled=True, image_mode="infinite")
        _ENTRY, plugin, target = self._build_plugin(policy=policy)
        self.addAsyncCleanup(plugin._private_debounce.close)

        # Also verify astrbot_host.recalls.receive_notice sets _companion_v2_authenticated_recall!
        recall_record = MessageRecall(
            "inst", "onebot_qq", "bot-1", "100", ScopeKind.PRIVATE, "u-img", "e2e-rec-1", "u-img",
        )
        fake_ctrl = NS(
            _control_lock=asyncio.Lock(),
            now=lambda: NOW,
            session=NS(application=NS(platform_recall=Mock(return_value=Outcome.success({})))),
        )
        notice_ev = _make_event(
            text="",
            parts=(),
            message_id="notice-uuid-1",
            raw_message={"post_type": "notice", "notice_type": "friend_recall", "message_id": 1001},
        )
        with patch.object(host_recalls, "capture_recall", return_value=recall_record), \
             patch("astrbot_host.core_reply.abort_active_core_reply", return_value=0), \
             patch.object(host_recalls, "_notify_external_memory_recall", AsyncMock(return_value=False)):
            notice_outcome = await host_recalls.receive_notice(fake_ctrl, notice_ev)
        self.assertIsNone(notice_outcome.failure)
        self.assertIs(notice_ev.get_extra("_companion_v2_authenticated_recall"), recall_record)

        with TemporaryDirectory(prefix="companion-v2-e2e-recall-") as tmp:
            f1 = _make_temp_image_file(tmp, "rec_1.png")
            f2 = _make_temp_image_file(tmp, "rec_2.png")
            img1 = Image(file=f1, url="")
            img2 = Image(file=f2, url="")
            ev1 = self._make_e2e_event(text="", components=[img1], message_id="e2e-rec-1", temp_files=(f1,))
            ev2 = self._make_e2e_event(text="", components=[img2], message_id="e2e-rec-2", temp_files=(f2,))
            await plugin.receive_companion_message(ev1)
            await plugin.receive_companion_message(ev2)
            self.assertEqual(plugin._private_debounce.held_image_count(target.target_id), 2)

            # Group recall must NOT clear private held images.
            group_record = MessageRecall(
                "inst", "onebot_qq", "bot-1", "100", ScopeKind.GROUP, "g-1", "e2e-rec-1", "u-img",
            )
            ev_group_recall = self._make_e2e_event(text="", components=[], message_id="n-grp")

            async def receive_group_notice(ev):
                ev.set_extra("_companion_v2_authenticated_recall", group_record)
                return Outcome.success({})

            plugin.staging.receive_notice = AsyncMock(side_effect=receive_group_notice)
            await plugin.observe_companion_recall(ev_group_recall)
            self.assertEqual(plugin._private_debounce.held_image_count(target.target_id), 2)
            self.assertTrue(Path(f1).is_file())

            # Private recall removes ONLY e2e-rec-1 and deletes f1.
            ev_priv_recall = self._make_e2e_event(text="", components=[], message_id="n-priv")

            async def receive_priv_notice(ev):
                ev.set_extra("_companion_v2_authenticated_recall", recall_record)
                return Outcome.success({})

            plugin.staging.receive_notice = AsyncMock(side_effect=receive_priv_notice)
            await plugin.observe_companion_recall(ev_priv_recall)
            self.assertEqual(plugin._private_debounce.held_image_count(target.target_id), 1)
            self.assertFalse(Path(f1).exists())
            self.assertTrue(Path(f2).is_file())

            # Follow-up text receives only img2.
            ev_txt = self._make_e2e_event(text="看看剩下的图", message_id="e2e-rec-txt")
            await plugin.receive_companion_message(ev_txt)
            self.assertEqual([p for p in ev_txt.message_obj.message if isinstance(p, Image)], [img2])

    async def test_main_e2e_context_reset_and_reset_command_preview_vs_confirmed(self):
        from astrbot.core.message.components import Image

        policy = Policy(enabled=True, text_enabled=False, image_enabled=True, image_mode="infinite")
        ENTRY, plugin, target = self._build_plugin(policy=policy)
        self.addAsyncCleanup(plugin._private_debounce.close)

        # Direct contract check on astrbot_host.reset_command._decide: preview -> False, confirmed -> True.
        scope = ScopeRef("inst", "onebot_qq", ScopeKind.PRIVATE, "u-img", "bot-1", "100", "conv-img", "u-img")
        ctx = NS(scope=scope)
        fake_session = NS(
            application=NS(
                memory=object(),
                reset_conversation_window=Mock(return_value=Outcome.success({"batches": ["b1"]})),
            )
        )
        fake_mgmt = NS(
            preview_clear=Mock(return_value=Outcome.success({
                "counts": {"active": 2, "already_inactive": 0},
                "revision_token": "rev-tok-1",
            })),
            clear=Mock(return_value=Outcome.success({"forgotten_count": 2})),
        )
        with patch.object(host_reset_command, "MemoryManagement", return_value=fake_mgmt):
            preview_text, preview_exec = host_reset_command._decide(NS(argument=""), ctx, fake_session)
            self.assertFalse(preview_exec)
            self.assertIn("尚未执行", preview_text)
            window = host_reset_command.ConversationWindow.from_scope(scope)
            code = host_reset_command.reset_confirmation_code(window, "rev-tok-1")

            confirm_text, confirm_exec = host_reset_command._decide(NS(argument=f"确认 {code}"), ctx, fake_session)
            self.assertTrue(confirm_exec)
            self.assertTrue(confirm_text.startswith("已执行："))

        with TemporaryDirectory(prefix="companion-v2-e2e-reset-") as tmp:
            # Part A: observe_companion_context_reset (/new / /reset).
            f1 = _make_temp_image_file(tmp, "ctx_1.png")
            ev_i1 = self._make_e2e_event(text="", components=[Image(file=f1, url="")], message_id="rst-i-1", temp_files=(f1,))
            await plugin.receive_companion_message(ev_i1)
            self.assertEqual(plugin._private_debounce.held_image_count(target.target_id), 1)

            # Replayed / unhandled reset must NOT clear held images.
            ev_reset = self._make_e2e_event(text="/new", message_id="rst-new-1")
            plugin.staging.observe_context_reset = AsyncMock(
                return_value=Outcome.success({"handled": True, "replayed": True})
            )
            await plugin.observe_companion_context_reset(ev_reset)
            self.assertEqual(plugin._private_debounce.held_image_count(target.target_id), 1)
            self.assertTrue(Path(f1).is_file())

            # Fresh handled /new or /reset on a group target must NOT clear private held images!
            group_target = NS(key="grp-key", target_id=target.target_id, group_id="999888")
            self.assertEqual(plugin._clear_private_held_images_for_target(group_target), 0)
            self.assertEqual(plugin._private_debounce.held_image_count(target.target_id), 1)

            # Fresh handled /new or /reset clears held images and cleans up temp files!
            plugin.staging.observe_context_reset = AsyncMock(
                return_value=Outcome.success({"handled": True, "replayed": False})
            )
            await plugin.observe_companion_context_reset(ev_reset)
            self.assertEqual(plugin._private_debounce.held_image_count(target.target_id), 0)
            self.assertFalse(Path(f1).exists())

            # Part B: 陪伴 全部重置 preview vs confirmed.
            f2 = _make_temp_image_file(tmp, "cmd_1.png")
            f3 = _make_temp_image_file(tmp, "cmd_2.png")
            ev_i2 = self._make_e2e_event(text="", components=[Image(file=f2, url="")], message_id="rst-i-2", temp_files=(f2,))
            ev_i3 = self._make_e2e_event(text="", components=[Image(file=f3, url="")], message_id="rst-i-3", temp_files=(f3,))
            await plugin.receive_companion_message(ev_i2)
            await plugin.receive_companion_message(ev_i3)
            self.assertEqual(plugin._private_debounce.held_image_count(target.target_id), 2)

            # Preview-only 陪伴 全部重置 must NOT clear held images!
            ev_preview = self._make_e2e_event(text="陪伴 全部重置", message_id="rst-cmd-preview")
            with patch.object(
                ENTRY,
                "receive_reset_command",
                AsyncMock(return_value=Outcome.success({
                    "handled": True,
                    "text": "尚未执行：确认请回复「陪伴 全部重置 确认 ABC123」。",
                    "reset_executed": False,
                })),
            ):
                await plugin.receive_companion_message(ev_preview)
            self.assertTrue(ev_preview.call_llm)
            self.assertEqual(plugin._private_debounce.held_image_count(target.target_id), 2)
            self.assertTrue(Path(f2).is_file())
            self.assertTrue(Path(f3).is_file())

            # Confirmed 陪伴 全部重置 clears held images and cleans up temp files!
            ev_confirm = self._make_e2e_event(text="陪伴 全部重置 确认 ABC123", message_id="rst-cmd-confirm")
            with patch.object(
                ENTRY,
                "receive_reset_command",
                AsyncMock(return_value=Outcome.success({
                    "handled": True,
                    "text": "已执行：重置会话窗口。",
                    "reset_executed": True,
                })),
            ):
                await plugin.receive_companion_message(ev_confirm)
            self.assertTrue(ev_confirm.call_llm)
            self.assertEqual(plugin._private_debounce.held_image_count(target.target_id), 0)
            self.assertFalse(Path(f2).exists())
            self.assertFalse(Path(f3).exists())

    async def test_main_e2e_terminate_clears_held_images_and_temp_files(self):
        from astrbot.core.message.components import Image

        policy = Policy(enabled=True, text_enabled=False, image_enabled=True, image_mode="infinite")
        ENTRY, plugin, target = self._build_plugin(policy=policy)

        with TemporaryDirectory(prefix="companion-v2-e2e-term-") as tmp:
            f1 = _make_temp_image_file(tmp, "term_1.png")
            f2 = _make_temp_image_file(tmp, "term_2.png")
            ev1 = self._make_e2e_event(text="", components=[Image(file=f1, url="")], message_id="term-1", temp_files=(f1,))
            ev2 = self._make_e2e_event(text="", components=[Image(file=f2, url="")], message_id="term-2", temp_files=(f2,))
            await plugin.receive_companion_message(ev1)
            await plugin.receive_companion_message(ev2)
            self.assertEqual(plugin._private_debounce.held_image_count(target.target_id), 2)

            prefix = ENTRY.__name__.rsplit(".", 1)[0] + ".astrbot_host"
            with patch(f"{prefix}.huawei_health.service.close_all_huawei_health_services", AsyncMock()), \
                 patch(f"{prefix}.laya_client.shutdown_laya_resources", AsyncMock()), \
                 patch(f"{prefix}.service_balance_script.shutdown_balance_script_workers"), \
                 patch("companion_v2.decision.service.shutdown_laya_ledger_writer_async", AsyncMock()):
                await plugin.terminate()

            self.assertTrue(plugin._private_debounce.closed)
            self.assertEqual(plugin._private_debounce.held_image_count(target.target_id), 0)
            self.assertFalse(Path(f1).exists())
            self.assertFalse(Path(f2).exists())


if __name__ == "__main__":
    unittest.main()
