"""Regression tests for telemetry stages, streaming failover/buffering, voice gate, and Laya wiring."""

from __future__ import annotations

import asyncio
from dataclasses import asdict, replace
from datetime import datetime, timedelta
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from types import ModuleType, SimpleNamespace as NS
import unittest
from unittest.mock import patch

from tests import astrbot_data_root  # noqa: F401 - isolate SDK before host imports
import httpx
from astrbot.core.message.components import Plain, Record
from astrbot.core.message.message_event_result import MessageChain

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA, prepare_core_reply_event
from astrbot_host.core_reply_segmentation import (
    core_stream_requires_buffering,
    prepare_core_reply_segmentation,
    prepare_core_reply_streaming_boundary,
)
from astrbot_host.core_reply_voice import apply_multimodal_voice_gate, prepare_core_reply_voice_message
from companion_v2.adapters.astrbot.provider import AstrBotTextProvider, UsageTariff
from companion_v2.conversation import text_processing
from companion_v2.conversation.multimodal_gate import evaluate_voice_turn_gate
from companion_v2.conversation.segmentation import SegmentationPolicy
from companion_v2.conversation.text_processing import REGEX_SECONDS, ReplyTextPolicy
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.decision.service import LayaDecisionService
from companion_v2.decision.store import LayaSettingsStore
from companion_v2.execution.models import ProviderBinding, TaskContext
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import AudienceRef
from companion_v2.model_gateway.core_observations import observations_for_role, record_observation
from companion_v2.model_gateway.models import Amount, ModelEnvelope
from companion_v2.storage.runtime import StorageRuntime
from tests.test_astrbot_core_reply import FakeEvent
from tests.test_host_application import HostFixture
from tests.test_management_access import NOW, SCOPE
from tests.test_model_gateway import ModelFixture


async def _allow(_prepared):
    return Outcome.success(True)


def _observation_record(ts: datetime, *, revision: int, preparation_steps: list[dict]) -> dict:
    return {
        "version": 1,
        "revision": revision,
        "turn_id": "core-reply:passive-cadence-test",
        "event_id": "evt-passive-cadence-1",
        "execution_path": "astrbot_core",
        "received_at": ts.isoformat(),
        "observed_at": (ts + timedelta(seconds=2)).isoformat(),
        "generation_state": "completed",
        "generation_finished_at": (ts + timedelta(seconds=2)).isoformat(),
        "request_observation_available": True,
        "request_observation_complete": True,
        "tool_requery_observed": False,
        "preparation_steps": preparation_steps,
        "requests": [
            {
                "position": 1,
                "state": "succeeded",
                "provider": "provider-test",
                "started_at": (ts + timedelta(seconds=1)).isoformat(),
                "finished_at": (ts + timedelta(seconds=2)).isoformat(),
                "latency_ms": 1000,
                "measurement_basis": "provider_response",
                "usage": {
                    "input_tokens": 120,
                    "cached_input_tokens": 20,
                    "output_tokens": 40,
                    "tokens": 160,
                },
            }
        ],
    }


class PassiveCadenceAndRegexBudgetTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    async def test_passive_cadence_stage_validates_and_persists(self):
        host = self.host()
        runtime = host.application.runtime
        context = TaskContext(
            self.important,
            self.identity.resolve_role(SCOPE, observed_at=NOW).unwrap(),
            AudienceRef(SCOPE, (self.important.subject,)),
        )
        step = {
            "name": "passive_cadence",
            "state": "returned",
            "started_at": NOW.isoformat(),
            "finished_at": NOW.isoformat(),
            "elapsed_ms": 4,
        }
        record_observation(runtime, context, _observation_record(NOW, revision=1, preparation_steps=[step]))
        rows = observations_for_role(runtime, context)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["preparation_steps"], [step])

        with self.assertRaises(ValueError):
            record_observation(
                runtime,
                context,
                _observation_record(NOW, revision=2, preparation_steps=[{**step, "name": "undeclared_stage"}]),
            )

    def test_regex_budget_default_and_graceful_timeout(self):
        self.assertGreaterEqual(REGEX_SECONDS, 0.5)
        policy = ReplyTextPolicy(
            content_cleanup_enabled=True,
            content_cleanup_mode="regex",
            content_cleanup_scope="all",
            content_cleanup_rule=r"(a|aa)+$",
        )
        slow_text = "a" * 2000 + "!"
        with patch.object(text_processing, "REGEX_SECONDS", 0.02):
            with self.assertLogs("companion_v2.conversation.text_processing", level="WARNING") as logs:
                self.assertEqual(policy.clean_parts((slow_text, slow_text)), (slow_text, slow_text))
        self.assertEqual(len(logs.output), 1)


class OpenAIStreamingPreGenerationFailoverTests(ModelFixture, unittest.IsolatedAsyncioTestCase):
    async def test_openai_streaming_pre_generation_errors_return_not_started(self):
        class _FailingCompletions:
            def __init__(self, exc):
                self._exc = exc

            async def create(self, **_kwargs):
                raise self._exc

        class _FailingClient:
            def __init__(self, exc, max_retries=2):
                self._exc = exc
                self.max_retries = max_retries
                self.chat = NS(completions=_FailingCompletions(exc))

            def with_options(self, *, max_retries=0):
                return _FailingClient(self._exc, max_retries=max_retries)

        class _StreamingOpenAINative:
            def __init__(self, exc):
                self.provider_config = {"id": "openai-stream", "type": "openai_chat_completion", "model": "gpt-4o"}
                self.client = _FailingClient(exc)

            def get_model(self):
                return "gpt-4o"

            async def _query_stream(self, payload, tools, *, request_max_retries=1):
                del tools, request_max_retries
                stream = await self.client.chat.completions.create(stream=True, **payload)
                async for item in stream:
                    yield item

        class _Bridge:
            async def verify_role(self, *_args, **_kwargs):
                return True

        http_401 = httpx.HTTPStatusError(
            "Unauthorized",
            request=httpx.Request("POST", "https://api.example.invalid/v1/chat/completions"),
            response=httpx.Response(401, request=httpx.Request("POST", "https://api.example.invalid/v1/chat/completions")),
        )
        connect_err = httpx.ConnectError(
            "dns failed",
            request=httpx.Request("POST", "https://api.example.invalid/v1/chat/completions"),
        )

        for label, exc in (("connect_error", connect_err), ("http_401", http_401)):
            with self.subTest(label=label):
                native = _StreamingOpenAINative(exc)
                adapter = AstrBotTextProvider(
                    NS(get_provider_by_id=lambda _pid, _n=native: _n),
                    bridge=_Bridge(),
                    binding=ProviderBinding("model.text", "openai-stream", "4.29.1", "gen-1"),
                    provider_id="openai-stream",
                    version="4.29.1",
                    provider_type=(_StreamingOpenAINative,),
                    function_tool_type=object,
                    tool_set_type=object,
                    tariff=UsageTariff(3, 1, 9),
                    maximum_output_tokens=1024,
                    streaming=True,
                )
                request = replace(self.request(), output_format="calendar_planning", response_format="json_object")
                envelope = ModelEnvelope(request, "task prompt", 256, "cfg", before_dispatch=lambda: None)
                result = await adapter.generate(envelope)
                self.assertEqual(result.status, "not_started")
                self.assertEqual(result.usage, Amount(0, 0))
                self.assertEqual(result.diagnostics.error_type, type(exc).__name__)


class CoreStreamVoiceBufferingTests(unittest.IsolatedAsyncioTestCase):
    def _event(self, voice_policy):
        event = FakeEvent()
        event.get_platform_name = lambda: "aiocqhttp"
        event.get_result = lambda: NS(result_content_type=NS(name="STREAMING_RESULT"))
        event.unified_msg_origin = "onebot:FriendMessage:300"
        event.get_platform_id = lambda: "onebot"
        prepared = {
            "channel": "private",
            "event_id": "voice-buf-test",
            "context": NS(scope=NS(kind=NS(value="private"))),
            "voice_reply_policy": voice_policy,
            "segmentation_settings": {
                **asdict(SegmentationPolicy(
                    enabled=True, llm_controlled=True, streaming_mode="incremental",
                    min_segment_chars=1, max_segments=5,
                )),
                "part_gap_mode": "fixed", "part_gap_ms": 0,
            },
        }
        return event, prepared

    def test_requires_buffering_for_translation_and_direction_modes(self):
        cases = (
            # Incremental streaming is unlocked for voice_and_text across translation,
            # direction cues, and whole-reply modes.
            (VoiceReplyPolicy(generation_mode="model_tag", segment_mode="each", language="ja",
                              foreign_text_mode="translation", direction_mode="off"), False),
            (VoiceReplyPolicy(generation_mode="model_tag", segment_mode="first", language="en",
                              foreign_text_mode="translation", direction_mode="off"), False),
            (VoiceReplyPolicy(generation_mode="model_tag", segment_mode="each", language="zh",
                              direction_mode="auto"), False),
            (VoiceReplyPolicy(generation_mode="model_tag", segment_mode="last", language="zh",
                              direction_mode="fishaudio"), False),
            (VoiceReplyPolicy(generation_mode="model_tag", segment_mode="each", language="zh",
                              direction_mode="indextts2"), False),
            (VoiceReplyPolicy(generation_mode="model_tag", segment_mode="whole", language="ja",
                              foreign_text_mode="translation", direction_mode="fishaudio"), False),
            (VoiceReplyPolicy(generation_mode="model_tag", segment_mode="each", language="zh",
                              direction_mode="off"), False),
            (VoiceReplyPolicy(generation_mode="model_tag", segment_mode="each", language="ja",
                              foreign_text_mode="original", direction_mode="off"), False),
            (VoiceReplyPolicy(generation_mode="plain", trigger_mode="always", segment_mode="each",
                              language="zh", direction_mode="auto"), False),
            # Modes that hide text or require whole audio before text still buffer.
            (VoiceReplyPolicy(generation_mode="model_tag", segment_mode="whole", delivery_mode="voice_only"), True),
            (VoiceReplyPolicy(generation_mode="model_tag", segment_mode="whole", position="before_text"), True),
        )
        for policy, expected in cases:
            with self.subTest(policy=policy):
                event, prepared = self._event(policy)
                prepare_core_reply_event(event, prepared, authorize=_allow)
                prepare_core_reply_segmentation(event)
                self.assertIs(core_stream_requires_buffering(event), expected)

    async def test_foreign_translation_and_direction_cues_do_not_leak_in_incremental_mode(self):
        # 1. Foreign translation mode: <pc_tts lang="ja"> spoken only, Chinese translation visible only.
        spoken_ja = []

        async def render_ja(_ctx, speech, **_kwargs):
            spoken_ja.append(str(speech))
            return {"type": "record", "data": {"file": "base64://YQ=="}}

        ja_policy = VoiceReplyPolicy(
            generation_mode="model_tag", trigger_mode="always", segment_mode="each",
            delivery_mode="voice_and_text", language="ja", foreign_text_mode="translation",
            direction_mode="off",
        )
        event_ja, prepared_ja = self._event(ja_policy)

        async def prepare_ja(current, message, authorize, index, count):
            return await prepare_core_reply_voice_message(
                event_ja, current, message, renderer=render_ja, delivery=None,
                authorize=authorize, segment_index=index, segment_count=count,
            )

        prepare_core_reply_event(event_ja, prepared_ja, authorize=_allow, prepare_send=prepare_ja)
        prepare_core_reply_segmentation(event_ja)
        prepare_core_reply_streaming_boundary(event_ja)
        self.assertFalse(core_stream_requires_buffering(event_ja))

        async def stream_ja():
            yield MessageChain(chain=[Plain('<pc_tts lang="ja">おはよう！</pc_tts>早上好！')])

        with patch("astrbot_host.core_reply.QQ_RECORD_PART_PACE_SECONDS", 0):
            await event_ja.send_streaming(stream_ja(), use_fallback=True)
        plains_ja = [c.text for args, _ in event_ja.sent for c in args[0].chain if isinstance(c, Plain)]
        records_ja = [c for args, _ in event_ja.sent for c in args[0].chain if isinstance(c, Record)]
        self.assertEqual(plains_ja, ["早上好！"])
        self.assertEqual(spoken_ja, ["おはよう！"])
        self.assertEqual(len(records_ja), 1)

        # 2. Direction cues: [whisper] / <soft> stripped from visible bubble while TTS still runs.
        spoken_dir = []

        async def render_dir(_ctx, speech, **_kwargs):
            spoken_dir.append(str(speech))
            return {"type": "record", "data": {"file": "base64://YQ=="}}

        dir_policy = VoiceReplyPolicy(
            generation_mode="model_tag", trigger_mode="always", segment_mode="each",
            delivery_mode="voice_and_text", language="zh", direction_mode="fishaudio",
        )
        event_dir, prepared_dir = self._event(dir_policy)

        async def prepare_dir(current, message, authorize, index, count):
            return await prepare_core_reply_voice_message(
                event_dir, current, message, renderer=render_dir, delivery=None,
                authorize=authorize, segment_index=index, segment_count=count,
            )

        prepare_core_reply_event(event_dir, prepared_dir, authorize=_allow, prepare_send=prepare_dir)
        prepare_core_reply_segmentation(event_dir)
        prepare_core_reply_streaming_boundary(event_dir)
        self.assertFalse(core_stream_requires_buffering(event_dir))

        async def stream_dir():
            yield MessageChain(chain=[Plain("<pc_tts>[whisper] 晚安呀</pc_tts>")])

        with patch("astrbot_host.core_reply.QQ_RECORD_PART_PACE_SECONDS", 0):
            await event_dir.send_streaming(stream_dir(), use_fallback=True)
        plains_dir = [c.text for args, _ in event_dir.sent for c in args[0].chain if isinstance(c, Plain)]
        self.assertNotIn("[whisper]", "".join(plains_dir))
        self.assertEqual(len(spoken_dir), 1)


class MultimodalVoicePromotionGateTests(unittest.TestCase):
    def test_laya_does_not_promote_voice_in_request_mode_or_zero_chance(self):
        laya_voice = {"status": "ok", "applied_decision": {"reply_form": "voice"}}

        # 1. trigger_mode="request" without explicit user request -> MUST stay None
        req_policy = VoiceReplyPolicy(trigger_mode="request", probability=1.0)
        prepared_req = {
            "channel": "private",
            "text": "今天天气不错",
            "voice_reply_policy": None,
            "configured_voice_reply_policy": req_policy,
            "multimodal_gate_engine": "auto_jev",
            "laya_decision": laya_voice,
        }
        apply_multimodal_voice_gate(prepared_req)
        self.assertIsNone(prepared_req["voice_reply_policy"])

        # Direct gate check also refuses Laya promotion under request mode
        gate_req = evaluate_voice_turn_gate(
            user_text="今天天气不错",
            policy=req_policy,
            laya_decision=laya_voice,
            engine="auto_jev",
            channel="private",
        )
        self.assertNotEqual(gate_req.tier, "laya_reply_form")

        # 2. channel chance == 0.0 -> MUST stay None even in adaptive/always mode
        zero_group_policy = VoiceReplyPolicy(
            trigger_mode="adaptive", probability=0.8, group_probability=0.0,
        )
        prepared_zero = {
            "channel": "group",
            "text": "哈哈太好玩了",
            "voice_reply_policy": None,
            "configured_voice_reply_policy": zero_group_policy,
            "multimodal_gate_engine": "auto_jev",
            "laya_decision": {"status": "ok", "applied_decision": {"reply_form": "text_voice"}},
        }
        apply_multimodal_voice_gate(prepared_zero)
        self.assertIsNone(prepared_zero["voice_reply_policy"])

        # Same policy in private channel (chance=0.8 > 0) -> Laya MAY promote!
        prepared_private = {
            "channel": "private",
            "text": "哈哈太好玩了",
            "voice_reply_policy": None,
            "configured_voice_reply_policy": zero_group_policy,
            "multimodal_gate_engine": "auto_jev",
            "laya_decision": {"status": "ok", "applied_decision": {"reply_form": "text_voice"}},
        }
        apply_multimodal_voice_gate(prepared_private)
        self.assertIsNotNone(prepared_private["voice_reply_policy"])

        # 3. Explicit user request in trigger_mode="request" still succeeds (explicit_override)
        prepared_explicit = {
            "channel": "private",
            "text": "给我发一条语音吧",
            "voice_reply_policy": req_policy,
            "configured_voice_reply_policy": req_policy,
            "voice_explicit_request": True,
            "multimodal_gate_engine": "auto_jev",
            "laya_decision": {"status": "ok", "applied_decision": {"reply_form": "text"}},
        }
        apply_multimodal_voice_gate(prepared_explicit)
        self.assertIs(prepared_explicit["voice_reply_policy"], req_policy)


class LayaContextAndConcurrentSourceTests(unittest.IsolatedAsyncioTestCase):
    def test_laya_service_for_event_forwards_astrbot_context(self):
        root = Path(__file__).resolve().parents[1]
        package_name = "_companion_v2_runtime_hotfix_entry_test"
        package = sys.modules.get(package_name)
        if package is None:
            package = ModuleType(package_name)
            package.__path__ = [str(root)]
            sys.modules[package_name] = package
        mod_name = package_name + ".main"
        entry = sys.modules.get(mod_name)
        if entry is None:
            spec = importlib.util.spec_from_file_location(mod_name, root / "main.py")
            entry = importlib.util.module_from_spec(spec)
            sys.modules[mod_name] = entry
            spec.loader.exec_module(entry)
        with tempfile.TemporaryDirectory() as tmp:
            plugin = object.__new__(entry.PrivateCompanionV2StagingPlugin)
            sentinel_context = NS(get_all_providers=lambda: [])
            plugin.context = sentinel_context
            plugin.staging = NS(data_root=Path(tmp), runtime=None)
            event = NS(get_extra=lambda *_a, **_kw: None, unified_msg_origin="onebot:FriendMessage:900")
            plugin._harassment_scope = lambda _ev: "onebot:FriendMessage:900"
            service = plugin._laya_service_for_event(event)
            self.assertIsInstance(service, LayaDecisionService)
            self.assertIs(service.astrbot_context, sentinel_context)

    async def test_concurrent_classify_questions_do_not_cross_contaminate_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = StorageRuntime.open(data_root=root, installation_id="inst-laya-source-test")
            try:
                store = LayaSettingsStore(root)
                store.update(
                    store.raw()["revision"],
                    {"enabled": True, "mode": "remote", "endpoint": "https://laya.example.invalid"},
                )

                gate_a_started = asyncio.Event()
                release_a = asyncio.Event()

                class _FakeClient:
                    supports_multimodal_images = False

                    def __init__(self, **_kwargs):
                        self.last_trace = None

                    async def classify_questions(self, state, _questions, **_opts):
                        if state == "state-A":
                            gate_a_started.set()
                            await asyncio.wait_for(release_a.wait(), 2.0)
                            return {"answers": {"act": {"choice": "a"}}}
                        return {"answers": {"act": {"choice": "b"}}}

                service = LayaDecisionService(
                    store,
                    runtime=runtime,
                    origin_key="inst::onebot::private::u1",
                    client_factory=_FakeClient,
                )
                self.assertEqual(service.source, "conversation")

                task_a = asyncio.create_task(
                    service.classify_questions("state-A", {"act": {}}, logical_source="source_alpha")
                )
                await asyncio.wait_for(gate_a_started.wait(), 2.0)
                # While task_a is suspended in await, service.source must NOT have been mutated!
                self.assertEqual(service.source, "conversation")

                res_b = await service.classify_questions("state-B", {"act": {}}, logical_source="source_beta")
                self.assertEqual(res_b["status"], "ok")
                release_a.set()
                res_a = await task_a
                self.assertEqual(res_a["status"], "ok")
                self.assertEqual(service.source, "conversation")

                rows = runtime.read_all(
                    "SELECT decision_json, processing_json FROM laya_decision_events ORDER BY rowid ASC",
                    (),
                )
                self.assertEqual(len(rows), 2)
                import json
                by_choice = {
                    json.loads(row["decision_json"])["act"]: json.loads(row["processing_json"])["logical_source"]
                    for row in rows
                }
                self.assertEqual(by_choice, {"a": "source_alpha", "b": "source_beta"})
            finally:
                runtime.close()


class TurnGateChunkSnapshotAndAsyncPromptTests(unittest.IsolatedAsyncioTestCase):
    async def test_turn_round_snapshots_reused_mutable_openai_streaming_chunks(self):
        from astrbot.core.provider.entities import LLMResponse
        from astrbot_host.core_reply_turn_gate import _draft_responses, _turn_round

        # 1. Answer round: provider reuses ONE LLMResponse object across all SSE frames
        #    and resets completion_text = "" on the trailing usage/finish_reason frame.
        async def reused_answer_stream():
            shared = LLMResponse(role="assistant", is_chunk=True)
            for token in ("早安", "呀，", "今天过得怎么样？"):
                shared.reasoning_content = None
                shared.completion_text = ""
                shared.result_chain = MessageChain(chain=[Plain(token)])
                yield shared
            # Final usage/finish_reason SSE frame mutates shared.completion_text = "" in place!
            shared.reasoning_content = None
            shared.completion_text = ""
            yield LLMResponse(
                role="assistant",
                is_chunk=False,
                completion_text="早安呀，今天过得怎么样？",
                result_chain=MessageChain(chain=[Plain("早安呀，今天过得怎么样？")]),
            )

        for mode_label, gate_extra in (
            ("buffered", {"downstream_buffered": True, "runner": NS(streaming=True)}),
            ("incremental_with_tools", {
                "downstream_buffered": False,
                "runner": NS(streaming=True, req=NS(func_tool=NS(tools=[object()]))),
            }),
            ("incremental_tool_less", {
                "downstream_buffered": False,
                "runner": NS(streaming=True, req=NS(func_tool=None)),
            }),
        ):
            with self.subTest(mode=mode_label):
                gate = {
                    "event": FakeEvent(),
                    "hold_fragments": True,
                    "draft": None,
                    "rounds_with_tools": 0,
                    "deferred": 0,
                    "released": 0,
                    "emitted": False,
                    "failed": False,
                    **gate_extra,
                }
                emitted = [item async for item in _turn_round(gate, reused_answer_stream())]
                chunk_texts = [item.result_chain.get_plain_text() for item in emitted if item.is_chunk]
                self.assertEqual(chunk_texts, ["早安", "呀，", "今天过得怎么样？"])
                self.assertEqual("".join(chunk_texts), "早安呀，今天过得怎么样？")
                self.assertFalse(emitted[-1].is_chunk)
                self.assertEqual(emitted[-1].completion_text, "早安呀，今天过得怎么样？")

        # 2. Tool round draft retention: reused chunks + final blanking must keep draft fragments intact.
        async def reused_tool_draft_stream():
            shared = LLMResponse(role="assistant", is_chunk=True)
            for token in ("先帮你", "查一下。"):
                shared.completion_text = ""
                shared.result_chain = MessageChain(chain=[Plain(token)])
                yield shared
            shared.completion_text = ""
            yield LLMResponse(
                role="assistant",
                is_chunk=False,
                completion_text="先帮你查一下。",
                result_chain=MessageChain(chain=[Plain("先帮你查一下。")]),
                tools_call_name=["weather.query"],
                tools_call_ids=["call-1"],
                tools_call_args=[{"city": "shanghai"}],
            )

        gate_tool = {
            "event": FakeEvent(),
            "downstream_buffered": True,
            "hold_fragments": True,
            "runner": NS(streaming=True),
            "draft": None,
            "rounds_with_tools": 0,
            "deferred": 0,
            "released": 0,
            "emitted": False,
            "failed": False,
        }
        tool_emitted = [item async for item in _turn_round(gate_tool, reused_tool_draft_stream())]
        self.assertEqual(len(tool_emitted), 1)
        self.assertIsNotNone(gate_tool["draft"])
        released = _draft_responses(gate_tool["draft"])
        draft_chunk_texts = [item.result_chain.get_plain_text() for item in released if getattr(item, "is_chunk", False)]
        self.assertEqual(draft_chunk_texts, ["先帮你", "查一下。"])

    async def test_build_core_reply_prompt_async_forwards_laya_decision(self):
        from astrbot_host import core_reply_context

        captured = {}

        def fake_build(*args, **kwargs):
            captured["args"] = args
            captured["kwargs"] = kwargs
            return "ok-prompt"

        decision = {"status": "ok", "decision": {"reply_style": "brief"}}
        with patch.object(core_reply_context, "build_core_reply_prompt", side_effect=fake_build):
            result = await core_reply_context.build_core_reply_prompt_async(
                "app",
                "ctx",
                "input",
                at=NOW,
                laya_decision=decision,
            )
        self.assertEqual(result, "ok-prompt")
        self.assertIs(captured["kwargs"]["laya_decision"], decision)

    async def test_buffered_managed_stream_tolerates_message_chain_without_derive(self):
        from astrbot_host.core_reply_segmentation import send_managed_core_stream

        class _LegacyChain(MessageChain):
            derive = None

        event = FakeEvent()
        event.get_platform_name = lambda: "aiocqhttp"
        prepared = {
            "channel": "private",
            "event_id": "legacy-chain-test",
            "segmentation_settings": {
                **asdict(SegmentationPolicy(enabled=True, streaming_mode="buffered")),
                "part_gap_mode": "fixed", "part_gap_ms": 0,
            },
        }
        prepare_core_reply_event(event, prepared, authorize=_allow)
        prepare_core_reply_segmentation(event)

        async def upstream():
            yield _LegacyChain(chain=[Plain("你好，世界！")])

        await send_managed_core_stream(event, upstream())
        texts = [args[0].get_plain_text() for args, _ in event.sent]
        self.assertEqual(texts, ["你好，世界！"])


if __name__ == "__main__":
    unittest.main()
