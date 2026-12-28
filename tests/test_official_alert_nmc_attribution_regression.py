"""Regression: NMC-sourced official alerts must be attributed to 中国气象局, never 和风天气."""

import asyncio
from datetime import timedelta
import json
import unittest

from astrbot_host.nmc_alerts import CHINA_TZ, normalize_nmc_alerts
from companion_v2.conversation.foreground import BackgroundPromptTrigger
from companion_v2.proactive.official_alert_events import (
    NMC_SOURCE_URL, SOURCE_OWNER, SOURCE_URL, attribution_suffix,
)
from companion_v2.role_work.state.management import StateManagement
from tests.contact_schedule_support import ContactScheduleFixture
from tests.test_planning_weather import LOCATION_JSON
from tests.test_role_tool_loop import answered


NMC_ATTRIBUTIONS = ["中国气象局", NMC_SOURCE_URL]
QWEATHER_ATTRIBUTIONS = ["https://developer.qweather.com/attribution.html", "预警数据以官方发布为准。"]


class AttributionSuffixProviderTests(unittest.TestCase):
    def test_nmc_provider_uses_nmc_header_and_keeps_newline_layout(self):
        suffix = attribution_suffix(NMC_ATTRIBUTIONS, "nmc")
        self.assertEqual(suffix, "\n\n来源：中国气象局 " + NMC_SOURCE_URL + "\n" + "\n".join(NMC_ATTRIBUTIONS))
        self.assertNotIn("和风天气", suffix)
        self.assertNotIn(SOURCE_URL, suffix)

    def test_default_and_qweather_provider_keep_qweather_header(self):
        expected = "\n\n来源：和风天气 " + SOURCE_URL + "\n" + "\n".join(QWEATHER_ATTRIBUTIONS)
        self.assertEqual(attribution_suffix(QWEATHER_ATTRIBUTIONS), expected)
        self.assertEqual(attribution_suffix(QWEATHER_ATTRIBUTIONS, "qweather"), expected)


class NmcAttributionEndToEndTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    async def generate(self, envelope):
        if self.model_behavior:
            return await self.model_behavior(envelope)
        if isinstance(envelope.original.event, BackgroundPromptTrigger) and any(
                item.owner == SOURCE_OWNER for item in envelope.original.context.materials):
            self.called.append(envelope)
            return answered(json.dumps({"decision": "send", "text": "请留意预警。",
                "coverage": "covered", "coverage_quote": "目标镇街发布大风黄色预警信号"},
                ensure_ascii=False))
        return await super().generate(envelope)

    async def test_nmc_alert_contact_is_attributed_to_nmc_not_qweather(self):
        host, batch = await self.scheduled()
        app = host.application
        context = self.context(app, batch)
        clock = self.clock
        manager = StateManagement(app, context)
        before = manager.status(self.core).unwrap()
        alert_location = json.dumps({**json.loads(LOCATION_JSON), "alert_city": "目标城市",
                                     "alert_area": "目标镇街"}, ensure_ascii=False)
        manager.command(self.core, dict(action="configure", operation_key="official-alert-location",
            edit_token=before["edit_token"], role_edit_token=before["role_edit_token"],
            changes={"planning_weather_location": alert_location})).unwrap()
        self.settings(app, {"chat.enabled": False, "official_weather_alert_enabled": False,
                            "affection.enabled": False, "care.enabled": False, "play.enabled": False,
                            "repair.enabled": False, "invitation.enabled": False}).unwrap()
        await asyncio.sleep(0.2)

        class NmcPort:
            provider = "nmc"
            calls = 0

            async def fetch(self, location):
                NmcPort.calls += 1
                now_cn = clock.now().astimezone(CHINA_TZ)
                payload = {"data": {"page": {"list": [{
                    "alertid": "nmc-1",
                    "issuetime": (now_cn - timedelta(minutes=1)).strftime("%Y/%m/%d %H:%M"),
                    "title": "目标镇街发布大风黄色预警信号", "url": "/publish/alarm/1.html"}]}}}
                return normalize_nmc_alerts(payload, location, clock.now())

        app.contact_schedule.official_alert_events.port = NmcPort()
        self.advance(app, 60)
        app.contact_schedule.advance()
        await asyncio.sleep(0.2)
        self.settings(app, {"official_weather_alert_enabled": True}).unwrap()
        app.contact_schedule.advance()
        await self.automatic_delivery(app)
        self.assertEqual(NmcPort.calls, 1)
        record = self.contacts(app)[0]
        body = record["body"]
        self.assertEqual(json.loads(record["record_json"])["decision"], "send")
        self.assertIn("来源：中国气象局 " + NMC_SOURCE_URL + "\n" + "\n".join(NMC_ATTRIBUTIONS), body)
        self.assertNotIn("和风天气", body)
        self.assertNotIn(SOURCE_URL, body)
        material = next(item for item in self.contact_calls()[0].original.context.materials
                        if item.owner == SOURCE_OWNER)
        payload = json.loads(material.payload)
        self.assertEqual(payload["provider"], "nmc")
        self.assertEqual(payload["attributions"], NMC_ATTRIBUTIONS)


if __name__ == "__main__":
    unittest.main()
