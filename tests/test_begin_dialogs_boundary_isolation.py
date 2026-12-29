"""Comprehensive regression & E2E tests for ``begin_dialogs`` boundary isolation.

Covers:
1. Exact byte-identical boundary constants matching AstrBot Core
   (``<begin_dialogs_instructions>`` + static ``[Begin Dialogs End]`` / ``Understood.``).
2. Idempotent ``extract_begin_dialogs`` stripping legacy warning headers and any
   already-inserted boundaries while accepting ``_no_save`` / ``_is_begin_dialog``.
3. Proactive wire emission (``proactive_plan``, ``proactive_contact``, ``proactive_judge``,
   and ``proactive_prose`` when supported) with strict alternation & zero double-boundary.
4. 100% byte-identical KV-Cache prefix parity across patched AstrBot Core, stock unpatched
   AstrBot with the foreground guard, and proactive shared-prefix wire output.
5. Foreground guard idempotency, zero in-place ``req.contexts`` mutation, and safe wire
   serialization (zero unknown private keys leaked into stock dict payloads).
6. ``CONTACT_PLAN_GUIDANCE`` prohibition against citing pre-``[Begin Dialogs End]`` examples.
7. Sibling bug regressions:
   - ``core_reply_wire_projection._completed_region_bounds`` & compaction preserving
     leading ``begin_dialogs`` + boundary and treating empty/post-``/reset`` chats as
     ``has_user=False``.
   - ``core_reply_warm_compaction._PRIVATE_WIRE_KEYS`` stripping ``_is_begin_dialog``.
   - ``core_reply_cadence._turns_from_request_contexts`` filtering ``_no_save`` /
     ``_is_begin_dialog`` / boundary turns (including mid-boundary slice edge case).
   - Pure hexagonal domain import boundary (zero ``astrbot`` / ``astrbot_host`` imports).
"""

from __future__ import annotations

import ast
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA, inject_core_reply_prompt
from astrbot_host.core_reply_cadence import _turns_from_request_contexts
from astrbot_host.core_reply_history_guard import repair_run_context_history
from astrbot_host.core_reply_warm_compaction import (
    _PRIVATE_WIRE_KEYS,
    _serialize_wire_message_for_provider,
)
from astrbot_host.core_reply_wire_projection import (
    WireCompactionRuntime,
    _completed_region_bounds,
    _project_compact_completed_turns,
    _project_ensure_begin_dialogs_boundary,
    ensure_foreground_begin_dialogs_system_prompt,
    project_wire_messages,
)
from astrbot_host.settings import RuntimeCompactionSettings
from companion_v2.adapters.astrbot.model_wire import build_wire
from companion_v2.adapters.astrbot.native import persona_instruction
from companion_v2.conversation.foreground import (
    BackgroundPromptTrigger,
    PromptMaterial,
    PromptRequest,
    SealedForegroundContext,
)
from companion_v2.conversation.history_compaction import CompactionConfig
from companion_v2.conversation.tool_result_condenser import ToolCondenserConfig
from companion_v2.foundation.refs import (
    ScopeKind,
    ScopeRef,
    SubjectKind,
    SubjectRef,
)
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, RoleBinding
from companion_v2.model_gateway.models import ModelEnvelope
from companion_v2.proactive.cache_sharing import (
    BEGIN_DIALOGS_BOUNDARY_ASSISTANT_CONTENT,
    BEGIN_DIALOGS_BOUNDARY_ODD_ASSISTANT_CONTENT,
    BEGIN_DIALOGS_BOUNDARY_USER_CONTENT,
    BEGIN_DIALOGS_HEADER,
    BEGIN_DIALOGS_SYSTEM_INSTRUCTION,
    BEGIN_DIALOGS_SYSTEM_TAG,
    apply_cache_sharing,
    build_begin_dialogs_boundary_messages,
    build_begin_dialogs_boundary_turns,
    ends_with_begin_dialogs_boundary,
    ensure_begin_dialogs_system_instruction,
    extract_begin_dialogs,
    insert_begin_dialogs_system_instruction,
    is_begin_dialogs_boundary_message,
    strip_begin_dialogs_boundary_turns,
)
from companion_v2.proactive.configuration import GROUP
from companion_v2.system_prompts.background_rules import CONTACT_PLAN_GUIDANCE


REPO_ROOT = Path(__file__).resolve().parents[1]

_SAMPLE_PERSONA_PROMPT = "你是一位沉稳温和的图书管理员，说话简短利落。"
_SAMPLE_DIALOGS = [
    {"role": "user", "content": "周末有什么好书推荐吗？", "_no_save": True},
    {"role": "assistant", "content": "可以看看那本天文随笔，读起来很轻松。", "_no_save": True},
    {"role": "user", "content": "总觉得自己看大部头没有耐心。", "_no_save": True},
    {
        "role": "assistant",
        "content": "不用一口气读完\n<<PRIVATE_COMPANION_SPLIT>>\n每天翻十页就够了",
        "_no_save": True,
    },
]

_CORE_INTERNAL_KEYS = frozenset({"_no_save", "_turn_continuation", "_is_begin_dialog"})


def _strip_wire_private_keys(messages: list[dict]) -> list[dict]:
    return [
        {k: v for k, v in msg.items() if k not in _CORE_INTERNAL_KEYS}
        for msg in messages
    ]


def _assert_strict_alternation(testcase: unittest.TestCase, messages: list[dict]) -> None:
    testcase.assertGreaterEqual(len(messages), 2)
    testcase.assertEqual(messages[0]["role"], "system")
    non_system = messages[1:]
    testcase.assertEqual(non_system[0]["role"], "user")
    testcase.assertEqual(non_system[-1]["role"], "user")
    for idx in range(1, len(non_system)):
        testcase.assertNotEqual(non_system[idx - 1]["role"], non_system[idx]["role"])


def _managed_event() -> SimpleNamespace:
    extras: dict = {
        CORE_REPLY_CONTEXT_EXTRA: {
            "prepared": {
                "event_ref": "evt-bd-1",
                "channel": "private",
                "stable_prompt_instruction": "【角色稳定档案】\n姓名：林安\n职业：图书管理员",
            },
        }
    }
    return SimpleNamespace(
        unified_msg_origin="test_platform:FriendMessage:u_neutral_1",
        get_extra=lambda key, default=None: extras.get(key, default),
        set_extra=lambda key, value: extras.__setitem__(key, value),
    )


def _proactive_request(
    role_text: str,
    *,
    output_format: str = "proactive_plan",
    user_instruction: str = "内部主动规划，请输出 JSON。",
) -> PromptRequest:
    scope = ScopeRef("inst-1", "test_platform", ScopeKind.PRIVATE, "u-1", "b-1", "a-1", "c-1", "s-1")
    principal = AuthenticatedHostPrincipal("inst-1", "host-1", "test_platform", "u-1", "b-1", "a-1")
    binding = RoleBinding(scope, SubjectRef("inst-1", SubjectKind.BOT, "role-1"), 1)
    trigger = BackgroundPromptTrigger("opp-bd-1", principal, scope, datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc))
    return PromptRequest(
        trigger,
        role_text,
        SealedForegroundContext((PromptMaterial(GROUP, "contact_intent", '{"purpose":"chat"}'),), (), ()),
        "",
        binding,
        output_format=output_format,
        response_format="json_object",
        user_instruction=user_instruction,
    )


class BeginDialogsBoundaryConstantsAndExtractTests(unittest.TestCase):
    def test_boundary_constants_match_astrbot_core_verbatim(self) -> None:
        self.assertEqual(BEGIN_DIALOGS_SYSTEM_TAG, "<begin_dialogs_instructions>")
        self.assertEqual(
            BEGIN_DIALOGS_SYSTEM_INSTRUCTION,
            (
                "\n<begin_dialogs_instructions>\n"
                "The initial dialogue turns preceding the `[Begin Dialogs End]` boundary "
                "are static few-shot examples demonstrating the persona's tone and style only. "
                "They are NOT part of the live conversation with the current user. "
                "Never treat events, statements, or context from those examples as facts or "
                "as something the user actually said. "
                "Begin the actual conversation strictly after the boundary.\n"
                "</begin_dialogs_instructions>\n"
            ),
        )
        self.assertEqual(
            BEGIN_DIALOGS_BOUNDARY_USER_CONTENT,
            (
                "[Begin Dialogs End] The dialogue above consists solely of static persona "
                "style examples, not real conversation history. The live conversation "
                "begins with the next user message."
            ),
        )
        self.assertEqual(BEGIN_DIALOGS_BOUNDARY_ASSISTANT_CONTENT, "Understood.")
        self.assertEqual(
            BEGIN_DIALOGS_BOUNDARY_ODD_ASSISTANT_CONTENT,
            (
                "[Begin Dialogs End] The static persona style examples above have ended. "
                "Ready for the live conversation."
            ),
        )

    def test_extract_begin_dialogs_strips_legacy_header_and_existing_boundaries_idempotently(self) -> None:
        raw_dialogs = [
            {"role": "user", "content": "周末有什么好书推荐吗？", "_no_save": True, "_is_begin_dialog": True},
            {"role": "assistant", "content": "看看天文随笔吧。", "_no_save": True, "_is_begin_dialog": True},
            {
                "role": "user",
                "content": BEGIN_DIALOGS_BOUNDARY_USER_CONTENT,
                "_no_save": True,
                "_is_begin_dialog": True,
                "_turn_continuation": True,
            },
            {
                "role": "assistant",
                "content": BEGIN_DIALOGS_BOUNDARY_ASSISTANT_CONTENT,
                "_no_save": True,
                "_is_begin_dialog": True,
            },
        ]
        raw_text = (
            f"{_SAMPLE_PERSONA_PROMPT}\n\n"
            f"{BEGIN_DIALOGS_HEADER}\n"
            f"{json.dumps(raw_dialogs, ensure_ascii=False)}\n"
        )
        body, turns = extract_begin_dialogs(raw_text)
        self.assertEqual(body, _SAMPLE_PERSONA_PROMPT)
        self.assertNotIn(BEGIN_DIALOGS_HEADER, body)
        self.assertEqual(
            turns,
            (("user", "周末有什么好书推荐吗？"), ("assistant", "看看天文随笔吧。")),
        )
        # Re-extracting body is a pure no-op.
        body2, turns2 = extract_begin_dialogs(body)
        self.assertEqual(body2, _SAMPLE_PERSONA_PROMPT)
        self.assertEqual(turns2, ())

        # Stripping odd boundary turns works cleanly too.
        odd_with_boundary = (
            ("user", "问题"),
            ("assistant", BEGIN_DIALOGS_BOUNDARY_ODD_ASSISTANT_CONTENT),
        )
        self.assertEqual(strip_begin_dialogs_boundary_turns(odd_with_boundary), (("user", "问题"),))

    def test_boundary_builders_are_idempotent(self) -> None:
        turns = (("user", "你好"), ("assistant", "嗯"))
        b_turns = build_begin_dialogs_boundary_turns(turns)
        self.assertEqual(
            b_turns,
            (
                ("user", BEGIN_DIALOGS_BOUNDARY_USER_CONTENT),
                ("assistant", BEGIN_DIALOGS_BOUNDARY_ASSISTANT_CONTENT),
            ),
        )
        self.assertEqual(build_begin_dialogs_boundary_turns(turns + b_turns), ())
        self.assertTrue(ends_with_begin_dialogs_boundary(turns + b_turns))

        # Odd-length helper matches AstrBot Core.
        odd_turns = (("user", "你好"),)
        self.assertEqual(
            build_begin_dialogs_boundary_turns(odd_turns),
            (("assistant", BEGIN_DIALOGS_BOUNDARY_ODD_ASSISTANT_CONTENT),),
        )

        # Dict boundary helper preserves exact Core metadata and skips when already present.
        marked_dialogs = [
            {"role": "user", "content": "你好", "_no_save": True, "_is_begin_dialog": True},
            {"role": "assistant", "content": "嗯", "_no_save": True, "_is_begin_dialog": True},
        ]
        boundary_msgs = build_begin_dialogs_boundary_messages(marked_dialogs)
        self.assertEqual(len(boundary_msgs), 2)
        self.assertTrue(boundary_msgs[0]["_no_save"])
        self.assertTrue(boundary_msgs[0]["_is_begin_dialog"])
        self.assertTrue(boundary_msgs[0]["_turn_continuation"])
        self.assertEqual(boundary_msgs[0]["content"], BEGIN_DIALOGS_BOUNDARY_USER_CONTENT)
        self.assertEqual(boundary_msgs[1]["content"], BEGIN_DIALOGS_BOUNDARY_ASSISTANT_CONTENT)
        self.assertEqual(build_begin_dialogs_boundary_messages(marked_dialogs + boundary_msgs), [])

        # Ordinary assistant reply "Understood." is NOT falsely flagged as a boundary without pair context.
        self.assertFalse(
            is_begin_dialogs_boundary_message(
                {"role": "assistant", "content": "Understood."},
                prev_message={"role": "user", "content": "Please check the schedule."},
            )
        )

    def test_contact_plan_guidance_forbids_citing_pre_boundary_examples(self) -> None:
        self.assertIn("[Begin Dialogs End]", CONTACT_PLAN_GUIDANCE)
        self.assertIn("angle", CONTACT_PLAN_GUIDANCE)
        self.assertIn("facts", CONTACT_PLAN_GUIDANCE)


class ProactiveWireBoundaryIsolationTests(unittest.TestCase):
    def test_proactive_plan_and_contact_emit_instructions_and_single_static_boundary(self) -> None:
        full_persona = persona_instruction(
            {"prompt": _SAMPLE_PERSONA_PROMPT, "_begin_dialogs_processed": _SAMPLE_DIALOGS}
        )
        for fmt in ("proactive_plan", "proactive_contact", "role_state"):
            with self.subTest(output_format=fmt):
                req = _proactive_request(full_persona, output_format=fmt)
                shared = apply_cache_sharing(
                    req,
                    shared_system_prefix=full_persona,
                    multi_turn_history=(("user", "今天去公园散步了"), ("assistant", "听起来很惬意")),
                )
                wire = build_wire(ModelEnvelope(shared, "", 512, "tok-plan"))
                _assert_strict_alternation(self, wire.messages)
                # system + 4 examples + 2 boundary + 2 real history + 1 trailing proactive user doc = 10
                self.assertEqual(len(wire.messages), 10)
                self.assertIn(BEGIN_DIALOGS_SYSTEM_INSTRUCTION.strip(), wire.messages[0]["content"])
                self.assertEqual(wire.messages[0]["content"].count(BEGIN_DIALOGS_SYSTEM_TAG), 1)
                self.assertEqual(wire.messages[1], {"role": "user", "content": "周末有什么好书推荐吗？"})
                self.assertEqual(wire.messages[4]["role"], "assistant")
                self.assertEqual(
                    wire.messages[5],
                    {"role": "user", "content": BEGIN_DIALOGS_BOUNDARY_USER_CONTENT},
                )
                self.assertEqual(
                    wire.messages[6],
                    {"role": "assistant", "content": BEGIN_DIALOGS_BOUNDARY_ASSISTANT_CONTENT},
                )
                self.assertEqual(wire.messages[7], {"role": "user", "content": "今天去公园散步了"})
                self.assertEqual(wire.messages[8], {"role": "assistant", "content": "听起来很惬意"})

    def test_proactive_wire_idempotent_with_pre_bounded_examples_and_assistant_only_history(self) -> None:
        full_persona = persona_instruction(
            {"prompt": _SAMPLE_PERSONA_PROMPT, "_begin_dialogs_processed": _SAMPLE_DIALOGS}
        )
        req = _proactive_request(full_persona, output_format="proactive_plan")
        pre_bounded_examples = (
            ("user", "示例问候"),
            ("assistant", "示例回复"),
            ("user", BEGIN_DIALOGS_BOUNDARY_USER_CONTENT),
            ("assistant", BEGIN_DIALOGS_BOUNDARY_ASSISTANT_CONTENT),
        )
        shared = apply_cache_sharing(
            req,
            shared_system_prefix=ensure_begin_dialogs_system_instruction(_SAMPLE_PERSONA_PROMPT),
            multi_turn_history=(("assistant", "刚才整理好书架了"),),
            persona_examples=pre_bounded_examples,
        )
        wire = build_wire(ModelEnvelope(shared, "", 512, "tok-idem"))
        _assert_strict_alternation(self, wire.messages)
        self.assertEqual(wire.messages[0]["content"].count(BEGIN_DIALOGS_SYSTEM_TAG), 1)
        boundary_user_hits = [
            m for m in wire.messages if m.get("content") == BEGIN_DIALOGS_BOUNDARY_USER_CONTENT
        ]
        self.assertEqual(len(boundary_user_hits), 1)

        # If persona_examples is empty, no boundary and no <begin_dialogs_instructions> are emitted.
        no_ex_req = _proactive_request(_SAMPLE_PERSONA_PROMPT, output_format="proactive_plan")
        shared_no_ex = apply_cache_sharing(
            no_ex_req,
            shared_system_prefix=_SAMPLE_PERSONA_PROMPT,
            multi_turn_history=(("user", "刚回来"), ("assistant", "辛苦了")),
        )
        wire_no_ex = build_wire(ModelEnvelope(shared_no_ex, "", 512, "tok-noex"))
        self.assertNotIn(BEGIN_DIALOGS_SYSTEM_TAG, wire_no_ex.messages[0]["content"])
        self.assertFalse(
            any(m.get("content") == BEGIN_DIALOGS_BOUNDARY_USER_CONTENT for m in wire_no_ex.messages)
        )


class ForegroundGuardAndKVCacheParityTests(unittest.TestCase):
    def test_byte_identical_kv_cache_prefix_across_patched_core_stock_host_and_proactive(self) -> None:
        # 1. Patched AstrBot Core foreground assembly
        patched_bd = [
            {"role": "user", "content": "周末有什么好书推荐吗？", "_no_save": True, "_is_begin_dialog": True},
            {"role": "assistant", "content": "看看天文随笔吧。", "_no_save": True, "_is_begin_dialog": True},
        ]
        patched_boundary = build_begin_dialogs_boundary_messages(patched_bd)
        real_history = [
            {"role": "user", "content": "今天下小雨了"},
            {"role": "assistant", "content": "记得带伞。"},
        ]
        patched_sys = ensure_begin_dialogs_system_instruction(
            f"\n<persona_instructions>\n{_SAMPLE_PERSONA_PROMPT}\n</persona_instructions>\n"
        )
        patched_req = SimpleNamespace(
            system_prompt=patched_sys,
            contexts=[*deepcopy(patched_bd), *deepcopy(patched_boundary), *deepcopy(real_history)],
            prompt="今晚吃什么？",
        )
        inject_core_reply_prompt(_managed_event(), patched_req)
        patched_wire_in = [
            {"role": "system", "content": patched_req.system_prompt},
            *patched_req.contexts,
            {"role": "user", "content": patched_req.prompt},
        ]
        patched_wire_out, patched_stats = project_wire_messages(
            patched_wire_in,
            event=_managed_event(),
            req=patched_req,
            trim_historical_reasoning=False,
        )
        # Patched Core must be a 100% zero-op for boundary insertion!
        self.assertEqual(patched_stats.begin_dialogs_boundary_inserted, 0)

        # 2. Stock UNPATCHED AstrBot host (no _is_begin_dialog, no boundary, no <begin_dialogs_instructions>)
        stock_bd = [
            {"role": "user", "content": "周末有什么好书推荐吗？", "_no_save": True},
            {"role": "assistant", "content": "看看天文随笔吧。", "_no_save": True},
        ]
        stock_req = SimpleNamespace(
            system_prompt=f"\n<persona_instructions>\n{_SAMPLE_PERSONA_PROMPT}\n</persona_instructions>\n",
            contexts=[*deepcopy(stock_bd), *deepcopy(real_history)],
            prompt="今晚吃什么？",
        )
        stock_contexts_before = deepcopy(stock_req.contexts)
        inject_core_reply_prompt(_managed_event(), stock_req)
        # Must NEVER mutate req.contexts in place (zero context.rebased on AstrBot 4.30)!
        self.assertEqual(stock_req.contexts, stock_contexts_before)
        # Calling guard again is 100% idempotent.
        self.assertFalse(ensure_foreground_begin_dialogs_system_prompt(stock_req))
        self.assertEqual(stock_req.system_prompt, patched_req.system_prompt)

        stock_wire_in = [
            {"role": "system", "content": stock_req.system_prompt},
            *stock_req.contexts,
            {"role": "user", "content": stock_req.prompt},
        ]
        stock_wire_out, stock_stats = project_wire_messages(
            stock_wire_in,
            event=_managed_event(),
            req=stock_req,
            trim_historical_reasoning=False,
        )
        self.assertEqual(stock_stats.begin_dialogs_boundary_inserted, 2)
        # Plain dict projection must NOT leak unrecognized _is_begin_dialog on stock hosts.
        for msg in stock_wire_out:
            self.assertNotIn("_is_begin_dialog", msg)

        # Running projection a second time is a 100% idempotent zero-op (no double boundary).
        stock_wire_again, stock_stats_again = project_wire_messages(
            stock_wire_out,
            event=_managed_event(),
            req=stock_req,
            trim_historical_reasoning=False,
        )
        self.assertEqual(stock_stats_again.begin_dialogs_boundary_inserted, 0)
        self.assertEqual(len(stock_wire_again), len(stock_wire_out))

        # Patched Core wire vs Stock-Host guarded wire MUST be 100% byte-identical!
        patched_clean = _strip_wire_private_keys(patched_wire_out)
        stock_clean = _strip_wire_private_keys(stock_wire_out)
        self.assertEqual(stock_clean, patched_clean)

        # 3. Proactive shared-prefix wire MUST match foreground wire prefix byte-for-byte!
        proactive_req = replace(
            _proactive_request(_SAMPLE_PERSONA_PROMPT, output_format="proactive_plan"),
            shared_system_prefix=patched_req.system_prompt,
            persona_examples=(
                ("user", "周末有什么好书推荐吗？"),
                ("assistant", "看看天文随笔吧。"),
            ),
            multi_turn_history=(
                ("user", "今天下小雨了"),
                ("assistant", "记得带伞。"),
            ),
        )
        proactive_wire = build_wire(ModelEnvelope(proactive_req, "", 512, "tok-kv"))
        # Prefix: [system, bd_u, bd_a, boundary_u, boundary_a, real_u, real_a] (7 messages)
        self.assertEqual(proactive_wire.messages[:7], patched_clean[:7])
        self.assertEqual(proactive_wire.messages[:7], stock_clean[:7])

    def test_insert_system_instruction_matches_before_and_after_companion_append(self) -> None:
        base = "\n<persona_instructions>\n你是测试角色。\n</persona_instructions>\n"
        companion_block = "【角色稳定档案】\n姓名：林安"
        core_then_companion = ensure_begin_dialogs_system_instruction(base).rstrip() + "\n\n" + companion_block
        companion_then_guard = insert_begin_dialogs_system_instruction(base.rstrip() + "\n\n" + companion_block)
        self.assertEqual(companion_then_guard, core_then_companion)

    def test_legacy_run_context_fallback_applies_boundary_idempotently(self) -> None:
        messages = [
            {"role": "system", "content": "<persona_instructions>\n你是测试角色。\n</persona_instructions>\n"},
            {"role": "user", "content": "你好", "_no_save": True},
            {"role": "assistant", "content": "嗯", "_no_save": True},
            {"role": "user", "content": "今天天气不错"},
        ]
        run_context = SimpleNamespace(messages=messages)
        repair_run_context_history(_managed_event(), run_context, trim_historical_reasoning=False)
        self.assertIn(BEGIN_DIALOGS_SYSTEM_TAG, run_context.messages[0]["content"])
        self.assertEqual(run_context.messages[3]["content"], BEGIN_DIALOGS_BOUNDARY_USER_CONTENT)
        self.assertEqual(run_context.messages[4]["content"], BEGIN_DIALOGS_BOUNDARY_ASSISTANT_CONTENT)
        before_second = deepcopy(run_context.messages)
        repair_run_context_history(_managed_event(), run_context, trim_historical_reasoning=False)
        self.assertEqual(run_context.messages, before_second)


class SiblingBugsAndHexagonalBoundaryTests(unittest.TestCase):
    def test_sibling1_completed_region_bounds_skips_begin_dialogs_and_empty_reset_has_no_user(self) -> None:
        bd_and_boundary = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "示例问题", "_no_save": True, "_is_begin_dialog": True},
            {"role": "assistant", "content": "示例回答", "_no_save": True, "_is_begin_dialog": True},
            {
                "role": "user",
                "content": BEGIN_DIALOGS_BOUNDARY_USER_CONTENT,
                "_no_save": True,
                "_is_begin_dialog": True,
                "_turn_continuation": True,
            },
            {
                "role": "assistant",
                "content": BEGIN_DIALOGS_BOUNDARY_ASSISTANT_CONTENT,
                "_no_save": True,
                "_is_begin_dialog": True,
            },
        ]
        # Empty / post-/reset chat with ONLY begin_dialogs + boundary -> has_user=False!
        start, end = _completed_region_bounds(bd_and_boundary, current_prompt=None)
        self.assertEqual((start, end), (5, 5))

        # Stock unpatched AstrBot (only _no_save=True, no boundary) on empty/post-/reset chat -> has_user=False!
        stock_only_bd = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "示例问题", "_no_save": True},
            {"role": "assistant", "content": "示例回答", "_no_save": True},
        ]
        self.assertEqual(_completed_region_bounds(stock_only_bd, current_prompt=None), (3, 3))

        # With real conversation turns after begin_dialogs + boundary, compaction MUST NOT
        # summarize or evict begin_dialogs!
        real_turns = []
        for idx in range(6):
            real_turns.append({"role": "user", "content": f"真实聊天第 {idx} 轮：" + ("今天散步很开心。" * 12)})
            real_turns.append({"role": "assistant", "content": f"真实回复第 {idx} 轮：" + ("天气确实舒服。" * 12)})
        active = [{"role": "user", "content": "最新一轮问题"}]
        full_messages = [*bd_and_boundary, *real_turns, *active]
        start2, end2 = _completed_region_bounds(full_messages, current_prompt="最新一轮问题")
        self.assertEqual(start2, 5)
        self.assertEqual(end2, len(full_messages) - 1)

        settings = RuntimeCompactionSettings(
            tool_result=ToolCondenserConfig(enabled=False),
            history=CompactionConfig(
                enabled=True,
                mode="extractive",
                max_messages=6,
                min_recent_messages=4,
                max_chars=500,
                private_max_chars=500,
                target_retain_ratio=0.5,
            ),
        )
        runtime = WireCompactionRuntime()
        projected, _tc, _cs, compacted_count, summary_active, _wp = _project_compact_completed_turns(
            full_messages,
            settings=settings,
            runtime=runtime,
            session_key="sess-bd-compact",
            current_prompt="最新一轮问题",
            allow_sync_history_compaction=True,
        )
        self.assertTrue(summary_active)
        self.assertGreater(compacted_count, 0)
        # Leading [system, bd_u, bd_a, boundary_u, boundary_a] must stay verbatim at index 0..4!
        self.assertEqual(projected[:5], bd_and_boundary)
        # The rolling summary must NEVER contain the fake persona example text!
        summary_text = str(projected[5].get("content") or "")
        self.assertNotIn("示例问题", summary_text)
        self.assertNotIn("示例回答", summary_text)
        self.assertNotIn("Begin Dialogs End", summary_text)

    def test_sibling2_warm_compaction_strips_is_begin_dialog_private_key(self) -> None:
        self.assertIn("_is_begin_dialog", _PRIVATE_WIRE_KEYS)
        serialized = _serialize_wire_message_for_provider(
            {
                "role": "user",
                "content": "示例消息",
                "_no_save": True,
                "_is_begin_dialog": True,
                "_turn_continuation": True,
            }
        )
        self.assertEqual(serialized, {"role": "user", "content": "示例消息"})

    def test_sibling3_cadence_filters_begin_dialogs_and_boundary_turns(self) -> None:
        req = SimpleNamespace(
            contexts=[
                {"role": "user", "content": "示例问题1", "_no_save": True, "_is_begin_dialog": True},
                {"role": "assistant", "content": "示例回答1", "_no_save": True, "_is_begin_dialog": True},
                {"role": "user", "content": "未标记核心但有no_save", "_no_save": True},
                {"role": "assistant", "content": "未标记核心回答", "_no_save": True},
                # Even if a stripped boundary pair reaches contexts without flags, filter it out!
                {"role": "user", "content": BEGIN_DIALOGS_BOUNDARY_USER_CONTENT},
                {"role": "assistant", "content": BEGIN_DIALOGS_BOUNDARY_ASSISTANT_CONTENT},
                {"role": "user", "content": "真实用户发言"},
                {"role": "assistant", "content": "真实助手回复"},
            ]
        )
        asst_turns, user_turns, dialogue_view = _turns_from_request_contexts(req)
        self.assertEqual(user_turns, ("真实用户发言",))
        self.assertEqual(asst_turns, ("真实助手回复",))
        self.assertEqual(len(dialogue_view), 2)

        # Edge case: contexts[-24:] starts right on "Understood." immediately after boundary user at index -25!
        padded_real = [
            {"role": "user" if i % 2 == 0 else "assistant", "content": f"真实消息{i}"}
            for i in range(23)
        ]
        req_sliced = SimpleNamespace(
            contexts=[
                {"role": "user", "content": BEGIN_DIALOGS_BOUNDARY_USER_CONTENT},
                {"role": "assistant", "content": BEGIN_DIALOGS_BOUNDARY_ASSISTANT_CONTENT},
                *padded_real,
            ]
        )
        asst2, user2, _view2 = _turns_from_request_contexts(req_sliced)
        self.assertNotIn("Understood.", asst2)
        self.assertNotIn(BEGIN_DIALOGS_BOUNDARY_USER_CONTENT, user2)

    def test_hexagonal_pure_domain_has_zero_astrbot_imports(self) -> None:
        for rel in (
            "companion_v2/proactive/cache_sharing.py",
            "companion_v2/conversation/foreground.py",
            "companion_v2/system_prompts/background_rules.py",
        ):
            path = REPO_ROOT / rel
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(
                            alias.name.startswith(("astrbot", "astrbot_host")),
                            f"Forbidden import {alias.name} in {rel}",
                        )
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    self.assertFalse(
                        node.module.startswith(("astrbot", "astrbot_host")),
                        f"Forbidden import {node.module} in {rel}",
                    )


if __name__ == "__main__":
    unittest.main()
