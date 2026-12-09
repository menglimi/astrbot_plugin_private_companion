"""End-to-end verification for core reply prompt denoising, Zone B/C integrity, and KV-cache invariance."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
from types import SimpleNamespace as NS
import unittest

from astrbot.core.agent.message import Message, TextPart
try:
    from astrbot.core.agent.message import dump_messages_with_checkpoints
except ImportError:
    from astrbot.core.agent.message import dump_messages as dump_messages_with_checkpoints

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA, inject_core_reply_prompt
from astrbot_host.core_reply_context import (
    GROUP_INSTRUCTION,
    SENT_CONTINUATION_INSTRUCTION,
    _ensure_daily_pin_cache,
    _window_static_contract_features,
)
from astrbot_host.core_reply_image_prompt import (
    _identity_reference_guidance_static,
    inject_core_image_prompt,
)
from astrbot_host.core_reply_perception import (
    SLIM_CONTINUOUS_SCHEDULE_RULE,
    SLIM_EMBODIED_PROSE_STATE_RULE,
    SLIM_EXPRESSION_STYLE_RULE,
    SLIM_GROUP_BEHAVIOR_RULE,
    SLIM_GROUP_PARTICIPATION_RULES,
    SLIM_ORCHESTRATED_SCHEDULE_RULE,
    SLIM_PRIVATE_REPLY_INSTRUCTION,
    _EMOJI_EXPRESSION_INSTRUCTION,
    build_static_contract,
    inject_core_reply_perception_context,
    inject_core_reply_perception_policy,
    rewrite_core_reply_video_state,
)
from astrbot_host.core_reply_tools import (
    LEAN_GROUP_INSTRUCTION,
    TOOL_INSTRUCTION,
    group_profile_mounts_behavior_tools,
)
from astrbot_host.core_reply_voice import voice_prompt_instruction
from astrbot_host.core_reply_zone_c_delta import (
    ZoneCStateFingerprintTracker,
    _extract_compact_facts,
    apply_zone_c_state_delta,
    render_companion_scene,
)
from companion_v2.agenda.calendar_prompt import (
    CONTINUOUS_SCHEDULE_RULES,
    ORCHESTRATED_SCHEDULE_RULES,
)
from companion_v2.conversation.behavior.prompts import INSTRUCTION as GROUP_BEHAVIOR_INSTRUCTION
from companion_v2.conversation.humanized_expression import DEFAULT_PROMPT as HUMANIZED_DEFAULT_PROMPT
from companion_v2.conversation.private_reply_context import INSTRUCTION as PRIVATE_REPLY_INSTRUCTION
from companion_v2.conversation.state_context import FEELING_ONLY_STATE_INSTRUCTION
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.foundation.refs import ScopeKind
from companion_v2.relationships.affect_dynamics import InteractionDynamics
from companion_v2.relationships.reply_temperature import (
    project_reply_temperature,
    render_reply_temperature_hint,
)
from companion_v2.role_work.state.cycle_prompts import INSTRUCTION as CYCLE_INSTRUCTION
from companion_v2.role_work.state.humanized import BAND_INSTRUCTION as STATE_BAND_INSTRUCTION
from companion_v2.role_work.state.mood.prompts import REPLY as MOOD_REPLY_INSTRUCTION
from companion_v2.role_work.state.service import INSTRUCTION as STATE_INSTRUCTION
from companion_v2.system_prompts import catalog


_HEX8_FP_RE = re.compile(r'"fp"\s*:\s*"[0-9a-f]{8}"')
_FLAGSHIP_PERSONA_CHARS = 9824


class _Event:
    def __init__(self, umo: str = "aiocqhttp:FriendMessage:u_kazusa"):
        self.extra: dict = {}
        self.unified_msg_origin = umo

    def get_extra(self, key, default=None):
        return self.extra.get(key, default)

    def set_extra(self, key, value):
        self.extra[key] = value


def _flagship_persona_prompt() -> str:
    seed = (
        "你是冬马和纱，维也纳音乐学院钢琴系学生。外表清冷寡言、不善客套寒暄，"
        "面对熟悉与真正信赖的人时会露出笨拙却专注的在意，说话简练利落、带着真实音乐生的骄傲与克制。"
    )
    repeats = (_FLAGSHIP_PERSONA_CHARS // len(seed)) + 2
    return (seed * repeats)[:_FLAGSHIP_PERSONA_CHARS]


class CoreReplyDenoiseAndZoneCIntegrityTests(unittest.IsolatedAsyncioTestCase):
    async def test_seven_consecutive_ephemeral_turns_emit_zero_ghost_hashes_in_structured_and_embodied_modes(self):
        base_now = datetime(2026, 12, 9, 13, 0, tzinfo=timezone.utc)
        long_embodied = (
            "此刻精神还不错，刚在琴房练完勃拉姆斯间奏曲，右手腕和指尖还有一点微酸，心绪平静放松"
        )
        self.assertGreater(len(long_embodied), 24)

        for mode in ("structured", "embodied_prose"):
            with self.subTest(mode=mode):
                app = NS(
                    tasks=NS(now=lambda: base_now),
                    messages=None,
                )
                _ensure_daily_pin_cache(app)
                ctx = NS(
                    key=f"role:kazusa:{mode}",
                    scope=NS(
                        kind=ScopeKind.PRIVATE,
                        platform="aiocqhttp",
                        conversation_id=f"astrbot-conversation:cid-{mode}",
                    ),
                )
                persisted_contexts: list[dict] = []
                system_hashes: list[str] = []

                for turn_idx in range(1, 8):
                    turn_now = base_now + timedelta(minutes=turn_idx * 3)
                    app.tasks = NS(now=lambda t=turn_now: t)
                    role_content = (
                        {
                            "projection_style": "embodied_prose",
                            "simulation": {"embodied_prose": long_embodied},
                            "calendar": {
                                "items": [
                                    {"start": "21:30", "title": "泡红茶翻看乐谱笔记"},
                                ]
                            },
                        }
                        if mode == "embodied_prose"
                        else {
                            "mood": "平静专注",
                            "energy": 78,
                            "busy": "刚合上琴谱休息",
                        }
                    )
                    blocks = (
                        {
                            "title": "角色当前状态",
                            "instruction": STATE_INSTRUCTION,
                            "materials": [{"kind": "role_state", "content": role_content}],
                        },
                        {
                            "title": "角色生活",
                            "instruction": "生活参考",
                            "materials": [
                                {
                                    "kind": "role_life",
                                    "content": {
                                        "summary": "傍晚在琴房顺完第三乐章",
                                        "captured_at": turn_now.isoformat(),
                                    },
                                }
                            ],
                        },
                        {
                            "title": "角色近期阅读书目",
                            "instruction": "阅读参考",
                            "materials": [
                                {
                                    "kind": "reading",
                                    "content": {"book_title": "论音乐的美", "progress": "62%"},
                                }
                            ],
                        },
                        {
                            "title": "相处背景",
                            "instruction": catalog.RELATIONSHIP_INSTRUCTION,
                            "materials": [
                                {
                                    "kind": "relationship",
                                    "content": {"summary": "彼此熟悉信赖，习惯深夜聊曲目"},
                                }
                            ],
                        },
                        {
                            "title": "当前私聊记忆",
                            "instruction": catalog.MEMORY_INSTRUCTION,
                            "materials": [
                                {
                                    "kind": "memory",
                                    "content": {"summary": f"第{turn_idx}轮关联记忆：对方偏爱热拿铁"},
                                }
                            ],
                        },
                    )
                    features = {
                        "state_projection_embodied_prose": mode == "embodied_prose",
                        "role_state": mode != "embodied_prose",
                        "state_band": mode != "embodied_prose",
                        "mood": mode != "embodied_prose",
                        "cycle": False,
                        "schedule_orchestrated": True,
                        "schedule_continuous": False,
                        "health": False,
                        "phone": False,
                        "location": False,
                        "device": False,
                        "desktop_presence": False,
                        "desktop_live_capture": False,
                    }
                    prepared = {
                        "context": ctx,
                        "turn_id": f"turn-{mode}-{turn_idx}",
                        "channel": "private",
                        "perception_options": (True, True, True),
                        "static_contract_features": features,
                        "prompt_instruction": "bg",
                        "prompt_context_instruction": "bg",
                        "prompt_context_blocks": blocks,
                        "perception_context": json.dumps(
                            {
                                "local_calendar_context": {
                                    "local_date": "2026-12-09",
                                    "weekday": "周三",
                                    "local_time": f"21:{10 + turn_idx:02d}",
                                    "period": "夜间",
                                    "timezone": "Asia/Shanghai",
                                },
                                "today_outfit": {"name": "深灰针织毛衣配黑色长裤"},
                            },
                            ensure_ascii=False,
                        ),
                    }
                    ev = _Event()
                    ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prepared, "application": app})
                    req = NS(
                        system_prompt=_flagship_persona_prompt(),
                        prompt=f"第{turn_idx}轮：在忙什么？",
                        contexts=list(persisted_contexts),
                        conversation=NS(cid=f"cid-{mode}"),
                        extra_user_content_parts=[],
                        image_urls=[],
                        audio_urls=[],
                        func_tool=None,
                    )

                    inject_core_reply_perception_policy(ev, req)
                    inject_core_reply_prompt(ev, req)
                    await inject_core_reply_perception_context(ev, req, application=app)

                    system_hashes.append(hashlib.sha256(req.system_prompt.encode("utf-8")).hexdigest())
                    self.assertEqual(len(req.extra_user_content_parts), 1)
                    zone_c_part = req.extra_user_content_parts[0]
                    self.assertTrue(zone_c_part._no_save)
                    zone_c_text = zone_c_part.text

                    # Simulate AstrBot history persistence: .mark_as_temp() parts never enter contexts.
                    user_msg = Message.model_validate(
                        {"role": "user", "content": [TextPart(text=req.prompt), zone_c_part]}
                    )
                    dumped = dump_messages_with_checkpoints([user_msg])[0]
                    self.assertEqual(dumped["content"], [{"type": "text", "text": req.prompt}])
                    persisted_contexts.append({"role": "user", "content": req.prompt})
                    persisted_contexts.append({"role": "assistant", "content": f"第{turn_idx}轮回复"})

                    # ZERO ghost SHA-256 hashes or orphan P-frame elisions on ANY turn 1..7!
                    self.assertNotIn("state_unchanged", zone_c_text)
                    self.assertNotIn("static_unchanged_since", zone_c_text)
                    self.assertNotIn("delta_since", zone_c_text)
                    self.assertIsNone(_HEX8_FP_RE.search(zone_c_text))
                    self.assertNotIn("chat_route", zone_c_text)
                    self.assertNotIn("tts_route", zone_c_text)

                    if mode == "embodied_prose":
                        # Slow background is pinned in Zone B system_prompt and omitted from Zone C.
                        self.assertIn("【今日定锚背景】", req.system_prompt)
                        self.assertIn("论音乐的美", req.system_prompt)
                        self.assertIn("深灰针织毛衣配黑色长裤", req.system_prompt)
                        self.assertTrue(zone_c_text.startswith("<companion_scene>\n"))
                        self.assertTrue(zone_c_text.endswith("\n</companion_scene>"))
                        self.assertIn("[此刻时空]", zone_c_text)
                        self.assertIn("[身心体感]", zone_c_text)
                        self.assertIn("[今日日程] 21:30 泡红茶翻看乐谱笔记", zone_c_text)
                        self.assertIn(long_embodied, zone_c_text)
                        self.assertIn(f"第{turn_idx}轮关联记忆", zone_c_text)
                        self.assertNotIn("论音乐的美", zone_c_text)
                        self.assertLess(len(zone_c_text), 420)
                    else:
                        # Classic structured mode keeps <companion_v2_context> and full state visibility across all 7 turns.
                        self.assertTrue(zone_c_text.startswith("<companion_v2_context>\n"))
                        self.assertIn("平静专注", zone_c_text)
                        self.assertIn("傍晚在琴房顺完第三乐章", zone_c_text)

                # System prompt prefix (Zone A + Zone B) is 100% byte-identical across all 7 turns!
                self.assertEqual(len(set(system_hashes)), 1)

    def test_extract_compact_facts_never_truncates_or_drops_embodied_prose(self):
        somatic_38 = "此刻精神还不错，指尖练完琴还有点微酸，心绪平静放松，正靠在琴房窗边喝温水。"
        somatic_92 = (
            "深夜练完肖邦叙事曲后肩膀有些沉，耳朵里还留着尾音的回响，不想说太长的话，"
            "只想安安静静听对方讲几句日常琐事。"
        )
        for phrase in (somatic_38, somatic_92):
            payload = {
                "state": "saved",
                "projection_style": "embodied_prose",
                "source_id": "role-state-current",
                "simulation": {
                    "embodied_prose": phrase,
                    "values": {"energy": 68},
                },
            }
            facts = _extract_compact_facts(payload)
            self.assertEqual(facts.get("embodied_prose"), phrase)

        tracker = ZoneCStateFingerprintTracker()
        now = datetime(2026, 12, 9, 13, 0, tzinfo=timezone.utc)
        details = {
            "companion_background": {
                "sections": [
                    {
                        "title": "角色当前状态",
                        "materials": [{"kind": "role_state", "content": {"simulation": {"embodied_prose": somatic_38}, "pad": "背景" * 40}}],
                    }
                ]
            }
        }
        tracker.slim_details(
            details, window_key="w-persisted", conversation_cid="c1", turn_ref="t1",
            host_history_len=2, now=now, persisted_in_history=True,
        )
        out2, m2 = tracker.slim_details(
            details, window_key="w-persisted", conversation_cid="c1", turn_ref="t2",
            host_history_len=4, now=now + timedelta(minutes=2), persisted_in_history=True,
        )
        self.assertEqual(m2["mode"], "delta")
        self.assertEqual(out2["state_unchanged"]["refs"]["角色当前状态"]["embodied_prose"], somatic_38)

    def test_channel_isolation_state_style_and_schedule_mutual_exclusion_gating(self):
        at = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)

        # 1. Group chat NEVER receives PRIVATE_REPLY_INSTRUCTION or SLIM_PRIVATE_REPLY_INSTRUCTION.
        grp_event = _Event("aiocqhttp:GroupMessage:g_100")
        grp_ctx = NS(scope=NS(kind=ScopeKind.GROUP, platform="aiocqhttp"))
        grp_event.set_extra(
            CORE_REPLY_CONTEXT_EXTRA,
            {"prepared": {"context": grp_ctx, "channel": "group"}},
        )
        grp_req = NS(system_prompt="基础群聊人设")
        inject_core_reply_perception_policy(grp_event, grp_req)
        self.assertNotIn(PRIVATE_REPLY_INSTRUCTION, grp_req.system_prompt)
        self.assertNotIn(SLIM_PRIVATE_REPLY_INSTRUCTION, grp_req.system_prompt)
        self.assertNotIn("private_reply_context", grp_req.system_prompt)

        priv_event = _Event("aiocqhttp:FriendMessage:u_100")
        priv_ctx = NS(scope=NS(kind=ScopeKind.PRIVATE, platform="aiocqhttp"))
        priv_event.set_extra(
            CORE_REPLY_CONTEXT_EXTRA,
            {"prepared": {"context": priv_ctx, "channel": "private"}},
        )
        priv_req = NS(system_prompt="基础私聊人设")
        inject_core_reply_perception_policy(priv_event, priv_req)
        self.assertIn(SLIM_PRIVATE_REPLY_INSTRUCTION, priv_req.system_prompt)

        # 2. _window_static_contract_features + build_static_contract strictly separates structured vs embodied_prose
        #    and orchestrated vs continuous schedule rules.
        def _make_app(proj_style: str, sched_mode: str, group_profile: str = "lean"):
            role_state_ctx = NS(
                service=NS(
                    settings=lambda _ctx: (
                        {
                            "enabled": True,
                            "reply_state_intensity": 100,
                            "reply_state_injection_mode": "full",
                            "state_projection_style": proj_style,
                            "mood_enabled": True,
                            "cycle_enabled": True,
                            "reply_cycle_hint_mode": "default",
                            "calendar_enabled": True,
                            "schedule_simulation_mode": sched_mode,
                        },
                        None,
                    )
                )
            )
            from companion_v2.conversation.reply_settings import GROUP as REPLY_SETTINGS_GROUP

            reply_settings = NS(
                snapshot=lambda _actor, _ctx, _at: NS(
                    values={REPLY_SETTINGS_GROUP + ".group_tool_profile": group_profile}
                )
            )
            return NS(
                runtime=object(),
                messages=NS(
                    role_state_context=role_state_ctx,
                    expression_style_context=None,
                    proactive_inspirations=None,
                    relationship_context=object(),
                    role_growth_context=None,
                    role_self_review_context=None,
                    open_items_context=None,
                    life_context=None,
                    memory_context=None,
                    knowledge_context=None,
                    member_clue_context=None,
                    cross_window_awareness=None,
                ),
                reply_settings=reply_settings,
                background_history=None,
                memory=None,
            )

        perc_settings = {
            "current_time_enabled": True,
            "calendar_enabled": True,
            "almanac_enabled": False,
            "health_enabled": False,
        }

        # Agile embodied_prose + continuous schedule:
        agile_app = _make_app("embodied_prose", "continuous")
        agile_features = _window_static_contract_features(agile_app, priv_ctx, perc_settings, at)
        self.assertTrue(agile_features["state_projection_embodied_prose"])
        self.assertFalse(agile_features["role_state"])
        self.assertFalse(agile_features["mood"])
        self.assertFalse(agile_features["state_band"])
        self.assertFalse(agile_features["cycle"])
        self.assertTrue(agile_features["schedule_continuous"])
        self.assertFalse(agile_features["schedule_orchestrated"])

        agile_contract, agile_hoisted, _ = build_static_contract(ScopeKind.PRIVATE, agile_features)
        self.assertIn(SLIM_EMBODIED_PROSE_STATE_RULE, agile_contract)
        self.assertNotIn(STATE_INSTRUCTION, agile_contract)
        self.assertNotIn(FEELING_ONLY_STATE_INSTRUCTION, agile_contract)
        self.assertNotIn(MOOD_REPLY_INSTRUCTION, agile_contract)
        self.assertNotIn(STATE_BAND_INSTRUCTION, agile_contract)
        self.assertNotIn(CYCLE_INSTRUCTION, agile_contract)
        self.assertIn(SLIM_CONTINUOUS_SCHEDULE_RULE, agile_contract)
        self.assertNotIn(SLIM_ORCHESTRATED_SCHEDULE_RULE, agile_contract)
        self.assertNotIn(ORCHESTRATED_SCHEDULE_RULES, agile_contract)
        # Hoisted set still strips any legacy state/schedule text from Zone C:
        self.assertIn(STATE_INSTRUCTION, agile_hoisted)
        self.assertIn(CONTINUOUS_SCHEDULE_RULES, agile_hoisted)

        # Classic structured + orchestrated schedule:
        classic_app = _make_app("structured", "orchestrated")
        classic_features = _window_static_contract_features(classic_app, priv_ctx, perc_settings, at)
        self.assertFalse(classic_features["state_projection_embodied_prose"])
        self.assertTrue(classic_features["role_state"])
        self.assertTrue(classic_features["mood"])
        self.assertTrue(classic_features["state_band"])
        self.assertTrue(classic_features["schedule_orchestrated"])
        self.assertFalse(classic_features["schedule_continuous"])

        classic_contract, _, _ = build_static_contract(ScopeKind.PRIVATE, classic_features)
        self.assertIn(STATE_INSTRUCTION, classic_contract)
        self.assertIn(MOOD_REPLY_INSTRUCTION, classic_contract)
        self.assertIn(STATE_BAND_INSTRUCTION, classic_contract)
        self.assertNotIn(SLIM_EMBODIED_PROSE_STATE_RULE, classic_contract)
        self.assertIn(SLIM_ORCHESTRATED_SCHEDULE_RULE, classic_contract)
        self.assertNotIn(SLIM_CONTINUOUS_SCHEDULE_RULE, classic_contract)
        self.assertNotIn(CONTINUOUS_SCHEDULE_RULES, classic_contract)

        # Mutual exclusion holds even if both schedule booleans are passed True simultaneously:
        both_sched_contract, _, _ = build_static_contract(
            ScopeKind.PRIVATE,
            {"schedule_orchestrated": True, "schedule_continuous": True},
        )
        self.assertIn(SLIM_CONTINUOUS_SCHEDULE_RULE, both_sched_contract)
        self.assertNotIn(SLIM_ORCHESTRATED_SCHEDULE_RULE, both_sched_contract)

        # 3. Group behavior tools gating: omitted in lean, included in standard/full.
        self.assertFalse(group_profile_mounts_behavior_tools("lean"))
        self.assertFalse(group_profile_mounts_behavior_tools("none"))
        self.assertTrue(group_profile_mounts_behavior_tools("standard"))
        self.assertTrue(group_profile_mounts_behavior_tools("full"))

        lean_grp_features = _window_static_contract_features(
            _make_app("embodied_prose", "orchestrated", group_profile="lean"),
            grp_ctx,
            perc_settings,
            at,
        )
        self.assertFalse(lean_grp_features["group_behavior_tools"])
        lean_grp_contract, _, _ = build_static_contract(ScopeKind.GROUP, lean_grp_features)
        self.assertNotIn(SLIM_GROUP_BEHAVIOR_RULE, lean_grp_contract)
        self.assertNotIn(GROUP_BEHAVIOR_INSTRUCTION, lean_grp_contract)

        std_grp_features = _window_static_contract_features(
            _make_app("embodied_prose", "orchestrated", group_profile="standard"),
            grp_ctx,
            perc_settings,
            at,
        )
        self.assertTrue(std_grp_features["group_behavior_tools"])
        std_grp_contract, std_grp_hoisted, _ = build_static_contract(ScopeKind.GROUP, std_grp_features)
        self.assertIn(SLIM_GROUP_BEHAVIOR_RULE, std_grp_contract)
        self.assertIn(GROUP_BEHAVIOR_INSTRUCTION, std_grp_hoisted)

    def test_zone_a_persona_weight_exceeds_80_percent_and_eliminates_ops_white_bear_and_overstepping(self):
        persona = _flagship_persona_prompt()
        self.assertEqual(len(persona), _FLAGSHIP_PERSONA_CHARS)

        voice_policy = VoiceReplyPolicy(
            generation_mode="model_tag",
            language="zh",
            direction_mode="fishaudio",
        )
        voice_block = voice_prompt_instruction(
            voice_policy,
            catalog.S3_PRO_DIRECTION,
            catalog.VOICE_RULES,
            singsing=False,
        )
        from companion_v2.conversation.media.output_settings import DEFAULTS as IMAGE_DEFAULTS

        img_req = NS(system_prompt="")
        img_session = NS(
            state={},
            prepared={"native_input": NS(text="你好")},
            application=NS(native_tool_port=None, messages=NS(reference_materials=None)),
            context=NS(),
        )
        inject_core_image_prompt(
            img_session,
            img_req,
            (NS(spec=NS(action="image.edit")),),
            dict(IMAGE_DEFAULTS),
        )
        image_block = img_req.system_prompt.strip()
        # Verify deduplicated image reference guidance eliminated the 3x-4x repeated 1,488-char block down to 385 chars (-74%)!
        self.assertLess(len(_identity_reference_guidance_static(4)), 400)
        self.assertLess(len(image_block), 1650)
        self.assertEqual(image_block.count("reference_indices=[]"), 2)

        # Measure active Private Zone A (perception charter + policy + static contract + tools + voice).
        priv_features = {
            "state_projection_embodied_prose": True,
            "role_state": False,
            "mood": False,
            "state_band": False,
            "cycle": False,
            "almanac": False,
            "schedule_orchestrated": True,
            "schedule_continuous": False,
            "health": False,
            "phone": False,
            "location": False,
            "device": False,
            "desktop_presence": False,
            "desktop_live_capture": False,
            "legacy_memory": False,
        }
        priv_ev = _Event()
        priv_ev.set_extra(
            CORE_REPLY_CONTEXT_EXTRA,
            {
                "prepared": {
                    "context": NS(scope=NS(kind=ScopeKind.PRIVATE, platform="aiocqhttp")),
                    "channel": "private",
                    "static_contract_features": priv_features,
                }
            },
        )
        priv_req = NS(system_prompt=persona)
        inject_core_reply_perception_policy(priv_ev, priv_req)
        priv_total_chat_voice = (
            priv_req.system_prompt
            + "\n\n"
            + TOOL_INSTRUCTION
            + "\n\n"
            + voice_block
        )
        priv_plugin_chars = len(priv_total_chat_voice) - len(persona)
        priv_persona_weight = len(persona) / len(priv_total_chat_voice)
        self.assertLess(priv_plugin_chars, 2300, f"Private Zone A too large: {priv_plugin_chars} chars")
        self.assertGreaterEqual(priv_persona_weight, 0.81)

        # Measure active Group Zone A (perception charter + policy + group contract + lean tools + voice).
        grp_features = {
            **priv_features,
            "group_core": True,
            "private_group_context": True,
            "group_behavior_tools": False,
        }
        grp_ev = _Event("aiocqhttp:GroupMessage:g_200")
        grp_ev.set_extra(
            CORE_REPLY_CONTEXT_EXTRA,
            {
                "prepared": {
                    "context": NS(scope=NS(kind=ScopeKind.GROUP, platform="aiocqhttp")),
                    "channel": "group",
                    "static_contract_features": grp_features,
                }
            },
        )
        grp_req = NS(system_prompt=persona)
        inject_core_reply_perception_policy(grp_ev, grp_req)
        grp_total_chat_voice = (
            grp_req.system_prompt
            + "\n\n"
            + LEAN_GROUP_INSTRUCTION
            + "\n\n"
            + voice_block
        )
        grp_plugin_chars = len(grp_total_chat_voice) - len(persona)
        grp_persona_weight = len(persona) / len(grp_total_chat_voice)
        self.assertLess(grp_plugin_chars, 2300, f"Group Zone A too large: {grp_plugin_chars} chars")
        self.assertGreaterEqual(grp_persona_weight, 0.81)

        # Verify Persona Sovereignty Charter is at the top of CORE_REPLY_STYLE.
        self.assertIn("【人格至上与沉浸对话宪章】", catalog.CORE_REPLY_STYLE)
        self.assertIn("最高表达主权", catalog.CORE_REPLY_STYLE)

        # Verify 0 4th-wall troubleshooting terms in Zone A prompts.
        combined_zone_a = priv_total_chat_voice + "\n" + grp_total_chat_voice + "\n" + image_block
        for ops_term in (
            "companion_voice_enabled",
            "host_tts_enabled",
            "verified_server_model",
            "chat_route",
            "tts_route",
            "TTS Provider",
        ):
            self.assertNotIn(ops_term, combined_zone_a)

        # Verify 0 white-bear negative examples across all denoised prompts.
        foreign_voice_policy = VoiceReplyPolicy(
            generation_mode="model_tag",
            language="ja",
            foreign_text_mode="translation",
        )
        white_bear_corpus = "\n".join(
            (
                combined_zone_a,
                GROUP_INSTRUCTION,
                SLIM_GROUP_PARTICIPATION_RULES,
                _EMOJI_EXPRESSION_INSTRUCTION,
                catalog.MEMORY_INSTRUCTION,
                SENT_CONTINUATION_INSTRUCTION,
                HUMANIZED_DEFAULT_PROMPT,
                catalog.VOICE_RULES,
                catalog.VOICE_RULES_FOREIGN_TRANSLATION,
                foreign_voice_policy.instruction_with_rules(catalog.VOICE_RULES_FOREIGN_TRANSLATION),
            )
        )
        for white_bear in (
            "你发了什么",
            "发个表情是什么意思",
            "在叫我/你刚才叫我",
            "我记得你之前提过",
            "还有什么可以帮你",
            "你又/总是/老是",
            "反例（禁止）",
            "【已送达主动消息",
        ):
            self.assertNotIn(white_bear, white_bear_corpus)

        # Verify expression style no longer forces per-turn quota over persona voice.
        self.assertNotIn("影响本轮至少一处", SLIM_EXPRESSION_STYLE_RULE)

        # Verify reply_temperature neutrality across all tiers (0 "黏一点" / "小委屈" / "别扭").
        sample_dyn = InteractionDynamics(role_id="r1", user_key="u1", positive_level=3.8, hurt_level=0.9)
        for band in ("guarded", "warm", "close"):
            for e_inf in ("low", "none", "high"):
                for m_inf in ("high_distress", "none", "uplifted"):
                    hint = render_reply_temperature_hint(
                        band,
                        dynamics=sample_dyn,
                        mood_influence=m_inf,
                        energy_influence=e_inf,
                    )
                    for overstep in ("黏一点", "小委屈", "别扭"):
                        self.assertNotIn(overstep, hint)
                    if hint:
                        self.assertLessEqual(len(hint), 80)

        dyn = InteractionDynamics(
            role_id="r1",
            user_key="u1",
            positive_level=3.8,
        )
        proj = project_reply_temperature(dyn, role_mood="平静", role_energy=25, enabled=True)
        self.assertIn("顺着角色", proj.hint)
        self.assertNotIn("黏一点", proj.hint)

    async def test_companion_scene_supports_late_video_state_rewrite_and_group_speaker_stability(self):
        scene = render_companion_scene(
            {
                "conversation": {
                    "local_calendar_context": {
                        "local_date": "2026-12-09",
                        "weekday": "周三",
                        "local_time": "21:30",
                        "period": "夜间",
                    }
                },
                "environment": {"request_contents": {"video": "placeholder_only"}},
            },
            reply_temperature_hint="【本轮情绪底色】此刻格外亲近放松，卸下防备自然回应。",
        )
        self.assertIn("[情绪底色] 此刻格外亲近放松，卸下防备自然回应。", scene)
        self.assertIn("[媒体输入] 视频状态：placeholder_only", scene)

        from astrbot.core.agent.message import AudioURLPart

        placeholder = TextPart(text="[Video Attachment: name demo.mp4, path C:\\tmp\\demo.mp4]")
        scene_part = TextPart(text=scene).mark_as_temp()
        video_part = AudioURLPart(audio_url=AudioURLPart.AudioURL(url="data:video/mp4;base64,AAAA"))
        req = NS(extra_user_content_parts=[placeholder, scene_part, video_part])
        self.assertTrue(rewrite_core_reply_video_state(req))
        self.assertIn("[媒体输入] 视频状态：injected", scene_part.text)
        self.assertTrue(scene_part._no_save)
        self.assertFalse(rewrite_core_reply_video_state(req))

        # Group KV-Cache stability across 7 speakers & admission reasons in scene mode:
        app = NS(tasks=NS(now=lambda: datetime(2026, 12, 9, 14, 0, tzinfo=timezone.utc)), messages=None)
        _ensure_daily_pin_cache(app)
        grp_ctx = NS(
            key="role:kazusa:group-scene",
            scope=NS(kind=ScopeKind.GROUP, platform="aiocqhttp", conversation_id="astrbot-conversation:g-scene"),
        )
        grp_hashes: list[str] = []
        for idx, speaker in enumerate(("u_haruki", "u_setsuna", "u_takeya", "u_io", "u_chika", "u_haruki", "u_setsuna"), 1):
            ev = _Event("aiocqhttp:GroupMessage:777")
            prepared = {
                "context": grp_ctx,
                "turn_id": f"g-turn-{idx}",
                "channel": "group",
                "static_contract_features": {
                    "state_projection_embodied_prose": True,
                    "role_state": False,
                    "mood": False,
                    "state_band": False,
                    "cycle": False,
                    "schedule_orchestrated": True,
                    "schedule_continuous": False,
                    "group_core": True,
                    "private_group_context": True,
                    "group_behavior_tools": False,
                },
                "group_admission": {"mentioned": idx % 2 == 0, "reason": "active_follow_up"},
                "prompt_instruction": "gbg",
                "prompt_context_instruction": "gbg",
                "prompt_context_blocks": (
                    {
                        "title": "当前群聊发言者",
                        "instruction": GROUP_INSTRUCTION,
                        "materials": [{"kind": "speaker", "content": {"speaker_id": speaker}}],
                    },
                    {
                        "title": "群公共记忆",
                        "instruction": GROUP_INSTRUCTION,
                        "materials": [{"kind": "group_mem", "content": {"summary": "群里周五有古典乐分享夜"}}],
                    },
                ),
                "perception_context": json.dumps(
                    {"current_local_time": {"local_date": "2026-12-09", "local_time": f"22:0{idx}", "period": "夜间"}},
                    ensure_ascii=False,
                ),
            }
            ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prepared, "application": app})
            g_req = NS(
                system_prompt=_flagship_persona_prompt(),
                prompt=f"发言-{idx}",
                contexts=[],
                conversation=NS(cid="g-scene"),
                extra_user_content_parts=[],
                image_urls=[],
                audio_urls=[],
                func_tool=None,
            )
            inject_core_reply_perception_policy(ev, g_req)
            await inject_core_reply_perception_context(ev, g_req, application=app)
            grp_hashes.append(hashlib.sha256(g_req.system_prompt.encode("utf-8")).hexdigest())
            g_scene = g_req.extra_user_content_parts[-1].text
            self.assertIn(f"发言者 id={speaker}", g_scene)
            self.assertIn("周五有古典乐分享夜", g_req.system_prompt)
            self.assertNotIn("周五有古典乐分享夜", g_scene)
            self.assertNotIn("state_unchanged", g_scene)

        self.assertEqual(len(set(grp_hashes)), 1)

    async def test_companion_scene_preserves_full_day_schedule_with_location_extension_and_cross_window_cues(self):
        base_now = datetime(2026, 12, 9, 1, 0, tzinfo=timezone.utc)  # 09:00 Asia/Shanghai
        app = NS(tasks=NS(now=lambda: base_now), messages=None)
        _ensure_daily_pin_cache(app)
        ctx = NS(
            key="role:kazusa:timetable-hotfix",
            scope=NS(
                kind=ScopeKind.PRIVATE,
                platform="aiocqhttp",
                conversation_id="astrbot-conversation:cid-timetable-hotfix",
            ),
        )
        four_classes = [
            {
                "start": "2026-12-09T08:00:00+08:00",
                "end": "2026-12-09T09:40:00+08:00",
                "title": "高等数学",
                "detail": "教三-204",
            },
            {
                "start": "2026-12-09T10:00:00+08:00",
                "end": "2026-12-09T11:40:00+08:00",
                "title": "线性代数",
                "detail": "教二-105",
            },
            {
                "start": "2026-12-09T14:00:00+08:00",
                "end": "2026-12-09T15:40:00+08:00",
                "title": "大学物理实验",
                "detail": "实验楼B301",
            },
            {
                "start": "2026-12-09T19:00:00+08:00",
                "end": "2026-12-09T20:30:00+08:00",
                "title": "室内乐排练",
                "detail": "排练厅A",
            },
        ]
        persisted_contexts: list[dict] = []
        system_hashes: list[str] = []

        for turn_idx in range(1, 4):
            turn_now = base_now + timedelta(minutes=turn_idx * 4)
            app.tasks = NS(now=lambda t=turn_now: t)
            blocks = (
                {
                    "title": "角色当前状态",
                    "instruction": STATE_INSTRUCTION,
                    "materials": [
                        {
                            "kind": "role_state",
                            "content": {
                                "projection_style": "embodied_prose",
                                "simulation": {
                                    "embodied_prose": "早八课间靠在教室窗边清醒了一点，手里捧着热美式"
                                },
                            },
                        },
                        {
                            "kind": "role_schedule",
                            "content": {
                                "schedule_simulation_mode": "orchestrated",
                                "calendar": {"items": four_classes, "partial": False},
                            },
                        },
                    ],
                },
                {
                    "title": "跨窗口在场",
                    "instruction": "跨窗口在场",
                    "materials": [
                        {"kind": "cross_window", "content": {"summary": "刚在乐团群里确认了晚间谱架"}}
                    ],
                },
            )
            prepared = {
                "context": ctx,
                "turn_id": f"tt-turn-{turn_idx}",
                "channel": "private",
                "perception_options": (True, True, True),
                "static_contract_features": {
                    "state_projection_embodied_prose": True,
                    "role_state": False,
                    "mood": False,
                    "state_band": False,
                    "cycle": False,
                    "schedule_orchestrated": True,
                    "schedule_continuous": False,
                },
                "prompt_instruction": "bg",
                "prompt_context_instruction": "bg",
                "prompt_context_blocks": blocks,
                "world_location": {"room": "第三教学楼 204 教室"},
                "extension_context": {"summary": "桌面摊开着高数习题册"},
                "perception_context": json.dumps(
                    {
                        "local_calendar_context": {
                            "local_date": "2026-12-09",
                            "weekday": "周三",
                            "local_time": f"09:{10 + turn_idx:02d}",
                            "period": "上午",
                            "timezone": "Asia/Shanghai",
                        }
                    },
                    ensure_ascii=False,
                ),
            }
            ev = _Event()
            ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prepared, "application": app})
            req = NS(
                system_prompt=_flagship_persona_prompt(),
                prompt="今天下午两点你有课吗？",
                contexts=list(persisted_contexts),
                conversation=NS(cid="cid-timetable-hotfix"),
                extra_user_content_parts=[],
                image_urls=[],
                audio_urls=[],
                func_tool=None,
            )
            inject_core_reply_perception_policy(ev, req)
            inject_core_reply_prompt(ev, req)
            await inject_core_reply_perception_context(ev, req, application=app)

            system_hashes.append(hashlib.sha256(req.system_prompt.encode("utf-8")).hexdigest())
            self.assertIn("未列出的远期时段不代表一定没安排，勿凭空否认或编造", req.system_prompt)
            self.assertLessEqual(len(SLIM_ORCHESTRATED_SCHEDULE_RULE), 80)

            scene_text = req.extra_user_content_parts[-1].text
            # When world_location + extension_context lack a pipeline hook, also verify direct render_companion_scene
            # with explicit top-level world_location + extension_context + 跨窗口在场 + 4 classes:
            self.assertIn(
                "[今日日程] 08:00-09:40 高等数学；10:00-11:40 线性代数；14:00-15:40 大学物理实验；19:00-20:30 室内乐排练",
                scene_text,
            )
            self.assertNotIn("日程：", scene_text)
            self.assertNotIn("state_unchanged", scene_text)
            self.assertNotIn("static_unchanged_since", scene_text)
            self.assertNotIn("delta_since", scene_text)
            self.assertIsNone(_HEX8_FP_RE.search(scene_text))

            persisted_contexts.append({"role": "user", "content": req.prompt})
            persisted_contexts.append({"role": "assistant", "content": "下午两点有物理实验课。"})

        self.assertEqual(len(set(system_hashes)), 1)

        # Direct render_companion_scene stress check: world_location + extension_context + 跨窗口在场
        # all packed simultaneously PLUS today_remaining forward-compatibility & >4 windowed classes.
        crowded_details = {
            "conversation": {
                "local_calendar_context": {
                    "local_date": "2026-12-09",
                    "weekday": "周三",
                    "local_time": "09:00",
                    "period": "上午",
                }
            },
            "world_location": {"room": "第三教学楼 204 教室"},
            "extension_context": {"summary": "桌面摊开着高数习题册"},
            "companion_background": {
                "sections": [
                    {
                        "title": "角色当前状态",
                        "materials": [
                            {
                                "kind": "role_state",
                                "content": {
                                    "simulation": {"embodied_prose": "早八课间精神尚可"},
                                },
                            },
                            {
                                "kind": "role_schedule",
                                "content": {
                                    "schedule_simulation_mode": "orchestrated",
                                    "calendar": {
                                        "items": four_classes[:2],
                                        "today_remaining": [
                                            {"start": "14:00", "end": "15:40", "title": "大学物理实验"},
                                            "19:00-20:30 室内乐排练",
                                        ],
                                    },
                                },
                            },
                        ],
                    },
                    {
                        "title": "跨窗口在场",
                        "materials": [{"kind": "cross_window", "content": {"summary": "刚在群里回了排练消息"}}],
                    },
                ]
            },
        }
        crowded_scene = render_companion_scene(crowded_details)
        self.assertIn(
            "[身心体感] 早八课间精神尚可（第三教学楼 204 教室｜桌面摊开着高数习题册｜刚在群里回了排练消息）",
            crowded_scene,
        )
        self.assertIn(
            "\n[今日日程] 08:00-09:40 高等数学；10:00-11:40 线性代数；14:00-15:40 大学物理实验；19:00-20:30 室内乐排练",
            crowded_scene,
        )

        # Also verify >4 classes passed through window_role_state_schedule retain full HH:MM-HH:MM spans!
        from astrbot_host.core_reply_extra_slimmer import window_role_state_schedule

        six_classes = [
            *four_classes,
            {"start": "2026-12-09T16:00:00+08:00", "end": "2026-12-09T17:40:00+08:00", "title": "西方音乐史"},
            {"start": "2026-12-09T21:00:00+08:00", "end": "2026-12-09T22:00:00+08:00", "title": "琴房加练"},
        ]
        windowed_sched = window_role_state_schedule(
            {"calendar": {"items": six_classes}},
            now=datetime.fromisoformat("2026-12-09T09:00:00+08:00"),
        )
        six_scene = render_companion_scene(
            {
                "world_location": {"room": "琴房"},
                "extension_context": {"summary": "练习中"},
                "companion_background": {
                    "sections": [
                        {
                            "title": "角色当前状态",
                            "materials": [{"kind": "role_schedule", "content": windowed_sched}],
                        }
                    ]
                },
            }
        )
        for expected_item in (
            "08:00-09:40 高等数学",
            "10:00-11:40 线性代数",
            "14:00-15:40 大学物理实验",
            "16:00-17:40 西方音乐史",
            "19:00-20:30 室内乐排练",
            "21:00-22:00 琴房加练",
        ):
            self.assertIn(expected_item, six_scene)


if __name__ == "__main__":
    unittest.main()
