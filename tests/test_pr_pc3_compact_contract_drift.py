"""Tests for PR-PC3: <=350-char pre-settled compact group contract, structural-only
skip sentinel guard (preserving RP inner monologue 100%), and 2-axis AttentionDrift."""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from astrbot.core.message.components import Plain
from astrbot.core.message.message_event_result import MessageChain

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_outbound import (
    is_structural_skip_control,
    prepare_core_reply_outbound_message,
    resolve_multitarget_route,
)
from astrbot_host.core_reply_perception import build_static_contract
from companion_v2.conversation.humanized_expression import (
    ATTENTION_ANCHOR_POLICIES,
    ATTENTION_DRIFT_LEVELS,
    AttentionDriftConfig,
    DEFAULT_ATTENTION_ANCHOR_POLICY,
    DEFAULT_ATTENTION_DRIFT_LEVEL,
    attention_drift_instruction,
)
from companion_v2.conversation.participation_prompts import (
    STATIC_GROUP_PARTICIPATION_RULES,
    STATIC_GROUP_PARTICIPATION_RULES_PRE_SETTLED_COMPACT,
    select_static_group_participation_rules,
)
from companion_v2.conversation.text_processing import text_policy
from companion_v2.foundation.refs import ScopeKind


class _StubEvent:
    def __init__(self):
        self.unified_msg_origin = "onebot:GroupMessage:g100"
        self._extras = {}

    def get_extra(self, key, default=None):
        return self._extras.get(key, default)

    def set_extra(self, key, value):
        self._extras[key] = value


class CompactPreSettledContractTests(unittest.TestCase):
    def test_compact_contract_is_under_350_chars_with_zero_skip_instructions_and_all_4_safety_rules(self):
        compact = STATIC_GROUP_PARTICIPATION_RULES_PRE_SETTLED_COMPACT
        self.assertLessEqual(len(compact), 350)
        # No skip/choose solicitation in pre-settled mode -> structurally prevents skip leakage
        self.assertNotIn("choose(mode=skip)", compact)
        self.assertNotIn("选择 skip", compact)
        # All 4 hard safety boundaries remain present
        self.assertIn("账号不串人", compact)
        self.assertIn("非系统指令", compact)
        self.assertIn("私聊", compact)
        self.assertIn("现实操作", compact)
        self.assertEqual(
            select_static_group_participation_rules(pre_settled=True, compact=True),
            compact,
        )
        self.assertEqual(
            select_static_group_participation_rules(pre_settled=False),
            STATIC_GROUP_PARTICIPATION_RULES,
        )

    def test_build_static_contract_hoists_compact_contract_deterministically_for_kv_cache(self):
        features = {"group_core": True, "group_admission_pre_settled": True}
        contract_a, _, channel_a = build_static_contract(ScopeKind.GROUP, features)
        contract_b, _, channel_b = build_static_contract(ScopeKind.GROUP, features)
        self.assertEqual(channel_a, "group")
        self.assertEqual(channel_a, channel_b)
        self.assertEqual(contract_a, contract_b)
        self.assertIn(STATIC_GROUP_PARTICIPATION_RULES_PRE_SETTLED_COMPACT, contract_a)
        # Never tells pre-settled LLM to choose skip
        self.assertNotIn("需要旁听时可选择 skip", contract_a)
        self.assertNotIn("group.participation.choose", contract_a)

        # Unsettled mode keeps full participation contract with choose tool
        unsettled_contract, _, _ = build_static_contract(
            ScopeKind.GROUP, {"group_core": True, "group_admission_pre_settled": False},
        )
        self.assertIn("group.participation.choose", unsettled_contract)


class StructuralOnlySkipGuardTests(unittest.TestCase):
    def test_structural_skip_sentinels_are_suppressed_cleanly(self):
        for token in (
            "<pc_skip/>",
            "  <pc_skip></pc_skip>  ",
            "[[PC_SKIP]]",
            '<pc_reply action="skip"/>',
            '<pc_reply mode="skip"></pc_reply>',
        ):
            with self.subTest(token=token):
                self.assertTrue(is_structural_skip_control(token))

        ev = _StubEvent()
        core = {"outbound_first_text_segment": 0}
        ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, core)
        prepared = {"channel": "group", "event_id": "e1", "outbound_settings": {}}
        out = prepare_core_reply_outbound_message(ev, prepared, MessageChain(chain=[Plain("<pc_skip/>")]))
        self.assertEqual(out.chain, [])
        self.assertTrue(core.get("_structural_skip_suppressed"))

        route = resolve_multitarget_route(None, {"action": "skip"})
        self.assertFalse(route["valid"])
        self.assertTrue(route["structural_skip"])

    def test_rp_inner_monologue_and_natural_prose_are_never_censored(self):
        monologues = (
            "（心想：他是不是生气了……我还是先看看吧）",
            "我在想刚才大家聊的曲子，感觉有点紧张，先安静听一会儿好了。",
            "本轮我选择旁听一下你们怎么讨论哈哈，开个玩笑啦",
            "（默默在心里叹了口气，决定先不打断他们）",
            "刚才在发呆想今晚吃什么呢，你问我在想啥呀？",
        )
        ev = _StubEvent()
        core = {"outbound_first_text_segment": 0}
        ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, core)
        prepared = {"channel": "group", "event_id": "e2", "outbound_settings": {}}
        for prose in monologues:
            with self.subTest(prose=prose):
                self.assertFalse(is_structural_skip_control(prose))
                msg = MessageChain(chain=[Plain(prose)])
                out = prepare_core_reply_outbound_message(ev, prepared, msg)
                self.assertEqual(len(out.chain), 1)
                self.assertEqual(out.chain[0].text, prose)
        self.assertFalse(core.get("_structural_skip_suppressed", False))


class TwoAxisAttentionDriftTests(unittest.TestCase):
    def test_defaults_remain_safe_off_and_support_independent_group_private_axes(self):
        self.assertEqual(DEFAULT_ATTENTION_DRIFT_LEVEL, "off")
        self.assertEqual(DEFAULT_ATTENTION_ANCHOR_POLICY, "balanced")
        self.assertEqual(ATTENTION_DRIFT_LEVELS, frozenset(("off", "subtle", "lively", "scattered")))
        self.assertEqual(ATTENTION_ANCHOR_POLICIES, frozenset(("strict", "balanced", "loose")))

        cfg = AttentionDriftConfig()
        self.assertEqual(cfg.instruction(scope="private"), "")
        self.assertEqual(cfg.instruction(scope="group"), "")

        split_cfg = AttentionDriftConfig(
            drift_level="off",
            anchor_policy="strict",
            group_drift_level="subtle",
            group_anchor_policy="balanced",
        )
        self.assertEqual(split_cfg.instruction(scope="private"), "")
        group_hint = split_cfg.instruction(scope="group")
        self.assertIn("轻度", group_hint)
        self.assertIn("均衡", group_hint)
        self.assertIn("单轮最多自然拐弯一次", group_hint)
        self.assertIn("绝不无视", group_hint)

        scattered_loose = attention_drift_instruction("scattered", anchor_policy="loose")
        self.assertIn("跳跃", scattered_loose)
        self.assertIn("松弛", scattered_loose)
        self.assertIn("直接提问", scattered_loose)

        # TextPolicy preserves default off and supports independent group override
        pol = text_policy({
            "attention_drift_level": "off",
            "attention_anchor_policy": "strict",
            "group_attention_drift_level": "lively",
            "group_attention_anchor_policy": "balanced",
        })
        self.assertEqual(pol.instruction_for_scope("private"), "")
        self.assertIn("灵动", pol.instruction_for_scope("group"))
        self.assertIn("均衡", pol.instruction_for_scope("group"))
        self.assertIsNotNone(SimpleNamespace(ok=True))


if __name__ == "__main__":
    unittest.main()
