"""Unit tests for QZone human-style publishing, sleep gate, and role timezone."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
from types import MethodType, SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from astrbot_host.qzone_life_publish import QzoneLifePublisher, _QUIET_REASONS, _REASON_PRIORITY
from companion_v2.adapters.astrbot.tools import QzoneToolPort
from companion_v2.configuration.models import ConfigurationError
from companion_v2.conversation.external_tools import ExternalToolInvocation
from companion_v2.execution.models import TaskContext, TaskError
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.directory import IdentityDirectory
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, RoleBinding
from companion_v2.qzone import configuration as qcfg
from companion_v2.qzone import life_publish
from companion_v2.qzone import policy as qpolicy
from companion_v2.qzone import protocol as qproto
from companion_v2.qzone.capability import PUBLISH_ACTION, tool_descriptors
from companion_v2.qzone.service import QzoneService
from companion_v2.qzone.topic_prompt import (
    CONVERSATION_GUIDANCE,
    build_conversation_guidance,
    conversation_guidance_for_app,
)
from companion_v2.qzone.transport import TransportOutcome
from companion_v2.storage.runtime import StorageRuntime


class QzoneConfigAndStyleTests(unittest.TestCase):
    def test_configuration_new_fields_defaults_validation_and_expanded_style_prompt(self):
        self.assertEqual(qcfg.DEFAULTS["life_publish_style_preset"], "natural_feed")
        self.assertEqual(qcfg.DEFAULTS["life_publish_length_rhythm"], "varied")
        self.assertFalse(qcfg.DEFAULTS["life_publish_allow_photo_only"])
        self.assertTrue(qcfg.DEFAULTS["life_publish_respect_sleep"])
        for key in (
            "life_publish_style_preset",
            "life_publish_length_rhythm",
            "life_publish_allow_photo_only",
            "life_publish_respect_sleep",
            "life_publish_style_prompt",
        ):
            self.assertIn(key, qcfg.FIELD_METADATA)
            self.assertTrue(qcfg.FIELD_METADATA[key]["label"])
            self.assertTrue(qcfg.FIELD_METADATA[key]["description"])

        valid = dict(qcfg.DEFAULTS)
        valid["life_publish_style_prompt"] = "风" * 1200
        valid["life_publish_style_preset"] = "minimal_photo"
        valid["life_publish_length_rhythm"] = "short"
        valid["life_publish_allow_photo_only"] = True
        valid["life_publish_respect_sleep"] = False
        self.assertEqual(qcfg.validate(valid), valid)

        too_long = dict(qcfg.DEFAULTS, life_publish_style_prompt="风" * 1201)
        with self.assertRaises(ConfigurationError):
            qcfg.validate(too_long)

        for bad_key, bad_val in (
            ("life_publish_style_preset", "poetic_bot"),
            ("life_publish_length_rhythm", "huge"),
            ("life_publish_allow_photo_only", "yes"),
            ("life_publish_respect_sleep", 1),
        ):
            with self.assertRaises(ConfigurationError):
                qcfg.validate(dict(qcfg.DEFAULTS, **{bad_key: bad_val}))

        fields_by_id = {f.field_id: f for f in qcfg.configuration_fields()}
        self.assertEqual(fields_by_id["qzone.life_publish_style_prompt"].maximum_chars, 1200)
        self.assertIn("qzone.life_publish_style_preset", fields_by_id)
        self.assertIn("qzone.life_publish_length_rhythm", fields_by_id)
        self.assertIn("qzone.life_publish_allow_photo_only", fields_by_id)
        self.assertIn("qzone.life_publish_respect_sleep", fields_by_id)

    def test_choose_length_slot_deterministic_weights_and_modes(self):
        natural_photo = {
            "life_publish_style_preset": "natural_feed",
            "life_publish_length_rhythm": "varied",
            "life_publish_allow_photo_only": True,
        }
        self.assertEqual(life_publish.choose_length_slot(natural_photo, 0.05, can_attach_image=True).slot_id, "photo_only")
        self.assertEqual(life_publish.choose_length_slot(natural_photo, 0.30, can_attach_image=True).slot_id, "micro")
        self.assertEqual(life_publish.choose_length_slot(natural_photo, 0.70, can_attach_image=True).slot_id, "brief")
        self.assertEqual(life_publish.choose_length_slot(natural_photo, 0.95, can_attach_image=True).slot_id, "medium")
        # Without image capability, photo_only is never sampled
        self.assertEqual(life_publish.choose_length_slot(natural_photo, 0.05, can_attach_image=False).slot_id, "micro")

        minimal = {
            "life_publish_style_preset": "minimal_photo",
            "life_publish_length_rhythm": "varied",
            "life_publish_allow_photo_only": True,
        }
        self.assertEqual(life_publish.choose_length_slot(minimal, 0.40, can_attach_image=True).slot_id, "photo_only")
        self.assertEqual(life_publish.choose_length_slot(minimal, 0.80, can_attach_image=True).slot_id, "micro")
        self.assertEqual(life_publish.choose_length_slot(minimal, 0.95, can_attach_image=True).slot_id, "brief")

        classic = {"life_publish_style_preset": "classic_diary", "life_publish_length_rhythm": "varied"}
        self.assertEqual(life_publish.choose_length_slot(classic, 0.01, can_attach_image=True).slot_id, "long")

        # Explicit rhythms override varied distribution
        self.assertEqual(
            life_publish.choose_length_slot({"life_publish_length_rhythm": "medium"}, 0.0).slot_id, "medium"
        )
        self.assertEqual(
            life_publish.choose_length_slot({"life_publish_length_rhythm": "long"}, 0.0).slot_id, "long"
        )

    def test_voice_block_and_build_request_priority_order(self):
        profile = {
            "name": "小雪",
            "personality": "外冷内热，嘴硬心软",
            "first_person": "我",
            "speech_style": "短句，很少打句尾句号",
            "emotional_style": "别扭克制",
            "signature_phrases": "真是的",
            "taboos": "不要自称本小姐",
            "voice_examples": "琴房今天冷得要命\n咖啡又烫到了",
        }
        voice = life_publish.voice_block(profile)
        self.assertIn("说话风格与标点习惯：短句，很少打句尾句号", voice)
        self.assertIn("琴房今天冷得要命\n咖啡又烫到了", voice)

        req = life_publish.build_request(
            profile,
            "今天在琴房练了两个小时拉赫玛尼诺夫。",
            now=datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc),
            style="绝对不要打句尾句号，控制在 20 字以内",
            can_generate_image=True,
            style_preset="natural_feed",
            slot=life_publish.LENGTH_SLOTS["micro"],
            allow_photo_only=True,
            timezone_name="Europe/Berlin",
        )
        self.assertIn("不是私密日记", req["system"])
        self.assertIn("禁止四段式作文结构", req["prompt"])
        self.assertIn("fallback_text", req["prompt"])
        self.assertIn("本人语气与表达习惯", req["prompt"])
        # User style prompt MUST appear AFTER slot & JSON instructions as highest style priority
        idx_json = req["prompt"].index("只输出一个 JSON 对象")
        idx_style = req["prompt"].index("绝对不要打句尾句号，控制在 20 字以内")
        self.assertGreater(idx_style, idx_json)

    def test_parse_draft_newlines_and_parse_plan_photo_only_fallback(self):
        # Preserves up to 2 newlines (3 lines), folds excess lines cleanly
        self.assertEqual(
            life_publish.parse_draft("第一句\n\n第二句\n第三句\n第四句"),
            "第一句\n第二句\n第三句 第四句",
        )
        self.assertEqual(life_publish.parse_draft("", allow_empty=True), "")

        # Photo-only allowed when allow_photo_only=True and image_source is valid
        photo_plan = life_publish.parse_plan(
            json.dumps({
                "event_summary": "窗外初雪",
                "text": "",
                "fallback_text": "外面下雪了",
                "image_source": "generate",
                "image_prompt": "冬日海港城窗外飘雪与街角咖啡馆",
                "include_character": False,
            }),
            allow_generate=True,
            allow_photo_only=True,
        )
        self.assertEqual(photo_plan.text, "")
        self.assertEqual(photo_plan.fallback_text, "外面下雪了")
        self.assertEqual(photo_plan.image_source, "generate")

        # When allow_photo_only=False, empty text auto-falls back to fallback_text
        fallback_plan = life_publish.parse_plan(
            json.dumps({
                "event_summary": "窗外初雪",
                "text": "",
                "fallback_text": "外面下雪了",
                "image_source": "generate",
                "image_prompt": "冬日窗外飘雪",
            }),
            allow_generate=True,
            allow_photo_only=False,
        )
        self.assertEqual(fallback_plan.text, "外面下雪了")

        # When image_source is none and text is empty, fallback_text rescues it
        none_img_plan = life_publish.parse_plan(
            json.dumps({
                "text": "",
                "fallback_text": "手有点凉",
                "image_source": "none",
            }),
            allow_generate=True,
            allow_photo_only=True,
        )
        self.assertEqual(none_img_plan.text, "手有点凉")

    def test_policy_timezone_and_photo_exact_duplicate_guard(self):
        # 2026-12-01T01:30:00Z is 09:30 in Asia/Shanghai (inside 9-23),
        # but 02:30 in Europe/Berlin (outside 9-23!).
        berlin_night = datetime(2026, 12, 1, 1, 30, tzinfo=timezone.utc)
        cfg = {
            "enabled": True,
            "publish_enabled": True,
            "life_publish_enabled": True,
            "life_publish_active_hours": "9-23",
        }
        self.assertEqual(qpolicy.life_publish_pause_reason(cfg, berlin_night, timezone_name="Asia/Shanghai"), "")
        self.assertEqual(
            qpolicy.life_publish_pause_reason(cfg, berlin_night, timezone_name="Europe/Berlin"),
            "out_of_window",
        )
        self.assertEqual(
            life_publish.decide(cfg, qpolicy.QzoneRuntimeState(), now=berlin_night, timezone_name="Europe/Berlin").reason,
            "out_of_window",
        )
        # 2026-12-01T15:30:00Z is 23:30 in Asia/Shanghai (outside 9-23),
        # but 16:30 in Europe/Berlin (inside 9-23!).
        berlin_afternoon = datetime(2026, 12, 1, 15, 30, tzinfo=timezone.utc)
        self.assertEqual(
            qpolicy.life_publish_pause_reason(cfg, berlin_afternoon, timezone_name="Asia/Shanghai"),
            "out_of_window",
        )
        self.assertEqual(
            qpolicy.life_publish_pause_reason(cfg, berlin_afternoon, timezone_name="Europe/Berlin"),
            "",
        )
        # Local day respects timezone across midnight
        self.assertEqual(qpolicy.local_day(datetime(2026, 12, 1, 20, 0, tzinfo=timezone.utc), "Asia/Shanghai"), "2026-12-02")
        self.assertEqual(qpolicy.local_day(datetime(2026, 12, 1, 20, 0, tzinfo=timezone.utc), "Europe/Berlin"), "2026-12-01")

        # Photo + non-empty exact duplicate sentence (>= 8 chars) is blocked even with a new media_key
        st = qpolicy.note_publish(
            qpolicy.QzoneRuntimeState(),
            text="今天下午窗外阳光很好，泡了杯热美式",
            media_key="photo-1",
            at=berlin_afternoon,
            day="2026-12-01",
        )
        later = datetime(2026, 12, 1, 17, 0, tzinfo=timezone.utc)
        pub_cfg = {"enabled": True, "publish_enabled": True, "publish_max_daily": 5, "action_min_interval_minutes": 30}
        self.assertIn(
            "重复",
            qpolicy.publish_reason(
                st, pub_cfg, text="今天下午窗外阳光很好，泡了杯热美式", media_key="photo-2", at=later, day="2026-12-01"
            ),
        )
        # Pure photo with new media_key is still allowed
        self.assertEqual(
            qpolicy.publish_reason(st, pub_cfg, text="", media_key="photo-3", at=later, day="2026-12-01"),
            "",
        )

    def test_protocol_clean_text_newlines_and_control_char_rejection(self):
        self.assertEqual(qproto.clean_text("a\nb", limit=20), "a b")
        self.assertEqual(qproto.clean_text("第一行\r\n\r\n第二行\n第三行\n第四行", limit=50, allow_newlines=True),
                         "第一行\n第二行\n第三行 第四行")
        with self.assertRaises(TaskError):
            qproto.clean_text("第一行\n含控制符\x07", limit=50, allow_newlines=True)

    def test_conversation_guidance_wires_topic_prompt_guidance(self):
        built = build_conversation_guidance(
            guidance="别打句尾句号，多写琴房日常",
            style_preset="natural_feed",
            allow_photo_only=True,
        )
        self.assertIn(CONVERSATION_GUIDANCE, built)
        self.assertIn("【说说写法要求】", built)
        self.assertIn("别打句尾句号，多写琴房日常", built)
        self.assertIn('""', built)

        app = SimpleNamespace(
            qzone_settings=SimpleNamespace(
                read=lambda ctx, at: {
                    "topic_prompt_guidance": "少写抒情总结",
                    "life_publish_style_preset": "minimal_photo",
                    "life_publish_allow_photo_only": True,
                }
            )
        )
        from_app = conversation_guidance_for_app(app, SimpleNamespace(), datetime(2026, 12, 1, tzinfo=timezone.utc))
        self.assertIn(CONVERSATION_GUIDANCE, from_app)
        self.assertIn("极简晒图", from_app)
        self.assertIn("少写抒情总结", from_app)


class QzoneSleepTimezoneAndPhotoFallbackAsyncTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def _make_service(runtime, *, state_obj=None, store_writes=None, publish_mock=None):
        writes = store_writes if store_writes is not None else []
        state_val = state_obj if state_obj is not None else qpolicy.QzoneRuntimeState()

        def update(owner, transform, *, at):
            nonlocal state_val
            state_val = transform(state_val)
            writes.append(((owner, state_val), {"at": at}))
            return state_val

        service = SimpleNamespace(
            runtime=runtime,
            state=lambda c: state_val,
            store=SimpleNamespace(write=lambda *a, **kw: writes.append((a, kw)), update=update),
            require_publish_authorization=lambda c: None,
            publish=publish_mock if publish_mock is not None else AsyncMock(),
        )
        service.role_timezone = MethodType(QzoneService.role_timezone, service)
        service._rest_pause_reason = MethodType(QzoneService._rest_pause_reason, service)
        service.automatic_life_pause_reason = MethodType(QzoneService.automatic_life_pause_reason, service)
        return service

    async def test_role_sleeping_pauses_via_upstream_automatic_life_pause_and_supports_opt_out(self):
        self.assertIn("role_sleeping", _QUIET_REASONS)
        self.assertIn("role_sleeping", _REASON_PRIORITY)

        # 2026-12-01T13:00:00Z = 14:00 Europe/Berlin (inside active window 8-23)
        now = datetime(2026, 12, 1, 13, 0, tzinfo=timezone.utc)
        ctx = SimpleNamespace(
            key="ctx-1",
            scope=ScopeRef("inst-1", "qq", ScopeKind.PRIVATE, "u1", bot_id="b1", account_id="a1", conversation_id="c1", session_id="u1"),
            role_binding=SimpleNamespace(role=SubjectRef("inst-1", SubjectKind.BOT, "role-a")),
            same_window=lambda other: other is ctx,
        )
        store_writes = []
        runtime = object()
        service = self._make_service(
            runtime,
            store_writes=store_writes,
            publish_mock=AsyncMock(return_value={"status": "done", "operation_id": "op-awake"}),
        )
        settings_doc = {
            **qcfg.DEFAULTS,
            "enabled": True,
            "publish_enabled": True,
            "life_publish_enabled": True,
            "life_publish_probability": 1.0,
            "life_publish_respect_sleep": True,
        }
        application = SimpleNamespace(
            state="running",
            qzone=service,
            qzone_settings=SimpleNamespace(read=lambda c, at: dict(settings_doc)),
        )
        session = SimpleNamespace(
            runtime=runtime,
            application=application,
            profile=SimpleNamespace(target=ctx),
        )
        controller = SimpleNamespace(session=session, now=lambda: now)
        pub = QzoneLifePublisher(controller, draw=lambda: 0.0)
        pub._draft_plan = AsyncMock(return_value=life_publish.LifeDraft(text="刚醒来发一条"))

        # 1) Active sleep execution pauses before LLM and writes zero attempt debt
        with patch("companion_v2.role_work.life.rest_gate.read_settings",
                   return_value=SimpleNamespace(sleep_timezone="Europe/Berlin", enable_rest_reply_simulation=False)), \
             patch("companion_v2.role_work.life.rest_gate.active_sleep_execution",
                   return_value={"resting": True, "reason": "sleep_execution"}):
            res = await pub.tick(now=now)
        self.assertEqual(res, {"reason": "role_sleeping"})
        self.assertEqual(store_writes, [])
        pub._draft_plan.assert_not_awaited()
        service.publish.assert_not_awaited()

        # 2) Rest-reply simulation sleep_context also pauses when respect_sleep=True
        with patch("companion_v2.role_work.life.rest_gate.read_settings",
                   return_value=SimpleNamespace(sleep_timezone="Europe/Berlin", enable_rest_reply_simulation=True)), \
             patch("companion_v2.role_work.life.rest_gate.active_sleep_execution",
                   return_value={"resting": False, "reason": "not_sleeping"}), \
             patch("companion_v2.role_work.life.rest_gate.sleep_context",
                   return_value={"resting": True, "reason": "sleep_window"}):
            res_sim = await pub.tick(now=now)
        self.assertEqual(res_sim, {"reason": "role_sleeping"})
        self.assertEqual(store_writes, [])

        # 3) Opting out via life_publish_respect_sleep=False bypasses sleep blocking while keeping timezone check
        settings_doc["life_publish_respect_sleep"] = False
        with patch("companion_v2.role_work.life.rest_gate.read_settings",
                   return_value=SimpleNamespace(sleep_timezone="Europe/Berlin", enable_rest_reply_simulation=True)), \
             patch("companion_v2.role_work.life.rest_gate.active_sleep_execution",
                   return_value={"resting": True, "reason": "sleep_execution"}), \
             patch("companion_v2.role_work.life.rest_gate.sleep_context",
                   return_value={"resting": True, "reason": "sleep_window"}):
            # Out-of-window in Europe/Berlin (01:30Z = 02:30 Berlin) is STILL blocked even with respect_sleep=False
            berlin_night = datetime(2026, 12, 1, 1, 30, tzinfo=timezone.utc)
            self.assertEqual(
                service.automatic_life_pause_reason(ctx, settings_doc, berlin_night),
                "out_of_window",
            )
            # Inside Europe/Berlin window (14:00 Berlin) proceeds despite sleeping
            res_optout = await pub.tick(now=now)
        self.assertEqual(res_optout["reason"], "published")
        pub._draft_plan.assert_awaited_once()
        service.publish.assert_awaited_once()
        self.assertEqual(service.publish.await_args.kwargs["timezone_name"], "Europe/Berlin")

    async def test_preflight_reason_coexists_with_role_timezone_and_blocks_before_draft(self):
        # 2026-12-01T16:30:00Z = 17:30 Europe/Berlin (2026-12-01), 00:30 Beijing (2026-12-02)
        now = datetime(2026, 12, 1, 16, 30, tzinfo=timezone.utc)
        ctx = SimpleNamespace(
            key="ctx-preflight",
            scope=ScopeRef("inst-1", "qq", ScopeKind.PRIVATE, "u1", bot_id="b1", account_id="a1", conversation_id="c1", session_id="u1"),
            role_binding=SimpleNamespace(role=SubjectRef("inst-1", SubjectKind.BOT, "role-a")),
            same_window=lambda other: other is ctx,
        )
        prior = now - timedelta(minutes=65)
        state = qpolicy.note_publish(
            qpolicy.QzoneRuntimeState(),
            text="傍晚的一张旧胶片",
            at=prior,
            day="2026-12-01",
            topic=life_publish.TOPIC,
        )
        store_writes = []
        runtime = object()
        service = self._make_service(runtime, state_obj=state, store_writes=store_writes)
        settings_doc = {
            **qcfg.DEFAULTS,
            "enabled": True,
            "publish_enabled": True,
            "life_publish_enabled": True,
            "life_publish_probability": 1.0,
            "life_publish_min_interval_hours": 1,
            f"{life_publish.TOPIC.value}_daily_max": 1,
            f"{life_publish.TOPIC.value}_cooldown_minutes": 120,
            "life_publish_max_daily": 3,
            "publish_max_daily": 3,
        }
        application = SimpleNamespace(
            state="running",
            qzone=service,
            qzone_settings=SimpleNamespace(read=lambda c, at: dict(settings_doc)),
        )
        session = SimpleNamespace(
            runtime=runtime,
            application=application,
            profile=SimpleNamespace(target=ctx),
        )
        controller = SimpleNamespace(session=session, now=lambda: now)
        pub = QzoneLifePublisher(controller, draw=lambda: 0.0)
        pub._draft_plan = AsyncMock()

        with patch("companion_v2.role_work.life.rest_gate.read_settings",
                   return_value=SimpleNamespace(sleep_timezone="Europe/Berlin", enable_rest_reply_simulation=False)), \
             patch("companion_v2.role_work.life.rest_gate.active_sleep_execution",
                   return_value={"resting": False, "reason": "not_sleeping"}):
            # 1) On Europe/Berlin local day 2026-12-01, topic daily limit (1) blocks before draft
            res_limit = await pub.tick(now=now)
            self.assertEqual(res_limit, {"reason": "qzone_topic_daily_limit"})
            # 2) With higher topic daily limit, topic cooldown (120m) blocks before draft
            settings_doc[f"{life_publish.TOPIC.value}_daily_max"] = 3
            res_cooldown = await pub.tick(now=now)
            self.assertEqual(res_cooldown, {"reason": "qzone_topic_cooldown"})
        self.assertEqual(store_writes, [])
        pub._draft_plan.assert_not_awaited()
        # Verify publish_preflight_reason accepts timezone_name when day is omitted
        self.assertEqual(
            life_publish.publish_preflight_reason(state, settings_doc, at=now, timezone_name="Europe/Berlin"),
            "qzone_topic_cooldown",
        )

    async def test_photo_only_draft_downgrades_to_fallback_text_when_image_prep_fails(self):
        now = datetime(2026, 12, 1, 15, 30, tzinfo=timezone.utc)  # 16:30 Europe/Berlin
        ctx = SimpleNamespace(
            key="ctx-berlin",
            scope=ScopeRef("inst-1", "qq", ScopeKind.PRIVATE, "u1", bot_id="b1", account_id="a1", conversation_id="c1", session_id="u1"),
            role_binding=SimpleNamespace(role=SubjectRef("inst-1", SubjectKind.BOT, "role-a")),
            same_window=lambda other: other is ctx,
        )
        runtime = object()
        service = self._make_service(
            runtime,
            publish_mock=AsyncMock(return_value={"status": "published", "operation_id": "op-1"}),
        )
        settings_doc = {
            **qcfg.DEFAULTS,
            "enabled": True,
            "publish_enabled": True,
            "life_publish_enabled": True,
            "life_publish_probability": 1.0,
            "life_publish_allow_photo_only": True,
            "life_publish_respect_sleep": True,
        }
        application = SimpleNamespace(
            state="running",
            qzone=service,
            qzone_settings=SimpleNamespace(read=lambda c, at: dict(settings_doc)),
        )
        session = SimpleNamespace(
            runtime=runtime,
            application=application,
            profile=SimpleNamespace(target=ctx),
        )
        controller = SimpleNamespace(session=session, now=lambda: now)
        pub = QzoneLifePublisher(controller, draw=lambda: 0.0)
        pub._draft_plan = AsyncMock(return_value=life_publish.LifeDraft(
            text="",
            fallback_text="窗外又起风了",
            image_source="album",
            album_image_id="unavailable-album-item",
            image_prompt="海港城傍晚街景",
        ))
        pub._prepare_images = AsyncMock(return_value=((), ()))

        with patch("companion_v2.role_work.life.rest_gate.read_settings",
                   return_value=SimpleNamespace(sleep_timezone="Europe/Berlin", enable_rest_reply_simulation=False)), \
             patch("companion_v2.role_work.life.rest_gate.sleep_context",
                   return_value={"resting": False, "reason": "not_sleeping"}), \
             patch("companion_v2.role_work.life.rest_gate.active_sleep_execution",
                   return_value={"resting": False, "reason": "not_sleeping"}):
            res = await pub.tick(now=now)

        self.assertEqual(res["reason"], "published")
        kwargs = service.publish.await_args.kwargs
        self.assertEqual(kwargs["text"], "窗外又起风了")
        self.assertEqual(kwargs["album_image_ids"], ())
        self.assertEqual(kwargs["timezone_name"], "Europe/Berlin")

    async def test_qzone_tool_port_allows_empty_or_omitted_text_with_image_ids(self):
        now = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
        descriptor = next(item for item in tool_descriptors() if item.tool.action == PUBLISH_ACTION)
        scope = ScopeRef("inst-q", "qq", ScopeKind.PRIVATE, "200", bot_id="b", account_id="100", conversation_id="c", session_id="200")
        ctx = SimpleNamespace(
            key="orig-q",
            scope=scope,
            audience=AudienceRef(scope, (SubjectRef("inst-q", SubjectKind.HUMAN, "u1"),)),
        )
        invocation = ExternalToolInvocation(
            invocation_id="inv-photo-only",
            parent_task_id="task-1",
            tool_call_id="call-1",
            context=ctx,
            descriptor=descriptor,
            arguments_json=json.dumps({
                "topic": "life_documentary",
                "scene": "role_activity",
                "confidence": 0.9,
                "image_ids": ["imgart_1"],
            }),
            deadline_at=now,
        )
        service = SimpleNamespace(
            now=lambda: now,
            publish=AsyncMock(return_value={"operation_id": "op-p", "receipt_ref": "rc-p"}),
        )
        port = QzoneToolPort(object())
        port.application = SimpleNamespace(qzone=service)
        fake_img = SimpleNamespace(source_id="src-1")
        with patch("companion_v2.qzone.images.album_images", return_value=((fake_img,), ())):
            resp = await port.invoke("qzone:" + PUBLISH_ACTION, invocation)
        self.assertEqual(resp.state, "succeeded")
        self.assertEqual(service.publish.await_args.kwargs["text"], "")

    async def test_qzone_service_publish_respects_role_timezone_through_pre_post_checks_and_publish_day(self):
        # 2026-12-01T16:30:00Z = 00:30 next day (2026-12-02) in Asia/Shanghai (outside 8-23),
        # but 17:30 on 2026-12-01 in Europe/Berlin (inside 8-23).
        at_berlin_evening = datetime(2026, 12, 1, 16, 30, tzinfo=timezone.utc)
        cookie = "uin=o123456789; p_skey=SECRET; qzonetoken=TOKEN"

        class _FakeTransport:
            def __init__(self):
                self.sent = []

            async def credential(self, *, refresh=False):
                return qproto.credential_from_cookies(qproto.parse_cookie_text(cookie), source="manual")

            async def qzonetoken(self, credential):
                return credential.qzonetoken

            async def send(self, request, *, timeout):
                self.sent.append(request)
                if "emotion_cgi_publish" in request.url:
                    return TransportOutcome(status=200, text='{"code":0,"tid":"tid-berlin-1"}', error="", retryable=False)
                # Verification feed contains the published post text
                feed = (
                    "_preloadCallback({'code':0, msglist:["
                    "{tid:'tid-berlin-1', uin:123456789, name:'me', content:'傍晚去琴房路上买了热可可', "
                    "created_time:1, unikey:'UK1', curkey:'CK1', appid:'311', typeid:'0', abstime:'1', fid:'tid-berlin-1'}]"
                    "});document.domain='qq.com';"
                )
                return TransportOutcome(status=200, text=feed, error="", retryable=False)

        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-tz-pub")
            try:
                settings_doc = {
                    **qcfg.DEFAULTS,
                    "enabled": True,
                    "publish_enabled": True,
                    "life_publish_enabled": True,
                    "life_publish_active_hours": "8-23",
                    "publish_max_daily": 2,
                    "life_publish_max_daily": 2,
                }
                settings = SimpleNamespace(read=lambda ctx, at: dict(settings_doc))
                transport = _FakeTransport()
                service = QzoneService(
                    runtime,
                    settings,
                    transport,
                    now=lambda: at_berlin_evening,
                    verify_delays=(0.0,),
                    publish_verify_delays=(0.0,),
                )
                service.require_publish_authorization = lambda ctx: None

                scope = ScopeRef(
                    "inst-tz-pub", "qq", ScopeKind.PRIVATE, "u1",
                    bot_id="b1", account_id="123456789", conversation_id="c1", session_id="u1",
                )
                role = SubjectRef("inst-tz-pub", SubjectKind.BOT, "role-a")
                human = SubjectRef("inst-tz-pub", SubjectKind.HUMAN, "u1")
                identities = IdentityDirectory()
                principal = AuthenticatedHostPrincipal("inst-tz-pub", "host", "qq", "u1")
                identities.bind(
                    binding_id="b-u1",
                    principal=principal,
                    subject=human,
                    valid_from=at_berlin_evening,
                )
                actor = identities.resolve_authenticated(principal, observed_at=at_berlin_evening).unwrap()
                ctx = TaskContext(
                    actor,
                    RoleBinding(scope, role, revision=1),
                    AudienceRef(scope, (human,)),
                )

                result = await service.publish(
                    ctx,
                    text="傍晚去琴房路上买了热可可",
                    topic="life_documentary",
                    scene="role_activity",
                    confidence=0.9,
                    topic_confirmed=True,
                    operation_key="berlin-evening-life-post",
                    automatic_life=True,
                    timezone_name="Europe/Berlin",
                )
                self.assertEqual(result["status"], "done", result)
                self.assertTrue(result.get("verified"), result)
                # Persisted publish_day MUST be Berlin's 2026-12-01, NOT Beijing's 2026-12-02!
                self.assertEqual(service.state(ctx).publish_day, "2026-12-01")
                self.assertEqual(service.state(ctx).publish_count, 1)
            finally:
                runtime.close()


if __name__ == "__main__":
    unittest.main()
