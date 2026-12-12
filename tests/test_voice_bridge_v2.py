"""Tests for Voice Drift Bridge v2 (4 pillars: read-idle timeout & preemption, ambient staleness, 3-mode persona bridge, OneBot self-msg-id capture)."""

from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from tests import test_astrbot_staging_host as _host_import  # noqa: F401
from astrbot.core.message.components import Plain, Record, Reply
from astrbot.core.message.message_event_result import MessageChain

from astrbot_host.core_reply import (
    CORE_REPLY_CONTEXT_EXTRA,
    _SessionVoiceTurnQueue,
    lookup_recent_bot_self_sent_message_id,
    prepare_core_reply_event,
    record_bot_self_sent_message_id,
    record_group_chat_activity,
)
from astrbot_host.core_reply_voice import (
    VOICE_DRIFT_BRIDGE_MINIMAL_AMBIENT,
    VOICE_DRIFT_BRIDGE_MINIMAL_EXPLICIT,
    VOICE_DRIFT_BRIDGE_SYSTEM_PROMPT,
    build_group_drift_bridge_text,
    resolve_group_drift_bridge_text,
    sanitize_voice_drift_bridge_line,
)
from astrbot_host.fish_audio import (
    StreamReadIdleTimeoutError,
    iter_bytes_with_idle_timeout,
    synthesize_fishaudio_stream,
)
from companion_v2.conversation.voice_reply import VoiceIntentTier, VoiceReplyPolicy
from companion_v2.decision.turn_intent_bundle import parse_turn_intent_bundle
from companion_v2.foundation.outcome import Outcome
from tests.test_astrbot_core_reply import FakeEvent


async def _allow(_prepared):
    return Outcome.success(True)


def _fake_audio(tag: str) -> dict:
    payload = base64.b64encode(tag.encode("utf-8")).decode("ascii")
    return {"type": "record", "data": {"file": f"base64://{payload}"}}


class _StallingResponse:
    def __init__(self, first_chunk: bytes = b"RIFF" + b"\x00" * 1024, stall_seconds: float = 5.0):
        self.status_code = 200
        self.headers = {"content-type": "audio/wav"}
        self._first = first_chunk
        self._stall = stall_seconds

    async def aiter_bytes(self):
        yield self._first
        await asyncio.sleep(self._stall)
        yield b"late-bytes"


class Pillar1StreamIdleTimeoutAndPreemptionTests(unittest.IsolatedAsyncioTestCase):
    async def test_iter_bytes_with_idle_timeout_aborts_wedged_stream_fast(self):
        resp = _StallingResponse(stall_seconds=10.0)
        chunks = []
        started = time.monotonic()
        with self.assertRaises(StreamReadIdleTimeoutError):
            async for chunk in iter_bytes_with_idle_timeout(resp, read_idle_timeout=0.06):
                chunks.append(chunk)
        elapsed = time.monotonic() - started
        self.assertEqual(len(chunks), 1)
        self.assertLess(elapsed, 1.0)

    async def test_synthesize_fishaudio_stream_aborts_mid_stream_hang(self):
        class _FakeStreamCtx:
            async def __aenter__(self):
                return _StallingResponse(stall_seconds=10.0)

            async def __aexit__(self, *_a):
                return False

        class _FakeClient:
            def __init__(self, **_kw):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_a):
                return False

            def stream(self, *_a, **_kw):
                return _FakeStreamCtx()

        class _FakeProvider:
            api_base = "https://api.example.test/v1"
            headers = {"Authorization": "Bearer test"}
            timeout = 180
            proxy = ""

            async def _generate_request(self, text):
                return {"text": text}

        with (
            patch("httpx.AsyncClient", _FakeClient),
            patch("ormsgpack.packb", return_value=b"packed"),
        ):
            started = time.monotonic()
            with self.assertRaises(StreamReadIdleTimeoutError):
                await synthesize_fishaudio_stream(
                    _FakeProvider(),
                    "テスト音声",
                    max_bytes=1_000_000,
                    read_idle_timeout=0.06,
                    total_timeout=180.0,
                )
            self.assertLess(time.monotonic() - started, 1.0)

    async def test_ambient_queued_turn_is_preempted_by_newer_turn_but_explicit_is_never_preempted(self):
        queue = _SessionVoiceTurnQueue()
        order: list[str] = []
        release_a = asyncio.Event()
        a_started = asyncio.Event()

        async def run_turn(name: str, tier: VoiceIntentTier, hold: asyncio.Event | None = None):
            acquired = await queue.acquire(tier=tier, event_ref=name)
            if not acquired:
                order.append(f"{name}:preempted")
                return
            try:
                order.append(f"{name}:start")
                if hold is not None:
                    a_started.set()
                    await hold.wait()
                await asyncio.sleep(0.01)
                order.append(f"{name}:end")
            finally:
                queue.release()

        # Case 1: Turn A holds lock; Turn B (AMBIENT) queues; Turn C (AMBIENT) preempts B.
        t_a = asyncio.create_task(run_turn("A", VoiceIntentTier.AMBIENT, hold=release_a))
        await a_started.wait()
        t_b = asyncio.create_task(run_turn("B_ambient", VoiceIntentTier.AMBIENT))
        await asyncio.sleep(0.02)
        t_c = asyncio.create_task(run_turn("C_ambient", VoiceIntentTier.AMBIENT))
        await asyncio.sleep(0.02)
        release_a.set()
        await asyncio.wait_for(asyncio.gather(t_a, t_b, t_c), 3.0)

        self.assertIn("B_ambient:preempted", order)
        self.assertIn("C_ambient:start", order)
        self.assertFalse(queue.lock.locked())

        # Case 2: Turn D holds lock; Turn E (EXPLICIT/ASMR) queues; Turn F arrives -> E MUST NOT be preempted!
        order.clear()
        release_d = asyncio.Event()
        a_started.clear()
        t_d = asyncio.create_task(run_turn("D", VoiceIntentTier.AMBIENT, hold=release_d))
        await a_started.wait()
        t_e = asyncio.create_task(run_turn("E_explicit", VoiceIntentTier.EXPLICIT))
        await asyncio.sleep(0.02)
        t_f = asyncio.create_task(run_turn("F_ambient", VoiceIntentTier.AMBIENT))
        await asyncio.sleep(0.02)
        release_d.set()
        await asyncio.wait_for(asyncio.gather(t_d, t_e, t_f), 3.0)

        self.assertNotIn("E_explicit:preempted", order)
        self.assertIn("E_explicit:start", order)
        self.assertIn("E_explicit:end", order)
        self.assertIn("F_ambient:start", order)
        self.assertFalse(queue.lock.locked())


class Pillar2GroupAmbientStalenessGuardTests(unittest.IsolatedAsyncioTestCase):
    async def _run_staleness_case(
        self,
        *,
        channel: str,
        explicit: bool,
        max_stale_seconds: int,
        elapsed_seconds: float,
        intervening: int,
        umo: str,
    ):
        policy = VoiceReplyPolicy(
            trigger_mode="always",
            generation_mode="model_tag",
            segment_mode="whole",
            group_ambient_max_stale_seconds=max_stale_seconds,
            drift_bridge_mode="minimal",
        )
        bundle = parse_turn_intent_bundle(
            {
                "media_request": "voice" if explicit else "none",
                "turn_posture": "playful",
                "turn_tone": "warm",
                "memory_recall_need": "none",
            }
        )
        ev = FakeEvent()
        ev.get_platform_name = lambda: "aiocqhttp"
        ev.unified_msg_origin = umo
        sent_chains: list[list] = []

        async def capture_send(chain, *_a, **_kw):
            sent_chains.append(list(getattr(chain, "chain", ())))
            return {"message_id": "m-sent"}

        ev.send = capture_send
        prepared = {
            "channel": channel,
            "event_id": "u-msg-1",
            "event_ref": f"ref-{umo}",
            "voice_reply_policy": policy,
            "laya_turn_bundle": bundle,
            "context": NS(scope=NS(kind=NS(value=channel))),
            "native_input": NS(text="给我发段语音" if explicit else "顺便聊聊"),
        }
        prepare_core_reply_event(ev, prepared, authorize=_allow)
        core = ev.get_extra(CORE_REPLY_CONTEXT_EXTRA)

        async def renderer(_ctx, chunk, **_kw):
            for _ in range(intervening):
                record_group_chat_activity(umo)
            return _fake_audio(chunk)

        fake_text_delivered_at = time.monotonic() - elapsed_seconds
        with patch("astrbot_host.core_reply.QQ_RECORD_PART_PACE_SECONDS", 0.0):
            task = core["_dispatch_post_text_delivery"](
                voice_spec={
                    "visible_text": "一段回复。",
                    "spans": ((0, "一段回复。"),),
                    "renderer": renderer,
                    "text_delivered_at": fake_text_delivered_at,
                }
            )
            await asyncio.wait_for(task, 2.0)
        return sent_chains, core["_voice_reply_diagnostics"][-1]

    async def test_stale_group_ambient_voice_is_gracefully_dropped(self):
        chains, diag = await self._run_staleness_case(
            channel="group",
            explicit=False,
            max_stale_seconds=55,
            elapsed_seconds=80.0,
            intervening=3,
            umo="onebot:GroupMessage:stale-drop-1",
        )
        self.assertEqual(chains, [])
        self.assertEqual(diag["state"], "ambient_stale_dropped")

    async def test_explicit_group_voice_is_never_dropped_even_when_delayed(self):
        chains, diag = await self._run_staleness_case(
            channel="group",
            explicit=True,
            max_stale_seconds=55,
            elapsed_seconds=120.0,
            intervening=6,
            umo="onebot:GroupMessage:explicit-keep-1",
        )
        self.assertEqual(len(chains), 2)
        self.assertTrue(any(isinstance(c, Record) for c in chains[1]))
        self.assertNotEqual(diag.get("state"), "ambient_stale_dropped")

    async def test_private_ambient_and_zero_threshold_and_quiet_group_are_never_dropped(self):
        priv_chains, _ = await self._run_staleness_case(
            channel="private",
            explicit=False,
            max_stale_seconds=55,
            elapsed_seconds=120.0,
            intervening=5,
            umo="onebot:FriendMessage:priv-keep-1",
        )
        self.assertEqual(len(priv_chains), 1)

        zero_chains, _ = await self._run_staleness_case(
            channel="group",
            explicit=False,
            max_stale_seconds=0,
            elapsed_seconds=120.0,
            intervening=5,
            umo="onebot:GroupMessage:zero-keep-1",
        )
        self.assertEqual(len(zero_chains), 2)

        quiet_chains, _ = await self._run_staleness_case(
            channel="group",
            explicit=False,
            max_stale_seconds=55,
            elapsed_seconds=120.0,
            intervening=1,
            umo="onebot:GroupMessage:quiet-keep-1",
        )
        self.assertEqual(len(quiet_chains), 1)


class Pillar3PersonaNaturalBridgeTests(unittest.IsolatedAsyncioTestCase):
    def test_sanitize_and_minimal_copy_reject_robotic_or_stage_text(self):
        self.assertEqual(sanitize_voice_drift_bridge_line("“刚录完，听吧。”"), "刚录完，听吧。")
        self.assertEqual(sanitize_voice_drift_bridge_line("（轻笑）刚录好"), "")
        self.assertEqual(sanitize_voice_drift_bridge_line("*叹气* 给你"), "")
        self.assertEqual(sanitize_voice_drift_bridge_line("第一行\n第二行"), "")
        self.assertEqual(sanitize_voice_drift_bridge_line("a"), "")
        self.assertEqual(sanitize_voice_drift_bridge_line("这是一段明显超过十六个字数上限的桥接说明"), "")

        self.assertEqual(
            build_group_drift_bridge_text(VoiceIntentTier.EXPLICIT),
            VOICE_DRIFT_BRIDGE_MINIMAL_EXPLICIT,
        )
        self.assertEqual(
            build_group_drift_bridge_text(VoiceIntentTier.AMBIENT),
            VOICE_DRIFT_BRIDGE_MINIMAL_AMBIENT,
        )
        self.assertNotIn("刚才那段话的语音", VOICE_DRIFT_BRIDGE_MINIMAL_AMBIENT)
        self.assertIn("3 到 12 个汉字", VOICE_DRIFT_BRIDGE_SYSTEM_PROMPT)

    async def test_three_bridge_modes_and_timeout_fallback(self):
        calls = []

        async def kazusa_llm(**kwargs):
            calls.append(kwargs)
            return "“刚录好，自己听吧。”"

        # Mode A: persona_llm produces natural in-character bridge line.
        text_a, src_a = await resolve_group_drift_bridge_text(
            VoiceIntentTier.EXPLICIT,
            policy=VoiceReplyPolicy(drift_bridge_mode="persona_llm"),
            prepared={"voice_drift_persona_brief": "高冷克制、略带傲娇", "voice_drift_bridge_llm": kazusa_llm},
            speech="まあ、しょうがないな。",
        )
        self.assertEqual(src_a, "persona_llm")
        self.assertEqual(text_a, "刚录好，自己听吧。")
        self.assertEqual(len(calls), 1)
        self.assertIn("高冷克制", calls[0]["user_prompt"])

        # Mode A timeout -> instant graceful fallback to Mode B minimal pointer.
        async def slow_llm(**_kwargs):
            await asyncio.sleep(5.0)
            return "太慢了"

        text_fb, src_fb = await resolve_group_drift_bridge_text(
            VoiceIntentTier.AMBIENT,
            policy=VoiceReplyPolicy(drift_bridge_mode="persona_llm"),
            prepared={"voice_drift_bridge_llm": slow_llm},
            speech="随便说一句",
            timeout_seconds=0.05,
        )
        self.assertEqual(src_fb, "minimal_fallback")
        self.assertEqual(text_fb, VOICE_DRIFT_BRIDGE_MINIMAL_AMBIENT)

        # Mode B: minimal (zero LLM calls).
        text_b, src_b = await resolve_group_drift_bridge_text(
            VoiceIntentTier.AMBIENT,
            policy=VoiceReplyPolicy(drift_bridge_mode="minimal"),
            prepared={"voice_drift_bridge_llm": kazusa_llm},
            speech="随便说一句",
        )
        self.assertEqual(src_b, "minimal")
        self.assertEqual(text_b, VOICE_DRIFT_BRIDGE_MINIMAL_AMBIENT)
        self.assertEqual(len(calls), 1)

        # Mode C: off (zero LLM calls, empty text).
        text_c, src_c = await resolve_group_drift_bridge_text(
            VoiceIntentTier.EXPLICIT,
            policy=VoiceReplyPolicy(drift_bridge_mode="off"),
            prepared={"voice_drift_bridge_llm": kazusa_llm},
            speech="晚安",
        )
        self.assertEqual((text_c, src_c), ("", "off"))
        self.assertEqual(len(calls), 1)

    def test_conf_schema_registers_all_new_voice_v2_keys(self):
        schema_path = Path(__file__).resolve().parent.parent / "_conf_schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        voice_items = schema["voice_reply"]["items"]
        self.assertEqual(voice_items["drift_bridge_mode"]["default"], "persona_llm")
        self.assertEqual(voice_items["drift_bridge_mode"]["options"], ["persona_llm", "minimal", "off"])
        self.assertEqual(voice_items["group_ambient_max_stale_seconds"]["default"], 55)
        self.assertEqual(voice_items["stream_read_idle_timeout_seconds"]["default"], 20)

    async def test_mode_a_omits_tiny_max_tokens_for_thinking_providers_and_inherits_reasoning(self):
        class _FakeProvider:
            def __init__(self, *, model: str, provider_config: dict | None = None):
                self.model = model
                self.provider_config = provider_config or {}
                self.calls: list[dict] = []

            async def text_chat(
                self,
                prompt: str = "",
                system_prompt: str = "",
                temperature: float | None = None,
                max_tokens: int | None = None,
                reasoning_effort: str | None = None,
            ):
                self.calls.append(
                    {
                        "prompt": prompt,
                        "system_prompt": system_prompt,
                        "temperature": temperature,
                        "max_tokens": max_tokens,
                        "reasoning_effort": reasoning_effort,
                    }
                )
                return NS(completion_text="刚录好，听吧。")

        for model, cfg in (
            ("gemini-2.5-flash", {}),
            ("gemini-4-neon", {}),
            ("gpt-5-mini", {}),
            ("qwen3-32b", {}),
            ("glm-4.6", {}),
            ("deepseek-v4", {}),
            ("mimo-v2-flash", {}),
            ("claude-sonnet-4-6", {"anth_thinking_config": {"type": "adaptive"}}),
            ("custom-fast", {"reasoning_effort": "high"}),
        ):
            prov = _FakeProvider(model=model, provider_config=cfg)
            app = NS(host_context=NS(get_provider_by_id=lambda _pid: None, get_using_provider=lambda: prov))
            text, src = await resolve_group_drift_bridge_text(
                VoiceIntentTier.EXPLICIT,
                policy=VoiceReplyPolicy(drift_bridge_mode="persona_llm"),
                prepared={"voice_drift_persona_brief": "冷静温柔"},
                application=app,
                speech="晚安。",
            )
            self.assertEqual((text, src), ("刚录好，听吧。", "persona_llm"), f"model={model}")
            self.assertEqual(len(prov.calls), 1, f"model={model}")
            self.assertIsNone(prov.calls[0]["max_tokens"], f"thinking model={model} must omit tiny max_tokens")
            self.assertIsNone(prov.calls[0]["reasoning_effort"], f"model={model} must inherit provider reasoning")

        # Non-thinking provider (or explicitly disabled thinking) retains compact max_tokens=24.
        for model, cfg in (
            ("gpt-4o-mini", {}),
            ("gemini-2.5-flash", {"gm_thinking_config": {"thinking_budget": 0}}),
            ("custom-model", {"reasoning_effort": "off"}),
        ):
            prov = _FakeProvider(model=model, provider_config=cfg)
            app = NS(host_context=NS(get_provider_by_id=lambda _pid: None, get_using_provider=lambda: prov))
            text, src = await resolve_group_drift_bridge_text(
                VoiceIntentTier.AMBIENT,
                policy=VoiceReplyPolicy(drift_bridge_mode="persona_llm"),
                prepared={},
                application=app,
                speech="顺手录了一段。",
            )
            self.assertEqual((text, src), ("刚录好，听吧。", "persona_llm"), f"model={model}")
            self.assertEqual(prov.calls[0]["max_tokens"], 24, f"non-thinking model={model} keeps max_tokens=24")
            self.assertIsNone(prov.calls[0]["reasoning_effort"])


class Pillar4SelfSentTextMessageIdCaptureTests(unittest.IsolatedAsyncioTestCase):
    async def test_onebot_send_group_msg_captures_bot_self_text_message_id_for_bridge_anchor(self):
        policy = VoiceReplyPolicy(
            trigger_mode="always",
            generation_mode="model_tag",
            segment_mode="whole",
            drift_bridge_mode="minimal",
        )
        umo = "aiocqhttp:GroupMessage:717289083"
        onebot_calls: list[tuple[str, dict]] = []
        voice_or_bridge_chains: list[list] = []

        class _BaseEvent:
            async def send(self, _message):
                self._has_send_oper = True

        class _FakeOneBotEvent(_BaseEvent):
            def __init__(self):
                self.unified_msg_origin = umo
                self._extra = {}
                self._has_send_oper = False
                self.message_obj = NS(raw_message={"self_id": 10001})
                self.bot = NS(call_action=self._call_action)

            async def _call_action(self, action, **params):
                onebot_calls.append((action, params))
                return {"message_id": 99887766}

            async def _parse_onebot_json(self, chain):
                out = []
                for comp in getattr(chain, "chain", ()):
                    if isinstance(comp, Plain):
                        out.append({"type": "text", "data": {"text": comp.text}})
                    elif isinstance(comp, Reply):
                        out.append({"type": "reply", "data": {"id": comp.id}})
                return out

            def get_platform_name(self):
                return "aiocqhttp"

            def get_group_id(self):
                return "717289083"

            def get_extra(self, key, default=None):
                return self._extra.get(key, default)

            def set_extra(self, key, value):
                self._extra[key] = value

            async def send(self, message):
                # Mirrors AiocqhttpMessageEvent.send() returning None!
                voice_or_bridge_chains.append(list(getattr(message, "chain", ())))
                await super().send(message)
                return None

        ev = _FakeOneBotEvent()
        prepared = {
            "channel": "group",
            "event_id": "1635885830",
            "event_ref": "ref-kazusa-cos",
            "voice_reply_policy": policy,
            "context": NS(scope=NS(kind=NS(value="group"))),
            "native_input": NS(text="cos一下"),
        }
        prepare_core_reply_event(ev, prepared, authorize=_allow)
        core = ev.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        core["delivery_guard_active"] = True

        # 1. Send Kazusa's text reply through the guarded event.send wrapper.
        await ev.send(MessageChain(chain=[Plain("不过参考图模式又被拒了。")]))
        self.assertEqual(len(onebot_calls), 1)
        self.assertEqual(onebot_calls[0][0], "send_group_msg")
        self.assertEqual(onebot_calls[0][1]["group_id"], 717289083)
        self.assertEqual(core["_last_sent_text_msg_id"], "99887766")

        # 2. Now group drifts by 2+ messages while voice synthesizes -> [Reply] MUST quote 99887766, NOT 1635885830!
        async def renderer(_ctx, chunk, **_kw):
            record_group_chat_activity(umo)
            record_group_chat_activity(umo)
            return _fake_audio(chunk)

        with patch("astrbot_host.core_reply.QQ_RECORD_PART_PACE_SECONDS", 0.0):
            task = core["_dispatch_post_text_delivery"](
                voice_spec={
                    "visible_text": "不过参考图模式又被拒了。",
                    "spans": ((0, "また弾かれたか。"),),
                    "renderer": renderer,
                }
            )
            await asyncio.wait_for(task, 2.0)

        # Bridge text anchored on Kazusa's own sent text msg_id ("99887766"), NOT user's ("1635885830")!
        self.assertEqual(len(voice_or_bridge_chains), 2)
        self.assertIsInstance(voice_or_bridge_chains[0][0], Reply)
        self.assertEqual(voice_or_bridge_chains[0][0].id, "99887766")
        self.assertIsInstance(voice_or_bridge_chains[0][1], Plain)
        self.assertEqual(voice_or_bridge_chains[0][1].text, VOICE_DRIFT_BRIDGE_MINIMAL_AMBIENT)
        # And the Record clip was delivered cleanly right after.
        self.assertTrue(any(isinstance(c, Record) for c in voice_or_bridge_chains[1]))
        self.assertEqual(core["_voice_reply_diagnostics"][-1]["drift_bridge_anchor_id"], "99887766")

    async def test_self_echo_correlation_fallback_captures_bot_text_id_when_send_returns_none(self):
        umo = "aiocqhttp:GroupMessage:717289099"
        t0 = time.monotonic()
        self.assertTrue(
            record_bot_self_sent_message_id(
                umo, "echo-bot-555", text="不过参考图模式又被拒了。", now=t0 + 0.2
            )
        )
        matched = lookup_recent_bot_self_sent_message_id(
            umo, since_monotonic=t0, expected_text="不过参考图模式又被拒了。"
        )
        self.assertEqual(matched, "echo-bot-555")
