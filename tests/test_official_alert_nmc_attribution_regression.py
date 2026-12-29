"""Regression tests for NMC official alert attribution without duplicate lines."""

from __future__ import annotations

from datetime import timedelta
import json
import unittest

from astrbot_host.nmc_alerts import CHINA_TZ, normalize_nmc_alerts
from companion_v2.conversation.foreground import BackgroundPromptTrigger
from companion_v2.proactive.official_alert_events import (
    NMC_SOURCE_URL,
    SOURCE_OWNER,
    SOURCE_URL,
    attribution_suffix,
)
from tests.contact_schedule_support import ContactScheduleFixture
from tests.test_proactive_official_alert_events import ALERT_LOCATION_JSON
from tests.test_role_tool_loop import answered


class _NMCStubPort:
    provider = "nmc"

    def __init__(self, clock, title="目标城市气象台发布目标镇街大风黄色预警"):
        self.clock = clock
        self.title = title
        self.calls = 0

    async def fetch(self, location):
        self.calls += 1
        payload = {
            "msg": "success",
            "data": {
                "page": {
                    "list": [{
                        "alertid": "nmc-alert-1",
                        "title": self.title,
                        "issuetime": self.clock.now().astimezone(CHINA_TZ).strftime("%Y/%m/%d %H:%M"),
                    }],
                },
            },
        }
        return normalize_nmc_alerts(payload, location, self.clock.now())


class OfficialAlertNMCAttributionTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    def test_attribution_suffix_formats_nmc_without_duplicate_agency_or_url(self):
        nmc_suffix = attribution_suffix(("中国气象局", NMC_SOURCE_URL), provider="nmc")
        self.assertEqual(nmc_suffix, "\n\n来源：中国气象局 " + NMC_SOURCE_URL)

        nmc_with_extra = attribution_suffix(
            ("中国气象局", NMC_SOURCE_URL, "预警信息仅供参考"),
            provider="nmc",
        )
        self.assertEqual(nmc_with_extra, "\n\n来源：中国气象局 " + NMC_SOURCE_URL + "\n预警信息仅供参考")

        qweather_suffix = attribution_suffix(("https://developer.qweather.com/attribution.html",), provider="qweather")
        self.assertEqual(
            qweather_suffix,
            "\n\n来源：和风天气 " + SOURCE_URL + "\nhttps://developer.qweather.com/attribution.html",
        )

    async def test_nmc_alert_delivery_uses_single_nmc_attribution_line(self):
        host, batch = await self.scheduled()
        app = host.application
        context = self.context(app, batch)
        from companion_v2.role_work.state.management import StateManagement

        manager = StateManagement(app, context)
        before = manager.status(self.core).unwrap()
        manager.command(self.core, {
            "action": "configure",
            "operation_key": "nmc-alert-location",
            "edit_token": before["edit_token"],
            "role_edit_token": before["role_edit_token"],
            "changes": {"planning_weather_location": ALERT_LOCATION_JSON},
        }).unwrap()
        self.settings(app, {
            "chat.enabled": False,
            "official_weather_alert_enabled": True,
            "affection.enabled": False,
            "care.enabled": False,
            "play.enabled": False,
            "repair.enabled": False,
            "invitation.enabled": False,
        }).unwrap()

        async def respond(envelope):
            if isinstance(envelope.original.event, BackgroundPromptTrigger) and any(
                item.owner == SOURCE_OWNER for item in envelope.original.context.materials
            ):
                return answered(json.dumps({
                    "decision": "send",
                    "text": "注意防范大风。",
                    "coverage": "covered",
                    "coverage_quote": "目标城市气象台发布目标镇街大风黄色预警",
                }, ensure_ascii=False))
            if isinstance(envelope.original.event, BackgroundPromptTrigger):
                return answered('{"decision":"send","text":"刚想起上次的话题。"}')
            return answered("记住了。")

        self.model_behavior = respond
        port = _NMCStubPort(self.clock)
        app.contact_schedule.official_alert_events.port = port

        self.advance(app, 60)
        await self.automatic_delivery(app)
        await self.until(lambda: not app.contact_schedule.active_handles, seconds=8)

        self.assertEqual(port.calls, 1)
        contacts = self.contacts(app)
        self.assertEqual(len(contacts), 1)
        body = contacts[0]["body"]
        self.assertIn("来源：中国气象局 " + NMC_SOURCE_URL, body)
        self.assertNotIn("和风天气", body)
        self.assertEqual(body.count("中国气象局"), 1)
        self.assertEqual(body.count(NMC_SOURCE_URL), 1)


if __name__ == "__main__":
    unittest.main()
