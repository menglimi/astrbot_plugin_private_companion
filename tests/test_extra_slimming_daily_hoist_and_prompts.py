"""Regression tests for extra-tail slimming, concurrent prefetch, daily-pinned slow-block hoisting,
compaction reverse-import removal, expression-review circuit breaker, judge slimming, and prompt tri-state.
"""

from __future__ import annotations

import ast
import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock

from astrbot_host.core_reply_context import build_core_reply_prompt, build_core_reply_prompt_async
from astrbot_host.core_reply_extra_slimmer import (
    DailyPinnedHoistCache,
    STRIPPED_METADATA_SHELL_KEYS,
    slim_group_participation_payload,
    slim_private_role_state,
    slim_proactive_inspirations_material,
    slim_sent_messages_after_last_user,
    split_person_card_static_and_dynamic,
    strip_metadata_shells,
    window_role_state_schedule,
)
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

    def test_private_role_state_slims_only_identical_activity_aliases(self):
        lease = {"activity": "在书房读书", "remaining_minutes": 15}
        payload = {"simulation": {"life_lease": lease, "active_episode": dict(lease)}}
        self.assertEqual(slim_private_role_state(payload, now=AT), {"simulation": {"life_lease": lease}})
        self.assertIn("active_episode", payload["simulation"])
        payload["simulation"]["active_episode"]["remaining_minutes"] = 10
        self.assertEqual(slim_private_role_state(payload, now=AT), payload)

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


if __name__ == "__main__":
    unittest.main()
