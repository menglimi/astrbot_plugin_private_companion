"""Contract tests for the dual-zone RoleSystemPrefixBuilder foundation."""

from __future__ import annotations

import ast
from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import sqlite3
import sys
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from companion_v2.conversation import role_system_prefix as rsp
from companion_v2.conversation.role_system_prefix import (
    ALL_PREFIX_CHANNELS,
    DualZonePrompt,
    EMPTY_TEXT_SHA256,
    PrefixChannel,
    RolePrefixIdentity,
    RoleSystemPrefixBuilder,
    VolatilePolicy,
    VolatilePrefixError,
    ZoneABlock,
    ZoneABlockKind,
    ZoneAPrefixBundle,
    ZoneASource,
    ZoneBDynamicTail,
    build_agenda_tail,
    build_diary_tail,
    build_dream_tail,
    build_foreground_chat_tail,
    build_proactive_tail,
    build_state_maintenance_tail,
    build_zone_a_bundle,
    build_zone_b_tail,
    detect_volatile_tokens,
    diff_zone_a_bundles,
    hash_utf8,
    strip_volatile_metadata,
)
from companion_v2.system_prompts.background_rules import (
    CONTACT_FORMAT,
    CONTACT_PLAN_FORMAT,
    CONTACT_WRITE_FORMAT,
    JOURNAL_DIARY_FORMAT,
    JOURNAL_DREAM_FORMAT,
    STATE_MAINTENANCE_FORMAT,
)


PERSONA_A = (
    "你是林澄，住在海边小镇的自由插画师，性格温和带一点幽默感。"
    "平时习惯 23:00 休息、08:30 起床，喜欢乌龙茶与傍晚散步。"
)
PROFILE_A = (
    "- 姓名：林澄\n"
    "- 生日：2001-05-12\n"
    "- 爱好：水彩速写、听爵士黑胶、冲泡冷萃乌龙"
)
WORLDVIEW_A = "所处世界：宁静的临海现代港城，节奏舒缓，四季海风明晰。"
RULES_A = "保持自然第一人称口吻，尊重对方边界，不虚构未发生的现实行动。"


def _sample_source(
    *,
    role_id: str = "role-lin",
    binding_rev: int = 1,
    persona: str = PERSONA_A,
    role_profile: str = PROFILE_A,
    worldview: str = WORLDVIEW_A,
    stable_rules: str = RULES_A,
    pinned_blocks=(),
) -> ZoneASource:
    identity = RolePrefixIdentity.from_content(
        role_id=role_id,
        binding_rev=binding_rev,
        persona_text=persona,
        worldview_text=worldview,
        profile_text=role_profile if isinstance(role_profile, str) else "",
        stable_rules_text=stable_rules if isinstance(stable_rules, str) else "",
    )
    return ZoneASource(
        identity=identity,
        persona=persona,
        role_profile=role_profile,
        worldview=worldview,
        stable_rules=stable_rules,
        pinned_blocks=pinned_blocks,
    )


class SixChannelSharedPrefixContractTests(unittest.TestCase):
    """Same role across all 6 channels shares byte-identical Zone A with isolated Zone B."""

    def test_all_six_channels_share_byte_identical_zone_a_and_isolate_zone_b(self):
        builder = RoleSystemPrefixBuilder(max_entries=32, volatile_policy=VolatilePolicy.STRICT)
        source = _sample_source()

        prompts: list[DualZonePrompt] = [
            builder.adapt_foreground_chat(
                source,
                current_time="2026-12-06T09:15:30.123456+08:00",
                dynamic_fragments={"mood": "轻松", "recent_topic": "周末露营"},
                turn_notes="本轮不使用语音回复",
                inner_monologue="先顺着对方的露营话题自然接话。",
            ),
            builder.adapt_proactive(
                source,
                current_time="2026-12-06T11:42:08.654321+08:00",
                stage="compose",
                contact_intent={"purpose": "greeting", "minutes_until_midnight": 737},
                dynamic_fragments={"recent_timing": {"minutes_since_latest_dialogue": 95}},
                json_protocol=CONTACT_FORMAT,
                inner_monologue="午饭前轻巧打个招呼，不催回复。",
            ),
            builder.adapt_state_maintenance(
                source,
                current_time="2026-12-06T14:20:01.000789+08:00",
                previous_simulation={"energy": 74, "mood": "平稳"},
                dynamic_fragments={"sleep_execution": None, "dialogue_turns": 3},
                json_protocol=STATE_MAINTENANCE_FORMAT,
                inner_monologue="下午刚喝完茶，精力维持正常水平。",
            ),
            builder.adapt_agenda(
                source,
                current_time="2026-12-06T16:05:59.999001+08:00",
                schedule_window={"items": [{"title": "画廊取画", "start": "17:00", "end": "18:00"}]},
                dynamic_fragments={"weather": "晴转多云"},
                inner_monologue="傍晚留半小时海边散步。",
            ),
            builder.adapt_diary(
                source,
                current_time="2026-12-06T23:48:12.444555+08:00",
                target_date="2026-12-06",
                writing_materials=[{"id": "m1", "text": "午后阳光落在画纸上"}],
                recent_entries=[{"date": "2026-12-05", "summary": "买了新的水彩颜料"}],
                json_protocol=JOURNAL_DIARY_FORMAT,
                inner_monologue="记下今天安静的余温。",
            ),
            builder.adapt_dream(
                source,
                current_time="2026-12-07T07:12:33.321987+08:00",
                target_date="2026-12-07",
                dream_materials=[{"id": "d1", "text": "漂浮在潮汐上的旧灯塔"}],
                afterglow_hint="醒后余韵轻而清澈。",
                json_protocol=JOURNAL_DREAM_FORMAT,
                inner_monologue="只留住光影和海声片段。",
            ),
        ]

        # 1. Exact 6 distinct channels covered.
        self.assertEqual(tuple(p.channel for p in prompts), ALL_PREFIX_CHANNELS)
        self.assertEqual(len({p.channel for p in prompts}), 6)

        # 2. Byte-identical Zone A text, identical sha256, and O(1) object reuse.
        sha_set = {p.zone_a.sha256 for p in prompts}
        text_set = {p.zone_a.rendered_system_text for p in prompts}
        self.assertEqual(len(sha_set), 1)
        self.assertEqual(len(text_set), 1)
        first_zone_a = prompts[0].zone_a
        for p in prompts[1:]:
            self.assertIs(p.zone_a, first_zone_a)
            self.assertEqual(p.system_prompt, first_zone_a.rendered_system_text)
            self.assertEqual(p.system_sha256, first_zone_a.sha256)

        # 3. Cache telemetry: 1 miss + 5 hits.
        stats = builder.cache_stats()
        self.assertEqual(stats.misses, 1)
        self.assertEqual(stats.hits, 5)
        self.assertEqual(stats.size, 1)
        self.assertAlmostEqual(stats.hit_rate, 5 / 6)

        # 4. Zone A contains zero volatile timestamps or channel JSON protocols.
        self.assertEqual(detect_volatile_tokens(first_zone_a.rendered_system_text), ())
        self.assertTrue(first_zone_a.is_clean)
        for forbidden in (
            "2026-12-06T09:15:30",
            "2026-12-07T07:12:33",
            "decision_confidence",
            "online_mode",
            "afterglow",
            "画廊取画",
            "午后阳光落在画纸上",
        ):
            self.assertNotIn(forbidden, first_zone_a.rendered_system_text)

        # 5. Zone B carries each channel's dynamic tail and never touches system message.
        for prompt in prompts:
            self.assertFalse(prompt.zone_b.is_empty)
            self.assertIn(f"[channel:{prompt.channel.value}", prompt.zone_b.rendered_user_tail)
            messages = prompt.to_messages("早安呀")
            self.assertEqual(len(messages), 2)
            self.assertEqual(messages[0]["role"], "system")
            self.assertEqual(messages[0]["content"], first_zone_a.rendered_system_text)
            self.assertEqual(messages[1]["role"], "user")
            self.assertTrue(messages[1]["content"].startswith("早安呀\n\n"))
            self.assertIn(prompt.zone_b.rendered_user_tail, messages[1]["content"])

    def test_standalone_tail_builders_and_generic_compose(self):
        builder = RoleSystemPrefixBuilder(volatile_policy=VolatilePolicy.STRICT)
        source = _sample_source()
        zone_a = builder.build_zone_a_from_source(source)

        composed = builder.compose(
            "proactive",
            zone_a,
            current_time=datetime(2026, 12, 6, 8, 30, 15, 123456, tzinfo=timezone.utc),
            dynamic_fragments=["刚泡好热茶"],
            json_protocol='{"decision":"send"}',
            inner_monologue="自然问候",
            extra_sections={"附加提示": "语气轻柔"},
        )
        self.assertIs(composed.zone_a, zone_a)
        self.assertEqual(composed.channel, PrefixChannel.PROACTIVE)
        self.assertIn("2026-12-06T08:30:15.123456+00:00", composed.user_tail)
        self.assertIn("附加提示", composed.user_tail)
        self.assertIn("内心独白", composed.user_tail)
        self.assertIn("本轮通道输出协议", composed.user_tail)

        # Standalone helpers produce typed ZoneBDynamicTail instances.
        tails = (
            build_foreground_chat_tail(current_time="2026-12-06T09:00:00+08:00"),
            build_proactive_tail(current_time="2026-12-06T10:00:00+08:00"),
            build_state_maintenance_tail(current_time="2026-12-06T11:00:00+08:00"),
            build_agenda_tail(current_time="2026-12-06T12:00:00+08:00"),
            build_diary_tail(target_date="2026-12-06"),
            build_dream_tail(target_date="2026-12-07"),
        )
        self.assertEqual(tuple(t.channel for t in tails), ALL_PREFIX_CHANNELS)
        self.assertTrue(all(isinstance(t, ZoneBDynamicTail) and not t.is_empty for t in tails))
        empty_tail = build_zone_b_tail(PrefixChannel.FOREGROUND_CHAT)
        self.assertTrue(empty_tail.is_empty)
        self.assertEqual(empty_tail.attach_to_user_message("你好"), "你好")


class IdentityRotationAndIsolationTests(unittest.TestCase):
    """Verify automatic rotation on any identity field change and zero cross-role bleed."""

    def test_any_identity_dimension_change_rotates_bundle_without_cross_role_bleed(self):
        builder = RoleSystemPrefixBuilder(max_entries=32, volatile_policy=VolatilePolicy.STRICT)

        base = _sample_source(role_id="role-alpha", binding_rev=1)
        b_base = builder.build_zone_a_from_source(base)

        # 1. Switch role_id -> completely isolated role, zero cross-role bleed.
        other_role = _sample_source(
            role_id="role-beta",
            binding_rev=1,
            persona="你是沉稳的图书管理员周砚，声音低缓克制。",
            role_profile="- 姓名：周砚\n- 职业：古籍修复师",
            worldview="所处世界：细雨常落的内陆古城。",
        )
        b_other_role = builder.build_zone_a_from_source(other_role)
        self.assertNotEqual(b_base.identity, b_other_role.identity)
        self.assertNotEqual(b_base.sha256, b_other_role.sha256)
        self.assertIn("林澄", b_base.rendered_system_text)
        self.assertNotIn("周砚", b_base.rendered_system_text)
        self.assertIn("周砚", b_other_role.rendered_system_text)
        self.assertNotIn("林澄", b_other_role.rendered_system_text)

        # 2. Mutate persona (persona_hash changes) -> automatic rotation.
        persona_v2 = _sample_source(
            role_id="role-alpha",
            binding_rev=1,
            persona=PERSONA_A + "最近迷上了胶片摄影。",
        )
        b_persona_v2 = builder.build_zone_a_from_source(persona_v2)
        self.assertNotEqual(b_base.identity.persona_hash, b_persona_v2.identity.persona_hash)
        self.assertNotEqual(b_base.sha256, b_persona_v2.sha256)
        diff_p = diff_zone_a_bundles(b_base, b_persona_v2)
        self.assertTrue(diff_p.identity_changed)
        self.assertIn("persona_hash", diff_p.changed_identity_fields)
        self.assertIn("persona", diff_p.modified_blocks)
        self.assertFalse(diff_p.unexpected_drift)

        # 3. Switch worldview (worldview_hash changes) -> automatic rotation.
        worldview_v2 = _sample_source(
            role_id="role-alpha",
            binding_rev=1,
            worldview="所处世界：云端浮空群岛上的星象学院，飞艇往来其间。",
        )
        b_world_v2 = builder.build_zone_a_from_source(worldview_v2)
        self.assertNotEqual(b_base.identity.worldview_hash, b_world_v2.identity.worldview_hash)
        self.assertNotEqual(b_base.sha256, b_world_v2.sha256)
        diff_w = b_base.diff(b_world_v2)
        self.assertEqual(diff_w.changed_identity_fields, ("worldview_hash",))
        self.assertEqual(diff_w.modified_blocks, ("worldview",))

        # 4. Bump binding_rev -> automatic cache miss / new generation.
        rev_v2 = _sample_source(role_id="role-alpha", binding_rev=2)
        misses_before = builder.cache_stats().misses
        b_rev_v2 = builder.build_zone_a_from_source(rev_v2)
        self.assertEqual(builder.cache_stats().misses, misses_before + 1)
        self.assertNotEqual(b_base.identity, b_rev_v2.identity)
        self.assertEqual(b_base.diff(b_rev_v2).changed_identity_fields, ("binding_rev",))

        # Original role-alpha rev=1 still intact and unpolluted.
        b_base_again = builder.build_zone_a_from_source(base)
        self.assertIs(b_base_again, b_base)

    def test_immutability_and_strict_validation(self):
        ident = RolePrefixIdentity("role-1", 1, "ph-1", "wh-1")
        with self.assertRaises(FrozenInstanceError):
            ident.binding_rev = 2  # type: ignore[misc]

        for bad_kwargs in (
            {"role_id": "", "binding_rev": 1, "persona_hash": "p"},
            {"role_id": " role-1 ", "binding_rev": 1, "persona_hash": "p"},
            {"role_id": "role-1\n", "binding_rev": 1, "persona_hash": "p"},
            {"role_id": "role-1", "binding_rev": -1, "persona_hash": "p"},
            {"role_id": "role-1", "binding_rev": True, "persona_hash": "p"},
            {"role_id": "role-1", "binding_rev": 1, "persona_hash": ""},
            {"role_id": "role-1", "binding_rev": 1, "persona_hash": "p", "worldview_hash": " w "},
        ):
            with self.subTest(bad=bad_kwargs):
                with self.assertRaises(ValueError):
                    RolePrefixIdentity(**bad_kwargs)  # type: ignore[arg-type]

        bundle = build_zone_a_bundle(ident, persona=PERSONA_A)
        with self.assertRaises(TypeError):
            bundle.block_hashes["persona"] = "tampered"  # type: ignore[index]
        with self.assertRaises(ValueError):
            ZoneAPrefixBundle(ident, bundle.blocks, bundle.rendered_system_text, "0" * 64, bundle.block_hashes)

        empty_bundle = build_zone_a_bundle(ident)
        self.assertEqual(empty_bundle.rendered_system_text, "")
        self.assertEqual(empty_bundle.sha256, EMPTY_TEXT_SHA256)
        self.assertEqual(empty_bundle.blocks, ())

        with self.assertRaises(ValueError):
            build_zone_b_tail("unknown_channel")


class PureAssemblyAndSanitizationTests(unittest.TestCase):
    """Verify volatile metadata stripping, canonical ordering, and newline normalization."""

    def test_strips_microsecond_and_iso_metadata_fields_for_byte_stability(self):
        ident = RolePrefixIdentity("role-lin", 3, "p-hash", "w-hash")

        # Real-world growth/self_review multi-line _MaterialSection shape with microsecond context_at.
        growth_t1 = (
            "【角色成长】\n"
            "这是人类确认的角色技能与长期目标。\n"
            '[{"content":{"context_at":"2026-12-06T04:45:10.123456+00:00","selection_partial":false},'
            '"kind":"role_growth_context"},{"content":{"skill":"水彩","stage":"稳步练习"},'
            '"kind":"growth"}]'
        )
        growth_t2 = (
            "【角色成长】\n"
            "这是人类确认的角色技能与长期目标。\n"
            '[{"content":{"selection_partial":false,"context_at":"2026-12-06T09:12:59.987654+00:00"},'
            '"kind":"role_growth_context"},{"content":{"stage":"稳步练习","skill":"水彩"},'
            '"kind":"growth"}]'
        )

        # Duck-typed ContextContribution-like objects with volatile captured_at/observed_at.
        contrib_t1 = SimpleNamespace(
            purpose="self_review_guidance",
            state="ready",
            payload=json.dumps({
                "captured_at": "2026-12-06T04:45:10.123456+00:00",
                "observed_at": "2026-12-06T04:45:10Z",
                "observation": "回复保持轻松自然",
            }, ensure_ascii=False),
        )
        contrib_t2 = SimpleNamespace(
            purpose="self_review_guidance",
            state="ready",
            payload=json.dumps({
                "observation": "回复保持轻松自然",
                "captured_at": "2026-12-06T22:59:59.000001+00:00",
                "observed_at": "2026-12-06T22:59:59Z",
            }, ensure_ascii=False),
        )

        # Dict metadata with static birthday + coarse routine preserved, volatile timestamps stripped.
        profile_t1 = {
            "name": "林澄",
            "birthday": "2001-05-12",
            "sleep_time": "23:00",
            "updated_at": datetime(2026, 12, 6, 4, 45, 10, 123456, tzinfo=timezone.utc),
            "last_seen": "2026-12-06T04:45:10+08:00",
            "meta": {"context_at": "2026-12-06T04:45:10.123456+00:00"},
        }
        profile_t2 = {
            "sleep_time": "23:00",
            "birthday": "2001-05-12",
            "name": "林澄",
            "updated_at": datetime(2026, 12, 6, 20, 10, 5, 654321, tzinfo=timezone.utc),
            "last_seen": "2026-12-06T20:10:05+08:00",
            "meta": {"context_at": "2026-12-06T20:10:05.654321+00:00"},
        }

        b1 = build_zone_a_bundle(
            ident,
            persona=PERSONA_A,
            role_profile=profile_t1,
            worldview=WORLDVIEW_A,
            stable_rules=RULES_A,
            pinned_blocks=(growth_t1, contrib_t1),
            volatile_policy=VolatilePolicy.STRICT,
        )
        b2 = build_zone_a_bundle(
            ident,
            persona=PERSONA_A,
            role_profile=profile_t2,
            worldview=WORLDVIEW_A,
            stable_rules=RULES_A,
            pinned_blocks=(contrib_t2, growth_t2),  # reversed order!
            volatile_policy=VolatilePolicy.STRICT,
        )

        self.assertEqual(b1.rendered_system_text, b2.rendered_system_text)
        self.assertEqual(b1.sha256, b2.sha256)
        self.assertEqual(dict(b1.block_hashes), dict(b2.block_hashes))
        self.assertIn("2001-05-12", b1.rendered_system_text)
        self.assertIn("23:00", b1.rendered_system_text)
        self.assertNotIn("context_at", b1.rendered_system_text)
        self.assertNotIn("captured_at", b1.rendered_system_text)
        self.assertNotIn("last_seen", b1.rendered_system_text)

    def test_deterministic_block_sorting_and_crlf_normalization(self):
        ident = RolePrefixIdentity("role-sort", 1, "p", "w")
        b_blocks_a = build_zone_a_bundle(
            ident,
            extra_blocks=[
                ZoneABlock(ZoneABlockKind.STABLE_RULES, RULES_A, title="稳定准则"),
                ZoneABlock(ZoneABlockKind.WORLDVIEW, WORLDVIEW_A, title="世界观设定"),
                ZoneABlock(ZoneABlockKind.ROLE_PROFILE, PROFILE_A.replace("\n", "\r\n"), title="角色稳定档案"),
                ZoneABlock(ZoneABlockKind.PERSONA, PERSONA_A + "   \r\n"),
            ],
            volatile_policy=VolatilePolicy.STRICT,
        )
        b_blocks_b = build_zone_a_bundle(
            ident,
            persona=PERSONA_A,
            role_profile=PROFILE_A,
            worldview=WORLDVIEW_A,
            stable_rules=RULES_A,
            volatile_policy=VolatilePolicy.STRICT,
        )
        self.assertEqual(b_blocks_a.rendered_system_text, b_blocks_b.rendered_system_text)
        self.assertEqual(b_blocks_a.sha256, b_blocks_b.sha256)
        self.assertEqual(
            tuple(block.kind for block in b_blocks_a.blocks),
            ("persona", "role_profile", "worldview", "stable_rules"),
        )

    def test_preheaded_role_profile_does_not_duplicate_section_header_and_drift_diff(self):
        ident = RolePrefixIdentity("role-head", 1, "p-head", "w-head")
        preheaded = "【角色稳定档案】\n" + PROFILE_A
        b_plain = build_zone_a_bundle(ident, persona=PERSONA_A, role_profile=PROFILE_A, volatile_policy="strict")
        b_preheaded = build_zone_a_bundle(ident, persona=PERSONA_A, role_profile=preheaded, volatile_policy="strict")
        self.assertEqual(b_plain.rendered_system_text, b_preheaded.rendered_system_text)
        self.assertEqual(b_plain.sha256, b_preheaded.sha256)
        self.assertEqual(b_preheaded.rendered_system_text.count("【角色稳定档案】"), 1)

        # Simulate unexpected drift under identical identity (e.g., caller bypass) -> unexpected_drift=True.
        b_drifted = build_zone_a_bundle(
            ident,
            persona=PERSONA_A,
            role_profile=PROFILE_A + "\n- 备注：临时改动",
            volatile_policy="strict",
        )
        drift = diff_zone_a_bundles(b_plain, b_drifted)
        self.assertTrue(drift.unexpected_drift)
        self.assertFalse(drift.identity_changed)
        self.assertEqual(drift.modified_blocks, ("role_profile",))

        # Multiple untitled pinned blocks sort deterministically with unique keys.
        b_order_1 = build_zone_a_bundle(
            ident.with_updates(binding_rev=2),
            persona=PERSONA_A,
            pinned_blocks=("静态背景甲", "静态背景乙"),
            volatile_policy="strict",
        )
        b_order_2 = build_zone_a_bundle(
            ident.with_updates(binding_rev=2),
            persona=PERSONA_A,
            pinned_blocks=("静态背景乙", "静态背景甲"),
            volatile_policy="strict",
        )
        self.assertEqual(b_order_1.sha256, b_order_2.sha256)
        self.assertEqual(len(b_order_1.block_hashes), 3)
        self.assertEqual(dict(b_order_1.block_hashes), dict(b_order_2.block_hashes))

    def test_strip_volatile_metadata_is_pure_and_respects_preserve_keys(self):
        raw = {
            "context_at": "2026-12-06T04:45:10.123456+00:00",
            "birthday": "2001-05-12",
            "custom_stamp": "2026-12-06T04:45:10.999999+00:00",
        }
        snapshot = dict(raw)
        cleaned = strip_volatile_metadata(raw)
        self.assertEqual(raw, snapshot)  # pure: input untouched
        self.assertEqual(cleaned, {"birthday": "2001-05-12"})

        preserved = strip_volatile_metadata(raw, preserve_keys=frozenset({"context_at"}))
        self.assertIn("context_at", preserved)
        self.assertNotIn("custom_stamp", preserved)


class VolatileTokenDetectionTests(unittest.TestCase):
    """Verify detect_volatile_tokens catches all high-risk patterns without false positives."""

    def test_detects_microsecond_iso_second_clock_metadata_keys_and_epoch(self):
        samples = (
            ("2026-12-06T04:45:10.123456+00:00", "iso_microsecond_timestamp"),
            ("记录时间 2026-12-06T04:45:10Z", "iso_datetime_second"),
            ("此刻钟点 14:32:08", "realtime_clock_second"),
            ("当前时间：14:32", "realtime_clock_second"),
            ('{"context_at":"2026-12-06"}', "volatile_metadata_key"),
            ('{"timestamp": 1765000000}', "unix_epoch_timestamp"),
            ('{"turn_id":"turn-8899"}', "ephemeral_turn_marker"),
            ("<companion_v2_native_functional_command>", "ephemeral_turn_marker"),
        )
        for text, expected_code in samples:
            with self.subTest(text=text, expected=expected_code):
                findings = detect_volatile_tokens(text)
                self.assertTrue(
                    any(item.code == expected_code for item in findings),
                    f"expected {expected_code} in {findings}",
                )

    def test_detects_all_real_channel_json_protocols(self):
        protocols = (
            ("contact_format", CONTACT_FORMAT),
            ("contact_plan_format", CONTACT_PLAN_FORMAT),
            ("contact_write_format", CONTACT_WRITE_FORMAT),
            ("state_maintenance_format", STATE_MAINTENANCE_FORMAT),
            ("journal_diary_format", JOURNAL_DIARY_FORMAT),
            ("journal_dream_format", JOURNAL_DREAM_FORMAT),
            ("english_json_directive", "Return only a valid JSON object with fields decision and text."),
        )
        for name, protocol in protocols:
            with self.subTest(protocol=name):
                findings = detect_volatile_tokens(protocol)
                self.assertTrue(
                    any(item.code == "channel_json_protocol" for item in findings),
                    f"protocol {name} was not flagged: {findings}",
                )

    def test_zero_false_positives_on_clean_persona_profile_and_worldview(self):
        clean_text = "\n\n".join((PERSONA_A, PROFILE_A, WORLDVIEW_A, RULES_A))
        self.assertEqual(detect_volatile_tokens(clean_text), ())

    def test_strict_mode_raises_without_caching_and_warn_mode_logs_warning(self):
        ident = RolePrefixIdentity("role-dirty", 1, "p-dirty", "w-dirty")
        polluted_persona = PERSONA_A + "\n当前时间：2026-12-06T08:15:30.123456+08:00"

        strict_builder = RoleSystemPrefixBuilder(volatile_policy=VolatilePolicy.STRICT)
        with self.assertRaises(VolatilePrefixError) as ctx:
            strict_builder.build_zone_a(ident, persona=polluted_persona)
        self.assertTrue(any(f.code == "iso_microsecond_timestamp" for f in ctx.exception.findings))
        self.assertIsNone(strict_builder.get_cached(ident))
        self.assertEqual(strict_builder.cache_stats().size, 0)

        # Warn mode logs WARNING and attaches findings; subsequent strict=True call still rejects.
        test_logger = logging.getLogger("test.role_system_prefix.warn")
        warn_builder = RoleSystemPrefixBuilder(volatile_policy=VolatilePolicy.WARN, log=test_logger)
        with self.assertLogs(test_logger, level="WARNING") as captured:
            warn_bundle = warn_builder.build_zone_a(ident, persona=polluted_persona)
        self.assertFalse(warn_bundle.is_clean)
        self.assertTrue(any("Zone A volatile token warning" in msg for msg in captured.output))
        self.assertIsNotNone(warn_builder.get_cached(ident))
        with self.assertRaises(VolatilePrefixError):
            warn_builder.build_zone_a(ident, persona=polluted_persona, strict=True)

        # Disabling auto-strip also catches leaked JSON metadata envelope directly.
        with self.assertRaises(VolatilePrefixError):
            build_zone_a_bundle(
                ident,
                persona=PERSONA_A,
                pinned_blocks=['{"context_at":"2026-12-06T04:45:10.123456+00:00"}'],
                strip_metadata=False,
                volatile_policy=VolatilePolicy.STRICT,
            )


class LruEvictionConcurrencyAndZeroIoTests(unittest.TestCase):
    """Verify bounded LRU eviction, zero SQLite IO, and multithreaded safety."""

    def test_bounded_lru_eviction_and_invalidation(self):
        builder = RoleSystemPrefixBuilder(max_entries=3, volatile_policy=VolatilePolicy.STRICT)
        id_a = RolePrefixIdentity("role-a", 1, "pa", "wa")
        id_b = RolePrefixIdentity("role-b", 1, "pb", "wb")
        id_c = RolePrefixIdentity("role-c", 1, "pc", "wc")
        id_d = RolePrefixIdentity("role-d", 1, "pd", "wd")

        builder.build_zone_a(id_a, persona="A")
        builder.build_zone_a(id_b, persona="B")
        builder.build_zone_a(id_c, persona="C")
        self.assertEqual(builder.cache_stats().size, 3)

        # Touch id_a so id_b becomes the least-recently-used entry.
        builder.build_zone_a(id_a, persona="A")
        self.assertEqual(builder.cache_stats().hits, 1)

        # Inserting id_d must evict id_b (not id_a).
        builder.build_zone_a(id_d, persona="D")
        stats = builder.cache_stats()
        self.assertEqual(stats.size, 3)
        self.assertEqual(stats.evictions, 1)
        self.assertIsNone(builder.get_cached(id_b))
        self.assertIsNotNone(builder.get_cached(id_a))
        self.assertIsNotNone(builder.get_cached(id_c))
        self.assertIsNotNone(builder.get_cached(id_d))

        # Invalidate by role_id evicts only matching role entries.
        removed = builder.invalidate(role_id="role-a")
        self.assertEqual(removed, 1)
        self.assertIsNone(builder.get_cached(id_a))
        self.assertEqual(builder.cache_stats().size, 2)

        # Clear removes all remaining entries.
        self.assertEqual(builder.clear(), 2)
        self.assertEqual(builder.cache_stats().size, 0)

    def test_zero_sqlite_io_across_all_channels(self):
        builder = RoleSystemPrefixBuilder(max_entries=16, volatile_policy=VolatilePolicy.STRICT)
        source = _sample_source()
        with patch.object(sqlite3, "connect", side_effect=AssertionError("SQLite IO forbidden")):
            for channel in ALL_PREFIX_CHANNELS:
                prompt = builder.compose(
                    channel,
                    source,
                    current_time="2026-12-06T12:00:00.000001+08:00",
                    dynamic_fragments={"channel": channel.value},
                )
                self.assertEqual(prompt.zone_a.identity, source.identity)

    def test_multithreaded_concurrent_access_eviction_and_isolation(self):
        builder = RoleSystemPrefixBuilder(max_entries=8, volatile_policy=VolatilePolicy.STRICT)
        sources = [
            _sample_source(
                role_id=f"role-{idx}",
                binding_rev=(idx % 3) + 1,
                persona=f"你是独立角色编号 {idx}，保持温柔自然的对话方式。",
                role_profile=f"- 姓名：角色{idx}",
                worldview=f"所处世界：第 {idx} 号港湾小镇。",
            )
            for idx in range(20)
        ]
        expected_sha = {
            src.identity: build_zone_a_bundle(
                src.identity,
                persona=src.persona,
                role_profile=src.role_profile,
                worldview=src.worldview,
                stable_rules=src.stable_rules,
                volatile_policy=VolatilePolicy.STRICT,
            ).sha256
            for src in sources
        }

        barrier = threading.Barrier(16)
        errors: list[BaseException] = []
        error_lock = threading.Lock()

        def worker(worker_id: int) -> None:
            try:
                barrier.wait(timeout=5.0)
                for step in range(150):
                    src = sources[(worker_id * 7 + step) % len(sources)]
                    channel = ALL_PREFIX_CHANNELS[(worker_id + step) % len(ALL_PREFIX_CHANNELS)]
                    prompt = builder.compose(
                        channel,
                        src,
                        current_time=f"2026-12-06T10:{step % 60:02d}:{worker_id % 60:02d}.123456+08:00",
                        dynamic_fragments={"worker": worker_id, "step": step},
                    )
                    if prompt.zone_a.identity != src.identity:
                        raise AssertionError("identity mismatch under concurrency")
                    if prompt.zone_a.sha256 != expected_sha[src.identity]:
                        raise AssertionError("sha256 mismatch under concurrency")
                    if f"独立角色编号 {int(src.identity.role_id.split('-')[1])}" not in prompt.system_prompt:
                        raise AssertionError("cross-role content bleed detected")
                    if step % 47 == 0:
                        builder.invalidate(role_id=src.identity.role_id)
            except BaseException as exc:  # pragma: no cover - surfaced below
                with error_lock:
                    errors.append(exc)

        with ThreadPoolExecutor(max_workers=16) as pool:
            futures = [pool.submit(worker, wid) for wid in range(16)]
            for fut in futures:
                fut.result()

        self.assertEqual(errors, [])
        stats = builder.cache_stats()
        self.assertLessEqual(stats.size, builder.max_entries)
        self.assertEqual(stats.hits + stats.misses, 16 * 150)
        self.assertGreater(stats.evictions, 0)


class AstArchitectureBoundaryTests(unittest.TestCase):
    """Enforce zero reverse dependency from companion_v2 to astrbot_host or host SDKs."""

    def test_role_system_prefix_module_has_zero_forbidden_imports(self):
        module_path = Path(rsp.__file__).resolve()
        tree = ast.parse(module_path.read_text(encoding="utf-8-sig"), filename=str(module_path))

        imported_roots: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported_roots.add(alias.name.split(".", 1)[0])
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imported_roots.add(node.module.split(".", 1)[0])

        for forbidden in ("astrbot_host", "astrbot", "sqlite3", "aiohttp", "httpx", "requests"):
            self.assertNotIn(
                forbidden,
                imported_roots,
                f"Forbidden dependency {forbidden!r} imported by role_system_prefix.py",
            )
        # Pure stdlib-only foundation guarantees zero circular or layer coupling.
        non_stdlib = imported_roots - set(sys.stdlib_module_names)
        self.assertEqual(non_stdlib, set(), f"Unexpected non-stdlib imports: {sorted(non_stdlib)}")


if __name__ == "__main__":
    unittest.main()
