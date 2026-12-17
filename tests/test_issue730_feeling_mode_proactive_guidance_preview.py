"""End-to-end verification for Issue #730 (v7.4.0 follow-up).

Covers all three deliverables and exact v7.4.0 reproduction scenarios:
1. Foreground state injection mode (`full` vs `feeling_only`) for private chat
   and proactive contact + zero-intensity (`humanized_state_intensity == 0`)
   alignment, while keeping background `role.state.maintain` numeric axes &
   timelines untouched and reading records / diaries independently preserved.
2. Per-purpose proactive `round_guidance` control (`default` / `custom` / `off`)
   decoupling built-in purpose and cadence guidance from
   factual & safety contracts (`rhythm` sent count/limit, reply timing, contact
   origin, source checks, `send`/`skip` JSON schema) in both single-stage and
   two-stage proactive pipelines.
3. Enriched per-role prompt preview metadata (`injection_slot`,
   `injection_slot_label`, `trigger_condition`, `source_field`, `editable`,
   `jump_target`, `purpose_guidance_options`) reflecting live config changes.
"""

from datetime import datetime, timezone
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_context import build_core_reply_prompt
from astrbot_host.core_reply_perception import (
    inject_core_reply_perception_context,
    inject_core_reply_perception_policy,
)
from companion_v2.configuration.models import ConfigurationError
from companion_v2.conversation.foreground import ContextContribution, ContributionState
from companion_v2.conversation.reply_settings import GROUP as REPLY_GROUP
from companion_v2.conversation.state_context import (
    ConversationStateContext,
    FEELING_ONLY_STATE_INSTRUCTION,
    project_feeling_only_simulation,
)
from companion_v2.execution.models import TaskError, digest, encode, stamp
from companion_v2.foundation.refs import (
    ScopeKind,
    ScopeRef,
    SourceRef,
    SubjectKind,
    SubjectRef,
    VersionRef,
)
from companion_v2.proactive.configuration import (
    MAX_PURPOSE_GUIDANCE_CHARS,
    PURPOSES as PROACTIVE_PURPOSES,
    configuration_fields as contact_configuration_fields,
)
CONTACT_DEFAULTS = {
    field.field_id.split("proactive.contact.", 1)[1]: field.default
    for field in contact_configuration_fields()
}
from companion_v2.proactive.prompts import (
    CONTACT_EVIDENCE,
    CONTACT_FORMAT,
    PURPOSE_INSTRUCTIONS,
    RHYTHM_FACTS_INSTRUCTION,
    RHYTHM_INSTRUCTION,
    request_for,
    resolve_purpose_guidance,
)
from companion_v2.proactive.service import role_state_for_prompt
from companion_v2.proactive.staged_prompts import plan_request_for, write_request_for
from companion_v2.role_work.state.configuration import (
    DEFAULTS as STATE_DEFAULTS,
    DEFAULT_STATE_INJECTION_MODE,
    validate_injection_modes,
)
from companion_v2.role_work.state.cycle_prompts import INSTRUCTION as CYCLE_INSTRUCTION
from companion_v2.role_work.state.humanized import BAND_INSTRUCTION as STATE_BAND_INSTRUCTION
from companion_v2.role_work.state.mood.prompts import REPLY as MOOD_REPLY_INSTRUCTION
from companion_v2.role_work.state.service import INSTRUCTION as STATE_INSTRUCTION
from companion_v2.system_prompts import catalog
from companion_v2.system_prompts.preview import (
    INJECTION_SLOT_LABELS,
    build_preview,
    build_role_preview,
    estimate_tokens,
)
from tests.proactive_support import ContactFixture
from tests.test_role_tool_loop import answered


AT = datetime(2026, 10, 16, 13, 30, tzinfo=timezone.utc)


class _Event:
    def __init__(self):
        self.extra = {}

    def get_extra(self, key, default=None):
        return self.extra.get(key, default)


def _rich_simulation():
    """Realistic v7.4.0 maintained state with full numeric axes, telemetry, and cycle timeline."""
    return {
        "state": "saved",
        "revision": 9,
        "values": {
            "energy": 42,
            "hunger": None,
            "health": None,
            "sleep": "眼皮有点沉，看字久了发困",
            "busy": None,
            "mood": {
                "baseline": 6,
                "joy": 7,
                "anger": 1,
                "sorrow": 4,
                "fear": 2,
                "intensity": "moderate",
                "description": "看书看得有点入神，心情平静略微发沉",
            },
            "location": "书桌边",
            "cycle": "轻微经前乏力",
            "conditions": [
                {"kind": "health", "text": "肩颈有点酸", "severity": 2},
            ],
        },
        "mood_dynamics": {
            "neutral": False,
            "reference": {"joy": 5.5, "anger": 1.0, "sorrow": 2.5, "fear": 1.2},
            "half_life_minutes": 180,
        },
        "sleep_execution": {
            "state": "awake",
            "awake_minutes": 725,
            "sleep_pressure": 0.78,
            "sleep_debt_minutes": 95,
        },
        "cycle_timeline": {
            "applicability": "applicable",
            "phase": "luteal",
            "day": 25,
            "cycle_length": 28,
            "phase_expression": "经前期情绪起伏偏大",
            "energy_tendency": -10,
            "reference_probability": 0.6,
        },
    }


def _companion_background(request):
    raw = request.extra_user_content_parts[0].text
    payload = json.loads(
        raw.removeprefix("<companion_v2_context>\n").removesuffix("\n</companion_v2_context>")
    )
    return payload["companion_background"]


def _reading_and_diary_contributions(private_source):
    reading_payload = {
        "context_at": stamp(AT),
        "activities": [
            {
                "kind": "reading",
                "title": "《小王子》",
                "state": "completed",
                "completed_reading_receipt": {"start_offset": 0, "end_offset": 1200},
                "book_progress": {"completed_book": False, "read_chars": 1200},
                "reflection": "读到狐狸和驯养那一章很有感触",
            }
        ],
        "journals": [
            {
                "kind": "diary",
                "local_date": "2026-10-16",
                "summary": "今晚读完《小王子》的一章，窗外很安静。",
            }
        ],
    }
    return (
        ContextContribution(
            "life-reading-and-diary",
            "role.life",
            "role_life",
            ContributionState.READY,
            encode(reading_payload),
            private_source,
        ),
    )


def _build_private_reply_request(*, injection_mode, intensity, simulation=None):
    """Run the real core reply prompt + perception policy/context pipeline for a book question."""
    sim = _rich_simulation() if simulation is None else simulation
    private_scope = ScopeRef(
        "install-730", "qq-main", ScopeKind.PRIVATE, "member-1",
        "bot-1", "account-1", "private-window", "private-session",
    )
    private_source = SourceRef(
        "state-source-730", "role.state", private_scope,
        VersionRef("state-source-730", 1), AT,
    )
    state_settings = {
        "enabled": True,
        "mood_enabled": True,
        "cycle_enabled": True,
        "calendar_enabled": False,
        "humanized_state_intensity": intensity,
        "reply_state_injection_mode": injection_mode,
        "proactive_state_injection_mode": "full",
    }
    feeling_only = injection_mode == "feeling_only" or intensity == 0
    projected = project_feeling_only_simulation(sim) if feeling_only else sim
    state_material = ContextContribution(
        "role-state",
        "role.state",
        "role_state",
        ContributionState.READY,
        encode({"simulation": projected, **({} if feeling_only else {"activities": {"items": [], "partial": False}})}),
        private_source,
    )
    intensity_material = ContextContribution(
        "role-state-humanized",
        "role.state",
        "role_state_intensity",
        ContributionState.READY,
        encode({"intensity": intensity}),
        private_source,
    )
    role_state_owner = NS(
        service=NS(settings=lambda *_args: (state_settings, "tok-state")),
        capture=lambda *_args: {"state": "ready"},
        contributions=lambda *_args, **_kwargs: (state_material, intensity_material),
        instruction=ConversationStateContext.instruction,
        base_instruction=ConversationStateContext.base_instruction,
        is_feeling_only=ConversationStateContext.is_feeling_only,
    )
    life_contribs = _reading_and_diary_contributions(private_source)
    life_owner = NS(
        capture=lambda *_args, **_kwargs: {"state": "ready", "references": []},
        contributions=lambda *_args, **_kwargs: life_contribs,
    )
    messages = NS(
        role_profile_context=None,
        acquaintance=NS(card_contribution=lambda *_args, **_kwargs: None),
        knowledge=None,
        proactive_inspirations=None,
        relationship_profile_context=None,
        memory_context=None,
        relationship_context=None,
        life_context=life_owner,
        role_growth_context=None,
        role_self_review_context=None,
        open_items_context=None,
        role_state_context=role_state_owner,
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
        # Exercise the full static contract independently of the prompt diet default.
        REPLY_GROUP + ".prompt_minimal_persona_mode": False,
        REPLY_GROUP + ".enable_humanized_expression": False,
        REPLY_GROUP + ".humanized_expression_prompt": "",
    }
    application = NS(
        messages=messages,
        perception_settings=NS(capture=lambda *_args: {"settings": perception_settings}),
        reply_settings=NS(snapshot=lambda *_args: NS(values=reply_values)),
        router=NS(profiles={}),
        tools=NS(group_participation=None),
    )
    native_input = NS(
        text="你刚刚看的那本书看到哪儿啦？感觉怎么样？",
        event_id="issue-730-book-turn",
        received_at=AT,
    )
    context = NS(
        scope=private_scope,
        actor=NS(principal=NS(native_account_id="member-1")),
        role_binding=NS(role=NS(kind=SubjectKind.BOT, subject_id="role-a")),
        key="issue-730-private-ctx",
    )
    prompt = build_core_reply_prompt(application, context, native_input, at=AT)
    event = _Event()
    event.extra[CORE_REPLY_CONTEXT_EXTRA] = {
        "prepared": {
            "context": context,
            "native_input": native_input,
            "prompt_instruction": prompt.context_instruction,
            "stable_prompt_instruction": prompt.stable_instruction,
            "context_sections": prompt.sections,
            "static_contract_features": prompt.static_contract_features,
            "perception_options": prompt.perception_options,
            "perception_context": prompt.perception_context,
            "perception_instructions": prompt.perception_instructions,
            "perception_guidance": prompt.perception_guidance,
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
    return prompt, event, request


class Deliverable1StateInjectionModeTests(unittest.IsolatedAsyncioTestCase):
    """Exact reproduction of Issue #730 Scenario 1: Private chat book question & state modes."""

    def test_state_injection_mode_defaults_and_validation_preserve_backward_compatibility(self):
        self.assertEqual(DEFAULT_STATE_INJECTION_MODE, "full")
        self.assertEqual(STATE_DEFAULTS["reply_state_injection_mode"], "full")
        self.assertEqual(STATE_DEFAULTS["proactive_state_injection_mode"], "full")

        validate_injection_modes({
            "reply_state_injection_mode": "feeling_only",
            "proactive_state_injection_mode": "full",
        })
        for invalid in ("off", "minimal", "", 123, None):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ConfigurationError):
                    validate_injection_modes({"reply_state_injection_mode": invalid})
                with self.assertRaises(ConfigurationError):
                    validate_injection_modes({"proactive_state_injection_mode": invalid})

    def test_project_feeling_only_omits_numeric_fields_and_missing_items_cleanly(self):
        sim = _rich_simulation()
        projected = project_feeling_only_simulation(sim)
        self.assertEqual(projected["mode"], "feeling_only")
        self.assertEqual(projected["sleep_execution"], {"state": "awake"})
        values = projected["values"]
        self.assertEqual(values["mood"], "看书看得有点入神，心情平静略微发沉")
        self.assertEqual(values["sleep"], "眼皮有点沉，看字久了发困")
        self.assertEqual(values["cycle"], "轻微经前乏力")
        self.assertEqual(values["conditions"], [{"text": "肩颈有点酸", "kind": "health"}])
        # Missing items must be cleanly absent rather than null/empty strings.
        for absent in ("energy", "hunger", "health", "busy", "location"):
            self.assertNotIn(absent, values)
        serialized = encode(projected)
        for forbidden in (
            "joy", "anger", "sorrow", "fear", "baseline", "intensity",
            "mood_dynamics", "sleep_pressure", "awake_minutes", "sleep_debt_minutes",
            "cycle_timeline", "phase_expression", "energy_tendency", "reference_probability",
            "书桌边", "severity",
        ):
            self.assertNotIn(forbidden, serialized)

    async def test_private_chat_book_question_full_default_matches_v740(self):
        prompt, event, request = _build_private_reply_request(injection_mode="full", intensity=50)
        inject_core_reply_perception_policy(event, request)
        await inject_core_reply_perception_context(event, request)

        context_text = _companion_background(request)
        # Reading record + diary preserved.
        self.assertIn("《小王子》", context_text)
        self.assertIn("狐狸和驯养", context_text)
        self.assertIn("今晚读完《小王子》的一章", context_text)
        # Full default keeps exact v7.4.0 numeric state & explanations.
        self.assertIn("sleep_pressure", context_text)
        self.assertIn("awake_minutes", context_text)
        self.assertIn("cycle_timeline", context_text)
        self.assertIn("当前心绪", context_text)
        self.assertIn("随时间缓和后的当前余韵", context_text)
        self.assertNotIn("joy=7", context_text)
        self.assertIn(STATE_INSTRUCTION, request.system_prompt)
        self.assertIn(MOOD_REPLY_INSTRUCTION, request.system_prompt)
        self.assertIn(CYCLE_INSTRUCTION, request.system_prompt)
        self.assertNotIn(FEELING_ONLY_STATE_INSTRUCTION, request.system_prompt)
        self.assertTrue(prompt.static_contract_features["role_state"])
        self.assertFalse(prompt.static_contract_features["role_state_feeling_only"])

    async def test_private_chat_book_question_feeling_only_preserves_reading_diary_and_strips_numbers(self):
        prompt, event, request = _build_private_reply_request(injection_mode="feeling_only", intensity=50)
        inject_core_reply_perception_policy(event, request)
        await inject_core_reply_perception_context(event, request)

        context_text = _companion_background(request)
        combined = request.system_prompt + "\n" + context_text + "\n" + prompt.context_instruction

        # Reading record & diary remain independently governed and intact.
        self.assertIn("《小王子》", context_text)
        self.assertIn("狐狸和驯养", context_text)
        self.assertIn("今晚读完《小王子》的一章", context_text)
        # Existing subjective feeling & awake state preserved (zero LLM calls).
        self.assertIn("看书看得有点入神，心情平静略微发沉", context_text)
        self.assertIn("眼皮有点沉，看字久了发困", context_text)
        self.assertIn("肩颈有点酸", context_text)
        self.assertIn('"sleep_execution":{"state":"awake"}', context_text)
        self.assertIn(FEELING_ONLY_STATE_INSTRUCTION, request.system_prompt)

        # Numeric axes, sleep telemetry, cycle timelines & numeric explanation sentences are completely absent.
        for forbidden in (
            '"joy"', '"anger"', '"sorrow"', '"fear"', '"baseline"', '"mood_dynamics"',
            "joy=", "anger=", "sorrow=", "fear=",
            '"energy"', "sleep_pressure", "awake_minutes", "sleep_debt_minutes",
            "cycle_timeline", "phase_expression", "energy_tendency", "reference_probability",
            "情绪数值只影响", "随时间缓和后的当前余韵",
            STATE_INSTRUCTION, MOOD_REPLY_INSTRUCTION, CYCLE_INSTRUCTION,
        ):
            self.assertNotIn(forbidden, combined, f"unexpected numeric token or rule leaked: {forbidden}")
        self.assertFalse(prompt.static_contract_features["role_state"])
        self.assertTrue(prompt.static_contract_features["role_state_feeling_only"])
        self.assertFalse(prompt.static_contract_features["mood"])
        self.assertFalse(prompt.static_contract_features["cycle"])

    async def test_private_chat_book_question_zero_intensity_respects_feeling_only_and_omits_band_rules(self):
        prompt, event, request = _build_private_reply_request(injection_mode="full", intensity=0)
        inject_core_reply_perception_policy(event, request)
        await inject_core_reply_perception_context(event, request)

        context_text = _companion_background(request)
        combined = request.system_prompt + "\n" + context_text + "\n" + prompt.context_instruction

        # Reading record + diary + subjective feeling preserved.
        self.assertIn("《小王子》", context_text)
        self.assertIn("今晚读完《小王子》的一章", context_text)
        self.assertIn("看书看得有点入神，心情平静略微发沉", context_text)
        self.assertIn('"sleep_execution":{"state":"awake"}', context_text)
        self.assertIn(FEELING_ONLY_STATE_INSTRUCTION, request.system_prompt)

        # Zero intensity also omits numeric fields, numeric explanations, AND expression-band prose pressure.
        for forbidden in (
            '"joy"', '"anger"', '"sorrow"', '"fear"', '"energy"',
            "joy=", "anger=", "sorrow=", "fear=",
            "sleep_pressure", "awake_minutes", "sleep_debt_minutes", "cycle_timeline",
            "情绪数值只影响", "随时间缓和后的当前余韵",
            STATE_INSTRUCTION, MOOD_REPLY_INSTRUCTION, CYCLE_INSTRUCTION, STATE_BAND_INSTRUCTION,
        ):
            self.assertNotIn(forbidden, combined, f"zero intensity leaked: {forbidden}")
        self.assertFalse(prompt.static_contract_features["state_band"])

    def test_proactive_role_state_for_prompt_respects_feeling_only_and_zero_intensity(self):
        summary = {
            "energy": 35,
            "mood": "雨天有点犯懒",
            "mood_axes": {"joy": 4.2, "anger": 0.0, "sorrow": 3.5, "fear": 0.4},
            "sleep": "午后略困",
            "busy": "刚收拾完桌面",
            "hunger": "有点想喝热茶",
            "health": "还好",
            "location": "书房",
            "conditions": ["肩颈发紧"],
            "sleep_execution": {
                "state": "awake",
                "sleep_progress_note": "刚刚睡醒",
                "awake_minutes": 480,
                "sleep_pressure": 0.62,
                "sleep_debt_minutes": 45,
            },
        }
        # Default "full" mode preserves numeric fields for proactive prompts.
        full = role_state_for_prompt(summary, "chat", injection_mode="full", intensity=50)
        self.assertEqual(full["energy"], 35)
        self.assertIn("mood_axes", full)
        self.assertEqual(full["sleep_execution"]["sleep_pressure"], 0.62)

        # feeling_only OR intensity=0 strips numeric fields & location while preserving subjective feelings.
        for mode, intensity in (("feeling_only", 50), ("full", 0)):
            with self.subTest(mode=mode, intensity=intensity):
                projected = role_state_for_prompt(summary, "chat", injection_mode=mode, intensity=intensity)
                self.assertEqual(projected["mood"], "雨天有点犯懒")
                self.assertEqual(projected["sleep"], "午后略困")
                self.assertEqual(projected["busy"], "刚收拾完桌面")
                self.assertEqual(projected["conditions"], ["肩颈发紧"])
                self.assertEqual(projected["sleep_execution"], {
                    "state": "awake", "sleep_progress_note": "刚刚睡醒",
                })
                for stripped in ("energy", "mood_axes", "location", "hunger", "health"):
                    self.assertNotIn(stripped, projected)
                serialized = encode(projected)
                for forbidden in ("sleep_pressure", "awake_minutes", "sleep_debt_minutes", "joy"):
                    self.assertNotIn(forbidden, serialized)

    def test_snapshot_sealing_and_legacy_replay_without_state_injection_mode(self):
        sim = _rich_simulation()
        activities = {"items": [], "partial": False}
        private_scope = ScopeRef(
            "install-730", "qq-main", ScopeKind.PRIVATE, "member-1",
            "bot-1", "account-1", "private-window", "private-session",
        )
        source = SourceRef("state-src", "role.state", private_scope, VersionRef("state-src", 1), AT)
        context = NS(
            scope=private_scope,
            actor=NS(subject=SubjectRef("install-730", SubjectKind.HUMAN, "member-1")),
            key="ctx-730",
        )
        runtime = NS(transaction=lambda: _NullCtx(), read_snapshot=lambda: _NullCtx())
        source_dict = json.loads(encode(source))
        service = NS(
            runtime=runtime,
            settings=lambda _ctx: ({"enabled": True, "reply_state_injection_mode": "feeling_only",
                                    "humanized_state_intensity": 50}, "tok"),
            read=lambda _ctx, **_kw: sim,
            activity_context=lambda _ctx, **_kw: activities,
            records=NS(storage=lambda _ctx: "role", version=lambda *_a, **_kw: {"sources": [source_dict]}),
            access=NS(
                evidence=lambda *_a, **_kw: None,
                sources=NS(validate_reference_for_audience=lambda *_a, **_kw: NS(ok=True, unwrap=lambda: True)),
            ),
            body_clock=NS(reference=lambda _ctx: None),
            publish_projection=lambda _ctx, _st, at: source_dict,
        )
        state_ctx = ConversationStateContext(service)
        # Verify background read retains full numeric axes even when foreground mode is feeling_only.
        self.assertEqual(service.read(context)["values"]["energy"], 42)
        self.assertEqual(service.read(context)["values"]["mood"]["joy"], 7)

        legacy_snapshot = {
            "revision": sim["revision"],
            "hash": digest(sim),
            "activity_hash": digest(activities),
            "captured_at": stamp(AT),
            "activities": [],
            "activity_unavailable": False,
            "activity_partial": False,
            "projection_version": 3,
            "storage": "role",
            "sleep": None,
            "source": json.loads(encode(source)),
        }
        # Legacy snapshot omits `state_injection_mode` and must replay with full v7.4.0 semantics.
        with unittest.mock.patch("companion_v2.conversation.state_context.validation_batch", lambda *_a: _NullCtx()):
            with unittest.mock.patch("companion_v2.conversation.state_context.require", lambda x: x):
                legacy_contribs = state_ctx.contributions(legacy_snapshot, context, AT)
        legacy_payload = json.loads(legacy_contribs[0].payload)
        self.assertEqual(legacy_payload["simulation"]["values"]["energy"], 42)

        # Feeling-only snapshot projects simulation cleanly without calling any LLM.
        feeling_snapshot = {**legacy_snapshot, "state_injection_mode": "feeling_only", "humanized_intensity": 50}
        with unittest.mock.patch("companion_v2.conversation.state_context.validation_batch", lambda *_a: _NullCtx()):
            with unittest.mock.patch("companion_v2.conversation.state_context.require", lambda x: x):
                feeling_contribs = state_ctx.contributions(feeling_snapshot, context, AT)
        feeling_payload = json.loads(feeling_contribs[0].payload)
        self.assertEqual(feeling_payload["simulation"]["mode"], "feeling_only")
        self.assertNotIn("energy", feeling_payload["simulation"].get("values", {}))
        self.assertEqual(ConversationStateContext.base_instruction(feeling_contribs), FEELING_ONLY_STATE_INSTRUCTION)

        # Invalid sealed injection mode is rejected strictly.
        bad_snapshot = {**legacy_snapshot, "state_injection_mode": "bogus"}
        with unittest.mock.patch("companion_v2.conversation.state_context.validation_batch", lambda *_a: _NullCtx()):
            with self.assertRaises(TaskError) as exc:
                state_ctx.contributions(bad_snapshot, context, AT)
        self.assertEqual(exc.exception.code, "state_snapshot_invalid")


class _NullCtx:
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


def _proactive_job(purpose="chat", *, thought_summary="想起最近看过的一本小书，顺口打个招呼", plan=None):
    scope = ScopeRef(
        "install-730", "qq-main", ScopeKind.PRIVATE, "member-1",
        "bot-1", "account-1", "private-window", "private-session",
    )
    principal = NS(installation_id="install-730", platform="qq-main", bot_id="bot-1", account_id="account-1")
    opportunity = NS(opportunity_id=f"opp-{purpose}", opened_at=AT)
    thought = NS(summary=thought_summary, opportunity=opportunity)
    return NS(
        intent=NS(purpose=purpose, thought=thought),
        context=NS(
            actor=NS(principal=principal),
            scope=scope,
            role_binding=NS(role=NS(kind=SubjectKind.BOT, subject_id="role-a"), scope=scope),
        ),
        role_instruction="保持自然柔和的人格。",
        automatic_origin={},
        diagnostic_origin=None,
        administrator_test=False,
        interaction={"user_replied_recently": True, "unanswered_proactive_count": 0},
        plan=plan or {"decision": "send", "decision_confidence": 0.85, "angle": "聊一点生活念头", "facts": [], "avoid": []},
        voice_policy=NS(language="zh", extra_prompt=""),
    )


def _proactive_preferences(overrides=None):
    values = dict(CONTACT_DEFAULTS)
    if overrides:
        values.update(overrides)
    return NS(
        values=values,
        observed_at=AT,
        dedup_applies=lambda *_args: False,
    )


class Deliverable2ProactiveRoundGuidanceTests(ContactFixture, unittest.IsolatedAsyncioTestCase):
    """Exact reproduction of Issue #730 Scenario 2: Per-purpose proactive round_guidance control."""

    def test_all_purposes_register_default_guidance_fields_with_bounded_validation(self):
        fields_by_id = {f.field_id: f for f in contact_configuration_fields()}
        for purpose in PROACTIVE_PURPOSES:
            mode_key = f"proactive.contact.{purpose}.guidance_mode"
            prompt_key = f"proactive.contact.{purpose}.guidance_prompt"
            self.assertIn(mode_key, fields_by_id)
            self.assertIn(prompt_key, fields_by_id)
            self.assertEqual(fields_by_id[mode_key].default, "default")
            self.assertEqual(fields_by_id[prompt_key].default, "")
            self.assertEqual(CONTACT_DEFAULTS[f"{purpose}.guidance_mode"], "default")
            self.assertEqual(CONTACT_DEFAULTS[f"{purpose}.guidance_prompt"], "")

        chat_mode_field = fields_by_id["proactive.contact.chat.guidance_mode"]
        chat_prompt_field = fields_by_id["proactive.contact.chat.guidance_prompt"]
        for valid in ("default", "custom", "off"):
            chat_mode_field.validate(valid)
        with self.assertRaises(ConfigurationError):
            chat_mode_field.validate("disabled")
        chat_prompt_field.validate("顺其自然聊一两句就好。")
        with self.assertRaises(ConfigurationError):
            chat_prompt_field.validate("x" * (MAX_PURPOSE_GUIDANCE_CHARS + 1))

    def test_single_stage_chat_guidance_off_custom_and_default_inheritance(self):
        rhythm_snapshot = {
            "delivered_today": 1,
            "max_contacts_24h": 4,
            "last_delivered_purpose": "greeting",
            "recent_purposes_today": ["greeting"],
            "user_replied_since_last_proactive": True,
        }
        dialogue = (
            {"role": "user", "text": "今天下雨好安静", "received_at": "2026-10-16T12:00:00+00:00"},
            {"role": "assistant", "text": "是呀，听着雨声很舒服", "delivered_at": "2026-10-16T12:01:00+00:00"},
        )

        # Default mode includes the current purpose and rhythm guidance.
        default_req = request_for(
            _proactive_job("chat"), (), _proactive_preferences(),
            dialogue=dialogue, rhythm_snapshot=rhythm_snapshot,
        )
        self.assertIn(PURPOSE_INSTRUCTIONS["chat"], default_req.user_instruction)
        self.assertIn(RHYTHM_INSTRUCTION, default_req.user_instruction)

        # 2. Setting chat.guidance_mode="off" removes default purpose and cadence guidance,
        #    while strictly preserving factual blocks & send/skip JSON contract AND leaving greeting/care/reminder on defaults.
        off_prefs = _proactive_preferences({"chat.guidance_mode": "off"})
        off_req = request_for(
            _proactive_job("chat"), (), off_prefs,
            dialogue=dialogue, rhythm_snapshot=rhythm_snapshot,
        )
        self.assertNotIn("主动换个生活侧面、表达方式或留白", off_req.user_instruction)
        self.assertNotIn(PURPOSE_INSTRUCTIONS["chat"], off_req.user_instruction)
        # Factual rhythm summary & safety/JSON contracts stay intact!
        self.assertIn(RHYTHM_FACTS_INSTRUCTION, off_req.user_instruction)
        self.assertIn(CONTACT_EVIDENCE, off_req.user_instruction)
        self.assertIn(CONTACT_FORMAT.strip(), off_req.user_instruction)
        intent_material = next(m for m in off_req.context.materials if m.purpose == "contact_intent")
        intent_data = json.loads(intent_material.payload)
        self.assertEqual(intent_data["rhythm"]["delivered_today"], 1)
        self.assertEqual(intent_data["rhythm"]["max_contacts_24h"], 4)
        self.assertIn("recent_timing", intent_data)
        self.assertEqual(intent_data["purpose"], PROACTIVE_PURPOSES["chat"])
        self.assertTrue(any(m.purpose == "communication_state" for m in off_req.context.materials))

        # Other purposes on the exact same preferences still inherit built-in defaults cleanly.
        for sibling in ("greeting", "care", "reminder"):
            with self.subTest(sibling=sibling):
                sib_req = request_for(
                    _proactive_job(sibling), (), off_prefs,
                    dialogue=dialogue, rhythm_snapshot=rhythm_snapshot,
                )
                self.assertIn(PURPOSE_INSTRUCTIONS[sibling], sib_req.user_instruction)
                self.assertIn(RHYTHM_INSTRUCTION, sib_req.user_instruction)

        # 3. Setting chat.guidance_mode="custom" injects custom guidance without built-in questioning examples.
        custom_text = "只分享此刻的一个安静念头，不追问、不抛提问句。"
        custom_prefs = _proactive_preferences({
            "chat.guidance_mode": "custom",
            "chat.guidance_prompt": custom_text,
        })
        custom_req = request_for(
            _proactive_job("chat"), (), custom_prefs,
            dialogue=dialogue, rhythm_snapshot=rhythm_snapshot,
        )
        self.assertIn(custom_text, custom_req.user_instruction)
        self.assertNotIn(PURPOSE_INSTRUCTIONS["chat"], custom_req.user_instruction)
        self.assertNotIn("主动换个生活侧面、表达方式或留白", custom_req.user_instruction)
        self.assertIn(RHYTHM_FACTS_INSTRUCTION, custom_req.user_instruction)
        self.assertIn(CONTACT_FORMAT.strip(), custom_req.user_instruction)
        self.assertEqual(off_req.instruction, custom_req.instruction)

    def test_two_stage_plan_and_write_honor_per_purpose_guidance_mode(self):
        off_prefs = _proactive_preferences({"chat.guidance_mode": "off"})
        custom_prefs = _proactive_preferences({
            "chat.guidance_mode": "custom",
            "chat.guidance_prompt": "简短说一句生活见闻，避免反问。",
        })
        chat_job = _proactive_job("chat")
        greeting_job = _proactive_job("greeting")

        base_off = request_for(chat_job, (), off_prefs)
        plan_off = plan_request_for(base_off, chat_job, (), preferences=off_prefs)
        write_off = write_request_for(
            base_off, chat_job, (), off_prefs,
            reactions_available=False, voice_available=False, poke_available=False,
            extra_instruction="",
        )
        self.assertNotIn(PURPOSE_INSTRUCTIONS["chat"], plan_off.user_instruction)
        self.assertNotIn(PURPOSE_INSTRUCTIONS["chat"], write_off.user_instruction)
        self.assertIn(CONTACT_EVIDENCE, plan_off.user_instruction)
        self.assertIn(CONTACT_EVIDENCE, write_off.user_instruction)
        self.assertEqual(plan_off.instruction, write_off.instruction)

        base_custom = request_for(chat_job, (), custom_prefs)
        plan_custom = plan_request_for(base_custom, chat_job, (), preferences=custom_prefs)
        write_custom = write_request_for(
            base_custom, chat_job, (), custom_prefs,
            reactions_available=False, voice_available=False, poke_available=False,
            extra_instruction="",
        )
        self.assertIn("简短说一句生活见闻，避免反问。", plan_custom.user_instruction)
        self.assertIn("简短说一句生活见闻，避免反问。", write_custom.user_instruction)
        self.assertNotIn(PURPOSE_INSTRUCTIONS["chat"], plan_custom.user_instruction)

        # Greeting on off_prefs still inherits built-in greeting purpose guidance in both stages.
        base_greeting = request_for(greeting_job, (), off_prefs)
        plan_greeting = plan_request_for(base_greeting, greeting_job, (), preferences=off_prefs)
        write_greeting = write_request_for(
            base_greeting, greeting_job, (), off_prefs,
            reactions_available=False, voice_available=False, poke_available=False,
            extra_instruction="",
        )
        self.assertIn(PURPOSE_INSTRUCTIONS["greeting"], plan_greeting.user_instruction)
        self.assertIn(PURPOSE_INSTRUCTIONS["greeting"], write_greeting.user_instruction)

    async def test_proactive_service_end_to_end_persists_chat_guidance_off(self):
        from types import MappingProxyType
        self.assertEqual(resolve_purpose_guidance(MappingProxyType({"chat.guidance_mode": "off"}), "chat"), ("off", "", False))

        app = await self.enabled()
        self.settings(app, {"chat.guidance_mode": "off"}).unwrap()
        captured = []

        async def reply(envelope):
            captured.append(envelope)
            return answered('{"decision":"send","text":"窗外刚好停雨了，空气闻起来很清爽。"}')

        self.model_behavior = reply
        task = (await self.contact(app, self.opportunity("chat-guidance-off"))).unwrap().task
        await self.delivery_state(app, task.task_id, "delivered")
        self.assertEqual(len(captured), 1)
        self.assertNotIn(PURPOSE_INSTRUCTIONS["chat"], captured[0].original.user_instruction)
        self.assertNotIn("主动换个生活侧面、表达方式或留白", captured[0].original.user_instruction)
        self.assertIn(RHYTHM_FACTS_INSTRUCTION, captured[0].original.user_instruction)
        self.assertIn(CONTACT_FORMAT.strip(), captured[0].original.user_instruction)
        self.assertEqual([m.text for m in self.sent], ["窗外刚好停雨了，空气闻起来很清爽。"])

        # Sibling purpose ("greeting") on the exact same live preferences still gets built-in greeting guidance.
        greeting_opp = self.opportunity("greeting-default-still-on")
        greeting_intent = self.intent(greeting_opp, purpose="greeting", identifier="thought-greeting", summary="晚安问候")
        greeting_task = (await self.contact(app, greeting_opp, (greeting_intent,))).unwrap().task
        await self.delivery_state(app, greeting_task.task_id, "delivered")
        self.assertEqual(len(captured), 2)
        self.assertIn(PURPOSE_INSTRUCTIONS["greeting"], captured[1].original.user_instruction)
        self.assertIn(RHYTHM_INSTRUCTION, captured[1].original.user_instruction)


class Deliverable3PromptPreviewSlotsTests(unittest.TestCase):
    """Verify enriched prompt preview slot annotations, trigger conditions, and jump metadata."""

    def test_every_scene_block_has_valid_slot_trigger_and_jump_metadata(self):
        static_scenes = build_preview()
        self.assertGreaterEqual(len(static_scenes), 9)
        resolved_scenes = build_role_preview(dict(catalog.FIELD_DEFAULTS))
        for scene in resolved_scenes:
            self.assertIn("slot_counts", scene["summary"])
            for block in scene["blocks"]:
                slot = block["injection_slot"]
                self.assertIn(slot, INJECTION_SLOT_LABELS)
                self.assertEqual(block["injection_slot_label"], INJECTION_SLOT_LABELS[slot])
                self.assertIsInstance(block["trigger_condition"], str)
                self.assertTrue(block["trigger_condition"].strip(), f"empty trigger_condition on {scene['key']}:{block['label']}")
                self.assertIsInstance(block["editable"], bool)
                self.assertIsInstance(block["source_field"], str)
                if block["editable"]:
                    self.assertIsInstance(block["jump_target"], dict)
                    self.assertTrue(block["source_field"])

    def test_live_preview_reflects_feeling_only_zero_intensity_life_independence_and_purpose_guidance(self):
        base_values = dict(catalog.FIELD_DEFAULTS)
        # 1. Default preview shows full state and the current chat-purpose guidance.
        default_scenes = {s["key"]: s for s in build_role_preview(base_values)}
        reply_default = {b.get("dynamic_kind") or b.get("key") or b["label"]: b for b in default_scenes["reply"]["blocks"]}
        self.assertEqual(reply_default["reply_role_state"]["injection_slot"], "user_context")
        self.assertEqual(reply_default["reply_role_state"]["injection_slot_label"], "本轮 User 上下文")
        self.assertEqual(reply_default["reply_role_state"]["state"], "default")
        self.assertIn("完整状态注入", reply_default["reply_role_state"]["text"])
        self.assertEqual(reply_default["reply_role_state"]["jump_target"], {
            "kind": "setting", "group": "role.state", "section": "home",
            "field": "reply_state_injection_mode", "label": "role.state.reply_state_injection_mode",
        })
        self.assertTrue(reply_default["reply_life_records"]["active"])

        contact_default = {b.get("dynamic_kind") or b.get("key") or b["label"]: b for b in default_scenes["contact"]["blocks"]}
        self.assertEqual(contact_default["proactive_purpose_guidance"]["injection_slot"], "round_guidance")
        self.assertEqual(contact_default["proactive_purpose_guidance"]["injection_slot_label"], "主动本轮指导")
        self.assertEqual(contact_default["proactive_purpose_guidance"]["text"], PURPOSE_INSTRUCTIONS["chat"])
        self.assertEqual(contact_default["proactive_rhythm_guidance"]["text"], RHYTHM_INSTRUCTION)

        # 2. Switch reply to feeling_only, proactive to feeling_only, chat.guidance_mode to off, life stays enabled.
        live_scenes = {
            s["key"]: s
            for s in build_role_preview(
                base_values,
                state_values={
                    "enabled": True,
                    "reply_state_injection_mode": "feeling_only",
                    "proactive_state_injection_mode": "feeling_only",
                    "humanized_state_intensity": 50,
                },
                life_values={"enabled": True, "diary_enabled": True},
                proactive_values={"chat.guidance_mode": "off"},
                proactive_purpose="chat",
            )
        }
        reply_live = {b.get("dynamic_kind") or b.get("key") or b["label"]: b for b in live_scenes["reply"]["blocks"]}
        self.assertEqual(reply_live["reply_role_state"]["state"], "custom")
        self.assertIn("仅带当前感受", reply_live["reply_role_state"]["trigger_condition"])
        self.assertIn("已自动省略四轴情绪数值", reply_live["reply_role_state"]["text"])
        # Reading & diary records remain active and independently governed!
        self.assertTrue(reply_live["reply_life_records"]["active"])
        self.assertIn("阅读记录", reply_live["reply_life_records"]["text"])

        contact_live = {b.get("dynamic_kind") or b.get("key") or b["label"]: b for b in live_scenes["contact"]["blocks"]}
        self.assertEqual(contact_live["proactive_role_state"]["state"], "custom")
        self.assertIn("仅带当前感受", contact_live["proactive_role_state"]["trigger_condition"])
        self.assertEqual(contact_live["proactive_role_state"]["source_field"], "role.state.proactive_state_injection_mode")
        self.assertFalse(contact_live["proactive_purpose_guidance"]["active"])
        self.assertEqual(contact_live["proactive_purpose_guidance"]["state"], "disabled")
        self.assertEqual(contact_live["proactive_purpose_guidance"]["chars"], 0)
        self.assertEqual(contact_live["proactive_purpose_guidance"]["text"], "")
        self.assertEqual(contact_live["proactive_purpose_guidance"]["jump_target"]["group"], "proactive.contact")
        self.assertEqual(contact_live["proactive_purpose_guidance"]["jump_target"]["field"], "chat.guidance_mode")
        self.assertEqual(contact_live["proactive_rhythm_guidance"]["text"], RHYTHM_FACTS_INSTRUCTION)

        # Active char/token footprint drops when chat guidance is turned off.
        self.assertLess(
            live_scenes["contact"]["summary"]["active_chars"],
            default_scenes["contact"]["summary"]["active_chars"],
        )

        # Sibling purpose ("greeting") option on the same scene still carries built-in default guidance!
        options = {opt["key"]: opt for opt in live_scenes["contact"]["purpose_guidance_options"]}
        self.assertEqual(options["chat"]["mode"], "off")
        self.assertEqual(options["greeting"]["mode"], "default")
        self.assertTrue(options["greeting"]["active"])
        self.assertEqual(options["greeting"]["text"], PURPOSE_INSTRUCTIONS["greeting"])
        self.assertTrue(options["greeting"]["full_rhythm"])

        # 3. Zero intensity automatically previews feeling_only and points jump_target at humanized_state_intensity.
        zero_scenes = {
            s["key"]: s
            for s in build_role_preview(
                base_values,
                state_values={
                    "enabled": True,
                    "reply_state_injection_mode": "full",
                    "humanized_state_intensity": 0,
                },
            )
        }
        zero_reply = {b.get("dynamic_kind") or b.get("key") or b["label"]: b for b in zero_scenes["reply"]["blocks"]}
        self.assertEqual(zero_reply["reply_role_state"]["state"], "custom")
        self.assertIn("状态表达强度 = 0", zero_reply["reply_role_state"]["trigger_condition"])
        self.assertEqual(zero_reply["reply_role_state"]["source_field"], "role.state.humanized_state_intensity")
        self.assertEqual(zero_reply["reply_role_state"]["jump_target"]["field"], "humanized_state_intensity")

        # 4. Custom chat guidance updates text & token count accurately.
        custom_text = "用一句轻声感叹分享此刻，不提问。"
        custom_scenes = {
            s["key"]: s
            for s in build_role_preview(
                base_values,
                proactive_values={"chat.guidance_mode": "custom", "chat.guidance_prompt": custom_text},
                proactive_purpose="chat",
            )
        }
        custom_contact = {b.get("dynamic_kind") or b.get("key") or b["label"]: b for b in custom_scenes["contact"]["blocks"]}
        self.assertEqual(custom_contact["proactive_purpose_guidance"]["state"], "custom")
        self.assertTrue(custom_contact["proactive_purpose_guidance"]["active"])
        self.assertEqual(custom_contact["proactive_purpose_guidance"]["text"], custom_text)
        self.assertEqual(custom_contact["proactive_purpose_guidance"]["estimated_tokens"], estimate_tokens(custom_text))
        self.assertEqual(custom_contact["proactive_purpose_guidance"]["source_field"], "proactive.contact.chat.guidance_prompt")


if __name__ == "__main__":
    unittest.main()
