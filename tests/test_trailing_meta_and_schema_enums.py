"""Tests for trailing <pc_meta> protocol, authoritative gates, and schema enums."""

from __future__ import annotations

import ast
import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest

from tests import astrbot_data_root  # Isolate SDK paths before importing host modules.
from astrbot.core.message.components import Plain
from astrbot.core.message.message_event_result import MessageChain

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA, prepare_core_reply_event
from astrbot_host.core_reply_closing import _apply_recorded_closing_marker, record_assistant_closing
from astrbot_host.core_reply_image_prompt import core_image_tool_contract, resolve_identity_reference_call
from astrbot_host.core_reply_perception import (
    SLIM_TRAILING_META_RULE,
    _COMMON_RULE_ENTRIES,
    _GROUP_STATIC_CONTRACT,
    _PRIVATE_STATIC_CONTRACT,
    inject_core_reply_perception_context,
    inject_core_reply_perception_policy,
)
from astrbot_host.core_reply_presentation import strip_internal_expression_stream
from astrbot_host.core_reply_reaction_delivery import observe_core_reaction_response
from astrbot_host.external_ownership import dispatch_room_hint, registry_for
from astrbot_host.harassment import HarassmentGuard
from companion_v2.agenda.planning_output import parse_output as parse_planning_output
from companion_v2.conversation import private_closing
from companion_v2.conversation.media.output_settings import (
    SUBJECT_MODES,
    resolve_image_subject_intent,
)
from companion_v2.conversation.text_processing import (
    InternalExpressionProtocolFilter,
    extract_boundary_flag,
    has_closing_tag,
    strip_internal_expression_protocol,
)
from companion_v2.conversation.trailing_meta import extract_trailing_meta
from companion_v2.conversation.voice_reply import VoiceReplyPolicy, detected_speech_language
from companion_v2.execution.models import TaskContext, TaskError, digest, encode, stamp
from companion_v2.expression import feedback, style_rotation
from companion_v2.expression.reply_intent import (
    authored_reply_decision,
    extract_reply_intent,
    extract_reply_reaction_meta,
)
from companion_v2.foundation.refs import AudienceRef, RoleOwnerRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.model_gateway.cache_diagnostics import signature_for_payload
from companion_v2.proactive.prompts import (
    PROACTIVE_IMAGE_SUBJECT_MODES,
    contact_output,
    extract_proactive_media_hints,
    is_proactive_visual_scene_worthy,
)
from companion_v2.proactive.service import ProactiveContacts
from companion_v2.proactive.staged_prompts import write_output
from companion_v2.relationships import harassment
from companion_v2.role_work.background_gate import (
    STATE_CLUE_RE,
    evaluate_state_maintain_gate,
    should_run_state_maintain,
)
from companion_v2.role_work.combined_intervention import (
    COMBINED_INTERVENTION_INSTRUCTION,
    parse_combined_intervention_output,
)
from companion_v2.role_work.state.maintenance import PROMPT as STATE_PROMPT, StateMaintenance
from companion_v2.role_work.state.model_wire import (
    OUTING_KINDS,
    ROOM_CATEGORIES,
    extract_location_enums,
    sanitize_location_enums,
)
from companion_v2.role_work.state.service import validate_state
from companion_v2.storage.runtime import StorageRuntime
from tests.multi_host_support import MultiFixture
from tests.test_main_no_reply import ENTRY
from tests.test_management_access import INSTALLATION, NOW, ROLE, SCOPE
from tests.test_role_state import StateFixture, state_data


ROOT = Path(__file__).resolve().parents[1]


def _make_context(user_id: str = "user-meta") -> TaskContext:
    subject = SubjectRef(INSTALLATION, SubjectKind.HUMAN, user_id)
    principal = AuthenticatedHostPrincipal(
        INSTALLATION, "host-a", "onebot", f"native-{user_id}",
        bot_id=SCOPE.bot_id, account_id=SCOPE.account_id,
    )
    resolved = ResolvedIdentity(principal, subject, f"binding-{user_id}", 1, 1)
    return TaskContext(resolved, RoleBinding(SCOPE, ROLE, 1), AudienceRef(SCOPE, (subject,)))


class TrailingMetaParsingAndStreamingTests(unittest.IsolatedAsyncioTestCase):
    def test_extract_full_pc_meta_fields_and_strip_cleanly(self):
        raw = (
            "今晚的风很舒服，我刚在书房泡了杯热茶。"
            "<pc_meta>{"
            '"reaction":{"intent":"温和微笑回应","appropriate":true},'
            '"closing":false,'
            '"boundary":"push",'
            '"boundary_reason":"反复试探隐私 sk-ABCDEF1234567890ABCDEF123456",'
            '"state_delta":{"needs_maintain":true,"mood_shift":"放松舒缓","activity":"书房喝茶"},'
            '"user_feedback":{"target":"style","polarity":"pos"},'
            '"room_hint":{"room":"study","mood":"calm","surprise":"窗外飘来桂花香"}'
            "}</pc_meta>"
        )
        clean, meta = extract_trailing_meta(raw)
        self.assertEqual(clean, "今晚的风很舒服，我刚在书房泡了杯热茶。")
        self.assertTrue(meta.present)
        self.assertEqual(meta.source, "pc_meta")
        self.assertEqual(meta.reaction, {"intent": "温和微笑回应", "appropriate": True})
        self.assertIs(meta.closing, False)
        self.assertEqual(meta.boundary, "push")
        self.assertNotIn("sk-ABCDEF", meta.boundary_reason)
        self.assertEqual(
            meta.state_delta,
            {"needs_maintain": True, "mood_shift": "放松舒缓", "activity": "书房喝茶"},
        )
        self.assertEqual(meta.user_feedback, {"target": "style", "polarity": "pos"})
        self.assertEqual(meta.room_hint, {"room": "study", "mood": "calm", "surprise": "窗外飘来桂花香"})
        self.assertNotIn("pc_meta", strip_internal_expression_protocol(raw))

    def test_malformed_truncated_escaped_and_code_span_safety(self):
        # Malformed JSON -> never raises, never leaks tags or JSON.
        for broken in (
            '好的呀。<pc_meta>{not valid json}</pc_meta>',
            '好的呀。<pc_meta>{"closing": true, "state_delta": {"needs_maintain": ',
            '好的呀。<pc_meta>["not-a-dict"]</pc_meta>',
            '好的呀。<pc_meta/>',
            '好的呀。</pc_meta>',
            '好的呀。<pc_meta',
        ):
            with self.subTest(broken=broken):
                clean, meta = extract_trailing_meta(broken)
                self.assertEqual(clean, "好的呀。")
                self.assertFalse(meta.present)
                self.assertNotIn("pc_meta", clean)
                self.assertEqual(strip_internal_expression_protocol(broken), "好的呀。")

        # HTML-escaped & fullwidth & typo variants parse and strip cleanly.
        escaped = '晚安啦。&lt;pc_meta&gt;{&quot;closing&quot;:true}&lt;/pc_meta&gt;'
        clean_esc, meta_esc = extract_trailing_meta(escaped)
        self.assertEqual(clean_esc, "晚安啦。")
        self.assertIs(meta_esc.closing, True)

        typo = '晚安啦。＜PC-meta＞{"closing":true,}＜/pcc_meta＞'
        clean_typo, meta_typo = extract_trailing_meta(typo)
        self.assertEqual(clean_typo, "晚安啦。")
        self.assertIs(meta_typo.closing, True)

        # Markdown code spans remain verbatim and are NEVER parsed as live protocol.
        code_sample = '协议写法示例：`<pc_meta>{"closing":true}</pc_meta>` 保留展示'
        clean_code, meta_code = extract_trailing_meta(code_sample)
        self.assertEqual(clean_code, code_sample)
        self.assertFalse(meta_code.present)
        self.assertFalse(has_closing_tag(code_sample))

        # Downstream delivery sentinels survive unclosed trailing <pc_meta>.
        sentinel_raw = '好开心<pc_meta>{"closing":false[[PCTTS:abc123]]'
        self.assertEqual(strip_internal_expression_protocol(sentinel_raw), "好开心[[PCTTS:abc123]]")

    def test_pc_meta_falls_back_to_sap_json_repair_on_slightly_malformed_payload(self):
        # Single quotes, unquoted keys, Python bool literals, trailing comma.
        raw = (
            "早点休息哦。"
            "<pc_meta>{'closing': True, state_delta: {'needs_maintain': false, 'mood_shift': '轻松',}}</pc_meta>"
        )
        clean, meta = extract_trailing_meta(raw)
        self.assertEqual(clean, "早点休息哦。")
        self.assertTrue(meta.present)
        self.assertEqual(meta.source, "pc_meta")
        self.assertIs(meta.closing, True)
        self.assertEqual(
            meta.state_delta,
            {"needs_maintain": False, "mood_shift": "轻松", "activity": ""},
        )

        # Missing outer closing brace inside closed <pc_meta>...</pc_meta> also recovers cleanly.
        missing_brace = (
            "挥挥手～"
            '<pc_meta>{"closing": true, "reaction": {"intent": "挥手告别", "appropriate": true}</pc_meta>'
        )
        clean2, meta2 = extract_trailing_meta(missing_brace)
        self.assertEqual(clean2, "挥挥手～")
        self.assertTrue(meta2.present)
        self.assertIs(meta2.closing, True)
        self.assertEqual(meta2.reaction, {"intent": "挥手告别", "appropriate": True})

        # Unrepairable garbage, duplicate keys, or non-finite literals still fail closed without leaking tags.
        clean_dup, meta_dup = extract_trailing_meta('好的。<pc_meta>{closing: true, closing: false}</pc_meta>')
        self.assertEqual(clean_dup, "好的。")
        self.assertFalse(meta_dup.present)

        clean_nan, meta_nan = extract_trailing_meta('收到。<pc_meta>{closing: NaN}</pc_meta>')
        self.assertEqual(clean_nan, "收到。")
        self.assertFalse(meta_nan.present)

    def test_streaming_filter_zero_ttfb_and_split_or_truncated_pc_meta(self):
        flt = InternalExpressionProtocolFilter()
        # Ordinary prose emits immediately on the very first chunk (zero TTFB delay).
        first = flt.feed("第一句马上到达，")
        self.assertEqual(first, "第一句马上到达，")
        second = flt.feed("第二句也立刻发出。")
        self.assertEqual(second, "第二句也立刻发出。")
        # Split <pc_meta> across tiny chunks is completely invisible.
        rest = "".join((
            flt.feed("<pc_"),
            flt.feed("meta>{\"reaction\":{\"intent\":\"挥手\",\"appropriate\":true}"),
            flt.feed(",\"closing\":true}</pc_me"),
            flt.feed("ta>"),
            flt.finish(),
        ))
        self.assertEqual(rest, "")

        # Truncated/unclosed <pc_meta> at stream EOF never leaks, while sentinel survives.
        flt_trunc = InternalExpressionProtocolFilter()
        out = "".join((
            flt_trunc.feed("正文内容。"),
            flt_trunc.feed("<pc_meta>{\"state_delta\":{\"needs_maintain\":false"),
            flt_trunc.finish(),
        ))
        self.assertEqual(out, "正文内容。")

        flt_sentinel = InternalExpressionProtocolFilter()
        out_sentinel = "".join((
            flt_sentinel.feed("正文<pc_meta>{\"x\":1}[[PCTTS:tok1]]"),
            flt_sentinel.finish(),
        ))
        self.assertEqual(out_sentinel, "正文[[PCTTS:tok1]]")

        # Voice markup is available to callers that request it. Ordinary '<' stays visible.
        flt_safe = InternalExpressionProtocolFilter(preserve_voice_tags=True)
        out_safe = "".join((
            flt_safe.feed("<pc_"),
            flt_safe.feed("tts>你好</pc_tts> 且 1 < 2，尾号 <"),
            flt_safe.finish(),
        ))
        self.assertEqual(out_safe, "<pc_tts>你好</pc_tts> 且 1 < 2，尾号 <")

        # Self-closing legacy tags split across chunks are stripped without swallowing following prose.
        flt_legacy = InternalExpressionProtocolFilter()
        out_legacy = "".join((
            flt_legacy.feed("盖好被子。<pc_clos"),
            flt_legacy.feed("ing/>"),
            flt_legacy.feed('<pc_boundary_flag reason="测试"/>'),
            flt_legacy.finish(),
        ))
        self.assertEqual(out_legacy, "盖好被子。")

    async def test_async_strip_internal_expression_stream_strips_split_pc_meta(self):
        async def source():
            for piece in ("早安呀！", "<pc_", 'meta>{"closing":', 'false}</pc_meta>'):
                yield MessageChain([Plain(piece)])

        emitted = []
        async for chunk in strip_internal_expression_stream(source()):
            emitted.append(chunk.get_plain_text() if hasattr(chunk, "get_plain_text") else str(chunk))
        self.assertEqual("".join(emitted), "早安呀！")


class LegacyCompatibilityAndReactionClosingTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="pc58-compat-", ignore_cleanup_errors=True)
        self.addCleanup(self.temporary.cleanup)
        self.runtime = StorageRuntime.open(
            data_root=Path(self.temporary.name) / "data",
            installation_id=INSTALLATION,
        )
        self.addCleanup(self.runtime.close)
        self.context = _make_context("user-compat")

    def test_legacy_tags_remain_100_percent_backward_compatible(self):
        raw_reaction = '哈喽呀！<pc_reaction_expression>{"intent":"开心打招呼"}</pc_reaction_expression>'
        clean, meta = extract_trailing_meta(raw_reaction)
        self.assertEqual(clean, "哈喽呀！")
        self.assertEqual(meta.source, "legacy")
        self.assertEqual(meta.reaction, {"intent": "开心打招呼", "appropriate": None})
        self.assertEqual(extract_reply_intent(raw_reaction), ("哈喽呀！", "开心打招呼"))
        self.assertTrue(authored_reply_decision(raw_reaction))

        raw_closing = "盖好被子，别踢被子啦。<pc_closing/>"
        self.assertTrue(has_closing_tag(raw_closing))
        self.assertTrue(private_closing.role_closed(raw_closing))
        self.assertTrue(record_assistant_closing(self.runtime, self.context, reply_text=raw_closing, at=NOW))

        raw_boundary = '请停止这种试探。<pc_boundary_flag reason="持续越界"/>'
        clean_b, meta_b = extract_trailing_meta(raw_boundary)
        self.assertEqual(clean_b, "请停止这种试探。")
        self.assertEqual(meta_b.boundary, "harassment")
        self.assertEqual(meta_b.boundary_reason, "持续越界")
        clean_legacy, flag = extract_boundary_flag(raw_boundary)
        self.assertEqual((clean_legacy, flag), ("请停止这种试探。", {"reason": "持续越界"}))

    def test_pc_meta_reaction_appropriate_skips_redundant_appropriateness_check(self):
        # Appropriate=True feeds intent directly and marks appropriateness check skipped.
        raw_yes = '哈哈太好玩啦！<pc_meta>{"reaction":{"intent":"开怀大笑","appropriate":true}}</pc_meta>'
        clean, intent, appropriate, decided = extract_reply_reaction_meta(raw_yes)
        self.assertEqual((clean, intent, appropriate, decided), ("哈哈太好玩啦！", "开怀大笑", True, True))

        core_yes = {
            "prepared": {"event_ref": "ev-yes", "native_input": NS(text="讲个段子")},
            "_reaction_reply": {"enabled": True, "attempted": False},
        }
        event_yes = NS(get_extra=lambda key, default=None: core_yes if key == CORE_REPLY_CONTEXT_EXTRA else default)
        resp_yes = NS(role="assistant", is_chunk=False, tools_call_name=(), completion_text=raw_yes,
                      result_chain=MessageChain([Plain(raw_yes)]))
        observe_core_reaction_response(event_yes, resp_yes)
        self.assertEqual(resp_yes.completion_text, "哈哈太好玩啦！")
        self.assertEqual(core_yes["_reaction_reply"]["intent"], "开怀大笑")
        self.assertIs(core_yes["_reaction_reply"]["appropriate"], True)
        self.assertIs(core_yes["_reaction_reply"]["skip_appropriateness_check"], True)
        self.assertIs(core_yes["_reaction_reply"]["review_reply"], False)
        self.assertEqual(core_yes["_reaction_reply"]["reason"], "intent_authored")

        # Appropriate=False declines sticker delivery even if intent text was included.
        raw_no = '别难过，我一直都在。<pc_meta>{"reaction":{"intent":"抱抱","appropriate":false}}</pc_meta>'
        core_no = {
            "prepared": {"event_ref": "ev-no", "native_input": NS(text="我今天很难过")},
            "_reaction_reply": {"enabled": True, "attempted": False},
        }
        event_no = NS(get_extra=lambda key, default=None: core_no if key == CORE_REPLY_CONTEXT_EXTRA else default)
        resp_no = NS(role="assistant", is_chunk=False, tools_call_name=(), completion_text=raw_no,
                     result_chain=MessageChain([Plain(raw_no)]))
        observe_core_reaction_response(event_no, resp_no)
        self.assertEqual(resp_no.completion_text, "别难过，我一直都在。")
        self.assertEqual(core_no["_reaction_reply"]["intent"], "")
        self.assertIs(core_no["_reaction_reply"]["appropriate"], False)
        self.assertIs(core_no["_reaction_reply"]["skip_appropriateness_check"], True)
        self.assertEqual(core_no["_reaction_reply"]["reason"], "model_declined")

    def test_pc_meta_closing_and_boundary_guardrails(self):
        poetic_closing = '盖好被子，做个好梦。<pc_meta>{"closing":true}</pc_meta>'
        self.assertTrue(has_closing_tag(poetic_closing))
        self.assertTrue(private_closing.role_closed(poetic_closing))
        self.assertTrue(record_assistant_closing(self.runtime, self.context, reply_text=poetic_closing, at=NOW))

        # Question guardrail still rejects false closing even with closing=true.
        question_closing = '明天几点起床呀？<pc_meta>{"closing":true}</pc_meta>'
        self.assertFalse(private_closing.role_closed(question_closing))
        self.assertFalse(record_assistant_closing(self.runtime, self.context, reply_text=question_closing, at=NOW))

        # Explicit closing=false declines closing even on a closing-like phrase.
        playful_non_closing = '晚安啦<pc_meta>{"closing":false}</pc_meta>'
        self.assertFalse(has_closing_tag(playful_non_closing))
        self.assertFalse(private_closing.role_closed(playful_non_closing))

        # Boundary level push/harassment feeds HarassmentGuard.record_model_tag.
        harassment.save_settings(self.runtime, {"enabled": True, "model_tag_enabled": True, "dry_run": True})
        guard = HarassmentGuard()
        res_push = guard.record_model_tag(
            self.runtime, scope="private:pc58", user_id="u-push", reason="持续试探", level="push", now=1000.0,
        )
        self.assertTrue(res_push["recorded"])
        audit = harassment.audit(self.runtime)
        self.assertIn("push", audit[-1]["evidence"])


class StateDeltaBackgroundGateTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    def test_state_delta_needs_maintain_false_overrides_state_clue_false_positives(self):
        # Single-character noisy words ("热搜", "冷笑话", "烧烤", "客气", "晴天") no longer fire offline.
        benign_casual_texts = (
            "今天这个话题上热搜了",
            "给你讲个冷笑话吧",
            "今晚一起去吃烧烤",
            "太客气啦不用谢",
            "气象台说明天晴天",
        )
        for text in benign_casual_texts:
            with self.subTest(benign=text):
                self.assertIsNone(STATE_CLUE_RE.search(text))
                fallback = evaluate_state_maintain_gate(text=text, state_delta=None)
                self.assertFalse(fallback.should_run)

        # With zero hardcoded wordlists, third-party clue prose never false-triggers
        # offline, and authoritative state_delta.needs_maintain=False suppresses cleanly.
        third_party_clue_texts = (
            "小说里主角在窗边慢慢喝咖啡",
            "电影里那个小镇一直在下雨",
        )
        for text in third_party_clue_texts:
            with self.subTest(text=text):
                self.assertIsNone(STATE_CLUE_RE.search(text))
                fallback = evaluate_state_maintain_gate(text=text, state_delta=None)
                self.assertFalse(fallback.should_run)

                decision = evaluate_state_maintain_gate(
                    text=text,
                    state_delta={"needs_maintain": False, "mood_shift": "", "activity": ""},
                )
                self.assertFalse(decision.should_run)
                self.assertEqual(decision.reason, "state_delta_false")
                self.assertEqual(decision.source, "trailing_meta")
                self.assertFalse(should_run_state_maintain(
                    text=text, state_delta={"needs_maintain": False},
                ))

        # Authoritative needs_maintain=False also overrides STATE_TRANSITION_RE false hits.
        self.assertFalse(should_run_state_maintain(
            text="小说主角刚起床出门",
            state_delta={"needs_maintain": False},
        ))

        # Authoritative needs_maintain=True fires even without any regex keyword!
        positive = evaluate_state_maintain_gate(
            text="刚才听完一首老歌突然有点怀念",
            state_delta={"needs_maintain": True, "mood_shift": "微暖怀旧", "activity": "听歌发呆"},
        )
        self.assertTrue(positive.should_run)
        self.assertEqual(positive.reason, "state_delta_true")
        self.assertEqual(positive.mood_shift, "微暖怀旧")
        self.assertEqual(positive.activity, "听歌发呆")

    async def test_mark_dialogue_stale_respects_authoritative_state_delta(self):
        _, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True)
        app.state_maintenance.bind(context, "温和人设")
        far_future = (NOW + timedelta(hours=4)).isoformat()
        with self.runtime.transaction() as connection:
            connection.execute("UPDATE role_state_schedules SET next_at = ?", (far_future,))

        # Explicit needs_maintain=False prevents marking stale even on transition wording.
        marked_false = app.state_maintenance.mark_dialogue_stale(
            context,
            text="主角刚吃完出门上热搜了",
            source="dialogue",
            at=NOW,
            state_delta={"needs_maintain": False, "mood_shift": "", "activity": ""},
        )
        self.assertFalse(marked_false)
        self.assertIsNone(app.state_maintenance._read_dialogue_stale(context))

        # Explicit needs_maintain=True marks stale and records mood_shift/activity hints.
        marked_true = app.state_maintenance.mark_dialogue_stale(
            context,
            text="听完歌心情突然轻快起来",
            source="dialogue",
            at=NOW,
            state_delta={"needs_maintain": True, "mood_shift": "轻快开心", "activity": "听音乐"},
        )
        self.assertTrue(marked_true)
        saved = app.state_maintenance._read_dialogue_stale(context)
        self.assertIsNotNone(saved)
        self.assertEqual(saved["state_delta"], {"mood_shift": "轻快开心", "activity": "听音乐"})


class AuthoritativeUserFeedbackTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="pc58-feedback-", ignore_cleanup_errors=True)
        self.addCleanup(self.temporary.cleanup)
        self.runtime = StorageRuntime.open(
            data_root=Path(self.temporary.name) / "data",
            installation_id=INSTALLATION,
        )
        self.addCleanup(self.runtime.close)
        owner = RoleOwnerRef(SCOPE.installation_id, SCOPE.bot_id, ROLE.subject_id)
        self.owner_key, self.scope_key = digest(owner), digest(SCOPE)
        self.signal_id = "expression-run:pc58:signal:0"
        with self.runtime.transaction() as connection:
            connection.execute(
                """INSERT INTO expression_style_runs
                   (run_id, owner_key, scope_key, sample_json, material_hash, summary, state, created_at, decided_at)
                   VALUES ('expression-run:pc58', ?, ?, '{}', 'hash', '测试', 'pending', ?, NULL)""",
                (self.owner_key, self.scope_key, stamp(NOW)),
            )
            connection.execute(
                """INSERT INTO expression_style_signals
                   (signal_id, run_id, owner_key, scope_key, dimension, observation, proposal, confidence,
                    evidence_json, state, created_at, decided_at, decided_by, decision_key, ordinal)
                   VALUES (?, 'expression-run:pc58', ?, ?, 'diction', '俏皮回应', '适度调侃', 0.85,
                           '[]', 'adopted', ?, ?, 'operator', 'adopted', 0)""",
                (self.signal_id, self.owner_key, self.scope_key, stamp(NOW), stamp(NOW)),
            )

    def _deliver(self, batch_id: str, at: datetime):
        feedback.stage_injection(
            self.runtime, batch_id=batch_id, owner_key=self.owner_key,
            scope_key=self.scope_key, signal_ids=(self.signal_id,), at=at - timedelta(seconds=1),
        )
        with self.runtime.transaction() as connection:
            feedback.confirm_delivery(
                connection, batch_id=batch_id, owner_key=self.owner_key,
                scope_key=self.scope_key, delivered_at=at,
                rotation_record=lambda conn, o, s, ids, t: style_rotation.record(
                    self.runtime, owner_key=o, scope_key=s, signal_ids=ids, at=t, connection=conn),
            )

    def test_playful_banter_never_falsely_strikes_style_rules(self):
        # Playful banter "你闭嘴啦哈哈" is never struck either authoritatively or via fallback classify.
        self.assertEqual(feedback.classify("你闭嘴啦哈哈"), "")
        self.assertEqual(feedback.classify("快闭嘴吧笑死我了"), "")
        self.assertEqual(feedback.classify("你闭嘴"), "")
        self.assertEqual(feedback.classify("你闭嘴", affect_interaction_cue="style_negative",
                                           turn_posture="serious"), "negative")
        self.assertEqual(feedback.classify("你闭嘴啦哈哈", affect_interaction_cue="style_negative",
                                           turn_posture="playful"), "")

        self._deliver("banter-1", NOW)
        with self.runtime.transaction() as connection:
            res_auth_none = feedback.consume_feedback(
                connection,
                owner_key=self.owner_key,
                scope_key=self.scope_key,
                channel="private",
                text="你闭嘴啦哈哈",
                received_at=NOW + timedelta(seconds=10),
                authoritative_feedback={"evaluated": True, "user_feedback": None},
            )
        self.assertEqual(res_auth_none, {})
        self.assertEqual(feedback.usage(self.runtime, self.owner_key, self.scope_key), {})

        # Non-style target (sticker) does NOT strike style rules even if text looks negative.
        self._deliver("banter-2", NOW + timedelta(minutes=2))
        with self.runtime.transaction() as connection:
            res_sticker = feedback.consume_feedback(
                connection,
                owner_key=self.owner_key,
                scope_key=self.scope_key,
                channel="private",
                text="你闭嘴",
                received_at=NOW + timedelta(minutes=2, seconds=10),
                authoritative_feedback={"target": "sticker", "polarity": "neg"},
            )
        self.assertEqual(res_sticker, {})
        self.assertEqual(feedback.usage(self.runtime, self.owner_key, self.scope_key), {})

        # Authoritative style pos/neg updates counters cleanly without needing regex keywords.
        self._deliver("style-pos", NOW + timedelta(minutes=4))
        with self.runtime.transaction() as connection:
            res_pos = feedback.apply_authoritative_user_feedback(
                connection,
                owner_key=self.owner_key,
                scope_key=self.scope_key,
                user_feedback={"target": "style", "polarity": "pos"},
                received_at=NOW + timedelta(minutes=4, seconds=10),
            )
        self.assertEqual(res_pos, {"signal": "positive", "updated_rules": 1, "demoted_rules": 0})
        usage = feedback.usage(self.runtime, self.owner_key, self.scope_key)[self.signal_id]
        self.assertEqual((usage["positive_count"], usage["negative_count"]), (1, 0))

    def test_reaction_preferences_authoritative_feedback_updates_affinity_without_banter_false_credit(self):
        from companion_v2.expression.reaction_preferences import ReactionPreferences
        from companion_v2.storage.semantic import SemanticStore

        store_dir = Path(self.temporary.name) / "semantic"
        store_dir.mkdir(parents=True, exist_ok=True)
        store = SemanticStore(store_dir)
        ctx = _make_context("user-sticker-fb")
        owner = "owner-sticker-fb"
        service = NS(
            store=store,
            app=NS(messages=None),
            check=lambda _c: None,
            owner=lambda _c: owner,
        )
        prefs = ReactionPreferences(service)
        actor = prefs.actor(ctx)
        delivered_at = NOW.timestamp()
        with store.db() as db:
            db.execute(
                "INSERT INTO reaction_deliveries (owner,batch,id,actor,delivered_at) VALUES (?,?,?,?,?)",
                (owner, "batch-1", "img-1", actor, delivered_at),
            )
            db.execute(
                "INSERT INTO reaction_deliveries (owner,batch,id,actor,delivered_at) VALUES (?,?,?,?,?)",
                (owner, "batch-2", "img-2", actor, delivered_at + 10),
            )

        # Authoritative None (e.g., "笑死了" in unrelated banter) must NOT falsely credit sticker affinity!
        prefs.prepare_native(
            ctx, "turn-banter", event_id="ev-banter", text="笑死了",
            at=NOW + timedelta(seconds=30),
            authoritative_feedback={"evaluated": True, "user_feedback": None},
        )
        self.assertEqual(prefs.scores(ctx), {})

        # Authoritative sticker negative feedback updates affinity (-1) without disabling auto stickers.
        applied = prefs.apply_authoritative_feedback(
            ctx, event_key="ev-neg",
            user_feedback={"target": "sticker", "polarity": "neg"},
            at=NOW + timedelta(seconds=40),
        )
        self.assertTrue(applied)
        self.assertEqual(prefs.scores(ctx), {"img-2": -1})
        disabled, _ = prefs.state(ctx)
        self.assertFalse(disabled)


class SchemaEnumsAndKvCacheTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    def test_image_tool_schema_requires_subject_mode_and_scene_only_is_authoritative(self):
        for action in ("image.generate", "image.edit"):
            _, params = core_image_tool_contract(action, "", {
                "type": "object",
                "properties": {"prompt": {"type": "string"}},
                "required": ["prompt"],
            })
            self.assertIn("subject_mode", params["properties"])
            self.assertEqual(params["properties"]["subject_mode"]["enum"], list(SUBJECT_MODES))
            self.assertIn("subject_mode", params["required"])

        # Explicit subject_mode="scene_only" overrides missing "no humans" keyword on still-life prompt!
        args_scene = {"prompt": "steaming coffee on a wooden desk", "subject_mode": "scene_only"}
        intent = resolve_image_subject_intent(args_scene, "image.generate")
        self.assertEqual(intent["subject_mode"], "scene_only")
        self.assertFalse(intent["inject_fixed_prompt"])
        self.assertFalse(intent["allow_fallback_references"])

        # resolve_identity_reference_call MUST NOT inject bot identity ref when subject_mode="scene_only".
        session = NS(
            state={"_image_reference_material": {
                "references": [{"id": "base-face", "roles": ["identity"], "usage": {"base_identity": True}}],
            }},
            catalog=lambda: (NS(spec=NS(action="image.edit")),),
        )
        resolved_action, resolved_args = resolve_identity_reference_call(session, "image.generate", args_scene)
        self.assertEqual(resolved_action, "image.generate")
        self.assertNotIn("reference_ids", resolved_args)

        # Fallback regex still works when subject_mode is omitted.
        fallback_scene = resolve_image_subject_intent(
            {"prompt": "mountain sunrise, landscape only, no humans"}, "image.generate",
        )
        self.assertEqual(fallback_scene["subject_mode"], "scene_only")

    def test_proactive_writer_json_media_hints_and_voice_worthiness(self):
        payload = json.dumps({
            "decision": "send",
            "text": "窗边刚泡好的红茶冒着热气呢。",
            "decision_confidence": 0.88,
            "image_prompt": "steaming black tea by sunlit window",
            "visual_scene_worthy": True,
            "image_subject_mode": "scene_only",
            "voice_worthy": False,
        }, ensure_ascii=False)
        body, reaction = contact_output(payload)
        self.assertEqual(body, "窗边刚泡好的红茶冒着热气呢。")
        self.assertIsNone(reaction)
        hints = extract_proactive_media_hints(json.loads(payload))
        self.assertEqual(hints, {
            "visual_worthy": True,
            "visual_scene_worthy": True,
            "image_subject_mode": "scene_only",
            "voice_worthy": False,
        })

        # Two-stage write_output also accepts the optional fields cleanly.
        staged = write_output(json.dumps({
            "text": "窗边晚霞很好看。",
            "visual_scene_worthy": True,
            "image_subject_mode": "character",
            "voice_worthy": True,
        }, ensure_ascii=False), 0.9)
        self.assertEqual(staged["image_subject_mode"], "character")
        self.assertIs(staged["visual_scene_worthy"], True)
        self.assertIs(staged["voice_worthy"], True)

        # Authoritative visual_scene_worthy=False overrides image_prompt without keyword regexes.
        self.assertFalse(is_proactive_visual_scene_worthy("提醒你看窗边晚霞", visual_scene_worthy=False))
        self.assertTrue(is_proactive_visual_scene_worthy("想给你看个小东西", visual_scene_worthy=True))
        self.assertFalse(is_proactive_visual_scene_worthy("窗边晚霞真美", visual_scene_worthy=None))
        self.assertTrue(is_proactive_visual_scene_worthy("窗边晚霞真美", image_prompt="warm sunset light by window"))

        # Validation rejects invalid enum values and truthy/non-empty media hints on skip.
        for bad in (
            {"decision": "send", "text": "正文", "image_subject_mode": "edit_preserve"},
            {"decision": "send", "text": "正文", "visual_scene_worthy": "yes"},
            {"decision": "send", "text": "正文", "voice_worthy": 1},
            {"decision": "skip", "text": "", "visual_scene_worthy": True},
            {"decision": "skip", "text": "", "image_subject_mode": "character"},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    contact_output(json.dumps(bad, ensure_ascii=False))
        self.assertEqual(contact_output(json.dumps(
            {"decision": "skip", "text": "", "visual_scene_worthy": False, "voice_worthy": False},
            ensure_ascii=False)), (None, None))
        self.assertEqual(PROACTIVE_IMAGE_SUBJECT_MODES, ("character", "scene_only"))

        # ProactiveContacts._expression_plans respects authoritative voice_worthy.
        svc = object.__new__(ProactiveContacts)
        svc._voice_available = lambda *_a, **_k: True
        svc._poke_available = lambda *_a, **_k: False
        ctx = _make_context("user-proactive")
        prefs = NS(values={})
        policy = VoiceReplyPolicy(language="zh", position="after_text")
        # voice_worthy=False suppresses voice even if voice_intent=True.
        v_no, _ = svc._expression_plans(
            ctx, prefs, "早安呀", {"voice_intent": True, "voice_worthy": False}, NOW, policy=policy,
        )
        self.assertIsNone(v_no)
        # voice_worthy=True enables voice even without separate voice_intent.
        v_yes, _ = svc._expression_plans(
            ctx, prefs, "早安呀", {"voice_worthy": True}, NOW, policy=policy,
        )
        self.assertIsNotNone(v_yes)
        self.assertEqual(v_yes.speech, "早安呀")

    async def test_state_and_calendar_room_category_and_outing_kind_enums(self):
        # Prompt instructions document both enums.
        self.assertIn("room_category", STATE_PROMPT)
        self.assertIn("outing_kind", STATE_PROMPT)
        self.assertIn("room_category", COMBINED_INTERVENTION_INSTRUCTION)
        self.assertIn("outing_kind", COMBINED_INTERVENTION_INSTRUCTION)

        # validate_state accepts valid enums, drops None, rejects bogus strings.
        valid = validate_state(
            state_data(location="书房窗边", room_category="study", outing_kind="stay_in"),
            NOW,
        )
        self.assertEqual(extract_location_enums(valid), {"room_category": "study", "outing_kind": "stay_in"})

        with self.assertRaises(TaskError) as err:
            validate_state(state_data(room_category="spaceship"), NOW)
        self.assertEqual(err.exception.code, "role_state_contract")

        # Sanitizer normalizes ZH/EN aliases and drops bogus values safely without failing the round.
        raw = state_data(location="街角咖啡馆", room_category="咖啡馆", outing_kind="喝咖啡")
        StateMaintenance._sanitize_status_levels(raw)
        self.assertEqual(raw["room_category"], "cafe")
        self.assertEqual(raw["outing_kind"], "cafe")

        malformed = state_data(room_category="mars", outing_kind=123)
        sanitize_location_enums(malformed)
        self.assertNotIn("room_category", malformed)
        self.assertNotIn("outing_kind", malformed)
        self.assertIn("balcony", ROOM_CATEGORIES)
        self.assertIn("errand", OUTING_KINDS)

        # Projection preserves enums and hides them when location_enabled=False.
        _, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True, location_enabled=True)
        app.role_state.write(
            context,
            data=state_data(location="书房", room_category="study", outing_kind="stay_in"),
            expected_revision=0,
            operation_key="seed-loc-enums",
        )
        projected = app.role_state.read(context)
        self.assertEqual(extract_location_enums(projected), {"room_category": "study", "outing_kind": "stay_in"})
        self.configure(manager, location_enabled=False)
        hidden = app.role_state.read(context)
        self.assertEqual(extract_location_enums(hidden), {"room_category": None, "outing_kind": None})

        # Combined intervention & calendar planning parse optional room_category/outing_kind cleanly.
        cal_job = {
            "mode": "intervention", "slot": "combined:1",
            "at": NOW, "end": NOW + timedelta(hours=8),
            "settings": {"planning_max_items": 6, "planning_timezone": "UTC"},
            "goal_refs": {}, "calendar_refs": {}, "existing": set(), "material": {"calendar": ()},
        }
        state_obj, changes, rejected = parse_combined_intervention_output(
            json.dumps({
                "state": state_data(location="去楼下咖啡馆", room_category="咖啡厅", outing_kind="cafe"),
                "calendar_changes": [{
                    "action": "create", "title": "去咖啡馆看书",
                    "start": (NOW + timedelta(minutes=20)).isoformat(), "minutes": 60,
                    "detail": "带笔记本出门", "room_category": "cafe", "outing_kind": "cafe",
                }],
            }, ensure_ascii=False),
            calendar_job=cal_job,
        )
        self.assertEqual(rejected, ())
        sanitize_location_enums(state_obj)
        self.assertEqual((state_obj["room_category"], state_obj["outing_kind"]), ("cafe", "cafe"))
        self.assertEqual((changes[0]["room_category"], changes[0]["outing_kind"]), ("cafe", "cafe"))

        daily_job = {**cal_job, "mode": "daily"}
        accepted, daily_rej = parse_planning_output(json.dumps({"items": [{
            "title": "阳台浇花", "start": (NOW + timedelta(minutes=15)).isoformat(),
            "minutes": 20, "detail": "给绿植浇水", "room_category": "balcony", "outing_kind": "stay_in",
        }]}, ensure_ascii=False), daily_job)
        self.assertEqual(daily_rej, ())
        self.assertEqual(accepted[0][1]["room_category"], "balcony")
        self.assertEqual(accepted[0][1]["outing_kind"], "stay_in")

    async def test_static_kv_cache_prompt_hoisting_keeps_system_hash_identical_across_turns(self):
        self.assertTrue(any(flag == "trailing_meta" for flag, _ in _COMMON_RULE_ENTRIES))
        self.assertIn(SLIM_TRAILING_META_RULE, _PRIVATE_STATIC_CONTRACT)
        self.assertIn(SLIM_TRAILING_META_RULE, _GROUP_STATIC_CONTRACT)

        app = NS(messages=None)
        private_hashes = []
        for idx in range(1, 4):
            ctx = _make_context(f"kv-user-{idx}")
            prepared = {
                "context": ctx,
                "turn_id": f"kv-turn-{idx}",
                "native_input": NS(text=f"你好 {idx}"),
                "prompt_context_blocks": (
                    {"title": "动态事实", "instruction": "", "materials": [{"kind": "fact", "content": f"内容-{idx}"}]},
                ),
            }
            state = {"prepared": prepared}
            event = NS(get_extra=lambda key, s=state: s if key == CORE_REPLY_CONTEXT_EXTRA else None)
            req = NS(
                prompt=f"你好 {idx}",
                system_prompt="固定角色人设。",
                extra_user_content_parts=[],
                contexts=[],
            )
            inject_core_reply_perception_policy(event, req)
            await inject_core_reply_perception_context(event, req, application=app)
            self.assertIn(SLIM_TRAILING_META_RULE, req.system_prompt)
            sig = signature_for_payload(
                "test-model",
                [{"role": "system", "content": req.system_prompt}, {"role": "user", "content": req.prompt}],
                [],
            )
            private_hashes.append(sig.system_hash)

        self.assertEqual(len(set(private_hashes)), 1, "system_hash must remain byte-identical across turns")

    def test_companion_v2_modules_remain_100_percent_pure_without_host_imports(self):
        pure_files = (
            ROOT / "companion_v2" / "conversation" / "trailing_meta.py",
            ROOT / "companion_v2" / "role_work" / "background_gate.py",
            ROOT / "companion_v2" / "role_work" / "state" / "model_wire.py",
        )
        for path in pure_files:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(
                            alias.name.startswith(("astrbot", "astrbot_host")),
                            f"{path.name} imported forbidden host module {alias.name}",
                        )
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(
                        node.module.startswith(("astrbot", "astrbot_host")),
                        f"{path.name} imported forbidden host module {node.module}",
                    )


class OnLlmResponseTrailingMetaIntegrationTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = await self.start_host()
        self.plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        self.plugin.staging = self.controller
        self.observer = self.controller.session.core_reply_observations

    async def test_on_llm_response_routes_pc_meta_and_forwards_room_hint_cleanly(self):
        harassment.save_settings(self.app.runtime, {"enabled": True, "model_tag_enabled": True, "dry_run": True})
        received_hints = []
        reg = registry_for(self.app.runtime.installation_id)
        listener_token = reg.register_world_hint_listener(
            "map_companion.test",
            lambda payload: received_hints.append(payload),
        )
        self.addCleanup(reg.unregister_world_hint_listener, listener_token)

        event = self.event(identifier="pc58-e2e-turn", text="晚安呀")
        prepared = (await self.controller.prepare_core_reply(event)).unwrap()
        prepared["voice_reply_policy"] = VoiceReplyPolicy(generation_mode="model_tag", language="zh")
        core_state = {
            "prepared": prepared,
            "_reaction_reply": {"enabled": True, "attempted": False},
        }
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, core_state)

        raw = (
            '<pc_tts lang="ja">大丈夫</pc_tts> 盖好被子啦。'
            '<pc_meta>{"reaction":{"intent":"温柔道晚安","appropriate":true},'
            '"closing":true,"boundary":"push","boundary_reason":"轻度越界",'
            '"state_delta":{"needs_maintain":false,"mood_shift":"","activity":""},'
            '"room_hint":{"room":"bedroom","mood":"cozy","surprise":""}}</pc_meta>'
        )
        resp = NS(
            role="assistant", is_chunk=False, tools_call_name=(),
            completion_text=raw, result_chain=MessageChain([Plain(raw)]),
        )
        await self.plugin.observe_companion_model_session(event, resp)
        while self.observer._pending:
            await asyncio.gather(*tuple(self.observer._pending), return_exceptions=False)

        # Raw <pc_meta> never leaks into completion_text, result_chain, or voice visible text.
        self.assertNotIn("pc_meta", resp.completion_text)
        self.assertTrue(all("pc_meta" not in getattr(p, "text", "") for p in resp.result_chain.chain))
        self.assertEqual(detected_speech_language(core_state["_voice_authored"]["spans"][0][1]), "ja")

        # Reaction intent & explicit appropriateness consumed directly.
        self.assertEqual(core_state["_reaction_reply"]["intent"], "温柔道晚安")
        self.assertIs(core_state["_reaction_reply"]["appropriate"], True)
        self.assertIs(core_state["_reaction_reply"]["skip_appropriateness_check"], True)

        # Closing recorded cleanly.
        marked = _apply_recorded_closing_marker(
            self.app, prepared["context"],
            [{"speaker": "assistant", "text": "大丈夫 盖好被子啦。"}],
        )
        self.assertTrue(marked[-1].get("closing_tag"))

        # Boundary recorded cleanly.
        self.assertEqual(len(harassment.audit(self.app.runtime)), 1)

        # room_hint stored on prepared and forwarded to registered external world provider!
        self.assertEqual(prepared["room_hint"], {"room": "bedroom", "mood": "cozy", "surprise": ""})
        self.assertEqual(len(received_hints), 1)
        self.assertEqual(received_hints[0]["room_hint"]["room"], "bedroom")
        self.assertEqual(received_hints[0]["schema"], "companion.room-hint.v1")

        # Direct dispatch_room_hint also notifies active state-owner plugins safely.
        plugin_hints = []
        owner_token = reg.register(
            "state",
            "map_companion.owner",
            plugin=NS(on_companion_room_hint=lambda payload: plugin_hints.append(payload)),
        )
        self.addCleanup(reg.unregister, owner_token)
        count = dispatch_room_hint(
            self.app.runtime.installation_id, prepared["context"],
            {"room": "balcony", "mood": "breezy", "surprise": ""},
        )
        self.assertEqual(count, 2)
        self.assertEqual(plugin_hints[0]["room_hint"]["room"], "balcony")

    async def _drain_observer(self):
        while self.observer._pending:
            await asyncio.gather(*tuple(self.observer._pending), return_exceptions=False)
        maint = getattr(getattr(self.controller, "session", None), "core_reply_maintenance", None)
        while maint is not None and getattr(maint, "_pending", None):
            await asyncio.gather(*tuple(maint._pending), return_exceptions=False)

    async def test_intake_never_prematurely_strikes_or_deletes_pending_style_feedback_before_pc_meta(self):
        from companion_v2.conversation.messages import InboundConversationEvent
        from companion_v2.foundation.refs import SourceRef, VersionRef
        from companion_v2.sources.models import SourceRecord

        event0 = self.event(identifier="pc58-intake-seed", text="你好呀")
        prepared0 = (await self.controller.prepare_core_reply(event0)).unwrap()
        await self._drain_observer()
        context = prepared0["context"]
        owner_key = digest(self.app.expression_samples.role_owner(context))
        scope_key = digest(context.scope)
        signal_id = "expression-run:pc58-intake:signal:0"
        with self.app.runtime.transaction() as connection:
            connection.execute(
                """INSERT INTO expression_style_runs
                   (run_id, owner_key, scope_key, sample_json, material_hash, summary, state, created_at, decided_at)
                   VALUES ('expression-run:pc58-intake', ?, ?, '{}', 'h', '测试', 'pending', ?, NULL)""",
                (owner_key, scope_key, stamp(self.clock.now())),
            )
            connection.execute(
                """INSERT INTO expression_style_signals
                   (signal_id, run_id, owner_key, scope_key, dimension, observation, proposal, confidence,
                    evidence_json, state, created_at, decided_at, decided_by, decision_key, ordinal)
                   VALUES (?, 'expression-run:pc58-intake', ?, ?, 'diction', '俏皮接话', '轻松调侃', 0.85,
                           '[]', 'adopted', ?, ?, 'operator', 'adopted', 0)""",
                (signal_id, owner_key, scope_key, stamp(self.clock.now()), stamp(self.clock.now())),
            )

        def _seed_pending(batch_id: str):
            at = self.clock.now()
            feedback.stage_injection(
                self.app.runtime, batch_id=batch_id, owner_key=owner_key,
                scope_key=scope_key, signal_ids=(signal_id,), at=at - timedelta(seconds=1),
            )
            with self.app.runtime.transaction() as connection:
                self.app.messages.expression_style_context.confirm_delivery(
                    connection, batch_id=batch_id, context=context, delivered_at=at,
                )

        # 1. Core-reply intake on "你闭嘴啦哈哈" and even direct "你闭嘴" MUST NOT strike or delete pending before Main LLM!
        _seed_pending("pc58-delivered-1")
        pend_key = feedback.pending_key(owner_key, scope_key)
        self.clock.advance(timedelta(seconds=5))
        banter_ev = self.event(identifier="pc58-banter-turn", text="你闭嘴啦哈哈")
        banter_prep = (await self.controller.prepare_core_reply(banter_ev)).unwrap()
        await self._drain_observer()
        self.assertIsNotNone(
            self.app.runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (pend_key,)),
            "pending feedback window must survive intake until Main LLM emits <pc_meta>",
        )
        self.assertEqual(feedback.usage(self.app.runtime, owner_key, scope_key), {})

        # Main LLM emits <pc_meta> with no user_feedback -> STILL zero strikes!
        banter_ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": banter_prep})
        banter_raw = '好嘛好嘛～<pc_meta>{"state_delta":{"needs_maintain":false}}</pc_meta>'
        banter_resp = NS(
            role="assistant", is_chunk=False, tools_call_name=(),
            completion_text=banter_raw, result_chain=MessageChain([Plain(banter_raw)]),
        )
        await self.plugin.observe_companion_model_session(banter_ev, banter_resp)
        await self._drain_observer()
        self.assertEqual(feedback.usage(self.app.runtime, owner_key, scope_key), {})

        # 2. Because pending survived intake, Main LLM authoritative positive user_feedback succeeds on non-regex text!
        self.clock.advance(timedelta(seconds=5))
        _seed_pending("pc58-delivered-2")
        self.clock.advance(timedelta(seconds=5))
        pos_ev = self.event(identifier="pc58-pos-turn", text="这个氛围我很喜欢")
        pos_prep = (await self.controller.prepare_core_reply(pos_ev)).unwrap()
        await self._drain_observer()
        self.assertIsNotNone(
            self.app.runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (pend_key,)),
        )
        pos_ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": pos_prep})
        pos_raw = '谢谢夸奖呀。<pc_meta>{"user_feedback":{"target":"style","polarity":"pos"}}</pc_meta>'
        pos_resp = NS(
            role="assistant", is_chunk=False, tools_call_name=(),
            completion_text=pos_raw, result_chain=MessageChain([Plain(pos_raw)]),
        )
        await self.plugin.observe_companion_model_session(pos_ev, pos_resp)
        await self._drain_observer()
        self.assertEqual(feedback.usage(self.app.runtime, owner_key, scope_key)[signal_id]["positive_count"], 1)

        # 3. ConversationMessages.accept() also defers intake regex when trailing_meta_active is True.
        self.clock.advance(timedelta(seconds=5))
        _seed_pending("pc58-delivered-3")
        self.clock.advance(timedelta(seconds=5))
        src_ref = SourceRef("msg-accept-banter", "conversation.input", context.scope, VersionRef("msg-accept-banter", 1), self.clock.now())
        src_rec = SourceRecord(src_ref, context.audience, digest("你闭嘴"), "你闭嘴")
        self.app.messages.sources.publish(src_rec, observed_at=self.clock.now()).unwrap()
        inbound = InboundConversationEvent(
            event_id="ev-accept-banter", scope=context.scope, principal=context.actor.principal,
            source=src_ref, capability="text", input_hash=src_rec.content_hash, received_at=self.clock.now(),
        )
        self.app.messages.accept(context, inbound, role_instruction="温和人设").unwrap()
        self.assertIsNotNone(
            self.app.runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (pend_key,)),
        )
        self.assertEqual(feedback.usage(self.app.runtime, owner_key, scope_key)[signal_id]["negative_count"], 0)

        # 4. Free text alone cannot penalize an adopted rule, even after the turn finishes.
        self.clock.advance(timedelta(seconds=5))
        _seed_pending("pc58-delivered-4")
        self.clock.advance(timedelta(seconds=5))
        fb_ev = self.event(identifier="pc58-fallback-turn", text="这个语气怪怪的，别这样说")
        fb_prep = (await self.controller.prepare_core_reply(fb_ev)).unwrap()
        await self._drain_observer()
        # Still 0 at intake!
        self.assertEqual(feedback.usage(self.app.runtime, owner_key, scope_key)[signal_id]["negative_count"], 0)
        fb_ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": fb_prep})
        fb_resp = NS(
            role="assistant", is_chunk=False, tools_call_name=(),
            completion_text="好的，我换回正常语气。",
            result_chain=MessageChain([Plain("好的，我换回正常语气。")]),
        )
        await self.plugin.observe_companion_model_session(fb_ev, fb_resp)
        await self._drain_observer()
        self.assertEqual(feedback.usage(self.app.runtime, owner_key, scope_key)[signal_id]["negative_count"], 0)

        self.clock.advance(timedelta(seconds=5))
        _seed_pending("pc58-delivered-5")
        self.clock.advance(timedelta(seconds=5))
        neg_ev = self.event(identifier="pc58-neg-turn", text="这个语气怪怪的，别这样说")
        neg_prep = (await self.controller.prepare_core_reply(neg_ev)).unwrap()
        await self._drain_observer()
        neg_ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": neg_prep})
        neg_raw = '好，我换个说法。<pc_meta>{"user_feedback":{"target":"style","polarity":"neg"}}</pc_meta>'
        neg_resp = NS(role="assistant", is_chunk=False, tools_call_name=(),
                      completion_text=neg_raw, result_chain=MessageChain([Plain(neg_raw)]))
        await self.plugin.observe_companion_model_session(neg_ev, neg_resp)
        await self._drain_observer()
        self.assertEqual(feedback.usage(self.app.runtime, owner_key, scope_key)[signal_id]["negative_count"], 1)

    async def test_intake_never_prematurely_strikes_or_disables_reaction_preferences_before_pc_meta(self):
        from astrbot_host.core_reply_reaction_delivery import prepare_reaction_turn
        from companion_v2.expression.reaction_preferences import ReactionPreferences
        from companion_v2.storage.semantic import SemanticStore

        temp_dir = tempfile.TemporaryDirectory(prefix="pc58-react-defer-", ignore_cleanup_errors=True)
        self.addCleanup(temp_dir.cleanup)
        store_dir = Path(temp_dir.name) / "semantic"
        store_dir.mkdir(parents=True, exist_ok=True)
        store = SemanticStore(store_dir)
        self.addCleanup(lambda: getattr(store, "close", lambda: None)())
        ev0 = self.event(identifier="pc58-react-seed", text="你好")
        prep0 = (await self.controller.prepare_core_reply(ev0)).unwrap()
        await self._drain_observer()
        ctx = prep0["context"]
        owner = "owner-pc58-react"
        service = NS(
            store=store,
            app=self.app,
            check=lambda _c: None,
            owner=lambda _c: owner,
            reaction_available=lambda _c, _t: True,
        )
        prefs = ReactionPreferences(service)
        service.reaction_preferences = prefs
        prev_semantics = getattr(self.app, "semantics", None)
        self.app.semantics = service
        def _cleanup_semantics():
            self.app.semantics = prev_semantics
            service.app = None
        self.addCleanup(_cleanup_semantics)
        actor = prefs.actor(ctx)
        with store.db() as db:
            db.execute(
                "INSERT INTO reaction_deliveries (owner,batch,id,actor,delivered_at) VALUES (?,?,?,?,?)",
                (owner, "b-1", "sticker-1", actor, self.clock.now().timestamp()),
            )

        # Explicit request via TurnIntentBundle works at intake without regex heuristics!
        from companion_v2.decision.turn_intent_bundle import parse_turn_intent_bundle

        self.clock.advance(timedelta(seconds=5))
        req_input = NS(event_id="ev-req", text="给我发表情包", at=self.clock.now())
        prepare_reaction_turn(
            service,
            ctx,
            req_input,
            "turn-req",
            turn_intent_bundle=parse_turn_intent_bundle({"sticker_pref_signal": "explicit_request"}),
        )
        self.assertEqual(prefs.state(ctx, "turn-req"), (False, True))

        # Intake on playful banter "别发表情包啦哈哈" without authoritative bundle must NOT strike or flip auto_disabled!
        self.clock.advance(timedelta(seconds=5))
        ev_banter = self.event(identifier="pc58-react-banter", text="别发表情包啦哈哈")
        prep_banter = (await self.controller.prepare_core_reply(ev_banter)).unwrap()
        await self._drain_observer()
        prepare_reaction_turn(service, ctx, prep_banter["native_input"], prep_banter["turn_id"])
        self.assertEqual(prefs.scores(ctx), {})
        self.assertEqual(prefs.state(ctx)[0], False)

        # Post-LLM with <pc_meta> (no user_feedback) keeps scores clean and auto_disabled False!
        ev_banter.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prep_banter})
        resp_banter = NS(
            role="assistant", is_chunk=False, tools_call_name=(),
            completion_text='哈哈逗你呢！<pc_meta>{"state_delta":{"needs_maintain":false}}</pc_meta>',
            result_chain=MessageChain([Plain('哈哈逗你呢！<pc_meta>{"state_delta":{"needs_maintain":false}}</pc_meta>')]),
        )
        await self.plugin.observe_companion_model_session(ev_banter, resp_banter)
        await self._drain_observer()
        self.assertEqual(prefs.scores(ctx), {})
        self.assertEqual(prefs.state(ctx)[0], False)

        # Zero-wordlist: Post-LLM WITHOUT <pc_meta> strictly Fails Open (zero regex fallback!).
        self.clock.advance(timedelta(seconds=5))
        ev_no_meta = self.event(identifier="pc58-react-nometa", text="刚才那张表情包不合适")
        prep_no_meta = (await self.controller.prepare_core_reply(ev_no_meta)).unwrap()
        await self._drain_observer()
        prepare_reaction_turn(service, ctx, prep_no_meta["native_input"], prep_no_meta["turn_id"])
        ev_no_meta.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prep_no_meta})
        resp_no_meta = NS(
            role="assistant", is_chunk=False, tools_call_name=(),
            completion_text="抱歉，下次我会选更贴切的。",
            result_chain=MessageChain([Plain("抱歉，下次我会选更贴切的。")]),
        )
        await self.plugin.observe_companion_model_session(ev_no_meta, resp_no_meta)
        await self._drain_observer()
        self.assertEqual(prefs.scores(ctx), {})

        # Authoritative <pc_meta>.user_feedback records negative affinity cleanly!
        self.clock.advance(timedelta(seconds=5))
        ev_neg = self.event(identifier="pc58-react-neg", text="刚才那张表情包不合适")
        prep_neg = (await self.controller.prepare_core_reply(ev_neg)).unwrap()
        await self._drain_observer()
        prepare_reaction_turn(service, ctx, prep_neg["native_input"], prep_neg["turn_id"])
        self.assertEqual(prefs.scores(ctx), {})
        ev_neg.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prep_neg})
        resp_neg = NS(
            role="assistant", is_chunk=False, tools_call_name=(),
            completion_text='抱歉，下次我会选更贴切的。<pc_meta>{"user_feedback":{"target":"sticker","polarity":"neg"}}</pc_meta>',
            result_chain=MessageChain([Plain('抱歉，下次我会选更贴切的。<pc_meta>{"user_feedback":{"target":"sticker","polarity":"neg"}}</pc_meta>')]),
        )
        await self.plugin.observe_companion_model_session(ev_neg, resp_neg)
        await self._drain_observer()
        self.assertEqual(prefs.scores(ctx), {"sticker-1": -1})

    async def test_intake_never_marks_dialogue_stale_before_pc_meta_state_delta_false(self):
        from companion_v2.role_work.state.configuration import GROUP as STATE_GROUP
        from companion_v2.role_work.state.ownership import role_schedule_key

        ev_init = self.event(identifier="pc58-stale-init", text="你好")
        prep_init = (await self.controller.prepare_core_reply(ev_init)).unwrap()
        await self._drain_observer()
        ctx = prep_init["context"]
        # Enable role_state, seed an initial role_state record, and let prepare_core_reply
        # bind the exact enabled settings_json before pushing next_at far into the future.
        from companion_v2.configuration.models import ConfigLayer, ConfigTarget
        from companion_v2.role_work.state.configuration import configuration_fields as state_config_fields
        from companion_v2.role_work.state.configuration import StateConfigurationOwner
        StateConfigurationOwner(self.app.runtime).write(
            ConfigTarget(ctx.scope.installation_id, ConfigLayer.ROLE, ctx.role_binding.role, bot_id=ctx.scope.bot_id),
            state_config_fields(),
            changes={STATE_GROUP + ".enabled": True},
            reset=(),
            expected_revision=0,
            observed_at=self.clock.now(),
        )
        from companion_v2.identity_policy.models import AuthorizationTier
        self.app.tasks.identity.issue_grant(
            grant_id="grant-pc58-state-maintain",
            subject=ctx.actor.subject,
            scope=ctx.scope,
            capability="role.state.maintain",
            tier=AuthorizationTier.STANDARD,
            valid_from=self.clock.now() - timedelta(minutes=5),
            expires_at=None,
            expected_revision=self.app.tasks.identity.revision,
        )
        self.app.role_state.write(
            ctx,
            data=state_data(location="书房", energy=80),
            expected_revision=0,
            operation_key="seed-pc58-stale",
        )
        self.clock.advance(timedelta(seconds=5))
        ev_bind = self.event(identifier="pc58-stale-bind", text="嗯嗯")
        (await self.controller.prepare_core_reply(ev_bind)).unwrap()
        await self._drain_observer()
        far_future = stamp(self.clock.now() + timedelta(hours=4))
        schedule_key = role_schedule_key(ctx)
        with self.app.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE context_key = ?",
                (far_future, schedule_key),
            )
            connection.execute("DELETE FROM runtime_metadata WHERE key LIKE 'role.state.dialogue-stale.v1:%'")

        # 1. User message hits BOTH "热搜" (STATE_CLUE_RE) and "刚起床出门" (STATE_TRANSITION_RE).
        self.clock.advance(timedelta(seconds=10))
        ev_hot = self.event(identifier="pc58-stale-hot", text="今天这个热搜太离谱了，小说主角刚起床出门就穿越")
        prep_hot = (await self.controller.prepare_core_reply(ev_hot)).unwrap()
        await self._drain_observer()
        # Intake MUST NOT have marked dialogue stale or pulled next_at earlier!
        self.assertIsNone(self.app.state_maintenance._read_dialogue_stale(ctx))
        row_after_intake = self.app.runtime.read_one(
            "SELECT next_at FROM role_state_schedules WHERE context_key = ?", (schedule_key,),
        )
        self.assertEqual(row_after_intake["next_at"], far_future)

        # Main LLM emits authoritative state_delta.needs_maintain=False -> STILL not stale after send_returned!
        ev_hot.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prep_hot})
        raw_hot = '哈哈这个热搜我也刷到了！<pc_meta>{"state_delta":{"needs_maintain":false}}</pc_meta>'
        resp_hot = NS(
            role="assistant", is_chunk=False, tools_call_name=(),
            completion_text=raw_hot, result_chain=MessageChain([Plain(raw_hot)]),
        )
        await self.plugin.observe_companion_model_session(ev_hot, resp_hot)
        await self.observer.output(prep_hot, "哈哈这个热搜我也刷到了！", state="send_returned")
        await self.observer.phase(prep_hot, "completed")
        await self._drain_observer()
        self.assertIsNone(self.app.state_maintenance._read_dialogue_stale(ctx))
        row_after_send = self.app.runtime.read_one(
            "SELECT next_at FROM role_state_schedules WHERE context_key = ?", (schedule_key,),
        )
        self.assertEqual(row_after_send["next_at"], far_future)

        # 2. Without state_delta (legacy reply without <pc_meta>), post-LLM send_returned
        # marks stale once DIALOGUE_STALE_FALLBACK_MINUTES elapses (zero-wordlist fallback),
        # while intake still never marks stale prematurely.
        self.clock.advance(timedelta(minutes=16))
        ev_real = self.event(identifier="pc58-stale-fallback", text="我刚吃完早饭回来")
        prep_real = (await self.controller.prepare_core_reply(ev_real)).unwrap()
        await self._drain_observer()
        self.assertIsNone(self.app.state_maintenance._read_dialogue_stale(ctx))
        await self.observer.output(prep_real, "慢点吃呀", state="send_returned")
        await self.observer.phase(prep_real, "completed")
        await self._drain_observer()
        self.assertIsNotNone(self.app.state_maintenance._read_dialogue_stale(ctx))


if __name__ == "__main__":
    unittest.main()
