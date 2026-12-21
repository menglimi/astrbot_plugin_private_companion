"""Old V1 group rules belong to their group, not to one conversation window.

The V1 group import wrote adopted rules under a synthetic group identity scope
(``conversation_id = session_id = group id``). A group therefore owns every
window of itself and that identity scope, while another group, another Bot
account or another role owns none of them.

Schema note: ``write_rule`` and ``write_rules`` insert directly into
``expression_style_runs`` (run_id, owner_key, scope_key, sample_json,
material_hash, summary, state, created_at, decided_at) and
``expression_style_signals`` (signal_id, run_id, owner_key, scope_key,
dimension, observation, proposal, applicability_json, confidence,
evidence_json, state, created_at, decided_at, decided_by, decision_key,
ordinal). Keep both column lists in step with
``companion_v2/storage/expression_style_schema.py``.
"""

import json
import unittest
from datetime import timedelta

from astrbot_host.management_identity import dashboard_operator
from companion_v2.conversation.scope_family import (
    group_identity_scope, same_stable_group_scope, scope_family_keys,
)
from companion_v2.conversation.style_context import MAX_POOL_SCAN
from companion_v2.execution.models import TaskContext, digest, encode, stamp
from companion_v2.expression import rule_details, style_rotation
from companion_v2.expression.configuration import read_settings
from companion_v2.expression.sharing import build_pack
from companion_v2.expression.style_evidence import sample_document, sample_snapshot
from companion_v2.expression.style_management import ExpressionStyleManagement
from companion_v2.expression.window_scope import rule_scope_counts, window_rotated
from companion_v2.foundation.refs import RoleOwnerRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from tests.group_host_support import GroupFixture
from tests.staging_bootstrap_support import wait_for_batch


PROPOSAL = "用群里说惯的短句收尾"
EVIDENCE = "就像平常在群里那样，一句话说完。"
GROUP_APPLICABILITY = {"channels": ["group"], "relationship_stages": ["any"],
                       "emotion_gates": ["any"], "intent": "any", "keywords": []}
LEGACY_SIGNAL = "legacy-expression-rule:group-family"
LEGACY_RUN = "legacy-expression:group-family"
SHARED_SIGNAL = "expression-share-signal:group-family"
SHARED_RUN = "expression-share-import:group-family"
DIALOGUE_SIGNAL = "expression-signal:group-dialogue"
DIALOGUE_RUN = "expression-run:group-dialogue"
REVOKED_SIGNAL = "expression-signal:approved-then-withdrawn"
REVOKED_RUN = "expression-run:approved-then-withdrawn"
RESTORE_SIGNAL = "expression-share-signal:restore-budget"
RESTORE_RUN = "expression-share-import:restore-budget"
DIALOGUE_FORM = {"kind": "style", "situation": "群里接话时", "pattern": "懂的都懂",
                 "avoid": "对方明确要求解释时不要敷衍"}


def legacy_window(at):
    """The window shape a V1 group import stored next to its rules."""
    handle = LEGACY_SIGNAL + ":evidence:0"
    return {"opened_at": at, "closed_at": at, "handles": [handle], "characters": len(EVIDENCE),
            "source_kind": "legacy_expression",
            "legacy": {"source_kind": "group", "source_id": "v1-group-source", "samples": [],
                       "evidence": {handle: EVIDENCE}, "rules": {}}}, [handle]


def shared_window(at):
    """An imported share pack: no original evidence, only the reusable form."""
    return {"opened_at": at, "closed_at": at, "handles": [], "characters": 0,
            "source_kind": "shared_pack"}, []


class GroupExpressionFamilyTests(GroupFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.sequence = 0

    async def turn(self, *, target="group-a", text="大家好"):
        self.sequence += 1
        event = self.group_event(target=target, identifier="family-" + str(self.sequence), text=text)
        result = await self.controller.receive_claimed(event)
        self.assertTrue(result.is_success, result.failure)
        batch = result.unwrap()
        await wait_for_batch(self.controller.session, batch)
        app = self.controller.session.application
        return TaskContext.restore(json.loads(app.messages.batch(batch)["context_json"]))

    @staticmethod
    def write_rule(app, *, scope, role, signal_id, run_id, window, evidence, state="adopted"):
        at = app.tasks.now().isoformat()
        owner = RoleOwnerRef(scope.installation_id, scope.bot_id, role.subject_id)
        with app.runtime.transaction() as connection:
            connection.execute("""INSERT INTO expression_style_runs
                (run_id, owner_key, scope_key, sample_json, material_hash, summary, state,
                 created_at, decided_at) VALUES (?, ?, ?, ?, ?, '旧版表达', 'decided', ?, ?)""",
                (run_id, digest(owner), digest(scope), encode(window), digest([run_id, signal_id]),
                 at, at))
            connection.execute("""INSERT INTO expression_style_signals
                (signal_id, run_id, owner_key, scope_key, dimension, observation, proposal,
                 applicability_json, confidence, evidence_json, state, created_at, decided_at,
                 decided_by, decision_key, ordinal)
                VALUES (?, ?, ?, ?, 'diction', '旧版群规则', ?, ?, 1.0, ?, ?, ?, ?,
                        'legacy_migration', ?, 0)""",
                (signal_id, run_id, digest(owner), digest(scope), PROPOSAL,
                 encode(GROUP_APPLICABILITY), encode(evidence), state, at, at, "legacy:" + signal_id))

    @staticmethod
    def write_rules(app, *, scope, role, prefix, count, window, evidence, state="adopted"):
        """Adopted backlog of one scope, inserted in a single transaction."""
        at = app.tasks.now().isoformat()
        owner = RoleOwnerRef(scope.installation_id, scope.bot_id, role.subject_id)
        scope_key = digest(scope)
        runs, signals = [], []
        for index in range(count):
            run_id = f"{prefix}:run:{index:04d}"
            signal_id = f"{prefix}:{index:04d}"
            runs.append((run_id, digest(owner), scope_key, encode(window),
                         digest([run_id, signal_id]), at, at))
            signals.append((signal_id, run_id, digest(owner), scope_key, PROPOSAL,
                            encode(GROUP_APPLICABILITY), encode(evidence), state, at, at,
                            "legacy:" + signal_id))
        with app.runtime.transaction() as connection:
            connection.executemany("""INSERT INTO expression_style_runs
                (run_id, owner_key, scope_key, sample_json, material_hash, summary, state,
                 created_at, decided_at) VALUES (?, ?, ?, ?, ?, '旧版表达', 'decided', ?, ?)""", runs)
            connection.executemany("""INSERT INTO expression_style_signals
                (signal_id, run_id, owner_key, scope_key, dimension, observation, proposal,
                 applicability_json, confidence, evidence_json, state, created_at, decided_at,
                 decided_by, decision_key, ordinal)
                VALUES (?, ?, ?, ?, 'diction', '旧版群规则', ?, ?, 1.0, ?, ?, ?, ?,
                        'legacy_migration', ?, 0)""", signals)

    @staticmethod
    def operator(app):
        return dashboard_operator(app.runtime, "tester", at=app.tasks.now())

    def dialogue_window(self, app, context):
        """A conversation-input window whose samples this exact group window holds."""
        at = app.tasks.now()
        policy = app.expression_style._policy(context, at)
        samples = app.expression_samples.collect(
            context, at, sample_limit=policy.sample_limit, sample_chars=policy.sample_chars,
            source_kind="conversation_input", review_enabled=policy.sample_review_enabled)
        handles = [item.handle for item in samples.samples[:2]]
        self.assertTrue(handles, "the group turn produced no reviewable samples")
        return {**sample_document(samples), "context_key": context.key}, handles

    def adopt(self, app, context, signal_id):
        manager = ExpressionStyleManagement(app)
        page = manager.list(operator=self.operator(app), context=context, state="pending")
        self.assertTrue(page.is_success, page.failure)
        item = next(item for item in page.unwrap()["items"] if item["signal_id"] == signal_id)
        done = manager.command(operator=self.operator(app), context=context, signal_id=signal_id,
                               action="adopt", view_token=item["view_token"],
                               operation_key="adopt-" + signal_id)
        self.assertTrue(done.is_success, done.failure)
        return done.unwrap()

    @staticmethod
    def reject_samples(app, context, handles):
        """Withdraw the approval that admitted these samples (the operator's reject)."""
        reviews, at = app.expression_samples.reviews, stamp(app.tasks.now())
        for handle in handles:
            value = reviews.read(context, handle) or {
                "handle": handle, "content_hash": digest(handle), "state": "pending",
                "revision": 1, "seen_at": at, "decided_at": None, "decided_by": None,
                "decision_key": None}
            reviews.write(context, {**value, "state": "rejected", "revision": value["revision"] + 1,
                                    "decided_at": at, "decided_by": "tester",
                                    "decision_key": "reject:" + handle})

    async def test_a_rotated_group_dialogue_rule_continues_injecting_and_counting(self):
        await self.start_host()
        first = await self.turn()
        app = self.controller.session.application
        window, handles = self.dialogue_window(app, first)
        self.write_rule(app, scope=first.scope, role=first.role_binding.role,
                        signal_id=DIALOGUE_SIGNAL, run_id=DIALOGUE_RUN, window=window,
                        evidence=handles, state="pending")
        rule_details.write(app.runtime, DIALOGUE_SIGNAL, DIALOGUE_FORM, at=app.tasks.now(),
                           actor="learning_model", operation_key=DIALOGUE_RUN)
        self.adopt(app, first, DIALOGUE_SIGNAL)

        manager = ExpressionStyleManagement(app)
        before = manager.list(operator=self.operator(app), context=first, state="adopted")
        self.assertTrue(before.is_success, before.failure)
        before_item = before.unwrap()["items"][0]
        self.assertIsNone(before_item["unavailable_reason"])
        self.assertEqual(before.unwrap()["capacity"]["active"], 1,
                         "a dialogue rule counts while its own window is current")
        before_capture = app.expression_style_context.capture(first, app.tasks.now())
        self.assertEqual([item["signal_id"] for item in before_capture["references"]],
                         [DIALOGUE_SIGNAL])

        # AstrBot rotates the group session's conversation id (e.g. via /new).
        self.native.conversations["qq-main:GroupMessage:300"] = "conversation-rotated"
        second = await self.turn()
        self.assertNotEqual(digest(first.scope), digest(second.scope))
        self.assertTrue(same_stable_group_scope(
            first.scope, second.scope,
            left_role=first.role_binding.role, right_role=second.role_binding.role,
        ))

        after = manager.list(operator=self.operator(app), context=second, state="adopted")
        self.assertTrue(after.is_success, after.failure)
        data = after.unwrap()
        self.assertEqual([item["signal_id"] for item in data["items"]], [DIALOGUE_SIGNAL],
                         "the review page keeps the pre-/new group rule visible")
        self.assertIsNone(data["items"][0]["unavailable_reason"],
                          "same-group /new rotation must not mark the rule rotated or unreadable")
        self.assertEqual(data["items"][0]["expression"], DIALOGUE_FORM)
        self.assertTrue(data["items"][0]["evidence"],
                        "durable group evidence remains readable across /new")
        self.assertEqual(data["items"][0]["actions"], ["retire", "pin"])
        self.assertTrue(data["items"][0]["can_revise"])
        self.assertIs(data["items"][0]["injectable"], True,
                      "adopted dialogue rule remains injectable after /new")
        self.assertEqual(data["counts"].get("adopted"), 1)
        self.assertEqual(data["rotated_rules"], 0)
        self.assertEqual(data["capacity"]["active"], 1)
        self.assertEqual(app.expression_style._active_signal_count(second), 1)
        self.assertEqual(app.expression_style.status(second)["active"], 1)

        at = app.tasks.now()
        after_capture = app.expression_style_context.capture(second, at)
        self.assertEqual([item["signal_id"] for item in after_capture["references"]],
                         [DIALOGUE_SIGNAL])
        materials = [item for item in app.expression_style_context.contributions(
            after_capture, second, at, batch_id="post-new-batch")
            if item.purpose == "expression_style_rule"]
        self.assertEqual(len(materials), 1)
        payload = json.loads(materials[0].payload)
        self.assertEqual(payload["signal_id"], DIALOGUE_SIGNAL)
        self.assertEqual(payload["basis"], "adopted_dialogue_expression")

    async def test_pending_group_dialogue_rules_remain_readable_and_adoptable_after_new(self):
        """Both legacy (no inline snapshot) and snapshot-backed pending rules survive /new."""
        await self.start_host()
        first = await self.turn(text="大家好呀，今天也要元气满满")
        app = self.controller.session.application
        at = app.tasks.now()
        policy = app.expression_style._policy(first, at)
        samples = app.expression_samples.collect(
            first, at, sample_limit=policy.sample_limit, sample_chars=policy.sample_chars,
            source_kind="conversation_input", review_enabled=policy.sample_review_enabled)
        handles = [item.handle for item in samples.samples[:1]]
        self.assertTrue(handles)

        no_snap_window = {**sample_document(samples), "context_key": first.key}
        snap_window = {**no_snap_window, "texts": sample_snapshot(samples, handles)}
        no_snap_id = "expression-signal:pending-no-snap"
        snap_id = "expression-signal:pending-with-snap"
        revoked_id = "expression-signal:pending-revoked-before-new"

        self.write_rule(app, scope=first.scope, role=first.role_binding.role,
                        signal_id=no_snap_id, run_id="expression-run:pending-no-snap",
                        window=no_snap_window, evidence=handles, state="pending")
        self.write_rule(app, scope=first.scope, role=first.role_binding.role,
                        signal_id=snap_id, run_id="expression-run:pending-with-snap",
                        window=snap_window, evidence=handles, state="pending")
        rule_details.write(app.runtime, no_snap_id, DIALOGUE_FORM, at=at,
                           actor="learning_model", operation_key="op-no-snap")
        rule_details.write(app.runtime, snap_id, {**DIALOGUE_FORM, "pattern": "先冲为敬"},
                           at=at, actor="learning_model", operation_key="op-snap")

        # Rotate the group's conversation_id via /new.
        self.native.conversations["qq-main:GroupMessage:300"] = "conversation-after-new"
        second = await self.turn(text="开个新窗口继续聊")
        self.assertNotEqual(digest(first.scope), digest(second.scope))

        manager = ExpressionStyleManagement(app)
        pending_page = manager.list(operator=self.operator(app), context=second, state="pending")
        self.assertTrue(pending_page.is_success, pending_page.failure)
        by_id = {item["signal_id"]: item for item in pending_page.unwrap()["items"]}
        self.assertEqual(set(by_id), {no_snap_id, snap_id})
        for signal_id in (no_snap_id, snap_id):
            item = by_id[signal_id]
            self.assertIsNone(item["unavailable_reason"], f"{signal_id} must stay readable after /new")
            self.assertEqual(item["actions"], ["adopt", "reject"])
            self.assertTrue(item["evidence"], f"{signal_id} must expose original evidence after /new")
            self.assertIs(item["injectable"], True)

        # Adopt both pending rules directly from the post-/new window.
        for signal_id in (no_snap_id, snap_id):
            adopted = self.adopt(app, second, signal_id)
            self.assertEqual(adopted["state"], "adopted")

        # Verify both newly adopted rules actually inject into post-/new replies.
        now = app.tasks.now()
        capture = app.expression_style_context.capture(second, now)
        self.assertEqual(sorted(item["signal_id"] for item in capture["references"]),
                         sorted([no_snap_id, snap_id]))
        injected = [json.loads(item.payload)["signal_id"] for item in
                    app.expression_style_context.contributions(capture, second, now, batch_id="adopt-post-new")
                    if item.purpose == "expression_style_rule"]
        self.assertEqual(sorted(injected), sorted([no_snap_id, snap_id]))

        # Revocation safety: rejecting the sample in the pre-/new window still revokes
        # rules after /new (both live-evidence and snapshot-backed).
        self.write_rule(app, scope=first.scope, role=first.role_binding.role,
                        signal_id=revoked_id, run_id="expression-run:pending-revoked-before-new",
                        window=snap_window, evidence=handles, state="pending")
        self.reject_samples(app, first, handles)

        after_revoke = manager.list(operator=self.operator(app), context=second, state="pending").unwrap()
        revoked_item = next(item for item in after_revoke["items"] if item["signal_id"] == revoked_id)
        self.assertEqual(revoked_item["unavailable_reason"], "expression_rule_review_revoked")
        self.assertEqual(revoked_item["actions"], ["reject"])
        self.assertIs(revoked_item["injectable"], False)
        self.assertEqual(app.expression_style_context.capture(second, app.tasks.now())["references"], [],
                         "withdrawn pre-/new sample approval must stop injecting across /new")

    async def test_same_stable_group_scope_isolation_and_window_rotated_helper(self):
        base = ScopeRef("inst-a", "qq-main", ScopeKind.GROUP, "300", "bot-a", "100", "conv-1", "300")
        rotated = ScopeRef("inst-a", "qq-main", ScopeKind.GROUP, "300", "bot-a", "100", "conv-2", "300")
        other_group = ScopeRef("inst-a", "qq-main", ScopeKind.GROUP, "301", "bot-a", "100", "conv-1", "301")
        other_bot = ScopeRef("inst-a", "qq-main", ScopeKind.GROUP, "300", "bot-b", "100", "conv-1", "300")
        other_platform = ScopeRef("inst-a", "qq-second", ScopeKind.GROUP, "300", "bot-a", "100", "conv-1", "300")
        isolated_member = ScopeRef("inst-a", "qq-main", ScopeKind.GROUP, "300", "bot-a", "100", "conv-1", "200_300")
        private = ScopeRef("inst-a", "qq-main", ScopeKind.PRIVATE, "200", "bot-a", "100", "conv-1", "200")
        role_a = SubjectRef("inst-a", SubjectKind.BOT, "role-a")
        role_b = SubjectRef("inst-a", SubjectKind.BOT, "role-b")

        self.assertTrue(same_stable_group_scope(base, rotated, left_role=role_a, right_role=role_a))
        self.assertFalse(same_stable_group_scope(base, rotated, left_role=role_a, right_role=role_b))
        for foreign in (other_group, other_bot, other_platform, isolated_member, private):
            with self.subTest(foreign=foreign):
                self.assertFalse(same_stable_group_scope(base, foreign, left_role=role_a, right_role=role_a))

        await self.start_host()
        shared_first = await self.turn(target="group-a", text="群里的共享消息")
        app = self.controller.session.application
        window, handles = self.dialogue_window(app, shared_first)
        self.write_rule(app, scope=shared_first.scope, role=shared_first.role_binding.role,
                        signal_id=DIALOGUE_SIGNAL, run_id=DIALOGUE_RUN, window=window,
                        evidence=handles, state="adopted")

        # Rotate shared group -> NOT rotated.
        self.native.conversations["qq-main:GroupMessage:300"] = "conversation-rotated"
        shared_second = await self.turn(target="group-a", text="轮换后的共享消息")
        family = scope_family_keys(app.runtime, shared_second)
        self.assertFalse(window_rotated(shared_second, digest(shared_first.scope),
                                        "conversation_input", family_keys=family))
        self.assertFalse(window_rotated(shared_second, digest(shared_first.scope),
                                        "conversation_input", source_scope=shared_first.scope))

        # Foreign group scope key -> STILL marked rotated and isolated.
        other_ctx = await self.turn(target="group-b", text="另一个群")
        other_family = scope_family_keys(app.runtime, other_ctx)
        self.assertTrue(window_rotated(other_ctx, digest(shared_first.scope),
                                       "conversation_input", family_keys=other_family))
        self.assertTrue(window_rotated(other_ctx, digest(shared_first.scope),
                                       "conversation_input", source_scope=shared_first.scope))

        # Per-member isolated group session must NOT inherit shared group dialogue rules.
        self.sequence += 1
        isolated_event = self.group_event(target="group-a", identifier="isolated-1",
                                          sender="200", unique=True, text="隔离会话消息")
        isolated_batch = (await self.controller.receive_claimed(isolated_event)).unwrap()
        await wait_for_batch(self.controller.session, isolated_batch)
        isolated_ctx = TaskContext.restore(json.loads(app.messages.batch(isolated_batch)["context_json"]))
        self.assertNotEqual(isolated_ctx.scope.session_id, shared_first.scope.session_id)
        self.assertFalse(same_stable_group_scope(shared_first.scope, isolated_ctx.scope))
        self.assertEqual(app.expression_style_context.capture(isolated_ctx, app.tasks.now())["references"], [])

    async def test_damaged_evidence_keeps_the_unreadable_reason(self):
        """Rotation is a separate reason; genuinely damaged evidence is not.

        A window that moved on is a normal lifecycle event, while an unreadable
        stored sample is a data failure. Both keep the rule listable, but only
        the latter may say the original evidence is unreadable.
        """
        await self.start_host()
        first = await self.turn()
        app = self.controller.session.application
        window, handles = self.dialogue_window(app, first)
        self.write_rule(app, scope=first.scope, role=first.role_binding.role,
                        signal_id="expression-signal:damaged", run_id="expression-run:damaged",
                        window=window, evidence=handles)
        with app.runtime.transaction() as connection:
            connection.execute("UPDATE expression_style_runs SET sample_json = '{' WHERE run_id = ?",
                               ("expression-run:damaged",))

        self.native.conversations["qq-main:GroupMessage:300"] = "conversation-rotated"
        second = await self.turn()
        self.assertNotEqual(digest(first.scope), digest(second.scope))

        page = ExpressionStyleManagement(app).list(operator=self.operator(app), context=second,
                                                  state="adopted")
        self.assertTrue(page.is_success, page.failure)
        data = page.unwrap()
        item = next(item for item in data["items"] if item["signal_id"] == "expression-signal:damaged")
        self.assertEqual(item["unavailable_reason"], "expression_sample_changed",
                         "damaged stored evidence stays an unreadable-evidence failure")
        self.assertIsNone(item["expression"], "unreadable evidence keeps withholding the rule body")
        self.assertEqual(item["actions"], ["retire"])
        self.assertIs(item["injectable"], False)

    async def test_a_withdrawn_sample_approval_stops_the_rule_counting_or_injecting(self):
        """A rejected sample retires the rule's influence, so it stops counting.

        Reply injection already drops a ``conversation_input`` rule whose sample
        approval was revoked (``reviews.allows_handles``). The capacity, the
        state tabs and the learning budget have to read the same set, otherwise
        the page promises an enabled rule that can never be used.
        """
        await self.start_host()
        first = await self.turn()
        app = self.controller.session.application
        window, handles = self.dialogue_window(app, first)
        self.write_rule(app, scope=first.scope, role=first.role_binding.role,
                        signal_id=REVOKED_SIGNAL, run_id=REVOKED_RUN, window=window,
                        evidence=handles, state="pending")
        rule_details.write(app.runtime, REVOKED_SIGNAL, DIALOGUE_FORM, at=app.tasks.now(),
                           actor="learning_model", operation_key=REVOKED_RUN)
        self.adopt(app, first, REVOKED_SIGNAL)
        manager = ExpressionStyleManagement(app)

        before = manager.list(operator=self.operator(app), context=first, state="adopted").unwrap()
        self.assertEqual(before["capacity"]["active"], 1)
        self.assertIs(before["items"][0]["injectable"], True)
        self.assertEqual([item["signal_id"] for item in
                          app.expression_style_context.capture(first, app.tasks.now())["references"]],
                         [REVOKED_SIGNAL], "the approved rule is injected while its approval holds")

        self.reject_samples(app, first, handles)

        after = manager.list(operator=self.operator(app), context=first, state="adopted").unwrap()
        item = after["items"][0]
        self.assertEqual([entry["signal_id"] for entry in after["items"]], [REVOKED_SIGNAL],
                         "the review page still lists the rule it must let the operator retire")
        self.assertEqual(item["unavailable_reason"], "expression_rule_review_revoked",
                         "a withdrawn approval is its own reason, not a rotated window")
        self.assertIs(item["injectable"], False)
        self.assertEqual(item["expression"], DIALOGUE_FORM,
                         "the reviewed rule stays visible: only its approval was withdrawn")
        self.assertEqual(item["actions"], ["retire"])
        self.assertEqual(after["counts"].get("adopted"), 0,
                         "the enabled tab counts only rules injection can really use")
        self.assertEqual(after["rotated_rules"], 0, "the window itself did not move")
        self.assertEqual(after["capacity"]["active"], 0,
                         "a rule injection dropped must free its capacity slot")
        self.assertEqual(app.expression_style._active_signal_count(first), 0,
                         "the learning budget must not count a rule that can never inject")
        self.assertEqual(app.expression_style.status(first)["active"], 0)
        self.assertEqual(app.expression_style_context.capture(first, app.tasks.now())["references"], [],
                         "injection already dropped the rule; the count now agrees")

    async def test_capacity_equals_the_rules_reply_injection_really_uses(self):
        """Mixed family: one shared, one pre-/new dialogue rule, one with a withdrawn approval.

        The capacity is pinned to the injected set itself rather than to a
        hand-counted number, so any future precondition the two sides disagree
        on turns this test red.
        """
        await self.start_host()
        first = await self.turn()
        app = self.controller.session.application
        # A self-contained rule follows the group through the rotation.
        window, handles = shared_window(app.tasks.now().isoformat())
        self.write_rule(app, scope=first.scope, role=first.role_binding.role,
                        signal_id=SHARED_SIGNAL, run_id=SHARED_RUN, window=window, evidence=handles)
        # A dialogue rule also follows the same stable group across /new rotations.
        window, handles = self.dialogue_window(app, first)
        self.write_rule(app, scope=first.scope, role=first.role_binding.role,
                        signal_id=DIALOGUE_SIGNAL, run_id=DIALOGUE_RUN, window=window,
                        evidence=handles)

        self.native.conversations["qq-main:GroupMessage:300"] = "conversation-rotated"
        second = await self.turn()
        self.assertNotEqual(digest(first.scope), digest(second.scope))

        # A rule of the new window whose samples were withdrawn after approval.
        window, handles = self.dialogue_window(app, second)
        self.write_rule(app, scope=second.scope, role=second.role_binding.role,
                        signal_id=REVOKED_SIGNAL, run_id=REVOKED_RUN, window=window,
                        evidence=handles)
        self.reject_samples(app, second, handles)

        manager = ExpressionStyleManagement(app)
        page = manager.list(operator=self.operator(app), context=second, state="adopted").unwrap()
        injected = [item["signal_id"] for item in
                    app.expression_style_context.capture(second, app.tasks.now())["references"]]
        self.assertEqual(sorted(injected), sorted([SHARED_SIGNAL, DIALOGUE_SIGNAL]),
                         "both shared and same-group pre-/new dialogue rules keep injecting")
        self.assertEqual(page["capacity"]["active"], len(injected),
                         "capacity is exactly the injected set, not a guess")
        self.assertEqual(page["capacity"]["active"], 2)
        self.assertEqual(sorted(item["signal_id"] for item in page["items"] if item["injectable"]),
                         sorted(injected), "the item-level answer matches the injected set")
        reasons = {item["signal_id"]: item["unavailable_reason"] for item in page["items"]}
        self.assertEqual(reasons, {SHARED_SIGNAL: None,
                                   DIALOGUE_SIGNAL: None,
                                   REVOKED_SIGNAL: "expression_rule_review_revoked"},
                         "each rule reports its true usability status")
        self.assertEqual(page["counts"].get("adopted"), 2)
        self.assertEqual(page["counts"].get("pending", 0) + page["counts"].get("adopted", 0),
                         page["capacity"]["active"],
                         "the state tabs count the same injectable set as the capacity")
        self.assertEqual(page["rotated_rules"], 0)
        self.assertEqual(app.expression_style._active_signal_count(second), len(injected))
        self.assertEqual(app.expression_style.status(second)["active"], len(injected))

        # The import budget is the same number, so an import cannot oversell.
        pack = build_pack([{"dimension": "diction", "observation": "轮换后更短地接话",
                            "proposal": "先接住再补一句"}], title="可注入容量")
        preview = manager.preview_import(operator=self.operator(app), context=second,
                                         raw_pack=pack).unwrap()
        self.assertEqual(preview["capacity"], page["capacity"])

    async def test_the_injectable_set_is_not_just_the_window(self):
        """Reverse control: the window alone still counts the withdrawn rule.

        The same rows are counted twice, once with only the stored window (the
        old judgement) and once with the source catalogue reply injection uses.
        A predicate that fell back to the window alone would report one active
        rule here while injection uses none.
        """
        await self.start_host()
        first = await self.turn()
        app = self.controller.session.application
        window, handles = self.dialogue_window(app, first)
        self.write_rule(app, scope=first.scope, role=first.role_binding.role,
                        signal_id=REVOKED_SIGNAL, run_id=REVOKED_RUN, window=window,
                        evidence=handles)
        self.reject_samples(app, first, handles)

        owner = RoleOwnerRef(first.scope.installation_id, first.scope.bot_id,
                             first.role_binding.role.subject_id)
        keys = scope_family_keys(app.runtime, first)
        window_only, rotated = rule_scope_counts(app.runtime, first, digest(owner), keys)
        injectable, injectable_rotated = rule_scope_counts(
            app.runtime, first, digest(owner), keys, samples=app.expression_samples,
            at=app.tasks.now())
        self.assertEqual((sum(window_only.values()), rotated), (1, 0),
                         "a window-only judgement still holds this rule")
        self.assertEqual((sum(injectable.values()), injectable_rotated), (0, 0),
                         "the approval check injection already applies must decide the count")

    async def test_unreadable_evidence_keeps_the_body_but_damage_does_not(self):
        """Two different failures: the archive is gone, or the record is broken.

        Injection is decided by the window and the approval, not by the archived
        text, so a rule whose cited messages are gone still holds its slot and
        keeps its reviewed form. A damaged run record hides the body instead:
        nothing verifiable is left to show.
        """
        await self.start_host()
        first = await self.turn()
        app = self.controller.session.application
        window, _ = self.dialogue_window(app, first)
        missing = "input:" + "0" * 64
        self.write_rule(app, scope=first.scope, role=first.role_binding.role,
                        signal_id=DIALOGUE_SIGNAL, run_id=DIALOGUE_RUN,
                        window={**window, "handles": [missing]}, evidence=[missing])

        page = ExpressionStyleManagement(app).list(operator=self.operator(app), context=first,
                                                   state="adopted")
        self.assertTrue(page.is_success, page.failure)
        data = page.unwrap()
        item = data["items"][0]
        self.assertEqual(item["unavailable_reason"], "expression_sample_changed")
        self.assertEqual(item["evidence"], [], "the cited text cannot be shown")
        self.assertIs(item["injectable"], True,
                      "a missing archive does not change what this window can inject")
        self.assertEqual(item["observation"], "旧版群规则",
                         "unreadable evidence keeps the reviewed body")
        self.assertEqual(data["capacity"]["active"], 1)
        self.assertEqual(data["counts"].get("adopted"), 1)

    async def test_a_rotated_group_dialogue_backlog_holds_its_family_budget_while_revoked_frees_it(self):
        await self.start_host()
        first = await self.turn()
        app = self.controller.session.application
        service = app.expression_style
        limit = service._policy(first, app.tasks.now()).active_signal_limit
        window, handles = self.dialogue_window(app, first)
        self.write_rules(app, scope=first.scope, role=first.role_binding.role,
                         prefix="rotated-dialogue", count=limit, window=window, evidence=handles)

        self.native.conversations["qq-main:GroupMessage:300"] = "conversation-rotated"
        second = await self.turn()
        self.assertNotEqual(digest(first.scope), digest(second.scope))

        # Active pre-/new group dialogue rules still inject after /new, so they
        # continue counting toward the family budget.
        self.assertEqual(service._active_signal_count(second), limit)
        self.assertEqual(service.status(second)["active"], limit)
        service.next_checks.clear()
        self.assertFalse(service._scan(second, "", app.tasks.now()))
        self.assertEqual(service.results.get(service._work_key(second), {}).get("state"),
                         "capacity_reached")

        # Once their sample approval is withdrawn, they stop injecting and free
        # the budget immediately so restoring a usable rule succeeds.
        self.reject_samples(app, first, handles)
        self.assertEqual(service._active_signal_count(second), 0)
        self.assertEqual(service.status(second)["active"], 0)

        window, handles = shared_window(app.tasks.now().isoformat())
        self.write_rule(app, scope=second.scope, role=second.role_binding.role,
                        signal_id=RESTORE_SIGNAL, run_id=RESTORE_RUN, window=window,
                        evidence=handles, state="retired")
        manager = ExpressionStyleManagement(app)
        retired = manager.list(operator=self.operator(app), context=second, state="retired")
        self.assertTrue(retired.is_success, retired.failure)
        item = next(item for item in retired.unwrap()["items"] if item["signal_id"] == RESTORE_SIGNAL)
        restored = manager.command(operator=self.operator(app), context=second,
                                   signal_id=RESTORE_SIGNAL, action="restore",
                                   view_token=item["view_token"],
                                   operation_key="restore-rotated-budget")
        self.assertTrue(restored.is_success, restored.failure)
        self.assertEqual(restored.unwrap()["state"], "adopted")

    async def test_import_capacity_counts_rotated_group_dialogue_rule(self):
        """A pre-/new group dialogue rule still injects, so it holds its import budget slot."""
        await self.start_host()
        first = await self.turn()
        app = self.controller.session.application
        window, handles = self.dialogue_window(app, first)
        self.write_rule(app, scope=first.scope, role=first.role_binding.role,
                        signal_id=DIALOGUE_SIGNAL, run_id=DIALOGUE_RUN, window=window,
                        evidence=handles)

        self.native.conversations["qq-main:GroupMessage:300"] = "conversation-rotated"
        second = await self.turn()
        self.assertNotEqual(digest(first.scope), digest(second.scope))
        limit = read_settings(app.runtime, second).active_signal_limit
        pack = build_pack([{"dimension": "diction", "observation": "全新的一条导入观察",
                            "proposal": "自然收尾的新导入建议"}], title="导入容量")
        manager = ExpressionStyleManagement(app)

        preview = manager.preview_import(operator=self.operator(app), context=second,
                                         raw_pack=pack).unwrap()
        self.assertEqual(preview["capacity"], {"active": 1, "limit": limit},
                         "the surviving pre-/new dialogue rule occupies one active slot")
        self.assertEqual((preview["importable_rule_count"], preview["duplicate_rule_count"],
                          preview["capacity_blocked_count"]), (1, 0, 0))

        imported = manager.import_pack(operator=self.operator(app), context=second, raw_pack=pack,
            preview_token=preview["preview_token"],
            operation_key="import-rotated-dialogue-capacity").unwrap()
        self.assertEqual((imported["imported_count"], imported["capacity"]),
                         (1, {"active": 2, "limit": limit}))

    async def test_import_capacity_counts_usable_family_rules_and_replays_them(self):
        """The import budget is the family's injectable set across /new rotations."""
        await self.start_host()
        first = await self.turn()
        app = self.controller.session.application
        window, handles = shared_window(app.tasks.now().isoformat())
        self.write_rule(app, scope=first.scope, role=first.role_binding.role,
                        signal_id=SHARED_SIGNAL, run_id=SHARED_RUN, window=window,
                        evidence=handles)
        window, handles = self.dialogue_window(app, first)
        self.write_rule(app, scope=first.scope, role=first.role_binding.role,
                        signal_id=DIALOGUE_SIGNAL, run_id=DIALOGUE_RUN, window=window,
                        evidence=handles)

        self.native.conversations["qq-main:GroupMessage:300"] = "conversation-rotated"
        second = await self.turn()
        self.assertNotEqual(digest(first.scope), digest(second.scope))
        limit = read_settings(app.runtime, second).active_signal_limit
        pack = build_pack([{"dimension": "diction", "observation": "轮换后更短地接话",
                            "proposal": "先接住再补一句"}], title="家族导入容量")
        manager = ExpressionStyleManagement(app)

        preview = manager.preview_import(operator=self.operator(app), context=second,
                                         raw_pack=pack).unwrap()
        self.assertEqual(preview["capacity"], {"active": 2, "limit": limit},
                         "both share-pack and dialogue rules from the earlier window still inject")
        self.assertEqual(preview["importable_rule_count"], 1)

        imported = manager.import_pack(operator=self.operator(app), context=second, raw_pack=pack,
            preview_token=preview["preview_token"],
            operation_key="import-family-injectable-capacity").unwrap()
        self.assertEqual((imported["imported_count"], imported["capacity"]),
                         (1, {"active": 3, "limit": limit}))

        replayed = manager.import_pack(operator=self.operator(app), context=second, raw_pack=pack,
            preview_token="stale-but-the-same-operation-replays",
            operation_key="import-family-injectable-capacity").unwrap()
        self.assertTrue(replayed["replayed"])
        self.assertEqual(replayed["capacity"], {"active": 3, "limit": limit},
                         "replay reports the same family + injectable capacity")

    async def test_a_legacy_group_rule_is_listed_injected_and_counted(self):
        await self.start_host()
        context = await self.turn()
        app = self.controller.session.application
        legacy = group_identity_scope(context.scope)
        self.assertIsNotNone(legacy)
        self.assertNotEqual(digest(legacy), digest(context.scope))
        window, handles = legacy_window(app.tasks.now().isoformat())
        self.write_rule(app, scope=legacy, role=context.role_binding.role,
                        signal_id=LEGACY_SIGNAL, run_id=LEGACY_RUN, window=window, evidence=handles)

        page = ExpressionStyleManagement(app).list(
            operator=self.operator(app), context=context, state="adopted")
        self.assertTrue(page.is_success, page.failure)
        items = page.unwrap()["items"]
        self.assertEqual([item["signal_id"] for item in items], [LEGACY_SIGNAL])
        self.assertIsNone(items[0]["unavailable_reason"])
        self.assertEqual(items[0]["source_kind"], "legacy_expression")
        self.assertEqual(items[0]["injections"], 0)
        self.assertEqual(items[0]["actions"], ["retire", "pin"])

        at = app.tasks.now()
        style = app.expression_style_context
        snapshot = style.capture(context, at)
        self.assertEqual(snapshot["state"], "ready", snapshot)
        self.assertEqual([item["signal_id"] for item in snapshot["references"]], [LEGACY_SIGNAL])
        staged_ids = []
        materials = [item for item in style.contributions(snapshot, context, at, on_injection=staged_ids.extend)
                     if item.purpose == "expression_style_rule"]
        style.stage_injection(context, batch_id="family-batch", signal_ids=staged_ids, at=at)
        self.assertEqual(len(materials), 1)
        self.assertEqual(json.loads(materials[0].payload)["signal_id"], LEGACY_SIGNAL)
        self.assertEqual(json.loads(materials[0].payload)["basis"], "adopted_legacy_expression")

        # Only a confirmed delivery counts, and it counts under the scope the
        # rule belongs to, not the window that happened to carry it.
        with app.runtime.transaction() as connection:
            style.confirm_delivery(connection, batch_id="family-batch", context=context,
                                  delivered_at=at + timedelta(seconds=1))
        owner_key = digest(RoleOwnerRef(context.scope.installation_id, context.scope.bot_id,
                                       context.role_binding.role.subject_id))
        self.assertEqual(style_rotation.usage(app.runtime, owner_key, digest(legacy))[LEGACY_SIGNAL][0], 1)
        counted = ExpressionStyleManagement(app).list(
            operator=self.operator(app), context=context, state="adopted")
        self.assertEqual(counted.unwrap()["items"][0]["injections"], 1)

    async def test_another_group_or_role_never_sees_the_rule(self):
        await self.start_host()
        context = await self.turn()
        app = self.controller.session.application
        legacy = group_identity_scope(context.scope)
        window, handles = legacy_window(app.tasks.now().isoformat())
        self.write_rule(app, scope=legacy, role=context.role_binding.role,
                        signal_id=LEGACY_SIGNAL, run_id=LEGACY_RUN, window=window, evidence=handles)
        # The same rule id under another role of the same group is a different
        # owner and must not surface on this role's page either.
        self.write_rule(app, scope=legacy, role=SubjectRef(context.scope.installation_id,
                        SubjectKind.BOT, "role-b"), signal_id="legacy-expression-rule:other-role",
                        run_id="legacy-expression:other-role", window=window, evidence=handles)

        manager = ExpressionStyleManagement(app)
        own = manager.list(operator=self.operator(app), context=context, state="adopted").unwrap()
        self.assertEqual([item["signal_id"] for item in own["items"]], [LEGACY_SIGNAL])
        # group-b is another native group on the same Bot account; group-c
        # reuses this group id on another platform, Bot account and persona.
        for target in ("group-b", "group-c"):
            other = await self.turn(target=target)
            self.assertNotEqual(other.scope, context.scope)
            page = manager.list(operator=self.operator(app), context=other, state="adopted")
            self.assertTrue(page.is_success, page.failure)
            self.assertEqual(page.unwrap()["items"], [])
            self.assertEqual(app.expression_style_context.capture(other, app.tasks.now())["references"], [])

    async def test_another_group_backlog_cannot_crowd_out_the_pool(self):
        await self.start_host()
        context = await self.turn()
        app = self.controller.session.application
        # A second group of the same role keeps more adopted rules than the
        # bounded pool scan. Reading every adopted rule of the owner and then
        # filtering by family in Python would let that backlog truncate this
        # group's own rule out of the pool; the pool must be read per scope.
        other = await self.turn(target="group-b")
        self.assertNotEqual(digest(other.scope), digest(context.scope))
        at = app.tasks.now().isoformat()
        window, handles = shared_window(at)
        self.write_rules(app, scope=group_identity_scope(other.scope),
                         role=context.role_binding.role, prefix="backlog-rule",
                         count=MAX_POOL_SCAN + 8, window=window, evidence=handles)
        legacy = group_identity_scope(context.scope)
        window, handles = legacy_window(at)
        self.write_rule(app, scope=legacy, role=context.role_binding.role,
                        signal_id=LEGACY_SIGNAL, run_id=LEGACY_RUN, window=window, evidence=handles)

        style = app.expression_style_context
        now = app.tasks.now()
        snapshot = style.capture(context, now)
        self.assertEqual(snapshot["state"], "ready", snapshot)
        self.assertEqual([item["signal_id"] for item in snapshot["references"]], [LEGACY_SIGNAL])
        injected = [json.loads(item.payload)["signal_id"] for item in
                    style.contributions(snapshot, context, now, batch_id="crowded-pool")
                    if item.purpose == "expression_style_rule"]
        self.assertEqual(injected, [LEGACY_SIGNAL])
        # The other group's backlog stays out of this group's review page too.
        page = ExpressionStyleManagement(app).list(
            operator=self.operator(app), context=context, state="adopted")
        self.assertTrue(page.is_success, page.failure)
        self.assertEqual([item["signal_id"] for item in page.unwrap()["items"]], [LEGACY_SIGNAL])

    async def test_a_rotated_group_rule_takes_negative_feedback_and_returns_to_review(self):
        await self.start_host()
        first = await self.turn()
        app = self.controller.session.application
        at = app.tasks.now().isoformat()
        # One rule came from the V1 group import and one from an imported share
        # pack: both are self-contained, so both survive the rotation.
        window, handles = legacy_window(at)
        self.write_rule(app, scope=group_identity_scope(first.scope), role=first.role_binding.role,
                        signal_id=LEGACY_SIGNAL, run_id=LEGACY_RUN, window=window, evidence=handles)
        window, handles = shared_window(at)
        self.write_rule(app, scope=first.scope, role=first.role_binding.role,
                        signal_id=SHARED_SIGNAL, run_id=SHARED_RUN, window=window, evidence=handles)

        self.native.conversations["qq-main:GroupMessage:300"] = "conversation-rotated"
        second = await self.turn()
        self.assertNotEqual(digest(first.scope), digest(second.scope))

        style = app.expression_style_context
        delivered_at = app.tasks.now()
        for attempt in (1, 2):
            captured_at = delivered_at + timedelta(seconds=attempt * 10)
            snapshot = style.capture(second, captured_at)
            self.assertEqual(sorted(item["signal_id"] for item in snapshot["references"]),
                             sorted([LEGACY_SIGNAL, SHARED_SIGNAL]))
            batch = f"rotated-group-feedback-{attempt}"
            staged_ids = []
            style.contributions(snapshot, second, captured_at, on_injection=staged_ids.extend)
            style.stage_injection(second, batch_id=batch, signal_ids=staged_ids, at=captured_at)
            with app.runtime.transaction() as connection:
                style.confirm_delivery(connection, batch_id=batch, context=second,
                                       delivered_at=captured_at + timedelta(seconds=1))
            with app.runtime.transaction() as connection:
                consumed = style.consume_feedback(connection, context=second, text="别这么说",
                                                  received_at=captured_at + timedelta(seconds=2))
            self.assertEqual((consumed["signal"], consumed["updated_rules"], consumed["demoted_rules"]),
                             ("negative", 2, 0 if attempt == 1 else 2))

        # Each rule keeps one counter set inside the family, so the review page
        # shows two complaints per rule rather than one set per window.
        page = ExpressionStyleManagement(app).list(
            operator=self.operator(app), context=second, state="pending")
        self.assertTrue(page.is_success, page.failure)
        items = page.unwrap()["items"]
        self.assertEqual(sorted(item["signal_id"] for item in items),
                         sorted([LEGACY_SIGNAL, SHARED_SIGNAL]))
        self.assertEqual([item["negative_feedback"] for item in items], [2, 2])
        self.assertTrue(all("退回复审" in item["review_reason"] for item in items))

    async def test_a_rotated_group_window_keeps_the_group_rules(self):
        await self.start_host()
        first = await self.turn()
        app = self.controller.session.application
        at = app.tasks.now().isoformat()
        legacy = group_identity_scope(first.scope)
        window, handles = legacy_window(at)
        self.write_rule(app, scope=legacy, role=first.role_binding.role,
                        signal_id=LEGACY_SIGNAL, run_id=LEGACY_RUN, window=window, evidence=handles)
        # A share pack imported in the first window is self-contained too, so it
        # also belongs to the group rather than to that one window.
        window, handles = shared_window(at)
        self.write_rule(app, scope=first.scope, role=first.role_binding.role,
                        signal_id=SHARED_SIGNAL, run_id=SHARED_RUN, window=window, evidence=handles)

        # AstrBot rotates the group session's conversation id.
        self.native.conversations["qq-main:GroupMessage:300"] = "conversation-rotated"
        second = await self.turn()
        self.assertNotEqual(digest(first.scope), digest(second.scope))

        page = ExpressionStyleManagement(app).list(
            operator=self.operator(app), context=second, state="adopted")
        self.assertTrue(page.is_success, page.failure)
        self.assertEqual(sorted(item["signal_id"] for item in page.unwrap()["items"]),
                         sorted([LEGACY_SIGNAL, SHARED_SIGNAL]))
        snapshot = app.expression_style_context.capture(second, app.tasks.now())
        self.assertEqual(sorted(item["signal_id"] for item in snapshot["references"]),
                         sorted([LEGACY_SIGNAL, SHARED_SIGNAL]))


    async def test_a_rotated_group_window_counts_the_family_budget(self):
        await self.start_host()
        first = await self.turn()
        app = self.controller.session.application
        service = app.expression_style
        limit = service._policy(first, app.tasks.now()).active_signal_limit
        # Rules the group already holds under its V1 identity scope: the synthetic
        # scope no conversation window ever occupies, but the same group and role.
        window, handles = shared_window(app.tasks.now().isoformat())
        self.write_rules(app, scope=group_identity_scope(first.scope),
                         role=first.role_binding.role, prefix="family-budget",
                         count=limit, window=window, evidence=handles)
        self.assertEqual(service._active_signal_count(first), limit,
                         "the synthetic V1 identity scope belongs to the group family")

        # AstrBot rotates the group session's conversation id.
        self.native.conversations["qq-main:GroupMessage:300"] = "conversation-rotated"
        second = await self.turn()
        self.assertNotEqual(digest(first.scope), digest(second.scope))
        self.assertEqual(service._active_signal_count(second), limit,
                         "a rotated group window must count the family's rules")
        service.next_checks.clear()
        self.assertFalse(service._scan(second, "", app.tasks.now()))
        self.assertEqual(service.results[service._work_key(second)]["state"], "capacity_reached",
                         "a full family budget must gate the rotated group window too")


if __name__ == "__main__":
    unittest.main()
