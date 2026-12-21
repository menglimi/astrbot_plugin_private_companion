"""Regression tests for expression sample canonicalization, assemble backoff, pin lock, and soft-archive auto-eviction."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from companion_v2.execution.models import (
    TaskContext,
    TaskError,
    digest,
    encode,
    stamp,
)
from companion_v2.expression import feedback as style_feedback
from companion_v2.expression import style_eviction, style_rotation
from companion_v2.expression.configuration import DEFAULTS, ExpressionLearningSettings
from companion_v2.expression.style_evidence import (
    INPUT_SAMPLE_SOURCE,
    canonicalize_expression_sample_text,
)
from companion_v2.expression.style_service import (
    ASSEMBLE_BACKOFF_BASE_SECONDS,
    ExpressionStyleService,
)
from companion_v2.expression.style_management import ExpressionStyleManagement
from companion_v2.foundation.refs import (
    AudienceRef,
    RoleOwnerRef,
    ScopeKind,
    ScopeRef,
    SubjectKind,
    SubjectRef,
)
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.storage.runtime import StorageRuntime
from tests.test_host_application import HostFixture
from tests.test_management_access import SCOPE as HOST_SCOPE


NOW = datetime(2026, 12, 21, 8, 0, tzinfo=timezone.utc)


def _private_context(session_id="u-1"):
    scope = ScopeRef("inst", "qq", ScopeKind.PRIVATE, session_id, "bot", "acc", f"conv-{session_id}", session_id)
    role = SubjectRef("inst", SubjectKind.BOT, "kazusa")
    actor_subject = SubjectRef("inst", SubjectKind.HUMAN, session_id)
    principal = AuthenticatedHostPrincipal("qq", "acc", session_id, "user")
    actor = ResolvedIdentity(principal, actor_subject, "bind-1", 1, 1)
    binding = RoleBinding(scope, role, 1)
    return TaskContext(actor, binding, AudienceRef(scope, (actor_subject,)))


def _insert_adopted_rule(
    runtime,
    *,
    owner_key,
    scope_key,
    signal_id,
    created_at,
    decided_at=None,
    confidence=0.80,
    decided_by="dashboard:op",
    with_snapshot=True,
):
    run_id = f"run:{signal_id}"
    handle = f"input:{signal_id}"
    doc = {
        "opened_at": stamp(created_at - timedelta(hours=1)),
        "closed_at": stamp(created_at),
        "handles": [handle],
        "characters": 10,
        "source_kind": "shared_pack" if with_snapshot else INPUT_SAMPLE_SOURCE,
    }
    if with_snapshot:
        doc["handles"] = []
        doc["characters"] = 0
        evidence = []
    else:
        evidence = [handle]
    applicability = {"channel": "any", "intent": "any", "audience": "any"}
    with runtime.transaction() as conn:
        conn.execute(
            """INSERT INTO expression_style_runs VALUES (?, ?, ?, ?, ?, ?, 'decided', ?, ?)""",
            (run_id, owner_key, scope_key, encode(doc), digest(signal_id), "summary", stamp(created_at), stamp(created_at)),
        )
        conn.execute(
            """INSERT INTO expression_style_signals
               (signal_id, run_id, owner_key, scope_key, dimension, observation, proposal,
                applicability_json, confidence, evidence_json, state, created_at, decided_at,
                decided_by, decision_key, ordinal)
               VALUES (?, ?, ?, ?, 'diction', 'obs', ?, ?, ?, ?, 'adopted', ?, ?, ?, ?, 0)""",
            (
                signal_id,
                run_id,
                owner_key,
                scope_key,
                f"proposal-{signal_id}",
                encode(applicability),
                confidence,
                encode(evidence),
                stamp(created_at),
                stamp(decided_at or created_at),
                decided_by,
                digest([signal_id, "adopt"]),
            ),
        )


class ExpressionEvictionAndCanonicalTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.runtime = StorageRuntime.open(data_root=Path(self.temp.name), installation_id="inst")
        self.addCleanup(self.runtime.close)

    def test_defaults_pool_200_and_auto_eviction_enabled(self):
        self.assertEqual(DEFAULTS["active_signal_limit"], 200)
        self.assertIs(DEFAULTS["auto_eviction_enabled"], True)
        settings = ExpressionLearningSettings.from_values({})
        self.assertEqual(settings.active_signal_limit, 200)
        self.assertIs(settings.auto_eviction_enabled, True)

    def test_canonicalize_expression_sample_text_strips_wrappers_consistently(self):
        raw = "  <提及自己> 我真的很难过\n[合并转发聊天记录 · 共58条]\n路人: [图片]  "
        cleaned = canonicalize_expression_sample_text(raw, top_level_text_only=True, sample_chars=300)
        self.assertEqual(cleaned, "我真的很难过")
        # Re-canonicalizing already-cleaned material is idempotent.
        self.assertEqual(
            canonicalize_expression_sample_text(cleaned, top_level_text_only=False, sample_chars=300),
            cleaned,
        )
        # Raw mode keeps wrapper text intact and trims cleanly.
        kept = canonicalize_expression_sample_text("  [引用消息不可用]\n你好  ", top_level_text_only=False, sample_chars=50)
        self.assertIn("[引用消息不可用]", kept)

    def test_three_layer_shield_protects_pinned_positive_and_newbie_rules(self):
        ctx = _private_context()
        owner_key = digest(ctx.role_binding.role.subject_id)
        scope_key = digest(ctx.scope)
        family = (scope_key,)
        old_ts = NOW - timedelta(days=45)
        older_ts = NOW - timedelta(days=60)
        new_ts = NOW - timedelta(days=5)  # inside 14-day newbie shield

        _insert_adopted_rule(self.runtime, owner_key=owner_key, scope_key=scope_key,
                             signal_id="sig:pinned", created_at=older_ts, confidence=0.65)
        style_eviction.set_pin(self.runtime, "sig:pinned", pinned=True, at=NOW, actor="op", operation_key="op-pin")

        _insert_adopted_rule(self.runtime, owner_key=owner_key, scope_key=scope_key,
                             signal_id="sig:positive", created_at=older_ts, confidence=0.66)
        with self.runtime.transaction() as conn:
            fb_key = style_feedback._usage_prefix(owner_key, scope_key) + digest("sig:positive")
            conn.execute(
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                (fb_key, encode({
                    "signal_id": "sig:positive",
                    "positive_count": 2,
                    "negative_count": 0,
                    "last_feedback": "positive",
                    "last_feedback_at": stamp(NOW - timedelta(days=20)),
                    "review_reason": None,
                })),
            )

        _insert_adopted_rule(self.runtime, owner_key=owner_key, scope_key=scope_key,
                             signal_id="sig:newbie", created_at=new_ts, confidence=0.65)

        _insert_adopted_rule(self.runtime, owner_key=owner_key, scope_key=scope_key,
                             signal_id="sig:active-high", created_at=old_ts, confidence=0.92)
        style_rotation.record(
            self.runtime,
            owner_key=owner_key,
            scope_key=scope_key,
            signal_ids=("sig:active-high",),
            at=NOW - timedelta(days=1),
        )

        _insert_adopted_rule(self.runtime, owner_key=owner_key, scope_key=scope_key,
                             signal_id="sig:dormant-old", created_at=older_ts, confidence=0.72)

        _insert_adopted_rule(self.runtime, owner_key=owner_key, scope_key=scope_key,
                             signal_id="sig:negative", created_at=old_ts, confidence=0.88)
        with self.runtime.transaction() as conn:
            fb_key = style_feedback._usage_prefix(owner_key, scope_key) + digest("sig:negative")
            conn.execute(
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                (fb_key, encode({
                    "signal_id": "sig:negative",
                    "positive_count": 0,
                    "negative_count": 1,
                    "last_feedback": "negative",
                    "last_feedback_at": stamp(NOW - timedelta(days=20)),
                    "review_reason": None,
                })),
            )

        # Temporarily unreadable evidence consumes no active slot, even when pinned.
        _insert_adopted_rule(self.runtime, owner_key=owner_key, scope_key=scope_key,
                             signal_id="sig:unreadable", created_at=older_ts, confidence=0.65)
        style_eviction.set_pin(self.runtime, "sig:unreadable", pinned=True, at=NOW, actor="op", operation_key="op-2")
        with self.runtime.transaction() as conn:
            conn.execute("UPDATE expression_style_signals SET evidence_json = ? WHERE signal_id = ?",
                         ("invalid", "sig:unreadable"))

        self.assertTrue(style_eviction.has_evictable_capacity(
            self.runtime, ctx, owner_key, family, samples=None, at=NOW,
        ))

        with self.runtime.transaction() as conn:
            retired = style_eviction.retire_lowest_utility(
                conn, self.runtime, ctx, owner_key, family,
                needed=2, samples=None, at=NOW, operation_key="evict-1",
            )

        # Negative feedback rule is evicted first, then oldest unused dormant rule.
        self.assertEqual(retired, ["sig:negative", "sig:dormant-old"])

        # All 3 shielded rules + active-high remain adopted.
        rows = {
            r["signal_id"]: (r["state"], r["decided_by"])
            for r in self.runtime.read_all(
                "SELECT signal_id, state, decided_by FROM expression_style_signals",
                (),
            )
        }
        self.assertEqual(rows["sig:pinned"][0], "adopted")
        self.assertEqual(rows["sig:unreadable"][0], "adopted")
        self.assertEqual(rows["sig:positive"][0], "adopted")
        self.assertEqual(rows["sig:newbie"][0], "adopted")
        self.assertEqual(rows["sig:active-high"][0], "adopted")
        self.assertEqual(rows["sig:negative"], ("retired", style_eviction.AUTO_EVICT_ACTOR))
        self.assertEqual(rows["sig:dormant-old"], ("retired", style_eviction.AUTO_EVICT_ACTOR))

        reasons = style_eviction.read_retire_reasons_many(self.runtime, ["sig:negative", "sig:dormant-old"])
        self.assertEqual(reasons["sig:negative"]["reason"], "capacity_auto_evict")
        self.assertEqual(reasons["sig:dormant-old"]["reason"], "capacity_auto_evict")

        # Retiring 5 more only evicts sig:active-high and NEVER touches the 3 shielded rules.
        with self.runtime.transaction() as conn:
            retired_more = style_eviction.retire_lowest_utility(
                conn, self.runtime, ctx, owner_key, family,
                needed=5, samples=None, at=NOW, operation_key="evict-2",
            )
        self.assertEqual(retired_more, ["sig:active-high"])
        self.assertFalse(style_eviction.has_evictable_capacity(
            self.runtime, ctx, owner_key, family, samples=None, at=NOW,
        ))

    def test_assemble_backoff_doubles_and_resets_on_success(self):
        service = ExpressionStyleService(self.runtime)
        ctx = _private_context()
        policy = ExpressionLearningSettings.from_values({"scan_interval_minutes": 360})
        err = TaskError("expression_sample_changed", "mismatch")

        service._record_assemble_backoff(ctx, policy, NOW, "work:1", err)
        self.assertEqual(service.next_checks[ctx.key], NOW + timedelta(seconds=ASSEMBLE_BACKOFF_BASE_SECONDS))
        service._record_assemble_backoff(ctx, policy, NOW, "work:1", err)
        self.assertEqual(service.next_checks[ctx.key], NOW + timedelta(seconds=ASSEMBLE_BACKOFF_BASE_SECONDS * 2))
        service._record_assemble_backoff(ctx, policy, NOW, "work:1", err)
        self.assertEqual(service.next_checks[ctx.key], NOW + timedelta(seconds=ASSEMBLE_BACKOFF_BASE_SECONDS * 4))

        service._clear_assemble_backoff(ctx)
        service._record_assemble_backoff(ctx, policy, NOW, "work:1", err)
        self.assertEqual(service.next_checks[ctx.key], NOW + timedelta(seconds=ASSEMBLE_BACKOFF_BASE_SECONDS))

    def test_pin_unpin_and_clear_roundtrip(self):
        self.assertFalse(style_eviction.is_pinned(self.runtime, "sig:a"))
        style_eviction.set_pin(self.runtime, "sig:a", pinned=True, at=NOW, actor="dashboard:admin", operation_key="op-1")
        self.assertTrue(style_eviction.is_pinned(self.runtime, "sig:a"))
        self.assertEqual(style_eviction.read_pins_many(self.runtime, ["sig:a", "sig:b"]), {"sig:a"})
        style_eviction.set_pin(self.runtime, "sig:a", pinned=False, at=NOW, actor="dashboard:admin", operation_key="op-2")
        self.assertFalse(style_eviction.is_pinned(self.runtime, "sig:a"))
        self.assertEqual(style_eviction.read_pins_many(self.runtime, ["sig:a"]), set())
        style_eviction.set_pin(self.runtime, "sig:a", pinned=True, at=NOW, actor="dashboard:admin", operation_key="op-3")
        style_eviction.clear_pin(self.runtime, "sig:a")
        self.assertFalse(style_eviction.is_pinned(self.runtime, "sig:a"))


class ExpressionManagementPinAndAutoRetireTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    def selected_context(self):
        binding = self.identity.resolve_role(HOST_SCOPE, observed_at=self.clock.now()).unwrap()
        return TaskContext(self.important, binding, AudienceRef(HOST_SCOPE, (self.important.subject,)))

    @staticmethod
    def owner(context):
        return RoleOwnerRef(
            context.scope.installation_id,
            context.scope.bot_id,
            context.role_binding.role.subject_id,
        )

    async def test_management_list_and_command_pin_unpin_and_auto_retired_restore(self):
        host = await self.start()
        app = host.application
        manager = ExpressionStyleManagement(app)
        context = self.selected_context()
        owner_key = digest(self.owner(context))
        scope_key = digest(context.scope)
        at = app.tasks.now()

        _insert_adopted_rule(
            app.runtime,
            owner_key=owner_key,
            scope_key=scope_key,
            signal_id="sig:mgmt-pin",
            created_at=at - timedelta(days=30),
            decided_at=at - timedelta(days=30),
        )
        _insert_adopted_rule(
            app.runtime,
            owner_key=owner_key,
            scope_key=scope_key,
            signal_id="sig:mgmt-evict",
            created_at=at - timedelta(days=40),
            decided_at=at - timedelta(days=40),
        )

        adopted = manager.list(operator=self.core, context=context, state="adopted").unwrap()["items"]
        by_id = {item["signal_id"]: item for item in adopted}
        self.assertFalse(by_id["sig:mgmt-pin"]["pinned"])
        self.assertTrue(by_id["sig:mgmt-pin"]["can_pin"])
        self.assertIn("pin", by_id["sig:mgmt-pin"]["actions"])

        pinned = manager.command(
            operator=self.core,
            context=context,
            signal_id="sig:mgmt-pin",
            action="pin",
            view_token=by_id["sig:mgmt-pin"]["view_token"],
            operation_key="op:mgmt-pin",
        ).unwrap()
        self.assertTrue(pinned["pinned"])

        adopted_after = manager.list(operator=self.core, context=context, state="adopted").unwrap()["items"]
        pin_item = {item["signal_id"]: item for item in adopted_after}["sig:mgmt-pin"]
        self.assertTrue(pin_item["pinned"])
        self.assertIn("unpin", pin_item["actions"])
        self.assertNotIn("pin", pin_item["actions"])

        stale = manager.command(
            operator=self.core, context=context, signal_id="sig:mgmt-pin", action="unpin",
            view_token=by_id["sig:mgmt-pin"]["view_token"], operation_key="outdated",
        )
        self.assertEqual(stale.failure.code, "expression_view_stale")

        unpinned = manager.command(
            operator=self.core,
            context=context,
            signal_id="sig:mgmt-pin",
            action="unpin",
            view_token=pin_item["view_token"],
            operation_key="op:mgmt-unpin",
        ).unwrap()
        self.assertFalse(unpinned["pinned"])

        # Auto-evict sig:mgmt-evict and verify retired tab exposes auto_retired + retire_reason,
        # then restore clears the retire reason cleanly.
        with app.runtime.transaction() as conn:
            evicted = style_eviction.retire_lowest_utility(
                conn,
                app.runtime,
                context,
                owner_key,
                (scope_key,),
                needed=1,
                samples=app.expression_samples,
                at=at,
                operation_key="op:mgmt-auto-evict",
            )
        self.assertEqual(evicted, ["sig:mgmt-evict"])

        retired_items = manager.list(operator=self.core, context=context, state="retired").unwrap()["items"]
        evicted_item = {item["signal_id"]: item for item in retired_items}["sig:mgmt-evict"]
        self.assertTrue(evicted_item["auto_retired"])
        self.assertEqual(evicted_item["retire_reason"], "capacity_auto_evict")
        self.assertIn("restore", evicted_item["actions"])

        restored = manager.command(
            operator=self.core,
            context=context,
            signal_id="sig:mgmt-evict",
            action="restore",
            view_token=evicted_item["view_token"],
            operation_key="op:mgmt-restore",
        ).unwrap()
        self.assertEqual(restored["state"], "adopted")
        self.assertEqual(style_eviction.read_retire_reasons_many(app.runtime, ["sig:mgmt-evict"]), {})


if __name__ == "__main__":
    unittest.main()
