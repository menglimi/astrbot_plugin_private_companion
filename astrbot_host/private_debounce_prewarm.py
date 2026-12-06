"""Speculative read-only pre-warming during the private debounce quiet window.

While the adaptive debounce timer waits for a potential multi-message burst to
settle, this module pre-warms strictly user-text-independent, read-only pre-LLM
state in the background:

* ``reply_settings`` snapshot and stable ``expression_preferences`` / ``task_prompt`` blocks
* ``perception_settings``, ``prompt_overrides``, and window-level ``static_contract_features``
* ``role_state`` snapshot, optional ``health_material``, and private relationship authority
* read-only tool / image-access readiness

Because nothing here depends on ``user_text`` (or mutates storage/history),
``system_hash`` remains 100% byte-identical whether pre-warmed or built cold.
When a follow-up merges into the burst, 100% of the pre-warmed bundle is reused
and only user-text-dependent retrieval (memory, KB, keywords, intent) runs on
the final merged message.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
import logging
import time
from typing import Any

from companion_v2.conversation.perception_settings import DEFAULTS as PERCEPTION_DEFAULTS
from companion_v2.conversation.reply_settings import GROUP as REPLY_SETTINGS_GROUP
from companion_v2.conversation.text_processing import text_policy
from companion_v2.execution.models import require
from companion_v2.foundation.refs import ScopeKind
from companion_v2.system_prompts.context import SystemPromptContext


logger = logging.getLogger(__name__)

DEFAULT_PREWARM_TTL_SECONDS = 30.0
_UNSET = object()


@dataclass(frozen=True)
class SpeculativePrewarmBundle:
    """Immutable read-only state pre-warmed during a private debounce burst."""

    context_key: str
    created_monotonic: float
    elapsed_ms: int
    reply_settings_snapshot: Any = None
    perception_settings: dict[str, Any] | None = None
    prompt_overrides: dict[str, Any] | None = None
    static_contract_features: dict[str, bool] | None = None
    expression_preferences_block: str | None = None
    task_prompt_block: str | None = None
    role_state_simulation: dict[str, Any] | None = None
    relationship_profile_live: bool = False
    relationship_profile_fields: dict[str, Any] | None = None
    health_material: Any = _UNSET
    image_access_warmed: bool = False

    def is_valid_for(
        self,
        context_key: str,
        *,
        now_monotonic: float | None = None,
        ttl_seconds: float = DEFAULT_PREWARM_TTL_SECONDS,
    ) -> bool:
        if not context_key or self.context_key != context_key:
            return False
        current = time.monotonic() if now_monotonic is None else now_monotonic
        return (current - self.created_monotonic) <= ttl_seconds


def read_recent_private_dialogue(application: Any, context: Any, *, at: Any, limit: int = 2) -> tuple[dict[str, str], ...]:
    """Read the last ``limit`` private turns (<=150 chars each) for JEV context."""
    if application is None or context is None:
        return ()
    runtime = getattr(application, "runtime", None)
    if runtime is None:
        return ()
    try:
        from companion_v2.conversation.native_history import dialogue
        from companion_v2.conversation.text_processing import strip_internal_expression_protocol
        from companion_v2.conversation.voice_reply import strip_voice_markup

        rows = dialogue(runtime, context.scope, limit=max(2, limit * 2), before=at)
    except Exception:
        return ()
    result: list[dict[str, str]] = []
    for item in rows or ():
        if not isinstance(item, Mapping):
            continue
        speaker = item.get("speaker") or item.get("role")
        if speaker not in {"user", "assistant"}:
            continue
        raw_text = str(item.get("text") or "").strip()
        if not raw_text:
            continue
        clean = strip_voice_markup(strip_internal_expression_protocol(raw_text)).strip()
        if not clean:
            continue
        result.append({"speaker": speaker, "text": clean[:150]})
    return tuple(result[-limit:])


def _build_expression_preferences_block(reply_snapshot: Any) -> str | None:
    if reply_snapshot is None:
        return None
    try:
        values = reply_snapshot.values
        settings = {
            name: values[REPLY_SETTINGS_GROUP + "." + name]
            for name in (
                "style_prompt",
                "prompt_style_mode",
                "enable_humanized_expression",
                "humanized_expression_prompt",
            )
        }
        instruction = text_policy(settings).instruction
        return "\n\n【表达偏好】\n" + instruction if instruction else ""
    except Exception:
        return None


def _build_task_prompt_block(application: Any, context: Any, at: Any) -> str | None:
    try:
        from companion_v2.configuration.models import ConfigLayer, ConfigTarget

        router = getattr(application, "router", None)
        profiles = getattr(router, "profiles", None)
        profile = profiles.get("conversation.reply") if isinstance(profiles, Mapping) else None
        if profile is None:
            return ""
        prompt = profile.default_prompt
        try:
            target = ConfigTarget(
                context.scope.installation_id,
                ConfigLayer.WINDOW,
                context.role_binding.role,
                context.scope,
            )
            snapshot = require(
                router.configuration.read(
                    context.actor,
                    target=target,
                    group_id=profile.group,
                    observed_at=at,
                )
            )
            prompt = snapshot.fields[profile.group + ".prompt"].value
        except Exception:
            pass
        return "\n\n【对话附加提示】\n" + prompt.strip() if isinstance(prompt, str) and prompt.strip() else ""
    except Exception:
        return None


def _sync_prewarm_core_reads(
    application: Any,
    context: Any,
    at: Any,
    *,
    reply_snapshot: Any = None,
) -> dict[str, Any]:
    """Execute read-only SQLite reads in a worker thread without touching event loop."""
    from .core_reply_context import _window_static_contract_features
    from .relationship_authority_bridge import read_v2_relationship_profile_fields

    out: dict[str, Any] = {}
    if reply_snapshot is None:
        reply_settings_owner = getattr(application, "reply_settings", None)
        if reply_settings_owner is not None:
            try:
                reply_snapshot = reply_settings_owner.snapshot(context.actor, context, at)
            except Exception:
                reply_snapshot = None
    out["reply_settings_snapshot"] = reply_snapshot
    out["expression_preferences_block"] = _build_expression_preferences_block(reply_snapshot)
    out["task_prompt_block"] = _build_task_prompt_block(application, context, at)

    runtime = getattr(application, "runtime", None)
    if runtime is not None:
        try:
            out["prompt_overrides"] = SystemPromptContext(runtime).overrides(context)
        except Exception:
            out["prompt_overrides"] = None
    else:
        out["prompt_overrides"] = None

    perception_owner = getattr(application, "perception_settings", None)
    perception_settings: dict[str, Any] | None = None
    if perception_owner is not None:
        try:
            captured = perception_owner.capture(context, at)["settings"]
            perception_settings = {**PERCEPTION_DEFAULTS, **captured}
        except Exception:
            perception_settings = None
    out["perception_settings"] = perception_settings

    if perception_settings is not None:
        try:
            out["static_contract_features"] = _window_static_contract_features(
                application, context, perception_settings, at
            )
        except Exception:
            out["static_contract_features"] = None
    else:
        out["static_contract_features"] = None

    role_state_owner = getattr(application, "role_state", None)
    if role_state_owner is not None and getattr(getattr(context, "scope", None), "kind", None) is ScopeKind.PRIVATE:
        try:
            sim = role_state_owner.read(context, at=at, injection=True)
            out["role_state_simulation"] = sim if isinstance(sim, dict) else None
        except Exception:
            out["role_state_simulation"] = None
    else:
        out["role_state_simulation"] = None

    try:
        live, fields = read_v2_relationship_profile_fields(application, context, at=at)
        out["relationship_profile_live"] = bool(live)
        out["relationship_profile_fields"] = fields
    except Exception:
        out["relationship_profile_live"] = False
        out["relationship_profile_fields"] = None

    return out


async def prewarm_private_turn_static(
    application: Any,
    context: Any,
    *,
    at: Any,
    reply_snapshot: Any = None,
    health_loader: Callable[[], Awaitable[Any]] | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> SpeculativePrewarmBundle | None:
    """Speculatively pre-warm read-only, user-text-independent turn state."""
    if application is None or context is None:
        return None
    if getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
        return None
    started = clock()

    async def _warm_health():
        if not callable(health_loader):
            return _UNSET
        try:
            return await health_loader()
        except Exception:
            return _UNSET

    async def _warm_image_access() -> bool:
        runtime = getattr(application, "runtime", None)
        if runtime is None:
            return False
        try:
            from .image_access import ensure_image_access_async

            await ensure_image_access_async(runtime, context, observed_at=at)
            return True
        except Exception:
            return False

    try:
        core_reads, health_material, image_warmed = await asyncio.gather(
            asyncio.to_thread(
                _sync_prewarm_core_reads,
                application,
                context,
                at,
                reply_snapshot=reply_snapshot,
            ),
            _warm_health(),
            _warm_image_access(),
        )
    except asyncio.CancelledError:
        raise
    except Exception as error:
        logger.debug(
            "[CompanionV2] 防抖期只读预热跳过 error_type=%s",
            type(error).__name__,
        )
        return None

    elapsed_ms = round(max(0.0, (clock() - started) * 1000))
    return SpeculativePrewarmBundle(
        context_key=str(getattr(context, "key", "") or ""),
        created_monotonic=clock(),
        elapsed_ms=elapsed_ms,
        reply_settings_snapshot=core_reads.get("reply_settings_snapshot"),
        perception_settings=core_reads.get("perception_settings"),
        prompt_overrides=core_reads.get("prompt_overrides"),
        static_contract_features=core_reads.get("static_contract_features"),
        expression_preferences_block=core_reads.get("expression_preferences_block"),
        task_prompt_block=core_reads.get("task_prompt_block"),
        role_state_simulation=core_reads.get("role_state_simulation"),
        relationship_profile_live=bool(core_reads.get("relationship_profile_live", False)),
        relationship_profile_fields=core_reads.get("relationship_profile_fields"),
        health_material=health_material,
        image_access_warmed=bool(image_warmed),
    )


__all__ = [
    "DEFAULT_PREWARM_TTL_SECONDS",
    "SpeculativePrewarmBundle",
    "prewarm_private_turn_static",
    "read_recent_private_dialogue",
]
