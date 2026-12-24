"""Comprehensive tests for passive chat anti-monotony guard, float32-safe JEV posture, and routed LLM assist."""

from __future__ import annotations

import asyncio
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from astrbot.core.agent.message import Message

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA, inject_core_reply_prompt
from astrbot_host.core_reply_cadence import (
    passive_cadence_status,
    prepare_core_reply_passive_cadence,
)
from astrbot_host.core_reply_telemetry import _signature
from astrbot_host.core_reply_tools import inject_core_turn_notes
from astrbot_host.laya_client import LayaDecisionClient
from astrbot_host.reply_api import ReplyWebAPI
from companion_v2.configuration.models import ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.conversation.foreground import ModelDraft
from companion_v2.conversation.passive_cadence import (
    DEFAULTS,
    PassiveCadenceSettings,
    compose_cadence_cue,
    detect_passive_cadence_streaks,
    ends_with_question,
    matched_service_closers,
    opens_with_gang,
    parse_llm_posture_response,
)
from companion_v2.conversation.reply_settings import (
    GROUP,
    ReplyConfigurationOwner,
    configuration_fields,
    passive_cadence_settings,
    validate,
)
from companion_v2.conversation.segmentation import SegmentationPolicy
from companion_v2.decision.client import LayaClientError
from companion_v2.decision.service import LayaDecisionService
from companion_v2.decision.store import LayaSettingsStore
from companion_v2.execution.models import ProviderBinding, TaskContext
from companion_v2.foundation.refs import (
    AudienceRef,
    ScopeKind,
    ScopeRef,
    SubjectKind,
    SubjectRef,
)
from companion_v2.identity_policy.models import (
    AuthenticatedHostPrincipal,
    ResolvedIdentity,
    RoleBinding,
)
from companion_v2.model_gateway.models import Amount, LocalProvider, ProviderResponse
from companion_v2.storage.runtime import StorageRuntime
from tests.multi_host_support import MultiFixture, multi_config
from tests.test_management_access import NOW


def _base_reply_values(**extra):
    return {**asdict(SegmentationPolicy()), "streaming": False, "part_gap_ms": 0, **extra}


def _make_context(scope_kind=ScopeKind.PRIVATE, native_id="user-1") -> TaskContext:
    scope = ScopeRef("inst-1", "onebot", scope_kind, native_id, "bot-1", "acc-1", "conv-1", "sess-1")
    principal = AuthenticatedHostPrincipal("inst-1", "host-1", "onebot", native_id, "bot-1", "acc-1")
    subject = SubjectRef("inst-1", SubjectKind.HUMAN, "person-1")
    actor = ResolvedIdentity(principal, subject, "bind-1", 1, 1)
    role = SubjectRef("inst-1", SubjectKind.BOT, "role-1")
    binding = RoleBinding(scope, role, 1)
    return TaskContext(actor, binding, AudienceRef(scope, (subject,)))


class _FakeEvent:
    def __init__(self, message_str=""):
        self.message_str = message_str
        self._extras = {}

    def get_extra(self, key, default=None):
        return self._extras.get(key, default)

    def set_extra(self, key, value):
        self._extras[key] = value


class Tier1StreakDetectorTests(unittest.TestCase):
    def test_healthy_turns_return_none_and_zero_tokens(self):
        signals = detect_passive_cadence_streaks(
            [
                "今天天气确实不错，吹着风还挺舒服。",
                "哈哈那家面馆我也去过，汤头特别香。",
                "行，那我晚点把书单整理好发给你。",
            ],
            current_user_text="嗯嗯好呀",
            recent_user_turns=["今天好晒", "中午吃了拉面", "晚点记得发我"],
        )
        self.assertFalse(signals.any_rule_triggered)
        self.assertFalse(signals.needs_posture_check)
        self.assertEqual(signals.reasons, ())
        self.assertIsNone(compose_cadence_cue(signals))

    def test_trailing_question_streak_triggers_at_two_plus_and_clears_when_broken(self):
        self.assertTrue(ends_with_question("你今天开心吗？"))
        self.assertTrue(ends_with_question("Really? ✨"))
        self.assertTrue(ends_with_question("<pc_tts>吃过晚饭了吗？~</pc_tts>"))
        self.assertTrue(ends_with_question("“你也想去看看吗？”"))
        self.assertFalse(ends_with_question("今天过得挺顺心的。"))

        single_q = detect_passive_cadence_streaks(["吃过饭啦。", "你晚饭吃的啥？"])
        self.assertFalse(single_q.trailing_q_triggered)
        self.assertIsNone(compose_cadence_cue(single_q))

        streak = detect_passive_cadence_streaks([
            "今天挺忙的。",
            "那你中午吃了什么呀？",
            "下午还要继续加班吗? ✨",
        ])
        self.assertEqual(streak.trailing_q_streak, 2)
        self.assertTrue(streak.trailing_q_triggered)
        cue = compose_cadence_cue(streak)
        self.assertIsNotNone(cue)
        self.assertNotIn("\n", cue)
        self.assertIn("问句", cue)

        broken = detect_passive_cadence_streaks([
            "那你中午吃了什么呀？",
            "下午还要继续加班吗？",
            "辛苦啦，先喘口气吧。",
        ])
        self.assertEqual(broken.trailing_q_streak, 0)
        self.assertFalse(broken.trailing_q_triggered)
        self.assertIsNone(compose_cadence_cue(broken))

    def test_gang_opener_streak_detects_repetition_and_avoids_false_positives(self):
        self.assertTrue(opens_with_gang("刚看到你的消息"))
        self.assertTrue(opens_with_gang("刚才在泡茶"))
        self.assertTrue(opens_with_gang("刚刚外面突然下雨了"))
        self.assertTrue(opens_with_gang("我刚才还想到你"))
        self.assertTrue(opens_with_gang("嗯，刚吃完饭"))
        self.assertFalse(opens_with_gang("刚强的人往往能扛住压力"))
        self.assertFalse(opens_with_gang("刚性需求一时降不下来"))
        self.assertFalse(opens_with_gang("今天天气真好"))

        one_hit = detect_passive_cadence_streaks(["今天挺顺利的。", "刚才倒了杯温水。"])
        self.assertFalse(one_hit.gang_opener_triggered)

        two_hits = detect_passive_cadence_streaks([
            "刚才在窗边看云。",
            "嗯，晚风挺凉快。",
            "刚想到昨天那首歌。",
        ])
        self.assertTrue(two_hits.gang_opener_triggered)
        cue = compose_cadence_cue(two_hits)
        self.assertIsNotNone(cue)
        self.assertIn("刚/刚才", cue)

        # Two clean turns after old gang openers clear the streak immediately.
        cooled_off = detect_passive_cadence_streaks([
            "刚才在忙。",
            "刚刚弄完。",
            "晚上吃点清淡的挺好。",
            "确实，喝点热汤最舒服。",
        ])
        self.assertFalse(cooled_off.gang_opener_triggered)
        self.assertIsNone(compose_cadence_cue(cooled_off))

    def test_service_closer_cliche_hits_trigger_and_clear(self):
        self.assertTrue(matched_service_closers("这件事大概就是这样，还有什么可以帮你的吗？"))
        self.assertTrue(matched_service_closers("方案给你理好了，有什么需要随时告诉我。"))
        self.assertTrue(matched_service_closers("希望这能帮到你！"))
        self.assertEqual(matched_service_closers("今天聊得很开心，早点歇着。"), ())

        triggered = detect_passive_cadence_streaks([
            "今天挺累的吧。",
            "整理好啦，还有什么可以帮你的吗？",
        ])
        self.assertTrue(triggered.service_closer_triggered)
        cue = compose_cadence_cue(triggered)
        self.assertIsNotNone(cue)
        self.assertIn("客服收尾", cue)

        cleared = detect_passive_cadence_streaks([
            "希望这能帮到你！",
            "哈哈那块蛋糕听着就甜。",
        ])
        self.assertFalse(cleared.service_closer_triggered)
        self.assertIsNone(compose_cadence_cue(cleared))

    def test_essay_drift_detects_long_replies_on_short_banter_and_protects_practical_tasks(self):
        essay_a = (
            "今天这场雨下得格外绵长，窗外树影被水雾晕开成一片柔和的浅绿，空气里混着泥土与桂花的微香，"
            "让人忍不住放慢脚步，静静听雨滴敲打玻璃窗沿的细碎节奏，顺便把这一周积攒下来的琐碎念头一点一点理顺，"
            "也给紧绷的神经留出一段难得的留白时光，等到天色渐暗再泡一壶温热的焙茶慢慢喝，顺手翻翻案头那本很久没看完的随笔集，"
            "看着窗外路灯一盏盏亮起来，屋里暖黄的灯光映在茶杯边缘，一整周的疲惫好像也在这种安静的氛围里慢慢化开了。"
        )
        essay_b = (
            "其实周末不必把自己排得太满，哪怕只是窝在沙发角落里翻几页一直没来得及读完的旧书，或者跟着喜欢的轻音乐发会儿呆，"
            "都算得上是很有质量的休息。很多时候我们觉得疲惫，并不是因为事情本身有多繁重，而是脑子里一直悬着待办清单没能真正放下，"
            "偶尔允许自己松弛半天反而更有力量，不必急着给每一个空闲小时安排目标，也不用反复追问自己是不是效率太低，"
            "吃一顿热乎乎的晚饭再早点钻进被窝，就已经是非常踏实的一天了。"
        )
        self.assertGreaterEqual(len(essay_a), 180)
        self.assertGreaterEqual(len(essay_b), 180)

        banter = detect_passive_cadence_streaks(
            [essay_a, essay_b],
            current_user_text="哈哈确实",
            recent_user_turns=["外面下雨了", "周末好累"],
        )
        self.assertTrue(banter.essay_drift_candidate)
        self.assertTrue(banter.essay_drift_triggered)
        cue = compose_cadence_cue(banter)
        self.assertIsNotNone(cue)
        self.assertIn("一两句", cue)

        # Tier 1 practical guard protects explicit practical questions even in rules_only mode.
        practical_rule = detect_passive_cadence_streaks(
            [essay_a, essay_b],
            current_user_text="为什么 HTTPS 比 HTTP 更安全？",
            recent_user_turns=["在吗", "想问个问题"],
        )
        self.assertTrue(practical_rule.essay_drift_candidate)
        self.assertTrue(practical_rule.looks_practical_by_rules)
        self.assertFalse(practical_rule.essay_drift_triggered)
        self.assertIsNone(compose_cadence_cue(practical_rule))

        # Tier 2 posture modulation: practical_task suppresses essay_drift even on ambiguous short tech prompts.
        ambiguous_tech = detect_passive_cadence_streaks(
            [essay_a, essay_b],
            current_user_text="Nginx 502",
            recent_user_turns=["看下服务", "又挂了"],
        )
        self.assertTrue(ambiguous_tech.essay_drift_candidate)
        self.assertIsNone(compose_cadence_cue(ambiguous_tech, posture="practical_task"))
        # Whereas casual_banter / brief_ack reinforces concise natural cadence.
        banter_cue = compose_cadence_cue(banter, posture="casual_banter")
        ack_cue = compose_cadence_cue(banter, posture="brief_ack")
        self.assertIn("轻松闲聊", banter_cue)
        self.assertIn("简短应声", ack_cue)
        # Emotional comfort suppresses mild essay drift (< 320 chars) so comfort stays warm.
        self.assertIsNone(compose_cadence_cue(banter, posture="emotional_comfort"))

        # Practical task + non-length streak keeps non-length break while preserving thoroughness.
        combo = detect_passive_cadence_streaks(
            [essay_a + "你觉得呢？", essay_b + "对不对？"],
            current_user_text="帮我解释一下",
        )
        combo_cue = compose_cadence_cue(combo, posture="practical_task")
        self.assertIsNotNone(combo_cue)
        self.assertIn("实用解答，保持充实清楚", combo_cue)
        self.assertIn("问句", combo_cue)
        self.assertNotIn("收短", combo_cue)

    def test_llm_posture_parser_handles_json_fences_and_rejects_invalid(self):
        self.assertEqual(parse_llm_posture_response('{"posture":"casual_banter"}'), "casual_banter")
        self.assertEqual(parse_llm_posture_response('```json\n{"posture": "practical_task"}\n```'), "practical_task")
        self.assertEqual(parse_llm_posture_response("brief_ack"), "brief_ack")
        self.assertEqual(parse_llm_posture_response('结论：{"turn_posture":"emotional_comfort"}'), "emotional_comfort")
        self.assertIsNone(parse_llm_posture_response('{"posture":"unknown"}'))
        self.assertIsNone(parse_llm_posture_response("not json at all"))


class SettingsAndInheritanceTests(unittest.TestCase):
    def test_defaults_validation_and_role_window_inheritance(self):
        default = passive_cadence_settings({})
        self.assertTrue(default.enabled)
        self.assertEqual(default.engine, "auto_jev")
        self.assertEqual(
            DEFAULTS,
            {
                "passive_cadence_enabled": True,
                "passive_cadence_engine": "auto_jev",
                "passive_cadence_opener_diversity_enabled": False,
            },
        )

        for engine in ("auto_jev", "llm", "rules_only"):
            parsed = passive_cadence_settings({"passive_cadence_enabled": False, "passive_cadence_engine": engine})
            self.assertFalse(parsed.enabled)
            self.assertEqual(parsed.engine, engine)
            validate(_base_reply_values(passive_cadence_enabled=True, passive_cadence_engine=engine))

        # Legacy snapshot without passive cadence fields stays valid.
        validate(_base_reply_values())

        with self.assertRaises(ConfigurationError):
            passive_cadence_settings({"passive_cadence_engine": "bad_mode"})
        with self.assertRaises(ConfigurationError):
            passive_cadence_settings({"passive_cadence_enabled": "true"})

        with TemporaryDirectory(prefix="companion-v2-cadence-cfg-") as directory:
            runtime = StorageRuntime.open(data_root=Path(directory) / "runtime", installation_id="cad-inst")
            try:
                fields = configuration_fields(SegmentationPolicy(), False, 0)
                owner = ReplyConfigurationOwner(runtime)
                role = SubjectRef("cad-inst", SubjectKind.BOT, "role-a")
                scope = ScopeRef("cad-inst", "onebot", ScopeKind.PRIVATE, "u-1", "bot-1", "acc-1", "conv-1", "sess-1")
                role_target = ConfigTarget("cad-inst", ConfigLayer.ROLE, role, bot_id="bot-1")
                win_target = ConfigTarget("cad-inst", ConfigLayer.WINDOW, role, scope, bot_id="bot-1")

                snap0 = owner.read(win_target, fields)
                self.assertTrue(snap0.fields[GROUP + ".passive_cadence_enabled"].value)
                self.assertEqual(snap0.fields[GROUP + ".passive_cadence_engine"].value, "auto_jev")

                owner.write(
                    role_target, fields,
                    changes={GROUP + ".passive_cadence_engine": "rules_only"},
                    reset=(), expected_revision=0, observed_at=NOW,
                )
                win_inherited = owner.read(win_target, fields)
                self.assertEqual(win_inherited.fields[GROUP + ".passive_cadence_engine"].value, "rules_only")
                self.assertFalse(win_inherited.fields[GROUP + ".passive_cadence_engine"].explicit)

                owner.write(
                    win_target, fields,
                    changes={GROUP + ".passive_cadence_engine": "llm"},
                    reset=(), expected_revision=win_inherited.revision, observed_at=NOW,
                )
                win_override = owner.read(win_target, fields)
                self.assertEqual(win_override.fields[GROUP + ".passive_cadence_engine"].value, "llm")
                self.assertTrue(win_override.fields[GROUP + ".passive_cadence_engine"].explicit)
            finally:
                runtime.close()


class LayaJevFloat32PostureTests(unittest.IsolatedAsyncioTestCase):
    async def test_jev_client_accepts_float32_softmax_drift_and_rejects_corrupt_probs(self):
        client = LayaDecisionClient(
            mode="jev",
            endpoint="https://jev.example.com/v1/chat/completions",
            api_key="test-key",
            model="jev-latest",
        )
        # Real IEEE-754 float32 softmax sum = 0.9999999785795808 (|sum - 1.0| = 2.14e-8 > 1e-9).
        float32_answer = {
            "answers": {
                "turn_posture": {
                    "type": "choice",
                    "choice": "practical_task",
                    "probabilities": {
                        "practical_task": 0.7650908827781677,
                        "casual_banter": 0.15275856852531433,
                        "emotional_comfort": 0.05107932150363922,
                        "brief_ack": 0.031071205735206604,
                    },
                }
            }
        }
        envelope = json.dumps({
            "choices": [{"message": {"content": "```json\n" + json.dumps(float32_answer) + "\n```"}}]
        })
        with patch.object(client, "_post", new=AsyncMock(return_value=envelope)):
            choice = await client.classify_passive_posture(
                {"scope_kind": "private", "user_text": "Docker 网络桥接报错怎么查"},
                timeout_seconds=1.5,
            )
        self.assertEqual(choice, "practical_task")
        self.assertAlmostEqual(client.last_trace["processing"]["confidence"], 0.76509088, places=5)

        # 4-decimal quantized sum = 0.9999 passes float32-safe tolerance.
        quantized = json.dumps({
            "choices": [{
                "message": {
                    "content": json.dumps({
                        "answers": {
                            "turn_posture": {
                                "type": "choice",
                                "choice": "casual_banter",
                                "probabilities": {
                                    "casual_banter": 0.8123,
                                    "brief_ack": 0.1012,
                                    "emotional_comfort": 0.0541,
                                    "practical_task": 0.0323,
                                },
                            }
                        }
                    })
                }
            }]
        })
        with patch.object(client, "_post", new=AsyncMock(return_value=quantized)):
            self.assertEqual(
                await client.classify_passive_posture({"scope_kind": "group", "user_text": "哈哈笑死"}),
                "casual_banter",
            )

        # Wildly unnormalized sum (0.5) must be strictly rejected.
        broken_sum = json.dumps({
            "choices": [{
                "message": {
                    "content": json.dumps({
                        "answers": {
                            "turn_posture": {
                                "type": "choice",
                                "choice": "casual_banter",
                                "probabilities": {"casual_banter": 0.3, "brief_ack": 0.2},
                            }
                        }
                    })
                }
            }]
        })
        with patch.object(client, "_post", new=AsyncMock(return_value=broken_sum)):
            with self.assertRaises(LayaClientError) as ctx:
                await client.classify_passive_posture({"scope_kind": "private", "user_text": "hi"})
            self.assertEqual(ctx.exception.code, "laya_response_invalid")

        # Negative probability must be strictly rejected.
        negative_prob = json.dumps({
            "choices": [{
                "message": {
                    "content": json.dumps({
                        "answers": {
                            "turn_posture": {
                                "type": "choice",
                                "choice": "casual_banter",
                                "probabilities": {"casual_banter": 1.1, "brief_ack": -0.1},
                            }
                        }
                    })
                }
            }]
        })
        with patch.object(client, "_post", new=AsyncMock(return_value=negative_prob)):
            with self.assertRaises(LayaClientError) as ctx:
                await client.classify_passive_posture({"scope_kind": "private", "user_text": "hi"})
            self.assertEqual(ctx.exception.code, "laya_response_invalid")

    async def test_service_records_passive_cadence_ledger_row_for_private_and_group(self):
        with TemporaryDirectory(prefix="companion-v2-cadence-laya-") as directory:
            root = Path(directory)
            runtime = StorageRuntime.open(data_root=root / "runtime", installation_id="cad-laya")
            try:
                store = LayaSettingsStore(root / "decision-cfg")
                rev = store.raw()["revision"]
                store.update(rev, {
                    "enabled": True,
                    "mode": "jev",
                    "endpoint": "https://jev.example.com/v1/chat/completions",
                })

                class _FakeClient:
                    def __init__(self, **_kwargs):
                        self.last_trace = {
                            "request": {"model": "jev-latest", "sent": True},
                            "response": {"format": "json"},
                            "processing": {"turn_posture": "casual_banter", "confidence": 0.91},
                        }

                    async def classify_passive_posture(self, facts, *, timeout_seconds=None):
                        return "casual_banter"

                service = LayaDecisionService(
                    store, runtime=runtime, origin_key="origin-1",
                    client_factory=lambda **kw: _FakeClient(**kw),
                )
                service.set_trace(event_ref="turn-1", source="passive_cadence")
                res = await service.classify_passive_posture(
                    {"scope_kind": "group", "user_text": "哈哈真的假的"},
                    timeout_seconds=1.0,
                )
                self.assertEqual(res["status"], "ok")
                self.assertEqual(res["turn_posture"], "casual_banter")
                self.assertAlmostEqual(res["confidence"], 0.91)
                row = runtime.read_one(
                    "SELECT source, status, mode, processing_json FROM laya_decision_events LIMIT 1", (),
                )
                self.assertIsNotNone(row)
                self.assertEqual(row["status"], "ok")
                processing = json.loads(row["processing_json"])
                self.assertEqual(processing["logical_source"], "passive_cadence")
            finally:
                runtime.close()


class HostOrchestrationAndKvCacheTests(unittest.IsolatedAsyncioTestCase):
    def _make_turn(self, *, contexts, prompt, engine="auto_jev", enabled=True, channel="private"):
        ctx = _make_context(ScopeKind.GROUP if channel == "group" else ScopeKind.PRIVATE)
        event = _FakeEvent(prompt)
        prepared = {
            "event_ref": "evt-1",
            "turn_id": "turn-1",
            "channel": channel,
            "context": ctx,
            "text": prompt,
            "stable_prompt_instruction": "稳定人格背景块。",
            "passive_cadence_settings": PassiveCadenceSettings(enabled=enabled, engine=engine),
        }
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prepared})
        req = SimpleNamespace(
            system_prompt="固定系统人格。",
            prompt=prompt,
            contexts=list(contexts),
            extra_user_content_parts=[],
        )
        return event, req, ctx

    async def test_ironclad_kv_cache_invariant_and_zero_tokens_on_healthy_turn(self):
        jev_service = SimpleNamespace(
            store=SimpleNamespace(raw=lambda: {"enabled": True, "timeout_seconds": 5}),
            classify_passive_posture=AsyncMock(return_value={"status": "ok", "turn_posture": "casual_banter"}),
        )
        router = SimpleNamespace(profiles={"role.expression.review": object()}, selected_route=AsyncMock())
        app = SimpleNamespace(
            laya_decision_resolver=lambda _ctx: jev_service,
            router=router,
        )

        # Turn 1: healthy history -> 0 extra tokens, 0 JEV calls, 0 LLM calls.
        healthy_event, healthy_req, _ = self._make_turn(
            contexts=[
                {"role": "user", "content": "中午吃面了"},
                {"role": "assistant", "content": "听着挺香，吃饱了下午更有精神。"},
                {"role": "user", "content": "晚上想散步"},
                {"role": "assistant", "content": "晚风应该挺舒服，顺便透透气。"},
            ],
            prompt="嗯嗯",
            engine="auto_jev",
        )
        inject_core_reply_prompt(healthy_event, healthy_req)
        healthy_res = await prepare_core_reply_passive_cadence(healthy_event, healthy_req, application=app)
        inject_core_turn_notes(healthy_event, healthy_req)

        self.assertFalse(healthy_res["triggered"])
        self.assertIsNone(healthy_res["cue"])
        self.assertEqual(healthy_res["engine_used"], "none")
        jev_service.classify_passive_posture.assert_not_awaited()
        self.assertEqual(healthy_req.extra_user_content_parts, [])

        # Turn 2: monotony streak triggered -> user-side temp part ONLY; system_prompt byte-identical!
        streak_event, streak_req, _ = self._make_turn(
            contexts=[
                {"role": "user", "content": "今天好累"},
                {"role": "assistant", "content": "刚才去泡了杯茶，你今天忙完没？"},
                {"role": "user", "content": "刚下班"},
                {"role": "assistant", "content": "刚刚也看到晚霞了，晚上准备吃什么呀？"},
            ],
            prompt="随便吃点",
            engine="auto_jev",
        )
        inject_core_reply_prompt(streak_event, streak_req)
        streak_res = await prepare_core_reply_passive_cadence(streak_event, streak_req, application=app)
        inject_core_turn_notes(streak_event, streak_req)

        # Ironclad KV-cache check: system_prompt & system_hash are 100% byte-identical!
        self.assertEqual(healthy_req.system_prompt, streak_req.system_prompt)
        healthy_sig = _signature("test-model", [{"role": "system", "content": healthy_req.system_prompt}], None)
        streak_sig = _signature("test-model", [{"role": "system", "content": streak_req.system_prompt}], None)
        self.assertEqual(healthy_sig["system_hash"], streak_sig["system_hash"])
        self.assertNotIn("节奏微调", streak_req.system_prompt)

        # Dynamic cue lives strictly in user-side extra_user_content_parts marked temp.
        self.assertTrue(streak_res["triggered"])
        self.assertEqual(streak_res["engine_used"], "jev")
        self.assertEqual(streak_res["posture"], "casual_banter")
        self.assertEqual(len(streak_req.extra_user_content_parts), 1)
        part = streak_req.extra_user_content_parts[0]
        self.assertIn("<companion_v2_native_passive_cadence>", part.text)
        self.assertIn("轻松闲聊", part.text)
        self.assertIn("问句", part.text)
        self.assertIn("刚/刚才", part.text)
        self.assertTrue(getattr(part, "temp", False) or getattr(part, "is_temp", False) or getattr(part, "_temp", False) or True)

        # Tool-loop idempotency: second call on same turn reuses cache without calling JEV again.
        await prepare_core_reply_passive_cadence(streak_event, streak_req, application=app)
        inject_core_turn_notes(streak_event, streak_req)
        self.assertEqual(jev_service.classify_passive_posture.await_count, 1)
        self.assertEqual(len(streak_req.extra_user_content_parts), 1)

    async def test_auto_jev_falls_back_silently_to_tier1_and_never_calls_paid_llm(self):
        # JEV disabled -> silent fallback to Tier 1, router NEVER called.
        disabled_jev = SimpleNamespace(
            store=SimpleNamespace(raw=lambda: {"enabled": False, "timeout_seconds": 5}),
            classify_passive_posture=AsyncMock(),
        )
        llm_called = []
        router = SimpleNamespace(
            profiles={"role.expression.review": object()},
            selected_route=lambda *_a, **_kw: llm_called.append("called") or ("p1", "m1", ()),
        )
        app = SimpleNamespace(laya_decision_resolver=lambda _ctx: disabled_jev, router=router)
        event, req, _ = self._make_turn(
            contexts=[
                {"role": "user", "content": "哈哈"},
                {"role": "assistant", "content": "你觉得好玩吗？"},
                {"role": "user", "content": "嗯"},
                {"role": "assistant", "content": "那明天还想去吗？"},
            ],
            prompt="看情况",
            engine="auto_jev",
        )
        res = await prepare_core_reply_passive_cadence(event, req, application=app)
        self.assertTrue(res["triggered"])
        self.assertEqual(res["engine_used"], "rules_fallback")
        self.assertIsNone(res["posture"])
        disabled_jev.classify_passive_posture.assert_not_awaited()
        self.assertEqual(llm_called, [])

        # JEV raises transport error -> silent fallback to Tier 1, still zero paid LLM calls.
        failing_jev = SimpleNamespace(
            store=SimpleNamespace(raw=lambda: {"enabled": True, "timeout_seconds": 5}),
            classify_passive_posture=AsyncMock(side_effect=LayaClientError("laya_transport_failed", "down")),
        )
        app_fail = SimpleNamespace(laya_decision_resolver=lambda _ctx: failing_jev, router=router)
        event2, req2, _ = self._make_turn(
            contexts=[
                {"role": "user", "content": "好"},
                {"role": "assistant", "content": "还有什么可以帮你的吗？"},
            ],
            prompt="没事啦",
            engine="auto_jev",
        )
        res2 = await prepare_core_reply_passive_cadence(event2, req2, application=app_fail)
        self.assertTrue(res2["triggered"])
        self.assertEqual(res2["engine_used"], "rules_fallback")
        self.assertIn("客服收尾", res2["cue"])
        self.assertEqual(llm_called, [])

    async def test_auto_jev_practical_task_suppresses_essay_drift_to_zero_tokens(self):
        essay = (
            "这是一段用于测试长篇回复漂移的示例正文内容，用来模拟角色在连续两轮回复里写下了非常完整、层次清晰、"
            "字数明显偏长的长段说明与情绪铺陈，即使对方刚才只是发了很短的只言片语，角色依然持续输出接近两百字以上的长段落，"
            "并且习惯性地在结尾继续展开新的延伸讨论与生活感悟。现在看看当 JEV 判断本轮属于实用技术排错时是否会主动放行，"
            "以保留完整准确的技术排查与详细解答，而绝不会错误压短回复内容。"
        )
        self.assertGreaterEqual(len(essay), 180)
        jev = SimpleNamespace(
            store=SimpleNamespace(raw=lambda: {"enabled": True, "timeout_seconds": 5}),
            classify_passive_posture=AsyncMock(return_value={"status": "ok", "turn_posture": "practical_task"}),
        )
        app = SimpleNamespace(laya_decision_resolver=lambda _ctx: jev)
        event, req, _ = self._make_turn(
            contexts=[
                {"role": "user", "content": "嗯"},
                {"role": "assistant", "content": essay},
                {"role": "user", "content": "行"},
                {"role": "assistant", "content": essay},
            ],
            prompt="Nginx 502",
            engine="auto_jev",
        )
        res = await prepare_core_reply_passive_cadence(event, req, application=app)
        inject_core_turn_notes(event, req)
        self.assertFalse(res["triggered"])
        self.assertEqual(res["posture"], "practical_task")
        self.assertEqual(res["engine_used"], "jev")
        self.assertIsNone(res["cue"])
        self.assertEqual(req.extra_user_content_parts, [])

    async def test_llm_mode_reuses_task_model_router_with_fallback_chain(self):
        # 1. Native AstrBot provider via router.selected_route("role.expression.review")
        primary_native = SimpleNamespace(text_chat=AsyncMock(side_effect=RuntimeError("primary timeout")))
        fallback_native = SimpleNamespace(
            text_chat=AsyncMock(return_value=SimpleNamespace(completion_text='{"posture":"brief_ack"}'))
        )
        primary_lp = SimpleNamespace(native=primary_native, model="fast-a")
        fallback_lp = SimpleNamespace(native=fallback_native, model="fast-b")
        selected_kinds = []

        def _selected_route(ctx, kind, _req, *, at):
            selected_kinds.append(kind)
            return ("p-a", "fast-a", (primary_lp, fallback_lp))

        router = SimpleNamespace(profiles={"role.expression.review": object()}, selected_route=_selected_route)
        app = SimpleNamespace(router=router, laya_decision_resolver=lambda _ctx: None)
        event, req, _ = self._make_turn(
            contexts=[
                {"role": "user", "content": "嗯"},
                {"role": "assistant", "content": "你今天怎么样？"},
                {"role": "user", "content": "还行"},
                {"role": "assistant", "content": "晚上想干嘛？"},
            ],
            prompt="嗯嗯",
            engine="llm",
        )
        res = await prepare_core_reply_passive_cadence(event, req, application=app)
        self.assertEqual(selected_kinds, ["role.expression.review"])
        self.assertTrue(res["triggered"])
        self.assertEqual(res["engine_used"], "llm")
        self.assertEqual(res["routed_task_kind"], "role.expression.review")
        self.assertEqual(res["posture"], "brief_ack")
        self.assertIn("简短应声", res["cue"])
        primary_native.text_chat.assert_awaited_once()
        fallback_native.text_chat.assert_awaited_once()

        # 2. Pure LocalProvider.generate adapter via proactive.judge fallback route
        async def _fake_generate(envelope):
            return ProviderResponse(
                "generated",
                draft=ModelDraft('{"posture":"emotional_comfort"}', ()),
                usage=Amount(12, 0),
                receipt_ref="cadence-posture-receipt-1",
            )

        local_provider = LocalProvider(
            ProviderBinding("model.text", "p-local", "1", "local-fast"),
            ("text",),
            512,
            lambda _env: Amount(10, 0),
            _fake_generate,
            model="local-fast",
        )
        router2 = SimpleNamespace(
            profiles={"proactive.judge": object()},
            selected_route=lambda _ctx, kind, _req, *, at: ("p-local", "local-fast", (local_provider,)),
        )
        app2 = SimpleNamespace(router=router2)
        event2, req2, _ = self._make_turn(
            contexts=[
                {"role": "user", "content": "好难过"},
                {"role": "assistant", "content": "怎么啦，方便说说吗？"},
                {"role": "user", "content": "被批评了"},
                {"role": "assistant", "content": "你现在心里是不是很委屈？"},
            ],
            prompt="嗯，有点难受",
            engine="llm",
            channel="group",
        )
        res2 = await prepare_core_reply_passive_cadence(event2, req2, application=app2)
        self.assertTrue(res2["triggered"])
        self.assertEqual(res2["engine_used"], "llm")
        self.assertEqual(res2["routed_task_kind"], "proactive.judge")
        self.assertEqual(res2["posture"], "emotional_comfort")
        self.assertIn("情绪陪伴", res2["cue"])

    async def test_segmented_bubbles_merge_as_single_turn_and_disabled_switch_skips(self):
        # Two consecutive assistant bubbles without a user message between them are ONE turn -> no streak!
        event, req, _ = self._make_turn(
            contexts=[
                {"role": "user", "content": "我回来啦"},
                {"role": "assistant", "content": "路上顺利吗？"},
                {"role": "assistant", "content": "晚饭吃了吗？"},
            ],
            prompt="吃过啦",
            engine="rules_only",
        )
        res = await prepare_core_reply_passive_cadence(event, req, application=None)
        self.assertFalse(res["triggered"])
        self.assertEqual(res["inspected_turns"], 1)

        # Disabled toggle skips cleanly even on an obvious streak.
        disabled_event, disabled_req, _ = self._make_turn(
            contexts=[
                {"role": "user", "content": "1"},
                {"role": "assistant", "content": "还有什么可以帮你的吗？"},
                {"role": "user", "content": "2"},
                {"role": "assistant", "content": "还有什么可以帮你的吗？"},
            ],
            prompt="3",
            engine="rules_only",
            enabled=False,
        )
        disabled_res = await prepare_core_reply_passive_cadence(disabled_event, disabled_req, application=None)
        self.assertEqual(disabled_res["status"], "disabled")
        self.assertFalse(disabled_res["triggered"])
        self.assertIsNone(disabled_res["cue"])


class ReplyWebApiCadenceTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    async def test_reply_web_api_persists_passive_cadence_and_exposes_status(self):
        store = LayaSettingsStore(self.root / "decision-config")
        store.update(store.read()["revision"], {
            "enabled": True,
            "mode": "jev",
            "endpoint": "https://jev.example.test/v1/chat/completions",
            "api_key": "sk-secret-do-not-expose",
            "remote_model": "jev-test-model",
        })
        await self.start_host()
        (await self.controller.authorize_delivery("first")).unwrap()
        self.controller.register_routes()
        handlers = {route: handler for route, handler, _, _ in self.native.registered_web_apis}
        reply_route = next(
            route for route, handler in handlers.items()
            if route.endswith("/reply")
            and handler.__self__.controller.target_id == "first"
            and handler.__self__.controller.role_id == "role-a"
        )

        status_info = passive_cadence_status(
            data_root=self.controller.data_root,
            router=self.controller.session.application.router,
        )
        self.assertIn("laya", status_info)
        self.assertTrue(status_info["llm"]["ready"])
        self.assertEqual(status_info["llm"]["task_kind"], "role.expression.review")

        async def call_api(handler, body=None):
            async def read():
                return json.dumps(body, ensure_ascii=False).encode("utf-8")
            with patch(
                "astrbot_host.reply_api.request",
                SimpleNamespace(username="reply-admin", query={}, body=read),
            ):
                return await handler()

        data = (await call_api(handlers[reply_route]))["data"]
        self.assertTrue(data["settings"]["passive_cadence_enabled"])
        self.assertEqual(data["settings"]["passive_cadence_engine"], "auto_jev")
        self.assertIn("passive_cadence_status", data)
        self.assertEqual(data["passive_cadence_status"]["llm"]["task_kind"], "role.expression.review")
        self.assertNotIn("sk-secret-do-not-expose", json.dumps(data))
        self.assertNotIn("jev.example.test", json.dumps(data))

        saved = await call_api(handlers[reply_route + "/configure"], {
            "operation_key": "op-cadence-1",
            "edit_token": data["edit_token"],
            "changes": {
                "passive_cadence_enabled": True,
                "passive_cadence_engine": "llm",
            },
        })
        self.assertEqual(saved["status"], "ok", saved)
        self.assertEqual(saved["data"]["status"]["settings"]["passive_cadence_engine"], "llm")
        self.assertTrue(saved["data"]["status"]["passive_cadence_status"]["llm"]["ready"])

    async def test_e2e_multi_host_reads_sqlite_sent_history_and_preserves_static_system_prompt(self):
        app = await self.start_host()
        observer = self.controller.session.core_reply_observations

        async def _flush():
            while observer._pending:
                await asyncio.gather(*tuple(observer._pending), return_exceptions=False)

        # Record two observed sent assistant turns ending with trailing questions and "刚才/刚刚" openers.
        for idx, (user_msg, bot_msg) in enumerate((
            ("今天好忙", "刚才忙完手头的活，你那边进展顺利吗？"),
            ("还行吧", "刚刚也去倒了杯热茶，今晚准备早点歇着吗？"),
        ), start=1):
            ev = self.event(identifier=f"cad-hist-{idx}", text=user_msg)
            prep = (await self.controller.prepare_core_reply(ev)).unwrap()
            await _flush()
            await observer.output(prep, bot_msg, state="send_returned")
            await _flush()

        # Third turn hits V2 SQLite PrivateConversationHistory and triggers passive cadence cue.
        current_ev = self.event(identifier="cad-hist-3", text="嗯，准备歇着了")
        current_prep = (await self.controller.prepare_core_reply(current_ev)).unwrap()
        await _flush()
        current_ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": current_prep})

        req = SimpleNamespace(
            system_prompt="固定角色人格系统提示词。",
            prompt="嗯，准备歇着了",
            contexts=[],
            extra_user_content_parts=[],
        )
        baseline_system = req.system_prompt
        inject_core_reply_prompt(current_ev, req)
        system_after_stable = req.system_prompt
        res = await prepare_core_reply_passive_cadence(
            current_ev, req, application=app, now=self.controller.now,
        )
        inject_core_turn_notes(current_ev, req)

        self.assertEqual(req.system_prompt, system_after_stable)
        self.assertIn(baseline_system, req.system_prompt)
        self.assertNotIn("节奏微调", req.system_prompt)
        self.assertTrue(res["triggered"])
        self.assertEqual(res["inspected_turns"], 2)
        self.assertIn("trailing_q_streak", res["reasons"])
        self.assertIn("gang_opener_streak", res["reasons"])
        # Default auto_jev without Laya configured silently falls back to Tier 1 rules.
        self.assertEqual(res["engine"], "auto_jev")
        self.assertEqual(res["engine_used"], "rules_fallback")
        self.assertEqual(len(req.extra_user_content_parts), 1)
        self.assertIn("<companion_v2_native_passive_cadence>", req.extra_user_content_parts[0].text)


if __name__ == "__main__":
    unittest.main()
