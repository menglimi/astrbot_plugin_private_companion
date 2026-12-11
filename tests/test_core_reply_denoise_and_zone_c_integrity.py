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
from astrbot_host.core_reply_extra_slimmer import window_role_state_schedule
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
    _resolve_daily_pinned_zone_b_card,
    build_static_contract,
    inject_core_reply_perception_context,
    inject_core_reply_perception_policy,
    rewrite_core_reply_video_state,
)
from astrbot_host.core_reply_tools import (
    LEAN_GROUP_INSTRUCTION,
    TOOL_INSTRUCTION,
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
    def test_scene_card_refreshes_across_local_days_with_time_and_calendar_hidden(self):
        app = NS()
        event = _Event()
        context = NS(key="private-scene", scope=NS(kind=ScopeKind.PRIVATE))

        def render(title, local_day):
            prepared = {"context": context, "zone_c_format": "scene", "daily_pin_date": local_day,
                        "prompt_context_blocks": [{"title": "角色生活", "materials": [
                            {"activities": [{"description": title}]},
                        ]}]}
            event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"application": app, "prepared": prepared})
            request = NS(system_prompt="角色人格")
            inject_core_reply_perception_policy(event, request)
            return request.system_prompt

        first = render("整理老照片", "2026-12-10")
        later = render("清点旅行用品", "2026-12-10")
        tomorrow = render("清点旅行用品", "2026-12-11")
        self.assertIn("整理老照片", first)
        self.assertEqual(first, later)
        self.assertIn("清点旅行用品", tomorrow)
        self.assertNotIn("整理老照片", tomorrow)
        self.assertNotIn("2026-12-11", tomorrow)

    def test_scene_card_refreshes_for_a_new_outfit_or_authorization(self):
        app = NS()
        actor = NS(policy_revision=1)
        context = NS(key="same-scene", scope=NS(kind=ScopeKind.PRIVATE), actor=actor)

        def card(outfit, activity, timestamp):
            prepared = {"context": context, "zone_c_format": "scene", "daily_pin_date": "2026-12-11",
                        "perception_context": json.dumps({"today_outfit": {"name": outfit, "at": timestamp}}),
                        "prompt_context_blocks": [{"title": "角色生活", "materials": [
                            {"activities": [{"description": activity}]},
                        ]}]}
            return _resolve_daily_pinned_zone_b_card(prepared, {"application": app})[0]

        before = card("深灰毛衣", "整理老照片", "08:00")
        self.assertEqual(card("深灰毛衣", "清点旅行用品", "08:10"), before)
        changed = card("米色外套", "清点旅行用品", "12:00")
        self.assertIn("米色外套", changed)
        self.assertNotIn("深灰毛衣", changed)
        actor.policy_revision += 1
        authorized = card("米色外套", "泡一壶红茶", "12:10")
        self.assertIn("泡一壶红茶", authorized)
        self.assertNotIn("清点旅行用品", authorized)

    def test_static_features_follow_role_projection_and_schedule_configuration(self):
        state_values = {
            "enabled": True,
            "calendar_enabled": True,
            "schedule_simulation_mode": "continuous",
            "state_projection_style": "embodied_prose",
            "humanized_state_intensity": 70,
            "reply_state_injection_mode": "full",
            "reply_cycle_hint_mode": "default",
            "cycle_enabled": False,
            "mood_enabled": False,
        }
        messages = NS(
            role_state_context=NS(
                service=NS(settings=lambda _context: (state_values, None)),
            ),
            cross_window_context=None,
            knowledge=None,
            expression_style_context=None,
            proactive_inspirations=None,
            relationship_context=None,
            role_growth_context=None,
            role_self_review_context=None,
            open_items_context=None,
            life_context=None,
        )
        application = NS(
            messages=messages,
            runtime=None,
            background_history=None,
            memory=None,
        )
        context = NS(scope=NS(kind=ScopeKind.PRIVATE, platform="aiocqhttp"))

        features = _window_static_contract_features(application, context, {}, datetime.now(timezone.utc))

        self.assertTrue(features["state_projection_embodied_prose"])
        self.assertTrue(features["schedule_continuous"])
        self.assertFalse(features["schedule_orchestrated"])

    def test_group_behavior_static_feature_follows_mounted_group_settings(self):
        group_behavior = NS(
            settings=lambda _context: {
                "enable_group_behavior_learning": False,
                "enable_group_behavior_imitation": True,
                "enable_group_behavior_feedback": False,
            },
        )
        application = NS(
            messages=NS(role_state_context=None),
            tools=NS(group_participation=NS(behavior=group_behavior)),
            runtime=None,
        )
        context = NS(scope=NS(kind=ScopeKind.GROUP, platform="aiocqhttp"))

        features = _window_static_contract_features(application, context, {}, datetime.now(timezone.utc))

        self.assertTrue(features["group_behavior_tools"])
        group_behavior.settings = lambda _context: {
            "enable_group_behavior_learning": False,
            "enable_group_behavior_imitation": False,
            "enable_group_behavior_feedback": False,
        }
        disabled = _window_static_contract_features(application, context, {}, datetime.now(timezone.utc))
        self.assertFalse(disabled["group_behavior_tools"])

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
        # The static contract accepts the effective mode flags from the current turn.
        agile_features = {
            "state_projection_embodied_prose": True,
            "role_state": True,
            "mood": True,
            "state_band": True,
            "cycle": True,
            "schedule_orchestrated": False,
            "schedule_continuous": True,
        }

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
        classic_features = {
            "state_projection_embodied_prose": False,
            "role_state": True,
            "mood": True,
            "state_band": True,
            "schedule_orchestrated": True,
            "schedule_continuous": False,
        }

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

        # Group behavior guidance follows the mounted tool contract supplied by the caller.
        lean_grp_features = {
            "group_core": True,
            "private_group_context": True,
            "group_behavior_tools": False,
        }
        lean_grp_contract, _, _ = build_static_contract(ScopeKind.GROUP, lean_grp_features)
        self.assertNotIn(SLIM_GROUP_BEHAVIOR_RULE, lean_grp_contract)
        self.assertNotIn(GROUP_BEHAVIOR_INSTRUCTION, lean_grp_contract)

        std_grp_features = {**lean_grp_features, "group_behavior_tools": True}
        std_grp_contract, std_grp_hoisted, _ = build_static_contract(ScopeKind.GROUP, std_grp_features)
        self.assertIn(SLIM_GROUP_BEHAVIOR_RULE, std_grp_contract)
        self.assertIn(GROUP_BEHAVIOR_INSTRUCTION, std_grp_hoisted)

    def test_zone_a_static_contract_is_channel_scoped_and_mode_specific(self):
        private_features = {
            "current_time": False,
            "calendar": False,
            "almanac": False,
            "personal_date": False,
            "state_projection_embodied_prose": True,
            "role_state": False,
            "role_state_feeling_only": False,
            "mood": False,
            "cycle": False,
            "state_band": False,
            "schedule": True,
            "schedule_orchestrated": True,
            "schedule_continuous": False,
            "expression_style": False,
            "cross_window": False,
            "memory": False,
            "knowledge": False,
            "knowledge_member": False,
            "emoji": False,
            "trailing_meta": False,
            "sent_messages": False,
            "inspirations": False,
            "relationship": False,
            "life": False,
            "growth": False,
            "self_review": False,
            "open_items": False,
            "health": False,
            "phone": False,
            "location": False,
            "device": False,
            "desktop_presence": False,
            "desktop_live_capture": False,
            "legacy_memory": False,
        }
        private_contract, private_hoisted, _ = build_static_contract(
            ScopeKind.PRIVATE, private_features
        )
        self.assertIn(SLIM_EMBODIED_PROSE_STATE_RULE, private_contract)
        self.assertIn(SLIM_ORCHESTRATED_SCHEDULE_RULE, private_contract)
        self.assertNotIn(SLIM_CONTINUOUS_SCHEDULE_RULE, private_contract)
        self.assertIn(STATE_INSTRUCTION, private_hoisted)
        self.assertIn(ORCHESTRATED_SCHEDULE_RULES, private_hoisted)

        private_event = _Event("aiocqhttp:FriendMessage:u_kazusa")
        private_event.set_extra(
            CORE_REPLY_CONTEXT_EXTRA,
            {
                "prepared": {
                    "context": NS(scope=NS(kind=ScopeKind.PRIVATE, platform="aiocqhttp")),
                    "channel": "private",
                    "static_contract_features": private_features,
                }
            },
        )
        private_request = NS(system_prompt="角色人设")
        inject_core_reply_perception_policy(private_event, private_request)
        self.assertIn(SLIM_PRIVATE_REPLY_INSTRUCTION, private_request.system_prompt)
        self.assertNotIn(PRIVATE_REPLY_INSTRUCTION, private_request.system_prompt)

        group_features = {
            **private_features,
            "state_projection_embodied_prose": False,
            "role_state": False,
            "group_core": True,
            "private_group_context": True,
            "group_behavior_tools": False,
        }
        group_contract, _, _ = build_static_contract(ScopeKind.GROUP, group_features)
        self.assertIn(SLIM_GROUP_PARTICIPATION_RULES, group_contract)
        self.assertNotIn(SLIM_GROUP_BEHAVIOR_RULE, group_contract)

        group_event = _Event("aiocqhttp:GroupMessage:g_200")
        group_event.set_extra(
            CORE_REPLY_CONTEXT_EXTRA,
            {
                "prepared": {
                    "context": NS(scope=NS(kind=ScopeKind.GROUP, platform="aiocqhttp")),
                    "channel": "group",
                    "static_contract_features": group_features,
                }
            },
        )
        group_request = NS(system_prompt="角色人设")
        inject_core_reply_perception_policy(group_event, group_request)
        self.assertNotIn(SLIM_PRIVATE_REPLY_INSTRUCTION, group_request.system_prompt)
        self.assertNotIn(PRIVATE_REPLY_INSTRUCTION, group_request.system_prompt)

        group_features["group_behavior_tools"] = True
        tool_contract, tool_hoisted, _ = build_static_contract(ScopeKind.GROUP, group_features)
        self.assertIn(SLIM_GROUP_BEHAVIOR_RULE, tool_contract)
        self.assertIn(GROUP_BEHAVIOR_INSTRUCTION, tool_hoisted)


    async def test_scene_keeps_schedule_separate_from_three_location_cues(self):
        now = datetime.fromisoformat("2026-12-09T09:00:00+08:00")
        slots = (
            ("08:00", "09:40", "高等数学"),
            ("10:00", "11:40", "线性代数"),
            ("14:00", "15:40", "物理实验"),
            ("16:00", "17:40", "音乐史"),
            ("19:00", "20:30", "乐团排练"),
        )
        items = [
            {"start": f"2026-12-09T{start}:00+08:00", "end": f"2026-12-09T{end}:00+08:00", "title": title}
            for start, end, title in slots
        ]
        schedule = window_role_state_schedule(
            {"calendar": {"items": items, "today_remaining": ["21:00-22:00 琴房加练"]}},
            now=now,
        )
        self.assertIn("16:00-17:40 音乐史", schedule["schedule_summary"])
        app = NS(tasks=NS(now=lambda: now), messages=None)
        ctx = NS(
            key="scene-timetable",
            scope=NS(kind=ScopeKind.PRIVATE, platform="aiocqhttp", conversation_id="timetable"),
        )
        event = _Event()
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {
            "context": ctx,
            "channel": "private",
            "zone_c_format": "scene",
            "prompt_instruction": "日程与位置参考",
            "prompt_context_instruction": "日程与位置参考",
            "prompt_context_blocks": (
                {
                    "title": "角色当前状态",
                    "materials": [
                        {"kind": "role_state", "content": {"embodied_prose": "课间醒了醒神"}},
                        {"kind": "role_schedule", "content": schedule},
                    ],
                },
                {
                    "title": "跨窗口在场",
                    "materials": [{"kind": "cross_window", "content": {"summary": "刚在群里回了排练消息"}}],
                },
            ),
        }})
        req = NS(
            prompt="晚上也有安排吗？", contexts=[], conversation=NS(cid="timetable"),
            extra_user_content_parts=[],
        )
        await inject_core_reply_perception_context(
            event, req, application=app, prefetched={
                "world_location": {"room": "第三教学楼"},
                "extension_context": {"summary": "桌上放着习题册"},
            },
        )
        scene = req.extra_user_content_parts[-1].text
        somatic, = (line for line in scene.splitlines() if line.startswith("[身心体感]"))
        schedule_line, = (line for line in scene.splitlines() if line.startswith("[今日日程]"))
        self.assertIn("课间醒了醒神（第三教学楼｜桌上放着习题册｜刚在群里回了排练消息）", somatic)
        for start, end, title in (*slots, ("21:00", "22:00", "琴房加练")):
            item = f"{start}-{end} {title}"
            self.assertIn(item, schedule_line)
            self.assertNotIn(item, somatic)

        details = {
            "companion_background": {"sections": [{
                "title": "今日日程",
                "materials": [{"content": {"today_remaining": [
                    {"start": "14:00", "end": "15:40", "title": "物理实验"},
                    "14:00-15:40 物理实验",
                    *(f"{hour:02d}:00 行程 {hour}" for hour in range(10, 24)),
                ]}}],
            }]},
        }
        entries = render_companion_scene(details).split("[今日日程] ", 1)[1].splitlines()[0].split("；")
        self.assertEqual(len(entries), 12)
        self.assertEqual(entries.count("14:00-15:40 物理实验"), 1)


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


if __name__ == "__main__":
    unittest.main()
