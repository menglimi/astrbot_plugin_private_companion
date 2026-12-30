"""QQ SelfProfilePort and 5-axis mixed affect + slow-burn milestone tests."""

from __future__ import annotations

import ast
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import tests.astrbot_data_root  # noqa: F401
from astrbot_host.onebot_self_profile import OneBotSelfProfilePort, self_profile_tool_schema
from companion_v2.ports.self_profile import (
    AVATAR_SOURCE_KINDS,
    SelfProfileLedger,
    SelfProfilePolicy,
    SelfProfileService,
)
from companion_v2.relationships.affect_dynamics import (
    MAX_RELATIONSHIP_MILESTONES,
    SLOW_BURN_DAILY_CAPS,
    AffectDynamicsStore,
    AffectSettings,
    InteractionDynamics,
    InteractionSignal,
    MicroEmotionVector,
    apply_interaction_turn,
    apply_piggyback_appraisal,
    decay_dynamics,
    parse_piggyback_appraisal,
    project_affect_zone_c_hint,
    slow_burn_guarded_floor,
)
from companion_v2.storage.runtime import StorageRuntime


T0 = datetime(2026, 12, 29, 10, 0, 0, tzinfo=timezone.utc)
REPO_ROOT = Path(__file__).resolve().parents[1]


class _FakeOneBotClient:
    def __init__(self, self_id: str, platform_name: str = "aiocqhttp"):
        self.self_id = self_id
        self.platform_name = platform_name
        self.calls: list[tuple[str, dict]] = []

    async def call_action(self, action: str, **params):
        self.calls.append((action, dict(params)))
        return {"status": "ok", "retcode": 0}


class SelfProfilePortDomainTests(unittest.IsolatedAsyncioTestCase):
    def test_profile_permissions_require_boolean_opt_in(self):
        for flag in ("self_profile_allow_avatar", "self_profile_allow_signature",
                     "self_profile_allow_nickname", "self_profile_allow_group_card",
                     "self_profile_proactive_enabled"):
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                SelfProfilePolicy.from_mapping({flag: "false"})

    def test_pure_domain_self_profile_port_has_zero_astrbot_imports(self):
        src = (REPO_ROOT / "companion_v2" / "ports" / "self_profile.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertFalse(alias.name.startswith(("astrbot", "astrbot_host")))
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                self.assertFalse(mod.startswith(("astrbot", "astrbot_host")))

    async def test_independent_toggles_three_avatar_sources_cooldown_and_one_click_rollback(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            avatars_dir = root / "avatars"
            avatars_dir.mkdir(parents=True, exist_ok=True)
            png_magic = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
            prev_avatar = avatars_dir / "prev.png"
            prev_avatar.write_bytes(png_magic)
            runtime = StorageRuntime.open(data_root=root, installation_id="inst-c5")
            try:
                bot_a = _FakeOneBotClient("10001")
                bot_b = _FakeOneBotClient("20002")
                clients = {"10001": bot_a, "20002": bot_b}
                port = OneBotSelfProfilePort(
                    client_resolver=lambda aid: clients.get(aid),
                    allowed_media_roots=(avatars_dir,),
                )
                ledger = SelfProfileLedger(runtime)
                service = SelfProfileService(port, ledger, allowed_media_roots=(avatars_dir,))

                # Default policy disables all actions until explicitly enabled
                denied = await service.apply_change(
                    role_id="role-demo",
                    account_id="10001",
                    action="signature",
                    value="冬天的钢琴声。",
                    at=T0,
                )
                self.assertFalse(denied.ok)
                self.assertEqual(denied.status, "disabled")

                # Enable ONLY signature -> signature works, avatar/nickname remain disabled
                ledger.write_policy(
                    "role-demo",
                    "10001",
                    SelfProfilePolicy(self_profile_allow_signature=True, signature_cooldown_seconds=7200),
                )
                sig_ok = await service.apply_change(
                    role_id="role-demo",
                    account_id="10001",
                    action="signature",
                    value="雨天弹肖邦。",
                    previous_value="旧签名",
                    reason="下小雨心情正好",
                    at=T0,
                )
                self.assertTrue(sig_ok.ok)
                self.assertEqual(sig_ok.status, "applied")
                self.assertEqual(bot_a.calls[-1], ("set_self_longnick", {"longNick": "雨天弹肖邦。"}))
                self.assertEqual(bot_b.calls, [], "must strictly route to matching account_id only")

                av_still_disabled = await service.apply_change(
                    role_id="role-demo",
                    account_id="10001",
                    action="avatar",
                    value="file:///wardrobe/demo_winter.png",
                    source_kind="wardrobe",
                    at=T0,
                )
                self.assertEqual(av_still_disabled.status, "disabled")

                # Cooldown prevents rapid spam
                sig_cd = await service.apply_change(
                    role_id="role-demo",
                    account_id="10001",
                    action="signature",
                    value="三分钟后又改",
                    at=T0 + timedelta(minutes=3),
                )
                self.assertFalse(sig_cd.ok)
                self.assertEqual(sig_cd.status, "cooldown")
                self.assertGreater(sig_cd.cooldown_remaining_seconds, 6000)

                # 1-click rollback restores previous signature cleanly even during cooldown
                rb = await service.rollback(
                    role_id="role-demo",
                    account_id="10001",
                    change_id=sig_ok.rollback_id,
                    at=T0 + timedelta(minutes=5),
                )
                self.assertTrue(rb.ok)
                self.assertEqual(rb.status, "rolled_back")
                self.assertEqual(bot_a.calls[-1], ("set_self_longnick", {"longNick": "旧签名"}))

                # Enable avatar + nickname + group_card: all 3 avatar sources work freely when enabled.
                ledger.write_policy(
                    "role-demo",
                    "10001",
                    SelfProfilePolicy(
                        self_profile_allow_avatar=True,
                        self_profile_allow_nickname=True,
                        self_profile_allow_group_card=True,
                        avatar_cooldown_seconds=0,
                    ),
                )
                for idx, src_kind in enumerate(AVATAR_SOURCE_KINDS):
                    avatar_file = avatars_dir / f"{src_kind}_{idx}.png"
                    avatar_file.write_bytes(png_magic)
                    res = await service.apply_change(
                        role_id="role-demo",
                        account_id="10001",
                        action="avatar",
                        value=avatar_file.as_uri(),
                        previous_value=prev_avatar.as_uri(),
                        source_kind=src_kind,
                        at=T0 + timedelta(minutes=10 + idx),
                    )
                    self.assertTrue(res.ok, f"source_kind={src_kind} must succeed freely when allow_avatar=True")
                    self.assertEqual(bot_a.calls[-1][0], "set_qq_avatar")

                nick_res = await service.apply_change(
                    role_id="role-demo",
                    account_id="10001",
                    action="nickname",
                    value="小伴 (练琴中)",
                    previous_value="小伴",
                    at=T0 + timedelta(minutes=20),
                )
                self.assertTrue(nick_res.ok)
                self.assertEqual(bot_a.calls[-1], ("set_qq_profile", {"nickname": "小伴 (练琴中)"}))

                card_res = await service.apply_change(
                    role_id="role-demo",
                    account_id="10001",
                    action="group_card",
                    group_id="100000001",
                    value="小伴·冬日限定",
                    previous_value="小伴",
                    at=T0 + timedelta(minutes=25),
                )
                self.assertTrue(card_res.ok)
                self.assertEqual(
                    bot_a.calls[-1],
                    ("set_group_card", {"group_id": 100000001, "user_id": 10001, "card": "小伴·冬日限定"}),
                )

                # Non-OneBot platform degrades gracefully to unsupported
                non_onebot = await service.apply_change(
                    role_id="role-demo",
                    account_id="10001",
                    action="nickname",
                    value="TelegramNick",
                    platform="telegram",
                    at=T0 + timedelta(days=2),
                )
                self.assertFalse(non_onebot.ok)
                self.assertEqual(non_onebot.status, "unsupported")

                schema = self_profile_tool_schema()
                self.assertEqual(schema["name"], "companion_update_qq_profile")
            finally:
                runtime.close()


class MixedAffectAndSlowBurnTests(unittest.TestCase):
    def test_five_orthogonal_micro_emotions_coexist_and_project_zone_c_prose_without_numbers(self):
        state = InteractionDynamics(
            role_id="role-demo",
            user_key="user-1",
            updated_at=T0,
            micro_emotions=MicroEmotionVector(
                warmth=0.62,
                playfulness=0.48,
                mild_friction=0.36,
                guarded_bashful=0.15,
            ),
        )
        self.assertTrue(state.micro_emotions.is_mixed)
        hint = project_affect_zone_c_hint(state, at=T0 + timedelta(minutes=5))
        self.assertIn("半嗔半笑", hint)
        self.assertFalse(any(ch.isdigit() for ch in hint), "Zone C prose must never expose raw numeric scores")

        # Independent half-life decay: playfulness (25m) decays substantially faster than warmth (90m)
        decayed = decay_dynamics(state, at=T0 + timedelta(minutes=50))
        self.assertLess(decayed.micro_emotions.playfulness, decayed.micro_emotions.warmth * 0.4)
        self.assertGreater(decayed.micro_emotions.warmth, 0.35)

    def test_zero_extra_llm_piggyback_appraisal_active_expectation_and_milestone_cap(self):
        base = InteractionDynamics(role_id="role-demo", user_key="user-1", updated_at=T0)
        raw_json = (
            '{"appraisal_delta":{"warmth":0.30,"mild_friction":0.28,"playfulness":0.99},'
            '"expectation":{"cue":"看对方会不会顺着刚才那句哄回来","ttl_min":30}}'
        )
        parsed = parse_piggyback_appraisal(raw_json)
        self.assertIsNotNone(parsed)
        self.assertLessEqual(parsed.appraisal_delta["playfulness"], 0.35, "per-turn delta must be clamped")

        s1 = apply_piggyback_appraisal(base, raw_json, at=T0 + timedelta(minutes=1))
        self.assertIsNotNone(s1.active_expectation)
        self.assertEqual(s1.active_expectation.ttl_minutes, 30)
        self.assertGreaterEqual(s1.micro_emotions.expectation_tension, 0.30)
        hint1 = project_affect_zone_c_hint(s1, at=T0 + timedelta(minutes=2))
        self.assertIn("看对方会不会顺着刚才那句哄回来", hint1)

        # Next turn fulfills expectation -> turns expectation_tension into warmth + resonance & clears slot
        s2 = apply_piggyback_appraisal(
            s1,
            {
                "appraisal_delta": {"warmth": 0.15},
                "prev_expectation_outcome": "met",
                "milestone_event": {"summary": "第一次闹完小别扭后默契和好", "axis": "resonance"},
            },
            at=T0 + timedelta(minutes=6),
        )
        self.assertIsNone(s2.active_expectation)
        self.assertGreater(s2.micro_emotions.warmth, s1.micro_emotions.warmth)
        self.assertGreater(s2.relationship_axes.resonance, 0.5)
        self.assertEqual(len(s2.milestones), 1)

        # Expectation expires automatically after TTL
        s3 = apply_piggyback_appraisal(
            s2,
            {"expectation": {"cue": "等对方分享晚饭照片", "ttl_min": 20}},
            at=T0 + timedelta(minutes=10),
        )
        self.assertIsNotNone(s3.active_expectation)
        expired = decay_dynamics(s3, at=T0 + timedelta(minutes=35))
        self.assertIsNone(expired.active_expectation)

        # Immutable milestone ledger caps strictly at MAX_RELATIONSHIP_MILESTONES (8)
        cur = s2
        for i in range(12):
            cur = apply_piggyback_appraisal(
                cur,
                {"milestone_event": f"珍贵瞬间 #{i}"},
                at=T0 + timedelta(minutes=40 + i),
            )
        self.assertEqual(len(cur.milestones), MAX_RELATIONSHIP_MILESTONES)

    def test_slow_burn_mode_caps_daily_gains_and_relaxes_guarded_floor_over_time(self):
        settings = AffectSettings(relationship_slow_burn_enabled=True)
        state = InteractionDynamics(role_id="role-demo", user_key="user-slow", updated_at=T0)
        initial_floor = slow_burn_guarded_floor(state, settings)
        self.assertGreaterEqual(initial_floor, 0.35)

        # Spamming 80 warm turns in a single day MUST NOT exceed daily trust/resonance caps!
        cur = state
        for idx in range(80):
            cur = apply_interaction_turn(
                cur,
                InteractionSignal(kind="warm", intensity=1.0),
                at=T0 + timedelta(minutes=idx + 1),
                settings=settings,
            )
        self.assertLessEqual(cur.relationship_axes.trust, SLOW_BURN_DAILY_CAPS["trust"] + 1e-6)
        self.assertLessEqual(cur.relationship_axes.resonance, SLOW_BURN_DAILY_CAPS["resonance"] + 1e-6)
        self.assertLessEqual(cur.relationship_axes.familiarity, SLOW_BURN_DAILY_CAPS["familiarity"] + 1e-6)

        # Next day unlocks fresh daily budget, gradually lowering slow_burn_guarded_floor
        day2 = apply_interaction_turn(
            cur,
            InteractionSignal(kind="warm", intensity=1.0),
            at=T0 + timedelta(days=1, minutes=5),
            settings=settings,
        )
        self.assertGreater(day2.relationship_axes.trust, cur.relationship_axes.trust)
        self.assertLess(slow_burn_guarded_floor(day2, settings), initial_floor)

    def test_sqlite_store_roundtrip_and_legacy_dict_migration(self):
        with TemporaryDirectory() as directory:
            runtime = StorageRuntime.open(data_root=Path(directory), installation_id="inst-c5-affect")
            try:
                store = AffectDynamicsStore(runtime)
                store.write_settings(
                    "role-demo",
                    "user-1",
                    {"relationship_slow_burn_enabled": True},
                )
                updated = store.apply_piggyback(
                    "role-demo",
                    "user-1",
                    {
                        "appraisal_delta": {"warmth": 0.25, "guarded_bashful": 0.30},
                        "expectation": {"cue": "看对方明天还记不记得约定", "ttl_min": 45},
                        "milestone_event": "第一次记住彼此的小偏好",
                    },
                    at=T0,
                )
                reloaded = store.read_state("role-demo", "user-1")
                self.assertEqual(reloaded.micro_emotions.warmth, updated.micro_emotions.warmth)
                self.assertEqual(reloaded.micro_emotions.guarded_bashful, updated.micro_emotions.guarded_bashful)
                self.assertEqual(reloaded.active_expectation.cue, "看对方明天还记不记得约定")
                self.assertEqual(len(reloaded.milestones), 1)

                # Legacy pre-Wish-3 dict (without micro_emotions / relationship_axes) loads cleanly!
                legacy = InteractionDynamics.from_dict(
                    {"role_id": "role-demo", "user_key": "user-old", "affinity_score": 600.0},
                    role_id="role-demo",
                    user_key="user-old",
                )
                self.assertGreater(legacy.relationship_axes.trust, 45.0)
                self.assertEqual(legacy.micro_emotions.warmth, 0.0)
            finally:
                runtime.close()


if __name__ == "__main__":
    unittest.main()
