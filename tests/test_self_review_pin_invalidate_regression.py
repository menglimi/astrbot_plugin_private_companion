"""Regression: auto-accepted self-review guidance refreshes the same-day pin.

The daily-pinned ``self_review`` section is reused while its pinned member ids
stay a subset of the live ids, so a new item only rendered on the next local
day.  The background review writes auto-accepted guidance from a worker without
touching the pin cache; the new guidance therefore stayed invisible all day.
"""

from __future__ import annotations

from datetime import timedelta
import json
from types import SimpleNamespace as NS
import unittest

from astrbot_host.core_reply_context import build_core_reply_prompt
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.model_gateway.routing import configuration_fields
from companion_v2.role_work.journal.self_review_service import OUTPUT_FORMAT, self_review_profile
from tests.test_host_application import HostFixture
from tests.test_role_tool_loop import answered


class SelfReviewAutoAcceptPinInvalidationTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (self_review_profile("primary", max_output_tokens=128),)
        self.registry = FieldRegistry(version="s3b1-pin.v1", fields=configuration_fields(self.profiles))

    async def test_auto_accepted_guidance_refreshes_same_day_self_review_pin(self):
        next_guidance = {"kind": "keep", "note": "先接住对方的情绪再给建议。"}

        async def respond(envelope):
            if envelope.original.output_format != OUTPUT_FORMAT:
                return answered("收到，慢慢说。")
            material = json.loads(envelope.original.context.materials[0].payload)
            handle = material["evidence"][0]["handle"]
            return answered(json.dumps({"summary": "本窗口有可保留的回应节奏。", "guidance": [{
                "kind": next_guidance["kind"], "observation": next_guidance["note"],
                "next_action": next_guidance["note"], "confidence": 0.8,
                "evidence_handles": [handle],
                "expires_at": (self.clock.now() + timedelta(hours=6)).isoformat(),
            }]}, ensure_ascii=False))

        host = await self.start()
        app = host.application
        self.model_behavior = respond
        for idx in range(2):
            self.clock.advance(timedelta(minutes=2))
            batch = host.receive(self.event(f"s3b1-turn-{idx}", text=f"聊聊第 {idx} 句", at=self.clock.now())).unwrap()
            self.advance(app)
            self.assertEqual((await self.done(app, batch))["state"], "complete")
        context = self.context(app, batch)
        app.state_maintenance.bind(context, "原角色人格提示")

        report = await app.self_review.run(context, "原角色人格提示")
        self.assertEqual(report["state"], "succeeded", report)
        first = "先接住对方的情绪再给建议。"
        pinned = build_core_reply_prompt(app, context, NS(text="在吗", event_id="s3b1-pin-1"), at=self.clock.now())
        self.assertIn(first, pinned.stable_instruction)
        cache = getattr(app, "_daily_pin_cache", None)
        self.assertIsNotNone(cache)
        self.assertTrue(any(key[0] == context.key and key[3] == "self_review" for key in cache._entries))

        # A later review on the same local day auto-accepts one more guidance item.
        next_guidance.update(kind="try_next_time", note="没把握时先问一句再继续。")
        self.clock.advance(timedelta(minutes=3))
        batch = host.receive(self.event("s3b1-turn-2", text="还有件事想问你", at=self.clock.now())).unwrap()
        self.advance(app)
        self.assertEqual((await self.done(app, batch))["state"], "complete")
        report = await app.self_review.run(context, "原角色人格提示")
        self.assertEqual(report["state"], "succeeded", report)
        refreshed = build_core_reply_prompt(app, context, NS(text="刚说到哪了", event_id="s3b1-pin-2"), at=self.clock.now())
        self.assertIn("没把握时先问一句再继续。", refreshed.stable_instruction)
        self.assertIn(first, refreshed.stable_instruction)


if __name__ == "__main__":
    unittest.main()
