from datetime import datetime, timezone
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from astrbot_host.core_reply_context import build_core_reply_prompt
from astrbot_host.core_reply_mobile import phone_scene_snapshot
from companion_v2.conversation.phone_context import (
    PHONE_CONTEXT_INSTRUCTION, SNAPSHOT_VERSION, project_phone_context,
)
from companion_v2.foundation.refs import ScopeKind


AT = datetime(2026, 11, 4, 9, 27, 0, tzinfo=timezone.utc)


def _mobile_snapshot():
    return {
        "available": True,
        "activity": {
            "available": True,
            "category": "shopping",
            "app_label": "美团",
            "display_title": "美团外卖",
            "captured_at": 1790848200,
            "last_report_at": 1790848200,
            "age_seconds": 20,
            "stale": False,
            "privacy_mode": True,
            "music": {"playing": False, "source": ""},
        },
        "device": {"available": True, "app_state": "foreground"},
    }


def _messages():
    return NS(
        role_profile_context=None,
        acquaintance=NS(card_contribution=lambda *_args, **_kwargs: None),
        knowledge=None,
        proactive_inspirations=None,
        relationship_profile_context=None,
        memory_context=None,
        relationship_context=None,
        life_context=None,
        role_growth_context=None,
        role_self_review_context=None,
        open_items_context=None,
        role_state_context=None,
        expression_style_context=None,
        group_context=NS(authorize=lambda *_args: None),
    )


SETTINGS = {
    "guidance": "", "calendar_timezone": "Asia/Shanghai", "calendar_enabled": False,
    "health_enabled": False, "platform_enabled": True, "model_route_enabled": True,
    "configured_modalities_enabled": True,
}


class PhoneProjectionTests(unittest.TestCase):
    def test_projection_keeps_the_foreground_app_and_its_freshness(self):
        result = project_phone_context(_mobile_snapshot(), observed_at=AT)
        self.assertEqual(result["version"], SNAPSHOT_VERSION)
        self.assertEqual(result["privacy"], "private_only")
        self.assertEqual(result["app"], "美团")
        self.assertEqual(result["title"], "美团外卖")
        self.assertEqual(result["category"], "shopping")
        self.assertEqual(result["age_seconds"], 20)
        self.assertFalse(result["stale"])
        self.assertNotIn("music", result)
        self.assertIn("美团", result["summary"])

    def test_projection_drops_redundant_title_and_marks_old_reports(self):
        snapshot = _mobile_snapshot()
        snapshot["activity"].update(display_title="美团", age_seconds=900, stale=False)
        result = project_phone_context(snapshot, observed_at=AT)
        self.assertNotIn("title", result)
        self.assertTrue(result["stale"])
        self.assertIn("未更新", result["summary"])

    def test_projection_uses_observation_time_when_the_gateway_omits_age(self):
        snapshot = _mobile_snapshot()
        snapshot["activity"].pop("age_seconds")
        result = project_phone_context(snapshot, observed_at=AT)
        self.assertGreater(result["age_seconds"], 0)
        self.assertTrue(result["stale"])

    def test_projection_reports_playing_music_and_rejects_unusable_activity(self):
        snapshot = _mobile_snapshot()
        snapshot["activity"]["music"] = {"playing": True, "source": "网易云音乐"}
        self.assertEqual(project_phone_context(snapshot, observed_at=AT)["music"], "网易云音乐")

        self.assertIsNone(project_phone_context(
            {"activity": {"available": False, "reason": "activity_disabled"}}, observed_at=AT))
        self.assertIsNone(project_phone_context(
            {"activity": {"available": True, "app_label": "  "}}, observed_at=AT))
        self.assertIsNone(project_phone_context({}, observed_at=AT))
        with self.assertRaises(ValueError):
            project_phone_context(_mobile_snapshot(), observed_at=AT.replace(tzinfo=None))

    def test_projection_suppresses_paused_stale_and_private_unverified_music(self):
        # 1. Paused now_playing must NEVER emit now_playing, music, or "正在听："
        snap_paused = _mobile_snapshot()
        snap_paused["activity"]["music"] = {"playing": True, "source": "网易云音乐"}
        snap_paused["activity"]["now_playing"] = {
            "title": "夜曲", "artist": "周杰伦", "app": "网易云音乐", "is_playing": False,
        }
        res_paused = project_phone_context(snap_paused, observed_at=AT)
        self.assertIsNotNone(res_paused)
        self.assertNotIn("now_playing", res_paused)
        self.assertNotIn("music", res_paused)
        self.assertNotIn("正在听", res_paused["summary"])

        # 2. Stale (>5 min) activity must NOT emit active music or "正在听："
        snap_stale = _mobile_snapshot()
        snap_stale["activity"]["age_seconds"] = 600
        snap_stale["activity"]["music"] = {"playing": True, "source": "QQ音乐"}
        snap_stale["activity"]["now_playing"] = {
            "title": "晴天", "artist": "周杰伦", "app": "QQ音乐", "is_playing": True,
        }
        res_stale = project_phone_context(snap_stale, observed_at=AT)
        self.assertIsNotNone(res_stale)
        self.assertTrue(res_stale["stale"])
        self.assertNotIn("now_playing", res_stale)
        self.assertNotIn("music", res_stale)
        self.assertNotIn("正在听", res_stale["summary"])
        self.assertIn("未更新", res_stale["summary"])

        # 3. Private app with music.playing=True but no active now_playing omits "music"
        snap_priv = _mobile_snapshot()
        snap_priv["activity"].update(category="private", app_label="私密应用", display_title="私密应用")
        snap_priv["activity"]["music"] = {"playing": True, "source": ""}
        res_priv = project_phone_context(snap_priv, observed_at=AT)
        self.assertIsNotNone(res_priv)
        self.assertNotIn("music", res_priv)
        self.assertNotIn("now_playing", res_priv)

        # 4. Private app WITH fresh active now_playing keeps music and "正在听："
        snap_priv_music = _mobile_snapshot()
        snap_priv_music["activity"].update(category="private", app_label="私密应用", display_title="私密应用")
        snap_priv_music["activity"]["music"] = {"playing": True, "source": "网易云音乐"}
        snap_priv_music["activity"]["now_playing"] = {
            "title": "晴天", "artist": "周杰伦", "app": "网易云音乐", "is_playing": True,
        }
        res_priv_music = project_phone_context(snap_priv_music, observed_at=AT)
        self.assertIsNotNone(res_priv_music)
        self.assertEqual(res_priv_music["music"], "网易云音乐")
        self.assertEqual(res_priv_music["now_playing"]["title"], "晴天")
        self.assertIn("正在听：晴天 - 周杰伦", res_priv_music["summary"])

        # 5. render_companion_scene omits stale phone_context / offline desktop_presence
        from astrbot_host.core_reply_zone_c_delta import render_companion_scene
        scene = render_companion_scene({
            "conversation": {
                "phone_context": {
                    "app": "网易云音乐", "stale": True,
                    "summary": "网易云音乐；已超过 5 分钟未更新",
                },
                "desktop_presence": {
                    "app_name": "QQ音乐", "online": False, "stale": True,
                    "status_text": "电脑离线或状态已过期",
                },
            }
        })
        self.assertNotIn("网易云音乐", scene)
        self.assertNotIn("QQ音乐", scene)


class PhonePromptTests(unittest.TestCase):
    def _application(self):
        return NS(messages=_messages(),
                  perception_settings=NS(capture=lambda *_args: {"settings": SETTINGS}))

    def _context(self, kind=ScopeKind.PRIVATE):
        return NS(scope=NS(kind=kind), key="phone-private",
                  actor=NS(), role_binding=NS(role=NS()))

    def test_phone_context_reaches_only_the_private_prompt(self):
        projection = project_phone_context(_mobile_snapshot(), observed_at=AT)
        with patch("astrbot_host.core_reply_context.phone_scene_snapshot",
                   return_value=projection) as phone:
            prompt = build_core_reply_prompt(
                self._application(), self._context(), NS(text="我在美团上看到一家店", event_id="phone"),
                at=AT)
        perception = json.loads(prompt.perception_context)
        self.assertEqual(perception["phone_context"], projection)
        self.assertIn(PHONE_CONTEXT_INSTRUCTION, prompt.perception_instructions)
        self.assertEqual(phone.call_count, 1)

        with patch("astrbot_host.core_reply_context.phone_scene_snapshot",
                   return_value=projection) as phone:
            prompt = build_core_reply_prompt(
                self._application(), self._context(ScopeKind.GROUP),
                NS(text="我在美团上看到一家店", event_id="phone-group"), at=AT)
        self.assertNotIn("phone_context", json.loads(prompt.perception_context))
        self.assertFalse(phone.called)

    def test_empty_phone_source_adds_no_instruction(self):
        with patch("astrbot_host.core_reply_context.phone_scene_snapshot", return_value=None):
            prompt = build_core_reply_prompt(
                self._application(), self._context(), NS(text="在吗", event_id="phone-empty"), at=AT)
        self.assertNotIn("phone_context", json.loads(prompt.perception_context))
        self.assertNotIn(PHONE_CONTEXT_INSTRUCTION, prompt.perception_instructions)


class PhoneHostAdapterTests(unittest.TestCase):
    def test_adapter_requires_private_target_role_and_consent(self):
        service = Mock()
        service.mobile_context.return_value = _mobile_snapshot()
        registry = Mock()
        registry.active_service.return_value = service
        app = NS(runtime=object(), native_tool_port=registry)
        actor = NS(principal=NS(native_account_id="user-1"))
        context = NS(scope=NS(kind=ScopeKind.PRIVATE), actor=actor,
                     role_binding=NS(role=NS()))
        with patch("astrbot_host.core_reply_health._role_enabled", return_value=True), \
             patch("astrbot_host.core_reply_health._consent_active", return_value=True):
            result = phone_scene_snapshot(app, context, AT)
        self.assertEqual(result["app"], "美团")
        service.mobile_context.assert_called_once_with("user-1")

        with patch("astrbot_host.core_reply_health._role_enabled", return_value=True), \
             patch("astrbot_host.core_reply_health._consent_active", return_value=False):
            self.assertIsNone(phone_scene_snapshot(app, context, AT))

        context.scope.kind = ScopeKind.GROUP
        self.assertIsNone(phone_scene_snapshot(app, context, AT))


if __name__ == "__main__":
    unittest.main()
