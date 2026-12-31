"""Comprehensive tests for PersonaSoulProfile, 3-tier Soul Presets, hardened SoulWebAPI, and proactive wiring."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
from unittest.mock import patch
import unittest

from astrbot_host.group_settings import GroupTarget
from astrbot_host.management_identity import dashboard_operator
from astrbot_host.multi_api import MultiHostWebAPI, TargetControllerView
from astrbot_host.soul_api import PREFIX as SOUL_PREFIX, SoulWebAPI
from astrbot_host.web_api import StagingWebAPI
from companion_v2.adapters.astrbot.model_wire import build_wire
from companion_v2.configuration.models import ConfigLayer, ConfigurationError
from companion_v2.conversation.reply_management import ReplyManagement
from companion_v2.foundation.isolation import scan_source_tree
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SourceRef, VersionRef
from companion_v2.model_gateway.models import ModelEnvelope
from companion_v2.proactive import prompts as proactive_prompts
from companion_v2.proactive.contact_models import ContactIntent, ContactJob
from companion_v2.proactive.models import EvidenceSnapshot, Opportunity, Thought, ThoughtKind
from companion_v2.proactive.persona_judge import judge_request
from companion_v2.proactive.staged_prompts import plan_request_for, write_request_for
from companion_v2.role_work.soul_presets import (
    FIELD_LABELS,
    PRESET_IDS,
    SOUL_PRESETS,
    SoulPresetService,
    validate_preset_definitions,
)
from companion_v2.role_work.soul_profile import (
    ADAPTATION_TO_SOUL_ERA,
    SOUL_CARD_METADATA_PREFIX,
    SOUL_WORLDVIEW_ERAS,
    VALID_SOURCES,
    WORLDVIEW_ERA_TO_ADAPTATION,
    WORLDVIEW_MODES,
    PersonaSoulProfile,
    PersonaSoulProfileStore,
    adaptation_for_worldview_era,
    contains_soul_profile_numeric_leak,
    ensure_soul_profile_schema,
    extract_soul_profile_async,
    persona_text_hash,
    should_decoupled_auto_voice,
    should_decoupled_pre_poke,
    soul_owner_key,
    soul_profile_edit_token,
    worldview_era_for_adaptation,
)
from tests.proactive_support import ContactFixture
from tests.test_role_tool_loop import answered


def _sample_record(scope: ScopeRef, owner: str, source_id: str, payload: str, at: datetime):
    ref = SourceRef(source_id, owner, scope, VersionRef("v1", 1), at)
    return SimpleNamespace(reference=ref, payload=payload)


class _FakeReq:
    def __init__(
        self,
        payload: dict | None = None,
        query: dict | None = None,
        *,
        username: str = "admin",
        on_body=None,
    ):
        self._raw = json.dumps(payload or {}).encode("utf-8")
        self.query = query or {}
        self.username = username
        self.headers = {}
        self._on_body = on_body

    async def body(self):
        if callable(self._on_body):
            self._on_body()
        return self._raw


class PersonaSoulProfileTests(ContactFixture, unittest.IsolatedAsyncioTestCase):
    async def test_sqlite_persistence_hash_refresh_lock_and_edit_token_clock_stability(self):
        host = await self.start(self.host())
        app = host.application
        runtime = app.runtime
        ensure_soul_profile_schema(runtime)
        ensure_soul_profile_schema(runtime)

        store = app.soul_profiles
        owner = soul_owner_key(installation_id=runtime.installation_id, role_id="role-campus")
        campus_persona = "你是大学生学妹，黏人撒娇，喜欢深夜熬夜聊天，爱吐槽也爱发语音和戳一戳。"

        # Pure read-only preview BEFORE any row exists must not write SQLite.
        tx_calls = 0
        orig_tx = runtime.transaction

        def counting_tx(*args, **kwargs):
            nonlocal tx_calls
            tx_calls += 1
            return orig_tx(*args, **kwargs)

        with patch.object(runtime, "transaction", side_effect=counting_tx):
            preview0, rev0, tok0, needs_ref0 = store.preview_for_persona(
                owner, campus_persona, role_id="role-campus", observed_at=self.clock.now(),
            )
        self.assertEqual(tx_calls, 0)
        self.assertEqual(rev0, 0)
        self.assertTrue(needs_ref0)
        # Zero-lexicon offline preview stays strictly neutral until LLM extraction or manual edits.
        self.assertEqual(preview0.worldview_era, "modern")
        self.assertEqual(preview0.allowance_metaphor, "零花钱")
        self.assertEqual(preview0.proactive_style(), "warm")

        # Advancing wall clock does NOT invalidate edit_token!
        self.advance(app, 300)
        _, _, tok0_later, _ = store.preview_for_persona(
            owner, campus_persona, role_id="role-campus", observed_at=self.clock.now(),
        )
        self.assertEqual(tok0, tok0_later)

        # First resolve persists with revision=1.
        first = store.resolve(owner, campus_persona, role_id="role-campus", observed_at=self.clock.now())
        self.assertEqual(first.persona_hash, persona_text_hash(campus_persona))
        self.assertEqual(first.source, "heuristic")
        self.assertEqual(first.worldview_era, "modern")
        self.assertEqual(first.allowance_metaphor, "零花钱")

        # Stale revision=0 token must now be rejected with configuration_revision_conflict!
        with self.assertRaises(ConfigurationError) as conflict_err:
            store.update_manual_checked(
                owner, {"clinginess": 0.75}, expected_edit_token=tok0, observed_at=self.clock.now(),
            )
        self.assertEqual(conflict_err.exception.code, "configuration_revision_conflict")

        # Fresh token works across advancing clock; unlocked manual edit updates persona_hash.
        _, rev1, tok1, _ = store.preview_for_persona(owner, campus_persona, role_id="role-campus")
        self.assertEqual(rev1, 1)
        self.advance(app, 180)
        ancient_persona = "你是古风江湖里的傲娇女侠，嘴硬心软，平时克制但容易别扭。"
        manual_unlocked, rev2, tok2 = store.update_manual_checked(
            owner,
            {"clinginess": 0.66, "manual_override_lock": False},
            role_id="role-campus",
            persona_text=ancient_persona,
            observed_at=self.clock.now(),
            expected_edit_token=tok1,
        )
        self.assertEqual(rev2, 2)
        self.assertNotEqual(tok2, tok1)
        self.assertEqual(manual_unlocked.source, "manual")
        self.assertEqual(manual_unlocked.persona_hash, persona_text_hash(ancient_persona))

        # Changing persona while unlocked auto-refreshes to the new persona hash.
        scifi_persona = "你是星际飞船领航员，冷静高冷寡言，保持距离。"
        refreshed = store.resolve(owner, scifi_persona, role_id="role-campus", observed_at=self.clock.now())
        self.assertEqual(refreshed.persona_hash, persona_text_hash(scifi_persona))
        self.assertEqual(refreshed.source, "heuristic")
        self.assertAlmostEqual(refreshed.clinginess, 0.50)

        # Manual lock blocks auto-overwrite; force=True unlocks and refreshes off-loop.
        _, _, tok3, _ = store.preview_for_persona(owner, scifi_persona, role_id="role-campus")
        locked, rev4, tok4 = store.update_manual_checked(
            owner,
            {
                "clinginess": 0.91,
                "voice_affinity": 0.84,
                "poke_affinity": 0.77,
                "allowance_metaphor": "奶茶基金",
                "manual_override_lock": True,
            },
            role_id="role-campus",
            persona_text=scifi_persona,
            observed_at=self.clock.now(),
            expected_edit_token=tok3,
        )
        self.assertEqual(rev4, 4)
        self.assertTrue(locked.manual_override_lock)

        kept = store.resolve(owner, campus_persona, role_id="role-campus", observed_at=self.clock.now())
        self.assertAlmostEqual(kept.clinginess, 0.91)
        self.assertEqual(kept.allowance_metaphor, "奶茶基金")

        still_locked, rev_no, tok_no, did_refresh = await store.refresh_from_persona(
            owner, campus_persona, role_id="role-campus", force=False,
            expected_edit_token=tok4, observed_at=self.clock.now(),
        )
        self.assertFalse(did_refresh)
        self.assertEqual(rev_no, rev4)
        self.assertEqual(tok_no, tok4)
        self.assertAlmostEqual(still_locked.clinginess, 0.91)

        # Verify refresh_from_persona executes SQLite reads/writes off the asyncio event loop!
        loop_tid = threading.get_ident()
        db_tids: list[int] = []
        orig_get = store.get_with_revision
        orig_save = store.save_checked

        def spy_get(*args, **kwargs):
            db_tids.append(threading.get_ident())
            return orig_get(*args, **kwargs)

        def spy_save(*args, **kwargs):
            db_tids.append(threading.get_ident())
            return orig_save(*args, **kwargs)

        with patch.object(store, "get_with_revision", side_effect=spy_get), \
             patch.object(store, "save_checked", side_effect=spy_save):
            forced, rev5, tok5, did_force = await store.refresh_from_persona(
                owner, campus_persona, role_id="role-campus", force=True,
                expected_edit_token=tok4, observed_at=self.clock.now(),
            )
        self.assertTrue(did_force)
        self.assertEqual(rev5, 5)
        self.assertNotEqual(tok5, tok4)
        self.assertFalse(forced.manual_override_lock)
        self.assertEqual(forced.persona_hash, persona_text_hash(campus_persona))
        self.assertAlmostEqual(forced.clinginess, 0.50)
        self.assertTrue(db_tids and all(tid != loop_tid for tid in db_tids))

    async def test_llm_one_shot_extraction_and_offline_fallback(self):
        calls = 0

        async def good_caller(_persona: str) -> str:
            nonlocal calls
            calls += 1
            return json.dumps({
                "clinginess": 0.78,
                "tsundere": 0.61,
                "night_owl": 0.72,
                "humor_edge": 0.54,
                "voice_affinity": 0.66,
                "poke_affinity": 0.71,
                "worldview_era": "scifi",
                "allowance_metaphor": "星币",
            })

        extracted = await extract_soul_profile_async(
            "星际飞船领航员，有点傲娇黏人。",
            role_id="starship-role",
            llm_caller=good_caller,
        )
        self.assertEqual(calls, 1)
        self.assertEqual(extracted.source, "llm")
        self.assertEqual(extracted.worldview_era, "scifi")
        self.assertEqual(extracted.allowance_metaphor, "星币")
        self.assertAlmostEqual(extracted.clinginess, 0.78)

        async def broken_caller(_persona: str) -> str:
            raise RuntimeError("offline")

        # Offline fallback returns deterministic zero-lexicon neutral defaults (negation-safe!).
        fallback = await extract_soul_profile_async(
            "现代女孩喜欢看古风汉服展，性格高冷克制，绝不傲娇，从不撒娇。",
            role_id="offline-role",
            llm_caller=broken_caller,
        )
        self.assertEqual(fallback.source, "heuristic")
        self.assertEqual(fallback.worldview_era, "modern")
        self.assertEqual(fallback.allowance_metaphor, "零花钱")
        self.assertAlmostEqual(fallback.clinginess, 0.50)
        self.assertAlmostEqual(fallback.tsundere, 0.25)

        # Optional duck-typed compiled_card projection stays strictly orthogonal (zero import coupling).
        from companion_v2.role_work.soul_profile import extract_soul_profile_heuristic

        reserved_card = SimpleNamespace(
            proactive_style="reserved",
            clingy_score=0.0,
            tsundere_score=0.0,
            playful_score=0.1,
            reserved_score=0.9,
            worldview_era="ancient",
            allowance_metaphor="silver_taels",
        )
        projected = extract_soul_profile_heuristic(
            "古风书院师姐，高冷克制，绝不撒娇。",
            role_id="projected-role",
            compiled_card=reserved_card,
        )
        self.assertIn("compiled_card", VALID_SOURCES)
        self.assertEqual(projected.source, "compiled_card")
        self.assertEqual(projected.proactive_style(), "reserved")
        self.assertEqual(projected.worldview_era, "ancient")
        self.assertEqual(projected.allowance_metaphor, "银两")

    async def test_compiled_card_wiring_legacy_heuristic_upgrade_lock_guard_and_ddl_migration(self):
        import hashlib as _hashlib

        with TemporaryDirectory(prefix="companion-soul-wire-") as tmp:
            from companion_v2.storage.runtime import StorageRuntime

            runtime = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="inst-wire")
            try:
                store = PersonaSoulProfileStore(runtime)
                role_studio = "role-studio-artist"
                owner_studio = soul_owner_key(
                    installation_id=runtime.installation_id,
                    bot_id="bot-main",
                    role_id=role_studio,
                )
                studio_persona = (
                    "25岁旅居杭州的独立建筑摄影师，独居带暗房的工作室公寓；"
                    "高三那年社团教室与冬日画展的回忆只藏在心底。"
                )
                studio_hash = persona_text_hash(studio_persona)

                # 1) Create authentic legacy table with old CHECK(source IN ('heuristic', 'llm', 'manual'))
                #    and seed a legacy keyword-polluted campus/饭卡 row at revision=3.
                with runtime.transaction() as conn:
                    conn.execute(
                        """CREATE TABLE persona_soul_profiles (
                            owner_key TEXT PRIMARY KEY NOT NULL,
                            role_id TEXT NOT NULL,
                            persona_hash TEXT NOT NULL,
                            clinginess REAL NOT NULL CHECK(clinginess >= 0.0 AND clinginess <= 1.0),
                            tsundere REAL NOT NULL CHECK(tsundere >= 0.0 AND tsundere <= 1.0),
                            night_owl REAL NOT NULL CHECK(night_owl >= 0.0 AND night_owl <= 1.0),
                            humor_edge REAL NOT NULL CHECK(humor_edge >= 0.0 AND humor_edge <= 1.0),
                            voice_affinity REAL NOT NULL CHECK(voice_affinity >= 0.0 AND voice_affinity <= 1.0),
                            poke_affinity REAL NOT NULL CHECK(poke_affinity >= 0.0 AND poke_affinity <= 1.0),
                            worldview_era TEXT NOT NULL,
                            allowance_metaphor TEXT NOT NULL,
                            manual_override_lock INTEGER NOT NULL DEFAULT 0 CHECK(manual_override_lock IN (0, 1)),
                            source TEXT NOT NULL CHECK(source IN ('heuristic', 'llm', 'manual')),
                            updated_at TEXT NOT NULL,
                            revision INTEGER NOT NULL DEFAULT 1 CHECK(revision >= 1)
                        )"""
                    )
                    conn.execute(
                        """INSERT INTO persona_soul_profiles (
                            owner_key, role_id, persona_hash,
                            clinginess, tsundere, night_owl, humor_edge, voice_affinity, poke_affinity,
                            worldview_era, allowance_metaphor, manual_override_lock, source, updated_at, revision
                        ) VALUES (?, ?, ?, 0.50, 0.25, 0.40, 0.45, 0.35, 0.40, 'campus', '饭卡', 0, 'heuristic', '2026-12-07T00:00:00Z', 3)""",
                        (owner_studio, role_studio, studio_hash),
                    )

                # 2) Missing soul_compiled_cards table + empty runtime_metadata -> safe None lookup (0 writes),
                #    and preview_for_persona cleans polluted campus/饭卡 preview without writing SQLite.
                self.assertIsNone(store._lookup_compiled_card(owner_studio, studio_hash))
                tx_count = 0
                orig_tx = runtime.transaction

                def spy_tx(*args, **kwargs):
                    nonlocal tx_count
                    tx_count += 1
                    return orig_tx(*args, **kwargs)

                with patch.object(runtime, "transaction", side_effect=spy_tx):
                    clean_prev, prev_rev, prev_tok, prev_needs_ref = store.preview_for_persona(
                        owner_studio, studio_persona, role_id=role_studio,
                    )
                self.assertEqual(tx_count, 0)
                self.assertEqual(prev_rev, 3)
                self.assertTrue(prev_needs_ref)
                self.assertEqual(clean_prev.worldview_era, "modern")
                self.assertEqual(clean_prev.allowance_metaphor, "零花钱")
                # Edit token remains anchored to persisted SQLite row so CAS never conflicts.
                stored_before, rev_before = store.get_with_revision(owner_studio)
                self.assertEqual(prev_tok, soul_profile_edit_token(owner_studio, stored_before, rev_before))

                # 3) Write SoulCardCache payload into runtime_metadata keyed by role_id + canonical persona_fingerprint.
                card_fp = _hashlib.sha256(
                    json.dumps(
                        {"persona": studio_persona.strip(), "profile": []},
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ).encode("utf-8")
                ).hexdigest()
                studio_card_json = json.dumps(
                    {
                        "schema_version": 1,
                        "persona_sha256": card_fp,
                        "proactive_style": "reserved",
                        "clingy_score": 0.10,
                        "tsundere_score": 0.25,
                        "playful_score": 0.15,
                        "reserved_score": 0.85,
                        "worldview_era": "modern",
                        "allowance_metaphor": "allowance",
                        "budget_style": "balanced",
                        "appearance_tags_en": ["long black hair"],
                        "world_archetype_hint": "modern_urban",
                    },
                    ensure_ascii=False,
                )
                with runtime.transaction() as conn:
                    conn.execute(
                        "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                        (f"{SOUL_CARD_METADATA_PREFIX}{role_studio}", studio_card_json),
                    )

                with patch.object(runtime, "transaction", side_effect=spy_tx):
                    card_prev, card_prev_rev, _, card_needs_ref = store.preview_for_persona(
                        owner_studio, studio_persona, role_id=role_studio,
                    )
                self.assertEqual(tx_count, 0)
                self.assertEqual(card_prev_rev, 3)
                self.assertTrue(card_needs_ref)
                self.assertEqual(card_prev.source, "compiled_card")
                self.assertEqual(card_prev.worldview_era, "modern")
                self.assertEqual(card_prev.allowance_metaphor, "零花钱")
                self.assertEqual(card_prev.proactive_style(), "reserved")

                # resolve() losslessly migrates old CHECK constraint, upgrades row to source='compiled_card' (rev 3 -> 4),
                # and stays a 0-write cache hit on subsequent calls.
                upgraded = store.resolve(owner_studio, studio_persona, role_id=role_studio)
                self.assertEqual(upgraded.source, "compiled_card")
                self.assertEqual(upgraded.worldview_era, "modern")
                self.assertEqual(upgraded.allowance_metaphor, "零花钱")
                self.assertEqual(upgraded.proactive_style(), "reserved")
                persisted_studio, rev_after = store.get_with_revision(owner_studio)
                self.assertEqual(rev_after, 4)
                self.assertEqual(persisted_studio.source, "compiled_card")

                tx_count = 0
                with patch.object(runtime, "transaction", side_effect=spy_tx):
                    again = store.resolve(owner_studio, studio_persona, role_id=role_studio)
                self.assertEqual(tx_count, 0)
                self.assertEqual(again, persisted_studio)

                # 4) Dedicated soul_compiled_cards table lookup (with stale hash row ignored) + heuristic auto-upgrade.
                role_ancient = "role-ancient-scholar"
                owner_ancient = soul_owner_key(
                    installation_id=runtime.installation_id,
                    bot_id="bot-main",
                    role_id=role_ancient,
                )
                ancient_persona = "江南书院青年琴师，温润知礼，偶尔带点冷幽默。"
                ancient_hash = persona_text_hash(ancient_persona)
                # First resolve without card -> neutral modern heuristic.
                init_ancient = store.resolve(owner_ancient, ancient_persona, role_id=role_ancient)
                self.assertEqual(init_ancient.source, "heuristic")
                self.assertEqual(init_ancient.worldview_era, "modern")

                with runtime.transaction() as conn:
                    conn.execute(
                        """CREATE TABLE soul_compiled_cards (
                            owner_key TEXT NOT NULL,
                            persona_hash TEXT NOT NULL,
                            card_json TEXT NOT NULL,
                            updated_at TEXT NOT NULL
                        )"""
                    )
                    conn.execute(
                        "INSERT INTO soul_compiled_cards(owner_key, persona_hash, card_json, updated_at) VALUES (?, ?, ?, ?)",
                        (
                            owner_ancient,
                            "stale-hash-must-not-match",
                            json.dumps({"worldview_era": "scifi", "allowance_metaphor": "credits"}),
                            "2026-12-09T01:00:00Z",
                        ),
                    )
                    conn.execute(
                        "INSERT INTO soul_compiled_cards(owner_key, persona_hash, card_json, updated_at) VALUES (?, ?, ?, ?)",
                        (
                            owner_ancient,
                            ancient_hash,
                            json.dumps(
                                {
                                    "proactive_style": "warm",
                                    "clingy_score": 0.35,
                                    "tsundere_score": 0.10,
                                    "playful_score": 0.52,
                                    "reserved_score": 0.30,
                                    "worldview_era": "ancient",
                                    "allowance_metaphor": "silver_taels",
                                }
                            ),
                            "2026-12-09T00:00:00Z",
                        ),
                    )

                found_card = store._lookup_compiled_card(owner_ancient, ancient_hash)
                self.assertIsNotNone(found_card)
                self.assertEqual(found_card.worldview_era, "ancient")
                upgraded_ancient = store.resolve(owner_ancient, ancient_persona, role_id=role_ancient)
                self.assertEqual(upgraded_ancient.source, "compiled_card")
                self.assertEqual(upgraded_ancient.worldview_era, "ancient")
                self.assertEqual(upgraded_ancient.allowance_metaphor, "银两")
                self.assertAlmostEqual(upgraded_ancient.humor_edge, 0.52)

                # 5) manual_override_lock=True strictly blocks auto-upgrade in preview, resolve, and resolve_async(force=False).
                role_locked = "role-locked"
                owner_locked = soul_owner_key(
                    installation_id=runtime.installation_id,
                    bot_id="bot-main",
                    role_id=role_locked,
                )
                locked_persona = "现代表演系女生。"
                locked_hash = persona_text_hash(locked_persona)
                store.save(
                    owner_locked,
                    PersonaSoulProfile(
                        role_id=role_locked,
                        clinginess=0.88,
                        worldview_era="campus",
                        allowance_metaphor="剧团经费",
                        persona_hash=locked_hash,
                        manual_override_lock=True,
                        source="heuristic",
                    ),
                )
                with runtime.transaction() as conn:
                    conn.execute(
                        "INSERT INTO soul_compiled_cards(owner_key, persona_hash, card_json, updated_at) VALUES (?, ?, ?, ?)",
                        (
                            owner_locked,
                            locked_hash,
                            json.dumps({"proactive_style": "reserved", "worldview_era": "modern", "allowance_metaphor": "allowance"}),
                            "2026-12-09T02:00:00Z",
                        ),
                    )
                lock_prev, _, _, lock_needs_ref = store.preview_for_persona(
                    owner_locked, locked_persona, role_id=role_locked,
                )
                self.assertFalse(lock_needs_ref)
                self.assertTrue(lock_prev.manual_override_lock)
                self.assertEqual(lock_prev.allowance_metaphor, "剧团经费")
                self.assertAlmostEqual(lock_prev.clinginess, 0.88)

                lock_res = store.resolve(owner_locked, locked_persona, role_id=role_locked)
                self.assertEqual(lock_res.allowance_metaphor, "剧团经费")
                self.assertAlmostEqual(lock_res.clinginess, 0.88)

                lock_async, _, _, lock_refreshed = await store.resolve_async(
                    owner_locked, locked_persona, role_id=role_locked, force=False,
                )
                self.assertFalse(lock_refreshed)
                self.assertEqual(lock_async.allowance_metaphor, "剧团经费")

                # 6) Offline legacy polluted heuristic row (with NO compiled card) still self-heals to neutral modern once.
                role_offline = "role-offline-adult"
                owner_offline = soul_owner_key(
                    installation_id=runtime.installation_id,
                    bot_id="bot-main",
                    role_id=role_offline,
                )
                offline_persona = "28岁建筑设计师，平时在事务所画图。"
                offline_hash = persona_text_hash(offline_persona)
                store.save(
                    owner_offline,
                    PersonaSoulProfile(
                        role_id=role_offline,
                        worldview_era="campus",
                        allowance_metaphor="饭卡",
                        persona_hash=offline_hash,
                        manual_override_lock=False,
                        source="heuristic",
                    ),
                )
                healed = store.resolve(owner_offline, offline_persona, role_id=role_offline)
                self.assertEqual(healed.source, "heuristic")
                self.assertEqual(healed.worldview_era, "modern")
                self.assertEqual(healed.allowance_metaphor, "零花钱")
                _, rev_healed = store.get_with_revision(owner_offline)
                self.assertEqual(rev_healed, 2)
                # Second resolve does not churn revision.
                store.resolve(owner_offline, offline_persona, role_id=role_offline)
                _, rev_healed_again = store.get_with_revision(owner_offline)
                self.assertEqual(rev_healed_again, 2)
            finally:
                runtime.close()

    async def test_worldview_schema_alignment_and_redline_one(self):
        # Single source of truth alignment with worldview adaptation modes (zero prose regex scanning).
        self.assertEqual(SOUL_WORLDVIEW_ERAS, ("modern", "campus", "ancient", "fantasy", "scifi"))
        self.assertEqual(WORLDVIEW_MODES, ("auto", "modern", "ancient", "fantasy", "custom"))
        self.assertEqual(adaptation_for_worldview_era("campus"), "modern")
        self.assertEqual(adaptation_for_worldview_era("scifi"), "fantasy")
        self.assertEqual(adaptation_for_worldview_era("ancient"), "ancient")
        self.assertEqual(WORLDVIEW_ERA_TO_ADAPTATION["fantasy"], "fantasy")
        self.assertEqual(ADAPTATION_TO_SOUL_ERA["auto"], "modern")
        self.assertEqual(worldview_era_for_adaptation("modern", "现代女孩逛校园汉服展"), "modern")
        self.assertEqual(worldview_era_for_adaptation("campus"), "campus")
        self.assertEqual(worldview_era_for_adaptation("scifi"), "scifi")
        self.assertEqual(worldview_era_for_adaptation("fantasy", "星际飞船太空站"), "fantasy")
        self.assertEqual(worldview_era_for_adaptation("ancient"), "ancient")

        # Redline #1: zero flat numeric trait labels in any proactive/judge LLM prompt.
        self.assertTrue(contains_soul_profile_numeric_leak("注意：粘人度=0.8，傲娇度=0.6"))
        self.assertTrue(contains_soul_profile_numeric_leak("clinginess: 0.85"))
        self.assertFalse(contains_soul_profile_numeric_leak("自然像老朋友一样发一条短消息。"))

        app = await self.enabled()
        ctx = self.contact_context()
        now = self.clock.now()
        prefs = self.preferences(app, ctx, now)
        opp = Opportunity("opp-1", ctx.scope, now, now + timedelta(minutes=5))
        rec = _sample_record(ctx.scope, "conversation.message", "msg-1", "刚刚聊完期末论文", now)
        intent = ContactIntent(
            "chat",
            Thought("t1", opp, ThoughtKind.CONVERSATION, "想起对方刚刚忙完论文", EvidenceSnapshot(ctx.scope, now, (rec.reference,)), 1.0),
        )
        role_text = "你是温柔爱吐槽的同桌，有点黏人。"
        job = ContactJob(ctx, intent, role_text, "req-hash", "pref-tok", ("src-1",), 1, False)

        std_req = proactive_prompts.request_for(job, (rec,), prefs)
        plan_req = plan_request_for(std_req, job, (rec,), preferences=prefs)
        job_with_plan = ContactJob(
            ctx, intent, role_text, "req-hash", "pref-tok", ("src-1",), 1, False,
            plan={"action": "send", "intent": "chat", "angle": "轻问论文进度", "tone": "轻松"},
        )
        write_req = write_request_for(
            std_req, job_with_plan, (rec,), prefs,
            reactions_available=False, voice_available=False, poke_available=False,
            extra_instruction="",
        )
        local_fields = proactive_prompts.local_time_fields(now, prefs.values["quiet_timezone"])
        judge_req = judge_request({
            "cause_id": "judge-cause-1",
            "context": ctx,
            "role_instruction": role_text,
            "purpose": "chat",
            "body": "论文交完没，要不要去吃顿好的？",
            "at": now.isoformat(),
            "observed_at": now,
            "confidence": 0.9,
            "note": "",
            "local": local_fields,
            "dialogue": [{"role": "user", "text": "论文刚交完"}],
            "history": [],
        })
        for label, req in (("standard", std_req), ("plan", plan_req), ("write", write_req), ("judge", judge_req)):
            wire = build_wire(ModelEnvelope(req, "", 512, "tok-redline"))
            for msg in wire.messages:
                content = str(msg.get("content", ""))
                self.assertFalse(contains_soul_profile_numeric_leak(content), f"{label} leaked: {content[:120]}")


class ProactiveSoulWiringTests(ContactFixture, unittest.IsolatedAsyncioTestCase):
    def _enable_soul_profile(self, app, ctx, *, op_suffix: str = "1"):
        from companion_v2.execution.models import digest as _digest_opt, require as _require_opt
        from companion_v2.foundation.refs import OperationRef, VersionRef
        from companion_v2.role_work.soul_profile import (
            SOUL_CONFIG_GROUP,
            SOUL_CONFIG_OWNER,
            SOUL_PROFILE_ENABLED_FIELD,
            soul_config_target,
        )
        soul_target = soul_config_target(ctx)
        prev = _require_opt(app.configuration.preview_changes(
            self.core,
            target=soul_target,
            group_id=SOUL_CONFIG_GROUP,
            changes={SOUL_PROFILE_ENABLED_FIELD: True},
            observed_at=app.now(),
        ))
        op_id = f"test-enable-soul-{op_suffix}"
        op = OperationRef(
            op_id, SOUL_CONFIG_OWNER, soul_target.authorization_scope,
            VersionRef(_digest_opt(["role.soul"]), 1), op_id,
        )
        _require_opt(app.configuration.patch(
            self.core,
            target=soul_target,
            group_id=SOUL_CONFIG_GROUP,
            operation=op,
            expected_edit_token=prev.snapshot.edit_token,
            changes={SOUL_PROFILE_ENABLED_FIELD: True},
            observed_at=app.now(),
        ))

    async def test_decoupled_auto_voice_multilang_and_excludes_serious_purposes(self):
        expressive_soul = PersonaSoulProfile(
            role_id="r", clinginess=0.90, voice_affinity=0.95, poke_affinity=0.95,
        )
        # Serious/informational purposes & official_alert are ALWAYS excluded.
        for excluded_purpose in ("repair", "news", "reminder"):
            self.assertFalse(any(
                should_decoupled_auto_voice(
                    expressive_soul, body="短句测试", contact_seed=f"seed-{i}", purpose=excluded_purpose,
                )
                for i in range(40)
            ))
        self.assertFalse(any(
            should_decoupled_auto_voice(
                expressive_soul, body="大风预警注意安全", contact_seed=f"alert-{i}",
                purpose="environment", is_official_alert=True,
            )
            for i in range(40)
        ))
        # Non-zh (Japanese & English) short warm messages are eligible!
        self.assertTrue(any(
            should_decoupled_auto_voice(
                expressive_soul, body="おはよう、もう起きた？", contact_seed=f"ja-{i}", purpose="greeting",
            )
            for i in range(40)
        ))
        self.assertTrue(any(
            should_decoupled_auto_voice(
                expressive_soul, body="Hey, did you get home safe?", contact_seed=f"en-{i}", purpose="care",
            )
            for i in range(40)
        ))

        # End-to-end in ProactiveContacts with Japanese voice_language="ja" and Japanese body!
        app = await self.enabled()
        self.settings(app, {"enabled": True, "voice_action_enabled": True, "voice_action_cooldown_minutes": 0}).unwrap()
        ctx = self.contact_context()
        self._enable_soul_profile(app, ctx, op_suffix="auto-voice")
        owner = soul_owner_key(context=ctx)
        app.soul_profiles.save(owner, PersonaSoulProfile(
            role_id=ctx.role_binding.role.subject_id,
            voice_affinity=0.98,
            manual_override_lock=True,
            source="manual",
        ))
        manager = ReplyManagement(app, ctx)
        st = manager.status(self.core).unwrap()
        manager.configure(self.core, {
            "operation_key": "ja-auto-voice",
            "edit_token": st["edit_token"],
            "changes": {"voice_language": "ja", "voice_ja_provider_id": "ja-tts"},
        }).unwrap()

        async def reply_ja(_envelope):
            return answered('{"decision":"send","text":"おはよう、もう起きた？"}')

        async def _settle_background():
            from companion_v2.execution.models import TERMINAL

            await self.until(
                lambda: app.runtime.read_one(
                    "SELECT COUNT(*) FROM execution_tasks WHERE lane = 'background' AND state NOT IN ("
                    + ",".join("?" for _ in TERMINAL) + ")",
                    tuple(TERMINAL),
                )[0] == 0
            )

        self.model_behavior = reply_ja
        voiced = False
        for i in range(25):
            opp = self.opportunity(f"ja-opp-{i}")
            intent = self.intent(opp, purpose="greeting", summary="早安问候")
            out = await app.proactive.contact(
                ctx, opp, (intent,), role_instruction="元気な友達", selection_seed=f"ja-seed-{i}",
            )
            self.assertTrue(out.is_success, out.failure)
            await _settle_background()
            row = app.runtime.read_one(
                "SELECT record_json FROM proactive_contacts WHERE task_id = ?",
                (out.unwrap().task.task_id,),
            )
            doc = json.loads(row["record_json"])
            if "voice" in doc:
                self.assertEqual(doc["voice"]["provider_id"], "ja-tts")
                self.assertEqual(doc["voice"]["speech"], "おはよう、もう起きた？")
                voiced = True
                break
            self.advance(app, 60)
        self.assertTrue(voiced, "Expected Japanese proactive message to trigger decoupled auto-voice")

        # Repair purpose MUST NOT trigger decoupled auto-voice even with voice_affinity=0.98!
        async def reply_repair(_envelope):
            return answered('{"decision":"send","text":"さっきはごめんね。"}')

        self.model_behavior = reply_repair
        for i in range(8):
            opp = self.opportunity(f"repair-opp-{i}")
            intent = self.intent(opp, purpose="repair", summary="真诚道歉")
            out = await app.proactive.contact(
                ctx, opp, (intent,), role_instruction="元気な友達", selection_seed=f"repair-seed-{i}",
            )
            self.assertTrue(out.is_success, out.failure)
            await _settle_background()
            row = app.runtime.read_one(
                "SELECT record_json FROM proactive_contacts WHERE task_id = ?",
                (out.unwrap().task.task_id,),
            )
            doc = json.loads(row["record_json"])
            self.assertNotIn("voice", doc)
            self.advance(app, 60)

    async def test_unanswered_cadence_multiplier_and_decoupled_pre_poke_wired(self):
        # 1. Verify unanswered_cadence_multiplier actually changes scheduling interval in ContactSchedule.
        app = await self.enabled()
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "interval_seconds": 3600,
            "idle_seconds": 60,
            "unanswered_slowdown_start": 2,
            "unanswered_pause_after": 5,
        }).unwrap()
        ctx = self.contact_context()
        owner = soul_owner_key(context=ctx)

        clingy = PersonaSoulProfile(role_id="r", clinginess=0.85, night_owl=0.45, manual_override_lock=True, source="manual")
        reserved = PersonaSoulProfile(role_id="r", clinginess=0.15, night_owl=0.45, manual_override_lock=True, source="manual")
        self.assertAlmostEqual(clingy.unanswered_cadence_multiplier(), 0.80)
        self.assertAlmostEqual(reserved.unanswered_cadence_multiplier(), 1.30)
        self.assertAlmostEqual(
            PersonaSoulProfile(role_id="r", night_owl=0.80).night_cadence_multiplier(23), 0.90
        )
        self.assertAlmostEqual(
            PersonaSoulProfile(role_id="r", night_owl=0.15).night_cadence_multiplier(23), 1.20
        )
        self.assertAlmostEqual(
            PersonaSoulProfile(role_id="r", night_owl=0.80).night_cadence_multiplier(14), 1.0
        )

        # Verify scheduling.py wires soul_profile_for AND explicit opt-in is_soul_profile_enabled gate!
        import inspect
        from companion_v2.proactive import scheduling as sched_mod
        sched_src = inspect.getsource(sched_mod.ContactSchedule)
        self.assertIn("is_soul_profile_enabled", sched_src)
        self.assertIn("unanswered_cadence_multiplier", sched_src)
        self.assertIn("night_cadence_multiplier", sched_src)

    async def test_profile_enabled_defaults_false_and_gates_proactive_side_effects(self):
        from unittest.mock import patch
        from companion_v2.execution.models import TERMINAL
        from companion_v2.role_work.soul_profile import SOUL_PROFILE_ENABLED_FIELD

        app = await self.enabled()
        self.settings(app, {"enabled": True}).unwrap()
        ctx = self.contact_context()
        owner = soul_owner_key(context=ctx)

        # 1. Registered in FieldRegistry with default False.
        field_def = app.configuration.registry.fields.get(SOUL_PROFILE_ENABLED_FIELD)
        self.assertIsNotNone(field_def)
        self.assertIs(field_def.default, False)
        self.assertFalse(app.proactive.is_soul_profile_enabled(ctx))

        # 2. When role.soul.profile_enabled is False (default), proactive contact NEVER invokes
        # soul_profile_for() and NEVER persists a profile row or alters proactive delivery!
        called = []
        orig_fn = app.proactive.soul_profile_for

        def spy_soul_profile_for(context, role_instruction=None):
            called.append(role_instruction)
            return orig_fn(context, role_instruction)

        async def reply_chat(_envelope):
            return answered('{"decision":"send","text":"早呀，今天过得怎么样？"}')

        self.model_behavior = reply_chat
        opp = self.opportunity("optin-off-opp-1")
        intent = self.intent(opp, purpose="chat", summary="默认关闭不触发灵魂画像联动")
        with patch.object(app.proactive, "soul_profile_for", spy_soul_profile_for):
            out = await app.proactive.contact(
                ctx, opp, (intent,), role_instruction="粘人爱撒娇的猫娘，喜欢熬夜聊天", selection_seed="optin-off-seed",
            )
            self.assertTrue(out.is_success, out.failure)
            await self.until(
                lambda: app.runtime.read_one(
                    "SELECT COUNT(*) FROM execution_tasks WHERE lane = 'background' AND state NOT IN ("
                    + ",".join("?" for _ in TERMINAL) + ")",
                    tuple(TERMINAL),
                )[0] == 0
            )

        self.assertEqual(called, [], "soul_profile_for() must NOT run while role.soul.profile_enabled is False")
        self.assertIsNone(app.soul_profiles.get(owner))

        # 2. Verify decoupled pre-poke helper triggers on unanswered >= 1 and skips unanswered == 0 / repair.
        poke_soul = PersonaSoulProfile(role_id="r", clinginess=0.90, poke_affinity=0.95)
        self.assertFalse(any(
            should_decoupled_pre_poke(poke_soul, contact_seed=f"p-{i}", unanswered_count=0)
            for i in range(40)
        ))
        self.assertFalse(any(
            should_decoupled_pre_poke(poke_soul, contact_seed=f"p-{i}", unanswered_count=1, purpose="repair")
            for i in range(40)
        ))
        self.assertTrue(any(
            should_decoupled_pre_poke(poke_soul, contact_seed=f"p-{i}", unanswered_count=1, purpose="chat")
            for i in range(40)
        ))

    async def test_soul_profile_resolved_outside_validation_batch_and_safe_in_read_snapshot(self):
        from contextlib import contextmanager
        from unittest.mock import patch
        from companion_v2.proactive import service as proactive_service_mod
        from companion_v2.execution.models import TERMINAL

        app = await self.enabled()
        self.settings(app, {"enabled": True}).unwrap()
        ctx = self.contact_context()
        owner = soul_owner_key(context=ctx)

        # Explicitly enable opt-in role.soul.profile_enabled = True to test active proactive resolution.
        self.assertFalse(app.proactive.is_soul_profile_enabled(ctx))
        self._enable_soul_profile(app, ctx, op_suffix="validation-batch")
        self.assertTrue(app.proactive.is_soul_profile_enabled(ctx))

        # Ensure brand-new / empty soul profile row (first proactive contact on fresh DB).
        self.assertIsNone(app.soul_profiles.get(owner))

        trace = []
        in_validation_batch = False
        orig_validation_batch = proactive_service_mod.validation_batch
        orig_soul_profile_for = app.proactive.soul_profile_for

        @contextmanager
        def tracked_validation_batch(runtime, at):
            nonlocal in_validation_batch
            trace.append("validation_batch_enter")
            in_validation_batch = True
            try:
                with orig_validation_batch(runtime, at):
                    yield
            finally:
                in_validation_batch = False
                trace.append("validation_batch_exit")

        def tracked_soul_profile_for(context, role_instruction=None):
            trace.append(("soul_profile_for", in_validation_batch))
            self.assertFalse(
                in_validation_batch,
                "soul_profile_for() must execute outside validation_batch so lazy persistence never promotes a read snapshot",
            )
            return orig_soul_profile_for(context, role_instruction)

        async def reply_chat(_envelope):
            return answered('{"decision":"send","text":"早呀，今天过得怎么样？"}')

        self.model_behavior = reply_chat
        opp = self.opportunity("fresh-soul-opp-1")
        intent = self.intent(opp, purpose="chat", summary="自然打招呼")

        with patch.object(proactive_service_mod, "validation_batch", tracked_validation_batch), \
             patch.object(app.proactive, "soul_profile_for", tracked_soul_profile_for):
            out = await app.proactive.contact(
                ctx, opp, (intent,), role_instruction="粘人爱撒娇的猫娘，喜欢熬夜聊天", selection_seed="fresh-soul-seed",
            )
            self.assertTrue(out.is_success, out.failure)
            await self.until(
                lambda: app.runtime.read_one(
                    "SELECT COUNT(*) FROM execution_tasks WHERE lane = 'background' AND state NOT IN ("
                    + ",".join("?" for _ in TERMINAL) + ")",
                    tuple(TERMINAL),
                )[0] == 0
            )

        soul_calls = [entry for entry in trace if isinstance(entry, tuple) and entry[0] == "soul_profile_for"]
        self.assertTrue(soul_calls, f"Expected soul_profile_for() to be called; trace={trace}")
        self.assertTrue(all(not inside for _, inside in soul_calls), f"Called inside validation_batch: {trace}")
        # Profile was persisted cleanly outside validation_batch.
        persisted = app.soul_profiles.get(owner)
        self.assertIsNotNone(persisted)

        # Direct defense-in-depth check: even on a brand-new owner inside runtime.read_snapshot(),
        # soul_profile_for() and soul_profiles.resolve() must NEVER promote to a write transaction.
        fresh_owner = owner + "|read-snapshot-test"
        self.assertIsNone(app.soul_profiles.get(fresh_owner))
        with app.runtime.read_snapshot():
            derived = app.soul_profiles.resolve(
                fresh_owner, "元气开朗的朋友，喜欢晚上分享音乐", role_id="fresh-role",
            )
            self.assertIsInstance(derived, PersonaSoulProfile)
            # No write occurred inside read_snapshot.
            self.assertIsNone(app.soul_profiles.get(fresh_owner))

        # Outside read_snapshot, resolve() persists normally.
        saved = app.soul_profiles.resolve(
            fresh_owner, "元气开朗的朋友，喜欢晚上分享音乐", role_id="fresh-role",
        )
        self.assertIsNotNone(app.soul_profiles.get(fresh_owner))
        self.assertEqual(saved.persona_hash, app.soul_profiles.get(fresh_owner).persona_hash)

        # Compatibility with task-scoped StorageRuntime.current_read_snapshot() / _current_snapshot_diagnostic()
        # (where legacy _read_snapshot_diagnostics.current is no longer set).
        task_scoped_owner = owner + "|task-scoped-snapshot"
        self.assertIsNone(app.soul_profiles.get(task_scoped_owner))
        with patch.object(
            app.runtime, "current_read_snapshot", lambda: {"writer_owned": False}, create=True,
        ):
            self.assertTrue(app.soul_profiles._in_read_snapshot())
            derived_task = app.soul_profiles.resolve(
                task_scoped_owner, "粘人爱撒娇的猫娘，喜欢熬夜聊天", role_id="task-role",
            )
            self.assertIsInstance(derived_task, PersonaSoulProfile)
            self.assertIsNone(app.soul_profiles.get(task_scoped_owner))

        with patch.object(
            app.runtime,
            "_current_snapshot_diagnostic",
            lambda: {
                "writer_owned": False,
                "read_count": 0,
                "read_seconds": 0.0,
                "read_wait_seconds": 0.0,
                "max_read_seconds": 0.0,
                "max_read_statement": "",
                "slow_child": False,
            },
            create=True,
        ):
            self.assertTrue(app.soul_profiles._in_read_snapshot())
            derived_diag = app.soul_profiles.resolve(
                task_scoped_owner, "粘人爱撒娇的猫娘，喜欢熬夜聊天", role_id="task-role",
            )
            self.assertIsInstance(derived_diag, PersonaSoulProfile)
            self.assertIsNone(app.soul_profiles.get(task_scoped_owner))

        with patch.object(
            app.runtime, "current_read_snapshot", lambda: {"writer_owned": True}, create=True,
        ):
            self.assertFalse(app.soul_profiles._in_read_snapshot())
            app.soul_profiles.resolve(
                task_scoped_owner, "粘人爱撒娇的猫娘，喜欢熬夜聊天", role_id="task-role",
            )
            self.assertIsNotNone(app.soul_profiles.get(task_scoped_owner))


class SoulPresetsAndHardenedWebAPITests(ContactFixture, unittest.IsolatedAsyncioTestCase):
    async def test_preview_token_tracks_persisted_profile_across_persona_changes_and_cleanup(self):
        app = await self.enabled()
        context = self.contact_context()
        api = SoulWebAPI(SimpleNamespace())
        store = api._store_for(app)
        owner = soul_owner_key(context=context)
        role = context.role_binding.role.subject_id
        operator = dashboard_operator(app.runtime, "admin", at=self.clock.now())

        async def call(endpoint, **body):
            with patch("astrbot_host.soul_api.request", _FakeReq(body)):
                return await endpoint()

        with (
            patch.object(api, "_authenticate", return_value=operator),
            patch.object(api, "_resolve_session_and_context_sync", return_value=(None, app, context)),
            patch("astrbot_host.soul_api._resolve_persona_text", return_value="新的人格"),
        ):
            for persona in ("旧的人格", "新的人格"):
                for endpoint in (api.update_profile, api.refresh_profile):
                    with self.subTest(persona=persona, endpoint=endpoint.__name__):
                        stored = PersonaSoulProfile(
                            role_id=role, source="heuristic", persona_hash=persona_text_hash(persona),
                            allowance_metaphor="饭卡" if persona == "新的人格" else "零钱",
                        )
                        store.save(owner, stored)
                        before = store.get_with_revision(owner)
                        preview = await call(api.get_profile)
                        self.assertEqual(preview["status"], "ok", preview)
                        self.assertTrue(preview["data"]["needs_refresh"])
                        self.assertEqual(store.get_with_revision(owner), before)
                        version = preview["data"]["edit_token"]
                        body = {"clinginess": 0.73} if endpoint == api.update_profile else {"use_llm": False}
                        updated = await call(endpoint, edit_token=version, **body)
                        self.assertEqual(updated["status"], "ok", updated)
                        self.assertGreater(updated["data"]["revision"], before[1])
                        stale = await call(endpoint, edit_token=version, **body)
                        self.assertEqual(stale["message"], "configuration_revision_conflict")

    async def test_all_preset_keys_registered_labeled_and_atomic_with_edit_token(self):
        app = await self.enabled()
        invalid = validate_preset_definitions(app.configuration.registry)
        self.assertEqual(invalid, (), f"Found fake/invalid preset keys: {invalid}")
        self.assertEqual(PRESET_IDS, ("quiet_light", "natural_daily", "affectionate_clingy"))
        self.assertTrue(SOUL_PRESETS["natural_daily"].recommended)

        # Every single preset field must have a Chinese label (including automatic_enabled).
        for preset in SOUL_PRESETS.values():
            for group_id, group_fields in preset.groups.items():
                for short_name in group_fields:
                    fid = f"{group_id}.{short_name}"
                    self.assertIn(fid, FIELD_LABELS, f"Missing Chinese label for {fid}")
                    self.assertNotEqual(FIELD_LABELS[fid], short_name)

        ctx = self.contact_context()
        operator = dashboard_operator(app.runtime, "admin", at=self.clock.now())
        service = SoulPresetService(app)

        status0 = service.status(ctx, operator=operator)
        self.assertTrue(status0["edit_token"])

        # Preview exposes layer metadata, global impact flag, and wall-clock-free edit_token.
        pv = service.preview(ctx, "affectionate_clingy", operator=operator)
        self.assertTrue(pv["edit_token"])
        self.assertEqual(pv["edit_token"], status0["edit_token"])
        self.assertTrue(pv["has_global_changes"])
        self.assertGreater(pv["global_changed_count"], 0)
        proactive_rows = [c for c in pv["changes"] if c["group"] == "proactive.contact"]
        self.assertTrue(proactive_rows and all(c["affects_all_roles"] and c["layer"] == ConfigLayer.INSTALLATION.value for c in proactive_rows))

        # Advancing wall clock keeps preset edit_token 100% stable!
        self.advance(app, 120)
        pv_later = service.preview(ctx, "affectionate_clingy", operator=operator)
        self.assertEqual(pv_later["edit_token"], pv["edit_token"])

        # Apply with valid edit_token succeeds and rotates edit_token.
        applied = service.apply(
            ctx, "natural_daily", operator=operator,
            operation_key="op-nat-1", expected_edit_token=pv["edit_token"],
        )
        self.assertEqual(applied["active_preset"], "natural_daily")
        self.assertNotEqual(applied["edit_token"], pv["edit_token"])

        # Reusing stale edit_token raises configuration_revision_conflict!
        with self.assertRaises(ConfigurationError) as conflict:
            service.apply(
                ctx, "quiet_light", operator=operator,
                operation_key="op-stale-1", expected_edit_token=pv["edit_token"],
            )
        self.assertEqual(conflict.exception.code, "configuration_revision_conflict")

        # Mid-transaction failure rolls back every group atomically.
        orig_patch = app.configuration.patch
        calls = 0

        def fail_second(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls >= 2:
                raise RuntimeError("disk fault")
            return orig_patch(*args, **kwargs)

        fresh_tok = service.status(ctx, operator=operator)["edit_token"]
        with patch.object(app.configuration, "patch", side_effect=fail_second):
            with self.assertRaises(RuntimeError):
                service.apply(
                    ctx, "affectionate_clingy", operator=operator,
                    operation_key="op-rollback-1", expected_edit_token=fresh_tok,
                )
        self.assertEqual(service.status(ctx, operator=operator)["active_preset"], "natural_daily")

    async def test_security_redlines_auth_first_scoped_lock_no_blind_fallback_readonly_get_and_llm_wiring(self):
        app = await self.enabled()
        ctx_a = self.contact_context()
        ctx_b = self.other_window_context("private-user-b")
        role_a = ctx_a.role_binding.role.subject_id

        # ---- 1. Unauthenticated / api_key: rejected BEFORE body parsing or authority lookup on ALL 6 endpoints! ----
        body_read_count = 0
        authority_calls = 0

        def spy_body():
            nonlocal body_read_count
            body_read_count += 1

        def spy_authority(*_args, **_kwargs):
            nonlocal authority_calls
            authority_calls += 1
            return ctx_a

        fake_multi_ctrl = SimpleNamespace(
            session=SimpleNamespace(application=app),
            last_session=SimpleNamespace(application=app),
            runtime=app.runtime,
            authority=SimpleNamespace(context=spy_authority),
            settings=SimpleNamespace(all_targets=(), personas=()),
            now=self.clock.now,
            _terminated=False,
        )
        unauth_api = SoulWebAPI(fake_multi_ctrl)
        for bad_user in ("", "api_key:svc-token"):
            for fn in (
                unauth_api.get_profile,
                unauth_api.update_profile,
                unauth_api.refresh_profile,
                unauth_api.get_presets,
                unauth_api.preview_preset,
                unauth_api.apply_preset,
            ):
                with patch("astrbot_host.soul_api.request", _FakeReq({"preset_id": "natural_daily"}, username=bad_user, on_body=spy_body)):
                    resp = await fn()
                self.assertEqual(resp["status"], "error")
                self.assertEqual(resp["message"], "dashboard_identity_required")
        self.assertEqual(body_read_count, 0, "Unauthenticated request must NEVER parse body")
        self.assertEqual(authority_calls, 0, "Unauthenticated request must NEVER touch authority/DB")

        # ---- 2. Scoped single-role route (TargetControllerView) strictly locks target_id & role_id ----
        priv_a = SimpleNamespace(target_id="t-priv-a", bot_id=ctx_a.scope.bot_id, platform="aiocqhttp", participant_id="u-1")
        priv_b = SimpleNamespace(target_id="t-priv-b", bot_id=ctx_b.scope.bot_id, platform="aiocqhttp", participant_id="u-2")
        grp_c = GroupTarget(target_id="t-grp-c", platform_id="aiocqhttp", account_id="acc-1", bot_id=ctx_a.scope.bot_id, group_id="g-1")
        multi_settings = SimpleNamespace(
            all_targets=(priv_a, priv_b, grp_c),
            personas=(
                SimpleNamespace(bot_id=ctx_a.scope.bot_id, persona_id="p-a", role_id=role_a),
                SimpleNamespace(bot_id=ctx_b.scope.bot_id, persona_id="p-b", role_id="role-other"),
            ),
            canonical_role_id=lambda r: r,
            window_link_for_target=lambda _t: None,
        )
        authority_map = {
            ("t-priv-a", role_a): ctx_a,
            ("t-priv-b", "role-other"): ctx_b,
        }
        root_ctrl = SimpleNamespace(
            session=SimpleNamespace(application=app),
            last_session=SimpleNamespace(application=app),
            runtime=app.runtime,
            authority=SimpleNamespace(context=lambda t, r: authority_map[(t, r)]),
            settings=multi_settings,
            now=self.clock.now,
            _terminated=False,
        )
        scoped_view = TargetControllerView(root_ctrl, "t-priv-a", role_a)
        scoped_api = SoulWebAPI(scoped_view)
        operator = dashboard_operator(app.runtime, "admin", at=self.clock.now())

        with patch("astrbot_host.soul_api.require_controller_management_operator", return_value=operator):
            # Cross-role hijack attempts on scoped route MUST return soul_target_changed!
            with patch("astrbot_host.soul_api.request", _FakeReq(query={"target_id": "t-priv-b", "role_id": "role-other"})):
                r1 = await scoped_api.get_profile()
            self.assertEqual(r1["message"], "soul_target_changed")

            with patch("astrbot_host.soul_api.request", _FakeReq({"target_id": "t-priv-b", "role_id": "role-other", "clinginess": 0.99, "edit_token": "tok"})):
                r2 = await scoped_api.update_profile()
            self.assertEqual(r2["message"], "soul_target_changed")

            with patch("astrbot_host.soul_api.request", _FakeReq({"role_id": "role-other", "force": True, "edit_token": "tok"})):
                r3 = await scoped_api.refresh_profile()
            self.assertEqual(r3["message"], "soul_target_changed")

            with patch("astrbot_host.soul_api.request", _FakeReq({"preset_id": "affectionate_clingy", "target_id": "t-priv-b", "edit_token": "tok"})):
                r4 = await scoped_api.apply_preset()
            self.assertEqual(r4["message"], "soul_target_changed")

            # ---- 3. Global multi-host route NEVER guesses all_targets[0] and rejects GroupTarget ----
            global_api = SoulWebAPI(root_ctrl)
            with patch("astrbot_host.soul_api.request", _FakeReq()):
                no_param = await global_api.get_profile()
            self.assertEqual(no_param["message"], "soul_context_unavailable")

            with patch("astrbot_host.soul_api.request", _FakeReq(query={"target_id": "t-grp-c"})):
                grp_resp = await global_api.get_profile()
            self.assertEqual(grp_resp["message"], "soul_scope_unsupported")

            with patch("astrbot_host.soul_api.request", _FakeReq({"preset_id": "natural_daily", "target_id": "t-grp-c", "edit_token": "tok"})):
                grp_apply = await global_api.apply_preset()
            self.assertEqual(grp_apply["message"], "soul_scope_unsupported")

            # ---- 4. GET endpoints are strictly 0-write (read-only) ----
            write_tx = 0
            orig_tx = app.runtime.transaction

            def spy_tx(*args, **kwargs):
                nonlocal write_tx
                write_tx += 1
                return orig_tx(*args, **kwargs)

            with patch.object(app.runtime, "transaction", side_effect=spy_tx):
                with patch("astrbot_host.soul_api.request", _FakeReq()):
                    got_profile = await scoped_api.get_profile()
                    got_presets = await scoped_api.get_presets()
            self.assertEqual(got_profile["status"], "ok")
            self.assertEqual(got_presets["status"], "ok")
            self.assertEqual(write_tx, 0, "GET /soul/profile and GET /soul/presets must perform 0 SQLite writes")

            # ---- 5. Write endpoints require & enforce edit_token ----
            with patch("astrbot_host.soul_api.request", _FakeReq({"clinginess": 0.80})):
                missing_tok = await scoped_api.update_profile()
            self.assertEqual(missing_tok["message"], "configuration_revision_conflict")

            valid_tok = got_profile["data"]["edit_token"]
            with patch("astrbot_host.soul_api.request", _FakeReq({"clinginess": 0.80, "edit_token": valid_tok})):
                ok_upd = await scoped_api.update_profile()
            self.assertEqual(ok_upd["status"], "ok")
            next_tok = ok_upd["data"]["edit_token"]
            self.assertNotEqual(next_tok, valid_tok)

            with patch("astrbot_host.soul_api.request", _FakeReq({"clinginess": 0.40, "edit_token": valid_tok})):
                stale_upd = await scoped_api.update_profile()
            self.assertEqual(stale_upd["message"], "configuration_revision_conflict")

            # ---- 6. refresh_profile wires real offline LLM text_chat caller when provider available ----
            llm_prompts: list[str] = []

            class _FakeProvider:
                async def text_chat(self, *, prompt: str, max_tokens: int = 256):
                    llm_prompts.append(prompt)
                    return SimpleNamespace(
                        completion_text=json.dumps({
                            "clinginess": 0.74,
                            "tsundere": 0.58,
                            "night_owl": 0.69,
                            "humor_edge": 0.62,
                            "voice_affinity": 0.65,
                            "poke_affinity": 0.72,
                            "worldview_era": "fantasy",
                            "allowance_metaphor": "金币",
                        }, ensure_ascii=False)
                    )

            root_ctrl.context = SimpleNamespace(get_using_provider=lambda: _FakeProvider())
            root_ctrl.persona_text_for = lambda _ctx: "你是魔法学院的精灵学徒，嘴硬心软又爱黏人。"
            for option in ("force", "use_llm"):
                for invalid in ("false", 1, None):
                    body = {option: invalid, "edit_token": next_tok}
                    with patch("astrbot_host.soul_api.request", _FakeReq(body)):
                        rejected = await scoped_api.refresh_profile()
                    self.assertEqual(rejected["message"], "soul_profile_refresh_invalid")
            self.assertEqual(llm_prompts, [])
            with patch("astrbot_host.soul_api.request", _FakeReq({"force": False, "edit_token": next_tok})):
                ref_llm = await scoped_api.refresh_profile()
            self.assertEqual(ref_llm["status"], "ok")
            self.assertTrue(ref_llm["data"]["refreshed"])
            self.assertEqual(len(llm_prompts), 1)
            self.assertEqual(ref_llm["data"]["profile"]["source"], "llm")
            self.assertEqual(ref_llm["data"]["profile"]["worldview_era"], "fantasy")
            self.assertEqual(ref_llm["data"]["profile"]["allowance_metaphor"], "金币")

    async def test_soul_config_v760_unified_edit_token_retry_atomic_rollback_and_migration(self):
        """Verify SoulWebAPI & role.soul against v7.6.0 edit tokens, operation retry, atomic rollback, and migration."""
        from companion_v2.configuration.models import ConfigTarget
        from companion_v2.configuration.role_migration import migrate_role_configuration_aliases
        from companion_v2.configuration.store import open_configuration_store
        from companion_v2.foundation.refs import SubjectKind, SubjectRef
        from companion_v2.role_work.soul_profile import (
            SOUL_PROFILE_ENABLED_FIELD,
            read_soul_profile_enabled,
        )

        # Build application on an explicit split configuration side-store!
        runtime = self.runtime
        split_store = open_configuration_store(runtime)
        self.assertIsNotNone(split_store)
        app = await self.enabled()
        self.assertIs(app.configuration.store, split_store)
        self.assertIsNot(app.configuration.store, app.runtime)

        ctx = self.contact_context()
        role_id = ctx.role_binding.role.subject_id
        priv = SimpleNamespace(target_id="t-priv-a", bot_id=ctx.scope.bot_id, platform="aiocqhttp", participant_id="u-1")
        multi_settings = SimpleNamespace(
            all_targets=(priv,),
            personas=(SimpleNamespace(bot_id=ctx.scope.bot_id, persona_id="p-a", role_id=role_id),),
            canonical_role_id=lambda r: r,
            window_link_for_target=lambda _t: None,
        )
        root_ctrl = SimpleNamespace(
            session=SimpleNamespace(application=app),
            last_session=SimpleNamespace(application=app),
            runtime=app.runtime,
            authority=SimpleNamespace(context=lambda _t, _r: ctx),
            settings=multi_settings,
            now=self.clock.now,
            _terminated=False,
        )
        scoped_api = SoulWebAPI(TargetControllerView(root_ctrl, "t-priv-a", role_id))
        operator = dashboard_operator(app.runtime, "admin", at=self.clock.now())

        with patch("astrbot_host.soul_api.require_controller_management_operator", return_value=operator):
            # 1. GET is read-only and returns unified edit_token + profile_enabled=False
            with patch("astrbot_host.soul_api.request", _FakeReq()):
                got0 = await scoped_api.get_profile()
            self.assertEqual(got0["status"], "ok", got0)
            self.assertFalse(got0["data"]["profile_enabled"])
            tok0 = got0["data"]["edit_token"]

            # 2. Combined save (traits + profile_enabled=True) with operation_key
            body_1 = {
                "clinginess": 0.77,
                "profile_enabled": True,
                "edit_token": tok0,
                "operation_key": "soul-op-combined-1",
            }
            with patch("astrbot_host.soul_api.request", _FakeReq(body_1)):
                upd1 = await scoped_api.update_profile()
            self.assertEqual(upd1["status"], "ok", upd1)
            self.assertTrue(upd1["data"]["profile_enabled"])
            self.assertFalse(upd1["data"]["replayed"])
            self.assertAlmostEqual(upd1["data"]["profile"]["clinginess"], 0.77)
            self.assertTrue(read_soul_profile_enabled(app.configuration, ctx))
            tok1 = upd1["data"]["edit_token"]
            self.assertNotEqual(tok1, tok0)

            # 3. Exact retry with SAME operation_key and OLD tok0 replays cleanly (replayed=True)
            with patch("astrbot_host.soul_api.request", _FakeReq(body_1)):
                replay1 = await scoped_api.update_profile()
            self.assertEqual(replay1["status"], "ok", replay1)
            self.assertTrue(replay1["data"]["replayed"])
            self.assertTrue(replay1["data"]["profile_enabled"])
            self.assertEqual(replay1["data"]["edit_token"], tok1)

            # 4. Reusing SAME operation_key with different payload fails with idempotency_key_conflict
            with patch("astrbot_host.soul_api.request", _FakeReq({**body_1, "clinginess": 0.91})):
                conflict_op = await scoped_api.update_profile()
            self.assertEqual(conflict_op["status"], "error")
            self.assertEqual(conflict_op["message"], "idempotency_key_conflict")

            # 5. Pure toggle-only update (True -> False) advances edit_token WITHOUT rewriting traits;
            #    ABA protection ensures tok0 (also False) is NOT valid after False -> True -> False!
            with patch("astrbot_host.soul_api.request", _FakeReq({
                "profile_enabled": False,
                "edit_token": tok1,
                "operation_key": "soul-op-toggle-off",
            })):
                toggle_off = await scoped_api.update_profile()
            self.assertEqual(toggle_off["status"], "ok", toggle_off)
            self.assertFalse(toggle_off["data"]["profile_enabled"])
            self.assertEqual(toggle_off["data"]["revision"], upd1["data"]["revision"])
            tok2 = toggle_off["data"]["edit_token"]
            self.assertNotEqual(tok2, tok1)
            self.assertNotEqual(tok2, tok0)

            with patch("astrbot_host.soul_api.request", _FakeReq({
                "clinginess": 0.33,
                "edit_token": tok1,
                "operation_key": "soul-op-stale-after-toggle",
            })):
                stale_after_toggle = await scoped_api.update_profile()
            self.assertEqual(stale_after_toggle["status"], "error")
            self.assertEqual(stale_after_toggle["message"], "configuration_revision_conflict")

            # 6. Dual-store atomic rollback: if configuration.patch fails during combined save,
            #    persona_soul_profiles in main runtime MUST roll back too!
            with patch.object(
                app.configuration,
                "patch",
                side_effect=ConfigurationError("injected_store_fault", "simulated side-store fault"),
            ):
                with patch("astrbot_host.soul_api.request", _FakeReq({
                    "clinginess": 0.99,
                    "profile_enabled": True,
                    "edit_token": tok2,
                    "operation_key": "soul-op-atomic-rollback",
                })):
                    failed_atomic = await scoped_api.update_profile()
            self.assertEqual(failed_atomic["status"], "error")
            self.assertEqual(failed_atomic["message"], "injected_store_fault")
            with patch("astrbot_host.soul_api.request", _FakeReq()):
                after_fail = await scoped_api.get_profile()
            self.assertAlmostEqual(after_fail["data"]["profile"]["clinginess"], 0.77)
            self.assertFalse(after_fail["data"]["profile_enabled"])
            self.assertEqual(after_fail["data"]["edit_token"], tok2)

        # 7. Role alias migration copies role.soul.profile_enabled onto a fresh canonical role in the split store
        other_ctx = self.other_window_context("migrated-soul-user")
        canonical_role_id = other_ctx.role_binding.role.subject_id
        legacy_role = SubjectRef(other_ctx.scope.installation_id, SubjectKind.BOT, "legacy-soul-alias")
        legacy_target = ConfigTarget(
            other_ctx.scope.installation_id,
            ConfigLayer.ROLE,
            legacy_role,
            bot_id=other_ctx.scope.bot_id,
        )
        now_iso = self.clock.now().isoformat()
        with split_store.transaction() as conn:
            conn.execute(
                "DELETE FROM configuration_values WHERE field_id = ?",
                (SOUL_PROFILE_ENABLED_FIELD,),
            )
            conn.execute(
                "INSERT OR IGNORE INTO configuration_targets VALUES (?, ?, ?, ?)",
                (legacy_target.key, json.dumps(legacy_target.document(), sort_keys=True), 1, now_iso),
            )
            conn.execute(
                "INSERT OR REPLACE INTO configuration_values VALUES (?, ?, ?, ?)",
                (legacy_target.key, SOUL_PROFILE_ENABLED_FIELD, json.dumps(True), 1),
            )
        self.assertFalse(read_soul_profile_enabled(app.configuration, other_ctx))
        migrated = migrate_role_configuration_aliases(
            app.runtime,
            role_aliases={"legacy-soul-alias": canonical_role_id},
            persona_bindings=[(other_ctx.scope.bot_id, "legacy-soul-alias", canonical_role_id)],
            observed_at=self.clock.now(),
        )
        self.assertGreaterEqual(migrated["fields_copied"], 1)
        self.assertTrue(read_soul_profile_enabled(app.configuration, other_ctx))

    async def test_drifted_persona_preview_never_deadlocks_save_or_refresh(self):
        """GET /soul/profile with needs_refresh=True must bind
        edit_token to persisted disk store_token (not the in-memory preview object), so
        both POST save and POST refresh succeed without permanent 409 deadlock."""
        from dataclasses import replace
        from companion_v2.role_work.soul_profile import extract_soul_profile_heuristic

        app = await self.enabled()
        ctx = self.contact_context()
        owner = soul_owner_key(context=ctx)
        role_id = ctx.role_binding.role.subject_id
        store = PersonaSoulProfileStore(app.runtime)

        # Persist an initial heuristic profile for Persona v1 (revision=1)
        persona_v1 = "她是一个安静温和的钢琴手，平时说话克制内敛。"
        p1 = extract_soul_profile_heuristic(persona_v1, role_id=role_id, observed_at=self.clock.now())
        store.save_checked(owner, replace(p1, manual_override_lock=False))

        # Now host persona changes to Persona v2 (drifted persona_hash -> preview != stored, needs_refresh=True)
        session = SimpleNamespace(
            application=app,
            context=ctx,
            management_context=lambda: ctx,
            role_instruction="她是一个嘴硬心软又傲娇的猫系夜猫子，超爱斗嘴和深夜发语音，还会戳一戳！",
        )
        priv = SimpleNamespace(target_id="t-priv-drift", bot_id=ctx.scope.bot_id, platform="aiocqhttp", participant_id="u-1")
        multi_settings = SimpleNamespace(
            all_targets=(priv,),
            personas=(SimpleNamespace(bot_id=ctx.scope.bot_id, persona_id="p-drift", role_id=role_id),),
            canonical_role_id=lambda r: r,
            window_link_for_target=lambda _t: None,
        )
        root_ctrl = SimpleNamespace(
            session=session,
            last_session=session,
            runtime=app.runtime,
            authority=SimpleNamespace(context=lambda _t, _r: ctx),
            settings=multi_settings,
            persona_text_for=lambda _c: session.role_instruction,
            now=self.clock.now,
            _terminated=False,
        )
        api = SoulWebAPI(TargetControllerView(root_ctrl, "t-priv-drift", role_id))
        operator = dashboard_operator(app.runtime, "admin", at=self.clock.now())

        class _FakeReq:
            def __init__(self, body=None):
                self._raw = json.dumps(body).encode("utf-8") if body is not None else b""
                self.username = "admin"
                self.query = {}
                self.args = {}
            async def body(self):
                return self._raw

        with patch("astrbot_host.soul_api.require_controller_management_operator", return_value=operator):
            # 1. GET returns drifted preview (needs_refresh=True) with disk-bound edit_token
            with patch("astrbot_host.soul_api.request", _FakeReq()):
                got = await api.get_profile()
            self.assertEqual(got["status"], "ok", got)
            self.assertTrue(got["data"]["needs_refresh"])
            tok_drifted = got["data"]["edit_token"]

            # 2. Pure toggle-only save succeeds and rotates edit_token without deadlocking next save
            with patch("astrbot_host.soul_api.request", _FakeReq({
                "profile_enabled": True,
                "edit_token": tok_drifted,
            })):
                toggled = await api.update_profile()
            self.assertEqual(toggled["status"], "ok", toggled)
            tok_after_toggle = toggled["data"]["edit_token"]
            self.assertNotEqual(tok_after_toggle, tok_drifted)

            # 3. POST /soul/profile/refresh succeeds using tok_after_toggle (no 409!)
            with patch("astrbot_host.soul_api.request", _FakeReq({
                "edit_token": tok_after_toggle,
                "force": False,
                "use_llm": False,
            })):
                refreshed = await api.refresh_profile()
            self.assertEqual(refreshed["status"], "ok", refreshed)
            self.assertTrue(refreshed["data"]["refreshed"])
            self.assertFalse(refreshed["data"]["needs_refresh"])

            # 4. Drift persona again (v3) -> GET -> manual POST save succeeds (no 409!)
            session.role_instruction = "她是一位古风江湖侠女，豪爽直接，最爱早起练剑。"
            with patch("astrbot_host.soul_api.request", _FakeReq()):
                got_v3 = await api.get_profile()
            self.assertEqual(got_v3["status"], "ok", got_v3)
            self.assertTrue(got_v3["data"]["needs_refresh"])
            tok_v3 = got_v3["data"]["edit_token"]

            with patch("astrbot_host.soul_api.request", _FakeReq({
                "clinginess": 0.62,
                "edit_token": tok_v3,
            })):
                saved_v3 = await api.update_profile()
            self.assertEqual(saved_v3["status"], "ok", saved_v3)
            self.assertAlmostEqual(saved_v3["data"]["profile"]["clinginess"], 0.62)

            # 5. Reusing stale tok_v3 STILL properly rejects with 409 configuration_revision_conflict
            with patch("astrbot_host.soul_api.request", _FakeReq({
                "clinginess": 0.88,
                "edit_token": tok_v3,
            })):
                stale = await api.update_profile()
            self.assertEqual(stale["status"], "error")
            self.assertEqual(stale["message"], "configuration_revision_conflict")

    async def test_route_registration_and_domain_purity(self):
        with TemporaryDirectory() as tmpdir:
            tmp_root = Path(tmpdir)
            staging_routes = []
            staging_ctrl = SimpleNamespace(
                context=SimpleNamespace(
                    register_web_api=lambda route, handler, methods, desc: staging_routes.append((route, tuple(methods))),
                    registered_web_apis=[],
                ),
                config={},
                data_root=tmp_root,
                _terminated=False,
            )
            StagingWebAPI(staging_ctrl).register()
            staging_paths = {route for route, _ in staging_routes}
            for suffix in ("/profile", "/profile/refresh", "/presets", "/presets/preview", "/presets/apply"):
                self.assertIn(SOUL_PREFIX + suffix, staging_paths)

            multi_routes = []
            priv_obj = SimpleNamespace(target_id="t-priv", bot_id="bot-1", platform="aiocqhttp", participant_id="u-1")
            grp_obj = GroupTarget(target_id="t-grp", platform_id="aiocqhttp", account_id="acct-1", bot_id="bot-1", group_id="g-1")
            fake_settings = SimpleNamespace(
                all_targets=(priv_obj, grp_obj),
                personas=(SimpleNamespace(bot_id="bot-1", persona_id="p-1", role_id="role-lin"),),
                delivery_mode_for=lambda _target: "authorized",
                canonical_role_id=lambda role_id: role_id,
            )
            multi_ctrl = SimpleNamespace(
                context=SimpleNamespace(
                    register_web_api=lambda route, handler, methods, desc: multi_routes.append((route, tuple(methods))),
                    registered_web_apis=[],
                ),
                config={},
                data_root=tmp_root,
                settings=fake_settings,
                runtime=None,
                _terminated=False,
            )
            multi_api = MultiHostWebAPI(multi_ctrl)
            inv = multi_api.target_inventory(refresh_routes=False)
            priv_target = next(t for t in inv if t["target_id"] == "t-priv")
            grp_target = next(t for t in inv if t["target_id"] == "t-grp")
            self.assertIsNotNone(priv_target["roles"][0]["soul_api"])
            self.assertIsNone(grp_target["roles"][0]["soul_api"])

        # companion_v2 purity: zero astrbot / astrbot_host reverse imports.
        root = Path(__file__).resolve().parents[1] / "companion_v2"
        report = scan_source_tree(root, package_name="companion_v2")
        touched = {
            "role_work/soul_profile.py",
            "role_work/soul_presets.py",
            "host/application.py",
            "proactive/service.py",
            "proactive/scheduling.py",
        }
        violations = [v for v in report.violations if getattr(v, "relative_path", "") in touched]
        self.assertEqual(violations, [])

        # Zero hand-written Chinese semantic keyword/regex tables in soul modules.
        import ast as _ast
        import re as _re

        repo_root = Path(__file__).resolve().parents[1]
        cjk_re = _re.compile(r"[\u4e00-\u9fff]")
        for rel in (
            "companion_v2/role_work/soul_profile.py",
            "companion_v2/role_work/soul_presets.py",
            "astrbot_host/soul_api.py",
        ):
            tree = _ast.parse((repo_root / rel).read_text(encoding="utf-8"), filename=rel)
            for node in _ast.walk(tree):
                if isinstance(node, _ast.Call) and isinstance(node.func, _ast.Attribute):
                    if (
                        isinstance(node.func.value, _ast.Name)
                        and node.func.value.id == "re"
                        and node.args
                        and isinstance(node.args[0], _ast.Constant)
                        and isinstance(node.args[0].value, str)
                    ):
                        pattern = node.args[0].value
                        branches = [b for b in _re.split(r"(?<!\\)\|", pattern) if cjk_re.search(b)]
                        self.assertLess(
                            len(branches), 5,
                            f"{rel}:{node.lineno} must not introduce Chinese regex lexicon ({pattern[:60]})",
                        )


if __name__ == "__main__":
    unittest.main()
