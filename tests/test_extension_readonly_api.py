"""Public read-only role context & proactive contact status extension facade."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import ast
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest

from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
from companion_v2.diagnostics.extension_readonly import (
    PROACTIVE_CONTACT_STATUS_SCHEMA,
    READONLY_CONTEXT_API_VERSION,
    ROLE_CONTEXT_SNAPSHOT_SCHEMA,
    read_proactive_contact_status,
    read_role_context_snapshot,
)
from companion_v2.execution.models import encode, stamp
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, RoleBinding
from companion_v2.role_work.state.continuity import apply_life_lease, record_self_utterance
from companion_v2.storage.runtime import StorageRuntime


NOW = datetime(2026, 12, 8, 4, 0, tzinfo=timezone.utc)


def _private_context(user_id: str = "10001", *, role_id: str = "role-alpha"):
    scope = ScopeRef(
        installation_id="inst-ext",
        platform="qq-main",
        kind=ScopeKind.PRIVATE,
        native_scope_id=user_id,
        bot_id="bot-1",
        account_id="99999",
        conversation_id=f"conv-{user_id}",
        session_id=user_id,
    )
    principal = AuthenticatedHostPrincipal(
        installation_id="inst-ext",
        host_id="host-1",
        platform="qq-main",
        native_account_id=user_id,
        bot_id="bot-1",
        account_id="99999",
    )
    subject = SubjectRef("inst-ext", SubjectKind.HUMAN, f"onebot-user:{user_id}")
    actor = NS(subject=subject, principal=principal)
    role = SubjectRef("inst-ext", SubjectKind.BOT, role_id)
    binding = RoleBinding(scope, role, 1)
    return NS(key=f"ctx:{scope.key}:{role_id}", scope=scope, actor=actor, role_binding=binding)


def _insert_contact(runtime: StorageRuntime, *, contact_id: str, origin_key: str,
                    record: dict, body: str = "secret private message body"):
    op_id = f"op-{contact_id}"
    with runtime.transaction() as conn:
        conn.execute(
            """INSERT INTO operations(
                   operation_id, owner, installation_id, platform, scope_kind, native_scope_id,
                   lineage_id, operation_revision, idempotency_key, parameter_hash,
                   state, commit_state, created_at, updated_at
               ) VALUES (?, 'proactive.contact', 'inst-ext', 'qq-main', 'private', '10001',
                         ?, 1, ?, 'hash-op', 'completed', 'committed', ?, ?)""",
            (op_id, f"lin-{contact_id}", f"idem-{contact_id}", stamp(NOW), stamp(NOW)),
        )
        conn.execute(
            """INSERT INTO proactive_contacts(contact_id, task_id, origin_key, record_json, body, payload_hash, operation_id, created_at)
               VALUES (?, ?, ?, ?, ?, 'hash-body', ?, ?)""",
            (contact_id, f"task-{contact_id}", origin_key, encode(record), body, op_id, stamp(NOW)),
        )


def _insert_delivery(runtime: StorageRuntime, *, delivery_id: str, contact_id: str,
                     origin_key: str, state: str, reason: str = "", delivered_at: str | None = None):
    with runtime.transaction() as conn:
        conn.execute(
            """INSERT INTO background_deliveries(
                   delivery_id, owner, origin_key, request_json, payload_hash, sender_json,
                   task_id, state, operation_id, dispatched_at, receipt_ref, platform_ref,
                   delivered_at, reason
               ) VALUES (?, 'proactive.contact', ?, ?, 'hash-d', '{}', ?, ?, NULL, NULL, NULL, NULL, ?, ?)""",
            (
                delivery_id,
                origin_key,
                encode({"source_ref": contact_id, "secret_payload": "do-not-expose"}),
                f"task-del-{delivery_id}",
                state,
                delivered_at,
                reason,
            ),
        )


class ProactiveContactStatusTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="ext-ro-contact-")
        self.addCleanup(self._tmp.cleanup)
        self.runtime = StorageRuntime.open(data_root=Path(self._tmp.name) / "v2", installation_id="inst-ext")
        self.addCleanup(self.runtime.close)
        self.origin_a = _private_context("10001").key
        self.origin_b = _private_context("20002").key

    def test_reports_pending_delivered_skipped_and_failed_without_body_leak(self):
        _insert_contact(self.runtime, contact_id="cid-pending", origin_key=self.origin_a, record={"decision": "send"})
        _insert_delivery(self.runtime, delivery_id="del-p", contact_id="cid-pending",
                         origin_key=self.origin_a, state="pending")
        pending = read_proactive_contact_status(self.runtime, origin_key=self.origin_a, contact_id="cid-pending")
        self.assertEqual(pending["schema"], PROACTIVE_CONTACT_STATUS_SCHEMA)
        self.assertEqual(pending["status"], "pending")
        self.assertFalse(pending["delivered"])
        self.assertNotIn("secret private message body", encode(pending))
        self.assertNotIn("do-not-expose", encode(pending))

        _insert_contact(self.runtime, contact_id="cid-ok", origin_key=self.origin_a,
                        record={"decision": "send", "judge": {"state": "resolved", "allowed": True, "decision": "send"}})
        _insert_delivery(self.runtime, delivery_id="del-ok", contact_id="cid-ok",
                         origin_key=self.origin_a, state="delivered", delivered_at="2026-12-08T04:01:00Z")
        delivered = read_proactive_contact_status(self.runtime, origin_key=self.origin_a, contact_id="cid-ok")
        self.assertEqual(delivered["status"], "delivered")
        self.assertTrue(delivered["delivered"])
        self.assertEqual(delivered["delivered_at"], "2026-12-08T04:01:00Z")
        self.assertEqual(delivered["judge_decision"], "send")

        _insert_contact(self.runtime, contact_id="cid-skip-judge", origin_key=self.origin_a,
                        record={"decision": "send", "judge": {"state": "resolved", "allowed": False,
                                                              "decision": "drop", "reason": "timing_off"}})
        skipped = read_proactive_contact_status(self.runtime, origin_key=self.origin_a, contact_id="cid-skip-judge")
        self.assertEqual(skipped["status"], "skipped")
        self.assertFalse(skipped["delivered"])
        self.assertEqual(skipped["reason"], "timing_off")
        self.assertEqual(skipped["judge_decision"], "drop")

        _insert_contact(self.runtime, contact_id="cid-fail", origin_key=self.origin_a, record={"decision": "send"})
        _insert_delivery(self.runtime, delivery_id="del-fail", contact_id="cid-fail",
                         origin_key=self.origin_a, state="failed", reason="platform_offline")
        failed = read_proactive_contact_status(self.runtime, origin_key=self.origin_a, contact_id="cid-fail")
        self.assertEqual(failed["status"], "failed")
        self.assertFalse(failed["delivered"])
        self.assertEqual(failed["reason"], "platform_offline")

    def test_enforces_strict_origin_isolation_against_cross_user_probing(self):
        _insert_contact(self.runtime, contact_id="cid-a-only", origin_key=self.origin_a, record={"decision": "send"})
        _insert_delivery(self.runtime, delivery_id="del-a", contact_id="cid-a-only",
                         origin_key=self.origin_a, state="delivered", delivered_at="2026-12-08T04:02:00Z")

        cross_probe = read_proactive_contact_status(self.runtime, origin_key=self.origin_b, contact_id="cid-a-only")
        self.assertEqual(cross_probe["status"], "not_found")
        self.assertFalse(cross_probe["delivered"])
        self.assertEqual(cross_probe["reason"], "contact_not_found")

        missing = read_proactive_contact_status(self.runtime, origin_key=self.origin_a, contact_id="cid-missing")
        self.assertEqual(missing["status"], "not_found")

        invalid = read_proactive_contact_status(self.runtime, origin_key=self.origin_a, contact_id="  ")
        self.assertEqual(invalid["status"], "not_found")
        self.assertEqual(invalid["reason"], "invalid_contact_id")

        no_rt = read_proactive_contact_status(None, origin_key=self.origin_a, contact_id="cid-a-only")
        self.assertEqual(no_rt["status"], "unavailable")


class RoleContextSnapshotTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="ext-ro-role-")
        self.addCleanup(self._tmp.cleanup)
        self.runtime = StorageRuntime.open(data_root=Path(self._tmp.name) / "v2", installation_id="inst-ext")
        self.addCleanup(self.runtime.close)
        self.context = _private_context("10001")

    def test_collects_bounded_role_state_policy_and_never_exposes_user_transcripts(self):
        apply_life_lease(self.runtime, self.context, {"activity": "听歌放松", "minutes": 20},
                         at=NOW - timedelta(minutes=5))
        record_self_utterance(self.runtime, self.context, "刚泡好一杯热茶", at=NOW - timedelta(minutes=3))

        prefs = NS(
            values={"quiet_timezone": "Asia/Shanghai", "quiet_enabled": True,
                    "quiet_start": "23:00", "quiet_end": "07:00"},
            reason=lambda purpose: "",
            master_disabled=lambda: False,
            automatic_reason=lambda: "",
            unanswered_paused=lambda count: count >= 3,
        )
        fake_app = NS(
            runtime=self.runtime,
            now=lambda: NOW,
            role_state=NS(
                settings=lambda ctx: ({"schedule_simulation_mode": "orchestrated", "calendar_enabled": True},),
                read=lambda ctx, at=None, injection=False: {
                    "state": "ready",
                    "revision": 4,
                    "updated_at": stamp(NOW - timedelta(minutes=10)),
                    "values": {
                        "energy": 78,
                        "mood": {"description": "轻松", "axes": {"valence": 0.65}},
                        "busy": "free",
                        "location": "客厅",
                    },
                    "sleep_execution": {"state": "awake", "timezone": "Asia/Shanghai", "awake_minutes": 180},
                },
                activity_context=lambda ctx: {
                    "items": [{"id": "act-1", "state": "active", "kind": "leisure", "description": "看书"}]
                },
            ),
            calendar=NS(
                occurrences=lambda ctx, start=None, end=None: {
                    "items": [
                        {"id": "cal-1", "kind": "role_plan", "state": "accepted", "title": "午休",
                         "start": "2026-12-08T05:00:00Z", "end": "2026-12-08T06:00:00Z",
                         "planning": {"interruptibility": "flexible"}},
                        {"id": "cal-2", "kind": "role_plan", "state": "cancelled", "title": "已取消"},
                    ]
                }
            ),
            proactive=NS(
                proactive_denied=lambda ctx, at=None: False,
                preferences=NS(read=lambda ctx, observed_at=None: prefs),
                budget=NS(delivery_usage=lambda ctx, p, at: {"session": {"used": 1, "limit": 5}}),
            ),
            background_history=NS(
                interaction=lambda ctx, at, action=None: {
                    "last_input_at": stamp(NOW - timedelta(minutes=25)),
                    "contacts_since_last_input": 1,
                },
                conversation=NS(
                    capture=lambda *a, **kw: (_ for _ in ()).throw(AssertionError("must not read user chat turns")),
                ),
            ),
        )

        snap = read_role_context_snapshot(fake_app, self.context, purpose="chat", now=NOW)
        self.assertEqual(snap["schema"], ROLE_CONTEXT_SNAPSHOT_SCHEMA)
        self.assertEqual(snap["timezone"], "Asia/Shanghai")
        self.assertEqual(snap["role_state"]["energy"], 78)
        self.assertEqual(snap["role_state"]["mood"], "轻松")
        self.assertEqual(snap["role_state"]["age_minutes"], 10)
        self.assertEqual(snap["sleep_execution"]["state"], "awake")
        self.assertEqual(snap["life_lease"]["activity"], "听歌放松")
        self.assertEqual([item["title"] for item in snap["calendar_items"]], ["午休"])
        self.assertEqual([item["id"] for item in snap["active_activities"]], ["act-1"])
        self.assertEqual(len(snap["recent_self_utterances"]), 1)
        self.assertEqual(snap["recent_self_utterances"][0]["text"], "刚泡好一杯热茶")
        other = read_role_context_snapshot(fake_app, _private_context("20002"), now=NOW)
        self.assertEqual(other["life_lease"]["elapsed_minutes"], 5)
        self.assertNotIn("activity", other["life_lease"])
        self.assertEqual(other["recent_self_utterances"], [])

        pstat = snap["proactive_status"]
        self.assertEqual(pstat["daily_used"], 1)
        self.assertEqual(pstat["daily_limit"], 5)
        self.assertEqual(pstat["minutes_since_last_user_msg"], 25)
        self.assertTrue(pstat["share_channel_available"])
        self.assertNotIn("recent_turns", pstat)

        # Quiet hours flips share_channel_available to False, even if caller passes unknown purpose.
        prefs.reason = lambda purpose: "proactive_quiet_hours" if purpose == "chat" else (_ for _ in ()).throw(
            ValueError("unknown_contact_purpose")
        )
        quiet_snap = read_role_context_snapshot(fake_app, self.context, purpose="unknown_purpose", now=NOW)
        self.assertEqual(quiet_snap["proactive_status"]["purpose"], "chat")
        self.assertTrue(quiet_snap["proactive_status"]["quiet_hours_active"])
        self.assertFalse(quiet_snap["proactive_status"]["share_channel_available"])

    def test_companion_v2_module_has_zero_host_or_sdk_imports(self):
        source_path = Path(__file__).resolve().parents[1] / "companion_v2" / "diagnostics" / "extension_readonly.py"
        tree = ast.parse(source_path.read_text(encoding="utf-8"))
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertNotIn("astrbot_host", imported)
        self.assertNotIn("astrbot", imported)


class UnifiedExtensionFacadeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="ext-ro-facade-")
        self.addCleanup(self._tmp.cleanup)
        self.runtime = StorageRuntime.open(data_root=Path(self._tmp.name) / "v2", installation_id="inst-ext")
        self.addCleanup(self.runtime.close)
        self.ctx_a = _private_context("10001")
        self.ctx_b = _private_context("20002")
        self.app = NS(runtime=self.runtime, now=lambda: NOW)

    def _facade(self, *, terminated: bool = False, targets: dict | None = None):
        api = object.__new__(UnifiedCompanionExtensionAPI)
        api.controller = NS(_terminated=terminated)
        mapping = targets if targets is not None else {
            "10001": (NS(), self.app, self.ctx_a),
            "20002": (NS(), self.app, self.ctx_b),
        }
        api.mobile_target_context = lambda uid: mapping.get(uid)
        return api

    async def test_version_and_identity_guards_on_public_facade(self):
        api = self._facade()
        self.assertEqual(api.readonly_context_api_version, READONLY_CONTEXT_API_VERSION)

        _insert_contact(self.runtime, contact_id="cid-1", origin_key=self.ctx_a.key, record={"decision": "send"})
        _insert_delivery(self.runtime, delivery_id="del-1", contact_id="cid-1",
                         origin_key=self.ctx_a.key, state="delivered", delivered_at="2026-12-08T04:05:00Z")

        ok = await api.get_proactive_contact_status("10001", "cid-1")
        self.assertEqual(ok["status"], "delivered")
        self.assertTrue(ok["delivered"])

        # Cross-user probe returns not_found.
        cross = await api.get_proactive_contact_status("20002", "cid-1")
        self.assertEqual(cross["status"], "not_found")

        # Valid user gets role context snapshot.
        snap = await api.get_role_context_snapshot("10001", now=NOW)
        self.assertIsNotNone(snap)
        self.assertEqual(snap["schema"], ROLE_CONTEXT_SNAPSHOT_SCHEMA)

        # Terminated host refuses cleanly.
        stopped = self._facade(terminated=True)
        self.assertIsNone(await stopped.get_role_context_snapshot("10001", now=NOW))
        stopped_status = await stopped.get_proactive_contact_status("10001", "cid-1")
        self.assertEqual(stopped_status["status"], "unavailable")
        self.assertEqual(stopped_status["reason"], "target_unavailable")

        # Group or mismatched identity target is refused cleanly.
        group_scope = ScopeRef(
            installation_id="inst-ext",
            platform="qq-main",
            kind=ScopeKind.GROUP,
            native_scope_id="g-1",
            bot_id="bot-1",
            account_id="99999",
            conversation_id="conv-g1",
            session_id="g-1",
        )
        bad_ctx = NS(key="ctx:group", scope=group_scope, actor=self.ctx_a.actor, role_binding=self.ctx_a.role_binding)
        bad_api = self._facade(targets={"10001": (NS(), self.app, bad_ctx)})
        self.assertIsNone(await bad_api.get_role_context_snapshot("10001", now=NOW))
        self.assertEqual((await bad_api.get_proactive_contact_status("10001", "cid-1"))["status"], "unavailable")


if __name__ == "__main__":
    unittest.main()
