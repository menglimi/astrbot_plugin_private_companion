"""Regress burst self-exclusion at the real delivery before-dispatch fence."""

from __future__ import annotations

import json
import unittest

from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.conversation.foreground import BackgroundPromptTrigger
from companion_v2.conversation.reply_settings import GROUP as PRESENTATION_GROUP
from companion_v2.conversation.text_processing import TEXT_DEFAULTS
from companion_v2.proactive.configuration import GROUP
from tests.contact_schedule_support import ContactScheduleFixture
from tests.test_role_tool_loop import answered


class ProactiveBurstSelfExclusionTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    def presentation_settings(self, app, context, changes):
        target = ConfigTarget(
            context.scope.installation_id,
            ConfigLayer.WINDOW,
            context.role_binding.role,
            context.scope,
        )
        snapshot = app.configuration.read(
            self.important,
            target=target,
            group_id=PRESENTATION_GROUP,
            observed_at=self.clock.now(),
        ).unwrap()
        return app.configuration.patch(
            self.important,
            target=target,
            group_id=PRESENTATION_GROUP,
            expected_edit_token=snapshot.edit_token,
            changes={PRESENTATION_GROUP + "." + key: value for key, value in changes.items()},
            operation=self.operation(context.scope, owner=PRESENTATION_GROUP),
            observed_at=self.clock.now(),
        )

    async def test_second_burst_succeeds_at_dispatch_fence_and_excludes_only_itself(self):
        host, batch = await self.scheduled()
        app = host.application
        context = self.context(app, batch)
        dispatched = []

        async def send_before_dispatch(envelope):
            envelope.before_dispatch()
            dispatched.append(envelope.text)
            self.sent.append(envelope)
            return self.receipt(envelope, "delivered")

        self.send_behavior = send_before_dispatch
        self.presentation_settings(app, context, {
            "enabled": True,
            "llm_controlled": True,
            "rules_enabled": False,
            "part_gap_ms": 0,
            **TEXT_DEFAULTS,
            "content_cleanup_enabled": True,
            "content_cleanup_words": json.dumps(["\n"], ensure_ascii=False),
        }).unwrap()
        self.settings(app, {
            "enable_proactive_burst": True,
            "proactive_burst_max_messages": 2,
            "proactive_burst_gap_min_seconds": 60,
            "proactive_burst_gap_max_seconds": 60,
            "proactive_closing_contacts_threshold": 3,
            "proactive_closing_grace_minutes": 60,
            "max_contacts_24h": 8,
            "dedup_enabled": False,
            **{purpose + ".enabled": False for purpose in ("affection", "care", "play", "repair", "invitation")},
        }).unwrap()

        call_number = 0

        async def write_burst(envelope):
            nonlocal call_number
            if not isinstance(envelope.original.event, BackgroundPromptTrigger):
                return answered("记住了。")
            call_number += 1
            if call_number == 1:
                return answered('{"decision":"send","text":"手腕有点酸，先歇口气"}')
            return answered(json.dumps({
                "decision": "send",
                "text": "冰箱里最后那盒焦糖甜点。\n<<PRIVATE_COMPANION_SPLIT>>\n今天可就归我一个人了。",
            }, ensure_ascii=False))

        self.model_behavior = write_burst
        self.advance(app, 60)
        await self.automatic_delivery(app, count=1)
        first_contact_id = self.contacts(app)[0]["contact_id"]

        self.advance(app, 65)
        await self.until(lambda: len(dispatched) >= 3 or app.state == "faulted")
        self.assertEqual(app.state, "running", app.failure_code)
        second_contact = self.contacts(app)[1]
        second_contact_id = second_contact["contact_id"]
        await self.until(lambda: len(app.runtime.read_all(
            "SELECT state FROM background_deliveries "
            "WHERE json_extract(request_json, '$.source_ref') = ? AND state = 'delivered'",
            (second_contact_id,),
        )) == 2)

        rows = app.runtime.read_all(
            "SELECT state FROM background_deliveries WHERE json_extract(request_json, '$.source_ref') = ?",
            (second_contact_id,),
        )
        self.assertEqual([row["state"] for row in rows], ["delivered", "delivered"])
        self.assertEqual(
            json.loads(second_contact["record_json"])["automatic_origin"]["burst_event"]["origin_contact_id"],
            first_contact_id,
        )
        self.assertIn("冰箱里最后那盒焦糖甜点。", dispatched)
        self.assertIn("今天可就归我一个人了。", dispatched)

        now = self.clock.now()
        with app.runtime.transaction() as connection:
            connection.execute(
                "UPDATE background_deliveries SET state = 'dispatched', delivered_at = NULL "
                "WHERE json_extract(request_json, '$.source_ref') = ?",
                (first_contact_id,),
            )
        current_excluded = app.proactive.history.interaction(
            context, now, action=GROUP, exclude_contact_id=second_contact_id,
        )
        self.assertEqual(current_excluded["unresolved_contacts"], 1)
        other_excluded = app.proactive.history.interaction(
            context, now, action=GROUP, exclude_contact_id=first_contact_id,
        )
        self.assertEqual(other_excluded["unresolved_contacts"], 0)


if __name__ == "__main__":
    unittest.main()
