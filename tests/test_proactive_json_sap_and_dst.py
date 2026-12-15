"""Regression tests for proactive JSON SAP fallback, null/skip tolerance, corrupt history safety, and DST UTC windows."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import sqlite3
from types import SimpleNamespace as NS
import unittest
from zoneinfo import ZoneInfo

from companion_v2.configuration.registry import FieldRegistry
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind, ScopeRef
from companion_v2.model_gateway.routing import configuration_fields as model_routing_fields
from companion_v2.proactive.configuration import GROUP as PROACTIVE_GROUP, configuration_fields
from companion_v2.proactive.greetings import GreetingContactEvents
from companion_v2.proactive.persona_judge import PersonaJudge, judge_output
from companion_v2.proactive.preferences import ContactPreferences
from companion_v2.proactive.prompts import contact_output
from companion_v2.proactive.rhythm import ContactRhythm
from companion_v2.proactive.service import persona_judge_profile, plan_profile
from companion_v2.proactive.staged_prompts import plan_output, write_output
from tests.proactive_support import ContactFixture
from tests.test_role_tool_loop import answered


UTC = timezone.utc


class _StubContext:
    def __init__(self, key: str = "ctx-proactive-dst"):
        self.key = key
        self.scope = ScopeRef(
            "inst-dst", "onebot", ScopeKind.PRIVATE, "u-1", "bot-1", "acc-1", "conv-1", "sess-1"
        )


def _proactive_preferences(tz_name: str = "UTC", *, at: datetime | None = None, **overrides) -> ContactPreferences:
    values = {
        field.field_id.removeprefix(PROACTIVE_GROUP + "."): field.default
        for field in configuration_fields()
    }
    values.update({
        "enabled": True,
        "automatic_enabled": True,
        "quiet_enabled": False,
        "quiet_timezone": tz_name,
        "enable_daily_greetings": True,
        "greeting_morning_window": "07:45-10:20",
        "greeting_noon_window": "12:05-13:35",
        "greeting_evening_window": "20:10-21:20",
        "greeting_idle_minutes": 0,
        "allow_insomnia_night_message": True,
        "insomnia_night_start": "23:30",
        "insomnia_night_end": "03:30",
        "insomnia_night_daily_limit": 2,
        "insomnia_require_sleep_state": False,
        "greeting.enabled": True,
        "care.enabled": True,
        "chat.enabled": True,
    })
    values.update(overrides)
    return ContactPreferences(None, values, at or datetime(2026, 1, 1, tzinfo=UTC))


def _greeting_preferences(tz_name: str, **overrides) -> ContactPreferences:
    return _proactive_preferences(tz_name, **overrides)


class ProactiveContactOutputSapAndNullToleranceTests(unittest.TestCase):
    def test_contact_output_recovers_think_fenced_and_repaired_json_via_sap(self):
        think_fenced = (
            "<think>先检查上下文，不要强行打扰；但刚才约好了问候，可以发一句轻松的早安。</think>\n"
            "```json\n"
            '{"decision": "send", "text": "早呀，今天天气不错呢。", "reaction_intent": null, "voice_intent": null,}\n'
            "```"
        )
        self.assertEqual(contact_output(think_fenced), ("早呀，今天天气不错呢。", None))

        prose_multi_obj = (
            '内部草稿参考：{"draft_score": 0.9}\n'
            '最终结果：{"decision": "send", "text": "午休了吗？", "reaction_intent": "微笑", "poke_intent": null}'
        )
        # Prose around several objects is ambiguous; repair fails closed instead of guessing.
        with self.assertRaises(ValueError):
            contact_output(prose_multi_obj)

        with self.assertRaises(ValueError):
            contact_output("今天还是先不发消息了")

    def test_contact_output_ignores_none_optional_fields_on_send(self):
        payload = json.dumps({
            "decision": "send",
            "text": "刚泡了杯茶，想起你啦。",
            "reaction_intent": None,
            "image_prompt": None,
            "voice_intent": None,
            "voice_text": None,
            "poke_intent": None,
            "visual_scene_worthy": None,
            "image_subject_mode": None,
            "voice_worthy": None,
            "skip_reason": None,
            "decision_confidence": None,
        }, ensure_ascii=False)
        self.assertEqual(contact_output(payload), ("刚泡了杯茶，想起你啦。", None))
        # When require_confidence=True, explicit None confidence is still rejected.
        with self.assertRaises(ValueError):
            contact_output(payload, require_confidence=True)
        # Unknown keys are still rejected even when set to None.
        with self.assertRaises(ValueError):
            contact_output(json.dumps({"decision": "send", "text": "早呀", "unexpected_key": None}))

    def test_contact_output_skip_tolerates_false_null_empty_but_rejects_truthy_delivery_payloads(self):
        tolerated_skips = (
            {
                "decision": "skip",
                "text": "",
                "voice_intent": False,
                "poke_intent": False,
                "visual_scene_worthy": False,
                "voice_worthy": False,
            },
            {
                "decision": "skip",
                "text": "",
                "reaction_intent": "",
                "voice_text": "",
                "image_prompt": "",
                "image_subject_mode": "",
                "voice_intent": None,
                "poke_intent": None,
                "skip_reason": "no_natural_opening",
            },
            {
                "decision": "skip",
                "text": "",
                "reaction_intent": None,
                "voice_intent": False,
                "voice_text": None,
                "poke_intent": False,
                "visual_scene_worthy": None,
                "image_subject_mode": None,
                "voice_worthy": False,
                "decision_confidence": 0.2,
            },
        )
        for case in tolerated_skips:
            with self.subTest(case=case):
                self.assertEqual(contact_output(json.dumps(case, ensure_ascii=False)), (None, None))

        rejected_skips = (
            {"decision": "skip", "text": "还是发一句"},
            {"decision": "skip", "text": "", "voice_intent": True},
            {"decision": "skip", "text": "", "poke_intent": True},
            {"decision": "skip", "text": "", "visual_scene_worthy": True},
            {"decision": "skip", "text": "", "voice_worthy": True},
            {"decision": "skip", "text": "", "voice_text": "说句话"},
            {"decision": "skip", "text": "", "reaction_intent": "开心"},
            {"decision": "skip", "text": "", "image_prompt": "sunlit desk"},
            {"decision": "skip", "text": "", "image_subject_mode": "character"},
            {"decision": "skip", "text": "", "voice_intent": "false"},
        )
        for case in rejected_skips:
            with self.subTest(rejected=case):
                with self.assertRaises(ValueError):
                    contact_output(json.dumps(case, ensure_ascii=False))


class PersonaJudgeOutputSapAndNullToleranceTests(unittest.TestCase):
    def test_judge_output_recovers_think_and_fenced_json_and_normalizes_optional_nulls(self):
        raw = (
            "<think>草稿自然且符合关系阶段。</think>\n"
            "```json\n"
            '{"decision": "send", "score": 86, "reason": "语气自然不突兀", "category": null, "text": null,}\n'
            "```"
        )
        self.assertEqual(judge_output(raw), ("send", 86, "语气自然不突兀", None, None))

        # Non-rewrite with empty text string is tolerated and normalized to None.
        self.assertEqual(
            judge_output('{"decision":"drop","score":25,"reason":"刚刚聊过","category":"timing","text":""}'),
            ("drop", 25, "刚刚聊过", "timing", None),
        )
        # Non-rewrite with non-empty text is still rejected.
        with self.assertRaises(ValueError):
            judge_output('{"decision":"send","score":80,"reason":"ok","text":"多余正文"}')
        # Pure prose with no JSON object still fails.
        with self.assertRaises(ValueError):
            judge_output("我觉得可以发")

    def test_repair_fails_closed_instead_of_turning_a_drop_into_a_send(self):
        send = '{"decision": "send", "score": 90, "reason": "ok"}'
        # A decision quoted inside reasoning never outranks the visible answer.
        self.assertEqual(
            judge_output(f'<think>例如 {send}，但还是算了。</think>\n{{"decision": "drop", "score": 15, "reason": "太突兀",}}')[0],
            "drop")
        for raw in (
            f"<think>如果可以就 {send}；不，不发。</think>\n我觉得不该发。",  # visible prose only
            f"<think>也许 {send}？再想想",  # unclosed reasoning
            f'先想 {send}\n最终 {{"decision": "drop", "score": 10, "reason": "spam"}}',  # two answers
            '{"decision": "drop", "score": 1, "reason": "x", "decision": "send",}',  # duplicate key
            '{"meta": %s, "final": "drop' % send,  # nested answer in a truncated object
            '```json\n{"example": %s, "verdict": "drop"}\n```' % send,  # nested example
            "初稿 {'decision': 'send', 'score': 90, 'reason': 'ok'}\n最终 {'decision': 'drop', 'score': 10, 'reason': 'x'}",
            f"<thinking>也许 {send}</thinking>\n不发了。",
            f"也许 {send}\n</think>\n不发了。",  # orphan closing tag after a prefilled <think>
            "```json\n[%s]\n```" % send,  # an array is not an answer object
            '"example": %s, "verdict": "drop"}' % send,  # stray closing brace
            f'<think>分析</think>\n{{"decision": "drop", "score": 10, "reason": "x"}}\n</think>\n{send}',
            f"<think>草稿里有<think>标签</think>吗？{send}",  # nested reasoning tag
            f'<think>分析</thinking>\n{{"decision": "drop", "score": 10, "reason": "x"}}\n</think>\n{send}',  # mismatched close
        ):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                judge_output(raw)
        # Tags or braces inside a fenced answer's strings are left alone.
        self.assertEqual(
            judge_output('```json\n{"decision": "drop", "score": 10, "reason": "草稿泄露了</think>, }标签",}\n```'),
            ("drop", 10, "草稿泄露了</think>, }标签", None, None))
        # A fence written with CRLF line endings is still one wrapped answer.
        self.assertEqual(judge_output('```json\r\n{"decision": "drop", "score": 10, "reason": "x",}\r\n```')[0], "drop")
        # Truncated output is never completed into a cut-off message.
        for raw in ('{"decision": "send", "text": "我刚想跟你说', '{"decision": "send", "text": "嗨", "decision_confidence": 0.'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                contact_output(raw)


class CorruptHistoryRecordJsonToleranceTests(unittest.TestCase):
    def test_rhythm_and_persona_judge_tolerate_corrupt_or_non_dict_record_json(self):
        context = _StubContext("origin-corrupt-test")
        now = datetime(2026, 6, 15, 10, 0, tzinfo=UTC)
        preferences = _proactive_preferences(
            at=now,
            enable_proactive_burst=True,
            proactive_burst_max_messages=2,
            proactive_burst_gap_min_seconds=60,
            proactive_burst_gap_max_seconds=60,
            proactive_intensity_preset="custom",
        )

        for bad_json in ("{broken-json", "[]", "null", "123", None):
            with self.subTest(bad_json=bad_json):
                fake_row = {
                    "contact_id": "c-corrupt",
                    "origin_key": context.key,
                    "created_at": now.isoformat(),
                    "delivered_at": now.isoformat(),
                    "record_json": bad_json,
                }
                fake_runtime = NS(read_one=lambda *_a, **_kw: fake_row)
                rhythm = ContactRhythm(fake_runtime)
                self.assertIsNone(rhythm.last_contact(context))

                marker = {
                    "index": 1,
                    "limit": 2,
                    "gap_seconds": 60,
                    "opened_at": (now + timedelta(seconds=60)).isoformat(),
                    "expires_at": (now + timedelta(seconds=120)).isoformat(),
                    "origin_contact_id": "c-corrupt",
                }
                self.assertFalse(
                    rhythm.validate_burst(
                        context,
                        preferences,
                        marker,
                        now + timedelta(seconds=70),
                        interaction={"contacts_since_last_input": 1},
                    )
                )

                judge = PersonaJudge(fake_runtime)
                self.assertIsNone(judge.cached(context, "judge-sig", now, ttl_minutes=60, threshold=60))

    def test_persona_judge_withheld_tolerates_corrupt_record_json_in_real_sqlite(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        self.addCleanup(conn.close)
        conn.execute(
            """CREATE TABLE proactive_contacts (
                contact_id TEXT PRIMARY KEY NOT NULL,
                origin_key TEXT NOT NULL,
                record_json TEXT
            )"""
        )
        conn.executemany(
            "INSERT INTO proactive_contacts (contact_id, origin_key, record_json) VALUES (?, ?, ?)",
            [
                ("c-bad-1", "origin-1", "{not-json"),
                ("c-bad-2", "origin-1", "[]"),
                ("c-bad-3", "origin-1", None),
                (
                    "c-bad-judge",
                    "origin-1",
                    json.dumps({"decision": "judge_pending", "judge": "unexpected-string"}),
                ),
            ],
        )
        conn.commit()

        @contextmanager
        def _transaction():
            yield conn
            conn.commit()

        fake_runtime = NS(transaction=_transaction)
        judge = PersonaJudge(fake_runtime)
        self.assertFalse(judge.withheld("origin-1", "c-bad-1", "err", reason="corrupt"))
        self.assertFalse(judge.withheld("origin-1", "c-bad-2", "err", reason="corrupt"))
        self.assertFalse(judge.withheld("origin-1", "c-bad-3", "err", reason="corrupt"))
        self.assertTrue(judge.withheld("origin-1", "c-bad-judge", "err", reason="safe_override"))
        saved = json.loads(
            conn.execute(
                "SELECT record_json FROM proactive_contacts WHERE contact_id = ?",
                ("c-bad-judge",),
            ).fetchone()["record_json"]
        )
        self.assertEqual(saved["decision"], "skip")
        self.assertEqual(saved["judge"]["decision"], "drop")


class DstGreetingAndInsomniaWindowTests(unittest.TestCase):
    def _make_greetings(self, preferences: ContactPreferences) -> GreetingContactEvents:
        fake_runtime = NS(read_one=lambda *_a, **_kw: None)
        fake_contacts = NS(
            runtime=fake_runtime,
            preferences=NS(read=lambda _ctx, observed_at=None: Outcome.success(preferences)),
            task_id=lambda _ctx, _opp: "task-dst",
        )
        return GreetingContactEvents(fake_contacts)

    def test_europe_vienna_spring_forward_and_fall_back_nights_use_real_utc_spans(self):
        ctx = _StubContext("ctx-vienna")
        prefs = _greeting_preferences(
            "Europe/Vienna",
            insomnia_night_start="23:30",
            insomnia_night_end="03:30",
            insomnia_night_daily_limit=2,
        )
        greetings = self._make_greetings(prefs)

        # Spring forward: 2026-03-29 02:00 CET (+01:00) -> 03:00 CEST (+02:00) at 01:00Z.
        # Real UTC span: 2026-03-28 22:30Z .. 2026-03-29 01:30Z = 3 hours (1.5h per slot).
        spring_cases = (
            (datetime(2026, 3, 28, 22, 45, tzinfo=UTC), 0, datetime(2026, 3, 28, 22, 30, tzinfo=UTC), datetime(2026, 3, 29, 0, 0, tzinfo=UTC)),
            (datetime(2026, 3, 29, 0, 30, tzinfo=UTC), 1, datetime(2026, 3, 29, 0, 0, tzinfo=UTC), datetime(2026, 3, 29, 1, 30, tzinfo=UTC)),
            (datetime(2026, 3, 29, 1, 10, tzinfo=UTC), 1, datetime(2026, 3, 29, 0, 0, tzinfo=UTC), datetime(2026, 3, 29, 1, 30, tzinfo=UTC)),
        )
        for at, expected_slot, exp_open, exp_close in spring_cases:
            with self.subTest(case="vienna-spring", at=at.isoformat()):
                slot = greetings._insomnia_slot(ctx, prefs, at)
                self.assertIsNotNone(slot)
                opp, marker = slot
                self.assertEqual(marker["night_key"], "2026-03-28")
                self.assertEqual(marker["slot"], expected_slot)
                self.assertEqual((opp.opened_at, opp.expires_at), (exp_open, exp_close))
                self.assertTrue(opp.opened_at <= at < opp.expires_at)
                greetings.validate(ctx, marker, at)
        # Exactly at 03:30 CEST (01:30Z) the night window is closed.
        self.assertIsNone(greetings._insomnia_slot(ctx, prefs, datetime(2026, 3, 29, 1, 30, tzinfo=UTC)))

        # Fall back: 2026-10-25 03:00 CEST (+02:00) -> 02:00 CET (+01:00) at 01:00Z.
        # Real UTC span: 2026-10-24 21:30Z .. 2026-10-25 02:30Z = 5 hours (2.5h per slot).
        vienna = ZoneInfo("Europe/Vienna")
        fold0_instant = datetime(2026, 10, 25, 2, 15, tzinfo=vienna, fold=0).astimezone(UTC)  # 00:15Z
        fold1_instant = datetime(2026, 10, 25, 2, 15, tzinfo=vienna, fold=1).astimezone(UTC)  # 01:15Z
        self.assertEqual(fold0_instant, datetime(2026, 10, 25, 0, 15, tzinfo=UTC))
        self.assertEqual(fold1_instant, datetime(2026, 10, 25, 1, 15, tzinfo=UTC))
        for label, at, exp_slot, exp_open, exp_close in (
            ("pre-midnight", datetime(2026, 10, 24, 22, 0, tzinfo=UTC), 0, datetime(2026, 10, 24, 21, 30, tzinfo=UTC), datetime(2026, 10, 25, 0, 0, tzinfo=UTC)),
            ("fold0-0215-cest", fold0_instant, 1, datetime(2026, 10, 25, 0, 0, tzinfo=UTC), datetime(2026, 10, 25, 2, 30, tzinfo=UTC)),
            ("fold1-0215-cet", fold1_instant, 1, datetime(2026, 10, 25, 0, 0, tzinfo=UTC), datetime(2026, 10, 25, 2, 30, tzinfo=UTC)),
        ):
            with self.subTest(case="vienna-fall", label=label):
                slot = greetings._insomnia_slot(ctx, prefs, at)
                self.assertIsNotNone(slot)
                opp, marker = slot
                self.assertEqual(marker["night_key"], "2026-10-24")
                self.assertEqual(marker["slot"], exp_slot)
                self.assertEqual((opp.opened_at, opp.expires_at), (exp_open, exp_close))
                self.assertTrue(opp.opened_at <= at < opp.expires_at)
                greetings.validate(ctx, marker, at)

    def test_america_new_york_spring_and_fall_dst_nights_and_anchors_never_expire_early(self):
        ctx = _StubContext("ctx-ny")
        ny = ZoneInfo("America/New_York")
        prefs = _greeting_preferences(
            "America/New_York",
            insomnia_night_start="23:30",
            insomnia_night_end="03:30",
            insomnia_night_daily_limit=2,
        )
        greetings = self._make_greetings(prefs)

        # Spring forward: 2026-03-08 02:00 EST (-05:00) -> 03:00 EDT (-04:00) at 07:00Z.
        # Real UTC span: 2026-03-08 04:30Z .. 07:30Z = 3 hours (1.5h per slot).
        spring_at = datetime(2026, 3, 8, 7, 15, tzinfo=UTC)  # 03:15 EDT
        opp, marker = greetings._insomnia_slot(ctx, prefs, spring_at)
        self.assertEqual(marker["night_key"], "2026-03-07")
        self.assertEqual(marker["slot"], 1)
        self.assertEqual((opp.opened_at, opp.expires_at), (
            datetime(2026, 3, 8, 6, 0, tzinfo=UTC),
            datetime(2026, 3, 8, 7, 30, tzinfo=UTC),
        ))
        self.assertTrue(opp.opened_at <= spring_at < opp.expires_at)
        greetings.validate(ctx, marker, spring_at)

        # Fall back: 2026-11-01 02:00 EDT (-04:00) -> 01:00 EST (-05:00) at 06:00Z.
        # Real UTC span: 2026-11-01 03:30Z .. 08:30Z = 5 hours (2.5h per slot).
        at_fold0 = datetime(2026, 11, 1, 1, 15, tzinfo=ny, fold=0).astimezone(UTC)  # 05:15Z
        at_fold1 = datetime(2026, 11, 1, 1, 15, tzinfo=ny, fold=1).astimezone(UTC)  # 06:15Z
        self.assertEqual(at_fold0, datetime(2026, 11, 1, 5, 15, tzinfo=UTC))
        self.assertEqual(at_fold1, datetime(2026, 11, 1, 6, 15, tzinfo=UTC))

        opp0, marker0 = greetings._insomnia_slot(ctx, prefs, at_fold0)
        self.assertEqual(marker0["slot"], 0)
        self.assertEqual((opp0.opened_at, opp0.expires_at), (
            datetime(2026, 11, 1, 3, 30, tzinfo=UTC),
            datetime(2026, 11, 1, 6, 0, tzinfo=UTC),
        ))
        self.assertTrue(opp0.opened_at <= at_fold0 < opp0.expires_at)
        greetings.validate(ctx, marker0, at_fold0)

        # Previously failed at fold=1 (01:15 EST / 06:15Z) because wall-clock arithmetic
        # returned slot 0 expiring at 05:30Z (45 minutes in the past!).
        opp1, marker1 = greetings._insomnia_slot(ctx, prefs, at_fold1)
        self.assertEqual(marker1["slot"], 1)
        self.assertEqual((opp1.opened_at, opp1.expires_at), (
            datetime(2026, 11, 1, 6, 0, tzinfo=UTC),
            datetime(2026, 11, 1, 8, 30, tzinfo=UTC),
        ))
        self.assertTrue(opp1.opened_at <= at_fold1 < opp1.expires_at)
        greetings.validate(ctx, marker1, at_fold1)

        # Day anchor crossing the NY fall-back hour (01:00-03:00 = 05:00Z..08:00Z) validates on both folds.
        anchor_prefs = _greeting_preferences(
            "America/New_York",
            allow_insomnia_night_message=False,
            greeting_morning_window="01:00-03:00",
        )
        anchor_greetings = self._make_greetings(anchor_prefs)
        for at in (at_fold0, at_fold1):
            opp_a, marker_a = anchor_greetings._anchor_slot(ctx, anchor_prefs, at)
            self.assertEqual((opp_a.opened_at, opp_a.expires_at), (
                datetime(2026, 11, 1, 5, 0, tzinfo=UTC),
                datetime(2026, 11, 1, 8, 0, tzinfo=UTC),
            ))
            self.assertTrue(opp_a.opened_at <= at < opp_a.expires_at)
            anchor_greetings.validate(ctx, marker_a, at)

    def test_spring_forward_gap_boundaries_snap_cleanly_without_inverted_or_zero_width_windows(self):
        ctx = _StubContext("ctx-gap")
        # Window ending inside Vienna's 2026-03-29 02:00..03:00 gap snaps cleanly to 01:00Z.
        prefs_end_in_gap = _greeting_preferences(
            "Europe/Vienna",
            insomnia_night_start="23:30",
            insomnia_night_end="02:30",
            insomnia_night_daily_limit=1,
        )
        g1 = self._make_greetings(prefs_end_in_gap)
        opp, marker = g1._insomnia_slot(ctx, prefs_end_in_gap, datetime(2026, 3, 29, 0, 50, tzinfo=UTC))
        self.assertEqual((opp.opened_at, opp.expires_at), (
            datetime(2026, 3, 28, 22, 30, tzinfo=UTC),
            datetime(2026, 3, 29, 1, 0, tzinfo=UTC),
        ))
        g1.validate(ctx, marker, datetime(2026, 3, 29, 0, 50, tzinfo=UTC))
        self.assertIsNone(g1._insomnia_slot(ctx, prefs_end_in_gap, datetime(2026, 3, 29, 1, 0, tzinfo=UTC)))

        # Window wholly inside the nonexistent gap cleanly yields None (never ZeroDivisionError).
        prefs_all_in_gap = _greeting_preferences(
            "Europe/Vienna",
            allow_insomnia_night_message=False,
            greeting_morning_window="02:10-02:50",
        )
        g2 = self._make_greetings(prefs_all_in_gap)
        self.assertIsNone(g2._anchor_slot(ctx, prefs_all_in_gap, datetime(2026, 3, 29, 1, 0, tzinfo=UTC)))


class StagedPromptsSapAndNullToleranceTests(unittest.TestCase):
    def test_plan_output_recovers_fenced_think_json_and_normalizes_optional_nulls(self):
        fenced_send = (
            "<think>检查一下上下文，很自然。</think>\n"
            "```json\n"
            '{"decision": "send", "decision_confidence": 0.9, "skip_reason": null, '
            '"angle": "聊聊新买的茶", "facts": ["刚泡了红茶"], "avoid": [],}\n'
            "```"
        )
        parsed = plan_output(fenced_send)
        self.assertEqual(parsed["decision"], "send")
        self.assertEqual(parsed["angle"], "聊聊新买的茶")
        self.assertNotIn("skip_reason", parsed)

        skip_with_nulls = json.dumps({
            "decision": "skip",
            "decision_confidence": 0.85,
            "skip_reason": "repetitive",
            "angle": None,
            "facts": None,
            "avoid": None,
        })
        self.assertEqual(
            plan_output(skip_with_nulls),
            {"decision": "skip", "decision_confidence": 0.85, "skip_reason": "repetitive"},
        )

        skip_with_empty = json.dumps({
            "decision": "skip",
            "decision_confidence": 0.85,
            "skip_reason": "repetitive",
            "angle": "",
            "facts": [],
            "avoid": [],
        })
        self.assertEqual(
            plan_output(skip_with_empty),
            {"decision": "skip", "decision_confidence": 0.85, "skip_reason": "repetitive"},
        )

        for bad in (
            '{"decision": "skip", "decision_confidence": 0.8, "skip_reason": "repetitive", "angle": "非空"}',
            '{"decision": "send", "decision_confidence": 0.9, "skip_reason": "other", "angle": "聊书", "facts": [], "avoid": []}',
            '{"decision": "send", "text": "错误字段"}',
            "纯散文没有JSON",
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    plan_output(bad)

    def test_write_output_recovers_fenced_think_json_and_normalizes_optional_nulls(self):
        fenced_write = (
            "<think>语气轻一点。</think>\n"
            "```json\n"
            '{"text": "刚泡了一杯热茶，想起你啦。", "reaction_intent": null, '
            '"voice_intent": null, "image_subject_mode": null, "poke_intent": null,}\n'
            "```"
        )
        parsed = write_output(fenced_write, 0.88)
        self.assertEqual(parsed, {
            "decision": "send",
            "decision_confidence": 0.88,
            "text": "刚泡了一杯热茶，想起你啦。",
        })

        with self.assertRaises(json.JSONDecodeError):
            write_output("今天先不发了", 0.8)
        with self.assertRaises(ValueError):
            write_output('{"text": "正文", "unexpected": null}', 0.8)
        with self.assertRaises(ValueError):
            write_output('{"text": null}', 0.8)


class ProactiveGenerateEndToEndSapAndNullTests(ContactFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (
            plan_profile("primary", max_output_tokens=120),
            persona_judge_profile("primary", max_output_tokens=120),
        )
        self.registry = FieldRegistry(
            version="contact-sap-e2e.v1",
            fields=model_routing_fields(self.profiles),
        )

    async def test_single_stage_generate_delivers_fenced_json_with_explicit_null_confidence(self):
        app = await self.enabled()

        async def fenced_with_nulls(_envelope):
            return answered(
                "<think>现在问候很自然，直接发出。</think>\n"
                "```json\n"
                '{"decision": "send", "text": "早安呀，刚泡好一杯热茶。", '
                '"decision_confidence": null, "skip_reason": null, '
                '"reaction_intent": null, "voice_intent": null, "poke_intent": null,}\n'
                "```"
            )

        self.model_behavior = fenced_with_nulls
        task = (await self.contact(app, self.opportunity("e2e-fenced-null-send"))).unwrap().task
        await self.delivery_state(app, task.task_id, "delivered")

        self.assertEqual([msg.text for msg in self.sent], ["早安呀，刚泡好一杯热茶。"])
        saved = json.loads(
            self.runtime.read_one(
                "SELECT record_json FROM proactive_contacts WHERE task_id = ?",
                (task.task_id,),
            )["record_json"]
        )
        self.assertEqual(saved["decision"], "send")
        self.assertEqual(saved["decision_confidence"], 1.0)

    async def test_single_stage_generate_tolerates_skip_with_false_and_null_and_degrades_prose(self):
        app = await self.enabled()

        async def skip_false_null(_envelope):
            return answered(
                "```json\n"
                '{"decision": "skip", "text": "", "decision_confidence": null, '
                '"voice_intent": false, "poke_intent": false, "visual_scene_worthy": false, '
                '"reaction_intent": "", "skip_reason": "no_natural_opening",}\n'
                "```"
            )

        self.model_behavior = skip_false_null
        task = (await self.contact(app, self.opportunity("e2e-skip-false-null"))).unwrap().task
        saved = json.loads(
            self.runtime.read_one(
                "SELECT record_json FROM proactive_contacts WHERE task_id = ?",
                (task.task_id,),
            )["record_json"]
        )
        self.assertEqual(saved["decision"], "skip")
        self.assertEqual(saved["model_skip_reason"], "no_natural_opening")
        self.assertEqual(self.sent, [])

        # Unparseable prose without JSON still degrades cleanly to a quiet skip.
        async def prose_only(_envelope):
            return answered("今天先不打扰对方了，改天再聊。")

        self.model_behavior = prose_only
        prose_task = (await self.contact(app, self.opportunity("e2e-prose-degrade"))).unwrap().task
        prose_saved = json.loads(
            self.runtime.read_one(
                "SELECT record_json FROM proactive_contacts WHERE task_id = ?",
                (prose_task.task_id,),
            )["record_json"]
        )
        self.assertEqual(prose_saved["decision"], "skip")
        self.assertEqual(prose_saved["decision_confidence"], 0.0)
        self.assertEqual(self.sent, [])

    async def test_two_stage_plan_and_write_deliver_with_fenced_json_and_nulls(self):
        app = await self.enabled()
        self.settings(app, {"generation_mode": "two_stage"}).unwrap()

        async def staged_fenced(envelope):
            if envelope.original.output_format == "proactive_plan":
                return answered(
                    "<think>值得分享</think>\n"
                    "```json\n"
                    '{"decision": "send", "decision_confidence": 0.91, "skip_reason": null, '
                    '"angle": "分享一本有趣的书", "facts": [], "avoid": ["不催回复"],}\n'
                    "```"
                )
            return answered(
                "<think>自然一点</think>\n"
                "```json\n"
                '{"text": "刚想起一本有趣的书，想和你分享。", '
                '"reaction_intent": null, "voice_intent": null, "poke_intent": null,}\n'
                "```"
            )

        self.model_behavior = staged_fenced
        task = (await self.contact(app, self.opportunity("e2e-two-stage-sap"))).unwrap().task
        await self.delivery_state(app, task.task_id, "delivered")

        self.assertEqual([msg.text for msg in self.sent], ["刚想起一本有趣的书，想和你分享。"])
        observation = app.proactive.observe(self.contact_context(), task.task_id).unwrap()
        self.assertEqual((observation["generation_mode"], observation["plan_decision"]), ("two_stage", "send"))


if __name__ == "__main__":
    unittest.main()
