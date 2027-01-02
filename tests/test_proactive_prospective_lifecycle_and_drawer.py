"""Tests for organic soft-miss fade, 1-deep life_lease pause/resume,
and reload-safe MultiHostWebAPI prospective drawer endpoints.
"""

from __future__ import annotations

from dataclasses import replace as dc_replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

try:
    from astrbot.api.web import PluginRequest, bind_request_context
    from starlette.requests import Request
    from astrbot_host.native_perception_api import PREFIX as NATIVE_PREFIX
    from tests import multi_host_support as multi_support
    from tests import test_astrbot_staging_host as support
    _ASTRBOT_WEB_AVAILABLE = True
except ModuleNotFoundError:
    PluginRequest = bind_request_context = Request = None
    NATIVE_PREFIX = ""
    multi_support = support = None
    _ASTRBOT_WEB_AVAILABLE = False

from companion_v2.agenda.models import AgendaTarget
from companion_v2.agenda.service import AgendaService
from companion_v2.foundation.refs import OperationRef, SourceRef, VersionRef
from companion_v2.memory.models import Proposal
from companion_v2.sources.models import SourceRecord
from companion_v2.proactive.prospective import (
    SOFT_MISS_FADE_THRESHOLD,
    apply_stage1_prospective_outcome,
    build_stage1_prospective_bundle,
    commit_delivered_prospective_activation,
    project_drawer_items,
    read_prospective_state,
    reconcile_prospective_reengagement,
    record_soft_miss,
)
from companion_v2.role_work.state.continuity import (
    LIFE_LEASE_PAUSED_DEFAULT_TTL_MINUTES,
    apply_life_lease,
    clear_life_lease,
    continuity_snapshot,
    pause_active_life_lease,
    read_active_life_lease,
    read_paused_life_lease,
    read_paused_private_activity_label,
    read_private_activity_label,
    resume_paused_life_lease,
)
from tests.proactive_support import ContactFixture


class SoftMissOrganicFadeTests(ContactFixture):
    def setUp(self):
        super().setUp()
        self.t0 = datetime(2026, 12, 27, 8, 30, tzinfo=timezone.utc)
        self.ctx = self.contact_context()

    def _recurring_external_payload(self, *, soft_miss_count: int = 0) -> dict:
        return {
            "provider_id": "external_memory_demo",
            "open_loops": [
                {
                    "id": "ritual-walk-1",
                    "topic": "晚饭后顺口问一句要不要一起散步",
                    "kind": "ritual",
                    "owner": "both",
                    "recurrence": "daily",
                    "soft_miss_count": soft_miss_count,
                }
            ],
        }

    def test_pure_domain_drawer_fallback_label_is_plugin_name_agnostic(self):
        bundle = build_stage1_prospective_bundle(
            self.runtime, self.ctx, at=self.t0, external_payload=self._recurring_external_payload()
        )
        cards = project_drawer_items(bundle)
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["source_label"], "外部记忆")

    def test_soft_miss_once_allows_single_gentle_mention_and_dedups_within_window(self):
        ext = self._recurring_external_payload(soft_miss_count=0)
        bundle = build_stage1_prospective_bundle(
            self.runtime, self.ctx, at=self.t0, external_payload=ext
        )
        self.assertEqual(len(bundle.intentions), 1)
        self.assertNotIn("gentle_mention_only", bundle.intentions[0].stage1_dict())

        # Unrelated skip (without targeting this ritual) MUST NOT increment soft_miss_count!
        unrelated_outcome = apply_stage1_prospective_outcome(
            self.runtime,
            self.ctx,
            bundle,
            {"decision": "skip", "skip_reason": "no_natural_opening"},
            at=self.t0,
            purpose="greeting",
        )
        self.assertEqual(unrelated_outcome["soft_missed"], [])

        # Targeted natural skip on recurring ritual increments soft_miss_count -> 1 (still eligible, gentle only).
        outcome_1 = apply_stage1_prospective_outcome(
            self.runtime,
            self.ctx,
            bundle,
            {"decision": "skip", "skip_reason": "no_natural_opening", "skipped_intention_id": "ritual-walk-1"},
            at=self.t0,
            purpose="greeting",
        )
        self.assertEqual(len(outcome_1["soft_missed"]), 1)
        self.assertEqual(outcome_1["soft_missed"][0]["soft_miss_count"], 1)
        self.assertFalse(outcome_1["soft_missed"][0]["faded"])

        # Repeated skip 3h later inside the 12h dedup window does NOT double-count.
        outcome_dedup = apply_stage1_prospective_outcome(
            self.runtime,
            self.ctx,
            bundle,
            {"decision": "skip", "skip_reason": "no_natural_opening", "skipped_intention_id": "ritual-walk-1"},
            at=self.t0 + timedelta(hours=3),
            purpose="greeting",
        )
        self.assertTrue(outcome_dedup["soft_missed"][0].get("deduped"))
        self.assertEqual(outcome_dedup["soft_missed"][0]["soft_miss_count"], 1)

        # Item remains gently visible in Stage 1 with gentle_mention_only=True.
        after_one = build_stage1_prospective_bundle(
            self.runtime,
            self.ctx,
            at=self.t0 + timedelta(hours=4),
            external_payload=ext,
        )
        self.assertEqual(len(after_one.intentions), 1)
        self.assertEqual(after_one.intentions[0].soft_miss_count, 1)
        self.assertTrue(after_one.intentions[0].stage1_dict().get("gentle_mention_only"))

    def test_soft_miss_twice_cools_down_reversibly_and_revives_on_reset(self):
        from companion_v2.proactive.prospective import read_prospective_state, reset_soft_miss

        ext = self._recurring_external_payload(soft_miss_count=0)
        bundle = build_stage1_prospective_bundle(
            self.runtime, self.ctx, at=self.t0, external_payload=ext
        )
        apply_stage1_prospective_outcome(
            self.runtime,
            self.ctx,
            bundle,
            {"decision": "skip", "skip_reason": "no_natural_opening", "skipped_intention_id": "ritual-walk-1"},
            at=self.t0,
            purpose="greeting",
        )
        # Second targeted skip >12h later reaches threshold (>= 2) -> reversible fade (NOT permanent dismissed!).
        outcome_2 = apply_stage1_prospective_outcome(
            self.runtime,
            self.ctx,
            bundle,
            {"decision": "skip", "skip_reason": "repetitive", "skipped_intention_id": "ritual-walk-1"},
            at=self.t0 + timedelta(hours=14),
            purpose="followup",
        )
        self.assertEqual(outcome_2["soft_missed"][0]["soft_miss_count"], SOFT_MISS_FADE_THRESHOLD)
        self.assertTrue(outcome_2["soft_missed"][0]["faded"])

        raw_state = read_prospective_state(self.runtime, self.ctx)
        self.assertEqual(raw_state["dismissed"], {}, "soft-miss fade must NOT permanently erase via state['dismissed']")

        # Subsequent Stage-1 bundles automatically omit the faded ritual (zero nagging).
        after_two = build_stage1_prospective_bundle(
            self.runtime,
            self.ctx,
            at=self.t0 + timedelta(hours=16),
            external_payload=ext,
        )
        self.assertEqual(after_two.intentions, ())

        # Warm re-engagement via reset_soft_miss cleanly revives the faded ritual!
        self.assertTrue(
            reset_soft_miss(
                self.runtime,
                self.ctx,
                bundle.intentions[0].item_key,
                alt_keys=(bundle.intentions[0].intention_id,),
            )
        )
        revived = build_stage1_prospective_bundle(
            self.runtime,
            self.ctx,
            at=self.t0 + timedelta(hours=17),
            external_payload=ext,
        )
        self.assertEqual(len(revived.intentions), 1)
        self.assertEqual(revived.intentions[0].soft_miss_count, 0)

        # External payload already at soft_miss_count >= 2 is also immediately suppressed.
        ext_already_faded = self._recurring_external_payload(soft_miss_count=2)
        direct_bundle = build_stage1_prospective_bundle(
            self.runtime,
            self.ctx,
            at=self.t0,
            external_payload=ext_already_faded,
        )
        self.assertEqual(direct_bundle.intentions, ())

    def test_warm_activation_resets_soft_miss_across_all_keys(self):
        from companion_v2.conversation.native_turns import NativeConversationTurns

        ext = self._recurring_external_payload(soft_miss_count=0)
        bundle_0 = build_stage1_prospective_bundle(
            self.runtime, self.ctx, at=self.t0, external_payload=ext
        )
        record_soft_miss(
            self.runtime,
            self.ctx,
            bundle_0.intentions[0].item_key,
            at=self.t0,
            alt_keys=(bundle_0.intentions[0].intention_id,),
        )
        bundle_1 = build_stage1_prospective_bundle(
            self.runtime, self.ctx, at=self.t0 + timedelta(hours=2), external_payload=ext
        )
        self.assertEqual(bundle_1.intentions[0].soft_miss_count, 1)

        # Stage-1 send intent MUST NOT immediately erase soft_miss_count before delivery & user engagement!
        stage1_out = apply_stage1_prospective_outcome(
            self.runtime,
            self.ctx,
            bundle_1,
            {"decision": "send", "activated_intention_id": "ritual-walk-1"},
            at=self.t0 + timedelta(hours=3),
            purpose="chat",
        )
        self.assertIsNotNone(stage1_out["pending_activation"])
        self.assertEqual(stage1_out["seed_callbacks"], [])
        still_missed = build_stage1_prospective_bundle(
            self.runtime, self.ctx, at=self.t0 + timedelta(hours=3, minutes=5), external_payload=ext
        )
        self.assertEqual(still_missed.intentions[0].soft_miss_count, 1)

        # Confirmed delivery records awaiting_reengagement while keeping soft_miss_count=1 until user replies.
        delivered_at = self.t0 + timedelta(hours=3, minutes=10)
        commit_out = commit_delivered_prospective_activation(
            self.runtime,
            self.ctx,
            stage1_out["pending_activation"],
            at=delivered_at,
            contact_id="contact-ritual-1",
        )
        self.assertTrue(commit_out["awaiting_reengagement"])
        before_reply = build_stage1_prospective_bundle(
            self.runtime, self.ctx, at=self.t0 + timedelta(hours=3, minutes=30), external_payload=ext
        )
        self.assertEqual(before_reply.intentions[0].soft_miss_count, 1)

        # Real user reply strictly after delivery revives the ritual cleanly back to soft_miss_count=0!
        turns = NativeConversationTurns(self.runtime)

        class _ReplyIn:
            at = self.t0 + timedelta(hours=3, minutes=45)
            instruction = "测试人格"

        turns.admit(self.ctx, _ReplyIn(), "turn-reengage-1", None)
        # build_stage1_prospective_bundle MUST stay 100% read-only inside runtime.read_snapshot()
        # (never raising StorageOpenError by attempting a write transaction inside a read snapshot)!
        with self.runtime.read_snapshot():
            bundle_reset = build_stage1_prospective_bundle(
                self.runtime, self.ctx, at=self.t0 + timedelta(hours=4), external_payload=ext
            )
        self.assertEqual(len(bundle_reset.intentions), 1)
        self.assertEqual(bundle_reset.intentions[0].soft_miss_count, 0)
        self.assertNotIn("gentle_mention_only", bundle_reset.intentions[0].stage1_dict())
        # Persisted state is still untouched by the read snapshot until explicit write-path reconcile runs.
        self.assertTrue(read_prospective_state(self.runtime, self.ctx)["delivered_activations"])
        revived = reconcile_prospective_reengagement(self.runtime, self.ctx)
        self.assertTrue(revived)
        self.assertEqual(read_prospective_state(self.runtime, self.ctx)["delivered_activations"], {})
        self.assertEqual(read_prospective_state(self.runtime, self.ctx)["soft_misses"], {})

    def test_stale_delivered_activation_never_resurrects_faded_ritual(self):
        from companion_v2.proactive.prospective import _save_prospective_state

        ext = self._recurring_external_payload(soft_miss_count=0)
        b0 = build_stage1_prospective_bundle(self.runtime, self.ctx, at=self.t0, external_payload=ext)
        item_key = b0.intentions[0].item_key
        ritual_id = b0.intentions[0].intention_id

        # 1. Miss #1 at T0 -> gentle mention delivered & ignored at T0+2h -> Miss #2 (faded) at T0+15h.
        m1 = record_soft_miss(self.runtime, self.ctx, item_key, at=self.t0, alt_keys=(ritual_id,))
        self.assertEqual(m1["soft_miss_count"], 1)
        commit_delivered_prospective_activation(
            self.runtime,
            self.ctx,
            {"intention_id": ritual_id, "item_key": item_key, "origin_vibe": "confirmed", "alt_keys": [ritual_id], "has_soft_miss": True},
            at=self.t0 + timedelta(hours=2),
            contact_id="contact-ignored-1",
        )
        m2 = record_soft_miss(self.runtime, self.ctx, item_key, at=self.t0 + timedelta(hours=15), alt_keys=(ritual_id,))
        self.assertTrue(m2["faded"])
        # record_soft_miss immediately prunes the older delivered_activation from T0+2h.
        self.assertEqual(read_prospective_state(self.runtime, self.ctx)["delivered_activations"], {})

        # Unrelated user message 3 days later MUST NOT resurrect the faded ritual!
        revived = reconcile_prospective_reengagement(
            self.runtime, self.ctx, latest_user_input_at=self.t0 + timedelta(days=3),
        )
        self.assertEqual(revived, [])
        still_faded = build_stage1_prospective_bundle(
            self.runtime, self.ctx, at=self.t0 + timedelta(days=3, hours=1), external_payload=ext,
        )
        self.assertEqual(still_faded.intentions, ())

        # 2. Defense-in-depth on legacy persisted state: even if a stale delivered_activation with
        # delivered_at < last_missed_at already sits on disk, reconcile drops it WITHOUT wiping soft_misses!
        legacy_state = read_prospective_state(self.runtime, self.ctx)
        legacy_state["delivered_activations"][item_key] = {
            "delivered_at": (self.t0 + timedelta(hours=2)).isoformat(),
            "updated_at": (self.t0 + timedelta(hours=2)).isoformat(),
            "intention_id": ritual_id,
            "alt_keys": [item_key, ritual_id],
        }
        _save_prospective_state(self.runtime, self.ctx, legacy_state)
        revived_legacy = reconcile_prospective_reengagement(
            self.runtime, self.ctx, latest_user_input_at=self.t0 + timedelta(days=3),
        )
        self.assertEqual(revived_legacy, [])
        healed = read_prospective_state(self.runtime, self.ctx)
        self.assertEqual(healed["delivered_activations"], {})
        self.assertGreaterEqual(healed["soft_misses"][item_key]["count"], SOFT_MISS_FADE_THRESHOLD)

        # 3. Stale un-replied delivery past REENGAGEMENT_WINDOW_HOURS (72h) also drops without wiping soft_misses!
        other_key = "intent:external_open_loop:ritual-stale-window"
        record_soft_miss(self.runtime, self.ctx, other_key, at=self.t0, alt_keys=("ritual-stale-window",))
        commit_delivered_prospective_activation(
            self.runtime,
            self.ctx,
            {"intention_id": "ritual-stale-window", "item_key": other_key, "origin_vibe": "confirmed", "alt_keys": ["ritual-stale-window"], "has_soft_miss": True},
            at=self.t0 + timedelta(hours=1),
            contact_id="contact-stale-window-1",
        )
        revived_stale = reconcile_prospective_reengagement(
            self.runtime, self.ctx, latest_user_input_at=self.t0 + timedelta(days=4),
        )
        self.assertEqual(revived_stale, [])
        after_stale = read_prospective_state(self.runtime, self.ctx)
        self.assertNotIn(other_key, after_stale["delivered_activations"])
        self.assertEqual(after_stale["soft_misses"][other_key]["count"], 1)


class LifeLeasePauseResumeTests(ContactFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.t0 = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
        self.ctx = self.contact_context()

    def test_1_deep_pause_and_resume_preserves_private_label_and_remaining_minutes(self):
        applied = apply_life_lease(
            self.runtime,
            self.ctx,
            {"activity": "练古典吉他", "minutes": 45},
            at=self.t0,
            source_scope="private",
        )
        self.assertIsNotNone(applied)
        active = read_active_life_lease(self.runtime, self.ctx, now=self.t0 + timedelta(minutes=5))
        self.assertIsNotNone(active)
        self.assertEqual(read_private_activity_label(self.runtime, self.ctx, active), "练古典吉他")

        # User drops in to chat 15 minutes later -> pause active activity lease (default 180m TTL).
        paused = apply_life_lease(
            self.runtime,
            self.ctx,
            {"pause": True},
            at=self.t0 + timedelta(minutes=15),
            source_scope="private",
        )
        self.assertIsNotNone(paused)
        self.assertTrue(paused["paused"])
        self.assertEqual(paused["remaining_minutes"], 30)
        self.assertEqual(paused["activity"], "练古典吉他")

        # Active lease is released while paused slot holds the suspended clock (privacy-safe: NO raw activity).
        self.assertIsNone(read_active_life_lease(self.runtime, self.ctx, now=self.t0 + timedelta(minutes=20)))
        paused_view = read_paused_life_lease(self.runtime, self.ctx, now=self.t0 + timedelta(minutes=20))
        self.assertIsNotNone(paused_view)
        self.assertNotIn("activity", paused_view, "read_paused_life_lease must stay clock-only for privacy")
        self.assertEqual(paused_view["remaining_minutes"], 30)
        self.assertEqual(paused_view["ttl_remaining_minutes"], LIFE_LEASE_PAUSED_DEFAULT_TTL_MINUTES - 5)
        self.assertEqual(read_paused_private_activity_label(self.runtime, self.ctx, paused_view), "练古典吉他")

        snap = continuity_snapshot(self.runtime, self.ctx, now=self.t0 + timedelta(minutes=20))
        self.assertIsNone(snap["life_lease"])
        self.assertIsNotNone(snap["paused_life_lease"])
        self.assertNotIn("activity", snap["paused_life_lease"])
        self.assertEqual(snap["paused_life_lease"]["remaining_minutes"], 30)

        # Out-of-order delayed resume (at < paused_at) must be a pure no-op and NEVER wipe the paused lease!
        stale_resume = resume_paused_life_lease(
            self.runtime,
            self.ctx,
            at=self.t0 + timedelta(minutes=10),
            source_scope="private",
        )
        self.assertIsNone(stale_resume)
        still_paused = read_paused_life_lease(self.runtime, self.ctx, now=self.t0 + timedelta(minutes=21))
        self.assertIsNotNone(still_paused)
        self.assertEqual(still_paused["remaining_minutes"], 30)
        self.assertEqual(read_paused_private_activity_label(self.runtime, self.ctx, still_paused), "练古典吉他")

        # Chat wraps up 20 minutes later -> organically resume the paused activity.
        resumed = apply_life_lease(
            self.runtime,
            self.ctx,
            {"resume": True},
            at=self.t0 + timedelta(minutes=35),
            source_scope="private",
        )
        self.assertIsNotNone(resumed)
        self.assertTrue(resumed["resumed"])
        self.assertEqual(resumed["remaining_minutes"], 30)
        self.assertEqual(resumed["activity"], "练古典吉他")

        active_after = read_active_life_lease(self.runtime, self.ctx, now=self.t0 + timedelta(minutes=36))
        self.assertIsNotNone(active_after)
        self.assertEqual(read_private_activity_label(self.runtime, self.ctx, active_after), "练古典吉他")
        self.assertIsNone(read_paused_life_lease(self.runtime, self.ctx, now=self.t0 + timedelta(minutes=36)))

    def test_paused_slot_is_bounded_1_deep_and_expires_after_180_min_ttl(self):
        # Start and pause activity A.
        apply_life_lease(self.runtime, self.ctx, {"activity": "画水彩", "minutes": 40}, at=self.t0)
        pause_active_life_lease(self.runtime, self.ctx, at=self.t0 + timedelta(minutes=10))

        # Start and pause activity B -> overwrites single 1-deep slot (no unbounded stack).
        apply_life_lease(self.runtime, self.ctx, {"activity": "泡红茶", "minutes": 25}, at=self.t0 + timedelta(minutes=15))
        pause_active_life_lease(self.runtime, self.ctx, at=self.t0 + timedelta(minutes=20))
        paused_view = read_paused_life_lease(self.runtime, self.ctx, now=self.t0 + timedelta(minutes=25))
        self.assertIsNotNone(paused_view)
        self.assertNotIn("activity", paused_view)
        self.assertEqual(read_paused_private_activity_label(self.runtime, self.ctx, paused_view), "泡红茶")

        # Past 180-minute TTL -> read returns None and resume fails cleanly.
        after_ttl = self.t0 + timedelta(minutes=20 + LIFE_LEASE_PAUSED_DEFAULT_TTL_MINUTES + 1)
        self.assertIsNone(read_paused_life_lease(self.runtime, self.ctx, now=after_ttl))
        self.assertIsNone(resume_paused_life_lease(self.runtime, self.ctx, at=after_ttl))

    def test_monotonic_done_and_cancelled_vetoes_wipe_paused_slot_and_block_resume(self):
        apply_life_lease(self.runtime, self.ctx, {"activity": "整理书架", "minutes": 50}, at=self.t0)
        pause_active_life_lease(self.runtime, self.ctx, at=self.t0 + timedelta(minutes=10))
        self.assertIsNotNone(read_paused_life_lease(self.runtime, self.ctx, now=self.t0 + timedelta(minutes=12)))

        # Explicit user/model cancellation veto clears active AND paused slots monotonically.
        vetoed = apply_life_lease(
            self.runtime,
            self.ctx,
            {"cancelled": True},
            at=self.t0 + timedelta(minutes=15),
        )
        self.assertIsNotNone(vetoed)
        self.assertTrue(vetoed["done"])
        self.assertIsNone(read_paused_life_lease(self.runtime, self.ctx, now=self.t0 + timedelta(minutes=16)))
        self.assertIsNone(resume_paused_life_lease(self.runtime, self.ctx, at=self.t0 + timedelta(minutes=16)))

        # Late-arriving older lease cannot resurrect a cancelled activity.
        self.assertIsNone(
            apply_life_lease(
                self.runtime,
                self.ctx,
                {"activity": "旧延迟写入", "minutes": 30},
                at=self.t0 + timedelta(minutes=12),
            )
        )

        # clear_life_lease(at=...) also wipes paused slot and writes monotonic tombstone.
        apply_life_lease(self.runtime, self.ctx, {"activity": "看小说", "minutes": 40}, at=self.t0 + timedelta(minutes=25))
        pause_active_life_lease(self.runtime, self.ctx, at=self.t0 + timedelta(minutes=30))
        self.assertIsNotNone(read_paused_life_lease(self.runtime, self.ctx, now=self.t0 + timedelta(minutes=31)))
        clear_life_lease(self.runtime, self.ctx, at=self.t0 + timedelta(minutes=35))
        self.assertIsNone(read_paused_life_lease(self.runtime, self.ctx, now=self.t0 + timedelta(minutes=36)))
        self.assertIsNone(resume_paused_life_lease(self.runtime, self.ctx, at=self.t0 + timedelta(minutes=36)))

    async def test_paused_life_lease_seals_in_conversation_state_context_live_and_historical(self):
        """paused_life_lease must NOT raise role_state_changed on live (+2m) or historical replay,
        must stay clock-only in RoleStateService.read(), and must project private activity only in private prompts."""
        from companion_v2.conversation.state_context import ConversationStateContext
        from companion_v2.conversation.reset import ConversationWindow, reset_window
        from companion_v2.conversation.trailing_meta import trailing_meta_static_instruction
        from companion_v2.proactive.prospective import dismiss_prospective_item, read_prospective_state

        app = await self.enabled()
        ctx = self.contact_context()
        from companion_v2.role_work.state.management import StateManagement
        state_mgmt = StateManagement(app, ctx)
        st_status = state_mgmt.status(self.core).unwrap()
        state_mgmt.command(
            self.core,
            {
                "action": "configure",
                "operation_key": "enable-role-state-for-paused-lease",
                "edit_token": st_status["edit_token"],
                "role_edit_token": st_status["role_edit_token"],
                "changes": {"enabled": True},
            },
        ).unwrap()
        self.grant(ctx.actor, ctx.scope, "role.state.read")
        t0 = self.clock.now()
        apply_life_lease(app.runtime, ctx, {"activity": "练习肖邦夜曲", "minutes": 40}, at=t0, source_scope="private")
        pause_active_life_lease(app.runtime, ctx, at=t0 + timedelta(minutes=5))

        # 1. RoleStateService.read() returns clock-only paused_life_lease (NO raw private activity text!).
        t1 = t0 + timedelta(minutes=6)
        raw_state = app.role_state.read(ctx, at=t1, injection=True)
        self.assertIn("paused_life_lease", raw_state)
        self.assertNotIn("activity", raw_state["paused_life_lease"])

        # 2. ConversationStateContext.capture() seals paused_life_lease cleanly even when state == "unknown".
        state_ctx = ConversationStateContext(app.role_state, app.calendar)
        snapshot = state_ctx.capture(ctx, t1)
        self.assertIsNotNone(snapshot)
        self.assertIn("paused_life_lease", snapshot)

        # 3. Live contributions (+2 min later, minute counters ticked!) -> ZERO TaskError("role_state_changed")!
        live_contribs = state_ctx.contributions(snapshot, ctx, at=t1 + timedelta(minutes=2), historical=False)
        role_state_contrib = next(c for c in live_contribs if c.purpose == "role_state")
        live_payload = json.loads(role_state_contrib.payload)
        self.assertEqual(live_payload["simulation"]["paused_life_lease"]["activity"], "练习肖邦夜曲")

        # 4. Historical replay (historical=True) -> ZERO TaskError("role_state_changed")!
        hist_contribs = state_ctx.contributions(snapshot, ctx, at=t1 + timedelta(minutes=10), historical=True)
        hist_role_contrib = next(c for c in hist_contribs if c.purpose == "role_state")
        hist_payload = json.loads(hist_role_contrib.payload)
        self.assertEqual(hist_payload["simulation"]["paused_life_lease"]["activity"], "练习肖邦夜曲")

        # 5. Foreground trailing_meta contract exposes pause/resume concisely!
        static_meta = trailing_meta_static_instruction(include_boundary=False)
        self.assertIn('{"pause":true}', static_meta)
        self.assertIn('{"resume":true}', static_meta)

        # 6. Window /reset clears prospective:v1:<ctx> AND window.state.life_lease.paused.v1:<ctx> cleanly!
        dismiss_prospective_item(app.runtime, ctx, "item-to-clear", at=t1)
        self.assertIn("item-to-clear", read_prospective_state(app.runtime, ctx)["dismissed"])
        reset_window(app.runtime, ConversationWindow.from_scope(ctx.scope), reset_id="reset-prosp-1", at=t1 + timedelta(minutes=1))
        self.assertEqual(read_prospective_state(app.runtime, ctx)["dismissed"], {})
        self.assertEqual(read_paused_private_activity_label(app.runtime, ctx, raw_state["paused_life_lease"]), "")

    def test_stage1_plan_prompt_wires_activated_intention_id_and_skipped_intention_id_when_cues_present(self):
        from companion_v2.conversation.foreground import BackgroundPromptTrigger, PromptMaterial, PromptRequest, SealedForegroundContext
        from companion_v2.proactive.configuration import GROUP
        from companion_v2.proactive.contact_models import ContactIntent, ContactJob
        from companion_v2.proactive.models import EvidenceSnapshot, Opportunity, Thought, ThoughtKind
        from companion_v2.proactive.staged_prompts import plan_output, plan_request_for

        ctx = self.contact_context()
        opp = Opportunity("opp-prosp-hint", ctx.scope, self.t0, self.t0 + timedelta(minutes=5))
        intent = ContactIntent("chat", Thought("t1", opp, ThoughtKind.CONVERSATION, "聊聊天", EvidenceSnapshot(ctx.scope, self.t0, ()), 1.0))
        job = ContactJob(ctx, intent, "角色人格", "req-1", "pref-1", (), 1, False)
        trigger = BackgroundPromptTrigger("opp-prosp-hint", ctx.actor.principal, ctx.scope, self.t0)

        base_without = PromptRequest(trigger, "角色人格", SealedForegroundContext((), (), ()), "", ctx.role_binding)
        req_without = plan_request_for(base_without, job, ())
        self.assertNotIn("activated_intention_id", req_without.user_instruction)

        cue_mat = PromptMaterial(GROUP, "prospective_cues", '{"prospective_intentions":[{"id":"seed-1"}]}')
        base_with = PromptRequest(trigger, "角色人格", SealedForegroundContext((cue_mat,), (), ()), "", ctx.role_binding)
        req_with = plan_request_for(base_with, job, ())
        self.assertIn("activated_intention_id", req_with.user_instruction)
        self.assertIn("skipped_intention_id", req_with.user_instruction)
        # System prompt stays identical (KV-Cache safe!).
        self.assertEqual(req_without.instruction, req_with.instruction)

        # plan_output accepts skipped_intention_id cleanly on skip.
        parsed_skip = plan_output(json.dumps({
            "decision": "skip",
            "decision_confidence": 0.9,
            "skip_reason": "no_natural_opening",
            "skipped_intention_id": "ritual-walk-1",
        }))
        self.assertEqual(parsed_skip["skipped_intention_id"], "ritual-walk-1")


class _DummyMultiFixtureBase:
    pass


_MultiFixtureBase = multi_support.MultiFixture if _ASTRBOT_WEB_AVAILABLE else _DummyMultiFixtureBase


@unittest.skipUnless(_ASTRBOT_WEB_AVAILABLE, "astrbot web runtime not installed in bare Python")
class ReloadSafeMultiHostProspectiveRouteTests(_MultiFixtureBase, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        multi_support.MultiFixture.setUp(self)

    async def test_prospective_routes_registered_in_multi_api_and_survive_hot_reload_without_404(self):
        install_get = NATIVE_PREFIX + "/prospective"
        install_post = NATIVE_PREFIX + "/prospective/dismiss"

        # Cycle 1: Initial boot registration via MultiHostWebAPI.register().
        self.controller.register_routes()
        registered_1 = {(path, tuple(methods)) for path, _, methods, _ in self.native.registered_web_apis}
        self.assertIn((install_get, ("GET",)), registered_1)
        self.assertIn((install_post, ("POST",)), registered_1)

        inventory = self.controller.web_api.target_inventory(refresh_routes=False)
        per_role_bases = [
            role["perception_native_api"]
            for target in inventory
            for role in target["roles"]
            if role.get("perception_native_api")
        ]
        self.assertTrue(per_role_bases)
        for base in per_role_bases:
            self.assertIn((base + "/prospective", ("GET",)), registered_1)
            self.assertIn((base + "/prospective/dismiss", ("POST",)), registered_1)

        # Simulate AstrBot config refresh / hot-reload: unregister -> register (twice!).
        for _cycle in range(2):
            self.controller.unregister_routes()
            self.assertEqual(self.native.registered_web_apis, [])
            self.controller.register_routes()
            reloaded = {(path, tuple(methods)) for path, _, methods, _ in self.native.registered_web_apis}
            self.assertIn((install_get, ("GET",)), reloaded)
            self.assertIn((install_post, ("POST",)), reloaded)
            for base in per_role_bases:
                self.assertIn((base + "/prospective", ("GET",)), reloaded)
                self.assertIn((base + "/prospective/dismiss", ("POST",)), reloaded)


    async def _call_multi(self, route: str, *, method: str = "GET", body=None, username="admin", query=b""):
        routes = {
            (path, methods[0]): handler
            for path, handler, methods, _ in self.native.registered_web_apis
        }
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else b""

        async def receive():
            return {"type": "http.request", "body": payload, "more_body": False}

        native_req = Request(
            {"type": "http", "method": method, "path": route, "headers": [], "query_string": query},
            receive=receive,
        )
        with bind_request_context(PluginRequest(native_req, username=username)):
            return await routes[(route, method)]()

    async def test_real_linked_memory_provider_drawer_read_and_dismiss_end_to_end(self):
        """Real ZERO-MOCK MultiHost E2E proof: linked_memory_read=True provider works for BOTH GET /prospective & POST /prospective/dismiss."""
        from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
        from companion_v2.adapters.astrbot.memory_providers import memory_provider_registry
        from companion_v2.execution.models import TaskError
        from companion_v2.identity_policy.models import AuthorizationTier
        from companion_v2.identity_policy.object_access import ObjectAccessPolicy

        app = await self.start_host()
        self.controller.register_routes()
        runtime = self.controller.runtime
        prepared = (await self.controller.prepare_core_reply(self.event(identifier="prosp-seed-1", text="晚安"))).unwrap()
        ctx = prepared["context"]
        now = self.clock.now()

        policy = ObjectAccessPolicy(runtime)
        policy.set_tier(ctx.actor.subject, AuthorizationTier.CORE, expected_revision=policy.revision, observed_at=now)

        # Register a real active Star plugin with linked_memory_read=True (mirroring external memory plugins).
        plugin = object()
        star = NS(star_cls=plugin, activated=True)
        self.native.get_all_stars = lambda: [star]
        ext_api = UnifiedCompanionExtensionAPI(self.controller)
        self.addCleanup(ext_api.close_memory_providers)

        read_calls: list[dict] = []
        write_calls: list[dict] = []
        live_loops = [
            {
                "id": "ext-loop-linked-1",
                "topic": "周末一起去买手冲滤纸",
                "kind": "promise",
                "owner": "both",
                "surface_phrase": "去补给",
                "true_meaning": "去超市采购",
                "due_at": "2026-10-08 19:00",
            }
        ]
        live_idioms = [
            {
                "id": "ext-idiom-1",
                "surface_phrase": "充电时间",
                "true_meaning": "安静听歌放松半小时",
                "origin_vibe": "confirmed",
            }
        ]

        async def real_provider_read(req):
            registry = memory_provider_registry(self.native)
            # Enforce the exact documented companion.external-memory.v1 recall contract
            # (matching external memory providers that strictly require purpose == "recall").
            if req.get("purpose") != "recall":
                raise ValueError("memory_read_authorization_required")
            scope = registry.authorize_memory_read(req)
            self.assertEqual(len(scope["members"]), 1)
            read_calls.append({"purpose": req.get("purpose"), "members": len(scope["members"])})
            return {
                "items": [
                    {
                        "id": "core-bundle-demo",
                        "content": (
                            "<core_memory>\n"
                            "[双人默契] 暗号「充电时间」↔「安静听歌放松半小时」（可直说也可顺口玩梗）\n"
                            "</core_memory>"
                        ),
                    }
                ],
                "open_loops": list(live_loops),
            }

        async def real_provider_write(req):
            registry = memory_provider_registry(self.native)
            # Match real external provider contract: open_loop_lifecycle verifies _memory_read_lease
            # via registry.authorize_memory_read(req) and returns the updated memory_id string.
            self.assertIn("_memory_read_lease", req)
            self.assertEqual(req.get("kind"), "open_loop_lifecycle")
            self.assertEqual(req.get("purpose"), "recall")
            scope = registry.authorize_memory_read(req)
            self.assertEqual(len(scope["members"]), 1)
            with self.assertRaises(TaskError) as tamper_err:
                registry.authorize_memory_read({**req, "purpose": "summary"})
            self.assertEqual(tamper_err.exception.code, "memory_read_authorization_changed")
            write_calls.append({
                "kind": req.get("kind"),
                "purpose": req.get("purpose"),
                "action": req.get("action"),
                "loop_id": req.get("loop_id"),
            })
            live_loops[:] = [row for row in live_loops if row["id"] != req.get("loop_id")]
            return str(req.get("memory_id") or "")

        ext_api.register_memory_provider(
            "linked_ext_provider",
            plugin=plugin,
            display_name="实测外部记忆",
            read=real_provider_read,
            write=real_provider_write,
            linked_memory_read=True,
        )

        # Resolve per-role perception_native_api base (ZERO mocking of external_memory_reader or dismiss_external_open_loop!).
        inventory = self.controller.web_api.target_inventory(refresh_routes=False)
        role_base = next(
            role["perception_native_api"]
            for target in inventory
            for role in target["roles"]
            if role.get("perception_native_api")
        )

        # 1. GET /prospective exercises real authorize_memory_request -> issue_memory_read(purpose="recall").
        res = await self._call_multi(role_base + "/prospective")
        self.assertEqual(res["status"], "ok", res)
        self.assertTrue(read_calls)
        self.assertEqual(read_calls[-1]["purpose"], "recall")
        self.assertTrue(res["data"]["external_prospective_received"])
        items = res["data"]["items"]
        ext_card = next((item for item in items if item.get("id") == "ext-loop-linked-1"), None)
        self.assertIsNotNone(ext_card, f"real linked_memory_read=True external loop missing from GET /prospective: {items}")
        self.assertEqual(ext_card["source_label"], "实测外部记忆")
        idiom_card = next((item for item in items if item.get("surface_phrase") == "充电时间"), None)
        self.assertIsNotNone(idiom_card, f"<core_memory> idiom missing from GET /prospective: {items}")
        self.assertEqual(idiom_card["true_meaning"], "安静听歌放松半小时")
        self.assertTrue(str(idiom_card["id"]).startswith("core-"))

        # 2. POST /prospective/dismiss on real external open loop invokes real_provider_write with _memory_read_lease!
        dismissed = await self._call_multi(
            role_base + "/prospective/dismiss",
            method="POST",
            body={
                "context_key": ext_card["context_key"],
                "item_key": ext_card["item_key"],
                "id": ext_card["id"],
                "source": ext_card["source"],
                "origin_kind": ext_card["origin_kind"],
            },
        )
        self.assertEqual(dismissed["status"], "ok", dismissed)
        self.assertTrue(dismissed["data"]["dismissed"])
        self.assertTrue(dismissed["data"]["external_synced"])
        self.assertEqual(
            write_calls,
            [{"kind": "open_loop_lifecycle", "purpose": "recall", "action": "forgotten", "loop_id": "ext-loop-linked-1"}],
        )
        after_dismiss = await self._call_multi(role_base + "/prospective")
        self.assertEqual(after_dismiss["status"], "ok", after_dismiss)
        self.assertFalse(any(item.get("id") == "ext-loop-linked-1" for item in after_dismiss["data"]["items"]))

        # 3. Dismissing a synthetic "core-<hex>" idiom card from <core_memory> updates local state WITHOUT calling external write().
        dismissed_idiom = await self._call_multi(
            role_base + "/prospective/dismiss",
            method="POST",
            body={
                "context_key": idiom_card["context_key"],
                "item_key": idiom_card["item_key"],
                "id": idiom_card["id"],
                "source": idiom_card["source"],
                "origin_kind": idiom_card["origin_kind"],
            },
        )
        self.assertEqual(dismissed_idiom["status"], "ok", dismissed_idiom)
        self.assertTrue(dismissed_idiom["data"]["dismissed"])
        self.assertFalse(dismissed_idiom["data"]["external_synced"])
        self.assertEqual(len(write_calls), 1, "synthetic core-* idiom IDs must never invoke external write()")

        # 4. Legacy v1 providers (linked_memory_read=False) never receive undocumented open_loop_lifecycle writes.
        from astrbot_host.external_memory import dismiss_external_open_loop

        legacy_writes: list[dict] = []
        ext_api.register_memory_provider(
            "legacy_v1_provider",
            plugin=plugin,
            display_name="旧版外部记忆",
            priority=99,
            write=lambda rec: legacy_writes.append(rec) or "legacy-id",
            linked_memory_read=False,
        )
        legacy_ok = await dismiss_external_open_loop(self.native, app, ctx, loop_id="ext-loop-legacy")
        self.assertFalse(legacy_ok)
        self.assertEqual(legacy_writes, [])

        # 4b. Passing provider_id targets the originating linked_memory_read=True provider even when
        # a higher-priority legacy write provider coexists in the registry!
        live_loops.append({
            "id": "ext-loop-targeted-2",
            "topic": "定向淡忘验证",
            "kind": "promise",
            "owner": "both",
        })
        targeted_ok = await dismiss_external_open_loop(
            self.native, app, ctx, loop_id="ext-loop-targeted-2", provider_id="linked_ext_provider",
        )
        self.assertTrue(targeted_ok)
        self.assertEqual(legacy_writes, [])
        self.assertEqual(write_calls[-1]["loop_id"], "ext-loop-targeted-2")

        # 4b2. Explicit unregistered/inactive provider_id fails CLOSED (never falls back to another writer).
        before_writes = len(write_calls)
        missing_provider_ok = await dismiss_external_open_loop(
            self.native, app, ctx, loop_id="ext-loop-other", provider_id="unregistered_or_inactive_provider",
        )
        self.assertFalse(missing_provider_ok)
        self.assertEqual(len(write_calls), before_writes)
        self.assertEqual(legacy_writes, [])

        # 4c. Foreground external_memory_section omits empty items blocks, strips prospective metadata
        # from foreground items, promotes phrase/meaning aliases, and preserves meta.is_open_loop=True!
        from astrbot_host.external_memory import (
            _extract_external_prospective_fields,
            _sanitize_external_item,
            external_memory_section,
        )
        from companion_v2.proactive.prospective import extract_external_prospective

        alias_extras = _extract_external_prospective_fields({
            "items": [{
                "id": "ext-alias-1",
                "content": "约好暗号",
                "meta": {"phrase": "微风信号", "meaning": "下班后散步"},
            }]
        })
        self.assertEqual(len(alias_extras.get("shared_idioms", ())), 1)
        self.assertEqual(alias_extras["shared_idioms"][0]["surface_phrase"], "微风信号")
        self.assertEqual(alias_extras["shared_idioms"][0]["true_meaning"], "下班后散步")

        registry = memory_provider_registry(self.native)
        linked_entry = registry._entries["linked_ext_provider"]
        empty_items_mat = {
            "provider_id": "linked_ext_provider",
            "items": [],
            "open_loops": [{"id": "loop-only", "topic": "买茶"}],
            "_context_key": ctx.key,
            "_registry": registry,
            "_registration": linked_entry,
            "_request": {},
        }
        self.assertEqual(external_memory_section(empty_items_mat, app, ctx), "")

        raw_item_with_meta = {
            "id": "m-loop-1",
            "content": "约好明天顺路买茶",
            "source": "chat",
            "kind": "open_loop",
            "soft_miss_count": 1,
            "meta": {"topic": "买茶", "is_open_loop": True},
        }
        fg_sanitized = _sanitize_external_item(raw_item_with_meta)
        self.assertEqual(set(fg_sanitized.keys()), {"id", "content", "source"})
        extracted_extras = _extract_external_prospective_fields({"items": [raw_item_with_meta]})
        self.assertEqual(len(extracted_extras.get("open_loops", ())), 1)
        self.assertTrue(extracted_extras["open_loops"][0]["meta"]["is_open_loop"])
        ext_intents, _ = extract_external_prospective(
            {"provider_id": "linked_ext_provider", "items": [fg_sanitized], **extracted_extras},
            now=now,
        )
        self.assertTrue(any(it.intention_id == "m-loop-1" and "买茶" in it.topic for it in ext_intents))

        # 5. Enforcing automatic_context=False denies drawer reads identically to recall.
        live_loops.append({
            "id": "ext-loop-blocked",
            "topic": "自动记忆关闭后不应出现",
            "kind": "promise",
            "owner": "both",
        })
        orig_policy_for = app.memory.writer.access.policy_for
        with patch.object(
            app.memory.writer.access,
            "policy_for",
            side_effect=lambda c: dc_replace(orig_policy_for(c), automatic_context=False),
        ):
            blocked = await self._call_multi(role_base + "/prospective")
        self.assertEqual(blocked["status"], "ok", blocked)
        self.assertFalse(any(item.get("id") == "ext-loop-blocked" for item in blocked["data"]["items"]))


@unittest.skipUnless(_ASTRBOT_WEB_AVAILABLE, "astrbot web runtime not installed in bare Python")
class ProspectiveWebAPIEndToEndTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="companion-prospective-api-")
        self.addCleanup(temporary.cleanup)
        self.native = support.WebContext()
        types = support.NativeAdapterTypes(
            "4.27.2", support.FakeEvent, support.FakeProvider, NS, NS, support.FakeReverseApi
        )
        self.controller = support.AstrBotStagingController(
            self.native,
            support.host_config(),
            Path(temporary.name),
            native_types=types,
            now=lambda: support.NOW,
        )
        self.addAsyncCleanup(self.controller.terminate)
        self.controller.register_routes()
        self.routes = {
            (path, methods[0]): handler
            for path, handler, methods, _ in self.native.registered_web_apis
        }

    async def _call(self, route: str, *, method: str = "GET", body=None, username="admin", query=b""):
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else b""

        async def receive():
            return {"type": "http.request", "body": payload, "more_body": False}

        native_req = Request(
            {"type": "http", "method": method, "path": route, "headers": [], "query_string": query},
            receive=receive,
        )
        with bind_request_context(PluginRequest(native_req, username=username)):
            return await self.routes[(route, method)]()

    async def test_delegated_drawer_distinguishes_missing_fields_from_empty_and_failed_reads(self):
        (await self.controller.initialize_profile()).unwrap()
        app = self.controller.session.application
        reader = AsyncMock()
        app.proactive.external_memory_reader = reader
        with patch.object(app.memory.context, "delegated", return_value=True):
            reader.return_value = {"provider_label": "示例记忆", "items": []}
            response = (await self._call(NATIVE_PREFIX + "/prospective"))["data"]
            self.assertTrue(response["memory_delegated"])
            self.assertEqual(response["external_provider_label"], "示例记忆")
            self.assertEqual(response["external_prospective_missing_count"], 1)
            self.assertFalse(response["external_prospective_received"])
            self.assertEqual(reader.await_count, 1)

            reader.return_value = {"items": [], "open_loops": []}
            empty = (await self._call(NATIVE_PREFIX + "/prospective"))["data"]
            self.assertTrue(empty["external_prospective_received"])
            self.assertEqual(empty["external_prospective_missing_count"], 0)

            reader.return_value = {"items": [{"content": "<core_memory>暗号「补给」↔「采购」</core_memory>"}]}
            core = (await self._call(NATIVE_PREFIX + "/prospective"))["data"]
            self.assertTrue(core["external_prospective_received"])

            reader.side_effect = TimeoutError()
            timed_out = (await self._call(NATIVE_PREFIX + "/prospective"))["data"]
            self.assertEqual(timed_out["external_read_unavailable"], 1)
            self.assertEqual(timed_out["external_prospective_missing_count"], 0)
    async def test_prospective_get_and_dismiss_unifies_external_and_local_cards(self):
        (await self.controller.initialize_profile()).unwrap()
        session = self.controller.session
        app = session.application
        runtime = self.controller.runtime
        ctx = session.profile.target
        now = support.NOW
        from companion_v2.identity_policy.models import AuthorizationTier
        from companion_v2.identity_policy.object_access import ObjectAccessPolicy

        policy = ObjectAccessPolicy(runtime)
        policy.set_tier(ctx.actor.subject, AuthorizationTier.CORE, expected_revision=policy.revision, observed_at=now)

        # 1. Seed a standalone local open_loop memo.
        agenda = AgendaService(runtime)
        target = AgendaTarget(ctx.scope, ctx.role_binding.role, ctx.actor.subject)
        memo_op = OperationRef("seed-memo-1", "agenda", ctx.scope, VersionRef("seed-memo-1", 1), "seed-memo-1")
        created_memo = agenda.create_memo(
            ctx.actor,
            target=target,
            memo_id="memo-udon-1",
            title="周末去那家新开的乌冬面店",
            body="约好一起尝尝限定汤底",
            purpose="open_loop",
            expected_role_revision=ctx.role_binding.revision,
            operation=memo_op,
            observed_at=now,
        ).unwrap()

        # 2. Seed a standalone local 7-day playful_seed pinned memory atom.
        src = SourceRef("src-seed-1", "conversation.host_input", ctx.scope, VersionRef("src-seed-1", 1), now)
        seed_source_record = SourceRecord(src, ctx.audience, "h-seed", "对方随口俏皮提起以后想要早安吻")
        app.memory.writer.sources.publish(
            seed_source_record,
            observed_at=now,
        ).unwrap()
        ev = dc_replace(
            app.memory.writer.access.capture(ctx, src),
            speaker_id=ctx.actor.subject.subject_id,
            source_kind="human_message",
        )
        seed_proposal = Proposal(
            operation="add",
            predicate="双人小习惯试探",
            object="早安吻",
            representation="对方随口俏皮提起以后想要早安吻。",
            qualifiers={"cue_kind": "playful_seed", "surface_phrase": "早安吻", "true_meaning": "早上轻逗一句的小仪式"},
            retention="short",
            context_mode="pinned",
            valid_to=now + timedelta(days=7),
            discourse_basis="playful_seed",
            predicate_domain="relationship",
            evidence=(ev,),
            confidence=0.82,
        )
        app.memory.writer.submit(ctx, seed_proposal, operation_key="seed-atom-1").unwrap()

        # 3. Attach a mock external memory reader returning structured open_loops.
        external_loops = [
            {
                "id": "ext-loop-supply",
                "topic": "约好晚上一起去补给",
                "kind": "promise",
                "owner": "both",
                "surface_phrase": "去补给",
                "true_meaning": "去超市采购",
                "due_at": "2026-10-08 19:00",
            }
        ]

        async def fake_external_reader(_context, **_kwargs):
            return {
                "provider_id": "external_memory_demo",
                "provider_label": "外部记忆示例",
                "open_loops": list(external_loops),
                "shared_idioms": [
                    {
                        "id": "ext-pure-idiom-1",
                        "surface_phrase": "晴天娃娃",
                        "true_meaning": "希望明天放晴一起出门",
                    }
                ],
                "items": [
                    {
                        "id": "core-supply-twin",
                        "source": "core_memory",
                        "content": "<core_memory>\n[双人默契] 暗号「去补给」↔「去超市采购」\n</core_memory>",
                    }
                ],
            }

        app.proactive.external_memory_reader = fake_external_reader

        # Auth guard must deny anonymous or API-key access.
        for bad_user in (None, "", "api_key:synthetic"):
            denied = await self._call(NATIVE_PREFIX + "/prospective", username=bad_user)
            self.assertEqual(denied["data"]["code"], "dashboard_identity_required")

        # GET prospective drawer returns unified external + local cards.
        res = await self._call(NATIVE_PREFIX + "/prospective")
        self.assertEqual(res["status"], "ok", res)
        items = res["data"]["items"]
        self.assertGreaterEqual(len(items), 3)

        by_surface = {item.get("surface_phrase"): item for item in items if item.get("surface_phrase")}
        self.assertIn("去补给", by_surface)
        self.assertEqual(by_surface["去补给"]["source_label"], "外部记忆示例")
        self.assertEqual(by_surface["去补给"]["true_meaning"], "去超市采购")
        self.assertIn("早安吻", by_surface)
        self.assertEqual(by_surface["早安吻"]["source_label"], "陪伴本地")
        self.assertEqual(by_surface["早安吻"]["kind_label"], "试探小念头")

        memo_card = next((item for item in items if item.get("memo_id") == created_memo.object_id), None)
        self.assertIsNotNone(memo_card)
        self.assertEqual(memo_card["source_label"], "陪伴本地")
        self.assertEqual(memo_card["kind_label"], "待兑现约定")

        # Dismiss external item -> triggers external_memory.dismiss_external_open_loop(action="forgotten") and hides card.
        ext_card = by_surface["去补给"]
        with patch("astrbot_host.external_memory.dismiss_external_open_loop", new=AsyncMock(return_value=True)) as ext_dismiss:
            dismissed_ext = await self._call(
                NATIVE_PREFIX + "/prospective/dismiss",
                method="POST",
                body={
                    "context_key": ext_card["context_key"],
                    "item_key": ext_card["item_key"],
                    "id": ext_card["id"],
                    "source": ext_card["source"],
                    "origin_kind": ext_card["origin_kind"],
                },
            )
        self.assertEqual(dismissed_ext["status"], "ok", dismissed_ext)
        self.assertTrue(dismissed_ext["data"]["dismissed"])
        self.assertTrue(dismissed_ext["data"]["external_synced"])
        ext_dismiss.assert_awaited_once()
        self.assertEqual(ext_dismiss.await_args.kwargs["loop_id"], "ext-loop-supply")
        self.assertEqual(ext_dismiss.await_args.kwargs["action"], "forgotten")
        self.assertNotIn("去补给", {item.get("surface_phrase") for item in dismissed_ext["data"]["items"]})

        # Dismiss pure external shared_idiom (NOT backed by open_loops) -> hides locally WITHOUT calling open_loop_lifecycle!
        pure_idiom_card = by_surface["晴天娃娃"]
        self.assertFalse(pure_idiom_card.get("has_external_open_loop"))
        with patch("astrbot_host.external_memory.dismiss_external_open_loop", new=AsyncMock(return_value=True)) as pure_ext_dismiss:
            dismissed_pure = await self._call(
                NATIVE_PREFIX + "/prospective/dismiss",
                method="POST",
                body={
                    "context_key": pure_idiom_card["context_key"],
                    "item_key": pure_idiom_card["item_key"],
                    "id": pure_idiom_card["id"],
                    "source": pure_idiom_card["source"],
                    "origin_kind": pure_idiom_card["origin_kind"],
                },
            )
        self.assertEqual(dismissed_pure["status"], "ok", dismissed_pure)
        self.assertTrue(dismissed_pure["data"]["dismissed"])
        self.assertFalse(dismissed_pure["data"]["external_synced"])
        pure_ext_dismiss.assert_not_awaited()
        self.assertNotIn("晴天娃娃", {item.get("surface_phrase") for item in dismissed_pure["data"]["items"]})

        # Dismiss local memo item (even with stale client memo_revision!) -> uses freshly verified revision
        # to complete underlying AgendaService memo and hide card.
        dismissed_memo = await self._call(
            NATIVE_PREFIX + "/prospective/dismiss",
            method="POST",
            body={
                "context_key": memo_card["context_key"],
                "item_key": memo_card["item_key"],
                "id": memo_card["id"],
                "source": memo_card["source"],
                "origin_kind": memo_card["origin_kind"],
                "memo_id": memo_card["memo_id"],
                "memo_revision": memo_card["memo_revision"] + 99,
            },
        )
        self.assertEqual(dismissed_memo["status"], "ok", dismissed_memo)
        self.assertTrue(dismissed_memo["data"]["dismissed"])
        self.assertNotIn(created_memo.object_id, {item.get("memo_id") for item in dismissed_memo["data"]["items"]})

        remaining_active = agenda.list_memos(
            ctx.actor, target=target, observed_at=now, limit=20, state="active", purpose="open_loop"
        ).unwrap()
        self.assertNotIn(created_memo.object_id, {m.memo_id for m in remaining_active})

        # Dismiss local pc_memory_seed ("早安吻") -> rejects forged foreign atom_id, and real dismissal
        # forgets the underlying pinned memory_atoms row so it stops leaking into select_pinned() & proactive!
        seed_card = by_surface["早安吻"]
        seed_atom_id = seed_card["atom_id"]
        self.assertTrue(seed_atom_id)
        mem_deadline = app.tasks.now() + timedelta(minutes=5)
        before_pinned_ids = {
            c.contribution_id
            for c in app.proactive._internal_memory_materials(
                ctx, (seed_source_record,), session_key="memory-check-before-seed-dismiss", deadline_at=mem_deadline,
            )
        }
        self.assertIn(f"memory:{seed_atom_id}", before_pinned_ids)

        forged_seed = await self._call(
            NATIVE_PREFIX + "/prospective/dismiss",
            method="POST",
            body={
                "context_key": ctx.key,
                "item_key": "idiom:pc_local:forged-atom-999",
                "id": "forged-atom-999",
                "source": "pc_local",
                "origin_kind": "pc_memory_seed",
                "atom_id": "forged-atom-999",
            },
        )
        self.assertEqual(forged_seed["status"], "error")
        self.assertEqual(forged_seed["data"]["code"], "prospective_item_not_found")

        dismissed_seed = await self._call(
            NATIVE_PREFIX + "/prospective/dismiss",
            method="POST",
            body={
                "context_key": seed_card["context_key"],
                "item_key": seed_card["item_key"],
                "id": seed_card["id"],
                "source": seed_card["source"],
                "origin_kind": seed_card["origin_kind"],
                "atom_id": seed_atom_id,
            },
        )
        self.assertEqual(dismissed_seed["status"], "ok", dismissed_seed)
        self.assertTrue(dismissed_seed["data"]["dismissed"])
        self.assertNotIn("早安吻", {item.get("surface_phrase") for item in dismissed_seed["data"]["items"]})

        # Underlying memory_atoms row MUST be forgotten so neither foreground select_pinned nor Stage-1 sees it!
        seed_row = runtime.read_one(
            "SELECT state, record_json FROM memory_atoms WHERE atom_id = ? ORDER BY revision DESC LIMIT 1",
            (seed_atom_id,),
        )
        self.assertIsNotNone(seed_row)
        self.assertTrue(json.loads(seed_row["record_json"]).get("forgotten"))
        after_capture = app.memory.context.contact_capture(
            ctx, "memory-check-after-seed-dismiss", (src,), app.tasks.now() + timedelta(minutes=5),
        )
        after_fg_ids = {c.contribution_id for c in app.memory.context.contact_contributions(after_capture, ctx)}
        self.assertNotIn(f"memory:{seed_atom_id}", after_fg_ids)
        after_proactive_ids = {
            c.contribution_id
            for c in app.proactive._internal_memory_materials(
                ctx, (seed_source_record,), session_key="memory-check-after-seed-dismiss-proact", deadline_at=app.tasks.now() + timedelta(minutes=5),
            )
        }
        self.assertNotIn(f"memory:{seed_atom_id}", after_proactive_ids)

        # Adversarial security check 1: client-supplied arbitrary foreign external raw_id MUST be rejected
        # without ever invoking dismiss_external_open_loop!
        with patch("astrbot_host.external_memory.dismiss_external_open_loop", new=AsyncMock(return_value=True)) as ext_forged:
            forged = await self._call(
                NATIVE_PREFIX + "/prospective/dismiss",
                method="POST",
                body={
                    "context_key": ctx.key,
                    "item_key": "ext:forged-other-user-999",
                    "id": "forged-other-user-999",
                    "source": "external_memory",
                    "origin_kind": "external_open_loop",
                },
            )
        self.assertEqual(forged["status"], "error")
        self.assertEqual(forged["data"]["code"], "prospective_item_not_found")
        ext_forged.assert_not_awaited()

        # Adversarial security check 2: dismiss_external_open_loop fails CLOSED when authorize_memory_request
        # raises OR memory.writer.access.check raises (NEVER invokes registry.invoke("write")).
        from astrbot_host.external_memory import dismiss_external_open_loop

        fake_entry = NS(linked_memory_read=True)
        fake_registry = NS(select=lambda _op: fake_entry, invoke=AsyncMock(return_value={"ok": True}))
        with patch("astrbot_host.external_memory.memory_provider_registry", return_value=fake_registry):
            with patch("astrbot_host.external_memory.authorize_memory_request", side_effect=RuntimeError("revoked")):
                denied_auth = await dismiss_external_open_loop(
                    self.native, app, ctx, loop_id="ext-loop-supply",
                )
            self.assertFalse(denied_auth)
            fake_registry.invoke.assert_not_awaited()

            with patch.object(app.memory.writer.access, "check", side_effect=RuntimeError("acl_denied")):
                denied_acl = await dismiss_external_open_loop(
                    self.native, app, ctx, loop_id="ext-loop-supply",
                )
            self.assertFalse(denied_acl)
            fake_registry.invoke.assert_not_awaited()

            # Empty dict {} response must NOT report external_synced=True!
            empty_registry = NS(select=lambda _op: fake_entry, invoke=AsyncMock(return_value={}))
            with patch("astrbot_host.external_memory.memory_provider_registry", return_value=empty_registry), \
                 patch("astrbot_host.external_memory.authorize_memory_request", side_effect=lambda _a, _c, _r, _e, p: p), \
                 patch("astrbot_host.external_memory.validate_memory_request", return_value=None):
                empty_res = await dismiss_external_open_loop(
                    self.native, app, ctx, loop_id="ext-loop-supply",
                )
            self.assertFalse(empty_res)

        # Adversarial security check 3: POST /prospective/dismiss enforces explicit write scope_access
        # on target_ctx (denying mutation when configuration.write is refused).
        from companion_v2.foundation.outcome import Outcome as _Outcome
        with patch(
            "companion_v2.identity_policy.object_access.ObjectAccessPolicy.scope_access",
            return_value=_Outcome.failed("write_forbidden", "write denied"),
        ):
            write_denied = await self._call(
                NATIVE_PREFIX + "/prospective/dismiss",
                method="POST",
                body={
                    "context_key": ctx.key,
                    "item_key": ext_card["item_key"],
                    "id": ext_card["id"],
                    "source": "pc_local",
                },
            )
        self.assertEqual(write_denied["status"], "error")
        self.assertEqual(write_denied["data"]["code"], "write_forbidden")


class ProspectiveDeferredDeliveryLifecycleTests(unittest.IsolatedAsyncioTestCase):
    """End-to-end proof that Stage-2 [[PC_SKIP]] or Judge drop NEVER burns 1-shot playful_seed or soft_misses."""

    def test_plan_output_omits_skipped_intention_id_on_send_and_keeps_it_on_skip(self):
        from companion_v2.proactive.staged_prompts import plan_output

        send_brief = plan_output(json.dumps({
            "decision": "send",
            "decision_confidence": 0.88,
            "angle": "顺嘴提一句窗外的雨声",
            "facts": ["外面刚下雨"],
            "avoid": [],
            "skipped_intention_id": "ritual-walk-1",
            "activated_intention_id": "seed-1",
        }, ensure_ascii=False))
        self.assertNotIn("skipped_intention_id", send_brief)
        self.assertEqual(send_brief.get("activated_intention_id"), "seed-1")

        skip_brief = plan_output(json.dumps({
            "decision": "skip",
            "decision_confidence": 0.9,
            "skip_reason": "no_natural_opening",
            "skipped_intention_id": "ritual-walk-1",
        }, ensure_ascii=False))
        self.assertEqual(skip_brief.get("skipped_intention_id"), "ritual-walk-1")


from tests.contact_schedule_support import ContactScheduleFixture


class ProspectiveDeferredDeliveryEndToEndTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    """Real ProactiveContacts two-stage + PersonaJudge + OutboundDelivery deferred-commit tests."""

    def setUp(self):
        super().setUp()
        from companion_v2.configuration.registry import FieldRegistry
        from companion_v2.model_gateway.routing import configuration_fields
        from companion_v2.proactive.service import persona_judge_profile, plan_profile

        self.profiles = (
            *self.profiles,
            plan_profile("primary", max_output_tokens=160),
            persona_judge_profile("primary", max_output_tokens=160),
        )
        self.registry = FieldRegistry(version="prospective-deferred.v1", fields=configuration_fields(self.profiles))

    async def test_stage1_send_followed_by_stage2_skip_or_judge_drop_never_burns_playful_seed(self):
        from companion_v2.proactive import persona_judge
        from tests.test_role_tool_loop import answered

        host, _ = await self.scheduled(automatic=False)
        app = host.application
        self.settings(app, {
            "enabled": True,
            "quiet_enabled": False,
            "compose_protocol": "reactive_continuation_v2",
            "enable_llm_proactive_persona_judge": True,
            "max_contacts_24h": 5,
        }).unwrap()
        self.advance(app, 60)
        ctx = self.contact_context()
        app.contact_schedule.role_bindings = lambda: {ctx.key: (ctx, "这是原角色人格，保持自然。", None)}

        ext_payload = {
            "open_loops": [
                {
                    "id": "seed-playful-1",
                    "kind": "shared_idiom",
                    "owner": "both",
                    "topic": "说去补给其实是去超市采购零食",
                    "surface_phrase": "去补给",
                    "true_meaning": "去超市采购零食",
                    "origin_vibe": "playful_seed",
                    "trigger_mode": "organic_only",
                    "soft_miss_count": 0,
                }
            ]
        }

        async def _ext_reader(_context, **_kwargs):
            return ext_payload

        app.proactive.attach_external_memory(_ext_reader)

        # 1. Stage-1 send -> Stage-2 [[PC_SKIP]] MUST NOT burn the 1-shot playful_seed!
        async def _stage2_skip(envelope):
            if envelope.original.output_format == "proactive_plan":
                return answered(json.dumps({
                    "decision": "send",
                    "decision_confidence": 0.9,
                    "angle": "眨眼玩梗问要不要去补给",
                    "facts": [],
                    "avoid": [],
                    "activated_intention_id": "seed-playful-1",
                }, ensure_ascii=False))
            return answered("[[PC_SKIP]]")

        self.model_behavior = _stage2_skip
        t_skip = (await self.contact(app, self.opportunity("seed-stage2-skip"))).unwrap().task
        self.assertEqual(t_skip.state, "succeeded")
        self.assertEqual(read_prospective_state(app.runtime, ctx)["seed_callbacks"], {})

        # 2. Stage-1 send -> Stage-2 prose -> Persona Judge DROP MUST NOT burn the 1-shot playful_seed!
        async def _judge_drop(envelope):
            if any(item.purpose == persona_judge.DRAFT_PURPOSE for item in envelope.original.context.materials):
                return answered(json.dumps({
                    "decision": "drop",
                    "score": 20,
                    "reason": "tone_mismatch",
                }, ensure_ascii=False))
            if envelope.original.output_format == "proactive_plan":
                return answered(json.dumps({
                    "decision": "send",
                    "decision_confidence": 0.9,
                    "angle": "眨眼玩梗问要不要去补给",
                    "facts": [],
                    "avoid": [],
                    "activated_intention_id": "seed-playful-1",
                }, ensure_ascii=False))
            return answered("冰箱好像又快见底了，晚上要不要顺路去补给一下？")

        before_drop_sent = len(self.sent)
        self.model_behavior = _judge_drop
        t_drop = (await self.contact(app, self.opportunity("seed-judge-drop"))).unwrap().task
        self.assertEqual(t_drop.state, "succeeded")
        for _ in range(6):
            if not app.proactive.outstanding_judgements():
                break
            self.clock.advance(timedelta(seconds=5))
            app.contact_schedule.advance()
            await self.until(lambda: not app.contact_schedule.active_handles, seconds=5)
        self.assertEqual(app.proactive.outstanding_judgements(), ())
        self.assertEqual(len(self.sent), before_drop_sent, "Judge drop must prevent outbound delivery")
        self.assertEqual(read_prospective_state(app.runtime, ctx)["seed_callbacks"], {})
        # Seed MUST still appear in Stage-1 bundle because nothing was delivered!
        bundle_still_live = build_stage1_prospective_bundle(
            app.runtime, ctx, at=self.clock.now(), external_payload=ext_payload,
        )
        self.assertEqual(len(bundle_still_live.intentions), 1)

        # 3. Stage-1 send -> Stage-2 prose -> Judge APPROVE -> confirmed delivered receipt DOES commit callback!
        async def _full_send(envelope):
            if any(item.purpose == persona_judge.DRAFT_PURPOSE for item in envelope.original.context.materials):
                return answered(json.dumps({
                    "decision": "send",
                    "score": 92,
                    "reason": "natural",
                }, ensure_ascii=False))
            if envelope.original.output_format == "proactive_plan":
                return answered(json.dumps({
                    "decision": "send",
                    "decision_confidence": 0.9,
                    "angle": "眨眼玩梗问要不要去补给",
                    "facts": [],
                    "avoid": [],
                    "activated_intention_id": "seed-playful-1",
                }, ensure_ascii=False))
            return answered("晚风挺凉快，要不要顺道出去补给点零食和水果？")

        self.model_behavior = _full_send
        t_ok = (await self.contact(app, self.opportunity("seed-delivered-ok"))).unwrap().task
        self.assertEqual(t_ok.state, "succeeded")
        for _ in range(6):
            if not app.proactive.outstanding_judgements():
                break
            self.clock.advance(timedelta(seconds=5))
            app.contact_schedule.advance()
            await self.until(lambda: not app.contact_schedule.active_handles, seconds=5)
        self.assertEqual(app.proactive.outstanding_judgements(), ())
        await self.delivery_state(app, t_ok.task_id, "delivered")

        state_after = read_prospective_state(app.runtime, ctx)
        self.assertTrue(state_after["seed_callbacks"])
        # Now the 1-shot playful_seed is cleanly exhausted from future Stage-1 bundles!
        bundle_exhausted = build_stage1_prospective_bundle(
            app.runtime, ctx, at=self.clock.now(), external_payload=ext_payload,
        )
        self.assertEqual(bundle_exhausted.intentions, ())

    def test_memory_provider_read_lease_enforces_documented_purposes_in_bare_python(self):
        """Bare-Python contract check: issue_memory_read strictly enforces documented recall/summary purposes."""
        from copy import deepcopy
        from types import SimpleNamespace as _NS
        from companion_v2.adapters.astrbot.memory_providers import ExternalMemoryProviderRegistry
        from companion_v2.execution.models import TaskError

        plugin = object()
        star = _NS(star_cls=plugin, activated=True)
        native = _NS(get_all_stars=lambda: [star])
        registry = ExternalMemoryProviderRegistry(native)
        self.addCleanup(registry.close)
        registry.register(
            "linked_rw", plugin=plugin,
            read=lambda _: {}, write=lambda _: "loop-1", linked_memory_read=True,
        )
        rw_entry = registry.select("write")
        scope = {"revision": 1, "members": ["m1"]}

        recall_req = {"context": {"k": 1}, "purpose": "recall", "source_plugin": "host", "schema": "v1"}
        issued = registry.issue_memory_read(rw_entry, recall_req, lambda: deepcopy(scope))
        self.assertEqual(registry.authorize_memory_read(issued), scope)
        for bad_purpose in ("prospective_drawer", "open_loop_lifecycle", "arbitrary"):
            with self.assertRaises(TaskError) as err:
                registry.issue_memory_read(rw_entry, {**recall_req, "purpose": bad_purpose}, lambda: deepcopy(scope))
            self.assertEqual(err.exception.code, "memory_read_authorization_required")
        scope["revision"] += 1
        with self.assertRaises(TaskError) as rev_err:
            registry.authorize_memory_read(issued)
        self.assertEqual(rev_err.exception.code, "memory_read_authorization_changed")

    async def test_pinned_memory_seed_suppressed_by_retire_fade_or_oneshot_is_filtered_from_stage1_memory(self):
        """Automatic Stage-1 retire_intentions, soft-miss fade, and 1-shot playful_seed exhaustion
        filter the corresponding pinned memory:<atom_id> out of _internal_memory_materials without
        affecting unrelated pinned memories; also covers playful_seed guardrail & core_memory pre-filter."""
        from dataclasses import replace as _replace
        from companion_v2.foundation.refs import SourceRef as _SourceRef, VersionRef as _VersionRef
        from companion_v2.memory.models import Proposal as _Proposal
        from companion_v2.memory.reflection_output import _apply_epistemic_guardrail
        from companion_v2.proactive.prospective import (
            apply_stage1_prospective_outcome,
            build_stage1_prospective_bundle,
            commit_delivered_prospective_activation,
            extract_external_prospective,
            record_soft_miss,
        )
        from companion_v2.sources.models import SourceRecord as _SourceRecord

        app = await self.enabled()
        ctx = self.contact_context()
        now = self.clock.now()

        seed_records = []

        def _seed_pinned(tag, *, predicate, obj, rep, qualifiers=None, discourse_basis="", retention="durable", valid_to=None):
            src = _SourceRef(f"src-{tag}", "conversation.host_input", ctx.scope, _VersionRef(f"src-{tag}", 1), now)
            rec = _SourceRecord(src, ctx.audience, f"h-{tag}", rep)
            app.memory.writer.sources.publish(rec, observed_at=now).unwrap()
            seed_records.append(rec)
            ev = _replace(
                app.memory.writer.access.capture(ctx, src),
                speaker_id=ctx.actor.subject.subject_id,
                source_kind="human_message",
            )
            prop = _Proposal(
                operation="add",
                predicate=predicate,
                object=obj,
                representation=rep,
                qualifiers=qualifiers or {},
                retention=retention,
                context_mode="pinned",
                valid_to=valid_to,
                discourse_basis=discourse_basis,
                predicate_domain="relationship",
                evidence=(ev,),
                confidence=0.88,
            )
            return app.memory.writer.submit(ctx, prop, operation_key=f"op-{tag}").unwrap()["atom_id"]

        normal_id = _seed_pinned(
            "normal-fact",
            predicate="饮食偏好",
            obj="喜欢喝无糖拿铁",
            rep="用户平时最喜欢喝无糖冰拿铁。",
        )
        seed_id = _seed_pinned(
            "playful-kiss",
            predicate="双人小习惯试探",
            obj="早安吻",
            rep="对方俏皮提起以后想要早安吻。",
            qualifiers={"cue_kind": "playful_seed", "surface_phrase": "早安吻", "true_meaning": "早上轻逗一句"},
            discourse_basis="playful_seed",
            retention="short",
            valid_to=now + timedelta(days=7),
        )
        ritual_id = _seed_pinned(
            "night-song",
            predicate="双人小习惯",
            obj="晚安曲",
            rep="睡前偶尔互相分享一首歌。",
            qualifiers={"cue_kind": "ritual", "surface_phrase": "晚安曲", "true_meaning": "睡前分享一首歌"},
        )
        retire_id = _seed_pinned(
            "retire-idiom",
            predicate="双人默契",
            obj="去补给",
            rep="去补给是指去超市采购。",
            qualifiers={"cue_kind": "shared_idiom", "surface_phrase": "去补给", "true_meaning": "去超市采购"},
        )

        def _material_ids(tag):
            return {
                c.contribution_id
                for c in app.proactive._internal_memory_materials(
                    ctx, (seed_records[0],), session_key=f"memory-check-{tag}", deadline_at=now + timedelta(minutes=5),
                )
            }

        # Initially all 4 pinned atoms appear in proactive memory materials.
        initial_ids = _material_ids("init")
        for aid in (normal_id, seed_id, ritual_id, retire_id):
            self.assertIn(f"memory:{aid}", initial_ids)

        # 1. Exhaust 1-shot playful_seed -> filtered from _internal_memory_materials while others stay!
        bundle1 = build_stage1_prospective_bundle(app.runtime, ctx, at=now)
        out1 = apply_stage1_prospective_outcome(
            app.runtime, ctx, bundle1,
            brief={"decision": "send", "activated_intention_id": seed_id},
            at=now, purpose="greeting",
        )
        self.assertIsNotNone(out1["pending_activation"])
        commit_delivered_prospective_activation(
            app.runtime, ctx, out1["pending_activation"], at=now, contact_id="contact-seed-1",
        )
        after_oneshot = _material_ids("oneshot")
        self.assertNotIn(f"memory:{seed_id}", after_oneshot)
        self.assertIn(f"memory:{normal_id}", after_oneshot)
        self.assertIn(f"memory:{ritual_id}", after_oneshot)

        # 2. Soft-miss fade (>= 2) on ritual atom -> filtered from _internal_memory_materials.
        # An earlier ignored delivery before miss #2 MUST NOT resurrect the faded ritual on later user chat;
        # only a fresh post-miss delivery followed by user input within the re-engagement window revives it!
        record_soft_miss(app.runtime, ctx, f"intent:pc_memory_seed:{ritual_id}", at=now, alt_keys=(ritual_id,))
        commit_delivered_prospective_activation(
            app.runtime,
            ctx,
            {
                "intention_id": ritual_id,
                "item_key": f"intent:pc_memory_seed:{ritual_id}",
                "origin_vibe": "confirmed",
                "alt_keys": [f"intent:pc_memory_seed:{ritual_id}", f"idiom:pc_local:{ritual_id}", ritual_id],
                "has_soft_miss": True,
            },
            at=now + timedelta(hours=1),
            contact_id="contact-ritual-ignored-1",
        )
        record_soft_miss(app.runtime, ctx, f"intent:pc_memory_seed:{ritual_id}", at=now + timedelta(hours=14), alt_keys=(ritual_id,))
        after_fade = _material_ids("fade")
        self.assertNotIn(f"memory:{ritual_id}", after_fade)
        self.assertIn(f"memory:{normal_id}", after_fade)

        from companion_v2.conversation import native_turns as _native_turns
        _native_turns.note_private_window_input(
            app.runtime,
            _native_turns._private_window(ctx.scope),
            (now + timedelta(hours=15)).isoformat(),
        )
        # Miss #2 invalidated the ignored delivery at T+1h, so later user input keeps ritual faded!
        still_faded_after_reply = _material_ids("still-faded-after-reply")
        self.assertNotIn(f"memory:{ritual_id}", still_faded_after_reply)

        # A fresh delivery AFTER miss #2 followed by timely user reply revives in-memory BEFORE persist!
        commit_delivered_prospective_activation(
            app.runtime,
            ctx,
            {
                "intention_id": ritual_id,
                "item_key": f"intent:pc_memory_seed:{ritual_id}",
                "origin_vibe": "confirmed",
                "alt_keys": [f"intent:pc_memory_seed:{ritual_id}", f"idiom:pc_local:{ritual_id}", ritual_id],
                "has_soft_miss": True,
            },
            at=now + timedelta(hours=16),
            contact_id="contact-ritual-revive-2",
        )
        _native_turns.note_private_window_input(
            app.runtime,
            _native_turns._private_window(ctx.scope),
            (now + timedelta(hours=17)).isoformat(),
        )
        after_revive = _material_ids("revive")
        self.assertIn(f"memory:{ritual_id}", after_revive)

        # 2b. Promoting a 1-shot-spent playful_seed via operation="correct" to durable stable_preference
        # (preserving immutable qualifiers["cue_kind"]="playful_seed") MUST restore it in bundle, drawer, AND _internal_memory_materials!
        from companion_v2.memory.models import AtomRef as _AtomRef
        from companion_v2.proactive.prospective import project_drawer_items
        src_promo = _SourceRef("src-promote-kiss", "conversation.host_input", ctx.scope, _VersionRef("src-promote-kiss", 1), now)
        app.memory.writer.sources.publish(
            _SourceRecord(src_promo, ctx.audience, "h-promo", "好呀，以后每天早安吻都算我们的默契啦"),
            observed_at=now,
        ).unwrap()
        ev_promo = _replace(
            app.memory.writer.access.capture(ctx, src_promo),
            speaker_id=ctx.actor.subject.subject_id,
            source_kind="human_message",
        )
        promote_prop = _Proposal(
            operation="correct",
            target=_AtomRef(seed_id, 1),
            predicate="双人小习惯试探",
            object="早安吻",
            representation="双方确认早安吻成为长期双人默契。",
            qualifiers={"cue_kind": "playful_seed", "surface_phrase": "早安吻", "true_meaning": "早上轻逗一句"},
            retention="durable",
            context_mode="pinned",
            valid_to=None,
            discourse_basis="stable_preference",
            predicate_domain="relationship",
            evidence=(ev_promo,),
            confidence=0.92,
        )
        promoted_receipt = app.memory.writer.submit(ctx, promote_prop, operation_key="op-promote-kiss").unwrap()
        self.assertEqual(promoted_receipt["atom_id"], seed_id)
        self.assertEqual(promoted_receipt["revision"], 2)

        bundle_promoted = build_stage1_prospective_bundle(app.runtime, ctx, at=now + timedelta(hours=3))
        promoted_idiom = next((item for item in bundle_promoted.idioms if item.atom_id == seed_id), None)
        self.assertIsNotNone(promoted_idiom)
        self.assertEqual(promoted_idiom.origin_vibe, "confirmed")
        drawer_promoted = project_drawer_items(bundle_promoted)
        promoted_card = next((c for c in drawer_promoted if c.get("atom_id") == seed_id), None)
        self.assertIsNotNone(promoted_card)
        self.assertEqual(promoted_card["kind"], "shared_idiom")
        after_promote_mem = _material_ids("promoted")
        self.assertIn(f"memory:{seed_id}", after_promote_mem)

        # 3. Stage-1 retire_intentions on shared_idiom atom -> filtered from _internal_memory_materials,
        # while hallucinated unrelated pinned atom_ids outside bundle MUST be ignored!
        bundle2 = build_stage1_prospective_bundle(app.runtime, ctx, at=now)
        retire_res = apply_stage1_prospective_outcome(
            app.runtime, ctx, bundle2,
            brief={"decision": "skip", "retire_intentions": [retire_id, normal_id, "hallucinated-atom-999"]},
            at=now, purpose="chat",
        )
        self.assertEqual(retire_res["retired"], [retire_id])
        after_retire = _material_ids("retire")
        self.assertNotIn(f"memory:{retire_id}", after_retire)
        self.assertIn(f"memory:{normal_id}", after_retire)

        # 4. Polish check: playful_seed with explicit valid_to, retention="durable", confidence=0.55 downgrades cleanly to short.
        src_g = _SourceRef("src-guard-1", "conversation.host_input", ctx.scope, _VersionRef("src-guard-1", 1), now)
        app.memory.writer.sources.publish(_SourceRecord(src_g, ctx.audience, "h-g", "试探一下"), observed_at=now).unwrap()
        ev_g = _replace(
            app.memory.writer.access.capture(ctx, src_g),
            speaker_id=ctx.actor.subject.subject_id,
            source_kind="human_message",
        )
        low_conf_seed = _Proposal(
            operation="add",
            predicate="试探小念头",
            object="早安问候",
            representation="随口提起的小念头。",
            retention="durable",
            valid_to=now + timedelta(days=5),
            discourse_basis="playful_seed",
            predicate_domain="relationship",
            evidence=(ev_g,),
            confidence=0.55,
        )
        guarded_prop, skip_reason = _apply_epistemic_guardrail(low_conf_seed, now=now)
        self.assertIsNone(skip_reason)
        self.assertEqual(guarded_prop.retention, "short")

        # 5. Polish check: extract_external_prospective scans [双人默契], source="core_memory",
        # maps trial 小习惯（试探中） to playful_seed, and strips curly quotes cleanly.
        _ints, parsed_idioms = extract_external_prospective(
            {
                "provider_id": "ext-demo",
                "items": [
                    {"id": "item-1", "source": "core_memory", "content": "小习惯：「睡前听一首歌」（随心情自然互动）"},
                    {"id": "item-2", "content": "- [双人默契] 小念头（试探中）：「早安吻」"},
                    {"id": "item-3", "source": "core_memory", "content": "暗号：“去补给”↔“去超市采购”"},
                    {"id": "item-4", "source": "core_memory", "content": "[双人默契] 小习惯（试探中）：「晚安曲」↔「睡前分享一首歌」"},
                ],
            },
            now=now,
        )
        by_surface = {i.surface_phrase: i for i in parsed_idioms}
        self.assertEqual(set(by_surface.keys()), {"睡前听一首歌", "早安吻", "去补给", "晚安曲"})
        self.assertEqual(by_surface["去补给"].true_meaning, "去超市采购")
        self.assertEqual(by_surface["晚安曲"].kind, "playful_seed")
        self.assertEqual(by_surface["晚安曲"].origin_vibe, "playful_seed")

        # 5b. External twin suppression: retiring/dismissing an external structured open_loop
        # ALSO suppresses its paired <core_memory> gloss twin (core-<hash>) so it never resurrects!
        twin_payload = {
            "provider_id": "ext-demo",
            "open_loops": [
                {
                    "id": "ext-loop-twin-1",
                    "topic": "约好晚上一起去星港吹风",
                    "kind": "promise",
                    "owner": "both",
                    "surface_phrase": "星港",
                    "true_meaning": "深夜天台吹风",
                }
            ],
            "items": [
                {
                    "id": "core-bundle-twin",
                    "source": "core_memory",
                    "content": "<core_memory>\n[双人默契] 暗号「星港」↔「深夜天台吹风」\n</core_memory>",
                }
            ],
        }
        twin_before = build_stage1_prospective_bundle(app.runtime, ctx, at=now, external_payload=twin_payload)
        self.assertIn("ext-loop-twin-1", [i.intention_id for i in twin_before.intentions])
        self.assertIn("星港", [i.surface_phrase for i in twin_before.idioms if i.source == "external_memory"])
        twin_retire = apply_stage1_prospective_outcome(
            app.runtime,
            ctx,
            twin_before,
            brief={"decision": "skip", "retire_intentions": ["ext-loop-twin-1"]},
            at=now,
            purpose="chat",
        )
        self.assertEqual(twin_retire["retired"], ["ext-loop-twin-1"])
        twin_after = build_stage1_prospective_bundle(app.runtime, ctx, at=now, external_payload=twin_payload)
        self.assertNotIn("ext-loop-twin-1", [i.intention_id for i in twin_after.intentions])
        self.assertEqual(
            [i for i in twin_after.idioms if i.source == "external_memory" and i.surface_phrase == "星港"],
            [],
            "paired <core_memory> gloss twin must stay suppressed after loop retire",
        )

        # 5b2. Twin 1-shot playful_seed delivery & 2-strike soft-miss fade MUST also suppress
        # their paired <core_memory> core-* twins symmetrically (zero resurrection in bundle or drawer)!
        seed_twin_payload = {
            "provider_id": "ext-demo",
            "open_loops": [
                {
                    "id": "ext-loop-seed-twin-1",
                    "topic": "晨露",
                    "kind": "playful_seed",
                    "owner": "both",
                    "surface_phrase": "晨露",
                    "true_meaning": "起床轻逗一句",
                    "playful_seed": True,
                }
            ],
            "items": [
                {
                    "id": "core-seed-twin",
                    "source": "core_memory",
                    "content": "<core_memory>\n[双人默契] 小念头（试探中）：「晨露」↔「起床轻逗一句」\n</core_memory>",
                }
            ],
        }
        seed_twin_before = build_stage1_prospective_bundle(app.runtime, ctx, at=now, external_payload=seed_twin_payload)
        self.assertIn("ext-loop-seed-twin-1", [i.intention_id for i in seed_twin_before.intentions])
        seed_twin_out = apply_stage1_prospective_outcome(
            app.runtime,
            ctx,
            seed_twin_before,
            brief={"decision": "send", "activated_intention_id": "ext-loop-seed-twin-1"},
            at=now,
            purpose="greeting",
        )
        self.assertIsNotNone(seed_twin_out["pending_activation"])
        commit_delivered_prospective_activation(
            app.runtime, ctx, seed_twin_out["pending_activation"], at=now, contact_id="contact-seed-twin-1",
        )
        seed_twin_after = build_stage1_prospective_bundle(app.runtime, ctx, at=now, external_payload=seed_twin_payload)
        self.assertNotIn("ext-loop-seed-twin-1", [i.intention_id for i in seed_twin_after.intentions])
        self.assertEqual(
            [i for i in seed_twin_after.idioms if i.source == "external_memory" and i.surface_phrase == "晨露"],
            [],
            "1-shot playful_seed delivery must suppress paired <core_memory> twin",
        )
        self.assertEqual(
            [c for c in project_drawer_items(seed_twin_after) if c.get("surface_phrase") == "晨露"],
            [],
        )

        ritual_twin_payload = {
            "provider_id": "ext-demo",
            "open_loops": [
                {
                    "id": "ext-loop-ritual-twin-1",
                    "topic": "月光曲",
                    "kind": "ritual",
                    "owner": "both",
                    "recurrence": "daily",
                    "surface_phrase": "月光曲",
                    "true_meaning": "睡前分享一段旋律",
                }
            ],
            "items": [
                {
                    "id": "core-ritual-twin",
                    "source": "core_memory",
                    "content": "<core_memory>\n[双人默契] 小习惯：「月光曲」↔「睡前分享一段旋律」\n</core_memory>",
                }
            ],
        }
        rt_b0 = build_stage1_prospective_bundle(app.runtime, ctx, at=now, external_payload=ritual_twin_payload)
        apply_stage1_prospective_outcome(
            app.runtime,
            ctx,
            rt_b0,
            brief={"decision": "skip", "skip_reason": "no_natural_opening", "skipped_intention_id": "ext-loop-ritual-twin-1"},
            at=now,
            purpose="greeting",
        )
        rt_b1 = build_stage1_prospective_bundle(
            app.runtime, ctx, at=now + timedelta(hours=13), external_payload=ritual_twin_payload,
        )
        apply_stage1_prospective_outcome(
            app.runtime,
            ctx,
            rt_b1,
            brief={"decision": "skip", "skip_reason": "repetitive", "skipped_intention_id": "ext-loop-ritual-twin-1"},
            at=now + timedelta(hours=13),
            purpose="followup",
        )
        rt_after_fade = build_stage1_prospective_bundle(
            app.runtime, ctx, at=now + timedelta(hours=14), external_payload=ritual_twin_payload,
        )
        self.assertNotIn("ext-loop-ritual-twin-1", [i.intention_id for i in rt_after_fade.intentions])
        self.assertEqual(
            [i for i in rt_after_fade.idioms if i.source == "external_memory" and i.surface_phrase == "月光曲"],
            [],
            "2-strike soft-miss fade must suppress paired <core_memory> twin",
        )
        self.assertEqual(
            [c for c in project_drawer_items(rt_after_fade) if c.get("surface_phrase") == "月光曲"],
            [],
        )

        # 5b3. Concurrent multi-thread mutations across prospective state sub-dicts must NEVER lose updates
        # and concurrent commit_delivered_prospective_activation with same contact_id stays strictly idempotent.
        from concurrent.futures import ThreadPoolExecutor
        from companion_v2.proactive.prospective import dismiss_prospective_item

        def _worker_dismiss(idx: int):
            dismiss_prospective_item(
                app.runtime, ctx, f"concurrent:dismiss:{idx}", at=now, reason="user_dismissed",
            )

        def _worker_soft_miss(idx: int):
            record_soft_miss(
                app.runtime, ctx, f"concurrent:miss:{idx}", at=now, reason="stage1_skip:repetitive",
            )

        def _worker_same_seed(_idx: int):
            return commit_delivered_prospective_activation(
                app.runtime,
                ctx,
                {
                    "intention_id": "concurrent-seed-1",
                    "item_key": "intent:external_open_loop:concurrent-seed-1",
                    "origin_vibe": "playful_seed",
                    "alt_keys": ["concurrent-seed-1"],
                },
                at=now,
                contact_id="contact-concurrent-idempotent-1",
            )

        with ThreadPoolExecutor(max_workers=4) as pool:
            futs = []
            for i in range(6):
                futs.append(pool.submit(_worker_dismiss, i))
                futs.append(pool.submit(_worker_soft_miss, i))
                futs.append(pool.submit(_worker_same_seed, i))
            for fut in futs:
                fut.result()

        concurrent_state = read_prospective_state(app.runtime, ctx)
        for i in range(6):
            self.assertIn(f"concurrent:dismiss:{i}", concurrent_state["dismissed"])
            self.assertIn(f"concurrent:miss:{i}", concurrent_state["soft_misses"])
        self.assertEqual(
            concurrent_state["seed_callbacks"]["intent:external_open_loop:concurrent-seed-1"]["count"],
            1,
            "concurrent delivery commits with the same contact_id must increment seed_callbacks exactly once",
        )

        # 5c. Standalone memory governance: source_revoked, future valid_from, disabled memory,
        # automatic_context=False, and delegated(ctx)=True MUST suppress local pc_memory_seed atoms!
        from companion_v2.proactive.prospective import external_gloss_synthetic_id
        self.assertTrue(external_gloss_synthetic_id("去补给", "去超市采购").startswith("core-"))

        src_future = _SourceRef("src-future-gloss", "conversation.host_input", ctx.scope, _VersionRef("src-future-gloss", 1), now)
        app.memory.writer.sources.publish(
            _SourceRecord(src_future, ctx.audience, "h-future", "以后从下周起试试早起打卡"),
            observed_at=now,
        ).unwrap()
        ev_future = _replace(
            app.memory.writer.access.capture(ctx, src_future),
            speaker_id=ctx.actor.subject.subject_id,
            source_kind="human_message",
        )
        future_id = app.memory.writer.submit(
            ctx,
            _Proposal(
                operation="add",
                predicate="双人默契",
                object="晨光号",
                representation="晨光号是指早起互道早安。",
                qualifiers={"cue_kind": "shared_idiom", "surface_phrase": "晨光号", "true_meaning": "早起互道早安"},
                retention="durable",
                context_mode="pinned",
                valid_from=now + timedelta(days=2),
                discourse_basis="stable_preference",
                predicate_domain="relationship",
                evidence=(ev_future,),
                confidence=0.9,
            ),
            operation_key="op-future-gloss",
        ).unwrap()["atom_id"]

        src_revokable = _SourceRef("src-revokable-gloss", "conversation.host_input", ctx.scope, _VersionRef("src-revokable-gloss", 1), now)
        app.memory.writer.sources.publish(
            _SourceRecord(src_revokable, ctx.audience, "h-rev", "灯塔代表下班报平安"),
            observed_at=now,
        ).unwrap()
        ev_rev = _replace(
            app.memory.writer.access.capture(ctx, src_revokable),
            speaker_id=ctx.actor.subject.subject_id,
            source_kind="human_message",
        )
        revokable_id = app.memory.writer.submit(
            ctx,
            _Proposal(
                operation="add",
                predicate="双人默契",
                object="灯塔",
                representation="灯塔代表下班报平安。",
                qualifiers={"cue_kind": "shared_idiom", "surface_phrase": "灯塔", "true_meaning": "下班报平安"},
                retention="durable",
                context_mode="pinned",
                discourse_basis="stable_preference",
                predicate_domain="relationship",
                evidence=(ev_rev,),
                confidence=0.9,
            ),
            operation_key="op-revokable-gloss",
        ).unwrap()["atom_id"]

        gov_before = build_stage1_prospective_bundle(
            app.runtime, ctx, at=now, memory_context=app.memory.context,
        )
        gov_before_ids = {i.atom_id for i in gov_before.idioms}
        self.assertNotIn(future_id, gov_before_ids, "future valid_from atom must not surface early")
        self.assertIn(revokable_id, gov_before_ids)

        # Revoking the underlying source must immediately hide the atom when governed by memory_context.
        app.memory.writer.sources.revoke(
            src_revokable, expected_governance_revision=1, observed_at=now,
        ).unwrap()
        gov_revoked = build_stage1_prospective_bundle(
            app.runtime, ctx, at=now, memory_context=app.memory.context,
        )
        self.assertNotIn(revokable_id, {i.atom_id for i in gov_revoked.idioms})

        # Delegated ownership or automatic_context=False / memory.enabled=False must suppress all local memory glosses!
        from unittest.mock import patch as _gov_patch
        orig_policy_for = app.memory.writer.access.policy_for
        with _gov_patch.object(app.memory.context, "delegated", return_value=True):
            gov_delegated = build_stage1_prospective_bundle(
                app.runtime, ctx, at=now, memory_context=app.memory.context,
            )
            self.assertFalse(any(i.source == "pc_local" and i.atom_id for i in gov_delegated.idioms))
        with _gov_patch.object(
            app.memory.writer.access,
            "policy_for",
            side_effect=lambda c: _replace(orig_policy_for(c), automatic_context=False),
        ):
            gov_no_auto = build_stage1_prospective_bundle(
                app.runtime, ctx, at=now, memory_context=app.memory.context,
            )
            self.assertFalse(any(i.source == "pc_local" and i.atom_id for i in gov_no_auto.idioms))
        with _gov_patch.object(
            app.memory.writer.access,
            "policy_for",
            side_effect=lambda c: _replace(orig_policy_for(c), enabled=False),
        ):
            gov_disabled = build_stage1_prospective_bundle(
                app.runtime, ctx, at=now, memory_context=app.memory.context,
            )
            self.assertFalse(any(i.source == "pc_local" and i.atom_id for i in gov_disabled.idioms))

        # 6. Non-pinned (context_mode="relevant") playful_seed promoted via operation="correct" to durable
        # stable_preference MUST remain visible in Stage-1 bundle & WebUI drawer with origin_vibe="confirmed"!
        src_rel = _SourceRef("src-rel-seed", "conversation.host_input", ctx.scope, _VersionRef("src-rel-seed", 1), now)
        app.memory.writer.sources.publish(
            _SourceRecord(src_rel, ctx.audience, "h-rel", "随口提过周末夜巡这个暗号"),
            observed_at=now,
        ).unwrap()
        ev_rel = _replace(
            app.memory.writer.access.capture(ctx, src_rel),
            speaker_id=ctx.actor.subject.subject_id,
            source_kind="human_message",
        )
        rel_seed_id = app.memory.writer.submit(
            ctx,
            _Proposal(
                operation="add",
                predicate="双人暗号试探",
                object="夜巡",
                representation="随口提过夜巡代表深夜散步。",
                qualifiers={"cue_kind": "playful_seed", "surface_phrase": "夜巡", "true_meaning": "深夜散步"},
                retention="short",
                context_mode="relevant",
                valid_to=now + timedelta(days=7),
                discourse_basis="playful_seed",
                predicate_domain="relationship",
                evidence=(ev_rel,),
                confidence=0.82,
            ),
            operation_key="op-rel-seed-1",
        ).unwrap()["atom_id"]
        rel_promoted = app.memory.writer.submit(
            ctx,
            _Proposal(
                operation="correct",
                target=_AtomRef(rel_seed_id, 1),
                predicate="双人暗号试探",
                object="夜巡",
                representation="确认夜巡代表深夜散步。",
                qualifiers={"cue_kind": "playful_seed", "surface_phrase": "夜巡", "true_meaning": "深夜散步"},
                retention="durable",
                context_mode="relevant",
                valid_to=None,
                discourse_basis="stable_preference",
                predicate_domain="relationship",
                evidence=(ev_rel,),
                confidence=0.92,
            ),
            operation_key="op-rel-seed-promote",
        ).unwrap()
        self.assertEqual(rel_promoted["revision"], 2)
        bundle_rel = build_stage1_prospective_bundle(app.runtime, ctx, at=now + timedelta(hours=3))
        rel_idiom = next((item for item in bundle_rel.idioms if item.atom_id == rel_seed_id), None)
        self.assertIsNotNone(rel_idiom)
        self.assertEqual(rel_idiom.origin_vibe, "confirmed")
        self.assertTrue(any(c.get("atom_id") == rel_seed_id for c in project_drawer_items(bundle_rel)))

        # 7. Polish check: legacy_json Stage-2 write_request_for strips planning-only IDs from contact_brief.
        from types import SimpleNamespace
        from companion_v2.proactive.staged_prompts import _PLAN_ONLY_BRIEF_KEYS, write_request_for
        self.assertEqual(_PLAN_ONLY_BRIEF_KEYS, frozenset({"activated_intention_id", "retire_intentions", "skipped_intention_id"}))
        prefs = app.proactive.preferences.read(ctx, observed_at=now).unwrap()
        dummy_base = SimpleNamespace(
            context=SimpleNamespace(materials=(), snapshots=(), notices=()),
            role_instruction="你是角色本体。",
            instruction="",
            user_instruction="",
            output_format="proactive_contact",
            response_format="json",
            response_schema_json=None,
            event=SimpleNamespace(scope=ctx.scope),
            role_binding=ctx.role_binding,
        )
        dummy_job = SimpleNamespace(
            plan={
                "decision": "send",
                "angle": "轻声问候",
                "facts": ["昨晚聊到音乐"],
                "avoid": [],
                "activated_intention_id": "secret-plan-id-1",
                "retire_intentions": ["old-id-2"],
                "skipped_intention_id": "skip-id-3",
            },
            intent=SimpleNamespace(purpose="chat", thought=SimpleNamespace(summary="轻声打招呼")),
            automatic_origin={},
            diagnostic_origin=None,
            role_instruction="你是角色本体。",
            administrator_test=False,
            diagnostic_image_intent=None,
            voice_policy=None,
        )
        from unittest.mock import patch as _patch
        with _patch("companion_v2.proactive.staged_prompts.replace", side_effect=lambda obj, **kw: SimpleNamespace(**{**vars(obj), **kw})):
            write_req = write_request_for(
                dummy_base,
                dummy_job,
                (),
                prefs,
                reactions_available=False,
                voice_available=False,
                poke_available=False,
                extra_instruction="",
            )
        brief_mat = next(m for m in write_req.context.materials if m.purpose == "contact_brief")
        parsed_brief = json.loads(brief_mat.payload)
        self.assertEqual(parsed_brief["angle"], "轻声问候")
        for secret_key in ("activated_intention_id", "retire_intentions", "skipped_intention_id"):
            self.assertNotIn(secret_key, parsed_brief)
