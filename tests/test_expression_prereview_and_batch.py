"""Expression review regression tests: <50ms single-handle verification, anti-self-learning,
3-tier prereview classification, single-transaction batch command, and 7-day rollback audit."""

from __future__ import annotations

import inspect
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from astrbot_host.management_identity import dashboard_operator
from companion_v2.execution.models import TaskContext, digest, stamp
from companion_v2.expression import learning
from companion_v2.expression.prereview import classify_candidate_tier
from companion_v2.expression.sample_management import ExpressionSampleManagement
from companion_v2.expression.style_evidence import (
    INPUT_SAMPLE_SOURCE,
    ExpressionSampleCatalog,
)
from companion_v2.expression.style_management import ExpressionStyleManagement
from companion_v2.foundation.refs import RoleOwnerRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from tests.group_host_support import GroupFixture
from tests.staging_bootstrap_support import wait_for_batch
from tests.test_expression_rule_management import insert_rule
from tests.test_management_access import INSTALLATION


class AntiSelfLearningAndPrereviewUnitTests(unittest.TestCase):
    def test_collect_defaults_to_conversation_input_not_confirmed_reply(self):
        sig = inspect.signature(ExpressionSampleCatalog.collect)
        self.assertEqual(sig.parameters["source_kind"].default, INPUT_SAMPLE_SOURCE)

    def test_bot_self_event_filter_blocks_non_human_and_own_account_ids(self):
        scope = ScopeRef(INSTALLATION, "onebot", ScopeKind.GROUP, "grp-1", "bot-1", "10001", "conv-1", "grp-1")
        role = SubjectRef(INSTALLATION, SubjectKind.BOT, "role-demo")
        binding = RoleBinding(scope, role, 1)
        human_actor = ResolvedIdentity(
            AuthenticatedHostPrincipal(INSTALLATION, "host-1", "onebot", "20002"),
            SubjectRef(INSTALLATION, SubjectKind.HUMAN, "u-20002"),
            "b-1", 1, 1,
        )
        bot_actor = ResolvedIdentity(
            AuthenticatedHostPrincipal(INSTALLATION, "host-1", "onebot", "10001"),
            SubjectRef(INSTALLATION, SubjectKind.BOT, "role-demo"),
            "b-2", 1, 1,
        )
        ctx = SimpleNamespace(scope=scope, role_binding=binding, actor=human_actor)
        human_event = SimpleNamespace(principal=AuthenticatedHostPrincipal(INSTALLATION, "host-1", "onebot", "20002"))
        own_id_event = SimpleNamespace(principal=AuthenticatedHostPrincipal(INSTALLATION, "host-1", "onebot", "10001"))

        self.assertFalse(ExpressionSampleCatalog._is_bot_self_event(human_event, ctx, ctx))
        self.assertTrue(ExpressionSampleCatalog._is_bot_self_event(own_id_event, ctx, ctx))
        self.assertTrue(
            ExpressionSampleCatalog._is_bot_self_event(
                human_event, SimpleNamespace(scope=scope, actor=bot_actor), ctx,
            )
        )

    def test_learning_output_parses_is_persona_roleplay_echo_flag_and_classifies_three_tiers(self):
        payload = {
            "summary": "形式观察",
            "signals": [
                {
                    "dimension": "punctuation",
                    "observation": "轻松聊天常以波浪号收尾",
                    "proposal": "轻松语气句尾可用波浪号缓和",
                    "applicability": {
                        "channels": ["private"], "relationship_stages": ["any"],
                        "emotion_gates": ["any"], "intent": "casual", "keywords": [],
                    },
                    "expression": {"kind": "style", "situation": "轻松回应", "pattern": "好呀~", "avoid": "严肃讨论"},
                    "confidence": 0.90,
                    "evidence_handles": ["input:1", "input:2"],
                    "is_persona_roleplay_echo": False,
                },
                {
                    "dimension": "diction",
                    "observation": "疑似人设台词复读",
                    "proposal": "嘛，看在你刚才表现不错的份上就配合你一下吧",
                    "applicability": {
                        "channels": ["private"], "relationship_stages": ["any"],
                        "emotion_gates": ["any"], "intent": "casual", "keywords": [],
                    },
                    "expression": {"kind": "style", "situation": "傲娇回应", "pattern": "嘛，就配合你一下吧", "avoid": ""},
                    "confidence": 0.95,
                    "evidence_handles": ["input:1", "input:2"],
                    "is_persona_roleplay_echo": True,
                },
                {
                    "dimension": "directness",
                    "observation": "单条证据偏情绪表达",
                    "proposal": "亲密撒娇式反问",
                    "applicability": {
                        "channels": ["private"], "relationship_stages": ["close"],
                        "emotion_gates": ["positive"], "intent": "intimacy", "keywords": [],
                    },
                    "expression": {"kind": "style", "situation": "亲密斗嘴", "pattern": "故意惹我嘛", "avoid": ""},
                    "confidence": 0.90,
                    "evidence_handles": ["input:1"],
                },
            ],
        }
        parsed = learning.parse_output(payload, allowed_evidence={"input:1", "input:2"})
        self.assertEqual(len(parsed.signals), 3)
        self.assertFalse(parsed.signals[0].is_persona_roleplay_echo)
        self.assertTrue(parsed.signals[1].is_persona_roleplay_echo)
        self.assertFalse(parsed.signals[2].is_persona_roleplay_echo)

        d0 = classify_candidate_tier(parsed.signals[0], source_kind=INPUT_SAMPLE_SOURCE, min_confidence=0.82)
        d1 = classify_candidate_tier(parsed.signals[1], source_kind=INPUT_SAMPLE_SOURCE, min_confidence=0.82)
        d2 = classify_candidate_tier(parsed.signals[2], source_kind=INPUT_SAMPLE_SOURCE, min_confidence=0.82)
        d_legacy = classify_candidate_tier(parsed.signals[0], source_kind="confirmed_reply", min_confidence=0.82)

        self.assertEqual((d0.tier, d0.action), ("A", "auto_adopt_trial"))
        self.assertEqual((d1.tier, d1.action, d1.reason), ("B", "auto_filter", "persona_roleplay_echo"))
        self.assertEqual((d2.tier, d2.action), ("C", "manual_review"))
        self.assertEqual((d_legacy.tier, d_legacy.action), ("B", "auto_filter"))


class BatchCommandAuditAndFastSampleTests(GroupFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.sequence = 0

    async def _group_turn(self, text="今天群里真热闹呀~"):
        self.sequence += 1
        event = self.group_event(identifier=f"expr-rev-{self.sequence}", text=text)
        result = await self.controller.receive_claimed(event)
        self.assertTrue(result.is_success, result.failure)
        batch = result.unwrap()
        await wait_for_batch(self.controller.session, batch)
        app = self.controller.session.application
        return app, TaskContext.restore(json.loads(app.messages.batch(batch)["context_json"]))

    async def test_batch_command_and_7day_rollback_audit_round_trip(self):
        await self.start_host()
        app, context = await self._group_turn("哈喽大家好呀")
        operator = dashboard_operator(app.runtime, "tester", at=app.tasks.now())
        owner = RoleOwnerRef(context.scope.installation_id, context.scope.bot_id,
                             context.role_binding.role.subject_id)
        now_iso = stamp(app.tasks.now())
        for i in range(3):
            insert_rule(
                app.runtime,
                owner_key=digest(owner),
                scope_key=digest(context.scope),
                signal_id=f"batch-sig-{i}",
                run_id=f"batch-run-{i}",
                created_at=now_iso,
                at=now_iso,
                state="pending",
                proposal=f"轻松短句样式 {i}",
            )

        manager = ExpressionStyleManagement(app)
        listed = manager.list(operator=operator, context=context, state="pending", limit=20).unwrap()
        self.assertEqual(len(listed["items"]), 3)
        self.assertIn("prereview_tier", listed["items"][0])

        batch_items = [
            {"signal_id": item["signal_id"], "action": "adopt" if i < 2 else "reject", "view_token": item["view_token"]}
            for i, item in enumerate(listed["items"])
        ]
        batch_res = manager.batch_command(
            operator=operator,
            context=context,
            items=batch_items,
            operation_key="batch-op-1",
        ).unwrap()
        self.assertEqual(batch_res["succeeded"], 3)
        self.assertEqual(batch_res["failed"], 0)
        self.assertEqual(batch_res["counts_delta"]["pending"], -3)
        self.assertEqual(batch_res["counts_delta"]["adopted"], 2)
        self.assertEqual(batch_res["counts_delta"]["rejected"], 1)

        # Verify 7-day audit log captured all 3 transitions
        audit = manager.list_prereview_audit(operator=operator, context=context, days=7).unwrap()
        self.assertEqual(len(audit["entries"]), 3)
        self.assertEqual(audit["rollbackable_count"], 3)

        # One-click rollback restores all 3 signals back to pending in one transaction!
        rb = manager.rollback_prereview_audit(
            operator=operator,
            context=context,
            operation_key="rollback-op-1",
        ).unwrap()
        self.assertEqual(rb["restored_count"], 3)
        self.assertFalse(rb["replayed"])
        after_rb = manager.list(operator=operator, context=context, state="pending", limit=20).unwrap()
        self.assertEqual(len(after_rb["items"]), 3)

        # Replaying same operation_key is strictly idempotent and returns original restored_count.
        rb_replay = manager.rollback_prereview_audit(
            operator=operator,
            context=context,
            operation_key="rollback-op-1",
        ).unwrap()
        self.assertTrue(rb_replay["replayed"])
        self.assertEqual(rb_replay["restored_count"], 3)

        audit_after = manager.list_prereview_audit(operator=operator, context=context, days=7).unwrap()
        self.assertEqual(audit_after["rollbackable_count"], 0)

        # Batch pin replay is idempotent and rollback out of adopted clears pin metadata.
        sig0 = after_rb["items"][0]
        adopted_batch = manager.batch_command(
            operator=operator,
            context=context,
            items=[{"signal_id": sig0["signal_id"], "action": "adopt", "view_token": sig0["view_token"]}],
            operation_key="batch-adopt-for-pin",
        ).unwrap()
        self.assertEqual(adopted_batch["succeeded"], 1)
        adopted_tok = adopted_batch["results"][0]["view_token"]
        pin1 = manager.batch_command(
            operator=operator,
            context=context,
            items=[{"signal_id": sig0["signal_id"], "action": "pin", "view_token": adopted_tok}],
            operation_key="batch-pin-op-1",
        ).unwrap()
        self.assertEqual(pin1["succeeded"], 1)
        self.assertFalse(pin1["results"][0]["replayed"])
        # Replay with same operation_key and OLD view_token succeeds idempotently (no expression_view_stale)!
        pin2 = manager.batch_command(
            operator=operator,
            context=context,
            items=[{"signal_id": sig0["signal_id"], "action": "pin", "view_token": adopted_tok}],
            operation_key="batch-pin-op-1",
        ).unwrap()
        self.assertEqual(pin2["succeeded"], 1)
        self.assertTrue(pin2["results"][0]["replayed"])

        # Rolling back adopted -> pending clears the pin metadata cleanly!
        from companion_v2.expression import style_eviction
        self.assertTrue((style_eviction.read_pin(app.runtime, sig0["signal_id"]) or {}).get("pinned"))
        rb_pin = manager.rollback_prereview_audit(
            operator=operator,
            context=context,
            operation_key="rollback-clear-pin",
        ).unwrap()
        self.assertEqual(rb_pin["restored_count"], 1)
        self.assertIsNone(style_eviction.read_pin(app.runtime, sig0["signal_id"]))

    async def test_sample_list_does_not_overwrite_concurrent_operator_decision(self):
        await self.start_host()
        app, context = await self._group_turn("并发审阅防覆盖样本测试")
        operator = dashboard_operator(app.runtime, "tester", at=app.tasks.now())
        styles = ExpressionStyleManagement(app)
        sample_mgr = ExpressionSampleManagement(styles)

        # Simulate concurrent approve winning BEFORE list()'s trailing write transaction runs:
        # First list seeds the sample, then approve advances revision to 2, then we simulate
        # a stale snapshot list seeing revision 1 with a mismatched hash.
        initial = sample_mgr.list(operator=operator, context=context, state="all", limit=24).unwrap()
        target = initial["items"][0]
        approved = sample_mgr.command(
            operator=operator,
            context=context,
            handle=target["handle"],
            action="approve",
            view_token=target["view_token"],
            operation_key="concurrent-approve-1",
        ).unwrap()
        self.assertEqual(approved["state"], "approved")

        # Now patch reviews.parse_raw_value ONLY during the read_snapshot phase to return a stale rev=1 hash mismatch;
        # the guarded write transaction must see current revision=2 != expected revision=1 and refuse to clobber!
        orig_parse = sample_mgr.samples.reviews.parse_raw_value
        seen_calls = {"n": 0}

        def _stale_once(raw, handle):
            seen_calls["n"] += 1
            parsed = orig_parse(raw, handle)
            if seen_calls["n"] == 1 and parsed is not None:
                return {**parsed, "revision": 1, "content_hash": "stale-hash-mismatch"}
            return parsed

        with patch.object(sample_mgr.samples.reviews, "parse_raw_value", side_effect=_stale_once):
            sample_mgr.list(operator=operator, context=context, state="all", limit=24).unwrap()

        stored_after = sample_mgr.samples.reviews.read(context, target["handle"])
        self.assertEqual(stored_after["state"], "approved")
        self.assertEqual(stored_after["revision"], 2)

    async def test_sample_command_uses_single_handle_verification_not_full_512_scan(self):
        await self.start_host()
        app, context = await self._group_turn("这句原话用来测试单句柄 O(1) 校验")
        operator = dashboard_operator(app.runtime, "tester", at=app.tasks.now())
        styles = ExpressionStyleManagement(app)
        sample_mgr = ExpressionSampleManagement(styles)

        listed = sample_mgr.list(operator=operator, context=context, state="all", limit=24).unwrap()
        self.assertGreaterEqual(len(listed["items"]), 1)
        target = listed["items"][0]

        with patch.object(sample_mgr, "_collect", side_effect=AssertionError("must not call 512-message _collect on single approve")):
            res = sample_mgr.command(
                operator=operator,
                context=context,
                handle=target["handle"],
                action="approve",
                view_token=target["view_token"],
                operation_key="single-approve-1",
            ).unwrap()
        self.assertEqual(res["state"], "approved")
        self.assertTrue(res["view_token"])
        self.assertNotEqual(res["view_token"], target["view_token"])

        # Subsequent reject using returned view_token succeeds immediately without a GET refresh!
        res2 = sample_mgr.command(
            operator=operator,
            context=context,
            handle=target["handle"],
            action="reject",
            view_token=res["view_token"],
            operation_key="single-reject-2",
        ).unwrap()
        self.assertEqual(res2["state"], "rejected")

    async def test_extractor_request_strips_persona_instruction_and_keeps_role_guard(self):
        await self.start_host()
        app, context = await self._group_turn("哈哈行吧")
        persona = "你是小伴，性格外冷内热、说话简短干脆的深夜电台主播。"
        job = {
            "context": context,
            "request_key": "req-anti-echo-1",
            "at": app.tasks.now(),
            "instruction": persona,
            "policy": SimpleNamespace(learning_mode="balanced"),
            "sample_document": {"handles": ["input:1"], "characters": 10, "source_kind": INPUT_SAMPLE_SOURCE},
            "catalogue": [{"handle": "input:1", "text": "哈哈行吧"}],
        }
        req = app.expression_style._request(job, [], 3)
        self.assertNotIn("深夜电台主播", req.role_instruction)
        self.assertIn("客观", req.role_instruction)
        self.assertEqual(req.host_role_instruction, persona)

    async def test_batch_command_and_rollback_enforce_pending_plus_adopted_active_capacity(self):
        await self.start_host()
        app, context = await self._group_turn("批量审阅容量口径校验测试")
        operator = dashboard_operator(app.runtime, "tester", at=app.tasks.now())
        owner = RoleOwnerRef(context.scope.installation_id, context.scope.bot_id,
                             context.role_binding.role.subject_id)
        owner_key = digest(owner)
        scope_key = digest(context.scope)
        now_iso = stamp(app.tasks.now())
        manager = ExpressionStyleManagement(app)

        # Configure low active limit (3) to test exact pending+adopted capacity invariants
        from companion_v2.expression import style_management as sm_mod
        from companion_v2.expression.window_scope import active_rule_count

        # Seed: 1 adopted + 1 pending (= 2 active) + 3 rejected + 1 retired
        insert_rule(app.runtime, owner_key=owner_key, scope_key=scope_key, signal_id="cap-ad-1", run_id="cap-r1",
                    created_at=now_iso, at=now_iso, state="adopted", proposal="已启用一")
        insert_rule(app.runtime, owner_key=owner_key, scope_key=scope_key, signal_id="cap-pn-1", run_id="cap-r2",
                    created_at=now_iso, at=now_iso, state="pending", proposal="待审一")
        for idx in range(3):
            insert_rule(app.runtime, owner_key=owner_key, scope_key=scope_key, signal_id=f"cap-rj-{idx}",
                        run_id=f"cap-rr-{idx}", created_at=now_iso, at=now_iso, state="rejected", proposal=f"已拒{idx}")
        insert_rule(app.runtime, owner_key=owner_key, scope_key=scope_key, signal_id="cap-rt-1", run_id="cap-rret",
                    created_at=now_iso, at=now_iso, state="retired", proposal="已停用一")

        def _tok(sig_id, state):
            listed = manager.list(operator=operator, context=context, state=state, limit=20).unwrap()
            return next(x["view_token"] for x in listed["items"] if x["signal_id"] == sig_id)

        # Case 1: reconsider (rejected -> pending) with limit=3, initial active=2 -> ONLY 1 succeeds, never 5/3!
        with patch.object(sm_mod, "read_settings", return_value=SimpleNamespace(active_signal_limit=3)), \
             patch.object(manager, "_basis", return_value=None):
            res_reconsider = manager.batch_command(
                operator=operator,
                context=context,
                items=[
                    {"signal_id": f"cap-rj-{i}", "action": "reconsider", "view_token": _tok(f"cap-rj-{i}", "rejected")}
                    for i in range(3)
                ],
                operation_key="cap-reconsider-1",
            ).unwrap()
        self.assertEqual(res_reconsider["succeeded"], 1)
        self.assertEqual(res_reconsider["failed"], 2)
        self.assertEqual([r.get("code") for r in res_reconsider["results"] if not r["ok"]],
                         ["expression_capacity_reached", "expression_capacity_reached"])
        keys = manager._family(context)
        self.assertEqual(active_rule_count(app.runtime, context, owner_key, keys, samples=manager.samples, at=app.tasks.now()), 3)

        # Case 2: adopt (pending -> adopted) does NOT double-count active; restore + adopt + reconsider at limit=5 all succeed!
        # Current active = 3 (cap-ad-1, cap-pn-1, cap-rj-0 now pending). Limit=5 allows +2 more (cap-rt-1 restore + cap-rj-1 reconsider).
        with patch.object(sm_mod, "read_settings", return_value=SimpleNamespace(active_signal_limit=5)), \
             patch.object(manager, "_basis", return_value=None):
            res_mix = manager.batch_command(
                operator=operator,
                context=context,
                items=[
                    {"signal_id": "cap-rt-1", "action": "restore", "view_token": _tok("cap-rt-1", "retired")},
                    {"signal_id": "cap-pn-1", "action": "adopt", "view_token": _tok("cap-pn-1", "pending")},
                    {"signal_id": "cap-rj-1", "action": "reconsider", "view_token": _tok("cap-rj-1", "rejected")},
                ],
                operation_key="cap-mix-1",
            ).unwrap()
        self.assertEqual(res_mix["succeeded"], 3, res_mix)
        self.assertEqual(active_rule_count(app.runtime, context, owner_key, keys, samples=manager.samples, at=app.tasks.now()), 5)

        # Case 3: reject cap-rj-1 (active 5 -> 4), then try rolling back rejected -> pending under limit=4 -> blocked!
        with patch.object(sm_mod, "read_settings", return_value=SimpleNamespace(active_signal_limit=4)), \
             patch.object(manager, "_basis", return_value=None):
            rej_res = manager.batch_command(
                operator=operator,
                context=context,
                items=[{"signal_id": "cap-rj-1", "action": "reject", "view_token": _tok("cap-rj-1", "pending")}],
                operation_key="cap-rej-for-rb",
            ).unwrap()
            self.assertEqual(rej_res["succeeded"], 1)
            audit = manager.list_prereview_audit(operator=operator, context=context, days=7).unwrap()
            rej_entry = next(e for e in audit["entries"] if e["signal_id"] == "cap-rj-1" and e["next_state"] == "rejected")
            rb_blocked = manager.rollback_prereview_audit(
                operator=operator,
                context=context,
                audit_ids=[rej_entry["audit_id"]],
                operation_key="cap-rb-blocked",
            ).unwrap()
            self.assertEqual(rb_blocked["restored_count"], 0)
            self.assertEqual(rb_blocked["skipped"][0]["reason"], "expression_capacity_reached")

        # Case 4: retiring a rotated/uninjectable adopted rule inside the SAME batch MUST NOT
        # decrement active_count or let a subsequent restore exceed active_signal_limit!
        rotated_scope = digest(["rotated-other-scope-key"])
        insert_rule(app.runtime, owner_key=owner_key, scope_key=rotated_scope, signal_id="cap-rot-1", run_id="cap-rrot",
                    created_at=now_iso, at=now_iso, state="adopted", proposal="已轮换规则")
        insert_rule(app.runtime, owner_key=owner_key, scope_key=scope_key, signal_id="cap-ret-extra", run_id="cap-rx",
                    created_at=now_iso, at=now_iso, state="retired", proposal="额外停用规则")
        # Register rotated_scope in family keys so _row finds cap-rot-1 while window_scope excludes it from active_rule_count
        cur_active = active_rule_count(app.runtime, context, owner_key, keys, samples=manager.samples, at=app.tasks.now())
        all_keys = (*keys, rotated_scope)
        with patch.object(manager, "_family", return_value=all_keys), \
             patch.object(sm_mod, "read_settings", return_value=SimpleNamespace(active_signal_limit=cur_active)), \
             patch.object(manager, "_basis", return_value=None):
            rot_row = app.runtime.read_one("SELECT * FROM expression_style_signals WHERE signal_id = ?", ("cap-rot-1",))
            ret_row = app.runtime.read_one("SELECT * FROM expression_style_signals WHERE signal_id = ?", ("cap-ret-extra",))
            _, pol_rev = manager._authorize(operator, context, app.tasks.now())
            tok_rot = manager._token(operator, context, rot_row, pol_rev)
            tok_ret = manager._token(operator, context, ret_row, pol_rev)
            mixed_rot = manager.batch_command(
                operator=operator,
                context=context,
                items=[
                    {"signal_id": "cap-rot-1", "action": "retire", "view_token": tok_rot},
                    {"signal_id": "cap-ret-extra", "action": "restore", "view_token": tok_ret},
                ],
                operation_key="cap-rot-no-bypass",
            ).unwrap()
        self.assertTrue(mixed_rot["results"][0]["ok"])
        self.assertFalse(mixed_rot["results"][1]["ok"])
        self.assertEqual(mixed_rot["results"][1]["code"], "expression_capacity_reached")
        self.assertEqual(active_rule_count(app.runtime, context, owner_key, keys, samples=manager.samples, at=app.tasks.now()), cur_active)

    async def test_sample_batch_command_scans_input_rows_once_not_n_times(self):
        await self.start_host()
        app, context = await self._group_turn("批量单扫第一句")
        app, context = await self._group_turn("批量单扫第二句")
        app, context = await self._group_turn("批量单扫第三句")
        operator = dashboard_operator(app.runtime, "tester", at=app.tasks.now())
        styles = ExpressionStyleManagement(app)
        sample_mgr = ExpressionSampleManagement(styles)

        listed = sample_mgr.list(operator=operator, context=context, state="all", limit=24).unwrap()
        self.assertGreaterEqual(len(listed["items"]), 3)
        batch_items = [
            {"handle": item["handle"], "action": "approve", "view_token": item["view_token"]}
            for item in listed["items"][:3]
        ]
        orig_input_rows = sample_mgr.samples._input_rows
        scans = {"count": 0}

        def _counting_input_rows(*args, **kwargs):
            scans["count"] += 1
            return orig_input_rows(*args, **kwargs)

        with patch.object(sample_mgr.samples, "_input_rows", side_effect=_counting_input_rows):
            res = sample_mgr.batch_command(
                operator=operator,
                context=context,
                items=batch_items,
                operation_key="single-scan-batch-1",
            ).unwrap()
        self.assertEqual(res["succeeded"], 3)
        self.assertEqual(scans["count"], 1, "batch_command must scan _input_rows at most ONCE for all handles")

    async def test_style_batch_command_batches_pin_reads_and_audit_writes(self):
        from companion_v2.expression import prereview as prereview_mod, style_eviction
        await self.start_host()
        app, context = await self._group_turn("批量写锁优化验证语句")
        operator = dashboard_operator(app.runtime, "tester", at=app.tasks.now())
        manager = ExpressionStyleManagement(app)
        owner, pol_rev = manager._authorize(operator, context, app.tasks.now())
        owner_key = digest(owner)
        scope_key = manager._family(context)[0]
        now_iso = stamp(app.tasks.now())

        for idx in range(1, 5):
            insert_rule(
                app.runtime, owner_key=owner_key, scope_key=scope_key,
                signal_id=f"batch-opt-{idx}", run_id=f"run-opt-{idx}",
                created_at=now_iso, at=now_iso, state="pending", proposal=f"批量优化规则{idx}",
            )
        rows = [
            app.runtime.read_one("SELECT * FROM expression_style_signals WHERE signal_id = ?", (f"batch-opt-{idx}",))
            for idx in range(1, 5)
        ]
        items = [
            {"signal_id": row["signal_id"], "action": "adopt", "view_token": manager._token(operator, context, row, pol_rev)}
            for row in rows
        ]

        orig_read_pin = style_eviction.read_pin
        orig_pin_records = style_eviction.pin_records
        orig_write_scope = prereview_mod.PrereviewAuditLog._write_scope
        counters = {"read_pin": 0, "pin_records": 0, "write_scope": 0}

        def _count_read_pin(*a, **kw):
            counters["read_pin"] += 1
            return orig_read_pin(*a, **kw)

        def _count_pin_records(*a, **kw):
            counters["pin_records"] += 1
            return orig_pin_records(*a, **kw)

        def _count_write_scope(self_log, *a, **kw):
            counters["write_scope"] += 1
            return orig_write_scope(self_log, *a, **kw)

        with patch.object(manager, "_basis", return_value=None), \
             patch.object(style_eviction, "read_pin", side_effect=_count_read_pin), \
             patch.object(style_eviction, "pin_records", side_effect=_count_pin_records), \
             patch.object(prereview_mod.PrereviewAuditLog, "_write_scope", autospec=True, side_effect=_count_write_scope):
            res = manager.batch_command(
                operator=operator,
                context=context,
                items=items,
                operation_key="batch-opt-single-flush",
            ).unwrap()
        self.assertEqual(res["succeeded"], 4)
        self.assertEqual(counters["read_pin"], 0, "batch_command must not issue per-item read_pin queries")
        self.assertEqual(counters["pin_records"], 1, "batch_command must batch-load pins once")
        self.assertEqual(counters["write_scope"], 1, "batch_command must flush audit log once per scope")

        # Single-item command(action='pin') must also read_pin only once (passing pins={signal_id: existing_pin}).
        counters["read_pin"] = 0
        adopted_row = app.runtime.read_one("SELECT * FROM expression_style_signals WHERE signal_id = ?", ("batch-opt-1",))
        pin_tok = manager._token(operator, context, adopted_row, pol_rev, pins={})
        with patch.object(manager, "_basis", return_value=None), \
             patch.object(style_eviction, "read_pin", side_effect=_count_read_pin):
            pin_res = manager.command(
                operator=operator,
                context=context,
                signal_id="batch-opt-1",
                action="pin",
                view_token=pin_tok,
                operation_key="pin-single-read",
            ).unwrap()
        self.assertTrue(pin_res["pinned"])
        self.assertEqual(counters["read_pin"], 1, "command(pin) must reuse existing_pin instead of double-reading")

        # Same-second audit entries must maintain strict LIFO ordering via monotonic seq tie-breaker
        audit_log = prereview_mod.PrereviewAuditLog(app.runtime)
        t_same = app.tasks.now()
        e1 = audit_log.record(
            owner_key, scope_key, signal_id="same-sec-sig", previous_state="pending",
            next_state="adopted", tier="batch", actor="tester", reason="step_1", at=t_same,
        )
        e2 = audit_log.record(
            owner_key, scope_key, signal_id="same-sec-sig", previous_state="adopted",
            next_state="retired", tier="batch", actor="tester", reason="step_2", at=t_same,
        )
        recent_same = [
            e for e in audit_log.list_recent(owner_key, (scope_key,), at=t_same, days=7)
            if e["signal_id"] == "same-sec-sig"
        ]
        self.assertEqual([e["audit_id"] for e in recent_same[:2]], [e2["audit_id"], e1["audit_id"]])


if __name__ == "__main__":
    unittest.main()
