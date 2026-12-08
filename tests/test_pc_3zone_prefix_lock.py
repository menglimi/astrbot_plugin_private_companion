"""Regression tests for 3-zone KV-Cache prefix locking across 20 consecutive turns."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import random
from types import SimpleNamespace as NS
import unittest

from astrbot.core.agent.message import Message
from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA, inject_core_reply_prompt
from astrbot_host.core_reply_context import (
    build_core_reply_prompt,
    invalidate_daily_pin_cache,
)
from astrbot_host.core_reply_extra_slimmer import DailyPinnedHoistCache
from astrbot_host.core_reply_history_guard import canonicalize_request_tools
from astrbot_host.core_reply_media_prompt import (
    finalize_core_reply_media_prompt,
    finalize_core_reply_media_request,
)
from astrbot_host.kv_prefix_drift_guard import (
    KVPrefixDriftGuard,
    observe_core_request_kv_prefix_drift,
    verify_agent_begin_system_prefix_invariant,
)
from companion_v2.conversation.foreground import ContextContribution, ContributionState
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.execution.models import stamp
from companion_v2.foundation.refs import ScopeKind


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _tools_sha256(toolset) -> str:
    payload = [
        {"name": getattr(t, "name", ""), "description": getattr(t, "description", "")}
        for t in (getattr(toolset, "tools", ()) or ())
    ]
    return _sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True))


def _private_context(key: str = "priv:user-lock-1", role: str = "role-lock-1"):
    return NS(
        key=key,
        scope=NS(
            kind=ScopeKind.PRIVATE,
            installation_id="inst-lock",
            platform="aiocqhttp",
            bot_id="bot-lock",
            account_id="acc-lock",
            native_scope_id="user-lock",
        ),
        actor=NS(principal=NS(native_account_id="user-lock")),
        role_binding=NS(role=role),
    )


def _stub_messages(**overrides):
    base = {
        "acquaintance": NS(card_contribution=lambda *_a, **_kw: None),
        "cross_window_context": None,
        "knowledge": None,
        "proactive_inspirations": None,
        "relationship_profile_context": None,
        "memory_context": None,
        "relationship_context": None,
        "life_context": None,
        "role_growth_context": None,
        "role_self_review_context": None,
        "open_items_context": None,
        "role_state_context": None,
        "role_profile_context": None,
        "expression_style_context": None,
    }
    base.update(overrides)
    return NS(**base)


def _stub_settings():
    return {
        "guidance": "",
        "calendar_enabled": False,
        "current_time_enabled": False,
        "calendar_timezone": "Asia/Shanghai",
        "platform_enabled": False,
        "model_route_enabled": False,
        "configured_modalities_enabled": False,
    }


class _FakeEvent:
    def __init__(self, umo: str = "aiocqhttp:FriendMessage:user-lock"):
        self.unified_msg_origin = umo
        self._extras: dict[str, object] = {}

    def get_extra(self, key: str, default=None):
        return self._extras.get(key, default)

    def set_extra(self, key: str, value: object) -> None:
        self._extras[key] = value


class ThreeZonePrefixLockTests(unittest.TestCase):
    def test_empty_sentinel_prevents_midday_empty_to_nonempty_system_drift_with_zero_loss(self):
        growth_state = {"items": []}
        review_state = {"items": []}
        card_state = {"card": None}
        rel_state = {"text": ""}

        class _GrowthOwner:
            def capture(self, ctx, at, **_kw):
                return {"captured_at": stamp(at), "items": list(growth_state["items"])}

            def contributions(self, snap, ctx, at):
                if not snap["items"]:
                    return ()
                return (
                    ContextContribution(
                        "growth-meta", "role.growth", "role_growth_context",
                        ContributionState.READY,
                        json.dumps({"context_at": snap["captured_at"], "selection_partial": False}),
                    ),
                    ContextContribution(
                        "growth-1", "role.growth", "role_growth_skill",
                        ContributionState.READY,
                        json.dumps({"title": snap["items"][0]}),
                    ),
                )

        class _ReviewOwner:
            def capture(self, ctx, at, **_kw):
                return {"captured_at": stamp(at), "items": list(review_state["items"])}

            def contributions(self, snap, ctx, at):
                if not snap["items"]:
                    return ()
                return (
                    ContextContribution(
                        "review-1", "role.self_review", "self_review_guidance",
                        ContributionState.READY,
                        json.dumps({"context_at": snap["captured_at"], "note": snap["items"][0]}),
                    ),
                )

        class _RelOwner:
            def capture(self, ctx, at):
                return {"text": rel_state["text"]}

            def instruction(self, snap, ctx):
                return snap["text"]

        app = NS(
            runtime=None,
            background_history=None,
            messages=_stub_messages(
                acquaintance=NS(card_contribution=lambda *_a, **_kw: card_state["card"]),
                role_growth_context=_GrowthOwner(),
                role_self_review_context=_ReviewOwner(),
                relationship_profile_context=_RelOwner(),
            ),
            perception_settings=NS(capture=lambda *_a: {"settings": _stub_settings()}),
            router=NS(profiles={}),
        )
        ctx = _private_context()
        t1 = datetime(2026, 12, 7, 1, 0, 0, 111111, tzinfo=timezone.utc)
        t2 = datetime(2026, 12, 7, 4, 0, 0, 222222, tzinfo=timezone.utc)
        next_day = datetime(2026, 12, 8, 1, 0, 0, 333333, tzinfo=timezone.utc)

        # Turn 1: all four Layer-2 sections start empty and pin empty sentinels.
        p1 = build_core_reply_prompt(app, ctx, NS(text="早安", event_id="e1"), at=t1)
        self.assertEqual(p1.stable_instruction, "")

        # Mid-day: all four sections receive brand-new data on the same local day.
        growth_state["items"] = ["新增午间钢琴目标"]
        review_state["items"] = ["新增午间自检建议"]
        card_state["card"] = ContextContribution(
            "card-1", "person.acquaintance", "person_card", ContributionState.READY,
            json.dumps({"nickname": "小星", "context_at": stamp(t2), "msg_count": 3}),
        )
        rel_state["text"] = "【关系档案】熟络搭档"

        p2 = build_core_reply_prompt(app, ctx, NS(text="中午好", event_id="e2"), at=t2)
        # Layer-2 system_prompt stays byte-identical (0% KV-Cache miss).
        self.assertEqual(_sha256(p2.stable_instruction), _sha256(p1.stable_instruction))
        # Zero information loss: newly arrived mid-day content routes to Zone C.
        self.assertIn("新增午间钢琴目标", p2.context_instruction)
        self.assertIn("新增午间自检建议", p2.context_instruction)
        self.assertIn("小星", p2.context_instruction)
        self.assertIn("熟络搭档", p2.context_instruction)

        # Next local day cleanly promotes all four into Layer-2 without manual invalidation.
        p3 = build_core_reply_prompt(app, ctx, NS(text="第二天早安", event_id="e3"), at=next_day)
        self.assertIn("新增午间钢琴目标", p3.stable_instruction)
        self.assertIn("新增午间自检建议", p3.stable_instruction)
        self.assertIn("小星", p3.stable_instruction)
        self.assertIn("熟络搭档", p3.stable_instruction)
        self.assertNotIn("context_at", p3.stable_instruction)

    def test_midday_person_card_static_and_relationship_profile_updates_preserve_layer2(self):
        nickname = ["旧称呼"]
        rel_stage = ["【关系档案】初始阶段"]

        def _card(_ctx, at):
            return ContextContribution(
                "card-1", "person.acquaintance", "person_card", ContributionState.READY,
                json.dumps({
                    "nickname": nickname[0],
                    "captured_at": stamp(at),
                    "msg_count": 10,
                }),
            )

        app = NS(
            runtime=None,
            background_history=None,
            messages=_stub_messages(
                acquaintance=NS(card_contribution=_card),
                relationship_profile_context=NS(
                    capture=lambda *_a: {"text": rel_stage[0]},
                    instruction=lambda snap, _ctx: snap["text"],
                ),
            ),
            perception_settings=NS(capture=lambda *_a: {"settings": _stub_settings()}),
            router=NS(profiles={}),
        )
        ctx = _private_context()
        t1 = datetime(2026, 12, 7, 2, 0, 0, 100001, tzinfo=timezone.utc)
        t2 = datetime(2026, 12, 7, 5, 0, 0, 200002, tzinfo=timezone.utc)

        p1 = build_core_reply_prompt(app, ctx, NS(text="你好", event_id="e1"), at=t1)
        self.assertIn("旧称呼", p1.stable_instruction)
        self.assertIn("初始阶段", p1.stable_instruction)
        self.assertNotIn("captured_at", p1.stable_instruction)

        nickname[0] = "新称呼"
        rel_stage[0] = "【关系档案】默契升级"
        p2 = build_core_reply_prompt(app, ctx, NS(text="继续聊", event_id="e2"), at=t2)
        # Layer-2 stays byte-identical while updated fields appear in Zone C delta.
        self.assertEqual(_sha256(p2.stable_instruction), _sha256(p1.stable_instruction))
        self.assertIn("新称呼", p2.context_instruction)
        self.assertIn("默契升级", p2.context_instruction)

        # Explicit invalidation refreshes Layer-2 immediately.
        invalidate_daily_pin_cache(app, context_key=ctx.key)
        p3 = build_core_reply_prompt(app, ctx, NS(text="刷新后", event_id="e3"), at=t2 + timedelta(seconds=10))
        self.assertIn("新称呼", p3.stable_instruction)
        self.assertIn("默契升级", p3.stable_instruction)

    def test_20_consecutive_turns_sha256_system_and_tools_strictly_constant(self):
        """20 consecutive same-day turns with microsecond drift, shuffled tools, and media finalization."""
        rng = random.Random(20261207)
        base_tools = [
            NS(name="companion_v2_memory_query", description="query memory"),
            NS(name="astr_kb_search", description="search kb"),
            NS(name="map_look_around", description="look around"),
            NS(name="memory_companion_recall", description="recall"),
            NS(name="companion_v2_calendar_query", description="calendar"),
        ]
        nickname = ["阿晨"]
        rel_text = ["【关系档案】长期伙伴"]

        class _GrowthOwner:
            def capture(self, ctx, at, **_kw):
                return {"captured_at": stamp(at)}

            def contributions(self, snap, ctx, at):
                return (
                    ContextContribution(
                        "g-ctx", "role.growth", "role_growth_context", ContributionState.READY,
                        json.dumps({"context_at": snap["captured_at"], "selection_partial": False}),
                    ),
                    ContextContribution(
                        "g-1", "role.growth", "role_growth_skill", ContributionState.READY,
                        json.dumps({"title": "练习水彩"}),
                    ),
                )

        class _ReviewOwner:
            def capture(self, ctx, at, **_kw):
                return {"captured_at": stamp(at)}

            def contributions(self, snap, ctx, at):
                return (
                    ContextContribution(
                        "sr-1", "role.self_review", "self_review_guidance", ContributionState.READY,
                        json.dumps({"captured_at": snap["captured_at"], "next_action": "保持自然口吻"}),
                    ),
                )

        app = NS(
            runtime=None,
            background_history=None,
            messages=_stub_messages(
                acquaintance=NS(
                    card_contribution=lambda _ctx, at: ContextContribution(
                        "card-20", "person.acquaintance", "person_card", ContributionState.READY,
                        json.dumps({"nickname": nickname[0], "context_at": stamp(at), "msg_count": rng.randint(1, 99)}),
                    )
                ),
                relationship_profile_context=NS(
                    capture=lambda *_a: {"text": rel_text[0]},
                    instruction=lambda snap, _ctx: snap["text"],
                ),
                role_growth_context=_GrowthOwner(),
                role_self_review_context=_ReviewOwner(),
            ),
            perception_settings=NS(capture=lambda *_a: {"settings": _stub_settings()}),
            router=NS(profiles={}),
        )
        ctx = _private_context()
        guard = KVPrefixDriftGuard()
        base_time = datetime(2026, 12, 7, 2, 0, 0, 0, tzinfo=timezone.utc)
        policy = VoiceReplyPolicy(generation_mode="model_tag", language="zh")

        sys_hashes: list[str] = []
        tool_hashes: list[str] = []

        for turn in range(20):
            at = base_time + timedelta(minutes=turn * 7, microseconds=100003 * (turn + 1))
            if turn == 10:
                # Mid-day mutations must not move Layer-2 system_prompt hash.
                nickname[0] = "阿晨改名"
                rel_text[0] = "【关系档案】午后微调"

            built = build_core_reply_prompt(
                app, ctx, NS(text=f"第{turn + 1}轮消息", event_id=f"ev-{turn}"), at=at,
            )
            event = _FakeEvent()
            event.set_extra(
                CORE_REPLY_CONTEXT_EXTRA,
                {
                    "prepared": {
                        "channel": "private",
                        "origin_key": ctx.key,
                        "event_ref": f"ref-{turn}",
                        "stable_prompt_instruction": built.stable_instruction,
                        "configured_voice_reply_policy": policy,
                        "voice_reply_policy": policy if turn % 2 == 0 else None,
                    },
                    "_reaction_reply": {"capable": True, "enabled": turn % 3 == 0},
                    "_native_tool_names": ("send_message_to_user",),
                },
            )
            shuffled = list(base_tools)
            rng.shuffle(shuffled)
            req = NS(
                system_prompt="基础角色人格：温暖自然。",
                prompt=f"第{turn + 1}轮消息",
                func_tool=NS(tools=shuffled),
            )

            # Hook order: inject (250000) -> media finalize (-1000001) -> tool sort (-1000002) -> drift sentinel (-1000003).
            inject_core_reply_prompt(event, req)
            finalize_core_reply_media_request(event, req)
            canonicalize_request_tools(req)
            obs = observe_core_request_kv_prefix_drift(guard, event, req, now=at)

            # Simulate SDK building run_context.messages[0] from finalized req.system_prompt.
            sys_msg = Message(role="system", content=req.system_prompt)
            run_context = NS(messages=[sys_msg, Message(role="user", content=req.prompt)])

            # on_agent_begin must perform ZERO mutation on messages[0], and invariant must hold.
            before_agent_begin = run_context.messages[0].content
            finalize_core_reply_media_prompt(event, run_context)
            self.assertEqual(run_context.messages[0].content, before_agent_begin)
            self.assertTrue(verify_agent_begin_system_prefix_invariant(event, run_context))
            self.assertIsNotNone(obs)
            if turn > 0:
                self.assertEqual(obs.status, "stable")
                self.assertFalse(obs.system_drifted)
                self.assertFalse(obs.tools_drifted)

            sys_hashes.append(_sha256(req.system_prompt))
            tool_hashes.append(_tools_sha256(req.func_tool))

        self.assertEqual(len(set(sys_hashes)), 1)
        self.assertEqual(len(set(tool_hashes)), 1)

    def test_hoists_group_behavior_native_image_skips_delegated_legacy_and_strips_nested_msg_count(self):
        from companion_v2.conversation.behavior.prompts import INSTRUCTION as GROUP_BEHAVIOR_INSTRUCTION
        from companion_v2.conversation.foreground import ContextContribution, ContributionState
        from astrbot_host.core_reply_perception import _structured_background, build_static_contract
        from astrbot_host.core_reply_image_prompt import (
            _ATTACHMENT_GUIDANCE_STATIC,
            _attachment_guidance,
            inject_core_image_prompt,
        )
        from astrbot_host.core_reply_extra_slimmer import split_person_card_static_and_dynamic
        from astrbot_host.core_reply_context import build_core_reply_prompt

        # 1. Group static contract hoists GROUP_BEHAVIOR_INSTRUCTION into Zone A
        #    and _structured_background strips it from materials[0].content.behavior.
        contract, hoisted_rules, channel = build_static_contract(ScopeKind.GROUP)
        self.assertEqual(channel, "group")
        self.assertIn(GROUP_BEHAVIOR_INSTRUCTION.strip(), contract)
        prepared_group = {
            "prompt_context_instruction": "BG",
            "prompt_context_blocks": [
                {
                    "title": "群聊参与参考",
                    "instruction": "STATIC_PARTICIPATION_INSTR",
                    "materials": [
                        {
                            "kind": "group_participation_facts",
                            "content": {
                                "current_speaker": "u1",
                                "behavior": GROUP_BEHAVIOR_INSTRUCTION + '\n{"habits":[]}',
                            },
                        }
                    ],
                }
            ],
        }
        bg = _structured_background(
            prepared_group,
            "BG",
            hoisted_rules=hoisted_rules,
            hoisted_channel="group",
        )
        mat_content = bg["sections"][0]["materials"][0]["content"]
        self.assertNotIn("【群聊互动习惯】", mat_content["behavior"])
        self.assertIn('{"habits":[]}', mat_content["behavior"])

        # 2. <companion_v2_native_image> attachment static guidance hoisted to Zone A;
        #    per-turn note carries only dynamic count/indices (<60 chars).
        fake_session = NS(
            state={},
            image_locators=(NS(images=[b"img1"]),),
            prepared={"native_input": NS(text="按这张来", images=[b"img1"])},
            application=NS(messages=NS(reference_materials=None), native_tool_port=None),
            context=_private_context(),
        )
        turn_attachment = _attachment_guidance(fake_session)
        self.assertIn("附了 1 张图", turn_attachment)
        self.assertLess(len(turn_attachment), 80)
        self.assertNotIn("reference_indices=[]", turn_attachment)
        from companion_v2.conversation.media.output_settings import DEFAULTS as IMAGE_OUTPUT_DEFAULTS
        req_img = NS(system_prompt="SYS")
        offered = (NS(spec=NS(action="image.edit")),)
        inject_core_image_prompt(
            fake_session,
            req_img,
            offered,
            {
                **IMAGE_OUTPUT_DEFAULTS,
                "enabled": True,
                "allow_user_requests": True,
                "trigger_mode": "always",
                "image_delivery_mode": "auto_send",
                "subject_mode": "auto",
            },
        )
        self.assertIn(_ATTACHMENT_GUIDANCE_STATIC, req_img.system_prompt)
        self.assertLess(len(fake_session.state["_turn_notes"]["image"]), 120)

        # 3. #1272 residual: nested incrementing msg_count / message_count stripped from Zone A person_card_static.
        card_mat = ContextContribution(
            contribution_id="pc-nested",
            owner="acquaintance",
            purpose="person_card",
            state=ContributionState.READY,
            payload=json.dumps({
                "nickname": "阿晨",
                "msg_count": 42,
                "total": {"msg_count": 100, "active_days": 12, "note": "熟人"},
                "groups": {"g1": {"message_count": 58, "role": "朋友"}},
            }, ensure_ascii=False),
        )
        static_mat, dynamic_mat = split_person_card_static_and_dynamic(card_mat)
        self.assertIsNotNone(static_mat)
        self.assertIsNotNone(dynamic_mat)
        self.assertNotIn("msg_count", static_mat.payload)
        self.assertNotIn("message_count", static_mat.payload)
        self.assertNotIn("active_days", static_mat.payload)
        parsed_static = json.loads(static_mat.payload)
        self.assertEqual(parsed_static["total"]["note"], "熟人")
        self.assertEqual(parsed_static["groups"]["g1"]["role"], "朋友")

        # 4. #1272 residual: mem_delegated=True skips legacy_memory query and Zone A feature flag.
        legacy_called = []

        class _DelegatedMem:
            def delegated(self, _ctx=None):
                return True

        class _LegacyGuard:
            def query(self, *a, **kw):
                legacy_called.append(True)
                return ()

        app_del = NS(
            runtime=None,
            messages=NS(
                acquaintance=NS(card_contribution=lambda *_a, **_kw: None),
                memory_context=_DelegatedMem(),
            ),
            memory=NS(
                query=NS(legacy=_LegacyGuard()),
                writer=NS(access=NS(policy_for=lambda _c: NS(automatic_context=True, context_items=3))),
            ),
            perception_settings=NS(capture=lambda *_a: {"settings": _stub_settings()}),
            router=NS(profiles={}),
        )
        built_del = build_core_reply_prompt(
            app_del,
            _private_context(),
            NS(text="你好", event_id="ev-del"),
            at=datetime(2026, 12, 8, 2, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(legacy_called, [])
        self.assertFalse((built_del.static_contract_features or {}).get("legacy_memory", True))


if __name__ == "__main__":
    unittest.main()
