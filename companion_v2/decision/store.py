"""Atomic global Laya configuration with read-only legacy settings adoption."""

from __future__ import annotations

import hashlib
import importlib.metadata
import importlib.util
import json
import math
import os
import re
import shlex
import sys
import threading
from time import monotonic
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from .contract import CONFIGURABLE_DECISION_FIELDS


DEFAULT_DECISION_FIELDS = {name: True for name in CONFIGURABLE_DECISION_FIELDS}
_BEARER_PREFIX_RE = re.compile(r"^(?:bearer\s+)+", re.IGNORECASE)


def _normalize_api_key(value: str) -> str:
    cleaned = value.lstrip()
    if cleaned:
        cleaned = _BEARER_PREFIX_RE.sub("", cleaned).strip()
    return cleaned


# The model each backend pins when the operator leaves `remote_model` empty.
# Local and SystemOne use Laya's own checkpoints; a Jev gateway serves `jev-latest`.
MODE_MODELS = {"local": "multilingual", "remote": "multilingual", "jev": "jev-latest",
               # Cloudflare's own decision model draws on the daily Workers AI
               # neuron allowance; third-party models such as typesafe/jev are
               # billed separately and need an override here.
               "workers_ai": "@cf/cloudflare/clef",
               # AstrBot 4.29.4+ native Decision Provider (model managed by AstrBot).
               "astrbot": "",
               # Google Gemini Decision API (/v1beta/decisions), supporting text
               # and optional inline multimodal image inputs with zero output tokens.
               "gemini_decision": "gemini-decision-1"}

# The settings layer and the HTTP client give the same correction for an
# address that belongs to another protocol, so operators see one instruction
# no matter which gate refuses the configuration.
SYSTEMONE_ENDPOINT_REQUIRED = (
    "远程 HTTP 服务使用 SystemOne 协议：填写基础地址会自动补全 /v1/systemone，"
    "填写完整路径（如 /v1/decisions/，以 / 结尾）则按原路径直连请求；"
    "OpenAI 兼容网关请把接入方式改为「OpenAI 兼容网关」"
)
CHAT_COMPLETIONS_ENDPOINT_REQUIRED = ("OpenAI 兼容网关使用 /v1/chat/completions 协议；"
                                      "TypeSafe 官方 Jev 请把接入方式改为「远程 HTTP 服务」")
WORKERS_AI_ENDPOINT_REQUIRED = ("Workers AI 地址不需要 /v1 后缀；请填 "
                                "https://api.cloudflare.com/client/v4/accounts/<ACCOUNT_ID>/ai/run")
GEMINI_DECISION_ENDPOINT_REQUIRED = ("Google Gemini Decision 使用 /v1beta/decisions 协议；"
                                     "请填 https://generativelanguage.googleapis.com/v1beta/decisions 或兼容中转根地址")
PROXY_INVALID = "代理地址必须是 http:// 或 https:// 地址，例如 http://127.0.0.1:7890"


DEFAULTS = {
    "enabled": False,
    "mode": "local",
    # native: Laya SystemOne flat body. cloudflare: Workers AI envelope with
    # the state/questions nested under input.
    "request_format": "native",
    "local_model_path": "",
    "endpoint": "",
    "api_key": "",
    # Named apart from the historical `model` key, which older settings files
    # carried without any effect; adopting it would silently retarget a server.
    "remote_model": "",
    # Optional AstrBot 4.29.4+ native Decision Provider ID when mode == "astrbot"
    # (empty string = follow AstrBot's default enabled Decision Provider).
    "astrbot_provider_id": "",
    # Optional per-request proxy for Laya's remote transports. It stays separate
    # from AstrBot's process-wide proxy settings, which other plugins also use.
    "proxy": "",
    "timeout_seconds": 20,
    # 0 disables the host-side gate. Values are percentages because the model
    # page exposes a familiar 0-100 control; Laya reports a 0-1 probability.
    "followup_confidence_threshold": 0,
    # Single-pass multi-head turn intent router when Laya is enabled
    # (ON by default; exposed cleanly in Laya Control Center & settings API).
    "turn_intent_bundle_enabled": True,
    # Three-lane concurrency & circuit-breaker isolation so background/cross-plugin
    # timeouts never trip or queue-block foreground real-time chat.
    "lane_isolation_enabled": True,
    "foreground_max_concurrency": 8,
    # Adaptive parallel question chunking limits (0 = auto; allows raising caps
    # up to 256 heads / 1,000,000 batch tokens for high-capacity decision models
    # such as Google decision-2 or self-hosted Jev servers).
    "max_questions_per_request": 0,
    "max_batch_tokens": 0,
    # Native inline multimodal image decision toggle (allows disabling or
    # inspecting/resetting the 30-min negative capability cache).
    "multimodal_image_enabled": True,
    # Configurable per-lane circuit breaker thresholds.
    "breaker_failure_threshold": 3,
    "breaker_cooldown_seconds": 15,
    # Optional fallback Laya provider or remote endpoint when primary fails or trips breaker.
    "fallback_astrbot_provider_id": "",
    "fallback_mode": "",
    "fallback_endpoint": "",
    "fallback_api_key": "",
    "fallback_remote_model": "",
    # Optional transient transport retry count (0..2), background lane concurrency (1..8),
    # and custom HTTP headers for third-party relays.
    "max_retries": 0,
    "background_max_concurrency": 2,
    "custom_headers": {},
    "decision_fields": DEFAULT_DECISION_FIELDS,
}
ALLOWED_CHANGES = frozenset(DEFAULTS)
_CUSTOM_HEADER_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_MAX_CUSTOM_HEADERS = 16
_MAX_CUSTOM_HEADER_VALUE_CHARS = 1024
MODEL_REPOSITORY = "models--convaiinnovations--laya"
_SETTINGS_LOCK = threading.RLock()
_RAW_CACHE: dict[Path, tuple[Path | None, int, int, dict, float]] = {}
_RAW_FAST_DEFAULT_MAX_AGE_SECONDS = 0.5


def clear_laya_settings_cache() -> None:
    """Clear the process-wide mtime-validated Laya settings cache."""
    with _SETTINGS_LOCK:
        _RAW_CACHE.clear()


def _copy_settings_values(values: dict) -> dict:
    return {
        **values,
        "decision_fields": dict(values["decision_fields"]),
        "custom_headers": dict(values.get("custom_headers") or {}),
    }


class LayaSettingsError(ValueError):
    def __init__(self, code: str, reason: str):
        super().__init__(reason)
        self.code = code
        self.reason = reason


def _endpoint_path(value: str) -> str | None:
    """Return the URL path, or None when the address is unusable.

    Scheme and host validation stays in the HTTP client; a malformed address
    must not become a settings error that blocks saving unrelated fields.
    """
    try:
        return urlsplit(value).path.rstrip("/")
    except ValueError:
        return None


def role_storage_key(target_id: object, role_id: object) -> str:
    raw = f"{target_id or 'installation'}\0{role_id or 'default'}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:32]


def _model_cache_dir() -> Path:
    configured = os.environ.get("HF_HUB_CACHE") or os.environ.get("HUGGINGFACE_HUB_CACHE")
    if configured:
        return Path(configured).expanduser()
    home = Path(os.environ.get("HF_HOME") or (Path.home() / ".cache" / "huggingface")).expanduser()
    return home / "hub"


def _has_multilingual_model(snapshot: Path) -> bool:
    return checkpoint_ready(snapshot / "multilingual")


def checkpoint_ready(model: Path) -> bool:
    required_files = (
        model / "rl_agent_config.json",
        model / "model.safetensors",
        model / "tokenizer" / "tokenizer.json",
        model / "encoder" / "config.json",
    )
    return all(path.is_file() for path in required_files)


def cached_multilingual_model() -> Path | None:
    """Find complete installed weights without contacting the model repository."""
    repository = _model_cache_dir() / MODEL_REPOSITORY
    snapshots = repository / "snapshots"
    try:
        reference = repository / "refs" / "main"
        if reference.is_file():
            revision = reference.read_text(encoding="utf-8").strip()
            if revision and Path(revision).name == revision:
                preferred = snapshots / revision
                if _has_multilingual_model(preferred):
                    return preferred / "multilingual"
        complete = [snapshot for snapshot in snapshots.iterdir()
                    if snapshot.is_dir() and _has_multilingual_model(snapshot)]
        if complete:
            return max(complete, key=lambda path: (path.stat().st_mtime_ns, path.name)) / "multilingual"
    except (OSError, UnicodeError):
        pass
    return None


def _clean_windows_path(value: str) -> str:
    """Strip Windows extended-length path prefixes (\\?\\ and \\?\\UNC\\)."""
    text = str(value)
    if text.startswith("\\\\?\\UNC\\"):
        return "\\\\" + text[8:]
    if text.startswith("\\\\?\\"):
        return text[4:]
    return text


def _pip_command(arguments) -> str:
    executable = _clean_windows_path(str(Path(sys.executable).resolve()))
    if os.name == "nt":
        quote = lambda value: "'" + value.replace("'", "''") + "'"
        parts = [str(item) if str(item) in {"install", "--no-deps"} else quote(str(item))
                 for item in arguments]
        return f"& {quote(executable)} -m pip " + " ".join(parts)
    return shlex.quote(executable) + " -m pip " + " ".join(shlex.quote(str(item)) for item in arguments)


def _install_command() -> str:
    # Installing the package normally lets pip replace an existing CUDA torch
    # wheel with the CPU wheel from PyPI. Keep the package install dependency
    # free and install only its non-torch runtime dependencies afterwards.
    return (_pip_command(["install", "--no-deps", "laya==0.4.0"]) + "; "
            + _pip_command(["install", "transformers>=4.48.0", "safetensors>=0.4.0",
                            "huggingface_hub>=0.20.0", "numpy>=1.20.0"]))


def _remote_commands() -> tuple[str, str]:
    executable = _clean_windows_path(str(Path(sys.executable).resolve()))
    install = (_pip_command(["install", "--no-deps", "laya==0.4.0"]) + "; "
               + _pip_command(["install", "transformers>=4.48.0", "safetensors>=0.4.0",
                               "huggingface_hub>=0.20.0", "numpy>=1.20.0",
                               "fastapi>=0.110.0", "uvicorn>=0.27.0",
                               "python-multipart>=0.0.9"]))
    if os.name == "nt":
        quote = lambda value: "'" + value.replace("'", "''") + "'"
        start = f"$env:LAYA_DEFAULT_MODEL='multilingual'; & {quote(executable)} -m laya.serve"
    else:
        start = f"LAYA_DEFAULT_MODEL=multilingual {shlex.quote(executable)} -m laya.serve"
    return install, start


def _package_status() -> tuple[bool, str]:
    try:
        installed = importlib.util.find_spec("laya") is not None
    except (ImportError, ValueError):
        installed = False
    try:
        version = importlib.metadata.version("laya")
    except importlib.metadata.PackageNotFoundError:
        version = ""
    return installed, version


class LayaSettingsStore:
    def __init__(self, root: Path, target_id: object = "installation", role_id: object = "default"):
        self.root = Path(root).resolve()
        # Historical arguments remain accepted; every target and persona uses
        # one installation-wide configuration.
        self.directory = self.root / "decision"
        self.path = self.directory / "settings.json"

    def _source_path(self):
        if self.path.exists():
            return self.path
        roles_dir = self.directory / "roles"
        if not roles_dir.is_dir():
            return None
        legacy = tuple(roles_dir.glob("*.json"))
        # Select the last saved user choice consistently for every caller.
        # Legacy originals are kept intact, including any older overrides.
        return max(legacy, key=lambda path: (path.stat().st_mtime_ns, path.name)) if legacy else None

    def _read_uncached(self, source: Path | None) -> dict:
        if source is None:
            return {**DEFAULTS, "decision_fields": dict(DEFAULT_DECISION_FIELDS), "revision": "initial"}
        try:
            data = json.loads(source.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError) as error:
            raise LayaSettingsError("laya_config_unreadable", "Laya 配置不可读取") from error
        if type(data) is not dict:
            raise LayaSettingsError("laya_config_invalid", "Laya 配置格式无效")
        raw_fields = data.get("decision_fields", {})
        if type(raw_fields) is not dict or set(raw_fields) - set(DEFAULT_DECISION_FIELDS):
            raise LayaSettingsError("laya_config_invalid", "decision_fields 配置无效")
        values = {**DEFAULTS, **{key: data.get(key, default) for key, default in DEFAULTS.items()
                                 if key not in ("decision_fields", "custom_headers")}}
        raw_headers = data.get("custom_headers", {})
        values["custom_headers"] = dict(raw_headers) if type(raw_headers) is dict else raw_headers
        values["decision_fields"] = {**DEFAULT_DECISION_FIELDS, **raw_fields}
        # Read the first integration's mode-less settings as a remote endpoint setup.
        if "mode" not in data and values["endpoint"]:
            values["mode"] = "remote"
        revision = data.get("revision")
        values["revision"] = revision if type(revision) is str and revision else hashlib.sha256(
            json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        self._validate(values)
        return values

    def _stat_signature(self, source: Path | None) -> tuple[Path | None, int, int]:
        if source is None:
            return (None, -1, -1)
        try:
            st = source.stat()
            return (source, int(st.st_mtime_ns), int(st.st_size))
        except OSError:
            return (source, -2, -2)

    def _read(self) -> dict:
        cache_key = self.path
        try:
            st = self.path.stat()
            source: Path | None = self.path
            sig_source: Path | None = self.path
            sig_mtime = int(st.st_mtime_ns)
            sig_size = int(st.st_size)
        except OSError:
            source = self._source_path()
            sig_source, sig_mtime, sig_size = self._stat_signature(source)
        now = monotonic()
        with _SETTINGS_LOCK:
            cached = _RAW_CACHE.get(cache_key)
            if (cached is not None
                    and cached[0] == sig_source
                    and cached[1] == sig_mtime
                    and cached[2] == sig_size
                    and sig_mtime >= -1):
                _RAW_CACHE[cache_key] = (cached[0], cached[1], cached[2], cached[3], now)
                return _copy_settings_values(cached[3])
        values = self._read_uncached(source)
        if sig_mtime >= -1:
            with _SETTINGS_LOCK:
                _RAW_CACHE[cache_key] = (sig_source, sig_mtime, sig_size, _copy_settings_values(values), now)
        return values

    def raw_fast(self, *, max_age_seconds: float = _RAW_FAST_DEFAULT_MAX_AGE_SECONDS) -> dict:
        """Pure-memory cached read for hot-path readiness checks (0 syscalls on cache hit)."""
        if max_age_seconds > 0:
            now = monotonic()
            with _SETTINGS_LOCK:
                cached = _RAW_CACHE.get(self.path)
                if cached is not None and (now - cached[4]) <= max_age_seconds:
                    return _copy_settings_values(cached[3])
        return self._read()

    @staticmethod
    def _validate(values: dict) -> None:
        if type(values["enabled"]) is not bool:
            raise LayaSettingsError("laya_config_invalid", "enabled 必须是布尔值")
        # MODE_MODELS is the one enumeration of selectable backends; validating
        # against a hand-written subset here silently rejects every backend it
        # forgot. Keep this reference instead of listing values again.
        if values["mode"] not in MODE_MODELS:
            raise LayaSettingsError("laya_config_invalid",
                                    "mode 必须是 " + "、".join(MODE_MODELS))
        if values.get("request_format", "native") not in {"native", "cloudflare"}:
            raise LayaSettingsError("laya_config_invalid", "request_format 必须是 native 或 cloudflare")
        for key in (
            "endpoint", "api_key", "local_model_path", "remote_model", "astrbot_provider_id",
            "fallback_astrbot_provider_id", "fallback_endpoint", "fallback_api_key", "fallback_remote_model",
        ):
            limit = 256 if key in {
                "remote_model", "astrbot_provider_id",
                "fallback_astrbot_provider_id", "fallback_remote_model",
            } else 4096
            if type(values[key]) is not str or len(values[key]) > limit:
                raise LayaSettingsError("laya_config_invalid", f"{key} 配置无效")
        values["endpoint"] = values["endpoint"].strip()
        values["fallback_endpoint"] = values["fallback_endpoint"].strip()
        values["remote_model"] = values["remote_model"].strip()
        values["api_key"] = _normalize_api_key(values["api_key"])
        values["fallback_api_key"] = _normalize_api_key(values["fallback_api_key"])
        values["astrbot_provider_id"] = values["astrbot_provider_id"].strip()
        values["fallback_astrbot_provider_id"] = values["fallback_astrbot_provider_id"].strip()
        values["fallback_remote_model"] = values["fallback_remote_model"].strip()
        fb_mode = values.get("fallback_mode", "")
        if type(fb_mode) is not str or (fb_mode and fb_mode not in MODE_MODELS):
            raise LayaSettingsError("laya_config_invalid", "fallback_mode 必须是空或有效接入方式")
        values["fallback_mode"] = fb_mode.strip()
        # An empty address is valid and means "no proxy": the Laya client then
        # falls back to a direct connection, exactly like leaving it unset.
        proxy = values["proxy"]
        if type(proxy) is not str or len(proxy) > 2048:
            raise LayaSettingsError("laya_config_invalid", PROXY_INVALID)
        proxy = proxy.strip().rstrip("/")
        if proxy:
            try:
                parsed = urlsplit(proxy)
                hostname = parsed.hostname
                parsed.port
            except ValueError as error:
                raise LayaSettingsError("laya_config_invalid", PROXY_INVALID) from error
            if (parsed.scheme not in {"http", "https"} or not hostname
                    or parsed.username is not None or parsed.password is not None
                    or parsed.fragment or "#" in proxy):
                raise LayaSettingsError("laya_config_invalid", PROXY_INVALID)
        values["proxy"] = proxy
        # An empty endpoint keeps the historical contract: the missing address
        # is reported when a request is attempted, not while saving the mode.
        if values["endpoint"].strip():
            path = _endpoint_path(values["endpoint"].strip())
            if path is not None:
                if values["mode"] == "remote" and path.endswith("/v1/chat/completions"):
                    raise LayaSettingsError("laya_config_invalid", SYSTEMONE_ENDPOINT_REQUIRED)
                if values["mode"] == "jev" and path.endswith("/v1/systemone"):
                    raise LayaSettingsError("laya_config_invalid", CHAT_COMPLETIONS_ENDPOINT_REQUIRED)
                if values["mode"] == "workers_ai" and ("/v1/" in path or path.endswith("/v1")):
                    raise LayaSettingsError("laya_config_invalid", WORKERS_AI_ENDPOINT_REQUIRED)
                if values["mode"] == "gemini_decision" and (
                        path.endswith("/v1/systemone") or path.endswith("/v1/chat/completions")):
                    raise LayaSettingsError("laya_config_invalid", GEMINI_DECISION_ENDPOINT_REQUIRED)
        if values["fallback_endpoint"].strip():
            fb_path = _endpoint_path(values["fallback_endpoint"].strip())
            eff_fb_mode = values["fallback_mode"] or values["mode"]
            if fb_path is not None:
                if eff_fb_mode == "remote" and fb_path.endswith("/v1/chat/completions"):
                    raise LayaSettingsError("laya_config_invalid", SYSTEMONE_ENDPOINT_REQUIRED)
                if eff_fb_mode == "jev" and fb_path.endswith("/v1/systemone"):
                    raise LayaSettingsError("laya_config_invalid", CHAT_COMPLETIONS_ENDPOINT_REQUIRED)
                if eff_fb_mode == "workers_ai" and ("/v1/" in fb_path or fb_path.endswith("/v1")):
                    raise LayaSettingsError("laya_config_invalid", WORKERS_AI_ENDPOINT_REQUIRED)
                if eff_fb_mode == "gemini_decision" and (
                        fb_path.endswith("/v1/systemone") or fb_path.endswith("/v1/chat/completions")):
                    raise LayaSettingsError("laya_config_invalid", GEMINI_DECISION_ENDPOINT_REQUIRED)
        raw_timeout = values["timeout_seconds"]
        if (isinstance(raw_timeout, bool)
                or not isinstance(raw_timeout, (int, float))
                or not math.isfinite(float(raw_timeout))
                or not 1.0 <= float(raw_timeout) <= 300.0):
            raise LayaSettingsError("laya_config_invalid", "timeout_seconds 超出范围")
        rounded_timeout = round(float(raw_timeout), 2)
        values["timeout_seconds"] = int(rounded_timeout) if rounded_timeout.is_integer() else rounded_timeout
        threshold = values["followup_confidence_threshold"]
        if type(threshold) is not int or not 0 <= threshold <= 100:
            raise LayaSettingsError("laya_config_invalid", "followup_confidence_threshold 超出范围")
        if type(values.get("turn_intent_bundle_enabled", False)) is not bool:
            raise LayaSettingsError("laya_config_invalid", "turn_intent_bundle_enabled 必须是布尔值")
        if type(values.get("lane_isolation_enabled", True)) is not bool:
            raise LayaSettingsError("laya_config_invalid", "lane_isolation_enabled 必须是布尔值")
        if type(values.get("multimodal_image_enabled", True)) is not bool:
            raise LayaSettingsError("laya_config_invalid", "multimodal_image_enabled 必须是布尔值")
        fg_conc = values.get("foreground_max_concurrency", 8)
        if type(fg_conc) is not int or isinstance(fg_conc, bool) or not 1 <= fg_conc <= 32:
            raise LayaSettingsError("laya_config_invalid", "foreground_max_concurrency 超出范围")
        bg_conc = values.get("background_max_concurrency", 2)
        if type(bg_conc) is not int or isinstance(bg_conc, bool) or not 1 <= bg_conc <= 8:
            raise LayaSettingsError("laya_config_invalid", "background_max_concurrency 超出范围")
        breaker_thr = values.get("breaker_failure_threshold", 3)
        if type(breaker_thr) is not int or isinstance(breaker_thr, bool) or not 2 <= breaker_thr <= 10:
            raise LayaSettingsError("laya_config_invalid", "breaker_failure_threshold 超出范围")
        breaker_cd = values.get("breaker_cooldown_seconds", 15)
        if type(breaker_cd) is not int or isinstance(breaker_cd, bool) or not 5 <= breaker_cd <= 120:
            raise LayaSettingsError("laya_config_invalid", "breaker_cooldown_seconds 超出范围")
        max_retries = values.get("max_retries", 0)
        if type(max_retries) is not int or isinstance(max_retries, bool) or not 0 <= max_retries <= 2:
            raise LayaSettingsError("laya_config_invalid", "max_retries 超出范围")
        raw_headers = values.get("custom_headers", {})
        if type(raw_headers) is not dict or len(raw_headers) > _MAX_CUSTOM_HEADERS:
            raise LayaSettingsError("laya_config_invalid", "custom_headers 配置无效")
        cleaned_headers: dict[str, str] = {}
        for h_key, h_val in raw_headers.items():
            if (type(h_key) is not str or not _CUSTOM_HEADER_NAME_RE.fullmatch(h_key.strip())
                    or type(h_val) is not str or len(h_val) > _MAX_CUSTOM_HEADER_VALUE_CHARS
                    or "\r" in h_val or "\n" in h_val):
                raise LayaSettingsError("laya_config_invalid", "custom_headers 键值格式无效")
            cleaned_headers[h_key.strip()] = h_val.strip()
        values["custom_headers"] = cleaned_headers
        max_q = values.get("max_questions_per_request", 0)
        if type(max_q) is not int or isinstance(max_q, bool) or not 0 <= max_q <= 256:
            raise LayaSettingsError("laya_config_invalid", "max_questions_per_request 超出范围")
        max_bt = values.get("max_batch_tokens", 0)
        if type(max_bt) is not int or isinstance(max_bt, bool) or not 0 <= max_bt <= 1_000_000:
            raise LayaSettingsError("laya_config_invalid", "max_batch_tokens 超出范围")
        fields = values["decision_fields"]
        if type(fields) is not dict or set(fields) != set(DEFAULT_DECISION_FIELDS) or any(
                type(value) is not bool for value in fields.values()):
            raise LayaSettingsError("laya_config_invalid", "decision_fields 必须为每项决策提供布尔值")

    def read(self) -> dict:
        values = self._read()
        installed, version = _package_status()
        cache_dir = _model_cache_dir()
        model_cache_ready = checkpoint_ready(Path(values["local_model_path"]).expanduser()) if values["local_model_path"].strip() else cached_multilingual_model() is not None
        remote_install_command, remote_start_command = _remote_commands()
        return {
            "configuration_scope": "global",
            "enabled": values["enabled"],
            "mode": values["mode"],
            "request_format": values.get("request_format", "native"),
            "local_model_path": values["local_model_path"],
            "endpoint": values["endpoint"],
            "remote_model": values["remote_model"],
            "astrbot_provider_id": values.get("astrbot_provider_id", ""),
            "default_model": values["remote_model"] or MODE_MODELS[values["mode"]],
            "api_key_set": bool(values["api_key"]),
            # The page prefills the saved address so the operator can see whether
            # Laya's requests are tunnelled. A proxy route is not a credential, so
            # it is reported verbatim; `proxy_set` stays for callers that only
            # need the boolean.
            "proxy": values["proxy"],
            "proxy_set": bool(values["proxy"]),
            "timeout_seconds": values["timeout_seconds"],
            "followup_confidence_threshold": values["followup_confidence_threshold"],
            "turn_intent_bundle_enabled": values["turn_intent_bundle_enabled"],
            "lane_isolation_enabled": values["lane_isolation_enabled"],
            "foreground_max_concurrency": values["foreground_max_concurrency"],
            "background_max_concurrency": values["background_max_concurrency"],
            "max_questions_per_request": values["max_questions_per_request"],
            "max_batch_tokens": values["max_batch_tokens"],
            "multimodal_image_enabled": values["multimodal_image_enabled"],
            "breaker_failure_threshold": values["breaker_failure_threshold"],
            "breaker_cooldown_seconds": values["breaker_cooldown_seconds"],
            "fallback_astrbot_provider_id": values["fallback_astrbot_provider_id"],
            "fallback_mode": values["fallback_mode"],
            "fallback_endpoint": values["fallback_endpoint"],
            "fallback_api_key_set": bool(values["fallback_api_key"]),
            "fallback_remote_model": values["fallback_remote_model"],
            "max_retries": values["max_retries"],
            "custom_headers": dict(values["custom_headers"]),
            "decision_fields": dict(values["decision_fields"]),
            "package_installed": installed,
            "package_version": version,
            "model_cache_ready": model_cache_ready,
            "model_cache_path": _clean_windows_path(str(cache_dir)),
            "python_executable": _clean_windows_path(str(Path(sys.executable).resolve())),
            "install_command": _install_command(),
            "remote_install_command": remote_install_command,
            "remote_start_command": remote_start_command,
            "revision": values["revision"],
        }

    def raw(self) -> dict:
        return self._read()

    def update(self, revision: object, changes: object) -> dict:
        with _SETTINGS_LOCK:
            return self._update(revision, changes)

    def _update(self, revision: object, changes: object) -> dict:
        current = self._read()
        if type(revision) is not str or revision != current["revision"]:
            raise LayaSettingsError("laya_config_conflict", "Laya 配置已变化，请刷新后再保存")
        if type(changes) is not dict or not changes or set(changes) - ALLOWED_CHANGES:
            raise LayaSettingsError("laya_config_invalid", "Laya 配置字段无效")
        next_values = {**current, **changes}
        if "decision_fields" in changes:
            if type(changes["decision_fields"]) is not dict:
                raise LayaSettingsError("laya_config_invalid", "decision_fields 配置无效")
            next_values["decision_fields"] = {**current["decision_fields"], **changes["decision_fields"]}
        for secret_key in ("api_key", "fallback_api_key"):
            if secret_key in changes and type(changes[secret_key]) is str:
                if len(changes[secret_key]) > 4096:
                    raise LayaSettingsError("laya_config_invalid", f"{secret_key} 配置无效")
                normalized_secret = _normalize_api_key(changes[secret_key])
                next_values[secret_key] = current[secret_key] if normalized_secret == "" else normalized_secret
        # `proxy` follows the opposite rule. The page echoes the saved address, so
        # a key that is present but empty is the operator's "direct connection"
        # choice and must be stored as such; only a missing key keeps the current
        # value, which the merge above already handled.
        self._validate(next_values)
        next_values["revision"] = uuid4().hex
        self._write(next_values)
        return self.read()

    def _write(self, values: dict) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name("." + self.path.name + "." + uuid4().hex + ".tmp")
        payload = json.dumps(values, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        try:
            with temporary.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        finally:
            temporary.unlink(missing_ok=True)
        sig_source, sig_mtime, sig_size = self._stat_signature(self.path)
        now = monotonic()
        with _SETTINGS_LOCK:
            if sig_mtime >= 0:
                _RAW_CACHE[self.path] = (sig_source, sig_mtime, sig_size, _copy_settings_values(values), now)
            else:
                _RAW_CACHE.pop(self.path, None)
