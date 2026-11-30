"""Regression tests for pc-38: closing tag, group calibration, voice lang, exploration queries, harassment model_tag."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_closing import _apply_recorded_closing_marker, record_assistant_closing
from astrbot_host.harassment import HarassmentGuard
from companion_v2.agenda.planning_output import parse_output as parse_planning_output
from companion_v2.conversation import group_observation, private_closing
from companion_v2.conversation.text_processing import (
    extract_boundary_flag, has_closing_tag, strip_internal_expression_protocol,
)
from companion_v2.conversation.voice_markup import extract_voice_language
from companion_v2.conversation.voice_reply import (
    VoiceReplyPolicy, detected_speech_language, resolve_speech_language,
    separate_spoken, speech_candidates, speech_chunks,
)
from companion_v2.execution.models import TaskContext, encode, stamp
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.memory.group import hits as group_hits
from companion_v2.memory.reflection import MemoryReflection
from companion_v2.memory.reflection_output import (
    GROUP_REFLECTION_SCHEMA, REFLECTION_SCHEMA, _validate_group_calibration,
    parse_output as parse_reflection_output,
)
from companion_v2.proactive import exploration
from companion_v2.relationships import harassment
from companion_v2.storage.runtime import StorageRuntime
from tests.multi_host_support import MultiFixture
from tests.test_main_no_reply import ENTRY
from tests.test_management_access import INSTALLATION, NOW, ROLE, SCOPE


def _make_context():
    subject = SubjectRef(INSTALLATION, SubjectKind.HUMAN, "user-pc38")
    principal = AuthenticatedHostPrincipal(
        INSTALLATION, "host-a", "onebot", "native-user-pc38",
        bot_id=SCOPE.bot_id, account_id=SCOPE.account_id,
    )
    resolved = ResolvedIdentity(principal, subject, "binding-pc38", 1, 1)
    return TaskContext(resolved, RoleBinding(SCOPE, ROLE, 1), AudienceRef(SCOPE, (subject,)))


CONTEXT = _make_context()


class PrivateClosingTagTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="pc38-closing-", ignore_cleanup_errors=True)
        self.addCleanup(self.temporary.cleanup)
        self.runtime = StorageRuntime.open(
            data_root=Path(self.temporary.name) / "data",
            installation_id=INSTALLATION,
        )
        self.addCleanup(self.runtime.close)

    def test_closing_tag_stripping_and_deterministic_guardrails(self):
        # Poetic closing outside static token list works with <pc_closing/>, stripped before delivery.
        raw = "盖好被子，别踢被子啦。<pc_closing/>"
        self.assertTrue(has_closing_tag(raw))
        self.assertEqual(strip_internal_expression_protocol(raw), "盖好被子，别踢被子啦。")
        self.assertTrue(private_closing.role_closed(raw))
        # Without tag, static phrase list misses poetic closing.
        self.assertFalse(private_closing.role_closed("盖好被子，别踢被子啦。"))

        # Deterministic guardrail: question or request MUST ignore <pc_closing/>!
        for blocked in (
            "明天几点叫你起床？<pc_closing/>",
            "盖好被子，记得明天告诉我结果<pc_closing/>",
            ("今天聊了很多" * 30) + "<pc_closing/>",
        ):
            with self.subTest(blocked=blocked):
                self.assertFalse(private_closing.role_closed(blocked))

        # Code span example stays untouched.
        code_sample = "标签写法是 `<pc_closing/>` 哦"
        self.assertFalse(has_closing_tag(code_sample))
        self.assertEqual(strip_internal_expression_protocol(code_sample), code_sample)

    def test_recorded_closing_marker_suppresses_loop_and_keeps_user_side_deterministic(self):
        settings = private_closing.Settings()
        raw_reply = "盖好被子，别踢被子啦。<pc_closing/>"
        self.assertTrue(record_assistant_closing(self.runtime, CONTEXT, reply_text=raw_reply, at=NOW))
        # Question with closing tag is NEVER recorded.
        self.assertFalse(record_assistant_closing(
            self.runtime, CONTEXT, reply_text="明天要不要一起吃饭？<pc_closing/>", at=NOW,
        ))

        recent = [
            {"speaker": "user", "text": "困了准备躺下啦", "at": stamp(NOW - timedelta(seconds=30))},
            {"speaker": "assistant", "text": "盖好被子，别踢被子啦。", "at": stamp(NOW)},
        ]
        app = SimpleNamespace(runtime=self.runtime)
        marked = _apply_recorded_closing_marker(app, CONTEXT, recent)
        self.assertTrue(marked[-1].get("closing_tag"))

        # User sends a pure closing ("嗯嗯") -> suppressed cleanly!
        decision = private_closing.closing_decision(
            settings, marked, current_text="嗯嗯", at=NOW + timedelta(seconds=20),
        )
        self.assertTrue(decision["suppress_reply"])
        self.assertEqual(decision["reason"], "role_already_closed")

        # User asks a real question -> NEVER suppressed (user-side remains 100% deterministic)!
        question_decision = private_closing.closing_decision(
            settings, marked, current_text="对了明天要带伞吗？", at=NOW + timedelta(seconds=20),
        )
        self.assertFalse(question_decision["suppress_reply"])
        self.assertEqual(question_decision["reason"], "not_a_closing")


class GroupAtmosphereCalibrationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="pc38-group-", ignore_cleanup_errors=True)
        self.addCleanup(self.temporary.cleanup)
        self.runtime = StorageRuntime.open(
            data_root=Path(self.temporary.name) / "data",
            installation_id=INSTALLATION,
        )
        self.addCleanup(self.runtime.close)

    def test_group_reflection_schema_and_calibration_dampen_false_positives_safely(self):
        self.assertIn("atmosphere_calibration", GROUP_REFLECTION_SCHEMA["properties"])
        self.assertIn("safety_hit_verdicts", GROUP_REFLECTION_SCHEMA["properties"])

        # Seed false-positive joke_guard & high tension from game banter ("BOSS急了", "生气了哈哈").
        store = group_observation.GroupPresenceStore(self.runtime)
        owner = "group-owner-test"
        with self.runtime.transaction() as connection:
            store.write(connection, owner, group_observation.JOKE_KIND, {
                "objections": 3, "level": "blocked",
                "samples": ["生气了哈哈", "别闹了哈哈", "过分了这BOSS"],
                "updated_at": stamp(NOW),
            })
            store.write(connection, owner, group_observation.MOOD_KIND, {
                "mood_scores": {"tension": 20.0, "tease": 12.0, "banter": 4.0,
                                "serious": 0.0, "confession": 0.0, "dead_silence": 0.0},
                "top_mood": "tension", "social_tension": 23.96, "updated_at": stamp(NOW),
            })
            changes = group_observation.calibrate_atmosphere(
                store, connection, owner,
                joke_guard_false_positive=True, tension_false_positive=True,
                reason="群友在聊游戏BOSS与玩笑互怼，并非真实冲突", at=NOW + timedelta(minutes=5),
            )
        self.assertEqual(changes["joke_guard"], "reset_to_normal")
        self.assertEqual(changes["tension"], 5.0)
        joke = store.read(owner, group_observation.JOKE_KIND)
        mood = store.read(owner, group_observation.MOOD_KIND)
        self.assertEqual((joke["level"], joke["objections"]), ("normal", 0))
        self.assertEqual(mood["top_mood"], "tease")
        self.assertLess(mood["social_tension"], 10.0)

    def test_safety_hit_verdicts_whitelist_and_parse_output_compatibility(self):
        parsed = parse_reflection_output({
            "finish_reason": "stop",
            "text": encode({
                "summary": "群里只是游戏吐槽，已校准误报。",
                "proposals": [],
                "atmosphere_calibration": {
                    "joke_guard_false_positive": True,
                    "tension_false_positive": False,
                    "reason": "玩笑语境",
                },
                "safety_hit_verdicts": [
                    {"hit_id": "safety-allowed-1", "verdict": "false_positive", "reason": "讨论游戏兑换码"},
                    {"hit_id": "safety-injected-999", "verdict": "false_positive", "reason": "不在本批名单内"},
                ],
            }),
        })
        cal, verdicts = _validate_group_calibration(parsed, {"safety_hit_ids": ["safety-allowed-1"]})
        self.assertTrue(cal["joke_guard_false_positive"])
        self.assertEqual(len(verdicts), 1)
        self.assertEqual(verdicts[0]["hit_id"], "safety-allowed-1")
        self.assertEqual(verdicts[0]["verdict"], "false_positive")

    def test_group_and_private_reflection_requests_align_proposal_format_and_response_schema(self):
        reflection = object.__new__(MemoryReflection)
        reflection.runtime = self.runtime
        reflection.memory = SimpleNamespace(
            writer=SimpleNamespace(
                changes=lambda _ctx, limit=100: Outcome.success(()),
                sources=SimpleNamespace(publish=lambda _rec, observed_at=None: Outcome.success(True)),
                access=None,
            ),
            settings=None,
        )
        reflection.selection = SimpleNamespace(continuation_needed=lambda _ctx, _manifest: False)
        reflection.tasks = SimpleNamespace(now=lambda: NOW)

        group_scope = ScopeRef(
            INSTALLATION, "onebot", ScopeKind.GROUP, "group-pc38",
            SCOPE.bot_id, SCOPE.account_id, "conv-group-pc38", "sess-group-pc38",
        )
        group_context = TaskContext(
            CONTEXT.actor,
            RoleBinding(group_scope, ROLE, 1),
            AudienceRef(group_scope, (CONTEXT.actor.subject,)),
        )
        base_manifest = {
            "evidence": [], "facts": [], "pending": [],
            "start": stamp(NOW - timedelta(hours=1)), "end": stamp(NOW),
            "memory_sequence": 1, "remaining_sources": 0, "unavailable_sources": 0,
            "unexamined_fact_count": 0, "coverage": "complete",
            "role_instruction": "角色人设",
        }

        group_req = reflection._request(group_context, {"batch_id": "batch-group"}, dict(base_manifest))
        group_format = json.loads(next(
            m.payload for m in group_req.context.materials if m.purpose == "proposal_format"
        ))
        self.assertEqual(group_format, GROUP_REFLECTION_SCHEMA)
        self.assertEqual(json.loads(group_req.response_schema_json), GROUP_REFLECTION_SCHEMA)
        self.assertIn("atmosphere_calibration", group_format["properties"])
        self.assertIn("safety_hit_verdicts", group_format["properties"])

        private_req = reflection._request(CONTEXT, {"batch_id": "batch-private"}, dict(base_manifest))
        private_format = json.loads(next(
            m.payload for m in private_req.context.materials if m.purpose == "proposal_format"
        ))
        self.assertEqual(private_format, REFLECTION_SCHEMA)
        self.assertEqual(json.loads(private_req.response_schema_json), REFLECTION_SCHEMA)
        self.assertNotIn("atmosphere_calibration", private_format["properties"])
        self.assertNotIn("safety_hit_verdicts", private_format["properties"])


class VoiceLanguageTagTests(unittest.TestCase):
    def test_explicit_lang_attribute_disambiguates_pure_kanji_japanese(self):
        # Pure-Kanji Japanese without explicit lang defaults to Han -> "zh".
        self.assertEqual(detected_speech_language("大丈夫"), "zh")
        self.assertEqual(extract_voice_language(' lang="ja" '), "ja")
        self.assertEqual(extract_voice_language(" lang='en-US' "), "en")
        self.assertEqual(extract_voice_language(' lang="invalid" '), "")

        policy = VoiceReplyPolicy(generation_mode="model_tag", language="zh")
        # Supports both <pc_tts lang="ja"> and <pc_voice lang="ja">.
        for raw in ('<pc_tts lang="ja">大丈夫</pc_tts>', '<pc_voice lang="ja">無理</pc_voice>'):
            with self.subTest(raw=raw):
                visible, spans = separate_spoken(raw, policy)
                self.assertEqual(len(spans), 1)
                spoken = spans[0][1]
                self.assertEqual(detected_speech_language(spoken), "ja")
                candidates = speech_candidates(visible, (visible,), spans, policy)
                self.assertEqual(detected_speech_language(candidates[0]), "ja")
                chunks = speech_chunks(candidates[0], 200)
                self.assertEqual(detected_speech_language(chunks[0]), "ja")

        # Invalid or missing lang falls back deterministically to script detection.
        visible, spans = separate_spoken('<pc_tts lang="xx">おはよう</pc_tts>', policy)
        self.assertEqual(detected_speech_language(spans[0][1]), "ja")
        visible_en, spans_en = separate_spoken('<pc_voice>Good morning</pc_voice>', policy)
        self.assertEqual(detected_speech_language(spans_en[0][1]), "en")
        self.assertEqual(resolve_speech_language("大丈夫", "ja"), "ja")


class ExplorationPlannedQueriesTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="pc38-explore-", ignore_cleanup_errors=True)
        self.addCleanup(self.temporary.cleanup)
        self.runtime = StorageRuntime.open(
            data_root=Path(self.temporary.name) / "data",
            installation_id=INSTALLATION,
        )
        self.addCleanup(self.runtime.close)

    def test_calendar_plan_exploration_queries_scrub_pii_and_guide_build_queries(self):
        job = {
            "mode": "daily", "slot": "daily:UTC:2026-10-08",
            "at": NOW, "end": NOW + timedelta(hours=8),
            "settings": {"planning_max_items": 6, "planning_timezone": "UTC"},
            "goal_refs": {}, "calendar_refs": {}, "existing": set(), "material": {"calendar": ()},
        }
        sink = []
        parse_planning_output(json.dumps({
            "items": [],
            "exploration_queries": [
                "科目二 倒车入库 考前注意事项",
                "联系 13812345678 预约驾校",          # phone -> MUST be stripped!
                "发邮件到 user@example.com 咨询",     # email -> MUST be stripped!
                "sk-1234567890abcdefghijklmnop 密钥",  # secret -> MUST be stripped!
            ],
        }, ensure_ascii=False), job, exploration_queries=sink)
        self.assertEqual(sink, ["科目二 倒车入库 考前注意事项"])

        with self.runtime.transaction() as connection:
            exploration.store_planned_queries(connection, CONTEXT, sink, at=NOW)
        fresh = exploration.read_planned_queries(self.runtime, CONTEXT, at=NOW + timedelta(hours=2))
        self.assertEqual(fresh, ("科目二 倒车入库 考前注意事项",))
        expired = exploration.read_planned_queries(self.runtime, CONTEXT, at=NOW + timedelta(days=10))
        self.assertEqual(expired, ())

        goal = {
            "goal_id": "g1", "kind": "event_preparation", "label": "考驾照",
            "interests": ("摄影",),
        }
        queries = exploration.build_queries(goal, planned_queries=fresh)
        self.assertEqual(queries[0], "科目二 倒车入库 考前注意事项")
        self.assertLessEqual(len(queries), exploration.MAX_QUERIES)
        # Fallback when planned_queries is empty stays deterministic.
        fallback = exploration.build_queries(goal)
        self.assertTrue(any("考驾照" in q for q in fallback))


class HarassmentModelTagTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="pc38-harassment-", ignore_cleanup_errors=True)
        self.addCleanup(self.temporary.cleanup)
        self.runtime = StorageRuntime.open(
            data_root=Path(self.temporary.name) / "data",
            installation_id=INSTALLATION,
        )
        self.addCleanup(self.runtime.close)

    def test_boundary_flag_extraction_redaction_and_model_tag_ladder(self):
        raw = '请尊重边界，我不想继续这个话题。<pc_boundary_flag reason="持续越界试探 sk-ABCDEF1234567890ABCDEF123456"/>'
        clean, flag = extract_boundary_flag(raw)
        self.assertEqual(clean, "请尊重边界，我不想继续这个话题。")
        self.assertIsNotNone(flag)
        self.assertNotIn("sk-ABCDEF", flag["reason"])
        self.assertEqual(strip_internal_expression_protocol(raw), "请尊重边界，我不想继续这个话题。")

        guard = HarassmentGuard()
        # Disabled by default (enabled=False, model_tag_enabled=False) -> no-op.
        self.assertEqual(HarassmentGuard.model_tag_instruction(self.runtime), "")
        res_off = guard.record_model_tag(
            self.runtime, scope="private:1", user_id="u1", reason="试探", now=1000.0,
        )
        self.assertFalse(res_off["recorded"])

        # Enable harassment + model_tag_enabled in dry_run=True -> audits without blocking.
        harassment.save_settings(self.runtime, {
            "enabled": True, "model_tag_enabled": True, "dry_run": True,
            "keywords_strong": "拉黑测试强词",
        })
        self.assertIn("<pc_boundary_flag", HarassmentGuard.model_tag_instruction(self.runtime))
        res_dry = guard.record_model_tag(
            self.runtime, scope="private:1", user_id="u1", reason="多次无视拒绝", now=1010.0,
        )
        self.assertTrue(res_dry["recorded"])
        self.assertTrue(res_dry["dry_run"])
        self.assertFalse(res_dry["blocked"])
        self.assertEqual(res_dry["reasons"], ("model_tag",))

        # Switch dry_run=False -> feeds existing cooldown/block ladder while keeping deterministic check intact!
        harassment.save_settings(self.runtime, {"dry_run": False})
        res_live = guard.record_model_tag(
            self.runtime, scope="private:1", user_id="u1", reason="再次越界", now=1020.0,
        )
        self.assertTrue(res_live["recorded"])
        self.assertTrue(res_live["blocked"])
        self.assertEqual(res_live["action"], "block")  # strike 2 -> strike_block_at=2

        # Pre-LLM deterministic strong-keyword check remains 100% deterministic for another user.
        det = guard.check(self.runtime, scope="private:1", user_id="u2", text="拉黑测试强词", now=1030.0)
        self.assertTrue(det["blocked"])
        self.assertIn("keyword", det["reasons"])


class OnLlmResponseTagStrippingTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = await self.start_host()
        self.plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        self.plugin.staging = self.controller
        self.observer = self.controller.session.core_reply_observations

    async def test_on_llm_response_strips_invisible_tags_before_voice_and_history_and_guards_tool_turns(self):
        from astrbot.core.message.components import Plain
        from astrbot.core.message.message_event_result import MessageChain

        harassment.save_settings(self.app.runtime, {
            "enabled": True, "model_tag_enabled": True, "dry_run": True,
        })

        # 1. Intermediate tool-call turn must strip tags without recording closing or harassment strikes.
        event_tool = self.event(identifier="pc38-tool-turn", text="晚安")
        prepared_tool = (await self.controller.prepare_core_reply(event_tool)).unwrap()
        event_tool.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prepared_tool})
        tool_raw = '查一下日程。<pc_closing/><pc_boundary_flag reason="中间轮测试"/>'
        tool_resp = SimpleNamespace(
            role="assistant", is_chunk=False, tools_call_name=["agenda.list"],
            completion_text=tool_raw, result_chain=MessageChain([Plain(tool_raw)]),
        )
        await self.plugin.observe_companion_model_session(event_tool, tool_resp)
        self.assertEqual(tool_resp.completion_text, "查一下日程。")
        self.assertEqual(tool_resp.result_chain.chain[0].text, "查一下日程。")
        self.assertEqual(
            self.app.runtime.read_all(
                "SELECT key FROM runtime_metadata WHERE key LIKE 'conversation.private_closing.tag.v1:%'", (),
            ),
            (),
        )
        self.assertEqual(harassment.audit(self.app.runtime), [])

        # 2. Final private reply strips tags BEFORE observe_core_voice_response & observer.output,
        # while preserving <pc_tts lang="ja"> voice capture and recording closing + model_tag!
        event_final = self.event(identifier="pc38-final-turn", text="晚安")
        prepared_final = (await self.controller.prepare_core_reply(event_final)).unwrap()
        prepared_final["voice_reply_policy"] = VoiceReplyPolicy(generation_mode="model_tag", language="zh")
        core_state = {"prepared": prepared_final}
        event_final.set_extra(CORE_REPLY_CONTEXT_EXTRA, core_state)
        observed_outputs = []
        orig_output = self.observer.output
        def _spy_output(prepared, text, *args, **kwargs):
            observed_outputs.append(text)
            return orig_output(prepared, text, *args, **kwargs)
        self.observer.output = _spy_output

        final_raw = '<pc_tts lang="ja">大丈夫</pc_tts> 盖好被子啦。<pc_closing/><pc_boundary_flag reason="持续试探"/>'
        final_resp = SimpleNamespace(
            role="assistant", is_chunk=False, tools_call_name=(),
            completion_text=final_raw, result_chain=MessageChain([Plain(final_raw)]),
        )
        await self.plugin.observe_companion_model_session(event_final, final_resp)
        while self.observer._pending:
            import asyncio
            await asyncio.gather(*tuple(self.observer._pending), return_exceptions=False)
        self.assertNotIn("<pc_closing", final_resp.completion_text)
        self.assertNotIn("<pc_boundary_flag", final_resp.completion_text)
        self.assertTrue(all(
            "<pc_closing" not in getattr(p, "text", "") and "<pc_boundary_flag" not in getattr(p, "text", "")
            for p in final_resp.result_chain.chain
        ))
        voice_authored = core_state.get("_voice_authored")
        self.assertIsNotNone(voice_authored)
        self.assertNotIn("<pc_closing", voice_authored["visible"])
        self.assertNotIn("<pc_boundary_flag", voice_authored["visible"])
        self.assertEqual(detected_speech_language(voice_authored["spans"][0][1]), "ja")
        self.assertEqual(len(observed_outputs), 1)
        self.assertIn("盖好被子啦", observed_outputs[0])
        self.assertNotIn("<pc_closing", observed_outputs[0])
        self.assertNotIn("<pc_boundary_flag", observed_outputs[0])
        marked = _apply_recorded_closing_marker(
            self.app, prepared_final["context"],
            [{"speaker": "assistant", "text": "大丈夫 盖好被子啦。"}],
        )
        self.assertTrue(marked[-1].get("closing_tag"))
        audit = harassment.audit(self.app.runtime)
        self.assertEqual(len(audit), 1)
        self.assertIn("model_tag", audit[0]["reasons"])

        # 3. Group reply with stray invisible tags strips them cleanly without recording private markers.
        event_group = self.event(identifier="pc38-group-turn", text="晚安")
        event_group.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {**prepared_final, "channel": "group"}})
        group_raw = '群里晚安啦。<pc_closing/><pc_boundary_flag reason="群内误吐"/>'
        group_resp = SimpleNamespace(
            role="assistant", is_chunk=False, tools_call_name=(),
            completion_text=group_raw, result_chain=MessageChain([Plain(group_raw)]),
        )
        await self.plugin.observe_companion_model_session(event_group, group_resp)
        self.assertEqual(group_resp.completion_text, "群里晚安啦。")
        self.assertEqual(group_resp.result_chain.chain[0].text, "群里晚安啦。")
        self.assertEqual(len(harassment.audit(self.app.runtime)), 1)


if __name__ == "__main__":
    unittest.main()
