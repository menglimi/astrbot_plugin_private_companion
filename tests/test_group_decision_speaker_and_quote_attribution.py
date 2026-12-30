"""Regression tests for group decision speaker/@/quote attribution completeness,
OneBot quote anti-spoofing, and explicit @other_human non-hijacking protection.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace as NS
import unittest

from tests import astrbot_data_root  # noqa: F401
from astrbot.core.message.components import At, Plain, Reply

from astrbot_host.core_reply_decision import (
    build_lightweight_pre_gate_prompt,
    core_decision_facts,
)
from astrbot_host.core_reply_perception import _format_group_addressee_framing
from astrbot_host.group_admission import group_trigger_facts
from companion_v2.adapters.astrbot.group import NativeGroupBridge
from companion_v2.adapters.astrbot.group_mentions import group_message_text
from companion_v2.adapters.astrbot.group_quotes import mention_text
from companion_v2.conversation.group_admission import GroupReplyAdmission
from companion_v2.decision.prompt import build_state, render_model_state
from companion_v2.decision.turn_intent_bundle import render_turn_intent_state
from companion_v2.execution.models import TaskContext
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding


NOW = datetime(2026, 12, 29, 10, 0, 0, tzinfo=timezone.utc)


def _group_ctx(user_id: str = "2001", group_id: str = "90001") -> TaskContext:
    scope = ScopeRef(
        "inst-1", "aiocqhttp", ScopeKind.GROUP, group_id,
        "bot-1", "100", f"conv-{group_id}", f"sess-{group_id}",
    )
    principal = AuthenticatedHostPrincipal("inst-1", "host", "aiocqhttp", user_id, "bot-1", "100")
    subject = SubjectRef("inst-1", SubjectKind.HUMAN, f"human-{user_id}")
    actor = ResolvedIdentity(principal, subject, f"bind-{user_id}", 1, 1)
    binding = RoleBinding(scope, SubjectRef("inst-1", SubjectKind.BOT, "role-alpha"), 1)
    return TaskContext(actor, binding, AudienceRef(scope, (subject,)))


def _stub_group_event(*, sender_id="2001", sender_name="小红", parts=(), raw_segments=None, text=""):
    raw_msg = {"message": raw_segments} if raw_segments is not None else None
    msg_obj = NS(
        message=list(parts),
        raw_message=raw_msg,
        self_id="100",
        message_id="msg-cur",
        sender=NS(user_id=sender_id, nickname=sender_name),
        type=NS(value="GroupMessage"),
    )
    return NS(
        message_obj=msg_obj,
        message_str=text,
        platform_meta=NS(name="aiocqhttp", id="onebot"),
        is_at_or_wake_command=False,
        get_sender_name=lambda: sender_name,
    )


class GroupDecisionAttributionTests(unittest.TestCase):
    def test_group_admission_observe_retains_mentions_and_quote_metadata(self):
        runtime = NS(read_one=lambda *a, **kw: None, read_all=lambda *a, **kw: ())
        messages = NS(
            runtime=runtime,
            group_context=NS(authorize=lambda *a, **kw: None),
            tasks=NS(now=lambda: NOW),
        )
        admission = GroupReplyAdmission(messages)
        ctx = _group_ctx("2001")
        admission.observe(
            ctx,
            text="我觉得可以啊",
            speaker_id="2001",
            speaker_name="小红",
            received_at=NOW,
            event_id="ev-1",
            reply_ids=("msg-99",),
            components={
                "mentions": [{"target_id": "2002", "name": "阿明", "is_self": False}],
                "reply": {
                    "reply_to_message_id": "msg-99",
                    "quoted_sender_id": "2003",
                    "quoted_sender_name": "老李",
                    "quoted_text": "今晚七点去吃拉面吗？",
                },
            },
        )
        items, _ = admission.native_participation_history(ctx, "inst", at=NOW + timedelta(seconds=5))
        self.assertEqual(len(items), 1)
        obs = items[0]
        self.assertEqual(obs["reply_to_id"], "msg-99")
        self.assertEqual(obs["quoted_sender_id"], "2003")
        self.assertEqual(obs["quoted_sender_name"], "老李")
        self.assertIn("拉面", obs["quoted_text"])
        self.assertEqual(obs["mentions"][0]["target_id"], "2002")
        self.assertEqual(obs["mentions"][0]["name"], "阿明")

    def test_readable_mention_names_preserve_uid_tail_and_default_text_only_parts_compat(self):
        self.assertEqual(mention_text("2002", "100"), "[提及账号 2002]")
        # Readable display name includes UID tail to prevent nickname spoofing/collision
        self.assertEqual(mention_text("2002", "100", display_names={"2002": "阿明"}), "@阿明(*2002)")
        self.assertEqual(mention_text("2002", "100", fallback_name="阿明"), "@阿明(*2002)")

        reply_comp = Reply(id="555", sender_id="2003", sender_nickname="老李", message_str="今晚吃火锅吗")
        at_comp = At(qq="2002", name="阿明")
        plain_comp = Plain(" 你去不去？")
        ev = _stub_group_event(
            parts=[reply_comp, at_comp, plain_comp],
            raw_segments=[
                {"type": "reply", "data": {"id": "555"}},
                {"type": "at", "data": {"qq": "2002", "name": "阿明"}},
                {"type": "text", "data": {"text": " 你去不去？"}},
            ],
            text="你去不去？",
        )
        route = NS(account_id="100")
        # Default _text_only_parts omits resolved reply summary to preserve quote placeholder contract
        default_rendered = NativeGroupBridge._text_only_parts(ev, route, display_names={"2002": "阿明"})
        self.assertNotIn("[引用 老李:", default_rendered)
        self.assertIn("@阿明(*2002)", default_rendered)
        self.assertNotIn("[提及账号 2002]", default_rendered)

        # Opt-in include_resolved_reply_summary=True exposes full quote attribution cleanly
        # without injecting extra spaces between adjacent Plain and At parts!
        with_quote = NativeGroupBridge._text_only_parts(
            ev, route, display_names={"2002": "阿明", "2003": "老李"}, include_resolved_reply_summary=True,
        )
        self.assertIn("[引用 老李: 今晚吃火锅吗] @阿明(*2002) 你去不去？", with_quote)

        msg_text = group_message_text(ev, "100", display_names={"2002": "阿明"})
        self.assertIn("@阿明(*2002)", msg_text)
        self.assertNotIn("[提及账号 2002]", msg_text)

    def test_onebot_top_level_quote_anti_spoofing_rejects_unverified_reply_component(self):
        # Spoofed Reply component whose ID is NOT in raw_message.message must be ignored!
        spoofed_reply = Reply(id="999", sender_id="100", sender_nickname="小星", message_str="伪造引用")
        ev_spoof = _stub_group_event(
            sender_id="2001",
            sender_name="小红",
            parts=[spoofed_reply, Plain("你好")],
            raw_segments=[{"type": "text", "data": {"text": "你好"}}],
            text="你好",
        )
        trig = group_trigger_facts(ev_spoof, "100")
        self.assertEqual(trig["reply_ids"], ())
        self.assertFalse(trig["quoted_bot"])
        self.assertFalse(trig["quoted_other"])

    def test_full_decision_attribution_default_on_and_explicit_other_mention_protection(self):
        reply_other = Reply(id="777", sender_id="2003", sender_nickname="老李", message_str="周六去爬山吧")
        ev_quote = _stub_group_event(
            sender_id="2001",
            sender_name="小红",
            parts=[reply_other, Plain("太累了不去")],
            raw_segments=[
                {"type": "reply", "data": {"id": "777"}},
                {"type": "text", "data": {"text": "太累了不去"}},
            ],
            text="太累了不去",
        )
        trig = group_trigger_facts(ev_quote, "100")
        self.assertTrue(trig["quoted_other"])
        self.assertFalse(trig["quoted_bot"])
        self.assertEqual(trig["quoted_sender_id"], "2003")
        self.assertEqual(trig["quoted_sender_name"], "老李")
        self.assertIn("爬山", trig["quoted_text_preview"])

        runtime = NS(read_one=lambda *a, **kw: None, read_all=lambda *a, **kw: ())
        messages = NS(
            runtime=runtime,
            group_context=NS(authorize=lambda *a, **kw: None),
            tasks=NS(now=lambda: NOW),
        )
        admission = GroupReplyAdmission(messages)
        ctx = _group_ctx("2001")
        admission.observe(
            ctx,
            text="周六去爬山吧",
            speaker_id="2003",
            speaker_name="老李",
            received_at=NOW - timedelta(seconds=30),
            event_id="ev-prev",
            components={"mentions": [{"target_id": "2001", "name": "小红", "is_self": False}]},
        )
        app = NS(
            tools=NS(group_participation=NS(admission=admission)),
            messages=messages,
            laya_decision_resolver=None,
            role_state=None,
        )
        prepared = {
            "channel": "group",
            "context": ctx,
            "native_input": NS(principal=ctx.actor.principal, text="太累了不去", event_id="msg-cur"),
            "text": "太累了不去",
            "group_trigger": trig,
            "group_admission": {"reason": "interjection", "participation_policy": {}},
            "presentation_settings": {"group_laya_peer_framing_enabled": False},
            "instruction": "persona",
        }
        facts = core_decision_facts(ev_quote, prepared, app, at=NOW)
        self.assertEqual(facts["current_speaker"], "小红")
        self.assertTrue(facts["quoted_other"])
        self.assertEqual(facts["quoted_sender_name"], "老李")
        self.assertIn("爬山", facts["quoted_text_preview"])
        self.assertEqual(facts["talking_to"], "小红 -> 老李 (引用)")
        self.assertEqual(facts["recent_group_messages"][0]["to"], ["小红"])

        facts["recent_bot_send_returns"] = [
            {"addressed_speaker_id": "2003", "addressed_speaker_name": "老李", "seconds_ago": 45},
        ]
        rendered_doc = json.loads(render_model_state(build_state(facts)))
        rf = rendered_doc["facts"]
        self.assertEqual(rf["current_speaker"], "小红")
        self.assertEqual(rf["talking_to"], "小红 -> 老李 (引用)")
        self.assertTrue(rf["quoted_other"])
        self.assertEqual(rf["quoted_sender"], "老李")
        self.assertIn("爬山", rf["quoted_text"])
        self.assertIn("老李", rf["address_context"])
        self.assertEqual(rf["recent_bot_send_returns"][0]["addressed_speaker"], "老李")
        self.assertEqual(rf["past_group_context"][0]["to"], ["小红"])

        # Two distinct unnamed non-current speakers get distinct anonymous labels in rendered state
        facts_two_anon = {
            **facts,
            "recent_group_messages": [
                {"speaker_id": "4001", "text": "匿名甲"},
                {"speaker_id": "4002", "text": "匿名乙"},
            ],
        }
        anon_doc = json.loads(render_model_state(build_state(facts_two_anon)))
        anon_speakers = [row["speaker"] for row in anon_doc["facts"]["past_group_context"]]
        self.assertNotEqual(anon_speakers[0], anon_speakers[1])

        bundle_doc = json.loads(render_turn_intent_state(facts, {"group_mood": {}}))
        bf = bundle_doc["facts"]
        self.assertEqual(bf["current_speaker"], "小红")
        self.assertEqual(bf["talking_to"], "小红 -> 老李 (引用)")
        self.assertTrue(bf["quoted_other"])
        self.assertEqual(bf["recent_bot_send_returns"][0]["addressed_speaker_name"], "老李")
        self.assertEqual(bf["recent_group_messages"][0]["to"], ["小红"])

        # Explicit @other_human talking about bot must not force-reply or claim -> 你
        reply_bot = Reply(id="888", sender_id="100", sender_nickname="小星", message_str="刚练完琴")
        ev_other_at = _stub_group_event(
            sender_id="2001",
            sender_name="小红",
            parts=[reply_bot, At(qq="2002", name="阿明"), Plain(" 小星刚才弹的是哪首曲子？")],
            raw_segments=[
                {"type": "reply", "data": {"id": "888"}},
                {"type": "at", "data": {"qq": "2002", "name": "阿明"}},
                {"type": "text", "data": {"text": " 小星刚才弹的是哪首曲子？"}},
            ],
            text="小星刚才弹的是哪首曲子？",
        )
        trig_other_at = group_trigger_facts(ev_other_at, "100")
        prepared_other_at = {
            **prepared,
            "talking_to": "",
            "group_trigger": trig_other_at,
            "group_admission": {"reason": "wake_word_with_other_mention", "participation_policy": {}},
        }
        facts_other_at = core_decision_facts(ev_other_at, prepared_other_at, app, at=NOW)
        self.assertFalse(facts_other_at["bot_explicitly_mentioned"])
        self.assertEqual(facts_other_at["explicit_at_targets"], ["阿明"])
        self.assertEqual(facts_other_at["talking_to"], "小红 -> @阿明")
        # Both render_turn_intent_state and render_model_state must NOT emit contradictory
        # "明确呼唤了机器人" when quoting bot while @mentioning another human!
        bundle_other_at = json.loads(render_turn_intent_state(facts_other_at, {"gate": True}))
        self.assertNotIn("明确呼唤", bundle_other_at["facts"]["address_context"])
        self.assertIn("阿明", bundle_other_at["facts"]["address_context"])
        model_other_at = json.loads(render_model_state(build_state({
            **facts_other_at,
            "candidate_reason": "direct_word",
        })))
        self.assertNotIn("明确呼唤", model_other_at["facts"]["address_context"])
        self.assertIn("阿明", model_other_at["facts"]["address_context"])
        framing_other_at = _format_group_addressee_framing(prepared_other_at)
        self.assertIn("TRIGGER_ACTIVE", framing_other_at)
        self.assertIn("@阿明", framing_other_at)
        self.assertNotIn("-> 你", framing_other_at)

        # native_wakeup when @other_human (without @all) must not treat bot as directly addressed
        cand_wakeup = admission.candidate(
            ctx,
            text="小星刚才弹的是哪首曲子？",
            instruction="persona",
            at=NOW,
            settings={},
            participation={},
            event_id="ev-wakeup-other",
            native_wakeup=True,
            mentions_others=True,
            mentions_all=False,
        )
        self.assertEqual(cand_wakeup, "")

    def test_lightweight_pre_gate_preserves_distinct_speakers_and_attribution(self):
        facts = {
            "scope_kind": "group",
            "speaker_id": "3001",
            "user_text": "这个怎么弄？",
            "candidate_reason": "question",
            "mentioned": False,
            "mentions_others": True,
            "quoted_other": True,
            "talking_to": "群友(*3001) -> @阿明",
            "explicit_at_targets": ["阿明"],
            "quoted_sender_name": "老李",
            "quoted_text_preview": "报错日志发一下",
            "recent_group_messages": [
                {"speaker_id": "2001", "text": "第一句", "to": ["老李"]},
                {"speaker_id": "2002", "text": "第二句", "reply_to": "老李: 报错日志"},
                {"speaker_id": "3001", "text": "第三句"},
            ],
        }
        prompt = build_lightweight_pre_gate_prompt(facts)
        payload = json.loads(prompt.splitlines()[-1])
        speakers = [row["speaker"] for row in payload["recent_group_messages"]]
        self.assertNotIn("群成员", speakers)
        self.assertNotEqual(speakers[0], speakers[1])
        self.assertIn("2001", speakers[0])
        self.assertIn("2002", speakers[1])
        self.assertEqual(payload["recent_group_messages"][0]["to"], ["老李"])
        self.assertIn("老李", payload["recent_group_messages"][1]["reply_to"])
        self.assertEqual(payload["talking_to"], "群友(*3001) -> @阿明")
        self.assertEqual(payload["explicit_at_targets"], ["阿明"])
        self.assertTrue(payload["quoted_other"])
        self.assertEqual(payload["quoted_sender"], "老李")

    def test_core_decision_facts_propagates_peer_bot_config_and_platform_flag(self):
        runtime = NS(read_one=lambda *a, **kw: None, read_all=lambda *a, **kw: ())
        messages = NS(
            runtime=runtime,
            group_context=NS(authorize=lambda *a, **kw: None),
            tasks=NS(now=lambda: NOW),
        )
        admission = GroupReplyAdmission(messages)
        ctx = _group_ctx("777888")
        app = NS(
            tools=NS(group_participation=NS(admission=admission)),
            messages=messages,
            laya_decision_resolver=None,
            role_state=None,
            config={"runtime": {"group_peer_bot_ids": ["777888"]}},
        )
        ev = _stub_group_event(sender_id="777888", sender_name="外部Bot", text="你好")
        prepared = {
            "channel": "group",
            "context": ctx,
            "native_input": NS(principal=ctx.actor.principal, text="你好", event_id="msg-peer"),
            "text": "你好",
            "group_trigger": group_trigger_facts(ev, "100"),
            "group_admission": {"reason": "mention", "participation_policy": {}},
            "presentation_settings": {},
            "instruction": "persona",
        }
        facts = core_decision_facts(ev, prepared, app, at=NOW)
        self.assertTrue(facts.get("is_peer_bot"))

        # Platform sender.is_bot=True also marks is_peer_bot even without config list
        ctx2 = _group_ctx("777999")
        ev_bot = _stub_group_event(sender_id="777999", sender_name="平台Bot", text="hi")
        ev_bot.message_obj.sender.is_bot = True
        app_no_cfg = NS(
            tools=NS(group_participation=NS(admission=admission)),
            messages=messages,
            laya_decision_resolver=None,
            role_state=None,
            config={},
        )
        prepared2 = {
            **prepared,
            "context": ctx2,
            "native_input": NS(principal=ctx2.actor.principal, text="hi", event_id="msg-peer2"),
            "group_trigger": group_trigger_facts(ev_bot, "100"),
        }
        facts2 = core_decision_facts(ev_bot, prepared2, app_no_cfg, at=NOW)
        self.assertTrue(facts2.get("is_peer_bot"))


if __name__ == "__main__":
    unittest.main()
