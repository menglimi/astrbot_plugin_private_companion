"""Comprehensive unit & integration tests for the Token & KV-Cache Telemetry Engine and API."""

from __future__ import annotations

import ast
import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from companion_v2.telemetry.token_cache_telemetry import (
    BINARY_FOLD_THRESHOLD_BYTES,
    CACHE_CAUSE_META,
    MAX_CACHED_STORES,
    TASK_KIND_LABELS,
    TokenCacheEvent,
    TokenCacheTelemetryStore,
    close_all_stores,
    close_store_for_directory,
    compute_prompt_fingerprints,
    diagnose_cache_health,
    extract_protocol_usage,
    fold_large_payload,
    get_store_for_directory,
    normalize_task_kind,
    record_directory_event,
    resolve_known_task_kind,
)
from astrbot_host.token_cache_api import (
    TokenCacheWebAPI,
    get_default_telemetry_storage_dir,
    observe_core_reply_request,
    reset_default_telemetry_storage_dir,
    resolve_telemetry_storage_dir,
    telemetry_storage_scope,
)


REPO_ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# 1. Hexagonal Boundary AST Gate (0 astrbot / 0 astrbot_host imports)
# ---------------------------------------------------------------------------

def test_telemetry_pure_domain_has_zero_host_imports():
    telemetry_dir = REPO_ROOT / "companion_v2" / "telemetry"
    py_files = sorted(telemetry_dir.rglob("*.py"))
    assert py_files, "companion_v2/telemetry must contain Python modules"
    forbidden_roots = {"astrbot", "astrbot_host"}
    violations: list[str] = []
    for path in py_files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if top in forbidden_roots:
                        violations.append(f"{path.name}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    top = node.module.split(".")[0]
                    if top in forbidden_roots:
                        violations.append(f"{path.name}: from {node.module} import ...")
    assert violations == [], f"Pure-domain boundary violated: {violations}"


# ---------------------------------------------------------------------------
# 2. Four-Protocol Real KV-Cache Usage Extraction
# ---------------------------------------------------------------------------

def test_extract_openai_chat_and_responses_usage():
    # OpenAI Chat Completions compatible
    chat_resp = {
        "raw_completion": {
            "usage": {
                "prompt_tokens": 4000,
                "completion_tokens": 350,
                "total_tokens": 4350,
                "prompt_tokens_details": {"cached_tokens": 3200},
                "completion_tokens_details": {"reasoning_tokens": 120},
            }
        }
    }
    u = extract_protocol_usage(chat_resp)
    assert u.protocol == "openai"
    assert u.input_tokens == 4000
    assert u.output_tokens == 350
    assert u.cached_input_tokens == 3200
    assert u.reasoning_tokens == 120
    assert u.cache_field_present is True

    # OpenAI Responses API style with explicit 0 cached_tokens
    responses_api = {
        "usage": {
            "input_tokens": 2500,
            "output_tokens": 200,
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens_details": {"reasoning_tokens": 50},
        }
    }
    u2 = extract_protocol_usage(responses_api)
    assert u2.protocol == "openai"
    assert u2.input_tokens == 2500
    assert u2.cached_input_tokens == 0
    assert u2.cache_field_present is True

    # Relay omitted cached_tokens -> cache_field_present MUST be False
    relay_no_cache = {
        "usage": {
            "prompt_tokens": 3000,
            "completion_tokens": 180,
            "total_tokens": 3180,
        }
    }
    u3 = extract_protocol_usage(relay_no_cache)
    assert u3.protocol == "openai"
    assert u3.input_tokens == 3000
    assert u3.cached_input_tokens is None
    assert u3.cache_field_present is False


def test_extract_anthropic_usage():
    ant_resp = SimpleNamespace(
        raw_completion=SimpleNamespace(
            usage=SimpleNamespace(
                input_tokens=600,
                output_tokens=240,
                cache_read_input_tokens=4200,
                cache_creation_input_tokens=1200,
            )
        )
    )
    u = extract_protocol_usage(ant_resp)
    assert u.protocol == "anthropic"
    # Anthropic input_tokens excludes cache_read and cache_creation, so total input = 600 + 4200 + 1200 = 6000
    assert u.input_tokens == 6000
    assert u.output_tokens == 240
    assert u.cached_input_tokens == 4200
    assert u.cache_creation_tokens == 1200
    assert u.cache_field_present is True

    # Ephemeral 5m/1h breakdown fallback
    ant_ephemeral = {
        "usage": {
            "input_tokens": 500,
            "output_tokens": 100,
            "cache_read_input_tokens": 0,
            "cache_creation": {
                "ephemeral_5m_input_tokens": 800,
                "ephemeral_1h_input_tokens": 200,
            },
        }
    }
    u2 = extract_protocol_usage(ant_ephemeral)
    assert u2.protocol == "anthropic"
    assert u2.cache_creation_tokens == 1000
    assert u2.input_tokens == 1500
    assert u2.cached_input_tokens == 0
    assert u2.cache_field_present is True


def test_extract_deepseek_usage():
    ds_resp = {
        "usage": {
            "prompt_tokens": 5000,
            "completion_tokens": 410,
            "prompt_cache_hit_tokens": 4100,
            "prompt_cache_miss_tokens": 900,
            "completion_tokens_details": {"reasoning_tokens": 210},
        }
    }
    u = extract_protocol_usage(ds_resp)
    assert u.protocol == "deepseek"
    assert u.input_tokens == 5000
    assert u.output_tokens == 410
    assert u.cached_input_tokens == 4100
    assert u.reasoning_tokens == 210
    assert u.cache_field_present is True


def test_extract_gemini_snake_and_camel_usage():
    gem_snake = SimpleNamespace(
        raw_completion=SimpleNamespace(
            usage_metadata=SimpleNamespace(
                prompt_token_count=3600,
                cached_content_token_count=2800,
                candidates_token_count=300,
                thoughts_token_count=90,
                total_token_count=3990,
            )
        )
    )
    u = extract_protocol_usage(gem_snake)
    assert u.protocol == "gemini"
    assert u.input_tokens == 3600
    assert u.cached_input_tokens == 2800
    assert u.output_tokens == 390
    assert u.reasoning_tokens == 90
    assert u.total_tokens == 3990
    assert u.cache_field_present is True

    gem_camel = {
        "usageMetadata": {
            "promptTokenCount": 2000,
            "cachedContentTokenCount": 1500,
            "candidatesTokenCount": 150,
            "thoughtsTokenCount": 40,
            "totalTokenCount": 2190,
        }
    }
    u2 = extract_protocol_usage(gem_camel)
    assert u2.protocol == "gemini"
    assert u2.input_tokens == 2000
    assert u2.cached_input_tokens == 1500
    assert u2.output_tokens == 190
    assert u2.reasoning_tokens == 40
    assert u2.cache_field_present is True


# ---------------------------------------------------------------------------
# 3. >64KB Binary Folding, Secret Redaction & Prompt Fingerprints
# ---------------------------------------------------------------------------

def test_binary_folding_and_secret_scrubbing():
    huge_text = "A" * (BINARY_FOLD_THRESHOLD_BYTES + 128)
    folded = fold_large_payload(huge_text)
    assert folded.startswith("<folded-binary size=")
    assert "sha256=" in folded
    assert len(folded) < 100

    data_uri = "prefix data:image/png;base64," + ("iVBORw0KGgoAAAANSUhEUg" * 20) + " suffix"
    folded_uri = fold_large_payload(data_uri)
    assert "<folded-binary size=" in folded_uri
    assert "iVBORw0KGgo" not in folded_uri

    raw_bytes = b"\x89PNG\r\n" * 500
    folded_bytes = fold_large_payload(raw_bytes)
    assert folded_bytes.startswith(f"<folded-binary size={len(raw_bytes)} sha256=")

    secret_text = "Authorization: Bearer sk-live-supersecret1234567890abcd key=AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz"
    scrubbed = fold_large_payload(secret_text)
    assert "supersecret" not in scrubbed
    assert "AIzaSy" not in scrubbed
    assert "[REDACTED]" in scrubbed

    fp1 = compute_prompt_fingerprints(
        system_prompt="You are a warm companion." + huge_text,
        tools=[{"name": "send_note", "parameters": {"type": "object"}}],
        history_head=[{"role": "user", "content": data_uri}],
    )
    fp2 = compute_prompt_fingerprints(
        system_prompt="You are a warm companion." + huge_text,
        tools=[{"name": "send_note", "parameters": {"type": "object"}}],
        history_head=[{"role": "user", "content": data_uri}],
    )
    assert len(fp1.zone_a_hash) == 16
    assert len(fp1.tools_hash) == 16
    assert len(fp1.zone_b_prefix_hash) == 16
    assert fp1 == fp2


# ---------------------------------------------------------------------------
# 4. Thread-Safe Rolling JSONL Persistence, Rotation & Window Aggregation
# ---------------------------------------------------------------------------

def test_jsonl_persistence_thread_safety_rotation_and_summary(tmp_path: Path):
    base_now = datetime(2026, 12, 26, 12, 0, 0, tzinfo=timezone.utc)
    store = TokenCacheTelemetryStore(tmp_path, retention_days=30, max_daily_bytes=8192)

    # Create an expired 45-day-old shard that MUST be pruned
    shard_dir = tmp_path / "token_cache_telemetry"
    shard_dir.mkdir(parents=True, exist_ok=True)
    old_shard = shard_dir / "2026-11-01.jsonl"
    old_shard.write_text('{"id":"old","ts":"2026-11-01T00:00:00Z"}\n', encoding="utf-8")

    # Concurrent multi-threaded writes
    def _worker(idx: int):
        ts = base_now - timedelta(hours=idx % 6)
        store.record_call(
            usage={
                "prompt_tokens": 4000,
                "completion_tokens": 200,
                "prompt_tokens_details": {"cached_tokens": 3000},
            },
            fingerprints={"zone_a_hash": "aaaa1111aaaa1111", "tools_hash": "bbbb2222bbbb2222", "zone_b_prefix_hash": "cccc3333cccc3333"},
            session_key="sess-1",
            provider_id="openai-relay",
            model_id="gpt-5",
            task_kind="conversation.reply" if idx % 2 == 0 else "laya.turn",
            prompt_cache_key_present=True,
            ttft_ms=320 + idx * 5,
            latency_ms=1100 + idx * 10,
            timestamp=ts,
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(_worker, range(20)))

    # Add an older 5-day-ago event and a 20-day-ago event to test 24h / 7d / 30d windows
    store.record_call(
        usage={"input_tokens": 1000, "output_tokens": 150, "cache_read_input_tokens": 1000, "cache_creation_input_tokens": 0},
        session_key="sess-2",
        provider_id="anthropic-main",
        model_id="claude-sonnet",
        task_kind="proactive.compose",
        prompt_cache_key_present=True,
        ttft_ms=500,
        latency_ms=1800,
        timestamp=base_now - timedelta(days=5),
    )
    store.record_call(
        usage={"prompt_cache_hit_tokens": 500, "prompt_cache_miss_tokens": 500, "completion_tokens": 100},
        session_key="sess-3",
        provider_id="deepseek-main",
        model_id="deepseek-chat",
        task_kind="screen.interpretation",
        prompt_cache_key_present=True,
        ttft_ms=400,
        latency_ms=1500,
        timestamp=base_now - timedelta(days=20),
    )

    assert store.flush(timeout=5.0) is True
    assert not old_shard.exists(), "Expired >30d JSONL shard must be pruned automatically"

    # Reload from disk in a brand-new store instance
    reloaded = TokenCacheTelemetryStore(tmp_path, retention_days=30)
    try:
        s24 = reloaded.summary(range_key="24h", now=base_now)
        s7d = reloaded.summary(range_key="7d", now=base_now)
        s30d = reloaded.summary(range_key="30d", now=base_now)

        assert s24["totals"]["calls"] == 20
        assert s24["totals"]["input_tokens"] == 80000
        assert s24["totals"]["cached_input_tokens"] == 60000
        assert s24["totals"]["cache_hit_rate"] == 75.0
        assert s24["totals"]["estimated_saved_input_tokens"] == 60000
        assert s24["totals"]["p50_ttft_ms"] is not None
        assert s24["totals"]["p95_latency_ms"] >= s24["totals"]["p50_latency_ms"]

        task_labels = {row["task_kind"]: row["label"] for row in s24["by_task"]}
        assert task_labels["main_chat"] == "主对话聊天"
        assert task_labels["decision_laya"] == "Laya 判断决策"

        assert s7d["totals"]["calls"] == 21
        assert s30d["totals"]["calls"] == 22
        assert {row["task_kind"] for row in s30d["by_task"]} == {"main_chat", "decision_laya", "proactive", "vision"}

        # Verify zero secret text leaked in JSONL files
        all_jsonl = "\n".join(p.read_text(encoding="utf-8") for p in shard_dir.glob("*.jsonl"))
        assert "sk-" not in all_jsonl
    finally:
        store.close()
        reloaded.close()


# ---------------------------------------------------------------------------
# 5. All 8 Chinese Cache-Miss Root-Cause Diagnostics
# ---------------------------------------------------------------------------

def _mk_event(
    *,
    ts: datetime,
    session_key: str = "s1",
    provider_id: str = "openai-relay",
    model_id: str = "gpt-5",
    input_tokens: int = 4000,
    cached_tokens: int | None = 3600,
    cache_present: bool = True,
    zone_a: str = "aaaaaaaaaaaaaaaa",
    tools: str = "bbbbbbbbbbbbbbbb",
    zone_b: str = "cccccccccccccccc",
    pck: bool = True,
) -> TokenCacheEvent:
    if cache_present:
        usage = {
            "prompt_tokens": input_tokens,
            "completion_tokens": 120,
            "prompt_tokens_details": {"cached_tokens": cached_tokens},
        }
    else:
        usage = {
            "prompt_tokens": input_tokens,
            "completion_tokens": 120,
        }
    return TokenCacheEvent.build(
        usage=usage,
        fingerprints={"zone_a_hash": zone_a, "tools_hash": tools, "zone_b_prefix_hash": zone_b},
        session_key=session_key,
        provider_id=provider_id,
        model_id=model_id,
        task_kind="main_chat",
        prompt_cache_key_present=pck,
        ttft_ms=300,
        latency_ms=900,
        timestamp=ts,
    )


def test_diagnose_all_eight_chinese_root_causes():
    assert len(CACHE_CAUSE_META) == 8
    t0 = datetime(2026, 12, 26, 10, 0, 0, tzinfo=timezone.utc)
    baseline = _mk_event(ts=t0, cached_tokens=3600)

    # 1. Zone A changed
    r1 = diagnose_cache_health([
        baseline,
        _mk_event(ts=t0 + timedelta(seconds=30), cached_tokens=200, zone_a="1111111111111111"),
    ])
    assert r1["events"][0]["causes"][0]["code"] == "zone_a_changed"
    assert r1["events"][0]["causes"][0]["label"] == "系统提示词（Zone A）前缀变动"

    # 2. Tools changed
    r2 = diagnose_cache_health([
        baseline,
        _mk_event(ts=t0 + timedelta(seconds=30), cached_tokens=200, tools="2222222222222222"),
    ])
    assert r2["events"][0]["causes"][0]["code"] == "tools_changed"
    assert r2["events"][0]["causes"][0]["label"] == "工具声明列表发生抖动"

    # 3. Zone B prefix diverged
    r3 = diagnose_cache_health([
        baseline,
        _mk_event(ts=t0 + timedelta(seconds=30), cached_tokens=200, zone_b="3333333333333333"),
    ])
    assert r3["events"][0]["causes"][0]["code"] == "zone_b_prefix_diverged"
    assert r3["events"][0]["causes"][0]["label"] == "历史对话头部发生截断或重排"

    # 4. Provider or model switched
    r4 = diagnose_cache_health([
        baseline,
        _mk_event(ts=t0 + timedelta(seconds=30), cached_tokens=0, provider_id="backup-oai", model_id="gpt-4.1"),
    ])
    assert r4["events"][0]["causes"][0]["code"] == "provider_or_model_switched"
    assert r4["events"][0]["causes"][0]["label"] == "渠道或模型发生切换"

    # 5. Missing prompt_cache_key
    r5 = diagnose_cache_health([
        baseline,
        _mk_event(ts=t0 + timedelta(seconds=30), cached_tokens=0, pck=False),
    ])
    assert any(c["code"] == "missing_prompt_cache_key" for c in r5["events"][0]["causes"])
    assert any(c["label"] == "未传递或未启用 prompt_cache_key" for c in r5["events"][0]["causes"])

    # 6. TTL expired
    r6 = diagnose_cache_health([
        baseline,
        _mk_event(ts=t0 + timedelta(seconds=900), cached_tokens=0),
    ], ttl_seconds=300)
    assert r6["events"][0]["causes"][0]["code"] == "ttl_expired"
    assert r6["events"][0]["causes"][0]["label"] == "间隔超过缓存 TTL 自然冷却过期"

    # 7. Missing cache telemetry field
    r7 = diagnose_cache_health([
        baseline,
        _mk_event(ts=t0 + timedelta(seconds=30), cache_present=False),
    ])
    assert r7["events"][0]["causes"][0]["code"] == "missing_cache_telemetry"
    assert r7["events"][0]["causes"][0]["label"] == "中转或接口未返回 cached_tokens 统计字段"

    # 8. Upstream replica routing or early eviction (all local fingerprints match within TTL)
    r8 = diagnose_cache_health([
        baseline,
        _mk_event(ts=t0 + timedelta(seconds=30), cached_tokens=0, pck=True),
    ], ttl_seconds=300)
    assert r8["events"][0]["causes"][0]["code"] == "upstream_replica_or_eviction"
    assert r8["events"][0]["causes"][0]["label"] == "上游节点路由漂移或缓存被提前驱逐"

    # Verify constructive Chinese hints NEVER suggest downgrading models or shrinking context length
    forbidden_advice = ("降低模型", "换更便宜的模型", "缩短上下文长度", "减少历史条数")
    for meta in CACHE_CAUSE_META.values():
        for bad in forbidden_advice:
            assert bad not in meta["hint"]


def test_diagnose_healthy_session_has_zero_false_alarms():
    t0 = datetime(2026, 12, 26, 10, 0, 0, tzinfo=timezone.utc)
    events = [
        _mk_event(ts=t0 + timedelta(seconds=20 * i), cached_tokens=3400)
        for i in range(5)
    ]
    report = diagnose_cache_health(events)
    assert report["miss_count"] == 0
    assert report["health"]["status"] == "healthy"
    assert report["overall_cache_hit_rate"] == 85.0


def test_normalize_task_kind_covers_all_categories():
    assert normalize_task_kind("conversation.reply") == "main_chat"
    assert normalize_task_kind("laya.decision") == "decision_laya"
    assert normalize_task_kind("conversation.image_narration") == "vision"
    assert normalize_task_kind("proactive.compose") == "proactive"
    assert normalize_task_kind("memory.reflect") == "memory"
    assert normalize_task_kind("custom.misc") == "background"
    assert set(TASK_KIND_LABELS.keys()) == {
        "main_chat", "decision_laya", "vision", "proactive", "memory", "background"
    }


# ---------------------------------------------------------------------------
# 6. Authenticated HTTP Endpoints & Passive Core Reply Hook
# ---------------------------------------------------------------------------

class _FakeRequest:
    def __init__(self, username="admin", query=None):
        self.username = username
        self.query = query or {}


def test_token_cache_web_api_endpoints_and_core_hook(tmp_path: Path):
    async def _run():
        fixed_now = datetime(2026, 12, 26, 14, 0, 0, tzinfo=timezone.utc)
        fake_runtime = SimpleNamespace(data_root=tmp_path)
        controller = SimpleNamespace(
            data_root=tmp_path,
            runtime=None,  # verify works even before SQLite runtime opens
            _terminated=False,
            now=lambda: fixed_now,
        )
        api = TokenCacheWebAPI(controller)

        # Record via passive core reply hook (shared directory with controller!)
        state = {
            "runtime": fake_runtime,
            "context": SimpleNamespace(key="qq:private:u1"),
            "_prompt_cache_key_present": True,
            "record": {
                "ttft_ms": 280,
                "request_hook_signature": {
                    "system_hash": "1111222233334444",
                    "tools_hash": "5555666677778888",
                    "context_sequence_hash": "9999aaaabbbbcccc",
                },
            },
        }
        raw_openai_resp = SimpleNamespace(
            raw_completion=SimpleNamespace(
                usage=SimpleNamespace(
                    prompt_tokens=5000,
                    completion_tokens=300,
                    prompt_tokens_details=SimpleNamespace(cached_tokens=4000),
                )
            )
        )
        ev1 = observe_core_reply_request(
            state,
            {
                "position": 1,
                "state": "returned",
                "provider": "openai-relay",
                "provider_model": "gpt-5",
                "latency_ms": 950,
                "ttft_ms": 280,
                "finished_at": (fixed_now - timedelta(seconds=60)).isoformat(),
            },
            response=raw_openai_resp,
        )
        assert ev1 is not None
        assert ev1.cache_hit_rate == 80.0

        # Second turn with Zone A change -> cache miss
        raw_miss_resp = SimpleNamespace(
            raw_completion=SimpleNamespace(
                usage=SimpleNamespace(
                    prompt_tokens=5200,
                    completion_tokens=260,
                    prompt_tokens_details=SimpleNamespace(cached_tokens=200),
                )
            )
        )
        ev2 = observe_core_reply_request(
            state,
            {
                "position": 2,
                "state": "returned",
                "provider": "openai-relay",
                "provider_model": "gpt-5",
                "latency_ms": 1400,
                "ttft_ms": 510,
                "finished_at": (fixed_now - timedelta(seconds=10)).isoformat(),
                "signature": {
                    "system_hash": "deadbeef12345678",
                    "tools_hash": "5555666677778888",
                    "context_sequence_hash": "9999aaaabbbbcccc",
                },
            },
            response=raw_miss_resp,
        )
        assert ev2 is not None

        # 1. Authenticated summary
        with patch("astrbot_host.token_cache_api.request", _FakeRequest("admin", {"range": "24h"})):
            res = await api.summary()
        assert res["status"] == "ok"
        assert res["data"]["totals"]["calls"] == 2
        assert res["data"]["totals"]["cached_input_tokens"] == 4200
        assert res["data"]["totals"]["input_tokens"] == 10200

        # 2. Authenticated diagnose
        with patch("astrbot_host.token_cache_api.request", _FakeRequest("admin", {"limit": "30"})):
            diag = await api.diagnose()
        assert diag["status"] == "ok"
        assert diag["data"]["miss_count"] == 1
        assert diag["data"]["events"][0]["causes"][0]["code"] == "zone_a_changed"

        # 3. Authenticated recent with task filter
        with patch("astrbot_host.token_cache_api.request", _FakeRequest("admin", {"limit": "40", "task": "main_chat"})):
            rec = await api.recent()
        assert rec["status"] == "ok"
        assert len(rec["data"]["items"]) == 2
        assert rec["data"]["items"][0]["task_label"] == "主对话聊天"

        # 4. Invalid query parameters rejected cleanly
        with patch("astrbot_host.token_cache_api.request", _FakeRequest("admin", {"range": "999d"})):
            bad = await api.summary()
        assert bad["status"] == "error"
        assert bad["message"] == "token_cache_request_invalid"

        # 5. Unauthenticated request blocked
        with patch("astrbot_host.token_cache_api.request", _FakeRequest("", {"range": "24h"})):
            unauth = await api.summary()
        assert unauth["status"] == "error"
        assert unauth["message"] == "dashboard_identity_required"

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 7. Zone B Head Prefix Stability, Stateless Isolation, Group Window Key,
#    Upstream Replica Miss, Aux/Vision/Laya Hooks & Legacy v1 Compatibility
# ---------------------------------------------------------------------------

def test_zone_b_prefix_hash_stable_across_append_growth_and_detects_head_truncation():
    from astrbot_host.core_reply_telemetry import _history_head_hash_for_messages

    # Simulate an append-only conversation growing from 4 messages to 40 messages
    messages = [
        {"role": "system", "content": "Stable Zone A system prompt"},
        {"role": "user", "content": "opening user message"},
        {"role": "assistant", "content": "opening assistant reply"},
        {"role": "user", "content": "turn 2 user prompt"},
    ]
    h_turn2 = _history_head_hash_for_messages(messages)
    assert len(h_turn2) == 16

    for turn in range(3, 22):
        messages.append({"role": "assistant", "content": f"reply {turn - 1}"})
        messages.append({"role": "user", "content": f"user message {turn}"})
        assert _history_head_hash_for_messages(messages) == h_turn2, (
            f"Append-only growth at turn {turn} must NEVER mutate zone_b_prefix_hash"
        )

    # Now truncate the opening history turn (sliding-window head trim) -> MUST change!
    trimmed = [messages[0], *messages[3:]]
    h_trimmed = _history_head_hash_for_messages(trimmed)
    assert h_trimmed != h_turn2
    assert len(h_trimmed) == 16


def test_compute_prompt_fingerprints_ignores_unstable_context_sequence_hash():
    fp1 = compute_prompt_fingerprints(
        existing_signature={
            "system_hash": "aaaa1111bbbb2222",
            "tools_hash": "cccc3333dddd4444",
            "context_sequence_hash": "1111111111111111",
        }
    )
    fp2 = compute_prompt_fingerprints(
        existing_signature={
            "system_hash": "aaaa1111bbbb2222",
            "tools_hash": "cccc3333dddd4444",
            "context_sequence_hash": "2222222222222222",
        }
    )
    # Full-history rolling context_sequence_hash MUST NOT be misused as zone_b_prefix_hash
    assert fp1.zone_b_prefix_hash == ""
    assert fp2.zone_b_prefix_hash == ""


def test_stateless_sidecall_isolated_from_main_chat_and_resolves_model(tmp_path: Path):
    from astrbot_host.core_reply_telemetry import (
        CORE_REPLY_TELEMETRY_EXTRA,
        observe_core_stateless_request,
    )

    fixed_now = datetime(2026, 12, 27, 0, 42, 0, tzinfo=timezone.utc)
    fake_runtime = SimpleNamespace(data_root=tmp_path)
    state = {
        "runtime": fake_runtime,
        "context": SimpleNamespace(
            key="speaker-1-ctx-key",
            scope=SimpleNamespace(key="group:10001"),
        ),
        "_cache_session_key": "conv-cid-10001",
        "_prompt_cache_key_present": True,
        "_token_cache_emitted": set(),
        "_token_cache_request_meta": {1: {"zone_b_prefix_hash": "777788889999aaaa"}},
        "_hook_zone_b_prefix_hash": "777788889999aaaa",
        "now": lambda: fixed_now,
        "submit": None,
        "response_ids": set(),
        "record": {
            "requests": [],
            "ttft_ms": 5800,
            "generation_finished_at": None,
        },
    }

    # Main chat turn 1 (97K input, 90.7% hit)
    main_resp = SimpleNamespace(
        raw_completion=SimpleNamespace(
            usage=SimpleNamespace(
                prompt_tokens=97390,
                completion_tokens=969,
                prompt_tokens_details=SimpleNamespace(cached_tokens=88318),
            )
        )
    )
    ev_main = observe_core_reply_request(
        state,
        {
            "position": 1,
            "state": "returned",
            "provider": "relay-oai/chat-model-a",
            "provider_model": "chat-model-a",
            "latency_ms": 8437,
            "ttft_ms": 5875,
            "finished_at": fixed_now.isoformat(),
            "signature": {
                "system_hash": "250af1016976877b",
                "tools_hash": "b5deea1ca4ada2a6",
            },
        },
        response=main_resp,
    )
    assert ev_main is not None
    assert ev_main.task_kind == "main_chat"
    assert ev_main.session_key == "conv-cid-10001"

    # Stateless side-call 17s later (1,828 tokens, no provider_model on response)
    fake_event = SimpleNamespace(
        get_extra=lambda k, d=None: state if k == CORE_REPLY_TELEMETRY_EXTRA else d,
    )
    fake_provider = SimpleNamespace(
        provider_config={"id": "relay-oai/chat-model-a"},
        get_model=lambda: "chat-model-a",
    )
    voice_resp = SimpleNamespace(
        role="assistant",
        raw_completion=SimpleNamespace(
            usage=SimpleNamespace(
                prompt_tokens=1828,
                completion_tokens=1779,
                prompt_tokens_details=SimpleNamespace(cached_tokens=0),
            )
        ),
    )
    state["now"] = lambda: fixed_now + timedelta(seconds=17)
    observe_core_stateless_request(
        fake_event,
        fake_provider,
        messages=[
            {"role": "system", "content": "voice authoring system prompt"},
            {"role": "user", "content": "hello"},
        ],
        response=voice_resp,
        latency_ms=10328,
        ttft_ms=3453,
    )

    store = TokenCacheTelemetryStore(tmp_path)
    summary = store.summary(range_key="24h", now=fixed_now + timedelta(minutes=1))
    diag = store.diagnose(limit=30, now=fixed_now + timedelta(minutes=1))

    # Zero unlabeled model rows
    model_ids = {row["model_id"] for row in summary["by_model"]}
    assert model_ids == {"chat-model-a"}
    # Distinct tasks: main_chat + background
    task_kinds = {row["task_kind"] for row in summary["by_task"]}
    assert task_kinds == {"main_chat", "background"}
    # Zero false-positive Zone A / Tools / Zone B alarms
    assert diag["miss_count"] == 0
    assert diag["cause_counts"] == []


def test_group_window_shared_session_and_upstream_replica_miss_diagnosis(tmp_path: Path):
    t0 = datetime(2026, 12, 27, 0, 50, 24, tzinfo=timezone.utc)
    fake_runtime = SimpleNamespace(data_root=tmp_path)

    # Two different group speakers sharing the exact same conversation cid
    for speaker_key, cached, delta_s in [
        ("speaker-A", 89000, 0),
        ("speaker-B", 0, 39),
    ]:
        state = {
            "runtime": fake_runtime,
            "context": SimpleNamespace(key=speaker_key, scope=SimpleNamespace(key="group:10001")),
            "_cache_session_key": "cid-group-10001",
            "_prompt_cache_key_present": True,
            "_token_cache_request_meta": {1: {"zone_b_prefix_hash": "aabbccdd11223344"}},
            "record": {},
        }
        resp = SimpleNamespace(
            raw_completion=SimpleNamespace(
                usage=SimpleNamespace(
                    prompt_tokens=97751,
                    completion_tokens=785,
                    prompt_tokens_details=SimpleNamespace(cached_tokens=cached),
                )
            )
        )
        ev = observe_core_reply_request(
            state,
            {
                "position": 1,
                "state": "returned",
                "provider": "relay-oai/chat-model-a",
                "provider_model": "chat-model-a",
                "latency_ms": 8297,
                "ttft_ms": 6782,
                "finished_at": (t0 + timedelta(seconds=delta_s)).isoformat(),
                "signature": {
                    "system_hash": "250af1016976877b",
                    "tools_hash": "b5deea1ca4ada2a6",
                },
            },
            response=resp,
        )
        assert ev is not None
        assert ev.session_key == "cid-group-10001"

    store = TokenCacheTelemetryStore(tmp_path)
    diag = store.diagnose(limit=30, now=t0 + timedelta(minutes=1))
    assert diag["miss_count"] == 1
    assert diag["events"][0]["gap_seconds"] == 39.0
    codes = [c["code"] for c in diag["events"][0]["causes"]]
    assert codes == ["upstream_replica_or_eviction"]
    assert diag["events"][0]["causes"][0]["label"] == "上游节点路由漂移或缓存被提前驱逐"


def test_model_inference_from_provider_tail_and_stateless_stream_isolation(tmp_path: Path):
    shard_dir = tmp_path / "token_cache_telemetry"
    shard_dir.mkdir(parents=True, exist_ok=True)
    # Greenfield v1 JSONL records: blank model_id inferred from provider_id tail,
    # stateless background side-call isolated on its own session/task stream.
    lines = [
        '{"v":1,"id":"e1","ts":"2026-12-27T00:41:57Z","ep":1798332117.0,"sk":"c29642bb","pid":"relay-oai/chat-model-a","mid":"chat-model-a","proto":"openai","tk":"main_chat","rtk":"main_chat","in":97390,"out":969,"cin":88318,"ccr":null,"rsn":889,"cfp":true,"za":"250af1016976877b","th":"b5deea1ca4ada2a6","zb":"5189d1f25bf35eed","pck":true,"ttft":5875,"lat":8437,"st":"ok"}',
        '{"v":1,"id":"e2","ts":"2026-12-27T00:42:15Z","ep":1798332135.0,"sk":"stateless:background:c29642bb","pid":"relay-oai/chat-model-a","mid":"","proto":"openai","tk":"background","rtk":"background","in":1828,"out":1779,"cin":0,"ccr":null,"rsn":1744,"cfp":true,"za":"1fc16a4a83332d4e","th":"","zb":"","pck":false,"ttft":3453,"lat":10328,"st":"ok"}',
        '{"v":1,"id":"e3","ts":"2026-12-27T00:42:55Z","ep":1798332175.0,"sk":"c29642bb","pid":"relay-oai/chat-model-a","mid":"chat-model-a","proto":"openai","tk":"main_chat","rtk":"main_chat","in":97500,"out":800,"cin":0,"ccr":null,"rsn":700,"cfp":true,"za":"250af1016976877b","th":"b5deea1ca4ada2a6","zb":"5189d1f25bf35eed","pck":true,"ttft":6100,"lat":9000,"st":"ok"}',
    ]
    (shard_dir / "2026-12-27.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")

    store = TokenCacheTelemetryStore(tmp_path)
    try:
        now = datetime(2026, 12, 27, 1, 0, 0, tzinfo=timezone.utc)
        summary = store.summary(range_key="24h", now=now)
        diag = store.diagnose(limit=30, now=now)

        assert [row["model_id"] for row in summary["by_model"]] == ["chat-model-a"]
        cause_codes = {item["code"] for item in diag["cause_counts"]}
        assert "zone_b_prefix_diverged" not in cause_codes
        assert "zone_a_changed" not in cause_codes
        assert "tools_changed" not in cause_codes
        assert "upstream_replica_or_eviction" in cause_codes
    finally:
        store.close()


def test_aux_llm_vision_and_laya_telemetry_hooks_record_distinct_tasks(tmp_path: Path):
    from astrbot_host.aux_llm import safe_aux_text_chat
    from astrbot_host.laya_client import LayaDecisionClient

    class _FakeAuxProvider:
        provider_config = {"id": "relay-vision/vision-model-fast", "model": "vision-model-fast"}

        def get_model(self):
            return "vision-model-fast"

        async def text_chat(self, **kwargs):
            return SimpleNamespace(
                role="assistant",
                completion_text="一张傍晚窗边的照片",
                raw_completion=SimpleNamespace(
                    usage_metadata=SimpleNamespace(
                        prompt_token_count=2200,
                        cached_content_token_count=1100,
                        candidates_token_count=80,
                        total_token_count=2280,
                    )
                ),
            )

    async def _run():
        # 1. Image call auto-infers task_kind="vision" even without controller
        await safe_aux_text_chat(
            _FakeAuxProvider(),
            prompt="描述这张图",
            image_urls=["data:image/png;base64,iVBORw0KGgo="],
            storage_dir=tmp_path,
        )
        # 2. Text-only aux call records task_kind="background"
        await safe_aux_text_chat(
            _FakeAuxProvider(),
            prompt="总结要点",
            storage_dir=tmp_path,
        )

    asyncio.run(_run())

    # 3. Laya decision call records task_kind="decision_laya" without triggering false cache-miss alarms
    laya = LayaDecisionClient(
        mode="gemini_decision",
        endpoint="https://example.test/v1beta/decisions",
        model="decision-model-fast",
        telemetry_storage_dir=tmp_path,
    )
    laya._emit_laya_telemetry(elapsed_ms=840, raw_body='{"answers":{"action":{"choice":"reply"}}}', status="ok")

    store = TokenCacheTelemetryStore(tmp_path)
    summary = store.summary(range_key="24h")
    task_map = {row["task_kind"]: row["calls"] for row in summary["by_task"]}
    assert task_map == {"vision": 1, "background": 1, "decision_laya": 1}

    # Count-only Laya decision call must NOT spam missing_cache_telemetry alarms
    diag = store.diagnose(limit=30)
    assert diag["miss_count"] == 0


def test_prompt_cache_key_detection_matches_provider_wire_emission_rules(tmp_path: Path):
    from astrbot_host.token_cache_api import _provider_emits_prompt_cache_key

    relay_auto = SimpleNamespace(provider_config={
        "api_base": "https://relay.example.test/v1",
        "enable_prompt_cache_key": "auto",
    })
    relay_on = SimpleNamespace(provider_config={
        "api_base": "https://relay.example.test/v1",
        "enable_prompt_cache_key": "on",
    })
    relay_custom = SimpleNamespace(provider_config={
        "api_base": "https://relay.example.test/v1",
        "enable_prompt_cache_key": "off",
        "custom_extra_body": {"prompt_cache_key": "pinned-key"},
    })
    official_auto = SimpleNamespace(provider_config={
        "api_base": "https://api.openai.com/v1",
        "enable_prompt_cache_key": "auto",
    })
    official_off = SimpleNamespace(provider_config={
        "api_base": "https://api.openai.com/v1",
        "enable_prompt_cache_key": "off",
    })

    # Third-party relay with "auto" does NOT emit prompt_cache_key on the wire
    assert _provider_emits_prompt_cache_key(relay_auto, has_conv_id=True) is False
    # Explicit "on" emits when conversation id is present
    assert _provider_emits_prompt_cache_key(relay_on, has_conv_id=True) is True
    assert _provider_emits_prompt_cache_key(relay_on, has_conv_id=False) is False
    # Explicit custom_extra_body.prompt_cache_key always counts as present
    assert _provider_emits_prompt_cache_key(relay_custom, has_conv_id=False) is True
    # Official OpenAI endpoint auto-emits unless turned off
    assert _provider_emits_prompt_cache_key(official_auto, has_conv_id=True) is True
    assert _provider_emits_prompt_cache_key(official_off, has_conv_id=True) is False

    # Blank api_base on non-OpenAI or unknown providers must NEVER return True
    anthropic_blank = SimpleNamespace(provider_config={"type": "anthropic_chat_completion"})
    gemini_blank = SimpleNamespace(provider_config={"type": "googlegenai_chat_completion"})
    deepseek_blank = SimpleNamespace(provider_config={"type": "deepseek_chat_completion"})
    unknown_blank = SimpleNamespace(provider_config={})
    openai_blank = SimpleNamespace(provider_config={"type": "openai_chat_completion"})
    assert _provider_emits_prompt_cache_key(anthropic_blank, has_conv_id=True) is False
    assert _provider_emits_prompt_cache_key(gemini_blank, has_conv_id=True) is False
    assert _provider_emits_prompt_cache_key(deepseek_blank, has_conv_id=True) is False
    assert _provider_emits_prompt_cache_key(unknown_blank, has_conv_id=True) is False
    assert _provider_emits_prompt_cache_key(openai_blank, has_conv_id=True) is True
    assert _provider_emits_prompt_cache_key(openai_blank, has_conv_id=False) is False


# ---------------------------------------------------------------------------
# 8. Storage Topology, Hit-Rate Denominator, Non-Blocking I/O & Edge Cases
# ---------------------------------------------------------------------------

def test_unified_runtime_storage_dir_prevents_parent_split_brain(tmp_path: Path):
    """Real StagingController / MultiController topology: controller.data_root != runtime._data_root."""
    from astrbot_host.aux_llm import safe_aux_text_chat
    from astrbot_host.laya_client import LayaDecisionClient, build_laya_decision_service
    from companion_v2.storage.runtime import StorageRuntime

    parent_root = tmp_path / "plugin_data"
    profile_root = parent_root / "profiles" / "role-alpha"
    runtime_root = profile_root / "runtime"
    runtime_root.mkdir(parents=True, exist_ok=True)

    reset_default_telemetry_storage_dir()
    close_all_stores()
    real_runtime = StorageRuntime.open(data_root=runtime_root, installation_id="inst-alpha")
    try:
        fixed_now = datetime.now(timezone.utc)
        controller = SimpleNamespace(
            data_root=parent_root,
            profile_root=profile_root,
            runtime=None,  # Before runtime opens
            _terminated=False,
            now=lambda: fixed_now,
        )

        # TokenCacheWebAPI.__init__ must NOT poison _DEFAULT_STORAGE_DIR with parent data_root
        api = TokenCacheWebAPI(controller)
        assert get_default_telemetry_storage_dir() is None

        # Open runtime and build LayaDecisionService with parent_root + runtime
        controller.runtime = real_runtime
        laya_svc = build_laya_decision_service(
            parent_root,
            runtime=real_runtime,
            client_factory=LayaDecisionClient,
        )
        # Global default MUST point to runtime_root, NEVER parent_root!
        assert get_default_telemetry_storage_dir() == runtime_root.resolve()
        # Proxy preserves LayaDecisionClient capability attributes and injects telemetry_storage_dir
        assert getattr(laya_svc.client_factory, "supports_lane_isolation", False) is True
        assert getattr(laya_svc.client_factory, "supports_question_chunking", False) is True
        built_client = laya_svc.client_factory(
            mode="gemini_decision",
            endpoint="https://example.test/v1",
            model="decision-fast",
        )
        assert built_client.telemetry_storage_dir == runtime_root.resolve()

        # 1. Laya event
        built_client._emit_laya_telemetry(elapsed_ms=120, status="ok")

        # 2. Core reply event
        observe_core_reply_request(
            {"runtime": real_runtime, "context": SimpleNamespace(key="private:u1"), "record": {}},
            {
                "position": 1,
                "state": "returned",
                "provider": "openai/gpt-5",
                "provider_model": "gpt-5",
                "latency_ms": 600,
                "finished_at": fixed_now.isoformat(),
            },
            response=SimpleNamespace(
                raw_completion=SimpleNamespace(
                    usage=SimpleNamespace(
                        prompt_tokens=4000,
                        completion_tokens=200,
                        prompt_tokens_details=SimpleNamespace(cached_tokens=3200),
                    )
                )
            ),
        )

        # 3. Aux LLM with controller + 4. Vision aux via telemetry_storage_scope (no controller arg)
        class _FakeAux:
            provider_config = {"id": "aux/fast", "model": "fast"}

            async def text_chat(self, **kwargs):
                return SimpleNamespace(
                    role="assistant",
                    completion_text="ok",
                    raw_completion=SimpleNamespace(
                        usage=SimpleNamespace(prompt_tokens=500, completion_tokens=50)
                    ),
                )

        async def _run_calls():
            await safe_aux_text_chat(_FakeAux(), prompt="hi", controller=controller)
            with telemetry_storage_scope(runtime=real_runtime):
                await safe_aux_text_chat(_FakeAux(), prompt="see", image_urls=["data:image/png;base64,AAAA"])

            # 5. ModelGateway direct runtime event
            record_directory_event(
                real_runtime._data_root,
                usage={"prompt_tokens": 1000, "completion_tokens": 100, "prompt_tokens_details": {"cached_tokens": 800}},
                session_key="gw:bg:1",
                provider_id="gw/model",
                model_id="model",
                task_kind="memory.reflect",
                latency_ms=400,
                timestamp=fixed_now,
            )

            # Flush and verify via WebAPI both while runtime is open AND after runtime closes (profile_root fallback)
            get_store_for_directory(runtime_root).flush()
            with patch("astrbot_host.token_cache_api.request", _FakeRequest("admin", {"range": "24h"})):
                res_open = await api.summary()
            assert res_open["status"] == "ok"
            assert res_open["data"]["totals"]["calls"] == 5
            kinds = {row["task_kind"] for row in res_open["data"]["by_task"]}
            assert kinds == {"main_chat", "decision_laya", "background", "vision", "memory"}

            controller.runtime = None
            with patch("astrbot_host.token_cache_api.request", _FakeRequest("admin", {"range": "24h"})):
                res_closed = await api.summary()
            assert res_closed["status"] == "ok"
            assert res_closed["data"]["totals"]["calls"] == 5

        asyncio.run(_run_calls())
        # Parent plugin_data dir must NEVER have a split-brain telemetry shard directory
        assert not (parent_root / "token_cache_telemetry").exists()
        assert (runtime_root / "token_cache_telemetry").is_dir()
    finally:
        real_runtime.close()
        close_all_stores()
        reset_default_telemetry_storage_dir()


def test_cache_hit_rate_denominator_excludes_unreported_calls(tmp_path: Path):
    """1 OpenAI call (10K in, 9K cached = 90%) + 9 unreported relay calls (90K in) -> 90.0%, NOT 9.0%."""
    base_now = datetime(2026, 12, 28, 10, 0, 0, tzinfo=timezone.utc)
    store = TokenCacheTelemetryStore(tmp_path)
    try:
        store.record_call(
            usage={"prompt_tokens": 10000, "completion_tokens": 500, "prompt_tokens_details": {"cached_tokens": 9000}},
            session_key="s-mix",
            provider_id="oai-direct",
            model_id="gpt-5",
            task_kind="main_chat",
            prompt_cache_key_present=True,
            timestamp=base_now - timedelta(minutes=10),
        )
        for i in range(9):
            store.record_call(
                usage={"prompt_tokens": 10000, "completion_tokens": 200},
                session_key=f"s-relay-{i}",
                provider_id="oai-direct",
                model_id="gpt-5",
                task_kind="main_chat",
                timestamp=base_now - timedelta(minutes=9 - i),
            )
        summary = store.summary(range_key="24h", now=base_now)
        diag = store.diagnose(limit=30, now=base_now)

        assert summary["totals"]["cache_hit_rate"] == 90.0
        assert summary["totals"]["reported_cache_hit_rate"] == 90.0
        assert summary["totals"]["reported_input_tokens"] == 10000
        assert summary["totals"]["unreported_input_tokens"] == 90000
        assert summary["totals"]["unreported_cache_calls"] == 9
        assert summary["totals"]["cache_telemetry_coverage"] == 10.0
        assert summary["by_task"][0]["cache_hit_rate"] == 90.0
        assert summary["by_model"][0]["cache_hit_rate"] == 90.0
        assert summary["trend"][0]["cache_hit_rate"] == 90.0
        assert diag["overall_cache_hit_rate"] == 90.0
    finally:
        store.close()


def test_record_performs_zero_disk_io_on_asyncio_event_loop(tmp_path: Path):
    """record() must never run cold disk load, stat, write, or shard rotation on the event loop thread."""
    import threading

    shard_dir = tmp_path / "token_cache_telemetry"
    shard_dir.mkdir(parents=True, exist_ok=True)
    # Pre-seed an existing oversized shard to prove record() neither loads nor rotates synchronously
    today = datetime(2026, 12, 28, 12, 0, 0, tzinfo=timezone.utc)
    seed_line = (
        '{"v":1,"id":"seed-0","ts":"2026-12-28T09:00:00Z","ep":1798448400.0,"sk":"s0",'
        '"pid":"oai","mid":"gpt-5","proto":"openai","tk":"main_chat","rtk":"main_chat",'
        '"in":4000,"out":200,"cin":3000,"ccr":null,"rsn":null,"cfp":true,"za":"aaaa1111aaaa1111",'
        '"th":"bbbb2222bbbb2222","zb":"cccc3333cccc3333","pck":true,"ttft":200,"lat":600,"st":"ok"}\n'
    )
    (shard_dir / "2026-12-28.jsonl").write_text(seed_line * 40, encoding="utf-8")

    store = TokenCacheTelemetryStore(tmp_path, max_daily_bytes=4096)
    event_loop_io_calls: list[str] = []
    orig_open = Path.open
    orig_stat = Path.stat

    async def _run():
        loop_tid = threading.get_ident()

        def _guarded_open(self_path, *args, **kwargs):
            if threading.get_ident() == loop_tid and "token_cache_telemetry" in str(self_path):
                event_loop_io_calls.append(f"open:{self_path.name}")
            return orig_open(self_path, *args, **kwargs)

        def _guarded_stat(self_path, *args, **kwargs):
            if threading.get_ident() == loop_tid and "token_cache_telemetry" in str(self_path):
                event_loop_io_calls.append(f"stat:{self_path.name}")
            return orig_stat(self_path, *args, **kwargs)

        with patch.object(Path, "open", _guarded_open), patch.object(Path, "stat", _guarded_stat):
            for idx in range(15):
                store.record_call(
                    usage={"prompt_tokens": 2000, "completion_tokens": 100, "prompt_tokens_details": {"cached_tokens": 1500}},
                    session_key="loop-s1",
                    provider_id="oai",
                    model_id="gpt-5",
                    task_kind="main_chat",
                    prompt_cache_key_present=True,
                    timestamp=today + timedelta(seconds=idx),
                )
            assert event_loop_io_calls == [], f"Sync disk I/O leaked onto event loop: {event_loop_io_calls}"

    try:
        asyncio.run(_run())
        assert store.flush(timeout=5.0) is True
        # Subsequent read merges pre-existing seed + 15 recorded events without duplication
        summary = store.summary(range_key="24h", now=today + timedelta(minutes=1))
        assert summary["totals"]["calls"] == 16  # 1 unique seed_id + 15 recorded events
    finally:
        store.close()


def test_missing_prompt_cache_key_only_for_openai_warm_turns():
    t0 = datetime(2026, 12, 28, 10, 0, 0, tzinfo=timezone.utc)

    # 1. OpenAI cold turn 1 (prev is None, pck=False, cached=0) -> warm-up write, ZERO false alarm
    cold_oai = _mk_event(ts=t0, session_key="oai-cold", cached_tokens=0, pck=False)
    r_cold = diagnose_cache_health([cold_oai])
    assert r_cold["miss_count"] == 0

    # 2. Anthropic warm turn 2 (pck=False, cached=0, identical fingerprints) -> upstream_replica_or_eviction, NEVER missing_prompt_cache_key
    ant_1 = TokenCacheEvent.build(
        usage={"input_tokens": 200, "output_tokens": 100, "cache_read_input_tokens": 3800, "cache_creation_input_tokens": 0},
        fingerprints={"zone_a_hash": "aaaaaaaaaaaaaaaa", "tools_hash": "bbbbbbbbbbbbbbbb", "zone_b_prefix_hash": "cccccccccccccccc"},
        session_key="ant-s1",
        provider_id="claude-direct",
        model_id="claude-sonnet-4",
        task_kind="main_chat",
        prompt_cache_key_present=False,
        timestamp=t0,
    )
    ant_2 = TokenCacheEvent.build(
        usage={"input_tokens": 4000, "output_tokens": 100, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0},
        fingerprints={"zone_a_hash": "aaaaaaaaaaaaaaaa", "tools_hash": "bbbbbbbbbbbbbbbb", "zone_b_prefix_hash": "cccccccccccccccc"},
        session_key="ant-s1",
        provider_id="claude-direct",
        model_id="claude-sonnet-4",
        task_kind="main_chat",
        prompt_cache_key_present=False,
        timestamp=t0 + timedelta(seconds=20),
    )
    r_ant = diagnose_cache_health([ant_1, ant_2])
    assert r_ant["miss_count"] == 1
    assert [c["code"] for c in r_ant["events"][0]["causes"]] == ["upstream_replica_or_eviction"]

    # 3. DeepSeek & Gemini warm turns with pck=False must also NEVER emit missing_prompt_cache_key
    for proto_key, usage_1, usage_2 in [
        (
            "deepseek",
            {"prompt_cache_hit_tokens": 3600, "prompt_cache_miss_tokens": 400, "completion_tokens": 80},
            {"prompt_cache_hit_tokens": 0, "prompt_cache_miss_tokens": 4000, "completion_tokens": 80},
        ),
        (
            "gemini",
            {"usageMetadata": {"promptTokenCount": 4000, "cachedContentTokenCount": 3600, "candidatesTokenCount": 80}},
            {"usageMetadata": {"promptTokenCount": 4000, "cachedContentTokenCount": 0, "candidatesTokenCount": 80}},
        ),
    ]:
        ev1 = TokenCacheEvent.build(
            usage=usage_1,
            fingerprints={"zone_a_hash": "1111111111111111", "tools_hash": "2222222222222222", "zone_b_prefix_hash": "3333333333333333"},
            session_key=f"{proto_key}-s1",
            provider_id=proto_key,
            model_id=proto_key,
            task_kind="main_chat",
            prompt_cache_key_present=False,
            timestamp=t0,
        )
        ev2 = TokenCacheEvent.build(
            usage=usage_2,
            fingerprints={"zone_a_hash": "1111111111111111", "tools_hash": "2222222222222222", "zone_b_prefix_hash": "3333333333333333"},
            session_key=f"{proto_key}-s1",
            provider_id=proto_key,
            model_id=proto_key,
            task_kind="main_chat",
            prompt_cache_key_present=False,
            timestamp=t0 + timedelta(seconds=25),
        )
        rep = diagnose_cache_health([ev1, ev2])
        assert rep["miss_count"] == 1
        assert "missing_prompt_cache_key" not in {c["code"] for c in rep["events"][0]["causes"]}


def test_recent_range_scoping_error_statuses_amount_tokens_and_store_bounds(tmp_path: Path):
    """Verify range-scoped recent, error statuses, invalid task rejection, Amount(tokens=N), bounded registry & monotonic prune."""
    from astrbot_host.laya_client import LayaDecisionClient
    from companion_v2.model_gateway.models import Amount

    fixed_now = datetime.now(timezone.utc)

    # Amount(tokens=1500, input_tokens=None, output_tokens=None) preserves aggregate token count
    amt = Amount(tokens=1500, cost_microusd=None)
    extracted = extract_protocol_usage(amt)
    assert extracted.protocol == "normalized"
    assert extracted.total_tokens == 1500
    assert extracted.cache_field_present is False

    # resolve_known_task_kind rejects unrecognized strings instead of mapping them to background
    assert resolve_known_task_kind("totally_invalid_garbage") is None
    assert resolve_known_task_kind("main_chat") == "main_chat"
    assert resolve_known_task_kind("decision.turn") == "decision_laya"

    # Crashed core reply stream (state="unknown" + failure_code) records status="error"
    fake_rt = SimpleNamespace(_data_root=tmp_path)
    crashed_ev = observe_core_reply_request(
        {"runtime": fake_rt, "context": SimpleNamespace(key="private:crash"), "record": {}},
        {
            "position": 1,
            "state": "unknown",
            "failure_code": "ConnectionResetError",
            "provider": "oai/gpt-5",
            "provider_model": "gpt-5",
            "latency_ms": 1200,
            "finished_at": fixed_now.isoformat(),
        },
    )
    assert crashed_ev is not None
    assert crashed_ev.status == "error"

    # Laya _parse_body failure records status="error" instead of "ok"
    laya = LayaDecisionClient(
        mode="remote",
        endpoint="https://example.test/decide",
        model="jev-latest",
        telemetry_storage_dir=tmp_path,
    )

    async def _bad_post(*args, **kwargs):
        return "not-valid-json{{"

    laya._post = _bad_post  # type: ignore[method-assign]

    async def _run_async_checks():
        with pytest.raises(Exception):
            await laya._invoke(
                "recent chat context",
                {"action": {"description": "action", "choices": ["reply", "wait"]}},
            )

        store = get_store_for_directory(tmp_path)
        # Add an Amount-only event and an older 5-day-ago event to check range & prune monotonicity
        store.record_call(usage=amt, provider_id="gw", model_id="m1", task_kind="background", timestamp=fixed_now)
        store.record_call(
            usage={"prompt_tokens": 1000, "completion_tokens": 100},
            provider_id="oai",
            model_id="gpt-5",
            task_kind="main_chat",
            timestamp=fixed_now - timedelta(days=5),
        )
        assert store.flush(timeout=5.0) is True
        # Out-of-order older event must NEVER regress _last_prune_day
        assert store._last_prune_day == fixed_now.date().isoformat()

        # Check Laya failed parse was logged as status="error"
        laya_recent = store.recent(limit=10, task="decision_laya", now=fixed_now)
        assert laya_recent["total"] >= 1
        assert laya_recent["items"][0]["status"] == "error"

        # Amount total_tokens preserved in summary
        s24 = store.summary(range_key="24h", now=fixed_now)
        assert s24["totals"]["total_tokens"] >= 1500

        # Range-scoped recent matches summary window
        rec_24h = store.recent(limit=40, range_key="24h", now=fixed_now)
        rec_7d = store.recent(limit=40, range_key="7d", now=fixed_now)
        assert rec_24h["total"] == s24["totals"]["calls"]
        assert rec_7d["total"] == rec_24h["total"] + 1

        # WebAPI rejects invalid task query cleanly
        controller = SimpleNamespace(data_root=tmp_path, runtime=None, _terminated=False, now=lambda: fixed_now)
        api = TokenCacheWebAPI(controller)
        with patch("astrbot_host.token_cache_api.request", _FakeRequest("admin", {"task": "totally_invalid_garbage"})):
            bad_task = await api.recent()
        assert bad_task["status"] == "error"
        assert bad_task["message"] == "token_cache_request_invalid"

        with patch("astrbot_host.token_cache_api.request", _FakeRequest("admin", {"range": "24h", "limit": "15"})):
            ok_scoped = await api.recent()
        assert ok_scoped["status"] == "ok"
        assert ok_scoped["data"]["range"] == "24h"
        assert ok_scoped["data"]["total"] == s24["totals"]["calls"]

    try:
        asyncio.run(_run_async_checks())
    finally:
        close_store_for_directory(tmp_path)

    # _STORES_BY_DIR stays bounded to <= MAX_CACHED_STORES
    import companion_v2.telemetry.token_cache_telemetry as mod
    close_all_stores()
    try:
        for idx in range(MAX_CACHED_STORES + 6):
            get_store_for_directory(tmp_path / f"dir-{idx}")
        assert len(mod._STORES_BY_DIR) <= MAX_CACHED_STORES
    finally:
        close_all_stores()


def test_gateway_discarded_call_recorded_as_error_with_amount_tokens():
    """Discarded LocalModelGateway recheck must log status='error' and preserve Amount(tokens=15)."""
    from companion_v2.conversation.foreground import ModelDraft
    from companion_v2.execution.models import TaskError
    from companion_v2.model_gateway.models import Amount, ProviderResponse
    from tests.test_model_gateway import ModelFixture

    fx = ModelFixture()
    fx.setUp()
    try:
        close_all_stores()
        run = fx.model_run("gw-discard-test", kind="fixture.read")
        req = fx.request()
        returned = {"done": False}
        orig_validate_plan = fx.router.validate_plan

        async def _provider_return(_envelope):
            returned["done"] = True
            return ProviderResponse("generated", ModelDraft("private draft", ()), Amount(15, 40), "receipt-primary")

        def _validate_plan_recheck(plan):
            if returned["done"]:
                raise TaskError("stale_generation", "discarded after model return")
            return orig_validate_plan(plan)

        fx.responses["primary"] = _provider_return
        with patch.object(fx.router, "validate_plan", side_effect=_validate_plan_recheck):
            with pytest.raises(TaskError, match="discarded after model return"):
                asyncio.run(fx.gateway.generate(run, req))

        store = get_store_for_directory(fx.runtime._data_root)
        assert store.flush(timeout=5.0) is True
        rec = store.recent(limit=10)
        assert rec["total"] == 1
        assert rec["items"][0]["status"] == "error"
        assert rec["items"][0]["total_tokens"] == 15
    finally:
        close_all_stores()
        fx.tearDown()
        fx.doCleanups()


def test_gateway_telemetry_records_real_outbound_prompt_cache_key_state():
    """Real outbound prompt_cache_key_sent from AstrBotTextProvider drives pck telemetry accurately."""
    from dataclasses import replace
    from types import SimpleNamespace as NS
    from unittest.mock import AsyncMock

    from astrbot.core.agent.tool import FunctionTool, ToolSet as AstrToolSet
    from astrbot.core.provider.sources.openai_source import ProviderOpenAIOfficial
    from openai.types.chat import ChatCompletion, ChatCompletionMessage
    from openai.types.chat.chat_completion import Choice
    from openai.types.completion_usage import CompletionUsage

    from companion_v2.adapters.astrbot.provider import (
        AstrBotTextProvider,
        UsageTariff,
        _PROMPT_CACHE_KEY_UNSUPPORTED,
        provider_fingerprint,
    )
    from companion_v2.conversation.foreground import ModelDraft
    from companion_v2.execution.models import ProviderBinding, TaskResult
    from companion_v2.model_gateway.models import Amount, ModelEnvelope, ProviderResponse
    from tests.test_model_gateway import ModelFixture

    with pytest.raises(ValueError, match="prompt_cache_key_sent"):
        ProviderResponse("generated", ModelDraft("ok", ()), Amount(10, 0), "r1", prompt_cache_key_sent="yes")  # type: ignore[arg-type]

    class _Http400Error(Exception):
        def __init__(self, msg: str):
            super().__init__(msg)
            self.status_code = 400

    def _completion(content: str = '{"items":[]}') -> ChatCompletion:
        return ChatCompletion(
            id="chatcmpl-pck-1",
            choices=[Choice(finish_reason="stop", index=0, message=ChatCompletionMessage(
                role="assistant", content=content,
            ))],
            created=1,
            model="gpt-4o-mini",
            object="chat.completion",
            usage=CompletionUsage(prompt_tokens=100, completion_tokens=10, total_tokens=110),
        )

    def _make_adapter(*, provider_id: str, enable_pck: str, behavior):
        calls: list[dict] = []

        class _Client:
            def __init__(self, max_retries=2, timeout=None):
                self.max_retries = max_retries
                self.timeout = timeout
                self.base_url = NS(host="relay.example.invalid")
                self.chat = NS(completions=NS(create=self._create))

            def with_options(self, *, max_retries=None, timeout=None):
                return _Client(
                    max_retries=self.max_retries if max_retries is None else max_retries,
                    timeout=timeout,
                )

            async def _create(self, **kwargs):
                calls.append(dict(kwargs))
                return await behavior(kwargs)

        cfg = {
            "id": provider_id,
            "type": "openai_chat_completion",
            "model": "gpt-4o-mini",
            "key": ["sk-test-not-a-real-key"],
            "api_base": "https://relay.example.invalid/v1",
            "enable_prompt_cache_key": enable_pck,
        }
        native = ProviderOpenAIOfficial(cfg, {})
        native.client = _Client()
        ctx = NS(get_provider_by_id=lambda pid: native if pid == provider_id else None)
        adapter = AstrBotTextProvider(
            ctx,
            bridge=NS(verify_role=AsyncMock(return_value=True)),
            binding=ProviderBinding("model.text", provider_id, "4.29.4", provider_fingerprint(native)),
            provider_id=provider_id,
            version="4.29.4",
            provider_type=ProviderOpenAIOfficial,
            function_tool_type=FunctionTool,
            tool_set_type=AstrToolSet,
            tariff=UsageTariff(3, 1, 9),
            maximum_output_tokens=16384,
            streaming=False,
        )
        return adapter, calls

    fx = ModelFixture()
    fx.setUp()
    try:
        close_all_stores()
        _PROMPT_CACHE_KEY_UNSUPPORTED.clear()

        bg_req = replace(
            fx.request(),
            output_format="calendar_planning",
            response_format="json_object",
            prefix_cache_key="",
        )
        env = ModelEnvelope(
            bg_req, "task prompt", 256, "cfg",
            before_dispatch=lambda: None,
            keepalive_streaming=False,
        )

        async def _run_all():
            # 1) Background OpenAI request with prompt_cache_key injected -> prompt_cache_key_sent=True
            adapter_ok, calls_ok = _make_adapter(
                provider_id="pck-enabled",
                enable_pck="on",
                behavior=lambda _kw: asyncio.sleep(0, result=_completion()),
            )
            resp_ok = await adapter_ok.generate(env)
            assert resp_ok.status == "generated"
            assert resp_ok.prompt_cache_key_sent is True
            assert "prompt_cache_key" in (calls_ok[0].get("extra_body") or calls_ok[0])

            # 2) Upstream rejects prompt_cache_key with HTTP 400 and adapter strips it -> prompt_cache_key_sent=False
            async def _reject_pck(kwargs):
                eb = kwargs.get("extra_body") or {}
                if "prompt_cache_key" in kwargs or "prompt_cache_key" in eb:
                    raise _Http400Error("unknown parameter: prompt_cache_key")
                return _completion()

            adapter_stripped, calls_stripped = _make_adapter(
                provider_id="pck-stripped",
                enable_pck="on",
                behavior=_reject_pck,
            )
            resp_stripped = await adapter_stripped.generate(env)
            assert resp_stripped.status == "generated"
            assert len(calls_stripped) == 2
            assert resp_stripped.prompt_cache_key_sent is False

            # 3) Provider disables prompt_cache_key -> prompt_cache_key_sent=False even if prefix_cache_key set
            adapter_off, _ = _make_adapter(
                provider_id="pck-disabled",
                enable_pck="off",
                behavior=lambda _kw: asyncio.sleep(0, result=_completion()),
            )
            resp_off = await adapter_off.generate(replace(
                env, original=replace(bg_req, prefix_cache_key="fg-key-ignored"),
            ))
            assert resp_off.status == "generated"
            assert resp_off.prompt_cache_key_sent is False

            # 4) LocalModelGateway telemetry prefers explicit resp.prompt_cache_key_sent over empty orig_req.prefix_cache_key,
            #    respects explicit False over populated prefix_cache_key, and falls back when None.
            run1 = fx.model_run("gw-pck-sent-true", kind="fixture.read")
            fx.responses["primary"] = ProviderResponse(
                "generated", ModelDraft("ok1", ()), Amount(15, 0), "rcpt-1", prompt_cache_key_sent=True,
            )
            await fx.gateway.generate(run1, replace(fx.request(), prefix_cache_key=""))
            fx.tasks.finish(run1.claim, TaskResult("succeeded")).unwrap()

            run2 = fx.model_run("gw-pck-sent-false", kind="fixture.read")
            fx.responses["primary"] = ProviderResponse(
                "generated", ModelDraft("ok2", ()), Amount(15, 0), "rcpt-2", prompt_cache_key_sent=False,
            )
            await fx.gateway.generate(run2, replace(fx.request(), prefix_cache_key="fg-key-not-sent"))
            fx.tasks.finish(run2.claim, TaskResult("succeeded")).unwrap()

            run3 = fx.model_run("gw-pck-legacy-none", kind="fixture.read")
            fx.responses["primary"] = ProviderResponse(
                "generated", ModelDraft("ok3", ()), Amount(15, 0), "rcpt-3",
            )
            await fx.gateway.generate(run3, replace(fx.request(), prefix_cache_key="legacy-fg-key"))
            fx.tasks.finish(run3.claim, TaskResult("succeeded")).unwrap()

        asyncio.run(_run_all())

        store = get_store_for_directory(fx.runtime._data_root)
        assert store.flush(timeout=5.0) is True
        items = store.recent(limit=10)["items"]
        assert len(items) == 3
        # recent() returns newest-first: run3 (True), run2 (False), run1 (True)
        by_order = [item["prompt_cache_key_present"] for item in items]
        assert by_order == [True, False, True]
    finally:
        _PROMPT_CACHE_KEY_UNSUPPORTED.clear()
        close_all_stores()
        fx.tearDown()
        fx.doCleanups()
