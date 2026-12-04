"""Focused regression tests for journal inline-derivatives prose leak and per-role chat cycle hint control.

Covers the verified net-delta on top of v7.5.2 (#1028/#1006):
1. Journal inline derivatives prose leak (`companion_v2/role_work/journal/prompts.py`):
   - Default (unoverridden) keeps `INLINE_DERIVATIVES_FORMAT` unchanged.
   - Custom or explicitly disabled (`""`) `journal_derivatives` omits the hardcoded default
     summary-prefix prose ("摘要保留“写到/读到/想到/梦见”等限定...") via `INLINE_DERIVATIVES_CONTRACT`
     while keeping JSON schema, `material_ids` provenance checks, and single-injection of custom text.
2. Per-role foreground chat cycle hint toggle (`reply_cycle_hint_mode`):
   - Independent per-role setting (`default` / `phase_preference` / `off`, chat-only) that coordinates
     cleanly with upstream `reply_cycle` prompt overrides, `feeling_only`, and `intensity=0`.
   - `phase_preference` omits built-in `PHASE_HINTS` while showing the role's own phase preference once.
   - `off` suppresses `CYCLE_INSTRUCTION`, built-in hints, and foreground `phase_expression`/`expression_prompt`
     via `project_cycle_hint_off_simulation()` while keeping background-maintained feelings and background reads intact.
   - Legacy snapshots without `cycle_hint_mode` replay cleanly as `"default"`, and invalid values are rejected.
3. Prompt preview (`build_role_preview`) reflects `reply_cycle_hint_mode` on `reply_role_state` while
   preserving upstream `reply_cycle` and `diary`/`dream` `journal_derivatives` slots.
"""

from __future__ import annotations

from datetime import timedelta
import json
from types import SimpleNamespace as NS
import unittest

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_context import build_core_reply_prompt
from astrbot_host.core_reply_perception import (
    inject_core_reply_perception_context,
    inject_core_reply_perception_policy,
)
from companion_v2.configuration.management import SystemPromptManagement
from companion_v2.configuration.models import ConfigurationError
from companion_v2.conversation.reply_settings import GROUP as REPLY_GROUP
from companion_v2.conversation.state_context import (
    ConversationStateContext,
    project_cycle_hint_off_simulation,
)
from companion_v2.execution.models import TaskError
from companion_v2.role_work.journal.models import JournalKind
from companion_v2.role_work.journal.prompts import (
    INLINE_DERIVATIVES_CONTRACT,
    INLINE_DERIVATIVES_FORMAT,
    inline_derivatives_instruction,
)
from companion_v2.role_work.models import RoleActivity, RoleActivityState
from companion_v2.role_work.state.configuration import (
    DEFAULTS as STATE_DEFAULTS,
    DEFAULT_REPLY_CYCLE_HINT_MODE,
    validate_reply_cycle_hint_mode,
)
from companion_v2.role_work.state.cycle_prompts import (
    INSTRUCTION as CYCLE_INSTRUCTION,
    PHASE_HINTS,
)
from companion_v2.system_prompts import catalog
from companion_v2.system_prompts.background_rules import (
    JOURNAL_DERIVE_FORMAT,
    JOURNAL_DERIVE_GUIDANCE,
    JOURNAL_EVIDENCE,
    REPLY_CYCLE_GUIDANCE,
)
from companion_v2.system_prompts.preview import build_role_preview
from tests.test_management_access import ROLE, SCOPE
from tests.test_role_cycle import assertion
from tests.test_role_life_runtime import LifeFixture
from tests.test_role_state import StateFixture, state_data
from tests.test_role_tool_loop import answered


DEFAULT_INLINE_SUMMARY_PROSE = "摘要保留“写到/读到/想到/梦见”等限定"


def _save_system_prompt(app, context, operator, key, value, op_key):
    mgmt = SystemPromptManagement(app, context)
    status = mgmt.status(operator).unwrap()
    result = mgmt.configure(
        operator,
        {
            "operation_key": op_key,
            "edit_token": status["edit_token"],
            "changes": {key: value},
        },
    )
    assert result.is_success, result
    return result.unwrap()


class JournalInlineDerivativesOverrideTests(LifeFixture, unittest.IsolatedAsyncioTestCase):
    def test_inline_derivatives_helper_handles_default_custom_and_disabled(self):
        # Default (key absent) stays byte-identical to INLINE_DERIVATIVES_FORMAT.
        self.assertEqual(inline_derivatives_instruction({}), INLINE_DERIVATIVES_FORMAT)
        self.assertEqual(inline_derivatives_instruction(None), INLINE_DERIVATIVES_FORMAT)

        # Custom override returns contract only (custom prose comes once from request_for override lookup).
        custom = "自定义摘要标记_K1006：用一句克制的短句概括核心画面。"
        custom_contract = inline_derivatives_instruction({"journal_derivatives": custom})
        self.assertEqual(custom_contract, INLINE_DERIVATIVES_CONTRACT)
        self.assertNotIn(DEFAULT_INLINE_SUMMARY_PROSE, custom_contract)

        # Explicit empty/disabled override also returns contract only with zero default prose leak.
        disabled_contract = inline_derivatives_instruction({"journal_derivatives": ""})
        self.assertEqual(disabled_contract, INLINE_DERIVATIVES_CONTRACT)
        self.assertNotIn(DEFAULT_INLINE_SUMMARY_PROSE, disabled_contract)

    async def test_custom_journal_derivatives_never_leaks_default_prose_on_inline_and_fallback(self):
        await self.setup_life()
        await self.configure(derive_enabled=True)
        custom_prompt = "自定义摘要标记_K1006：摘要只写一句当时的画面和余温，不加固定开头。"
        _save_system_prompt(
            self.app, self.task_context, self.core, "journal_derivatives", custom_prompt, "sp-jd-custom"
        )

        # Path A: Diary inline derivatives returned in same turn -> custom text injected once, zero prose leak.
        seen = []

        async def inline_model(envelope):
            fmt = envelope.original.output_format
            seen.append((fmt, envelope.original.instruction))
            if fmt == "journal":
                return answered(json.dumps({
                    "body": "晚风从窗口吹进来，把书页翻到了下一页。",
                    "form": "随记",
                    "recall": None,
                    "afterglow": "",
                    "derivatives": {
                        "summary": "晚风翻过书页时的一点安静余温。",
                        "dream_fragments": [],
                        "continuity": "",
                    },
                }, ensure_ascii=False))
            raise AssertionError(f"unexpected fallback call: {fmt}")

        self.model_behavior = inline_model
        res_inline = await self.manager.life.diary(local_date="2026-09-21")
        self.assertTrue(res_inline.is_success, res_inline)
        self.assertEqual([fmt for fmt, _ in seen], ["journal"])
        self.assertEqual(seen[0][1].count(custom_prompt), 1)
        self.assertIn(INLINE_DERIVATIVES_CONTRACT, seen[0][1])
        self.assertNotIn(DEFAULT_INLINE_SUMMARY_PROSE, seen[0][1])
        self.assertNotIn(JOURNAL_DERIVE_GUIDANCE.strip(), seen[0][1])
        self.assertIn(JOURNAL_EVIDENCE, seen[0][1])
        target_inline = self.app.journal_triggers.target(
            self.task_context, JournalKind.DIARY, "2026-09-21", "Asia/Shanghai"
        )
        self.assertEqual(
            self.app.role_journal.derivatives(target_inline.key).material.summary,
            "晚风翻过书页时的一点安静余温。",
        )

        # Path B: Model omits inline derivatives -> fallback journal_derivatives call also gets custom text.
        seen.clear()
        self.clock.advance(timedelta(days=1))

        async def fallback_model(envelope):
            fmt = envelope.original.output_format
            seen.append((fmt, envelope.original.instruction))
            if fmt == "journal":
                return answered(json.dumps({
                    "body": "把杯子洗干净放在沥水架上，屋里很安静。",
                    "form": "随记",
                    "recall": None,
                    "afterglow": "",
                }, ensure_ascii=False))
            if fmt == "journal_derivatives":
                return answered(json.dumps({
                    "summary": "洗完杯子后的安静片刻。",
                    "dream_fragments": [],
                    "continuity": "",
                }, ensure_ascii=False))
            return await self.model(envelope)

        self.model_behavior = fallback_model
        res_fallback = await self.manager.life.diary(local_date="2026-09-22")
        self.assertTrue(res_fallback.is_success, res_fallback)
        self.assertEqual([fmt for fmt, _ in seen], ["journal", "journal_derivatives"])
        self.assertEqual(seen[0][1].count(custom_prompt), 1)
        self.assertNotIn(DEFAULT_INLINE_SUMMARY_PROSE, seen[0][1])
        self.assertEqual(seen[1][1].count(custom_prompt), 1)
        self.assertIn(JOURNAL_DERIVE_FORMAT.strip(), seen[1][1])

        # Path C: Dream inline path also honors custom journal_derivatives with zero prose leak & material_ids check.
        seen.clear()
        sleep = RoleActivity(
            "sleep-k1006-dream",
            ROLE.subject_id,
            SCOPE,
            self.clock.now() - timedelta(hours=7),
            RoleActivityState.COMPLETED,
            updated_at=self.clock.now(),
        )

        async def dream_model(envelope):
            fmt = envelope.original.output_format
            seen.append((fmt, envelope.original.instruction))
            if fmt == "journal":
                mats = json.loads(
                    next(m.payload for m in envelope.original.context.materials if m.purpose == "writing_materials")
                )
                return answered(json.dumps({
                    "body": "梦到一条雨后反光的青石巷。",
                    "form": "断片",
                    "recall": "fragments",
                    "afterglow": "醒来时眼皮还有点沉。",
                    "derivatives": {
                        "summary": "雨后反光的青石巷片段。",
                        "dream_fragments": [{"text": "青石巷的反光", "material_ids": [mats[0]["id"]]}],
                        "continuity": "",
                    },
                }, ensure_ascii=False))
            raise AssertionError(f"unexpected dream fallback: {fmt}")

        self.model_behavior = dream_model
        res_dream = await self.manager.life.dream(sleep)
        self.assertTrue(res_dream.is_success, res_dream)
        self.assertEqual([fmt for fmt, _ in seen], ["journal"])
        self.assertEqual(seen[0][1].count(custom_prompt), 1)
        self.assertIn(INLINE_DERIVATIVES_CONTRACT, seen[0][1])
        self.assertNotIn(DEFAULT_INLINE_SUMMARY_PROSE, seen[0][1])

    async def test_disabled_journal_derivatives_and_derive_off_do_not_leak(self):
        await self.setup_life()
        await self.configure(derive_enabled=True)
        _save_system_prompt(self.app, self.task_context, self.core, "journal_derivatives", "", "sp-jd-empty")

        seen = []

        async def fallback_when_empty(envelope):
            fmt = envelope.original.output_format
            seen.append((fmt, envelope.original.instruction))
            if fmt == "journal":
                return answered(json.dumps({
                    "body": "关掉默认摘要写法后的日记。",
                    "form": "随记",
                    "recall": None,
                    "afterglow": "",
                }, ensure_ascii=False))
            return answered(json.dumps({
                "summary": "简短总结。",
                "dream_fragments": [],
                "continuity": "",
            }, ensure_ascii=False))

        self.model_behavior = fallback_when_empty
        res = await self.manager.life.diary(local_date="2026-09-21")
        self.assertTrue(res.is_success, res)
        self.assertEqual([fmt for fmt, _ in seen], ["journal", "journal_derivatives"])
        # Inline path keeps JSON/provenance contract without default summary style sentence.
        self.assertIn(INLINE_DERIVATIVES_CONTRACT, seen[0][1])
        self.assertNotIn(DEFAULT_INLINE_SUMMARY_PROSE, seen[0][1])
        self.assertNotIn(JOURNAL_DERIVE_GUIDANCE.strip(), seen[0][1])
        # Dedicated path omits default guidance while keeping evidence + JSON format.
        self.assertNotIn(JOURNAL_DERIVE_GUIDANCE.strip(), seen[1][1])
        self.assertIn(JOURNAL_EVIDENCE, seen[1][1])
        self.assertIn(JOURNAL_DERIVE_FORMAT.strip(), seen[1][1])

        # With derive_enabled=False, custom journal_derivatives must not appear in diary writing at all.
        custom_prompt = "不应出现的自定义摘要标记"
        _save_system_prompt(
            self.app, self.task_context, self.core, "journal_derivatives", custom_prompt, "sp-jd-custom-off"
        )
        await self.configure(derive_enabled=False)
        self.clock.advance(timedelta(days=1))
        seen_off = []

        async def record_off(envelope):
            seen_off.append(envelope.original.instruction)
            return answered(json.dumps({
                "body": "关闭摘要提取时的安静日记。",
                "form": "随记",
                "recall": None,
                "afterglow": "",
            }, ensure_ascii=False))

        self.model_behavior = record_off
        res_off = await self.manager.life.diary(local_date="2026-09-22")
        self.assertTrue(res_off.is_success, res_off)
        self.assertEqual(len(seen_off), 1)
        self.assertNotIn(custom_prompt, seen_off[0])
        self.assertNotIn(INLINE_DERIVATIVES_CONTRACT, seen_off[0])
        self.assertNotIn(INLINE_DERIVATIVES_FORMAT, seen_off[0])


class _FakeEvent:
    def __init__(self):
        self.extra = {}

    def get_extra(self, key, default=None):
        return self.extra.get(key, default)


class ForegroundCycleHintControlTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    def test_config_validation_and_project_cycle_hint_off_simulation(self):
        self.assertEqual(STATE_DEFAULTS["reply_cycle_hint_mode"], DEFAULT_REPLY_CYCLE_HINT_MODE)
        self.assertEqual(DEFAULT_REPLY_CYCLE_HINT_MODE, "default")
        for valid in ("default", "phase_preference", "off"):
            validate_reply_cycle_hint_mode({"reply_cycle_hint_mode": valid})
        for invalid in ("", "custom", "disabled", None, 123, True):
            with self.assertRaises(ConfigurationError):
                validate_reply_cycle_hint_mode({"reply_cycle_hint_mode": invalid})

        sim = {
            "values": {"cycle": "今天肩膀有点沉"},
            "cycle_timeline": {
                "applicability": "applicable",
                "phase": "follicular",
                "phase_expression": {"energy_tendency": 0, "mood_tone": "轻快", "prompt": "测试阶段偏好 A。"},
                "expression_prompt": "角色整体偏好",
            },
        }
        projected_off = project_cycle_hint_off_simulation(sim)
        self.assertEqual(projected_off["values"]["cycle"], "今天肩膀有点沉")
        self.assertEqual(projected_off["cycle_timeline"]["phase"], "follicular")
        self.assertNotIn("phase_expression", projected_off["cycle_timeline"])
        self.assertNotIn("expression_prompt", projected_off["cycle_timeline"])
        # Original simulation dict is never mutated in place.
        self.assertIn("phase_expression", sim["cycle_timeline"])

    async def _assemble_private_chat(self, app, context, at):
        owner = ConversationStateContext(app.role_state)
        messages = NS(
            role_profile_context=None,
            acquaintance=NS(card_contribution=lambda *_args, **_kwargs: None),
            knowledge=None,
            proactive_inspirations=None,
            relationship_profile_context=None,
            memory_context=None,
            relationship_context=None,
            life_context=None,
            role_growth_context=None,
            role_self_review_context=None,
            open_items_context=None,
            role_state_context=owner,
            expression_style_context=None,
            group_context=NS(authorize=lambda *_args: None),
            group_network=NS(contribution=lambda *_args, **_kwargs: None),
            group_memory=NS(context=NS(capture=lambda *_args: {}, contributions=lambda *_args: ())),
        )
        perception_settings = {
            "guidance": "",
            "calendar_timezone": "Asia/Shanghai",
            "calendar_enabled": False,
            "current_time_enabled": False,
            "platform_enabled": False,
            "model_route_enabled": False,
            "configured_modalities_enabled": False,
        }
        reply_values = {
            REPLY_GROUP + ".style_prompt": "",
            REPLY_GROUP + ".prompt_style_mode": "free",
            REPLY_GROUP + ".enable_humanized_expression": False,
            REPLY_GROUP + ".humanized_expression_prompt": "",
        }
        application = NS(
            runtime=app.runtime,
            messages=messages,
            perception_settings=NS(capture=lambda *_args: {"settings": perception_settings}),
            reply_settings=NS(snapshot=lambda *_args: NS(values=reply_values)),
            router=NS(profiles={}),
            tools=NS(group_participation=None),
        )
        native_input = NS(text="刚才读的那一段，你最喜欢哪一句？", event_id="k1006-chat", received_at=at)
        prompt = build_core_reply_prompt(application, context, native_input, at=at)
        event = _FakeEvent()
        event.extra[CORE_REPLY_CONTEXT_EXTRA] = {
            "prepared": {
                "context": context,
                "native_input": native_input,
                "prompt_instruction": prompt.context_instruction,
                "stable_prompt_instruction": prompt.stable_instruction,
                "perception_options": prompt.perception_options,
                "perception_context": prompt.perception_context,
                "perception_instructions": prompt.perception_instructions,
                "perception_guidance": prompt.perception_guidance,
                "static_contract_features": prompt.static_contract_features,
            }
        }
        request = NS(
            system_prompt="你是当前绑定的人格。",
            prompt=native_input.text,
            model=None,
            image_urls=[],
            audio_urls=[],
            func_tool=None,
            extra_user_content_parts=[],
        )
        inject_core_reply_perception_policy(event, request)
        await inject_core_reply_perception_context(event, request)
        user_extra = "\n".join(part.text for part in request.extra_user_content_parts)
        return request.system_prompt, user_extra

    async def test_private_chat_cycle_hint_mode_matrix_and_snapshot_compat(self):
        host, app, context, manager = self.setup_state()
        self.configure(
            manager,
            enabled=True,
            cycle_enabled=True,
            cycle_mode="six_phase",
            cycle_initialization="first_day",
            cycle_follicular_prompt="测试阶段偏好 A。",
            cycle_discomfort_enabled=True,
            humanized_state_intensity=50,
        )
        await self.start(host)

        # Align cycle to day 7 (follicular) and write a maintained subjective feeling.
        status = manager.status(self.core).unwrap()["state"]
        manager.command(
            self.core,
            {
                "action": "cycle.align",
                "operation_key": "align-d7",
                "expected_revision": status["revision"],
                "view_token": status["view_token"],
                "data": {"applicability": "applicable", "day": 7},
            },
        ).unwrap()
        rev = app.role_state.read(context)["revision"]
        app.role_state.write(
            context,
            data=state_data(
                cycle=assertion(description="今天肩膀有点沉"),
                conditions=[{
                    "kind": "cycle",
                    "text": "肩膀有点沉",
                    "expires_at": (self.clock.now() + timedelta(hours=3)).isoformat(),
                }],
            ),
            expected_revision=rev,
            operation_key="seed-feeling",
        )
        self.assertEqual(app.role_state.read(context)["cycle_timeline"]["phase"], "follicular")

        follicular_hint = PHASE_HINTS["follicular"]
        pref_a = "测试阶段偏好 A。"

        # 1. Zero intensity / feeling_only suppresses built-in hints while keeping maintained feeling.
        self.configure(manager, humanized_state_intensity=0, reply_cycle_hint_mode="default")
        sys_zero, user_zero = await self._assemble_private_chat(app, context, self.clock.now())
        self.assertEqual((sys_zero + "\n" + user_zero).count(follicular_hint), 0)
        self.assertIn("今天肩膀有点沉", user_zero)

        # 2. Normal intensity=50 (full state):
        #    - reply_cycle_hint_mode="default": preserves upstream default (built-in = 1, A = 1).
        self.configure(manager, humanized_state_intensity=50, reply_cycle_hint_mode="default")
        sys_def, user_def = await self._assemble_private_chat(app, context, self.clock.now())
        combined_def = sys_def + "\n" + user_def
        self.assertEqual(combined_def.count(follicular_hint), 1)
        self.assertEqual(combined_def.count(pref_a), 1)
        self.assertIn(CYCLE_INSTRUCTION, sys_def)
        self.assertIn("今天肩膀有点沉", user_def)

        #    - reply_cycle_hint_mode="default" + upstream custom reply_cycle override still works cleanly.
        custom_reply_cycle = "自定义聊天周期提示 C。"
        _save_system_prompt(app, context, self.core, "reply_cycle", custom_reply_cycle, "sp-rc-custom")
        sys_rc, user_rc = await self._assemble_private_chat(app, context, self.clock.now())
        self.assertIn(custom_reply_cycle, sys_rc + "\n" + user_rc)
        self.assertEqual((sys_rc + "\n" + user_rc).count(follicular_hint), 0)
        _save_system_prompt(app, context, self.core, "reply_cycle", REPLY_CYCLE_GUIDANCE, "sp-rc-reset")

        #    - reply_cycle_hint_mode="phase_preference": built-in = 0, A = 1, CYCLE_INSTRUCTION kept, feeling kept.
        self.configure(manager, reply_cycle_hint_mode="phase_preference")
        sys_pref, user_pref = await self._assemble_private_chat(app, context, self.clock.now())
        combined_pref = sys_pref + "\n" + user_pref
        self.assertEqual(combined_pref.count(follicular_hint), 0)
        self.assertEqual(combined_pref.count(REPLY_CYCLE_GUIDANCE.strip()), 0)
        self.assertEqual(combined_pref.count(pref_a), 1)
        self.assertIn(CYCLE_INSTRUCTION, sys_pref)
        self.assertIn("今天肩膀有点沉", user_pref)

        #    - reply_cycle_hint_mode="off": built-in = 0, A = 0, CYCLE_INSTRUCTION = 0,
        #      maintained feeling ("今天肩膀有点沉" & condition) preserved, background read untouched.
        self.configure(manager, reply_cycle_hint_mode="off")
        sys_off, user_off = await self._assemble_private_chat(app, context, self.clock.now())
        combined_off = sys_off + "\n" + user_off
        self.assertEqual(combined_off.count(follicular_hint), 0)
        self.assertEqual(combined_off.count(pref_a), 0)
        self.assertNotIn(CYCLE_INSTRUCTION, sys_off)
        self.assertNotIn(CYCLE_INSTRUCTION, user_off)
        self.assertIn("今天肩膀有点沉", user_off)
        self.assertIn("肩膀有点沉", user_off)
        bg_read = app.role_state.read(context)
        self.assertEqual(bg_read["cycle_timeline"]["phase_expression"]["prompt"], pref_a)

        # 3. Snapshot sealing & legacy backward compatibility.
        consumer = ConversationStateContext(app.role_state)
        self.configure(manager, reply_cycle_hint_mode="default")
        snap_default = consumer.capture(context, self.clock.now())
        self.assertEqual(snap_default["cycle_hint_mode"], "default")
        contribs_default = consumer.contributions(snap_default, context, self.clock.now())
        dial_default = next(c for c in contribs_default if c.purpose == "role_state_intensity")
        self.assertEqual(json.loads(dial_default.payload), {"intensity": 50})

        # Older snapshot omitting cycle_hint_mode replays identically as "default".
        legacy_snap = {k: v for k, v in snap_default.items() if k != "cycle_hint_mode"}
        contribs_legacy = consumer.contributions(legacy_snap, context, self.clock.now())
        self.assertIn(follicular_hint, consumer.instruction(contribs_legacy))

        # Invalid cycle_hint_mode in snapshot is strictly rejected.
        with self.assertRaises(TaskError):
            consumer.contributions({**snap_default, "cycle_hint_mode": "bogus"}, context, self.clock.now())


class PromptPreviewCycleHintTests(unittest.TestCase):
    def test_preview_reflects_reply_cycle_hint_mode_while_preserving_upstream_slots(self):
        base = dict(catalog.FIELD_DEFAULTS)

        # Default preserves upstream reply_cycle and diary/dream journal_derivatives slots.
        default_scenes = {s["key"]: s for s in build_role_preview(base)}
        reply_default = {b.get("dynamic_kind") or b.get("key") or b["label"]: b for b in default_scenes["reply"]["blocks"]}
        self.assertIn("reply_cycle", reply_default)
        self.assertEqual(reply_default["reply_role_state"]["cycle_hint_mode"], "default")
        for scene_key in ("diary", "dream"):
            blocks = {b.get("key") or b["label"]: b for b in default_scenes[scene_key]["blocks"]}
            self.assertIn("journal_derivatives", blocks)

        # phase_preference reflects on reply_role_state.
        pref_scenes = {
            s["key"]: s
            for s in build_role_preview(
                base,
                state_values={
                    "enabled": True,
                    "cycle_enabled": True,
                    "reply_state_injection_mode": "full",
                    "reply_cycle_hint_mode": "phase_preference",
                    "humanized_state_intensity": 50,
                },
            )
        }
        reply_pref = {b.get("dynamic_kind") or b.get("key") or b["label"]: b for b in pref_scenes["reply"]["blocks"]}
        self.assertEqual(reply_pref["reply_role_state"]["state"], "custom")
        self.assertEqual(reply_pref["reply_role_state"]["cycle_hint_mode"], "phase_preference")
        self.assertEqual(reply_pref["reply_role_state"]["source_field"], "role.state.reply_cycle_hint_mode")
        self.assertEqual(reply_pref["reply_role_state"]["jump_target"]["section"], "cycle")
        self.assertIn("仅用角色阶段偏好", reply_pref["reply_role_state"]["trigger_condition"])

        # off reflects on reply_role_state.
        off_scenes = {
            s["key"]: s
            for s in build_role_preview(
                base,
                state_values={
                    "enabled": True,
                    "cycle_enabled": True,
                    "reply_state_injection_mode": "full",
                    "reply_cycle_hint_mode": "off",
                    "humanized_state_intensity": 50,
                },
            )
        }
        reply_off = {b.get("dynamic_kind") or b.get("key") or b["label"]: b for b in off_scenes["reply"]["blocks"]}
        self.assertEqual(reply_off["reply_role_state"]["cycle_hint_mode"], "off")
        self.assertIn("关闭额外阶段建议", reply_off["reply_role_state"]["trigger_condition"])


if __name__ == "__main__":
    unittest.main()
