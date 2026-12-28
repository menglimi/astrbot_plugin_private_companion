"""回归：city-only 位置（无 alert_area）不轮询官方预警；带目标镇街的正常路径照常送达。"""

import asyncio
from datetime import timedelta
import json
import unittest

from companion_v2.conversation.foreground import BackgroundPromptTrigger
from companion_v2.proactive.official_alert_events import SOURCE_OWNER, SOURCE_URL
from companion_v2.role_work.state.management import StateManagement
from tests.contact_schedule_support import ContactScheduleFixture
from tests.test_planning_weather import LOCATION_JSON
from tests.test_proactive_official_alert_events import ALERT_LOCATION_JSON, AlertPort
from tests.test_role_tool_loop import answered


class CityOnlyAlertRegressionTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    async def setup_alerts(self, location_json):
        host, batch = await self.scheduled()
        app = host.application
        context = self.context(app, batch)
        manager = StateManagement(app, context)
        before = manager.status(self.core).unwrap()
        manager.command(self.core, dict(action="configure", operation_key="official-alert-location",
            edit_token=before["edit_token"], role_edit_token=before["role_edit_token"],
            changes={"planning_weather_location": location_json})).unwrap()
        self.settings(app, {"chat.enabled": False, "official_weather_alert_enabled": True}).unwrap()
        return app, context

    def alert(self):
        now = self.clock.now()
        return {"id": "alert-1", "senderName": "当地气象台",
            "issuedTime": (now - timedelta(minutes=1)).isoformat(),
            "messageType": {"code": "alert", "supersedes": []},
            "eventType": {"name": "大风", "code": "1006"}, "severity": "moderate",
            "effectiveTime": (now - timedelta(minutes=1)).isoformat(),
            "expireTime": (now + timedelta(hours=1)).isoformat(),
            "headline": "大风预警", "description": "全市发布大风预警，请注意防范", "instruction": "留意官方更新"}

    @staticmethod
    def alert_origins(app):
        rows = app.runtime.read_all("SELECT record_json FROM proactive_contacts", ())
        return [json.loads(row["record_json"]).get("automatic_origin", {}).get("official_alert_event")
                for row in rows
                if json.loads(row["record_json"]).get("automatic_origin", {}).get("official_alert_event")]

    async def test_city_only_location_never_polls_even_after_worker_settles(self):
        """既有用例只在 advance() 后立刻断言；这里等 worker 真正跑完后再断言，堵住假通过。"""
        app, context = await self.setup_alerts(LOCATION_JSON)
        port = AlertPort(self.clock, [[self.alert()]])
        events = app.contact_schedule.official_alert_events
        events.port = port
        preferences = self.preferences(app, context)
        self.assertIsNone(events.select(context, preferences, self.clock.now()))
        self.advance(app, 60)
        app.contact_schedule.advance()
        self.assertEqual(port.calls, 0)
        # 等本轮 worker（若有）跑完，再多让出几轮事件循环，确认没有任何迟到的轮询。
        await self.until(lambda: not app.contact_schedule.active_handles, seconds=8)
        for _ in range(20):
            await asyncio.sleep(0.02)
        self.assertEqual(port.calls, 0)
        self.assertEqual(self.alert_origins(app), [])
        self.assertEqual(app.runtime.read_one(
            "SELECT COUNT(*) FROM proactive_official_alert_polls", ())[0], 0)
        self.assertEqual(app.runtime.read_one(
            "SELECT COUNT(*) FROM proactive_official_alerts", ())[0], 0)
        skips = [json.loads(row["record_json"]) for row in self.contacts(app)
                 if json.loads(row["record_json"]).get("skip_reason") == "source_coverage"]
        self.assertEqual(skips, [])
        await app.close()

    async def test_location_with_alert_area_still_polls_and_delivers(self):
        app, context = await self.setup_alerts(ALERT_LOCATION_JSON)

        async def send_with_quote(envelope):
            if isinstance(envelope.original.event, BackgroundPromptTrigger) and any(
                    item.owner == SOURCE_OWNER for item in envelope.original.context.materials):
                return answered(json.dumps({"decision": "send", "text": "请留意预警。",
                    "coverage": "covered", "coverage_quote": "全市发布大风预警"}, ensure_ascii=False))
            return await super(CityOnlyAlertRegressionTests, self).generate(envelope)

        self.model_behavior = send_with_quote
        port = AlertPort(self.clock, [[self.alert()]])
        app.contact_schedule.official_alert_events.port = port
        events = app.contact_schedule.official_alert_events
        self.assertIsNotNone(events.select(context, self.preferences(app, context), self.clock.now()))
        self.advance(app, 60)
        app.contact_schedule.advance()
        await self.automatic_delivery(app)
        self.assertEqual(port.calls, 1)
        record = self.contacts(app)[0]
        self.assertIn("来源：和风天气 " + SOURCE_URL, record["body"])
        self.assertEqual(json.loads(record["record_json"])["decision"], "send")
        self.assertEqual(len(self.alert_origins(app)), 1)
        await app.close()


if __name__ == "__main__":
    unittest.main()
