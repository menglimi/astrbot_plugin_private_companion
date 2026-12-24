"""Unit tests for Starbridge exact-URL Laya endpoints, direct-mode parity, and resilience controls."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from astrbot_host import laya_client
from astrbot_host.laya_client import (
    CHAT_COMPLETIONS_PATH,
    LayaDecisionClient,
    SYSTEMONE_PATH,
    _action_answer_confidence,
    _decision_from_result,
    _endpoint,
    _validate_noul_answer,
)
from companion_v2.decision.client import LayaClientError
from companion_v2.decision.service import LayaDecisionService
from companion_v2.decision.store import LayaSettingsError, LayaSettingsStore


def test_starbridge_trailing_slash_exact_endpoint_and_leaf_preservation():
    # Starbridge /v1/decisions/ (with trailing slash) and /v1/decisions (leaf) stay verbatim!
    assert _endpoint("https://aiapi.starbridge.zone/v1/decisions/") == "https://aiapi.starbridge.zone/v1/decisions"
    assert _endpoint("https://aiapi.starbridge.zone/v1/decisions") == "https://aiapi.starbridge.zone/v1/decisions"
    # Self-hosted /systemone leaf stays verbatim!
    assert _endpoint("https://selfhost.local/systemone") == "https://selfhost.local/systemone"
    # Arbitrary custom path with trailing slash honors exact-URL override!
    assert _endpoint("https://custom.proxy/api/judge/") == "https://custom.proxy/api/judge"
    assert _endpoint("https://custom.proxy/custom/chat/", CHAT_COMPLETIONS_PATH) == "https://custom.proxy/custom/chat"
    # Base host (with or without trailing /) and /v1 (with or without trailing /) still auto-append!
    assert _endpoint("https://api.typesafe.ai") == "https://api.typesafe.ai/v1/systemone"
    assert _endpoint("https://api.typesafe.ai/") == "https://api.typesafe.ai/v1/systemone"
    assert _endpoint("https://api.typesafe.ai/v1") == "https://api.typesafe.ai/v1/systemone"
    assert _endpoint("https://api.typesafe.ai/v1/") == "https://api.typesafe.ai/v1/systemone"
    # Cross-protocol guards stay strictly enforced!
    with pytest.raises(LayaClientError):
        _endpoint("https://relay.example/v1/chat/completions", SYSTEMONE_PATH)
    with pytest.raises(LayaClientError):
        _endpoint("https://relay.example/v1/systemone", CHAT_COMPLETIONS_PATH)


def test_direct_mode_response_parsing_parity_for_type_optional_choice_noul_and_confidence():
    # 1) _decision_from_result accepts choice answers omitting "type": "choice" AND reads "confidence" fallback!
    doc = {
        "answers": {
            "turn_state": {"choice": "complete"},
            "action": {"choice": "reply", "confidence": 0.91},
            "reply_intent": {"choice": "answer"},
            "reply_style": {"choice": "normal"},
            "reply_form": {"choice": "text"},
            "segment_mode": {"choice": "single"},
            "tool_need": {"choice": "none"},
        }
    }
    decision = _decision_from_result(doc)
    assert decision.action == "reply"
    assert decision.action_confidence == pytest.approx(0.91)

    # 2) _validate_noul_answer reads official SystemOne "noul" float key!
    noul_ans = _validate_noul_answer({"noul": 0.84}, head="still_fits")
    assert noul_ans["probability"] == pytest.approx(0.84)
    assert noul_ans["value"] is True

    noul_low = _validate_noul_answer({"noul": 0.12}, head="still_fits")
    assert noul_low["probability"] == pytest.approx(0.12)
    assert noul_low["value"] is False

    # 3) _action_answer_confidence falls back to "confidence" for direct-mode
    # choice answers omitting "type", while keeping official SystemOne
    # `type == "choice"` entropy metadata ignored.
    assert _action_answer_confidence({"choice": "reply", "confidence": 0.77}) == pytest.approx(0.77)
    assert _action_answer_confidence({"type": "choice", "choice": "reply", "confidence": 0.99}) is None


def test_laya_api_routes_expose_breaker_and_multimodal_reset():
    from astrbot_host.group_model_api import GroupModelWebAPI
    from astrbot_host.model_api import ModelWebAPI

    assert callable(getattr(ModelWebAPI, "laya_breaker_reset", None))
    assert callable(getattr(ModelWebAPI, "laya_multimodal_reset", None))
    assert callable(getattr(GroupModelWebAPI, "laya_breaker_reset", None))
    assert callable(getattr(GroupModelWebAPI, "laya_multimodal_reset", None))


def test_laya_store_float_timeout_and_resilience_settings(tmp_path: Path):
    store = LayaSettingsStore(tmp_path)
    initial = store.read()
    saved = store.update(
        initial["revision"],
        {
            "enabled": True,
            "mode": "remote",
            "endpoint": "https://aiapi.starbridge.zone/v1/decisions/",
            "timeout_seconds": 15.5,
            "multimodal_image_enabled": False,
            "breaker_failure_threshold": 5,
            "breaker_cooldown_seconds": 30,
            "fallback_mode": "remote",
            "fallback_endpoint": "https://backup.example/v1/systemone",
            "fallback_api_key": "sk-backup-secret",
            "fallback_remote_model": "jev-latest",
            "max_retries": 2,
            "background_max_concurrency": 4,
            "custom_headers": {"X-Relay-Route": "fast-lane"},
        },
    )
    assert saved["timeout_seconds"] == pytest.approx(15.5)
    assert saved["multimodal_image_enabled"] is False
    assert saved["breaker_failure_threshold"] == 5
    assert saved["breaker_cooldown_seconds"] == 30
    assert saved["fallback_endpoint"] == "https://backup.example/v1/systemone"
    assert saved["fallback_api_key_set"] is True
    assert "fallback_api_key" not in saved
    assert saved["max_retries"] == 2
    assert saved["background_max_concurrency"] == 4
    assert saved["custom_headers"] == {"X-Relay-Route": "fast-lane"}

    # Timeout up to 300.0 accepted; >300 or <1 or bad header rejected cleanly.
    saved2 = store.update(saved["revision"], {"timeout_seconds": 300.0})
    assert saved2["timeout_seconds"] == 300
    with pytest.raises(LayaSettingsError):
        store.update(saved2["revision"], {"timeout_seconds": 300.5})
    with pytest.raises(LayaSettingsError):
        store.update(saved2["revision"], {"custom_headers": {"Bad Header": "x\r\nInjected: 1"}})


def test_laya_service_multimodal_negative_cache_reset_breaker_reset_and_fallback(tmp_path: Path):
    laya_client.reset_laya_circuit_breakers()
    store = LayaSettingsStore(tmp_path)
    initial = store.read()
    store.update(
        initial["revision"],
        {
            "enabled": True,
            "mode": "remote",
            "endpoint": "https://primary.example/v1/decisions/",
            "fallback_mode": "remote",
            "fallback_endpoint": "https://backup.example/v1/systemone",
            "breaker_failure_threshold": 2,
            "breaker_cooldown_seconds": 20,
            "background_max_concurrency": 5,
        },
    )
    svc = LayaDecisionService(store, client_factory=LayaDecisionClient)
    client = svc._client(store.raw())
    assert client.background_max_concurrency == 5
    assert client.breaker_failure_threshold == 2
    assert client.breaker_cooldown_seconds == 20

    # Mark multimodal negative cache -> status surfaces negative_cached=True + remaining seconds -> reset clears it!
    cap_key = client._adaptive_cap_key()
    laya_client.mark_multimodal_image_unsupported(cap_key, ttl_seconds=1800.0)
    st_neg = svc.status()
    assert st_neg["multimodal_capabilities"]["negative_cached"] is True
    assert st_neg["multimodal_capabilities"]["negative_cache_remaining_seconds"] > 0
    assert st_neg["supports_multimodal"] is False

    st_after_mm = svc.reset_multimodal_cache()
    assert st_after_mm["multimodal_capabilities"]["negative_cached"] is False
    assert st_after_mm["supports_multimodal"] is True

    # Trip primary breaker -> manual reset_breakers clears it immediately!
    breaker = client._endpoint_breaker()
    assert breaker is not None
    breaker.record_failure("laya_transport_failed")
    breaker.record_failure("laya_transport_failed")
    st_open = svc.status()
    assert st_open["breaker"]["state"] == "open"
    assert st_open["breaker"]["failure_threshold"] == 2
    assert st_open["breaker"]["cooldown_seconds"] == 20

    st_reset = svc.reset_breakers()
    assert st_reset["breaker"]["state"] == "closed"

    # Fallback endpoint automatically handles decide() when primary fails!
    calls: list[str] = []

    class _FakeClient(LayaDecisionClient):
        async def decide(self, facts, *, enabled_fields=None, timeout_seconds=None, _bypass_breaker=False):
            calls.append(self.endpoint)
            if "primary.example" in self.endpoint:
                raise LayaClientError("laya_http_error", "Laya HTTP 503", http_status=503)
            return _decision_from_result({
                "answers": {
                    "turn_state": {"choice": "complete"},
                    "action": {"choice": "reply", "confidence": 0.88},
                    "reply_intent": {"choice": "answer"},
                    "reply_style": {"choice": "normal"},
                    "reply_form": {"choice": "text"},
                    "segment_mode": {"choice": "single"},
                    "tool_need": {"choice": "none"},
                }
            }, enabled_fields)

    fb_svc = LayaDecisionService(store, client_factory=_FakeClient)
    out = asyncio.run(fb_svc.decide({
        "scope_kind": "private",
        "text": "今天天气怎么样",
        "message_kind": "text",
        "addressed_to_bot": True,
    }))
    assert out["status"] == "ok"
    assert out["decision"]["action"] == "reply"
    assert calls == [
        "https://primary.example/v1/decisions",
        "https://backup.example/v1/systemone",
    ]
    laya_client.reset_laya_circuit_breakers()
