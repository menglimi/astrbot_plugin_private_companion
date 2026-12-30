"""Regression tests for StateMaintenance retries, begin_dialogs isolation,
outbound control-token sanitization, bilingual voice-track separation,
and proactive.ability WindowGrants authorization.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock

from astrbot.core.message.components import Plain
from astrbot.core.message.message_event_result import MessageChain

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_outbound import prepare_core_reply_outbound_message
from astrbot_host.core_reply_segmentation import (
    _apply_non_streaming_bilingual_guard,
    send_managed_core_stream,
)
from astrbot_host.core_reply_wire_projection import (
    project_wire_messages,
)
from astrbot_host.core_reply_tool_guard import mark_managed_turn
from astrbot_host.extension_access import WINDOW_CAPABILITIES, WindowGrants
from astrbot_host.extension_bus import EXTENSION_CAPABILITY_PROACTIVE_ABILITY
from astrbot_host.reactive_prefix_capture import _extract_history_turns
from companion_v2.conversation.begin_dialogs_isolation import (
    strip_synthetic_begin_dialogs,
    tag_synthetic_begin_dialogs,
)
from companion_v2.conversation.bilingual_track_guard import (
    contains_japanese_kana,
    is_untagged_foreign_voice_line,
    separate_untagged_bilingual_segment,
)
from companion_v2.conversation.segmentation import SegmentationPolicy
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.execution.models import Outcome, TaskError
from companion_v2.role_work.state.maintenance import StateMaintenance


NOW = datetime(2026, 12, 29, 14, 50, tzinfo=timezone.utc)


class StateMaintenanceRaceRetryTests(unittest.IsolatedAsyncioTestCase):
    def _build_maintenance(self, submit_outcomes):
        m = object.__new__(StateMaintenance)
        m.closed = False
        m.bindings = {"ctx-1": (None, "persona-inst", None)}
        m.pending = {}
        m._dispatched = set()
        m.committed = set()
        m._input_epochs = {}
        m.runtime = SimpleNamespace(read_one=lambda *a, **k: None)
        m.gateway = SimpleNamespace(
            ledger=SimpleNamespace(background_deferral=lambda *a, **k: None)
        )
        m.tasks = SimpleNamespace(
            now=lambda: NOW,
            submit=MagicMock(side_effect=submit_outcomes),
            read=lambda ctx, key: Outcome.success(SimpleNamespace(state="completed", reason="ok")),
        )
        m.runner = SimpleNamespace(
            run=AsyncMock(return_value=Outcome.success(SimpleNamespace(retry_at=None, failure_code=None)))
        )
        m.foreground_busy = lambda ctx: False
        m.prepare = MagicMock(side_effect=lambda *a, **k: {"at": NOW, "review_appointment": {"revision": 0}})
        m._maybe_skip_by_background_gate = AsyncMock(return_value=None)
        return m

    async def test_retries_once_on_state_material_changed_and_checks_bg_gate_once(self):
        fail_outcome = Outcome.failed("state_material_changed", "physical sleep changed in another window")
        m = self._build_maintenance([fail_outcome, Outcome.success(True)])
        ctx = SimpleNamespace(key="ctx-1", scope=SimpleNamespace())
        res = await m.run(ctx, "persona-inst", "req-1")
        self.assertEqual(res["state"], "completed")
        self.assertEqual(m.prepare.call_count, 2)
        self.assertEqual(m.tasks.submit.call_count, 2)
        # Background gate must run at most once across submit retries
        self.assertEqual(m._maybe_skip_by_background_gate.await_count, 1)

    async def test_defers_gracefully_for_background_and_reraises_for_manual_or_intervention(self):
        fail_outcome = Outcome.failed("state_material_changed", "physical sleep changed in another window")
        m = self._build_maintenance([fail_outcome, fail_outcome])
        ctx = SimpleNamespace(key="ctx-1", scope=SimpleNamespace())
        res = await m.run(ctx, "persona-inst", "req-2")
        self.assertEqual(res["state"], "deferred")
        self.assertEqual(res["reason"], "state_material_changed")
        self.assertIn("retry_at", res)
        self.assertEqual(m.prepare.call_count, 2)

        # Manual or intervention runs must still propagate TaskError instead of hiding as deferred
        m_manual = self._build_maintenance([fail_outcome, fail_outcome])
        with self.assertRaises(TaskError) as err_ctx:
            await m_manual.run(ctx, "persona-inst", "req-3", manual=True)
        self.assertEqual(err_ctx.exception.code, "state_material_changed")

    def test_idle_env_fingerprint_handles_none_sleep_settings_and_missing_key_default_false(self):
        ctx = SimpleNamespace(
            key="ctx-fp",
            scope=SimpleNamespace(key="scope-fp", installation_id="inst-1", bot_id="bot-1"),
            role_binding=SimpleNamespace(role=SimpleNamespace(subject_id="role-1")),
        )
        seen_sleep_enabled: list[bool] = []

        def _make_maint(sleep_cfg):
            m = object.__new__(StateMaintenance)

            def _read_body_clock(_c, *, now=None, sleep_enabled=False):
                seen_sleep_enabled.append(bool(sleep_enabled))
                return {"state": "sleeping" if sleep_enabled else "awake"}

            m.service = SimpleNamespace(
                body_clock=SimpleNamespace(
                    sleep_settings=lambda _c: sleep_cfg,
                    read=_read_body_clock,
                ),
                activity_context=lambda _c: [],
            )
            m.runtime = SimpleNamespace(read_one=lambda *a, **k: None)
            m._idle_timezone = lambda settings, context: "UTC"
            return m

        # sleep_settings() -> None MUST NOT crash with AttributeError and must match prepare()/validate()
        fp_none = _make_maint(None)._idle_env_fingerprint(
            ctx, {}, "tok-1", NOW, calendar=[], activities=[], growth_refs=[], active_life_lease=False
        )
        fp_true = _make_maint({"sleep_enabled": True})._idle_env_fingerprint(
            ctx, {}, "tok-1", NOW, calendar=[], activities=[], growth_refs=[], active_life_lease=False
        )
        fp_empty = _make_maint({})._idle_env_fingerprint(
            ctx, {}, "tok-1", NOW, calendar=[], activities=[], growth_refs=[], active_life_lease=False
        )
        fp_false = _make_maint({"sleep_enabled": False})._idle_env_fingerprint(
            ctx, {}, "tok-1", NOW, calendar=[], activities=[], growth_refs=[], active_life_lease=False
        )
        self.assertEqual(seen_sleep_enabled, [True, True, False, False])
        self.assertEqual(fp_none, fp_true)
        self.assertEqual(fp_empty, fp_false)
        self.assertNotEqual(fp_true, fp_false)


class BeginDialogsIsolationTests(unittest.TestCase):
    def test_tags_strips_and_projects_untagged_leading_begin_dialogs(self):
        examples = (
            ("user", "怎么练好肖邦练习曲？总觉得自己没天赋"),
            ("assistant", "不是才能，是练习量"),
        )
        raw_messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "怎么练好肖邦练习曲？总觉得自己没天赋"},
            {"role": "assistant", "content": "不是才能，是练习量"},
            {"role": "user", "content": "晚饭吃什么"},
        ]
        tagged, count = tag_synthetic_begin_dialogs(raw_messages, start=1, known_examples=examples)
        self.assertEqual(count, 2)
        # Plain dict messages only receive stock-safe _no_save key (never unknown wire keys)
        self.assertTrue(tagged[1].get("_no_save"))
        self.assertNotIn("_is_begin_dialog", tagged[1])
        self.assertNotIn("_synthetic_source", tagged[1])
        self.assertNotIn("_no_save", raw_messages[1])
        self.assertNotIn("_no_save", tagged[3])

        stripped = strip_synthetic_begin_dialogs(raw_messages[1:], known_examples=examples)
        self.assertEqual(stripped, [{"role": "user", "content": "晚饭吃什么"}])

        # reactive_prefix_capture strips synthetic begin_dialogs cleanly
        req_capture = SimpleNamespace(contexts=raw_messages[1:])
        turns = _extract_history_turns(req_capture, begin_dialogs=examples)
        self.assertEqual(turns, (("user", "晚饭吃什么"),))

        # project_wire_messages automatically pulls known_examples from req.begin_dialogs
        ev = SimpleNamespace(_extra={}, unified_msg_origin="qq:FriendMessage:u1")
        ev.get_extra = ev._extra.get
        ev.set_extra = ev._extra.__setitem__
        mark_managed_turn(ev, channel="private", event_ref="ev-bd")
        req_wire = SimpleNamespace(
            persona={
                "begin_dialogs": [
                    "怎么练好肖邦练习曲？总觉得自己没天赋",
                    "不是才能，是练习量",
                ]
            },
            contexts=raw_messages,
        )
        projected, stats = project_wire_messages(raw_messages, event=ev, req=req_wire)
        self.assertGreater(stats.begin_dialogs_boundary_inserted, 0)
        self.assertTrue(projected[1].get("_no_save"))
        self.assertNotIn("_is_begin_dialog", projected[1])
        self.assertIn("[Begin Dialogs End]", projected[3]["content"])


class OutboundFloorAndBilingualGuardTests(unittest.IsolatedAsyncioTestCase):
    def test_outbound_strips_split_marker_before_send(self):
        msg = MessageChain(chain=[Plain("发过去了 \n <<PRIVATE_COMPANION_SPLIT>> \n 戴上耳机听吧")])
        event = SimpleNamespace(
            get_extra=lambda k, d=None: None,
            platform_meta=SimpleNamespace(name="aiocqhttp"),
        )
        prepared = {"channel": "private", "outbound_settings": {}}
        cleaned = prepare_core_reply_outbound_message(event, prepared, msg)
        plain = "".join(p.text for p in cleaned.chain if isinstance(p, Plain))
        self.assertNotIn("PRIVATE_COMPANION_SPLIT", plain)
        self.assertIn("发过去了", plain)
        self.assertIn("戴上耳机听吧", plain)

    def test_kaomoji_with_katakana_is_never_classified_as_foreign_voice_line(self):
        self.assertFalse(is_untagged_foreign_voice_line("(・ω・)ノ"))
        self.assertFalse(is_untagged_foreign_voice_line("¯\\_(ツ)_/¯"))
        self.assertFalse(is_untagged_foreign_voice_line("ヾ(•ω•`)o"))
        self.assertTrue(is_untagged_foreign_voice_line("ふーん、その件ね"))
        self.assertTrue(is_untagged_foreign_voice_line("うん"))
        self.assertFalse(is_untagged_foreign_voice_line("我去吃个の字蛋糕"))
        self.assertFalse(is_untagged_foreign_voice_line("`ふーん、その件ね`"))
        # Chinese sentence quoting Japanese memes MUST stay untouched!
        self.assertFalse(is_untagged_foreign_voice_line("你说的「それな」和「なるほど」很地道"))
        # Same-line mixed Japanese+Chinese sentence rescues only Japanese clause and keeps Chinese visible!
        vis_mix, voice_mix = separate_untagged_bilingual_segment(
            "ふーん、その件ね。嗯，那件事啊。",
            target_lang="ja",
            user_has_target_script=False,
            has_visible_sibling=False,
        )
        self.assertEqual(vis_mix, "嗯，那件事啊。")
        self.assertEqual(voice_mix, "ふーん、その件ね。")

    def test_bilingual_guard_separates_non_streaming_and_checks_voice_activation(self):
        self.assertTrue(contains_japanese_kana("ふーん、その件ね"))
        vis, voice = separate_untagged_bilingual_segment(
            "ふーん、その件ね\n不在啊……路上注意安全",
            target_lang="ja",
            user_has_target_script=False,
            has_visible_sibling=False,
        )
        self.assertEqual(vis, "不在啊……路上注意安全")
        self.assertEqual(voice, "ふーん、その件ね")

        policy = VoiceReplyPolicy(
            generation_mode="model_tag",
            language="ja",
            foreign_text_mode="translation",
        )
        parts = (
            MessageChain(chain=[Plain("ふーん、その件ね")]),
            MessageChain(chain=[Plain("不在啊……路上注意安全")]),
            MessageChain(chain=[Plain("(・ω・)ノ")]),
        )
        ev = SimpleNamespace(message_str="这两天我不在家", get_extra=lambda k, d=None: None)

        # When multimodal voice gate rejected voice for this turn -> MUST NOT strip!
        core_suppressed: dict = {}
        prepared_suppressed = {
            "channel": "private",
            "voice_reply_policy": policy,
            "voice_multimodal_gate": {"allow": False},
        }
        untouched, raw_none = _apply_non_streaming_bilingual_guard(
            parts, core=core_suppressed, prepared=prepared_suppressed, event=ev,
        )
        self.assertEqual(len(untouched), 3)
        self.assertIsNone(raw_none)
        self.assertNotIn("_voice_authored", core_suppressed)

        # When voice is active -> strips pure Japanese bubble 0, preserves kaomoji bubble 2,
        # and populates core["_voice_authored"]["visible"] with the full kept visible prose!
        core_active: dict = {}
        prepared_active = {"channel": "private", "voice_reply_policy": policy}
        cleaned, aligned_raw = _apply_non_streaming_bilingual_guard(
            parts, core=core_active, prepared=prepared_active, event=ev,
        )
        self.assertEqual([p.get_plain_text() for p in cleaned], ["不在啊……路上注意安全", "(・ω・)ノ"])
        self.assertEqual(aligned_raw, ["不在啊……路上注意安全", "(・ω・)ノ"])
        self.assertIn("_voice_authored", core_active)
        self.assertEqual(core_active["_voice_authored"]["visible"], "不在啊……路上注意安全(・ω・)ノ")
        self.assertEqual(len(core_active["_voice_authored"]["spans"]), 1)
        self.assertIn("ふーん、その件ね", str(core_active["_voice_authored"]["spans"][0][1]))

        # Multi-target routed blocks preserve span_slots and span_block_seqs metadata!
        core_mt: dict = {}
        mt_parts_a = (MessageChain(chain=[Plain("おはよう")]), MessageChain(chain=[Plain("早安呀")]))
        mt_parts_b = (MessageChain(chain=[Plain("おやすみ")]), MessageChain(chain=[Plain("晚安啦")]))
        _, raw_a = _apply_non_streaming_bilingual_guard(
            mt_parts_a,
            core=core_mt,
            prepared=prepared_active,
            event=ev,
            route={"valid": True, "slot": "slot_a"},
            block_seq=0,
        )
        _, raw_b = _apply_non_streaming_bilingual_guard(
            mt_parts_b,
            core=core_mt,
            prepared=prepared_active,
            event=ev,
            route={"valid": True, "slot": "slot_b"},
            block_seq=1,
        )
        self.assertEqual(raw_a, ["早安呀"])
        self.assertEqual(raw_b, ["晚安啦"])
        self.assertEqual(core_mt["_voice_authored"].get("span_slots"), ("slot_a", "slot_b"))
        self.assertEqual(core_mt["_voice_authored"].get("span_block_seqs"), (0, 1))

        # Pre-existing _voice_authored (from <pc_tts>) + leaked Japanese line rebuilds visible cleanly
        # without duplicating existing_visible + full_visible!
        core_existing: dict = {
            "_voice_authored": {
                "visible": "先说一句ふーん、その件ね后说一句",
                "spans": ((0, "<pc_tts>まず一言</pc_tts>"),),
                "cursor": 0,
                "used": set(),
                "singing": False,
            }
        }
        mixed_parts = (
            MessageChain(chain=[Plain("先说一句")]),
            MessageChain(chain=[Plain("ふーん、その件ね")]),
            MessageChain(chain=[Plain("后说一句")]),
        )
        cleaned_ex, _ = _apply_non_streaming_bilingual_guard(
            mixed_parts, core=core_existing, prepared=prepared_active, event=ev,
        )
        self.assertEqual([p.get_plain_text() for p in cleaned_ex], ["先说一句", "后说一句"])
        self.assertEqual(core_existing["_voice_authored"]["visible"], "先说一句后说一句")
        self.assertEqual(len(core_existing["_voice_authored"]["spans"]), 2)
        for sp_off, _ in core_existing["_voice_authored"]["spans"]:
            self.assertLessEqual(sp_off, len(core_existing["_voice_authored"]["visible"]))

        # Multi-target mixed blocks (Block 0 normal <pc_tts>, Block 1 untagged JA)
        # MUST NOT overwrite Block 0's visible text or poison its span_slots; BOTH blocks speak!
        from astrbot_host.core_reply_voice import _captured_speech

        for reverse_order in (False, True):
            if not reverse_order:
                vis_all = "A这边收到啦\nふーん、その件ね。\nB这边也收到啦"
                init_spans = ((0, '<pc_tts lang="ja">こんにちは</pc_tts>'),)
                blocks = [
                    ({"valid": True, "slot": "s1"}, 0, (MessageChain(chain=[Plain("A这边收到啦")]),)),
                    ({"valid": True, "slot": "s2"}, 1, (MessageChain(chain=[Plain("ふーん、その件ね。\nB这边也收到啦")]),)),
                ]
            else:
                vis_all = "ふーん、その件ね。\nA这边收到啦\nB这边也收到啦"
                init_spans = ((vis_all.index("B这边也收到啦"), '<pc_tts lang="ja">こんにちは</pc_tts>'),)
                blocks = [
                    ({"valid": True, "slot": "s1"}, 0, (MessageChain(chain=[Plain("ふーん、その件ね。\nA这边收到啦")]),)),
                    ({"valid": True, "slot": "s2"}, 1, (MessageChain(chain=[Plain("B这边也收到啦")]),)),
                ]
            core_mix_mt: dict = {
                "_voice_authored": {
                    "visible": vis_all,
                    "spans": init_spans,
                    "cursor": 0,
                    "used": set(),
                    "singing": False,
                }
            }
            for rt_obj, b_seq, b_parts in blocks:
                _apply_non_streaming_bilingual_guard(
                    b_parts, core=core_mix_mt, prepared=prepared_active, event=ev, route=rt_obj, block_seq=b_seq,
                )
            core_mix_mt["_multitarget_active_route"] = {"valid": True, "slot": "s1"}
            sp_a = _captured_speech(core_mix_mt, "A这边收到啦")
            core_mix_mt["_multitarget_active_route"] = {"valid": True, "slot": "s2"}
            sp_b = _captured_speech(core_mix_mt, "B这边也收到啦")
            if not reverse_order:
                self.assertIn("こんにちは", sp_a)
                self.assertIn("ふーん、その件ね。", sp_b)
            else:
                self.assertIn("ふーん、その件ね。", sp_a)
                self.assertIn("こんにちは", sp_b)

        # Single-target split delimiter <<PRIVATE_COMPANION_SPLIT>>
        # MUST remap bubble-1 <pc_tts> offset accurately without clamping past end!
        raw_split_vis = "あ、そう？\n你好<<PRIVATE_COMPANION_SPLIT>>明天见"
        core_split: dict = {
            "_voice_authored": {
                "visible": raw_split_vis,
                "spans": ((raw_split_vis.index("明天见"), '<pc_tts lang="ja">また明日</pc_tts>'),),
                "cursor": 0,
                "used": set(),
                "singing": False,
            }
        }
        split_parts = (
            MessageChain(chain=[Plain("あ、そう？\n你好")]),
            MessageChain(chain=[Plain("明天见")]),
        )
        cleaned_sp, _ = _apply_non_streaming_bilingual_guard(
            split_parts, core=core_split, prepared=prepared_active, event=ev,
        )
        self.assertEqual([p.get_plain_text() for p in cleaned_sp], ["你好", "明天见"])
        self.assertIn("あ、そう？", _captured_speech(core_split, "你好"))
        self.assertIn("また明日", _captured_speech(core_split, "明天见"))

    async def test_streaming_holds_leading_japanese_bubble_and_rescues_once_chinese_arrives(self):
        policy = VoiceReplyPolicy(
            generation_mode="model_tag",
            language="ja",
            foreign_text_mode="translation",
            segment_mode="each",
        )
        sent_texts: list[str] = []

        async def _fake_send(msg, *args, **kwargs):
            txt = "".join(p.text for p in getattr(msg, "chain", ()) if isinstance(p, Plain))
            if txt.strip():
                sent_texts.append(txt)
            core["send_attempts"] = core.get("send_attempts", 0) + 1
            core["send_returns"] = core.get("send_returns", 0) + 1
            return True

        seg_policy = SegmentationPolicy(enabled=True, min_segment_chars=4, max_segments=5)
        core: dict = {
            "prepared": {
                "channel": "private",
                "text": "早安",
                "voice_reply_policy": policy,
            },
            "send_attempts": 0,
            "send_returns": 0,
            "delivery_guard_active": True,
            "_reply_segmentation": {
                "policy": seg_policy,
                "send": _fake_send,
                "stopped": False,
                "sent": 0,
                "settings": {"part_gap_mode": "fixed", "part_gap_ms": 0},
            },
        }
        extras = {CORE_REPLY_CONTEXT_EXTRA: core}
        ev = SimpleNamespace(
            message_str="早安",
            unified_msg_origin="qq:FriendMessage:u-stream",
            get_extra=lambda k, d=None: extras.get(k, d),
            set_extra=lambda k, v: extras.__setitem__(k, v),
        )

        async def _gen():
            yield MessageChain(chain=[Plain("おはよう、よく眠れた？")])
            yield MessageChain(chain=[Plain("早安呀，昨晚睡得好不好？")])

        await send_managed_core_stream(ev, _gen())
        # Leading raw Japanese bubble MUST NOT leak onto visible screen; rescued into voice track!
        self.assertEqual(sent_texts, ["早安呀，昨晚睡得好不好？"])
        authored = core.get("_voice_authored")
        self.assertIsInstance(authored, dict)
        self.assertTrue(any("おはよう" in str(sp[1]) for sp in authored.get("spans") or ()))

        # If a stream emits ONLY Japanese and zero Chinese, fallback emits it on finish so user gets text.
        sent_texts.clear()
        core["_voice_authored"] = None
        core["_reply_segmentation"]["sent"] = 0
        core["_reply_segmentation"]["stopped"] = False

        async def _ja_only_gen():
            yield MessageChain(chain=[Plain("おはよう、よく眠れた？")])

        await send_managed_core_stream(ev, _ja_only_gen())
        self.assertEqual(sent_texts, ["おはよう、よく眠れた？"])


class ProactiveAbilityWindowGrantTests(unittest.IsolatedAsyncioTestCase):
    async def test_proactive_ability_window_grants_enforces_user_isolation_and_require_account(self):
        self.assertIn(EXTENSION_CAPABILITY_PROACTIVE_ABILITY, WINDOW_CAPABILITIES)
        from tests.test_cep_window_permissions import _make_api, _make_private_context, PrivateTarget, NS
        from companion_v2.storage.runtime import StorageRuntime
        from companion_v2.execution.models import TaskContext

        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        runtime = StorageRuntime.open(data_root=Path(folder.name), installation_id="inst-sec")
        self.addCleanup(runtime.close)
        solo_ctx = _make_private_context("solo-user", account_id="bot-acct-999", key_suffix="solo")
        solo_ctx = TaskContext(solo_ctx.actor, solo_ctx.role_binding, solo_ctx.audience)
        bot_id = solo_ctx.scope.bot_id
        role_id = solo_ctx.role_binding.role.subject_id
        solo_target = PrivateTarget("solo", solo_ctx.scope.platform, "bot-acct-999", bot_id, "solo-user")
        app = NS(runtime=runtime, tasks=NS(now=lambda: NOW))
        app.private_account_link_active_binding = lambda member: {
            "ok": True,
            "target_id": "solo",
            "scope_key": solo_ctx.scope.key,
            "role_id": role_id,
            "owner_bot_id": "bot-acct-999",
            "role_binding_revision": solo_ctx.role_binding.revision,
            "session_id": f"{solo_ctx.scope.platform}:FriendMessage:{solo_ctx.scope.session_id}",
        }
        controller, host, api = _make_api(
            session=NS(application=app),
            settings=NS(
                primary_targets=(solo_target,),
                all_targets=(solo_target,),
                personas=(NS(role_id=role_id, bot_id=bot_id, persona_id="persona-a"),),
            ),
        )
        controller._control_lock = asyncio.Lock()
        controller.authority = NS(
            target=lambda key: solo_target,
            context=lambda key, _: solo_ctx,
        )
        plugin = object()
        ext_id = "astrbot_plugin_game_companion"
        host.get_registered_star = {ext_id: NS(name=ext_id, activated=True, star_cls=plugin)}.get
        self.addCleanup(api.close_extensions)

        tok = api.register_extension(
            ext_id,
            plugin_id=ext_id,
            plugin=plugin,
            capabilities=(EXTENSION_CAPABILITY_PROACTIVE_ABILITY, "afterglow.record"),
        )
        with self.assertRaises(PermissionError):
            api.register_proactive_ability(
                "game_invite",
                extension_id=ext_id,
                extension_token=tok,
                label="邀约下棋",
                purpose="invitation",
                description="邀请来一局",
                when="空闲",
                is_available=lambda _: True,
                build_material=lambda _: {"summary": "来下一局吧"},
            )

        selection = {"target_id": "solo", "role_id": role_id, "bot_id": bot_id}
        grants = WindowGrants(api)
        dash = grants.dashboard(selection)
        view = next(item for item in dash["extensions"] if item["extension_id"] == ext_id)
        self.assertIn(EXTENSION_CAPABILITY_PROACTIVE_ABILITY, view["requested"])
        grants.update(
            selection,
            extension_id=ext_id,
            capabilities=[EXTENSION_CAPABILITY_PROACTIVE_ABILITY, "afterglow.record"],
            context_key=dash["context_key"],
            edit_token=view["edit_token"],
        )

        ability_tok = api.register_proactive_ability(
            "game_invite",
            extension_id=ext_id,
            extension_token=tok,
            label="邀约下棋",
            purpose="invitation",
            description="邀请来一局",
            when="空闲",
            probability=1.0,
            is_available=lambda _: True,
            build_material=lambda _: {"summary": "来下一局吧"},
        )
        self.assertTrue(ability_tok)

        # Security check 1: empty user_id with require_account=True MUST be rejected!
        ok_empty, reason_empty = api._authorize_proactive_ability(
            ext_id,
            extension_token=tok,
            account_id="",
            role_id=role_id,
            window_ids=(),
            require_account=True,
        )
        self.assertFalse(ok_empty)
        self.assertEqual(reason_empty, "account_id_required")

        # Security check 2: passing the BOT's own account_id MUST NOT match user's grant!
        ok_bot_acct, _ = api._authorize_proactive_ability(
            ext_id,
            extension_token=tok,
            account_id="bot-acct-999",
            role_id=role_id,
            window_ids=(),
            require_account=True,
        )
        self.assertFalse(ok_bot_acct)

        # Security check 3: unrelated user MUST be rejected!
        ok_other, _ = api._authorize_proactive_ability(
            ext_id,
            extension_token=tok,
            account_id="other-user-42",
            role_id=role_id,
            window_ids=(),
            require_account=True,
        )
        self.assertFalse(ok_other)

        # Authorized target user succeeds end-to-end!
        candidates = await api._extension_bus.proactive_abilities.evaluate(
            context_key=solo_ctx.scope.key,
            readonly_ctx={},
            user_id="solo-user",
            role_id=role_id,
            window_ids=(solo_ctx.scope.key,),
            now=1000.0,
        )
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["ability_id"], "game_invite")

        # Revocation re-check for queued proactive.ability signals via _proactive_window
        ver_before = api._proactive_window(ext_id, solo_ctx.key, "proactive.ability:")
        self.assertTrue(ver_before and ver_before.startswith("proactive.ability:"))
        self.assertEqual(api._proactive_window(ext_id, solo_ctx.key, ver_before), ver_before)
        # Revoke proactive.ability -> queued version MUST immediately fail authorization!
        dash2 = grants.dashboard(selection)
        view2 = next(item for item in dash2["extensions"] if item["extension_id"] == ext_id)
        grants.update(
            selection,
            extension_id=ext_id,
            capabilities=["afterglow.record"],
            context_key=dash2["context_key"],
            edit_token=view2["edit_token"],
        )
        self.assertIsNone(api._proactive_window(ext_id, solo_ctx.key, ver_before))

    def test_cep_authorization_js_exposes_proactive_ability_label(self):
        js_path = Path(__file__).resolve().parents[1] / "pages" / "陪伴小屋" / "cep-authorization.js"
        text = js_path.read_text(encoding="utf-8")
        self.assertIn("'proactive.ability'", text)
        self.assertIn("注册主动互动能力", text)

    async def test_proactive_ability_finalizer_drops_revoked_grants_and_offloads_off_event_loop(self):
        import threading
        from astrbot_host.multi_session import _finalize_proactive_ability_signals

        main_tid = threading.get_ident()
        seen_calls: list[tuple[int, str, str, str]] = []

        def _win_check(plugin_id: str, win_key: str, version: str = ""):
            seen_calls.append((threading.get_ident(), plugin_id, win_key, version))
            if plugin_id == "revoked_ext":
                return None
            if plugin_id == "legacy_ext":
                return ""
            return "proactive.ability:v7"

        raw = [
            {"extension_id": "revoked_ext", "source_plugin": "revoked_ext:ab1", "summary": "drop me"},
            {"extension_id": "active_ext", "source_plugin": "active_ext:ab2", "summary": "keep me"},
            {"extension_id": "legacy_ext", "source_plugin": "", "summary": "legacy"},
        ]
        out = await _finalize_proactive_ability_signals(
            raw,
            win_check=_win_check,
            win_key="ctx:w1",
            account_id="user_a",
            role_id="role_1",
            scope_key="scope_1",
        )
        # Fail-closed: BOTH None (revoked) AND "" (legacy/empty) are dropped!
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["source_plugin"], "active_ext")
        self.assertEqual(out[0]["_authorization_version"], "proactive.ability:v7")
        # Every win_check call must have run off the asyncio main thread via asyncio.to_thread
        # and forwarded bound account/role/scope context in the probe version!
        self.assertEqual(len(seen_calls), 3)
        self.assertTrue(all(tid != main_tid for tid, *_ in seen_calls))
        self.assertTrue(all('["user_a","role_1","scope_1"]' in ver for *_, ver in seen_calls))
        # Fail-closed when win_check is missing or win_key is empty
        self.assertEqual(await _finalize_proactive_ability_signals(raw, win_check=None, win_key="ctx:w1"), [])
        self.assertEqual(await _finalize_proactive_ability_signals(raw, win_check=_win_check, win_key=""), [])

    def test_short_japanese_clause_plus_long_chinese_is_rescued_without_corrupting_inline_code(self):
        mixed = "ふーん、ね。今天天气真好啊，我们一起去公园散步顺便买点喝的吧！"
        vis, voice = separate_untagged_bilingual_segment(mixed, target_lang="ja")
        self.assertEqual(voice, "ふーん、ね。")
        self.assertEqual(vis, "今天天气真好啊，我们一起去公园散步顺便买点喝的吧！")

        code_line = "调用 `あいさつ()` 就能打招呼啦"
        vis_code, voice_code = separate_untagged_bilingual_segment(code_line, target_lang="ja")
        self.assertEqual(voice_code, "")
        self.assertEqual(vis_code, code_line)

        # Quoted Japanese phrases with internal exclamation/question/period MUST stay intact!
        for quoted in (
            "我觉得「なるほど！」挺好用的。",
            "「それな！」确实很地道。",
            "嗯，我觉得「おはよう！」听起来很元气。",
        ):
            v_q, r_q = separate_untagged_bilingual_segment(quoted, target_lang="ja")
            self.assertEqual(v_q, quoted)
            self.assertEqual(r_q, "")

        # Mixed untagged JA opener + Chinese sentence quoting punctuated JA phrase
        combo = "ふーん、ね。我觉得「なるほど！」挺好用的。"
        v_c, r_c = separate_untagged_bilingual_segment(combo, target_lang="ja")
        self.assertEqual(r_c, "ふーん、ね。")
        self.assertEqual(v_c, "我觉得「なるほど！」挺好用的。")

        # URL containing Japanese query parameters & punctuation MUST NEVER be split or corrupted!
        url_line = "看看这个链接 https://example.com/search?q=ありがとう！ 挺有用的"
        v_url, r_url = separate_untagged_bilingual_segment(url_line, target_lang="ja")
        self.assertEqual(v_url, url_line)
        self.assertEqual(r_url, "")

        # Parenthesized Japanese quote inside Chinese sentence stays intact in visible text!
        for paren_line in (
            "你刚才说的（なるほど！）太逗了",
            "你刚才说的(すごい！)确实厉害",
        ):
            v_p, r_p = separate_untagged_bilingual_segment(paren_line, target_lang="ja")
            self.assertEqual(v_p, paren_line)
            self.assertEqual(r_p, "")

        # Mixed untagged JA opener + Chinese prose with inline backtick code MUST keep Chinese + code!
        inline_mix = "ふーん、その件ね。这个 `foo` 函数很好用。"
        v_ic, r_ic = separate_untagged_bilingual_segment(
            inline_mix, target_lang="ja", user_has_target_script=False, has_visible_sibling=True,
        )
        self.assertEqual(v_ic, "这个 `foo` 函数很好用。")
        self.assertEqual(r_ic, "ふーん、その件ね。")

    async def test_proactive_ability_evaluate_offloads_auth_and_aligns_host_grant_window_check(self):
        import threading
        from astrbot_host.extension_bus import ProactiveAbilityRegistry

        main_tid = threading.get_ident()
        auth_tids: list[int] = []

        def _auth_fn(*args, **kwargs):
            auth_tids.append(threading.get_ident())
            return True, ""

        reg = ProactiveAbilityRegistry(authorize_fn=_auth_fn)
        reg.register(
            "ab_thread",
            plugin="ext_thread",
            extension_id="ext_thread",
            extension_token="tok-1",
            label="测试",
            purpose="invitation",
            description="desc",
            when="空闲",
            probability=1.0,
            is_available=lambda _ro: True,
            build_material=lambda _ro: {"summary": "来聊天"},
        )
        out = await reg.evaluate({}, context_key="w1", user_id="u1", role_id="r1", now=2000.0)
        self.assertEqual(len(out), 1)
        self.assertEqual(len(auth_tids), 1)
        self.assertNotEqual(auth_tids[0], main_tid)

        # Fail-closed symmetry check using real ExtensionRegistry.authorize_target:
        # 4a) unregistered ext -> None (never ""),
        # 4b) non-plugin CEP v2 ext with host grant -> stamped version,
        # 4c) multi-account host grant revoking user_A while keeping user_B denies ONLY user_A,
        # 4d) authorized_windows=(scope_key,) matches scope_key cleanly!
        import json
        from types import SimpleNamespace as NS
        from astrbot_host.extension_bus import ExtensionRegistry
        from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI

        auth_token = object()
        ext_reg = ExtensionRegistry(grant_authority=auth_token)
        # Non-plugin extension with proactive.ability capability
        ext_reg.register(
            "ext_non_plugin",
            capabilities=(EXTENSION_CAPABILITY_PROACTIVE_ABILITY,),
            plugin=None,
        )
        # Plugin extension with host grant (no WindowGrants)
        ext_reg.register(
            "ext_hg",
            capabilities=(EXTENSION_CAPABILITY_PROACTIVE_ABILITY,),
            plugin=object(),
        )
        ext_reg.grant_accounts(
            "ext_non_plugin",
            ("user_a", "user_b"),
            authorized_windows=("scope_a",),
            grant_authority=auth_token,
        )
        ext_reg.grant_accounts(
            "ext_hg",
            ("user_a", "user_b"),
            authorized_windows=("scope_a",),
            grant_authority=auth_token,
        )

        fake_reg = object.__new__(UnifiedCompanionExtensionAPI)
        fake_reg.controller = NS(runtime=None)
        fake_reg._extension_bus = NS(extensions=ext_reg)

        def _probe(acct: str, role: str = "r1", scope: str = "scope_a") -> str:
            return "proactive.ability:host_ctx:" + json.dumps([acct, role, scope], separators=(",", ":"))

        # 4a: Unregistered/unloaded extension MUST return None (never "")!
        self.assertIsNone(fake_reg._proactive_window("missing_ext", "ctx-w1", _probe("user_a")))

        # 4b: Non-plugin extension returns canonical host_grant version bound to account/role/scope
        ver_np_a = fake_reg._proactive_window("ext_non_plugin", "ctx-w1", _probe("user_a"))
        self.assertIsNotNone(ver_np_a)
        self.assertTrue(ver_np_a.startswith("proactive.ability:host_grant:"))
        self.assertEqual(fake_reg._proactive_window("ext_non_plugin", "ctx-w1", ver_np_a), ver_np_a)
        # Wrong scope_key outside authorized_windows=("scope_a",) is denied!
        self.assertIsNone(fake_reg._proactive_window("ext_non_plugin", "ctx-w1", _probe("user_a", scope="scope_other")))

        # Plugin extension via host grant: revoked WindowGrants version NEVER falls back to host_grant
        ver_hg_a = fake_reg._proactive_window("ext_hg", "ctx-w1", _probe("user_a"))
        ver_hg_b = fake_reg._proactive_window("ext_hg", "ctx-w1", _probe("user_b"))
        self.assertIsNotNone(ver_hg_a)
        self.assertIsNotNone(ver_hg_b)
        self.assertIsNone(fake_reg._proactive_window("ext_hg", "ctx-w1", "proactive.ability:revoked-wg-v1"))

        # 4c: Multi-account revocation — revoke user_a while keeping user_b
        ext_reg.revoke_accounts(
            "ext_hg",
            authorized_accounts=("user_a",),
            grant_authority=auth_token,
        )
        self.assertIsNone(fake_reg._proactive_window("ext_hg", "ctx-w1", ver_hg_a))
        self.assertEqual(fake_reg._proactive_window("ext_hg", "ctx-w1", ver_hg_b), ver_hg_b)
        # Full revocation invalidates user_b as well
        ext_reg.revoke_accounts("ext_hg", grant_authority=auth_token)
        self.assertIsNone(fake_reg._proactive_window("ext_hg", "ctx-w1", ver_hg_b))

    async def test_streaming_bilingual_final_fallback_preserves_multitarget_routes(self):
        from astrbot_host.core_reply_followup_guard import GROUP_MULTITARGET_EXTRA

        sent_records: list[tuple[dict | None, str]] = []
        extras: dict = {}
        alice_route = {"valid": True, "slot": "1", "sender_id": "111", "quote_msg_id": "9001", "display_name": "Alice"}
        bob_route = {"valid": True, "slot": "2", "sender_id": "222", "quote_msg_id": "9002", "display_name": "Bob"}
        seg_policy = SegmentationPolicy(enabled=True, threshold=1, min_segment_chars=1, max_segments=5)
        policy = VoiceReplyPolicy(
            generation_mode="model_tag",
            language="ja",
            foreign_text_mode="translation",
            segment_mode="each",
        )
        prepared = {
            "channel": "group",
            "event_id": "9001",
            "text": "你好",
            "voice_reply_policy": policy,
            "outbound_settings": {},
        }

        async def _fake_send(chain, *a, **kw):
            txt = "".join(getattr(p, "text", "") for p in getattr(chain, "chain", ()))
            route_now = core_state.get("_multitarget_active_route")
            sent_records.append((dict(route_now) if isinstance(route_now, dict) else None, txt))
            core_state["send_attempts"] = core_state.get("send_attempts", 0) + 1
            core_state["send_returns"] = core_state.get("send_returns", 0) + 1
            return {"message_id": f"m-{len(sent_records)}"}

        core_state: dict = {
            "prepared": prepared,
            "send_attempts": 0,
            "send_returns": 0,
            "delivery_guard_active": True,
            "_reply_segmentation": {
                "policy": seg_policy,
                "send": _fake_send,
                "stopped": False,
                "sent": 0,
                "settings": {"part_gap_mode": "fixed", "part_gap_ms": 0},
            },
        }
        extras[CORE_REPLY_CONTEXT_EXTRA] = core_state
        extras[GROUP_MULTITARGET_EXTRA] = {
            "slots": [alice_route, bob_route],
            "slot_map": {"1": alice_route, "2": bob_route},
        }
        ev = SimpleNamespace(
            message_str="你好",
            unified_msg_origin="qq:GroupMessage:g-bi-mt",
            get_extra=lambda k, d=None: extras.get(k, d),
            set_extra=lambda k, v: extras.__setitem__(k, v),
        )

        async def _stream():
            yield MessageChain(chain=[Plain('<pc_reply slot="1">ふーん、そうだね。</pc_reply>')])
            yield MessageChain(chain=[Plain('<pc_reply slot="2">じゃあね。</pc_reply>')])

        await send_managed_core_stream(ev, _stream())
        self.assertGreaterEqual(len(sent_records), 2)
        alice_hits = [txt for r, txt in sent_records if isinstance(r, dict) and r.get("sender_id") == "111"]
        bob_hits = [txt for r, txt in sent_records if isinstance(r, dict) and r.get("sender_id") == "222"]
        self.assertTrue(any("ふーん" in t for t in alice_hits))
        self.assertTrue(any("じゃあね" in t for t in bob_hits))
        self.assertFalse(any("ふーん" in t for t in bob_hits))

        # Per-slot isolation: Slot 1 pure-Japanese + Slot 2 normal Chinese ->
        # Slot 2 Chinese MUST NOT swallow Slot 1's fallback delivery to Alice!
        sent_records.clear()
        core_state["_voice_authored"] = None
        core_state["send_attempts"] = 0
        core_state["send_returns"] = 0
        core_state["_reply_segmentation"]["sent"] = 0
        core_state["_reply_segmentation"]["stopped"] = False

        async def _stream_mixed_slots():
            yield MessageChain(chain=[Plain('<pc_reply slot="1">ふーん、そうだね。</pc_reply>')])
            yield MessageChain(chain=[Plain('<pc_reply slot="2">好的没问题！</pc_reply>')])

        await send_managed_core_stream(ev, _stream_mixed_slots())
        alice_hits_mix = [txt for r, txt in sent_records if isinstance(r, dict) and r.get("sender_id") == "111"]
        bob_hits_mix = [txt for r, txt in sent_records if isinstance(r, dict) and r.get("sender_id") == "222"]
        self.assertTrue(any("ふーん" in t for t in alice_hits_mix))
        self.assertTrue(any("好的没问题" in t for t in bob_hits_mix))
        self.assertFalse(any("ふーん" in t for t in bob_hits_mix))

    def test_compaction_summary_flag_excluded_from_begin_dialogs_and_dead_helper_removed(self):
        from companion_v2.conversation.begin_dialogs_isolation import is_synthetic_begin_dialog_message
        import astrbot_host.core_reply_wire_projection as wp

        summary_msg = {
            "role": "user",
            "content": "[更早对话压缩摘要]",
            "_no_save": True,
            "_pc_compaction_summary": True,
        }
        self.assertFalse(is_synthetic_begin_dialog_message(summary_msg))
        self.assertFalse(hasattr(wp, "_is_leading_begin_dialog_message"))


if __name__ == "__main__":
    unittest.main()
