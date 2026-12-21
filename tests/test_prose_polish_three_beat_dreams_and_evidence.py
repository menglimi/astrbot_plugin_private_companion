"""Tests for debureaucratized prompts, 3-beat dream narrative, and 3-tier evidence boundaries."""

from __future__ import annotations

from datetime import datetime, timezone
import inspect
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from companion_v2.conversation.pokes import (
    CONTEXT_STREAM_PROMPT,
    MODEL_REPLY_PROMPT,
    PokeReplyModel,
)
from companion_v2.conversation.private_reply_context import INSTRUCTION as PRIVATE_REPLY_INSTRUCTION
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SourceRef, VersionRef
from companion_v2.proactive import (
    balance_events,
    events as proactive_events,
    prompts as proactive_prompts,
    scheduling as proactive_scheduling,
)
from companion_v2.proactive.evidence_tiers import (
    EVIDENCE_TIER_CASUAL,
    EVIDENCE_TIER_CONFIRMED,
    EVIDENCE_TIER_PLANNED,
    classify_evidence_tier,
)
from companion_v2.role_work.journal import triggers as journal_triggers
from companion_v2.role_work.life import runtime as life_runtime
from companion_v2.system_prompts import background_rules, catalog, configuration as sp_config
from companion_v2.foundation.isolation import scan_source_tree


class TieredEvidenceAndNaturalProseTests(unittest.TestCase):
    def test_tiered_evidence_tags_warm_checkins_and_zero_canned_examples(self):
        self.assertIn(EVIDENCE_TIER_PLANNED, background_rules.CONTACT_GUIDANCE)
        for tag in (EVIDENCE_TIER_CONFIRMED, EVIDENCE_TIER_PLANNED, EVIDENCE_TIER_CASUAL):
            self.assertIn(tag, background_rules.CONTACT_EVIDENCE)
            self.assertIn(tag, background_rules.PROACTIVE_JUDGE_GUIDANCE)
        for checkin in ("吃没吃", "熬夜没", "到家了吗"):
            self.assertIn(checkin, background_rules.CONTACT_EVIDENCE)
            self.assertIn(checkin, background_rules.PROACTIVE_JUDGE_GUIDANCE)
        for banned in ("橘猫", "太阳雨", "吐司"):
            self.assertNotIn(banned, background_rules.CONTACT_GUIDANCE)
            self.assertNotIn(banned, background_rules.CONTACT_EVIDENCE)
            self.assertNotIn(banned, background_rules.PROACTIVE_JUDGE_GUIDANCE)
            self.assertNotIn(banned, background_rules.CONTACT_CONTINUITY)

        # Prompt length bounds and system prompt catalog validation remain healthy.
        self.assertLessEqual(len(background_rules.CONTACT_GUIDANCE), sp_config.MAX_PROMPT_CHARS)
        self.assertLessEqual(len(background_rules.PROACTIVE_JUDGE_GUIDANCE), sp_config.MAX_PROMPT_CHARS)
        self.assertLessEqual(len(background_rules.JOURNAL_DREAM_GUIDANCE), sp_config.MAX_PROMPT_CHARS)
        sp_config.validate_values(dict(catalog.FIELD_DEFAULTS))

    def test_classify_evidence_tier_and_evidence_materials_stamp(self):
        self.assertEqual(classify_evidence_tier("conversation.message"), EVIDENCE_TIER_CONFIRMED)
        self.assertEqual(classify_evidence_tier("role.journal"), EVIDENCE_TIER_CONFIRMED)
        self.assertEqual(classify_evidence_tier("proactive.weather_change"), EVIDENCE_TIER_CONFIRMED)
        self.assertEqual(classify_evidence_tier("agenda.calendar"), EVIDENCE_TIER_PLANNED)
        self.assertEqual(classify_evidence_tier("proactive.outfit"), EVIDENCE_TIER_PLANNED)
        self.assertEqual(classify_evidence_tier("proactive.activity", {"basis": "planned"}), EVIDENCE_TIER_PLANNED)
        self.assertEqual(classify_evidence_tier("proactive.activity", {"event": "dream_fragment"}), EVIDENCE_TIER_PLANNED)
        self.assertEqual(classify_evidence_tier("role.state"), EVIDENCE_TIER_CASUAL)

        now = datetime(2026, 10, 1, 8, 0, tzinfo=timezone.utc)
        scope = ScopeRef("inst", "qq", ScopeKind.PRIVATE, "u-1", "bot-1", "acc-1", "conv-1", "u-1")
        cal_ref = SourceRef("cal-1", "proactive.calendar", scope, VersionRef("v1", 1), now)
        cal_rec = SimpleNamespace(
            reference=cal_ref,
            payload=json.dumps({"event": "role_plan_window_concluded", "title": "画画", "_receipt": {"k": 1}}, ensure_ascii=False),
        )
        bal_ref = SourceRef("bal-1", balance_events.SOURCE_OWNER, scope, VersionRef("v1", 1), now)
        bal_rec = SimpleNamespace(
            reference=bal_ref,
            payload=json.dumps({"event": "bot_service_balance_low", "metaphor": "零花钱", "_receipt": {"k": 2}}, ensure_ascii=False),
        )
        materials = proactive_prompts.evidence_materials((cal_rec, bal_rec))
        cal_body = json.loads(materials[0].payload)
        bal_body = json.loads(materials[1].payload)
        self.assertEqual(cal_body["evidence_tier"], EVIDENCE_TIER_PLANNED)
        self.assertNotIn("_receipt", cal_body)
        self.assertEqual(bal_body["evidence_tier"], EVIDENCE_TIER_CONFIRMED)
        self.assertNotIn("_receipt", bal_body)

    def test_four_prompt_touchpoints_debureaucratized_and_three_beat_dreams(self):
        # 1. private_reply_context.py: no raw internal schema names leaked to LLM.
        for leaked in (
            "turn_id", "sent_ref", "part.sequence", "text_in_host_history",
            "text_in_current_prompt", "text_in_private_reply_context", "last_sent_reply_turn_id",
        ):
            self.assertNotIn(leaked, PRIVATE_REPLY_INSTRUCTION)
        self.assertIn("先后顺序", PRIVATE_REPLY_INSTRUCTION)
        self.assertIn("repeat_suppressed", PRIVATE_REPLY_INSTRUCTION)

        # 2. pokes.py: lively persona-true reactions + counter-poke cue, no rigid period/inference ban.
        for rigid in ("不推断对方为什么戳", "不要句号"):
            self.assertNotIn(rigid, MODEL_REPLY_PROMPT)
            self.assertNotIn(rigid, CONTEXT_STREAM_PROMPT)
        self.assertIn("反戳", MODEL_REPLY_PROMPT)
        self.assertIn("傲娇", MODEL_REPLY_PROMPT)
        poke_src = inspect.getsource(PokeReplyModel)
        self.assertIn("刚刚戳了你一下", poke_src)
        self.assertNotIn("收到了一次戳一戳提示", poke_src)

        # 3. balance_events.py + prompts.py + scheduling.py: factual operational alerts by default,
        #    honoring explicit custom metaphors without forcing OOC roleplay crying.
        self.assertEqual(balance_events.DEFAULT_ALLOWANCE_METAPHOR, "零花钱")
        self.assertNotIn("Bot 所用服务在观测时间的经费状态", balance_events.MEANING)
        self.assertIn("客观服务余额提醒", balance_events.allowance_meaning())
        self.assertNotIn("撒个娇", balance_events.allowance_meaning())
        self.assertIn("饭卡", balance_events.allowance_meaning("饭卡"))
        self.assertIn("银两", balance_events.allowance_thought_summary("银两", "critical"))
        self.assertIn("服务余额", proactive_prompts.ORIGIN_INSTRUCTIONS["balance_event"])
        self.assertNotIn("按素材里的比喻自然嘀咕或撒娇即可", proactive_prompts.ORIGIN_INSTRUCTIONS["balance_event"])
        self.assertIn("服务余额", proactive_scheduling.SYNTHETIC_ENVIRONMENT_EVENTS["service_balance"])
        self.assertNotIn("顺口轻轻嘀咕或撒个娇", proactive_scheduling.SYNTHETIC_ENVIRONMENT_EVENTS["service_balance"])

        # Duck-typed metaphor override works cleanly: empty by default (operational), custom when set.
        fake_contacts_default = SimpleNamespace(runtime=None)
        events_default = object.__new__(balance_events.BalanceContactEvents)
        events_default.contacts = fake_contacts_default
        self.assertEqual(events_default._metaphor(None), "")

        fake_contacts_override = SimpleNamespace(
            runtime=None,
            soul_profile_for=lambda _ctx: SimpleNamespace(allowance_metaphor="饭卡"),
        )
        events_override = object.__new__(balance_events.BalanceContactEvents)
        events_override.contacts = fake_contacts_override
        self.assertEqual(events_override._metaphor(None), "饭卡")

        # 4. journal/triggers.py + life/runtime.py + proactive/events.py + JOURNAL_DREAM_GUIDANCE.
        sleep_src = inspect.getsource(journal_triggers.JournalTriggers.sleep_completed)
        life_src = inspect.getsource(life_runtime)
        events_src = inspect.getsource(proactive_events)
        for src_text in (sleep_src, life_src, events_src):
            self.assertNotIn("可信生活执行端报告一段睡眠已结束", src_text)
        self.assertNotIn("生活执行端请求保存本日私人日记", life_src)
        self.assertNotIn("生活执行端确认本段睡眠已结束", life_src)
        self.assertNotIn("不代表记得完整梦境", sleep_src)
        self.assertIn("三拍感官", background_rules.JOURNAL_DREAM_GUIDANCE)
        for cliche in ("桌面", "窗光", "凉茶", "旧便签"):
            self.assertIn(cliche, background_rules.JOURNAL_DREAM_GUIDANCE)

    def test_companion_v2_purity_zero_host_imports(self):
        root = Path(__file__).resolve().parents[1] / "companion_v2"
        report = scan_source_tree(root, package_name="companion_v2")
        touched = {
            "conversation/private_reply_context.py",
            "conversation/pokes.py",
            "proactive/balance_events.py",
            "proactive/evidence_tiers.py",
            "proactive/events.py",
            "proactive/prompts.py",
            "proactive/scheduling.py",
            "role_work/journal/triggers.py",
            "role_work/life/runtime.py",
            "system_prompts/background_rules.py",
        }
        violations = [v for v in report.violations if getattr(v, "relative_path", "") in touched]
        self.assertEqual(violations, [])


if __name__ == "__main__":
    unittest.main()
