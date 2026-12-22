"""Regression tests for cross-turn unchanged role_state anti-repetition guardrails."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
from types import SimpleNamespace as NS
import unittest

from unittest.mock import patch

from astrbot_host.conversation_reset import SUCCESS_MARKER, observe_context_reset
from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA, inject_core_reply_prompt
from astrbot_host.functional_commands import parse_functional_command
from astrbot_host.reset_command import _decide as reset_command_decide, reset_confirmation_code
from companion_v2.foundation.outcome import Outcome
from astrbot_host.core_reply_context import _ensure_daily_pin_cache
from astrbot_host.core_reply_perception import (
    SLIM_EMBODIED_PROSE_STATE_RULE,
    SLIM_ROLE_STATE_RULE,
    build_static_contract,
    inject_core_reply_perception_context,
    inject_core_reply_perception_policy,
)
from astrbot_host.core_reply_zone_c_delta import (
    ROLE_STATE_UNCHANGED_ANTI_REPEAT_NOTE,
    ZoneCStateFingerprintTracker,
    apply_zone_c_state_delta,
    invalidate_zone_c_delta_tracker,
    render_companion_scene,
)
from companion_v2.conversation.foreground import ContextContribution, ContributionState
from companion_v2.conversation.state_context import ConversationStateContext
from companion_v2.conversation.reset import ConversationWindow
from companion_v2.foundation.refs import ScopeKind, ScopeRef
from companion_v2.role_work.state.projection_policy import (
    EMBODIED_PROSE_MAX_CHARS,
    EMBODIED_PROSE_STATE_INSTRUCTION,
    ROLE_STATE_CROSS_TURN_ANTI_REPETITION_INSTRUCTION,
    STATE_PROJECTION_STYLE_EMBODIED_PROSE,
    EmbodiedProseStateProjectionPolicy,
)
from companion_v2.role_work.state.service import INSTRUCTION as STATE_INSTRUCTION


class _Event:
    def __init__(self, umo: str = "aiocqhttp:GroupMessage:g_test_1"):
        self.extra: dict = {}
        self.unified_msg_origin = umo

    def get_extra(self, key, default=None):
        return self.extra.get(key, default)

    def set_extra(self, key, value):
        self.extra[key] = value


def _embodied_details(
    *,
    revision: int | None = 1697,
    prose: str = "此刻我感觉刚醒来还有点犯困，窝在被窝里懒得动。",
    age_minutes: int = 13,
    minute: int = 13,
    sleep_execution: dict | None = None,
    room: str = "",
) -> dict:
    sim: dict = {
        "state": "saved",
        "projection_style": STATE_PROJECTION_STYLE_EMBODIED_PROSE,
        "embodied_prose": prose,
    }
    if revision is not None:
        sim["revision"] = revision
    if sleep_execution is not None:
        sim["sleep_execution"] = dict(sleep_execution)
    content = {
        "simulation": sim,
        "observed_at": f"2026-12-22T08:{minute:02d}:00+08:00",
        "state_age_minutes": age_minutes,
        "recent_turn_clock": {"turn_count": age_minutes},
    }
    details: dict = {
        "companion_background": {
            "sections": [
                {
                    "title": "角色当前状态",
                    "instruction": EMBODIED_PROSE_STATE_INSTRUCTION,
                    "materials": [{"kind": "role_state", "content": content}],
                }
            ]
        },
        "conversation": {
            "local_calendar_context": {
                "local_date": "2026-12-22",
                "weekday": "周二",
                "local_time": f"08:{minute:02d}",
                "period": "清晨",
                "timezone": "Asia/Shanghai",
            }
        },
    }
    if room:
        details["world_location"] = {"room": room}
    return details


def _structured_details(
    *,
    revision: int | None = 1697,
    mood: str = "刚醒还有点犯困",
    energy: int = 27,
    age_minutes: int = 13,
    minute: int = 13,
) -> dict:
    sim: dict = {
        "state": "saved",
        "values": {
            "mood": mood,
            "energy": energy,
            "sleep": "清晨刚醒，窝在被窝里犯懒",
            "hunger": "还没吃早饭",
        },
    }
    if revision is not None:
        sim["revision"] = revision
    return {
        "companion_background": {
            "sections": [
                {
                    "title": "角色当前状态",
                    "instruction": STATE_INSTRUCTION,
                    "materials": [
                        {
                            "kind": "role_state",
                            "content": {
                                "simulation": sim,
                                "observed_at": f"2026-12-22T08:{minute:02d}:00+08:00",
                                "state_age_minutes": age_minutes,
                                "recent_turn_clock": {"elapsed_minutes": age_minutes},
                            },
                        }
                    ],
                }
            ]
        },
        "conversation": {
            "current_local_time": {
                "iso": f"2026-12-22T08:{minute:02d}:00+08:00",
                "timezone": "Asia/Shanghai",
            }
        },
    }


class RoleStateCrossTurnAntiRepetitionTests(unittest.IsolatedAsyncioTestCase):
    def test_projection_and_static_instructions_include_cross_turn_anti_repetition_guardrail(self):
        self.assertIn("最近几轮对话里已经带过", ROLE_STATE_CROSS_TURN_ANTI_REPETITION_INSTRUCTION)
        self.assertIn("优先紧扣当下聊天内容自然接话", ROLE_STATE_CROSS_TURN_ANTI_REPETITION_INSTRUCTION)
        self.assertIn(ROLE_STATE_CROSS_TURN_ANTI_REPETITION_INSTRUCTION, EMBODIED_PROSE_STATE_INSTRUCTION)
        self.assertIn(ROLE_STATE_CROSS_TURN_ANTI_REPETITION_INSTRUCTION, STATE_INSTRUCTION)
        self.assertIn("复读", SLIM_EMBODIED_PROSE_STATE_RULE)
        self.assertIn("复读", SLIM_ROLE_STATE_RULE)

        embodied_material = ContextContribution(
            "role-state",
            "role.state",
            "role_state",
            ContributionState.READY,
            json.dumps(
                {
                    "simulation": {
                        "state": "saved",
                        "projection_style": STATE_PROJECTION_STYLE_EMBODIED_PROSE,
                        "embodied_prose": "此刻我感觉刚醒来还有点犯困。",
                        "revision": 1697,
                    }
                },
                ensure_ascii=False,
            ),
        )
        self.assertEqual(
            ConversationStateContext.base_instruction((embodied_material,)),
            EMBODIED_PROSE_STATE_INSTRUCTION,
        )

        # EmbodiedProseStateProjectionPolicy preserves monotonic revision without leaking numbers into prose.
        projected = EmbodiedProseStateProjectionPolicy().project(
            {
                "state": "saved",
                "revision": 1697,
                "values": {
                    "energy": 27,
                    "sleep": "刚醒还犯着困",
                    "sleep_level": "sleepy",
                    "mood": "窝在被窝里懒得动",
                },
            }
        )
        self.assertEqual(projected.get("revision"), 1697)
        self.assertNotIn("values", projected)
        self.assertNotIn("27", projected["embodied_prose"])
        self.assertLessEqual(len(projected["embodied_prose"]), EMBODIED_PROSE_MAX_CHARS)

        # Zone A static contracts carry the guardrail in both modes.
        embodied_contract, _, _ = build_static_contract(
            ScopeKind.PRIVATE, {"state_projection_embodied_prose": True, "role_state": False}
        )
        self.assertIn(SLIM_EMBODIED_PROSE_STATE_RULE, embodied_contract)
        structured_contract, _, _ = build_static_contract(
            ScopeKind.PRIVATE, {"state_projection_embodied_prose": False, "role_state": True}
        )
        self.assertIn(STATE_INSTRUCTION, structured_contract)

    def test_first_injection_consecutive_same_revision_idempotent_retry_and_new_revision_recovery(self):
        tracker = ZoneCStateFingerprintTracker()
        base_now = datetime(2026, 12, 22, 0, 13, 0, tzinfo=timezone.utc)

        # Turn 1: first injection of rev=1697 -> clean normal output, no repeat_note.
        d1 = _embodied_details(revision=1697, age_minutes=13, minute=13)
        d1_snapshot = json.dumps(d1, ensure_ascii=False, sort_keys=True)
        out1, m1 = tracker.slim_details(
            d1,
            window_key="win-g1",
            conversation_cid="cid-1",
            turn_ref="t1",
            host_history_len=0,
            now=base_now,
            persisted_in_history=False,
        )
        self.assertEqual(m1["mode"], "ephemeral_full")
        self.assertEqual(m1["role_state_repeat_streak"], 1)
        self.assertFalse(m1["role_state_anti_repeat_applied"])
        self.assertNotIn("repeat_note", out1["companion_background"]["sections"][0])
        scene1 = render_companion_scene(out1)
        self.assertNotIn("持续状态与上轮相同", scene1)

        # Same-turn retry (e.g. second hop after tool call with same turn_ref) stays idempotent.
        out1_retry, m1_retry = tracker.slim_details(
            d1,
            window_key="win-g1",
            conversation_cid="cid-1",
            turn_ref="t1",
            host_history_len=0,
            now=base_now + timedelta(seconds=8),
            persisted_in_history=False,
        )
        self.assertEqual(m1_retry["role_state_repeat_streak"], 1)
        self.assertFalse(m1_retry["role_state_anti_repeat_applied"])
        self.assertNotIn("repeat_note", out1_retry["companion_background"]["sections"][0])

        # Turn 2 (+3 min): same rev=1697 even though state_age_minutes / observed_at ticked -> triggers light note!
        d2 = _embodied_details(revision=1697, age_minutes=16, minute=16, room="卧室")
        d2_snapshot = json.dumps(d2, ensure_ascii=False, sort_keys=True)
        out2, m2 = tracker.slim_details(
            d2,
            window_key="win-g1",
            conversation_cid="cid-1",
            turn_ref="t2",
            host_history_len=2,
            now=base_now + timedelta(minutes=3),
            persisted_in_history=False,
        )
        self.assertEqual(m2["role_state_repeat_streak"], 2)
        self.assertTrue(m2["role_state_anti_repeat_applied"])
        self.assertEqual(
            out2["companion_background"]["sections"][0].get("repeat_note"),
            ROLE_STATE_UNCHANGED_ANTI_REPEAT_NOTE,
        )
        # Input details must never be mutated in place.
        self.assertEqual(json.dumps(d1, ensure_ascii=False, sort_keys=True), d1_snapshot)
        self.assertEqual(json.dumps(d2, ensure_ascii=False, sort_keys=True), d2_snapshot)
        scene2 = render_companion_scene(out2)
        self.assertIn("[身心体感]", scene2)
        self.assertIn("此刻我感觉刚醒来还有点犯困", scene2)
        self.assertIn("卧室；持续状态与上轮相同，仅作背景参考，勿在回复中重复复述", scene2)

        # Turn 3 (+6 min): still rev=1697 without room cue -> single clean parenthetical note.
        d3 = _embodied_details(revision=1697, age_minutes=19, minute=19)
        out3, m3 = tracker.slim_details(
            d3,
            window_key="win-g1",
            conversation_cid="cid-1",
            turn_ref="t3",
            host_history_len=4,
            now=base_now + timedelta(minutes=6),
            persisted_in_history=False,
        )
        self.assertEqual(m3["role_state_repeat_streak"], 3)
        self.assertTrue(m3["role_state_anti_repeat_applied"])
        scene3 = render_companion_scene(out3)
        self.assertIn("（持续状态与上轮相同，仅作背景参考，勿在回复中重复复述）", scene3)

        # Turn 4 (+8 min): new revision=1698 arrives -> resets immediately to streak=1, normal presentation!
        d4 = _embodied_details(
            revision=1698,
            prose="此刻我感觉洗完脸清醒了不少，正打算泡杯热茶。",
            age_minutes=0,
            minute=21,
        )
        out4, m4 = tracker.slim_details(
            d4,
            window_key="win-g1",
            conversation_cid="cid-1",
            turn_ref="t4",
            host_history_len=6,
            now=base_now + timedelta(minutes=8),
            persisted_in_history=False,
        )
        self.assertEqual(m4["role_state_repeat_streak"], 1)
        self.assertFalse(m4["role_state_anti_repeat_applied"])
        self.assertNotIn("repeat_note", out4["companion_background"]["sections"][0])
        scene4 = render_companion_scene(out4)
        self.assertNotIn("持续状态与上轮相同", scene4)
        self.assertIn("洗完脸清醒了不少", scene4)

    def test_sleep_wake_transition_on_same_revision_is_treated_as_fresh(self):
        tracker = ZoneCStateFingerprintTracker()
        base_now = datetime(2026, 12, 22, 0, 0, 0, tzinfo=timezone.utc)

        sleeping = _embodied_details(
            revision=1696,
            sleep_execution={"state": "sleeping", "pre_bedtime_state_stale": True},
            minute=0,
        )
        _, m1 = tracker.slim_details(
            sleeping,
            window_key="win-sleep",
            conversation_cid="cid-s",
            turn_ref="t1",
            host_history_len=2,
            now=base_now,
            persisted_in_history=False,
        )
        self.assertEqual(m1["role_state_repeat_streak"], 1)

        # Wakes up before background state refresh commits rev=1697 -> must reset cleanly!
        just_woke = _embodied_details(
            revision=1696,
            sleep_execution={"state": "awake", "pre_bedtime_state_stale": True},
            minute=5,
        )
        out2, m2 = tracker.slim_details(
            just_woke,
            window_key="win-sleep",
            conversation_cid="cid-s",
            turn_ref="t2",
            host_history_len=4,
            now=base_now + timedelta(minutes=5),
            persisted_in_history=False,
        )
        self.assertEqual(m2["role_state_repeat_streak"], 1)
        self.assertFalse(m2["role_state_anti_repeat_applied"])
        self.assertNotIn("repeat_note", out2["companion_background"]["sections"][0])

    def test_fingerprint_fallback_when_revision_absent_and_schedule_only_ignored(self):
        tracker = ZoneCStateFingerprintTracker()
        base_now = datetime(2026, 12, 22, 0, 10, 0, tzinfo=timezone.utc)

        # Revision omitted -> tracks canonical somatic fingerprint while ignoring ticking clock/age fields.
        d1 = _structured_details(revision=None, mood="有点犯困", age_minutes=5, minute=10)
        d2 = _structured_details(revision=None, mood="有点犯困", age_minutes=9, minute=14)
        d3 = _structured_details(revision=None, mood="精神恢复了", age_minutes=1, minute=16)

        _, m1 = tracker.slim_details(
            d1, window_key="win-fp", conversation_cid="c1", turn_ref="t1",
            host_history_len=2, now=base_now, persisted_in_history=False,
        )
        out2, m2 = tracker.slim_details(
            d2, window_key="win-fp", conversation_cid="c1", turn_ref="t2",
            host_history_len=4, now=base_now + timedelta(minutes=4), persisted_in_history=False,
        )
        out3, m3 = tracker.slim_details(
            d3, window_key="win-fp", conversation_cid="c1", turn_ref="t3",
            host_history_len=6, now=base_now + timedelta(minutes=6), persisted_in_history=False,
        )
        self.assertFalse(m1["role_state_anti_repeat_applied"])
        self.assertTrue(m2["role_state_anti_repeat_applied"])
        self.assertEqual(
            out2["companion_background"]["sections"][0].get("repeat_note"),
            ROLE_STATE_UNCHANGED_ANTI_REPEAT_NOTE,
        )
        self.assertFalse(m3["role_state_anti_repeat_applied"])
        self.assertNotIn("repeat_note", out3["companion_background"]["sections"][0])

        # Pure schedule-only section must never trigger somatic repeat_note.
        sched_only = {
            "companion_background": {
                "sections": [
                    {
                        "title": "角色当前状态",
                        "materials": [{"kind": "role_schedule", "content": {"calendar": {"items": []}}}],
                    }
                ]
            }
        }
        for idx in (1, 2):
            out_s, m_s = tracker.slim_details(
                sched_only, window_key="win-sched", conversation_cid="c-s", turn_ref=f"ts-{idx}",
                host_history_len=idx * 2, now=base_now + timedelta(minutes=idx), persisted_in_history=False,
            )
            self.assertEqual(m_s["role_state_repeat_streak"], 0)
            self.assertFalse(m_s["role_state_anti_repeat_applied"])
            self.assertNotIn("repeat_note", out_s["companion_background"]["sections"][0])

    def test_session_reset_cid_change_history_shrink_ttl_and_window_invalidation_clear_state(self):
        base_now = datetime(2026, 12, 22, 0, 15, 0, tzinfo=timezone.utc)
        app = NS()
        scope_a = ScopeRef(
            "inst-1", "aiocqhttp", ScopeKind.GROUP, "group-a", "bot-1", "acct-1", "conv-a", "sess-a"
        )
        scope_b = ScopeRef(
            "inst-1", "aiocqhttp", ScopeKind.GROUP, "group-b", "bot-1", "acct-1", "conv-b", "sess-b"
        )
        ctx_a = NS(key=scope_a.key, scope=scope_a)
        ctx_b = NS(key=scope_b.key, scope=scope_b)
        ev_a = _Event("aiocqhttp:GroupMessage:group-a")
        ev_b = _Event("aiocqhttp:GroupMessage:group-b")

        d = _embodied_details(revision=1697)
        # Seed both windows to streak=2 (active anti-repeat note).
        for turn_idx, hist_len in ((1, 2), (2, 4)):
            apply_zone_c_state_delta(
                d, event=ev_a, request=NS(conversation=NS(cid="cid-a"), contexts=[{}] * hist_len),
                prepared={"context": ctx_a, "turn_id": f"a-{turn_idx}"},
                application=app, now=base_now + timedelta(minutes=turn_idx), persisted_in_history=False,
            )
            apply_zone_c_state_delta(
                d, event=ev_b, request=NS(conversation=NS(cid="cid-b"), contexts=[{}] * hist_len),
                prepared={"context": ctx_b, "turn_id": f"b-{turn_idx}"},
                application=app, now=base_now + timedelta(minutes=turn_idx), persisted_in_history=False,
            )

        # 1) Window-targeted reset invalidates ONLY scope_a while leaving scope_b intact.
        removed = invalidate_zone_c_delta_tracker(app, window=ConversationWindow.from_scope(scope_a))
        self.assertEqual(removed, 1)

        out_a_after, m_a_after = apply_zone_c_state_delta(
            d, event=ev_a, request=NS(conversation=NS(cid="cid-a"), contexts=[]),
            prepared={"context": ctx_a, "turn_id": "a-3"},
            application=app, now=base_now + timedelta(minutes=3), persisted_in_history=False,
        )
        out_b_after, m_b_after = apply_zone_c_state_delta(
            d, event=ev_b, request=NS(conversation=NS(cid="cid-b"), contexts=[{}] * 6),
            prepared={"context": ctx_b, "turn_id": "b-3"},
            application=app, now=base_now + timedelta(minutes=3), persisted_in_history=False,
        )
        self.assertEqual(m_a_after["role_state_repeat_streak"], 1)
        self.assertFalse(m_a_after["role_state_anti_repeat_applied"])
        self.assertNotIn("repeat_note", out_a_after["companion_background"]["sections"][0])
        self.assertEqual(m_b_after["role_state_repeat_streak"], 3)
        self.assertTrue(m_b_after["role_state_anti_repeat_applied"])
        self.assertIn("repeat_note", out_b_after["companion_background"]["sections"][0])

        # 2) /new (conversation_cid changed) clears immediately.
        _, m_b_new_cid = apply_zone_c_state_delta(
            d, event=ev_b, request=NS(conversation=NS(cid="cid-b-new"), contexts=[{}] * 6),
            prepared={"context": ctx_b, "turn_id": "b-4"},
            application=app, now=base_now + timedelta(minutes=4), persisted_in_history=False,
        )
        self.assertEqual(m_b_new_cid["role_state_repeat_streak"], 1)
        self.assertFalse(m_b_new_cid["role_state_anti_repeat_applied"])

        # Bump to streak=2 again, then trigger 3) /reset history shrink (same cid).
        apply_zone_c_state_delta(
            d, event=ev_b, request=NS(conversation=NS(cid="cid-b-new"), contexts=[{}] * 8),
            prepared={"context": ctx_b, "turn_id": "b-5"},
            application=app, now=base_now + timedelta(minutes=5), persisted_in_history=False,
        )
        _, m_b_shrunk = apply_zone_c_state_delta(
            d, event=ev_b, request=NS(conversation=NS(cid="cid-b-new"), contexts=[]),
            prepared={"context": ctx_b, "turn_id": "b-6"},
            application=app, now=base_now + timedelta(minutes=6), persisted_in_history=False,
        )
        self.assertEqual(m_b_shrunk["role_state_repeat_streak"], 1)
        self.assertFalse(m_b_shrunk["role_state_anti_repeat_applied"])

        # 4) TTL expiry (> 30 min gap) resets cleanly so returning later presents state naturally again.
        _, m_b_ttl = apply_zone_c_state_delta(
            d, event=ev_b, request=NS(conversation=NS(cid="cid-b-new"), contexts=[{}] * 2),
            prepared={"context": ctx_b, "turn_id": "b-7"},
            application=app, now=base_now + timedelta(minutes=45), persisted_in_history=False,
        )
        self.assertEqual(m_b_ttl["role_state_repeat_streak"], 1)
        self.assertFalse(m_b_ttl["role_state_anti_repeat_applied"])

        # 5) Explicit window_key invalidation clears tracker state.
        apply_zone_c_state_delta(
            d, event=ev_b, request=NS(conversation=NS(cid="cid-b-new"), contexts=[{}] * 4),
            prepared={"context": ctx_b, "turn_id": "b-8"},
            application=app, now=base_now + timedelta(minutes=47), persisted_in_history=False,
        )
        self.assertEqual(invalidate_zone_c_delta_tracker(app, ctx_b.key), 1)
        _, m_b_inv = apply_zone_c_state_delta(
            d, event=ev_b, request=NS(conversation=NS(cid="cid-b-new"), contexts=[{}] * 6),
            prepared={"context": ctx_b, "turn_id": "b-9"},
            application=app, now=base_now + timedelta(minutes=48), persisted_in_history=False,
        )
        self.assertEqual(m_b_inv["role_state_repeat_streak"], 1)
        self.assertFalse(m_b_inv["role_state_anti_repeat_applied"])

    def test_persisted_delta_mode_attaches_repeat_note_without_breaking_savings(self):
        tracker = ZoneCStateFingerprintTracker()
        base_now = datetime(2026, 12, 22, 0, 15, 0, tzinfo=timezone.utc)
        d1 = _structured_details(revision=1697, age_minutes=13, minute=13)
        d1["companion_background"]["sections"][0]["materials"][0]["content"]["pad"] = "清晨背景参考" * 24

        out1, m1 = tracker.slim_details(
            d1, window_key="win-p", conversation_cid="cid-p", turn_ref="t1",
            host_history_len=2, now=base_now, persisted_in_history=True,
        )
        self.assertEqual(m1["mode"], "keyframe")
        self.assertEqual(out1, d1)

        out2, m2 = tracker.slim_details(
            d1, window_key="win-p", conversation_cid="cid-p", turn_ref="t2",
            host_history_len=4, now=base_now + timedelta(minutes=2), persisted_in_history=True,
        )
        self.assertEqual(m2["mode"], "delta")
        self.assertTrue(m2["role_state_anti_repeat_applied"])
        role_ref = out2["state_unchanged"]["refs"]["角色当前状态"]
        self.assertEqual(role_ref.get("repeat_note"), ROLE_STATE_UNCHANGED_ANTI_REPEAT_NOTE)

    def test_bounded_lru_and_ttl_cache_prevent_unbounded_memory_growth(self):
        tracker = ZoneCStateFingerprintTracker(
            max_windows=32,
            role_state_repeat_ttl_seconds=600.0,
        )
        base_now = datetime(2026, 12, 22, 0, 0, 0, tzinfo=timezone.utc)
        d = _embodied_details(revision=1697)

        for idx in range(250):
            tracker.slim_details(
                d,
                window_key=f"win-lru-{idx}",
                conversation_cid=f"cid-{idx}",
                turn_ref=f"t-{idx}",
                host_history_len=2,
                now=base_now + timedelta(seconds=idx),
                persisted_in_history=False,
            )
            self.assertLessEqual(len(tracker._role_state_entries), 32)

        self.assertEqual(len(tracker._role_state_entries), 32)
        self.assertNotIn("win-lru-0", tracker._role_state_entries)
        self.assertIn("win-lru-249", tracker._role_state_entries)

        # Advancing beyond TTL prunes all expired entries automatically on next observation.
        tracker.slim_details(
            d,
            window_key="win-fresh-after-ttl",
            conversation_cid="cid-fresh",
            turn_ref="t-fresh",
            host_history_len=2,
            now=base_now + timedelta(minutes=25),
            persisted_in_history=False,
        )
        self.assertEqual(list(tracker._role_state_entries.keys()), ["win-fresh-after-ttl"])

    async def test_end_to_end_zone_a_b_prefix_hash_stays_byte_identical_while_zone_c_annotates(self):
        base_now = datetime(2026, 12, 22, 0, 13, 0, tzinfo=timezone.utc)

        for mode in ("embodied_prose", "structured"):
            with self.subTest(mode=mode):
                app = NS(tasks=NS(now=lambda: base_now), messages=None)
                _ensure_daily_pin_cache(app)
                ctx = NS(
                    key=f"role:test-anti-repeat:{mode}",
                    scope=NS(
                        kind=ScopeKind.PRIVATE,
                        platform="aiocqhttp",
                        conversation_id=f"astrbot-conversation:cid-{mode}",
                    ),
                )
                system_hashes: list[str] = []
                zone_c_texts: list[str] = []
                persisted_contexts: list[dict] = []

                # Turns 1..3: rev=1697 unchanged; Turn 4: rev=1698 fresh; Turn 5: rev=1698 after /reset.
                turn_plan = [
                    (1, 1697, "此刻我感觉刚醒来还有点犯困，窝在被窝里懒得动。", False),
                    (2, 1697, "此刻我感觉刚醒来还有点犯困，窝在被窝里懒得动。", False),
                    (3, 1697, "此刻我感觉刚醒来还有点犯困，窝在被窝里懒得动。", False),
                    (4, 1698, "此刻我感觉洗完脸清醒了不少，正准备泡热茶。", False),
                    (5, 1698, "此刻我感觉洗完脸清醒了不少，正准备泡热茶。", True),
                ]
                for turn_idx, rev, prose, do_reset in turn_plan:
                    if do_reset:
                        persisted_contexts.clear()
                    turn_now = base_now + timedelta(minutes=turn_idx * 2)
                    app.tasks = NS(now=lambda t=turn_now: t)
                    role_content = (
                        {
                            "simulation": {
                                "state": "saved",
                                "projection_style": STATE_PROJECTION_STYLE_EMBODIED_PROSE,
                                "embodied_prose": prose,
                                "revision": rev,
                            },
                            "observed_at": turn_now.isoformat(),
                            "state_age_minutes": 10 + turn_idx * 2,
                        }
                        if mode == "embodied_prose"
                        else {
                            "simulation": {
                                "state": "saved",
                                "revision": rev,
                                "values": {"mood": prose, "energy": 27 if rev == 1697 else 75},
                            },
                            "observed_at": turn_now.isoformat(),
                            "state_age_minutes": 10 + turn_idx * 2,
                        }
                    )
                    blocks = (
                        {
                            "title": "角色当前状态",
                            "instruction": EMBODIED_PROSE_STATE_INSTRUCTION if mode == "embodied_prose" else STATE_INSTRUCTION,
                            "materials": [{"kind": "role_state", "content": role_content}],
                        },
                        {
                            "title": "角色生活",
                            "instruction": "生活参考",
                            "materials": [{"kind": "role_life", "content": {"summary": "冬至清晨在室内休息"}}],
                        },
                    )
                    features = {
                        "state_projection_embodied_prose": mode == "embodied_prose",
                        "role_state": mode != "embodied_prose",
                        "state_band": mode != "embodied_prose",
                        "mood": mode != "embodied_prose",
                        "cycle": False,
                        "schedule_orchestrated": False,
                        "schedule_continuous": False,
                    }
                    prepared = {
                        "context": ctx,
                        "turn_id": f"turn-{mode}-{turn_idx}",
                        "channel": "private",
                        "perception_options": (True, True, True),
                        "static_contract_features": features,
                        "prompt_instruction": "bg",
                        "prompt_context_instruction": "bg",
                        "prompt_context_blocks": blocks,
                        "perception_context": json.dumps(
                            {
                                "local_calendar_context": {
                                    "local_date": "2026-12-22",
                                    "weekday": "周二",
                                    "local_time": f"08:{10 + turn_idx * 2:02d}",
                                    "period": "清晨",
                                    "timezone": "Asia/Shanghai",
                                }
                            },
                            ensure_ascii=False,
                        ),
                    }
                    ev = _Event(f"aiocqhttp:FriendMessage:u_{mode}")
                    ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prepared, "application": app})
                    req = NS(
                        system_prompt="固定角色人设前缀",
                        prompt=f"第{turn_idx}轮聊天消息",
                        contexts=list(persisted_contexts),
                        conversation=NS(cid=f"cid-{mode}"),
                        extra_user_content_parts=[],
                        image_urls=[],
                        audio_urls=[],
                        func_tool=None,
                    )
                    inject_core_reply_perception_policy(ev, req)
                    inject_core_reply_prompt(ev, req)
                    await inject_core_reply_perception_context(ev, req, application=app)

                    system_hashes.append(hashlib.sha256(req.system_prompt.encode("utf-8")).hexdigest())
                    zone_c_text = req.extra_user_content_parts[0].text
                    zone_c_texts.append(zone_c_text)
                    self.assertNotIn("state_unchanged", zone_c_text)
                    self.assertNotIn("delta_since", zone_c_text)
                    persisted_contexts.append({"role": "user", "content": req.prompt})
                    persisted_contexts.append({"role": "assistant", "content": f"第{turn_idx}轮回复"})

                # Zone A + Zone B static prefix must remain 100% byte-identical across ALL 5 turns!
                self.assertEqual(len(set(system_hashes)), 1)
                # Turn 1 (first): no repeat note; Turns 2 & 3 (same rev=1697): repeat note present;
                # Turn 4 (new rev=1698): repeat note cleared; Turn 5 (/reset): repeat note cleared!
                note_core = ROLE_STATE_UNCHANGED_ANTI_REPEAT_NOTE.rstrip("。")
                self.assertNotIn(note_core, zone_c_texts[0])
                self.assertIn(note_core, zone_c_texts[1])
                self.assertIn(note_core, zone_c_texts[2])
                self.assertNotIn(note_core, zone_c_texts[3])
                self.assertNotIn(note_core, zone_c_texts[4])

    async def test_host_reset_hooks_invalidate_role_state_repeat_tracker(self):
        import asyncio

        base_now = datetime(2026, 12, 22, 0, 20, 0, tzinfo=timezone.utc)
        scope = ScopeRef(
            "inst-reset", "aiocqhttp", ScopeKind.PRIVATE, "u-101", "bot-1", "acct-1", "conv-101", "u-101"
        )
        ctx = NS(key=scope.key, scope=scope)
        window = ConversationWindow.from_scope(scope)
        d = _embodied_details(revision=1697)

        class _StubApp:
            memory = object()

            def reset_conversation_window(self, _window, *, reset_id):
                return Outcome.success({"batches": [], "replayed": False, "reset_id": reset_id})

        # 1) observe_context_reset clears the target window's repeat streak.
        app1 = _StubApp()
        ev = _Event("aiocqhttp:FriendMessage:u-101")
        for idx in (1, 2):
            apply_zone_c_state_delta(
                d, event=ev, request=NS(conversation=NS(cid="cid-1"), contexts=[{}] * (idx * 2)),
                prepared={"context": ctx, "turn_id": f"r1-{idx}"},
                application=app1, now=base_now + timedelta(minutes=idx), persisted_in_history=False,
            )
        reset_event = _Event("aiocqhttp:FriendMessage:u-101")
        reset_event.set_extra(SUCCESS_MARKER, True)
        reset_event.message_obj = NS(message_id="msg-reset-1")
        reset_event.created_at = 1766362900
        target = NS(
            target_id="t-101", platform_id="aiocqhttp", participant_id="u-101",
            bot_id="bot-1", account_id="acct-1",
        )
        controller = NS(
            _terminated=False,
            _control_lock=asyncio.Lock(),
            runtime=NS(installation_id="inst-reset"),
            session=NS(application=app1, _intake={"t-101": asyncio.Lock()}),
            last_session=None,
            target_for_event=lambda _ev: target,
            now=lambda: base_now + timedelta(minutes=3),
            _failure=lambda err, operation="": Outcome.failed(operation, str(err)),
        )
        outcome = await observe_context_reset(controller, reset_event)
        self.assertTrue(outcome.is_success, outcome.failure)
        _, after_obs = apply_zone_c_state_delta(
            d, event=ev, request=NS(conversation=NS(cid="cid-1"), contexts=[{}] * 4),
            prepared={"context": ctx, "turn_id": "r1-3"},
            application=app1, now=base_now + timedelta(minutes=3), persisted_in_history=False,
        )
        self.assertEqual(after_obs["role_state_repeat_streak"], 1)
        self.assertFalse(after_obs["role_state_anti_repeat_applied"])

        # 2) reset_command._decide clears the target window's repeat streak.
        app2 = _StubApp()
        for idx in (1, 2):
            apply_zone_c_state_delta(
                d, event=ev, request=NS(conversation=NS(cid="cid-2"), contexts=[{}] * (idx * 2)),
                prepared={"context": ctx, "turn_id": f"r2-{idx}"},
                application=app2, now=base_now + timedelta(minutes=idx), persisted_in_history=False,
            )

        class _StubMemoryManagement:
            def __init__(self, _memory, _operator):
                pass

            def preview_clear(self, _ctx):
                return Outcome.success({"counts": {"active": 1, "already_inactive": 0}, "revision_token": "tok-1"})

            def clear(self, _ctx, *, expected_revision_token, operation_key):
                return Outcome.success({"forgotten_count": 1})

        code = reset_confirmation_code(window, "tok-1")
        cmd = parse_functional_command(f"陪伴 全部重置 确认 {code}", channel="private")
        with patch("astrbot_host.reset_command.MemoryManagement", _StubMemoryManagement):
            text, executed = reset_command_decide(cmd, ctx, NS(application=app2, runtime=None))
        self.assertTrue(executed)
        self.assertIn("已执行", text)
        _, after_cmd = apply_zone_c_state_delta(
            d, event=ev, request=NS(conversation=NS(cid="cid-2"), contexts=[{}] * 4),
            prepared={"context": ctx, "turn_id": "r2-3"},
            application=app2, now=base_now + timedelta(minutes=3), persisted_in_history=False,
        )
        self.assertEqual(after_cmd["role_state_repeat_streak"], 1)
        self.assertFalse(after_cmd["role_state_anti_repeat_applied"])


if __name__ == "__main__":
    unittest.main()
