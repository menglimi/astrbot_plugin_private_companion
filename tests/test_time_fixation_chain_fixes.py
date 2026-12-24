"""Unit tests for the 6-layer anti-time-fixation, sleep limbo, routine lease, and group anchor fixes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS

from astrbot_host.core_reply_extra_slimmer import render_group_network_daily_anchor
from astrbot_host.core_reply_perception import _maybe_apply_group_banter_fast_path
from astrbot_host.core_reply_zone_c_delta import (
    ROLE_STATE_UNCHANGED_ANTI_REPEAT_NOTE,
    ZoneCStateFingerprintTracker,
    render_companion_scene,
)
from companion_v2.conversation.state_context import project_feeling_only_simulation
from companion_v2.foundation.refs import ScopeKind, ScopeRef
from companion_v2.role_work.life.coordinator import _should_finish_sleep_on_wakeup
from companion_v2.role_work.models import RoleActivity, RoleActivityState, RoleSleepReceipt
from companion_v2.role_work.state.continuity import infer_mid_chat_routine_lease
from companion_v2.role_work.work_models import RoleWorkSpec


def _sleep_activity(
    *,
    started_at: datetime,
    due_at: datetime,
    target_minutes: int = 480,
    slept_seconds: int = 0,
    interruptions: int = 0,
    kind: str = "night",
    updated_at: datetime | None = None,
) -> RoleActivity:
    scope = ScopeRef("inst-1", "aiocqhttp", ScopeKind.PRIVATE, "u-1", "bot-1", "acct-1", "conv-1", "sess-1")
    receipt = RoleSleepReceipt(
        kind=kind,
        base_need_minutes=target_minutes,
        target_minutes=target_minutes,
        slept_seconds=slept_seconds,
        interruptions=interruptions,
    )
    work = RoleWorkSpec(
        kind="sleep",
        context_key=scope.key,
        request_id="daily-sleep-test",
        due_at=due_at,
    )
    return RoleActivity(
        activity_id="sleep-zeno-test",
        role_id="role-1",
        scope=scope,
        started_at=started_at,
        updated_at=updated_at or started_at,
        state=RoleActivityState.ACTIVE,
        work=work,
        sleep=receipt,
    )


def test_zeno_sleep_limbo_breaks_on_morning_sustained_waking_and_nominal_cutoff():
    # Sleep starts 00:30 local (16:30 UTC previous day), 8h target -> nominal wake 08:30 local.
    start = datetime(2026, 12, 22, 16, 30, tzinfo=timezone.utc)
    # Two night interrupts pushed work.due_at back by 90m to 10:00 local.
    shifted_due = start + timedelta(hours=9, minutes=30)

    # 1. Early-night wake at 01:10 (40m slept, 0 interrupts) -> MUST stay paused (resume sleep).
    early_act = _sleep_activity(
        started_at=start,
        due_at=start + timedelta(hours=8),
        slept_seconds=0,
        interruptions=0,
        updated_at=start,
    )
    assert not _should_finish_sleep_on_wakeup(early_act, start + timedelta(minutes=40), explicit_awake=False)

    # 2. Morning 07:48 after 2 prior night interrupts and 376m (78.3%) slept -> MUST finish cleanly!
    morning_now = start + timedelta(hours=7, minutes=18)
    morning_act = _sleep_activity(
        started_at=start,
        due_at=shifted_due,
        slept_seconds=376 * 60,
        interruptions=2,
        updated_at=morning_now,
    )
    assert _should_finish_sleep_on_wakeup(morning_act, morning_now, explicit_awake=False)

    # 3. Past nominal wake + 30m (09:05) with >=50% slept even if due_at shifted -> MUST finish!
    late_now = start + timedelta(hours=8, minutes=35)
    late_act = _sleep_activity(
        started_at=start,
        due_at=start + timedelta(hours=11),
        slept_seconds=260 * 60,
        interruptions=1,
        updated_at=late_now,
    )
    assert _should_finish_sleep_on_wakeup(late_act, late_now, explicit_awake=False)

    # 4. Afternoon nap interrupted twice -> finishes cleanly without looping.
    nap_start = datetime(2026, 12, 23, 7, 35, tzinfo=timezone.utc)
    nap_act = _sleep_activity(
        started_at=nap_start,
        due_at=nap_start + timedelta(hours=2),
        target_minutes=45,
        slept_seconds=10 * 60,
        interruptions=2,
        kind="nap",
        updated_at=nap_start + timedelta(minutes=38),
    )
    assert _should_finish_sleep_on_wakeup(nap_act, nap_start + timedelta(minutes=38), explicit_awake=False)


def test_zone_c_group_elision_eliminates_pink_elephant_survives_rewrites_and_reset():
    tracker = ZoneCStateFingerprintTracker()
    base = datetime(2026, 12, 23, 0, 50, tzinfo=timezone.utc)

    def _details(rev: int, *, sleep_state: str, room: str, prose: str, hhmm: str, period: str = "上午"):
        return {
            "companion_background": {
                "sections": [
                    {
                        "title": "角色当前状态",
                        "materials": [
                            {
                                "kind": "role_state",
                                "content": {
                                    "simulation": {
                                        "state": "saved",
                                        "revision": rev,
                                        "sleep_execution": {"state": sleep_state},
                                        "values": {
                                            "sleep_level": "sleepy" if sleep_state != "awake" else "awake",
                                            "busy_level": "free" if sleep_state != "awake" else "busy",
                                            "room_category": room,
                                            "mood": prose,
                                        },
                                    }
                                },
                            }
                        ],
                    }
                ]
            },
            "conversation": {
                "local_calendar_context": {
                    "local_date": "2026-12-23",
                    "weekday": "周三",
                    "local_time": hhmm,
                    "period": period,
                    "timezone": "Asia/Shanghai",
                }
            },
            "world_location": {"room": "卧室" if room == "bedroom" else "琴房"},
        }

    # Turn 1: fresh morning state shown once cleanly.
    d1 = _details(1724, sleep_state="interrupted", room="bedroom", prose="脑子还糊糊的，暖被窝里犯懒", hhmm="08:50")
    out1, m1 = tracker.slim_details(
        d1,
        window_key="grp:1",
        conversation_cid="cid-g1",
        turn_ref="t1",
        host_history_len=4,
        now=base,
        persisted_in_history=False,
        elide_in_flow_temporal=True,
        elide_repeated_somatic=True,
    )
    assert not m1["role_state_somatic_elided"]
    assert not m1["temporal_elided"]
    scene1 = render_companion_scene(out1, elide_temporal=m1["temporal_elided"], elide_somatic=m1["role_state_somatic_elided"])
    assert "[此刻时空]" in scene1
    assert "[身心体感]" in scene1

    # Turn 2: maintenance rewrote rev 1724 -> 1725 in same bedroom/interrupted semantic state + /reset shrank history!
    d2 = _details(1725, sleep_state="interrupted", room="bedroom", prose="冬日早上窝在暖被窝里犯懒", hhmm="08:56")
    out2, m2 = tracker.slim_details(
        d2,
        window_key="grp:1",
        conversation_cid="cid-g1",
        turn_ref="t2",
        host_history_len=0,  # /reset happened!
        now=base + timedelta(minutes=6),
        persisted_in_history=False,
        elide_in_flow_temporal=True,
        elide_repeated_somatic=True,
    )
    assert m2["role_state_somatic_elided"] is True
    assert m2["temporal_elided"] is True
    scene2 = render_companion_scene(out2, elide_temporal=m2["temporal_elided"], elide_somatic=m2["role_state_somatic_elided"])
    assert "[此刻时空]" not in scene2
    assert "[身心体感]" not in scene2
    assert "暖被窝" not in scene2
    assert ROLE_STATE_UNCHANGED_ANTI_REPEAT_NOTE not in scene2
    assert "[当前在场] 卧室" in scene2

    # Turn 3: rev=1729 transitions to awake + studio -> fresh state surfaces immediately!
    d3 = _details(1729, sleep_state="awake", room="studio", prose="坐到琴凳上慢慢找触键手感", hhmm="09:05")
    out3, m3 = tracker.slim_details(
        d3,
        window_key="grp:1",
        conversation_cid="cid-g1",
        turn_ref="t3",
        host_history_len=2,
        now=base + timedelta(minutes=15),
        persisted_in_history=False,
        elide_in_flow_temporal=True,
        elide_repeated_somatic=True,
    )
    assert m3["role_state_somatic_elided"] is False
    scene3 = render_companion_scene(out3, elide_temporal=m3["temporal_elided"], elide_somatic=m3["role_state_somatic_elided"])
    assert "[身心体感]" in scene3
    assert "触键手感" in scene3


def test_mode1_banter_fast_path_slims_heavy_zone_c_while_preserving_kv_prefix():
    from astrbot.core.agent.message import TextPart

    ev = NS(extra={}, unified_msg_origin="onebot:GroupMessage:grp-9")
    ev.get_extra = lambda k, d=None: ev.extra.get(k, d)
    ev.set_extra = lambda k, v: ev.extra.__setitem__(k, v)

    prompt = "固定系统提示词前缀"
    tools = NS(tools=["t1"])
    contexts = [{"role": "user", "content": "hi"}]
    parts = [TextPart(text="<companion_scene>\n[此刻时空] 08:50\n[身心体感] 暖被窝\n</companion_scene>").mark_as_temp()]
    req = NS(system_prompt=prompt, func_tool=tools, contexts=contexts, image_urls=[], audio_urls=[], extra_user_content_parts=parts)
    state = {}
    app = NS(config={"runtime": {"group_banter_fast_path_enabled": True, "group_banter_fast_path_provider_id": "", "group_banter_fast_path_thinking_mode": "low"}})
    bundle = NS(
        is_laya_bundle=True, source="laya", turn_posture="playful", turn_tone="neutral",
        group_mood="banter", tool_need="none", media_request="none",
        memory_recall_need="none", host_tool_hint="none", active_extension_control="none",
    )
    details = {
        "group_participation_hint": {"reason": "banter"},
        "companion_background": {"sections": [{"title": "角色当前状态", "content": "暖被窝"}]},
        "conversation": {"almanac": "宜忌"},
        "world_location": {"room": "卧室"},
    }
    activated = _maybe_apply_group_banter_fast_path(
        ev, req, state=state, prepared={"channel": "group", "laya_turn_bundle": bundle},
        details=details, application=app, parts=parts, use_scene=True,
    )
    assert activated is True
    # KV prefix 100% unchanged!
    assert req.system_prompt == prompt
    assert req.func_tool is tools
    assert req.contexts is contexts
    # Heavy bedroom/almanac/clock Zone C payload was slimmed!
    joined_parts = "\n".join(getattr(p, "text", "") for p in parts)
    assert "暖被窝" not in joined_parts
    assert "[此刻时空]" not in joined_parts


def test_mid_chat_routine_lease_protects_recent_assistant_activity_up_to_15_minutes():
    now = datetime(2026, 12, 23, 2, 36, 23, tzinfo=timezone.utc)
    replies = [{"at": (now - timedelta(seconds=16)).isoformat(), "text": "我这正吃早饭呢"}]
    lease = infer_mid_chat_routine_lease(replies, now=now)
    assert lease is not None
    assert lease["kind"] == "mid_chat_routine_lease"
    assert lease["remaining_minutes"] == 15

    # Beyond 15m window -> lease naturally expires.
    old_replies = [{"at": (now - timedelta(minutes=16)).isoformat(), "text": "我这正吃早饭呢"}]
    assert infer_mid_chat_routine_lease(old_replies, now=now) is None

    # Existing explicit active_life_lease is preserved untouched.
    assert infer_mid_chat_routine_lease(replies, now=now, existing_lease={"locked_until": "2026-12-23T03:00:00Z"}) is None


def test_group_network_daily_anchor_never_dumps_raw_python_dict_repr():
    doc = {
        "version": "relationships.group-network.v1",
        "members": {
            "1538054427": {
                "account_id": "1538054427",
                "aliases": [{"value": "有所思"}],
                "message_count": 88,
                "active_days": 12,
                "first_seen": "2026-12-01T00:00:00+00:00",
                "last_seen": "2026-12-23T00:00:00+00:00",
            }
        },
        "edges": {},
        "updated_at": "2026-12-23T00:00:00+00:00",
    }
    anchor, _ = render_group_network_daily_anchor(doc, group_id="1032290619")
    assert "{" not in anchor
    assert "message_count" not in anchor
    assert "1538054427(有所思·常驻熟人)" in anchor


def test_group_feeling_only_projection_omits_sleep_prose_when_awake_and_keeps_presence():
    sim = {
        "state": "saved",
        "values": {
            "mood": "状态平稳",
            "sleep": "清晨刚醒有点赖床",
            "busy": "在琴房练指法",
            "presence": "琴房练琴",
        },
        "sleep_execution": {"state": "awake"},
    }
    projected = project_feeling_only_simulation(sim, scope_kind=ScopeKind.GROUP)
    assert "sleep" not in projected.get("values", {})
    assert projected["values"]["presence"] == "琴房练琴"
