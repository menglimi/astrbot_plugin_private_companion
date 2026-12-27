"""Pure-domain regression tests for proactive epistemic/action boundaries and timing intelligence."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import unittest
from zoneinfo import ZoneInfo

from companion_v2.configuration.registry import FieldRegistry
from companion_v2.conversation.flow import ConversationPolicy
from companion_v2.model_gateway.routing import configuration_fields
from companion_v2.proactive.cadence import analyze_recent_cadence
from companion_v2.proactive.configuration import GROUP, configuration_fields as proactive_config_fields
from companion_v2.proactive.greetings import (
    GreetingContactEvents,
    LATE_NIGHT_MORNING_GRACE_MINUTES,
)
from companion_v2.proactive.persona_judge import (
    JUDGE_DIALOGUE_MAX_CHARS,
    JUDGE_DIALOGUE_TURN_LIMIT,
    _slim_judge_dialogue,
)
from companion_v2.proactive.prompts import _recent_timing
from companion_v2.proactive.reactive_continuation import (
    MAX_PROACTIVE_MOMENT_CHARS,
    ReactiveContinuationBuilder,
)
from companion_v2.proactive.service import persona_judge_profile, plan_profile
from companion_v2.proactive.staged_prompts import plan_output
from companion_v2.role_work.state.continuity import normalize_life_lease
from companion_v2.system_prompts.background_rules import (
    CONTACT_PLAN_FORMAT,
    CONTACT_PLAN_GUIDANCE,
    PROACTIVE_JUDGE_GUIDANCE,
)
from tests.contact_schedule_support import ContactScheduleFixture
from tests.proactive_support import ContactFixture
from tests.test_role_tool_loop import answered


class EpistemicAndTemporalTelemetryTests(unittest.TestCase):
    def test_recent_timing_emits_crossed_local_day_crossed_overnight_and_gap_band(self):
        shanghai = ZoneInfo("Asia/Shanghai")

        # 1. Overnight cross-midnight sleep gap: 23:30 -> next day 08:00 (8.5h)
        last_night = datetime(2026, 12, 26, 23, 30, tzinfo=shanghai)
        next_morning = datetime(2026, 12, 27, 8, 0, tzinfo=shanghai)
        t_overnight = _recent_timing(
            ({"role": "user", "received_at": last_night.isoformat()},),
            (),
            None,
            next_morning,
            timezone_name="Asia/Shanghai",
        )
        self.assertTrue(t_overnight["crossed_local_day"])
        self.assertTrue(t_overnight["crossed_overnight"])
        self.assertEqual(t_overnight["dialogue_gap_band"], "overnight")

        # 2. Same-calendar-date late-night sleep gap: 01:30 -> 08:30 (7h)
        late_night = datetime(2026, 12, 27, 1, 30, tzinfo=shanghai)
        morning_same_day = datetime(2026, 12, 27, 8, 30, tzinfo=shanghai)
        t_late_sleep = _recent_timing(
            ({"role": "user", "received_at": late_night.isoformat()},),
            (),
            None,
            morning_same_day,
            timezone_name="Asia/Shanghai",
        )
        self.assertFalse(t_late_sleep["crossed_local_day"])
        self.assertTrue(t_late_sleep["crossed_overnight"])
        self.assertEqual(t_late_sleep["dialogue_gap_band"], "overnight")

        # 3. Same-day fresh / short / medium / long bands
        base = datetime(2026, 12, 27, 10, 0, tzinfo=shanghai)
        for delta_min, expected_band in ((15, "fresh"), (60, "short"), (180, "medium"), (780, "long")):
            t_band = _recent_timing(
                ({"role": "user", "received_at": base.isoformat()},),
                (),
                None,
                base + timedelta(minutes=delta_min),
                timezone_name="Asia/Shanghai",
            )
            self.assertEqual(t_band["dialogue_gap_band"], expected_band, f"delta={delta_min}")

    def test_moment_tail_surfaces_overnight_and_preserves_3x36_avoid_bans(self):
        tail = ReactiveContinuationBuilder.build_proactive_moment_tail(
            local_weekday="周日",
            local_time="08:30",
            minutes_since_latest_dialogue=510,
            crossed_overnight=True,
            crossed_local_day=True,
            dialogue_gap_band="overnight",
            angle="分享窗外刚晴下来的阳光",
            avoid=(
                "不要再提楼下那家生煎店以及下楼买早饭",
                "不要猜测或断言对方现在是否还在身边",
                "不要盘问对方是否已经到达图书馆了",
            ),
        )
        self.assertLessEqual(len(tail), MAX_PROACTIVE_MOMENT_CHARS)
        self.assertIn("已跨夜", tail)
        self.assertIn("不要再提楼下那家生煎店以及下楼买早饭", tail)
        self.assertIn("不要猜测或断言对方现在是否还在身边", tail)
        self.assertIn("不要盘问对方是否已经到达图书馆了", tail)

        # dialogue_gap_band alone also drives boundary cues when crossed_overnight / gap_note are omitted.
        band_overnight = ReactiveContinuationBuilder.build_proactive_moment_tail(
            local_weekday="周日",
            local_time="08:30",
            dialogue_gap_band="overnight",
            angle="早安",
        )
        self.assertIn("已跨夜", band_overnight)
        band_long = ReactiveContinuationBuilder.build_proactive_moment_tail(
            local_weekday="周日",
            local_time="20:30",
            dialogue_gap_band="long",
            angle="晚间随口一聊",
        )
        self.assertIn("隔较久", band_long)

    def test_moment_tail_full_budget_stress_always_preserves_avoid_vetoes_over_scene_decoration(self):
        veto_1 = "先别去楼下那家生煎店，用户刚刚明确叫停了这个出门提议"[:36]
        veto_2 = "不要猜测或断言对方现在是否已经醒来或是否就在身边陪伴"[:36]
        veto_3 = "不要盘问对方现在有没有到达图书馆或路上进展如何呀"[:36]
        tail = ReactiveContinuationBuilder.build_proactive_moment_tail(
            local_weekday="周日",
            local_time="08:30",
            minutes_since_latest_dialogue=510,
            crossed_overnight=True,
            crossed_local_day=True,
            role_local_time="09:30",
            role_period="上午",
            angle="窗外刚刚放晴，顺手分享一下书桌边晒到的暖光和刚泡好的一杯大吉岭红茶，再顺便聊聊昨天提到的那本老书" * 2,
            role_state={
                "location": "窗边书房阳光很好的木桌旁",
                "busy": "刚收拾完谱架准备泡茶歇一会儿",
                "mood": "轻松惬意带点刚睡醒的慵懒",
            },
            facts=("外面刚放晴，阳光晒在书桌上很暖和", "昨天刚聊到一本很有意思的推理小说"),
            avoid=(veto_1, veto_2, veto_3),
            posture="share_thought",
            body_chars_limit=45,
            voice_available=True,
            always_voice=False,
            allow_split=True,
            emotional_spill_hint="心里还留着昨晚聊完天后的温柔余温",
            external_scene_hint="刚一起听完一张黑胶唱片（基调：安宁）",
        )
        self.assertLessEqual(len(tail), MAX_PROACTIVE_MOMENT_CHARS)
        self.assertTrue(tail.startswith("<proactive_moment>\n"))
        self.assertTrue(tail.endswith("\n</proactive_moment>"))
        # Safety-critical user vetoes MUST survive 100% verbatim even under full-budget saturation!
        self.assertIn(veto_1, tail)
        self.assertIn(veto_2, tail)
        self.assertIn(veto_3, tail)
        self.assertIn("已跨夜", tail)
        self.assertIn("[[PC_SKIP]]", tail)

    def test_moment_tail_preserves_avoid_veto_even_under_ultra_tight_max_chars_120(self):
        tail = ReactiveContinuationBuilder.build_proactive_moment_tail(
            local_weekday="星期一",
            local_time="08:30",
            minutes_since_latest_dialogue=720,
            crossed_overnight=True,
            crossed_local_day=True,
            dialogue_gap_band="overnight_reset",
            angle="顺便问一下今天要不要去新开的咖啡馆逛逛",
            role_state={"location": "客厅窗边", "mood": "轻松"},
            facts=("外面天气放晴",),
            avoid=("先别去咖啡馆",),
            max_chars=120,
        )
        self.assertLessEqual(len(tail), 120)
        self.assertTrue(tail.startswith("<proactive_moment>\n"))
        self.assertTrue(tail.endswith("\n</proactive_moment>"))
        self.assertIn("先别去咖啡馆", tail)
        self.assertIn("[[PC_SKIP]]", tail)

    def test_context_parity_and_three_universal_epistemic_rules(self):
        fields = {f.field_id: f for f in proactive_config_fields()}
        self.assertEqual(fields[f"{GROUP}.planning_history_material_limit"].default, 8)
        self.assertEqual(JUDGE_DIALOGUE_TURN_LIMIT, 12)
        self.assertGreaterEqual(JUDGE_DIALOGUE_MAX_CHARS, 3200)

        # Judge slim dialogue retains up to 12 recent turns
        dialogue = tuple({"role": "user" if i % 2 == 0 else "assistant", "text": f"turn-{i}"} for i in range(15))
        slimmed = _slim_judge_dialogue(dialogue)
        self.assertEqual(len(slimmed), 12)
        self.assertEqual(slimmed[0]["text"], "turn-3")

        # Location-polling example removed from [可顺口猜问]
        self.assertNotIn("到家了吗", PROACTIVE_JUDGE_GUIDANCE)

        # All 3 epistemic & action-boundary principles present in Stage 1 & Judge
        for text in (CONTACT_PLAN_GUIDANCE, PROACTIVE_JUDGE_GUIDANCE):
            self.assertIn("不在身边", text)
            self.assertIn("查行踪", text)
            self.assertIn("叫停", text)
        self.assertIn("defer_minutes", CONTACT_PLAN_GUIDANCE)
        self.assertIn("defer_minutes", CONTACT_PLAN_FORMAT)

        # Question-ban directive in cadence explicitly forbids flipping questions into declarative presence assertions
        telemetry = analyze_recent_cadence(
            (
                {"text": "今天忙吗？"},
                {"text": "晚上想吃什么？"},
            ),
            purpose="chat",
        )
        self.assertTrue(telemetry.forbid_question_ending)
        self.assertTrue(any("未核实结论" in d for d in telemetry.directives))

    def test_life_lease_cancellation_normalizes_to_done(self):
        self.assertEqual(normalize_life_lease({"cancelled": True}), {"done": True})
        self.assertEqual(normalize_life_lease({"cancel": True}), {"done": True})
        self.assertEqual(normalize_life_lease({"done": True}), {"done": True})

    def test_plan_output_validates_optional_defer_minutes_strictly(self):
        # Valid skip with defer_minutes
        skipped = plan_output(
            json.dumps(
                {
                    "decision": "skip",
                    "decision_confidence": 0.9,
                    "skip_reason": "no_natural_opening",
                    "defer_minutes": 45,
                }
            )
        )
        self.assertEqual(skipped["defer_minutes"], 45)

        # Backward compatible skip without defer_minutes
        legacy_skip = plan_output(
            '{"decision":"skip","decision_confidence":0.9,"skip_reason":"repetitive"}'
        )
        self.assertNotIn("defer_minutes", legacy_skip)

        # Zero / empty / None defer_minutes on skip treated as unset (never crashes)
        for unset_val in (0, 0.0, None, ""):
            parsed = plan_output(
                json.dumps(
                    {
                        "decision": "skip",
                        "decision_confidence": 0.9,
                        "skip_reason": "no_natural_opening",
                        "defer_minutes": unset_val,
                    }
                )
            )
            self.assertNotIn("defer_minutes", parsed)

        # Out-of-bounds numeric and clean integer floats clamp to [15, 180] instead of raising
        for raw_val, expected in ((5, 15), (14, 15), (30.0, 30), (240, 180), (999.0, 180)):
            parsed = plan_output(
                json.dumps(
                    {
                        "decision": "skip",
                        "decision_confidence": 0.9,
                        "skip_reason": "no_natural_opening",
                        "defer_minutes": raw_val,
                    }
                )
            )
            self.assertEqual(parsed["defer_minutes"], expected)

        # Booleans, non-numeric strings, negative numbers, and fractional floats still rejected
        for bad in (True, False, "30", -10, 30.5):
            with self.assertRaises(ValueError):
                plan_output(
                    json.dumps(
                        {
                            "decision": "skip",
                            "decision_confidence": 0.9,
                            "skip_reason": "no_natural_opening",
                            "defer_minutes": bad,
                        }
                    )
                )

        # Empty / zero / null defer_minutes on send cleanly ignored (common LLM placeholder)
        for send_zero in (0, 0.0, None, ""):
            sent = plan_output(
                json.dumps(
                    {
                        "decision": "send",
                        "decision_confidence": 0.85,
                        "angle": "聊天气",
                        "facts": [],
                        "avoid": [],
                        "defer_minutes": send_zero,
                    }
                )
            )
            self.assertEqual(sent["decision"], "send")
            self.assertNotIn("defer_minutes", sent)

        # Non-zero or boolean defer_minutes on send still rejected
        for bad_send in (30, True, False):
            with self.assertRaises(ValueError):
                plan_output(
                    json.dumps(
                        {
                            "decision": "send",
                            "decision_confidence": 0.85,
                            "angle": "聊天气",
                            "facts": [],
                            "avoid": [],
                            "defer_minutes": bad_send,
                        }
                    )
                )


class LateNightMorningGraceAndDeferralTests(ContactFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (
            plan_profile("primary", max_output_tokens=160),
            persona_judge_profile("primary", max_output_tokens=100),
        )
        self.registry = FieldRegistry(version="epistemic-timing.v1", fields=configuration_fields(self.profiles))

    async def test_late_night_chat_enforces_4h_morning_greeting_sleep_grace(self):
        app = await self.enabled()
        self.settings(
            app,
            {
                "enable_daily_greetings": True,
                "greeting_morning_window": "07:45-10:20",
                "greeting_idle_minutes": 30,
                "quiet_timezone": "Asia/Shanghai",
            },
        ).unwrap()
        ctx = self.contact_context()
        shanghai = ZoneInfo("Asia/Shanghai")
        greetings = GreetingContactEvents(app.proactive)

        # Late-night chat at 04:30 CST -> 07:45 CST (3h15m later) MUST be held by sleep grace
        late_input = datetime(2026, 12, 27, 4, 30, tzinfo=shanghai).astimezone(timezone.utc)
        early_morning = datetime(2026, 12, 27, 7, 45, tzinfo=shanghai).astimezone(timezone.utc)
        prefs_early = self.preferences(app, ctx, early_morning)
        interaction = {"last_input_at": late_input.isoformat()}
        self.assertIsNone(greetings.select(ctx, prefs_early, early_morning, interaction=interaction))

        # At 08:30 CST (exact 4h = LATE_NIGHT_MORNING_GRACE_MINUTES elapsed) -> allowed cleanly
        after_grace = late_input + timedelta(minutes=LATE_NIGHT_MORNING_GRACE_MINUTES)
        prefs_after = self.preferences(app, ctx, after_grace)
        selected = greetings.select(ctx, prefs_after, after_grace, interaction=interaction)
        self.assertIsNotNone(selected)
        self.assertIn("不替对方猜位置", selected[1][0].thought.summary)

        # Normal pre-midnight evening chat (22:00 previous day) is NOT blocked at 07:45 CST
        evening_input = datetime(2026, 12, 26, 22, 0, tzinfo=shanghai).astimezone(timezone.utc)
        selected_normal = greetings.select(
            ctx, prefs_early, early_morning, interaction={"last_input_at": evening_input.isoformat()}
        )
        self.assertIsNotNone(selected_normal)

    async def test_stage1_defer_minutes_holds_voluntary_retry_and_clears_on_user_input(self):
        app = await self.enabled()
        self.settings(app, {"compose_protocol": "reactive_continuation_v2"}).unwrap()
        ctx = self.contact_context()

        async def defer_plan(envelope):
            self.assertEqual(envelope.original.output_format, "proactive_plan")
            return answered(
                json.dumps(
                    {
                        "decision": "skip",
                        "decision_confidence": 0.9,
                        "skip_reason": "no_natural_opening",
                        "defer_minutes": 45,
                    }
                )
            )

        self.model_behavior = defer_plan
        opp = self.opportunity("premature-after-closure")
        task = (await self.contact(app, opp)).unwrap().task
        self.assertEqual(len(self.called), 1)
        saved = json.loads(
            self.runtime.read_one(
                "SELECT record_json FROM proactive_contacts WHERE task_id = ?",
                (task.task_id,),
            )["record_json"]
        )
        self.assertEqual(saved["defer_minutes"], 45)
        self.assertIn("defer_until", saved)

        # 20 minutes later -> voluntary slot is cleanly held by plan_defer_cooldown
        voluntary_origin = {"slot": "ordinary"}
        cd_active = app.proactive.skip_cooldown_state(
            ctx,
            purpose="chat",
            automatic_origin=voluntary_origin,
            at=self.clock.now() + timedelta(minutes=20),
        )
        self.assertIsNotNone(cd_active)
        self.assertEqual(cd_active["gate"], "plan_defer_cooldown")

        # Urgent official alert is NEVER blocked by plan_defer_cooldown
        cd_alert = app.proactive.skip_cooldown_state(
            ctx,
            purpose="environment",
            automatic_origin={"official_alert_event": {"id": "a1"}},
            at=self.clock.now() + timedelta(minutes=20),
        )
        self.assertIsNone(cd_alert)

        # 46 minutes later -> deferral window has expired cleanly
        cd_expired = app.proactive.skip_cooldown_state(
            ctx,
            purpose="chat",
            automatic_origin=voluntary_origin,
            at=self.clock.now() + timedelta(minutes=46),
        )
        self.assertIsNone(cd_expired)

    async def test_plan_defer_cooldown_clears_on_cross_platform_linked_peer_input(self):
        from companion_v2.conversation.native_turns import _private_window, note_private_window_input
        from companion_v2.foundation.refs import ScopeKind, ScopeRef
        from companion_v2.relationships.account_links import PrivateAccountLinks
        from companion_v2.relationships.account_link_delivery import PrivateAccountDelivery

        app = await self.enabled()
        self.settings(app, {"compose_protocol": "reactive_continuation_v2"}).unwrap()
        qq_ctx = self.contact_context()
        wx_scope = ScopeRef(
            qq_ctx.scope.installation_id,
            "wechat",
            ScopeKind.PRIVATE,
            "u-wx-1",
            "b-wx-1",
            "a-wx-1",
            "c-wx-1",
            "s-wx-1",
        )
        from dataclasses import replace as dc_replace
        wx_ctx = dc_replace(
            qq_ctx,
            role_binding=dc_replace(qq_ctx.role_binding, scope=wx_scope),
            audience=dc_replace(qq_ctx.audience, scope=wx_scope),
        )
        links = PrivateAccountLinks(self.runtime)
        links.configure(
            qq_ctx,
            (qq_ctx, wx_ctx),
            persona_id="persona",
            expected_revision=links.read()["revision"],
            share_context=False,
            operation_key="defer-xplat-link",
            operator_id="admin",
            at=self.clock.now(),
            proactive={"mode": "off", "preferred": None},
        )
        by_key = {(c.scope.platform, c.scope.native_scope_id): c for c in (qq_ctx, wx_ctx)}
        app.private_account_link_persona = lambda _m: "persona"
        router = PrivateAccountDelivery(
            app,
            lambda m: by_key[(m["platform"], m["native_account_id"])],
        )
        app.outbound.private_account_router = router
        if getattr(app, "contact_schedule", None) is not None:
            app.contact_schedule.bind_linked_planning_peers(router.planning_peers)

        async def defer_plan(_envelope):
            return answered(json.dumps({
                "decision": "skip",
                "decision_confidence": 0.9,
                "skip_reason": "no_natural_opening",
                "defer_minutes": 45,
            }))

        self.model_behavior = defer_plan
        await self.contact(app, self.opportunity("xplat-defer-clear"))
        check_at = self.clock.now() + timedelta(minutes=10)
        self.assertIsNotNone(
            app.proactive.skip_cooldown_state(
                qq_ctx, purpose="chat", automatic_origin={"slot": "ordinary"}, at=check_at,
            )
        )
        # Peer-aware deferral: linked sibling WeChat ALSO honors QQ's active plan_defer_cooldown!
        wx_cd = app.proactive.skip_cooldown_state(
            wx_ctx, purpose="chat", automatic_origin={"slot": "ordinary"}, at=check_at,
        )
        self.assertIsNotNone(wx_cd)
        self.assertEqual(wx_cd["gate"], "plan_defer_cooldown")
        # Fresh user input on linked sibling WeChat platform immediately clears plan_defer_cooldown!
        note_private_window_input(
            self.runtime,
            _private_window(wx_scope),
            self.clock.now() + timedelta(minutes=5),
        )
        self.assertIsNone(
            app.proactive.skip_cooldown_state(
                wx_ctx, purpose="chat", automatic_origin={"slot": "ordinary"}, at=check_at,
            )
        )
        self.assertIsNone(
            app.proactive.skip_cooldown_state(
                qq_ctx, purpose="chat", automatic_origin={"slot": "ordinary"}, at=check_at,
            )
        )


class PromisedCallbackPostMemoVerificationTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (
            plan_profile("primary", max_output_tokens=160),
            persona_judge_profile("primary", max_output_tokens=100),
        )
        self.registry = FieldRegistry(version="callback-verify.v1", fields=configuration_fields(self.profiles))

    async def test_post_memo_user_reply_flags_veto_verification_for_stage1(self):
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        self.settings(
            app,
            {
                "enabled": True,
                "automatic_enabled": True,
                "compose_protocol": "reactive_continuation_v2",
                "idle_seconds": 3600,
                "chat.enabled": False,
            },
        ).unwrap()
        context = self.contact_context()
        batch = host.receive(self.event("errand-origin", text="有点饿了")).unwrap()
        await self.done(app, batch)

        receipt = app.agenda.register_promised_open_loop(
            context,
            activity="下楼买点吃的",
            delay_minutes=15,
            observed_at=self.clock.now(),
            turn_id="turn-errand-1",
            timezone_name="Asia/Shanghai",
        ).unwrap()

        # User vetoes after memo creation ("先别去了，外面在下雨")
        self.clock.advance(timedelta(seconds=30))
        veto_batch = host.receive(self.event("errand-veto", text="先别去了，外面在下雨")).unwrap()
        await self.done(app, veto_batch)

        # At due time (+15m), open-loop candidate carries post_memo_user_reply=True & explicit veto guard
        self.clock.advance(timedelta(minutes=15))
        row = self.runtime.read_one(
            """SELECT f.sequence, b.* FROM conversation_flows f
               JOIN conversation_batches b ON b.batch_id = f.batch_id
               WHERE f.route_key = ?
               ORDER BY f.sequence DESC LIMIT 1""",
            (context.scope.key,),
        )
        plan = app.contact_schedule._plan(row, self.clock.now())
        self.assertIsNotNone(plan)
        opportunity, intents, origin = plan[1], plan[2], plan[4]
        self.assertTrue(origin["open_loop_event"].get("post_memo_user_reply"))
        self.assertIn("叫停、暂缓或改主意", intents[0].thought.summary)

        # Activation + Stage 1 sees user veto ("先别去了") and cleanly skips before Stage 2 ever speaks!
        async def veto_plan(envelope):
            self.assertEqual(envelope.original.output_format, "proactive_plan")
            return answered(
                json.dumps(
                    {
                        "decision": "skip",
                        "decision_confidence": 0.94,
                        "skip_reason": "respect_user_boundary",
                    }
                )
            )

        self.model_behavior = veto_plan
        sent_before = len(self.sent)
        prepared_act = app.contact_schedule._prepare_activation_sync(row, plan, self.clock.now())
        self.assertIsNotNone(prepared_act)
        await app.contact_schedule._run(prepared_act[0])
        await self.until(lambda: bool(self.contacts(app)) or app.state == "faulted")
        self.assertEqual(app.state, "running", app.failure_code)
        self.assertEqual(len(self.contact_calls()), 1)
        self.assertEqual(self.contact_calls()[0].original.output_format, "proactive_plan")
        self.assertEqual(len(self.sent), sent_before)

    def test_morning_sleep_grace_handles_naive_iso_last_input_without_type_error(self):
        from types import SimpleNamespace
        from zoneinfo import ZoneInfo
        from companion_v2.proactive.greetings import GreetingContactEvents

        greetings = GreetingContactEvents(SimpleNamespace(runtime=None))
        prefs = SimpleNamespace(values={"quiet_timezone": "Asia/Shanghai"})
        marker = {"kind": "day_anchor", "anchor": "morning_greeting"}
        # Naive ISO timestamp at 04:00 local time should hold at 07:30 (+3.5h) and allow at 08:05 (+4h05m) without TypeError.
        early_at = datetime(2026, 4, 6, 7, 30, tzinfo=ZoneInfo("Asia/Shanghai")).astimezone(timezone.utc)
        later_at = datetime(2026, 4, 6, 8, 5, tzinfo=ZoneInfo("Asia/Shanghai")).astimezone(timezone.utc)
        naive_interaction = {"last_input_at": "2026-04-06T04:00:00"}
        self.assertFalse(greetings._morning_sleep_grace_ok(prefs, early_at, naive_interaction, marker))
        self.assertTrue(greetings._morning_sleep_grace_ok(prefs, later_at, naive_interaction, marker))

    def test_skip_with_optional_avoid_accepted_in_plan_output_and_contact_output(self):
        """Vetoed callbacks emitting skip + avoid MUST NOT crash either plan_output() or single-stage contact_output()."""
        from companion_v2.proactive.prompts import contact_output
        from companion_v2.proactive.staged_prompts import plan_output

        skip_plan = plan_output(
            '{"decision":"skip","decision_confidence":0.9,"skip_reason":"respect_user_boundary","avoid":["去生煎店"]}'
        )
        self.assertEqual(skip_plan["decision"], "skip")
        self.assertEqual(skip_plan["skip_reason"], "respect_user_boundary")
        self.assertEqual(skip_plan["avoid"], ["去生煎店"])

        # Empty avoid placeholder is still omitted cleanly.
        skip_empty = plan_output(
            '{"decision":"skip","decision_confidence":0.9,"skip_reason":"respect_user_boundary","avoid":[]}'
        )
        self.assertNotIn("avoid", skip_empty)

        # Single-stage contact_output also tolerates optional bounded avoid on skip without raising.
        body, reaction = contact_output(
            '{"decision":"skip","text":"","decision_confidence":0.9,"skip_reason":"respect_user_boundary","avoid":["去生煎店"]}'
        )
        self.assertIsNone(body)
        self.assertIsNone(reaction)


if __name__ == "__main__":
    unittest.main()
