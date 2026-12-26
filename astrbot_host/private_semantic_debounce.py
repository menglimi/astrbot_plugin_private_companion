"""Optional local ONNX and Laya turn-completeness scoring for private text intake."""

import asyncio
import importlib.util
import logging
import math
from pathlib import Path
import threading
import time


from companion_v2.conversation.private_debounce import (
    content_characters,
    ends_incomplete,
    has_deferral_or_media_cue,
)


logger = logging.getLogger(__name__)

FAST_PATH_LONG_TEXT_CHARS = 40
FAST_PATH_MIN_REMAINING_SECONDS = 0.3
FAST_PATH_MIN_VISIBLE_CHARS = 5
DEFAULT_LAYA_MAX_TIMEOUT_SECONDS = 2.0
LAYA_UNFINISHED_EXTENSION_SECONDS = 2.5
LAYA_UNCERTAIN_EXTENSION_SECONDS = 1.2
_TERMINAL_PUNCTUATION = ("。", "！", "？", "!", "?")


def fast_path_complete_reason(
    text,
    remaining,
    *,
    debounce_hold: bool | None = None,
    prototype_router=None,
    query_vector=None,
) -> str | None:
    """Return a non-empty skip reason when a burst can proceed without calling Laya.

    Any truthy return value means the burst is treated as complete in 0ms with
    zero network/model overhead. Never fast-paths ultra-short fragments
    (``visible_len <= 4``), bare punctuation (e.g. ``？`` / ``...``), trailing
    incomplete markers, or explicit deferral/media-coming semantic hold signals.
    """
    if remaining is not None:
        try:
            remaining_seconds = float(remaining)
            if math.isnan(remaining_seconds) or remaining_seconds <= FAST_PATH_MIN_REMAINING_SECONDS:
                return "budget_too_short"
        except (TypeError, ValueError):
            return "budget_too_short"
    stripped = str(text or "").strip()
    if not stripped:
        return "empty"
    if has_deferral_or_media_cue(
        stripped,
        debounce_hold=debounce_hold,
        prototype_router=prototype_router,
        query_vector=query_vector,
    ):
        return None
    if ends_incomplete(stripped):
        return None
    visible_len = sum(1 for char in stripped if not char.isspace())
    if visible_len < FAST_PATH_MIN_VISIBLE_CHARS or content_characters(stripped) == 0:
        return None
    if stripped.endswith(_TERMINAL_PUNCTUATION):
        return "terminal_punctuation"
    if visible_len >= FAST_PATH_LONG_TEXT_CHARS:
        return "long_complete"
    return None


class LocalCompleteness:
    MAX_CONCURRENT_INFERENCES = 2

    def __init__(self, options):
        self.threshold = float(options.get("threshold", 0.8))
        self.wait_seconds = options.get("maximum_wait_ms", 15000) / 1000
        self.timeout = options.get("inference_timeout_ms", 1500) / 1000
        self.directory = Path(options["model_dir"]).expanduser()
        if not (0 < self.threshold <= 1 and 0.01 <= self.wait_seconds <= 120
                and 0.01 <= self.timeout <= 10 and self.directory.is_absolute()):
            raise ValueError("invalid semantic debounce settings")
        self.closed = False
        self.worker = None
        self._session_workers: dict[str, asyncio.Task] = {}
        self._concurrency_semaphore: asyncio.Semaphore | None = None
        self._state_lock = threading.Lock()
        self._in_flight = 0
        self._pending_close = False
        self._deferred_bundle = None
        self._loaded_bundle = None
        self.model = asyncio.create_task(
            asyncio.to_thread(self._load_guarded),
            name="companion:semantic-debounce-model",
        )
        self.model.add_done_callback(self._on_loaded)

    def _load_guarded(self):
        bundle = self.load()
        release_now = None
        with self._state_lock:
            if self.closed or self._pending_close:
                release_now = bundle
            else:
                self._loaded_bundle = bundle
        if release_now is not None:
            self._release_bundle(release_now)
            return None
        return bundle

    def _on_loaded(self, task):
        if task.cancelled():
            return
        error = task.exception()
        if error:
            logger.warning("私聊语义防抖模型加载失败，使用计时规则 error=%s", type(error).__name__)
            return
        bundle = task.result()
        if bundle is None:
            return
        release_now = None
        with self._state_lock:
            if self.closed or self._pending_close:
                if self._loaded_bundle is not bundle and self._deferred_bundle is not bundle:
                    release_now = bundle
            else:
                self._loaded_bundle = bundle
        if release_now is not None:
            self._release_bundle(release_now)
            return
        logger.info("私聊语义防抖本地模型就绪 backend=onnx")

    @staticmethod
    def _release_bundle(bundle):
        if not isinstance(bundle, tuple) or len(bundle) < 2:
            return
        session = bundle[1]
        for method_name in ("close", "end_profiling"):
            method = getattr(session, method_name, None)
            if callable(method):
                try:
                    method()
                except Exception:
                    pass

    @staticmethod
    def loaded(task):
        if task.cancelled():
            return
        error = task.exception()
        if error:
            logger.warning("私聊语义防抖模型加载失败，使用计时规则 error=%s", type(error).__name__)
        else:
            logger.info("私聊语义防抖本地模型就绪 backend=onnx")

    def load(self):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        tokenizer = Tokenizer.from_file(str(self.directory / "tokenizer/tokenizer.json"))
        tokenizer.enable_truncation(max_length=64, direction="left")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        session = ort.InferenceSession(str(self.directory / "model.onnx"),
                                       sess_options=options, providers=["CPUExecutionProvider"])
        return tokenizer, session

    def predict(self, text):
        import numpy as np

        with self._state_lock:
            if self.closed or self._pending_close:
                raise RuntimeError("semantic debounce ONNX session is closed")
            bundle = self._loaded_bundle
            model_task = self.model
            if bundle is None and model_task is not None and model_task.done() and not model_task.cancelled():
                bundle = model_task.result()
                if bundle is not None:
                    self._loaded_bundle = bundle
            if bundle is None:
                raise RuntimeError("semantic debounce ONNX session is closed")
            self._in_flight += 1
        try:
            tokenizer, session = bundle
            encoded = tokenizer.encode(text[-2048:])
            values = {"input_ids": encoded.ids, "attention_mask": encoded.attention_mask,
                      "token_type_ids": encoded.type_ids}
            logits = session.run(["logits"], {
                field.name: np.asarray([values[field.name]], dtype=np.int64) for field in session.get_inputs()
            })[0][0]
            probabilities = np.exp(logits - logits.max())
            return float(probabilities[1] / probabilities.sum())
        finally:
            release_now = None
            with self._state_lock:
                self._in_flight = max(0, self._in_flight - 1)
                if self._in_flight == 0 and self._pending_close:
                    release_now = self._deferred_bundle if self._deferred_bundle is not None else self._loaded_bundle
                    self._deferred_bundle = None
                    self._loaded_bundle = None
                    self._pending_close = False
            if release_now is not None:
                self._release_bundle(release_now)

    async def score(self, text, remaining, *, session_key: str = "default"):
        if (self.closed or remaining <= 0 or self.model is None or not self.model.done()
                or self.model.cancelled() or self.model.exception()):
            return None
        key = str(session_key or "default")
        existing = self._session_workers.get(key)
        if existing is not None and not existing.done():
            return None
        if self._concurrency_semaphore is None:
            self._concurrency_semaphore = asyncio.Semaphore(self.MAX_CONCURRENT_INFERENCES)
        semaphore = self._concurrency_semaphore
        budget = min(self.timeout, float(remaining))
        if budget <= 0:
            return None

        async def _run_bounded():
            async with semaphore:
                if self.closed:
                    return None
                return await asyncio.to_thread(self.predict, text)

        task = asyncio.create_task(_run_bounded(), name=f"companion:semantic-debounce:{key[:24]}")
        self._session_workers[key] = task
        self.worker = task

        def _cleanup(done_task):
            if not done_task.cancelled():
                done_task.exception()
            if self._session_workers.get(key) is done_task:
                self._session_workers.pop(key, None)

        task.add_done_callback(_cleanup)
        try:
            score = await asyncio.wait_for(asyncio.shield(task), budget)
            return score if isinstance(score, (int, float)) and 0 <= score <= 1 else None
        except asyncio.CancelledError:
            if not self.closed:
                raise
            return None
        except Exception as error:
            logger.warning("私聊语义判断失败，使用计时规则 error=%s", type(error).__name__)
            return None

    def close(self):
        model_task = self.model
        tasks = list(self._session_workers.values())
        self._session_workers.clear()
        if self.worker is not None:
            tasks.append(self.worker)
        if model_task is not None:
            tasks.append(model_task)
        self.worker = None
        self.model = None
        release_now = None
        with self._state_lock:
            self.closed = True
            bundle = self._loaded_bundle
            self._loaded_bundle = None
            if bundle is None and model_task is not None and model_task.done() and not model_task.cancelled():
                try:
                    if model_task.exception() is None:
                        bundle = model_task.result()
                except Exception:
                    bundle = None
            if self._in_flight > 0:
                self._pending_close = True
                if bundle is not None and self._deferred_bundle is None:
                    self._deferred_bundle = bundle
            else:
                release_now = bundle if bundle is not None else self._deferred_bundle
                self._deferred_bundle = None
                self._pending_close = False
        for task in tasks:
            if task is not None and not task.done():
                task.cancel()
        if release_now is not None:
            self._release_bundle(release_now)

    async def aclose(self, *, timeout: float = 5.0):
        active_workers = [
            task for task in self._session_workers.values()
            if task is not None and not task.done()
        ]
        self.close()
        if active_workers:
            try:
                await asyncio.wait_for(
                    asyncio.gather(*active_workers, return_exceptions=True),
                    timeout=max(0.05, float(timeout)),
                )
            except asyncio.TimeoutError:
                pass


def classifier_from_config(config):
    options = config.get("private_debounce_semantic", {}) if isinstance(config, dict) else {}
    if not isinstance(options, dict) or not options.get("model_dir"):
        return None
    try:
        return LocalCompleteness(options)
    except (KeyError, ValueError, TypeError):
        logger.warning("私聊语义防抖配置无效，使用计时规则")
        return None


class LayaTurnCompleteness:
    """Single-head turn_state completeness classifier backed by the configured Laya service."""

    def __init__(
        self,
        service_resolver,
        *,
        options=None,
        wait_seconds=None,
        max_timeout=None,
        unfinished_extension_seconds=LAYA_UNFINISHED_EXTENSION_SECONDS,
        uncertain_extension_seconds=LAYA_UNCERTAIN_EXTENSION_SECONDS,
    ):
        self.service_resolver = service_resolver
        raw_options = options if isinstance(options, dict) else {}
        if wait_seconds is None:
            raw_wait = raw_options.get("maximum_wait_ms", 15000)
            try:
                resolved_wait = float(raw_wait) / 1000.0
            except (TypeError, ValueError):
                resolved_wait = 15.0
            self.wait_seconds = min(120.0, max(0.01, resolved_wait))
        else:
            self.wait_seconds = min(120.0, max(0.01, float(wait_seconds)))
        self._explicit_max_timeout = max_timeout is not None
        self.max_timeout = max(
            0.1,
            float(DEFAULT_LAYA_MAX_TIMEOUT_SECONDS if max_timeout is None else max_timeout),
        )
        self.unfinished_extension_seconds = min(
            self.wait_seconds, max(0.01, float(unfinished_extension_seconds))
        )
        self.uncertain_extension_seconds = min(
            self.wait_seconds, max(0.01, float(uncertain_extension_seconds))
        )
        self.closed = False

    async def classify_turn_state(
        self,
        text,
        remaining,
        *,
        context=None,
        input_parts=(),
        event_ref=None,
        recent_dialogue=(),
        elapsed_ms=None,
        input_count=None,
        attachment_kinds=(),
        debounce_hold: bool | None = None,
        prototype_router=None,
        query_vector=None,
    ) -> dict | None:
        """Return tri-state turn completeness dict or None on fail-open.

        Returns ``{"turn_state": "complete" | "unfinished" | "uncertain",
        "fast_path": bool, "reason": str}``.
        """
        if self.closed:
            return None
        skip_reason = fast_path_complete_reason(
            text,
            remaining,
            debounce_hold=debounce_hold,
            prototype_router=prototype_router,
            query_vector=query_vector,
        )
        if skip_reason is not None:
            logger.debug("[CompanionV2] 私聊 Laya 补话判断直通放行 reason=%s", skip_reason)
            return {"turn_state": "complete", "fast_path": True, "reason": skip_reason}
        has_image = any(str(kind) == "Image" for kind in (attachment_kinds or ()))
        if (
            has_deferral_or_media_cue(
                text,
                debounce_hold=debounce_hold,
                prototype_router=prototype_router,
                query_vector=query_vector,
            )
            and not has_image
        ):
            logger.debug("[CompanionV2] 私聊补话命中语义等待/发图保持信号，判定未说完")
            return {"turn_state": "unfinished", "fast_path": True, "reason": "deferral_cue"}
        service = self.service_resolver(context) if callable(self.service_resolver) else None
        if service is None:
            return None
        configured_timeout = None
        store = getattr(service, "store", None)
        if store is not None and callable(getattr(store, "raw", None)):
            try:
                values = store.raw()
                if not values.get("enabled"):
                    return None
                raw_configured = values.get("timeout_seconds")
                if type(raw_configured) in (int, float) and raw_configured > 0:
                    configured_timeout = float(raw_configured)
            except Exception:
                return None
        if self._explicit_max_timeout:
            base_timeout = self.max_timeout
        elif configured_timeout is not None:
            base_timeout = max(0.1, configured_timeout)
        else:
            base_timeout = self.max_timeout
        if remaining is None:
            budget = base_timeout
        else:
            try:
                budget = min(base_timeout, max(0.0, float(remaining)))
            except (TypeError, ValueError):
                return None
        if budget <= 0.05:
            return None
        set_trace = getattr(service, "set_trace", None)
        if callable(set_trace):
            set_trace(event_ref=event_ref, source="private_debounce")
        cleaned_parts = [str(item) for item in input_parts[-8:] if str(item).strip()]
        resolved_count = (
            input_count
            if isinstance(input_count, int) and not isinstance(input_count, bool) and input_count > 0
            else (len(cleaned_parts) if cleaned_parts else 1)
        )
        facts: dict = {
            "scope_kind": "private",
            "user_text": str(text or "")[-2000:],
            "input_parts": cleaned_parts,
            "input_count": resolved_count,
        }
        if recent_dialogue:
            deb_limit = 2
            deb_chars = 150
            if (
                getattr(service, "context_limits", None) is not None
                or getattr(service, "store", None) is not None
            ):
                from .core_reply_decision import resolve_service_decision_context_limits

                ctx_limits = resolve_service_decision_context_limits(service)
                deb_limit = max(2, int(ctx_limits.get("debounce_messages") or 2))
                deb_chars = max(150, int(ctx_limits.get("debounce_msg_chars") or 150))
            bounded_recent = []
            for item in list(recent_dialogue)[-deb_limit:]:
                if not isinstance(item, dict):
                    continue
                speaker = item.get("speaker") or item.get("role")
                body = str(item.get("text") or "").strip()[:deb_chars]
                if speaker in {"user", "assistant"} and body:
                    bounded_recent.append({"speaker": speaker, "text": body})
            if bounded_recent:
                facts["recent_dialogue"] = bounded_recent
        if type(elapsed_ms) in (int, float) and elapsed_ms >= 0:
            facts["elapsed_ms"] = int(elapsed_ms)
        if attachment_kinds:
            kinds = [str(kind).strip()[:24] for kind in attachment_kinds if str(kind).strip()][:6]
            if kinds:
                facts["attachment_kinds"] = kinds
        if has_deferral_or_media_cue(
            text,
            debounce_hold=debounce_hold,
            prototype_router=prototype_router,
            query_vector=query_vector,
        ):
            facts["deferral_cue"] = True
        started = time.monotonic()
        try:
            result = await asyncio.wait_for(
                service.classify_turn_completeness(facts, timeout_seconds=budget),
                timeout=budget + 0.15,
            )
        except asyncio.CancelledError:
            raise
        except Exception as error:
            elapsed_ms = round(max(0.0, (time.monotonic() - started) * 1000.0))
            logger.warning(
                "[CompanionV2] 私聊 Laya 补话判断失败，按计时规则收口 code=%s elapsed_ms=%d budget_ms=%d",
                getattr(error, "code", type(error).__name__),
                elapsed_ms,
                round(budget * 1000.0),
            )
            return None
        if not isinstance(result, dict) or result.get("status") != "ok":
            return None
        turn_state = result.get("turn_state")
        if turn_state not in {"complete", "unfinished", "uncertain"}:
            return None
        return {"turn_state": turn_state, "fast_path": False, "reason": "laya"}

    async def check_incomplete(
        self,
        text,
        remaining,
        *,
        context=None,
        input_parts=(),
        event_ref=None,
        recent_dialogue=(),
        elapsed_ms=None,
        input_count=None,
        attachment_kinds=(),
    ) -> bool | None:
        """Return True if Laya says the burst is unfinished, False if complete, None on fail-open."""
        outcome = await self.classify_turn_state(
            text,
            remaining,
            context=context,
            input_parts=input_parts,
            event_ref=event_ref,
            recent_dialogue=recent_dialogue,
            elapsed_ms=elapsed_ms,
            input_count=input_count,
            attachment_kinds=attachment_kinds,
        )
        if outcome is None:
            return None
        return outcome["turn_state"] == "unfinished"

    def close(self):
        self.closed = True


def _onnx_readiness(config, *, onnx_classifier=None) -> dict:
    options = config.get("private_debounce_semantic", {}) if isinstance(config, dict) else {}
    if not isinstance(options, dict) or not str(options.get("model_dir") or "").strip():
        return {"ready": False, "reason": "model_dir_missing"}
    raw_dir = str(options.get("model_dir") or "").strip()
    try:
        directory = Path(raw_dir).expanduser()
        threshold = float(options.get("threshold", 0.8))
        wait_seconds = float(options.get("maximum_wait_ms", 15000)) / 1000.0
        timeout = float(options.get("inference_timeout_ms", 1500)) / 1000.0
        if not (0 < threshold <= 1 and 0.01 <= wait_seconds <= 120
                and 0.01 <= timeout <= 10 and directory.is_absolute()):
            return {"ready": False, "reason": "config_invalid"}
    except (TypeError, ValueError, OSError):
        return {"ready": False, "reason": "config_invalid"}
    if onnx_classifier is not None:
        model_task = getattr(onnx_classifier, "model", None)
        if model_task is not None and model_task.done() and not model_task.cancelled():
            error = model_task.exception()
            if error is None:
                return {"ready": True, "reason": "ready"}
            if isinstance(error, ModuleNotFoundError):
                return {"ready": False, "reason": "dependencies_missing"}
            if isinstance(error, (FileNotFoundError, OSError)):
                return {"ready": False, "reason": "model_files_missing"}
            return {"ready": False, "reason": "load_failed"}
    has_deps = (importlib.util.find_spec("onnxruntime") is not None
                and importlib.util.find_spec("tokenizers") is not None)
    if not has_deps:
        return {"ready": False, "reason": "dependencies_missing"}
    if not ((directory / "model.onnx").is_file() and (directory / "tokenizer" / "tokenizer.json").is_file()):
        return {"ready": False, "reason": "model_files_missing"}
    if onnx_classifier is not None:
        model_task = getattr(onnx_classifier, "model", None)
        if model_task is not None and not model_task.done():
            return {"ready": False, "reason": "loading"}
    return {"ready": True, "reason": "ready"}


def _laya_readiness(data_root, *, context=None) -> dict:
    if data_root is None:
        return {"ready": False, "mode": "", "model": "", "reason": "config_unreadable"}
    try:
        from companion_v2.decision.store import LayaSettingsStore
        info = LayaSettingsStore(Path(data_root)).read()
    except Exception:
        return {"ready": False, "mode": "", "model": "", "reason": "config_unreadable"}
    mode = str(info.get("mode") or "")
    model = str(info.get("default_model") or "")
    if not info.get("enabled"):
        return {"ready": False, "mode": mode, "model": model, "reason": "disabled"}
    if mode == "local":
        if not info.get("package_installed"):
            return {"ready": False, "mode": mode, "model": model, "reason": "package_missing"}
        try:
            from .laya_client import local_runtime_status
            runtime = local_runtime_status(local_model_path=info.get("local_model_path", ""))
            if runtime.get("local_runtime_state") == "gpu_unavailable":
                return {"ready": False, "mode": mode, "model": model, "reason": "gpu_unavailable"}
        except Exception:
            pass
        if not info.get("model_cache_ready"):
            return {"ready": False, "mode": mode, "model": model, "reason": "model_missing"}
        return {"ready": True, "mode": mode, "model": model, "reason": "ready"}
    if mode == "astrbot":
        if context is not None:
            try:
                from .laya_client import astrbot_decision_catalog
                catalog = astrbot_decision_catalog(context)
                if not catalog.get("supported"):
                    return {"ready": False, "mode": mode, "model": model, "reason": "astrbot_decision_unsupported"}
                selected = str(info.get("astrbot_provider_id") or "").strip()
                providers = catalog.get("providers") or []
                if not providers:
                    return {"ready": False, "mode": mode, "model": model, "reason": "astrbot_provider_missing"}
                if selected and not any(item.get("id") == selected for item in providers):
                    return {"ready": False, "mode": mode, "model": model, "reason": "astrbot_provider_missing"}
                matched = next(
                    (item for item in providers if item.get("id") == (selected or catalog.get("default_provider_id"))),
                    providers[0],
                )
                return {"ready": True, "mode": mode, "model": str(matched.get("model") or model), "reason": "ready"}
            except Exception:
                return {"ready": False, "mode": mode, "model": model, "reason": "astrbot_decision_unsupported"}
        return {"ready": True, "mode": mode, "model": str(info.get("astrbot_provider_id") or model), "reason": "ready"}
    if mode == "gemini_decision":
        return {"ready": True, "mode": mode, "model": model, "reason": "ready"}
    if not str(info.get("endpoint") or "").strip():
        return {"ready": False, "mode": mode, "model": model, "reason": "endpoint_missing"}
    return {"ready": True, "mode": mode, "model": model, "reason": "ready"}


def semantic_debounce_status(config, *, data_root=None, onnx_classifier=None, context=None) -> dict:
    """Return secret-free, URL-free readiness metadata for ONNX and Laya debounce backends."""
    return {
        "onnx": _onnx_readiness(config, onnx_classifier=onnx_classifier),
        "laya": _laya_readiness(data_root, context=context),
    }


def apply_semantic_debounce_options(manager, options) -> bool:
    """Apply saved ``private_debounce_semantic`` knobs to a live, cached debounce manager.

    The plugin builds its private debounce manager once; both the Laya and ONNX
    classifiers snapshot ``maximum_wait_ms`` / ``threshold`` / ``inference_timeout_ms``
    at construction. This updates those snapshots in place (keeping pending turns and
    the loaded ONNX model) so Dashboard saves apply from the next input. Invalid values
    are ignored per field; returns whether anything changed.
    """
    raw = options if isinstance(options, dict) else {}

    def _number(key, low, high, *, open_low=False):
        value = raw.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        value = float(value)
        if value != value or value in (float("inf"), float("-inf")):
            return None
        if (value <= low if open_low else value < low) or value > high:
            return None
        return value

    wait_ms = _number("maximum_wait_ms", 10, 120000)
    threshold = _number("threshold", 0.0, 1.0, open_low=True)
    timeout_ms = _number("inference_timeout_ms", 10, 10000)
    changed = False
    laya = getattr(manager, "laya_semantic", None)
    if isinstance(laya, LayaTurnCompleteness) and wait_ms is not None:
        laya.wait_seconds = min(120.0, max(0.01, wait_ms / 1000.0))
        laya.unfinished_extension_seconds = min(laya.wait_seconds, max(0.01, LAYA_UNFINISHED_EXTENSION_SECONDS))
        laya.uncertain_extension_seconds = min(laya.wait_seconds, max(0.01, LAYA_UNCERTAIN_EXTENSION_SECONDS))
        changed = True
    local = getattr(manager, "semantic", None)
    if isinstance(local, LocalCompleteness):
        if wait_ms is not None:
            local.wait_seconds = wait_ms / 1000.0
            changed = True
        if threshold is not None:
            local.threshold = threshold
            changed = True
        if timeout_ms is not None:
            local.timeout = timeout_ms / 1000.0
            changed = True
    return changed
