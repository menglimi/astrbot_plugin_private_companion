"""Regression tests for pc-37: expression feedback piggyback, busy interruptibility, proactive dangling judge."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from companion_v2.agenda.planning_output import parse_output as parse_planning_output
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.conversation import busy_gate
from companion_v2.execution.models import digest, encode, stamp
from companion_v2.expression import feedback, style_rotation
from companion_v2.foundation.refs import RoleOwnerRef, ScopeKind, ScopeRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, RoleBinding
from companion_v2.model_gateway.routing import configuration_fields
from companion_v2.proactive.configuration import PURPOSES
from companion_v2.proactive.persona_judge import (
    PersonaJudge, REVIEW_CATEGORIES, judge_output, judge_request,
)
from companion_v2.proactive.service import ProactiveContacts
from companion_v2.role_work.journal import self_review
from companion_v2.role_work.journal.self_review_service import self_review_profile
from companion_v2.storage.runtime import StorageRuntime
from tests.test_host_application import HostFixture
from tests.test_management_access import INSTALLATION, NOW, ROLE, SCOPE
from tests.test_role_tool_loop import answered


class ExpressionFeedbackPiggybackTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="pc37-feedback-", ignore_cleanup_errors=True)
        self.addCleanup(self.temporary.cleanup)
        self.runtime = StorageRuntime.open(
            data_root=Path(self.temporary.name) / "data",
            installation_id=INSTALLATION,
        )
        self.addCleanup(self.runtime.close)
        owner = RoleOwnerRef(SCOPE.installation_id, SCOPE.bot_id, ROLE.subject_id)
        self.owner_key, self.scope_key = digest(owner), digest(SCOPE)
        self.signal_id = "expression-run:pc37:signal:0"
        self._seed_rule(self.scope_key, run_id="expression-run:pc37", signal_id=self.signal_id)

    def _seed_rule(self, scope_key, *, run_id, signal_id, state="adopted"):
        with self.runtime.transaction() as connection:
            connection.execute(
                """INSERT INTO expression_style_runs
                   (run_id, owner_key, scope_key, sample_json, material_hash, summary, state, created_at, decided_at)
                   VALUES (?, ?, ?, '{}', 'hash', '测试', 'pending', ?, NULL)""",
                (run_id, self.owner_key, scope_key, stamp(NOW)),
            )
            connection.execute(
                """INSERT INTO expression_style_signals
                   (signal_id, run_id, owner_key, scope_key, dimension, observation, proposal, confidence,
                    evidence_json, state, created_at, decided_at, decided_by, decision_key, ordinal)
                   VALUES (?, ?, ?, ?, 'diction', '用轻松语气聊日常', '轻松自然短句', 0.85,
                           '[]', ?, ?, ?, 'operator', 'adopted', 0)""",
                (signal_id, run_id, self.owner_key, scope_key, state, stamp(NOW), stamp(NOW)),
            )

    def _deliver(self, batch_id, at):
        feedback.stage_injection(
            self.runtime, batch_id=batch_id, owner_key=self.owner_key,
            scope_key=self.scope_key, signal_ids=(self.signal_id,), at=at - timedelta(seconds=1),
        )
        with self.runtime.transaction() as connection:
            feedback.confirm_delivery(
                connection, batch_id=batch_id, owner_key=self.owner_key,
                scope_key=self.scope_key, delivered_at=at,
                rotation_record=lambda conn, o, s, ids, t: style_rotation.record(
                    self.runtime, owner_key=o, scope_key=s, signal_ids=ids, at=t, connection=conn),
            )

    def test_third_party_stories_do_not_trigger_instant_negative_strikes(self):
        # Bare words and third-party speech complaints must NOT fire instant strikes.
        false_positives = (
            "今天同事在会上发言好尴尬",
            "今天同事说话好尴尬",
            "那个人说话好油腻",
            "他说话好尴尬",
            "他说话怎么这么怪",
            "你说他说话好尴尬",
            "隔壁同事说话吵死了",
            "那部新剧男主太油腻了",
            "刚才在电梯里摔了一跤好尬",
            "隔壁装修吵死了",
            "劝他别学那个冷门专业",
            "他别这么说就好了",
        )
        ambiguous_expected = {
            "今天同事在会上发言好尴尬",
            "今天同事说话好尴尬",
            "那个人说话好油腻",
            "他说话好尴尬",
            "他说话怎么这么怪",
            "你说他说话好尴尬",
            "隔壁同事说话吵死了",
            "那部新剧男主太油腻了",
            "刚才在电梯里摔了一跤好尬",
            "隔壁装修吵死了",
        }
        for idx, text in enumerate(false_positives):
            with self.subTest(text=text):
                self.assertEqual(feedback.classify(text), "")
                if text in ambiguous_expected:
                    self.assertTrue(feedback.is_ambiguous_negative(text))
                at = NOW + timedelta(minutes=idx * 2)
                self._deliver(f"fp-{idx}", at)
                with self.runtime.transaction() as connection:
                    res = feedback.consume_feedback(
                        connection, owner_key=self.owner_key, scope_key=self.scope_key,
                        channel="private", text=text, received_at=at + timedelta(seconds=5),
                    )
                self.assertEqual(res, {})
        self.assertEqual(feedback.usage(self.runtime, self.owner_key, self.scope_key), {})
        self.assertEqual(
            self.runtime.read_one("SELECT state FROM expression_style_signals WHERE signal_id = ?",
                                  (self.signal_id,))["state"],
            "adopted",
        )
        # Soft candidate was recorded for background review prioritization and expires after CANDIDATE_WINDOW.
        newer_signal = "expression-run:pc37:signal:newer"
        with self.runtime.transaction() as connection:
            connection.execute(
                """INSERT INTO expression_style_signals
                   (signal_id, run_id, owner_key, scope_key, dimension, observation, proposal, confidence,
                    evidence_json, state, created_at, decided_at, decided_by, decision_key, ordinal)
                   VALUES (?, 'expression-run:pc37', ?, ?, 'diction', '更晚采用的规则', '自然回复', 0.85,
                           '[]', 'adopted', ?, ?, 'operator', 'adopted', 1)""",
                (newer_signal, self.owner_key, self.scope_key,
                 stamp(NOW + timedelta(hours=1)), stamp(NOW + timedelta(hours=1))),
            )
        rules_fresh = feedback.recent_adopted_rules(
            self.runtime, owner_key=self.owner_key, scope_key=self.scope_key,
            at=NOW + timedelta(hours=2),
        )
        self.assertEqual(rules_fresh[0]["signal_id"], self.signal_id)
        rules_expired = feedback.recent_adopted_rules(
            self.runtime, owner_key=self.owner_key, scope_key=self.scope_key,
            at=NOW + feedback.CANDIDATE_WINDOW + timedelta(hours=2),
        )
        self.assertEqual(rules_expired[0]["signal_id"], newer_signal)

    def test_explicit_second_person_criticism_still_triggers_fast_path(self):
        for text in ("别这么说", "别这样说", "你这样说话好尴尬", "你这个语气好油腻",
                     "你说话好尴尬", "说话好尴尬", "你说话怎么这么怪", "说话怎么这么怪",
                     "你吵死了", "说话吵死了", "别学我这样说", "不像你", "正常说话", "别夹", "别装"):
            with self.subTest(text=text):
                self.assertEqual(feedback.classify(text), "negative")

    def test_structured_feedback_enforces_whitelist_and_demotes_after_threshold(self):
        foreign_scope = digest(ScopeRef(INSTALLATION, "onebot", ScopeKind.PRIVATE, "other",
                                        "bot-a", "login-a", "conv-b", "sess-b"))
        foreign_signal = "expression-run:pc37:foreign:0"
        self._seed_rule(foreign_scope, run_id="expression-run:pc37-foreign", signal_id=foreign_signal)

        with self.runtime.transaction() as connection:
            r1 = feedback.apply_structured_feedback(
                connection, owner_key=self.owner_key, scope_key=self.scope_key,
                verdicts=(
                    {"signal_id": self.signal_id, "verdict": "negative"},
                    {"signal_id": self.signal_id, "verdict": "negative"},  # duplicate in same run -> bounded +1
                    {"signal_id": foreign_signal, "verdict": "negative"},  # foreign scope -> blocked
                    {"signal_id": "nonexistent-signal", "verdict": "negative"},
                ),
                source_run_id="self-review:run-1",
                at=NOW + timedelta(minutes=10),
            )
        self.assertEqual(r1, {"updated_rules": 1, "demoted_rules": 0})
        self.assertEqual(feedback.usage(self.runtime, self.owner_key, foreign_scope), {})

        with self.runtime.transaction() as connection:
            r2 = feedback.apply_structured_feedback(
                connection, owner_key=self.owner_key, scope_key=self.scope_key,
                verdicts=({"signal_id": self.signal_id, "verdict": "negative"},),
                source_run_id="self-review:run-2",
                at=NOW + timedelta(hours=1),
            )
        self.assertEqual(r2, {"updated_rules": 1, "demoted_rules": 1})
        self.assertEqual(
            self.runtime.read_one("SELECT state FROM expression_style_signals WHERE signal_id = ?",
                                  (self.signal_id,))["state"],
            "pending",
        )

    def test_self_review_parser_accepts_optional_rule_feedback(self):
        allowed = {"reply:a"}
        # Omitted rule_feedback remains backward compatible.
        plain = self_review.parse_output({"summary": "正常", "guidance": []}, allowed_evidence=allowed, now=NOW)
        self.assertEqual(plain.rule_feedback, ())
        # With rule_feedback, whitelisted signal_id is kept and unknown signal_id is dropped.
        with_fb = self_review.parse_output({
            "summary": "复盘",
            "guidance": [],
            "rule_feedback": [
                {"signal_id": self.signal_id, "verdict": "negative", "evidence_handle": "reply:a"},
                {"signal_id": "unknown-id", "verdict": "negative", "evidence_handle": "reply:a"},
            ],
        }, allowed_evidence=allowed, now=NOW, allowed_signal_ids={self.signal_id})
        self.assertEqual(len(with_fb.rule_feedback), 1)
        self.assertEqual(with_fb.rule_feedback[0].signal_id, self.signal_id)
        # Invalid evidence handle is dropped individually instead of rejecting the whole review.
        dropped_fb = self_review.parse_output({
            "summary": "复盘",
            "guidance": [],
            "rule_feedback": [
                {"signal_id": self.signal_id, "verdict": "negative", "evidence_handle": "reply:missing"},
            ],
        }, allowed_evidence=allowed, now=NOW, allowed_signal_ids={self.signal_id})
        self.assertEqual(dropped_fb.summary, "复盘")
        self.assertEqual(dropped_fb.rule_feedback, ())


class SelfReviewPiggybackEndToEndTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (self_review_profile("primary", max_output_tokens=512),)
        self.registry = FieldRegistry(
            version="pc37-self-review.v1",
            fields=configuration_fields(self.profiles),
        )

    async def test_self_review_piggybacks_rule_feedback_with_zero_extra_calls(self):
        self.model_behavior = lambda _env: _async_return(answered("好哒，知道啦～"))
        host = await self.start()
        app = host.application
        for idx in range(2):
            self.clock.advance(timedelta(minutes=5))
            batch = host.receive(self.event(f"turn-{idx}", text="别总用这个腔调说话啦", at=self.clock.now())).unwrap()
            self.advance(app)
            await self.done(app, batch)
        context = self.context(app, batch)
        app.state_maintenance.bind(context, "原角色人设")

        owner_key = digest(app.role_self_review_evidence.receipts.life.owner(context))
        scope_key = digest(context.scope)
        signal_id = "expression-run:e2e:signal:0"
        with app.runtime.transaction() as connection:
            connection.execute(
                """INSERT INTO expression_style_runs
                   (run_id, owner_key, scope_key, sample_json, material_hash, summary, state, created_at, decided_at)
                   VALUES ('expression-run:e2e', ?, ?, '{}', 'h', 's', 'pending', ?, NULL)""",
                (owner_key, scope_key, stamp(self.clock.now())),
            )
            connection.execute(
                """INSERT INTO expression_style_signals
                   (signal_id, run_id, owner_key, scope_key, dimension, observation, proposal, confidence,
                    evidence_json, state, created_at, decided_at, decided_by, decision_key, ordinal)
                   VALUES (?, 'expression-run:e2e', ?, ?, 'diction', '句尾加波浪号', '句尾带～', 0.8,
                           '[]', 'adopted', ?, ?, 'operator', 'adopted', 0)""",
                (signal_id, owner_key, scope_key, stamp(self.clock.now()), stamp(self.clock.now())),
            )

        review_calls = []
        async def respond(envelope):
            if envelope.original.output_format != "role_self_review":
                return answered("好。")
            review_calls.append(envelope)
            payload = json.loads(envelope.original.context.materials[0].payload)
            self.assertIn("active_expression_rules", payload)
            handle = payload["review_window"]["handles"][0]
            return answered(encode({
                "summary": "复盘确认用户对句尾波浪号有轻微不满。",
                "guidance": [],
                "rule_feedback": [{
                    "signal_id": signal_id,
                    "verdict": "negative",
                    "evidence_handle": handle,
                }],
            }))
        self.model_behavior = respond
        report = await app.self_review.run(context, "原角色人设")
        self.assertEqual(report["state"], "succeeded", report)
        self.assertEqual(len(review_calls), 1)
        usage = feedback.usage(app.runtime, owner_key, scope_key)
        self.assertEqual(usage[signal_id]["negative_count"], 1)


async def _async_return(value):
    return value


class BusyGateInterruptibilityTests(unittest.TestCase):
    def _plan(self, *, title, detail="", presence="", planning=None):
        item = {
            "id": "plan-1", "revision": 1, "kind": "role_plan", "state": "accepted",
            "title": title, "detail": detail, "presence": presence,
            "schedule": {"anchor": NOW.isoformat(), "timezone_name": "UTC",
                         "frequency": "once", "interval": 1, "count": None, "fold": 0,
                         "gap_policy": "reject"},
            "duration_minutes": 90, "sources": [], "exceptions": {}, "accepted_by": [],
            "changed_by": {}, "reminder_id": None,
        }
        if planning is not None:
            item["planning"] = planning
        return (item,)

    def test_calendar_plan_parses_interruptibility_for_daily_and_intervention(self):
        job = {
            "mode": "daily", "slot": "daily:UTC:2026-10-08",
            "at": NOW, "end": NOW + timedelta(hours=8),
            "settings": {"planning_max_items": 6, "planning_timezone": "UTC"},
            "goal_refs": {}, "calendar_refs": {}, "existing": set(), "material": {"calendar": ()},
        }
        accepted, rejected = parse_planning_output(json.dumps({"items": [
            {"title": "去图书馆整理画册", "start": (NOW + timedelta(minutes=10)).isoformat(),
             "minutes": 60, "detail": "专心整理资料", "interruptibility": "busy"},
            {"title": "午后喝咖啡发呆", "start": (NOW + timedelta(hours=2)).isoformat(),
             "minutes": 45, "detail": "边看手机边喝咖啡", "interruptibility": "free"},
        ]}, ensure_ascii=False), job)
        self.assertEqual(rejected, ())
        self.assertEqual(accepted[0][1]["interruptibility"], "busy")
        self.assertEqual(accepted[1][1]["interruptibility"], "free")

        # Intervention create supports interruptibility too.
        int_job = {**job, "mode": "intervention"}
        changes, int_rejected = parse_planning_output(json.dumps({"changes": [{
            "action": "create", "title": "看牙医",
            "start": (NOW + timedelta(minutes=30)).isoformat(), "minutes": 60,
            "detail": "口腔科复诊不方便看手机", "interruptibility": "busy",
        }]}, ensure_ascii=False), int_job)
        self.assertEqual(int_rejected, ())
        self.assertEqual(changes[0]["interruptibility"], "busy")
        changes, rejected = parse_planning_output(json.dumps({"changes": [{
            "action": "create", "title": "毕业答辩", "detail": "现场讲解",
            "start": (NOW + timedelta(minutes=30)).isoformat(), "minutes": 60,
            "interruptibility": "do_not_disturb",
        }]}), int_job)
        self.assertEqual(rejected, ())
        self.assertEqual(changes[0]["interruptibility"], "do_not_disturb")

    def test_busy_gate_prefers_structured_interruptibility_and_preserves_bypasses(self):
        settings = busy_gate.Settings.from_values({**busy_gate.DEFAULTS, "busy_reply_gate_enabled": True})
        # 1. No busy keyword ("去图书馆整理画册" / "看牙医" / "毕业答辩"), structured busy -> busy!
        for title in ("去图书馆整理画册", "看牙医", "毕业答辩"):
            ctx = busy_gate.busy_context(
                self._plan(title=title, planning={"mode": "daily", "interruptibility": "busy"}),
                now=NOW, settings=settings,
            )
            self.assertTrue(ctx["busy"], title)
        # 2. Has exclude word ("吃饭") AND busy word ("开会"), structured busy overrides exclusion -> busy!
        ctx_eat_meet = busy_gate.busy_context(
            self._plan(title="边吃饭边开会", planning={"mode": "daily", "interruptibility": "busy"}),
            now=NOW, settings=settings,
        )
        self.assertTrue(ctx_eat_meet["busy"])
        dnd = busy_gate.busy_context(
            self._plan(title="毕业答辩", planning={"interruptibility": "do_not_disturb"}),
            now=NOW, settings=settings)
        self.assertEqual(dnd["reason"], "schedule_do_not_disturb")
        self.assertTrue(dnd["busy"])
        # 3. Has busy word ("开会"), structured free overrides keyword -> NOT busy!
        ctx_free = busy_gate.busy_context(
            self._plan(title="轻松茶话会开会聊天", planning={"mode": "daily", "interruptibility": "free"}),
            now=NOW, settings=settings,
        )
        self.assertFalse(ctx_free["busy"])
        # 4. Legacy/manual plan without interruptibility falls back to user-configured keywords when set.
        legacy_settings = busy_gate.Settings.from_values({
            **busy_gate.DEFAULTS,
            "busy_reply_gate_enabled": True,
            "busy_activity_keywords": '["会议"]',
            "busy_urgent_keywords": '["救命"]',
        })
        ctx_legacy = busy_gate.busy_context(self._plan(title="项目会议"), now=NOW, settings=legacy_settings)
        self.assertTrue(ctx_legacy["busy"])
        # 5. Deterministic urgent/command/management bypasses ALWAYS remain 0.0!
        for text in ("救命，我受伤了", "/状态", "陪伴设置"):
            self.assertEqual(
                busy_gate.defer_seconds(legacy_settings, now=NOW, busy=ctx_eat_meet, text=text),
                0.0, text,
            )


class ProactiveDanglingJudgeTests(unittest.TestCase):
    def _job(self, *, last_reply_at="2026-11-01T10:20:05+00:00", last_input_at="2026-11-01T10:19:00+00:00"):
        return SimpleNamespace(
            last_reply={"observed_at": last_reply_at},
            interaction={"last_input_at": last_input_at},
        )

    def test_natural_standalone_openers_are_no_longer_falsely_killed(self):
        natural_openers = (
            ("对了，刚看到一只橘猫",),
            ("啊！外面突然下太阳雨了",),
            ("嗯...刚烤好的吐司好香",),
            ("那家新开的甜品店今天打折",),
            ("还有件事想告诉你",),
            ("对哦，今天降温记得加衣服",),
        )
        for segments in natural_openers:
            with self.subTest(segments=segments):
                self.assertFalse(ProactiveContacts._dangling_after_own_reply(self._job(), segments))

    def test_unambiguous_self_continuations_are_still_blocked_deterministically(self):
        dangling_cases = (
            ("哦？", "照这么数下去", "四碳糖、三碳糖……"),
            ("嗯，照这么说下去",),
            ("接着刚才的话题",),
            ("按你刚才说的",),
            ("顺着刚才聊的",),
            ("所以呢？",),
            ("然后呢",),
        )
        for segments in dangling_cases:
            with self.subTest(segments=segments):
                self.assertTrue(ProactiveContacts._dangling_after_own_reply(self._job(), segments))

    def test_persona_judge_supports_dangling_category_and_awaiting_flag(self):
        self.assertIn("dangling", REVIEW_CATEGORIES)
        decision, score, reason, category, revision = judge_output(
            '{"decision":"drop","score":18,"category":"dangling","reason":"孤立顺着自己上一句继续接话"}'
        )
        self.assertEqual((decision, score, category, revision), ("drop", 18, "dangling", None))
        self.assertIn("孤立", reason)

        # judge_request surfaces awaiting_user_reply=True in draft payload.
        context = SimpleNamespace(
            actor=SimpleNamespace(
                principal=AuthenticatedHostPrincipal(
                    INSTALLATION, "host-a", "onebot", "native-user-1",
                    bot_id=SCOPE.bot_id, account_id=SCOPE.account_id,
                ),
            ),
            scope=SCOPE,
            role_binding=RoleBinding(SCOPE, ROLE, 1),
        )
        req = judge_request({
            "context": context, "purpose": next(iter(PURPOSES)), "body": "照这么说下去...",
            "at": stamp(NOW), "local": {"local_now": stamp(NOW), "local_time": "20:00", "period": "晚上", "weekday": "周四"},
            "confidence": 0.8, "note": "", "role_instruction": "人设", "observed_at": NOW,
            "cause_id": "cause-1", "awaiting_user_reply": True,
        })
        draft_payload = json.loads(req.context.materials[0].payload)
        self.assertTrue(draft_payload["awaiting_user_reply"])


if __name__ == "__main__":
    unittest.main()
