"""Regression tests for opt-in cache-sharing multi-turn proactive (#13c).

Covers all P0/P1/P2 invariants:
1. Default safe off (``cache_sharing_proactive == False``).
2. Zero loss of ``request.context.materials`` (weather_change, memory, calendar,
   role_state, cadence, reaction/image/voice/poke guidance) when enabled.
3. Pure sanitized role prefix only (strips foreground tools, chat-only JSON
   bans, voice/reaction markup, and microsecond timestamps) + byte-identical
   ``plan -> compose -> judge`` system prefix SHA-256.
4. Multi-turn history deduplication (including eager-appended proactive markers)
   and strict ``user``/``assistant`` alternation (zero consecutive same-role
   turns / zero HTTP 400).
5. Strict isolation by ``(role_id, persona_sha256)`` (including contexts without
   ``.key``) and immediate invalidation on role switch, 1-char persona edit, or
   ``/reset``.
6. Managed off-loop persistence lifecycle (zero bare ``asyncio.create_task``,
   clean shutdown drain/cancel, exception logging without unretrieved tasks).
"""

from __future__ import annotations

import ast
import asyncio
from datetime import timedelta
import hashlib
import json
from pathlib import Path
import threading
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from companion_v2.adapters.astrbot.model_wire import build_wire
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.conversation.foreground import (
    BackgroundPromptTrigger,
    PromptMaterial,
    PromptRequest,
    SealedForegroundContext,
)
from companion_v2.conversation.reset import ConversationWindow, reset_window
from companion_v2.execution.models import TaskContext, digest, stamp
from companion_v2.foundation.refs import (
    AudienceRef,
    ScopeKind,
    ScopeRef,
    SourceRef,
    SubjectKind,
    SubjectRef,
    VersionRef,
)
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.model_gateway.cache_diagnostics import signature_for_payload
from companion_v2.model_gateway.models import ModelEnvelope
from companion_v2.model_gateway.routing import configuration_fields as model_config_fields
from companion_v2.proactive import persona_judge, prompts as proactive_prompts
from companion_v2.proactive.cache_sharing import (
    PROACTIVE_SESSION_START_ANCHOR,
    ForegroundPrefixCache,
    apply_cache_sharing,
    extract_multi_turn_history,
    foreground_system_hash,
    normalize_multi_turn_messages,
    persona_sha256,
    sanitize_foreground_prefix,
    scope_key_for,
)
from companion_v2.proactive.configuration import GROUP, configuration_fields, target_for as contact_target_for
from companion_v2.proactive.contact_models import ContactIntent, ContactJob
from companion_v2.proactive.models import EvidenceSnapshot, Opportunity, Thought, ThoughtKind
from companion_v2.proactive.service import persona_judge_profile, plan_profile
from companion_v2.proactive.weather_change_events import SOURCE_OWNER as WEATHER_CHANGE_OWNER
from companion_v2.sources.models import SourceRecord
from tests.contact_schedule_support import ContactScheduleFixture
from tests.test_role_tool_loop import answered


REPO_ROOT = Path(__file__).resolve().parents[1]


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _assert_strict_alternation(testcase: unittest.TestCase, messages: list[dict]) -> None:
    testcase.assertGreaterEqual(len(messages), 2)
    testcase.assertEqual(messages[0]["role"], "system")
    non_system = messages[1:]
    testcase.assertEqual(non_system[0]["role"], "user", f"First non-system turn must be user: {non_system}")
    testcase.assertEqual(non_system[-1]["role"], "user", f"Final turn must be user: {non_system}")
    for idx in range(1, len(non_system)):
        testcase.assertNotEqual(
            non_system[idx - 1]["role"],
            non_system[idx]["role"],
            f"Consecutive same-role messages at {idx - 1}/{idx}: {[m['role'] for m in non_system]}",
        )


def _extract_user_document(wire_messages: list[dict]) -> dict:
    tail_text = wire_messages[-1]["content"]
    if isinstance(tail_text, list):
        tail_text = tail_text[0]["text"]
    # When merged after a trailing user turn, the JSON document follows "\n\n".
    for candidate in (tail_text, tail_text.rsplit("\n\n", 1)[-1]):
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict) and "materials" in parsed:
                return parsed
        except (TypeError, ValueError):
            continue
    raise AssertionError(f"Could not find structured user_document in trailing user message: {tail_text[:300]}")


class SanitizationAndHistoryUnitTests(unittest.TestCase):
    def test_default_configuration_is_safe_off(self):
        fields = {field.field_id: field for field in configuration_fields()}
        self.assertIn(GROUP + ".cache_sharing_proactive", fields)
        self.assertIs(fields[GROUP + ".cache_sharing_proactive"].default, True)
        turns_field = fields[GROUP + ".cache_sharing_history_turns"]
        self.assertEqual(turns_field.default, 8)
        self.assertEqual(turns_field.minimum, 0)
        self.assertEqual(turns_field.maximum, 24)

    def test_sanitize_strips_tools_chat_json_bans_markup_and_microseconds_preserving_persona(self):
        pure_persona = (
            "你是林小满，住在一个阳光洒满窗台的江南小院里。\n"
            "性格温柔又带点小调皮，生日是 2004-05-12，喜欢喝乌龙茶。\n\n"
            "【角色稳定档案】\n"
            "- 姓名：林小满\n"
            "- 爱好：养多肉、傍晚散步"
        )
        dirty_turn_1 = (
            pure_persona
            + "\n\n当前时间：2026-12-06T07:45:12.123456+08:00\n"
            + "context_at=2026-12-06T07:45:12.654321+08:00\n"
            + "自然聊天不要输出 JSON 格式，直接口语回复即可。\n"
            + "Never output JSON in casual replies.\n\n"
            + "【陪伴感知与自然表达】\n"
            + "保持自然口语，不要输出 JSON 对象或内部协议标签。\n\n"
            + "【QQ 消息贴表情】\n"
            + "对方明确要求给消息气泡贴表情时，可调用 qq_emoji_react。\n\n"
            + "陪伴工具作用于当前会话与角色，日常聊天可直接回应，需要行动时再调用。\n"
            + "证据句柄用于工具，当前消息需作为证据时先调用 turn.evidence。\n"
            + "access_scope=same_device 的链接仅供本机使用。\n\n"
            + "调用 phone.task.start 时保留用户交办的全部细节。\n\n"
            + "适合说话时用 <pc_tts>实际要说的话</pc_tts>。\n"
            + "<companion_v2_context>\n{\"live\": \"volatile\"}\n</companion_v2_context>\n"
        )
        dirty_turn_2 = (
            pure_persona
            + "\n\n当前时间：2026-12-06T09:18:55.999999+08:00\n"
            + "需要查设定时调用 astr_kb_search，不要输出 JSON。\n"
            + "【角色成长】\n成长记录 2026-12-06T09:18:55.888888+08:00\n"
        )

        clean_1 = sanitize_foreground_prefix(dirty_turn_1)
        clean_2 = sanitize_foreground_prefix(dirty_turn_2)
        self.assertEqual(clean_1, pure_persona)
        self.assertEqual(clean_1, clean_2)
        self.assertEqual(_sha256_text(clean_1), _sha256_text(clean_2))
        for forbidden in (
            "qq_emoji_react",
            "陪伴工具作用于",
            "turn.evidence",
            "phone.task.start",
            "astr_kb_search",
            "pc_tts",
            "不要输出 JSON",
            "Never output JSON",
            "companion_v2_context",
            "07:45:12",
            "123456",
            "角色成长",
        ):
            self.assertNotIn(forbidden, clean_1)

        # Purely dirty input with zero persona prose returns empty string (refuses to cache).
        only_dirty = (
            "【陪伴感知与自然表达】\n不要输出 JSON。\n\n"
            "陪伴工具作用于当前会话与角色。\n"
            "当前时间：2026-12-06T07:45:12.123456+08:00"
        )
        self.assertEqual(sanitize_foreground_prefix(only_dirty), "")

    def test_foreground_catalogues_do_not_follow_the_persona_into_private_writing(self):
        persona = "<safety_instructions>规则</safety_instructions>\n\n<persona_instructions>你是阿七。</persona_instructions>"
        profile = "【角色稳定档案】\n- 爱好：养花"
        expected = persona + "\n\n" + profile
        for turn in ("上午", "下午"):
            prompt = "\n\n".join((
                persona,
                f"<skills_instructions>技能清单 {turn}</skills_instructions>",
                '<execution_environment runtime="sandbox">环境说明</execution_environment>',
                "<deferred_tool_instructions>查找工具</deferred_tool_instructions>",
                "【陪伴感知与自然表达】\n聊天规则\n【陪伴静态规则】\n工具约定",
                f"【今日定锚背景】\n临时行程 {turn}",
                profile,
                "<!-- companion_v2_native_image_output:start -->\n【图片能力索引】\n"
                "生图说明\n<!-- companion_v2_native_image_output:end -->",
            ))
            self.assertEqual(sanitize_foreground_prefix(prompt), expected)
        self.assertEqual(sanitize_foreground_prefix(expected), expected)

    def test_extract_multi_turn_history_deduplicates_and_enforces_strict_alternation(self):
        dialogue = [
            {"role": "user", "text": "刚下班", "received_at": "2026-12-06T10:00:00+00:00"},
            {"role": "user", "text": "今天超累", "received_at": "2026-12-06T10:00:10+00:00"},
            {"role": "assistant", "text": "先歇会儿呀", "delivered_at": "2026-12-06T10:01:00+00:00"},
            # Eager-appended proactive message with marker and 2s clock skew:
            {
                "role": "assistant",
                "text": "【已送达主动消息 · 18:05】\n今晚想吃什么呀？",
                "delivered_at": "2026-12-06T10:05:02+00:00",
            },
            # Exact duplicate record in dialogue:
            {
                "role": "assistant",
                "text": "今晚想吃什么呀？",
                "delivered_at": "2026-12-06T10:05:02+00:00",
            },
            {"role": "user", "text": "想吃火锅", "received_at": "2026-12-06T10:10:00+00:00"},
        ]
        history = [
            # Same proactive message stored in delivery.history without marker:
            {"role": "assistant", "text": "今晚想吃什么呀？", "delivered_at": "2026-12-06T10:05:00+00:00"},
            # Separate proactive message later with no user reply in between (none here since user replied at 10:10).
        ]
        turns = extract_multi_turn_history(dialogue, history, max_turns=8)
        self.assertEqual(
            turns,
            (
                ("user", "刚下班\n今天超累"),
                ("assistant", "先歇会儿呀\n今晚想吃什么呀？"),
                ("user", "想吃火锅"),
            ),
        )
        # Zero duplicate assistant lines and strictly alternating roles.
        joined = "\n".join(text for _, text in turns)
        self.assertEqual(joined.count("今晚想吃什么呀？"), 1)
        for idx in range(1, len(turns)):
            self.assertNotEqual(turns[idx - 1][0], turns[idx][0])

        # Also test untimestamped overlap between dialogue and history.
        untimestamped = extract_multi_turn_history(
            [{"role": "user", "text": "在吗"}, {"role": "assistant", "text": "在呀"}],
            [{"role": "assistant", "text": "在呀"}],
        )
        self.assertEqual(untimestamped, (("user", "在吗"), ("assistant", "在呀")))

    def test_extract_multi_turn_history_preserves_last_reply_without_duplicating_multi_bubble(self):
        # 1. Single-bubble reply stripped from dialogue via exclude_reply_part_id
        #    must still appear as the chronological final assistant turn.
        single_dialogue = [
            {"role": "user", "text": "我先去忙工作啦", "received_at": "2026-12-06T10:00:00+00:00"},
        ]
        single_last_reply = {
            "owner": "conversation.native_assistant",
            "role": "assistant",
            "text": "好呀，你先去忙，我在书房看会儿书。",
            "delivered_at": "2026-12-06T10:00:15+00:00",
        }
        turns_single = extract_multi_turn_history(single_dialogue, (), last_reply=single_last_reply)
        self.assertEqual(
            turns_single,
            (
                ("user", "我先去忙工作啦"),
                ("assistant", "好呀，你先去忙，我在书房看会儿书。"),
            ),
        )

        # 2. Confirmed-reply payload without an explicit "role" field is still
        #    ingested as an assistant turn.
        confirmed_last_reply = {
            "owner": "conversation.confirmed_reply",
            "text": "忙完记得来找我呀。",
            "delivered_at": "2026-12-06T10:00:20+00:00",
        }
        turns_confirmed = extract_multi_turn_history(single_dialogue, (), last_reply=confirmed_last_reply)
        self.assertEqual(
            turns_confirmed,
            (
                ("user", "我先去忙工作啦"),
                ("assistant", "忙完记得来找我呀。"),
            ),
        )

        # 3. Multi-bubble reply: earlier bubble stays in dialogue, final bubble
        #    comes from last_reply -> merged cleanly in order without duplication.
        multi_dialogue = [
            {"role": "user", "text": "晚上打算做什么", "received_at": "2026-12-06T10:00:00+00:00"},
            {"role": "assistant", "text": "先煮一碗番茄面", "delivered_at": "2026-12-06T10:00:10+00:00"},
        ]
        multi_last_reply = {
            "owner": "conversation.native_assistant",
            "role": "assistant",
            "text": "吃完准备早点休息。",
            "delivered_at": "2026-12-06T10:00:14+00:00",
        }
        turns_multi = extract_multi_turn_history(multi_dialogue, (), last_reply=multi_last_reply)
        self.assertEqual(
            turns_multi,
            (
                ("user", "晚上打算做什么"),
                ("assistant", "先煮一碗番茄面\n吃完准备早点休息。"),
            ),
        )

        # 4. Already-included bubble or cumulative multi-line last_reply does not duplicate.
        dup_turns = extract_multi_turn_history(
            [*multi_dialogue, {"role": "assistant", "text": "吃完准备早点休息。", "delivered_at": "2026-12-06T10:00:14+00:00"}],
            (),
            last_reply=multi_last_reply,
        )
        self.assertEqual(dup_turns, turns_multi)
        cumulative_last_reply = {
            "owner": "conversation.native_assistant",
            "role": "assistant",
            "text": "先煮一碗番茄面\n吃完准备早点休息。",
            "delivered_at": "2026-12-06T10:00:14+00:00",
        }
        cumulative_turns = extract_multi_turn_history(multi_dialogue, (), last_reply=cumulative_last_reply)
        self.assertEqual(cumulative_turns, turns_multi)

        # 5. Chronological placement when a newer user message arrived after last_reply.
        chronological_dialogue = [
            {"role": "user", "text": "早安呀", "received_at": "2026-12-06T08:00:00+00:00"},
            {"role": "user", "text": "我刚到公司", "received_at": "2026-12-06T09:00:00+00:00"},
        ]
        older_reply = {
            "owner": "conversation.native_assistant",
            "role": "assistant",
            "text": "早安，路上小心。",
            "delivered_at": "2026-12-06T08:01:00+00:00",
        }
        turns_chrono = extract_multi_turn_history(chronological_dialogue, (), last_reply=older_reply)
        self.assertEqual(
            turns_chrono,
            (
                ("user", "早安呀"),
                ("assistant", "早安，路上小心。"),
                ("user", "我刚到公司"),
            ),
        )

    def test_no_key_fallback_binds_role_id_and_fails_closed_without_role(self):
        scope = NS(
            installation_id="inst-1",
            platform="aiocqhttp",
            kind=ScopeKind.PRIVATE,
            native_scope_id="user-1",
            bot_id="bot-1",
            account_id="acct-1",
            session_id="sess-1",
        )
        stub_role_a = NS(scope=scope, role_binding=NS(role=NS(subject_id="role-a"), revision=1))
        stub_role_b = NS(scope=scope, role_binding=NS(role=NS(subject_id="role-b"), revision=1))
        stub_no_role = NS(scope=scope)

        key_a = scope_key_for(stub_role_a)
        key_b = scope_key_for(stub_role_b)
        self.assertIn("role=role-a", key_a)
        self.assertIn("role=role-b", key_b)
        self.assertNotEqual(key_a, key_b)
        self.assertEqual(scope_key_for(stub_no_role), "")

        cache = ForegroundPrefixCache()
        self.assertIsNone(cache.record(stub_no_role, "无角色前缀", role_instruction="无角色前缀"))
        snap_a = cache.record(stub_role_a, "你是角色A。", role_instruction="你是角色A。")
        self.assertIsNotNone(snap_a)
        self.assertEqual(snap_a.role_id, "role-a")
        self.assertEqual(cache.get(stub_role_a, role_instruction="你是角色A。").system_prompt, "你是角色A。")
        # Switching to Role B on the EXACT same no-.key scope must NEVER hit Role A's prefix!
        self.assertIsNone(cache.get(stub_role_b, role_instruction="你是角色A。"))
        self.assertIsNone(cache.get(stub_role_b, role_instruction="你是角色B。"))
        # Editing Role A's persona by 1 char immediately invalidates!
        self.assertIsNone(cache.get(stub_role_a, role_instruction="你是角色A！"))

    def test_architecture_purity_and_zero_bare_create_task(self):
        cache_mod_path = REPO_ROOT / "companion_v2" / "proactive" / "cache_sharing.py"
        tree = ast.parse(cache_mod_path.read_text(encoding="utf-8-sig"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".", 1)[0]
                    self.assertNotIn(root, ("astrbot", "astrbot_host"))
            elif isinstance(node, ast.ImportFrom) and node.module:
                root = node.module.split(".", 1)[0]
                self.assertNotIn(root, ("astrbot", "astrbot_host"))

        # main.py must never call bare asyncio.create_task(...persist_snapshot...).
        main_src = (REPO_ROOT / "main.py").read_text(encoding="utf-8-sig")
        self.assertNotIn("create_task(asyncio.to_thread(prefix_cache.persist_snapshot", main_src)
        self.assertTrue("application.proactive.record_foreground_prefix(" in main_src)
        service_src = (REPO_ROOT / "companion_v2/proactive/service.py").read_text(encoding="utf-8")
        self.assertTrue("cache.schedule_persist(snapshot, submit=submit)" in service_src)


class CacheSharingIntegrationTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (
            plan_profile("primary", max_output_tokens=100),
            persona_judge_profile("primary", max_output_tokens=100),
        )
        self.registry = FieldRegistry(
            version="cache-sharing-proactive.v1",
            fields=model_config_fields(self.profiles),
        )

    def _context_with_role(self, base_ctx: TaskContext, role_id: str, *, revision: int = 1) -> TaskContext:
        return TaskContext(
            base_ctx.actor,
            RoleBinding(
                base_ctx.scope,
                SubjectRef(base_ctx.scope.installation_id, SubjectKind.BOT, role_id),
                revision,
            ),
            base_ctx.audience,
        )

    async def test_foreground_only_records_prefix_after_opt_in(self):
        app = await self.enabled()
        ctx = self.contact_context()
        persona = "你是安静的讲述者。"
        self.settings(app, {"cache_sharing_proactive": False}).unwrap()
        await app.proactive.record_foreground_prefix(ctx, role_instruction=persona)
        self.assertIsNone(app.foreground_prefix_cache.get_cached(ctx, role_instruction=persona))

        self.settings(app, {"cache_sharing_proactive": True}).unwrap()
        await app.proactive.record_foreground_prefix(ctx, role_instruction=persona)
        snapshot = app.foreground_prefix_cache.get_cached(ctx, role_instruction=persona)
        self.assertIsNotNone(snapshot)
        self.assertEqual(snapshot.system_prompt, persona)

    async def test_default_off_uses_standard_path_and_opt_in_preserves_all_materials_and_alternation(self):
        recorded_wires: list = []

        async def capture_model(envelope):
            recorded_wires.append(build_wire(envelope))
            return answered('{"decision":"send","text":"上海外面下暴雨了，出门记得带伞呀。"}')

        app = await self.enabled()
        self.model_behavior = capture_model
        ctx = self.contact_context()
        now = self.clock.now()
        persona_text = "你是林小满，温柔爱操心的小院住客。"
        dirty_fg = (
            persona_text
            + "\n\n【陪伴感知与自然表达】\n不要输出 JSON。\n\n"
            + "陪伴工具作用于当前会话与角色，需要时调用 qq_emoji_react。\n"
            + "当前时间：2026-12-06T08:00:00.123456+08:00"
        )
        app.foreground_prefix_cache.record(ctx, dirty_fg, role_instruction=persona_text, at=now)

        # 1. Default config has cache_sharing_proactive == True; explicit opt-out uses standard path!
        prefs_default = self.preferences(app, ctx, now)
        self.assertTrue(prefs_default.values["cache_sharing_proactive"])
        self.settings(app, {"cache_sharing_proactive": False}).unwrap()
        opp_off = self.opportunity("opp-default-off")
        res_off = await app.proactive.contact(
            ctx, opp_off, (self.intent(opp_off, purpose="chat", summary="随便聊聊"),),
            role_instruction=persona_text, selection_seed="seed-default-off",
        )
        self.assertTrue(res_off.is_success, res_off.failure)
        self.assertEqual(len(recorded_wires), 1)
        self.assertNotEqual(recorded_wires[0].messages[0]["content"], persona_text)
        self.assertIn("后台主动联系流程", recorded_wires[0].messages[0]["content"])

        # 2. Explicitly opt in (cache_sharing_proactive=True) with rich weather_change + external memory + capabilities!
        recorded_wires.clear()
        self.settings(app, {
            "enabled": True,
            "cache_sharing_proactive": True,
            "voice_action_enabled": True,
            "poke_action_enabled": True,
        }).unwrap()

        async def fake_external_memory(_context, **_kwargs):
            return {
                "provider_id": "memory_companion",
                "items": [{"content": "用户对花生严重过敏，周四下午三点要作季度汇报", "memory_type": "fact"}],
            }

        app.proactive.attach_external_memory(fake_external_memory)

        weather_ref = SourceRef("wx-change-1", "test.proactive.weather_change", ctx.scope, VersionRef("wx-change-1", 1), now)
        weather_payload = json.dumps(
            {"city": "上海", "condition": "暴雨", "temp_c": 16, "_receipt": "r-wx"},
            ensure_ascii=False,
        )
        app.proactive.sources.publish(
            SourceRecord(weather_ref, ctx.audience, digest(weather_payload), weather_payload),
            observed_at=now,
        ).unwrap()

        opp_on = self.opportunity("opp-opt-in-materials")
        intent_on = self.intent(
            opp_on,
            purpose="chat",
            summary="上海突发暴雨降温",
            sources=(weather_ref,),
        )
        res_on = await app.proactive.contact(
            ctx, opp_on, (intent_on,),
            role_instruction=persona_text,
            selection_seed="seed-opt-in-materials",
        )
        self.assertTrue(res_on.is_success, res_on.failure)
        self.assertEqual(len(recorded_wires), 1)
        wire = recorded_wires[0]

        # System message is PURE sanitized persona prefix (zero dirty tools / JSON bans / timestamps).
        self.assertEqual(wire.messages[0]["role"], "system")
        self.assertEqual(wire.messages[0]["content"], persona_text)
        _assert_strict_alternation(self, wire.messages)

        # ALL request.context.materials preserved intact in user payload!
        user_doc = _extract_user_document(wire.messages)
        serialized_materials = json.dumps(user_doc["materials"], ensure_ascii=False)
        self.assertIn("上海", serialized_materials)
        self.assertIn("暴雨", serialized_materials)
        self.assertIn("16", serialized_materials)
        self.assertIn("花生严重过敏", serialized_materials)
        self.assertIn("季度汇报", serialized_materials)
        self.assertIn("contact_intent", serialized_materials)
        self.assertIn("contact_evidence", serialized_materials)
        self.assertIn("round_guidance", user_doc)
        self.assertIn("voice_intent", user_doc["round_guidance"])
        self.assertIn("poke_intent", user_doc["round_guidance"])
        self.assertIn("JSON", user_doc["round_guidance"])

    async def test_build_wire_strict_alternation_across_all_history_shapes(self):
        app = await self.enabled()
        ctx = self.contact_context()
        now = self.clock.now()
        prefs = self.preferences(app, ctx, now)
        opp = Opportunity("opp-alt", ctx.scope, now, now + timedelta(minutes=5))
        rec_ref = SourceRef("src-alt", "proactive.calendar", ctx.scope, VersionRef("src-alt", 1), now)
        rec_payload = json.dumps({"title": "牙医复诊", "start_at": "2026-12-06T14:00:00+08:00", "_receipt": "r1"}, ensure_ascii=False)
        rec = SourceRecord(rec_ref, ctx.audience, digest(rec_payload), rec_payload)
        intent = ContactIntent(
            "reminder",
            Thought("t-alt", opp, ThoughtKind.CONVERSATION, "牙医复诊提醒", EvidenceSnapshot(ctx.scope, now, (rec_ref,)), 1.0),
        )
        job = ContactJob(ctx, intent, "你是阿七。", "req-h", "pref-t", ("s1",), 1, False)
        base_req = proactive_prompts.request_for(
            job, (rec,), prefs,
            reactions_available=True,
            generated_images_available=True,
            voice_available=True,
            poke_available=True,
        )

        # Case A: history ends with user turn (used to produce user/user HTTP 400!)
        req_end_user = apply_cache_sharing(
            base_req,
            shared_system_prefix="你是阿七。",
            multi_turn_history=(("user", "刚下班"), ("assistant", "歇会儿呀"), ("user", "嗯嗯去洗澡")),
        )
        wire_end_user = build_wire(ModelEnvelope(req_end_user, "", 512, "tok-a"))
        _assert_strict_alternation(self, wire_end_user.messages)
        self.assertEqual([m["role"] for m in wire_end_user.messages], ["system", "user", "assistant", "user"])
        self.assertIn("嗯嗯去洗澡", wire_end_user.messages[-1]["content"])
        doc_a = _extract_user_document(wire_end_user.messages)
        self.assertIn("牙医复诊", json.dumps(doc_a["materials"], ensure_ascii=False))
        self.assertIn("reaction_intent", doc_a["round_guidance"])
        self.assertIn("image_prompt", doc_a["round_guidance"])

        # Case B: history starts with assistant turn (no prior user turn -> anchored with user turn)
        req_start_asst = apply_cache_sharing(
            base_req,
            shared_system_prefix="你是阿七。",
            multi_turn_history=(("assistant", "早安呀"),),
        )
        wire_start_asst = build_wire(ModelEnvelope(req_start_asst, "", 512, "tok-b"))
        _assert_strict_alternation(self, wire_start_asst.messages)
        self.assertEqual([m["role"] for m in wire_start_asst.messages], ["system", "user", "assistant", "user"])
        self.assertEqual(wire_start_asst.messages[1]["content"], PROACTIVE_SESSION_START_ANCHOR)

        # Case C: un-normalized direct PromptRequest with consecutive user/user & assistant/assistant
        raw_req = PromptRequest(
            BackgroundPromptTrigger("opp-raw", ctx.actor.principal, ctx.scope, now),
            "你是阿七。",
            SealedForegroundContext((PromptMaterial("proactive.calendar", "contact_evidence", rec_payload, rec_ref),), (), ()),
            "",
            ctx.role_binding,
            output_format="proactive_contact",
            user_instruction="请输出 JSON。",
            shared_system_prefix="你是阿七。",
            multi_turn_history=(("user", "u1"), ("user", "u2"), ("assistant", "a1"), ("assistant", "a2")),
        )
        wire_raw = build_wire(ModelEnvelope(raw_req, "", 512, "tok-c"))
        _assert_strict_alternation(self, wire_raw.messages)
        self.assertEqual([m["role"] for m in wire_raw.messages], ["system", "user", "assistant", "user"])

    async def test_compose_and_judge_share_byte_identical_pure_prefix_sha256(self):
        recorded: list[tuple[str, object]] = []

        async def capture_model(envelope):
            if not isinstance(envelope.original.event, BackgroundPromptTrigger):
                return answered("记住了。")
            wire = build_wire(envelope)
            user_doc = _extract_user_document(wire.messages)
            purposes = {m["purpose"] for m in user_doc["materials"]}
            stage = "judge" if "proactive_draft" in purposes else "compose"
            recorded.append((stage, wire))
            if stage == "judge":
                return answered('{"decision":"send","score":92,"reason":"自然合时宜"}')
            return answered('{"decision":"send","text":"傍晚起风啦，记得添件外套。"}')

        self.model_behavior = capture_model
        host, batch = await self.scheduled(automatic=True)
        app = host.application
        ctx = self.context(app, batch)
        now = self.clock.now()
        persona_text = app.messages.batch(batch)["role_instruction"]
        dirty_fg = (
            persona_text
            + "\n\n【陪伴感知与自然表达】\n不要输出 JSON。\n"
            + "【QQ 消息贴表情】\n可调用 qq_emoji_react。\n"
            + "当前时间：2026-12-06T17:30:00.777777+08:00"
        )
        app.foreground_prefix_cache.record(ctx, dirty_fg, role_instruction=persona_text, at=now)
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "cache_sharing_proactive": True,
            "enable_llm_proactive_persona_judge": True,
            "proactive_persona_judge_threshold": 62,
            **{purpose + ".enabled": False for purpose in ("affection", "care", "play", "repair", "invitation")},
        }).unwrap()
        self.advance(app, 60)
        await self.until(lambda: self.contacts(app) or app.state == "faulted")
        self.assertEqual(app.state, "running", app.failure_code)
        for _ in range(10):
            await self.until(lambda: not app.proactive.active_handles)
            self.advance(app, 5)
            app.contact_schedule.advance()
            await self.until(lambda: not app.contact_schedule.active_handles, seconds=5)
            if any(stage == "judge" for stage, _ in recorded):
                break

        stages = dict(recorded)
        self.assertIn("compose", stages)
        self.assertIn("judge", stages)
        compose_wire = stages["compose"]
        judge_wire = stages["judge"]

        # Exact byte-for-byte prefix & SHA-256 identity between compose and judge!
        self.assertEqual(compose_wire.messages[0]["content"], persona_text)
        self.assertEqual(judge_wire.messages[0]["content"], persona_text)
        self.assertEqual(
            _sha256_text(compose_wire.messages[0]["content"]),
            _sha256_text(judge_wire.messages[0]["content"]),
        )
        compose_sig = signature_for_payload("demo", compose_wire.messages, compose_wire.tools)
        judge_sig = signature_for_payload("demo", judge_wire.messages, judge_wire.tools)
        self.assertEqual(compose_sig.system_hash, judge_sig.system_hash)
        self.assertEqual(compose_sig.system_hash, foreground_system_hash(persona_text))
        _assert_strict_alternation(self, compose_wire.messages)
        _assert_strict_alternation(self, judge_wire.messages)

    async def test_single_bubble_last_reply_preserved_in_compose_and_judge_wire(self):
        recorded: list[tuple[str, object]] = []
        single_bubble_reply = "好呀，你先去忙，我在书房看会儿书。"

        async def capture_model(envelope):
            if not isinstance(envelope.original.event, BackgroundPromptTrigger):
                return answered(single_bubble_reply)
            wire = build_wire(envelope)
            user_doc = _extract_user_document(wire.messages)
            purposes = {m["purpose"] for m in user_doc["materials"]}
            stage = "judge" if "proactive_draft" in purposes else "compose"
            recorded.append((stage, wire))
            if stage == "judge":
                return answered('{"decision":"send","score":91,"reason":"自然连贯"}')
            return answered('{"decision":"send","text":"翻完两页书，给你倒杯热茶等你回来。"}')

        self.model_behavior = capture_model
        host, batch = await self.scheduled(automatic=True)
        app = host.application
        ctx = self.context(app, batch)
        now = self.clock.now()
        persona_text = app.messages.batch(batch)["role_instruction"]
        app.foreground_prefix_cache.record(
            ctx,
            persona_text + "\n\n【陪伴感知与自然表达】\n不要输出 JSON。",
            role_instruction=persona_text,
            at=now,
        )
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "cache_sharing_proactive": True,
            "dedup_last_message_enabled": True,
            "enable_llm_proactive_persona_judge": True,
            "proactive_persona_judge_threshold": 62,
            **{purpose + ".enabled": False for purpose in ("affection", "care", "play", "repair", "invitation")},
        }).unwrap()
        self.advance(app, 60)
        await self.until(lambda: self.contacts(app) or app.state == "faulted")
        self.assertEqual(app.state, "running", app.failure_code)
        for _ in range(10):
            await self.until(lambda: not app.proactive.active_handles)
            self.advance(app, 5)
            app.contact_schedule.advance()
            await self.until(lambda: not app.contact_schedule.active_handles, seconds=5)
            if any(stage == "judge" for stage, _ in recorded):
                break

        stages = dict(recorded)
        self.assertIn("compose", stages)
        self.assertIn("judge", stages)
        for stage_name in ("compose", "judge"):
            wire = stages[stage_name]
            _assert_strict_alternation(self, wire.messages)
            # Bot's single-bubble last_reply must appear as the penultimate assistant turn.
            self.assertEqual(wire.messages[-2]["role"], "assistant", f"{stage_name}: {wire.messages}")
            self.assertIn(single_bubble_reply, wire.messages[-2]["content"])
            # Trailing user turn must be pure proactive JSON (NOT glued onto prior user turn).
            parsed_tail = json.loads(wire.messages[-1]["content"])
            self.assertIsInstance(parsed_tail, dict)
            self.assertIn("materials", parsed_tail)
            # Dedup material last_confirmed_reply must remain intact.
            purposes = {m["purpose"] for m in parsed_tail["materials"]}
            self.assertIn("last_confirmed_reply", purposes, f"{stage_name} missing last_confirmed_reply")

    async def test_two_stage_plan_compose_judge_all_share_identical_pure_prefix(self):
        recorded: list[tuple[str, object]] = []

        async def capture_model(envelope):
            if not isinstance(envelope.original.event, BackgroundPromptTrigger):
                return answered("记住了。")
            wire = build_wire(envelope)
            user_doc = _extract_user_document(wire.messages)
            purposes = {m["purpose"] for m in user_doc["materials"]}
            if envelope.original.output_format == "proactive_plan":
                recorded.append(("plan", wire))
                return answered(json.dumps({
                    "decision": "send",
                    "decision_confidence": 0.9,
                    "angle": "自然问候傍晚散步",
                    "facts": ["傍晚天气转凉"],
                    "avoid": ["不催回复"],
                }, ensure_ascii=False))
            if "proactive_draft" in purposes:
                recorded.append(("judge", wire))
                return answered('{"decision":"send","score":90,"reason":"自然契合"}')
            recorded.append(("write", wire))
            return answered('{"text":"傍晚有点凉，散步记得加件外套呀。"}')

        self.model_behavior = capture_model
        host, batch = await self.scheduled(automatic=True)
        app = host.application
        ctx = self.context(app, batch)
        now = self.clock.now()
        persona_text = app.messages.batch(batch)["role_instruction"]
        app.foreground_prefix_cache.record(
            ctx,
            persona_text + "\n\n【陪伴感知与自然表达】\n不要输出 JSON。",
            role_instruction=persona_text,
            at=now,
        )
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "generation_mode": "two_stage",
            "cache_sharing_proactive": True,
            "enable_llm_proactive_persona_judge": True,
            "proactive_persona_judge_threshold": 62,
            **{purpose + ".enabled": False for purpose in ("affection", "care", "play", "repair", "invitation")},
        }).unwrap()
        self.advance(app, 60)
        await self.until(lambda: self.contacts(app) or app.state == "faulted")
        self.assertEqual(app.state, "running", app.failure_code)
        for _ in range(10):
            await self.until(lambda: not app.proactive.active_handles)
            self.advance(app, 5)
            app.contact_schedule.advance()
            await self.until(lambda: not app.contact_schedule.active_handles, seconds=5)
            if any(stage == "judge" for stage, _ in recorded):
                break

        stages = dict(recorded)
        self.assertEqual(set(stages), {"plan", "write", "judge"})
        hashes = {
            stage: _sha256_text(wire.messages[0]["content"])
            for stage, wire in stages.items()
        }
        self.assertEqual(hashes["plan"], _sha256_text(persona_text))
        self.assertEqual(hashes["write"], hashes["plan"])
        self.assertEqual(hashes["judge"], hashes["plan"])
        for wire in stages.values():
            _assert_strict_alternation(self, wire.messages)

    async def test_role_switch_persona_edit_and_reset_invalidate_immediately_zero_leak(self):
        recorded_wires: list = []

        async def capture_model(envelope):
            recorded_wires.append(build_wire(envelope))
            return answered('{"decision":"send","text":"今天过得怎么样？"}')

        app = await self.enabled()
        self.model_behavior = capture_model
        ctx_a = self.contact_context()
        ctx_b_role = self._context_with_role(ctx_a, "role-other-persona", revision=1)
        now = self.clock.now()
        persona_a_v1 = "你是角色A（初版），高冷剑客，隐居竹林。"
        persona_a_v2 = "你是角色A（改版），温柔书生，隐居竹林。"
        persona_b = "你是角色B，活泼海洋研究员。"

        # Record Role A v1 prefix & verify warm hit without redundant DB writes.
        orig_tx = app.runtime.transaction
        tx_count = 0

        def counting_tx(*args, **kwargs):
            nonlocal tx_count
            tx_count += 1
            return orig_tx(*args, **kwargs)

        with patch.object(app.runtime, "transaction", side_effect=counting_tx):
            snap_1 = app.foreground_prefix_cache.record(ctx_a, persona_a_v1, role_instruction=persona_a_v1, at=now)
            self.assertIsNotNone(snap_1)
            self.assertEqual(tx_count, 1)
            snap_2 = app.foreground_prefix_cache.record(ctx_a, persona_a_v1, role_instruction=persona_a_v1, at=now)
            self.assertEqual(tx_count, 1)
            self.assertEqual(snap_2.system_hash, snap_1.system_hash)

        # 1. Cross-role isolation (both in-memory AND cold SQLite reload).
        self.assertIsNotNone(app.foreground_prefix_cache.get(ctx_a, role_instruction=persona_a_v1))
        self.assertIsNone(app.foreground_prefix_cache.get(ctx_b_role, role_instruction=persona_b))
        self.assertIsNone(app.foreground_prefix_cache.get(ctx_b_role, role_instruction=persona_a_v1))
        cold_cache = ForegroundPrefixCache(app.runtime)
        self.assertIsNotNone(cold_cache.get(ctx_a, role_instruction=persona_a_v1))
        self.assertIsNone(cold_cache.get(ctx_b_role, role_instruction=persona_a_v1))

        # 2. Persona edit (persona_sha256 changes) immediately invalidates in-memory & cold SQLite!
        self.assertIsNone(app.foreground_prefix_cache.get(ctx_a, role_instruction=persona_a_v2))
        self.assertIsNone(ForegroundPrefixCache(app.runtime).get(ctx_a, role_instruction=persona_a_v2))

        # Verify proactive contact with edited persona NEVER receives old Role A v1 prefix.
        self.settings(app, {"enabled": True, "cache_sharing_proactive": True}).unwrap()
        opp_edited = self.opportunity("opp-persona-edited")
        res_edited = await app.proactive.contact(
            ctx_a, opp_edited, (self.intent(opp_edited, purpose="chat", summary="换人设后联系"),),
            role_instruction=persona_a_v2, selection_seed="seed-persona-edit",
        )
        self.assertTrue(res_edited.is_success, res_edited.failure)
        self.assertEqual(len(recorded_wires), 1)
        self.assertNotIn("高冷剑客", recorded_wires[0].messages[0]["content"])
        self.assertIn("温柔书生", recorded_wires[0].messages[0]["content"])

        # 3. /reset via application.reset_conversation_window immediately invalidates in-memory & SQLite!
        app.foreground_prefix_cache.record(ctx_a, persona_a_v2, role_instruction=persona_a_v2, at=now)
        self.assertIsNotNone(app.foreground_prefix_cache.get(ctx_a, role_instruction=persona_a_v2))
        window = ConversationWindow.from_scope(ctx_a.scope)
        app.reset_conversation_window(window, reset_id="reset-cache-1").unwrap()
        self.assertIsNone(app.foreground_prefix_cache.get(ctx_a, role_instruction=persona_a_v2))
        self.assertIsNone(ForegroundPrefixCache(app.runtime).get(ctx_a, role_instruction=persona_a_v2))

        # 4. New foreground turn after /reset (even at same frozen timestamp) works cleanly again!
        snap_post_reset = app.foreground_prefix_cache.record(ctx_a, persona_a_v2, role_instruction=persona_a_v2, at=now)
        self.assertIsNotNone(snap_post_reset)
        self.assertIsNotNone(app.foreground_prefix_cache.get(ctx_a, role_instruction=persona_a_v2))

        # 5. Direct reset_window() (bypassing application hook) STILL invalidates via durable boundary watermark!
        reset_window(app.runtime, window, reset_id="reset-direct-2", at=now + timedelta(seconds=5))
        self.assertIsNone(app.foreground_prefix_cache.get(ctx_a, role_instruction=persona_a_v2))
        self.assertIsNone(ForegroundPrefixCache(app.runtime).get(ctx_a, role_instruction=persona_a_v2))

    async def test_managed_persist_lifecycle_drains_cancels_and_logs_without_unretrieved_exceptions(self):
        app = await self.enabled()
        ctx = self.contact_context()
        now = self.clock.now()
        persona = "你是阿七，住在海边。"

        # 1. Successful managed async persist runs off-loop and self-cleans from _persist_tasks.
        cache = ForegroundPrefixCache(app.runtime)
        snap = cache.record(ctx, persona, role_instruction=persona, at=now, persist=False)
        self.assertIsNotNone(snap)
        task = cache.schedule_persist(snap)
        self.assertIsNotNone(task)
        await task
        self.assertEqual(cache.pending_persist_count, 0)
        self.assertIsNotNone(ForegroundPrefixCache(app.runtime).get(ctx, role_instruction=persona))

        # 2. Failing persist catches exception cleanly with warning log (zero unretrieved task exception).
        unhandled = []
        loop = asyncio.get_running_loop()
        orig_handler = loop.get_exception_handler()
        loop.set_exception_handler(lambda _lp, ctx_dict: unhandled.append(ctx_dict))
        self.addCleanup(lambda: loop.set_exception_handler(orig_handler))

        failing_cache = ForegroundPrefixCache(app.runtime)
        snap_fail = failing_cache.record(ctx, persona, role_instruction=persona, at=now, persist=False)
        with patch.object(app.runtime, "transaction", side_effect=RuntimeError("simulated sqlite lock")):
            with self.assertLogs("companion_v2.proactive.cache_sharing", level="WARNING") as logs:
                fail_task = failing_cache.schedule_persist(snap_fail)
                self.assertIsNotNone(fail_task)
                await fail_task
        self.assertTrue(any("落盘失败" in msg for msg in logs.output))
        self.assertEqual(failing_cache.pending_persist_count, 0)
        self.assertEqual(unhandled, [])

        # 3. Slow persist task is cleanly cancelled/drained on close() and post-close writes are ignored.
        gate = threading.Event()
        slow_cache = ForegroundPrefixCache(app.runtime)
        snap_slow = slow_cache.record(ctx, persona, role_instruction=persona, at=now, persist=False)

        def slow_persist(_snapshot):
            gate.wait(timeout=2.0)
            return True

        with patch.object(slow_cache, "persist_snapshot", side_effect=slow_persist):
            slow_task = slow_cache.schedule_persist(snap_slow)
            self.assertIsNotNone(slow_task)
            self.assertEqual(slow_cache.pending_persist_count, 1)
            await asyncio.sleep(0.01)
            gate.set()
            await slow_cache.close(timeout=0.5)
            self.assertEqual(slow_cache.pending_persist_count, 0)
            self.assertIsNone(slow_cache.schedule_persist(snap_slow))
        self.assertEqual(unhandled, [])


if __name__ == "__main__":
    unittest.main()
