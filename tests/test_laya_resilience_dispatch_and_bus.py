"""Tests for unified Laya dispatch, circuit breaker, httpx pool, wiring fixes, bus, and Control Center APIs."""

from __future__ import annotations

import asyncio
import inspect
import json
import sqlite3
import threading
import time
import types
from pathlib import Path
from unittest.mock import AsyncMock, patch
from urllib.error import HTTPError, URLError

import pytest

from astrbot_host import laya_client
from astrbot_host.astrbot_decision_compat import _clamp_unit_float, _is_finite_unit_number
from astrbot_host.configuration_api import ConfigurationWebAPI
from astrbot_host.core_reply_closing import prepare_private_closing_decision_async
from astrbot_host.group_model_api import GroupModelWebAPI
from astrbot_host.laya_client import (
    LayaDecisionClient,
    close_laya_http_pool,
    get_laya_breaker_status,
    reset_laya_circuit_breakers,
    shutdown_laya_resources,
)
from astrbot_host.laya_dry_run import run_laya_dry_run
from astrbot_host.model_api import ModelWebAPI
from astrbot_host.multi_api import GROUP_OPTIONAL_UNAVAILABLE_SECTIONS
from astrbot_host.multi_session import MultiHostSession
from astrbot_host.private_semantic_debounce import LocalCompleteness, _laya_readiness
from astrbot_host.qq_pre_reply_reaction import _PICKER_TIMEOUT_SECONDS
from astrbot_host.turn_intent_router import _bundle_skip_reason
from companion_v2.conversation.multimodal_gate import _laya_service_enabled
from companion_v2.decision.client import LayaClientError
from companion_v2.decision.port import (
    LAYA_DECISION_PORT_ATTR,
    LayaDecisionPort,
    get_registered_laya_decision_port,
    register_laya_decision_port,
    unregister_laya_decision_port,
)
from companion_v2.decision.prompt import render_model_state, render_turn_completeness_state
from companion_v2.decision.service import (
    LayaDecisionService,
    flush_laya_ledger,
)
from companion_v2.decision.store import DEFAULTS, LayaSettingsStore, clear_laya_settings_cache
from companion_v2.decision.turn_intent_bundle import (
    TurnIntentBundle,
    compose_turn_intent_questions,
    render_turn_intent_state,
)
from companion_v2.foundation.outcome import Outcome
from companion_v2.qzone.hybrid_gate import QzoneHybridGate
from companion_v2.storage.runtime import StorageRuntime


class _Float32Scalar(float):
    """Lightweight float32-like numbers.Real scalar for numpy-free tests."""


@pytest.fixture(autouse=True)
def _isolate_laya_globals():
    reset_laya_circuit_breakers()
    clear_laya_settings_cache()
    laya_client._LOCAL_READY.clear()
    yield
    reset_laya_circuit_breakers()
    clear_laya_settings_cache()
    laya_client._LOCAL_READY.clear()
    asyncio.run(close_laya_http_pool())


def _answers_for_questions(questions: dict) -> dict:
    answers = {}
    for name, spec in questions.items():
        if isinstance(spec, dict):
            qtype = spec.get("type")
            criteria = spec.get("criteria") or {}
        else:
            qtype = getattr(spec, "type", None) or (
                "choice" if hasattr(spec, "criteria") else ("noul" if "Noul" in type(spec).__name__ else "score")
            )
            criteria = getattr(spec, "criteria", None) or {}
        if qtype == "choice" or criteria:
            keys = list(criteria.keys()) if isinstance(criteria, dict) and criteria else ["reply"]
            first_choice = keys[0]
            if len(keys) == 1:
                probs = {first_choice: 1.0}
                conf = 1.0
            else:
                rest = round(0.12 / (len(keys) - 1), 6)
                probs = {k: rest for k in keys[1:]}
                probs[first_choice] = round(1.0 - sum(probs.values()), 6)
                conf = probs[first_choice]
            answers[name] = {
                "type": "choice",
                "choice": first_choice,
                "answer_confidence": conf,
                "confidence": conf,
                "probabilities": probs,
            }
        elif qtype in {"noul", "boolean"}:
            answers[name] = {"type": "noul", "answer": True, "probability": 0.85}
        else:
            answers[name] = {"type": "score", "score": 0.72}
    return answers


class _FakeAstrBotContext:
    """Minimal AstrBot context stub implementing context.decision.ask and provider_manager."""

    def __init__(self, *, override_answers: dict | None = None):
        self.calls: list[dict] = []
        self._override = dict(override_answers or {})
        provider = types.SimpleNamespace(
            id="stub-provider",
            provider_config={"id": "stub-provider", "type": "custom_decision", "model": "stub-small"},
            meta=lambda: types.SimpleNamespace(id="stub-provider", model="stub-small", type="custom_decision"),
        )
        self.provider_manager = types.SimpleNamespace(
            decision_provider_insts=[provider],
            curr_decision_provider_inst=provider,
            curr_decision_provider_id="stub-provider",
        )
        self.decision = types.SimpleNamespace(ask=self._ask)

    async def _ask(self, questions, state, *, provider_id=None, **_kwargs):
        self.calls.append({"provider_id": provider_id, "questions": dict(questions), "state": state})
        answers = _answers_for_questions(questions)
        for k, v in self._override.items():
            if k in questions:
                answers[k] = v
        return answers


class _FakeHTTPResponse:
    def __init__(self, payload: dict, status: int = 200):
        self._raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.status = status
        self.status_code = status

    def read(self, limit=-1):
        return self._raw if limit < 0 else self._raw[:limit]

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


def _wire_response_for_mode(mode: str, req) -> _FakeHTTPResponse:
    body = json.loads(req.data.decode("utf-8"))
    if mode == "jev":
        inner = json.loads(body["messages"][0]["content"])
        answers = _answers_for_questions(inner["questions"])
        return _FakeHTTPResponse(
            {"choices": [{"message": {"content": json.dumps({"answers": answers}, ensure_ascii=False)}}]}
        )
    if mode == "workers_ai":
        answers = _answers_for_questions(body["input"]["questions"])
        return _FakeHTTPResponse({"success": True, "result": {"answers": answers}})
    if mode == "gemini_decision":
        answers = _answers_for_questions(body["questions"])
        return _FakeHTTPResponse({"answers": answers})
    answers = _answers_for_questions(body["questions"])
    return _FakeHTTPResponse({"answers": answers})


# ---------------------------------------------------------------------------
# 1. Unified _invoke across all 6 modes & all 11+ decision methods in astrbot
# ---------------------------------------------------------------------------


def test_unified_invoke_supports_all_six_modes(monkeypatch):
    seen_modes: list[str] = []

    # 1. local
    monkeypatch.setattr(laya_client, "_require_cuda", lambda: None)
    monkeypatch.setattr(
        laya_client,
        "_local_predict",
        lambda state, questions, **_kw: (seen_modes.append("local"), {"answers": _answers_for_questions(questions)})[1],
    )
    local_client = LayaDecisionClient(mode="local")
    res_local = asyncio.run(local_client.classify_passive_posture({"scope_kind": "private", "user_text": "哈哈"}))
    assert res_local in {"casual_banter", "emotional_comfort", "practical_task", "brief_ack"}

    # 2. remote, 3. jev, 4. workers_ai, 5. gemini_decision (via urllib stub)
    for mode, extra in [
        ("remote", {"endpoint": "https://remote.example/v1/predict"}),
        ("jev", {"endpoint": "https://jev.example/v1/decision", "api_key": "tok"}),
        ("workers_ai", {"endpoint": "https://api.cloudflare.com/client/v4/accounts/testacct123/ai/run", "api_key": "tok"}),
        ("gemini_decision", {"api_key": "gem-key"}),
    ]:
        def _fake_urlopen(req, timeout=0, _mode=mode):
            seen_modes.append(_mode)
            return _wire_response_for_mode(_mode, req)

        monkeypatch.setattr(laya_client, "urlopen", _fake_urlopen)
        c = LayaDecisionClient(mode=mode, **extra)
        posture = asyncio.run(c.classify_passive_posture({"scope_kind": "private", "user_text": "今天好累"}))
        assert posture in {"casual_banter", "emotional_comfort", "practical_task", "brief_ack"}

    # 6. astrbot
    ctx = _FakeAstrBotContext()
    a_client = LayaDecisionClient(mode="astrbot", astrbot_context=ctx, astrbot_provider_id="stub-provider")
    a_posture = asyncio.run(a_client.classify_passive_posture({"scope_kind": "private", "user_text": "你好"}))
    assert a_posture in {"casual_banter", "emotional_comfort", "practical_task", "brief_ack"}
    assert len(ctx.calls) == 1
    assert set(seen_modes) == {"local", "remote", "jev", "workers_ai", "gemini_decision"}


def test_all_eleven_decision_methods_work_in_astrbot_mode():
    """Verify all 11+ LayaDecisionClient methods run cleanly under mode=='astrbot' without ValueError."""
    ctx = _FakeAstrBotContext()
    client = LayaDecisionClient(mode="astrbot", astrbot_context=ctx, astrbot_provider_id="stub-provider")

    async def _run_all():
        dec = await client.decide({"scope_kind": "private", "message_kind": "text", "user_text": "你好呀"})
        assert dec.action in {"reply", "wait", "silent", "clarify"}

        inter = await client.classify_intervention(
            {
                "scope_kind": "private",
                "user_text": "刚才说到哪了",
                "allowed_domains": ["state", "calendar"],
                "recent_dialogue": "用户: 你好",
            }
        )
        assert isinstance(inter, str) and inter

        tc = await client.classify_turn_completeness({"scope_kind": "private", "user_text": "明天几点见面？"})
        assert tc in {"complete", "unfinished", "uncertain"}

        # Previously missing mode == "astrbot" (6 methods):
        mg = await client.classify_multimodal_gate(
            {"scope_kind": "private", "user_text": "看看这张图"}, question_key="sticker_appropriate"
        )
        assert isinstance(mg, str) and mg

        pp = await client.classify_passive_posture({"scope_kind": "private", "user_text": "今天好开心"})
        assert pp in {"casual_banter", "emotional_comfort", "practical_task", "brief_ack"}

        pa = await client.classify_poke_action({"scope_kind": "private", "actor_name": "小明", "poke_text": "拍了拍你"})
        assert pa in {"ignore", "poke_back_only", "reply_only", "reply_and_poke_back"}

        pcg = await client.classify_poke_context_gate(
            {"scope_kind": "private", "recent_context": "刚聊完晚饭，用户拍了拍你"}
        )
        assert isinstance(pcg, bool)

        ch = await client.classify_choice(
            "mood_head",
            {"type": "choice", "instructions": "选一个", "criteria": {"yes": "是", "no": "否"}},
            "用户说太好了",
            allowed_choices=("yes", "no"),
        )
        assert ch in {"yes", "no"}

        sd = await client.classify_state_delta(
            {"scope_kind": "private", "dialogue": [{"speaker": "user", "text": "我换新工作了"}], "previous_state": {"mood": "calm"}}
        )
        assert sd in {"yes", "no"}

        qg = await client.classify_qzone_gate(
            "post_worthy",
            {"user_text": "今天去公园了"},
        )
        assert isinstance(qg, str) and qg

        dsh = await client.classify_dsh_task({"task": "demo", "evidence": "pytest passed"})
        assert isinstance(dsh, dict) and "completion" in dsh

        cq = await client.classify_questions(
            "用户说晚安了",
            {"closing": {"type": "choice", "instructions": "是否结束", "criteria": {"yes": "是", "no": "否"}}},
            raw_state=True,
        )
        assert cq["answers"]["closing"]["choice"] in {"yes", "no"}

    asyncio.run(_run_all())
    assert len(ctx.calls) >= 12


# ---------------------------------------------------------------------------
# 2. noul parsing, float32 / 1e-9 tolerance, raw_state=True & render_model_state
# ---------------------------------------------------------------------------


def test_noul_parsing_distinguishes_confidence_vs_probability():
    parsed_false = laya_client._validate_noul_answer(
        {"type": "noul", "answer": False, "confidence": 0.92}, head="poke_context_gate"
    )
    assert parsed_false["value"] is False
    assert abs(parsed_false["probability"] - 0.08) < 1e-6

    parsed_prob = laya_client._validate_noul_answer(
        {"type": "noul", "answer": False, "probability": 0.15}, head="poke_context_gate"
    )
    assert parsed_prob["value"] is False
    assert abs(parsed_prob["probability"] - 0.15) < 1e-6

    obj = types.SimpleNamespace(value=True, probabilities={"true": _Float32Scalar(1.0 + 5e-10), "false": 0.0})
    parsed_obj = laya_client._validate_noul_answer(obj, head="poke_context_gate")
    assert parsed_obj["value"] is True
    assert parsed_obj["probability"] == 1.0


def test_float32_and_unit_boundary_tolerance():
    assert _is_finite_unit_number(_Float32Scalar(-5e-10)) is True
    assert _is_finite_unit_number(_Float32Scalar(1.0 + 5e-10)) is True
    assert _is_finite_unit_number(_Float32Scalar(0.5)) is True
    assert _is_finite_unit_number(1.01) is False
    assert _is_finite_unit_number(-0.01) is False
    assert _is_finite_unit_number(True) is False
    assert _clamp_unit_float(_Float32Scalar(-5e-10)) == 0.0
    assert _clamp_unit_float(_Float32Scalar(1.0 + 5e-10)) == 1.0

    validated_choice = laya_client._validate_choice_answer_float32_safe(
        {"choice": "reply", "probabilities": {"reply": _Float32Scalar(1.0 + 4e-10), "silent": _Float32Scalar(-2e-10)}},
        head="action",
        allowed_choices={"reply", "silent"},
    )
    assert validated_choice["choice"] == "reply"
    assert validated_choice["probabilities"]["reply"] == 1.0
    assert validated_choice["probabilities"]["silent"] == 0.0

    validated_score = laya_client._validate_score_answer_float32_safe(
        {"type": "score", "score": _Float32Scalar(1.0 + 5e-10)}, head="urgency"
    )
    assert validated_score["score"] == 1.0


def test_render_model_state_preserves_state_delta_and_turn_completeness_fields():
    state_delta_payload = json.dumps(
        {
            "facts": {
                "scope_kind": "private",
                "dialogue": [{"speaker": "user", "text": "我下周去杭州出差"}],
                "previous_state": {"location": "上海"},
            },
            "decision_fields": ["state_delta_present"],
        },
        ensure_ascii=False,
    )
    rendered_delta = render_model_state(state_delta_payload)
    assert "我下周去杭州出差" in rendered_delta
    assert "上海" in rendered_delta

    tc_facts = {
        "scope_kind": "private",
        "user_text": "等一下我发张图",
        "recent_dialogue": [{"speaker": "user", "text": "你在吗"}],
        "elapsed_ms": 1850,
        "attachment_kinds": ["image"],
        "deferral_cue": "等一下",
    }
    rendered_tc = render_turn_completeness_state(tc_facts)
    assert "你在吗" in rendered_tc
    assert "1850" in rendered_tc
    assert "image" in rendered_tc
    assert "等一下" in rendered_tc

    rendered_via_model_state = render_model_state(
        json.dumps({"facts": tc_facts, "decision_fields": ["turn_state"]}, ensure_ascii=False)
    )
    assert "你在吗" in rendered_via_model_state
    assert "1850" in rendered_via_model_state
    assert "image" in rendered_via_model_state
    assert "等一下" in rendered_via_model_state


def test_classify_questions_raw_state_true_preserves_five_heads_in_local_mode(monkeypatch):
    seen_states: list[str] = []
    monkeypatch.setattr(laya_client, "_require_cuda", lambda: None)

    def _fake_local_predict(state, questions, *, local_model_path="", raw_state=False):
        assert raw_state is True
        seen_states.append(state)
        return {"answers": _answers_for_questions(questions)}

    monkeypatch.setattr(laya_client, "_local_predict", _fake_local_predict)
    client = LayaDecisionClient(mode="local")
    raw_heads = [
        ("harassment_triage", "原样文本-骚扰研判-dialogue: 不要再发了"),
        ("proactive_judge_triage", "原样文本-主动问候研判-idle_hours: 14"),
        ("private_closing_intent", "原样文本-私聊收尾-last_turn: 晚安啦"),
        ("followup_relation", "原样文本-追问关联-prev: 周末安排"),
        ("group_repeat_worthy", "原样文本-群聊复读-streak: 3次玩梗"),
    ]
    for head, raw_text in raw_heads:
        res = asyncio.run(
            client.classify_questions(
                raw_text,
                {head: {"type": "choice", "instructions": "判断", "criteria": {"yes": "是", "no": "否"}}},
                raw_state=True,
            )
        )
        assert res["answers"][head]["choice"] in {"yes", "no"}
    assert seen_states == [raw_text for _, raw_text in raw_heads]


def test_local_require_cuda_runs_off_event_loop_thread(monkeypatch):
    main_tid = threading.get_ident()
    cuda_tids: list[int] = []

    def _track_cuda():
        cuda_tids.append(threading.get_ident())

    monkeypatch.setattr(laya_client, "_require_cuda", _track_cuda)
    monkeypatch.setattr(
        laya_client,
        "_local_predict",
        lambda state, questions, **_kw: {"answers": _answers_for_questions(questions)},
    )
    client = LayaDecisionClient(mode="local")
    asyncio.run(client.classify_passive_posture({"scope_kind": "private", "user_text": "在吗"}))
    assert len(cuda_tids) == 1
    assert cuda_tids[0] != main_tid


# ---------------------------------------------------------------------------
# 3. ONNX close & per-session bounded concurrency + readiness
# ---------------------------------------------------------------------------


def test_local_completeness_close_releases_session_and_per_session_concurrency(tmp_path, monkeypatch):
    closed_flag = {"closed": False}

    class _FakeSession:
        def close(self):
            closed_flag["closed"] = True

    fake_bundle = (object(), _FakeSession())
    monkeypatch.setattr(LocalCompleteness, "load", lambda self: fake_bundle)
    monkeypatch.setattr(LocalCompleteness, "predict", lambda self, text: (time.sleep(0.03), 0.91)[1])

    async def _run():
        lc = LocalCompleteness({"model_dir": str(tmp_path.resolve())})
        await lc.model
        r1, r2 = await asyncio.gather(
            lc.score("第一会话消息", 2.0, session_key="session-A"),
            lc.score("第二会话消息", 2.0, session_key="session-B"),
        )
        assert r1 == 0.91 and r2 == 0.91
        lc.close()
        assert lc.closed is True
        assert lc._loaded_bundle is None
        assert closed_flag["closed"] is True

    asyncio.run(_run())


def test_readiness_treats_astrbot_and_default_gemini_as_ready(tmp_path):
    store = LayaSettingsStore(tmp_path, "private", "role-ready")
    for mode in ("astrbot", "gemini_decision"):
        store.update(store.raw()["revision"], {"enabled": True, "mode": mode, "endpoint": ""})
        service = LayaDecisionService(store, client_factory=LayaDecisionClient)
        assert _laya_readiness(tmp_path)["ready"] is True
        assert _laya_service_enabled(service) is True


# ---------------------------------------------------------------------------
# 4. Pooled httpx.AsyncClient, urllib fallback, and 3-state circuit breaker
# ---------------------------------------------------------------------------


def test_httpx_pool_reuses_client_and_falls_back_to_urllib(monkeypatch):
    created_clients: list[object] = []
    post_calls: list[str] = []

    class _FakeAsyncClient:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            self.is_closed = False
            created_clients.append(self)

        def stream(self, method, url, *, content=None, headers=None, timeout=None):
            post_calls.append(url)
            body = json.loads(content.decode("utf-8"))
            payload = json.dumps({"answers": _answers_for_questions(body["questions"])}).encode("utf-8")

            class _Resp:
                status_code = 200
                reason_phrase = "OK"

                async def __aenter__(self):
                    return self

                async def __aexit__(self, *_args):
                    return False

                async def aiter_bytes(self):
                    yield payload

                async def aread(self):
                    return payload

            return _Resp()

        async def aclose(self):
            self.is_closed = True

    fake_httpx = types.SimpleNamespace(
        AsyncClient=_FakeAsyncClient,
        Limits=lambda **kw: kw,
        Timeout=lambda *a, **kw: (a, kw),
        TimeoutException=TimeoutError,
        HTTPError=OSError,
    )
    monkeypatch.setattr(laya_client, "_httpx", fake_httpx)

    async def _exercise_pool():
        client = LayaDecisionClient(mode="remote", endpoint="https://pool.example/v1/predict")
        await client.classify_passive_posture({"scope_kind": "private", "user_text": "第一句"})
        await client.classify_passive_posture({"scope_kind": "private", "user_text": "第二句"})
        assert len(created_clients) == 1
        assert len(post_calls) == 2
        await shutdown_laya_resources()
        assert created_clients[0].is_closed is True

    asyncio.run(_exercise_pool())

    monkeypatch.setattr(laya_client, "_httpx", None)
    urllib_hits: list[str] = []

    def _fallback_urlopen(req, timeout=0):
        urllib_hits.append(req.full_url)
        return _wire_response_for_mode("remote", req)

    monkeypatch.setattr(laya_client, "urlopen", _fallback_urlopen)
    c_fallback = LayaDecisionClient(mode="remote", endpoint="https://fallback.example/v1/predict")
    asyncio.run(c_fallback.classify_passive_posture({"scope_kind": "private", "user_text": "测试回退"}))
    assert len(urllib_hits) == 1


def test_circuit_breaker_backoff_auth_trip_half_open_and_save_reset(tmp_path, monkeypatch):
    clock = {"t": 1000.0}
    monkeypatch.setattr(laya_client, "monotonic", lambda: clock["t"])

    network_calls = {"count": 0}
    mode_state = {"fail": True}

    def _flaky_urlopen(req, timeout=0):
        network_calls["count"] += 1
        if mode_state["fail"]:
            raise URLError("connection refused")
        return _wire_response_for_mode("remote", req)

    monkeypatch.setattr(laya_client, "urlopen", _flaky_urlopen)
    endpoint = "https://breaker-transient.example/v1/predict"
    client = LayaDecisionClient(mode="remote", endpoint=endpoint)

    for _ in range(3):
        with pytest.raises(LayaClientError):
            asyncio.run(client.classify_passive_posture({"scope_kind": "private", "user_text": "hello"}))
    assert network_calls["count"] == 3

    snap1 = get_laya_breaker_status(mode="remote", endpoint=endpoint)
    assert snap1["state"] == "open"
    assert snap1["consecutive_failures"] == 3
    assert 14.0 <= snap1["cooldown_remaining_seconds"] <= 15.0

    # Immediate call while open fails fast without touching network
    t0 = time.perf_counter()
    with pytest.raises(LayaClientError) as err_open:
        asyncio.run(client.classify_passive_posture({"scope_kind": "private", "user_text": "blocked"}))
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert err_open.value.code == "laya_circuit_open"
    assert network_calls["count"] == 3
    assert elapsed_ms < 50.0

    # Advance past 15s -> half_open; probe fails -> escalates cooldown to 30s
    clock["t"] += 16.0
    with pytest.raises(LayaClientError):
        asyncio.run(client.classify_passive_posture({"scope_kind": "private", "user_text": "probe1"}))
    assert network_calls["count"] == 4
    snap2 = get_laya_breaker_status(mode="remote", endpoint=endpoint)
    assert snap2["state"] == "open"
    assert 29.0 <= snap2["cooldown_remaining_seconds"] <= 30.0

    # Advance past 30s -> half_open; probe fails -> escalates to 60s
    clock["t"] += 31.0
    with pytest.raises(LayaClientError):
        asyncio.run(client.classify_passive_posture({"scope_kind": "private", "user_text": "probe2"}))
    snap3 = get_laya_breaker_status(mode="remote", endpoint=endpoint)
    assert 59.0 <= snap3["cooldown_remaining_seconds"] <= 60.0

    # Advance past 60s -> half_open; probe succeeds -> closed
    clock["t"] += 61.0
    mode_state["fail"] = False
    res = asyncio.run(client.classify_passive_posture({"scope_kind": "private", "user_text": "recovered"}))
    assert res in {"casual_banter", "emotional_comfort", "practical_task", "brief_ack"}
    snap4 = get_laya_breaker_status(mode="remote", endpoint=endpoint)
    assert snap4["state"] == "closed"
    assert snap4["consecutive_failures"] == 0

    # Single 401 auth failure trips breaker immediately; service.save() resets it
    def _auth_fail_urlopen(req, timeout=0):
        raise HTTPError(req.full_url, 401, "Unauthorized", hdrs=None, fp=None)

    monkeypatch.setattr(laya_client, "urlopen", _auth_fail_urlopen)
    auth_endpoint = "https://breaker-auth.example/v1/predict"
    auth_client = LayaDecisionClient(mode="remote", endpoint=auth_endpoint)
    with pytest.raises(LayaClientError):
        asyncio.run(auth_client.classify_passive_posture({"scope_kind": "private", "user_text": "auth"}))
    auth_snap = get_laya_breaker_status(mode="remote", endpoint=auth_endpoint)
    assert auth_snap["state"] == "open"

    store = LayaSettingsStore(tmp_path, "private", "breaker-save")
    svc = LayaDecisionService(store, client_factory=LayaDecisionClient)
    svc.save(store.raw()["revision"], {"enabled": True, "mode": "remote", "endpoint": auth_endpoint})
    after_save = get_laya_breaker_status(mode="remote", endpoint=auth_endpoint)
    assert after_save["state"] == "closed"


# ---------------------------------------------------------------------------
# 5. Settings mtime cache, bounded off-loop ledger writer, logical_mode & telemetry
# ---------------------------------------------------------------------------


def test_settings_store_raw_caches_by_mtime_and_refreshes_on_update(tmp_path, monkeypatch):
    store = LayaSettingsStore(tmp_path, "private", "cache-role")
    assert DEFAULTS["turn_intent_bundle_enabled"] is True
    store.update(store.raw()["revision"], {"enabled": True, "mode": "astrbot"})
    clear_laya_settings_cache()

    read_calls = {"count": 0}
    orig_read_text = Path.read_text

    def _counting_read_text(self, *args, **kwargs):
        if self == store.path:
            read_calls["count"] += 1
        return orig_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", _counting_read_text)
    first = store.raw()
    second = store.raw()
    third = store.raw()
    assert first["enabled"] is True
    assert second == first == third
    assert read_calls["count"] == 1

    store.update(first["revision"], {"enabled": False})
    assert store.raw()["enabled"] is False


def test_ledger_offloop_flush_logical_mode_only_fields_classify_choice_and_health_24h(tmp_path, monkeypatch):
    store = LayaSettingsStore(tmp_path, "private", "telemetry-role")
    store.update(
        store.raw()["revision"],
        {
            "enabled": True,
            "mode": "workers_ai",
            "endpoint": "https://api.cloudflare.com/client/v4/accounts/testacct123/ai/run",
            "api_key": "tok",
            "decision_fields": {"action": True, "reply_form": False},
        },
    )
    runtime = StorageRuntime.open(data_root=tmp_path / "rt", installation_id="laya-telemetry-test")
    try:
        monkeypatch.setattr(
            laya_client,
            "urlopen",
            lambda req, timeout=0: _wire_response_for_mode("workers_ai", req),
        )
        svc = LayaDecisionService(
            store, runtime=runtime, origin_key="telemetry-origin", client_factory=LayaDecisionClient
        )
        asyncio.run(svc.decide({"scope_kind": "private", "message_kind": "text", "user_text": "你好"}))
        asyncio.run(
            svc.classify_choice(
                "custom_head",
                {"type": "choice", "instructions": "选一个", "criteria": {"yes": "是", "no": "否"}},
                "测试",
                allowed_choices=("yes", "no"),
                logical_source="custom_choice_test",
            )
        )
        flush_laya_ledger(runtime)

        recent = svc.recent(limit=10)
        events = recent["events"]
        assert len(events) >= 2
        assert all(ev["mode"] == "workers_ai" for ev in events)
        decide_ev = next(ev for ev in events if ev["source"] == "conversation")
        assert decide_ev["enabled_fields"].get("reply_form") is False
        choice_ev = next(ev for ev in events if ev["source"] == "custom_choice_test")
        assert choice_ev["status"] == "ok"

        status = svc.status()
        assert "supports_multimodal" in status and isinstance(status["supports_multimodal"], bool)
        assert "onnx_available" in status and isinstance(status["onnx_available"], bool)
        assert status["endpoint_configured"] is True
        assert status["turn_intent_bundle_enabled"] is True
        assert status["breaker"]["state"] == "closed"
        h24 = status["health_24h"]
        assert h24["window_hours"] == 24
        assert h24["total_calls"] >= 2
        assert h24["ok_calls"] >= 2
        assert h24["error_rate"] == 0.0
        assert isinstance(h24["p50_ms"], (int, float))
        assert isinstance(h24["p95_ms"], (int, float))
        assert len(h24["top_modules"]) >= 1
    finally:
        flush_laya_ledger(runtime)
        runtime.close()


# ---------------------------------------------------------------------------
# 6. Wiring fixes: TurnIntentBundle, closing dedup, pokes, qzone batch_id,
#    qq_pre_reply_reaction timeout, multi_session interject
# ---------------------------------------------------------------------------


def test_wiring_fixes_bundle_closing_pokes_qzone_and_reaction_timeout():
    # A. quoted_bot_message=True must NOT skip TurnIntentBundle construction
    assert _bundle_skip_reason({"user_text": "你刚才说的是什么", "quoted_bot_message": True}) is None

    # B. render_turn_intent_state preserves group address_context, speaker_id, recent_bot_send_returns
    qs = compose_turn_intent_questions(scope_kind="group")
    rendered = render_turn_intent_state(
        {
            "scope_kind": "group",
            "user_text": "同意！",
            "address_context": "group_addressed_directly",
            "speaker_id": "member_alice",
            "recent_bot_send_returns": [{"seconds_ago": 8, "text": "好的我记下了"}],
        },
        qs,
    )
    assert "group_addressed_directly" in rendered
    assert "member_alice" in rendered
    assert "好的我记下了" in rendered

    # C. core_reply_closing skips redundant 2nd Laya call when TurnIntentBundle already evaluated private_closing_intent
    bundle = TurnIntentBundle(
        source="laya_bundle",
        private_closing_intent="continue",
        evaluated_heads=("private_closing_intent",),
    )

    class _ForbidSecondCallService:
        async def classify_questions(self, *_args, **_kwargs):
            raise AssertionError("Should not invoke a second Laya call when bundle already evaluated closing")

    prepared = {"laya_turn_bundle": bundle, "text": "晚安啦先不聊了", "channel": "private"}
    fake_event = types.SimpleNamespace(message_str="晚安啦先不聊了", message_obj=types.SimpleNamespace(message=[]))
    with patch(
        "astrbot_host.core_reply_closing.prepare_private_closing_decision",
        return_value={
            "status": "ok",
            "suppress_reply": False,
            "reason": "laya_bundle_continue",
            "last_assistant_closing": True,
            "prior_user_closing": False,
        },
    ):
        res = asyncio.run(
            prepare_private_closing_decision_async(
                fake_event,
                prepared,
                application=None,
                laya_service=_ForbidSecondCallService(),
            )
        )
        assert res["suppress_reply"] is False
        assert res["reason"] == "laya_bundle_continue"

    # D. qq_pre_reply_reaction default timeout raised to 1.5s
    assert _PICKER_TIMEOUT_SECONDS == 1.5


def test_qzone_hybrid_gate_generates_unique_batch_id_per_run():
    seen_refs: list[str] = []

    class _CaptureService:
        def set_trace(self, *, event_ref=None, source=None):
            if event_ref:
                seen_refs.append(str(event_ref))

        async def classify_qzone_gate(self, kind, facts, **kwargs):
            return {"status": "ok", "choice": "post"}

    svc = _CaptureService()
    gate = QzoneHybridGate(laya_resolver=lambda _ctx: svc)
    r1 = asyncio.run(gate.check_post_worthy(context=None, settings={"qzone_gate_engine": "auto_jev"}, diaries=("今天散步",)))
    r2 = asyncio.run(gate.check_post_worthy(context=None, settings={"qzone_gate_engine": "auto_jev"}, diaries=("今天散步",)))
    assert r1.choice == "post" and r2.choice == "post"
    assert len(seen_refs) == 2
    assert seen_refs[0] != seen_refs[1]
    assert seen_refs[0].startswith("qzone-post_worthy-")


def test_review_group_candidate_accepts_interject_and_pokes_sets_trace_sources():
    from astrbot_host import pokes

    src = inspect.getsource(MultiHostSession)
    assert '"interject"' in src or "'interject'" in src

    pokes_src = inspect.getsource(pokes)
    assert "poke_action" in pokes_src
    assert "poke_context_gate" in pokes_src


# ---------------------------------------------------------------------------
# 7. Cross-plugin LayaDecisionPort bus
# ---------------------------------------------------------------------------


def test_laya_decision_port_registration_ask_boolean_and_circuit_fail_open(tmp_path):
    store = LayaSettingsStore(tmp_path, "private", "port-role")
    store.update(
        store.raw()["revision"],
        {"enabled": True, "mode": "astrbot", "astrbot_provider_id": "stub-provider", "api_key": "super-secret"},
    )
    ctx = _FakeAstrBotContext()
    service = LayaDecisionService(store, client_factory=LayaDecisionClient, astrbot_context=ctx)
    host_context = types.SimpleNamespace()

    port = register_laya_decision_port(LayaDecisionPort(lambda: service), host_context=host_context)
    try:
        assert getattr(host_context, LAYA_DECISION_PORT_ATTR) is port
        assert get_registered_laya_decision_port(host_context) is port
        assert get_registered_laya_decision_port() is port
        assert port.is_ready() is True
        assert port.breaker_state()["state"] == "closed"

        st = port.status()
        assert "api_key" not in st
        assert st["enabled"] is True

        ans = asyncio.run(
            port.ask_boolean(
                "needs_followup",
                "判断这句话是否需要后续提醒。",
                "用户: 记得今晚八点提醒我吃药",
                logical_source="sibling_plugin_test",
                timeout_seconds=2.0,
            )
        )
        assert ans["status"] == "ok"
        assert isinstance(ans["answer"], bool)
        assert ans["mode"] == "astrbot"
        assert isinstance(ans["elapsed_ms"], int)

        fake_open_service = types.SimpleNamespace(
            status=lambda: {"enabled": True, "mode": "remote", "endpoint_configured": True, "breaker": {"state": "open"}},
            breaker_state=lambda: {
                "state": "open",
                "cooldown_remaining_seconds": 12.0,
                "consecutive_failures": 3,
                "last_error_code": "laya_inference_timeout",
            },
        )
        open_port = LayaDecisionPort(lambda: fake_open_service)
        assert open_port.is_ready() is False
        skipped = asyncio.run(open_port.ask_boolean("q", "instr", "state"))
        assert skipped == {"status": "skipped", "answer": None, "reason": "laya_circuit_open"}
    finally:
        unregister_laya_decision_port(host_context=host_context)
        assert not hasattr(host_context, LAYA_DECISION_PORT_ATTR)
        assert get_registered_laya_decision_port() is None


# ---------------------------------------------------------------------------
# 8. Dry-run sandbox (private + group routes, 0 DB writes) & group config_api
# ---------------------------------------------------------------------------


def test_dry_run_sandbox_zero_db_writes_and_bundle_comparison(tmp_path):
    store = LayaSettingsStore(tmp_path, "private", "dryrun-role")
    store.update(
        store.raw()["revision"],
        {"enabled": True, "mode": "astrbot", "astrbot_provider_id": "stub-provider"},
    )
    runtime = StorageRuntime.open(data_root=tmp_path / "rt", installation_id="dryrun-zero-writes")
    ctx = _FakeAstrBotContext()

    try:
        def _count_events() -> int:
            with sqlite3.connect(runtime.database_path) as conn:
                tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if "laya_decision_events" not in tables:
                    return 0
                return int(conn.execute("SELECT COUNT(*) FROM laya_decision_events").fetchone()[0])

        before = _count_events()
        result_priv = asyncio.run(
            run_laya_dry_run(
                store,
                text="明天一起吃晚饭吗？",
                scope_kind="private",
                compare_bundle=True,
                client_factory=LayaDecisionClient,
                astrbot_context=ctx,
            )
        )
        result_grp = asyncio.run(
            run_laya_dry_run(
                store,
                text="哈哈哈+1我也这么觉得",
                scope_kind="group",
                compare_bundle=False,
                client_factory=LayaDecisionClient,
                astrbot_context=ctx,
            )
        )
        flush_laya_ledger(runtime)
        after = _count_events()
        assert after == before == 0

        for res, expected_scope in ((result_priv, "private"), (result_grp, "group")):
            assert res["scope_kind"] == expected_scope
            assert res["mode"] == "astrbot"
            assert res["enabled"] is True
            assert isinstance(res["total_latency_ms"], int)
            assert len(res["modules"]) >= 5
            for card in res["modules"]:
                for key in (
                    "module",
                    "label",
                    "verdict",
                    "tone",
                    "summary",
                    "confidence",
                    "latency_ms",
                    "engine",
                    "fallback_reason",
                    "skipped_reason",
                ):
                    assert key in card

        cmp_data = result_priv["bundle_comparison"]
        assert cmp_data is not None
        assert cmp_data["bundled"]["calls"] == 1
        assert cmp_data["split"]["calls"] >= 2
        assert cmp_data["saved_calls"] >= 1
        assert result_grp["bundle_comparison"] is None
        # Private dry-run must include private_reply_decision aligned with real runtime fast-path
        priv_by_mod = {card["module"]: card for card in result_priv["modules"]}
        assert "private_reply_decision" in priv_by_mod
        assert priv_by_mod["private_reply_decision"]["verdict"] == "reply"
        assert priv_by_mod["private_reply_decision"]["engine"] == "rules"
        assert "private_reply_decision" not in {card["module"] for card in result_grp["modules"]}

        # Non-question private utterance exercises Laya path for private_reply_decision
        result_ack = asyncio.run(
            run_laya_dry_run(
                store,
                text="嗯嗯",
                scope_kind="private",
                compare_bundle=False,
                client_factory=LayaDecisionClient,
                astrbot_context=ctx,
            )
        )
        ack_card = {card["module"]: card for card in result_ack["modules"]}["private_reply_decision"]
        assert ack_card["engine"] == "laya"
        assert ack_card["verdict"] in {"reply", "wait", "silent"}
        flush_laya_ledger(runtime)
        assert _count_events() == 0
    finally:
        runtime.close()


def test_model_and_group_model_api_expose_laya_dry_run_route(tmp_path):
    store = LayaSettingsStore(tmp_path, "private", "api-role")
    store.update(store.raw()["revision"], {"enabled": True, "mode": "astrbot", "astrbot_provider_id": "stub-provider"})
    ctx = _FakeAstrBotContext()

    controller = types.SimpleNamespace(
        data_root=tmp_path,
        context=ctx,
        _control_lock=asyncio.Lock(),
        _terminated=False,
        session=None,
        last_session=None,
        runtime=None,
        config={},
    )

    model_api = ModelWebAPI(controller)
    model_routes = {path: methods for path, _, methods, _ in model_api.routes()}
    assert any(path.endswith("/laya/dry-run") and methods == ["POST"] for path, methods in model_routes.items())
    model_api._run_authorized_read = AsyncMock(return_value=(store, "private"))

    req_body = json.dumps({"text": "今天天气不错", "scope_kind": "private", "compare_bundle": False}).encode("utf-8")
    with patch(
        "astrbot_host.model_api.request",
        types.SimpleNamespace(username="admin", query={}, body=AsyncMock(return_value=req_body)),
    ):
        m_resp = asyncio.run(model_api.laya_dry_run())
    assert m_resp["status"] == "ok"
    assert m_resp["data"]["scope_kind"] == "private"
    assert len(m_resp["data"]["modules"]) >= 5

    group_api = GroupModelWebAPI(controller, "group-a", "api-role")
    group_routes = {path: methods for path, _, methods, _ in group_api.routes("/group/model")}
    assert group_routes["/group/model/laya/dry-run"] == ["POST"]
    group_api._prepare = AsyncMock(
        return_value=("admin", types.SimpleNamespace(authorize=lambda _op: Outcome.success(True)), "api-role")
    )
    g_body = json.dumps({"text": "大家晚上玩什么", "scope_kind": "group"}).encode("utf-8")
    with patch(
        "astrbot_host.group_model_api.request",
        types.SimpleNamespace(username="admin", query={}, body=AsyncMock(return_value=g_body)),
    ):
        g_resp = asyncio.run(group_api.laya_dry_run())
    assert g_resp["status"] == "ok"
    assert g_resp["data"]["scope_kind"] == "group"
    assert len(g_resp["data"]["modules"]) >= 5


def test_group_only_config_api_accepts_optional_unavailable_sections():
    dummy_controller = types.SimpleNamespace(target_id="group-only-target")
    api = ConfigurationWebAPI(
        dummy_controller,
        allowed_sections=("library",),
        optional_unavailable_sections=GROUP_OPTIONAL_UNAVAILABLE_SECTIONS,
    )
    requested = api._requested({"sections": "qzone,group_participation,image_review"})
    assert requested == ("qzone", "group_participation", "image_review")
    sections, errors = api._read_sections_sync(
        app=types.SimpleNamespace(runtime=None),
        context=types.SimpleNamespace(key="group:1"),
        operator=types.SimpleNamespace(subject=types.SimpleNamespace(subject_id="admin")),
        requested=requested,
    )
    assert errors == {}
    for name in ("qzone", "group_participation", "image_review"):
        assert sections[name] == {
            "section": name,
            "available": False,
            "disabled": True,
            "reason": "group_only_role_unavailable",
            "settings": {},
            "edit_token": "",
        }


def test_half_open_allows_only_single_concurrent_probe(monkeypatch):
    clock = {"t": 2000.0}
    monkeypatch.setattr(laya_client, "monotonic", lambda: clock["t"])

    entered = threading.Event()
    release = threading.Event()
    state = {"phase": "fail"}

    def _gated_urlopen(req, timeout=0):
        if state["phase"] == "fail":
            raise URLError("down")
        entered.set()
        release.wait(2.0)
        return _wire_response_for_mode("remote", req)

    monkeypatch.setattr(laya_client, "urlopen", _gated_urlopen)
    endpoint = "https://half-open-single.example/v1/predict"
    client = LayaDecisionClient(mode="remote", endpoint=endpoint)
    for _ in range(3):
        with pytest.raises(LayaClientError):
            asyncio.run(client.classify_passive_posture({"scope_kind": "private", "user_text": "down"}))

    clock["t"] += 16.0
    state["phase"] = "probe"

    async def _run_race():
        probe_task = asyncio.create_task(
            client.classify_passive_posture({"scope_kind": "private", "user_text": "probe"})
        )
        await asyncio.to_thread(entered.wait, 2.0)
        with pytest.raises(LayaClientError) as second_err:
            await client.classify_passive_posture({"scope_kind": "private", "user_text": "concurrent-second"})
        assert second_err.value.code == "laya_circuit_open"
        release.set()
        res = await probe_task
        assert res in {"casual_banter", "emotional_comfort", "practical_task", "brief_ack"}

    asyncio.run(_run_race())
    assert get_laya_breaker_status(mode="remote", endpoint=endpoint)["state"] == "closed"


def test_ledger_prunes_periodically_not_on_every_write(tmp_path):
    from companion_v2.decision.service import _LayaLedgerWriter

    runtime = StorageRuntime.open(data_root=tmp_path / "rt-prune", installation_id="laya-prune-test")
    delete_count = {"n": 0}
    orig_tx = runtime.transaction

    class _CountingConn:
        def __init__(self, inner):
            self._inner = inner

        def execute(self, sql, params=()):
            if "DELETE FROM laya_decision_events" in sql:
                delete_count["n"] += 1
            return self._inner.execute(sql, params)

        def __getattr__(self, name):
            return getattr(self._inner, name)

    from contextlib import contextmanager

    @contextmanager
    def _wrapped_tx():
        with orig_tx() as conn:
            yield _CountingConn(conn)

    runtime.transaction = _wrapped_tx
    writer = _LayaLedgerWriter(maxlen=64, prune_every=5)
    try:
        for i in range(4):
            params = (
                f"{i + 1:032x}", "origin-prune", f"batch-{i}", "conversation", "ok", "remote",
                None, None, 10, "{}", "{}", None, None, "{}", f"2026-12-05T00:00:0{i}+00:00", None,
            )
            writer.enqueue(runtime, "origin-prune", params)
            writer.flush(runtime)
        assert delete_count["n"] == 0

        # 5th write triggers the periodic prune once
        params5 = (
            f"{5:032x}", "origin-prune", "batch-5", "conversation", "ok", "remote",
            None, None, 10, "{}", "{}", None, None, "{}", "2026-12-05T00:00:05+00:00", None,
        )
        writer.enqueue(runtime, "origin-prune", params5)
        writer.flush(runtime)
        assert delete_count["n"] == 1
    finally:
        writer.shutdown()
        runtime.close()


def test_main_harassment_wiring_and_controller_port_registration_present():
    root = Path(__file__).resolve().parent.parent
    main_src = (root / "main.py").read_text(encoding="utf-8")
    assert "llm_fallback=self._harassment_llm_fallback(event)" in main_src
    assert "recent_messages=recent_messages" in main_src
    for ctrl_rel in ("astrbot_host/controller.py", "astrbot_host/multi_controller.py"):
        ctrl_src = (root / ctrl_rel).read_text(encoding="utf-8")
        assert "register_laya_decision_port" in ctrl_src
        assert "unregister_laya_decision_port" in ctrl_src


# ---------------------------------------------------------------------------
# 9. Hot-path is_ready_fast(), ONNX close UAF guard, breaker/pool/timeout,
#    sandbox isolation, unified host wiring, cadence attribution & shutdown
# ---------------------------------------------------------------------------


def test_port_is_ready_fast_under_0_2ms_zero_db_disk_and_rejects_bool_timeout(tmp_path, monkeypatch):
    import importlib.metadata
    from companion_v2.decision import service as service_mod
    from companion_v2.decision import store as store_mod

    store = LayaSettingsStore(tmp_path, "private", "fast-ready-role")
    store.update(
        store.raw()["revision"],
        {"enabled": True, "mode": "remote", "endpoint": "https://fast-ready.example/v1/systemone"},
    )
    runtime = StorageRuntime.open(data_root=tmp_path / "rt-fast", installation_id="fast-ready-test")
    try:
        svc = LayaDecisionService(store, runtime=runtime, origin_key="fast-origin", client_factory=LayaDecisionClient)
        port = LayaDecisionPort(lambda: svc)

        # Warm the store once; then forbid ANY status/DB/flush/disk/importlib calls on hot path.
        assert port.is_ready() is True

        def _forbid(*_args, **_kwargs):
            raise AssertionError("Hot-path port.is_ready() must never touch DB, flush, status, or disk scans")

        monkeypatch.setattr(svc, "status", _forbid)
        monkeypatch.setattr(svc, "health_24h", _forbid)
        monkeypatch.setattr(store, "read", _forbid)
        monkeypatch.setattr(service_mod, "flush_laya_ledger", _forbid)
        monkeypatch.setattr(store_mod, "cached_multilingual_model", _forbid)
        monkeypatch.setattr(importlib.metadata, "version", _forbid)
        monkeypatch.setattr(runtime, "read_all", _forbid)

        started = time.perf_counter()
        for _ in range(1000):
            assert port.is_ready() is True
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        avg_ms = elapsed_ms / 1000.0
        assert avg_ms < 0.2, f"Expected <0.2ms/call for 1000 is_ready() calls, got {avg_ms:.4f}ms"

        # Undo read-only monkeypatches that store.update() legitimately calls on save,
        # while keeping status/health_24h/flush_laya_ledger/runtime.read_all strictly forbidden.
        monkeypatch.undo()
        monkeypatch.setattr(svc, "status", _forbid)
        monkeypatch.setattr(svc, "health_24h", _forbid)
        monkeypatch.setattr(service_mod, "flush_laya_ledger", _forbid)
        monkeypatch.setattr(runtime, "read_all", _forbid)

        # Disabling via store.update() updates cache immediately without touching DB/status.
        store.update(store.raw()["revision"], {"enabled": False})
        assert port.is_ready() is False
        store.update(store.raw()["revision"], {"enabled": True, "endpoint": ""})
        assert port.is_ready() is False
        store.update(store.raw()["revision"], {"enabled": True, "endpoint": "https://fast-ready.example/v1/systemone"})
        assert port.is_ready() is True

        # Reject bool timeout_seconds (True must NEVER silently become 1.0s).
        bad_q = asyncio.run(
            port.classify_questions(
                "用户: 你好",
                {"q": {"type": "choice", "instructions": "选", "criteria": {"yes": "是", "no": "否"}}},
                timeout_seconds=True,
            )
        )
        assert bad_q == {"status": "failed", "reason": "laya_timeout_invalid"}

        bad_b = asyncio.run(port.ask_boolean("q", "判断是否继续", "用户: 你好", timeout_seconds=True))
        assert bad_b == {"status": "failed", "answer": None, "reason": "laya_timeout_invalid"}
    finally:
        runtime.close()


def test_onnx_local_completeness_close_defers_release_until_predict_exits(tmp_path, monkeypatch):
    import sys

    timeline: list[str] = []
    entered = threading.Event()
    release_run = threading.Event()
    closed_count = {"n": 0}

    class _FakeEncoded:
        ids = [1, 2, 3]
        attention_mask = [1, 1, 1]
        type_ids = [0, 0, 0]

    class _FakeTokenizer:
        def encode(self, _text):
            return _FakeEncoded()

    class _FakeInput:
        def __init__(self, name):
            self.name = name

    class _FakeSession:
        def get_inputs(self):
            return [_FakeInput("input_ids"), _FakeInput("attention_mask")]

        def run(self, _outputs, _feeds):
            timeline.append("run_start")
            entered.set()
            assert release_run.wait(2.0), "Test timed out waiting to release predict()"
            timeline.append("run_end")
            return [[_FakeArray([0.1, 2.5])]]

        def close(self):
            closed_count["n"] += 1
            timeline.append("session_closed")

    class _FakeArray(list):
        def max(self):
            return max(self)

        def sum(self):
            return sum(self)

        def __sub__(self, other):
            return _FakeArray([x - other for x in self])

        def __truediv__(self, other):
            return _FakeArray([x / other for x in self])

    fake_np = types.SimpleNamespace(
        int64=int,
        asarray=lambda data, dtype=None: _FakeArray(data),
        exp=lambda arr: _FakeArray([2.718281828 ** x for x in arr]),
    )
    monkeypatch.setitem(sys.modules, "numpy", fake_np)

    fake_bundle = (_FakeTokenizer(), _FakeSession())
    monkeypatch.setattr(LocalCompleteness, "load", lambda self: fake_bundle)

    async def _exercise():
        lc = LocalCompleteness({"model_dir": str(tmp_path.resolve())})
        await lc.model
        assert lc._loaded_bundle is fake_bundle

        result_holder: dict[str, object] = {}

        def _worker():
            result_holder["score"] = lc.predict("我还没说完")

        thread = threading.Thread(target=_worker, daemon=True)
        thread.start()
        assert await asyncio.to_thread(entered.wait, 2.0)

        # Close while C++ session.run() is actively executing in worker thread.
        timeline.append("close_called")
        lc.close()
        # Idempotent second close must not prematurely release either.
        lc.close()
        assert closed_count["n"] == 0, "ONNX session must NOT be released while predict() is in flight"
        assert lc._in_flight == 1
        assert lc._pending_close is True

        # New predict calls after close() must fail cleanly without entering session.run().
        with pytest.raises(RuntimeError):
            lc.predict("closed-call")

        release_run.set()
        await asyncio.to_thread(thread.join, 2.0)
        assert not thread.is_alive()
        assert isinstance(result_holder.get("score"), float)
        assert closed_count["n"] == 1
        assert lc._in_flight == 0
        assert lc._pending_close is False
        assert timeline == ["run_start", "close_called", "run_end", "session_closed"]

    asyncio.run(_exercise())


def test_closed_breaker_manual_probe_blip_stays_closed_while_open_probe_reopens(monkeypatch):
    clock = {"t": 5000.0}
    monkeypatch.setattr(laya_client, "monotonic", lambda: clock["t"])
    mode_state = {"fail": True}

    def _flaky_urlopen(req, timeout=0):
        if mode_state["fail"]:
            raise URLError("transient network blip")
        return _wire_response_for_mode("remote", req)

    monkeypatch.setattr(laya_client, "urlopen", _flaky_urlopen)
    endpoint = "https://probe-closed-check.example/v1/systemone"
    client = LayaDecisionClient(mode="remote", endpoint=endpoint)

    # Single manual probe() failure on a healthy closed breaker must NOT one-shot open it.
    with pytest.raises(LayaClientError) as err1:
        asyncio.run(client.probe())
    assert err1.value.code == "laya_transport_failed"
    snap1 = get_laya_breaker_status(mode="remote", endpoint=endpoint)
    assert snap1["state"] == "closed"
    assert snap1["consecutive_failures"] == 1

    # Reach threshold (3 total failures) -> breaker opens.
    for _ in range(2):
        with pytest.raises(LayaClientError):
            asyncio.run(client.classify_passive_posture({"scope_kind": "private", "user_text": "hi"}))
    assert get_laya_breaker_status(mode="remote", endpoint=endpoint)["state"] == "open"

    # Manual probe() while open enters half_open and re-opens on failure.
    with pytest.raises(LayaClientError):
        asyncio.run(client.probe())
    assert get_laya_breaker_status(mode="remote", endpoint=endpoint)["state"] == "open"

    # Manual probe() succeeds -> closes breaker immediately.
    mode_state["fail"] = False
    decision = asyncio.run(client.probe())
    assert decision is not None
    assert get_laya_breaker_status(mode="remote", endpoint=endpoint)["state"] == "closed"


def test_httpx_pool_weak_key_dictionary_avoids_dead_loop_collision_and_closes_cleanly():
    import gc
    import weakref

    assert isinstance(laya_client._HTTPX_POOL, weakref.WeakKeyDictionary)

    # Loop 1 acquires a client, then exits and is garbage collected.
    loop1 = asyncio.new_event_loop()
    try:
        client1 = loop1.run_until_complete(
            asyncio.sleep(0, result=None)
        )
        async def _acquire():
            return laya_client._get_httpx_pool_client("https://weak-pool.example", "")
        client1 = loop1.run_until_complete(_acquire())
        assert client1 is not None
        assert loop1 in laya_client._HTTPX_POOL
    finally:
        loop1.close()
    del loop1
    gc.collect()
    assert len(laya_client._HTTPX_POOL) == 0

    # Loop 2 gets a fresh open client and close_laya_http_pool() explicitly aclose()s it.
    async def _run_loop2():
        client2 = laya_client._get_httpx_pool_client("https://weak-pool.example", "")
        assert client2 is not None
        assert client2 is not client1
        assert not client2.is_closed
        await close_laya_http_pool()
        assert client2.is_closed
        assert len(laya_client._HTTPX_POOL) == 0

    asyncio.run(_run_loop2())


def test_invoke_default_post_enforces_wall_clock_timeout_on_slow_drip(monkeypatch):
    class _SlowDripResponse:
        status_code = 200

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def aiter_bytes(self):
            # Drip 1 byte every 0.08s for 1.6s: each chunk < 0.25s idle timeout,
            # so ONLY an outer total wall-clock asyncio.wait_for catches this.
            for _ in range(20):
                await asyncio.sleep(0.08)
                yield b" "

    class _FakePoolClient:
        is_closed = False

        def stream(self, *_args, **_kwargs):
            return _SlowDripResponse()

    monkeypatch.setattr(laya_client, "_get_httpx_pool_client", lambda _origin, _proxy: _FakePoolClient())
    endpoint = "https://slow-drip-wallclock.example/v1/systemone"
    client = LayaDecisionClient(mode="remote", endpoint=endpoint, timeout_seconds=10)

    started = time.perf_counter()
    with pytest.raises(LayaClientError) as err:
        asyncio.run(
            client.classify_passive_posture(
                {"scope_kind": "private", "user_text": "测试慢滴响应"},
                timeout_seconds=0.25,
            )
        )
    elapsed = time.perf_counter() - started
    assert err.value.code == "laya_inference_timeout"
    assert elapsed < 0.9, f"Slow-drip response was not capped by wall-clock timeout: {elapsed:.2f}s"
    # Tight soft deadlines (< 1.0s) are exempt from tripping the circuit breaker.
    snap = get_laya_breaker_status(mode="remote", endpoint=endpoint)
    assert snap["consecutive_failures"] == 0
    assert snap["state"] == "closed"

    # A real (>= 1.0s) timeout DOES record against the breaker (operator parent=1.0s).
    client_real = LayaDecisionClient(mode="remote", endpoint=endpoint, timeout_seconds=1.0)
    with pytest.raises(LayaClientError) as err_real:
        asyncio.run(
            client_real.classify_passive_posture(
                {"scope_kind": "private", "user_text": "测试真实超时"},
                timeout_seconds=1.0,
            )
        )
    assert err_real.value.code == "laya_inference_timeout"
    snap_real = get_laya_breaker_status(mode="remote", endpoint=endpoint)
    assert snap_real["consecutive_failures"] == 1
    assert snap_real["last_error_code"] == "laya_inference_timeout"


def test_classify_questions_allow_partial_preserves_valid_heads(monkeypatch):
    questions = compose_turn_intent_questions(
        scope_kind="private",
        active_capabilities=("voice", "reactions", "image", "qq_reaction"),
        prior_closing_active=True,
        has_recent_sticker=True,
    )
    head_names = list(questions.keys())
    assert len(head_names) >= 6

    def _partial_urlopen(req, timeout=0):
        body = json.loads(req.data.decode("utf-8"))
        answers = _answers_for_questions(body["questions"])
        # Corrupt one head with an invalid choice and drop another head completely.
        answers[head_names[0]] = {"type": "choice", "choice": "totally_invalid_enum", "probabilities": {"x": 1.0}}
        answers.pop(head_names[1], None)
        return _FakeHTTPResponse({"answers": answers})

    monkeypatch.setattr(laya_client, "urlopen", _partial_urlopen)
    client = LayaDecisionClient(mode="remote", endpoint="https://partial-heads.example/v1/systemone")
    res = asyncio.run(client.classify_questions("用户: 今天挺开心的", questions, allow_partial=True))
    assert head_names[0] not in res["answers"]
    assert head_names[1] not in res["answers"]
    for ok_head in head_names[2:]:
        assert ok_head in res["answers"]
    assert client.last_trace["processing"]["partial_errors"][head_names[0]] == "laya_contract_invalid"
    assert client.last_trace["processing"]["partial_errors"][head_names[1]] == "missing"

    # When zero valid heads remain, allow_partial=True still raises cleanly.
    def _all_bad_urlopen(_req, timeout=0):
        return _FakeHTTPResponse({"answers": {head_names[0]: {"type": "choice", "choice": "invalid"}}})

    monkeypatch.setattr(laya_client, "urlopen", _all_bad_urlopen)
    with pytest.raises(LayaClientError) as err:
        asyncio.run(client.classify_questions("用户: 测试", questions, allow_partial=True))
    assert err.value.code == "laya_response_invalid"


def test_dry_run_sandbox_isolated_breaker_lock_allow_partial_and_group_timeout(tmp_path, monkeypatch):
    from astrbot_host import laya_dry_run

    store = LayaSettingsStore(tmp_path, "private", "sandbox-isolation-role")
    endpoint = "https://sandbox-isolation.example/v1/systemone"
    store.update(
        store.raw()["revision"],
        {"enabled": True, "mode": "remote", "endpoint": endpoint, "api_key": "tok"},
    )
    runtime = StorageRuntime.open(data_root=tmp_path / "rt-sandbox", installation_id="sandbox-iso-test")
    try:
        # 1. Five consecutive failing dry-runs (including 401/500/network) must NEVER trip prod breaker.
        fail_modes = [
            URLError("down"),
            HTTPError(endpoint, 401, "Unauthorized", {}, None),
            HTTPError(endpoint, 500, "Server Error", {}, None),
            URLError("down-2"),
            URLError("down-3"),
        ]

        def _data_version() -> int:
            with sqlite3.connect(runtime.database_path) as conn:
                return int(conn.execute("PRAGMA data_version").fetchone()[0])

        version_before = _data_version()
        for err_obj in fail_modes:
            def _failing_urlopen(_req, timeout=0, _err=err_obj):
                raise _err
            monkeypatch.setattr(laya_client, "urlopen", _failing_urlopen)
            out = asyncio.run(run_laya_dry_run(store, text="测试失败隔离", scope_kind="private"))
            assert out["scope_kind"] == "private"
            assert len(out["modules"]) >= 5

        prod_snap = get_laya_breaker_status(mode="remote", endpoint=endpoint, api_key="tok")
        assert prod_snap["state"] == "closed"
        assert prod_snap["consecutive_failures"] == 0
        assert _data_version() == version_before

        # 2. _run_group_wakeup_review enforces dry-run timeout cap instead of hanging 20s.
        monkeypatch.setattr(laya_dry_run, "_DRY_RUN_TIMEOUT_SECONDS", 0.15)

        class _SlowService:
            async def decide(self, *_args, **_kwargs):
                await asyncio.sleep(5.0)
                return {"status": "ok", "decision": {"action": "reply"}}

        started = time.perf_counter()
        card = asyncio.run(
            laya_dry_run._run_group_wakeup_review(
                _SlowService(), text="有人在吗？", ready=True, not_ready_reason=""
            )
        )
        assert (time.perf_counter() - started) < 0.8
        assert card["verdict"] == "fallback"
        assert card["fallback_reason"] == "laya_inference_timeout"

        # 3. Dry-run aligns allow_partial=True with production turn_intent_bundle.
        monkeypatch.setattr(laya_dry_run, "_DRY_RUN_TIMEOUT_SECONDS", 2.5)

        def _partial_sandbox_urlopen(req, timeout=0):
            body = json.loads(req.data.decode("utf-8"))
            answers = _answers_for_questions(body["questions"])
            if len(answers) > 2:
                first_key = next(iter(answers))
                answers[first_key] = {"type": "choice", "choice": "corrupted_value"}
            return _FakeHTTPResponse({"answers": answers})

        monkeypatch.setattr(laya_client, "urlopen", _partial_sandbox_urlopen)
        out_partial = asyncio.run(run_laya_dry_run(store, text="明天去散步吧", scope_kind="private"))
        bundle_card = next(m for m in out_partial["modules"] if m["module"] == "turn_intent_bundle")
        assert bundle_card["engine"] == "laya"

        # 4. ModelWebAPI & GroupModelWebAPI serialize concurrent laya_dry_run calls via _laya_lock.
        active = {"cur": 0, "max": 0}

        async def _tracked_dry_run(*_args, **_kwargs):
            active["cur"] += 1
            active["max"] = max(active["max"], active["cur"])
            await asyncio.sleep(0.04)
            active["cur"] -= 1
            return {"scope_kind": "private", "modules": [], "bundle_comparison": None}

        controller = types.SimpleNamespace(
            data_root=tmp_path,
            context=None,
            _control_lock=asyncio.Lock(),
            _terminated=False,
            session=None,
            last_session=None,
            runtime=None,
            config={},
        )
        m_api = ModelWebAPI(controller)
        m_api._run_authorized_read = AsyncMock(return_value=(store, "private"))
        g_api = GroupModelWebAPI(controller, "group-a", "role-a")
        g_api._prepare = AsyncMock(
            return_value=("admin", types.SimpleNamespace(authorize=lambda _op: Outcome.success(True)), "role-a")
        )
        req_body = json.dumps({"text": "并发测试"}).encode("utf-8")

        async def _run_concurrent_api(api_obj, req_mod_attr):
            active["cur"] = 0
            active["max"] = 0
            with patch("astrbot_host.laya_dry_run.run_laya_dry_run", side_effect=_tracked_dry_run):
                with patch(
                    req_mod_attr,
                    types.SimpleNamespace(username="admin", query={}, body=AsyncMock(return_value=req_body)),
                ):
                    resps = await asyncio.gather(api_obj.laya_dry_run(), api_obj.laya_dry_run(), api_obj.laya_dry_run())
            assert all(r["status"] == "ok" for r in resps)
            assert active["max"] == 1

        asyncio.run(_run_concurrent_api(m_api, "astrbot_host.model_api.request"))
        asyncio.run(_run_concurrent_api(g_api, "astrbot_host.group_model_api.request"))
    finally:
        runtime.close()


def test_unified_factory_single_host_bundle_no_double_preseal_and_proactive_cadence_source(tmp_path, monkeypatch):
    from astrbot_host.controller import AstrBotStagingController
    from astrbot_host.laya_client import build_laya_decision_service
    from astrbot_host.turn_intent_router import TURN_INTENT_BUNDLE_EXTRA, prepare_turn_intent_bundle
    from companion_v2.foundation.refs import ScopeKind, ScopeRef
    from companion_v2.proactive.cadence import _ask_laya_service

    store = LayaSettingsStore(tmp_path, "private", "unified-role")
    store.update(
        store.raw()["revision"],
        {"enabled": True, "mode": "remote", "endpoint": "https://unified.example/v1/systemone"},
    )
    runtime = StorageRuntime.open(data_root=tmp_path / "rt-unified", installation_id="unified-test")
    try:
        scope = ScopeRef("unified-test", "onebot_qq", ScopeKind.PRIVATE, "u-123", "bot-1", "1001", "conv-1", "u-123")
        ctx_obj = types.SimpleNamespace(key="origin:u-123", scope=scope)
        svc = build_laya_decision_service(
            tmp_path,
            runtime=runtime,
            context=ctx_obj,
            config={"private_debounce_semantic": {}},
        )
        assert svc.scope is scope
        assert svc.origin_key == "origin:u-123"
        assert callable(svc.onnx_available_fn)

        # 1. Single-host receive_claimed attaches TurnIntentBundle onto event.
        monkeypatch.setattr(
            laya_client,
            "urlopen",
            lambda req, timeout=0: _wire_response_for_mode("remote", req),
        )
        extras: dict[str, object] = {}
        fake_event = types.SimpleNamespace(
            message_str="今天好累啊想听听语音",
            message_obj=types.SimpleNamespace(message=[]),
            get_extra=lambda k, default=None: extras.get(k, default),
            set_extra=lambda k, v: extras.__setitem__(k, v),
        )
        app_stub = types.SimpleNamespace(laya_decision_resolver=lambda _c: svc, runtime=runtime, tools=None, messages=None)
        session_stub = types.SimpleNamespace(
            profile=types.SimpleNamespace(target=ctx_obj, voice_policy=None),
            application=app_stub,
            receive=AsyncMock(return_value=Outcome.success("batch-single-1")),
        )
        single_ctrl = AstrBotStagingController.__new__(AstrBotStagingController)
        single_ctrl.session = session_stub
        single_ctrl.claims = lambda _ev: True
        single_ctrl.now = lambda: __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
        single_ctrl.latest_batch_id = None
        single_ctrl.last_failure = None

        with patch("astrbot_host.controller.receive_calendar_command", AsyncMock(return_value=None)):
            res = asyncio.run(single_ctrl.receive_claimed(fake_event))
        assert res.is_success
        attached_bundle = extras.get(TURN_INTENT_BUNDLE_EXTRA)
        assert attached_bundle is not None and attached_bundle.is_laya_bundle

        # 2. Bundle failure sets _laya_bundle_outcome="bundle_failed" so multi_session does NOT double-call preseal.
        call_count = {"n": 0}

        def _timeout_urlopen(_req, timeout=0):
            call_count["n"] += 1
            raise URLError("upstream timeout")

        monkeypatch.setattr(laya_client, "urlopen", _timeout_urlopen)
        carrier: dict[str, object] = {}
        failed_bundle = asyncio.run(
            prepare_turn_intent_bundle(
                scope_kind="private",
                user_text="测试失败不二次重打",
                prepared=carrier,
                service=svc,
                timeout_seconds=1.0,
            )
        )
        assert failed_bundle is None
        assert carrier.get("_laya_bundle_outcome") == "bundle_failed"
        assert call_count["n"] == 1
        # Verify multi_session guards _run_preseal_expression_style on bundle_opt_in_disabled only.
        ms_src = inspect.getsource(MultiHostSession)
        assert 'laya_bundle_outcome in {"bundle_opt_in_disabled", "explicitly_disabled"}' in ms_src

        # 3. proactive/cadence.py attributes ledger calls to "proactive_cadence", and omitted logical_source uses "choice:<head>".
        reset_laya_circuit_breakers()
        monkeypatch.setattr(
            laya_client,
            "urlopen",
            lambda req, timeout=0: _wire_response_for_mode("remote", req),
        )
        choice = asyncio.run(
            _ask_laya_service(
                svc,
                "opening_posture",
                {"type": "choice", "instructions": "选开场姿态", "criteria": {"warm": "温和", "playful": "俏皮"}},
                {"recent": []},
                allowed_choices=("warm", "playful"),
            )
        )
        assert choice in {"warm", "playful"}

        fresh_svc = build_laya_decision_service(
            tmp_path,
            runtime=runtime,
            context=ctx_obj,
            config={"private_debounce_semantic": {}},
        )
        asyncio.run(
            fresh_svc.classify_choice(
                "fallback_head",
                {"type": "choice", "instructions": "选", "criteria": {"a": "A", "b": "B"}},
                "测试默认来源",
                allowed_choices=("a", "b"),
            )
        )
        flush_laya_ledger(runtime)
        events = svc.recent(limit=10)["events"]
        sources = {ev["source"] for ev in events}
        assert "proactive_cadence" in sources
        assert "choice:fallback_head" in sources
        # Single-host bundle also wrote scope_key onto laya_decision_events!
        bundle_ev = next(ev for ev in events if ev["source"] == "turn_intent_bundle")
        assert bundle_ev["scope_info"].get("kind") == "private"
    finally:
        flush_laya_ledger(runtime)
        runtime.close()


def test_offloop_record_application_graceful_shutdown_and_group_laya_logs_scope_all(tmp_path):
    from companion_v2.decision.service import (
        _LEDGER_WRITER,
        shutdown_laya_ledger_writer_async,
    )
    from companion_v2.foundation.refs import ScopeKind, ScopeRef

    store = LayaSettingsStore(tmp_path, "private", "shutdown-role")
    store.update(store.raw()["revision"], {"enabled": True, "mode": "remote", "endpoint": "https://ledger-lifecycle.example/v1/systemone"})
    runtime = StorageRuntime.open(data_root=tmp_path / "rt-lifecycle", installation_id="lifecycle-test")
    try:
        # 1. record_application_async runs SQLite UPDATE off the asyncio event loop thread.
        svc = LayaDecisionService(store, runtime=runtime, origin_key="lifecycle-origin")
        svc.set_trace(event_ref="turn-lifecycle-1", source="conversation")
        svc._record(store.raw(), "ok", 15, decision={"action": "reply"})

        write_threads: list[int] = []
        orig_tx = runtime.transaction

        from contextlib import contextmanager

        @contextmanager
        def _recording_tx():
            write_threads.append(threading.get_ident())
            with orig_tx() as conn:
                yield conn

        runtime.transaction = _recording_tx

        async def _apply_on_loop():
            loop_tid = threading.get_ident()
            await svc.record_application_async({"applied_decision": {"action": "reply"}, "suppress_reply": False})
            return loop_tid

        loop_tid = asyncio.run(_apply_on_loop())
        assert write_threads, "Expected off-loop transaction to execute"
        assert all(tid != loop_tid for tid in write_threads), "record_application_async must not run SQLite on event loop thread"
        recent_ev = svc.recent(limit=5)["events"][0]
        assert recent_ev["processing"]["application"]["applied_decision"]["action"] == "reply"

        # 2. Graceful ledger writer shutdown flushes pending writes BEFORE runtime.close() and supports lazy recreation.
        runtime.transaction = orig_tx
        asyncio.run(shutdown_laya_ledger_writer_async(timeout=1.5))
        assert _LEDGER_WRITER._executor is None

        # Main terminate() flushes & retires ledger writer strictly BEFORE staging.terminate().
        main_src = (Path(__file__).resolve().parent.parent / "main.py").read_text(encoding="utf-8")
        idx_ledger = main_src.index("shutdown_laya_ledger_writer_async")
        idx_staging = main_src.index("await self.staging.terminate()")
        assert idx_ledger < idx_staging

        # 3. GroupModelWebAPI.laya_logs supports ?scope=all while staying strictly scoped to current group.
        group_a = ScopeRef("lifecycle-test", "onebot_qq", ScopeKind.GROUP, "9001", "bot-1", "1001", "conv-ga", "9001")
        group_b = ScopeRef("lifecycle-test", "onebot_qq", ScopeKind.GROUP, "9002", "bot-1", "1001", "conv-gb", "9002")
        svc_a = LayaDecisionService(store, runtime=runtime, origin_key="ga-origin", scope=group_a)
        svc_a.set_trace(event_ref="ev-group-a", source="conversation")
        svc_a._record(store.raw(), "ok", 10, decision={"action": "reply"})
        svc_b = LayaDecisionService(store, runtime=runtime, origin_key="gb-origin", scope=group_b)
        svc_b.set_trace(event_ref="ev-group-b", source="conversation")
        svc_b._record(store.raw(), "ok", 12, decision={"action": "silent"})

        controller = types.SimpleNamespace(
            data_root=tmp_path,
            _control_lock=asyncio.Lock(),
            runtime=runtime,
            session=types.SimpleNamespace(application=types.SimpleNamespace(runtime=runtime)),
            last_session=None,
            context=None,
            config={},
        )
        manager = types.SimpleNamespace(
            authorize=lambda _op: Outcome.success(True),
            application=types.SimpleNamespace(runtime=runtime),
            context=types.SimpleNamespace(scope=group_a, key="ga-mgmt"),
        )
        g_api = GroupModelWebAPI(controller, "group-a", "role-a")
        g_api._prepare = AsyncMock(return_value=("admin", manager, "role-a"))

        for valid_scope in ("all", "current", "group"):
            with patch("astrbot_host.group_model_api.request", types.SimpleNamespace(query={"scope": valid_scope})):
                resp = asyncio.run(g_api.laya_logs())
            assert resp["status"] == "ok"
            assert resp["data"]["scope_kind"] == "group"
            assert resp["data"]["scope"] == valid_scope
            batch_ids = [ev["batch_id"] for ev in resp["data"]["events"]]
            assert "ev-group-a" in batch_ids
            assert "ev-group-b" not in batch_ids

        # Unknown query params or invalid scope values still return model_request_invalid.
        for bad_query in ({"unknown": "1"}, {"scope": "invalid_scope"}):
            with patch("astrbot_host.group_model_api.request", types.SimpleNamespace(query=bad_query)):
                bad_resp = asyncio.run(g_api.laya_logs())
            assert bad_resp["status"] == "error"
            assert bad_resp["data"]["code"] == "model_request_invalid"
    finally:
        asyncio.run(shutdown_laya_ledger_writer_async(timeout=1.5))
        runtime.close()


# ---------------------------------------------------------------------------
# 10. Three-lane isolation, soft-timeout exemption, anti-probe-hijack & concurrency
# ---------------------------------------------------------------------------


def test_laya_three_lane_isolation_soft_timeout_and_zero_foreground_impact(tmp_path, monkeypatch):
    from companion_v2.decision.client import (
        LANE_BACKGROUND_COMPANION,
        LANE_BACKGROUND_MEMORY,
        LANE_REALTIME_CHAT,
        infer_laya_lane,
    )

    store = LayaSettingsStore(tmp_path, "private", "lane-iso-role")
    assert DEFAULTS["lane_isolation_enabled"] is True
    assert DEFAULTS["foreground_max_concurrency"] == 8
    endpoint = "https://three-lane-iso.example/v1/systemone"
    store.update(
        store.raw()["revision"],
        {"enabled": True, "mode": "remote", "endpoint": endpoint, "timeout_seconds": 6},
    )
    assert store.read()["lane_isolation_enabled"] is True
    assert store.read()["foreground_max_concurrency"] == 8

    # Validation rejects bool / out-of-range foreground_max_concurrency
    with pytest.raises(Exception):
        store.update(store.raw()["revision"], {"foreground_max_concurrency": True})
    with pytest.raises(Exception):
        store.update(store.raw()["revision"], {"foreground_max_concurrency": 64})

    # Lane inference checks (including cross-plugin memory_companion routing & aliases)
    assert infer_laya_lane(logical_source="memory_companion.recall_gate") == LANE_REALTIME_CHAT
    assert infer_laya_lane(logical_source="memory_companion.temporal_recall_scope") == LANE_REALTIME_CHAT
    assert infer_laya_lane(logical_source="memory_companion.write_gate.summary_narrative_frame") == LANE_BACKGROUND_MEMORY
    assert infer_laya_lane(logical_source="proactive_cadence") == LANE_BACKGROUND_COMPANION
    assert infer_laya_lane(lane="foreground_realtime") == LANE_REALTIME_CHAT
    assert infer_laya_lane(lane="background_memory_write") == LANE_BACKGROUND_MEMORY

    class _SlowThenOkPoolClient:
        is_closed = False

        def stream(self, _method, _url, *, content=None, headers=None, timeout=None):
            body = json.loads(content.decode("utf-8"))
            state_str = str(body.get("state") or "")
            is_bg = "bg-slow" in state_str
            is_hard_fail = "bg-hard-fail" in state_str

            class _Resp:
                status_code = 502 if is_hard_fail else 200

                async def __aenter__(self):
                    if is_bg:
                        await asyncio.sleep(0.5)
                    return self

                async def __aexit__(self, *_args):
                    return False

                async def aiter_bytes(self):
                    if is_hard_fail:
                        yield b'{"error":"bad gateway"}'
                        return
                    yield json.dumps({"answers": _answers_for_questions(body["questions"])}).encode("utf-8")

            return _Resp()

    monkeypatch.setattr(laya_client, "_get_httpx_pool_client", lambda _o, _p: _SlowThenOkPoolClient())

    bus_service = LayaDecisionService(
        store,
        origin_key="external_plugin_bus",
        client_factory=LayaDecisionClient,
        default_lane=LANE_BACKGROUND_MEMORY,
    )
    fg_service = LayaDecisionService(
        store,
        origin_key="fg-chat",
        client_factory=LayaDecisionClient,
        default_lane=LANE_REALTIME_CHAT,
    )
    port = LayaDecisionPort(lambda: bus_service)

    async def _run():
        # 1. Ten consecutive 300ms soft timeouts on background_memory:
        #    NEVER trip background_memory breaker AND foreground stays 100% healthy!
        for i in range(10):
            res = await port.classify_questions(
                f"bg-slow-{i}",
                {"narrative_frame": {"type": "choice", "instructions": "判断", "criteria": {"yes": "是", "no": "否"}}},
                logical_source="memory_companion.write_gate.summary_narrative_frame",
                timeout_seconds=0.30,
                lane="background_memory",
            )
            assert res["status"] == "failed"
            assert res["reason"] == "laya_inference_timeout"

        bg_snap_soft = get_laya_breaker_status(mode="remote", endpoint=endpoint, lane=LANE_BACKGROUND_MEMORY)
        fg_snap_soft = get_laya_breaker_status(mode="remote", endpoint=endpoint, lane=LANE_REALTIME_CHAT)
        assert bg_snap_soft["state"] == "closed"
        assert bg_snap_soft["consecutive_failures"] == 0
        assert fg_snap_soft["state"] == "closed"
        assert fg_snap_soft["consecutive_failures"] == 0

        # 2. Hard 502 failures on background_memory trip background_memory OPEN,
        #    while foreground realtime_chat stays CLOSED and succeeds 100%.
        for i in range(3):
            res = await port.classify_questions(
                f"bg-hard-fail-{i}",
                {"narrative_frame": {"type": "choice", "instructions": "判断", "criteria": {"yes": "是", "no": "否"}}},
                logical_source="memory_companion.write_gate.summary_narrative_frame",
                timeout_seconds=2.0,
                lane="background_memory",
            )
            assert res["status"] == "failed"

        assert get_laya_breaker_status(mode="remote", endpoint=endpoint, lane=LANE_BACKGROUND_MEMORY)["state"] == "open"
        assert port.is_ready(lane=LANE_BACKGROUND_MEMORY) is False
        assert port.is_ready(lane=LANE_REALTIME_CHAT) is True
        assert port.is_ready() is True
        assert get_laya_breaker_status(mode="remote", endpoint=endpoint, lane=LANE_REALTIME_CHAT)["state"] == "closed"

        # Subsequent background_memory write_gate fast-skips with laya_circuit_open
        skipped_bg = await port.classify_questions(
            "bg-skipped",
            {"narrative_frame": {"type": "choice", "instructions": "判断", "criteria": {"yes": "是", "no": "否"}}},
            logical_source="memory_companion.write_gate.summary_narrative_frame",
            timeout_seconds=2.0,
        )
        assert skipped_bg == {"status": "skipped", "reason": "laya_circuit_open"}

        # Foreground realtime_chat calls (both PC chat and MC recall_gate) succeed 100%!
        for i in range(5):
            fg_res = await fg_service.classify_questions(
                f"fg-chat-{i}",
                {"action": {"type": "choice", "instructions": "判断", "criteria": {"reply": "回", "silent": "静"}}},
                logical_source="turn_intent_bundle",
                timeout_seconds=2.0,
            )
            assert fg_res["status"] == "ok"
            recall_res = await port.classify_questions(
                f"fg-recall-{i}",
                {"recall": {"type": "choice", "instructions": "判断", "criteria": {"yes": "是", "no": "否"}}},
                logical_source="memory_companion.recall_gate",
                timeout_seconds=2.0,
            )
            assert recall_res["status"] == "ok"

        # Status snapshot exposes all 3 lane breakers
        st = fg_service.readiness_status()
        assert st["breaker"]["state"] == "closed"
        assert st["lane_breakers"][LANE_REALTIME_CHAT]["state"] == "closed"
        assert st["lane_breakers"][LANE_BACKGROUND_MEMORY]["state"] == "open"
        assert st["lane_breakers"][LANE_BACKGROUND_COMPANION]["state"] == "closed"

    asyncio.run(_run())


def test_laya_half_open_probe_cannot_be_hijacked_by_background_lane(monkeypatch):
    from companion_v2.decision.client import LANE_BACKGROUND_MEMORY, LANE_REALTIME_CHAT

    clock = {"t": 8000.0}
    monkeypatch.setattr(laya_client, "monotonic", lambda: clock["t"])

    state = {"fg_fail": True}

    def _lane_aware_urlopen(req, timeout=0):
        body = json.loads(req.data.decode("utf-8"))
        text = str(body.get("state") or "")
        if "bg-hijack" in text:
            raise URLError("background failure")
        if state["fg_fail"]:
            raise URLError("foreground initial outage")
        return _wire_response_for_mode("remote", req)

    monkeypatch.setattr(laya_client, "urlopen", _lane_aware_urlopen)
    endpoint = "https://anti-probe-hijack.example/v1/systemone"
    fg_client = LayaDecisionClient(mode="remote", endpoint=endpoint, lane=LANE_REALTIME_CHAT)
    bg_client = LayaDecisionClient(mode="remote", endpoint=endpoint, lane=LANE_BACKGROUND_MEMORY)

    # Trip foreground breaker OPEN
    for _ in range(3):
        with pytest.raises(LayaClientError):
            asyncio.run(fg_client.classify_questions(
                "fg-down",
                {"q": {"type": "choice", "instructions": "判断", "criteria": {"a": "A", "b": "B"}}},
            ))
    assert get_laya_breaker_status(mode="remote", endpoint=endpoint, lane=LANE_REALTIME_CHAT)["state"] == "open"

    # Advance past cooldown -> foreground enters half_open
    clock["t"] += 16.0
    assert get_laya_breaker_status(mode="remote", endpoint=endpoint, lane=LANE_REALTIME_CHAT)["state"] == "half_open"

    # Fire 5 failing background calls: they must NEVER consume or re-open foreground's half_open probe!
    for i in range(5):
        with pytest.raises(LayaClientError):
            asyncio.run(bg_client.classify_questions(
                f"bg-hijack-{i}",
                {"q": {"type": "choice", "instructions": "判断", "criteria": {"a": "A", "b": "B"}}},
            ))
    assert get_laya_breaker_status(mode="remote", endpoint=endpoint, lane=LANE_BACKGROUND_MEMORY)["state"] == "open"
    assert get_laya_breaker_status(mode="remote", endpoint=endpoint, lane=LANE_REALTIME_CHAT)["state"] == "half_open"

    # Foreground probe succeeds on first try and closes foreground cleanly
    state["fg_fail"] = False
    res = asyncio.run(fg_client.classify_questions(
        "fg-recover",
        {"q": {"type": "choice", "instructions": "判断", "criteria": {"a": "A", "b": "B"}}},
    ))
    assert res["answers"]["q"]["choice"] in {"a", "b"}
    assert get_laya_breaker_status(mode="remote", endpoint=endpoint, lane=LANE_REALTIME_CHAT)["state"] == "closed"


def test_laya_lane_concurrency_limits_and_background_timeout_cap(monkeypatch):
    from companion_v2.decision.client import LANE_BACKGROUND_MEMORY, LANE_REALTIME_CHAT

    endpoint = "https://lane-concurrency.example/v1/systemone"
    bg_client = LayaDecisionClient(mode="remote", endpoint=endpoint, timeout_seconds=3, lane=LANE_BACKGROUND_MEMORY)
    fg_client = LayaDecisionClient(mode="remote", endpoint=endpoint, timeout_seconds=3, lane=LANE_REALTIME_CHAT,
                                   foreground_max_concurrency=8)

    # Explicit child timeouts are never clamped downward by a shorter parent;
    # remote modes lift short 1.5s local-4B timeouts up to min(parent=3.0, 5.0)=3.0.
    assert fg_client._effective_timeout(5.0) == 5.0
    assert bg_client._effective_timeout(4.5) == 4.5
    assert bg_client._effective_timeout(15.0) == 15.0
    assert fg_client._effective_timeout(1.5) == 3.0
    assert fg_client._effective_timeout(None) == 3.0

    bg_active = {"cur": 0, "max": 0}
    fg_active = {"cur": 0, "max": 0}

    class _ConcurrencyPoolClient:
        is_closed = False

        def stream(self, _method, _url, *, content=None, headers=None, timeout=None):
            body = json.loads(content.decode("utf-8"))
            is_bg = "bg-load" in str(body.get("state") or "")

            class _Resp:
                status_code = 200

                async def __aenter__(self):
                    tracker = bg_active if is_bg else fg_active
                    tracker["cur"] += 1
                    tracker["max"] = max(tracker["max"], tracker["cur"])
                    try:
                        await asyncio.sleep(0.12 if is_bg else 0.02)
                    finally:
                        tracker["cur"] -= 1
                    return self

                async def __aexit__(self, *_args):
                    return False

                async def aiter_bytes(self):
                    yield json.dumps({"answers": _answers_for_questions(body["questions"])}).encode("utf-8")

            return _Resp()

    monkeypatch.setattr(laya_client, "_get_httpx_pool_client", lambda _o, _p: _ConcurrencyPoolClient())
    q = {"q": {"type": "choice", "instructions": "判断", "criteria": {"a": "A", "b": "B"}}}

    async def _run():
        bg_tasks = [
            asyncio.create_task(bg_client.classify_questions(f"bg-load-{i}", q, timeout_seconds=5.0))
            for i in range(8)
        ]
        await asyncio.sleep(0.01)
        fg_t0 = time.perf_counter()
        fg_tasks = [
            asyncio.create_task(fg_client.classify_questions(f"fg-fast-{i}", q, timeout_seconds=2.0))
            for i in range(8)
        ]
        fg_results = await asyncio.gather(*fg_tasks)
        fg_elapsed_ms = (time.perf_counter() - fg_t0) * 1000.0
        bg_results = await asyncio.gather(*bg_tasks)
        assert len(fg_results) == 8
        assert len(bg_results) == 8
        assert bg_active["max"] <= 2
        assert fg_active["max"] >= 4
        assert fg_elapsed_ms < 250.0, f"Foreground was blocked by background lane: {fg_elapsed_ms:.1f}ms"

    asyncio.run(_run())


def test_cross_plugin_bus_factories_wire_background_memory_default_lane():
    root = Path(__file__).resolve().parent.parent
    for rel in ("main.py", "astrbot_host/controller.py", "astrbot_host/multi_controller.py"):
        src = (root / rel).read_text(encoding="utf-8")
        assert "default_lane=LANE_BACKGROUND_MEMORY" in src, f"{rel} missing default_lane=LANE_BACKGROUND_MEMORY"
