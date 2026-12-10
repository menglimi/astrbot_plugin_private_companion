"""Regression tests for extra-tail slimming, concurrent prefetch, daily-pinned slow-block hoisting,
compaction reverse-import removal, expression-review circuit breaker, judge slimming, and prompt tri-state.
"""

from __future__ import annotations

import ast
import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_biomimetic_recall import (
    BOOK_HALF_LIFE_DAYS,
    DREAM_HALF_LIFE_DAYS,
    BiomimeticRecallMemory,
    apply_biomimetic_life_recall,
    biomimetic_fuzzy_recall,
    clarity_and_cap_for_retention,
    ebbinghaus_retention,
    recall_book_impressions,
    recall_dream_fragments,
    serial_position_prior,
)
from astrbot_host.core_reply_context import (
    _legacy_memory_materials,
    build_core_reply_prompt,
    build_core_reply_prompt_async,
)
from astrbot_host.core_reply_extra_slimmer import (
    DailyPinnedHoistCache,
    STRIPPED_METADATA_SHELL_KEYS,
    compute_outfit_revision,
    slim_group_participation_payload,
    slim_proactive_inspirations_material,
    slim_role_state_payload,
    slim_sent_messages_after_last_user,
    split_daily_static_perception,
    split_person_card_static_and_dynamic,
    strip_metadata_shells,
    window_role_state_schedule,
)
from astrbot_host.kv_prefix_drift_guard import KVPrefixDriftGuard, observe_core_request_kv_prefix_drift
from companion_v2.conversation.foreground import ContextContribution, ContributionState
from companion_v2.conversation.life_context import JOURNAL_MODES, normalize_journal_mode
from companion_v2.expression.review import (
    CIRCUIT_COOLDOWN_BASE_SECONDS,
    CIRCUIT_FAILURE_THRESHOLD,
    ExpressionDraftReview,
    KIND as EXPRESSION_REVIEW_KIND,
)
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind
from companion_v2.proactive.persona_judge import (
    JUDGE_DIALOGUE_MAX_CHARS,
    JUDGE_DIALOGUE_TURN_LIMIT,
    JUDGE_HISTORY_ITEM_LIMIT,
    _slim_judge_dialogue,
    judge_request,
)
from companion_v2.proactive.prompts import PURPOSE_INSTRUCTIONS
from companion_v2.storage import compaction as storage_compaction
from companion_v2.system_prompts.catalog import ENTRY_BY_KEY, FIELD_DEFAULTS
from companion_v2.system_prompts.context import (
    DISABLED_SENTINEL,
    PROMPT_STATE_CUSTOM,
    PROMPT_STATE_DISABLED,
    PROMPT_STATE_INHERIT,
    SystemPromptContext,
    resolve_prompt_state,
)


AT = datetime(2026, 10, 16, 10, 30, tzinfo=timezone.utc)


def _stub_messages(**overrides):
    defaults = {
        "role_profile_context": None,
        "acquaintance": NS(card_contribution=lambda *_a, **_kw: None),
        "knowledge": None,
        "proactive_inspirations": None,
        "relationship_profile_context": None,
        "memory_context": None,
        "relationship_context": None,
        "life_context": None,
        "role_growth_context": None,
        "role_self_review_context": None,
        "open_items_context": None,
        "role_state_context": None,
        "expression_style_context": None,
        "group_context": NS(authorize=lambda *_a: None),
        "group_network": NS(contribution=lambda *_a, **_kw: None),
        "group_memory": NS(context=NS(capture=lambda *_a: {}, contributions=lambda *_a: ())),
    }
    defaults.update(overrides)
    return NS(**defaults)


def _stub_settings():
    return {
        "guidance": "",
        "calendar_enabled": False,
        "current_time_enabled": True,
        "calendar_timezone": "Asia/Shanghai",
        "platform_enabled": False,
        "model_route_enabled": False,
        "configured_modalities_enabled": False,
    }


def _private_context():
    return NS(
        scope=NS(kind=ScopeKind.PRIVATE, installation_id="inst-1", platform="qq-main", key="priv-1"),
        key="priv-ctx",
        actor=NS(principal="user-1"),
        role_binding=NS(role="role-a"),
    )


class CompactionArchitectureTests(unittest.TestCase):
    def test_compaction_module_has_zero_astrbot_host_imports(self):
        compaction_path = Path(storage_compaction.__file__).resolve()
        tree = ast.parse(compaction_path.read_text(encoding="utf-8"))
        offenders = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("astrbot_host"):
                        offenders.append(alias.name)
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if mod.startswith("astrbot_host"):
                    offenders.append(mod)
        self.assertEqual(offenders, [], f"Reverse import detected in compaction.py: {offenders}")

    def test_register_native_image_migrator_roundtrip(self):
        prev = storage_compaction._NATIVE_IMAGE_MIGRATOR
        try:
            sentinel = lambda path, batch_size=64: {"migrated": 1, "dir": str(path)}
            storage_compaction.register_native_image_migrator(sentinel)
            self.assertIs(storage_compaction._NATIVE_IMAGE_MIGRATOR, sentinel)
        finally:
            storage_compaction.register_native_image_migrator(prev)


class ExtraSlimmingAndHoistTests(unittest.IsolatedAsyncioTestCase):
    def test_strip_metadata_shells_removes_internal_keys_recursively(self):
        raw = {
            "evidence_id": "ev-42",
            "text": "刚在海港城市立音乐厅排练完",
            "changed_by": "system",
            "installation_id": "inst-secret",
            "cycle_sources": ["a", "b"],
            "nested": {
                "content_class": "internal",
                "instruction_authority": "host",
                "evidence_authority": "derived",
                "owner": "role.state",
                "purpose": "role_state",
                "keep_me": 123,
            },
        }
        cleaned = strip_metadata_shells(raw)
        for key in STRIPPED_METADATA_SHELL_KEYS:
            self.assertNotIn(key, cleaned)
            self.assertNotIn(key, cleaned["nested"])
        self.assertEqual(cleaned["evidence_id"], "ev-42")
        self.assertEqual(cleaned["text"], "刚在海港城市立音乐厅排练完")
        self.assertEqual(cleaned["nested"]["keep_me"], 123)

    def test_window_role_state_schedule_windows_large_day_schedule(self):
        items = []
        for hour in range(8, 20):
            status = "completed" if hour < 10 else ("in_progress" if hour == 10 else "planned")
            items.append({
                "start_at": f"2026-10-16T{hour:02d}:00:00+00:00",
                "end_at": f"2026-10-16T{hour + 1:02d}:00:00+00:00",
                "title": f"日程-{hour:02d}点",
                "status": status,
            })
        windowed = window_role_state_schedule({"schedule": items, "energy": 75}, now=AT)
        kept_titles = [item["title"] for item in windowed["schedule"]]
        self.assertEqual(kept_titles, ["日程-09点", "日程-10点", "日程-11点", "日程-12点"])
        self.assertIn("schedule_summary", windowed)
        self.assertIn("其余 8 项日程", windowed["schedule_summary"])
        self.assertEqual(windowed["energy"], 75)

    def test_split_person_card_separates_static_header_from_volatile_counters(self):
        card = ContextContribution(
            "person-1", "person", "current_person_card", ContributionState.READY,
            json.dumps({
                "native_account_id": "200",
                "display_name": "小明",
                "favorite_tea": "大吉岭",
                "msg_count": 99,
                "last_seen": "2026-10-16T10:00:00Z",
                "changed_by": "internal",
            }),
        )
        static_mat, dynamic_mat = split_person_card_static_and_dynamic(card)
        self.assertIsNotNone(static_mat)
        self.assertIsNotNone(dynamic_mat)
        static_doc = json.loads(static_mat.payload)
        dynamic_doc = json.loads(dynamic_mat.payload)
        self.assertEqual(static_doc, {"native_account_id": "200", "display_name": "小明", "favorite_tea": "大吉岭"})
        self.assertEqual(dynamic_doc, {"msg_count": 99, "last_seen": "2026-10-16T10:00:00Z"})

    def test_slim_group_participation_and_inspirations_and_sent(self):
        gp = slim_group_participation_payload({
            "active_speakers": ["A", "B"],
            "speaker_history": [{"text": "m1"}, {"text": "m2"}, {"text": "m3"}],
            "owner": "group.participation",
        })
        self.assertNotIn("speaker_history", gp)
        self.assertNotIn("owner", gp)
        self.assertEqual(gp["speaker_history_count"], 3)

        insp = ContextContribution(
            "insp-1", "proactive.inspirations", "shared_news_provenance", ContributionState.READY,
            json.dumps({"items": [
                {"text": "A" * 400, "owner": "internal"},
                {"text": "second item"},
                {"text": "third item"},
            ]}),
        )
        slim_insp = slim_proactive_inspirations_material(insp)
        decoded = json.loads(slim_insp.payload)
        self.assertEqual(len(decoded["items"]), 1)
        self.assertLessEqual(len(decoded["items"][0]["text"]), 241)
        self.assertNotIn("owner", decoded["items"][0])
        self.assertEqual(decoded["omitted_count"], 2)

        sent = slim_sent_messages_after_last_user(
            [
                {
                    "text": "old",
                    "delivered_at": "2026-10-16T09:00:00+00:00",
                    "owner": "proactive.contact",
                    "changed_by": "internal",
                },
                {
                    "text": "new",
                    "delivered_at": "2026-10-16T10:40:00+00:00",
                    "owner": "proactive.contact",
                    "changed_by": "internal",
                    "installation_id": "inst-secret",
                },
            ],
            last_user_at=AT,
        )
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0]["text"], "new")
        self.assertEqual(sent[0]["owner"], "proactive.contact")
        self.assertNotIn("changed_by", sent[0])
        self.assertNotIn("installation_id", sent[0])

    def test_daily_context_hoist_tracks_current_material_and_keeps_expression_per_turn(self):
        growth_version = {"text": "上午版成长记录"}
        expr_version = {"text": "上午版表达风格"}

        def _make_owner(box, purpose):
            return NS(
                capture=lambda *_a, **_kw: {"v": box["text"]},
                contributions=lambda snap, *_a, **_kw: (
                    ContextContribution(
                        f"id-{purpose}", purpose, purpose, ContributionState.READY,
                        json.dumps({"summary": snap["v"]}),
                    ),
                ),
            )

        from unittest.mock import patch

        # Do NOT manually pre-attach _daily_pin_cache: production build_core_reply_prompt
        # must lazily instantiate DailyPinnedHoistCache on application automatically.
        app = NS(
            runtime=None,
            background_history=NS(
                capture=lambda *_a, **_kw: "snap",
                read=lambda *_a, **_kw: [
                    {
                        "owner": "proactive.contact",
                        "text": "晚上记得早点睡",
                        "delivered_at": "2026-10-16T08:30:00+00:00",
                        "changed_by": "internal-shell",
                        "installation_id": "inst-secret",
                        "_history_round": "delivery:sleep-reminder",
                        "_history_part": {"sequence": 1, "part_count": 1},
                        "_history_same_window": True,
                    },
                ],
            ),
            messages=_stub_messages(
                role_growth_context=_make_owner(growth_version, "role_growth"),
                expression_style_context=NS(
                    capture=lambda *_a, **_kw: {"v": expr_version["text"]},
                    contributions=lambda snap, *_a, **_kw: (
                        ContextContribution(
                            "expr-1", "role.expression", "expression_style_rule",
                            ContributionState.READY, json.dumps({"rule": snap["v"]}),
                        ),
                    ),
                ),
            ),
            perception_settings=NS(capture=lambda *_a: {"settings": _stub_settings()}),
            router=NS(profiles={}),
        )
        ctx = _private_context()
        morning = datetime(2026, 10, 16, 1, 0, tzinfo=timezone.utc)   # 09:00 Asia/Shanghai
        evening = datetime(2026, 10, 16, 12, 0, tzinfo=timezone.utc)  # 20:00 Asia/Shanghai
        next_day = datetime(2026, 10, 17, 1, 0, tzinfo=timezone.utc)  # 09:00 next day

        with patch("companion_v2.expression.configuration.read_settings", return_value=NS(enabled=True)):
            p1 = build_core_reply_prompt(app, ctx, NS(text="早安", event_id="e1"), at=morning)
            self.assertIsInstance(getattr(app, "_daily_pin_cache", None), DailyPinnedHoistCache)
            self.assertIn("上午版成长记录", p1.stable_instruction)
            self.assertIn("上午版表达风格", p1.context_instruction)
            self.assertNotIn("上午版表达风格", p1.stable_instruction)
            self.assertNotIn("上午版成长记录", p1.context_instruction)
            self.assertIn("晚上记得早点睡", p1.context_instruction)
            self.assertNotIn("internal-shell", p1.context_instruction)
            self.assertNotIn("inst-secret", p1.context_instruction)
            # Preserving `owner` on sent_messages is required for _confirmed_contact
            # to fold confirmed proactive turns into private_reply_context & host history.
            from astrbot_host.core_reply_perception import _confirmed_contact
            sent_block = next(
                block for block in p1.context_blocks
                if block.get("title") == "本窗口已发送的主动消息与提醒"
            )
            self.assertEqual(sent_block["materials"][0]["content"].get("owner"), "proactive.contact")
            self.assertIsNotNone(_confirmed_contact(sent_block["materials"][0]))

            # Mid-day background mutation stays pinned to preserve Layer-2 KV-Cache,
            # while per-turn expression_style updates immediately in context_instruction.
            growth_version["text"] = "晚间突变成长记录"
            expr_version["text"] = "晚间突变表达风格"
            p2 = build_core_reply_prompt(app, ctx, NS(text="晚上好", event_id="e2"), at=evening)
            self.assertEqual(p1.stable_instruction, p2.stable_instruction)
            self.assertIn("上午版成长记录", p2.stable_instruction)
            self.assertNotIn("晚间突变成长记录", p2.stable_instruction)
            self.assertIn("晚间突变表达风格", p2.context_instruction)

            # Explicit invalidation (e.g. permission change or manual edit) refreshes same-day pin.
            app._daily_pin_cache.invalidate(role_key=ctx.key, section="growth")
            p2_refreshed = build_core_reply_prompt(app, ctx, NS(text="晚上好", event_id="e2b"), at=evening)
            self.assertIn("晚间突变成长记录", p2_refreshed.stable_instruction)
            self.assertNotIn("上午版成长记录", p2_refreshed.stable_instruction)

            # Next local day cleanly picks up the new pinned snapshot without manual invalidation.
            growth_version["text"] = "次日新版成长记录"
            p3 = build_core_reply_prompt(app, ctx, NS(text="新的一天", event_id="e3"), at=next_day)
            self.assertIn("次日新版成长记录", p3.stable_instruction)
            self.assertIn("晚间突变表达风格", p3.context_instruction)

    def test_daily_pinned_hoist_cache_does_not_pin_transient_empty_render(self):
        cache = DailyPinnedHoistCache()
        responses = iter(["", None, "有效成长记录", "不应覆盖的晚间内容"])
        calls = 0

        def _loader():
            nonlocal calls
            calls += 1
            return next(responses)

        common = {
            "role_key": "role-1",
            "scope_kind": "private",
            "local_day": "2026-10-16",
            "section": "role_growth",
            "loader": _loader,
        }
        # First transient empty/None renders must NOT be pinned for the whole day.
        self.assertEqual(cache.get_or_pin(**common), "")
        self.assertEqual(cache.get_or_pin(**common), "")
        self.assertEqual(calls, 2)

        # First non-empty render succeeds and gets pinned for subsequent turns that day.
        self.assertEqual(cache.get_or_pin(**common), "有效成长记录")
        self.assertEqual(calls, 3)
        self.assertEqual(cache.get_or_pin(**common), "有效成长记录")
        self.assertEqual(calls, 3)

        # After explicit invalidation, the next call loads fresh content.
        cache.invalidate(role_key="role-1")
        self.assertEqual(cache.get_or_pin(**common), "不应覆盖的晚间内容")
        self.assertEqual(calls, 4)

    def test_external_memory_skipped_when_delegated_and_opt_out_flag_set(self):
        app = NS(
            messages=_stub_messages(
                memory_context=NS(
                    delegated=lambda _ctx=None: True,
                    capture=lambda *_a, **_kw: None,
                    contributions=lambda *_a, **_kw: (),
                ),
            ),
            perception_settings=NS(capture=lambda *_a: {"settings": _stub_settings()}),
            router=NS(profiles={}),
        )
        ext_mem = NS(skip_when_delegated=True, items=({"text": "dup"},))
        prompt = build_core_reply_prompt(
            app, _private_context(), NS(text="你好", event_id="e-ext"), at=AT, external_memory=ext_mem
        )
        self.assertNotIn("external_memory", prompt.sections)

    async def test_build_core_reply_prompt_async_runs_prefetch_readers_concurrently(self):
        app = NS(
            messages=_stub_messages(),
            perception_settings=NS(capture=lambda *_a: {"settings": _stub_settings()}),
            router=NS(profiles={}),
        )
        ran = []

        def _slow(name):
            def _fn():
                time.sleep(0.08)
                ran.append(name)
            return _fn

        started = time.perf_counter()
        prompt = await build_core_reply_prompt_async(
            app,
            _private_context(),
            NS(text="并发预取", event_id="e-async"),
            at=AT,
            prefetch_readers={"a": _slow("a"), "b": _slow("b"), "c": _slow("c")},
        )
        elapsed = time.perf_counter() - started
        self.assertEqual(set(ran), {"a", "b", "c"})
        self.assertLess(elapsed, 0.22, f"Expected concurrent prefetch (<0.22s), took {elapsed:.3f}s")
        self.assertTrue(prompt.sections)

    async def test_build_core_reply_prompt_async_forwards_laya_decision_and_matches_sync_signature(self):
        import inspect
        from unittest.mock import patch

        sync_params = set(inspect.signature(build_core_reply_prompt).parameters)
        async_params = set(inspect.signature(build_core_reply_prompt_async).parameters)
        self.assertTrue(
            sync_params.issubset(async_params),
            f"build_core_reply_prompt_async missing parameters: {sorted(sync_params - async_params)}",
        )

        app = NS(
            messages=_stub_messages(),
            perception_settings=NS(capture=lambda *_a: {"settings": _stub_settings()}),
            router=NS(profiles={}),
        )
        laya_decision = {"reply_intent": "comfort", "reply_style": "gentle"}
        captured_kwargs = {}
        real_sync = build_core_reply_prompt

        def _spy(*args, **kwargs):
            captured_kwargs.update(kwargs)
            return real_sync(*args, **kwargs)

        with patch("astrbot_host.core_reply_context.build_core_reply_prompt", side_effect=_spy):
            prompt = await build_core_reply_prompt_async(
                app,
                _private_context(),
                NS(text="有点累", event_id="e-laya"),
                at=AT,
                laya_decision=laya_decision,
            )

        self.assertIs(captured_kwargs.get("laya_decision"), laya_decision)
        self.assertTrue(prompt.sections)


class ExpressionReviewCircuitBreakerTests(unittest.IsolatedAsyncioTestCase):
    async def test_three_consecutive_failures_trip_circuit_and_avoid_pending_leak(self):
        now_box = {"at": AT}
        submit_calls = 0

        class _Tx:
            def __enter__(self):
                return self
            def __exit__(self, *_a):
                return False

        runtime = NS(transaction=lambda: _Tx())
        review = ExpressionDraftReview(runtime)

        def _submit(_spec):
            nonlocal submit_calls
            submit_calls += 1
            return Outcome.success(True)

        review.tasks = NS(now=lambda: now_box["at"], submit=_submit)
        review.gateway = NS(router=NS(profiles={EXPRESSION_REVIEW_KIND: object()}))
        review.app = object()
        review.runner = NS(run=AsyncMock(side_effect=TimeoutError("provider timed out")))
        review.contact_runner = review.runner

        parent_run = NS(
            task=NS(
                task_id="parent-1",
                spec=NS(kind="conversation.reply", context="ctx-1", request_ref="batch-1"),
            ),
            validate=lambda: None,
        )
        from companion_v2.conversation.foreground import PromptMaterial
        rule = PromptMaterial("role.expression", "expression_style_rule", "不要堆砌感叹号")
        request = NS(context=NS(materials=(rule,)))
        draft = NS(text="今天天气真不错呀", claims=())

        for _ in range(CIRCUIT_FAILURE_THRESHOLD):
            out = await review.review(parent_run, request, draft)
            self.assertEqual(out, draft.text)

        self.assertEqual(submit_calls, CIRCUIT_FAILURE_THRESHOLD)
        self.assertTrue(review._circuit_is_open(EXPRESSION_REVIEW_KIND, now_box["at"]))

        # 4th call during cooldown must short-circuit without calling submit or leaking pending!
        now_box["at"] = AT + timedelta(seconds=60)
        out4 = await review.review(parent_run, request, draft)
        self.assertEqual(out4, draft.text)
        self.assertEqual(submit_calls, CIRCUIT_FAILURE_THRESHOLD)
        self.assertEqual(review.pending, {})

        # After cooldown elapses and a review succeeds, circuit resets cleanly.
        now_box["at"] = AT + timedelta(seconds=CIRCUIT_COOLDOWN_BASE_SECONDS + 10)
        review.runner = NS(
            run=AsyncMock(return_value=Outcome.success(NS(task=NS(state="succeeded"))))
        )
        out5 = await review.review(parent_run, request, draft)
        self.assertEqual(out5, draft.text)
        self.assertEqual(submit_calls, CIRCUIT_FAILURE_THRESHOLD + 1)
        self.assertFalse(review._circuit_is_open(EXPRESSION_REVIEW_KIND, now_box["at"]))
        self.assertEqual(review._consecutive_failures.get(EXPRESSION_REVIEW_KIND, 0), 0)


class PersonaJudgeSlimmingTests(unittest.TestCase):
    def test_slim_judge_dialogue_and_history_bounds(self):
        long_dialogue = [
            {"role": "user", "text": f"msg-{i} " + ("内容" * 200)}
            for i in range(15)
        ]
        slim = _slim_judge_dialogue(long_dialogue)
        self.assertLessEqual(len(slim), JUDGE_DIALOGUE_TURN_LIMIT)
        total_chars = sum(len(item["text"]) for item in slim)
        self.assertLessEqual(total_chars, JUDGE_DIALOGUE_MAX_CHARS + 5)
        self.assertTrue(slim[-1]["text"].startswith("msg-14"))

        from companion_v2.foundation.refs import ScopeRef, SubjectKind, SubjectRef
        from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, RoleBinding

        scope = ScopeRef("inst-1", "qq-main", ScopeKind.PRIVATE, "u-1", "bot-1", "acct-1", "conv-1", "sess-1")
        principal = AuthenticatedHostPrincipal(
            "inst-1", "host-1", "qq-main", "u-1", bot_id="bot-1", account_id="acct-1"
        )
        role_binding = RoleBinding(
            scope=scope,
            role=SubjectRef("inst-1", SubjectKind.BOT, "role-a"),
            revision=1,
        )
        job = {
            "purpose": "care",
            "body": "刚才散步回来，顺便看看你忙完没。",
            "at": "2026-10-16T10:30:00Z",
            "local": {"local_time": "18:30", "part_of_day": "evening"},
            "confidence": 0.8,
            "note": "",
            "records": (),
            "history": [{"text": f"h-{i}", "at": f"2026-10-16T0{i}:00:00Z"} for i in range(8)],
            "dialogue": long_dialogue,
            "cause_id": "cause-1",
            "context": NS(actor=NS(principal=principal), scope=scope, role_binding=role_binding),
            "observed_at": AT,
            "role_instruction": "角色设定",
        }
        req = judge_request(job)
        payload_blob = "\n".join(m.payload for m in req.context.materials)
        self.assertIn("h-7", payload_blob)
        self.assertNotIn("h-0", payload_blob)
        self.assertLessEqual(JUDGE_HISTORY_ITEM_LIMIT, 3)


class Issue730PromptsAndLifeTests(unittest.TestCase):
    def test_system_prompt_tristate_and_locked_safety_entries(self):
        removable = next(e for e in ENTRY_BY_KEY.values() if e.can_disable)
        locked = next(e for e in ENTRY_BY_KEY.values() if not e.can_disable)

        self.assertEqual(resolve_prompt_state(removable.key, None), (PROMPT_STATE_INHERIT, FIELD_DEFAULTS[removable.key]))
        self.assertEqual(resolve_prompt_state(removable.key, FIELD_DEFAULTS[removable.key]), (PROMPT_STATE_INHERIT, FIELD_DEFAULTS[removable.key]))
        self.assertEqual(resolve_prompt_state(removable.key, "自定义规则"), (PROMPT_STATE_CUSTOM, "自定义规则"))
        self.assertEqual(resolve_prompt_state(removable.key, ""), (PROMPT_STATE_DISABLED, ""))
        self.assertEqual(resolve_prompt_state(removable.key, DISABLED_SENTINEL), (PROMPT_STATE_DISABLED, ""))

        # Locked entries MUST NEVER disable on "" or DISABLED_SENTINEL.
        self.assertEqual(resolve_prompt_state(locked.key, ""), (PROMPT_STATE_INHERIT, FIELD_DEFAULTS[locked.key]))
        self.assertEqual(resolve_prompt_state(locked.key, DISABLED_SENTINEL), (PROMPT_STATE_INHERIT, FIELD_DEFAULTS[locked.key]))

        ctx_reader = SystemPromptContext(runtime=NS(configuration_store=None))
        ctx_reader.read = Mock(return_value={
            **FIELD_DEFAULTS,
            removable.key: DISABLED_SENTINEL,
            locked.key: DISABLED_SENTINEL,
        })
        self.assertIn(removable.key, ctx_reader.disabled_keys(None))
        self.assertNotIn(locked.key, ctx_reader.disabled_keys(None))
        overrides = ctx_reader.overrides(None)
        self.assertEqual(overrides.get(removable.key), "")
        self.assertNotIn(locked.key, overrides)

    def test_life_context_full_alias_and_followup_positive_wording(self):
        self.assertIn("full", JOURNAL_MODES)
        self.assertEqual(normalize_journal_mode("full"), "body")
        self.assertEqual(normalize_journal_mode("SUMMARY"), "summary")
        self.assertEqual(normalize_journal_mode("unknown_mode"), "auto")
        self.assertNotIn("不是不自然地", PURPOSE_INSTRUCTIONS["followup"])


class Issue1242And1272SlimmingHoistAndBiomimeticTests(unittest.TestCase):
    def test_legacy_memory_skipped_when_delegated_and_falls_back_when_undelegated(self):
        legacy_calls = []

        def _fake_legacy_query(context, **_kwargs):
            legacy_calls.append(context.key)
            return Outcome.success({
                "items": [{"id": "leg-1", "text": "旧版迁入偏好：喜欢热桂花乌龙茶。"}],
            })

        legacy_port = NS(query=_fake_legacy_query, verify=lambda *_a, **_kw: None)
        access_port = NS(policy_for=lambda _ctx: NS(automatic_context=True, context_items=3, query_items=3, context_chars=2000))
        memory_owner = NS(query=NS(legacy=legacy_port), writer=NS(access=access_port))

        delegated_flag = {"value": True}
        app = NS(
            runtime=None,
            memory=memory_owner,
            messages=_stub_messages(
                memory_context=NS(
                    delegated=lambda _ctx=None: delegated_flag["value"],
                    capture=lambda *_a, **_kw: None,
                    contributions=lambda *_a, **_kw: (),
                ),
            ),
            perception_settings=NS(capture=lambda *_a: {"settings": _stub_settings()}),
            router=NS(profiles={}),
        )
        ctx = _private_context()

        # Direct helper short-circuits cleanly when delegated=True.
        self.assertEqual(
            _legacy_memory_materials(memory_owner, ctx, NS(text="喝茶", event_id="e0"), AT, "Asia/Shanghai", delegated=True),
            (),
        )
        self.assertEqual(legacy_calls, [])

        # 1. External memory delegated -> skip redundant legacy_memory completely.
        p_delegated = build_core_reply_prompt(app, ctx, NS(text="今天喝什么", event_id="e1"), at=AT)
        self.assertNotIn("legacy_memory", p_delegated.sections)
        self.assertNotIn("热桂花乌龙茶", p_delegated.context_instruction)
        self.assertFalse(p_delegated.static_contract_features["legacy_memory"])
        self.assertEqual(legacy_calls, [])

        # 2. External memory disabled/fallback (mem_delegated=False) -> auto-fallback restores legacy_memory!
        delegated_flag["value"] = False
        p_fallback = build_core_reply_prompt(app, ctx, NS(text="今天喝什么", event_id="e2"), at=AT)
        self.assertIn("legacy_memory", p_fallback.sections)
        self.assertIn("热桂花乌龙茶", p_fallback.context_instruction)
        self.assertTrue(p_fallback.static_contract_features["legacy_memory"])
        self.assertEqual(legacy_calls, [ctx.key])

    def test_slim_role_state_trims_completed_activities_and_non_sleep_solver_fields(self):
        long_id = "role-activity-" + ("a" * 64)
        awake_payload = {
            "observed_at": AT.isoformat(),
            "simulation": {
                "state": "saved",
                "basis": "role_simulation",
                "revision": 42,
                "values": {"mood": "轻松愉快", "energy": 84},
                "sleep_execution": {
                    "basis": "execution_receipt",
                    "state": "awake",
                    "kind": "night",
                    "timezone": "Asia/Shanghai",
                    "request_id": "daily-sleep-2026-10-16-" + ("x" * 32),
                    "started_at": "2026-10-15T23:30:00+08:00",
                    "planned_wake_at": "2026-10-16T07:30:00+08:00",
                    "ended_at": "2026-10-16T07:25:00+08:00",
                    "slept_minutes": 475,
                    "target_minutes": 480,
                    "interruptions": 0,
                    "early_interruptions": 0,
                    "oversleep_minutes": 0,
                    "sleep_quality_range": [78, 92],
                    "workload_score": 41,
                    "sleep_debt_minutes": 15,
                    "homeostatic_pressure": 0.22,
                    "circadian_drive": 0.81,
                },
                "cycle_timeline": {
                    "basis": "role_simulation",
                    "applicability": "applicable",
                    "decision_origin": "model",
                    "initialization": "natural",
                    "mode": "six_phase",
                    "timezone": "Asia/Shanghai",
                    "anchor_date": "2026-10-01",
                    "cycle_start_date": "2026-10-01",
                    "cycle_number": 4,
                    "cycle_day": 16,
                    "cycle_days": 28,
                    "phase": "luteal",
                    "phase_day": 2,
                    "phase_days": 9,
                    "phase_start_date": "2026-10-15",
                    "next_phase": "pms",
                    "next_phase_date": "2026-10-24",
                    "variation_enabled": True,
                    "phase_plan": [{"phase": "menstrual", "days": 5}, {"phase": "luteal", "days": 9}],
                    "phase_expression": {"mood_tone": "平稳", "prompt": "整体平稳"},
                },
                "life_lease": {"episode": "reading", "until": "2026-10-16T11:30:00Z"},
                "active_episode": {"episode": "reading", "until": "2026-10-16T11:30:00Z"},
            },
            "activities": {
                "items": [
                    {
                        "id": long_id + "-1",
                        "revision": 7,
                        "state": "completed",
                        "kind": "reading",
                        "description": "旧已完成活动1",
                        "sources": [{"source_id": "src-1", "owner": "role.life"}],
                    },
                    {
                        "id": long_id + "-2",
                        "revision": 8,
                        "state": "completed",
                        "kind": "sleep",
                        "description": "旧已完成活动2",
                        "sources": [{"source_id": "src-2", "owner": "role.life"}],
                    },
                    {
                        "id": long_id + "-3",
                        "revision": 2,
                        "state": "active",
                        "kind": "reading",
                        "description": "正在读建筑随笔",
                        "sources": [{"source_id": "src-3", "owner": "role.life"}],
                    },
                ],
                "partial": False,
            },
        }
        slim = slim_role_state_payload(awake_payload, now=AT)
        # Completed historical activities and bulky internal IDs/sources are stripped.
        self.assertEqual(len(slim["activities"]["items"]), 1)
        self.assertEqual(slim["activities"]["items"][0]["description"], "正在读建筑随笔")
        self.assertEqual(slim["activities"]["completed_omitted"], 2)
        self.assertNotIn("id", slim["activities"]["items"][0])
        self.assertNotIn("sources", slim["activities"]["items"][0])
        self.assertNotIn("revision", slim["activities"]["items"][0])

        # Awake sleep_execution trims solver internals while keeping compact state/ended_at/slept_minutes.
        slim_sleep = slim["simulation"]["sleep_execution"]
        self.assertEqual(slim_sleep["state"], "awake")
        for solver_key in ("workload_score", "sleep_debt_minutes", "homeostatic_pressure", "circadian_drive", "request_id", "sleep_quality_range"):
            self.assertNotIn(solver_key, slim_sleep)

        # Cycle timeline keeps experiential fields and trims solver/calendar internals.
        slim_cycle = slim["simulation"]["cycle_timeline"]
        self.assertEqual(slim_cycle["phase"], "luteal")
        self.assertEqual(slim_cycle["cycle_day"], 16)
        for solver_key in ("anchor_date", "phase_plan", "variation_enabled", "decision_origin", "cycle_number"):
            self.assertNotIn(solver_key, slim_cycle)
        self.assertNotIn("life_lease", slim["simulation"])
        self.assertIn("active_episode", slim["simulation"])

        # Active sleeping state preserves live sleep progress framing fields.
        sleeping_payload = {
            "simulation": {
                "sleep_execution": {
                    "state": "sleeping",
                    "kind": "night",
                    "started_at": "2026-10-16T01:00:00+08:00",
                    "planned_wake_at": "2026-10-16T08:00:00+08:00",
                    "slept_minutes": 300,
                    "minutes_until_wake": 120,
                    "sleep_progress_note": "已睡5小时",
                    "workload_score": 60,
                    "request_id": "req-xyz",
                },
                "cycle_timeline": {"applicability": "not_applicable", "basis": "role_simulation"},
            },
        }
        slim_sleeping = slim_role_state_payload(sleeping_payload, now=AT)
        self.assertEqual(slim_sleeping["simulation"]["sleep_execution"]["slept_minutes"], 300)
        self.assertEqual(slim_sleeping["simulation"]["sleep_execution"]["minutes_until_wake"], 120)
        self.assertNotIn("workload_score", slim_sleeping["simulation"]["sleep_execution"])
        self.assertNotIn("cycle_timeline", slim_sleeping["simulation"])

    def test_daily_hoist_system_prompt_sha256_stable_and_immediate_outfit_revision_update(self):
        outfit_box = {
            "value": {
                "local_date": "2026-10-16",
                "prompt": "浅米色针织开衫配深蓝百褶裙，白色帆布鞋",
                "outfit_revision": 1,
            }
        }
        linked_box = {
            "value": "\n\n【已关联私聊账号的新对话】\n[{\"speaker\":\"user\",\"text\":\"另一端聊过想去海边\"}]"
        }
        settings = {
            **_stub_settings(),
            "calendar_enabled": True,
            "holiday_enabled": True,
            "holiday_country": "CN",
            "lunar_enabled": True,
            "automatic_solar_terms_enabled": True,
            "almanac_enabled": True,
        }
        role_profile = NS(capture=lambda *_a: {"fields": {"birthday": "10月16日"}}, instruction=lambda *_a: "")
        app = NS(
            runtime=None,
            calendar_planning=NS(today_outfit=lambda _ctx, _at: dict(outfit_box["value"])),
            messages=_stub_messages(role_profile_context=role_profile),
            perception_settings=NS(capture=lambda *_a: {"settings": settings}),
            router=NS(profiles={}),
        )
        ctx = _private_context()
        turn_1 = datetime(2026, 10, 16, 1, 10, tzinfo=timezone.utc)   # 09:10 Asia/Shanghai
        turn_2 = datetime(2026, 10, 16, 5, 45, tzinfo=timezone.utc)   # 13:45 Asia/Shanghai
        turn_3 = datetime(2026, 10, 16, 8, 20, tzinfo=timezone.utc)   # 16:20 Asia/Shanghai
        turn_4 = datetime(2026, 10, 16, 9, 5, tzinfo=timezone.utc)    # 17:05 Asia/Shanghai

        with patch("companion_v2.relationships.account_link_context.linked_context",
                   side_effect=lambda *_a, **_kw: linked_box["value"]):
            p1 = build_core_reply_prompt(app, ctx, NS(text="早呀", event_id="t1"), at=turn_1)
            p2 = build_core_reply_prompt(app, ctx, NS(text="午饭吃啥", event_id="t2"), at=turn_2)

            # account_links, daily calendar/festival/birthday, and today_outfit are all hoisted into stable_instruction!
            self.assertIn("【已关联私聊账号的新对话】", p1.stable_instruction)
            self.assertIn("【当日日历与纪念日】", p1.stable_instruction)
            self.assertIn("【当日穿搭计划】", p1.stable_instruction)
            self.assertIn("浅米色针织开衫", p1.stable_instruction)
            self.assertNotIn("【已关联私聊账号的新对话】", p1.context_instruction)

            # Dynamic perception retains ONLY volatile per-turn time fields (timezone/local_time/period), NOT hoisted blocks.
            perc1 = json.loads(p1.perception_context)
            perc2 = json.loads(p2.perception_context)
            self.assertEqual(perc1["local_calendar_context"]["local_time"], "09:10")
            self.assertEqual(perc2["local_calendar_context"]["local_time"], "13:45")
            self.assertEqual(perc1["local_calendar_context"]["timezone"], "Asia/Shanghai")
            self.assertNotIn("today_outfit", perc1)
            self.assertNotIn("personal_date_context", perc1)
            self.assertNotIn("almanac", perc1["local_calendar_context"])

            # system_prompt SHA-256 is 100% identical across turns on the same day!
            sha1 = hashlib.sha256(p1.stable_instruction.encode("utf-8")).hexdigest()
            sha2 = hashlib.sha256(p2.stable_instruction.encode("utf-8")).hexdigest()
            self.assertEqual(sha1, sha2)
            self.assertEqual(p1.outfit_revision, p2.outfit_revision)
            self.assertTrue(p1.outfit_revision)

            # Verify KVPrefixDriftGuard reports stable across turn_1 -> turn_2 and clean rollover_revision on outfit bump!
            kv_guard = KVPrefixDriftGuard()

            def _ev(prompt_obj):
                return NS(
                    unified_msg_origin="qq:FriendMessage:u1",
                    get_extra=lambda key, default=None: (
                        {
                            "prepared": {
                                "target_id": "priv-1",
                                "channel": "private",
                                "context": ctx,
                                "instruction": "基础人格",
                                "outfit_revision": prompt_obj.outfit_revision,
                            }
                        }
                        if key == CORE_REPLY_CONTEXT_EXTRA
                        else default
                    ),
                )

            obs1 = observe_core_request_kv_prefix_drift(
                kv_guard, _ev(p1), NS(system_prompt=p1.stable_instruction, func_tool=None), now=turn_1
            )
            obs2 = observe_core_request_kv_prefix_drift(
                kv_guard, _ev(p2), NS(system_prompt=p2.stable_instruction, func_tool=None), now=turn_2
            )
            self.assertEqual(obs1.status, "baseline")
            self.assertEqual(obs2.status, "stable")

            # Bump outfit_revision mid-day -> takes effect IMMEDIATELY in Layer-2 stable_instruction!
            outfit_box["value"] = {
                "local_date": "2026-10-16",
                "prompt": "深灰风衣配格纹围巾，黑色短靴",
                "outfit_revision": 2,
            }
            p3 = build_core_reply_prompt(app, ctx, NS(text="换外套了吗", event_id="t3"), at=turn_3)
            p4 = build_core_reply_prompt(app, ctx, NS(text="出门啦", event_id="t4"), at=turn_4)

            self.assertIn("深灰风衣配格纹围巾", p3.stable_instruction)
            self.assertNotIn("浅米色针织开衫", p3.stable_instruction)
            self.assertNotEqual(p3.outfit_revision, p1.outfit_revision)
            self.assertEqual(p3.outfit_revision, p4.outfit_revision)

            sha3 = hashlib.sha256(p3.stable_instruction.encode("utf-8")).hexdigest()
            sha4 = hashlib.sha256(p4.stable_instruction.encode("utf-8")).hexdigest()
            self.assertNotEqual(sha3, sha1)
            self.assertEqual(sha3, sha4)

            obs3 = observe_core_request_kv_prefix_drift(
                kv_guard, _ev(p3), NS(system_prompt=p3.stable_instruction, func_tool=None), now=turn_3
            )
            obs4 = observe_core_request_kv_prefix_drift(
                kv_guard, _ev(p4), NS(system_prompt=p4.stable_instruction, func_tool=None), now=turn_4
            )
            self.assertEqual(obs3.status, "rollover_revision")
            self.assertFalse(obs3.alert_emitted)
            self.assertEqual(obs4.status, "stable")

    def test_biomimetic_recall_ebbinghaus_decay_resonance_latency_and_zero_wordlist(self):
        # 1. Exact Ebbinghaus half-life curves (books ~5d, dreams ~1.8d).
        self.assertAlmostEqual(ebbinghaus_retention(BOOK_HALF_LIFE_DAYS, BOOK_HALF_LIFE_DAYS), 0.5, places=6)
        self.assertAlmostEqual(ebbinghaus_retention(DREAM_HALF_LIFE_DAYS, DREAM_HALF_LIFE_DAYS), 0.5, places=6)
        self.assertGreater(ebbinghaus_retention(1.0, BOOK_HALF_LIFE_DAYS), ebbinghaus_retention(1.0, DREAM_HALF_LIFE_DAYS))
        self.assertEqual(clarity_and_cap_for_retention(0.85), ("vivid", 3))
        self.assertEqual(clarity_and_cap_for_retention(0.45), ("hazy", 2))
        self.assertEqual(clarity_and_cap_for_retention(0.18), ("faint", 1))
        self.assertEqual(clarity_and_cap_for_retention(0.05), ("trace", 1))

        # Serial-position U-curve: lead and tail score above middle.
        self.assertGreater(serial_position_prior(0, 5), serial_position_prior(2, 5))
        self.assertGreater(serial_position_prior(4, 5), serial_position_prior(2, 5))

        # 2. Query resonance + Ebbinghaus cap + vector similarity + repeat decay + Softmax sampling.
        reflection = (
            "第一章讲海边灯塔在暴风雨夜里依然亮着暖黄色的光，让人觉得很安心。"
            "中段写主人公在旧书店角落翻到一本夹着干枯枫叶的泛黄笔记本。"
            "另一段提到她在雨夜火车站听见手风琴声，想起多年前错过的夏夜。"
            "后半段详细描述了天文台屋顶观测猎户座流星雨的漫长等待与骤然划破夜空的银色轨迹。"
            "合上书的时候，最忘不掉的还是结尾那句关于陪伴与时间慢慢流逝的轻柔余韵。"
        )
        fresh = recall_book_impressions(reflection, query_text="昨晚看猎户座流星雨了吗", age_days=0.5)
        self.assertEqual(fresh.clarity, "vivid")
        self.assertLessEqual(len(fresh.fragments), 3)
        self.assertTrue(any("流星雨" in frag for frag in fresh.fragments))

        old = recall_book_impressions(reflection, query_text="昨晚看猎户座流星雨了吗", age_days=12.0)
        self.assertEqual(old.clarity, "faint")
        self.assertEqual(len(old.fragments), 1)
        self.assertIn("流星雨", old.fragments[0])

        # Dense embedding vector cosine similarity steers recall even with zero char overlap.
        vec_res = biomimetic_fuzzy_recall(
            ["片段甲：清晨去市集买了新鲜面包。", "片段乙：午后在阳台听风铃摇晃。", "片段丙：深夜在灯下修好了旧怀表。"],
            query_text="xyz",
            age_days=8.0,
            half_life_days=BOOK_HALF_LIFE_DAYS,
            query_embedding=[0.0, 1.0, 0.0],
            candidate_embeddings=[[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]],
        )
        self.assertEqual(vec_res.fragments[0], "片段乙：午后在阳台听风铃摇晃。")

        # Habituation repeat decay rotates away from just-recalled fragments on repeated empty/casual turns.
        mem = BiomimeticRecallMemory()
        dream_frags = [
            "梦见在一座漂浮在云海上的玻璃图书馆里找一封没寄出的信。",
            "走廊尽头的落地窗外下着银色的雪，脚印踩上去会发出风铃声。",
            "桌上摆着一杯冒热气的柑橘红茶，茶杯边停着一只透明翅膀的蝶。",
            "临醒前听见远远的钟声，抬头发现整片天空都是倒挂的星河。",
        ]
        r1 = recall_dream_fragments(dream_frags, age_days=2.2, recent_counts=mem.snapshot_counts("s1"))
        self.assertEqual(r1.clarity, "hazy")
        self.assertEqual(len(r1.fragments), 2)
        mem.record_recalled("s1", r1.fragments)
        r2 = recall_dream_fragments(dream_frags, age_days=2.2, recent_counts=mem.snapshot_counts("s1"))
        self.assertNotEqual(set(r1.fragments), set(r2.fragments))

        # Seeded Softmax sampling selects bounded 1-3 fragments reproducibly.
        sampled_a = recall_dream_fragments(dream_frags, query_text="星河", age_days=0.2, sample=True, seed=42)
        sampled_b = recall_dream_fragments(dream_frags, query_text="星河", age_days=0.2, sample=True, seed=42)
        self.assertEqual(sampled_a.fragments, sampled_b.fragments)
        self.assertTrue(1 <= len(sampled_a.fragments) <= 3)

        # 3. Latency < 1 ms per call on multi-book + multi-dream workload.
        iterations = 40
        t0 = time.perf_counter()
        for _ in range(iterations):
            recall_book_impressions(reflection, query_text="今晚想去海边看流星雨", age_days=2.5)
            recall_dream_fragments(dream_frags, query_text="刚才好像听见风铃声", age_days=1.2)
        avg_ms = ((time.perf_counter() - t0) * 1000.0) / iterations
        self.assertLess(avg_ms, 1.0, f"Biomimetic recall exceeded 1ms budget: {avg_ms:.3f}ms")

        # 4. Zero-wordlist & zero-LLM AST hygiene verification on core_reply_biomimetic_recall.py.
        mod_path = Path(__file__).resolve().parents[1] / "astrbot_host" / "core_reply_biomimetic_recall.py"
        tree = ast.parse(mod_path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertFalse(alias.name.startswith("astrbot"), f"Forbidden astrbot import: {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                mod_name = node.module or ""
                self.assertFalse(mod_name.startswith("astrbot"), f"Forbidden astrbot import: {mod_name}")
            elif isinstance(node, (ast.List, ast.Tuple, ast.Set)):
                # No hardcoded natural-language wordlists (containers of multi-char CJK words or regex wordlists).
                cjk_strings = [
                    elt.value
                    for elt in node.elts
                    if isinstance(elt, ast.Constant)
                    and isinstance(elt.value, str)
                    and sum("\u4e00" <= ch <= "\u9fff" for ch in elt.value) >= 2
                ]
                self.assertEqual(cjk_strings, [], f"Hardcoded CJK wordlist detected: {cjk_strings}")

    def test_private_chat_tail_size_reduced_by_at_least_35_percent(self):
        # Construct realistic heavy private-chat inputs across all 4 #1242/#1272 axes.
        long_reflection = (
            "这本书开篇用极细腻的笔触描绘了秋末山谷小镇的晨雾与石板路，每一段对话都带着克制又温暖的分寸感。"
            "中段写主角在旧天文馆独自修复星象投影仪的过程，反复拧紧黄铜齿轮时回想起少年时代的未竟约定。"
            "作者对声音和光影的描写非常克制，雨滴敲打玻璃窗的节奏像是一首慢拍钢琴曲，让人不知不觉静下心来。"
            "看到后半段关于离别与重逢的章节时，印象最深的是他们并没有说太多大道理，只是在车站长椅上安静分了一块热烤红薯。"
            "读完之后心里留着一层柔和的余韵，觉得真正长久的陪伴本来就藏在这些看似微不足道的小习惯里。"
        )
        long_dream = (
            "昨晚梦见自己走在一座沿着海崖修建的白色长廊里，海风吹过栏杆发出像大提琴一样的低沉共鸣。"
            "长廊转角有一家只在涨潮时营业的小书店，书架上的每本书封面都没有字，翻开却能听见远方火车驶过隧道的声音。"
            "老板递给我一枚温热的贝壳书签，说只要在日落前回到港口就能赶上最后一班渡轮。"
            "快醒来的时候天空突然变成淡紫和橘金交错的晚霞，海面像镜子一样倒映出整片星空。"
        )
        life_items = [
            ContextContribution(
                f"book-{idx}",
                "role.life",
                "role_life_activity",
                ContributionState.READY,
                json.dumps({
                    "basis": "recorded_role_activity",
                    "kind": "reading",
                    "state": "completed",
                    "description": f"《秋日星象笔记·卷{idx}》",
                    "started_at": "2026-10-14T10:00:00+00:00",
                    "updated_at": "2026-10-15T10:00:00+00:00",
                    "reading": {
                        "basis": "completed_reading_receipt",
                        "source_key": "src-" + ("f" * 40),
                        "start_offset": 0,
                        "end_offset": 12000,
                        "text_length": 12000,
                        "covers_source": True,
                        "completed_at": "2026-10-15T10:00:00+00:00",
                        "reflection": long_reflection,
                        "reflection_basis": "subjective_reading_response",
                        "book_completed": True,
                    },
                }, ensure_ascii=False),
            )
            for idx in range(1, 5)
        ] + [
            ContextContribution(
                f"dream-{idx}",
                "role.life",
                "role_life_dream",
                ContributionState.READY,
                json.dumps({
                    "basis": "subjective_dream",
                    "kind": "dream",
                    "local_date": f"2026-10-{16 - idx:02d}",
                    "timezone": "Asia/Shanghai",
                    "updated_at": f"2026-10-{16 - idx:02d}T07:30:00+08:00",
                    "origin": "sleep_wake",
                    "form": "narrative",
                    "content_form": "body",
                    "body": long_dream,
                    "afterglow": "醒来后海风和晚霞的余韵还在心里慢慢散开。",
                }, ensure_ascii=False),
            )
            for idx in range(1, 3)
        ]

        role_state_raw = {
            "observed_at": AT.isoformat(),
            "simulation": {
                "state": "saved",
                "basis": "role_simulation",
                "revision": 19,
                "values": {"mood": "温和放松", "energy": 80},
                "sleep_execution": {
                    "basis": "execution_receipt",
                    "state": "awake",
                    "kind": "night",
                    "timezone": "Asia/Shanghai",
                    "request_id": "daily-sleep-" + ("9" * 48),
                    "started_at": "2026-10-15T23:30:00+08:00",
                    "planned_wake_at": "2026-10-16T07:30:00+08:00",
                    "ended_at": "2026-10-16T07:20:00+08:00",
                    "slept_minutes": 470,
                    "target_minutes": 480,
                    "interruptions": 0,
                    "early_interruptions": 0,
                    "oversleep_minutes": 0,
                    "sleep_quality_range": [80, 94],
                    "workload_score": 32,
                    "sleep_debt_minutes": 10,
                    "homeostatic_pressure": 0.18,
                    "circadian_drive": 0.85,
                },
                "cycle_timeline": {
                    "basis": "role_simulation",
                    "applicability": "applicable",
                    "decision_origin": "model",
                    "initialization": "natural",
                    "mode": "six_phase",
                    "timezone": "Asia/Shanghai",
                    "anchor_date": "2026-10-01",
                    "cycle_start_date": "2026-10-01",
                    "cycle_number": 3,
                    "cycle_day": 16,
                    "cycle_days": 28,
                    "phase": "luteal",
                    "phase_day": 2,
                    "phase_days": 9,
                    "phase_start_date": "2026-10-15",
                    "next_phase": "pms",
                    "next_phase_date": "2026-10-24",
                    "variation_enabled": True,
                    "phase_plan": [{"phase": p, "days": 5} for p in ("menstrual", "follicular", "pre_ovulation", "ovulation", "luteal", "pms")],
                },
            },
            "activities": {
                "items": [
                    {
                        "id": f"role-act-{i}-" + ("c" * 64),
                        "revision": i,
                        "state": "completed",
                        "kind": "reading",
                        "description": f"已完成的历史活动记录第{i}条",
                        "sources": [{"source_id": f"s-{i}", "owner": "role.life", "version": {"revision": 1}}],
                    }
                    for i in range(8)
                ],
                "partial": False,
            },
        }
        role_state_mat = ContextContribution("rs-1", "role.state", "role_state", ContributionState.READY, json.dumps(role_state_raw, ensure_ascii=False))
        legacy_item = {"id": "leg-99", "text": "旧版迁入历史对话与偏好记录摘要：" + ("喜欢安静的图书馆和手冲咖啡，" * 25)}
        account_link_text = "\n\n【已关联私聊账号的新对话】\n" + json.dumps([
            {"speaker": "user", "text": "另一端刚说过周末想去看展和吃甜品" * 8, "at": "2026-10-16T08:00:00+08:00"}
        ], ensure_ascii=False)
        outfit_doc = {
            "local_date": "2026-10-16",
            "prompt": "米白色针织开衫内搭浅杏色长裙，细银项链与棕色乐福鞋，适合微凉晴天的温柔日常穿搭",
            "outfit_revision": 1,
        }

        # Baseline tail bytes BEFORE #1242/#1272 optimizations (raw life + raw role_state + legacy + account_links + outfit).
        baseline_tail_chars = (
            sum(len(m.payload) for m in life_items)
            + len(role_state_mat.payload)
            + len(json.dumps(legacy_item, ensure_ascii=False))
            + len(account_link_text)
            + len(json.dumps(outfit_doc, ensure_ascii=False))
        )

        settings = {
            **_stub_settings(),
            "calendar_enabled": True,
            "holiday_enabled": True,
            "holiday_country": "CN",
            "lunar_enabled": True,
            "automatic_solar_terms_enabled": True,
            "almanac_enabled": True,
        }
        app = NS(
            runtime=None,
            calendar_planning=NS(today_outfit=lambda _ctx, _at: dict(outfit_doc)),
            memory=NS(
                query=NS(legacy=NS(query=lambda *_a, **_kw: Outcome.success({"items": [legacy_item]}), verify=lambda *_a: None)),
                writer=NS(access=NS(policy_for=lambda _ctx: NS(automatic_context=True, context_items=3, query_items=3, context_chars=4000))),
            ),
            messages=_stub_messages(
                memory_context=NS(delegated=lambda _ctx=None: True, capture=lambda *_a, **_kw: None, contributions=lambda *_a, **_kw: ()),
                life_context=NS(capture=lambda *_a, **_kw: {}, contributions=lambda *_a, **_kw: tuple(life_items)),
                role_state_context=NS(
                    capture=lambda *_a, **_kw: {},
                    contributions=lambda *_a, **_kw: (role_state_mat,),
                    base_instruction=lambda *_a: "",
                    instruction=lambda *_a, **_kw: "",
                ),
            ),
            perception_settings=NS(capture=lambda *_a: {"settings": settings}),
            router=NS(profiles={}),
        )
        ctx = _private_context()
        with patch("companion_v2.relationships.account_link_context.linked_context", return_value=account_link_text):
            prompt = build_core_reply_prompt(app, ctx, NS(text="今晚看星空吗", event_id="tail-bench-1"), at=AT)

        # Measure dynamic Zone C tail payload chars (context_blocks JSON + perception_context).
        slim_tail_chars = (
            sum(len(json.dumps(block.get("materials", []), ensure_ascii=False)) for block in prompt.context_blocks)
            + len(prompt.perception_context)
        )
        reduction = 1.0 - (slim_tail_chars / baseline_tail_chars)
        self.assertGreaterEqual(
            reduction,
            0.35,
            f"Expected >=35% private-chat tail reduction, got {reduction:.2%} ({baseline_tail_chars} -> {slim_tail_chars})",
        )
        self.assertNotIn("legacy_memory", prompt.sections)
        self.assertIn("【当日穿搭计划】", prompt.stable_instruction)
        self.assertIn("【已关联私聊账号的新对话】", prompt.stable_instruction)
        self.assertIn("recall_clarity", prompt.context_instruction)


if __name__ == "__main__":
    unittest.main()
