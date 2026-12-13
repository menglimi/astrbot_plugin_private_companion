"""Regression tests for #1242 Zone-C context slimming and zero-wordlist biomimetic book/dream recall."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace as NS
import unittest

from tests import astrbot_data_root  # noqa: F401 - isolate SDK before host imports
from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_context import build_core_reply_prompt
from astrbot_host.core_reply_extra_slimmer import slim_private_role_state
from astrbot_host.core_reply_perception import (
    inject_core_reply_perception_context,
    inject_core_reply_perception_policy,
)
from companion_v2.conversation.biomimetic_life_recall import (
    BIOMIMETIC_RECALL_INSTRUCTION,
    BIOMIMETIC_RECALL_SECTION_TITLE,
    BOOK_HALF_LIFE_DAYS,
    BiomimeticRecallCooldownRing,
    DREAM_HALF_LIFE_DAYS,
    RECALL_CLARITY_LABELS,
    clarity_label,
    clarity_tier,
    clear_default_cooldown_ring,
    ebbinghaus_retention,
    extract_recall_candidates,
    select_biomimetic_impressions,
    slim_foreground_life_payload,
)
from companion_v2.conversation.foreground import ContextContribution, ContributionState
from companion_v2.conversation.reply_settings import GROUP as REPLY_GROUP
from companion_v2.conversation.state_context import ConversationStateContext
from companion_v2.execution.models import encode
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SourceRef, SubjectKind, VersionRef
from companion_v2.role_work.state.projection_policy import (
    StructuredStateProjectionPolicy,
    slim_foreground_simulation,
)


AT = datetime(2026, 12, 12, 14, 0, tzinfo=timezone.utc)


class _Event:
    def __init__(self):
        self.extra = {}

    def get_extra(self, key, default=None):
        return self.extra.get(key, default)


def _bloated_solver_simulation(*, sleep_state: str = "awake", cycle_applicable: bool = True) -> dict:
    return {
        "state": "saved",
        "revision": 12,
        "values": {
            "energy": 72,
            "hunger": "午饭吃得刚合适",
            "health": None,
            "sleep": "精力还不错",
            "busy": "",
            "mood": {
                "baseline": 6,
                "joy": 7,
                "anger": 1,
                "sorrow": 2,
                "fear": 1,
                "intensity": "moderate",
                "description": "刚翻完书，心情沉静舒展",
            },
            "location": "窗边书桌",
            "cycle": "没什么特别不适",
            "conditions": [],
        },
        "mood_dynamics": {
            "neutral": False,
            "reference": {"joy": 5.5, "anger": 1.0, "sorrow": 1.0, "fear": 1.0},
            "allowed": {"joy": [5, 8], "anger": [1, 2], "sorrow": [1, 3], "fear": [1, 2]},
            "half_life_minutes": 180,
            "baseline": 6,
            "interest_level": 2,
            "neutral_band": 3,
            "updated_at": AT.isoformat(),
        },
        "sleep_execution": {
            "basis": "execution_receipt",
            "state": sleep_state,
            "kind": "night",
            "timezone": "Asia/Shanghai",
            "request_id": "sleep-req-99",
            "started_at": "2026-12-11T15:30:00+00:00",
            "planned_wake_at": "2026-12-11T23:30:00+00:00",
            "ended_at": "2026-12-11T23:35:00+00:00",
            "slept_minutes": 485,
            "minutes_until_wake": 30 if sleep_state == "sleeping" else 0,
            "target_minutes": 480,
            "interruptions": 0,
            "early_interruptions": 0,
            "wake_until": None,
            "oversleep_minutes": 5,
            "sleep_quality_range": [75, 92],
            "workload_score": 0.42,
            "sleep_pressure": 0.31,
            "sleep_debt_minutes": 15,
            "awake_minutes": 385,
            "bedtime_ready": False,
            "recommended_sleep_minutes": 470,
            **({"sleep_progress_note": "已睡8小时，快醒了", "pre_bedtime_state_stale": True}
               if sleep_state == "sleeping" else {}),
        },
        "cycle_timeline": {
            "basis": "role_simulation",
            "applicability": "applicable" if cycle_applicable else "not_applicable",
            "decision_origin": "auto",
            "initialization": "first_day",
            "variation_enabled": True,
            "phase_plan": [
                {"phase": "menstrual", "days": 5},
                {"phase": "follicular", "days": 9},
                {"phase": "ovulation", "days": 2},
                {"phase": "luteal", "days": 12},
            ],
            "pending_plan": {"effective_date": "2027-01-01"},
            "mode": "six_phase",
            "timezone": "Asia/Shanghai",
            "anchor_date": "2026-12-01",
            "cycle_start_date": "2026-12-01",
            "cycle_number": 4,
            "cycle_day": 12,
            "cycle_days": 28,
            "phase": "follicular",
            "phase_day": 7,
            "phase_days": 9,
            "phase_start_date": "2026-12-06",
            "next_phase": "ovulation",
            "next_phase_date": "2026-12-15",
            "discomfort_enabled": True,
            "discomfort_guidance": {"reference_probability": 55, "types": ["fatigue"]},
            "phase_expression": {"mood_tone": "轻快", "prompt": "保持自然轻松。"},
            "expression_prompt": "按当下真实体感表达",
        },
    }


def _make_books_and_dreams_materials(now: datetime) -> tuple[ContextContribution, ...]:
    books = [
        (
            "book-1",
            "雪国",
            now - timedelta(days=4),
            "夜行列车穿过长长的县界隧道后，雪景映在玻璃窗上和远处的灯火重叠在一起，让人觉得冷清又安静。"
            "岛村眼中的徒劳美感既疏离又温柔，读到结尾银河倾泻在火灾现场上空时心里沉甸甸的。"
            "驹子在雪地里奔跑的执着像是一种不问结果的燃烧，合上书后窗外的冬夜也显得格外寂静。" * 4,
        ),
        (
            "book-2",
            "小王子",
            now - timedelta(days=1),
            "狐狸说驯养就是建立联系，从此风吹过麦田的颜色也会让人想起金色的头发。"
            "玫瑰虽然骄傲又爱发脾气，但正是在她身上花费的时间让她变得独一无二。"
            "大人总爱追问数字和价钱，却忘了真正重要的东西用眼睛是看不见的。" * 4,
        ),
        (
            "book-3",
            "人类群星闪耀时",
            now - timedelta(days=9),
            "历史的关键时刻往往凝聚在短短几小时的抉择里，茨威格把失败者的悲壮写得极有力量。"
            "斯科特南极探险队在风雪帐篷里写下最后日记的那一节，让人久久难以平静。"
            "哪怕迟了一步抵达极点，人类面对荒原的勇气依然值得被记住。" * 4,
        ),
        (
            "book-4",
            "东京八平米",
            now - timedelta(days=14),
            "住进没有冰箱和洗衣机的八平米小屋，反而把整座城市的澡堂、咖啡馆和书店都变成了客厅。"
            "减少身外之物之后，日常的每一餐和每一次散步都变得清晰而笃定。"
            "生活空间虽小，心里却留出了观察街坊烟火气的余地。" * 4,
        ),
    ]
    materials: list[ContextContribution] = [
        ContextContribution(
            "life-context",
            "role.life",
            "role_life_context",
            ContributionState.READY,
            json.dumps({"context_at": now.isoformat(), "selection_partial": False}),
        )
    ]
    for bid, title, completed_at, reflection in books:
        payload = {
            "basis": "recorded_role_activity",
            "kind": "reading",
            "state": "completed",
            "description": title,
            "checkpoint": "done",
            "started_at": (completed_at - timedelta(hours=2)).isoformat(),
            "updated_at": completed_at.isoformat(),
            "book_progress": {"completed_book": True, "chunks_completed": 4},
            "reading": {
                "basis": "completed_reading_receipt",
                "source_key": "sha256:" + bid,
                "start_offset": 0,
                "end_offset": 42000,
                "text_length": 42000,
                "covers_source": True,
                "completed_at": completed_at.isoformat(),
                "reflection": reflection,
                "reflection_basis": "subjective_reading_response",
                "book_completed": True,
            },
        }
        materials.append(
            ContextContribution(
                f"life:{bid}",
                "role.life",
                "role_life_activity",
                ContributionState.READY,
                json.dumps(payload, ensure_ascii=False),
            )
        )

    dreams = [
        (
            "dream-1",
            now - timedelta(days=1),
            "空荡的末班车站台",
            [
                "在空无一人的站台等一趟没看清车牌的末班车，铁轨尽头飘着薄雾。",
                "站台广播断断续续报着听不懂的站名，手里攥着一张泛黄的旧车票。",
            ],
        ),
        (
            "dream-2",
            now - timedelta(days=4),
            "海底图书馆",
            [
                "书架全都泡在透明发光的海水里，翻书时会有成群小鱼从书页间游过。",
                "窗外缓缓游过一条安静的蓝鲸，书页上的字迹在水波里轻轻晃动。",
            ],
        ),
    ]
    for did, updated_at, summary, frags in dreams:
        payload = {
            "basis": "subjective_dream",
            "kind": "dream",
            "local_date": updated_at.date().isoformat(),
            "timezone": "Asia/Shanghai",
            "updated_at": updated_at.isoformat(),
            "origin": "sleep",
            "form": "fragment",
            "recall": "fragmentary",
            "content_form": "derived",
            "summary": summary,
            "dream_fragments": frags,
            "continuity": "",
        }
        materials.append(
            ContextContribution(
                f"life:{did}",
                "role.life",
                "role_life_dream",
                ContributionState.READY,
                json.dumps(payload, ensure_ascii=False),
            )
        )
    return tuple(materials)


class ZoneCBiomimeticRecall1242Tests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        clear_default_cooldown_ring()

    def tearDown(self):
        clear_default_cooldown_ring()

    def test_slim_foreground_simulation_strips_solver_bloat_without_mutating_source(self):
        raw_awake = _bloated_solver_simulation(sleep_state="awake", cycle_applicable=True)
        before_json = encode(raw_awake)

        slim = slim_foreground_simulation(raw_awake)
        # Original simulation dict (used by background maintenance.py) must NEVER be mutated.
        self.assertEqual(encode(raw_awake), before_json)

        # mood_dynamics stripped from serialized foreground JSON.
        self.assertNotIn("mood_dynamics", slim)

        # 22-field cycle_timeline slimmed down to <= 4 conversational fields.
        self.assertLessEqual(len(slim["cycle_timeline"]), 4)
        self.assertEqual(slim["cycle_timeline"]["phase"], "follicular")
        self.assertIn("phase_expression", slim["cycle_timeline"])
        for internal_key in (
            "anchor_date", "decision_origin", "initialization", "phase_plan",
            "variation_enabled", "pending_plan", "cycle_start_date", "next_phase_date",
            "discomfort_guidance", "cycle_days", "phase_days",
        ):
            self.assertNotIn(internal_key, slim["cycle_timeline"])

        # Non-sleeping 18-field sleep_execution stripped down to compact awake keys.
        self.assertEqual(slim["sleep_execution"]["state"], "awake")
        self.assertLessEqual(len(slim["sleep_execution"]), 4)
        for internal_sleep in (
            "basis", "request_id", "started_at", "planned_wake_at", "ended_at",
            "target_minutes", "interruptions", "early_interruptions", "wake_until",
            "oversleep_minutes", "sleep_quality_range", "workload_score",
            "bedtime_ready", "recommended_sleep_minutes", "sleep_debt_minutes",
        ):
            self.assertNotIn(internal_sleep, slim["sleep_execution"])

        # Null/empty values removed while real feelings preserved.
        self.assertNotIn("health", slim["values"])
        self.assertNotIn("busy", slim["values"])
        self.assertNotIn("conditions", slim["values"])
        self.assertEqual(slim["values"]["energy"], 72)
        self.assertEqual(slim["values"]["hunger"], "午饭吃得刚合适")

        # Token/size savings check (>= 45% reduction on bloated solver state).
        self.assertLess(len(encode(slim)), len(before_json) * 0.55)

        # Not-applicable cycle_timeline dropped completely.
        raw_na = _bloated_solver_simulation(sleep_state="awake", cycle_applicable=False)
        self.assertNotIn("cycle_timeline", slim_foreground_simulation(raw_na))

        # Sleeping state retains active sleep progress facts.
        raw_sleeping = _bloated_solver_simulation(sleep_state="sleeping", cycle_applicable=True)
        slim_sleep = slim_foreground_simulation(raw_sleeping)["sleep_execution"]
        self.assertEqual(slim_sleep["state"], "sleeping")
        self.assertEqual(slim_sleep["slept_minutes"], 485)
        self.assertEqual(slim_sleep["minutes_until_wake"], 30)
        self.assertEqual(slim_sleep["sleep_progress_note"], "已睡8小时，快醒了")
        self.assertNotIn("workload_score", slim_sleep)
        self.assertNotIn("sleep_quality_range", slim_sleep)

        # StructuredStateProjectionPolicy opt-in slim_solver_fields works cleanly.
        policy = StructuredStateProjectionPolicy()
        projected = policy.project(raw_awake, slim_solver_fields=True)
        self.assertNotIn("mood_dynamics", projected)

    def test_ebbinghaus_decay_clarity_tiers_and_zero_wordlist_guard(self):
        # Books: half-life 5.0 days
        self.assertAlmostEqual(ebbinghaus_retention(0.0, half_life_days=BOOK_HALF_LIFE_DAYS), 1.0)
        self.assertAlmostEqual(ebbinghaus_retention(5.0, half_life_days=BOOK_HALF_LIFE_DAYS), 0.5)
        self.assertEqual(clarity_tier(ebbinghaus_retention(1.0, half_life_days=BOOK_HALF_LIFE_DAYS)), "clear")
        self.assertEqual(clarity_label(ebbinghaus_retention(1.0, half_life_days=BOOK_HALF_LIFE_DAYS)), RECALL_CLARITY_LABELS["clear"])
        self.assertEqual(clarity_tier(ebbinghaus_retention(4.0, half_life_days=BOOK_HALF_LIFE_DAYS)), "hazy")
        self.assertEqual(clarity_label(ebbinghaus_retention(4.0, half_life_days=BOOK_HALF_LIFE_DAYS)), RECALL_CLARITY_LABELS["hazy"])
        self.assertEqual(clarity_tier(ebbinghaus_retention(10.0, half_life_days=BOOK_HALF_LIFE_DAYS)), "faint")
        self.assertEqual(clarity_label(ebbinghaus_retention(10.0, half_life_days=BOOK_HALF_LIFE_DAYS)), RECALL_CLARITY_LABELS["faint"])

        # Dreams: half-life 1.8 days
        self.assertAlmostEqual(ebbinghaus_retention(1.8, half_life_days=DREAM_HALF_LIFE_DAYS), 0.5)
        self.assertEqual(clarity_tier(ebbinghaus_retention(4.0, half_life_days=DREAM_HALF_LIFE_DAYS)), "faint")

        # Verify module contains zero static Chinese emotion/intent wordlists.
        src = (Path(__file__).resolve().parents[1] / "companion_v2" / "conversation" / "biomimetic_life_recall.py").read_text(encoding="utf-8")
        for forbidden_lexicon_name in ("EMOTION_WORDS", "MOOD_KEYWORDS", "TOPIC_LEXICON", "STOPWORDS"):
            self.assertNotIn(forbidden_lexicon_name, src)

    def test_biomimetic_lexical_and_embedding_recall_and_cooldown_anti_repetition(self):
        materials = _make_books_and_dreams_materials(AT)
        candidates = extract_recall_candidates(materials, now=AT)
        self.assertGreaterEqual(len(candidates), 10)

        # 1. Unrelated greeting recalls NOTHING (0 token bloat!).
        ring = BiomimeticRecallCooldownRing()
        greeting_hits = select_biomimetic_impressions(
            candidates, current_text="早安，今天天气怎么样？", context_key="ctx-1", cooldown_ring=ring, now_ts=100.0,
        )
        self.assertEqual(greeting_hits, ())

        # 2. Mentioning book topic/title recalls top matching sentences with the expected micro-format.
        book_hits_t1 = select_biomimetic_impressions(
            candidates, current_text="你前阵子看《雪国》的时候对车窗灯火和隧道有什么印象？",
            context_key="ctx-1", max_items=1, cooldown_ring=ring, now_ts=100.0,
        )
        self.assertEqual(len(book_hits_t1), 1)
        self.assertIn("[读书·有些模糊]《雪国》（4天前读过）", book_hits_t1[0].rendered_line)
        first_hash = book_hits_t1[0].candidate.sentence_hash

        # 3. Cooldown ring prevents verbatim repetition on the immediate next turn!
        book_hits_t2 = select_biomimetic_impressions(
            candidates, current_text="《雪国》里还有别的让你印象深的地方吗？",
            context_key="ctx-1", max_items=1, cooldown_ring=ring, now_ts=120.0,
        )
        self.assertEqual(len(book_hits_t2), 1)
        self.assertNotEqual(book_hits_t2[0].candidate.sentence_hash, first_hash)

        # 4. Dream recall surfaces matching dream fragment with clarity tag.
        dream_hits = select_biomimetic_impressions(
            candidates, current_text="刚才在站台等末班车的时候起雾了",
            context_key="ctx-2", max_items=2, cooldown_ring=ring, now_ts=100.0,
        )
        self.assertTrue(any("[残梦·印象尚清]" in item.rendered_line or "[残梦·有些模糊]" in item.rendered_line for item in dream_hits))
        self.assertTrue(any("末班车" in item.rendered_line for item in dream_hits))

        # 5. Embedding cosine path recalls semantically matched sentence even with ZERO lexical overlap!
        target_cand = next(c for c in candidates if c.kind == "dream" and "蓝鲸" in c.sentence)

        def _fake_embed(texts):
            # Query (index 0) and target_cand share vector [1, 0]; all others get [0, 1].
            vecs = [[1.0, 0.0]]
            for txt in texts[1:]:
                vecs.append([1.0, 0.0] if "蓝鲸" in txt else [0.0, 1.0])
            return vecs

        emb_hits = select_biomimetic_impressions(
            candidates,
            current_text="ocean cetacean sanctuary",
            context_key="ctx-emb",
            max_items=1,
            cooldown_ring=ring,
            embed_fn=_fake_embed,
            now_ts=100.0,
        )
        self.assertEqual(len(emb_hits), 1)
        self.assertEqual(emb_hits[0].candidate.sentence_hash, target_cand.sentence_hash)
        self.assertIn("[残梦·只剩零星印象]", emb_hits[0].rendered_line)

    async def test_zone_c_volume_compression_and_zero_kv_cache_zone_ab_drift(self):
        private_scope = ScopeRef(
            "inst-1242", "qq-main", ScopeKind.PRIVATE, "member-1",
            "bot-1", "account-1", "priv-win", "priv-sess",
        )
        private_source = SourceRef(
            "state-src-1242", "role.state", private_scope,
            VersionRef("state-src-1242", 1), AT,
        )
        raw_sim = _bloated_solver_simulation(sleep_state="awake", cycle_applicable=True)
        state_mat = ContextContribution(
            "role-state", "role.state", "role_state", ContributionState.READY,
            encode({"simulation": raw_sim, "activities": {"items": [], "partial": False}}),
            private_source,
        )
        intensity_mat = ContextContribution(
            "role-state-int", "role.state", "role_state_intensity", ContributionState.READY,
            encode({"intensity": 60}), private_source,
        )
        life_mats = _make_books_and_dreams_materials(AT)
        raw_life_chars = sum(len(m.payload) for m in life_mats)

        role_state_owner = NS(
            service=NS(settings=lambda *_args: ({"enabled": True, "mood_enabled": True, "cycle_enabled": True}, "tok")),
            capture=lambda *_args: {"state": "ready"},
            contributions=lambda *_args, **_kwargs: (state_mat, intensity_mat),
            instruction=ConversationStateContext.instruction,
            base_instruction=ConversationStateContext.base_instruction,
            is_feeling_only=ConversationStateContext.is_feeling_only,
        )
        life_owner = NS(
            capture=lambda *_args, **_kwargs: {"state": "ready", "references": []},
            contributions=lambda *_args, **_kwargs: life_mats,
        )
        messages = NS(
            role_profile_context=None,
            acquaintance=NS(card_contribution=lambda *_args, **_kwargs: None),
            knowledge=None,
            proactive_inspirations=None,
            relationship_profile_context=None,
            memory_context=None,
            relationship_context=None,
            life_context=life_owner,
            role_growth_context=None,
            role_self_review_context=None,
            open_items_context=None,
            role_state_context=role_state_owner,
            expression_style_context=None,
            group_context=NS(authorize=lambda *_args: None),
            group_network=NS(contribution=lambda *_args, **_kwargs: None),
            group_memory=NS(context=NS(capture=lambda *_args: {}, contributions=lambda *_args: ())),
        )
        perception_settings = {
            "guidance": "",
            "calendar_timezone": "Asia/Shanghai",
            "calendar_enabled": False,
            "current_time_enabled": False,
            "platform_enabled": False,
            "model_route_enabled": False,
            "configured_modalities_enabled": False,
            "life_dream_mode": "auto",
        }
        reply_values = {
            REPLY_GROUP + ".style_prompt": "",
            REPLY_GROUP + ".prompt_style_mode": "free",
            REPLY_GROUP + ".enable_humanized_expression": False,
            REPLY_GROUP + ".humanized_expression_prompt": "",
        }
        application = NS(
            messages=messages,
            perception_settings=NS(capture=lambda *_args: {"settings": perception_settings}),
            reply_settings=NS(snapshot=lambda *_args: NS(values=reply_values)),
            router=NS(profiles={}),
            tools=NS(group_participation=None),
        )
        context = NS(
            scope=private_scope,
            actor=NS(principal=NS(native_account_id="member-1")),
            role_binding=NS(role=NS(kind=SubjectKind.BOT, subject_id="role-a")),
            key="ctx-1242-kv",
        )

        async def _run_turn(text: str, eid: str):
            native_input = NS(text=text, event_id=eid, received_at=AT)
            prompt = build_core_reply_prompt(application, context, native_input, at=AT)
            ev = _Event()
            ev.extra[CORE_REPLY_CONTEXT_EXTRA] = {
                "prepared": {
                    "context": context,
                    "native_input": native_input,
                    "prompt_instruction": prompt.context_instruction,
                    "stable_prompt_instruction": prompt.stable_instruction,
                    "context_sections": prompt.sections,
                    "static_contract_features": prompt.static_contract_features,
                    "perception_options": prompt.perception_options,
                    "perception_context": prompt.perception_context,
                    "perception_instructions": prompt.perception_instructions,
                    "perception_guidance": prompt.perception_guidance,
                }
            }
            req = NS(
                system_prompt="你是当前绑定的人格。",
                prompt=text,
                model=None,
                image_urls=[],
                audio_urls=[],
                func_tool=None,
                extra_user_content_parts=[],
            )
            inject_core_reply_perception_policy(ev, req)
            await inject_core_reply_perception_context(ev, req)
            sys_hash = hashlib.sha256(req.system_prompt.encode("utf-8")).hexdigest()
            stable_hash = hashlib.sha256(prompt.stable_instruction.encode("utf-8")).hexdigest()
            extra_text = "\n".join(p.text for p in req.extra_user_content_parts)
            return prompt, sys_hash, stable_hash, extra_text

        # Turn 1: Unrelated greeting -> >= 50% life payload compression, 0 biomimetic recall section, no solver bloat!
        p1, sys_h1, stable_h1, extra1 = await _run_turn("早上好呀", "e-1")
        self.assertNotIn("biomimetic_life_recall", p1.sections)
        self.assertNotIn("anchor_date", extra1)
        self.assertNotIn("sleep_quality_range", extra1)
        self.assertNotIn("mood_dynamics", extra1)
        self.assertNotIn("start_offset", extra1)
        self.assertNotIn("source_key", extra1)
        self.assertIn("book_completed", extra1)
        self.assertIn("当前心绪", extra1)
        # Verify role_life Zone-C materials compressed by >= 50% vs raw unslimmed materials!
        life_block = next(b for b in p1.context_blocks if b.get("title") == "角色生活")
        slimmed_life_chars = len(json.dumps(life_block["materials"], ensure_ascii=False))
        self.assertLess(slimmed_life_chars, raw_life_chars * 0.50)

        # Turn 2: Book mention -> biomimetic recall surfaces in Zone C with the expected title & instruction!
        p2, sys_h2, stable_h2, extra2 = await _run_turn("你之前看《小王子》关于狐狸和玫瑰那段觉得怎么样？", "e-2")
        self.assertIn("biomimetic_life_recall", p2.sections)
        self.assertIn(BIOMIMETIC_RECALL_SECTION_TITLE, extra2)
        self.assertIn(BIOMIMETIC_RECALL_INSTRUCTION, extra2)
        self.assertIn("[读书·印象尚清]《小王子》（昨天读过）", extra2)
        self.assertNotIn(BIOMIMETIC_RECALL_SECTION_TITLE, p2.stable_instruction)

        # Turn 3: Dream topic -> biomimetic recall surfaces dream fragment in Zone C!
        p3, sys_h3, stable_h3, extra3 = await _run_turn("今晚在站台等末班车，感觉像在做梦一样", "e-3")
        self.assertIn("biomimetic_life_recall", p3.sections)
        self.assertIn("末班车", extra3)

        # CRITICAL KV-CACHE INVARIANT: Zone A/B system_prompt & stable_instruction 100% byte-identical across ALL 3 turns!
        self.assertEqual(sys_h1, sys_h2)
        self.assertEqual(sys_h2, sys_h3)
        self.assertEqual(stable_h1, stable_h2)
        self.assertEqual(stable_h2, stable_h3)


if __name__ == "__main__":
    unittest.main()
