"""Regression suite for Layer-2 slow-context hoisting & empty-@ defense."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from types import SimpleNamespace as NS
import unittest

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_context import GROUP_INSTRUCTION
from astrbot_host.core_reply_extra_slimmer import (
    render_group_network_daily_anchor,
    slim_group_network_material,
    slim_group_participation_payload,
)
from astrbot_host.core_reply_native_send import CurrentReplySendTool
from astrbot_host.core_reply_perception import (
    inject_core_reply_perception_context,
    inject_core_reply_perception_policy,
)
from astrbot_host.core_reply_reaction_delivery import inject_core_reaction_instruction
from astrbot_host.core_reply_zone_c_delta import render_companion_scene
from astrbot_host.kv_prefix_drift_guard import KVPrefixDriftGuard
from companion_v2.conversation.foreground import ContextContribution, ContributionState
from companion_v2.conversation.participation_prompts import compact_group_hints_facts
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.model_gateway.cache_diagnostics import signature_for_payload


class _StubOriginalSendTool:
    name = "send_message_to_user"
    description = "send"
    parameters = {"type": "object", "properties": {}}
    active = True
    handler_module_path = ""

    def __init__(self, delivery_summary: dict):
        self._summary = delivery_summary

    async def call(self, local_ctx, **_kwargs):
        sender = local_ctx.context.context
        sender.delivery_summary = dict(self._summary)
        return "Message sent."


class EmptyMentionDisambiguationAndSendReceiptTests(unittest.IsolatedAsyncioTestCase):
    def test_compact_group_hints_facts_explicitly_emits_bare_mention_boolean(self):
        at = datetime(2026, 12, 16, 14, 0, tzinfo=timezone.utc)
        req = NS(event=NS(received_at=at), context=NS(materials=()), images=())
        ctx = NS(actor=NS(principal=NS(native_account_id="3001")))

        non_bare = compact_group_hints_facts(
            req,
            ctx,
            {},
            (),
            {},
            current_text="[提及机器人] cos这个",
            group_trigger={"mentioned": True, "mentions_others": False, "mentions_all": False, "bare_mention": False},
        )
        self.assertIs(non_bare["mention"]["mentioned"], True)
        self.assertIn("bare_mention", non_bare["mention"])
        self.assertIs(non_bare["mention"]["bare_mention"], False)

        truly_bare = compact_group_hints_facts(
            req,
            ctx,
            {},
            (),
            {},
            current_text="[提及机器人]",
            group_trigger={"mentioned": True, "mentions_others": False, "mentions_all": False, "bare_mention": True},
        )
        self.assertIs(truly_bare["mention"]["mentioned"], True)
        self.assertIs(truly_bare["mention"]["bare_mention"], True)

        unmentioned = compact_group_hints_facts(
            req,
            ctx,
            {},
            (),
            {},
            current_text="今天天气不错",
            group_trigger={"mentioned": False, "mentions_others": False, "mentions_all": False, "bare_mention": False},
        )
        self.assertIs(unmentioned["mention"]["mentioned"], False)
        self.assertNotIn("bare_mention", unmentioned["mention"])

    def test_render_companion_scene_distinguishes_text_mention_from_bare_mention(self):
        non_bare_details = {
            "companion_background": {
                "sections": [
                    {
                        "title": "群聊参与参考",
                        "materials": [
                            {
                                "kind": "group_participation_facts",
                                "content": {
                                    "mention": {"mentioned": True, "bare_mention": False},
                                    "speaker_id": "3001",
                                },
                            }
                        ],
                    }
                ]
            }
        }
        non_bare_scene = render_companion_scene(non_bare_details)
        self.assertIn("@ 你并附正文", non_bare_scene)
        self.assertNotIn("纯 @ 你（无正文）", non_bare_scene)

        bare_details = {
            "companion_background": {
                "sections": [
                    {
                        "title": "群聊参与参考",
                        "materials": [
                            {
                                "kind": "group_participation_facts",
                                "content": {
                                    "mention": {"mentioned": True, "bare_mention": True},
                                    "speaker_id": "3001",
                                },
                            }
                        ],
                    }
                ]
            }
        }
        bare_scene = render_companion_scene(bare_details)
        self.assertIn("纯 @ 你（无正文）", bare_scene)
        self.assertNotIn("@ 你并附正文", bare_scene)

    async def test_current_reply_send_tool_media_only_receipts_anchor_same_turn_continuation(self):
        class _FakeEvent:
            unified_msg_origin = "aiocqhttp:GroupMessage:9001"

            def __init__(self):
                self._extras = {}

            def get_extra(self, key, default=None):
                return self._extras.get(key, default)

            def set_extra(self, key, val):
                self._extras[key] = val

            def get_platform_name(self):
                return "aiocqhttp"

            def get_group_id(self):
                return "9001"

            def get_sender_id(self):
                return "3001"

        for summary, marker in (
            ({"image_deferred_text": True, "raw_deferred_text": "配文"}, "[已送达当前会话 · 仅图片]"),
            ({"has_media": True, "has_text": False, "has_mention": False}, "[已送达当前会话 · 仅媒体]"),
        ):
            with self.subTest(marker=marker):
                ev = _FakeEvent()
                state = {"prepared": {"channel": "group"}, "_notify_delivery": lambda *_a: None}
                ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, state)
                tool = CurrentReplySendTool(_StubOriginalSendTool(summary), ev, state, None)
                run_ctx = NS(context=NS(context=NS(), event=ev), messages=[])
                receipt = await tool.call(run_ctx, message="img")
                self.assertIn(marker, receipt)
                self.assertIn("仍处同一轮回复，对方未发新消息", receipt)
                self.assertIn("顺着对方刚才的话头自然补一句配文收尾即可，无需再调 send_message_to_user", receipt)
                self.assertNotIn("禁止吐槽", receipt)


class ZoneCGroupHoistAndTailSlimmingTests(unittest.IsolatedAsyncioTestCase):
    async def test_group_zone_c_tail_shrinks_over_35_pct_with_zero_same_day_system_hash_drift(self):
        scope = ScopeRef("inst-1", "aiocqhttp", ScopeKind.GROUP, "880011", "bot-1", "10001", "grp-880011", "grp-880011")
        role = SubjectRef("inst-1", SubjectKind.BOT, "kazusa")
        app = NS(messages=None)
        guard = KVPrefixDriftGuard()

        transcript_entries = [
            {
                "alias": f"m{i}",
                "speaker_id": f"200{i % 3 + 1}",
                "display_name": f"群友{i % 3 + 1}",
                "received_at": f"2026-12-16T13:{10 + i:02d}:00+08:00",
                "local_time": f"13:{10 + i:02d}",
                "text": f"大家下午一起讨论贝多芬奏鸣曲第{i}乐章的踏板细节和录音版本对比吧！",
                "is_self": False,
            }
            for i in range(1, 15)
        ]
        transcript_lines = [
            f"[{e['local_time']}][{e['alias']}][{e['display_name']}(*{e['speaker_id'][-4:]})] {e['text']}"
            for e in transcript_entries
        ]
        raw_participation = {
            "mention": {"mentioned": True, "mentions_others": False, "mentions_all": False, "bare_mention": False},
            "safety": {"injection_guard": True, "privacy_guard": True, "reality_promise_guard": True},
            "air": {"window_s": 60, "recent_bot_replies": 0, "max_bot_replies": 3, "polite_loop_limit": 2},
            "recent_speakers": transcript_entries,
            "group_transcript": transcript_lines,
            "current_speaker": "2001",
        }
        raw_network_contrib = ContextContribution(
            "gn-1",
            "relationships.group",
            "group_network",
            ContributionState.READY,
            json.dumps(
                {
                    "current_members": [
                        {
                            "native_account_id": "2001",
                            "display_name": "群友1",
                            "acquaintance": "古典乐同好",
                            "msg_count": 128,
                            "last_seen": "2026-12-16T13:20:00+08:00",
                        }
                    ],
                    "nearby_interactions": [
                        {"a": "2001", "b": "2002", "a_name": "群友1", "b_name": "群友2", "count": 9, "last_seen": "2026-12-16T13:19:00+08:00"}
                    ],
                    "instruction": "账号是本轮认证归因；名称、熟人卡和互动边只是参考，互动边不代表现实关系。",
                },
                ensure_ascii=False,
            ),
        )
        unslimmed_baseline_chars = len(
            json.dumps(
                {
                    "group_participation_facts": raw_participation,
                    "group_network": json.loads(raw_network_contrib.payload),
                    "group_memory": [
                        {"summary": "群里每周五晚九点固定有古典钢琴录音鉴赏与曲谱分享活动，大家常聊勃拉姆斯与肖邦。"},
                        {"summary": "群规约定讨论演出录音时附上指挥与独奏家版本，不剧透周末音乐会曲目单。"},
                    ],
                    "life": {"activities": [{"title": "琴房晨练", "description": "上午在第二音乐室反复打磨李斯特B小调奏鸣曲慢板段落"}]},
                    "reading": [{"title": "《钢琴艺术史》", "reflection": "对浪漫主义时期触键重量的演变很有共鸣"}],
                },
                ensure_ascii=False,
                separators=(",", ":"),
            )
        )

        anchor_doc = {
            "version": 1,
            "groups": {
                "880011": {
                    "members": {
                        "2001": {"display_name": "群友1", "acquaintance": "古典乐同好", "msg_count": 128},
                        "2002": {"display_name": "群友2", "acquaintance": "录音收藏党", "msg_count": 95},
                    },
                    "edges": {"2001:2002": {"a": "2001", "b": "2002", "count": 9}},
                }
            },
        }
        _, pinned_pairs = render_group_network_daily_anchor(anchor_doc, group_id="880011")

        system_hashes: list[str] = []
        tail_sizes: list[int] = []
        for turn_idx, (sid, rev) in enumerate((("2001", 1), ("2002", 4), ("2003", 2), ("2001", 1)), start=1):
            ctx = NS(
                scope=scope,
                role_binding=NS(role=role),
                actor=NS(
                    subject=SubjectRef("inst-1", SubjectKind.HUMAN, f"h_{sid}"),
                    principal=NS(native_account_id=sid),
                    policy_revision=rev,
                ),
                key=f"group:880011:speaker:{sid}",
            )
            group_mem_items = [
                {"summary": "群里每周五晚九点固定有古典钢琴录音鉴赏与曲谱分享活动，大家常聊勃拉姆斯与肖邦。"},
                {"summary": "群规约定讨论演出录音时附上指挥与独奏家版本，不剧透周末音乐会曲目单。"},
            ]
            if turn_idx == 4:
                group_mem_items.append({"summary": "今天下午刚新定的周日加场室内乐排练通知。"})

            slim_gp = slim_group_participation_payload({**raw_participation, "current_speaker": sid})
            slim_gn = slim_group_network_material(
                raw_network_contrib,
                pinned_edge_pairs=pinned_pairs,
                speaker_card_present=True,
            )
            blocks = (
                {
                    "title": "群聊参与参考",
                    "materials": [{"kind": "group_participation_facts", "content": slim_gp}],
                },
                {
                    "title": "当前群聊发言者",
                    "instruction": GROUP_INSTRUCTION,
                    "materials": [{"kind": "speaker", "content": {"speaker_id": sid}}],
                },
                {
                    "title": "群成员与近期互动",
                    "materials": [{"kind": "group_network", "content": json.loads(slim_gn.payload)}],
                },
                {
                    "title": "群公共记忆",
                    "materials": [{"kind": "group_memory", "content": {"items": group_mem_items}}],
                },
                {
                    "title": "角色生活",
                    "materials": [
                        {
                            "kind": "role_life",
                            "content": {
                                "activities": [
                                    {"title": "琴房晨练", "description": "上午在第二音乐室反复打磨李斯特B小调奏鸣曲慢板段落"}
                                ]
                            },
                        }
                    ],
                },
                {
                    "title": "角色近期阅读书目",
                    "materials": [{"kind": "reading", "content": {"title": "《钢琴艺术史》", "reflection": "对浪漫主义时期触键重量的演变很有共鸣"}}],
                },
            )
            prepared = {
                "context": ctx,
                "channel": "group",
                "daily_pin_date": "2026-12-16",
                "prompt_instruction": "bg",
                "prompt_context_instruction": "bg",
                "prompt_context_blocks": blocks,
                "perception_context": json.dumps(
                    {"current_local_time": {"local_date": "2026-12-16", "local_time": f"13:3{turn_idx}", "period": "下午"}},
                    ensure_ascii=False,
                ),
            }
            state = {"prepared": prepared, "application": app}
            ev = NS(
                unified_msg_origin="aiocqhttp:GroupMessage:880011",
                get_extra=lambda key, s=state: s if key == CORE_REPLY_CONTEXT_EXTRA else None,
            )
            req = NS(
                system_prompt="你是冬马和纱。",
                prompt=f"群友发言 {turn_idx}",
                contexts=[],
                conversation=NS(cid="grp-880011"),
                extra_user_content_parts=[],
                image_urls=[],
                audio_urls=[],
                func_tool=None,
            )
            inject_core_reply_perception_policy(ev, req)
            await inject_core_reply_perception_context(ev, req, application=app)
            sig = signature_for_payload(
                "gemini-test",
                [{"role": "system", "content": req.system_prompt}, {"role": "user", "content": req.prompt}],
                [],
            )
            system_hashes.append(sig.system_hash)
            obs = guard.observe(
                window_key="group:880011",
                scope_kind="group",
                calendar_day="2026-12-16",
                expected_revision_signature="rev-1",
                system_prompt=req.system_prompt,
                toolset=[],
            )
            self.assertFalse(obs.system_drifted)

            tail_text = "\n".join(p.text for p in req.extra_user_content_parts)
            if turn_idx < 4:
                tail_sizes.append(len(tail_text))
                self.assertNotIn("每周五晚九点固定有古典钢琴录音鉴赏", tail_text)
                self.assertIn("每周五晚九点固定有古典钢琴录音鉴赏", req.system_prompt)
            else:
                # Turn 4 mid-day update to group_memory MUST NOT mutate system_prompt,
                # and MUST surface in Zone C with zero information loss!
                self.assertIn("周日加场室内乐排练通知", tail_text)
                self.assertNotIn("周日加场室内乐排练通知", req.system_prompt)

        self.assertEqual(len(set(system_hashes)), 1)
        avg_tail = sum(tail_sizes) / len(tail_sizes)
        reduction_ratio = (unslimmed_baseline_chars - avg_tail) / unslimmed_baseline_chars
        self.assertGreaterEqual(
            reduction_ratio,
            0.35,
            f"Expected >=35% Zone C tail reduction, got {reduction_ratio:.1%} ({avg_tail:.0f} vs {unslimmed_baseline_chars})",
        )

    def test_reaction_system_instruction_injection_is_idempotent_and_drift_free(self):
        ctx = NS(scope=NS(kind=ScopeKind.GROUP))
        core = {"prepared": {"event_ref": "t-1", "context": ctx}, "_turn_notes": {}}
        ev = NS(get_extra=lambda key: core if key == CORE_REPLY_CONTEXT_EXTRA else None)
        semantic = NS(reaction_capable=lambda _c: True, reaction_available=lambda _c, _t: True)
        req = NS(system_prompt="你是冬马和纱。", prompt="你好", extra_user_content_parts=[])
        inject_core_reaction_instruction(ev, req, semantic, "turn-1")
        first_prompt = req.system_prompt
        inject_core_reaction_instruction(ev, req, semantic, "turn-1")
        self.assertEqual(req.system_prompt, first_prompt)


if __name__ == "__main__":
    unittest.main()
