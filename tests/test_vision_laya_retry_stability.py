"""Focused tests for Laya 413 image budget, expression retry recovery, voice markup, and proactive stability."""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import inspect
import io
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

from companion_v2.conversation.voice_markup import strip_bare_stage_directions
from companion_v2.conversation.voice_reply import VoiceReplyPolicy, separate_spoken, strip_voice_markup
from companion_v2.execution.models import digest


class VoiceStageDirectionAndLeakTests(unittest.TestCase):
    def test_strip_bare_kana_stage_directions_keeps_chinese_and_markdown(self) -> None:
        raw = "……[気だるげに] 試すって、あんたねぇ…… 要试试看？"
        cleaned = strip_bare_stage_directions(raw)
        self.assertNotIn("[気だるげに]", cleaned)
        self.assertIn("要试试看？", cleaned)

        mixed = "[气だるげに]嗯，[軽く鼻で笑って] 那你加油吧"
        cleaned_mixed = strip_bare_stage_directions(mixed)
        self.assertNotIn("[气だるげに]", cleaned_mixed)
        self.assertNotIn("[軽く鼻で笑って]", cleaned_mixed)
        self.assertIn("嗯，", cleaned_mixed)
        self.assertIn("那你加油吧", cleaned_mixed)

        # 2-char kana-initial cues (e.g. [あ笑], [ふわ]) must also be recognized by the lookahead.
        self.assertEqual(strip_bare_stage_directions("[あ笑] 好吧 [ふわ] 晚安").strip(), "好吧 晚安")

        # Ordinary Chinese brackets, Markdown links, double brackets stay untouched.
        safe = "第[一]章 选项[A] [笑] [表情] [链接](https://example.com) [[keep]]"
        self.assertEqual(strip_bare_stage_directions(safe), safe)

    def test_separate_spoken_strips_bare_directions_and_bilingual_echo_bleed(self) -> None:
        policy = VoiceReplyPolicy(
            trigger_mode="always",
            generation_mode="model_tag",
            language="ja",
            foreign_text_mode="translation",
            conversion_scope="full",
        )
        # Case 1: bare leaked Fish Audio stage direction outside <pc_tts>
        visible, spoken = separate_spoken(
            "……[気だるげに] 要试试看？\n……[軽く鼻で笑って] 嗯，那你就尽量加油吧",
            policy,
        )
        self.assertNotIn("[気だるげに]", visible)
        self.assertNotIn("[軽く鼻で笑って]", visible)
        self.assertIn("要试试看？", visible)
        self.assertEqual(spoken, ())

        # Case 2: <pc_tts>JP</pc_tts>JP 中文翻译 -> strips echoed JP, preserves speech + Chinese body
        text = "<pc_tts>[気だるげに]ふーん、そんなに競ってどうするのよ。</pc_tts>ふーん、そんなに競ってどうするのよ。哼，那么较劲有什么用啊。"
        visible2, spoken2 = separate_spoken(text, policy)
        self.assertEqual(len(spoken2), 1)
        self.assertIn("ふーん、そんなに競ってどうするのよ。", spoken2[0][1])
        self.assertNotIn("ふーん", visible2)
        self.assertIn("哼，那么较劲有什么用啊。", visible2)

        # Case 3: normal <pc_tts> + Chinese translation works identically
        normal = "<pc_tts>[気だるげに]おはよう。</pc_tts>早安。"
        visible3, spoken3 = separate_spoken(normal, policy)
        self.assertEqual(visible3, "早安。")
        self.assertEqual(len(spoken3), 1)
        self.assertIn("おはよう。", spoken3[0][1])

        # Case 4: Global strip_voice_markup (non-voice turns) MUST preserve legitimate Japanese
        # bracketed titles/terms ([推しの子], [初音ミク], [アニメ], [サビ]) while still stripping <pc_tts>!
        non_voice_msg = "最近在看 [推しの子] 和 [初音ミク] 的 [アニメ] 里的 [サビ] 段落"
        self.assertEqual(strip_voice_markup(non_voice_msg), non_voice_msg)
        self.assertEqual(strip_voice_markup("<pc_tts>おはよう</pc_tts> [推しの子]"), "おはよう [推しの子]")

        # Case 5: Opt-in strip_stage_cues=True on active voice turns cleans both <pc_tts> and leaked stage cues.
        stripped = strip_voice_markup("<pc_tts>おはよう</pc_tts> [気だるげに]早安", strip_stage_cues=True)
        self.assertNotIn("<pc_tts>", stripped)
        self.assertNotIn("[気だるげに]", stripped)

        # Case 6: Chinese (language="zh") model_tag voice turns and non-voice cleanup turns
        # MUST preserve legitimate Japanese bracketed titles ([推しの子], [初音ミク]).
        zh_policy = VoiceReplyPolicy(generation_mode="model_tag", language="zh")
        vis_zh, sp_zh = separate_spoken("最近在看 [推しの子] 和 [初音ミク]", zh_policy)
        self.assertEqual(vis_zh, "最近在看 [推しの子] 和 [初音ミク]")
        self.assertEqual(sp_zh, ())

        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        from astrbot_host.core_reply_voice import observe_core_voice_response

        ja_configured = VoiceReplyPolicy(generation_mode="model_tag", language="ja")
        core_state = {
            "prepared": {
                "voice_reply_policy": None,  # non-voice turn!
                "configured_voice_reply_policy": ja_configured,
            }
        }
        ev = SimpleNamespace(get_extra=lambda k, d=None: core_state if k == CORE_REPLY_CONTEXT_EXTRA else d)
        resp = SimpleNamespace(
            is_chunk=False,
            role="assistant",
            tools_call_name=(),
            result_chain=None,
            completion_text="最近在看 [推しの子] 和 [初音ミク]",
        )
        observe_core_voice_response(ev, resp)
        self.assertEqual(resp.completion_text, "最近在看 [推しの子] 和 [初音ミク]")

        # Active Japanese voice turn DOES strip leaked kana stage cues.
        core_state_active = {
            "prepared": {
                "voice_reply_policy": ja_configured,
                "configured_voice_reply_policy": ja_configured,
            }
        }
        ev_active = SimpleNamespace(get_extra=lambda k, d=None: core_state_active if k == CORE_REPLY_CONTEXT_EXTRA else d)
        resp_active = SimpleNamespace(
            is_chunk=False,
            role="assistant",
            tools_call_name=(),
            result_chain=None,
            completion_text="[気だるげに]早安",
        )
        observe_core_voice_response(ev_active, resp_active)
        self.assertNotIn("[気だるげに]", resp_active.completion_text)
        self.assertIn("早安", resp_active.completion_text)


class Laya413BudgetAndNoAmplificationTests(unittest.IsolatedAsyncioTestCase):
    async def test_laya_413_with_images_shrinks_then_drops_without_question_bisection(self) -> None:
        from astrbot_host.laya_client import LayaClientError, LayaDecisionClient

        img = Image.effect_noise((480, 480), 80.0).convert("RGB")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        big_b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        self.assertGreater(len(buf.getvalue()), 60 * 1024)

        observed_calls: list[tuple[int, int]] = []

        async def fake_post(_self, state_text, questions, *, timeout_seconds=None, images=None, image_resolution=None):
            imgs = list(images or ())
            img_bytes = sum(len(base64.b64decode(i["data"])) for i in imgs)
            observed_calls.append((len(questions), img_bytes))
            if imgs:
                raise LayaClientError("laya_http_413", "HTTP 413 Request exceeds 512 KiB", http_status=413)
            answers = {
                k: ({"choice": "s0"} if q.get("type") == "choice" else {"noul": 0.9, "value": True})
                for k, q in questions.items()
            }
            return json.dumps({"answers": answers})

        client = LayaDecisionClient(
            mode="remote",
            endpoint="http://127.0.0.1:9/predict",
            api_key="test-key",
            mutate_breaker=False,
        )
        questions = {
            "s0_fit": {"type": "noul", "instructions": "fit?", "criteria": {"true": "y", "false": "n"}},
            "s1_fit": {"type": "noul", "instructions": "fit?", "criteria": {"true": "y", "false": "n"}},
            "best_sticker": {"type": "choice", "instructions": "best?", "criteria": {"s0": "0", "s1": "1"}},
        }
        with patch.object(LayaDecisionClient, "_post", fake_post):
            result = await client.classify_questions(
                "回应意图：开心打招呼",
                questions,
                images=[{"type": "image", "mime_type": "image/png", "data": big_b64, "resolution": "low"}],
            )
        self.assertEqual(result["answers"]["best_sticker"]["choice"], "s0")
        self.assertTrue(result["answers"]["s0_fit"]["value"])
        self.assertEqual(len(observed_calls), 3)
        self.assertTrue(all(q_count == 3 for q_count, _ in observed_calls))
        self.assertLess(observed_calls[1][1], observed_calls[0][1])
        self.assertEqual(observed_calls[2][1], 0)

    async def test_reactions_batch_sticker_images_compressed_within_budget(self) -> None:
        from companion_v2.expression.reactions import ReactionLibrary

        big_uris: list[str] = []
        for idx in range(6):
            img = Image.effect_noise((512, 512), 70.0 + idx * 5).convert("RGB")
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            raw = buf.getvalue()
            self.assertGreater(len(raw), 90 * 1024)
            big_uris.append("data:image/png;base64," + base64.b64encode(raw).decode("ascii"))

        captured_images: list[list[dict]] = []

        class _FakeLaya:
            async def classify_questions(self, state_text, questions, *, images=None, **kwargs):
                captured_images.append(list(images or ()))
                return {
                    "status": "ok",
                    "answers": {
                        k: ({"choice": "s0"} if q.get("type") == "choice" else {"noul": 0.92, "value": True})
                        for k, q in questions.items()
                    },
                }

        svc = object.__new__(ReactionLibrary)
        svc.store = SimpleNamespace(
            settings=lambda: {"vision_review": True, "vision_review_engine": "decision_multimodal"},
        )
        svc.captured = lambda item: item["uri"]
        svc._visual_urls = lambda captured: (captured,)

        batch = [
            ({"id": f"asset-{i}", "basis": "embedding", "similarity": 0.5},
             {"id": f"asset-{i}", "revision": 1, "uri": uri, "payload": {"name": f"sticker-{i}"}},
             0.4)
            for i, uri in enumerate(big_uris)
        ]
        result = await svc._review_batch_via_gd2_multimodal(
            context=SimpleNamespace(),
            settings=SimpleNamespace(vision_verify_mode="always"),
            batch=batch,
            intent="打招呼",
            laya_service=_FakeLaya(),
        )
        self.assertIsNotNone(result)
        self.assertEqual(len(captured_images), 1)
        sent = captured_images[0]
        self.assertEqual(len(sent), 6)
        raw_sizes = [len(base64.b64decode(item["data"])) for item in sent]
        self.assertTrue(all(size <= 48 * 1024 for size in raw_sizes), raw_sizes)
        self.assertLessEqual(sum(raw_sizes), 200 * 1024)


class StyleServiceTransientStopAndManualRetryTests(unittest.TestCase):
    def test_model_not_started_stop_expires_after_ttl_or_legacy_missing_boot_id(self) -> None:
        from companion_v2.expression.style_service import (
            ExpressionStyleService,
            TRANSIENT_STOP_TTL_SECONDS,
            _STYLE_SERVICE_BOOT_ID,
        )

        now_box = [datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)]
        stored: dict[str, str] = {}

        class _FakeConn:
            def execute(self, sql, params):
                if sql.lstrip().upper().startswith("DELETE"):
                    stored.pop(params[0], None)
                else:
                    stored[params[0]] = params[1]

        class _FakeTx:
            def __enter__(self):
                return _FakeConn()

            def __exit__(self, *args):
                return False

        svc = object.__new__(ExpressionStyleService)
        svc.runtime = SimpleNamespace(
            transaction=lambda: _FakeTx(),
            read_one=lambda sql, params: {"value": stored[params[0]]} if params[0] in stored else None,
        )
        svc.tasks = SimpleNamespace(now=lambda: now_box[0])

        # 1. Legacy permanent stop without boot_id/recorded_at immediately expires!
        stored[svc._stop_key("req-legacy")] = json.dumps({"code": "model_not_started"})
        self.assertIsNone(svc._stopped_code("req-legacy"))

        # 2. Fresh transient stop holds within TTL, expires cleanly after TTL.
        svc._write_stop("req-fresh", "model_not_started")
        self.assertEqual(svc._stopped_code("req-fresh"), "model_not_started")
        now_box[0] = now_box[0] + timedelta(seconds=TRANSIENT_STOP_TTL_SECONDS + 1)
        self.assertIsNone(svc._stopped_code("req-fresh"))

        # 3. Different boot_id (restart) immediately clears transient stop.
        stored[svc._stop_key("req-restart")] = json.dumps({
            "code": "model_not_started",
            "recorded_at": now_box[0].isoformat(),
            "boot_id": _STYLE_SERVICE_BOOT_ID + "_old",
        })
        self.assertIsNone(svc._stopped_code("req-restart"))

        # 4. True immutable failure (model_output_limit) still persists normally.
        svc._write_stop("req-limit", "model_output_limit")
        self.assertEqual(svc._stopped_code("req-limit"), "model_output_limit")

    def test_manual_learn_now_clears_retry_exhausted_and_advances_manual_epoch(self) -> None:
        import threading
        from companion_v2.expression.style_service import (
            ExpressionStyleService,
            KIND,
            MAX_RETRY_EPOCHS,
            RETRY_EXHAUSTED_CODE,
        )
        from companion_v2.foundation.outcome import Outcome

        now = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
        stored: dict[str, str] = {}

        class _FakeConn:
            def execute(self, sql, params):
                if sql.lstrip().upper().startswith("DELETE"):
                    stored.pop(params[0], None)
                else:
                    stored[params[0]] = params[1]

        class _FakeTx:
            def __enter__(self):
                return _FakeConn()

            def __exit__(self, *args):
                return False

        svc = object.__new__(ExpressionStyleService)
        svc.closed = False
        svc._state_lock = threading.Lock()
        svc.workers = {}
        svc.gateway = SimpleNamespace(router=SimpleNamespace(profiles={KIND: object()}))
        svc.runtime = SimpleNamespace(
            transaction=lambda: _FakeTx(),
            read_one=lambda sql, params: {"value": stored[params[0]]} if params[0] in stored else None,
        )
        svc.tasks = SimpleNamespace(now=lambda: now)
        svc._work_key = lambda ctx: "work-key-1"
        job = {"material_hash": "mat-hash-123456", "policy": SimpleNamespace(learning_mode="balanced")}
        svc.prepare = lambda ctx, instr, at: job
        svc.identifier = lambda ctx, token: f"op-{token}"
        svc._owns_batch = lambda receipt, identifier, at, epoch: False

        request_key = digest(["work-key-1", job["material_hash"], "balanced"])
        svc._write_lease(request_key, MAX_RETRY_EPOCHS, now - timedelta(hours=1))
        svc._write_stop(request_key, RETRY_EXHAUSTED_CODE)
        self.assertEqual(svc._stopped_code(request_key), RETRY_EXHAUSTED_CODE)

        # Manual "Learn Now" preflight MUST clear RETRY_EXHAUSTED_CODE so operator can retry!
        immediate, pending = svc.prepare_start(SimpleNamespace(key="ctx-1"), "立即学习")
        self.assertIsNone(immediate)
        self.assertIsNotNone(pending)
        self.assertIsNone(svc._stopped_code(request_key))

        # Automatic _claim_attempt (allow_manual_retry=False) stays stopped at MAX_RETRY_EPOCHS,
        # while explicit manual _claim_attempt (allow_manual_retry=True) advances to a fresh epoch!
        old_receipt = SimpleNamespace(state=SimpleNamespace(value="abandoned"), updated_at=now - timedelta(hours=1))
        exhausted_id = svc._attempt_identifier(SimpleNamespace(key="ctx-1"), request_key, MAX_RETRY_EPOCHS)
        svc.operations = SimpleNamespace(
            get=lambda oid: Outcome.success(old_receipt) if oid == exhausted_id else Outcome.failed("missing", "none")
        )

        auto_epoch, _auto_id, auto_skipped = svc._claim_attempt(
            SimpleNamespace(key="ctx-1"), request_key, job, now, allow_manual_retry=False
        )
        self.assertEqual(auto_epoch, MAX_RETRY_EPOCHS)
        self.assertEqual(auto_skipped["state"], "retry_exhausted")
        self.assertEqual(svc._stopped_code(request_key), RETRY_EXHAUSTED_CODE)

        # Clearing via prepare_start + claiming with allow_manual_retry=True unlocks epoch MAX_RETRY_EPOCHS + 1.
        svc.prepare_start(SimpleNamespace(key="ctx-1"), "立即学习")
        manual_epoch, manual_id, manual_skipped = svc._claim_attempt(
            SimpleNamespace(key="ctx-1"), request_key, job, now, allow_manual_retry=True
        )
        self.assertIsNone(manual_skipped)
        self.assertEqual(manual_epoch, MAX_RETRY_EPOCHS + 1)
        self.assertNotEqual(manual_id, exhausted_id)


class ProactiveNewsOperationOrderTests(unittest.TestCase):
    def test_commit_judged_contact_transitions_operation_before_delivery_queue(self) -> None:
        from companion_v2.proactive.service import ProactiveContacts

        src = inspect.getsource(ProactiveContacts)
        idx_update = src.index(
            "UPDATE proactive_contacts\n                        SET body=?, record_json=?, payload_hash=?, operation_id=?"
        )
        idx_transition = src.index("self.operations.transition(operation.operation_id", idx_update)
        idx_queue = src.index("self.delivery.queue(self._part_request(", idx_update)
        self.assertLess(idx_transition, idx_queue)

    def test_proactive_voice_instruction_honors_policy_trigger_mode_always(self) -> None:
        from companion_v2.proactive.prompts import VOICE_ALWAYS_INSTRUCTION, VOICE_INSTRUCTION, voice_instruction
        from companion_v2.proactive.service import ProactiveContacts

        always_policy = VoiceReplyPolicy(trigger_mode="always", language="zh")
        inst = voice_instruction(always_policy, 80)
        self.assertIn(VOICE_ALWAYS_INSTRUCTION, inst)

        # Explicit always_voice=False MUST override stale policy.trigger_mode == "always"!
        inst_disabled = voice_instruction(always_policy, 80, always_voice=False)
        self.assertNotIn(VOICE_ALWAYS_INSTRUCTION, inst_disabled)
        self.assertIn(VOICE_INSTRUCTION, inst_disabled)

        # _expression_plans with always_voice=False MUST NOT force voice even when policy.trigger_mode == "always".
        svc = object.__new__(ProactiveContacts)
        svc._voice_available = lambda *_a, **_kw: True
        svc._poke_available = lambda *_a, **_kw: False
        fake_ctx = SimpleNamespace(scope=SimpleNamespace(kind=SimpleNamespace(value="private")))
        voice_disabled, _ = svc._expression_plans(
            fake_ctx,
            SimpleNamespace(values={"voice_action_max_chars": 80}),
            "晚安呀",
            {},
            datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc),
            policy=always_policy,
            always_voice=False,
            purpose="care",
        )
        self.assertIsNone(voice_disabled)

        # And when always_voice=None (omitted), policy.trigger_mode == "always" still forces voice.
        voice_enabled, _ = svc._expression_plans(
            fake_ctx,
            SimpleNamespace(values={"voice_action_max_chars": 80}),
            "晚安呀",
            {},
            datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc),
            policy=always_policy,
            purpose="care",
        )
        self.assertIsNotNone(voice_enabled)

        # Verify real voice_policy() construction normalizes stale voice_trigger_mode="always"
        # to valid "adaptive" when voice_enabled=False (never invalid "auto" raising ValueError!).
        from companion_v2.proactive.service import _build_proactive_voice_policy

        pol_disabled, always_disabled = _build_proactive_voice_policy(
            {"voice_enabled": False, "voice_trigger_mode": "always"}
        )
        self.assertFalse(always_disabled)
        self.assertEqual(pol_disabled.trigger_mode, "adaptive")

        pol_enabled, always_enabled = _build_proactive_voice_policy(
            {"voice_enabled": True, "voice_trigger_mode": "always"}
        )
        self.assertTrue(always_enabled)
        self.assertEqual(pol_enabled.trigger_mode, "always")


if __name__ == "__main__":
    unittest.main()
