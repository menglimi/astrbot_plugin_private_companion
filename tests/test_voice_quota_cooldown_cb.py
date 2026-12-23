"""Unit tests for TTS HTTP 402 / quota exhaustion cooldown circuit breaker."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from astrbot_host import voice
from companion_v2.foundation.refs import ScopeKind


class _HttpStatusError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class _FakeTtsProvider:
    def __init__(self, pid: str, *, audio_path: Path | None = None, error: BaseException | None = None,
                 api_key: str = "sk-test"):
        self.provider_config = {"id": pid, "api_base": f"https://{pid}.example/v1", "api_key": api_key}
        self._audio_path = audio_path
        self._error = error
        self.calls = 0

    def meta(self):
        return SimpleNamespace(id=self.provider_config["id"])

    async def get_audio(self, text: str):
        self.calls += 1
        if self._error is not None:
            raise self._error
        return str(self._audio_path)


class _FakeContext:
    def __init__(self, providers: list[_FakeTtsProvider]):
        self._providers = providers

    def get_all_tts_providers(self):
        return list(self._providers)

    def get_using_tts_provider(self, umo):
        return self._providers[0] if self._providers else None


def _task_context():
    return SimpleNamespace(
        scope=SimpleNamespace(platform="aiocqhttp", kind=ScopeKind.GROUP, session_id="10001"),
    )


def _sample_mp3(tmp_path: Path) -> Path:
    path = tmp_path / "sample.mp3"
    # Minimal valid-looking MP3 header bytes accepted by _read_audio.
    path.write_bytes(b"ID3\x03\x00\x00\x00\x00\x00\x00" + b"\xff\xfb\x90\x00" + b"\x00" * 128)
    return path


def test_voice_http_402_cools_down_depleted_provider_and_skips_on_subsequent_calls(tmp_path, monkeypatch):
    monkeypatch.setattr(voice, "get_astrbot_temp_path", lambda: str(tmp_path))
    voice.reset_tts_provider_cooldowns()
    sample = _sample_mp3(tmp_path)
    primary = _FakeTtsProvider("primary_402", error=_HttpStatusError("HTTP 402 Payment Required", status_code=402))
    backup = _FakeTtsProvider("backup_ok", audio_path=sample)
    ctx = _FakeContext([primary, backup])
    renderer = voice.NativeVoiceReply(ctx)

    first = asyncio.run(
        renderer.render(
            _task_context(),
            "hello world",
            provider_id="primary_402",
            fallback_provider_ids=("backup_ok",),
            retry_backoff_seconds=0.0,
        )
    )
    assert first is not None and first["type"] == "record"
    assert primary.calls == 1
    assert backup.calls == 1

    status = voice.get_tts_provider_cooldown_status("primary_402")
    assert "primary_402" in status
    assert status["primary_402"]["http_status"] == 402
    assert status["primary_402"]["cooldown_remaining_seconds"] > 0

    # Second and third turns must skip depleted primary with 0 calls.
    for _ in range(2):
        res = asyncio.run(
            renderer.render(
                _task_context(),
                "second turn",
                provider_id="primary_402",
                fallback_provider_ids=("backup_ok",),
                retry_backoff_seconds=0.0,
            )
        )
        assert res is not None and res["type"] == "record"
    assert primary.calls == 1
    assert backup.calls == 3

    # Manual reset allows probing primary again.
    assert voice.reset_tts_provider_cooldowns("primary_402") == 1
    assert voice.get_tts_provider_cooldown_status("primary_402") == {}


def test_voice_plain_429_rate_limit_does_not_trip_long_quota_cooldown(tmp_path, monkeypatch):
    monkeypatch.setattr(voice, "get_astrbot_temp_path", lambda: str(tmp_path))
    voice.reset_tts_provider_cooldowns()
    sample = _sample_mp3(tmp_path)
    primary = _FakeTtsProvider("rate_limited", error=_HttpStatusError("HTTP 429 Too Many Requests", status_code=429))
    backup = _FakeTtsProvider("backup_ok", audio_path=sample)
    ctx = _FakeContext([primary, backup])
    renderer = voice.NativeVoiceReply(ctx)

    for _ in range(2):
        res = asyncio.run(
            renderer.render(
                _task_context(),
                "hello",
                provider_id="rate_limited",
                fallback_provider_ids=("backup_ok",),
                retry_backoff_seconds=0.0,
            )
        )
        assert res is not None
    # Plain 429 fails over cleanly but does not enter 30-min quota cooldown.
    assert primary.calls == 2
    assert voice.get_tts_provider_cooldown_status("rate_limited") == {}


def test_voice_429_insufficient_quota_trips_cooldown_and_all_cooled_reports_fast(tmp_path, monkeypatch):
    monkeypatch.setattr(voice, "get_astrbot_temp_path", lambda: str(tmp_path))
    voice.reset_tts_provider_cooldowns()
    only = _FakeTtsProvider(
        "quota_empty",
        error=_HttpStatusError("HTTP 429 insufficient_quota: credit balance depleted", status_code=429),
    )
    ctx = _FakeContext([only])
    renderer = voice.NativeVoiceReply(ctx)

    report1: dict = {}
    res1 = asyncio.run(
        renderer.render(_task_context(), "hello", provider_id="quota_empty", retry_backoff_seconds=0.0, failure_report=report1)
    )
    assert res1 is None
    assert only.calls == 1
    assert report1.get("cooldown_seconds") == voice.DEFAULT_TTS_QUOTA_COOLDOWN_SECONDS

    report2: dict = {}
    res2 = asyncio.run(
        renderer.render(_task_context(), "hello again", provider_id="quota_empty", retry_backoff_seconds=0.0, failure_report=report2)
    )
    assert res2 is None
    assert only.calls == 1
    assert report2.get("error_type") == "TTSProviderCooldown"
    assert report2.get("stage") == "cooldown"

    # Changing API key invalidates cooldown fingerprint automatically.
    only.provider_config["api_key"] = "sk-refilled"
    only._error = None
    only._audio_path = _sample_mp3(tmp_path)
    res3 = asyncio.run(renderer.render(_task_context(), "back online", provider_id="quota_empty"))
    assert res3 is not None and res3["type"] == "record"
    assert only.calls == 2
    voice.reset_tts_provider_cooldowns()
