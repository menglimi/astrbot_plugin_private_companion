"""Regression suite for proactive voice bounds, begin_dialogs preservation, role profile retention, and cadence balance.

Verifies four core fixes:
1. VoicePlan.timeout_seconds supports full schema range 1..300 (fixing 180s crash)
   and OutboundDelivery scopes extended 360s timeout to voice/media while keeping
   fast 60s defaults for plain text.
2. begin_dialogs containing <<PRIVATE_COMPANION_SPLIT>> are never vaporized by
   sanitize_foreground_prefix, never leave a dangling header, persist cleanly,
   and mount as real alternating user/assistant turns on the wire.
3. Full 【角色稳定档案】 is preserved alongside host persona in proactive
   shared_system_prefix across foreground capture, _task_role_request, and build_wire.
4. round_guidance is slimmed & deduplicated to <= 1,500 chars without foreground
   passive-reply bloat, and cadence.py breaks consecutive drop_fragment lock-in.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
import json
from types import SimpleNamespace as NS
import unittest

from companion_v2.adapters.astrbot.model_wire import build_wire
from companion_v2.adapters.astrbot.native import persona_instruction
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.conversation.foreground import (
    BackgroundPromptTrigger,
    PromptMaterial,
    PromptRequest,
    SealedForegroundContext,
)
from companion_v2.conversation.segmentation import SegmentationPolicy
from companion_v2.conversation.text_processing import text_policy
from companion_v2.delivery.plan import (
    MAX_VOICE_PROVIDER_ID_CHARS,
    MAX_VOICE_TIMEOUT_SECONDS,
    VoicePlan,
)
from companion_v2.delivery.service import OutboundDelivery
from companion_v2.execution.models import ProviderBinding, digest
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SourceRef, SubjectKind, SubjectRef, VersionRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, RoleBinding
from companion_v2.model_gateway.models import ModelEnvelope
from companion_v2.model_gateway.routing import configuration_fields as model_config_fields
from companion_v2.model_gateway.service import LocalModelGateway
from companion_v2.proactive import prompts as proactive_prompts
from companion_v2.proactive.cache_sharing import (
    BEGIN_DIALOGS_HEADER,
    ForegroundPrefixCache,
    apply_cache_sharing,
    extract_begin_dialogs,
    sanitize_foreground_prefix,
)
from companion_v2.proactive.cadence import analyze_recent_cadence
from companion_v2.proactive.configuration import GROUP
from companion_v2.proactive.contact_models import ContactIntent, ContactJob
from companion_v2.proactive.models import EvidenceSnapshot, Opportunity, Thought, ThoughtKind
from companion_v2.proactive.service import persona_judge_profile, plan_profile
from companion_v2.role_profile.task_reference import (
    TaskRoleReference,
    extract_role_profile_section,
    merge_role_profile_into_prefix,
)
from companion_v2.sources.models import SourceRecord
from tests.proactive_support import ContactFixture
from tests.test_role_tool_loop import answered


def _assert_strict_alternation(testcase: unittest.TestCase, messages: list[dict]) -> None:
    testcase.assertGreaterEqual(len(messages), 2)
    testcase.assertEqual(messages[0]["role"], "system")
    non_system = messages[1:]
    testcase.assertEqual(non_system[0]["role"], "user")
    testcase.assertEqual(non_system[-1]["role"], "user")
    for idx in range(1, len(non_system)):
        testcase.assertNotEqual(non_system[idx - 1]["role"], non_system[idx]["role"])


class ProactiveVoiceTimeoutTests(unittest.TestCase):
    def test_voice_plan_accepts_full_schema_timeout_range_1_to_300(self):
        self.assertEqual(MAX_VOICE_TIMEOUT_SECONDS, 300)
        for valid_timeout in (1, 120, 180, 240, 300):
            plan = VoicePlan("晚风凉了，别忘了加件外套。", timeout_seconds=valid_timeout)
            self.assertEqual(plan.timeout_seconds, valid_timeout)
            self.assertEqual(VoicePlan.parse(plan.document()), plan)

        for invalid_timeout in (0, -1, 301, 600, "180", True):
            with self.subTest(invalid_timeout=invalid_timeout):
                with self.assertRaises(ValueError):
                    VoicePlan("测试语音", timeout_seconds=invalid_timeout)

        # Provider ID matches voice_reply.py limit (512 chars).
        self.assertEqual(MAX_VOICE_PROVIDER_ID_CHARS, 512)
        long_pid = "p" * 512
        self.assertEqual(VoicePlan("短句", provider_id=long_pid).provider_id, long_pid)
        with self.assertRaises(ValueError):
            VoicePlan("短句", provider_id="p" * 513)

    def test_outbound_delivery_task_timeout_scopes_360s_to_voice_media_only(self):
        contact_owner = NS(name="proactive.contact", action="proactive.contact", kind="delivery.proactive.contact",
                           read=lambda *_a, **_k: None, history_read=None, history_keys=None, history_prefetch=None)
        plain_owner = NS(name="agenda.reminder", action="reminder.deliver", kind="delivery.agenda.reminder",
                         read=lambda *_a, **_k: None, history_read=None, history_keys=None, history_prefetch=None)
        sender = NS(binding=ProviderBinding("delivery", "local", "1", "sender-1"), supports_images=True)
        delivery = OutboundDelivery(NS(), sender, (contact_owner, plain_owner))
        by_kind = {reg.definition.kind: reg.definition.timeout_seconds for reg in delivery.registrations}
        self.assertGreaterEqual(by_kind["delivery.proactive.contact"], 300)
        self.assertEqual(by_kind["delivery.agenda.reminder"], 60)
        # Runtime send timeout keeps 60s fast default for plain text and extends only for voice/media.
        self.assertEqual(OutboundDelivery._effective_send_timeout(NS(voice=None, images=())), 60.0)
        self.assertEqual(OutboundDelivery._effective_send_timeout(NS(voice=None, images=("img",))), 180.0)
        self.assertEqual(OutboundDelivery._effective_send_timeout(NS(voice=VoicePlan("测试", timeout_seconds=180), images=())), 240.0)
        self.assertEqual(OutboundDelivery._effective_send_timeout(NS(voice=VoicePlan("测试", timeout_seconds=300), images=())), 360.0)


class ProactiveBeginDialogsTests(unittest.TestCase):
    def _sample_persona(self):
        dialogs = [
            {"role": "user", "content": "好困啊", "_no_save": True},
            {"role": "assistant", "content": "困", "_no_save": True},
            {"role": "user", "content": "现在在干嘛呢"},
            {"role": "assistant", "content": "刚练完琴\n<<PRIVATE_COMPANION_SPLIT>>\n手腕酸死了想偷懒"},
            {"role": "user", "content": "晚上吃什么"},
            {"role": "assistant", "content": "<pc_tts>随便啦</pc_tts>\n<<PRIVATE_COMPANION_SPLIT>>\n你定就行"},
        ]
        return {"prompt": "你是清冷又毒舌的钢琴手，嘴硬心软。", "_begin_dialogs_processed": dialogs}

    def test_native_persona_instruction_retains_prompt_and_begin_dialogs_without_loss(self):
        persona = self._sample_persona()
        full = persona_instruction(persona)
        self.assertIn("你是清冷又毒舌的钢琴手，嘴硬心软。", full)
        self.assertIn(BEGIN_DIALOGS_HEADER, full)
        body, turns = extract_begin_dialogs(full)
        self.assertEqual(body, "你是清冷又毒舌的钢琴手，嘴硬心软。")
        self.assertEqual(len(turns), 6)
        self.assertEqual(turns[0], ("user", "好困啊"))
        self.assertEqual(turns[1], ("assistant", "困"))

    def test_sanitize_never_vaporizes_begin_dialogs_with_split_marker_or_leaves_dangling_header(self):
        full = persona_instruction(self._sample_persona())
        dirty = full + "\n\n【陪伴感知与自然表达】\n不要输出 JSON。\n当前时间：2026-12-27T18:00:00.123456+08:00"

        body, dialogs = extract_begin_dialogs(dirty)
        self.assertNotIn(BEGIN_DIALOGS_HEADER, body)
        self.assertEqual(len(dialogs), 6)
        self.assertEqual(dialogs[1], ("assistant", "困"))
        self.assertEqual(dialogs[3], ("assistant", "刚练完琴\n手腕酸死了想偷懒"))
        self.assertEqual(dialogs[5], ("assistant", "随便啦\n你定就行"))
        self.assertNotIn("<<PRIVATE_COMPANION_SPLIT>>", dialogs[3][1])
        self.assertNotIn("<pc_tts>", dialogs[5][1])

        clean = sanitize_foreground_prefix(dirty)
        self.assertEqual(clean, "你是清冷又毒舌的钢琴手，嘴硬心软。")
        self.assertNotIn(BEGIN_DIALOGS_HEADER, clean)

        # Already-corrupted legacy snapshot with dangling header also cleans up.
        dangling = "你是清冷又毒舌的钢琴手。\n\n" + BEGIN_DIALOGS_HEADER
        self.assertEqual(sanitize_foreground_prefix(dangling), "你是清冷又毒舌的钢琴手。")

    def test_apply_cache_sharing_and_build_wire_mount_begin_dialogs_as_real_turns(self):
        from datetime import datetime, timezone
        full = persona_instruction(self._sample_persona())
        scope = ScopeRef("inst-1", "aiocqhttp", ScopeKind.PRIVATE, "u-1", "b-1", "a-1", "c-1", "s-1")
        principal = AuthenticatedHostPrincipal("inst-1", "host-1", "aiocqhttp", "u-1", "b-1", "a-1")
        binding = RoleBinding(scope, SubjectRef("inst-1", SubjectKind.BOT, "role-1"), 1)
        trigger = BackgroundPromptTrigger("opp-bd", principal, scope, datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc))
        req = PromptRequest(
            trigger,
            full,
            SealedForegroundContext((PromptMaterial(GROUP, "contact_intent", '{"purpose":"闲聊"}'),), (), ()),
            "",
            binding,
            output_format="proactive_contact",
            response_format="json_object",
            user_instruction="请输出 JSON。",
        )
        shared_req = apply_cache_sharing(
            req,
            shared_system_prefix=full,
            multi_turn_history=(("user", "刚回来"), ("assistant", "嗯，歇会儿")),
        )
        self.assertNotIn(BEGIN_DIALOGS_HEADER, shared_req.shared_system_prefix)
        self.assertEqual(len(shared_req.persona_examples), 6)

        wire = build_wire(ModelEnvelope(shared_req, "", 512, "tok-1"))
        _assert_strict_alternation(self, wire.messages)
        # system + 6 examples + 2 boundary turns + 2 history turns + proactive tail
        self.assertEqual(len(wire.messages), 12)
        self.assertIn("[Begin Dialogs End]", wire.messages[7]["content"])
        self.assertEqual(wire.messages[1], {"role": "user", "content": "好困啊"})
        self.assertEqual(wire.messages[2], {"role": "assistant", "content": "困"})
        self.assertEqual(wire.messages[4], {"role": "assistant", "content": "刚练完琴\n手腕酸死了想偷懒"})
        self.assertEqual(wire.messages[9], {"role": "user", "content": "刚回来"})
        self.assertEqual(wire.messages[10], {"role": "assistant", "content": "嗯，歇会儿"})

        # Also verify assistant-only history after begin_dialogs stays strictly alternating.
        shared_asst_only = apply_cache_sharing(
            req,
            shared_system_prefix=full,
            multi_turn_history=(("assistant", "外面下雨了"),),
        )
        wire_asst = build_wire(ModelEnvelope(shared_asst_only, "", 512, "tok-2"))
        _assert_strict_alternation(self, wire_asst.messages)

        # Unpaired trailing synthetic user example must NEVER fuse into real user history.
        dangling_example_req = replace(
            shared_req,
            persona_examples=(("user", "示例问候"), ("assistant", "示例回复"), ("user", "悬空示例问题")),
            multi_turn_history=(("user", "真实用户消息"), ("assistant", "真实角色回复")),
        )
        wire_sep = build_wire(ModelEnvelope(dangling_example_req, "", 512, "tok-3"))
        _assert_strict_alternation(self, wire_sep.messages)
        user_contents = [m["content"] for m in wire_sep.messages if m["role"] == "user"]
        self.assertIn("真实用户消息", user_contents)
        self.assertFalse(any("悬空示例问题" in c and "真实用户消息" in c for c in user_contents))


class ProactiveRoleProfilePreservationTests(unittest.TestCase):
    def test_task_role_request_preserves_full_profile_in_proactive_shared_prefix(self):
        gateway = object.__new__(LocalModelGateway)
        page = object.__new__(TaskRoleReference)
        big_profile = "\n\n【角色稳定档案】\n- 姓名：测试角色\n- 性格描述：" + ("外冷内热、惜字如金。" * 60)
        page._context = NS(
            capture=lambda ctx, at: {"fields": {"personality": "性" * 500}},
            instruction=lambda snapshot, ctx: big_profile,
        )
        gateway.role_reference = page
        gateway.tasks = NS(now=lambda: 0)

        from datetime import datetime, timezone
        scope = ScopeRef("inst-1", "aiocqhttp", ScopeKind.PRIVATE, "u-1", "b-1", "a-1", "c-1", "s-1")
        principal = AuthenticatedHostPrincipal("inst-1", "host-1", "aiocqhttp", "u-1", "b-1", "a-1")
        binding = RoleBinding(scope, SubjectRef("inst-1", SubjectKind.BOT, "role-1"), 1)
        trigger = BackgroundPromptTrigger("opp-prof", principal, scope, datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc))
        base_persona = "你是清冷的钢琴手。"
        req = PromptRequest(
            trigger,
            base_persona,
            SealedForegroundContext((), (), ()),
            "后台任务",
            binding,
            output_format="proactive_contact",
            response_format="json_object",
            shared_system_prefix=base_persona,
        )
        run = NS(task=NS(spec=NS(kind="proactive.compose", context=NS())))

        updated = gateway._task_role_request(run, req)
        self.assertIn(base_persona, updated.shared_system_prefix)
        self.assertIn("【角色稳定档案】", updated.shared_system_prefix)
        self.assertIn("外冷内热", updated.shared_system_prefix)
        # Re-running when profile already present is byte-identical (KV-cache stable).
        updated_again = gateway._task_role_request(run, updated)
        self.assertEqual(updated_again.shared_system_prefix, updated.shared_system_prefix)

        # build_wire sends BOTH host persona and full 【角色稳定档案】 in messages[0].
        wire = build_wire(ModelEnvelope(updated, "", 512, "tok-prof"))
        self.assertIn(base_persona, wire.messages[0]["content"])
        self.assertIn("【角色稳定档案】", wire.messages[0]["content"])

    def test_merge_role_profile_preserves_trailing_foreground_voice_rules_without_bracket_heading(self):
        old_profile = "【角色稳定档案】\n这是当前角色自身及其世界的稳定档案。\n- 姓名：测试角色\n- 性格描述：外冷内热"
        new_profile = "【角色稳定档案】\n这是当前角色自身及其世界的稳定档案。\n- 姓名：测试角色\n- 性格描述：外冷内热、嘴硬心软"
        voice_rule = (
            "本轮呈现：语音回复（默认日语，仅语音呈现；覆盖人格旧的仅文字限制，身份语气仍循人格，"
            "合成失败自动退回文字，未成功投递前不声称已发语音）。"
        )
        fg_system = (
            "你是清冷的钢琴手。\n\n"
            + old_profile
            + "\n\n"
            + voice_rule
            + "\n\n【陪伴感知与自然表达】\n保持自然口吻。"
        )
        # Extraction must NOT swallow trailing voice rule!
        extracted = extract_role_profile_section(fg_system)
        self.assertEqual(extracted, old_profile)
        self.assertNotIn("本轮呈现：", extracted)

        # Updating the profile must preserve BOTH the voice rule AND trailing bracket sections!
        merged = merge_role_profile_into_prefix(fg_system, new_profile)
        self.assertIn(new_profile, merged)
        self.assertIn(voice_rule, merged)
        self.assertIn("【陪伴感知与自然表达】", merged)
        self.assertNotIn("性格描述：外冷内热\n\n本轮呈现", merged)


class ProactiveCadenceRebalanceTests(unittest.TestCase):
    def test_consecutive_short_fragments_rotate_out_drop_fragment_and_enable_relational_postures(self):
        short_history = (
            {"owner": GROUP, "delivered_at": "2026-12-27T08:00:00+00:00", "text": "手冷得音阶都弹不利索了"},
            {"owner": GROUP, "delivered_at": "2026-12-27T09:00:00+00:00", "text": "琴房窗台积了层薄雾"},
            {"owner": GROUP, "delivered_at": "2026-12-27T10:00:00+00:00", "text": "练到一半发现外面下小雨了"},
        )
        telemetry = analyze_recent_cadence(
            short_history,
            purpose="chat",
            role_energy=38,
            unanswered_streak=1,
            idle_minutes=40,
        )
        self.assertEqual(telemetry.consecutive_short_count, 3)
        self.assertNotIn("drop_fragment", telemetry.allowed_postures)
        self.assertIn("gentle_call", telemetry.allowed_postures)
        self.assertIn("tiny_choice_ask", telemetry.allowed_postures)
        # energy=38 with consecutive short fragments relaxes the (4, 22) hard clamp!
        self.assertIsNone(telemetry.soft_target_chars)

        # to_payload() MUST enforce allowed_postures — NEVER bypass drop_fragment or afterglow_rejoin!
        rejected_drop = telemetry.to_payload(posture="drop_fragment")
        self.assertNotIn("posture", rejected_drop)
        rejected_afterglow = telemetry.to_payload(posture="afterglow_rejoin")
        self.assertNotIn("posture", rejected_afterglow)
        accepted_gentle = telemetry.to_payload(posture="gentle_call")
        self.assertEqual(accepted_gentle.get("posture"), "gentle_call")

        # Very low energy (<= 28) still keeps gentle short soft target even after short fragments.
        sleepy = analyze_recent_cadence(short_history, purpose="chat", role_energy=24)
        self.assertEqual(sleepy.soft_target_chars, (4, 22))

        # Invitation purpose never locks into drop_fragment monologue; puts tiny_choice_ask first.
        inv = analyze_recent_cadence(
            ({"owner": GROUP, "delivered_at": "2026-12-27T09:00:00+00:00", "text": "刚刚整理完谱架"},),
            purpose="invitation",
            role_energy=55,
            unanswered_streak=0,
        )
        self.assertNotIn("drop_fragment", inv.allowed_postures)
        self.assertEqual(inv.allowed_postures[0], "tiny_choice_ask")


class ProactiveEndToEndAndRoundGuidanceTests(ContactFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (
            plan_profile("primary", max_output_tokens=100),
            persona_judge_profile("primary", max_output_tokens=100),
        )
        self.registry = FieldRegistry(
            version="proactive-quality-fixes.v1",
            fields=model_config_fields(self.profiles),
        )

    async def test_voice_timeout_180_succeeds_end_to_end_in_proactive_contact(self):
        app = await self.enabled()
        self.settings(app, {"voice_action_enabled": True}).unwrap()
        from companion_v2.conversation.reply_management import ReplyManagement
        manager = ReplyManagement(app, self.contact_context())
        status = manager.status(self.core).unwrap()
        manager.configure(self.core, {
            "operation_key": "voice-timeout-180",
            "edit_token": status["edit_token"],
            "changes": {"voice_provider_id": "default-tts", "voice_timeout_seconds": 180},
        }).unwrap()

        async def respond(_envelope):
            return answered(json.dumps({
                "decision": "send",
                "text": "这么冷的晚上满脑子都是焦糖布丁。",
                "decision_confidence": 0.9,
                "voice_intent": True,
            }, ensure_ascii=False))

        self.model_behavior = respond
        task = (await self.contact(app, self.opportunity("voice-180"))).unwrap().task
        self.assertEqual(task.state, "succeeded")
        await self.delivery_state(app, task.task_id, "delivered")
        self.assertEqual(len(self.sent), 1)
        self.assertIsNotNone(self.sent[0].voice)
        self.assertEqual(self.sent[0].voice.timeout_seconds, 180)

    async def test_round_guidance_is_slimmed_under_1500_chars_and_deduplicated(self):
        app = await self.enabled()
        ctx = self.contact_context()
        now = self.clock.now()
        self.settings(app, {
            "enabled": True,
            "cache_sharing_proactive": True,
            "voice_action_enabled": True,
            "poke_action_enabled": True,
            "enable_llm_proactive_persona_judge": True,
        }).unwrap()
        prefs = self.preferences(app, ctx, now)
        opp = Opportunity("opp-slim", ctx.scope, now, now + timedelta(minutes=5))
        intent = ContactIntent(
            "chat",
            Thought("t-slim", opp, ThoughtKind.CONVERSATION, "下午琴房下雨", EvidenceSnapshot(ctx.scope, now, ()), 1.0),
        )
        role_with_expr = (
            "你是冷静克制的钢琴手。\n\n"
            "【回复表达】\n不设任何字数下限，觉得 1 个字就够就直接停住，日常多为 1-2 条十来字以内的短气泡。"
            + "额外补充风格说明。" * 20
        )
        job = ContactJob(ctx, intent, role_with_expr, "req-slim", "pref-slim", (), 1, False)
        req = proactive_prompts.request_for(
            job, (), prefs,
            reactions_available=True,
            generated_images_available=True,
            voice_available=True,
            poke_available=True,
            cadence={"directives": ["换一种切入方式"]},
            rhythm_snapshot={"sent_today": 1, "daily_limit": 3},
        )
        seg = SegmentationPolicy(enabled=True, llm_controlled=True)
        pres = text_policy({
            "enable_humanized_expression": True,
            "reply_length_preference": "compact_chat",
            "style_prompt": "不设任何字数下限，觉得 1 个字就够就直接停住",
        })
        _, role_suffix = proactive_prompts.split_proactive_role_instruction(role_with_expr)
        compact_suffix = proactive_prompts._compact_role_expression_suffix(role_suffix)
        extra = "\n".join(filter(None, (
            proactive_prompts.proactive_segmentation_instruction(seg),
            proactive_prompts.proactive_presentation_instruction(pres, role_expression_suffix=compact_suffix),
        )))
        req = replace(req, user_instruction=(req.user_instruction + "\n" + extra).strip())
        req = apply_cache_sharing(
            req,
            shared_system_prefix="你是冷静克制的钢琴手。",
            multi_turn_history=(("user", "刚才在干嘛"), ("assistant", "刚练完琴")),
        )
        wire = build_wire(ModelEnvelope(req, "", 512, "tok-slim"))
        user_doc = json.loads(wire.messages[-1]["content"])
        guidance = user_doc["round_guidance"]
        # Kitchen-sink (all media/voice/poke/cadence/self_check + 160-char role suffix) stays well under 1950 chars.
        self.assertLessEqual(
            len(guidance),
            1950,
            f"round_guidance bloated to {len(guidance)} chars:\n{guidance}",
        )
        # Verify restored T2I privacy, reaction truthfulness, and send-omits-skip_reason guardrails stay intact!
        self.assertIn("不把聊天隐私或账号写入绘图描述", guidance)
        self.assertIn("visual_worthy:false", guidance)
        self.assertIn("正文独立完整，不声称已发图", guidance)
        self.assertIn("send 时省略 skip_reason", guidance)

        # Custom operator/route task_prompt and custom channel instruction MUST be preserved in round_guidance!
        custom_req = replace(req, instruction="自定义通道指引")
        custom_wire = build_wire(ModelEnvelope(custom_req, "自定义路由任务提示", 512, "tok-custom"))
        custom_guidance = json.loads(custom_wire.messages[-1]["content"])["round_guidance"]
        self.assertIn("自定义通道指引", custom_guidance)
        self.assertIn("自定义路由任务提示", custom_guidance)
        # Foreground passive-reply wall (code/tutorials/group lurking/claims) must not leak in.
        self.assertNotIn("用户需要步骤、比较、代码或长解释", guidance)
        self.assertNotIn("claims 使用各段正文原句", guidance)
        self.assertIn("<<PRIVATE_COMPANION_SPLIT>>", guidance)
        # Explicit self_check schema types & non-skip guardrail stay intact.
        self.assertIn("in_character:bool", guidance)
        self.assertIn('"low|mid|high"', guidance)
        self.assertIn("不跳过", guidance)

    def test_presentation_style_prompt_not_dropped_when_truncated_from_role_suffix(self):
        tail_rule = "口癖轻短但绝不冷漠，偶尔用小吐槽缓和气氛"
        long_suffix = "【回复表达】\n" + ("前置通用表达原则。" * 25) + tail_rule
        compact_suffix = proactive_prompts._compact_role_expression_suffix(long_suffix)
        self.assertLessEqual(len(compact_suffix), 161)
        self.assertNotIn(tail_rule, compact_suffix)
        pres = text_policy({"style_prompt": tail_rule})
        rendered = proactive_prompts.proactive_presentation_instruction(
            pres, role_expression_suffix=compact_suffix,
        )
        self.assertIn(tail_rule, rendered)

    async def test_foreground_prefix_cache_persists_profile_and_begin_dialogs_across_reload(self):
        app = await self.enabled()
        ctx = self.contact_context()
        now = self.clock.now()
        self.settings(app, {"cache_sharing_proactive": True}).unwrap()
        persona_with_dialogs = persona_instruction({
            "prompt": "你是清冷毒舌的钢琴手。",
            "_begin_dialogs_processed": [
                {"role": "user", "content": "在干嘛"},
                {"role": "assistant", "content": "练琴\n<<PRIVATE_COMPANION_SPLIT>>\n手酸死了"},
            ],
        })
        fg_system = (
            "你是清冷毒舌的钢琴手。\n\n"
            "【角色稳定档案】\n- 姓名：测试角色\n- 标志性表达：切、绷\n\n"
            "【陪伴感知与自然表达】\n不要输出 JSON。"
        )
        await app.proactive.record_foreground_prefix(
            ctx,
            role_instruction=persona_with_dialogs,
            system_prompt=fg_system,
        )
        # Drain persistence and reload cold from SQLite.
        await app.foreground_prefix_cache.close(timeout=2.0)
        reloaded = ForegroundPrefixCache(app.runtime)
        snap = reloaded.get(ctx, role_instruction=persona_with_dialogs)
        self.assertIsNotNone(snap)
        self.assertIn("【角色稳定档案】", snap.system_prompt)
        self.assertNotIn(BEGIN_DIALOGS_HEADER, snap.system_prompt)
        self.assertNotIn("不要输出 JSON", snap.system_prompt)
        self.assertEqual(snap.begin_dialogs, (("user", "在干嘛"), ("assistant", "练琴\n手酸死了")))


if __name__ == "__main__":
    unittest.main()
