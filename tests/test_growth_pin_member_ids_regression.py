"""Regression test: growth daily pin must recheck member IDs like self_review (#P3-06)."""

from __future__ import annotations

from datetime import timedelta, timezone
import json
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest

from tests import astrbot_data_root  # noqa: F401  (must precede astrbot imports)

from astrbot_host.core_reply_context import build_core_reply_prompt
from astrbot_host.core_reply_extra_slimmer import DailyPinnedHoistCache
from companion_v2.conversation.foreground import ContextContribution, ContributionState
from companion_v2.execution.models import TaskContext, digest
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import (
    AuthenticatedHostPrincipal,
    ResolvedIdentity,
    RoleBinding,
)
from companion_v2.storage.runtime import StorageRuntime


NOW = datetime(2026, 12, 6, 6, 30, 12, 123456, tzinfo=timezone.utc)


def _private_context(key: str = "priv:growth-pin", role_id: str = "role-a") -> TaskContext:
    scope = ScopeRef(
        "inst-cache", "aiocqhttp", ScopeKind.PRIVATE, "user-100", "bot-1", "acct-1", "conv-1", key,
    )
    principal = AuthenticatedHostPrincipal("inst-cache", "host-1", "aiocqhttp", "user-100", "bot-1", "acct-1")
    actor = ResolvedIdentity(principal, SubjectRef("inst-cache", SubjectKind.HUMAN, "user-100"), "bind-1", 1, 1)
    role_binding = RoleBinding(scope, SubjectRef("inst-cache", SubjectKind.BOT, role_id), 1)
    return TaskContext(actor, role_binding, AudienceRef(scope, (actor.subject,)))


def _stub_messages(**overrides):
    base = {
        "acquaintance": NS(card_contribution=lambda *_a, **_kw: None),
        "relationship_profile_context": None,
        "memory_context": None,
        "relationship_context": None,
        "life_context": None,
        "role_growth_context": None,
        "role_self_review_context": None,
        "open_items_context": None,
        "role_state_context": None,
        "expression_style_context": None,
        "proactive_inspirations": None,
        "calendar_context": None,
        "knowledge": None,
        "cross_window_context": None,
    }
    base.update(overrides)
    return NS(**base)


class GrowthPinMemberIdsRegressionTests(unittest.TestCase):
    def _make_app(self, runtime, growth_owner):
        return NS(
            runtime=runtime,
            background_history=None,
            messages=_stub_messages(role_growth_context=growth_owner),
            perception_settings=NS(capture=lambda *_a: {"settings": {
                "guidance": "",
                "calendar_enabled": False,
                "current_time_enabled": False,
                "calendar_timezone": "Asia/Shanghai",
                "platform_enabled": False,
                "model_route_enabled": False,
                "configured_modalities_enabled": False,
            }}),
            router=NS(profiles={}),
        )

    def test_growth_pin_refreshes_when_members_drop_and_persists_member_ids(self):
        ctx = _private_context()
        records = {"练琴": True, "背单词": True}

        class Growth:
            def capture(self, ctx, at, **options):
                return [title for title, active in records.items() if active]

            def contributions(self, titles, ctx, at):
                info = json.dumps({"context_at": "2026-12-06T06:30:12+00:00", "selection_partial": False})
                items = [ContextContribution(
                    "role-growth-context", "role.growth", "role_growth_context",
                    ContributionState.READY, info,
                )]
                for title in titles:
                    items.append(ContextContribution(
                        "growth:" + digest(title), "role.growth", "role_growth_skill",
                        ContributionState.READY, json.dumps({"title": title, "state": "active"}, ensure_ascii=False),
                    ))
                return tuple(items)

        def prompt(app, minutes):
            result = build_core_reply_prompt(
                app, ctx, NS(text="你好", event_id=f"e{minutes}"), at=NOW + timedelta(minutes=minutes),
            )
            return result.stable_instruction

        with TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="growth-pins")
            try:
                # Older installations persisted only rendered text, with no member IDs.
                DailyPinnedHoistCache(runtime=runtime).get_or_pin(
                    role_key=ctx.key, scope_kind="private", local_day="2026-12-06",
                    section="growth", loader=lambda: "旧版成长记录",
                )
                app = self._make_app(runtime, Growth())
                initial = prompt(app, 0)
                self.assertNotIn("旧版成长记录", initial)
                self.assertIn("练琴", initial)
                self.assertIn("背单词", initial)

                # Adding a record keeps the pin (superset of pinned IDs) to preserve the KV prefix.
                records["写生"] = True
                self.assertEqual(prompt(app, 1), initial)
                app = self._make_app(runtime, Growth())
                self.assertEqual(prompt(app, 4), initial)

                # A record paused/withdrawn mid-day shrinks the member set -> pin must refresh.
                records["练琴"] = False
                updated = prompt(app, 5)
                self.assertNotIn("练琴", updated)
                self.assertIn("背单词", updated)
                self.assertIn("写生", updated)

                # Refreshed pin (with new member IDs) survives a restart unchanged.
                app = self._make_app(runtime, Growth())
                self.assertEqual(prompt(app, 10), updated)
            finally:
                runtime.close()


if __name__ == "__main__":
    unittest.main()
