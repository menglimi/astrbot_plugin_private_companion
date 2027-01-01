"""Compatibility access to AstrBot host entry points that move between releases.

AstrBot 4.30 reorganizes several host APIs and storage layouts:
- Main-agent builder moved from ``astrbot.core.astr_main_agent`` to
  ``astrbot.core.astr_agent_runtime.main_agent`` (and switched conversation
  records from JSON ``.history`` to structured ``.content``).
- Session switches moved from ``sp["session_service_config"]`` to
  ``sp["config_binding"].overrides`` managed by ``astrbot.core.session_overrides``.
- Native turn usage moved from ``ProviderStat`` to ``ChatRequestStat``.
- Active agent runners moved out of ``follow_up._ACTIVE_AGENT_RUNNERS`` onto
  ``runtime.active_turn(umo)`` / agent sessions and ``active_event_registry``.
- Built-in web search tools moved from ``astrbot.core.tools.web_search_tools``
  to ``astrbot.core.astr_agent_runtime.tools.web_search_tools``.
- Configuration moved from ``cfg["agent_runner"]`` to ``cfg["agent"]``.
- Provider modality detection moved to ``astrbot.core.provider.capabilities.supports_modality``.

All version-sensitive host lookups stay centralized in this module so business
modules remain decoupled from internal AstrBot layout changes and work across
both AstrBot 4.28-4.29.x and AstrBot 4.30+.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator, Mapping
from copy import deepcopy
import dataclasses
from datetime import datetime, timezone
import functools
import importlib
import inspect
import json
import logging
import math
import time
from typing import Any

logger = logging.getLogger(__name__)

_MAIN_AGENT_MODULE_CANDIDATES = (
    # AstrBot 4.30+ public runtime module.
    "astrbot.core.astr_agent_runtime.main_agent",
    # AstrBot 4.28-4.29 module, and the 4.3x package with the same API.
    "astrbot.core.astr_main_agent",
    # A package layout whose ``__init__`` does not re-export the builder.
    "astrbot.core.astr_main_agent.builder",
)


def _session_conv_for_module(module_name: str, module: Any):
    """Locate ``_get_session_conv`` alongside the matched main-agent module."""
    candidate = getattr(module, "_get_session_conv", None)
    if callable(candidate):
        return candidate
    base = module_name[:-8] if module_name.endswith(".builder") else module_name
    for extra_name in (f"{base}.request", base):
        if extra_name == module_name:
            continue
        try:
            extra_module = __import__(extra_name, fromlist=("_get_session_conv",))
        except ImportError:
            continue
        candidate = getattr(extra_module, "_get_session_conv", None)
        if callable(candidate):
            return candidate
    return None


async def _fallback_get_session_conv(*, event: Any, plugin_context: Any):
    """Fallback session conversation loader when the host does not export ``_get_session_conv``."""
    conv_mgr = plugin_context.conversation_manager
    umo = event.unified_msg_origin
    cid = await conv_mgr.get_curr_conversation_id(umo)
    if not cid:
        cid = await conv_mgr.new_conversation(umo, event.get_platform_id())
    conversation = None
    db = getattr(conv_mgr, "db", None)
    get_by_id = getattr(db, "get_conversation_by_id", None)
    get_legacy = getattr(conv_mgr, "get_conversation", None)
    if callable(get_by_id):
        conversation = await get_by_id(cid)
    elif callable(get_legacy):
        conversation = await get_legacy(umo, cid)
    if not conversation:
        cid = await conv_mgr.new_conversation(umo, event.get_platform_id())
        if callable(get_by_id):
            conversation = await get_by_id(cid)
        elif callable(get_legacy):
            conversation = await get_legacy(umo, cid)
    if not conversation:
        raise RuntimeError("无法创建新的对话。")
    return conversation


def resolve_main_agent_api():
    """Return ``(MainAgentBuildConfig, build_main_agent, get_session_conv)``.

    Resolves dynamically so both AstrBot 4.30+ (``astr_agent_runtime.main_agent``)
    and AstrBot 4.28-4.29 (``astr_main_agent``) layouts work seamlessly.
    """
    last_error: ImportError | None = None
    for module_name in _MAIN_AGENT_MODULE_CANDIDATES:
        try:
            module = __import__(module_name, fromlist=("MainAgentBuildConfig", "build_main_agent"))
            config, builder = module.MainAgentBuildConfig, module.build_main_agent
        except (ImportError, AttributeError) as error:
            last_error = error if isinstance(error, ImportError) else ImportError(str(error))
            continue
        if callable(builder):
            session_conv = _session_conv_for_module(module_name, module) or _fallback_get_session_conv
            return config, builder, session_conv
    raise ImportError("no AstrBot main-agent builder is available") from last_error


def callable_accepts_kwarg(func: Any, name: str) -> bool:
    """Return whether ``func`` accepts keyword argument ``name`` (or ``**kwargs``)."""
    try:
        signature = inspect.signature(func)
    except (TypeError, ValueError):
        return False
    for param in signature.parameters.values():
        if param.kind is inspect.Parameter.VAR_KEYWORD:
            return True
        if param.name == name and param.kind in (
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        ):
            return True
    return False


def build_main_agent_config(config_cls: Any, **kwargs: Any):
    """Instantiate ``MainAgentBuildConfig`` filtering fields supported by this AstrBot release."""
    if dataclasses.is_dataclass(config_cls):
        allowed = {item.name for item in dataclasses.fields(config_cls) if item.init}
        filtered = {key: value for key, value in kwargs.items() if key in allowed}
        return config_cls(**filtered)
    try:
        signature = inspect.signature(config_cls)
    except (TypeError, ValueError):
        return config_cls(**kwargs)
    has_var_kw = any(
        param.kind is inspect.Parameter.VAR_KEYWORD
        for param in signature.parameters.values()
    )
    if has_var_kw:
        return config_cls(**kwargs)
    allowed = {
        param.name
        for param in signature.parameters.values()
        if param.kind in (
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        )
    }
    return config_cls(**{key: value for key, value in kwargs.items() if key in allowed})


async def load_session_conversation(
    event: Any,
    plugin_context: Any,
    *,
    get_session_conv: Any = None,
) -> tuple[Any, list[Any]]:
    """Load the active session conversation and its decoded message contexts.

    Structured AstrBot 4.30+ ``ConversationRead.content`` takes precedence when
    present and is converted via ``conversation_manager.to_legacy_conversation``
    when available.  Legacy <=4.29 ``Conversation`` records keep their JSON
    string or list ``.history`` behavior; corrupt legacy JSON is treated as an
    empty history so a reporting turn can continue.
    """
    loader = get_session_conv
    if not callable(loader):
        _, _, loader = resolve_main_agent_api()
    conversation = await loader(event=event, plugin_context=plugin_context)
    raw_content = getattr(conversation, "content", None)
    if isinstance(raw_content, (list, tuple)):
        conv_mgr = getattr(plugin_context, "conversation_manager", None)
        to_legacy = getattr(conv_mgr, "to_legacy_conversation", None)
        legacy = to_legacy(conversation) if callable(to_legacy) else conversation
        return legacy, list(raw_content)

    raw_history = getattr(conversation, "history", None)
    if isinstance(raw_history, list):
        return conversation, list(raw_history)
    if isinstance(raw_history, str):
        if not raw_history:
            return conversation, []
        try:
            parsed_history = json.loads(raw_history)
        except json.JSONDecodeError as error:
            logger.warning(
                "[CompanionV2] 会话历史 JSON 损坏，已按空历史处理 error=%s",
                error,
            )
        else:
            if isinstance(parsed_history, list):
                return conversation, list(parsed_history)
            logger.warning(
                "[CompanionV2] 会话历史 JSON 不是列表，已按空历史处理 type=%s",
                type(parsed_history).__name__,
            )
    return conversation, []


try:
    MainAgentBuildConfig, build_main_agent, get_session_conv = resolve_main_agent_api()
except ImportError:
    # Keep the rest of the plugin loadable.  Only the Bilibili live "auto reply
    # through a full main agent" path depends on this builder; it will report a
    # clear runtime warning instead of taking the whole plugin down at import.
    MainAgentBuildConfig = None
    build_main_agent = None
    get_session_conv = None
    logger.warning(
        "[CompanionV2] 当前 AstrBot 没有兼容的主 Agent 构建入口；B站直播自动回复将不可用。"
    )


def has_main_agent_builder() -> bool:
    return callable(build_main_agent)


def _runner_from_turn(turn: Any) -> Any:
    """Extract the underlying native runner from an AstrBot 4.30 ``AgentTurn``."""
    if turn is None:
        return None
    session = getattr(turn, "session", None)
    runner = getattr(session, "_runner", None)
    if runner is not None:
        turn_event = getattr(getattr(turn, "input", None), "event", None)
        exec_event = getattr(getattr(getattr(runner, "run_context", None), "context", None), "event", None)
        if turn_event is not None and exec_event is not None and exec_event is not turn_event:
            return None
        return runner
    return getattr(turn, "_runner", None) or getattr(turn, "runner", None)


def _runtimes_from_context(star_context: Any) -> list[Any]:
    """Return registered AstrBot 4.30 ``AgentRuntime`` objects from a Star Context."""
    if star_context is None:
        return []
    ordered: list[Any] = []
    seen_ids: set[int] = set()

    def _add(candidate: Any) -> None:
        if candidate is None:
            return
        marker = id(candidate)
        if marker in seen_ids:
            return
        seen_ids.add(marker)
        ordered.append(candidate)

    agent_service = getattr(star_context, "agent", None)
    runtimes = getattr(agent_service, "_runtimes", None)
    if not isinstance(runtimes, Mapping):
        runtimes = getattr(agent_service, "runtimes", None)
    if isinstance(runtimes, Mapping):
        _add(runtimes.get("astrbot"))
        for name, runtime in runtimes.items():
            if name != "astrbot":
                _add(runtime)
    for direct in (
        agent_service,
        getattr(star_context, "agent_runtime", None),
        getattr(star_context, "runtime", None),
    ):
        if callable(getattr(direct, "active_turn", None)):
            _add(direct)
    return ordered


def _runtimes_from_star_registry() -> list[Any]:
    """Discover registered AstrBot 4.30 ``AgentRuntime`` objects via active Stars."""
    try:
        from astrbot.core.star.star import star_map, star_registry
    except ImportError:
        return []
    discovered: list[Any] = []
    seen_ids: set[int] = set()
    entries = [*tuple(star_registry or ()), *tuple((star_map or {}).values())]
    for metadata in entries:
        plugin = getattr(metadata, "star_cls", None)
        star_context = getattr(plugin, "context", None)
        for runtime in _runtimes_from_context(star_context):
            marker = id(runtime)
            if marker not in seen_ids:
                seen_ids.add(marker)
                discovered.append(runtime)
    return discovered


class _RuntimeActiveRunnersView(Mapping[str, Any]):
    """Read-only ``Mapping[umo, runner_or_turn]`` adapter over AstrBot 4.30 runtimes."""

    def __init__(self, runtimes: tuple[Any, ...]) -> None:
        self._runtimes = runtimes

    def __getitem__(self, umo: str) -> Any:
        if not umo:
            raise KeyError(umo)
        for runtime in self._runtimes:
            active_turn_fn = getattr(runtime, "active_turn", None)
            if not callable(active_turn_fn):
                continue
            try:
                turn = active_turn_fn(umo)
            except Exception:
                continue
            if turn is not None:
                session_runner = getattr(getattr(turn, "session", None), "_runner", None)
                runner = _runner_from_turn(turn)
                if runner is not None:
                    return runner
                if session_runner is not None:
                    continue
                return turn
        raise KeyError(umo)

    def __iter__(self) -> Iterator[str]:
        seen: set[str] = set()
        for runtime in self._runtimes:
            active_main = getattr(runtime, "_active_main", None)
            if isinstance(active_main, Mapping):
                for umo in tuple(active_main.keys()):
                    if isinstance(umo, str) and umo not in seen:
                        seen.add(umo)
                        yield umo

    def __len__(self) -> int:
        return sum(1 for _ in iter(self))


def active_host_runners(context: Any = None) -> Mapping[str, Any] | None:
    """Return a ``Mapping[umo, active_runner_or_turn]`` for AstrBot <=4.29 or 4.30+."""
    try:
        from astrbot.core.pipeline.process_stage.follow_up import _ACTIVE_AGENT_RUNNERS
    except (ImportError, AttributeError):
        _ACTIVE_AGENT_RUNNERS = None
    if isinstance(_ACTIVE_AGENT_RUNNERS, Mapping):
        return _ACTIVE_AGENT_RUNNERS

    runtimes: list[Any] = []
    seen_ids: set[int] = set()
    for runtime in (*_runtimes_from_context(context), *_runtimes_from_star_registry()):
        if not callable(getattr(runtime, "active_turn", None)):
            continue
        marker = id(runtime)
        if marker not in seen_ids:
            seen_ids.add(marker)
            runtimes.append(runtime)
    if not runtimes:
        return None
    return _RuntimeActiveRunnersView(tuple(runtimes))


def active_host_turns(context: Any = None) -> dict[str, Any]:
    """Return ``{umo: active_turn}`` directly from AstrBot 4.30+ runtimes without unwrapping."""
    turns: dict[str, Any] = {}
    seen_runtimes: set[int] = set()
    for runtime in (*_runtimes_from_context(context), *_runtimes_from_star_registry()):
        marker = id(runtime)
        if marker in seen_runtimes:
            continue
        seen_runtimes.add(marker)
        active_turn_fn = getattr(runtime, "active_turn", None)
        active_main = getattr(runtime, "_active_main", None)
        if isinstance(active_main, Mapping):
            for umo in tuple(active_main.keys()):
                if not isinstance(umo, str) or not umo or umo in turns:
                    continue
                turn = None
                if callable(active_turn_fn):
                    try:
                        turn = active_turn_fn(umo)
                    except Exception:
                        turn = None
                if turn is None:
                    turn = active_main.get(umo)
                if turn is not None:
                    turns[umo] = turn
    return turns


def _host_turn_is_done(target: Any) -> bool:
    if target is None:
        return True
    done_attr = getattr(target, "done", None)
    if callable(done_attr):
        try:
            if done_attr():
                return True
        except Exception:
            pass
    elif isinstance(done_attr, bool) and done_attr:
        return True
    task = getattr(target, "_task", None)
    if task is not None:
        task_done = getattr(task, "done", None)
        if callable(task_done):
            try:
                if task_done():
                    return True
            except Exception:
                pass
    return False


def _host_turn_event(turn: Any, runner: Any) -> Any:
    if turn is not None:
        turn_event = getattr(getattr(turn, "input", None), "event", None)
        if turn_event is not None:
            return turn_event
        direct_event = getattr(turn, "event", None)
        if direct_event is not None:
            return direct_event
    if runner is not None:
        exec_event = getattr(getattr(getattr(runner, "run_context", None), "context", None), "event", None)
        if exec_event is not None:
            return exec_event
        return getattr(runner, "event", None)
    return None


def _matches_event_filter(bound_event: Any, *, exclude_event: Any = None, match_event: Any = None) -> bool:
    if exclude_event is not None and bound_event is exclude_event:
        return False
    if match_event is not None and bound_event is not match_event:
        return False
    return True


def resolve_active_host_turn(
    umo: str,
    context: Any = None,
    *,
    exclude_event: Any = None,
    match_event: Any = None,
) -> tuple[Any | None, Any | None]:
    """Resolve the active ``(turn, runner)`` holding ``umo`` across AstrBot <=4.29 and 4.30+."""
    if not isinstance(umo, str) or not umo.strip():
        return None, None
    normalized_umo = umo.strip()

    runtimes: list[Any] = []
    seen_runtimes: set[int] = set()
    for runtime in (*_runtimes_from_context(context), *_runtimes_from_star_registry()):
        marker = id(runtime)
        if marker not in seen_runtimes:
            seen_runtimes.add(marker)
            runtimes.append(runtime)

    for runtime in runtimes:
        active_turn_fn = getattr(runtime, "active_turn", None)
        if callable(active_turn_fn):
            try:
                turn = active_turn_fn(normalized_umo)
            except Exception:
                turn = None
            if turn is not None and not _host_turn_is_done(turn):
                runner = _runner_from_turn(turn)
                bound_event = _host_turn_event(turn, runner)
                if _matches_event_filter(
                    bound_event, exclude_event=exclude_event, match_event=match_event
                ):
                    return turn, runner

        sessions = getattr(runtime, "_sessions", None)
        if isinstance(sessions, Mapping):
            for session in tuple(sessions.values()):
                if (
                    getattr(session, "umo", None) != normalized_umo
                    or getattr(session, "is_main", True) is False
                ):
                    continue
                turn = getattr(session, "active_turn", None)
                if turn is None or _host_turn_is_done(turn):
                    continue
                runner = _runner_from_turn(turn)
                bound_event = _host_turn_event(turn, runner)
                if _matches_event_filter(
                    bound_event, exclude_event=exclude_event, match_event=match_event
                ):
                    return turn, runner

    try:
        from astrbot.core.pipeline.process_stage.follow_up import _ACTIVE_AGENT_RUNNERS
    except (ImportError, AttributeError):
        _ACTIVE_AGENT_RUNNERS = None
    if isinstance(_ACTIVE_AGENT_RUNNERS, Mapping):
        runner = _ACTIVE_AGENT_RUNNERS.get(normalized_umo)
        if runner is not None and not _host_turn_is_done(runner):
            bound_event = _host_turn_event(None, runner)
            if _matches_event_filter(
                bound_event, exclude_event=exclude_event, match_event=match_event
            ):
                return None, runner

    return None, None


@functools.lru_cache(maxsize=1)
def host_pipeline_closes_stopped_generators() -> bool:
    """Return True when AstrBot's ``PipelineScheduler`` closes stopped stage generators.

    AstrBot 4.30+ wraps stage async generators in ``contextlib.aclosing(...)``
    so calling ``event.stop_event()`` mid-streaming still unwinds
    ``InternalAgentSubStage`` and releases ``session_lock``. Older AstrBot
    <=4.29.x executes ``if event.is_stopped(): break`` without closing the
    suspended generator, leaking ``session_lock_manager.acquire_lock(umo)``.
    """
    try:
        from astrbot.core.pipeline.scheduler import PipelineScheduler
        source = inspect.getsource(PipelineScheduler._process_stages)
    except Exception:
        return True
    return "aclosing" in source


def is_host_session_lock_held(umo: str) -> bool | None:
    """Best-effort read-only probe of AstrBot's per-UMO ``session_lock_manager``."""
    if not isinstance(umo, str) or not umo.strip():
        return None
    try:
        from astrbot.core.utils.session_lock import session_lock_manager
    except Exception:
        return None
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return None
    try:
        loop_managers = getattr(session_lock_manager, "_loop_managers", None)
        if loop_managers is None:
            return None
        loop_mgr = loop_managers.get(loop)
        if loop_mgr is None:
            return False
        locks = getattr(loop_mgr, "_locks", None)
        if not isinstance(locks, Mapping):
            return None
        lock = locks.get(umo.strip())
        if lock is None:
            return False
        locked = getattr(lock, "locked", None)
        return bool(locked()) if callable(locked) else None
    except Exception:
        return None


def _age_seconds_from_timestamp(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        moment = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
        return max(0.0, (datetime.now(timezone.utc) - moment).total_seconds())
    if isinstance(value, (int, float)):
        numeric = float(value)
        if not math.isfinite(numeric) or numeric < 0:
            return None
        if numeric > 1e11:
            numeric /= 1000.0
        if numeric > 1_000_000_000:
            return max(0.0, time.time() - numeric)
        return max(0.0, time.monotonic() - numeric)
    return None


def _finite_non_negative(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    numeric = float(value)
    if not math.isfinite(numeric) or numeric < 0:
        return None
    return numeric


def inspect_active_host_turn(turn: Any, runner: Any = None) -> dict[str, Any]:
    """Read duck-typed identity, elapsed/idle age, and progress signature for a host turn."""
    turn_id = (
        getattr(turn, "id", None)
        or getattr(turn, "turn_id", None)
        or (f"runner:{id(runner)}" if runner is not None else f"turn:{id(turn)}")
    )
    elapsed: float | None = None
    if turn is not None:
        try:
            elapsed = _finite_non_negative(getattr(turn, "elapsed_seconds", None))
        except Exception:
            elapsed = None
        if elapsed is None:
            for attr in ("_started_at", "started_at", "created_at"):
                try:
                    age = _age_seconds_from_timestamp(getattr(turn, attr, None))
                except Exception:
                    age = None
                if age is not None:
                    elapsed = age
                    break

    idle: float | None = None
    event_count: int | None = None
    if turn is not None:
        for attr in ("idle_seconds", "seconds_since_last_progress"):
            try:
                candidate = _finite_non_negative(getattr(turn, attr, None))
            except Exception:
                candidate = None
            if candidate is not None:
                idle = candidate
                break
        if idle is None:
            for attr in ("last_progress_at", "last_activity_at", "updated_at"):
                try:
                    age = _age_seconds_from_timestamp(getattr(turn, attr, None))
                except Exception:
                    age = None
                if age is not None:
                    idle = age
                    break
        events = getattr(turn, "_events", None)
        if not isinstance(events, (list, tuple)):
            raw_events = getattr(turn, "events", None)
            events = raw_events if isinstance(raw_events, (list, tuple)) else None
        if isinstance(events, (list, tuple)):
            event_count = len(events)
            if idle is None and events:
                try:
                    idle = _age_seconds_from_timestamp(getattr(events[-1], "created_at", None))
                except Exception:
                    idle = None

    runner_sig: tuple[Any, ...] = ()
    if runner is not None:
        run_context = getattr(runner, "run_context", None)
        messages = getattr(run_context, "messages", None)
        msg_count = len(messages) if isinstance(messages, (list, tuple)) else 0
        step_used = getattr(runner, "_step_budget_used", None)
        stats = getattr(runner, "stats", None)
        usage = getattr(stats, "token_usage", None)
        total_tokens = getattr(usage, "total", None)
        parts = getattr(runner, "_message_parts", None)
        part_count = len(parts) if isinstance(parts, (list, tuple)) else 0
        state = getattr(runner, "_state", getattr(runner, "state", None))
        runner_sig = (msg_count, step_used, total_tokens, part_count, str(state))

    progress_sig = (
        event_count,
        getattr(turn, "has_emitted_visible_text", None) if turn is not None else None,
        getattr(turn, "progress_count", None) if turn is not None else None,
        getattr(turn, "step_count", None) if turn is not None else None,
        runner_sig,
    )
    return {
        "turn_id": str(turn_id),
        "elapsed_seconds": elapsed,
        "idle_seconds": idle,
        "progress_signature": progress_sig,
    }


def stop_active_host_turn(
    turn: Any,
    runner: Any = None,
    *,
    force_cancel: bool = False,
    pending_tasks: set[asyncio.Task[Any]] | None = None,
) -> str | None:
    """Invoke duck-typed stop/cancel controls on a stalled host turn or runner."""
    targets: tuple[tuple[str, Any, tuple[str, ...]], ...] = (
        (
            ("turn", turn, ("cancel",)),
            ("runner", runner, ("cancel", "abort", "request_stop")),
        )
        if force_cancel
        else (
            ("turn", turn, ("request_stop", "stop", "cancel")),
            ("runner", runner, ("request_stop", "stop", "abort", "cancel")),
        )
    )
    for label, target, methods in targets:
        if target is None:
            continue
        for method_name in methods:
            hook = getattr(target, method_name, None)
            if not callable(hook):
                continue
            try:
                result = hook()
            except Exception as error:
                logger.warning(
                    "[CompanionV2] 调用宿主轮次停止方法失败 action=%s.%s error_type=%s",
                    label, method_name, type(error).__name__,
                )
                continue
            if inspect.isawaitable(result):
                task = asyncio.ensure_future(result)
                if pending_tasks is not None:
                    pending_tasks.add(task)

                def _on_done(
                    done_task: asyncio.Task[Any],
                    _label: str = label,
                    _method: str = method_name,
                ) -> None:
                    if pending_tasks is not None:
                        pending_tasks.discard(done_task)
                    if done_task.cancelled():
                        return
                    try:
                        exc = done_task.exception()
                    except Exception:
                        exc = None
                    if exc is not None:
                        logger.warning(
                            "[CompanionV2] 宿主轮次停止异步任务失败 action=%s.%s error_type=%s",
                            _label, _method, type(exc).__name__,
                        )

                task.add_done_callback(_on_done)
            return f"{label}.{method_name}"
    return None


async def is_session_tts_enabled(context: Any, umo: str) -> bool:
    """Return whether TTS is enabled for ``umo`` across AstrBot <=4.29 and 4.30+."""
    if not umo:
        return False
    return await SessionOverridesCompat.is_tts_enabled(umo, context=context) is True


def import_web_search_tools() -> Any:
    """Import AstrBot's built-in web search module across 4.30+ and <=4.29 layouts."""
    try:
        return importlib.import_module("astrbot.core.astr_agent_runtime.tools.web_search_tools")
    except ImportError:
        return importlib.import_module("astrbot.core.tools.web_search_tools")


def ensure_dashboard_registration(plugin):
    """Restore this initialized Star's metadata to the AstrBot dashboard registry."""
    try:
        from astrbot.core.star.star import star_map, star_registry
    except ImportError:
        return False

    module_path = type(plugin).__module__
    metadata = star_map.get(module_path)
    if (metadata is None or not metadata.activated or metadata.module_path != module_path
            or metadata.star_cls is not plugin or any(item.module_path == module_path for item in star_registry)):
        return False
    star_registry.append(metadata)
    logger.info("[CompanionV2] 已恢复 AstrBot 插件面板注册")
    return True


def _parse_version_tuple(version: Any) -> tuple[int, ...] | None:
    if not isinstance(version, str) or not version.strip():
        return None
    parts: list[int] = []
    for token in version.strip().lstrip("vV").split("."):
        digits = ""
        for char in token:
            if char.isdigit():
                digits += char
            else:
                break
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts) if parts else None


def _host_sp():
    from astrbot.core import sp
    return sp


def _session_overrides_module():
    try:
        session_overrides = importlib.import_module("astrbot.core.session_overrides")
    except ImportError:
        return None
    if callable(getattr(session_overrides, "update_overrides", None)):
        return session_overrides
    return None


class SessionOverridesCompat:
    """Read/write AstrBot per-session switches across 4.29.x and 4.30+.

    AstrBot 4.30+ stores session switches under ``sp["config_binding"].overrides``:
    - ``provider_settings.enable`` <-> ``llm_enabled``
    - ``provider_tts_settings.enable`` <-> ``tts_enabled``
    - ``platform_settings.id_blacklist`` <-> ``session_enabled``
    - ``agent.config.persona.persona_id`` (or ``agent.config.persona_id``) <-> ``persona_id``

    AstrBot 4.29.x stores the flat dictionary under ``sp["session_service_config"]``.
    """

    LEGACY_KEY = "session_service_config"
    DEFAULT_BINDING_KEY = "config_binding"
    LLM_ENABLE_PATH = "provider_settings.enable"
    TTS_ENABLE_PATH = "provider_tts_settings.enable"
    BLACKLIST_PATH = "platform_settings.id_blacklist"
    PERSONA_ASTRBOT_PATH = "agent.config.persona.persona_id"
    PERSONA_EXTERNAL_PATH = "agent.config.persona_id"

    @classmethod
    def binding_key(cls) -> str:
        try:
            from astrbot.core.config_bindings import BINDING_KEY
            if isinstance(BINDING_KEY, str) and BINDING_KEY:
                return BINDING_KEY
        except ImportError:
            pass
        return cls.DEFAULT_BINDING_KEY

    @classmethod
    def uses_config_binding(cls, *, host_version: str | None = None) -> bool:
        parsed = _parse_version_tuple(host_version)
        if parsed is not None and parsed < (4, 30):
            return False
        if _session_overrides_module() is not None:
            return True
        return parsed is not None and parsed >= (4, 30)

    @classmethod
    def persona_override_path(cls, context: Any = None, umo: str = "") -> str:
        cfg = None
        getter = getattr(context, "get_config", None)
        if callable(getter):
            try:
                cfg = getter(umo=umo) if umo else getter()
            except TypeError:
                try:
                    cfg = getter()
                except Exception:
                    cfg = None
            except Exception:
                cfg = None
        if isinstance(cfg, Mapping):
            agent = cfg.get("agent")
            if isinstance(agent, Mapping) and agent:
                runtime = agent.get("runtime", "astrbot")
                return cls.PERSONA_ASTRBOT_PATH if runtime == "astrbot" else cls.PERSONA_EXTERNAL_PATH
        return cls.PERSONA_ASTRBOT_PATH

    @classmethod
    def decode_binding_or_legacy(cls, umo: str, raw: Any) -> dict[str, Any]:
        """Normalize either a 4.30 ``config_binding`` record or a 4.29 flat dict."""
        if raw is None:
            return {}
        if not isinstance(raw, Mapping):
            raise ValueError("native session settings are not an object")
        if "overrides" in raw or "profile_id" in raw:
            overrides = raw.get("overrides")
            if not isinstance(overrides, Mapping):
                return {}
            return cls.overrides_to_services(umo, overrides)
        return dict(raw)

    @classmethod
    def overrides_to_services(cls, umo: str, overrides: Mapping[str, Any]) -> dict[str, Any]:
        services: dict[str, Any] = {}
        llm = overrides.get(cls.LLM_ENABLE_PATH)
        if type(llm) is bool:
            services["llm_enabled"] = llm
        tts = overrides.get(cls.TTS_ENABLE_PATH)
        if type(tts) is bool:
            services["tts_enabled"] = tts
        blacklist = overrides.get(cls.BLACKLIST_PATH)
        if isinstance(blacklist, (list, tuple)):
            normalized = {str(item).strip() for item in blacklist if isinstance(item, str) and item.strip()}
            services["session_enabled"] = umo not in normalized
        persona = overrides.get(cls.PERSONA_ASTRBOT_PATH)
        if not (isinstance(persona, str) and persona):
            persona = overrides.get(cls.PERSONA_EXTERNAL_PATH)
        if isinstance(persona, str) and persona:
            services["persona_id"] = persona
        return services

    @classmethod
    def _base_blacklist(cls, context: Any, umo: str) -> list[str]:
        """Read inherited profile blacklist (best-effort) before applying session overrides."""
        acm = getattr(context, "astrbot_config_mgr", None)
        base_cfg = None
        if acm is not None:
            try:
                conf_info = acm.get_conf_info(umo)
                conf_id = conf_info.get("id") if isinstance(conf_info, Mapping) else None
                confs = getattr(acm, "confs", None)
                if isinstance(confs, Mapping):
                    base_cfg = confs.get(conf_id) or getattr(acm, "default_conf", None)
            except Exception:
                base_cfg = None
        if base_cfg is None:
            getter = getattr(context, "get_config", None)
            if callable(getter):
                try:
                    base_cfg = getter()
                except Exception:
                    base_cfg = None
        if not isinstance(base_cfg, Mapping):
            return []
        platform_settings = base_cfg.get("platform_settings")
        raw_list = platform_settings.get("id_blacklist") if isinstance(platform_settings, Mapping) else None
        if not isinstance(raw_list, (list, tuple)):
            return []
        return list(dict.fromkeys(str(item).strip() for item in raw_list if isinstance(item, str) and item.strip()))

    @classmethod
    async def read(
        cls,
        umo: str,
        *,
        sp_client: Any = None,
        host_version: str | None = None,
    ) -> dict[str, Any]:
        sp_obj = sp_client if sp_client is not None else _host_sp()
        key = cls.binding_key() if cls.uses_config_binding(host_version=host_version) else cls.LEGACY_KEY
        raw = await sp_obj.get_async(scope="umo", scope_id=umo, key=key, default={})
        return cls.decode_binding_or_legacy(umo, raw)

    @classmethod
    async def warm_all(
        cls,
        *,
        sp_client: Any = None,
        host_version: str | None = None,
    ) -> list[tuple[str, dict[str, Any]]]:
        sp_obj = sp_client if sp_client is not None else _host_sp()
        key = cls.binding_key() if cls.uses_config_binding(host_version=host_version) else cls.LEGACY_KEY
        rows = await sp_obj.range_get_async(scope="umo", scope_id=None, key=key)
        loaded: list[tuple[str, dict[str, Any]]] = []
        for row in rows or ():
            umo = getattr(row, "scope_id", None)
            raw = getattr(row, "value", None)
            val = raw.get("val") if isinstance(raw, Mapping) else None
            if type(umo) is not str or not umo or not isinstance(val, Mapping):
                continue
            try:
                services = cls.decode_binding_or_legacy(umo, val)
            except ValueError:
                continue
            loaded.append((umo, services))
        return loaded

    @classmethod
    async def write(
        cls,
        umo: str,
        changes: Mapping[str, Any],
        *,
        context: Any = None,
        sp_client: Any = None,
        host_version: str | None = None,
    ) -> dict[str, Any]:
        sp_obj = sp_client if sp_client is not None else _host_sp()
        if not cls.uses_config_binding(host_version=host_version):
            services = dict(
                await sp_obj.get_async(scope="umo", scope_id=umo, key=cls.LEGACY_KEY, default={}) or {}
            )
            for field in ("llm_enabled", "tts_enabled", "session_enabled"):
                if field in changes:
                    services[field] = bool(changes[field])
            if "persona_id" in changes:
                if changes["persona_id"]:
                    services["persona_id"] = changes["persona_id"]
                else:
                    services.pop("persona_id", None)
            await sp_obj.put_async(scope="umo", scope_id=umo, key=cls.LEGACY_KEY, value=services)
            return services

        bkey = cls.binding_key()
        so_mod = _session_overrides_module()
        use_official = so_mod is not None and (sp_client is None or sp_client is _host_sp())

        existing_raw = await sp_obj.get_async(scope="umo", scope_id=umo, key=bkey, default={}) or {}
        existing_overrides = (
            dict(existing_raw.get("overrides") or {})
            if isinstance(existing_raw, Mapping) and isinstance(existing_raw.get("overrides"), Mapping)
            else {}
        )

        override_changes: dict[str, Any] = {}
        if "llm_enabled" in changes:
            override_changes[cls.LLM_ENABLE_PATH] = bool(changes["llm_enabled"])
        if "tts_enabled" in changes:
            override_changes[cls.TTS_ENABLE_PATH] = bool(changes["tts_enabled"])
        if "persona_id" in changes:
            persona_path = cls.persona_override_path(context, umo)
            other_path = (
                cls.PERSONA_EXTERNAL_PATH
                if persona_path == cls.PERSONA_ASTRBOT_PATH
                else cls.PERSONA_ASTRBOT_PATH
            )
            if changes["persona_id"]:
                override_changes[persona_path] = changes["persona_id"]
                if other_path in existing_overrides:
                    override_changes[other_path] = None
            else:
                override_changes[persona_path] = None
                override_changes[other_path] = None
        if "session_enabled" in changes:
            base_bl = cls._base_blacklist(context, umo)
            current_bl_raw = existing_overrides.get(cls.BLACKLIST_PATH)
            current_bl = (
                [str(item).strip() for item in current_bl_raw if isinstance(item, str) and item.strip()]
                if isinstance(current_bl_raw, (list, tuple))
                else list(base_bl)
            )
            if changes["session_enabled"] is False:
                override_changes[cls.BLACKLIST_PATH] = list(dict.fromkeys([*current_bl, umo]))
            else:
                filtered = [item for item in current_bl if item != umo]
                if umo not in base_bl and filtered == base_bl:
                    override_changes[cls.BLACKLIST_PATH] = None
                else:
                    override_changes[cls.BLACKLIST_PATH] = filtered

        if use_official:
            updated_overrides = await so_mod.update_overrides(umo, override_changes)
            if not isinstance(updated_overrides, Mapping):
                updated_overrides = dict(existing_overrides)
                for path, val in override_changes.items():
                    if val is None:
                        updated_overrides.pop(path, None)
                    else:
                        updated_overrides[path] = deepcopy(val)
        else:
            binding = dict(existing_raw) if isinstance(existing_raw, Mapping) else {}
            binding.setdefault("profile_id", None)
            updated_overrides = deepcopy(existing_overrides)
            for path, val in override_changes.items():
                if val is None:
                    updated_overrides.pop(path, None)
                else:
                    updated_overrides[path] = deepcopy(val)
            binding["overrides"] = updated_overrides
            if updated_overrides or binding.get("profile_id") is not None:
                await sp_obj.put_async(scope="umo", scope_id=umo, key=bkey, value=binding)
            else:
                remover = getattr(sp_obj, "remove_async", None)
                if callable(remover):
                    await remover(scope="umo", scope_id=umo, key=bkey)
                else:
                    await sp_obj.put_async(scope="umo", scope_id=umo, key=bkey, value=binding)

        return cls.overrides_to_services(umo, updated_overrides)

    @classmethod
    async def is_tts_enabled(
        cls,
        umo: str,
        *,
        context: Any = None,
        sp_client: Any = None,
        host_version: str | None = None,
    ) -> bool:
        """Check whether host TTS is enabled for ``umo`` across 4.29.x and 4.30+."""
        if not cls.uses_config_binding(host_version=host_version):
            try:
                from astrbot.core.star.session_llm_manager import SessionServiceManager
                return await SessionServiceManager.is_tts_enabled_for_session(umo) is True
            except ImportError:
                pass
        services = await cls.read(umo, sp_client=sp_client, host_version=host_version)
        if "tts_enabled" in services:
            return bool(services["tts_enabled"])
        getter = getattr(context, "get_config", None)
        if callable(getter):
            try:
                cfg = getter(umo)
            except TypeError:
                try:
                    cfg = getter(umo=umo)
                except Exception:
                    cfg = {}
            except Exception:
                cfg = {}
            if isinstance(cfg, Mapping):
                tts = cfg.get("provider_tts_settings")
                if isinstance(tts, Mapping) and type(tts.get("enable")) is bool:
                    return bool(tts["enable"])
        return True


def find_active_runners_for_event(event: Any) -> list[Any]:
    """Collect active runner instances bound to ``event`` across AstrBot 4.29 and 4.30+."""
    runners: list[Any] = []
    seen: set[int] = set()

    def _add(candidate: Any) -> None:
        if candidate is None or id(candidate) in seen:
            return
        seen.add(id(candidate))
        runners.append(candidate)

    registry = active_host_runners()
    if registry is not None:
        umo = getattr(event, "unified_msg_origin", None)
        runner = registry.get(umo) if umo else None
        runner_event = getattr(getattr(getattr(runner, "run_context", None), "context", None), "event", None)
        if runner is not None and runner_event is event:
            _add(runner)

    try:
        from astrbot.core.utils.active_event_registry import active_event_registry
        callbacks = getattr(active_event_registry, "_agent_stop_callbacks", None)
        registered = callbacks.get(event) if isinstance(callbacks, Mapping) else None
        items = (registered,) if callable(registered) else (tuple(registered) if registered is not None else ())
        for callback in items:
            owner = getattr(callback, "__self__", None)
            runner = getattr(getattr(owner, "session", None), "_runner", None)
            runner_event = getattr(getattr(getattr(runner, "run_context", None), "context", None), "event", None)
            if runner is not None and runner_event is event:
                _add(runner)
    except Exception:
        pass

    return runners


def host_agent_section(cfg: Any) -> tuple[str, Mapping[str, Any]]:
    """Return ``(section_key, section_mapping)`` for 4.30 ``agent`` or 4.29 ``agent_runner``."""
    if not isinstance(cfg, Mapping):
        return "", {}
    agent = cfg.get("agent")
    if isinstance(agent, Mapping) and agent:
        return "agent", agent
    runner = cfg.get("agent_runner")
    if isinstance(runner, Mapping) and runner:
        return "agent_runner", runner
    return "", {}


def is_local_agent_runtime(cfg: Any) -> bool:
    """Return True when ``cfg`` selects AstrBot's built-in local agent runtime."""
    key, section = host_agent_section(cfg)
    if key == "agent":
        return section.get("runtime", "astrbot") == "astrbot"
    if key == "agent_runner":
        return section.get("runner_type") == "local"
    return True


def default_chat_provider_id(cfg: Any, *, provider_manager: Any = None) -> str:
    """Resolve the default chat provider ID across 4.30 ``agent`` and 4.29 ``agent_runner``."""
    if not isinstance(cfg, Mapping):
        cfg = {}
    key, section = host_agent_section(cfg)
    if key:
        if not is_local_agent_runtime(cfg):
            return ""
        inner = section.get("config")
        model = inner.get("model") if isinstance(inner, Mapping) else None
        pid = model.get("provider_id", "") if isinstance(model, Mapping) else ""
        return pid if isinstance(pid, str) else ""
    provider_settings = cfg.get("provider_settings")
    default = provider_settings.get("default_provider_id", "") if isinstance(provider_settings, Mapping) else ""
    if isinstance(default, str) and default:
        return default
    fallback = getattr(provider_manager, "default_chat_provider_id", "") if provider_manager is not None else ""
    return fallback if isinstance(fallback, str) else ""


def fallback_chat_provider_ids(cfg: Any) -> tuple[str, Any]:
    """Return ``(dotted_path, raw_fallback_ids)`` across 4.30 ``agent`` and 4.29 ``agent_runner``."""
    key, section = host_agent_section(cfg)
    if not key:
        return "", None
    inner = section.get("config")
    model = inner.get("model") if isinstance(inner, Mapping) else None
    fb = model.get("fallback_provider_ids") if isinstance(model, Mapping) else None
    if fb is None and isinstance(section.get("fallback_provider_ids"), (list, tuple, str)):
        return f"{key}.fallback_provider_ids", section.get("fallback_provider_ids")
    return f"{key}.config.model.fallback_provider_ids", fb


def provider_supports_modality(provider: Any, modality: str) -> bool:
    """Check whether an AstrBot provider declares support for ``modality``."""
    config = getattr(provider, "provider_config", None)
    if isinstance(config, Mapping):
        try:
            from astrbot.core.provider.capabilities import supports_modality
            return bool(supports_modality(provider, modality))
        except ImportError:
            pass
        try:
            from astrbot.core.astr_main_agent import _provider_supports_modality
            return bool(_provider_supports_modality(provider, modality))
        except ImportError:
            pass
    modalities = config.get("modalities") if isinstance(config, Mapping) else None
    if modalities is None or modalities == []:
        return True
    return isinstance(modalities, list) and modality in modalities


def host_usage_models() -> tuple[Any, Any]:
    """Return ``(ProviderStat, ChatRequestStat)`` from ``astrbot.core.db.po`` (either may be None)."""
    provider_stat = None
    chat_request_stat = None
    try:
        from astrbot.core.db import po as host_po
        provider_stat = getattr(host_po, "ProviderStat", None)
        chat_request_stat = getattr(host_po, "ChatRequestStat", None)
    except ImportError:
        pass
    return provider_stat, chat_request_stat


__all__ = [
    "MainAgentBuildConfig",
    "SessionOverridesCompat",
    "active_host_runners",
    "active_host_turns",
    "build_main_agent",
    "build_main_agent_config",
    "callable_accepts_kwarg",
    "default_chat_provider_id",
    "ensure_dashboard_registration",
    "fallback_chat_provider_ids",
    "find_active_runners_for_event",
    "get_session_conv",
    "has_main_agent_builder",
    "host_agent_section",
    "host_pipeline_closes_stopped_generators",
    "host_usage_models",
    "import_web_search_tools",
    "inspect_active_host_turn",
    "is_host_session_lock_held",
    "is_local_agent_runtime",
    "is_session_tts_enabled",
    "load_session_conversation",
    "provider_supports_modality",
    "resolve_active_host_turn",
    "resolve_main_agent_api",
    "stop_active_host_turn",
]
