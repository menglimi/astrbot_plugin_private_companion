"""Regression tests for self-review daily pin cache invalidation and restart persistence."""

from __future__ import annotations

from datetime import timedelta
import json
import unittest

from astrbot_host.core_reply_extra_slimmer import DAILY_PIN_METADATA_NS, DailyPinnedHoistCache
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.model_gateway.routing import configuration_fields
from companion_v2.role_work.journal.self_review_service import OUTPUT_FORMAT, self_review_profile
from tests.test_host_application import HostFixture
from tests.test_role_tool_loop import answered


class SelfReviewPinInvalidateTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (self_review_profile("primary", max_output_tokens=64),)
        self.registry = FieldRegistry(version="self-review-pin.v1", fields=configuration_fields(self.profiles))

    async def _seed_delivered_turn(self, host, text="hello"):
        app = host.application
        batch = host.receive(self.event(text)).unwrap()
        self.advance(app)
        self.assertEqual((await self.done(app, batch))["state"], "complete")
        return self.context(app, batch)

    async def test_cold_start_auto_accept_clears_persisted_pin_rows_and_survives_invalidation_error(self):
        host = await self.start()
        app = host.application
        context = await self._seed_delivered_turn(host, "first turn")
        app.state_maintenance.bind(context, "原角色人格提示")

        local_day = self.clock.now().date().isoformat()
        pin_cache = DailyPinnedHoistCache(runtime=app.runtime)
        pinned_text = pin_cache.get_or_pin(
            role_key=context.key,
            scope_kind=context.scope.kind.value,
            local_day=local_day,
            section="self_review",
            loader=lambda: "旧复盘建议",
            active_ids=frozenset({"old-item"}),
        )
        self.assertEqual(pinned_text, "旧复盘建议")

        # Simulate process restart before any foreground reply initializes app._daily_pin_cache.
        app._daily_pin_cache = None
        persisted_before = app.runtime.read_all(
            "SELECT key FROM runtime_metadata WHERE key GLOB ?",
            (DAILY_PIN_METADATA_NS + "*",),
        )
        self.assertEqual(len(persisted_before), 1)

        async def respond(envelope):
            if envelope.original.output_format != OUTPUT_FORMAT:
                return answered("收到，继续聊。")
            material = json.loads(envelope.original.context.materials[0].payload)
            handles = [item["handle"] for item in material["evidence"]]
            return answered(json.dumps({
                "summary": "补记一条自动采纳建议。",
                "guidance": [{
                    "kind": "try_next_time",
                    "observation": "回答略快。",
                    "next_action": "下次先确认对方细节再接话。",
                    "confidence": 0.8,
                    "evidence_handles": handles[:1],
                    "expires_at": (self.clock.now() + timedelta(hours=6)).isoformat(),
                }],
            }, ensure_ascii=False))

        self.model_behavior = respond
        report = await app.self_review.run(context, "原角色人格提示")
        self.assertEqual(report["state"], "succeeded", report)

        persisted_after = app.runtime.read_all(
            "SELECT key FROM runtime_metadata WHERE key GLOB ?",
            (DAILY_PIN_METADATA_NS + "*",),
        )
        self.assertEqual(persisted_after, ())

        # Hydrating a fresh cache after restart must NOT recover the invalidated morning pin.
        fresh_cache = DailyPinnedHoistCache(runtime=app.runtime)
        refreshed = fresh_cache.get_or_pin(
            role_key=context.key,
            scope_kind=context.scope.kind.value,
            local_day=local_day,
            section="self_review",
            loader=lambda: "新自动采纳建议",
            active_ids=frozenset({"old-item", "new-item"}),
        )
        self.assertEqual(refreshed, "新自动采纳建议")

        # Post-commit pin invalidation failure must never abort an already-committed review run.
        self.clock.advance(timedelta(days=1))
        await self._seed_delivered_turn(host, "second turn")
        await self._seed_delivered_turn(host, "third turn")

        class _BrokenCache:
            def invalidate(self, **_kwargs):
                raise RuntimeError("cache unavailable")

        app._daily_pin_cache = _BrokenCache()
        second_report = await app.self_review.run(context, "原角色人格提示")
        self.assertEqual(second_report["state"], "succeeded", second_report)


if __name__ == "__main__":
    unittest.main()
